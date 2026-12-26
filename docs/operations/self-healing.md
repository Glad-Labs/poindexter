# Self-healing

Poindexter tries to fix a problem before it tells you about it. This page covers what it fixes by itself, what reaches your phone, how to change either, and what to do when the self-healing is the problem.

Three parts do the work:

| Part                                         | Where it runs                       | What it does                                                                      |
| -------------------------------------------- | ----------------------------------- | --------------------------------------------------------------------------------- |
| [The brain's checks](#what-the-brain-checks) | `poindexter-brain-daemon` container | Every 5 minutes, checks the services and restarts what it safely can              |
| [The firefighter](#the-firefighter)          | Same container, every 30 seconds    | When an alert is about to be sent and you have a rule for it, tries the fix first |
| [The Recovery Agent](#the-recovery-agent)    | On the host, outside Docker         | Does what a container can't: restarts Ollama, re-applies the compose file         |

Every automatic fix follows the same three rules. It is limited to a few attempts in a time window. If it works, it is recorded but doesn't page you. If it fails or runs out of attempts, it pages.

## See what it has been doing

- **System Health** dashboard (`/d/system-health-merged`), row **Self-Healing / Remediation**: fixes that worked, fixes that didn't, and the latest actions.
- **Findings** dashboard (`/d/findings`): everything the checks reported, sent or not.
- `docker logs poindexter-brain-daemon --since 1h`: `[SELF-HEAL]` and `[firefighter]` lines.

Which checks are failing now, and for how many runs in a row? In the database:

```sql
SELECT entity, value::int AS failures, updated_at
  FROM brain_knowledge
 WHERE source = 'probe_failure_state' AND attribute = 'consecutive_failures' AND value <> '0'
 ORDER BY 2 DESC;
```

## Which brain notices page

"Page" means Telegram **and** Discord. A "notice" is Discord only.

| What happened                                                                                                                                                                                                        | You get                         |
| -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------- |
| The site or the API is down for 2 checks in a row                                                                                                                                                                    | Page                            |
| An automatic fix failed, couldn't run, or used up its attempts                                                                                                                                                       | Page                            |
| A check classed as critical fails 3 times in a row: `db_ping`, `ollama_models`, `worker_error_rate`, `disk_space`, `public_site`, `gpu_temperature`; or `silent_alerter` finds the alerts themselves have gone quiet | Page                            |
| An outside service we depend on reports a major outage                                                                                                                                                               | Page                            |
| Power readings from the PC stop, if it is metered                                                                                                                                                                    | Page                            |
| Any other check fails 3 times in a row (approval queue, publishing pace, quality, traffic…)                                                                                                                          | Notice                          |
| A fix worked, or something recovered                                                                                                                                                                                 | Notice                          |
| A service is up but under strain ("degraded")                                                                                                                                                                        | Notice, and it is not restarted |

Alerts and findings that come through the dispatcher are routed by their severity instead: `critical` and `error` page, `warning` is a notice. See [findings-routing.md](../architecture/findings-routing.md).

Four checks stay quiet while Alertmanager is healthy, because a Prometheus alert covers the same failure: `db_ping`, `ollama_models`, `embeddings_freshness` and `publish_rate`.

**To change a check's channel**, name it with its severity. It takes effect on the next cycle:

```bash
poindexter settings set brain_probe_severity_overrides '{"worker_error_rate": "warning", "cadence_slo": "critical"}'
```

A message that fails to send is retried up to 3 times (`brain_notify_send_attempts`). If Discord took a critical alert but Telegram didn't, the alert's `dispatch_result` says so.

## What the brain checks

### Core services

Every cycle the brain asks the site, the API and the worker whether they are up. A worker that answers "degraded" is busy, not down, so it is left alone. A worker that doesn't answer for 2 checks (`brain_restart_consecutive_failures`) is restarted. You are paged when the site or the API has been down for 2 checks (`brain_service_down_page_consecutive_failures`).

### Checks that can fix what they find

| Check                                                               | Watches                                             | What it does                                                                         |
| ------------------------------------------------------------------- | --------------------------------------------------- | ------------------------------------------------------------------------------------ |
| `worker_error_rate`, `stuck_tasks`, `public_site`                   | The worker answers, tasks move, the site loads      | Restarts the worker. Not when runs fail but the worker answers: that isn't its fault |
| `grafana_datasources`                                               | Grafana can read its data sources                   | Restarts Grafana                                                                     |
| `ollama_models`, `ollama_embedding`                                 | Ollama answers and has models                       | Restarts Ollama through the Recovery Agent                                           |
| `migration_drift_probe`                                             | The database has every migration the code has       | Restarts the worker, which applies them. Waits for running work to finish            |
| `compose_drift_probe`                                               | Containers match the compose file                   | [Re-applies the compose file](#containers-that-dont-match-the-compose-file)          |
| `prefect_stuck_flow_probe`                                          | A content run holds the only slot without progress  | [Ends the run](#a-content-run-that-blocks-the-queue)                                 |
| `backup_watcher`, `offsite_backup_watch`                            | Backups are recent                                  | Restarts the backup container. An off-site backup that stays broken pages            |
| `auto_embed_watch`                                                  | The search index is being updated                   | Restarts the embedder                                                                |
| `postiz_queue_watch`                                                | Social posts leave Postiz's queue                   | Restarts Postiz                                                                      |
| `mcp_http_probe`                                                    | The MCP server answers                              | Restarts it through the Recovery Agent                                               |
| `comfyui_ram_watch`, `sidecar_ram_watch`, `ollama_runner_ram_watch` | System memory held by idle GPU services             | Restarts the idle one to get the memory back                                         |
| `outlet_guard_probe`                                                | The PC's smart plug is on                           | Switches it back on, only when the UPS confirms the PC is on battery                 |
| `docker_port_forward_probe`                                         | Published ports work. For Docker Desktop on Windows | [Restarts the container](#ports-that-stop-answering-windows), never the database     |

A check restarts the same thing at most once every 15 minutes. The ones in their own file have their own limits, in settings named after them.

### Checks that only report

| Check                                                                  | Reports                                                                                 |
| ---------------------------------------------------------------------- | --------------------------------------------------------------------------------------- |
| `container_restart_loop_probe`                                         | A container that keeps restarting, with its last log lines. Pages                       |
| `container_health_watch`                                               | [A container that is running but unhealthy](#a-container-that-is-running-but-unhealthy) |
| `restore_test_probe`                                                   | A backup that doesn't restore. Tested daily                                             |
| `deploy_sync_probe`                                                    | Deploys have stopped, or one is failing                                                 |
| `data_freshness_probe`                                                 | [A data feed has gone quiet](#a-data-feed-has-gone-quiet)                               |
| `smart_monitor`                                                        | A failing drive                                                                         |
| `clock_skew_probe`                                                     | [The database clock is wrong](db-clock-skew.md)                                         |
| `operator_url_probe`                                                   | A dashboard or tool you use stopped answering, or a dashboard link is dead              |
| `scheduled_workflow_watch`, `pr_staleness_probe`, `branch_drift_probe` | Scheduled CI, forgotten pull requests, a server running old code                        |
| `glitchtip_triage_probe`, `discord_bot_probe`                          | New application errors; the Discord bot is unreachable                                  |
| `business_probes`, `post_performance_probe`                            | Quiet webhooks, silent alerting, posts nobody reads                                     |

The host's own scheduled jobs are watched by Prometheus: `PoindexterSystemdUnitFailed` fires when a `poindexter-*` unit has been failed for a while, and `PoindexterSystemdTimerStale` when a timer hasn't fired for 10 days. The second is only a backstop: a **daily** job that silently stops is noticed after 10 days, not after one. A job's unit reads "inactive" between runs, which is normal.

### On a new install

A service that has never answered is logged, not paged, because a small install doesn't run everything the settings mention. To be paged for those too, set `operator_url_probe_page_never_reachable` to `true`. The restore test waits until the install is a day old.

### Run a check now

The time of each check's last run is stored, so restarting the brain doesn't run them all. To make one run on the next start, delete its time and restart the brain:

```sql
DELETE FROM brain_knowledge WHERE entity = 'probe.post_performance' AND attribute = 'last_run_at';
```

To reset a check's failure count and its 15-minute wait, delete the rows with `source = 'probe_failure_state'` for the same entity, then restart the brain.

## When the brain won't restart something

All restarts by the brain go through one function, `docker_utils.restart_container`. It says no in two cases, and neither counts as a failure:

- **The container started less than 2 minutes ago** (`brain_docker_restart_min_uptime_seconds`). The worker needs 40 to 90 seconds to come up, and a second restart would kill it halfway. It doesn't matter who did the first restart. A restart you ask for in the console skips this rule.
- **The container doesn't exist right now**, because compose is replacing it.

The checks simply look again on their next cycle, though the skipped try still uses up one attempt for the migration, backup, embedder and Postiz checks, so a container that stays broken still reaches you. The firefighter pages straight away with the reason.

A restart may take up to `brain_docker_restart_timeout_seconds` (90). That has to be longer than the container's own stop time, which is 75 seconds for the worker. Otherwise a restart that works is reported as failed.

**Restarting from the console.** The Restart button puts a request in a queue, and the brain carries it out within about 10 seconds. It refuses two containers, because the request could never be marked done: `poindexter-brain-daemon` runs the queue and `poindexter-postgres-local` stores it. Restart those by hand:

```bash
docker restart poindexter-brain-daemon
```

The GPU scheduler uses the same queue to get video memory back. The brain skips its requests when the container holds less memory than `vram_reclaim_min_freed_gb`, or when it can't tell.

## The firefighter

The firefighter sits between an alert and your phone. For an alert you have a rule for, it does this:

1. Run the rule's action and hold the page.
2. Wait, then check whether the alert has stopped.
3. If it has, record it and stay quiet. If it hasn't, page, on the channels the alert would have used.

An alert without a rule pages as usual. Rules live only in the database. A new install has none, so it does nothing until you add one.

### Manage the rules

```bash
poindexter firefighter rule list
```

Changes take effect within 30 seconds, without a restart. `show`, `disable`, `enable` and `rm` take a rule's number or `--alert <name>`.

**Restart a container when its alert fires:**

```bash
poindexter firefighter rule add \
  --action restart_container \
  --alert PyroscopeDown \
  --param container=poindexter-pyroscope \
  --description "Restart Pyroscope when it is down."
```

There are three actions:

| Action                 | What it does                                                                   |
| ---------------------- | ------------------------------------------------------------------------------ |
| `restart_container`    | Restarts one container                                                         |
| `restart_host_service` | Restarts a service on the host through the Recovery Agent. Today only `ollama` |
| `run_auto_remediate`   | Clears stuck tasks now. It also runs every 5 minutes without a rule            |

Only add a rule for something a restart really fixes and that is safe to interrupt. Don't write one for the containers that render (image-gen, wan), the worker or the Prefect worker: a restart there throws away work in progress.

To see which alerts have fired, by name:

```sql
SELECT alertname, count(*), max(received_at) FROM alert_events GROUP BY 1 ORDER BY 2 DESC;
```

### How it decides a fix worked

It depends on who sends the alert:

| Sent by                                 | Fixed when                                                                                   | Default wait |
| --------------------------------------- | -------------------------------------------------------------------------------------------- | ------------ |
| One of the brain's checks, or a finding | It hasn't fired again                                                                        | 120 seconds  |
| Alertmanager or Grafana                 | A "resolved" message arrives. Silence isn't enough, because they repeat only every few hours | 600 seconds  |

Change the wait for one rule with `--verify-after <seconds>`. It has to be longer than the alert needs to fire again. For a Prometheus rule that means its `for:` time plus 5 minutes.

If the same thing breaks again after a fix that worked, it is fixed again. The limit is 3 tries per hour for the same alert and action. After that it pages. So something that breaks every 45 minutes is restarted every time and **you never hear about it**. If you want to, give the rule a tighter limit when you add it:

```bash
poindexter firefighter rule add \
  --action restart_container \
  --alert PyroscopeDown \
  --param container=poindexter-pyroscope \
  --max-attempts 2 --window-minutes 360
```

There is no edit command: remove the old rule first.

### Host services — `restart_host_service`

Ollama runs on the host, not in a container, so it needs its own action:

```bash
poindexter firefighter rule add \
  --action restart_host_service \
  --alert PoindexterOllamaDown \
  --param service=ollama \
  --description "Restart Ollama when it doesn't answer."
```

Before restarting, the brain asks Ollama itself, twice. If it gets any answer, it doesn't restart and pages instead: the alert was then about the network, and a restart would only kill running work. This restarts the main Ollama (`ollama-primary`, port 11434), not the second one.

**Stopping Ollama on purpose?** Turn the rule off first, or it is started again within minutes. The brain's own check also restarts it, after 10 to 15 minutes, so for longer maintenance stop the Recovery Agent too.

```bash
poindexter firefighter rule disable --alert PoindexterOllamaDown
```

### Safety guardrails

- `ops_firefighter_enabled` = `false` turns all of it off. Every alert then pages.
- At most `ops_firefighter_max_actions_per_hour` (10) actions an hour, all rules together.
- It never restarts the database or the brain. That is fixed in the code, because each would destroy the record of its own restart. Add more names with `ops_firefighter_restart_denylist`.
- `ops_firefighter_action_allowlist` limits which actions may run.
- When it had a rule but didn't act, the page ends with the reason: `Not auto-remediated (restart_container: circuit breaker tripped).`

### When there is no rule: the local model

If an alert without a rule keeps repeating, the brain asks a small local model whether one of the actions would help. It has to repeat, or last 10 minutes, before it is asked, and it is asked once. Alerts about Ollama or the GPU are never sent, since the model runs on them. `restart_host_service` is never offered.

**It only observes.** `ops_firefighter_llm_dry_run` is `true`: what it would have done is written down, not done. On the operator's machine it was asked about 100 times between 2026-09-28 and 2026-12-26 and never chose an action, which is mostly right: nearly all of these alerts are failed jobs that a restart doesn't fix.

Before you let it act, look at two panels on the System Health dashboard:

- **LLM long-tail looks by outcome.** "Abstained" is the model saying no action fits. "No answer" means it didn't reply in 30 seconds, usually because a video render had the graphics card. Before 2026-12-27 those were counted as "abstained".
- **LLM dry-run picks.** Would you have done each of these yourself? The `without_the_action` column shows whether the alert stopped by itself, in which case a restart would have been credited with nothing.

An alert where you agree with the model and that comes back is better served by a rule. To let it act anyway:

```bash
poindexter settings set ops_firefighter_llm_dry_run false
```

The model is `ops_firefighter_model` (`ollama/granite4.2:3b`). Keep it small, about 2 GB, because it may have to load while a render is using the card. The current one was chosen over `llama3.2:3b` because it declines when unsure. In 55 test answers the older model confidently picked a wrong action 27 times, this one once.

## The Recovery Agent

A small web server on the host (`scripts/recovery-agent.py`, port 9841) that does what the brain can't do from inside a container. It needs a token, and it only knows three jobs:

| Job               | What it does on Linux                           | Asked by                              |
| ----------------- | ----------------------------------------------- | ------------------------------------- |
| `ollama`          | `systemctl restart ollama-primary.service`      | The Ollama checks and the firefighter |
| `mcp-http`        | `systemctl restart poindexter-mcp-http.service` | `mcp_http_probe`                      |
| `compose-reapply` | `start-stack.sh up -d --no-build`               | `compose_drift_probe`                 |

It is optional. Without it, those fixes fail and page you with `recovery agent URL/token not configured`.

Is it running? You want `200`:

```bash
curl -s -o /dev/null -w "%{http_code}\n" http://localhost:9841/healthz
```

### Linux recovery agent

1. Pick a token and put it in `~/.poindexter/bootstrap.toml` as `poindexter_recovery_token`. Give the brain the same one: `poindexter settings set mcp_http_probe_recovery_token <token> --secret`.
2. Install the service. The second command fills in your user name and paths:

   ```bash
   sudo install -m 644 ~/.poindexter/deploy/glad-labs-stack/infrastructure/systemd/poindexter-recovery-agent.service /etc/systemd/system/
   bash ~/.poindexter/deploy/glad-labs-stack/scripts/linux/install-deploy-sync.sh --no-start
   sudo systemctl enable --now poindexter-recovery-agent
   ```

3. Let your user run exactly these restarts without a password. Create the file with `sudo visudo -f /etc/sudoers.d/poindexter-recovery`:

   ```
   <user> ALL=(root) NOPASSWD: /usr/bin/systemctl restart ollama-primary.service, /usr/bin/systemctl restart poindexter-mcp-http.service, /usr/bin/systemctl restart poindexter-recovery-agent.service
   ```

4. Tell the brain where it is:

   ```bash
   poindexter settings set mcp_http_probe_recovery_url http://host.docker.internal:9841/recover
   ```

systemd restarts the agent if it crashes, and a deploy restarts it when its code changes ([ci-deploy-chain.md](ci-deploy-chain.md)). Put settings for this machine only in `sudo systemctl edit poindexter-recovery-agent.service`; the installer overwrites the unit file itself.

### Windows recovery agent

It runs as the Scheduled Task "Poindexter Recovery Agent", started at logon through `scripts/recovery-agent.cmd`. It knows the same three jobs. For `ollama` it stops every running Ollama and starts `ollama serve` again without the tray icon. Nothing restarts the task if it hangs, so install the watchdog once, from an elevated PowerShell:

```powershell
.\scripts\recovery-agent-watchdog.ps1 -Install
```

## Specific problems

### Containers that don't match the compose file

When a container is missing, or its image, mounts, ports or environment differ from the compose file, the brain asks the Recovery Agent to run `start-stack.sh up -d --no-build`, which replaces only what differs. After 3 tries in an hour (`compose_drift_host_recover_cap_per_window`) it pages, at most once an hour while nothing changes.

A missing container is **not** reported when:

- its compose profile is off. The brain reads the active profiles from `COMPOSE_PROFILES`, which `start-stack.sh` sets from `compose_profiles` in bootstrap.toml. To have another profile watched, add it there and run `start-stack.sh up -d`.
- it starts on demand (`compose_drift_on_demand_services`).
- compose created it less than 15 minutes ago and it is waiting for another service.

If the page says the problem persists, find out what keeps changing. The usual cause is that someone started a container by hand from another checkout. Run the stack from the deploy clone:

```bash
bash ~/.poindexter/deploy/glad-labs-stack/scripts/start-stack.sh up -d
```

`compose_drift_auto_recover_enabled` is a second way, where the brain runs compose from inside its own container. Set it to `false` when you have the Recovery Agent, and always on Windows, where it breaks the mounted paths.

### A container that is running but unhealthy

Docker restarts a container that exits. It does nothing about one that runs but fails its health check. After 10 minutes of that (`container_health_alert_after_minutes`) the brain raises `container_unhealthy`, and keeps raising it until the container is healthy.

The check itself restarts nothing, since some containers are doing work that looks like hanging. Give each one that is safe to restart its own rule:

```bash
poindexter firefighter rule add \
  --action restart_container \
  --match '^container_health_watch:poindexter-speaches\|' \
  --param container=poindexter-speaches \
  --verify-after 900 \
  --description "Restart speaches after 10 minutes unhealthy."
```

Keep the `^` and the `\|`: they stop the rule from matching a container with a longer name. The 900 seconds give the container time to start and fail again. Speaches, chatterbox, rife and stable-audio have such a rule on the operator's machine.

A container that hangs while its health check still passes is not caught.

### A content run that blocks the queue

Content runs one at a time. A run that is stuck keeps the slot, and nothing else starts even though everything looks healthy. The brain ends a run that is:

| State        | Ended when                                                                                      |
| ------------ | ----------------------------------------------------------------------------------------------- |
| `RUNNING`    | No pipeline step has started for 20 minutes (`prefect_stuck_flow_progress_stall_minutes`)       |
| `PENDING`    | It hasn't started after 5 minutes (`prefect_stuck_flow_pending_threshold_minutes`)              |
| `CANCELLING` | The cancel hasn't finished after 10 minutes (`prefect_stuck_flow_cancelling_threshold_minutes`) |

Its task goes back in the queue after 30 minutes without a sign of life (`content_flow_stale_inprogress_minutes`). Set `prefect_stuck_flow_auto_crash` to `false` to be paged instead.

A run that is waiting for a game to release the graphics card is not stuck, and is left alone. It does hold the slot while it waits. After 2 hours you get a `gpu_external_pause_long` notice. If you plan to play, use [game mode](game-mode.md) instead.

### A data feed has gone quiet

`data_freshness_feeds` lists the tables that should keep getting new rows, and how old the newest may be. When one is too old you get `data_feed_stale`. Leave it empty for the built-in list, or set it to `[]` to turn it off.

A list with a mistake in it pages with the entry and the reason, and the rest is still checked. Setting it replaces the whole list, so start from the current value:

```bash
poindexter settings get data_freshness_feeds
```

### Ports that stop answering (Windows)

Docker Desktop on Windows sometimes stops forwarding a port while the container is fine. The brain restarts the container once. If that doesn't help, the problem is in Docker Desktop itself: it stops trying for an hour and tells you. It never restarts the database for this, because that cuts every connection and fixes nothing.

What does help: restart Docker Desktop, or run `wsl --shutdown` and start it again.

One form of this looks like a wrong database password: programs on the host fail to log in although the password hasn't changed. The brain tests for that separately and names it in the alert. Don't change the password.

On Linux this check isn't needed: set `docker_port_forward_probe_enabled` to `false`.

## When the brain itself is stuck

| Protection                                                   | What it does                                                                                      |
| ------------------------------------------------------------ | ------------------------------------------------------------------------------------------------- |
| Every database query is cut off after 60 seconds             | A dead connection can't hang the brain                                                            |
| A cycle is stopped after `brain_cycle_timeout_seconds` (240) | The next cycle starts fresh. Three failed cycles in a row page you directly, without the database |
| A separate heartbeat every 60 seconds                        | Shows the brain is alive even when a cycle isn't finishing                                        |
| `BrainDeliveryDeadMansSwitch`, an Alertmanager rule          | Fires when that heartbeat stops. It doesn't depend on the brain                                   |

If the brain is running but frozen, this shows where, without stopping it:

```bash
docker exec poindexter-brain-daemon py-spy dump --pid 1
```

After 5 minutes frozen it also writes that to its own log. Then restart it:

```bash
docker restart poindexter-brain-daemon
```

## Changing the code

The brain's code is baked into its image, so a restart alone doesn't pick up a change. A deploy rebuilds it whenever something under `poindexter/brain/` changed. Don't build it with plain `docker compose`: the compose file needs values that `start-stack.sh` provides.

- **A new action for the firefighter:** add it to `ACTION_REGISTRY` in `brain/remediation/registry.py` and to `_KNOWN_ACTIONS` in `services/remediation_rules_service.py`. It must be safe to run twice and must never raise. Deploy before you add a rule that uses it.
- **A new check:** it gets the notice channel, not the page, until you list it in `brain/probe_severity.py`.
- **A new restart anywhere in the brain:** use `docker_utils.restart_container` and handle `RESTART_RECENTLY_STARTED`. A test fails otherwise.
- **You removed or renamed a container:** also change the settings that hold its address, or `operator_url_probe` keeps reporting it.

All settings and their defaults are in the [settings reference](../reference/app-settings.md). The ones for this page start with `brain_`, `ops_firefighter_`, `compose_drift_`, `container_`, `prefect_stuck_flow_` and `mcp_http_probe_`.
