"""Query-level SEO opportunities: aim a refresh at the search a post is shown for.

The page-level analyzer (``striking_distance.py``) knows a post's total
impressions and average position, and nothing about WHICH searches produced
them. Its ``seo_opportunities`` rows carry ``target_query = ''``, so the
refresh's title/meta rewrite falls back to the post's own title as its keyword.

The Search Console tap also lands one row per (page, query, day). This module
reads those and writes a second kind of row: one per post, for the query that
post is shown for most without earning the click. The refresh then rewrites the
title and description toward a search people actually ran.

Measured on this install, 2026-12-22 (90 days, web search): "128k context
window" was shown 302 times at average position 7.7 with 0 clicks, "how indie
hackers actually make money" 224 times at 5.7 with 0 clicks. Those are page-1
rankings whose snippet nobody picks: the case a title rewrite can move.

A query row is told apart from a page row by ``target_query <> ''``. It keeps
the classifier's own tier names, because the same rule decides it.

Three filters, each for something the data showed:

- **Junk.** A row like ``8000-6400`` (a calculator sum), a repo path, a
  ``site:`` operator or a bare domain is an impression nobody will click.
  ``topic_sources/_filters.is_junk_search_query`` and ``permutation_clusters``
  are the same filters the query-gap topic source uses; one copy.
- **Position cap.** Past ``max_position`` the post has a ranking problem, and a
  title rewrite does not fix ranking ("best gpu for llm", position 36).
- **One query per post.** A post has one title. The query with the most clicks
  left on the table wins; the rest are not written.

Web search only: an image-search impression is not won by a title.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from poindexter.services.seo.striking_distance import classify_opportunity
from poindexter.services.topic_sources._filters import (
    is_junk_search_query,
    permutation_clusters,
)

logger = logging.getLogger(__name__)

# The app_settings key a query-targeted refresh task names as its gate's
# graduation threshold (see enqueue_seo_refreshes). Seeded 0 = never graduate.
QUERY_GRADUATION_SETTING = "seo.refresh.query_targets.auto_publish_after_clean_runs"


@dataclass(frozen=True)
class QueryTargetConfig:
    """Tunables for the query-level pass (``seo.query_targets.*``)."""

    window_days: int = 90
    min_impressions: float = 50.0
    max_position: float = 20.0
    permutation_min_variants: int = 5


def query_target_config(sc: Any) -> QueryTargetConfig:
    """Resolve the query-level tunables from site_config, defaulting per key."""
    d = QueryTargetConfig()
    if sc is None:
        return d
    return QueryTargetConfig(
        window_days=int(sc.get_float("seo.query_targets.window_days", d.window_days)),
        min_impressions=float(
            sc.get_float("seo.query_targets.min_impressions", d.min_impressions)
        ),
        max_position=float(
            sc.get_float("seo.query_targets.max_position", d.max_position)
        ),
        permutation_min_variants=int(
            sc.get_float(
                "seo.query_targets.permutation_min_variants",
                d.permutation_min_variants,
            )
        ),
    )


# One row per (post, query) over the window. Search Console reports position
# per day, so the window's position is weighted by that day's impressions: a
# plain average lets one impression at position 90 outvote 300 at position 6.
# The join to posts is what makes a row a refresh candidate at all — a query
# whose page is the home page or a category has no post to retitle.
#
# $1 window_days, $2 min_impressions, $3 since (date, or NULL for the window).
# With $3 set the window is "strictly after that date", which is how the
# outcome pass reads only what happened after a refresh.
_QUERY_METRICS_SQL = """
WITH daily AS (
    SELECT em.slug,
           em.dimensions->>'query' AS query,
           em.date,
           MAX(em.metric_value) FILTER (WHERE em.metric_name = 'impressions') AS impressions,
           MAX(em.metric_value) FILTER (WHERE em.metric_name = 'clicks')      AS clicks,
           MAX(em.metric_value) FILTER (WHERE em.metric_name = 'position')    AS position
    FROM external_metrics em
    WHERE em.source = 'google_search_console'
      AND em.dimensions ? 'query'
      AND em.dimensions->>'query' <> ''
      AND COALESCE(em.dimensions->>'search_type', 'web') = 'web'
      AND em.date > COALESCE(
            $3::date, (NOW() - ($1::int * INTERVAL '1 day'))::date
          )
    GROUP BY em.slug, em.dimensions->>'query', em.date
)
SELECT p.id AS post_id,
       d.slug,
       d.query,
       SUM(d.impressions) AS impressions,
       SUM(d.clicks)      AS clicks,
       SUM(d.position * d.impressions) FILTER (WHERE d.position > 0)
         / NULLIF(SUM(d.impressions) FILTER (WHERE d.position > 0), 0) AS position
FROM daily d
JOIN posts p ON p.slug = d.slug AND p.status = 'published'
WHERE ($4::text IS NULL OR (d.slug = $4 AND d.query = $5))
GROUP BY p.id, d.slug, d.query
HAVING SUM(d.impressions) >= $2
"""

# An open query row has no history: it was never queued or refreshed. When its
# query stops qualifying (the post's top query changed, the impressions aged
# out of the window) the row is removed, so the queue shows what the data says
# today. Rows that were queued, refreshed or dismissed are history and stay.
_PRUNE_STALE_OPEN_SQL = """
DELETE FROM seo_opportunities o
WHERE o.target_query <> ''
  AND o.status = 'open'
  AND NOT EXISTS (
      SELECT 1
      FROM unnest($1::uuid[], $2::text[]) AS keep(post_id, target_query)
      WHERE keep.post_id = o.post_id
        AND keep.target_query = o.target_query
  )
"""


def _metrics(row: Any) -> dict[str, Any]:
    impressions = int(row["impressions"] or 0)
    clicks = int(row["clicks"] or 0)
    position = float(row["position"]) if row["position"] is not None else None
    return {
        "impressions": impressions,
        "clicks": clicks,
        "ctr": (clicks / impressions) if impressions else 0.0,
        "position": position,
    }


def select_query_targets(
    rows: list[Any],
    thresholds: dict[str, float],
    cfg: QueryTargetConfig,
    *,
    brand_tokens: tuple[str, ...] = (),
) -> list[dict[str, Any]]:
    """Pick at most one target query per post from per-(post, query) rows.

    Pure. ``thresholds`` are the page-level classifier's; the three impression
    floors are replaced by ``cfg.min_impressions``, because a single query is a
    slice of a page's impressions and would never clear a page-sized floor.
    Returns upsert-ready dicts in the shape ``upsert_opportunities`` takes.
    """
    th = dict(thresholds)
    for key in (
        "push_min_impressions",
        "striking_min_impressions",
        "low_ctr_min_impressions",
    ):
        th[key] = cfg.min_impressions

    queries = [(r["query"] or "").strip() for r in rows]
    clustered = permutation_clusters(
        [q for q in queries if q], min_variants=cfg.permutation_min_variants
    )

    best: dict[Any, dict[str, Any]] = {}
    for r, query in zip(rows, queries, strict=True):
        if not query or query in clustered:
            continue
        if is_junk_search_query(query, brand_tokens=brand_tokens):
            continue
        m = _metrics(r)
        if m["position"] is None or m["position"] > cfg.max_position:
            continue
        opp = classify_opportunity(m, th)
        if opp is None:
            continue
        candidate = {
            "post_id": r["post_id"],
            "slug": r["slug"],
            "target_query": query,
            "tier": opp.tier,
            "position": m["position"],
            "impressions": m["impressions"],
            "ctr": round(m["ctr"], 5),
            "gap_score": round(opp.gap_score, 2),
        }
        held = best.get(r["post_id"])
        if held is None or (candidate["gap_score"], candidate["impressions"]) > (
            held["gap_score"],
            held["impressions"],
        ):
            best[r["post_id"]] = candidate
    return sorted(best.values(), key=lambda o: o["gap_score"], reverse=True)


async def analyze_query_targets(
    pool: Any,
    thresholds: dict[str, float],
    cfg: QueryTargetConfig,
    *,
    brand_tokens: tuple[str, ...] = (),
) -> tuple[list[dict[str, Any]], int]:
    """Read the per-(post, query) rows and pick each post's target query.

    Returns ``(targets, rows_scanned)``. ``rows_scanned`` is reported so a pass
    that read nothing (the tap stopped landing the query dimension) is visible
    as a zero rather than as a quiet "no opportunities". Pure read.
    """
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            _QUERY_METRICS_SQL, cfg.window_days, cfg.min_impressions, None, None, None
        )
    return (
        select_query_targets(rows, thresholds, cfg, brand_tokens=brand_tokens),
        len(rows),
    )


async def prune_stale_open_targets(pool: Any, targets: list[dict[str, Any]]) -> int:
    """Delete open query rows that are not in this run's ``targets``."""
    async with pool.acquire() as conn:
        result = await conn.execute(
            _PRUNE_STALE_OPEN_SQL,
            [t["post_id"] for t in targets],
            [t["target_query"] for t in targets],
        )
    try:
        return int(str(result).rsplit(" ", 1)[-1])
    except (TypeError, ValueError):
        return 0


async def measure_query_since(
    conn: Any, *, slug: str, query: str, since: Any
) -> dict[str, Any] | None:
    """One query's metrics for one post, strictly after ``since``.

    Returns None when Search Console has shown the post for that query zero
    times since — which is "nothing to measure", not a position of 0.
    """
    rows = await conn.fetch(_QUERY_METRICS_SQL, 0, 1, since, slug, query)
    if not rows:
        return None
    m = _metrics(rows[0])
    return m if m["impressions"] > 0 else None
