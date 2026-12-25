"""BackfillPostPerformanceGscJob — retro-populate google_* columns on existing snapshots.

Glad-Labs/poindexter#27 follow-up. Pre-existing post_performance rows
(322 of them at the time of this fix) were written before the GSC
LEFT JOIN was added to ``rollup_post_performance.py``, so they all
have ``google_impressions = 0`` / ``google_clicks = 0`` /
``google_avg_position = NULL`` despite ``external_metrics`` carrying
2,500+ rows of GSC data.

This pass fills snapshots that still read 0 impressions from the
``gsc_page_daily`` view: Search Console reports a day two or three days late,
so a new post's first snapshots are written before its numbers exist. Each
snapshot gets the window that ended on the day it was taken. Until 2026-12-25
every empty snapshot got the CURRENT window, which wrote this month's search
traffic onto last summer's rows.

## Config (``plugin.job.backfill_post_performance_gsc``)

- ``config.gsc_window_days`` (default 30): days of search data per snapshot.
  30 matches the rollup job's window.
- ``config.dry_run`` (default ``false``) — log what would change without
  writing.

## Runs once

The job is safe to re-run (idempotent — same SQL produces same result)
but operationally it's a one-shot. Default schedule is monthly so a
re-run happens automatically if/when GSC backfills land — and the
operator can disable the job entirely via ``plugin.job.backfill_post_performance_gsc.enabled``
in app_settings once they've verified the rollup is steady-state.
"""

from __future__ import annotations

import logging
from typing import Any

from poindexter.plugins.job import JobResult
from poindexter.utils.exception_format import describe_exception

logger = logging.getLogger(__name__)


class BackfillPostPerformanceGscJob:
    name = "backfill_post_performance_gsc"
    description = (
        "Retro-populate google_impressions/clicks/position on existing "
        "post_performance snapshots from external_metrics."
    )
    # Monthly cadence — the job is essentially a maintenance pass for
    # historical rows. The hot path (new snapshots) is handled by
    # rollup_post_performance directly.
    schedule = "every 30 days"
    idempotent = True

    async def run(self, pool: Any, config: dict[str, Any]) -> JobResult:
        gsc_window_days = int(config.get("gsc_window_days", 30) or 30)
        dry_run = bool(config.get("dry_run", False))

        try:
            async with pool.acquire() as conn:
                # Build the per-slug GSC aggregate first so we can both
                # report counts (dry_run) and apply the UPDATE. UPDATE FROM
                # against a CTE is the canonical Postgres pattern for
                # "patch many rows from a derived table".
                # Each snapshot gets the window that ended when IT was taken.
                aggregate_sql = """
                    WITH gsc AS (
                      SELECT
                        s.id,
                        SUM(g.impressions)::int AS google_impressions,
                        SUM(g.clicks)::int AS google_clicks,
                        SUM(g.position * g.impressions)
                          / NULLIF(SUM(g.impressions)
                              FILTER (WHERE g.position IS NOT NULL), 0)
                          AS google_avg_position
                      FROM post_performance s
                      JOIN gsc_page_daily g
                        ON g.slug = s.slug
                       AND g.date > s.measured_at::date - $1::int
                       AND g.date <= s.measured_at::date
                      WHERE COALESCE(s.google_impressions, 0) = 0
                      GROUP BY s.id
                      HAVING SUM(g.impressions) > 0
                    )
                """
                aggregate_count = await conn.fetchval(
                    aggregate_sql + " SELECT COUNT(*) FROM gsc",  # nosec B608  # literal CTE concatenation (aggregate_sql defined line 67), no user input
                    gsc_window_days,
                )
                aggregate_count = int(aggregate_count or 0)

                if dry_run:
                    return JobResult(
                        ok=True,
                        detail=(
                            f"DRY-RUN: would patch {aggregate_count} "
                            "post_performance rows"
                        ),
                        changes_made=0,
                    )

                result = await conn.execute(
                    aggregate_sql
                    + """
                    UPDATE post_performance pp
                       SET google_impressions = g.google_impressions,
                           google_clicks      = g.google_clicks,
                           google_avg_position = g.google_avg_position
                      FROM gsc g
                     WHERE pp.id = g.id
                    """,  # nosec B608  # literal CTE concatenation (aggregate_sql defined line 67), no user input
                    gsc_window_days,
                )

            # asyncpg returns "UPDATE <n>"
            try:
                updated = int(result.split()[-1])
            except (AttributeError, ValueError, IndexError):
                updated = 0

            logger.info(
                "[backfill_post_performance_gsc] patched %d post_performance "
                "rows (window=%dd)",
                updated, gsc_window_days,
            )
            return JobResult(
                ok=True,
                detail=f"patched {updated} post_performance rows",
                changes_made=updated,
            )
        except Exception as e:
            logger.warning(
                "[backfill_post_performance_gsc] backfill failed (non-fatal): %s",
                describe_exception(e), exc_info=True,
            )
            return JobResult(
                ok=False,
                detail=f"backfill failed: {describe_exception(e)}",
                changes_made=0,
            )
