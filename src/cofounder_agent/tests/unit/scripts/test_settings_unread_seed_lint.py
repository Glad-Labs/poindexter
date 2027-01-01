"""Tests for ``scripts/ci/settings_unread_seed_lint.py``."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

REPO_ROOT = next(
    p
    for p in Path(__file__).resolve().parents
    if (p / "scripts" / "ci" / "settings_unread_seed_lint.py").exists()
)


def _load():
    path = REPO_ROOT / "scripts" / "ci" / "settings_unread_seed_lint.py"
    spec = importlib.util.spec_from_file_location("settings_unread_seed_lint", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


LINT = _load()


def test_an_unread_seed_is_reported() -> None:
    unread, stale = LINT.problems({"read", "unread"}, {"read"}.__contains__, {})
    assert (unread, stale) == (["unread"], [])


def test_an_allowlisted_key_passes_until_its_reason_is_gone() -> None:
    def named(key: str) -> bool:
        return key == "now_read"

    allow = {"parked": "r", "now_read": "r", "not_seeded": "r"}
    unread, stale = LINT.problems({"parked", "now_read"}, named, allow)
    assert unread == []
    assert stale == ["not_seeded", "now_read"]


@pytest.mark.parametrize(
    ("repository", "code"), [(None, 1), ("Glad-Labs/poindexter", 0)], ids=["here", "mirror"]
)
def test_a_new_unread_seed_fails_here_and_only_reports_on_the_mirror(
    monkeypatch, capsys, repository, code
) -> None:
    references = LINT._load_references()
    seeded = references.seeded_keys(LINT.PACKAGE) | {"a_setting_nobody_reads"}
    monkeypatch.setattr(references, "seeded_keys", lambda _package: seeded)
    monkeypatch.setattr(LINT, "_load_references", lambda: references)
    if repository:
        monkeypatch.setenv("GITHUB_REPOSITORY", repository)
    else:
        monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)
    assert LINT.main() == code
    assert "a_setting_nobody_reads" in capsys.readouterr().out


def test_every_kind_of_reader_is_scanned() -> None:
    """A root or suffix dropped from the lists would accuse live settings."""
    found = {
        p.relative_to(REPO_ROOT).as_posix() for p in LINT.sources(REPO_ROOT, LINT._load_references())
    }
    assert {
        "scripts/backup/run.sh",
        "docker-compose.consumer.yml",
        "src/cofounder_agent/poindexter/brain/brain_daemon.py",
        "infrastructure/grafana/dashboards/integrations-admin.json",
    } <= found
    assert not [p for p in found if "/tests/" in p or "/migrations/" in p]
