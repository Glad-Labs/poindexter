"""``probe_topic_quality`` against real tables.

Its unit tests feed it canned rows, which is how it went wrong unseen: it
counted ``status = 'rejected'`` while most rejections were stored as
``rejected_final``, and looked for causes in audit events nothing writes.
"""

from __future__ import annotations

import pytest

from poindexter.brain import health_probes as hp

pytestmark = [
    pytest.mark.integration_db,
    pytest.mark.asyncio(loop_scope="session"),
]


async def _task(conn, task_id: str, status: str, *events: tuple[str, str], task_type: str = "blog_post"):
    await conn.execute(
        "INSERT INTO pipeline_tasks (task_id, task_type, topic, status) VALUES ($1, $2, 'T', $3)",
        task_id, task_type, status,
    )
    for gate_name, event_kind in events:
        await conn.execute(
            "INSERT INTO pipeline_gate_history (task_id, gate_name, event_kind) VALUES ($1, $2, $3)",
            task_id, gate_name, event_kind,
        )


async def test_counts_both_rejected_statuses_and_names_the_gate(test_txn):
    await test_txn.execute("DELETE FROM pipeline_tasks")
    await _task(test_txn, "tq-1", "published")
    await _task(test_txn, "tq-2", "rejected", ("auto_curator", "rejected"))
    # Sent back once, then rejected for good: one rejection, not two.
    await _task(
        test_txn, "tq-3", "rejected_final",
        ("final_approval", "rejected_retry"), ("final_approval", "rejected_final"),
    )
    await _task(test_txn, "tq-4", "rejected_final", ("final_approval", "rejected_final"))
    await _task(test_txn, "tq-5", "rejected")
    # Neither is an article.
    await _task(test_txn, "tq-6", "completed", task_type="news_short")
    await _task(test_txn, "tq-7", "rejected", ("seo_refresh_gate", "rejected"), task_type="seo_refresh")

    result = await hp.probe_topic_quality(test_txn)

    assert (result["total_tasks"], result["rejected"]) == (5, 4)
    assert result["drivers"] == {"final_approval": 2, "auto_curator": 1, "unrecorded": 1}
    assert result["ok"] is False
    assert "4 of 5 articles rejected in 7 days (80%)" in result["detail"]
