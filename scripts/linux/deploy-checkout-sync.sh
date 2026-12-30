#!/usr/bin/env bash
# deploy-checkout-sync.sh — keep the dedicated deploy checkout on origin/main
# and make merged code actually RUN. Linux port of scripts/deploy-checkout-sync.ps1
# (poindexter#228; see that file's header for the full design history — the
# Prefect starvation fix, the 2026-07-02 step-independence bug, the redundancy
# guard). Runs every 10 min via infrastructure/systemd/poindexter-deploy-sync.timer.
#
# Where this file runs from (stack#4172). The unit execs the INSTALLED launcher,
# ~/.poindexter/deploy-sync/deploy-sync-launcher.sh (a copy of
# scripts/linux/deploy-sync-launcher.sh, outside every git tree), and the
# launcher runs THIS file as committed in the deploy clone. It stages the file
# to a copy first, so step 4's reset never changes the bytes that are running.
# A merged change here therefore runs on the next fire, with no pull anywhere.
#
# A broken merge still can't brick the syncer that would deliver its fix. The
# launcher keeps the last copy that completed a clean pass as
# ~/.poindexter/deploy-sync/last-known-good.sh. When the merged copy fails
# `bash -n`, or dies or hangs before it has moved this clone to origin/main,
# the launcher runs that copy instead, in the same fire. It fetches and resets
# onto whatever fixed the merged copy, and the fixed copy is promoted on its
# first clean pass. A deferral, or a failure after the clone moved, never
# triggers the fallback. The full rules are in the launcher's header.
#
# DEPLOY_SYNC_DRIVER tells this file which copy it is: merged, last-known-good,
# or unset for a direct run (a test, an operator, or a host that never
# installed the launcher). It goes into every status write and heartbeat, and
# the brain's deploy_sync probe raises deploy_sync_driver_fallback when a pass
# ran the last-known-good copy.
#
# Until 2026-09-28 the unit ran this file out of the operator's working
# checkout. Only run-session.sh's ff-only pre-flight ever advanced that tree,
# and it skips a dirty one; it skipped 34 runs in a row. The checkout sat 148
# commits behind, with #3984, #4001, #4085 and #4144 merged and not running.
# #4001 and #4085 are the guards that stop a deploy from bouncing the worker
# through a media render.
#
# One pass:
#   1. git fetch (always safe — never touches the working tree)
#   2. behind-check: 0 commits behind -> no-op (fail-safe parse: junk = behind)
#   3. Prefect flow-gap guard (wait_for_gap_or_defer): prefer resetting between flow runs; wait up to
#      SYNC_FLOW_WAIT_MAX_SEC (default 90s) for a gap. Still busy after that:
#      DEFER — write status deferred-active-flow and exit 0; the timer's next
#      tick retries (poindexter#964 — the container bounce in step 7 kills the
#      in-flight run: a media render's nodes routinely exceed any sane gap
#      window, and each kill costs 20-40 GPU-minutes plus a wedged dispatch
#      claim). --force-flow-reset / SYNC_FLOW_FORCE=1 restores the old
#      force-through behavior for genuinely stuck queues. The same guard runs
#      again before any rebuild/restart on a pass that did NOT reset (clone
#      already current) — poindexter#1068: that path used to bounce the worker
#      with no busy check at all.
#   3b. worker image first (prebuild_worker_image): when the incoming commits
#      change what Dockerfile.worker installs, build that image from an export
#      of origin/main BEFORE the clone moves, under a tag nothing runs.
#      prefect-worker mounts this clone at /app and starts every flow run as a
#      fresh process, so the clone's code runs on the image's packages from the
#      moment of the reset. Until 2026-12-24 the reset came first: a commit that
#      added a package could break content runs started while the image was being
#      built, or, when the build was cut off, until a later pass finished it.
#      A build that is cut off or fails now leaves the clone, and with it the
#      whole stack, on the previous commit. The pass reports `error` (three in
#      a row reach the operator) and exits 0, because the launcher answers a
#      non-zero exit short of origin with the last-known-good driver. The build
#      in step 5 then finds every layer in the cache. A build that used most of
#      its time ends the pass as deferred-image-ready and the next one deploys.
#      --no-prebuild skips all of this.
#   4. git reset --hard origin/main + git clean -fd   (SAFE: dedicated clone,
#      nothing else ever edits it — never point this at a working checkout)
#   5. rebuild map: diff (last-deployed..HEAD) -> image-baked services whose
#      build inputs changed get `start-stack.sh build <svc>` (generalized from
#      the ps1's brain-only rebuild — restarts/rebuilds are safe by design):
#        src/cofounder_agent/poindexter/brain/**    -> brain-daemon
#        src/cofounder_agent/pyproject.toml|poetry.lock
#          |src/cofounder_agent/Dockerfile.worker   -> worker prefect-worker pipeline-bot demo-recorder
#        scripts/Dockerfile.gpu-exporter
#          |scripts/nvidia-smi-exporter.py          -> gpu-exporter
#          (the .py is bind-mounted, so a restart would suffice to reload it —
#           but rebuild+recreate is deliberate: recreation is the ONLY thing
#           that re-injects NVIDIA device nodes, which bind at container-create
#           time. A card added after the container was created is otherwise
#           invisible forever; that hid an RTX 3090 for 7+ days, 2026-07-26.)
#        scripts/Dockerfile.voice-agent             -> voice-agent-livekit voice-agent-claude-code
#        scripts/Dockerfile.backup|scripts/backup/**-> backup-daily backup-hourly backup-offsite
#      (diff-uncomputable -> defensive brain-daemon rebuild, same as the ps1)
#      Building never starts anything: a rebuilt service that is not running
#      (a parked, profile-gated one) is built and left stopped — see 6a-bis.
#      One that is stopped AND has no image on this host is not built at all:
#      there is nothing stale to refresh, and its first start builds it.
#      The build has a time limit INSIDE the pass (build_time_left), so a slow
#      link costs a failed step and not the whole pass. The services that run
#      this clone's code over the worker image come first and are recreated as
#      soon as it is built (it is in the cache, see 3b), so their old image is
#      behind the clone for seconds and not for the length of the brain's build.
#      Then the other running services, and the parked ones with what time is
#      left. A build cut off by the limit is a failed step like any other,
#      with two additions: the services it was building keep running the code
#      they have (step 7 does not restart them onto a tree whose dependencies
#      are not in their image yet), and the status and heartbeat say how many
#      passes in a row ran out of time. Three in a row reach the operator as
#      the brain's deploy_sync_failing. The next pass continues the download:
#      see the cache mounts in the Dockerfiles. Until 2026-12-24 the launcher's
#      limit was the only one. It killed the pass in mid-build, so nothing was
#      deployed, not even the images that were done, and nothing was reported.
#      Five passes in a row went that way on 2026-12-23 while the brain paged
#      that the timer had stopped.
#   6. compose-apply: clone's `start-stack.sh up -d --no-build` — recreates
#      services whose compose STANZA changed, AND every service whose freshly
#      built image has different CONTENT: compose compares the platform
#      manifest digest it recorded on the container (`com.docker.compose.image`)
#      with the one the tag now names. A rebuild that changed nothing mints a
#      new image ID but the same manifest, and compose rightly leaves that
#      container running. Verified 2026-09-28 on a throwaway project (dry-run
#      and real run agree), and in this log: across all 46 passes with a
#      rebuild from 09-23 to 09-28, every service compose left alone was a
#      failed or no-op build. The 09-22 belief that compose never recreates a
#      same-tag rebuild was a false positive from comparing image IDs (see
#      6a-bis). Attempted TWICE: recreating a service that others
#      `depends_on: service_healthy` can lose a race against its own recreate
#      ("No such container: <id>"), which strands the dependents CREATED and
#      never started. That failure also never stamps the new config-hash, so
#      the next pass re-runs the same recreate and loses the same race — a
#      10-minute loop that kept worker+grafana down (2026-08-27). The second
#      attempt sees the dependency already recreated and healthy.
#   6a-bis. recreate check (only after a successful compose-apply): for each
#      service this pass rebuilt, compare the platform manifest its container
#      runs with the one its image ref names (`deploy_health_gate.py
#      recreate-plan`) and force-recreate only the ones compose-apply left on
#      the previous image. Normally none: this is the check that compose did
#      its job, and the repair if it did not. Until 2026-09-28 it
#      force-recreated EVERY rebuilt service, so each one compose had just
#      recreated started twice (16 of 48 brain starts in a week came 72-138 s
#      after the one before — an ~80 s monitoring gap each, which also reset
#      the brain's in-memory failure counts and alert cooldowns). Only LIVE
#      services are ever named, recreated or gated: those running before this
#      pass touched them, or running after compose-apply. A rebuilt service
#      that is neither is parked (voice, demo-recorder): naming it in
#      `up --force-recreate` enables its profile and starts it, and gating it
#      would read `exited` as a broken image whose rollback starts it too.
#      That holds even when the plan cannot run or compose-apply failed.
#      Anything live the plan cannot compare is recreated; a failed recreate,
#      or a state that cannot be read, withholds the marker.
#   6b. stranded sweep: start any project container left in `created` state.
#      `created` = never started, which is only ever an interrupted recreate —
#      a deliberately-stopped service (parked voice-agent) is `exited`, so this
#      cannot resurrect one. Runs even on a clean apply, and is reported in the
#      status file, because a silent self-heal hides a recurring fault.
#   6b. health gate (scripts/linux/deploy_health_gate.py, 2026-09-13): every
#      live rebuilt service (6a-bis) is watched until it is healthy — a parked
#      one is not, since its rollback would start it; a container that comes up
#      `restarting`/`exited`/`unhealthy` is ROLLED BACK onto the image it ran
#      before the rebuild (tagged <repository>:rollback-<service> by the
#      snapshot taken before `build`, since the build itself deletes the old
#      image record), a critical alert carries its last log lines, and the sha
#      is recorded in deploy-rolled-back-sha so the same broken build is not
#      retried every 10 minutes — the fix must merge as a new commit. Bounced
#      bind-mount containers are watched too (page only; their rollback is a
#      code revert). The gate, 6a-bis and the re-park (6c) only ever look at
#      the stack's own compose project: other projects on the host reuse its
#      service names.
#      Chatterbox restarted 507 times behind "Pipeline now running …" before
#      this existed. Settings: deploy_health_gate_seconds,
#      deploy_health_gate_settle_seconds, deploy_rollback_on_unhealthy;
#      --no-gate skips it.
#   6c. game-mode re-park (2026-09-15): stops any GPU sidecar that is running
#      although `poindexter game on` parked it. Since 2026-12-25 step 6 leaves
#      those out of `up -d` (it only recreates a changed one, without starting
#      it), so this is a net. It reads the same app_settings keys as the brain
#      and the CLI, and runs after the health gate. A sidecar rebuilt mid-game
#      is therefore not gated: it first starts when the game is over, and the
#      brain's container health watch covers it from there.
#   7. bounce-on-change: restart the long-lived bind-mount app containers
#      (worker, pipeline-bot) so changed Python is re-imported. prefect-worker
#      is deliberately NOT bounced (each flow run is a fresh subprocess that
#      re-imports /app; a bounce would kill an in-flight post). Two guards:
#      skip a container whose process already started after the clone reached
#      this tree, since it is necessarily on it ("reached" = this pass's reset,
#      or, when the clone was already current, HEAD's last move in git's
#      reflog); and -- ONCE PER TREE -- skip the whole
#      bounce when ~/.poindexter/deploy-last-bounced-sha already names HEAD and
#      this pass did no reset. That file is written as soon as the restarts
#      succeed, independently of the deploy marker below, so a pass that is
#      retrying some OTHER failed step (image-rebuild, compose-apply) does not
#      restart the worker again. Before stack#3661 (2026-09-11) it did: a broken
#      sidecar build withheld the marker for 12 h and every 10-minute retry
#      bounced the worker, ~70 restarts, each killing in-flight scheduler jobs.
#   7b. Grafana alert reload: when this tree changed a file under
#      infrastructure/grafana/provisioning/alerting, POST Grafana's provisioning
#      reload from inside its container (its own admin login; a service
#      account cannot hold provisioning:reload on OSS). Fail-soft.
#   7c. Prometheus reload: the same for a file under infrastructure/prometheus
#      (scrape config and the static alert rules). Fail-soft.
#   7d. mounted-file restart: a container that mounts one file of this clone
#      (FILE_MOUNT_MAP) is restarted when that file changed. Fail-soft.
#   8. claude.ai-connector sync: poindexter-mcp-http.service is host systemd,
#      not compose — it runs mcp-server/http_server.py out of THIS clone
#      (unit template: infrastructure/systemd/poindexter-mcp-http.service).
#      When the diff touches mcp-server/**, restart the unit; when it touches
#      mcp-server/{pyproject.toml,uv.lock} — or the clone's mcp-server/.venv
#      is missing (first pass after setup) — `uv sync` the venv first, since
#      ExecStart uses .venv/bin/python directly and the venv never
#      self-updates. .venv/ is gitignored, so step 4's reset+clean spare it.
#      Unit management needs root: plain systemctl as root, else
#      `sudo -n systemctl` (docker-watchdog precedent — the operator user
#      needs passwordless sudo; see the unit header). Hosts without the unit
#      installed skip this step; --no-restart leaves the unit alone too.
#   8b. host daemons (Glad-Labs/poindexter#4188): the other long-running
#      host systemd services that run code out of THIS clone (gpu-scraper,
#      recovery agent) read it once, at start, so the clone alone only updates
#      their files. HOST_DAEMON_MAP maps each file a daemon loads at start to
#      its unit, and a unit is restarted when one of them changed since the
#      tree it runs. That tree is the unit's own record,
#      ~/.poindexter/deploy-host-daemons/<unit>, not the deploy marker, because
#      this step is FAIL-SOFT like step 10: a missed restart amends the status
#      detail and never withholds the marker, since on a host without
#      passwordless sudo a withheld marker would error every pass. With the
#      marker moving on regardless, a diff from it would drop a missed change
#      for good, so the step diffs from the record and runs on no-change passes
#      too; that is how a missed restart is retried. A unit is left alone when
#      it is not installed (LoadState), not running (restart would START it),
#      not run from this clone (noted every pass: re-run
#      install-deploy-sync.sh), or its process started after the clone reached
#      HEAD. One whose cgroup holds more than its main process is mid-action,
#      e.g. the recovery agent's fire-and-forget compose reapply, which a
#      restart would kill, so it waits for the next pass. No record yet means
#      restart once and record. --no-restart leaves them alone too.
#   9. step independence: rebuilds, compose-apply, the stranded sweep,
#      restarts, and the connector sync ALL run even if an earlier one failed;
#      ANY failure withholds the marker so the pass retries next cycle (the
#      fail-soft steps 8b and 10 excepted). A retry
#      redoes only what did not complete: the bounce and the connector restart
#      remember the tree they last finished for (see 7 and 8) and are skipped
#      while HEAD is unchanged -- restarting a healthy container is NOT a no-op.
#  10. host CLI environment (stack#4156): the host `poindexter` command runs out
#      of ~/.poindexter/cli-venv, whose package is editable-installed from THIS
#      clone (scripts/linux/cli-venv-sync.sh, poindexter-cli.sh). Code needs
#      nothing, because each CLI call is a fresh process. A poetry.lock change
#      does have to reach the venv, so every pass that reaches a deploy decision
#      runs the clone's cli-venv-sync.sh (all but a deferral or a fetch/reset
#      failure), no-change passes included: that is how a failed sync heals.
#      On a deploy pass it runs LAST, after the marker and status are written.
#      A lockfile change rebuilds the worker images AND needs this sync, and
#      the deploy-sync launcher kills the whole pass at SYNC_DRIVER_TIMEOUT_SEC
#      (900s), so running it any earlier could cost the marker and trigger a
#      second round of rebuilds and force-recreates. Its timeout,
#      SYNC_CLI_VENV_TIMEOUT_SEC (300s), plus the longest pass seen (~400s)
#      stays inside those 900s. A failure never withholds the marker: PyPI
#      being unreachable is not a failed container deploy. It amends the status
#      detail instead, and the CLI launcher retries on the operator's next
#      command. A host that never installed the host CLI has no venv: the
#      script exits 3 and the step is silent.
#
# Marker  : ~/.poindexter/deploy-last-restarted-sha   (outside the clone; a fully clean pass)
#           ~/.poindexter/deploy-last-bounced-sha     (tree the app containers were last restarted onto)
#           ~/.poindexter/deploy-last-connector-sha   (tree the connector step last completed for)
#           ~/.poindexter/deploy-host-daemons/<unit>  (tree each host daemon runs, step 8b)
#           ~/.poindexter/deploy-build-timeouts       (passes in a row whose image build ran out of time)
# Log     : ~/.poindexter/deploy-checkout-sync.log    (single .1 rotation)
# Status  : ~/.poindexter/deploy-checkout-sync.status.json
#   result: deployed | synced-no-change | synced-norestart | baseline-recorded
#           | deferred-active-flow | deferred-image-ready | error
#
# Flags: --status (read-only health view) | --no-restart | --no-flow-check
#        | --force-flow-reset | --no-gate | --no-prebuild
set -uo pipefail

DEPLOY_DIR="${POINDEXTER_DEPLOY_ROOT:-$HOME/.poindexter/deploy/glad-labs-stack}"
SOURCE_REMOTE="${SOURCE_REMOTE:-origin}"
SYNC_BRANCH="${SYNC_BRANCH:-main}"
PREFECT_API_URL="${PREFECT_API_URL:-http://localhost:4200/api}"
MAX_WAIT_SEC="${SYNC_FLOW_WAIT_MAX_SEC:-90}"
# When a flow is STILL running after MAX_WAIT_SEC: 0 (default) = defer the
# deploy (exit 0; the timer's next tick retries — a media render's nodes
# routinely exceed any sane gap window, and a kill costs 20-40 GPU-minutes).
# 1 = legacy behavior: force the reset+restarts anyway. Also --force-flow-reset.
FORCE_FLOW_RESET="${SYNC_FLOW_FORCE:-0}"
RESTART_CONTAINERS=(${SYNC_RESTART_CONTAINERS:-poindexter-worker poindexter-pipeline-bot})
# Step 7b: the provisioning dir whose change needs a Grafana reload, and the
# container that serves it.
GRAFANA_ALERTING_DIR="infrastructure/grafana/provisioning/alerting"
GRAFANA_CONTAINER="${SYNC_GRAFANA_CONTAINER:-poindexter-grafana}"
# Step 7c: the same pair for Prometheus.
PROMETHEUS_DIR="infrastructure/prometheus"
PROMETHEUS_CONTAINER="${SYNC_PROMETHEUS_CONTAINER:-poindexter-prometheus}"
# Step 7d: "<container>=<file it mounts>". Held to docker-compose.local.yml by
# test_deploy_checkout_sync_file_mounts.py.
FILE_MOUNT_MAP=(
  "poindexter-auto-embed=scripts/auto-embed.py"
  "poindexter-gpu-exporter=scripts/nvidia-smi-exporter.py"
  "poindexter-loki=infrastructure/loki/loki-config.yml"
  "poindexter-pgadmin=infrastructure/pgadmin/servers.json"
  "poindexter-pgadmin=infrastructure/pgadmin/pgpass"
  "poindexter-promtail=infrastructure/promtail/promtail-config.yml"
  "poindexter-tempo=infrastructure/tempo/tempo-config.yml"
)
SKEW_MARGIN_SEC=5
# Pause between the two compose-apply attempts (step 6). Long enough for a
# just-recreated dependency to pass its healthcheck — the shortest interval in
# the compose file is 10s — so the retry sees a settled stack instead of losing
# the same race again.
APPLY_RETRY_SETTLE_SEC="${SYNC_APPLY_RETRY_SETTLE_SEC:-15}"
# Host systemd unit serving mcp-server/http_server.py from this clone (step 8).
# "Not installed" is the opt-out — hosts that never enabled the connector skip
# the step without config. SYNC_UV_BIN overrides uv discovery (systemd PATH
# doesn't include ~/.local/bin, so we probe the standard install dirs).
MCP_UNIT="${SYNC_MCP_UNIT:-poindexter-mcp-http.service}"
# Image builds (step 5). Under the launcher a pass lives SYNC_DRIVER_TIMEOUT_SEC
# (the same variable and default as there); the build must leave
# SYNC_BUILD_RESERVE_SEC of it for compose-apply, the restarts, the health gate
# and the report. SYNC_BUILD_TIMEOUT_SEC sets the build's limit outright; 0 = none.
PASS_LIMIT_SEC="${SYNC_DRIVER_TIMEOUT_SEC:-900}"
BUILD_RESERVE_SEC="${SYNC_BUILD_RESERVE_SEC:-300}"
BUILD_TIMEOUT_SEC="${SYNC_BUILD_TIMEOUT_SEC:-}"
# Step 3b. The files that make up the worker image's packages (REBUILD_MAP has
# the same key), and the services that run this clone's code over that image.
WORKER_CONTEXT="src/cofounder_agent"
WORKER_IMAGE_INPUTS='^src/cofounder_agent/(pyproject\.toml|poetry\.lock|Dockerfile\.worker)$'
WORKER_IMAGE_SERVICES="worker prefect-worker pipeline-bot"
# What the Dockerfile's slow layers read from the build context.
WORKER_LAYER_FILES=(pyproject.toml poetry.lock docker_build/resumable_downloads.py)
PREBUILD_IMAGE="poindexter-worker-prebuild"
# Host CLI environment (step 10). The script is read from the CLONE, like the
# health gate. CLI_ENV_NOTE carries a failure into write_status.
CLI_VENV_SYNC="$DEPLOY_DIR/scripts/linux/cli-venv-sync.sh"
CLI_VENV_TIMEOUT_SEC="${SYNC_CLI_VENV_TIMEOUT_SEC:-300}"
CLI_ENV_NOTE=""
STATUS_AMEND=0
# Which copy of this file is running, set by the deploy-sync launcher (see
# "Where this file runs from" above); unset means a direct run. Kind and commit
# are sanitised because both land in a $$-quoted SQL literal in
# emit_run_heartbeat. The note is the launcher's reason for a fallback, and
# write_status appends it to the detail like CLI_ENV_NOTE.
DRIVER_KIND="$(printf '%s' "${DEPLOY_SYNC_DRIVER:-direct}" | tr -cd 'a-z-')"
DRIVER_KIND="${DRIVER_KIND:-direct}"
DRIVER_COMMIT="$(printf '%s' "${DEPLOY_SYNC_DRIVER_COMMIT:-}" | tr -cd '0-9a-f')"
DRIVER_NOTE="${DEPLOY_SYNC_DRIVER_NOTE:-}"
DEPLOY_SYNC_LAUNCHER="${POINDEXTER_DEPLOY_SYNC_HOME:-$HOME/.poindexter/deploy-sync}/deploy-sync-launcher.sh"

POINDEXTER_HOME="$HOME/.poindexter"
LOG_FILE="$POINDEXTER_HOME/deploy-checkout-sync.log"
STATUS_FILE="$POINDEXTER_HOME/deploy-checkout-sync.status.json"
MARKER_FILE="$POINDEXTER_HOME/deploy-last-restarted-sha"
# Per-step "done for this tree" records (stack#3661): written by the bounce loop
# and the connector step the moment THEY succeed, so a pass that fails elsewhere
# and retries next cycle does not redo them. Distinct from MARKER_FILE, which
# only a fully clean pass writes and which drives the code-advanced diff.
BOUNCE_MARKER_FILE="$POINDEXTER_HOME/deploy-last-bounced-sha"
CONNECTOR_MARKER_FILE="$POINDEXTER_HOME/deploy-last-connector-sha"
ROLLBACK_MARKER_FILE="$POINDEXTER_HOME/deploy-rolled-back-sha"
# Step 8b: one file per host daemon unit, naming the tree that unit runs.
# HOST_DAEMON_NOTE carries a missed restart into write_status, like
# CLI_ENV_NOTE. SYNC_CGROUP_ROOT exists for the tests.
HOST_DAEMON_STATE_DIR="$POINDEXTER_HOME/deploy-host-daemons"
CGROUP_ROOT="${SYNC_CGROUP_ROOT:-/sys/fs/cgroup}"
HOST_DAEMON_NOTE=""
HOST_DAEMON_RESTARTED=""
BUILD_TIMEOUTS_FILE="$POINDEXTER_HOME/deploy-build-timeouts"
GATE_SNAPSHOT_FILE="$POINDEXTER_HOME/deploy-gate-snapshot.json"
HEALTH_GATE="$DEPLOY_DIR/scripts/linux/deploy_health_gate.py"
LOG_MAX_BYTES="${POINDEXTER_DEPLOY_LOG_MAX_BYTES:-5242880}"

NO_RESTART=0; NO_FLOW_CHECK=0; NO_GATE=0; NO_PREBUILD=0
for arg in "$@"; do
  case "$arg" in
    --status)
      echo "deploy clone: $DEPLOY_DIR"
      git -C "$DEPLOY_DIR" rev-parse --short HEAD 2>/dev/null | sed 's/^/  HEAD: /' || echo "  (clone missing)"
      [ -f "$BOUNCE_MARKER_FILE" ] && echo "  containers last bounced onto: $(cut -c1-9 "$BOUNCE_MARKER_FILE")"
      for f in "$HOST_DAEMON_STATE_DIR"/*; do
        [ -f "$f" ] && echo "  host daemon $(basename "$f") runs: $(cut -c1-9 "$f")"
      done
      [ -f "$STATUS_FILE" ] && { echo "  --- last status ---"; cat "$STATUS_FILE"; echo; }
      [ -f "$LOG_FILE" ] && { echo "  --- last 15 log lines ---"; tail -15 "$LOG_FILE"; }
      [ -f "$CLI_VENV_SYNC" ] && { echo "  --- host CLI env ---"; bash "$CLI_VENV_SYNC" --status 2>&1 | sed 's/^/  /'; }
      echo "  --- deploy driver ---"
      if [ -f "$DEPLOY_SYNC_LAUNCHER" ]; then
        bash "$DEPLOY_SYNC_LAUNCHER" --report 2>&1 | sed 's/^/  /'
      else
        echo "  no launcher at $DEPLOY_SYNC_LAUNCHER: the unit runs this file straight from a checkout, which only changes when that checkout does. Install it: bash $DEPLOY_DIR/scripts/linux/install-deploy-sync.sh"
      fi
      exit 0 ;;
    --no-restart) NO_RESTART=1 ;;
    --no-flow-check) NO_FLOW_CHECK=1 ;;
    --no-gate) NO_GATE=1 ;;
    --no-prebuild) NO_PREBUILD=1 ;;
    --force-flow-reset) FORCE_FLOW_RESET=1 ;;
  esac
done

log() { # log <msg> [LEVEL]
  local line; line="$(date '+%Y-%m-%d %H:%M:%S') [${2:-INFO}] $1"
  echo "[deploy-checkout-sync] $1"
  echo "$line" >> "$LOG_FILE" 2>/dev/null || true
}

write_status() { # write_status <result> <head> <prev> <restarted-csv> <detail>
  # Steps 8b and 10 never change the result; a miss there rides along in the
  # detail. So does the launcher's reason for running the last-known-good copy.
  local detail="${5:-}"
  [ -n "${DRIVER_NOTE:-}" ] && detail="${detail:+$detail; }$DRIVER_NOTE"
  [ -n "${HOST_DAEMON_NOTE:-}" ] && detail="${detail:+$detail; }$HOST_DAEMON_NOTE"
  [ -n "${CLI_ENV_NOTE:-}" ] && detail="${detail:+$detail; }$CLI_ENV_NOTE"
  printf '{"timestamp":"%s","result":"%s","head":"%s","previousHead":"%s","restarted":[%s],"detail":"%s","driver":"%s","driverCommit":"%s","host":"%s"}\n' \
    "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$1" "$2" "$3" \
    "$(echo "${4:-}" | sed 's/[^,]\+/"&"/g')" \
    "$(echo "$detail" | tr '"' "'")" "$DRIVER_KIND" "$DRIVER_COMMIT" "$(hostname)" > "$STATUS_FILE" 2>/dev/null || true
  # One heartbeat per pass: step 10's late amendment rewrites only the file.
  [ "$STATUS_AMEND" = "1" ] || emit_run_heartbeat "$1" "$2" "$3" "${4:-}" "$detail"
}

# Mirror the status into audit_log so the deploy path has a LIVENESS signal
# something else can read (poindexter#977).
#
# The status file alone cannot serve that purpose: it lives at the
# ~/.poindexter root, and the brain container mounts only subdirectories of
# that root (backups/, deploy/, logs/). Mounting the root to expose one JSON
# file would also expose bootstrap.toml — the master key — to a container that
# has no business reading it, and a single-file bind mount goes stale when the
# writer replaces the inode. The DB is already the bus every other component
# reports through, and this script already reaches it (see gpu_work_running),
# so the heartbeat goes there.
#
# Fail-open on EVERY path: a deploy must never be blocked, delayed, or failed
# by the reporting of it. Postgres being unreachable is itself often WHY a
# deploy is failing, and a heartbeat that could hang would turn a bad minute
# into a bad hour. `docker exec` inherits no timeout, hence the explicit one.
emit_run_heartbeat() { # emit_run_heartbeat <result> <head> <prev> <restarted-csv> <detail>
  local result="$1" head="$2" detail="${5:-}"
  # `$` would terminate the $$-quoted literal below; newlines would break the
  # single-statement -c form. Same defusing the offsite backup runner does.
  detail="$(printf '%s' "${detail}" | tr '\n$' ' _' | cut -c1-500)"
  timeout 10 docker exec poindexter-postgres-local psql -U poindexter \
    -d poindexter_brain -tA -c \
    "INSERT INTO audit_log (event_type, source, details, severity)
     VALUES ('deploy_sync_run', 'deploy-checkout-sync',
             jsonb_build_object('result', \$\$${result}\$\$,
                                'head', \$\$${head}\$\$,
                                'detail', \$\$${detail}\$\$,
                                'host', \$\$$(hostname)\$\$,
                                'driver', \$\$${DRIVER_KIND}\$\$,
                                'driver_commit', \$\$${DRIVER_COMMIT}\$\$),
             CASE WHEN \$\$${result}\$\$ = 'error' THEN 'warning' ELSE 'info' END)" \
    >/dev/null 2>&1 || true
}

# Killed from outside: the launcher's limit on the whole pass, or a stop of the
# unit. Say so, or the pass leaves no trace and the brain reads the silence as a
# timer that has stopped. bash runs this once the current child has gone, inside
# the 30 s the launcher allows before SIGKILL.
trap 'trap "" TERM
      log "Pass terminated from outside after ${SECONDS}s (the launcher stops a pass at ${PASS_LIMIT_SEC}s); marker withheld, retries next cycle." ERROR
      write_status error "${head_sha:-}" "${last_deployed:-}" "" "pass terminated after ${SECONDS}s, before it finished"
      exit 143' TERM

# single-backup rotation
if [ -f "$LOG_FILE" ] && [ "$(stat -c%s "$LOG_FILE" 2>/dev/null || echo 0)" -ge "$LOG_MAX_BYTES" ]; then
  mv -f "$LOG_FILE" "$LOG_FILE.1" 2>/dev/null || true
fi

if ! git -C "$DEPLOY_DIR" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  log "ERROR: $DEPLOY_DIR is not a git checkout. Run scripts/setup-deploy-checkout.sh first." ERROR
  write_status error "" "" "" "deploy dir is not a git checkout"
  exit 1
fi

log "Syncing $DEPLOY_DIR to $SOURCE_REMOTE/$SYNC_BRANCH (driver: $DRIVER_KIND${DRIVER_COMMIT:+ from ${DRIVER_COMMIT:0:9}}) ..."
if ! git -C "$DEPLOY_DIR" fetch "$SOURCE_REMOTE" "$SYNC_BRANCH" --prune >>"$LOG_FILE" 2>&1; then
  log "fetch failed" ERROR; write_status error "" "" "" "git fetch failed"; exit 1
fi

# behind-check — fail-safe: unparseable output counts as behind
behind_raw="$(git -C "$DEPLOY_DIR" rev-list --count "HEAD..$SOURCE_REMOTE/$SYNC_BRANCH" 2>/dev/null | tr -d '[:space:]')"
if [[ "$behind_raw" =~ ^[0-9]+$ ]]; then need_reset=$(( behind_raw > 0 )); else need_reset=1; fi

flow_running() {
  local n
  n="$(curl -sf --max-time 3 -X POST "$PREFECT_API_URL/flow_runs/filter" \
        -H 'Content-Type: application/json' \
        -d '{"flow_runs":{"state":{"type":{"any_":["RUNNING"]}}},"limit":1}' 2>/dev/null \
      | python3 -c 'import sys,json;print(len(json.load(sys.stdin)))' 2>/dev/null)" || return 1
  [ "${n:-0}" -gt 0 ]
}

# Media renders are NOT Prefect flows — they run inside the worker's scheduler
# job and hold the Postgres GPU advisory lock for their whole duration
# (poindexter#964: a take was killed while the Prefect queue happened to be
# idle, sailing straight past flow_running). Any granted advisory lock counts
# as GPU work in flight. Fail-open: an unreachable DB must never block deploys.
gpu_work_running() {
  local n
  n="$(docker exec poindexter-postgres-local psql -U poindexter -d poindexter_brain -tA \
        -c "SELECT count(*) FROM pg_locks WHERE locktype='advisory' AND granted" 2>/dev/null \
      | tr -d '[:space:]')" || return 1
  [ "${n:-0}" -gt 0 ]
}

# A media render spends most of its wall-clock in phases that hold NEITHER
# signal above: TTS narration, ASR transcription, caption alignment and the
# ffmpeg composite are CPU work inside the worker's scheduler job, so there is
# no Prefect flow and no GPU advisory lock to see. A deploy landing in that
# window restarted the worker and killed a 35-minute render on 2026-08-08
# 04:32, right after #3079 was meant to have closed exactly this. The
# render's own claim is the reliable marker: dispatched, and the asset its
# lane is owed has not landed yet.
#
# "The asset its lane is owed" is the dispatcher's own rule
# (dispatch_media_pipeline._DONE_TYPE): a long video, unless the post's plan
# asks for a Short only. This check used to wait for a long video on every
# task, so a Short-only render (and every News Short) read as still running
# for the full claim window after it had finished: on 2026-12-20 three merged
# changes sat undeployed for an hour behind a Short that was already stored.
# test_stack_busy.py holds this expression to the dispatcher's.
# Bounded by SYNC_MEDIA_CLAIM_MAX_MIN so a wedged claim cannot block deploys
# forever (media_reconciliation reaps those separately).
MEDIA_CLAIM_MAX_MIN="${SYNC_MEDIA_CLAIM_MAX_MIN:-90}"

media_render_running() {
  local n
  n="$(docker exec poindexter-postgres-local psql -U poindexter -d poindexter_brain -tA \
        -c "SELECT count(*) FROM pipeline_tasks pt
             WHERE pt.media_pipeline_dispatched_at > NOW() - INTERVAL '${MEDIA_CLAIM_MAX_MIN} minutes'
               AND NOT EXISTS (
                     SELECT 1 FROM media_assets ma
                      WHERE ma.task_id = pt.task_id
                        AND ma.type = CASE WHEN COALESCE((SELECT NOT (COALESCE('video_short' = ANY(p.media_to_generate), FALSE)
                                             AND NOT COALESCE('video' = ANY(p.media_to_generate), FALSE))
                                           FROM posts p WHERE p.metadata->>'pipeline_task_id' = pt.task_id
                                           ORDER BY p.created_at DESC LIMIT 1), TRUE)
                                      THEN 'video' ELSE 'video_short' END)" 2>/dev/null \
      | tr -d '[:space:]')" || return 1
  [ "${n:-0}" -gt 0 ]
}

# poindexter#964: the media GRAPH holds a GPU advisory lock only per-lane
# render, and media_render_running() above goes blind the moment ANY video
# asset lands for the task — a dual-lane piece (long-form then short) is
# killable at the boundary between lanes, once the long asset exists but the
# short is still rendering. Reproduced 2026-09-25 17:50:22: poindexter-worker
# was restarted while task cc260343 was 16 minutes into its SECOND lane (the
# long-form asset had already persisted, so media_render_running() read
# "not running"); that render happened to survive the restart, but the gap
# is real and was already diagnosed — unfixed — in this issue's own history.
#
# live_activity's heartbeat (kind='media') spans BOTH lanes of a piece, so a
# FRESH row here is the one signal the asset-existence check above can't see.
# Heartbeat freshness, not claim age — mirrors the liveness check
# media_reconciliation now uses for the identical shape (poindexter#1069).
MEDIA_LIVE_HEARTBEAT_MAX_MIN="${SYNC_MEDIA_LIVE_HEARTBEAT_MAX_MIN:-3}"

media_live_activity_running() {
  local n
  n="$(docker exec poindexter-postgres-local psql -U poindexter -d poindexter_brain -tA \
        -c "SELECT count(*) FROM live_activity
             WHERE kind = 'media'
               AND finished_at IS NULL
               AND updated_at > NOW() - INTERVAL '${MEDIA_LIVE_HEARTBEAT_MAX_MIN} minutes'" 2>/dev/null \
      | tr -d '[:space:]')" || return 1
  [ "${n:-0}" -gt 0 ]
}

stack_busy() { flow_running || gpu_work_running || media_render_running || media_live_activity_running; }

# Wait up to MAX_WAIT_SEC for a gap in flows / GPU work / media renders; still
# busy after that -> write deferred-active-flow and exit 0 (the next timer tick
# retries), unless --force-flow-reset. <what> names the step being held.
wait_for_gap_or_defer() { # wait_for_gap_or_defer <what>
  local what="$1" waited=0
  [ "$NO_FLOW_CHECK" = "1" ] && return 0
  while [ "$waited" -lt "$MAX_WAIT_SEC" ] && stack_busy; do
    log "Active flow run, GPU job, or media render; waiting for a gap before $what (${waited}/${MAX_WAIT_SEC}s)..."
    sleep 5; waited=$((waited + 5))
  done
  if [ "$waited" -ge "$MAX_WAIT_SEC" ] && stack_busy; then
    if [ "$FORCE_FLOW_RESET" = "1" ]; then
      log "No flow gap after ${MAX_WAIT_SEC}s; forcing $what — --force-flow-reset/SYNC_FLOW_FORCE set." WARN
    else
      # Killing an in-flight flow costs a full re-run (media renders:
      # 20-40 GPU-minutes) and wedges the piece's dispatch claim. Deploys
      # are idempotent and retried by the timer, so defer instead.
      log "No flow gap after ${MAX_WAIT_SEC}s; DEFERRING deploy ($what) — an in-flight flow or render holds the slot. Retry lands on the next timer tick; pass --force-flow-reset to override." WARN
      write_status deferred-active-flow "$(git -C "$DEPLOY_DIR" rev-parse HEAD | tr -d '[:space:]')" "" "" "deferred: stack busy after ${MAX_WAIT_SEC}s wait before $what"
      exit 0
    fi
  fi
}

# Seconds an image build may take, for `timeout` (0 = no limit). SECONDS counts
# from the start of this script, so a pass that waited for a gap has less. A
# direct run has no launcher over it, hence no limit: that is also the way to
# push one very slow build through by hand.
build_time_left() {
  local left
  if [ -n "$BUILD_TIMEOUT_SEC" ]; then left="$BUILD_TIMEOUT_SEC"
  elif [ "$DRIVER_KIND" = "direct" ]; then left=0
  else
    left=$(( PASS_LIMIT_SEC - BUILD_RESERVE_SEC - SECONDS ))
    [ "$left" -ge 60 ] || left=60
  fi
  echo "$left"
}
count_build_timeout() { # sets build_timeouts: passes in a row, this one included
  build_timeouts="$(cat "$BUILD_TIMEOUTS_FILE" 2>/dev/null | tr -cd '0-9')"
  build_timeouts=$(( ${build_timeouts:-0} + 1 ))
  printf '%s' "$build_timeouts" > "$BUILD_TIMEOUTS_FILE"
}

# Step 3b (see header). Returns when the clone may move; ends the pass when not.
prebuild_worker_image() {
  local current target last tree ctx f limit rc=0 began why
  if [ "$NO_RESTART" = "1" ] || [ "$NO_PREBUILD" = "1" ]; then return 0; fi
  current="$(git -C "$DEPLOY_DIR" rev-parse HEAD)"
  target="$(git -C "$DEPLOY_DIR" rev-parse "$SOURCE_REMOTE/$SYNC_BRANCH")"
  # From the last clean pass, like the rebuild map: an image an earlier pass
  # left unfinished is still owed. No marker, or no diff: step 5 builds no
  # worker image either.
  last="$(cat "$MARKER_FILE" 2>/dev/null | tr -d '[:space:]')"
  [ -n "$last" ] || return 0
  grep -qE "$WORKER_IMAGE_INPUTS" <<<"$(git -C "$DEPLOY_DIR" diff --name-only "$last" "$target" 2>/dev/null)" || return 0

  if ! tree="$(mktemp -d)" || ! git -C "$DEPLOY_DIR" archive "$target" "$WORKER_CONTEXT" 2>>"$LOG_FILE" | tar -x -C "$tree" 2>>"$LOG_FILE"; then
    # Not a verdict on the image, so not a reason to stop deploying.
    log "could not export ${target:0:9} to build the worker image ahead of the reset; the clone moves first this pass" WARN
    [ -n "${tree:-}" ] && rm -rf "$tree"
    return 0
  fi
  ctx="$tree/$WORKER_CONTEXT"
  # Docker's cache key includes the file mode. The reset rewrites the files that
  # changed, with this umask, as the export just did; the others keep the mode
  # they have in the clone. One that differs re-runs the whole install.
  for f in "${WORKER_LAYER_FILES[@]}"; do
    if [ -e "$ctx/$f" ] && git -C "$DEPLOY_DIR" diff --quiet "$current" "$target" -- "$WORKER_CONTEXT/$f"; then
      chmod --reference="$DEPLOY_DIR/$WORKER_CONTEXT/$f" "$ctx/$f" 2>/dev/null || true
    fi
  done
  log "Building the worker image of ${target:0:9} before the clone moves onto it"
  limit="$(build_time_left)"; began=$SECONDS
  timeout --kill-after=20 "$limit" docker build -t "$PREBUILD_IMAGE" -f "$ctx/Dockerfile.worker" "$ctx" >>"$LOG_FILE" 2>&1 || rc=$?
  rm -rf "$tree"
  case "$rc" in
    0)
      if [ "$limit" -gt 0 ] && [ $(( (SECONDS - began) * 2 )) -gt "$limit" ]; then
        log "The worker image of ${target:0:9} is built, but took $((SECONDS - began))s of this pass; the next pass deploys it."
        write_status deferred-image-ready "$current" "" "" "worker image of ${target:0:9} built; the next pass deploys it"
        exit 0
      fi
      return 0 ;;
    124|137)
      count_build_timeout
      why="image build out of time, $build_timeouts pass(es) in a row: worker image (downloads are kept, the next pass continues)" ;;
    *)
      rm -f "$BUILD_TIMEOUTS_FILE"
      why="the worker image does not build" ;;
  esac
  log "Not moving the clone to ${target:0:9}: $why. The stack stays on ${current:0:9}; retries next cycle." ERROR
  write_status error "$current" "$last" "" "failed steps: image-rebuild; $why; not deploying ${target:0:9}, whose code needs that image"
  exit 0
}

# Step 10 (see header). Never fails the pass: a failure sets CLI_ENV_NOTE, which
# write_status appends to whatever this pass reports. rc 3 = this host never
# installed the host CLI.
sync_host_cli_env() {
  [ -f "$CLI_VENV_SYNC" ] || return 0
  local rc=0
  timeout "$CLI_VENV_TIMEOUT_SEC" bash "$CLI_VENV_SYNC" >>"$LOG_FILE" 2>&1 || rc=$?
  case "$rc" in
    0|3) return 0 ;;
    124) CLI_ENV_NOTE="host CLI env sync timed out after ${CLI_VENV_TIMEOUT_SEC}s" ;;
    *) CLI_ENV_NOTE="host CLI env sync failed (rc=$rc)" ;;
  esac
  log "$CLI_ENV_NOTE — the CLI still runs this clone's code on its previous dependency set, and the launcher retries on the next command. Log: ~/.poindexter/cli-venv-sync.log" ERROR
  return 0
}

systemctl_root() { # unit management needs root; `systemctl show` queries do not
  if [ "$(id -u)" = "0" ]; then systemctl "$@"; else sudo -n systemctl "$@"; fi
}

# ---- host daemons (step 8b; see header) ---------------------------------------
# path regex -> host systemd unit, for every repo file a long-running host daemon
# loads AT START. The scraper resolves its DSN once, by importing
# poindexter.brain.bootstrap, so that module and the two package __init__ files
# Python runs to reach it are in its process as much as gpu-scraper.py is.
# test_deploy_checkout_sync_host_daemons.py loads each daemon's module level and
# fails when a repo file it loaded has no entry here, so a new import cannot slip
# past this table.
declare -A HOST_DAEMON_MAP=(
  ['^scripts/gpu-scraper\.py$']="poindexter-gpu-scraper.service"
  ['^src/cofounder_agent/poindexter/brain/bootstrap\.py$']="poindexter-gpu-scraper.service"
  ['^src/cofounder_agent/poindexter/(brain/)?__init__\.py$']="poindexter-gpu-scraper.service"
  ['^scripts/recovery-agent\.py$']="poindexter-recovery-agent.service"
)

host_daemon_note() { # host_daemon_note <text> [LEVEL]: into the status detail, and the log
  HOST_DAEMON_NOTE="${HOST_DAEMON_NOTE:+$HOST_DAEMON_NOTE; }$1"
  log "host daemons: $1" "${2:-WARN}"
}

record_host_daemon() { # record_host_daemon <unit>: it runs HEAD's copy of its files
  mkdir -p "$HOST_DAEMON_STATE_DIR" 2>/dev/null
  { printf '%s' "$head_sha" > "$HOST_DAEMON_STATE_DIR/$1"; } 2>/dev/null || true
}

# Live processes in a unit's cgroup (zombies are not listed there). More than
# one means the daemon is running a child. Unreadable reads as 0, which never
# holds a restart back: without the file there is nothing to go on.
unit_process_count() { # unit_process_count <unit>
  local cg n=""
  cg="$(systemctl show -p ControlGroup --value "$1" 2>/dev/null)"
  [ -n "$cg" ] && n="$(grep -c . "$CGROUP_ROOT$cg/cgroup.procs" 2>/dev/null)"
  echo "${n:-0}"
}

# Restart each installed, running host daemon whose start-time files changed
# since the tree it runs. Never fails the pass: a miss goes into
# HOST_DAEMON_NOTE, the unit's record stays where it was, and the next pass,
# no-change passes included, tries again. Restarts land in HOST_DAEMON_RESTARTED.
sync_host_daemons() {
  command -v systemctl >/dev/null 2>&1 || return 0
  local units=() unit="" exec_start="" re="" base="" diff="" changed="" active="" started="" procs=0
  local clone="${DEPLOY_DIR%/}/"
  mapfile -t units < <(printf '%s\n' "${HOST_DAEMON_MAP[@]}" | sort -u)
  for unit in "${units[@]}"; do
    # Not installed on this host: the unit is the opt-in, as for the connector.
    [ "$(systemctl show -p LoadState --value "$unit" 2>/dev/null)" = "loaded" ] || continue
    # A unit that runs another tree would reload THAT tree's code on a restart,
    # so restarting it here proves nothing. Say so on every pass until the
    # installer re-renders it onto this clone.
    exec_start="$(systemctl show -p ExecStart --value "$unit" 2>/dev/null)"
    case "$exec_start" in
      *"$clone"*) ;;
      "") host_daemon_note "could not read $unit's ExecStart; not restarted"
          continue ;;
      *) host_daemon_note "$unit does not run from the deploy clone, so merged changes do not reach it; re-run scripts/linux/install-deploy-sync.sh"
         continue ;;
    esac
    base=""
    [ -f "$HOST_DAEMON_STATE_DIR/$unit" ] && base="$(tr -d '[:space:]' < "$HOST_DAEMON_STATE_DIR/$unit")"
    [ "$base" = "$head_sha" ] && continue
    # What is owed: one of its own files changed since the tree it runs. No
    # record yet, or one git cannot diff from, is unknown, and unknown restarts
    # (the bounce's rule for a missing record, step 7).
    changed=""
    if [ -z "$base" ]; then
      changed="no record of the tree it runs"
    elif diff="$(git -C "$DEPLOY_DIR" diff --name-only "$base" "$head_sha" 2>/dev/null)"; then
      for re in "${!HOST_DAEMON_MAP[@]}"; do
        [ "${HOST_DAEMON_MAP[$re]}" = "$unit" ] || continue
        changed="$(grep -E -m1 "$re" <<<"$diff")" && break
      done
      [ -n "$changed" ] && changed="$changed changed"
    else
      changed="cannot diff from ${base:0:9}"
    fi
    if [ -z "$changed" ]; then
      record_host_daemon "$unit"   # none of its files changed: it already runs HEAD's
      continue
    fi
    active="$(systemctl show -p ActiveState --value "$unit" 2>/dev/null)"
    case "$active" in
      active|activating|reloading) ;;
      "") host_daemon_note "could not read whether $unit is running; not restarted ($changed)"
          continue ;;
      *) # `restart` would START it. Stopped or failed, it loads this clone's
         # code whenever it next starts, so nothing is owed.
         log "host daemons: $unit is $active; not starting it ($changed)"
         record_host_daemon "$unit"
         continue ;;
    esac
    # Started after the clone reached this tree (the installer, a reboot,
    # systemd's own Restart=): it already runs HEAD. Same guard as the bounce;
    # an unreadable start time never skips.
    started="$(systemctl show --timestamp=unix -p ExecMainStartTimestamp --value "$unit" 2>/dev/null)"
    started="${started#@}"
    if [[ "$started" =~ ^[0-9]+$ ]] && [ "$started" -gt $((tree_since_epoch + SKEW_MARGIN_SEC)) ]; then
      log "host daemons: $unit started after the clone reached $short_head; not restarting it ($changed)"
      record_host_daemon "$unit"
      continue
    fi
    # A restart kills the unit's whole cgroup. The recovery agent runs its
    # compose reapply as a fire-and-forget child and waits on `sudo systemctl
    # restart` for host units; killing either mid-way is worse than a daemon
    # that stays on its old code for another ten minutes.
    procs="$(unit_process_count "$unit")"
    if [ "$procs" -gt 1 ]; then
      host_daemon_note "$unit is mid-action ($procs processes); restart held for the next pass ($changed)" INFO
      continue
    fi
    if systemctl_root restart "$unit" >>"$LOG_FILE" 2>&1; then
      HOST_DAEMON_RESTARTED="${HOST_DAEMON_RESTARTED:+$HOST_DAEMON_RESTARTED,}$unit"
      record_host_daemon "$unit"
      log "host daemons: restarted $unit onto $short_head ($changed)"
    else
      host_daemon_note "could not restart $unit ($changed): it still runs its previous code, and every pass retries. Without root this needs passwordless sudo for 'systemctl restart $unit'" ERROR
    fi
  done
  return 0
}

reset_at_epoch=""
if [ "$need_reset" = "1" ]; then
  wait_for_gap_or_defer "reset ($behind_raw commit(s) behind)"
  prebuild_worker_image
  # The build can take minutes, and a run may have started meanwhile.
  wait_for_gap_or_defer "reset ($behind_raw commit(s) behind)"
  if ! git -C "$DEPLOY_DIR" reset --hard "$SOURCE_REMOTE/$SYNC_BRANCH" >>"$LOG_FILE" 2>&1; then
    log "reset failed" ERROR; write_status error "" "" "" "git reset --hard failed"; exit 1
  fi
  git -C "$DEPLOY_DIR" clean -fd >>"$LOG_FILE" 2>&1 || true
  reset_at_epoch="$(date -u +%s)"
else
  log "Already at $SOURCE_REMOTE/$SYNC_BRANCH (0 commits behind); no reset needed."
fi

head_sha="$(git -C "$DEPLOY_DIR" rev-parse HEAD | tr -d '[:space:]')"
short_head="${head_sha:0:9}"
log "Deploy checkout now at $short_head ($SOURCE_REMOTE/$SYNC_BRANCH)."

# Since when the clone has been on this tree. The bounce (step 7) leaves alone a
# container that started after it: that container already loaded the tree.
# After a reset it is the reset. Already current means something else moved
# the clone here — a pass that reset and then failed or died, the brain's
# migration-drift probe (reset --hard, then its own `docker restart
# poindexter-worker`), a hand fast-forward — and git's reflog records when.
# The entry counts only if it names HEAD and is no older than HEAD's own commit:
# the clone cannot reach a commit before it exists, and a selector read as an
# index (HEAD@{0}) would otherwise date the move to 1970 and skip every
# container. Otherwise fall back to now, which is still before this pass has
# touched a container.
tree_since_epoch="$reset_at_epoch"
if [ -z "$tree_since_epoch" ]; then
  reflog_sha=""; reflog_sel=""; moved_at=""
  read -r reflog_sha reflog_sel < <(git -C "$DEPLOY_DIR" reflog -1 --date=unix --format='%H %gd' HEAD 2>/dev/null)
  [ "$reflog_sha" = "$head_sha" ] && [[ "$reflog_sel" =~ @\{([0-9]+)\}$ ]] && moved_at="${BASH_REMATCH[1]}"
  committed_at="$(git -C "$DEPLOY_DIR" log -1 --format=%ct HEAD 2>/dev/null)"
  if [[ "$moved_at" =~ ^[0-9]+$ && "$committed_at" =~ ^[0-9]+$ ]] && [ "$moved_at" -ge "$committed_at" ]; then
    tree_since_epoch="$moved_at"
  else
    tree_since_epoch="$(date -u +%s)"
  fi
fi

if [ "$NO_RESTART" = "1" ]; then
  log "--no-restart set; code synced on disk, containers left as-is."
  sync_host_cli_env
  write_status synced-norestart "$head_sha" "" "" ""
  exit 0
fi

last_deployed="$(cat "$MARKER_FILE" 2>/dev/null | tr -d '[:space:]')"
if [ -z "$last_deployed" ]; then
  printf '%s' "$head_sha" > "$MARKER_FILE"
  log "No prior deploy marker; recorded baseline $short_head without restarting."
  sync_host_cli_env
  write_status baseline-recorded "$head_sha" "" "" ""
  exit 0
fi
if [ "$last_deployed" = "$head_sha" ]; then
  log "Containers already on $short_head; nothing to restart."
  # Step 8b runs here too: its record, not the marker, says what a host daemon
  # still owes, so this is where a missed restart is retried.
  sync_host_daemons
  sync_host_cli_env
  write_status synced-no-change "$head_sha" "" "$HOST_DAEMON_RESTARTED" ""
  exit 0
fi

last_short="${last_deployed:0:9}"
log "Code advanced $last_short -> $short_head; deploying."

# poindexter#1068: the gap wait above guards only the RESET. A pass that finds
# the checkout already current (someone fast-forwarded the deploy clone by
# hand, or the previous pass reset then failed) skipped it, yet still goes on
# to rebuild, compose-apply and bounce the worker below. 2026-09-22 02:20 that
# restarted poindexter-worker 43 s into a media render with
# media_render_running true the whole time. So when this pass did not reset,
# hold here instead: everything from this point on restarts containers.
if [ -z "$reset_at_epoch" ]; then
  wait_for_gap_or_defer "restarting onto $short_head (checkout already current)"
fi

# ---- rebuild map (generalized from the ps1's brain-only rebuild) ----------
# path-regex -> compose services (image-baked build inputs). Restarts and
# rebuilds are safe by design; when in doubt about the diff, rebuild brain
# defensively like the ps1 did.
#
# EVERY service whose Dockerfile COPYs source needs an entry here, because
# the compose-apply below runs `--no-build`: without one, a merged change to
# that source is live in the repo and DEAD in the container, with nothing
# saying so. Verified 2026-08-31 — poindexter-auto-embed was running stale
# `services/` code, and the image-gen in-flight guard (poindexter#1024) sat
# merged-but-inert until it was rebuilt by hand.
#
# `tests/unit/scripts/test_deploy_rebuild_map_coverage.py` derives the
# expected set from the Dockerfiles themselves and fails when a baked service
# has no entry, so the next sidecar cannot re-open this gap silently.
declare -A REBUILD_MAP=(
  # brain lives under poindexter/ (poindexter#1046 step 2). brain-daemon is the
  # only image that bakes it: the worker bind-mounts src/cofounder_agent, and
  # auto-embed's own entry below already covers poindexter/.
  ['^src/cofounder_agent/poindexter/(brain/|__init__\.py$)']="brain-daemon"
  # Every service built from Dockerfile.worker, not just the first two. They
  # bind-mount src/cofounder_agent over the baked `COPY . .`, so source edits
  # only need the restart below — but the poetry-installed dependency layer and
  # the Dockerfile itself are baked. pipeline-bot was missing: every dependency
  # bump left it on the old packages (verify-deploy-identity flagged it stale
  # 2026-09-28, image a week older than its poetry.lock). The Dockerfile path
  # also read scripts/Dockerfile.worker, which does not exist — the file lives
  # in the build context — so a Dockerfile edit rebuilt none of the three.
  # demo-recorder is the fourth: a profile-gated `compose run --rm` one-shot
  # that builds this Dockerfile into the worker's own image tag. Naming it
  # costs a cached second build of that tag, and it is never started here:
  # it has no running service container, so 6a-bis leaves it parked.
  ['^src/cofounder_agent/(pyproject\.toml|poetry\.lock|Dockerfile\.worker)$']="worker prefect-worker pipeline-bot demo-recorder"
  ['^scripts/Dockerfile\.gpu-exporter$|^scripts/nvidia-smi-exporter\.py$']="gpu-exporter"
  # Both voice agents build this Dockerfile into one image and both are
  # profile-gated. On the operator host both are parked (`voice` since
  # 2026-08-19; `voice-dev` since 2026-06-21, the paid claude -p path), so a
  # rebuild refreshes the image and 6a-bis leaves them stopped. One the
  # operator has started by hand is live, so it is recreated onto the new image.
  ['^scripts/Dockerfile\.voice-agent$']="voice-agent-livekit voice-agent-claude-code"
  # backup-offsite/ is a SIBLING of backup/, so '^scripts/backup/' never
  # matched it — the offsite runner could change without a rebuild.
  ['^scripts/Dockerfile\.backup$|^scripts/backup/|^scripts/backup-offsite/']="backup-daily backup-hourly backup-offsite"
  # GPU sidecars — each bakes ONE server .py, which is the whole reason they
  # need a rebuild at all (the images themselves exist for torch/CUDA deps).
  ['^scripts/(Dockerfile\.image-gen|image-gen-server\.py)$']="image-gen-server"
  ['^scripts/(Dockerfile\.wan|wan-server\.py)$']="wan-server"
  ['^scripts/(Dockerfile\.stable-audio|stable-audio-server\.py)$']="stable-audio-server"
  ['^scripts/(Dockerfile\.rife|rife-server\.py)$']="rife-server"
  ['^scripts/Dockerfile\.chatterbox$|^scripts/tts_sidecars/']="chatterbox"
  ['^scripts/(Dockerfile\.comfyui|comfyui-extra-model-paths\.yaml)$']="comfyui"
  # auto-embed bakes the whole poindexter/ package (one COPY since
  # poindexter#1046) into a minimal image (short pip list, no poetry deps). It
  # cannot bind-mount the tree the worker does: adding a single COPY once let
  # three LLM providers register whose SDKs the image lacks, and every
  # embedding store failed. So it is baked on purpose — and therefore must
  # rebuild when poindexter/ changes, which is most backend merges; compose
  # recreates it each time because its image content genuinely changed.
  ['^scripts/(Dockerfile\.auto-embed|auto-embed\.py)$|^src/cofounder_agent/poindexter/']="auto-embed"
)
rebuild_services=""; diff_ok=0
if diff_paths="$(git -C "$DEPLOY_DIR" diff --name-only "$last_deployed" "$head_sha" 2>/dev/null)"; then
  diff_ok=1
  for re in "${!REBUILD_MAP[@]}"; do
    # here-string, not `echo | grep -q`: under pipefail a diff longer than the pipe
    # buffer makes echo take SIGPIPE when grep -q exits early, and the map entry
    # silently does not fire (stack#3626 found this shape in unit-tests.yml).
    if grep -qE "$re" <<<"$diff_paths"; then
      rebuild_services="$rebuild_services ${REBUILD_MAP[$re]}"
    fi
  done
else
  log "Could not diff $last_short..$short_head; rebuilding brain-daemon defensively." WARN
  rebuild_services="brain-daemon"
fi

# connector change detection (diff-uncomputable -> defensive full treatment,
# same posture as the brain rebuild above)
mcp_changed=0; mcp_deps_changed=0
if [ "$diff_ok" = "1" ]; then
  grep -qE '^mcp-server/' <<<"$diff_paths" && mcp_changed=1
  grep -qE '^mcp-server/(pyproject\.toml|uv\.lock)$' <<<"$diff_paths" && mcp_deps_changed=1
else
  mcp_changed=1; mcp_deps_changed=1
fi
rebuild_services="$(echo "$rebuild_services" | tr ' ' '\n' | sort -u | grep -v '^$' | tr '\n' ' ' | sed 's/ $//')"

build_failed=0; build_unfinished=""; build_timed_out=""; build_timeouts=0; build_mounted=""
# A service rolled back at THIS sha is not rebuilt again — the same image would
# fail the same gate every 10 minutes. The marker clears itself when HEAD moves.
gate_skipped=""
if [ -n "$rebuild_services" ] && [ -f "$ROLLBACK_MARKER_FILE" ]; then
  rb_sha="$(head -n1 "$ROLLBACK_MARKER_FILE" 2>/dev/null | awk '{print $1}')"
  if [ "$rb_sha" = "$head_sha" ]; then
    rb_services="$(head -n1 "$ROLLBACK_MARKER_FILE" | cut -d' ' -f2-)"
    kept=""
    for svc in $rebuild_services; do
      case " $rb_services " in *" $svc "*) gate_skipped="${gate_skipped:+$gate_skipped }$svc" ;; *) kept="${kept:+$kept }$svc" ;; esac
    done
    rebuild_services="$kept"
    [ -n "$gate_skipped" ] && log "Not rebuilding $gate_skipped: rolled back at $short_head (deploy-rolled-back-sha); merge a fix to retry." WARN
  fi
fi

# ---- which rebuilt services are live? (read BEFORE anything is touched) ----
# Naming a service on `docker compose up` STARTS it, whatever its `profiles:`
# say (verified on compose 5.5.1). So 6a-bis must never name, and the health
# gate must never watch, a rebuilt service that is not live, and neither may
# rest on the recreate plan alone: when the plan cannot run, or compose-apply
# failed and there is no plan, the fallbacks would otherwise reach a parked
# service (voice-agent-livekit, parked since 2026-08-19, is in REBUILD_MAP).
# Building is unaffected. `build <svc>` leaves a stopped service stopped, and
# compose moves it onto the new image the next time it starts it.
#
# service_state <svc> -> running | stopped | unknown. It goes through
# start-stack.sh like every compose call here, so it queries the project the
# apply uses and can never match a same-named service of another project.
# `ps -q <svc>` lists that service's running containers. Naming the service
# enables its profile for the query, so a parked one reads "stopped". It
# leaves out `compose run` one-offs, so a demo-recorder bake in flight does
# not count; `-a` would count that and every exited container. Each id is
# confirmed with docker inspect in case a compose's `ps` lists stopped
# containers. A restarting (crash-looping) container IS running to docker,
# which is right: it is meant to be up, on the new image, in front of the gate.
service_state() { # service_state <compose service>
  local out id
  out="$(bash "$DEPLOY_DIR/scripts/start-stack.sh" ps -q "$1" 2>>"$LOG_FILE")" || { echo unknown; return; }
  while IFS= read -r id; do
    [[ "$id" =~ ^[0-9a-f]{12,64}$ ]] || continue  # stdout is data (see the stranded sweep)
    if [ "$(docker inspect -f '{{.State.Running}}' "$id" 2>/dev/null)" = "true" ]; then
      echo running; return
    fi
  done <<<"$out"
  echo stopped
}
# The recreate check (6a-bis) uses this to tell "this pass recreated it"
# from "it was already running that image", and "parked before this pass" from
# "started by this pass and then died".
# Taken here because the worker-image services are recreated right after their build.
apply_started_epoch="$(date -u +%s)"
declare -A state_before=()
for svc in $rebuild_services; do state_before[$svc]="$(service_state "$svc")"; done

# ---- never let a service nobody runs hold up the ones that are running -------
# Every rebuild shares the launcher's 900 s budget (one `build` call then). On
# 2026-12-24 a one-line edit to Dockerfile.voice-agent put the parked voice
# agents in that call on a host with no voice image: their 3.3 GB base layer
# came down at 0.2 MB/s, every pass was killed at 900 s, and the worker's own
# rebuild started from nothing each time. Five passes and 50 GB of downloads
# later nothing had deployed. A stopped service whose image is not here has
# nothing to refresh, so it is dropped. Anything uncertain is still built.
#
# service_image <svc> -> its image reference, or nothing when it can't be read.
# Only that one field leaves the pipe: the config carries secrets. Every
# profile is on, because naming one parked service fails when it depends on a
# service of another profile ("no such service: livekit"), and
# `config --images <svc>` lists its dependencies' images too.
service_image() {
  bash "$DEPLOY_DIR/scripts/start-stack.sh" --profile '*' config --format json 2>>"$LOG_FILE" \
    | python3 -c 'import json, sys
c = json.load(sys.stdin); s = c["services"][sys.argv[1]]
print(s.get("image") or c["name"] + "-" + sys.argv[1])' "$1" 2>/dev/null
}
kept=""; not_built=""
for svc in $rebuild_services; do
  if [ "${state_before[$svc]}" = "stopped" ]; then
    img="$(service_image "$svc")"
    # Only docker saying the image is absent counts; any other failure builds.
    # `|| true`: inspect exits 1 for an absent image, which is the answer.
    img_err=""
    [ -n "$img" ] && img_err="$(docker image inspect "$img" 2>&1 >/dev/null || true)"
    if [[ "${img_err,,}" == *"no such image"* ]]; then
      not_built="${not_built:+$not_built }$svc"
      continue
    fi
  fi
  kept="${kept:+$kept }$svc"
done
if [ -n "$not_built" ]; then
  log "Not building $not_built: stopped, and no image on this host to refresh. To use one, build it first: start-stack.sh build <service>."
  rebuild_services="$kept"
fi

# ---- the stack's compose project, for every container looked up by label ----
# A container found by its compose SERVICE label alone is found in every project
# on the host, and `docker ps` lists the newest first. Throwaway projects from
# worktrees reuse the stack's service names (the consumer compose file): on
# 2026-09-28 `seedorder-repro` left exited brain-daemon and worker containers
# newer than the stack's. Unscoped, the next brain rebuild would have
# snapshotted that container, could have gated it ("exited" = a failed deploy)
# and rolled the stack's brain back over it, and the recreate check read "2
# containers" as "recreate to be safe". The game-mode re-park (6c) has the same
# lookup and would stop the other project's sidecar while leaving the stack's
# GPU sidecars warm. The name comes from compose itself, through start-stack.sh
# like every compose call here, not from a second parse of bootstrap.toml.
# --no-interpolate keeps every environment value (secrets included) out of the
# output. Resolved once, on first use. Empty = lookups are not project-scoped,
# as before, and the pass says so.
compose_project=""; compose_project_resolved=0
resolve_compose_project() {
  [ "$compose_project_resolved" = "1" ] && return 0
  compose_project_resolved=1
  compose_project="$(bash "$DEPLOY_DIR/scripts/start-stack.sh" config --format json --no-interpolate 2>>"$LOG_FILE" \
    | python3 -c 'import json, sys; print(json.load(sys.stdin).get("name") or "")' 2>>"$LOG_FILE")"
  [[ "$compose_project" =~ ^[a-z0-9][a-z0-9_-]*$ ]] || {
    log "could not resolve the stack's compose project; container lookups by service label are not project-scoped this pass" WARN
    compose_project=""
  }
  return 0
}
if [ -n "$rebuild_services" ] && [ -f "$HEALTH_GATE" ]; then resolve_compose_project; fi

gate_pre_ok=0
if [ -n "$rebuild_services" ] && [ "$NO_GATE" = "0" ] && [ -f "$HEALTH_GATE" ]; then
  # The snapshot TAGS each running image as <repository>:rollback-<service>.
  # Recording its id is not enough: under the containerd image store the build
  # below deletes the old image record as it moves the tag, even while the
  # container still runs it, so a rollback to an id "restores" nothing. Until
  # 2026-09-28 that is all the snapshot did, and every rollback would have
  # failed on "No such image" — unnoticed, because none ever fired. So the
  # snapshot's per-service notes (its stderr: what a failed gate could roll
  # back to) are logged on EVERY pass, and one that cannot roll a service back
  # is a WARN, before the build rather than at the moment a rollback is needed.
  # `2>&1 >file` in that order on purpose: stdout (the JSON the verify half
  # reads) goes to the file and stderr (the notes) is captured. Swapped, the
  # notes would land inside the JSON and the verify half would fail to read it.
  # shellcheck disable=SC2086,SC2069
  snap_notes="$(python3 "$HEALTH_GATE" snapshot --project "$compose_project" --services $rebuild_services 2>&1 >"$GATE_SNAPSHOT_FILE")" && gate_pre_ok=1
  while IFS= read -r note; do
    case "$note" in
      "") ;;
      "no rollback image for "*) log "health gate: $note" WARN ;;
      *) log "health gate: $note" ;;
    esac
  done <<<"$snap_notes"
  [ "$gate_pre_ok" = "1" ] || log "health gate: snapshot failed; rollback unavailable this pass" WARN
fi
if [ -n "$rebuild_services" ]; then
  log "Build inputs changed in $last_short..$short_head; rebuilding: $rebuild_services"
  build_live=""; build_parked=""
  for svc in $rebuild_services; do
    if [ "${state_before[$svc]:-unknown}" = "stopped" ]; then
      build_parked="${build_parked:+$build_parked }$svc"
    elif [[ " $WORKER_IMAGE_SERVICES " == *" $svc "* ]]; then
      build_mounted="${build_mounted:+$build_mounted }$svc"
    else
      build_live="${build_live:+$build_live }$svc"
    fi
  done
  # Separate builds, not one: on 2026-12-23 the parked voice image (a 3.3 GB base
  # layer, which docker pulls from the start each time) shared one build with
  # the worker and the brain, and none of them could be deployed until it was done.
  for group in "$build_mounted" "$build_live" "$build_parked"; do
    [ -n "$group" ] || continue
    if [ -n "$build_timed_out" ]; then
      build_failed=1; build_unfinished="$build_unfinished $group"
      log "not building $group this pass: the build before it used up the time" WARN
      continue
    fi
    limit="$(build_time_left)"; rc=0
    # shellcheck disable=SC2086 — deliberate word-split of the service list
    timeout --kill-after=20 "$limit" bash "$DEPLOY_DIR/scripts/start-stack.sh" build $group >>"$LOG_FILE" 2>&1 || rc=$?
    case "$rc" in
      0)
        # Their code moved with the clone, so they do not wait for the other
        # builds. Only running ones are named; compose-apply below covers a miss.
        if [ "$group" = "$build_mounted" ]; then
          swap=""
          for svc in $group; do [ "${state_before[$svc]}" = "running" ] && swap="${swap:+$swap }$svc"; done
          # shellcheck disable=SC2086
          [ -z "$swap" ] || bash "$DEPLOY_DIR/scripts/start-stack.sh" up -d --no-build --no-deps $swap >>"$LOG_FILE" 2>&1 \
            || log "could not move $swap onto the new image yet; compose-apply tries again" WARN
        fi ;;
      124|137)
        build_failed=1; build_unfinished="$build_unfinished $group"; build_timed_out="$group"
        log "image build of $group ran out of time after ${limit}s; continuing — marker withheld. Finished downloads are kept, and the next pass continues from them." ERROR ;;
      *)
        build_failed=1; build_unfinished="$build_unfinished $group"
        log "image rebuild failed ($group); continuing — marker withheld, retries next cycle." ERROR ;;
    esac
  done
fi
if [ -n "$build_timed_out" ]; then
  count_build_timeout
else
  rm -f "$BUILD_TIMEOUTS_FILE"
fi

# The tag has done its work: the layers now belong to the deployed image.
[ -z "$build_mounted" ] || [ "$build_failed" = "1" ] || docker rmi "$PREBUILD_IMAGE" >/dev/null 2>&1 || true

# ---- compose-apply (recreates changed-stanza / freshly-built services) ----
# Retried once on failure, because the common failure here is a TRANSIENT race,
# not a bad config. When a recreated service is one that others declare
# `depends_on: <it>: service_healthy` (prometheus has 1 dependent, brain-daemon
# has 6), compose can be waiting on the pre-recreate container while that very
# container is replaced, and the wait dies with
# `dependency failed to start: ... No such container: <id>`. The dependents are
# then left CREATED-but-never-started.
#
# Left alone this self-perpetuates: the failed recreate never stamps the new
# config-hash, so the next pass tries the same recreate and loses the same race,
# every 10 minutes. Observed 2026-08-27 — worker + grafana were stranded down
# and each pass re-stranded them. A second immediate attempt converges (the
# dependency is already recreated and healthy by then), which is exactly what
# the 10-minutes-later retry was accomplishing, minus the outage in between.
#
# While the operator is gaming, the services game mode parked are left out of
# the apply. A plain `up -d` starts every stopped service, so until 2026-12-25
# each deploy started all of them on the GPU mid-game and step 6c stopped them
# again about 90 seconds later. They still get their new config and image:
# `up --no-start` recreates a changed container without running it, and the
# brain starts it when the game is over. If the list cannot be read the apply
# runs unnamed, as before, and 6c is the net.
#
# Same keys as services/game_mode.py + brain/compose_drift_probe.py; the
# timestamp compare happens in Postgres (ISO-8601 in bash is not worth getting
# wrong), NULLIF turns the "off" sentinel '' into no row. Fail-open: an
# unreachable DB means "not in game mode" — never block a deploy on this.
game_mode_active() {
  local active
  active="$(docker exec poindexter-postgres-local psql -U poindexter -d poindexter_brain -tA \
      -c "SELECT (NULLIF(value,'')::timestamptz > now())::int FROM app_settings WHERE key='game_mode_until'" 2>/dev/null \
      | tr -d '[:space:]')" || return 1
  [ "${active:-0}" = "1" ]
}
game_mode_setting() { # game_mode_setting <key> <default>
  local v
  v="$(docker exec poindexter-postgres-local psql -U poindexter -d poindexter_brain -tA \
      -c "SELECT value FROM app_settings WHERE key='$1'" 2>/dev/null | tr -d '[:space:]')"
  echo "${v:-$2}"
}
held_services=""; apply_services=""; held_failed=0
if game_mode_active; then
  game_parked=" $(game_mode_setting game_mode_parked_services "speaches,chatterbox,stable-audio-server,image-gen-server,wan-server,comfyui" | tr ',' ' ') "
  while IFS= read -r svc; do
    [[ "$svc" =~ ^[A-Za-z0-9][A-Za-z0-9_.-]*$ ]] || continue  # stdout is data (see the stranded sweep)
    case "$game_parked" in
      *" $svc "*) held_services="${held_services:+$held_services }$svc" ;;
      *) apply_services="${apply_services:+$apply_services }$svc" ;;
    esac
  done < <(bash "$DEPLOY_DIR/scripts/start-stack.sh" config --services 2>>"$LOG_FILE" || true)
  if [ -z "$apply_services" ]; then
    held_services=""
    log "game mode active, but the service list could not be read; applying everything, then parking again" WARN
  elif [ -n "$held_services" ]; then
    log "game mode active: not starting $held_services"
  fi
fi
apply_failed=0
for attempt in 1 2; do
  [ "$attempt" = "2" ] && log "Retrying compose-apply once (transient dependency race)..." WARN
  log "Applying compose from clone: start-stack.sh up -d --no-build (attempt $attempt/2)"
  # shellcheck disable=SC2086 — deliberate word-split of the service list
  if bash "$DEPLOY_DIR/scripts/start-stack.sh" up -d --no-build $apply_services >>"$LOG_FILE" 2>&1; then
    apply_failed=0
    break
  fi
  apply_failed=1
  [ "$attempt" = "1" ] && sleep "$APPLY_RETRY_SETTLE_SEC"
done
[ "$apply_failed" = "1" ] && \
  log "compose-apply failed twice; continuing to container restarts — marker withheld, retries next cycle." ERROR

if [ -n "$held_services" ]; then
  # shellcheck disable=SC2086
  bash "$DEPLOY_DIR/scripts/start-stack.sh" up --no-start --no-build --no-deps $held_services >>"$LOG_FILE" 2>&1 || {
    held_failed=1
    log "could not update the parked services ($held_services); marker withheld, retries next cycle." ERROR
  }
fi

# ---- stranded names (6a-ter) ----
# compose recreates a container by renaming the old one to `<id>_<name>` while
# it brings up the replacement. An apply that dies mid-recreate (the dependency
# race above) can leave the RUNNING container under that temporary name, and
# the retry does not rename it back: on 2026-10-14 the worker ran for minutes
# as `5ad23a82015e_poindexter-worker` (and auto-embed likewise). compose finds
# its containers by label, so the stack kept serving, but everything that
# addresses a container by NAME missed it: this script's own restart step
# logged "skip 'poindexter-worker' (not present)", and the brain's probes and
# every `docker exec poindexter-worker` in tooling would have too. A rename
# restarts nothing. A stranded name whose real name is also taken is left for
# compose and logged, never guessed at.
repair_stranded_names() {
  local c base
  resolve_compose_project
  # Only the stack's own containers: another compose project on this host (a
  # throwaway consumer-stack checkout) can strand a same-named container too.
  if [ -z "$compose_project" ]; then
    log "  stranded-name check skipped: the stack's compose project is unknown" WARN
    return 0
  fi
  while IFS= read -r c || [ -n "$c" ]; do
    case "$c" in
      [0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]_poindexter-*) ;;
      *) continue ;;
    esac
    base="${c#*_}"
    if docker inspect "$base" >/dev/null 2>&1; then
      log "  stranded name $c: '$base' exists too; leaving both for compose" WARN
      continue
    fi
    if docker rename "$c" "$base" >>"$LOG_FILE" 2>&1; then
      log "  renamed stranded container $c -> $base" WARN
    else
      log "  could not rename stranded container $c -> $base" ERROR
    fi
  done < <(docker ps -a --filter "name=_poindexter-" \
    --filter "label=com.docker.compose.project=${compose_project}" --format '{{.Names}}' 2>/dev/null || true)
}
repair_stranded_names

# ---- recreate check: is every rebuilt service on its new image? (6a-bis) ----
# compose-apply above already recreates a container whose rebuilt image has
# different content — it compares the platform manifest digest it recorded on
# the container with the one the tag now names — and leaves one alone when the
# rebuild changed nothing. This step checks that it did, per service, with the
# same comparison, and force-recreates only what is still on the previous
# image: normally nothing.
#
# History, because the wrong version of this cost a restart per deploy. On
# 2026-09-22 the identity check (step 6d) reported five just-rebuilt services
# as "rebuilt and never recreated", and a `--dry-run` showed compose leaving
# them `Running`. The conclusion drawn — compose never recreates a same-tag
# rebuild — was wrong: under the containerd image store every build mints a
# new image ID (the OCI index carries a fresh attestation manifest) around an
# unchanged platform manifest, so those five were no-op rebuilds that compose
# correctly left alone, and the ID comparison was the false positive. The step
# written from it force-recreated EVERY rebuilt service, so each one compose
# had just recreated started a second time about a minute later: 16 of 48
# brain starts from 09-20 to 09-27 came 72-138 s after the previous one. The
# 09-27 deploy of 49d4052c7 shows it plainly: `Container poindexter-brain-daemon
# Recreate` in step 6, then a second recreate here.
#
# Parked services are left alone, and that is decided from liveness
# (service_state above) BEFORE the plan, so it holds on every path. A rebuilt
# service is live if it was running before this pass touched it, or is running
# after compose-apply. Either check alone loses one: "after" misses a service
# compose-apply recreated that then died, which must still be gated; "before"
# misses a stopped service the apply started. A service that is
# neither is parked (voice). It is never passed to the plan, never named in
# `up --force-recreate` (which enables its profile and starts it), and never
# gated below, where "exited" reads as a failed deploy whose rollback starts it.
# This runs even when compose-apply failed: the gate needs it then too. A state
# that cannot be read starts nothing and withholds the marker.
#
# Fail-safe in one direction only: a LIVE service the plan cannot account for
# is recreated, exactly as before. A failed recreate withholds the marker so
# the next pass retries — the service would otherwise sit on the old image with
# the pass recorded as deployed.
recreate_now=""; recreate_failed=0; parked_services=""
live_services=""; state_unknown=""; state_failed=0
for svc in $rebuild_services; do
  case " $held_services " in *" $svc "*)
    parked_services="${parked_services:+$parked_services }$svc"
    log "  not recreating $svc: parked by game mode; it starts on the new image when the game is over"
    continue ;;
  esac
  before="${state_before[$svc]:-unknown}"; now="(not read)"
  [ "$before" = "running" ] || now="$(service_state "$svc")"
  case "$before/$now" in
    running/*|*/running) live_services="${live_services:+$live_services }$svc" ;;
    stopped/stopped)
      parked_services="${parked_services:+$parked_services }$svc"
      log "  not recreating $svc: not running before this pass or after compose-apply (parked); a named recreate would start it" ;;
    *) state_unknown="${state_unknown:+$state_unknown }$svc" ;;
  esac
done
if [ -n "$state_unknown" ]; then
  state_failed=1
  log "could not read whether $state_unknown is running (start-stack.sh ps failed); not recreated or gated, since that could start a parked service — marker withheld, retries next cycle." ERROR
fi
if [ -n "$live_services" ] && [ "$apply_failed" = "0" ]; then
  plan=""
  if [ -f "$HEALTH_GATE" ]; then
    # shellcheck disable=SC2086
    if ! plan="$(python3 "$HEALTH_GATE" recreate-plan --since "$apply_started_epoch" \
                   --project "$compose_project" --services $live_services 2>>"$LOG_FILE")"; then
      log "recreate check: could not compare images; recreating every live rebuilt service to be safe" WARN
      plan=""
    fi
  fi
  for svc in $live_services; do
    action=""; why=""
    while IFS=$'\t' read -r p_action p_svc p_why; do
      if [ "$p_svc" = "$svc" ]; then action="$p_action"; why="$p_why"; break; fi
    done <<<"$plan"
    case "$action" in
      skip)
        log "  not recreating $svc: $why" ;;
      parked)
        parked_services="${parked_services:+$parked_services }$svc"
        log "  not recreating $svc: $why" ;;
      *)
        recreate_now="${recreate_now:+$recreate_now }$svc"
        log "  recreating $svc: ${why:-no image comparison available; recreating to be safe}" WARN ;;
    esac
  done
  if [ -n "$recreate_now" ]; then
    # shellcheck disable=SC2086
    if bash "$DEPLOY_DIR/scripts/start-stack.sh" up -d --no-build --no-deps \
         --force-recreate $recreate_now >>"$LOG_FILE" 2>&1; then
      log "  recreated: $recreate_now"
    else
      recreate_failed=1
      log "force-recreate of $recreate_now failed; still on the previous image — marker withheld, retries next cycle." ERROR
    fi
  fi
fi

# ---- bounce-on-change with redundancy guard --------------------------------
# Once per tree. A pass that did NOT reset (HEAD unchanged since the last pass)
# and whose HEAD is already the tree the containers were bounced onto is a retry
# of some other failed step; bouncing again would kill whatever the worker is
# doing for nothing (stack#3661). No bounce record yet (first pass after this
# change, or the file was removed) means "unknown": bounce once and record,
# exactly the pre-3661 behaviour.
#
# Per container, a process that started after the clone reached this tree
# (tree_since_epoch, above) is already running it and is skipped: one that
# compose-apply or the rebuilt-service recreate started moments ago, or one the
# drift probe restarted after moving the clone. Until 2026-09-28 this check ran
# only when the same pass had reset, so a pass that found the clone already
# current `docker restart`ed a container it had itself just recreated, seconds
# earlier. That hit worker on every such dependency deploy (it is in REBUILD_MAP
# and in RESTART_CONTAINERS), and pipeline-bot too once stack#4144 mapped it.
restart_failed=0; restarted=""; skipped=""; bounce_skipped=0; held=""
last_bounced="$(cat "$BOUNCE_MARKER_FILE" 2>/dev/null | tr -d '[:space:]')"
if [ -z "$reset_at_epoch" ] && [ -n "$last_bounced" ] && [ "$last_bounced" = "$head_sha" ]; then
  bounce_skipped=1
  log "Containers already restarted onto $short_head on an earlier pass; not bouncing again (only the step that failed retries)."
fi
for c in "${RESTART_CONTAINERS[@]}"; do
  [ "$bounce_skipped" = "1" ] && break
  if ! docker container inspect "$c" >/dev/null 2>&1; then
    log "  skip '$c' (not present)"; continue
  fi
  # Its new image is still downloading, and this tree may import a package only
  # that image has. It keeps running the code it already loaded until the image
  # is in, and compose-apply then recreates it.
  if [[ " $build_timed_out " == *" ${c#poindexter-} "* ]]; then
    held="${held:+$held }$c"; log "  not restarting '$c': its image build ran out of time" WARN; continue
  fi
  # Empty means no guard (bounce): in $((...)) it would read as epoch 0 and
  # skip every container.
  if [ -n "$tree_since_epoch" ]; then
    started_at="$(docker container inspect -f '{{.State.StartedAt}}' "$c" 2>/dev/null)"
    started_epoch="$(date -u -d "$started_at" +%s 2>/dev/null || echo "")"
    if [ -n "$started_epoch" ] && [ "$started_epoch" -gt $((tree_since_epoch + SKEW_MARGIN_SEC)) ]; then
      skipped="$skipped$c "; log "  skip '$c' (already restarted onto this tree at $started_at)"; continue
    fi
  fi
  if docker restart "$c" >>"$LOG_FILE" 2>&1; then
    restarted="${restarted:+$restarted,}$c"; log "  restarted '$c'"
  else
    restart_failed=1; log "  FAILED to restart '$c'" ERROR
  fi
done
# Record the tree the containers are now on -- even if another step of this pass
# fails and withholds MARKER_FILE, the next pass must not bounce them again.
[ "$restart_failed" = "0" ] && [ -z "$held" ] && printf '%s' "$head_sha" > "$BOUNCE_MARKER_FILE"

# ---- Grafana alert-rule reload (step 7b) -----------------------------------
# Grafana reads file-provisioned alert rules only at start or on
# POST /api/admin/provisioning/alerting/reload, which needs provisioning:reload.
# On Grafana OSS only the server admin has it, never a service account, so the
# worker's render_grafana_alerts job (token auth) cannot apply a rule change:
# until 2026-10-24 a change under provisioning/alerting reached this clone and
# sat unapplied until Grafana next restarted. Reload from inside the container
# with its own admin credentials, which never leave it. Fail-soft: a missed
# reload is a log line and a status note, never a withheld marker; a pass that
# retries another step reloads again, which is harmless.
grafana_reload_note=""
if ! git -C "$DEPLOY_DIR" diff --quiet "$last_deployed" "$head_sha" -- "$GRAFANA_ALERTING_DIR" 2>/dev/null; then
  if docker container inspect "$GRAFANA_CONTAINER" >/dev/null 2>&1; then
    # shellcheck disable=SC2016  # expanded inside the container, not here
    reload_code="$(docker exec "$GRAFANA_CONTAINER" sh -c 'curl -s -o /dev/null -w "%{http_code}" -X POST -u "${GF_SECURITY_ADMIN_USER:-admin}:${GF_SECURITY_ADMIN_PASSWORD}" http://localhost:3000/api/admin/provisioning/alerting/reload' 2>>"$LOG_FILE")"
    if [ "$reload_code" = "200" ]; then
      log "Grafana alert rules changed; reloaded them in '$GRAFANA_CONTAINER'."
    else
      grafana_reload_note="grafana alert reload returned '${reload_code:-nothing}'"
      log "Grafana alert rules changed but the reload returned '${reload_code:-nothing}'; they apply at the next Grafana restart." WARN
    fi
  else
    log "Grafana alert rules changed; '$GRAFANA_CONTAINER' is not present, nothing to reload."
  fi
fi

# ---- Prometheus reload (step 7c) -------------------------------------------
# Prometheus reads its config and rule files only at start or on POST /-/reload.
# The worker's render_prometheus_rules job reloads when the rules IT renders
# change, so an edit to the static files reached this clone and waited for that
# or a restart. On 2026-12-30 the pass that retired the GlitchTip worker left the
# old rule loaded, watching for a container that was gone. Prometheus keeps its
# running config when the new one is invalid, and answers with an error. Same
# fail-soft contract as 7b.
prometheus_reload_note=""
if ! git -C "$DEPLOY_DIR" diff --quiet "$last_deployed" "$head_sha" -- "$PROMETHEUS_DIR" 2>/dev/null; then
  if docker container inspect "$PROMETHEUS_CONTAINER" >/dev/null 2>&1; then
    if docker exec "$PROMETHEUS_CONTAINER" wget -q -O /dev/null --post-data= http://localhost:9090/-/reload >>"$LOG_FILE" 2>&1; then
      log "Prometheus config or rules changed; reloaded them in '$PROMETHEUS_CONTAINER'."
    else
      prometheus_reload_note="prometheus reload failed"
      log "Prometheus config or rules changed but the reload failed; it keeps the old ones until it restarts or reloads." WARN
    fi
  else
    log "Prometheus config or rules changed; '$PROMETHEUS_CONTAINER' is not present, nothing to reload."
  fi
fi

# ---- mounted-file restart (step 7d) -----------------------------------------
# A container that mounts one FILE keeps the file it started with: git writes a
# changed file as a new one, and the mount still holds the old. Compose sees the
# same path and recreates nothing. `docker restart` looks the path up again.
# Same fail-soft contract as 7b. A stopped container is left stopped, and one
# that started after the clone reached this tree already has the new file.
mount_restart_note=""; mount_seen=" "
for entry in "${FILE_MOUNT_MAP[@]}"; do
  c="${entry%%=*}"
  [[ "$mount_seen" == *" $c "* ]] && continue
  git -C "$DEPLOY_DIR" diff --quiet "$last_deployed" "$head_sha" -- "${entry#*=}" 2>/dev/null && continue
  mount_seen="$mount_seen$c "
  if [ "$(docker container inspect -f '{{.State.Running}}' "$c" 2>/dev/null)" != "true" ]; then
    log "'${entry#*=}' changed; '$c' is not running, nothing to restart."; continue
  fi
  if [ -n "$tree_since_epoch" ]; then
    started_epoch="$(date -u -d "$(docker container inspect -f '{{.State.StartedAt}}' "$c" 2>/dev/null)" +%s 2>/dev/null || echo "")"
    [ -n "$started_epoch" ] && [ "$started_epoch" -gt $((tree_since_epoch + SKEW_MARGIN_SEC)) ] && continue
  fi
  if docker restart "$c" >>"$LOG_FILE" 2>&1; then
    log "'${entry#*=}' changed; restarted '$c'."
  else
    mount_restart_note="${mount_restart_note:+$mount_restart_note; }restart of $c failed"
    log "'${entry#*=}' changed but '$c' did not restart; it keeps the old file until it does." WARN
  fi
done

# ---- stranded-container sweep (safety net) --------------------------------
# A container in `created` state has NEVER been started — that state is only
# ever an interrupted recreate, never an operator's intent. A deliberately
# stopped service sits in `exited` instead, and note that those ARE still
# listed here: `poindexter-livekit` and `poindexter-voice-agent-livekit`
# survive as exited containers even with the `voice` profile out of
# compose_profiles (parked 2026-08-19, deliberately). Filtering on `created`
# is what keeps this sweep from un-parking them. That distinction is the whole
# safety argument for starting these unattended — do NOT widen the filter to
# `exited`, and do not reach for `compose start`, which would take the whole
# lot up.
#
# This runs even when compose-apply succeeded, and independently of the restart
# loop above: the loop only covers RESTART_CONTAINERS, and `docker restart` can
# itself race a recreate that is still in flight (2026-08-27: the loop logged
# "restarted 'poindexter-worker'" while the container it had just been handed
# was replaced underneath it — the worker stayed down for the rest of the
# cycle). The project is resolved through start-stack.sh so this uses the same
# COMPOSE_PROJECT_NAME the apply did, rather than a second copy of the
# bootstrap parsing that could drift from it.
stranded_failed=0; stranded_started=""
while IFS=$'\t' read -r c c_service; do
  [ -z "$c" ] && continue
  # A parked service recreated above is `created` on purpose until the game ends.
  case " $held_services " in *" ${c_service:-?} "*) continue ;; esac
  # A container name and nothing else. start-stack.sh's stdout is DATA here,
  # but any preamble output that lands on stdout becomes a fake "container":
  # on 2026-09-23 a Grafana host notice (#3976) made every pass run
  # `docker start "Grafana dashboard links will point at: …"`, fail, and exit
  # 1 — blocking all deploys. start-stack.sh now sends that to stderr; this
  # guard is so the NEXT stray echo warns instead of halting the fleet.
  if ! [[ "$c" =~ ^[A-Za-z0-9][A-Za-z0-9_.-]*$ ]]; then
    log "  ignoring non-container line on start-stack.sh stdout: '$c' (it should go to stderr)" WARN
    continue
  fi
  log "  stranded '$c' (created, never started) — starting" WARN
  if docker start "$c" >>"$LOG_FILE" 2>&1; then
    stranded_started="${stranded_started:+$stranded_started,}$c"
  else
    stranded_failed=1; log "  FAILED to start stranded '$c'" ERROR
  fi
done < <(bash "$DEPLOY_DIR/scripts/start-stack.sh" ps --status=created --format '{{.Name}}	{{.Service}}' 2>/dev/null || true)
[ -n "$stranded_started" ] && log "Recovered stranded containers: $stranded_started" WARN

# ---- health gate: did what we just rebuilt / restarted actually come up? ----
# Rebuilt services: watch until healthy; on a definitive failure roll back onto
# the pre-rebuild image (from the snapshot above) and page critical with the
# container's last log lines. Bounced bind-mount containers: watch and page only.
gate_result=""; gate_rolled_back=""
if [ "$NO_GATE" = "0" ] && [ -f "$HEALTH_GATE" ] && { [ -n "$rebuild_services" ] || [ -n "$restarted" ]; }; then
  gate_units=""
  # Live services only (6a-bis), minus any the plan found parked. A parked
  # service is not meant to be running: gating it would read "exited" as a
  # broken image, and the rollback (`up --force-recreate`) would start it.
  # Liveness is read whether or not compose-apply succeeded, so this holds
  # on a pass with no plan too. An unreadable one is not gated either. Nor is
  # one whose build failed this pass: a rollback would record this sha as not to
  # be rebuilt for it, and the rebuild is exactly what it still needs.
  for svc in $live_services; do
    case " $parked_services $build_unfinished " in *" $svc "*) continue ;; esac
    gate_units="${gate_units:+$gate_units }$svc"
  done
  for c in $(echo "$restarted" | tr ',' ' '); do gate_units="${gate_units:+$gate_units }container:$c"; done
  if [ -n "$gate_units" ]; then
    gate_args=(verify --sha "$head_sha" --project "$compose_project" --stack-cmd "bash $DEPLOY_DIR/scripts/start-stack.sh")
    if [ "$gate_pre_ok" = "1" ]; then gate_args+=(--snapshot "$GATE_SNAPSHOT_FILE"); else gate_args+=(--no-rollback); fi
    # shellcheck disable=SC2086
    gate_json="$(python3 "$HEALTH_GATE" "${gate_args[@]}" --services $gate_units 2>>"$LOG_FILE")"; gate_rc=$?
    case "$gate_rc" in
      0) log "health gate: all healthy ($gate_units)"; gate_result="healthy" ;;
      2) gate_rolled_back="$(printf '%s' "$gate_json" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(" ".join(k for k,v in d.items() if v.get("rolled_back")))' 2>/dev/null)"
         printf '%s %s\n' "$head_sha" "$gate_rolled_back" > "$ROLLBACK_MARKER_FILE"
         log "health gate: ROLLED BACK $gate_rolled_back at $short_head — previous image restored, critical alert sent, this sha will not be rebuilt for them. $gate_json" ERROR
         gate_result="rolled back: $gate_rolled_back" ;;
      1) log "health gate: unhealthy without rollback: $gate_json" ERROR; gate_result="unhealthy (see alert)" ;;
      *) log "health gate: gate itself failed (rc=$gate_rc): $gate_json" ERROR; gate_result="gate error rc=$gate_rc" ;;
    esac
  fi
fi

# ---- identity check (step 6d, 2026-09-20) ---------------------------------
# The health gate above answers "is it healthy". This answers "is it running
# the code we just deployed" — a different question with a different failure.
# A container running month-old code is perfectly healthy: it passes the gate,
# passes the restart-loop probe, and `docker ps` shows it green. That is how a
# brain change was merged, pulled, and never reached the running daemon on
# 2026-09-20 (the brain image is BAKED; a pull moves no code into it).
# Advisory: it reports, it does not roll back — a stale image is a missed
# rebuild, not a broken deploy, and auto-rebuilding here would race step 6b.
IDENTITY_CHECK="$DEPLOY_DIR/scripts/linux/verify_deploy_identity.py"
if [ "$NO_GATE" = "0" ] && [ -f "$IDENTITY_CHECK" ]; then
  identity_out="$(python3 "$IDENTITY_CHECK" --repo "$DEPLOY_DIR" 2>>"$LOG_FILE")"; identity_rc=$?
  case "$identity_rc" in
    0) log "identity check: every running container matches the checkout" ;;
    1) log "identity check: STALE container(s) — running code that is not the checkout. $(printf '%s' "$identity_out" | tr '\n' ' ')" WARN ;;
    *) log "identity check: could not run (rc=$identity_rc)" WARN ;;
  esac
fi

# ---- game-mode re-park (step 6c) ------------------------------------------
# A safety net since 2026-12-25: the apply above no longer starts these, so this
# only finds one that was running already or that another step started.
reparked=""; repark_failed=0
if game_mode_active; then
  resolve_compose_project
  proj_filter=(); [ -n "$compose_project" ] && proj_filter=(--filter "label=com.docker.compose.project=${compose_project}")
  prefix="$(game_mode_setting game_mode_container_prefix poindexter-)"
  for svc in $(game_mode_setting game_mode_parked_services "speaches,chatterbox,stable-audio-server,image-gen-server,wan-server,comfyui" | tr ',' ' '); do
    # Resolve by compose service label: container_name isn't always prefix+service
    # (stable-audio-server runs as poindexter-stable-audio).
    # ${proj_filter[@]+...}: an empty array is an unbound variable under set -u on older bash.
    c="$(docker ps -a --filter "label=com.docker.compose.service=${svc}" ${proj_filter[@]+"${proj_filter[@]}"} --format '{{.Names}}' 2>/dev/null | head -n1)"
    c="${c:-${prefix}${svc}}"
    [ "$(docker inspect -f '{{.State.Running}}' "$c" 2>/dev/null)" = "true" ] || continue
    if docker stop -t 20 "$c" >>"$LOG_FILE" 2>&1; then
      reparked="${reparked:+$reparked,}$c"
    else
      repark_failed=1; log "game mode: FAILED to re-park '$c'" ERROR
    fi
  done
  [ -n "$reparked" ] && log "game mode active: re-parked $reparked (compose-apply had started them)" WARN
fi

# ---- claude.ai-connector sync (host systemd unit, not compose) -------------
# poindexter-mcp-http.service runs mcp-server/http_server.py out of THIS
# clone; before 2026-08-16 it ran from the operator checkout and mcp-server
# merges silently never reached the phone surface (PR #3247 needed a manual
# FF + restart). ExecStart is .venv/bin/python (not `uv run`), so dependency
# changes need an explicit `uv sync`; a missing venv (first pass after
# setup-deploy-checkout.sh) is self-healed the same way. .venv/ is
# gitignored, so the reset+clean above spare it.
mcp_failed=0; mcp_venv_python="$DEPLOY_DIR/mcp-server/.venv/bin/python"

mcp_unit_loaded() {
  command -v systemctl >/dev/null 2>&1 || return 1
  [ "$(systemctl show -p LoadState --value "$MCP_UNIT" 2>/dev/null)" = "loaded" ]
}

# The mcp_changed / mcp_deps_changed flags come from the MARKER-based diff, which
# is identical on every retrying pass; without this record the connector was
# re-synced and restarted every 10 minutes alongside the worker (stack#3661).
last_connector="$(cat "$CONNECTOR_MARKER_FILE" 2>/dev/null | tr -d '[:space:]')"
connector_done_for_head=0; [ -n "$last_connector" ] && [ "$last_connector" = "$head_sha" ] && connector_done_for_head=1
if mcp_unit_loaded; then
  need_uv_sync=0; need_mcp_restart=0
  if [ "$connector_done_for_head" = "1" ]; then
    log "connector: already synced+restarted for $short_head on an earlier pass; skipping."
  else
    [ "$mcp_deps_changed" = "1" ] && need_uv_sync=1
    [ "$mcp_changed" = "1" ] && need_mcp_restart=1
  fi
  [ -x "$mcp_venv_python" ] || need_uv_sync=1   # self-heal a missing venv (always)
  [ "$need_uv_sync" = "1" ] && need_mcp_restart=1  # fresh deps => reload process

  if [ "$need_uv_sync" = "1" ]; then
    UV_BIN="${SYNC_UV_BIN:-$(command -v uv || true)}"
    if [ -z "$UV_BIN" ]; then
      for cand in "$HOME/.local/bin/uv" "$HOME/.cargo/bin/uv"; do
        [ -x "$cand" ] && { UV_BIN="$cand"; break; }
      done
    fi
    if [ -z "$UV_BIN" ]; then
      log "connector: uv not found but $DEPLOY_DIR/mcp-server needs a venv sync; install uv or set SYNC_UV_BIN." ERROR
      mcp_failed=1
    elif "$UV_BIN" sync --directory "$DEPLOY_DIR/mcp-server" >>"$LOG_FILE" 2>&1; then
      log "connector: mcp-server venv synced"
    else
      log "connector: uv sync failed for $DEPLOY_DIR/mcp-server" ERROR
      mcp_failed=1
    fi
  fi

  if [ "$mcp_failed" = "0" ] && [ "$need_mcp_restart" = "1" ]; then
    if systemctl_root restart "$MCP_UNIT" >>"$LOG_FILE" 2>&1; then
      restarted="${restarted:+$restarted,}$MCP_UNIT"; log "connector: restarted $MCP_UNIT"
    else
      log "connector: FAILED to restart $MCP_UNIT (root or passwordless sudo for systemctl required — see the unit header)" ERROR
      mcp_failed=1
    fi
  fi
  [ "$mcp_failed" = "0" ] && printf '%s' "$head_sha" > "$CONNECTOR_MARKER_FILE"
elif [ "$mcp_changed" = "1" ]; then
  log "connector: mcp-server/ changed but $MCP_UNIT is not installed on this host; skipping."
fi

# ---- host daemons (step 8b) -------------------------------------------------
# Fail-soft, so it is not part of the outcome below: a miss is in
# HOST_DAEMON_NOTE, which write_status adds to the detail.
sync_host_daemons
[ -n "$HOST_DAEMON_RESTARTED" ] && restarted="${restarted:+$restarted,}$HOST_DAEMON_RESTARTED"

# ---- outcome (step independence: marker only on a fully-clean pass) --------
if [ "$build_failed" = "0" ] && [ "$apply_failed" = "0" ] && [ "$held_failed" = "0" ] && [ "$recreate_failed" = "0" ] && [ "$state_failed" = "0" ] && [ "$restart_failed" = "0" ] && [ "$stranded_failed" = "0" ] && [ "$mcp_failed" = "0" ]; then
  printf '%s' "$head_sha" > "$MARKER_FILE"
  detail=""
  [ -n "$rebuild_services" ] && detail="rebuilt: $rebuild_services"
  # Normally empty: compose-apply recreates what changed. Non-empty means it
  # left something on the previous image and this pass had to repair it.
  [ -n "$recreate_now" ] && detail="${detail:+$detail; }recreated after compose-apply: $recreate_now"
  [ -n "$parked_services" ] && detail="${detail:+$detail; }left parked: $parked_services"
  [ -n "$skipped" ] && detail="${detail:+$detail; }skipped already-fresh: $skipped"
  [ "$bounce_skipped" = "1" ] && detail="${detail:+$detail; }restarts skipped: containers already on $short_head"
  # Surface the recovery in the status file even on a clean pass — a sweep that
  # had to act means the apply raced, and a silent self-heal is how a recurring
  # fault stays invisible.
  [ -n "$stranded_started" ] && detail="${detail:+$detail; }recovered stranded: $stranded_started"
  [ -n "$grafana_reload_note" ] && detail="${detail:+$detail; }$grafana_reload_note"
  [ -n "$prometheus_reload_note" ] && detail="${detail:+$detail; }$prometheus_reload_note"
  [ -n "$mount_restart_note" ] && detail="${detail:+$detail; }$mount_restart_note"
    [ -n "$gate_result" ] && detail="${detail:+$detail; }health gate: $gate_result"
    [ -n "$gate_skipped" ] && detail="${detail:+$detail; }not rebuilt (rolled back at this sha): $gate_skipped"
  log "Pipeline now running $short_head. ${detail}"
  write_status deployed "$head_sha" "$last_deployed" "$restarted" "$detail"
else
  steps=""
  [ "$build_failed" = "1" ] && steps="${steps}image-rebuild "
  [ "$apply_failed" = "1" ] && steps="${steps}compose-apply "
  [ "$held_failed" = "1" ] && steps="${steps}parked-services "
  [ "$recreate_failed" = "1" ] && steps="${steps}recreate-rebuilt "
  [ "$state_failed" = "1" ] && steps="${steps}service-state "
  [ "$restart_failed" = "1" ] && steps="${steps}container-restart "
  [ "$stranded_failed" = "1" ] && steps="${steps}stranded-start "
  [ "$mcp_failed" = "1" ] && steps="${steps}mcp-connector "
  note=""; [ "$bounce_skipped" = "1" ] && note="; restarts skipped: containers already on $short_head"
  [ -n "$build_timed_out" ] && note="$note; image build out of time, $build_timeouts pass(es) in a row: $build_timed_out (downloads are kept, the next pass continues)"
  [ -n "$held" ] && note="$note; left on their running code until the image is built: $held"
  log "Deploy pass incomplete (failed: $steps); NOT recording marker — retries next cycle$note." ERROR
  write_status error "$head_sha" "$last_deployed" "$restarted" "failed steps: $steps$note"
  exit 1
fi

# ---- host CLI environment (step 10) ---------------------------------------
# Last, once the pass is recorded: this step can neither delay a container step
# nor cost the marker if the deploy-sync launcher's per-run timeout cuts it
# short. A pass with a failed step (exit 1 above) leaves it to the next pass and
# to the CLI launcher.
sync_host_cli_env
if [ -n "$CLI_ENV_NOTE" ]; then
  STATUS_AMEND=1
  write_status deployed "$head_sha" "$last_deployed" "$restarted" "$detail"
fi
