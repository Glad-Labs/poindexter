"""Migration 20261227_154934_drop_the_redis_cache_switch: drop the Redis cache switch

The in-app Redis cache was built at every worker start and never read or
written by anything after that: no route, service or job used it. It was off by
default, and the ``redis`` package it needed had already left the dependencies.
The module is deleted, so its switch has no reader.

``redis_url`` is a secret someone typed in, so its row stays.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

ORPHANED_KEYS = ("redis_enabled",)


async def up(pool) -> None:
    """Delete the orphaned row. Safe to re-run: a second pass deletes nothing."""
    async with pool.acquire() as conn:
        deleted = await conn.fetch(
            "DELETE FROM app_settings WHERE key = ANY($1::text[]) RETURNING key",
            list(ORPHANED_KEYS),
        )
    logger.info("Migration drop_the_redis_cache_switch: %d row(s) deleted", len(deleted))
