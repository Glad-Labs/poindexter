#!/usr/bin/env python3
"""CI lint: every published docs page parses as MDX.

The docs site (Mintlify) parses every page it builds as MDX, ``.md`` files
included: everything in ``docs.json`` and every other file under ``docs/`` that
``.mintignore`` does not exclude. A page that does not parse is not built, and the site serves a
404 for it. Nothing in this repo noticed: the file exists, its links resolve,
and the only signal is a reader landing on "page not found".

Found 2026-12-23 by fetching all 78 published pages from the live site: 10
returned 404, among them the anti-hallucination page, troubleshooting, the
ports table and both generated references. Compiling the tree with
``@mdx-js/mdx`` named 15 that fail (five more would have died on their next
rebuild). Every failure was one of four things, outside code:

1. ``<`` before a character that cannot start a tag name: ``<2 samples``,
   ``<$0.001``, ``<=``. Write ``&lt;`` or reword.
2. A placeholder or an HTML comment written as a tag: ``<reason>``, ``<URL>``,
   ``<Title>``, ``<!-- note -->``, and autolinks ``<https://...>``. Put
   placeholders in backticks; write links as ``[text](url)``.
3. A void HTML tag left open: ``<img>``, ``<br>``. Write ``<br />``.
4. ``{`` or ``}`` in prose. MDX reads a brace as a JavaScript expression. Put
   it in backticks or a fenced block. An INDENTED code block does not count:
   MDX has no indented code, so its braces are prose.

This lint is those four rules, checked against the real compiler when it was
written: it flagged exactly the 15 pages the compiler rejected and none of the
63 it accepted. It is an approximation, deliberately on the strict side. If it
and the docs site ever disagree, the site is right: fix the lint.

``.mdx`` pages use JSX on purpose (``<Card title="...">``, ``{...}`` props), so
rules 2 and 4 are applied to ``.md`` pages only; rule 1 applies to both.

Run:

    python scripts/ci/docs_mdx_safety_lint.py      # exit 0 = clean, 1 = unsafe

Carries its own scan floor (``lib_scan_floor``): no pages found is a failure.
"""

from __future__ import annotations

import fnmatch
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib_scan_floor import require_scanned  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
DOCS_JSON = REPO_ROOT / "docs.json"
PAGE_SUFFIXES = (".mdx", ".md")

# HTML elements the docs use as real markup. Anything else written as a tag in
# a ``.md`` page is a placeholder that MDX would try to parse as an element.
KNOWN_TAGS = frozenset({
    "a", "b", "br", "code", "details", "div", "em", "hr", "i", "img", "kbd",
    "li", "ol", "p", "pre", "span", "strong", "sub", "summary", "sup", "table",
    "tbody", "td", "th", "thead", "tr", "ul",
})
VOID_TAGS = frozenset({"br", "hr", "img"})

_FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,})")
_TAG = re.compile(r"<(/?)([A-Za-z][A-Za-z0-9_.:-]*)([^<>]*)>")


def strip_code(text: str) -> str:
    """``text`` with fenced blocks and inline code spans blanked out.

    Line structure is kept so reported line numbers stay true. Inline spans
    follow CommonMark: a run of N backticks closes at the next run of exactly
    N, and may cross a line break inside a paragraph. (A first attempt that
    matched spans one line at a time read the second half of a wrapped span as
    prose.)
    """
    out: list[str] = []
    fence: str | None = None
    for line in text.split("\n"):
        m = _FENCE.match(line)
        if fence is None and m:
            fence = m.group(1)[0] * 3
            out.append("")
            continue
        if fence is not None:
            if line.strip().startswith(fence) and not line.strip().strip(fence[0]):
                fence = None
            out.append("")
            continue
        out.append(line)
    def blank(match: re.Match[str]) -> str:
        return re.sub(r"[^\n]", " ", match.group(0))

    def span(ticks: int, *, multiline: bool) -> re.Pattern[str]:
        run = re.escape("`" * ticks)
        inner = r"(?:(?!\n[ \t]*\n).)*?" if multiline else r"[^\n]*?"
        return re.compile(rf"(?<!`){run}(?!`){inner}(?<!`){run}(?!`)", re.S)

    # A table row is its own world: a span cannot cross a cell, and a lone
    # backtick in one row (a description cut mid-span) must not pair with one
    # in the next. Blank table spans line by line first.
    for i, line in enumerate(out):
        if line.lstrip().startswith("|"):
            for ticks in (3, 2, 1):
                line = span(ticks, multiline=False).sub(blank, line)
            out[i] = line.replace("`", " ")
    body = "\n".join(out)

    # Longest runs first, so a ``double`` span is not split by the single rule.
    for ticks in (3, 2, 1):
        body = span(ticks, multiline=True).sub(blank, body)
    return body


def _line_start_problems(text: str) -> list[tuple[int, str]]:
    """A line that BEGINS with ``{`` is an expression even inside a code span.

    MDX decides block structure before inline code, so a span that wraps and
    puts ``{"error": ...}`` at the start of its second line is parsed as a
    JavaScript expression (``image-ocr-text-gate.md`` was dead this way).
    Only a fenced block protects it.
    """
    found: list[tuple[int, str]] = []
    fence: str | None = None
    for lineno, line in enumerate(text.split("\n"), 1):
        m = _FENCE.match(line)
        if fence is None and m:
            fence = m.group(1)[0] * 3
            continue
        if fence is not None:
            if line.strip().startswith(fence) and not line.strip().strip(fence[0]):
                fence = None
            continue
        if line.lstrip(" \t>").startswith("{"):
            found.append((lineno, "line starts with '{' (an expression even inside a wrapped code span; rewrap or fence it)"))
    return found


def problems_in(text: str, *, jsx_allowed: bool) -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = [] if jsx_allowed else _line_start_problems(text)
    for lineno, line in enumerate(strip_code(text).split("\n"), 1):
        if "<!--" in line:
            found.append((lineno, "HTML comment (MDX has none; use a blockquote)"))
        for m in re.finditer(r"<(?![A-Za-z/!\s]|$)", line):
            found.append((lineno, f"bare '<' before {line[m.end():m.end() + 6]!r} (write &lt;)"))
        if jsx_allowed:
            continue
        for m in _TAG.finditer(line):
            closing, name, rest = m.group(1), m.group(2), m.group(3)
            lowered = name.lower()
            if lowered not in KNOWN_TAGS:
                found.append((lineno, f"<{name}> is not markup (use backticks or [text](url))"))
            elif lowered in VOID_TAGS and not closing and not rest.rstrip().endswith("/"):
                found.append((lineno, f"<{name}> must be self-closed: <{name} />"))
        if re.search(r"[{}]", line):
            found.append((lineno, "brace in prose (MDX reads it as an expression; use backticks)"))
    return found


def _mintignored() -> list[str]:
    path = REPO_ROOT / ".mintignore"
    if not path.is_file():
        return []
    return [
        line.strip() for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


def _is_ignored(relative: str, patterns: list[str]) -> bool:
    for pattern in patterns:
        if pattern.endswith("/"):
            if relative.startswith(pattern):
                return True
        elif fnmatch.fnmatch(relative, pattern):
            return True
    return False


def published_pages() -> list[Path]:
    """Every page the docs site builds: the navigation, plus every other
    ``.md`` / ``.mdx`` under ``docs/`` that ``.mintignore`` does not exclude.

    The site serves a page whether or not the navigation lists it (the pages
    in the navigation link to dozens that are not), so an unlisted page that
    does not parse is a dead link target. Checked 2026-12-23: 169 files are
    built, 78 are in the navigation, and six of the other 91 did not parse.
    """
    nav = json.loads(DOCS_JSON.read_text(encoding="utf-8"))
    names: list[str] = []

    def walk(node: object) -> None:
        if isinstance(node, str):
            names.append(node)
        elif isinstance(node, list):
            for item in node:
                walk(item)
        elif isinstance(node, dict):
            for key in ("pages", "groups", "tabs", "navigation", "anchors", "dropdowns"):
                if key in node:
                    walk(node[key])

    walk(nav.get("navigation"))
    pages: list[Path] = []
    for name in names:
        for suffix in PAGE_SUFFIXES:
            candidate = REPO_ROOT / f"{name}{suffix}"
            if candidate.is_file():
                pages.append(candidate)
                break
    ignored = _mintignored()
    seen = set(pages)
    docs_dir = REPO_ROOT / "docs"
    if docs_dir.is_dir():
        for candidate in sorted(docs_dir.rglob("*")):
            if candidate.suffix not in PAGE_SUFFIXES or candidate in seen:
                continue
            if _is_ignored(candidate.relative_to(REPO_ROOT).as_posix(), ignored):
                continue
            pages.append(candidate)
    return pages


def main() -> int:
    if not DOCS_JSON.is_file():
        print(f"docs_mdx_safety_lint: docs.json not found at {DOCS_JSON}", file=sys.stderr)
        return 1
    pages = published_pages()
    require_scanned(len(pages), lint="docs_mdx_safety_lint", what="published pages", roots=(DOCS_JSON,))
    bad = 0
    for page in pages:
        found = problems_in(
            page.read_text(encoding="utf-8"), jsx_allowed=page.suffix == ".mdx",
        )
        for lineno, why in found:
            print(f"  {page.relative_to(REPO_ROOT)}:{lineno}  {why}")
        bad += bool(found)
    if bad:
        print(
            f"docs_mdx_safety_lint: {bad} of {len(pages)} published page(s) would not "
            "parse on the docs site (it serves a 404 for a page that does not build).",
            file=sys.stderr,
        )
        return 1
    print(f"docs_mdx_safety_lint: clean — {len(pages)} published page(s) are MDX-safe.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
