# Backups

Poindexter backs itself up in tiers. The local dumps start with the Docker stack
and protect you against accidental drops, bad migrations and deleted containers.
The off-machine copy is opt-in and protects you against losing the machine: drive
failure, fire, theft, ransomware.

| What                                  | Consumer stack | Operator stack |
| ------------------------------------- | -------------- | -------------- |
| Hourly and daily database dumps       | yes            | yes            |
| Off-machine copy (after setup)        | yes            | yes            |
| Other databases, volumes, media files | no             | yes            |

## Tier 1 — in-stack hourly + daily dumps

Two compose services, one tiny image (`scripts/Dockerfile.backup`):

| Service         | Cadence | Retention | Path                                 |
| --------------- | ------- | --------- | ------------------------------------ |
| `backup-hourly` | 1h      | 24 dumps  | `~/.poindexter/backups/auto/hourly/` |
| `backup-daily`  | 24h     | 7 dumps   | `~/.poindexter/backups/auto/daily/`  |

Both write `pg_dump --format=custom` into a **bind-mounted host
directory** (NOT a docker named volume). Bind mounts survive
`docker volume prune` and Docker Desktop reinstalls — the failure mode
that lost a day of state on 2026-05-05 and prompted this work.

Each tier reads its config from `app_settings` at every tick — no
container restart needed when you tune cadence or retention:

| Setting                   | Default | Notes                                        |
| ------------------------- | ------- | -------------------------------------------- |
| `backup_hourly_enabled`   | `true`  | Skip ticks without stopping the loop         |
| `backup_daily_enabled`    | `true`  |                                              |
| `backup_hourly_interval`  | `1h`    | `<N>{s\|m\|h\|d}`                            |
| `backup_daily_interval`   | `24h`   |                                              |
| `backup_hourly_retention` | `24`    | Older dumps pruned after each successful run |
| `backup_daily_retention`  | `7`     |                                              |

### Where the backup tree lives

Two variables, both defaulting to the historical `~/.poindexter/backups`, so an
install that sets neither is unchanged:

| Variable                 | Moves                                                                                                          | Use when                           |
| ------------------------ | -------------------------------------------------------------------------------------------------------------- | ---------------------------------- |
| `POINDEXTER_BACKUP_ROOT` | The **whole** tree — the `auto/` restic-style repo _and_ the `pg_dump` files `DbBackupJob` writes one level up | `$HOME` is on a small disk         |
| `POINDEXTER_BACKUP_DIR`  | Only the `auto/` repo                                                                                          | The two tiers need different disks |

Set them in `~/.poindexter/bootstrap.toml` (`poindexter_backup_root = "..."`);
`start-stack.sh` exports every bootstrap key as an uppercase env var, so the
value keeps one home.

**Changing either needs `--force-recreate`, not a restart** — bind mounts are
established at container-create time:

```bash
bash scripts/start-stack.sh up -d --force-recreate \
    backup-hourly backup-daily backup-offsite brain-daemon worker
```

All five matter: the two writer tiers, the offsite uploader, the brain's
read-only watcher mount, and the worker (which runs `DbBackupJob`). Miss one and
it keeps reading the old path — a watcher left behind goes blind while the
backups themselves are fine, which is the worst of both worlds.

**Container paths are unchanged by a move.** `backup_watcher_backup_dir` is
`/host-backups/auto` and `DbBackupJob` writes to `$HOME/.poindexter/backups`
_inside_ the worker — both are container-side, so relocating the host directory
needs no `app_settings` edit.

> The operator host sets `poindexter_backup_root = "/data/poindexter-backups"`.
> Since December 2026 that is a link to `/store/poindexter-backups`: a separate
> partition on the system drive, and a different drive from the database's.

### Verifying a move

Never delete the source until the destination is proven. In order:

```bash
# 1. byte-for-byte, not just sizes (slow on a large tree — run it anyway)
sudo rsync -an --checksum --itemize-changes <src>/ <dst>/    # expect no output

# 2. a real backup lands at the new path
docker logs poindexter-backup-hourly --since 5m   # expect "dump OK" + prune

# 3. the watcher can still see them
docker exec poindexter-brain-daemon ls /host-backups/auto

# 4. the worker can still write
docker exec poindexter-worker touch /home/appuser/.poindexter/backups/.probe
```

### Restore

**DB-1** in [`disaster-recovery.md`](./disaster-recovery): what to stop first, the
commands, and what to do about posts published since the dump.

## Volume backup — observability data (poindexter#890)

Tiers 1/2 above only ever touched Postgres. Nothing backed up the Docker
**named volumes** behind the observability stack — Grafana dashboards, Loki
logs, Prometheus's TSDB, Tempo traces, Pyroscope profiles, Langfuse's
ClickHouse trace store, pgAdmin's saved connections. A one-off manual sweep
(2026-05-07) left stale tarballs sitting next to the genuinely-current
`hourly`/`daily` dirs, which made a directory listing read as a working tier —
only the timestamps (and, for three of them, a literal 0 bytes even from that
run) gave it away.

`backup-volumes` closes that gap with a third compose service, same image:

| Service          | Cadence | Retention           | Path                                  |
| ---------------- | ------- | ------------------- | ------------------------------------- |
| `backup-volumes` | 24h     | 7 archives / volume | `~/.poindexter/backups/auto/volumes/` |

It needs no Docker socket. Every volume it protects is mounted **by name,
read-only**, at a fixed path under `/volumes/<label>` in
`docker-compose.local.yml`; the runner (`scripts/backup/run.sh`,
`BACKUP_TIER=volumes`) just walks whatever it's handed and `tar czf`s each one
into its own timestamped archive. Protecting another volume later is a
compose-only change — add a mount line, no script edit.

Postgres data volumes are deliberately never mounted here — a tar of a live
data directory is a torn snapshot that may not replay (that's what tiers 1/2
are for).

**The failure mode this exists to catch, and how it's caught:** a size
threshold cannot tell "this volume is genuinely empty" from "the mount failed
and the archive captured nothing" — both produce a valid, tiny gzip, which is
exactly how the three 0-byte tarballs above sat undetected for months. The
runner counts real files at the source _before_ tarring and compares against
what actually landed in the archive:

| Outcome                                       | Verdict                                                                                                             |
| --------------------------------------------- | ------------------------------------------------------------------------------------------------------------------- |
| 0 files at source, 0 in archive               | OK — genuinely empty volume                                                                                         |
| N>0 files at source, 0 in archive             | **FAIL** — archived nothing, alerts                                                                                 |
| tar exits 1 ("file changed while being read") | not a failure by itself — expected for live observability data; the file-count check above is what actually decides |
| tar exits ≥2                                  | **FAIL** — fatal (permission, disk, ...)                                                                            |

A failure on one volume doesn't stop the others in the same tick. Any failure
feeds the same generic `tick()`/`emit_alert()` path hourly/daily already use —
`backup_volumes_failed`, `critical` — so no new alert wiring exists for this
tier. Staleness (the service stopped running at all) is covered by a
container healthcheck exactly like the pg tiers', which means it's also
covered for free by the brain's existing `container_health_watch` probe (no
new probe code either).

The service runs as **root with every capability dropped except
`DAC_READ_SEARCH` and `DAC_OVERRIDE`**. The image's default `backup` user
cannot read volumes owned by other services' uids (Tempo is `0700` uid 10001,
pgAdmin uid 5050, ClickHouse uid 101), so until 2026-09-30 tar exited 2 on
three of the six volumes on every run and the tier alerted daily. The sources
stay read-only mounts, and a test fails if one is added without `:ro`.
Archives are root-owned, mode `0644`. Pyroscope archives from before 2026-12-30
are empty: its volume was mounted where the image never writes, and "0 files at
source" reads as a genuinely empty volume. The failure alert now says which tier's
tool failed: for `volumes` it names tar and the volumes, not `pg_dump`.

### Settings (`app_settings`)

| Setting                    | Default | Notes                                    |
| -------------------------- | ------- | ---------------------------------------- |
| `backup_volumes_enabled`   | `true`  | Skip ticks without stopping the loop     |
| `backup_volumes_interval`  | `24h`   | `<N>{s\|m\|h\|d}`                        |
| `backup_volumes_retention` | `7`     | Kept **per volume label**, independently |

### Small operator state (2026-12)

The six observability volumes were not the whole gap. The 2026-10-31 drive
loss took every named volume, and four more had no backup: the Uptime Kuma
monitors had to be re-entered by hand. `backup-volumes` now also archives
`grafana`, `uptime-kuma`, `alertmanager`, `postiz-uploads` and
`langfuse-minio`. Grafana and Uptime Kuma keep their state in a live SQLite
file, so one archive can catch a write mid-flight; the tier keeps seven.

`tests/unit/scripts/test_backup_coverage.py` reads the compose file and fails
on any named volume that is neither archived here, dumped as a database
(below), nor listed in that test with the reason it is left out. A new volume
cannot go unprotected without someone deciding so.

## Extra databases: everything that is not `poindexter_brain`

The hourly and daily tiers dump one database. Four others live in the stack
and had no backup until 2026-12: `langfuse` and `prefect` on the main
server, and the GlitchTip and Postiz servers (their data volumes are never
tarred, for the torn-snapshot reason above).

The `backup-daily` service now dumps each of them after its own dump, into
`~/.poindexter/backups/auto/databases/<label>_<timestamp>.dump`, pruned per
label to `backup_daily_retention`. The list is the `BACKUP_EXTRA_PG_TARGETS`
environment variable in `docker-compose.local.yml`, one entry per database:

```
label|host|port|user|database|NAME_OF_PASSWORD_ENV_VAR
```

It lives in the compose file because hosts and credentials are compose facts.
A host that does not resolve is a service the stack is not running (Postiz
without `--profile postiz`) and is skipped. A host that resolves and cannot
be dumped raises `backup_daily_failed`; the main dump has already been
written and pruned by then.

Restore one:

```bash
docker exec -i poindexter-glitchtip-db pg_restore \
    -U glitchtip -d glitchtip --clean --if-exists \
    < ~/.poindexter/backups/auto/databases/glitchtip_20261220T053017Z.dump
```

### Restore

```bash
# pick an archive for the volume you need
ls ~/.poindexter/backups/auto/volumes/ | grep ^grafana_

# restore into a stopped container's volume
docker run --rm \
    -v <target-volume>:/dest \
    -v ~/.poindexter/backups/auto/volumes:/src:ro \
    alpine sh -c 'cd /dest && tar xzf /src/grafana_20260925T120000Z.tar.gz'
```

## Media mirror: rendered video, thumbnails, music beds

Rendered media lives in a plain host folder (`~/.poindexter/video`), not a
database or a named volume, and no tier covered it. The 2026-10-31 drive loss
took all of it. Every video still waiting for review had to be re-rendered,
and the re-renders first came out without music, because the music bed each
task's render reads is a file in that same folder.

`backup-media` copies the folder to `~/.poindexter/backups/auto/media/video/`
every hour (`backup_media_interval`), new and changed files only. It is a
mirror, not an archive: the files are large, already compressed and never
change once written, so a nightly tarball would store the whole folder again
each time.

| Setting                    | Default | Notes                                                                     |
| -------------------------- | ------- | ------------------------------------------------------------------------- |
| `backup_media_enabled`     | `true`  | Skip ticks without stopping the loop                                      |
| `backup_media_interval`    | `1h`    | `<N>{s\|m\|h\|d}`                                                         |
| `backup_media_orphan_days` | `30`    | A file deleted from the source is removed from the mirror after this long |

A run counts as good only when every source file is in the mirror at the same
size. A copy that exits 0 but dropped or truncated a file (a full disk) raises
`backup_media_failed`.

**The mirror protects nothing unless the backup directory is on a different
physical drive than the video folder.** Check with `df` on both paths. To
mirror another folder, add a read-only mount under `/media-src/<label>` to the
`backup-media` service; the script walks whatever it is handed.

Restore is a plain copy back, then ownership for the worker's uid:

```bash
cp -a ~/.poindexter/backups/auto/media/video/. ~/.poindexter/video/
setfacl -R -m u:1001:rwx,d:u:1001:rwx ~/.poindexter/video
```

## Tier 2 — off-machine (optional, recommended)

Same-drive backups don't survive drive failure, theft, or ransomware.
Tier 2 streams a fresh, encrypted copy of the database **off-machine** to
any S3-compatible bucket (Backblaze B2, AWS S3, Cloudflare R2, MinIO) via
[restic](https://restic.net) — encrypted, deduplicated, retention-managed.
It costs little: 26 GB in December 2026, under 20 cents a month on B2.

### Setup wizard

```bash
poindexter backup setup
```

The wizard is **staged so nothing is saved until a real backup succeeds**:

1. **Append-only key check** (advisory) — probes whether the S3 key can
   `DeleteObject`. An append-only key (one that _cannot_ delete) is
   strongly recommended: a ransomed host can then write new snapshots but
   cannot destroy backup history. If the key is delete-capable the wizard
   warns and asks for explicit confirmation.
2. **`restic init`** — creates the encrypted repo.
3. **First backup (acceptance gate)** — streams a fresh
   `pg_dump -Z0 | restic backup --stdin` (the same shape the runner uses
   below), so this first snapshot shares the runner's `(host, stdin-filename)`
   parent key and the runner's very first tick dedupes against it instead of
   re-ingesting the whole dump. If the `poindexter-backup` image or the
   postgres network isn't available it falls back to a pinned-`restic` backup
   of the latest daily dump. Either way, if this fails _nothing is persisted_
   — you fix the problem and re-run.
4. **Encrypted persist** — writes the repo URL (plaintext) and the restic
   password + S3 key pair (encrypted via pgcrypto) to `app_settings`, then
   prints the restic password once for you to save offline.

> ### ⚠️ Save the restic password offline — now
>
> The wizard generates a high-entropy restic repository password and stores
> it encrypted in `app_settings`. **In a drive-failure / theft / ransomware
> event the database and this machine are gone**, so a copy that lives only
> in the DB is no copy at all. Write the printed password to your password
> manager / a fireproof safe. Without it the remote repo is **unrecoverable**
> — restic encryption with a lost password is final.

### The `backup-offsite` runner

`poindexter backup setup` configures an in-stack `backup-offsite` compose
service (alpine + restic, reusing `scripts/Dockerfile.backup`). On its cron
it:

- streams a fresh **uncompressed** `pg_dump --format=custom -Z0` straight
  into `restic backup --stdin` **for each database in
  `offsite_backup_databases`** (CSV, default `poindexter_brain`), stamping an
  `audit_log` heartbeat (`offsite_backup_succeeded`) per database;
- streams every database in `BACKUP_EXTRA_PG_TARGETS` (the same list the
  daily tier dumps: `langfuse`, `prefect`, GlitchTip, Postiz) as its own
  `<label>.dump` lineage. A label already named in `offsite_backup_databases`
  is skipped, so the two lists cannot write the same stream twice;
- ships the newest local archive of each volume named in
  `offsite_backup_volume_labels` (`--tag volumes`, stream
  `volume-<label>.tar`). The archive is gunzipped on the way in, for the same
  reason the dump is `-Z0`: restic dedupes an uncompressed tar from one day to
  the next, while a gzip stream looks entirely new every night. Empty (the
  default) ships none, so the multi-GB telemetry volumes stay local unless you
  list them. A listed label with no archive raises a warning;
- backs up the **config surface** as a second snapshot in the same repo
  (`--tag config`), stamping `offsite_config_backup_succeeded`;
- **verifies coverage every tick** — that each path in
  `offsite_backup_verify_config_artifacts` (default
  `/config/poindexter/bootstrap.toml`) is actually present in that newest
  config snapshot and hashes the same as the on-disk file — stamping
  `offsite_config_coverage_verified`;
- once a week runs `restic check --read-data-subset=<pct>%` against the
  remote to catch **bit-rot**, stamping `offsite_backup_verified`.

> **Each database gets its own `<db>.dump` stream path.** restic picks a
> parent snapshot by `(host, paths)`, so the `--stdin-filename` _is_ the
> identity of the lineage. Sharing one filename across databases would make
> every night's dump look like a total rewrite of the previous database's.
> For the same reason the default stays `poindexter_brain` alone: widening
> the list adds lineages, it never renames the existing one.
>
> **One failing database does not stop the others**, and does not suppress
> the config snapshot or the coverage check — those need only a reachable,
> writable repo, and the coverage check matters _more_ on a bad night, not
> less. Each failed database raises its own critical alert naming itself.

> **Why coverage verification is separate from `restic check`
> (poindexter#891).** They are different claims, and only one of them
> expires. `restic check` proves the repo's stored bytes are **readable**. It
> cannot notice that `bootstrap.toml` stopped being **among** them — which is
> what happens when a credential rotates, a mount is dropped, or one glob in
> `offsite_backup_config_excludes` is widened. The config backup keeps saving
> cleanly, `restic snapshots` keeps reporting fresh daily snapshots
> (truthfully — the databases really are fresh), and the repo goes on
> reporting healthy while the property it is trusted for has quietly stopped
> being true. The useful alarm is **"your backup stopped being sufficient"**,
> not "your backup stopped running". A missing artifact is `critical` (it
> never self-heals); a hash mismatch is `warning` (a copy exists, and the
> config backup runs immediately before the check, so a single tick's
> mismatch is usually a mid-tick edit).
>
> The artifacts are secret-bearing, so their contents are piped straight into
> `sha256sum` and never logged, quoted into an alert, or written to a temp
> file. Only 12-character hash **prefixes** are logged — a one-way digest is
> not content, and it is what makes "which version is stored" answerable when
> the check fires.

> **Why the config snapshot exists (poindexter#889).** Until 2026-08-27 this
> runner shipped exactly one thing — a `pg_dump`. Everything else that is
> irreplaceable rode **only** on the Tier 3 DR USB job: `~/.poindexter`
> (whose `bootstrap.toml` holds `poindexter_secret_key`) and `~/.claude`
> (the memory tree). When that USB drive was removed, every copy of the
> secret key collapsed onto a single partition — and #889 is exactly the
> trap that springs then: **lose that key and the encrypted `app_settings`
> rows holding this repo's own restic password and S3 credentials cannot be
> decrypted, so the healthy DB snapshot becomes unopenable.** The config
> snapshot closes the partial-loss case (disk dies, credentials survive
> off-machine). It does _not_ by itself break the #889 cycle — opening the
> repo still requires the restic password held out-of-band, so
> [Store the offsite credentials OFF the machine](#-store-the-offsite-credentials-off-the-machine)
> remains mandatory, not optional. restic encrypts at rest, so shipping
> secret-bearing config here is defensible; it is the same content the USB
> tier already carried.
>
> The compose files bind `~/.poindexter` → `/config/poindexter` and
> `~/.claude` → `/config/claude`, both **read-only**. The runner excludes the
> derived bulk (Tier 1 dumps, rendered video/images, the deploy clone,
> venvs, logs). A configured path that isn't mounted is skipped with a
> warning; **all** paths missing raises a `warning` alert rather than
> reporting an empty success. A config-backup failure is warning-level and
> non-fatal — the DB snapshot has already succeeded by then, so prune/verify
> still run.
>
> **Why `backup-offsite` runs as a different user than its siblings.** The
> config surface is `0700`/`0600` owned by the **host** user, so the image's
> built-in uid cannot even traverse it. `backup-offsite` therefore carries
> `user: "${POINDEXTER_HOST_UID:-1000}:${POINDEXTER_HOST_GID:-1000}"`, and
> `start-stack.sh` derives those from `id -u`/`id -g` so they are correct on
> any host rather than correct by coincidence (pin them explicitly with
> `poindexter_host_uid` / `_gid` in `bootstrap.toml` if you need to — an
> already-set value always wins). `backup-hourly`/`backup-daily` deliberately
> keep the image uid: their `hourly/` and `daily/` dump directories are owned
> by it, so rebuilding the shared image with a different `HOST_UID` would
> break Tier 1 writes. Because the host uid cannot write the image's
> `/var/cache/restic`, this service also sets `RESTIC_CACHE_DIR=/tmp/restic-cache`
> — a per-run index optimisation, not state.
>
> Get this wrong and the runner says so: a mounted-but-unreadable path raises
> a `warning` alert and is never handed to restic. That guard matters because
> **restic exits 3 on unreadable content but still SAVES A SNAPSHOT**
> (`processed 0 files ... snapshot saved`, verified on 0.16.4) — so
> `restic snapshots --tag config` would otherwise list reassuring entries
> containing nothing. **Verify this backup with `restic ls`, never by snapshot
> existence or exit code.**
>
> **Measured payload (2026-12-26), and the knob to turn if the repository grows:**
>
> | Path            | After excludes |
> | --------------- | -------------- |
> | `~/.poindexter` | about 50 MB    |
> | `~/.claude`     | 2.3 GB         |
>
> The `~/.claude` figure is almost all session transcripts under `projects/`; the
> part that can't be replaced (the `memory/` trees) is a few megabytes.
> Transcripts are write-once, so restic dedupes them and each later snapshot
> adds only new files — but `offsite_backup_prune_enabled` defaults to
> `false` (append-only posture), so that lineage grows without bound. The
> repository passed B2's free 10 GB and stood at 26 GB on 2026-12-26 (499
> snapshots), which is cheap to pay for. If you want it smaller, the first trim is
> adding
> `/config/claude/projects` to `offsite_backup_config_excludes` — a
> single-row settings change, no deploy — which keeps `settings.json`,
> plugins, and agent memory while dropping the transcript bulk. Note this
> also drops the per-project `memory/` trees, so pair it with a separate
> backup of those if you take it.

> **Why an uncompressed dump, not `restic backup` of the Tier 1 files?**
> Tier 1 writes `pg_dump --format=custom` (zlib-compressed). restic dedupes
> and compresses via content-defined chunking, and compressed bytes defeat
> both — a one-row change reshuffles the whole compressed stream, so every
> daily dump reads as 100% new data. Measured 2026-07-11: **1.01× restic
> compression, ~150–230 MiB added per dump, repo at 8.3 GiB across 62
> snapshots after 25 days** (append-only, never pruned) — on track to
> breach B2's 10 GB free cap in ~1–2 weeks. Feeding restic an **uncompressed**
> dump lets it dedupe the ~unchanged bulk day-over-day and compress its own
> packs, so the repo holds near the live DB size (~1 GB) regardless of
> snapshot count. The runner takes its own dump (it already has psql/pg_dump
> connectivity) rather than re-reading Tier 1's files, so Tier 1's dumps,
> retention, and restore-test are left untouched. `set -o pipefail` surfaces
> a mid-stream `pg_dump` failure even if restic exits 0 on the truncated
> input, so a half-streamed dump alerts instead of saving a short snapshot.
>
> This change slows growth going forward; it does **not** shrink the existing
> repo. To reclaim space already stored under the old scheme, prune once (see
> below) or start a fresh repo path.

`start-stack.sh` decrypts the three secrets into a git-ignored
`.poindexter-backup-offsite.env` on every `up`/restart, so the runner picks
up credentials without any `.env` you maintain by hand.

### Append-only posture (ransomware resilience)

The runner is **backup-only** — it never issues `restic forget`/`prune`
(which delete objects), so a write-only S3 key (no `deleteFiles`) is
sufficient and is the recommended configuration. With the streamed
uncompressed dump above, each snapshot adds only what changed. The repository
still grows, because nothing is ever pruned: plan for a few GB a month.

**Do NOT bound a restic repo with a raw age-based bucket lifecycle rule.**
restic stores data in immutable pack files that stay referenced by future
snapshots indefinitely; a "delete objects older than N days" lifecycle rule
deletes live packs and **corrupts the repo**. The only safe way to reclaim
space is restic's own `forget --prune`, which needs a delete-capable key —
enable it via the `offsite_backup_prune_enabled` escape hatch (default
`false`). To keep the ransomware guarantee while using a delete-capable key,
put the bucket under **Object Lock / WORM** (a compliance-mode retention
window bounds how long a compromised host could hold deletion off), or run
the prune from a separate trusted context. See the B2 reclaim steps in the
2026-07 offsite-dedup PR for the recommended one-time cleanup.

**Before relying on `forget --prune` to reclaim space, confirm the bucket
has a _version-expiry_ lifecycle rule — a different setting from the
age-based rule warned against above.** `forget --prune`'s deletes only hide
the current version of an object; B2 keeps every prior version of every
object indefinitely unless told otherwise, so without a rule expiring
hidden/previous versions, the "reclaimed" space stays fully billed and fully
counted against the Daily Storage Cap. (Confirmed 2026-07-16: a prune took
restic's own view from 62 snapshots/8.3 GiB down to 16/1.8 GiB, but B2's
reported usage stayed at 10.1 GB — the whole gap was retained hidden
versions.) Set the bucket's file-lifecycle setting to **"Keep only the last
version of the file"** — this only purges already-hidden versions and never
touches a live/current object, so it's safe to apply even with snapshots
still referencing other files in the same bucket.

### Operator commands

```bash
poindexter backup status      # repo + last-backup / last-verify ages
poindexter backup run         # one full offsite pass now, in the backup-offsite container
poindexter backup verify      # restic check --read-data-subset now
poindexter backup snapshots   # list remote snapshots
```

### ⚠️ Store the offsite credentials OFF the machine

**A backup you cannot open is not a backup.** The offsite repository's
credentials are stored as encrypted `app_settings` rows
(`offsite_backup_restic_password`, `offsite_backup_s3_access_key_id`,
`offsite_backup_s3_secret_access_key`) — that is, **inside the database the
backup contains** — and the key that decrypts them (`poindexter_secret_key`)
lives in `~/.poindexter/bootstrap.toml`.

Since 2026-08-27 that file **is** carried offsite, in the `--tag config`
snapshot, and the coverage check above asserts every tick that it still is. So
once you can _open_ the repo, the master key comes back with it. What the
config snapshot does **not** do is get you in: opening the repo still needs the
restic password and S3 credentials, and those live encrypted inside the very
database the repo contains. That is the #889 cycle, and only an out-of-band
copy breaks it.

So after a total loss the only surviving artifact is the restic repository, and
opening it requires two values that existed only on the machine you lost:

| Needed to open the repo                      | Where it lives today           | Survives total loss?                                               |
| -------------------------------------------- | ------------------------------ | ------------------------------------------------------------------ |
| restic password                              | encrypted `app_settings` row   | ❌ inside the backup                                               |
| S3 access key id / secret                    | encrypted `app_settings` rows  | ❌ inside the backup                                               |
| `poindexter_secret_key` (decrypts the above) | `~/.poindexter/bootstrap.toml` | ✅ in the `config` snapshot — but only readable _after_ you are in |

This is easy to miss because **every signal stays green**: `backup run` succeeds,
snapshots are created and retained, `backup verify` passes, and the coverage
check confirms the master key is in the repo. Those prove the repo is
_writable, intact, and sufficient_ — never that it is _reachable without this
machine_. No check running on this machine can prove that, because every one of
them authenticates with credentials this machine already has.

**Copy the restic password, the S3 key pair, and the repository URL into a
password manager (or print them) the day you run `backup setup`.**

### Recovery drill — prove you can actually get back in

```bash
export RESTIC_PASSWORD=... AWS_ACCESS_KEY_ID=... AWS_SECRET_ACCESS_KEY=...
poindexter backup verify-recovery --repository s3:https://s3.us-east-005.backblazeb2.com/my-bucket
```

`verify-recovery` reads **nothing** from this install — not the database, not
`bootstrap.toml`, not `app_settings`. You supply the credentials you keep
off-machine and it lists the snapshots they can open. Any option you omit is
prompted for with hidden input, so nothing lands in shell history.

A pass means the recovery path is real. A failure means you have just found out
your backup is unrecoverable _while you still have a working machine to fix it
from_ — which is the entire point of running it. Run it from a different machine
for a true drill; running it here still proves the credentials are correct and
complete, which is the part that actually gets missed.

Re-run it after any credential rotation, and periodically regardless — a backup
is only proven by a recovery drill performed without access to the source
machine.

### Settings (`app_settings`)

All Tier 2 tunables are DB-backed (seeded every boot, so they reach
existing deployments — only the three secrets are written by the wizard):

| Setting                                          | Default                             | Notes                                                                                                                                |
| ------------------------------------------------ | ----------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------ |
| `offsite_backup_enabled`                         | `true`                              | Master switch for the runner                                                                                                         |
| `offsite_backup_interval`                        | `24h`                               | Backup cadence (`<N>{s\|m\|h\|d}`)                                                                                                   |
| `offsite_backup_source_tier`                     | `daily`                             | Snapshot `--tag` only (advisory since the 2026-07 streamed-dump change; the runner dumps live, no longer reads a Tier 1 dir)         |
| `offsite_backup_repository`                      | _(set by wizard)_                   | `s3:https://<endpoint>/<bucket>/<path>`                                                                                              |
| `offsite_backup_s3_region`                       | _(set by wizard)_                   | SigV4 signing region — required for non-us-east-1 buckets (e.g. B2 `us-east-005`); the wizard derives it from the endpoint           |
| `offsite_backup_restic_host`                     | `poindexter`                        | Stable `restic backup --host` — container hostnames change on recreate, which would break parent-snapshot selection                  |
| `offsite_backup_restic_image`                    | `restic/restic:0.16.4`              | Pinned restic image for the wizard and the CLI. The nightly runner has its own, newer one; they read the same repository             |
| `offsite_backup_config_enabled`                  | `true`                              | Master switch for the second (`--tag config`) snapshot — bootstrap.toml + the memory tree (poindexter#889)                           |
| `offsite_backup_config_paths`                    | `/config/poindexter,/config/claude` | CSV of **in-container** mount points (not host paths); bound read-only by the compose files                                          |
| `offsite_backup_config_excludes`                 | _(see defaults)_                    | CSV of restic `--exclude` patterns — the derived bulk (dumps, video, images, deploy clone, venvs, logs)                              |
| `offsite_backup_volume_labels`                   | _(empty)_                           | CSV of volume labels under `auto/volumes/` to ship offsite, e.g. `grafana,uptime-kuma,alertmanager,postiz-uploads`. Empty ships none |
| `offsite_backup_keep_daily`                      | `7`                                 | Retention (only applied if pruning is enabled)                                                                                       |
| `offsite_backup_keep_weekly`                     | `4`                                 |                                                                                                                                      |
| `offsite_backup_keep_monthly`                    | `6`                                 |                                                                                                                                      |
| `offsite_backup_prune_enabled`                   | `false`                             | Escape hatch — re-enables delete-bearing `forget`/`prune`                                                                            |
| `offsite_backup_verify_enabled`                  | `true`                              | Weekly `restic check`                                                                                                                |
| `offsite_backup_verify_interval_hours`           | `168`                               | Verify cadence (168h = weekly)                                                                                                       |
| `offsite_backup_verify_read_data_subset_percent` | `5`                                 | Fraction of pack data re-read each verify (bit-rot scan)                                                                             |
| `offsite_backup_max_age_hours`                   | `26`                                | Staleness threshold for the brain watch (24h cadence + slack)                                                                        |
| `offsite_backup_watch_enabled`                   | `true`                              | Brain auto-retry watch master switch                                                                                                 |
| `offsite_backup_watch_max_retries`               | `2`                                 | Cumulative restarts across cycles before escalation                                                                                  |
| `offsite_backup_watch_retry_delay_seconds`       | `120`                               | Wait between `docker restart` and the post-restart re-read                                                                           |

The three secrets — `offsite_backup_restic_password`,
`offsite_backup_s3_access_key_id`, `offsite_backup_s3_secret_access_key` —
are `is_secret=true` (pgcrypto-encrypted) and are written by the wizard, not
seeded.

### Brain offsite-backup watch (auto-retry before paging)

`poindexter/brain/offsite_backup_watch.py` (poindexter#386) is the self-heal layer for
the offsite tier — a sibling of `backup_watcher` with one difference: its
freshness source is the `audit_log` heartbeat (`offsite_backup_succeeded`), a
**creds-free** DB read, so the brain never touches the restic password. Each
cycle it reads the heartbeat age; if it's past `offsite_backup_max_age_hours`
it `docker restart`s `poindexter-backup-offsite`, waits, and re-reads. After
`offsite_backup_watch_max_retries` cumulative failures it emits a firing
`offsite_backup_stale` alert (`critical`) and stops kicking. Unlike
`backup_watcher` — which leans on the runner's own failure alert plus the
Tier 1 healthcheck — the offsite tier has no other alert source for a dead
runner, so this watch emits its own firing alert on escalate.

### Restore from the remote

When the machine is gone, restore from the remote repo with the offline
restic password — see the **DB-4** runbook in
[`disaster-recovery.md`](./disaster-recovery). Do not use `restic restore latest`:
the newest snapshot of a night is the configuration, not the database.

## Failure handling

The runner inserts a row into `alert_events` (severity=critical) on
any non-zero exit. The brain daemon's `alert_dispatcher` poll picks it
up on its 30s sweep and routes through the same Telegram (critical) +
Discord (warning) pipeline Grafana alerts use — one notification surface,
not three. The alert description includes a truncated tail of restic's
actual stderr, not just the exit code, so the real cause (credentials,
network, a B2 cap) doesn't require digging through `docker logs
poindexter-backup-offsite` to find. A subsequent successful backup
auto-resolves the firing row via `poindexter/brain/offsite_backup_watch.py`'s
fresh-heartbeat check, the same way it already resolves `offsite_backup_stale`.

If the failure is "postgres is unreachable", the alert insert itself
will fail (chicken-and-egg). The container's healthcheck catches that
case: it flips to unhealthy if the latest hourly dump is > 90 minutes
old, which Grafana surfaces directly via the standard container-down
alert path.

### Brain backup-watcher (auto-retry before paging)

`poindexter/brain/backup_watcher.py` (Glad-Labs/poindexter#388) sits between a
backup failure and the operator's phone. Every cycle it stats the
newest dump in each tier; if either is past its threshold it
`docker restart`s the relevant container, waits the configured delay,
and re-stats. When a fresh dump appears it writes a
`status='resolved'` row to `alert_events` so the dispatcher pages the
operator with `[RESOLVED · ...]` instead of leaving them wondering. If
the retry budget is exhausted without recovery, the watcher backs off
and lets the original firing alert stand — the operator still gets
paged, just on the actual problem rather than on a transient hiccup.

| Setting                                 | Default              | Notes                                                      |
| --------------------------------------- | -------------------- | ---------------------------------------------------------- |
| `backup_watcher_enabled`                | `true`               | Master switch                                              |
| `backup_watcher_poll_interval_minutes`  | `5`                  | Cadence; matches the brain cycle                           |
| `backup_watcher_hourly_max_age_minutes` | `90`                 | Hourly staleness threshold (matches container healthcheck) |
| `backup_watcher_daily_max_age_hours`    | `26`                 | Daily staleness threshold (24h cadence + 90 min slack)     |
| `backup_watcher_max_retries`            | `2`                  | Cumulative across cycles before escalation                 |
| `backup_watcher_retry_delay_seconds`    | `120`                | Wait between `docker restart` and the post-restart re-stat |
| `backup_watcher_backup_dir`             | `/host-backups/auto` | The backup folder as the brain's container sees it         |
| `backup_watcher_sentinel_dir`           | `/host-backup-logs`  | Container path of the sentinel scan dir (#444)             |

### dr-backup sentinel surfacing (#444)

The host-side dr-backup scripts at `~/.poindexter/scripts/dr-backup/`
write a `dr-backup-*-failed.sentinel` file under `~/.poindexter/logs/`
when both:

1. the script itself failed (non-zero exit), AND
2. the script's primary Telegram alert path failed too (creds missing,
   postgres down, network broken).

The sentinel is the second line of defense — the assumption is that
brain's backup-watcher will pick it up on its next sweep and surface
the failure through whatever channel still works.

`poindexter/brain/backup_watcher.py` scans the configured `backup_watcher_sentinel_dir`
each cycle and inserts a firing `alert_events` row for every sentinel it
finds, named `dr_backup_hourly_failed` or `dr_backup_daily_failed`. The
fingerprint embeds the sentinel's `ts` field so re-scans of the same
sentinel dedup — the operator gets exactly one page per failure
incident, not one per probe cycle. Cleanup is owned by the script side
(it `rm`s its own sentinel on the next successful run), so brain never
deletes files it didn't write.

The bind mount `~/.poindexter/logs:/host-backup-logs:ro` in
`docker-compose.local.yml` (under the `brain-daemon` service) is what
exposes the sentinel directory inside the container. If you change
`backup_watcher_sentinel_dir`, change the mount target to match.

> **⚠️ The sentinel only covers script failures, not the script never
> running.** A sentinel is written _by_ the dr-backup script, so anything
> that stops the script from starting is invisible to this path. The
> systemd units carry `RequiresMountsFor=/mnt/dr-usb`, and the fstab entry
> carries `nofail` — so with the USB drive absent the unit fails at the
> _dependency_ level, the script never executes, no sentinel is written, and
> the brain sees nothing at all. This is not hypothetical: it hid a dead
> Tier 3 for at least a week in August 2026, visible only as hourly
> `Dependency failed` lines in `journalctl`. If you rely on Tier 3, monitor
> the _timer_, not just the sentinel.

### Tier 3 (DR USB) — PARKED 2026-08-27

The DR USB timers are **deliberately disabled**, not broken: the stick was
failing and was removed pending a replacement drive. `systemctl list-timers`
will not show them, and that is the expected state — do not page on it.

```bash
systemctl disable --now poindexter-dr-backup.timer poindexter-dr-backup-hourly.timer
```

The unit files stay installed at `/etc/systemd/system/`, so re-arming on the
replacement drive is one command (after adding the new UUID to `/etc/fstab`
at `/mnt/dr-usb`):

```bash
sudo systemctl enable --now poindexter-dr-backup.timer poindexter-dr-backup-hourly.timer
```

**What parking costs you:** Tier 3 was the only tier covering `~/.poindexter`
and `~/.claude` until the Tier 2 config snapshot above was added on the same
day. With that in place, the config surface is still backed up off-machine
daily — but Tier 3 remains the only _local, offline_ copy, and offline is the
tier that survives a credential compromise or an account lockout. Treat the
replacement drive as owed work, not optional.

### Restore test (does the dump actually restore?)

`poindexter/brain/restore_test_probe.py` (Glad-Labs/poindexter#441) is the layer that
proves a dump _restores_, not just that it's _fresh_. Once per
`restore_test_interval_hours` (default 24h) the brain picks the newest dump
under `/host-backups/auto/daily/`, spins a throwaway `pgvector/pgvector:pg16`
container, `pg_restore`s the dump, re-runs the production migration runner
against it (`migrations_smoke.py`, via `docker exec` into the worker), asserts
the critical tables (`posts`, `app_settings`, `audit_log`) survived with rows
and `schema_migrations` is populated, then tears the throwaway down.

A **verification** failure (corrupt dump, empty table, smoke failure) pages at
`error` — "your latest backup may be corrupt". An **infra** failure (docker
unreachable, no dump found) is `warning` — Discord only, so a transient hiccup
that merely prevented the test doesn't train you to ignore Telegram. State
(last-run time) lives in `audit_log`, so a brain restart doesn't re-trigger the
heavy run. No new compose mounts — it reuses the docker socket and the
read-only `/host-backups` mount already wired for the backup-watcher.

| Setting                                 | Default                        | Notes                                      |
| --------------------------------------- | ------------------------------ | ------------------------------------------ |
| `restore_test_enabled`                  | `true`                         | Master switch                              |
| `restore_test_interval_hours`           | `24`                           | Daily cadence                              |
| `restore_test_backup_dir`               | `/host-backups/auto`           | Brain's read-only mount                    |
| `restore_test_tier`                     | `daily`                        | Subdir to read dumps from                  |
| `restore_test_postgres_image`           | `pgvector/pgvector:pg16`       | Must match prod (pgvector extension)       |
| `restore_test_run_migrations_smoke`     | `true`                         | Disable the cross-container smoke if flaky |
| `restore_test_critical_tables`          | `posts,app_settings,audit_log` | Comma-separated; name-validated            |
| `restore_test_min_row_count`            | `1`                            | Per-table floor                            |
| `restore_test_pg_ready_timeout_seconds` | `60`                           | Throwaway readiness wait                   |
| `restore_test_restore_timeout_seconds`  | `300`                          | `pg_restore` cap                           |
| `restore_test_smoke_timeout_seconds`    | `180`                          | migrations_smoke cap                       |

## Operational hygiene

- Disk, measured 2026-12-26 on the operator host:

  | Folder       | Holds                         | Size   |
  | ------------ | ----------------------------- | ------ |
  | `hourly/`    | 24 dumps of about 360 MB      | 8.7 GB |
  | `daily/`     | 7 dumps                       | 2.5 GB |
  | `volumes/`   | 7 archives each of 11 volumes | 137 GB |
  | `databases/` | 7 dumps each of 6 databases   | 0.2 GB |
  | `media/`     | one mirror                    | 0.6 GB |

  Nearly all of it is the volume tier. Lower `backup_volumes_retention` first if
  the disk fills.

- Healthcheck cadence: hourly tier is checked every 5 min; daily
  every 30 min. Both with 90-min staleness slack to avoid flapping
  during the legitimate gap between tick and rotation.
- Logs land in Docker's container log (visible via
  `docker logs poindexter-backup-hourly`). Promtail ships them to
  Loki for Grafana queries.
