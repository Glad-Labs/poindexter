"""``search_memory`` searches through the worker and renders its answer."""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlparse

import pytest

MCP_SERVER_DIR = Path(__file__).resolve().parent.parent
if str(MCP_SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(MCP_SERVER_DIR))

import server  # noqa: E402

HIT = {
    "source_table": "memory",
    "source_id": "notes/power.md",
    "similarity": -1.1286,
    "display_similarity": 0.244,
    "writer": "claude-code",
    "text_preview": "opening of the chunk",
    "excerpt": "the part\nthat matched",
    "metadata": {"type": "project"},
}


@pytest.mark.asyncio
async def test_asks_the_worker_with_every_filter():
    with patch.object(server, "_api", AsyncMock(return_value={"hits": []})) as api:
        out = await server.search_memory(
            "a & b", top_k=500, source_filter="posts", min_similarity=0.4, include_summaries=False
        )
    method, path = api.await_args[0]
    assert (method, urlparse(path).path) == ("GET", "/api/memory/search")
    assert parse_qs(urlparse(path).query) == {
        "q": ["a & b"], "source_table": ["posts"], "min_similarity": ["0.4"],
        "limit": ["50"], "include_summaries": ["false"],
    }
    assert out.startswith("No results")


@pytest.mark.asyncio
async def test_shows_the_matching_text_and_a_readable_score():
    with patch.object(server, "_api", AsyncMock(return_value={"hits": [HIT]})):
        out = await server.search_memory("power")
    assert "[0.2440] [memory] notes/power.md (origin=claude-code, type=project)" in out
    assert "the part that matched" in out
    assert "opening of the chunk" not in out


@pytest.mark.asyncio
async def test_an_older_worker_still_renders():
    old = {k: v for k, v in HIT.items() if k not in ("excerpt", "display_similarity")}
    with patch.object(server, "_api", AsyncMock(return_value={"hits": [old]})):
        out = await server.search_memory("power")
    assert "[-1.1286]" in out and "opening of the chunk" in out


@pytest.mark.asyncio
async def test_a_failed_call_says_why():
    failure = {"error": "HTTP 500", "detail": "Search failed"}
    with patch.object(server, "_api", AsyncMock(return_value=failure)):
        out = await server.search_memory("power")
    assert out == "Memory search failed: HTTP 500 — Search failed"
