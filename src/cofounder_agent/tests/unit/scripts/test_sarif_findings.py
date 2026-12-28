"""``scripts/ci/sarif_findings.py``: a red scan names what it found."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_SCRIPT = next(
    p / "scripts" / "ci" / "sarif_findings.py"
    for p in Path(__file__).resolve().parents
    if (p / "scripts" / "ci" / "sarif_findings.py").is_file()
)


def _sarif(*rows: tuple[str, str | None, str]) -> dict:
    return {
        "runs": [{
            "tool": {"driver": {"rules": [
                {"id": rule, "properties": {"security-severity": score} if score else {}}
                for rule, score, _ in rows
            ]}},
            "results": [{"ruleId": rule, "message": {"text": text}} for rule, _, text in rows],
        }]
    }


def _run(tmp_path: Path, content: str) -> subprocess.CompletedProcess[str]:
    path = tmp_path / "out.sarif"
    path.write_text(content, encoding="utf-8")
    return subprocess.run(
        [sys.executable, str(_SCRIPT), str(path)],
        capture_output=True, text=True, check=False,
        env={"GITHUB_STEP_SUMMARY": str(tmp_path / "summary.md")},
    )


def test_names_high_findings_worst_first_and_drops_the_rest(tmp_path: Path) -> None:
    out = _run(tmp_path, json.dumps(_sarif(
        ("GHSA-a-foo", "7.5", "A high vulnerability in\npackage: foo"),
        ("GHSA-b-bar", "9.8", "bar is bad"),
        ("GHSA-c-baz", "5.0", "baz is meh"),
        ("GHSA-d-qux", None, "qux has no score"),
    )))
    assert out.returncode == 0
    assert out.stdout.splitlines() == [
        "3 finding(s) scored 7.0 or higher",
        "- 10.0 GHSA-d-qux: qux has no score",
        "- 9.8 GHSA-b-bar: bar is bad",
        "- 7.5 GHSA-a-foo: A high vulnerability in package: foo",
    ]
    assert (tmp_path / "summary.md").read_text(encoding="utf-8") == out.stdout


def test_a_clean_scan_says_so(tmp_path: Path) -> None:
    assert _run(tmp_path, json.dumps(_sarif())).stdout.startswith("0 finding(s)")


def test_an_unreadable_file_is_an_error(tmp_path: Path) -> None:
    out = _run(tmp_path, "not json")
    assert out.returncode == 2
    assert "cannot read" in out.stderr
