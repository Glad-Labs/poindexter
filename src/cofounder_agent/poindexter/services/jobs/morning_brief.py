"""MorningBriefJob — daily 7am consolidated digest of the prior 24h.

Posts a structured "what happened while I slept" summary to the
Discord ops channel via ``discord_ops_webhook_url``. Pings Telegram
only when criticals appeared overnight (failed tasks or critical-
severity alerts) so routine mornings stay quiet.

Sections in the brief:
1. Posts published in the last N hours
2. Posts entering ``awaiting_approval`` in the last N hours
3. Failed tasks with sample error messages
4. Alert counts per severity
5. Cost spent (cloud vs local-zero)
6. Open PRs >24h with green CI (from the brain's ``pr_staleness`` probe rows)
7. Brain probe failures from ``audit_log``

Config (``plugin.job.morning_brief``)
- ``enabled`` (default true)
- ``config.lookback_hours`` (default 24)
- ``config.telegram_critical_only`` (default true)
- ``config.max_message_chars`` (default 1800 — Discord 2000-char limit headroom)
"""

from __future__ import annotations

import logging
from typing import Any

from poindexter.plugins.job import JobResult
from poindexter.services.integrations.operator_notify import notify_operator
from poindexter.utils.exception_format import describe_exception

logger = logging.getLogger(__name__)


_DEFAULT_LOOKBACK_HOURS = 24
_DISCORD_MAX_CHARS = 1800


class MorningBriefJob:
    name = "morning_brief"
    description = "Daily morning brief — Discord digest + Telegram ping on overnight criticals"
    # 0 7 * * * = 07:00 operator-local (services/clock.py resolves the scheduler
    # timezone from app_settings.operator_timezone). Fires 7am in the operator's
    # zone; the informational morning_brief_hour_local key mirrors the hour.
    schedule = "0 7 * * *"
    idempotent = True

    async def run(self, pool: Any, config: dict[str, Any]) -> JobResult:
        # ---- Master switch ----
        # Read morning_brief_enabled directly from app_settings so the
        # operator can toggle the job from the dashboard without editing
        # the plugin config row. Defaults to true.
        enabled = await _read_bool_setting(pool, "morning_brief_enabled", True)
        if not enabled:
            return JobResult(ok=True, detail="disabled", changes_made=0)

        # ---- Webhook required up front ----
        # Per feedback_no_silent_defaults: don't silently swallow a missing
        # Discord webhook. Surface it as an explicit failure detail before
        # spending time gathering data we can't deliver.
        discord_url_configured = bool(
            await _read_setting(pool, "discord_ops_webhook_url", "")
        )
        if not discord_url_configured:
            logger.warning(
                "[morning_brief] discord_ops_webhook_url is empty; brief "
                "cannot be delivered"
            )
            return JobResult(
                ok=False,
                detail="discord_ops_webhook_url not configured",
                changes_made=0,
            )

        lookback_hours = int(
            config.get("lookback_hours")
            or await _read_int_setting(pool, "morning_brief_lookback_hours", _DEFAULT_LOOKBACK_HOURS)
            or _DEFAULT_LOOKBACK_HOURS
        )

        critical_only_default = await _read_bool_setting(
            pool, "morning_brief_telegram_critical_only", True,
        )
        telegram_critical_only = bool(
            config.get("telegram_critical_only", critical_only_default)
        )

        max_chars = int(config.get("max_message_chars", _DISCORD_MAX_CHARS))
        site_url = await _read_setting(pool, "site_url", "")

        # ---- Gather data in a small number of round-trips ----
        try:
            data = await _gather_brief_data(pool, lookback_hours)
        except Exception as exc:  # noqa: BLE001 — gather is best-effort
            logger.exception("[morning_brief] data gather failed: %s", describe_exception(exc))
            return JobResult(
                ok=False, detail=f"data gather failed: {describe_exception(exc)}", changes_made=0,
            )

        data["open_pr_count"] = await _gather_open_pr_count(pool, lookback_hours)

        # ---- Format (operator-local date header; store-UTC/present-local) ----
        from poindexter.services.clock import get_operator_tz

        tz = await get_operator_tz(pool)
        message = _format_brief(data, lookback_hours, site_url, max_chars, tz)

        # ---- Send Discord ----
        try:
            await notify_operator(message)
        except Exception as exc:  # noqa: BLE001 — surface but don't crash
            logger.exception("[morning_brief] Discord send failed: %s", describe_exception(exc))
            return JobResult(
                ok=False, detail=f"Discord send failed: {describe_exception(exc)}", changes_made=0,
            )

        # ---- Telegram tag rule ----
        criticals_present = (
            data["alerts_by_severity"].get("critical", 0) > 0
            or data["failed_tasks_count"] > 0
        )
        telegram_pinged = False
        if criticals_present and telegram_critical_only:
            try:
                await notify_operator(
                    _format_telegram_summary(data, lookback_hours),
                    critical=True,
                )
                telegram_pinged = True
            except Exception as exc:  # noqa: BLE001
                logger.warning("[morning_brief] Telegram ping failed: %s", describe_exception(exc))

        return JobResult(
            ok=True,
            detail=(
                f"sent brief — published={data['published_count']} "
                f"awaiting={data['awaiting_count']} failed={data['failed_tasks_count']} "
                f"telegram={'yes' if telegram_pinged else 'no'}"
            ),
            changes_made=1,
            metrics={
                "published_count": data["published_count"],
                "awaiting_count": data["awaiting_count"],
                "failed_tasks_count": data["failed_tasks_count"],
                "alerts_critical": data["alerts_by_severity"].get("critical", 0),
                "alerts_warning": data["alerts_by_severity"].get("warning", 0),
                "cost_cloud_usd": data["cost_cloud_usd"],
                "brain_probe_failures": data["brain_probe_failures"],
                "telegram_pinged": telegram_pinged,
            },
        )


# ---------------------------------------------------------------------------
# app_settings helpers — reading directly so the job stays usable even when
# SiteConfig is not in the DI seam (jobs run with a bare pool).
# ---------------------------------------------------------------------------


async def _read_setting(pool: Any, key: str, default: str) -> str:
    """Read ``app_settings[key]``, decrypting when ``is_secret=true``.

    Routes through ``plugins.secrets.get_secret`` so callers reading
    encrypted rows (e.g. ``discord_ops_webhook_url``) get plaintext
    instead of ``enc:v1:`` ciphertext. Mirrors the brain-side fix in
    ``poindexter/brain/alert_dispatcher.py`` for the same bug class.
    """
    from poindexter.plugins.secrets import get_secret
    try:
        val = await get_secret(pool, key)
    except Exception as exc:  # noqa: BLE001 — best-effort; degrade to default
        logger.debug("[morning_brief] setting %s fetch failed: %s", key, describe_exception(exc))
        return default
    return str(val) if val not in (None, "") else default


async def _read_bool_setting(pool: Any, key: str, default: bool) -> bool:
    raw = await _read_setting(pool, key, "")
    if raw == "":
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


async def _read_int_setting(pool: Any, key: str, default: int) -> int:
    raw = await _read_setting(pool, key, "")
    if raw == "":
        return default
    try:
        return int(raw)
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------------------
# Data gathering
# ---------------------------------------------------------------------------


async def _gather_brief_data(pool: Any, lookback_hours: int) -> dict[str, Any]:
    """Pull all 24h activity rollups in a small number of queries."""
    interval = f"{lookback_hours} hours"

    async with pool.acquire() as conn:
        # Posts published in the window.
        published_rows = await conn.fetch(
            """
            SELECT id, title, slug
            FROM posts
            WHERE status = 'published'
              AND published_at >= NOW() - ($1::text)::interval
            ORDER BY published_at DESC
            """,
            interval,
        )

        # Posts (content_tasks rows) entering awaiting_approval in the window.
        # Excludes auto-approved tasks per the spec — auto-approval is
        # captured by ``approval_status='auto_approved'`` on the row.
        awaiting_rows = await conn.fetch(
            """
            SELECT task_id, COALESCE(title, topic) AS title
            FROM content_tasks
            WHERE status = 'awaiting_approval'
              AND updated_at >= NOW() - ($1::text)::interval
              AND COALESCE(approval_status, '') <> 'auto_approved'
            ORDER BY updated_at DESC
            LIMIT 50
            """,
            interval,
        )

        # Failed tasks in the window with a sample of error messages.
        failed_rows = await conn.fetch(
            """
            SELECT task_id,
                   COALESCE(title, topic) AS title,
                   error_message
            FROM content_tasks
            WHERE status = 'failed'
              AND updated_at >= NOW() - ($1::text)::interval
            ORDER BY updated_at DESC
            LIMIT 25
            """,
            interval,
        )

        # Alerts grouped by severity.
        alert_rows = await conn.fetch(
            """
            SELECT COALESCE(severity, 'unknown') AS severity,
                   COUNT(*)                       AS count,
                   MODE() WITHIN GROUP (ORDER BY alertname) AS top_alertname
            FROM alert_events
            WHERE received_at >= NOW() - ($1::text)::interval
              AND status = 'firing'
            GROUP BY severity
            """,
            interval,
        )

        # Cost split — partition LLM inference calls into paid-cloud vs local by
        # the P1 write invariant (a local row is cost_usd=0; a genuinely-paid
        # cloud call is cost_usd>0), within the inference axis so electricity is
        # excluded by cost_type; electricity is reported separately below.
        #
        # History: the 2026-05-28 audit switched this to partition on the
        # local-provider name because local calls then carried a phantom
        # cost_usd>0 (a LiteLLM per-token estimate), which broke the natural
        # cost-based split. Two things have since flipped that predicate back:
        #   1. The dispatcher now writes cost_usd=0 for every local call
        #      (services/llm_providers/dispatcher.py::_record_dispatch_cost),
        #      so "cost>0 ⇒ paid" is correct again — electricity is attributed
        #      to the separate electricity_kwh column, not onto cost_usd.
        #   2. The 2026-05-16 LiteLLM cutover means local inference logs the
        #      router tag ('litellm', real model in `model`), so the old local-
        #      provider tag matched ZERO rows — every local call was miscounted
        #      as cloud.
        # Router-agnostic cost partition restored; see PR #2158 for the sibling
        # alert fix and docs/superpowers/specs/2026-06-21-cost-control-attribution-design.md.
        cost_row = await conn.fetchrow(
            """
            WITH inference AS (
                SELECT cost_usd
                FROM cost_logs
                WHERE created_at >= NOW() - ($1::text)::interval
                  AND COALESCE(cost_type, 'inference') = 'inference'
            )
            SELECT
                COALESCE(SUM(cost_usd) FILTER (
                    WHERE cost_usd > 0
                ), 0)::float AS cloud_usd,
                COUNT(*) FILTER (
                    WHERE cost_usd > 0
                )                                    AS cloud_calls,
                COUNT(*) FILTER (
                    WHERE cost_usd = 0
                )                                    AS local_calls
            FROM inference
            """,
            interval,
        )

        # Electricity-cost rows are reported separately. They're real
        # money (host PC power draw at $0.12/kWh-ish) but they're
        # operating cost, not LLM spend — the brief should call that out
        # so the "cloud cost" line isn't inflated.
        electricity_usd = (
            await conn.fetchval(
                """
                SELECT COALESCE(SUM(cost_usd), 0)::float
                FROM cost_logs
                WHERE created_at >= NOW() - ($1::text)::interval
                  AND provider = 'electricity'
                """,
                interval,
            )
            or 0.0
        )

        # Brain probe activity — old pattern was `brain.probe.%` which
        # matches zero rows in prod. Real probe events emit under
        # `probe.<name>` (e.g. `probe.compose_drift_ok`,
        # `probe.glitchtip_triage_cycle`), `probe_completed`, or
        # `brain.cycle_heartbeat`. Updated 2026-05-28 audit.
        brain_probe_failures = (
            await conn.fetchval(
                """
                SELECT COUNT(*)
                FROM audit_log
                WHERE timestamp >= NOW() - ($1::text)::interval
                  AND (event_type LIKE 'probe%' OR event_type = 'brain.cycle_heartbeat')
                  AND COALESCE(severity, '') IN ('error', 'critical', 'warning')
                """,
                interval,
            )
            or 0
        )

        brain_probe_cycles = (
            await conn.fetchval(
                """
                SELECT COUNT(*)
                FROM audit_log
                WHERE timestamp >= NOW() - ($1::text)::interval
                  AND (event_type LIKE 'probe%' OR event_type = 'brain.cycle_heartbeat')
                """,
                interval,
            )
            or 0
        )

    alerts_by_severity: dict[str, int] = {}
    top_alertname_by_severity: dict[str, str] = {}
    for row in alert_rows:
        sev = (row["severity"] or "unknown").lower()
        alerts_by_severity[sev] = int(row["count"] or 0)
        top = row.get("top_alertname") if hasattr(row, "get") else row["top_alertname"]
        if top:
            top_alertname_by_severity[sev] = top

    cost_cloud_usd = 0.0
    cost_cloud_calls = 0
    cost_local_calls = 0
    if cost_row is not None:
        cost_cloud_usd = float(cost_row["cloud_usd"] or 0.0)
        cost_cloud_calls = int(cost_row["cloud_calls"] or 0)
        cost_local_calls = int(cost_row["local_calls"] or 0)

    return {
        "published_count": len(published_rows),
        "published_rows": [dict(r) for r in published_rows],
        "awaiting_count": len(awaiting_rows),
        "awaiting_rows": [dict(r) for r in awaiting_rows],
        "failed_tasks_count": len(failed_rows),
        "failed_rows": [dict(r) for r in failed_rows],
        "alerts_by_severity": alerts_by_severity,
        "top_alertname_by_severity": top_alertname_by_severity,
        "cost_cloud_usd": cost_cloud_usd,
        "cost_cloud_calls": cost_cloud_calls,
        "cost_local_calls": cost_local_calls,
        "cost_electricity_usd": float(electricity_usd),
        "brain_probe_failures": int(brain_probe_failures),
        "brain_probe_cycles": int(brain_probe_cycles),
    }


async def _gather_open_pr_count(pool: Any, lookback_hours: int) -> int | None:
    """Open PRs past the staleness age with green CI, or ``None`` if unknown.

    The brain's ``pr_staleness`` probe already measures this hourly and writes
    it to ``audit_log``; the brief reads its newest row. It used to run ``gh``
    itself, with no token and no repo to run in, and printed the failure as
    "0" every morning. A newest row that is a failed pass, has no count, or
    is older than the window means unknown, never zero.
    """
    try:
        row = await pool.fetchrow(
            """
            SELECT event_type, details->>'waiting_green_prs' AS waiting
            FROM audit_log
            WHERE event_type IN ('probe.pr_staleness_cycle', 'probe.pr_staleness_failed')
              AND timestamp >= NOW() - ($1::text)::interval
            ORDER BY timestamp DESC
            LIMIT 1
            """,
            f"{lookback_hours} hours",
        )
        if (
            row is None
            or row["event_type"] != "probe.pr_staleness_cycle"
            or row["waiting"] is None
        ):
            return None
        return int(row["waiting"])
    except Exception as exc:  # noqa: BLE001 — one section must not cost the brief
        logger.warning("[morning_brief] open-PR count failed: %s", describe_exception(exc))
        return None


# ---------------------------------------------------------------------------
# Formatting
# ---------------------------------------------------------------------------


def _format_brief(
    data: dict[str, Any], lookback_hours: int, site_url: str, max_chars: int, tz: Any,
) -> str:
    from poindexter.services.clock import today_local

    today = today_local(tz).strftime("%Y-%m-%d")
    lines: list[str] = [f"\U0001F305 **Morning brief — {today}**", ""]

    # Published
    pub_count = data["published_count"]
    if pub_count:
        links = [
            _post_link(row["title"], row["slug"], site_url)
            for row in data["published_rows"][:5]
        ]
        suffix = f" (+{pub_count - 5} more)" if pub_count > 5 else ""
        lines.append(
            f"\U0001F4E4 **Published ({lookback_hours}h):** {pub_count} — "
            f"{', '.join(links)}{suffix}"
        )
    else:
        lines.append(f"\U0001F4E4 **Published ({lookback_hours}h):** 0")

    # Awaiting approval
    awaiting_count = data["awaiting_count"]
    if awaiting_count:
        top_title = (data["awaiting_rows"][0].get("title") or "<untitled>")[:80]
        lines.append(
            f"\U0001F4CB **Awaiting approval ({lookback_hours}h):** {awaiting_count} new — "
            f"top: \"{top_title}\""
        )
    else:
        lines.append(f"\U0001F4CB **Awaiting approval ({lookback_hours}h):** 0 new")

    # Alerts
    sev_counts = data["alerts_by_severity"]
    crit = sev_counts.get("critical", 0)
    warn = sev_counts.get("warning", 0)
    other = sum(v for k, v in sev_counts.items() if k not in ("critical", "warning"))
    if crit or warn or other:
        top_sev = "critical" if crit else ("warning" if warn else next(iter(sev_counts), ""))
        top_alert = data["top_alertname_by_severity"].get(top_sev, "")
        top_alert_count = sev_counts.get(top_sev, 0)
        top_str = (
            f" — top: {top_alert} × {top_alert_count}" if top_alert else ""
        )
        lines.append(
            f"⚠️ **Alerts ({lookback_hours}h):** {crit} critical, "
            f"{warn} warnings{top_str}"
        )
    else:
        lines.append(f"⚠️ **Alerts ({lookback_hours}h):** none")

    # Cost — cloud + local inference + electricity reported as three
    # distinct numbers so the "$X cloud" line can't include power draw
    # or local-Ollama estimates.
    cloud_usd = data["cost_cloud_usd"]
    cloud_calls = data["cost_cloud_calls"]
    local_calls = data["cost_local_calls"]
    elec_usd = data.get("cost_electricity_usd", 0.0)

    if cloud_calls or local_calls:
        cost_parts = []
        if cloud_calls:
            cost_parts.append(f"${cloud_usd:.2f} cloud ({cloud_calls} calls)")
        if local_calls:
            cost_parts.append(f"{local_calls} local calls")
        if elec_usd > 0:
            cost_parts.append(f"${elec_usd:.2f} electricity")
        lines.append(
            f"\U0001F4B5 **Cost ({lookback_hours}h):** " + ", ".join(cost_parts)
        )
    elif elec_usd > 0:
        # No LLM activity but power draw still logged.
        lines.append(
            f"\U0001F4B5 **Cost ({lookback_hours}h):** $0.00 LLM, "
            f"${elec_usd:.2f} electricity"
        )
    else:
        lines.append(
            f"\U0001F4B5 **Cost ({lookback_hours}h):** $0.00 (no activity)"
        )

    # Failed tasks
    failed_count = data["failed_tasks_count"]
    if failed_count:
        first = data["failed_rows"][0]
        sample = (first.get("error_message") or first.get("title") or "")[:80]
        lines.append(
            f"\U0001F41B **Failed tasks ({lookback_hours}h):** {failed_count} — "
            f"\"{sample}\""
        )
    else:
        lines.append(f"\U0001F41B **Failed tasks ({lookback_hours}h):** 0")

    # Open PRs
    open_pr_count = data.get("open_pr_count")
    lines.append(
        "\U0001F6E0 **Open PRs >24h with green CI:** "
        + ("unknown (no recent PR check)" if open_pr_count is None else str(open_pr_count))
    )

    # Brain probes
    failures = data["brain_probe_failures"]
    cycles = data["brain_probe_cycles"]
    if cycles:
        marker = "✅" if not failures else "⚠️"
        lines.append(
            f"{marker} **Brain probes:** {failures} failed across {cycles:,} cycles"
        )
    else:
        lines.append("✅ **Brain probes:** no probe activity recorded")

    out = "\n".join(lines)
    if len(out) > max_chars:
        out = out[: max_chars - 12] + "\n…(truncated)"
    return out


def _post_link(title: str, slug: str, site_url: str) -> str:
    """Render a Discord-flavored markdown link for a published post."""
    title_clean = (title or "<untitled>")[:60]
    if site_url and slug:
        return f"[{title_clean}]({site_url.rstrip('/')}/posts/{slug})"
    return f"\"{title_clean}\""


def _format_telegram_summary(data: dict[str, Any], lookback_hours: int) -> str:
    """Compact Telegram body — no Markdown links to keep clients happy."""
    crit = data["alerts_by_severity"].get("critical", 0)
    failed = data["failed_tasks_count"]
    parts = [f"Morning brief ({lookback_hours}h) — overnight criticals:"]
    if crit:
        top = data["top_alertname_by_severity"].get("critical", "")
        suffix = f" (top: {top})" if top else ""
        parts.append(f"- {crit} critical alerts{suffix}")
    if failed:
        sample = (data["failed_rows"][0].get("error_message") or "")[:80]
        parts.append(f"- {failed} failed tasks (e.g. \"{sample}\")")
    parts.append("Full brief in Discord #ops.")
    return "\n".join(parts)


