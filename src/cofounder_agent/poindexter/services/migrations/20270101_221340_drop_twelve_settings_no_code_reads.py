"""Migration 20270101_221340_drop_twelve_settings_no_code_reads: drop twelve settings no code reads

Changing any of them did nothing. What does the job now:

- ``video_render_min_shot_ratio``: ``video_render_min_real_source_ratio``.
- ``stable_audio_open_default_duration_s``, ``stable_audio_open_output_format``:
  ``plugin.audio_gen_provider.stable-audio-open-1.0.default_duration_s`` and
  ``.output_format``.
- ``glitchtip_api_token``: ``glitchtip_triage_api_token``.
- ``morning_brief_hour_local``: the schedule in the ``plugin.job.morning_brief`` row.
- ``preferred_ai_video_style``: ``image_styles`` and ``media_style_policy``.
- ``default_workflow_gates``: the ``pipeline_gate_<name>`` switches.
- ``grafana_user``: the ``GRAFANA_USER`` environment variable.
- ``pipeline_explicit_writer_unload_before_image_gen``:
  ``pipeline_writer_unload_before_image_gen``.
- ``use_prefect_orchestration``: Prefect is the only way a task runs.
- ``seo.refresh.scope``, ``cli_post_create_idempotency_strategy``: each had one
  value, for choices that were never built.

``scripts/ci/settings_unread_seed_lint.py`` stops a new one being seeded.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

ORPHANED_KEYS = (
    "cli_post_create_idempotency_strategy",
    "default_workflow_gates",
    "glitchtip_api_token",
    "grafana_user",
    "morning_brief_hour_local",
    "pipeline_explicit_writer_unload_before_image_gen",
    "preferred_ai_video_style",
    "seo.refresh.scope",
    "stable_audio_open_default_duration_s",
    "stable_audio_open_output_format",
    "use_prefect_orchestration",
    "video_render_min_shot_ratio",
)


async def up(pool) -> None:
    """Safe to re-run: the second pass deletes nothing."""
    async with pool.acquire() as conn:
        deleted = await conn.fetch(
            "DELETE FROM app_settings WHERE key = ANY($1::text[]) RETURNING key",
            list(ORPHANED_KEYS),
        )
    logger.info("Dropped %d setting(s) no code reads", len(deleted))


async def down(pool) -> None:
    """One-way. Nothing reads these keys, so re-creating them only adds orphans."""
    return
