"""The Prefect server images and the worker's Prefect client are one version.

A client newer than its server took the content pipeline down for 28 hours in
May 2026, and nothing in CI noticed because each side is pinned in its own
file. A Dependabot bump of the client alone is the likely way back there.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import tomllib
import yaml

pytestmark = pytest.mark.unit

_BACKEND = next(
    p for p in Path(__file__).resolve().parents if (p / "poetry.lock").is_file()
)
_REPO = _BACKEND.parents[1]
_COMPOSE_FILES = ("docker-compose.local.yml", "docker-compose.consumer.yml")
_SERVICES = ("prefect-server", "prefect-services")


def _locked_client() -> str:
    lock = tomllib.loads((_BACKEND / "poetry.lock").read_text(encoding="utf-8"))
    return next(p["version"] for p in lock["package"] if p["name"] == "prefect")


# The public mirror ships only the consumer file.
@pytest.mark.parametrize(
    "name", [n for n in _COMPOSE_FILES if (_REPO / n).is_file()],
)
def test_server_images_match_the_locked_client(name):
    services = yaml.safe_load((_REPO / name).read_text(encoding="utf-8"))["services"]
    for service in _SERVICES:
        image = services[service]["image"]
        match = re.fullmatch(r"prefecthq/prefect:(\d+\.\d+\.\d+)-python3\.\d+", image)
        assert match, f"{name} {service}: {image!r} is not pinned to an exact version"
        assert match[1] == _locked_client(), (
            f"{name} {service} runs Prefect {match[1]} but poetry.lock has "
            f"{_locked_client()}. Upgrade both in one change: see 'Upgrading "
            "Prefect' in docs/operations/ci-deploy-chain.md."
        )


def test_at_least_one_compose_file_was_checked():
    assert any((_REPO / n).is_file() for n in _COMPOSE_FILES)
