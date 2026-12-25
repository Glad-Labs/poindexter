"""qa.aggregate — combine the qa.* rail reviews into the QA gate decision.

Atom-cutover #355. Reads the ``qa_rail_reviews`` channel, applies the
DB-configurable weighted-score + non-advisory-veto + threshold aggregation
(_qa_rail_common.aggregate_rail_reviews), and acts as the QA-decision point
the cross_model_qa stage used to be:

- APPROVE: emit qa_final_score / qa_final_verdict, promote
  quality_score = the real judge-rail score (falling back to the early
  pattern-based estimate only when no rail produced a review at all) and
  populate qa_reviews (read by finalize_task for the approval-UI feedback).
  Prior to glad-labs-stack#2129 this promoted max(early, qa) — a cheap
  pre-QA heuristic (SEO/engagement/accuracy pattern-matching) could outrank
  what the real critics/DeepEval/etc. actually concluded, so the
  operator-visible number and the auto-publish gate sometimes saw an
  inflated score the judges never approved.
- REJECT: do the same DB writes the legacy stage did (via _qa_persist) —
  status=rejected + rejected-draft + model_performance + gate_history —
  then set _halt so build_graph_from_spec's halt-aware router short-circuits
  the graph (skipping the rest of the pipeline), mirroring the legacy
  continue_workflow=False.
"""

from __future__ import annotations

import logging
from typing import Any

from poindexter.modules.content.atoms._pool import resolve_pool
from poindexter.modules.content.atoms._qa_rail_common import (
    GateStatesUnavailable,
    aggregate_rail_reviews,
    is_rescuable_reject,
    missing_required_gates,
    rerun_missing_rails,
    resolve_gate_states,
)
from poindexter.plugins.atom import AtomMeta, FieldSpec
from poindexter.services.audit_event_schemas import validate_event_details
from poindexter.utils.findings import emit_finding

logger = logging.getLogger(__name__)

ATOM_META = AtomMeta(
    name="qa.aggregate",
    type="atom",
    version="2.0.0",
    description="Combine qa.* rail reviews into the QA gate decision (+ reject persistence).",
    inputs=(FieldSpec(name="qa_rail_reviews", type="list[dict]", description="per-rail reviews"),),
    outputs=(
        FieldSpec(name="qa_final_score", type="float", description="weighted QA score"),
        FieldSpec(name="qa_final_verdict", type="str", description="approve|reject"),
        FieldSpec(name="quality_score", type="float", description="promoted real judge-rail score (early estimate only if no rail reviewed)"),
        FieldSpec(name="qa_reviews", type="list[dict]", description="reviews for the approval UI"),
    ),
    requires=("qa_rail_reviews",),
    produces=("qa_final_score", "qa_final_verdict", "quality_score", "qa_reviews"),
    capability_tier=None,
    cost_class="free",
    idempotent=False,
    side_effects=("writes pipeline_tasks/pipeline_versions/pipeline_gate_history on reject",),
    parallelizable=False,
)


def _weight(config: Any, key: str, default: float) -> float:
    if config is None:
        return default
    try:
        return float(config.get(key, default))
    except (TypeError, ValueError):
        return default


def _max_attempts(config: Any, default: int = 2) -> int:
    """Read qa_rewrite_max_attempts (clamped to [0,3]). 0 disables the rescue
    cycle; None-tolerant for the no-platform path (returns the default). The
    default is 2 (write -> qa -> revise -> qa -> revise) — matches the seeded
    app_settings default; operators tune via qa_rewrite_max_attempts."""
    if config is None:
        return default
    try:
        raw = int(float(config.get("qa_rewrite_max_attempts", default)))
    except (TypeError, ValueError):
        return default
    return max(0, min(3, raw))


async def run(state: dict[str, Any]) -> dict[str, Any]:
    # Seam 1 Wave 3e (#667): QA-weight config reads go through the capability
    # handle. ``platform`` is already threaded into atom state (Wave 3c, used
    # for audit below); None-tolerant — a missing handle falls the weights back
    # to their defaults, exactly as the prior ``site_config``-None seam did.
    _platform = state.get("platform")
    config = _platform.config if _platform is not None else None
    reviews = state.get("qa_rail_reviews") or []
    threshold = _weight(config, "qa_final_score_threshold", 70.0)
    # #661: qa.programmatic sets this flag when its ONLY critical was a
    # known_wrong_fact (the stale-regex false-positive on a real post-cutoff
    # product). When set, an approved web_factcheck review suppresses the
    # validator veto — restoring the legacy review() rescue so legit
    # post-cutoff content stops getting hard-rejected with no web second
    # opinion. This PREVENTS a wrong reject; it never introduces a new one.
    known_wrong_fact_only = bool(state.get("qa_known_wrong_fact_only"))
    validator_weight = _weight(config, "qa_validator_weight", 0.4)
    critic_weight = _weight(config, "qa_critic_weight", 0.6)
    gate_weight = _weight(config, "qa_gate_weight", 0.3)

    def _aggregate(revs: list[dict[str, Any]]) -> dict[str, Any]:
        return aggregate_rail_reviews(
            revs,
            validator_weight=validator_weight,
            critic_weight=critic_weight,
            gate_weight=gate_weight,
            threshold=threshold,
            known_wrong_fact_only=known_wrong_fact_only,
        )

    result = _aggregate(reviews)
    final_score = result["qa_final_score"]
    approved = bool(result["approved"])

    # Vacuous-pass guard (poindexter#680): a required rail that emits NO review
    # still passes silently because aggregate_rail_reviews sees nothing to veto.
    # Load gate states and fail closed when any required-to-pass rail is absent.
    late_reviews: list[dict[str, Any]] = []
    pool = resolve_pool(state, atom="qa.aggregate")
    site_config = state.get("site_config")
    settings_service = state.get("settings_service")
    if pool is not None and site_config is not None and approved:
        try:
            from poindexter.modules.content.multi_model_qa import MultiModelQA
            _qa = MultiModelQA(
                pool=pool, settings_service=settings_service,
                site_config=site_config, platform=state.get("platform"),
            )
            gate_states = await resolve_gate_states(_qa)
            # Alias-aware presence check (reviewer name != gate name for the
            # critic etc.) — see missing_required_gates. The prior raw
            # ``gate_name not in {r["reviewer"]}`` test rejected EVERY passing
            # post because the required ``llm_critic`` gate is emitted as
            # ``ollama_critic``.
            missing_required = missing_required_gates(reviews, gate_states)
            if missing_required:
                # Availability is not a content verdict (poindexter#1012). At
                # this point the draft passed on everything any rail actually
                # SAID (approved ⇒ zero vetoes, score ≥ threshold) — the only
                # problem is absence. Re-invoke just the absent rail(s) once
                # against the unchanged content before going terminal: 16 of
                # 19 terminal rejects in 2026-08-01→08-14 were availability
                # artifacts (83–98 scores, no vetoes, one rail absent), each
                # burning a full pipeline re-run and polluting the
                # approval-rate signal the auto-publish ramp reads. The retry
                # recovers the rail's VERDICT — a late review may veto.
                late = await rerun_missing_rails(
                    _qa, gate_states, state, missing_required,
                )
                if late:
                    reviews = list(reviews) + late
                    late_reviews = late
                    result = _aggregate(reviews)
                    final_score = result["qa_final_score"]
                    approved = bool(result["approved"])
                    missing_required = missing_required_gates(
                        reviews, gate_states,
                    )
            if missing_required:
                logger.warning(
                    "[qa.aggregate] required rail(s) produced no review — "
                    "failing closed: %s (task=%s)",
                    missing_required, str(state.get("task_id") or "?")[:8],
                )
                # Fail-closed stands — but as a DISTINGUISHABLE infra-reject
                # (poindexter#1012 part 3), so the QA Rails board can separate
                # availability artifacts from content verdicts instead of
                # both polluting the approval-rate signal.
                emit_finding(
                    source="qa.aggregate",
                    kind="qa_required_rail_unavailable",
                    severity="warning",
                    title=(
                        "required QA rail(s) unavailable after retry: "
                        + ", ".join(missing_required)
                    ),
                    body=(
                        f"Task {str(state.get('task_id') or '?')[:8]} was "
                        f"rejected because required rail(s) "
                        f"{missing_required} produced no review even after "
                        "an aggregate-level re-invoke. This is an "
                        "infrastructure reject, not a content verdict — the "
                        "draft had zero vetoes at score "
                        f"{float(final_score):.1f}. Check Ollama load/VRAM "
                        "contention and qa_gate_timeout_seconds."
                    ),
                    dedup_key=(
                        "qa_required_rail_unavailable:"
                        + str(state.get("task_id") or "?")
                    ),
                    extra={
                        "task_id": str(state.get("task_id") or ""),
                        "missing": list(missing_required),
                        "final_score": float(final_score),
                    },
                )
                approved = False
                result = {
                    **result,
                    "approved": False,
                    "qa_final_verdict": "reject",
                    "vetoed_by": result.get("vetoed_by", []) + [
                        f"missing_required:{g}" for g in missing_required
                    ],
                }
        except GateStatesUnavailable:
            # A live pool that can't read qa_gates means the guard CAN'T
            # verify required rails were present — and the same failed read
            # would have mislabeled advisory rails upstream. Fail the node
            # loudly (retryable infra halt) rather than approve unverified
            # (feedback_no_silent_defaults).
            raise
        except Exception as _guard_err:  # noqa: BLE001
            logger.warning(
                "[qa.aggregate] vacuous-pass guard skipped: %s", _guard_err,
            )
    if result.get("known_wrong_fact_rescued"):
        logger.info(
            "[qa.aggregate] web fact-check rescued a known_wrong_fact-only "
            "validator rejection (task=%s) — the stale regex flagged a real "
            "post-cutoff product the web confirmed (#661)",
            str(state.get("task_id") or "?")[:8],
        )

    # Early pattern-based estimate (stage.quality_evaluation, runs before any
    # qa.* rail). Used ONLY as a fallback below when no rail reviewed the
    # content at all — otherwise the real judge-rail score is authoritative
    # (glad-labs-stack#2129: a heuristic must never outrank real QA signal).
    early = 0.0
    try:
        early = float(state.get("quality_score") or 0.0)
    except (TypeError, ValueError):
        early = 0.0

    # --- Keep-best regression guard: running best across the rescue cycle -----
    # A rescue revision can make the draft WORSE (observed: a revision amplified
    # placeholders and dropped the score 52 -> 35). Track the best-scoring body +
    # its aggregate score seen so far in two durable last-value channels
    # (qa_best_content / qa_best_score). On a rescuable-reject DEFER we carry the
    # running best forward; on a terminal REJECT we restore the best body if the
    # final revision regressed below an earlier draft, so the human reviewer +
    # learning signal keep the least-bad draft. On APPROVE we never restore — the
    # revision cleared the gate the pre-rescue drafts failed, so a vetoed
    # pre-rescue draft with a higher *weighted* score must never be kept.
    current_content = str(state.get("content") or "")
    prev_best_score = state.get("qa_best_score")
    prev_best_content = state.get("qa_best_content")
    if prev_best_score is None or float(final_score) >= float(prev_best_score):
        best_content, best_score = current_content, float(final_score)
    else:
        best_content, best_score = str(prev_best_content or ""), float(prev_best_score)

    # --- QA rescue cycle dispatch (deferred reject) ---------------------------
    # A rescuable reject (soft critic veto, or below-threshold score with no
    # hard veto — never fabrication/gate/missing_required) gets up to
    # qa_rewrite_max_attempts revision passes before it is persisted. Defer to
    # qa.rewrite via _goto while the durable attempt counter is under budget. The
    # branch router
    # (build_graph_from_spec._branch_router) routes _goto=="qa_rewrite" to the
    # rewrite node; qa.rewrite increments qa_rewrite_attempts and resets the
    # review channel, then the loop edge re-runs the QA block.
    attempts = int(state.get("qa_rewrite_attempts") or 0)
    max_attempts = _max_attempts(config)
    # Self-heal-before-paging switch (qa_flag_instead_of_reject): when on, a
    # terminal non-approvable draft is flagged + ridden to awaiting_approval
    # rather than discarded, AND the regen pass is broadened to cover any
    # text-fixable veto (broaden=True) so the garbage-collector reruns it first.
    flag_instead = str(
        config.get("qa_flag_instead_of_reject", "false") if config else "false"
    ).strip().lower() in ("true", "1", "yes", "on")
    if (
        not approved
        and attempts < max_attempts
        and is_rescuable_reject(
            reviews, result.get("vetoed_by", []),
            final_score=float(final_score), threshold=float(threshold),
            broaden=flag_instead,
            # #986: a draft the #984 detector reads as truncated is never
            # rescued — the severed tail is gone, so a revision can only
            # invent an ending. Under broaden=True a programmatic
            # truncated_content veto would otherwise be rescue-eligible.
            content=str(state.get("content") or "") or None,
        )
    ):
        _platform = state.get("platform")
        if _platform is not None:
            try:
                _platform.audit.write_bg(
                    "qa_rescue_scheduled",
                    source="qa.aggregate",
                    details={
                        "final_score": round(float(final_score), 2),
                        "threshold": float(threshold),
                        "attempt": attempts + 1,
                        "max_attempts": max_attempts,
                        "vetoed_by": list(result.get("vetoed_by", [])),
                    },
                    task_id=(str(state.get("task_id")) or None) if state.get("task_id") else None,
                    severity="info",
                )
            except Exception as exc:  # noqa: BLE001
                # silent-ok: a telemetry audit write must never break the QA gate
                logger.debug("[qa.aggregate] qa_rescue_scheduled audit skipped: %s", exc)
        # Deferred passes emit qa_pass_completed too (marked non-terminal) so
        # rescue passes are visible in audit_log — without this, a rescued run
        # showed a single terminal event and rewrite conversions were
        # indistinguishable from clean passes (2026-07-03 audit). Dashboards
        # that count DECISIONS filter on details->>'terminal'.
        _emit_qa_pass_event(
            state, approved=False, final_score=float(final_score),
            threshold=float(threshold), reviews=reviews,
            terminal=False, rewrite_attempts=attempts,
            extra={"rescue_deferred": True, "rescue_attempt": attempts + 1},
            # info, not warning: this reject is being rescued, not persisted —
            # the terminal pass carries the loud severity if it stands.
            severity="info",
            all_rail_score=result.get("qa_all_rail_score"),
        )
        # The rails ran on this pass too. Counted here because the terminal
        # block below never sees it: qa.rewrite clears the review channel, so
        # a rejection that got rewritten was missing from every gate's total.
        await _bump_gate_counters(state, reviews)
        # Defer: route to qa.rewrite. NO persist, NO _halt. Omit qa_reviews —
        # its operator.add reducer would concat stale+fresh on the terminal
        # pass; the terminal pass populates it once. Pass the counter through
        # unchanged (qa.rewrite bumps it).
        return {
            "qa_final_score": final_score,
            "qa_final_verdict": result["qa_final_verdict"],
            "qa_rewrite_attempts": attempts,
            "vetoed_by": result.get("vetoed_by", []),
            # Keep-best: carry the running best body+score forward so a later
            # terminal reject can restore it if every revision regressed.
            "qa_best_content": best_content,
            "qa_best_score": best_score,
            "_goto": "qa_rewrite",
            # A late-recovered review that soft-vetoed routes here; keep it on
            # the durable channel like the terminal path does (#1012).
            **({"qa_rail_reviews": late_reviews} if late_reviews else {}),
        }
    # --- end rescue dispatch --------------------------------------------------

    # Keep-best (terminal): on a REJECT, fall back to the higher-scoring earlier
    # draft when the final rescue revision regressed below it. No-op on approve
    # (the approved revision always wins) and on a first-pass reject with no
    # prior stash (best_score == final_score), so non-rescued paths are unchanged.
    kept_content = current_content
    kept_score = float(final_score)
    kept_best_applied = False
    if not approved and best_content and best_score > float(final_score):
        kept_content = best_content
        kept_score = best_score
        kept_best_applied = True
        logger.info(
            "[qa.aggregate] keep-best: final rescue revision (%.2f) scored below "
            "an earlier draft (%.2f) for task=%s — retaining the higher-scoring body",
            float(final_score), best_score, str(state.get("task_id") or "?")[:8],
        )

    # The real judge-rail score is authoritative whenever any rail reviewed
    # the content — a cheap pre-QA heuristic must never outrank what the
    # actual critics/DeepEval/etc. concluded (glad-labs-stack#2129). Fall
    # back to the early estimate only in the degenerate case of an
    # architect-composed graph_def with zero qa.* nodes (empty `reviews`).
    promoted = kept_score if reviews else early

    out: dict[str, Any] = {
        "qa_final_score": kept_score,
        "qa_final_verdict": result["qa_final_verdict"],
        "quality_score": promoted,
        # qa_reviews uses an operator.add reducer; it's empty before this node
        # in canonical_blog (rails write qa_rail_reviews), so this populates it
        # for finalize_task's qa_feedback.
        "qa_reviews": list(reviews),
        # Pass the rescue counter through unchanged (qa.rewrite owns the bump).
        # Was hardcoded 0; that reset the durable counter mid-cycle.
        "qa_rewrite_attempts": attempts,
        # Clear any rescue routing on the terminal (approve / hard-reject) pass
        # so the branch router continues to seo_all_metadata (or halts on
        # reject — _halt is checked first in _branch_router).
        "_goto": "",
        # Surface veto reasons for callers and tests; empty list on approve.
        "vetoed_by": result.get("vetoed_by", []),
        # Late reviews recovered by the aggregate-level re-invoke
        # (poindexter#1012) append onto the durable rail channel (operator.add
        # reducer) so persistence and the QA Rails board see them.
        **({"qa_rail_reviews": late_reviews} if late_reviews else {}),
        # Informational visibility (#2125): an all-rail score (advisory rails
        # included) + per-rail breakdown so the operator can see what EVERY
        # rail scored/said, not just the gated subset. Neither gates.
        "qa_all_rail_score": result.get("qa_all_rail_score"),
        "qa_rail_breakdown": result.get("rail_breakdown", []),
    }
    # Only override the body channel when keep-best actually restored an earlier
    # draft — leaves the approve / normal-reject state byte-identical to before.
    if kept_best_applied:
        out["content"] = kept_content

    if not approved and flag_instead:
        # Self-heal before paging: do NOT discard. Flag the draft and ride the
        # existing default forward edge (qa_aggregate -> seo_all_metadata -> ...
        # -> persist_task) to awaiting_approval. compile_meta formats the
        # qa_feedback from qa_reviews (already in `out`) and persist_task writes
        # it; evaluate_auto_publish refuses to auto-publish a flagged post.
        # rejected_final stays an operator-only state.
        out["qa_flagged"] = True
        _platform = state.get("platform")
        if _platform is not None:
            try:
                _platform.audit.write_bg(
                    "qa_flagged_surfaced",
                    source="qa.aggregate",
                    details={
                        "final_score": round(float(kept_score), 2),
                        "threshold": float(threshold),
                        "vetoed_by": list(result.get("vetoed_by", [])),
                        "attempts": attempts,
                    },
                    task_id=(str(state.get("task_id")) or None) if state.get("task_id") else None,
                    severity="warning",
                )
            except Exception as exc:  # noqa: BLE001 — telemetry must not break the gate
                # Visible, not silent: a failed audit write means the operator's
                # flag-rate dashboard (audit_log event_type='qa_flagged_surfaced')
                # under-counts, so warn rather than swallow at debug. The gate
                # still flags-and-continues regardless.
                logger.warning(
                    "[qa.aggregate] qa_flagged_surfaced audit write failed "
                    "(flag-rate telemetry will under-count): %s", exc,
                )
    elif not approved:
        from poindexter.modules.content.atoms._qa_persist import (
            build_qa_feedback,
            build_reject_reason,
            persist_qa_reject,
        )
        reason = build_reject_reason(reviews, result["vetoed_by"], kept_score)
        qa_feedback = build_qa_feedback(reviews, kept_score, approved=False)
        if kept_best_applied:
            # The body is an earlier draft but the per-rail breakdown is from the
            # final revision — note the swap so the operator record stays honest.
            qa_feedback = (
                f"[keep-best] Retained an earlier draft (score {kept_score:.0f}) "
                f"that outscored the final rescue revision (score "
                f"{float(final_score):.0f}); the per-rail breakdown below is from "
                f"the final revision.\n" + qa_feedback
            )
        reject_outcome = await persist_qa_reject(
            state.get("database_service"),
            task_id=str(state.get("task_id") or ""),
            reason=reason,
            final_score=kept_score,
            content=kept_content,
            title=str(state.get("title") or state.get("topic") or ""),
            qa_feedback=qa_feedback,
            models_used_by_phase=state.get("models_used_by_phase") or {},
        )
        out["_halt"] = True
        if reject_outcome == "kept_qa_approved":
            # Keep-best across runs (2026-07-03): the stored version is an
            # earlier QA-APPROVED draft — persist_qa_reject restored the task
            # to awaiting_approval instead of overwriting it. Still halt: the
            # rest of the graph would re-persist this run's worse draft.
            out["_halt_reason"] = (
                f"qa.aggregate: re-run rejected (score={kept_score}) but an "
                f"earlier QA-approved draft was kept — task restored to "
                f"awaiting_approval"
            )
            out["status"] = "awaiting_approval"
        else:
            out["_halt_reason"] = f"qa.aggregate: reject (score={kept_score}, {reason[:120]})"
            # Belt-and-suspenders: the DB write above is load-bearing (status is
            # not a PipelineState channel), but set it in state too in case a
            # caller reads final_state.
            out["status"] = "rejected"
    else:
        # Terminal APPROVE: make the decision durable NOW. content.persist_task
        # writes the finalized record ~7 nodes later, but the SEO/media block in
        # between is exactly where the overnight crashes hit — and a crash there
        # used to lose the approved draft to a from-scratch re-run (last-run-wins
        # incident 2026-07-03). Best-effort: the helper never raises.
        from poindexter.modules.content.atoms._qa_persist import (
            build_qa_feedback as _build_fb,
        )
        from poindexter.modules.content.atoms._qa_persist import (
            persist_qa_approved_snapshot,
        )
        try:
            await persist_qa_approved_snapshot(
                state.get("database_service"),
                task_id=str(state.get("task_id") or ""),
                title=str(state.get("title") or state.get("topic") or ""),
                content=kept_content,
                final_score=kept_score,
                qa_feedback=_build_fb(reviews, kept_score, approved=True),
                models_used_by_phase=state.get("models_used_by_phase") or {},
                featured_image_url=state.get("featured_image_url"),
            )
        except Exception as exc:  # noqa: BLE001 — durability garnish, never blocks approve
            logger.warning(
                "[qa.aggregate] approved-snapshot persist raised (approve "
                "proceeds without crash protection this run): %s", exc,
            )

    await _bump_gate_counters(state, reviews)

    # One audit row per QA pass with the full reviewer breakdown. The
    # legacy MultiModelQA.review() emitted this; #355 bypassed review() so
    # the row froze — darkening the /d/qa-rails dashboard (its panels query
    # audit_log WHERE event_type='qa_pass_completed' and project details)
    # AND removing the "N passes" denominator the QaRailFullySkipped alert
    # needs (poindexter#553). Re-emit it here. Best-effort — a telemetry
    # write must never break the pipeline. The terminal event carries the
    # rescue metadata (qa_rewrite_attempts / rescued) so rewrite conversions
    # are measurable in audit_log (2026-07-03).
    _emit_qa_pass_event(
        state, approved=approved, final_score=float(final_score),
        threshold=float(threshold), reviews=reviews,
        terminal=True, rewrite_attempts=attempts,
        severity="info" if approved else "warning",
        all_rail_score=result.get("qa_all_rail_score"),
    )

    return out


async def _bump_gate_counters(state: dict[str, Any], reviews: list[Any]) -> None:
    """Bump qa_gates total_runs / total_rejections for every rail that reviewed.

    Called on every qa.aggregate pass: approve, reject, and a reject deferred
    to qa.rewrite. The legacy cross_model_qa stage did this via
    MultiModelQA.review(); #355 routed QA through the qa.* atoms, which bypass
    review(), so the counters froze at 0 and the dashboard showed every gate as
    last_run_at=NEVER (poindexter#553). Best-effort — a telemetry write must
    never break the pipeline.
    """
    pool = resolve_pool(state, atom="qa.aggregate")
    if pool is None:
        return
    try:
        from poindexter.services.qa_gates_db_writer import record_chain_run
        await record_chain_run(pool, reviews)
    except Exception as exc:  # noqa: BLE001
        # WARNING, not debug: a silent failure here shows as last_run_at=NEVER,
        # which is indistinguishable from "QA never ran".
        logger.warning(
            "[qa.aggregate] qa_gates counter update FAILED (%s: %s) — "
            "gate run/rejection counters are not advancing, so the "
            "operator dashboard will drift toward last_run_at=NEVER.",
            type(exc).__name__, exc,
        )


def _emit_qa_pass_event(
    state: dict[str, Any],
    *,
    approved: bool,
    final_score: float,
    threshold: float,
    reviews: list[dict[str, Any]],
    terminal: bool,
    rewrite_attempts: int,
    severity: str,
    extra: dict[str, Any] | None = None,
    all_rail_score: float | None = None,
) -> None:
    """Emit one ``qa_pass_completed`` audit row for a QA pass (terminal
    decision OR a deferred rescue pass). Best-effort — never raises.

    Seam 1 Wave 3c (#667) — audit through the capability handle. The handle's
    write_bg preserves the fire-and-forget + #303 loud-on-reject
    (severity='warning') behavior the raw audit_log_bg call had.

    ``terminal`` distinguishes the gate DECISION (approve / hard-reject /
    flag) from a rescue-deferred pass; decision-counting dashboard panels
    filter ``details->>'terminal'``.
    """
    try:
        _platform = state.get("platform")
        if _platform is None:
            return
        details: dict[str, Any] = {
            "approved": approved,
            "final_score": round(float(final_score), 2),
            "approval_threshold": float(threshold),
            "reviewer_count": len(reviews),
            "terminal": terminal,
            "qa_rewrite_attempts": int(rewrite_attempts),
            "rescued": bool(rewrite_attempts > 0),
            "reviews": [
                {
                    "reviewer": r.get("reviewer"),
                    "provider": r.get("provider"),
                    "approved": bool(r.get("approved")),
                    "score": round(float(r.get("score") or 0.0), 2),
                    "advisory": bool(r.get("advisory")),
                    # Ran with nothing to judge: its 0 is not a score.
                    "not_applicable": bool(r.get("not_applicable")),
                    # First 200 chars for debugging; full text in logs.
                    "feedback_preview": (str(r.get("feedback") or ""))[:200],
                    # Only the validator names rules; the Pipeline board charts them.
                    **({"rules_fired": r["rules_fired"]} if r.get("rules_fired") else {}),
                }
                for r in reviews
            ],
        }
        # Informational visibility (#2125). ``final_score`` counts only the
        # rails that can gate; ``qa_all_rail_score`` counts every rail. The GAP
        # is the operator-facing signal — it is the size of what the gate is
        # choosing not to hear, and it is why a post can ship at Q:94 carrying
        # a content_originality of 17.6. #2136 computed this number but left it
        # in pipeline state, so it never reached audit_log and no dashboard
        # could read it; persisting it here is what makes the gap visible.
        # Never compare it to approval_threshold — it does not gate.
        if all_rail_score is not None:
            details["qa_all_rail_score"] = round(float(all_rail_score), 2)
        details["advisory_rail_count"] = sum(
            1 for r in reviews if r.get("advisory")
        )
        details["gating_rail_count"] = sum(
            1 for r in reviews if not r.get("advisory")
        )
        if extra:
            details.update(extra)
        _platform.audit.write_bg(
            "qa_pass_completed",
            source="qa.aggregate",
            details=validate_event_details("qa_pass_completed", details),
            task_id=(str(state.get("task_id")) or None) if state.get("task_id") else None,
            severity=severity,
        )
    except Exception as exc:  # noqa: BLE001
        # WARNING, not emit_finding: findings are themselves audit_log writes
        # (emit_finding -> audit_log_bg -> audit_log), so a finding can never
        # report that an audit_log write failed. Loki carries WARNING even when
        # the DB is the thing that broke.
        #
        # This row is the ONLY source for the QA Rails dashboard (/d/qa-rails):
        # per-reviewer pass-rate, score distribution, latest passes. Losing it
        # silently blanks those panels, and a blank panel reads as "no runs
        # happened" rather than "the writes are failing".
        logger.warning(
            "[qa.aggregate] qa_pass_completed audit write FAILED (%s: %s) — "
            "this QA pass is missing from the QA Rails dashboard.",
            type(exc).__name__, exc,
        )


__all__ = ["ATOM_META", "run"]
