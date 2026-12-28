"""No hands in a presenter shot: the measurement, and what the renderer does about one."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from PIL import Image, ImageDraw

from poindexter.schemas.video_shot_list import Shot
from poindexter.services.video_renderers import presenter_hands as ph
from poindexter.services.video_renderers import shot_list_renderer as slr

SKIN = (224, 172, 150)
JACKET = (12, 12, 16)
W, H = 240, 416


def _portrait(*, neck_to: float = 0.6) -> Image.Image:
    """Dark studio, a face and neck down to ``neck_to`` of the height, a dark jacket below."""
    img = Image.new("RGB", (W, H), JACKET)
    draw = ImageDraw.Draw(img)
    draw.ellipse((70, 60, 170, 200), fill=SKIN)
    draw.rectangle((100, 190, 140, int(H * neck_to) - 1), fill=SKIN)
    return img


def _with_hand(top: float, *, width: int = 40) -> Image.Image:
    img = _portrait()
    ImageDraw.Draw(img).rectangle((150, int(H * top), 150 + width - 1, H - 1), fill=SKIN)
    return img


class TestReading:
    def test_a_clip_with_no_hand_reads_zero(self):
        reading = ph.read_frames([_portrait()] * 5, _portrait())
        assert reading.applicable and reading.worst_pct == 0.0 and reading.top == 1.0
        assert reading.neckline == pytest.approx(0.6, abs=0.01)
        assert reading.crop_needed() == 0.0

    def test_a_fingertip_at_the_bottom_edge_is_seen_and_says_how_much_to_cut(self):
        frames = [_portrait(), _portrait(), _with_hand(0.95, width=12), _portrait()]
        reading = ph.read_frames(frames, _portrait(), fps=10.0)
        assert reading.applicable and reading.worst_pct > 0.1
        assert reading.at_s == 0.2
        assert reading.top == pytest.approx(0.95, abs=0.01)
        # The hand's height plus a little room.
        assert reading.crop_needed() == pytest.approx(0.05 + ph.CROP_PAD, abs=0.01)

    def test_a_gesture_at_chest_height_needs_far_more_cut(self):
        reading = ph.read_frames([_portrait(), _with_hand(0.75)], _portrait())
        assert reading.worst_pct > 5.0 and reading.crop_needed() > 0.25

    def test_the_highest_point_is_taken_over_every_frame(self):
        frames = [_with_hand(0.95), _with_hand(0.85), _with_hand(0.9)]
        assert ph.read_frames(frames, _portrait()).top == pytest.approx(0.85, abs=0.01)

    def test_a_nod_that_moves_the_neck_is_not_a_hand(self):
        # The neck reaches 4% lower than in the portrait: inside the margin.
        assert ph.read_frames([_portrait(neck_to=0.64)], _portrait()).worst_pct == 0.0

    def test_a_face_that_fills_the_frame_cannot_be_judged(self):
        close_up = Image.new("RGB", (W, H), SKIN)
        assert ph.read_frames([close_up] * 3, close_up).applicable is False

    def test_a_portrait_with_no_skin_tone_cannot_be_judged(self):
        robot = Image.new("RGB", (W, H), (40, 90, 200))
        assert ph.neckline_of(robot) is None
        assert ph.read_frames([robot], robot).applicable is False

    def test_no_frames_is_not_applicable(self):
        assert ph.read_frames([]).applicable is False

    def test_the_portrait_is_the_reference_because_a_hand_can_be_up_from_the_start(self):
        frames = [_with_hand(0.8)] * 3
        # Measured against its own first frame the hand IS the baseline.
        assert ph.read_frames(frames).applicable is False
        assert ph.read_frames(frames, _portrait()).worst_pct > 1.0


def _close_up(*, sway: int = 0, hand_top: float | None = None) -> Image.Image:
    """A face that fills the frame: the neck runs off the bottom, dark hair and jacket either side."""
    img = Image.new("RGB", (W, H), JACKET)
    draw = ImageDraw.Draw(img)
    draw.ellipse((40 + sway, 30, 200 + sway, 300), fill=SKIN)
    draw.rectangle((80 + sway, 280, 160 + sway, H - 1), fill=SKIN)
    if hand_top is not None:
        draw.rectangle((180, int(H * hand_top), W - 1, H - 1), fill=SKIN)
    return img


class TestCloseUp:
    def test_a_hand_beside_the_neck_is_seen_and_says_how_much_to_cut(self):
        reading = ph.read_frames([_close_up(), _close_up(hand_top=0.86)], _close_up())
        assert reading.applicable and reading.worst_pct > 1.0 and reading.at_s == 0.1
        assert reading.crop_needed() == pytest.approx(0.14 + ph.CROP_PAD, abs=0.01)

    def test_a_clean_close_up_reads_zero_even_when_the_head_moves(self):
        reading = ph.read_frames([_close_up(), _close_up(sway=10), _close_up(sway=-10)], _close_up())
        assert reading.applicable and reading.worst_pct == 0.0 and reading.crop_needed() == 0.0

    def test_without_the_portrait_it_is_not_judged(self):
        # The first frame cannot say which skin is the portrait's own.
        assert ph.read_frames([_close_up(hand_top=0.86)] * 2).applicable is False


class TestClipIO:
    @pytest.mark.asyncio
    async def test_a_clip_whose_frames_cannot_be_had_reads_as_unknown(self, tmp_path):
        assert await ph.probe_clip(str(tmp_path / "missing.mp4")) is None

    def test_the_reference_is_cut_about_its_centre_like_the_speech_model_cuts_it(self, tmp_path):
        wide = Image.new("RGB", (1024, 576), JACKET)
        ImageDraw.Draw(wide).rectangle((412, 100, 612, 575), fill=SKIN)
        path = tmp_path / "wide.png"
        wide.save(path)
        fitted = ph.fit_reference(str(path), (W, H))
        assert fitted.size == (W, H)
        # The middle third of a wide picture, in a tall frame, is nearly all skin.
        assert ph.neckline_of(fitted) == 1.0
        assert ph.fit_reference(str(tmp_path / "nope.png"), (W, H)) is None

    @pytest.mark.asyncio
    async def test_the_cut_keeps_the_shape_and_the_top_of_the_frame(self, monkeypatch, tmp_path):
        seen: list[list[str]] = []

        class _Proc:
            returncode = 0

            async def communicate(self):
                return b"", b""

        async def _exec(*args, **_kw):
            seen.append([str(a) for a in args])
            Path(args[-1]).write_bytes(b"mp4")
            return _Proc()

        monkeypatch.setattr(ph.asyncio, "create_subprocess_exec", _exec)
        out = tmp_path / "cut.mp4"
        assert await ph.crop_bottom("/w/clip.mp4", str(out), 0.08, width=480, height=832) is True
        vf = seen[0][seen[0].index("-vf") + 1]
        # 92% of each side, taken from the top and the middle, back to full size.
        assert "iw*0.9200" in vf and "ih*0.9200" in vf and ":(iw-ow)/2:0," in vf and vf.endswith("scale=480:832")


def _shot() -> Shot:
    return Shot(idx=5, duration_s=4.0, intent="the takeaway", source="presenter", narration_offset_s=28.0)


class _Ladder:
    """Stubs for the measurement, the cut and the draw; records what was asked."""

    def __init__(self, monkeypatch, readings: dict[str, Any], *, crop_ok: bool = True, draw_ok: bool = True):
        self.readings, self.draws, self.crops, self.findings = readings, [], [], []
        self.draw_ok = draw_ok

        async def _probe(path, *, reference_path=None):
            return self.readings.get(Path(path).name)

        async def _crop(src, dst, share, *, width, height):
            self.crops.append((Path(src).name, Path(dst).name, round(share, 3)))
            return crop_ok

        async def _fetch(url, dest, _factory):
            return str(dest)

        monkeypatch.setattr(ph, "probe_clip", _probe)
        monkeypatch.setattr(ph, "crop_bottom", _crop)
        monkeypatch.setattr(slr, "_fetch_presenter_portrait", _fetch)
        monkeypatch.setattr(slr, "emit_finding", lambda **kw: self.findings.append(kw))

    async def draw(self, image_path: str, output_path: str) -> tuple[bool, str]:
        self.draws.append((Path(image_path).name, Path(output_path).name))
        return (True, "") if self.draw_ok else (False, "comfyui down")

    async def run(self, tmp_path, *, close_up_url: str = "https://cdn/wide.webp", site_config: Any = None) -> str:
        out = await slr._keep_hands_out(
            _shot(), str(tmp_path / "presenter_5.mp4"), portrait=str(tmp_path / "presenter_presenter.png"),
            draw=self.draw, close_up_url=close_up_url, work_dir=tmp_path, site_config=site_config,
            http_client_factory=None, post_id="p1", width=480, height=832,
        )
        return Path(out).name


def _hand(pct: float, top: float) -> ph.HandsReading:
    return ph.HandsReading(applicable=True, worst_pct=pct, at_s=1.3, top=top, neckline=0.66)


CLEAN = ph.HandsReading(applicable=True, neckline=0.66)


class TestKeepHandsOut:
    @pytest.mark.asyncio
    async def test_a_clean_clip_is_used_as_drawn(self, monkeypatch, tmp_path):
        ladder = _Ladder(monkeypatch, {"presenter_5.mp4": CLEAN})
        assert await ladder.run(tmp_path) == "presenter_5.mp4"
        assert not ladder.draws and not ladder.crops and not ladder.findings

    @pytest.mark.asyncio
    async def test_a_hand_at_the_bottom_edge_is_cut_away_without_a_render(self, monkeypatch, tmp_path):
        ladder = _Ladder(monkeypatch, {"presenter_5.mp4": _hand(1.26, 0.933)})
        assert await ladder.run(tmp_path) == "presenter_5_cut0.mp4"
        assert ladder.crops == [("presenter_5.mp4", "presenter_5_cut0.mp4", 0.087)]
        assert not ladder.draws
        assert ladder.findings[0]["kind"] == "presenter_hands_in_frame"
        assert "cut away" in ladder.findings[0]["extra"]["outcome"]

    @pytest.mark.asyncio
    async def test_a_gesture_is_drawn_again_and_the_clean_redraw_is_used(self, monkeypatch, tmp_path):
        ladder = _Ladder(monkeypatch, {"presenter_5.mp4": _hand(9.4, 0.74), "presenter_5_redraw1.mp4": CLEAN})
        assert await ladder.run(tmp_path) == "presenter_5_redraw1.mp4"
        assert ladder.draws == [("presenter_presenter.png", "presenter_5_redraw1.mp4")] and not ladder.crops
        assert "clean on redraw 1" in ladder.findings[0]["extra"]["outcome"]

    @pytest.mark.asyncio
    async def test_a_redraw_with_a_small_hand_is_cut(self, monkeypatch, tmp_path):
        ladder = _Ladder(monkeypatch, {
            "presenter_5.mp4": _hand(9.4, 0.74), "presenter_5_redraw1.mp4": _hand(0.3, 0.97),
        })
        assert await ladder.run(tmp_path) == "presenter_5_cut1.mp4"
        assert ladder.crops == [("presenter_5_redraw1.mp4", "presenter_5_cut1.mp4", 0.05)]

    @pytest.mark.asyncio
    async def test_two_gestures_in_a_row_fall_back_to_the_close_up_portrait(self, monkeypatch, tmp_path):
        ladder = _Ladder(monkeypatch, {
            "presenter_5.mp4": _hand(9.4, 0.74), "presenter_5_redraw1.mp4": _hand(4.0, 0.8),
        })
        assert await ladder.run(tmp_path) == "presenter_5_closeup.mp4"
        assert ladder.draws[-1] == ("presenter_closeup_5.png", "presenter_5_closeup.mp4")
        assert "close-up portrait" in ladder.findings[0]["extra"]["outcome"]

    @pytest.mark.asyncio
    async def test_a_hand_in_the_close_up_is_drawn_again(self, monkeypatch, tmp_path):
        ladder = _Ladder(monkeypatch, {
            "presenter_5.mp4": _hand(54.6, 0.8), "presenter_5_redraw1.mp4": _hand(9.4, 0.8),
            "presenter_5_closeup.mp4": _hand(14.2, 0.78), "presenter_5_closeup_redraw1.mp4": CLEAN,
        })
        assert await ladder.run(tmp_path) == "presenter_5_closeup_redraw1.mp4"
        assert ladder.draws[-1] == ("presenter_closeup_5.png", "presenter_5_closeup_redraw1.mp4")
        assert "clean on redraw 1" in ladder.findings[0]["extra"]["outcome"]

    @pytest.mark.asyncio
    async def test_a_small_hand_in_the_close_up_is_cut(self, monkeypatch, tmp_path):
        ladder = _Ladder(monkeypatch, {
            "presenter_5.mp4": _hand(9.4, 0.74), "presenter_5_redraw1.mp4": _hand(9.4, 0.74),
            "presenter_5_closeup.mp4": _hand(0.4, 0.95),
        })
        assert await ladder.run(tmp_path) == "presenter_5_closeup_cut0.mp4"
        assert ladder.crops == [("presenter_5_closeup.mp4", "presenter_5_closeup_cut0.mp4", 0.07)]

    @pytest.mark.asyncio
    async def test_a_hand_in_every_close_up_keeps_the_least_and_says_so(self, monkeypatch, tmp_path):
        ladder = _Ladder(monkeypatch, {
            "presenter_5.mp4": _hand(9.4, 0.74), "presenter_5_redraw1.mp4": _hand(9.4, 0.74),
            "presenter_5_closeup.mp4": _hand(3.0, 0.8), "presenter_5_closeup_redraw1.mp4": _hand(8.0, 0.8),
        })
        assert await ladder.run(tmp_path) == "presenter_5_closeup.mp4"
        assert "NOT put right" in ladder.findings[0]["extra"]["outcome"]
        assert len(ladder.findings) == 1

    @pytest.mark.asyncio
    async def test_with_no_close_up_the_attempt_that_showed_least_is_kept_and_said_so(self, monkeypatch, tmp_path):
        ladder = _Ladder(monkeypatch, {
            "presenter_5.mp4": _hand(9.4, 0.74), "presenter_5_redraw1.mp4": _hand(4.0, 0.8),
        })
        assert await ladder.run(tmp_path, close_up_url="") == "presenter_5_redraw1.mp4"
        assert "NOT put right" in ladder.findings[0]["extra"]["outcome"]

    @pytest.mark.asyncio
    async def test_a_failed_redraw_goes_straight_to_the_close_up(self, monkeypatch, tmp_path):
        ladder = _Ladder(monkeypatch, {"presenter_5.mp4": _hand(9.4, 0.74)}, draw_ok=False)
        # The close-up draw fails too: the first clip is what there is.
        assert await ladder.run(tmp_path) == "presenter_5.mp4"
        assert [d[1] for d in ladder.draws] == ["presenter_5_redraw1.mp4", "presenter_5_closeup.mp4"]

    @pytest.mark.asyncio
    async def test_a_clip_that_cannot_be_measured_or_judged_is_taken_as_drawn(self, monkeypatch, tmp_path):
        for reading in (None, ph.HandsReading(applicable=False)):
            ladder = _Ladder(monkeypatch, {"presenter_5.mp4": reading})
            assert await ladder.run(tmp_path) == "presenter_5.mp4"
            assert not ladder.draws and not ladder.findings

    @pytest.mark.asyncio
    async def test_the_check_can_be_switched_off_and_its_redraws_set(self, monkeypatch, tmp_path):
        from poindexter.services.site_config import SiteConfig

        off = SiteConfig(initial_config={"video_presenter_hands_check_enabled": "false"})
        ladder = _Ladder(monkeypatch, {"presenter_5.mp4": _hand(9.4, 0.74)})
        assert await ladder.run(tmp_path, site_config=off) == "presenter_5.mp4"
        assert not ladder.draws and not ladder.findings

        none = SiteConfig(initial_config={"video_presenter_hands_redraw_attempts": "0"})
        ladder = _Ladder(monkeypatch, {"presenter_5.mp4": _hand(9.4, 0.74)})
        assert await ladder.run(tmp_path, site_config=none) == "presenter_5_closeup.mp4"
        assert [d[1] for d in ladder.draws] == ["presenter_5_closeup.mp4"]
