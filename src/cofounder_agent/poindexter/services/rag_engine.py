"""LlamaIndex retrieval layer over our existing pgvector embeddings (#210).

Wraps the homegrown ``EmbeddingsDatabase.search_similar`` query path
behind a ``BaseRetriever`` so stages get a clean industry-standard
query interface (LlamaIndex Document / NodeWithScore conventions, Ragas
eval compatibility, OpenInference tracing hooks etc).

Doesn't migrate the storage layer — our 16k+ existing embeddings stay
in the existing ``embeddings`` table (768-dim, nomic-embed-text,
indexed via HNSW). This is a translation layer over the wire format,
not a re-shape of the data.

Why a custom BaseRetriever (not VectorStoreIndex)
-------------------------------------------------

LlamaIndex ships a ``PGVectorStore`` that expects its own schema
(``data_<index_name>`` tables). We have ~16k embeddings already
indexed across 7 source types in our schema; wholesale migration is
churn for no benefit. The ``BaseRetriever`` subclass below queries
the existing schema directly and yields ``NodeWithScore`` objects
that any LlamaIndex consumer (query engines, Ragas evaluators,
LlamaIndex chat agents, etc) accepts.

Activation
----------

The retriever is dormant until consumed. Simplest call site:

    from poindexter.services.rag_engine import get_rag_retriever
    retriever = await get_rag_retriever(pool, top_k=5)
    nodes = await retriever.aretrieve("how to bootstrap a SaaS")

Each ``NodeWithScore`` has ``node.text`` (preview / chunk),
``node.metadata`` (source_table, source_id, original metadata), and
``score`` (cosine similarity 0-1).
"""

from __future__ import annotations

import asyncio
import json
import random
import threading
from collections.abc import Iterable
from contextlib import suppress
from typing import Any

from poindexter.services.logger_config import get_logger
from poindexter.utils.exception_format import describe_exception

logger = get_logger(__name__)

# Embedding-call resilience under concurrent load (glad-labs-stack#876).
# Defaults only — tunable via app_settings ``rag_embed_retry_attempts`` /
# ``rag_embed_retry_base_delay_seconds`` (registered in settings_defaults).
_DEFAULT_EMBED_RETRY_ATTEMPTS = 3
_DEFAULT_EMBED_RETRY_BASE_DELAY = 0.25  # seconds


def _coerce_metadata(raw: Any) -> dict:
    """Normalize an ``embeddings.metadata`` value to a plain dict.

    asyncpg returns a JSONB column as either a decoded dict (when a type
    codec is registered) or the raw JSON string (the default). Calling
    ``dict()`` on the string form iterates its characters and raises
    ``ValueError: dictionary update sequence element #0 has length 1; 2 is
    required`` — the bug that silently forced every rag_engine query onto
    the legacy pgvector fallback (#554). Coerce both forms (and any
    unexpected type) to a fresh dict so retrieval never crashes here.
    """
    if isinstance(raw, str):
        if not raw.strip():
            return {}
        try:
            raw = json.loads(raw)
        except (ValueError, TypeError):
            return {}
    if isinstance(raw, dict):
        return dict(raw)
    return {}


def _retrieval_text(row: Any) -> str:
    """Return the full embedded chunk, falling back to the 500-char preview.

    ``embeddings.chunk_text`` holds the text the vector was actually computed
    over (poindexter#1033); ``text_preview`` is a ``varchar(500)`` display
    field. Building the ``TextNode`` from the preview meant retrieval matched
    on a median ~4.3k characters and handed the consumer 500 of them — and the
    cross-encoder reranker, which scores ``node.text``, saw the same fragment.

    The fallback is load-bearing, not defensive: ``chunk_text`` is NULL on
    every row written before the migration, so the column can ship ahead of
    the re-tap backfill without blanking retrieval in the meantime.
    """
    return row.get("chunk_text") or row.get("text_preview") or ""


# ---------------------------------------------------------------------------
# Embedding model — Ollama-native via LlamaIndex's adapter
# ---------------------------------------------------------------------------


# Cache key is "<model_name>@<base_url>" so a single process with multiple
# Ollama backends (rare, but supported in tests + future multi-tenant
# fleets) doesn't conflate adapters.
_EMBED_MODEL_CACHE: dict[str, Any] = {}


def _get_embed_model(
    model_name: str = "nomic-embed-text",
    base_url: str = "http://localhost:11434",
    *,
    embed_options: dict[str, Any] | None = None,
) -> Any:
    """Lazy-load + cache the Ollama embedding adapter.

    Mirrors the model used to populate the embeddings table — without
    matching, queries land in a different vector space and get poor
    similarity scores. The cache keys on (model name, base_url) so
    multiple models or backends coexist (e.g. the embedding model used
    by ``embeddings.embedding_model`` is the canonical one; future
    migrations to a different model would write to a new column / new
    index).

    ``base_url`` is the Ollama HTTP endpoint and comes from
    ``app_settings.local_llm_api_url`` via the retriever — see
    ``get_rag_retriever``. Callers should never read ``OLLAMA_BASE_URL``
    directly; that env var bypasses DB-first config (per
    `feedback_no_silent_defaults` + `feedback_db_first_config`).
    """
    opts_key = json.dumps(embed_options or {}, sort_keys=True)
    cache_key = f"{model_name}@{base_url}@{opts_key}"
    if cache_key in _EMBED_MODEL_CACHE:
        return _EMBED_MODEL_CACHE[cache_key]

    from llama_index.embeddings.ollama import OllamaEmbedding

    from poindexter.brain.docker_utils import hostside_url

    embed = OllamaEmbedding(
        model_name=model_name,
        # Stored in container form; the host CLI needs the loopback form.
        base_url=hostside_url(base_url),
        ollama_additional_kwargs=embed_options or {},
    )
    _EMBED_MODEL_CACHE[cache_key] = embed
    return embed


async def _aembed_query_with_retry(
    embed: Any,
    text: str,
    *,
    attempts: int = _DEFAULT_EMBED_RETRY_ATTEMPTS,
    base_delay: float = _DEFAULT_EMBED_RETRY_BASE_DELAY,
) -> list[float]:
    """Embed ``text`` with bounded exponential backoff + jitter.

    Under concurrent pipeline load the Ollama *embedding* endpoint
    intermittently refuses connections (``Failed to connect to Ollama``)
    even while the *chat* endpoint stays healthy — see
    glad-labs-stack#876. A single transient failure used to drop the
    writer's RAG grounding to zero context, dragging quality scores into
    refine loops. Retrying transient failures keeps grounding intact.

    The final failure is re-raised (the caller still degrades to ``[]``
    since RAG is advisory) so the failure is surfaced, not silently
    swallowed — only now after a real retry budget. ``CancelledError`` is
    a ``BaseException`` and is never caught here, so cooperative
    cancellation still propagates immediately.
    """
    attempts = max(1, int(attempts))
    last_exc: Exception | None = None
    for attempt in range(attempts):
        try:
            return await embed.aget_query_embedding(text)
        except Exception as exc:  # noqa: BLE001 — transient Ollama refusals
            last_exc = exc
            if attempt + 1 >= attempts:
                break
            delay = base_delay * (2 ** attempt) + random.uniform(0.0, base_delay)
            logger.debug(
                "[rag] embedding attempt %d/%d failed (%s); retrying in %.2fs",
                attempt + 1, attempts, exc, delay,
            )
            await asyncio.sleep(delay)
    assert last_exc is not None  # loop ran ≥1 time and never returned
    raise last_exc


# ---------------------------------------------------------------------------
# BaseRetriever subclass over our pgvector schema
# ---------------------------------------------------------------------------


class _PoindexterRetriever:
    """LlamaIndex BaseRetriever over the ``embeddings`` table.

    Defined as a forward-declared name; the actual ``BaseRetriever``
    parent is bound at first instantiation so this module can import
    even when llama-index isn't installed (the test path / minimal
    deployment shape).
    """

    pass


def _build_retriever_class():
    """Lazy-build the BaseRetriever subclass.

    Same lazy-binding pattern as ``services/guardrails_rails.py`` —
    keeps top-of-module import cheap when callers don't need it.
    """
    from llama_index.core.retrievers import BaseRetriever
    from llama_index.core.schema import NodeWithScore, QueryBundle, TextNode

    class PoindexterPGVectorRetriever(BaseRetriever):
        """Query our existing ``embeddings`` table via pgvector cosine
        similarity, return LlamaIndex NodeWithScore objects.

        Honors the existing app_settings knobs:
          - ``embedding_model`` (default 'nomic-embed-text')
          - ``rag_min_similarity`` (default 0.3)
          - ``rag_default_top_k`` (default 5)
          - ``rag_source_filter`` (CSV; default empty = all source_tables)
        """

        def __init__(
            self,
            *,
            pool: Any,
            top_k: int = 5,
            min_similarity: float = 0.3,
            source_filter: list[str] | None = None,
            model_name: str = "nomic-embed-text",
            base_url: str = "http://localhost:11434",
            retry_attempts: int = _DEFAULT_EMBED_RETRY_ATTEMPTS,
            retry_base_delay: float = _DEFAULT_EMBED_RETRY_BASE_DELAY,
            embed_options: dict[str, Any] | None = None,
        ) -> None:
            super().__init__()
            self._pool = pool
            self._top_k = top_k
            self._min_similarity = min_similarity
            self._source_filter = source_filter
            self._model_name = model_name
            self._base_url = base_url
            self._retry_attempts = retry_attempts
            self._retry_base_delay = retry_base_delay
            self._embed_options = embed_options

        async def _aretrieve(self, query_bundle: QueryBundle) -> list[NodeWithScore]:
            text = query_bundle.query_str
            if not text or not text.strip():
                return []

            embed = _get_embed_model(self._model_name, self._base_url, embed_options=self._embed_options)
            try:
                vec = await _aembed_query_with_retry(
                    embed,
                    text,
                    attempts=self._retry_attempts,
                    base_delay=self._retry_base_delay,
                )
            except Exception as e:
                # A failed query-embedding is a rail FAILURE, not an empty
                # result — RE-RAISE instead of returning []. Returning []
                # here made an unreachable/misconfigured embed endpoint
                # (e.g. this retriever's base_url pinned to localhost while
                # Path A embeds via the correctly-configured dispatcher,
                # #2303) indistinguishable from "no similar posts", so
                # MemoryClient.search never entered its except-branch: none
                # of the three loud rag_engine_fallback surfaces (WARNING +
                # audit_log + notify_operator) fired, and search never
                # degraded to the legacy Path-A query. That let a fully-dead
                # RAG layer hide in prod for weeks (~1 injection in 27 runs).
                # Raising lets the caller surface the failure AND recover via
                # Path A. A genuinely empty corpus never reaches here: the
                # embed succeeds, the pgvector query runs, and zero matching
                # rows return [] below. The retry budget (glad-labs-stack#876)
                # is already spent by _aembed_query_with_retry, so this is a
                # persistent failure, not a transient blip.
                logger.warning(
                    "[rag] embedding query failed after %d attempt(s): %s — "
                    "re-raising so MemoryClient.search fires its loud fallback "
                    "and degrades to the legacy Path-A pgvector query",
                    self._retry_attempts, e,
                )
                raise

            # Hand the vector to a wrapping retriever: the hybrid one needs it to
            # hold keyword matches to the same similarity floor.
            query_bundle.embedding = list(vec)
            vec_str = "[" + ",".join(str(v) for v in vec) + "]"

            # Identical filter clause to EmbeddingsDatabase.search_similar
            # — keep them aligned so the legacy and LlamaIndex paths
            # see the same corpus.
            #
            # writer + origin_path are surfaced into NodeWithScore.metadata
            # so callers like MemoryClient.search can reconstruct a full
            # MemoryHit without a second query (#329 sub-issue 4).
            sql_parts = [
                "SELECT source_table, source_id, text_preview, chunk_text, "
                "metadata, writer, origin_path, "
                "1 - (embedding <=> $1::vector) AS similarity "
                "FROM embeddings",
                "WHERE 1 - (embedding <=> $1::vector) >= $2",
            ]
            params: list[Any] = [vec_str, self._min_similarity]
            if self._source_filter:
                placeholders = ", ".join(
                    f"${i+3}" for i in range(len(self._source_filter))
                )
                sql_parts.append(f"AND source_table IN ({placeholders})")
                params.extend(self._source_filter)
            sql_parts.append(
                f"ORDER BY embedding <=> $1::vector LIMIT {int(self._top_k)}"
            )
            sql = " ".join(sql_parts)

            try:
                rows = await self._pool.fetch(sql, *params)
            except Exception as e:
                logger.warning("[rag] pgvector query failed: %s", e)
                return []

            results: list[NodeWithScore] = []
            for row in rows:
                # JSONB metadata may arrive as a dict or a raw JSON string
                # depending on whether asyncpg has a codec registered;
                # _coerce_metadata handles both (see #554).
                metadata = _coerce_metadata(row.get("metadata"))
                metadata.update({
                    "source_table": row["source_table"],
                    "source_id": row["source_id"],
                    "writer": row.get("writer"),
                    "origin_path": row.get("origin_path"),
                })
                node = TextNode(
                    text=_retrieval_text(row),
                    metadata=metadata,
                    id_=f"{row['source_table']}:{row['source_id']}",
                )
                results.append(NodeWithScore(node=node, score=float(row["similarity"])))
            return results

        # LlamaIndex's BaseRetriever requires a sync ``_retrieve``;
        # delegate to the async path via asyncio for tests + REPL use.
        def _retrieve(self, query_bundle: QueryBundle) -> list[NodeWithScore]:
            import asyncio
            return asyncio.run(self._aretrieve(query_bundle))

    return PoindexterPGVectorRetriever


# ---------------------------------------------------------------------------
# Public factory
# ---------------------------------------------------------------------------


# Settings this module reads that do not start with ``rag_``. A caller with a
# pool and no SiteConfig (``MemoryClient``) loads these plus every ``rag_`` key.
RAG_SETTING_KEYS: tuple[str, ...] = (
    "embed_num_gpu",
    "embedding_model",
    "local_llm_api_url",
)


async def get_rag_retriever(
    pool: Any,
    *,
    site_config: Any = None,
    top_k: int | None = None,
    min_similarity: float | None = None,
    source_filter: list[str] | None = None,
    hybrid: bool | None = None,
    rerank: bool | None = None,
    graph_expand: bool | None = None,
    embed_base_url: str | None = None,
    embed_model: str | None = None,
) -> Any:
    """Return a LlamaIndex retriever wired to our pgvector schema.

    All parameters fall back to ``app_settings`` when omitted. Callers
    pass site_config to enable runtime tuning without code changes.

    ``source_filter=None`` applies the ``rag_source_filter`` setting; an empty
    list searches every table.

    ``embed_base_url`` overrides ``local_llm_api_url``, and ``embed_model``
    overrides ``embedding_model``. Pass the model the stored vectors were made
    with: a query embedded with a different one matches nothing useful.

    Phase C extensions:
    - ``hybrid=True`` (or ``rag_hybrid_enabled`` setting) — wraps the
      vector retriever in BM25 (tsvector) + RRF fusion.
    - ``rerank=True`` (or ``rag_rerank_enabled`` setting) — wraps the
      whole retriever in a cross-encoder re-ranker. Pulls
      ``rag_rerank_candidate_k`` candidates, returns ``top_k`` after
      re-scoring.
    """
    if site_config is not None:
        top_k = top_k if top_k is not None else int(site_config.get_int("rag_default_top_k", 5))
        min_similarity = (
            min_similarity if min_similarity is not None
            else float(site_config.get_float("rag_min_similarity", 0.3))
        )
        if source_filter is None:
            csv = (site_config.get("rag_source_filter", "") or "").strip()
            source_filter = [s.strip() for s in csv.split(",") if s.strip()] or None
        model_name = embed_model or (
            site_config.get("embedding_model", "") or "nomic-embed-text"
        )
        # local_llm_api_url is the canonical Ollama base-URL setting
        # (the same key topic_ranking.py / llm_text.py use). Reading
        # OLLAMA_BASE_URL directly was the legacy env-var bypass we're
        # retiring with this sweep — see `feedback_no_silent_defaults`
        # and `feedback_db_first_config`.
        base_url = embed_base_url or (
            site_config.get("local_llm_api_url", "") or "http://localhost:11434"
        )
        retry_attempts = int(
            site_config.get_int("rag_embed_retry_attempts", _DEFAULT_EMBED_RETRY_ATTEMPTS)
        )
        retry_base_delay = float(
            site_config.get_float(
                "rag_embed_retry_base_delay_seconds", _DEFAULT_EMBED_RETRY_BASE_DELAY
            )
        )
        if hybrid is None:
            hybrid = bool(site_config.get_bool("rag_hybrid_enabled", False))
        if graph_expand is None:
            graph_expand = bool(site_config.get_bool("rag_graph_expand_enabled", False))
        if rerank is None:
            rerank = bool(site_config.get_bool("rag_rerank_enabled", False))
        try:
            _num_gpu = int(site_config.get("embed_num_gpu", "0") or "0")
        except (ValueError, TypeError):
            _num_gpu = 0
        embed_options: dict[str, Any] = {"num_gpu": _num_gpu}
    else:
        # No site_config means tests / minimal bootstrap path — defaults
        # only. Production callers MUST pass site_config (the lifespan
        # in main.py constructs and threads it); failing loud here would
        # break the existing CI suite that exercises the retriever
        # without a SiteConfig fixture, so we keep the safe-default but
        # fall back to a localhost loopback that won't accidentally hit
        # a co-tenant's Ollama on host.docker.internal.
        top_k = top_k if top_k is not None else 5
        min_similarity = min_similarity if min_similarity is not None else 0.3
        model_name = embed_model or "nomic-embed-text"
        # Without an override this stays localhost so tests/bootstrap don't
        # reach a real Ollama on host.docker.internal.
        base_url = embed_base_url or "http://localhost:11434"
        retry_attempts = _DEFAULT_EMBED_RETRY_ATTEMPTS
        retry_base_delay = _DEFAULT_EMBED_RETRY_BASE_DELAY
        if hybrid is None:
            hybrid = False
        if rerank is None:
            rerank = False
        embed_options = {"num_gpu": 0}

    cls = _build_retriever_class()
    base = cls(
        pool=pool,
        top_k=top_k if not (hybrid or rerank) else max(top_k * 4, 20),
        min_similarity=min_similarity,
        source_filter=source_filter,
        model_name=model_name,
        base_url=base_url,
        retry_attempts=retry_attempts,
        retry_base_delay=retry_base_delay,
        embed_options=embed_options,
    )

    if graph_expand is None:
        graph_expand = False

    retriever = base
    if hybrid:
        hybrid_cls = _build_hybrid_retriever_class()
        retriever = hybrid_cls(
            vector_retriever=retriever,
            pool=pool,
            top_k=max(top_k * 4, 20) if rerank else top_k,
            min_similarity=min_similarity,
            source_filter=source_filter,
            site_config=site_config,
        )
    if graph_expand:
        # Slotted BEFORE rerank on purpose: expansion ADDS candidates the
        # lexical/vector stages could not reach, and the cross-encoder is what
        # decides whether a neighbour earns its place. Expanding after rerank
        # would append unranked documents below a ranked list.
        graph_cls = _build_graph_expanded_retriever_class()
        # Budget = the inner page PLUS room for neighbours. Sizing this equal to
        # the inner page (the original bug) makes expansion a no-op, because the
        # inner already fills its page and the neighbours are appended below it.
        #
        # Note the shape of the win this enables: neighbours enter BELOW every
        # matched result, so with no reranker downstream they can only fill
        # slots the inner left empty. It is the cross-encoder that promotes a
        # good neighbour above a weak match — which is why graph expansion is
        # only expected to move recall when rerank is also on.
        _inner_page = max(top_k * 4, 20) if rerank else top_k
        _graph_room = int(
            site_config.get_int("rag_graph_expand_max_neighbours", 10)
        ) if site_config is not None else 10
        retriever = graph_cls(
            inner=retriever,
            pool=pool,
            top_k=_inner_page + _graph_room,
            site_config=site_config,
        )
    if rerank:
        rerank_cls = _build_rerank_retriever_class()
        retriever = rerank_cls(
            inner=retriever,
            top_k=top_k,
            site_config=site_config,
        )

    return retriever


# ---------------------------------------------------------------------------
# Phase C — Hybrid retrieval (BM25 + vector + RRF) + cross-encoder rerank
# ---------------------------------------------------------------------------


def _build_hybrid_retriever_class():
    """Hybrid retriever that fuses vector similarity with tsvector BM25
    via Reciprocal Rank Fusion. Lazy-built (same pattern as the vector
    retriever class) so the module imports without llama-index.

    Background reading: RRF was introduced in
    https://plg.uwaterloo.ca/~gvcormac/cormacksigir09-rrf.pdf —
    ``score(doc) = sum_over_lists 1 / (k + rank(doc, list))``.
    The constant ``k`` (default 60 in the literature, configurable
    here via ``rag_rrf_k``) dampens the influence of any single
    high-rank match.
    """
    from llama_index.core.retrievers import BaseRetriever
    from llama_index.core.schema import NodeWithScore, QueryBundle, TextNode

    class HybridRRFRetriever(BaseRetriever):
        def __init__(
            self,
            *,
            vector_retriever: Any,
            pool: Any,
            top_k: int,
            min_similarity: float,
            source_filter: list[str] | None,
            site_config: Any,
        ) -> None:
            super().__init__()
            self._vector = vector_retriever
            self._pool = pool
            self._top_k = top_k
            self._min_similarity = min_similarity
            self._source_filter = source_filter
            self._site_config = site_config

        def _rrf_k(self) -> int:
            if self._site_config is None:
                return 60
            try:
                return int(self._site_config.get_int("rag_rrf_k", 60))
            except Exception:
                return 60

        async def _bm25_search(self, query: str) -> list[tuple[str, float]]:
            """Run tsvector lexical search. Returns ``[(node_id, ts_rank), ...]``
            ordered by ts_rank desc, capped at ``top_k * 4``.
            """
            if not query.strip():
                return []
            sql_parts = [
                "SELECT source_table, source_id, "
                "ts_rank(text_search, websearch_to_tsquery('simple', $1)) AS rank "
                "FROM embeddings",
                "WHERE text_search @@ websearch_to_tsquery('simple', $1)",
            ]
            params: list[Any] = [query]
            if self._source_filter:
                placeholders = ", ".join(
                    f"${i+2}" for i in range(len(self._source_filter))
                )
                sql_parts.append(f"AND source_table IN ({placeholders})")
                params.extend(self._source_filter)
            sql_parts.append(
                f"ORDER BY rank DESC LIMIT {int(self._top_k * 4)}"
            )
            sql = " ".join(sql_parts)

            try:
                rows = await self._pool.fetch(sql, *params)
            except Exception as e:
                logger.warning("[rag/hybrid] BM25 query failed: %s", e)
                return []
            return [
                (f"{r['source_table']}:{r['source_id']}", float(r["rank"]))
                for r in rows
            ]

        async def _aretrieve(self, query_bundle: QueryBundle) -> list[NodeWithScore]:
            # Run both passes — vector retriever gives us full
            # NodeWithScore objects, lexical gives us (id, rank) pairs.
            vector_nodes = await self._vector._aretrieve(query_bundle)
            lexical_pairs = await self._bm25_search(query_bundle.query_str)

            # Index nodes by id so RRF can attach scores back to them.
            node_by_id: dict[str, NodeWithScore] = {
                n.node.node_id: n for n in vector_nodes
            }

            # Fetch any lexical-only results that vector missed, so RRF
            # has full nodes to score. Cheap — they're already
            # bounded to top_k * 4.
            #
            # ``min_similarity`` applies to them too. Callers treat any hit as
            # having cleared it: the topic duplicate checks refuse a topic on
            # the first hit. Until 2026-12-26 keyword matches skipped the
            # floor, and 84 of the 118 topics refused as duplicates in 30 days
            # were not close to any post ("Local Text To Speech Model" matched
            # "Chatterbox swallows minus signs" at 0.59 against a 0.70 floor).
            missing_ids = [
                nid for nid, _r in lexical_pairs if nid not in node_by_id
            ]
            if missing_ids:
                # Rehydrate from embeddings table (text_preview + metadata).
                # A document has one row per chunk; ascending similarity makes
                # its closest chunk the one that is kept below.
                src_rows = []
                vec_str = "[" + ",".join(
                    str(v) for v in (query_bundle.embedding or [])
                ) + "]"
                try:
                    src_rows = await self._pool.fetch(
                        "SELECT source_table, source_id, text_preview, "
                        "chunk_text, metadata "
                        "FROM embeddings "
                        "WHERE (source_table || ':' || source_id) = ANY($1::text[]) "
                        "AND 1 - (embedding <=> $2::vector) >= $3 "
                        "ORDER BY 1 - (embedding <=> $2::vector)",
                        missing_ids, vec_str, self._min_similarity,
                    )
                except Exception as e:
                    logger.warning("[rag/hybrid] lexical rehydrate failed: %s", e)
                for row in src_rows:
                    nid = f"{row['source_table']}:{row['source_id']}"
                    metadata = _coerce_metadata(row.get("metadata"))
                    metadata.update({
                        "source_table": row["source_table"],
                        "source_id": row["source_id"],
                    })
                    node_by_id[nid] = NodeWithScore(
                        node=TextNode(
                            text=_retrieval_text(row),
                            metadata=metadata,
                            id_=nid,
                        ),
                        score=0.0,  # placeholder — RRF score replaces it
                    )

            # RRF: rank lists from each retriever; scores are
            # ``1 / (k + rank)`` summed across lists.
            k = self._rrf_k()
            rrf_scores: dict[str, float] = {}
            for rank, n in enumerate(vector_nodes, start=1):
                rrf_scores[n.node.node_id] = (
                    rrf_scores.get(n.node.node_id, 0.0) + 1.0 / (k + rank)
                )
            for rank, (nid, _ts) in enumerate(lexical_pairs, start=1):
                rrf_scores[nid] = rrf_scores.get(nid, 0.0) + 1.0 / (k + rank)

            # Sort by RRF score desc, hand back the corresponding nodes
            # with the RRF score on each.
            ordered = sorted(rrf_scores.items(), key=lambda kv: kv[1], reverse=True)
            results: list[NodeWithScore] = []
            for nid, score in ordered:
                if len(results) >= self._top_k:
                    break
                # Absent = a keyword match under the similarity floor.
                if nid in node_by_id:
                    n = node_by_id[nid]
                    results.append(NodeWithScore(node=n.node, score=score))
            return results

        def _retrieve(self, query_bundle: QueryBundle) -> list[NodeWithScore]:
            import asyncio
            return asyncio.run(self._aretrieve(query_bundle))

    return HybridRRFRetriever


_RERANKER_CACHE: dict[str, Any] = {}
# The model is loaded from threads (boot warm-up, retrieval); one load at a time.
_RERANKER_LOAD_LOCK = threading.Lock()


def _build_rerank_retriever_class():
    """Cross-encoder re-ranker. Wraps any retriever, takes its top-N
    candidates, and re-scores them using a sentence-transformers
    cross-encoder (``cross-encoder/ms-marco-MiniLM-L-6-v2`` default).

    The cross-encoder is more accurate than dot-product similarity but
    much heavier per call (~50-200ms per (query, doc) pair). Fine on
    20-50 candidates per query; would not scale to whole-corpus
    scoring. Always sits AFTER cheap retrieval (vector or hybrid).
    """
    from llama_index.core.retrievers import BaseRetriever
    from llama_index.core.schema import NodeWithScore, QueryBundle

    from poindexter.services.rag_excerpt import excerpt_around_query

    class CrossEncoderRerankRetriever(BaseRetriever):
        def __init__(
            self,
            *,
            inner: Any,
            top_k: int,
            site_config: Any,
        ) -> None:
            super().__init__()
            self._inner = inner
            self._top_k = top_k
            self._site_config = site_config

        def _model_name(self) -> str:
            if self._site_config is None:
                return "cross-encoder/ms-marco-MiniLM-L-6-v2"
            return (
                self._site_config.get(
                    "rag_rerank_model", "cross-encoder/ms-marco-MiniLM-L-6-v2",
                ) or "cross-encoder/ms-marco-MiniLM-L-6-v2"
            )

        def _max_chars(self) -> int:
            """Per-candidate character budget handed to the cross-encoder.

            poindexter#1033 gave the reranker the full chunk instead of the
            500-char preview, but a bigger fragment is still a fragment:
            ms-marco-MiniLM-L-6-v2 accepts 512 tokens (~2000 chars) and
            head-truncates anything longer ITSELF, silently. Excerpting to the
            same budget here spends those tokens on the passage that matched
            rather than on whatever sits at the top of a 6000-char chunk —
            which #3452 measured as the wrong window 40% of the time.
            0 = uncapped (hand over the whole chunk and let the model clip).
            """
            if self._site_config is None:
                return 2000
            try:
                return int(self._site_config.get_int("rag_rerank_max_chars", 2000))
            except Exception as e:
                # A garbage app_settings value must not silently restore the
                # default and leave the operator believing their number is
                # live (feedback_no_silent_defaults).
                logger.warning(
                    "[rag/rerank] rag_rerank_max_chars unreadable (%s) — "
                    "falling back to 2000; fix the app_settings value.", e,
                )
                return 2000

        def _device(self) -> str:
            # CPU by default so the reranker stops stacking on the
            # resident ~18 GB writer in VRAM (single-GPU stability core).
            # The '' app_settings sentinel falls back via the trailing or.
            if self._site_config is None:
                return "cpu"
            return (
                self._site_config.get("rag_rerank_device", "cpu") or "cpu"
            )

        def _revision(self) -> str | None:
            # poindexter#879: pin the weights. Unpinned, a cold start loads
            # whatever the repo's main points at that day — a supply-chain
            # hole, and retrieval quality moving with no code change. '' =
            # track upstream. Pins a SHA OF rag_rerank_model: change both
            # together (a SHA from another repo fails the load, loudly).
            if self._site_config is None:
                return None
            return (self._site_config.get("rag_rerank_model_revision", "") or "").strip() or None

        def _get_model(self) -> Any:
            name = self._model_name()
            device = self._device()
            revision = self._revision()
            # Cache on (name, device, revision) so flipping rag_rerank_device
            # or the pin at runtime loads a fresh model instead of handing
            # back the stale one.
            cache_key = f"{name}@{device}@{revision or 'main'}"
            if cache_key in _RERANKER_CACHE:
                return _RERANKER_CACHE[cache_key]
            # ImportError is intentionally left to bubble — when the
            # operator has flipped ``rag_rerank_enabled=true`` and the
            # dep is missing, silently dropping back to the inner
            # retriever would let the operator believe rerank was live
            # when it isn't. Per ``feedback_no_silent_defaults``: an
            # enabled rail must fail loud, not degrade quietly. The
            # caller in ``_aretrieve`` catches the failure once and
            # logs a clearly-actionable hint about the dep + setting.
            with _RERANKER_LOAD_LOCK:
                if cache_key not in _RERANKER_CACHE:
                    from sentence_transformers import CrossEncoder
                    logger.info(
                        "[rag/rerank] Loading cross-encoder %s@%s on %s (first call)",
                        name, revision or "main", device,
                    )
                    _RERANKER_CACHE[cache_key] = CrossEncoder(
                        name, device=device, revision=revision,
                    )
            return _RERANKER_CACHE[cache_key]

        async def _aretrieve(self, query_bundle: QueryBundle) -> list[NodeWithScore]:
            candidates = await self._inner._aretrieve(query_bundle)
            if not candidates:
                return []
            try:
                # Off the event loop: a first load reads, and may download, the
                # weights, and nothing else is served while it blocks the loop.
                model = await asyncio.to_thread(self._get_model)
            except ImportError as e:
                # Most common failure mode in the field — operator
                # flipped rag_rerank_enabled=true but the worker image
                # doesn't have sentence-transformers installed.
                # Loud-but-non-fatal: surface the actionable hint
                # without breaking the chain (the inner retriever's
                # results are still useful, just not re-ordered).
                logger.warning(
                    "[rag/rerank] sentence-transformers not installed "
                    "(%s) — rerank silently degrading to passthrough. "
                    "Either `poetry install` in src/cofounder_agent or "
                    "set app_settings.rag_rerank_enabled=false to "
                    "silence this warning.", e,
                )
                return candidates[: self._top_k]
            except Exception as e:
                # Distinguish an OPERATOR MISCONFIGURATION from an environmental
                # gap. Setting rag_rerank_device='cuda' on a worker whose torch
                # is CPU-only (2.13.0+cpu — CUDA torch was deliberately moved
                # out of this image) raises here, and the old broad warning
                # meant retrieval quietly fell back to hybrid-only on EVERY
                # query while looking like a GPU optimisation. That is not a
                # small degradation: the cross-encoder more than doubles
                # recall@1 on our golden set (0.067 -> 0.150), so a silent
                # passthrough is a material quality regression the operator has
                # no reason to suspect. Page on it.
                device = self._device()
                # describe_exception, never a bare str(e): str() on a
                # timeout-class exception is the EMPTY STRING, which is how a
                # render failure logged "render failed ()" and named no cause
                # for weeks (poindexter#3229). A finding that pages an operator
                # with no cause is worse than no finding.
                cause = describe_exception(e)
                if "CUDA" in cause or "device" in cause.lower():
                    logger.error(
                        "[rag/rerank] rag_rerank_device=%r is not usable in "
                        "this runtime (%s) — reranking is DISABLED and every "
                        "query is degrading to hybrid-only. Set it back to "
                        "'cpu', or ship a CUDA-enabled torch in the worker "
                        "image.", device, cause,
                    )
                    # The ERROR above is the operator-facing signal; the
                    # finding only upgrades it. emit_finding is documented
                    # fire-and-forget, but its import can fail in a bootstrap
                    # context, and losing a retrieval query over a telemetry
                    # import would be worse than losing the finding.
                    with suppress(Exception):  # silent-ok: telemetry only, ERROR already logged
                        from poindexter.utils.findings import emit_finding

                        emit_finding(
                            source="rag_engine",
                            kind="rag_rerank_device_unusable",
                            title=f"rag_rerank_device={device!r} unusable — reranking disabled",
                            body=(
                                f"CrossEncoder failed to load on device {device!r}: {cause}. "
                                "Retrieval is silently degrading to hybrid-only, which "
                                "roughly halves recall@1. Revert rag_rerank_device to 'cpu' "
                                "or provide a CUDA-enabled torch build."
                            ),
                            severity="warn",
                            dedup_key=f"rag_rerank_device:{device}",
                        )
                else:
                    logger.warning(
                        "[rag/rerank] cross-encoder unavailable, returning "
                        "candidates unchanged: %s", cause,
                    )
                return candidates[: self._top_k]

            # Window each candidate onto the query instead of handing the
            # model a chunk it will head-truncate. Same tokens scored, but
            # they are the ones that matched. See _max_chars above.
            max_chars = self._max_chars()
            pairs = [
                (
                    query_bundle.query_str,
                    excerpt_around_query(
                        c.node.text or "", query_bundle.query_str, max_chars
                    ),
                )
                for c in candidates
            ]
            try:
                scores = await asyncio.to_thread(model.predict, pairs)
            except Exception as e:
                logger.warning(
                    "[rag/rerank] cross-encoder predict failed: %s", e,
                )
                return candidates[: self._top_k]

            scored = list(zip(candidates, [float(s) for s in scores], strict=False))
            scored.sort(key=lambda cs: cs[1], reverse=True)
            return [
                NodeWithScore(node=c.node, score=score)
                for c, score in scored[: self._top_k]
            ]

        def _retrieve(self, query_bundle: QueryBundle) -> list[NodeWithScore]:
            import asyncio
            return asyncio.run(self._aretrieve(query_bundle))

    return CrossEncoderRerankRetriever


__all__ = [
    "RAG_SETTING_KEYS",
    "get_rag_retriever",
]


# Used by the type checker / for documentation.
_ = Iterable  # noqa: F841


# ---------------------------------------------------------------------------
# Graph expansion — traverse the curated knowledge_edges graph (poindexter#1035)
# ---------------------------------------------------------------------------


def _build_graph_expanded_retriever_class():
    """Retriever that adds one-hop neighbours of its inner results.

    The idea is cognee's — traverse, then rank — but the graph here is the
    ``[[wiki-link]]`` structure the operator already wrote by hand across the
    memory corpus, so it costs a regex pass and no LLM at all (see
    ``services/knowledge_graph``). Cognee would have re-derived the same edges
    with a structured-extraction call per chunk.

    Lazy-built like its siblings so this module still imports without
    llama-index installed.
    """
    from llama_index.core.retrievers import BaseRetriever
    from llama_index.core.schema import NodeWithScore, QueryBundle, TextNode

    class GraphExpandedRetriever(BaseRetriever):
        def __init__(self, *, inner, pool, top_k, site_config=None):
            super().__init__()
            self._inner = inner
            self._pool = pool
            self._top_k = top_k
            self._site_config = site_config

        def _int_setting(self, key: str, default: int) -> int:
            """Read an int setting, warning loudly if the stored value is junk.

            Mirrors ``_max_chars`` on the rerank retriever: a garbage
            app_settings value must not silently restore the default and leave
            the operator believing their number is live
            (feedback_no_silent_defaults).
            """
            if self._site_config is None:
                return default
            try:
                return int(self._site_config.get_int(key, default))
            except Exception as e:  # noqa: BLE001
                logger.warning(
                    "[rag/graph] %s unreadable (%s) — falling back to %d; "
                    "fix the app_settings value.", key, e, default,
                )
                return default

        def _max_neighbours(self) -> int:
            return self._int_setting("rag_graph_expand_max_neighbours", 10)

        def _seed_k(self) -> int:
            return self._int_setting("rag_graph_expand_seed_k", 5)

        async def _aretrieve(self, query_bundle: QueryBundle) -> list[NodeWithScore]:
            results = await self._inner.aretrieve(query_bundle)
            if not results:
                # Nothing to expand FROM. Returning early matters: seeding an
                # empty traversal would fetch the globally most-linked-to
                # documents and present them as answers to a query that
                # matched nothing.
                return results

            from poindexter.services.knowledge_graph import neighbours

            seeds: list[tuple[str, str]] = []
            present: set[tuple[str, str]] = set()
            for nws in results:
                md = dict(getattr(nws.node, "metadata", {}) or {})
                key = (str(md.get("source_table", "")), str(md.get("source_id", "")))
                present.add(key)
                if len(seeds) < self._seed_k():
                    seeds.append(key)

            try:
                hops = await neighbours(
                    self._pool, seeds, limit=self._max_neighbours()
                )
            except Exception as e:  # noqa: BLE001
                # Expansion is additive: if the graph is unavailable the base
                # results are still correct, so degrade rather than fail the
                # query. Logged loudly so a missing table is not silent.
                logger.warning("[rag/graph] expansion failed, returning base results: %s", e)
                return results

            hops = [h for h in hops if (h[0], h[1]) not in present]
            if not hops:
                return results

            rows = await self._pool.fetch(
                """
                SELECT e.source_table, e.source_id, e.text_preview, e.chunk_text,
                       e.metadata, e.writer, e.origin_path
                  FROM embeddings e
                  JOIN unnest($1::text[], $2::text[]) AS s(t, i)
                    ON e.source_table = s.t AND e.source_id = s.i
                 WHERE e.chunk_index = 0
                """,
                [h[0] for h in hops],
                [h[1] for h in hops],
            )

            weight_by = {(h[0], h[1]): h[2] for h in hops}
            # Graph neighbours enter BELOW every retrieved result. They were not
            # matched by the query, only vouched for by something that was; the
            # reranker downstream is what promotes a good one. Scoring them
            # alongside real similarities would let a well-connected document
            # outrank an actual match.
            floor = min((float(r.score or 0.0) for r in results), default=0.0)
            added: list[NodeWithScore] = []
            for row in rows:
                metadata = _coerce_metadata(row.get("metadata"))
                key = (row["source_table"], row["source_id"])
                metadata.update({
                    "source_table": row["source_table"],
                    "source_id": row["source_id"],
                    "writer": row.get("writer"),
                    "origin_path": row.get("origin_path"),
                    "graph_expanded": True,
                    "graph_weight": weight_by.get(key, 0.0),
                })
                added.append(
                    NodeWithScore(
                        node=TextNode(
                            text=_retrieval_text(row),
                            metadata=metadata,
                            id_=f"{row['source_table']}:{row['source_id']}",
                        ),
                        score=floor - 1e-6,
                    )
                )

            logger.info(
                "[rag/graph] expanded %d base result(s) with %d neighbour(s) "
                "(cap %d)",
                len(results), len(added), self._top_k,
            )
            # self._top_k is the graph layer's OWN budget and must exceed the
            # inner retriever's page, or this slice silently discards every
            # neighbour just computed. It did exactly that on the first run —
            # the inner returned a full page of top_k, so `added` was appended
            # and then truncated away, and the graph-on / graph-off arms came
            # back byte-identical. See get_rag_retriever for how the budget is
            # sized against the downstream reranker.
            return (results + added)[: self._top_k]

        def _retrieve(self, query_bundle: QueryBundle) -> list[NodeWithScore]:
            return asyncio.get_event_loop().run_until_complete(
                self._aretrieve(query_bundle)
            )

    return GraphExpandedRetriever
