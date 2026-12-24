"""Loading the re-ranker must not stop the event loop.

2026-12-24: a rebuilt worker had no copy of the cross-encoder, and the boot
warm-up downloaded it on the event loop. uvicorn opens its port when the loop is
free, so the API refused every connection until the download ended.
"""

from __future__ import annotations

import ast
import asyncio
import sys
import threading
import time
import types
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

pytest.importorskip("llama_index.core")

import poindexter.services.rag_engine as rag  # noqa: E402

LOAD_SECONDS = 0.3


@pytest.fixture
def slow_model(monkeypatch):
    """sentence_transformers whose model takes a while; yields the load log."""
    loads: list[int] = []

    class _Slow:
        def __init__(self, name, device=None, revision=None):
            loads.append(threading.get_ident())
            time.sleep(LOAD_SECONDS)

        def predict(self, pairs):
            return [0.0 for _ in pairs]

    fake = types.ModuleType("sentence_transformers")
    fake.CrossEncoder = _Slow
    monkeypatch.setitem(sys.modules, "sentence_transformers", fake)
    rag._RERANKER_CACHE.clear()
    yield loads
    rag._RERANKER_CACHE.clear()


def _retriever(inner):
    return rag._build_rerank_retriever_class()(inner=inner, top_k=1, site_config=None)


async def test_the_loop_keeps_running_while_the_first_query_loads_the_model(slow_model):
    from llama_index.core.schema import NodeWithScore, QueryBundle, TextNode

    inner = MagicMock()
    inner._aretrieve = AsyncMock(
        return_value=[NodeWithScore(node=TextNode(text="a", id_="posts:A"), score=0.5)]
    )
    query = asyncio.create_task(_retriever(inner)._aretrieve(QueryBundle(query_str="q")))
    ticks = 0
    while not query.done():
        await asyncio.sleep(0.01)
        ticks += 1
    assert len(await query) == 1
    assert ticks >= 5, "the event loop stood still during the load"
    assert slow_model == [t for t in slow_model if t != threading.get_ident()]


def test_two_callers_share_one_load(slow_model):
    r = _retriever(object())
    with ThreadPoolExecutor(2) as pool:
        first, second = pool.map(lambda _: r._get_model(), range(2))
    assert first is second
    assert len(slow_model) == 1


def test_the_boot_warm_up_loads_in_a_thread():
    root = next(p for p in Path(__file__).resolve().parents if (p / "main.py").is_file())
    tree = ast.parse((root / "main.py").read_text(encoding="utf-8"))
    warm = next(
        n for n in ast.walk(tree)
        if isinstance(n, ast.AsyncFunctionDef) and n.name == "_warm_reranker"
    )
    called = [
        n.func.attr for n in ast.walk(warm)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
    ]
    assert "to_thread" in called
    assert "_get_model" not in called, "a direct call blocks the event loop"
