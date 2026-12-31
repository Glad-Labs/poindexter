"""Migration 20261231_012628_drop_seven_settings_nothing_reads_and_correct_three_posting_limit_descriptions: drop seven settings nothing reads, correct three descriptions

Changing any of the seven did nothing. What does the job now:

- ``hn_top_stories``, ``hn_min_score``: ``top_stories`` / ``min_score`` in the
  config of the niche's ``hackernews`` row in ``external_taps``.
- ``devto_per_page``, ``devto_top_days``, ``devto_min_reactions``,
  ``devto_tag``: the same names without the prefix, in its ``devto`` row.
- ``stage_timeout_draft``: the stage runner that read it is gone.

The three descriptions promised limits the code does not apply.
``daily_post_limit`` stops auto-publishing and has no say in generation.
``max_posts_per_day`` belongs to paced publishing, which no caller turns on.
``publish_spacing_hours`` only sets the console's suggested slot.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

ORPHANED_KEYS = (
    "devto_min_reactions",
    "devto_per_page",
    "devto_tag",
    "devto_top_days",
    "hn_min_score",
    "hn_top_stories",
    "stage_timeout_draft",
)

DESCRIPTIONS = {
    "daily_post_limit": (
        "Auto-publishing stops for the day once this many posts have gone live. "
        "Publishing by hand is not limited."
    ),
    "max_posts_per_day": (
        "Not in force: reserved for paced publishing, which nothing turns on yet. "
        "daily_post_limit is the limit on auto-publishing."
    ),
    "publish_spacing_hours": (
        "Hours after the last queued post that the console suggests for the next one. "
        "Not enforced."
    ),
}


async def up(pool) -> None:
    """Safe to re-run: the second pass deletes nothing and writes the same text."""
    async with pool.acquire() as conn:
        deleted = await conn.fetch(
            "DELETE FROM app_settings WHERE key = ANY($1::text[]) RETURNING key",
            list(ORPHANED_KEYS),
        )
        for key, description in DESCRIPTIONS.items():
            await conn.execute(
                "UPDATE app_settings SET description = $2 WHERE key = $1",
                key,
                description,
            )
    logger.info("Dropped %d setting(s) nothing reads", len(deleted))


async def down(pool) -> None:
    """One-way. Nothing reads these keys, so re-creating them only adds orphans."""
    return
