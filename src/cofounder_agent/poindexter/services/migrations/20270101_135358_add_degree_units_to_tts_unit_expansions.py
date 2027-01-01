"""Migration 20270101_135358_add_degree_units_to_tts_unit_expansions: add degree units to tts_unit_expansions

A Short about a coldplate (2026-12-30) was narrated from "0.0079°C/W" and the
voice said something Whisper heard as "0.007, 9G CCHW": no unit rule covered
degrees. ``settings_defaults.py`` now carries them, but a changed default never
reaches a row that already exists, so this adds the missing units to it. A unit
the operator already spells keeps the operator's spelling.
"""

from __future__ import annotations

import json
import logging

logger = logging.getLogger(__name__)

SETTING = "tts_unit_expansions"
UNITS = {
    "°C/W": "degrees Celsius per watt",
    "°C": "degrees Celsius",
    "°F": "degrees Fahrenheit",
}


async def up(pool) -> None:
    """Add the units that are missing. Safe to re-run."""
    async with pool.acquire() as conn:
        raw = await conn.fetchval("SELECT value FROM app_settings WHERE key = $1", SETTING)
        # Empty means "use the built-in map", which already has the units.
        try:
            current = json.loads(raw) if raw else None
        except json.JSONDecodeError:
            current = None
        if not isinstance(current, dict) or UNITS.keys() <= current.keys():
            logger.info("Migration add_degree_units_to_tts_unit_expansions: nothing to add")
            return
        await conn.execute(
            "UPDATE app_settings SET value = $2, updated_at = NOW() WHERE key = $1",
            SETTING, json.dumps({**UNITS, **current}, ensure_ascii=False),
        )
    logger.info("Migration add_degree_units_to_tts_unit_expansions: units added")


async def down(pool) -> None:
    """No-op: the units may since have been edited by the operator."""
    return
