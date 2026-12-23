"""The brain's worker_error_rate probe reads real run outcomes.

From the Prefect cutover (2026-05-16) to 2026-12-22 the worker's
``/api/health`` reported ``success_count`` / ``error_count`` as literal
zeros, so this probe, the only thing that pages a failing pipeline, answered
"No tasks processed yet" on every run. Nothing tested its verdict logic.
"""

from __future__ import annotations

import ast
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from poindexter.brain import health_probes as hp
from poindexter.brain import probe_failure_state, probe_schedule
from poindexter.brain.probe_failure_state import ProbeFailureState
from poindexter.brain.probe_schedule import ProbeSchedule


def _health(total, errors, *, window=24, running=True):
    return True, {"components": {"task_executor": {
        "dispatcher": "prefect", "running": running, "window_hours": window,
        "total_processed": total, "error_count": errors,
        "success_count": None if total is None or errors is None else total - errors,
    }}}


async def _run(health, *, min_failures="3"):
    async def setting(_pool, key, default=""):
        assert key == hp.WORKER_ERROR_MIN_FAILURES_KEY
        return min_failures

    with patch.object(hp, "_http_json", return_value=health), \
         patch.object(hp, "_read_app_setting", setting):
        return await hp.probe_worker_error_rate(MagicMock())


@pytest.mark.asyncio
async def test_a_failing_majority_fails_and_declines_the_self_heal():
    out = await _run(_health(4, 3))
    assert out["ok"] is False
    assert out["self_heal"] is False
    assert "3 of 4 runs failed in the last 24h" in out["detail"]
    assert out["errors"] == 3 and out["success"] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "total,errors",
    [
        (2, 2),    # every run failed, but under the floor: one bad day is 2
        (10, 3),   # over the floor, not a majority
        (6, 3),    # exactly half is not "more than half"
        (5, 0),
    ],
)
async def test_these_do_not_page(total, errors):
    out = await _run(_health(total, errors))
    assert out["ok"] is True, out


@pytest.mark.asyncio
async def test_real_counts_are_reported_not_no_tasks_processed():
    out = await _run(_health(7, 1))
    assert out["ok"] is True
    assert out["total"] == 7 and out["errors"] == 1 and out["success"] == 6
    assert "1 of 7 runs failed" in out["detail"]


@pytest.mark.asyncio
async def test_an_idle_window_passes_and_says_so():
    out = await _run(_health(0, 0))
    assert out["ok"] is True
    assert out["detail"] == "no runs finished in the last 24h"


@pytest.mark.asyncio
async def test_the_floor_is_a_setting():
    assert (await _run(_health(2, 2), min_failures="2"))["ok"] is False
    assert (await _run(_health(4, 3), min_failures="4"))["ok"] is True


@pytest.mark.asyncio
async def test_a_garbled_floor_falls_back_to_the_default():
    assert (await _run(_health(4, 3), min_failures="lots"))["ok"] is False
    assert (await _run(_health(2, 2), min_failures="lots"))["ok"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "health",
    [
        _health(None, None),                        # worker could not read the task table
        (True, {"components": {"task_executor": {"running": True}}}),   # older worker
        _health(4, 3, window=None),
    ],
)
async def test_missing_counts_are_unknown_never_healthy(health):
    out = await _run(health)
    assert out["ok"] is False
    assert "unknown" in out["detail"]
    assert out["self_heal"] is False


@pytest.mark.asyncio
async def test_an_unreachable_worker_fails_and_keeps_its_self_heal():
    out = await _run((False, {"error": "connection refused"}))
    assert out["ok"] is False
    assert "Worker API unreachable" in out["detail"]
    assert "self_heal" not in out   # restarting the worker is the right response here


@pytest.mark.asyncio
async def test_an_unavailable_executor_fails_and_keeps_its_self_heal():
    out = await _run((True, {"components": {"task_executor": "unavailable"}}))
    assert out["ok"] is False
    assert "self_heal" not in out


# --------------------------------------------------------------------------
# The self-heal opt-out, through the real probe runner
# --------------------------------------------------------------------------

@pytest.fixture
def _fresh_state(monkeypatch):
    monkeypatch.setattr(probe_schedule, "schedule", ProbeSchedule())
    monkeypatch.setattr(probe_failure_state, "state", ProbeFailureState())
    # A cycle asks Alertmanager whether it can deliver. Unstubbed, that is a
    # request to the production Alertmanager from the CI runner.
    monkeypatch.setattr(hp, "_alertmanager_healthy", AsyncMock(return_value=False))


def _pool():
    pool = MagicMock()
    pool.fetch = AsyncMock(return_value=[])
    pool.fetchrow = AsyncMock(return_value=None)
    pool.fetchval = AsyncMock(return_value=None)
    pool.execute = AsyncMock()
    return pool


async def _cycle(result):
    async def probe(_pool):
        return result

    healed = AsyncMock()
    with patch.dict(hp.PROBES, {"worker_error_rate": probe}, clear=True), \
         patch.object(hp, "_is_due", return_value=True), \
         patch.object(hp, "ALERT_AFTER_FAILURES", 1), \
         patch.object(hp, "_try_remediation", healed):
        await hp.run_health_probes(_pool(), notify_fn=lambda *_: None, info_fn=lambda *_: None)
    return healed


@pytest.mark.asyncio
async def test_a_failing_majority_does_not_restart_the_worker(_fresh_state):
    healed = await _cycle({"ok": False, "self_heal": False, "detail": "3 of 4 runs failed"})
    healed.assert_not_awaited()


@pytest.mark.asyncio
async def test_an_unreachable_worker_still_gets_its_restart(_fresh_state):
    healed = await _cycle({"ok": False, "detail": "Worker API unreachable: refused"})
    healed.assert_awaited_once()
    assert healed.await_args.args[0] == "worker_error_rate"


def test_the_probe_still_has_a_self_heal_entry_for_the_unreachable_case():
    assert hp.REMEDIATIONS["worker_error_rate"]["container"] == "poindexter-worker"


# --------------------------------------------------------------------------
# The producer: /api/health must not go back to made-up zeros
# --------------------------------------------------------------------------

def _main_source() -> str:
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "main.py"
        if candidate.is_file() and (parent / "poindexter").is_dir():
            return candidate.read_text(encoding="utf-8")
    pytest.skip("main.py is not in this tree")


def test_health_endpoint_counts_runs_instead_of_reporting_literal_zeros():
    tree = ast.parse(_main_source())
    blocks = [
        node for node in ast.walk(tree)
        if isinstance(node, ast.Dict)
        and any(isinstance(k, ast.Constant) and k.value == "error_count" for k in node.keys)
    ]
    assert blocks, "main.py no longer builds the task_executor counters the brain reads"
    for block in blocks:
        for key, value in zip(block.keys, block.values, strict=True):
            if isinstance(key, ast.Constant) and key.value in (
                "total_processed", "success_count", "error_count",
            ):
                assert not isinstance(value, ast.Constant), (
                    f"/api/health reports {key.value} as the literal {value.value!r}; "
                    "the brain's worker_error_rate probe reads it as a real count"
                )
    assert "get_run_outcome_counts" in _main_source()
