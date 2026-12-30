"""Migration 20261230_030215_drop_the_gpu_settings_only_the_old_setup_script_filled_in: drop gpu_name and gpu_vram_gb

The old hardware-detection script was meant to fill these in and is deleted: it
wrote the card's name to a different key, and recommended models the pipeline
does not use. The worker copied both into its ``capability_registry`` row,
which nothing reads. ``gpu_model`` is a separate, live setting and stays.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

ORPHANED_KEYS = ("gpu_name", "gpu_vram_gb")


async def up(pool) -> None:
    """Delete the orphaned rows. Safe to re-run: a second pass deletes nothing."""
    async with pool.acquire() as conn:
        deleted = await conn.fetch(
            "DELETE FROM app_settings WHERE key = ANY($1::text[]) RETURNING key",
            list(ORPHANED_KEYS),
        )
    logger.info(
        "Migration drop_the_gpu_settings_only_the_old_setup_script_filled_in: %d row(s) deleted",
        len(deleted),
    )
