"""``render_table``: a long value must not push its row out of line."""

from __future__ import annotations

import pytest

from poindexter.cli._dataplane import Column, render_table

_COLUMNS: list[Column] = [("name", "NAME", 6, None), ("state", "STATE", 9, None)]


def test_long_value_widens_its_whole_column(capsys: pytest.CaptureFixture[str]) -> None:
    rows = [{"name": "a", "state": "enabled"}, {"name": "embeddings_collapse", "state": "disabled"}]
    render_table(rows, _COLUMNS, empty="(none)")
    header, first, second = capsys.readouterr().out.splitlines()
    assert header.index("STATE") == first.index("enabled") == second.index("disabled")


def test_short_values_keep_the_declared_width(capsys: pytest.CaptureFixture[str]) -> None:
    render_table([{"name": "a", "state": None}], _COLUMNS, empty="(none)")
    header, row = capsys.readouterr().out.splitlines()
    assert header == "NAME   STATE    "
    assert row == "a" + " " * 15


def test_no_rows_prints_the_empty_text(capsys: pytest.CaptureFixture[str]) -> None:
    render_table([], _COLUMNS, empty="(none)")
    assert capsys.readouterr().out == "(none)\n"
