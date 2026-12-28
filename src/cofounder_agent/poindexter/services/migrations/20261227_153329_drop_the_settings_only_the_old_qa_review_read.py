"""Migration 20261227_153329_drop_the_settings_only_the_old_qa_review_read: drop the settings only the old qa review read

``MultiModelQA.review()`` ran every QA check in one call until the ``qa.*``
atoms replaced it (#355). Nothing has called it since, and it is now deleted.
Three settings were read only there, so changing them did nothing:

- ``qa_web_factcheck_enabled``: the web fact-check is switched by its
  ``qa_gates`` row (``poindexter qa-gates disable web_factcheck``).
- ``content_validator_warning_qa_penalty``: a warning lowers the validator's
  own score, not the final one.
- ``qa_consistency_veto_threshold``: the consistency check can reject a draft
  only when its gate row says ``required_to_pass``.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

ORPHANED_KEYS = (
    "content_validator_warning_qa_penalty",
    "qa_consistency_veto_threshold",
    "qa_web_factcheck_enabled",
)


async def up(pool) -> None:
    """Delete the orphaned rows. Safe to re-run: a second pass deletes nothing."""
    async with pool.acquire() as conn:
        deleted = await conn.fetch(
            "DELETE FROM app_settings WHERE key = ANY($1::text[]) RETURNING key",
            list(ORPHANED_KEYS),
        )
    logger.info(
        "Migration drop_the_settings_only_the_old_qa_review_read: %d row(s) deleted",
        len(deleted),
    )


async def down(pool) -> None:
    """One-way. Nothing reads these keys, so re-creating them only adds orphans."""
    return
