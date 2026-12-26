# Disaster Recovery Runbook

**Last reviewed:** 2026-12-25. The database restore, the off-site restore and the
re-import from the public site were each run for real on that date, against
throwaway databases.
**Audience:** the operator, at 2am, during an incident
**Host:** Linux with Docker Engine and systemd

This runbook covers catastrophic-loss scenarios — the kind where "just restart the container" is not enough. For per-alert triage and routing, see [`incident-response.md`](./incident-response). For known-pattern symptom debugging, see [`troubleshooting.md`](./troubleshooting).

---

## Before any recovery: two rules

**Run compose through `start-stack.sh`.** Every stack command in this guide is
`bash scripts/start-stack.sh ...`. It reads the passwords from
`~/.poindexter/bootstrap.toml` and passes them to compose. A plain
`docker compose -f docker-compose.local.yml up -d <service>` stops with
`required variable ... is missing a value`. `docker restart` is fine for a
process that is stuck, but it keeps the environment the container was created
with, so it never picks up a changed `bootstrap.toml`.

Run it from the checkout the stack was deployed from:

```bash
cd ~/.poindexter/deploy/glad-labs-stack 2>/dev/null || cd <your checkout>
```

**Stop the things that start containers by themselves.** On the operator host
two timers bring the stack back up every few minutes, and would start the worker
on a half-restored database. Skip this on an install that does not have them.

```bash
sudo systemctl stop poindexter-docker-watchdog.timer poindexter-deploy-sync.timer
# when the recovery is finished:
sudo systemctl start poindexter-docker-watchdog.timer poindexter-deploy-sync.timer
```

---

## Scenarios this covers

- **DB-1.** PostgreSQL container is healthy but data is corrupted / wrong / missing rows
- **DB-2.** `poindexter-postgres-local` Docker volume was wiped or destroyed (full data loss)
- **DB-3.** A migration ran half-way, left the schema in an inconsistent state
- **DB-4.** The machine and its local backups are gone; restore from the off-site copy
- **HOST-1.** New machine or new drive: rebuild the whole stack
- **HOST-2.** Docker will not start, the data is fine
- **CONFIG-1.** `bootstrap.toml` lost — need to reconstruct it
- **CONFIG-2.** `poindexter_secret_key` lost — every encrypted secret in `app_settings` is unreadable

For per-service recovery (worker crashed, image-gen degraded, Vercel down), see the **Per-service recovery** section at the bottom.

---

## Quick triage flowchart

```
Is the postgres container running?
  NO  -> bash scripts/start-stack.sh up -d postgres-local, then ask again
  YES -> Can you connect with psql?
            NO  -> Read `docker logs poindexter-postgres-local`; volume gone: DB-2
            YES -> Are the tables there? (check `app_settings`, `posts`, `pipeline_tasks`)
                     NO  -> DB-2 (volume wiped, fresh DB)
                     YES -> Does data look right? (post counts, recent rows)
                              NO  -> DB-1 (corruption, restore from backup)
                              YES -> Issue is downstream — check incident-response.md

Is `~/.poindexter/bootstrap.toml` present and readable?
  NO  -> CONFIG-1 (reconstruct bootstrap.toml)

Is `poindexter_secret_key` in bootstrap.toml?
  NO  -> CONFIG-2 (find it, or replace it and re-seed every secret)

Can you run `docker ps`?
  NO  -> HOST-2 (Docker broken)

Is this a brand new machine / fresh OS?
  YES -> HOST-1 (full rebuild)
```

---

## Procedure: DB-1 — Restore PostgreSQL from backup

**Symptoms.** Container is running, you can connect, but data is wrong (missing rows, bad migration, accidental DELETE, etc.).

### Step 1 — Stop everything that writes

Stop the timers first (see [the two rules](#before-any-recovery-two-rules)). The
brain goes before the worker, because it restarts a worker it finds down.

```bash
docker stop poindexter-brain-daemon
docker stop poindexter-worker poindexter-prefect-worker poindexter-pipeline-bot poindexter-auto-embed
```

### Step 2 — List available backups

Backups live in `~/.poindexter/backups/`, unless `poindexter_backup_root` in
`bootstrap.toml` moved them. See [`backups.md`](./backups) for the full design.

- `auto/hourly/` and `auto/daily/`: `poindexter_brain_*.dump`, the last 24
  hourly and 7 daily.
- The folder itself: `poindexter-db-*.dump`, written twice a day by the worker's
  `DbBackupJob`.
- `auto/databases/`: Prefect, Langfuse, GlitchTip and Postiz.

```bash
BACKUPS="$(python3 -c 'import os,tomllib;p=os.path.expanduser("~/.poindexter/");print(tomllib.load(open(p+"bootstrap.toml","rb")).get("poindexter_backup_root") or p+"backups")')"
ls -lht "$BACKUPS"/auto/hourly/*.dump "$BACKUPS"/auto/daily/*.dump "$BACKUPS"/*.dump | head -30
DUMP="<the file you picked>"
```

Copy the file you picked out of the backup folder if the restore may take more
than an hour: hourly dumps are pruned as new ones arrive. If there is no usable
local dump, get one from the off-site copy (**DB-4**). With no off-site copy
either, go to **DB-2** Step 4.

### Step 3 — Verify the backup is restorable BEFORE you drop the live DB

```bash
docker exec -i poindexter-postgres-local pg_restore --list < "$DUMP" | head -20
# Expected: a header, then TABLE / INDEX / SEQUENCE entries.
# If it errors, try the next-oldest dump.
```

This uses the server's own `pg_restore`, the one Step 5 restores with. A
`pg_restore` on the host may be older and refuse a good dump.

`unsupported version (1.16) in file header` does not mean a corrupt dump. It
means the backup image's client has moved ahead of the server. The image (`scripts/Dockerfile.backup`) installs
`postgresqlNN-client`, and `NN` has to equal the Postgres major of every server
it dumps: a newer `pg_dump` still takes a dump every hour and reports healthy,
and writes archives the server cannot read back.
`tests/unit/scripts/test_backup_pg_client_matches_server.py` fails on a
mismatch. Read such a dump with a `pg_restore` of the newer major (for
example `docker run --rm -i postgres:17-alpine pg_restore --list < file`).

### Step 4 — Drop and recreate the DB

```bash
docker exec poindexter-postgres-local psql -U poindexter -d postgres \
    -c 'DROP DATABASE poindexter_brain WITH (FORCE)' \
    -c 'CREATE DATABASE poindexter_brain OWNER poindexter'
```

`WITH (FORCE)` disconnects what is still reading (Grafana, the metrics
exporter). Without it the drop fails with `database is being accessed by other
users`.

### Step 5 — Restore from the backup

```bash
docker exec -i poindexter-postgres-local pg_restore \
    -U poindexter -d poindexter_brain --no-owner --no-privileges < "$DUMP"
echo "exit $?"
```

About 30 seconds for a 1.5 GB dump. Success prints nothing and exits 0.

One error is harmless. `role "gpu_lock_ci" does not exist` comes from a server
that never had the CI role: roles belong to the server and are not in the dump.
The restore finishes, prints `errors ignored on restore: 1` and exits 1. All the
data is there; what is missing is one access rule for that role. Create the role
before restoring to avoid it:

```bash
docker exec poindexter-postgres-local psql -U poindexter -d postgres -c 'CREATE ROLE gpu_lock_ci NOLOGIN'
```

### Step 6 — Re-apply any migrations newer than the backup

```bash
poindexter migrate status
poindexter migrate up
```

### Step 7 — Bring back posts published after the backup

Do this **before the worker starts**. The dump does not know about them, but the
public site still has them:

```bash
python scripts/dr-reimport-posts-from-r2.py --dry-run    # lists what is missing
python scripts/dr-reimport-posts-from-r2.py
```

It only adds posts the database does not have. See DB-2 Step 6 for what comes
back and what does not.

### Step 8 — Look at what is scheduled

A dump is a picture of the past, and its queue is too. Anything whose time has
come since goes out as soon as the worker is up:

```bash
docker exec poindexter-postgres-local psql -U poindexter -d poindexter_brain \
    -c "SELECT id, title, published_at FROM posts WHERE status = 'scheduled' ORDER BY published_at" \
    -c "SELECT id, platform, scheduled_at FROM social_post_drafts WHERE status = 'scheduled' ORDER BY scheduled_at"
```

Move or cancel what should not go out.

### Step 9 — Bring everything back

```bash
bash scripts/start-stack.sh up -d
sleep 30
curl -s http://localhost:8002/api/health | python3 -m json.tool
```

Then start the timers again.

### Verification

```bash
# Row counts should be in the right ballpark for the backup vintage
docker exec poindexter-postgres-local psql -U poindexter -d poindexter_brain -c \
  "SELECT 'posts' AS tbl, COUNT(*) FROM posts UNION ALL
   SELECT 'app_settings', COUNT(*) FROM app_settings UNION ALL
   SELECT 'pipeline_tasks', COUNT(*) FROM pipeline_tasks;"
```

---

## Procedure: DB-2 — `poindexter-postgres-local` data volume was wiped

**Symptoms.** `docker ps` shows postgres is up, but `psql -c "\dt"` returns "Did not find any relations" — the database exists but is empty. Or the container won't even start because the volume mount is missing.

**Worst case** — you lost the volume AND have no backup. The public site still has the published posts, and git has the schema. Drafts, task history, settings and secrets are gone.

### Step 1 — Confirm the volume is actually gone

```bash
docker volume ls | grep postgres
docker inspect poindexter-postgres-local --format '{{range .Mounts}}{{.Name}} -> {{.Destination}}{{println}}{{end}}'
# The volume mounted at /var/lib/postgresql/data is the one that matters.
```

### Step 2 — Stop everything that talks to the database

The timers, then the same containers as DB-1 Step 1.

### Step 3 — If you have a backup, restore it

Start an empty Postgres, then follow **DB-1** from Step 4. An off-site copy
counts: **DB-4**.

```bash
bash scripts/start-stack.sh up -d postgres-local
```

The other databases on that server (`prefect`, `langfuse`) went with the volume
too. Restore each from `auto/databases/` ([backups.md](./backups)).

If there is no backup anywhere, continue.

### Step 4 — If no backup exists, rebuild the schema

```bash
bash scripts/start-stack.sh up -d postgres-local
poindexter migrate up
```

Do not start the worker yet.

### Step 5 — Recreate the secrets that lived in `app_settings`

They are gone for good. Go through "Re-seeding from scratch" in
[`secret-rotation.md`](./secret-rotation): get a new value from each provider and
store it with `poindexter settings set <key> "<value>" --secret`. If the volume
was stolen rather than destroyed, revoke the old ones too. They were encrypted,
but only as safely as `bootstrap.toml` was kept.

### Step 6 — Re-import published posts from R2

Every published post is in the storage bucket as a public file.
`scripts/dr-reimport-posts-from-r2.py` puts them back into `posts`.

**Run it before the worker starts.** The worker rebuilds the public index from
the database, and this script reads that index.

```bash
python scripts/dr-reimport-posts-from-r2.py --dry-run
python scripts/dr-reimport-posts-from-r2.py
```

It takes the database address from `bootstrap.toml` (`--database-url` overrides
it) and the bucket from `NEXT_PUBLIC_STATIC_URL` or `--r2-url`. It only adds
posts the database does not have, so it is safe to run twice.

| Comes back                                                             | Does not                                                                                |
| ---------------------------------------------------------------------- | --------------------------------------------------------------------------------------- |
| Title, slug, body, excerpt, images, SEO text, dates                    | The markdown source: bodies come back as the published HTML                             |
| Categories, authors, tags, the short summary, the hero image's caption | Drafts, scheduled posts, task and QA history, view counts                               |
|                                                                        | Podcast and video records. The files are still in the bucket; the feeds still list them |

As a second line of defence the worker does not delete a public post file that
has no row in the database. It keeps the file and raises
`static_export_unknown_posts` with the slug, which `--slug <slug>` brings back.

> Leave `media_orphan_sweep_armed` at `false` (the default) until the media
> records are back. That job deletes images and videos nothing in the database
> refers to.

Then `bash scripts/start-stack.sh up -d` and start the timers.

### Verification

```bash
poindexter migrate status     # Should show all migrations applied.
docker exec poindexter-postgres-local psql -U poindexter -d poindexter_brain -c \
  "SELECT COUNT(*) FROM app_settings;"   # Should be > 0 after migration seeds run.
```

---

## Procedure: DB-3 — Migration ran half-way, schema is inconsistent

**Symptoms.** A `poindexter migrate up` errored mid-run. `poindexter migrate status` shows a migration as "pending" but you can see partial DDL was already applied (e.g., a column exists that shouldn't be there until that migration completes).

### Step 1 — Capture the failure mode

```bash
poindexter migrate status > /tmp/migrate-status-before.txt
# Note the LAST applied migration name. The pending one(s) after it are the suspects.
```

### Step 2 — Choose: roll forward or roll back?

**Roll forward** is preferred when:

- The failed migration is small and you can eyeball what didn't run
- Re-running it (after manual cleanup) is safe (the DDL is idempotent or you can drop the half-applied object)

**Roll back** is preferred when:

- The migration is complex
- You have a recent backup and can afford to lose a few minutes of activity

### Step 3a — Roll forward

```bash
# Inspect the migration file
cat src/cofounder_agent/poindexter/services/migrations/<YYYYMMDD_HHMMSS_name>.py

# Manually drop / undo whatever DDL the failed migration partially applied
docker exec -it poindexter-postgres-local psql -U poindexter -d poindexter_brain
# Inside psql, e.g.:
#   DROP TABLE IF EXISTS half_created_table;
#   ALTER TABLE existing_table DROP COLUMN IF EXISTS half_added_col;
# \q

# Re-run
poindexter migrate up
```

### Step 3b — Roll back

```bash
# Roll back to the migration immediately BEFORE the broken one
poindexter migrate down --to <name of the previous good migration>
# Runs at once. Only `migrate down --all` asks first.

# Verify
poindexter migrate status
```

If the failing migration has no `down()`/`rollback_migration()`, the down command will skip it. In that case, restore from backup (**DB-1**) to the last good state.

### Step 4 — Bring services back up

```bash
docker start poindexter-worker poindexter-brain-daemon
```

### Verification

```bash
poindexter migrate status   # All applied or all pending — no half-states.
curl -s http://localhost:8002/api/health | python -m json.tool
```

---

## Procedure: DB-4 — Restore from the off-site copy

**Scenario.** The machine is gone (drive failure, fire, theft, ransomware) and
the local backups went with it. You set up the off-site tier
([`backups.md`](./backups)), so there is an encrypted restic repository in an
S3-compatible bucket.

> **You need four things from outside the machine:** the repository address, the
> restic password, and the bucket's access key id and secret. On the machine they
> are stored encrypted _inside the database you are trying to restore_. Keep them
> in a password manager. Without the restic password the repository cannot be
> opened by anyone; go to DB-2 instead. Check that you really have them with
> `poindexter backup verify-recovery`.

### Step 1 — Install restic and open the repository

Install restic from your package manager or
https://github.com/restic/restic/releases, then:

```bash
export RESTIC_REPOSITORY="s3:https://s3.<region>.backblazeb2.com/<bucket>/<path>"
export RESTIC_PASSWORD="<the password you saved>"
export AWS_ACCESS_KEY_ID="<access key id>"
export AWS_SECRET_ACCESS_KEY="<secret access key>"
export AWS_DEFAULT_REGION="<region, e.g. us-east-005>"   # Backblaze refuses the default region

restic --no-lock snapshots --latest 1
```

`--no-lock` lets the append-only key read. Each night writes several snapshots,
each holding one thing:

| Tag       | Path in the snapshot                                                                                        | What it is                           |
| --------- | ----------------------------------------------------------------------------------------------------------- | ------------------------------------ |
| `config`  | `/config/poindexter`, `/config/claude`                                                                      | `bootstrap.toml` and the memory tree |
| `daily`   | `/poindexter_brain.dump`                                                                                    | The main database                    |
| `daily`   | `/prefect.dump`, `/langfuse.dump`, `/glitchtip.dump`, `/postiz.dump`, and any other extra database you list | The other databases                  |
| `volumes` | `/volume-<label>.tar`                                                                                       | Small volumes, if you ship any       |

**Do not run `restic restore latest`.** The newest snapshot of a night is the
`config` one, so that brings back the configuration and no database. Name the
tag and the path, as below.

### Step 2 — Get `bootstrap.toml` back first

It holds `poindexter_secret_key`, without which the restored secrets cannot be
read, and every password the stack needs.

```bash
mkdir -p ~/.poindexter
(umask 077; restic --no-lock dump --tag config latest /config/poindexter/bootstrap.toml > ~/.poindexter/bootstrap.toml)
grep -c '=' ~/.poindexter/bootstrap.toml    # a few dozen lines, not 0
```

### Step 3 — Download the database

```bash
restic --no-lock dump --tag daily --path /poindexter_brain.dump latest /poindexter_brain.dump > poindexter_brain.dump
ls -lh poindexter_brain.dump
```

The same form fetches the others: `--path /prefect.dump latest /prefect.dump`,
and so on.

### Step 4 — Restore it

On a fresh machine do HOST-1 Steps 1, 2 and 4 first, and start only Postgres:

```bash
bash scripts/start-stack.sh up -d postgres-local
DUMP=./poindexter_brain.dump
```

Then follow **DB-1** from Step 3. The off-site copy is up to a day old, so DB-1
Step 7 (posts published since) matters here.

---

## Procedure: HOST-1 — Rebuild the entire stack on a new machine or drive

The order matters: configuration, then the database, then everything else. A
worker started before its database is restored builds an empty schema and starts
publishing from it.

### Step 1 — Install prerequisites

| Tool                                              | Why                                   |
| ------------------------------------------------- | ------------------------------------- |
| Docker Engine with the compose and buildx plugins | Runs all containers                   |
| NVIDIA driver and `nvidia-container-toolkit`      | GPU access for containers             |
| Git, Python 3.13                                  | The checkout and the `poindexter` CLI |
| Node.js 24 or newer                               | Only to build the public site locally |
| Ollama                                            | Local models                          |

If a data drive holds Docker's files, mount it and add it to `/etc/fstab` before
Docker first starts. Otherwise Docker quietly begins again on the system disk.

### Step 2 — Clone the repository

```bash
git clone git@github.com:Glad-Labs/glad-labs-stack.git ~/glad-labs-website
```

The operator stack runs from a second clone that the deploy timer keeps on
`main`. The host CLI, the timers and that clone are set up in
[`ci-deploy-chain.md`](./ci-deploy-chain). Everyone else runs from the one
checkout.

### Step 3 — Restore `bootstrap.toml`

From the off-site copy (**DB-4** Steps 1 and 2) or your password manager. If
neither has it: **CONFIG-1**.

```bash
chmod 600 ~/.poindexter/bootstrap.toml
```

Paths in it that name a folder or drive this machine does not have
(`poindexter_backup_root`, `poindexter_deploy_root`) must be corrected now.

### Step 4 — Install the CLI

```bash
python3 -m venv ~/.poindexter/venv && . ~/.poindexter/venv/bin/activate
pip install -e src/cofounder_agent
poindexter setup --check
```

### Step 5 — Restore the database

```bash
bash scripts/start-stack.sh up -d postgres-local
```

Then **DB-1** Steps 3 to 8 with a local dump, or **DB-4** Steps 3 and 4 with the
off-site one. No backup at all: **DB-2** Steps 4 to 6.

### Step 6 — Start the model downloads

They are the slowest part, so start them before the rest. List the models your
settings name, then pull each:

```bash
docker exec poindexter-postgres-local psql -U poindexter -d poindexter_brain -Atc \
    "SELECT DISTINCT value FROM app_settings WHERE key LIKE '%\_model' AND value LIKE 'ollama%'"
ollama pull nomic-embed-text
ollama pull <each model listed, without the ollama/ or ollama_chat/ prefix>
```

A name that is not in the Ollama library was copied from a Hugging Face build.
`gemma-4-31B-it-qat:latest` is one:

```bash
ollama pull hf.co/unsloth/gemma-4-31B-it-qat-GGUF:UD-Q4_K_XL
ollama cp hf.co/unsloth/gemma-4-31B-it-qat-GGUF:UD-Q4_K_XL gemma-4-31B-it-qat:latest
```

### Step 7 — Bring up the stack

```bash
bash scripts/start-stack.sh up -d
docker ps --format "table {{.Names}}\t{{.Status}}"
```

`prefect-worker` registers the deployment that dispatches content tasks if the
`prefect` database does not have it (`docker logs poindexter-prefect-worker |
head` shows the registration).

### Step 8 — Verify everything

```bash
curl -s http://localhost:8002/api/health | python3 -m json.tool
curl -s http://localhost:3000/api/health
curl -s http://localhost:9836/health     # image generation
curl -s http://localhost:11434/api/tags  # Ollama
poindexter backup status                 # the off-site copy is running again
```

### Step 8b — Things the 2026-12 rebuild needed that the steps above do not say

Found while rebuilding after the 2026-10-31 drive loss (the old `/data` drive,
which held every Docker volume, the rendered video and the model caches).

- **Host folders the containers write to.** The worker and Prefect worker run
  as uid 1001. A folder you recreate as your own user (the video folder, the
  Hugging Face cache) is not writable by them, and the first render fails at
  the very end with `Permission denied` after 80 minutes of GPU work. Grant it
  up front:
  `setfacl -m u:1001:rwx,d:u:1001:rwx,d:u:1000:rwx <dir>`.
- **The other databases and small volumes.** Restore GlitchTip, Postiz,
  Langfuse and Prefect from `auto/databases/`, and Grafana, Uptime Kuma,
  Alertmanager and the Postiz uploads from `auto/volumes/`
  ([backups.md](backups.md)). Before 2026-12 none of these were backed up.
- **Rendered media.** Restore the video folder from `auto/media/video/`
  ([backups.md](backups.md)); before 2026-12 it had no backup. If a task's
  music bed is missing anyway, its re-render finishes without music (finding
  `render_input_missing`): regenerate the bed at the same path first, then
  re-render.
- **Model weights re-download.** Ollama models and the sidecar weights are
  about 100 GB. On a slow link that is most of a day; start it first.

### Step 9 — Re-pair Claude Code and the MCP servers

The off-site `config` snapshot carries the Claude memory tree
(`/config/claude`). The clients' own secrets come back with the database. A
client that cannot sign in gets a new one from `poindexter auth migrate-mcp`
(and `migrate-cli`, `migrate-brain`, ...).

---

## Procedure: HOST-2 — Docker will not start, the data is fine

**Symptoms.** `docker ps` errors or hangs.

### Step 1 — Read why

```bash
systemctl status docker --no-pager
journalctl -u docker -n 80 --no-pager
docker info -f '{{.DockerRootDir}}'      # where the data lives, once it answers
df -h /var/lib/docker /data 2>/dev/null
```

The usual causes, most likely first:

- **The data drive is not mounted.** The operator host refuses to start Docker
  without it (`/etc/systemd/system/docker.service.d/require-data-mount.conf`), so
  that containers never start on empty volumes. Fix the mount (`sudo mount -a`,
  then `journalctl -k` for disk errors), not the check.
- **The disk is full.** Free space, then start Docker.
- **A bad `/etc/docker/daemon.json`.** The journal names the line.

### Step 2 — Start it again

```bash
sudo systemctl restart docker
docker volume ls | grep postgres    # still there
bash scripts/start-stack.sh up -d
```

`poindexter-docker-watchdog.timer` does the same every five minutes, and
restarts a Docker that has stopped answering.

Reinstalling the Docker packages keeps the volumes. Deleting `DockerRootDir`
does not.

### Step 3 — Verify the data

```bash
docker exec poindexter-postgres-local psql -U poindexter -d poindexter_brain -c \
  "SELECT (SELECT COUNT(*) FROM posts) AS posts, (SELECT COUNT(*) FROM app_settings) AS settings;"
```

If the counts are far off, treat it as **DB-2**.

---

## Procedure: CONFIG-1 — Lost `bootstrap.toml`

**Symptoms.** `start-stack.sh` says `bootstrap.toml not found`, or a process logs
that no database address resolved and exits.

Running containers are not affected yet: they hold the values from when they were
created. **Do not recreate or remove them until the file is back.** They may be
the only place left with some of the passwords.

### Step 1 — Get the real file back

In this order:

1. The off-site copy: **DB-4** Steps 1 and 2.
2. Your password manager.
3. The containers. Every value the stack uses is in the environment of the
   container that uses it, and stopped containers count:

```bash
(umask 077; docker ps -aq | xargs docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' | sort -u > ~/container-env.txt)
```

Write `~/.poindexter/bootstrap.toml` from it, then delete `container-env.txt`,
which is every password in one file.

```toml
# Keys are lowercase. start-stack.sh skips a line whose key has capitals, and a
# skipped poindexter_secret_key means no secret can be read.
database_url = "postgresql://poindexter:<password>@localhost:5433/poindexter_brain"
local_postgres_password = "<POSTGRES_PASSWORD of poindexter-postgres-local>"
poindexter_secret_key = "<POINDEXTER_SECRET_KEY of poindexter-worker>"
grafana_password = "<GF_SECURITY_ADMIN_PASSWORD of poindexter-grafana>"
```

Compose names the rest when they are missing (`required variable ... is
missing`). On the operator stack they are the `glitchtip_*`, `langfuse_*`,
`livekit_*`, `postiz_*` and `pgadmin_password` values, and `api_token`. A
database password must be the old one, because its database still expects it.

`poindexter setup --auto --force` fills in the keys the setup wizard knows and
keeps every value already in the file.

### Step 2 — Apply it

```bash
chmod 600 ~/.poindexter/bootstrap.toml
poindexter setup --check
bash scripts/start-stack.sh up -d
```

### Verification

```bash
curl -s http://localhost:8002/api/health | python3 -m json.tool
docker logs poindexter-worker 2>&1 | grep -c SecretsError    # 0
```

---

## Procedure: CONFIG-2 — Lost `poindexter_secret_key`

**Symptoms.** The worker starts, but anything that needs a stored secret fails
with `SecretsError`. Rows in `app_settings` with `is_secret = true` hold
`enc:v1:...` values.

### Step 1 — Look for the key before replacing it

A replacement key cannot read anything stored with the old one.

```bash
docker exec poindexter-worker printenv POINDEXTER_SECRET_KEY    # still in the container?
```

Then the off-site copy (**DB-4** Steps 1 and 2) and your password manager. If it
turns up, put it in `bootstrap.toml` as `poindexter_secret_key`, run
`bash scripts/start-stack.sh up -d`, and you are done.

If it is really gone, continue. Every secret has to be issued again.

### Step 2 — Make a new key

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
```

Save it in your password manager now. Then set it in
`~/.poindexter/bootstrap.toml`, with the key name in lowercase:

```toml
poindexter_secret_key = "<new key>"
```

### Step 3 — Empty the unreadable rows

```bash
docker exec poindexter-postgres-local psql -U poindexter -d poindexter_brain \
    -c "SELECT key FROM app_settings WHERE is_secret AND value LIKE 'enc:v1:%' ORDER BY key" \
    -c "UPDATE app_settings SET value = '' WHERE is_secret AND value LIKE 'enc:v1:%'"
```

Keep the list it prints: those are the secrets to issue again.

### Step 4 — Apply the new key

```bash
bash scripts/start-stack.sh up -d
```

`docker restart` is not enough. It keeps the old environment, and with it the old
key.

### Step 5 — Re-seed every secret

Follow [`secret-rotation.md`](./secret-rotation) — go through the inventory and rotate / re-add each one.

### Verification

```bash
# Secrets still empty
docker exec poindexter-postgres-local psql -U poindexter -d poindexter_brain -c \
  "SELECT key FROM app_settings WHERE is_secret=TRUE AND value=''"
# Expected: empty after you've re-seeded all the secrets you actually use.

# Use a secret against its own service. This decrypts the stored bot token
# and asks Telegram whose it is; no message is sent. (There is no "send a
# test alert" endpoint: the next critical page from the brain confirms
# delivery to your chat.)
curl -s "https://api.telegram.org/bot$(poindexter settings get telegram_bot_token --reveal 2>/dev/null)/getMe"
# Expected: {"ok":true,"result":{... "is_bot":true ...}}
```

---

## Per-service recovery

One service is down and the rest is fine. For a service that is up but stuck,
`docker restart <container>`. For one that is missing or was changed,
`bash scripts/start-stack.sh up -d <service>`.

| Service          | Check                                                          | Bring back                                                         |
| ---------------- | -------------------------------------------------------------- | ------------------------------------------------------------------ |
| Worker           | `curl -s http://localhost:8002/api/health`                     | `bash scripts/start-stack.sh up -d worker`                         |
| Task dispatch    | `docker logs --tail 20 poindexter-prefect-worker`              | `bash scripts/start-stack.sh up -d prefect-worker`                 |
| Brain            | `docker exec poindexter-brain-daemon cat /tmp/brain_heartbeat` | `bash scripts/start-stack.sh up -d brain-daemon`                   |
| Ollama           | `curl -s http://localhost:11434/api/tags`                      | `sudo systemctl restart ollama-primary` (or your `ollama` service) |
| Image generation | `curl -s http://localhost:9836/health`                         | `bash scripts/start-stack.sh up -d image-gen-server`               |
| Grafana          | `curl -s http://localhost:3000/api/health`                     | `bash scripts/start-stack.sh up -d grafana`                        |
| GPU metrics      | `curl -s http://localhost:9835/metrics \| head -5`             | `docker restart poindexter-gpu-exporter`                           |

- **Brain.** The heartbeat's `iso` time should be under two minutes old. If it is
  stale the whole process is frozen: restart it. If it is fresh but no
  `brain_decisions` rows arrive, the cycle is hung; its own watchdog cancels and
  retries it, and pages if that keeps happening.
- **Grafana.** Dashboards are files and load on start. The brain alerts by
  itself, so Grafana being down does not silence critical alerts.
- **Public site.** Vercel builds it from `main`. If a deployment broke it, open
  the project in the Vercel dashboard and use "Instant Rollback" on the last good
  one. If the site is up but shows old or missing posts, see
  [`static-export-pipeline.md`](../architecture/static-export-pipeline).

---

## Backup hygiene — preventing the next disaster

- Postgres is backed up automatically in tiers (see [`backups.md`](./backups)): the `backup-hourly` / `backup-daily` containers (24 hourly + 7 daily dumps under `~/.poindexter/backups/auto/`) plus the worker's `DbBackupJob` (`scripts/db-backup-local.sh`, dumps in the backup root, kept 14 days). The brain's `backup_watcher` restarts a stalled tier before paging, and a nightly `restore_test_probe` proves a dump actually restores. If you don't see fresh dumps every morning, that automation is broken — fix it before the next incident, not during.
- **Keep these outside the machine, in a password manager:** `bootstrap.toml`, the off-site repository address, the restic password and the bucket keys. The last three are what opens the off-site copy. Everything else, `bootstrap.toml` included, is inside it.
- **Prove it:** `poindexter backup verify-recovery` opens the off-site copy with only the values you type in.
- **Enable off-machine (Tier 2) backups** so a drive failure / theft / ransomware event doesn't take your only copy with it. Run `poindexter backup setup` to ship them to an S3-compatible bucket via restic (see [`backups.md`](./backups)); recover with **DB-4** above.
- **`poindexter_secret_key` decrypts every stored secret.** If you lose it, they can only be issued again.

---

## See also

- [`incident-response.md`](./incident-response) — alert routing and triage
- [`secret-rotation.md`](./secret-rotation) — rotating individual secrets
- [`troubleshooting.md`](./troubleshooting) — known-symptom debugging entries
- [`local-development-setup.md`](./local-development-setup) — fresh setup walkthrough
- [`ci-deploy-chain.md`](./ci-deploy-chain) — how Vercel deploys are wired
- [`backups.md`](./backups) — backup tiers, retention, and the brain backup-watcher / restore-test probe
- `scripts/db-backup-local.sh` — the `DbBackupJob` backup script (flat-dir tier)
- `src/cofounder_agent/poindexter/plugins/secrets.py` — encryption module reference
- `scripts/dr-reimport-posts-from-r2.py` — re-import published posts from R2 into a fresh DB (DB-2 Step 6)

## Contact

- Operator: configured via `app_settings.support_email` / `app_settings.privacy_email`
- Telegram: brain daemon sends alerts to configured `chat_id`
- Discord: ops channel receives Grafana alerts
