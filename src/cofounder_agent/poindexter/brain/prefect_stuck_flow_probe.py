"""Prefect stuck-flow probe — detect ``content_generation`` flow runs
that have been in state=RUNNING longer than humans would believe.

Captured 2026-05-26: a single ``content_generation`` flow run
(``romantic-harrier``) sat in state=RUNNING for **35 hours** with
``total_run_time=0.0s``. Prefect's state machine never received a
crash signal — the worker process backing it died/disconnected and
Prefect was happy to hold the slot indefinitely. With one stuck flow
run holding the deployment's concurrency slot, **every subsequent
cron-scheduled run piled up behind it**, the content pipeline went
idle, and the only operator signal was a downstream
``cost_freshness`` staleness alert. The brain's reasoner then
pattern-matched that into an Ollama-unresponsive guess that was
wrong — by which point the queue had been blocked for a day and a
half.

This probe closes that gap. Every brain cycle it queries Prefect for
``content_generation`` runs whose ``start_time`` is older than
``prefect_stuck_flow_threshold_minutes`` (default 30) AND whose
``state.type == 'RUNNING'``. Matches get:

  1. ``notify_operator()`` paged (Telegram + Discord) with the run id,
     age, and a one-liner fix instruction.
  2. ``audit_log`` row written (``probe.prefect_stuck_flow_detected``).
  3. Auto-remediated via Prefect's ``/set_state`` API — gated behind
     ``prefect_stuck_flow_auto_crash`` (default ``"true"`` as of
     Glad-Labs/poindexter#526; the threshold is now tuned across two
     captured incidents — romantic-harrier 35h RUNNING and
     smoky-chowchow 50h PENDING — so hands-off recovery is the default.
     An operator who wants page-only behaviour can set the app_setting
     back to ``false``). RUNNING requests CANCELLING (see the
     2026-07-14 note below); PENDING force-CRASHES (nothing was ever
     forked); CANCELLING force-CANCELLES (completes an already-hung
     cancel).

It ALSO detects the *queue-backlog* symptom directly (#526): scheduled
runs that have piled up behind a held concurrency slot. A SCHEDULED run
whose scheduled start time is in the past is "overdue"; when the overdue
count exceeds ``prefect_stuck_flow_queue_depth_threshold`` (default 3)
the probe emits a DISTINCT ``probe.prefect_queue_backlog_detected``
audit event + page, so the backlog surfaces even before the held run
crosses the stuck-duration threshold.

Progress-aware (2026-06-19): both the RUNNING-stuck decision and the
queue-backlog page now consult ``pipeline_tasks.last_progress_at`` — a
per-node heartbeat the content pipeline stamps on every graph node start. A
RUNNING run is stuck only when its in_progress task has made NO node progress
for ``prefect_stuck_flow_progress_stall_minutes`` (default 20), so a legit
media-heavy run that keeps advancing nodes is never auto-crashed, and the
backlog page is suppressed while the slot-holder is progressing. When the
heartbeat is NULL (pre-migration task / write never landed) the probe falls
back to the flat ``prefect_stuck_flow_threshold_minutes`` age check, so
detection never regresses.

CANCELLING coverage (2026-07-07): a run wedged in **CANCELLING** — the state
a run enters when a cancel is requested but the worker/process is already
dead, so nobody completes the CANCELLING → CANCELLED transition — holds the
concurrency slot indefinitely. The RUNNING/PENDING-only scan was blind to it,
so two such runs (``qualified-corgi`` 62m, ``inscrutable-gharial`` 28m) wedged
the content-pool for 2h+ while the probe could only page the backlog symptom.
The probe now watches CANCELLING too: a run stuck there past
``prefect_stuck_flow_cancelling_threshold_minutes`` (default 10) is
force-CANCELLED (completing the hung cancel), which frees the slot — the
CANCELLING analogue of the RUNNING force-CRASHED path. See
project_prefect_concurrency_zombie_stall.

Cooperative-cancel-first for RUNNING (2026-07-14): force-CRASHED is a pure
Prefect-orchestration-database label change — it never signals the worker's
subprocess. For a ``process``-type work pool that created a split-brain
zombie: Prefect frees the concurrency slot believing the run is dead, a new
run dispatches into it, and the ORIGINAL subprocess — never asked to
stop — keeps running, fighting the new run for the same shared GPU lock.
Captured live: task 820bedd6's run was auto-crashed at 01:55 UTC, freeing
the slot for task f9ed9931's run 10 seconds later, while 820bedd6's actual
process kept executing QA-rail LLM calls until 03:16 — over an hour after
Prefect had already called it dead; f9ed9931 was itself auto-crashed at
03:06 for the same reason while still contending with the 820bedd6 zombie,
and lost a vision-QA verdict entirely to a 900s GPU-lock timeout caused by
the contention. The RUNNING path now requests CANCELLING instead of
force-CRASHED — Prefect's native, worker-driven kill signal, which the
CANCELLING section above already documents as completing "in seconds" for
a live ``process``-type worker. A dead worker simply leaves the run in
CANCELLING, where the existing CANCELLING-stall watch (above) forces it
through after ``prefect_stuck_flow_cancelling_threshold_minutes`` — the
same fallback already trusted for the 2026-07-07 incident, just entered via
a different door. PENDING is unaffected (nothing was ever forked, so
there's no subprocess to ask nicely) and still force-CRASHES directly.

Stale SCHEDULED backlog reaping (2026-07-14): the remediations above all
target the RUNNING/PENDING/CANCELLING run holding the concurrency slot — none
of them touch the SCHEDULED runs stacked up behind it. Investigating a report
of the queue-backlog page "chronically firing" found the page was actually
correct every time it fired (each firing lines up exactly with a stuck-flow
detection in ``audit_log``), and the progress-aware suppression was already
correctly silencing it once a healthy run resumed. The real gap: nothing
ever cancels a SCHEDULED run once its time passes, so ``overdue_scheduled_count``
only ratchets upward — every resolved incident's backlog survives as
permanent debt on top of the next one's. 144 overdue SCHEDULED runs were
still sitting there (one three days stale) after the slot-holder had been
healthy and progressing for the better part of an hour, because nothing had
ever swept them. The probe now force-cancels SCHEDULED runs overdue past
``prefect_stuck_flow_queue_reap_minutes`` (default 60m) as part of the same
queue-backlog check — see that setting's docstring for the full incident.
This is cleanup, not an incident in itself, so it logs one summary
``audit_log`` row per cycle rather than paging.

Why no in-memory dedupe like ``glitchtip_triage_probe``: there should
never be MORE than one stuck flow run at a time on the
``content_generation`` deployment (concurrency=1). If the same run is
still stuck on the next cycle that's a re-page worth seeing —
operator hasn't acted. If two flow runs are simultaneously stuck,
that's a different bug and we want to see both.

Standalone — stdlib + ``httpx`` only (same brain-only deps as
``glitchtip_triage_probe``).
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import UTC, datetime
from typing import Any

try:  # pragma: no cover — only fails when the dep is uninstalled
    import httpx
except ImportError:  # pragma: no cover
    httpx = None  # type: ignore[assignment]

from poindexter.brain.docker_utils import localize_url
from poindexter.brain.operator_notifier import notify_operator

logger = logging.getLogger("brain.prefect_stuck_flow_probe")


# ---------------------------------------------------------------------------
# Tunables — ALL read from app_settings at probe time so the operator can
# adjust without redeploying the brain. Defaults are conservative; expect
# the operator to tune the threshold downward as confidence builds.
# ---------------------------------------------------------------------------

ENABLED_SETTING_KEY = "prefect_stuck_flow_probe_enabled"
ENABLED_DEFAULT = "true"

# Where Prefect's REST API is reachable from the brain. Defaults match the
# in-stack compose service name. ``localize_url`` rewrites localhost →
# host.docker.internal only when the brain runs inside the container.
BASE_URL_SETTING_KEY = "prefect_api_base_url"
BASE_URL_DEFAULT = "http://prefect-server:4200/api"

# Which flow names to probe. The content pipeline is the one that bit us;
# operators can add more (e.g. dev_diary_compositor if it ever becomes a
# separate flow) by comma-separating slugs in the app_setting.
FLOW_NAMES_SETTING_KEY = "prefect_stuck_flow_flow_names"
FLOW_NAMES_DEFAULT = "content_generation"

# A flow run that's been RUNNING this long is suspicious. The captured
# romantic-harrier sat for 35h, so 30min is ~70x the normal duration
# (typical content_generation finishes in 5-10 min). Tune lower if the
# operator wants tighter detection; tune higher if a legitimately-long
# run is firing false positives.
THRESHOLD_MINUTES_SETTING_KEY = "prefect_stuck_flow_threshold_minutes"
THRESHOLD_MINUTES_DEFAULT = 30

# Stranded-PENDING threshold. A flow that's been PENDING/Submitting
# for more than a few minutes almost always means the worker died
# between claiming and forking — the run holds the concurrency slot
# forever and the work pool blocks. Captured 2026-05-25 → 2026-05-27:
# smoky-chowchow sat PENDING for 50+ hours. See
# Glad-Labs/poindexter#518. Typical submit completes in seconds;
# 5min is conservative. Tune lower for tighter detection.
PENDING_THRESHOLD_MINUTES_SETTING_KEY = "prefect_stuck_flow_pending_threshold_minutes"
PENDING_THRESHOLD_MINUTES_DEFAULT = 5

# Stuck-CANCELLING threshold. A run enters CANCELLING when a cancel is
# requested; the WORKER is then responsible for killing the process and
# completing CANCELLING → CANCELLED. If the worker/process is already dead
# (host/WSL/power event), nobody confirms the kill, so the run hangs in
# CANCELLING **holding the concurrency slot forever** — and a RUNNING/PENDING-
# only scan is blind to it. Captured 2026-07-07: qualified-corgi sat
# CANCELLING for 62 min and inscrutable-gharial for 28 min, wedging the
# content-pool while ~73 scheduled runs piled up behind them. A genuine cancel
# of a `process`-type worker completes in seconds; 10 min without terminalizing
# means the holder is dead and the cancel must be forced through. See
# project_prefect_concurrency_zombie_stall.
CANCELLING_THRESHOLD_MINUTES_SETTING_KEY = "prefect_stuck_flow_cancelling_threshold_minutes"
CANCELLING_THRESHOLD_MINUTES_DEFAULT = 10

# State.type values the probe watches. PENDING covers Submitting + any other
# PENDING sub-state names Prefect emits. CANCELLING is watched because a run
# whose worker died mid-cancel hangs there holding the concurrency slot,
# invisible to a RUNNING/PENDING-only scan (the 2026-07-07 wedge).
WATCHED_STATE_TYPES: list[str] = ["RUNNING", "PENDING", "CANCELLING"]

# Auto-remediation. When enabled, every detected stuck run gets its
# state force-transitioned to CRASHED so subsequent scheduled runs can
# dispatch immediately instead of waiting on operator intervention.
# Defaults to TRUE as of Glad-Labs/poindexter#526 — the threshold is
# now tuned across two captured incidents (romantic-harrier 35h RUNNING,
# smoky-chowchow 50h PENDING) so hands-off recovery is the safe default.
# The operator can still flip the app_setting back to false for
# page-only behaviour (see the page before the brain takes action).
# ---------------------------------------------------------------------------
# Orphan rule (2026-09-15): proof beats patience.
#
# A deploy that rebuilds the prefect-worker image recreates the container, and
# every flow subprocess it had submitted dies with it — but Prefect keeps the
# run in RUNNING, and on a concurrency=1 pool that one zombie blocks the whole
# queue. Measured: run `robust-woodlouse` was submitted 14:03:06, the container
# restarted 14:04:42, and by 14:20 the probe was correctly paging about 29
# overdue SCHEDULED runs (oldest 62m) while the zombie itself still had 13
# minutes to go before the flat 30m RUNNING threshold would touch it.
#
# The thresholds above are heuristics about time. This is not: a run whose
# start_time precedes the worker container's StartedAt CANNOT still own a
# subprocess — the restart killed it. Such a run is force-CRASHED immediately,
# skipping the cooperative-cancel path (there is no process left to cooperate).
#
# Fail-safe: if the container's start time is unreadable for any reason
# (docker unavailable, wrong container name, parse failure) the rule yields
# nothing and every run falls through to the existing thresholds — this can
# only ever reap SOONER, never reap something the old code would have spared.
#
# PENDING is deliberately excluded: a PENDING run may have been submitted
# moments ago and be legitimately mid-startup, and its threshold is already
# 5 minutes. RUNNING and CANCELLING both assert infrastructure exists, which
# is exactly the claim the restart falsified.
# Bounded so a wedged docker CLI cannot stall the brain cycle.
DOCKER_INSPECT_TIMEOUT_SECONDS = 10
ORPHAN_REAP_SETTING_KEY = "prefect_stuck_flow_orphan_reap_enabled"
ORPHAN_REAP_DEFAULT = True
WORKER_CONTAINER_SETTING_KEY = "prefect_stuck_flow_worker_container"
WORKER_CONTAINER_DEFAULT = "poindexter-prefect-worker"
ORPHANABLE_STATE_TYPES = ("RUNNING", "CANCELLING")

AUTO_CRASH_SETTING_KEY = "prefect_stuck_flow_auto_crash"
AUTO_CRASH_DEFAULT = "true"

# Queue-backlog detection (#526). A SCHEDULED run whose scheduled start
# time is in the past is "overdue" — it should have dispatched already
# but couldn't, almost always because the single concurrency slot is
# held by a stuck/PENDING run. When the count of overdue SCHEDULED runs
# exceeds this threshold the probe pages with a DISTINCT signal, so the
# backlog surfaces even before the held run crosses the stuck-duration
# threshold. Default 3 = a couple of missed ticks is noise; a real
# pile-up is several.
QUEUE_DEPTH_THRESHOLD_SETTING_KEY = "prefect_stuck_flow_queue_depth_threshold"
QUEUE_DEPTH_THRESHOLD_DEFAULT = 3

# Minimum overdue duration before a SCHEDULED run counts toward the
# queue-backlog threshold. With a 2-minute cron interval and each run
# completing in ~5-9 seconds, Prefect can have several SCHEDULED runs
# whose scheduled_time is in the past by 1-2 minutes — this is normal
# scheduling jitter, NOT a real backlog. Setting a floor of 5 minutes
# ensures we only count runs that have genuinely been waiting, i.e.
# ones that would have dispatched by now if the concurrency slot were
# free. (Default 5 matches the PENDING stuck threshold — a run overdue
# by less than 5 minutes is noise; one overdue by 5+ minutes is a
# strong signal of a held slot.)
QUEUE_OVERDUE_MIN_MINUTES_SETTING_KEY = "prefect_stuck_flow_queue_overdue_min_minutes"
QUEUE_OVERDUE_MIN_MINUTES_DEFAULT = 5

# Stale-SCHEDULED reaping (2026-07-14). Nothing in Prefect or this probe ever
# clears a SCHEDULED run once its scheduled time passes — it just sits
# SCHEDULED forever, so ``overdue_scheduled_count`` only ever ratchets
# upward, permanently, across every incident. A SCHEDULED run this far
# overdue will never usefully dispatch late: the flow is a stateless poller
# (every tick claims whatever ``pipeline_tasks`` row is pending, if any — see
# the module docstring), so an ancient tick is pure accounting debt, not real
# waiting work, and cancelling it never drops anything a fresher tick
# wouldn't cover just as well. Captured 2026-07-14: after the five-run
# RUNNING/CANCELLING zombie chain below resolved and a healthy run was
# actively progressing (confirmed via ``pipeline_tasks.last_progress_at``),
# 144 SCHEDULED runs remained overdue — including one from 2026-07-11, three
# days stale — and the backlog page (``dedup_key=prefect_queue_backlog``) had
# fired 574 times since 2026-05-31 with the count never once resetting. This
# is what actually made the alert feel chronic: the depth threshold and the
# progress-aware suppression (below) were both already correct, but the
# metric they gate on had no way to reflect that a wedge had cleared. Default
# 60 minutes comfortably exceeds every other threshold in this file (the
# longest, RUNNING flat-age, is 30m) and the observed healthy backlog
# self-drain time (~40m during this same incident's 00:03-00:40 UTC window),
# so it only reaps entries no plausible healthy recovery would still be
# waiting on. Gated by the same ``AUTO_CRASH_SETTING_KEY`` master switch as
# the other remediations below.
QUEUE_REAP_MINUTES_SETTING_KEY = "prefect_stuck_flow_queue_reap_minutes"
QUEUE_REAP_MINUTES_DEFAULT = 60

# Progress-aware stall threshold. A RUNNING content_generation run with NO
# graph-node progress (pipeline_tasks.last_progress_at) for this many minutes
# is stuck — regardless of total RUNNING age. This replaces the flat
# THRESHOLD_MINUTES check whenever a heartbeat is present, so a legit
# media-heavy run that keeps advancing nodes is never auto-crashed, and the
# queue-backlog page is suppressed while the slot-holder is progressing. NULL
# heartbeat (pre-migration row / write never landed) falls back to the flat
# THRESHOLD_MINUTES path. Default 20 sits above the longest observed
# single-node gap (~13m); tune down as confidence builds.
PROGRESS_STALL_MINUTES_SETTING_KEY = "prefect_stuck_flow_progress_stall_minutes"
PROGRESS_STALL_MINUTES_DEFAULT = 20

# Probe interval — same 5-minute brain cycle as siblings. Internal
# behaviour: the probe is cheap (one POST + maybe one set_state per
# stuck run), so per-cycle is fine.
PROBE_INTERVAL_SECONDS = 300

# Per-request HTTP timeouts. Prefect's API is local so these are tight.
HTTP_CONNECT_TIMEOUT_S = 3.0
HTTP_READ_TIMEOUT_S = 10.0


# ---------------------------------------------------------------------------
# Settings I/O
# ---------------------------------------------------------------------------


async def _read_setting(pool, key: str, default: str = "") -> str:
    """Read a string app_settings value. Defaults gracefully on failure."""
    try:
        val = await pool.fetchval(
            "SELECT value FROM app_settings WHERE key = $1",
            key,
        )
    except Exception as exc:
        logger.warning(
            "[PREFECT_STUCK_FLOW] Could not read %s from app_settings: %s",
            key, exc,
        )
        return default
    if val is None:
        return default
    return str(val)


async def _read_int(pool, key: str, default: int) -> int:
    raw = (await _read_setting(pool, key, str(default))).strip()
    try:
        return int(raw)
    except (TypeError, ValueError):
        return default


async def _read_bool(pool, key: str, default: bool) -> bool:
    raw = (await _read_setting(pool, key, "true" if default else "false")).strip().lower()
    return raw in ("true", "1", "yes", "on")


# ---------------------------------------------------------------------------
# Prefect API helpers
# ---------------------------------------------------------------------------


async def _fetch_flow_runs_in_states(
    client: Any, base_url: str, flow_names: list[str], state_types: list[str],
) -> list[dict[str, Any]]:
    """POST ``/flow_runs/filter`` for runs in the named states across
    the named flows.

    Returns the raw list of run dicts. Prefect's filter accepts a flow
    name filter directly so we don't pull every running flow and post-
    filter — that's both cheaper and safer if the operator runs other
    flows on the same Prefect we don't care about.
    """
    payload = {
        "sort": "START_TIME_ASC",
        "limit": 50,
        "flow_runs": {
            "state": {"type": {"any_": list(state_types)}},
        },
        "flows": {
            "name": {"any_": flow_names},
        },
    }
    resp = await client.post(
        f"{base_url.rstrip('/')}/flow_runs/filter",
        json=payload,
    )
    if resp.status_code >= 400:
        logger.warning(
            "[PREFECT_STUCK_FLOW] /flow_runs/filter returned %d: %s",
            resp.status_code, resp.text[:200],
        )
        return []
    return resp.json() or []


# Back-compat alias — keep the old name resolvable for any out-of-tree
# importers (the brain daemon imports the high-level entry point, but
# this helper has been around long enough to warrant a soft landing).
_fetch_running_flow_runs = _fetch_flow_runs_in_states


async def _fetch_scheduled_runs(
    client: Any, base_url: str, flow_names: list[str],
) -> list[dict[str, Any]]:
    """POST ``/flow_runs/filter`` for SCHEDULED runs across the named flows.

    Mirrors :func:`_fetch_flow_runs_in_states` payload shape but pins the
    state type to SCHEDULED — these are the runs that have been queued
    (by the cron) but not yet dispatched. When the single concurrency
    slot is held, they pile up here. Returns the raw list of run dicts.
    """
    payload = {
        "sort": "EXPECTED_START_TIME_ASC",
        "limit": 200,
        "flow_runs": {
            "state": {"type": {"any_": ["SCHEDULED"]}},
        },
        "flows": {
            "name": {"any_": flow_names},
        },
    }
    resp = await client.post(
        f"{base_url.rstrip('/')}/flow_runs/filter",
        json=payload,
    )
    if resp.status_code >= 400:
        logger.warning(
            "[PREFECT_STUCK_FLOW] scheduled /flow_runs/filter returned %d: %s",
            resp.status_code, resp.text[:200],
        )
        return []
    return resp.json() or []


def _scheduled_overdue_minutes(run: dict[str, Any]) -> int | None:
    """How many minutes a SCHEDULED run is overdue, or None.

    The run's intended dispatch time lives on the run itself. Prefect
    surfaces it as ``next_scheduled_start_time`` on the flow-run object;
    when that's absent it's nested under
    ``state.state_details.scheduled_time``. Positive age (via
    :func:`_age_minutes`) means the scheduled time is in the PAST — i.e.
    the run is overdue. Returns None if neither timestamp is present or
    parseable (caller treats None as "can't reason about it — skip").
    """
    state = run.get("state") or {}
    state_details = state.get("state_details") or {}
    candidates = (
        run.get("next_scheduled_start_time"),
        state_details.get("scheduled_time"),
    )
    for ts in candidates:
        age = _age_minutes(ts)
        if age is not None:
            return age
    return None


async def _force_flow_run_state(
    client: Any, base_url: str, run_id: str, *,
    target_type: str, target_name: str, message: str,
) -> bool:
    """Force-transition a run to a terminal state. Returns True on 201.

    Mirrors the manual ``curl ... /set_state`` calls the operator used to
    unstick zombies (``romantic-harrier`` CRASHED 2026-05-26; the CANCELLING
    slot-holders force-CANCELLED 2026-07-07). ``force: true`` is REQUIRED —
    Prefect rejects naive RUNNING → CRASHED or CANCELLING → CANCELLED
    transitions as invalid; the force flag is what makes probe/operator-driven
    terminalization go through. Any terminal state (CRASHED / CANCELLED) frees
    the work-pool concurrency slot the run was holding.
    """
    payload = {
        "state": {"type": target_type, "name": target_name, "message": message},
        "force": True,
    }
    try:
        resp = await client.post(
            f"{base_url.rstrip('/')}/flow_runs/{run_id}/set_state",
            json=payload,
        )
    except Exception as exc:
        logger.warning(
            "[PREFECT_STUCK_FLOW] set_state POST failed for %s: %s",
            run_id, exc,
        )
        return False
    if resp.status_code == 201:
        return True
    logger.warning(
        "[PREFECT_STUCK_FLOW] set_state returned %d for %s: %s",
        resp.status_code, run_id, resp.text[:200],
    )
    return False


async def _crash_flow_run(
    client: Any, base_url: str, run_id: str, age_minutes: int, state_type: str = "RUNNING",
) -> bool:
    """Force-transition a stuck PENDING run to CRASHED. True on 201.

    Thin wrapper over :func:`_force_flow_run_state` preserved for the crash
    path (and any out-of-tree callers). PENDING has no infrastructure yet
    (nothing was ever forked), so there's nothing to cooperatively cancel —
    force-CRASHED is the only option. RUNNING takes the cooperative-cancel
    path instead (:func:`_request_flow_run_cancellation`); CANCELLING runs
    take the force-CANCELLED path — completing an already-requested cancel.
    """
    return await _force_flow_run_state(
        client, base_url, run_id,
        target_type="CRASHED", target_name="Crashed",
        message=(
            f"Auto-crashed by brain.prefect_stuck_flow_probe — flow run held "
            f"{state_type} for {age_minutes} minutes with no progress, "
            f"blocking subsequent dispatches."
        ),
    )


async def _request_flow_run_cancellation(
    client: Any, base_url: str, run_id: str, age_minutes: int,
) -> bool:
    """Request cancellation of a stuck RUNNING run. True on 201.

    2026-07-14: a stuck RUNNING run used to be force-CRASHED directly —
    a pure orchestration-database label change (see
    :func:`_force_flow_run_state`'s docstring) that never touches the
    worker's actual subprocess. For a ``process``-type work pool that
    creates a split-brain zombie: Prefect believes the run is dead and
    frees its concurrency slot for the next dispatch, but the original
    subprocess — never asked to stop — keeps right on running, competing
    with the newly-dispatched run for the same shared GPU lock. Captured
    live: task 820bedd6 was auto-crashed at 01:55 UTC, freeing the slot
    for task f9ed9931's run 10 seconds later, while 820bedd6's actual
    process (PID 143) kept executing QA-rail LLM calls until 03:16 —
    over an hour after Prefect had already called it dead. f9ed9931 was
    itself auto-crashed at 03:06 for the same reason, contending with
    the still-alive 820bedd6 zombie the whole time; a vision-QA rail
    lost its verdict entirely to a 900s GPU-lock timeout caused by the
    contention.

    Requesting CANCELLING instead asks the *worker that owns the
    subprocess* to do the killing — Prefect's native mechanism for
    ``process``-type pools, which the module docstring's own CANCELLING
    section already documents as completing "in seconds" for a live
    worker. If the worker is ALSO dead (the scenario the original
    force-CRASHED path was built for), the run simply stays in
    CANCELLING and the existing stuck-CANCELLING watch (this same probe,
    next cycle, past ``prefect_stuck_flow_cancelling_threshold_minutes``)
    force-completes it — the fallback this repo already has, tested, and
    trusts. Net effect: a live-but-slow worker gets a clean, fast, correct
    reclaim instead of spawning a zombie; a genuinely-dead worker still
    gets reclaimed, just up to ``cancelling_threshold_min`` minutes later
    than an immediate crash would have. See ``project_prefect_concurrency
    _zombie_stall`` — this closes a *different* gap in the same failure
    class the CANCELLING-stall fix (2026-07-07) addressed.
    """
    return await _force_flow_run_state(
        client, base_url, run_id,
        target_type="CANCELLING", target_name="Cancelling",
        message=(
            f"Cancellation requested by brain.prefect_stuck_flow_probe — "
            f"flow run held RUNNING for {age_minutes} minutes with no "
            f"progress. Asking the owning worker to stop its subprocess "
            f"cleanly; will be force-completed if still CANCELLING past "
            f"the cancelling-stall threshold."
        ),
    )


def _age_minutes(start_time_iso: str | None) -> int | None:
    """Minutes between ``start_time_iso`` and now (UTC).

    Returns None if the timestamp is missing or unparseable — the
    caller treats None as "skip this run, can't reason about its
    age safely".
    """
    start = _parse_iso(start_time_iso)
    if start is None:
        return None
    delta = datetime.now(UTC) - start
    return int(delta.total_seconds() // 60)


def _parse_iso(value: str | None) -> datetime | None:
    """UTC-aware datetime from an ISO-8601 string, or ``None``.

    Shared by the age helpers and the orphan rule so Prefect timestamps and
    docker's (nanosecond-precision, 'Z'-suffixed) StartedAt are read the same
    way. Naive input is assumed UTC, matching what both sources emit.
    """
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed


def _run_age_minutes(run: dict[str, Any]) -> int | None:
    """Pick the right timestamp for a run's "age in current state".

    RUNNING runs have a ``start_time`` (set on the PENDING → RUNNING
    transition), so we keep the existing semantics for back-compat.
    PENDING runs never transitioned to RUNNING so ``start_time`` is
    null; fall back to ``state.timestamp`` (when the run entered
    PENDING) and finally ``created`` so we never silently skip.
    """
    state = run.get("state") or {}
    state_type = state.get("type") or ""
    if state_type == "RUNNING":
        candidates = (run.get("start_time"), state.get("timestamp"), run.get("created"))
    else:
        candidates = (state.get("timestamp"), run.get("start_time"), run.get("created"))
    for ts in candidates:
        age = _age_minutes(ts)
        if age is not None:
            return age
    return None


# ---------------------------------------------------------------------------
# Progress-aware stuck detection (reads the pipeline's per-node heartbeat)
# ---------------------------------------------------------------------------


async def _read_inprogress_progress(pool) -> dict[str, Any] | None:
    """Heartbeat age of the most-recently-progressing ``in_progress`` task.

    Reads ``pipeline_tasks.last_progress_at`` (stamped by the content pipeline
    on every graph-node start) for the in_progress row that progressed most
    recently. Returns ``{"task_id": str, "minutes": float | None}`` where
    ``minutes`` is wall-clock minutes since the last node started, or ``None``
    for ``minutes`` when the column is NULL (pre-heartbeat task / write never
    landed). Returns ``None`` (no dict) when nothing is in_progress — i.e. no
    slot holder at all.

    With the content deployment at concurrency=1 there is at most one
    in_progress row, so this single read answers "is the slot-holder
    progressing?" exactly. Best-effort: any DB error returns None and the
    caller treats "can't tell" as "use the legacy duration threshold."
    """
    try:
        row = await pool.fetchrow(
            """
            SELECT task_id,
                   last_progress_at,
                   EXTRACT(EPOCH FROM (now() - last_progress_at)) / 60.0 AS minutes
            FROM pipeline_tasks
            WHERE status = 'in_progress'
            ORDER BY last_progress_at DESC NULLS LAST
            LIMIT 1
            """
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "[PREFECT_STUCK_FLOW] in_progress progress read failed: %s", exc,
        )
        return None
    if row is None:
        return None
    minutes = row["minutes"]
    return {
        "task_id": str(row["task_id"]),
        "minutes": float(minutes) if minutes is not None else None,
    }


async def _read_run_progress(pool, flow_run_id: str) -> dict[str, Any] | None:
    """Heartbeat age of the task THIS flow run claimed, whatever its status.

    ``pipeline_tasks.content_flow_run_id`` is stamped by the content flow when
    it claims a task. Reading by it follows the run past
    ``content.persist_task``, which moves the task to ``awaiting_approval``
    with three graph nodes still to run — the window in which the
    ``in_progress`` lookup above finds nothing and the probe used to fall back
    to the flat age rule (7 of 36 runs cancelled mid-finalize, 2026-09-06 →
    10-06). ``None`` when no row carries the id (older task, missed stamp, or
    the column not migrated yet) — the caller falls back to the in_progress
    holder. Same return shape as :func:`_read_inprogress_progress`.
    """
    if not flow_run_id:
        return None
    try:
        row = await pool.fetchrow(
            """
            SELECT task_id,
                   EXTRACT(EPOCH FROM (now() - last_progress_at)) / 60.0 AS minutes
            FROM pipeline_tasks
            WHERE content_flow_run_id = $1
            ORDER BY last_progress_at DESC NULLS LAST
            LIMIT 1
            """,
            flow_run_id,
        )
    except Exception as exc:  # noqa: BLE001
        # silent-ok: falls back to the in_progress lookup (and before the
        # migration lands, the column does not exist yet).
        logger.debug("[PREFECT_STUCK_FLOW] run-progress read failed: %s", exc)
        return None
    if row is None:
        return None
    minutes = row["minutes"]
    return {
        "task_id": str(row["task_id"]),
        "minutes": float(minutes) if minutes is not None else None,
    }


def _worker_container_started_at(container: str) -> datetime | None:
    """``docker inspect`` the worker container's StartedAt, or ``None``.

    ``None`` means "unknown" and disables the orphan rule for this cycle — the
    probe never crashes a run on an unreadable clock.
    """
    import subprocess

    try:
        result = subprocess.run(
            ["docker", "inspect", "--format", "{{.State.StartedAt}}", container],
            capture_output=True, text=True, timeout=DOCKER_INSPECT_TIMEOUT_SECONDS,
        )
    except (subprocess.TimeoutExpired, OSError, ValueError) as exc:
        logger.warning(
            "[PREFECT_STUCK_FLOW] could not read %s start time (%s) — "
            "orphan reaping disabled this cycle", container, exc,
        )
        return None
    if result.returncode != 0:
        logger.warning(
            "[PREFECT_STUCK_FLOW] docker inspect %s exit %s: %s — "
            "orphan reaping disabled this cycle",
            container, result.returncode, (result.stderr or "").strip()[:200],
        )
        return None
    return _parse_iso(result.stdout.strip())


def _is_orphaned_by_worker_restart(
    run: dict[str, Any], worker_started_at: datetime | None,
) -> bool:
    """True when this run's infrastructure was killed by a worker restart.

    The run started before the container that hosts its subprocess did, so the
    subprocess cannot exist. Unknown container start time, an unparseable run
    start, or a state that never had infrastructure all answer False.
    """
    if worker_started_at is None:
        return False
    if ((run.get("state") or {}).get("type") or "") not in ORPHANABLE_STATE_TYPES:
        return False
    started = _parse_iso(run.get("start_time"))
    if started is None:
        return False
    return started < worker_started_at


def _running_is_stuck(
    *,
    age_minutes: int,
    flat_threshold_minutes: int,
    stall_minutes: int,
    holder: dict[str, Any] | None,
    running_run_count: int,
    exact_holder: bool = False,
) -> bool:
    """Decide whether a RUNNING flow run is stuck.

    Progress-aware when a heartbeat is available AND the topology is
    unambiguous (exactly one RUNNING run, so the single in_progress holder maps
    to it): stuck iff the holder has made no node progress for
    ``stall_minutes``. Otherwise — no holder, a NULL heartbeat (pre-migration /
    write never landed), or >1 RUNNING run (can't map a holder to a specific
    run) — fall back to the legacy flat duration threshold on the run's RUNNING
    age, preserving pre-heartbeat behaviour.

    ``exact_holder`` means ``holder`` was read by this run's own id
    (:func:`_read_run_progress`), so it maps to the run whatever the run count.

    Without it the holder is only *presumed* to be this run's. A run that has
    just started has claimed nothing, and the ``in_progress`` row the caller
    finds is then a dead run's leftover, waiting out the stale sweep. So a
    borrowed stall counts for no longer than the run has existed. Taking it at
    face value killed 36 runs, 2026-06-24 → 12-23, for a stall longer than
    their own age (30 of them right after another run had been flagged).
    """
    holder_minutes = holder.get("minutes") if holder else None
    # Progress-aware when a heartbeat exists AND it unambiguously belongs to
    # this run: read by the run's own id, or the single in_progress holder
    # with exactly one RUNNING run.
    if holder_minutes is not None and exact_holder:
        return holder_minutes >= stall_minutes
    if holder_minutes is not None and running_run_count == 1:
        return min(holder_minutes, age_minutes) >= stall_minutes
    return age_minutes >= flat_threshold_minutes


# ---------------------------------------------------------------------------
# Audit log helper (best-effort; never raises)
# ---------------------------------------------------------------------------


async def _emit_audit_event(
    pool, event_type: str, detail: str, *, payload: dict[str, Any] | None = None,
) -> None:
    """Write a row to ``audit_log`` for the daily roll-up consumers.

    Best-effort — if the table doesn't exist (fresh DB during setup)
    or the insert fails, we log and move on; the brain cycle is
    cheaper without DB exceptions bubbling up here.
    """
    import json
    try:
        await pool.execute(
            """
            INSERT INTO audit_log (event_type, source, details, severity)
            VALUES ($1, 'brain.prefect_stuck_flow_probe', $2::jsonb, 'warning')
            """,
            event_type,
            json.dumps({"detail": detail, **(payload or {})}),
        )
    except Exception as exc:
        # WARNING, not debug: the docstring above justifies CATCHING (keep the
        # brain cycle cheap) but does not make the event visible elsewhere.
        # This probe writes no alert_events row and makes more audit calls
        # than notify calls, so its audit-only events reach the operator ONLY
        # through this row — and debug is not shipped to Loki.
        logger.warning(
            "[PREFECT_STUCK_FLOW] audit_log insert skipped (%s)", exc,
        )


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------


async def run_prefect_stuck_flow_probe(
    pool,
    *,
    notify_fn=None,
    http_client_factory=None,
    worker_started_at_fn=None,
) -> dict[str, Any]:
    """Single execution of the stuck-flow probe. Returns a structured summary.

    Args:
        pool: asyncpg pool for app_settings + audit_log.
        notify_fn: operator notifier callable (defaults to
            :func:`brain.operator_notifier.notify_operator`). Tests inject
            a spy here.
        worker_started_at_fn: ``container -> datetime | None`` used by the
            orphan rule (defaults to :func:`_worker_container_started_at`, a
            ``docker inspect``). Unit tests inject a stub so they never read
            the host's docker.
        http_client_factory: zero-arg callable returning an
            ``httpx.AsyncClient`` context manager — tests inject a mock.
    """
    notify_fn = notify_fn or notify_operator

    enabled_raw = (await _read_setting(pool, ENABLED_SETTING_KEY, ENABLED_DEFAULT)).strip().lower()
    if enabled_raw in ("false", "0", "no", "off"):
        return {
            "ok": True,
            "status": "disabled",
            "detail": f"Probe disabled via app_settings.{ENABLED_SETTING_KEY}",
        }

    if httpx is None:  # pragma: no cover — only when dep is uninstalled
        return {
            "ok": False,
            "status": "no_httpx",
            "detail": "httpx not installed in brain image",
        }

    base_url = (
        await _read_setting(pool, BASE_URL_SETTING_KEY, BASE_URL_DEFAULT)
    ).strip() or BASE_URL_DEFAULT
    base_url = localize_url(base_url).rstrip("/")

    flow_names_raw = (
        await _read_setting(pool, FLOW_NAMES_SETTING_KEY, FLOW_NAMES_DEFAULT)
    ).strip()
    flow_names = [n.strip() for n in flow_names_raw.split(",") if n.strip()]
    if not flow_names:
        flow_names = [FLOW_NAMES_DEFAULT]

    running_threshold_min = await _read_int(
        pool, THRESHOLD_MINUTES_SETTING_KEY, THRESHOLD_MINUTES_DEFAULT,
    )
    pending_threshold_min = await _read_int(
        pool, PENDING_THRESHOLD_MINUTES_SETTING_KEY, PENDING_THRESHOLD_MINUTES_DEFAULT,
    )
    cancelling_threshold_min = await _read_int(
        pool, CANCELLING_THRESHOLD_MINUTES_SETTING_KEY, CANCELLING_THRESHOLD_MINUTES_DEFAULT,
    )
    thresholds_by_state = {
        "RUNNING": running_threshold_min,
        "PENDING": pending_threshold_min,
        "CANCELLING": cancelling_threshold_min,
    }
    auto_crash = await _read_bool(pool, AUTO_CRASH_SETTING_KEY, True)
    orphan_reap = await _read_bool(pool, ORPHAN_REAP_SETTING_KEY, ORPHAN_REAP_DEFAULT)
    worker_container = (
        await _read_setting(pool, WORKER_CONTAINER_SETTING_KEY, WORKER_CONTAINER_DEFAULT)
    ).strip() or WORKER_CONTAINER_DEFAULT
    # One docker call per cycle, not per run.
    started_at_fn = worker_started_at_fn or _worker_container_started_at
    worker_started_at = (
        await asyncio.to_thread(started_at_fn, worker_container)
        if orphan_reap else None
    )
    queue_depth_threshold = await _read_int(
        pool, QUEUE_DEPTH_THRESHOLD_SETTING_KEY, QUEUE_DEPTH_THRESHOLD_DEFAULT,
    )
    queue_overdue_min_minutes = await _read_int(
        pool, QUEUE_OVERDUE_MIN_MINUTES_SETTING_KEY, QUEUE_OVERDUE_MIN_MINUTES_DEFAULT,
    )
    queue_reap_minutes = await _read_int(
        pool, QUEUE_REAP_MINUTES_SETTING_KEY, QUEUE_REAP_MINUTES_DEFAULT,
    )
    progress_stall_minutes = await _read_int(
        pool, PROGRESS_STALL_MINUTES_SETTING_KEY, PROGRESS_STALL_MINUTES_DEFAULT,
    )
    # Single read of the in_progress slot-holder's heartbeat age. With the
    # content deployment at concurrency=1 there is at most one such row, so
    # this answers "is the slot-holder progressing?" for both the RUNNING
    # stuck decision and the queue-backlog gate below.
    holder = await _read_inprogress_progress(pool)

    timeout = httpx.Timeout(HTTP_READ_TIMEOUT_S, connect=HTTP_CONNECT_TIMEOUT_S)
    headers = {
        "Accept": "application/json",
        "User-Agent": "Poindexter-PrefectStuckFlow/1.0",
    }
    if http_client_factory is None:
        client_cm = httpx.AsyncClient(timeout=timeout, headers=headers)
    else:
        client_cm = http_client_factory()

    started = time.time()
    stuck_runs: list[dict[str, Any]] = []
    crashed_runs: list[dict[str, Any]] = []
    crash_failed: list[dict[str, Any]] = []
    cancelled_runs: list[dict[str, Any]] = []
    cancel_failed: list[dict[str, Any]] = []
    cancel_requested_runs: list[dict[str, Any]] = []
    cancel_request_failed: list[dict[str, Any]] = []
    reaped_runs: list[dict[str, Any]] = []
    reap_failed: list[dict[str, Any]] = []
    seen = 0
    overdue_scheduled_count = 0
    queue_backlog_detected = False

    try:
        async with client_cm as client:
            watched = await _fetch_flow_runs_in_states(
                client, base_url, flow_names, WATCHED_STATE_TYPES,
            )
            seen = len(watched)

            running_run_count = sum(
                1 for r in watched
                if ((r.get("state") or {}).get("type")) == "RUNNING"
            )
            # Each RUNNING run's OWN heartbeat, read by the id the content
            # flow stamped on the task it claimed. Follows the run past
            # content.persist_task, where the in_progress lookup goes blind.
            run_holders: dict[str, dict[str, Any]] = {}
            for r in watched:
                if ((r.get("state") or {}).get("type")) == "RUNNING":
                    rid = str(r.get("id") or "")
                    exact = await _read_run_progress(pool, rid)
                    if exact is not None:
                        run_holders[rid] = exact
            # The queue-backlog gate below asks whether the slot-holder is
            # progressing; with one RUNNING run its own heartbeat answers that.
            if running_run_count == 1 and len(run_holders) == 1:
                holder = next(iter(run_holders.values()))

            for run in watched:
                run_id = str(run.get("id") or "")
                if not run_id:
                    continue
                name = run.get("name") or "(unnamed)"
                state_type = (run.get("state") or {}).get("type") or "UNKNOWN"
                threshold_for_state = thresholds_by_state.get(state_type)
                if threshold_for_state is None:
                    # Prefect returned a state we didn't ask for — skip
                    # rather than apply a default that could surprise the
                    # operator.
                    continue
                age = _run_age_minutes(run)
                if age is None:
                    continue
                # Proof beats patience: a run that started before the worker
                # container did lost its subprocess to that restart, so the
                # time-based thresholds have nothing left to wait for.
                orphaned = _is_orphaned_by_worker_restart(run, worker_started_at)
                if orphaned:
                    logger.warning(
                        "[PREFECT_STUCK_FLOW] %s (%s) started %s, before %s restarted at %s — "
                        "its subprocess is gone; reaping now instead of waiting out the "
                        "%dm %s threshold",
                        name, run_id[:12], run.get("start_time"), worker_container,
                        worker_started_at.isoformat() if worker_started_at else "?",
                        threshold_for_state, state_type,
                    )
                elif state_type == "RUNNING":
                    if not _running_is_stuck(
                        age_minutes=age,
                        flat_threshold_minutes=threshold_for_state,
                        stall_minutes=progress_stall_minutes,
                        holder=run_holders.get(run_id, holder),
                        running_run_count=running_run_count,
                        exact_holder=run_id in run_holders,
                    ):
                        continue
                else:  # PENDING / CANCELLING — no progress signal; flat time-in-state rule.
                    if age < threshold_for_state:
                        continue

                # Was this RUNNING run flagged via the progress-stall rule
                # (heartbeat present, single holder) rather than the flat
                # age-in-state rule? Mirrors the exact condition
                # _running_is_stuck uses to pick its branch, so it's true iff
                # that branch — and not the flat-age one — is what matched.
                run_holder = run_holders.get(run_id, holder)
                stall_rule_triggered = (
                    state_type == "RUNNING"
                    and run_holder is not None
                    and run_holder.get("minutes") is not None
                    and (run_id in run_holders or running_run_count == 1)
                )

                # Surface the stall reason so the page isn't confusing for a
                # run under the flat age threshold. Re-check ``holder is not
                # None`` at each use site (mypy can't narrow through the
                # stored ``stall_rule_triggered`` bool) even though it's
                # already implied by the flag being true.
                progress_note = ""
                if stall_rule_triggered and run_holder is not None:
                    progress_note = (
                        f" No graph-node progress for {run_holder['minutes']:.0f}m "
                        f"(stall threshold {progress_stall_minutes}m)."
                    )

                # PENDING zombies (nothing ever forked) get force-CRASHED.
                # RUNNING zombies get a cooperative CANCELLING request first —
                # the owning worker kills its own subprocess, avoiding the
                # split-brain zombie a direct force-CRASH would create (see
                # _request_flow_run_cancellation). A run already wedged in
                # CANCELLING (worker dead, cancel can't complete) gets
                # force-CANCELLED — finishing the already-requested cancel,
                # which likewise frees the concurrency slot. The manual-unstick
                # hint in the page mirrors whichever the probe would apply.
                if orphaned:
                    # No process to cooperate with — the cancel handshake has
                    # no one on the other end.
                    remediation_type, remediation_name = "CRASHED", "Crashed"
                elif state_type == "CANCELLING":
                    remediation_type, remediation_name = "CANCELLED", "Cancelled"
                elif state_type == "RUNNING":
                    remediation_type, remediation_name = "CANCELLING", "Cancelling"
                else:  # PENDING
                    remediation_type, remediation_name = "CRASHED", "Crashed"

                # Detail string used in both notify_operator + audit_log.
                orphan_note = (
                    f" Its infrastructure is GONE: the run started "
                    f"{run.get('start_time')}, before {worker_container} restarted at "
                    f"{worker_started_at.isoformat() if worker_started_at else '?'}, so the "
                    f"subprocess was killed by that restart and the run can never finish."
                ) if orphaned else ""
                detail = (
                    f"Prefect flow run '{name}' (id {run_id[:12]}…) has "
                    f"been in state={state_type} for {age} minutes — threshold "
                    f"is {threshold_for_state}.{progress_note}{orphan_note} While it holds the "
                    f"deployment's slot, subsequent scheduled runs queue up and "
                    f"the content pipeline stays idle. Manual unstick: "
                    f"curl -X POST {base_url}/flow_runs/{run_id}/set_state "
                    f"-H 'Content-Type: application/json' "
                    f'-d \'{{"state":{{"type":"{remediation_type}","name":"{remediation_name}"}},"force":true}}\''
                )
                stuck_runs.append({
                    "id": run_id,
                    "name": name,
                    "state": state_type,
                    "age_minutes": age,
                    "start_time": run.get("start_time"),
                })

                await _emit_audit_event(
                    pool,
                    "probe.prefect_stuck_flow_detected",
                    detail,
                    payload={
                        "run_id": run_id, "name": name, "state": state_type,
                        "age_minutes": age, "threshold_minutes": threshold_for_state,
                    },
                )

                # The title must reflect whichever metric actually triggered
                # the alert. Prefect can reset the RUNNING state timestamp on
                # an internal retry/resume, dropping ``age`` back to ~0 even
                # while the stall-rule metric (holder['minutes']) is well
                # past its threshold — a title showing "(0m)" then reads as
                # nothing's wrong. See the 2026-07-12 agile-nyala page
                # (age=0, holder['minutes']=21, stall threshold 20).
                if stall_rule_triggered and run_holder is not None:
                    title = (
                        f"Prefect flow stalled (no progress): {name} "
                        f"({run_holder['minutes']:.0f}m)"
                    )
                else:
                    title = f"Prefect flow stuck in {state_type}: {name} ({age}m)"

                notify_fn(
                    title=title,
                    detail=detail,
                    source="brain.prefect_stuck_flow_probe",
                    severity="warning",
                    # Stable per-run key — the title embeds a duration, so
                    # without this every 5-min re-detection of the SAME
                    # stuck run looks novel to the page-cooldown gate.
                    dedup_key=f"prefect_stuck_flow:{run_id}",
                )

                if auto_crash and orphaned:
                    crashed = await _force_flow_run_state(
                        client, base_url, run_id,
                        target_type="CRASHED", target_name="Crashed",
                        message=(
                            f"Auto-crashed by brain.prefect_stuck_flow_probe — "
                            f"infrastructure orphaned: the run started "
                            f"{run.get('start_time')}, before {worker_container} restarted "
                            f"at {worker_started_at.isoformat() if worker_started_at else '?'}. "
                            f"Its subprocess died with that container; the run held the "
                            f"concurrency slot for {age} minutes."
                        ),
                    )
                    if crashed:
                        crashed_runs.append({
                            "id": run_id, "name": name,
                            "state": state_type, "age_minutes": age,
                        })
                        await _emit_audit_event(
                            pool,
                            "probe.prefect_stuck_flow_orphan_reaped",
                            f"Auto-crashed {name} ({run_id[:12]}…) orphaned by a "
                            f"{worker_container} restart after {age}m in {state_type}",
                            payload={
                                "run_id": run_id, "name": name, "state": state_type,
                                "age_minutes": age, "worker_container": worker_container,
                                "reason": "infrastructure_orphaned",
                            },
                        )
                    else:
                        crash_failed.append({
                            "id": run_id, "name": name,
                            "state": state_type, "age_minutes": age,
                        })
                elif auto_crash and state_type == "CANCELLING":
                    # Force-CANCELLED — complete the hung cancel so the slot frees.
                    cancelled = await _force_flow_run_state(
                        client, base_url, run_id,
                        target_type="CANCELLED", target_name="Cancelled",
                        message=(
                            f"Auto-cancelled by brain.prefect_stuck_flow_probe — "
                            f"flow run hung in CANCELLING for {age} minutes "
                            f"(worker/process dead, cancel could not complete), "
                            f"holding the content-pool concurrency slot."
                        ),
                    )
                    if cancelled:
                        cancelled_runs.append({
                            "id": run_id, "name": name,
                            "state": state_type, "age_minutes": age,
                        })
                        await _emit_audit_event(
                            pool,
                            "probe.prefect_stuck_flow_auto_cancelled",
                            f"Auto-cancelled {name} ({run_id[:12]}…) stuck in CANCELLING after {age}m",
                            payload={
                                "run_id": run_id, "name": name,
                                "state": state_type, "age_minutes": age,
                            },
                        )
                    else:
                        cancel_failed.append({
                            "id": run_id, "name": name,
                            "state": state_type, "age_minutes": age,
                        })
                elif auto_crash and state_type == "RUNNING":
                    # Cooperative cancel — see _request_flow_run_cancellation.
                    # A live worker completes RUNNING→CANCELLING→CANCELLED
                    # within seconds; a dead one leaves the run in CANCELLING,
                    # where the branch above force-completes it next cycle.
                    cancel_requested = await _request_flow_run_cancellation(
                        client, base_url, run_id, age,
                    )
                    if cancel_requested:
                        cancel_requested_runs.append({
                            "id": run_id, "name": name,
                            "state": state_type, "age_minutes": age,
                        })
                        await _emit_audit_event(
                            pool,
                            "probe.prefect_stuck_flow_cancel_requested",
                            f"Requested cancellation of {name} ({run_id[:12]}…) "
                            f"stuck in {state_type} after {age}m",
                            payload={
                                "run_id": run_id, "name": name,
                                "state": state_type, "age_minutes": age,
                            },
                        )
                    else:
                        cancel_request_failed.append({
                            "id": run_id, "name": name,
                            "state": state_type, "age_minutes": age,
                        })
                elif auto_crash:  # PENDING — no subprocess exists to cancel.
                    crashed = await _crash_flow_run(
                        client, base_url, run_id, age, state_type,
                    )
                    if crashed:
                        crashed_runs.append({
                            "id": run_id, "name": name,
                            "state": state_type, "age_minutes": age,
                        })
                        await _emit_audit_event(
                            pool,
                            "probe.prefect_stuck_flow_auto_crashed",
                            f"Auto-crashed {name} ({run_id[:12]}…) in {state_type} after {age}m",
                            payload={
                                "run_id": run_id, "name": name,
                                "state": state_type, "age_minutes": age,
                            },
                        )
                    else:
                        crash_failed.append({
                            "id": run_id, "name": name,
                            "state": state_type, "age_minutes": age,
                        })

            # --- Queue-backlog detection (#526) -------------------------
            # Independent of the stuck-run loop above: a separate query
            # for SCHEDULED runs that have piled up behind the held slot.
            # Wrapped defensively so a queue-check failure never aborts
            # the stuck-run detection that already ran.
            try:
                scheduled = await _fetch_scheduled_runs(
                    client, base_url, flow_names,
                )
                oldest_overdue_minutes = 0
                reap_candidates: list[tuple[dict[str, Any], int]] = []
                for srun in scheduled:
                    overdue = _scheduled_overdue_minutes(srun)
                    if overdue is None:
                        continue
                    if overdue >= queue_overdue_min_minutes:
                        overdue_scheduled_count += 1
                        oldest_overdue_minutes = max(oldest_overdue_minutes, overdue)
                    if overdue >= queue_reap_minutes:
                        reap_candidates.append((srun, overdue))

                holder_minutes = holder.get("minutes") if holder else None
                holder_progressing = (
                    holder_minutes is not None
                    and holder_minutes < progress_stall_minutes
                )
                if (
                    overdue_scheduled_count > queue_depth_threshold
                    and holder_progressing
                ):
                    logger.info(
                        "[PREFECT_STUCK_FLOW] queue backlog of %d overdue "
                        "suppressed — slot-holder progressing (%.1fm since last "
                        "node < %dm stall)",
                        overdue_scheduled_count, holder_minutes,
                        progress_stall_minutes,
                    )
                if (
                    overdue_scheduled_count > queue_depth_threshold
                    and not holder_progressing
                ):
                    queue_backlog_detected = True
                    backlog_detail = (
                        f"Prefect queue backlog: {overdue_scheduled_count} "
                        f"SCHEDULED {', '.join(flow_names)} run(s) are overdue "
                        f"(scheduled start in the past, oldest by "
                        f"{oldest_overdue_minutes}m) — threshold is "
                        f"{queue_depth_threshold}. The deployment runs "
                        f"concurrency=1, so this strongly indicates the single "
                        f"slot is held by a stuck/PENDING run and scheduled "
                        f"dispatches are starving. Check the stuck-flow page (if "
                        f"any) above, or inspect "
                        f"{base_url}/flow_runs/filter for the held run."
                    )
                    await _emit_audit_event(
                        pool,
                        "probe.prefect_queue_backlog_detected",
                        backlog_detail,
                        payload={
                            "overdue_count": overdue_scheduled_count,
                            "threshold": queue_depth_threshold,
                            "flow_names": flow_names,
                        },
                    )
                    notify_fn(
                        title=(
                            f"Prefect queue backlog: {overdue_scheduled_count} "
                            f"overdue scheduled run(s)"
                        ),
                        detail=backlog_detail,
                        source="brain.prefect_stuck_flow_probe",
                        severity="warning",
                        # One key for the backlog CONDITION (count varies
                        # cycle to cycle) — this was the single loudest
                        # pager in the 2026-07-01 audit (254 fires/week).
                        dedup_key="prefect_queue_backlog",
                    )

                # --- Stale-SCHEDULED reaping (2026-07-14) ---------------
                # Independent of whether we paged above: any run overdue
                # past queue_reap_minutes is stale debt no healthy recovery
                # would still be waiting on (see QUEUE_REAP_MINUTES_SETTING_KEY's
                # docstring). Reaping keeps overdue_scheduled_count an
                # accurate reflection of CURRENT backlog instead of an
                # ever-growing tally of every incident since the last manual
                # cleanup. Cleanup, not an incident — one summary audit row,
                # no page.
                if auto_crash and reap_candidates:
                    reaped_ids: list[str] = []
                    for srun, overdue in reap_candidates:
                        run_id = str(srun.get("id") or "")
                        if not run_id:
                            continue
                        name = srun.get("name") or "(unnamed)"
                        reaped = await _force_flow_run_state(
                            client, base_url, run_id,
                            target_type="CANCELLED", target_name="Cancelled",
                            message=(
                                f"Auto-reaped by brain.prefect_stuck_flow_probe — "
                                f"SCHEDULED run overdue {overdue} minutes "
                                f"(reap threshold {queue_reap_minutes}m). Stale "
                                f"scheduling debt, not real waiting work — a "
                                f"fresh tick already covers the same "
                                f"pipeline_tasks check."
                            ),
                        )
                        entry = {"id": run_id, "name": name, "overdue_minutes": overdue}
                        if reaped:
                            reaped_runs.append(entry)
                            reaped_ids.append(run_id[:12])
                        else:
                            reap_failed.append(entry)
                    if reaped_runs or reap_failed:
                        await _emit_audit_event(
                            pool,
                            "probe.prefect_stuck_flow_scheduled_reaped",
                            f"Reaped {len(reaped_runs)} stale SCHEDULED run(s) "
                            f"overdue >= {queue_reap_minutes}m "
                            f"({len(reap_failed)} failed)",
                            payload={
                                "reaped_count": len(reaped_runs),
                                "failed_count": len(reap_failed),
                                "reap_threshold_minutes": queue_reap_minutes,
                                "run_ids": reaped_ids[:20],
                            },
                        )
            except Exception as exc:  # noqa: BLE001 — never abort the cycle
                logger.warning(
                    "[PREFECT_STUCK_FLOW] queue-backlog check failed "
                    "(stuck-run detection unaffected): %s", exc,
                )
    except Exception as exc:
        detail = f"{type(exc).__name__}: {exc}"
        # ConnectError / ConnectTimeout = Prefect server is unreachable.
        # Page immediately — this is the "dispatch plane is down" signal.
        # Other errors (parse failures, unexpected API changes) are log-only
        # to avoid noisy paging on transient problems.
        if httpx is not None and isinstance(
            exc, (httpx.ConnectError, httpx.ConnectTimeout)
        ):
            notify_fn(
                title="Prefect dispatch plane unreachable",
                detail=(
                    f"Brain cannot connect to the Prefect API ({base_url}): "
                    f"{detail}. Content dispatch is halted until the server "
                    f"recovers. Check: docker ps | grep prefect; "
                    f"docker logs poindexter-prefect-server --tail 50"
                ),
                source="brain.prefect_stuck_flow_probe",
                severity="critical",
            )
            await _emit_audit_event(
                pool,
                "probe.prefect_dispatch_plane_unreachable",
                f"Prefect API unreachable at {base_url}: {detail}",
                payload={"base_url": base_url, "error": detail},
            )
        logger.warning(
            "[PREFECT_STUCK_FLOW] cycle raised: %s — returning unknown", exc,
        )
        return {
            "ok": False,
            "status": "error",
            "detail": detail,
            "elapsed_ms": int((time.time() - started) * 1000),
        }

    elapsed_ms = int((time.time() - started) * 1000)
    summary = {
        "ok": True,
        "status": "ran",
        "detail": (
            f"Scanned {seen} watched flow(s); "
            f"{len(stuck_runs)} stuck "
            f"(RUNNING>={running_threshold_min}m, PENDING>={pending_threshold_min}m, "
            f"CANCELLING>={cancelling_threshold_min}m); "
            f"{len(crashed_runs)} auto-crashed; "
            f"{len(crash_failed)} crash failed; "
            f"{len(cancelled_runs)} auto-cancelled; "
            f"{len(cancel_failed)} cancel failed; "
            f"{len(cancel_requested_runs)} cancel requested; "
            f"{len(cancel_request_failed)} cancel request failed; "
            f"{overdue_scheduled_count} overdue scheduled "
            f"(min_overdue={queue_overdue_min_minutes}m, "
            f"depth_threshold={queue_depth_threshold}, "
            f"backlog={queue_backlog_detected}); "
            f"{len(reaped_runs)} scheduled reaped "
            f"(reap_threshold={queue_reap_minutes}m); "
            f"{len(reap_failed)} reap failed"
        ),
        "running_seen": seen,
        "stuck_count": len(stuck_runs),
        "auto_crashed_count": len(crashed_runs),
        "crash_failed_count": len(crash_failed),
        "auto_cancelled_count": len(cancelled_runs),
        "cancel_failed_count": len(cancel_failed),
        "cancel_requested_count": len(cancel_requested_runs),
        "cancel_request_failed_count": len(cancel_request_failed),
        "stuck_runs": stuck_runs,
        "overdue_scheduled_count": overdue_scheduled_count,
        "queue_overdue_min_minutes": queue_overdue_min_minutes,
        "queue_depth_threshold": queue_depth_threshold,
        "queue_backlog_detected": queue_backlog_detected,
        "queue_reap_minutes": queue_reap_minutes,
        "reaped_count": len(reaped_runs),
        "reap_failed_count": len(reap_failed),
        "reaped_runs": reaped_runs,
        "elapsed_ms": elapsed_ms,
    }
    logger.info("[PREFECT_STUCK_FLOW] %s in %dms", summary["detail"], elapsed_ms)
    return summary


# ---------------------------------------------------------------------------
# Probe Protocol adapter — for the registry-driven path.
# ---------------------------------------------------------------------------


class PrefectStuckFlowProbe:
    """Probe-Protocol-compatible wrapper around
    :func:`run_prefect_stuck_flow_probe`."""

    name: str = "prefect_stuck_flow"
    description: str = (
        "Detects Prefect content_generation flow runs that are genuinely stuck. "
        "A RUNNING run is stuck when its in_progress task has made no graph-node "
        "progress (pipeline_tasks.last_progress_at) for "
        "app_settings.prefect_stuck_flow_progress_stall_minutes (default 20m); "
        "with no heartbeat it falls back to a flat "
        "prefect_stuck_flow_threshold_minutes age (default 30m). PENDING runs are "
        "stuck beyond prefect_stuck_flow_pending_threshold_minutes (default 5m). "
        "CANCELLING runs (worker died mid-cancel, hung holding the slot) are stuck "
        "beyond prefect_stuck_flow_cancelling_threshold_minutes (default 10m). "
        "Pages on every stuck run and auto-remediates by default "
        "(prefect_stuck_flow_auto_crash, default true): RUNNING zombies get a "
        "cooperative CANCELLING request (the owning worker kills its own "
        "subprocess, avoiding a split-brain zombie), PENDING zombies (nothing "
        "ever forked) are force-CRASHED directly, CANCELLING zombies are "
        "force-CANCELLED — all three eventually free the concurrency slot so "
        "subsequent dispatches resume without operator intervention. Also pages "
        "a DISTINCT signal when overdue SCHEDULED runs "
        "pile up beyond prefect_stuck_flow_queue_depth_threshold (default 3) AND "
        "the slot-holder is not progressing — the queue-backlog symptom of a "
        "genuinely held slot. Every cycle it also force-cancels (no page — "
        "cleanup, not an incident) SCHEDULED runs overdue past "
        "prefect_stuck_flow_queue_reap_minutes (default 60m), so a resolved "
        "incident doesn't leave permanent debt that inflates "
        "overdue_scheduled_count long after the slot is free again."
    )
    interval_seconds: int = PROBE_INTERVAL_SECONDS

    async def check(self, pool, config):  # type: ignore[override]
        del config  # settings come from pool/app_settings, not the probe registry config
        from poindexter.brain.probe_interface import ProbeResult

        summary = await run_prefect_stuck_flow_probe(pool)
        return ProbeResult(
            ok=bool(summary.get("ok", False)),
            detail=summary.get("detail", ""),
            metrics={
                k: summary[k]
                for k in (
                    "running_seen",
                    "stuck_count",
                    "auto_crashed_count",
                    "crash_failed_count",
                    "auto_cancelled_count",
                    "cancel_failed_count",
                    "overdue_scheduled_count",
                    "queue_depth_threshold",
                    "queue_backlog_detected",
                    "reaped_count",
                    "reap_failed_count",
                    "elapsed_ms",
                    "status",
                )
                if k in summary
            },
            severity=(
                "warning"
                if summary.get("stuck_count", 0) > 0
                or summary.get("queue_backlog_detected", False)
                else "info"
            ),
        )
