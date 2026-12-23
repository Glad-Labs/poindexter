"""A default a doc states for a seeded setting is the value an install gets.

Why this file exists: on 2026-12-23 sixteen lines across six published pages
stated a "default" that no install has ever run with. Each quoted the literal
in the code's ``config.get(key, <fallback>)`` call, while the row is seeded
with a different value and the seed is what the code reads:
``qa_final_score_threshold`` "default 70" (seeded 80),
``qa_vision_check_enabled`` "default false" (seeded true),
``qa_gate_timeout_seconds`` "default 60" (seeded 240), ``ragas_enabled``
"default off" (seeded true). A reader tuning from those pages starts from the
wrong number.

The check is deliberately narrow so it has no false positives to wave through:
it reads only a number or a boolean stated in parentheses directly after a
backticked setting name, e.g. ``qa_final_score_threshold`` (default ``70``),
and only for a key the baseline or ``DEFAULTS`` seeds with a number or a
boolean. To quote the code's own fallback, say so in other words ("the code
falls back to 60"), which this does not read.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

from poindexter.services.settings_defaults import DEFAULTS

REPO = next(
    p for p in Path(__file__).resolve().parents if (p / "docs.json").is_file()
)
SEEDS_SQL = (
    REPO / "src" / "cofounder_agent" / "poindexter" / "services" / "migrations"
    / "0000_baseline.seeds.sql"
)

# Generated from the seeds themselves, or dated records of how things stood.
_SKIP = re.compile(r"docs/reference/app-settings\.md$|20\d\d-\d\d-\d\d|^docs/audits/")

_STATED = re.compile(
    r"`(?:app_settings\.)?(?P<key>[a-z][a-z0-9_.]*)`"
    r"\s*\(\s*(?:code-)?(?:defaults?(?: to| is)?|seeded)[:\s]\s*"
    r"`?(?P<value>-?\d+(?:\.\d+)?|true|false|on|off)`?"
    r"(?P<unit>\s?(?:s|h|m|ms|min|minutes?|seconds?|hours?|days?|%))?"
    r"(?=[\s,;.)/×x]|$)",
    re.IGNORECASE,
)

# The same statement written the other way round: (default `key=70`).
_STATED_KEY_EQUALS = re.compile(
    r"(?:defaults?|seeded)[^`\n]{0,25}"
    r"`(?P<key>[a-z][a-z0-9_.]*)\s*=\s*['\"]?"
    r"(?P<value>-?\d+(?:\.\d+)?|true|false)['\"]?`",
    re.IGNORECASE,
)

_TRUE = {"true", "on"}
_FALSE = {"false", "off"}


def _seeded() -> dict[str, str]:
    """What a fresh install holds: the baseline's value where it seeds the
    key, else ``DEFAULTS``' (both are ON CONFLICT DO NOTHING; baseline runs
    first)."""
    text = SEEDS_SQL.read_text(encoding="utf-8")
    baseline = dict(
        re.findall(
            r"INSERT INTO app_settings \(key[^)]*\) VALUES \('([^']+)', '((?:[^']|'')*)'",
            text,
        )
    )
    merged = dict(DEFAULTS)
    merged.update(baseline)
    return merged


def _canon(value: str) -> str | None:
    """A number or boolean in one spelling; None for anything else."""
    v = value.strip().lower()
    if v in _TRUE:
        return "true"
    if v in _FALSE:
        return "false"
    try:
        return repr(float(v))
    except ValueError:
        return None


def _pages() -> list[Path]:
    spec = importlib.util.spec_from_file_location(
        "docs_mdx_safety_lint", REPO / "scripts" / "ci" / "docs_mdx_safety_lint.py",
    )
    lint = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lint)
    pages = [REPO / "README.md", *lint.published_pages()]
    return [
        p for p in pages
        if p.is_file() and not _SKIP.search(p.relative_to(REPO).as_posix())
    ]


def mismatches(text: str, seeded: dict[str, str]) -> list[tuple[int, str, str, str]]:
    found = []
    for lineno, line in enumerate(text.splitlines(), 1):
        for m in _STATED.finditer(line):
            key = m.group("key")
            if key not in seeded:
                continue
            # "`a` / `b` (defaults `1` / `2`)": the first value belongs to
            # `a`, not to the key the parenthesis follows. Pairs are not read.
            if line[m.end():].lstrip("` ").startswith(("/", "×")):
                continue
            want = _canon(seeded[key])
            said = _canon(m.group("value"))
            if want is None or said is None or want == said:
                continue
            found.append((lineno, key, m.group("value"), seeded[key]))
        for m in _STATED_KEY_EQUALS.finditer(line):
            key = m.group("key")
            if key not in seeded:
                continue
            want = _canon(seeded[key])
            said = _canon(m.group("value"))
            if want is None or said is None or want == said:
                continue
            found.append((lineno, key, m.group("value"), seeded[key]))
    return found


def test_stated_defaults_match_the_seeds():
    seeded = _seeded()
    pages = _pages()
    assert len(pages) >= 100, f"only {len(pages)} pages found"
    checked = 0
    problems = []
    for page in pages:
        text = page.read_text(encoding="utf-8")
        checked += sum(1 for m in _STATED.finditer(text) if m.group("key") in seeded)
        for lineno, key, said, want in mismatches(text, seeded):
            problems.append(
                f"{page.relative_to(REPO).as_posix()}:{lineno}  `{key}` is "
                f"stated as {said}, but an install is seeded with {want!r}"
            )
    assert checked >= 100, f"only {checked} stated defaults were read"
    assert not problems, (
        "These pages state a default no install has. State the seeded value; "
        "to quote the code's own fallback, say 'the code falls back to N'.\n"
        + "\n".join(problems)
    )


@pytest.mark.parametrize(
    "line, key",
    [
        ("- `qa_final_score_threshold` (default `70`) — approval cut-off.",
         "qa_final_score_threshold"),
        ("Opt-in via `qa_vision_check_enabled` (default false).",
         "qa_vision_check_enabled"),
        ("use `qa_gate_timeout_seconds` (default 60s).", "qa_gate_timeout_seconds"),
        ("the `ragas_enabled` (default: off) switch", "ragas_enabled"),
        # multi_model_qa.md:16, missed by the first pass of this test
        ("a configurable threshold (default `qa_final_score_threshold=70`).",
         "qa_final_score_threshold"),
    ],
)
def test_the_lines_that_were_wrong_are_caught(line, key):
    hits = mismatches(line, _seeded())
    assert [h[1] for h in hits] == [key]


@pytest.mark.parametrize(
    "line",
    [
        # the seeded value, in either wording, with or without a unit
        "- `qa_final_score_threshold` (seeded `80`) — approval cut-off.",
        "`qa_gate_timeout_seconds` (default 240s)",
        "`qa_vision_check_enabled` (default `true`)",
        "`ragas_enabled` (default on)",
        # the code's fallback, said in words this check does not read
        "`qa_gate_timeout_seconds` (seeded 240; the code falls back to 60)",
        "a configurable threshold (seeded `qa_final_score_threshold=80`).",
        # a pair of settings with a pair of values is not read
        "- `qa_gate_max_tokens` / `qa_gate_timeout_seconds` (seeded `600` / `240`).",
        # not a seeded setting, and a non-numeric default
        "`not_a_real_setting` (default 5)",
        "`pipeline_critic_model` (default `phi4:14b`)",
    ],
)
def test_correct_and_unreadable_lines_pass(line):
    assert mismatches(line, _seeded()) == []
