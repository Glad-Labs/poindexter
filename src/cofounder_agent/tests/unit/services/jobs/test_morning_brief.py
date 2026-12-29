"""Unit tests for ``services/jobs/morning_brief.py``.

DB pool, Discord webhook, and the operator_notify integration are all
mocked at the module boundary — no real DB / HTTP / Telegram calls.
Focus: section formatting, Telegram-only-on-critical routing, the
disabled short-circuit, and the explicit failure when the Discord
webhook isn't configured (per ``feedback_no_silent_defaults``).
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from poindexter.services.jobs.morning_brief import MorningBriefJob

# ---------------------------------------------------------------------------
# Pool fakes
# ---------------------------------------------------------------------------


def _make_pool(
    *,
    settings: dict[str, str],
    published: list[dict] | None = None,
    awaiting: list[dict] | None = None,
    failed: list[dict] | None = None,
    alert_groups: list[dict] | None = None,
    cost_row: dict | None = None,
    brain_failures: int = 0,
    brain_cycles: int = 0,
    query_log: list[str] | None = None,
) -> Any:
    """Construct an asyncpg-pool-shaped MagicMock that returns canned rows.

    The job calls ``pool.fetchval(... key)`` for each app_settings read,
    then ``pool.acquire()`` once for the data-gather block. We dispatch
    each query inside the acquired connection by SQL substring.
    """
    settings = dict(settings)
    published = published or []
    awaiting = awaiting or []
    failed = failed or []
    alert_groups = alert_groups or []

    async def _settings_fetchval(query: str, *args: Any) -> Any:
        # The job's _read_setting calls SELECT value FROM app_settings WHERE key = $1
        if "FROM app_settings" in query and args:
            return settings.get(args[0])
        return None

    async def _settings_fetchrow(query: str, *args: Any) -> Any:
        # _read_setting now routes through plugins.secrets.get_secret which
        # does `SELECT value, is_secret FROM app_settings WHERE key = $1`.
        # Tests stay agnostic to encryption — non-secret rows behave the
        # same.
        if "FROM app_settings" in query and args:
            val = settings.get(args[0])
            if val is None:
                return None
            return {"value": val, "is_secret": False}
        return None

    pool = MagicMock()
    pool.fetchval = AsyncMock(side_effect=_settings_fetchval)
    pool.fetchrow = AsyncMock(side_effect=_settings_fetchrow)

    async def _conn_fetch(query: str, *args: Any) -> list[dict]:
        if query_log is not None:
            query_log.append(query)
        if "FROM posts" in query:
            return published
        if "status = 'awaiting_approval'" in query:
            return awaiting
        if "status = 'failed'" in query:
            return failed
        if "FROM alert_events" in query:
            return alert_groups
        return []

    async def _conn_fetchrow(query: str, *args: Any) -> dict | None:
        if query_log is not None:
            query_log.append(query)
        if "FROM cost_logs" in query:
            return cost_row
        return None

    async def _conn_fetchval(query: str, *args: Any) -> Any:
        if query_log is not None:
            query_log.append(query)
        if "FROM audit_log" in query and "severity" in query:
            return brain_failures
        if "FROM audit_log" in query:
            return brain_cycles
        return None

    conn = MagicMock()
    conn.fetch = AsyncMock(side_effect=_conn_fetch)
    conn.fetchrow = AsyncMock(side_effect=_conn_fetchrow)
    conn.fetchval = AsyncMock(side_effect=_conn_fetchval)
    ctx = MagicMock()
    ctx.__aenter__ = AsyncMock(return_value=conn)
    ctx.__aexit__ = AsyncMock(return_value=False)
    pool.acquire = MagicMock(return_value=ctx)
    return pool


# ---------------------------------------------------------------------------
# Contract
# ---------------------------------------------------------------------------


class TestContract:
    def test_has_required_attrs(self):
        job = MorningBriefJob()
        assert job.name == "morning_brief"
        assert job.schedule == "0 7 * * *"
        assert job.idempotent is True
        assert "morning brief" in job.description.lower()


# ---------------------------------------------------------------------------
# Happy path — every section populated, NO criticals → Telegram silent
# ---------------------------------------------------------------------------


class TestHappyPath:
    @pytest.mark.asyncio
    async def test_full_brief_no_criticals_does_not_ping_telegram(self):
        pool = _make_pool(
            settings={
                "morning_brief_enabled": "true",
                "discord_ops_webhook_url": "https://discord.example/webhook/abc",
                "morning_brief_telegram_critical_only": "true",
                "morning_brief_lookback_hours": "24",
                "site_url": "https://www.test-site.example.com",
            },
            published=[
                {"id": "p1", "title": "Indie devs guide", "slug": "indie-devs-guide"},
                {"id": "p2", "title": "Second post", "slug": "second-post"},
            ],
            awaiting=[
                {"task_id": "t1", "title": "AI Agent stack for indie devs"},
            ],
            # No criticals, no failed tasks — Telegram must stay silent.
            failed=[],
            alert_groups=[
                {"severity": "warning", "count": 5, "top_alertname": "noise_alert"},
            ],
            cost_row={"cloud_usd": 0.0, "cloud_calls": 0, "local_calls": 1440},
            brain_failures=0,
            brain_cycles=1440,
        )

        notify_mock = AsyncMock()

        with patch(
            "poindexter.services.jobs.morning_brief.notify_operator", new=notify_mock,
        ), patch(
            "poindexter.services.jobs.morning_brief._gather_open_pr_count",
            new=AsyncMock(return_value=0),
        ):
            job = MorningBriefJob()
            result = await job.run(pool, {})

        assert result.ok is True
        assert result.changes_made == 1
        assert result.metrics["telegram_pinged"] is False
        # Discord brief sent once; Telegram must NOT have been pinged (no criticals).
        assert notify_mock.call_count == 1
        assert notify_mock.call_args.kwargs.get("critical") is not True

        body = notify_mock.call_args.args[0]
        # All seven sections present.
        assert "Morning brief" in body
        assert "Published (24h):** 2" in body
        assert "Awaiting approval (24h):** 1 new" in body
        assert "AI Agent stack for indie devs" in body
        assert "Alerts (24h):** 0 critical, 5 warnings" in body
        # Cost line: fixture simulates an all-local day (1440 Ollama
        # calls, zero cloud). The pre-2026-05-28 brief said
        # "$0.00 cloud (local-only)"; the new format names the actual
        # number of local calls so operators can spot local LLM activity
        # gaps too — see PR fix(brief) for the audit.
        assert "Cost (24h):** 1440 local calls" in body
        assert "Failed tasks (24h):** 0" in body
        assert "Open PRs >24h with green CI:** 0" in body
        assert "Brain probes:** 0 failed across 1,440 cycles" in body
        # Markdown link for the published post used the site_url.
        assert "https://www.test-site.example.com/posts/indie-devs-guide" in body


# ---------------------------------------------------------------------------
# Critical path — failed tasks OR critical alerts → Telegram fires
# ---------------------------------------------------------------------------


class TestCriticalRouting:
    @pytest.mark.asyncio
    async def test_critical_alert_pings_telegram(self):
        pool = _make_pool(
            settings={
                "morning_brief_enabled": "true",
                "discord_ops_webhook_url": "https://discord.example/webhook/abc",
            },
            alert_groups=[
                {"severity": "critical", "count": 2, "top_alertname": "docker_port_forward_recovery_failed"},
                {"severity": "warning", "count": 7, "top_alertname": "stuck_task"},
            ],
            cost_row={"cloud_usd": 0.0, "cloud_calls": 0, "local_calls": 100},
        )

        notify_mock = AsyncMock()

        with patch(
            "poindexter.services.jobs.morning_brief.notify_operator", new=notify_mock,
        ), patch(
            "poindexter.services.jobs.morning_brief._gather_open_pr_count",
            new=AsyncMock(return_value=0),
        ):
            job = MorningBriefJob()
            result = await job.run(pool, {})

        assert result.ok is True
        assert result.metrics["telegram_pinged"] is True
        # Discord (no critical flag) + Telegram (critical=True) = 2 calls.
        assert notify_mock.call_count == 2
        # Last call is Telegram — critical kwarg must be True.
        _, kwargs = notify_mock.call_args
        assert kwargs.get("critical") is True
        msg = notify_mock.call_args.args[0]
        assert "critical" in msg.lower()
        assert "docker_port_forward_recovery_failed" in msg

    @pytest.mark.asyncio
    async def test_failed_task_pings_telegram_even_without_critical_alerts(self):
        pool = _make_pool(
            settings={
                "morning_brief_enabled": "true",
                "discord_ops_webhook_url": "https://discord.example/webhook/abc",
            },
            failed=[
                {"task_id": "t99", "title": "research run", "error_message": "research timeout on niche X"},
            ],
            cost_row={"cloud_usd": 0.0, "cloud_calls": 0, "local_calls": 0},
        )

        notify_mock = AsyncMock()

        with patch(
            "poindexter.services.jobs.morning_brief.notify_operator", new=notify_mock,
        ), patch(
            "poindexter.services.jobs.morning_brief._gather_open_pr_count",
            new=AsyncMock(return_value=0),
        ):
            job = MorningBriefJob()
            result = await job.run(pool, {})

        assert result.ok is True
        assert result.metrics["telegram_pinged"] is True
        # Discord (no critical flag) + Telegram (critical=True) = 2 calls.
        assert notify_mock.call_count == 2
        _, kwargs = notify_mock.call_args
        assert kwargs.get("critical") is True


# ---------------------------------------------------------------------------
# Disabled short-circuit — no DB queries, no webhooks, ok=True
# ---------------------------------------------------------------------------


class TestDisabled:
    @pytest.mark.asyncio
    async def test_disabled_returns_early_without_querying_postgres(self):
        # Track whether anything beyond the master-switch read touches
        # the pool. The job must short-circuit on master switch alone.
        fetchrow_calls: list[Any] = []

        async def _fetchrow(query: str, *args: Any) -> Any:
            fetchrow_calls.append(args)
            if args and args[0] == "morning_brief_enabled":
                return {"value": "false", "is_secret": False}
            # Anything else means we've leaked past the short-circuit.
            return None

        pool = MagicMock()
        pool.fetchrow = AsyncMock(side_effect=_fetchrow)
        # fetchval shouldn't be called at all post-fix — get_secret only
        # uses fetchrow + (for encrypted decrypt) fetchval. Disabled flag
        # is non-secret so the decrypt branch never fires.
        pool.fetchval = AsyncMock(
            side_effect=AssertionError("fetchval called when job is disabled"),
        )
        pool.acquire = MagicMock(
            side_effect=AssertionError("acquire() called when job is disabled"),
        )

        notify_mock = AsyncMock(
            side_effect=AssertionError("notify_operator called when job is disabled"),
        )

        with patch("poindexter.services.jobs.morning_brief.notify_operator", new=notify_mock):
            job = MorningBriefJob()
            result = await job.run(pool, {})

        assert result.ok is True
        assert result.detail == "disabled"
        assert result.changes_made == 0
        notify_mock.assert_not_called()
        # Only the master-switch read should have happened.
        assert all(
            args and args[0] == "morning_brief_enabled" for args in fetchrow_calls
        )


# ---------------------------------------------------------------------------
# Discord webhook missing — explicit failure, no silent swallow
# ---------------------------------------------------------------------------


class TestWebhookMissing:
    @pytest.mark.asyncio
    async def test_missing_webhook_returns_not_ok_with_explicit_detail(self):
        pool = _make_pool(
            settings={
                "morning_brief_enabled": "true",
                # No discord_ops_webhook_url at all.
            },
        )

        notify_mock = AsyncMock(
            side_effect=AssertionError("notify_operator called on missing-webhook path"),
        )

        with patch("poindexter.services.jobs.morning_brief.notify_operator", new=notify_mock):
            job = MorningBriefJob()
            result = await job.run(pool, {})

        assert result.ok is False
        assert "discord_ops_webhook_url" in result.detail
        assert "not configured" in result.detail
        assert result.changes_made == 0
        notify_mock.assert_not_called()


# ---------------------------------------------------------------------------
# Cost split — partition by the P1 write invariant, not the dead ollama tag
# ---------------------------------------------------------------------------


class TestCostPartitionSQL:
    """The cost split partitions inference rows by the P1 write invariant
    (local = ``cost_usd = 0``, paid cloud = ``cost_usd > 0``), NOT by the
    ``provider = 'ollama'`` tag that has matched zero rows since the 2026-05-16
    LiteLLM-router cutover (local inference now logs ``provider = 'litellm'``,
    with the real model in the ``model`` column). Regression guard for the
    drift fixed alongside PR #2158."""

    @pytest.mark.asyncio
    async def test_cost_split_partitions_on_cost_not_ollama_provider(self):
        queries: list[str] = []
        pool = _make_pool(
            settings={
                "morning_brief_enabled": "true",
                "discord_ops_webhook_url": "https://discord.example/webhook/abc",
            },
            cost_row={"cloud_usd": 0.0, "cloud_calls": 0, "local_calls": 5},
            query_log=queries,
        )

        with patch(
            "poindexter.services.jobs.morning_brief.notify_operator", new=AsyncMock(),
        ), patch(
            "poindexter.services.jobs.morning_brief._gather_open_pr_count",
            new=AsyncMock(return_value=0),
        ):
            await MorningBriefJob().run(pool, {})

        # The partition query is the one aliasing local_calls (the electricity
        # SUM is a separate, correctly-tagged provider='electricity' query).
        cost_sql = next((q for q in queries if "local_calls" in q), "")
        assert cost_sql, "morning_brief never ran the cloud/local partition query"
        # Router-agnostic partition on the write invariant, within the
        # inference axis (electricity already excluded by cost_type).
        assert "cost_usd > 0" in cost_sql
        assert "cost_usd = 0" in cost_sql
        assert "cost_type" in cost_sql and "inference" in cost_sql
        # The stale provider-name partition must never come back.
        assert "'ollama'" not in cost_sql


# ---------------------------------------------------------------------------
# Open PRs — read from the brain's pr_staleness rows, never a false zero
# ---------------------------------------------------------------------------


class TestOpenPRCount:
    @pytest.mark.parametrize(
        ("row", "shown"),
        [
            ({"event_type": "probe.pr_staleness_cycle", "waiting": "4"}, "4"),
            ({"event_type": "probe.pr_staleness_cycle", "waiting": "0"}, "0"),
            ({"event_type": "probe.pr_staleness_cycle", "waiting": None}, "unknown"),
            ({"event_type": "probe.pr_staleness_failed", "waiting": None}, "unknown"),
            (None, "unknown"),
            (RuntimeError("db down"), "unknown"),
        ],
    )
    @pytest.mark.asyncio
    async def test_the_brief_shows_the_probes_count_or_says_unknown(self, row, shown):
        pool = _make_pool(settings={
            "morning_brief_enabled": "true",
            "discord_ops_webhook_url": "https://discord.example/webhook/abc",
        })
        settings_fetchrow = pool.fetchrow.side_effect

        async def _fetchrow(query: str, *args: Any) -> Any:
            if "pr_staleness" in query:
                if isinstance(row, Exception):
                    raise row
                return row
            return await settings_fetchrow(query, *args)

        pool.fetchrow = AsyncMock(side_effect=_fetchrow)
        notify_mock = AsyncMock()
        with patch(
            "poindexter.services.jobs.morning_brief.notify_operator", new=notify_mock,
        ):
            result = await MorningBriefJob().run(pool, {})

        assert result.ok is True
        body = notify_mock.call_args_list[0].args[0]
        assert f"Open PRs >24h with green CI:** {shown}" in body
