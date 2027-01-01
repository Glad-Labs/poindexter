# How Poindexter itself is tested and deployed

This page describes how the Poindexter project is tested and how a merged change
reaches [gladlabs.io](https://www.gladlabs.io) and the machine that runs the
pipeline. It is for contributors who want to know why a pull request is red, and
for the operator of that machine.

**If you self-host Poindexter, you don't need any of this.** See
[If you're self-hosting](#if-youre-self-hosting-poindexter) at the end.

| I want to…                                | Go to                                                                           |
| ----------------------------------------- | ------------------------------------------------------------------------------- |
| know which checks block a merge           | [Required checks](#required-checks)                                             |
| know why the public repo is behind or red | [The public mirror](#the-public-mirror)                                         |
| find out why the website did not update   | [The website](#the-website-vercel)                                              |
| check that a merge is running             | [Is my change live?](#is-my-change-live)                                        |
| deploy now instead of waiting             | [Deploy now](#deploy-now)                                                       |
| undo a bad deploy                         | [Rolling back](#rolling-back)                                                   |
| understand a deploy that never finishes   | [A rebuild that outlives a deploy pass](#a-rebuild-that-outlives-a-deploy-pass) |

## The flow

```
Glad-Labs/poindexter (private, source of truth)
    │
    ├─→ GitHub Actions          checks on every pull request and push to main
    │
    ├─→ Vercel                  builds the website on every push to main
    │       └─→ www.gladlabs.io
    │
    ├─→ the operator's machine  pulls main every 10 minutes and restarts
    │                           or rebuilds what changed
    │
    └─→ Glad-Labs/poindexter    public copy with private files removed,
            │                   pushed on every push to main
            ├─→ its own checks
            └─→ PyPI, on a version tag
```

Nothing deploys from the public repository. It publishes packages only.

## Required checks

A pull request cannot merge into `main` until these pass:

| Check                                       | Workflow                     | What it proves                                                       |
| ------------------------------------------- | ---------------------------- | -------------------------------------------------------------------- |
| `test-backend`                              | `unit-tests.yml`             | Backend unit tests, and the lints that need the backend installed    |
| `migrations-smoke`                          | `migrations-smoke.yml`       | Every migration applies to an empty database; settings seeds agree   |
| `mcp-server-tests`                          | `mcp-server-tests.yml`       | The MCP server's own tests                                           |
| `backend-lint`, `syntax-check`              | `python-lint.yml`            | Ruff                                                                 |
| `semgrep`                                   | `semgrep.yml`                | No new static-analysis finding                                       |
| `public-mirror-safety`                      | `public-mirror-safety.yml`   | Nothing private would be published                                   |
| `docs-link-rot`                             | `docs-link-rot.yml`          | Links between docs resolve                                           |
| `phantom-poindexter-set`                    | `phantom-poindexter-set.yml` | Docs use `poindexter settings set`, not a command that doesn't exist |
| `cloudflare-workers`                        | `cloudflare-workers.yml`     | The Cloudflare Workers' tests and types                              |
| `gitleaks — secret scan`                    | `security.yml`               | No credential in the change                                          |
| `Trivy — filesystem vuln scan`              | `security.yml`               | No fixable high or critical vulnerability in a lockfile              |
| `Trivy — Dockerfile + IaC config`           | `security.yml`               | Dockerfile and compose settings                                      |
| `Lint third-party Actions for SHA pins`     | `security.yml`               | Actions are pinned to a commit                                       |
| `Lint shell + PowerShell scripts`           | `security.yml`               | Line endings and encoding                                            |
| `poetry check --lock (src/cofounder_agent)` | `security.yml`               | The lockfile matches `pyproject.toml`                                |

Branch protection is the authority for this list. Read it with:

```bash
gh api repos/Glad-Labs/poindexter/branches/main/protection/required_status_checks -q '.contexts[]'
```

A branch does not have to be up to date with `main` to merge. Two changes that
each pass alone can therefore fail together on `main`.

### Checks that run but don't block

They run only when their files change: `integration-db` (tests against a real
Postgres), `docker-build`, `jest-unit` and `playwright-e2e` (the website),
`console-unit`, `ports-lint`, `grafana-panels-lint`, `rerank-import-guard`,
`regen-services-doc`, `starter-build` and `quickstart-e2e` (the README quick
start, about an hour). `type-check` runs on every pull request.

A red one still means something is broken. It just can't stop the merge.

### Scheduled workflows

| Workflow                     | When (UTC)    | What it does                                                         |
| ---------------------------- | ------------- | -------------------------------------------------------------------- |
| `regen-app-settings-doc.yml` | daily 06:13   | Opens a PR when `docs/reference/app-settings.md` is out of date      |
| `sync-claude-md.yml`         | daily 06:17   | Opens a PR when file and test counts have moved                      |
| `benchmarks.yml`             | daily 07:00   | Performance benchmarks                                               |
| `release-please.yml`         | daily 08:00   | Batches the day's commits into one version                           |
| `console-contract-drift.yml` | daily 08:00   | Checks the console against the running API                           |
| `unit-tests.yml`             | daily 09:00   | The full suite with coverage                                         |
| `runner-healthcheck.yml`     | every 6 hours | Moves jobs to GitHub's runners when the self-hosted ones are offline |
| `playwright-e2e.yml`         | Monday 06:00  | Browser tests, including read-only checks of the live site           |
| `security.yml`               | Monday 06:17  | Every scan, regardless of what changed                               |
| `quickstart-e2e.yml`         | Monday 07:23  | The README quick start from nothing                                  |

A failing schedule blocks nobody, so the brain watches them: see
[Watching the schedules](#watching-the-schedules).

### Adding or changing a check

- **A required check must always report.** A workflow with a top-level `paths:`
  filter doesn't run on an unrelated pull request, so its check never appears
  and the merge waits forever. Let the workflow start every time and skip the
  expensive job with `if:` instead. GitHub counts a skipped job as passed.
- **A check that looked at nothing has not passed.** Every lint in `scripts/ci`
  fails when its folder is missing or it read no files
  (`scripts/ci/lib_scan_floor.py`).
- **A noisy scanner becomes a ratchet.** Bandit, semgrep and mypy compare against
  a stored baseline and fail only on something new. They never open issues.
- **Every test folder needs a step.** `test-backend` runs pytest one folder at a
  time. `scripts/ci/unit_test_dirs_lint.py` fails when a test file is in a folder
  no step names, and prints the step to paste. It covers
  `src/cofounder_agent/tests/unit/` and the repo-root `tests/`.
- **A docs-only change skips the slow steps.** `test-backend` decides from the
  changed paths, in its `detect-changes` step. A test that reads a new kind of
  file needs that file's path added there.

### Type checking

`type-check` runs `scripts/ci/mypy_lint.py`, which compares mypy's errors with
`scripts/ci/mypy_baseline.json`. The baseline counts errors per file and per
error code, so moving a line changes nothing and a new kind of error can't hide
behind a fixed one.

```bash
npm run type:check:ratchet                                # what CI runs
python scripts/ci/mypy_lint.py --update-baseline          # after fixing errors; only ever lowers counts
```

- **It failed:** fix the new error, or silence a false positive on its line with
  `# type: ignore[<code>]  # <why>`.
- **You moved a file, or upgraded mypy:** add `--allow-growth`, and say which in
  the commit message.
- **Run it in the backend's Python environment.** Without the backend's packages
  mypy treats every library as "any type" and reports different errors.

The repo-root `pyproject.toml` holds the only mypy configuration.

### Secret scanning

`gitleaks` scans every change with `.gitleaks.toml`: the standard rules plus one
for GitHub's newer app tokens, which the standard rule does not match. The same
job runs `scripts/ci/gitleaks_canary.py`, which plants known fake credentials and
fails if the scanner misses one. If the canary fails after an upgrade, check its
sample still looks like a real credential before you change a rule.

Why GitHub's own alert list can disagree with a green Trivy check is in
[dependency-alerts.md](dependency-alerts.md).

### Coverage

Coverage is measured by the nightly `unit-tests.yml` run and by a manual one, not
on pull requests, because it roughly doubles the run time. The percentage is
printed in the `Coverage report` step and kept as the `coverage.xml` artifact. It
is information, not a gate: the run fails only below 1%, which means nothing was
measured.

### Where the jobs run

Most jobs use the repository variable `CI_RUNNER`. When it is set they run on the
operator's own runners, otherwise on GitHub's. `runner-healthcheck.yml` sets and
clears it, and re-queues jobs that were waiting for a runner that went offline.
There are few self-hosted runners, so many pull requests at once means a queue,
not a fault.

## The public mirror

`Glad-Labs/poindexter` is updated from the private repository on every push to
`main`, in about 30 seconds, by
`.github/workflows/sync-to-public-poindexter.yml`. The filter is
`scripts/sync-to-github.sh`. It removes private folders, rewrites a few operator
names and addresses, and stops if its leak check finds anything left.

- **To keep one commit private for now**, put `[skip-public-sync]` in its message.
  The next push without it publishes the whole filtered tree, so this delays a
  change and does not hide it.
- **Each sync adds one snapshot commit** on top of the mirror's own history. No
  commit from the private repository is pushed, so commit messages and links to
  single commits don't appear there. The changelog and the releases say what
  changed.
- **The sync stops if the two histories share a commit.** Don't work around that.
- **Keep the `glad-labs-mirror-sync` app in the ruleset's bypass list.** Without it
  the required checks block every sync.
- **Never edit the mirror directly.** The next sync overwrites it.

### When the sync fails

It opens one issue on `glad-labs-stack` and closes it on the next good run. The
run log says which of three things happened:

| The log says                                                        | Cause                                          | Fix                                                         |
| ------------------------------------------------------------------- | ---------------------------------------------- | ----------------------------------------------------------- |
| `[sync] Leak guard FAILED`                                          | Our own check found something private          | Reword it, or add the file to `_STRIP_FILES`                |
| `GH013: Repository rule violations` / `Push cannot contain secrets` | GitHub found text that looks like a credential | Reword it, or strip the file in `scripts/sync-to-github.sh` |
| `403` / `not authorized` on the push                                | The `glad-labs-mirror-sync` app lost access    | Give its installation Contents and Workflows write again    |

The second can happen right after `[sync] Leak guard passed`. They are different
checks. Don't use GitHub's "allow this secret" link: it publishes the value.

### Lints also run on the mirror

On the mirror, pytest only collects tests, but every lint step runs for real on
the stripped files. A lint whose answer depends on which files exist can pass here
and fail there.

- A lint that must behave differently there asks
  `scripts/ci/lib_public_mirror.py`.
- No lint, baseline or allowlist may name a stripped file. The name itself is what
  must stay private.
- `test-backend` runs the real filter and then every mirror lint, so a change that
  would turn the mirror red can't merge. Reproduce one lint with
  `GITHUB_REPOSITORY=Glad-Labs/poindexter python scripts/ci/<lint>.py`.

### Releases

Release Please runs on the private repository once a day and opens a version pull
request. Publishing that release copies the tag and notes to the public repository,
where `release-poindexter-to-pypi.yml` builds the package, installs it in a clean
environment and publishes it to PyPI. For a release today, run the
`release-please.yml` workflow by hand.

## The website (Vercel)

Vercel builds from the private repository on every push to `main`. There is no
GitHub workflow for it, so look at the deployment in the Vercel dashboard.

- **`CANCELED` is not a failure.** `ignoreCommand` in `web/public-site/vercel.json`
  skips a build when nothing the site is made from has changed since the last
  successful deployment.
- **A changed environment variable needs a redeploy of the deployment marked
  _Current_.** A redeploy of a newer, skipped commit is skipped again.
- **A failed build leaves the last good version live.** Reproduce it with
  `cd web/public-site && npm run build`.
- **The build needs no backend.** The site reads published files from object
  storage.
- **To undo a bad site change**, promote the previous deployment in the Vercel
  dashboard, then revert the commit.
- **Check the real site after a change to caching, headers or `robots.txt`.**
  Previews don't have Cloudflare in front. Run
  `gh workflow run playwright-e2e.yml -f lane=public-surface`.

## The operator's machine

The containers do not run your working checkout. They run the **deploy clone**,
`~/.poindexter/deploy/glad-labs-stack`, a separate copy that nothing else edits.
`poindexter-deploy-sync.timer` updates it to `origin/main` every 10 minutes and
then restarts or rebuilds what changed. A normal merge needs nothing from you.

| What                                                                                        | How a merge reaches it                                                               |
| ------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------ |
| Worker, pipeline bot                                                                        | Restarted. They read the clone's code                                                |
| Pipeline runs (`prefect-worker`)                                                            | Nothing to do. Each run starts fresh from the clone                                  |
| Brain, auto-embed, GPU sidecars, exporters, backups                                         | Image rebuilt when its files change, then recreated                                  |
| Python dependencies                                                                         | Worker images rebuilt before the clone moves                                         |
| Compose settings                                                                            | Changed services recreated                                                           |
| Grafana dashboards                                                                          | Picked up by Grafana                                                                 |
| Grafana alert rules                                                                         | Grafana told to reload them                                                          |
| Prometheus config or static alert rules                                                     | Prometheus told to reload them                                                       |
| A single file a container mounts (Tempo, Loki, Promtail, pgAdmin, auto-embed, GPU exporter) | That container restarted                                                             |
| Phone connector (`poindexter-mcp-http`)                                                     | Unit restarted when `mcp-server/` changes                                            |
| GPU scraper, recovery agent                                                                 | Unit restarted when one of its files changes                                         |
| Host `poindexter` command                                                                   | Runs the clone's code on every call. Dependencies follow the lockfile                |
| The deploy script itself                                                                    | The next pass runs the merged copy                                                   |
| Scheduled ops sessions                                                                      | `run-session.sh` fast-forwards the **working checkout** first, if it is clean        |
| `ollama-primary`, `ollama-vision`                                                           | **By hand.** They run the working checkout and a restart unloads the models          |
| systemd unit files                                                                          | **By hand.** See [Installing and refreshing units](#installing-and-refreshing-units) |

A threshold changed in the database (`grafana.threshold.*`) is different: it waits
for the next Grafana restart.

### Is my change live?

Merged does not mean running. Ask the deploy script:

```bash
bash ~/.poindexter/deploy-sync/deploy-sync-launcher.sh --status
```

It prints the commit the clone is on, the commit the containers were last restarted
onto, the last result, the end of the log, and the state of the host command and of
the deploy script. Compare the commit with GitHub:

```bash
git -C ~/.poindexter/deploy/glad-labs-stack fetch -q origin && git -C ~/.poindexter/deploy/glad-labs-stack log --oneline HEAD..origin/main
```

No output means nothing is waiting.

The last result is one of:

| Result                 | Meaning                                                                            |
| ---------------------- | ---------------------------------------------------------------------------------- |
| `deployed`             | New code is running. `detail` says what was rebuilt and whether it came up healthy |
| `synced-no-change`     | Already up to date                                                                 |
| `deferred-active-flow` | A pipeline run or render is in progress. It tries again in 10 minutes              |
| `deferred-image-ready` | The new worker image is built. The next pass deploys it                            |
| `synced-norestart`     | Run by hand with `--no-restart`                                                    |
| `baseline-recorded`    | First run on this machine                                                          |
| `error`                | A step failed. `detail` names it, and the next pass retries that step              |

The full log is `~/.poindexter/deploy-checkout-sync.log`.

### Deploy now

```bash
bash ~/.poindexter/deploy-sync/deploy-sync-launcher.sh
```

This is the same pass the timer runs. It still waits for running work. Useful
options:

| Option               | Effect                                                                                                |
| -------------------- | ----------------------------------------------------------------------------------------------------- |
| `--force-flow-reset` | Don't wait. **This kills the pipeline run or render in progress**                                     |
| `--no-restart`       | Update the files, restart nothing                                                                     |
| `--no-gate`          | Don't watch rebuilt containers, and don't roll them back                                              |
| `--no-prebuild`      | Move the code before the new worker image exists. See [below](#a-rebuild-that-outlives-a-deploy-pass) |

### What one pass does

1. Fetches `origin/main`. If there is nothing new, it only retries what failed last
   time.
2. Waits up to 90 seconds for running work to finish. If it doesn't, the pass is
   deferred.
3. If the worker's dependencies changed, builds that image first.
4. Moves the clone to `origin/main`.
5. Builds the other images whose files changed.
6. Applies the compose file. Docker recreates only containers whose settings or
   image content changed.
7. Watches each rebuilt container, and rolls back one that doesn't come up.
8. Restarts the worker and pipeline bot, then any host unit whose files changed.
9. Records the result.

A failure in one step does not stop the others. The next pass repeats only what
failed.

Parked services stay parked. A service that isn't running is rebuilt if it has an
image here, and is never started. To un-park one with no image, build it first with
`bash scripts/start-stack.sh build <service>`, because the deploy itself starts
containers without building.

### Mounting files into a container

A file the repository ships must be mounted from the clone:
`${POINDEXTER_DEPLOY_ROOT:-.}/scripts/foo.py`, never `./scripts/foo.py`. With `./`
the container can end up running your working tree, with no error.
`scripts/ci/compose_mount_deploy_root_lint.py` checks this. Files a container
writes at run time are listed there as exceptions, with the reason.

Mount it read-only (`:ro`) too. The host runs scripts from the clone, so a
container that can write to it can change what the host runs.
`scripts/ci/compose_poindexter_home_mount_lint.py` fails a writable one that isn't
listed in its exceptions.

## Rolling back

### Automatic: a rebuilt image that doesn't start

Before each rebuild the deploy tags the image in use as
`<repository>:rollback-<service>`. Afterwards it watches the new container for up
to `deploy_health_gate_seconds` (300).

- **Exits, restarts repeatedly or turns unhealthy:** the old image goes back into
  service. A critical alert carries the failed container's last 20 log lines. That
  commit is not rebuilt for that service again, so the fix has to be a new commit.
- **No answer in time:** a warning, and no rollback.
- **The worker or pipeline bot fails after a restart:** an alert only. They run the
  clone's code, so going back means pinning the clone (below).

`deploy_rollback_on_unhealthy=false` turns the rollback off.
`docker image prune` removes the failed images that rollbacks leave behind.

### By hand: one rebuilt service

```bash
docker image ls --filter 'reference=*:rollback-*'
```

```bash
docker tag glad-labs-website-brain-daemon:rollback-brain-daemon glad-labs-website-brain-daemon
```

```bash
bash ~/.poindexter/deploy/glad-labs-stack/scripts/start-stack.sh up -d --no-build --force-recreate brain-daemon
```

There is one saved image per service: what it ran before its last rebuild.

### By hand: pin the code to an earlier commit

Use this when the worker is broken and a revert would take too long.

1. Stop the timer, or the next pass undoes the pin:

   ```bash
   sudo systemctl stop poindexter-deploy-sync.timer
   ```

2. Find the last good commit and move the clone to it:

   ```bash
   git -C ~/.poindexter/deploy/glad-labs-stack log --oneline -10
   ```

   ```bash
   git -C ~/.poindexter/deploy/glad-labs-stack reset --hard <good-commit>
   ```

3. Restart the worker and check it:

   ```bash
   docker restart poindexter-worker poindexter-pipeline-bot
   ```

   ```bash
   curl -s http://localhost:8002/api/health | python3 -m json.tool
   ```

4. If the bad change was in `mcp-server/`, also run
   `sudo systemctl restart poindexter-mcp-http`.

5. Merge a revert. When it is on `main`, start the timer again:

   ```bash
   sudo systemctl start poindexter-deploy-sync.timer
   ```

Three limits:

- **The database does not go back.** A migration the bad commit applied stays
  applied. Check the older code can live with it.
- **New pipeline runs use the pinned code at once.** A run already in progress keeps
  what it loaded.
- **While the timer is stopped, nothing deploys.** The brain alerts after
  `deploy_sync_max_age_minutes` (35), and again when the clone is several commits
  behind `main` and the oldest of them has waited `branch_drift_deploy_grace_minutes`
  (240). Both are expected during a pin.

## Upgrading Prefect

Prefect is the only thing that dispatches content runs, and its version lives in
three places that must move together: the `prefect-server` and
`prefect-services` images in both compose files, and the `prefect` pin (with
`poetry.lock`) in `src/cofounder_agent`. `test_prefect_version_pins.py` fails a
change that moves only some of them.

**Merging the change is the upgrade.** The next deploy pass recreates the
server, and the new server migrates its database on start. An older server
cannot open a migrated database: it exits with `Can't locate revision`. So take
a dump first, at a moment when nothing is running:

```bash
docker exec poindexter-postgres-local pg_dump -U poindexter -Fc -d prefect > ~/.poindexter/backups/prefect-before-upgrade.dump
```

The nightly backup also dumps this database, but a dump taken just before the
merge loses no runs. Restoring one drops every run recorded since. Articles and
tasks are not in it.

To roll back, revert the change, stop `prefect-worker`, `prefect-services` and
`prefect-server`, drop and recreate the `prefect` database, `pg_restore` the
dump into it, and let the deploy pass start the old images.

Afterwards check that new `content_generation` runs reach `Completed` (one
starts every two minutes), then that the next article is written.

The 3.6.29 to 3.8.9 upgrade was rehearsed on a copy of the live database on
2026-12-28. The migration took about 3 seconds and kept every run, the schedule
and the work pool. While a pass is part-way through, the two versions overlap;
old worker with new server and new worker with old server both completed runs.
A dump and restore brought the old version back in 8 seconds. It went live on
2026-12-29 the same way: runs paused for about two minutes and none were lost.

**A worker log line that looks worse than it is.** When the server is away for
more than about 30 seconds, `prefect-worker` logs `Cancellation polling task
failed. Execution will continue, but flow run cancellation will fail.` That is
the worker's shared listener, and it stays off until the worker restarts. Runs
started later bring their own listener and can still be cancelled (tested on
3.8.9 with a 75-second outage: cancelled in 4 seconds). A run that was already
going during the outage may not hear a cancel; the brain's stuck-flow probe is
the backstop for that one.

## A rebuild that outlives a deploy pass

A pass may take 900 seconds. A dependency change on a slow connection can need
longer. Such a build is cut off before the pass runs out of time, so the pass still
reports, and the next pass carries on from there:

- **Downloads are kept.** Finished packages stay in a Docker build cache, and a
  large file that was cut off continues where it stopped
  (`docker_build/resumable_downloads.py`).
- **Old code keeps its old packages.** When the worker's dependencies change, the
  clone doesn't move until the new image exists. The status says
  `not deploying <commit>, whose code needs that image`.
- **You are told.** The status reads `image build out of time, N pass(es) in a row`.
  After three failed passes the brain reports `deploy_sync_failing`.

The cost is that a worker image that can't be built holds up **every** deploy. What
you can do:

- **Slow connection:** wait, or build with no time limit:

  ```bash
  bash ~/.poindexter/deploy/glad-labs-stack/scripts/linux/deploy-checkout-sync.sh
  ```

- **The build is broken:** merge the fix. The next pass uses it.
- **Something unrelated must ship now:** run the launcher with `--no-prebuild`.
  Pipeline runs can fail until the image is built.

Two things don't resume: base image layers (pull the image in the Dockerfile's
`FROM` line by hand with `docker pull`), and the GPU sidecar images, which have no
download cache. `docker builder prune` empties the cache, so the next build
downloads everything again.

## The deploy script can't lock itself out

The script that updates the clone is itself in the clone. If a merge broke it,
nothing would deliver the fix. So the timer starts a small **launcher**, installed
outside any repository in `~/.poindexter/deploy-sync/`. It runs the merged script
and keeps a copy of the last one that finished cleanly.

| The merged script…                                     | What happens                                                          |
| ------------------------------------------------------ | --------------------------------------------------------------------- |
| finishes and the clone is current                      | It becomes the saved good copy                                        |
| defers because the machine is busy                     | Nothing. It is judged next time                                       |
| fails after the clone has moved                        | No fallback. A fix can already arrive                                 |
| has a syntax error, or dies or hangs before the update | The saved copy runs straight away and brings in whatever is on `main` |
| fails while GitHub is unreachable                      | No fallback. The next pass retries                                    |

A pass that used the saved copy raises `deploy_sync_driver_fallback`. It means
merged deploy code is not running, so read the reason:

```bash
bash ~/.poindexter/deploy-sync/deploy-sync-launcher.sh --report
```

The launcher does not update itself. When it is out of date the status says
`launcher out of date`; run the installer below.

## Installing and refreshing units

```bash
bash ~/.poindexter/deploy/glad-labs-stack/scripts/linux/install-deploy-sync.sh
```

Run it as your own user, once on a new machine and again after a change to the
launcher or to one of these unit files. It asks for `sudo` when it needs it.

- It installs the launcher, the deploy timer, the Docker watchdog and the GPU
  scraper. The scraper is installed but not enabled.
- It refreshes the phone connector and the recovery agent if this machine already
  has them, and restarts one only when its settings changed. It never installs them;
  each unit file's header says how. Run it at a quiet moment, because it doesn't wait
  for the recovery agent to finish what it is doing.
- **Put machine-specific values in a drop-in**, with
  `sudo systemctl edit <unit>`. The installer replaces everything in the main file
  and never touches a drop-in.

The ops-session timers have their own installer:
`sudo bash scripts/linux/install-session-timers.sh`.

Restarting host units needs passwordless `sudo` for the user that runs the deploy.
A narrow rule for the two daemons:

```text
<user> ALL=(root) NOPASSWD: /usr/bin/systemctl restart poindexter-gpu-scraper.service, /usr/bin/systemctl restart poindexter-recovery-agent.service
```

If a restart fails, the status says so and the next pass tries again. A new file
imported by either daemon needs an entry in `HOST_DAEMON_MAP` in the deploy script.
A test fails until it has one.

**Never point the deploy script at a working checkout.** It runs
`git reset --hard` and `git clean`.

## The host `poindexter` command

`~/.local/bin/poindexter` is a link into the deploy clone, so it runs the same code
as the containers. Its Python packages live in `~/.poindexter/cli-venv` and follow
the clone's lockfile, checked on every call and every deploy pass.

```bash
# install once
bash ~/.poindexter/deploy/glad-labs-stack/scripts/linux/install-host-cli.sh
# where does it run from, and is it current?
bash ~/.poindexter/deploy/glad-labs-stack/scripts/linux/cli-venv-sync.sh --status
# retry a failed package update now
bash ~/.poindexter/deploy/glad-labs-stack/scripts/linux/cli-venv-sync.sh --force
```

- If a package update fails, the command keeps working with the old packages and
  tries again 15 minutes later. The log is `~/.poindexter/cli-venv-sync.log`.
- To try a branch's code, run
  `PYTHONPATH=<worktree>/src/cofounder_agent poindexter …`. It says on stderr that
  it is doing so.
- `POINDEXTER_CLI_NO_SYNC=1` skips the package check. Use it only in an emergency.
- Run tests from the working checkout's own environment, not from this one.

## What watches all this

The brain reports each of these problems. None of them fixes anything.

| Alert                         | Meaning                                            | First step                                         |
| ----------------------------- | -------------------------------------------------- | -------------------------------------------------- |
| `deploy_sync_stale`           | No deploy pass for 35 minutes                      | `systemctl status poindexter-deploy-sync.timer`    |
| `deploy_sync_failing`         | Three passes in a row failed                       | `--status`, above                                  |
| `deploy_sync_driver_fallback` | The saved copy of the deploy script ran            | `--report`, above                                  |
| Branch drift                  | Several commits have waited hours to deploy        | `--status`. Usually a deferral behind long renders |
| `scheduled_workflow_stale`    | A scheduled workflow stopped passing, or never has | The workflow's runs on GitHub                      |

Branch drift and the schedule watch read GitHub with the `gh_token` secret. It needs
**Contents (read)** and **Actions (read)** on the private repository. When the token
is missing, rejected or can't see the repository, each watcher says so once, reminds
you daily, and sends a note when it can read again. GitHub answers "404" for a
private repository the token can't see. Outages and rate limits are reported only
after 6 hours.

### Watching the schedules

`scheduled_workflows` lists what to watch. It ships empty.

```bash
poindexter settings get scheduled_workflows
```

Each entry is `{"repo": "owner/name", "workflow": "file.yml", "max_age_hours": 30}`.
Only runs started by the schedule count; a push that passes says nothing about a dead
schedule. Set the limit to about one and a half times the interval, because GitHub
often starts scheduled runs late. A cron that runs several times a day needs more
room: the six-hourly one has gone 28 hours between runs with nothing wrong. This
installation uses 30 hours for daily workflows and the six-hourly one, and 192 for
weekly ones.

`poindexter settings set scheduled_workflows '<json>'` replaces the whole list. An
entry that can't be used is named in an alert; the others are still watched.

## If you're self-hosting Poindexter

You need none of this. Your deployment is:

```bash
poindexter setup --auto
bash scripts/start-stack.sh up -d
```

To update, pull and start again:

```bash
git pull
bash scripts/start-stack.sh up -d --build
```

The checks are useful if you fork and want them on your own pull requests.
