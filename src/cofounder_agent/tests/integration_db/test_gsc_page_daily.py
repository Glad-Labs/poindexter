"""integration_db: a post's Search Console numbers are counted once.

Search Console sends each post's impressions for the page and again split by
search query, under one slug. Every reader of per-post figures goes through the
``gsc_page_daily`` view so the two are never added together. Real SQL
throughout; each test runs in ``test_txn`` and is rolled back.
"""

from __future__ import annotations

import datetime
import importlib
import json

import pytest

from poindexter.services.jobs.backfill_post_performance_gsc import BackfillPostPerformanceGscJob
from poindexter.services.jobs.measure_seo_refresh_outcomes import MeasureSeoRefreshOutcomesJob
from poindexter.services.jobs.rollup_post_performance import RollupPostPerformanceJob
from poindexter.services.seo.page_metrics import measure_page_since

pytestmark = [
    pytest.mark.integration_db,
    pytest.mark.asyncio(loop_scope="session"),
]

TODAY = datetime.datetime.now(datetime.UTC).date()
migration = importlib.import_module("poindexter.services.migrations.20261225_034018_read_search_console_page_figures_from_one_view_and_correct_the_doubled_ones")


class _TxnPool:
    def __init__(self, conn):
        self._conn = conn

    def acquire(self):
        return self

    async def __aenter__(self):
        return self._conn

    async def __aexit__(self, *a):
        return False


async def _day(conn, slug, days_ago, impressions, clicks, position, **dims):
    dims = {"site_url": "sc-domain:example.test", "search_type": "web", **dims}
    for name, value in (("impressions", impressions), ("clicks", clicks), ("position", position)):
        await conn.execute(
            "INSERT INTO external_metrics (source, metric_name, metric_value, date, slug, dimensions) "
            "VALUES ('google_search_console', $1, $2, $3, $4, $5::jsonb)",
            name, value, TODAY - datetime.timedelta(days=days_ago), slug, json.dumps(dims),
        )


async def _post(conn, slug):
    """A published post with two days of search data, as the tap stores it."""
    post_id = await conn.fetchval(
        "INSERT INTO posts (slug, title, status, published_at) "
        "VALUES ($1, $2, 'published', NOW() - INTERVAL '60 days') RETURNING id", slug, slug,
    )
    await _day(conn, slug, 3, 300, 6, 6.0)
    await _day(conn, slug, 4, 100, 2, 10.0)
    # The same impressions again, split by query. Google hides rare queries, so
    # the parts never add up to the page.
    await _day(conn, slug, 3, 200, 5, 5.0, query="common search")
    await _day(conn, slug, 3, 1, 0, 90.0, query="one-off search")
    # Image search, and the same page seen through a second property.
    await _day(conn, slug, 3, 50, 0, 40.0, search_type="image")
    await _day(conn, slug, 3, 300, 6, 6.0, site_url="https://www.example.test/")
    return post_id


async def test_rollup_counts_each_impression_once(test_txn):
    await _post(test_txn, "gpd-rollup")
    res = await RollupPostPerformanceJob().run(_TxnPool(test_txn), {})
    assert res.ok, res.detail
    row = await test_txn.fetchrow("SELECT * FROM post_performance WHERE slug = 'gpd-rollup'")
    assert row["google_impressions"] == 400
    assert row["google_clicks"] == 8
    # (6 x 300 + 10 x 100) / 400, not the average of every row.
    assert float(row["google_avg_position"]) == 7.0


async def test_backfill_gives_an_old_snapshot_its_own_window(test_txn):
    post_id = await _post(test_txn, "gpd-backfill")
    await _day(test_txn, "gpd-backfill", 95, 40, 1, 12.0)
    for days_ago in (0, 90):
        await test_txn.execute(
            "INSERT INTO post_performance (post_id, slug, google_impressions, measured_at) "
            "VALUES ($1, 'gpd-backfill', 0, NOW() - $2::int * INTERVAL '1 day')", post_id, days_ago,
        )
    res = await BackfillPostPerformanceGscJob().run(_TxnPool(test_txn), {})
    assert res.ok, res.detail
    rows = await test_txn.fetch(
        "SELECT google_impressions FROM post_performance WHERE slug = 'gpd-backfill' ORDER BY measured_at"
    )
    assert [r["google_impressions"] for r in rows] == [40, 400]


async def _refresh(conn, slug, post_id, *, days_ago, measured_days_ago=None):
    return await conn.fetchval(
        "INSERT INTO seo_opportunities (post_id, slug, tier, status, refreshed_at, "
        " baseline_position, baseline_ctr, outcome_position, outcome_measured_at) "
        "VALUES ($1, $2, 'low_ctr', 'refreshed', NOW() - $3::int * INTERVAL '1 day', 36.15, 0, 44, "
        " NOW() - $4::int * INTERVAL '1 day') RETURNING id",
        post_id, slug, days_ago, measured_days_ago,
    )


async def test_outcome_reads_only_the_days_after_the_refresh(test_txn):
    slug = "gpd-outcome"
    post_id = await _post(test_txn, slug)
    await _day(test_txn, slug, 25, 5000, 0, 60.0)  # before the refresh
    opp = await _refresh(test_txn, slug, post_id, days_ago=20)
    res = await MeasureSeoRefreshOutcomesJob().run(_TxnPool(test_txn), {})
    assert res.ok, res.detail
    row = await test_txn.fetchrow("SELECT * FROM seo_opportunities WHERE id = $1", opp)
    assert float(row["outcome_position"]) == 7.0
    assert float(row["outcome_ctr"]) == 0.02
    assert await measure_page_since(test_txn, slug=slug, since=TODAY) is None


async def test_migration_recomputes_stored_figures(test_txn):
    slug = "gpd-repair"
    post_id = await _post(test_txn, slug)
    await _day(test_txn, slug, 25, 200, 1, 13.0)  # five days before the refresh
    opp = await _refresh(test_txn, slug, post_id, days_ago=20, measured_days_ago=1)
    # gpd-no-data has no search data to recompute from, so it keeps what it has.
    await test_txn.execute(
        "INSERT INTO post_performance (post_id, slug, google_impressions, google_avg_position) "
        "VALUES ($1, 'gpd-repair', 9999, 50), ($1, 'gpd-no-data', 77, 5)", post_id,
    )

    await migration.up(_TxnPool(test_txn))
    await migration.up(_TxnPool(test_txn))  # safe to run twice

    row = await test_txn.fetchrow("SELECT * FROM seo_opportunities WHERE id = $1", opp)
    assert (float(row["baseline_position"]), float(row["baseline_ctr"])) == (13.0, 0.005)
    assert (float(row["outcome_position"]), float(row["outcome_ctr"])) == (7.0, 0.02)
    stored = dict(await test_txn.fetch(
        "SELECT slug, google_impressions FROM post_performance WHERE slug LIKE 'gpd-%'"
    ))
    assert stored == {"gpd-repair": 600, "gpd-no-data": 77}
