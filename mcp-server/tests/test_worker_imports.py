"""Every worker module this server imports must load in THIS server's venv.

The tools import ``poindexter.*`` from the checkout inside the function body, so
a package the worker has and this venv lacks shows up only when somebody calls
the tool. ``aiolimiter`` did that to the memory tools and ``get_post_count``:
the server started clean, reported healthy, and answered every call with
``ModuleNotFoundError``.
"""
from __future__ import annotations

import ast
import importlib
import sys
from pathlib import Path

import pytest

SERVER_DIR = Path(__file__).resolve().parent.parent
for path in (SERVER_DIR, SERVER_DIR.parent / "src" / "cofounder_agent"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

# Loaded by the worker code a tool calls, not by an import in the server:
# store_memory embeds through the dispatcher's native Ollama provider.
REACHED_AT_CALL_TIME = {"poindexter.services.ollama_client"}


def _worker_modules() -> set[str]:
    found: set[str] = set()
    for name in ("server.py", "http_server.py"):
        for node in ast.walk(ast.parse((SERVER_DIR / name).read_text())):
            if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "poindexter":
                found.add(node.module)
    return found


def test_the_walk_finds_the_tools_imports() -> None:
    assert len(_worker_modules()) >= 15


@pytest.mark.parametrize("module", sorted(_worker_modules() | REACHED_AT_CALL_TIME))
def test_worker_module_loads(module: str) -> None:
    importlib.import_module(module)
