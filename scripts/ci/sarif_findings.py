#!/usr/bin/env python3
# mirror-tree-exempt: reads the SARIF file its workflow's scan step just wrote, not the tree
"""Print the findings in a SARIF file, worst first.

grype's action writes its results to a SARIF file and logs only "Found
vulnerabilities with level 'high' or higher". The private repo can't upload
SARIF to GitHub, so a red weekly scan never said which package was at fault.

Usage: sarif_findings.py <file.sarif> [--min-score 7.0]

Always exits 0 on a readable file: the scan step decides pass or fail. Also
appends the list to ``$GITHUB_STEP_SUMMARY`` when that is set. Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


def findings(sarif: dict, min_score: float) -> list[tuple[float, str, str]]:
    """``(score, rule id, message)`` for each result at or above ``min_score``.

    A rule with no score is kept and sorts first: unknown is not low.
    """
    found = set()
    for run in sarif.get("runs", []):
        rules = {r["id"]: r for r in run.get("tool", {}).get("driver", {}).get("rules", [])}
        for result in run.get("results", []):
            rule_id = result.get("ruleId", "?")
            raw = rules.get(rule_id, {}).get("properties", {}).get("security-severity")
            score = float(raw) if raw else 10.0
            if score >= min_score:
                message = " ".join(result.get("message", {}).get("text", "").split())
                found.add((score, rule_id, message))
    return sorted(found, key=lambda f: (-f[0], f[1], f[2]))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("sarif", type=Path)
    parser.add_argument("--min-score", type=float, default=7.0)
    args = parser.parse_args(argv)

    try:
        sarif = json.loads(args.sarif.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"sarif_findings: cannot read {args.sarif}: {exc}", file=sys.stderr)
        return 2

    found = findings(sarif, args.min_score)
    lines = [f"{len(found)} finding(s) scored {args.min_score} or higher"]
    lines += [f"- {score:.1f} {rule_id}: {message}" for score, rule_id, message in found]
    print("\n".join(lines))
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
