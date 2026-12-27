"""Migration 20261226_230352_widen_quality_evaluation_scores_to_hold_100: let a score of 100 fit.

``quality_evaluations`` stores 0-100 scores in ``numeric(3,1)`` columns, whose
largest value is 99.9. That never failed because the seven dimension scores
were stored as 0 on every row until 2026-12-26 (the pipeline stage passed them
where ``create_quality_evaluation`` did not look). Now that the real scores are
written, a dimension scoring exactly 100 would overflow and lose the whole row.

``numeric(4,1)`` keeps the one decimal place. Raising the precision only changes
the catalog; no row is rewritten.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

_COLUMNS = (
    "overall_score",
    "clarity",
    "accuracy",
    "completeness",
    "relevance",
    "seo_quality",
    "readability",
    "engagement",
)


async def up(pool) -> None:
    """Widen every score column. Idempotent."""
    changes = ", ".join(f"ALTER COLUMN {c} TYPE numeric(4,1)" for c in _COLUMNS)
    async with pool.acquire() as conn:
        await conn.execute(f"ALTER TABLE quality_evaluations {changes}")
    logger.info("Migration %s: %d score columns widened", __name__, len(_COLUMNS))


async def down(pool) -> None:
    """One-way: narrowing would fail on any row that holds 100."""
    return
