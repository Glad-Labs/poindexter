"""Unit tests for :mod:`services.llm_text`.

The 2026-05-16 refactor unified three private ``_ollama_chat_text``
duplicates (in ``atoms.narrate_bundle``, ``writer_rag_modes.deterministic_compositor``,
and ``pipeline_architect``) into this single shared helper. The helper
now routes through :func:`services.llm_providers.dispatcher.dispatch_complete`
when a ``pool`` is provided (production path — picks up
``plugin.llm_provider.primary.<tier>``, including LiteLLM) and falls
back to direct httpx → local Ollama when no pool is available
(tests / bootstrap).

These tests pin the routing contract:

- Pool provided → call goes through ``dispatch_complete``.
- No pool → direct httpx POST to ``/api/chat`` on
  ``site_config['local_llm_api_url']``.
- ``maybe_unwrap_json`` fires on both paths (some local models still
  emit ``{"thought": "..."}`` envelopes unprompted).
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from poindexter.plugins.llm_provider import LANGFUSE_USAGE_RECORDED_KEY
from poindexter.services.llm_text import (
    maybe_unwrap_json,
    ollama_chat_text,
    resolve_local_model,
    resolve_local_writer_model,
    resolve_structured_model,
    resolve_writer_model,
)

# No module-level asyncio mark: ``asyncio_mode = "auto"`` (pyproject.toml)
# already auto-marks coroutine tests. An explicit mark wrongly tagged the
# sync tests here, emitting a PytestWarning (Glad-Labs/glad-labs-stack#997).


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


class _StubSiteConfig:
    """Minimal SiteConfig stand-in.

    Returns the same model + base_url for every test so assertions can
    pin the expected resolved values.
    """

    def __init__(self, model: str = "gemma3:27b", base_url: str = "http://localhost:11434"):
        self._model = model
        self._base_url = base_url

    def get(self, key: str, default: Any = None) -> Any:
        if key == "pipeline_writer_model":
            return self._model
        if key == "local_llm_api_url":
            return self._base_url
        return default

    def get_float(self, key: str, default: float = 0.0) -> float:
        return float(default)

    def get_int(self, key: str, default: int = 0) -> int:
        return int(default)


def _fake_completion(text: str = "dispatched output", prompt_tokens: int = 7, completion_tokens: int = 11):
    """Build a Completion-shaped object for ``dispatch_complete`` returns."""
    completion = MagicMock()
    completion.text = text
    completion.prompt_tokens = prompt_tokens
    completion.completion_tokens = completion_tokens
    completion.total_tokens = prompt_tokens + completion_tokens
    completion.finish_reason = "stop"
    return completion


# ---------------------------------------------------------------------------
# resolve_writer_model
# ---------------------------------------------------------------------------


class TestResolveWriterModel:
    def test_explicit_model_wins_and_strips_ollama_prefix(self):
        assert resolve_writer_model("ollama/gemma3:27b") == "gemma3:27b"

    def test_pipeline_writer_model_is_preferred(self):
        sc = _StubSiteConfig(model="ollama/glm-4.7:latest")
        assert resolve_writer_model(site_config=sc) == "glm-4.7:latest"

    def test_cost_tier_standard_is_ignored(self):
        """pipeline_writer_model is the only source; a stale cost_tier.standard.model
        row (left over on an existing install) must NOT be consulted.

        Regression guard for glad-labs-stack#1281 — this function is the
        canonical reference that all other writer-model resolvers follow.
        """
        sc = MagicMock()
        sc.get = MagicMock(side_effect=lambda k, d=None: {
            "pipeline_writer_model": "my-pinned-writer",
            "cost_tier.standard.model": "cost-tier-model",
        }.get(k, d or ""))
        result = resolve_writer_model(site_config=sc)
        assert result == "my-pinned-writer", (
            f"only pipeline_writer_model is read; got {result!r}"
        )

    def test_raises_when_pipeline_writer_empty(self):
        """No silent fallback: an empty pipeline_writer_model fails loud even if a
        stale cost_tier.standard.model row is present (it is no longer read)."""
        sc = MagicMock()
        sc.get = MagicMock(side_effect=lambda k, d=None: {
            "pipeline_writer_model": "",
            "cost_tier.standard.model": "cost-tier-model",
        }.get(k, d or ""))
        with pytest.raises(ValueError, match="no writer model resolvable"):
            resolve_writer_model(site_config=sc)

    def test_raises_when_nothing_resolves(self):
        """Per ``feedback_no_silent_defaults``: missing config fails loud."""
        sc = MagicMock()
        sc.get = MagicMock(return_value="")
        with pytest.raises(ValueError, match="no writer model resolvable"):
            resolve_writer_model(site_config=sc)

    def test_raises_when_no_site_config_and_no_model(self):
        with pytest.raises(ValueError, match="site_config is required"):
            resolve_writer_model()


# ---------------------------------------------------------------------------
# resolve_local_model — back-compat alias (Glad-Labs/poindexter#866)
# ---------------------------------------------------------------------------


class TestResolveLocalModelBackcompatAlias:
    """``resolve_local_model`` returns ``pipeline_writer_model`` verbatim, which
    may be a paid/cloud model — "local" was a misnomer. Renamed to
    ``resolve_writer_model``; this name is kept as a thin pass-through alias
    so existing callers and third-party code keep working.
    """

    def test_explicit_model_still_works_through_alias(self):
        assert resolve_local_model("ollama/gemma3:27b") == "gemma3:27b"

    def test_alias_matches_resolve_writer_model_for_same_inputs(self):
        """Regression guard: the alias and the canonical function must always
        agree — reverting the alias to a stale copy instead of a pass-through
        would silently diverge behavior between the two names."""
        sc = _StubSiteConfig(model="ollama/glm-4.7:latest")
        assert resolve_local_model(site_config=sc) == resolve_writer_model(site_config=sc)

    def test_alias_still_raises_when_unset(self):
        sc = MagicMock()
        sc.get = MagicMock(return_value="")
        with pytest.raises(ValueError, match="no writer model resolvable"):
            resolve_local_model(site_config=sc)


# ---------------------------------------------------------------------------
# resolve_local_writer_model
# ---------------------------------------------------------------------------


class TestResolveLocalWriterModel:
    """Satellite phases (self-consistency probe, dev-diary narration) must
    resolve a LOCAL writer-grade model even when ``pipeline_writer_model`` is
    pinned to a paid/cloud model for a writer experiment.

    Regression guard for the 2026-07-07 Sonnet-canary leak: with
    ``pipeline_writer_model='anthropic/claude-sonnet-5'`` the
    ``self_consistency`` and ``narrate_bundle`` phases billed cloud prices
    because they resolved the writer via :func:`resolve_local_model` (which
    returns ``pipeline_writer_model`` verbatim). This resolver never returns a
    paid model — it falls back to the local pin, self-adjusts to the writer
    only when the writer is itself local, and fails loud otherwise.
    """

    @staticmethod
    def _sc(**rows: str) -> Any:
        sc = MagicMock()
        sc.get = MagicMock(side_effect=lambda k, d=None: rows.get(k, d or ""))
        return sc

    def test_paid_writer_never_leaks_uses_local_pin(self):
        sc = self._sc(
            pipeline_writer_model="anthropic/claude-sonnet-5",
            pipeline_local_writer_model="ollama/gemma3:27b",
        )
        assert resolve_local_writer_model(site_config=sc) == "gemma3:27b"

    def test_explicit_override_wins_and_strips_prefix(self):
        # An experiment-assigned writer_model is honored verbatim (the
        # override is the whole point of the model-axis lab variant).
        sc = self._sc(pipeline_local_writer_model="ollama/gemma3:27b")
        assert (
            resolve_local_writer_model("ollama/glm-4.7:latest", site_config=sc)
            == "glm-4.7:latest"
        )

    def test_self_adjusts_to_local_writer_when_pin_empty(self):
        # All-local install (no paid writer, no explicit local pin): follow the
        # writer so satellites track a local writer upgrade with zero config.
        sc = self._sc(
            pipeline_writer_model="ollama/gemma-4-31B-it-qat:latest",
            pipeline_local_writer_model="",
        )
        assert (
            resolve_local_writer_model(site_config=sc)
            == "gemma-4-31B-it-qat:latest"
        )

    def test_paid_writer_and_empty_pin_fails_loud(self):
        # Paid writer + no local pin: no silent default — guide the operator to
        # set the local pin (feedback_no_silent_defaults).
        sc = self._sc(
            pipeline_writer_model="anthropic/claude-sonnet-5",
            pipeline_local_writer_model="",
        )
        with pytest.raises(ValueError, match="pipeline_local_writer_model"):
            resolve_local_writer_model(site_config=sc)

    def test_requires_site_config_when_no_model(self):
        with pytest.raises(ValueError, match="site_config is required"):
            resolve_local_writer_model()


# ---------------------------------------------------------------------------
# resolve_structured_model
# ---------------------------------------------------------------------------


class TestResolveStructuredModel:
    """The 2026-05-28 stall fix: structured-JSON calls must NOT resolve to a
    reasoning writer model. This resolver reads the DB-configurable
    ``structured_extraction_model`` instead."""

    def test_explicit_model_wins_and_strips_prefix(self):
        assert resolve_structured_model("ollama/gemma3:27b") == "gemma3:27b"

    def test_structured_setting_is_used(self):
        sc = MagicMock()
        sc.get = MagicMock(side_effect=lambda k, d=None: {
            "structured_extraction_model": "ollama/gemma3:27b",
        }.get(k, d))
        assert resolve_structured_model(site_config=sc) == "gemma3:27b"

    def test_raises_when_structured_setting_empty(self):
        """No silent fallback: an empty structured_extraction_model fails loud
        (the cost_tier.standard.model fallback was removed)."""
        sc = MagicMock()
        sc.get = MagicMock(side_effect=lambda k, d=None: {
            "structured_extraction_model": "",
        }.get(k, d))
        with pytest.raises(ValueError, match="no structured-extraction model"):
            resolve_structured_model(site_config=sc)

    def test_raises_when_nothing_resolves(self):
        sc = MagicMock()
        sc.get = MagicMock(return_value="")
        with pytest.raises(ValueError, match="no structured-extraction model"):
            resolve_structured_model(site_config=sc)

    def test_raises_when_no_site_config_and_no_model(self):
        with pytest.raises(ValueError, match="site_config is required"):
            resolve_structured_model()


# ---------------------------------------------------------------------------
# ollama_chat_text — dispatcher path (pool provided)
# ---------------------------------------------------------------------------


class TestOllamaChatTextDispatcherPath:
    """Production path: when ``pool`` is provided, route via dispatch_complete."""

    async def test_dispatch_complete_is_called_with_messages_and_model(self):
        pool = MagicMock()
        sc = _StubSiteConfig()
        dispatch = AsyncMock(return_value=_fake_completion("hello from dispatcher"))
        with patch("poindexter.services.llm_providers.dispatcher.dispatch_complete", dispatch):
            result = await ollama_chat_text(
                "what's the weather?",
                site_config=sc,
                pool=pool,
            )
        assert result == "hello from dispatcher"
        dispatch.assert_awaited_once()
        kwargs = dispatch.await_args.kwargs
        assert kwargs["pool"] is pool
        assert kwargs["model"] == "gemma3:27b"
        assert kwargs["tier"] == "standard"
        # Single user message; no system message.
        assert kwargs["messages"] == [{"role": "user", "content": "what's the weather?"}]

    async def test_dispatch_complete_includes_system_message_when_provided(self):
        pool = MagicMock()
        sc = _StubSiteConfig()
        dispatch = AsyncMock(return_value=_fake_completion("answered"))
        with patch("poindexter.services.llm_providers.dispatcher.dispatch_complete", dispatch):
            await ollama_chat_text(
                "tell me a joke",
                system="you are a critic",
                site_config=sc,
                pool=pool,
            )
        kwargs = dispatch.await_args.kwargs
        assert kwargs["messages"] == [
            {"role": "system", "content": "you are a critic"},
            {"role": "user", "content": "tell me a joke"},
        ]

    async def test_dispatch_complete_honors_tier_kwarg(self):
        pool = MagicMock()
        sc = _StubSiteConfig()
        dispatch = AsyncMock(return_value=_fake_completion("budget answer"))
        with patch("poindexter.services.llm_providers.dispatcher.dispatch_complete", dispatch):
            await ollama_chat_text(
                "cheap query",
                site_config=sc,
                pool=pool,
                tier="budget",
            )
        kwargs = dispatch.await_args.kwargs
        assert kwargs["tier"] == "budget"

    async def test_think_false_forwarded_to_dispatcher(self):
        """think=False reaches dispatch_complete so the provider can disable the
        model's reasoning channel (writer truncation fix, 2026-07-06)."""
        pool = MagicMock()
        sc = _StubSiteConfig()
        dispatch = AsyncMock(return_value=_fake_completion("ok"))
        with patch("poindexter.services.llm_providers.dispatcher.dispatch_complete", dispatch):
            await ollama_chat_text("p", site_config=sc, pool=pool, think=False)
        assert dispatch.await_args.kwargs.get("think") is False

    async def test_think_omitted_by_default(self):
        """think defaults to None → the kwarg is not forwarded, so non-writer
        callers dispatch exactly as before."""
        pool = MagicMock()
        sc = _StubSiteConfig()
        dispatch = AsyncMock(return_value=_fake_completion("ok"))
        with patch("poindexter.services.llm_providers.dispatcher.dispatch_complete", dispatch):
            await ollama_chat_text("p", site_config=sc, pool=pool)
        assert "think" not in dispatch.await_args.kwargs

    async def test_response_format_forwarded_to_dispatcher(self):
        """response_format reaches dispatch_complete so LiteLLM can map it
        to Ollama's grammar-constrained ``format`` field (poindexter#970 —
        the architect's anti-think-spiral lever)."""
        pool = MagicMock()
        sc = _StubSiteConfig()
        dispatch = AsyncMock(return_value=_fake_completion("{}"))
        with patch("poindexter.services.llm_providers.dispatcher.dispatch_complete", dispatch):
            await ollama_chat_text(
                "p", site_config=sc, pool=pool,
                response_format={"type": "json_object"},
            )
        assert dispatch.await_args.kwargs.get("response_format") == {
            "type": "json_object"
        }

    async def test_response_format_omitted_by_default(self):
        pool = MagicMock()
        sc = _StubSiteConfig()
        dispatch = AsyncMock(return_value=_fake_completion("ok"))
        with patch("poindexter.services.llm_providers.dispatcher.dispatch_complete", dispatch):
            await ollama_chat_text("p", site_config=sc, pool=pool)
        assert "response_format" not in dispatch.await_args.kwargs

    async def test_dispatch_path_runs_maybe_unwrap_json(self):
        """Some providers (Ollama) still return JSON envelopes — must unwrap."""
        pool = MagicMock()
        sc = _StubSiteConfig()
        wrapped = '{"thought": "the actual prose"}'
        dispatch = AsyncMock(return_value=_fake_completion(wrapped))
        with patch("poindexter.services.llm_providers.dispatcher.dispatch_complete", dispatch):
            result = await ollama_chat_text("p", site_config=sc, pool=pool)
        assert result == "the actual prose"

    async def test_dispatch_failure_propagates(self):
        """Per ``feedback_no_silent_defaults``: production-path failures
        must NOT silently fall back to httpx. The caller catches +
        retries; the helper raises."""
        pool = MagicMock()
        sc = _StubSiteConfig()
        dispatch = AsyncMock(side_effect=RuntimeError("provider down"))
        with patch("poindexter.services.llm_providers.dispatcher.dispatch_complete", dispatch):
            with pytest.raises(RuntimeError, match="provider down"):
                await ollama_chat_text("p", site_config=sc, pool=pool)


# ---------------------------------------------------------------------------
# ollama_chat_text — httpx fallback (no pool)
# ---------------------------------------------------------------------------


class TestOllamaChatTextHttpxFallback:
    """Test / bootstrap path: no pool → direct httpx → local Ollama."""

    async def test_httpx_called_when_no_pool(self):
        sc = _StubSiteConfig(base_url="http://localhost:11434")

        # Mock the httpx.AsyncClient context manager.
        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()
        mock_response.json = MagicMock(return_value={
            "message": {"content": "httpx-direct output"},
            "prompt_eval_count": 5,
            "eval_count": 8,
        })
        mock_client = AsyncMock()
        mock_client.post = AsyncMock(return_value=mock_response)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)

        with patch("httpx.AsyncClient", return_value=mock_client):
            result = await ollama_chat_text("hi", site_config=sc)

        assert result == "httpx-direct output"
        # Verify the POST went to /api/chat on the configured base URL.
        post_kwargs = mock_client.post.await_args
        assert post_kwargs[0][0] == "http://localhost:11434/api/chat"
        payload = post_kwargs[1]["json"]
        assert payload["model"] == "gemma3:27b"
        assert payload["stream"] is False
        assert payload["messages"] == [{"role": "user", "content": "hi"}]
        # think omitted by default (no reasoning-channel control requested).
        assert "think" not in payload

    async def test_httpx_think_false_added_to_payload(self):
        """think=False is forwarded on the httpx fallback path too."""
        sc = _StubSiteConfig(base_url="http://localhost:11434")
        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()
        mock_response.json = MagicMock(return_value={"message": {"content": "ok"}})
        mock_client = AsyncMock()
        mock_client.post = AsyncMock(return_value=mock_response)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)

        with patch("httpx.AsyncClient", return_value=mock_client):
            await ollama_chat_text("hi", site_config=sc, think=False)

        payload = mock_client.post.await_args[1]["json"]
        assert payload["think"] is False

    async def test_httpx_response_format_maps_to_ollama_format_json(self):
        """The fallback maps json_object → Ollama ``format: "json"`` itself
        (no LiteLLM in the loop), keeping both paths behavior-identical."""
        sc = _StubSiteConfig(base_url="http://localhost:11434")
        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()
        mock_response.json = MagicMock(return_value={"message": {"content": "{}"}})
        mock_client = AsyncMock()
        mock_client.post = AsyncMock(return_value=mock_response)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)

        with patch("httpx.AsyncClient", return_value=mock_client):
            await ollama_chat_text(
                "hi", site_config=sc,
                response_format={"type": "json_object"},
            )

        payload = mock_client.post.await_args[1]["json"]
        assert payload["format"] == "json"

    async def test_httpx_fallback_dispatcher_is_not_called(self):
        """Explicit: when no pool is provided, the dispatcher is bypassed."""
        sc = _StubSiteConfig()

        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()
        mock_response.json = MagicMock(return_value={"message": {"content": "x"}})
        mock_client = AsyncMock()
        mock_client.post = AsyncMock(return_value=mock_response)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)

        dispatch = AsyncMock()
        with (
            patch("httpx.AsyncClient", return_value=mock_client),
            patch("poindexter.services.llm_providers.dispatcher.dispatch_complete", dispatch),
        ):
            await ollama_chat_text("hi", site_config=sc)

        dispatch.assert_not_awaited()

    async def test_httpx_fallback_unwraps_json_envelope(self):
        sc = _StubSiteConfig()
        wrapped = '{"response": "real prose"}'
        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()
        mock_response.json = MagicMock(return_value={"message": {"content": wrapped}})
        mock_client = AsyncMock()
        mock_client.post = AsyncMock(return_value=mock_response)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)

        with patch("httpx.AsyncClient", return_value=mock_client):
            result = await ollama_chat_text("p", site_config=sc)
        assert result == "real prose"


# ---------------------------------------------------------------------------
# maybe_unwrap_json
# ---------------------------------------------------------------------------


class TestMaybeUnwrapJson:
    def test_passes_through_non_json(self):
        assert maybe_unwrap_json("plain prose") == "plain prose"

    def test_unwraps_thought_envelope(self):
        assert maybe_unwrap_json('{"thought": "inner"}') == "inner"

    def test_unwraps_content_envelope(self):
        assert maybe_unwrap_json('{"content": "the post"}') == "the post"

    def test_returns_input_when_envelope_has_no_known_key(self):
        # Unknown shape — leave as-is so the caller can inspect.
        wrapped = '{"unknown_key": "value"}'
        assert maybe_unwrap_json(wrapped) == wrapped

    def test_handles_empty_string(self):
        assert maybe_unwrap_json("") == ""

    def test_unwraps_body_envelope(self):
        # 2026-05-27: the canonical_blog regression. The writer emitted
        # ``{"title": "T", "body": "<actual markdown>"}`` and the previous
        # key list missed it because "body" wasn't listed — leaving the raw
        # JSON envelope in pipeline_versions.content.
        wrapped = '{"title": "Headline", "body": "# Headline\\n\\nProse here."}'
        assert maybe_unwrap_json(wrapped) == "# Headline\n\nProse here."

    def test_unwraps_markdown_fenced_json_envelope(self):
        # Same incident — the model wrapped the envelope in a fenced code
        # block. Before the fix, ``startswith("{")`` was False so the
        # function bailed and returned the fenced envelope verbatim.
        wrapped = (
            "```json\n"
            '{"title": "Headline", "body": "# Real markdown\\n\\nBody."}\n'
            "```"
        )
        assert maybe_unwrap_json(wrapped) == "# Real markdown\n\nBody."

    def test_unwraps_bare_fenced_envelope(self):
        # Some models open with ``` (no language tag) instead of ```json.
        wrapped = (
            "```\n"
            '{"content": "the inner prose"}\n'
            "```"
        )
        assert maybe_unwrap_json(wrapped) == "the inner prose"

    def test_does_not_unwrap_non_json_fence(self):
        # ```python ... ``` blocks must survive — that's real prose
        # the user/writer intended to ship, not an envelope.
        snippet = "```python\nprint('hi')\n```"
        assert maybe_unwrap_json(snippet) == snippet

    def test_body_key_wins_over_title_key(self):
        # The canonical_blog envelope has BOTH "title" and "body".
        # "body" is the document; "title" is metadata. Body wins.
        wrapped = '{"title": "Just the title", "body": "Full markdown post here."}'
        assert maybe_unwrap_json(wrapped) == "Full markdown post here."

    def test_unwraps_markdown_key(self):
        # Some models prefer "markdown" as the prose key, especially when
        # the system prompt mentions markdown explicitly.
        wrapped = '{"markdown": "# Heading\\n\\nProse."}'
        assert maybe_unwrap_json(wrapped) == "# Heading\n\nProse."

    def test_unwraps_post_body_envelope(self):
        # 2026-05-31: the canonical_blog writer emitted
        # ``{"title": ..., "post_body": "<markdown>"}`` — "post_body" wasn't
        # in the key list, so a ```json-fenced variant reached
        # awaiting_approval and rendered as a raw JSON code block in the
        # mobile preview. Both the bare and fenced shapes must unwrap.
        bare = '{"title": "Zero Trust", "post_body": "## Section\\n\\nProse."}'
        assert maybe_unwrap_json(bare) == "## Section\n\nProse."
        fenced = (
            "```json\n"
            '{"title": "Zero Trust", "post_body": "## Section\\n\\nProse."}\n'
            "```"
        )
        assert maybe_unwrap_json(fenced) == "## Section\n\nProse."

    def test_post_body_key_wins_over_post_fragment(self):
        # "post_body" is the full document; the generic "post" fragment key
        # must not shadow it (post_body is listed first).
        wrapped = '{"post": "teaser", "post_body": "Full markdown body."}'
        assert maybe_unwrap_json(wrapped) == "Full markdown body."


class TestStripMarkdownFenceOneLine:
    """poindexter#643: chat_agent kept its own fence strip because it also
    unwrapped a fence written on one line. The shared helper now does."""

    @pytest.mark.parametrize(
        "raw, expected",
        [
            ('```json {"a": 1}```', '{"a": 1}'),
            ('```{"a": 1}```', '{"a": 1}'),
            ('```JSON [1, 2]```', "[1, 2]"),
            ('```jsonc {"a": 1}```', '{"a": 1}'),
        ],
    )
    def test_a_one_line_json_fence_is_unwrapped(self, raw, expected):
        from poindexter.services.llm_text import strip_markdown_fence

        assert strip_markdown_fence(raw) == expected

    @pytest.mark.parametrize("raw", ["```python print(1)```", "```", "```json"])
    def test_anything_else_on_one_line_is_left_alone(self, raw):
        from poindexter.services.llm_text import strip_markdown_fence

        assert strip_markdown_fence(raw) == raw


# ---------------------------------------------------------------------------
# Langfuse usage is recorded once per call
# ---------------------------------------------------------------------------


class TestLangfuseUsageIsRecordedOnce:
    """Langfuse sums usage over every generation in a trace.

    A call LiteLLM handled already has a ``litellm_request`` generation with
    the token counts. If ``ollama_chat_text`` records them too, the trace total
    is doubled: all six ``ollama_chat_text`` traces on prod between 16:01 and
    19:04 UTC on 2026-12-20 held two generations with identical usage
    (3097 in / 383 out twice on a claude-sonnet call).
    """

    @staticmethod
    def _final_observation_kwargs(langfuse_context: MagicMock) -> dict[str, Any]:
        return langfuse_context.update_current_observation.call_args_list[-1].kwargs

    async def test_usage_is_left_to_litellm_when_it_recorded_the_call(self):
        completion = _fake_completion("dispatched")
        completion.raw = {LANGFUSE_USAGE_RECORDED_KEY: True}
        dispatch = AsyncMock(return_value=completion)
        with (
            patch("poindexter.services.llm_providers.dispatcher.dispatch_complete", dispatch),
            patch("poindexter.services.llm_text.langfuse_context") as langfuse_context,
        ):
            await ollama_chat_text("hi", site_config=_StubSiteConfig(), pool=MagicMock())

        final = self._final_observation_kwargs(langfuse_context)
        assert final["output"] == "dispatched"
        assert "usage_details" not in final, (
            "ollama_chat_text recorded usage for a call LiteLLM already recorded: "
            "Langfuse will show this trace's tokens twice"
        )

    @pytest.mark.parametrize("raw", [{}, {LANGFUSE_USAGE_RECORDED_KEY: False}, None])
    async def test_usage_is_kept_when_no_other_generation_has_it(self, raw):
        """A non-LiteLLM provider, or LiteLLM with Langfuse off: this is the only record."""
        completion = _fake_completion("dispatched", prompt_tokens=7, completion_tokens=11)
        completion.raw = raw
        dispatch = AsyncMock(return_value=completion)
        with (
            patch("poindexter.services.llm_providers.dispatcher.dispatch_complete", dispatch),
            patch("poindexter.services.llm_text.langfuse_context") as langfuse_context,
        ):
            await ollama_chat_text("hi", site_config=_StubSiteConfig(), pool=MagicMock())

        final = self._final_observation_kwargs(langfuse_context)
        assert final["usage_details"] == {"input": 7, "output": 11}

    async def test_a_completion_without_a_raw_dict_keeps_usage(self):
        """``_fake_completion`` is a MagicMock: a truthy ``raw.get()`` must not count."""
        dispatch = AsyncMock(return_value=_fake_completion("dispatched"))
        with (
            patch("poindexter.services.llm_providers.dispatcher.dispatch_complete", dispatch),
            patch("poindexter.services.llm_text.langfuse_context") as langfuse_context,
        ):
            await ollama_chat_text("hi", site_config=_StubSiteConfig(), pool=MagicMock())

        assert "usage_details" in self._final_observation_kwargs(langfuse_context)

    async def test_usage_is_kept_on_the_direct_httpx_path(self):
        """No pool means no LiteLLM, so nothing else records the tokens."""
        response = MagicMock()
        response.raise_for_status = MagicMock()
        response.json.return_value = {
            "message": {"content": "direct"},
            "prompt_eval_count": 5,
            "eval_count": 9,
        }
        client = MagicMock()
        client.post = AsyncMock(return_value=response)
        client.__aenter__ = AsyncMock(return_value=client)
        client.__aexit__ = AsyncMock(return_value=None)
        with (
            patch("httpx.AsyncClient", return_value=client),
            patch("poindexter.services.llm_text.langfuse_context") as langfuse_context,
        ):
            await ollama_chat_text("hi", site_config=_StubSiteConfig(), pool=None)

        final = self._final_observation_kwargs(langfuse_context)
        assert final["usage_details"] == {"input": 5, "output": 9}
