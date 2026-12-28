"""A cloud model missing from LiteLLM's model list still works and still costs.

LiteLLM downloads the list from GitHub at process start. When that fails, or a
call beats it, a model newer than the bundled copy is unknown: LiteLLM sends it
``temperature``, which newer Claude models refuse with a 400, and prices the
call at $0, which the spend cap then never sees.
"""

from __future__ import annotations

import types
from unittest.mock import AsyncMock, patch

import pytest

from poindexter.services.llm_providers import litellm_provider as mod
from poindexter.services.llm_providers.dispatcher import _FLAT_FOLDED_CONFIG_KEYS

MODEL = "anthropic/claude-from-next-year"
REFUSAL = "AnthropicException - `temperature` is deprecated for this model."
MESSAGES = [{"role": "user", "content": "hi"}]


class _BadRequest(Exception):
    status_code = 400


def _response(cost: float | None = 0.0) -> types.SimpleNamespace:
    return types.SimpleNamespace(
        choices=[types.SimpleNamespace(
            message=types.SimpleNamespace(content="ready", tool_calls=None),
            finish_reason="stop",
        )],
        usage=types.SimpleNamespace(
            prompt_tokens=1500, completion_tokens=500, total_tokens=2000,
        ),
        _hidden_params={"response_cost": cost},
    )


@pytest.fixture(autouse=True)
def _fresh_process(monkeypatch):
    monkeypatch.setattr(mod, "_REFUSED_SAMPLING_PARAMS", {})
    monkeypatch.setattr(mod, "_UNPRICED_REPORTED", set())


@pytest.fixture
def findings(monkeypatch):
    seen: list[dict] = []
    monkeypatch.setattr(
        "poindexter.utils.findings.emit_finding", lambda **kw: seen.append(kw),
    )
    return seen


async def _complete(acompletion, model=MODEL, config=None, **kwargs):
    with patch("litellm.acompletion", acompletion):
        return await mod.LiteLLMProvider().complete(
            MESSAGES, model, _provider_config={"allow_paid_base_url": True, **(config or {})},
            **kwargs,
        )


@pytest.mark.unit
class TestRefusedSamplingParam:
    async def test_retries_once_without_it(self, findings):
        call = AsyncMock(side_effect=[_BadRequest(REFUSAL), _response()])
        result = await _complete(call, temperature=0.2, max_tokens=20)
        assert result.text == "ready"
        assert "temperature" not in call.await_args.kwargs
        assert call.await_args.kwargs["max_tokens"] == 20

    async def test_later_calls_leave_it_out_from_the_start(self, findings):
        await _complete(
            AsyncMock(side_effect=[_BadRequest(REFUSAL), _response()]), temperature=0.2,
        )
        second = AsyncMock(return_value=_response())
        await _complete(second, temperature=0.2)
        assert second.await_count == 1
        assert "temperature" not in second.await_args.kwargs

    @pytest.mark.parametrize(
        "error",
        [
            _BadRequest("temperature: input should be less than or equal to 1"),
            _BadRequest("`tools` is not supported for this model."),
            RuntimeError(REFUSAL),
        ],
        ids=["bad-value", "another-param", "not-a-400"],
    )
    async def test_other_errors_still_raise(self, error):
        call = AsyncMock(side_effect=error)
        with pytest.raises(type(error)):
            await _complete(call, temperature=0.2)
        assert call.await_count == 1

    async def test_drop_params_off_means_fail(self):
        call = AsyncMock(side_effect=_BadRequest(REFUSAL))
        with pytest.raises(_BadRequest):
            await _complete(call, config={"drop_params": False}, temperature=0.2)
        assert call.await_count == 1

    async def test_stream_retries_too(self):
        async def _chunks():
            yield types.SimpleNamespace(choices=[types.SimpleNamespace(
                delta=types.SimpleNamespace(content="ready"), finish_reason="stop",
            )])

        call = AsyncMock(side_effect=[_BadRequest(REFUSAL), _chunks()])
        with patch("litellm.acompletion", call):
            tokens = [t async for t in mod.LiteLLMProvider().stream(
                MESSAGES, MODEL, temperature=0.2,
                _provider_config={"allow_paid_base_url": True},
            )]
        assert [t.text for t in tokens] == ["ready"]
        assert "temperature" not in call.await_args.kwargs


@pytest.mark.unit
class TestUnpricedModel:
    @pytest.mark.parametrize("reported", [0.0, None])
    async def test_is_estimated_and_reported_once(self, findings, reported):
        call = AsyncMock(return_value=_response(reported))
        for _ in range(2):
            result = await _complete(call)
            assert result.raw["response_cost"] == pytest.approx(0.02)
        assert [f["kind"] for f in findings] == ["llm_price_unknown"]

    async def test_uses_the_flat_setting(self, findings):
        assert "unpriced_cost_per_1k_usd" in _FLAT_FOLDED_CONFIG_KEYS
        result = await _complete(
            AsyncMock(return_value=_response()), config={"unpriced_cost_per_1k_usd": "0.05"},
        )
        assert result.raw["response_cost"] == pytest.approx(0.1)

    async def test_a_model_listed_as_free_stays_free(self, findings):
        with patch.dict("litellm.model_cost", {MODEL: {"input_cost_per_token": 0}}):
            result = await _complete(AsyncMock(return_value=_response()))
        assert result.raw["response_cost"] == 0
        assert findings == []

    async def test_a_known_price_is_left_alone(self, findings):
        result = await _complete(AsyncMock(return_value=_response(0.0123)))
        assert result.raw["response_cost"] == pytest.approx(0.0123)
        assert findings == []

    async def test_a_local_model_is_never_estimated(self, findings):
        result = await _complete(
            AsyncMock(return_value=_response()), model="ollama/some-local-model:7b",
            config={"api_base": "http://localhost:11434", "coldload_reclaim_enabled": False},
        )
        assert not result.raw.get("response_cost")
        assert findings == []
