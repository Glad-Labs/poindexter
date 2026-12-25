"""One post's Search Console numbers, for the days after a refresh.

Reads the ``gsc_page_daily`` view, the one definition of a post's day in
search. Reading ``external_metrics`` directly by slug gets every number twice:
the page's own rows, and the same impressions again split by search query.
"""

from __future__ import annotations

from datetime import date
from typing import Any

_SINCE_SQL = """
SELECT SUM(impressions)::int AS impressions,
       SUM(clicks)::int      AS clicks,
       SUM(position * impressions)
         / NULLIF(SUM(impressions) FILTER (WHERE position IS NOT NULL), 0) AS position
FROM gsc_page_daily
WHERE slug = $1 AND date > $2
"""


async def latest_search_day(conn: Any) -> date | None:
    """The newest day Search Console has reported for any post."""
    return await conn.fetchval("SELECT MAX(date) FROM gsc_page_daily")


async def measure_page_since(conn: Any, *, slug: str, since: date) -> dict[str, Any] | None:
    """A post's position and click rate strictly after ``since``.

    None when Search Console has not shown the post since, which is "nothing to
    measure", not a position of 0.
    """
    row = await conn.fetchrow(_SINCE_SQL, slug, since)
    if row is None or not row["impressions"]:
        return None
    impressions = int(row["impressions"])
    clicks = int(row["clicks"] or 0)
    return {
        "impressions": impressions,
        "clicks": clicks,
        "ctr": clicks / impressions,
        "position": float(row["position"]) if row["position"] is not None else None,
    }
