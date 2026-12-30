"""Every rule the validator runs has a row an operator can turn off."""

from __future__ import annotations

import ast
import inspect

import pytest

from poindexter.modules.content import content_validator
from poindexter.services import quality_scorers

pytestmark = [pytest.mark.integration_db, pytest.mark.asyncio(loop_scope="session")]


def _rules_in_code() -> set[str]:
    return {
        node.args[0].value
        for module in (content_validator, quality_scorers)
        for node in ast.walk(ast.parse(inspect.getsource(module)))
        if isinstance(node, ast.Call)
        and getattr(node.func, "id", "") in ("_enabled", "is_validator_enabled")
        and node.args and isinstance(node.args[0], ast.Constant)
    }


async def test_the_table_lists_exactly_the_rules_the_code_runs(test_pool):
    in_code = _rules_in_code()
    assert len(in_code) > 30, "the scan found too few rules to mean anything"
    rows = {r["name"] for r in await test_pool.fetch("SELECT name FROM content_validator_rules")}
    assert rows == in_code
