"""OllamaNativeProvider — thin LLMProvider wrapper around OllamaClient.

Preserves every Ollama-specific behavior already implemented in
``services/ollama_client.py``: electricity-cost tracking, retry/backoff,
``/api/embed`` for embeddings, model resolution via the router. This
wrapper just exposes that logic through the standard Protocol so the
rest of the refactor (model_router, future Phase J follow-ups) can
talk to it uniformly with OpenAICompatProvider.

Config (``plugin.llm_provider.ollama_native`` in ``app_settings``):
- ``base_url`` (default: whatever OllamaClient resolves from DB)
- ``timeout_seconds`` (default 120)
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from typing import Any

from poindexter.plugins.llm_provider import Completion, Token

logger = logging.getLogger(__name__)

_ROUTER_PREFIXES = ("ollama_chat/", "ollama/")


def _ollama_name(model: str) -> str:
    """``ollama/phi4:14b`` → ``phi4:14b``: the name Ollama itself knows.

    Every ``*_model`` setting carries LiteLLM's routing prefix, and Ollama
    answers 404 to it. Only that prefix goes: a real Ollama name can hold
    slashes of its own (``hf.co/acme/model:Q4_K_M``).
    """
    for prefix in _ROUTER_PREFIXES:
        if model.startswith(prefix):
            return model[len(prefix):]
    return model


class OllamaNativeProvider:
    """LLMProvider implementation for local Ollama instances.

    Delegates to ``services.ollama_client.OllamaClient`` to keep the
    existing cost tracking + retry + model-resolution behavior intact.
    The wrapper adds no new semantics — it's purely a Protocol bridge.
    """

    name = "ollama_native"
    supports_streaming = True
    supports_embeddings = True
    # This provider flattens messages onto /api/generate (see complete()),
    # which has no function-calling channel. Tool callers must route the
    # tier through litellm or openai_compat; complete() fails loud on a
    # ``tools=`` request rather than silently answering without them.
    supports_tools = False

    def __init__(self):
        # Lazy import — OllamaClient drags in a lot of transitive deps
        # (cost tracking, electricity calc, model router) that shouldn't
        # load every time the registry enumerates plugins. Import on
        # first actual use.
        self._client = None

    def _get_client(self):
        if self._client is None:
            from poindexter.services.ollama_client import OllamaClient
            self._client = OllamaClient()
        return self._client

    async def complete(
        self,
        messages: list[dict[str, str]],
        model: str,
        **kwargs: Any,
    ) -> Completion:
        """Synchronous completion via Ollama's /api/chat.

        Converts the OpenAI-style ``messages`` list to the
        ``prompt`` + ``system`` split that OllamaClient.generate expects.
        For multi-turn conversations this lossy but matches
        current OllamaClient usage across the codebase.

        Recognized kwargs: ``temperature``, ``max_tokens``, ``timeout_s``
        (per-call override of OllamaClient.timeout for callers like
        self-review that need tighter QA windows), ``think`` (``False``
        disables a reasoning model's deliberation phase — short-copy callers
        like title generation pass this so the model emits the answer directly
        instead of leaking its rationale; ``None`` keeps the model default).
        """
        if kwargs.get("tools"):
            raise RuntimeError(
                "ollama_native does not support tool calling (it flattens "
                "the conversation onto /api/generate). Route this tier "
                "through the litellm provider instead — e.g. `poindexter "
                "settings set plugin.llm_provider.primary.standard litellm` "
                "— or openai_compat pointed at Ollama's /v1 endpoint."
            )
        client = self._get_client()
        system = next((m["content"] for m in messages if m.get("role") == "system"), None)
        prompt_msgs = [m for m in messages if m.get("role") != "system"]
        # Naive concatenation for multi-turn; good enough for our pipeline
        # which almost always sends system + one user message.
        prompt = "\n\n".join(
            f"{m.get('role', 'user')}: {m.get('content', '')}" for m in prompt_msgs
        )

        result = await client.generate(
            prompt=prompt,
            model=_ollama_name(model),
            system=system,
            temperature=kwargs.get("temperature", 0.7),
            max_tokens=kwargs.get("max_tokens"),
            stream=False,
            timeout=kwargs.get("timeout_s"),
            think=kwargs.get("think"),
        )

        text = result.get("response") or result.get("text") or ""
        return Completion(
            text=text,
            model=result.get("model", model),
            prompt_tokens=result.get("prompt_eval_count", 0),
            completion_tokens=result.get("eval_count", 0),
            total_tokens=result.get("prompt_eval_count", 0) + result.get("eval_count", 0),
            finish_reason=result.get("done_reason", "stop"),
            raw=result,
        )

    async def stream(
        self,
        messages: list[dict[str, str]],
        model: str,
        **kwargs: Any,
    ) -> AsyncIterator[Token]:
        """Streamed completion via Ollama's /api/chat with stream=True."""
        client = self._get_client()
        system = next((m["content"] for m in messages if m.get("role") == "system"), None)
        prompt = "\n\n".join(
            f"{m.get('role', 'user')}: {m.get('content', '')}"
            for m in messages if m.get("role") != "system"
        )

        async for chunk in client.stream_generate(
            prompt=prompt,
            model=_ollama_name(model),
            system=system,
            temperature=kwargs.get("temperature", 0.7),
            max_tokens=kwargs.get("max_tokens"),
        ):
            if isinstance(chunk, dict):
                text = chunk.get("response", "") or chunk.get("text", "")
                finish = "stop" if chunk.get("done") else None
                yield Token(text=text, finish_reason=finish, raw=chunk)
            else:
                yield Token(text=str(chunk))

    async def embed(self, text: str, model: str, **kwargs: Any) -> list[float]:
        """Embed via Ollama's /api/embed.

        ``**kwargs`` absorbs ``_provider_config`` (injected by
        ``dispatcher.dispatch_embed`` — poindexter#850): this provider's
        ``OllamaClient`` already resolves its own base_url from settings,
        so there's nothing to apply from it, but the parameter must exist
        or the dispatcher's call raises ``TypeError`` before Ollama is
        ever reached.
        """
        client = self._get_client()
        return await client.embed(text, model=_ollama_name(model or "nomic-embed-text"))

    async def embed_batch(
        self, texts: list[str], model: str = "nomic-embed-text",
    ) -> list[list[float]]:
        """Batch embed — Ollama-specific, for EmbeddingService.embed_all_posts.

        Not part of the LLMProvider Protocol itself; callers duck-type
        via ``getattr(provider, "embed_batch", None)`` and fall back to
        a loop of single ``embed()`` calls when absent. Exposing it here
        keeps the batch-HTTP optimization available through the Provider
        interface so EmbeddingService can migrate cleanly.
        """
        client = self._get_client()
        return await client.embed_batch(texts, model=_ollama_name(model))
