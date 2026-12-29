"""The Prefect probe override reaches an existing install and leaves its other overrides alone."""

from __future__ import annotations

import importlib
import json

import pytest

pytestmark = [
    pytest.mark.integration_db,
    pytest.mark.asyncio(loop_scope="session"),
]

mig = importlib.import_module(
    "poindexter.services.migrations.20261229_172217_probe_prefect_at_its_health_endpoint"
)


async def _set(conn, value: str) -> None:
    await conn.execute("UPDATE app_settings SET value = $2 WHERE key = $1", mig.SETTING, value)


async def _get(conn) -> str:
    return await conn.fetchval("SELECT value FROM app_settings WHERE key = $1", mig.SETTING)


async def test_adds_the_override_once_and_keeps_the_rest(test_pool):
    async with test_pool.acquire() as conn:
        original = await _get(conn)
    assert json.loads(original)[mig.TARGET] == mig.OVERRIDE  # the baseline seeds the same entry
    try:
        for before in ({}, {"wan_server_url": {"probe_url": "http://x/health"}}):
            async with test_pool.acquire() as conn:
                await _set(conn, json.dumps(before))
            await mig.up(test_pool)
            await mig.up(test_pool)
            async with test_pool.acquire() as conn:
                assert json.loads(await _get(conn)) == {**before, mig.TARGET: mig.OVERRIDE}
        for kept in (json.dumps({mig.TARGET: {"probe_url": "http://mine/health"}}), "not json"):
            async with test_pool.acquire() as conn:
                await _set(conn, kept)
            await mig.up(test_pool)
            async with test_pool.acquire() as conn:
                assert await _get(conn) == kept
    finally:
        async with test_pool.acquire() as conn:
            await _set(conn, original)
