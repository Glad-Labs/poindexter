"""The published docs only quote ``poindexter`` commands that exist.

Earned 2026-12-23. The published pages quoted about 70 commands and flags the
CLI does not have: a whole ``topics list / approve / reject / propose``
section (a queue retired months earlier), every ``poindexter niche ...``
command (never shipped under that name), ``auth mint-token --client``,
``setup --rotate-secrets``, ``jobs run``. Nothing checked, because a wrong
command in prose breaks no build.

Two checks, both derived from the click tree rather than a hand-kept list:

* the generated command index is current, and
* every ``poindexter ...`` invocation in a published page resolves: the
  command path exists and each ``--flag`` belongs to it.
"""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import click
import pytest


def _repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "docs.json").is_file() and (parent / "scripts").is_dir():
            return parent
    raise AssertionError("repo root (docs.json + scripts/) not found above this test")


REPO = _repo_root()

# Generated from the live ``app_settings`` descriptions, not written as docs:
# a wrong command there is a wrong description in the database, fixed there.
_GENERATED_FROM_DATA = {"docs/reference/app-settings.md"}

# ``poindexter`` followed by a word that is prose, not a command.
_COMMAND_RE = re.compile(r"(?<![\w/.-])poindexter((?:[ \t]+[^\s`|;&)\"'\\]+)+)")
_WORD_RE = re.compile(r"[a-z][a-z0-9-]+")
_FLAG_RE = re.compile(r"--[a-z][a-z0-9-]*")


def _load_generator():
    spec = importlib.util.spec_from_file_location(
        "regen_cli_doc", REPO / "scripts" / "regen-cli-doc.py",
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _full_tree() -> dict[tuple[str, ...], click.Command]:
    """Every command, hidden deprecated aliases included: docs may still
    mention an alias, and it does run."""
    from poindexter.cli.app import main as root

    tree: dict[tuple[str, ...], click.Command] = {}

    def walk(cmd, path):
        tree[path] = cmd
        if isinstance(cmd, click.Group):
            ctx = click.Context(cmd)
            for name in cmd.list_commands(ctx):
                sub = cmd.get_command(ctx, name)
                if sub is not None:
                    walk(sub, path + (name,))

    walk(root, ())
    return tree


def _flags(cmd: click.Command) -> set[str]:
    out: set[str] = set()
    for p in cmd.params:
        for opt in list(getattr(p, "opts", [])) + list(getattr(p, "secondary_opts", [])):
            out.add(opt)
    return out


def _published_pages() -> list[Path]:
    nav = json.loads((REPO / "docs.json").read_text(encoding="utf-8"))
    pages: list[str] = []

    def walk(node):
        if isinstance(node, str):
            pages.append(node)
        elif isinstance(node, list):
            for item in node:
                walk(item)
        elif isinstance(node, dict):
            for key in ("pages", "groups", "tabs", "navigation", "anchors", "dropdowns"):
                if key in node:
                    walk(node[key])

    walk(nav.get("navigation"))
    files = [REPO / "README.md"]
    for page in pages:
        for ext in (".md", ".mdx"):
            candidate = REPO / f"{page}{ext}"
            if candidate.is_file():
                files.append(candidate)
    return [f for f in files if f.relative_to(REPO).as_posix() not in _GENERATED_FROM_DATA]


def _problems(tree, files) -> tuple[list[str], int]:
    top_level = {p[0] for p in tree if len(p) == 1}
    problems: list[str] = []
    checked = 0
    for path in files:
        rel = path.relative_to(REPO).as_posix() if path.is_relative_to(REPO) else path.name
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for match in _COMMAND_RE.finditer(line):
                raw = match.group(1).split()
                if "#" in raw:  # a trailing shell comment is not arguments
                    raw = raw[: raw.index("#")]
                tokens = [t.strip("`.,:") for t in raw]
                i = 0
                while i < len(tokens) and tokens[i].startswith("-"):
                    i += 1
                if i >= len(tokens) or tokens[i] not in top_level:
                    continue  # prose: "poindexter stack", "poindexter is ..."
                cmd_path: tuple[str, ...] = ()
                while i < len(tokens) and cmd_path + (tokens[i],) in tree:
                    cmd_path += (tokens[i],)
                    i += 1
                checked += 1
                cmd = tree[cmd_path]
                rest = tokens[i:]
                where = f"{rel}:{lineno}"
                shown = "poindexter " + " ".join(cmd_path)
                if isinstance(cmd, click.Group) and rest and _WORD_RE.fullmatch(rest[0]):
                    problems.append(f"{where}  no such command: {shown} {rest[0]}")
                    continue
                known = set()
                for depth in range(len(cmd_path) + 1):
                    known |= _flags(tree[cmd_path[:depth]])
                for token in rest:
                    flag = token.split("=")[0]
                    if _FLAG_RE.fullmatch(flag) and flag not in known and flag != "--help":
                        problems.append(f"{where}  no such option: {shown} {flag}")
    return problems, checked


def test_generated_command_index_is_current():
    generator = _load_generator()
    committed = generator.OUT.read_text(encoding="utf-8")
    assert committed == generator.render(), (
        "docs/reference/cli-commands.md is out of date — run "
        "`python ../../scripts/regen-cli-doc.py` from src/cofounder_agent "
        "in the backend environment"
    )


def test_generated_command_index_parses_as_mdx():
    """The docs site parses pages as MDX. A raw ``<tag>``, ``{`` or an HTML
    comment outside a code span fails the build of that page, and the site
    serves a 404 for it: the first version of this page did, because three
    help lines mention ``<title>``, ``<img>`` and ``<slug>``."""
    generator = _load_generator()
    offenders = []
    for lineno, line in enumerate(generator.render().splitlines(), 1):
        outside_code = "".join(line.split("`")[0::2])
        if re.search(r"[<{}]", outside_code):
            offenders.append(f"{lineno}: {line[:100]}")
    assert not offenders, "not MDX-safe:\n" + "\n".join(offenders)


def test_mdx_safe_leaves_code_spans_alone():
    generator = _load_generator()
    assert generator.mdx_safe("the <title> of `<SLUG>` {x}") == (
        "the &lt;title&gt; of `<SLUG>` &#123;x&#125;"
    )


def test_published_docs_quote_only_commands_that_exist():
    files = _published_pages()
    # A renamed docs.json key or an emptied nav must not read as "all clean".
    assert len(files) >= 40, f"only {len(files)} published pages found"
    problems, checked = _problems(_full_tree(), files)
    assert checked >= 100, f"only {checked} command invocations were examined"
    assert not problems, "published docs quote commands the CLI does not have:\n" + "\n".join(problems)


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("run `poindexter topics list --json` to see them", "no such command: poindexter topics list"),
        ("poindexter auth mint-token --client cli", "no such option: poindexter auth mint-token --client"),
        ("poindexter setup --rotate-secrets", "no such option: poindexter setup --rotate-secrets"),
    ],
)
def test_the_checker_catches_what_it_was_written_for(tmp_path, line, expected):
    """Positive control: the three shapes found on 2026-12-23 are each caught,
    so a clean run means the docs are clean, not that the scan is blind."""
    page = tmp_path / "control.md"
    page.write_text(line + "\n", encoding="utf-8")
    problems, checked = _problems(_full_tree(), [page])
    assert checked == 1
    assert any(expected in p for p in problems), problems


def test_the_checker_passes_real_commands(tmp_path):
    page = tmp_path / "control.md"
    page.write_text(
        "poindexter topics sweep --niche glad-labs\n"
        "run `poindexter settings set some_key value --secret` once\n"
        "the poindexter stack is a set of containers\n",
        encoding="utf-8",
    )
    problems, checked = _problems(_full_tree(), [page])
    assert checked == 2
    assert problems == []
