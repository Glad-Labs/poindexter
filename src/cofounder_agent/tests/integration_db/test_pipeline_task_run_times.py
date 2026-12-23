"""integration_db: pipeline_tasks.started_at / completed_at, on real Postgres.

The operator console shows a run's elapsed and wall time from these two
columns. From the Prefect cutover (2026-05-16) to 2026-12-22 nothing wrote
``started_at`` (NULL on all 57 tasks of the previous 60 days) and
``completed_at`` was set only on failures and rejections, so every duration
read "—". A trigger now stamps both from the status transitions themselves
(migration ``20261223_004220``).

This drives the trigger through the statements production uses where that is
practical (the flow's claim, and ``TasksDatabase.update_task_status``, which
writes through the ``content_tasks`` compatibility view) and through the same
status writes otherwise. Each test owns its row inside ``test_txn``
(rolled back at teardown).
"""

from __future__ import annotations

import uuid
from unittest.mock import MagicMock

import pytest

from poindexter.services.tasks_db import TasksDatabase

pytestmark = [
    pytest.mark.integration_db,
    pytest.mark.asyncio(loop_scope="session"),
]


class _TxnPool:
    """Lets pool-taking code run on the rolled-back test_txn."""

    def __init__(self, conn):
        self._conn = conn

    def acquire(self):
        return self

    async def __aenter__(self):
        return self._conn

    async def __aexit__(self, *a):
        return False

    async def execute(self, *args):
        return await self._conn.execute(*args)


async def _task(conn, status="pending", *, oldest=False) -> str:
    task_id = f"run-times-{uuid.uuid4().hex[:12]}"
    await conn.execute(
        """
        INSERT INTO pipeline_tasks (task_id, task_type, topic, status, stage, created_at)
        VALUES ($1, 'blog_post', 'run times', $2, $2,
                CASE WHEN $3 THEN TIMESTAMPTZ '2000-01-01' ELSE NOW() END)
        """,
        task_id, status, oldest,
    )
    return task_id


async def _to(conn, task_id, status, **extra):
    sets = "".join(f", {col} = {expr}" for col, expr in extra.items())
    await conn.execute(
        f"UPDATE pipeline_tasks SET status = $2{sets} WHERE task_id = $1",  # noqa: S608 — test-authored columns
        task_id, status,
    )


async def _times(conn, task_id):
    row = await conn.fetchrow(
        "SELECT status, started_at, completed_at FROM pipeline_tasks WHERE task_id = $1",
        task_id,
    )
    return row["started_at"], row["completed_at"]


async def _age(conn, task_id, column, seconds):
    """Move a stamp into the past, without touching status (so no trigger)."""
    await conn.execute(
        f"UPDATE pipeline_tasks SET {column} = {column} - make_interval(secs => $2) "  # noqa: S608
        "WHERE task_id = $1",
        task_id, float(seconds),
    )


# --------------------------------------------------------------------------
# Starting
# --------------------------------------------------------------------------

async def test_the_flows_real_claim_stamps_the_start(test_txn):
    from poindexter.services.flows.content_generation import claim_pending_task

    task_id = await _task(test_txn, oldest=True)   # first in the claim's queue
    assert await _times(test_txn, task_id) == (None, None)

    db = MagicMock()
    db.pool = _TxnPool(test_txn)
    claimed = await claim_pending_task.fn(db)

    assert claimed is not None and claimed["task_id"] == task_id
    started, completed = await _times(test_txn, task_id)
    assert started is not None
    assert completed is None


@pytest.mark.parametrize("queued_as", ["pending", "rejected_retry"])
async def test_a_reclaim_is_a_new_run(test_txn, queued_as):
    task_id = await _task(test_txn)
    await _to(test_txn, task_id, "in_progress")
    await _to(test_txn, task_id, "rejected")            # first run finished
    first_start, first_finish = await _times(test_txn, task_id)
    assert first_start is not None and first_finish is not None
    await _age(test_txn, task_id, "started_at", 3600)

    await _to(test_txn, task_id, queued_as)             # back in the queue
    await _to(test_txn, task_id, "in_progress")         # claimed again

    started, completed = await _times(test_txn, task_id)
    assert started >= first_start                         # reset, not the aged value
    assert completed is None                              # the new run is in flight


async def test_resuming_after_a_gate_is_not_a_new_start(test_txn):
    task_id = await _task(test_txn)
    await _to(test_txn, task_id, "in_progress")
    await _age(test_txn, task_id, "started_at", 7200)
    started_before, _ = await _times(test_txn, task_id)

    await _to(test_txn, task_id, "awaiting_gate")
    assert (await _times(test_txn, task_id))[1] is None   # paused, not finished
    await _to(test_txn, task_id, "in_progress")           # gate approved

    started_after, completed = await _times(test_txn, task_id)
    assert started_after == started_before
    assert completed is None


async def test_a_task_inserted_already_running_gets_a_start(test_txn):
    task_id = await _task(test_txn, status="in_progress")
    started, completed = await _times(test_txn, task_id)
    assert started is not None and completed is None


# --------------------------------------------------------------------------
# Finishing
# --------------------------------------------------------------------------

@pytest.mark.parametrize(
    "outcome",
    ["awaiting_approval", "completed", "published", "rejected", "rejected_final", "failed",
     "dismissed", "cancelled"],
)
async def test_the_first_non_running_status_finishes_the_run(test_txn, outcome):
    task_id = await _task(test_txn)
    await _to(test_txn, task_id, "in_progress")
    assert (await _times(test_txn, task_id))[1] is None

    await _to(test_txn, task_id, outcome)

    started, completed = await _times(test_txn, task_id)
    assert completed is not None and completed >= started


async def test_a_gate_rejection_finishes_the_run(test_txn):
    task_id = await _task(test_txn)
    await _to(test_txn, task_id, "in_progress")
    await _to(test_txn, task_id, "awaiting_gate")
    await _to(test_txn, task_id, "dismissed")
    assert (await _times(test_txn, task_id))[1] is not None


@pytest.mark.parametrize("back_to", ["pending", "rejected_retry"])
async def test_a_return_to_the_queue_is_not_a_finish(test_txn, back_to):
    # The stale sweep and the registry release put a run back for another try.
    task_id = await _task(test_txn)
    await _to(test_txn, task_id, "in_progress")
    await _to(test_txn, task_id, back_to)
    assert (await _times(test_txn, task_id))[1] is None


async def test_a_task_that_never_ran_gets_neither_time(test_txn):
    task_id = await _task(test_txn)
    await _to(test_txn, task_id, "cancelled")
    assert await _times(test_txn, task_id) == (None, None)


# --------------------------------------------------------------------------
# A finish time does not move
# --------------------------------------------------------------------------

def _tasks(conn) -> TasksDatabase:
    db = TasksDatabase.__new__(TasksDatabase)
    db.pool = _TxnPool(conn)
    return db


async def test_the_real_status_writer_stamps_both_times_through_the_view(test_txn):
    # TasksDatabase.update_task_status is what approve, publish, the manual
    # routes and auto-publish call. It writes content_tasks, a view whose
    # INSTEAD OF trigger turns the write into one on pipeline_tasks.
    task_id = await _task(test_txn)
    db = _tasks(test_txn)

    assert await db.update_task_status(task_id, "in_progress") is not None
    started, completed = await _times(test_txn, task_id)
    assert started is not None and completed is None

    await db.update_task_status(task_id, "awaiting_approval")
    started_2, completed = await _times(test_txn, task_id)
    assert started_2 == started and completed is not None


async def test_publishing_days_later_keeps_the_runs_finish_time(test_txn):
    # The run ended when it reached review, not when the post went live.
    task_id = await _task(test_txn)
    await _to(test_txn, task_id, "in_progress")
    await _to(test_txn, task_id, "awaiting_approval")
    await _age(test_txn, task_id, "completed_at", 3 * 86400)
    _, finished = await _times(test_txn, task_id)

    db = _tasks(test_txn)
    await db.update_task_status(task_id, "approved")
    await db.update_task_status(task_id, "published")

    assert (await _times(test_txn, task_id))[1] == finished


async def test_an_explicit_finish_time_cannot_move_a_finished_run(test_txn):
    task_id = await _task(test_txn)
    await _to(test_txn, task_id, "in_progress")
    await _to(test_txn, task_id, "awaiting_approval")
    await _age(test_txn, task_id, "completed_at", 86400)
    _, finished = await _times(test_txn, task_id)

    await _to(test_txn, task_id, "archived", completed_at="NOW()")

    assert (await _times(test_txn, task_id))[1] == finished


async def test_a_row_from_before_the_trigger_still_takes_a_finish_time(test_txn):
    # Rows that finished before 2026-12-23 have no finish time. A later
    # statement that sets one itself is still honoured for them.
    task_id = await _task(test_txn, status="awaiting_approval")
    assert await _times(test_txn, task_id) == (None, None)

    await _to(test_txn, task_id, "published", completed_at="NOW()")

    started, completed = await _times(test_txn, task_id)
    assert started is None            # never recorded, and not invented
    assert completed is not None


async def test_statements_that_do_not_name_status_are_untouched(test_txn):
    # The trigger is UPDATE OF status: a heartbeat must not stamp anything.
    task_id = await _task(test_txn)
    await test_txn.execute(
        "UPDATE pipeline_tasks SET last_progress_at = NOW(), percentage = 40 WHERE task_id = $1",
        task_id,
    )
    assert await _times(test_txn, task_id) == (None, None)
