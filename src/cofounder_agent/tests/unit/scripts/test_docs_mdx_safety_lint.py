"""``scripts/ci/docs_mdx_safety_lint.py``: a published page must parse as MDX.

On 2026-12-23 ten of the 78 published pages returned 404 on the live docs
site because they did not parse, and nothing in the repo knew. Each case below
is one of the constructs that killed a real page, or one the lint must leave
alone so it does not cry wolf.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest


def _repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "docs.json").is_file() and (parent / "scripts" / "ci").is_dir():
            return parent
    raise AssertionError("repo root not found above this test")


REPO = _repo_root()


def _load(name: str, relative: str):
    spec = importlib.util.spec_from_file_location(name, REPO / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


lint = _load("docs_mdx_safety_lint", "scripts/ci/docs_mdx_safety_lint.py")
docs_mdx = _load("docs_mdx", "scripts/docs_mdx.py")


def _why(text: str, *, jsx_allowed: bool = False) -> list[str]:
    return [why for _line, why in lint.problems_in(text, jsx_allowed=jsx_allowed)]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # anti-hallucination.md:227, troubleshooting.md:480
        ("on all four skip paths (empty content, <2 valid samples)", "bare '<'"),
        # litellm-cutover-rollback.md:116
        ("electricity_kwh populated, cost_usd <$0.001), the rollback", "bare '<'"),
        # publish-scheduling.md:110
        ('"Approved but NOT scheduled — <reason>".', "<reason> is not markup"),
        # ports.md:35, troubleshooting.md:1263
        ("install it from <https://www.example.org/> first", "is not markup"),
        # services.md:717 (a docstring's first line)
        ("replace [IMAGE-N] markers with <img> tags.", "must be self-closed"),
        # anti-hallucination.md:1121 — compiles, then throws when rendered
        ("restating two of {topic, angle} in the first lines", "brace in prose"),
        # the first generated cli-commands.md
        ("<!-- GENERATED: do not edit -->", "HTML comment"),
        # voice-stt-tts.md:192 — MDX has no indented code blocks
        ('    {"error": {"message": "not found"}}', "brace in prose"),
        # image-ocr-text-gate.md:177 — a code span that wraps and puts the
        # brace at the start of its second line is still an expression
        ('`413` too large; `503\n{"error": "ocr_unavailable"}` the engine failed', "line starts with '{'"),
    ],
)
def test_flags_what_killed_a_real_page(text, expected):
    assert any(expected in why for why in _why(text)), _why(text)


@pytest.mark.parametrize(
    "text",
    [
        "the limit is `<2` samples and `{topic}` is a placeholder",
        "free VRAM 24.0 GB < 25 GB required",  # '<' then a space is text
        "```bash\ncurl -d '{}' http://localhost/<id>\n```",
        "a line break<br />and <details><summary>more</summary>text</details>",
        "a span that `wraps <across\na line> break` stays code",
        "| `key` | `[{\"a\": 1}...` | a description cut `mid span |\n| `k2` | `{}` | fine |",
        "written as &lt;title&gt; and &#123;x&#125;",
    ],
)
def test_leaves_safe_text_alone(text):
    assert _why(text) == []


def test_mdx_pages_may_use_jsx_but_not_a_bare_less_than():
    page = '<Card title="x" icon="plug">\n  {" "}text\n</Card>\n\nruns in <30ms'
    why = _why(page, jsx_allowed=True)
    assert len(why) == 1
    assert "bare '<'" in why[0]


def test_pages_outside_the_navigation_are_checked_too():
    """The site builds every docs file ``.mintignore`` does not exclude, and
    pages in the navigation link to dozens that are not in it. Six of those
    were dead when only the navigation was scanned."""
    names = {p.relative_to(REPO).as_posix() for p in lint.published_pages()}
    nav = json.loads((REPO / "docs.json").read_text(encoding="utf-8"))
    assert "docs/architecture/overview.md" in names  # in the navigation
    assert "docs/operations/game-mode.md" in names  # linked, not in the navigation
    assert '"docs/operations/game-mode"' not in json.dumps(nav)
    # ...and what the site is told to skip is skipped here.
    assert not any(n.startswith("docs/superpowers/") for n in names)


def test_every_published_page_is_safe():
    pages = lint.published_pages()
    assert len(pages) >= 100, f"only {len(pages)} published pages found"
    bad = {
        page.relative_to(REPO).as_posix(): found
        for page in pages
        if (found := lint.problems_in(
            page.read_text(encoding="utf-8"), jsx_allowed=page.suffix == ".mdx",
        ))
    }
    assert not bad, bad


@pytest.mark.parametrize(
    ("raw", "safe"),
    [
        ("the <title> of `<SLUG>` {x}", "the &lt;title&gt; of `<SLUG>` &#123;x&#125;"),
        ("cut `mid <span", "cut `mid &lt;span"),  # a lone backtick is literal
        ("a `b` c `d <e", "a `b` c `d &lt;e"),
        ("plain", "plain"),
    ],
)
def test_generators_escape_outside_code_only(raw, safe):
    assert docs_mdx.mdx_safe(raw) == safe
    # And what the generators emit is what the lint accepts.
    assert _why(docs_mdx.mdx_safe(raw)) == []
