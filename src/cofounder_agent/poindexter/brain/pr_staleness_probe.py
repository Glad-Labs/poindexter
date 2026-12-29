"""PR staleness probe — surface 24h+ green-CI PRs to Discord ops.

Closes the operator-forgot-the-PR failure mode: agents ship a PR and
the operator (Matt) forgets to merge it for 12+ hours. Today's wakeup
showed multiple PRs in that exact state. The Discord ops channel is
where Matt actually looks at his code-review backlog, so this probe
nudges him there once per PR per dedup window.

Lifecycle per cycle (mirrors brain/glitchtip_triage_probe.py):

1. Read every tunable from ``app_settings`` (DB-configurable, no
   redeploy needed). Master switch is ``pr_staleness_probe_enabled``.
2. Internal cadence gate: only do the actual GitHub round-trip when
   the last "real pass" was at least
   ``pr_staleness_poll_interval_minutes`` ago. Default 60 min — the
   issue's "fires once an hour" clause.
3. ``GET /repos/{repo}/pulls?state=open&per_page=50`` with the
   ``gh_token`` Bearer (or unauth, which fails loud for private repos).
4. For each open PR:
   * Compute age = now - created_at in hours. Skip if age <
     ``pr_staleness_min_hours`` (default 24).
   * Fetch ``GET /repos/{repo}/actions/runs?head_sha={sha}`` to confirm
     CI is all-green: the latest run of every workflow completed as
     success, skipped or neutral, and at least one succeeded. (Actions,
     not check-runs: a fine-grained token has no Checks permission.)
   * If CI green AND age >= threshold AND not deduped (per-PR
     fingerprint inside the dedup window) → collect.
5. If any collected → write ONE coalesced ``alert_events`` row at
   severity=warning so the dispatcher routes Discord-only per
   feedback_telegram_vs_discord. Cap rendered PR list at
   ``pr_staleness_max_prs_per_alert`` so the message body fits in
   one Discord card.
6. Each surfaced PR gets a fingerprint row inserted into
   ``alert_dedup_state`` (per-PR) so we don't re-page on the next
   cycle until its quiet period has elapsed. The first is
   ``pr_staleness_dedup_hours``; each further reminder about the same PR
   waits ``pr_staleness_dedup_backoff_factor`` times longer, up to
   ``pr_staleness_dedup_max_hours``. Until 2026-10-14 every reminder came
   12 h after the last, so a PR held open on purpose (the Prefect bump,
   stack#3908, waits on a live smoke) paged twice a day for three weeks
   (glad-labs-stack#4265).

Design parity with the rest of the brain:

- DB-configurable through ``app_settings`` — every tunable is a row.
- Standalone module: only stdlib + asyncpg + httpx (already a brain
  dep). No SiteConfig import.
- Mirrors brain/glitchtip_triage_probe.py + brain/backup_watcher.py
  lifecycle: a ``run_pr_staleness_probe`` entry point with injectable
  ``now_fn`` / ``http_client_factory`` / ``notify_fn`` seams for
  unit tests; module-level dedup state with a ``_reset_state()``
  test hook.
- Fails LOUD per feedback_no_silent_defaults: GitHub API errors emit
  a ``probe.pr_staleness_failed`` audit row at severity=warning and
  return ``ok=False`` so the brain cycle's probe-failures count
  reflects reality.
- Pages a broken probe ONCE per failure episode, not once per pass.
  The episode lives in ``brain_knowledge`` so a brain restart does
  not re-page; the operator hears again only when the failure changes,
  when a replaced ``gh_token`` fails too, as a reminder every
  ``pr_staleness_failure_repage_hours``, and once more on recovery.
  See "Failure episodes" below for the incident that earned this; the
  mechanism is shared with the branch-drift canary in
  ``brain/failure_episode.py``.
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

try:  # pragma: no cover — only fails when the dep is uninstalled
    import httpx
except ImportError:  # pragma: no cover
    httpx = None  # type: ignore[assignment]

from poindexter.brain import failure_episode
from poindexter.brain.failure_episode import (
    PAGE_CHANGED,
    PAGE_NEW,
    PAGE_REMINDER,
    PAGE_TOKEN_REPLACED,
    PAGE_UNDELIVERED,
)
from poindexter.brain.github_errors import TOKEN_FIX as _TOKEN_FIX
from poindexter.brain.github_errors import GitHubAPIError
from poindexter.brain.github_errors import github_message as _github_message
from poindexter.brain.operator_notifier import notify_operator
from poindexter.brain.secret_reader import read_app_setting as _shared_read_app_setting

# Re-exported: the page reasons appear in this probe's summaries and tests.
__all__ = [
    "PAGE_CHANGED",
    "PAGE_NEW",
    "PAGE_REMINDER",
    "PAGE_TOKEN_REPLACED",
    "PAGE_UNDELIVERED",
    "GitHubAPIError",
    "PRStalenessProbe",
    "run_pr_staleness_probe",
]

logger = logging.getLogger("brain.pr_staleness_probe")


# ---------------------------------------------------------------------------
# App_settings keys — every tunable lives in the DB so an operator can
# adjust without redeploying the brain. Defaults below match the
# 20260506_*_seed_pr_staleness_probe_app_settings migration.
# ---------------------------------------------------------------------------

ENABLED_KEY = "pr_staleness_probe_enabled"
POLL_INTERVAL_MINUTES_KEY = "pr_staleness_poll_interval_minutes"
MIN_HOURS_KEY = "pr_staleness_min_hours"
DEDUP_HOURS_KEY = "pr_staleness_dedup_hours"
REPO_KEY = "pr_staleness_repo"
MAX_PRS_PER_ALERT_KEY = "pr_staleness_max_prs_per_alert"
FAILURE_REPAGE_HOURS_KEY = "pr_staleness_failure_repage_hours"
DEDUP_BACKOFF_FACTOR_KEY = "pr_staleness_dedup_backoff_factor"
DEDUP_MAX_HOURS_KEY = "pr_staleness_dedup_max_hours"

# Token reuse — same secret the dev_diary topic source already populates.
TOKEN_SETTING_KEY = "gh_token"

DEFAULT_ENABLED = True
DEFAULT_POLL_INTERVAL_MINUTES = 60
DEFAULT_MIN_HOURS = 24
DEFAULT_DEDUP_HOURS = 12
DEFAULT_REPO = "Glad-Labs/poindexter"
DEFAULT_MAX_PRS_PER_ALERT = 5
DEFAULT_FAILURE_REPAGE_HOURS = 24
# 12 h, 24 h, 48 h, 96 h, then weekly while one PR stays stale.
DEFAULT_DEDUP_BACKOFF_FACTOR = 2.0
DEFAULT_DEDUP_MAX_HOURS = 168

# Brain default cycle is ~5 min; the registry-driven probe path runs
# every cycle and the inner cadence gate decides whether to do real work.
PROBE_INTERVAL_SECONDS = 5 * 60

# Per-request HTTP timeouts. Conservative — github.com is on the public
# internet, and we don't want a slow GitHub day to block the brain cycle.
HTTP_CONNECT_TIMEOUT_S = 5.0
HTTP_READ_TIMEOUT_S = 15.0

# Hard cap on PRs scanned per cycle. The ?per_page=50 call covers any
# realistic open-PR backlog; without a cap a misconfigured repo with
# thousands of stale PRs would fan out into thousands of Actions-runs
# requests.
MAX_PRS_PER_CYCLE = 50

# Discord-message body cap. Matt's spec mentions ≤1800 chars to fit in
# one Discord card; we cap rendered entries at MAX_PRS_PER_ALERT then
# truncate the assembled body to this hard ceiling as a last line of
# defense against unusually long PR titles.
MAX_DETAIL_BODY_CHARS = 1800


# ---------------------------------------------------------------------------
# Module-level state — persists for the lifetime of the brain process so
# the cadence gate survives across cycles. Per-PR dedup is persisted to
# alert_dedup_state for restart-safety; this module-level state is only
# the cadence gate, which is fine to reset on restart.
# ---------------------------------------------------------------------------

_state: dict[str, Any] = {
    "last_real_pass_at": None,  # datetime — last "do work" cycle, failed or not
    # Operator-facing text of the last failed pass, None once a pass succeeds.
    # Lets the cycles skipped by the cadence gate keep reporting ok=False
    # while the probe is broken, instead of reading as healthy 11 cycles in 12.
    "failing_detail": None,
}


def _reset_state() -> None:
    """Test hook — clear the cadence-gate memory."""
    _state["last_real_pass_at"] = None
    _state["failing_detail"] = None


# ---------------------------------------------------------------------------
# app_settings reads — direct asyncpg (the brain has no SiteConfig), the same
# shape every sibling brain probe uses.
# ---------------------------------------------------------------------------


async def _read_setting(pool: Any, key: str, default: Any) -> Any:
    """Return ``app_settings[key]`` or the default on missing/error."""
    try:
        val = await pool.fetchval(
            "SELECT value FROM app_settings WHERE key = $1",
            key,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "[PR_STALENESS] Could not read %s from app_settings: %s — using default %r",
            key, exc, default,
        )
        return default
    if val is None:
        return default
    return val


def _coerce_bool(val: Any, default: bool) -> bool:
    """Parse common truthy strings; fall back to default on anything else."""
    if val is None:
        return default
    return str(val).strip().lower() in ("true", "1", "yes", "on")


def _coerce_int(val: Any, default: int) -> int:
    """Parse an int with a safe fallback."""
    if val is None:
        return default
    try:
        return int(str(val).strip())
    except (TypeError, ValueError):
        return default


async def _read_config(pool: Any) -> dict[str, Any]:
    """Pull every probe tunable in one helper."""
    enabled = _coerce_bool(
        await _read_setting(pool, ENABLED_KEY, "true"),
        DEFAULT_ENABLED,
    )
    poll_interval_minutes = _coerce_int(
        await _read_setting(pool, POLL_INTERVAL_MINUTES_KEY, DEFAULT_POLL_INTERVAL_MINUTES),
        DEFAULT_POLL_INTERVAL_MINUTES,
    )
    min_hours = _coerce_int(
        await _read_setting(pool, MIN_HOURS_KEY, DEFAULT_MIN_HOURS),
        DEFAULT_MIN_HOURS,
    )
    dedup_hours = _coerce_int(
        await _read_setting(pool, DEDUP_HOURS_KEY, DEFAULT_DEDUP_HOURS),
        DEFAULT_DEDUP_HOURS,
    )
    repo = str(await _read_setting(pool, REPO_KEY, DEFAULT_REPO)).strip() or DEFAULT_REPO
    max_prs = _coerce_int(
        await _read_setting(pool, MAX_PRS_PER_ALERT_KEY, DEFAULT_MAX_PRS_PER_ALERT),
        DEFAULT_MAX_PRS_PER_ALERT,
    )
    if max_prs <= 0:
        max_prs = DEFAULT_MAX_PRS_PER_ALERT
    # 0 is meaningful here: page once per episode and never remind.
    failure_repage_hours = max(0, _coerce_int(
        await _read_setting(pool, FAILURE_REPAGE_HOURS_KEY, DEFAULT_FAILURE_REPAGE_HOURS),
        DEFAULT_FAILURE_REPAGE_HOURS,
    ))

    try:
        backoff_factor = float(str(await _read_setting(
            pool, DEDUP_BACKOFF_FACTOR_KEY, DEFAULT_DEDUP_BACKOFF_FACTOR,
        )).strip())
    except (TypeError, ValueError):
        backoff_factor = DEFAULT_DEDUP_BACKOFF_FACTOR
    # 0 = no ceiling.
    dedup_max_hours = max(0, _coerce_int(
        await _read_setting(pool, DEDUP_MAX_HOURS_KEY, DEFAULT_DEDUP_MAX_HOURS),
        DEFAULT_DEDUP_MAX_HOURS,
    ))

    return {
        "enabled": enabled,
        "poll_interval_minutes": poll_interval_minutes,
        "min_hours": min_hours,
        "dedup_hours": dedup_hours,
        # Below 1 would shrink the window on each repeat; 1 = fixed window.
        "dedup_backoff_factor": max(1.0, backoff_factor),
        "dedup_max_hours": dedup_max_hours,
        "repo": repo,
        "max_prs": max_prs,
        "failure_repage_hours": failure_repage_hours,
    }


async def _read_token(pool: Any) -> str:
    """Read ``gh_token`` from app_settings, falling back to ``GITHUB_TOKEN`` env."""
    val = await _shared_read_app_setting(pool, TOKEN_SETTING_KEY, default="")
    if val:
        return val
    return os.getenv("GITHUB_TOKEN", "").strip()


# ---------------------------------------------------------------------------
# alert_dedup_state — per-PR fingerprint persistence so a brain restart
# inside the dedup window doesn't re-page.
# ---------------------------------------------------------------------------


def _fingerprint_for(repo: str, pr_number: int) -> str:
    """Stable per-PR dedup key the alert_dedup_state row hangs on."""
    return f"pr_stale_{repo}_{pr_number}"


def quiet_hours(
    dedup_hours: int, repeat_count: int, *, backoff_factor: float = 1.0, max_hours: int = 0,
) -> float:
    """How long after its last page a PR stays quiet, given how often it has paged.

    The first page waits ``dedup_hours``; every repeat multiplies that by
    ``backoff_factor``. ``max_hours`` caps it (0 = no cap) but never below
    ``dedup_hours``.
    """
    repeats = max(1, int(repeat_count or 1)) - 1
    hours = dedup_hours * (max(1.0, backoff_factor) ** min(repeats, 32))
    if max_hours > 0:
        hours = min(hours, max(max_hours, dedup_hours))
    return float(hours)


async def _is_pr_deduped(
    pool: Any,
    *,
    fingerprint: str,
    now_utc: datetime,
    dedup_hours: int,
    backoff_factor: float = 1.0,
    max_hours: int = 0,
) -> bool:
    """Return True iff a dedup row for this fingerprint exists and is fresh.

    "Fresh" is :func:`quiet_hours` of the row's ``repeat_count``: a PR that
    keeps going stale is reminded less and less often.
    """
    if dedup_hours <= 0:
        return False
    try:
        row = await pool.fetchrow(
            "SELECT last_seen_at, repeat_count FROM alert_dedup_state WHERE fingerprint = $1",
            fingerprint,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "[PR_STALENESS] alert_dedup_state lookup failed for %s: %s — treating as not deduped",
            fingerprint, exc,
        )
        return False
    if not row:
        return False
    last_seen = row["last_seen_at"]
    if not isinstance(last_seen, datetime):
        return False
    if last_seen.tzinfo is None:
        last_seen = last_seen.replace(tzinfo=UTC)
    try:
        repeat_count = int(row["repeat_count"] or 1)
    except (KeyError, TypeError, ValueError):
        repeat_count = 1
    window = quiet_hours(
        dedup_hours, repeat_count, backoff_factor=backoff_factor, max_hours=max_hours,
    )
    return (now_utc - last_seen) < timedelta(hours=window)


async def _record_pr_dedup(
    pool: Any,
    *,
    fingerprint: str,
    now_utc: datetime,
    pr_title: str,
) -> None:
    """Upsert the dedup row so future cycles inside the window suppress."""
    try:
        await pool.execute(
            """
            INSERT INTO alert_dedup_state (
                fingerprint, first_seen_at, last_seen_at, repeat_count,
                severity, source, sample_message
            ) VALUES ($1, $2, $2, 1, 'warning', 'brain.pr_staleness_probe', $3)
            ON CONFLICT (fingerprint) DO UPDATE SET
                last_seen_at = EXCLUDED.last_seen_at,
                repeat_count = alert_dedup_state.repeat_count + 1
            """,
            fingerprint, now_utc, pr_title[:300],
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "[PR_STALENESS] alert_dedup_state upsert failed for %s: %s",
            fingerprint, exc,
        )


# ---------------------------------------------------------------------------
# Failure episodes — page a broken probe once, not every pass.
#
# 2026-09-23 23:13 UTC the gh_token was replaced with one that cannot see the
# private repo, and from 23:37 every pass failed with the same 404. The
# failure path neither advanced the hourly cadence gate nor remembered that it
# had paged, so the probe retried every ~5-min brain cycle and called
# notify_operator each time: 286 pages on 2026-09-24, 52 of them delivered to
# Discord. The only brake was the notifier's in-memory 30-min
# ``operator_page_cooldown_minutes``, and every brain restart reset even that.
# ``pr_staleness_dedup_hours`` never applied: it dedups stale-PR alerts, not
# the probe's own failure.
#
# The brain cannot fix a bad token — only the operator can — so the failure
# opens an EPISODE, persisted in brain_knowledge (restart-safe), and pages
# when it opens, when the failure changes, when a replaced gh_token fails
# too, when the last page reached no channel, and every
# ``pr_staleness_failure_repage_hours`` as a reminder (0 = never). Every
# failure of this probe is LOUD — it has always paged on GitHub errors — so
# a 5xx pages too, grouped so that 502/503 flapping is one failure. The
# mechanism is ``brain/failure_episode.py``, shared with the branch-drift
# canary. Every other failing pass is still recorded — audit_log row,
# WARNING log, ok=False — it just does not page. The first successful pass
# after a paged episode sends one recovery note and closes the episode.
# ---------------------------------------------------------------------------

FAILURE_STATE_ENTITY = "pr_staleness_probe"


def _failure_key(repo: str) -> failure_episode.EpisodeKey:
    """Where the open failure episode for ``repo`` lives in brain_knowledge."""
    return failure_episode.EpisodeKey(
        entity=FAILURE_STATE_ENTITY,
        attribute=f"failure_episode:{repo}",
        label="PR_STALENESS",
    )


# ---------------------------------------------------------------------------
# audit_log — best-effort timeline write
# ---------------------------------------------------------------------------


async def _emit_audit_event(
    pool: Any,
    event: str,
    detail: str,
    *,
    extra: dict[str, Any] | None = None,
    severity: str = "info",
) -> None:
    """Write a single audit_log row; never raises."""
    payload: dict[str, Any] = {"detail": detail}
    if extra:
        payload.update(extra)
    try:
        await pool.execute(
            """
            INSERT INTO audit_log (event_type, source, details, severity)
            VALUES ($1, $2, $3::jsonb, $4)
            """,
            event,
            "brain.pr_staleness_probe",
            json.dumps(payload),
            severity,
        )
    except Exception as exc:  # noqa: BLE001
        # silent-ok: mirror only. Stale PRs are alerted by _emit_stale_alert
        # (its own coalesced alert_events row -> alert_dispatcher), and the
        # probe-failure event is paired with a notify_fn call — which now
        # also warns if that delivery fails (see run_pr_staleness_probe).
        logger.debug("[PR_STALENESS] audit_log insert failed: %s", exc)


# ---------------------------------------------------------------------------
# alert_events — single coalesced row routed Discord-only by severity.
# ---------------------------------------------------------------------------


async def _emit_stale_alert(
    pool: Any,
    *,
    repo: str,
    pr_count: int,
    body: str,
    pr_numbers: list[int],
) -> bool:
    """Insert one ``status='firing'`` row; the dispatcher routes Discord-only."""
    alertname = f"pr_stale_{repo.replace('/', '_')}"
    labels = {
        "source": "brain.pr_staleness_probe",
        "category": "pr_staleness",
        "repo": repo,
        "pr_count": str(pr_count),
    }
    annotations = {
        "summary": (
            f"{pr_count} PR(s) older than 24h with green CI need a merge "
            f"decision in {repo}"
        ),
        "description": body,
        "pr_numbers": ",".join(str(n) for n in pr_numbers),
    }
    # Per-cycle fingerprint so the row itself is always fresh — per-PR
    # dedup is handled separately via alert_dedup_state lookups before
    # we get here.
    fingerprint = (
        f"pr-staleness-{alertname}-{int(datetime.now(UTC).timestamp())}"
    )
    try:
        await pool.execute(
            """
            INSERT INTO alert_events (
                alertname, severity, status, labels, annotations,
                starts_at, fingerprint
            ) VALUES (
                $1, 'warning', 'firing', $2::jsonb, $3::jsonb, NOW(), $4
            )
            """,
            alertname,
            json.dumps(labels),
            json.dumps(annotations),
            fingerprint,
        )
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "[PR_STALENESS] Failed to write firing alert %s: %s",
            alertname, exc,
        )
        return False


# ---------------------------------------------------------------------------
# GitHub REST API client (thin)
# ---------------------------------------------------------------------------


def _describe_failure(exc: BaseException, *, repo: str, has_token: bool) -> tuple[str, str]:
    """Map a failed round-trip to ``(signature, operator-facing detail)``.

    ``signature`` is the failure's identity for episode dedup: the same
    signature on the next pass is the same failure, not news. It groups by
    what the operator would do about it — every 5xx is one "GitHub is
    having a bad day" failure — so flapping between 502 and 503 stays quiet.
    """
    if not isinstance(exc, GitHubAPIError):
        name = type(exc).__name__
        # str() of an httpx timeout is the EMPTY string; name the class alone.
        msg = str(exc).strip()
        what = f"{name}: {msg[:200]}" if msg else name
        return name, (
            f"{what} — the GitHub round-trip for {repo} did not complete. "
            f"Usually a network or GitHub blip; the probe retries on its "
            f"next pass."
        )

    status = exc.status_code
    said = _github_message(exc.body)
    if exc.rate_limited:
        return f"{exc.endpoint}:rate-limited", (
            f"GitHub rate-limited the probe on /{exc.endpoint} (HTTP {status}: "
            f"{said}). It retries on its next pass; if this persists, another "
            f"gh_token consumer is spending the budget."
        )
    if status >= 500:
        return f"{exc.endpoint}:5xx", (
            f"GitHub /{exc.endpoint} for {repo} returned {status} — a GitHub-side "
            f"error. The probe retries on its next pass."
        )
    if status == 401:
        return f"{exc.endpoint}:401", (
            f"GitHub rejected the gh_token (HTTP 401: {said}) — it is invalid, "
            f"expired or revoked. Replace it with {_TOKEN_FIX}."
        )
    if exc.endpoint == "pulls" and status == 404:
        if not has_token:
            return "pulls:404-no-token", (
                f"gh_token is not set, and GitHub answers 404 to an anonymous "
                f"request for {repo} — the repo is private, or the name in "
                f"app_settings.{REPO_KEY} is wrong. Set a token that can read "
                f"its pull requests and Actions runs with {_TOKEN_FIX}."
            )
        return "pulls:404", (
            f"The gh_token cannot see {repo}, check its scopes. GitHub answers "
            f"404, not 403, for a private repo the token has no access to, so "
            f"unless app_settings.{REPO_KEY} is misspelled, the token is the "
            f"problem. It needs {repo} in its repository access with Pull "
            f"requests (read) and Actions (read). Rotate it with {_TOKEN_FIX}."
        )
    if exc.endpoint == "pulls" and status == 403:
        return "pulls:403", (
            f"The gh_token may not list pull requests on {repo} (HTTP 403: "
            f"{said}), check its scopes: it needs Pull requests (read) and "
            f"Actions (read). Rotate it with {_TOKEN_FIX}."
        )
    if exc.endpoint == "actions/runs" and status in (403, 404):
        return f"actions/runs:{status}", (
            f"The gh_token can list pull requests on {repo} but cannot read its "
            f"GitHub Actions runs (HTTP {status}: {said}), which is how this "
            f"probe tells whether a PR's CI is green — grant it Actions (read), "
            f"or rotate it with {_TOKEN_FIX}. Nothing is surfaced for any PR "
            f"until it can."
        )
    return f"{exc.endpoint}:{status}", (
        f"GitHub /{exc.endpoint} for {repo} returned HTTP {status}: {said}"
    )


async def _fetch_open_prs(
    client: httpx.AsyncClient,
    repo: str,
) -> list[dict[str, Any]]:
    """Return the open-PR list for ``owner/name`` (one page, capped at 50)."""
    r = await client.get(
        f"https://api.github.com/repos/{repo}/pulls",
        params={"state": "open", "per_page": MAX_PRS_PER_CYCLE},
    )
    if r.status_code != 200:
        raise GitHubAPIError.from_response("pulls", r)
    data = r.json()
    if not isinstance(data, list):
        raise RuntimeError(
            f"GitHub /pulls returned non-list payload: {type(data).__name__}"
        )
    return data


async def _fetch_workflow_runs(
    client: httpx.AsyncClient,
    repo: str,
    sha: str,
) -> list[dict[str, Any]]:
    """Return the GitHub Actions runs for one head commit SHA.

    CI is read from Actions, not ``/commits/{sha}/check-runs``: a
    fine-grained token has no Checks permission at all (it is GitHub-App
    only), so check runs on a private repo are unreadable to the token
    this probe is given. ``Actions (read)`` covers this endpoint.
    """
    r = await client.get(
        f"https://api.github.com/repos/{repo}/actions/runs",
        params={"head_sha": sha, "per_page": 100},
    )
    if r.status_code != 200:
        raise GitHubAPIError.from_response("actions/runs", r, ref=sha)
    data = r.json()
    if not isinstance(data, dict):
        raise RuntimeError(
            f"GitHub /actions/runs returned non-dict payload: {type(data).__name__}"
        )
    runs = data.get("workflow_runs")
    if not isinstance(runs, list):
        return []
    return runs


# A skipped workflow (every job's ``if:`` false) or a neutral one is not a
# failure. Counting them as failures is what blinded this probe: every
# glad-labs-stack PR carries skipped path-filtered jobs, so from August
# 2026 no PR ever read as green (#4041 merged CLEAN with 14 successful and
# 8 skipped check runs, and would have been "CI not green" here).
_GREEN_CONCLUSIONS = frozenset({"success", "skipped", "neutral"})


def _ci_all_green(workflow_runs: list[dict[str, Any]]) -> bool:
    """True iff the head commit's latest run of every workflow finished green.

    Judged per workflow on its most recent run, so a run cancelled by a
    concurrency group and superseded by a successful one doesn't hold a PR
    back. At least one run must have SUCCEEDED: a commit with no runs, or
    only skipped ones, isn't a confirmed pass, and we'd rather under-alert
    than nag the operator about an unreviewable PR.
    """
    latest: dict[Any, dict[str, Any]] = {}
    for run in workflow_runs:
        key = run.get("workflow_id") or run.get("name")
        stamp = (str(run.get("created_at") or ""), _coerce_int(run.get("id"), 0))
        held = latest.get(key)
        if held is None or stamp > (
            str(held.get("created_at") or ""), _coerce_int(held.get("id"), 0),
        ):
            latest[key] = run
    if not latest:
        return False
    saw_success = False
    for run in latest.values():
        if (run.get("status") or "").strip().lower() != "completed":
            return False
        conclusion = (run.get("conclusion") or "").strip().lower()
        if conclusion not in _GREEN_CONCLUSIONS:
            return False
        saw_success = saw_success or conclusion == "success"
    return saw_success


def _parse_iso8601_utc(raw: Any) -> datetime | None:
    """Parse an ISO-8601 timestamp into a UTC-aware datetime; None on failure."""
    if not raw:
        return None
    try:
        s = str(raw)
        # Python 3.10's fromisoformat doesn't accept the trailing "Z".
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        ts = datetime.fromisoformat(s)
    except (TypeError, ValueError):
        return None
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=UTC)
    return ts


# ---------------------------------------------------------------------------
# Discord-message body builder
# ---------------------------------------------------------------------------


def _build_discord_body(
    repo: str,
    stale_prs: list[dict[str, Any]],
    *,
    min_hours: int,
    max_prs: int,
) -> str:
    """Render the per-PR bulleted list with a header line."""
    header = (
        f"\U0001F7E1 [pr-staleness] {len(stale_prs)} PR(s) older than "
        f"{min_hours}h with green CI need a merge decision"
    )
    lines = [header, ""]
    for entry in stale_prs[:max_prs]:
        age_h = entry["age_hours"]
        author = entry["author"] or "unknown"
        additions = entry["additions"]
        deletions = entry["deletions"]
        lines.append(
            f"• #{entry['number']} {entry['title']} "
            f"({age_h}h, +{additions}/-{deletions}, by {author})"
        )
    if len(stale_prs) > max_prs:
        lines.append(
            f"… and {len(stale_prs) - max_prs} more "
            f"(see {repo} pulls)"
        )
    body = "\n".join(lines)
    if len(body) > MAX_DETAIL_BODY_CHARS:
        body = body[: MAX_DETAIL_BODY_CHARS - 1] + "…"
    return body


def _build_failure_page(
    *,
    repo: str,
    reason: str,
    detail: str,
    episode: dict[str, Any],
    poll_interval_minutes: int,
    repage_hours: int,
) -> tuple[str, str]:
    """Render ``(title, body)`` for a failure page."""
    if reason == PAGE_REMINDER:
        title = f"PR staleness probe still failing against {repo}"
    else:
        title = f"PR staleness probe failed against {repo}"
    lines = [detail, ""]
    lines += failure_episode.episode_lines(
        episode,
        reason=reason,
        retry_minutes=poll_interval_minutes,
        repage_hours=repage_hours,
        repage_setting_key=FAILURE_REPAGE_HOURS_KEY,
        credential_key=TOKEN_SETTING_KEY,
    )
    return title, "\n".join(lines)


# ---------------------------------------------------------------------------
# Top-level probe entry point
# ---------------------------------------------------------------------------


NotifyFn = Callable[..., Any]
HttpClientFactory = Callable[..., Any]


async def _handle_round_trip_failure(
    pool: Any,
    exc: BaseException,
    *,
    repo: str,
    has_token: bool,
    now_utc: datetime,
    config: dict[str, Any],
    notify_fn: NotifyFn,
    pr_count_seen: int,
) -> dict[str, Any]:
    """Record a failed pass; page only when the episode says it is news."""
    signature, detail = _describe_failure(exc, repo=repo, has_token=has_token)
    # A traceback adds nothing to a status code GitHub sent us; keep it for
    # the failures nobody anticipated.
    logger.warning(
        "[PR_STALENESS] GitHub round-trip failed (%s): %s", signature, detail,
        exc_info=not isinstance(exc, GitHubAPIError),
    )
    _state["failing_detail"] = detail

    repage_hours = int(config["failure_repage_hours"])
    poll_interval_minutes = int(config["poll_interval_minutes"])
    outcome = await failure_episode.record_failure(
        pool,
        _failure_key(repo),
        signature=signature,
        detail=detail,
        now_utc=now_utc,
        notify_fn=notify_fn,
        render=lambda episode, reason: _build_failure_page(
            repo=repo,
            reason=reason,
            detail=detail,
            episode=episode,
            poll_interval_minutes=poll_interval_minutes,
            repage_hours=repage_hours,
        ),
        source="brain.pr_staleness_probe",
        # Per-failure key so the notifier's own cooldown can never swallow a
        # CHANGED failure behind the previous page.
        dedup_prefix=f"pr_staleness_failed:{repo}",
        repage_hours=repage_hours,
        credential_key=TOKEN_SETTING_KEY,
    )
    episode = outcome.episode
    await _emit_audit_event(
        pool,
        "probe.pr_staleness_failed",
        detail,
        extra={
            "repo": repo,
            "signature": signature,
            "attempts": episode.get("attempts"),
            "failing_since": episode.get("since"),
            "page_reason": outcome.reason,
            "paged": outcome.paged,
        },
        severity="warning",
    )
    return {
        "ok": False,
        "status": "github_error",
        "stale_prs": 0,
        "alert_emitted": False,
        "pr_count_seen": pr_count_seen,
        "detail": detail,
        "failure_signature": signature,
        "failed_attempts": episode.get("attempts"),
        "failing_since": episode.get("since"),
        "page_reason": outcome.reason,
        "paged": outcome.paged,
    }


async def _close_failure_episode(
    pool: Any,
    *,
    repo: str,
    notify_fn: NotifyFn,
) -> bool:
    """End an open failure episode after a clean pass; True if one was open.

    Sends one recovery note — only when the episode reached the operator;
    an episode nobody was told about has nothing to take back.
    """
    episode = await failure_episode.close_episode(pool, _failure_key(repo))
    if not episode:
        return False

    note = (
        f"GitHub answered for {repo} again "
        f"{failure_episode.recovery_summary(episode)}. Stale-PR checks resume "
        f"on the normal cadence."
    )
    logger.info("[PR_STALENESS] recovered — %s", note)
    await _emit_audit_event(
        pool,
        "probe.pr_staleness_recovered",
        note,
        extra={
            "repo": repo,
            "signature": episode.get("signature") or "unknown",
            "attempts": episode.get("attempts"),
            "failing_since": episode.get("since"),
            "was_paged": bool(episode.get("paged_at")),
        },
    )
    if episode.get("paged_at"):
        failure_episode.send_page(
            notify_fn,
            label="PR_STALENESS",
            title=f"PR staleness probe recovered against {repo}",
            detail=note,
            source="brain.pr_staleness_probe",
            severity="info",
            dedup_key=f"pr_staleness_recovered:{repo}",
            if_undelivered="the operator still believes the probe is failing",
        )
    return True


async def run_pr_staleness_probe(
    pool: Any,
    *,
    now_fn: Callable[[], datetime] | None = None,
    notify_fn: NotifyFn | None = None,
    http_client_factory: HttpClientFactory | None = None,
) -> dict[str, Any]:
    """Single execution of the PR-staleness probe; returns a structured summary.

    Args:
        pool: asyncpg pool for app_settings + alert_events + alert_dedup_state.
        now_fn: ``() -> aware datetime`` — defaults to ``datetime.now(UTC)``.
            Tests inject a fixed clock so dedup math is deterministic.
        notify_fn: operator notifier callable. Defaults to
            ``brain.operator_notifier.notify_operator``. Used ONLY for
            the probe's own health — a failure page per episode (see
            "Failure episodes") and the recovery note that ends one.
            Stale PRs go out as a Discord-only ``alert_events`` row.
        http_client_factory: zero-arg callable returning an
            ``httpx.AsyncClient`` context manager — supplied by tests so
            they can inject a mock client without monkeypatching httpx.
    """
    now_fn = now_fn or (lambda: datetime.now(UTC))
    notify_fn = notify_fn or notify_operator

    config = await _read_config(pool)
    if not config["enabled"]:
        return {
            "ok": True,
            "status": "disabled",
            "stale_prs": 0,
            "alert_emitted": False,
            "detail": (
                f"PR staleness probe disabled "
                f"(app_settings.{ENABLED_KEY}=false)"
            ),
        }

    now_utc = now_fn()
    poll_interval_minutes = int(config["poll_interval_minutes"])
    min_hours = int(config["min_hours"])
    dedup_hours = int(config["dedup_hours"])
    repo = config["repo"]
    max_prs = int(config["max_prs"])

    # Internal cadence gate. Brain cycle is ~5 min but the issue spec
    # says "fires once an hour".
    last_pass = _state.get("last_real_pass_at")
    if isinstance(last_pass, datetime):
        elapsed = (now_utc - last_pass).total_seconds()
        if elapsed < poll_interval_minutes * 60:
            # A skipped cycle inherits the last real pass's verdict, so the
            # brain heartbeat keeps showing a broken probe as broken.
            failing = _state.get("failing_detail")
            detail = f"Within poll interval ({poll_interval_minutes} min) — skipped."
            if failing:
                detail += f" Last attempt failed: {failing}"
            return {
                "ok": failing is None,
                "status": "skipped_interval",
                "stale_prs": 0,
                "alert_emitted": False,
                "detail": detail,
            }

    if httpx is None:  # pragma: no cover — only when dep is uninstalled
        await _emit_audit_event(
            pool,
            "probe.pr_staleness_failed",
            "httpx not installed in brain image",
            severity="warning",
        )
        return {
            "ok": False,
            "status": "no_httpx",
            "stale_prs": 0,
            "alert_emitted": False,
            "detail": "httpx not installed in brain image",
        }

    # Every real attempt advances the cadence gate, failed ones included, so
    # a persistent failure is retried once per poll interval rather than
    # every ~5-min brain cycle (branch_drift_probe does the same). Until
    # 2026-09-25 only a clean pass advanced it, which is how one bad token
    # became 286 attempts — and 286 pages — in a day.
    _state["last_real_pass_at"] = now_utc

    # ---- GitHub round-trip ----------------------------------------------
    token = await _read_token(pool)
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "Poindexter-PRStalenessProbe/1.0",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    timeout = httpx.Timeout(HTTP_READ_TIMEOUT_S, connect=HTTP_CONNECT_TIMEOUT_S)
    if http_client_factory is None:
        client_cm = httpx.AsyncClient(
            timeout=timeout, headers=headers, follow_redirects=True
        )
    else:
        client_cm = http_client_factory()

    stale_prs: list[dict[str, Any]] = []
    skipped_too_young = 0
    skipped_ci_not_green = 0
    skipped_deduped = 0
    pr_count_seen = 0

    try:
        async with client_cm as client:
            prs = await _fetch_open_prs(client, repo)
            pr_count_seen = len(prs)

            for pr in prs:
                number = pr.get("number")
                if not isinstance(number, int):
                    continue
                created_at = _parse_iso8601_utc(pr.get("created_at"))
                if created_at is None:
                    continue

                age_seconds = (now_utc - created_at).total_seconds()
                age_hours = age_seconds / 3600.0
                if age_hours < min_hours:
                    skipped_too_young += 1
                    continue

                head = pr.get("head") or {}
                sha = head.get("sha") if isinstance(head, dict) else None
                if not sha:
                    skipped_ci_not_green += 1
                    continue

                runs = await _fetch_workflow_runs(client, repo, str(sha))
                if not _ci_all_green(runs):
                    skipped_ci_not_green += 1
                    continue

                fingerprint = _fingerprint_for(repo, number)
                if await _is_pr_deduped(
                    pool,
                    fingerprint=fingerprint,
                    now_utc=now_utc,
                    dedup_hours=dedup_hours,
                    backoff_factor=float(config["dedup_backoff_factor"]),
                    max_hours=int(config["dedup_max_hours"]),
                ):
                    skipped_deduped += 1
                    continue

                user = pr.get("user") or {}
                author = (
                    user.get("login")
                    if isinstance(user, dict) else None
                ) or ""

                stale_prs.append({
                    "number": number,
                    "title": (pr.get("title") or "")[:160],
                    "age_hours": int(age_hours),
                    "author": author,
                    "additions": int(pr.get("additions") or 0),
                    "deletions": int(pr.get("deletions") or 0),
                    "fingerprint": fingerprint,
                })
    except Exception as exc:  # noqa: BLE001 — fail loud per feedback_no_silent_defaults
        return await _handle_round_trip_failure(
            pool,
            exc,
            repo=repo,
            has_token=bool(token),
            now_utc=now_utc,
            config=config,
            notify_fn=notify_fn,
            pr_count_seen=pr_count_seen,
        )

    _state["failing_detail"] = None
    await _close_failure_episode(pool, repo=repo, notify_fn=notify_fn)

    # Every PR past the age threshold with green CI, whether or not it is in
    # its quiet period: the standing count, not this pass's news. The morning
    # brief (services/jobs/morning_brief.py) reads it off the cycle row.
    waiting_green_prs = len(stale_prs) + skipped_deduped

    if not stale_prs:
        summary: dict[str, Any] = {
            "ok": True,
            "status": "no_stale_prs",
            "stale_prs": 0,
            "alert_emitted": False,
            "pr_count_seen": pr_count_seen,
            "skipped_too_young": skipped_too_young,
            "skipped_ci_not_green": skipped_ci_not_green,
            "skipped_deduped": skipped_deduped,
            "detail": (
                f"Saw {pr_count_seen} open PR(s); 0 stale "
                f"(too_young={skipped_too_young}, "
                f"ci_not_green={skipped_ci_not_green}, "
                f"deduped={skipped_deduped})"
            ),
        }
        await _emit_audit_event(
            pool,
            "probe.pr_staleness_cycle",
            summary["detail"],
            extra={
                "repo": repo,
                "pr_count_seen": pr_count_seen,
                "skipped_too_young": skipped_too_young,
                "skipped_ci_not_green": skipped_ci_not_green,
                "skipped_deduped": skipped_deduped,
                "waiting_green_prs": waiting_green_prs,
            },
        )
        return summary

    body = _build_discord_body(
        repo, stale_prs, min_hours=min_hours, max_prs=max_prs,
    )
    pr_numbers = [int(entry["number"]) for entry in stale_prs]
    alert_emitted = await _emit_stale_alert(
        pool,
        repo=repo,
        pr_count=len(stale_prs),
        body=body,
        pr_numbers=pr_numbers,
    )

    # Stamp the dedup table per-PR — even on alert_events failure we
    # still record so we don't fan out duplicate failures next cycle.
    for entry in stale_prs:
        await _record_pr_dedup(
            pool,
            fingerprint=entry["fingerprint"],
            now_utc=now_utc,
            pr_title=entry["title"],
        )

    summary = {
        "ok": alert_emitted,
        "status": "alert_emitted" if alert_emitted else "alert_emit_failed",
        "stale_prs": len(stale_prs),
        "alert_emitted": alert_emitted,
        "pr_count_seen": pr_count_seen,
        "skipped_too_young": skipped_too_young,
        "skipped_ci_not_green": skipped_ci_not_green,
        "skipped_deduped": skipped_deduped,
        "pr_numbers": pr_numbers,
        "detail": (
            f"Saw {pr_count_seen} open PR(s); {len(stale_prs)} stale "
            f"(emitted={alert_emitted})"
        ),
    }
    await _emit_audit_event(
        pool,
        "probe.pr_staleness_cycle",
        summary["detail"],
        extra={
            "repo": repo,
            "pr_count_seen": pr_count_seen,
            "stale_prs": len(stale_prs),
            "pr_numbers": pr_numbers,
            "alert_emitted": alert_emitted,
            "skipped_too_young": skipped_too_young,
            "skipped_ci_not_green": skipped_ci_not_green,
            "skipped_deduped": skipped_deduped,
            "waiting_green_prs": waiting_green_prs,
        },
    )
    logger.info("[PR_STALENESS] %s", summary["detail"])
    return summary


# ---------------------------------------------------------------------------
# Probe Protocol adapter — for the registry-driven path.
# ---------------------------------------------------------------------------


class PRStalenessProbe:
    """Probe-Protocol-compatible wrapper around ``run_pr_staleness_probe``."""

    name: str = "pr_staleness"
    description: str = (
        "Pulls open PRs from GitHub each cycle and surfaces any that are "
        "older than the staleness threshold AND have all-green CI but no "
        "merge decision. Routes a single coalesced Discord-ops alert."
    )
    interval_seconds: int = PROBE_INTERVAL_SECONDS

    async def check(self, pool, config):  # type: ignore[override]
        from poindexter.brain.probe_interface import ProbeResult

        summary = await run_pr_staleness_probe(pool)
        return ProbeResult(
            ok=bool(summary.get("ok", False)),
            detail=summary.get("detail", ""),
            metrics={
                k: summary[k]
                for k in (
                    "status",
                    "stale_prs",
                    "alert_emitted",
                    "pr_count_seen",
                    "skipped_too_young",
                    "skipped_ci_not_green",
                    "skipped_deduped",
                    "failure_signature",
                    "failed_attempts",
                    "page_reason",
                    "paged",
                )
                if k in summary
            },
            severity="info" if summary.get("ok") else "warning",
        )
