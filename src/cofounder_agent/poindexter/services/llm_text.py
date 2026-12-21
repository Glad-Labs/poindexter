"""``llm_text`` — local-LLM plain-text chat helper, shared by atoms.

A common surface for atoms / writer modes / the pipeline architect that
need a single plain-text completion against the configured LLM tier.

Routing behavior (2026-05-16 cleanup — propagates LiteLLM cutover to all
writer paths):

- When a ``pool`` is reachable (production / worker): route through
  :func:`services.llm_providers.dispatcher.dispatch_complete` at the
  requested tier. This is what makes
  ``plugin.llm_provider.primary.standard='litellm'`` actually take
  effect for these callers — they were previously hardwired to Ollama
  via direct ``httpx.post`` calls to ``/api/chat``.
- When no ``pool`` is available (tests / bootstrap): fall back to a
  direct ``httpx`` POST to the local Ollama instance. Same behavior as
  before the dispatcher cutover.

This module is the single source of truth for plain-text LLM chat. The
three private ``_ollama_chat_text`` helpers that previously lived in
:mod:`modules.content.atoms.narrate_bundle`,
:mod:`services.writer_rag_modes.deterministic_compositor`, and
:mod:`services.pipeline_architect` were deleted in favor of this
helper. Callers in those modules now import :func:`ollama_chat_text`
directly.

What this provides:

- :func:`ollama_chat_text` — plain text in, plain text out. No JSON
  envelope, no schema constraints. Routes through the dispatcher when
  a pool is provided; falls back to direct httpx otherwise.
- :func:`maybe_unwrap_json` — defensive unwrap for models that emit
  ``{"thought": "..."}`` envelopes even when not asked for JSON.
- :func:`resolve_writer_model` — model-name normalizer (strips
  ``ollama/`` prefix, falls back to the writer-model setting).
  ``resolve_local_model`` is kept as a back-compat alias for the same
  function (Glad-Labs/poindexter#866 — "local" was a misnomer since
  this may resolve a paid/cloud model).

Local-by-default. The no-paid-APIs policy
(``feedback_no_paid_apis`` memory) means the dispatcher picks the
provider per ``plugin.llm_provider.primary.<tier>``; operators flip to
cloud providers only via that setting AND the cost_guard.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


# Langfuse @observe — wires every ollama_chat_text call into the
# trace tree so the operator can drill into model/prompt/latency in
# the Langfuse UI at http://localhost:3010. This is the HIGHER-LEVEL
# intent span; ``dispatch_complete`` emits its own lower-level
# transport span via OpenTelemetry. Both are useful — keep both.
from poindexter.plugins.llm_provider import LANGFUSE_USAGE_RECORDED_KEY
from poindexter.services.langfuse_shim import langfuse_context, observe


def resolve_writer_model(model: str | None = None, *, site_config: Any = None) -> str:
    """Pick the writer model to call. Removes ``ollama/`` prefix and reads
    ``pipeline_writer_model`` from app_settings.

    **Canonical precedence reference.** This function defines the authoritative
    lookup order for writer-model resolution: explicit ``model`` arg →
    ``pipeline_writer_model``. All other writer resolvers
    (``_resolve_writer_models`` and ``_resolve_rag_writer_model`` in
    ``modules/content/ai_content_generator.py``) must follow this same order.
    There is no tier fallback — each step reads its own dedicated ``*_model``
    setting and missing config fails loud (``cost_tier.*`` was removed; see
    glad-labs-stack#1281 for the bug that had the ACG resolvers inverted while
    the tier fallback still existed).

    Accepts the SiteConfig instance via the DI seam (glad-labs-stack#330).

    Formerly named ``resolve_local_model`` (kept below as a thin back-compat
    alias, Glad-Labs/poindexter#866) — it returns ``pipeline_writer_model``
    verbatim, which may be a paid/cloud model, so "local" was a misnomer.
    Satellite phases that need a guaranteed-LOCAL model use
    :func:`resolve_local_writer_model` instead.

    Raises:
        ValueError when ``pipeline_writer_model`` is unset — fail loud so the
        operator notices a broken install before content generation blows up
        mid-stage.
    """
    if model:
        # bare-model: returns bare — ollama_chat_text's httpx fallback POSTs it to Ollama
        return model.removeprefix("ollama/")
    if site_config is None:
        raise ValueError(
            "llm_text.resolve_writer_model: site_config is required to "
            "resolve the writer model (no hardcoded fallback by design). "
            "Pass site_config explicitly or set the lifespan-bound instance."
        )
    writer = (site_config.get("pipeline_writer_model", "") or "").strip()
    if writer:
        # bare-model: returns bare — ollama_chat_text's httpx fallback POSTs it to Ollama
        return writer.removeprefix("ollama/")
    raise ValueError(
        "llm_text: no writer model resolvable from app_settings — set "
        "``pipeline_writer_model`` via `poindexter settings set` "
        "(the cost_tier.* fallback was removed)."
    )


def resolve_local_model(model: str | None = None, *, site_config: Any = None) -> str:
    """Backward-compat alias for :func:`resolve_writer_model`.

    ``resolve_local_model`` returns ``pipeline_writer_model`` verbatim, which
    may be a paid/cloud model — "local" was a misnomer (Glad-Labs/poindexter#866).
    Kept so any caller or third-party code using this name keeps working.
    """
    return resolve_writer_model(model, site_config=site_config)


def resolve_local_writer_model(
    model: str | None = None, *, site_config: Any = None
) -> str:
    """Pick a guaranteed-LOCAL writer-grade model for satellite phases.

    Satellite phases — the ``self_consistency`` QA probe and the
    ``narrate_bundle`` dev-diary writer — need a writer-grade model but must
    never incur cloud prices. They historically resolved via
    :func:`resolve_writer_model`, which returns ``pipeline_writer_model``
    verbatim; when an operator pins a paid model there for a writer experiment
    (the 2026-07-07 Sonnet-canary), every satellite silently billed cloud
    rates. This resolver never returns a paid model.

    Precedence:

    1. explicit ``model`` arg (an experiment's model-axis override) — honored
       verbatim, ``ollama/`` prefix stripped;
    2. ``pipeline_local_writer_model`` when set — the operator's local pin;
    3. ``pipeline_writer_model`` **only when it is itself local** — so an
       all-local install self-adjusts to a writer upgrade with no extra config;
    4. otherwise raise — no silent default (``feedback_no_silent_defaults``).

    The "is it paid?" test reuses :func:`dispatcher._is_paid_llm_call`, the
    same predicate cost-guard budget enforcement keys off, so "local" here
    means exactly what the dispatcher means by it.

    Args:
        model: Explicit model override (experiment lab variant). When set, it
            wins verbatim — the caller has deliberately chosen it.
        site_config: SiteConfig DI seam. Required when ``model`` is unset.

    Raises:
        ValueError: when ``model`` is unset and no LOCAL model is resolvable —
            either ``site_config`` is missing, or ``pipeline_writer_model`` is
            paid/unset while ``pipeline_local_writer_model`` is empty.
    """
    if model:
        # bare-model: returns bare — ollama_chat_text's httpx fallback POSTs it to Ollama
        return model.strip().removeprefix("ollama/")
    if site_config is None:
        raise ValueError(
            "llm_text.resolve_local_writer_model: site_config is required to "
            "resolve a local writer-grade model. Pass site_config explicitly."
        )
    local_pin = (site_config.get("pipeline_local_writer_model", "") or "").strip()
    if local_pin:
        # bare-model: returns bare — ollama_chat_text's httpx fallback POSTs it to Ollama
        return local_pin.removeprefix("ollama/")
    # Self-adjust: an all-local install has no reason to configure a separate
    # pin — reuse pipeline_writer_model, but ONLY when it is itself local.
    writer = (site_config.get("pipeline_writer_model", "") or "").strip()
    if writer:
        from poindexter.services.llm_providers.dispatcher import _is_paid_llm_call

        if not _is_paid_llm_call(writer, None):
            # bare-model: returns bare — ollama_chat_text's httpx fallback POSTs it to Ollama
            return writer.removeprefix("ollama/")
    raise ValueError(
        "llm_text.resolve_local_writer_model: no LOCAL writer-grade model "
        "resolvable — pipeline_writer_model is unset or a paid/cloud model and "
        "pipeline_local_writer_model is empty. Set pipeline_local_writer_model "
        "to a local Ollama tag (e.g. `poindexter settings set "
        "pipeline_local_writer_model ollama/gemma3:27b`) so satellite phases "
        "(self-consistency probe, dev-diary narration) never bill cloud writer "
        "prices."
    )


def resolve_structured_model(
    model: str | None = None, *, site_config: Any = None
) -> str:
    """Pick the model for structured-JSON extraction calls (``json_object``).

    Distinct from :func:`resolve_writer_model` on purpose. The writer model
    (``pipeline_writer_model``) may be a *reasoning* model (e.g.
    ``glm-4.7-5090``) that emits its tokens into a thinking channel and
    returns an **empty** ``content`` field under
    ``response_format={"type": "json_object"}``. That empty string then
    crashed every ``json.loads`` caller in topic discovery (2026-05-28
    content-generation stall). Structured-extraction call sites resolve
    their model here instead, reading the DB-configurable
    ``structured_extraction_model`` so an operator can pin a
    JSON-reliable instruct model without touching the writer model.

    Resolution order: explicit ``model`` arg → ``structured_extraction_model``.
    The ``ollama/`` prefix is stripped to match the local-call convention.
    Raises ``ValueError`` when nothing is resolvable (fail loud per
    ``feedback_no_silent_defaults``; the ``cost_tier.*`` fallback was removed).
    """
    if model:
        # bare-model: returns bare — ollama_chat_text's httpx fallback POSTs it to Ollama
        return model.removeprefix("ollama/")
    if site_config is None:
        raise ValueError(
            "llm_text.resolve_structured_model: site_config is required "
            "(no hardcoded fallback by design)."
        )
    val = (site_config.get("structured_extraction_model", "") or "").strip()
    if val:
        # bare-model: returns bare — ollama_chat_text's httpx fallback POSTs it to Ollama
        return val.removeprefix("ollama/")
    raise ValueError(
        "llm_text: no structured-extraction model resolvable — set "
        "``structured_extraction_model`` via `poindexter settings set`."
    )


@observe(as_type="generation", name="ollama_chat_text")
async def ollama_chat_text(
    prompt: str,
    *,
    model: str | None = None,
    timeout_setting: str = "atom_chat_timeout_seconds",
    timeout_default: float = 120.0,
    system: str | None = None,
    site_config: Any = None,
    pool: Any = None,
    tier: str = "standard",
    task_id: str | None = None,
    phase: str = "ollama_chat_text",
    think: bool | None = None,
    response_format: dict[str, Any] | None = None,
    max_tokens: int | None = None,
    completion_info: dict[str, Any] | None = None,
) -> str:
    """Plain-text LLM chat call.

    Routes through :func:`services.llm_providers.dispatcher.dispatch_complete`
    when ``pool`` is provided (production / worker path — picks up the
    configured provider per ``plugin.llm_provider.primary.<tier>``).
    Falls back to a direct httpx POST to local Ollama's ``/api/chat``
    when no pool is available (tests / bootstrap).

    The function-name retains the historical ``ollama_chat_text``
    spelling because callers reference it under that name. The dispatch
    layer hides whether the actual transport is Ollama, LiteLLM, vllm,
    etc. — picked per app_settings.

    Args:
        prompt: The user message body.
        model: Concrete model name. When provided, sent to the
            provider as-is (after stripping ``ollama/`` prefix via
            :func:`resolve_writer_model`). When ``None``, resolves via
            :func:`resolve_writer_model`.
        timeout_setting: ``app_settings`` key for the request timeout.
            Default key is generic; per-atom helpers can override
            (e.g. narrate_bundle uses ``niche_ollama_chat_timeout_seconds``).
        timeout_default: Fallback timeout when the setting is unset.
        system: Optional system prompt prepended as a system role
            message.
        site_config: SiteConfig DI seam (glad-labs-stack#330). Required
            for model resolution when ``model`` is unset.
        pool: asyncpg Pool — when provided, routes via the LLM provider
            dispatcher so the call honors
            ``plugin.llm_provider.primary.<tier>`` (LiteLLM / Ollama /
            OpenAI-compat / etc.). When ``None``, falls back to direct
            httpx → local Ollama. Production paths should always pass a
            pool; the httpx fallback is for tests + bootstrap only.
        tier: cost tier passed to the dispatcher when ``pool`` is set
            (``free`` / ``budget`` / ``standard`` / ``premium`` /
            ``flagship``). Ignored on the httpx fallback path.
        think: when ``False``, disables the model's reasoning/thinking
            channel (Ollama ``think`` request field). A thinking-capable
            writer model otherwise spends its generation budget reasoning and
            the visible completion truncates — the writer path passes
            ``think=False``. ``None`` (default) omits the field entirely, so
            non-writer callers are unchanged and non-thinking models are
            unaffected.
        response_format: OpenAI-style structured-output request, e.g.
            ``{"type": "json_object"}``. On the dispatch path LiteLLM maps
            it to Ollama's ``format`` field (grammar-constrained decoding);
            the httpx fallback maps ``json_object`` → ``format: "json"``
            itself. This is the reliable lever for JSON-demanding callers:
            ``think=False`` is delivered on the wire but qwen3-vl (and
            peers) still stream literal deliberation into content on hard
            structured tasks — constrained decoding makes that impossible
            (poindexter#970: the architect went 0-for-4 live without it,
            3-for-3 clean with it).
        max_tokens: output-token cap (dispatcher path only). A model that
            never emits EOS stops here instead of at the request timeout.
        completion_info: when passed a dict, filled with what the provider
            reported about the completion — ``finish_reason``,
            ``completion_tokens``, ``max_tokens`` and ``capped`` (see
            :func:`completion_hit_cap`). Side-effect only, like the writer's
            ``prompt_metrics``: the return value stays a plain string for
            every caller.

    Returns:
        The raw assistant content (post-unwrap, see
        :func:`maybe_unwrap_json`). Empty string on missing content.
    """
    resolved_model = resolve_writer_model(model, site_config=site_config)
    messages: list[dict[str, Any]] = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    # Stamp model + input on the Langfuse generation span before the
    # call so the trace records latency + model even if the dispatch
    # errors. update_current_observation is a no-op when Langfuse
    # isn't wired.
    langfuse_context.update_current_observation(
        model=resolved_model,
        input=messages,
        metadata={"tier": tier, "via": "dispatcher" if pool is not None else "httpx"},
    )

    if pool is not None:
        # Production path — dispatch through the configured LLM
        # provider. Any failure here is a real production issue (not a
        # transient httpx hiccup that warrants a silent fallback), so
        # let the exception propagate. Per ``feedback_no_silent_defaults``:
        # missing-pool / missing-config should fail loud in production.
        from poindexter.services.llm_providers.dispatcher import dispatch_complete
        from poindexter.services.ollama_client import resolve_num_ctx

        timeout = (
            site_config.get_float(timeout_setting, timeout_default)
            if site_config is not None else timeout_default
        )
        # Only forward ``think`` when explicitly set — keeps it out of kwargs
        # for the non-writer callers so their dispatch is byte-identical to
        # before, and lets non-thinking backends stay untouched.
        extra: dict[str, Any] = {}
        if think is not None:
            extra["think"] = think
        if response_format is not None:
            extra["response_format"] = response_format
        if max_tokens is not None:
            # Output-token cap for the completion. Without it, cloud routes
            # inherit the provider default (LiteLLM capped claude qa_rewrite
            # calls at 8192 and truncated full-article revisions mid-word —
            # Glad-Labs/poindexter#984). Dispatcher path only: the httpx
            # bootstrap fallback below stays byte-identical.
            extra["max_tokens"] = int(max_tokens)
        completion = await dispatch_complete(
            pool=pool,
            messages=messages,
            model=resolved_model,
            tier=tier,
            timeout_s=int(timeout),
            task_id=task_id,
            phase=phase,
            num_ctx=resolve_num_ctx(phase, site_config=site_config),
            **extra,
        )
        raw = getattr(completion, "text", "") or ""
        usage_details = {
            "input": int(getattr(completion, "prompt_tokens", 0) or 0),
            "output": int(getattr(completion, "completion_tokens", 0) or 0),
        }
        finish_reason = str(getattr(completion, "finish_reason", "") or "")
        completion_raw = getattr(completion, "raw", None)
        usage_recorded_elsewhere = (
            isinstance(completion_raw, dict)
            and completion_raw.get(LANGFUSE_USAGE_RECORDED_KEY) is True
        )
    else:
        # Test / bootstrap fallback — direct httpx → local Ollama. Same
        # behavior as before the dispatcher cutover. Used when there's
        # no DB pool to consult (unit tests stub site_config but not a
        # full asyncpg pool; bootstrap scripts run before any pool is
        # established).
        import httpx

        base_url = (
            (site_config.get("local_llm_api_url", "http://localhost:11434")
                if site_config is not None else "http://localhost:11434").rstrip("/")
        )
        timeout = (
            site_config.get_float(timeout_setting, timeout_default)
            if site_config is not None else timeout_default
        )
        payload: dict[str, Any] = {
            "model": resolved_model,
            "messages": messages,
            "stream": False,
        }
        if think is not None:
            payload["think"] = think
        if response_format is not None and response_format.get("type") == "json_object":
            payload["format"] = "json"
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(f"{base_url}/api/chat", json=payload)
            resp.raise_for_status()
            data = resp.json()
        raw = (data.get("message") or {}).get("content", "") or ""
        usage_details = {
            "input": data.get("prompt_eval_count") or 0,
            "output": data.get("eval_count") or 0,
        }
        finish_reason = str(data.get("done_reason") or "")
        usage_recorded_elsewhere = False

    if completion_info is not None:
        completion_info.update({
            "finish_reason": finish_reason,
            "completion_tokens": int(usage_details["output"] or 0),
            "max_tokens": int(max_tokens) if max_tokens is not None else None,
            "capped": completion_hit_cap(
                finish_reason=finish_reason,
                completion_tokens=int(usage_details["output"] or 0),
                max_tokens=max_tokens,
            ),
        })

    # Strip leaked reasoning / chat-template control tokens BEFORE the JSON
    # unwrap (a model may wrap a JSON envelope in a "<|channel>thought…" header;
    # stripping the markers first lets maybe_unwrap_json still see the ``{…}``).
    # Production calls also strip at the provider boundary; this covers the
    # httpx test/bootstrap fallback above and any non-dispatcher caller. Local
    # import keeps module load light for bootstrap/migration paths (mirrors the
    # dispatch_complete import idiom).
    from poindexter.services.llm_providers.thinking_models import strip_reasoning_artifacts

    output = maybe_unwrap_json(strip_reasoning_artifacts(raw))
    # Stamp output + token counts so the trace surfaces tokens in the
    # Langfuse UI. ``usage_details`` is the v3 schema (Dict[str, int]);
    # "input"/"output" are the canonical Langfuse generic keys. The counts
    # are left off when the provider already recorded them on a generation
    # of its own (LiteLLM's ``litellm_request``): Langfuse sums usage over
    # every generation in a trace, so a second copy doubles the total.
    if usage_recorded_elsewhere:
        langfuse_context.update_current_observation(output=output)
    else:
        langfuse_context.update_current_observation(output=output, usage_details=usage_details)
    return output


def completion_hit_cap(
    *, finish_reason: str, completion_tokens: int, max_tokens: int | None,
) -> bool:
    """True when a completion stopped at its output-token cap, not at EOS.

    ``finish_reason`` alone is not enough: LiteLLM's ``ollama/`` route (which
    POSTs ``/api/generate``) hard-codes ``finish_reason="stop"`` and drops
    Ollama's ``done_reason="length"``, so a capped local completion reads as
    finished. The token count is what every provider does report, so a
    completion that used the whole budget counts as capped too.
    """
    if str(finish_reason or "").strip().lower() in {"length", "max_tokens"}:
        return True
    return bool(max_tokens) and int(completion_tokens or 0) >= int(max_tokens or 0)


_ENVELOPE_PROSE_KEYS: tuple[str, ...] = (
    # Highest-priority keys first: full-body keys beat fragment keys when
    # both are present, since canonical_blog envelopes pair "title" + "body".
    "body",
    "content",
    # post_body: the canonical_blog writer periodically emits
    # {"title": ..., "post_body": "<markdown>"} — must rank above the
    # generic "post" fragment key so the full body wins. Its absence let a
    # ```json-fenced {"title","post_body"} envelope reach awaiting_approval
    # and render as a raw code block in the mobile preview (2026-05-31).
    "post_body",
    "markdown",
    "article",
    "post",
    "thought",
    "response",
    "text",
    "answer",
    "output",
)


def strip_markdown_fence(s: str) -> str:
    r"""Strip a single outer ```json / ``` fence if present.

    The writer prompt forbids fenced JSON envelopes, but local models
    still emit them periodically — the 2026-05-27 canonical_blog
    incident put two posts into awaiting_approval with the literal
    "```json\n{\"title\": \"...\", \"body\": \"...\"}\n```" shape.
    Bare ``{ ... }`` is already handled by the caller; this helper
    targets the fence-wrapped variant.

    The canonical shared implementation (poindexter#643) — was
    reimplemented separately in ``pipeline_architect._parse_json_spec``
    and ``generate_video_shot_list._extract_json_object`` (the latter's
    non-greedy fence regex truncated at the first embedded ``` inside a
    string value instead of the real closing fence); both now call this.
    """
    s = s.strip()
    # ``` or ```json (case-insensitive) opening fence
    if s.startswith("```"):
        first_nl = s.find("\n")
        if first_nl == -1:
            return _strip_one_line_fence(s)
        opening = s[:first_nl].strip().lower()
        # Accept ```, ```json, ```JSON, ```jsonc — anything that LOOKS
        # like a JSON fence. Reject non-JSON fences (```python etc.)
        # because unwrapping those would discard real prose content.
        if opening in {"```", "```json", "```jsonc", "```json5"}:
            body = s[first_nl + 1:].rstrip()
            if body.endswith("```"):
                body = body[: -3].rstrip()
            return body
    return s


_JSON_FENCE_TAGS = ("json5", "jsonc", "json")


def _strip_one_line_fence(s: str) -> str:
    """Unwrap ```json {...}``` written on a single line.

    Small chat models emit this shape for a tool call (the copy
    ``chat_agent`` had of this helper handled it). Unwraps only when the
    body is JSON-shaped, untagged or tagged json/jsonc/json5, so a
    one-line ```python ...``` fence is left as written.
    """
    if len(s) < 6 or not s.endswith("```"):
        return s
    inner = s[3:-3].strip()
    for tag in _JSON_FENCE_TAGS:
        if inner.lower().startswith(tag):
            inner = inner[len(tag):].strip()
            break
    return inner if inner[:1] in ("{", "[") else s


def maybe_unwrap_json(prose: str) -> str:
    r"""Defensive unwrap for models that wrap prose in JSON envelopes.

    Some local models emit ``{"thought": "<actual prose>"}`` or
    ``{"title": "...", "body": "<actual markdown>"}`` even when the
    request didn't set ``format=json``. They also frequently wrap that
    envelope in a "```json ... ```" markdown fence even though the
    prompt forbids it. This helper peels both layers and extracts the
    prose value under the first matching known key.

    If the input doesn't look like JSON (after fence stripping), or
    parses but has no recognized prose key, return ``prose`` unchanged
    so plain-markdown output survives untouched.
    """
    import json

    if not prose:
        return prose
    s = strip_markdown_fence(prose)
    if not (s.startswith("{") and s.endswith("}")):
        return prose
    try:
        envelope = json.loads(s)
    except (json.JSONDecodeError, ValueError):
        return prose
    if not isinstance(envelope, dict):
        return prose
    for key in _ENVELOPE_PROSE_KEYS:
        v = envelope.get(key)
        if isinstance(v, str) and v.strip():
            return v
    return prose


__all__ = [
    "maybe_unwrap_json",
    "ollama_chat_text",
    "resolve_local_model",
    "resolve_local_writer_model",
    "resolve_writer_model",
    "strip_markdown_fence",
]
