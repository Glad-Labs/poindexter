"""Unit tests for ``services/jobs/probe_zero_reader_settings.py``.

The probe starts from app_settings keys with a NULL ``last_read_at`` past a grace
window, drops those a seed file defines or the package names, and emits a single advisory
``settings_zero_reader_keys`` finding (severity ``warn``) routed to Discord
ops. Glad-Labs/poindexter#756 item 3.

Pool mocked. ``emit_finding`` patched so we assert routing intent without
touching audit_log.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from poindexter.services.jobs.probe_zero_reader_settings import ProbeZeroReaderSettingsJob
from poindexter.services.site_config import SiteConfig

_MODULE = "poindexter.services.jobs.probe_zero_reader_settings"


def _make_pool(rows: list[dict] | None = None) -> Any:
    conn = AsyncMock()
    conn.fetch = AsyncMock(return_value=rows or [])
    ctx = AsyncMock()
    ctx.__aenter__ = AsyncMock(return_value=conn)
    ctx.__aexit__ = AsyncMock(return_value=False)
    pool = MagicMock()
    pool.acquire = MagicMock(return_value=ctx)
    return pool, conn


def _orphan(key: str, category: str = "general") -> dict:
    return {
        "key": key,
        "category": category,
        "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
    }


class TestProbeZeroReaderSettingsJob:
    async def test_emits_finding_when_orphans_exist(self):
        pool, _ = _make_pool([_orphan("dead_key_a"), _orphan("dead_key_b")])
        sc = SiteConfig()
        with patch(f"{_MODULE}.emit_finding") as mock_emit:
            result = await ProbeZeroReaderSettingsJob().run(
                pool, {"_site_config": sc}
            )
        assert result.ok is True
        mock_emit.assert_called_once()
        kwargs = mock_emit.call_args.kwargs
        assert kwargs["kind"] == "settings_zero_reader_keys"
        assert kwargs["severity"] == "warn"
        assert "dead_key_a" in kwargs["body"]
        assert kwargs["extra"]["count"] == 2
        assert "dead_key_a" in kwargs["extra"]["keys"]

    async def test_no_finding_when_no_orphans(self):
        pool, _ = _make_pool([])
        sc = SiteConfig()
        with patch(f"{_MODULE}.emit_finding") as mock_emit:
            result = await ProbeZeroReaderSettingsJob().run(
                pool, {"_site_config": sc}
            )
        assert result.ok is True
        mock_emit.assert_not_called()

    async def test_disabled_skips_query_and_finding(self):
        pool, conn = _make_pool([_orphan("dead_key")])
        sc = SiteConfig(initial_config={"settings_zero_reader_probe_enabled": "false"})
        with patch(f"{_MODULE}.emit_finding") as mock_emit:
            result = await ProbeZeroReaderSettingsJob().run(
                pool, {"_site_config": sc}
            )
        assert result.ok is True
        conn.fetch.assert_not_awaited()
        mock_emit.assert_not_called()

    async def test_grace_days_reach_the_query(self):
        for config, expected in (({}, 30), ({"settings_zero_reader_grace_days": "7"}, 7)):
            pool, conn = _make_pool([])
            sc = SiteConfig(initial_config=config)
            with patch(f"{_MODULE}.emit_finding"):
                await ProbeZeroReaderSettingsJob().run(pool, {"_site_config": sc})
            assert conn.fetch.await_args.args[1:] == (expected,)

    async def test_keys_the_code_accounts_for_are_not_reported(self):
        """Seeded, or built from a prefix the package reads: both stay unstamped."""
        pool, _ = _make_pool(
            [_orphan("daily_post_limit"), _orphan("persona.someone.voice"), _orphan("dead_key_a")]
        )
        with patch(f"{_MODULE}.emit_finding") as mock_emit:
            await ProbeZeroReaderSettingsJob().run(pool, {"_site_config": SiteConfig()})
        assert mock_emit.call_args.kwargs["extra"]["keys"] == ["dead_key_a"]

    async def test_no_finding_when_every_key_is_accounted_for(self):
        pool, _ = _make_pool([_orphan("daily_post_limit")])
        with patch(f"{_MODULE}.emit_finding") as mock_emit:
            result = await ProbeZeroReaderSettingsJob().run(pool, {"_site_config": SiteConfig()})
        assert result.ok is True
        mock_emit.assert_not_called()

    async def test_the_count_is_the_real_total_when_the_list_is_cut(self):
        """It used to give its own cap as the count: always 50."""
        pool, _ = _make_pool([_orphan(f"dead_key_{i}") for i in range(5)])
        sc = SiteConfig(initial_config={"settings_zero_reader_max_report": "2"})
        with patch(f"{_MODULE}.emit_finding") as mock_emit:
            await ProbeZeroReaderSettingsJob().run(pool, {"_site_config": sc})
        kwargs = mock_emit.call_args.kwargs
        assert kwargs["title"].startswith("5 ")
        assert kwargs["extra"] == {"count": 5, "keys": ["dead_key_0", "dead_key_1"]}
        assert "dead_key_1" in kwargs["body"]
        assert "dead_key_2" not in kwargs["body"]
        assert "and 3 more" in kwargs["body"]

    async def test_a_scan_that_read_nothing_is_a_failure(self):
        """Otherwise every unseeded key would be reported as dead."""
        pool, _ = _make_pool([_orphan("dead_key")])
        with (
            patch(f"{_MODULE}.package_sources", return_value=[]),
            patch(f"{_MODULE}.emit_finding") as mock_emit,
        ):
            result = await ProbeZeroReaderSettingsJob().run(pool, {"_site_config": SiteConfig()})
        assert result.ok is False
        mock_emit.assert_not_called()

    async def test_query_excludes_secrets_and_deprecated(self):
        pool, conn = _make_pool([])
        sc = SiteConfig()
        with patch(f"{_MODULE}.emit_finding"):
            await ProbeZeroReaderSettingsJob().run(pool, {"_site_config": sc})
        sql = conn.fetch.await_args.args[0].lower()
        assert "last_read_at is null" in sql
        assert "is_secret = false" in sql
        assert "deprecated" in sql

    async def test_dedup_key_is_stable(self):
        pool, _ = _make_pool([_orphan("dead_key")])
        sc = SiteConfig()
        with patch(f"{_MODULE}.emit_finding") as mock_emit:
            await ProbeZeroReaderSettingsJob().run(pool, {"_site_config": sc})
        # Stable dedup_key so the dispatcher collapses repeated 6-hourly fires
        # into one page rather than re-alerting every cycle.
        assert mock_emit.call_args.kwargs["dedup_key"] == "settings_zero_reader_keys"

    async def test_none_pool_returns_not_ok(self):
        sc = SiteConfig()
        result = await ProbeZeroReaderSettingsJob().run(None, {"_site_config": sc})
        assert result.ok is False
