"""``poindexter game`` must not call the GPU free when it could not ask docker."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest
from click.testing import CliRunner

from poindexter.cli import game
from poindexter.services.game_mode import GameModeStatus
from poindexter.services.site_config import SiteConfig

pytestmark = pytest.mark.unit

_ON = GameModeStatus(
    active=True, until=datetime.now(timezone.utc) + timedelta(hours=1),
    parked_services=("wan-server",), seconds_remaining=3600,
)


def _run(args: list[str], docker) -> str:
    with (
        patch.object(game, "_open_pool", AsyncMock(return_value=object())),
        patch.object(game, "_make_site_config", AsyncMock(return_value=SiteConfig(initial_config={}))),
        patch.object(game, "close_cli_pool", AsyncMock()),
        patch.object(game, "_evict_ollama", AsyncMock(return_value="nothing resident")),
        patch.object(game, "_docker", docker),
        patch("poindexter.services.game_mode.status", AsyncMock(return_value=_ON)),
        patch("poindexter.services.game_mode.enable", AsyncMock(return_value=_ON)),
    ):
        result = CliRunner().invoke(game.game_group, args)
    assert result.exit_code == 0, result.output
    return result.output


def _no_docker(*_args: str) -> tuple[bool, str]:
    return False, "docker not on PATH"


def test_status_says_it_cannot_tell():
    out = _run(["status"], _no_docker)
    assert "can't tell if the GPU is free" in out
    assert "all parked containers are down" not in out


def test_status_when_docker_answers_and_nothing_is_up():
    assert "all parked containers are down" in _run(["status"], lambda *_a: (True, ""))


def test_on_does_not_say_nothing_was_running():
    out = _run(["on"], _no_docker)
    assert "none were running" not in out
    assert "docker did not answer" in out
