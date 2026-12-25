"""Add the youtube_search_terms tap, so the search terms reach the board.

The YouTube board's "Top YouTube search terms" table read
``youtube_traffic``'s ``traffic_source_detail`` and had been empty since it was
added on 2026-10-18: YouTube leaves that column blank for this channel (2,004
search rows, none with a term). The YouTube Analytics API returns the terms for
the same token, so this row runs ``tap.youtube_search_terms`` once a day and
stores a 90-day snapshot under its own ``source``.

Seeded ENABLED, like the three reporting rows: without YouTube set up the
handler is a quiet 0-record run. Idempotent on the ``external_taps.name``
UNIQUE key; an operator's own row with that name is kept.
"""

from __future__ import annotations

import json
import logging

logger = logging.getLogger(__name__)

NAME = "youtube_search_terms"
_SEEDED_BY = "migration add_the_youtube_search_terms_tap"

CONFIG: dict = {
    "window_days": 90,
    "lag_days": 2,
    "max_terms": 25,
    "metrics_mapping": {
        "search_terms": {
            "source": "youtube_search_terms",
            "date_field": "date",
            "metric_fields": ["views", "watch_time_minutes"],
            "dimension_fields": ["term", "window_days"],
        },
    },
}


async def up(pool) -> None:
    """Insert the tap row unless a row with that name already exists."""
    async with pool.acquire() as conn:
        status = await conn.execute(
            """
            INSERT INTO external_taps
                (name, handler_name, tap_type, target_table, record_handler,
                 schedule, config, state, enabled, metadata)
            VALUES ($1, 'youtube_search_terms', $1, 'external_metrics',
                    'external_metrics_writer', 'every 24 hours', $2::jsonb,
                    '{}'::jsonb, true, $3::jsonb)
            ON CONFLICT (name) DO NOTHING
            """,
            NAME,
            json.dumps(CONFIG),
            json.dumps({
                "seeded_by": _SEEDED_BY,
                "reason": "the bulk traffic report leaves YouTube search terms blank",
            }),
        )
        logger.info("Migration add_the_youtube_search_terms_tap: %s", status)


async def down(pool) -> None:
    """Remove the row only if this migration seeded it."""
    async with pool.acquire() as conn:
        await conn.execute(
            "DELETE FROM external_taps WHERE name = $1 AND metadata->>'seeded_by' = $2",
            NAME, _SEEDED_BY,
        )
