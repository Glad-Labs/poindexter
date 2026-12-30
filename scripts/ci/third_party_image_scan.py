#!/usr/bin/env python3
# mirror-tree-exempt: runs the grype binary its workflow downloads, and pulls images from registries
"""Scan the container images this stack runs but doesn't build.

Dependabot, trivy-fs and the SBOM scan all read this repository's lockfiles.
None of them looks inside an image somebody else published, so Postiz,
GlitchTip and Uptime Kuma sat on a Node release with an exploited flaw
(CVE-2026-111497) and every scan was green.

The image list is derived from the compose files, never typed: every
``image:`` a service runs without building it, plus the base image of every
Dockerfile compose builds. ``pytorch/pytorch`` bases are left out by name
(several GB each, and those Dockerfiles upgrade the affected packages on top).

It fails on one thing: a flaw on CISA's known-exploited list that has a fix.
Old images carry hundreds of high and critical findings nobody can act on, and
a gate that is always red stops being read. Fixable criticals are counted per
image in the summary and fail nothing. A flaw that can't be reached here and has
no patched release to move to goes in ``ACCEPTED``, with an end date.

A tag that floats (``redis:7``) is scanned as it is published today. The copy
running on a host can be older: pull it to get what this scanned.

Usage::

    third_party_image_scan.py --list
    third_party_image_scan.py --grype /path/to/grype [--image ref ...]

Exit 0 clean, 1 on an exploited flaw with a fix, 2 when an image could not be
scanned or there was nothing to scan.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
# docker-compose.local.yml is stripped from the public mirror.
COMPOSE_FILES = ("docker-compose.local.yml", "docker-compose.consumer.yml")
HEAVY_BASE_PREFIX = "pytorch/pytorch"
SCAN_TIMEOUT_SECONDS = 900
# (image without its tag, flaw) -> (last day it is accepted, why). Reported either
# way; after the date it fails again, so somebody looks for a newer release.
ACCEPTED: dict[tuple[str, str], tuple[date, str]] = {
    ("ghcr.io/gitroomhq/postiz-app", "GHSA-p4f5-76q4-ffq7"): (
        date(2027, 3, 31), "needs vite's dev server, which the container never starts"),
    ("louislam/uptime-kuma", "CVE-2026-125350"): (
        date(2027, 3, 31), "the bundled browser runs only for browser-type monitors; there are none"),
    ("ghcr.io/speaches-ai/speaches", "GHSA-86qp-5c8j-p5mr"): (
        date(2027, 3, 31), "gets past path-based access rules, and it runs without any"),
    ("ghcr.io/speaches-ai/speaches", "CVE-2026-111497"): (
        date(2027, 3, 31), "no process in the container loads the library"),
}
_FROM_RE = re.compile(
    r"^\s*FROM\s+(?:--\S+\s+)*(\S+)(?:\s+AS\s+(\S+))?", re.IGNORECASE | re.MULTILINE
)


def _base_images(dockerfile: Path) -> set[str]:
    stages: set[str] = set()
    bases: set[str] = set()
    for ref, stage in _FROM_RE.findall(dockerfile.read_text(encoding="utf-8")):
        if ref.lower() not in stages and ref != "scratch":
            bases.add(ref)
        if stage:
            stages.add(stage.lower())
    return bases


def third_party_images(repo: Path = REPO) -> list[str]:
    """Every published image the compose files run or build on, sorted."""
    used: set[str] = set()
    built_here: set[str] = set()
    bases: set[str] = set()
    for name in COMPOSE_FILES:
        path = repo / name
        if not path.exists():
            continue
        services = yaml.safe_load(path.read_text(encoding="utf-8"))["services"]
        for service in services.values():
            image = service.get("image")
            build = service.get("build")
            if not build:
                if image:
                    used.add(image)
                continue
            if image:
                built_here.add(image)
            if isinstance(build, str):
                context, dockerfile = build, "Dockerfile"
            else:
                context = build.get("context", ".")
                dockerfile = build.get("dockerfile", "Dockerfile")
            bases |= _base_images(repo / context / dockerfile)

    # ``${COMPOSE_PROJECT_NAME...}-worker`` is compose's own name for an image
    # another service builds.
    ours = {i for i in used if i in built_here or i.startswith("${COMPOSE_PROJECT_NAME")}
    images = (used - ours) | {b for b in bases if not b.startswith(HEAVY_BASE_PREFIX)}
    unresolved = sorted(i for i in images if "$" in i)
    if unresolved:
        raise ValueError(f"image names with a variable can't be scanned: {unresolved}")
    return sorted(images)


def exploited(report: dict) -> list[str]:
    """One line per known-exploited flaw that has a fix."""
    lines = set()
    for match in report["matches"]:
        vuln = match["vulnerability"]
        if vuln.get("knownExploited") and vuln.get("fix", {}).get("state") == "fixed":
            package = match["artifact"]
            fixed = ", ".join(vuln["fix"].get("versions") or ["?"])
            lines.add(f"{vuln['id']}: {package['name']} {package['version']} (fixed in {fixed})")
    return sorted(lines)


def accepted_reason(image: str, line: str, today: date) -> str | None:
    """Why ``line`` is accepted for ``image``, or None when it isn't (any more)."""
    # A registry port also holds a colon, so only the last path part has the tag.
    folder, _, name = image.partition("@")[0].rpartition("/")
    repo = f"{folder}/{name.partition(':')[0]}".lstrip("/")
    until, why = ACCEPTED.get((repo, line.partition(":")[0]), (date.min, ""))
    return f"{why}; accepted until {until}" if today <= until else None


def fixable_criticals(report: dict) -> int:
    return len({
        (m["vulnerability"]["id"], m["artifact"]["name"], m["artifact"]["version"])
        for m in report["matches"]
        if m["vulnerability"].get("severity") == "Critical"
        and m["vulnerability"].get("fix", {}).get("state") == "fixed"
    })


def scan(grype: str, image: str) -> dict:
    """grype's JSON report for ``image``, read straight from its registry."""
    done = subprocess.run(
        [grype, f"registry:{image}", "-o", "json", "-q"],
        capture_output=True, text=True, timeout=SCAN_TIMEOUT_SECONDS,
        env={**os.environ, "GRYPE_DB_AUTO_UPDATE": "false"}, check=False,
    )
    if done.returncode != 0:
        said = (done.stderr.strip().splitlines() or ["no output"])[-1][:300]
        raise RuntimeError(f"grype exited {done.returncode}: {said}")
    report = json.loads(done.stdout)
    # A real image always holds packages, and grype lists only the matches. An
    # answer without the field at all is a format change, not a clean image.
    if "matches" not in report:
        raise RuntimeError("grype's report has no 'matches' field")
    return report


def _scan_one(grype: str, image: str) -> tuple[str, dict | None, str]:
    try:
        return image, scan(grype, image), ""
    except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired) as exc:
        return image, None, f"{type(exc).__name__}: {exc}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--list", action="store_true", help="print the images and stop")
    parser.add_argument("--grype", help="path to the grype binary")
    parser.add_argument("--image", action="append", help="scan this instead (repeatable)")
    parser.add_argument("--jobs", type=int, default=3)
    args = parser.parse_args(argv)

    images = args.image or third_party_images()
    if not images:
        print("third_party_image_scan: no images found in the compose files", file=sys.stderr)
        return 2
    if args.list:
        print("\n".join(images))
        return 0
    if not args.grype:
        parser.error("--grype is required to scan")

    # Once, up front: parallel scans would each try to download the database.
    update = subprocess.run([args.grype, "db", "update"], check=False)
    if update.returncode != 0:
        print("third_party_image_scan: grype could not load its database", file=sys.stderr)
        return 2

    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        results = list(pool.map(lambda image: _scan_one(args.grype, image), images))
    # An image of several gigabytes can run the machine out of memory while two
    # others are being read. Give each one that failed a turn with nothing else
    # running before calling it unscanned.
    results = [r if r[1] is not None else _scan_one(args.grype, r[0]) for r in results]

    bad, accepted, failed = [], [], []
    table = ["| Image | Exploited, fix exists | Criticals with a fix |", "| --- | --- | --- |"]
    for image, report, error in results:
        if report is None:
            failed.append(f"- {image}: {error}")
            table.append(f"| {image} | not scanned | |")
            continue
        found = exploited(report)
        for line in found:
            why = accepted_reason(image, line, date.today())
            if why:
                accepted.append(f"- {image}: {line}. {why}")
            else:
                bad.append(f"- {image}: {line}")
        table.append(f"| {image} | {len(found)} | {fixable_criticals(report)} |")

    lines = [f"{len(images) - len(failed)} of {len(images)} image(s) scanned", ""]
    if bad:
        lines += ["Known-exploited flaws with a fix. Move the image to a release that has it:", *bad, ""]
    if accepted:
        lines += ["Known-exploited, accepted for now:", *accepted, ""]
    if failed:
        lines += ["Could not be scanned:", *failed, ""]
    lines += table
    print("\n".join(lines))
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    return 1 if bad else 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
