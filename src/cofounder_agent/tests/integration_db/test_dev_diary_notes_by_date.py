"""``poindexter dev-diary notes --date`` works against a real driver.

It passed the date as text, which asyncpg refuses, so the option always crashed.
"""

from __future__ import annotations

import uuid
from datetime import date
from unittest.mock import AsyncMock, patch

import pytest

pytestmark = [pytest.mark.integration_db, pytest.mark.asyncio(loop_scope="session")]


async def test_notes_for_one_day(test_pool, capsys):
    from poindexter.cli import dev_diary

    niche = f"t-{uuid.uuid4()}"
    await test_pool.executemany(
        "INSERT INTO operator_notes (niche_slug, note, note_date, created_by) VALUES ($1, $2, $3, 'test')",
        [(niche, "that day", date(2026, 12, 29)), (niche, "another day", date(2026, 12, 28))],
    )
    try:
        with (
            patch.object(dev_diary, "_open_pool", AsyncMock(return_value=test_pool)),
            patch.object(dev_diary, "close_cli_pool", AsyncMock()),
        ):
            await dev_diary._run_notes(date(2026, 12, 29), 10, niche, False)
        out = capsys.readouterr().out
        assert "that day" in out and "another day" not in out
    finally:
        await test_pool.execute("DELETE FROM operator_notes WHERE niche_slug = $1", niche)
