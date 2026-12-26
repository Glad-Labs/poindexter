"""Unit tests for ``services/jobs/static_export_orphan_sweep.py``.

The janitor retires per-post JSONs whose slug is no longer published.
Outcomes worth pinning:

1. **Orphans present** — exported slugs not in the published set are each
   retired (R2 delete + ISR revalidate); published slugs are left alone.
2. **No orphans** — exported == published → nothing retired.
3. **Nothing exported** (or storage unconfigured → ``list_keys`` returns []) →
   ok, no-op.
4. **Missing ``_site_config``** → ok=False, no storage calls.
5. **max_per_run cap** — never retire more than the cap in one cycle; the
   remainder is reported, not silently dropped.
6. **DB query failure** → ok=False.
7. **No row at all** — a live file the database has no row for is kept and
   reported: after a restore it is the last copy of that post.

The DB pool and the two ``static_export_service`` helpers are mocked — no
real network, storage, or DB calls.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from poindexter.services.jobs.static_export_orphan_sweep import StaticExportOrphanSweepJob
from poindexter.services.site_config import SiteConfig

_EXPORTED = "poindexter.services.static_export_service._list_exported_post_slugs"
_FINDING = "poindexter.services.jobs.static_export_orphan_sweep.emit_finding"
_RETIRE = "poindexter.services.static_export_service._retire_slug"


def _make_pool(
    published_slugs, *, lost=(), fetch_error: Exception | None = None,
) -> Any:
    """asyncpg pool answering the job's two queries.

    The published-set query returns ``published_slugs``. The row lookup returns
    every orphan it is asked about except those in ``lost``.
    """
    conn = AsyncMock()
    if fetch_error is not None:
        conn.fetch = AsyncMock(side_effect=fetch_error)
    else:
        async def fetch(_query, *args):
            slugs = [s for s in args[0] if s not in lost] if args else published_slugs
            return [{"slug": s} for s in slugs]

        conn.fetch = fetch
    ctx = AsyncMock()
    ctx.__aenter__ = AsyncMock(return_value=conn)
    ctx.__aexit__ = AsyncMock(return_value=False)
    pool = MagicMock()
    pool.acquire = MagicMock(return_value=ctx)
    return pool


def _retired_slugs(retire_mock: AsyncMock) -> list[str]:
    """Pull the positional slug arg out of each _retire_slug call."""
    return [call.args[0] for call in retire_mock.await_args_list]


@pytest.mark.unit
class TestStaticExportOrphanSweep:

    @pytest.mark.asyncio
    async def test_retires_only_unpublished_slugs(self):
        pool = _make_pool(["alive-1", "alive-2"])
        exported = ["alive-1", "ghost-a", "alive-2", "ghost-b"]

        with patch(_EXPORTED, AsyncMock(return_value=exported)), patch(
            _RETIRE, AsyncMock()
        ) as retire:
            result = await StaticExportOrphanSweepJob().run(
                pool, {"_site_config": SiteConfig()}
            )

        assert result.ok is True
        assert result.changes_made == 2
        assert sorted(_retired_slugs(retire)) == ["ghost-a", "ghost-b"]
        # Published slugs must never be retired.
        assert "alive-1" not in _retired_slugs(retire)
        assert result.metrics["orphans_retired"] == 2
        assert result.metrics["published"] == 2
        assert result.metrics["exported"] == 4

    @pytest.mark.asyncio
    async def test_no_orphans_is_noop(self):
        pool = _make_pool(["a", "b"])
        with patch(_EXPORTED, AsyncMock(return_value=["a", "b"])), patch(
            _RETIRE, AsyncMock()
        ) as retire:
            result = await StaticExportOrphanSweepJob().run(
                pool, {"_site_config": SiteConfig()}
            )

        assert result.ok is True
        assert result.changes_made == 0
        retire.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_nothing_exported_returns_ok_noop(self):
        """list_keys returns [] when storage is empty OR unconfigured."""
        pool = _make_pool(["a"])
        with patch(_EXPORTED, AsyncMock(return_value=[])), patch(
            _RETIRE, AsyncMock()
        ) as retire:
            result = await StaticExportOrphanSweepJob().run(
                pool, {"_site_config": SiteConfig()}
            )

        assert result.ok is True
        assert result.changes_made == 0
        retire.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_missing_site_config_fails_loud(self):
        pool = _make_pool(["a"])
        with patch(_EXPORTED, AsyncMock()) as exported, patch(
            _RETIRE, AsyncMock()
        ) as retire:
            result = await StaticExportOrphanSweepJob().run(pool, {})

        assert result.ok is False
        assert "_site_config" in result.detail
        exported.assert_not_awaited()
        retire.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_max_per_run_caps_and_reports_remainder(self):
        pool = _make_pool([])  # nothing published → everything is an orphan
        exported = [f"ghost-{i}" for i in range(5)]

        with patch(_EXPORTED, AsyncMock(return_value=exported)), patch(
            _RETIRE, AsyncMock()
        ) as retire:
            result = await StaticExportOrphanSweepJob().run(
                pool, {"_site_config": SiteConfig(), "max_per_run": 2}
            )

        assert result.ok is True
        assert result.changes_made == 2
        assert len(_retired_slugs(retire)) == 2
        # The remainder must be surfaced, not silently dropped.
        assert "more remain" in result.detail

    @pytest.mark.asyncio
    async def test_an_empty_database_deletes_nothing(self):
        """The recovery case: the worker is up before the posts are back."""
        exported = [f"post-{i}" for i in range(60)]
        pool = _make_pool([], lost=exported)
        with patch(_EXPORTED, AsyncMock(return_value=exported)), patch(
            _RETIRE, AsyncMock()
        ) as retire, patch(_FINDING) as finding:
            result = await StaticExportOrphanSweepJob().run(
                pool, {"_site_config": SiteConfig()}
            )

        retire.assert_not_awaited()
        assert result.changes_made == 0
        assert result.metrics["unknown_kept"] == 60
        assert "kept 60" in result.detail
        kwargs = finding.call_args.kwargs
        assert kwargs["kind"] == "static_export_unknown_posts"
        assert "`post-0`" in kwargs["body"]
        assert "and 10 more" in kwargs["body"]

    @pytest.mark.asyncio
    async def test_a_lost_post_does_not_stop_a_real_takedown(self):
        pool = _make_pool(["alive"], lost=["lost"])
        with patch(_EXPORTED, AsyncMock(return_value=["alive", "ghost", "lost"])), patch(
            _RETIRE, AsyncMock()
        ) as retire, patch(_FINDING) as finding:
            await StaticExportOrphanSweepJob().run(pool, {"_site_config": SiteConfig()})

        assert _retired_slugs(retire) == ["ghost"]
        finding.assert_called_once()

    @pytest.mark.asyncio
    async def test_nothing_is_reported_when_every_orphan_has_a_row(self):
        pool = _make_pool(["alive"])
        with patch(_EXPORTED, AsyncMock(return_value=["alive", "ghost"])), patch(
            _RETIRE, AsyncMock()
        ), patch(_FINDING) as finding:
            await StaticExportOrphanSweepJob().run(pool, {"_site_config": SiteConfig()})
        finding.assert_not_called()

    @pytest.mark.asyncio
    async def test_db_failure_fails_loud(self):
        pool = _make_pool([], fetch_error=RuntimeError("boom"))
        with patch(_EXPORTED, AsyncMock()) as exported, patch(_RETIRE, AsyncMock()):
            result = await StaticExportOrphanSweepJob().run(
                pool, {"_site_config": SiteConfig()}
            )

        assert result.ok is False
        assert "DB query failed" in result.detail
        # Never touch storage when we can't read the source of truth.
        exported.assert_not_awaited()
