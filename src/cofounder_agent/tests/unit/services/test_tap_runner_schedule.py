"""The hourly tap walk runs a row only when its own ``schedule`` has elapsed.

Every ``external_taps`` row has carried a schedule since the table was created,
and the runner ignored it: on 2026-12-24 a tap asking for once a day had run
1,320 times in 108 days, and Search Console was pulled hourly instead of every
six hours.
"""

from __future__ import annotations

import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from poindexter.services.integrations import registry as registry_module
from poindexter.services.integrations import tap_runner as tr
from poindexter.services.jobs.run_taps import RunTapsJob
from poindexter.services.site_config import SiteConfig

HOUR = 3600


@pytest.mark.parametrize(("text", "seconds"), [
    ("every 30 minutes", 1800),
    ("every 1 hour", HOUR),
    ("Every 6 Hours ", 6 * HOUR),
    ("every 1440 minutes", 24 * HOUR),
    ("every 2 days", 48 * HOUR),
    ("every 0 hours", None),
    ("0 6 * * *", None),
    ("hourly", None),
    ("", None),
    (None, None),
])
def test_schedule_text_to_seconds(text, seconds):
    assert tr.schedule_interval_seconds(text) == seconds


def _row(schedule="every 6 hours", status="success", **extra):
    return {"name": "t", "schedule": schedule, "last_run_status": status, **extra}


@pytest.mark.parametrize(("row", "age", "due"), [
    (_row(), 1 * HOUR, False),
    (_row(), 6 * HOUR, True),
    # The walk is hourly and drifts by seconds: 5 h 59 m 40 s is this walk's turn.
    (_row(), 6 * HOUR - 20, True),
    (_row("every 1 hour"), HOUR - 60, True),
    (_row("every 30 minutes"), HOUR, True),
    (_row(), None, True),                      # never ran
    (_row(status="failed"), 60, True),         # retry on the next walk
    (_row(status="deferred"), 60, True),       # the GPU was busy, not the tap
    (_row(None), 60, True),
])
def test_when_a_row_is_due(row, age, due):
    assert tr.is_row_due(row, age_seconds=age, grace_seconds=300) is due


def test_an_unreadable_schedule_runs_and_says_so(caplog):
    with caplog.at_level(logging.WARNING):
        assert tr.is_row_due(_row("0 6 * * *"), age_seconds=60, grace_seconds=300)
    assert "every walk" in caplog.text


class _Pool:
    def __init__(self, rows):
        self.rows, self.executes = rows, []

    def acquire(self):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return None

    async def fetch(self, *_a):
        return [dict(r) for r in self.rows]

    async def execute(self, sql, *args):
        self.executes.append(args[0])


@pytest.fixture
def ran(monkeypatch):
    seen: list[dict] = []

    async def _handler(_payload, *, site_config, row, pool):
        seen.append(row)
        return {"records": 1}

    monkeypatch.setitem(registry_module._REGISTRY, "tap.fake", _handler)
    return seen


def _db_row(name, age_s, schedule="every 6 hours"):
    return {
        "id": name, "name": name, "handler_name": "fake", "schedule": schedule,
        "last_run_status": "success", "config": {}, "metadata": {}, "_age_seconds": age_s,
    }


async def test_the_walk_skips_what_is_not_due_and_leaves_its_row_alone(ran):
    pool = _Pool([_db_row("fresh", 60), _db_row("stale", 7 * HOUR)])
    summary = await tr.run_all(pool, only_due=True)
    assert [r["name"] for r in ran] == ["stale"]
    assert pool.executes == ["stale"], "a skipped row must keep its last_run_at"
    assert (summary.total_not_due, summary.to_dict()["total_not_due"]) == (1, 1)
    assert "_age_seconds" not in ran[0], "a query detail must not reach the handler"


async def test_a_run_asked_for_by_name_ignores_the_schedule(ran):
    """`poindexter taps run NAME` and the 5-minute corsair job mean "now"."""
    summary = await tr.run_all(_Pool([_db_row("fresh", 60)]), only_names=["fresh"])
    assert [r["name"] for r in ran] == ["fresh"]
    assert summary.total_not_due == 0


@pytest.mark.parametrize(("setting", "only_due"), [(None, True), ("true", True), ("false", False)])
async def test_the_hourly_job_honours_schedules_unless_switched_off(setting, only_due):
    cfg = SiteConfig(initial_config={"tap_interval_enforcement_enabled": setting} if setting else {})
    summary = SimpleNamespace(
        taps=[], total_records=0, total_failed=0, total_deferred=0, total_not_due=4,
    )
    with patch.object(tr, "run_all", AsyncMock(return_value=summary)) as run_all:
        result = await RunTapsJob().run(None, {"_site_config": cfg})
    assert run_all.await_args.kwargs["only_due"] is only_due
    assert "4 not due" in result.detail
