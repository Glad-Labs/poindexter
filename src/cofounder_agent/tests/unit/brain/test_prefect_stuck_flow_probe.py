"""Unit tests for brain/prefect_stuck_flow_probe.py.

Pins the 2026-05-26 regression: ``romantic-harrier`` content_generation
flow stuck in state=RUNNING for 35h without a direct alert. The probe's
job is to detect such runs early, page once per cycle, and optionally
auto-CRASHED them when the operator opts in.

External I/O (httpx, notify_operator) is mocked. The pool is a MagicMock
with AsyncMock methods, seeded via the ``setting_values`` dict on
``_make_pool``.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from poindexter.brain import prefect_stuck_flow_probe as psfp

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_pool(
    *,
    setting_values: dict[str, str] | None = None,
    inprogress_row: dict[str, Any] | None = None,
    run_rows: dict[str, dict[str, Any]] | None = None,
):
    """asyncpg-style mock pool: canned settings, recorded writes, and an
    optional in_progress heartbeat row for _read_inprogress_progress."""
    pool = MagicMock()
    settings = dict(setting_values or {})

    async def _fetchval(query, *args):
        if "app_settings" in query and args:
            return settings.get(args[0])
        return None

    audit_rows: list[tuple[Any, ...]] = []

    async def _execute(query, *args):
        audit_rows.append((query, args))
        return None

    async def _fetchrow(query, *args):
        if "pipeline_tasks" in query and "content_flow_run_id" in query:
            return (run_rows or {}).get(args[0])
        if "pipeline_tasks" in query and "in_progress" in query:
            return inprogress_row
        return None

    pool.fetchval = AsyncMock(side_effect=_fetchval)
    pool.execute = AsyncMock(side_effect=_execute)
    pool.fetchrow = AsyncMock(side_effect=_fetchrow)
    pool._audit_rows = audit_rows  # type: ignore[attr-defined]
    return pool


class _MockResponse:
    def __init__(self, status_code: int, json_data: Any = None, text: str = ""):
        self.status_code = status_code
        self._json = json_data if json_data is not None else []
        self.text = text

    def json(self):
        return self._json


class _MockHttpClient:
    """Minimal stand-in for an ``httpx.AsyncClient`` async context manager.

    Records every ``.post`` call so tests can assert what was sent;
    serves canned responses keyed by URL path suffix.

    Both the stuck-run query and the queue-backlog query POST to the same
    ``/flow_runs/filter`` path; they differ only in the requested state
    type in the body. To route them independently, register the SCHEDULED
    response under the special key ``"/flow_runs/filter?SCHEDULED"`` — the
    mock inspects the posted body's ``state.type.any_`` and prefers the
    ``?SCHEDULED`` entry when the request is the scheduled-runs filter. A
    plain ``/flow_runs/filter`` entry still serves the RUNNING/PENDING
    query (and is the SCHEDULED fallback when no ``?SCHEDULED`` entry
    exists — defaults to an empty list of runs).
    """

    def __init__(self, responses: dict[str, _MockResponse]):
        self._responses = responses
        self.posts: list[tuple[str, dict[str, Any]]] = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def post(self, url: str, *, json=None, **_kwargs):  # noqa: A002
        body = json or {}
        self.posts.append((url, body))
        if url.endswith("/flow_runs/filter"):
            state_types = (
                (body.get("flow_runs") or {})
                .get("state", {})
                .get("type", {})
                .get("any_", [])
            )
            is_scheduled = state_types == ["SCHEDULED"]
            if is_scheduled:
                scheduled = self._responses.get("/flow_runs/filter?SCHEDULED")
                if scheduled is not None:
                    return scheduled
                # No scheduled-specific mock → empty queue (don't reuse the
                # RUNNING/PENDING canned runs, which would be wrong).
                return _MockResponse(200, json_data=[])
            running = self._responses.get("/flow_runs/filter")
            if running is not None:
                return running
            return _MockResponse(200, json_data=[])
        for path_suffix, resp in self._responses.items():
            if path_suffix.startswith("/flow_runs/filter"):
                continue
            if url.endswith(path_suffix):
                return resp
        return _MockResponse(404, text="no mock for URL")


def _iso_minutes_ago(minutes: int) -> str:
    """ISO-8601 UTC timestamp for ``minutes`` ago (Z-suffixed Prefect form)."""
    when = datetime.now(timezone.utc) - timedelta(minutes=minutes)
    return when.isoformat().replace("+00:00", "Z")


@pytest.fixture(autouse=True)
def _no_host_docker(monkeypatch):
    """The orphan rule (2026-09-15) reads the worker container's start time via
    ``docker inspect``. A unit test must never consult the HOST's docker — on a
    dev box it answers with the real container's clock, which is newer than
    every synthetic run in this file and would make all of them look orphaned.
    Tests that exercise the rule inject ``worker_started_at_fn`` explicitly.
    """
    monkeypatch.setattr(
        psfp, "_worker_container_started_at", lambda _container: None,
    )


def _run(*, run_id: str, name: str, minutes_ago: int) -> dict[str, Any]:
    """Build a fake Prefect flow_run dict — minimum fields the probe reads."""
    return {
        "id": run_id,
        "name": name,
        "start_time": _iso_minutes_ago(minutes_ago),
        "state": {"type": "RUNNING", "timestamp": _iso_minutes_ago(minutes_ago)},
    }


def _pending_run(*, run_id: str, name: str, minutes_ago: int) -> dict[str, Any]:
    """Build a fake PENDING/Submitting flow_run dict.

    Real PENDING runs have ``start_time=None`` (they never transitioned
    to RUNNING). ``state.timestamp`` records when the run entered
    PENDING — that is the field the probe reads for age.
    """
    return {
        "id": run_id,
        "name": name,
        "start_time": None,
        "created": _iso_minutes_ago(minutes_ago),
        "state": {
            "type": "PENDING",
            "name": "Submitting",
            "timestamp": _iso_minutes_ago(minutes_ago),
        },
    }


def _cancelling_run(*, run_id: str, name: str, minutes_ago: int) -> dict[str, Any]:
    """Build a fake CANCELLING flow_run dict.

    A run enters CANCELLING when a cancel is requested while it was RUNNING,
    so ``start_time`` is set (it ran first) and ``state.timestamp`` records
    when it entered CANCELLING — the field the probe reads for "how long
    stuck cancelling". A CANCELLING run whose worker/process is already dead
    can never complete the CANCELLING → CANCELLED transition (nobody confirms
    the kill), so it holds the concurrency=1 slot forever — the 2026-07-07
    wedge that the RUNNING/PENDING-only probe was blind to.
    """
    return {
        "id": run_id,
        "name": name,
        # Ran a little before the cancel was requested.
        "start_time": _iso_minutes_ago(minutes_ago + 5),
        "state": {
            "type": "CANCELLING",
            "name": "Cancelling",
            "timestamp": _iso_minutes_ago(minutes_ago),
        },
    }


def _scheduled_run(
    *, run_id: str, name: str, minutes: int, use_state_details: bool = False,
) -> dict[str, Any]:
    """Build a fake SCHEDULED flow_run dict.

    Positive ``minutes`` → scheduled start is in the PAST (overdue).
    Negative ``minutes`` → scheduled start is in the FUTURE (not overdue).
    By default the scheduled time is on ``next_scheduled_start_time`` (the
    field the probe checks first); set ``use_state_details=True`` to put it
    under ``state.state_details.scheduled_time`` to exercise the fallback.
    """
    ts = _iso_minutes_ago(minutes)
    run: dict[str, Any] = {
        "id": run_id,
        "name": name,
        "state": {"type": "SCHEDULED", "name": "Scheduled"},
    }
    if use_state_details:
        run["state"]["state_details"] = {"scheduled_time": ts}
    else:
        run["next_scheduled_start_time"] = ts
    return run


# ---------------------------------------------------------------------------
# _age_minutes — pure parser, exercised directly for edge coverage
# ---------------------------------------------------------------------------


def test_age_minutes_parses_z_suffix():
    """Prefect's API emits Z-suffixed ISO; the probe normalizes it to
    +00:00 before fromisoformat. Pin the parse path."""
    iso = _iso_minutes_ago(45)
    assert iso.endswith("Z")
    age = psfp._age_minutes(iso)
    assert age is not None and 44 <= age <= 46


# ---------------------------------------------------------------------------
# _running_is_stuck — pure progress-aware decision (Task 4)
# ---------------------------------------------------------------------------


def test_running_is_stuck_progress_below_stall_not_stuck():
    holder = {"task_id": "t1", "minutes": 3.0}
    assert psfp._running_is_stuck(
        age_minutes=40, flat_threshold_minutes=30, stall_minutes=20,
        holder=holder, running_run_count=1,
    ) is False  # 40m old but progressed 3m ago → healthy


def test_running_is_stuck_progress_past_stall_is_stuck():
    holder = {"task_id": "t1", "minutes": 25.0}
    assert psfp._running_is_stuck(
        age_minutes=26, flat_threshold_minutes=30, stall_minutes=20,
        holder=holder, running_run_count=1,
    ) is True  # no node progress for 25m ≥ 20m stall → stuck, even under 30m age


def test_running_is_stuck_borrowed_stall_never_exceeds_the_runs_own_age():
    """The in_progress task may be a dead run's leftover. A run cannot have
    stalled for longer than it has existed."""
    orphan = {"task_id": "someone-elses", "minutes": 31.0}

    def stuck(age: int, **kw) -> bool:
        return psfp._running_is_stuck(
            age_minutes=age, flat_threshold_minutes=30, stall_minutes=20,
            holder=orphan, running_run_count=1, **kw,
        )

    assert stuck(0) is False
    assert stuck(19) is False
    assert stuck(20) is True  # old enough to have stalled that long itself
    # Read by the run's own id, the stall is its own: age does not excuse it.
    assert stuck(0, exact_holder=True) is True


def test_running_is_stuck_null_heartbeat_falls_back_to_flat_age():
    holder = {"task_id": "t1", "minutes": None}  # column NULL
    assert psfp._running_is_stuck(
        age_minutes=10, flat_threshold_minutes=30, stall_minutes=20,
        holder=holder, running_run_count=1,
    ) is False
    assert psfp._running_is_stuck(
        age_minutes=31, flat_threshold_minutes=30, stall_minutes=20,
        holder=holder, running_run_count=1,
    ) is True


def test_running_is_stuck_no_holder_falls_back_to_flat_age():
    assert psfp._running_is_stuck(
        age_minutes=31, flat_threshold_minutes=30, stall_minutes=20,
        holder=None, running_run_count=1,
    ) is True


def test_running_is_stuck_multiple_runs_falls_back_to_flat_age():
    # >1 RUNNING run: can't map the single holder to a specific run → legacy.
    holder = {"task_id": "t1", "minutes": 2.0}
    assert psfp._running_is_stuck(
        age_minutes=40, flat_threshold_minutes=30, stall_minutes=20,
        holder=holder, running_run_count=2,
    ) is True  # 40m ≥ 30m flat


# ---------------------------------------------------------------------------
# Progress-aware probe — wired behaviour (backlog gate + stall stuck)
# ---------------------------------------------------------------------------


def _overdue_scheduled(n: int, *, minutes: int = 10) -> list[dict[str, Any]]:
    """n SCHEDULED runs each overdue by ``minutes`` (reuses _scheduled_run)."""
    return [
        _scheduled_run(run_id=f"s{i}", name=f"s{i}", minutes=minutes)
        for i in range(n)
    ]


@pytest.mark.asyncio
async def test_backlog_suppressed_when_holder_progressing():
    """The live false-positive: a healthy long run holds concurrency=1, the
    queue piles up, but the holder progressed recently → NO backlog page."""
    notify = MagicMock()
    pool = _make_pool(
        setting_values={
            "prefect_stuck_flow_probe_enabled": "true",
            "prefect_stuck_flow_queue_depth_threshold": "3",
            "prefect_stuck_flow_queue_overdue_min_minutes": "5",
            "prefect_stuck_flow_progress_stall_minutes": "20",
            "prefect_stuck_flow_auto_crash": "false",
        },
        inprogress_row={"task_id": "t1", "last_progress_at": "x", "minutes": 3.0},
    )
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(
            200, json_data=[_run(run_id="r1", name="amber-goldfish", minutes_ago=27)],
        ),
        "/flow_runs/filter?SCHEDULED": _MockResponse(200, json_data=_overdue_scheduled(8)),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["queue_backlog_detected"] is False
    titles = [c.kwargs.get("title", "") for c in notify.call_args_list]
    assert not any("queue backlog" in t.lower() for t in titles)


@pytest.mark.asyncio
async def test_backlog_fires_when_holder_stalled():
    """Same pile-up, but the holder hasn't progressed in 25m (≥20m stall) →
    backlog page fires (genuinely held/dead slot)."""
    notify = MagicMock()
    pool = _make_pool(
        setting_values={
            "prefect_stuck_flow_probe_enabled": "true",
            "prefect_stuck_flow_queue_depth_threshold": "3",
            "prefect_stuck_flow_queue_overdue_min_minutes": "5",
            "prefect_stuck_flow_progress_stall_minutes": "20",
            "prefect_stuck_flow_auto_crash": "false",
        },
        inprogress_row={"task_id": "t1", "last_progress_at": "x", "minutes": 25.0},
    )
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(
            200, json_data=[_run(run_id="r1", name="amber-goldfish", minutes_ago=27)],
        ),
        "/flow_runs/filter?SCHEDULED": _MockResponse(200, json_data=_overdue_scheduled(8)),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["queue_backlog_detected"] is True


@pytest.mark.asyncio
async def test_running_not_crashed_while_progressing_past_flat_threshold():
    """A run RUNNING 40m but progressing (3m since last node) is NOT stuck —
    the old flat-30m auto-crash would have killed it."""
    notify = MagicMock()
    pool = _make_pool(
        setting_values={
            "prefect_stuck_flow_probe_enabled": "true",
            "prefect_stuck_flow_threshold_minutes": "30",
            "prefect_stuck_flow_progress_stall_minutes": "20",
            "prefect_stuck_flow_auto_crash": "true",
        },
        inprogress_row={"task_id": "t1", "last_progress_at": "x", "minutes": 3.0},
    )
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(
            200, json_data=[_run(run_id="r1", name="amber-goldfish", minutes_ago=40)],
        ),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["stuck_count"] == 0
    assert summary["auto_crashed_count"] == 0


@pytest.mark.asyncio
async def test_running_stuck_via_stall_under_flat_threshold():
    """A run RUNNING 22m with NO progress for 22m (≥20m stall) IS stuck even
    though it is under the flat 30m age threshold."""
    notify = MagicMock()
    pool = _make_pool(
        setting_values={
            "prefect_stuck_flow_probe_enabled": "true",
            "prefect_stuck_flow_threshold_minutes": "30",
            "prefect_stuck_flow_progress_stall_minutes": "20",
            "prefect_stuck_flow_auto_crash": "false",
        },
        inprogress_row={"task_id": "t1", "last_progress_at": "x", "minutes": 22.0},
    )
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(
            200, json_data=[_run(run_id="r1", name="amber-goldfish", minutes_ago=22)],
        ),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["stuck_count"] == 1


@pytest.mark.asyncio
async def test_stall_triggered_title_uses_stall_minutes_not_age():
    """2026-07-12 clarity bug: when the progress-stall rule (not flat age) is
    what flags a RUNNING run as stuck, the page title must show the stall
    minutes, not the run's age, because the stall is what tripped the rule.

    The run that prompted it (agile-nyala, 0m old beside a 21m stall) would not
    be flagged today: a borrowed stall no longer outweighs the run's own age.
    See ``test_brand_new_run_is_not_blamed_for_a_dead_runs_task``."""
    notify = MagicMock()
    pool = _make_pool(
        setting_values={
            "prefect_stuck_flow_threshold_minutes": "30",
            "prefect_stuck_flow_progress_stall_minutes": "20",
            "prefect_stuck_flow_auto_crash": "false",
        },
        inprogress_row={"task_id": "t1", "last_progress_at": "x", "minutes": 21.0},
    )
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(
            200, json_data=[_run(run_id="r1", name="agile-nyala", minutes_ago=27)],
        ),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["stuck_count"] == 1
    kwargs = notify.call_args.kwargs
    title = kwargs["title"]
    assert "21m" in title
    assert "27m" not in title
    assert "agile-nyala" in title


@pytest.mark.asyncio
async def test_running_null_heartbeat_uses_legacy_flat_threshold():
    """NULL last_progress_at → legacy flat-threshold path: a 35m RUNNING run is
    stuck (≥30m), preserving today's behaviour for pre-heartbeat tasks."""
    notify = MagicMock()
    pool = _make_pool(
        setting_values={
            "prefect_stuck_flow_probe_enabled": "true",
            "prefect_stuck_flow_threshold_minutes": "30",
            "prefect_stuck_flow_progress_stall_minutes": "20",
            "prefect_stuck_flow_auto_crash": "false",
        },
        inprogress_row={"task_id": "t1", "last_progress_at": None, "minutes": None},
    )
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(
            200, json_data=[_run(run_id="r1", name="romantic-harrier", minutes_ago=35)],
        ),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["stuck_count"] == 1


def test_age_minutes_parses_plus_zero_suffix():
    """Some Prefect responses also emit +00:00; the same code path
    handles both shapes."""
    when = datetime.now(timezone.utc) - timedelta(minutes=10)
    iso = when.isoformat()  # +00:00 form
    age = psfp._age_minutes(iso)
    assert age is not None and 9 <= age <= 11


def test_age_minutes_returns_none_on_missing_input():
    assert psfp._age_minutes(None) is None
    assert psfp._age_minutes("") is None


def test_age_minutes_returns_none_on_garbage():
    assert psfp._age_minutes("not a timestamp") is None


# ---------------------------------------------------------------------------
# run_prefect_stuck_flow_probe — full cycle behavior
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_disabled_via_setting_short_circuits():
    """Operator-flippable kill switch — the probe must no-op cleanly
    when ``prefect_stuck_flow_probe_enabled=false``."""
    pool = _make_pool(setting_values={"prefect_stuck_flow_probe_enabled": "false"})
    notify = MagicMock()
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: _MockHttpClient({}),
    )
    assert summary["status"] == "disabled"
    notify.assert_not_called()
    assert pool._audit_rows == []


@pytest.mark.asyncio
async def test_no_running_flows_returns_empty_summary():
    """Quiet day — Prefect reports zero RUNNING flows. Probe records
    the cycle but doesn't page or audit."""
    pool = _make_pool()
    notify = MagicMock()
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(200, json_data=[]),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["status"] == "ran"
    assert summary["running_seen"] == 0
    assert summary["stuck_count"] == 0
    notify.assert_not_called()


@pytest.mark.asyncio
async def test_running_under_threshold_is_not_stuck():
    """A flow that's been running 5 minutes is not stuck — threshold
    default is 30 minutes. No page, no audit."""
    pool = _make_pool()
    notify = MagicMock()
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(200, json_data=[
            _run(run_id="abc", name="happy-cat", minutes_ago=5),
        ]),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["stuck_count"] == 0
    assert summary["running_seen"] == 1
    notify.assert_not_called()


@pytest.mark.asyncio
async def test_stuck_flow_requests_cancellation_by_default_no_setting():
    """Glad-Labs/poindexter#526: auto_crash now DEFAULTS ON. With NO
    ``prefect_stuck_flow_auto_crash`` app_setting present at all, a 35h-old
    RUNNING flow (the captured romantic-harrier regression) is both paged
    AND has cancellation requested — hands-off recovery is the default
    after the threshold was tuned across two incidents.

    2026-07-14: RUNNING no longer goes straight to force-CRASHED — that
    orchestration-only label change left a live worker's subprocess
    running as an unaccounted zombie (see
    ``_request_flow_run_cancellation``'s docstring for the captured
    820bedd6/f9ed9931 incident). It now requests CANCELLING, which a live
    ``process``-type worker completes on its own within seconds.
    """
    pool = _make_pool()  # NB: no setting_values — exercises the default
    notify = MagicMock()
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(200, json_data=[
            _run(run_id="019e5cb0", name="romantic-harrier", minutes_ago=2100),
        ]),
        "/set_state": _MockResponse(201, json_data={"state": {"type": "CANCELLING"}}),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["stuck_count"] == 1
    assert summary["cancel_requested_count"] == 1
    assert summary["cancel_request_failed_count"] == 0
    assert summary["auto_crashed_count"] == 0

    notify.assert_called_once()
    kwargs = notify.call_args.kwargs
    assert "romantic-harrier" in kwargs["title"]
    assert kwargs["severity"] == "warning"
    assert "set_state" in kwargs["detail"]  # manual-unstick hint

    # Both detection AND the cancel request audited because auto_crash
    # defaults true.
    audit_event_types = [
        args[0] for query, args in pool._audit_rows
        if "audit_log" in query
    ]
    assert "probe.prefect_stuck_flow_detected" in audit_event_types
    assert "probe.prefect_stuck_flow_cancel_requested" in audit_event_types
    assert "probe.prefect_stuck_flow_auto_crashed" not in audit_event_types

    # filter (RUNNING/PENDING) + filter (SCHEDULED queue check) + set_state.
    set_state_body = next(
        body for url, body in client.posts if url.endswith("/set_state")
    )
    assert set_state_body["force"] is True
    assert set_state_body["state"]["type"] == "CANCELLING"


@pytest.mark.asyncio
async def test_stuck_flow_pages_only_when_auto_crash_disabled():
    """An operator who deliberately sets auto_crash=false keeps page-only
    behaviour — the probe pages + audits but never touches the flow run
    state."""
    pool = _make_pool(setting_values={"prefect_stuck_flow_auto_crash": "false"})
    notify = MagicMock()
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(200, json_data=[
            _run(run_id="019e5cb0", name="romantic-harrier", minutes_ago=2100),
        ]),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["stuck_count"] == 1
    assert summary["auto_crashed_count"] == 0
    assert summary["crash_failed_count"] == 0

    notify.assert_called_once()

    audit_event_types = [
        args[0] for query, args in pool._audit_rows
        if "audit_log" in query
    ]
    assert "probe.prefect_stuck_flow_detected" in audit_event_types
    assert "probe.prefect_stuck_flow_auto_crashed" not in audit_event_types

    # No /set_state POST when auto_crash=false (only the two filter calls).
    assert not any(url.endswith("/set_state") for url, _ in client.posts)


@pytest.mark.asyncio
async def test_stuck_flow_requests_cancellation_when_opted_in():
    """With auto_crash=true a stuck RUNNING run gets a CANCELLING
    set_state request (not an immediate force-CRASHED) and records both
    the detection and the cancel request in audit_log."""
    pool = _make_pool(setting_values={
        "prefect_stuck_flow_auto_crash": "true",
    })
    notify = MagicMock()
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(200, json_data=[
            _run(run_id="abc-123", name="romantic-harrier", minutes_ago=120),
        ]),
        "/set_state": _MockResponse(201, json_data={
            "state": {"type": "CANCELLING"},
        }),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["stuck_count"] == 1
    assert summary["cancel_requested_count"] == 1
    assert summary["cancel_request_failed_count"] == 0
    assert summary["auto_crashed_count"] == 0

    # Two POSTs — filter, then set_state with force=true.
    paths = [p[0].rsplit("/", 1)[-1] for p in client.posts]
    assert "filter" in paths
    assert "set_state" in paths
    set_state_body = next(
        body for url, body in client.posts if url.endswith("/set_state")
    )
    assert set_state_body["force"] is True
    assert set_state_body["state"]["type"] == "CANCELLING"

    audit_event_types = [
        args[0] for query, args in pool._audit_rows
        if "audit_log" in query
    ]
    assert "probe.prefect_stuck_flow_detected" in audit_event_types
    assert "probe.prefect_stuck_flow_cancel_requested" in audit_event_types


@pytest.mark.asyncio
async def test_set_state_failure_records_cancel_request_failed():
    """If Prefect rejects the set_state (e.g. 422 invalid transition),
    the probe records the failure separately so the operator sees the
    cancel request didn't take effect."""
    pool = _make_pool(setting_values={
        "prefect_stuck_flow_auto_crash": "true",
    })
    notify = MagicMock()
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(200, json_data=[
            _run(run_id="r1", name="r1", minutes_ago=120),
        ]),
        "/set_state": _MockResponse(422, text="state transition rejected"),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["stuck_count"] == 1
    assert summary["cancel_requested_count"] == 0
    assert summary["cancel_request_failed_count"] == 1
    assert summary["auto_crashed_count"] == 0
    assert summary["crash_failed_count"] == 0


@pytest.mark.asyncio
async def test_prefect_api_error_returns_error_summary():
    """Prefect API 500 → probe degrades to status=ran with running_seen=0
    (the filter call returned no usable data). The brain cycle continues."""
    pool = _make_pool()
    notify = MagicMock()
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(500, text="prefect internal error"),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["ok"] is True
    assert summary["running_seen"] == 0
    assert summary["stuck_count"] == 0
    notify.assert_not_called()


@pytest.mark.asyncio
async def test_connect_error_pages_dispatch_plane_down():
    """ConnectError → probe pages 'dispatch plane unreachable' (poindexter#710).

    A 500 from Prefect (above) means the server answered but is unhealthy;
    a ConnectError means the server is not reachable at all. Only the latter
    is the 'dispatch plane is down' signal that warrants an immediate page.
    """
    import httpx

    pool = _make_pool()
    notify = MagicMock()

    class _ConnectErrorClient:
        async def __aenter__(self):
            return self
        async def __aexit__(self, *exc):
            return False
        async def post(self, *_a, **_kw):
            raise httpx.ConnectError("Connection refused")

    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: _ConnectErrorClient(),
    )
    assert summary["ok"] is False
    assert summary["status"] == "error"
    notify.assert_called_once()
    kwargs = notify.call_args[1]
    assert "unreachable" in kwargs["title"].lower()
    assert kwargs["severity"] == "critical"
    # audit event should also be written
    event_types = [r[1][0] for r in pool._audit_rows]
    assert "probe.prefect_dispatch_plane_unreachable" in event_types


@pytest.mark.asyncio
async def test_connect_timeout_pages_dispatch_plane_down():
    """ConnectTimeout (slow server) also pages — same 'plane is down' signal."""
    import httpx

    pool = _make_pool()
    notify = MagicMock()

    class _TimeoutClient:
        async def __aenter__(self):
            return self
        async def __aexit__(self, *exc):
            return False
        async def post(self, *_a, **_kw):
            raise httpx.ConnectTimeout("timed out")

    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: _TimeoutClient(),
    )
    assert summary["ok"] is False
    notify.assert_called_once()
    assert notify.call_args[1]["severity"] == "critical"


@pytest.mark.asyncio
async def test_generic_exception_does_not_page():
    """Non-connection exceptions (e.g. JSON parse error) are log-only.

    Only ConnectError/ConnectTimeout indicate the dispatch plane is down;
    other errors are transient and should not generate operator noise.
    """
    pool = _make_pool()
    notify = MagicMock()

    class _BrokenClient:
        async def __aenter__(self):
            return self
        async def __aexit__(self, *exc):
            return False
        async def post(self, *_a, **_kw):
            raise ValueError("unexpected JSON structure")

    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: _BrokenClient(),
    )
    assert summary["ok"] is False
    notify.assert_not_called()


@pytest.mark.asyncio
async def test_filter_payload_uses_flow_names_setting():
    """Operator-configurable flow_names — the POST body must carry the
    parsed list. Pins the seam so a future operator who adds
    ``dev_diary_compositor`` to the comma-separated setting gets it
    actually queried.

    The state filter must include RUNNING, PENDING and CANCELLING so the
    PENDING-stranded case (Glad-Labs/poindexter#518) and the CANCELLING-wedge
    case (2026-07-07) are all caught in the same single API call.
    """
    pool = _make_pool(setting_values={
        "prefect_stuck_flow_flow_names": "content_generation, custom_flow",
    })
    notify = MagicMock()
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(200, json_data=[]),
    })
    await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    # Two filter POSTs: the stuck-run query (RUNNING/PENDING) + the
    # queue-backlog query (SCHEDULED). Both must carry the flow names.
    filter_bodies = [
        body for url, body in client.posts if url.endswith("/flow_runs/filter")
    ]
    assert len(filter_bodies) == 2
    stuck_body = next(
        b for b in filter_bodies
        if b["flow_runs"]["state"]["type"]["any_"] == ["RUNNING", "PENDING", "CANCELLING"]
    )
    sched_body = next(
        b for b in filter_bodies
        if b["flow_runs"]["state"]["type"]["any_"] == ["SCHEDULED"]
    )
    assert stuck_body["flows"]["name"]["any_"] == ["content_generation", "custom_flow"]
    assert sched_body["flows"]["name"]["any_"] == ["content_generation", "custom_flow"]


@pytest.mark.asyncio
async def test_threshold_setting_respected():
    """Operator lowers threshold to 10m; a 15m-old run flips from
    'normal' to 'stuck'. Pin the threshold seam."""
    pool = _make_pool(setting_values={
        "prefect_stuck_flow_threshold_minutes": "10",
    })
    notify = MagicMock()
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(200, json_data=[
            _run(run_id="r1", name="r1", minutes_ago=15),
        ]),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["stuck_count"] == 1
    notify.assert_called_once()


# ---------------------------------------------------------------------------
# PENDING / Submitting detection — Glad-Labs/poindexter#518
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_pending_under_threshold_is_not_stuck():
    """A flow that's been PENDING for 2 minutes is not stuck — default
    PENDING threshold is 5 minutes. No page, no audit."""
    pool = _make_pool()
    notify = MagicMock()
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(200, json_data=[
            _pending_run(run_id="abc", name="just-claimed", minutes_ago=2),
        ]),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["stuck_count"] == 0
    assert summary["running_seen"] == 1
    notify.assert_not_called()


@pytest.mark.asyncio
async def test_stranded_pending_flow_pages_operator():
    """The Glad-Labs/poindexter#518 regression: a PENDING/Submitting
    flow run that's been stranded for 50+ hours because the worker
    died between claim and fork. Probe pages + audits with the
    state-aware title."""
    pool = _make_pool()
    notify = MagicMock()
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(200, json_data=[
            _pending_run(run_id="019e6010", name="smoky-chowchow", minutes_ago=3000),
        ]),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["stuck_count"] == 1
    assert summary["auto_crashed_count"] == 0

    notify.assert_called_once()
    kwargs = notify.call_args.kwargs
    # Title must surface the PENDING state so the operator can tell
    # the two failure modes apart at a glance.
    assert "PENDING" in kwargs["title"]
    assert "smoky-chowchow" in kwargs["title"]
    assert kwargs["severity"] == "warning"
    # Detail mentions PENDING in the state= clause.
    assert "state=PENDING" in kwargs["detail"]

    audit_event_types = [
        args[0] for query, args in pool._audit_rows
        if "audit_log" in query
    ]
    assert "probe.prefect_stuck_flow_detected" in audit_event_types


@pytest.mark.asyncio
async def test_pending_threshold_setting_respected():
    """Operator can tune the PENDING threshold independently of the
    RUNNING threshold. Lower it to 1m → a 2m-old PENDING run flips
    to stuck."""
    pool = _make_pool(setting_values={
        "prefect_stuck_flow_pending_threshold_minutes": "1",
    })
    notify = MagicMock()
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(200, json_data=[
            _pending_run(run_id="r1", name="r1", minutes_ago=2),
        ]),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["stuck_count"] == 1
    notify.assert_called_once()


@pytest.mark.asyncio
async def test_pending_thresholds_are_independent_of_running():
    """RUNNING and PENDING share the same probe but their thresholds
    are tuned separately. A 10m RUNNING run (under default 30m) is
    NOT stuck even when the PENDING threshold is 1m."""
    pool = _make_pool(setting_values={
        "prefect_stuck_flow_pending_threshold_minutes": "1",
    })
    notify = MagicMock()
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(200, json_data=[
            _run(run_id="run-r", name="running-fine", minutes_ago=10),
            _pending_run(run_id="run-p", name="pending-stuck", minutes_ago=10),
        ]),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["stuck_count"] == 1
    assert summary["running_seen"] == 2
    # Only the PENDING run should be paged.
    paged_titles = [c.kwargs["title"] for c in notify.call_args_list]
    assert any("pending-stuck" in t for t in paged_titles)
    assert not any("running-fine" in t for t in paged_titles)


@pytest.mark.asyncio
async def test_stranded_pending_auto_crashes_when_opted_in():
    """When auto_crash=true is on, PENDING strands also get the
    force-CRASHED treatment — freeing the work-pool slot without
    operator intervention."""
    pool = _make_pool(setting_values={
        "prefect_stuck_flow_auto_crash": "true",
    })
    notify = MagicMock()
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(200, json_data=[
            _pending_run(run_id="run-pp", name="stuck-pending", minutes_ago=60),
        ]),
        "/set_state": _MockResponse(201, json_data={"state": {"type": "CRASHED"}}),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["stuck_count"] == 1
    assert summary["auto_crashed_count"] == 1

    audit_event_types = [
        args[0] for query, args in pool._audit_rows
        if "audit_log" in query
    ]
    assert "probe.prefect_stuck_flow_detected" in audit_event_types
    assert "probe.prefect_stuck_flow_auto_crashed" in audit_event_types

    # set_state body still carries force=true regardless of source state.
    set_state_body = next(
        body for url, body in client.posts if url.endswith("/set_state")
    )
    assert set_state_body["force"] is True
    assert set_state_body["state"]["type"] == "CRASHED"


# ---------------------------------------------------------------------------
# Queue-backlog detection — Glad-Labs/poindexter#526
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_queue_backlog_pages_only_when_overdue_exceeds_threshold():
    """The #526 backlog symptom: scheduled runs piled up behind a held
    slot. With the default threshold of 3 and min_overdue=5m, a queue of
    5 runs overdue by >= 5 minutes fires the DISTINCT backlog page + audit
    event. Runs overdue by < 5 minutes (scheduling jitter) and future-
    scheduled runs do NOT count."""
    pool = _make_pool()
    notify = MagicMock()
    client = _MockHttpClient({
        # No RUNNING/PENDING runs — the held slot's run may have already
        # been crashed; the backlog is the standalone signal here.
        "/flow_runs/filter": _MockResponse(200, json_data=[]),
        "/flow_runs/filter?SCHEDULED": _MockResponse(200, json_data=[
            _scheduled_run(run_id="s1", name="content_generation", minutes=30),
            _scheduled_run(run_id="s2", name="content_generation", minutes=20),
            _scheduled_run(run_id="s3", name="content_generation", minutes=15),
            _scheduled_run(run_id="s4", name="content_generation", minutes=10),
            _scheduled_run(run_id="s5", name="content_generation", minutes=6),
            # Below the 5-minute minimum — scheduling jitter, not a backlog.
            _scheduled_run(run_id="s6", name="content_generation", minutes=3),
            _scheduled_run(run_id="s7", name="content_generation", minutes=1),
            # Future-scheduled (negative = in the future) → NOT overdue.
            _scheduled_run(run_id="s8", name="content_generation", minutes=-5),
        ]),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["overdue_scheduled_count"] == 5
    assert summary["queue_depth_threshold"] == 3
    assert summary["queue_backlog_detected"] is True
    assert summary["stuck_count"] == 0  # backlog is independent of stuck runs

    # A DISTINCT page fired (not the stuck-flow title).
    notify.assert_called_once()
    kwargs = notify.call_args.kwargs
    assert "backlog" in kwargs["title"].lower()
    assert kwargs["severity"] == "warning"
    assert "5" in kwargs["detail"]  # overdue count surfaced

    # The DISTINCT audit event — NOT the stuck-flow one.
    audit_event_types = [
        args[0] for query, args in pool._audit_rows
        if "audit_log" in query
    ]
    assert "probe.prefect_queue_backlog_detected" in audit_event_types
    assert "probe.prefect_stuck_flow_detected" not in audit_event_types


@pytest.mark.asyncio
async def test_queue_backlog_silent_at_or_below_threshold():
    """Exactly threshold-many overdue runs does NOT page (strict >). Three
    overdue runs at the default threshold of 3 is within tolerance — a
    couple of missed cron ticks is noise, not a pile-up."""
    pool = _make_pool()
    notify = MagicMock()
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(200, json_data=[]),
        "/flow_runs/filter?SCHEDULED": _MockResponse(200, json_data=[
            _scheduled_run(run_id="s1", name="content_generation", minutes=10),
            _scheduled_run(run_id="s2", name="content_generation", minutes=8),
            _scheduled_run(run_id="s3", name="content_generation", minutes=6),
        ]),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["overdue_scheduled_count"] == 3
    assert summary["queue_backlog_detected"] is False
    notify.assert_not_called()
    audit_event_types = [
        args[0] for query, args in pool._audit_rows
        if "audit_log" in query
    ]
    assert "probe.prefect_queue_backlog_detected" not in audit_event_types


@pytest.mark.asyncio
async def test_queue_backlog_uses_state_details_fallback():
    """When ``next_scheduled_start_time`` is absent the probe reads the
    nested ``state.state_details.scheduled_time``. Four runs overdue by
    >= 5 minutes via the fallback field still trips the default threshold of 3."""
    pool = _make_pool()
    notify = MagicMock()
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(200, json_data=[]),
        "/flow_runs/filter?SCHEDULED": _MockResponse(200, json_data=[
            _scheduled_run(run_id="s1", name="content_generation", minutes=30, use_state_details=True),
            _scheduled_run(run_id="s2", name="content_generation", minutes=20, use_state_details=True),
            _scheduled_run(run_id="s3", name="content_generation", minutes=10, use_state_details=True),
            _scheduled_run(run_id="s4", name="content_generation", minutes=6, use_state_details=True),
        ]),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["overdue_scheduled_count"] == 4
    assert summary["queue_backlog_detected"] is True
    notify.assert_called_once()


@pytest.mark.asyncio
async def test_queue_backlog_threshold_setting_respected():
    """Operator can tune ``prefect_stuck_flow_queue_depth_threshold``.
    Lower it to 1 → two overdue runs trips the backlog page."""
    pool = _make_pool(setting_values={
        "prefect_stuck_flow_queue_depth_threshold": "1",
    })
    notify = MagicMock()
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(200, json_data=[]),
        "/flow_runs/filter?SCHEDULED": _MockResponse(200, json_data=[
            _scheduled_run(run_id="s1", name="content_generation", minutes=10),
            _scheduled_run(run_id="s2", name="content_generation", minutes=8),
        ]),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["overdue_scheduled_count"] == 2
    assert summary["queue_depth_threshold"] == 1
    assert summary["queue_backlog_detected"] is True
    notify.assert_called_once()


@pytest.mark.asyncio
async def test_queue_backlog_check_failure_does_not_abort_stuck_detection():
    """A queue-check failure (the SCHEDULED filter 500s) must NOT abort the
    stuck-run detection that already ran. A stuck run is still detected +
    has cancellation requested even though the backlog query failed."""
    pool = _make_pool()
    notify = MagicMock()
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(200, json_data=[
            _run(run_id="abc", name="romantic-harrier", minutes_ago=2100),
        ]),
        "/flow_runs/filter?SCHEDULED": _MockResponse(500, text="prefect boom"),
        "/set_state": _MockResponse(201, json_data={"state": {"type": "CANCELLING"}}),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    # Stuck-run detection + cancel request unaffected by the failed queue check.
    assert summary["ok"] is True
    assert summary["stuck_count"] == 1
    assert summary["cancel_requested_count"] == 1
    # Queue check degraded gracefully: 0 overdue, no backlog page.
    assert summary["overdue_scheduled_count"] == 0
    assert summary["queue_backlog_detected"] is False
    audit_event_types = [
        args[0] for query, args in pool._audit_rows
        if "audit_log" in query
    ]
    assert "probe.prefect_stuck_flow_detected" in audit_event_types
    assert "probe.prefect_queue_backlog_detected" not in audit_event_types


@pytest.mark.asyncio
async def test_queue_backlog_jitter_below_min_overdue_does_not_page():
    """Regression for the 2026-06-05 false positive.

    With a 2-minute Prefect cron and each content_generation run completing
    in ~5-9 seconds, Prefect's scheduler queues several SCHEDULED runs whose
    expected start time has passed by only 1-4 minutes — normal scheduling
    jitter, not a real backlog. Before the fix the probe counted any run with
    overdue > 0 and fired on 10 such runs. The fix adds a minimum overdue
    duration (default 5 minutes); runs overdue by less than that don't count.

    This test simulates the exact false-positive scenario: 10 SCHEDULED runs
    that are 1-4 minutes overdue and no RUNNING/PENDING stuck run. No alert
    should fire.
    """
    pool = _make_pool()  # default queue_overdue_min_minutes=5
    notify = MagicMock()
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(200, json_data=[]),  # no stuck runs
        "/flow_runs/filter?SCHEDULED": _MockResponse(200, json_data=[
            # These simulate normal scheduling jitter — all < 5 min overdue.
            _scheduled_run(run_id="s1", name="content_generation", minutes=4),
            _scheduled_run(run_id="s2", name="content_generation", minutes=4),
            _scheduled_run(run_id="s3", name="content_generation", minutes=3),
            _scheduled_run(run_id="s4", name="content_generation", minutes=3),
            _scheduled_run(run_id="s5", name="content_generation", minutes=2),
            _scheduled_run(run_id="s6", name="content_generation", minutes=2),
            _scheduled_run(run_id="s7", name="content_generation", minutes=2),
            _scheduled_run(run_id="s8", name="content_generation", minutes=1),
            _scheduled_run(run_id="s9", name="content_generation", minutes=1),
            _scheduled_run(run_id="s10", name="content_generation", minutes=1),
        ]),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    # None of the runs reach the 5-minute minimum — none count as overdue.
    assert summary["overdue_scheduled_count"] == 0
    assert summary["queue_backlog_detected"] is False
    assert summary["queue_overdue_min_minutes"] == 5
    notify.assert_not_called()
    audit_event_types = [
        args[0] for query, args in pool._audit_rows if "audit_log" in query
    ]
    assert "probe.prefect_queue_backlog_detected" not in audit_event_types


@pytest.mark.asyncio
async def test_queue_overdue_min_minutes_setting_respected():
    """Operator can lower ``prefect_stuck_flow_queue_overdue_min_minutes``
    to catch backlogs sooner. Setting it to 2 means a 3-minute overdue run
    counts — so 4 such runs exceed the depth threshold of 3 and page."""
    pool = _make_pool(setting_values={
        "prefect_stuck_flow_queue_overdue_min_minutes": "2",
    })
    notify = MagicMock()
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(200, json_data=[]),
        "/flow_runs/filter?SCHEDULED": _MockResponse(200, json_data=[
            _scheduled_run(run_id="s1", name="content_generation", minutes=8),
            _scheduled_run(run_id="s2", name="content_generation", minutes=6),
            _scheduled_run(run_id="s3", name="content_generation", minutes=4),
            _scheduled_run(run_id="s4", name="content_generation", minutes=3),
            # Below the custom 2-minute minimum — not counted.
            _scheduled_run(run_id="s5", name="content_generation", minutes=1),
        ]),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["overdue_scheduled_count"] == 4
    assert summary["queue_overdue_min_minutes"] == 2
    assert summary["queue_backlog_detected"] is True
    notify.assert_called_once()


# ---------------------------------------------------------------------------
# CANCELLING detection + auto-cancel — 2026-07-07 concurrency-slot wedge
#
# A graceful cancel of a run whose worker/process is already dead never
# completes CANCELLING → CANCELLED (nobody confirms the kill), so it holds
# the concurrency=1 slot forever. The probe watched only RUNNING/PENDING, so
# it papered over the backlog (paging it) while never freeing the slot —
# the 2h stall on 2026-07-07. These tests pin the CANCELLING coverage.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stuck_filter_query_includes_cancelling():
    """The stuck-run filter must watch CANCELLING alongside RUNNING/PENDING.
    Without it, a run wedged in CANCELLING holding the slot is never seen —
    the probe can page the backlog symptom but never crash the holder."""
    pool = _make_pool()
    notify = MagicMock()
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(200, json_data=[]),
    })
    await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    stuck_body = next(
        b for url, b in client.posts
        if url.endswith("/flow_runs/filter")
        and b["flow_runs"]["state"]["type"]["any_"] != ["SCHEDULED"]
    )
    assert stuck_body["flow_runs"]["state"]["type"]["any_"] == [
        "RUNNING", "PENDING", "CANCELLING",
    ]


@pytest.mark.asyncio
async def test_cancelling_under_threshold_is_not_stuck():
    """A run that entered CANCELLING 2 minutes ago is a legit in-flight
    cancel — the worker is still tearing the process down. Default CANCELLING
    threshold is 10m; under it the probe leaves it alone (no page, no act)."""
    pool = _make_pool()
    notify = MagicMock()
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(200, json_data=[
            _cancelling_run(run_id="c1", name="being-cancelled", minutes_ago=2),
        ]),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["stuck_count"] == 0
    notify.assert_not_called()
    assert not any(url.endswith("/set_state") for url, _ in client.posts)


@pytest.mark.asyncio
async def test_cancelling_past_threshold_is_stuck_and_pages():
    """A run stuck in CANCELLING past the threshold (worker dead, cancel can
    never complete) is detected as stuck and paged with a CANCELLING-aware
    title so the operator can tell it apart from a RUNNING zombie."""
    pool = _make_pool(setting_values={"prefect_stuck_flow_auto_crash": "false"})
    notify = MagicMock()
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(200, json_data=[
            _cancelling_run(run_id="c1", name="qualified-corgi", minutes_ago=25),
        ]),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["stuck_count"] == 1
    notify.assert_called_once()
    kwargs = notify.call_args.kwargs
    assert "CANCELLING" in kwargs["title"]
    assert "qualified-corgi" in kwargs["title"]
    assert "state=CANCELLING" in kwargs["detail"]


@pytest.mark.asyncio
async def test_cancelling_auto_cancelled_when_opted_in():
    """With auto_crash (the auto-remediate master switch) on, a stuck
    CANCELLING run is force-transitioned to CANCELLED — completing the hung
    cancel and freeing the slot. The remediation is a CANCELLED set_state
    (NOT CRASHED — a cancel was already requested), with a distinct audit
    event so the Grafana/audit consumers can tell crash from cancel."""
    pool = _make_pool(setting_values={"prefect_stuck_flow_auto_crash": "true"})
    notify = MagicMock()
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(200, json_data=[
            _cancelling_run(run_id="c1", name="qualified-corgi", minutes_ago=25),
        ]),
        "/set_state": _MockResponse(201, json_data={"state": {"type": "CANCELLED"}}),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["stuck_count"] == 1
    assert summary["auto_cancelled_count"] == 1
    assert summary["cancel_failed_count"] == 0
    # The RUNNING/PENDING crash counter is untouched — this was a cancel.
    assert summary["auto_crashed_count"] == 0

    set_state_body = next(
        body for url, body in client.posts if url.endswith("/set_state")
    )
    assert set_state_body["force"] is True
    assert set_state_body["state"]["type"] == "CANCELLED"

    audit_event_types = [
        args[0] for query, args in pool._audit_rows if "audit_log" in query
    ]
    assert "probe.prefect_stuck_flow_detected" in audit_event_types
    assert "probe.prefect_stuck_flow_auto_cancelled" in audit_event_types
    assert "probe.prefect_stuck_flow_auto_crashed" not in audit_event_types


@pytest.mark.asyncio
async def test_cancelling_pages_only_when_auto_crash_disabled():
    """auto_crash=false → the probe pages the stuck CANCELLING run but never
    touches its state (no set_state POST) — page-only, operator-driven."""
    pool = _make_pool(setting_values={"prefect_stuck_flow_auto_crash": "false"})
    notify = MagicMock()
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(200, json_data=[
            _cancelling_run(run_id="c1", name="qualified-corgi", minutes_ago=25),
        ]),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["stuck_count"] == 1
    assert summary["auto_cancelled_count"] == 0
    assert not any(url.endswith("/set_state") for url, _ in client.posts)


@pytest.mark.asyncio
async def test_cancelling_threshold_setting_respected():
    """Operator can tune ``prefect_stuck_flow_cancelling_threshold_minutes``.
    Lower it to 3 → a 5m-stuck CANCELLING run flips to stuck."""
    pool = _make_pool(setting_values={
        "prefect_stuck_flow_cancelling_threshold_minutes": "3",
        "prefect_stuck_flow_auto_crash": "false",
    })
    notify = MagicMock()
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(200, json_data=[
            _cancelling_run(run_id="c1", name="qualified-corgi", minutes_ago=5),
        ]),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["stuck_count"] == 1
    notify.assert_called_once()


@pytest.mark.asyncio
async def test_cancelling_set_state_failure_records_cancel_failed():
    """If Prefect rejects the force-CANCELLED set_state, the probe records the
    failure in ``cancel_failed_count`` (parallel to crash_failed) so the
    operator sees the slot wasn't freed."""
    pool = _make_pool(setting_values={"prefect_stuck_flow_auto_crash": "true"})
    notify = MagicMock()
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(200, json_data=[
            _cancelling_run(run_id="c1", name="qualified-corgi", minutes_ago=25),
        ]),
        "/set_state": _MockResponse(422, text="state transition rejected"),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["stuck_count"] == 1
    assert summary["auto_cancelled_count"] == 0
    assert summary["cancel_failed_count"] == 1


# ---------------------------------------------------------------------------
# Stale-SCHEDULED reaping — 2026-07-14 chronic-backlog investigation
#
# Nothing else ever clears a SCHEDULED run once its scheduled time passes,
# so overdue_scheduled_count only ratchets upward across incidents. These
# pin the fix: SCHEDULED runs overdue past prefect_stuck_flow_queue_reap_minutes
# get force-cancelled each cycle, independent of whether the backlog page
# fires, so the count stays a live reading instead of permanent debt.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stale_scheduled_runs_reaped_past_threshold():
    """A run overdue past the default 60m reap threshold is force-CANCELLED;
    one still under the reap threshold (but over the 5m backlog floor) counts
    toward the backlog but is left alone."""
    pool = _make_pool()  # default queue_reap_minutes=60
    notify = MagicMock()
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(200, json_data=[]),
        "/flow_runs/filter?SCHEDULED": _MockResponse(200, json_data=[
            _scheduled_run(run_id="stale-1", name="content_generation", minutes=90),
            _scheduled_run(run_id="fresh-1", name="content_generation", minutes=10),
        ]),
        "/set_state": _MockResponse(201, json_data={"state": {"type": "CANCELLED"}}),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["overdue_scheduled_count"] == 2  # both still counted
    assert summary["queue_reap_minutes"] == 60
    assert summary["reaped_count"] == 1
    assert summary["reap_failed_count"] == 0
    assert summary["reaped_runs"][0]["id"] == "stale-1"

    reap_post = next(
        body for url, body in client.posts
        if url.endswith("/set_state")
    )
    assert reap_post["force"] is True
    assert reap_post["state"]["type"] == "CANCELLED"

    audit_event_types = [
        args[0] for query, args in pool._audit_rows if "audit_log" in query
    ]
    assert "probe.prefect_stuck_flow_scheduled_reaped" in audit_event_types


@pytest.mark.asyncio
async def test_reap_threshold_setting_respected():
    """Operator can tune ``prefect_stuck_flow_queue_reap_minutes`` down.
    Lowering it to 15 makes a 20m-overdue run reap-eligible."""
    pool = _make_pool(setting_values={
        "prefect_stuck_flow_queue_reap_minutes": "15",
    })
    notify = MagicMock()
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(200, json_data=[]),
        "/flow_runs/filter?SCHEDULED": _MockResponse(200, json_data=[
            _scheduled_run(run_id="s1", name="content_generation", minutes=20),
            _scheduled_run(run_id="s2", name="content_generation", minutes=10),
        ]),
        "/set_state": _MockResponse(201, json_data={"state": {"type": "CANCELLED"}}),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["queue_reap_minutes"] == 15
    assert summary["reaped_count"] == 1
    assert summary["reaped_runs"][0]["id"] == "s1"


@pytest.mark.asyncio
async def test_reap_gated_by_auto_crash_disabled():
    """An operator who has opted out of auto-remediation
    (``prefect_stuck_flow_auto_crash=false``) gets NO reaping either — the
    reap shares the same master switch as the RUNNING/PENDING/CANCELLING
    remediations. Counting toward the backlog is unaffected."""
    pool = _make_pool(setting_values={
        "prefect_stuck_flow_auto_crash": "false",
    })
    notify = MagicMock()
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(200, json_data=[]),
        "/flow_runs/filter?SCHEDULED": _MockResponse(200, json_data=[
            _scheduled_run(run_id="ancient", name="content_generation", minutes=4320),
        ]),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["overdue_scheduled_count"] == 1
    assert summary["reaped_count"] == 0
    assert not any(url.endswith("/set_state") for url, _ in client.posts)
    audit_event_types = [
        args[0] for query, args in pool._audit_rows if "audit_log" in query
    ]
    assert "probe.prefect_stuck_flow_scheduled_reaped" not in audit_event_types


@pytest.mark.asyncio
async def test_reap_failure_recorded_not_raised():
    """A rejected reap set_state lands in ``reap_failed_count`` — the cycle
    still completes ``ok`` and still logs a summary audit row so a batch of
    all-failed reaps isn't silently invisible."""
    pool = _make_pool()
    notify = MagicMock()
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(200, json_data=[]),
        "/flow_runs/filter?SCHEDULED": _MockResponse(200, json_data=[
            _scheduled_run(run_id="stale-1", name="content_generation", minutes=90),
        ]),
        "/set_state": _MockResponse(422, text="state transition rejected"),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["ok"] is True
    assert summary["reaped_count"] == 0
    assert summary["reap_failed_count"] == 1
    audit_event_types = [
        args[0] for query, args in pool._audit_rows if "audit_log" in query
    ]
    assert "probe.prefect_stuck_flow_scheduled_reaped" in audit_event_types


@pytest.mark.asyncio
async def test_reap_independent_of_backlog_page_decision():
    """Reaping and the backlog page are both driven by the same overdue
    scan but don't gate each other: a pile of very-overdue runs still pages
    with the PRE-reap count (an accurate read of what was just observed)
    AND gets reaped in the same cycle. The page detail surfaces the oldest
    overdue duration, not just the count."""
    pool = _make_pool()  # holder=None -> not progressing -> pages
    notify = MagicMock()
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(200, json_data=[]),
        "/flow_runs/filter?SCHEDULED": _MockResponse(200, json_data=[
            _scheduled_run(run_id="s1", name="content_generation", minutes=90),
            _scheduled_run(run_id="s2", name="content_generation", minutes=70),
            _scheduled_run(run_id="s3", name="content_generation", minutes=65),
            _scheduled_run(run_id="s4", name="content_generation", minutes=61),
        ]),
        "/set_state": _MockResponse(201, json_data={"state": {"type": "CANCELLED"}}),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["overdue_scheduled_count"] == 4  # exceeds default threshold of 3
    assert summary["queue_backlog_detected"] is True
    assert summary["reaped_count"] == 4

    notify.assert_called_once()
    detail = notify.call_args.kwargs["detail"]
    assert "4" in detail
    assert "90m" in detail  # oldest overdue surfaced, not just the count


# ---------------------------------------------------------------------------
# Orphan rule — a run whose worker container restarted under it (2026-09-15)
# ---------------------------------------------------------------------------


def _container_started(minutes_ago: int):
    """A ``worker_started_at_fn`` stub reporting a container start time."""
    when = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    return lambda _container: when


class TestOrphanPredicate:
    def test_run_that_predates_the_container_is_orphaned(self):
        started = datetime.now(timezone.utc) - timedelta(minutes=10)
        run = _run(run_id="r1", name="robust-woodlouse", minutes_ago=20)
        assert psfp._is_orphaned_by_worker_restart(run, started) is True

    def test_run_that_started_after_the_container_is_not(self):
        started = datetime.now(timezone.utc) - timedelta(minutes=30)
        run = _run(run_id="r1", name="fine", minutes_ago=5)
        assert psfp._is_orphaned_by_worker_restart(run, started) is False

    def test_unknown_container_clock_never_orphans(self):
        run = _run(run_id="r1", name="fine", minutes_ago=999)
        assert psfp._is_orphaned_by_worker_restart(run, None) is False

    def test_pending_is_excluded(self):
        """A PENDING run may be mid-startup right now; its own 5m threshold
        owns that case."""
        started = datetime.now(timezone.utc) - timedelta(minutes=1)
        run = _pending_run(run_id="r1", name="starting", minutes_ago=3)
        assert psfp._is_orphaned_by_worker_restart(run, started) is False

    def test_missing_start_time_is_not_orphaned(self):
        started = datetime.now(timezone.utc)
        assert psfp._is_orphaned_by_worker_restart(
            {"id": "r", "state": {"type": "RUNNING"}}, started,
        ) is False


@pytest.mark.asyncio
async def test_orphaned_run_is_crashed_immediately_below_the_flat_threshold():
    """The live case: robust-woodlouse was submitted at 14:03:06, the deploy
    restarted poindexter-prefect-worker at 14:04:42, and the run then held the
    concurrency=1 slot with 29 SCHEDULED runs piling up behind it — 13 minutes
    short of the 30m RUNNING threshold that would have reaped it."""
    notify = MagicMock()
    pool = _make_pool(setting_values={
        "prefect_stuck_flow_probe_enabled": "true",
        "prefect_stuck_flow_threshold_minutes": "30",
        "prefect_stuck_flow_auto_crash": "true",
    })
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(
            200, json_data=[_run(run_id="r1", name="robust-woodlouse", minutes_ago=17)],
        ),
        "/set_state": _MockResponse(201, json_data={"status": "ACCEPT"}),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
        worker_started_at_fn=_container_started(15),
    )
    assert summary["auto_crashed_count"] == 1
    # Force-CRASHED, not cancel-requested: there is no process to cooperate with.
    assert summary.get("cancel_requested_count", 0) == 0
    detail = " ".join(str(c.kwargs.get("detail", "")) for c in notify.call_args_list)
    assert "infrastructure is GONE" in detail


@pytest.mark.asyncio
async def test_run_started_after_the_restart_is_left_alone():
    notify = MagicMock()
    pool = _make_pool(setting_values={
        "prefect_stuck_flow_probe_enabled": "true",
        "prefect_stuck_flow_threshold_minutes": "30",
        "prefect_stuck_flow_auto_crash": "true",
    })
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(
            200, json_data=[_run(run_id="r1", name="healthy", minutes_ago=5)],
        ),
        "/set_state": _MockResponse(201, json_data={"status": "ACCEPT"}),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
        worker_started_at_fn=_container_started(60),
    )
    assert summary["auto_crashed_count"] == 0
    assert summary["stuck_count"] == 0


@pytest.mark.asyncio
async def test_unreadable_container_clock_falls_back_to_the_thresholds():
    """Fail-safe: the rule can only ever reap SOONER, never reap something the
    old code would have spared."""
    notify = MagicMock()
    pool = _make_pool(setting_values={
        "prefect_stuck_flow_probe_enabled": "true",
        "prefect_stuck_flow_threshold_minutes": "30",
        "prefect_stuck_flow_auto_crash": "true",
    })
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(
            200, json_data=[_run(run_id="r1", name="young", minutes_ago=17)],
        ),
        "/set_state": _MockResponse(201, json_data={"status": "ACCEPT"}),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
        worker_started_at_fn=lambda _c: None,
    )
    assert summary["auto_crashed_count"] == 0
    assert summary["stuck_count"] == 0


@pytest.mark.asyncio
async def test_orphan_reaping_can_be_switched_off():
    notify = MagicMock()
    pool = _make_pool(setting_values={
        "prefect_stuck_flow_probe_enabled": "true",
        "prefect_stuck_flow_threshold_minutes": "30",
        "prefect_stuck_flow_auto_crash": "true",
        "prefect_stuck_flow_orphan_reap_enabled": "false",
    })
    called = []
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(
            200, json_data=[_run(run_id="r1", name="robust-woodlouse", minutes_ago=17)],
        ),
        "/set_state": _MockResponse(201, json_data={"status": "ACCEPT"}),
    })

    def _fn(container):
        called.append(container)
        return datetime.now(timezone.utc)

    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
        worker_started_at_fn=_fn,
    )
    assert called == []  # no docker call at all when the rule is off
    assert summary["auto_crashed_count"] == 0


# --- the run's OWN heartbeat (content_flow_run_id) ---------------------------
#
# content.persist_task moves the task to awaiting_approval with three graph
# nodes still to run. The in_progress lookup then finds nothing and the probe
# fell back to its flat 30-minute age rule: 7 of 36 runs (2026-09-06 → 10-06)
# were cancelled mid-finalize, two of them later published with no social
# drafts. The 2026-10-04 run was cancelled 40 s after its last node started.

_SETTINGS = {
    "prefect_stuck_flow_probe_enabled": "true",
    "prefect_stuck_flow_threshold_minutes": "30",
    "prefect_stuck_flow_progress_stall_minutes": "20",
}


def test_running_is_stuck_exact_holder_maps_even_with_two_runs():
    holder = {"task_id": "t", "minutes": 1.0}
    assert not psfp._running_is_stuck(
        age_minutes=45, flat_threshold_minutes=30, stall_minutes=20,
        holder=holder, running_run_count=2, exact_holder=True,
    )
    assert psfp._running_is_stuck(
        age_minutes=45, flat_threshold_minutes=30, stall_minutes=20,
        holder={"task_id": "t", "minutes": 25.0}, running_run_count=2, exact_holder=True,
    )


@pytest.mark.asyncio
async def test_a_run_finishing_after_persist_task_is_not_cancelled():
    """The 2026-10-04 incident: RUNNING 31 min, no in_progress task (persist
    already moved it to awaiting_approval), its own last node 40 s ago."""
    notify = MagicMock()
    pool = _make_pool(
        setting_values=_SETTINGS,
        inprogress_row=None,
        run_rows={"r1": {"task_id": "b4cb6894", "minutes": 0.7}},
    )
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(
            200, json_data=[_run(run_id="r1", name="encouraging-cassowary", minutes_ago=31)],
        ),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["stuck_count"] == 0


@pytest.mark.asyncio
async def test_a_run_whose_own_task_stalled_is_still_stuck():
    notify = MagicMock()
    pool = _make_pool(
        setting_values=_SETTINGS,
        inprogress_row=None,
        run_rows={"r1": {"task_id": "t", "minutes": 26.0}},
    )
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(
            200, json_data=[_run(run_id="r1", name="stalled-run", minutes_ago=31)],
        ),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["stuck_count"] == 1


@pytest.mark.asyncio
async def test_without_a_run_stamp_the_old_fallback_still_applies():
    """Tasks claimed before the column existed carry no run id: the flat
    age rule still catches a genuinely stuck run."""
    notify = MagicMock()
    pool = _make_pool(setting_values=_SETTINGS, inprogress_row=None, run_rows={})
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(
            200, json_data=[_run(run_id="r1", name="old-run", minutes_ago=31)],
        ),
    })
    summary = await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    )
    assert summary["stuck_count"] == 1


# --- a brand-new run beside a dead run's leftover task (2026-12-23) ----------
#
# A cancelled run leaves its task in_progress until the stale sweep, 30 min
# later. The next run has claimed nothing yet, so the probe had no heartbeat of
# its own to read, took the leftover's, and cancelled steel-chital 0.2 s after
# it started. 36 runs were cut short like this from June to December.


async def _probe_new_run(*, minutes_ago: int, stall: float):
    notify = MagicMock()
    pool = _make_pool(
        setting_values={**_SETTINGS, "prefect_stuck_flow_auto_crash": "true"},
        inprogress_row={"task_id": "orphan", "last_progress_at": "x", "minutes": stall},
        run_rows={},  # the new run has claimed nothing
    )
    client = _MockHttpClient({
        "/flow_runs/filter": _MockResponse(
            200, json_data=[_run(run_id="r2", name="steel-chital", minutes_ago=minutes_ago)],
        ),
        "/set_state": _MockResponse(201, json_data={"status": "ACCEPT"}),
    })
    return await psfp.run_prefect_stuck_flow_probe(
        pool, notify_fn=notify, http_client_factory=lambda: client,
    ), notify


@pytest.mark.asyncio
async def test_brand_new_run_is_not_blamed_for_a_dead_runs_task():
    summary, notify = await _probe_new_run(minutes_ago=0, stall=31.0)
    assert summary["stuck_count"] == 0
    assert summary["cancel_requested_count"] == 0
    notify.assert_not_called()


@pytest.mark.asyncio
async def test_a_run_that_claims_nothing_for_the_stall_window_is_still_cancelled():
    """The guard buys a new run time to claim, not a licence to hang."""
    summary, _ = await _probe_new_run(minutes_ago=21, stall=52.0)
    assert summary["stuck_count"] == 1
    assert summary["cancel_requested_count"] == 1
