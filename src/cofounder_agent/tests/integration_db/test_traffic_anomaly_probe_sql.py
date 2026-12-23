"""integration_db: the brain's traffic-anomaly counts, on real Postgres.

The unit tests hand the probe two numbers. What matters is which rows the SQL
counts: flagged bot rows must move neither side of the comparison.

Rows are inserted inside ``test_txn`` (rolled back at teardown) and each test
measures the change they make; the tier shares one database.
"""

from __future__ import annotations

import uuid

import pytest

from poindexter.brain.health_probes import probe_traffic_anomaly

pytestmark = [
    pytest.mark.integration_db,
    pytest.mark.asyncio(loop_scope="session"),
]


async def _views(conn, n: int, *, is_bot: bool, hours_ago: float = 1.0) -> None:
    for _ in range(n):
        await conn.execute(
            """
            INSERT INTO page_views (path, slug, user_agent, is_bot, bot_reason, created_at)
            VALUES ($1, 'traffic-anomaly-probe', 'test-agent', $2, $3,
                    NOW() - make_interval(secs => $4::float8 * 3600))
            """,
            f"/posts/traffic-anomaly-probe-{uuid.uuid4().hex[:8]}",
            is_bot, "sweep:ua_distinct_paths" if is_bot else None, float(hours_ago),
        )


async def _numbers(conn) -> tuple[int, float]:
    row = await conn.fetchrow(
        """
        SELECT (SELECT COUNT(*) FROM page_views_human
                 WHERE created_at >= NOW() - INTERVAL '24 hours') AS last_24h,
               (SELECT COUNT(*) FROM page_views_human
                 WHERE created_at >= NOW() - INTERVAL '7 days') AS week
        """
    )
    return row["last_24h"], row["week"]


async def test_flagged_bot_rows_move_neither_side(test_txn):
    # Enough history that the probe is past its low-traffic floor.
    await _views(test_txn, 80, is_bot=False, hours_ago=72)
    before = await probe_traffic_anomaly(test_txn)
    assert "last_24h" in before and "drop_pct" in before, before

    await _views(test_txn, 150, is_bot=True, hours_ago=2)     # today's crawl
    await _views(test_txn, 600, is_bot=True, hours_ago=96)    # earlier crawls

    after = await probe_traffic_anomaly(test_txn)
    assert after["last_24h"] == before["last_24h"]
    assert after["daily_avg"] == before["daily_avg"]
    assert after["ok"] == before["ok"]


async def test_human_rows_are_what_it_counts(test_txn):
    await _views(test_txn, 80, is_bot=False, hours_ago=72)
    last_24h_0, week_0 = await _numbers(test_txn)

    await _views(test_txn, 7, is_bot=False, hours_ago=3)

    result = await probe_traffic_anomaly(test_txn)
    assert result["last_24h"] == last_24h_0 + 7
    assert result["daily_avg"] == round((week_0 + 7) / 7.0, 1)


async def test_a_crawlers_day_off_is_not_a_drop(test_txn):
    # The production shape: a crawler on most of the last week, away today,
    # human views steady. On raw rows this read as a 79% drop.
    for day in range(1, 7):
        await _views(test_txn, 120, is_bot=True, hours_ago=24 * day + 2)
        await _views(test_txn, 24, is_bot=False, hours_ago=24 * day + 2)
    await _views(test_txn, 24, is_bot=False, hours_ago=3)

    result = await probe_traffic_anomaly(test_txn)
    if result["last_24h"] == 24 and result["daily_avg"] == 24.0:
        # Only this test's rows are in the table: the exact case.
        assert result["ok"] is True
        assert "ANOMALY" not in result["detail"]
    # Other committed rows can only add human views to both sides; either
    # way no bot row may have been counted.
    assert result["daily_avg"] < 60
