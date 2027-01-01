"""Handler: ``retention.embeddings_collapse``.

Compresses old embeddings by clustering semantically similar rows and
replacing each cluster with a single centroid + summary row. Reduces
pgvector index size while preserving retrieval quality for future semantic
search.

Config keys (from the ``config`` JSONB column on the retention_policies row):
- ``source_table`` (str, required) — embeddings.source_table discriminator.
- ``age_days`` (int, default 90) — candidate rows older than this are
  eligible.
- ``cluster_size`` (int, default 8) — target rows per cluster. Cluster
  *count* scales with the candidate pool (``k ~= candidates / cluster_size``,
  floored at 2), so a high-volume source doesn't collapse down to a
  handful of giant, mostly-lossy clusters. See ``_choose_cluster_count``.
- ``batch_size`` (int, default 500) — max candidate rows fetched per run
  (oldest-first). Bounds both memory and the number of LLM summarization
  calls a single run can trigger (~batch_size / cluster_size clusters);
  a source with a large backlog catches up incrementally across runs
  instead of clustering everything in one pass. Same pattern as
  ``embeddings_orphan_prune``'s ``batch_size``.
- ``summary_provider`` (str, default "ollama") — "ollama" calls the local
  budget-tier model; anything else (e.g. ``joined_preview``) asks for the
  joined-preview heuristic by name.
- ``max_consecutive_summary_failures`` (int, default 3) — with an LLM
  provider, stop the run after this many clusters in a row came back
  without a summary (each one waits out ``summary_timeout_s``).
- ``summary_timeout_s`` (int, default 60) — per-cluster LLM timeout.
- ``prompt_template`` (str, optional) — per-policy-row summarizer prompt.
  When unset, the ``memory.collapse_old_embeddings.summary`` SKILL.md
  catalog key is resolved via UnifiedPromptManager.

Returns: {
    "deleted":      int,   # raw rows removed
    "summarized":   int,   # summary rows written
    "source_table": str,
    "clusters":     int,   # clusters that produced a summary
    "batch_size":   int,   # candidate-fetch cap that was in effect
    "summary_failures": int,  # clusters left alone: no summary, no delete
}

## Clustering

Pure-Python k-means on L2-normalized embedding vectors — cosine-equivalent,
no numpy/sklearn dependency. ``k = min(cluster_size, max(2, n // 2))`` so
small candidate sets always produce meaningful clusters. Deterministic via a
fixed seed so re-runs on identical data behave identically.

## Transaction safety

Each cluster's "write summary + delete originals" pair runs inside a single
``conn.transaction()`` — a failure anywhere rolls the whole cluster back,
leaving raw rows intact for the next run. Idempotent: ``is_summary = FALSE``
filters already-collapsed summaries out of the candidate query.

## LLM summarization

When ``summary_provider = "ollama"``, each cluster's preview texts are sent
to the configured ``summary_model`` for a 3-6 sentence dense factual summary.
A cluster whose summary call fails or comes back empty is LEFT ALONE: no
summary row is written and none of its raw rows are deleted, so the next run
tries it again. If no cluster in a run could be summarized the handler raises
:class:`SummaryUnavailable`, which the runner records as the policy's
``last_error``. The same goes for an LLM provider with no model configured.

The joined-preview heuristic keeps 200 characters of each member, so it is
only used when the policy asks for it by name. Until 2026-12-23 it was also
the fallback for any LLM failure, and the raw rows were deleted behind it: on
2026-12-19, with the summary model not yet installed after a restore, one run
wrote 74 joined-preview rows and deleted 1,499 vectors. Prompt resolution order: per-policy-row
``config.prompt_template`` > ``memory.collapse_old_embeddings.summary``
catalog key (SKILL.md; no in-code copy).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
import random
from collections.abc import Iterable, Sequence
from datetime import datetime, timedelta, timezone
from typing import Any

from poindexter.services.integrations.registry import register_handler

logger = logging.getLogger(__name__)

_DEFAULT_BATCH_SIZE = 500


# ---------------------------------------------------------------------------
# Embedding vector helpers
# ---------------------------------------------------------------------------


def _parse_vector(raw: Any) -> list[float]:
    """Turn pgvector's string/list/tuple representation into list[float]."""
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)):
        return [float(v) for v in raw]
    text = str(raw).strip()
    if text.startswith("[") and text.endswith("]"):
        text = text[1:-1]
    if not text:
        return []
    return [float(v) for v in text.split(",") if v.strip()]


def _l2_norm(v: Sequence[float]) -> float:
    return math.hypot(*v)


def _normalize(v: Sequence[float]) -> list[float]:
    n = _l2_norm(v)
    if n == 0.0:
        return list(v)
    return [x / n for x in v]


def _mean(vectors: Sequence[Sequence[float]]) -> list[float]:
    if not vectors:
        return []
    return [math.fsum(column) / len(vectors) for column in zip(*vectors, strict=True)]


def _vector_literal(v: Sequence[float]) -> str:
    return "[" + ",".join(repr(float(x)) for x in v) + "]"


# ---------------------------------------------------------------------------
# K-means clustering
# ---------------------------------------------------------------------------


def _choose_cluster_count(n: int, cluster_size: int) -> int:
    """Cluster count for ``n`` candidates targeting ~``cluster_size`` rows each.

    Scales with volume: doubling ``n`` roughly doubles the cluster count,
    keeping average cluster size near ``cluster_size`` regardless of how
    large the candidate pool is. Floored at 2 (kmeans_cluster itself caps
    ``k`` back down to ``n`` for tiny pools). A prior version capped
    ``k`` at ``cluster_size`` directly — fine for small pools, but for a
    large pool it silently forced everything into ``cluster_size`` giant
    clusters instead of ``~n / cluster_size`` right-sized ones.
    """
    if n <= 0:
        return 0
    size = max(1, cluster_size)
    return max(2, n // size)


def kmeans_cluster(
    vectors: Sequence[Sequence[float]],
    k: int,
    *,
    max_iters: int = 20,
    seed: int = 1337,
) -> tuple[list[int], list[list[float]]]:
    """Lloyd's k-means on L2-normalized vectors (cosine-equivalent).

    Returns ``(assignments, centroids)``. Deterministic for a given seed.

    This is pure CPU work with nothing to await: call it through
    ``asyncio.to_thread``. ``math.dist`` keeps the inner loop in C, which took
    a real batch (1,500 rows, 75 clusters) from 53 s to 6 s with the same
    groups.
    """
    if not vectors:
        return [], []

    n = len(vectors)
    if k <= 0:
        k = 1
    if k > n:
        k = n

    normed = [_normalize(v) for v in vectors]
    rng = random.Random(seed)

    seed_indices = rng.sample(range(n), k)
    centroids: list[list[float]] = [list(normed[i]) for i in seed_indices]

    assignments = [0] * n
    for _ in range(max_iters):
        changed = False
        for i, v in enumerate(normed):
            best_c = 0
            best_d = math.dist(v, centroids[0])
            for c_idx in range(1, k):
                d = math.dist(v, centroids[c_idx])
                if d < best_d:
                    best_d = d
                    best_c = c_idx
            if assignments[i] != best_c:
                assignments[i] = best_c
                changed = True

        new_centroids: list[list[float]] = []
        for c_idx in range(k):
            members = [normed[i] for i, a in enumerate(assignments) if a == c_idx]
            if members:
                new_centroids.append(_normalize(_mean(members)))
            else:
                new_centroids.append(centroids[c_idx])
        centroids = new_centroids

        if not changed:
            break

    return assignments, centroids


# ---------------------------------------------------------------------------
# Summary content + metadata
# ---------------------------------------------------------------------------


def build_summary_text(previews: Iterable[str], *, chars_per_member: int = 200) -> str:
    """Join the first ``chars_per_member`` chars of each preview.

    Lossy-but-fast fallback when LLM summarization is disabled or fails.
    """
    parts: list[str] = []
    for p in previews:
        if not p:
            continue
        snippet = p.strip().replace("\n", " ")
        if len(snippet) > chars_per_member:
            snippet = snippet[:chars_per_member].rstrip() + "..."
        parts.append(snippet)
    return " | ".join(parts)


_SUMMARY_PROMPT_KEY = "memory.collapse_old_embeddings.summary"


def _resolve_summary_prompt_template() -> str:
    """The cluster-collapse summarizer template with no placeholders filled; the
    caller fills ``{n}`` / ``{source_table}`` / ``{joined}``. A missing key raises: prompts live only in the SKILL.md packs (no in-code copy since 2026-10-09).
    """
    from poindexter.services.prompt_manager import get_prompt_manager

    return get_prompt_manager()._resolve_template_with_meta(_SUMMARY_PROMPT_KEY)[0]


class SummaryUnavailable(RuntimeError):
    """An LLM-summarized policy could not get a summary, so it deleted nothing."""


async def build_summary_text_via_llm(
    previews: Sequence[str],
    *,
    source_table: str,
    model: str,
    timeout_s: int,
    prompt_template: str | None = None,
    pool: Any = None,
) -> str | None:
    """Summarize a cluster via the LiteLLM dispatcher (poindexter#827 sweep).

    An explicit ``prompt_template`` (the per-policy-row config value)
    wins; when None, the template resolves from the SKILL.md catalog via
    :func:`_resolve_summary_prompt_template`.

    Routes through ``dispatch_complete`` so the collapse summarizer lands
    in ``cost_logs`` + Langfuse like every other LLM call — the direct
    OllamaClient path this replaces was one of the last dispatcher
    bypasses. Requires ``pool``; without one the LLM step is skipped
    (returns ``None``). Never raises: ``None`` means "no summary", and the
    caller leaves that cluster's rows in place.
    """
    if not previews:
        return None
    if pool is None:
        logger.warning(
            "[retention.embeddings_collapse] no pool — skipping LLM "
            "summarization; the cluster is left as it is",
        )
        return None

    pieces: list[str] = []
    for p in previews:
        if not p:
            continue
        s = p.strip().replace("\r\n", "\n")
        if len(s) > 800:
            s = s[:800].rstrip() + "..."
        pieces.append(s)

    if not pieces:
        return None

    prompt = (prompt_template or _resolve_summary_prompt_template()).format(
        n=len(pieces),
        source_table=source_table,
        joined="\n---\n".join(pieces),
    )

    try:
        from poindexter.services.llm_providers.dispatcher import dispatch_complete

        completion = await dispatch_complete(
            pool=pool,
            messages=[{"role": "user", "content": prompt}],
            model=model,
            tier="budget",
            phase="retention_embeddings_collapse",
            temperature=0.3,
            max_tokens=400,
            timeout_s=float(timeout_s),
        )
        text = (getattr(completion, "text", "") or "").strip()
        if not text:
            return None
        if text.startswith('"') and text.endswith('"'):
            text = text[1:-1].strip()
        return text or None
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "[retention.embeddings_collapse] LLM summarization failed "
            "for source=%s (%d members): %s — leaving the cluster as it is",
            source_table, len(pieces), exc,
        )
        return None


def build_summary_metadata(
    source_table: str,
    source_ids: Sequence[str],
    *,
    cluster_index: int,
    cluster_size: int,
    age_days: int,
) -> dict[str, Any]:
    return {
        "is_summary": True,
        "collapse_source": source_table,
        "collapsed_source_ids": list(source_ids),
        "collapsed_count": len(source_ids),
        "cluster_index": cluster_index,
        "cluster_size": cluster_size,
        "age_days_cutoff": age_days,
        "collapsed_at": datetime.now(timezone.utc).isoformat(),
    }


def _summary_source_id(source_table: str, source_ids: Sequence[str]) -> str:
    digest = hashlib.sha1(
        ("|".join(sorted(source_ids))).encode("utf-8"),
        usedforsecurity=False,
    ).hexdigest()[:16]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
    return f"summary/{source_table}/{stamp}/{digest}"


def _content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# DB helpers
# ---------------------------------------------------------------------------


async def _write_summary_and_delete(
    pool: Any,
    *,
    source_table: str,
    summary_id: str,
    summary_text: str,
    metadata: dict[str, Any],
    centroid: Sequence[float],
    embedding_model: str,
    raw_row_ids: Sequence[int],
) -> tuple[int, int]:
    """Write one summary row + delete N raw rows inside a transaction.

    Returns ``(summaries_written, deleted_count)``. On any failure the
    transaction rolls back and raw rows remain.
    """
    now = datetime.now(timezone.utc)
    content_hash = _content_hash(summary_text or summary_id)
    vector_str = _vector_literal(centroid)
    text_preview = (summary_text or summary_id)[:500]
    metadata_json = json.dumps(metadata)

    async with pool.acquire() as conn:
        async with conn.transaction():
            summary_row = await conn.fetchrow(
                """
                INSERT INTO embeddings (
                    source_table, source_id, content_hash, chunk_index,
                    text_preview, chunk_text, embedding_model, embedding,
                    metadata, writer, is_summary, created_at, updated_at
                )
                VALUES (
                    $1, $2, $3, 0,
                    $4, $9, $5, $6::vector, $7::jsonb,
                    'collapse_handler', TRUE, $8, $8
                )
                ON CONFLICT (source_table, source_id, chunk_index, embedding_model)
                DO UPDATE SET content_hash  = EXCLUDED.content_hash,
                              embedding     = EXCLUDED.embedding,
                              metadata      = EXCLUDED.metadata,
                              text_preview  = EXCLUDED.text_preview,
                              chunk_text    = EXCLUDED.chunk_text,
                              is_summary    = TRUE,
                              updated_at    = EXCLUDED.updated_at
                RETURNING id
                """,
                source_table,
                summary_id,
                content_hash,
                text_preview,
                embedding_model,
                vector_str,
                metadata_json,
                now,
                # Collapse summaries are retrieval targets like any other row,
                # so they carry the full summary text (poindexter#1033) rather
                # than only the 500-char display preview above.
                summary_text or summary_id,
            )
            if summary_row is None:
                raise RuntimeError(
                    "summary insert returned no row — refusing to delete originals"
                )

            verify = await conn.fetchval(
                "SELECT 1 FROM embeddings WHERE id = $1 AND is_summary = TRUE",
                summary_row["id"],
            )
            if not verify:
                raise RuntimeError("summary row verification failed — rolling back")

            deleted_count = 0
            for row_id in raw_row_ids:
                result = await conn.execute(
                    "DELETE FROM embeddings WHERE id = $1 AND is_summary = FALSE",
                    row_id,
                )
                try:
                    deleted_count += int(result.split()[-1])
                except (ValueError, IndexError):
                    pass  # silent-ok: parse failure; the partial-delete guard (deleted_count != len) warns below

            if deleted_count != len(raw_row_ids):
                logger.warning(
                    "[retention.embeddings_collapse] expected %d deletes, got %d "
                    "(source=%s) — committing partial delete",
                    len(raw_row_ids), deleted_count, source_table,
                )

    logger.info(
        "[retention.embeddings_collapse] source=%s wrote summary %s, "
        "deleted %d raw rows",
        source_table, summary_id, deleted_count,
    )
    return 1, deleted_count


# ---------------------------------------------------------------------------
# Handler
# ---------------------------------------------------------------------------


@register_handler("retention", "embeddings_collapse")
async def embeddings_collapse(
    payload: Any,
    *,
    site_config: Any,
    row: dict[str, Any],
    pool: Any,
) -> dict[str, Any]:
    """Cluster old embeddings for ``source_table`` and replace with summaries."""
    if pool is None:
        raise RuntimeError("retention.embeddings_collapse: pool unavailable")

    config = row.get("config") or {}
    if not isinstance(config, dict):
        config = {}

    source_table = config.get("source_table")
    if not source_table:
        raise ValueError(
            "retention.embeddings_collapse: config.source_table is required"
        )

    age_days = int(config.get("age_days") or 90)
    cluster_size = int(config.get("cluster_size") or 8)
    batch_size = int(config.get("batch_size") or _DEFAULT_BATCH_SIZE)
    summary_provider = str(config.get("summary_provider") or "ollama").strip().lower()
    summary_timeout_s = int(config.get("summary_timeout_s") or 60)

    # Model: the policy's own ``summary_model`` (set it with
    # `poindexter retention config set <name> summary_model=<model>`, so two
    # policies can collapse at different sizes), else the operator's memory
    # summarizer, ``memory_compression_summary_model`` (the setting
    # ``retention_summarize_to_table`` reads). No model name is written in code:
    # a literal ``phi4:14b`` default here kept this job on phi4 after the memory
    # summarizer moved to the resident 3090 judge (2026-10-09). With neither set,
    # the policy refuses to run: the only summary left would be the
    # joined-preview heuristic, and the raw rows would be deleted behind it.
    #
    # ``embedding_collapse_summary_model`` was retired 2026-06-24 when the
    # standalone collapse job folded into this handler; installs provisioned
    # before then may still carry an orphan row. It is not read; do not restore it.
    summary_model = str(
        config.get("summary_model")
        or (site_config.get("memory_compression_summary_model", "") if site_config else "")
        or ""
    ).strip()
    llm_summaries = summary_provider == "ollama"
    if llm_summaries and not summary_model:
        raise SummaryUnavailable(
            "retention.embeddings_collapse: no summary model — set the policy's "
            "summary_model or app_settings.memory_compression_summary_model "
            "(or summary_provider=joined_preview to accept the lossy "
            "heuristic). Nothing was deleted."
        )
    max_consecutive_failures = max(
        1, int(config.get("max_consecutive_summary_failures", 3) or 3)
    )

    # Per-policy-row prompt override; None → the SKILL.md catalog default
    # (memory.collapse_old_embeddings.summary) resolved downstream.
    summary_prompt_template = str(config.get("prompt_template") or "").strip() or None

    cutoff = datetime.now(timezone.utc) - timedelta(days=max(0, age_days))

    # Fetch old raw rows. Oldest-first + LIMIT so a large backlog is worked
    # off incrementally across runs instead of loading (and clustering)
    # the entire eligible set in one pass.
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT id, source_id, text_preview, metadata,
                   embedding, embedding_model, writer, origin_path
            FROM embeddings
            WHERE source_table = $1
              AND created_at < $2
              AND is_summary = FALSE
            ORDER BY created_at ASC
            LIMIT $3
            """,
            source_table,
            cutoff,
            batch_size,
        )

    if len(rows) < 2:
        logger.debug(
            "[retention.embeddings_collapse] %s: only %d candidates — skip",
            row.get("name"), len(rows),
        )
        return {
            "deleted": 0, "summarized": 0, "source_table": source_table,
            "clusters": 0, "batch_size": batch_size,
        }

    # Parse vectors; skip rows with missing/malformed embeddings.
    parsed: list[dict[str, Any]] = []
    for r in rows:
        vec = _parse_vector(r["embedding"])
        if not vec:
            continue
        parsed.append({
            "id": r["id"],
            "source_id": r["source_id"],
            "text_preview": r["text_preview"] or "",
            "embedding": vec,
            "embedding_model": r["embedding_model"],
        })
    if len(parsed) < 2:
        return {
            "deleted": 0, "summarized": 0, "source_table": source_table,
            "clusters": 0, "batch_size": batch_size,
        }

    k = _choose_cluster_count(len(parsed), cluster_size)
    vectors = [p["embedding"] for p in parsed]
    # Off the event loop: run inline, this froze the worker's API, console and
    # every other job for over a minute each morning until 2027-01-01.
    assignments, centroids = await asyncio.to_thread(kmeans_cluster, vectors, k)

    # Group by cluster assignment.
    clusters: dict[int, list[dict[str, Any]]] = {}
    for i, a in enumerate(assignments):
        clusters.setdefault(a, []).append(parsed[i])

    # Dominant embedding model across all rows.
    model_counts: dict[str, int] = {}
    for p in parsed:
        m = p.get("embedding_model") or ""
        model_counts[m] = model_counts.get(m, 0) + 1
    dominant_model = max(model_counts.items(), key=lambda kv: kv[1])[0] or "nomic-embed-text"

    total_deleted = total_summarized = total_clusters = 0
    summary_failures = consecutive_failures = 0

    for cluster_idx, members in clusters.items():
        if len(members) < 2:
            continue  # lone-member cluster is not a compression

        if not centroids or cluster_idx >= len(centroids):
            continue
        centroid = centroids[cluster_idx]
        if not centroid:
            continue

        member_ids = [m["source_id"] for m in members]
        row_ids = [m["id"] for m in members]
        summary_id = _summary_source_id(source_table, member_ids)

        previews = [m["text_preview"] for m in members]
        summary_text: str | None = None
        if llm_summaries:
            summary_text = await build_summary_text_via_llm(
                previews,
                source_table=source_table,
                model=summary_model,
                timeout_s=summary_timeout_s,
                prompt_template=summary_prompt_template,
                pool=pool,
            )
            if not summary_text:
                # No summary means no deletion. The rows stay and the next
                # run tries again; a model that is down is not a reason to
                # trade 20 vectors for 200 characters of each.
                summary_failures += 1
                consecutive_failures += 1
                if consecutive_failures >= max_consecutive_failures:
                    logger.error(
                        "[retention.embeddings_collapse] %s: %d cluster(s) in a "
                        "row got no summary from %s — stopping this run",
                        row.get("name"), consecutive_failures, summary_model,
                    )
                    break
                continue
            consecutive_failures = 0
        else:
            summary_text = build_summary_text(previews)

        metadata = build_summary_metadata(
            source_table,
            member_ids,
            cluster_index=int(cluster_idx),
            cluster_size=len(members),
            age_days=age_days,
        )

        try:
            summaries_written, deleted = await _write_summary_and_delete(
                pool,
                source_table=source_table,
                summary_id=summary_id,
                summary_text=summary_text,
                metadata=metadata,
                centroid=centroid,
                embedding_model=dominant_model,
                raw_row_ids=row_ids,
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception(
                "[retention.embeddings_collapse] cluster write failed "
                "source=%s cluster=%s: %s",
                source_table, cluster_idx, exc,
            )
            continue

        if summaries_written:
            total_summarized += summaries_written
            total_clusters += 1
        total_deleted += deleted

    logger.info(
        "[retention.embeddings_collapse] %s: summarized=%d deleted=%d clusters=%d "
        "summary_failures=%d (candidates=%d, batch_size=%d)",
        row.get("name"), total_summarized, total_deleted, total_clusters,
        summary_failures, len(parsed), batch_size,
    )
    if summary_failures and not total_summarized:
        raise SummaryUnavailable(
            f"retention.embeddings_collapse: {summary_model} gave no summary "
            f"for {summary_failures} cluster(s) of {source_table} and none "
            "succeeded. Nothing was deleted; check that the model is "
            "installed and its endpoint is up."
        )
    return {
        "deleted": total_deleted,
        "summarized": total_summarized,
        "source_table": source_table,
        "clusters": total_clusters,
        "batch_size": batch_size,
        "summary_failures": summary_failures,
    }
