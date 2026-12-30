"""``scripts/ci/third_party_image_scan.py``: what it scans and what turns it red."""

from __future__ import annotations

import importlib.util
import json
import stat
import sys
from datetime import date
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit

_REPO = next(
    p for p in Path(__file__).resolve().parents
    if (p / "scripts" / "ci" / "third_party_image_scan.py").is_file()
)
_SPEC = importlib.util.spec_from_file_location(
    "third_party_image_scan", _REPO / "scripts" / "ci" / "third_party_image_scan.py"
)
assert _SPEC and _SPEC.loader
scan = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(scan)


def _match(vuln_id="CVE-1", *, severity="High", kev=False, state="fixed", name="node"):
    vulnerability = {
        "id": vuln_id, "severity": severity, "fix": {"state": state, "versions": ["2.0"]},
    }
    if kev:
        vulnerability["knownExploited"] = [{"cve": vuln_id}]
    return {"vulnerability": vulnerability, "artifact": {"name": name, "version": "1.0"}}


def _repo(tmp_path: Path, services: dict, dockerfiles: dict[str, str] | None = None) -> Path:
    (tmp_path / "docker-compose.consumer.yml").write_text(yaml.safe_dump({"services": services}))
    for name, text in (dockerfiles or {}).items():
        (tmp_path / name).write_text(text)
    return tmp_path


def test_images_we_build_are_left_out_and_their_bases_are_not(tmp_path):
    repo = _repo(
        tmp_path,
        {
            "db": {"image": "postgres:16"},
            "backup": {"image": "backup:latest", "build": {"context": ".", "dockerfile": "A"}},
            "backup-daily": {"image": "backup:latest"},
            "gpu": {"build": {"context": ".", "dockerfile": "B"}},
            "alias": {"image": "${COMPOSE_PROJECT_NAME:-x}-worker"},
        },
        {
            "A": "FROM --platform=linux/amd64 alpine:3.24\n",
            "B": "FROM node:26-slim AS donor\nFROM pytorch/pytorch:2\nFROM donor\n",
        },
    )
    assert scan.third_party_images(repo) == ["alpine:3.24", "node:26-slim", "postgres:16"]


def test_an_image_name_it_cannot_resolve_is_an_error(tmp_path):
    repo = _repo(tmp_path, {"db": {"image": "postgres:${PG_VERSION}"}})
    with pytest.raises(ValueError, match="PG_VERSION"):
        scan.third_party_images(repo)


def test_every_third_party_image_in_the_real_compose_files_is_listed():
    images = scan.third_party_images()
    # The consumer file ships everywhere, so this holds on the public mirror too.
    assert any("postiz-app" in i for i in images)
    assert not [i for i in images if i.startswith(("poindexter-", "pytorch/"))]


@pytest.mark.parametrize(
    ("match", "expected"),
    [
        (_match(kev=True), 1),
        (_match(kev=True, state="not-fixed"), 0),
        (_match(severity="Critical"), 0),
    ],
)
def test_only_an_exploited_flaw_with_a_fix_counts(match, expected):
    assert len(scan.exploited({"matches": [match]})) == expected


def _fake_grype(tmp_path: Path, body: str) -> str:
    path = tmp_path / "grype"
    path.write_text(
        f"#!{sys.executable}\nimport sys\nif sys.argv[1:3] == ['db', 'update']: sys.exit(0)\n{body}\n"
    )
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return str(path)


@pytest.mark.parametrize(
    ("body", "code", "says"),
    [
        (f"print({json.dumps(json.dumps({'matches': [_match(kev=True)]}))})", 1, "CVE-1: node 1.0"),
        (f"print({json.dumps(json.dumps({'matches': [_match(severity='Critical')]}))})", 0, "| 0 | 1 |"),
        ("print('no such image', file=sys.stderr); sys.exit(1)", 2, "no such image"),
        ("print('{}')", 2, "no 'matches' field"),
    ],
)
def test_exit_code_and_report(tmp_path, capsys, monkeypatch, body, code, says):
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    assert scan.main(["--grype", _fake_grype(tmp_path, body), "--image", "x:1"]) == code
    assert says in capsys.readouterr().out


def test_a_scan_that_died_gets_a_second_turn_on_its_own(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    seen = tmp_path / "seen"
    body = (
        "import os, pathlib\n"
        f"seen = pathlib.Path({str(seen)!r})\n"
        "if not seen.exists(): seen.touch(); os._exit(137)\n"
        "print('{\"matches\": []}')"
    )
    assert scan.main(["--grype", _fake_grype(tmp_path, body), "--image", "x:1"]) == 0
    assert "1 of 1 image(s) scanned" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("image", "flaw", "today", "accepted"),
    [
        ("host:5000/a/b:v1", "CVE-1", date(2027, 1, 31), True),
        ("host:5000/a/b@sha256:0", "CVE-1", date(2027, 1, 1), True),
        ("host:5000/a/b:v1", "CVE-1", date(2027, 2, 1), False),
        ("host:5000/a/b:v1", "CVE-10", date(2027, 1, 1), False),
        ("host:5000/a/other:v1", "CVE-1", date(2027, 1, 1), False),
    ],
)
def test_acceptance_is_per_image_and_flaw_and_runs_out(monkeypatch, image, flaw, today, accepted):
    monkeypatch.setattr(
        scan, "ACCEPTED", {("host:5000/a/b", "CVE-1"): (date(2027, 1, 31), "why")}
    )
    assert bool(scan.accepted_reason(image, f"{flaw}: node 1.0 (fixed in 2)", today)) is accepted


def test_an_accepted_flaw_is_reported_and_does_not_fail(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.setattr(scan, "ACCEPTED", {("x", "CVE-1"): (date.max, "not reachable")})
    body = f"print({json.dumps(json.dumps({'matches': [_match(kev=True)]}))})"
    assert scan.main(["--grype", _fake_grype(tmp_path, body), "--image", "x:1"]) == 0
    assert "not reachable" in capsys.readouterr().out


def test_every_accepted_image_is_one_we_run():
    images = scan.third_party_images()
    if not (scan.REPO / "docker-compose.local.yml").exists():
        pytest.skip("the operator compose file is stripped here")
    not_run = {
        repo for repo, _flaw in scan.ACCEPTED
        if not any(i.startswith((f"{repo}:", f"{repo}@")) for i in images)
    }
    assert not_run == set()


def test_no_images_is_not_a_pass(monkeypatch):
    monkeypatch.setattr(scan, "third_party_images", list)
    assert scan.main(["--grype", "unused"]) == 2
