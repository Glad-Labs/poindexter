"""Unit tests for ``services/integrations/handlers/tap_youtube_search_terms.py``.

Pins the request (one window, capped at YouTube's 25, ending before its
reporting lag), the rows the seeded config writes through the REAL
``external_metrics_writer``, the quiet zero without YouTube, and the loud
failures an operator has to fix.
"""

from __future__ import annotations

import datetime as dt
import importlib
import json
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from poindexter.services.integrations import registry
from poindexter.services.integrations.handlers import load_all
from poindexter.services.integrations.handlers import tap_youtube_search_terms as tap

_MIGRATION = importlib.import_module(
    "poindexter.services.migrations."
    "20261225_032459_add_the_youtube_search_terms_tap_so_the_search_terms_reach_the_board"
)


def _row(**config: Any) -> dict[str, Any]:
    return {
        "id": "row-1", "name": _MIGRATION.NAME, "record_handler": "external_metrics_writer",
        "config": json.dumps({**_MIGRATION.CONFIG, **config}), "state": "{}",
    }


def _pool() -> tuple[MagicMock, AsyncMock]:
    conn = AsyncMock()
    conn.execute = AsyncMock(return_value="OK")
    conn.fetchval = AsyncMock(return_value=None)
    pool = MagicMock()
    pool.acquire.return_value.__aenter__ = AsyncMock(return_value=conn)
    pool.acquire.return_value.__aexit__ = AsyncMock(return_value=False)
    return pool, conn


def _adapter(ready: bool = True):
    return patch.multiple(
        "poindexter.services.publish_adapters.youtube.YouTubePublishAdapter",
        _check_gating=AsyncMock(return_value=(ready, None if ready else "adapter disabled", {})),
        _build_credentials=MagicMock(return_value="creds"),
    )


@pytest.mark.asyncio
async def test_a_snapshot_lands_every_term_through_the_real_writer():
    load_all()
    pool, conn = _pool()
    with _adapter(), patch.object(tap, "_query_blocking", return_value=[["asml", 5, 1], ["cerebras", 3, 0]]) as query:
        out = await tap.youtube_search_terms(None, site_config=None, row=_row(), pool=pool)

    assert out == {"records": 4, "terms": 2}
    creds, start, end, max_terms = query.call_args.args
    window_end = dt.datetime.now(dt.UTC).date() - dt.timedelta(days=2)
    assert (creds, end, max_terms) == ("creds", window_end.isoformat(), 25)
    assert start == (window_end - dt.timedelta(days=89)).isoformat()

    inserts = [c.args[1:] for c in conn.execute.call_args_list if "INSERT INTO external_metrics" in c.args[0]]
    assert [(i[0], i[1], i[2]) for i in inserts] == [
        ("youtube_search_terms", "views", 5.0), ("youtube_search_terms", "watch_time_minutes", 1.0),
        ("youtube_search_terms", "views", 3.0), ("youtube_search_terms", "watch_time_minutes", 0.0),
    ]
    assert json.loads(inserts[0][3]) == {"term": "asml", "window_days": 90}
    assert str(inserts[0][6]) == window_end.isoformat()


@pytest.mark.asyncio
async def test_more_terms_than_youtube_allows_is_capped():
    pool, _ = _pool()
    with _adapter(), patch.object(tap, "_query_blocking", return_value=[]) as query:
        await tap.youtube_search_terms(None, site_config=None, row=_row(max_terms=500), pool=pool)
    assert query.call_args.args[3] == tap.MAX_TERMS


@pytest.mark.asyncio
async def test_an_install_without_youtube_is_a_quiet_zero():
    pool, _ = _pool()
    with _adapter(ready=False), patch.object(tap, "_query_blocking") as query:
        out = await tap.youtube_search_terms(None, site_config=None, row=_row(), pool=pool)
    query.assert_not_called()
    assert out["records"] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(("message", "fix"), [
    ("<HttpError 403 'Request had insufficient authentication scopes.'>", "setup --with-analytics"),
    ("accessNotConfigured: YouTube Analytics API has not been used in project 1", "'YouTube Analytics API'"),
])
async def test_operator_fixable_google_errors_raise_with_the_fix(message, fix):
    pool, _ = _pool()
    with _adapter(), patch.object(tap, "_query_blocking", side_effect=Exception(message)):
        with pytest.raises(RuntimeError, match="Google said") as err:
            await tap.youtube_search_terms(None, site_config=None, row=_row(), pool=pool)
    assert fix in str(err.value)


@pytest.mark.asyncio
async def test_a_missing_mapping_is_a_config_error():
    pool, _ = _pool()
    with pytest.raises(ValueError, match="metrics_mapping"):
        await tap.youtube_search_terms(None, site_config=None, row=_row(metrics_mapping={}), pool=pool)


def test_load_all_registers_the_handler():
    load_all()
    assert "tap.youtube_search_terms" in registry.registered_names("tap")
