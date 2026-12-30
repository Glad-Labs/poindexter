"""Topic batch orchestrator.

Per-niche flow:
  1. read candidates from ``topic_pool``, which the taps fill
  2. carry-forward leftover candidates from prior batch with decay
  3. dedup the combined pool (intra-batch + vs-existing) via
     get_deduplicator() — mirrors the legacy TopicDiscovery._deduplicate
     pass the niche-batch rewrite originally dropped
  4. embedding pre-rank against goal vectors → top 10
  5. LLM final-score on the top 10 → final batch_size winners
  6. write topic_batch + topic_candidates / internal_topic_candidates rows
  7. tell the operator the batch is ready
  8. record discovery_run

Implementation note — lazy imports
==================================
Both ``embed_text`` and ``llm_final_score`` are imported *inside* the
methods that use them rather than at module top-level. This keeps the
test seam intact: ``monkeypatch.setattr("services.topic_ranking.embed_text", ...)``
needs to patch the source module before it's bound into our namespace,
otherwise the test would have to patch
``services.topic_batch_service.embed_text`` instead. Lazy imports give
test authors the cleaner patch path.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from poindexter.services.logger_config import get_logger
from poindexter.services.niche_service import Niche, NicheService
from poindexter.services.site_config import SiteConfig
from poindexter.services.topic_grounding import internal_grounding
from poindexter.services.topic_length import pick_target_length
from poindexter.services.topic_ranking import (
    ScoredCandidate,
    apply_decay,
    goal_vectors_for_niche,
    weighted_cosine_score,
)
from poindexter.services.topic_sanity import (
    TopicSanityError,
    evaluate_topic_sanity,
    resolve_min_alpha_words,
)
from poindexter.utils.findings import emit_finding

# #272 Phase-2d: the module-level ``site_config`` global + ``set_site_config``
# setter were removed. ``TopicBatchService`` now REQUIRES a keyword-only
# ``site_config`` in its constructor; construction sites thread it
# (jobs read ``config.get("_site_config")``, the CLI passes
# ``container.site_config``, tests pass ``SiteConfig()``). The internal
# ``topic_ranking`` helpers receive ``self._site_config``.

logger = get_logger(__name__)


_UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


def _looks_like_uuid(value: Any) -> bool:
    """True when ``value`` is a uuid-shaped string (a topic_pool id ref)."""
    return bool(value) and bool(_UUID_RE.match(str(value)))


@dataclass
class BatchSnapshot:
    id: UUID
    niche_id: UUID
    status: str
    candidate_count: int
    expires_at: datetime


@dataclass
class CandidateView:
    """Unified view of a candidate row across the external/internal
    candidate tables — used by ``show_batch`` so the operator sees one
    flat ranked list regardless of source table.

    ``effective_score = score * decay_factor`` is precomputed so callers
    don't have to repeat the multiply.
    """

    id: str
    kind: str  # 'external' | 'internal'
    title: str
    summary: str | None
    score: float
    decay_factor: float
    effective_score: float
    rank_in_batch: int
    operator_rank: int | None
    operator_edited_topic: str | None
    operator_edited_angle: str | None
    score_breakdown: dict[str, float]
    # The internal-corpus match that grounded an external candidate
    # (poindexter#822); None for internal / ungrounded winners.
    grounding_ref: dict | None = None


@dataclass
class BatchView:
    """Operator-facing snapshot of a batch + every candidate, sorted by
    ``effective_score`` desc."""

    id: UUID
    niche_id: UUID
    status: str
    picked_candidate_id: UUID | None
    candidates: list[CandidateView]


@dataclass
class OpenBatch:
    """An open batch + its resolved niche metadata — the unit the operator
    console's topic-triage surface lists.

    Wraps ``BatchView`` (the merged, effective-score-sorted candidate view)
    with the niche slug/name so the UI can label each batch without a second
    round-trip. ``niche_slug`` / ``niche_name`` are ``None`` only if the niche
    row vanished out from under an orphaned batch.
    """

    view: BatchView
    niche_slug: str | None
    niche_name: str | None


class _DedupCandidate:
    """Mutable ``_TopicLike`` adapter the deduplicators operate on.

    The dedup engines (``services.topic_dedup.TopicDeduplicator`` /
    ``SemanticDeduplicator``) mark ``.is_duplicate`` in place on objects
    exposing ``.title``. The niche-batch candidates are dicts of several
    shapes (fresh ``{"data": ...}`` vs carry-forward ``{"row": ...}``), so
    we wrap each one — remembering its pool and the original item — for the
    pass, then rebuild the filtered pools from the survivors.

    ``summary`` feeds the content engine's recent-coverage composite pass
    (title + angle is what separates re-treads from neighbours — see
    ``services/topic_recent_coverage.py``); ``duplicate_of`` receives the
    NAMED match dict when that pass drops the candidate, so the sweep can
    tell the operator which post blocked what.
    """

    __slots__ = ("title", "summary", "is_duplicate", "duplicate_of", "pool", "item")

    def __init__(
        self, title: str, pool: str, item: Any, summary: str = "",
    ) -> None:
        self.title = title
        self.summary = summary
        self.is_duplicate = False
        self.duplicate_of: dict[str, Any] | None = None
        self.pool = pool  # "external" | "internal"
        self.item = item


def _carried_origin(item: Any, row: Any) -> str | None:
    """Origin batch id when ``item`` is a carry-forward, else None.

    A carry-forward arrives as ``{"row": <db row dict>, "decay_factor": ...}``
    and its row carries the ``batch_id`` it came from. A freshly-pooled
    candidate arrives as ``{"kind": ..., "data": ...}`` with no batch_id —
    that absence IS the distinction, so this reads the shape rather than
    needing a separate flag threaded through scoring.
    """
    if not (isinstance(item, dict) and "row" in item):
        return None
    if not isinstance(row, dict):
        return None
    # Preserve the FIRST batch this candidate appeared in, not the last hop.
    # An in-place refresh re-reads the same open batch, so recording the
    # immediate source would just point at the batch the row is already in —
    # true but useless. The original answers the question that matters:
    # "how long has this topic been going round?"
    origin = row.get("carried_from_batch_id") or row.get("batch_id")
    return str(origin) if origin else None


class TopicBatchService:
    def __init__(self, pool, *, site_config: SiteConfig):
        self._pool = pool
        self._niche_svc = NicheService(pool)
        # #272 Phase-2d: injection is mandatory — no module-global fallback.
        self._site_config = site_config
        #: Why the last ``run_sweep`` returned no batch; None when it did.
        self.last_skip_reason: str | None = None

    async def run_sweep(self, *, niche_id: UUID) -> BatchSnapshot | None:
        """Turn the niche's pooled topics into a batch.

        ``None`` means no batch came out of it; ``last_skip_reason`` then says
        why, for the CLI and the API to show.
        """
        self.last_skip_reason = None
        niche = await self._niche_svc.get_by_id(niche_id)
        if niche is None:
            raise ValueError(f"unknown niche_id: {niche_id}")
        if not await self._floor_elapsed(niche):
            logger.info(
                "Sweep skipped — discovery cadence floor not elapsed for niche %s",
                niche.slug,
            )
            self.last_skip_reason = (
                "the last sweep was too recent (this niche sweeps at most every "
                f"{niche.discovery_cadence_minute_floor} minutes)"
            )
            return None
        # An open batch used to end the sweep here, which meant a paused
        # pipeline stopped discovering: the taps kept filling topic_pool but
        # nothing drained it, so the backlog aged into the topic_pool TTL and
        # was deleted (poindexter#1036). The halt on promotion is deliberate —
        # it is what stops the operator being buried — but it should not also
        # halt discovery.
        #
        # So an untouched open batch is REFRESHED in place rather than
        # skipped: same batch row, re-swept candidates, incumbents carried
        # forward with decay. Refreshing in place (rather than opening a
        # second batch) keeps the one-open-batch-per-niche invariant that
        # get_open_batch, topic_auto_resolve and the operator CLI all assume.
        refresh_of = None
        open_batch_id = await self._open_batch_id(niche.id)
        if open_batch_id is not None:
            if await self._operator_has_ranked(open_batch_id):
                # Never redraw a batch a human is midway through judging.
                logger.info(
                    "Sweep skipped — operator has ranked the open batch for "
                    "niche %s; leaving it alone",
                    niche.slug,
                )
                self.last_skip_reason = (
                    f"you have already ranked or edited the open batch {open_batch_id}; "
                    "resolve or reject it first"
                )
                return None
            refresh_of = open_batch_id
            logger.info(
                "Refreshing open batch %s for niche %s (discovery continues "
                "while promotion is throttled)",
                open_batch_id, niche.slug,
            )

        async with self._pool.acquire() as conn:
            run = await conn.fetchrow(
                "INSERT INTO discovery_runs (niche_id) VALUES ($1) RETURNING *",
                niche.id,
            )
        run_id = run["id"]

        try:
            # b2 pool-reader cutover (poindexter#812): candidates come from
            # the niche-tagged topic_pool the taps deposit into — the sweep
            # no longer dispatches sources inline. Ingestion failures (LLM
            # distill errors, dry sources) now happen in the tap runner and
            # can't sink a sweep; the sweep itself is a bounded SELECT.
            external, internal, pool_ids = await self._read_pool(niche)
            # When refreshing, the incumbents ARE the open batch's own
            # candidates — carrying from the last resolved batch instead
            # would drop everything this batch already found.
            carried = await self._load_carry_forward(
                niche.id, from_batch_id=refresh_of,
            )

            # Dedup BEFORE embed/pre-rank so duplicates never reach a batch
            # (and we don't pay to embed them). This mirrors the dedup pass
            # the legacy ``TopicDiscovery._deduplicate`` runs — the niche-
            # batch rewrite of topic discovery dropped it,
            # so batches were coming back with duplicate candidates (e.g.
            # internal RAG distilling one theme from two source rows landed
            # "operator surface unreachability" in a single batch x3).
            combined_external, combined_internal = await self._dedupe_candidates(
                external + carried["external"],
                internal + carried["internal"],
                niche=niche,
            )

            # Deterministic topic-sanity filter BEFORE embed/rank, so a
            # contentless title (2026-06-30: a dots-only dev.to headline
            # the LLM scorer then ranked TOP of its batch) never occupies
            # a batch slot, is never embedded, and is never carried
            # forward. Loud, not silent — emits one aggregated
            # topic_sanity_rejected finding per sweep.
            combined_external, combined_internal = (
                self._drop_contentless_candidates(
                    niche, combined_external, combined_internal,
                )
            )

            # Topic scope (poindexter#1127): when the niche states what it
            # covers and has the filter on, drop candidates whose main
            # subject is outside it — before embedding, so they never take a
            # pre-rank slot. Carried-forward incumbents are re-judged too, so
            # a scope edit applies to them on the next sweep.
            combined_external, combined_internal = await self._apply_topic_scope(
                niche, combined_external, combined_internal,
            )

            pool_external, pool_internal = await self._embed_and_pre_rank(
                niche,
                combined_external,
                combined_internal,
            )

            # Top-N per pool is operator-tunable via niche_top_n_per_pool
            # (migration 0119). Default 5 matches the prior hardcoded
            # slice — pre-rank + LLM-final-score then sees up to 2*N
            # candidates. Same key gates the slice inside
            # _embed_and_pre_rank so both ends of the funnel stay consistent.
            top_n = self._site_config.get_int("niche_top_n_per_pool", 5)
            # The operator's rubric, before a draft is spent on an idea that
            # can only be a repeat or a recap (services.taste_review). Ideas it
            # drops are replaced from further down each pre-ranked pool.
            top10 = await self._screen_by_taste(niche, pool_external, pool_internal, top_n)

            # Lazy import so tests can patch services.topic_ranking.llm_final_score.
            from poindexter.services.topic_ranking import llm_final_score

            goals = await self._niche_svc.get_goals(niche.id)
            # #272 Phase-2d: topic_ranking has no module global — pass the
            # DI-injected ``self._site_config``.
            scored = await llm_final_score(
                top10, goals, site_config=self._site_config, niche=niche,
            )

            # Cap internal_rag's share of the batch so the system-introspection
            # corpus (claude_sessions / brain / audit / memory) can't crowd out
            # external/consumer topics — finding #5 of the 2026-06-19 validation,
            # where internal_rag took 4/5 slots and the operator had to hand-edit
            # the winner to a real consumer topic. Internal candidates are known
            # by their pool; the cap is operator-tunable (1.0 disables it) and
            # backfills so a thin-external sweep still produces a full batch.
            internal_ids = {c.id for c in pool_internal}
            internal_share_cap = self._site_config.get_float(
                "niche_internal_rag_batch_share_cap", 0.5,
            )
            ranked = self._apply_source_diversity_cap(
                list(scored.values()),
                internal_ids,
                niche.batch_size,
                internal_share_cap,
            )

            # Guard against the empty-batch wedge. If discovery + ranking
            # yielded nothing this sweep (every source dry, everything
            # deduped away, or the LLM final-score returned no usable
            # rows), do NOT persist an empty ``open`` batch. A
            # candidate-less open batch can never be resolved, yet
            # ``_open_batch_exists`` would then short-circuit every future
            # sweep for this niche — a silent, multi-day content stall (the
            # shape of the 2026-05-28 and 2026-06-11 incidents). Record the
            # empty run on ``discovery_runs`` for observability and bail;
            # because no open batch is left behind, the next sweep retries
            # cleanly once the underlying source/LLM issue clears.
            if not ranked:
                logger.warning(
                    "Niche %s: sweep produced 0 rankable candidates "
                    "(external=%d internal=%d) — suppressing empty-batch "
                    "creation so the niche isn't wedged",
                    niche.slug, len(external), len(internal),
                )
                async with self._pool.acquire() as conn:
                    await conn.execute(
                        "UPDATE discovery_runs SET finished_at = NOW(), "
                        "candidates_generated = $1, error = $2 WHERE id = $3",
                        len(external) + len(internal),
                        "no rankable candidates — empty batch suppressed",
                        run_id,
                    )
                found = len(external) + len(internal)
                self.last_skip_reason = (
                    f"none of the {found} pooled topics made it through the checks"
                    if found else "the niche has no topics waiting in its pool"
                )
                return None

            batch = await self._write_batch(
                niche, ranked, pool_external, pool_internal,
                replace_batch_id=refresh_of,
            )

            # Flip the winners' pool rows to 'batched' so future sweeps
            # don't re-read them. Unchosen rows stay 'pooled' (they may win
            # a later sweep; the topic_pool retention policy prunes the
            # stale ones). Carry-forward candidates aren't pool rows —
            # their ids won't be in pool_ids, so they're naturally skipped.
            chosen_pool_ids = [
                str(c.id) for c in ranked if str(c.id) in pool_ids
            ]
            if chosen_pool_ids:
                from poindexter.services.topic_pool import mark_batched

                async with self._pool.acquire() as conn:
                    await mark_batched(conn, chosen_pool_ids)

            async with self._pool.acquire() as conn:
                await conn.execute(
                    "UPDATE discovery_runs SET finished_at = NOW(), batch_id = $1, "
                    "candidates_generated = $2, candidates_carried_forward = $3 "
                    "WHERE id = $4",
                    batch.id,
                    len(external) + len(internal),
                    len(carried["external"]) + len(carried["internal"]),
                    run_id,
                )

            # Notify only when a batch is genuinely NEW. A refresh re-runs on
            # the discovery cadence (every 30 min by default), so pinging on
            # each one would turn a useful "a batch is waiting" signal into
            # recurring noise about a batch the operator already knows about —
            # and a notification people learn to ignore is worse than none
            # (feedback_dont_silence_fix_dedup).
            if refresh_of is None:
                await self._notify_batch_ready(batch, niche)
            return batch
        except Exception as exc:
            async with self._pool.acquire() as conn:
                await conn.execute(
                    "UPDATE discovery_runs SET finished_at = NOW(), error = $1 WHERE id = $2",
                    str(exc),
                    run_id,
                )
            raise

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _apply_source_diversity_cap(
        scored_candidates: list,
        internal_ids: set[str],
        batch_size: int,
        internal_share_cap: float,
    ) -> list:
        """Pick up to ``batch_size`` candidates by LLM score while capping the
        internal_rag share, so external/consumer sources are guaranteed batch
        representation (finding #5: internal_rag took 4/5 slots on 2026-06-19).

        SOFT cap. Pass 1 walks candidates best-score-first and admits internal
        ones only until ``floor(batch_size * cap)`` are taken — external fills
        the rest. Pass 2 backfills any slots still empty (external was too thin)
        with the best remaining candidates, so a sweep never under-fills the
        batch and a single-source (internal-only) batch is identical to the old
        plain top-N-by-score slice. ``cap >= 1.0`` disables the cap.

        ``internal_ids`` is the set of ``ScoredCandidate.id`` values from the
        internal pool — the caller knows each candidate's source by its pool.
        """
        ranked = sorted(scored_candidates, key=lambda c: -(c.llm_score or 0))
        if internal_share_cap >= 1.0 or batch_size <= 0:
            return ranked[:batch_size]
        max_internal = int(batch_size * internal_share_cap)
        picked: list = []
        internal_taken = 0
        for c in ranked:  # pass 1 — honour the cap
            if len(picked) >= batch_size:
                break
            if c.id in internal_ids and internal_taken >= max_internal:
                continue
            picked.append(c)
            if c.id in internal_ids:
                internal_taken += 1
        if len(picked) < batch_size:  # pass 2 — backfill rather than under-fill
            chosen = {id(c) for c in picked}
            for c in ranked:
                if len(picked) >= batch_size:
                    break
                if id(c) not in chosen:
                    picked.append(c)
        return picked

    async def _floor_elapsed(self, niche: Niche) -> bool:
        """True if enough time has passed since the last sweep for this niche.

        Compares against ``MAX(started_at)`` — even an in-flight or errored
        run counts toward the floor so we don't hammer external sources
        when something's wedged. Excludes the current run because this
        check runs *before* the discovery_runs INSERT.
        """
        async with self._pool.acquire() as conn:
            last = await conn.fetchval(
                "SELECT MAX(started_at) FROM discovery_runs WHERE niche_id = $1",
                niche.id,
            )
        if last is None:
            return True
        floor = timedelta(minutes=niche.discovery_cadence_minute_floor)
        return (datetime.now(timezone.utc) - last) >= floor

    async def _open_batch_id(self, niche_id: UUID) -> UUID | None:
        """Id of this niche's open batch, or None.

        Ordered + LIMIT 1 rather than assuming uniqueness: the invariant is
        maintained by convention, not a constraint, and a sweep must never
        raise because history left two rows behind.
        """
        async with self._pool.acquire() as conn:
            return await conn.fetchval(
                "SELECT id FROM topic_batches WHERE niche_id = $1 "
                "AND status = 'open' ORDER BY created_at DESC LIMIT 1",
                niche_id,
            )

    async def _operator_has_ranked(self, batch_id: UUID) -> bool:
        """True when a human has started judging this batch.

        Guards the in-place refresh: redrawing a batch someone is midway
        through reviewing would discard their work and change the list under
        them. Edits count as well as ranks — an operator who rewrote a topic
        or angle has invested in the batch even if they have not ordered it
        yet.

        ``topic_auto_resolve`` also writes ``operator_rank``, but only at
        resolve time, after which the batch is no longer ``open`` — so its
        bulk ranking cannot be mistaken for human review here. If it ever
        did leave a ranked open batch behind (a crash between its ranking
        step and ``resolve_batch``), this errs toward skipping, which is the
        safe direction.
        """
        async with self._pool.acquire() as conn:
            return bool(await conn.fetchval(
                """
                SELECT EXISTS (
                    SELECT 1 FROM topic_candidates
                     WHERE batch_id = $1 AND (
                        operator_rank IS NOT NULL
                        OR operator_edited_topic IS NOT NULL
                        OR operator_edited_angle IS NOT NULL)
                    UNION ALL
                    SELECT 1 FROM internal_topic_candidates
                     WHERE batch_id = $1 AND (
                        operator_rank IS NOT NULL
                        OR operator_edited_topic IS NOT NULL
                        OR operator_edited_angle IS NOT NULL)
                )
                """,
                batch_id,
            ))

    async def _open_batch_exists(self, niche_id: UUID) -> bool:
        async with self._pool.acquire() as conn:
            count = await conn.fetchval(
                "SELECT count(*) FROM topic_batches "
                "WHERE niche_id = $1 AND status = 'open'",
                niche_id,
            )
        return (count or 0) > 0

    async def _read_pool(
        self, niche: Niche,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], set[str]]:
        """Read this niche's pooled candidates (b2 pool-reader cutover).

        The taps (``tap.builtin_topic_source`` rows in ``external_taps``)
        deposit candidates into ``topic_pool``; the sweep reads the
        best-scored ``per_source_limit`` rows per source and splits them
        into the (external, internal) lists ``_embed_and_pre_rank``
        consumes. Also returns the set of pool row ids read, so the sweep
        can flip the batch winners to ``batched`` after ``_write_batch``.

        Replaces the deleted ``_discover_external`` /
        ``_discover_internal`` inline-dispatch pair — their per-source
        loop body lives on verbatim in the tap handler
        (``services/integrations/handlers/tap_builtin_topic_source.py``).
        """
        from poindexter.services.topic_pool import read_pooled

        per_source_limit = self._site_config.get_int(
            "niche_pool_read_per_source_limit", 20,
        )
        items = await read_pooled(
            self._pool, niche_id=niche.id, per_source_limit=per_source_limit,
        )
        external = [i for i in items if i["kind"] == "external"]
        internal = [i for i in items if i["kind"] == "internal"]
        pool_ids = {
            i["data"]["id"] if i["kind"] == "external"
            else i["data"]["primary_ref"]
            for i in items
        }
        logger.info(
            "Niche %s: read %d pooled candidate(s) (%d external, %d "
            "internal, per-source cap %d)",
            niche.slug, len(items), len(external), len(internal),
            per_source_limit,
        )
        return external, internal, pool_ids

    async def _load_carry_forward(
        self, niche_id: UUID, *, from_batch_id: UUID | None = None,
    ) -> dict[str, list]:
        """Pull unpicked candidates from the most recent resolved batch and
        return them with ``decay_factor`` pre-multiplied by the configured
        carry-forward decay factor (default 0.7).

        The decay multiplier on each carry-forward implements the spec's
        "older candidates lose weight" — by the third batch a candidate
        has decayed to factor^3 of its original score (0.7^3 ≈ 0.343 at
        the default). Tunable via
        ``niche_carry_forward_decay_factor`` (migration 0119).

        **Eligibility is "was not picked", not "was not ranked".** The
        original filter was ``operator_rank IS NULL``, which encoded the
        MANUAL flow's assumption: an operator ranks only the candidates they
        care about and leaves the rest NULL, so unranked meant unwanted-but-
        reusable. ``topic_auto_resolve`` then arrived and set
        ``operator_rank = rank_in_batch`` on **every** candidate in the batch
        so it could resolve without an operator — which silently made every
        auto-resolved batch's losers permanently ineligible.

        Measured 2026-08-30: **0 of 1,077 candidates had ever been carried
        forward** and every ``decay_factor`` in both tables was still 1.0. The
        whole carry-forward mechanism was dead columns, and every sweep was
        discarding four good candidates to keep one. Filtering on the batch's
        own ``picked_candidate_id`` instead is what the name always meant, and
        it works under both flows.
        """
        decay = self._site_config.get_float(
            "niche_carry_forward_decay_factor", 0.7,
        )

        # Refresh path: incumbents are the OPEN batch's own candidates, and
        # none of them has been picked (an open batch has no winner yet), so
        # every one carries. Sourcing from the last resolved batch here would
        # silently drop everything the open batch had already found.
        if from_batch_id is not None:
            async with self._pool.acquire() as conn:
                ext = await conn.fetch(
                    "SELECT * FROM topic_candidates WHERE batch_id = $1",
                    from_batch_id,
                )
                int_ = await conn.fetch(
                    "SELECT * FROM internal_topic_candidates WHERE batch_id = $1",
                    from_batch_id,
                )
            return {
                "external": [
                    {"row": dict(r), "decay_factor": float(r["decay_factor"]) * decay}
                    for r in ext
                ],
                "internal": [
                    {"row": dict(r), "decay_factor": float(r["decay_factor"]) * decay}
                    for r in int_
                ],
            }

        async with self._pool.acquire() as conn:
            ext = await conn.fetch(
                """
                SELECT tc.* FROM topic_candidates tc
                  JOIN topic_batches b ON b.id = tc.batch_id
                 WHERE tc.niche_id = $1
                   AND b.id = (
                       SELECT id FROM topic_batches
                        WHERE niche_id = $1 AND status = 'resolved'
                     ORDER BY resolved_at DESC LIMIT 1
                   )
                   AND NOT (
                       b.picked_candidate_id = tc.id
                       AND COALESCE(b.picked_candidate_kind, 'external') = 'external'
                   )
                """,
                niche_id,
            )
            int_ = await conn.fetch(
                """
                SELECT ic.* FROM internal_topic_candidates ic
                  JOIN topic_batches b ON b.id = ic.batch_id
                 WHERE ic.niche_id = $1
                   AND b.id = (
                       SELECT id FROM topic_batches
                        WHERE niche_id = $1 AND status = 'resolved'
                     ORDER BY resolved_at DESC LIMIT 1
                   )
                   AND NOT (
                       b.picked_candidate_id = ic.id
                       AND b.picked_candidate_kind = 'internal'
                   )
                """,
                niche_id,
            )
        return {
            "external": [
                {"row": dict(r), "decay_factor": float(r["decay_factor"]) * decay}
                for r in ext
            ],
            "internal": [
                {"row": dict(r), "decay_factor": float(r["decay_factor"]) * decay}
                for r in int_
            ],
        }

    async def _dedupe_candidates(
        self,
        external: list,
        internal: list,
        niche: Niche | None = None,
    ) -> tuple[list, list]:
        """Drop duplicate candidates before they reach the batch.

        Delegates to ``get_deduplicator()`` so the ``topic_dedup_engine``
        app_setting still selects word-overlap (default) vs semantic, and
        runs BOTH passes over the combined external+internal pool:

        - intra-batch: collapses the same topic surfaced twice this sweep
          (cross-source, or internal RAG distilling one theme from two
          source rows — identical ``distilled_topic``, distinct
          ``primary_ref`` — which survives the dict-keyed pre-rank as two
          ids). Fresh candidates are listed before carry-forwards, so a
          fresh/carried collision keeps the fresh copy.
        - vs-existing: drops candidates whose title already matches a
          published post or in-flight content_task; the content engine's
          recent-coverage pass additionally matches the title+angle
          composite against recent published/in-flight composites and
          NAMES the colliding post (incident 2026-07-23: internal_rag
          re-proposed the Grafana-telemetry theme 5× after it published).

        Candidates dropped with a named match are surfaced as ONE
        aggregated ``topic_duplicate_suppressed`` finding per sweep
        (severity info — the system working, board-visible, never pages).

        Fail-open: a deduplicator error must never sink the sweep — log and
        return the candidates un-deduped. A duplicate is a far smaller
        problem than the content stall an exception here would cause (same
        posture as the empty-batch-wedge guard in ``run_sweep``).
        """
        from poindexter.services.topic_dedup_semantic import get_deduplicator

        wrappers: list[_DedupCandidate] = []
        for item in external:
            wrappers.append(
                _DedupCandidate(
                    self._external_title(item), "external", item,
                    summary=self._external_summary(item),
                )
            )
        for item in internal:
            wrappers.append(
                _DedupCandidate(
                    self._internal_title(item), "internal", item,
                    summary=self._internal_angle(item),
                )
            )
        if not wrappers:
            return external, internal

        deduper = get_deduplicator(
            self._pool, site_config=self._site_config,
            niche_slug=niche.slug if niche else None,
        )
        try:
            await deduper.mark_duplicates(wrappers)
        except Exception:
            logger.warning(
                "Dedup pass failed — proceeding with un-deduped candidates",
                exc_info=True,
            )
            return external, internal

        fresh_external = [
            w.item for w in wrappers
            if w.pool == "external" and not w.is_duplicate
        ]
        fresh_internal = [
            w.item for w in wrappers
            if w.pool == "internal" and not w.is_duplicate
        ]
        dropped = len(wrappers) - (len(fresh_external) + len(fresh_internal))
        if dropped:
            logger.info(
                "Dedup dropped %d duplicate candidate(s) "
                "(external %d→%d, internal %d→%d)",
                dropped, len(external), len(fresh_external),
                len(internal), len(fresh_internal),
            )
        named = [
            (w, w.duplicate_of)
            for w in wrappers
            if w.is_duplicate and w.duplicate_of is not None
        ]
        if named:
            niche_slug = niche.slug if niche else "?"
            emit_finding(
                source="topic_batch_service",
                kind="topic_duplicate_suppressed",
                title=(
                    f"Suppressed {len(named)} candidate(s) near-duplicating "
                    f"recent coverage (niche {niche_slug})"
                ),
                body="\n".join(
                    f"- {w.title!r} ≈ {match.get('title')!r} "
                    f"({match.get('kind')}, "
                    f"cosine {match.get('similarity')})"
                    for w, match in named
                ),
                severity="info",
                dedup_key=f"topic-duplicate-suppressed:{niche_slug}",
                extra={
                    "stage": "sweep_dedup",
                    "niche_slug": niche_slug,
                    "suppressed": [
                        {
                            "pool": w.pool,
                            "title": w.title[:200],
                            "match": match,
                        }
                        for w, match in named
                    ],
                },
            )
        return fresh_external, fresh_internal

    @staticmethod
    def _external_title(item: Any) -> str:
        """Title of an external candidate across its shapes — fresh
        ``{"data": {...}}`` / carry-forward ``{"row": {...}}`` / legacy
        flat dict. Mirrors the shape handling in ``_embed_and_pre_rank``."""
        if isinstance(item, dict) and "row" in item:
            row = item["row"]
        elif isinstance(item, dict) and "data" in item:
            row = item["data"]
        else:
            row = item
        if isinstance(row, dict):
            return (row.get("title") or "").strip()
        return ""

    @staticmethod
    def _external_summary(item: Any) -> str:
        """Summary of an external candidate across the same shapes
        ``_external_title`` handles — feeds the recent-coverage composite."""
        if isinstance(item, dict) and "row" in item:
            row = item["row"]
        elif isinstance(item, dict) and "data" in item:
            row = item["data"]
        else:
            row = item
        if isinstance(row, dict):
            return (row.get("summary") or "").strip()
        return ""

    @staticmethod
    def _internal_title(item: Any) -> str:
        """Distilled topic of an internal candidate across its shapes —
        fresh ``InternalCandidate`` dataclass under ``data`` / carry-forward
        row dict under ``row``."""
        if isinstance(item, dict) and "data" in item:
            data = item["data"]
        elif isinstance(item, dict) and "row" in item:
            data = item["row"]
        else:
            data = item
        # InternalCandidate dataclass (fresh) exposes ``.distilled_topic``;
        # carry-forward row dicts carry it under the "distilled_topic" key
        # (falling back to "title"). 3-arg getattr keeps both shapes happy.
        topic = getattr(data, "distilled_topic", None)
        if topic is None and isinstance(data, dict):
            topic = data.get("distilled_topic") or data.get("title")
        return (topic or "").strip()

    @staticmethod
    def _internal_angle(item: Any) -> str:
        """Distilled angle of an internal candidate across the same shapes
        ``_internal_title`` handles — feeds the recent-coverage composite
        (the angle text is what internal_rag re-states near-verbatim when it
        re-proposes an already-published theme)."""
        if isinstance(item, dict) and "data" in item:
            data = item["data"]
        elif isinstance(item, dict) and "row" in item:
            data = item["row"]
        else:
            data = item
        angle = getattr(data, "distilled_angle", None)
        if angle is None and isinstance(data, dict):
            angle = data.get("distilled_angle") or data.get("summary")
        return (angle or "").strip()

    def _drop_contentless_candidates(
        self,
        niche: Niche,
        external: list,
        internal: list,
    ) -> tuple[list, list]:
        """Drop candidates whose title fails the deterministic topic-sanity
        gate before they can occupy a batch slot.

        2026-06-30 incident: the dev.to tap surfaced a post titled
        ``". .. . ... . .... . .... . ... ."`` — the embedding pre-rank
        didn't sink it and the LLM final-scorer ranked it TOP of its batch
        (65 vs 40-48 for real headlines), so it auto-resolved into a full
        GPU run. Sanity must be calculated, not LLM-judged
        (the calculated-not-generated rule); this filter runs after
        dedup and before embedding so garbage is never embedded, ranked,
        or carried forward.

        Loud, not silent (``feedback_no_silent_defaults``): emits ONE
        aggregated ``topic_sanity_rejected`` finding per sweep with every
        dropped title, so a tap emitting separator junk is visible on the
        Findings board instead of quietly shrinking batches.
        """
        min_words = resolve_min_alpha_words(self._site_config)
        kept_external: list = []
        kept_internal: list = []
        dropped: list[tuple[str, str, str]] = []  # (pool, reason, title)

        for item in external:
            title = self._external_title(item)
            verdict = evaluate_topic_sanity(title, min_alpha_words=min_words)
            if verdict.ok:
                kept_external.append(item)
            else:
                dropped.append(("external", verdict.reason or "", title))
        for item in internal:
            title = self._internal_title(item)
            verdict = evaluate_topic_sanity(title, min_alpha_words=min_words)
            if verdict.ok:
                kept_internal.append(item)
            else:
                dropped.append(("internal", verdict.reason or "", title))

        if dropped:
            logger.warning(
                "Niche %s: dropped %d contentless candidate(s) at sweep "
                "intake: %s",
                niche.slug, len(dropped),
                "; ".join(f"[{p}/{r}] {t!r:.60}" for p, r, t in dropped),
            )
            emit_finding(
                source="topic_batch_service",
                kind="topic_sanity_rejected",
                title=(
                    f"Dropped {len(dropped)} contentless topic candidate(s) "
                    f"at sweep intake (niche {niche.slug})"
                ),
                body="\n".join(
                    f"- [{pool}] {reason}: {title!r}"
                    for pool, reason, title in dropped
                ),
                severity="warn",
                dedup_key=f"topic-sanity-intake:{niche.slug}",
                extra={
                    "stage": "sweep_intake",
                    "niche_slug": niche.slug,
                    "dropped": [
                        {"pool": pool, "reason": reason, "title": title[:200]}
                        for pool, reason, title in dropped
                    ],
                },
            )
        return kept_external, kept_internal

    async def _judge_scope(
        self, niche: Niche, external: list, internal: list,
    ) -> tuple[Any, list[tuple[str, str, Any]]]:
        """Run the scope check over both pools. Returns the result and the
        judged items as ``(scope_id, pool, item)``."""
        from poindexter.services.topic_scope import ScopeItem, check_scope

        judged: list[tuple[str, str, Any]] = []
        scope_items: list[ScopeItem] = []
        for i, item in enumerate(external):
            sid = f"e{i}"
            text = self._external_title(item)
            summary = self._external_summary(item)
            judged.append((sid, "external", item))
            scope_items.append(ScopeItem(sid, f"{text} — {summary}" if summary else text))
        for i, item in enumerate(internal):
            sid = f"i{i}"
            text = self._internal_title(item)
            angle = self._internal_angle(item)
            judged.append((sid, "internal", item))
            scope_items.append(ScopeItem(sid, f"{text} — {angle}" if angle else text))
        result = await check_scope(scope_items, niche, site_config=self._site_config)
        return result, judged

    async def _apply_topic_scope(
        self, niche: Niche, external: list, internal: list,
    ) -> tuple[list, list]:
        """Drop out-of-scope candidates when the niche's scope filter is on.

        A no-op for a niche with no ``topic_subject`` or with
        ``topic_scope_filter`` off. Fails open: a candidate the check could
        not judge is kept, and a failed check emits
        ``topic_scope_check_failed`` so an off filter never looks like an
        empty one. Drops are reported as one ``topic_scope_filtered``
        finding per sweep.
        """
        if not niche.has_topic_scope or not niche.topic_scope_filter:
            return external, internal
        if not external and not internal:
            return external, internal

        result, judged = await self._judge_scope(niche, external, internal)
        kept_external: list = []
        kept_internal: list = []
        dropped: list[tuple[str, str]] = []  # (pool, title)
        for sid, pool, item in judged:
            title = (
                self._external_title(item) if pool == "external"
                else self._internal_title(item)
            )
            if sid in result.out_of_scope:
                dropped.append((pool, title))
            elif pool == "external":
                kept_external.append(item)
            else:
                kept_internal.append(item)

        if result.errors or result.unjudged:
            emit_finding(
                source="topic_batch_service",
                kind="topic_scope_check_failed",
                title=(
                    f"Topic scope check could not judge {len(result.unjudged)} "
                    f"candidate(s) for niche {niche.slug}; they were kept"
                ),
                body=(
                    "The scope filter keeps anything it cannot judge, so "
                    "off-subject topics may reach this batch.\n"
                    + "\n".join(f"- {e}" for e in result.errors[:5])
                ),
                severity="warn",
                dedup_key=f"topic-scope-check:{niche.slug}",
                extra={
                    "stage": "sweep_intake",
                    "niche_slug": niche.slug,
                    "unjudged": len(result.unjudged),
                    "errors": result.errors[:5],
                },
            )
        if dropped:
            logger.info(
                "Niche %s: topic scope dropped %d of %d candidate(s): %s",
                niche.slug, len(dropped), len(judged),
                "; ".join(f"[{p}] {t!r:.60}" for p, t in dropped),
            )
            emit_finding(
                source="topic_batch_service",
                kind="topic_scope_filtered",
                title=(
                    f"Topic scope dropped {len(dropped)} of {len(judged)} "
                    f"candidate(s) for niche {niche.slug}"
                ),
                body="\n".join(f"- [{pool}] {title!r}" for pool, title in dropped),
                severity="info",
                dedup_key=f"topic-scope-filter:{niche.slug}",
                extra={
                    "stage": "sweep_intake",
                    "niche_slug": niche.slug,
                    "judged": len(judged),
                    "dropped": [
                        {"pool": pool, "title": title[:200]}
                        for pool, title in dropped
                    ],
                },
            )
        return kept_external, kept_internal

    async def preview_scope(
        self, *, niche_id: UUID,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        """Judge the niche's current pool against its scope without
        changing anything (``poindexter topics niche check-scope``).

        Runs the check even when the filter is off, so an operator can see
        what turning it on would do. Returns ``(rows, errors)``: one row per
        candidate, ``{"pool", "title", "verdict"}`` with verdict ``in`` /
        ``out`` / ``unjudged``, and the check's error messages, which say why
        anything is unjudged.
        """
        niche = await self._niche_svc.get_by_id(niche_id)
        if niche is None:
            raise ValueError(f"unknown niche_id: {niche_id}")
        if not niche.has_topic_scope:
            raise ValueError(
                f"niche {niche.slug} has no topic subject; set one with "
                f"'poindexter topics niche set-scope {niche.slug} --subject ...'"
            )
        external, internal, _ = await self._read_pool(niche)
        result, judged = await self._judge_scope(niche, external, internal)
        rows: list[dict[str, Any]] = []
        for sid, pool, item in judged:
            title = (
                self._external_title(item) if pool == "external"
                else self._internal_title(item)
            )
            verdict = (
                "out" if sid in result.out_of_scope
                else "in" if sid in result.in_scope
                else "unjudged"
            )
            rows.append({"pool": pool, "title": title, "verdict": verdict})
        return rows, list(result.errors)

    async def _screen_by_taste(
        self, niche: Niche, pool_external: list, pool_internal: list, top_n: int,
    ) -> list:
        """The top ``top_n`` of each pool that the operator's rubric keeps.

        Screens the shortlist with :func:`services.taste_review.screen_topics`
        and, when ideas are dropped, judges the next ``top_n`` of each pool,
        for at most ``taste_review_screen_max_rounds`` rounds. A failed screen
        keeps every idea, so the result is never worse than the plain slice.
        """
        from poindexter.services.taste_review import screen_topics

        rounds = max(1, self._site_config.get_int("taste_review_screen_max_rounds", 3))
        dropped: dict[str, str] = {}
        judged: set[str] = set()
        today = datetime.now(timezone.utc).date().isoformat()

        def survivors(pool: list, depth: int) -> list:
            return [c for c in pool[:depth] if c.id not in dropped][:top_n]

        depth = top_n
        for round_no in range(rounds):
            depth = top_n * (round_no + 1)
            fresh = [c for c in pool_external[:depth] + pool_internal[:depth] if c.id not in judged]
            if not fresh:
                break
            try:
                dropped.update(await screen_topics(
                    pool=self._pool, site_config=self._site_config, niche_slug=niche.slug,
                    subject=getattr(niche, "topic_subject", None),
                    candidates=[(c.id, c.title, c.summary or "") for c in fresh], today=today,
                ))
            except Exception as exc:  # noqa: BLE001
                logger.warning("[TASTE] topic screen raised for %s (keeping the slice): %s", niche.slug, exc)
                break
            judged.update(c.id for c in fresh)
            full_ext = len(survivors(pool_external, depth)) >= min(top_n, len(pool_external))
            full_int = len(survivors(pool_internal, depth)) >= min(top_n, len(pool_internal))
            if full_ext and full_int:
                break
        if dropped:
            logger.info(
                "[TASTE] %s: the rubric dropped %d idea(s) before drafting: %s", niche.slug, len(dropped),
                "; ".join(f"{c.title[:50]!r} ({dropped[c.id][:60]})"
                          for c in pool_external + pool_internal if c.id in dropped),
            )
        return survivors(pool_external, depth) + survivors(pool_internal, depth)

    async def _embed_and_pre_rank(
        self,
        niche: Niche,
        external: list,
        internal: list,
    ) -> tuple[list[ScoredCandidate], list[ScoredCandidate]]:
        """Compute embedding + weighted cosine score per candidate.

        Returns (top external, top internal) — top 5 each, sorted by score
        descending.

        ``embed_text`` is imported lazily so
        ``monkeypatch.setattr("services.topic_ranking.embed_text", ...)``
        works without reaching into this module's namespace.
        """
        from poindexter.services.topic_ranking import embed_text

        goals = await self._niche_svc.get_goals(niche.id)
        # #272 Phase-2d: thread the DI-injected site_config into the
        # topic_ranking helpers (no module global there anymore).
        # NICHE_DEPTH is anchored on the niche's own subject when it states
        # one (poindexter#1127); every other goal uses the install-wide
        # description, as before.
        goal_vecs = await goal_vectors_for_niche(
            goals, niche, site_config=self._site_config,
        )

        # External-candidate internal grounding (poindexter#822). Read once
        # per sweep; applied only in the external branch below (internal
        # candidates come FROM the corpus, so grounding is tautological).
        grounding_enabled = self._site_config.get_bool(
            "niche_external_grounding_enabled", True,
        )
        penalty_factor = self._site_config.get_float(
            "niche_external_grounding_penalty_factor", 0.6,
        )
        from poindexter.services.topic_ranking import parse_rank_weights, source_rank_weight

        rank_weights = parse_rank_weights(
            self._site_config.get("topic_source_rank_weights", ""),
        )
        # Entity demand (2026-09-08): Wikipedia pageviews for the thing each
        # external candidate names, resolved once per sweep with bounded
        # concurrency and a 7-day DB cache. Fail-open per candidate — an
        # unknown is factor 1.0 with ``_wiki_views: None`` in the breakdown.
        # See services/entity_demand.py.
        from poindexter.services.entity_demand import (
            DemandSettings,
            WikipediaDemandScorer,
            combined_factor,
        )

        demand_settings = DemandSettings.from_site_config(self._site_config)
        demand_by_title: dict[str, Any] = {}
        if (
            demand_settings.enabled and external
            and WikipediaDemandScorer.shared_client_available()
        ):
            titles: list[str] = []
            for item in external:
                _row = (
                    item["row"] if isinstance(item, dict) and "row" in item
                    else item["data"] if isinstance(item, dict) and "data" in item
                    else item
                )
                if isinstance(_row, dict) and _row.get("title"):
                    titles.append(str(_row["title"]))
            try:
                scorer = WikipediaDemandScorer(settings=demand_settings, pool=self._pool)
                demand_by_title = await scorer.demand_for_many(titles)
            except Exception as exc:  # noqa: BLE001 — ranking must not depend on Wikimedia
                logger.warning(
                    "[topic_batch] entity demand lookup failed for the whole sweep "
                    "(%s: %s) — ranking without it", type(exc).__name__, exc,
                )
                demand_by_title = {}

        async def score_one(
            text: str, decay: float,
        ) -> tuple[float, dict[str, float], list[float]]:
            # Ollama refuses to embed empty input — return a zero score so
            # the candidate sinks to the bottom of the rank rather than
            # crashing the entire sweep. Caller already populates a
            # placeholder title so the candidate row stays valid for the
            # operator to see + reject. Empty vec → grounding is skipped.
            if not text or not text.strip():
                return 0.0, {g.goal_type: 0.0 for g in goals}, []
            vec = await embed_text(text, site_config=self._site_config)
            raw, breakdown = weighted_cosine_score(vec, goal_vecs, goals)
            return apply_decay(score=raw, decay_factor=decay), breakdown, vec

        penalized: list[tuple[str, float]] = []  # (title, similarity)
        ext_scored: list[ScoredCandidate] = []
        for item in external:
            # External candidates arrive in three shapes:
            #   - carry-forward: {"row": <db row dict>, "decay_factor": ...}
            #   - fresh plugin output: {"kind": "external", "data": <dict>}
            #   - legacy flat dict (defensive — tests may still emit this)
            if isinstance(item, dict) and "row" in item:
                row = item["row"]
            elif isinstance(item, dict) and "data" in item:
                row = item["data"]
            else:
                row = item
            assert row is not None
            text = (row.get("title") or "") + " " + (row.get("summary") or "")
            decay = item.get("decay_factor", 1.0) if isinstance(item, dict) else 1.0
            score, breakdown, vec = await score_one(text, decay)
            # Per-source rank weight (2026-09-07). The embedding score only
            # measures how well a candidate matches the niche's GOALS; it is
            # blind to whether anyone would ever search for it. Sources that
            # measure demand (search_autocomplete, gsc_query_gap) get a
            # multiplier here so a demand-backed candidate outranks an equally
            # on-goal HackerNews thread. Missing source -> 1.0; the factor is
            # recorded in the breakdown so the candidate row shows it. See
            # services.topic_ranking.source_rank_weight.
            source_weight = source_rank_weight(row.get("source_name"), rank_weights)
            if source_weight != 1.0:
                score *= source_weight
                breakdown["_source_weight"] = source_weight
            if demand_settings.enabled:
                _dm = demand_by_title.get(" ".join(str(row.get("title") or "").split()))
                demand_mult, demand_breakdown = combined_factor(
                    _dm.monthly_views if _dm is not None else None,
                    source_name=row.get("source_name"),
                    settings=demand_settings,
                )
                if _dm is not None and _dm.wiki_title:
                    demand_breakdown["_wiki_title"] = _dm.wiki_title
                breakdown.update(demand_breakdown)
                if demand_mult != 1.0:
                    score *= demand_mult

            grounding_match = None
            if grounding_enabled and vec:
                g = await internal_grounding(
                    self._pool, vec, site_config=self._site_config,
                )
                if not g.grounded:
                    score *= penalty_factor
                    penalized.append(
                        (row.get("title") or "Untitled", g.similarity or 0.0),
                    )
                # Record the similarity for observability (score_breakdown is
                # persisted to topic_candidates). Fail-open (similarity=None)
                # records 1.0 — we couldn't check, so treat as grounded.
                breakdown["_grounding"] = (
                    g.similarity if g.similarity is not None else 1.0
                )
                grounding_match = g.match

            ext_scored.append(
                ScoredCandidate(
                    id=str(row.get("id") or row.get("source_ref") or text[:40]),
                    title=row.get("title") or "Untitled",
                    summary=row.get("summary"),
                    embedding_score=score,
                    score_breakdown=breakdown,
                    grounding_match=grounding_match,
                    # Only a carry-forward item carries a batch_id — a fresh
                    # pool row has none, which is exactly the distinction.
                    carried_from_batch_id=_carried_origin(item, row),
                    decay_factor=decay,
                )
            )

        int_scored: list[ScoredCandidate] = []
        for item in internal:
            data = item["data"] if isinstance(item, dict) and "data" in item else item.get("row", item)
            decay = item.get("decay_factor", 1.0) if isinstance(item, dict) else 1.0

            # ``data`` is either an InternalCandidate dataclass (fresh) or a
            # row dict (carry-forward). Reach in via getattr-with-fallback
            # so both shapes work.
            def _field(name: str, default: str = "", _d: Any = data) -> str:
                if hasattr(_d, name):
                    return getattr(_d, name) or default
                if isinstance(_d, dict):
                    return _d.get(name) or default
                return default

            topic = _field("distilled_topic", "")
            angle = _field("distilled_angle", "")
            text = (topic + " " + angle).strip()
            # Internal candidates are grounded by definition — ignore the vec.
            score, breakdown, _ = await score_one(text, decay)

            primary_ref = _field("primary_ref", text[:40])
            int_scored.append(
                ScoredCandidate(
                    id=str(primary_ref or text[:40]),
                    title=topic or "Untitled",
                    summary=angle or None,
                    embedding_score=score,
                    score_breakdown=breakdown,
                    carried_from_batch_id=_carried_origin(item, data),
                    decay_factor=decay,
                )
            )

        if penalized:
            # Advisory (severity=info): visible on the Findings board, below
            # the alert-route watermark so it never pages. A niche whose
            # external feed is all-ungrounded is a corpus-coverage gap worth
            # seeing, not an incident.
            emit_finding(
                source="topic_batch_service",
                kind="external_topic_ungrounded",
                title=(
                    f"{len(penalized)} external candidate(s) penalized for "
                    f"missing internal grounding (niche {niche.slug})"
                ),
                body="\n".join(
                    f"- {title!r}: similarity={sim:.3f}"
                    for title, sim in penalized
                ),
                severity="info",
                dedup_key=f"external-grounding:{niche.slug}",
                extra={
                    "stage": "pre_rank",
                    "niche_slug": niche.slug,
                    "penalized": [
                        {"title": t[:200], "similarity": s}
                        for t, s in penalized
                    ],
                },
            )

        ext_scored.sort(key=lambda c: -c.embedding_score)
        int_scored.sort(key=lambda c: -c.embedding_score)
        # Same niche_top_n_per_pool key the run_sweep funnel uses so the
        # two ends of the pre-rank/final-score pipeline stay in lockstep.
        top_n = self._site_config.get_int("niche_top_n_per_pool", 5)
        return ext_scored[:top_n], int_scored[:top_n]

    async def _write_batch(
        self,
        niche: Niche,
        ranked: list[ScoredCandidate],
        all_external: list,
        all_internal: list,
        *,
        replace_batch_id: UUID | None = None,
    ) -> BatchSnapshot:
        """Create the topic_batches row + per-candidate rows in the
        appropriate table (external vs internal).

        Determines the destination table by checking which pre-rank pool
        the candidate's id appears in. The two pools are disjoint by
        construction (external candidates carry source_ref-derived ids;
        internal candidates carry primary_ref-derived ids).

        ``all_external`` and ``all_internal`` are
        ``list[ScoredCandidate]`` — the embed-pre-rank output. We just
        need their ids to route each ranked candidate to the right table.
        """
        internal_ids: set[str] = {str(sc.id) for sc in all_internal}

        # Batch lifetime — operator-tunable via niche_batch_expires_days
        # (migration 0119). Default 7 matches the prior hardcoded value.
        expires_days = self._site_config.get_int("niche_batch_expires_days", 7)
        expires = datetime.now(timezone.utc) + timedelta(days=expires_days)
        rank_in_batch = 0

        async with self._pool.acquire() as conn:
            async with conn.transaction():
                previous_refs: set[str] = set()
                if replace_batch_id is not None:
                    # In-place refresh. Same row (so the one-open-batch
                    # invariant holds and any external reference stays valid);
                    # candidates are replaced wholesale because ranking is
                    # relative — a merged set with stale ranks would order
                    # incorrectly. expires_at is pushed out so a batch being
                    # actively refreshed is not reaped as abandoned.
                    #
                    # poindexter#1042: the candidates being deleted here had
                    # their pool rows flipped to 'batched' when they won the
                    # previous ranking. Any of them that does NOT re-win below
                    # would otherwise stay 'batched' forever with no candidate
                    # and no task — 1,002 such rows on prod, and it burned the
                    # best-scored fresh rows first (every search_autocomplete
                    # row). Remember them so the loser set can be re-pooled.
                    previous_refs = await self._batch_pool_refs(conn, replace_batch_id)
                    await conn.execute(
                        "DELETE FROM topic_candidates WHERE batch_id = $1",
                        replace_batch_id,
                    )
                    await conn.execute(
                        "DELETE FROM internal_topic_candidates WHERE batch_id = $1",
                        replace_batch_id,
                    )
                    batch_row = await conn.fetchrow(
                        "UPDATE topic_batches SET expires_at = $2 "
                        "WHERE id = $1 RETURNING *",
                        replace_batch_id,
                        expires,
                    )
                else:
                    batch_row = await conn.fetchrow(
                        "INSERT INTO topic_batches (niche_id, status, expires_at) "
                        "VALUES ($1, 'open', $2) RETURNING *",
                        niche.id,
                        expires,
                    )
                for c in ranked:
                    rank_in_batch += 1
                    is_internal = c.id in internal_ids
                    if is_internal:
                        await conn.execute(
                            """
                            INSERT INTO internal_topic_candidates
                              (batch_id, niche_id, source_kind, primary_ref,
                               supporting_refs, distilled_topic, distilled_angle,
                               score, score_breakdown, rank_in_batch, decay_factor,
                               carried_from_batch_id)
                            VALUES ($1, $2, $3, $4, '[]'::jsonb, $5, $6, $7, $8::jsonb, $9, $10, $11)
                            """,
                            batch_row["id"],
                            niche.id,
                            "claude_session",
                            c.id,
                            c.title,
                            c.summary or "",
                            c.llm_score or 0,
                            _json(c.score_breakdown or {}),
                            rank_in_batch,
                            c.decay_factor,
                            c.carried_from_batch_id,
                        )
                    else:
                        await conn.execute(
                            """
                            INSERT INTO topic_candidates
                              (batch_id, niche_id, source_name, source_ref, title, summary,
                               score, score_breakdown, rank_in_batch, decay_factor,
                               grounding_ref, carried_from_batch_id)
                            VALUES ($1, $2, 'external', $3, $4, $5, $6, $7::jsonb, $8, $9, $10::jsonb, $11)
                            """,
                            batch_row["id"],
                            niche.id,
                            c.id,
                            c.title,
                            c.summary,
                            c.llm_score or 0,
                            _json(c.score_breakdown or {}),
                            rank_in_batch,
                            c.decay_factor,
                            _json(asdict(c.grounding_match))
                            if c.grounding_match else None,
                            c.carried_from_batch_id,
                        )

                persisted = {str(c.id) for c in ranked}
                dropped = previous_refs - persisted
                if dropped:
                    n = await self._repool_rows(conn, dropped)
                    logger.info(
                        "Batch %s refresh: %d previous candidate(s) did not "
                        "re-rank — returned %d pool row(s) to 'pooled' "
                        "(poindexter#1042)",
                        batch_row["id"], len(dropped), n,
                    )
        return BatchSnapshot(
            id=batch_row["id"],
            niche_id=batch_row["niche_id"],
            status=batch_row["status"],
            candidate_count=rank_in_batch,
            expires_at=batch_row["expires_at"],
        )

    @staticmethod
    async def _batch_pool_refs(conn: Any, batch_id: UUID) -> set[str]:
        """Pool-row ids referenced by a batch's candidates, both tables.

        External candidates carry the pool id in ``source_ref``; internal
        ones in ``primary_ref``. Carry-forward candidates keep the original
        pool id, so they are covered too. Only uuid-shaped refs are returned
        — a legacy ref that is a URL or a title prefix is not a pool row.
        """
        rows = await conn.fetch(
            """
            SELECT source_ref AS ref FROM topic_candidates WHERE batch_id = $1
            UNION
            SELECT primary_ref AS ref FROM internal_topic_candidates WHERE batch_id = $1
            """,
            batch_id,
        )
        return {str(r["ref"]) for r in rows if _looks_like_uuid(r["ref"])}

    @staticmethod
    async def _repool_rows(conn: Any, refs: set[str]) -> int:
        """Return still-'batched' pool rows to 'pooled' so a later sweep can
        read them again. Rows already claimed into a task by another path
        are not 'batched' (they are consumed), so the status guard keeps
        this idempotent. Returns the count actually flipped."""
        ids = [r for r in refs if _looks_like_uuid(r)]
        if not ids:
            return 0
        rows = await conn.fetch(
            "UPDATE topic_pool SET status = 'pooled', batched_at = NULL "
            "WHERE id = ANY($1::uuid[]) AND status = 'batched' RETURNING id",
            ids,
        )
        return len(rows)

    async def _notify_batch_ready(
        self, batch: BatchSnapshot, niche: Niche,
    ) -> None:
        """Tell the operator this new batch is waiting for review.

        The durable state already exists — ``_write_batch`` persists
        ``topic_batches.status='open'`` before this runs, and
        ``show_batch``/``rank_batch``/``resolve_batch``/``reject_batch``
        already operate on it. ``services.approval_service.pause_at_gate``
        doesn't apply here (it's ``pipeline_tasks``-specific); the actual
        gap was purely that nothing told the operator a batch was
        waiting. Routine, not critical (a batch expires and gets reaped
        rather than blocking anything), so this routes to Discord per
        ``feedback_telegram_vs_discord``.
        """
        logger.info("Topic batch ready for review: %s", batch.id)

        from poindexter.services.integrations.operator_notify import notify_operator

        await notify_operator(
            f"New topic batch ready for review — {niche.name} "
            f"({niche.slug}): {batch.candidate_count} candidates. "
            f"`poindexter topics show-batch --niche {niche.slug}`",
            critical=False,
            site_config=self._site_config,
        )

    # ------------------------------------------------------------------
    # Operator interactions (Task 7)
    # ------------------------------------------------------------------

    async def show_batch(self, *, batch_id: UUID) -> BatchView:
        """Return a unified, ranked view of the batch + all candidates.

        Merges rows from ``topic_candidates`` and
        ``internal_topic_candidates`` so the operator UI doesn't have to
        know which table a candidate lives in. Sorted by
        ``effective_score`` (= score × decay_factor) desc so freshly
        scored picks float to the top and decayed carry-forwards drift
        down naturally.
        """
        async with self._pool.acquire() as conn:
            batch = await conn.fetchrow(
                "SELECT * FROM topic_batches WHERE id = $1", batch_id,
            )
            if batch is None:
                raise ValueError(f"unknown batch_id: {batch_id}")
            ext_rows = await conn.fetch(
                "SELECT * FROM topic_candidates WHERE batch_id = $1", batch_id,
            )
            int_rows = await conn.fetch(
                "SELECT * FROM internal_topic_candidates WHERE batch_id = $1",
                batch_id,
            )

        cands: list[CandidateView] = []
        for r in ext_rows:
            score = float(r["score"])
            df = float(r["decay_factor"])
            cands.append(
                CandidateView(
                    id=str(r["id"]),
                    kind="external",
                    title=r["title"],
                    summary=r["summary"],
                    score=score,
                    decay_factor=df,
                    effective_score=score * df,
                    rank_in_batch=r["rank_in_batch"],
                    operator_rank=r["operator_rank"],
                    operator_edited_topic=r["operator_edited_topic"],
                    operator_edited_angle=r["operator_edited_angle"],
                    score_breakdown=_loads(r["score_breakdown"]) or {},
                    grounding_ref=_loads(r["grounding_ref"]),
                )
            )
        for r in int_rows:
            score = float(r["score"])
            df = float(r["decay_factor"])
            cands.append(
                CandidateView(
                    id=str(r["id"]),
                    kind="internal",
                    title=r["distilled_topic"],
                    summary=r["distilled_angle"],
                    score=score,
                    decay_factor=df,
                    effective_score=score * df,
                    rank_in_batch=r["rank_in_batch"],
                    operator_rank=r["operator_rank"],
                    operator_edited_topic=r["operator_edited_topic"],
                    operator_edited_angle=r["operator_edited_angle"],
                    score_breakdown=_loads(r["score_breakdown"]) or {},
                )
            )
        cands.sort(key=lambda c: -c.effective_score)
        return BatchView(
            id=batch["id"],
            niche_id=batch["niche_id"],
            status=batch["status"],
            picked_candidate_id=batch["picked_candidate_id"],
            candidates=cands,
        )

    async def rank_batch(
        self, *, batch_id: UUID, ordered_candidate_ids: list[str],
    ) -> None:
        """Set ``operator_rank`` on each candidate by its 1-based position
        in ``ordered_candidate_ids``.

        Tries ``topic_candidates`` first; if the UPDATE affected zero
        rows, falls back to ``internal_topic_candidates``. asyncpg
        returns the SQL command tag (e.g. ``"UPDATE 1"`` /
        ``"UPDATE 0"``) — we sniff the trailing digit to decide whether
        to fall through.

        Raises ``ValueError``, ranking nothing, when the batch is not open or
        an id is not one of its candidates.
        """
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                await self._require_open(conn, batch_id)
                for rank, cand_id in enumerate(ordered_candidate_ids, start=1):
                    updated = await conn.execute(
                        "UPDATE topic_candidates SET operator_rank = $1 "
                        "WHERE id = $2 AND batch_id = $3",
                        rank, cand_id, batch_id,
                    )
                    if updated == "UPDATE 0":
                        updated = await conn.execute(
                            "UPDATE internal_topic_candidates "
                            "SET operator_rank = $1 "
                            "WHERE id = $2 AND batch_id = $3",
                            rank, cand_id, batch_id,
                        )
                    if updated == "UPDATE 0":
                        raise ValueError(
                            f"candidate {cand_id} is not in batch {batch_id}; nothing was ranked"
                        )

    @staticmethod
    async def _require_open(conn: Any, batch_id: UUID) -> None:
        """Lock the batch row for this transaction; ``ValueError`` unless it is open."""
        status = await conn.fetchval(
            "SELECT status FROM topic_batches WHERE id = $1 FOR UPDATE", batch_id,
        )
        if status is None:
            raise ValueError(f"unknown batch_id: {batch_id}")
        if status != "open":
            raise ValueError(f"batch {batch_id} is already {status}")

    async def edit_winner(
        self,
        *,
        batch_id: UUID,
        topic: str | None = None,
        angle: str | None = None,
    ) -> None:
        """Edit the candidate currently ranked #1 by the operator.

        A field left as ``None`` keeps the edit it already has.

        Probes ``topic_candidates`` first; falls back to
        ``internal_topic_candidates`` if no rank-1 row is found there.
        Raises ``ValueError`` if neither table has a rank-1 candidate so
        callers can prompt for ranking before editing.
        """
        async with self._pool.acquire() as conn, conn.transaction():
            await self._require_open(conn, batch_id)
            rid = await conn.fetchval(
                "SELECT id FROM topic_candidates "
                "WHERE batch_id = $1 AND operator_rank = 1",
                batch_id,
            )
            tbl = "topic_candidates"
            if rid is None:
                rid = await conn.fetchval(
                    "SELECT id FROM internal_topic_candidates "
                    "WHERE batch_id = $1 AND operator_rank = 1",
                    batch_id,
                )
                tbl = "internal_topic_candidates"
            if rid is None:
                raise ValueError(
                    f"no rank-1 candidate in batch {batch_id}; rank first",
                )
            assert tbl in ("topic_candidates", "internal_topic_candidates")  # nosec B101  # safelist guard for the f-string below
            await conn.execute(
                f"UPDATE {tbl} "  # nosec B608  # tbl is safelisted via the assert above; values use $N params
                "SET operator_edited_topic = COALESCE($1, operator_edited_topic), "
                "operator_edited_angle = COALESCE($2, operator_edited_angle) "
                "WHERE id = $3",
                topic, angle, rid,
            )

    async def resolve_batch(self, *, batch_id: UUID) -> None:
        """Resolve the batch: hand the rank-1 candidate to the content
        pipeline, then mark the batch ``resolved`` + record provenance.

        Raises ``ValueError`` if no operator_rank=1 candidate exists, if the
        batch references a niche that no longer exists, or if the batch is not
        open: resolving one twice queued its article twice.
        """
        view = await self.show_batch(batch_id=batch_id)
        if view.status != "open":
            raise ValueError(f"batch {batch_id} is already {view.status}")
        winner = next(
            (c for c in view.candidates if c.operator_rank == 1), None,
        )
        if winner is None:
            raise ValueError("no operator_rank=1 candidate; rank first")
        niche = await self._niche_svc.get_by_id(view.niche_id)
        if niche is None:
            # Defensive: topic_batches.niche_id is ON DELETE CASCADE, so an
            # orphaned batch shouldn't occur in practice — but if the niche
            # row is somehow gone, _handoff_to_pipeline would AttributeError
            # on ``niche.slug`` mid-write. Fail loud with context per
            # feedback_no_silent_defaults instead of a cryptic NoneType crash.
            raise ValueError(
                f"resolve_batch: batch {batch_id} references unknown niche "
                f"{view.niche_id} — cannot hand off to pipeline"
            )
        # Pass batch_id explicitly so content_tasks.topic_batch_id
        # provenance points at the batch (not the candidate). The
        # candidate id can be reconstructed from picked_candidate_id +
        # picked_candidate_kind on the batch row itself.
        await self._handoff_to_pipeline(winner, niche, batch_id)
        async with self._pool.acquire() as conn:
            await conn.execute(
                """
                UPDATE topic_batches
                   SET status = 'resolved',
                       resolved_at = NOW(),
                       picked_candidate_id = $1,
                       picked_candidate_kind = $2
                 WHERE id = $3
                """,
                winner.id, winner.kind, batch_id,
            )
        logger.info(
            "Batch %s resolved (winner=%s kind=%s)",
            batch_id, winner.id, winner.kind,
        )

    async def reject_batch(
        self, *, batch_id: UUID, reason: str = "",
    ) -> None:
        """Reject the batch — flips status to ``expired`` and records
        ``resolved_at`` so the partial unique index frees up the
        one-open-batch-per-niche slot for the next sweep.

        Raises ``ValueError`` when the batch is not open. A resolved one has a
        task: expiring it would hand its pool rows out a second time."""
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                await self._require_open(conn, batch_id)
                await conn.execute(
                    "UPDATE topic_batches "
                    "SET status = 'expired', resolved_at = NOW() WHERE id = $1",
                    batch_id,
                )
                # poindexter#1042: an expired batch produced no task, so its
                # candidates' pool rows go back to 'pooled' — otherwise they
                # stay 'batched' forever and no sweep ever reads them again.
                # Covers the operator reject, the stale-batch reaper, and the
                # deploy-time expire-and-resweep both alike.
                refs = await self._batch_pool_refs(conn, batch_id)
                repooled = await self._repool_rows(conn, refs) if refs else 0
        logger.info(
            "Batch %s rejected (reason=%r); %d pool row(s) returned to 'pooled'",
            batch_id, reason, repooled,
        )

    async def list_open_batches(self) -> list[OpenBatch]:
        """Return every ``open`` batch across all niches, newest first.

        Each entry is a merged, effective-score-sorted candidate view (via
        :meth:`show_batch`) plus the resolved niche slug/name for display.
        Resolved/expired batches are excluded — the operator only drains
        what's still pending a decision.

        Powers the console topic-triage surface (``GET
        /api/topics/proposals``) and the ``topics_*`` MCP/CLI flow. A stuck
        *open* batch that never gets resolved is the recurring "content goes
        dark" failure class, so surfacing open batches where the operator can
        act on them is the whole point.
        """
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT id FROM topic_batches WHERE status = 'open' "
                "ORDER BY created_at DESC",
            )
        out: list[OpenBatch] = []
        for r in rows:
            view = await self.show_batch(batch_id=r["id"])
            niche = await self._niche_svc.get_by_id(view.niche_id)
            out.append(
                OpenBatch(
                    view=view,
                    niche_slug=niche.slug if niche else None,
                    niche_name=niche.name if niche else None,
                )
            )
        return out

    async def get_open_batch_id(self, niche_id: UUID) -> UUID | None:
        """Return the ``id`` of the current open batch for ``niche_id``, or ``None``.

        Used by the MCP ``topics_show_batch`` tool to avoid an inline SQL
        call in the adapter layer (transport-adapter contract #1344).
        """
        async with self._pool.acquire() as conn:
            bid = await conn.fetchval(
                "SELECT id FROM topic_batches WHERE niche_id = $1 AND status = 'open'",
                niche_id,
            )
        return bid

    async def _handoff_to_pipeline(
        self,
        winner: CandidateView,
        niche: Niche,
        batch_id: UUID,
    ) -> None:
        """Advance the winning candidate into the existing content
        pipeline by inserting directly into ``pipeline_tasks`` (the
        underlying table — see #188).

        Uses the operator-edited topic/angle when present, otherwise
        falls back to the candidate's title/summary.

        ``topic_batch_id`` carries the BATCH id (provenance pointer back
        to the batch the topic came from), NOT the candidate id — the
        plan body originally threaded ``winner.id`` here, which would
        have made provenance point at the candidate row that owns the
        topic and broken the FK to ``topic_batches``.

        The angle/summary lives in ``pipeline_versions.stage_data``
        under ``metadata.angle`` so the writer dispatcher can read it
        back via the ``content_tasks`` view's ``metadata`` projection.
        """
        from uuid import uuid4

        topic = winner.operator_edited_topic or winner.title
        angle = winner.operator_edited_angle or winner.summary or ""

        # Deterministic topic-sanity gate — the LAST seam before a batch
        # winner becomes a pipeline_tasks row (2026-06-30 incident: a
        # dots-only headline reached here and burned a full GPU run).
        # Judges the topic that actually ships (operator edit wins), and
        # raises BEFORE any DB write. topic_auto_resolve catches the typed
        # error and expires the batch; the operator resolve paths surface
        # it as a 400 / CLI error (edit the winner, then re-resolve).
        verdict = evaluate_topic_sanity(
            topic, min_alpha_words=resolve_min_alpha_words(self._site_config),
        )
        if not verdict.ok:
            emit_finding(
                source="topic_batch_service",
                kind="topic_sanity_rejected",
                title=(
                    f"Blocked contentless topic at batch handoff "
                    f"({verdict.reason})"
                ),
                body=(
                    f"Batch {batch_id} (niche {niche.slug}) winner candidate "
                    f"{winner.id} ({winner.kind}) failed the topic-sanity "
                    f"gate: {verdict.detail}\n\nTopic: {topic!r}"
                ),
                severity="warn",
                dedup_key=f"topic-sanity-handoff:{batch_id}",
                extra={
                    "stage": "batch_handoff",
                    "batch_id": str(batch_id),
                    "niche_slug": niche.slug,
                    "candidate_id": str(winner.id),
                    "candidate_kind": winner.kind,
                    "reason": verdict.reason,
                    "alpha_word_count": verdict.alpha_word_count,
                    "topic": (topic or "")[:200],
                },
            )
            raise TopicSanityError(topic, verdict)

        # Recent-coverage gate — the last dedup seam before a winner becomes
        # a pipeline_tasks row (incident 2026-07-23: "Ditching Grafana for
        # Native Telemetry" auto-resolved into a full generation although
        # "The Shift to Native Telemetry" had published 8 days earlier; the
        # operator was the one who caught it). Judges the composite that
        # actually ships (operator edits win) against recently published
        # posts + in-flight tasks, so it also protects batches that were
        # swept BEFORE a similar post published. Raises before any DB write;
        # topic_auto_resolve catches the typed error and expires the batch
        # (self-heal), operator resolve paths surface it as a 400 / CLI
        # error. Fail-open on infra errors inside the checker — only a real
        # match blocks.
        from poindexter.services.topic_recent_coverage import (
            RecentCoverageError,
            assert_no_recent_coverage,
            compose_text,
        )

        try:
            await assert_no_recent_coverage(
                compose_text(topic, angle),
                topic=topic,
                pool=self._pool,
                site_config=self._site_config,
                niche_slug=niche.slug,
            )
        except RecentCoverageError as dup_err:
            emit_finding(
                source="topic_batch_service",
                kind="topic_duplicate_rejected",
                title=(
                    f"Blocked near-duplicate topic at batch handoff "
                    f"(niche {niche.slug})"
                ),
                body=(
                    f"Batch {batch_id} winner candidate {winner.id} "
                    f"({winner.kind}) near-duplicates recent coverage:\n\n"
                    f"- topic: {topic!r}\n"
                    f"- matches: {dup_err.match.title!r} "
                    f"({dup_err.match.kind}, cosine "
                    f"{dup_err.match.similarity:.3f})"
                ),
                severity="warn",
                dedup_key=f"topic-duplicate-handoff:{batch_id}",
                extra={
                    "stage": "batch_handoff",
                    "batch_id": str(batch_id),
                    "niche_slug": niche.slug,
                    "candidate_id": str(winner.id),
                    "candidate_kind": winner.kind,
                    "topic": (topic or "")[:200],
                    "match": dup_err.match.as_dict(),
                },
            )
            raise

        task_id = str(uuid4())

        # task_id and task_type are NOT NULL on pipeline_tasks. The
        # legacy code path supplied task_type='blog_post'; preserve that.
        # `content_type` is a view-only computed column (= task_type),
        # so we don't write it directly — readers get it back via the
        # content_tasks view.
        stage_data = {
            "metadata": {
                "angle": angle,
                "summary": winner.summary,
                # The candidate's summary ALSO under the key the writer reads.
                #
                # ``writer_core._extract_caller_research`` looks for exactly
                # ``research_context`` — it does not fall back to ``summary``
                # or ``angle``. Without this key the writer gets no grounding
                # corpus at all, and ``qa.numeric_fidelity`` has nothing to
                # check the finished draft against.
                #
                # That is not hypothetical. The first benchmark-grounded post
                # (task e043649f, 2026-09-02) carried a 673-char measured fact
                # block all the way into ``topic_candidates.summary`` and then
                # lost it here — so the writer invented every throughput figure
                # (34-36 / 47-50 / 48 / 24-26 tok/s against real values of
                # decode 124.6 and delivered 99.2 over 83 calls) and the post
                # reached ``awaiting_approval`` at quality_score 98.
                #
                # The seam is the one the seed_url path documents: "that's how
                # we get it in front of the LLM without adding new pipeline
                # wiring". The auto path (``create_blog_post_task``) sets it
                # from the claimed pool row; the BATCH path is the one that
                # actually runs for pooled topics, and it never did.
                # Use `angle`, NOT `winner.summary` — they differ the moment an
                # operator uses `topics edit-winner`. The writer prompt gets
                # `angle` (operator edit wins), so grounding it on the stale
                # original summary would hand the writer corrected framing and
                # uncorrected facts.
                "research_context": angle,
                "source": "topic_batch",
                # discovered_by mirrors source — write-only provenance now.
                # The deleted task_executor's off-brand gate used to exempt
                # a tuple of discovered_by values (url_seed, url_list,
                # operator_telegram, operator_cli, topic_batch); no code
                # reads the field today (verified 2026-08-24), but the
                # stamp keeps operator-resolved batches attributable.
                # Historically, without this field set such a batch would
                # hit the keyword whitelist and get rejected even though
                # the operator vetted the topic via rank-batch + resolve-
                # batch. See Glad-Labs/poindexter#351.
                "discovered_by": "topic_batch",
                "niche_slug": niche.slug,
                # The internal match that justified a grounded external topic
                # (poindexter#822). Data-only: a follow-up wires the writer
                # prompt to open on it. None for internal / ungrounded winners.
                "internal_grounding": winner.grounding_ref,
            }
        }
        # Resolve template_slug per the shared policy: niche
        # default → app_settings default → fail loud. Per-niche
        # default is preferred (the structured DB seam) per
        # feedback_filter_on_seams_not_slugs. The legacy bug was
        # that this INSERT omitted template_slug entirely, leaving
        # it NULL → content_router_service fails the task per
        # feedback_no_silent_defaults (jank-audit finding #3).
        from poindexter.services.template_slug_resolver import resolve_template_slug
        template_slug = await resolve_template_slug(
            self._pool, niche_slug=niche.slug,
        )
        # Vary post length via the shared weighted picker (#542) instead of
        # letting the row fall to the ``target_length`` column default
        # (1500). The auto-queue used to omit this column entirely, so every
        # niche post landed on 1500 and the DB-configurable
        # ``topic_discovery_length_distribution`` had no effect — the
        # length-uniformity bug. An explicit picked value flows on to the
        # writer via ``flows/content_generation`` → ``two_pass_writer``.
        target_length = pick_target_length(self._site_config)
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute(
                    """
                    INSERT INTO pipeline_tasks
                      (task_id, task_type, topic, status, stage,
                       niche_slug, topic_batch_id, template_slug,
                       target_length)
                    VALUES ($1, 'blog_post', $2, 'pending', 'pending',
                            $3, $4, $5, $6)
                    """,
                    task_id, topic, niche.slug,
                    batch_id, template_slug, target_length,
                )
                await conn.execute(
                    """
                    INSERT INTO pipeline_versions
                      (task_id, version, title, stage_data, created_at)
                    VALUES ($1, 1, $2, $3::jsonb, NOW())
                    ON CONFLICT (task_id, version) DO NOTHING
                    """,
                    task_id, topic, json.dumps(stage_data, default=str),
                )


def _json(obj: Any) -> str:
    return json.dumps(obj, default=str)


def _loads(value: Any) -> dict[str, float] | None:
    """Coerce a JSONB column value into a plain dict.

    asyncpg returns JSONB as already-decoded dicts in most setups, but
    falls back to raw strings if the codec isn't registered. Handle
    both shapes so ``show_batch`` doesn't depend on connection-level
    codec config.
    """
    if value is None:
        return None
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            return json.loads(value)
        except (ValueError, TypeError):
            return None
    return None
