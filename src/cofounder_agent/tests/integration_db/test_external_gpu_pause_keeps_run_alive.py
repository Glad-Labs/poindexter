"""A run paused for an outside GPU workload survives BOTH reapers (2026-12-23).

A live run was cancelled by the brain's stuck-flow probe while it waited for a
game to release the render card, and the stale sweep then reset the task and
dropped its checkpoint. Two processes and two columns are involved, so this
runs the real wait loop and heartbeat against the real schema and asks each
reaper's own code what it sees:

- the probe reads ``last_progress_at`` (``_read_run_progress``);
- the sweep reads ``updated_at`` (``sweep_stale_tasks``).

Rows are committed through ``test_pool``, so each test deletes its own.
"""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock

import pytest

pytestmark = [
    pytest.mark.integration_db,
    pytest.mark.asyncio(loop_scope="session"),
]

STALL_MINUTES = 20
STALE_MINUTES = 30


async def _insert(pool, task_id: str) -> None:
    async with pool.acquire() as conn:
        await _delete_on(conn, task_id)
        await conn.execute(
            """
            INSERT INTO pipeline_tasks
                (task_id, task_type, topic, status, stage, style, tone,
                 target_length, retry_count, content_flow_run_id,
                 updated_at, last_progress_at)
            VALUES ($1, 'blog_post', 'integration_db: outside GPU pause',
                    'in_progress', 'render', 'technical', 'professional', 900,
                    0, $2, NOW() - INTERVAL '2 hours',
                    NOW() - INTERVAL '2 hours')
            """,
            task_id, f"run-{task_id}",
        )
        await conn.execute(
            "INSERT INTO checkpoints (thread_id, checkpoint_ns, checkpoint_id, checkpoint) "
            "VALUES ($1, '', 'c1', '{}'::jsonb)",
            task_id,
        )


async def _delete_on(conn, task_id: str) -> None:
    await conn.execute("DELETE FROM checkpoints WHERE thread_id = $1", task_id)
    await conn.execute("DELETE FROM pipeline_tasks WHERE task_id = $1", task_id)


async def _run_graph(pool, task_id: str, node) -> None:
    from poindexter.services import template_runner as tr

    class Graph:
        async def ainvoke(self, invoke_input, config):
            await asyncio.create_task(node())
            return {}

    await tr._ainvoke_with_content_heartbeat(
        Graph(), {}, {}, pool=pool, activity_id=None,
        interval_seconds=0.05, task_id=task_id,
    )


async def _probe_says_stuck(pool, task_id: str) -> bool:
    from poindexter.brain import prefect_stuck_flow_probe as probe

    holder = await probe._read_run_progress(pool, f"run-{task_id}")
    assert holder is not None and holder["minutes"] is not None
    return probe._running_is_stuck(
        age_minutes=120, flat_threshold_minutes=30, stall_minutes=STALL_MINUTES,
        holder=holder, running_run_count=1, exact_holder=True,
    )


async def _state(pool, task_id: str) -> tuple[str, int, int]:
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT status, retry_count, (SELECT count(*) FROM checkpoints "
            "WHERE thread_id = $1) AS cps FROM pipeline_tasks WHERE task_id = $1",
            task_id,
        )
    return row["status"], row["retry_count"], row["cps"]


async def test_paused_run_is_neither_cancelled_nor_swept(test_pool, monkeypatch) -> None:
    from poindexter.services import gpu_scheduler as gs
    from poindexter.services.tasks_db import TasksDatabase

    sc = MagicMock()
    sc.get.side_effect = lambda k, d=None: d
    sc.get_bool.return_value = True
    sc.get_int.side_effect = lambda k, d: {
        "gpu_gaming_confirm_checks": 1,
        "gpu_gaming_clear_checks": 1,
        "gpu_gaming_check_interval": 0,
    }.get(k, d)
    monkeypatch.setattr(gs, "_sc", lambda: sc)
    scheduler = gs.GPUScheduler()
    ends = asyncio.get_running_loop().time() + 0.5

    async def util() -> float:
        await asyncio.sleep(0.01)
        return 95.0 if asyncio.get_running_loop().time() < ends else 2.0

    scheduler._get_gpu_utilization = util  # type: ignore[method-assign]

    task_id = "outside-gpu-pause-alive"
    await _insert(test_pool, task_id)
    try:
        assert await _probe_says_stuck(test_pool, task_id) is True, "precondition"
        await _run_graph(test_pool, task_id, scheduler._wait_for_gaming_clear)

        assert await _probe_says_stuck(test_pool, task_id) is False
        await TasksDatabase(test_pool).sweep_stale_tasks(STALE_MINUTES, 3)
        assert await _state(test_pool, task_id) == ("in_progress", 0, 1)
    finally:
        async with test_pool.acquire() as conn:
            await _delete_on(conn, task_id)


async def test_hung_run_is_still_cancelled_then_reclaimed(test_pool) -> None:
    """Not paused, just hung: the probe still sees a stall, and once the run is
    dead and its heartbeat has aged out, the sweep still resets the task."""
    from poindexter.services.tasks_db import TasksDatabase

    task_id = "outside-gpu-pause-hung"
    await _insert(test_pool, task_id)
    try:
        await _run_graph(test_pool, task_id, lambda: asyncio.sleep(0.3))
        assert await _probe_says_stuck(test_pool, task_id) is True

        async with test_pool.acquire() as conn:
            await conn.execute(
                "UPDATE pipeline_tasks SET updated_at = NOW() - INTERVAL '31 minutes' "
                "WHERE task_id = $1", task_id,
            )
        await TasksDatabase(test_pool).sweep_stale_tasks(STALE_MINUTES, 3)
        assert await _state(test_pool, task_id) == ("pending", 1, 0)
    finally:
        async with test_pool.acquire() as conn:
            await _delete_on(conn, task_id)
