"""Migration 20261223_031449_drop_the_setting_for_the_unread_podcast_narration_sibling: drop the setting for the unread podcast narration sibling

``PodcastService.generate_episode`` used to run a second TTS pass per render
and write ``{post_id}-narration.mp3``, a body-only copy of the episode for
the video composer, gated by ``podcast_video_narration_sibling_enabled``.
Nothing has read that file since the task-keyed cutover: a video's narration
is rendered from its own script by ``media.render_narration``
(Glad-Labs/poindexter#1090 flagged it as a wasted TTS pass per call). The
code is removed in the same change; this drops the setting whose only reader
it was. ``last_read_at`` was NULL on prod, so no tuned value is lost.

The key is named explicitly (no LIKE pattern) so this can never widen to a
key that is still live.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

ORPHANED_KEY = "podcast_video_narration_sibling_enabled"


async def up(pool) -> None:
    """Delete the orphaned row. Safe to re-run: a second pass deletes nothing."""
    async with pool.acquire() as conn:
        deleted = await conn.fetch(
            "DELETE FROM app_settings WHERE key = $1 RETURNING key", ORPHANED_KEY,
        )
    logger.info(
        "Migration drop_the_setting_for_the_unread_podcast_narration_sibling: "
        "applied (%d row(s) deleted)",
        len(deleted),
    )


async def down(pool) -> None:
    """One-way. No code reads the key on either side of this migration, so
    re-creating the row would only put an orphan back."""
    return
