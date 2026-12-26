"""_budget_inputs resolves the gpu_vram_total_gb 'auto' sentinel via GPURegistry."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from poindexter.services.llm_providers import dispatcher
from poindexter.services.site_config import SiteConfig


def _container(settings: dict, *, detected: float | None):
    c = MagicMock()
    c.site_config = SiteConfig(initial_config=settings)
    c.gpu_registry = MagicMock()
    c.gpu_registry.total_vram_gb = AsyncMock(return_value=detected)
    return c


@pytest.mark.asyncio
async def test_auto_uses_detected_pool():
    container = _container({"gpu_vram_total_gb": "auto"}, detected=55.8)
    with patch("poindexter.services.container_registry.get_container", return_value=container):
        total, reserve, _kv = await dispatcher._budget_inputs({})
    assert total == pytest.approx(55.8)
    assert reserve == 3.0


@pytest.mark.asyncio
async def test_explicit_number_overrides_and_skips_detection():
    container = _container({"gpu_vram_total_gb": "48"}, detected=55.8)
    with patch("poindexter.services.container_registry.get_container", return_value=container):
        total, _reserve, _kv = await dispatcher._budget_inputs({})
    assert total == 48.0
    container.gpu_registry.total_vram_gb.assert_not_awaited()


@pytest.mark.asyncio
async def test_detection_fail_uses_fallback_and_emits_finding():
    container = _container(
        {"gpu_vram_total_gb": "auto", "gpu_vram_autodetect_fallback_gb": "24"},
        detected=None,
    )
    with patch("poindexter.services.container_registry.get_container", return_value=container), \
         patch("poindexter.utils.findings.emit_finding") as mock_emit:
        total, _reserve, _kv = await dispatcher._budget_inputs({})
    assert total == 24.0
    mock_emit.assert_called_once()
    assert mock_emit.call_args.kwargs["kind"] == "vram_autodetect_failed"


_TWO_CARDS = {
    "gpu_vram_total_gb": "auto",
    "gpu_lock_per_device_enabled": "true",
    "gpu_lock_scopes": '{"render": [0], "qa_judge": [1], "llm_primary": [0]}',
    "ollama_base_url": "http://host.docker.internal:11434",
    "ollama_vision_base_url": "http://host.docker.internal:11435",
}
_ROUTES = {
    "api_base": "http://host.docker.internal:11434",
    "model_api_base_overrides": {"ollama/judge:30b": "http://host.docker.internal:11435"},
}


@pytest.mark.parametrize(
    ("overrides", "model", "cards"),
    [
        ({}, "ollama/writer:31b", frozenset({0})),
        ({}, "ollama/judge:30b", frozenset({1})),
        # An unpinned Ollama can shard across cards, so the box is the budget.
        ({"gpu_lock_per_device_enabled": "false"}, "ollama/writer:31b", None),
        ({"gpu_lock_scopes": '{"render": [0]}'}, "ollama/writer:31b", None),
    ],
)
@pytest.mark.asyncio
async def test_auto_budgets_the_cards_that_serve_the_model(overrides, model, cards):
    """A 32 GB card budgeted at 56 GB never clamps, whatever is asked of it."""
    container = _container({**_TWO_CARDS, **overrides}, detected=31.8)
    with patch("poindexter.services.container_registry.get_container", return_value=container):
        total, _reserve, _kv = await dispatcher._budget_inputs(_ROUTES, model)
    assert total == 31.8
    container.gpu_registry.total_vram_gb.assert_awaited_once_with(cards)


@pytest.mark.asyncio
async def test_unset_cache_type_counts_as_ollamas_own_default():
    container = _container({"gpu_vram_total_gb": "32"}, detected=None)
    with patch("poindexter.services.container_registry.get_container", return_value=container):
        _total, _reserve, kv = await dispatcher._budget_inputs({})
    assert kv == 2.0  # f16
