"""Migration: ollama_kv_cache_type matches what Ollama runs

The setting tells the VRAM guard how big Ollama's context cache is, and it was
seeded ``q8_0``. Ollama only uses an 8-bit cache when its server is started
with ``OLLAMA_KV_CACHE_TYPE=q8_0``; its own default is ``f16``, twice the size.
No start script in this repo sets the variable, so the guard under-counted the
cache by half. A changed default never reaches an existing row, so this moves
the row while it still holds the old default.

An operator who did start Ollama with ``q8_0`` can set the row back. Until
then the guard over-counts, which is the safe direction.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

KEY = "ollama_kv_cache_type"
OLD = "q8_0"
NEW = "f16"


async def up(pool) -> None:
    async with pool.acquire() as conn:
        result = await conn.execute(
            "UPDATE app_settings SET value = $3, updated_at = now() WHERE key = $1 AND value = $2",
            KEY, OLD, NEW,
        )
        logger.info("Migration ollama_kv_cache_type_matches_what_ollama_runs: %s", result)


async def down(pool) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE app_settings SET value = $2, updated_at = now() WHERE key = $1 AND value = $3",
            KEY, OLD, NEW,
        )
