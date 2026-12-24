"""A run paused for an outside GPU workload is alive, and says so.

2026-12-23: news Short task ``b80d939e`` rendered its script and narration,
then ``gpu.lock`` paused it because a game was on the render card. The pause
moves no graph node, so ``pipeline_tasks.last_progress_at`` stood still and the
brain's stuck-flow probe cancelled the live run after 20 minutes, twice. With
the run dead its ``updated_at`` heartbeat stopped too, and 30 minutes later the
stale sweep reset the task and dropped its checkpoint. Each reset paid for the
script and narration again.

These tests drive the real wait loop inside the real heartbeat sidecar, so the
two halves are pinned together: the scheduler says "this run is paused", and
the sidecar turns that into the sign of life the probe reads.
"""

from __future__ import annotations

import asyncio
import re
from datetime import UTC, datetime, timedelta
from typing import Any, TypedDict
from unittest.mock import AsyncMock, MagicMock

import pytest

from poindexter.services import gpu_scheduler as gs
from poindexter.services import template_runner as tr
from poindexter.services.tasks_db import TasksDatabase

pytestmark = pytest.mark.asyncio

TASK_ID = "b80d939e-055f-407c-8713-e96860aeb006"


class _Row:
    """One ``pipeline_tasks`` row behind just enough of asyncpg's surface."""

    def __init__(self, *, minutes_old: int) -> None:
        old = datetime.now(UTC) - timedelta(minutes=minutes_old)
        self.updated_at = old
        self.last_progress_at = old
        self.status = "in_progress"
        self.progress_stamps = 0
        self.checkpoint_deletes: list[str] = []

    # -- pool / connection / transaction ------------------------------------
    def acquire(self):
        return self

    def transaction(self):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    # -- queries ------------------------------------------------------------
    async def fetchrow(self, sql: str, *args: Any):
        if "SET updated_at = NOW()" in sql:  # heartbeat_task
            self.updated_at = datetime.now(UTC)
            return {"task_id": args[0]}
        raise AssertionError(f"unexpected fetchrow: {sql}")

    async def fetch(self, sql: str, *args: Any):
        if "t.updated_at < $1" in sql:  # the sweep's staleness test
            stale = self.status == "in_progress" and self.updated_at < args[0]
            return (
                [{"task_id": TASK_ID, "retry_count": 0, "has_qa_approved_snapshot": False}]
                if stale
                else []
            )
        raise AssertionError(f"unexpected fetch: {sql}")

    async def fetchval(self, sql: str, *args: Any):
        return True

    async def execute(self, sql: str, *args: Any) -> str:
        if "last_progress_at = NOW()" in sql:
            self.last_progress_at = datetime.now(UTC)
            self.progress_stamps += 1
        elif "status = 'pending'" in sql:
            self.status = "pending"
        elif m := re.search(r"DELETE FROM (checkpoint\w*)", sql):
            self.checkpoint_deletes.append(m.group(1))
        return "UPDATE 1"

    def progress_age_s(self) -> float:
        return (datetime.now(UTC) - self.last_progress_at).total_seconds()


@pytest.fixture
def findings(monkeypatch):
    emitted: list[dict[str, Any]] = []
    monkeypatch.setattr(
        "poindexter.utils.findings.emit_finding", lambda **kw: emitted.append(kw)
    )
    return emitted


@pytest.fixture
def scheduler(monkeypatch):
    """A scheduler with the outside-workload wait ON and fast check intervals."""
    settings: dict[str, int] = {
        "gpu_gaming_confirm_checks": 1,
        "gpu_gaming_clear_checks": 1,
        "gpu_gaming_check_interval": 0,
    }
    sc = MagicMock()
    sc.get.side_effect = lambda k, d=None: d
    sc.get_int.side_effect = lambda k, d: settings.get(k, d)
    sc.get_float.side_effect = lambda k, d: settings.get(k, d)
    sc.get_bool.return_value = True
    monkeypatch.setattr(gs, "_sc", lambda: sc)
    sched = gs.GPUScheduler()
    sched.settings = settings  # type: ignore[attr-defined]
    return sched


def _busy_for(sched: gs.GPUScheduler, seconds: float) -> None:
    """The card reads 95% for ``seconds`` from the first look, then idle."""
    started: list[float] = []

    async def util() -> float:
        now = asyncio.get_running_loop().time()
        if not started:
            started.append(now)
        await asyncio.sleep(0.002)
        return 95.0 if now - started[0] < seconds else 2.0

    sched._get_gpu_utilization = util  # type: ignore[method-assign]


class _Graph:
    def __init__(self, node) -> None:
        self._node = node

    async def ainvoke(self, invoke_input, config):
        # LangGraph runs each node in its own asyncio task.
        await asyncio.create_task(self._node())
        return {"ok": True}


async def _run(node, row: _Row) -> Any:
    return await tr._ainvoke_with_content_heartbeat(
        _Graph(node), {}, {}, pool=row, activity_id=None,
        interval_seconds=0.01, task_id=TASK_ID,
    )


# ---------------------------------------------------------------------------
# (1) paused for the GPU → alive to the probe and to the sweep
# ---------------------------------------------------------------------------


async def test_paused_run_keeps_its_sign_of_life_and_is_not_swept(scheduler, findings):
    row = _Row(minutes_old=120)
    _busy_for(scheduler, 0.08)

    await _run(scheduler._wait_for_gaming_clear, row)

    # What the brain's stuck-flow probe reads. Stale here = the run is cancelled.
    assert row.progress_stamps >= 2
    assert row.progress_age_s() < 5

    result = await TasksDatabase(row).sweep_stale_tasks(
        stale_threshold_minutes=30, max_retries=3
    )
    assert result == {"reset": 0, "failed": 0, "promoted": 0}
    assert row.status == "in_progress"
    assert row.checkpoint_deletes == []


async def test_pause_is_seen_through_a_real_langgraph_node(scheduler, findings):
    """The pause mark travels by ContextVar, so LangGraph must carry it."""
    from langgraph.graph import END, StateGraph

    class State(TypedDict, total=False):
        done: bool

    async def render(_state: State) -> State:
        await scheduler._wait_for_gaming_clear()
        return {"done": True}

    graph = StateGraph(State)
    graph.add_node("render", render)
    graph.set_entry_point("render")
    graph.add_edge("render", END)

    row = _Row(minutes_old=120)
    _busy_for(scheduler, 0.08)
    result = await tr._ainvoke_with_content_heartbeat(
        graph.compile(), {"done": False}, {}, pool=row, activity_id=None,
        interval_seconds=0.01, task_id=TASK_ID,
    )
    assert result["done"] is True
    assert row.progress_stamps >= 2


# ---------------------------------------------------------------------------
# (2) nothing else gets a free pass
# ---------------------------------------------------------------------------


async def test_dead_task_is_still_reclaimed(findings):
    row = _Row(minutes_old=31)
    result = await TasksDatabase(row).sweep_stale_tasks(
        stale_threshold_minutes=30, max_retries=3
    )
    assert result == {"reset": 1, "failed": 0, "promoted": 0}
    assert row.status == "pending"
    assert set(row.checkpoint_deletes) == {
        "checkpoints", "checkpoint_blobs", "checkpoint_writes",
    }
    assert [f["kind"] for f in findings] == ["stale_task_reclaimed"]


async def test_run_wedged_on_something_else_gets_no_progress_stamp(scheduler, findings):
    """The sidecar must not vouch for a run that is merely slow or hung."""
    row = _Row(minutes_old=120)
    await _run(lambda: asyncio.sleep(0.06), row)
    assert row.progress_stamps == 0
    assert row.progress_age_s() > 3600


async def test_another_tasks_pause_does_not_vouch_for_this_run(scheduler, findings):
    row = _Row(minutes_old=120)
    _busy_for(scheduler, 0.08)
    neighbour = asyncio.create_task(scheduler._wait_for_gaming_clear())
    await _run(lambda: asyncio.sleep(0.06), row)
    assert not neighbour.done(), "the neighbour must have been paused throughout"
    await neighbour
    assert row.progress_stamps == 0


async def test_cancelled_pause_clears_the_mark(scheduler):
    """A wait ended by a stage timeout must not leave the run marked paused."""
    _busy_for(scheduler, 60)
    with gs.watch_external_pause() as watch:
        waiter = asyncio.create_task(scheduler._wait_for_gaming_clear())
        await asyncio.sleep(0.03)
        assert watch.paused_seconds() is not None
        waiter.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiter
        assert watch.paused_seconds() is None


async def test_failed_progress_stamp_never_breaks_the_run(scheduler, findings, monkeypatch):
    row = _Row(minutes_old=120)
    _busy_for(scheduler, 0.05)
    monkeypatch.setattr(tr, "_mark_progress", AsyncMock(side_effect=RuntimeError("db")))
    assert await _run(scheduler._wait_for_gaming_clear, row) == {"ok": True}


# ---------------------------------------------------------------------------
# (3) a pause past the bound is reported, not reset
# ---------------------------------------------------------------------------


async def test_long_pause_raises_a_finding_and_leaves_the_task_alone(
    scheduler, findings, monkeypatch
):
    monkeypatch.setattr(gs, "external_pause_alert_seconds", lambda: 0.03)
    row = _Row(minutes_old=120)
    _busy_for(scheduler, 0.2)

    await _run(scheduler._wait_for_gaming_clear, row)

    assert findings, "a pause past the bound must be reported"
    first = findings[0]
    assert first["kind"] == "gpu_external_pause_long"
    assert first["severity"] == "warn"
    assert TASK_ID in first["dedup_key"]
    assert first["extra"]["task_id"] == TASK_ID
    # One per whole bound elapsed, not one per heartbeat.
    assert len(findings) <= 0.2 / 0.03 + 1
    assert len(findings) < row.progress_stamps
    assert row.status == "in_progress"
    assert row.checkpoint_deletes == []


async def test_short_pause_raises_no_finding(scheduler, findings):
    row = _Row(minutes_old=120)
    _busy_for(scheduler, 0.05)
    await _run(scheduler._wait_for_gaming_clear, row)
    assert findings == []


async def test_bound_comes_from_app_settings_and_zero_switches_it_off(scheduler):
    assert gs.external_pause_alert_seconds() == 120 * 60
    scheduler.settings["gpu_external_pause_alert_minutes"] = 45
    assert gs.external_pause_alert_seconds() == 45 * 60
    scheduler.settings["gpu_external_pause_alert_minutes"] = 0
    assert gs.external_pause_alert_seconds() is None


async def test_setting_and_finding_policy_are_seeded():
    from poindexter.services.settings_defaults import DEFAULTS

    assert DEFAULTS["gpu_external_pause_alert_minutes"] == "120"
    assert DEFAULTS["findings.gpu_external_pause_long.delivery"] == "discord"
