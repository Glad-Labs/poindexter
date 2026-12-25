"""MemoryClient — shared pgvector memory client for every poindexter tool.

See `poindexter.memory.__init__` for usage. This module is the ONLY place
that touches the embeddings table schema, the Ollama embedder, and the
writer namespacing — every other caller in the repo should migrate onto it
over time (Gitea #192 slice 3).
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
from collections.abc import Iterable
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import asyncpg
import httpx

from poindexter.brain.docker_utils import hostside_url

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

DEFAULT_EMBED_MODEL = "nomic-embed-text"
DEFAULT_EMBED_DIM = 768

# Known writers — free-form string, but keeping the set small makes the
# `/memory` dashboard stats easier to read. Callers can pass anything; this
# list exists so every tool reaches for the same labels first.
KNOWN_WRITERS = frozenset(
    {
        "claude-code",
        "openclaw",
        "worker",
        "user",
        "shared-context",
        "gitea",
    }
)

# Known source_table namespaces — writing to anything else is allowed but
# logs a warning because the dashboard groups by source_table.
KNOWN_SOURCE_TABLES = frozenset({"memory", "posts", "issues", "audit"})


# ---------------------------------------------------------------------------
# Result dataclass
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class MemoryHit:
    """One search result row from `MemoryClient.search`."""

    source_table: str
    source_id: str
    similarity: float
    text_preview: str
    writer: str | None
    origin_path: str | None
    metadata: dict[str, Any] = field(default_factory=dict)
    # Full text of the embedded chunk (poindexter#1033). ``text_preview`` is a
    # 500-char DISPLAY field — dashboards, CLI and voice render 80-240 chars of
    # it — while this carries the whole chunk the vector was computed over, for
    # consumers that feed retrieved text to an LLM. Empty string when the row
    # predates the backfill; consumers fall back to ``text_preview``.
    # Before #1033 the two search paths disagreed: the direct-pgvector path put
    # a 500-char preview here and the rag_engine path put ``node.text``. They
    # now agree — ``text_preview`` is always a preview, ``chunk_text`` always
    # the full payload.
    chunk_text: str = ""
    # Display-only 0-1 score for surfaces that render a "similarity" to a
    # human/LLM (e.g. the writer's internal-linking prompt). Set only on the
    # rerank path — see `_search_via_rag_engine` — where `.similarity` is a raw
    # cross-encoder logit (unbounded, routinely negative) rather than a cosine.
    # `None` everywhere else; consumers fall back to `.similarity`. Kept
    # deliberately separate so ordering + raw-score consumers see the
    # unchanged rerank logit while human/LLM surfaces render the 0-1 form.
    # Don't threshold `.similarity` against a cosine cutoff — it's a logit,
    # not a cosine; `topic_dedup_guard` trusts the base pgvector cosine floor
    # (`find_similar_posts(min_similarity=…)`) instead of re-checking here.
    display_similarity: float | None = None

    def __str__(self) -> str:
        writer_str = f" ({self.writer})" if self.writer else ""
        return (
            f"[{self.similarity:.3f}] {self.source_table}/{self.source_id}"
            f"{writer_str}: {self.text_preview[:80]}"
        )


def _node_preview(node: Any) -> str:
    """Clip a retrieved node's text down to the 500-char display preview.

    Mirrors what ``MemoryClient.store`` writes into ``embeddings.text_preview``
    (first 500 chars, newlines flattened) so a hit built from the rag_engine
    path renders identically to one built from the direct-pgvector path.
    """
    return (getattr(node, "text", "") or "")[:500].replace("\n", " ").strip()


def _rerank_logit_to_similarity(logit: float) -> float:
    """Map an unbounded cross-encoder rerank logit into a 0-1 display score.

    The cross-encoder (`cross-encoder/ms-marco-MiniLM-L-6-v2`) emits raw
    relevance logits, not cosines — live samples span roughly +6 … -10, so a
    strong match reads "+6.22" and a weak one "-8.87". Rendering that verbatim
    as a "similarity" is confusing (a negative similarity), so display surfaces
    pass it through the logistic sigmoid, the standard logit→probability map.
    It is monotonic (preserves rerank order) and bounded to (0, 1).

    This is a **presentation transform only** — never re-threshold on the
    result, because a fixed cutoff selects a different set in logit-space vs
    probability-space (the reason `.similarity` stays the raw logit).

    Written in the numerically-stable two-branch form so extreme logits clamp
    to the bounds instead of raising `OverflowError` on `exp(-logit)`.
    """
    if logit >= 0.0:
        return 1.0 / (1.0 + math.exp(-logit))
    exp_logit = math.exp(logit)
    return exp_logit / (1.0 + exp_logit)


# ---------------------------------------------------------------------------
# MemoryClient
# ---------------------------------------------------------------------------


class MemoryClient:
    """High-level shared-memory client.

    Owns its own asyncpg pool and httpx client. Use as a context manager OR
    call `connect()` / `close()` explicitly. Thread-safe within an asyncio
    event loop (asyncpg handles pooling).

    Connection config is resolved in this order (#198: no hardcoded defaults):
      1. explicit dsn / ollama_url args to __init__
      2. POINDEXTER_MEMORY_DSN env var (or fall back to DATABASE_URL)
      3. OLLAMA_URL env var, then OLLAMA_BASE_URL (Poindexter worker
         containers set OLLAMA_BASE_URL; the standalone CLI path still
         accepts OLLAMA_URL — GH#93 Phase 1 consolidation)
      4. ``app_settings.ollama_base_url`` (then ``ollama_url``) read via the
         pool during ``connect()`` — DB-first config (#368). Lets fresh CLI
         installs work without operator-managed env vars.
      5. RuntimeError — no silent localhost fallback
    """

    def __init__(
        self,
        dsn: str | None = None,
        ollama_url: str | None = None,
        embed_model: str = DEFAULT_EMBED_MODEL,
        embed_dim: int = DEFAULT_EMBED_DIM,
        pool_min_size: int = 1,
        pool_max_size: int = 5,
    ) -> None:
        # Resolution order: explicit `dsn=` arg → env vars (legacy) →
        # ``~/.poindexter/bootstrap.toml::database_url`` (last-ditch
        # fallback so a fresh install works without operator-managed env
        # vars). Explicit + env var stay first for backward compat with
        # callers that already have those wired.
        try:
            from poindexter.cli._bootstrap import read_bootstrap_value
            _toml_dsn = read_bootstrap_value("database_url")
        except Exception:  # noqa: BLE001
            _toml_dsn = ""
        self.dsn = (
            dsn
            or os.getenv("POINDEXTER_MEMORY_DSN")
            or os.getenv("LOCAL_DATABASE_URL")
            or os.getenv("DATABASE_URL")
            or _toml_dsn
            or ""
        )
        if not self.dsn:
            raise RuntimeError(
                "MemoryClient requires a DSN. Pass dsn=, set any of "
                "POINDEXTER_MEMORY_DSN / LOCAL_DATABASE_URL / DATABASE_URL "
                "in env, OR populate ~/.poindexter/bootstrap.toml::database_url."
            )
        # OLLAMA_URL kept for the standalone CLI path; OLLAMA_BASE_URL is
        # the name the worker container + compose stack uses, so accept
        # both and prefer OLLAMA_URL when set (GH#93 Phase 1). When neither
        # the kwarg nor an env var is set, defer the failure to connect()
        # which can fall through to app_settings via the DB pool (#368).
        resolved_ollama = (
            ollama_url or os.getenv("OLLAMA_URL") or os.getenv("OLLAMA_BASE_URL")
        )
        self.ollama_url: str | None = (
            resolved_ollama.rstrip("/") if resolved_ollama else None
        )
        self.embed_model = embed_model
        self.embed_dim = embed_dim
        self._pool_min_size = pool_min_size
        self._pool_max_size = pool_max_size
        self._pool: asyncpg.Pool | None = None
        self._http: httpx.AsyncClient | None = None

    # ----- lifecycle ------------------------------------------------------

    async def connect(self) -> None:
        """Create the pool + HTTP client. Idempotent."""
        if self._pool is None:
            self._pool = await asyncpg.create_pool(
                self.dsn,
                min_size=self._pool_min_size,
                max_size=self._pool_max_size,
            )
        if self.ollama_url is None:
            self.ollama_url = await self._resolve_ollama_url_from_settings()
        if self._http is None:
            # 30s is generous for a single embed call; raise if you're
            # embedding very long documents in one shot.
            self._http = httpx.AsyncClient(timeout=30.0)

    async def _resolve_ollama_url_from_settings(self) -> str:
        """Look up ``ollama_base_url`` (then ``ollama_url``) from app_settings.

        Last step of the resolution chain — runs only when no kwarg or env
        var supplied a value. Uses the pool we just created in connect()
        so we don't open a second connection. Raises a descriptive
        RuntimeError when nothing is configured anywhere.
        """
        assert self._pool is not None  # connect() created it
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT value
                FROM app_settings
                WHERE key IN ('ollama_base_url', 'ollama_url')
                ORDER BY key = 'ollama_base_url' DESC
                LIMIT 1
                """
            )
        value = (row["value"] if row else None) or ""
        if not value:
            raise RuntimeError(
                "MemoryClient requires an Ollama URL. None resolved from "
                "explicit kwarg, OLLAMA_URL/OLLAMA_BASE_URL env vars, or "
                "app_settings.ollama_base_url. Set it via "
                "`poindexter settings set ollama_base_url <url>` "
                "(DB-first config — no hardcoded default, #198/#368)."
            )
        return hostside_url(value.rstrip("/"))

    async def close(self) -> None:
        """Close the pool + HTTP client. Safe to call multiple times.

        Suppression is narrow to the teardown path — raising here would
        mask the real error that sent us into close() in the first place.
        """
        if self._http is not None:
            with suppress(Exception):  # silent-ok: teardown close; raise would mask the original error
                await self._http.aclose()
            self._http = None
        if self._pool is not None:
            with suppress(Exception):  # silent-ok: teardown close; raise would mask the original error
                await self._pool.close()
            self._pool = None

    async def __aenter__(self) -> MemoryClient:
        await self.connect()
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.close()

    # ----- embedding ------------------------------------------------------

    async def embed(self, text: str) -> list[float]:
        """Embed a single text blob. Returns a 768-dim vector.

        Routes through the LiteLLM dispatcher (``dispatch_embed``,
        poindexter#827) when the worker's ``services`` package is
        importable — in-repo consumers (worker, CLI, MCP server) get the
        configured provider, tracing, and per-model base-url overrides.
        Standalone ``pip install poindexter`` installs (memory client
        without the worker codebase) keep the direct Ollama
        ``/api/embed`` path — same dispatcher-or-direct shape as
        ``llm_text`` / ``topic_ranking``.
        """
        if self._http is None or self._pool is None:
            await self.connect()
        assert self._http is not None  # for type checker

        try:
            from poindexter.services.llm_providers.dispatcher import dispatch_embed
        except ImportError:
            dispatch_embed = None

        if dispatch_embed is not None and self._pool is not None:
            vec = list(await dispatch_embed(self._pool, text, self.embed_model))
            if len(vec) != self.embed_dim:
                raise RuntimeError(
                    f"Expected {self.embed_dim}-dim vector from {self.embed_model}, "
                    f"got {len(vec)}"
                )
            return vec

        resp = await self._http.post(
            f"{self.ollama_url}/api/embed",
            json={"model": self.embed_model, "input": text},
        )
        resp.raise_for_status()
        data = resp.json()
        embeddings = data.get("embeddings") or []
        if not embeddings:
            raise RuntimeError(
                f"Ollama embed returned empty result "
                f"(model={self.embed_model}, text_len={len(text)})"
            )
        vec = embeddings[0]
        if len(vec) != self.embed_dim:
            raise RuntimeError(
                f"Expected {self.embed_dim}-dim vector from {self.embed_model}, "
                f"got {len(vec)}"
            )
        return vec

    # ----- write ----------------------------------------------------------

    async def store(
        self,
        *,
        text: str,
        writer: str,
        source_id: str | None = None,
        source_table: str = "memory",
        chunk_index: int = 0,
        tags: Iterable[str] | None = None,
        metadata: dict[str, Any] | None = None,
        origin_path: str | None = None,
        embedding: list[float] | None = None,
        content_hash: str | None = None,
        embedding_model: str | None = None,
    ) -> str:
        """Embed `text` and UPSERT into the embeddings table.

        Args:
            text: The full text content. Required. Used for the
                  text_preview, content hash (unless overridden), and for
                  auto-embedding when no explicit `embedding` is passed.
            writer: Origin label. e.g. "claude-code", "openclaw", "worker".
            source_id: Stable id for dedup. If omitted, a timestamp+hash id
                       is generated under the writer namespace.
            source_table: Coarse namespace. Default "memory".
            chunk_index: Chunk position for multi-chunk documents. Default 0.
            tags: Optional string tags merged into metadata.
            metadata: Optional extra metadata dict. `origin`, `writer`,
                      `stored_at` are always set automatically.
            origin_path: Original filesystem path or URL, for traceability.
                         Defaults to `source_id`.
            embedding: Optional pre-computed 768-dim vector. When provided,
                       the Ollama embed call is skipped entirely — use this
                       to ingest vectors that were already computed by
                       another tool (e.g. OpenClaw's SQLite chunks).
            content_hash: Optional pre-computed SHA-256 hash. Defaults to
                          sha256(text). Override when your source tool
                          already has a stable chunk id (e.g. OpenClaw
                          stores the chunk id AS a SHA-256 hash).
            embedding_model: Override the stored `embedding_model` column.
                             Defaults to the client's configured model.
                             Only relevant when ingesting vectors from a
                             differently-named source (e.g. OpenClaw calls
                             the same model "nomic-embed-text:latest").

        Returns:
            The final `source_id` that was written (useful when it was generated).
        """
        text = text or ""
        if "\x00" in text:
            # Postgres text/varchar columns cannot store a NUL byte (0x00):
            # the INSERT dies with CharacterNotInRepertoireError ("invalid
            # byte sequence for encoding UTF8: 0x00"). NUL is valid UTF-8, so
            # upstream errors="replace" decoding leaves it intact — it reaches
            # us as a capture artifact (binary tool output, terminal control
            # bytes) carrying no semantic value. Strip it so the document
            # still embeds instead of being silently dropped, and log so the
            # mutation is never silent (feedback_no_silent_defaults). Text-
            # rendering callers (e.g. the claude_code_sessions tap) also strip
            # at source; this is the universal backstop for every writer.
            logger.warning(
                "store(): stripped NUL byte(s) from text before INSERT "
                "(source_table=%r chunk_index=%s) — 0x00 is not storable in a "
                "Postgres text column",
                source_table, chunk_index,
            )
            text = text.replace("\x00", "")
        text = text.strip()
        if not text:
            raise ValueError("text is required and cannot be empty")
        if not writer:
            raise ValueError("writer is required")

        if writer not in KNOWN_WRITERS:
            logger.debug("Writing memory with non-standard writer=%r", writer)
        if source_table not in KNOWN_SOURCE_TABLES:
            logger.debug("Writing memory with non-standard source_table=%r", source_table)

        if source_id is None:
            epoch = int(datetime.now(timezone.utc).timestamp())
            short = hashlib.sha256(text.encode("utf-8")).hexdigest()[:10]
            source_id = f"{writer}/adhoc-{epoch}-{short}.md"

        final_hash = content_hash or hashlib.sha256(text.encode("utf-8")).hexdigest()
        if embedding is None:
            embedding = await self.embed(text)
        elif len(embedding) != self.embed_dim:
            raise ValueError(
                f"Pre-computed embedding has {len(embedding)} dims, "
                f"expected {self.embed_dim}"
            )
        final_model = embedding_model or self.embed_model

        merged_metadata: dict[str, Any] = {
            "origin": writer,
            "writer": writer,
            "stored_at": datetime.now(timezone.utc).isoformat(),
        }
        if metadata:
            merged_metadata.update(metadata)
        if tags:
            merged_metadata["tags"] = [t for t in tags if t]

        vector_str = "[" + ",".join(str(v) for v in embedding) + "]"
        # Two payloads, deliberately (poindexter#1033):
        #   chunk_text   — the FULL embedded chunk. This is what retrieval
        #                  hands consumers and what the cross-encoder reranks.
        #                  Storing only the preview meant the vector was
        #                  computed over ~4.3k median chars while the reader
        #                  got 500 of them (87.4% of the post corpus discarded),
        #                  and in 40% of sampled queries the matching passage
        #                  sat outside that window entirely.
        #   text_preview — the SHORT display field, unchanged. Console, CLI and
        #                  voice render an 80-180 char snippet; they must not
        #                  pull whole chunks into memory to do it.
        preview = text[:500].replace("\n", " ").strip()
        now = datetime.now(timezone.utc)
        origin = origin_path or source_id

        pool = await self._require_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO embeddings (source_table, source_id, chunk_index,
                                        content_hash, text_preview, chunk_text,
                                        embedding_model, embedding, metadata,
                                        writer, origin_path,
                                        created_at, updated_at)
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8::vector, $9::jsonb,
                        $10, $11, $12, $12)
                ON CONFLICT (source_table, source_id, chunk_index, embedding_model)
                DO UPDATE SET content_hash = EXCLUDED.content_hash,
                              text_preview = EXCLUDED.text_preview,
                              chunk_text   = EXCLUDED.chunk_text,
                              embedding    = EXCLUDED.embedding,
                              metadata     = EXCLUDED.metadata,
                              writer       = EXCLUDED.writer,
                              origin_path  = EXCLUDED.origin_path,
                              updated_at   = EXCLUDED.updated_at
                """,
                source_table,
                source_id,
                chunk_index,
                final_hash,
                preview,
                text,
                final_model,
                vector_str,
                json.dumps(merged_metadata),
                writer,
                origin,
                now,
            )
        return source_id

    async def store_file(
        self,
        path: Path | str,
        *,
        writer: str,
        source_table: str = "memory",
        source_id_prefix: str | None = None,
    ) -> str | None:
        """Read a file from disk and store it as a single embedding.

        Skips files whose content hasn't changed since the last store
        (checked via content_hash in the DB).

        Returns the source_id written, or None if the file was skipped.
        """
        path = Path(path)
        if not path.exists() or not path.is_file():
            raise FileNotFoundError(path)

        text = path.read_text(encoding="utf-8")
        if not text.strip():
            return None

        if source_id_prefix:
            source_id = f"{source_id_prefix.rstrip('/')}/{path.name}"
        else:
            source_id = f"{writer}/{path.name}"

        new_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if not await self._needs_reembedding(source_table, source_id, new_hash):
            return None

        await self.store(
            text=text,
            writer=writer,
            source_id=source_id,
            source_table=source_table,
            metadata={"filename": path.name, "chars": len(text)},
            origin_path=str(path),
        )
        return source_id

    # ----- read -----------------------------------------------------------

    async def search(
        self,
        query: str,
        *,
        writer: str | None = None,
        source_table: str | None = None,
        min_similarity: float = 0.0,
        limit: int = 10,
        include_summaries: bool = True,
    ) -> list[MemoryHit]:
        """Semantic search across embeddings.

        Args:
            query: Natural language query. Embedded via nomic-embed-text.
            writer: Optional filter on the writer column (e.g. "claude-code").
            source_table: Optional filter on source_table (e.g. "memory", "posts").
                          Note the plural! Passing "post" silently returns zero.
            min_similarity: Cosine-similarity floor (0.0 = no floor).
            limit: Max rows to return.

        Returns a list of MemoryHit objects, sorted by similarity descending.

        When ``app_settings.rag_engine_enabled`` is true AND no ``writer``
        filter is passed, the query is routed through the LlamaIndex
        retriever (``services.rag_engine.get_rag_retriever``) instead of
        the inline pgvector path. That activates whatever extras the
        operator has enabled — ``rag_hybrid_enabled`` (BM25 + vector RRF
        fusion), ``rag_rerank_enabled`` (cross-encoder rerank), etc.
        Writer-filtered queries fall through to the legacy path because
        the rag_engine retriever doesn't expose a writer filter today.
        """
        if not query.strip():
            return []

        # Lane D #329 sub-issue 4: optional LlamaIndex routing.
        # Default-off; operator opts in via rag_engine_enabled. A writer
        # filter or include_summaries=False skips the routing because the
        # retriever has no parameter for either yet.
        if writer is None and include_summaries and await self._rag_engine_enabled():
            try:
                hits = await self._search_via_rag_engine(
                    query,
                    source_table=source_table,
                    min_similarity=min_similarity,
                    limit=limit,
                )
                return hits
            except Exception as e:
                # Loud fallback per `feedback_no_silent_defaults`. The
                # operator turned this rail on intentionally — silently
                # reverting to the legacy path masks regressions (a
                # missing dep, an unreachable embed model, a graph
                # wiring bug) and creates "why did my hybrid+rerank
                # extras stop affecting result quality?" mysteries.
                #
                # Three independent surfaces fire:
                #   1. exception log with full traceback
                #   2. audit_log row → QA Rails / Observability dashboards
                #   3. notify_operator → Discord ops (or Telegram if critical)
                # Search itself still works — fallback continues below —
                # so a bad framework upgrade can't take down the site.
                await self._notify_rag_engine_fallback(query, e)

        embedding = await self.embed(query)
        vector_str = "[" + ",".join(str(v) for v in embedding) + "]"

        where_clauses = ["1 - (embedding <=> $1::vector) >= $2"]
        args: list[Any] = [vector_str, min_similarity]
        if source_table:
            where_clauses.append(f"source_table = ${len(args) + 1}")
            args.append(source_table)
        if writer:
            where_clauses.append(f"writer = ${len(args) + 1}")
            args.append(writer)
        if not include_summaries:
            where_clauses.append("is_summary = FALSE")

        args.append(limit)
        sql = f"""
            SELECT source_table, source_id, text_preview, chunk_text, metadata,
                   writer, origin_path,
                   1 - (embedding <=> $1::vector) as similarity
            FROM embeddings
            WHERE {' AND '.join(where_clauses)}
            ORDER BY embedding <=> $1::vector
            LIMIT ${len(args)}
        """

        pool = await self._require_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(sql, *args)

        hits: list[MemoryHit] = []  # type: ignore[no-redef]
        for row in rows:
            meta = row["metadata"]
            if isinstance(meta, str):
                try:
                    meta = json.loads(meta)
                except json.JSONDecodeError:
                    meta = {}
            hits.append(
                MemoryHit(
                    source_table=row["source_table"],
                    source_id=row["source_id"],
                    similarity=float(row["similarity"]),
                    text_preview=row["text_preview"] or "",
                    # .get(): this column post-dates the row shape some
                    # callers hand-build, and is NULL on every row written
                    # before the poindexter#1033 migration. Both fall back
                    # to the preview rather than KeyError-ing.
                    chunk_text=row.get("chunk_text") or row["text_preview"] or "",
                    writer=row["writer"],
                    origin_path=row["origin_path"],
                    metadata=meta or {},
                )
            )
        return hits

    # ----- convenience helpers -------------------------------------------

    async def search_decisions(
        self, query: str, *, limit: int = 5
    ) -> list[MemoryHit]:
        """Search memory for decisions/feedback/project context only.

        Equivalent to the `recall_decision` MCP tool but without the
        HTTP hop. Filters to `source_table='memory'`.
        """
        return await self.search(
            query,
            source_table="memory",
            limit=limit,
            min_similarity=0.3,
        )

    async def find_similar_posts(
        self, topic: str, *, limit: int = 5, min_similarity: float = 0.75
    ) -> list[MemoryHit]:
        """Find published posts similar to a topic. Powers the pre-generation
        semantic dedup check in the canonical_blog template's verify_task stage.

        Note: source_table is 'posts' (plural). Passing 'post' silently
        returns zero matches — that bug already burned us twice, so this
        helper hardcodes the correct value.
        """
        return await self.search(
            topic,
            source_table="posts",
            limit=limit,
            min_similarity=min_similarity,
        )

    async def stats(self) -> dict[str, dict[str, Any]]:
        """Return counts + latest update per source_table and writer.

        Intended as the data source for the /memory dashboard from #192.

        Returns a dict of the shape:
            {
                "by_source_table": {"memory": {"count": 172, "newest": datetime, ...}, ...},
                "by_writer":       {"claude-code": {"count": 70, "newest": datetime, ...}, ...},
            }
        """
        pool = await self._require_pool()
        async with pool.acquire() as conn:
            by_source = await conn.fetch(
                """
                SELECT source_table as key,
                       COUNT(*) as count,
                       MIN(created_at) as oldest,
                       MAX(updated_at) as newest
                FROM embeddings
                GROUP BY source_table
                ORDER BY COUNT(*) DESC
                """
            )
            by_writer = await conn.fetch(
                """
                SELECT COALESCE(writer, 'unknown') as key,
                       COUNT(*) as count,
                       MIN(created_at) as oldest,
                       MAX(updated_at) as newest
                FROM embeddings
                GROUP BY writer
                ORDER BY COUNT(*) DESC
                """
            )

        def _rows_to_dict(rows) -> dict[str, dict[str, Any]]:
            out: dict[str, dict[str, Any]] = {}
            for r in rows:
                out[r["key"]] = {
                    "count": int(r["count"]),
                    "oldest": r["oldest"],
                    "newest": r["newest"],
                }
            return out

        return {
            "by_source_table": _rows_to_dict(by_source),
            "by_writer": _rows_to_dict(by_writer),
        }

    # ----- internals ------------------------------------------------------

    async def _needs_reembedding(
        self, source_table: str, source_id: str, new_hash: str
    ) -> bool:
        """Return True when the row is absent OR its hash differs."""
        pool = await self._require_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT content_hash FROM embeddings
                WHERE source_table = $1 AND source_id = $2
                  AND chunk_index = 0 AND embedding_model = $3
                """,
                source_table,
                source_id,
                self.embed_model,
            )
        if row is None:
            return True
        return row["content_hash"] != new_hash

    async def _require_pool(self) -> asyncpg.Pool:
        if self._pool is None:
            await self.connect()
        assert self._pool is not None
        return self._pool

    async def _notify_rag_engine_fallback(
        self, query: str, exc: Exception,
    ) -> None:
        """Surface a rag_engine→legacy fallback through three channels.

        Per ``feedback_no_silent_defaults``: when an operator-enabled
        rail breaks, every observability surface needs to fire so the
        regression can't hide as "queries silently went back to the
        legacy path." Each surface is independent — a failure in one
        (Discord webhook down, audit logger not yet bound) doesn't
        suppress the others.
        """
        # 1. Local logger — always fires, full traceback to stderr/Loki.
        logger.warning(
            "[memory] rag_engine_enabled=true but the LlamaIndex path "
            "raised %s: %s — falling back to legacy pgvector. "
            "Investigate + either fix the retriever or set "
            "app_settings.rag_engine_enabled='false' until repaired. "
            "query=%r",
            type(exc).__name__, exc, query[:120],
            exc_info=exc,
        )

        # 2. audit_log → Grafana dashboards. Best-effort: if the audit
        # logger isn't initialised (early bootstrap, test env) the helper
        # silently drops the event. That's the only surface where silent
        # is acceptable — the WARNING above already fired and the
        # operator notification below still runs.
        try:
            from poindexter.services.audit_log import audit_log_bg
            audit_log_bg(
                "rag_engine_fallback",
                "memory_client",
                {
                    "exception_type": type(exc).__name__,
                    "exception_message": str(exc)[:500],
                    "query_preview": query[:200],
                },
                severity="warning",
            )
        except Exception:  # silent-ok: surface 2 of 3 in this fan-out fallback notifier — the WARNING at the top of _notify_rag_engine_fallback already fired loudly and operator-notify (surface 3) still runs; audit_log_bg silently drops when the audit logger isn't bound (bootstrap/test), the only acceptable silent surface here (see docstring above)
            pass

        # 3. Operator notification — Discord ops by default, escalates
        # to Telegram on the next failure window via the existing
        # notify_operator dedup. Never let notify itself raise.
        try:
            from poindexter.services.integrations.operator_notify import notify_operator
            await notify_operator(
                f"⚠️ rag_engine fallback fired — {type(exc).__name__}: "
                f"{str(exc)[:160]}. Search reverted to legacy path. "
                f"Check the Observability dashboard or set "
                f"`rag_engine_enabled=false` until fixed.",
                critical=False,
            )
        except Exception as notify_exc:  # silent-ok: surface 3's own guard — "never let notify raise" (comment above); surfaces 1 (WARNING) + 2 (audit_log) already recorded the fallback, so a Discord/Telegram hiccup must not re-raise into the notifier
            logger.debug(
                "[memory] notify_operator for rag_engine_fallback failed: %s",
                notify_exc,
            )

    async def _rag_engine_enabled(self) -> bool:
        """Return True when ``app_settings.rag_engine_enabled = 'true'``.

        Per #329 sub-issue 4 — operator opts in to LlamaIndex retrieval.
        Reads through the pool MemoryClient already owns; the value is
        cheap enough that we don't bother caching (one row per call,
        and the call site is a single semantic search at content-pipeline
        cadence — not a hot loop).
        """
        try:
            pool = await self._require_pool()
            async with pool.acquire() as conn:
                row = await conn.fetchrow(
                    "SELECT value FROM app_settings "
                    "WHERE key = 'rag_engine_enabled' AND is_active = true "
                    "LIMIT 1"
                )
        except Exception:  # silent-ok: fail-safe read — on failure RAG is treated as disabled and search falls back to the legacy pgvector path; a DB-read failure here coincides with broader DB unavailability where RAG is moot (mirrors the annotated sibling _rag_embed_base_url / _rag_extras_flags)
            return False
        if not row:
            return False
        return str(row["value"] or "").strip().lower() in ("true", "1", "yes", "on")

    async def _rag_extras_flags(self) -> tuple[bool, bool]:
        """Return ``(hybrid_enabled, rerank_enabled)`` from app_settings.

        2026-05-27 — added because ``_search_via_rag_engine`` was calling
        ``get_rag_retriever`` without passing ``site_config``, which made
        the retriever fall into its tests/bootstrap default branch where
        ``hybrid`` and ``rerank`` are forced ``False``. Net effect: even
        with ``rag_engine_enabled=true`` AND ``rag_hybrid_enabled=true``
        AND ``rag_rerank_enabled=true`` in app_settings (the prod state
        per CLAUDE.md from 2026-05-16), the LlamaIndex retriever ran
        vector-only — the BM25+RRF and cross-encoder rerank wrappers
        were dormant code. This was the "hybrid+rerank wiring is in
        flight" footnote on the rag_engine row in CLAUDE.md's services
        table.

        Read directly through the pool (same shape as
        ``_rag_engine_enabled``) so MemoryClient stays standalone — it
        doesn't have a SiteConfig wired in like the FastAPI worker does.
        Best-effort: any read failure returns ``(False, False)`` and the
        retriever runs vector-only — same behavior as before this fix,
        which is the safe degrade.
        """
        try:
            pool = await self._require_pool()
            async with pool.acquire() as conn:
                rows = await conn.fetch(
                    "SELECT key, value FROM app_settings "
                    "WHERE key IN ('rag_hybrid_enabled', 'rag_rerank_enabled') "
                    "AND is_active = true"
                )
        except Exception:
            return (False, False)
        values = {r["key"]: str(r["value"] or "").strip().lower() for r in rows}
        truthy = ("true", "1", "yes", "on")
        return (
            values.get("rag_hybrid_enabled", "") in truthy,
            values.get("rag_rerank_enabled", "") in truthy,
        )

    async def _rag_embed_base_url(self) -> str | None:
        """Return the Ollama embed endpoint (``local_llm_api_url``) from
        app_settings, or ``None`` when unset.

        2026-07-11 — the companion to ``_rag_extras_flags``. Because
        ``_search_via_rag_engine`` calls ``get_rag_retriever`` WITHOUT a
        ``site_config`` (MemoryClient is standalone), the retriever fell into
        its "no site_config" branch where the query-embedding ``base_url`` was
        hardcoded to ``http://localhost:11434``. Inside the worker container
        Ollama isn't on localhost — it's on ``host.docker.internal:11434`` (the
        ``local_llm_api_url`` value) — so every embed failed ("Failed to
        connect to Ollama") and ``find_similar_posts`` returned zero hits: the
        internal-linking RAG layer AND the pre-generation semantic-dedup check
        were both silently dead in prod (~1 injection in 27 runs). The
        2026-05-27 fix recovered ``hybrid``/``rerank`` from the same branch this
        way but missed ``base_url``.

        Read directly through the pool (same shape as ``_rag_engine_enabled``)
        so MemoryClient stays standalone. Returns ``None`` when unset/blank so
        the retriever keeps its localhost default — the test/bootstrap-safe
        behavior that avoids reaching a real host Ollama.
        """
        try:
            pool = await self._require_pool()
            async with pool.acquire() as conn:
                row = await conn.fetchrow(
                    "SELECT value FROM app_settings "
                    "WHERE key = 'local_llm_api_url' AND is_active = true "
                    "LIMIT 1"
                )
        except Exception:  # silent-ok: best-effort settings read; on failure fall back to the retriever's localhost default — a DB-read failure here coincides with broader DB unavailability where RAG is moot (mirrors _rag_engine_enabled / _rag_extras_flags)
            return None
        if not row:
            return None
        value = str(row["value"] or "").strip()
        return value or None

    async def _search_via_rag_engine(
        self,
        query: str,
        *,
        source_table: str | None,
        min_similarity: float,
        limit: int,
    ) -> list[MemoryHit]:
        """Route the search through ``services.rag_engine.get_rag_retriever``.

        Converts the LlamaIndex ``NodeWithScore`` output back into
        ``MemoryHit`` so callers see the same shape regardless of which
        path serviced the query. ``writer`` and ``origin_path`` survive
        the round-trip via the retriever's metadata payload.
        """
        from poindexter.services.rag_engine import get_rag_retriever

        pool = await self._require_pool()
        # 2026-05-27: explicitly pass `hybrid` + `rerank` so the retriever
        # honors the operator's app_settings flags. Without these,
        # get_rag_retriever falls into its "site_config is None" branch
        # where both default to False — even with the master switch on,
        # the BM25+RRF and cross-encoder rerank wrappers would never
        # instantiate. The wrappers themselves have been wired since
        # 2026-05-10; only this call site was missing the flag pass.
        hybrid, rerank = await self._rag_extras_flags()
        # 2026-07-11: also resolve the Ollama embed endpoint from the pool and
        # pass it explicitly. Without this the retriever's "no site_config"
        # branch hardcodes localhost:11434, which has no Ollama inside the
        # worker container — the embed fails and every RAG query returns zero
        # hits. Same read-from-pool-and-pass pattern as hybrid/rerank above.
        embed_base_url = await self._rag_embed_base_url()
        retriever = await get_rag_retriever(
            pool,
            top_k=limit,
            min_similarity=min_similarity,
            source_filter=[source_table] if source_table else None,
            hybrid=hybrid,
            rerank=rerank,
            embed_base_url=embed_base_url,
        )
        nodes = await retriever.aretrieve(query)

        hits: list[MemoryHit] = []
        for nws in nodes:
            md = dict(getattr(nws.node, "metadata", {}) or {})
            score = float(getattr(nws, "score", 0.0) or 0.0)
            # On the rerank path `score` is a raw cross-encoder logit, not a
            # cosine — attach a display-only 0-1 normalization so writer-prompt
            # surfaces don't render a negative "similarity". `.similarity` keeps
            # the raw score for ordering + threshold consumers (see MemoryHit).
            display_similarity = (
                _rerank_logit_to_similarity(score) if rerank else None
            )
            hits.append(
                MemoryHit(
                    source_table=str(md.get("source_table", "")),
                    source_id=str(md.get("source_id", "")),
                    similarity=score,
                    display_similarity=display_similarity,
                    # node.text is the FULL chunk since poindexter#1033, so
                    # clip it back down for the display field rather than
                    # letting whole chunks reach dashboards/CLI/voice. Before
                    # #1033 this line put node.text (then a 500-char preview)
                    # straight into text_preview, which is why the two search
                    # paths used to disagree about what the field meant.
                    text_preview=_node_preview(nws.node),
                    chunk_text=getattr(nws.node, "text", "") or "",
                    writer=md.get("writer"),
                    origin_path=md.get("origin_path"),
                    metadata={
                        k: v
                        for k, v in md.items()
                        if k not in ("source_table", "source_id", "writer", "origin_path")
                    },
                )
            )
        return hits
