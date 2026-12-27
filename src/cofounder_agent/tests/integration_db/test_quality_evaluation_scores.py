"""The pipeline's quality scores reach ``quality_evaluations`` as measured.

Until 2026-12-26 the stage passed the seven dimension scores where the writer
did not look, and every row stored 0 for all of them. A mocked database service
could not see it: the stage and the writer were each right on their own terms.
"""

from __future__ import annotations

import uuid

import pytest

from poindexter.modules.content.stages.capture_training_data import CaptureTrainingDataStage
from poindexter.services.content_db import ContentDatabase
from poindexter.services.quality_models import (
    EvaluationMethod,
    QualityAssessment,
    QualityDimensions,
)

pytestmark = [
    pytest.mark.integration_db,
    pytest.mark.asyncio(loop_scope="session"),
]


async def test_scores_are_stored_including_a_perfect_one(test_pool):
    task_id = str(uuid.uuid4())
    result = QualityAssessment(
        dimensions=QualityDimensions(
            clarity=81.0, accuracy=72.5, completeness=100.0, relevance=64.0,
            seo_quality=55.0, readability=48.0, engagement=90.0,
        ),
        overall_score=72.9,
        passing=False,  # e.g. a truncated draft: the score alone would pass it
        feedback="ok",
        suggestions=["tighten"],
        evaluation_method=EvaluationMethod.PATTERN_BASED,
    )
    try:
        out = await CaptureTrainingDataStage().execute(
            {
                "task_id": task_id,
                "topic": "t",
                "content": "One two three four. Five six.",
                "quality_result": result,
                "database_service": ContentDatabase(test_pool),
            },
            {},
        )
        assert out.ok
        row = await test_pool.fetchrow(
            "SELECT clarity, accuracy, completeness, relevance, seo_quality, "
            "readability, engagement, passing, "
            "(context_data->'readability_metrics'->>'average_sentence_length')::float AS asl "
            "FROM quality_evaluations WHERE task_id = $1",
            task_id,
        )
        assert row is not None
        assert [float(v) for v in list(row)[:7]] == [81.0, 72.5, 100.0, 64.0, 55.0, 48.0, 90.0]
        assert row["passing"] is False
        assert row["asl"] == 3.0
    finally:
        await test_pool.execute("DELETE FROM quality_evaluations WHERE task_id = $1", task_id)
        await test_pool.execute(
            "DELETE FROM orchestrator_training_data WHERE execution_id = $1", task_id,
        )
