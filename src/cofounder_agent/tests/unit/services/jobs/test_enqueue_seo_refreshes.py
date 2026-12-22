"""Unit tests for the seo_refresh auto-enqueue job (no DB — fake pool)."""

from __future__ import annotations

import pytest


def test_job_has_required_attrs():
    from poindexter.services.jobs.enqueue_seo_refreshes import EnqueueSeoRefreshesJob

    job = EnqueueSeoRefreshesJob()
    assert job.name == "enqueue_seo_refreshes"
    assert isinstance(job.schedule, str) and job.schedule


def test_job_registered_in_core_samples():
    from poindexter.plugins.registry import get_core_samples

    jobs = get_core_samples().get("jobs", [])
    assert any(getattr(j, "name", None) == "enqueue_seo_refreshes" for j in jobs)


class _SC:
    def __init__(self, vals):
        self._v = vals

    def get_bool(self, key, default):
        return self._v.get(key, default)

    def get_float(self, key, default):
        return self._v.get(key, default)


@pytest.mark.asyncio
async def test_noop_when_refresh_disabled():
    from poindexter.services.jobs.enqueue_seo_refreshes import EnqueueSeoRefreshesJob

    job = EnqueueSeoRefreshesJob()
    res = await job.run(
        pool=object(), config={"_site_config": _SC({"seo.refresh.enabled": False})}
    )
    assert res.ok is True
    assert "off" in res.detail.lower()


@pytest.mark.asyncio
async def test_noop_when_no_site_config():
    from poindexter.services.jobs.enqueue_seo_refreshes import EnqueueSeoRefreshesJob

    job = EnqueueSeoRefreshesJob()
    res = await job.run(pool=object(), config={})
    assert res.ok is True


@pytest.mark.asyncio
async def test_enqueues_capped_and_parks(monkeypatch):
    from poindexter.services.jobs import enqueue_seo_refreshes as mod

    candidates = [
        {
            "opportunity_id": "opp-1",
            "post_id": "post-1",
            "slug": "a",
            "target_query": "",
            "gap_score": 900.0,
        },
        {
            "opportunity_id": "opp-2",
            "post_id": "post-2",
            "slug": "b",
            "target_query": "q",
            "gap_score": 500.0,
        },
    ]
    parked = []

    class _Conn:
        async def fetch(self, sql, *args):
            # max_per_run is passed as $1; the fake echoes all candidates (the
            # real cap is a SQL LIMIT — out of scope for a fake-pool unit test).
            return candidates

        async def execute(self, sql, *args):
            if "UPDATE seo_opportunities" in sql:
                parked.append(args[0])

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

    class _Pool:
        def acquire(self):
            return _Conn()

    added = []

    class _Tasks:
        def __init__(self, pool):
            pass

        async def add_task(self, data):
            added.append(data)
            return f"task-{len(added)}"

    findings = []

    monkeypatch.setattr(mod, "TasksDatabase", _Tasks)
    monkeypatch.setattr(mod, "emit_finding", lambda **k: findings.append(k))

    job = mod.EnqueueSeoRefreshesJob()
    res = await job.run(
        pool=_Pool(),
        config={
            "_site_config": _SC(
                {"seo.refresh.enabled": True, "seo.refresh.max_per_run": 2}
            )
        },
    )
    assert res.ok is True
    assert res.changes_made == 2
    # Each enqueued task is a seo_refresh with the post id in metadata.
    assert all(d["template_slug"] == "seo_refresh" for d in added)
    assert {d["task_metadata"]["post_id"] for d in added} == {"post-1", "post-2"}
    # Both opportunities parked to queued.
    assert set(parked) == {"opp-1", "opp-2"}
    # The queued-for-sign-off finding MUST emit at 'warn' so
    # findings_alert_router fetches it (it filters out 'info') and the
    # findings.seo_refresh_queued.delivery='discord' policy can route it.
    assert len(findings) == 1
    assert findings[0]["kind"] == "seo_refresh_queued"
    assert findings[0]["severity"] == "warn"


@pytest.mark.asyncio
async def test_min_impressions_floor_passed_to_query(monkeypatch):
    # SEO targeting fix (2026-07): the candidate query gates on
    # o.impressions >= $2 so a near-zero-demand opportunity is never enqueued
    # even if a stale 'open' row predates the classifier's own floor. Assert
    # the resolved setting actually reaches the query as $2, default and
    # overridden.
    from poindexter.services.jobs import enqueue_seo_refreshes as mod

    captured_args = []

    class _Conn:
        async def fetch(self, sql, *args):
            captured_args.append(args)
            return []

        async def execute(self, sql, *args):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

    class _Pool:
        def acquire(self):
            return _Conn()

    monkeypatch.setattr(mod, "TasksDatabase", lambda pool: None)
    monkeypatch.setattr(mod, "emit_finding", lambda **k: None)

    job = mod.EnqueueSeoRefreshesJob()

    # Default floor (100) when the setting isn't overridden.
    await job.run(
        pool=_Pool(), config={"_site_config": _SC({"seo.refresh.enabled": True})}
    )
    # (max_per_run, page floor, query floor, measure window days, query cooldown days)
    assert captured_args[-1] == (3, 100, 50, 14, 90)

    # Overridden floor reaches the query unchanged.
    await job.run(
        pool=_Pool(),
        config={
            "_site_config": _SC(
                {"seo.refresh.enabled": True, "seo.refresh.min_impressions": 250}
            )
        },
    )
    assert captured_args[-1] == (3, 250, 50, 14, 90)


def _run_with_candidates(monkeypatch, candidates, settings=None):
    """Drive the job over ``candidates``; returns (result, added tasks, findings, sql args)."""
    import asyncio

    from poindexter.services.jobs import enqueue_seo_refreshes as mod

    seen_args = []

    class _Conn:
        async def fetch(self, sql, *args):
            seen_args.append(args)
            return candidates

        async def execute(self, sql, *args):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

    class _Pool:
        def acquire(self):
            return _Conn()

    added = []

    class _Tasks:
        def __init__(self, pool):
            pass

        async def add_task(self, data):
            added.append(data)
            return f"task-{len(added)}"

    findings = []
    monkeypatch.setattr(mod, "TasksDatabase", _Tasks)
    monkeypatch.setattr(mod, "emit_finding", lambda **k: findings.append(k))
    cfg = {"seo.refresh.enabled": True, **(settings or {})}
    res = asyncio.run(
        mod.EnqueueSeoRefreshesJob().run(pool=_Pool(), config={"_site_config": _SC(cfg)})
    )
    return res, added, findings, seen_args


_PAGE_ROW = {
    "opportunity_id": "opp-page",
    "post_id": "post-1",
    "slug": "a-post",
    "target_query": "",
    "gap_score": 40.0,
}
_QUERY_ROW = {
    "opportunity_id": "opp-query",
    "post_id": "post-2",
    "slug": "context-windows",
    "target_query": "128k context window",
    "gap_score": 15.1,
}


def test_query_targeted_task_names_its_own_graduation_setting(monkeypatch):
    # The gate has auto-approved page-level refreshes since it graduated. A
    # query-targeted rewrite has no track record, so its task hands the gate a
    # different threshold key (seeded 0 = never), and a page-level task must
    # NOT carry one — it keeps the graph's default and its earned autonomy.
    from poindexter.services.seo.query_targets import QUERY_GRADUATION_SETTING

    _, added, _, _ = _run_with_candidates(monkeypatch, [_PAGE_ROW, _QUERY_ROW])
    by_post = {d["task_metadata"]["post_id"]: d["task_metadata"] for d in added}
    assert by_post["post-2"]["graduation_setting"] == QUERY_GRADUATION_SETTING
    assert by_post["post-2"]["target_query"] == "128k context window"
    assert "graduation_setting" not in by_post["post-1"]


def test_query_graduation_setting_is_seeded_to_never():
    # If the key were missing the gate would read it as 0 and still pause, but
    # an operator could not find the knob; if it were seeded > 0 the tier would
    # auto-publish on the gate's existing streak from the first task.
    from poindexter.services.seo.query_targets import QUERY_GRADUATION_SETTING
    from poindexter.services.settings_defaults import DEFAULTS

    assert DEFAULTS[QUERY_GRADUATION_SETTING] == "0"
    assert DEFAULTS["seo.query_targets.enabled"] == "false"


def test_graduation_setting_reaches_the_gate_from_task_metadata():
    # The seam the mechanism rests on, derived from the real graph and the
    # real atom contracts rather than restated: task_metadata keys reach the
    # run's state only when the active graph consumes them before producing
    # them. If approval_gate stops declaring graduation_setting as an input,
    # the override silently stops arriving and query-targeted refreshes go
    # back to auto-publishing.
    from poindexter.services.atom_registry import get_atom_meta
    from poindexter.services.content_router_service import _graph_hydration_keys
    from poindexter.services.seo_refresh_spec import SEO_REFRESH_GRAPH_DEF

    keys = _graph_hydration_keys(SEO_REFRESH_GRAPH_DEF, get_atom_meta)
    assert "graduation_setting" in keys
    assert "post_id" in keys


def test_queued_finding_names_the_query_and_counts_it(monkeypatch):
    res, _, findings, _ = _run_with_candidates(monkeypatch, [_PAGE_ROW, _QUERY_ROW])
    body = findings[0]["body"]
    assert 'for the search "128k context window"' in body
    assert "**a-post** —" in body  # the page-level line names no search
    assert res.metrics == {"queued": 2, "queued_query_targeted": 1}


def test_query_floor_and_cooldown_settings_reach_the_query(monkeypatch):
    _, _, _, seen = _run_with_candidates(
        monkeypatch,
        [],
        {
            "seo.query_targets.min_impressions": 20,
            "seo.refresh.outcome_measure_after_days": 21,
            "seo.query_targets.post_cooldown_days": 30,
        },
    )
    assert seen[-1] == (3, 100, 20, 21, 30)


def test_candidate_sql_carries_the_three_post_level_guards():
    # The guards live in SQL, so a fake pool cannot exercise them; the real
    # behaviour is covered in tests/integration_db/test_seo_query_targets_sql.py.
    # This only pins that nobody deletes one while editing the statement.
    from poindexter.services.jobs.enqueue_seo_refreshes import _SELECT_CANDIDATES_SQL

    sql = " ".join(_SELECT_CANDIDATES_SQL.split())
    assert "CASE WHEN o.target_query <> '' THEN $3::int ELSE $2::int END" in sql
    assert "PARTITION BY o.post_id" in sql and "rank_in_post = 1" in sql
    assert "r.refreshed_at > NOW() - ($4::int * INTERVAL '1 day')" in sql
    assert "r.refreshed_at > NOW() - ($5::int * INTERVAL '1 day')" in sql
