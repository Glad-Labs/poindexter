"""Writer self-review pass — catch cross-section contradictions before QA.

Lifted from content_router_service.py during Phase E2 (issue #170's
prevention layer). A review call asks the model to check its own draft for
internal contradictions; if any are found, a follow-up call asks the model
for the sentences to change, and ``services/draft_edits.py`` applies them.

Both calls reuse the writer via ``writer_self_review_model`` and route
through :func:`services.llm_providers.dispatcher.dispatch_complete` when a
``pool`` is available (same 404 class as glad-labs-stack#2199) — so a cloud
model (e.g. ``anthropic/claude-sonnet-5``) reaches LiteLLM/Anthropic
(cost-tracked + cost_guard-gated) instead of being POSTed to local Ollama,
which 404s on a cloud model name. With no pool (tests / bootstrap) the local
``ollama_native`` provider is called directly — local-only by design.

Gated by app_settings ``enable_writer_self_review`` (default ``false``).
When disabled, returns ``(draft, {"enabled": False, ...})`` unchanged.

On the graph this runs as TWO atoms — ``content.detect_contradictions`` then
``content.revise_contradictions`` — which delegate to the two halves below.
``self_review_and_revise`` composes them for non-graph callers. The old
``WriterSelfReviewStage`` (one node, both calls) was deleted 2026-08-28.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from poindexter.services.integrations.operator_notify import notify_operator
from poindexter.services.site_config import SiteConfig

logger = logging.getLogger(__name__)


def _resolve_prompt(key: str, **kwargs: Any) -> str:
    """A self-review prompt from the SKILL.md pack (a Langfuse override wins when
    ``langfuse_prompt_overrides_enabled``). A missing key raises: prompts live only in the SKILL.md packs (no in-code copy since 2026-10-09).
    """
    from poindexter.services.prompt_manager import get_prompt_manager

    return get_prompt_manager().get_prompt(key, **kwargs)


_FINDING_RE = re.compile(r"^\s*\d+[.)]\s+(?=.*\b(?:conflicts?\s+with|contradicts?|inconsistent\s+with)\b)", re.I)
_LIST_ITEM_RE = re.compile(r"^\s*(?:\d+[.)]|[-*#])\s+")


def _extract_findings(review_text: str) -> list[str]:
    """The contradictions a detect reply actually reports, one string each.

    A thinking detector sometimes returns its deliberation instead of the
    list: 26-31k characters whose numbered lines are "1. **Analyze User
    Input:**". Counting numbered lines read those as findings and handed the
    reviser the whole transcript (2026-10-14, 10-19, 10-27), so a line counts
    only when it names a conflict. An unindented line below a finding belongs
    to it until a blank line or the next list item.
    """
    findings: list[str] = []
    open_item = False
    for line in review_text.splitlines():
        if _FINDING_RE.match(line):
            findings.append(line.strip())
            open_item = True
        elif not line.strip() or _LIST_ITEM_RE.match(line):
            open_item = False
        elif open_item:
            findings[-1] += " " + line.strip()
    return list(dict.fromkeys(findings))


async def _resolve_self_review_model(
    pool: Any, *, site_config: SiteConfig,
) -> str:
    """Resolve the writer-self-review model from ``writer_self_review_model``.

    Reads the dedicated ``app_settings[writer_self_review_model]`` pin and fails
    loud (notify + raise) when unset, per feedback_no_silent_defaults.md. The
    ``cost_tier.*`` tier fallback was removed; ``pool`` is retained for
    signature stability with the call site.

    Phase-2 DI (#272): ``site_config`` is a required keyword arg — the
    module global + ``set_site_config`` shim was retired.
    """
    _sc = site_config
    model = _sc.get("writer_self_review_model")
    if model:
        return str(model)

    await notify_operator(
        "writer_self_review: writer_self_review_model is empty — self-review "
        "skipped (set writer_self_review_model)",
        critical=False,
    )
    raise RuntimeError(
        "writer_self_review: no model resolvable — set writer_self_review_model"
    )


def _resolve_review_model(revise_model: str, *, site_config: SiteConfig) -> str:
    """Model for the DETECT call, which may differ from the reviser.

    Self-review is two calls with opposite demands, and one pin served both.
    The detect call reads the whole draft and names contradictions; the revise
    call must edit surgically and stay inside the minimal-edit contract
    (length ratio + no planning dump). Measured 2026-08-28 over real published
    posts with an injected contradiction, n=4 per arm:

        gemma-4-31B-it-qat   detected 1/4, and revised correctly when it did
        glm-4.7-5090 (think) detected 4/4, and every revision was REJECTED
                             as too long (2.40x / 4.77x / 5.36x / 7.39x)

    Neither is good at both. Splitting the pin lets the better detector do the
    detecting without letting it near the draft.

    Empty (the seeded default) means "use the reviser", so behaviour is
    unchanged until an operator opts in. Falling back rather than failing loud
    is right here: unlike ``writer_self_review_model`` this key has a correct
    default, so an unset value is a configuration CHOICE, not a missing
    required setting (contrast feedback_no_silent_defaults, which governs
    settings with no sane fallback)."""
    override = site_config.get("writer_self_review_review_model")
    if override and str(override).strip():
        return str(override).strip()
    return revise_model


def _emit_rejected_finding(model: str, reason: str) -> None:
    """Best-effort visibility when a contradiction was found and not fixed.

    Silence here is what let the same producer bug recur six times between
    2026-07-04 and 2026-08-07 before anyone looked (poindexter#1000).
    """
    try:
        from poindexter.utils.findings import emit_finding

        emit_finding(
            source="services.self_review",
            kind="self_review_revision_rejected",
            title=f"writer_self_review revision from {model!r} was discarded",
            body=(
                f"The self-review found a contradiction in the draft, but no "
                f"edit from the reviser could be applied ({reason}), so the "
                f"ORIGINAL draft was kept and the contradiction is still in "
                f"it. The reviser returns sentence edits as JSON; repeats mean "
                f"`writer_self_review_model` ({model!r}) does not copy the "
                f"sentence exactly or does not follow the format. Repoint it, "
                f"or turn off `enable_writer_self_review`."
            ),
            severity="warn",
            dedup_key=f"self_review_revision_rejected:{model}",
            extra={"model": model, "reason": reason},
        )
    except Exception:  # noqa: BLE001 — observability must never break the stage
        # silent-ok: the finding is best-effort; the draft is already safe
        pass


class _SelfReviewCtx:
    """Resolved setup shared by the detect and revise halves.

    Both halves need the same flag check, model resolution, timeout and
    provider routing, so it is resolved once per call rather than duplicated
    into two atoms (which must not import each other).
    """

    __slots__ = ("complete", "review_model", "revise_model")

    def __init__(self, complete: Any, review_model: str, revise_model: str) -> None:
        self.complete = complete
        self.review_model = review_model
        self.revise_model = revise_model


async def _prepare(
    *, pool: Any, site_config: SiteConfig,
) -> _SelfReviewCtx | None:
    """Resolve models + a completion callable, or None when self-review can't run."""
    _sc = site_config

    # Per-step pin. Operators tune app_settings.writer_self_review_model —
    # no code edit per niche. _resolve_self_review_model reads it directly
    # and fails loud via notify_operator when unset, per
    # feedback_no_silent_defaults.md.
    try:
        resolved_model = await _resolve_self_review_model(pool, site_config=_sc)
    except RuntimeError as exc:
        logger.warning("[SELF_REVIEW] could not resolve model: %s", exc)
        return None

    # ``revise_model`` writes the text that ships, so it keeps the historical
    # key name (and its seat in multi_model_qa._WRITER_FAMILY_PINS). The detect
    # call may use a different model — see _resolve_review_model.
    # bare-model: normalizes spelling for the review_model != revise_model check
    revise_model = str(resolved_model).removeprefix("ollama/")
    review_model = _resolve_review_model(
        revise_model, site_config=_sc
    # bare-model: normalizes spelling for the review_model != revise_model check
    ).removeprefix("ollama/")
    if review_model != revise_model:
        logger.info(
            "[SELF_REVIEW] split models: detect=%s revise=%s",
            review_model, revise_model,
        )

    # v2.3: Provider Protocol instead of concrete OllamaClient. The
    # timeout knob survives via the new ``timeout_s`` kwarg (v2.1).
    timeout_s = _sc.get_int("content_router_contradiction_timeout_seconds", 120)

    # Routing (Sonnet-canary 404 fix; same class as glad-labs-stack#2199): the
    # local ``ollama_native`` provider is only needed for the no-pool fallback.
    # With a pool we defer provider selection to ``dispatch_complete`` (per
    # ``plugin.llm_provider.primary.standard``), which is what lets a cloud
    # ``writer_self_review_model`` route to LiteLLM rather than 404 against
    # local Ollama.
    local_provider = None
    if pool is None:
        from poindexter.plugins.registry import get_all_llm_providers
        providers = {p.name: p for p in get_all_llm_providers()}
        local_provider = providers.get("ollama_native")
        if local_provider is None:
            logger.warning(
                "[SELF_REVIEW] ollama_native provider not registered; skipping",
            )
            return None

    async def _complete(
        prompt: str, *, temperature: float, max_tokens: int, model: str,
        timeout_s_override: int | None = None, as_json: bool = False,
    ) -> Any:
        """One self-review completion, routed like the draft.

        Pool present → ``dispatch_complete`` (a cloud model routes to
        LiteLLM + cost_guard; a local one stays local + free). No pool →
        the local ``ollama_native`` provider resolved above. The LiteLLM
        provider drops Ollama-only params for cloud targets, so the shared
        call signature is safe on either backend.
        """
        messages = [{"role": "user", "content": prompt}]
        # A thinking detector needs longer than the shared default; everything
        # else keeps it (None = no override).
        call_timeout_s = timeout_s_override or timeout_s
        # Constrained decoding, plus no thinking channel: the reviser spent its
        # whole budget on planning notes without both.
        extra: dict[str, Any] = (
            {"response_format": {"type": "json_object"}, "think": False} if as_json else {}
        )
        if pool is not None:
            # Production / in-graph path — the SAME dispatcher the draft uses.
            # A cloud model routes to LiteLLM (cost-tracked + cost_guard-gated);
            # a local model stays local + free. This is the #2199-class fix: the
            # old hardcoded ollama_native call POSTed a cloud model name to
            # local Ollama and 404'd.
            # No ``num_ctx`` here BY DESIGN — do not "fix" this by threading one.
            # ``dispatch_complete`` back-fills it for LOCAL dispatches that did
            # not supply one, via ``_resolve_default_num_ctx(phase, ...)`` ->
            # ``resolve_num_ctx`` -> ``writer_self_review_num_ctx`` ->
            # ``ollama_num_ctx`` -> 8192 (glad-labs-stack#2170). The ``phase``
            # below is what keys that lookup, so the per-phase override IS live.
            # Supplying num_ctx explicitly would suppress the back-fill — and the
            # back-fill is the ONLY thing that skips the param for a paid/cloud
            # model, so a cloud ``writer_self_review_model`` (the whole point of
            # the routing above) would then carry an Ollama-only param and drag
            # the VRAM clamp's local ``/api/show`` into every Anthropic call.
            # Pinned by ``tests/unit/services/test_self_review_num_ctx.py``.
            from poindexter.services.llm_providers.dispatcher import dispatch_complete
            return await dispatch_complete(
                pool,
                messages,
                model,
                tier="standard",
                phase="writer_self_review",
                temperature=temperature,
                max_tokens=max_tokens,
                timeout_s=call_timeout_s,
                **extra,
            )
        if local_provider is None:  # pragma: no cover - pool is None ⟹ resolved above
            raise RuntimeError(
                "[SELF_REVIEW] ollama_native provider unavailable in no-pool path",
            )
        return await local_provider.complete(
            messages=messages,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout_s=call_timeout_s,
            **extra,
        )

    return _SelfReviewCtx(_complete, review_model, revise_model)


def _gate(draft: str, site_config: SiteConfig) -> dict | None:
    """Shared entry gate. Returns a stats dict to short-circuit on, else None."""
    stats: dict = {"enabled": False, "contradictions_found": 0, "revised": False}
    if str(site_config.get("enable_writer_self_review", "false")).lower() != "true":
        return stats
    stats["enabled"] = True
    if not draft or len(draft) < 500:
        return stats  # too short for meaningful cross-section review
    return None


async def detect_contradictions(
    draft: str, title: str, topic: str, *, pool: Any = None,
    site_config: SiteConfig,
) -> tuple[str | None, dict]:
    """DETECT half — find cross-section contradictions, change nothing.

    Returns ``(review_text_or_None, stats)``. ``None`` means "nothing to fix"
    (flag off, draft too short, model unresolvable, PASS, or no numbered
    findings), so the caller skips the revise half entirely.

    Split from the revise half because the two calls have opposite demands and
    are measurably better served by different models — see
    ``_resolve_review_model``. Keeping them as separate graph nodes is what
    makes that visible: a single node that quietly fanned out to two models
    would hide half of what runs from the graph.
    """
    stats = _gate(draft, site_config)
    if stats is not None:
        return None, stats
    stats = {"enabled": True, "contradictions_found": 0, "revised": False}

    ctx = await _prepare(pool=pool, site_config=site_config)
    if ctx is None:
        return None, stats

    review_prompt = _resolve_prompt(
        "qa.self_review.contradictions_review",
        title=title,
        topic=topic,
        draft=draft,
    )

    # Thinking budget (mirrors the critic path's qa_thinking_model_max_tokens).
    # Reasoning tokens count against max_tokens and are emitted BEFORE the
    # numbered findings, so a thinking detector on the standard 1500 budget
    # truncates its own answer away. Measured 2026-08-28, glm-4.7-5090 on the
    # longest published post, same prompt, only the cap differing:
    #
    #     cap 1500 -> 7,636 chars, 3 numbered findings, cut mid-sentence
    #     cap 8000 -> 17,663 chars, 9 numbered findings
    #
    # Two thirds of the findings were being discarded by the cap. Worse, the
    # list accumulates THROUGH the response, so a harder truncation leaves zero
    # numbered lines — which this function reads as "no contradictions" and
    # returns as a clean PASS. A budget cliff that manufactures false negatives
    # is exactly the invisible failure Glad-Labs/poindexter#1031 is about.
    #
    # NOT a `think=False` fix: disabling reasoning is what the writer/podcast/
    # video-director paths do, and measured here it took glm's detection from
    # 4/4 to 0/4. Thinking is load-bearing for THIS task, so budget for it the
    # way the critic does rather than switching it off.
    from poindexter.services.llm_providers.thinking_models import (
        is_thinking_model,
        resolve_thinking_substrings,
    )

    standard_max = site_config.get_int(
        "content_router_contradiction_review_max_tokens", 1500,
    )
    if is_thinking_model(
        ctx.review_model, substrings=resolve_thinking_substrings(site_config)
    ):
        review_max_tokens = site_config.get_int(
            "writer_self_review_thinking_max_tokens", 8000,
        )
        review_timeout_s = site_config.get_int(
            "writer_self_review_thinking_timeout_seconds", 300,
        )
        logger.info(
            "[SELF_REVIEW] detect model %s is a thinking model — budget "
            "%d tokens / %ds (standard would be %d)",
            ctx.review_model, review_max_tokens, review_timeout_s, standard_max,
        )
    else:
        review_max_tokens = standard_max
        review_timeout_s = None  # keep the shared default

    try:
        result = await ctx.complete(
            review_prompt,
            temperature=0.2,
            max_tokens=review_max_tokens,
            model=ctx.review_model,
            timeout_s_override=review_timeout_s,
        )
    except Exception as e:
        logger.warning("[SELF_REVIEW] detect failed (non-fatal): %s", e)
        return None, stats

    review_text = (result.text or "").strip()
    if not review_text or review_text.upper().startswith("PASS"):
        return None, stats

    contradictions = _extract_findings(review_text)
    stats["contradictions_found"] = len(contradictions)
    if not contradictions:
        return None, stats
    return "\n".join(contradictions), stats


async def revise_contradictions(
    draft: str, review_text: str, *, pool: Any = None,
    site_config: SiteConfig,
) -> tuple[str, dict]:
    """REVISE half — fix the detected contradictions with sentence edits.

    The model returns ``{"edits": [{"find", "replace"}]}`` and
    :func:`poindexter.services.draft_edits.apply_edits` applies the ones it can
    prove are small. Returns ``(text, stats)``; when none applies, the ORIGINAL
    draft comes back with ``rejected_reason`` set. An empty edit list is the
    model saying nothing needs fixing (``declined``), which is not a failure.
    """
    stats: dict = {"enabled": True, "contradictions_found": 0, "revised": False}
    if not draft or not review_text:
        return draft, stats

    ctx = await _prepare(pool=pool, site_config=site_config)
    if ctx is None:
        return draft, stats

    _sc = site_config
    try:
        revise_prompt = _resolve_prompt(
            "qa.self_review.contradictions_revise",
            review_text=review_text,
            draft=draft,
        )
        revised = await ctx.complete(
            revise_prompt,
            temperature=0.3,
            max_tokens=_sc.get_int(
                "content_router_contradiction_revise_max_tokens", 8000,
            ),
            model=ctx.revise_model,
            as_json=True,
        )

        from poindexter.services.draft_edits import apply_edits
        from poindexter.utils.json_extract import extract_json_object

        reply = extract_json_object((revised.text or "").strip())
        edits = reply.get("edits") if isinstance(reply, dict) else None
        if edits == []:
            stats["declined"] = True
            logger.info("[SELF_REVIEW] reviser %s found nothing to change", ctx.revise_model)
            return draft, stats

        result = apply_edits(draft, edits)
        stats["edits_applied"] = len(result.applied)
        stats["edits_skipped"] = result.skipped

        # Bound the result on both sides (poindexter#1000): an edit list can
        # still swap a paragraph for a page.
        min_ratio = _sc.get_float("writer_self_review_min_length_ratio", 0.7)
        max_ratio = _sc.get_float("writer_self_review_max_length_ratio", 1.3)
        ratio = len(result.text) / len(draft)
        reject_reason: str | None = None
        if not isinstance(edits, list):
            reject_reason = "the reply is not a list of edits"
        elif not result.applied:
            reject_reason = "no edit could be applied: " + "; ".join(dict.fromkeys(result.skipped))
        elif ratio < min_ratio:
            reject_reason = f"too short (ratio {ratio:.2f} < {min_ratio})"
        elif ratio > max_ratio:
            reject_reason = f"too long (ratio {ratio:.2f} > {max_ratio})"

        if reject_reason is None:
            stats["revised"] = True
            logger.info(
                "[SELF_REVIEW] applied %d edit(s), skipped %d (%s)",
                len(result.applied), len(result.skipped), "; ".join(result.skipped) or "none",
            )
            return result.text, stats

        stats["rejected_reason"] = reject_reason
        logger.warning(
            "[SELF_REVIEW] Revision REJECTED — %s; keeping original (%d chars, "
            "model=%s)",
            reject_reason, len(draft), ctx.revise_model,
        )
        # Blame the REVISER, not the detector: the contract that failed is
        # about the revision text, and the finding's dedup_key is per-model
        # ("this model is a poor fit for this instruction-following task").
        # Attributing a reviser's dump to the detect model would point the
        # operator at the wrong pin once the two differ.
        _emit_rejected_finding(ctx.revise_model, reject_reason)
    except Exception as e:
        logger.warning("[SELF_REVIEW] Self-review failed (non-fatal): %s", e)

    return draft, stats


async def self_review_and_revise(
    draft: str, title: str, topic: str, *, pool: Any = None,
    site_config: SiteConfig,
) -> tuple[str, dict]:
    """Detect + revise in one call — the pre-split entry point.

    Retained because it is a stable public seam with its own test suite, and
    because a caller outside the graph (a script, a one-off) still wants the
    whole pass. On the graph the two halves run as separate nodes so the
    composition is visible; this is the same composition, in-process.

    Returns ``(possibly_revised_draft, stats_dict)`` where stats includes
    ``enabled`` / ``contradictions_found`` / ``revised``.
    """
    review_text, stats = await detect_contradictions(
        draft, title, topic, pool=pool, site_config=site_config,
    )
    if not review_text:
        return draft, stats

    revised, revise_stats = await revise_contradictions(
        draft, review_text, pool=pool, site_config=site_config,
    )
    # Detect owns contradictions_found; revise owns revised/rejected_reason.
    merged = {**stats, **{k: v for k, v in revise_stats.items()
                          if k != "contradictions_found"}}
    return revised, merged
