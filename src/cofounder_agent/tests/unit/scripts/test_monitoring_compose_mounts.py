"""Compose settings for Tempo and Pyroscope that fail without an error."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

COMPOSE = next(
    (p / "docker-compose.local.yml" for p in Path(__file__).resolve().parents
     if (p / "docker-compose.local.yml").is_file()),
    None,
)
pytestmark = pytest.mark.skipif(COMPOSE is None, reason="no operator compose file in this checkout")


def _service(name: str) -> dict:
    return yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"][name]


def test_pyroscope_volume_is_mounted_where_the_image_writes():
    # Its data path is ./data with / as the working directory. A volume mounted
    # anywhere else stays empty, and so does its backup.
    assert "pyroscope-data:/data" in _service("pyroscope")["volumes"]


@pytest.mark.parametrize("name", ["tempo", "pyroscope"])
def test_images_without_a_shell_have_no_container_healthcheck(name):
    # A check that can't start reports a working container as unhealthy.
    assert _service(name)["healthcheck"] == {"disable": True}
