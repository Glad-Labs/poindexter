"""integration_db: the auto-embed history query, on real Postgres."""

from __future__ import annotations

import json

import pytest

from poindexter.services.memory_freshness import load_writer_runs

pytestmark = [
    pytest.mark.integration_db,
    pytest.mark.asyncio(loop_scope="session"),
]


async def _heartbeat(conn, age: str, details: dict) -> None:
    await conn.execute(
        "INSERT INTO audit_log (event_type, source, details, severity, timestamp) "
        "VALUES ('auto_embed_succeeded', 'auto-embed', $1::jsonb, 'info', now() - $2::text::interval)",
        json.dumps(details), age,
    )


async def test_latest_pass_per_writer(test_txn) -> None:
    # A row from before this change has no "writers" and must not break the read.
    await _heartbeat(test_txn, "1 minute", {"embedded": 3, "taps": 9})
    await _heartbeat(test_txn, "1 hour", {"writers": {"t-hourly": 3600}})
    await _heartbeat(test_txn, "5 hours", {"writers": {"t-hourly": 7200, "t-slow": 21600}})
    await _heartbeat(test_txn, "40 days", {"writers": {"t-gone": 3600}})

    runs = await load_writer_runs(test_txn)

    now = await test_txn.fetchval("SELECT now()")
    assert {w: (round((now - r.last_seen).total_seconds() / 3600), r.interval_s)
            for w, r in runs.items() if w.startswith("t-")} == {
        "t-hourly": (1, 3600), "t-slow": (5, 21600),
    }
