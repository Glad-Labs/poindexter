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
    for column in ("a.timestamp", "created_at"):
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
