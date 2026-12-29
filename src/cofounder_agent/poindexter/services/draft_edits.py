"""Apply a model's sentence-level edits to a draft, in code.

A model asked to retype a whole article to change one sentence mostly fails:
between 2026-08-28 and 2026-12-27 the contradiction reviser answered with its
own planning notes, or with a rewrite of the wrong length, 11 times out of 15,
and each time the contradiction stayed in the article. Here the model names the
sentence and its replacement, and everything it did not name is byte-identical
by construction.

An edit is applied only when the code can prove it is that small:

- its ``find`` text occurs exactly once in the draft (curly quotes and line
  breaks aside, which models normalise while copying);
- it does not overlap an edit already accepted, end a sentence halfway, or
  touch a section heading;
- it keeps every image marker and link the sentence carried, and adds none;
- it states no new fact: no number, number word or model name that was not in
  the sentence, and no name swapped for another.

The last rule is the one that matters. The reviser sees the draft and not the
sources, so when two passages disagree about a fact it guesses which is right.
In the first test of this module it moved a measured "27,130 calls" from the
model that made them to one that did not. An edit may qualify a claim or cut
it. A disagreement about a fact is left in place and reported.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

_KEEP_RE = re.compile(r"\[[A-Z][A-Z-]*(?:-\d+)?:[^\]]*\]|https?://[^\s)\]\"'<>]+")
# Anything carrying a digit: 27,130 / $0.31 / Zen5 / Qwen2.5-32B / 84-core.
_FACT_TOKEN_RE = re.compile(r"[A-Za-z]*\d[\w.,-]*")
_NUMBER_WORD_RE = re.compile(
    r"\b(?:zero|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"twenty|thirty|forty|fifty|hundreds?|thousands?|millions?|billions?|half|"
    r"twice|double|triple)\b", re.I,
)
# A capitalised word that does not open a sentence.
_NAME_RE = re.compile(r"(?<![.!?:]\s)(?<=[\w,;)'\"]\s)[A-Z][\w'-]*")
_LOOSE = {"'": "['\u2018\u2019]", '"': '["\u201c\u201d]'}


@dataclass
class EditResult:
    """The edited draft, with what was applied and why the rest was not."""

    text: str
    applied: list[tuple[str, str]] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)


def _facts(text: str) -> set[str]:
    tokens = {t.rstrip(".,-").replace(",", "").lower() for t in _FACT_TOKEN_RE.findall(text)}
    return tokens | {w.lower() for w in _NUMBER_WORD_RE.findall(text)}


def _locate(draft: str, find: str) -> list[tuple[int, int]]:
    """Every span of ``draft`` that ``find`` copies, exactly or loosely."""
    find = find.strip()
    exact = [(m.start(), m.end()) for m in re.finditer(re.escape(find), draft)]
    if exact:
        return exact
    plain = find.translate({0x2018: "'", 0x2019: "'", 0x201C: '"', 0x201D: '"'})
    pattern = r"\s+".join(
        "".join(_LOOSE.get(ch, re.escape(ch)) for ch in word) for word in plain.split()
    )
    return [(m.start(), m.end()) for m in re.finditer(pattern, draft)]


def _content_problem(old: str, new: str) -> str:
    """Why replacing ``old`` with ``new`` is more than a clarification."""
    if Counter(_KEEP_RE.findall(old)) != Counter(_KEEP_RE.findall(new)):
        return "changes an image marker or a link"
    added = _facts(new) - _facts(old)
    if added:
        return "states a new fact: " + ", ".join(sorted(added))
    old_names, new_names = set(_NAME_RE.findall(old)), set(_NAME_RE.findall(new))
    gained = {n for n in new_names - old_names if n not in old}
    lost = {n for n in old_names - new_names if n not in new}
    if gained and lost:
        return f"swaps a name: {', '.join(sorted(lost))} for {', '.join(sorted(gained))}"
    return ""


def _seam_problem(old: str, new: str, following: str) -> str:
    """Whether ``new`` closes a sentence the draft goes on with ("automated., and")."""
    ends_sentence = new[-1:] in ".!?" and old[-1:] not in ".!?"
    return "breaks the sentence it sits in" if ends_sentence and following.strip() else ""


def apply_edits(draft: str, edits: Any) -> EditResult:
    """Apply every provable ``{"find", "replace"}`` edit; skip and name the rest."""
    result = EditResult(text=draft)
    spans: list[tuple[int, int, str]] = []
    for raw in edits if isinstance(edits, list) else []:
        find = raw.get("find") if isinstance(raw, dict) else None
        replace = raw.get("replace") if isinstance(raw, dict) else None
        if not isinstance(find, str) or not isinstance(replace, str) or not find.strip():
            result.skipped.append("malformed edit")
            continue
        found = _locate(draft, find)
        if len(found) != 1:
            result.skipped.append(
                "text not in the draft" if not found else f"text occurs {len(found)} times"
            )
            continue
        start, end = found[0]
        old, new = draft[start:end], replace.strip()
        if old == new:
            result.skipped.append("no change")
            continue
        if any(start < e and s < end for s, e, _ in spans):
            result.skipped.append("overlaps another edit")
            continue
        line_start = draft.rfind("\n", 0, start) + 1
        if re.search(r"^#{1,6}\s", draft[line_start:end], re.M):
            result.skipped.append("changes a heading")
            continue
        problem = _content_problem(old, new) or _seam_problem(old, new, draft[end:end + 1])
        if problem:
            result.skipped.append(problem)
            continue
        spans.append((start, end, new))
        result.applied.append((old, new))
    for start, end, replace in sorted(spans, reverse=True):
        result.text = result.text[:start] + replace + result.text[end:]
    return result


__all__ = ["EditResult", "apply_edits"]
