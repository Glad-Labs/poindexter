"""FFmpegLocalCompositor — local ffmpeg subprocess MediaCompositor.

The default compositor for the video pipeline. Stitches per-scene
clips, narration, optional soundtrack, and optional sidecar captions
into a single MP4 by chaining a small number of ffmpeg invocations:

1. **Normalize each scene** — one ffmpeg pass per scene, scaling /
   padding the clip to the requested width × height at the requested
   fps, trimming or looping to ``duration_s``, and muxing the per-scene
   narration into a uniform AAC track. Producing identically-encoded
   intermediates is what lets step 2 stream-copy.
2. **Concat** — single ffmpeg pass with the concat demuxer
   (``-f concat -safe 0``) and ``-c copy``. No re-encode, so this step
   is fast even on hour-long outputs.
3. **Soundtrack mix** *(optional)* — when ``soundtrack_path`` is set,
   ffmpeg ``amix`` blends it under the narration at
   ``soundtrack_dbfs``.
4. **Burn captions** *(optional)* — when ``caption_track_path`` is
   set, ffmpeg's ``subtitles`` filter renders an .srt/.vtt as a
   visual overlay.

Each pass is its own subprocess so failures land in a known step and
the caller gets a precise error string back instead of a 1000-line
ffmpeg log dump.

Config (``plugin.media_compositor.ffmpeg_local`` in app_settings):

- ``enabled`` (bool, default True) — kill switch.
- ``binary_path`` (str, default ``"ffmpeg"``) — path or PATH-name.
- ``ffprobe_path`` (str, default ``"ffprobe"``) — same.
- ``hwaccel`` (str, default ``""``) — when set (e.g. ``"cuda"``,
  ``"qsv"``, ``"vaapi"``), passed to ``-hwaccel`` on every encode.
- ``preset`` (str, default ``"medium"``) — ``-preset`` for libx264 /
  libx265. Use ``"veryfast"`` for short-form, ``"slow"`` for long-form
  if you have headroom.
- ``crf`` (int, default 20) — ``-crf`` quality target. Lower is
  better quality and bigger files.
- ``audio_bitrate`` (str, default ``"192k"``) — AAC bitrate for the
  normalized intermediates and final mux.
- ``loglevel`` (str, default ``"error"``) — ``-loglevel``. Bump to
  ``"warning"`` or ``"info"`` for debugging.
- ``caption_font_height_pct`` (float, default 4.5) — caption glyph height
  as a percent of frame height. Resolution-independent: 4.5 renders
  ≈86px lines on a 1080×1920 short and ≈49px on 16:9 1080p.
- ``caption_position_portrait`` / ``caption_position_landscape``
  (``"top"``/``"middle"``/``"bottom"``, defaults ``"middle"`` /
  ``"bottom"``) — per-orientation caption placement.
- ``caption_position`` (legacy, default unset) — when explicitly set,
  overrides BOTH orientations (the pre-2026-08 single knob).
- ``caption_font_size`` (legacy, default unset) — raw ASS FontSize units
  (PlayResY=288 space); when explicitly set it wins over
  ``caption_font_height_pct``. Kept for operator backcompat only.
- ``caption_force_style_extra`` (str, default ``""``) — raw ASS
  ``Key=Value`` overrides appended after the built style (later
  assignments win in libass), e.g. ``"Bold=0,PrimaryColour=&H0000FFFF"``.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import subprocess  # noqa: S404 — local ffmpeg, argv-list call, no shell
import tempfile
import time
from typing import Any, Literal

from poindexter.plugins.media_compositor import (
    CompositionRequest,
    CompositionResult,
    CompositionScene,
)
from poindexter.services.cost_guard import CostGuard
from poindexter.services.settings_defaults import DEFAULTS

logger = logging.getLogger(__name__)


_DEFAULT_BINARY = "ffmpeg"
_DEFAULT_PROBE = "ffprobe"
_DEFAULT_PRESET = "medium"
_DEFAULT_CRF = 20
_DEFAULT_AUDIO_BITRATE = "192k"
_DEFAULT_LOGLEVEL = "error"
_DEFAULT_KEN_BURNS_ENABLED = True
_DEFAULT_KEN_BURNS_ZOOM = 1.25  # per-shot zoom CAP since 2026-08-06 —
# see ken_burns_zoom_per_second below. History: originally 20% flat per
# shot ("too fast" — Matt, on ~8s scenes), then 1.10 flat per shot,
# which on the long lane's 15-30s narration-fitted shots crawled at
# ~0.3-0.7%/s and read as pixel-stepping jitter ("jumpy, moving pixel
# by pixel" — Matt, 2026-08-06). Zoom is now a RATE so perceived speed
# is constant regardless of shot length; this value only caps the total.
_DEFAULT_KEN_BURNS_ZOOM_PER_S = 0.012  # 1.2%/s — a 10s shot sweeps 12%,
# comparable to the original tuned feel, without the long-shot crawl.

# Seconds of held final frame AFTER the narration finishes when the
# voiceover runs longer than the assembled visuals (the 9:16 short
# profile caps its shot list shorter than a ~150-word script's TTS).
# A short outro hold reads better than cutting to black the instant the
# voice stops. Operators tune via
# plugin.media_compositor.ffmpeg_local.narration_tail_pad_s.
_DEFAULT_NARRATION_TAIL_PAD_S = 0.5

# Caption styling. ffmpeg's ``subtitles`` filter accepts ASS-style overrides
# via ``force_style``. SIZE SEMANTICS (the non-obvious part): the filter
# converts SRT → ASS with libavcodec's default script header — PlayResX=384,
# PlayResY=288 — and libass scales every ASS unit by (frame_height / 288).
# ``FontSize`` is therefore a FRACTION OF FRAME HEIGHT (size/288 per line),
# never pixels: the old fixed ``FontSize=28`` burned ~10% of frame height per
# line — ~105px on the 16:9 lane but ~187px on the 1080×1920 short, where one
# sentence-length cue wrapped into a frame-filling text wall (2026-08-24
# operator report). Caption size is therefore configured as a PERCENT of
# frame height — resolution-independent by construction — and converted to
# ASS units at build time: ass_units = 288 × pct / 100. The legacy
# ``caption_font_size`` key (raw ASS units) still wins when explicitly set.
_ASS_PLAYRES_Y = 288
_DEFAULT_CAPTION_FONT_HEIGHT_PCT = 4.5  # ≈86px/line on a 1920-tall short, ≈49px on 1080p
_DEFAULT_CAPTION_POSITION = "middle"  # "top" | "middle" | "bottom" (builder fallback)
# Per-orientation position defaults, resolved by ``_resolve_caption_style``:
# portrait shorts wear feed-native centered captions; 16:9 long-form wears a
# conventional bottom subtitle band (middle-of-frame text over landscape
# footage covers the content it narrates).
_DEFAULT_CAPTION_POSITION_PORTRAIT = "middle"
_DEFAULT_CAPTION_POSITION_LANDSCAPE = "bottom"
# force_style uses the OLD SSA alignment convention (not the ASS v4+ numpad layout).
# When ffmpeg's ``subtitles`` filter converts SRT → ASS it keeps the old-SSA
# style header, so libass interprets ``Alignment`` as:
#   1=bottom-left, 2=bottom-center, 3=bottom-right
#   (4 unused)
#   5=top-left,    6=top-center,    7=top-right
#   (8 unused)
#   9=middle-left, 10=middle-center, 11=middle-right
# Do NOT use the numpad values (e.g. 5 for "middle-center") — in this context
# 5 is top-left, which is the bug that made captions appear in the wrong corner.
_CAPTION_ALIGNMENT: dict[str, int] = {
    "top":    6,   # old-SSA top-center
    "middle": 10,  # old-SSA middle-center (NOT 5, which is top-left here)
    "bottom": 2,   # bottom-center (same in old-SSA and ASS v4+)
}


def _ass_font_size_from_pct(pct: float) -> int:
    """Percent-of-frame-height → ASS ``FontSize`` units (PlayResY=288 space)."""
    return max(1, round(_ASS_PLAYRES_Y * float(pct) / 100.0))


# ``force_style`` is injected inside single quotes in the filtergraph string,
# so operator-supplied extra overrides are reduced to the charset ASS
# ``Key=Value`` pairs actually need — a quote/bracket/backslash would
# terminate the quoting and break the whole ``-vf`` expression.
_FORCE_STYLE_SAFE = re.compile(r"[^A-Za-z0-9 _.,=&+\-]")


def _sanitize_force_style_extra(extra: str) -> str:
    return _FORCE_STYLE_SAFE.sub("", extra or "").strip().strip(",")

# Per-scene Ken Burns motion presets — rotated by scene_idx so adjacent
# scenes aren't all zooming the same way. Each entry is a (start_x_expr,
# start_y_expr) tuple in zoompan's coordinate space (the upscaled frame).
# Center is iw/2, ih/2; corners are 0,0 / iw,0 / 0,ih / iw,ih.
#: Index of the centre-anchored preset, for callers pinning a composition
#: whose subject sits at a central vanishing point.
KEN_BURNS_CENTER = 0

_KEN_BURNS_VARIANTS: tuple[tuple[str, str], ...] = (
    ("iw/2-(iw/zoom/2)",    "ih/2-(ih/zoom/2)"),     # zoom-in to center
    ("0",                   "0"),                     # zoom-in from top-left
    ("iw-(iw/zoom)",        "0"),                     # zoom-in from top-right
    ("iw/2-(iw/zoom/2)",    "ih-(ih/zoom)"),         # zoom-in from bottom-center
)

# Container → codec compatibility. Used by ``supports()`` so the
# dispatch layer can refuse impossible combinations before we hand
# them to ffmpeg. Conservative; expand when a real consumer needs
# something more exotic.
_CONTAINER_CODECS: dict[str, frozenset[str]] = {
    "mp4": frozenset({"h264", "hevc", "av1"}),
    "mov": frozenset({"h264", "hevc", "prores"}),
    "mkv": frozenset({"h264", "hevc", "av1", "vp9"}),
    "webm": frozenset({"vp9", "av1"}),
}

# Map our short codec names to the libx-* encoder name ffmpeg expects.
_ENCODER_FOR_CODEC: dict[str, str] = {
    "h264": "libx264",
    "hevc": "libx265",
    "av1": "libsvtav1",
    "vp9": "libvpx-vp9",
    "prores": "prores_ks",
}


def _resolve_binary(configured: str, default: str) -> str | None:
    """Locate an absolute path for ``configured`` or ``default``.

    Accepts an absolute path verbatim. Otherwise tries the configured
    PATH-name first, then the canonical default — handles operators
    who shipped with non-default ffmpeg builds.
    """
    if configured and os.path.isabs(configured):
        return configured if os.path.exists(configured) else None
    for candidate in (configured, default):
        if not candidate:
            continue
        located = shutil.which(candidate)
        if located:
            return located
    return None


def _validate_inputs(request: CompositionRequest) -> str | None:
    """Return an error string if any input is unusable, else ``None``.

    Discipline #2: validate everything BEFORE the long encode. A
    composition that fails at minute 9 because a TTS file was missing
    is pure waste.
    """
    if not request.scenes:
        return "request.scenes is empty — nothing to compose"
    if not request.output_path:
        return "request.output_path is required"
    for idx, scene in enumerate(request.scenes):
        if not scene.clip_path or not os.path.exists(scene.clip_path):
            return f"scene[{idx}].clip_path missing or unreadable: {scene.clip_path!r}"
        if scene.narration_path and not os.path.exists(scene.narration_path):
            return (
                f"scene[{idx}].narration_path missing: {scene.narration_path!r}"
            )
    if request.narration_track_path and not os.path.exists(
        request.narration_track_path,
    ):
        return f"narration_track_path missing: {request.narration_track_path!r}"
    if request.soundtrack_path and not os.path.exists(request.soundtrack_path):
        return f"soundtrack_path missing: {request.soundtrack_path!r}"
    if request.caption_track_path and not os.path.exists(
        request.caption_track_path,
    ):
        return f"caption_track_path missing: {request.caption_track_path!r}"
    if request.codec not in _ENCODER_FOR_CODEC:
        return (
            f"codec={request.codec!r} not supported by ffmpeg_local "
            f"(supported: {sorted(_ENCODER_FOR_CODEC)})"
        )
    return None


_STILL_IMAGE_EXTS = frozenset({".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"})


def _is_still_image(path: str) -> bool:
    """Heuristic: does ``path`` point at a still image vs a video clip.

    Used by the normalize step to decide whether ``-loop 1 -framerate``
    is needed before ``-i``. Cheap extension check covers every
    format the image-gen / Pexels / media_assets reuse paths produce.
    """
    return os.path.splitext(path)[1].lower() in _STILL_IMAGE_EXTS


def fill_max_trim_pct(site_config: Any) -> float:
    """``video_clip_fill_max_trim_pct``: the most of a clip's width or height
    (percent) that may be cut so it fills the frame. 0 always pads."""
    raw = site_config.get("video_clip_fill_max_trim_pct", None) if site_config is not None else None
    default = float(DEFAULTS["video_clip_fill_max_trim_pct"])
    try:
        value = default if raw is None or str(raw).strip() == "" else float(raw)
    except (TypeError, ValueError):
        value = default
    return min(max(value, 0.0), 100.0)


def build_fit_filter(*, width: int, height: int, max_trim_pct: float) -> str:
    """Filtergraph that fits a clip to the frame without distorting it.

    A clip whose shape is nearly the frame's fills it, losing at most
    ``max_trim_pct`` of one dimension at the edges. The video models draw at
    832x480 / 480x832, which is 26:15 and not 16:9, so padding left a 24 px
    black bar on two sides of every generated clip (seen on the 2026-12-24
    news Short). Any other shape is contained and padded, because cropping a
    landscape clip to a tall frame would lose most of the picture. ffmpeg
    decides per input, so no probe is needed.
    """
    pad = f"pad=w={width}:h={height}:x=(ow-iw)/2:y=(oh-ih)/2"
    if max_trim_pct <= 0:
        return f"scale=w={width}:h={height}:force_original_aspect_ratio=decrease,{pad}"
    keep = 1.0 - max_trim_pct / 100.0
    # Share of the clip left after a centred crop to the frame's shape.
    kept = f"min(iw*{height}/(ih*{width}),ih*{width}/(iw*{height}))"
    fills = f"gte({kept},{keep:.4f})"
    w, h = f"iw*{height}/ih", f"ih*{width}/iw"
    return (
        f"scale=w='if({fills},max({width},ceil({w})),min({width},round({w})))'"
        f":h='if({fills},max({height},ceil({h})),min({height},round({h})))',"
        f"crop=w='min(iw,{width})':h='min(ih,{height})',{pad}"
    )


def _build_ken_burns_filter(
    *,
    width: int,
    height: int,
    fps: int,
    duration_s: float,
    zoom_factor: float,
    variant_idx: int,
) -> str:
    """Build the Ken Burns ``zoompan``-based filtergraph for a still scene.

    Up-samples 2× before zoompan to dodge the integer-pixel banding the
    filter exhibits at native resolution, then crops back to a clean
    2×W × 2×H plate. zoom progresses from 1.0 → ``zoom_factor`` linearly
    over the scene duration; the start position rotates per scene to
    keep adjacent zooms visually distinct.
    """
    duration_frames = max(1, int(round(duration_s * fps)))
    delta = max(0.0, zoom_factor - 1.0)
    # Linear zoom: zoom = 1 + (delta * frame_idx / total_frames)
    zoom_expr = f"1+({delta:.4f}/{duration_frames})*on"
    start_x, start_y = _KEN_BURNS_VARIANTS[
        variant_idx % len(_KEN_BURNS_VARIANTS)
    ]
    return (
        # 2× upsample for zoompan headroom; preserve aspect by
        # increasing then crop to fit.
        f"scale=w={width * 2}:h={height * 2}:force_original_aspect_ratio=increase,"
        f"crop=w={width * 2}:h={height * 2},"
        # zoompan quantizes x/y/zoom to INTEGER pixels per output frame —
        # rendered at final size, slow zooms advance sub-pixel per frame and
        # the image visibly steps ("jumpy, moving pixel by pixel"). Render
        # zoompan at the 2× plate size and lanczos-downscale to target: each
        # integer step lands on half-pixels after the resample, and the
        # downscale filters the remaining stair-step into smooth motion.
        f"zoompan=z='{zoom_expr}':"
        f"x='{start_x}':y='{start_y}':"
        f"d={duration_frames}:s={width * 2}x{height * 2}:fps={fps},"
        f"scale=w={width}:h={height}:flags=lanczos"
    )


def _build_normalize_cmd(
    *,
    binary: str,
    scene: CompositionScene,
    output_path: str,
    width: int,
    height: int,
    fps: int,
    encoder: str,
    preset: str,
    crf: int,
    audio_bitrate: str,
    loglevel: str,
    hwaccel: str,
    ken_burns_enabled: bool = False,
    ken_burns_zoom: float = _DEFAULT_KEN_BURNS_ZOOM,
    ken_burns_zoom_per_s: float = _DEFAULT_KEN_BURNS_ZOOM_PER_S,
    scene_idx: int = 0,
    max_trim_pct: float = 0.0,
) -> list[str]:
    """Build the per-scene normalization argv.

    Fits to ``width × height`` with the aspect kept (``build_fit_filter``:
    a near-fit clip fills the frame, any other is padded), pins fps,
    encodes video with ``encoder``, encodes audio as AAC, runs the
    visual for ``scene.duration_s`` (driven by narration timing
    upstream).

    Loop handling — ffmpeg needs explicit ``-loop 1 -framerate``
    BEFORE ``-i`` for still inputs; without it the input is a single
    frame and ``-t`` does nothing. Short videos that are shorter than
    the requested duration get ``-stream_loop -1`` to repeat — unless
    the scene asks to ``hold_last_frame``, in which case the input is
    not looped and ``tpad=stop_mode=clone`` freezes the final frame for
    the remainder (a talking head must never restart mid-sentence). Real
    videos longer than ``duration_s`` are simply trimmed by ``-t``.

    Audio handling — narration drives the scene length. With no
    narration we generate silent AAC. We do NOT pass ``-shortest``;
    the explicit ``-t`` is the source of truth so a long-narration
    short-still pair runs as long as the operator asked.
    """
    cmd: list[str] = [binary, "-loglevel", loglevel, "-y"]
    if hwaccel:
        cmd.extend(["-hwaccel", hwaccel])

    # Pre-input loop flags — order matters, must precede the matching
    # ``-i``. Stills use ``image2`` demuxer behaviour with -loop 1;
    # videos use the input-side stream-looper.
    hold_last_frame = bool(getattr(scene, "hold_last_frame", False)) and not _is_still_image(
        scene.clip_path,
    )
    if _is_still_image(scene.clip_path):
        cmd.extend(["-loop", "1", "-framerate", str(fps)])
    elif not hold_last_frame:
        cmd.extend(["-stream_loop", "-1"])
    # hold_last_frame: no input-side loop — the tail is covered by ``tpad``
    # cloning the final frame (below), so a talking head that runs a little
    # shorter than its scene freezes on its last frame instead of restarting
    # mid-sentence.
    cmd.extend(["-i", scene.clip_path])

    # Audio source: narration if provided, else generated silence.
    if scene.narration_path:
        cmd.extend(["-i", scene.narration_path])
    else:
        cmd.extend(["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"])

    # Duration is now the authoritative scene length. Always set it —
    # 0 collapses to a frame which is never what we want here.
    duration_s = scene.duration_s if scene.duration_s and scene.duration_s > 0 else 5.0

    # Video filtergraph. For still images with Ken Burns enabled, swap
    # the static scale+pad for a zoompan that produces motion. Real
    # video clips and stills with Ken Burns disabled keep the original
    # static-fit graph.
    if ken_burns_enabled and _is_still_image(scene.clip_path):
        # Rate-based zoom (2026-08-06): perceived speed is constant per
        # SECOND, capped per shot — a flat per-shot total made 25s shots
        # crawl (sub-pixel stepping) while 5s shots sprinted. Floor keeps
        # even a 2s hook visibly alive.
        effective_zoom = min(
            max(1.0 + ken_burns_zoom_per_s * duration_s, 1.04),
            max(ken_burns_zoom, 1.04),
        )
        # A pinned variant wins over the by-index rotation: the caller can
        # see the prompt, this cannot, and the rotation will happily drift a
        # corridor shot toward a corner (see CompositionScene).
        pinned = getattr(scene, "ken_burns_variant", None)
        vf = _build_ken_burns_filter(
            width=width,
            height=height,
            fps=fps,
            duration_s=duration_s,
            zoom_factor=effective_zoom,
            variant_idx=scene_idx if pinned is None else int(pinned),
        )
    else:
        hold = (
            f"tpad=stop_mode=clone:stop_duration={duration_s:.3f}," if hold_last_frame else ""
        )
        vf = (
            f"{build_fit_filter(width=width, height=height, max_trim_pct=max_trim_pct)},"
            f"{hold}"
            f"fps={fps}"
        )
    cmd.extend(["-vf", vf])
    cmd.extend(["-t", f"{duration_s:.3f}"])

    # Map streams so the AAC track always wins even if the input clip
    # has its own audio (we don't want lipsync surprises).
    cmd.extend([
        "-map", "0:v:0",
        "-map", "1:a:0",
        "-c:v", encoder,
        "-pix_fmt", "yuv420p",
        "-preset", preset,
        "-crf", str(crf),
        "-c:a", "aac",
        "-b:a", audio_bitrate,
        "-ar", "48000",
        output_path,
    ])
    return cmd


_XFADE_KIND = {"dissolve": "fade", "fade_black": "fadeblack"}
#: A transition shorter than this is a hard cut (it would not read as one).
_MIN_TRANSITION_S = 0.04


def plan_transitions(scenes: list[Any]) -> list[tuple[str, float]]:
    """``(xfade kind, seconds)`` into each scene; ``("", 0.0)`` is a hard cut.

    A transition is clamped to the length of the shorter scene either side of
    the cut: half of it is held from each side, so a 0.1 s shot cannot carry a
    0.6 s dissolve. The first scene has none.
    """
    out: list[tuple[str, float]] = []
    for i, scene in enumerate(scenes):
        kind = _XFADE_KIND.get(str(getattr(scene, "transition_in", "") or ""), "")
        seconds = float(getattr(scene, "transition_s", 0.0) or 0.0)
        if i == 0 or not kind or seconds <= 0:
            out.append(("", 0.0))
            continue
        seconds = min(seconds, float(scenes[i - 1].duration_s), float(scene.duration_s))
        out.append((kind, round(seconds, 3)) if seconds >= _MIN_TRANSITION_S else ("", 0.0))
    return out


def _build_transition_join_cmd(
    *,
    binary: str,
    paths: list[str],
    durations: list[float],
    transitions: list[tuple[str, float]],
    output_path: str,
    fps: int,
    encoder: str,
    preset: str,
    crf: int,
    audio_bitrate: str,
    loglevel: str,
) -> list[str]:
    """Join normalized scenes with crossfades, keeping the total length.

    Each transition of T seconds is centred on its cut: the outgoing scene
    holds its last frame for T/2 and the incoming one its first frame for T/2,
    and ``xfade`` overlaps those T seconds. The output is as long as the scenes
    laid end to end, so a voice track laid over it stays in sync. Scenes are
    silent (the narration is overlaid later), so the audio is generated
    silence, encoded like the normalize step's.
    """
    cmd = [binary, "-loglevel", loglevel, "-y"]
    for path in paths:
        cmd.extend(["-i", path])
    total = sum(durations)
    cmd.extend(["-f", "lavfi", "-t", f"{total:.3f}", "-i", "anullsrc=r=48000:cl=stereo"])
    parts: list[str] = []
    n = len(paths)
    for i in range(n):
        pre = transitions[i][1] / 2 if transitions[i][0] else 0.0
        post = transitions[i + 1][1] / 2 if i + 1 < n and transitions[i + 1][0] else 0.0
        parts.append(
            f"[{i}:v]tpad=start_mode=clone:start_duration={pre:.3f}:"
            f"stop_mode=clone:stop_duration={post:.3f},settb=AVTB,fps={fps},format=yuv420p[c{i}]"
        )
    acc = "c0"
    acc_len = durations[0] + (transitions[1][1] / 2 if n > 1 and transitions[1][0] else 0.0)
    for i in range(1, n):
        kind, seconds = transitions[i]
        pre = seconds / 2 if kind else 0.0
        post = transitions[i + 1][1] / 2 if i + 1 < n and transitions[i + 1][0] else 0.0
        out = f"j{i}"
        if kind:
            parts.append(
                f"[{acc}][c{i}]xfade=transition={kind}:duration={seconds:.3f}:"
                f"offset={max(0.0, acc_len - seconds):.3f}[{out}]"
            )
            acc_len += pre + durations[i] + post - seconds
        else:
            # concat hands back the 1/1000000 timebase, and an xfade after it
            # refuses to mix that with the next scene's 1/fps: The Battery
            # Drop's render (2026-10-15) lost all 112 minutes at the join.
            parts.append(f"[{acc}][c{i}]concat=n=2:v=1:a=0,settb=1/{fps}[{out}]")
            acc_len += durations[i] + post
        acc = out
    cmd.extend([
        "-filter_complex", ";".join(parts),
        "-map", f"[{acc}]", "-map", f"{n}:a:0",
        "-c:v", encoder, "-pix_fmt", "yuv420p", "-preset", preset, "-crf", str(crf),
        "-c:a", "aac", "-b:a", audio_bitrate, "-ar", "48000",
        "-t", f"{total:.3f}",
        output_path,
    ])
    return cmd


def _build_concat_cmd(
    *,
    binary: str,
    list_path: str,
    output_path: str,
    loglevel: str,
) -> list[str]:
    """Stream-copy concat over a list file.

    Only works when every input was encoded identically — which the
    normalize step guarantees. ``-safe 0`` allows absolute paths in
    the list file.
    """
    return [
        binary, "-loglevel", loglevel, "-y",
        "-f", "concat",
        "-safe", "0",
        "-i", list_path,
        "-c", "copy",
        output_path,
    ]


def _compute_narration_pad_s(
    *,
    video_dur_s: float,
    narration_dur_s: float,
    tail_pad_s: float = _DEFAULT_NARRATION_TAIL_PAD_S,
) -> float:
    """Seconds to extend the visual track so a full-length narration is
    never truncated by the overlay mix.

    The narration overlay sums the voiceover over the silent concat. When
    the voiceover runs LONGER than the assembled scenes — the common case
    on the 9:16 short profile, where a ~150-word script TTS-runs ~56-60s
    but the capped shot list sums to ~48s — an ``amix=duration=first``
    would clip the audio to the visual length, cutting the speaker off
    mid-sentence. Returns the overhang plus a small tail buffer so the
    final frame holds briefly after the voice finishes.

    Returns ``0.0`` when the narration already fits (the long-form case)
    or when either duration is unprobeable, preserving the legacy
    ``duration=first`` overlay.
    """
    if video_dur_s <= 0 or narration_dur_s <= 0:
        return 0.0
    overhang = narration_dur_s - video_dur_s
    if overhang <= 0:
        return 0.0
    return overhang + max(0.0, tail_pad_s)


def _build_soundtrack_mix_cmd(
    *,
    binary: str,
    video_in: str,
    soundtrack_path: str,
    soundtrack_dbfs: float,
    encoder: str,
    preset: str,
    crf: int,
    audio_bitrate: str,
    loglevel: str,
    hwaccel: str,
    normalize: bool = True,
    video_pad_s: float = 0.0,
    loop_soundtrack: bool = False,
    duck: bool = False,
) -> list[str]:
    """Mix ``soundtrack_path`` under the existing audio at the requested
    dBFS, re-muxing into a fresh MP4.

    ``duck`` keys a sidechain compressor on the existing audio, so the
    soundtrack drops under each spoken line and comes back up between
    them. The Battery Drop (2026-10-15), a visual piece with four lines in
    72 s, carried its score at -18 dB the whole way: about -42 dB in the
    long stretches with nobody talking, where the music is the soundtrack.

    Re-encodes video too (libx264 over a stream-copy pass would be
    cheaper, but mixing audio without a re-encode is fragile across
    ffmpeg versions when the source has a non-standard atom order).

    ``normalize`` toggles amix's per-input ``1/n`` gain scaling. The
    default (``True``) halves both inputs — fine for blending two peers.
    Pass ``False`` to SUM instead: used for the narration overlay (full-
    volume voiceover over a silent concat) and the ambient-under-narration
    mix, so the voice never drops to 50% just because a quiet bed exists.

    ``video_pad_s`` > 0 holds (clones) the video's final frame for that
    many seconds and switches the mix to ``duration=longest`` so a
    voiceover that outruns the visuals plays to completion instead of
    being guillotined at the shorter video length. ``0.0`` (default)
    keeps the legacy ``duration=first`` overlay where the video is the
    source of truth — used for the ambient bed and for long-form, where
    the narration already fits inside the visuals.
    """
    cmd: list[str] = [binary, "-loglevel", loglevel, "-y"]
    if hwaccel:
        cmd.extend(["-hwaccel", hwaccel])

    # First input: composed video; second: soundtrack. loop_soundtrack
    # repeats the second input (2026-08-06): Stable Audio Open clips cap at
    # ~47s, so an ambient bed under a multi-minute video would otherwise go
    # silent partway through; duration=first still bounds the mix, so the
    # loop can never extend the video. It must stay OFF for the narration
    # overlay call — looping the voiceover replays the first line into the
    # trailing hold and gets cut at video end (caught by ear, 2026-08-06).
    cmd.extend(["-i", video_in])
    if loop_soundtrack:
        cmd.extend(["-stream_loop", "-1"])
    cmd.extend(["-i", soundtrack_path])

    # ``volume`` in dB is exactly what the operator wants, then amix blends.
    # ``normalize=0`` sums (keeps the primary track at full volume);
    # ``normalize=1`` averages.
    if video_pad_s > 0:
        # Narration outruns the visuals: hold the final frame for the
        # overhang (tpad clone) and let the now-longest narration drive the
        # mix length so the voice is never cut off.
        video_map = "[vpad]"
        af = (
            f"[0:v]tpad=stop_mode=clone:stop_duration={video_pad_s:.3f}[vpad];"
            f"[1:a]volume={soundtrack_dbfs}dB[bg];"
            f"[0:a][bg]amix=inputs=2:duration=longest:dropout_transition=2:"
            f"normalize={1 if normalize else 0}[a]"
        )
    elif duck:
        video_map = "0:v:0"
        af = (
            f"[1:a]volume={soundtrack_dbfs}dB[bg0];"
            "[0:a]asplit=2[voice][key];"
            "[bg0][key]sidechaincompress=threshold=0.02:ratio=10:attack=15:release=400[bg];"
            f"[voice][bg]amix=inputs=2:duration=first:dropout_transition=2:"
            f"normalize={1 if normalize else 0}[a]"
        )
    else:
        # ``duration=first`` means the audio follows the video, not the
        # other way around — correct for the ambient bed and when the
        # narration already fits the visuals.
        video_map = "0:v:0"
        af = (
            f"[1:a]volume={soundtrack_dbfs}dB[bg];"
            f"[0:a][bg]amix=inputs=2:duration=first:dropout_transition=2:"
            f"normalize={1 if normalize else 0}[a]"
        )
    cmd.extend([
        "-filter_complex", af,
        "-map", video_map,
        "-map", "[a]",
        "-c:v", encoder,
        "-pix_fmt", "yuv420p",
        "-preset", preset,
        "-crf", str(crf),
        "-c:a", "aac",
        "-b:a", audio_bitrate,
    ])
    return cmd


def _build_burn_captions_cmd(
    *,
    binary: str,
    video_in: str,
    caption_path: str,
    encoder: str,
    preset: str,
    crf: int,
    loglevel: str,
    hwaccel: str,
    output_path: str,
    caption_position: str = _DEFAULT_CAPTION_POSITION,
    caption_font_size: int | None = None,
    force_style_extra: str = "",
) -> list[str]:
    """Burn an .srt/.vtt sidecar into the visual stream.

    Uses ffmpeg's ``subtitles`` filter — re-encodes video, copies the
    audio. Caption file path is escaped: backslashes and colons inside
    the filter graph need doubling, which is why we substitute via
    %s/%c rather than f-string interpolation of an unsanitized path.

    Styling — ``force_style`` injects ASS overrides. ``Alignment``
    controls vertical/horizontal placement (old-SSA layout, see
    ``_CAPTION_ALIGNMENT``); a bold face with an outline + drop shadow
    keeps captions readable over busy stock footage and Ken Burns
    motion. ``caption_font_size`` is in ASS units — a fraction of frame
    height, size/288 per line, per the PlayResY note atop this module —
    and ``None`` derives it from ``_DEFAULT_CAPTION_FONT_HEIGHT_PCT``.
    ``force_style_extra`` is appended last: libass applies force_style
    assignments in order, so operator overrides win over every built-in
    field (including ``Bold``).
    """
    # ``subtitles`` filter requires forward slashes and backslash-escaped
    # colons even on Windows — and the path itself goes inside a
    # filtergraph string, so single quotes wrapping it disable the
    # outer comma parser.
    safe = caption_path.replace("\\", "/").replace(":", r"\:")
    alignment = _CAPTION_ALIGNMENT.get(caption_position, _CAPTION_ALIGNMENT["middle"])
    size = (
        int(caption_font_size)
        if caption_font_size and caption_font_size > 0
        else _ass_font_size_from_pct(_DEFAULT_CAPTION_FONT_HEIGHT_PCT)
    )
    # ASS force_style is a comma-list of ``Key=Value`` pairs; backslash
    # in front of commas inside the value is unnecessary because we
    # only set scalar values.
    style_parts = [
        f"Alignment={alignment}",
        f"FontSize={size}",
        "Bold=1",                       # heavier weight survives busy footage
        "PrimaryColour=&H00FFFFFF",     # white
        "OutlineColour=&H00000000",     # black outline
        "BackColour=&H80000000",        # 50% black drop shadow (BorderStyle=1)
        f"Outline={max(1, round(size * 0.08))}",  # ~8% of glyph height, tracks size
        "Shadow=1",
        "BorderStyle=1",                # 1=outline+shadow, 3=opaque box
        "MarginL=20",                   # keep text off the left edge
        "MarginR=20",                   # keep text off the right edge
        "MarginV=40",
    ]
    extra = _sanitize_force_style_extra(force_style_extra)
    if extra:
        style_parts.append(extra)
    force_style = ",".join(style_parts)
    cmd: list[str] = [binary, "-loglevel", loglevel, "-y"]
    if hwaccel:
        cmd.extend(["-hwaccel", hwaccel])
    cmd.extend([
        "-i", video_in,
        "-vf", f"subtitles='{safe}':force_style='{force_style}'",
        "-c:v", encoder,
        "-pix_fmt", "yuv420p",
        "-preset", preset,
        "-crf", str(crf),
        "-c:a", "copy",
        output_path,
    ])
    return cmd


def _build_overlay_cmd(
    *,
    binary: str,
    video_in: str,
    overlays: list[Any],
    fps: int,
    encoder: str,
    preset: str,
    crf: int,
    loglevel: str,
    output_path: str,
) -> list[str]:
    """Lay timed transparent PNGs over the picture; audio is copied.

    Each overlay is a looped still input that fades in at its start and is
    shown only between its start and end (``enable``), chained in list order
    so a later one draws over an earlier one. ``shortest=1`` ends the output
    with the video: a looped still never ends on its own.
    """
    cmd: list[str] = [binary, "-loglevel", loglevel, "-y", "-i", video_in]
    for ov in overlays:
        cmd.extend(["-loop", "1", "-framerate", str(int(fps)), "-i", str(ov.path)])
    parts: list[str] = []
    last = "0:v"
    for i, ov in enumerate(overlays, start=1):
        start = max(0.0, float(ov.start_s))
        end = max(start, float(ov.end_s))
        fade = max(0.0, float(ov.fade_s))
        layer = f"[{i}:v]format=rgba"
        if fade > 0:
            layer += f",fade=t=in:st={start:.3f}:d={fade:.3f}:alpha=1"
        parts.append(f"{layer}[o{i}]")
        parts.append(
            f"[{last}][o{i}]overlay=0:0:shortest=1:enable='between(t,{start:.3f},{end:.3f})'[v{i}]"
        )
        last = f"v{i}"
    cmd.extend([
        "-filter_complex", ";".join(parts),
        "-map", f"[{last}]",
        "-map", "0:a?",
        "-c:v", encoder,
        "-pix_fmt", "yuv420p",
        "-preset", preset,
        "-crf", str(crf),
        "-c:a", "copy",
        output_path,
    ])
    return cmd


def _run_blocking(cmd: list[str]) -> tuple[int, str, str]:
    """Synchronous subprocess wrapper, separated for ``to_thread`` use.

    Captures stdout + stderr without flooding the parent's logging
    pipeline. Test code monkeypatches this function to avoid spawning
    real ffmpeg processes.
    """
    proc = subprocess.run(  # noqa: S603 — argv list, no shell
        cmd,
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.returncode, proc.stdout or "", proc.stderr or ""


def _ffprobe_blocking(probe: str, media_path: str) -> tuple[int, str, str]:
    """Run ``ffprobe`` and return its JSON payload as a string."""
    proc = subprocess.run(  # noqa: S603 — argv list, no shell
        [
            probe,
            "-v", "quiet",
            "-print_format", "json",
            "-show_format",
            "-show_streams",
            media_path,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.returncode, proc.stdout or "", proc.stderr or ""


def _parse_probe(payload: str) -> dict[str, Any]:
    """Translate ffprobe JSON into the Protocol's flat dict shape.

    ffprobe gives us streams (video, audio, subtitle, …) and a top-
    level ``format`` block. We pull the first video stream's
    dimensions/fps/codec and the format's duration/size/container.
    """
    try:
        data = json.loads(payload)
    except (ValueError, TypeError):
        return {}

    out: dict[str, Any] = {}
    fmt = data.get("format") or {}
    if "duration" in fmt:
        try:
            out["duration_s"] = float(fmt["duration"])
        except (TypeError, ValueError):
            pass
    if "size" in fmt:
        try:
            out["file_size_bytes"] = int(fmt["size"])
        except (TypeError, ValueError):
            pass
    if "format_name" in fmt:
        # ffprobe returns comma-joined names ("mov,mp4,m4a,..."); take
        # the first one as a best-effort container label.
        out["container"] = str(fmt["format_name"]).split(",")[0]

    for stream in data.get("streams") or []:
        if stream.get("codec_type") == "video":
            if "width" in stream:
                out["width"] = int(stream["width"])
            if "height" in stream:
                out["height"] = int(stream["height"])
            codec_name = stream.get("codec_name")
            if codec_name:
                out["codec"] = str(codec_name)
            # ffprobe r_frame_rate is a fraction like "30000/1001".
            r_fr = stream.get("r_frame_rate") or ""
            if "/" in r_fr:
                num, den = r_fr.split("/", 1)
                try:
                    out["fps"] = float(num) / float(den) if float(den) else 0.0
                except (TypeError, ValueError, ZeroDivisionError):
                    pass
            break
    return out


class FFmpegLocalCompositor:
    """ffmpeg-driven local MediaCompositor.

    Runs every encode on the host CPU/GPU. ``is_local=True`` on the
    cost-guard record. Designed to be the V0 default — boring,
    inspectable, no cloud dependency.
    """

    name = "ffmpeg_local"
    supports_burned_captions = True
    supported_codecs: tuple[str, ...] = ("h264", "hevc", "av1", "vp9", "prores")

    def __init__(self, site_config: Any = None) -> None:
        self._site_config = site_config

    def _get(self, key: str, default: Any) -> Any:
        if self._site_config is None:
            return default
        return self._site_config.get(
            f"plugin.media_compositor.ffmpeg_local.{key}",
            default,
        )

    def _resolve_caption_style(self, *, width: int, height: int) -> dict[str, Any]:
        """Resolve caption burn styling for this render's orientation.

        Position: the legacy ``caption_position`` key overrides BOTH
        orientations when explicitly set; otherwise portrait
        (height > width) and landscape each resolve their own
        ``caption_position_{portrait,landscape}`` key and default.
        Font: the legacy ``caption_font_size`` key (raw ASS units) wins
        when explicitly set; otherwise ``caption_font_height_pct`` —
        percent of frame height, resolution-independent by construction
        (see the PlayResY note atop this module). Settings values arrive
        as strings from app_settings; ``''`` means unset per the
        NOT-NULL convention.
        """
        portrait = height > width
        raw_pos = str(self._get("caption_position", "") or "").strip().lower()
        if raw_pos in _CAPTION_ALIGNMENT:
            position = raw_pos
        else:
            orient_key = (
                "caption_position_portrait" if portrait
                else "caption_position_landscape"
            )
            orient_default = (
                _DEFAULT_CAPTION_POSITION_PORTRAIT if portrait
                else _DEFAULT_CAPTION_POSITION_LANDSCAPE
            )
            position = str(
                self._get(orient_key, orient_default) or orient_default
            ).strip().lower()
            if position not in _CAPTION_ALIGNMENT:
                position = orient_default

        font_size: int | None = None
        legacy_raw = self._get("caption_font_size", None)
        if legacy_raw not in (None, ""):
            try:
                legacy = int(legacy_raw)
            except (TypeError, ValueError):
                legacy = 0
            if legacy > 0:
                font_size = legacy
        if font_size is None:
            try:
                pct = float(
                    self._get(
                        "caption_font_height_pct",
                        _DEFAULT_CAPTION_FONT_HEIGHT_PCT,
                    )
                    or _DEFAULT_CAPTION_FONT_HEIGHT_PCT
                )
            except (TypeError, ValueError):
                pct = _DEFAULT_CAPTION_FONT_HEIGHT_PCT
            # Clamp: a typo'd 45 (meant 4.5) would reproduce the text wall
            # this percent semantics exists to prevent.
            pct = min(max(pct, 1.0), 15.0)
            font_size = _ass_font_size_from_pct(pct)

        return {
            "position": position,
            "font_size": font_size,
            "extra": str(self._get("caption_force_style_extra", "") or ""),
        }

    def _build_cost_guard(self, kwargs: dict[str, Any]) -> CostGuard:
        injected = kwargs.get("_cost_guard")
        if isinstance(injected, CostGuard):
            return injected
        site_config = kwargs.get("_site_config", self._site_config)
        pool = kwargs.get("_pool")
        if pool is None and site_config is not None:
            pool = getattr(site_config, "_pool", None)
        return CostGuard(site_config=site_config, pool=pool)

    def supports(
        self,
        *,
        codec: str,
        container: Literal["mp4", "webm", "mov", "mkv"],
    ) -> bool:
        allowed = _CONTAINER_CODECS.get(container)
        if allowed is None:
            return False
        return codec in allowed and codec in self.supported_codecs

    async def compose(
        self,
        request: CompositionRequest,
        **kwargs: Any,
    ) -> CompositionResult:
        if not bool(self._get("enabled", True)):
            return CompositionResult(
                success=False,
                error="FFmpegLocalCompositor disabled in app_settings",
            )

        # Cheap validation BEFORE we spawn anything.
        validation_error = _validate_inputs(request)
        if validation_error:
            return CompositionResult(success=False, error=validation_error)

        configured_binary = str(self._get("binary_path", _DEFAULT_BINARY) or _DEFAULT_BINARY)
        binary = _resolve_binary(configured_binary, _DEFAULT_BINARY)
        if binary is None:
            return CompositionResult(
                success=False,
                error=(
                    f"ffmpeg binary not found (configured={configured_binary!r}). "
                    "Install ffmpeg and set "
                    "plugin.media_compositor.ffmpeg_local.binary_path."
                ),
            )

        configured_probe = str(self._get("ffprobe_path", _DEFAULT_PROBE) or _DEFAULT_PROBE)
        probe = _resolve_binary(configured_probe, _DEFAULT_PROBE)
        # Probe is optional — the compose result tolerates a missing
        # ffprobe by leaving the verified-attrs fields at zero.

        preset = str(self._get("preset", _DEFAULT_PRESET) or _DEFAULT_PRESET)
        crf = int(self._get("crf", _DEFAULT_CRF) or _DEFAULT_CRF)
        audio_bitrate = str(self._get("audio_bitrate", _DEFAULT_AUDIO_BITRATE) or _DEFAULT_AUDIO_BITRATE)
        loglevel = str(self._get("loglevel", _DEFAULT_LOGLEVEL) or _DEFAULT_LOGLEVEL)
        hwaccel = str(self._get("hwaccel", "") or "")
        ken_burns_enabled = bool(
            self._get("ken_burns_enabled", _DEFAULT_KEN_BURNS_ENABLED),
        )
        try:
            ken_burns_zoom = float(
                self._get("ken_burns_zoom", _DEFAULT_KEN_BURNS_ZOOM)
                or _DEFAULT_KEN_BURNS_ZOOM,
            )
        except (TypeError, ValueError):
            ken_burns_zoom = _DEFAULT_KEN_BURNS_ZOOM
        try:
            ken_burns_zoom_per_s = float(
                self._get("ken_burns_zoom_per_second", _DEFAULT_KEN_BURNS_ZOOM_PER_S)
                or _DEFAULT_KEN_BURNS_ZOOM_PER_S,
            )
        except (TypeError, ValueError):
            ken_burns_zoom_per_s = _DEFAULT_KEN_BURNS_ZOOM_PER_S
        max_trim_pct = fill_max_trim_pct(self._site_config)
        caption_style = self._resolve_caption_style(
            width=request.width, height=request.height,
        )
        encoder = _ENCODER_FOR_CODEC[request.codec]

        cost_guard = self._build_cost_guard(kwargs)
        started = time.perf_counter()
        success = True
        error: str | None = None
        ffmpeg_log_tail = ""

        # Output dir must exist before ffmpeg writes.
        os.makedirs(os.path.dirname(os.path.abspath(request.output_path)) or ".", exist_ok=True)

        with tempfile.TemporaryDirectory(prefix="poindexter_compose_") as tmpdir:
            try:
                # 1. Normalize each scene.
                normalized_paths: list[str] = []
                for idx, scene in enumerate(request.scenes):
                    norm_path = os.path.join(tmpdir, f"scene_{idx:04d}.mp4")
                    # Per-scene Ken Burns override wins over the global switch
                    # — the end-card pins itself to a locked-off hold
                    # (getattr: older scene doubles predate the field).
                    scene_kb = getattr(scene, "ken_burns", None)
                    scene_kb_enabled = (
                        scene_kb if scene_kb is not None else ken_burns_enabled
                    )
                    cmd = _build_normalize_cmd(
                        binary=binary,
                        scene=scene,
                        output_path=norm_path,
                        width=request.width,
                        height=request.height,
                        fps=request.fps,
                        encoder=encoder,
                        preset=preset,
                        crf=crf,
                        audio_bitrate=audio_bitrate,
                        loglevel=loglevel,
                        hwaccel=hwaccel,
                        ken_burns_enabled=scene_kb_enabled,
                        ken_burns_zoom=ken_burns_zoom,
                        ken_burns_zoom_per_s=ken_burns_zoom_per_s,
                        scene_idx=idx,
                        max_trim_pct=max_trim_pct,
                    )
                    rc, _, err = await asyncio.to_thread(_run_blocking, cmd)
                    if rc != 0:
                        success = False
                        ffmpeg_log_tail = err.strip()[-1000:]
                        error = (
                            f"normalize step failed on scene[{idx}] "
                            f"(rc={rc}): {ffmpeg_log_tail or '(no stderr)'}"
                        )
                        break
                    normalized_paths.append(norm_path)

                # 2. Concat (only if normalize succeeded for all scenes). A
                # list whose scenes ask for transitions is joined with
                # crossfades instead (same total length); otherwise the
                # stream-copy concat, exactly as before.
                concat_path = os.path.join(tmpdir, "concat.mp4")
                transitions = plan_transitions(list(request.scenes)) if success else []
                if success and any(kind for kind, _ in transitions):
                    cmd = _build_transition_join_cmd(
                        binary=binary, paths=normalized_paths,
                        durations=[float(sc.duration_s) for sc in request.scenes],
                        transitions=transitions, output_path=concat_path, fps=request.fps,
                        encoder=encoder, preset=preset, crf=crf, audio_bitrate=audio_bitrate,
                        loglevel=loglevel,
                    )
                    rc, _, err = await asyncio.to_thread(_run_blocking, cmd)
                    if rc != 0:
                        success = False
                        ffmpeg_log_tail = err.strip()[-1000:]
                        error = f"transition join failed (rc={rc}): {ffmpeg_log_tail or '(no stderr)'}"
                elif success:
                    list_path = os.path.join(tmpdir, "concat_list.txt")
                    with open(list_path, "w", encoding="utf-8") as f:
                        for p in normalized_paths:
                            # concat demuxer escapes single quotes in
                            # paths — safe to assume tempdir paths
                            # don't include them here.
                            f.write(f"file '{p}'\n")
                    cmd = _build_concat_cmd(
                        binary=binary,
                        list_path=list_path,
                        output_path=concat_path,
                        loglevel=loglevel,
                    )
                    rc, _, err = await asyncio.to_thread(_run_blocking, cmd)
                    if rc != 0:
                        success = False
                        ffmpeg_log_tail = err.strip()[-1000:]
                        error = f"concat step failed (rc={rc}): {ffmpeg_log_tail or '(no stderr)'}"

                # 2.5 Narration overlay (optional). Lay the full-length
                # voiceover over the WHOLE concat at full volume. Scenes are
                # silent (per-scene narration is no longer used by the shot-list
                # renderer), so this single stream is the audio for the entire
                # video — fixing the bug where a multi-scene narration bound to
                # scene 0 cut off at the first transition. Runs BEFORE the
                # ambient mix so the music sits under the voice.
                stage_in = concat_path
                if success and request.narration_track_path:
                    # Pad the visual track to the narration when the voiceover
                    # runs longer than the assembled scenes, so the speaker is
                    # never cut off mid-sentence (the 9:16 short profile caps
                    # its shot list shorter than a ~150-word script's TTS).
                    # Best-effort: needs ffprobe — without it we fall back to
                    # the legacy duration=first overlay (video = source of truth).
                    video_pad_s = 0.0
                    if probe is not None:
                        _, v_out, _ = await asyncio.to_thread(
                            _ffprobe_blocking, probe, concat_path,
                        )
                        _, a_out, _ = await asyncio.to_thread(
                            _ffprobe_blocking, probe, request.narration_track_path,
                        )
                        video_pad_s = _compute_narration_pad_s(
                            video_dur_s=float(
                                _parse_probe(v_out).get("duration_s", 0.0),
                            ),
                            narration_dur_s=float(
                                _parse_probe(a_out).get("duration_s", 0.0),
                            ),
                            tail_pad_s=float(
                                self._get(
                                    "narration_tail_pad_s",
                                    _DEFAULT_NARRATION_TAIL_PAD_S,
                                )
                                or _DEFAULT_NARRATION_TAIL_PAD_S,
                            ),
                        )
                    narrated_path = os.path.join(tmpdir, "narrated.mp4")
                    cmd = _build_soundtrack_mix_cmd(
                        binary=binary,
                        video_in=stage_in,
                        soundtrack_path=request.narration_track_path,
                        soundtrack_dbfs=0.0,  # full-volume voiceover
                        encoder=encoder,
                        preset=preset,
                        crf=crf,
                        audio_bitrate=audio_bitrate,
                        loglevel=loglevel,
                        hwaccel=hwaccel,
                        normalize=False,  # sum over silence → keep voice at 100%
                        video_pad_s=video_pad_s,
                    ) + [narrated_path]
                    rc, _, err = await asyncio.to_thread(_run_blocking, cmd)
                    if rc != 0:
                        success = False
                        ffmpeg_log_tail = err.strip()[-1000:]
                        error = (
                            f"narration overlay failed (rc={rc}): "
                            f"{ffmpeg_log_tail or '(no stderr)'}"
                        )
                    else:
                        stage_in = narrated_path

                # 3. Soundtrack (ambient) mix (optional) — mixed UNDER the
                # narration. normalize=False so the voice stays at full volume
                # rather than being halved by the presence of a quiet bed.
                if success and request.soundtrack_path:
                    mixed_path = os.path.join(tmpdir, "mixed.mp4")
                    cmd = _build_soundtrack_mix_cmd(
                        binary=binary,
                        video_in=stage_in,
                        soundtrack_path=request.soundtrack_path,
                        soundtrack_dbfs=request.soundtrack_dbfs,
                        duck=bool(getattr(request, "soundtrack_duck", False)) and bool(request.narration_track_path),
                        loop_soundtrack=True,  # ~47s bed under a longer video
                        encoder=encoder,
                        preset=preset,
                        crf=crf,
                        audio_bitrate=audio_bitrate,
                        loglevel=loglevel,
                        hwaccel=hwaccel,
                        normalize=False,
                    ) + [mixed_path]
                    rc, _, err = await asyncio.to_thread(_run_blocking, cmd)
                    if rc != 0:
                        success = False
                        ffmpeg_log_tail = err.strip()[-1000:]
                        error = f"soundtrack mix failed (rc={rc}): {ffmpeg_log_tail or '(no stderr)'}"
                    else:
                        stage_in = mixed_path

                # 3.5 Overlays (optional): timed transparent graphics over the
                # joined picture, under the captions burned next. One that
                # names a missing file is skipped, never fatal: the cut without
                # a label beats no cut.
                live_overlays = [
                    ov for ov in (request.overlays or [])
                    if ov.path and os.path.exists(ov.path) and float(ov.end_s) > float(ov.start_s)
                ]
                if success and live_overlays:
                    overlaid_path = os.path.join(tmpdir, "overlaid.mp4")
                    cmd = _build_overlay_cmd(
                        binary=binary, video_in=stage_in, overlays=live_overlays,
                        fps=request.fps, encoder=encoder, preset=preset, crf=crf,
                        loglevel=loglevel, output_path=overlaid_path,
                    )
                    rc, _, err = await asyncio.to_thread(_run_blocking, cmd)
                    if rc != 0:
                        success = False
                        ffmpeg_log_tail = err.strip()[-1000:]
                        error = f"overlay step failed (rc={rc}): {ffmpeg_log_tail or '(no stderr)'}"
                    else:
                        stage_in = overlaid_path

                # 4. Burn captions (optional). When no caption track is
                # provided this is a no-op and we copy the previous
                # stage's file to the requested output path.
                if success:
                    if request.caption_track_path:
                        cmd = _build_burn_captions_cmd(
                            binary=binary,
                            video_in=stage_in,
                            caption_path=request.caption_track_path,
                            encoder=encoder,
                            preset=preset,
                            crf=crf,
                            loglevel=loglevel,
                            hwaccel=hwaccel,
                            output_path=request.output_path,
                            caption_position=caption_style["position"],
                            caption_font_size=caption_style["font_size"],
                            force_style_extra=caption_style["extra"],
                        )
                        rc, _, err = await asyncio.to_thread(_run_blocking, cmd)
                        if rc != 0:
                            success = False
                            ffmpeg_log_tail = err.strip()[-1000:]
                            error = (
                                f"caption burn failed (rc={rc}): "
                                f"{ffmpeg_log_tail or '(no stderr)'}"
                            )
                    else:
                        shutil.copyfile(stage_in, request.output_path)

            except Exception as exc:
                success = False
                error = f"{type(exc).__name__}: {exc}"
                logger.exception("[ffmpeg_local] compose raised")

            duration_ms = int((time.perf_counter() - started) * 1000)

        # Verify the output by probing it (best-effort).
        probed: dict[str, Any] = {}
        if success and probe and os.path.exists(request.output_path):
            try:
                rc, payload, _ = await asyncio.to_thread(
                    _ffprobe_blocking, probe, request.output_path,
                )
                if rc == 0:
                    probed = _parse_probe(payload)
            except Exception as exc:
                logger.warning("[ffmpeg_local] ffprobe failed: %s", exc)

        # Cost-guard: local provider, electricity-only.
        try:
            await cost_guard.record_usage(
                provider=f"compositor.{self.name}",
                model=request.codec,
                prompt_tokens=0,
                completion_tokens=0,
                phase=str(kwargs.get("phase", "compose")),
                task_id=kwargs.get("task_id"),
                success=success,
                duration_ms=duration_ms,
                is_local=True,
            )
        except Exception as exc:
            logger.warning("[ffmpeg_local] cost recording failed: %s", exc)

        file_size = 0
        if success and os.path.exists(request.output_path):
            try:
                file_size = os.path.getsize(request.output_path)
            except OSError:
                pass

        return CompositionResult(
            success=success,
            output_path=request.output_path if success else None,
            duration_s=float(probed.get("duration_s", 0.0)),
            width=int(probed.get("width", 0)),
            height=int(probed.get("height", 0)),
            fps=int(probed.get("fps", 0) or 0),
            codec=str(probed.get("codec", "") or ""),
            file_size_bytes=file_size,
            error=error,
            cost_usd=0.0,
            electricity_kwh=cost_guard.estimate_local_kwh(duration_ms=duration_ms),
            metadata={
                "binary": binary,
                "encoder": encoder,
                "preset": preset,
                "crf": crf,
                "hwaccel": hwaccel,
                "duration_ms": duration_ms,
                "scene_count": len(request.scenes),
                "ffmpeg_log_tail": ffmpeg_log_tail,
            },
        )

    async def probe(
        self,
        media_path: str,
    ) -> dict[str, Any]:
        if not media_path or not os.path.exists(media_path):
            return {}

        configured_probe = str(self._get("ffprobe_path", _DEFAULT_PROBE) or _DEFAULT_PROBE)
        binary = _resolve_binary(configured_probe, _DEFAULT_PROBE)
        if binary is None:
            return {}

        try:
            rc, payload, _ = await asyncio.to_thread(
                _ffprobe_blocking, binary, media_path,
            )
        except Exception as exc:
            logger.warning("[ffmpeg_local] probe raised: %s", exc)
            return {}
        if rc != 0:
            return {}

        out = _parse_probe(payload)
        try:
            out["file_size_bytes"] = os.path.getsize(media_path)
        except OSError:
            pass
        return out
