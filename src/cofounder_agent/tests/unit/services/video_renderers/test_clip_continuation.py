"""A video clip shorter than its scene plays ONCE, then continues on its final frame.

The compositor feeds any short clip through ``-stream_loop -1``. A hero clip
is 81 frames at 16 fps (~5.06 s), so in an 18 s scene it played three and a
half times: the "single shot repeating" the operator flagged on 2026-09-23.
``_scenes_for_plan`` splits such a slot into the clip once plus a slow centred
push on its last frame. Scenes are concatenated with hard cuts (no overlap),
so the split must preserve every slot's duration exactly or the narration
drifts.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from poindexter.services.media_compositors.ffmpeg_local import KEN_BURNS_CENTER
from poindexter.services.video_renderers import shot_list_renderer as slr

pytestmark = [pytest.mark.unit, pytest.mark.asyncio]


def _results(*specs: tuple[str, str]) -> list[slr.ShotRenderResult]:
    return [
        slr.ShotRenderResult(idx=i, source=source, success=True, clip_path=path)
        for i, (source, path) in enumerate(specs)
    ]


def _shot_list(n: int, prompt: str = "flat vector illustration, a data centre at night"):
    return SimpleNamespace(shots=[SimpleNamespace(prompt=prompt) for _ in range(n)])


class _Calls:
    def __init__(self, clip_s: float | None = 5.06, still: str | None = "auto"):
        self.clip_s, self.still = clip_s, still
        self.probed: list[str] = []
        self.grabbed: list[str] = []

    async def probe(self, path: str) -> float | None:
        self.probed.append(path)
        return self.clip_s

    async def grab(self, path: str, *, width: int, height: int) -> str | None:
        self.grabbed.append(path)
        return path.replace(".mp4", "_lastframe.png") if self.still == "auto" else self.still


async def _scenes(plan, results, calls, n=None):
    return await slr._scenes_for_plan(
        plan, results, _shot_list(n or len(results)), width=1920, height=1080,
        probe=calls.probe, grab=calls.grab,
    )


async def test_a_short_hero_plays_once_then_continues_on_its_last_frame():
    calls = _Calls(clip_s=5.06)
    scenes = await _scenes([(0, 18.0)], _results(("generative", "/w/shot_00.mp4")), calls)

    clip, still = scenes
    assert (clip.clip_path, clip.duration_s, clip.hold_last_frame) == ("/w/shot_00.mp4", 5.06, True)
    assert still.clip_path == "/w/shot_00_lastframe.png"
    assert still.ken_burns_variant == KEN_BURNS_CENTER
    # Hard-cut concat: the slot's time must survive the split exactly.
    assert clip.duration_s + still.duration_s == pytest.approx(18.0)


async def test_short_stock_footage_is_continued_too():
    calls = _Calls(clip_s=8.0)
    scenes = await _scenes([(0, 14.0)], _results(("pexels", "/w/shot_00_pexels.mp4")), calls)
    assert [s.duration_s for s in scenes] == [8.0, 6.0]


async def test_a_clip_that_fills_its_slot_stays_one_scene():
    calls = _Calls(clip_s=18.0)
    scenes = await _scenes([(0, 18.0)], _results(("pexels", "/w/p.mp4")), calls)
    assert len(scenes) == 1 and scenes[0].duration_s == 18.0
    assert calls.grabbed == []


async def test_a_sliver_of_overhang_holds_the_final_frame_never_loops():
    # 2026-09-24: 5.000 s hero clips in 5.333 s Short slots fell through to
    # the compositor's -stream_loop and snapped back to frame 0 for 0.33 s.
    calls = _Calls(clip_s=5.0)
    scenes = await _scenes([(0, 5.333)], _results(("generative", "/w/g.mp4")), calls)
    assert len(scenes) == 1
    assert scenes[0].hold_last_frame is True and scenes[0].duration_s == 5.333
    assert calls.grabbed == []


async def test_stills_are_never_probed():
    calls = _Calls()
    scenes = await _scenes([(0, 12.0)], _results(("image_kenburns", "/w/shot_00.png")), calls)
    assert len(scenes) == 1 and calls.probed == []


async def test_a_presenter_clip_keeps_holding_its_last_frame():
    calls = _Calls()
    scenes = await _scenes([(0, 9.0)], _results(("presenter", "/w/presenter_0.mp4")), calls)
    assert len(scenes) == 1 and scenes[0].hold_last_frame is True
    assert calls.probed == []


async def test_a_failed_grab_or_probe_keeps_one_scene_that_holds_rather_than_loops():
    for calls in (_Calls(still=None), _Calls(clip_s=None)):
        scenes = await _scenes([(0, 18.0)], _results(("generative", "/w/g.mp4")), calls)
        assert len(scenes) == 1 and scenes[0].duration_s == 18.0
        assert scenes[0].hold_last_frame is True


async def test_stills_never_get_a_hold():
    scenes = await _scenes([(0, 12.0)], _results(("image_kenburns", "/w/s.png")), _Calls())
    assert scenes[0].hold_last_frame is False


async def test_a_cycled_plan_probes_and_grabs_each_clip_once():
    calls = _Calls(clip_s=5.0)
    plan = [(0, 12.0), (1, 6.0), (0, 12.0)]
    results = _results(("generative", "/w/a.mp4"), ("image_kenburns", "/w/b.png"))
    scenes = await _scenes(plan, results, calls)
    assert calls.probed == ["/w/a.mp4"] and calls.grabbed == ["/w/a.mp4"]
    assert len(scenes) == 5
    assert sum(s.duration_s for s in scenes) == pytest.approx(30.0)


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg on PATH")
async def test_the_last_frame_is_fitted_like_the_compositor_fits_the_clip(tmp_path):
    clip = str(tmp_path / "hero.mp4")
    # An 832x480 clip, the hero plate: a near fit, so it fills 1920x1080 when
    # a small trim is allowed and gets side bars when it is not.
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
         "color=white:size=832x480:rate=16:duration=2", "-pix_fmt", "yuv420p", clip],
        check=True,
    )
    from PIL import Image

    for trim, bar in ((0.0, True), (5.0, False)):
        still = await slr._last_frame_still(clip, width=1920, height=1080, max_trim_pct=trim)
        assert still and os.path.getsize(still) > 0
        with Image.open(still) as img:
            assert img.size == (1920, 1080)
            assert (img.getpixel((5, 540))[:3] == (0, 0, 0)) is bar


async def test_the_continuation_still_gets_the_same_trim_as_the_clip(monkeypatch):
    # A still fitted differently from the clip it continues would jump at the cut.
    seen: list[float] = []

    async def _grab(path, *, width, height, max_trim_pct):
        seen.append(max_trim_pct)
        return "/w/last.png"

    monkeypatch.setattr(slr, "_last_frame_still", _grab)
    await slr._scenes_for_plan(
        [(0, 18.0)], _results(("generative", "/w/a.mp4")), _shot_list(1), width=1920, height=1080,
        probe=_Calls(clip_s=5.0).probe, max_trim_pct=5.0,
    )
    assert seen == [5.0]


# ---------------------------------------------------------------------------
# A slot that resolves to the PREVIOUS clip (holdover, pexels miss, a shot QA
# could not rescue) runs on from that shot instead of replaying it. The
# f555bedc long video (2026-09-24) showed three 11 s repeats of this kind.
# ---------------------------------------------------------------------------


async def test_a_holdover_of_a_still_runs_on_as_one_longer_shot():
    calls = _Calls()
    results = _results(("image_kenburns", "/w/s5.png"), ("pexels", "/w/s5.png"))
    scenes = await _scenes([(0, 12.0), (1, 10.5)], results, calls)
    assert len(scenes) == 1
    assert scenes[0].clip_path == "/w/s5.png" and scenes[0].duration_s == pytest.approx(22.5)


async def test_a_repeated_video_clip_plays_once_then_continues():
    calls = _Calls(clip_s=5.0)
    results = _results(("generative", "/w/hero.mp4"), ("pexels", "/w/hero.mp4"))
    scenes = await _scenes([(0, 5.3), (1, 5.3)], results, calls)
    # One slot of 10.6 s: the clip once, then its last frame, never a replay.
    assert [s.clip_path for s in scenes] == ["/w/hero.mp4", "/w/hero_lastframe.png"]
    assert sum(s.duration_s for s in scenes) == pytest.approx(10.6)


async def test_the_same_clip_apart_is_not_merged():
    calls = _Calls(clip_s=30.0)
    results = _results(("pexels", "/w/a.mp4"), ("image_kenburns", "/w/b.png"))
    scenes = await _scenes([(0, 6.0), (1, 6.0), (0, 6.0)], results, calls)
    assert [s.clip_path for s in scenes] == ["/w/a.mp4", "/w/b.png", "/w/a.mp4"]


async def test_merging_keeps_the_total_duration():
    from poindexter.services.video_renderers.shot_list_renderer import _merge_repeated_slots

    results = _results(("image_kenburns", "/w/a.png"), ("pexels", "/w/a.png"),
                       ("image_kenburns", "/w/b.png"), ("holdover", "/w/b.png"))
    plan = [(0, 4.0), (1, 3.0), (2, 5.0), (3, 0.5)]
    merged = _merge_repeated_slots(plan, results)
    assert merged == [(0, 7.0), (2, 5.5)]
    assert sum(d for _, d in merged) == pytest.approx(sum(d for _, d in plan))
