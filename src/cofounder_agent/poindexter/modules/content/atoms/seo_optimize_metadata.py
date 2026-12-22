"""seo.optimize_metadata — query-aware re-optimization of an existing post's
title + meta description (the seo_refresh graph's optimizer).

Differs from seo.generate_all_metadata in three ways:
  1. Targets a specific GSC query (state['target_query']) when present, falling
     back to the post's topic/primary keyword when empty (Phase-1 page-level data).
  2. Optimizes for CTR on an ALREADY-RANKING page — preserve intent, sharpen the
     hook. The body (state['content']) is read-only here (meta_only scope).
  3. On LLM/parse failure it KEEPS the existing live meta rather than degrading to
     a programmatic guess — a failed refresh must never worsen a published post.

Exposes SeoMetadataOptimizer-style `optimize()` as a standalone callable so the
deferred generation-time rewire (design §2) can reuse one implementation.

Issue: Glad-Labs/poindexter#763 (epic #762).
"""
from __future__ import annotations

import json
import re
from typing import Any

from poindexter.modules.content.atoms import _seo_common as sc
from poindexter.plugins.atom import AtomMeta, FieldSpec, RetryPolicy

ATOM_META = AtomMeta(
    name="seo.optimize_metadata",
    type="atom",
    version="1.0.0",
    description=(
        "Re-optimize an existing post's seo_title + seo_description toward a "
        "target GSC query for CTR. Keeps existing meta on LLM failure. "
        "Body is read-only (meta_only scope)."
    ),
    inputs=(
        FieldSpec(name="content", type="str", description="existing body (read-only)"),
        FieldSpec(name="topic", type="str", description="fallback keyword when target_query empty"),
        FieldSpec(name="target_query", type="str", description="GSC query to optimize toward", required=False),
        FieldSpec(name="seo_title", type="str", description="current seo_title (kept on failure)", required=False),
        FieldSpec(name="seo_description", type="str", description="current meta (kept on failure)", required=False),
    ),
    outputs=(
        FieldSpec(name="seo_title", type="str", description="<=60 char optimized title"),
        FieldSpec(name="seo_description", type="str", description="<=160 char optimized meta"),
        FieldSpec(name="stages", type="dict", description="sets seo_metadata_optimized"),
    ),
    requires=("content",),
    produces=("seo_title", "seo_description", "stages"),
    capability_tier="cheap_critic",
    cost_class="compute",
    idempotent=False,
    side_effects=("calls ollama",),
    retry=RetryPolicy(max_attempts=2, backoff_s=2.0, retry_on=("HTTPError", "TimeoutException", "ConnectError")),
    parallelizable=False,
)


def _extract_json(text: str) -> dict[str, Any] | None:
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    candidate = fence.group(1) if fence else text
    for chunk in (candidate, text):
        chunk = chunk.strip()
        try:
            parsed = json.loads(chunk)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            # silent-ok: a failed parse IS the control flow.
            # Chunk isn't whole-string JSON — expected; fall through to the
            # brace-substring extraction below before trying the next chunk.
            pass
        brace = re.search(r"\{[\s\S]*\}", chunk)
        if brace:
            try:
                parsed = json.loads(brace.group())
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                # silent-ok: last rung of the same ladder.
                # Brace substring wasn't valid JSON either — expected; the loop
                # moves on to the next chunk (or returns None if exhausted).
                pass
    return None


async def optimize(state: dict[str, Any]) -> tuple[str, str]:
    """Optimizer core — returns (seo_title, seo_description). Reusable by both
    the seo_refresh graph and (deferred) the generation path. Raises on
    persistent LLM/parse failure; the atom wrapper catches + keeps existing meta.
    """
    target_query = (state.get("target_query") or "").strip()
    tags = state.get("tags") or []
    fallback_kw = (tags[0] if tags else state.get("topic")) or state.get("topic") or ""
    primary_keyword = target_query or fallback_kw

    prompt_args: dict[str, Any] = {
        "target_query": target_query,
        "primary_keyword": primary_keyword,
        "current_title": state.get("seo_title") or state.get("title") or "",
        "current_description": state.get("seo_description") or "",
        "content": sc.content_excerpt(state.get("content") or ""),
    }
    raw = await sc.run_seo_llm(
        state,
        "atoms.seo.optimize_metadata",
        **prompt_args,
        max_attempts=ATOM_META.retry.max_attempts,
        backoff_s=ATOM_META.retry.backoff_s,
    )
    parsed = _extract_json(raw)
    if parsed is None:
        raise ValueError(f"seo.optimize_metadata: unparseable LLM output: {raw[:160]!r}")

    raw_title = sc.clean_oneline(str(parsed.get("title") or ""))
    raw_desc = sc.clean_oneline(str(parsed.get("description") or ""))
    return await _fit_meta(state, raw_title, raw_desc, prompt_args)


def _whole_title(raw_title: str) -> str:
    """``raw_title`` within 60 chars at a natural break, tidied, or ``""``."""
    fitted = sc.fit_title(raw_title, 60) if raw_title else ""
    # clean_title on a title that already fits cuts nothing: it only drops
    # embedded double quotes and trailing stray symbols.
    return sc.clean_title(fitted, 60) if fitted else ""


async def _fit_meta(
    state: dict[str, Any], raw_title: str, raw_desc: str, prompt_args: dict[str, Any]
) -> tuple[str, str]:
    """The proposed title and description, each whole, or the live one.

    The model overshoots 160 characters about half the time, and 60 for a title
    less often. This atom used to cut the overshoot at a word (``clamp_words``
    / ``clean_title``), and on 2026-12-22 14 of the 29 posts it had rewritten
    carried a description that stopped mid-sentence ("... Learn why these gains
    don't"), 11 of them with a search title that stopped mid-phrase as well
    ("... Why AI Multiplies Bad Engineering as"). The generation path was moved to ``fit_sentences`` /
    ``fit_title`` on 2026-10-28 for the same fault; this atom was missed, and
    went on re-cutting what that fix had repaired.

    One corrective retry covering whichever field did not fit, as
    ``seo.generate_all_metadata`` does. A field that still does not fit keeps
    what the post has: a refresh must never leave a published post worse than
    it found it.
    """
    live_title = state.get("seo_title") or state.get("title") or ""
    live_desc = state.get("seo_description") or ""
    title_fit = _whole_title(raw_title)
    desc_fit = sc.fit_sentences(raw_desc, 160) if raw_desc else ""
    too_long = []
    if raw_title and not title_fit:
        too_long.append(f"the title was {len(raw_title)} characters")
    if raw_desc and not desc_fit:
        too_long.append(f"the description was {len(raw_desc)} characters")
    if too_long:
        retry: dict[str, Any] = {}
        try:
            retry_raw = await sc.run_seo_llm(
                state,
                "atoms.seo.optimize_metadata",
                **prompt_args,
                max_attempts=1,
                backoff_s=0.0,
                prompt_suffix=(
                    "\n\nYour previous answer was too long: " + " and ".join(too_long)
                    + ". Return the same JSON with a title of at most 60 characters and a "
                    "description of one or two complete sentences, at most 155 characters "
                    "in total."
                ),
            )
            retry = _extract_json(retry_raw) or {}
        except Exception as exc:  # noqa: BLE001 — the live meta covers a failed retry
            sc.degraded("optimize_metadata_length_retry", exc)
        if raw_title and not title_fit:
            title_fit = _whole_title(sc.clean_oneline(str(retry.get("title") or "")))
        if raw_desc and not desc_fit:
            desc_fit = sc.fit_sentences(
                sc.clean_oneline(str(retry.get("description") or "")), 160
            )
    return title_fit or live_title, desc_fit or live_desc


async def run(state: dict[str, Any]) -> dict[str, Any]:
    stages = dict(state.get("stages") or {})
    if state.get("site_config") is None:
        return {}
    try:
        title, desc = await optimize(state)
    except Exception as exc:  # noqa: BLE001 — keep existing meta; never blank a live post
        sc.degraded("optimize_metadata", exc)
        title = state.get("seo_title") or state.get("title") or ""
        desc = state.get("seo_description") or ""
    stages["seo_metadata_optimized"] = True
    return {"seo_title": title, "seo_description": desc, "stages": stages}


__all__ = ["ATOM_META", "run", "optimize"]
