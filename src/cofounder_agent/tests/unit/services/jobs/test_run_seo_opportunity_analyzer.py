"""Unit tests for the SEO opportunity analyzer job wiring (no DB)."""

from __future__ import annotations

from poindexter.services.jobs.run_seo_opportunity_analyzer import (
    RunSeoOpportunityAnalyzerJob,
    _thresholds,
)


def test_job_has_required_attrs():
    job = RunSeoOpportunityAnalyzerJob()
    assert job.name == "run_seo_opportunity_analyzer"
    assert isinstance(job.schedule, str) and job.schedule
    assert job.idempotent is True


def test_job_registered_in_core_samples():
    # get_core_samples() instantiates every registered core-sample plugin, so
    # this also proves the job class imports and constructs cleanly.
    from poindexter.plugins.registry import get_core_samples

    jobs = get_core_samples().get("jobs", [])
    assert any(
        getattr(j, "name", None) == "run_seo_opportunity_analyzer" for j in jobs
    )


def test_thresholds_default_when_no_site_config():
    th = _thresholds(None)
    assert th["striking_position_max"] == 20.0
    assert th["push_position_max"] == 10.0
    assert th["striking_min_impressions"] == 100.0


def test_striking_min_impressions_maps_from_setting():
    class _SC:
        def get_float(self, key, default):
            return {"seo.striking_distance.min_impressions": 250.0}.get(key, default)

    th = _thresholds(_SC())
    assert th["striking_min_impressions"] == 250.0


def test_thresholds_from_site_config_override_one_key():
    class _SC:
        def get_float(self, key, default):
            return {"seo.striking_distance.position_max": 18.0}.get(key, default)

    th = _thresholds(_SC())
    assert th["striking_position_max"] == 18.0  # overridden
    assert th["push_position_max"] == 10.0  # falls back to default


# --------------------------------------------------------------------------
# The query-level pass
# --------------------------------------------------------------------------


class _QSC:
    def __init__(self, vals):
        self._v = vals

    def get(self, key, default=None):
        return self._v.get(key, default)

    def get_bool(self, key, default):
        return self._v.get(key, default)

    def get_float(self, key, default):
        return self._v.get(key, default)


def _run_job(monkeypatch, settings, *, query_side_effect=None):
    import asyncio

    from poindexter.services.jobs import run_seo_opportunity_analyzer as mod

    calls = {"query": 0, "upserts": [], "pruned": []}

    async def _analyze(pool, thresholds):
        return []

    async def _upsert(pool, opportunities):
        calls["upserts"].append(list(opportunities))
        return len(opportunities)

    async def _analyze_queries(pool, thresholds, cfg, *, brand_tokens=()):
        calls["query"] += 1
        if query_side_effect is not None:
            raise query_side_effect
        return (
            [{"post_id": "p1", "slug": "s", "target_query": "128k context window"}],
            14,
        )

    async def _prune(pool, targets):
        calls["pruned"].append(list(targets))
        return 2

    monkeypatch.setattr(mod, "analyze", _analyze)
    monkeypatch.setattr(mod, "upsert_opportunities", _upsert)
    monkeypatch.setattr(mod, "analyze_query_targets", _analyze_queries)
    monkeypatch.setattr(mod, "prune_stale_open_targets", _prune)
    res = asyncio.run(
        mod.RunSeoOpportunityAnalyzerJob().run(
            pool=object(), config={"_site_config": _QSC(settings)}
        )
    )
    return res, calls


def test_query_pass_is_off_unless_switched_on(monkeypatch):
    res, calls = _run_job(monkeypatch, {})
    assert res.ok is True
    assert calls["query"] == 0 and calls["pruned"] == []
    assert "query" not in res.detail


def test_query_pass_writes_targets_prunes_and_reports_rows_scanned(monkeypatch):
    res, calls = _run_job(monkeypatch, {"seo.query_targets.enabled": True})
    assert res.ok is True
    assert calls["query"] == 1
    # The targets go through the same upsert as the page-level rows.
    assert calls["upserts"][-1][0]["target_query"] == "128k context window"
    assert calls["pruned"][0][0]["target_query"] == "128k context window"
    assert res.metrics["query_rows_scanned"] == 14
    assert res.metrics["query_targets"] == 1
    assert res.metrics["query_targets_pruned"] == 2
    assert res.changes_made == 1
    assert "1 query target(s) from 14 (post, query) rows" in res.detail


def test_query_pass_failure_leaves_the_page_level_result_standing(monkeypatch):
    res, _ = _run_job(
        monkeypatch,
        {"seo.query_targets.enabled": True},
        query_side_effect=RuntimeError("external_metrics gone"),
    )
    assert res.ok is True
    assert res.metrics == {"query_pass_failed": 1}
    assert "query pass failed" in res.detail
