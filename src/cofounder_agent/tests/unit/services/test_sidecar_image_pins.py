"""Third-party images that migrate their own database stay pinned.

A floating tag turns a routine pull into a one-way database conversion nobody
rehearsed. The floors are the first releases without CVE-2026-111497, the
Brotli decoder flaw exploited in the wild since October 2026.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

FLOORS = {
    ("glitchtip-web", "glitchtip/glitchtip"): (7, 0, 3),
    ("uptime-kuma", "louislam/uptime-kuma"): (2, 5, 13),
    ("postiz", "ghcr.io/gitroomhq/postiz-app"): (2, 26, 0),
}


def _root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "docker-compose.local.yml").is_file():
            return parent
    pytest.skip("docker-compose.local.yml is not in this checkout")


def _services() -> dict:
    return yaml.safe_load((_root() / "docker-compose.local.yml").read_text(encoding="utf-8"))["services"]


@pytest.mark.parametrize(("service", "repository"), FLOORS)
def test_image_is_pinned_at_or_above_its_floor(service, repository):
    image = _services()[service]["image"]
    match = re.fullmatch(rf"{re.escape(repository)}:v?(\d+)\.(\d+)\.(\d+)", image)
    assert match, f"{service} runs {image!r}, which is not an exact version of {repository}"
    assert tuple(map(int, match.groups())) >= FLOORS[service, repository]


def test_container_down_alerts_name_containers_that_exist():
    """An alert on a container compose no longer has would fire forever."""
    rules = _root() / "infrastructure" / "prometheus" / "alerts"
    watched = {
        name
        for path in rules.glob("*.yml")
        for name in re.findall(r'container_last_seen\{name="([^"]+)"', path.read_text(encoding="utf-8"))
    }
    assert watched, "no container_last_seen alerts found"
    assert watched <= {s.get("container_name") for s in _services().values()}
