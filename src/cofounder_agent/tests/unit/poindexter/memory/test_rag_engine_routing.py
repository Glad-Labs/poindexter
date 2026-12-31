"""Tests for the optional LlamaIndex routing in MemoryClient.search.

Lane D #329 sub-issue 4 — when ``app_settings.rag_engine_enabled =
'true'`` AND no ``writer`` filter is supplied, ``MemoryClient.search``
delegates to ``services.rag_engine.get_rag_retriever``. Otherwise the
legacy inline-pgvector path runs unchanged.

These tests stub the rag_engine module + the MemoryClient pool so we
can exercise the routing logic without a real DB or llama-index
runtime.
"""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from poindexter.memory.client import MemoryClient, MemoryHit


def _make_client_with_pool(pool):
    """Construct a MemoryClient with internals pre-wired to a fake pool.

    Skips the real connect() path so we don't touch the network. The
    DSN is bogus — `_require_pool` short-circuits because `_pool` is
    already set.
    """
    client = MemoryClient(dsn="postgresql://stub:stub@localhost/stub")
    client._pool = pool
    return client


class _FakePoolWithSetting:
    """Minimal asyncpg-pool stand-in that returns rag_engine_enabled."""

    def __init__(self, value: str | None):
        self._value = value

    def acquire(self):
        outer = self

        class _Conn:
            async def __aenter__(self_inner):
                return self_inner

            async def __aexit__(self_inner, *_a):
                return False

            async def fetchrow(self_inner, sql, *_args):
                if "rag_engine_enabled" in sql:
                    return (
                        {"value": outer._value} if outer._value is not None else None
                    )
                return None

            async def fetch(self_inner, *_a, **_k):
                return []

        return _Conn()


@pytest.mark.unit
class TestRagEngineEnabledFlag:
    @pytest.mark.asyncio
    async def test_default_off_when_setting_missing(self):
        client = _make_client_with_pool(_FakePoolWithSetting(None))
        assert await client._rag_engine_enabled() is False

    @pytest.mark.asyncio
    async def test_true_setting_enables(self):
        client = _make_client_with_pool(_FakePoolWithSetting("true"))
        assert await client._rag_engine_enabled() is True

    @pytest.mark.asyncio
    async def test_false_setting_disables(self):
        client = _make_client_with_pool(_FakePoolWithSetting("false"))
        assert await client._rag_engine_enabled() is False

    @pytest.mark.asyncio
    async def test_arbitrary_truthy_strings_accepted(self):
        for value in ("True", "1", "yes", "on", "TRUE"):
            client = _make_client_with_pool(_FakePoolWithSetting(value))
            assert await client._rag_engine_enabled() is True, value


@pytest.mark.unit
class TestSearchRoutingThroughRagEngine:
    """Search routing logic — when does MemoryClient hit rag_engine vs legacy?"""

    @pytest.mark.asyncio
    async def test_writer_filter_skips_rag_engine(self):
        """The retriever has no writer filter today, so writer-filtered
        queries always fall through to the legacy pgvector path."""
        client = _make_client_with_pool(_FakePoolWithSetting("true"))
        with patch.object(
            client,
            "_search_via_rag_engine",
            new=AsyncMock(),
        ) as rag_mock, patch.object(
            client, "embed", new=AsyncMock(return_value=[0.0] * 768),
        ):
            await client.search("query", writer="claude-code", limit=5)

        rag_mock.assert_not_called()

    @pytest.mark.asyncio
    async def test_leaving_summaries_out_skips_rag_engine(self):
        """The retriever cannot leave summary rows out, so asking for that has
        to take the path that can. It used to be ignored."""
        client = _make_client_with_pool(_FakePoolWithSetting("true"))
        with patch.object(
            client, "_search_via_rag_engine", new=AsyncMock(),
        ) as rag_mock, patch.object(
            client, "embed", new=AsyncMock(return_value=[0.0] * 768),
        ):
            await client.search("query", include_summaries=False, limit=5)

        rag_mock.assert_not_called()

    @pytest.mark.asyncio
    async def test_disabled_skips_rag_engine(self):
        client = _make_client_with_pool(_FakePoolWithSetting("false"))
        with patch.object(
            client,
            "_search_via_rag_engine",
            new=AsyncMock(),
        ) as rag_mock, patch.object(
            client, "embed", new=AsyncMock(return_value=[0.0] * 768),
        ):
            await client.search("query", limit=5)

        rag_mock.assert_not_called()

    @pytest.mark.asyncio
    async def test_enabled_routes_through_rag_engine(self):
        client = _make_client_with_pool(_FakePoolWithSetting("true"))
        expected = [
            MemoryHit(
                source_table="memory",
                source_id="m1",
                similarity=0.92,
                text_preview="hello",
                writer=None,
                origin_path=None,
                metadata={},
            )
        ]
        with patch.object(
            client,
            "_search_via_rag_engine",
            new=AsyncMock(return_value=expected),
        ) as rag_mock:
            result = await client.search("query", limit=5)

        rag_mock.assert_called_once()
        assert result == expected

    @pytest.mark.asyncio
    async def test_rag_engine_failure_falls_back_to_legacy(self):
        """Loud fallback per `feedback_no_silent_defaults`. Search
        keeps working (fallback to legacy) BUT all three surfaces
        fire so the regression can't hide:
          1. WARNING log
          2. audit_log row
          3. notify_operator
        """
        client = _make_client_with_pool(_FakePoolWithSetting("true"))
        notify_mock = AsyncMock()
        with patch.object(
            client,
            "_search_via_rag_engine",
            new=AsyncMock(side_effect=RuntimeError("llama exploded")),
        ), patch.object(
            client, "embed", new=AsyncMock(return_value=[0.0] * 768),
        ), patch(
            "poindexter.services.audit_log.audit_log_bg",
        ) as audit_mock, patch(
            "poindexter.services.integrations.operator_notify.notify_operator",
            new=notify_mock,
        ):
            # Should not raise — fall through to legacy path which
            # returns [] given our fake pool's empty fetch.
            result = await client.search("query", limit=5)

        assert result == []
        # Surface 2: audit_log fired with the right event_type.
        audit_mock.assert_called_once()
        args, kwargs = audit_mock.call_args
        assert args[0] == "rag_engine_fallback"
        assert kwargs.get("severity") == "warning"
        assert "exception_type" in args[2]
        assert args[2]["exception_type"] == "RuntimeError"
        # Surface 3: operator notification fired (non-critical).
        notify_mock.assert_called_once()
        notify_args, notify_kwargs = notify_mock.call_args
        assert "rag_engine fallback" in notify_args[0]
        assert "RuntimeError" in notify_args[0]
        assert notify_kwargs.get("critical") is False

    @pytest.mark.asyncio
    async def test_fallback_survives_audit_logger_uninitialised(self):
        """Surfaces are independent: if audit_log_bg raises (logger not
        wired up yet), the operator notification still fires and the
        search still returns results. No surface can suppress another."""
        client = _make_client_with_pool(_FakePoolWithSetting("true"))
        notify_mock = AsyncMock()
        with patch.object(
            client,
            "_search_via_rag_engine",
            new=AsyncMock(side_effect=RuntimeError("llama exploded")),
        ), patch.object(
            client, "embed", new=AsyncMock(return_value=[0.0] * 768),
        ), patch(
            "poindexter.services.audit_log.audit_log_bg",
            side_effect=RuntimeError("audit not initialised"),
        ), patch(
            "poindexter.services.integrations.operator_notify.notify_operator",
            new=notify_mock,
        ):
            result = await client.search("query", limit=5)

        assert result == []
        notify_mock.assert_called_once()

    @pytest.mark.asyncio
    async def test_fallback_survives_notify_failure(self):
        """If notify_operator itself raises, search must still work
        and the legacy path must still run. notify failure is logged
        at debug, never re-raised."""
        client = _make_client_with_pool(_FakePoolWithSetting("true"))
        with patch.object(
            client,
            "_search_via_rag_engine",
            new=AsyncMock(side_effect=RuntimeError("llama exploded")),
        ), patch.object(
            client, "embed", new=AsyncMock(return_value=[0.0] * 768),
        ), patch(
            "poindexter.services.audit_log.audit_log_bg",
        ), patch(
            "poindexter.services.integrations.operator_notify.notify_operator",
            new=AsyncMock(side_effect=RuntimeError("discord webhook down")),
        ):
            # Must not raise.
            result = await client.search("query", limit=5)
        assert result == []


@pytest.mark.unit
class TestRagEngineHitConversion:
    """``_search_via_rag_engine`` converts NodeWithScore → MemoryHit."""

    @pytest.mark.asyncio
    async def test_metadata_round_trips(self):
        """writer + origin_path land on the MemoryHit (via retriever
        metadata), and the remaining metadata stays intact."""
        client = _make_client_with_pool(_FakePoolWithSetting("true"))

        # Stub get_rag_retriever to return a retriever whose aretrieve
        # yields one fake node.
        node = SimpleNamespace(
            text="example text",
            metadata={
                "source_table": "memory",
                "source_id": "m1",
                "writer": "claude-code",
                "origin_path": "/projects/foo",
                "extra": "kept",
            },
        )
        nws = SimpleNamespace(node=node, score=0.87)

        retriever = SimpleNamespace(
            aretrieve=AsyncMock(return_value=[nws]),
        )
        with patch(
            "poindexter.services.rag_engine.get_rag_retriever",
            new=AsyncMock(return_value=retriever),
        ):
            hits = await client._search_via_rag_engine(
                "query",
                source_table=None,
                min_similarity=0.0,
                limit=5,
            )

        assert len(hits) == 1
        h = hits[0]
        assert h.source_table == "memory"
        assert h.source_id == "m1"
        assert h.text_preview == "example text"
        assert h.writer == "claude-code"
        assert h.origin_path == "/projects/foo"
        assert h.similarity == pytest.approx(0.87)
        # source_table/id/writer/origin_path were extracted; extra
        # metadata stays in the metadata dict.
        assert h.metadata == {"extra": "kept"}

    @pytest.mark.asyncio
    async def test_empty_retriever_returns_empty_list(self):
        client = _make_client_with_pool(_FakePoolWithSetting("true"))
        retriever = SimpleNamespace(aretrieve=AsyncMock(return_value=[]))
        with patch(
            "poindexter.services.rag_engine.get_rag_retriever",
            new=AsyncMock(return_value=retriever),
        ):
            hits = await client._search_via_rag_engine(
                "query",
                source_table=None,
                min_similarity=0.0,
                limit=5,
            )
        assert hits == []

    @pytest.mark.asyncio
    async def test_source_table_passed_as_source_filter(self):
        client = _make_client_with_pool(_FakePoolWithSetting("true"))
        retriever = SimpleNamespace(aretrieve=AsyncMock(return_value=[]))
        get_mock = AsyncMock(return_value=retriever)
        with patch("poindexter.services.rag_engine.get_rag_retriever", new=get_mock):
            await client._search_via_rag_engine(
                "query",
                source_table="posts",
                min_similarity=0.5,
                limit=10,
            )
        kwargs = get_mock.call_args.kwargs
        assert kwargs["source_filter"] == ["posts"]
        assert kwargs["min_similarity"] == 0.5
        assert kwargs["top_k"] == 10


# ---------------------------------------------------------------------------
# The retriever gets the settings, not a hand-picked few of them
#
# This client has a pool and no SiteConfig, and passed the retriever individual
# values. Each setting nobody passed fell back to a code default in silence:
# hybrid + rerank until 2026-05-27, the Ollama address until 2026-07-11 (every
# search returned nothing), the reranker's pinned revision until 2026-12-31.
# ---------------------------------------------------------------------------


class _FakePoolWithSettings:
    """Serves ``rows`` to the settings query and keeps the query's arguments."""

    def __init__(self, rows: dict[str, str | None]):
        self._rows = rows
        self.queries: list[tuple] = []

    def acquire(self):
        outer = self

        class _Conn:
            async def __aenter__(self_inner):
                return self_inner

            async def __aexit__(self_inner, *_a):
                return False

            async def fetch(self_inner, sql, *args):
                outer.queries.append((sql, *args))
                return [{"key": k, "value": v} for k, v in outer._rows.items()]

        return _Conn()


async def _retriever_kwargs(rows: dict[str, str | None], **search) -> dict:
    client = _make_client_with_pool(_FakePoolWithSettings(rows))
    get_mock = AsyncMock(
        return_value=SimpleNamespace(aretrieve=AsyncMock(return_value=[]))
    )
    with patch("poindexter.services.rag_engine.get_rag_retriever", new=get_mock):
        await client._search_via_rag_engine(
            "query", **{"source_table": None, "min_similarity": 0.3, "limit": 5, **search},
        )
    return get_mock.call_args.kwargs


@pytest.mark.unit
@pytest.mark.asyncio
class TestRetrieverGetsTheSettings:
    async def test_stored_values_reach_the_retriever(self):
        kwargs = await _retriever_kwargs({
            "rag_hybrid_enabled": "true",
            "rag_rerank_enabled": "true",
            "rag_rrf_k": "17",
            "local_llm_api_url": "http://host.docker.internal:11434",
        })
        sc = kwargs["site_config"]
        assert sc.get_bool("rag_hybrid_enabled", False) is True
        assert sc.get_int("rag_rrf_k", 60) == 17
        assert sc.get("local_llm_api_url") == "http://host.docker.internal:11434"
        assert kwargs["rerank"] is True

    async def test_blank_or_missing_value_leaves_the_code_default(self):
        kwargs = await _retriever_kwargs({"local_llm_api_url": "   ", "rag_rrf_k": None})
        assert kwargs["site_config"].get("local_llm_api_url", "fallback") == "fallback"
        assert kwargs["site_config"].get_int("rag_rrf_k", 60) == 60
        assert kwargs["rerank"] is False

    async def test_the_reranker_loads_the_pinned_revision(self):
        """An unpinned load takes whatever upstream ``main`` holds that day."""
        pytest.importorskip("llama_index.core")
        from poindexter.services.rag_engine import get_rag_retriever

        client = _make_client_with_pool(_FakePoolWithSettings({
            "rag_rerank_enabled": "true",
            "rag_rerank_model_revision": "abc123",
        }))
        built = []

        async def _capture(*args, **kwargs):
            built.append(await get_rag_retriever(*args, **kwargs))
            return SimpleNamespace(aretrieve=AsyncMock(return_value=[]))

        with patch("poindexter.services.rag_engine.get_rag_retriever", new=_capture):
            await client._search_via_rag_engine(
                "query", source_table=None, min_similarity=0.3, limit=5,
            )
        assert built[0]._revision() == "abc123"

    async def test_no_table_named_searches_every_table(self):
        """``None`` would apply ``rag_source_filter`` and hide every other table."""
        kwargs = await _retriever_kwargs({"rag_source_filter": "posts"})
        assert kwargs["source_filter"] == []

    async def test_linked_documents_stay_out(self):
        """They skip the similarity floor the duplicate checks rely on."""
        kwargs = await _retriever_kwargs({"rag_graph_expand_enabled": "true"})
        assert kwargs["graph_expand"] is False

    async def test_queries_use_the_model_the_vectors_were_stored_with(self):
        kwargs = await _retriever_kwargs({"embedding_model": "some-other-model"})
        assert kwargs["embed_model"] == "nomic-embed-text"

    async def test_reads_are_stamped(self):
        from poindexter.services import settings_read_sink

        settings_read_sink.drain_read_keys()
        kwargs = await _retriever_kwargs({"rag_rrf_k": "17"})
        kwargs["site_config"].get_int("rag_rrf_k", 60)
        assert "rag_rrf_k" in settings_read_sink.drain_read_keys()


@pytest.mark.unit
def test_every_setting_the_retriever_reads_is_loaded():
    """Derived from the source, so a new setting outside ``rag_`` fails here."""
    from poindexter.services import rag_engine

    readers = {"get", "get_int", "get_float", "get_bool", "_int"}
    read = {
        node.args[0].value
        for node in ast.walk(ast.parse(Path(rag_engine.__file__).read_text("utf-8")))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in readers
        and ast.unparse(node.func.value).endswith(("site_config", "self"))
        and node.args
        and isinstance(node.args[0], ast.Constant)
        and isinstance(node.args[0].value, str)
    }
    assert len(read) >= 15, f"the scan stopped finding reads: {sorted(read)}"
    outside_prefix = {key for key in read if not key.startswith("rag_")}
    assert outside_prefix == set(rag_engine.RAG_SETTING_KEYS)
