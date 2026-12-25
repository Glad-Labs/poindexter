"""``_init_sentry`` must never block or break connector startup.

The connector runs as a systemd unit on the host; a missing SDK, an unreachable
database or an empty DSN each have to degrade to "run without Sentry" -- a
telemetry helper that can take the connector down would be worse than the gap
it closes. Runs in a fresh interpreter with a dead DATABASE_URL and no
bootstrap file so nothing on the developer machine can make it pass by
accident.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest

HERE = Path(__file__).resolve().parent.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import http_server  # noqa: E402

SCRIPT = r"""
import logging, sys
logging.basicConfig(level=logging.INFO)
sys.path.insert(0, %r)
import http_server
result = http_server._init_sentry()
print("RESULT", result)
"""


def test_init_sentry_degrades_without_a_reachable_database(tmp_path: Path) -> None:
    env = dict(os.environ)
    env.update({
        "HOME": str(tmp_path),  # no ~/.poindexter/bootstrap.toml
        "DATABASE_URL": "postgresql://nobody:nothing@127.0.0.1:1/nowhere",
        "POINDEXTER_SECRET_KEY": "unit-test-key",
    })
    started = time.monotonic()
    proc = subprocess.run(
        [sys.executable, "-c", SCRIPT % str(HERE)],
        capture_output=True, text=True, env=env, timeout=60, cwd=str(HERE),
    )
    elapsed = time.monotonic() - started
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "RESULT False" in proc.stdout
    assert "Traceback" not in proc.stderr
    assert elapsed < 30, f"startup must not hang on telemetry ({elapsed:.1f}s)"


@pytest.mark.parametrize("host_url", ["http://127.0.0.1:8080", ""])
def test_reports_go_to_an_address_the_host_can_reach(monkeypatch, host_url: str) -> None:
    """The stored DSN names the compose service, which only containers resolve.
    The empty case is the key not being seeded yet when the connector starts."""
    http_server._ensure_poindexter_on_path()
    import asyncpg
    import sentry_sdk
    from poindexter.brain import docker_utils, secret_reader

    stored = {
        "sentry_dsn": "http://abc123@glitchtip-web:8000/1",
        "glitchtip_base_url": "http://glitchtip-web:8000",
        "glitchtip_host_url": host_url,
    }

    async def read(_pool, key):
        return stored.get(key, "")

    monkeypatch.setattr(docker_utils, "IN_DOCKER", False)
    monkeypatch.setattr(secret_reader, "read_app_setting", read)
    monkeypatch.setattr(asyncpg, "create_pool", AsyncMock(return_value=AsyncMock()))
    init = Mock()
    monkeypatch.setattr(sentry_sdk, "init", init)

    assert http_server._init_sentry() is True
    assert init.call_args.kwargs["dsn"] == "http://abc123@127.0.0.1:8080/1"
