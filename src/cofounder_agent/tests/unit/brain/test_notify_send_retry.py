"""A page or notice survives a dropped connection.

An alert is dispatched once and its repeats are suppressed as duplicates, so
one failed POST lost it for good: six warnings on 2026-12-21, and a Telegram
page on 2026-12-23 that Discord's success recorded as plain ``sent``.
"""

from __future__ import annotations

import urllib.error
from unittest.mock import AsyncMock, MagicMock

import pytest

from poindexter.brain import brain_daemon as bd

pytestmark = [pytest.mark.unit, pytest.mark.asyncio]


class _Ok:
    status = 200

    def read(self) -> bytes:
        return b'{"ok": true, "id": "9", "result": {"message_id": 42}}'


def _http(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://x.example", code, "nope", None, None)  # type: ignore[arg-type]


RESET = urllib.error.URLError(ConnectionResetError(104, "Connection reset by peer"))


@pytest.fixture
def net(monkeypatch):
    """Script urlopen's outcomes; records calls and waits."""
    state = MagicMock(calls=0, waits=[], script=[])

    def urlopen(req, timeout=None):
        state.calls += 1
        outcome = state.script.pop(0) if state.script else _Ok()
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    async def sleep(seconds):
        state.waits.append(seconds)

    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    monkeypatch.setattr(bd.asyncio, "sleep", sleep)
    return state


@pytest.fixture
def pool():
    p = MagicMock()
    p.fetchrow = AsyncMock(return_value={"value": "test-token", "is_secret": False})
    return p


async def test_telegram_gets_through_after_a_reset(net, pool):
    net.script = [RESET]
    assert await bd.send_telegram("disk full", pool=pool) == 42
    assert net.calls == 2 and net.waits == [3]


async def test_discord_gets_through_after_two_failures(net, pool):
    net.script = [TimeoutError("timed out"), _http(503)]
    assert await bd.send_discord("disk full", webhook_url="https://hook.example/x", pool=pool) == "9"
    assert net.calls == 3 and net.waits == [3, 6]


async def test_it_gives_up_after_the_configured_attempts(net, pool):
    net.script = [RESET] * 9
    assert await bd.send_telegram("x", pool=pool) is None
    assert net.calls == 3


@pytest.mark.parametrize("code", [400, 401, 403, 404])
async def test_a_refusal_is_not_repeated(net, pool, code):
    net.script = [_http(code)]
    assert await bd.send_telegram("x", pool=pool) is None
    assert net.calls == 1 and net.waits == []


async def test_a_rate_limit_is_waited_out(net, pool):
    net.script = [_http(429)]
    assert await bd.send_telegram("x", pool=pool) == 42


async def test_notify_says_when_the_phone_did_not_ring(net, pool, monkeypatch):
    monkeypatch.setattr(bd, "send_telegram", AsyncMock(return_value=None))
    monkeypatch.setattr(bd, "_send_discord_ops", AsyncMock(return_value="9"))
    out = await bd.notify("x", pool=pool)
    assert out["ok"] is True and out["telegram_failed"] is True
    monkeypatch.setattr(bd, "send_telegram", AsyncMock(return_value=42))
    assert (await bd.notify("x", pool=pool))["telegram_failed"] is False


async def test_a_good_send_never_asks_the_database(net, pool):
    await bd.send_discord("x", webhook_url="https://hook.example/x", pool=pool)
    pool.fetchrow.assert_not_awaited()


async def test_a_dead_database_does_not_stop_the_retry(net, pool):
    pool.fetchrow = AsyncMock(side_effect=ConnectionError("db down"))
    net.script = [RESET]
    assert await bd.send_discord("x", webhook_url="https://hook.example/x", pool=pool) == "9"
    assert net.calls == 2
