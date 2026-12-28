"""A merge to main must not cancel a scheduled run.

A GitHub concurrency group holds one pending run, and a newer one replaces it
even with ``cancel-in-progress: false``. Push and schedule both run on
``refs/heads/main``, so a workflow with both triggers that groups by ref alone
loses its nightly run whenever two merges land around it. ``unit-tests.yml``
lost the 2026-12-27 one that way.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

_ROOT = next(p for p in Path(__file__).resolve().parents if (p / ".github" / "workflows").is_dir())


def _push_and_schedule() -> dict[str, str]:
    """Workflow file name -> concurrency group, for workflows with both triggers."""
    found = {}
    for path in sorted((_ROOT / ".github" / "workflows").glob("*.yml")):
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        triggers = doc.get("on", doc.get(True))  # YAML 1.1 reads a bare `on` as True
        if isinstance(triggers, dict) and {"push", "schedule"} <= triggers.keys():
            concurrency = doc.get("concurrency") or ""
            found[path.name] = concurrency["group"] if isinstance(concurrency, dict) else concurrency
    return found


_WORKFLOWS = _push_and_schedule()


def test_the_nightly_test_run_is_covered() -> None:
    assert "unit-tests.yml" in _WORKFLOWS


@pytest.mark.parametrize("name", sorted(_WORKFLOWS))
def test_a_push_cannot_replace_a_scheduled_run(name: str) -> None:
    group = _WORKFLOWS[name]
    assert not group or "github.event_name" in group, (
        f"{name} groups push and schedule together ({group}); add github.event_name"
    )
