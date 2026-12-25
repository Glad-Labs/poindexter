"""When a pgvector writer counts as quiet (alert and ``/memory`` page)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from poindexter.services.memory_freshness import (
    WriterRun,
    last_sign_of_life,
    load_writer_runs,
    stale_after_seconds,
)
from poindexter.services.taps import runner
from poindexter.services.taps.runner import RunSummary, TapStats

NOW = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)
SIX_HOURS = 21600


@pytest.mark.unit
class TestRule:
    def test_a_pass_that_found_nothing_new_is_a_sign_of_life(self):
        old_row = NOW - timedelta(days=3)
        assert last_sign_of_life(old_row, WriterRun(NOW, 3600)) == NOW
        assert last_sign_of_life(old_row, None) == old_row

    def test_a_row_newer_than_the_last_pass_wins(self):
        assert last_sign_of_life(NOW, WriterRun(NOW - timedelta(hours=1), 3600)) == NOW

    @pytest.mark.parametrize(("explicit", "run", "expected"), [
        (None, None, SIX_HOURS),
        (None, WriterRun(NOW, 3600), SIX_HOURS),
        (None, WriterRun(NOW, SIX_HOURS), 2 * SIX_HOURS),
        (600, WriterRun(NOW, SIX_HOURS), 600),
    ])
    def test_limit(self, explicit, run, expected):
        assert stale_after_seconds(explicit, SIX_HOURS, run) == expected

    @pytest.mark.asyncio
    async def test_unreadable_history_falls_back_to_row_age(self):
        db = SimpleNamespace(fetch=AsyncMock(side_effect=OSError("down")))
        assert await load_writer_runs(db) == {}


@pytest.mark.unit
def test_summary_names_each_writer_with_its_shortest_interval():
    summary = RunSummary(taps=[
        TapStats("posts", writers={"auto-embed"}, interval_s=7200),
        TapStats("audit", writers={"auto-embed"}, interval_s=3600),
        TapStats("github_issues", due=False, interval_s=SIX_HOURS),
    ])
    assert summary.writers_seen() == {"auto-embed": 3600}


@pytest.mark.unit
@pytest.mark.asyncio
async def test_run_tap_records_the_writer_of_an_unchanged_document(monkeypatch):
    """New and unchanged documents both count; one that failed to store does not."""
    async def extract(_pool, _config):
        for name in ("new", "same", "broken"):
            yield SimpleNamespace(
                text=name, writer=f"w-{name}", source_id=name, source_table="t", metadata={},
            )

    async def store(_mem, _pool, doc, **_kw):
        if doc.text == "broken":
            raise OSError("ollama down")
        return {"new": "embedded", "same": "skipped"}[doc.text]

    config = SimpleNamespace(enabled=True, interval_seconds=0, config={})
    monkeypatch.setattr(runner.PluginConfig, "load", AsyncMock(return_value=config))
    monkeypatch.setattr(runner, "_batch_existing_chunk0_hashes_for", AsyncMock(return_value={}))
    monkeypatch.setattr(runner, "_store_document", store)

    tap = SimpleNamespace(name="t", interval_seconds=900, extract=extract)
    stats = await runner.run_tap(tap, None, SimpleNamespace(embed_model="m"))

    assert (stats.writers, stats.interval_s) == ({"w-new", "w-same"}, 900)
