"""integration_db: the query-targeted SEO refresh statements, on real Postgres.

The unit tests drive the Python around these statements with a fake pool, which
cannot tell a correct window function from a wrong one. Everything here that
matters is SQL: an impression-weighted position, a join that decides whether a
query has a post at all, a per-post pick in the enqueue query, and a DELETE
that must never touch a row with history.

Every test inserts its own rows inside ``test_txn`` (rolled back at teardown)
under slugs unique to this file, and asserts only on those — the tier shares
one database per session and other tests commit published posts.
"""

from __future__ import annotations

import datetime
import json
import uuid

import pytest

from poindexter.modules.content.atoms.content_load_existing_post import _OPP_SQL
from poindexter.services.jobs.enqueue_seo_refreshes import _SELECT_CANDIDATES_SQL
from poindexter.services.seo import query_targets as qt
from poindexter.services.seo.striking_distance import upsert_opportunities

pytestmark = [
    pytest.mark.integration_db,
    pytest.mark.asyncio(loop_scope="session"),
]

TODAY = datetime.date.today()


class _TxnPool:
    """Lets pool-taking service functions run on the rolled-back test_txn."""

    def __init__(self, conn):
        self._conn = conn

    def acquire(self):
        return self

    async def __aenter__(self):
        return self._conn

    async def __aexit__(self, *a):
        return False


async def _post(conn, slug: str, status: str = "published") -> uuid.UUID:
    return await conn.fetchval(
        "INSERT INTO posts (slug, title, status) VALUES ($1, $2, $3) RETURNING id",
        slug,
        f"Title of {slug}",
        status,
    )


async def _gsc_day(conn, slug, query, *, days_ago, impressions, clicks=0,
                   position=5.0, search_type="web"):
    dims = json.dumps(
        {"query": query, "site_url": "sc-domain:example.test", "search_type": search_type}
    )
    day = TODAY - datetime.timedelta(days=days_ago)
    for name, value in (
        ("impressions", impressions),
        ("clicks", clicks),
        ("position", position),
        ("ctr", (clicks / impressions) if impressions else 0),
    ):
        await conn.execute(
            "INSERT INTO external_metrics (source, metric_name, metric_value, date, slug, dimensions) "
            "VALUES ('google_search_console', $1, $2, $3, $4, $5::jsonb)",
            name, value, day, slug, dims,
        )


def _mine(rows, prefix="qt-"):
    return [r for r in rows if r["slug"].startswith(prefix)]


async def _fetch_metrics(conn, *, window=90, floor=1, since=None, slug=None, query=None):
    return _mine(await conn.fetch(qt._QUERY_METRICS_SQL, window, floor, since, slug, query))


# --------------------------------------------------------------------------
# _QUERY_METRICS_SQL
# --------------------------------------------------------------------------


async def test_metrics_sum_the_window_and_weight_position_by_impressions(test_txn):
    await _post(test_txn, "qt-ctx")
    await _gsc_day(test_txn, "qt-ctx", "128k context window", days_ago=3,
                   impressions=300, position=6.0)
    await _gsc_day(test_txn, "qt-ctx", "128k context window", days_ago=5,
                   impressions=1, clicks=1, position=90.0)

    rows = await _fetch_metrics(test_txn)
    assert len(rows) == 1
    r = rows[0]
    assert int(r["impressions"]) == 301 and int(r["clicks"]) == 1
    # A plain average of the two days would say position 48.
    assert float(r["position"]) == pytest.approx((300 * 6.0 + 1 * 90.0) / 301)


async def test_metrics_leave_out_what_is_not_a_refresh_candidate(test_txn):
    await _post(test_txn, "qt-live")
    await _post(test_txn, "qt-draft", status="draft")
    await _gsc_day(test_txn, "qt-live", "kept query", days_ago=2, impressions=80)
    # Image search: a title does not win an image impression.
    await _gsc_day(test_txn, "qt-live", "image only", days_ago=2, impressions=80,
                   search_type="image")
    # Outside the 90-day window.
    await _gsc_day(test_txn, "qt-live", "old query", days_ago=120, impressions=80)
    # A page that is not a published post: nothing to retitle.
    await _gsc_day(test_txn, "qt-draft", "draft query", days_ago=2, impressions=80)
    await _gsc_day(test_txn, "qt-https://example.test/", "home page query",
                   days_ago=2, impressions=80)
    # Under the floor.
    await _gsc_day(test_txn, "qt-live", "thin query", days_ago=2, impressions=10)

    rows = await _fetch_metrics(test_txn, floor=50)
    assert [r["query"] for r in rows] == ["kept query"]


async def test_metrics_since_reads_only_the_days_after_a_refresh(test_txn):
    await _post(test_txn, "qt-since")
    await _gsc_day(test_txn, "qt-since", "q", days_ago=20, impressions=500, position=9.0)
    await _gsc_day(test_txn, "qt-since", "q", days_ago=2, impressions=40, clicks=4,
                   position=4.0)
    await _gsc_day(test_txn, "qt-since", "other", days_ago=2, impressions=99)

    refreshed = TODAY - datetime.timedelta(days=10)
    m = await qt.measure_query_since(test_txn, slug="qt-since", query="q", since=refreshed)
    assert m == {"impressions": 40, "clicks": 4, "ctr": 0.1, "position": 4.0}
    # Nothing after "yesterday" for this query: unknown, not a position of zero.
    assert await qt.measure_query_since(
        test_txn, slug="qt-since", query="q", since=TODAY - datetime.timedelta(days=1)
    ) is None


# --------------------------------------------------------------------------
# upsert + prune
# --------------------------------------------------------------------------


def _target(post_id, slug, query, gap=15.1, impressions=302):
    return {"post_id": post_id, "slug": slug, "target_query": query,
            "tier": "page1_push", "position": 7.2, "impressions": impressions,
            "ctr": 0.0, "gap_score": gap}


async def _rows_for(conn, post_id):
    return {
        r["target_query"]: r["status"]
        for r in await conn.fetch(
            "SELECT target_query, status FROM seo_opportunities WHERE post_id = $1", post_id
        )
    }


async def test_query_row_sits_beside_the_page_row_and_keeps_its_status(test_txn):
    pid = await _post(test_txn, "qt-upsert")
    pool = _TxnPool(test_txn)
    page = {k: v for k, v in _target(pid, "qt-upsert", "").items() if k != "target_query"}
    assert await upsert_opportunities(pool, [page, _target(pid, "qt-upsert", "128k context window")]) == 2
    assert await _rows_for(test_txn, pid) == {"": "open", "128k context window": "open"}

    await test_txn.execute(
        "UPDATE seo_opportunities SET status = 'refreshed' "
        "WHERE post_id = $1 AND target_query <> ''", pid,
    )
    # The next daily run must refresh the metrics and leave the status alone.
    await upsert_opportunities(pool, [_target(pid, "qt-upsert", "128k context window", gap=99.0)])
    row = await test_txn.fetchrow(
        "SELECT status, gap_score FROM seo_opportunities "
        "WHERE post_id = $1 AND target_query <> ''", pid,
    )
    assert row["status"] == "refreshed" and float(row["gap_score"]) == 99.0


async def test_prune_removes_only_open_query_rows_no_longer_selected(test_txn):
    pid = await _post(test_txn, "qt-prune")
    pool = _TxnPool(test_txn)
    page = {k: v for k, v in _target(pid, "qt-prune", "").items() if k != "target_query"}
    await upsert_opportunities(
        pool,
        [page] + [_target(pid, "qt-prune", q) for q in ("kept", "stale", "was refreshed", "was dismissed")],
    )
    await test_txn.execute(
        "UPDATE seo_opportunities SET status = 'refreshed' "
        "WHERE post_id = $1 AND target_query = 'was refreshed'", pid)
    await test_txn.execute(
        "UPDATE seo_opportunities SET status = 'dismissed' "
        "WHERE post_id = $1 AND target_query = 'was dismissed'", pid)

    await qt.prune_stale_open_targets(pool, [_target(pid, "qt-prune", "kept")])
    assert await _rows_for(test_txn, pid) == {
        "": "open",  # the page-level row is not a query row
        "kept": "open",
        "was refreshed": "refreshed",  # history stays
        "was dismissed": "dismissed",  # an operator's "no" stays
    }


# --------------------------------------------------------------------------
# enqueue candidates
# --------------------------------------------------------------------------


async def _opp(conn, post_id, slug, query, *, status="open", impressions=302,
               gap=15.1, tier="page1_push", refreshed_days_ago=None):
    refreshed_at = (
        None if refreshed_days_ago is None
        else datetime.datetime.now(datetime.UTC) - datetime.timedelta(days=refreshed_days_ago)
    )
    return await conn.fetchval(
        "INSERT INTO seo_opportunities (post_id, slug, target_query, tier, "
        "current_position, impressions, ctr, gap_score, status, refreshed_at) "
        "VALUES ($1, $2, $3, $4, 7.2, $5, 0, $6, $7, $8) RETURNING id",
        post_id, slug, query, tier, impressions, gap, status, refreshed_at,
    )


async def _candidates(conn, *, limit=50, page_floor=100, query_floor=50,
                      measure_days=14, cooldown_days=90):
    rows = await conn.fetch(
        _SELECT_CANDIDATES_SQL, limit, page_floor, query_floor, measure_days, cooldown_days
    )
    return {(r["slug"], r["target_query"]) for r in _mine(rows)}


async def test_query_row_uses_its_own_floor_and_wins_its_post(test_txn):
    pid = await _post(test_txn, "qt-enq")
    # 60 impressions: under the page floor (100), over the query floor (50).
    await _opp(test_txn, pid, "qt-enq", "128k context window", impressions=60, gap=3.0)
    # An open page-level row for the same post with a HIGHER gap score.
    await _opp(test_txn, pid, "qt-enq", "", impressions=400, gap=20.0)
    thin = await _post(test_txn, "qt-enq-thin")
    await _opp(test_txn, thin, "qt-enq-thin", "thin query", impressions=49)
    page_thin = await _post(test_txn, "qt-enq-page-thin")
    await _opp(test_txn, page_thin, "qt-enq-page-thin", "", impressions=60)

    # One task per post, and it is the one aimed at a real search.
    assert await _candidates(test_txn) == {("qt-enq", "128k context window")}


async def test_post_inside_a_measurement_window_is_not_refreshed_again(test_txn):
    recent = await _post(test_txn, "qt-recent")
    await _opp(test_txn, recent, "qt-recent", "", status="refreshed", refreshed_days_ago=5)
    await _opp(test_txn, recent, "qt-recent", "a query")
    settled = await _post(test_txn, "qt-settled")
    await _opp(test_txn, settled, "qt-settled", "", status="refreshed", refreshed_days_ago=40)
    await _opp(test_txn, settled, "qt-settled", "a query")

    assert await _candidates(test_txn) == {("qt-settled", "a query")}


async def test_query_cooldown_stops_a_drifting_top_query_retitling_a_post(test_txn):
    pid = await _post(test_txn, "qt-cool")
    await _opp(test_txn, pid, "qt-cool", "last month's query", status="refreshed",
               refreshed_days_ago=30)
    await _opp(test_txn, pid, "qt-cool", "this month's query")
    # The cooldown is about query rows: a page-level refresh 30 days ago does
    # not hold a post's first query-targeted one back.
    other = await _post(test_txn, "qt-cool-page")
    await _opp(test_txn, other, "qt-cool-page", "", status="refreshed", refreshed_days_ago=30)
    await _opp(test_txn, other, "qt-cool-page", "first query")

    assert await _candidates(test_txn) == {("qt-cool-page", "first query")}
    assert await _candidates(test_txn, cooldown_days=20) == {
        ("qt-cool", "this month's query"),
        ("qt-cool-page", "first query"),
    }


async def test_post_with_an_active_refresh_task_is_skipped(test_txn):
    pid = await _post(test_txn, "qt-active")
    await _opp(test_txn, pid, "qt-active", "a query")
    task_id = str(uuid.uuid4())
    await test_txn.execute(
        "INSERT INTO pipeline_tasks (task_id, task_type, topic, status, stage, template_slug) "
        "VALUES ($1, 'seo_refresh', 'qt-active', 'awaiting_gate', 'pending', 'seo_refresh')",
        task_id,
    )
    await test_txn.execute(
        "INSERT INTO pipeline_versions (task_id, version, stage_data) VALUES ($1, 1, $2::jsonb)",
        task_id, json.dumps({"task_metadata": {"post_id": str(pid)}}),
    )
    assert await _candidates(test_txn) == set()


# --------------------------------------------------------------------------
# content.load_existing_post picks the row the run is for
# --------------------------------------------------------------------------


async def test_entry_atom_reads_the_queued_row_not_the_highest_scoring_one(test_txn):
    pid = await _post(test_txn, "qt-load")
    await _opp(test_txn, pid, "qt-load", "", status="refreshed", gap=400.0)
    queued = await _opp(test_txn, pid, "qt-load", "128k context window",
                        status="queued", gap=15.1)

    row = await test_txn.fetchrow(_OPP_SQL, str(pid))
    assert row["id"] == queued
    assert row["target_query"] == "128k context window"

