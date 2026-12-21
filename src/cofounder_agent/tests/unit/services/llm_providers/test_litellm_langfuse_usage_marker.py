"""LiteLLMProvider says when Langfuse already holds a call's token counts.

With the Langfuse callback registered, LiteLLM writes a ``litellm_request``
generation carrying the call's usage. A caller that wraps the call in its own
``@observe`` generation (``ollama_chat_text``) must not record the same counts
again, because Langfuse sums usage over every generation in a trace. The
provider is the only place that knows whether that generation was written, so
it marks the completion (``Completion.raw[LANGFUSE_USAGE_RECORDED_KEY]``).
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from poindexter.plugins.llm_provider import LANGFUSE_USAGE_RECORDED_KEY
from poindexter.services.llm_providers import litellm_provider
from poindexter.services.llm_providers.litellm_provider import LiteLLMProvider


def _fake_response():
    choice = MagicMock()
    choice.message.content = "hello"
    choice.message.reasoning_content = ""
    choice.finish_reason = "stop"
    response = MagicMock()
    response.choices = [choice]
    response.usage.prompt_tokens = 3
    response.usage.completion_tokens = 1
    response.usage.total_tokens = 4
    response.model_dump.return_value = {}
    return response


async def _complete():
    with patch("litellm.acompletion", new_callable=AsyncMock, return_value=_fake_response()):
        return await LiteLLMProvider().complete(
            messages=[{"role": "user", "content": "hi"}],
            model="anthropic/claude-sonnet-5",
            _provider_config={"allow_paid_base_url": "true"},
        )


@pytest.mark.unit
@pytest.mark.asyncio
async def test_completion_is_marked_when_the_langfuse_callback_is_registered(monkeypatch):
    monkeypatch.setattr(litellm_provider, "_LANGFUSE_CALLBACK_REGISTERED", True)

    completion = await _complete()

    assert completion.raw[LANGFUSE_USAGE_RECORDED_KEY] is True


@pytest.mark.unit
@pytest.mark.asyncio
async def test_completion_is_not_marked_when_langfuse_tracing_is_off(monkeypatch):
    """Tracing off: no ``litellm_request`` generation, so the caller's is the only record."""
    monkeypatch.setattr(litellm_provider, "_LANGFUSE_CALLBACK_REGISTERED", False)

    completion = await _complete()

    assert LANGFUSE_USAGE_RECORDED_KEY not in completion.raw
