# Brain Daemon

**Last Updated:** 2026-09-28

The brain daemon is the always-on supervisor for a Poindexter install.
It runs alongside the worker (`poindexter-brain-daemon` container)
and is responsible for monitoring services, detecting drift in
operator-facing surfaces, and firing Telegram/Discord alerts when
something needs attention.

## Startup and logging

The container runs `python -m poindexter.brain.brain_daemon`, which calls
`run()`. That entry point does the two process-wide things, in this order:

1. `configure_logging()` sends root logging at INFO to stdout (what
   `docker logs` and Loki read) and to `~/.content-pipeline/brain.log`
   (`/root/.content-pipeline/brain.log` in the container, which runs as root).
   `APP_LOG_DIR` renames the directory. The file lives in the container's
   writable layer, so it survives a restart but starts fresh when the container
   is recreated.
2. `require_database_url()` resolves the DSN from `~/.poindexter/bootstrap.toml`,
   then `DATABASE_URL` / `LOCAL_DATABASE_URL` / `POINDEXTER_MEMORY_DSN`. If none
   resolves it pages the operator and exits 2. Logging is already up by then,
   so the page also lands in both log sinks.

Importing `brain_daemon` does neither. Until 2026-09-28 both ran at import, so
a test process created `~/.content-pipeline` in the developer's home and leaked
an open `brain.log` handle, and the CI image smoke needed a dummy DSN just to
import the module. `tests/unit/brain/test_brain_daemon_import_side_effects.py`
checks the import in a fresh interpreter: no root handler, no file opened for
writing, no directory created, no DSN needed.

## What the daemon checks

Each cycle (default: every 5 minutes) the daemon runs a set of
probes against the local stack:

| Probe                  | Module                  | What it watches                                                                 |
| ---------------------- | ----------------------- | ------------------------------------------------------------------------------- |
| Service health         | `health_probes.py`      | FastAPI worker, Ollama, Postgres, Grafana, Prometheus, Loki, Tempo containers   |
| Business probes        | `business_probes.py`    | Pipeline throughput, queue depth, recent quality scores                         |
| Alert sync             | `alert_sync.py`         | Reconciles Grafana alert rules with the canonical definitions in `app_settings` |
| **Operator URL probe** | `operator_url_probe.py` | Operator-facing URLs and Tailscale IPs that have drifted or gone dark           |

Failures are routed through `operator_notifier.notify_operator()`
(Telegram by default, Discord webhook optional) and persisted to
`brain_decisions` so you can grep them after the fact.

## Hang resilience — the watchdog watching itself

A supervisor that can silently stop supervising is the worst thing it can do. On
**2026-06-29** the daemon issued a DB query against a wedged Docker host-port
proxy; the `await` never returned and the single asyncio thread parked in
`epoll_wait` for ~37 min. A hang raises nothing, so the cycle's `try/except`
never tripped, the `brain.cycle_heartbeat` row went stale, and only the
out-of-band `BrainDeliveryDeadMansSwitch` noticed. Four layered guards now keep
the daemon honest (full write-up in
[`docs/operations/self-healing.md`](../../../../docs/operations/self-healing.md)):

| Guard                          | Where (knob, default)                                            | Covers                                                                                                                                   |
| ------------------------------ | ---------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------- |
| Client `command_timeout`       | `_create_brain_pool` (`BRAIN_DB_COMMAND_TIMEOUT_SECONDS`, 60s)   | A query whose socket wedges so Postgres never sees it — the literal 2026-06-29 mechanism.                                                |
| Server `statement_timeout`     | `_create_brain_pool` (`BRAIN_DB_STATEMENT_TIMEOUT_MS`, 60000)    | The orthogonal case — a query that reaches Postgres but runs long (lock / seq-scan).                                                     |
| Whole-cycle ceiling            | `_run_cycle_with_watchdog` (`brain_cycle_timeout_seconds`, 240s) | Any non-DB stuck `await`; cancels the cycle and retries next loop.                                                                       |
| Independent liveness heartbeat | `heartbeat_loop` (`brain_heartbeat_interval_seconds`, 60s)       | Keeps the heartbeat fresh while a cycle is hung, so the dead-man's switch measures "is the loop alive?" not "did the last cycle finish?" |

The first three convert a hang into a fast, accounted failure (cancel + retry,
escalating to a stdlib failsafe page after 3 in a row); the heartbeat decouples
the freshness signal from cycle completion so a recoverable hang no longer looks
like a dead brain.

### When even the loop is frozen

A sync C-level hang can freeze the single thread so completely that none of the
asyncio guards fire (their cancellation is delivered _through_ the loop). Two
out-of-loop diagnostics cover that:

- **`faulthandler`** — `heartbeat_loop` re-arms `dump_traceback_later` each tick
  from a separate C thread; a tick that stalls past `brain_hang_dump_seconds`
  (300s, above the cycle ceiling so recoverable hangs never trip it) dumps every
  thread's stack to stderr → Loki.
- **`py-spy`** — baked into the image; the service has `CAP_SYS_PTRACE`, so you
  can sample a frozen-but-alive daemon live:
  ```bash
  docker exec poindexter-brain-daemon py-spy dump --pid 1
  ```

### Never block the loop — offload sync work (the async-safety rule)

The guards above catch a hang _after_ it happens. The cheaper win is not
freezing the loop in the first place. The daemon awaits **every probe
sequentially on one event loop** (`run_cycle` → `await run_*_probe(pool)`), so a
_synchronous_ blocking call executed directly inside an `async def` freezes the
entire watchdog for its whole duration — a `docker restart` (up to 90 s) or a
`time.sleep(120)` retry wait is enough to stall the heartbeat and trip the
brain's own stale detector.

The rule: **inside an `async def`, never call a blocking primitive directly.**

| Blocking work                        | Do this instead                                         |
| ------------------------------------ | ------------------------------------------------------- |
| `docker restart <container>`         | `await docker_utils.restart_container(name, pool=pool)` |
| `subprocess.run(...)` (docker/git/…) | `await asyncio.to_thread(subprocess.run, ...)`          |
| a sync helper that shells out        | `await asyncio.to_thread(helper, ...)`                  |
| a `urllib` / `requests` call         | `await asyncio.to_thread(fetch, ...)`                   |
| a retry / recovery wait              | `await asyncio.sleep(seconds)`                          |

`docker_utils.restart_container` is the brain's shared `docker restart`: it runs
`docker inspect` first (a container missing mid-recreate comes back
`RESTART_MISSING`, not restarted; one that started less than
`app_settings.brain_docker_restart_min_uptime_seconds` ago, by docker's own
`State.StartedAt`, comes back `RESTART_RECENTLY_STARTED`, because a second
restart lands mid-startup), waits
`app_settings.brain_docker_restart_timeout_seconds` (the worker's stop grace
alone is 75 s), and returns a `ContainerRestart` instead of raising. What an
outcome means (a notice, a page, silence) stays with the caller, and every
caller names `RESTART_RECENTLY_STARTED`, so it never lands in a catch-all
failure branch. A probe that restarts what it watches takes it as a `restart_fn`
seam typed `docker_utils.RestartFn` and awaits `restart_fn(container, pool=pool)`:
the pool is how the timeout and the window are read. There is no `force` on the
seam: only an operator's console restart passes `force=True` to skip the guard.
Its tests stub the seam with `tests/unit/brain/_restart_fakes.restart_stub`,
which is awaitable; a sync `lambda c: (True, "")` from the old `(ok, msg)` seam
fails when awaited. Ratchets in `tests/unit/brain/test_docker_utils_restart.py`
fail if any module other than `docker_utils` shells out `docker restart`
itself, or calls the helper without naming `RESTART_RECENTLY_STARTED`.

For an injectable wait seam (`sleep_fn`), default it to `asyncio.sleep` and
`await` it — mirror `alert_dispatcher.py`, not the pre-2026-07 watch probes that
defaulted `sleep_fn` to `time.sleep`. `subprocess.Popen` (fire-and-forget, no
`.wait()` / `.communicate()`) returns immediately and does **not** block, so it
stays as-is.

Enforced by [`scripts/ci/brain_async_safety_lint.py`](../../../../scripts/ci/brain_async_safety_lint.py)
— a fail-on-any AST scan (`Popen`, sync helpers, and lambdas are exempt; escape
hatch `# async-safety-ok: <reason>`).

Exempt means trusted, not checked. The lint cannot tell that an injected sync
seam such as `container_exists_fn(container)` is called straight from an
`async def`, so that passes. Wrap every blocking seam call in
`await asyncio.to_thread(...)` yourself. `docker_port_forward_probe` ran its
inspect, HTTP and socket checks on the loop until 2026-09-28.

## Operator URL probe

`operator_url_probe.py` (added in [#256](https://github.com/Glad-Labs/poindexter/pull/256), closes [#214](https://github.com/Glad-Labs/poindexter/issues/214))
is a periodic probe that flags operator-facing surfaces — the
URLs you actually click on — when they've drifted or stopped
responding. It exists because service-health probing alone misses
a real failure mode: a Grafana dashboard link points at a stale
Tailscale IP, the underlying service is fine, but every operator
who clicks the link hits a dead end.

### What it probes

Each cycle the probe walks four sources of operator-facing URLs:

1. **Grafana dashboard links** — every `*.json` in `infrastructure/grafana/dashboards/`, including dashboard-level `links`, panel-level `links`, and `fieldConfig.defaults.links` (data-link drill-downs). Templated URLs containing `${var}` or `$__time` are skipped. The boards come from the checkout, or in the container from the deploy clone at `/host-deploy`; the `dashboard_links` count on each `probe_completed` audit row says how many were checked. Links within Grafana (`/d/<uid>`) are checked by a unit test instead, because Grafana answers them with its sign-in page whether or not the board exists.
2. **`system_devices.tailscale_ip`** — DB rows are compared against the live `tailscale status --json` output. Drift is reported with the exact `UPDATE` statement to fix it. If the `tailscale` CLI isn't installed, this step is skipped silently.
3. **`app_settings` keys ending in `_url`** — `site_url`, `storefront_url`, `oauth_issuer_url`, etc.
4. **Internal compose URL keys** — a curated list including `prefect_api_url`, `grafana_url`, `loki_url`, `tempo_url`, `prometheus_url`, `ollama_base_url`, `internal_api_base_url`, `openclaw_gateway_url`, `image_gen_server_url`.

Each URL is hit with `HEAD` (falling back to a ranged `GET` on 405/501).
Probes run in parallel via `httpx.AsyncClient` with a `Semaphore(10)` cap
and short connect/read timeouts (3s connect, 5s read), so one slow URL
can't stall the cycle.

### Notifications

Failures call `notify_operator()` once per surface per cycle. A
stack-wide outage (every observability service down at once) will
not blast Telegram — each unique surface produces at most one
notification per 15-minute window.

Notification content includes:

- The surface name (e.g. `Mission Control :: Prefect UI`, `app_settings.grafana_url`, `system_devices.brain-pc`)
- The URL that failed and the HTTP status / exception
- A recommended fix — for Tailscale drift, the exact `UPDATE` statement to run

### Schedule

The probe runs on a 15-minute cadence, gated inside
`maybe_run_operator_url_probe()`. The brain daemon's main loop
calls it on every 5-minute cycle but the gate lets only every
third call through, so you don't need a separate scheduler.

### Configuration

The probe is enabled by default and has no `app_settings` toggle —
it costs almost nothing to run and the failure mode it catches
(stale dashboard links) is a real production issue. If you want
to disable it temporarily, comment out the call in
`brain_daemon.py::run_cycle`.

Tunables are module-level constants in `operator_url_probe.py`:

| Constant                    | Default | Purpose                                                                 |
| --------------------------- | ------- | ----------------------------------------------------------------------- |
| `HTTP_CONNECT_TIMEOUT_S`    | `3.0`   | Per-request connect timeout                                             |
| `HTTP_READ_TIMEOUT_S`       | `5.0`   | Per-request read timeout                                                |
| `DEFAULT_CONCURRENCY`       | `10`    | Max in-flight HTTP probes                                               |
| `PROBE_INTERVAL_SECONDS`    | `900`   | Minimum gap between probe runs (15 minutes)                             |
| `INTERNAL_COMPOSE_URL_KEYS` | (list)  | `app_settings` keys that don't end in `_url` but should still be probed |

### Running the probe directly

The probe is normally invoked by the brain daemon, but you can
run it once on demand for debugging:

```python
import asyncio
import asyncpg

from poindexter.brain.operator_url_probe import run_operator_url_probe

async def main():
    pool = await asyncpg.create_pool(dsn="postgresql://poindexter:...@localhost/poindexter_brain")
    summary = await run_operator_url_probe(pool)
    print(summary)
    await pool.close()

asyncio.run(main())
```

The returned summary looks like:

```python
{
    "total_urls_probed": 23,
    "url_failures": 1,
    "tailscale_drift_count": 0,
    "notifications_sent": 1,
    "failing_surfaces": [
        {
            "surface": "Pipeline Operations :: Prefect UI",
            "url": "http://100.64.1.5:4200/dashboard",
            "detail": "ConnectError: All connection attempts failed",
        }
    ],
    "drifted_devices": [],
}
```

### When to use it

- **You changed a Tailscale device's IP** — the probe will detect the drift on the next cycle and tell you exactly which `system_devices` row to update.
- **You renamed a service or changed a port** — every dashboard link still pointing at the old URL gets flagged.
- **You retired a service** — links left behind in old dashboards surface as failing probes; remove them or update them.
- **You added a new internal service** — add its `app_settings` URL key to `INTERNAL_COMPOSE_URL_KEYS` if it doesn't end in `_url`, and the probe picks it up automatically.

## Per-probe tracing in Tempo

Each probe inside `run_health_probes` runs in its own OpenTelemetry
child span (added in
[#291](https://github.com/Glad-Labs/poindexter/pull/291), closes
[#176](https://github.com/Glad-Labs/poindexter/issues/176)). Without
this, every probe ran under the parent `run_health_probes` span and a
single slow or crashing probe was invisible against the aggregate —
you'd see a 30-second cycle in Tempo with no way to tell which check
caused it.

### What gets emitted

For every probe in `PROBES` that's due on a given cycle, the daemon
opens a span named `brain.probe.<name>` (for example,
`brain.probe.db_ping`, `brain.probe.ollama_models`,
`brain.probe.embeddings_freshness`). Each span carries three
attributes:

| Attribute          | Type   | Meaning                                       |
| ------------------ | ------ | --------------------------------------------- |
| `probe.name`       | string | The probe key (matches the `PROBES` registry) |
| `probe.ok`         | bool   | Final pass/fail result returned by the probe  |
| `probe.duration_s` | float  | Wall-clock seconds the probe took to run      |

Probes that raise call `span.record_exception(e)` so the stack trace
shows up on the span in Tempo.

### When to use it

- **A probe cycle is slow but you don't know which probe.** Open Tempo,
  filter on service `poindexter.brain.probes`, and the
  `brain.probe.*` flame graph shows per-probe duration directly.
- **A probe is intermittently failing.** Filter spans on
  `probe.ok = false` to see only failed runs and their attached
  exceptions.
- **You're tuning probe timeouts.** `probe.duration_s` over time is
  the data point — long tails indicate the probe needs a tighter
  timeout or a faster implementation.

### Configuration

No configuration is required. Tracing is automatic when the
`opentelemetry` SDK is installed (it's part of the worker image). On
minimal dev environments without the SDK, the daemon falls back to a
no-op tracer and probes still run normally — there's just no Tempo
output.

If you've wired up your own OpenTelemetry exporter, the tracer is
named `poindexter.brain.probes`.

## Files in this directory

| File                     | Purpose                                                            |
| ------------------------ | ------------------------------------------------------------------ |
| `brain_daemon.py`        | Main daemon entry point and cycle scheduler                        |
| `health_probes.py`       | Service-level health checks                                        |
| `business_probes.py`     | Pipeline throughput / quality probes                               |
| `alert_sync.py`          | Reconciles Grafana alert rules                                     |
| `operator_url_probe.py`  | Operator-facing URL/IP drift probe                                 |
| `operator_notifier.py`   | Telegram/Discord notification dispatcher                           |
| `probe_interface.py`     | Probe Protocol + base classes                                      |
| `bootstrap.py`           | Brain bootstrap / first-boot setup                                 |
| `seed_loader.py`         | Loads `seed_app_settings.json` defaults on first boot              |
| `seed_app_settings.json` | Default `app_settings` rows shipped with the brain daemon          |
| `docker_utils.py`        | URL localizing + `restart_container`, the shared docker restart    |
| `sentry_scrub.py`        | Credential scrubber that every `sentry_sdk.init` wires in          |
| `Dockerfile`             | Container image for `poindexter-brain-daemon`                      |
| `hallucination-check/`   | Reference data (PyPI top-500, stdlib modules, Ollama models, etc.) |
