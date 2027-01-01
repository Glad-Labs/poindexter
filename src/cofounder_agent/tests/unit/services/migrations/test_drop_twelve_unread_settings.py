"""The twelve settings retired 2027-01-01 are gone, and what replaced them is not.

``scripts/ci/settings_unread_seed_lint.py`` keeps an unread key out of the seeds.
This pins the migration itself.
"""

from __future__ import annotations

import importlib
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

import poindexter
from poindexter.services.settings_key_references import seeded_keys

MIGRATION = importlib.import_module(
    "poindexter.services.migrations.20270101_221340_drop_twelve_settings_no_code_reads"
)
SEEDED = seeded_keys(Path(poindexter.__file__).resolve().parent)


def test_the_retired_keys_are_in_no_seed_file() -> None:
    """A delete alone loses to the next boot's seeding."""
    assert len(set(MIGRATION.ORPHANED_KEYS)) == 12
    assert not SEEDED.intersection(MIGRATION.ORPHANED_KEYS)


@pytest.mark.parametrize(
    "key",
    [
        "video_render_min_real_source_ratio",
        "plugin.audio_gen_provider.stable-audio-open-1.0.default_duration_s",
        "plugin.audio_gen_provider.stable-audio-open-1.0.output_format",
        "pipeline_writer_unload_before_image_gen",
        "image_styles",
        "media_style_policy",
    ],
)
def test_the_named_replacement_is_still_seeded(key: str) -> None:
    assert key in SEEDED


async def test_up_deletes_exactly_those_keys() -> None:
    conn = AsyncMock()
    conn.fetch = AsyncMock(return_value=[])
    context = AsyncMock()
    context.__aenter__ = AsyncMock(return_value=conn)
    context.__aexit__ = AsyncMock(return_value=False)
    pool = MagicMock()
    pool.acquire = MagicMock(return_value=context)
    await MIGRATION.up(pool)
    sql, keys = conn.fetch.await_args.args
    assert sql.startswith("DELETE FROM app_settings WHERE key = ANY(")
    assert keys == list(MIGRATION.ORPHANED_KEYS)
