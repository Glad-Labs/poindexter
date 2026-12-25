"""integration_db: ``retention.downsample`` keeps every reading it deletes.

Until 2026-12-25 the cutoff fell mid-bucket. One run rolled up the first part
of an hour; the next found that hour already recorded, skipped it and deleted
the rest. Only a real Postgres shows it, so this runs the handler twice, one
hour apart, and counts the readings the rollup accounts for.
"""

from __future__ import annotations

import pytest
import pytest_asyncio

from poindexter.services.integrations.handlers.retention_downsample import downsample
from poindexter.services.integrations.retention_backlog import build_backlog_query

pytestmark = [
    pytest.mark.integration_db,
    pytest.mark.asyncio(loop_scope="session"),
]


def _policy(interval: str) -> dict:
    return {
        "name": "itest_ds", "table_name": "itest_ds_raw", "age_column": "ts", "config": {},
        "downsample_rule": {
            "keep_raw_days": 30, "rollup_table": "itest_ds_rollup", "rollup_interval": interval,
            "aggregations": [{"col": "v", "fn": "count", "as": "n"}],
        },
    }


@pytest_asyncio.fixture(loop_scope="session")
async def tables(test_pool):
    """Six hours of one reading a minute, the cutoff at half past an hour."""
    async with test_pool.acquire() as conn:
        await conn.execute("DROP TABLE IF EXISTS itest_ds_raw, itest_ds_rollup")
        await conn.execute("CREATE TABLE itest_ds_raw (ts timestamptz, v int)")
        await conn.execute("CREATE TABLE itest_ds_rollup (bucket_start timestamptz PRIMARY KEY, n bigint)")
        await conn.execute(
            """
            INSERT INTO itest_ds_raw
            SELECT date_trunc('hour', now() - interval '30 days') + g * interval '1 minute', 1
              FROM generate_series(-180, 179) g
            """
        )
    yield test_pool
    async with test_pool.acquire() as conn:
        await conn.execute("DROP TABLE IF EXISTS itest_ds_raw, itest_ds_rollup")


async def _an_hour_passes(pool) -> None:
    async with pool.acquire() as conn:
        await conn.execute("UPDATE itest_ds_raw SET ts = ts - interval '1 hour'")
        # Shifting adjacent hours one row at a time would trip the primary key.
        await conn.execute("ALTER TABLE itest_ds_rollup DROP CONSTRAINT itest_ds_rollup_pkey")
        await conn.execute("UPDATE itest_ds_rollup SET bucket_start = bucket_start - interval '1 hour'")
        await conn.execute("ALTER TABLE itest_ds_rollup ADD PRIMARY KEY (bucket_start)")


async def test_two_runs_an_hour_apart_account_for_every_deleted_reading(tables):
    deleted = 0
    for _ in range(2):
        deleted += (await downsample(None, site_config=None, row=_policy("1 hour"), pool=tables))["deleted"]
        await _an_hour_passes(tables)
    async with tables.acquire() as conn:
        counts = [r["n"] for r in await conn.fetch("SELECT n FROM itest_ds_rollup")]
    assert deleted >= 240
    assert set(counts) == {60}
    assert sum(counts) == deleted


async def test_the_interval_sets_the_bucket_and_a_healthy_pass_leaves_no_backlog(tables):
    out = await downsample(None, site_config=None, row=_policy("30 minutes"), pool=tables)
    query = build_backlog_query("downsample", _policy("30 minutes"))
    async with tables.acquire() as conn:
        counts = [r["n"] for r in await conn.fetch("SELECT n FROM itest_ds_rollup")]
        backlog = await conn.fetchval(query.sql, *query.params)
    assert set(counts) == {30} and sum(counts) == out["deleted"]
    assert backlog == 0
