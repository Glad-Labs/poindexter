"""The pre-still reclaim must reach every media sidecar except the one it needs.

``_clear_wan_for_stills`` used to name two sidecars, wan and ComfyUI. A news
Short generates its music bed right before the render, and Stable Audio keeps
~11 GB on the card afterwards, so image-gen's ~18 GB load hit ``CUDA out of
memory`` and every image-gen-family shot substituted: 4 of 4 news Shorts on
2026-12-20 and 12-21. The function now runs the scheduler's shared ladder.

The rung set here is derived from the scheduler, so a rung added to the
ladder later is covered without touching this file.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from poindexter.services.gpu_scheduler import gpu
from poindexter.services.video_renderers import shot_list_renderer as slr
from tests.unit._gpu_isolation import make_reclaim_rungs_inert, reclaim_rung_names

# Rungs the still phase must not fire: the stills use image-gen, and the
# render evicts Ollama itself before this point.
_NOT_FIRED = {"_unload_image_gen", "_unload_ollama_models"}


def _shot(source: str) -> SimpleNamespace:
    return SimpleNamespace(source=source)


def _site_config(enabled: bool = True) -> MagicMock:
    sc = MagicMock()
    sc.get_bool.return_value = enabled
    return sc


@pytest.fixture
def rungs(monkeypatch) -> dict[str, AsyncMock]:
    return make_reclaim_rungs_inert(monkeypatch)


@pytest.mark.unit
def test_the_scheduler_still_has_the_rungs_this_file_reasons_about():
    names = set(reclaim_rung_names())
    assert _NOT_FIRED <= names
    assert {"_unload_stable_audio", "_unload_wan", "_unload_comfyui"} <= names


@pytest.mark.unit
@pytest.mark.asyncio
@pytest.mark.parametrize("source", ["image_gen", "image_kenburns", *sorted(slr._HERO_SOURCES)])
async def test_every_media_rung_but_image_gen_fires_before_stills(rungs, source):
    await slr._clear_wan_for_stills([_shot("pexels"), _shot(source)], _site_config())

    fired = {name for name, mock in rungs.items() if mock.await_count}
    assert fired == set(rungs) - _NOT_FIRED


@pytest.mark.unit
@pytest.mark.asyncio
async def test_stable_audio_and_wan_are_asked_to_exit_and_comfyui_is_not(rungs):
    # A soft unload of stable-audio freed 3 MiB of the 10.96 GiB it held
    # (poindexter#999); only the hard rung returns the memory. ComfyUI is the
    # opposite: a hard rung can queue a restart under a prompt in flight.
    await slr._clear_wan_for_stills([_shot("image_gen")], _site_config())

    assert rungs["_unload_stable_audio"].await_args.kwargs == {"hard": True}
    assert rungs["_unload_wan"].await_args.kwargs == {"hard": True}
    assert rungs["_unload_comfyui"].await_args.kwargs == {"hard": False}


@pytest.mark.unit
@pytest.mark.asyncio
async def test_a_list_with_no_image_gen_work_reclaims_nothing(rungs):
    await slr._clear_wan_for_stills([_shot("pexels"), _shot("holdover")], _site_config())
    assert not any(mock.await_count for mock in rungs.values())


@pytest.mark.unit
@pytest.mark.asyncio
async def test_the_operator_switch_turns_the_reclaim_off(rungs):
    await slr._clear_wan_for_stills([_shot("image_gen")], _site_config(enabled=False))
    assert not any(mock.await_count for mock in rungs.values())


@pytest.mark.unit
@pytest.mark.asyncio
async def test_a_failing_ladder_never_stops_the_render(monkeypatch, rungs):
    monkeypatch.setitem(
        gpu.__dict__, "reclaim_render_vram", AsyncMock(side_effect=RuntimeError("boom"))
    )
    await slr._clear_wan_for_stills([_shot("image_gen")], _site_config())
