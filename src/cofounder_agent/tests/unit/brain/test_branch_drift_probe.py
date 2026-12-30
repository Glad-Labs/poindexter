"""Unit tests for brain/branch_drift_probe.py.

Covers the probe's decision paths:
1. On main (local HEAD == origin/main SHA) -> no alert, ok=True.
2. Behind main (compare ahead_by > 0) -> one alert_events row + audit,
   ok=False. SECOND cycle same (head,main) -> dedup-suppressed.
3. Unpushed local HEAD (compare 404) -> degraded drift alert, ok=False.
4. Disabled -> ok=True, no work.
5. Fail-loud: missing gh_token / GitHub 5xx / git error -> ok=False,
   probe.branch_drift_failed audit, no alert_events spam.
6. Cadence gate: second call within poll interval does no GitHub call.
7. Credential failures (401, a non-rate-limit 403, a 404 on /commits/main)
   page the operator; transient ones (5xx, rate limit) stay audit-only.
   Once-per-episode paging across passes is pinned with a stateful fake DB
   in test_branch_drift_probe_failure_episodes.py.

All external I/O (asyncpg pool, GitHub via httpx, git via subprocess) is
mocked through the probe's injection seams, except the last test, which runs
real git to pin why the local-HEAD read must keep ``--git-dir``.
"""

from __future__ import annotations

import os
import subprocess
from datetime import datetime, timedelta, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from poindexter.brain import branch_drift_probe as bdp

_FIXED_NOW = datetime(2026, 6, 2, 12, 0, 0, tzinfo=timezone.utc)
_LOCAL_HEAD = "abbad234cfa31863c8c43b4587784771d9a76612"
_MAIN_SHA = "80d9f033ca20fd1987f3f2821488f0115562ed83"


def _now_fn():
    return _FIXED_NOW


def _default_settings() -> dict[str, str]:
    return {
        bdp.ENABLED_KEY: "true",
        bdp.POLL_INTERVAL_MINUTES_KEY: "15",
        bdp.REPO_KEY: "Test-Org/test-repo",
        bdp.DEDUP_HOURS_KEY: "6",
        bdp.GIT_DIR_KEY: "/host-git",
        "gh_token": "test-token",
    }


def _make_pool(
    *,
    setting_values: dict[str, str] | None = None,
    deduped_fingerprints: set[str] | None = None,
):
    """asyncpg-style mock pool. Records every execute() in pool.executes."""
    pool = MagicMock()
    settings = {**_default_settings(), **(setting_values or {})}
    deduped = deduped_fingerprints or set()
    pool.executes = []

    async def _fetchval(query, *args):
        if "app_settings" in query and args:
            return settings.get(args[0])
        return None

    async def _fetchrow(query, *args):
        # secret_reader.read_app_setting uses fetchrow(SELECT value, is_secret)
        if "app_settings" in query and args:
            key = args[0]
            if key in settings:
                return {"value": settings[key], "is_secret": key == "gh_token"}
            return None
        if "alert_dedup_state" in query and args:
            fp = args[0]
            if fp in deduped:
                return {"last_seen_at": _FIXED_NOW}
            return None
        return None

    async def _execute(query, *args):
        pool.executes.append((query, args))
        return "INSERT 0 1"

    pool.fetchval = AsyncMock(side_effect=_fetchval)
    pool.fetchrow = AsyncMock(side_effect=_fetchrow)
    pool.execute = AsyncMock(side_effect=_execute)
    return pool


class _FakeResponse:
    def __init__(self, status_code: int, payload: Any):
        self.status_code = status_code
        self._payload = payload
        self.text = str(payload)

    def json(self):
        return self._payload


class _FakeClient:
    """Async-context-manager httpx stand-in driven by a routes dict."""

    def __init__(self, routes: dict[str, _FakeResponse]):
        self._routes = routes
        self.calls: list[str] = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def get(self, url, params=None):
        self.calls.append(url)
        for pattern, resp in self._routes.items():
            if pattern in url:
                return resp
        return _FakeResponse(404, {"message": "Not Found"})


def _client_factory(routes: dict[str, _FakeResponse]):
    return lambda token=None: _FakeClient(routes)


def _git_runner_ok(head=_LOCAL_HEAD, branch="feat/issue-auto-triage"):
    """Return a git_runner(git_dir) -> (sha, branch) stub."""
    def _run(git_dir):
        return (head, branch)
    return _run


def _git_runner_fail(_git_dir):
    raise RuntimeError("git rev-parse failed: not a git repository")


def _executes_to(pool, table: str) -> list:
    return [q for (q, _a) in pool.executes if table in q]


@pytest.mark.asyncio
async def test_on_main_no_alert():
    bdp._reset_state()
    pool = _make_pool()
    routes = {"/commits/main": _FakeResponse(200, {"sha": _MAIN_SHA})}
    summary = await bdp.run_branch_drift_probe(
        pool,
        now_fn=_now_fn,
        http_client_factory=_client_factory(routes),
        git_runner=_git_runner_ok(head=_MAIN_SHA),
        notify_fn=MagicMock(),
    )
    assert summary["ok"] is True
    assert summary["status"] == "no_drift"
    assert summary["behind"] == 0
    assert _executes_to(pool, "alert_events") == []


@pytest.mark.asyncio
async def test_behind_main_emits_one_alert_then_dedupes():
    bdp._reset_state()
    pool = _make_pool()
    routes = {
        "/commits/main": _FakeResponse(200, {"sha": _MAIN_SHA}),
        "/compare/": _FakeResponse(200, {"status": "diverged", "ahead_by": 13, "behind_by": 12}),
    }
    summary = await bdp.run_branch_drift_probe(
        pool,
        now_fn=_now_fn,
        http_client_factory=_client_factory(routes),
        git_runner=_git_runner_ok(),
        notify_fn=MagicMock(),
    )
    assert summary["ok"] is False
    assert summary["status"] == "drift_detected"
    assert summary["behind"] == 13
    assert summary["alert_emitted"] is True
    assert len(_executes_to(pool, "alert_events")) == 1

    # Second cycle, same local HEAD, dedup row now fresh -> suppressed.
    bdp._reset_state()  # clear cadence gate so it re-runs immediately
    fp = bdp._fingerprint_for("Test-Org/test-repo", _LOCAL_HEAD)
    pool2 = _make_pool(deduped_fingerprints={fp})
    summary2 = await bdp.run_branch_drift_probe(
        pool2,
        now_fn=_now_fn,
        http_client_factory=_client_factory(routes),
        git_runner=_git_runner_ok(),
        notify_fn=MagicMock(),
    )
    assert summary2["ok"] is False
    assert summary2["alert_emitted"] is False
    assert _executes_to(pool2, "alert_events") == []


@pytest.mark.asyncio
async def test_small_lag_below_threshold_does_not_alert():
    """#2295: a 1-2 commit lag is the normal steady state of a continuously
    deploying prod (auto-deploy trails merges by minutes) — not drift. Below
    branch_drift_min_commits_behind (default 3) the probe logs but never pages,
    so it stops minting a fresh un-dedupable alert on every deploy."""
    bdp._reset_state()
    pool = _make_pool()
    routes = {
        "/commits/main": _FakeResponse(200, {"sha": _MAIN_SHA}),
        "/compare/": _FakeResponse(200, {"status": "diverged", "ahead_by": 2}),
    }
    summary = await bdp.run_branch_drift_probe(
        pool,
        now_fn=_now_fn,
        http_client_factory=_client_factory(routes),
        git_runner=_git_runner_ok(),
        notify_fn=MagicMock(),
    )
    assert summary["ok"] is True
    assert summary["status"] == "within_deploy_lag"
    assert summary["behind"] == 2
    assert summary["alert_emitted"] is False
    assert _executes_to(pool, "alert_events") == []


@pytest.mark.asyncio
async def test_backlog_at_threshold_alerts():
    """At/above branch_drift_min_commits_behind the backlog signals a genuinely
    stuck or forgotten deploy — page once (dedup still applies)."""
    bdp._reset_state()
    pool = _make_pool()
    routes = {
        "/commits/main": _FakeResponse(200, {"sha": _MAIN_SHA}),
        "/compare/": _FakeResponse(200, {"status": "diverged", "ahead_by": 3}),
    }
    summary = await bdp.run_branch_drift_probe(
        pool,
        now_fn=_now_fn,
        http_client_factory=_client_factory(routes),
        git_runner=_git_runner_ok(),
        notify_fn=MagicMock(),
    )
    assert summary["ok"] is False
    assert summary["status"] == "drift_detected"
    assert summary["behind"] == 3
    assert summary["alert_emitted"] is True
    assert len(_executes_to(pool, "alert_events")) == 1


def _commits(*ages: timedelta) -> list[dict[str, Any]]:
    """Compare-payload commits that landed on main ``ages`` before now."""
    return [
        {"commit": {"committer": {"date": (_FIXED_NOW - age).strftime("%Y-%m-%dT%H:%M:%SZ")}}}
        for age in ages
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("ages", "settings", "alerts"),
    [
        # Several PRs merged together, waiting for the next deploy.
        ((timedelta(minutes=16), timedelta(minutes=7), timedelta(minutes=4)), {}, False),
        ((timedelta(minutes=239), timedelta(minutes=7), timedelta(minutes=4)), {}, False),
        # The oldest merge decides, however fresh the rest are.
        ((timedelta(minutes=240), timedelta(minutes=7), timedelta(minutes=4)), {}, True),
        ((timedelta(minutes=16),) * 3, {bdp.DEPLOY_GRACE_MINUTES_KEY: "10"}, True),
        ((timedelta(minutes=1),) * 3, {bdp.DEPLOY_GRACE_MINUTES_KEY: "0"}, True),
    ],
)
async def test_backlog_pages_only_after_the_deploy_grace(ages, settings, alerts):
    bdp._reset_state()
    pool = _make_pool(setting_values=settings)
    routes = {
        "/commits/main": _FakeResponse(200, {"sha": _MAIN_SHA}),
        "/compare/": _FakeResponse(
            200, {"status": "ahead", "ahead_by": len(ages), "commits": _commits(*ages)},
        ),
    }
    summary = await bdp.run_branch_drift_probe(
        pool,
        now_fn=_now_fn,
        notify_fn=MagicMock(),
        http_client_factory=_client_factory(routes),
        git_runner=_git_runner_ok(),
    )
    assert summary["behind"] == len(ages)
    assert summary["alert_emitted"] is alerts
    assert summary["status"] == ("drift_detected" if alerts else "within_deploy_lag")
    assert len(_executes_to(pool, "alert_events")) == int(alerts)


def test_deploy_grace_default_is_seeded():
    from poindexter.services.settings_defaults import DEFAULTS

    assert DEFAULTS[bdp.DEPLOY_GRACE_MINUTES_KEY] == str(bdp.DEFAULT_DEPLOY_GRACE_MINUTES)


@pytest.mark.asyncio
async def test_min_commits_behind_is_configurable():
    """Operators can raise the threshold; below it stays log-only, no page."""
    bdp._reset_state()
    pool = _make_pool(setting_values={bdp.MIN_COMMITS_BEHIND_KEY: "5"})
    routes = {
        "/commits/main": _FakeResponse(200, {"sha": _MAIN_SHA}),
        "/compare/": _FakeResponse(200, {"status": "diverged", "ahead_by": 4}),
    }
    summary = await bdp.run_branch_drift_probe(
        pool,
        now_fn=_now_fn,
        http_client_factory=_client_factory(routes),
        git_runner=_git_runner_ok(),
        notify_fn=MagicMock(),
    )
    assert summary["status"] == "within_deploy_lag"  # 4 < 5
    assert summary["alert_emitted"] is False
    assert _executes_to(pool, "alert_events") == []


def test_min_commits_behind_default_is_seeded():
    """The go-forward default ships in settings_defaults (every-tunable-in-
    app_settings rule); the probe's code default is the backstop."""
    from poindexter.services.settings_defaults import DEFAULTS

    assert DEFAULTS["branch_drift_min_commits_behind"] == "3"
    assert int(DEFAULTS["branch_drift_min_commits_behind"]) == bdp.DEFAULT_MIN_COMMITS_BEHIND


@pytest.mark.asyncio
async def test_unpushed_head_alerts_regardless_of_threshold():
    """An uncomputable behind (compare 404 — HEAD not on origin) is real drift,
    not a small lag, so it must page even though behind is None."""
    bdp._reset_state()
    pool = _make_pool()
    routes = {
        "/commits/main": _FakeResponse(200, {"sha": _MAIN_SHA}),
        "/compare/": _FakeResponse(404, {"message": "Not Found"}),
    }
    summary = await bdp.run_branch_drift_probe(
        pool,
        now_fn=_now_fn,
        http_client_factory=_client_factory(routes),
        git_runner=_git_runner_ok(),
        notify_fn=MagicMock(),
    )
    assert summary["behind"] is None
    assert summary["alert_emitted"] is True
    assert len(_executes_to(pool, "alert_events")) == 1


@pytest.mark.asyncio
async def test_advancing_main_does_not_defeat_dedup():
    """Regression for Glad-Labs/poindexter#1105.

    While prod stays parked on a stale checkout, origin/main keeps advancing.
    The dedup fingerprint must key on the local HEAD only, so a new main_sha
    does NOT mint a fresh key and re-page. Previously main_sha[:12] was in the
    key, so every commit to main bypassed alert_dedup_state (33 alerts/24h).
    """
    bdp._reset_state()
    # Dedup row already recorded for this local HEAD (an earlier cycle paged).
    fp = bdp._fingerprint_for("Test-Org/test-repo", _LOCAL_HEAD)
    new_main_sha = "ffffffffffffffffffffffffffffffffffffffff"  # main advanced
    assert new_main_sha != _MAIN_SHA
    pool = _make_pool(deduped_fingerprints={fp})
    routes = {
        "/commits/main": _FakeResponse(200, {"sha": new_main_sha}),
        "/compare/": _FakeResponse(200, {"status": "diverged", "ahead_by": 27}),
    }
    summary = await bdp.run_branch_drift_probe(
        pool,
        now_fn=_now_fn,
        http_client_factory=_client_factory(routes),
        git_runner=_git_runner_ok(),  # same stale local HEAD
        notify_fn=MagicMock(),
    )
    # Same drift event despite the advanced main_sha -> still deduped.
    assert summary["ok"] is False
    assert summary["alert_emitted"] is False
    assert _executes_to(pool, "alert_events") == []


@pytest.mark.asyncio
async def test_fingerprint_independent_of_main_sha():
    """The dedup fingerprint must depend only on (repo, local_head)."""
    fp_a = bdp._fingerprint_for("Test-Org/test-repo", _LOCAL_HEAD)
    fp_b = bdp._fingerprint_for("Test-Org/test-repo", _LOCAL_HEAD)
    assert fp_a == fp_b
    # A different local HEAD is a different drift identity (operator deployed).
    fp_c = bdp._fingerprint_for("Test-Org/test-repo", "0123456789abcdef0123")
    assert fp_c != fp_a


@pytest.mark.asyncio
async def test_unpushed_head_404_degraded_alert():
    bdp._reset_state()
    pool = _make_pool()
    routes = {
        "/commits/main": _FakeResponse(200, {"sha": _MAIN_SHA}),
        "/compare/": _FakeResponse(404, {"message": "Not Found"}),
    }
    summary = await bdp.run_branch_drift_probe(
        pool,
        now_fn=_now_fn,
        http_client_factory=_client_factory(routes),
        git_runner=_git_runner_ok(head="deadbeef" * 5),
        notify_fn=MagicMock(),
    )
    assert summary["ok"] is False
    assert summary["status"] == "drift_detected"
    assert summary["behind"] is None  # uncomputable
    assert len(_executes_to(pool, "alert_events")) == 1


@pytest.mark.asyncio
async def test_disabled_does_no_work():
    bdp._reset_state()
    pool = _make_pool(setting_values={bdp.ENABLED_KEY: "false"})
    summary = await bdp.run_branch_drift_probe(
        pool,
        now_fn=_now_fn,
        http_client_factory=_client_factory({}),
        git_runner=_git_runner_ok(),
        notify_fn=MagicMock(),
    )
    assert summary["ok"] is True
    assert summary["status"] == "disabled"
    assert _executes_to(pool, "alert_events") == []


@pytest.mark.asyncio
async def test_an_install_that_never_configured_it_runs_nothing():
    """2026-10-12 quick start: with the canary on by default, a fresh install
    (no gh_token, no tracking checkout) paged "canary cannot run" on its first
    cycle. Off unless the operator turns it on."""
    bdp._reset_state()
    pool = _make_pool(setting_values={bdp.ENABLED_KEY: None, "gh_token": None})
    summary = await bdp.run_branch_drift_probe(
        pool,
        now_fn=_now_fn,
        http_client_factory=_client_factory({}),
    )
    assert summary["status"] == "disabled"
    assert _executes_to(pool, "alert_events") == []


@pytest.mark.asyncio
async def test_missing_token_fails_loud():
    bdp._reset_state()
    pool = _make_pool(setting_values={"gh_token": ""})
    notify = MagicMock()
    summary = await bdp.run_branch_drift_probe(
        pool,
        now_fn=_now_fn,
        http_client_factory=_client_factory({}),
        git_runner=_git_runner_ok(),
        notify_fn=notify,
    )
    assert summary["ok"] is False
    assert summary["status"] == "failed"
    assert any("branch_drift_failed" in str(a) for (_q, a) in pool.executes)
    assert _executes_to(pool, "alert_events") == []
    # Config failure (missing token) must PAGE the operator — a canary that
    # can't run must not fail silently.
    notify.assert_called_once()


@pytest.mark.asyncio
async def test_git_error_fails_loud():
    bdp._reset_state()
    pool = _make_pool()
    routes = {"/commits/main": _FakeResponse(200, {"sha": _MAIN_SHA})}
    notify = MagicMock()
    summary = await bdp.run_branch_drift_probe(
        pool,
        now_fn=_now_fn,
        http_client_factory=_client_factory(routes),
        git_runner=_git_runner_fail,
        notify_fn=notify,
    )
    assert summary["ok"] is False
    assert summary["status"] == "failed"
    assert _executes_to(pool, "alert_events") == []
    # Broken .git mount is a config failure — page the operator.
    notify.assert_called_once()


@pytest.mark.asyncio
async def test_github_5xx_fails_loud():
    bdp._reset_state()
    pool = _make_pool()
    routes = {"/commits/main": _FakeResponse(503, {"message": "unavailable"})}
    notify = MagicMock()
    summary = await bdp.run_branch_drift_probe(
        pool,
        now_fn=_now_fn,
        http_client_factory=_client_factory(routes),
        git_runner=_git_runner_ok(),
        notify_fn=notify,
    )
    assert summary["ok"] is False
    assert summary["status"] == "failed"
    # Transient GitHub error stays audit-only — must NOT page (blip noise).
    notify.assert_not_called()


@pytest.mark.asyncio
async def test_github_404_pages_the_operator():
    """The 2026-09-23 incident: a gh_token that cannot see the private repo
    gets a 404 (not a 403) from /commits/main. That used to be audit-only, and
    the canary was blind for two days with nobody told."""
    bdp._reset_state()
    pool = _make_pool()
    routes = {"/commits/main": _FakeResponse(404, {"message": "Not Found"})}
    notify = MagicMock()
    summary = await bdp.run_branch_drift_probe(
        pool,
        now_fn=_now_fn,
        http_client_factory=_client_factory(routes),
        git_runner=_git_runner_ok(),
        notify_fn=notify,
    )
    assert summary["ok"] is False
    assert summary["status"] == "failed"
    assert summary["failure_signature"] == "commits/main:404"
    assert summary["transient"] is False
    notify.assert_called_once()
    page = notify.call_args.kwargs
    assert page["title"] == "Branch-drift canary cannot run against Test-Org/test-repo"
    assert "The gh_token cannot see Test-Org/test-repo, check its scopes." in page["detail"]
    assert "Contents (read)" in page["detail"]
    assert _executes_to(pool, "alert_events") == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "headers", "pages"),
    [
        (401, {}, True),
        (403, {}, True),
        (403, {"x-ratelimit-remaining": "0"}, False),
        (429, {}, False),
        (502, {}, False),
    ],
    ids=["401", "403-scope", "403-rate-limit", "429", "502"],
)
async def test_credential_failures_page_and_transient_ones_do_not(status, headers, pages):
    bdp._reset_state()
    pool = _make_pool()
    response = _FakeResponse(status, {"message": "whatever GitHub said"})
    response.headers = headers
    notify = MagicMock()
    summary = await bdp.run_branch_drift_probe(
        pool,
        now_fn=_now_fn,
        http_client_factory=_client_factory({"/commits/main": response}),
        git_runner=_git_runner_ok(),
        notify_fn=notify,
    )
    assert summary["status"] == "failed"
    assert summary["transient"] is (not pages)
    assert notify.called is pages


@pytest.mark.asyncio
async def test_skipped_cycle_reports_the_last_failure():
    """A broken canary must not read as healthy on the brain cycles the
    cadence gate skips (two in three at the default 15-min interval)."""
    bdp._reset_state()
    pool = _make_pool()
    routes = {"/commits/main": _FakeResponse(503, {"message": "unavailable"})}
    await bdp.run_branch_drift_probe(
        pool, now_fn=_now_fn, http_client_factory=_client_factory(routes),
        git_runner=_git_runner_ok(), notify_fn=MagicMock(),
    )
    summary = await bdp.run_branch_drift_probe(
        pool, now_fn=lambda: _FIXED_NOW + timedelta(minutes=5),
        http_client_factory=_client_factory(routes),
        git_runner=_git_runner_ok(), notify_fn=MagicMock(),
    )
    assert summary["status"] == "skipped"
    assert summary["ok"] is False
    assert "last attempt failed" in summary["detail"]
    assert "returned 503" in summary["detail"]


@pytest.mark.asyncio
async def test_cadence_gate_skips_within_interval():
    bdp._reset_state()
    pool = _make_pool()
    routes = {"/commits/main": _FakeResponse(200, {"sha": _MAIN_SHA})}
    factory_client = _FakeClient(routes)

    def _factory(token=None):
        return factory_client

    # First call does real work.
    await bdp.run_branch_drift_probe(
        pool, now_fn=_now_fn, http_client_factory=_factory,
        git_runner=_git_runner_ok(head=_MAIN_SHA), notify_fn=MagicMock(),
    )
    calls_after_first = len(factory_client.calls)
    # Second call 1 minute later -> within 15-min gate -> no GitHub round-trip.
    summary = await bdp.run_branch_drift_probe(
        pool, now_fn=lambda: _FIXED_NOW + timedelta(minutes=1),
        http_client_factory=_factory,
        git_runner=_git_runner_ok(head=_MAIN_SHA), notify_fn=MagicMock(),
    )
    assert summary["status"] == "skipped"
    assert len(factory_client.calls) == calls_after_first


@pytest.mark.asyncio
async def test_default_client_factory_is_zero_arg_callable():
    # Regression guard: the production path uses the DEFAULT factory (no
    # injection), and the call site invokes it as `factory()`. The default
    # factory must therefore be zero-arg callable. The other tests inject a
    # token-accepting lambda and never exercise this path, so a TypeError
    # here would otherwise be invisible until prod.
    import httpx as _httpx  # brain/worker dependency, present in the test env

    factory = bdp._default_client_factory("tok")
    client = factory()  # must not raise (was: TypeError, 0-arg called with token)
    assert isinstance(client, _httpx.AsyncClient)
    await client.aclose()


def test_local_head_read_survives_a_foreign_owned_repo(tmp_path, monkeypatch):
    # Regression guard for the read that must keep ``--git-dir``. The brain
    # runs as root and /host-git belongs to the host user. git runs its
    # ownership check only when it discovers a repo, and ``git -C`` does
    # discover: that is how the migration-drift resync failed from
    # 2026-08-15 to 2026-09-28 with "detected dubious ownership". Every other
    # test here stubs git_runner, so a switch to -C would go unnoticed until
    # prod. GIT_TEST_ASSUME_DIFFERENT_OWNER makes git refuse the repo as it
    # refuses a foreign-owned one.
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)  # no runner-wide safe.directory=*
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.delenv("GIT_TEST_ASSUME_DIFFERENT_OWNER", raising=False)
    repo = tmp_path / "checkout"

    def git(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["git", *args], capture_output=True, text=True)

    assert git("init", "-q", "-b", "main", str(repo)).returncode == 0
    assert git(
        "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
        "commit", "-q", "--allow-empty", "-m", "c1",
    ).returncode == 0
    head = git("-C", str(repo), "rev-parse", "HEAD").stdout.strip()

    monkeypatch.setenv("GIT_TEST_ASSUME_DIFFERENT_OWNER", "1")
    control = git("-C", str(repo), "rev-parse", "HEAD")
    assert control.returncode != 0 and "dubious ownership" in control.stderr, (
        f"git did not refuse the repo, so this test proves nothing: {control.stderr!r}"
    )

    assert bdp._read_local_head(str(repo / ".git")) == (head, "main")
