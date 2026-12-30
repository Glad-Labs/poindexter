"""``scripts/ci/docs_setting_defaults_lint.py``: a documented default is the real one."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest


def _load():
    for parent in Path(__file__).resolve().parents:
        path = parent / "scripts" / "ci" / "docs_setting_defaults_lint.py"
        if path.is_file():
            spec = importlib.util.spec_from_file_location("docs_setting_defaults_lint", path)
            module = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = module
            spec.loader.exec_module(module)
            return module
    raise AssertionError("lint not found above this test")


lint = _load()
SEEDS = {"some_limit": "2000", "a_pattern": "a|b", "a_template": "x\ny", "is_empty": ""}
HEAD = "| Key | Default | Meaning |\n| --- | --- | --- |\n"


@pytest.mark.parametrize("row, checked, wrong", [
    ("| `some_limit` | `500` | x |", 1, 1),
    ("| `some_limit` | `2,000` (characters) | x |", 1, 0),
    ("| `a_pattern` | `a\\|b` | x |", 1, 0),
    ("| `a_template` | `x\\ny` | x |", 1, 0),
    ("| `is_empty` | `` | x |", 1, 0),
    ("| `some_limit` | see below | x |", 0, 0),
    ("| `a_plugin_option` | `500` | x |", 0, 0),
])
def test_one_row(row, checked, wrong):
    got, bad = lint.wrong_defaults(HEAD + row, SEEDS)
    assert (got, len(bad)) == (checked, wrong)


def test_a_table_with_no_default_column_is_left_alone():
    text = HEAD + "| `some_limit` | `2000` | x |\n\n| Key | Tuned |\n| --- | --- |\n| `some_limit` | `9` |"
    assert lint.wrong_defaults(text, SEEDS) == (1, [])


def test_the_repo_is_clean(capsys):
    assert lint.main() == 0, capsys.readouterr().out
