"""A ``card`` shot in the renderer: drawn by code, cut on the voice, never judged as a picture."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from poindexter.plugins.media_compositor import CompositionOverlay
from poindexter.schemas.video_shot_list import Shot
from poindexter.services import short_graphics as sg
from poindexter.services.media_compositors.ffmpeg_local import _build_overlay_cmd
from poindexter.services.video_renderers import shot_list_renderer as slr

NUMBER = {"kind": "number", "kicker": "Intel", "figure": "$22B", "label": "in commitments"}


def _shot(idx: int = 0, **kw: Any) -> Shot:
    base: dict[str, Any] = dict(idx=idx, duration_s=5.0, intent="the figure", source="card",
                                card=NUMBER, narration_offset_s=0.0)
    base.update(kw)
    return Shot(**base)


def _kwargs(tmp_path: Any) -> dict[str, Any]:
    return dict(work_dir=tmp_path, image_gen_url="", site_config=None, http_client_factory=None,
                orientation="portrait", canvas=(1080, 1920))


@pytest.fixture
def drawn(monkeypatch):
    """Stub chromium: every graphic is 'drawn' as a small file; records the calls."""
    calls: list[dict[str, Any]] = []

    async def _render(jobs, *, width, height, style, **_kw):
        calls.append({"specs": [j.spec for j in jobs], "size": (width, height)})
        for job in jobs:
            with open(job.output_path, "wb") as fh:
                fh.write(b"png")
        return [True] * len(jobs)

    monkeypatch.setattr(sg, "render_graphics", _render)
    return calls


class TestSchema:
    def test_a_card_shot_needs_a_spec_of_a_known_kind(self):
        with pytest.raises(ValidationError, match="requires a ``card`` spec"):
            Shot(idx=0, duration_s=5, intent="x", source="card", narration_offset_s=0)
        with pytest.raises(ValidationError, match="card kind 'sparkle'"):
            _shot(card={"kind": "sparkle"})
        with pytest.raises(ValidationError, match="overlay kind 'number'"):
            _shot(overlays=[NUMBER])

    def test_cards_of_different_kinds_in_a_row_are_not_a_repeat(self):
        from datetime import datetime, timezone

        from poindexter.schemas.video_shot_list import VideoShotList

        def _list(kinds):
            shots = [
                {"idx": i, "duration_s": 4, "intent": "x", "source": "card", "narration_offset_s": i * 4,
                 "card": {"kind": kind}}
                for i, kind in enumerate(kinds)
            ]
            return VideoShotList.model_validate({
                "aspect": "9:16", "total_duration_s": 4 * len(kinds), "shots": shots,
                "director_model": "format:m", "director_prompt_version": "v",
                "director_decided_at": datetime.now(timezone.utc).isoformat(),
            })

        assert len(_list(["number", "statement", "compare", "catch"]).shots) == 4
        with pytest.raises(ValidationError, match="more than 2 consecutive shots from source='card'"):
            _list(["number", "number", "number"])

    def test_a_frozen_list_without_the_new_fields_still_validates(self):
        shot = Shot(idx=0, duration_s=5, intent="x", source="pexels", query="server", narration_offset_s=0)
        assert shot.card is None and shot.overlays == [] and shot.line is None


class TestCardRender:
    @pytest.mark.asyncio
    async def test_a_card_is_drawn_at_the_frame_size(self, drawn, tmp_path):
        result = await slr._render_one_shot(_shot(), prior_clip=None, **_kwargs(tmp_path))
        assert result.success and result.source == "card" and result.duration_s == 5.0
        assert result.clip_path.endswith("shot_00_card.png")
        assert drawn[0]["size"] == (1080, 1920) and drawn[0]["specs"][0]["figure"] == "$22B"

    @pytest.mark.asyncio
    async def test_without_a_canvas_the_orientation_decides(self, drawn, tmp_path):
        kw = {**_kwargs(tmp_path), "canvas": None, "orientation": "landscape"}
        await slr._render_one_shot(_shot(), prior_clip=None, **kw)
        assert drawn[0]["size"] == (1920, 1080)

    @pytest.mark.asyncio
    async def test_a_refused_spec_fails_the_shot_with_the_reason(self, drawn, tmp_path):
        shot = _shot(card={"kind": "number", "figure": "$600 MILLION"})
        result = await slr._render_one_shot(shot, prior_clip=None, **_kwargs(tmp_path))
        assert not result.success and "'figure' is 12 characters" in result.error
        assert drawn == []

    @pytest.mark.asyncio
    async def test_a_card_chromium_could_not_draw_fails_the_shot(self, monkeypatch, tmp_path):
        async def _none(jobs, **_kw):
            return [False] * len(jobs)

        monkeypatch.setattr(sg, "render_graphics", _none)
        result = await slr._render_one_shot(_shot(), prior_clip=None, **_kwargs(tmp_path))
        assert not result.success and result.error == "number card was not drawn"

    @pytest.mark.asyncio
    async def test_a_photo_card_is_drawn_from_its_local_picture(self, drawn, tmp_path):
        photo = tmp_path / "story.jpg"
        photo.write_bytes(b"jpg")
        shot = _shot(card={"kind": "photo", "name": "Crescent Island", "image_path": str(photo)})
        result = await slr._render_one_shot(shot, prior_clip=None, **_kwargs(tmp_path))
        assert result.success and result.source == "card"
        assert drawn[0]["specs"][0]["image_path"].endswith("shot_00_photo.jpg")

    @pytest.mark.asyncio
    async def test_a_photo_that_cannot_be_had_is_drawn_from_its_prompt(self, drawn, monkeypatch, tmp_path):
        prompts: list[str] = []

        async def _no_reference(*_a, **_kw):
            return False

        async def _image(*, prompt, output_path, **_kw):
            prompts.append(prompt)
            with open(output_path, "wb") as fh:
                fh.write(b"png")
            return True

        monkeypatch.setattr(slr, "_render_reference_still", _no_reference)
        monkeypatch.setattr(slr, "_render_image_gen_image", _image)
        shot = _shot(card={"kind": "photo", "image_path": str(tmp_path / "gone.jpg")},
                     prompt="illustration, a processor on a board")
        result = await slr._render_one_shot(shot, prior_clip=None, **_kwargs(tmp_path))
        assert result.success and result.source == "image_kenburns"
        assert prompts == ["illustration, a processor on a board"] and drawn == []

    @pytest.mark.asyncio
    async def test_a_photo_that_cannot_be_had_and_has_no_prompt_fails(self, drawn, tmp_path):
        shot = _shot(card={"kind": "photo", "image_path": str(tmp_path / "gone.jpg")})
        result = await slr._render_one_shot(shot, prior_clip=None, **_kwargs(tmp_path))
        assert not result.success and "could not be had" in result.error

    def test_type_holds_still_and_a_photo_does_not(self):
        assert slr._is_locked_off(_shot()) is True
        assert slr._is_locked_off(_shot(card={"kind": "photo", "image_path": "/p.jpg"})) is False
        assert slr._is_locked_off(Shot(idx=0, duration_s=5, intent="x", source="pexels",
                                       query="server", narration_offset_s=0)) is False
        assert slr._is_locked_off(None) is False


    @pytest.mark.asyncio
    async def test_a_photo_card_pushes_straight_in(self):
        # A drift to a corner slid the card's layout out of the frame.
        from types import SimpleNamespace

        from poindexter.services.media_compositors.ffmpeg_local import KEN_BURNS_CENTER

        photo = _shot(card={"kind": "photo", "image_path": "/p.jpg"}, prompt="a chip on a desk")
        results = [slr.ShotRenderResult(idx=0, source="card", success=True, clip_path="/w/c.png", duration_s=5)]
        scenes = await slr._scenes_for_plan(
            [(0, 5.0)], results, SimpleNamespace(shots=[photo]), width=1080, height=1920,
        )
        assert scenes[0].ken_burns_variant == KEN_BURNS_CENTER and scenes[0].ken_burns is None


class TestNeverJudgedAsAPicture:
    @pytest.mark.asyncio
    async def test_the_vision_pass_skips_a_card(self, monkeypatch, tmp_path):
        scored: list[str] = []

        async def _score(*, frame_path, **_kw):
            scored.append(str(frame_path))
            return slr.ShotQAResult(score=10.0, reason="garbled text")

        monkeypatch.setattr(slr, "score_shot_frame", _score)
        still = Shot(idx=1, duration_s=5, intent="x", source="image_kenburns", prompt="a chip", narration_offset_s=5)
        states = [
            slr._ShotState(shot=_shot(), is_reused=False, result=slr.ShotRenderResult(
                idx=0, source="card", success=True, clip_path=str(tmp_path / "c.png"), duration_s=5)),
            slr._ShotState(shot=still, is_reused=False, result=slr.ShotRenderResult(
                idx=1, source="image_kenburns", success=True, clip_path=str(tmp_path / "s.png"), duration_s=5)),
        ]
        qa = slr._QAConfig(enabled=True, threshold=60.0, max_retries=1)
        await slr._score_pass(states, qa=qa, site_config=None, pool=None)
        assert scored == [str(tmp_path / "s.png")]
        assert states[0].qa is None


class TestCutOnTheVoice:
    CUES = [(0.0, 3.0, "Intel landed 22 billion."), (3.0, 7.0, "The buyers want two million chips."),
            (7.0, 9.0, "Follow for more.")]

    def _shots(self, lines):
        return [
            _shot(i, line=line, narration_offset_s=float(i * 5)) for i, line in enumerate(lines)
        ]

    def _patch(self, monkeypatch, *, cues=None, duration=9.0, content_end=7.0):
        async def _probe(_path):
            return duration

        monkeypatch.setattr(slr, "_read_caption_cues", lambda _p: list(self.CUES if cues is None else cues))
        monkeypatch.setattr(slr, "_probe_duration_s", _probe)
        monkeypatch.setattr(slr, "_endcard_fit_target", lambda *_a, **_kw: (content_end, 0.0, None))

    async def _align(self, shots):
        return await slr._align_shots_to_lines(
            shots, audio_path="/n.wav", caption_path="/n.srt", site_config=None,
            endcard_cta_text="Follow for more.", narration_fit_hold_s=None,
        )

    @pytest.mark.asyncio
    async def test_shots_take_the_measured_start_of_their_lines(self, monkeypatch):
        self._patch(monkeypatch)
        out = await self._align(self._shots(["Intel landed $22 billion.", "The buyers want 2 million chips."]))
        assert [(s.narration_offset_s, s.duration_s) for s in out] == [(0.0, 3.0), (3.0, 4.0)]

    @pytest.mark.asyncio
    async def test_a_presenter_line_longer_than_one_clip_starts_late(self, monkeypatch):
        cues = [(0.0, 3.0, "Intel landed 22 billion."), (3.0, 9.0, "The buyers want two million chips."),
                (9.0, 12.0, "Orders are not firm."), (12.0, 14.0, "Follow for more.")]
        self._patch(monkeypatch, cues=cues, duration=14.0, content_end=12.0)
        shots = self._shots(["Intel landed $22 billion.", "The buyers want 2 million chips.", "Orders are not firm."])
        shots[1] = Shot(idx=1, duration_s=5.0, intent="who", source="presenter", narration_offset_s=5.0,
                        line="The buyers want 2 million chips.")
        out = await self._align(shots)
        budget = slr.presenter_window_budget_s(None)
        assert budget is not None and budget < 6.0
        # The presenter's window is one clip long and ends where the line ends;
        # the card before her holds, and the card after starts on its own line.
        assert budget - 0.001 <= out[1].duration_s <= budget
        assert out[1].narration_offset_s + out[1].duration_s == pytest.approx(9.0)
        assert out[0].duration_s == pytest.approx(9.0 - out[1].duration_s)
        assert (out[2].narration_offset_s, out[2].duration_s) == (9.0, 3.0)

    @pytest.mark.asyncio
    async def test_a_card_holds_a_second_into_the_presenters_line(self, monkeypatch):
        cues = [(0.0, 3.0, "Intel landed 22 billion."), (3.0, 7.0, "The buyers want two million chips."),
                (7.0, 10.0, "Orders are not firm."), (10.0, 12.0, "Follow for more.")]
        self._patch(monkeypatch, cues=cues, duration=12.0, content_end=10.0)
        shots = self._shots(["Intel landed $22 billion.", "The buyers want 2 million chips.", "Orders are not firm."])
        shots[1] = Shot(idx=1, duration_s=5.0, intent="who", source="presenter", narration_offset_s=5.0,
                        line="The buyers want 2 million chips.")
        out = await self._align(shots)
        # The number stays up for a slow reader; the card after is on its line.
        assert [(s.narration_offset_s, s.duration_s) for s in out] == [(0.0, 4.0), (4.0, 3.0), (7.0, 3.0)]

    @pytest.mark.asyncio
    async def test_a_list_without_lines_keeps_its_plan(self, monkeypatch):
        self._patch(monkeypatch)
        shots = self._shots(["Intel landed $22 billion.", ""])
        assert await self._align(shots) is shots

    @pytest.mark.asyncio
    async def test_no_caption_track_keeps_the_plan(self, monkeypatch):
        self._patch(monkeypatch, cues=[])
        shots = self._shots(["Intel landed $22 billion.", "The buyers want 2 million chips."])
        assert await self._align(shots) is shots


class TestOverlays:
    @pytest.mark.asyncio
    async def test_overlays_are_drawn_and_placed_in_their_shots_window(self, drawn, monkeypatch, tmp_path):
        monkeypatch.setattr(slr, "_read_caption_cues", lambda _p: [(4.0, 6.0, "they want two million chips")])
        tag = {"kind": "tag", "main": "want 2M+ chips", "accent": "2M+", "on": "want"}
        shots = [_shot(0), Shot(idx=1, duration_s=5, intent="who", source="presenter",
                                narration_offset_s=4, overlays=[tag])]
        rendered = [slr.ShotRenderResult(idx=0, source="card", success=True, clip_path="a", duration_s=4),
                    slr.ShotRenderResult(idx=1, source="presenter", success=True, clip_path="b", duration_s=5)]
        out = await slr._timed_overlays(
            shots, [(0, 4.0), (1, 5.0)], rendered, caption_path="/n.srt", work_dir=tmp_path,
            site_config=None, width=1080, height=1920,
        )
        assert len(out) == 1 and isinstance(out[0], CompositionOverlay)
        assert out[0].start_s == pytest.approx(4.3, abs=0.01)  # "want" is the 2nd of 5 words in 4.0-6.0, a beat early
        assert out[0].end_s == 8.85 and out[0].fade_s == 0.25
        assert drawn[0]["size"] == (1080, 1920)

    @pytest.mark.asyncio
    async def test_a_list_with_no_overlays_draws_nothing(self, drawn, tmp_path):
        rendered = [slr.ShotRenderResult(idx=0, source="card", success=True, clip_path="a", duration_s=4)]
        out = await slr._timed_overlays(
            [_shot(0)], [(0, 4.0)], rendered, caption_path=None, work_dir=tmp_path,
            site_config=None, width=1080, height=1920,
        )
        assert out == [] and drawn == []

    def test_the_overlay_pass_times_each_layer_and_keeps_the_audio(self):
        cmd = _build_overlay_cmd(
            binary="ffmpeg", video_in="in.mp4", fps=30, encoder="libx264", preset="fast", crf=20,
            loglevel="error", output_path="out.mp4",
            overlays=[CompositionOverlay("a.png", 4.3, 8.85), CompositionOverlay("b.png", 10.0, 12.0, fade_s=0)],
        )
        graph = cmd[cmd.index("-filter_complex") + 1]
        assert cmd.count("-loop") == 2 and "a.png" in cmd and "b.png" in cmd
        assert "[1:v]format=rgba,fade=t=in:st=4.300:d=0.250:alpha=1[o1]" in graph
        assert "[0:v][o1]overlay=0:0:shortest=1:enable='between(t,4.300,8.850)'[v1]" in graph
        assert "[2:v]format=rgba[o2]" in graph and "[v1][o2]overlay" in graph
        assert cmd[cmd.index("-map") + 1] == "[v2]" and "0:a?" in cmd and cmd[-1] == "out.mp4"
        assert cmd[cmd.index("-c:a") + 1] == "copy"
