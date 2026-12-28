"""The docs' list of plugin kinds you can add must match what the code loads.

``ENTRY_POINT_GROUPS`` declares groups that nothing reads. The README and the
docs home page used to offer all of them, so a package that registered a
Reviewer or a PublishAdapter would have been ignored without a word.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from poindexter.plugins.registry import ENTRY_POINT_GROUPS

_PACKAGE = Path(__file__).resolve()
while not (_PACKAGE / "poindexter" / "plugins" / "registry.py").exists():
    _PACKAGE = _PACKAGE.parent
_REPO = _PACKAGE.parents[1]
_DOC = _REPO / "docs" / "architecture" / "plugin-architecture.md"

# These define and re-export the accessors; they don't use them.
_NOT_CALLERS = {"plugins/registry.py", "plugins/__init__.py"}


def _groups_with_a_caller() -> set[str]:
    accessors = {f"get_{key}": key for key in ENTRY_POINT_GROUPS}
    accessors["get_all_llm_providers"] = "llm_providers"
    root = _PACKAGE / "poindexter"
    files = [
        p for p in root.rglob("*.py")
        if p.relative_to(root).as_posix() not in _NOT_CALLERS
    ]
    assert len(files) > 100
    called: set[str] = set()
    for path in [*files, _PACKAGE / "main.py"]:
        text = path.read_text(encoding="utf-8")
        if "get_" not in text:
            continue
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.Call):
                name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
                if name in accessors:
                    called.add(accessors[name])
    return called


def test_docs_list_exactly_the_groups_something_loads() -> None:
    if not _DOC.exists():
        pytest.skip("docs are not in this checkout")
    text = _DOC.read_text(encoding="utf-8")
    listed = set(re.findall(r"^\|.*\| `poindexter\.(\w+)`", text, flags=re.M))
    assert listed == _groups_with_a_caller()
