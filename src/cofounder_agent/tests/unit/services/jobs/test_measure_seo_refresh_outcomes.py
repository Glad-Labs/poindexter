"""Unit tests for the seo_refresh outcome-measurement job (no DB — fake pool)."""

from __future__ import annotations

import pytest


def test_job_has_required_attrs():
    from poindexter.services.jobs.measure_seo_refresh_outcomes import MeasureSeoRefreshOutcomesJob

    job = MeasureSeoRefreshOutcomesJob()
    assert job.name == "measure_seo_refresh_outcomes"
    assert isinstance(job.schedule, str) and job.schedule


def test_job_registered_in_core_samples():
    from poindexter.plugins.registry import get_core_samples

    jobs = get_core_samples().get("jobs", [])
    assert any(
        getattr(j, "name", None) == "measure_seo_refresh_outcomes" for j in jobs
    )


class _SC:
    def __init__(self, vals):
        self._v = vals

    def get_float(self, key, default):
        return self._v.get(key, default)


def _due_row(query):
    import datetime

    return {
        "opportunity_id": "opp-q",
        "post_id": "post-1",
        "slug": "context-windows",
        "target_query": query,
        "baseline_position": 7.2,
        "baseline_ctr": 0.0,
        "refreshed_at": datetime.datetime(2026, 12, 1, 9, 30, tzinfo=datetime.UTC),
    }


def _measure_job(
    monkeypatch, *, since_result, query="128k context window", newest="2026-12-20"
):
    """Run the job over one due row; returns (result, writes, findings, calls)."""
    import asyncio
    import datetime

    from poindexter.services.jobs import measure_seo_refresh_outcomes as mod

    writes, findings, calls = [], [], []

    class _Conn:
        async def fetch(self, sql, *args):
            return [_due_row(query)]

        async def fetchval(self, sql, *args):
            return datetime.date.fromisoformat(newest) if newest else None

        async def execute(self, sql, *args):
            if "UPDATE seo_opportunities" in sql:
                writes.append(args)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

    class _Pool:
        def acquire(self):
            return _Conn()

    async def _since(conn, *, slug, query, since):
        calls.append((slug, query, since))
        return since_result

    async def _page_since(conn, *, slug, since):
        calls.append((slug, None, since))
        return since_result

    monkeypatch.setattr(mod, "measure_query_since", _since)
    monkeypatch.setattr(mod, "measure_page_since", _page_since)
    monkeypatch.setattr(mod, "emit_finding", lambda **k: findings.append(k))
    res = asyncio.run(
        mod.MeasureSeoRefreshOutcomesJob().run(pool=_Pool(), config={"_site_config": _SC({})})
    )
    return res, writes, findings, calls


def test_query_row_is_measured_against_its_own_query(monkeypatch):
    # Its baseline is ONE search's position and CTR. The page snapshot is every
    # search the post is shown for, so comparing the two would report a
    # "regression" that is only the difference between a part and the whole.
    import datetime

    res, writes, findings, calls = _measure_job(
        monkeypatch,
        since_result={"impressions": 200, "clicks": 6, "ctr": 0.03, "position": 5.5},
    )
    assert calls == [
        ("context-windows", "128k context window", datetime.date(2026, 12, 1))
    ]
    assert writes[0][1] == 5.5
    assert abs(writes[0][2] - 0.03) < 1e-9
    assert res.changes_made == 1
    body = findings[0]["body"]
    assert 'for the search "128k context window"' in body
    assert "7.20->5.50 (improved)" in body


def test_query_row_with_no_impressions_since_is_recorded_as_unknown(monkeypatch):
    # No impressions since the refresh is "nothing to measure". Writing 0 would
    # read on the dashboard as the post jumping to position 0 with a 0% CTR.
    res, writes, findings, _ = _measure_job(monkeypatch, since_result=None)
    assert writes[0][1] is None
    assert writes[0][2] is None
    assert res.changes_made == 1  # stamped measured, so it is not re-read daily
    assert "no impressions since the refresh" in findings[0]["body"]
    assert "improved" not in findings[0]["body"]


def test_page_row_is_measured_on_the_days_after_the_refresh(monkeypatch):
    import datetime

    res, writes, findings, calls = _measure_job(
        monkeypatch,
        query="",
        since_result={"impressions": 1000, "clicks": 30, "ctr": 0.03, "position": 5.0},
    )
    assert calls == [("context-windows", None, datetime.date(2026, 12, 1))]
    assert writes[0][1:] == (5.0, 0.03)
    # 'warn' severity is required for findings_alert_router to route it to
    # the findings.seo_refresh_outcome.delivery='discord' channel.
    assert (findings[0]["kind"], findings[0]["severity"]) == ("seo_refresh_outcome", "warn")


@pytest.mark.parametrize("newest", [None, "2026-11-20", "2026-12-01"])
@pytest.mark.parametrize("query", ["", "128k context window"])
def test_a_search_feed_that_is_behind_leaves_the_row_for_later(monkeypatch, newest, query):
    # The tap was down for seven weeks in November 2026. Measuring then records
    # "never shown in search" for good, because a measured row is not re-read.
    res, writes, findings, calls = _measure_job(
        monkeypatch, since_result=None, query=query, newest=newest
    )
    assert res.ok is True
    assert (writes, findings, calls, res.changes_made) == ([], [], [], 0)
