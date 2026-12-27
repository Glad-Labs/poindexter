"""Weekly triage: run sweep script + keyword area-labels + Discord digest."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

import _common as c
import httpx

AREA_KEYWORDS: dict[str, tuple[str, ...]] = {
    "backend": ("fastapi", "asyncpg", "worker", "service layer", "endpoint"),
    "frontend": ("next.js", "nextjs", "react", "public-site", "vercel"),
    "testing": ("pytest", "unit test", "coverage", "flaky test"),
    "infra": ("docker", "compose", "container", "deploy"),
    "monitoring": ("grafana", "prometheus", "dashboard", "panel", "loki", "alert"),
    "pipeline": ("canonical_blog", "graph_def", "atom", "qa rail", "template_runner"),
    "monetization": ("adsense", "affiliate", "revenue", "stripe", "lemon squeezy"),
}


def pick_area_label(body: str) -> str | None:
    """The one area whose keywords appear as whole words, else None.

    Whole words (plural allowed), because a substring match read "atomic" as
    the pipeline area and "reactive" as the frontend.
    """
    low = body.lower()
    hits = [
        area for area, kws in AREA_KEYWORDS.items()
        if any(re.search(rf"\b{re.escape(k)}s?\b", low) for k in kws)
    ]
    return hits[0] if len(hits) == 1 else None


def summarize_gaps(report: dict[str, Any]) -> tuple[list[tuple[str, int, str]], list[str], int]:
    """Turn the sweep's report into (area labels to add, digest lines, bare milestones).

    ``report`` is ``run_weekly_sweep.py``'s ``report`` object: ``{repo: {"gaps":
    [...]}}``, one ``services.triage.sweep.find_gaps`` row per issue. An issue
    that lacks only a milestone is counted, not listed: nearly every open issue
    does, and a list of all of them would bury the ones that need a decision.
    """
    labels: list[tuple[str, int, str]] = []
    lines: list[str] = []
    bare_milestones = 0
    for repo, entry in report.items():
        for gap in entry["gaps"]:
            missing = []
            if gap["missing_type"] and not gap["derived_type"]:
                missing.append("type")
            if gap["missing_area"]:
                area = pick_area_label(f"{gap['title']}\n{gap['body_excerpt']}")
                if area:
                    labels.append((repo, gap["number"], area))
                else:
                    missing.append("area")
            if gap["missing_priority"]:
                missing.append("priority")
            bare_milestones += bool(gap["missing_milestone"])
            if missing:
                lines.append(
                    f"{repo.split('/')[-1]} {gap['number']}: needs {', '.join(missing)}: "
                    f"{gap['title'][:70]}"
                )
    return labels, lines, bare_milestones


def _repo_root() -> Path:
    return next(p for p in Path(__file__).resolve().parents if (p / "CLAUDE.md").exists())


def main() -> int:
    log = c.get_logger("triage-sweep")
    root = _repo_root()
    sweep = c.run(
        # sys.executable = the launching main-env python (the worktree/shared
        # checkout has the deps run_weekly_sweep needs).
        [sys.executable, str(root / "scripts" / "triage" / "run_weekly_sweep.py")],
        cwd=str(root / "src" / "cofounder_agent"),
    )
    if sweep.returncode != 0:
        log.error("sweep failed (rc=%s): %s", sweep.returncode, (sweep.stderr or "")[-500:])
        return 1
    # A renamed or missing key must raise here. Reading it with a default is how
    # this session logged "proposals=0" every week until 2026-12-26.
    labels, lines, bare_milestones = summarize_gaps(json.loads(sweep.stdout)["report"])
    for repo, number, area in labels:
        c.gh("issue", "edit", "--repo", repo, str(number), "--add-label", area)
    webhook = c.bootstrap_value("discord_ops_webhook_url")
    if webhook and (labels or lines):
        head = (
            f"**Weekly triage:** {len(lines)} issues need a label decision, "
            f"{len(labels)} area labels added, {bare_milestones} without a milestone"
        )
        body = "\n".join([head, *lines[:25]])
        try:
            httpx.post(webhook, json={"content": body[:1900]}, timeout=15)
        except httpx.HTTPError as exc:
            log.warning("discord post failed: %s", exc)
    log.info(
        "need_decision=%d area_labels=%d no_milestone=%d",
        len(lines), len(labels), bare_milestones,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
