"""A nearly-right-shaped clip fills the frame; any other shape is padded.

The video models draw at 832x480 / 480x832, which is 26:15 and not 16:9, so
containing the clip left a 24 px black bar on two sides of every generated
clip (seen on the 2026-12-24 news Short). The pixel tests run the filter
through ffmpeg, because the per-input decision is made inside it.
"""

from __future__ import annotations

import shutil
import subprocess

import pytest

from poindexter.plugins.media_compositor import CompositionScene
from poindexter.services.media_compositors import ffmpeg_local as fl
from poindexter.services.settings_defaults import DEFAULTS
from poindexter.services.site_config import SiteConfig

pytestmark = pytest.mark.unit

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg on PATH")


def _fitted_gray(size: str, width: int, height: int, trim: float) -> bytes:
    """One white ``size`` frame through the fit filter, as gray bytes."""
    out = subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", f"color=white:size={size}:rate=1:duration=1",
         "-vf", fl.build_fit_filter(width=width, height=height, max_trim_pct=trim) + ",format=gray",
         "-frames:v", "1", "-f", "rawvideo", "-"],
        check=True, capture_output=True,
    ).stdout
    assert len(out) == width * height, "the frame must come out at exactly the target size"
    return out


def _has_bars(frame: bytes, width: int, height: int) -> tuple[bool, bool]:
    """(bar on the left edge, bar on the top edge), sampled mid-side."""
    return frame[(height // 2) * width] < 128, frame[width // 2] < 128


@needs_ffmpeg
@pytest.mark.parametrize(("size", "width", "height"), [
    ("480x832", 1080, 1920),   # the presenter and hero clip on a Short
    ("832x480", 1920, 1080),   # the same model on a long video
    ("1280x704", 1920, 1080),  # slightly too wide instead of too narrow
    ("1920x1080", 1920, 1080),
])
def test_a_near_fit_clip_fills_the_frame(size, width, height):
    frame = _fitted_gray(size, width, height, 5.0)
    assert min(frame) > 128, "no black anywhere, corners included"


@needs_ffmpeg
def test_a_landscape_clip_in_a_tall_frame_keeps_its_bars():
    frame = _fitted_gray("1920x1080", 1080, 1920, 5.0)
    assert _has_bars(frame, 1080, 1920) == (False, True)
    # The whole width is still there: 1080 x 608 of picture, nothing cropped.
    lit_rows = sum(1 for y in range(1920) if frame[y * 1080 + 540] > 128)
    assert lit_rows == pytest.approx(608, abs=2)


@needs_ffmpeg
def test_zero_trim_pads_as_before():
    assert _has_bars(_fitted_gray("480x832", 1080, 1920, 0.0), 1080, 1920) == (False, True)


def test_the_compositor_uses_the_filter(tmp_path):
    clip = tmp_path / "presenter_1.mp4"
    clip.write_bytes(b"x")
    cmd = fl._build_normalize_cmd(
        scene=CompositionScene(clip_path=str(clip), narration_path=None, duration_s=4.0),
        output_path="/tmp/o.mp4", binary="ffmpeg", width=1080, height=1920, fps=30, encoder="libx264",
        preset="veryfast", crf=23, audio_bitrate="128k", loglevel="error", hwaccel="", max_trim_pct=5.0,
    )
    vf = cmd[cmd.index("-vf") + 1]
    assert vf.startswith(fl.build_fit_filter(width=1080, height=1920, max_trim_pct=5.0))


@pytest.mark.asyncio
async def test_compose_passes_the_setting_to_every_scene(tmp_path, monkeypatch):
    from poindexter.plugins.media_compositor import CompositionRequest

    clip = tmp_path / "a.mp4"
    clip.write_bytes(b"x")
    seen: list[float] = []

    def _capture(**kwargs):
        seen.append(kwargs["max_trim_pct"])
        return ["true"]

    monkeypatch.setattr(fl, "_build_normalize_cmd", _capture)
    monkeypatch.setattr(fl, "_resolve_binary", lambda *a, **k: "ffmpeg")
    monkeypatch.setattr(fl, "_run_blocking", lambda cmd: (1, "", "stop after normalize"))
    config = SiteConfig(initial_config={"video_clip_fill_max_trim_pct": "7"})
    await fl.FFmpegLocalCompositor(site_config=config).compose(CompositionRequest(
        scenes=[CompositionScene(clip_path=str(clip), narration_path=None, duration_s=1.0)],
        output_path=str(tmp_path / "o.mp4"), width=1080, height=1920,
    ))
    assert seen == [7.0]


@pytest.mark.parametrize(("raw", "want"), [
    (None, None), ("", None), ("abc", None), ("0", 0.0), ("3.5", 3.5), ("-4", 0.0), ("400", 100.0),
])
def test_the_setting_is_read_safely(raw, want):
    config = SiteConfig(initial_config={} if raw is None else {"video_clip_fill_max_trim_pct": raw})
    default = float(DEFAULTS["video_clip_fill_max_trim_pct"])
    assert fl.fill_max_trim_pct(config) == (default if want is None else want)
    assert fl.fill_max_trim_pct(None) == default
