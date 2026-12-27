from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from poindexter.services.triage.sweep import find_gaps


def _ops_dir() -> Path:
    return next(
        p for p in Path(__file__).resolve().parents
        if (p / "scripts" / "ops_sessions").exists()
    ) / "scripts" / "ops_sessions"


sys.path.insert(0, str(_ops_dir()))
import triage_sweep as ts  # noqa: E402


def test_single_area_match():
    assert ts.pick_area_label("The Grafana dashboard panel is broken") == "monitoring"


def test_cross_cutting_returns_none():
    # mentions both frontend and backend -> ambiguous -> bare
    assert ts.pick_area_label("The Next.js page calls the FastAPI backend route") is None


def test_no_signal_returns_none():
    assert ts.pick_area_label("Please improve this") is None


def test_keywords_match_whole_words_only():
    assert ts.pick_area_label("An atomic, reactive rewrite") is None
    assert ts.pick_area_label("Two atoms disagree") == "pipeline"


def _report() -> dict:
    """The shape run_weekly_sweep.py prints, with rows from the real find_gaps."""
    issues = [
        {"number": 1, "title": "Grafana panel is blank", "labels": [{"name": "bug"}],
         "milestone": None, "body": ""},
        {"number": 2, "title": "feat: something", "labels": [{"name": "infra"},
         {"name": "P2-medium"}], "milestone": None, "body": ""},
        {"number": 3, "title": "Think about it", "labels": [], "milestone": {"title": "Backlog"},
         "body": "no signal"},
    ]
    return {"Glad-Labs/poindexter": {"milestones": [], "gaps": find_gaps(issues)}}


def test_gaps_reach_the_digest():
    labels, lines, bare = ts.summarize_gaps(_report())
    assert labels == [("Glad-Labs/poindexter", 1, "monitoring")]
    assert lines == [
        "poindexter 1: needs priority: Grafana panel is blank",
        "poindexter 3: needs type, area, priority: Think about it",
    ]
    # Issue 2 lacks only a milestone (its type is derived by the sweep): counted, not listed.
    assert bare == 2


def test_main_labels_and_posts(monkeypatch):
    edits, posts = [], []
    out = json.dumps({"applied": [], "report": _report()})
    monkeypatch.setattr(ts.c, "run", lambda *a, **k: SimpleNamespace(
        returncode=0, stdout=out, stderr=""))
    monkeypatch.setattr(ts.c, "gh", lambda *a: edits.append(a))
    monkeypatch.setattr(ts.c, "bootstrap_value", lambda _k: "https://hook.test")
    monkeypatch.setattr(ts.httpx, "post", lambda _u, json, timeout: posts.append(json["content"]))
    assert ts.main() == 0
    assert edits == [("issue", "edit", "--repo", "Glad-Labs/poindexter", "1",
                      "--add-label", "monitoring")]
    assert "2 issues need a label decision" in posts[0]


@pytest.mark.parametrize(("rc", "stdout"), [(1, ""), (0, '{"gaps": {}}')])
def test_a_failed_or_reshaped_sweep_is_not_zero_proposals(monkeypatch, rc, stdout):
    monkeypatch.setattr(ts.c, "run", lambda *a, **k: SimpleNamespace(
        returncode=rc, stdout=stdout, stderr="boom"))
    if rc:
        assert ts.main() == 1
    else:
        with pytest.raises(KeyError):
            ts.main()
