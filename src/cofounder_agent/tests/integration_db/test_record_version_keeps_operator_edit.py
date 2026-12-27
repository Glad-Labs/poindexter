"""An edit made while the pipeline is still finishing must survive.

``content.persist_task`` opens the draft for review; ``social.generate_drafts``
then runs for about 80 s before ``content.record_pipeline_version`` writes the
same row again. On 2026-12-27 that second write undid three body edits.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from poindexter.modules.content.atoms.content_record_pipeline_version import run as record_run
from poindexter.services.pipeline_db import PipelineDB

pytestmark = [
    pytest.mark.integration_db,
    pytest.mark.asyncio(loop_scope="session"),
]

_TASK = "task-keep-operator-edit"


async def _seed_task(conn) -> None:
    await conn.execute(
        "INSERT INTO pipeline_tasks (task_id, task_type, topic, status, stage, niche_slug) "
        "VALUES ($1, 'blog_post', 'topic', 'awaiting_approval', 'awaiting_approval', 'glad-labs')",
        _TASK,
    )


def _state(conn) -> dict:
    meta = {"preview_token": "tok"}
    return {
        "task_id": _TASK,
        "content": "pipeline body",
        "title": "Title",
        "featured_image_url": "https://img.example/x.png",
        "task_metadata": meta,
        "database_service": SimpleNamespace(pool=conn),
    }


async def test_operator_edit_survives_the_second_write(test_txn):
    await _seed_task(test_txn)
    await PipelineDB(test_txn).upsert_version(_TASK, {
        "title": "Title", "content": "pipeline body",
        "featured_image_url": "https://img.example/x.png",
        "metadata": {"preview_token": "tok"},
    })
    # The operator fixes the body and removes the featured image.
    await test_txn.execute(
        "UPDATE pipeline_versions SET content = 'edited body', featured_image_url = NULL "
        "WHERE task_id = $1", _TASK,
    )

    await record_run(_state(test_txn))

    row = await test_txn.fetchrow(
        "SELECT content, featured_image_url, stage_data->'metadata'->>'preview_token' AS token "
        "FROM pipeline_versions WHERE task_id = $1", _TASK,
    )
    assert dict(row) == {
        "content": "edited body", "featured_image_url": None, "token": "tok",
    }


async def test_missing_row_is_still_created(test_txn):
    await _seed_task(test_txn)
    await test_txn.execute("DELETE FROM pipeline_versions WHERE task_id = $1", _TASK)

    await record_run(_state(test_txn))

    assert await test_txn.fetchval(
        "SELECT content FROM pipeline_versions WHERE task_id = $1", _TASK,
    ) == "pipeline body"
