"""Which ``app_settings`` keys does the code name?

A setting nothing reads looks exactly like a working one: it has a row, a
description and an edit box, and changing it does nothing. ``last_read_at``
can't settle it alone, because raw SQL, shell scripts and the brain never stamp
it. On 2027-01-01 it was NULL on 1,183 keys older than 30 days, and the code
named all but a dozen or so of them.

This module answers from the code. Two callers share it, so they can't disagree:

- ``scripts/ci/settings_unread_seed_lint.py`` fails a PR that seeds a key
  nothing names. It loads this file by path, so it must stay standard library
  only and run on the CI runners' Python 3.8.
- ``ProbeZeroReaderSettingsJob`` uses it for rows no seed file defines, which CI
  never sees.

What counts as naming a key:

- The whole key inside a string. In Python only real strings count: a mention in
  a comment or docstring is not a read.
- A pattern it matches: an f-string (``f"regen_{kind}_max_attempts"``), a shell
  or JavaScript ``${...}``, a prefix constant (``"persona."``), or a SQL ``LIKE``.

Naming is not proof of reading, so this can miss a dead key. It should not
accuse a live one.
"""

from __future__ import annotations

import ast
import json
import re
from collections.abc import Iterable, Iterator
from pathlib import Path

_HOLE = "\0"
_TOKEN = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.\-]*")
_PATTERN = re.compile(r"[a-z0-9_.\-]*(?:\0[a-z0-9_.\-]*)+")
_PREFIX = re.compile(r"[a-z][a-z0-9_.]{4,}[._]")
_SQL_LIKE = re.compile(r"'([a-z0-9_.]+(?:%[a-z0-9_.]*)+)'")
_BARE_LIKE = re.compile(r"[a-z0-9_.]+(?:%[a-z0-9_.]*)+")
_SHELL_HOLE = re.compile(r"\$\{[^}]*\}|\$[A-Za-z_]\w*")
_SEED_ROW = re.compile(r"INSERT INTO app_settings \([^)]*\) VALUES \('([^']+)'")

TEMPLATE_SUFFIXES = (".sh", ".js", ".jsx", ".mjs", ".ts", ".tsx")
SQL_SUFFIXES = (".json", ".sql", ".yml", ".yaml")

# They declare keys; they don't read them. Relative to the package directory.
DECLARATION_FILES = ("services/settings_defaults.py", "services/settings_categories.py")
DECLARATION_DIRS = ("services/migrations",)


class KeyReferences:
    """Every key, and every key pattern, that a body of source text names."""

    def __init__(self) -> None:
        self.files = 0
        self._tokens: set[str] = set()
        self._patterns: dict[str, re.Pattern[str]] = {}

    def add(self, text: str, suffix: str) -> None:
        """Read one file's text. Raises ``SyntaxError`` on unparsable Python."""
        self.files += 1
        if suffix == ".py":
            for value, kind in _python_strings(text):
                if kind == "template":
                    self._add_patterns(value)
                    continue
                self._add_tokens(value)
                if kind == "string" and _PREFIX.fullmatch(value):
                    self._add_patterns(value + _HOLE)
                elif _BARE_LIKE.fullmatch(value):
                    self._add_patterns(value.replace("%", _HOLE))
                self._add_sql_likes(value)
            return
        self._add_tokens(text)
        if suffix in TEMPLATE_SUFFIXES:
            self._add_patterns(_SHELL_HOLE.sub(_HOLE, text))
        elif suffix in SQL_SUFFIXES:
            self._add_sql_likes(text)

    def names(self, key: str) -> bool:
        return key in self._tokens or any(p.match(key) for p in self._patterns.values())

    def _add_tokens(self, text: str) -> None:
        self._tokens.update(m.group(0).strip(".") for m in _TOKEN.finditer(text))

    def _add_sql_likes(self, text: str) -> None:
        for m in _SQL_LIKE.finditer(text):
            self._add_patterns(m.group(1).replace("%", _HOLE))

    def _add_patterns(self, text: str) -> None:
        for m in _PATTERN.finditer(text):
            template = m.group(0)
            if template in self._patterns or not _specific(template):
                continue
            parts = [re.escape(p) for p in template.split(_HOLE)]
            self._patterns[template] = re.compile(".+".join(parts) + r"\Z")


def _specific(template: str) -> bool:
    """Enough fixed text to mean something. ``{x}_enabled`` would vouch for 400 keys."""
    head, _, rest = template.partition(_HOLE)
    if head:
        return len(template.replace(_HOLE, "")) >= 6
    return len([w for w in re.split(r"[._\0]", rest) if w]) >= 2


def _python_strings(source: str) -> Iterator[tuple[str, str]]:
    """``(text, kind)`` for each string that is not a docstring.

    An f-string comes out whole, holes included, as a ``template``, and each of
    its fixed pieces as a ``piece``. A piece can hold a whole key, in SQL for
    instance, but it is not a prefix: the ``regen_`` of
    ``f"regen_{kind}_max_attempts"`` doesn't vouch for every ``regen_*`` key.
    """
    tree = ast.parse(source)
    docstrings = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
        and node.body
        and isinstance(node.body[0], ast.Expr)
    }
    pieces: set[int] = set()
    for node in ast.walk(tree):  # parents first, so a piece is known before it is reached
        if isinstance(node, ast.JoinedStr):
            pieces.update(id(v) for v in node.values)
            parts = [str(v.value) if isinstance(v, ast.Constant) else _HOLE for v in node.values]
            yield "".join(parts), "template"
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) not in docstrings:
                yield node.value, "piece" if id(node) in pieces else "string"


def scan(paths: Iterable[Path]) -> KeyReferences:
    refs = KeyReferences()
    for path in paths:
        refs.add(path.read_text(encoding="utf-8", errors="ignore"), path.suffix)
    return refs


def package_sources(package: Path) -> list[Path]:
    """The package's Python files, without the ones that only declare keys."""
    files = {package / f for f in DECLARATION_FILES}
    dirs = {package / d for d in DECLARATION_DIRS}
    return [
        p
        for p in sorted(package.rglob("*.py"))
        if p not in files and not dirs.intersection(p.parents)
    ]


def _dict_literal(tree: ast.Module, name: str) -> dict[str, ast.expr]:
    for node in tree.body:
        targets = node.targets if isinstance(node, ast.Assign) else [getattr(node, "target", None)]
        value = getattr(node, "value", None)
        if isinstance(value, ast.Dict) and any(
            isinstance(t, ast.Name) and t.id == name for t in targets
        ):
            return {
                k.value: v
                for k, v in zip(value.keys, value.values)  # noqa: B905 - no strict= on 3.8
                if isinstance(k, ast.Constant) and isinstance(k.value, str)
            }
    raise ValueError(f"{name} is not a dict literal in settings_defaults.py")


def seeded_keys(package: Path) -> set[str]:
    """Every key a seed file defines, without those marked deprecated."""
    tree = ast.parse((package / "services/settings_defaults.py").read_text(encoding="utf-8"))
    baseline = (package / "services/migrations/0000_baseline.seeds.sql").read_text(encoding="utf-8")
    brain = json.loads((package / "brain/seed_app_settings.json").read_text(encoding="utf-8"))
    deprecated = {
        key
        for key, meta in _dict_literal(tree, "METADATA").items()
        if isinstance(meta, ast.Dict)
        and any(
            isinstance(k, ast.Constant) and k.value == "deprecated"
            and isinstance(v, ast.Constant) and v.value is True
            for k, v in zip(meta.keys, meta.values)  # noqa: B905 - no strict= on 3.8
        )
    }
    keys = set(_dict_literal(tree, "DEFAULTS"))
    keys.update(_SEED_ROW.findall(baseline))
    keys.update(s["key"] for s in brain["settings"])
    return keys - deprecated
