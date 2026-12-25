"""``check_health`` has to be able to say that the site is down."""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
import pytest

MCP_SERVER_DIR = Path(__file__).resolve().parent.parent
if str(MCP_SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(MCP_SERVER_DIR))

import server  # noqa: E402

SITE = "https://site.example"


async def _site(answer, settings=None):
    """Run the site check with the network replaced by ``answer(request)``."""
    real = httpx.AsyncClient

    def client(**kwargs):
        return real(transport=httpx.MockTransport(answer), **kwargs)

    config = AsyncMock(return_value={"site_url": SITE} if settings is None else settings)
    with patch.object(server, "_get_site_config", config), patch.object(server.httpx, "AsyncClient", client):
        return await server._site_check()


@pytest.mark.asyncio
async def test_it_checks_the_configured_site(monkeypatch):
    monkeypatch.setenv("SITE_URL", "http://localhost:3000")
    seen = []

    def answer(request):
        seen.append((str(request.url), request.headers["user-agent"]))
        return httpx.Response(200)

    assert await _site(answer) == f"Site: 200 OK ({SITE})"
    assert seen == [(SITE, "poindexter-health")]


@pytest.mark.asyncio
async def test_an_error_page_is_down():
    assert await _site(lambda _r: httpx.Response(503)) == f"Site: DOWN ({SITE}: HTTP 503)"


@pytest.mark.asyncio
async def test_no_answer_is_down():
    def refuse(request):
        raise httpx.ConnectError("refused", request=request)

    assert await _site(refuse) == f"Site: DOWN ({SITE}: ConnectError refused)"


@pytest.mark.asyncio
async def test_an_unset_site_says_so():
    out = await _site(lambda _r: httpx.Response(200), settings={})
    assert out == "Site: not configured (set site_url)"


def test_each_card_gets_its_own_line():
    csv = "NVIDIA GeForce RTX 5090, 30, 37, 13558, 32607\nNVIDIA GeForce RTX 3090, 0, 31, 21078, 24576\n"
    assert server._gpu_lines(csv) == [
        "GPU: NVIDIA GeForce RTX 5090: 30% util, 37C, 13558/32607 MiB VRAM",
        "GPU: NVIDIA GeForce RTX 3090: 0% util, 31C, 21078/24576 MiB VRAM",
    ]


def test_no_cards_is_reported():
    assert server._gpu_lines("") == ["GPU: unavailable"]
