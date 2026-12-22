"""Query-level SEO opportunities: which search a post's refresh is aimed at.

``select_query_targets`` is pure, so every rule is exercised here on rows
shaped like the live table's. The numbers in the fixtures are the ones measured
on 2026-12-22 (90 days of Search Console, web search), junk included, because
the junk is what the filters are for. The SQL itself runs against real Postgres
in ``tests/integration_db/test_seo_query_targets_sql.py``.
"""

from __future__ import annotations

import pytest

from poindexter.services.seo import query_targets as qt
from poindexter.services.seo.striking_distance import DEFAULT_THRESHOLDS

CFG = qt.QueryTargetConfig()  # 90 d, 50 impressions, position <= 20
BRAND = ("glad labs", "gladlabs.io")


def _row(post, query, impressions, position, clicks=0, slug=None):
    return {
        "post_id": post,
        "slug": slug or f"slug-{post}",
        "query": query,
        "impressions": impressions,
        "clicks": clicks,
        "position": position,
    }


def _select(rows, cfg=CFG):
    return qt.select_query_targets(
        rows, dict(DEFAULT_THRESHOLDS), cfg, brand_tokens=BRAND
    )


def test_page_one_query_with_no_clicks_becomes_the_posts_target():
    out = _select([_row("p1", "128k context window", 302, 7.2)])
    assert len(out) == 1
    t = out[0]
    assert t["target_query"] == "128k context window"
    assert t["tier"] == "page1_push"
    assert t["impressions"] == 302 and t["ctr"] == 0.0
    # 302 impressions x the 5% target CTR, none of it earned yet.
    assert t["gap_score"] == pytest.approx(15.1)


def test_one_target_per_post_and_it_is_the_one_with_most_clicks_left():
    # A post has one title. Five real queries land on the context-window post;
    # only the largest is written.
    rows = [
        _row("p1", "128k context", 183, 6.6),
        _row("p1", "128k context window", 302, 7.2),
        _row("p1", "128k tokens to words", 82, 6.5),
        _row("p2", "how indie hackers actually make money", 224, 3.5),
    ]
    out = _select(rows)
    assert [(t["post_id"], t["target_query"]) for t in out] == [
        ("p1", "128k context window"),
        ("p2", "how indie hackers actually make money"),
    ]


@pytest.mark.parametrize(
    "query",
    [
        "8000-6400",  # a calculator sum Google showed the DDR5 post for
        "zhanymkanov/fastapi-best-practices",  # a repo path
        "hugging_face_hub_token site:dev.to",  # a search operator
        "glad labs blog",  # brand navigation
    ],
)
def test_junk_queries_never_become_a_title(query):
    assert _select([_row("p1", query, 500, 5.0)]) == []


def test_a_post_whose_every_query_is_junk_gets_no_row():
    rows = [
        _row("p1", "8000-6400", 131, 6.1),
        _row("p1", "6400/8000", 59, 6.3),
        _row("p1", "8000+6400", 29, 5.2),
    ]
    assert _select(rows) == []


def test_machine_permutation_cluster_is_dropped():
    words = ["cadquery", "official", "documentation", "parametric", "cad"]
    variants = [" ".join(words[i:] + words[:i]) for i in range(5)]
    rows = [_row("p1", v, 400, 6.0) for v in variants]
    rows.append(_row("p1", "cadquery tutorial", 60, 6.0))
    out = _select(rows)
    assert [t["target_query"] for t in out] == ["cadquery tutorial"]


def test_position_cap_excludes_ranking_problems():
    # "best gpu for llm": 65 impressions at position 36. Zero clicks, so the
    # page-level classifier would call it low_ctr, but nobody reaches result
    # 36 to read a better title.
    assert _select([_row("p1", "best gpu for llm", 65, 36.1)]) == []
    assert _select([_row("p1", "best gpu for llm", 65, 20.0)]) != []


def test_query_floor_replaces_the_page_sized_floors():
    # 60 impressions is under every page-level floor (100) and over the query
    # floor (50). Without the override no single query would ever qualify.
    assert _select([_row("p1", "fastapi best practices", 60, 9.3)]) != []
    assert _select([_row("p1", "fastapi best practices", 49, 9.3)]) == []
    strict = qt.QueryTargetConfig(min_impressions=100)
    assert _select([_row("p1", "fastapi best practices", 60, 9.3)], strict) == []


def test_a_query_already_earning_clicks_at_a_good_position_is_left_alone():
    # Position 2 with a 12% CTR: outside the push band and far over the
    # low-CTR ceiling. The title is working.
    assert _select([_row("p1", "5090 local llm", 200, 2.0, clicks=24)]) == []


def test_rows_without_a_position_are_skipped_not_scored_as_zero():
    assert _select([_row("p1", "128k context window", 302, None)]) == []


def test_results_are_ordered_by_gap_score():
    rows = [
        _row("p1", "128k context window", 302, 7.2),
        _row("p2", "fastapi best practices", 9001, 9.3, clicks=1),
    ]
    assert [t["post_id"] for t in _select(rows)] == ["p2", "p1"]


# --------------------------------------------------------------------------
# Config + the statements' fixed points
# --------------------------------------------------------------------------


class _SC:
    def __init__(self, vals):
        self._v = vals

    def get_float(self, key, default):
        return self._v.get(key, default)


def test_config_defaults_match_the_seeded_settings():
    # Two homes for one number drift. The dataclass defaults are what a job
    # uses with no site_config; DEFAULTS is what every install is seeded with.
    from poindexter.services.settings_defaults import DEFAULTS

    d = qt.QueryTargetConfig()
    assert DEFAULTS["seo.query_targets.window_days"] == str(d.window_days)
    assert DEFAULTS["seo.query_targets.min_impressions"] == str(int(d.min_impressions))
    assert DEFAULTS["seo.query_targets.max_position"] == str(int(d.max_position))
    assert DEFAULTS["seo.query_targets.permutation_min_variants"] == str(
        d.permutation_min_variants
    )
    assert qt.query_target_config(None) == d


def test_config_reads_every_setting():
    cfg = qt.query_target_config(
        _SC(
            {
                "seo.query_targets.window_days": 30,
                "seo.query_targets.min_impressions": 20,
                "seo.query_targets.max_position": 12,
                "seo.query_targets.permutation_min_variants": 3,
            }
        )
    )
    assert cfg == qt.QueryTargetConfig(30, 20.0, 12.0, 3)


def test_metrics_sql_is_web_search_over_published_posts():
    sql = " ".join(qt._QUERY_METRICS_SQL.split())
    assert "COALESCE(em.dimensions->>'search_type', 'web') = 'web'" in sql
    assert "JOIN posts p ON p.slug = d.slug AND p.status = 'published'" in sql
    # Impression-weighted, so one impression at position 90 cannot outvote 300 at 6.
    assert "SUM(d.position * d.impressions)" in sql


def test_prune_touches_only_open_query_rows():
    sql = " ".join(qt._PRUNE_STALE_OPEN_SQL.split())
    assert "o.target_query <> ''" in sql
    assert "o.status = 'open'" in sql


class _Conn:
    def __init__(self, rows=None, execute_result="DELETE 2"):
        self.rows = rows or []
        self.execute_result = execute_result
        self.calls = []

    async def fetch(self, sql, *args):
        self.calls.append(("fetch", args))
        return self.rows

    async def execute(self, sql, *args):
        self.calls.append(("execute", args))
        return self.execute_result

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False


class _Pool:
    def __init__(self, conn):
        self.conn = conn

    def acquire(self):
        return self.conn


async def test_analyze_reports_how_many_rows_it_read():
    conn = _Conn(rows=[_row("p1", "128k context window", 302, 7.2), _row("p1", "8000-6400", 131, 6.1)])
    targets, scanned = await qt.analyze_query_targets(
        _Pool(conn), dict(DEFAULT_THRESHOLDS), CFG, brand_tokens=BRAND
    )
    assert scanned == 2 and len(targets) == 1
    # window, floor, then no "since" and no single-(post, query) restriction.
    assert conn.calls[0][1] == (90, 50.0, None, None, None)


async def test_prune_passes_the_kept_keys_and_returns_the_count():
    conn = _Conn(execute_result="DELETE 2")
    n = await qt.prune_stale_open_targets(
        _Pool(conn),
        [{"post_id": "p1", "target_query": "a"}, {"post_id": "p2", "target_query": "b"}],
    )
    assert n == 2
    assert conn.calls[0][1] == (["p1", "p2"], ["a", "b"])


async def test_measure_since_is_none_when_the_query_was_never_shown_again():
    assert await qt.measure_query_since(_Conn(rows=[]), slug="s", query="q", since=None) is None
    zero = _Conn(rows=[_row("p1", "q", 0, None)])
    assert await qt.measure_query_since(zero, slug="s", query="q", since=None) is None


async def test_measure_since_restricts_to_one_post_and_query():
    import datetime

    conn = _Conn(rows=[_row("p1", "q", 200, 5.5, clicks=6)])
    since = datetime.date(2026, 12, 1)
    m = await qt.measure_query_since(conn, slug="s", query="q", since=since)
    assert m == {"impressions": 200, "clicks": 6, "ctr": 0.03, "position": 5.5}
    assert conn.calls[0][1][2:] == (since, "s", "q")


async def test_upsert_writes_the_query_and_page_rows_through_one_statement():
    # The status latch (never reopen a queued/refreshed/dismissed row) lives in
    # that one statement. A second copy for query rows is how it would drift.
    from poindexter.services.seo.striking_distance import upsert_opportunities

    conn = _Conn()
    base = {"post_id": "p1", "slug": "s", "tier": "page1_push", "position": 7.2,
            "impressions": 302, "ctr": 0.0, "gap_score": 15.1}
    written = await upsert_opportunities(
        _Pool(conn), [base, {**base, "target_query": "128k context window"}]
    )
    assert written == 2
    assert conn.calls[0][1][-1] == ""  # page-level row
    assert conn.calls[1][1][-1] == "128k context window"
