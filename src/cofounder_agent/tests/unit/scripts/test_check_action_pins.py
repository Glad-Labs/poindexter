"""``scripts/ci/check-action-pins.py``: every action is pinned and labelled."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_SCRIPT = next(
    p / "scripts" / "ci" / "check-action-pins.py"
    for p in Path(__file__).resolve().parents
    if (p / "scripts" / "ci" / "check-action-pins.py").is_file()
)
_spec = importlib.util.spec_from_file_location("check_action_pins", _SCRIPT)
assert _spec and _spec.loader
lint = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lint)

_SHA = "3d3c42e5aac5ba805825da76410c181273ba90b1"


def _failures(tmp_path: Path, uses: str) -> list[str]:
    path = tmp_path / "w.yml"
    path.write_text(f"      - uses: {uses}\n", encoding="utf-8")
    return lint._check_workflow(path)


@pytest.mark.parametrize("uses", [
    f"actions/checkout@{_SHA} # v7.0.1",
    f"actions/checkout@{_SHA}  # v7.0.1",
    f"github/codeql-action/init@{_SHA} # v4.39.7",
    "./.github/actions/local",
    "docker://alpine:3",
])
def test_accepts(tmp_path: Path, uses: str) -> None:
    assert _failures(tmp_path, uses) == []


@pytest.mark.parametrize(("uses", "why"), [
    ("actions/checkout@v7", "not SHA-pinned"),
    ("actions/checkout", "missing @<ref>"),
    (f"actions/checkout@{_SHA}", "label '(none)'"),
    # Dependabot leaves these behind on a bump.
    (f"actions/checkout@{_SHA} # v4.3.1 as of 2026-05-12", "not a bare version"),
    (f"actions/checkout@{_SHA} # v1.14.0 / release/v1", "not a bare version"),
    (f"actions/checkout@{_SHA} # v7", "not a bare version"),
])
def test_rejects(tmp_path: Path, uses: str, why: str) -> None:
    (failure,) = _failures(tmp_path, uses)
    assert why in failure
