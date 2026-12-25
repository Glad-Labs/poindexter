"""integration_db: board panels return what the pipeline writes.

``grafana_panels_lint`` only proves a query parses. "Render success rate" parsed
for months while counting ``status = 'success'``, a status ``atom_runs`` never
holds, and so read 0%. These run the shipped SQL over rows in the shape the
pipeline's own code produces.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from poindexter.modules.content.atoms._qa_rail_common import reviewer_to_dict
from poindexter.modules.content.multi_model_qa import ReviewerResult
from poindexter.services.atom_runs import _status_of

pytestmark = [
    pytest.mark.integration_db,
    pytest.mark.asyncio(loop_scope="session"),
]


def _panel_sql(panel_id: int, board_file: str = "pipeline-merged.json") -> str:
    root = next(p for p in Path(__file__).resolve().parents if (p / "infrastructure" / "grafana").is_dir())
    board = json.loads((root / "infrastructure/grafana/dashboards" / board_file).read_text())

    def walk(panels):
        for p in panels:
            yield p
            yield from walk(p.get("panels", []))

    sql = next(p for p in walk(board["panels"]) if p["id"] == panel_id)["targets"][0]["rawSql"]
    for column in ("a.timestamp", "t.created_at", "created_at", "rejected_at", "finished_at", "timestamp"):
        sql = sql.replace(f"$__timeFilter({column})", f"{column} > now() - interval '1 hour'")
    return sql


async def _run(conn, atom: str, latency_ms: int, *, ok: bool = True) -> None:
    status = _status_of(SimpleNamespace(skipped=False, halted=False, ok=ok))
    await conn.execute(
        "INSERT INTO atom_runs (run_id, seq, atom, node_id, latency_ms, status, created_at) "
        "VALUES ('itest-board', $3, $1, $2, $3, $4, now())",
        atom, atom.rsplit(".", 1)[1], latency_ms, status,
    )


async def test_render_success_counts_the_status_the_pipeline_writes(test_txn):
    await test_txn.execute("DELETE FROM atom_runs")
    for latency, ok in ((1000, True), (2000, True), (3000, True), (4000, False)):
        await _run(test_txn, "media.render_short_video", latency, ok=ok)
    assert float(await test_txn.fetchval(_panel_sql(64))) == 75.0
    assert await test_txn.fetchval(_panel_sql(65)) == 1


async def test_spend_against_the_api_cap_leaves_electricity_out(test_txn):
    await test_txn.execute("DELETE FROM cost_logs")
    await test_txn.execute(
        "INSERT INTO app_settings (key, value) VALUES ('daily_spend_limit_usd', '2.0') "
        "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value"
    )
    for cost_type, cost in (("inference", 0.5), ("electricity_idle", 1.0), ("electricity_active", 0.3)):
        await test_txn.execute(
            "INSERT INTO cost_logs (phase, model, provider, cost_type, cost_usd, created_at) "
            "VALUES ('itest', 'itest', 'itest', $1, $2, now())", cost_type, cost,
        )
    assert await test_txn.fetchval(_panel_sql(16, "mission-control.json")) == 25.0


async def test_slowest_steps_are_listed_first_in_seconds(test_txn):
    await test_txn.execute("DELETE FROM atom_runs")
    await _run(test_txn, "content.normalize_draft", 200)
    await _run(test_txn, "content.generate_draft", 90_000)
    await _run(test_txn, "content.generate_draft", 90_001, ok=False)
    rows = [dict(r) for r in await test_txn.fetch(_panel_sql(125))]
    assert [(r["Step"], r["Runs"], r["Errors"]) for r in rows] == [
        ("content.generate_draft", 2, 1), ("content.normalize_draft", 1, 0),
    ]
    assert rows[0]["p95"] == pytest.approx(90, abs=0.1)


async def test_fact_check_rules_are_summed_over_every_pass(test_txn):
    await test_txn.execute("DELETE FROM audit_log WHERE event_type = 'qa_pass_completed'")
    validator = ReviewerResult(
        reviewer="programmatic_validator", approved=True, score=85.0, feedback="", provider="programmatic",
        rules_fired={"filler_phrase": 2, "unlinked_citation": 1},
    )
    other = ReviewerResult(reviewer="ollama_critic", approved=True, score=90.0, feedback="", provider="ollama")
    for task in ("t-1", "t-1", "t-2"):
        await test_txn.execute(
            "INSERT INTO audit_log (event_type, source, task_id, details, severity) "
            "VALUES ('qa_pass_completed', 'itest', $1, $2::jsonb, 'info')",
            task, json.dumps({"reviews": [reviewer_to_dict(validator), reviewer_to_dict(other)]}),
        )
    rows = [(r["Rule"], r["Times"], r["Tasks"]) for r in await test_txn.fetch(_panel_sql(31))]
    assert rows == [("filler_phrase", 6, 2), ("unlinked_citation", 3, 2)]


async def _article(conn, task_id: str, status: str, *, score: int, error: str = "", kind: str = "blog_post") -> None:
    await conn.execute(
        "INSERT INTO pipeline_tasks (task_id, task_type, topic, status, error_message, created_at, updated_at) "
        "VALUES ($1, $2, $1, $3, $4, now(), now())", task_id, kind, status, error,
    )
    await conn.execute(
        "INSERT INTO pipeline_versions (task_id, version, title, quality_score) VALUES ($1, 1, $1, $2)",
        task_id, score,
    )


async def _reject_event(conn, task_id: str, kind: str, gate: str, feedback: str) -> None:
    await conn.execute(
        "INSERT INTO pipeline_gate_history (task_id, event_kind, gate_name, feedback) VALUES ($1, $2, $3, $4)",
        task_id, kind, gate, feedback,
    )


async def _seed_articles(conn) -> None:
    """One article per way the pipeline ends one, plus a run that is no article."""
    await conn.execute("DELETE FROM pipeline_tasks")
    await _article(conn, "itest-kept", "published", score=90)
    await _article(conn, "itest-operator", "rejected_final", score=88, error="Rejected (rejected_final): Too thin")
    await _reject_event(conn, "itest-operator", "rejected_final", "final_approval", "Too thin")
    await _article(conn, "itest-curator", "rejected", score=60)
    await _reject_event(conn, "itest-curator", "rejected", "auto_curator", "Quality score 60.0 below threshold 75.0")
    await _article(conn, "itest-short", "completed", score=70, kind="news_short")


async def test_a_final_rejection_counts_as_a_rejection(test_txn):
    """Operator rejections are ``rejected_final``. Counting only ``rejected``
    left most rejected articles off every rejection panel."""
    await _seed_articles(test_txn)
    assert await test_txn.fetchval(_panel_sql(5)) == 2
    assert float(await test_txn.fetchval(_panel_sql(29))) == 66.7
    rows = {r["Title"]: (r["By"], r["Reason"]) for r in await test_txn.fetch(_panel_sql(33))}
    assert rows == {
        "itest-operator": ("operator", "Too thin"),
        "itest-curator": ("auto-curator (low score)", "Quality score 60.0 below threshold 75.0"),
    }


@pytest.mark.parametrize(("panel", "board", "writer_col", "count_col"), [
    (34, "pipeline-merged.json", "Writer", "Articles"),
    (20, "cost-analytics.json", "writer", "articles"),
])
async def test_the_writer_is_the_model_that_drafted(test_txn, panel, board, writer_col, count_col):
    """Judges, caption and image calls share the article's task_id; an article
    is one row for its drafting model however many calls it took."""
    await _seed_articles(test_txn)
    await test_txn.execute("DELETE FROM cost_logs")
    for phase, model in (
        ("draft_generation", "ollama/writer:1b"), ("draft_generation", "ollama/writer:1b"),
        ("two_pass_revise", "ollama/variant:7b"), ("qa_ragas_judge", "ollama/judge:30b"),
    ):
        await test_txn.execute(
            "INSERT INTO cost_logs (task_id, phase, model, provider, cost_type, cost_usd, success, created_at) "
            "VALUES ('itest-kept', $1, $2, 'litellm', 'inference', 0, true, now())", phase, model,
        )
    rows = {r[writer_col]: r[count_col] for r in await test_txn.fetch(_panel_sql(panel, board))}
    rows.pop("(no draft call logged)", None)
    assert rows == {"writer:1b": 1}


async def test_daily_spend_separates_cloud_from_power(test_txn):
    await test_txn.execute("DELETE FROM cost_logs")
    for cost_type, cost in (("inference", 0.5), ("electricity_idle", 1.0), ("electricity_active", 0.25)):
        await test_txn.execute(
            "INSERT INTO cost_logs (phase, model, provider, cost_type, cost_usd, created_at) "
            "VALUES ('itest', 'itest', 'itest', $1, $2, now())", cost_type, cost,
        )
    row = await test_txn.fetchrow(_panel_sql(1, "cost-analytics.json"))
    assert (float(row["cloud API"]), float(row["electricity"])) == (0.5, 1.25)


async def test_a_draft_kept_for_review_is_not_a_discard(test_txn):
    """QA writes the flag just before its own result, for the same task."""
    await test_txn.execute("DELETE FROM audit_log")
    for task in ("itest-flagged", "itest-discarded"):
        await test_txn.execute(
            "INSERT INTO audit_log (event_type, source, task_id, details, severity, timestamp) "
            "VALUES ('qa_pass_completed', 'itest', $1, '{\"approved\": false, \"terminal\": true}', 'info', now())", task,
        )
    await test_txn.execute(
        "INSERT INTO audit_log (event_type, source, task_id, details, severity, timestamp) "
        "VALUES ('qa_flagged_surfaced', 'itest', 'itest-flagged', '{}', 'info', now() - interval '2 seconds')"
    )
    assert await test_txn.fetchval(_panel_sql(21, "system-health-merged.json")) == 1
    series: dict[str, int] = {}
    for r in await test_txn.fetch(_panel_sql(19, "qa-rails.json")):
        series[r["metric"]] = series.get(r["metric"], 0) + r["value"]
    assert series == {"discarded (hard reject)": 1, "flagged (kept for review)": 1}
