"""Tests for ``scripts/ci/compose_mount_deploy_root_lint.py``."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT_REL = Path("scripts/ci/compose_mount_deploy_root_lint.py")
REPO_ROOT = next(
    (p for p in Path(__file__).resolve().parents if (p / SCRIPT_REL).is_file()), None
)
if REPO_ROOT is None:
    pytest.skip("scripts/ci is not in this tree", allow_module_level=True)


def _load():
    spec = importlib.util.spec_from_file_location("compose_mount_lint", REPO_ROOT / SCRIPT_REL)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


lint = _load()


def _compose(tmp_path: Path, *mounts: str) -> Path:
    path = tmp_path / "docker-compose.consumer.yml"
    path.write_text(
        "services:\n  app:\n    volumes:\n" + "".join(f"      - {m}\n" for m in mounts)
    )
    return path


def test_anchored_mount_of_a_missing_path_is_reported(tmp_path: Path):
    (tmp_path / "scripts").mkdir()
    path = _compose(
        tmp_path,
        "${POINDEXTER_DEPLOY_ROOT:-.}/scripts:/opt/scripts:ro",
        "${POINDEXTER_DEPLOY_ROOT:-.}/brain:/brain:ro",
    )
    assert lint.missing_sources(path, tmp_path) == [(5, "brain")]


def test_file_made_on_the_host_is_not_reported(tmp_path: Path):
    source = next(iter(lint.HOST_CREATED_SOURCES))
    path = _compose(tmp_path, f"${{POINDEXTER_DEPLOY_ROOT:-.}}/{source}:/tmp/x:ro")
    assert lint.missing_sources(path, tmp_path) == []


def test_bare_mount_of_shipped_code_is_reported(tmp_path: Path):
    path = _compose(tmp_path, "./scripts/foo.py:/app/foo.py:ro")
    assert lint.violations(path) == [(4, "./scripts/foo.py")]


def test_the_repository_compose_files_are_clean():
    assert lint.main() == 0
