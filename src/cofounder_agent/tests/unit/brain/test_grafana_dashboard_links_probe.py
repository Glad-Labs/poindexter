"""The brain's check that no served Grafana dashboard keeps the host placeholder.

Dashboards ship with ``__POINDEXTER_SERVICE_HOST__`` in every cross-service
link, and the Grafana container's entrypoint rewrites it. If that render
silently no-ops, every board still loads while each link points at a hostname
that does not exist. The only check for it used to live in an operator
shell script that no timer, job or session ran.
"""

from __future__ import annotations

import json
import re
import urllib.error
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import pytest

from poindexter.brain import health_probes as hp

_URL = "http://grafana:3000"


def _board(uid: str, link_host: str) -> dict:
    return {
        "meta": {"provisioned": False},
        "dashboard": {
            "uid": uid,
            "links": [{"title": "Prefect", "url": f"http://{link_host}:4200"}],
            "panels": [{"type": "text", "options": {"content": "ok"}}],
        },
    }


def _grafana(boards: dict[str, dict], *, search_error=None, board_errors=()):
    """A fake ``urlopen`` serving Grafana's search and per-dashboard routes."""
    seen: list[str] = []

    def fake(req, timeout=None):
        path = req.full_url[len(_URL):]
        seen.append(path)
        if path.startswith("/api/search"):
            if search_error is not None:
                raise search_error
            return BytesIO(json.dumps([{"uid": uid} for uid in boards]).encode())
        uid = path.rsplit("/", 1)[-1]
        if uid in board_errors:
            raise urllib.error.HTTPError(req.full_url, 500, "boom", {}, None)
        return BytesIO(json.dumps(boards[uid]).encode())

    return fake, seen


def _run(fake):
    with patch.object(hp.urllib.request, "urlopen", fake):
        return hp._check_grafana_dashboard_links_sync(_URL, "admin", "pw")


def test_rendered_boards_pass_and_every_board_is_read():
    fake, seen = _grafana({"a": _board("a", "box.example"), "b": _board("b", "localhost")})
    out = _run(fake)
    assert out["ok"] is True
    assert "all 2 dashboards" in out["detail"]
    assert [p for p in seen if p.startswith("/api/dashboards/uid/")] == [
        "/api/dashboards/uid/a", "/api/dashboards/uid/b",
    ]


def test_a_surviving_placeholder_fails_and_names_the_board():
    fake, _ = _grafana({
        "mission-control": _board("mission-control", hp.DASHBOARD_HOST_PLACEHOLDER),
        "qa-rails": _board("qa-rails", "box.example"),
    })
    out = _run(fake)
    assert out["ok"] is False
    assert out["unrendered"] == ["mission-control"]
    assert "1 of 2 dashboard(s)" in out["detail"]
    assert hp.DASHBOARD_HOST_PLACEHOLDER in out["detail"]


def test_placeholder_is_found_anywhere_in_the_board_not_only_top_level_links():
    board = _board("a", "box.example")
    board["dashboard"]["panels"][0]["fieldConfig"] = {
        "defaults": {"links": [{"url": f"http://{hp.DASHBOARD_HOST_PLACEHOLDER}:3010/trace"}]}
    }
    fake, _ = _grafana({"a": board})
    assert _run(fake)["ok"] is False


def test_no_dashboards_is_a_failure_not_a_clean_result():
    fake, _ = _grafana({})
    out = _run(fake)
    assert out["ok"] is False
    assert "no dashboards" in out["detail"]


def test_grafana_unreachable_fails():
    fake, _ = _grafana({}, search_error=urllib.error.URLError("connection refused"))
    out = _run(fake)
    assert out["ok"] is False
    assert "Grafana unreachable" in out["detail"]


def test_a_non_http_grafana_url_is_refused_without_a_request():
    fake, seen = _grafana({"a": _board("a", "box.example")})
    with patch.object(hp.urllib.request, "urlopen", fake):
        out = hp._check_grafana_dashboard_links_sync("file:///etc/passwd", "admin", "pw")
    assert out["ok"] is False
    assert seen == []


def test_a_board_that_cannot_be_read_fails_rather_than_passing_unchecked():
    fake, _ = _grafana(
        {"a": _board("a", "box.example"), "b": _board("b", "box.example")},
        board_errors=("b",),
    )
    out = _run(fake)
    assert out["ok"] is False
    assert "1 of 2 dashboard(s) could not be read" in out["detail"]


def test_an_unrendered_board_outranks_an_unreadable_one():
    fake, _ = _grafana(
        {"a": _board("a", hp.DASHBOARD_HOST_PLACEHOLDER), "b": _board("b", "box.example")},
        board_errors=("b",),
    )
    out = _run(fake)
    assert out["unrendered"] == ["a"]


@pytest.mark.asyncio
async def test_probe_reads_grafana_from_the_brain_env(monkeypatch):
    monkeypatch.setenv("GRAFANA_URL", _URL)
    monkeypatch.setenv("GRAFANA_USER", "admin")
    monkeypatch.setenv("GRAFANA_PASSWORD", "pw")
    fake, seen = _grafana({"a": _board("a", "box.example")})
    with patch.object(hp.urllib.request, "urlopen", fake):
        out = await hp.probe_grafana_dashboard_links(None)
    assert out["ok"] is True
    assert seen[0].startswith("/api/search")


def test_probe_is_registered_and_scheduled():
    assert hp.PROBES["grafana_dashboard_links"] is hp.probe_grafana_dashboard_links
    assert hp.PROBE_SCHEDULES["grafana_dashboard_links"] > 0


def _repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "infrastructure" / "grafana" / "dashboards").is_dir():
            return parent
    pytest.skip("infrastructure/grafana/dashboards is not in this tree")


def test_placeholder_matches_what_the_dashboards_and_the_entrypoint_use():
    # Derived from the tree: the probe looks for the token the shipped boards
    # carry and the compose entrypoint substitutes. If either renames it, a
    # probe searching for the old spelling would pass on unrendered boards.
    root = _repo_root()
    boards = sorted((root / "infrastructure" / "grafana" / "dashboards").glob("*.json"))
    carrying = [b.name for b in boards if hp.DASHBOARD_HOST_PLACEHOLDER in b.read_text(encoding="utf-8")]
    assert carrying, "no shipped dashboard carries the placeholder the probe looks for"

    composes = [root / n for n in ("docker-compose.consumer.yml", "docker-compose.local.yml")]
    present = [c for c in composes if c.is_file()]
    assert present, "no compose file found to check the entrypoint against"
    for compose in present:
        tokens = set(re.findall(r"sed \"s\|(__[A-Z_]+__)\|", compose.read_text(encoding="utf-8")))
        assert tokens == {hp.DASHBOARD_HOST_PLACEHOLDER}, f"{compose.name} substitutes {tokens}"
