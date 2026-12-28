"""Migration 20261227_152858_drop_settings_and_the_topic_gate_nothing_reads: drop settings and the topic gate nothing reads

No code reads any of these keys. What used to read them:

- ``video_compositor``, ``video_slideshow_prompt_model``: the old slideshow
  video service.
- ``enabled_topic_sources``: replaced by per-niche ``external_taps`` rows.
- ``cli_post_approve_bulk_*``: a bulk-approve command that is gone.
- ``qa_fallback_writer_model``: the retired cross_model_qa stage.
- ``plugin.job.sync_affiliate_clicks.enabled`` / ``.interval_seconds``: nothing.
  A job is switched and timed by its one JSON row, ``plugin.job.<name>``, so
  turning the flat key off stopped nothing.
- ``topic_discovery_max_pending``, ``pipeline_gate_topic_decision``,
  ``approval_gate_topic_decision_reject_status``: only
  ``topic_proposal_service`` could hold a task at that gate, and nothing
  called it. No task was ever held there on prod.
- ``voice_agent_brain``: replaced by ``voice_agent_brain_mode``.

The keys are named one by one, so this can never widen to a live key.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

ORPHANED_KEYS = (
    "video_compositor",
    "video_slideshow_prompt_model",
    "enabled_topic_sources",
    "cli_post_approve_bulk_max_count",
    "cli_post_approve_bulk_require_confirm",
    "qa_fallback_writer_model",
    "plugin.job.sync_affiliate_clicks.enabled",
    "plugin.job.sync_affiliate_clicks.interval_seconds",
    "topic_discovery_max_pending",
    "pipeline_gate_topic_decision",
    "approval_gate_topic_decision_reject_status",
    "voice_agent_brain",
)


async def up(pool) -> None:
    """Delete the orphaned rows. Safe to re-run: a second pass deletes nothing."""
    async with pool.acquire() as conn:
        deleted = await conn.fetch(
            "DELETE FROM app_settings WHERE key = ANY($1::text[]) RETURNING key",
            list(ORPHANED_KEYS),
        )
    logger.info(
        "Migration drop_settings_and_the_topic_gate_nothing_reads: %d row(s) deleted",
        len(deleted),
    )


async def down(pool) -> None:
    """One-way. Nothing reads these keys, so re-creating them only adds orphans."""
    return
