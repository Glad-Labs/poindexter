"""
Worker Service — manages worker registration, heartbeat, and capability announcement.

A worker is a compute node (local PC, cloud GPU, etc.) that can process tasks.
Workers register in the capability_registry table, send periodic heartbeats
with health metrics, and claim tasks atomically.
"""

import asyncio
import faulthandler
import json
import os
import platform
import socket
import time
from datetime import datetime, timezone
from typing import Any

from poindexter.services.logger_config import get_logger
from poindexter.services.site_config import SiteConfig
from poindexter.utils.findings import emit_finding

logger = get_logger(__name__)

# Default heartbeat cadence (seconds). Overridable at runtime via
# app_settings.worker_heartbeat_interval_seconds — read on each tick so a
# live settings change is honoured without a worker restart. The brain's
# "worker offline" threshold is the consumer that pairs with this cadence.
DEFAULT_HEARTBEAT_INTERVAL = 30

# How long the event loop may be frozen before it is a stall worth reporting.
# Overridable via app_settings.worker_hang_dump_seconds.
DEFAULT_HANG_DUMP_SECONDS = 15.0

# How often the stall watch looks. One second keeps the measured length right
# to a second and costs nothing.
STALL_CHECK_INTERVAL = 1.0


class WorkerService:
    def __init__(self, pool, worker_type: str = "local", *, site_config: SiteConfig | None = None):
        self.pool = pool
        self.worker_type = worker_type
        self.worker_id = f"{worker_type}-{socket.gethostname()}-{os.getpid()}"
        self._running = False
        self._capabilities: dict[str, Any] = {}
        self._current_task_id: str | None = None
        self._site_config: SiteConfig = site_config if site_config is not None else SiteConfig()
        # Strong ref to the heartbeat task so asyncio doesn't GC it.
        self._heartbeat_task: asyncio.Task | None = None
        self._stall_watch_task: asyncio.Task | None = None

    @property
    def capabilities(self) -> dict[str, Any]:
        """Discover local capabilities."""
        if not self._capabilities:
            caps: dict[str, Any] = {
                "hostname": socket.gethostname(),
                "platform": platform.system(),
                "python": platform.python_version(),
            }
            # Check for Ollama
            ollama_url = self._site_config.get("ollama_base_url", "http://host.docker.internal:11434")
            caps["ollama_url"] = ollama_url
            # Check for image gen server. `image_gen_server_url` is the real,
            # seeded key (image_service.py) — this read used the never-seeded
            # `image_gen_api_url`, so the flag was permanently False regardless
            # of config (settings_phantom_read_lint.py).
            caps["image_gen"] = bool(self._site_config.get("image_gen_server_url"))
            self._capabilities = caps
        return self._capabilities

    async def register(self):
        """Register this worker in the capability_registry."""
        async with self.pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO capability_registry (id, entity_type, name, capabilities, status, last_heartbeat)
                VALUES ($1, 'worker', $2, $3::jsonb, 'online', NOW())
                ON CONFLICT (id) DO UPDATE SET
                    status = 'online',
                    capabilities = $3::jsonb,
                    last_heartbeat = NOW(),
                    updated_at = NOW()
                """,
                self.worker_id,
                f"Worker {self.worker_id}",
                json.dumps(self.capabilities),
            )
        logger.info("[WORKER] Registered as %s", self.worker_id)

    async def start_heartbeat(self):
        """Start the heartbeat loop."""
        self._running = True
        self._heartbeat_task = asyncio.create_task(
            self._heartbeat_loop(), name=f"heartbeat({self.worker_id})"
        )
        self._stall_watch_task = asyncio.create_task(
            self._stall_watch_loop(), name=f"stall-watch({self.worker_id})"
        )
        interval = self._site_config.get_int(
            "worker_heartbeat_interval_seconds", DEFAULT_HEARTBEAT_INTERVAL
        )
        logger.info("[WORKER] Heartbeat started (every %ds)", interval)

    async def stop(self):
        """Mark worker as offline."""
        self._running = False
        try:
            async with self.pool.acquire() as conn:
                await conn.execute(
                    """
                    UPDATE capability_registry
                    SET status = 'offline', updated_at = NOW()
                    WHERE id = $1
                    """,
                    self.worker_id,
                )
            logger.info("[WORKER] Marked offline: %s", self.worker_id)
        except Exception:
            # silent-ok: graceful-shutdown courtesy. Offline is authoritatively
            # detected by heartbeat staleness — the brain's worker-offline
            # threshold keys off last_heartbeat age, NOT this status flip (a hard
            # crash never runs stop() at all), so a failed mark-offline just
            # falls back to that always-required detection path. DEBUG (not the
            # WARNING used on the recurring heartbeat-failure handler above) is
            # deliberate: a one-shot DB-down shutdown is not independently
            # actionable, and offline detection is unaffected.
            logger.debug("[WORKER] Failed to mark offline", exc_info=True)

    async def _heartbeat_loop(self):
        """Send periodic heartbeats with health metrics."""
        while self._running:
            try:
                health = await self._collect_health_metrics()
                async with self.pool.acquire() as conn:
                    await conn.execute(
                        """
                        UPDATE capability_registry
                        SET last_heartbeat = NOW(),
                            health = $2::jsonb,
                            status = CASE
                                WHEN $3::text IS NOT NULL THEN 'busy'
                                ELSE 'online'
                            END,
                            updated_at = NOW()
                        WHERE id = $1
                        """,
                        self.worker_id,
                        json.dumps(health),
                        self._current_task_id,
                    )
            except Exception:
                # Per feedback_no_silent_defaults: heartbeat failures must
                # surface — without them the brain can't see worker state.
                # Log at WARNING (not DEBUG) so the suppressed exception
                # actually shows up in production logs. Loop keeps running
                # so a transient DB blip doesn't kill the heartbeat forever.
                logger.warning("[WORKER] Heartbeat failed", exc_info=True)
            interval = self._site_config.get_int(
                "worker_heartbeat_interval_seconds", DEFAULT_HEARTBEAT_INTERVAL
            )
            await asyncio.sleep(interval)

    async def _collect_health_metrics(self) -> dict[str, Any]:
        """Collect current health metrics."""
        # Basic metrics — enhance with nvidia-smi for GPU util later
        return {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "current_task": self._current_task_id,
        }

    def set_current_task(self, task_id: str | None):
        """Track which task is being processed."""
        self._current_task_id = task_id

    # ------------------------------------------------------------------
    # Hang diagnostics (audit M7)
    # ------------------------------------------------------------------

    def _hang_dump_seconds(self) -> float:
        """Event-loop stall (seconds) before faulthandler dumps all thread
        stacks and the stall is reported. 0 disables both. DB-tunable via
        app_settings.worker_hang_dump_seconds."""
        try:
            return float(
                self._site_config.get(
                    "worker_hang_dump_seconds", str(DEFAULT_HANG_DUMP_SECONDS),
                )
            )
        except (TypeError, ValueError):
            return DEFAULT_HANG_DUMP_SECONDS

    async def _stall_watch_loop(self) -> None:
        """Notice when something holds the event loop, and report it.

        While the loop is held, the API, the console and every scheduled job
        wait. Each tick re-arms the faulthandler dump, so a stall prints every
        thread's stack to the log while it is still going on. A tick that comes
        back late is the stall ending, and becomes a ``worker_stalled`` finding.

        The dump used to be armed by the heartbeat at 300 s and reached nobody
        but the log: a job that froze the worker for over a minute every
        morning went unseen from 2026-12-24 to 2027-01-01.
        """
        try:
            while self._running:
                self._arm_hang_watchdog()
                started = time.monotonic()
                await asyncio.sleep(STALL_CHECK_INTERVAL)
                self._report_stall(time.monotonic() - started - STALL_CHECK_INTERVAL)
        finally:
            self._disarm_hang_watchdog()

    def _report_stall(self, late_seconds: float) -> None:
        """Emit a finding when a tick was later than the stall threshold."""
        threshold = self._hang_dump_seconds()
        if threshold <= 0 or late_seconds < threshold:
            return
        logger.warning("[WORKER] Event loop was frozen for %.0f s", late_seconds)
        emit_finding(
            source="worker_service",
            kind="worker_stalled",
            severity="warn",
            title=f"The worker froze for {late_seconds:.0f} seconds",
            body=(
                f"For {late_seconds:.0f} seconds the worker answered nothing: no API, "
                "no console, no scheduled job. Something ran on its main thread "
                "without giving way. It has recovered.\n\n"
                "The code it was stuck in is in the worker's log at that time, under "
                '"Timeout": the thread whose stack ends in poindexter code. '
                "Move that work into asyncio.to_thread."
            ),
            dedup_key="worker_stalled",
            extra={"seconds": round(late_seconds, 1), "worker_id": self.worker_id},
        )

    def _arm_hang_watchdog(self) -> None:
        """(Re)arm the faulthandler hang watchdog.

        ``dump_traceback_later`` schedules a one-shot all-thread traceback dump
        via a separate watchdog thread that fires even when the event loop is
        blocked. Re-armed each stall-watch tick, so it only dumps if a tick
        stalls past the timeout. Best-effort — a faulthandler failure (e.g. no stderr
        fileno under captured output) must never break the worker."""
        secs = self._hang_dump_seconds()
        if secs <= 0:
            return
        try:
            if not faulthandler.is_enabled():
                faulthandler.enable()
            faulthandler.dump_traceback_later(secs, repeat=False)
        except Exception:  # noqa: BLE001 — silent-ok: best-effort faulthandler diagnostics must not break the worker; a failure loses only the optional hang stack-dump (e.g. no stderr fileno under captured output), not any worker function
            logger.debug("[WORKER] hang watchdog arm failed", exc_info=True)

    def _disarm_hang_watchdog(self) -> None:
        """Cancel any pending hang-watchdog dump (loop exit / shutdown)."""
        try:
            faulthandler.cancel_dump_traceback_later()
        except Exception:  # noqa: BLE001 — silent-ok: best-effort watchdog teardown at loop exit; the process is shutting down, so a cancel-dump failure is inert
            pass
