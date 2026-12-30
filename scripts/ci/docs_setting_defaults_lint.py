#!/usr/bin/env python3
"""CI lint: a default a doc states is the default a fresh install gets.

Docs list settings in tables with a "Default" column. The value moves in
``settings_defaults.py`` and the table stays behind: on 2026-12-30, 8 of the
documented defaults were wrong, among them a restart threshold (20 GB for
16) and the size of the writer's research snippets (500 characters for 2000).

A row is checked when one cell is a setting's name in backticks and the default
cell starts with a value in backticks. Anything else in that cell is prose
("see below", "(empty)") and is left alone, as is a name no seed holds: plugin
options use the same table shape.

A sentence is checked too, where it reads "`some_setting` (default 600)" or
"(default `600`)". A setting seeded empty is left alone there: the doc then
gives what the code falls back to.

Run:

    python scripts/ci/docs_setting_defaults_lint.py   # exit 0 = clean, 1 = wrong
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib_scan_floor import require_dir, require_scanned  # noqa: E402
from settings_seed_value_drift_lint import _baseline, _defaults  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
DOCS = REPO_ROOT / "docs"
#: Generated from the seeds, or a dated record of what was true then.
SKIP = ("docs/reference/app-settings.md", "docs/superpowers/")

_KEY = re.compile(r"`([a-z0-9_.]+)`")
_VALUE = re.compile(r"`([^`]*)`")
_SENTENCE = re.compile(
    r"`([a-z0-9_.]+)`\s+\(default:?\s+(?:`([^`]*)`|\**(\d[\d,]*(?:\.\d+)?|true|false)(?:x|s|h)?\b(?!\.\d))"
)


def _same(documented: str, seeded: str) -> bool:
    try:
        return float(documented.replace(",", "")) == float(seeded)
    except ValueError:
        # A table cell writes a pipe as \| and a newline as \n.
        plain = documented.replace("\\|", "|").strip("\"'")
        return plain in (seeded, seeded.replace("\n", "\\n"))


def wrong_in_sentences(text: str, seeds: dict[str, str]) -> tuple[int, list[tuple[int, str, str, str]]]:
    """The same answer as :func:`wrong_defaults`, for "`key` (default X)" in prose."""
    checked, wrong = 0, []
    for m in _SENTENCE.finditer(text):
        key, documented = m[1], m[2] if m[2] is not None else m[3]
        seeded = seeds.get(key)
        if not seeded:
            continue
        checked += 1
        # A model pin is often written without the router's prefix.
        if not (_same(documented, seeded) or _same(documented, seeded.removeprefix("ollama/"))):
            wrong.append((text.count("\n", 0, m.start()) + 1, key, documented, seeded))
    return checked, wrong


def wrong_defaults(text: str, seeds: dict[str, str]) -> tuple[int, list[tuple[int, str, str, str]]]:
    """``(rows checked, [(line, key, documented, seeded), ...])`` for one page."""
    checked, wrong = 0, []
    column: int | None = None
    in_table = False
    for number, line in enumerate(text.splitlines(), 1):
        if not line.startswith("|"):
            in_table = False
            continue
        cells = [c.strip() for c in re.split(r"(?<!\\)\|", line)[1:-1]]
        if not in_table:
            in_table = True
            column = next((i for i, c in enumerate(cells) if c.lower().startswith("default")), None)
            continue
        if column is None or column >= len(cells):
            continue
        key = next(
            (m[1] for i, c in enumerate(cells) if i != column and (m := _KEY.fullmatch(c))), None,
        )
        value = _VALUE.match(cells[column])
        if key not in seeds or value is None:
            continue
        checked += 1
        if not _same(value[1], seeds[key]):
            wrong.append((number, key, value[1], seeds[key]))
    return checked, wrong


def main() -> int:
    require_dir(DOCS, lint="docs_setting_defaults_lint")
    seeds = {**_baseline(), **_defaults()}
    pages = [
        p for pattern in ("docs/**/*.md", "docs/**/*.mdx", "mcp-server*/README.md")
        for p in sorted(REPO_ROOT.glob(pattern))
        if not p.relative_to(REPO_ROOT).as_posix().startswith(SKIP)
    ]
    total, failed = 0, False
    for page in pages:
        text = page.read_text(encoding="utf-8")
        found = [wrong_defaults(text, seeds), wrong_in_sentences(text, seeds)]
        total += sum(checked for checked, _ in found)
        for number, key, documented, seeded in [w for _, wrong in found for w in wrong]:
            failed = True
            print(f"{page.relative_to(REPO_ROOT)}:{number}: {key} is `{seeded[:80]}`, not `{documented[:80]}`")
    require_scanned(total, lint="docs_setting_defaults_lint", what="documented defaults", roots=(DOCS,))
    if failed:
        print("\nA fresh install gets the first value. Correct the doc, or the seed if the doc is right.")
        return 1
    print(f"docs_setting_defaults_lint: clean ({total} documented defaults checked)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
