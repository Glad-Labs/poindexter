"""
Glad Labs Big Brain — standalone daemon.

Independent of FastAPI, OpenClaw, Ollama, and the worker.
Only dependency: Python + asyncpg + PostgreSQL.

Runs as its own process. If everything else dies, the brain survives.

Functions:
  1. Monitors all other services (FastAPI, worker, OpenClaw, Vercel)
  2. Self-maintains knowledge graph (expire stale, resolve contradictions)
  3. Generates proactive insights
  4. Sends alerts when services are down
  5. Can trigger restarts of other services

Usage:
    python -m poindexter.brain.brain_daemon          # Run forever (the container's CMD)
    python -m poindexter.brain.brain_daemon --once   # Run one cycle and exit

Importing this module has no side effects. ``run()``, the process entry point,
configures logging (``~/.content-pipeline/brain.log`` + stdout) and resolves the
database URL, exiting 2 when none resolves; see ``configure_logging``.
"""

import asyncio
import faulthandler
import json
import logging
import os
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from typing import Literal

# Standalone — no imports from the FastAPI codebase
import asyncpg

from poindexter.brain import cycle_stage, docker_utils, sentry_scrub
from poindexter.brain.alert_sync import sync_alert_rules

# #198: the database URL resolves through the bootstrap helper, so
# ~/.poindexter/bootstrap.toml or any of DATABASE_URL / LOCAL_DATABASE_URL /
# POINDEXTER_MEMORY_DSN works. Called from ``run()``, never at import.
from poindexter.brain.bootstrap import require_database_url
from poindexter.brain.health_probes import run_health_probes

# Brain-local secret reader — single source of truth for app_settings
# decryption (closes Glad-Labs/poindexter#342). Siblings are imported by their
# canonical `poindexter.brain.` spelling (poindexter#1046 step 3); the container
# runs this module as `python -m poindexter.brain.brain_daemon`.
#
# The module is named secret_reader (not secrets) to avoid shadowing
# Python's stdlib ``secrets`` module.
from poindexter.brain.secret_reader import read_app_setting as _read_app_setting
from poindexter.brain.seed_loader import seed_app_settings

try:
    from poindexter.brain.business_probes import run_business_probes
    _HAS_BUSINESS_PROBES = True
except ImportError:
    _HAS_BUSINESS_PROBES = False

# OAuth client for authenticated worker-API calls (#245). Pulled in
# lazily inside main() so the import is independent of the probe
# imports above (and the brain still boots if httpx is somehow
# unavailable — every other call path here uses urllib).
try:
    from poindexter.brain.oauth_client import BRAIN_DEFAULT_SCOPES, oauth_client_from_pool
    _HAS_OAUTH_CLIENT = True
except ImportError:  # pragma: no cover — package-qualified path for tests
    _HAS_OAUTH_CLIENT = False

try:
    from poindexter.brain.operator_url_probe import maybe_run_operator_url_probe
    _HAS_OPERATOR_URL_PROBE = True
except ImportError:  # pragma: no cover — package-qualified for tests
    _HAS_OPERATOR_URL_PROBE = False

try:
    from poindexter.brain.migration_drift_probe import run_migration_drift_probe
    _HAS_MIGRATION_DRIFT_PROBE = True
except ImportError:  # pragma: no cover — package-qualified for tests
    _HAS_MIGRATION_DRIFT_PROBE = False

try:
    from poindexter.brain.compose_drift_probe import run_compose_drift_probe
    _HAS_COMPOSE_DRIFT_PROBE = True
except ImportError:  # pragma: no cover — package-qualified for tests
    _HAS_COMPOSE_DRIFT_PROBE = False

try:
    from poindexter.brain.prometheus_secret_writer import write_prometheus_secrets
    _HAS_PROMETHEUS_SECRET_WRITER = True
except ImportError:  # pragma: no cover — package-qualified path
    _HAS_PROMETHEUS_SECRET_WRITER = False

try:
    from poindexter.brain.glitchtip_triage_probe import run_glitchtip_triage_probe
    _HAS_GLITCHTIP_TRIAGE_PROBE = True
except ImportError:  # pragma: no cover — package-qualified path
    _HAS_GLITCHTIP_TRIAGE_PROBE = False

try:
    from poindexter.brain.prefect_stuck_flow_probe import run_prefect_stuck_flow_probe
    _HAS_PREFECT_STUCK_FLOW_PROBE = True
except ImportError:  # pragma: no cover — package-qualified path
    _HAS_PREFECT_STUCK_FLOW_PROBE = False

try:
    from poindexter.brain.alert_dispatcher import poll_and_dispatch as _poll_alert_events
    _HAS_ALERT_DISPATCHER = True
except ImportError:  # pragma: no cover — package-qualified path
    _HAS_ALERT_DISPATCHER = False

try:
    from poindexter.brain.service_restart import (
        poll_and_execute_restart_requests as _poll_service_restarts,
    )
    _HAS_SERVICE_RESTART = True
except ImportError:  # pragma: no cover — package-qualified path
    _HAS_SERVICE_RESTART = False

from poindexter.brain.psu_power import (
    fetch_icue_psu_watts,
    psu_watchdog_transition,
    select_power_source,
)

try:
    from poindexter.brain.backup_watcher import run_backup_watcher_probe
    _HAS_BACKUP_WATCHER = True
except ImportError:  # pragma: no cover — package-qualified path
    _HAS_BACKUP_WATCHER = False

try:
    from poindexter.brain.smart_monitor import run_smart_monitor_probe
    _HAS_SMART_MONITOR = True
except ImportError:  # pragma: no cover — package-qualified path
    _HAS_SMART_MONITOR = False

try:
    from poindexter.brain.restore_test_probe import run_restore_test_probe
    _HAS_RESTORE_TEST_PROBE = True
except ImportError:  # pragma: no cover — package-qualified path
    _HAS_RESTORE_TEST_PROBE = False

try:
    from poindexter.brain.offsite_backup_watch import run_offsite_backup_watch_probe
    _HAS_OFFSITE_BACKUP_WATCH = True
except ImportError:  # pragma: no cover — package-qualified path
    _HAS_OFFSITE_BACKUP_WATCH = False

try:
    from poindexter.brain.auto_embed_watch import run_auto_embed_watch_probe
    _HAS_AUTO_EMBED_WATCH = True
except ImportError:  # pragma: no cover — package-qualified path
    _HAS_AUTO_EMBED_WATCH = False

try:
    from poindexter.brain.postiz_queue_watch import run_postiz_queue_watch_probe
    _HAS_POSTIZ_QUEUE_WATCH = True
except ImportError:  # pragma: no cover — package-qualified path
    _HAS_POSTIZ_QUEUE_WATCH = False

try:
    from poindexter.brain.comfyui_ram_watch import run_comfyui_ram_watch_probe
    _HAS_COMFYUI_RAM_WATCH = True
except ImportError:  # pragma: no cover — package-qualified path
    _HAS_COMFYUI_RAM_WATCH = False

try:
    from poindexter.brain.sidecar_ram_watch import run_sidecar_ram_watch_probe
    _HAS_SIDECAR_RAM_WATCH = True
except ImportError:  # pragma: no cover — package-qualified path
    _HAS_SIDECAR_RAM_WATCH = False

try:
    from poindexter.brain.ollama_runner_ram_watch import run_ollama_runner_ram_watch_probe
    _HAS_OLLAMA_RUNNER_RAM_WATCH = True
except ImportError:  # pragma: no cover — package-qualified path
    _HAS_OLLAMA_RUNNER_RAM_WATCH = False

try:
    from poindexter.brain.docker_port_forward_probe import run_docker_port_forward_probe
    _HAS_DOCKER_PORT_FORWARD_PROBE = True
except ImportError:  # pragma: no cover — package-qualified path
    _HAS_DOCKER_PORT_FORWARD_PROBE = False

try:
    from poindexter.brain.data_freshness_probe import run_data_freshness_probe
    _HAS_DATA_FRESHNESS_PROBE = True
except ImportError:  # pragma: no cover — package-qualified path
    _HAS_DATA_FRESHNESS_PROBE = False

try:
    from poindexter.brain.scheduled_workflow_watch import run_scheduled_workflow_watch
    _HAS_SCHEDULED_WORKFLOW_WATCH = True
except ImportError:  # pragma: no cover — package-qualified path
    _HAS_SCHEDULED_WORKFLOW_WATCH = False

try:
    from poindexter.brain.clock_skew_probe import run_clock_skew_probe
    _HAS_CLOCK_SKEW_PROBE = True
except ImportError:  # pragma: no cover — package-qualified path
    _HAS_CLOCK_SKEW_PROBE = False

try:
    from poindexter.brain.deploy_sync_probe import run_deploy_sync_probe
    _HAS_DEPLOY_SYNC_PROBE = True
except ImportError:  # pragma: no cover — package-qualified path
    _HAS_DEPLOY_SYNC_PROBE = False

try:
    from poindexter.brain.pr_staleness_probe import run_pr_staleness_probe
    _HAS_PR_STALENESS_PROBE = True
except ImportError:  # pragma: no cover — package-qualified path
    _HAS_PR_STALENESS_PROBE = False

try:
    from poindexter.brain.branch_drift_probe import run_branch_drift_probe
    _HAS_BRANCH_DRIFT_PROBE = True
except ImportError:  # pragma: no cover — package-qualified for tests
    _HAS_BRANCH_DRIFT_PROBE = False

try:
    from poindexter.brain.discord_bot_probe import run_discord_bot_probe
    _HAS_DISCORD_BOT_PROBE = True
except ImportError:  # pragma: no cover — package-qualified path
    _HAS_DISCORD_BOT_PROBE = False

try:
    from poindexter.brain.mcp_http_probe import run_mcp_http_probe
    _HAS_MCP_HTTP_PROBE = True
except ImportError:  # pragma: no cover — package-qualified path
    _HAS_MCP_HTTP_PROBE = False

try:
    from poindexter.brain.container_restart_loop_probe import run_container_restart_loop_probe
    _HAS_CONTAINER_RESTART_LOOP_PROBE = True
except ImportError:  # pragma: no cover — package-qualified path
    _HAS_CONTAINER_RESTART_LOOP_PROBE = False
try:
    from poindexter.brain.container_health_watch import run_container_health_watch_probe
    _HAS_CONTAINER_HEALTH_WATCH = True
except ImportError:  # pragma: no cover — package-qualified path
    _HAS_CONTAINER_HEALTH_WATCH = False
try:
    from poindexter.brain.outlet_guard_probe import run_outlet_guard_probe
    _HAS_OUTLET_GUARD_PROBE = True
except ImportError:  # pragma: no cover — package-qualified path
    _HAS_OUTLET_GUARD_PROBE = False

try:
    from poindexter.brain.post_performance_probe import probe_post_performance
    _HAS_POST_PERFORMANCE_PROBE = True
except ImportError:  # pragma: no cover — package-qualified path
    _HAS_POST_PERFORMANCE_PROBE = False


# --- Boot-time import audit (poindexter#504) ---------------------------------
#
# Each _HAS_* flag above is set by a try/except ImportError block. Every
# one of those modules SHIPS with the brain container (see
# brain/pyproject.toml + brain/Dockerfile COPY). If any flag is False at
# boot, that's a packaging regression — the brain image was built
# against a broken file copy or someone deleted a module without
# updating the import list. Loud-fail per feedback_no_silent_defaults
# so the operator notices instead of running with degraded probe
# coverage indefinitely.
#
# Called from main() AFTER config load so notify_operator's Telegram +
# Discord paths can read their credentials.

# Tuple shape: (flag_name, module_filename, what_breaks_when_missing).
# The module_filename is informational — used in the notify body so the
# operator knows which file to chase. Keep this list in sync with the
# _HAS_* try/except blocks above; the boot audit is only useful if it
# reflects current expectations.
_BRAIN_REQUIRED_MODULES: tuple[tuple[str, str, str], ...] = (
    ("_HAS_BUSINESS_PROBES", "poindexter/brain/business_probes.py",
     "Mercury balance / GitHub PR / Discord webhook probes silently skip"),
    ("_HAS_OAUTH_CLIENT", "poindexter/brain/oauth_client.py",
     "Authenticated worker-API calls skip — every probe that hits a protected endpoint is dark"),
    ("_HAS_OPERATOR_URL_PROBE", "poindexter/brain/operator_url_probe.py",
     "Operator-facing URL/IP drift detection disabled"),
    ("_HAS_MIGRATION_DRIFT_PROBE", "poindexter/brain/migration_drift_probe.py",
     "Worker migration-state drift goes unmonitored — schema regressions stay invisible"),
    ("_HAS_COMPOSE_DRIFT_PROBE", "poindexter/brain/compose_drift_probe.py",
     "docker-compose vs running-container drift goes unmonitored"),
    ("_HAS_PROMETHEUS_SECRET_WRITER", "poindexter/brain/prometheus_secret_writer.py",
     "Prometheus scrape secrets stop refreshing — Uptime-Kuma / GitHub / etc. scrapes start 401-ing"),
    ("_HAS_GLITCHTIP_TRIAGE_PROBE", "poindexter/brain/glitchtip_triage_probe.py",
     "GlitchTip noise triage stops — known-issue auto-resolve dies, novel-issue paging dies"),
    ("_HAS_PREFECT_STUCK_FLOW_PROBE", "poindexter/brain/prefect_stuck_flow_probe.py",
     "Prefect stuck-flow detection offline — content_generation hangs go invisible (2026-05-26 redux)"),
    ("_HAS_ALERT_DISPATCHER", "poindexter/brain/alert_dispatcher.py",
     "alert_events rows pile up undispatched — Telegram/Discord stop receiving pages"),
    ("_HAS_BACKUP_WATCHER", "poindexter/brain/backup_watcher.py",
     "Backup-staleness alerts go dark — 33h stale dumps go unnoticed (#388 redux)"),
    ("_HAS_SMART_MONITOR", "poindexter/brain/smart_monitor.py",
     "SMART drive-health monitoring offline — failing drives detected only by total loss"),
    ("_HAS_RESTORE_TEST_PROBE", "poindexter/brain/restore_test_probe.py",
     "Backup RESTORE verification offline — a corrupt dump goes unnoticed (#441)"),
    ("_HAS_OFFSITE_BACKUP_WATCH", "poindexter/brain/offsite_backup_watch.py",
     "Off-machine backup auto-retry offline — a wedged offsite runner pages late, no self-heal (#386)"),
    ("_HAS_AUTO_EMBED_WATCH", "poindexter/brain/auto_embed_watch.py",
     "Auto-embed liveness offline — a wedged/dead embedder stops embedding silently, RAG + memory go stale"),
    ("_HAS_POSTIZ_QUEUE_WATCH", "poindexter/brain/postiz_queue_watch.py",
     "Postiz queue-wedge detection offline — Temporal wedge leaves 'posted' drafts unpublished silently"),
    ("_HAS_COMFYUI_RAM_WATCH", "poindexter/brain/comfyui_ram_watch.py",
     "ComfyUI host-RAM recycle offline — the render sidecar's RSS+swap creep "
     "goes unreclaimed until swap fills (2026-08-26 redux)"),
    ("_HAS_SIDECAR_RAM_WATCH", "poindexter/brain/sidecar_ram_watch.py",
     "Sidecar host-RAM recycle offline — the dormant TTS/audio/video model "
     "servers re-fill swap unreclaimed, which is what hard-froze the box on "
     "2026-08-27"),
    ("_HAS_OLLAMA_RUNNER_RAM_WATCH", "poindexter/brain/ollama_runner_ram_watch.py",
     "Ollama runner host-RAM recycle offline — the llama-server runner leaks "
     "~6.9 MiB/request and reaches ~9 GB in hours, and no container probe can "
     "see a host systemd unit (poindexter#3434)"),
    ("_HAS_DOCKER_PORT_FORWARD_PROBE", "poindexter/brain/docker_port_forward_probe.py",
     "Stuck Docker port-forward recovery offline (#222, a Windows Docker "
     "Desktop fault)"),
    ("_HAS_DATA_FRESHNESS_PROBE", "poindexter/brain/data_freshness_probe.py",
     "Data-feed dead-man's switch offline — dashboards can serve stale data "
     "silently (incl. the iCUE corsair_csv sensor feed, #868)"),
    ("_HAS_SCHEDULED_WORKFLOW_WATCH", "poindexter/brain/scheduled_workflow_watch.py",
     "Scheduled-CI dead-man's switch offline — a cron workflow that stops "
     "firing or never passes has no PR to block and turns nothing red"),
    ("_HAS_CLOCK_SKEW_PROBE", "poindexter/brain/clock_skew_probe.py",
     "DB wall-clock skew detection offline — a host sleep/resume clock "
     "excursion can silently poison every DB timestamp undetected (#2212)"),
    ("_HAS_DEPLOY_SYNC_PROBE", "poindexter/brain/deploy_sync_probe.py",
     "Deploy-path dead-man's switch offline — a frozen deploy-sync timer "
     "leaves merged main undeployed with no signal (#977)"),
    ("_HAS_PR_STALENESS_PROBE", "poindexter/brain/pr_staleness_probe.py",
     "Stale PR detection offline — agent PRs sit unmerged forever"),
    ("_HAS_DISCORD_BOT_PROBE", "poindexter/brain/discord_bot_probe.py",
     "Discord bot uptime monitor offline"),
    ("_HAS_MCP_HTTP_PROBE", "poindexter/brain/mcp_http_probe.py",
     "MCP HTTP server reachability monitor offline"),
    ("_HAS_CONTAINER_RESTART_LOOP_PROBE", "poindexter/brain/container_restart_loop_probe.py",
     "Container restart-loop watch offline — a crash-looping container pages nobody until a downstream probe notices (2026-09-13: chatterbox, 507 restarts, 8 h)"),
    ("_HAS_CONTAINER_HEALTH_WATCH", "poindexter/brain/container_health_watch.py",
     "Container health watch offline — a wedged sidecar stays unhealthy until someone notices (2026-09-24: speaches, 5.5 h, every render lost its captions)"),
    ("_HAS_OUTLET_GUARD_PROBE", "poindexter/brain/outlet_guard_probe.py",
     "Outlet guard offline — a metered wall plug that opens with mains present "
     "drains the UPS to a clean shutdown and stays dark until a human presses "
     "the button (2026-09-06: 12 hours)"),
    ("_HAS_BRANCH_DRIFT_PROBE", "poindexter/brain/branch_drift_probe.py",
     "Branch-drift deploy canary offline — prod checkout falling behind origin/main goes undetected (#942)"),
    ("_HAS_POST_PERFORMANCE_PROBE", "poindexter/brain/post_performance_probe.py",
     "Post-performance signal detection offline — broken/fading posts go undetected (#520/#672)"),
    ("_HAS_SERVICE_RESTART", "poindexter/brain/service_restart.py",
     "Operator-triggered container restart offline — console Restart clicks queue but never execute (#909)"),
)


def _audit_brain_module_imports() -> None:
    """Inspect every _HAS_* flag; notify_operator on any packaging
    regression. Called from main() after config + Pyroscope are up.

    Best-effort: never raises, never blocks boot. Per
    feedback_no_silent_defaults: WARN logs are silent in practice, so
    this routes through notify_operator (Telegram + Discord +
    alerts.log) when something IS broken.
    """
    missing: list[tuple[str, str, str]] = []
    for flag_name, module_file, breaks_when_missing in _BRAIN_REQUIRED_MODULES:
        # Read from this module's globals so we don't have to thread
        # every flag through the function signature.
        flag_value = globals().get(flag_name)
        if flag_value is False:
            missing.append((flag_name, module_file, breaks_when_missing))

    if not missing:
        logger.info(
            "[BRAIN] Boot import audit clean (%d expected-present modules importable)",
            len(_BRAIN_REQUIRED_MODULES),
        )
        return

    for flag_name, module_file, breaks in missing:
        logger.error(
            "[BRAIN] PACKAGING REGRESSION: %s is False (%s missing) — %s",
            flag_name, module_file, breaks,
        )
    detail_lines = [
        f"• {module_file}: {breaks} (flag {flag_name})"
        for flag_name, module_file, breaks in missing
    ]
    try:
        from poindexter.brain.operator_notifier import notify_operator
    except ImportError:
        logger.warning(
            "[BRAIN] operator_notifier unavailable — %d packaging "
            "regressions logged but NOT paged", len(missing),
        )
        return
    try:
        notify_operator(
            title=(
                f"Brain daemon boot audit failed — "
                f"{len(missing)} probe{'s' if len(missing) != 1 else ''} dark"
            ),
            detail=(
                "Brain daemon started but expected-present modules failed "
                "to import. These ship in the brain container and missing "
                "ones indicate a packaging regression.\n\n"
                + "\n".join(detail_lines)
                + "\n\nFix: pull latest, rebuild brain image: "
                "`docker compose build brain-daemon && docker compose "
                "up -d brain-daemon`."
            ),
            source="brain:boot-audit",
            severity="error",
        )
    except Exception as exc:  # noqa: BLE001 — notify is best-effort
        logger.warning("[BRAIN] notify_operator raised: %s", exc)


# ---------------------------------------------------------------------------
# Watchdog self-protection (audit C2 + H1)
# ---------------------------------------------------------------------------
# The brain is the thing that pages the operator when services break. These
# helpers protect the brain's OWN failure modes: a monitoring cycle that keeps
# throwing (C2) or the alert-dispatch loop dying while the daemon still looks
# healthy (H1). Both escalate through the stdlib operator_notifier failsafe,
# which reads tokens from os.getenv and so pages even when the DB pool — the
# resource the normal notify() path depends on — is itself dead.

# Page after this many back-to-back run_cycle() failures. run_cycle failing
# repeatedly means outage detection is DOWN; the operator must hear about it.
CYCLE_FAILURE_ALERT_THRESHOLD = 3


def _should_page_cycle_failure(
    consecutive_failures: int, threshold: int = CYCLE_FAILURE_ALERT_THRESHOLD
) -> bool:
    """Page when consecutive run_cycle failures first reach the threshold, then
    again every ``threshold`` cycles — so a persistent outage re-pings without
    spamming a page every single cycle."""
    return consecutive_failures >= threshold and consecutive_failures % threshold == 0


def _alert_dispatch_died(
    task, *, shutting_down: bool = False,
) -> tuple[bool, BaseException | None]:
    """Whether a background loop task has died unexpectedly.

    The loops (alert dispatch, liveness heartbeat, service restart) are
    supposed to run until shutdown. A task that is ``done`` while the daemon is
    still running has died — either by raising or by returning early — and its
    path is dark. Returns ``(died, exc)``; a task cancelled at shutdown is NOT
    a death.

    ``shutting_down`` is the shutdown event's state at the time of the check.
    Every loop returns as soon as that event is set, but the main loop may
    still be finishing the cycle the signal landed in, and it runs these checks
    at the end of that cycle. Without this flag a container stop (every deploy
    that rebuilds the brain image) paged "loop died ... Last error: None" for
    each loop and restarted loops that stopped again at once (2026-12-21: three
    pages, two critical, from one deploy recreate).
    """
    if shutting_down:
        return (False, None)  # the loop obeyed the shutdown signal
    if task is None or not task.done():
        return (False, None)
    try:
        exc = task.exception()
    except asyncio.CancelledError:
        return (False, None)  # cancelled cleanly — graceful shutdown
    return (True, exc)


def _page_operator_failsafe(
    title: str, detail: str, *, source: str,
    severity: Literal["info", "warning", "error", "critical"] = "critical",
) -> bool:
    """Page the operator through the DB-independent operator_notifier failsafe.

    operator_notifier reads its channel tokens from os.getenv (hydrated at
    startup), so it pages even when the asyncpg pool is dead — exactly the
    scenario where the normal DB-backed ``notify()`` path can reach no one.
    Returns True if the failsafe was invoked. Never raises.
    """
    try:
        from poindexter.brain.operator_notifier import notify_operator
    except ImportError:
        logger.error(
            "[BRAIN] operator_notifier failsafe unavailable — cannot page "
            "operator about: %s", title,
        )
        return False
    try:
        notify_operator(title=title, detail=detail, source=source, severity=severity)
        return True
    except Exception as exc:  # noqa: BLE001 — failsafe is best-effort
        logger.error("[BRAIN] failsafe page raised: %s", exc, exc_info=True)
        return False


async def _create_brain_pool(db_url: str):
    """Create the brain's asyncpg pool with a per-query ``command_timeout``.

    ``command_timeout`` bounds EVERY query client-side, so a wedged connection
    (a Docker host-port proxy that drops the socket mid-query — the 2026-06-29
    incident) raises ``asyncio.TimeoutError`` after
    ``BRAIN_DB_COMMAND_TIMEOUT_SECONDS`` instead of parking the daemon's only
    thread in ``epoll_wait`` forever. ``server_settings.statement_timeout`` adds
    the complementary SERVER-side bound: a query that *does* reach Postgres but
    runs long is cancelled by the server too, freeing the backend instead of
    just abandoning the client wait. Both are env/constants, not app_settings
    rows, because the pool must exist before settings can be read.
    """
    return await asyncpg.create_pool(
        db_url,
        min_size=1,
        max_size=3,
        command_timeout=BRAIN_DB_COMMAND_TIMEOUT_SECONDS,
        server_settings={"statement_timeout": str(BRAIN_DB_STATEMENT_TIMEOUT_MS)},
    )


async def _brain_activity_begin(pool) -> int | None:
    """Best-effort open a 'brain' live_activity row so the console pulse shows
    the brain cycle running. The brain cannot import ``services/`` (minimal
    container), so it writes the shared ledger table directly via asyncpg
    (spinal-cord pattern). Swallows everything — incl. table-missing on a fresh
    deploy before the worker has migrated — and returns None on any failure.
    """
    try:
        return await pool.fetchval(
            "INSERT INTO live_activity (kind, ref_id, title) "
            "VALUES ('brain', 'monitor_cycle', 'Brain monitor cycle') RETURNING id"
        )
    except Exception:  # noqa: BLE001  # observability must never break the daemon
        # silent-ok: cosmetic console-pulse row (live_activity); expected to
        # fail pre-migration on a fresh deploy and fires every 5-min cycle, so
        # a WARNING would be pure noise. The missing pulse is self-evident in
        # the console, and the brain can't emit_finding (no services import).
        logger.debug("[BRAIN] live_activity begin swallowed", exc_info=True)
        return None


async def _brain_activity_finish(pool, activity_id, status: str) -> None:
    """Best-effort close the brain's live_activity row. No-op on a None id (a
    begin that failed) — mirrors ``services.live_activity.finish``."""
    if activity_id is None:
        return
    try:
        await pool.execute(
            "UPDATE live_activity SET status = $2, updated_at = now(), "
            "finished_at = now() WHERE id = $1 AND finished_at IS NULL",
            activity_id,
            status,
        )
    except Exception:  # noqa: BLE001
        # silent-ok: best-effort pulse heartbeat; must never break the daemon.
        logger.debug("[BRAIN] live_activity finish swallowed", exc_info=True)


async def _run_cycle_with_watchdog(
    pool, *, cycle_timeout: float, run_cycle_fn=None,
) -> None:
    """Run one brain cycle bounded by a watchdog ``cycle_timeout``.

    The main loop's ``try/except`` only catches *exceptions*; a stuck ``await``
    inside ``run_cycle`` raises nothing and would park the daemon's single
    thread forever (2026-06-29). Wrapping the cycle in ``asyncio.wait_for``
    converts a hang into a ``TimeoutError`` — ``wait_for`` cancels the stuck
    cycle and the main loop accounts for it like any other cycle failure (retry
    next cycle, page if persistent). Real exceptions propagate unchanged; this
    only adds the timeout, it never swallows errors.
    """
    fn = run_cycle_fn or run_cycle
    # Bracket the cycle with a best-effort 'brain' live_activity row so the
    # console pulse shows brain liveness. begin/finish swallow their own errors
    # and finish(None) no-ops, so this never changes the watchdog's contract:
    # real exceptions (incl. the wait_for TimeoutError) still propagate.
    aid = await _brain_activity_begin(pool)
    try:
        await asyncio.wait_for(fn(pool), timeout=cycle_timeout)
    except Exception:
        await _brain_activity_finish(pool, aid, "fail")
        raise
    else:
        await _brain_activity_finish(pool, aid, "ok")


def _arm_hang_watchdog(seconds: float) -> None:
    """(Re)arm the faulthandler hang watchdog.

    ``dump_traceback_later`` schedules a one-shot all-thread traceback dump from
    a separate watchdog thread that fires EVEN WHEN the event loop is blocked —
    the one diagnostic that survives a sync C-level freeze where the asyncio
    cycle-watchdog's cancellation can never be delivered (the deepest 2026-06-29
    failure tier). Re-armed each liveness-heartbeat tick, so it only dumps if a
    tick stalls past ``seconds``; a normal recoverable hang keeps the heartbeat
    ticking and re-arms (resets) the timer before it fires. ``seconds <= 0``
    disables it. Best-effort — a faulthandler failure (e.g. no stderr fileno
    under captured output) must never break the daemon. Mirrors
    ``worker_service._arm_hang_watchdog``.
    """
    if seconds <= 0:
        return
    try:
        if not faulthandler.is_enabled():
            faulthandler.enable()
        faulthandler.dump_traceback_later(seconds, repeat=False)
    except Exception:  # noqa: BLE001  # silent-ok: diagnostics must never break the daemon
        logger.debug("[BRAIN] hang watchdog arm failed", exc_info=True)


def _disarm_hang_watchdog() -> None:
    """Cancel any pending hang-watchdog dump (loop exit / shutdown)."""
    try:
        faulthandler.cancel_dump_traceback_later()
    except Exception:  # noqa: BLE001  # silent-ok: best-effort teardown, never blocks shutdown
        pass


async def _init_sentry(pool) -> bool:
    """Initialise Sentry/GlitchTip error capture for the brain daemon (audit H5).

    The brain — the self-healing watchdog AND the alert dispatcher — previously
    had NO Sentry SDK wired at all, so an exception in it reached no error
    tracker (Loki only). A crash in the component whose job is to notice crashes
    is exactly what you most want captured. Reads ``sentry_dsn`` from
    app_settings via the brain's stdlib-only secret_reader. Best-effort: skips
    cleanly when the DSN is unset or the SDK isn't baked into the brain image.
    Returns True when Sentry was initialised.
    """
    dsn = await _read_app_setting(pool, "sentry_dsn", "")
    if not dsn:
        logger.info("[BRAIN] sentry_dsn not configured — Sentry init skipped")
        return False
    try:
        import sentry_sdk
        from sentry_sdk.integrations.asyncio import AsyncioIntegration
        from sentry_sdk.integrations.logging import LoggingIntegration
    except ImportError:
        logger.warning(
            "[BRAIN] sentry-sdk not installed in the brain image — brain "
            "exceptions will NOT reach GlitchTip. Rebuild the brain image "
            "(its Dockerfile pip-installs sentry-sdk)."
        )
        return False
    try:
        environment = await _read_app_setting(pool, "sentry_environment", "production")
        # Credentials stay out of GlitchTip (poindexter/brain/sentry_scrub.py).
        # The brain pages through urllib, and the SDK's stdlib integration kept
        # every Telegram and Discord URL, token included, as a breadcrumb;
        # send_discord's locals held the webhook URL as well.
        include_local_variables = sentry_scrub.setting_enabled(
            await _read_app_setting(pool, "sentry_include_local_variables", "false")
        )
        extra_patterns = await _read_app_setting(pool, "sentry_secret_scrub_patterns", "")
        from poindexter import package_version

        sentry_sdk.init(
            dsn=dsn,
            environment=environment,
            release=package_version(),
            server_name="poindexter-brain",
            # Errors-only: the brain has no web-request spans to trace. The
            # LoggingIntegration mirrors the worker — logger.error+ become
            # Sentry events (so the failsafe/cycle-watchdog errors land here).
            integrations=[
                LoggingIntegration(level=logging.INFO, event_level=logging.ERROR),
                AsyncioIntegration(),
            ],
            # The list above is the whole list, as in the worker
            # (services/sentry_integration.py). Left True, the SDK also enabled
            # asyncpg and httpx here, and their breadcrumbs crowded out the log
            # lines: 80% of the brain's GlitchTip breadcrumbs were SQL queries,
            # 8.5% were log lines (14 days to 2026-09-28).
            auto_enabling_integrations=False,
            traces_sample_rate=0.0,
            **sentry_scrub.init_options(
                extra_patterns=extra_patterns,
                include_local_variables=include_local_variables,
            ),
        )
        logger.info(
            "[BRAIN] Sentry initialised (errors → GlitchTip, env=%s, local variables %s)",
            environment,
            "on" if include_local_variables else "off",
        )
        return True
    except Exception as exc:  # noqa: BLE001 — never block boot on telemetry
        logger.warning("[BRAIN] Sentry init failed: %s", exc, exc_info=True)
        return False


logger = logging.getLogger("brain")

# Logging and the database URL are set up by run(), the process entry point,
# not at import. Until 2026-09-28 they ran here, so every importer paid for
# them: a test process got ~/.content-pipeline created in the developer's home
# and a leaked brain.log handle (basicConfig ignores the handlers it is given
# once pytest has put capture handlers on the root logger, so the FileHandler
# was opened and dropped unclosed); the CI image smoke needed a dummy DSN to
# import at all; and the second module instance that alert_dispatcher /
# alert_sync import lazily while the daemon runs as __main__ (#344) re-ran
# all of it.
BRAIN_LOG_FORMAT = "%(asctime)s [%(levelname)s] %(message)s"


def brain_log_file() -> str:
    """Path of the daemon's log file: ``~/<APP_LOG_DIR>/brain.log``.

    ``APP_LOG_DIR`` defaults to ``.content-pipeline``. In the container the
    daemon runs as root, so this is ``/root/.content-pipeline/brain.log``.
    """
    log_dir = os.path.join(
        os.path.expanduser("~"), os.getenv("APP_LOG_DIR", ".content-pipeline")
    )
    return os.path.join(log_dir, "brain.log")


def configure_logging() -> str:
    """Send root logging to ``brain.log`` and stdout at INFO. Returns the log path.

    Same format, file and stream the daemon has always used; ``docker logs``
    reads the stdout copy. Only ``run()`` calls this. A process that merely
    imports the module keeps its own logging configuration.
    """
    log_file = brain_log_file()
    os.makedirs(os.path.dirname(log_file), exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format=BRAIN_LOG_FORMAT,
        handlers=[
            logging.FileHandler(log_file),
            logging.StreamHandler(sys.stdout),
        ],
    )
    return log_file


# Telegram + Discord notification config — NOT cached at module level.
#
# Glad-Labs/poindexter#344: this module can be loaded twice in one
# process. The daemon runs it as ``__main__`` (``python -m
# poindexter.brain.brain_daemon``), and alert_dispatcher, alert_sync,
# service_restart and the remediation registry import it lazily by its
# package name, which loads a second module object. (At #344 the cause
# was the image copying brain/ into both ``/app`` and ``/app/brain/``;
# the image has had one package layout since poindexter#1046, and the
# duplication outlived it.) That is fine for stateless helpers, but
# module-level globals (``TELEGRAM_BOT_TOKEN = ""``) created TWO
# independent copies of the secret cache — one per module instance — and
# ``_load_config_from_db`` only updated the instance it was called from.
# Whichever path the alert_dispatcher used to reach ``send_telegram`` read
# the empty copy and silently dropped every page.
#
# Fix: ``send_telegram``/``send_discord`` re-fetch their secrets from
# app_settings on every call via ``read_app_setting`` (which decrypts
# the pgcrypto envelope, see #342). One DB roundtrip per alert is
# negligible — the dispatcher polls every 30s and notify is rare.
# The bootstrap-via-env path still works because ``read_app_setting``
# returns the supplied default when the row is missing, and we pass
# the env var as the default below.
#
# Detect Docker (set in docker-compose.local.yml)
IS_DOCKER = bool(os.getenv("IN_DOCKER"))

# Service URLs — loaded from DB at startup via _load_config_from_db().
# Initial values come from env only; no hardcoded localhost fallback (#198).
# The daemon's first monitoring cycle replaces these with app_settings values.
_SITE_URL = os.getenv("SITE_URL", "")
_API_BASE_URL = os.getenv("API_BASE_URL", "")

SERVICES = {
    "site": {"url": _SITE_URL, "type": "http", "critical": True},
    "api": {"url": _API_BASE_URL + "/api/health", "type": "json_status", "critical": True},
}


async def _load_config_from_db(pool):
    """Load non-secret identity config from app_settings.

    Pulls the operator-facing service URLs (``site_url``, ``api_base_url``)
    so the monitor cycle can probe the right hosts. The Telegram/Discord
    notification secrets used to be cached here too, but
    Glad-Labs/poindexter#344 traced an alert-dispatch outage to the
    module-instance landmine (two copies of ``TELEGRAM_BOT_TOKEN``, only
    one populated by this function). Those secrets are now lazy-fetched
    inline by ``send_telegram`` / ``send_discord`` via
    ``read_app_setting`` so there's nothing to cache and nothing to drift.
    """
    global _SITE_URL, _API_BASE_URL
    try:
        # Plaintext keys — one round-trip via the cheap SELECT.
        rows = await pool.fetch(
            "SELECT key, value FROM app_settings WHERE key IN "
            "('site_url', 'api_base_url')"
        )
        config = {r["key"]: r["value"] for r in rows}
        if config.get("site_url"):
            _SITE_URL = config["site_url"]
            SERVICES["site"]["url"] = _SITE_URL
        if config.get("api_base_url"):
            _API_BASE_URL = config["api_base_url"]
            SERVICES["api"]["url"] = _API_BASE_URL + "/api/health"

        logger.info("[BRAIN] Loaded %d config values from DB", len(config))
    except Exception as e:
        logger.warning("[BRAIN] Could not load config from DB: %s (using defaults)", e, exc_info=True)

async def _setting_int(pool, key: str, default: int) -> int:
    """Read an integer app_settings value. Brain daemon is standalone
    (no site_config) so it hits the DB directly. Falls back to default
    if the row is missing or unparseable. (#198)
    """
    try:
        val = await pool.fetchval(
            "SELECT value FROM app_settings WHERE key = $1", key
        )
        if val is None:
            return default
        return int(val)
    except (ValueError, TypeError, Exception):
        return default


async def _hang_dump_seconds(pool) -> int:
    """Seconds the event loop may stall before faulthandler dumps all thread
    tracebacks (0 disables). DB-tunable via ``app_settings.brain_hang_dump_seconds``.
    Read once at daemon startup — re-reading it on the liveness path would add a
    DB round-trip to the one loop that must survive a wedged DB."""
    return await _setting_int(
        pool, "brain_hang_dump_seconds", BRAIN_HANG_DUMP_DEFAULT_SECONDS
    )


async def _heartbeat_interval_seconds(pool) -> int:
    """Cadence (seconds) of the independent liveness heartbeat that keeps the
    Prometheus dead-man's switch fresh while a cycle is hung. DB-tunable via
    ``app_settings.brain_heartbeat_interval_seconds``; read once at startup."""
    return await _setting_int(
        pool,
        "brain_heartbeat_interval_seconds",
        BRAIN_HEARTBEAT_INTERVAL_DEFAULT_SECONDS,
    )


async def _hydrate_notify_env_from_settings(pool) -> None:
    """Populate operator_notifier's expected env vars from app_settings.

    ``brain/operator_notifier.py`` is the no-DB-required failsafe paging
    path. Its ``_try_telegram`` / ``_try_discord`` helpers read
    ``os.getenv`` directly so they stay callable from bootstrap-time
    code paths where the DB isn't reachable yet (see ``brain/bootstrap``).

    The catch: once the brain daemon is up and HAS a DB pool, those
    env-only readers still can't see the encrypted ``app_settings`` rows
    like ``discord_ops_webhook_url``. Every ``operator_paged`` audit
    entry says ``"no DISCORD_*_WEBHOOK_URL set"`` even though the value
    is correctly seeded in app_settings — exactly the dead-seam class
    feedback_filter_on_seams_not_slugs warns about (the structured
    config field exists, it just isn't being read).

    Hydrate the env vars here so subsequent ``notify_operator()`` calls
    find them via ``os.getenv``. Idempotent — we overwrite each cycle
    with whatever app_settings currently holds, so an operator-side
    secret rotation propagates on next brain restart.

    Sidesteps the Glad-Labs/poindexter#344 module-instance landmine
    because we're writing to ``os.environ`` (process-global), not a
    module-level constant that could end up cached in only one of two
    duplicate brain_daemon imports.
    """
    try:
        from poindexter.brain.secret_reader import (
            read_app_setting,  # type: ignore[import-not-found]
        )
    except ImportError:
        try:
            from poindexter.brain.secret_reader import read_app_setting  # type: ignore[no-redef]
        except ImportError:
            logger.warning(
                "[BRAIN] secret_reader unavailable — "
                "skipping notify env hydration; operator_notifier "
                "will see whatever env vars docker-compose provided"
            )
            return

    # (app_settings key, env var name).
    # Mirrors the env names ``brain/operator_notifier._try_telegram``
    # and ``_try_discord`` read.
    mapping = [
        ("discord_ops_webhook_url", "DISCORD_OPS_WEBHOOK_URL"),
        ("discord_lab_logs_webhook_url", "DISCORD_LAB_LOGS_WEBHOOK_URL"),
        ("telegram_bot_token", "TELEGRAM_BOT_TOKEN"),
        ("telegram_chat_id", "TELEGRAM_CHAT_ID"),
    ]
    hydrated: list[str] = []
    for setting_key, env_key in mapping:
        try:
            value = await read_app_setting(pool, setting_key, "")
        except Exception as e:  # noqa: BLE001 — hydration is best-effort
            logger.warning(
                "[BRAIN] notify-env hydrate skipped %s: %s",
                setting_key, e,
            )
            continue
        if value:
            os.environ[env_key] = value
            hydrated.append(env_key)
    if hydrated:
        logger.info(
            "[BRAIN] Hydrated %d notify env var(s) from app_settings: %s",
            len(hydrated), ", ".join(hydrated),
        )
    else:
        logger.warning(
            "[BRAIN] No notify env vars hydrated — operator_paged "
            "events will fall through to alerts.log only "
            "(seed discord_ops_webhook_url / telegram_bot_token in app_settings)"
        )


async def _setup_brain_pyroscope(pool, service_name: str = "poindexter-brain") -> None:
    """Configure the pyroscope-io agent for the brain daemon.

    The brain is standalone (no SiteConfig DI seam, no
    services.profiling import) so it reads ``enable_pyroscope`` /
    ``pyroscope_server_url`` / ``environment`` directly from
    app_settings via the existing pool. Mirrors the worker-side
    services/profiling.py logic — opt-in gate, missing-package
    graceful path, structured success log line — so operators see the
    same breadcrumb regardless of which service shipped the profile.

    Closes Glad-Labs/poindexter#406. Best-effort: any failure is
    logged at WARNING and swallowed; the daemon must never refuse to
    start because the profiler couldn't decide whether to run.
    """
    try:
        rows = await pool.fetch(
            """
            SELECT key, value FROM app_settings
            WHERE key IN ('enable_pyroscope', 'pyroscope_server_url', 'environment')
            """
        )
        cfg = {r["key"]: r["value"] for r in rows}
    except Exception as e:  # noqa: BLE001 — DB readiness is the broader concern
        logger.warning("[PYROSCOPE] could not read app_settings: %s — skipping", e)
        return

    enabled = (cfg.get("enable_pyroscope") or "false").lower() == "true"
    if not enabled:
        logger.debug("[PYROSCOPE] disabled via app_settings.enable_pyroscope")
        return

    server_url = cfg.get("pyroscope_server_url") or "http://pyroscope:4040"
    environment = cfg.get("environment") or "development"

    try:
        import pyroscope  # type: ignore[import-not-found]
    except ImportError:
        logger.warning(
            "[PYROSCOPE] pyroscope-io not installed but enable_pyroscope=true "
            "(brain). Install the brain image's profiling group with: "
            "poetry install --with profiling",
        )
        return

    try:
        pyroscope.configure(
            application_name=service_name,
            server_address=server_url,
            tags={
                "service": service_name,
                "environment": environment,
            },
        )
        logger.info(
            "[PYROSCOPE] agent configured — app=%s server=%s env=%s",
            service_name, server_url, environment,
        )
    except Exception as e:  # noqa: BLE001
        logger.warning(
            "[PYROSCOPE] configure failed (brain): %s", e, exc_info=True,
        )


# Local services always monitored (Poindexter runs on the operator's own machine).
# In Docker, other containers are on the Docker network; host services use host.docker.internal.
_local_host = "host.docker.internal" if IS_DOCKER else "localhost"
# Worker is a sibling container in Docker — use its container name.
_worker_host = "poindexter-worker" if IS_DOCKER else "localhost"
SERVICES.update({
    "worker": {"url": f"http://{_worker_host}:8002/api/health", "type": "json_status", "critical": False},
    "nvidia_exporter": {"url": "http://poindexter-prometheus:9090/-/healthy" if IS_DOCKER else f"http://{_local_host}:9835/metrics", "type": "http", "critical": False},
    # host-level system metrics — node_exporter on the Pop!_OS host (the
    # windows_exporter :9182 entry died with Windows; NodeExporterDown in
    # infrastructure.yml is the paging path, this probe is the brain's local
    # awareness of the same signal).
    "node_exporter": {"url": f"http://{_local_host}:9100/metrics", "type": "http", "critical": False},
    # (Removed at the Pop!_OS migration audit, 2026-07-23: "openclaw" —
    # the gateway was a Windows host process (its restart path shelled out to
    # PowerShell) and OpenClaw is optional-not-load-bearing; it warned every
    # cycle against a port nothing serves on Linux. Re-add with a Linux
    # restart path if/when OpenClaw is ported.)
})

# External service status pages (always monitored from anywhere)
EXTERNAL_SERVICES = {
    "github": {
        "url": "https://www.githubstatus.com/api/v2/status.json",
        "type": "statuspage",  # Atlassian Statuspage format
    },
    "vercel": {
        "url": "https://www.vercel-status.com/api/v2/status.json",
        "type": "statuspage",
    },
    "anthropic": {
        # Re-added 2026-05-16 after a partial outage (claude.ai + API +
        # Console + Code + Cowork all Partial Outage simultaneously)
        # killed two cleanup-sweep agents mid-work and was only visible
        # via Matt manually checking status.anthropic.com on his phone.
        # The pipeline now relies on Claude for: dispatched cleanup
        # agents, MCP server consumers, and the dev_diary narrative
        # atom when premium tier is enabled. Outage awareness is no
        # longer optional.
        #
        # Status page uses Atlassian Statuspage v2 API at both
        # status.anthropic.com and status.claude.com (they share an
        # underlying page).
        "url": "https://status.anthropic.com/api/v2/status.json",
        "type": "statuspage",
    },
    # grafana_cloud removed — using local Grafana now (localhost:3000)
}

# Track previous external status to detect transitions
_prev_external_status = {}
# Services whose MAJOR OUTAGE page went out and which have not been seen
# operational since. The all-clear keys on this, not on the previous poll:
# status pages step down major -> minor -> none, so the old "recovered only
# if the last poll said major" test missed the recovery for both major pages
# in the 30 days to 2026-09-25. In memory, like _prev_external_status, so a
# brain restart during an outage forgets the page and sends no all-clear.
_external_outage_paged: set[str] = set()

# --- Internal-service failure classification (2026-08-15) -----------------
# Both dicts are only touched inside monitor_services, which has a single
# call site (the main cycle), so the dual-module-instance landmine (#344,
# see the pool-registry note above check_http) can't split their state.
#
# Consecutive hard-down cycles per service. Auto-restart is deferred until
# app_settings.brain_restart_consecutive_failures cycles in a row (default
# 2) so one slow/timed-out probe under load doesn't bounce a busy worker —
# the restart itself costs 40-90 s of real downtime and cancels in-flight
# pipeline work. In-memory: a brain restart forgives the count, which only
# delays a genuine heal by one extra cycle.
_consecutive_down: dict[str, int] = {}
BRAIN_RESTART_CONSECUTIVE_FAILURES_DEFAULT = 2
# The page waits for the same streak (2026-10-09). A deploy restarts the
# worker and it answers again 10-90 s later, so the 5-minute probe catches it
# down on at most one cycle; paging on that one cycle sent "api is DOWN" to
# Telegram for a planned restart (09:40:12 restart, 09:40:18 page, 09:41:23
# healthy) while the restart path beside it correctly waited.
BRAIN_SERVICE_DOWN_PAGE_CONSECUTIVE_FAILURES_DEFAULT = 2
# poindexter#963 — the brain's own boot is not evidence about anyone else.
# When deploy-sync recreates the brain container, its first probe cycle can
# fail on the brain's side (DNS not yet resolvable one second after start:
# "Temporary failure in name resolution" for BOTH api and worker) and the
# service-restart loop then bounced a healthy worker — killing an in-flight
# media render on 2026-08-01 and again on 2026-08-06. For the first
# ``brain_boot_grace_seconds`` after process start, DOWN results are logged
# and alerted as usual but do NOT count toward the auto-restart streak.
_DAEMON_STARTED_AT: float = time.monotonic()
BRAIN_BOOT_GRACE_SECONDS_DEFAULT = 120

# Services currently in "degraded" (up-but-pressured) state → epoch seconds
# of when the degradation was first seen, for transition notices.
_degraded_since: dict[str, float] = {}

# The ``docker restart`` timeout (app_settings.brain_docker_restart_timeout_seconds,
# default 90 s) lives with the shared restart implementation that
# restart_service and docker_restart_container call:
# ``docker_utils.restart_container``.

CYCLE_SECONDS = 300  # 5 minutes between full cycles

# --- Cycle watchdog (2026-06-29 follow-up) -------------------------------
# A stuck ``await`` inside run_cycle (a DB query on a wedged Docker host-port
# proxy) parked the daemon's only thread in epoll_wait for ~37 min: the cycle's
# try/except catches *exceptions*, but a hang raises nothing. Two guards make
# the cycle hang-proof.
#
# 1) Per-query ``command_timeout`` on the asyncpg pool. Client-side (asyncpg's
#    own timer), so it fires even when the wedged proxy means the server never
#    sees the query — the exact 2026-06-29 mechanism. MUST be an env/constant,
#    NOT app_settings: the pool is created before settings are loaded
#    (chicken-and-egg), same bootstrap tier as the database URL itself.
BRAIN_DB_COMMAND_TIMEOUT_SECONDS = float(
    os.getenv("BRAIN_DB_COMMAND_TIMEOUT_SECONDS", "60")
)
# 2) Whole-cycle ceiling. Backstops any non-DB stuck await; bounds total cycle
#    time so the daemon always loops back round. DB-tunable via
#    app_settings.brain_cycle_timeout_seconds (read mid-loop, after settings
#    load); this is the fallback default. Generously above the normal <2-min
#    cycle so it only fires on a genuine hang, and below CYCLE_SECONDS so a
#    hung cycle is abandoned before the next one is due.
BRAIN_CYCLE_TIMEOUT_DEFAULT_SECONDS = 240
# 3) Server-side ``statement_timeout`` on every brain DB connection. The
#    ``command_timeout`` above is asyncpg's CLIENT-side timer — it covers the
#    2026-06-29 wedged-proxy case (the query never reaches Postgres, so only a
#    client timer can wake the loop). statement_timeout is the complementary
#    SERVER-side bound: a query that DOES reach Postgres but runs long (a lock
#    wait, a seq scan) is cancelled by the server too, freeing the backend
#    rather than just abandoning the client wait. Same bootstrap tier as
#    command_timeout (the pool predates settings), so it's an env/constant.
#    Postgres expects MILLISECONDS; default 60s to match command_timeout.
BRAIN_DB_STATEMENT_TIMEOUT_MS = int(
    os.getenv("BRAIN_DB_STATEMENT_TIMEOUT_MS", "60000")
)
# 4) faulthandler hang-dump ceiling (seconds). Deepest backstop: if a sync
#    C-level hang freezes the daemon's single thread, the asyncio cycle-watchdog
#    can't fire (its TimeoutError can never be delivered to a parked loop). A
#    separate faulthandler thread still dumps every thread's traceback to stderr
#    after this many seconds — the smoking gun for an otherwise-silent freeze
#    (mirrors the worker's worker_hang_dump_seconds guard). Re-armed each
#    liveness-heartbeat tick, so a normal recoverable hang (which keeps the
#    heartbeat ticking) never trips it; only a frozen loop does. Set ABOVE the
#    cycle-watchdog ceiling. DB-tunable via app_settings.brain_hang_dump_seconds.
BRAIN_HANG_DUMP_DEFAULT_SECONDS = 300
# 5) Independent liveness-heartbeat cadence (seconds). The brain.cycle_heartbeat
#    audit_log row (the Prometheus dead-man's-switch source) was written only at
#    cycle END, so a hung or repeatedly-cancelled cycle starved it and the
#    switch fired even though the loop was alive and recovering. A dedicated
#    heartbeat task now refreshes that row on this cadence, decoupling "the loop
#    is alive" from "the last cycle finished." Comfortably under the switch's
#    900s stale threshold. DB-tunable via app_settings.brain_heartbeat_interval_seconds.
BRAIN_HEARTBEAT_INTERVAL_DEFAULT_SECONDS = 60

# Alert dispatch poll cadence — Grafana → webhook → alert_events rows are
# time-sensitive (operator-facing pages), so we poll faster than the main
# 5-min cycle. 30s gives near-real-time delivery without hammering the DB
# while idle. The loop runs as its own asyncio task so a slow dispatch
# never stalls the main cycle.
ALERT_DISPATCH_INTERVAL_SECONDS = 30

# Operator-triggered restart poll cadence (poindexter#909) — an operator
# clicking Restart in the console is waiting on the result, so this polls
# faster than the main 5-min cycle (though slower than alert dispatch, since
# a restart click isn't a page — a few seconds of extra latency is fine).
SERVICE_RESTART_POLL_INTERVAL_SECONDS = 10

# GH-28: Grafana alert sync cadence counter. Incremented each run_cycle;
# sync_alert_rules fires when the counter hits grafana_alert_sync_interval_cycles
# (default 3 = every 15 min). Reset to 0 after each sync.
_alert_sync_cycle_counter = 0

# OAuth client used for any authenticated worker-API call brain probes
# need to make. Initialised once in main() after the DB pool is ready.
# OAuth credentials are required (Phase 3 / Glad-Labs/poindexter#249
# removed the static-Bearer fallback); the helper raises loudly if
# `brain_oauth_client_id` / `_secret` aren't provisioned via
# `poindexter auth migrate-brain`.
_OAUTH_CLIENT = None


def get_oauth_client():
    """Return the brain's shared OAuth client, or ``None`` before init.

    Exposed so probes can opt into authenticated calls without needing
    to thread the pool through their signatures. Probes that don't
    need authentication (most of them — they hit /api/health which is
    open) keep using ``urllib`` directly.
    """
    return _OAUTH_CLIENT


# Vercel's edge protection (BotID + bot-blocking ruleset) returns 403
# for the default Python-urllib UA, which made the brain repeatedly
# alert "Service site is DOWN: Forbidden" against a perfectly healthy
# www.gladlabs.io. Identify as the brain probe so the public site
# treats us like any other infra check. Same fix as
# health_probes._http_json — keeping the helpers consistent.
_PROBE_UA = "brain-probe"


def check_http(url: str, timeout: int = 10) -> tuple:
    """Check if an HTTP endpoint responds. Returns (ok, status_code, detail)."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": _PROBE_UA})
        resp = urllib.request.urlopen(req, timeout=timeout)
        return True, resp.status, "ok"
    except urllib.error.HTTPError as e:
        return False, e.code, str(e.reason)[:100]
    except Exception as e:
        return False, 0, str(e)[:100]


def check_statuspage(url: str, timeout: int = 10) -> tuple:
    """Check an Atlassian Statuspage API. Returns (ok, indicator, description)."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": _PROBE_UA})
        resp = urllib.request.urlopen(req, timeout=timeout)
        data = json.loads(resp.read())
        indicator = data.get("status", {}).get("indicator", "unknown")
        description = data.get("status", {}).get("description", "unknown")
        ok = indicator == "none"  # "none" = all systems operational
        return ok, indicator, description
    except Exception as e:
        return False, "unreachable", str(e)[:100]


def check_instatus(url: str, timeout: int = 10) -> tuple:
    """Check an Instatus summary endpoint. Returns (ok, status, description)."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": _PROBE_UA})
        resp = urllib.request.urlopen(req, timeout=timeout)
        data = json.loads(resp.read())
        status = data.get("page", {}).get("status", "UNKNOWN")
        ok = status in ("UP", "HASISSUES")  # UP = good, HASISSUES = degraded but alive
        return ok, status.lower(), status
    except Exception as e:
        return False, "unreachable", str(e)[:100]


def check_json_status(url: str, timeout: int = 10) -> tuple:
    """Check a JSON health endpoint. Returns (ok, status_code, detail).

    ``detail`` is the endpoint's own ``status`` field whenever a JSON body
    was readable — including on HTTP *error* responses. The worker's
    ``/api/health`` deliberately answers 503 while "degraded" so load
    balancers can shed on the status code (see main.py); ``urlopen``
    raises ``HTTPError`` for that, but the body still carries the real
    state. Parse it before declaring the service down: "degraded" means
    up-but-pressured, which is not an outage. Until 2026-08-15 the
    HTTPError fell through to the generic handler, a pool-pressure 503
    read as DOWN, and the brain restarted a merely-busy worker.
    """
    try:
        req = urllib.request.Request(url, headers={"User-Agent": _PROBE_UA})
        resp = urllib.request.urlopen(req, timeout=timeout)
        data = json.loads(resp.read())
        status = data.get("status", "unknown")
        ok = status in ("healthy", "degraded", "ok")
        return ok, resp.status, status
    except urllib.error.HTTPError as e:
        try:
            body_status = json.loads(e.read()).get("status", "")
        except Exception:  # noqa: BLE001 — non-JSON error page
            body_status = ""
        if body_status in ("healthy", "degraded", "ok"):
            return True, e.code, body_status
        detail = body_status or str(e.reason)[:80]
        return False, e.code, f"HTTP {e.code}: {detail}"
    except Exception as e:
        return False, 0, str(e)[:100]


# Cross-module-instance pool registry.
#
# The daemon runs this file as ``__main__`` while the brain modules that
# reach it lazily import it by package name, so module-level variables
# on this file live in TWO namespaces — see the notification-config note
# above and the Glad-Labs/poindexter#344 fix for the gory details.
# ``sys.modules`` is the only namespace guaranteed to be shared, so we
# stash the daemon's pool on a sentinel ``ModuleType`` keyed there. Both
# module instances look up the same key and read back the same pool, even
# when ``main()`` only ran on one of them.
_POOL_REGISTRY_KEY = "_brain_daemon_pool_registry"


def _set_brain_pool(pool) -> None:
    """Register the brain's main asyncpg pool for cross-instance reads.

    Called from ``main()`` once the pool is alive. ``send_telegram`` /
    ``send_discord`` / ``notify`` look this up when no explicit ``pool=``
    arg is supplied, so callers in restart_service-style sync paths
    (which can't easily thread a pool through) still get a real pool to
    decrypt secrets with.
    """
    import types
    holder = sys.modules.get(_POOL_REGISTRY_KEY)
    if holder is None:
        holder = types.ModuleType(_POOL_REGISTRY_KEY)
        sys.modules[_POOL_REGISTRY_KEY] = holder
    holder.pool = pool


async def _resolve_pool(pool):
    """Return ``pool`` if provided, else the registered brain pool, else None.

    No-op when called with an explicit pool. The registry lookup tolerates
    a missing holder (e.g. when ``send_telegram`` is invoked from a unit
    test that never called ``_set_brain_pool``) and returns ``None`` so
    the caller can fall through to its "no pool" branch.
    """
    if pool is not None:
        return pool
    holder = sys.modules.get(_POOL_REGISTRY_KEY)
    if holder is None:
        return None
    return getattr(holder, "pool", None)


# Defaults for app_settings.brain_notify_send_attempts / _retry_delay_seconds.
NOTIFY_SEND_ATTEMPTS = 3
NOTIFY_RETRY_DELAY_SECONDS = 3
_NOTIFY_MAX_WAIT_SECONDS = 30


async def _notify_retry_policy(pool) -> tuple[int, int]:
    """``(attempts, first wait)``. Asked for only after a send has failed.

    A send must not need the database: a database outage is when the page
    matters most. So a missing, slow or broken pool means the defaults.
    """
    async def read(key: str, default: int) -> int:
        try:
            raw = await asyncio.wait_for(_read_app_setting(pool, key, str(default)), timeout=5)
            return max(0, int(str(raw).strip()))
        except Exception as exc:  # noqa: BLE001 — see above
            logger.warning("[BRAIN] %s unreadable (%s); using %d", key, type(exc).__name__, default)
            return default

    if pool is None:
        return NOTIFY_SEND_ATTEMPTS, NOTIFY_RETRY_DELAY_SECONDS
    return (
        max(1, await read("brain_notify_send_attempts", NOTIFY_SEND_ATTEMPTS)),
        await read("brain_notify_retry_delay_seconds", NOTIFY_RETRY_DELAY_SECONDS),
    )


async def _post_notification(req: urllib.request.Request, *, pool, channel: str):
    """POST one page or notice, trying again when the network is at fault.

    An alert is marked dispatched after one call here and its repeats are then
    suppressed as duplicates, so a send lost to a dropped connection was lost
    for good: six warnings on 2026-12-21, and on 2026-12-23 a page Telegram
    never got. Retried: connection errors, timeouts, HTTP 429 and 5xx, with a
    doubling wait. Any other HTTP status is the message or the credentials, and
    asking again cannot fix that. A retry can deliver the same message twice
    (the reset may come after it was accepted); that beats not at all.
    """
    attempt = 0
    attempts = delay = None
    while True:
        attempt += 1
        try:
            # urllib is sync — run in a thread so we don't block the event loop.
            return await asyncio.to_thread(urllib.request.urlopen, req, timeout=10)
        except OSError as exc:  # URLError, HTTPError, timeouts and resets are all OSError
            code = getattr(exc, "code", None)
            if code is not None and code != 429 and code < 500:
                raise
            if attempts is None or delay is None:
                attempts, delay = await _notify_retry_policy(pool)
            if attempt >= attempts:
                raise
            wait = min(delay, _NOTIFY_MAX_WAIT_SECONDS)
            logger.warning(
                "[BRAIN] %s send failed (%s: %s), attempt %d of %d; trying again in %ds",
                channel, type(exc).__name__, exc, attempt, attempts, wait,
            )
        await asyncio.sleep(wait)
        delay *= 2


async def send_telegram(
    message: str,
    *,
    pool=None,
    reply_to_message_id: int | None = None,
) -> int | None:
    """Send alert to Telegram — direct bot API, no dependencies.

    Returns the Telegram ``message_id`` (int) on success, or ``None`` on
    any failure (no token, malformed URL, transport error, non-2xx
    response). The message_id is what Glad-Labs/poindexter#347 step 5
    needs so the firefighter follow-up can quote-reply the original
    alert in the same Telegram thread.

    Args:
        message: Body text. Prefixed with "🧠 Brain: " before send.
        pool: Optional asyncpg pool. When ``None``, falls back to
            ``_resolve_pool`` to discover the cross-instance pool.
        reply_to_message_id: When set, Telegram threads the new message
            as a quote-reply to the supplied message id. Used by the
            firefighter ops follow-up (#347 step 5) so the diagnosis
            lands under the raw alert in the operator's chat.

    History — #344: this function previously read a module-level
    ``TELEGRAM_BOT_TOKEN`` global. The brain process can hold TWO
    instances of this module (then: the image copied brain/ into both
    ``/app`` and ``/app/brain/``; now: the daemon runs as ``__main__``
    while lazy importers load it by package name), each with its own
    copy of the global.
    The fix is to re-read the secret from app_settings on every call
    via ``read_app_setting`` (one DB roundtrip per alert is negligible).

    History — #342: callers like ``alert_dispatcher`` rely on the
    success/failure signal to set ``alert_events.dispatch_result``
    honestly instead of recording every cycle as ``'sent'``. The new
    return shape (``int | None``) preserves that contract — ``None`` is
    falsy and the dispatcher's adapter still raises ``NotifyFailed``
    when no channel accepts.
    """
    pool = await _resolve_pool(pool)
    if pool is None:
        logger.warning(
            "[BRAIN] No DB pool available — can't fetch telegram_bot_token"
        )
        return None

    token = await _read_app_setting(
        pool, "telegram_bot_token", default=os.getenv("TELEGRAM_BOT_TOKEN", "")
    )
    chat_id = await _read_app_setting(
        pool, "telegram_chat_id", default=os.getenv("TELEGRAM_CHAT_ID", "")
    )
    if not token:
        logger.warning("[BRAIN] No Telegram bot token — can't send alert")
        return None
    if not chat_id:
        logger.warning("[BRAIN] No Telegram chat ID — can't send alert")
        return None
    try:
        # Telegram hard-rejects sendMessage bodies over 4096 chars with
        # HTTP 400 — the settings_zero_reader_keys finding (~3.9K chars)
        # silently killed every page on this channel from 06-30 to 07-02
        # (GlitchTip #561). Clamp with a marker; the full payload is
        # always in alert_events / the Findings board.
        text = f"🧠 Brain: {message}"
        if len(text) > 4096:
            text = text[:4076] + "\n… [truncated]"
        body: dict[str, object] = {
            "chat_id": chat_id,
            "text": text,
        }
        if reply_to_message_id is not None:
            # Telegram Bot API: ``reply_to_message_id`` threads the new
            # message under the referenced one. Coupled with
            # ``allow_sending_without_reply=True`` so a deleted parent
            # doesn't make the API reject the follow-up — the operator
            # gets the diagnosis even if the original alert message was
            # cleaned up.
            body["reply_to_message_id"] = int(reply_to_message_id)
            body["allow_sending_without_reply"] = True
        payload = json.dumps(body).encode()
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        resp = await _post_notification(req, pool=pool, channel="Telegram")
        if not (200 <= resp.status < 300):
            return None
        # Parse the message_id out of the response so callers can thread
        # follow-ups against it. Telegram returns
        # ``{"ok": true, "result": {"message_id": N, ...}}``. Unparseable
        # bodies degrade to "1" so we still report success — the brain's
        # alert_dispatcher only needs truthiness, the firefighter follow-up
        # is a best-effort enhancement.
        try:
            response_text = await asyncio.to_thread(resp.read)
            if isinstance(response_text, bytes):
                response_data = json.loads(response_text.decode("utf-8"))
                if isinstance(response_data, dict):
                    message_id = response_data.get("result", {}).get("message_id")
                    if isinstance(message_id, int):
                        return message_id
        except Exception as parse_err:  # noqa: BLE001 — best-effort parse
            # silent-ok: the send already returned 2xx; message_id is a
            # best-effort nicety for follow-up threading, not delivery.
            logger.debug(
                "[BRAIN] Telegram response parse failed: %s — "
                "send succeeded but message_id unavailable",
                parse_err,
            )
        # Sentinel — non-zero falsy-safe value preserves the "send
        # accepted" semantics for the dispatcher when message_id parsing
        # fails (e.g. mocked responses without a body).
        return 1
    except Exception as e:
        logger.error("[BRAIN] Telegram send failed: %s", e, exc_info=True)
        return None


async def send_discord(
    message: str,
    webhook_url: str | None = None,
    *,
    pool=None,
    message_reference_id: str | int | None = None,
) -> str | None:
    """Send message to Discord via webhook — no dependencies.

    Returns the Discord ``message.id`` on success (when ``?wait=true``
    surfaces the created message), or a sentinel ``"1"`` when the POST
    succeeded but the response was empty (vanilla webhooks return 204
    No Content), or ``None`` on any failure. The string return preserves
    truthiness for the dispatcher's send-failure detection.

    Args:
        message: Body text. Truncated to Discord's 1900-char soft cap to
            leave room for follow-up suffixes.
        webhook_url: Explicit webhook to use; otherwise resolved from
            ``discord_lab_logs_webhook_url`` (or env fallback).
        pool: Optional asyncpg pool for lazy app_settings fetches.
        message_reference_id: Discord ``message_reference.message_id``.
            Used by the firefighter ops follow-up (#347 step 5) to
            quote-reply the diagnosis under the original alert. Webhook
            replies require ``?wait=true`` on the URL so Discord returns
            the created message body — we add it transparently.

    Resolution order for the webhook URL:
        1. Explicit ``webhook_url=`` arg (used by ``notify`` for the
           ops-channel route).
        2. ``app_settings.discord_lab_logs_webhook_url`` (the public
           lab-logs channel — daily digest fallback).
        3. ``DISCORD_LAB_LOGS_WEBHOOK_URL`` env var (legacy bootstrap).
    """
    if not webhook_url:
        pool = await _resolve_pool(pool)
        if pool is not None:
            webhook_url = await _read_app_setting(
                pool,
                "discord_lab_logs_webhook_url",
                default=os.getenv("DISCORD_LAB_LOGS_WEBHOOK_URL", ""),
            )
        else:
            webhook_url = os.getenv("DISCORD_LAB_LOGS_WEBHOOK_URL", "")
    if not webhook_url:
        logger.debug("[BRAIN] No Discord webhook URL — skipping")
        return None
    try:
        # Discord webhooks hard-reject content over 2000 chars with HTTP
        # 400 — send_discord then returns None and the dispatcher blamed
        # a missing webhook URL (GlitchTip #561 sibling failure). The
        # docstring always promised a 1900-char soft cap; make it true.
        if len(message) > 1900:
            message = message[:1880] + "\n… [truncated]"
        body: dict[str, object] = {"content": message}
        post_url = webhook_url
        if message_reference_id is not None:
            # Discord webhooks support ``message_reference`` to thread a
            # message under another. ``?wait=true`` makes the API echo
            # the created message back so we can capture its id for
            # downstream chains. Some Discord webhook variants reject
            # message_reference for cross-channel replies — best-effort
            # only; failure to thread is logged and the message still
            # ships normally.
            body["message_reference"] = {"message_id": str(message_reference_id)}
            sep = "&" if "?" in post_url else "?"
            post_url = f"{post_url}{sep}wait=true"
        payload = json.dumps(body).encode()
        req = urllib.request.Request(
            post_url,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "User-Agent": "PoinDexterBrain/1.0",
            },
        )
        resp = await _post_notification(req, pool=pool, channel="Discord")
        if not (200 <= resp.status < 300):
            return None
        # Try to extract message.id when ``?wait=true`` was set. Vanilla
        # webhook posts return 204 No Content — the sentinel "1" keeps
        # truthiness so the dispatcher counts the send as accepted.
        try:
            response_text = await asyncio.to_thread(resp.read)
            if isinstance(response_text, bytes) and response_text:
                response_data = json.loads(response_text.decode("utf-8"))
                if isinstance(response_data, dict):
                    message_id = response_data.get("id")
                    if message_id:
                        return str(message_id)
        except Exception as parse_err:  # noqa: BLE001 — best-effort parse
            # silent-ok: the webhook POST already succeeded; message_id is a
            # best-effort nicety for reply threading, not delivery.
            logger.debug(
                "[BRAIN] Discord response parse failed: %s — "
                "send succeeded but message_id unavailable",
                parse_err,
            )
        return "1"
    except Exception as e:
        # exc_info=True so the traceback reaches Loki / GlitchTip — a bare
        # one-line "%s" left "why didn't the notification arrive?"
        # undiagnosable from logs (poindexter#711 item 3).
        logger.error("[BRAIN] Discord send failed: %s", e, exc_info=True)
        return None


async def _ops_webhook_url(pool) -> str:
    """Resolve the Discord #ops webhook: ``app_settings.discord_ops_webhook_url``,
    else the ``DISCORD_OPS_WEBHOOK_URL`` env var, else ``""``.

    The one resolver behind every ops-channel send (``notify``,
    ``notify_discord_ops``, ``send_followup``), so the page and the
    Discord-only notice always mean the same channel. It matters because
    ``send_discord`` given no ``webhook_url`` resolves the public
    *lab-logs* channel, which prod does not configure. The monitor's
    "degraded" / "recovered from degraded" notices and the PSU watchdog's
    heads-ups called it that way. All 32 degraded / recovered notices in
    the 30 days to 2026-09-25 were dropped, while the docs said they
    reached Discord.
    """
    default = os.getenv("DISCORD_OPS_WEBHOOK_URL", "")
    if pool is None:
        return default
    return await _read_app_setting(pool, "discord_ops_webhook_url", default=default)


async def _send_discord_ops(
    message: str,
    *,
    pool=None,
    message_reference_id: str | int | None = None,
) -> str | None:
    """Post to Discord #ops, falling back to lab-logs only when #ops is unset.

    An empty ``webhook_url`` is what makes ``send_discord`` take that
    fallback, so ``None`` is passed rather than ``""`` for clarity.
    """
    webhook_url = await _ops_webhook_url(pool) or None
    if message_reference_id is None:
        return await send_discord(message, webhook_url=webhook_url, pool=pool)
    return await send_discord(
        message,
        webhook_url=webhook_url,
        pool=pool,
        message_reference_id=message_reference_id,
    )


async def notify_discord_ops(message: str, *, pool=None) -> dict[str, object]:
    """Post a notice to Discord #ops only. Use this for anything that
    must not page.

    ``notify`` sends to Telegram AND Discord and takes no severity, so
    every brain notice routed through it reached the operator's phone.
    That included successful self-heals, recoveries, and a "pipeline idle"
    line repeated every cycle, which sent 41 Telegram messages in the 30
    days to 2026-09-25. Telegram is for critical/error only; see
    docs/operations/self-healing.md, "Which brain notices page". So
    success, recovery, info and warning notices come here instead: same
    #ops channel, resolved the same way as ``notify``, no Telegram.

    Returns ``notify``'s dict with ``telegram_message_id`` always
    ``None``, so a call site can move between the two without changing
    how it reads the result. A notice nobody received is logged at
    WARNING, because unlike a page there is no second channel to catch it.
    """
    pool = await _resolve_pool(pool)
    dc_id = await _send_discord_ops(message, pool=pool)
    if not dc_id:
        logger.warning(
            "[BRAIN] Discord #ops notice not delivered (webhook unset or "
            "POST failed): %s", message[:160],
        )
    return {
        "telegram_message_id": None,
        "discord_message_id": dc_id if isinstance(dc_id, str) else None,
        "ok": bool(dc_id),
    }


async def notify(message: str, *, pool=None) -> dict[str, object]:
    """Page: send to both Telegram (urgent) and Discord #ops (ops log).

    Telegram = alarm bell (phone push notification).
    Discord #ops = system's voice (scrollable ops history).
    Discord #lab-logs = public-facing (daily digest only).

    ``notify`` has no severity: every call pages the phone. A notice
    that must not page (a self-heal that worked, a recovery, info)
    goes through :func:`notify_discord_ops` instead.

    Returns a dict carrying the per-channel message ids so callers can
    thread follow-ups (Glad-Labs/poindexter#347 step 5)::

        {
            "telegram_message_id": int | None,
            "discord_message_id": str | None,
            "ok": bool,                     # True iff at least one channel accepted
            "telegram_failed": bool,        # the page did not reach the phone
        }

    Backward compat: the dict is truthy when ``ok=True`` (mappings are
    truthy when non-empty) and falsy-ish via the ``ok`` key, so the
    alert_dispatcher's adapter only needs ``not result.get("ok")`` to
    detect total failure. Raising ``NotifyFailed`` on that path keeps
    the dispatched_at write honest (#342).

    Lazy-fetches ``discord_ops_webhook_url`` from app_settings each
    call (#344). Callers that already hold a pool should pass it as
    ``pool=`` to share the connection across the two sends.
    """
    pool = await _resolve_pool(pool)
    tg_id = await send_telegram(message, pool=pool)
    # Operational messages go to #ops; fall back to lab-logs only if
    # ops isn't configured. The ops webhook is read from app_settings
    # on every call (no cached global — see #344 docstring above).
    dc_id = await _send_discord_ops(message, pool=pool)
    return {
        "telegram_message_id": tg_id if isinstance(tg_id, int) else None,
        "discord_message_id": dc_id if isinstance(dc_id, str) else None,
        "ok": bool(tg_id) or bool(dc_id),
        # The phone did not ring, even though Discord makes this "ok".
        "telegram_failed": not tg_id,
    }


async def send_followup(
    text: str,
    *,
    parent_telegram_message_id: int | None = None,
    parent_discord_message_id: str | int | None = None,
    pool=None,
) -> dict[str, object]:
    """Send a follow-up message threaded under the original notify.

    Glad-Labs/poindexter#347 step 5 — the firefighter ops LLM produces
    a diagnosis paragraph that should appear as a quote-reply to the
    raw alert in the same Telegram (and Discord) thread, so the
    operator sees both messages together on their phone.

    Both parent ids are optional. When ``parent_telegram_message_id``
    is set the Telegram send threads via ``reply_to_message_id``;
    similarly for Discord via ``message_reference``. When neither is
    provided the message goes through as a normal notify (degraded —
    the operator still gets the diagnosis, just not threaded).

    Mirrors :func:`notify`'s return shape so callers can chain (e.g.
    quote-reply a follow-up to the follow-up). The ``[triage]`` prefix
    on the text is the caller's job — this helper makes no assumption
    about content shape.

    No retry / backoff in this helper. The ``alert_dispatcher`` owns
    the retry policy (per ``ops_triage_retry_*`` settings) and decides
    when to give up; this is the leaf send.
    """
    pool = await _resolve_pool(pool)
    tg_id: int | None = None
    if parent_telegram_message_id is not None:
        tg_id = await send_telegram(
            text,
            pool=pool,
            reply_to_message_id=parent_telegram_message_id,
        )
    elif parent_discord_message_id is None:
        # Caller has neither id — fall back to a normal notify so the
        # operator still gets the message. This branch is the "degraded
        # but useful" path; the dispatcher logs when it lands here.
        tg_id = await send_telegram(text, pool=pool)

    dc_id: str | None = None
    if parent_discord_message_id is not None:
        dc_id = await _send_discord_ops(
            text, pool=pool, message_reference_id=parent_discord_message_id,
        )
    return {
        "telegram_message_id": tg_id if isinstance(tg_id, int) else None,
        "discord_message_id": dc_id if isinstance(dc_id, str) else None,
        "ok": bool(tg_id) or bool(dc_id),
    }


async def docker_restart_container(
    container: str, *, pool=None, force: bool = False,
) -> docker_utils.ContainerRestart:
    """Docker-restart a named container. Returns the helper's outcome.

    Used by the firefighter's ``restart_container`` action and by console
    restart requests (``service_restart``). Silent either way: those callers
    record the outcome to audit_log, and the firefighter engine decides
    whether it pages. This helper never notifies.

    Distinct from restart_service (which maps a handful of *logical* names to
    containers and notifies): the firefighter needs to restart an *arbitrary*
    container named in a remediation_rules row. Both go through
    ``docker_utils.restart_container``, so both inspect before restarting (a
    container missing mid-recreate comes back ``RESTART_MISSING`` with "...
    not found (likely mid-recreate)"), both wait
    ``app_settings.brain_docker_restart_timeout_seconds`` (read via ``pool``),
    and neither blocks the event loop.

    Both also refuse a container that started less than
    ``app_settings.brain_docker_restart_min_uptime_seconds`` ago
    (``RESTART_RECENTLY_STARTED``), so the callers read the status rather than
    a bare ok: the firefighter records that as ``skipped``, not ``failed``, and
    the console queue finalizes the row ``done``. ``force=True`` skips the
    guard. Only the queue passes it, and only for a row an operator asked for.
    The firefighter is automated, so it never does.

    Not running in docker is a ``RESTART_ERROR`` outcome: nothing here can
    reach a container.
    """
    if not IS_DOCKER:
        return docker_utils.ContainerRestart(
            container, docker_utils.RESTART_ERROR,
            "not running in docker; no container-restart path", 0,
        )
    outcome = await docker_utils.restart_container(container, pool=pool, force=force)
    if outcome.ok:
        logger.info("[BRAIN] firefighter docker-restarted container %s", container)
    return outcome


async def restart_service(name: str, *, pool=None):
    """Attempt to restart a local service on the operator's PC."""
    if IS_DOCKER:
        # Docker socket is mounted — restart sibling containers directly.
        _container_map = {
            "worker": "poindexter-worker",
            "api": "poindexter-worker",
            "site": "poindexter-worker",
            "image_gen": "poindexter-image-gen-server",
            "image-gen-server": "poindexter-image-gen-server",
        }
        container = _container_map.get(name)
        if container:
            # docker_utils.restart_container inspects before it restarts,
            # waits app_settings.brain_docker_restart_timeout_seconds (the
            # worker's stop grace alone is 75 s), runs both docker calls off
            # the event loop, and never raises. What each outcome means for
            # the operator is decided here.
            outcome = await docker_utils.restart_container(container, pool=pool)
            if outcome.status == docker_utils.RESTART_MISSING:
                # ``docker compose up --force-recreate`` runs stop → rm → run
                # and leaves the container name unbound for ~1-2 seconds; a
                # health probe firing in that window would otherwise page a
                # noisy "No such container", and the next cycle (≤5 min
                # later) sees the recreated container as healthy. Treat
                # absence as transient and skip the alert — if the container
                # is genuinely gone the next cycle will see the same state
                # and the upstream health probe (not this restart helper) is
                # the right surface to escalate it.
                logger.info(
                    "[BRAIN] container %s not found (likely mid-recreate) — "
                    "skipping auto-restart this cycle", container,
                )
            elif outcome.status == docker_utils.RESTART_RECENTLY_STARTED:
                # Something restarted it moments ago: deploy-sync, another
                # probe's heal, compose, the restart policy. The worker takes
                # 40-90 s to come back, so the failed checks that got us here
                # may be reading its start-up, and restarting it again now
                # would kill it mid-boot. Nothing is lost by waiting: the next
                # cycle is longer than the guard window, so it checks again
                # and restarts if the service is still down. Not a heal and
                # not a failure, so neither a notice nor a page. The
                # critical-alert path in monitor_services is separate and
                # still tells the operator the service is down.
                logger.info("[BRAIN] %s — skipping auto-restart this cycle", outcome.detail)
            elif outcome.ok:
                logger.info("[BRAIN] Docker-restarted container %s", container)
                # A heal that worked is a notice, not a page ("self-heal
                # before paging", docs/operations/self-healing.md). Every
                # failure branch below still pages: the service is down
                # and the brain could not bring it back.
                await notify_discord_ops(f"Auto-restarted {container}", pool=pool)
            elif outcome.status == docker_utils.RESTART_FAILED:
                logger.warning("[BRAIN] Docker restart failed for %s: %s", container, outcome.stderr[:100])
                await notify(f"Failed to restart {container}: {outcome.stderr[:100]}", pool=pool)
            elif outcome.status == docker_utils.RESTART_NO_DOCKER_CLI:
                logger.warning("[BRAIN] Docker CLI not available in container — install docker-cli or mount the binary")
                await notify(f"Service {name} is down. Docker CLI not found in brain container.", pool=pool)
            else:
                # Timed out (dockerd may still finish it), or docker could
                # not be reached / raised.
                reason = outcome.error or outcome.detail
                logger.warning("[BRAIN] Docker restart error for %s: %s", name, reason)
                await notify(f"Service {name} is down. Restart failed: {reason}", pool=pool)
        else:
            await notify(f"Service {name} is down — no container mapping for auto-restart.", pool=pool)
        return
    try:
        kwargs = {}
        if sys.platform == "win32":
            kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
        if name == "worker":
            # The host-side worker restart script lives at
            # ``<repo-root>/scripts/start-worker.ps1``. The brain runs
            # inside its own container and doesn't know the host repo
            # path — operators set ``app_settings.worker_restart_script``
            # (Windows absolute path) once at install time.
            restart_script = await _read_app_setting(
                pool, "worker_restart_script", default="",
            )
            if not restart_script:
                logger.warning(
                    "[BRAIN] worker restart requested but "
                    "app_settings.worker_restart_script is unset — "
                    "operator must seed it with the absolute path to "
                    "scripts/start-worker.ps1 on the host",
                )
                await notify(
                    "Service worker is down. Set "
                    "app_settings.worker_restart_script to enable "
                    "auto-restart.", pool=pool,
                )
                return
            subprocess.Popen(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                 "-File", restart_script],
                **kwargs,
            )
            logger.info("[BRAIN] Restarted worker via %s", restart_script)
        elif name == "openclaw":
            subprocess.Popen(
                ["powershell", "-NoProfile", "-Command", "openclaw gateway restart"],
                **kwargs,
            )
            logger.info("[BRAIN] Restarted OpenClaw")
    except Exception as e:
        logger.error("[BRAIN] Failed to restart %s: %s", name, e, exc_info=True)


_last_openclaw_doctor = 0.0  # Track last doctor run to avoid running every cycle
_openclaw_cli_missing = False  # Latch once we know the CLI isn't installed


def _run_openclaw_doctor():
    """Run 'openclaw doctor --fix' to heal degraded channels (Telegram 409, WhatsApp disconnect).

    The daemon may run in a container where the openclaw CLI isn't installed
    (it's a host-side tool). If we've already discovered the CLI is missing
    on this process, skip silently instead of retrying and logging every
    cycle.
    """
    global _last_openclaw_doctor, _openclaw_cli_missing
    if _openclaw_cli_missing:
        return
    try:
        kwargs = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
        result = subprocess.run(
            ["openclaw", "doctor", "--fix"],
            capture_output=True, text=True, timeout=30, **kwargs,
        )
        _last_openclaw_doctor = time.time()
        if "error" in result.stdout.lower() or result.returncode != 0:
            logger.warning("[BRAIN] openclaw doctor reported issues: %s", result.stdout[-200:])
        else:
            logger.info("[BRAIN] openclaw doctor --fix ran OK")
    except FileNotFoundError:
        # CLI isn't installed here — log once, then quiet down.
        _openclaw_cli_missing = True
        logger.info("[BRAIN] openclaw CLI not on PATH — skipping periodic doctor runs")
    except Exception as e:
        logger.warning("[BRAIN] openclaw doctor failed: %s", e)


def _should_auto_restart(name: str) -> bool:
    """Whether ``restart_service(name)`` is a valid recovery path here.

    ``worker`` always qualifies — it's a sibling container in Docker and
    has a host PowerShell restart script otherwise. ``openclaw`` only
    qualifies on bare metal, because the brain-container path through
    ``restart_service`` would just emit a misleading "no container
    mapping for auto-restart" Telegram alert. The host-side
    ``_run_openclaw_doctor`` mechanism handles bare-metal recovery.
    """
    if name == "openclaw":
        return not IS_DOCKER
    return name == "worker"


async def monitor_services(pool) -> list:
    """Check all services, log to knowledge graph, alert on failures.

    Failure classification (2026-08-15 api-down investigation):

    * DEGRADED — the service answered and its health body says
      "degraded" (the worker 503s that state for load balancers; the
      JSON body is authoritative). Up-but-pressured: Discord notice on
      the transition, never auto-restart — bouncing a busy worker
      cancels in-flight pipeline work and *creates* the 40-90 s outage
      being alerted about.
    * DOWN — no usable response (refused / timeout / DNS / non-health
      HTTP error). Auto-restart waits for
      ``app_settings.brain_restart_consecutive_failures`` consecutive
      failed cycles (default 2), then fires every failing cycle
      thereafter. The critical page waits for
      ``app_settings.brain_service_down_page_consecutive_failures``
      consecutive failed cycles (default 2) too, then fires every failing
      cycle: a deploy restart is down for one probe at most, a real outage
      for two or more. ``1`` restores paging on the first failed cycle.
    """
    global _last_openclaw_doctor
    issues = []
    restart_after = await _setting_int(
        pool,
        "brain_restart_consecutive_failures",
        BRAIN_RESTART_CONSECUTIVE_FAILURES_DEFAULT,
    )
    boot_grace_s = await _setting_int(
        pool, "brain_boot_grace_seconds", BRAIN_BOOT_GRACE_SECONDS_DEFAULT,
    )
    page_after = max(1, await _setting_int(
        pool,
        "brain_service_down_page_consecutive_failures",
        BRAIN_SERVICE_DOWN_PAGE_CONSECUTIVE_FAILURES_DEFAULT,
    ))
    uptime_s = time.monotonic() - _DAEMON_STARTED_AT
    in_boot_grace = uptime_s < boot_grace_s
    for name, config in SERVICES.items():
        if config["type"] == "json_status":
            ok, code, detail = check_json_status(config["url"])
        else:
            ok, code, detail = check_http(config["url"])
        degraded = ok and detail == "degraded"
        kg_status = "degraded" if degraded else ("up" if ok else "down")

        # Store in knowledge graph. GUARDED (audit C2): this write must NOT be
        # able to suppress the outage page below. Previously an unguarded
        # failure here (e.g. a transient DB blip) would raise, abort
        # monitor_services before the `notify()` page, abort the whole cycle,
        # and leave the operator blind with only a Loki log line — silently
        # disabling outage detection. A KG-write hiccup is non-fatal; the alert
        # is what matters.
        try:
            await pool.execute("""
                INSERT INTO brain_knowledge (entity, attribute, value, confidence, source, tags)
                VALUES ($1, $2, $3, $4, 'brain_monitor', $5)
                ON CONFLICT (entity, attribute) DO UPDATE SET
                    value = EXCLUDED.value, updated_at = NOW()
            """, f"service.{name}", "status", kg_status, 1.0, ["monitoring"])
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "[BRAIN] brain_knowledge write for service.%s failed "
                "(continuing to alert): %s", name, exc,
            )

        if ok:
            _consecutive_down.pop(name, None)
            if degraded:
                # Up-but-pressured. Surface it (issues list + KG +
                # routine Discord notice on the transition) but never
                # auto-restart and never page Telegram — the service is
                # answering, and a restart would cancel the very work
                # that's causing the pressure.
                issues.append({"service": name, "code": code, "detail": detail,
                               "critical": config["critical"], "state": "degraded"})
                logger.warning(
                    "[BRAIN] Service %s is DEGRADED (up, not restarting): %s", name, detail,
                )
                if name not in _degraded_since:
                    _degraded_since[name] = time.time()
                    # To #ops. A bare send_discord() resolved the unset
                    # lab-logs webhook, so until 2026-09-25 every one of
                    # these notices was dropped (notify_discord_ops logs
                    # a WARNING when a notice reaches no one).
                    try:
                        await notify_discord_ops(
                            f"⚠️ Service {name} DEGRADED (up — auto-restart suppressed)",
                            pool=pool,
                        )
                    except Exception as exc:  # noqa: BLE001 — notice must not kill the loop
                        logger.warning("[BRAIN] degraded notice for %s failed: %s", name, exc)
            else:
                since = _degraded_since.pop(name, None)
                if since is not None:
                    mins = (time.time() - since) / 60
                    logger.info(
                        "[BRAIN] Service %s recovered from degraded after %.0f min", name, mins,
                    )
                    try:
                        await notify_discord_ops(
                            f"✅ Service {name} recovered from degraded after {mins:.0f} min",
                            pool=pool,
                        )
                    except Exception as exc:  # noqa: BLE001
                        logger.warning(
                            "[BRAIN] degraded-recovery notice for %s failed: %s", name, exc,
                        )
                logger.debug("[BRAIN] Service %s: OK", name)
            continue

        # Hard down — no usable response (refused / timeout / DNS /
        # non-health HTTP error). A degraded run that collapses into
        # down is a worsening, not a recovery, so drop the degraded
        # marker without the recovery notice.
        _degraded_since.pop(name, None)
        if in_boot_grace:
            # poindexter#963: a DOWN observed while the brain itself is still
            # booting is not counted toward auto-restart. It is still
            # recorded as an issue (the alert path below is unchanged), so a
            # real outage that spans the brain's boot is not hidden — only
            # the restart is withheld until the streak is measured by a
            # settled process.
            issues.append({"service": name, "code": code, "detail": detail,
                           "critical": config["critical"], "state": "down"})
            logger.warning(
                "[BRAIN] Service %s is DOWN during the brain's boot grace "
                "(%.0fs of %ds uptime): %s — not counted toward auto-restart",
                name, uptime_s, boot_grace_s, detail,
            )
            continue
        fails = _consecutive_down.get(name, 0) + 1
        _consecutive_down[name] = fails
        issues.append({"service": name, "code": code, "detail": detail,
                       "critical": config["critical"], "state": "down"})
        logger.warning("[BRAIN] Service %s is DOWN (%d consecutive): %s", name, fails, detail)

        # Auto-restart local services. Openclaw is host-side (no
        # container, host CLI not on the brain container's PATH), so
        # in Docker the restart_service helper would fall through to
        # the "no container mapping for auto-restart" notify() and
        # spam Telegram with a misleading "down" alert even on a
        # transient probe blip. The host-side `_run_openclaw_doctor`
        # mechanism (line ~1377) is the recovery path on bare metal.
        # Restart outcomes are logged/notified inside restart_service.
        if _should_auto_restart(name):
            if fails >= restart_after:
                await restart_service(name, pool=pool)
            else:
                logger.info(
                    "[BRAIN] %s down %d/%d consecutive cycle(s) — deferring auto-restart",
                    name, fails, restart_after,
                )
        elif name == "openclaw" and IS_DOCKER:
            logger.info(
                "[BRAIN] Openclaw probe failed but skipping restart "
                "(host-side service, no in-container recovery path)",
            )

        # Auto-triage: check alert_actions table before escalating. The page
        # waits for ``page_after`` consecutive failed cycles (see the
        # docstring): one failed probe is what a deploy restart looks like.
        if config["critical"] and fails < page_after:
            logger.info(
                "[BRAIN] %s down %d/%d consecutive cycle(s) — page deferred "
                "(a deploy restart answers again within one cycle)",
                name, fails, page_after,
            )
        elif config["critical"]:
            try:
                pattern = f"{name}_down" if name != "api" else "api_down"
                action = await pool.fetchrow(
                    "SELECT id, action_type, cooldown_minutes, last_triggered_at, consecutive_failures, escalate_after_failures "
                    "FROM alert_actions WHERE pattern = $1 AND enabled = true", pattern
                )
                if action:
                    # Check cooldown
                    in_cooldown = False
                    if action["last_triggered_at"]:
                        elapsed = (datetime.now(UTC) - action["last_triggered_at"]).total_seconds() / 60
                        in_cooldown = elapsed < action["cooldown_minutes"]

                    if not in_cooldown:
                        await pool.execute(
                            "UPDATE alert_actions SET last_triggered_at = NOW(), total_triggers = total_triggers + 1, "
                            "consecutive_failures = consecutive_failures + 1 WHERE id = $1", action["id"]
                        )
                        await pool.execute(
                            "INSERT INTO alert_log (alert_action_id, pattern, trigger_detail, action_taken, result) "
                            "VALUES ($1, $2, $3, $4, 'logged')",
                            action["id"], pattern, f"{name}: {detail}"[:500], action["action_type"]
                        )
                        failures = (action["consecutive_failures"] or 0) + 1
                        if failures >= action["escalate_after_failures"] and action["escalate_after_failures"] > 0:
                            await notify(f"🚨 {name} DOWN ({failures}x): {detail}", pool=pool)
                        else:
                            logger.info("[BRAIN] Alert '%s' logged (failure %d/%d before escalation)",
                                        pattern, failures, action["escalate_after_failures"])
                    else:
                        logger.debug("[BRAIN] Alert '%s' in cooldown", pattern)
                else:
                    await notify(f"ALERT: {name} is DOWN — {detail}", pool=pool)
            except Exception as alert_err:
                logger.warning("[BRAIN] Alert triage failed: %s — falling back to Telegram", alert_err, exc_info=True)
                await notify(f"ALERT: {name} is DOWN — {detail}", pool=pool)

    # Run openclaw doctor every 15 minutes to heal degraded channels
    # (Telegram 409 conflicts, WhatsApp disconnects) that appear "up" to HTTP checks
    if time.time() - _last_openclaw_doctor > 900:
        # Offloaded: `openclaw doctor --fix` is a blocking subprocess (30 s
        # timeout); running it inline would freeze the brain loop.
        await asyncio.to_thread(_run_openclaw_doctor)

    return issues


async def monitor_external_services(pool) -> list:
    """Check external service status pages, log to knowledge graph, alert on changes."""
    global _prev_external_status
    issues = []

    for name, config in EXTERNAL_SERVICES.items():
        if config["type"] == "statuspage":
            ok, indicator, description = check_statuspage(config["url"])
        elif config["type"] == "instatus":
            ok, indicator, description = check_instatus(config["url"])
        else:
            continue

        # Store in knowledge graph
        await pool.execute("""
            INSERT INTO brain_knowledge (entity, attribute, value, confidence, source, tags)
            VALUES ($1, $2, $3, $4, 'brain_monitor', $5)
            ON CONFLICT (entity, attribute) DO UPDATE SET
                value = EXCLUDED.value, updated_at = NOW()
        """, f"external.{name}", "status", f"{indicator}: {description}",
            1.0, ["monitoring", "external"])

        prev = _prev_external_status.get(name)
        _prev_external_status[name] = indicator

        if not ok:
            issues.append({"service": name, "indicator": indicator, "description": description})
            # Only Telegram alert on MAJOR outages (not minor/degraded — reduces spam)
            is_major = indicator in ("major", "critical", "major_outage")
            if prev != indicator:
                logger.warning("[BRAIN] External %s: %s — %s", name, indicator, description)
                if is_major:
                    await notify(f"🚨 {name.upper()} MAJOR OUTAGE: {description}", pool=pool)
                    _external_outage_paged.add(name)
        else:
            # The all-clear for an outage we paged. It's a notice, so it
            # goes to Discord #ops only, and it fires when the status page
            # is operational again however many steps it took to get there.
            if name in _external_outage_paged:
                _external_outage_paged.discard(name)
                logger.info("[BRAIN] External %s recovered: %s", name, description)
                await notify_discord_ops(
                    f"✅ {name.upper()} recovered: {description}", pool=pool,
                )
            logger.debug("[BRAIN] External %s: OK", name)

    return issues


async def _stamp_auto_cancelled(pool, task_ids: list) -> None:
    """Stamp ``pipeline_tasks.auto_cancelled_at`` for the given rows.

    GH-90 AC #4 + poindexter#366 phase 2: the sweeper used to write
    one row per cancellation into ``pipeline_events`` so the worker's
    metrics_exporter could COUNT them on Prometheus scrape (a raw
    in-memory counter would reset on brain restart). The signal now
    lives on ``pipeline_tasks.auto_cancelled_at`` directly — the
    worker reads ``COUNT(*) WHERE auto_cancelled_at IS NOT NULL`` for
    the same gauge, no separate event row.

    Idempotent: a re-stamp on the same task_ids leaves the original
    cancel timestamp in place (COALESCE) so a sweeper retry can't
    inflate the count.
    """
    if not task_ids:
        return
    await pool.execute(
        """
        UPDATE pipeline_tasks
           SET auto_cancelled_at = COALESCE(auto_cancelled_at, NOW())
         WHERE task_id = ANY($1::text[])
        """,
        [str(t) for t in task_ids],
    )


# Pipeline states auto_remediate has announced and that still hold (see
# _announce_pipeline_state). In memory: a brain restart forgets them, which
# costs at most one repeat notice per state that is still open.
_pipeline_states_announced: set[str] = set()


async def _announce_pipeline_state(state: str, note: str | None, *, pool) -> None:
    """Post a pipeline state to Discord #ops once when it starts, and forget
    it when it ends so the next episode is announced again.

    ``note`` is ``None`` on a cycle where the state does not hold. The
    states (idle, high failure rate) last for hours, and the old code
    re-posted them every 5-minute cycle: "pipeline idle" went to Telegram
    41 times in the 30 days to 2026-09-25. A notice that was not delivered
    is retried next cycle rather than marked announced.
    """
    if note is None:
        _pipeline_states_announced.discard(state)
        return
    if state in _pipeline_states_announced:
        return
    result = await notify_discord_ops(f"🔧 Auto-remediation: {note}", pool=pool)
    if result.get("ok"):
        _pipeline_states_announced.add(state)


async def auto_remediate(pool):
    """Detect and fix pipeline problems automatically. Runs every cycle.

    Its notices go to Discord #ops and never page. A cancelled stuck task
    is a self-heal that worked; an idle pipeline or a high failure rate is
    a heads-up, not an outage. The two states are announced once per
    episode (``_announce_pipeline_state``), not every cycle.
    """
    try:
        actions_taken = []
        # What gets posted: every cycle's cancellations (new rows each time),
        # plus the idle / failure-rate states via _announce_pipeline_state.
        notices: list[str] = []
        idle_note: str | None = None
        failure_note: str | None = None

        # 1. Auto-cancel tasks stuck in_progress beyond stale_task_timeout_minutes
        #    (default 180m + brain_auto_cancel_grace_minutes extra safety).
        #
        #    GH-90: the sweeper MUST guard on updated_at < NOW() - interval, not
        #    just started_at, or we race the worker. The worker heartbeats
        #    updated_at every worker_heartbeat_interval_seconds during long
        #    stages, so a fresh updated_at is proof the worker is actively
        #    processing the row and the sweeper must back off.
        stale_minutes = await _setting_int(pool, "stale_task_timeout_minutes", 180)
        grace_minutes = await _setting_int(pool, "brain_auto_cancel_grace_minutes", 10)
        cutoff_minutes = stale_minutes + grace_minutes
        # A task paused at a HITL approval gate (LangGraph interrupt(), #363)
        # keeps status='in_progress' while it waits — the graph is suspended
        # mid-execution, not moved to a distinct status — but it carries a
        # non-NULL awaiting_gate. Such a row is NOT stuck: it is legitimately
        # waiting for an operator to run `poindexter pipeline resume`. The
        # `awaiting_gate IS NULL` guard keeps the sweeper from reaping in-review
        # work; without it a whole seo_refresh batch (its gate ships ENABLED)
        # was auto-cancelled at the gate after 180m on 2026-06-13 before the
        # operator could approve. This mirrors the guard already in
        # TasksDatabase.sweep_stale_tasks (the Prefect reclaim path). Gate-paused
        # rows are intentionally exempt from this short stuck-worker reaper —
        # they're cheap (checkpointed, not running) and the operator gate is the
        # control; abandoned-gate cleanup, if ever needed, belongs in a separate
        # longer-horizon sweep, not here.
        stuck = await pool.fetch(f"""
            UPDATE pipeline_tasks SET status = 'failed',
                error_message = 'Auto-cancelled: stuck in_progress > {stale_minutes}m',
                updated_at = NOW()
            WHERE status = 'in_progress'
              AND awaiting_gate IS NULL
              AND updated_at < NOW() - INTERVAL '{cutoff_minutes} minutes'
              AND COALESCE(started_at, updated_at) < NOW() - INTERVAL '{cutoff_minutes} minutes'
            RETURNING task_id, topic
        """)  # nosec B608 - stale_minutes/cutoff_minutes are int-cast via _setting_int() (ValueError falls back to a hardcoded default), never raw text
        if stuck:
            topics = [r["topic"][:40] for r in stuck]
            task_ids = [r["task_id"] for r in stuck]
            cancelled = f"cancelled {len(stuck)} stuck task(s): {', '.join(topics)}"
            actions_taken.append(cancelled)
            notices.append(cancelled)
            # GH-90 AC #4: warn-level log with task_id + reason, one row per task,
            # so operators can grep/alert on individual IDs instead of a single
            # summary line. Also bump the Prometheus metric so the dashboard
            # surfaces the rate of sweeper cancellations over time.
            for _tid, _topic in zip(task_ids, topics, strict=False):
                logger.warning(
                    "[BRAIN][auto-cancel] task_id=%s topic=%r reason='stuck in_progress > %dm'",
                    _tid, _topic, stale_minutes,
                )
            try:
                await _stamp_auto_cancelled(pool, task_ids)
            except Exception as _metric_err:
                logger.warning(
                    "[BRAIN] auto_cancelled_at stamp failed (%s) -- the "
                    "sweeper-cancellation Prometheus gauge will undercount "
                    "this cycle", _metric_err,
                )

        # 2. Auto-expire awaiting_approval tasks older than 7 days
        # #198: auto-reject stale approval window tunable via app_settings.
        _approval_days = await _setting_int(
            pool, "brain_stale_approval_auto_reject_days", 7
        )
        expired = await pool.fetch(f"""
            UPDATE pipeline_tasks SET status = 'rejected',
                error_message = 'Auto-rejected: awaiting_approval > {_approval_days} days',
                updated_at = NOW()
            WHERE status = 'awaiting_approval'
              AND updated_at < NOW() - INTERVAL '{_approval_days} days'
            RETURNING task_id, topic
        """)  # nosec B608 - _approval_days is int-cast via _setting_int() (ValueError falls back to a hardcoded default), never raw text
        if expired:
            topics = [r["topic"][:40] for r in expired]
            actions_taken.append(f"auto-rejected {len(expired)} stale approval(s): {', '.join(topics)}")

        # 3. Detect and alert on pipeline stall (no new tasks in 48h + no pending tasks)
        row = await pool.fetchrow("""
            SELECT
                (SELECT COUNT(*) FROM pipeline_tasks_view WHERE status = 'pending') as pending,
                (SELECT COUNT(*) FROM pipeline_tasks_view WHERE status = 'in_progress') as active,
                (SELECT MAX(created_at) FROM pipeline_tasks_view) as last_task
        """)
        if row:
            pending = row["pending"] or 0
            active = row["active"] or 0
            last_task = row["last_task"]
            if pending == 0 and active == 0 and last_task:
                from datetime import datetime
                if last_task.tzinfo is None:
                    last_task = last_task.replace(tzinfo=UTC)
                hours_idle = (datetime.now(UTC) - last_task).total_seconds() / 3600
                if hours_idle > 48:
                    idle_note = f"pipeline idle {hours_idle:.0f}h — no pending/active tasks"
                    actions_taken.append(idle_note)
                    # Store in knowledge graph for trend tracking
                    await pool.execute("""
                        INSERT INTO brain_knowledge (entity, attribute, value, confidence, source, tags)
                        VALUES ('pipeline', 'idle_alert', $1, 0.8, 'auto_remediate', $2)
                        ON CONFLICT (entity, attribute) DO UPDATE SET value = EXCLUDED.value, updated_at = NOW()
                    """, f"{hours_idle:.0f}h idle", ["pipeline", "alert"])

        # 4. Detect failed task ratio spike and alert (#198 tunable window)
        _fail_win_h = await _setting_int(pool, "brain_failure_rate_window_hours", 24)
        row = await pool.fetchrow(f"""
            SELECT
                (SELECT COUNT(*) FROM pipeline_tasks_view
                 WHERE status = 'failed' AND updated_at > NOW() - INTERVAL '{_fail_win_h} hours') as recent_fails,
                (SELECT COUNT(*) FROM pipeline_tasks_view
                 WHERE updated_at > NOW() - INTERVAL '{_fail_win_h} hours') as recent_total
        """)  # nosec B608 - _fail_win_h is int-cast via _setting_int() (ValueError falls back to a hardcoded default), never raw text
        if row and row["recent_total"] and row["recent_total"] > 0:
            fail_rate = row["recent_fails"] / row["recent_total"]
            if fail_rate > 0.5 and row["recent_fails"] >= 3:
                failure_note = (
                    f"high failure rate: {row['recent_fails']}/{row['recent_total']} "
                    f"({fail_rate:.0%}) in {_fail_win_h}h"
                )
                actions_taken.append(failure_note)

        if actions_taken:
            logger.info("[BRAIN] Auto-remediation: %s", "; ".join(actions_taken))
        # Chosen by kind, not by matching words in the action text: that
        # text embeds task topics, so a stale approval whose topic said
        # "idle" or "cancelled" was posted too. Stale-approval
        # auto-rejects are logged, not posted, as before.
        for notice in notices:
            await notify_discord_ops(f"🔧 Auto-remediation: {notice}", pool=pool)
        await _announce_pipeline_state("pipeline_idle", idle_note, pool=pool)
        await _announce_pipeline_state("high_failure_rate", failure_note, pool=pool)

    except Exception as e:
        logger.error("[BRAIN] Auto-remediation failed: %s", e, exc_info=True)


async def generate_daily_digest(pool):
    """Send an operator digest on a tunable cadence.

    The operator can choose a shorter cadence via
    ``brain_digest_window_hours`` (default 6). When the window is
    24 hours or longer the digest is gated to the 13:00-14:00 UTC
    morning window to preserve the existing daily-summary behaviour.
    """
    try:
        row = await pool.fetchrow("""
            SELECT value FROM brain_knowledge
            WHERE entity = 'digest' AND attribute = 'last_sent'
        """)
        from datetime import datetime
        now = datetime.now(UTC)
        _digest_h = await _setting_int(pool, "brain_digest_window_hours", 6)

        if row:
            last_sent = row["value"]
            try:
                last_sent_dt = datetime.fromisoformat(last_sent)
                if _digest_h >= 24:
                    # Preserve the daily morning digest semantics when the
                    # operator chooses a daily or longer cadence.
                    if last_sent_dt.date() == now.date():
                        return
                    if not (13 <= now.hour < 14):
                        return
                else:
                    if (now - last_sent_dt).total_seconds() < _digest_h * 3600:
                        return
            except Exception as exc:
                logger.warning(
                    "[BRAIN] digest last-sent timestamp malformed (%r): %s: %s — will resend",
                    last_sent, type(exc).__name__, exc,
                )

        if _digest_h >= 24 and not (13 <= now.hour < 14):
            return

        stats = await pool.fetchrow(f"""
            SELECT
                (SELECT COUNT(*) FROM posts WHERE status = 'published') as total_posts,
                (SELECT COUNT(*) FROM pipeline_tasks_view WHERE status = 'awaiting_approval') as approval_queue,
                (SELECT COUNT(*) FROM pipeline_tasks_view WHERE status = 'pending') as pending,
                (SELECT COUNT(*) FROM pipeline_tasks_view WHERE status = 'failed'
                    AND updated_at > NOW() - INTERVAL '{_digest_h} hours') as failed_24h,
                (SELECT COUNT(*) FROM posts WHERE status = 'published'
                    AND published_at > NOW() - INTERVAL '{_digest_h} hours') as published_24h,
                (SELECT COUNT(*) FROM page_views_human WHERE created_at >= date_trunc('day', NOW())) as views_today,
                (SELECT COALESCE(SUM(cost_usd), 0) FROM cost_logs
                    WHERE COALESCE(cost_type, 'inference') NOT LIKE 'electricity%'
                    AND created_at >= date_trunc('month', NOW())) as month_api_spend,
                (SELECT COALESCE(SUM(cost_usd), 0) FROM cost_logs
                    WHERE cost_type LIKE 'electricity%'
                    AND created_at >= date_trunc('month', NOW())) as month_electricity
        """)  # nosec B608 - _digest_h is int-cast via _setting_int() (ValueError falls back to a hardcoded default), never raw text
        if not stats:
            return

        msg = (
            f"📊 Operator Digest ({now.strftime('%b %d')})\n"
            f"Posts: {stats['total_posts']} published, {stats['published_24h']} new in the last {_digest_h}h\n"
            f"Pipeline: {stats['pending']} pending, {stats['approval_queue']} awaiting approval, {stats['failed_24h']} failed in the last {_digest_h}h\n"
            f"Traffic: {stats['views_today']} views today\n"
            f"This month: ${float(stats['month_api_spend']):.2f} on AI services, "
            f"${float(stats['month_electricity']):.2f} on electricity"
        )
        await send_telegram(msg, pool=pool)
        await send_discord(msg, pool=pool)  # #lab-logs channel

        await pool.execute("""
            INSERT INTO brain_knowledge (entity, attribute, value, confidence, source)
            VALUES ('digest', 'last_sent', $1, 1.0, 'brain_daemon')
            ON CONFLICT (entity, attribute) DO UPDATE SET value = EXCLUDED.value, updated_at = NOW()
        """, now.isoformat())

        logger.info("[BRAIN] Operator digest sent")

    except Exception as e:
        logger.error("[BRAIN] Operator digest failed: %s", e, exc_info=True)


async def self_maintain(pool):
    """Expire stale knowledge, clean old queue items."""
    try:
        # Expire old facts
        result = await pool.execute(
            "DELETE FROM brain_knowledge WHERE expires_at IS NOT NULL AND expires_at < NOW()"
        )
        expired = int(result.split()[-1]) if result else 0

        # brain_queue table was dropped in migration 0080 (2026-04-21).
        # Removed the DELETE that referenced it — was raising UndefinedTable
        # every cycle and getting logged as "[BRAIN] Maintenance failed".

        if expired:
            logger.info("[BRAIN] Maintenance: expired %d facts", expired)
    except Exception as e:
        logger.error("[BRAIN] Maintenance failed: %s", e, exc_info=True)


async def update_system_metrics(pool):
    """Pull current system metrics into knowledge graph."""
    try:
        # Post count
        row = await pool.fetchrow("SELECT COUNT(*) as c FROM posts WHERE status = 'published'")
        if row:
            await pool.execute("""
                INSERT INTO brain_knowledge (entity, attribute, value, confidence, source)
                VALUES ('system', 'posts_count', $1, 1.0, 'brain_daemon')
                ON CONFLICT (entity, attribute) DO UPDATE SET value = EXCLUDED.value, updated_at = NOW()
            """, str(row["c"]))

        # Task counts
        rows = await pool.fetch("SELECT status, COUNT(*) as c FROM pipeline_tasks_view GROUP BY status")
        for r in rows:
            await pool.execute("""
                INSERT INTO brain_knowledge (entity, attribute, value, confidence, source)
                VALUES ('pipeline', $1, $2, 1.0, 'brain_daemon')
                ON CONFLICT (entity, attribute) DO UPDATE SET value = EXCLUDED.value, updated_at = NOW()
            """, f"tasks_{r['status']}", str(r["c"]))

        # Page views today
        row = await pool.fetchrow("SELECT COUNT(*) as c FROM page_views WHERE created_at >= date_trunc('day', NOW())")
        if row:
            await pool.execute("""
                INSERT INTO brain_knowledge (entity, attribute, value, confidence, source)
                VALUES ('traffic', 'views_today', $1, 1.0, 'brain_daemon')
                ON CONFLICT (entity, attribute) DO UPDATE SET value = EXCLUDED.value, updated_at = NOW()
            """, str(row["c"]))

    except Exception as e:
        logger.error("[BRAIN] Metrics update failed: %s", e, exc_info=True)


async def log_electricity_cost(pool):
    """Log electricity cost for this 5-minute cycle based on real power data or estimates."""
    try:
        # Real wall power, in priority order (see brain/psu_power.py):
        #   1. Shelly outlet meter (psu_total_power_watts) — primary, true wall power
        #   2. always-on iCUE CSV tap — fallback when the meter reading is absent
        #   3. system software estimate (CPU+GPU+overhead)
        #   4. static 150W floor
        psu_watts = None
        estimate_watts = None
        exporter_url = "http://host.docker.internal:9835/metrics" if IS_DOCKER else "http://localhost:9835/metrics"
        try:
            resp = urllib.request.urlopen(exporter_url, timeout=3)
            body = resp.read().decode()
            for line in body.split("\n"):
                if line.startswith("psu_total_power_watts"):
                    psu_watts = float(line.split()[-1])
                elif line.startswith("system_total_power_estimate_watts"):
                    estimate_watts = float(line.split()[-1])
        except Exception as exc:
            # silent-ok: exporter-unreachable is an expected transient (host
            # reboots); the iCUE / software-estimate fallback below covers it,
            # and a sustained outage still surfaces via the power_source label
            # on the cost row. poindexter#455.
            logger.debug(
                "[BRAIN] PSU exporter unreachable (%s: %s) — trying iCUE "
                "fallback / software estimate this cycle",
                type(exc).__name__, exc,
            )

        # Only hit the DB for the iCUE fallback when the meter didn't give us a
        # real reading — keeps the steady-state cycle query-free.
        icue_watts = None
        if not psu_watts:
            # 90 min default: the iCUE tap is ingested by the hourly
            # run_taps job, so sensor_samples is up to ~60 min old between
            # ingests (not the few minutes a naive read would assume).
            icue_max_age = await _setting_int(
                pool, "psu_icue_fallback_max_age_minutes", 90
            )
            icue_watts = await fetch_icue_psu_watts(pool, icue_max_age)

        watts, power_source = select_power_source(
            psu_watts, icue_watts, estimate_watts
        )

        # Load electricity rate from DB, fallback to default
        rate_per_kwh = 0.29  # $/kWh default
        try:
            row = await pool.fetchrow(
                "SELECT value FROM app_settings WHERE key = 'electricity_rate_kwh'"
            )
            if row:
                rate_per_kwh = float(row["value"])
        except Exception as exc:
            # poindexter#455 — used to be silent. If the operator pinned
            # a non-default electricity rate, a DB blip would silently
            # fall back to the compiled default and the cost dashboard
            # would silently underreport / overreport the per-cycle cost.
            logger.warning(
                "[BRAIN] electricity_rate_kwh read failed (%s: %s) — using "
                "compiled default $%.4f/kWh for this cycle",
                type(exc).__name__, exc, rate_per_kwh,
            )

        # Calculate cost for this 5-minute interval
        hours = CYCLE_SECONDS / 3600.0
        kwh = (watts / 1000.0) * hours
        cost_usd = kwh * rate_per_kwh

        # Determine if system is actively generating (check for in_progress tasks)
        active_row = await pool.fetchrow(
            "SELECT COUNT(*) as c FROM pipeline_tasks_view WHERE status = 'in_progress'"
        )
        is_generating = (active_row["c"] or 0) > 0
        cost_type = "electricity_active" if is_generating else "electricity_idle"
        phase = "generation" if is_generating else "idle"

        await pool.execute("""
            INSERT INTO cost_logs (
                task_id, phase, model, provider, cost_usd,
                input_tokens, output_tokens, total_tokens,
                duration_ms, success, cost_type, created_at, updated_at
            ) VALUES (
                NULL, $1, 'system', 'electricity', $2,
                0, 0, 0, $3, true, $4, NOW(), NOW()
            )
        """, phase, cost_usd, int(CYCLE_SECONDS * 1000), cost_type)

        logger.debug("[BRAIN] Electricity: %.0fW (%s), %.4f kWh, $%.6f (%s)",
                     watts, power_source, kwh, cost_usd, cost_type)

        # PSU sensor watchdog — graduated, flap-suppressed alerting on
        # power-source changes. primary (Shelly meter) -> fallback (iCUE) is a
        # Discord heads-up; losing both real sources to the estimate/floor pages
        # Telegram, but only after the degraded state persists
        # `psu_watchdog_degraded_cycles_before_page` consecutive cycles (a
        # momentary exporter-scrape miss self-heals silently). See psu_power.
        try:
            prev = await pool.fetchrow(
                "SELECT value FROM brain_knowledge WHERE entity = 'psu_watchdog' AND attribute = 'last_source'"
            )
            prev_source = prev["value"] if prev else None

            # Durable consecutive-degraded counter that drives the debounce.
            streak_row = await pool.fetchrow(
                "SELECT value FROM brain_knowledge WHERE entity = 'psu_watchdog' AND attribute = 'degraded_streak'"
            )
            try:
                degraded_streak = (
                    int(streak_row["value"])
                    if streak_row and streak_row["value"] is not None
                    else 0
                )
            except (ValueError, TypeError):
                degraded_streak = 0
            cycles_before_page = await _setting_int(
                pool, "psu_watchdog_degraded_cycles_before_page", 3
            )

            notes, new_streak = psu_watchdog_transition(
                prev_source, power_source, watts,
                degraded_streak=degraded_streak,
                degraded_cycles_before_page=cycles_before_page,
            )
            for _note in notes:
                if _note["severity"] == "critical":
                    await notify(_note["message"], pool=pool)  # Telegram + Discord
                else:
                    # Discord #ops heads-up. Until 2026-09-25 this was a bare
                    # send_discord() that resolved the unset lab-logs webhook.
                    await notify_discord_ops(_note["message"], pool=pool)

            await pool.execute("""
                INSERT INTO brain_knowledge (entity, attribute, value, confidence, source)
                VALUES ('psu_watchdog', 'last_source', $1, 1.0, 'brain_daemon')
                ON CONFLICT (entity, attribute) DO UPDATE SET value = EXCLUDED.value, updated_at = NOW()
            """, power_source)
            await pool.execute("""
                INSERT INTO brain_knowledge (entity, attribute, value, confidence, source)
                VALUES ('psu_watchdog', 'degraded_streak', $1, 1.0, 'brain_daemon')
                ON CONFLICT (entity, attribute) DO UPDATE SET value = EXCLUDED.value, updated_at = NOW()
            """, str(new_streak))
        except Exception as exc:
            # poindexter#455 — the watchdog's state-transition
            # Telegram/Discord notifications above already fired; this is
            # the DB write that powers the NEXT-cycle comparison. A failure
            # here means the next cycle sees prev_source=None and may
            # re-fire the same "PSU dropped" alert — operator-facing spam,
            # so warn rather than swallow it below the prod log level.
            logger.warning(
                "[BRAIN] psu_watchdog brain_knowledge write failed "
                "(%s: %s) — next cycle may re-notify",
                type(exc).__name__, exc,
            )

    except Exception as e:
        logger.error("[BRAIN] Electricity cost logging failed: %s", e, exc_info=True)


async def _maybe_sync_grafana_alerts(pool) -> None:
    """GH-28: Push DB alert_rules to Grafana every N cycles.

    N = grafana_alert_sync_interval_cycles (default 3 = 15 min). Cadence
    is tracked via ``_alert_sync_cycle_counter`` so a slow Grafana never
    stalls the main brain cycle — the worst-case outcome is one WARNING
    log per sync attempt.

    Swallows all exceptions: the sync loop must never crash the brain.
    """
    global _alert_sync_cycle_counter
    interval = await _setting_int(pool, "grafana_alert_sync_interval_cycles", 3)
    if interval <= 0:
        return
    _alert_sync_cycle_counter += 1
    if _alert_sync_cycle_counter < interval:
        return
    _alert_sync_cycle_counter = 0
    try:
        await sync_alert_rules(pool)
    except Exception as e:
        logger.warning("[BRAIN] Grafana alert sync failed: %s", e, exc_info=True)


async def _record_operator_paged(pool, payload: dict, detail: str) -> None:
    """Best-effort write of an ``operator_paged`` row to ``audit_log``.

    Called from the ``set_notify_audit_sink`` shim wired in ``main()``.
    Failures are swallowed — the operator has already been paged via
    Telegram/Discord by the time this runs, so audit-recording is purely
    observability. The silent-alerter watchdog reads these to confirm
    the alerting plane delivered.
    """
    try:
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO audit_log (event_type, source, severity, details)
                VALUES ($1, $2, $3, $4::jsonb)
                """,
                "operator_paged",
                payload.get("source") or "brain",
                payload.get("severity") or "warning",
                json.dumps({
                    "title": payload.get("title"),
                    "detail_excerpt": (detail or "")[:500],
                    "channels": payload.get("channels") or {},
                }),
            )
    except Exception as e:  # noqa: BLE001
        logger.warning(
            "[brain_daemon] operator_paged audit insert failed: %s -- the "
            "silent-alerter watchdog reads these rows to confirm delivery",
            e,
        )


async def write_cycle_heartbeat(
    pool,
    *,
    probes_run: int = 0,
    probes_failed: int = 0,
    internal_issues: int = 0,
    external_issues: int = 0,
    probe_status: dict | None = None,
    kind: str = "liveness",
) -> None:
    """Write a ``brain.cycle_heartbeat`` audit_log row — the freshness source
    for the Prometheus ``BrainDeliveryDeadMansSwitch``.

    Defaults to ``kind="liveness"`` because a bare call carries no probe stats —
    ``run_cycle`` passes ``kind="cycle"`` with the real counts.

    Two callers keep that row fresh:
      * ``run_cycle`` at cycle end, with full probe stats (``kind="cycle"``).
      * ``heartbeat_loop`` on its own short cadence (``kind="liveness"``), so a
        hung or repeatedly-cancelled cycle can't starve the switch while the
        loop is alive and recovering. A genuine total freeze stops BOTH writers,
        so the switch still fires correctly.

    Best-effort: a failed write is logged and swallowed — the caller may be the
    very loop responsible for keeping the switch fresh, so it must keep ticking.
    """
    try:
        await pool.execute(
            """
            INSERT INTO audit_log (event_type, source, details, severity)
            VALUES ($1, $2, $3::jsonb, $4)
            """,
            "brain.cycle_heartbeat",
            "brain.brain_daemon",
            json.dumps({
                "probes_run": probes_run,
                "probes_failed": probes_failed,
                "internal_issues": internal_issues,
                "external_issues": external_issues,
                "probe_status": probe_status or {},
                "heartbeat_kind": kind,
                "cycle_completed_at": datetime.now(UTC).isoformat(),
            }),
            "info",
        )
    except Exception as heartbeat_exc:  # noqa: BLE001 — defensive
        logger.warning(
            "[BRAIN] cycle heartbeat audit_log write failed: %s -- "
            "dead-probe detection relies on this row's freshness",
            heartbeat_exc,
        )


async def heartbeat_loop(
    pool,
    shutdown_event,
    *,
    interval: float,
    hang_dump_seconds: float,
    touch_file=None,
) -> None:
    """Independent liveness heartbeat — the resilience half of the 2026-06-29
    fix.

    Writes a ``brain.cycle_heartbeat`` row (and touches the file heartbeat) every
    ``interval`` seconds REGARDLESS of cycle progress, so a hung or repeatedly-
    cancelled monitoring cycle can no longer starve the Prometheus dead-man's
    switch (or the Docker healthcheck) into a false "brain is down." The switch
    now measures the right thing — "is the daemon's event loop alive?" — not
    "did the last full cycle finish?" A genuine total freeze stops this loop too,
    so both signals still fire on a real outage.

    Re-arms the faulthandler hang watchdog each tick BEFORE the DB write (so a
    wedged-DB write is itself covered); a tick that stalls past
    ``hang_dump_seconds`` means the loop itself froze, and faulthandler's
    separate thread dumps the stuck frame.
    """
    logger.info(
        "[BRAIN] Liveness heartbeat loop started (interval=%ds, hang_dump=%ds)",
        interval, hang_dump_seconds,
    )
    while not shutdown_event.is_set():
        # Arm FIRST — before the DB write — so even a wedged write is covered.
        _arm_hang_watchdog(hang_dump_seconds)
        if touch_file is not None:
            try:
                touch_file()
            except Exception:  # noqa: BLE001  # silent-ok: file heartbeat is best-effort; the audit-log write below is the real liveness signal
                logger.debug("[BRAIN] heartbeat file touch failed", exc_info=True)
        await write_cycle_heartbeat(pool, kind="liveness")
        try:
            await asyncio.wait_for(shutdown_event.wait(), timeout=interval)
        except TimeoutError:
            # silent-ok: normal interval tick — loop round and refresh again.
            pass
    _disarm_hang_watchdog()
    logger.info("[BRAIN] Liveness heartbeat loop stopping")


async def alert_dispatch_loop(pool, shutdown_event):
    """Background task: poll alert_events for undispatched rows.

    Runs independently of the 5-min ``run_cycle`` so a slow Telegram
    or Discord round-trip never delays the main monitoring loop.
    Cadence is ``ALERT_DISPATCH_INTERVAL_SECONDS`` (30s by default).

    Best-effort: any exception in a single poll is logged and the loop
    continues. ``poll_and_dispatch`` already swallows per-row errors and
    marks the rows with their dispatch_result; this wrapper only has
    to handle wholesale failures (DB pool death, etc.).
    """
    if not _HAS_ALERT_DISPATCHER:
        logger.info(
            "[BRAIN] Alert dispatcher unavailable — alert_events rows "
            "will accumulate undispatched. Check brain image build."
        )
        return

    logger.info(
        "[BRAIN] Alert dispatcher loop started (interval=%ds)",
        ALERT_DISPATCH_INTERVAL_SECONDS,
    )
    while not shutdown_event.is_set():
        try:
            await _poll_alert_events(pool)
        except Exception as e:
            logger.warning(
                "[BRAIN] alert_dispatcher poll failed: %s", e, exc_info=True,
            )

        try:
            await asyncio.wait_for(
                shutdown_event.wait(),
                timeout=ALERT_DISPATCH_INTERVAL_SECONDS,
            )
        except TimeoutError:
            # silent-ok: normal interval tick — the wait timed out with no
            # shutdown signal, so loop round and poll again.
            pass

    logger.info("[BRAIN] Alert dispatcher loop stopping")


async def service_restart_loop(pool, shutdown_event):
    """Background task: poll service_restart_requests for pending rows.

    Runs independently of the 5-min ``run_cycle`` so an operator clicking
    Restart in the console isn't stuck waiting on the main cycle. Cadence is
    ``SERVICE_RESTART_POLL_INTERVAL_SECONDS`` (10s by default). See
    ``brain/service_restart.py`` (poindexter#909).

    Best-effort: any exception in a single poll is logged and the loop
    continues. ``poll_and_execute_restart_requests`` already handles
    per-row failures; this wrapper only has to handle wholesale failures
    (DB pool death, etc.).
    """
    if not _HAS_SERVICE_RESTART:
        logger.info(
            "[BRAIN] Service-restart poller unavailable — restart requests "
            "will accumulate unclaimed. Check brain image build."
        )
        return

    logger.info(
        "[BRAIN] Service-restart loop started (interval=%ds)",
        SERVICE_RESTART_POLL_INTERVAL_SECONDS,
    )
    while not shutdown_event.is_set():
        try:
            await _poll_service_restarts(pool)
        except Exception as e:
            logger.warning(
                "[BRAIN] service_restart poll failed: %s", e, exc_info=True,
            )

        try:
            await asyncio.wait_for(
                shutdown_event.wait(),
                timeout=SERVICE_RESTART_POLL_INTERVAL_SECONDS,
            )
        except TimeoutError:
            # silent-ok: normal interval tick — the wait timed out with no
            # shutdown signal, so loop round and poll again.
            pass

    logger.info("[BRAIN] Service-restart loop stopping")


async def run_cycle(pool):
    """One full brain cycle: monitor → process → maintain → update."""
    cycle_stage.set_stage("cycle_start")
    logger.info("[BRAIN] === Cycle start ===")

    # Refresh the operator-page cooldown window from app_settings so the
    # notifier's repeat-suppression gate (brain/operator_notifier.py) stays
    # operator-tunable without a redeploy. 0 disables the gate.
    try:
        from poindexter.brain.operator_notifier import set_page_cooldown_seconds
        raw = await _read_app_setting(pool, "operator_page_cooldown_minutes", "30")
        set_page_cooldown_seconds(int(float(raw)) * 60)
    except Exception as exc:  # noqa: BLE001 — cooldown refresh must never kill the cycle
        logger.warning("[BRAIN] page-cooldown refresh failed: %s", exc)

    # GUARDED (audit C2): a wholesale failure in either monitor must not abort
    # the rest of the cycle (probes, heartbeat, self-maintain). Each already
    # alerts internally; here we keep the cycle alive so one monitor's bad day
    # doesn't take the others' detection down with it.
    try:
        cycle_stage.set_stage("monitor_services")
        issues = await monitor_services(pool)
    except Exception as exc:
        logger.error("[BRAIN] monitor_services failed: %s", exc, exc_info=True)
        issues = []
    try:
        cycle_stage.set_stage("monitor_external_services")
        ext_issues = await monitor_external_services(pool)
    except Exception as exc:
        logger.error("[BRAIN] monitor_external_services failed: %s", exc, exc_info=True)
        ext_issues = []
    cycle_stage.set_stage("auto_remediate")
    await auto_remediate(pool)
    cycle_stage.set_stage("self_maintain")
    await self_maintain(pool)
    cycle_stage.set_stage("update_system_metrics")
    await update_system_metrics(pool)
    cycle_stage.set_stage("log_electricity_cost")
    await log_electricity_cost(pool)
    cycle_stage.set_stage("generate_daily_digest")
    await generate_daily_digest(pool)
    cycle_stage.set_stage("maybe_sync_grafana_alerts")
    await _maybe_sync_grafana_alerts(pool)

    # Health probes — exercise services with real inputs (each on its own schedule)
    cycle_stage.set_stage("run_health_probes")
    # notify pages the failure or crash of a probe classified
    # critical/error, and a self-heal that failed; info_fn carries a
    # probe's recovery, a self-heal that worked, and the failure or crash
    # of a probe classified warning/info (the default; see
    # poindexter.brain.probe_severity) as a Discord notice.
    probe_results = await run_health_probes(
        pool, notify_fn=notify, info_fn=notify_discord_ops,
    )

    # Business probes — operator-level monitoring (Glad Labs private, #215)
    if _HAS_BUSINESS_PROBES:
        try:
            cycle_stage.set_stage("run_business_probes")
            biz_results = await run_business_probes(
                pool, notify_fn=notify, info_fn=notify_discord_ops,
            )
            probe_results.update(biz_results)
        except Exception as e:
            logger.warning("[BRAIN] Business probes failed: %s", e)

    # Post-performance probe — broken/fading/performing traffic signals (#520/#672).
    # Internally gated to its own interval (default 24h); ok to call every cycle.
    if _HAS_POST_PERFORMANCE_PROBE:
        try:
            cycle_stage.set_stage("probe_post_performance")
            pp_result = await probe_post_performance(
                pool, notify_fn=notify, info_fn=notify_discord_ops,
            )
            probe_results["post_performance"] = pp_result
        except Exception as e:
            logger.warning("[BRAIN] post_performance_probe failed: %s", e)

    # Operator URL/IP drift probe (#214). Internally gated to ~15 min so it
    # doesn't run every 5-min cycle. Returns None when the gate skips, a
    # summary dict on real runs.
    if _HAS_OPERATOR_URL_PROBE:
        try:
            cycle_stage.set_stage("maybe_run_operator_url_probe")
            url_summary = await maybe_run_operator_url_probe(pool, notify_fn=None)
            if url_summary is not None:
                probe_results["operator_url_probe"] = {
                    "ok": (
                        url_summary.get("url_failures", 0) == 0
                        and url_summary.get("tailscale_drift_count", 0) == 0
                    ),
                    "detail": (
                        f"{url_summary.get('url_failures', 0)} URL failures, "
                        f"{url_summary.get('tailscale_drift_count', 0)} drifted device(s)"
                    ),
                    "summary": url_summary,
                }
        except Exception as e:
            logger.warning("[BRAIN] operator_url_probe failed: %s", e)

    # Migration drift probe (#228). Runs every cycle (5-min); detects drift
    # via worker /api/health migrations block and optionally auto-restarts
    # the worker when migration_drift_auto_recover_enabled=true.
    if _HAS_MIGRATION_DRIFT_PROBE:
        try:
            cycle_stage.set_stage("run_migration_drift_probe")
            md_summary = await run_migration_drift_probe(pool)
            probe_results["migration_drift"] = {
                "ok": bool(md_summary.get("ok", False)),
                "detail": md_summary.get("detail", ""),
                "summary": md_summary,
            }
        except Exception as e:
            logger.warning("[BRAIN] migration_drift probe failed: %s", e)

    # Compose-spec drift probe (#213). Runs every cycle (5-min); compares
    # docker-compose.local.yml against `docker inspect` for each service
    # to catch the "compose was edited but the container was never
    # recreated" failure mode. Optionally auto-recreates drifted services
    # when compose_drift_auto_recover_enabled=true.
    if _HAS_COMPOSE_DRIFT_PROBE:
        try:
            cycle_stage.set_stage("run_compose_drift_probe")
            cd_summary = await run_compose_drift_probe(pool)
            probe_results["compose_drift"] = {
                "ok": bool(cd_summary.get("ok", False)),
                "detail": cd_summary.get("detail", ""),
                "summary": cd_summary,
            }
        except Exception as e:
            logger.warning("[BRAIN] compose_drift probe failed: %s", e)

    # Backup watcher (#388). Stats the in-stack backup bind-mount each
    # cycle, kicks the backup containers when dumps go stale, and writes
    # a status='resolved' alert_events row when freshness recovers.
    # Disabled gracefully via app_settings.backup_watcher_enabled=false.
    if _HAS_BACKUP_WATCHER:
        try:
            bw_summary = await run_backup_watcher_probe(pool)
            probe_results["backup_watcher"] = {
                "ok": bool(bw_summary.get("ok", False)),
                "detail": bw_summary.get("detail", ""),
                "summary": bw_summary,
            }
        except Exception as e:
            logger.warning("[BRAIN] backup_watcher probe failed: %s", e)

    # SMART monitor (#387). Polls smartctl per drive, parses for
    # warning/critical attributes, and writes alert_events rows on
    # regression. Degrades gracefully when smartctl isn't installed
    # (one-time notify, status='skipped' on subsequent cycles). Per-
    # (drive, attribute) dedup window prevents re-fires for the
    # lifetime of a bad sector.
    if _HAS_SMART_MONITOR:
        try:
            sm_summary = await run_smart_monitor_probe(pool)
            probe_results["smart_monitor"] = {
                "ok": bool(sm_summary.get("ok", False)),
                "detail": sm_summary.get("detail", ""),
                "summary": sm_summary,
            }
        except Exception as e:
            logger.warning("[BRAIN] smart_monitor probe failed: %s", e)

    # Restore-test probe (#441). Daily-gated: ~99.7% of cycles are a no-op
    # timestamp check; once/day it pg_restores the latest dump into a
    # throwaway pgvector container, re-runs the migration runner, and
    # asserts critical tables survived. The heavy run adds ~1-3 min to that
    # one cycle — within tolerance (backup_watcher's retries cost more).
    if _HAS_RESTORE_TEST_PROBE:
        try:
            rt_summary = await run_restore_test_probe(pool)
            probe_results["restore_test"] = {
                "ok": bool(rt_summary.get("ok", False)),
                "detail": rt_summary.get("detail", ""),
                "summary": rt_summary,
            }
        except Exception as e:
            logger.warning("[BRAIN] restore_test probe failed: %s", e)

    # Offsite-backup watch (#386). Reads the audit_log heartbeat each cycle;
    # on staleness `docker restart`s the backup-offsite runner, and after
    # max_retries emits a firing offsite_backup_stale alert. Creds-free —
    # never touches the restic password. Disabled via
    # app_settings.offsite_backup_watch_enabled=false.
    if _HAS_OFFSITE_BACKUP_WATCH:
        try:
            ow_summary = await run_offsite_backup_watch_probe(pool)
            probe_results["offsite_backup_watch"] = {
                "ok": bool(ow_summary.get("ok", False)),
                "detail": ow_summary.get("detail", ""),
                "summary": ow_summary,
            }
        except Exception as e:
            logger.warning("[BRAIN] offsite_backup_watch probe failed: %s", e)

    # Auto-embed liveness watch. Reads the audit_log heartbeat
    # (auto_embed_succeeded) each cycle; on staleness `docker restart`s the
    # wedged embedder sidecar, and after max_retries emits a warning-level
    # auto_embed_stale alert. Creds-free — never runs Ollama or touches the
    # embeddings table. Disabled via app_settings.auto_embed_watch_enabled=false.
    if _HAS_AUTO_EMBED_WATCH:
        try:
            ae_summary = await run_auto_embed_watch_probe(pool)
            probe_results["auto_embed_watch"] = {
                "ok": bool(ae_summary.get("ok", False)),
                "detail": ae_summary.get("detail", ""),
                "summary": ae_summary,
            }
        except Exception as e:
            logger.warning("[BRAIN] auto_embed_watch probe failed: %s", e)

    # Postiz queue-wedge watch. Queries the Postiz API for posts stuck in
    # QUEUE/ERROR past publishDate (the Temporal-restart wedge) and `docker
    # restart`s poindexter-postiz before paging. No-ops when postiz_api_key
    # is unset. Disabled via app_settings.postiz_queue_watch_enabled=false.
    if _HAS_POSTIZ_QUEUE_WATCH:
        try:
            pz_summary = await run_postiz_queue_watch_probe(pool)
            probe_results["postiz_queue_watch"] = {
                "ok": bool(pz_summary.get("ok", False)),
                "detail": pz_summary.get("detail", ""),
                "summary": pz_summary,
            }
        except Exception as e:
            logger.warning("[BRAIN] postiz_queue_watch probe failed: %s", e)

    # ComfyUI host-RAM recycle watch. Restarts the render sidecar when its
    # main python's RSS+swap crosses comfyui_ram_recycle_watermark_gb AND
    # /queue is verifiably idle — re-checked immediately before the restart
    # (poindexter#3094 posture). No-ops while the profile-gated sidecar
    # isn't up. Disabled via app_settings.comfyui_ram_recycle_enabled=false.
    if _HAS_COMFYUI_RAM_WATCH:
        try:
            cr_summary = await run_comfyui_ram_watch_probe(pool)
            probe_results["comfyui_ram_watch"] = {
                "ok": bool(cr_summary.get("ok", False)),
                "detail": cr_summary.get("detail", ""),
                "summary": cr_summary,
            }
        except Exception as e:
            logger.warning("[BRAIN] comfyui_ram_watch probe failed: %s", e)

    # Sidecar host-RAM recycle watch (2026-08-27 freeze). The comfyui watch
    # above covers one container; this covers the queue-less GPU sidecars that
    # actually filled swap that day. Recycles at most ONE per cycle — the
    # fattest over its watermark — and only when the GPU scheduler lock is
    # free AND the container's CPU is idle, both re-checked immediately before
    # the restart. Disabled via app_settings.sidecar_ram_recycle_enabled=false.
    if _HAS_SIDECAR_RAM_WATCH:
        try:
            sr_summary = await run_sidecar_ram_watch_probe(pool)
            probe_results["sidecar_ram_watch"] = {
                "ok": bool(sr_summary.get("ok", False)),
                "detail": sr_summary.get("detail", ""),
                "summary": sr_summary,
            }
        except Exception as e:
            logger.warning("[BRAIN] sidecar_ram_watch probe failed: %s", e)

    # Ollama runner host-RAM recycle (poindexter#3434). Its sibling above
    # cannot cover this: ollama runs as a host systemd unit, so cadvisor never
    # sees it and `docker restart` cannot reach it. Measures via the
    # gpu-exporter (pid: host) and recycles through ollama's API — keep_alive:0
    # terminates the runner, which is what actually frees its host-RAM prompt
    # cache. Off unless app_settings.ollama_runner_ram_recycle_enabled=true.
    if _HAS_OLLAMA_RUNNER_RAM_WATCH:
        try:
            or_summary = await run_ollama_runner_ram_watch_probe(pool)
            probe_results["ollama_runner_ram_watch"] = {
                "ok": bool(or_summary.get("ok", False)),
                "detail": or_summary.get("detail", ""),
                "summary": or_summary,
            }
        except Exception as e:
            logger.warning("[BRAIN] ollama_runner_ram_watch probe failed: %s", e)

    # Docker port-forward stuck-state probe (#222). Detects the
    # Windows wslrelay → com.docker.backend forwarding chain getting
    # stuck (internal hostname OK, host.docker.internal returns empty
    # reply) and auto-recovers via `docker restart`. Cap-protected
    # against runaway restart loops. Disabled gracefully via
    # app_settings.docker_port_forward_probe_enabled=false.
    if _HAS_DOCKER_PORT_FORWARD_PROBE:
        try:
            pf_summary = await run_docker_port_forward_probe(pool)
            probe_results["docker_port_forward"] = {
                "ok": bool(pf_summary.get("ok", False)),
                "detail": pf_summary.get("detail", ""),
                "summary": pf_summary,
            }
        except Exception as e:
            logger.warning("[BRAIN] docker_port_forward probe failed: %s", e)

    # Generalized data-feed freshness watchdog (2026-07-01 audit).
    # Transition-only findings; the feed list is declarative JSON in
    # app_settings.data_freshness_feeds (cost_logs / gpu_metrics /
    # atom_runs / page_views by default; the iCUE corsair_csv feed was
    # retired 2026-07-28) — a dead-man's switch for DATA, so a producer
    # dying no longer leaves dashboards silently serving stale numbers. A
    # feed list it cannot use as written pages once per episode and reports
    # ok=False — see brain/data_freshness_probe.py.
    if _HAS_DATA_FRESHNESS_PROBE:
        try:
            df_summary = await run_data_freshness_probe(pool)
            probe_results["data_freshness"] = {
                "ok": bool(df_summary.get("ok", False)),
                "detail": df_summary.get("detail", ""),
                "summary": df_summary,
            }
        except Exception as e:
            logger.warning("[BRAIN] data_freshness probe failed: %s", e)

    # Dead-man's switch for SCHEDULED CI (2026-08-28). Gating fixes "red and
    # ignored"; nothing gates a cron. Emits an edge-triggered
    # `scheduled_workflow_stale` finding when a watched workflow's last
    # SUCCESSFUL scheduled run ages out, or when it has never succeeded at
    # all. When the watchdog itself cannot read the runs (a gh_token that
    # cannot see the repo, a watched workflow that does not exist), or cannot
    # use app_settings.scheduled_workflows as written, it pages once per
    # failure episode and reports ok=False. Self-throttling (default hourly)
    # — see brain/scheduled_workflow_watch.py.
    if _HAS_SCHEDULED_WORKFLOW_WATCH:
        try:
            sw_summary = await run_scheduled_workflow_watch(pool)
            probe_results["scheduled_workflow_watch"] = {
                "ok": bool(sw_summary.get("ok", False)),
                "detail": sw_summary.get("detail", ""),
                "summary": sw_summary,
            }
        except Exception as e:
            logger.warning("[BRAIN] scheduled_workflow_watch probe failed: %s", e)

    # DB wall-clock skew probe (2026-07-08 investigation). Compares postgres
    # clock_timestamp() to an external UTC reference and emits an
    # edge-triggered `db_clock_skew` finding (critical -> Telegram) when the DB
    # clock drifts off real time — the transient clock excursion
    # class (host sleep/resume) that silently poisons every DB timestamp and
    # broke a real-time correlation the day it happened. Degrades to `unknown`
    # (no page) when the reference is unreachable. See brain/clock_skew_probe.py.
    if _HAS_CLOCK_SKEW_PROBE:
        try:
            cs_summary = await run_clock_skew_probe(pool)
            probe_results["clock_skew"] = {
                "ok": bool(cs_summary.get("ok", False)),
                "detail": cs_summary.get("detail", ""),
                "summary": cs_summary,
            }
        except Exception as e:
            logger.warning("[BRAIN] clock_skew probe failed: %s", e)

    # Deploy-sync freshness probe (poindexter#977) — a dead-man's switch on the
    # deploy path itself. The sync produces no output when it does not run, so
    # a timer that stops scheduling is indistinguishable from a quiet one; this
    # reads the heartbeat each pass writes and pages when it goes stale, or
    # when the last N runs all errored. See brain/deploy_sync_probe.py.
    if _HAS_DEPLOY_SYNC_PROBE:
        try:
            ds_summary = await run_deploy_sync_probe(pool)
            probe_results["deploy_sync"] = {
                "ok": bool(ds_summary.get("ok", False)),
                "detail": ds_summary.get("detail", ""),
                "summary": ds_summary,
            }
        except Exception as e:
            logger.warning("[BRAIN] deploy_sync probe failed: %s", e)

    # GlitchTip triage probe — pulls open issues every cycle, auto-resolves
    # known noise per glitchtip_triage_auto_resolve_patterns, and pages on
    # novel high-count issues. No-ops if the API token isn't configured
    # (status=unconfigured in the summary). See brain/glitchtip_triage_probe.py
    # and migration 0133.
    if _HAS_GLITCHTIP_TRIAGE_PROBE:
        try:
            gt_summary = await run_glitchtip_triage_probe(pool)
            probe_results["glitchtip_triage"] = {
                "ok": bool(gt_summary.get("ok", False)),
                "detail": gt_summary.get("detail", ""),
                "summary": gt_summary,
            }
        except Exception as e:
            logger.warning("[BRAIN] glitchtip_triage probe failed: %s", e)

    # Prefect stuck-flow probe — detects content_generation flow runs
    # stuck in state=RUNNING beyond prefect_stuck_flow_threshold_minutes
    # (default 30) OR stranded in state=PENDING beyond
    # prefect_stuck_flow_pending_threshold_minutes (default 5).
    # RUNNING capture: 2026-05-26, romantic-harrier sat 35h holding
    # the dispatch slot. PENDING capture: 2026-05-25 → 2026-05-27,
    # smoky-chowchow sat 50+h holding the work-pool concurrency slot
    # (Glad-Labs/poindexter#518). Optionally auto-CRASHED stuck runs
    # when the operator opts in via prefect_stuck_flow_auto_crash=true.
    # See brain/prefect_stuck_flow_probe.py.
    if _HAS_PREFECT_STUCK_FLOW_PROBE:
        try:
            psf_summary = await run_prefect_stuck_flow_probe(pool)
            probe_results["prefect_stuck_flow"] = {
                "ok": bool(psf_summary.get("ok", False)),
                "detail": psf_summary.get("detail", ""),
                "summary": psf_summary,
            }
        except Exception as e:
            logger.warning("[BRAIN] prefect_stuck_flow probe failed: %s", e)

    # PR staleness probe — surfaces open PRs older than the configured
    # threshold with green CI but no merge decision. Coalesced Discord-ops
    # alert per cycle, per-PR dedup via alert_dedup_state. Catches the
    # "agent shipped a PR and the operator forgot" failure mode. Internal
    # cadence gate (default 60 min) keeps the actual GitHub round-trip
    # to once per hour even though the probe is dispatched every brain
    # cycle. See brain/pr_staleness_probe.py.
    if _HAS_PR_STALENESS_PROBE:
        try:
            pr_summary = await run_pr_staleness_probe(pool)
            probe_results["pr_staleness"] = {
                "ok": bool(pr_summary.get("ok", False)),
                "detail": pr_summary.get("detail", ""),
                "summary": pr_summary,
            }
        except Exception as e:
            logger.warning("[BRAIN] pr_staleness probe failed: %s", e)

    # Branch-drift canary (glad-labs-stack#942). Dispatched every cycle;
    # the probe's internal cadence gate keeps the GitHub round-trip to
    # ~every 15 min. Alert-only — never auto-deploys.
    if _HAS_BRANCH_DRIFT_PROBE:
        try:
            bd_summary = await run_branch_drift_probe(pool)
            probe_results["branch_drift"] = {
                "ok": bool(bd_summary.get("ok", False)),
                "detail": bd_summary.get("detail", ""),
                "summary": bd_summary,
            }
        except Exception as e:
            logger.warning("[BRAIN] branch_drift probe failed: %s", e)

    # Discord bot reachability probe (poindexter#435). Pings
    # https://discord.com/api/v10/users/@me with the bot token every
    # configured interval; pages the operator (via alert_events) only on
    # 401/403, treats 5xx + transient network errors as info-level.
    # Internal cadence gate (default 5 min) inside the probe — dispatched
    # every brain cycle but skips between intervals.
    if _HAS_DISCORD_BOT_PROBE:
        try:
            disc_summary = await run_discord_bot_probe(pool)
            probe_results["discord_bot"] = {
                "ok": bool(disc_summary.get("ok", False)),
                "detail": disc_summary.get("detail", ""),
                "summary": disc_summary,
            }
        except Exception as e:
            logger.warning("[BRAIN] discord_bot probe failed: %s", e)

    # MCP HTTP server (:8004) liveness probe (poindexter#434). Pings the
    # OAuth discovery endpoint; pages the operator on unreachable/5xx
    # and optionally invokes the configured launcher path for auto-
    # recovery. Restart count is capped per rolling window so a
    # genuinely broken server can't busy-loop the launcher.
    if _HAS_MCP_HTTP_PROBE:
        try:
            mcp_summary = await run_mcp_http_probe(pool)
            probe_results["mcp_http"] = {
                "ok": bool(mcp_summary.get("ok", False)),
                "detail": mcp_summary.get("detail", ""),
                "summary": mcp_summary,
            }
        except Exception as e:
            logger.warning("[BRAIN] mcp_http probe failed: %s", e)

    # Container restart-loop watch (2026-09-13). One `docker inspect` over every
    # poindexter-* container per cycle; a RestartCount that climbs by the
    # threshold within a cycle, or a `restarting` container already past it,
    # pages critical ONCE with the container's last log lines (the traceback),
    # reminds hourly while it continues, and writes a recovery note after two
    # calm cycles. Chatterbox restarted 507 times behind a green board before
    # this existed; the only page named the downstream symptom.
    if _HAS_CONTAINER_RESTART_LOOP_PROBE:
        try:
            cycle_stage.set_stage("run_container_restart_loop_probe")
            crl_summary = await run_container_restart_loop_probe(pool)
            probe_results["container_restart_loop"] = {
                "ok": bool(crl_summary.get("ok", False)),
                "detail": crl_summary.get("detail", ""),
                "summary": crl_summary,
            }
        except Exception as e:
            logger.warning("[BRAIN] container_restart_loop probe failed: %s", e)

    # Container health watch (2026-09-24). Docker restart policies act only on
    # process EXIT, so a sidecar that is alive but wedged stays unhealthy: speaches
    # stayed wedged for five and a half hours and every render lost its captions.
    # Detector only: fires `container_unhealthy` while a container stays unhealthy
    # past container_health_alert_after_minutes. The restart is the firefighter's,
    # via a per-container remediation_rules row (docs/operations/self-healing.md).
    if _HAS_CONTAINER_HEALTH_WATCH:
        try:
            cycle_stage.set_stage("run_container_health_watch_probe")
            chw_summary = await run_container_health_watch_probe(pool)
            probe_results["container_health_watch"] = {
                "ok": bool(chw_summary.get("ok", False)),
                "detail": chw_summary.get("detail", ""),
                "summary": chw_summary,
            }
        except Exception as e:
            logger.warning("[BRAIN] container_health_watch probe failed: %s", e)

    # Outlet guard (2026-09-06). Reads the PC's own Shelly plug every cycle;
    # if the relay is OFF with mains present on its input and the UPS is on
    # battery, turns it back on and pages critical with the plug's pre-restore
    # `source`/`errors` snapshot. Fail-closed when the UPS can't be
    # confirmed; capped per window. No-op when SHELLY_PSU_URL is unset.
    if _HAS_OUTLET_GUARD_PROBE:
        try:
            og_summary = await run_outlet_guard_probe(pool)
            probe_results["outlet_guard"] = {
                "ok": bool(og_summary.get("ok", False)),
                "detail": og_summary.get("detail", ""),
                "summary": og_summary,
            }
        except Exception as e:
            logger.warning("[BRAIN] outlet_guard probe failed: %s", e)

    # Refresh Prometheus scrape secrets (uptime_kuma_api_key, etc.)
    # from app_settings → bind-mounted password_file paths so the next
    # prometheus scrape uses the current value. No-op when secrets are
    # already up to date. See brain/prometheus_secret_writer.py.
    if _HAS_PROMETHEUS_SECRET_WRITER:
        try:
            # Thin SiteConfig-shaped wrapper. Brain doesn't use the
            # worker's full DI seam, but write_prometheus_secrets only
            # needs ``get_secret(key, default)``. Delegates the actual
            # read+decrypt to ``brain.secret_reader`` so this module
            # doesn't carry yet another copy of the pgcrypto envelope
            # logic (consolidated in #342).
            class _BrainSecretReader:
                def __init__(self, _pool):
                    self._pool = _pool

                async def get_secret(self, key, default=""):
                    return await _read_app_setting(self._pool, key, default)

            secret_reader = _BrainSecretReader(pool)
            secret_results = await write_prometheus_secrets(secret_reader)
            probe_results["prometheus_secrets"] = {
                "ok": all(not v.startswith("error:") for v in secret_results.values()),
                "detail": ", ".join(f"{k}={v}" for k, v in secret_results.items()),
            }
        except Exception as e:
            logger.warning("[BRAIN] prometheus_secret_writer failed: %s", e)

    all_issues = issues + ext_issues

    # 2026-05-27 fix (Glad-Labs/poindexter#225): write a per-cycle
    # heartbeat audit_log row so operators can detect dead probes via
    # "no recent heartbeat in N minutes" rather than waiting for the
    # absence-of-noise to be noticed. Pre-fix, the silent probes
    # (prefect_stuck_flow,
    # discord_bot, mcp_http, docker_port_forward, business_probes,
    # backup_watcher) only wrote audit_log rows on issue — 8 days
    # without a row looked identical to "all clean" and "probe dead."
    # Now every cycle leaves a trace. The independent heartbeat_loop also
    # refreshes this row on its own cadence (kind="liveness") so a hung cycle
    # — which never reaches this point — can't starve the dead-man's switch;
    # this end-of-cycle write carries the full probe stats (kind="cycle").
    probe_status_map = {
        name: ("ok" if r.get("ok") else "issue")
        for name, r in probe_results.items()
    }
    # Tallied off the finished map, never earlier, so the heartbeat's
    # probes_failed, the brain_decisions row and the cycle-end log line always
    # agree with probe_status. It used to run straight after run_health_probes,
    # before any of the gated probes above had been added, so their failures
    # never counted: on 2026-09-27 the log read "30 probes (0 failed)" beside a
    # heartbeat whose probe_status held scheduled_workflow_watch="issue".
    probe_failures = [
        name for name, status in probe_status_map.items() if status == "issue"
    ]
    await write_cycle_heartbeat(
        pool,
        probes_run=len(probe_results),
        probes_failed=len(probe_failures),
        internal_issues=len(issues),
        external_issues=len(ext_issues),
        probe_status=probe_status_map,
        kind="cycle",
    )

    # Log cycle result
    await pool.execute("""
        INSERT INTO brain_decisions (decision, reasoning, context, confidence)
        VALUES ($1, $2, $3::jsonb, $4)
    """, f"Cycle complete: {len(all_issues)} issues ({len(issues)} internal, {len(ext_issues)} external), {len(probe_results)} probes ({len(probe_failures)} failed)",
        f"Monitored {len(SERVICES)} internal + {len(EXTERNAL_SERVICES)} external services, ran {len(probe_results)} probes, processed queue, updated metrics",
        json.dumps({"issues": issues, "external_issues": ext_issues, "probe_failures": probe_failures, "timestamp": datetime.now(UTC).isoformat()}),
        1.0,
    )

    logger.info("[BRAIN] === Cycle end: %d issues (%d internal, %d external), %d probes (%d failed) ===",
                len(all_issues), len(issues), len(ext_issues), len(probe_results), len(probe_failures))


async def main(db_url: str):
    """Run the daemon against ``db_url`` until shutdown (one cycle with --once).

    ``run()`` resolves ``db_url`` and configures logging before calling this.
    """
    one_shot = "--once" in sys.argv

    if not db_url:
        logger.error("[BRAIN] No DATABASE_URL — cannot start")
        sys.exit(1)

    logger.info("[BRAIN] Connecting to local brain DB...")
    # Pool carries a per-query command_timeout so a wedged connection can't hang
    # the daemon's only thread forever (2026-06-29) — see _create_brain_pool.
    pool = await _create_brain_pool(db_url)
    logger.info("[BRAIN] Connected. Starting brain daemon (once=%s)", one_shot)

    # Register the pool in the cross-instance registry so send_telegram /
    # send_discord / notify can lazy-fetch their secrets even when called
    # from sibling code paths that hold a different module instance of
    # brain_daemon (see Glad-Labs/poindexter#344). Callers that already
    # hold a pool should still pass it explicitly via ``pool=`` to skip
    # the registry indirection.
    _set_brain_pool(pool)

    # Boot-controller phase 1: seed app_settings from the embedded core seed
    # if the table is empty or missing required keys. Idempotent — safe to
    # call every boot. See GitHub #63 (brain-as-boot-controller) and
    # brain/seed_app_settings.json for the core-seed inventory.
    try:
        async with pool.acquire() as conn:
            seed_result = await seed_app_settings(conn)
        logger.info(
            "[BRAIN] Seed phase complete: %d inserted, %d already present, %d total in seed",
            seed_result["inserted"],
            seed_result["skipped_existing"],
            seed_result["total_seed"],
        )
    except Exception as e:
        logger.error("[BRAIN] Seed phase FAILED: %s — continuing with existing app_settings", e, exc_info=True)

    # Load config from DB (site URLs, Telegram tokens, etc.)
    await _load_config_from_db(pool)

    # Initialise Sentry/GlitchTip as soon as the DB is reachable so brain
    # startup + cycle exceptions are captured (audit H5). Best-effort.
    await _init_sentry(pool)

    # Boot-time import audit (poindexter#504). Every _HAS_* flag in this
    # module is set at import time by a try/except ImportError block. If
    # any are False at this point, a brain-side module that SHIPS with
    # the brain container failed to import — that's a packaging
    # regression, not "optional feature missing." Loud-fail per
    # feedback_no_silent_defaults so the operator notices instead of
    # silently running with degraded probe coverage for weeks.
    _audit_brain_module_imports()

    # Pyroscope continuous profiling (Glad-Labs/poindexter#406). Opt-in
    # via app_settings.enable_pyroscope; ships CPU samples to Pyroscope
    # under service="poindexter-brain" so the daemon shows up alongside
    # the worker / voice agents in the Grafana flame-graph panel.
    await _setup_brain_pyroscope(pool)

    # Build the shared OAuth client so probes can hit authenticated
    # worker endpoints with cached JWTs (#245). Falls back to the
    # legacy static Bearer if app_settings.brain_oauth_client_id /
    # _secret aren't set yet — exactly the dual-auth bridge the
    # middleware was built for.
    global _OAUTH_CLIENT
    if _HAS_OAUTH_CLIENT and _API_BASE_URL:
        try:
            _OAUTH_CLIENT = await oauth_client_from_pool(
                pool,
                base_url=_API_BASE_URL,
                scopes=BRAIN_DEFAULT_SCOPES,
            )
            mode = "oauth" if _OAUTH_CLIENT.using_oauth else "static-bearer (legacy)"
            logger.info("[BRAIN] OAuth client ready (mode=%s, base=%s)", mode, _API_BASE_URL)
        except Exception as e:
            logger.warning("[BRAIN] OAuth client init failed: %s — probes that need auth will skip", e, exc_info=True)
            _OAUTH_CLIENT = None
    else:
        logger.info(
            "[BRAIN] OAuth client unavailable (has_oauth=%s, api_base=%r) — "
            "authenticated probes disabled",
            _HAS_OAUTH_CLIENT, _API_BASE_URL,
        )

    # Legacy: the brain used to hot-patch ``TELEGRAM_BOT_TOKEN`` from the
    # OpenClaw workspace .env if app_settings was empty. That fallback is
    # gone — the canonical path is ``app_settings.telegram_bot_token``
    # (with ``read_app_setting`` decrypting on the fly per #342). Operators
    # who haven't migrated their token to app_settings should run
    # ``poindexter setup`` or ``poindexter settings set telegram_bot_token <value>``.

    # Wire the operator-notifier audit sink so every successful page
    # leaves an ``operator_paged`` audit_log trail. The silent-alerter
    # watchdog reads these to distinguish "alerter is broken" from "no
    # alerts in the last N hours because nothing's wrong". Bug 2026-05-12:
    # the watchdog only saw alert_events rows (Grafana → webhook path)
    # and treated direct-to-Telegram brain notifications as silent.
    try:
        from poindexter.brain.operator_notifier import (
            set_notify_audit_sink,  # type: ignore[import-not-found]
        )
    except ImportError:
        set_notify_audit_sink = None

    if set_notify_audit_sink is not None:
        def _audit_sink(*, source, severity, title, detail, results):
            """Sync wrapper that drops the audit row via a one-shot
            asyncpg task. notify_operator is sync (kept stdlib-only for
            bootstrap-time callers), so we schedule the write on the
            running loop without blocking the caller. Loop unavailable
            fallback (CLI usage outside an event loop): silently skip —
            the page itself already went out via Telegram/Discord."""
            payload = {
                "event_type": "operator_paged",
                "source": source,
                "severity": severity,
                "title": title,
                "channels": {
                    k: ("ok" if v == "ok" else v)
                    for k, v in (results or {}).items()
                },
            }
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                return
            try:
                loop.create_task(
                    _record_operator_paged(pool, payload, detail),
                    name="record_operator_paged",
                )
            except Exception as e:  # noqa: BLE001
                logger.warning(
                    "[brain_daemon] could not schedule operator_paged "
                    "audit write: %s -- silent-alerter watchdog may miss "
                    "this delivery", e,
                )

        set_notify_audit_sink(_audit_sink)
        logger.info(
            "[BRAIN] notify_operator → audit_log sink wired (operator_paged events)"
        )

    # Hydrate operator_notifier's expected env vars from app_settings.
    # operator_notifier is the no-DB-required failsafe paging path —
    # _try_discord / _try_telegram read os.getenv directly so they stay
    # callable from bootstrap-time code paths where the DB isn't up yet
    # (see brain/bootstrap.py). Once the brain daemon HAS a DB pool,
    # we can populate the env vars from app_settings so subsequent
    # notify_operator() calls find them. Without this, encrypted
    # secrets like discord_ops_webhook_url are invisible to the
    # env-only paths and every operator page audit-logs
    # "no DISCORD_*_WEBHOOK_URL set" even though the value IS seeded
    # — the dead-seam class called out in
    # feedback_filter_on_seams_not_slugs applied to notification config.
    await _hydrate_notify_env_from_settings(pool)

    shutdown = asyncio.Event()

    def _signal_handler():
        logger.info("[BRAIN] Shutdown signal received")
        shutdown.set()

    try:
        loop = asyncio.get_event_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, _signal_handler)
    except (NotImplementedError, AttributeError):
        # silent-ok: Windows has no add_signal_handler — KeyboardInterrupt
        # handles shutdown there instead. Expected platform limitation.
        pass

    # Heartbeat file — Layer 1 of the redundancy model.
    # An OS-level watchdog monitors this file's freshness and restarts the
    # brain if it goes stale (>15 min). Works on any OS, zero dependencies.
    _heartbeat_dir = os.path.join(os.path.expanduser("~"), ".poindexter")
    os.makedirs(_heartbeat_dir, exist_ok=True)
    _heartbeat_path = os.path.join(_heartbeat_dir, "heartbeat")
    # Also keep Docker path for container healthcheck compatibility
    _docker_heartbeat = "/tmp/brain_heartbeat" if IS_DOCKER else None

    def _touch_heartbeat():
        """Write the liveness heartbeat — timestamp + pid, nothing else.

        Its readers only ask "is the daemon alive?": the Docker healthcheck
        reads the file's mtime and the legacy host watchdogs read ``ts``. The
        cycle's probe stats live in the ``brain.cycle_heartbeat`` audit_log row
        that ``run_cycle`` writes. This file used to carry ``cycle_ok`` /
        ``issues`` / ``probe_failures`` too, but no caller ever passed them, so
        they read healthy on every write.
        """
        data = json.dumps({
            "ts": time.time(),
            "iso": datetime.now(UTC).isoformat(),
            "pid": os.getpid(),
        })
        try:
            with open(_heartbeat_path, "w") as hb:
                hb.write(data)
            if _docker_heartbeat:
                with open(_docker_heartbeat, "w") as hb:
                    hb.write(data)
        except OSError as e:
            logger.warning("[BRAIN] Failed to write heartbeat: %s", e)

    # Touch heartbeat on startup so watchdog knows we're alive immediately
    _touch_heartbeat()

    # Alert dispatcher loop — poll alert_events for undispatched rows on
    # its own 30s cadence so operator-facing pages aren't gated on the
    # 5-min monitoring cycle. Skipped in --once mode (one-shot is for
    # debug/CI; the dispatch loop's value is its persistent cadence).
    alert_dispatch_task = None
    if not one_shot:
        alert_dispatch_task = asyncio.create_task(
            alert_dispatch_loop(pool, shutdown),
            name="alert_dispatch_loop",
        )

    # Independent liveness heartbeat (2026-06-29). Refreshes the
    # brain.cycle_heartbeat row + file heartbeat on its own cadence so a hung or
    # repeatedly-cancelled cycle can't starve the Prometheus dead-man's switch
    # or the Docker healthcheck while the loop is alive and recovering. Also
    # owns the faulthandler hang watchdog (re-armed each tick). Config is read
    # ONCE here — re-reading on the liveness path would add a DB round-trip to
    # the one loop that must survive a wedged DB. Skipped in --once mode.
    heartbeat_task = None
    if not one_shot:
        heartbeat_interval = await _heartbeat_interval_seconds(pool)
        hang_dump_seconds = await _hang_dump_seconds(pool)
        heartbeat_task = asyncio.create_task(
            heartbeat_loop(
                pool, shutdown,
                interval=heartbeat_interval,
                hang_dump_seconds=hang_dump_seconds,
                touch_file=_touch_heartbeat,
            ),
            name="heartbeat_loop",
        )

    # Operator-triggered restart poller (poindexter#909) — claims
    # service_restart_requests rows the console's Restart button queues, on
    # its own 10s cadence so a click isn't gated on the 5-min cycle. Skipped
    # in --once mode like its siblings above.
    service_restart_task = None
    if not one_shot:
        service_restart_task = asyncio.create_task(
            service_restart_loop(pool, shutdown),
            name="service_restart_loop",
        )

    consecutive_cycle_failures = 0
    while not shutdown.is_set():
        # DB-tunable per-cycle ceiling (falls back to the constant if the read
        # fails — itself now bounded by the pool's command_timeout).
        cycle_timeout = await _setting_int(
            pool, "brain_cycle_timeout_seconds",
            BRAIN_CYCLE_TIMEOUT_DEFAULT_SECONDS,
        )
        cycle_started = time.monotonic()
        try:
            await _run_cycle_with_watchdog(pool, cycle_timeout=cycle_timeout)
            consecutive_cycle_failures = 0
            # Update heartbeat after successful cycle
            _touch_heartbeat()
        except TimeoutError:
            # The cycle blew past its watchdog ceiling — a stuck await was
            # cancelled. This is the 2026-06-29 fix: the daemon STAYS RESPONSIVE
            # (no more silent ~37-min epoll_wait hang), loops back round, and
            # retries next cycle. Account for it like any cycle failure so a
            # persistent hang still escalates.
            consecutive_cycle_failures += 1
            elapsed = time.monotonic() - cycle_started
            logger.error(
                "[BRAIN] Cycle aborted by timeout after %.0fs in stage %s (watchdog "
                "ceiling=%ds, command_timeout=%.0fs, %d in a row) — a stuck "
                "await was cancelled; daemon stays responsive and retries "
                "next cycle.",
                elapsed, cycle_stage.get_stage(), cycle_timeout,
                BRAIN_DB_COMMAND_TIMEOUT_SECONDS, consecutive_cycle_failures,
            )
            if _should_page_cycle_failure(consecutive_cycle_failures):
                _page_operator_failsafe(
                    title="Brain monitoring cycle timing out",
                    detail=(
                        f"run_cycle() was aborted by its watchdog "
                        f"{consecutive_cycle_failures} times in a row (last "
                        f"after {elapsed:.0f}s in stage {cycle_stage.get_stage()}; "
                        f"ceiling {cycle_timeout}s, "
                        f"per-query command_timeout "
                        f"{BRAIN_DB_COMMAND_TIMEOUT_SECONDS:.0f}s). A stuck "
                        "await — likely a DB query on a wedged Docker host-port "
                        "proxy — keeps hanging the cycle. The daemon is ALIVE "
                        "and failing fast (no longer silently hung as on "
                        "2026-06-29); detection is degraded. Check the brain DB "
                        "connection / Docker Desktop port proxy."
                    ),
                    source="brain:cycle-watchdog",
                    severity="critical",
                )
        except Exception as e:
            consecutive_cycle_failures += 1
            logger.error(
                "[BRAIN] Cycle failed (%d in a row): %s",
                consecutive_cycle_failures, e, exc_info=True,
            )
            # C2: a repeatedly-failing cycle means outage detection is DOWN.
            # The DB-backed notify() path is likely the very thing unavailable
            # here, so escalate through the env-based failsafe instead.
            if _should_page_cycle_failure(consecutive_cycle_failures):
                _page_operator_failsafe(
                    title="Brain monitoring cycle failing repeatedly",
                    detail=(
                        f"run_cycle() has failed {consecutive_cycle_failures} "
                        "times in a row — the brain's outage detection is DOWN. "
                        "The DB-backed notify() path may be unavailable; this "
                        "page came via the stdlib failsafe. Check the brain DB "
                        f"connection and logs. Last error: {e!r}"
                    ),
                    source="brain:cycle-watchdog",
                    severity="critical",
                )

        # H1: the alert-dispatch loop must run until shutdown. If it died, the
        # Grafana/AlertManager → Telegram delivery path is dark while the brain
        # still looks healthy (heartbeat fresh). Page out-of-band and restart.
        if not one_shot:
            died, dispatch_exc = _alert_dispatch_died(
                alert_dispatch_task, shutting_down=shutdown.is_set(),
            )
            if died:
                logger.error(
                    "[BRAIN] alert_dispatch_loop died (exc=%r) — restarting",
                    dispatch_exc, exc_info=dispatch_exc,
                )
                _page_operator_failsafe(
                    title="Brain alert-dispatch loop died",
                    detail=(
                        "The brain's alert_dispatch_loop task exited while the "
                        "daemon is still running. Grafana/AlertManager-sourced "
                        "pages were NOT being delivered. Restarting it now. "
                        f"Last error: {dispatch_exc!r}"
                    ),
                    source="brain:alert-dispatch-watchdog",
                    severity="critical",
                )
                alert_dispatch_task = asyncio.create_task(
                    alert_dispatch_loop(pool, shutdown),
                    name="alert_dispatch_loop",
                )

        # The liveness heartbeat must run until shutdown. If it died, the
        # dead-man's switch (and Docker healthcheck) lose their freshness source
        # and would fire a false "brain is down" even though the loop is fine.
        # (_alert_dispatch_died is generic done-and-raised detection.)
        if not one_shot:
            hb_died, hb_exc = _alert_dispatch_died(
                heartbeat_task, shutting_down=shutdown.is_set(),
            )
            if hb_died:
                logger.error(
                    "[BRAIN] heartbeat_loop died (exc=%r) — restarting",
                    hb_exc, exc_info=hb_exc,
                )
                _page_operator_failsafe(
                    title="Brain liveness-heartbeat loop died",
                    detail=(
                        "The brain's heartbeat_loop task exited while the daemon "
                        "is still running. The brain.cycle_heartbeat row will go "
                        "stale and the Prometheus dead-man's switch will fire a "
                        "FALSE 'brain down'. Restarting it now. "
                        f"Last error: {hb_exc!r}"
                    ),
                    source="brain:heartbeat-watchdog",
                    severity="critical",
                )
                heartbeat_interval = await _heartbeat_interval_seconds(pool)
                hang_dump_seconds = await _hang_dump_seconds(pool)
                heartbeat_task = asyncio.create_task(
                    heartbeat_loop(
                        pool, shutdown,
                        interval=heartbeat_interval,
                        hang_dump_seconds=hang_dump_seconds,
                        touch_file=_touch_heartbeat,
                    ),
                    name="heartbeat_loop",
                )

        # The service-restart poller must run until shutdown too — if it
        # died, console Restart clicks queue rows that never get claimed.
        # Lower severity than the two above: a stuck restart is an
        # operator-visible inconvenience, not a dark alerting/liveness path.
        if not one_shot:
            sr_died, sr_exc = _alert_dispatch_died(
                service_restart_task, shutting_down=shutdown.is_set(),
            )
            if sr_died:
                logger.error(
                    "[BRAIN] service_restart_loop died (exc=%r) — restarting",
                    sr_exc, exc_info=sr_exc,
                )
                _page_operator_failsafe(
                    title="Brain service-restart loop died",
                    detail=(
                        "The brain's service_restart_loop task exited while the "
                        "daemon is still running. Operator restart clicks from "
                        "the console will queue but never execute. Restarting "
                        f"it now. Last error: {sr_exc!r}"
                    ),
                    source="brain:service-restart-watchdog",
                    severity="warning",
                )
                service_restart_task = asyncio.create_task(
                    service_restart_loop(pool, shutdown),
                    name="service_restart_loop",
                )

        if one_shot:
            break

        try:
            await asyncio.wait_for(shutdown.wait(), timeout=CYCLE_SECONDS)
        except TimeoutError:
            # silent-ok: normal interval tick — no shutdown signal yet,
            # loop round to the next cycle.
            pass

    logger.info("[BRAIN] Shutting down gracefully")
    if alert_dispatch_task is not None:
        try:
            await asyncio.wait_for(alert_dispatch_task, timeout=5)
        except (TimeoutError, asyncio.CancelledError):
            alert_dispatch_task.cancel()
        except Exception as e:  # noqa: BLE001
            # silent-ok: best-effort cleanup during shutdown; the daemon is
            # exiting regardless of this task's close outcome.
            logger.debug("[BRAIN] alert_dispatch_task close failed: %s", e)
    if heartbeat_task is not None:
        try:
            await asyncio.wait_for(heartbeat_task, timeout=5)
        except (TimeoutError, asyncio.CancelledError):
            heartbeat_task.cancel()
        except Exception as e:  # noqa: BLE001
            # silent-ok: best-effort cleanup during shutdown.
            logger.debug("[BRAIN] heartbeat_task close failed: %s", e)
    # Belt-and-suspenders: heartbeat_loop disarms on its own clean exit, but a
    # cancelled task skips that, so clear any pending faulthandler dump here too.
    _disarm_hang_watchdog()
    if _OAUTH_CLIENT is not None:
        try:
            await _OAUTH_CLIENT.aclose()
        except Exception as e:  # noqa: BLE001
            # silent-ok: best-effort cleanup during shutdown.
            logger.debug("[BRAIN] OAuth client close failed: %s", e)
    await pool.close()
    logger.info("[BRAIN] Pool closed, exiting")


def run() -> None:
    """Process entry point: what ``python -m poindexter.brain.brain_daemon`` runs.

    Owns the two process-wide side effects the module used to perform at
    import. Logging is configured first, so that when no database URL resolves,
    the operator page ``require_database_url`` sends is logged to brain.log and
    stdout before it exits 2, exactly as when both ran at import.
    """
    configure_logging()
    db_url = require_database_url(source="brain_daemon")
    try:
        asyncio.run(main(db_url))
    except KeyboardInterrupt:
        # silent-ok: Ctrl-C is an OPERATOR-INITIATED shutdown, not a failure —
        # the person who caused it is watching the terminal. info is the right
        # level; a warning would cry wolf on every intentional stop.
        logger.info("[BRAIN] Interrupted, exiting")


if __name__ == "__main__":
    run()
