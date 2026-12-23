"""integration_db: the run-outcome count behind ``/api/health``, on real Postgres.

The brain's critical worker_error_rate probe pages on these two numbers. A
fake pool cannot tell a correct window or status filter from a wrong one, so
this runs the real statement against the baseline schema.

The tier shares one database per session and other tests commit rows, so each
test measures the CHANGE its own rows make inside ``test_txn`` (rolled back at
teardown), never an absolute count.
"""

from __future__ import annotations

import uuid

import pytest

from poindexter.services.tasks_db import TasksDatabase

pytestmark = [
    pytest.mark.integration_db,
    pytest.mark.asyncio(loop_scope="session"),
]

WINDOW = 24


class _TxnPool:
    """Lets pool-taking service methods run on the rolled-back test_txn."""

    def __init__(self, conn):
        self._conn = conn

    def acquire(self):
        return self

    async def __aenter__(self):
        return self._conn

    async def __aexit__(self, *a):
        return False


def _tasks(conn) -> TasksDatabase:
    db = TasksDatabase.__new__(TasksDatabase)
    db.pool = _TxnPool(conn)
    return db


async def _task(conn, status, *, created_hours_ago=1.0, completed_hours_ago=None):
    await conn.execute(
        """
        INSERT INTO pipeline_tasks
            (task_id, task_type, topic, status, stage, created_at, completed_at)
        VALUES ($1, 'blog_post', 'run outcome counts', $2, $2,
                NOW() - make_interval(secs => $3::float8 * 3600),
                CASE WHEN $4::float8 IS NULL THEN NULL
                     ELSE NOW() - make_interval(secs => $4::float8 * 3600) END)
        """,
        str(uuid.uuid4()), status, float(created_hours_ago), completed_hours_ago,
    )


async def _delta(conn, insert):
    db = _tasks(conn)
    before = await db.get_run_outcome_counts(WINDOW)
    await insert()
    after = await db.get_run_outcome_counts(WINDOW)
    return after[0] - before[0], after[1] - before[1]


async def test_outcomes_count_as_finished_and_only_failed_counts_as_failed(test_txn):
    async def insert():
        for status in TasksDatabase._RUN_OUTCOMES:
            if status != "failed":
                await _task(test_txn, status)
        await _task(test_txn, "failed", completed_hours_ago=0.5)
        await _task(test_txn, "failed", completed_hours_ago=2)

    assert await _delta(test_txn, insert) == (len(TasksDatabase._RUN_OUTCOMES) + 1, 2)


async def test_unfinished_and_set_aside_tasks_are_not_runs(test_txn):
    async def insert():
        for status in TasksDatabase._NOT_A_RUN_OUTCOME:
            await _task(test_txn, status)

    assert await _delta(test_txn, insert) == (0, 0)


async def test_rows_outside_the_window_are_not_counted(test_txn):
    async def insert():
        await _task(test_txn, "published", created_hours_ago=WINDOW + 2)
        await _task(test_txn, "failed", created_hours_ago=WINDOW + 30,
                    completed_hours_ago=WINDOW + 1)

    assert await _delta(test_txn, insert) == (0, 0)


async def test_a_failure_is_dated_by_when_it_failed_not_when_it_was_queued(test_txn):
    # Queued two days ago, gave up an hour ago ("Exceeded maximum retries
    # after stale sweep"): that failure belongs to this window.
    async def insert():
        await _task(test_txn, "failed", created_hours_ago=48, completed_hours_ago=1)

    assert await _delta(test_txn, insert) == (1, 1)


async def test_every_status_the_schema_allows_is_classified_exactly_once(test_txn):
    # Derived from the live check constraint, not from a list typed here: a
    # status added to the schema fails this until it is put in one tuple.
    import re

    definition = await test_txn.fetchval(
        "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
        "WHERE conname = 'pipeline_tasks_status_check'"
    )
    allowed = set(re.findall(r"'([a-z_]+)'::character varying", definition))
    assert len(allowed) >= 10, definition

    outcomes = set(TasksDatabase._RUN_OUTCOMES)
    not_outcomes = set(TasksDatabase._NOT_A_RUN_OUTCOME)
    assert outcomes & not_outcomes == set()
    assert outcomes | not_outcomes == allowed, {
        "unclassified": sorted(allowed - outcomes - not_outcomes),
        "not in the schema": sorted((outcomes | not_outcomes) - allowed),
    }
    assert "failed" in outcomes
