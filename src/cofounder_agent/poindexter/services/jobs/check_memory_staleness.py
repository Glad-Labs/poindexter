"""CheckMemoryStalenessJob — alert when a pgvector writer goes silent.

Replaces ``IdleWorker._check_memory_staleness``. Runs every 30 minutes
by default. For each writer in ``MemoryClient.stats()['by_writer']``
compares the time since its last sign of life (its newest row, or the last
auto-embed pass that read its documents) against a per-writer threshold
(``app_settings.memory_stale_threshold_seconds_<writer>``, global
fallback ``memory_stale_threshold_seconds``, default 6h). The rule is
``services/memory_freshness.py``, shared with the ``/memory`` page.

When a writer is past threshold AND hasn't been alerted in the last
``memory_stale_alert_cooldown_seconds`` (default 6h), we:

1. Fire a ``memory_sync_stale`` audit_log event (visible on /pipeline
   + Grafana dashboards).
2. Send a Discord ops-channel notification via
   ``services.integrations.operator_notify.notify_operator``
   (which routes the ``discord_ops`` row through the outbound
   dispatcher framework).

Dedup state lives in ``app_settings.memory_stale_last_alerts`` as a
JSON blob: ``{writer_name: last_alert_iso_timestamp}``.

Config (``plugin.job.check_memory_staleness``):
- ``enabled`` (default ``true``)
- ``interval_seconds`` (default 1800)
- ``config.cooldown_seconds`` (default 21600) — per-writer alert cooldown
- ``config.default_threshold_seconds`` (default 21600) — global stale threshold
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

from poindexter.plugins.job import JobResult
from poindexter.services.memory_freshness import (
    last_sign_of_life,
    load_writer_runs,
    stale_after_seconds,
)
from poindexter.services.settings_read_sink import record_read
from poindexter.utils.exception_format import describe_exception

logger = logging.getLogger(__name__)


async def _get_setting(pool: Any, key: str, default: str) -> str:
    """Read an app_setting with fallback."""
    # read-telemetry: raw-SQL read bypasses SiteConfig; stamp the sink so the
    # zero-reader probe doesn't flag the key as an orphan (poindexter#756).
    record_read(key)
    try:
        row = await pool.fetchrow(
            "SELECT value FROM app_settings WHERE key = $1", key,
        )
        if row and row["value"]:
            return str(row["value"])
    except Exception as exc:
        # poindexter#455 — used to be silent. A DB blip used to look
        # identical to "operator never set this key", which made stale-
        # threshold tuning impossible to diagnose. Log the failure so
        # the fallback to `default` is traceable.
        logger.warning(
            "[check_memory_staleness] failed to read app_setting %s "
            "(%s) — falling back to default %r",
            key, describe_exception(exc), default,
        )
    return default


class CheckMemoryStalenessJob:
    name = "check_memory_staleness"
    description = "Alert when a pgvector memory writer stops syncing"
    schedule = "every 30 minutes"
    idempotent = True

    async def run(self, pool: Any, config: dict[str, Any]) -> JobResult:
        try:
            from poindexter.memory import MemoryClient
        except ImportError:
            return JobResult(ok=False, detail="poindexter.memory not available", changes_made=0)

        try:
            async with MemoryClient() as mem:
                stats = await mem.stats()
        except Exception as e:
            return JobResult(ok=False, detail=f"stats fetch failed: {describe_exception(e)}", changes_made=0)

        if not stats or "by_writer" not in stats:
            return JobResult(ok=True, detail="no stats data", changes_made=0)

        now = datetime.now(timezone.utc)
        cooldown = int(config.get("cooldown_seconds", 21600))
        default_threshold = int(config.get("default_threshold_seconds", 21600))

        # Load per-writer alert-cooldown map from app_settings.
        raw_last = await _get_setting(pool, "memory_stale_last_alerts", "{}")
        try:
            last_alerts: dict[str, str] = json.loads(raw_last) if raw_last else {}
            if not isinstance(last_alerts, dict):
                last_alerts = {}
        except (json.JSONDecodeError, TypeError):
            last_alerts = {}

        # Global threshold can also be overridden from app_settings for
        # back-compat with the pre-migration settings.
        try:
            default_threshold = int(
                await _get_setting(
                    pool, "memory_stale_threshold_seconds", str(default_threshold),
                )
            )
        except (ValueError, TypeError):
            # silent-ok: a non-numeric override keeps default_threshold (the
            # config default), so the staleness check still runs — just at the
            # default window rather than the operator's malformed value.
            pass

        runs = await load_writer_runs(pool)
        stale_writers: list[dict] = []
        alerts_fired: list[str] = []
        new_last_alerts = dict(last_alerts)

        for writer, data in stats["by_writer"].items():
            newest = data.get("newest")
            if newest is None:
                continue
            if hasattr(newest, "tzinfo") and newest.tzinfo is None:
                newest = newest.replace(tzinfo=timezone.utc)
            run = runs.get(writer)
            age_seconds = int((now - last_sign_of_life(newest, run)).total_seconds())

            # Per-writer threshold overrides the global one.
            raw = await _get_setting(pool, f"memory_stale_threshold_seconds_{writer}", "")
            try:
                explicit = int(raw) if raw else None
            except ValueError:
                # silent-ok: a non-numeric override falls back to the default
                # window, so the writer is still checked.
                explicit = None
            threshold = stale_after_seconds(explicit, default_threshold, run)

            if age_seconds <= threshold:
                continue

            stale_writers.append({
                "writer": writer,
                "age_seconds": age_seconds,
                "threshold": threshold,
                "count": int(data.get("count") or 0),
                "newest": newest.isoformat(),
            })

            # Cooldown check.
            last_iso = new_last_alerts.get(writer)
            should_alert = True
            if last_iso:
                try:
                    last_dt = datetime.fromisoformat(last_iso)
                    if last_dt.tzinfo is None:
                        last_dt = last_dt.replace(tzinfo=timezone.utc)
                    if (now - last_dt).total_seconds() < cooldown:
                        should_alert = False
                except ValueError:
                    # silent-ok: a corrupt stored cooldown timestamp fails OPEN
                    # (should_alert stays True), so the alert still fires — the
                    # safe direction for a monitoring job.
                    pass

            if not should_alert:
                continue

            # Audit event.
            try:
                from poindexter.services.audit_log import audit_log_bg
                audit_log_bg(
                    "memory_sync_stale", "check_memory_staleness_job",
                    {
                        "writer": writer,
                        "age_seconds": age_seconds,
                        "threshold_seconds": threshold,
                        "count": int(data.get("count") or 0),
                        "newest": newest.isoformat(),
                    },
                    severity="warning",
                )
            except Exception as e:
                # silent-ok: the operator-facing alert still goes out via the
                # Discord notify below (whose own failure IS surfaced as a
                # finding); only the audit-trail row is lost here, and audit_log_bg
                # is itself fire-and-forget background telemetry.
                logger.debug("[MEMORY_STALE] audit event failed: %s", describe_exception(e))

            # Discord ops-channel notification.
            try:
                from poindexter.services.integrations.operator_notify import notify_operator
                age_hours = age_seconds / 3600
                msg = (
                    f"[MEMORY STALE] nothing has read or embedded writer `{writer}` in "
                    f"{age_hours:.1f}h (threshold {threshold // 3600}h). "
                    f"{data.get('count', 0)} rows in pgvector, newest={newest.isoformat()}. "
                    f"Check /memory dashboard."
                )
                await notify_operator(msg, critical=False)
                alerts_fired.append(writer)
            except Exception as e:
                # This IS the alert path — a silent failure here means the
                # operator never learns the writer went stale. Surface it as a
                # finding (a different channel that persists to the Findings
                # board even when Discord itself is down) rather than a debug
                # log the prod level never ships.
                from poindexter.utils.findings import emit_finding
                emit_finding(
                    source="services.jobs.check_memory_staleness",
                    kind="memory_stale_notify_failed",
                    title=f"Stale-memory alert for '{writer}' could not reach Discord",
                    body=(
                        f"notify_operator raised {describe_exception(e)}. Writer "
                        f"'{writer}' is stale ({age_seconds // 3600}h, threshold "
                        f"{threshold // 3600}h) but the operator was not notified "
                        "via Discord."
                    ),
                    severity="info",
                    dedup_key=f"memory_stale_notify_failed:{writer}",
                    extra={"writer": writer, "age_seconds": age_seconds},
                )

            new_last_alerts[writer] = now.isoformat()

        # Persist updated cooldown state if anything changed.
        if new_last_alerts != last_alerts:
            try:
                await pool.execute(
                    "INSERT INTO app_settings (key, value) VALUES ($1, $2) "
                    "ON CONFLICT (key) DO UPDATE SET value = $2, updated_at = NOW()",
                    "memory_stale_last_alerts",
                    json.dumps(new_last_alerts),
                )
            except Exception as e:
                # The cooldown dedup map wasn't saved — the next run reads the
                # stale map and can re-alert (duplicate pages) or lose track of
                # what already fired. Surface it instead of a debug log.
                from poindexter.utils.findings import emit_finding
                emit_finding(
                    source="services.jobs.check_memory_staleness",
                    kind="memory_stale_state_persist_failed",
                    title="Stale-memory alert cooldown state was not persisted",
                    body=(
                        f"Writing memory_stale_last_alerts raised "
                        f"{describe_exception(e)}. The alert-cooldown map is not "
                        "saved, so the next run may re-send alerts already fired "
                        "or lose track of the cooldown window."
                    ),
                    severity="info",
                    dedup_key="memory_stale_state_persist_failed",
                    extra={"error_type": type(e).__name__},
                )

        return JobResult(
            ok=True,
            detail=f"{len(stale_writers)} stale writer(s), {len(alerts_fired)} alert(s) fired",
            changes_made=len(alerts_fired),
            metrics={"stale": stale_writers},
        )
