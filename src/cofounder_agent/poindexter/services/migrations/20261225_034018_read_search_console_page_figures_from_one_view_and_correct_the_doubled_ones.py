"""Read Search Console page figures from one view, and correct the doubled ones.

Search Console sends each post's numbers twice: once for the page, and once
split by search query. Both land in ``external_metrics`` under the same slug,
and the per-post rollup added them together. Impressions and clicks came out
too high, and the average position gave a query shown once the same weight as
one shown 300 times (a post Google put at 13 was stored as 36). The SEO loop
picks which posts to rewrite, and judges the result, from those numbers.

``gsc_page_daily`` is now the one definition of "this post's day in search":
page rows only, web search only. ``MAX`` rather than ``SUM`` because an install
that registers both a domain and a URL-prefix property gets the same page from
each.

The stored figures are recomputed from the daily rows, which are all still
there: every ``post_performance`` snapshot over the 30 days before it was taken,
and every page-level SEO refresh over the 30 days before the refresh
(baseline) and the days after it (outcome). A row with no daily data to
recompute from keeps what it has.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

_VIEW_SQL = """
CREATE OR REPLACE VIEW gsc_page_daily AS
SELECT slug,
       date,
       COALESCE(MAX(metric_value) FILTER (WHERE metric_name = 'impressions'), 0) AS impressions,
       COALESCE(MAX(metric_value) FILTER (WHERE metric_name = 'clicks'), 0)      AS clicks,
       MAX(metric_value) FILTER (WHERE metric_name = 'position' AND metric_value > 0) AS position
FROM external_metrics
WHERE source = 'google_search_console'
  AND slug IS NOT NULL
  AND NOT (COALESCE(dimensions, '{}'::jsonb) ? 'query')
  AND COALESCE(dimensions->>'search_type', 'web') = 'web'
GROUP BY slug, date
"""

_SNAPSHOTS_SQL = """
UPDATE post_performance pp
   SET google_impressions  = f.impressions,
       google_clicks       = f.clicks,
       google_avg_position = f.position
  FROM (
    SELECT s.id,
           SUM(g.impressions)::int AS impressions,
           SUM(g.clicks)::int      AS clicks,
           SUM(g.position * g.impressions)
             / NULLIF(SUM(g.impressions) FILTER (WHERE g.position IS NOT NULL), 0) AS position
      FROM post_performance s
      JOIN gsc_page_daily g
        ON g.slug = s.slug
       AND g.date >  s.measured_at::date - 30
       AND g.date <= s.measured_at::date
     GROUP BY s.id
  ) f
 WHERE f.id = pp.id
"""

# {lo}/{hi} are the two fixed windows below, never input.
_REFRESH_SQL = """
UPDATE seo_opportunities o
   SET {prefix}_position = f.position,
       {prefix}_ctr      = f.ctr
  FROM (
    SELECT s.id,
           SUM(g.position * g.impressions)
             / NULLIF(SUM(g.impressions) FILTER (WHERE g.position IS NOT NULL), 0) AS position,
           ROUND(SUM(g.clicks) / SUM(g.impressions), 5) AS ctr
      FROM seo_opportunities s
      JOIN gsc_page_daily g
        ON g.slug = s.slug AND g.date > {lo} AND g.date <= {hi}
     WHERE s.target_query = '' AND s.refreshed_at IS NOT NULL
     GROUP BY s.id
    HAVING SUM(g.impressions) > 0
  ) f
 WHERE f.id = o.id
"""
_BASELINE_SQL = _REFRESH_SQL.format(
    prefix="baseline", lo="s.refreshed_at::date - 30", hi="s.refreshed_at::date"
)
_OUTCOME_SQL = _REFRESH_SQL.format(
    prefix="outcome", lo="s.refreshed_at::date", hi="s.outcome_measured_at::date"
)


async def up(pool) -> None:
    """Create the view, then recompute what was stored from the doubled sums."""
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute(_VIEW_SQL)
            snapshots = await conn.execute(_SNAPSHOTS_SQL)
            baselines = await conn.execute(_BASELINE_SQL)
            outcomes = await conn.execute(_OUTCOME_SQL)
    logger.info(
        "Migration 20261225_034018: snapshots %s, SEO baselines %s, outcomes %s",
        snapshots, baselines, outcomes,
    )


async def down(pool) -> None:
    """Drop the view. The corrected figures stay: the old ones were wrong."""
    async with pool.acquire() as conn:
        await conn.execute("DROP VIEW IF EXISTS gsc_page_daily")
