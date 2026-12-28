"""``patch.dict(sys.modules, ...)`` must not leave two copies of a module.

See "Layer 3.4" in ``conftest.py``: a module first imported inside the block
used to stay reachable through its parent package after ``sys.modules`` had
forgotten it, so the next test patched a copy the code no longer used.
"""

from __future__ import annotations

import importlib
import sys
import types
from unittest.mock import patch

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture
def package(tmp_path, monkeypatch):
    pkg = tmp_path / "patched_pkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("")
    (pkg / "late.py").write_text("def answer():\n    return 'real'\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    yield importlib.import_module("patched_pkg")
    for name in ("patched_pkg", "patched_pkg.late"):
        sys.modules.pop(name, None)


def test_a_later_patch_reaches_the_code(package, monkeypatch):
    with patch.dict(sys.modules, {"some_stub": types.ModuleType("some_stub")}):
        importlib.import_module("patched_pkg.late")
    assert not hasattr(package, "late")

    monkeypatch.setattr("patched_pkg.late.answer", lambda: "patched")
    assert importlib.import_module("patched_pkg.late").answer() == "patched"


def test_a_module_imported_before_is_left_alone(package):
    before = importlib.import_module("patched_pkg.late")
    with patch.dict(sys.modules, {"some_stub": types.ModuleType("some_stub")}):
        pass
    assert package.late is before
    assert sys.modules["patched_pkg.late"] is before


def test_an_ordinary_dict_still_restores():
    target = {"a": 1}
    with patch.dict(target, {"b": 2}):
        assert target == {"a": 1, "b": 2}
    assert target == {"a": 1}
