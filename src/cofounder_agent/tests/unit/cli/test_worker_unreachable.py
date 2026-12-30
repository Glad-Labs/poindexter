"""A command run while the worker is down prints one line, not a traceback."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import httpx
import pytest
from click.testing import CliRunner

from poindexter.cli.costs import costs_group

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("where", ["get_token", "request"])
@pytest.mark.parametrize("error, says", [
    (httpx.ConnectError("refused"), "Is the stack up?"),
    (httpx.ReadTimeout(""), "may still be working"),
])
def test_one_line_and_exit_1(monkeypatch, where, error, says):
    monkeypatch.setenv("POINDEXTER_API_URL", "http://worker.test:8002")
    client = "poindexter.services.auth.oauth_client.OAuthClient"
    with (
        patch(f"{client}.get_token", AsyncMock(return_value="t")),
        patch(f"{client}.{where}", AsyncMock(side_effect=error)),
    ):
        result = CliRunner().invoke(costs_group, ["budget"])
    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert says in result.output
