"""ShotListRenderer — assemble a video from a VideoShotList.

The shot list (``schemas/video_shot_list.VideoShotList``) is the seam
between the LLM director (decides what each shot should be) and this
renderer (assembles a final MP4 from per-shot clips + the lane's
narration). ``media_pipeline`` loads the list saved with the task and calls
this once per lane (long, Short).

Per-source dispatch (``_render_one_shot``):

- ``image_gen``: one generated still, held for ``duration_s``
- ``image_kenburns``: one generated still with Ken Burns motion
- ``keyframes``: two generated stills of one moment, joined by a transition
- ``pexels``: a real Pexels video clip, else a real photo. On a miss the
  renderer holds over the prior clip rather than generating a person.
- ``generative`` / ``wan21``: a hero clip. Renders the still, then animates it
  with the shot's ``motion`` through the provider that
  ``video_generative_provider`` names.
- ``presenter``: the niche's persona speaking the shot's narration
- ``card``: a graphic drawn by code (``services/short_graphics.py``)
- ``cli_demo``: a pre-recorded clip of the real CLI
- ``holdover``: the prior clip, continued

A video clip shorter than its scene plays once and continues on its final
frame (``_scenes_for_plan``). It never loops.

Concat happens via ``FFmpegLocalCompositor`` (the ``MediaCompositor``
plugin): normalization, Ken Burns zoompan for stills, narration mix, captions.

Every shot's render result lands in ``audit_log`` as a
``video_shot_rendered`` event so operators can see which clips
succeeded without grepping container logs.
"""

from __future__ import annotations

import asyncio
import difflib
import json
import logging
import math
import os
import re
import shutil
import tempfile
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from functools import partial
from pathlib import Path
from typing import Any

import httpx

from poindexter.plugins.media_compositor import CompositionRequest, CompositionScene
from poindexter.schemas.video_shot_list import _DEMO_ID_RE, Shot, VideoShotList
from poindexter.services.media_compositors.ffmpeg_local import (
    KEN_BURNS_CENTER,
    build_fit_filter,
    fill_max_trim_pct,
)
from poindexter.services.settings_defaults import DEFAULTS, default_int
from poindexter.services.video_providers import configured_animator
from poindexter.services.video_renderers.shot_vision_qa import ShotQAResult, score_shot_frame
from poindexter.utils.exception_format import describe_exception
from poindexter.utils.findings import emit_finding

logger = logging.getLogger(__name__)

# A caller-supplied per-shot progress callback: ``(step, pct) -> awaitable``.
# The Plan-4 media atom wires this to a live_activity ``media`` row so the
# console pulse shows real per-shot render progress; ``None`` (the default, and
# the legacy caller) renders silently.
ProgressCb = Callable[[str, "int | None"], Awaitable[None]]


# Hero clip-duration cap. The wan-server truncates at 121 frames (its
# _MAX_FRAMES), which is ~5s at the TI2V-5B-native 24fps — asking for more
# yields a shorter-than-scheduled clip the compositor loop-fills with a
# visible jump cut. The director prompt caps generative shots at 5s to
# match; defensive ceiling here in case the director sneaks one through.
_WAN21_MAX_DURATION_S = 5

# Hero (i2v) render geometry — Wan 2.2 TI2V-5B's documented 720P working
# range. Overridable per-install via the ``video_hero_width`` /
# ``video_hero_height`` / ``video_hero_fps`` app_settings; portrait lanes
# swap width/height. The prior defaults (832×480@16fps) were the Wan 2.1
# 1.3B native profile left behind by the Piece-4 model swap — off the 5B's
# training distribution, so clips came out soft.
# Wan 2.2 TI2V-5B's documented 480P working range. NOT the 720P range it also
# supports: i2v activation memory scales ~quadratically with the plate, and at
# 1152x640 the model peaked ~25-26 GB — enough that a single co-resident (the
# writer LLM, the vision model, image-gen) OOM'd it by as little as 320 MiB on
# a 32 GB card, and it cannot fit an 8-16 GB consumer card at all. At 832x480
# it peaks ~19-20 GB and generated 4-for-4 on the 2026-08-07 validation runs.
# The compositor upscales the clip to the canvas, so the visible cost is
# nil at feed scale. Operators with headroom raise video_hero_width/height.
_HERO_DEFAULT_WIDTH = 832
_HERO_DEFAULT_HEIGHT = 480
_HERO_DEFAULT_FPS = 24

# Motion direction appended to the wan prompt when a (pre-motion-field,
# frozen) shot list carries no ``motion``. Overridable via
# ``video_hero_motion_default``. Deliberately generic-but-animated: the
# failure mode it guards against is the i2v model receiving only the
# still's own description and animating nothing.
_HERO_MOTION_FALLBACK = (
    "slow cinematic push-in with gentle parallax; ambient particles and "
    "light drift softly; smooth continuous motion, stable composition"
)

# Sources worth a second try on a vision-QA miss. image_gen/wan21/generative
# get a fresh random seed each call; pexels can't reseed a stock search, but
# CAN ask for the next-ranked result (see ``candidate_index`` on
# ``_render_pexels_image``) — production data showed 8/8 shot_quality_fallback
# findings in 30 days were pexels shots with zero retry path, so it's included.
# ``cli_demo`` is deliberately absent: it is a pre-baked deterministic
# recording, so a "regen" replays identical frames and only burns a QA pass.
_REGENERABLE_SOURCES = frozenset(
    {"image_gen", "image_kenburns", "wan21", "generative", "pexels"},
)

# Hero sources — generative image-to-video clips. The most expensive +
# failure-prone source, so the per-video count is capped (spec §3.3).
_HERO_SOURCES = frozenset({"generative", "wan21"})

# Presenter source — a talking-head clip of the niche's persona speaking the
# shot's narration window (ComfyUI provider speech path, Wan 2.2 S2V). ~7 min
# and the whole card per 4.8 s chunk, so it is capped per video like heroes
# and deliberately NOT regenerable: a vision-QA "regen" would cost another
# full render for a stochastic gain.
_PRESENTER_SOURCE = "presenter"


@dataclass
class ShotRenderResult:
    """Outcome of rendering one shot."""

    idx: int
    source: str
    success: bool
    clip_path: str | None = None
    duration_s: float = 0.0
    error: str | None = None
    # Hero shots only: the image-gen init still the clip was animated from.
    # A clip judged bad only at its end can fall back to it (``_finalize_pass``).
    still_path: str | None = None


@dataclass
class ShotListRenderResult:
    """Outcome of a full shot-list render."""

    success: bool
    output_path: str | None = None
    file_size_bytes: int = 0
    duration_s: float = 0.0
    shots_rendered: int = 0
    shots_total: int = 0
    shots_substituted: int = 0
    shots_carded: int = 0
    error: str | None = None


@dataclass
class _QAConfig:
    """Render-check loop tunables, read once per render off the DI seam, plus
    the per-render context the stock-fit judge needs: what the video is about
    and the words spoken over each shot (``qa.video_stock_fit``)."""

    enabled: bool
    threshold: float
    max_retries: int
    topic: str = ""
    narration: dict[int, str] = field(default_factory=dict)


@dataclass
class _ShotState:
    """Per-shot working state threaded across the render → score → repair →
    finalize passes.

    The two-pass split exists to stop the image-gen↔vision-model GPU thrash: the
    old per-shot loop ran ``render → score`` for each shot, so every vision
    call evicted image-gen and the next shot's render paid a ~133s cold reload.
    Batching all renders, then all scores, keeps each model resident for a
    whole pass. ``_ShotState`` is the mutable carrier that lets the later
    passes update a shot's best result/score without re-rendering.
    """

    shot: Shot
    result: ShotRenderResult  # best result so far (fresh render, or best regen)
    is_reused: bool  # True ⇒ holdover / pexels-miss (reused a prior clip; never scored)
    qa: ShotQAResult | None = None  # best score (None ⇒ unscored / couldn't score)
    attempts: int = 0  # regen rounds spent on this shot
    rung: str = "primary"  # fill provenance: primary | substitute | card | dropped | kept (a cached clip, final)
    # A render of this shot ended in a detail collapse, the incumbent's or a
    # candidate that lost keep-best. Every later re-roll holds the camera
    # (``_candidate_shot``): the shot's own motion is the likeliest cause.
    collapse_seen: bool = False
    # Re-rolls of this shot that re-animated a vetted still rather than
    # rendering a new one (``_reanimation_still``).
    reanimations: int = 0


def _build_qa_config(site_config: Any) -> _QAConfig:
    """Read the render-check tunables off the site_config DI seam.

    ``site_config=None`` (the legacy/test path, and the captionless
    ``video_service`` caller) ⇒ disabled, so the existing render behaviour
    and its whole test suite are unaffected. Defaults mirror
    ``settings_defaults.py`` (enabled / 60 / 2).
    """
    if site_config is None:
        return _QAConfig(enabled=False, threshold=60.0, max_retries=2)
    enabled = str(
        site_config.get("video_shot_qa_enabled", "true") or "true",
    ).strip().lower() in ("true", "1", "yes")
    try:
        threshold = float(site_config.get("video_shot_qa_threshold", "60") or "60")
    except (TypeError, ValueError):
        threshold = 60.0
    try:
        max_retries = int(site_config.get("video_shot_qa_max_retries", "2") or "2")
    except (TypeError, ValueError):
        max_retries = 2
    return _QAConfig(
        enabled=enabled, threshold=threshold, max_retries=max(0, max_retries),
    )


async def _log_shot_audit(
    pool: Any,
    *,
    post_id: str,
    shot_result: ShotRenderResult,
    qa_score: float | None = None,
    qa_outcome: str | None = None,
    rung: str = "primary",
) -> None:
    """Best-effort audit_log insert for a single shot's render result.

    Operator-visible in the audit-log dashboard so the per-source
    success rate can be monitored without grepping container logs.
    Failures here MUST NOT take the render down.
    """
    if pool is None:
        return
    try:
        await pool.execute(
            """
            INSERT INTO audit_log (event_type, source, details, severity)
            VALUES ($1, 'shot_list_renderer', $2::jsonb, $3)
            """,
            "video_shot_rendered",
            json.dumps({
                "post_id": post_id,
                "shot_idx": shot_result.idx,
                "source": shot_result.source,
                "success": shot_result.success,
                "duration_s": shot_result.duration_s,
                "error": shot_result.error,
                "qa_score": qa_score,
                "qa_outcome": qa_outcome,
                "rung": rung,
            }),
            "info" if shot_result.success else "warning",
        )
    except Exception as exc:  # noqa: BLE001
        # Warn rather than emit_finding: a finding IS an audit_log row
        # (emit_finding -> audit_log_bg), so a finding about a broken audit_log
        # would vanish in the very outage it reports. Loki survives a DB outage.
        # This row is the per-source success-rate signal this helper's docstring
        # promises, so losing it silently blanks that dashboard — including the
        # warning-severity rows written for FAILED shots. Per-shot volume is
        # bounded (single-digit-to-~20 per list), so a plain warning is fine.
        logger.warning(
            "[SHOT_LIST] audit_log insert failed for shot %d (the render itself "
            "is unaffected; the per-source success-rate view will under-report): %s",
            shot_result.idx, describe_exception(exc),
        )


async def _render_image_gen_image(
    *,
    prompt: str,
    output_path: str,
    image_gen_url: str,
    http_client_factory: Any,
    render_timeout: int = 240,
    width: int | None = None,
    height: int | None = None,
) -> bool:
    """Render one image-gen image to disk via the image-gen server.

    Writes the PNG to a caller-supplied path. Returns True when the
    PNG is on disk. ``width``/``height`` ride the request when set (the
    hero path asks for the video-aspect frame so the i2v init image and
    its Ken-Burns fallback both match the lane); unset → the server's
    default square.
    """
    import httpx

    from poindexter.services.video_service import _consume_image_gen_response

    neg = (
        "text, words, letters, watermark, face, person, hands, blurry, "
        "low quality, distorted, ugly, deformed"
    )
    body: dict[str, Any] = {
        "prompt": prompt,
        "negative_prompt": neg,
        # steps / guidance_scale omitted — the image-gen server's
        # per-model registry drives them (z_image_turbo is
        # guidance-distilled: 9 steps / CFG 0). image-gen-Turbo's
        # hardcoded 4 / 1.0 produced degraded frames. Matches the
        # inline-image path (replace_inline_images). #image-zimage-and-variety.
    }
    if width:
        body["width"] = int(width)
    if height:
        body["height"] = int(height)
    try:
        async with http_client_factory(
            timeout=httpx.Timeout(float(render_timeout), connect=5.0),
        ) as client:
            resp = await client.post(
                f"{image_gen_url}/generate",
                json=body,
                timeout=render_timeout,
            )
            got = await _consume_image_gen_response(
                resp,
                image_gen_url=image_gen_url,
                output_path=output_path,
                frame_label=f"shot image-gen {os.path.basename(output_path)}",
            )
            return got is not None
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "[SHOT_LIST] image-gen render failed for %s: %s",
            os.path.basename(output_path), describe_exception(exc),
        )
        return False


async def _render_pexels_image(
    *,
    query: str,
    output_path: str,
    api_key: str,
    orientation: str,
    http_client_factory: Any,
    candidate_index: int = 0,
) -> bool:
    """Fetch a real stock photo from Pexels and write it to ``output_path``.

    The director routes human / real-world shots to ``source="pexels"`` on
    purpose (its HUMAN-SUBJECT POLICY — AI faces/hands are the strongest
    "AI slop" tell). This wires the EXISTING ``PexelsProvider`` so those
    shots get actual footage instead of the old behaviour, which ignored the
    configured key and image-gen-generated the human query (six-fingered hands).

    ``candidate_index`` picks WHICH ranked search result to use — 0 (default)
    is the top result, the common case. A vision-QA regen attempt passes a
    higher index so the retry is a genuinely different photo rather than
    re-fetching the same top result (Pexels search is deterministic, so a
    bare retry with ``candidate_index=0`` would just repeat the miss). Only
    fetches as many results as needed (``per_page=candidate_index+1``) so the
    common no-regen path stays a single-result query. Clamped to whatever
    Pexels actually returns — a thin result set reuses the last candidate
    rather than raising.

    Returns True only when a JPG is on disk. On any miss the caller holds
    over the prior clip rather than image-gen-faking the subject.
    """
    if not api_key or not query.strip():
        return False

    import httpx

    from poindexter.services.image_providers.pexels import PexelsProvider

    try:
        results = await PexelsProvider().fetch(
            query,
            {
                "api_key": api_key,
                "orientation": orientation,
                "per_page": candidate_index + 1,
            },
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("[SHOT_LIST] Pexels search failed for %r: %s", query, describe_exception(exc))
        return False

    if not results:
        return False

    idx = min(candidate_index, len(results) - 1)
    url = results[idx].url
    try:
        async with http_client_factory(
            timeout=httpx.Timeout(30.0, connect=5.0),
        ) as client:
            resp = await client.get(url, timeout=30)
            resp.raise_for_status()
            with open(output_path, "wb") as fh:
                fh.write(resp.content)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[SHOT_LIST] Pexels download failed for %s: %s", url, describe_exception(exc))
        return False

    return os.path.exists(output_path) and os.path.getsize(output_path) > 0


async def _render_pexels_video(
    *,
    query: str,
    output_path: str,
    api_key: str,
    orientation: str,
    http_client_factory: Any,
    candidate_index: int = 0,
) -> bool:
    """Fetch a real Pexels stock VIDEO clip and write it to ``output_path``.

    Tried BEFORE the still-photo path in ``_render_one_shot`` — the director
    prompt has always told the LLM that ``source="pexels"`` shots are "stock
    video clips" / "real footage", but this renderer only ever wired up
    still photos until now. Real motion beats a static hold when Pexels
    actually has footage for the query; ``_render_pexels_image`` remains the
    fallback for queries with no video match (niche/abstract subjects are
    more likely to have a photo than a video).

    Same ``candidate_index`` regen convention as the photo path — see
    ``_render_pexels_image``. Returns True only when an MP4 is on disk;
    the compositor's existing ``-stream_loop -1`` + ``-t`` handling trims
    or loops whatever length Pexels returns to the shot's ``duration_s``,
    so no special duration-matching is needed here.
    """
    if not api_key or not query.strip():
        return False

    import httpx

    from poindexter.services.image_providers.pexels_video import PexelsVideoProvider

    try:
        results = await PexelsVideoProvider().fetch(
            query,
            {
                "api_key": api_key,
                "orientation": orientation,
                "per_page": candidate_index + 1,
            },
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "[SHOT_LIST] Pexels video search failed for %r: %s", query, describe_exception(exc),
        )
        return False

    if not results:
        return False

    idx = min(candidate_index, len(results) - 1)
    url = results[idx].file_url
    try:
        async with http_client_factory(
            timeout=httpx.Timeout(30.0, connect=5.0),
        ) as client:
            resp = await client.get(url, timeout=30)
            resp.raise_for_status()
            with open(output_path, "wb") as fh:
                fh.write(resp.content)
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "[SHOT_LIST] Pexels video download failed for %s: %s", url, describe_exception(exc),
        )
        return False

    return os.path.exists(output_path) and os.path.getsize(output_path) > 0


# Free-VRAM ladder for the hero plate, widest first. i2v activation memory
# scales ~quadratically with the plate, so a step down buys real headroom.
# The gap this closes (2026-08-08): the dispatcher pre-gates on
# media_render_min_free_vram_gb, but the DESKTOP keeps allocating after that
# check — Chrome, the Electron apps and the COSMIC shell held ~3 GB on GPU0
# while wan wanted 26.7 GB of a 32.6 GB card, and the hero OOM'd on its last
# 320 MiB. Same code went 4-for-4 hours earlier on a quieter desktop; the
# operator should not have to close their browser to get motion.
# Plates wan can render at ACCEPTABLE QUALITY, widest first, with the free
# VRAM each needs. There is no rung below 704x400 on purpose.
#
# The 2026-08-08 version of this ladder went down to 512x320 on the theory
# that "a smaller clip upscaled still reads as motion". It does not. Every
# hero rendered at the 512x320 floor came back as neon morphing garbage —
# nonsensical colours and shapes — and the compositor then upscaled that to
# 1080p, which made it worse. The operator's words: "total slop". A clean
# Ken Burns still is FAR better than degraded generative video, so below the
# quality floor this function declines to animate rather than shipping mush.
# Prometheus scrapes GPU memory every ~10s and the worker has no nvidia-smi,
# so one sample right after a reclaim reports the pre-reclaim figure. Sample
# across a scrape interval and keep the max.
_FREE_VRAM_SAMPLES = 4
# Hero headroom wait (2026-09-22): poll cadence while the reclaim ladder's
# evictions land. Budget is ``video_hero_reclaim_wait_s`` (default 120).
_HERO_HEADROOM_POLL_S = 5.0
_HERO_RECLAIM_WAIT_DEFAULT_S = 120.0
_FREE_VRAM_SAMPLE_GAP_S = 4.0
# Newcomer detection (2026-09-23). The co-resident clear runs once, BEFORE a
# headroom wait, so a model that lands DURING the wait was never evicted: an
# unrelated local app loaded an 18 GB Ollama model 78 s into a hero wait
# (headroom 25.8 -> 7.4 GB) and the hero shipped as a still. A reading this
# far below the previous one means something loaded, so the wait clears again.
_NEWCOMER_DROP_GB = 2.0
# How many re-clears one wait may run (``video_reclaim_reclear_max``). Bounded
# because each re-clear makes the newcomer reload on its next call, and an
# unbounded loop against a client that keeps calling is a model-thrash loop.
# Those freeze the desktop (reference_ollama_model_thrash_freezes_desktop).
_RECLEAR_MAX_DEFAULT = 2


def _reclear_max(site_config: Any) -> int:
    if site_config is None:
        return _RECLEAR_MAX_DEFAULT
    try:
        return max(0, int(site_config.get_int("video_reclaim_reclear_max", _RECLEAR_MAX_DEFAULT)))
    except Exception:  # noqa: BLE001  # silent-ok: a settings read must not decide a render
        return _RECLEAR_MAX_DEFAULT


def _newcomer_landed(previous: float | None, current: float | None, target: float) -> bool:
    """Did something load onto the card between two headroom readings?"""
    return (
        previous is not None and current is not None and current < target
        and previous - current >= _NEWCOMER_DROP_GB
    )


async def _evict_newcomers(*, evict_ollama: bool) -> None:
    """Clear what can land on the card mid-wait, with no restart side effects.

    Deliberately NOT the full pre-hero clear: its image-gen hard rung QUEUES A
    RESTART when it frees nothing while the card is short, and "short because
    of someone else's model" is exactly this situation (the reclaim
    restart-storm trap). Ollama's eviction is confirmed against ``/api/ps``,
    and RIFE only drops an idle model. speaches is left alone: its unload API
    deadlocks it (2026-09-24), and its idle Whisper leaves on its own
    ``WHISPER__TTL`` timer.
    """
    try:
        from poindexter.services.gpu_scheduler import gpu

        if evict_ollama:
            await gpu._unload_ollama_models()
        await gpu._unload_rife()
    except Exception as exc:  # noqa: BLE001  # silent-ok: best-effort, logged
        logger.warning(
            "[SHOT_LIST] mid-wait newcomer eviction failed (%s) — the wait "
            "carries on with what the card has", describe_exception(exc),
        )


def _hero_evicts_ollama(site_config: Any) -> bool:
    try:
        return (
            site_config.get_bool("video_hero_evict_ollama", True)
            if site_config is not None else True
        )
    except Exception:  # noqa: BLE001  # silent-ok: default to the documented behaviour
        return True

# Quality-validated hero plates, (width, height), landscape-first — the caller
# swaps for portrait. Ordered largest-first: the first plate whose free-VRAM
# requirement the card clears wins. "full" is 832x480, "floor" is 704x400.
#
# There is deliberately NO plate above 832x480 on this hardware. For wan, the
# base + k*pixels fit below puts 896x512 at ~29.3 GB required and 960x544 at
# ~31.7 GB on a 31.8 GB card, so a larger plate could never fire; adding one
# would be dead code that makes the ceiling look higher than it is.
_HERO_PLATES: tuple[tuple[int, int], ...] = ((832, 480), (704, 400))
_HERO_PLATE_ROLES: tuple[str, ...] = ("full", "floor")

# Free VRAM (GB) each plate needs BEFORE the render starts, per animator:
# ``(full, floor)``. Operator-tunable per install as
# ``video_hero_{full,floor}_plate_min_free_gb_{wan21,comfyui}``; these are the
# defaults, and ``settings_defaults.py`` seeds the same values.
#
# Per animator because the footprint belongs to the engine, not the plate. One
# shared table is how wan's calibration came to gate ComfyUI: after the
# 2026-09 provider flip every hero read 26.1-26.9 GB against wan's 27.0 bar
# and shipped at 704x400, while ComfyUI renders 832x480 at full speed in far
# less (below). The animator follows ``video_generative_provider`` exactly as
# ``_render_generative_clip`` resolves it: ``comfyui``, else wan21.
#
# wan21 — the diffusers wan-server, Wan 2.2 TI2V-5B, no offload, so short of
# its peak it OOMs. Prometheus ``nvidia_gpu_process_memory_mib`` over the 7d to
# 2026-08-28: it peaked at 25.1-25.3 GB across 8 render sessions at 832x480,
# so 27.0 carries ~1.8 GB over the measured peak. Fitting base + k*pixels
# through both plates recovers a ~10 GB model base and ~42.5 GB/Mpx of
# activations, which reproduces 27.0 and 22.0.
#
# comfyui — Wan 2.2 14B fp8 two-expert i2v, prod regime (20 steps, cfg 3.5, no
# LoRA, 81 frames). Measured 2026-09-25 with nvidia-smi at 1 s per process and
# 250 ms per device, rendering a real f555bedc hero under ballast to set the
# gate reading (docs/architecture/video-render-vram-gate.md has the runs). Its
# peak is NOT its requirement: ComfyUI 0.36 runs comfy-aimdo, which grows into
# whatever the card has free and pages weights back out under NVML pressure.
# On an empty card both plates peaked near 24 GiB and left the card ~2.2 GiB
# free — 704x400 held MORE than 832x480, because its smaller activations left
# room to keep the text encoder cached. Paging costs almost nothing (each
# step is ~17 s of compute), so 832x480 still rendered at full speed from a
# 15.9 GiB reading — but its load transient then took the whole card to
# 673 MiB free, and this card also drives the desktop. The thresholds are
# therefore the lowest readings where the render ran at full speed AND the
# card never dropped below 2 GiB free: 832x480 at 21.9 GiB (368 s vs 392 s
# on an empty card, lowest 2,053 MiB free), 704x400 at 20.3 GiB (237 s vs
# 226 s, lowest 2,257 MiB free).
_HERO_PLATE_MIN_FREE_GB: dict[str, tuple[float, float]] = {
    "wan21": (27.0, 22.0),
    "comfyui": (22.0, 20.5),
}


async def _live_free_vram_gb(site_config: Any) -> float | None:
    """Device-level free VRAM (GB) read LIVE from the wan server, or None.

    The Prometheus path (``GPURegistry.free_gb``) is authoritative for slow
    signals but lags ~40s worst case — 10s exporter refresh plus a 30s scrape
    — and this decision happens milliseconds after a reclaim frees ~25GB.
    Measured 2026-08-09: Prometheus reported 29342 MiB used while nvidia-smi
    showed 16955, so the plate gate skipped every hero as "no room" on a card
    that had just been cleared for it.

    wan runs ON the card and answers from NVML's device counter, so its
    ``/health`` is exact and instant, and polling it creates no CUDA context
    (since 2026-09-25; ``device_free_source`` says ``"cuda"`` on an image
    whose NVML is unusable, where the read goes through
    ``torch.cuda.mem_get_info`` as before). None means "ask Prometheus
    instead".
    """
    try:
        import httpx

        from poindexter.services.video_providers.wan2_1 import _resolve_server_url

        url = _resolve_server_url({}, site_config).rstrip("/") + "/health"
        async with httpx.AsyncClient(timeout=httpx.Timeout(5.0)) as client:
            resp = await client.get(url)
        if resp.status_code != 200:
            return None
        payload = resp.json()
        free_mb = payload.get("device_free_mb")
        if free_mb is None:
            return None  # older wan build — fall back to Prometheus
        # wan's own pool is reusable BY wan, so add it back.
        own_mb = float(payload.get("vram_used_mb") or 0.0)
        return (float(free_mb) + own_mb) / 1024.0
    except Exception:  # noqa: BLE001
        # silent-ok: this is the preferred source, not the only one; the
        # Prometheus fallback below still applies.
        return None


async def _wan_resident_gb(site_config: Any) -> float:
    """VRAM wan currently holds, in GB — 0.0 when unknown or unloaded.

    Read from the wan server's own ``/health`` (``vram_used_mb``) rather than
    inferred, and fail-soft to 0.0: under-counting only makes the plate check
    more conservative, never less.
    """
    try:
        import httpx

        from poindexter.services.video_providers.wan2_1 import _resolve_server_url

        url = _resolve_server_url({}, site_config).rstrip("/") + "/health"
        async with httpx.AsyncClient(timeout=httpx.Timeout(5.0)) as client:
            resp = await client.get(url)
        if resp.status_code != 200:
            return 0.0
        return float(resp.json().get("vram_used_mb") or 0.0) / 1024.0
    except Exception:  # noqa: BLE001
        # silent-ok: this is a refinement of a best-effort probe. Failing to
        # read it just means the stricter (raw-free) comparison applies.
        return 0.0


def _hero_animator_is_comfyui(site_config: Any) -> bool:
    """True when ``video_generative_provider`` routes hero clips to ComfyUI.

    An unreadable setting resolves to the default animator (wan21), which
    has no reusable pool.
    """
    return configured_animator(site_config) == "comfyui"


async def _hero_headroom_gb(site_config: Any) -> float | None:
    """VRAM a hero clip can actually use: live free, plus ComfyUI's own pool
    when ComfyUI is the animator.

    ComfyUI keeps its caching-allocator pool between prompts, so after the
    FIRST hero clip the device reads ~15 GB fuller than it is for the SECOND —
    measured 2026-09-17 15:50: 25.9 GB free before hero 1, 11.3 GB after it,
    and heroes 2 and 3 were downgraded to Ken Burns stills on a card whose
    only occupant was the animator about to render them. The presenter floor
    already counted that pool (stack#3825); this is the same accounting for
    the hero gate. A wan21 animator is a different process, so ComfyUI's pool
    is NOT its headroom and only live free counts.
    """
    free = await _live_free_vram_gb(site_config)
    if free is None:
        return None
    if not _hero_animator_is_comfyui(site_config):
        return free
    return free + await _comfyui_reserved_gb(site_config)


def _hero_animator(site_config: Any) -> str:
    """The animator whose VRAM calibration applies: ``comfyui`` or ``wan21``."""
    return "comfyui" if _hero_animator_is_comfyui(site_config) else "wan21"


def _plate_min_free_gb(site_config: Any, key: str, default: float) -> float:
    """One plate threshold from app_settings, or ``default``.

    A value that is not a positive number falls back to the calibrated
    default, loudly: a typo in a threshold must not decide whether a hero
    animates, and must not do it silently either.
    """
    if site_config is None:
        return default
    try:
        raw = site_config.get(key, "")
    except Exception:  # noqa: BLE001  # silent-ok: a settings read must not decide a render
        return default
    if raw in (None, ""):
        return default
    try:
        value = float(raw)
    except (TypeError, ValueError):
        value = 0.0
    if math.isfinite(value) and value > 0:
        return value
    logger.warning(
        "[SHOT_LIST] %s=%r is not a positive GB figure — using the "
        "calibrated %.1fGB", key, raw, default,
    )
    return default


def _hero_plate_ladder(site_config: Any) -> tuple[tuple[int, int, float], ...]:
    """``(width, height, min_free_gb)`` for each quality plate, largest first,
    for the configured animator (see ``_HERO_PLATE_MIN_FREE_GB``)."""
    animator = _hero_animator(site_config)
    defaults = _HERO_PLATE_MIN_FREE_GB[animator]
    return tuple(
        (w, h, _plate_min_free_gb(
            site_config, f"video_hero_{role}_plate_min_free_gb_{animator}", default,
        ))
        for (w, h), role, default in zip(
            _HERO_PLATES, _HERO_PLATE_ROLES, defaults, strict=True,
        )
    )


def _hero_target_gb(
    width: int, height: int, ladder: tuple[tuple[int, int, float], ...],
) -> float:
    """VRAM the REQUESTED plate needs: the smallest ladder rung whose area
    covers it, or the top rung when the request exceeds the ladder."""
    area = width * height
    fits = [needs for lw, lh, needs in ladder if lw * lh >= area]
    return min(fits) if fits else ladder[0][2]


def _hero_reclaim_wait_s(site_config: Any) -> float:
    if site_config is None:
        return _HERO_RECLAIM_WAIT_DEFAULT_S
    try:
        return max(0.0, float(site_config.get_float(
            "video_hero_reclaim_wait_s", _HERO_RECLAIM_WAIT_DEFAULT_S,
        )))
    except Exception:  # noqa: BLE001  # silent-ok: a settings read must not decide a render
        return _HERO_RECLAIM_WAIT_DEFAULT_S


async def _wait_for_hero_headroom(
    site_config: Any, target_gb: float, *, first: float,
) -> float | None:
    """Poll the hero headroom until it clears ``target_gb`` or the wait budget
    ends; returns the last reading (``None`` = probe went unreadable).

    The reclaim ladder is fire-and-forget on the evictions that matter: an
    Ollama ``keep_alive=0`` returns before the runner exits, sidecar restarts
    are executed by the brain seconds later, and the measured gap between
    the ladder call and the VRAM actually coming back was 65-120 s on
    2026-09-22 (18.6 GB used at 03:06:01, 4.3 GB at 03:07:01). The live path
    used to read headroom ONCE, three seconds after the ladder, so hero
    shot 5 became a Ken Burns still on a card that was free a minute later
    (poindexter#992 has the timeline). Same shape as
    :func:`_wait_for_presenter_headroom`; ``video_hero_reclaim_wait_s`` = 0
    restores the single read. Bounded by attempts as well as wall-clock so
    it stays deterministic under a patched ``asyncio.sleep``.
    """
    wait_s = _hero_reclaim_wait_s(site_config)
    if wait_s <= 0 or first >= target_gb:
        return first
    attempts = max(1, math.ceil(wait_s / _HERO_HEADROOM_POLL_S))
    deadline = time.monotonic() + wait_s
    headroom: float | None = first
    polls = reclears = 0
    reclear_max = _reclear_max(site_config)
    while (
        headroom is not None and headroom < target_gb
        and polls < attempts and time.monotonic() < deadline
    ):
        await asyncio.sleep(_HERO_HEADROOM_POLL_S)
        previous, headroom = headroom, await _hero_headroom_gb(site_config)
        polls += 1
        if _newcomer_landed(previous, headroom, target_gb) and reclears < reclear_max:
            reclears += 1
            logger.info(
                "[SHOT_LIST] hero headroom fell %.1fGB -> %.1fGB mid-wait — "
                "something loaded onto the card; evicting it (%d/%d)",
                previous, headroom, reclears, reclear_max,
            )
            await _evict_newcomers(evict_ollama=_hero_evicts_ollama(site_config))
            headroom = await _hero_headroom_gb(site_config)
    if headroom is not None and headroom >= target_gb:
        # No claim about WHO freed it: on 2026-09-23 this line credited the
        # ladder when speaches' own idle timer had fired a second earlier.
        logger.info(
            "[SHOT_LIST] hero headroom %.1fGB -> %.1fGB after %d poll(s) — "
            "enough for the requested plate",
            first, headroom, polls,
        )
    elif headroom is not None:
        logger.info(
            "[SHOT_LIST] hero headroom %.1fGB -> %.1fGB after %d poll(s) / %.0fs "
            "budget (needs %.1fGB) — choosing a plate from what the card has",
            first, headroom, polls, wait_s, target_gb,
        )
    return headroom


async def _fit_hero_dims_to_free_vram(
    width: int, height: int, site_config: Any,
) -> tuple[int, int] | None:
    """Pick a hero plate the card can spare, or ``None`` to skip animating.

    Returns the requested dims unchanged when free VRAM is unknown or ample —
    an unreadable probe must never shrink a render that would have succeeded.
    Steps DOWN only as far as the ladder's quality floor.

    ``None`` means "do not animate this shot": there is not enough VRAM for a
    plate that produces watchable output. The caller falls back to the shot's
    Ken Burns still, which looks intentional, instead of a low-plate render
    that looks broken (see the ladder comment above).
    """
    try:
        if site_config is not None and not site_config.get_bool(
            "video_hero_adaptive_plate_enabled", True,
        ):
            return width, height
    except Exception:  # noqa: BLE001
        # silent-ok: a settings read must not decide the geometry; the
        # documented default (adaptive on) applies.
        pass

    # The configured animator's thresholds (per-render read: a provider flip
    # or a re-measured threshold is a settings change, not a deploy).
    ladder = _hero_plate_ladder(site_config)

    # Configured LARGER than the ladder's top rung? Then the operator's setting
    # is unreachable and every render silently caps below it. Say so once per
    # call rather than letting the cap be invisible: `video_hero_width/height`
    # were raised to 960x544 on 2026-08-27 for the quality tier, and because the
    # ladder's top rung is 832x480 the "never step UP" guard below matched on
    # every render — so the configured tier never rendered and nothing said so.
    # Measured on the RTX 5090 (31.8 GB): wan peaks at 25.2 GB for 832x480,
    # which fits wan's 27 GB requirement almost exactly, and the same
    # base+activation fit puts 960x544 at ~29.9 GB peak / ~31.7 GB required —
    # i.e. it needs the card to be entirely empty, so there is deliberately NO
    # rung for it. Adding one would be a rung that can never fire.
    _top_w, _top_h, _ = ladder[0]
    if width * height > _top_w * _top_h:
        logger.warning(
            "[SHOT_LIST] configured hero plate %dx%d exceeds the ladder's top "
            "rung %dx%d — this render can never use the configured size; it "
            "will cap at %dx%d or lower. Either lower video_hero_width/height "
            "to a ladder size or add a measured rung.",
            width, height, _top_w, _top_h, _top_w, _top_h,
        )

    # The worker container is GPU-less, so free VRAM comes from Prometheus —
    # scraped every ~10s. The caller reclaims immediately before this, and a
    # single sample taken 3s later still reports the PRE-reclaim figure. Take
    # the max of a few samples across one scrape interval so a stale low
    # reading cannot decide against a card that was just freed.
    # Prefer the live device reading; Prometheus is the fallback. When the
    # animator IS ComfyUI, its own cached pool is headroom too (see
    # ``_hero_headroom_gb``) — the same accounting the presenter floor uses.
    live = await _hero_headroom_gb(site_config)
    if live is not None:
        # The ladder's evictions land 65-120 s after the call (measured
        # 2026-09-22); a single read taken 3 s later downgrades a hero the
        # card could have animated a minute later. Wait, bounded, for the
        # headroom the REQUESTED plate needs before choosing a rung.
        live = await _wait_for_hero_headroom(
            site_config, _hero_target_gb(width, height, ladder), first=live,
        )
        if live is None:
            # The probe went unreadable mid-wait — same fail-open rule as an
            # unreadable first read: never shrink a render on no evidence.
            return width, height
    if live is not None:
        landscape = width >= height
        for lw, lh, needs_gb in ladder:
            if live >= needs_gb:
                new_w, new_h = (lw, lh) if landscape else (lh, lw)
                if new_w * new_h >= width * height:
                    return width, height
                logger.info(
                    "[SHOT_LIST] hero plate %dx%d -> %dx%d (%.1fGB free live, "
                    "%s needs %.1fGB for it)", width, height, new_w, new_h,
                    live, _hero_animator(site_config), needs_gb,
                )
                return new_w, new_h
        logger.warning(
            "[SHOT_LIST] only %.1fGB usable (live free + the animator's own pool; "
            "%s needs %.1fGB for its smallest plate) — NOT animating this hero; "
            "using its Ken Burns still.",
            live, _hero_animator(site_config), ladder[-1][2],
        )
        return None

    # Say so when the live probe is gone. Under ComfyUI the dispatch gate no
    # longer defers on a wan-server outage (wan is only this probe there), so
    # this degraded sizing path must not be silent.
    logger.warning(
        "[SHOT_LIST] live VRAM probe (wan-server /health) unreadable; sizing "
        "the %s hero plate from Prometheus, which lags up to ~40 s behind the "
        "card", _hero_animator(site_config),
    )
    try:
        from poindexter.services.gpu_registry import GPURegistry

        registry = GPURegistry(site_config=site_config)
        free_gb: float | None = None
        for attempt in range(_FREE_VRAM_SAMPLES):
            sample = await registry.free_gb(0)
            if sample is not None:
                free_gb = sample if free_gb is None else max(free_gb, sample)
            if free_gb is not None and free_gb >= ladder[0][2]:
                break  # already ample; no need to wait out the scrape
            if attempt < _FREE_VRAM_SAMPLES - 1:
                await asyncio.sleep(_FREE_VRAM_SAMPLE_GAP_S)
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "[SHOT_LIST] free-VRAM probe failed (%s) — keeping %dx%d",
            describe_exception(exc), width, height,
        )
        return width, height
    if free_gb is None:
        return width, height

    # Add back wan's OWN resident pool. The ladder's needs_gb figures are
    # whole-model footprints, but this probe usually runs with wan already
    # loaded from the previous hero — so raw free VRAM reads ~1GB and the
    # gate concluded there was no room for the model that is already there,
    # skipping every hero after the first (observed 2026-08-09: "only 1.0GB
    # free" while nvidia-smi showed 19GB free and wan held 23GB). wan reuses
    # its own allocation, so the honest question is "free + what wan already
    # holds".
    free_gb += await _wan_resident_gb(site_config)

    landscape = width >= height
    for lw, lh, needs_gb in ladder:
        if free_gb >= needs_gb:
            new_w, new_h = (lw, lh) if landscape else (lh, lw)
            # Never step UP past what the operator configured.
            if new_w * new_h >= width * height:
                return width, height
            logger.info(
                "[SHOT_LIST] hero plate %dx%d -> %dx%d (%.1fGB free, needs "
                "%.1fGB) — stepping down rather than OOMing into a still",
                width, height, new_w, new_h, free_gb, needs_gb,
            )
            return new_w, new_h

    _, _, floor_gb = ladder[-1]
    logger.warning(
        "[SHOT_LIST] only %.1fGB free (quality floor needs %.1fGB) — NOT "
        "animating this hero; using its Ken Burns still. A sub-floor plate "
        "renders unwatchable morphing, which is worse than a clean still.",
        free_gb, floor_gb,
    )
    return None


def _hero_render_dims(
    orientation: str, site_config: Any,
) -> tuple[int, int, int]:
    """Resolve the hero (i2v) render geometry as ``(width, height, fps)``.

    Reads ``video_hero_width`` / ``video_hero_height`` / ``video_hero_fps``
    (defaults = Wan 2.2 TI2V-5B's documented 480P@24fps working range) and
    swaps width/height for the portrait (9:16) lane — the settings are
    authored landscape-first. Before this, portrait shorts got landscape
    832×480 hero clips letterboxed into a 1080×1920 canvas.
    """
    width = _HERO_DEFAULT_WIDTH
    height = _HERO_DEFAULT_HEIGHT
    fps = _HERO_DEFAULT_FPS
    if site_config is not None:
        width = site_config.get_int("video_hero_width", _HERO_DEFAULT_WIDTH)
        height = site_config.get_int("video_hero_height", _HERO_DEFAULT_HEIGHT)
        fps = site_config.get_int("video_hero_fps", _HERO_DEFAULT_FPS)
    if orientation == "portrait":
        width, height = height, width
    return width, height, fps


def _compose_hero_wan_prompt(
    still_prompt: str | None, motion: str | None, site_config: Any,
) -> str:
    """Build the i2v prompt: the still's description + explicit motion.

    The init image already fixes composition/subject/style, so the text
    prompt's job is telling the model what MOVES — re-sending only the
    still's own description (the pre-motion-field behaviour) gave it
    nothing to animate, which is exactly how hero clips came out static
    or randomly morphing. A shot without ``motion`` (every list frozen
    before the field existed) gets the configurable default direction
    (``video_hero_motion_default``).
    """
    direction = (motion or "").strip()
    if not direction:
        fallback = _HERO_MOTION_FALLBACK
        if site_config is not None:
            fallback = str(
                site_config.get("video_hero_motion_default", fallback)
                or fallback
            )
        direction = fallback
    base = (still_prompt or "").strip().rstrip(".")
    if not base:
        return direction
    return f"{base}. Camera and motion: {direction}"


async def _comfyui_reserved_gb(site_config: Any) -> float:
    """VRAM ComfyUI already holds in its torch pool, in GB — 0.0 when unknown.

    The presenter clip is rendered BY ComfyUI, so memory ComfyUI has reserved
    is memory the render can reuse — exactly the way ``_live_free_vram_gb``
    adds wan's own pool back for the hero path. Read from ComfyUI's
    ``/system_stats`` (``torch_vram_total`` = torch reserved on its device).
    Fail-soft to 0.0: under-counting only makes the floor stricter.

    Known blind spot (2026-09-22): under ComfyUI's ``cudaMallocAsync``
    allocator this reads ~0 GB while the process holds 13+ GB (measured:
    ``torch_vram_total`` 0.06 GB against 13.7 GB in nvidia-smi), so the pool
    term rarely helps on that build. The gates therefore ask ComfyUI to
    ``/free`` first (``reclaim_render_vram(soft=("comfyui",))``) and let the
    live device-free reading decide.
    """
    try:
        import httpx

        from poindexter.services.video_providers.comfyui import _resolve_server_url as _comfy_url

        url = _comfy_url({}, site_config).rstrip("/") + "/system_stats"
        async with httpx.AsyncClient(timeout=httpx.Timeout(5.0)) as client:
            resp = await client.get(url)
        if resp.status_code != 200:
            return 0.0
        devices = (resp.json() or {}).get("devices") or []
        if not devices:
            return 0.0
        reserved = float(devices[0].get("torch_vram_total") or 0.0)
        return max(0.0, reserved / (1024 ** 3))
    except Exception:  # noqa: BLE001
        # silent-ok: a refinement of the headroom reading, not the reading
        # itself — ComfyUI unreachable means "count none of its pool", which
        # only makes the floor stricter; the live free-VRAM read still decides.
        return 0.0


async def _presenter_headroom_gb(site_config: Any) -> float | None:
    """Free VRAM plus ComfyUI's own reserved pool — what an S2V chunk can use."""
    free = await _live_free_vram_gb(site_config)
    if free is None:
        return None
    return free + await _comfyui_reserved_gb(site_config)


async def _wait_for_presenter_headroom(
    site_config: Any, min_free: float,
) -> float | None:
    """Poll the headroom until it clears the floor or the wait budget ends.

    The ladder queues sidecar RESTARTS (stable-audio, wan) that the brain
    executes seconds later — measured 2026-09-16 21:00:54: the floor was read
    0.2 s after the restart requests were queued, saw 0.7 GB free on a card
    the restarts were about to clear, and the closing presenter shot became a
    brand card. Budget is ``video_presenter_reclaim_wait_s`` (default 60);
    polls every 5 s; returns the last reading (None = unknown, fail open).
    """
    wait_s = 60.0
    if site_config is not None:
        try:
            wait_s = float(site_config.get_float("video_presenter_reclaim_wait_s", 60.0))
        except Exception:  # noqa: BLE001  # silent-ok: settings read must not decide a render
            wait_s = 60.0
    deadline = time.monotonic() + max(0.0, wait_s)
    headroom = await _presenter_headroom_gb(site_config)
    reclears, reclear_max = 0, _reclear_max(site_config)
    while headroom is not None and headroom < min_free and time.monotonic() < deadline:
        await asyncio.sleep(5.0)
        previous, headroom = headroom, await _presenter_headroom_gb(site_config)
        if _newcomer_landed(previous, headroom, min_free) and reclears < reclear_max:
            reclears += 1
            logger.info(
                "[presenter] headroom fell %.1fGB -> %.1fGB mid-wait — something "
                "loaded onto the card; evicting it (%d/%d)",
                previous, headroom, reclears, reclear_max,
            )
            # The presenter ladder always evicts Ollama (include_ollama=True).
            await _evict_newcomers(evict_ollama=True)
            headroom = await _presenter_headroom_gb(site_config)
    return headroom


async def _reclaim_card_for_presenter() -> None:
    """Run the shared VRAM ladder so a presenter chunk can have the card.

    Separate from :func:`_clear_image_gen_for_hero` on purpose: the hero/wan
    path clears image-gen + Ollama, which is the right subset for it, while a
    presenter chunk (speech-to-video) needs essentially the whole card and so
    must also clear the media sidecars. Best-effort — the caller re-measures
    free VRAM afterwards and refuses below the floor rather than OOM'ing.
    """
    try:
        from poindexter.services.gpu_scheduler import gpu

        # ComfyUI is the S2V engine this very clip is about to call — never
        # let the ladder RESTART it out from under the prompt (17:02Z,
        # 2026-09-16). But do ask it to drop what it holds (2026-09-22): the
        # i2v/S2V weights it keeps between prompts (13-17 GB) are invisible
        # to the pool accounting under cudaMallocAsync, so excluding it
        # outright left the floor reading "13.8 GB usable" for its whole
        # wait and both presenter shots of a render became brand cards. The
        # soft rung declines while a prompt is in flight and never queues a
        # restart; ComfyUI reloads the next model from its RAM cache.
        await gpu.reclaim_render_vram(include_ollama=True, soft=("comfyui",))
    except Exception as exc:  # noqa: BLE001 — a failed reclaim must not become a certain skip
        from poindexter.utils.exception_format import describe_exception

        logger.warning(
            "[presenter] VRAM reclaim ladder failed (continuing to the floor "
            "check, which will refuse if the card is still full): %s",
            describe_exception(exc),
        )


async def _clear_image_gen_for_hero(site_config: Any) -> None:
    """Hard-unload image-gen AND evict Ollama so the wan hero load has the card.

    Two co-residents, not one (poindexter#907, then #992 on 2026-08-07): the
    media pipeline runs its own LLM work — vision QA, caption re-scoring,
    self-consistency — on this same GPU, and Ollama keeps the ~21 GB writer
    resident on its keep_alive timer well past the last call. So the hero
    phase would begin with image-gen cleared but Ollama still squatting, and
    wan (~25.3 GB at 832x480) OOM'd by as little as 320 MiB. Evicting Ollama
    is confirmed, not fire-and-forget: ``_unload_ollama_models`` re-polls
    /api/ps until the model is actually gone.

    Best-effort by design: the caller is about to attempt a render either way,
    and a reclaim that fails should not convert a possible render into a
    certain skip. A failure here just means wan may OOM and fall back to a
    still — the pre-existing behaviour — so this can only improve the odds.

    Gated on ``video_hero_unload_image_gen`` (default on) so an operator whose
    card comfortably fits both can avoid paying image-gen's cold reload.

    An idle wan-server is deliberately left alone when ComfyUI animates.
    Until 2026-09-25 it held ~0.5 GB, the CUDA context its own ``/health``
    created by reading ``device_free_mb`` through ``torch.cuda.mem_get_info``,
    with 0 MB reserved, so the hard unload's reserved-pool floor declined it
    (``nothing_to_reclaim``). ``/health`` now reads NVML and an idle wan-server
    holds 0 MiB (measured per PID), so there is nothing to reclaim. A forced
    exit would still only blind the gate's live probe while the container
    restarts.
    """
    try:
        enabled = (
            site_config.get_bool("video_hero_unload_image_gen", True)
            if site_config is not None else True
        )
    except Exception:  # noqa: BLE001  # silent-ok: a settings read must not
        # decide whether a render is attempted; default to the safer behaviour.
        enabled = True
    if not enabled:
        return
    try:
        from poindexter.services.gpu_scheduler import gpu

        await gpu._unload_image_gen(hard=True)
        # The pipeline's own QA/vision calls leave the writer resident on
        # Ollama's keep_alive timer; it reloads on demand in ~20-30s, which is
        # cheap against a 147s hero that would otherwise fail outright.
        if (
            site_config.get_bool("video_hero_evict_ollama", True)
            if site_config is not None else True
        ):
            await gpu._unload_ollama_models()
        if _hero_animator_is_comfyui(site_config):
            # The previous hero's weights (2026-09-22): after hero clip 1
            # ComfyUI kept ~13 GB, the fit read "13.9 GB usable" and hero
            # clip 2 became a Ken Burns still. A soft /free (never a restart:
            # the next prompt is about to go to this very server) returns it,
            # and ComfyUI reloads from its RAM cache.
            await gpu._unload_comfyui(hard=False)
        # RIFE keeps its model after interpolating the previous hero (~0.86 GB,
        # 2026-09-23). The unload is soft (no restart) and RIFE refuses while
        # it is interpolating. Isolated, and after the levers above: an
        # optional sidecar failing must not cost the hero its ComfyUI or
        # Ollama headroom. speaches' idle Whisper is deliberately NOT unloaded
        # here: its unload API deadlocks it (2026-09-24, see the note above
        # gpu_scheduler._unload_rife). It leaves on its own WHISPER__TTL timer.
        try:
            await gpu._unload_rife()
        except Exception as exc:  # noqa: BLE001  # silent-ok: logged, best-effort
            logger.warning(
                "[SHOT_LIST] pre-hero idle-model unload failed (%s) — "
                "continuing", describe_exception(exc),
            )
        settle = (
            site_config.get_float("video_hero_unload_settle_seconds", 3.0)
            if site_config is not None else 3.0
        ) or 3.0
        # Let the CUDA context actually return to the host before wan asks for
        # it — the exit is asynchronous from this process's point of view.
        await asyncio.sleep(settle)
        logger.info(
            "[SHOT_LIST] cleared co-residents before hero clip (image-gen "
            "hard-unload + Ollama evict + RIFE idle model, settle "
            "%.1fs) — poindexter#907/#992",
            settle,
        )
    except Exception as exc:  # noqa: BLE001  # silent-ok: reclaim is an
        # optimisation, not a precondition. Logged so a persistently failing
        # unload is visible, but never allowed to block the render attempt.
        logger.warning(
            "[SHOT_LIST] pre-hero co-resident clear failed (%s) — attempting "
            "the hero render anyway", describe_exception(exc),
        )


async def _wait_image_gen_ready(
    image_gen_url: str, site_config: Any, *, budget_s: float,
) -> bool:
    """Poll the image-gen /health until it answers, up to ``budget_s``.

    The mirror of ``_wait_wan_ready``, and for the same reason one rung
    earlier in the pipeline (poindexter#992, 2026-08-07). The hero phase
    hard-EXITS image-gen to free the card for wan, so the NEXT render's still
    phase races a container that is cold-booting and lazy-loading a 6B
    checkpoint (~45-60s). Its /generate answers 503 while loading, the
    renderer scores that as an un-renderable shot, and the backfill
    substitutes a recycled image. Measured on the 2026-08-07 takes: **7 of 11
    shots substituted** — not just the heroes; the whole video degrades to
    reused art. Waiting costs seconds against a render that is minutes long.

    Any HTTP 200 counts (the pipeline itself lazy-loads on the first
    generate). Timeout returns False and the caller proceeds — the shots then
    fail into the same substitute ladder as before, never worse.
    """
    import httpx

    if not image_gen_url:
        return False
    url = image_gen_url.rstrip("/") + "/health"
    deadline = time.monotonic() + max(0.0, budget_s)
    while True:
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(5.0)) as client:
                resp = await client.get(url)
            if resp.status_code == 200:
                return True
        except Exception:  # noqa: BLE001
            # silent-ok: an unreachable server IS the condition being polled
            # for — "not ready yet" is the expected state during a cold boot,
            # not a failure. The timeout branch below logs at warning when the
            # wait genuinely gives up.
            pass
        if time.monotonic() >= deadline:
            logger.warning(
                "[SHOT_LIST] image-gen not ready after %.0fs at %s — "
                "rendering anyway; failed stills fall to the substitute "
                "ladder (poindexter#992)", budget_s, url,
            )
            return False
        await asyncio.sleep(2.0)

async def _wait_wan_ready(site_config: Any, *, budget_s: float) -> bool:
    """Poll the wan-server /health until it answers, up to ``budget_s``.

    poindexter#966 follow-up (the #899 reliability half): 44 hero shots fell
    back to Ken-Burns stills in one week, dominated by animate calls racing a
    wan-server that was still cold-booting after a hard-unload (its own idle
    exit, or the reclaim rung). The container restart takes seconds — the
    render can afford to wait for /health instead of burning the shot. Any
    HTTP 200 counts (the model itself lazy-loads on the generate call);
    timeout returns False and the caller proceeds — the attempt then fails
    into the same still-fallback as before, never worse.
    """
    import httpx

    from poindexter.services.video_providers.wan2_1 import _resolve_server_url

    url = _resolve_server_url({}, site_config).rstrip("/") + "/health"
    deadline = time.monotonic() + max(0.0, budget_s)
    while True:
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(5.0, connect=3.0),
            ) as client:
                resp = await client.get(url)
                if resp.status_code == 200:
                    return True
        except Exception:  # noqa: BLE001  # silent-ok: unreachable IS the
            # condition being waited out; each miss just polls again until
            # the budget expires.
            pass
        if time.monotonic() >= deadline:
            return False
        await asyncio.sleep(3.0)


async def _clip_has_motion(
    clip_path: str, *, min_delta: float, work_dir: Path,
) -> bool:
    """Frame-delta motion check for a hero clip (poindexter#899).

    Vision QA samples ONE frame, so a structurally valid clip whose motion
    silently died scores like a masterpiece. Extract frames at ~25% and ~75%
    of the clip, downscale to a small grayscale plate, and compare mean
    absolute pixel difference — a genuinely animated clip lands well above
    ``min_delta`` (0-255 scale); a frozen one sits near zero. Fail-open: any
    probe/extract/compare error returns True (assume motion) — the checker
    must never cost a working clip.
    """
    try:
        duration = await _probe_duration_s(clip_path)
        if not duration or duration <= 0.2:
            return True
        frames: list[str] = []
        for tag, frac in (("m1", 0.25), ("m2", 0.75)):
            out = str(work_dir / f"motion_{tag}_{os.path.basename(clip_path)}.png")
            proc = await asyncio.create_subprocess_exec(
                "ffmpeg", "-loglevel", "error", "-y",
                "-ss", f"{duration * frac:.3f}", "-i", clip_path,
                "-frames:v", "1", "-vf", "scale=96:54", out,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await proc.communicate()
            if proc.returncode != 0 or not os.path.exists(out):
                return True
            frames.append(out)
        from PIL import Image, ImageChops, ImageStat

        with Image.open(frames[0]) as a, Image.open(frames[1]) as b:
            diff = ImageChops.difference(a.convert("L"), b.convert("L"))
            delta = ImageStat.Stat(diff).mean[0]
        return delta >= min_delta
    except Exception as exc:  # noqa: BLE001  # silent-ok: fail-open by
        # contract — a broken checker must never fail a rendered clip.
        logger.debug("[SHOT_LIST] motion check errored for %s: %s", clip_path, describe_exception(exc))
        return True


# The pre-still reclaim keeps the sidecar the stills are about to use, and
# asks ComfyUI to drop its models without ever queueing it for a restart.
_STILLS_RECLAIM_EXCLUDE: tuple[str, ...] = ("image-gen",)
_STILLS_RECLAIM_SOFT: tuple[str, ...] = ("comfyui",)


async def _clear_wan_for_stills(shots: list[Shot], site_config: Any) -> None:
    """Hard-unload wan before the still phase when this render has image-gen
    work (the between-lanes half of poindexter#966).

    The two-phase order fixed hero poisoning WITHIN a render, but the media
    graph runs the LONG lane's render before the SHORT lane's — and the
    long's hero phase leaves ~24 GB of wan resident (its idle unload is
    minutes away), so the short's still phase can't load image-gen and every
    image-gen-family shot substitutes (2026-08-01: 1d10e119's long rendered
    clean while its short substituted 5/8). Symmetric to
    ``_clear_image_gen_for_hero``: best-effort, and cheap when wan holds
    nothing — the wan-server declines the exit (``nothing_to_reclaim``,
    stack#2984) below its reserved floor, so the common wan-cold case costs
    one HTTP round-trip.

    Since 2026-12-22 this runs the scheduler's shared reclaim ladder rather
    than naming wan and ComfyUI itself. The two-name list missed Stable Audio:
    a news Short generates its music bed immediately before this render, and
    that server keeps ~11 GB on the card after it finishes. image-gen needs
    ~18 GB of a 32 GB card, so its load died with ``CUDA out of memory`` and
    every image-gen-family shot substituted, on 4 of the 4 news Shorts rendered
    12-20 and 12-21 (10 of 29 in October). Per-process VRAM at one failure:
    stable-audio 10,968 MiB, image-gen 17,904 MiB, 117 MiB free. The ladder's
    own docstring warns that a per-caller lever list is how stable-audio went
    unreachable once before (poindexter#999).

    ``image-gen`` is excluded because the stills are about to use it; ComfyUI
    stays soft (``/free``, never a restart) as before; Ollama is left to the
    eviction the render already runs before this point. Each rung declines
    while its sidecar is busy and costs one HTTP round-trip when it holds
    nothing.

    Skipped entirely when the list has no image-gen-family work (an
    all-pexels/holdover list doesn't need image-gen at all), and gated by the
    same ``video_hero_unload_image_gen`` switch — an operator whose card
    fits both models has opted out of this whole choreography.
    """
    needs_image_gen = any(
        s.source in ("image_gen", "image_kenburns") or s.source in _HERO_SOURCES
        for s in shots
    )
    if not needs_image_gen:
        return
    try:
        enabled = (
            site_config.get_bool("video_hero_unload_image_gen", True)
            if site_config is not None else True
        )
    except Exception:  # noqa: BLE001  # silent-ok: a settings read must not
        # decide whether a render is attempted; default to the safer behaviour.
        enabled = True
    if not enabled:
        return
    try:
        from poindexter.services.gpu_scheduler import gpu

        await gpu.reclaim_render_vram(
            include_ollama=False,
            exclude=_STILLS_RECLAIM_EXCLUDE,
            soft=_STILLS_RECLAIM_SOFT,
        )
    except Exception as exc:  # noqa: BLE001  # silent-ok: reclaim is an
        # optimisation, not a precondition — a failure here reverts to the
        # pre-fix odds, never blocks the render.
        logger.warning(
            "[SHOT_LIST] pre-still VRAM reclaim failed (%s) — rendering anyway",
            describe_exception(exc),
        )


_DEFAULT_INTERPOLATION_FILTER = (
    "minterpolate=fps={fps}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1"
)


async def _probe_fps(path: str, *, ffprobe: str = "ffprobe") -> float | None:
    """The clip's video frame rate, or None when unreadable."""
    try:
        proc = await asyncio.create_subprocess_exec(
            ffprobe, "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=r_frame_rate",
            "-of", "default=noprint_wrappers=1:nokey=1", path,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=30)
    except Exception:  # noqa: BLE001
        # silent-ok: an unreadable rate means "leave the clip alone", which
        # the caller treats as the documented no-op.
        return None
    raw = (out or b"").decode("utf-8", "replace").strip().splitlines()
    if not raw:
        return None
    num, _, den = raw[0].partition("/")
    try:
        return float(num) / float(den or 1)
    except (ValueError, ZeroDivisionError):
        return None


async def _rife_interpolate(
    clip_path: str, *, site_config: Any, target_fps: float, timeout_s: float,
) -> tuple[bool, str]:
    """Send the clip to the RIFE sidecar and replace it with the result.

    ffmpeg's ``minterpolate`` warps pixels along estimated motion vectors; on a
    talking head, estimation fails exactly where the detail is — the mouth and
    teeth — and the result morphs (operator, 2026-09-18). RIFE predicts the
    intermediate frame with a learned flow model instead. Transport is HTTP
    upload/download: no shared mount, the same boundary the ComfyUI provider
    keeps.

    ``(False, reason)`` on any miss, and the caller falls back to ffmpeg — an
    ffmpeg-interpolated clip is a quality regression, a missing clip is a lost
    shot.

    RIFE exits once it has been idle ``RIFE_IDLE_TIMEOUT`` with its model
    dropped, to give its CUDA context back (2026-09-25), and is unreachable
    for ~2 s while Docker restarts it. The connection is retried across that
    gap (``net_transient.sidecar_connect_retries``); the upload is never sent
    twice.
    """
    url = ""
    if site_config is not None:
        try:
            url = str(site_config.get("rife_server_url", "") or "").strip().rstrip("/")
        except Exception:  # noqa: BLE001
            # silent-ok: a settings read must not decide a render's fate; the
            # ffmpeg path below still runs.
            url = ""
    if not url:
        return False, "no rife_server_url configured"
    try:
        import httpx

        from poindexter.services.net_transient import (
            sidecar_connect_retries,
            transient_retry_transport,
        )

        client_kwargs: dict[str, Any] = {
            "timeout": httpx.Timeout(timeout_s, connect=10.0),
        }
        retries = sidecar_connect_retries(site_config)
        if retries > 0:
            client_kwargs["transport"] = transient_retry_transport(retries)
        async with httpx.AsyncClient(**client_kwargs) as client:
            with open(clip_path, "rb") as fh:
                resp = await client.post(
                    f"{url}/interpolate",
                    files={"file": (os.path.basename(clip_path), fh, "video/mp4")},
                    data={"target_fps": f"{target_fps:g}"},
                )
            if resp.status_code != 200:
                return False, f"rife HTTP {resp.status_code}: {resp.text[:160]}"
            body = resp.content
            stats = resp.headers.get("X-Rife-Stats", "")
        if not body:
            return False, "rife returned an empty body"
        # Write beside the clip and swap only once it is fully on disk, so a
        # truncated response can never destroy the provider's render.
        tmp_out = f"{clip_path}.rife.mp4"
        with open(tmp_out, "wb") as fh:
            fh.write(body)
        if os.path.getsize(tmp_out) == 0:
            _remove_quietly(tmp_out)
            return False, "rife wrote an empty file"
        os.replace(tmp_out, clip_path)
        return True, stats or "ok"
    except Exception as exc:  # noqa: BLE001
        return False, describe_exception(exc)


async def _interpolate_clip_fps(clip_path: str, *, site_config: Any) -> tuple[bool, str]:
    """Raise a generative clip's frame rate to the timeline's with motion
    interpolation (ffmpeg ``minterpolate``), in place.

    Wan renders at its native 16 fps (S2V; hero i2v through ComfyUI) and the
    compositor assembles at 30, so without this every other frame in a
    talking-head or hero shot was a duplicate — visibly stuttery next to the
    30 fps stock and Ken Burns scenes (operator feedback 2026-09-17). Doing it
    here, at the provider's small native geometry, keeps it cheap: measured
    27 s of CPU for a 9.6 s 960x544 clip (154 → 286 frames, 32 cores); at
    1080p in the compositor it would be several minutes per scene.

    Returns ``(changed, detail)``. Never raises and never destroys the clip:
    the interpolated file replaces the original only after ffmpeg exits 0
    and the output exists. Gated by ``video_clip_interpolation_enabled``;
    the target is ``video_clip_interpolation_target_fps`` (the compositor's
    30) and the filter chain is ``video_clip_interpolation_filter``
    (``{fps}`` substituted) so an operator can trade quality for time.
    """
    if site_config is None:
        return False, "no site_config"
    try:
        if not site_config.get_bool("video_clip_interpolation_enabled", True):
            return False, "disabled"
        target_fps = float(site_config.get_float("video_clip_interpolation_target_fps", 30.0) or 30.0)
        filter_tpl = str(
            site_config.get("video_clip_interpolation_filter", "") or ""
        ).strip() or _DEFAULT_INTERPOLATION_FILTER
        timeout_s = float(site_config.get_float("video_clip_interpolation_timeout_s", 600.0) or 600.0)
        engine = str(
            site_config.get("video_clip_interpolation_engine", "auto") or "auto",
        ).strip().lower()
    except Exception:  # noqa: BLE001
        # silent-ok: a settings read must not decide a render's fate; the
        # clip ships as the provider made it.
        return False, "settings unreadable"
    src_fps = await _probe_fps(clip_path)
    if src_fps is None:
        return False, "source fps unreadable"
    if src_fps >= target_fps - 0.5:
        return False, f"already {src_fps:.3g} fps"

    # Learned interpolation first when a sidecar is configured; ffmpeg's
    # block-matching is the fallback, not the preference.
    if engine in ("rife", "auto"):
        ok, detail = await _rife_interpolate(
            clip_path, site_config=site_config,
            target_fps=target_fps, timeout_s=timeout_s,
        )
        if ok:
            logger.info(
                "[SHOT_LIST] interpolated %s %.3g -> %g fps via RIFE (%s)",
                os.path.basename(clip_path), src_fps, target_fps, detail,
            )
            return True, f"rife {src_fps:.3g} -> {target_fps:g} fps"
        if engine == "rife":
            logger.warning(
                "[SHOT_LIST] RIFE interpolation of %s unavailable (%s) and "
                "video_clip_interpolation_engine=rife — keeping the %.3g fps clip",
                os.path.basename(clip_path), detail, src_fps,
            )
            return False, f"rife unavailable: {detail}"
        logger.info(
            "[SHOT_LIST] RIFE unavailable (%s) — falling back to ffmpeg minterpolate",
            detail,
        )

    vf = filter_tpl.replace("{fps}", f"{target_fps:g}")
    tmp_out = f"{clip_path}.interp.mp4"
    started = time.monotonic()
    try:
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-loglevel", "error", "-y", "-i", clip_path,
            "-vf", vf, "-c:v", "libx264", "-crf", "18", "-preset", "veryfast",
            "-pix_fmt", "yuv420p", "-c:a", "copy", tmp_out,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
        )
        _, err = await asyncio.wait_for(proc.communicate(), timeout=timeout_s)
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "[SHOT_LIST] frame interpolation of %s failed to run (%s) — keeping the %.3g fps clip",
            os.path.basename(clip_path), describe_exception(exc), src_fps,
        )
        _remove_quietly(tmp_out)
        return False, describe_exception(exc)
    if proc.returncode != 0 or not os.path.exists(tmp_out) or os.path.getsize(tmp_out) == 0:
        logger.warning(
            "[SHOT_LIST] frame interpolation of %s exited %s (%s) — keeping the %.3g fps clip",
            os.path.basename(clip_path), proc.returncode,
            (err or b"").decode("utf-8", "replace").strip()[:200], src_fps,
        )
        _remove_quietly(tmp_out)
        return False, f"ffmpeg rc={proc.returncode}"
    os.replace(tmp_out, clip_path)
    logger.info(
        "[SHOT_LIST] interpolated %s %.3g -> %g fps in %.0fs",
        os.path.basename(clip_path), src_fps, target_fps, time.monotonic() - started,
    )
    return True, f"{src_fps:.3g} -> {target_fps:g} fps"


def _remove_quietly(path: str) -> None:
    try:
        if os.path.exists(path):
            os.remove(path)
    except OSError:
        # silent-ok: a leftover temp file in the per-render work dir is
        # swept with the work dir; it is not worth failing the render over.
        pass


async def _render_generative_clip(
    *,
    prompt: str,
    output_path: str,
    image_path: str | None,
    duration_s: int,
    site_config: Any,
    width: int | None = None,
    height: int | None = None,
    fps: int | None = None,
    extra_config: dict[str, Any] | None = None,
    provider_override: str | None = None,
    heartbeat_cb: Any = None,
) -> tuple[bool, str]:
    """Render one hero clip to ``output_path`` via the configured provider.

    ``heartbeat_cb`` rides into the provider config as ``_heartbeat_cb`` so a
    long-running prompt can report progress while it executes (see
    ``ComfyUIProvider._poll``).

    ``extra_config`` is merged into the provider config last (the presenter
    branch passes ``audio_path`` + ``audio_duration_s`` to select the speech
    path); ``provider_override`` pins the provider regardless of
    ``video_generative_provider`` (speech needs the ComfyUI provider).

    When ``image_path`` is set it's the shot's stylized image-gen still, passed
    as the image-to-video init frame (animating the brand still keeps visual
    consistency — spec §3.3). Absent → text-to-video (wan21 only; the ComfyUI
    provider is i2v-only by design). ``video_generative_provider`` picks the
    animator — ``wan21`` (default) or ``comfyui`` — per clip.
    ``width``/``height``/``fps`` override the provider's
    defaults when set (the caller passes the lane-aspect hero geometry).
    Returns ``(success, reason)`` — ``reason`` is empty on
    success, else a short operator-facing string so a miss is diagnosable from
    the ``hero_render_fallback`` finding alone (the wan-server container that
    produced the miss may already be gone by the time anyone looks).
    """
    from poindexter.services.video_providers.wan2_1 import Wan21Provider

    # poindexter#907 defect 2 — clear the render card before wan loads.
    #
    # The dispatch-time VRAM gate checks free VRAM ONCE, before the flow
    # starts, and nothing holds that reservation for the ~3.5 minutes the
    # render takes. Measured 2026-07-29: the gate passed with 29.4 GB free at
    # 05:03:45, image-gen then loaded 25.1 GB mid-flow to illustrate the NEXT
    # article, and wan OOM'd at 05:06:36 with 98 MB free — its own process
    # holding just 1.82 GB. It was crowded out, not too big. 18
    # hero_render_fallback findings trace to this.
    #
    # A soft /unload does not return the VRAM (the process keeps its CUDA
    # reserved pool), so this is the HARD unload — process exit + Docker
    # restart, image-gen lazy-reloads on its next /generate. Cheap to repeat:
    # once image-gen holds nothing the server declines the exit
    # (`nothing_to_reclaim`), so the per-clip call is a no-op after the first.
    await _clear_image_gen_for_hero(site_config)

    # Provider seam (ComfyUI integration, 2026-08-15 spike): the operator
    # picks the animator per install via ``video_generative_provider`` —
    # ``wan21`` (deployed 5B sidecar, the default) or ``comfyui`` (Wan 2.2
    # 14B via the ComfyUI sidecar). Read per clip, so flipping is a settings
    # change, not a deploy. ``configured_animator`` is also what the Stage-2
    # dispatch gate reads to pick its animator probe, so the gate and the
    # render cannot disagree about which server a hero clip needs.
    provider_choice = provider_override or configured_animator(site_config)
    provider: Any
    if provider_choice == "comfyui":
        from poindexter.services.video_providers.comfyui import ComfyUIProvider

        provider = ComfyUIProvider()
    else:
        provider = Wan21Provider()
    config: dict[str, Any] = {
        "output_path": output_path,
        "duration_s": min(duration_s, _WAN21_MAX_DURATION_S),
        "image_path": image_path or "",
        "_site_config": site_config,
    }
    if width:
        config["width"] = int(width)
    if height:
        config["height"] = int(height)
    if fps:
        config["fps"] = int(fps)
    if extra_config:
        config.update(extra_config)
    if heartbeat_cb is not None:
        config["_heartbeat_cb"] = heartbeat_cb
    try:
        results = await provider.fetch(
            prompt,
            config,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "[SHOT_LIST] generative render raised for %s: %s",
            os.path.basename(output_path), describe_exception(exc),
        )
        return False, f"{type(exc).__name__}: {exc}"

    if not results:
        # poindexter#996: the provider explains itself via ``last_error`` —
        # surface that, not a generic string, so the hero_render_fallback
        # finding is diagnosable after the sidecar container is gone.
        reason = getattr(provider, "last_error", "") or (
            f"{provider_choice} provider returned no result — "
            "check sidecar logs/health"
        )
        return False, reason
    ok = bool(results[0].file_path) and os.path.exists(results[0].file_path)  # type: ignore[arg-type]
    if not ok:
        return False, (
            f"{provider_choice} provider result had no output file on disk"
        )
    # Conform the clip to the timeline's frame rate by MOTION INTERPOLATION
    # here, at the provider's native (small) geometry, rather than letting the
    # compositor duplicate frames at 1080p. Best-effort: a failed or skipped
    # interpolation leaves the provider's clip exactly as rendered.
    await _interpolate_clip_fps(str(results[0].file_path), site_config=site_config)
    return True, ""


# Brand palette (dark-techno set, video-director SKILL.md STYLE POLICY).
_CARD_FIELD_RGB = (10, 26, 47)  # #0A1A2F deep navy
_CARD_WORDMARK_RGB = (34, 211, 238)  # #22D3EE cyan


def _load_card_font(size: int) -> Any:
    """Best-effort scalable wordmark font at ``size`` px, degrading in quality
    but never in guarantee — every branch returns a usable font and none raise.

    Tiers: (1) DejaVu Bold TrueType — crisp, present in the worker's Linux
    container; (2) ``load_default(size=…)`` — Pillow ≥10.1's scalable default,
    so the wordmark stays properly sized on hosts WITHOUT the Linux font paths
    (a Windows/macOS operator or a fresh OSS install — the earlier code fell
    straight to the ~10px bitmap default there); (3) the bare bitmap default on
    ancient Pillow. The final fallback is the last-resort floor, not the norm.
    """
    from PIL import ImageFont

    for path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "DejaVuSans-Bold.ttf",
    ):
        try:
            return ImageFont.truetype(path, size=size)
        except OSError:
            continue
    try:
        # Pillow ≥10.1: a TrueType-backed default that honours ``size`` on any
        # platform. Older Pillow raises TypeError (no size kwarg) → bitmap floor.
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


_CARD_TAGLINE_RGB = (203, 213, 225)  # #CBD5E1 slate — quieter than the wordmark


def _render_brand_card(
    *, output_path: str, width: int, height: int, wordmark: str,
    tagline: str = "", wordmark_y_frac: float = 0.5,
    wordmark_px: int | None = None,
) -> bool:
    """A guaranteed branded still card (fallback-ladder rung 3 + the end-card).

    Pure PIL — no network, no GPU, no ffmpeg — so a shot slot is never empty
    even in a total image-gen + Pexels outage. Returns a PNG the compositor
    consumes like any image-gen still. Two-tier: a wordmark (plus optional
    ``tagline`` line below it) when a font + draw succeed, else a text-less
    solid navy field (the draw is wrapped so a decoration failure never breaks
    the save). ``wordmark_y_frac`` places the wordmark's vertical center — the
    end-card uses the upper third on portrait so the middle-centered burned
    captions never sit on top of it. ``wordmark_px`` overrides the glyph size
    (the ladder's mid-video fallback stays subtle at width/18; the end-card
    passes ~width/9 — there the brand mark IS the shot). Returns True when a
    PNG is on disk.
    """
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (max(1, width), max(1, height)), _CARD_FIELD_RGB)
    try:
        text = (wordmark or "").strip()
        if text:
            draw = ImageDraw.Draw(img)
            font = _load_card_font(size=wordmark_px or max(24, width // 18))
            bbox = draw.textbbox((0, 0), text, font=font)
            tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
            y_frac = min(max(wordmark_y_frac, 0.1), 0.9)
            wm_top = height * y_frac - th / 2
            draw.text(
                ((width - tw) / 2, wm_top),
                text, fill=_CARD_WORDMARK_RGB, font=font,
            )
            sub = (tagline or "").strip()
            if sub:
                # Tagline tracks the wordmark at ~40% of its size.
                sub_font = _load_card_font(
                    size=max(18, int((wordmark_px or max(24, width // 18)) * 0.4)),
                )
                sbox = draw.textbbox((0, 0), sub, font=sub_font)
                sw = sbox[2] - sbox[0]
                draw.text(
                    ((width - sw) / 2, wm_top + th * 1.9),
                    sub, fill=_CARD_TAGLINE_RGB, font=sub_font,
                )
    except Exception as exc:  # noqa: BLE001 — decoration must not break the floor
        # silent-ok: the wordmark is pure decoration; on any draw failure the
        # solid navy card still saves below (the never-fail floor), so the card's
        # guarantee holds and there is nothing to escalate — debug is right here.
        logger.debug(
            "[SHOT_LIST] card wordmark draw failed, using solid field: %s", describe_exception(exc),
        )
    try:
        img.save(output_path, format="PNG")
    except OSError as exc:
        logger.warning("[SHOT_LIST] card save failed for %s: %s", output_path, describe_exception(exc))
        return False
    return os.path.exists(output_path) and os.path.getsize(output_path) > 0


def _card_enabled(site_config: Any) -> bool:
    """Master switch for the guaranteed-card rung (default on). Off ⇒ a shot
    with no clip drops as before (legacy behaviour, for A/B / never-card)."""
    if site_config is None:
        return True
    return str(
        site_config.get("video_fallback_card_enabled", "true") or "true",
    ).strip().lower() in ("true", "1", "yes")


# --- End-card (2026-08-25): brand the CTA tail ------------------------------
# The narration always ends on the per-lane CTA outro (media.cta.video /
# media.cta.video_short, appended by ``compose_narration_text``), but the shot
# list only plans the CONTENT — so the spoken CTA played over whatever clip
# happened to sit last (a random stock tail; the operator report's example was
# a neon-triangle stock clip under "Full article at Glad Labs"). When enabled,
# the render gives the CTA window its own scene: the same pure-PIL branded
# card the fallback ladder already guarantees, so every video ends on brand.
#
# Timing: the aligned caption SRT contains the CTA text verbatim on ASR
# timings, so the CTA's start is detected by matching the caption tail against
# the CTA tokens; a words-per-second estimate (derived from the SRT itself
# when present) is the fallback. The card window is clamped to
# [video_endcard_min_seconds, video_endcard_max_seconds] and the CONTENT
# scenes are fitted to end exactly where the card begins — total stays
# narration + hold, the same invariant media.qa's Check A audits. The card is
# appended as a SCENE, never a shot: ``shots_carded`` counts fallback-ladder
# failures for the real-source ship gate, and a deliberate end-card must not
# erode that ratio.

_ENDCARD_FALLBACK_WPS = 2.5  # ≈150 wpm — conversational TTS pace
_ENDCARD_MATCH_MIN = 0.7  # min CTA-token match fraction for SRT-based timing

_SRT_TS = re.compile(
    r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)"
)
_ENDCARD_TOKEN_NORM = re.compile(r"[^\w]+")


def _parse_srt_cues(srt_text: str) -> list[tuple[float, float, str]]:
    """Parse an SRT document into ``(start_s, end_s, text)`` cues.

    Tolerant by design — malformed blocks are skipped, never raised on. The
    input is our own ``segments_to_srt`` output in production, so this stays
    minimal (no VTT styling, no multi-hour edge polish).
    """
    cues: list[tuple[float, float, str]] = []
    for block in (srt_text or "").strip().split("\n\n"):
        lines = [ln for ln in block.strip().splitlines() if ln.strip()]
        if len(lines) < 2:
            continue
        ts_line = lines[1] if _SRT_TS.match(lines[1]) else lines[0]
        m = _SRT_TS.match(ts_line)
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        start = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000.0
        end = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000.0
        text_lines = lines[2:] if ts_line is lines[1] else lines[1:]
        text = " ".join(text_lines).strip()
        if end > start and text:
            cues.append((start, end, text))
    return cues


# Enough of the narration for the stock judge to see the shot's point.
_QA_NARRATION_MAX_WORDS = 60


def _read_caption_cues(caption_path: str | None) -> list[tuple[float, float, str]]:
    """The caption track's cues, or ``[]`` when there is no readable SRT."""
    if not caption_path or not os.path.exists(caption_path):
        return []
    try:
        with open(caption_path, encoding="utf-8") as fh:
            return _parse_srt_cues(fh.read())
    except OSError:
        return []


def _narration_by_shot(
    shots: list[Shot],
    cues: list[tuple[float, float, str]],
    *,
    narration_s: float | None = None,
) -> dict[int, str]:
    """The words spoken while each shot is planned to be on screen.

    Shot offsets are in the director's plan; the narration runs to its own
    length, and the assembly later fits one to the other proportionally. So
    each window is scaled by ``narration / plan`` before collecting the cues it
    overlaps. Approximate by a sentence at most, which is plenty for judging
    whether footage fits what is being said.
    """
    plan_total = sum(float(s.duration_s) for s in shots)
    total = narration_s or max((end for _, end, _ in cues), default=0.0)
    if not cues or plan_total <= 0 or total <= 0:
        return {}
    scale = total / plan_total
    out: dict[int, str] = {}
    for shot in shots:
        start = float(shot.narration_offset_s) * scale
        end = start + float(shot.duration_s) * scale
        words = " ".join(text for a, b, text in cues if b > start and a < end).split()
        if words:
            out[shot.idx] = " ".join(words[:_QA_NARRATION_MAX_WORDS])
    return out


_VIDEO_TOPIC_SQL = """
    SELECT COALESCE(NULLIF(p.title, ''), pt.topic) AS topic
      FROM pipeline_tasks pt
      LEFT JOIN posts p ON p.metadata->>'pipeline_task_id' = pt.task_id::text
     WHERE pt.task_id::text = $1
     LIMIT 1
"""


async def _video_topic(pool: Any, task_id: str) -> str:
    """What the video is about: the post's title, else the task's topic."""
    if pool is None or not task_id:
        return ""
    try:
        row = await pool.fetchrow(_VIDEO_TOPIC_SQL, task_id)
    except Exception as exc:  # noqa: BLE001  # silent-ok: the judge still has the narration
        logger.debug("[SHOT_QA] topic lookup failed for %s: %s", task_id, describe_exception(exc))
        return ""
    return str(row["topic"] or "") if row else ""


def _endcard_tokens(text: str) -> list[str]:
    return [
        t for t in (
            _ENDCARD_TOKEN_NORM.sub("", w.lower()) for w in (text or "").split()
        ) if t
    ]


def _detect_cta_start_s(
    cues: list[tuple[float, float, str]], cta_text: str,
) -> float | None:
    """Start time of the CTA outro in the caption stream, or None.

    Walks cues from the END, accumulating just enough of the tail to cover the
    CTA's token count (anchoring at the end means a CTA phrase echoed in the
    body can never mislead it), then fuzzy-matches the accumulated tail against
    the CTA tokens — the captions are usually the aligned clean script (CTA
    verbatim ⇒ near-1.0), but a raw-ASR fallback track still clears the 0.7
    floor on anything but a heavy mistranscription.
    """
    cta = _endcard_tokens(cta_text)
    if not cta or not cues:
        return None
    acc: list[str] = []
    start_idx = 0
    for i in range(len(cues) - 1, -1, -1):
        acc = _endcard_tokens(cues[i][2]) + acc
        start_idx = i
        if len(acc) >= len(cta):
            break
    matcher = difflib.SequenceMatcher(None, acc, cta, autojunk=False)
    matched = sum(b.size for b in matcher.get_matching_blocks())
    if matched / len(cta) < _ENDCARD_MATCH_MIN:
        return None
    return float(cues[start_idx][0])


def _plan_endcard(
    *,
    narration_s: float,
    hold_s: float,
    cta_text: str,
    srt_text: str,
    min_card_s: float,
    max_card_s: float,
) -> tuple[float, float] | None:
    """Split the render window into (content_target_s, card_s), or None.

    ``content_target_s + card_s == narration_s + hold_s`` always — the card
    absorbs the trailing hold, so the voice speaks the CTA over the card and
    the card holds one beat after it. Clamps keep a mis-detected CTA from
    branding half the video: the card never exceeds ``max_card_s`` nor a third
    of the total window, and never leaves under ~1s of content. None ⇒ render
    exactly as before (no CTA configured, or the window is too small).
    """
    cta = (cta_text or "").strip()
    if narration_s <= 0 or not cta:
        return None
    if min_card_s > max_card_s:
        min_card_s, max_card_s = max_card_s, min_card_s
    total = narration_s + max(0.0, hold_s)
    cues = _parse_srt_cues(srt_text) if srt_text else []
    cta_start = _detect_cta_start_s(cues, cta)
    if cta_start is None or cta_start >= narration_s:
        # Estimate from speech rate — derived from the SRT itself when
        # present (self-calibrating to the actual voice), else the
        # conversational-pace constant.
        words = sum(len(text.split()) for _, _, text in cues)
        wps = words / narration_s if words else _ENDCARD_FALLBACK_WPS
        cta_start = narration_s - len(cta.split()) / max(1.0, wps)
    card_s = total - cta_start
    card_s = min(max(card_s, min_card_s), max_card_s, total / 3.0)
    content_target = total - card_s
    if card_s < min_card_s or content_target <= 1.0:
        # The window is too small to brand (a sub-minimum card is a flash,
        # not an outro) — render exactly as before.
        return None
    return round(content_target, 3), round(card_s, 3)


def _endcard_enabled(site_config: Any) -> bool:
    """Master switch for the CTA end-card scene (default on)."""
    if site_config is None:
        return True
    return str(
        site_config.get("video_endcard_enabled", "true") or "true",
    ).strip().lower() in ("true", "1", "yes")


def _endcard_bounds(site_config: Any) -> tuple[float, float]:
    """(min, max) seconds the end-card may hold the frame."""
    if site_config is None:
        return 2.5, 8.0
    try:
        lo = float(site_config.get("video_endcard_min_seconds", 2.5) or 2.5)
    except (TypeError, ValueError):
        lo = 2.5
    try:
        hi = float(site_config.get("video_endcard_max_seconds", 8.0) or 8.0)
    except (TypeError, ValueError):
        hi = 8.0
    return lo, hi


def _resolve_endcard_tagline(site_config: Any) -> str:
    """Tagline under the wordmark: ``video_endcard_tagline``, deriving from
    ``site_domain`` when unset ('' per the NOT-NULL convention) — the card's
    job is sending viewers somewhere, and the domain is the somewhere. A
    whitespace-only value (e.g. ``' '``) is the explicit wordmark-only
    opt-out: set but blank ⇒ no tagline, no derivation."""
    if site_config is None:
        return ""
    raw = str(site_config.get("video_endcard_tagline", "") or "")
    if raw and not raw.strip():
        return ""
    tagline = raw.strip()
    if tagline:
        return tagline
    return str(site_config.get("site_domain", "") or "").strip()


# Cap on a failure reason copied into a finding body — long enough to keep the
# provider's own message, short enough that a finding stays readable on a phone.
_MAX_FALLBACK_REASON_CHARS = 240


def _emit_shot_fallback_finding(
    *, shot: Shot, post_id: str, rung: str, reason: str = "",
) -> None:
    """Advisory (info) finding when a shot was filled by the fallback ladder
    rather than its primary source. Info severity ⇒ lands in audit_log (the
    Findings/Pipeline dashboards read it) but is below the router floor, so it
    does NOT page — the 'mostly cards = outage' escalation is the gate's job.

    ``reason`` is the failed primary's ``ShotRenderResult.error``. It is not
    decoration: 306 of these findings accumulated over 60 days recording THAT a
    shot fell back but never WHY, while the cause sat unused on the same result
    object — so the audit trail could say "image_kenburns filled via substitute"
    306 times and still not answer which rung of image-gen was broken. Same
    doctrine as ``hero_render_fallback``: name the cause here, because the
    sidecar that produced it may be gone by the time anyone looks.
    """
    reason = (reason or "").strip()
    tail = f" reason: {reason[:_MAX_FALLBACK_REASON_CHARS]}" if reason else ""
    emit_finding(
        source="shot_list_renderer",
        kind="shot_fallback",
        title=f"shot {shot.idx} ({shot.source}) filled via {rung}",
        body=(
            f"shot {shot.idx} ({shot.source}) produced no clip from its primary "
            f"source; the fallback ladder filled the slot via '{rung}' so the "
            f"timeline stays whole. Many cards in one render signal an "
            f"image-gen/Pexels outage. Advisory only.{tail}"
        ),
        severity="info",
        dedup_key=f"shot_fallback:{post_id}:{shot.idx}",
        extra={
            "shot_idx": shot.idx, "source": shot.source, "rung": rung,
            "reason": reason[:_MAX_FALLBACK_REASON_CHARS],
        },
    )


# Style-modifier prefixes the director prepends to AI-source prompts
# (video-director SKILL.md STYLE POLICY); stripped to recover the subject nouns
# for a Pexels search when an image-gen shot must fall back to footage.
_STYLE_MODIFIERS = (
    "flat vector illustration", "cinematic illustration", "isometric 3d",
    "line art", "cyberpunk neon", "glassmorphism", "low poly", "watercolor",
    "pixel art", "paper cutout",
)

# Style NOUNS the director writes AFTER a modifier ("cyberpunk neon
# illustration, <subject>"). Only two entries above already carry the noun, so
# stripping the modifier alone leaves the noun as the first comma clause and
# ``split(",")[0]`` hands Pexels the literal word "illustration" — which
# returns a street artist painting a mural, the same top hit every time. The
# noun is stripped HERE rather than folded into ``_STYLE_MODIFIERS`` because
# that tuple is also the escalation-style vocabulary (``_select_ai_style``),
# where the modifier must stay bare.
_STYLE_NOUNS = frozenset({
    "illustration", "illustrations", "style", "art", "artwork", "render",
    "rendering", "image", "images", "graphic", "graphics", "scene", "design",
    "shot", "photo", "picture", "view", "look",
})

# Usable-VRAM floor for a presenter chunk, mirroring the seeded
# `video_presenter_min_free_vram_gb`. Measured on the 5090 2026-09-21: 20.2 GB
# for one chunk, 20.5 GB for three (~+0.17 GB/chunk), so ~21.2 GB at the
# 7-chunk ceiling; 23 leaves ~1.8 GB. The previous 26 refused renders on a
# card holding 25.9 GB free.
_PRESENTER_MIN_FREE_VRAM_GB = 23.0


# Sources whose failures may substitute to Pexels. Pexels itself is excluded —
# a missed pexels shot goes straight to the card (never image-gen a human).
_IMAGE_GEN_FAMILY = frozenset({"image_gen", "image_kenburns", "generative", "wan21"})

# Human nouns — mirrors the director prompt's HUMAN-SUBJECT POLICY list. A
# stock shot whose query names a person is NEVER escalated to an AI render:
# AI-generated faces/hands are the strongest slop tell, and real footage is
# the one sanctioned home for human subjects. Substring-matched on word
# boundaries against the query + intent.
_HUMAN_NOUNS = frozenset({
    "person", "people", "man", "men", "woman", "women", "human", "humans",
    "hand", "hands", "face", "faces", "developer", "developers", "engineer",
    "engineers", "team", "teams", "crowd", "worker", "workers", "child",
    "children", "kid", "kids", "student", "students", "doctor", "nurse",
    "customer", "customers", "user", "users", "speaker", "speakers",
    "someone", "somebody", "guy", "girl", "boy", "employee", "employees",
})
_WORD_RE = re.compile(r"[a-z]+")


def _names_human_subject(*texts: str) -> bool:
    """True when any text names a person."""
    for text in texts:
        if any(w in _HUMAN_NOUNS for w in _WORD_RE.findall((text or "").lower())):
            return True
    return False


def _ai_humans_allowed(site_config: Any) -> bool:
    """May a human-subject shot be rendered by the image model?

    Was a hard NO: the ban dates to an era when diffusion models produced
    melted faces and six-fingered hands, making AI people the loudest slop
    tell. Re-tested 2026-08-27 against the current image model
    (Z-Image-Turbo) in the house STYLIZED styles — clean faces, correct
    hands, on-palette — so the blanket ban retired in favour of this switch
    (default ON = AI humans permitted).

    The constraint that actually earns its keep is style, not subject:
    stylized illustration stays clean where photoreal humans still fall into
    uncanny territory, and the STYLE POLICY already forbids photoreal. Flip
    this off to restore the old real-footage-only behaviour for people.
    """
    if site_config is None:
        return True
    return str(
        site_config.get("video_ai_human_subjects_enabled", "true") or "true",
    ).strip().lower() in ("true", "1", "yes")


_QUERY_CLEAN_RE = re.compile(r"[^A-Za-z0-9 ]+")


def _clean_stock_query(raw: str) -> str:
    """Reduce an LLM reply to a bare stock-search query.

    Models like to answer in a sentence or wrap the query in quotes; Pexels
    matches literally, so punctuation and preamble poison the search. Takes
    the first non-empty line, strips a leading label, drops punctuation, and
    caps length at the schema's own 200-char query ceiling.
    """
    line = ""
    for candidate in (raw or "").splitlines():
        candidate = candidate.strip()
        if candidate:
            line = candidate
            break
    if ":" in line and len(line.split(":", 1)[0]) <= 12:
        line = line.split(":", 1)[1]  # drop a "Query:" style label
    cleaned = _QUERY_CLEAN_RE.sub(" ", line)
    out = " ".join(cleaned.split())[:200].strip()

    # Reject an INSTRUCTION ECHO. Observed in production 2026-08-27: the
    # director model answered "Write a better search query for a stock footage
    # clip" — the task restated, not a query. Un-caught, that string became a
    # literal Pexels search (returning nonsense), and keep-best then discarded
    # the result SILENTLY, so the whole repair looked like a no-op. A real
    # query names a subject; it does not talk about queries or searching.
    low = out.lower()
    if any(w in low for w in ("query", "search", "footage", "clip", "stock", "shot")):
        return ""
    words = out.split()
    if words and words[0].lower() in (
        "write", "provide", "return", "here", "output", "sure", "certainly",
    ):
        return ""
    if not (2 <= len(words) <= 12):
        return ""
    return out


async def _llm_restock_query(
    shot: Shot,
    *,
    all_shots: list[Shot],
    site_config: Any,
    pool: Any,
) -> str:
    """Ask the director model for a better stock query for one off-topic shot.

    Context is the OTHER shots' intents — collectively they describe what the
    video is about, which is exactly the context the original query lacked.
    No new graph state or ATOM_META input is needed for that (the shot list is
    already in hand), so this needs no fingerprint reseed.

    Humans stay allowed here: the policy's one home for people is real
    footage, so a re-query may absolutely name a person — it just has to make
    what they're DOING specific to the subject. Returns ``""`` on any failure
    (no model, no pool, empty/garbage reply) and the caller keeps what it has.
    """
    if site_config is None or pool is None:
        logger.info(
            "[SHOT_QA] shot %d re-query skipped — no %s available",
            shot.idx, "site_config" if site_config is None else "pool",
        )
        return ""
    model = (site_config.get("video_director_model", "") or "").strip()
    if not model:
        logger.info(
            "[SHOT_QA] shot %d re-query skipped — video_director_model unset",
            shot.idx,
        )
        return ""
    context = "; ".join(
        (s.intent or "").strip() for s in all_shots
        if s.idx != shot.idx and (s.intent or "").strip()
    )[:600]

    from poindexter.services.prompt_manager import get_prompt_manager

    prompt = get_prompt_manager().get_prompt(
        "video.restock_query",
        video_context=context or "(no other shots)",
        intent=(shot.intent or "").strip(),
        failed_query=(shot.query or "").strip(),
    )

    from poindexter.services.llm_providers.dispatcher import dispatch_complete

    # think=False + real output headroom: the director model is
    # thinking-capable, and its reasoning channel shares the output budget.
    # With a 64-token cap the trace ate the answer and what surfaced was an
    # instruction echo (2026-08-27). Same shape as the director/reviewer/
    # podcast thinking-leak family — see _resolve_director_think.
    think: bool | None = None
    if str(
        site_config.get("video_director_disable_thinking", "true") or "true",
    ).strip().lower() in ("true", "1", "yes"):
        think = False
    kwargs: dict[str, Any] = {}
    if think is not None:
        kwargs["think"] = think
    try:
        completion = await dispatch_complete(
            pool, [{"role": "user", "content": prompt}], model,
            tier="standard", phase="video_restock_query",
            temperature=0.4, max_tokens=256, timeout_s=90.0, **kwargs,
        )
        raw = getattr(completion, "text", "") or ""
    except Exception as exc:  # noqa: BLE001 — a re-query failure must not halt the render
        logger.warning(
            "[SHOT_QA] shot %d re-query call failed: %s",
            shot.idx, describe_exception(exc),
        )
        return ""
    cleaned = _clean_stock_query(raw)
    if not cleaned:
        logger.info(
            "[SHOT_QA] shot %d re-query produced no usable query (model said "
            "%r) — falling through to the render rung",
            shot.idx, raw.strip()[:120],
        )
    return cleaned


#: Things an image model renders WITH legible writing on them. The OCR gate
#: rejects those renders, so an escalation subject naming one is discarded in
#: favour of the shot's intent (2026-09-24: a graph screen and scrolling code
#: drew 26-235 characters and failed all six attempts).
_TEXT_MAGNET_RE = re.compile(
    r"\b(screens?|monitors?|displays?|terminals?|code|dashboards?|charts?|graphs?|"
    r"diagrams?|documents?|spreadsheets?|text|letters?|words?|signs?|signage|labels?|"
    r"logos?|newspapers?|books?|pages?|keyboards?|whiteboards?|numbers?|digits?)\b",
    re.I,
)
_SUBJECT_ECHO_STARTS = (
    "write", "provide", "return", "here", "output", "sure", "certainly", "describe",
)


def _clean_image_subject(raw: str) -> str:
    """Reduce an LLM reply to a wordless illustration subject, or ``""``.

    First non-empty line, a short leading label dropped, quotes and the final
    full stop stripped. Rejected (``""``): an instruction echo, a length
    outside 3-24 words, and a subject naming something the image model would
    draw with writing on it (``_TEXT_MAGNET_RE``).
    """
    line = ""
    for candidate in (raw or "").splitlines():
        candidate = candidate.strip()
        if candidate:
            line = candidate
            break
    if ":" in line and len(line.split(":", 1)[0]) <= 12:
        line = line.split(":", 1)[1]  # drop a "Subject:" style label
    line = " ".join(line.strip().strip("\"'`").split()).rstrip(".").strip()[:200]
    low = line.lower()
    words = line.split()
    if not (3 <= len(words) <= 24):
        return ""
    if words[0].lower().strip(",") in _SUBJECT_ECHO_STARTS or any(
        w in low for w in ("this shot", "the intent", "the subject", "illustration shows")
    ):
        return ""
    if _TEXT_MAGNET_RE.search(line):
        return ""
    return line


async def _llm_image_subject(
    shot: Shot,
    *,
    all_shots: list[Shot],
    site_config: Any,
    pool: Any,
) -> str:
    """Ask the director model for a WORDLESS subject to illustrate one shot.

    Used by the cross-family escalation (rung 2), whose substitute still is
    checked by image-gen's OCR gate. Same model and thinking switch as the
    re-query. Returns ``""`` on any failure, including a subject that names a
    text-bearing thing, and the caller falls back to the shot's intent.
    """
    if site_config is None or pool is None:
        return ""
    model = (site_config.get("video_director_model", "") or "").strip()
    if not model:
        return ""
    context = "; ".join(
        (s.intent or "").strip() for s in all_shots
        if s.idx != shot.idx and (s.intent or "").strip()
    )[:600]

    from poindexter.services.prompt_manager import get_prompt_manager

    prompt = get_prompt_manager().get_prompt(
        "video.escalation_image_subject",
        video_context=context or "(no other shots)",
        intent=(shot.intent or "").strip(),
    )

    from poindexter.services.llm_providers.dispatcher import dispatch_complete

    kwargs: dict[str, Any] = {}
    if str(
        site_config.get("video_director_disable_thinking", "true") or "true",
    ).strip().lower() in ("true", "1", "yes"):
        kwargs["think"] = False
    try:
        completion = await dispatch_complete(
            pool, [{"role": "user", "content": prompt}], model,
            tier="standard", phase="video_escalation_subject",
            temperature=0.5, max_tokens=256, timeout_s=90.0, **kwargs,
        )
        raw = getattr(completion, "text", "") or ""
    except Exception as exc:  # noqa: BLE001 — a subject failure must not halt the render
        logger.warning(
            "[SHOT_QA] shot %d illustration-subject call failed: %s",
            shot.idx, describe_exception(exc),
        )
        return ""
    cleaned = _clean_image_subject(raw)
    if not cleaned:
        logger.info(
            "[SHOT_QA] shot %d illustration subject unusable (model said %r) — "
            "using the shot's intent",
            shot.idx, raw.strip()[:120],
        )
    return cleaned


#: A beat label in front of an intent: "The 'turn': ...", "cold-open hook — ...".
_INTENT_LABEL_RE = re.compile(r"^(?P<label>[^:—–]{1,40}?)\s*(?::|\s[—–-])\s+(?P<rest>\S.*)$", re.S)
_INTENT_VERB_RE = re.compile(
    r"^(?:(?:the\s+)?presenter\s+\w+s\s+|(?:to\s+)?(?:illustrat(?:es?|ing)|visuali[sz](?:es?|ing)|"
    r"(?:show|depict|represent|convey)(?:s|ing)?)\s+)", re.I,
)
_QUOTE_CHARS_RE = re.compile("[\"\u201c\u201d]|(?<!\\w)['\u2018]|['\u2019](?!\\w)")


def _subject_from_intent(intent: str) -> str:
    """An intent with its planning words taken off, for a prompt that must use it.

    The intent is the director's note to itself. Handed to an image model as
    it is, "the 'turn' — reframing the redundant checks" was drawn as the word
    TURN across the frame (1e441e7f, 2026-12-27): quoted words are what an
    image model letters. The last resort when no model wrote a real subject.
    """
    text = " ".join((intent or "").split())
    m = _INTENT_LABEL_RE.match(text)
    if m and len(m.group("label").split()) <= 4:
        text = m.group("rest")
    text = _INTENT_VERB_RE.sub("", text)
    return " ".join(_QUOTE_CHARS_RE.sub("", text).split()).strip(" .")


def _is_intent_prompt(shot: Shot) -> bool:
    """True for a still whose picture prompt is only its intent (behind the style)."""
    prompt = (shot.prompt or "").strip().rstrip(".").lower()
    intent = (shot.intent or "").strip().rstrip(".").lower()
    if shot.source != "image_kenburns" or not prompt or not intent:
        return False
    return prompt == intent or prompt.endswith(f", {intent}")


async def _write_subjects_for_intent_prompts(
    shots: list[Shot], *, site_config: Any, pool: Any, niche_slug: str | None = None,
) -> list[Shot]:
    """Give each still that would be drawn from its intent a subject to draw.

    A presenter shot that is turned into a still (back to back with another,
    or over the budget) has no picture prompt, so the demotion uses its
    intent. Here, where the renderer has a model, that becomes a wordless
    subject; the cleaned intent stands in when the model gives nothing usable.
    Runs on the capped list, so lists stored before this rule get it too.

    Asking loads the director model onto the render GPU, so the card is
    cleared once afterwards, before the first still is drawn.
    """
    out: list[Shot] = []
    asked = False
    for shot in shots:
        if not _is_intent_prompt(shot):
            out.append(shot)
            continue
        written = await _llm_image_subject(
            shot, all_shots=shots, site_config=site_config, pool=pool,
        )
        asked = asked or (site_config is not None and pool is not None)
        subject = written or _subject_from_intent(shot.intent or "")
        if not subject:
            out.append(shot)
            continue
        style = _select_ai_style(site_config, shot.idx, niche_slug=niche_slug)
        logger.info(
            "[SHOT_LIST] shot %d would have been drawn from its planning note %r; "
            "drawing %r instead", shot.idx, shot.intent, subject,
        )
        out.append(shot.model_copy(update={"prompt": f"{style}, {subject}"}))
    if asked:
        await _soft_clear_card("still subjects")
    return out


def _select_ai_style(site_config: Any, shot_idx: int, *, niche_slug: str | None = None) -> str:
    """Style modifier for an escalated shot.

    With a house style set (``media_house_style`` / the niche override) every
    escalation uses it — an escalated shot must not be the one shot in the
    video wearing a different look. Otherwise rotate by index so several
    escalations in one video don't all land in the same modifier; operators
    can narrow that pool via ``video_shot_escalation_styles`` (CSV)."""
    if site_config is not None:
        from poindexter.services.media_subject_policy import resolve_media_policy

        house = resolve_media_policy(site_config, niche_slug).house_style
        if house:
            return house
    styles: tuple[str, ...] = _STYLE_MODIFIERS
    if site_config is not None:
        raw = str(site_config.get("video_shot_escalation_styles", "") or "").strip()
        if raw:
            picked = tuple(s.strip() for s in raw.split(",") if s.strip())
            if picked:
                styles = picked
    return styles[shot_idx % len(styles)]


#: Compositions whose subject recedes to a point in the MIDDLE of the frame —
#: a corridor, an aisle, a tunnel, a beam converging. The Ken Burns rotation
#: is blind to content and will happily drift one of these toward a corner,
#: panning away from the thing the picture is looking down (operator
#: feedback 2026-09-23, on a long shot of a pipe hallway that drifted to the
#: top-left). These pin the centre-anchored preset instead.
_VANISHING_POINT_RE = re.compile(
    r"\b(hallway|corridor|aisle|tunnel|walkway|passage|nave|"
    r"vanishing point|receding|recedes|converging|converges|"
    r"down a row|rows? of|into the distance|stretching away|"
    r"perspective view|one[- ]point perspective)\b",
    re.I,
)


def kenburns_variant_for(prompt: str) -> int | None:
    """Pin a Ken Burns preset from what the shot DEPICTS, or ``None``.

    Only one rule today, because only one is earned: a composition that
    recedes to a central vanishing point must zoom toward that centre. Every
    other shot keeps the by-index rotation, which is what stops adjacent
    stills all drifting the same way.
    """
    if not prompt:
        return None
    return KEN_BURNS_CENTER if _VANISHING_POINT_RE.search(prompt) else None


def _ai_prompt_from_stock_shot(shot: Shot, *, style: str, subject: str = "") -> str:
    """Build a stylized image-gen prompt for an off-topic stock shot.

    The subject is, in order: a wordless visual metaphor the director model
    wrote for the shot (``_llm_image_subject``), else the shot's INTENT, which
    carries the topic. The stock QUERY is left out. It is what went wrong (a
    literal scene noun the search matched to unrelated footage), and its camera
    nouns are exactly what an image model draws WITH writing on: on 2026-09-24
    "diverging lines graph screen" and "computer code scrolling on monitor"
    drew 26-235 legible characters, the OCR gate rejected every attempt, and
    both shots shipped as the previous shot running on. The query is only the
    last resort for a shot with no intent. Style modifier + palette follow the
    director's STYLE POLICY (stylized, never photoreal) so the substitute
    lands on-brand rather than as a second miss.
    """
    subject = (
        (subject or "").strip()
        or _subject_from_intent(shot.intent or "")
        or (shot.query or "").strip()
    )
    return (
        f"{style}, {subject}, deep navy and cyan palette, "
        "clean composition, empty unpopulated scene"
    )


def _pexels_query_from_shot(shot: Shot, *, house_style: str = "") -> str:
    """Best-effort stock-search query for an image-gen-family shot falling back
    to Pexels. Prefers the concrete prompt subject (leading style-modifier,
    any style noun it left behind, and the trailing palette clause stripped)
    over the abstract intent. The image-gen prompt policy forbids human nouns,
    so the derived subject is non-human by contract.

    Stripping the style NOUN is load-bearing, not tidying. Measured on
    production shot lists 2026-09-20: five of eight real director prompts
    reduced to the query ``"illustration"`` or ``"style"``, because
    ``_STYLE_MODIFIERS`` holds ``"cyberpunk neon"`` while the director writes
    ``"cyberpunk neon illustration, <subject>"``. Pexels answers
    ``"illustration"`` with the same clip of a muralist every time, so two
    unrelated published videos opened the same shot with the same painter.
    """
    prompt = (shot.prompt or "").strip()
    low = prompt.lower()
    # The house style is a modifier too, and it is NOT in ``_STYLE_MODIFIERS``
    # (it is operator text). Left unstripped it would become the Pexels query
    # verbatim — the #3884 muralist bug back through a new door.
    hs = (house_style or "").strip().lower()
    if hs and low.startswith(hs):
        prompt = prompt[len(hs):].lstrip(" ,").strip()
        low = prompt.lower()
    for mod in _STYLE_MODIFIERS:
        if low.startswith(mod):
            prompt = prompt[len(mod):].lstrip(" ,").strip()
            break
    # Peel style nouns the modifier left at the front, whether they stand as
    # their own clause ("illustration, a server hall") or lead the subject
    # clause ("illustration of a server hall").
    while prompt:
        head, sep, rest = prompt.partition(",")
        head = head.strip()
        if head.lower() in _STYLE_NOUNS:
            prompt = rest.strip()
            continue
        tokens = head.split()
        if tokens and tokens[0].lower() in _STYLE_NOUNS:
            prompt = (" ".join(tokens[1:]) + sep + rest).lstrip(" ,").strip()
            continue
        break
    subject = prompt.split(",")[0].strip() if prompt else ""
    # A bare style word is worse than no query at all: the caller falls through
    # to the brand card, which beats an irrelevant stock clip nobody reviewed.
    if subject.lower() in _STYLE_NOUNS:
        subject = ""
    return subject or (shot.intent or "").strip()


async def _substitute_failed_shot(
    shot: Shot,
    *,
    work_dir: Path,
    pexels_key: str,
    orientation: str,
    http_client_factory: Any,
    house_style: str = "",
) -> str | None:
    """Rung-2 cross-family substitute: an image-gen-family shot whose render
    hard-failed retries as REAL Pexels footage (video first, then photo) from a
    prompt/intent-derived query. Returns a clip_path or None. The reverse
    direction (pexels → image-gen) is intentionally never attempted."""
    if not pexels_key:
        return None
    query = _pexels_query_from_shot(shot, house_style=house_style)
    if not query:
        return None
    video_path = str(work_dir / f"shot_{shot.idx:02d}_sub.mp4")
    if await _render_pexels_video(
        query=query, output_path=video_path, api_key=pexels_key,
        orientation=orientation, http_client_factory=http_client_factory,
    ):
        return video_path
    photo_path = str(work_dir / f"shot_{shot.idx:02d}_sub.jpg")
    if await _render_pexels_image(
        query=query, output_path=photo_path, api_key=pexels_key,
        orientation=orientation, http_client_factory=http_client_factory,
    ):
        return photo_path
    return None


async def _backfill_pass(
    states: list[_ShotState],
    *,
    render_kwargs: dict[str, Any],
    site_config: Any,
    post_id: str,
    width: int,
    height: int,
    wordmark: str,
    qa: _QAConfig | None = None,
    pool: Any = None,
) -> None:
    """Fill every shot that produced no clip so the slot is never empty (never
    drop a shot). Sets ``st.rung`` and preserves each shot's ``duration_s`` so
    the concat still sums to the plan.

    The ladder for a failed AI still, in order: draw it again
    (``_redraw_failed_still``), stock footage that the vision check accepts
    (``_substitute_is_on_topic``), the brand card. The first and the check
    need ``qa``; a caller that passes none gets the stock clip unchecked, as
    every render did until 2026-12-22.
    """
    card_ok = _card_enabled(site_config)
    work_dir: Path = render_kwargs["work_dir"]
    # A screenplay video (a cartoon) draws every picture from its cast. Stock
    # footage in it is a different film: the cyberpunk Cinderella (2026-10-14)
    # cut to real women reading in a bedroom when two stills failed. Its failed
    # slot holds a picture of its own instead (``_held_picture``).
    reference_ctx = render_kwargs.get("reference_ctx")
    house_style = ""
    if site_config is not None:
        from poindexter.services.media_subject_policy import resolve_media_policy

        house_style = resolve_media_policy(
            site_config, render_kwargs.get("niche_slug")).house_style
    no_fallbacks = _no_fallbacks(reference_ctx, site_config)
    for st in states:
        if st.result.success and st.result.clip_path:
            continue  # primary / holdover / substitute already filled the slot
        # Read the primary's error NOW: every rung below replaces ``st.result``
        # with its own success row, which carries no error, so reading it after
        # the swap would always report an empty reason.
        primary_error = st.result.error or ""
        if no_fallbacks:
            # A cartoon takes no stand-in: the shot is drawn again, and one
            # that cannot be made fails the render (render_shot_list).
            await _retry_failed_shot(st, render_kwargs=render_kwargs, site_config=site_config)
            continue
        if reference_ctx is not None:
            held = await _held_picture(st, states, reference_ctx)
            if held:
                st.result = ShotRenderResult(
                    idx=st.shot.idx, source=st.shot.source, success=True,
                    clip_path=held, duration_s=st.shot.duration_s,
                )
                st.rung = "hold"
                _emit_shot_fallback_finding(
                    shot=st.shot, post_id=post_id, rung="hold", reason=primary_error,
                )
                continue
        if st.shot.source in _IMAGE_GEN_FAMILY and reference_ctx is None:
            if await _redraw_failed_still(
                st, render_kwargs=render_kwargs, site_config=site_config,
                qa=qa, pool=pool, post_id=post_id, reason=primary_error,
            ):
                continue
            sub_path = await _substitute_failed_shot(
                st.shot,
                work_dir=work_dir,
                pexels_key=render_kwargs["pexels_key"],
                orientation=render_kwargs["orientation"],
                http_client_factory=render_kwargs["http_client_factory"],
                house_style=house_style,
            )
            if sub_path and not await _substitute_is_on_topic(
                st, sub_path, site_config=site_config, qa=qa, pool=pool, post_id=post_id,
            ):
                sub_path = None
            if sub_path:
                st.result = ShotRenderResult(
                    idx=st.shot.idx, source=st.shot.source, success=True,
                    clip_path=sub_path, duration_s=st.shot.duration_s,
                )
                st.rung = "substitute"
                _emit_shot_fallback_finding(
                    shot=st.shot, post_id=post_id, rung="substitute",
                    reason=primary_error,
                )
                continue
        if card_ok:
            card_path = str(work_dir / f"shot_{st.shot.idx:02d}_card.png")
            if _render_brand_card(
                output_path=card_path, width=width, height=height, wordmark=wordmark,
            ):
                st.result = ShotRenderResult(
                    idx=st.shot.idx, source=st.shot.source, success=True,
                    clip_path=card_path, duration_s=st.shot.duration_s,
                )
                st.rung = "card"
                _emit_shot_fallback_finding(
                    shot=st.shot, post_id=post_id, rung="card",
                    reason=primary_error,
                )
                continue
        st.rung = "dropped"


def _failed_still_redraw_attempts(site_config: Any) -> int:
    key = "video_failed_still_redraw_attempts"
    try:
        raw = DEFAULTS[key] if site_config is None else site_config.get(key, DEFAULTS[key])
        return max(0, int(float(str(raw).strip())))
    except (TypeError, ValueError):
        return int(float(DEFAULTS[key]))


async def _redraw_failed_still(
    st: _ShotState,
    *,
    render_kwargs: dict[str, Any],
    site_config: Any,
    qa: _QAConfig | None,
    pool: Any,
    post_id: str,
    reason: str,
) -> bool:
    """Draw a failed AI still again before any stand-in takes its slot.

    A still usually fails because image-gen could not load: something else held
    the card. On the 4 news Shorts rendered 2026-12-20 and 12-21 every AI shot
    failed that way (Stable Audio held 11 GB, fixed at its source by
    stack#4765) and 14 of 16 were filled with stock footage built from an
    illustration prompt. The operator rejected three of the four for "a random
    shot of a human doing a backflip", "a random shot of traffic" and "a lock on
    a bridge". The picture the director asked for was one freed card away.

    ``_ready_card_for_escalation`` frees the card and waits for image-gen, the
    same step the escalation and repair stills take. A hero is drawn again as
    its still, without the animation: that is minutes of GPU at the end of a
    render, and a still of the right subject beats stock of the wrong one.
    Up to ``video_failed_still_redraw_attempts`` tries (0 turns this off). True
    when the slot is filled.
    """
    if qa is None:
        return False
    attempts = _failed_still_redraw_attempts(site_config)
    shot = st.shot
    if shot.source in _HERO_SOURCES:
        shot = shot.model_copy(update={"source": "image_kenburns"})
    for attempt in range(1, attempts + 1):
        await _ready_card_for_escalation(render_kwargs)
        cand = await _render_one_shot(
            shot, prior_clip=None, attempt=attempt,
            **_candidate_render_kwargs(render_kwargs, f"redraw{attempt}"),
        )
        if not (cand.success and cand.clip_path):
            logger.warning(
                "[SHOT_LIST] shot %d redraw %d failed: %s", st.shot.idx, attempt, cand.error,
            )
            continue
        st.result, st.rung = cand, "retried"
        if qa.enabled:
            # The score pass ran before this one, so score the new picture
            # here: unscored, the finalize pass would report the vision model
            # as unavailable.
            st.qa = await score_shot_frame(
                frame_path=cand.clip_path, shot=st.shot,
                site_config=site_config, pool=pool,
                topic=qa.topic, narration=qa.narration.get(st.shot.idx, ""),
            )
        logger.info(
            "[SHOT_LIST] shot %d drawn on redraw %d (first failure: %s)",
            st.shot.idx, attempt, reason,
        )
        _emit_shot_fallback_finding(shot=st.shot, post_id=post_id, rung="retried", reason=reason)
        return True
    return False


async def _substitute_is_on_topic(
    st: _ShotState,
    clip_path: str,
    *,
    site_config: Any,
    qa: _QAConfig | None,
    pool: Any,
    post_id: str,
) -> bool:
    """False when the vision check scores a stand-in stock clip under the bar.

    The stand-in's search query is cut from an illustration prompt ("a shipping
    crate with a glowing holographic lock"), and the stock library matches the
    words literally. Every other stock clip in a render is scored against its
    shot; this one shipped unscored, with ``qa_score`` NULL on its audit row.
    A clip that cannot be scored (model down, QA off) is kept, as elsewhere.
    A rejected clip leaves the slot to the brand card, which says nothing
    wrong about the story.
    """
    if qa is None or not qa.enabled:
        return True
    scored = await score_shot_frame(
        frame_path=clip_path, shot=st.shot, site_config=site_config, pool=pool,
        topic=qa.topic, narration=qa.narration.get(st.shot.idx, ""),
    )
    if scored.score is None or scored.score >= qa.threshold:
        return True
    logger.info(
        "[SHOT_QA] shot %d stand-in stock clip scored %.0f < %.0f, not used: %s",
        st.shot.idx, scored.score, qa.threshold, scored.reason,
    )
    emit_finding(
        source="shot_list_renderer", kind="shot_substitute_rejected",
        title=f"shot {st.shot.idx}: off-topic stand-in stock clip not used",
        body=(
            f"shot {st.shot.idx} ({st.shot.source}) failed to render and its "
            f"stand-in stock clip scored {scored.score:.0f} against threshold "
            f"{qa.threshold:.0f}, so the slot went to the next rung. "
            f"reason: {scored.reason}"
        ),
        severity="info",
        dedup_key=f"shot_substitute_rejected:{post_id}:{st.shot.idx}",
        extra={
            "shot_idx": st.shot.idx, "source": st.shot.source,
            "score": scored.score, "threshold": qa.threshold,
        },
    )
    return False


async def _retry_failed_shot(st: _ShotState, *, render_kwargs: dict[str, Any], site_config: Any) -> None:
    """Render a cartoon shot that produced nothing again, up to
    ``story_shot_render_attempts`` more times; ``st.rung`` ends "retried" or "failed"."""
    error = st.result.error or "no clip"
    for attempt in range(1, _shot_render_attempts(site_config) + 1):
        if st.shot.source in _IMAGE_GEN_FAMILY:
            await _ready_card_for_escalation(render_kwargs)
        cand = await _render_one_shot(
            st.shot, prior_clip=None, attempt=attempt,
            **_candidate_render_kwargs(render_kwargs, f"retry{attempt}"),
        )
        if cand.success and cand.clip_path:
            logger.info("[SHOT_LIST] shot %d rendered on retry %d (first failure: %s)", st.shot.idx, attempt, error)
            st.result, st.rung = cand, "retried"
            return
        error = cand.error or error
        logger.warning("[SHOT_LIST] shot %d retry %d failed: %s", st.shot.idx, attempt, error)
    st.result = ShotRenderResult(idx=st.shot.idx, source=st.shot.source, success=False, error=error)
    st.rung = "failed"


_STILL_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")


def _score_mix(shot_list: Any, site_config: Any) -> dict[str, Any]:
    """How a screenplay render mixes its score: ``story_score_dbfs``, ducked under the lines.

    A cartoon's score is its soundtrack, not a bed under narration. Other
    renders keep the compositor's defaults (a constant -18 dB bed).
    """
    if getattr(shot_list, "timing", "fit") != "exact" or site_config is None:
        return {}
    level = site_config.get("story_score_dbfs", DEFAULTS["story_score_dbfs"])
    duck = site_config.get("story_score_duck", DEFAULTS["story_score_duck"])
    return {
        "soundtrack_dbfs": float(level if level not in (None, "") else DEFAULTS["story_score_dbfs"]),
        "soundtrack_duck": str(duck).strip().lower() in ("true", "1", "yes", "on"),
    }


async def _held_picture(st: _ShotState, states: list[_ShotState], ctx: ReferenceContext) -> str | None:
    """A failed cartoon shot's stand-in: its scene's place, else the picture before it.

    The scene's establishing picture keeps the slot in the right place; the
    previous filled shot (its last frame, when it is a clip) keeps the cut
    continuous. ``None`` when neither exists, and the slot falls to the card.
    """
    from poindexter.services.video_renderers.shot_vision_qa import _final_frame

    scene = _plate_key(st.shot)
    place = (ctx.places.get(scene) or _location_plate(ctx, _place_key(st.shot))) if scene else None
    if place and os.path.exists(place):
        return place
    before = [s for s in states if s.shot.idx < st.shot.idx and s.result.success and s.result.clip_path]
    for prev in reversed(before):
        path = str(prev.result.clip_path)
        if not os.path.exists(path):
            continue
        if path.lower().endswith(_STILL_SUFFIXES):
            return path
        frame = await _final_frame(path)
        if frame:
            return frame
    return None


async def _resolve_demo_clip(
    shot: Shot,
    site_config: Any,
) -> tuple[str, float, str]:
    """Locate a pre-baked CLI demo clip. Returns ``(path, duration_s, error)``.

    Demo clips are baked out of band (``poindexter media demos bake``) rather
    than recorded during a render, so this is a lookup, not a render — see
    ``services/demo_clips.py`` for why.

    The ``demo_id`` is re-checked against the slug pattern here even though
    ``Shot`` already validates it. This function turns the value into a
    filesystem path, and a shot list can reach it by routes that skip
    re-validation (a hand-edited ``pipeline_versions`` row, a future caller
    building a ``Shot`` directly), so the check belongs at the point of use as
    well as at the boundary.
    """
    demo_id = (shot.demo_id or "").strip()
    if not demo_id:
        return "", 0.0, "cli_demo shot has no demo_id"
    if not _DEMO_ID_RE.fullmatch(demo_id):
        return "", 0.0, f"demo_id {demo_id!r} is not a valid slug"

    clip_dir = "/home/appuser/.poindexter/demo-clips"
    if site_config is not None:
        clip_dir = str(site_config.get("demo_clip_dir", clip_dir) or clip_dir)

    path = Path(clip_dir) / f"{demo_id}.mp4"
    # Belt-and-braces against a clip_dir that itself contains traversal, and
    # against symlink escapes: the resolved path must stay under the resolved
    # clip directory.
    try:
        resolved = path.resolve()
        root = Path(clip_dir).resolve()
        if not resolved.is_relative_to(root):
            return "", 0.0, f"demo clip for {demo_id!r} resolves outside {clip_dir}"
    except OSError as exc:
        return "", 0.0, f"demo clip path error for {demo_id!r}: {exc}"

    if not resolved.is_file():
        return "", 0.0, (
            f"demo clip {demo_id!r} not baked at {resolved} — run "
            f"`poindexter media demos bake --slug {demo_id}`"
        )

    duration = await _probe_duration_s(str(resolved)) or 0.0
    if duration <= 0:
        return "", 0.0, f"demo clip {demo_id!r} has unreadable duration"
    return str(resolved), duration, ""


@dataclass
class ReferenceContext:
    """Per-render state for reference-conditioned stills (poindexter#1141).

    ``cast``: the persona slugs of a screenplay video, used as style-only
    references for a shot that shows nobody. ``portraits`` caches each fetched
    portrait path. ``card_cleared``: image-gen and Ollama are evicted ONCE per
    render before the first reference still, not before every one (each hard
    unload can trigger a sidecar restart). ``pool``: the render's DB pool,
    for the vision check on each talking frame.
    """

    cast: tuple[str, ...] = ()
    portraits: dict[str, str | None] = field(default_factory=dict)
    card_cleared: bool = False
    # Stills already drawn in this work dir, by prompt + references: a scene's
    # master shot recurs between lines and must be the SAME picture each time.
    drawn: dict[str, str] = field(default_factory=dict)
    pool: Any = None
    # Per-piece portraits (VideoShotList.cast_portraits): a reused character
    # drawn in this piece's style. Wins over the persona's own portrait_url.
    portrait_urls: dict[str, str] = field(default_factory=dict)
    # Backdrop continuity: each scene's establishing shot, and its drawn
    # picture once drawn. Every other picture of the scene takes that picture
    # as a place reference, so the scene keeps one background.
    establishing: dict[str, Any] = field(default_factory=dict)
    places: dict[str, str] = field(default_factory=dict)


def _portrait_url(persona: Any, ctx: ReferenceContext | None) -> str:
    """The portrait to draw ``persona`` from in this render."""
    if ctx is not None and ctx.portrait_urls.get(persona.slug):
        return ctx.portrait_urls[persona.slug]
    return str(persona.portrait_url or "")


def _cast_named_in(prompt: str, cast: tuple[str, ...], site_config: Any) -> list[str]:
    """Cast slugs whose id or display name appears as a word in ``prompt``."""
    from poindexter.services.persona_service import get_persona

    found: list[str] = []
    for slug in cast:
        persona = get_persona(site_config, slug)
        names = {slug, (getattr(persona, "display_name", "") or "")}
        for name in (n for n in names if n):
            if re.search(rf"\b{re.escape(name)}\b", prompt or "", re.IGNORECASE):
                found.append(slug)
                break
    return found


def reference_context_for(shot_list: Any) -> ReferenceContext | None:
    """A screenplay video (``timing="exact"``) draws its stills from its cast's
    portraits; any other list keeps the text path (``None``). The cast is every
    character and speaker in the list, in first-appearance order."""
    if getattr(shot_list, "timing", "fit") != "exact":
        return None
    cast: list[str] = []
    for shot in shot_list.shots:
        for slug in [*(shot.characters or []), *([shot.speaker] if shot.speaker else [])]:
            if slug not in cast:
                cast.append(slug)
    overrides = getattr(shot_list, "cast_portraits", None) or {}
    establishing = {
        _place_key(shot): shot for shot in shot_list.shots
        if getattr(shot, "establishing", False) and _place_key(shot) and shot.prompt
    }
    return ReferenceContext(
        cast=tuple(cast), portrait_urls={str(k): str(v) for k, v in overrides.items() if v},
        establishing=establishing,
    )


def _place_key(shot: Any) -> str:
    """The background a shot shares: its location, else its scene (older lists)."""
    return str(getattr(shot, "location_id", None) or getattr(shot, "scene_id", None) or "")


def _plate_key(shot: Any) -> str:
    """The plate a shot is drawn in: its location in its scene's colour-script palette.

    One location seen in two palettes (the rooftop at dusk, then at midnight)
    has two plates, the second relit from the first, so the place stays the
    same and only its colours and light change. Without a palette it is the
    location's own key.
    """
    import hashlib

    place = _place_key(shot)
    palette = str(getattr(shot, "palette", None) or "").strip().lower()
    if not place or not palette:
        return place
    return f"{place}@{hashlib.sha256(palette.encode('utf-8')).hexdigest()[:8]}"


def _location_plate(ctx: ReferenceContext, place: str) -> str | None:
    """Any plate already drawn for location ``place``, in whichever palette (first drawn wins)."""
    for key, path in ctx.places.items():
        if (key == place or key.startswith(f"{place}@")) and os.path.exists(path):
            return path
    return None


async def _edit_plate(
    base: str, prompt: str, *, output_path: str, ctx: ReferenceContext, site_config: Any,
) -> bool:
    """Redraw the plate ``base`` with the image-edit model, told ``prompt``.

    Used to relight a plate into another palette (``story_relight_template``)
    and to clear characters out of one (``story_plate_clear_template``); both
    keep the place itself. ``output_path`` may be ``base``.
    """
    from poindexter.services import reference_frames as rf
    from poindexter.services.settings_defaults import DEFAULTS

    def _dim(key: str) -> int:
        value = site_config.get(key, None) if site_config is not None else None
        return int(float(value if value not in (None, "") else DEFAULTS[key]))

    if not ctx.card_cleared:
        await _clear_image_gen_for_hero(site_config)
        ctx.card_cleared = True
    staged = f"{output_path}.edit.png"
    ok, why = await rf.render_reference_frame(
        prompt=f"{prompt} {_plate_text('video_reference_text_rule', site_config)}".strip(),
        reference_paths=[base], output_path=staged,
        width=_dim("video_reference_width"), height=_dim("video_reference_height"), site_config=site_config,
    )
    if not ok or not os.path.exists(staged):
        logger.warning("[SHOT_LIST] editing plate %s failed: %s", base, why)
        return False
    os.replace(staged, output_path)
    return True


def _plate_text(key: str, site_config: Any) -> str:
    from poindexter.services.settings_defaults import DEFAULTS

    value = site_config.get(key, None) if site_config is not None else None
    return str(DEFAULTS[key] if value in (None, "") else value).strip()


async def _relight_plate(
    base: str, palette: str, *, output_path: str, ctx: ReferenceContext, site_config: Any,
) -> bool:
    """Draw ``base``, a location's plate, again in ``palette`` (``story_relight_template``)."""
    prompt = _plate_text("story_relight_template", site_config).replace("{palette}", palette.strip().rstrip("."))
    ok = await _edit_plate(base, prompt, output_path=output_path, ctx=ctx, site_config=site_config)
    if not ok:
        logger.warning("[SHOT_LIST] relighting plate %s failed; drawing it afresh", base)
    return ok


async def _empty_the_plate(path: str, key: str, ctx: ReferenceContext, site_config: Any) -> None:
    """Make sure the plate at ``path`` has nobody in it, clearing out anyone the judge finds.

    The plate is drawn with the cast's portraits as style references, and the
    edit model drew a character into the "empty" place on every one of three
    draws (Cinder on the dock, 2026-10-14) although the prompt said nobody was
    there. Asked to remove them, it cleared the place and kept everything else.
    So the judge looks (``qa.empty_plate``) and a plate with someone in it is
    cleared (``story_plate_clear_template``), up to
    ``video_cast_talking_frame_attempts`` times. Fail-soft: no judge, no pool
    or a failed clear keeps the plate as drawn.
    """
    from poindexter.services.video_renderers.shot_vision_qa import check_empty_plate

    if getattr(ctx, "pool", None) is None:
        return
    clear = _plate_text("story_plate_clear_template", site_config)
    attempts = _talking_frame_attempts(site_config)
    for attempt in range(1, attempts + 1):
        verdict = await check_empty_plate(frame_path=path, site_config=site_config, pool=ctx.pool)
        if verdict.ok is not False:
            return
        logger.warning(
            "[SHOT_LIST] plate %s has %s character(s) in it (check %d/%d): %s; clearing them out",
            key, verdict.people, attempt, attempts, verdict.reason,
        )
        if not clear or not await _edit_plate(path, clear, output_path=path, ctx=ctx, site_config=site_config):
            return
    logger.warning("[SHOT_LIST] plate %s still not confirmed empty after %d clears", key, attempts)


async def _place_for(
    shot: Shot, ctx: ReferenceContext, *, work_dir: Path, site_config: Any, http_client_factory: Any,
) -> str | None:
    """The place reference for ``shot``'s scene, drawing it first if need be.

    The plate is keyed by location and colour-script palette
    (:func:`_plate_key`): a location already drawn in another palette is
    relit from that plate rather than drawn again, so it keeps its buildings.

    A scene whose establishing shot carries ``place_prompt`` gets an empty
    background plate: the place drawn with nobody in it (style-only
    references), used by every picture of the scene, the establishing one
    included. With a character in the reference, the edit model carried their
    features into the background: Mara's wings were stuck on the buildings
    behind Cinder and Bolt (2026-10-14). An older list without a plate prompt
    uses the establishing shot's own picture, drawn ahead of its turn when
    needed and reused when its turn comes. ``None`` for a shot with no scene,
    or when nothing can be drawn.
    """
    from poindexter.services.settings_defaults import DEFAULTS

    scene = _place_key(shot)
    if not scene:
        return None
    key = _plate_key(shot)
    est = ctx.establishing.get(scene)
    plate = str(getattr(est, "place_prompt", "") or "") if est is not None else ""
    if getattr(shot, "establishing", False) and not plate:
        return None
    if key in ctx.places and os.path.exists(ctx.places[key]):
        return ctx.places[key]
    # Without a plate, the establishing picture is drawn ahead of its turn
    # only as a still: a generative shot's first frame is drawn at the hero
    # size for the motion model, so it waits for its turn.
    if est is None or (not plate and est.source not in ("image_gen", "image_kenburns")):
        return None

    def _dim(key: str) -> int:
        raw = site_config.get(key, None) if site_config is not None else None
        return int(float(raw if raw not in (None, "") else DEFAULTS[key]))

    out = str(work_dir / f"place_{re.sub(r'[^A-Za-z0-9_-]', '_', key)}.png")
    if plate:
        palette = str(getattr(shot, "palette", None) or "").strip()
        base = _location_plate(ctx, scene) if palette else None
        if base and await _relight_plate(base, palette, output_path=out, ctx=ctx, site_config=site_config):
            ctx.places[key] = out
            return out
        if palette:
            from poindexter.services.screenplay_director import _with_palette

            plate = _with_palette(plate, palette, site_config, 1500)
        empty = est.model_copy(update={
            "characters": [], "speaker": None, "scene_id": None, "location_id": None,
            "establishing": False, "prompt": plate, "frame_url": None, "palette": None,
        })
        drawn = await _render_reference_still(
            empty, prompt=plate, output_path=out,
            width=_dim("video_reference_width"), height=_dim("video_reference_height"),
            ctx=ctx, work_dir=work_dir, site_config=site_config, http_client_factory=http_client_factory,
        )
        if drawn:
            # _render_reference_still has made sure nobody is in it: a plate
            # with someone in it would put them in every picture of the place.
            ctx.places[key] = out
        return out if drawn else None
    drawn = await _render_reference_still(
        est, prompt=est.prompt or "", output_path=out,
        width=_dim("video_reference_width"), height=_dim("video_reference_height"),
        ctx=ctx, work_dir=work_dir, site_config=site_config, http_client_factory=http_client_factory,
    )
    return ctx.places.get(key) if drawn else None


async def _reference_portraits(
    slugs: list[str], ctx: ReferenceContext, *, work_dir: Path,
    site_config: Any, http_client_factory: Any, sheets: bool = False,
) -> tuple[list[str], list[str]]:
    """Local reference paths + the names the prompt calls them, for the slugs that have one.

    ``sheets``: a character with a model sheet (``turnaround_url``) is drawn
    from one full-body view cut out of it (``model_sheets.crop_sheet_panel``;
    the whole sheet made the model draw the character more than once), so a
    wide shot shows the whole costume on-model; the prompt names it with
    ``video_reference_sheet_name_template``. A character redrawn for
    this piece (``cast_portraits``) keeps that portrait: its sheet is in
    another style. Talking close-ups face the viewer and keep the portrait.
    """
    from poindexter.services.persona_service import get_persona

    paths: list[str] = []
    names: list[str] = []
    for slug in slugs:
        persona = get_persona(site_config, slug)
        url = _portrait_url(persona, ctx) if persona is not None else ""
        if persona is None or not persona.enabled or not url:
            continue
        name = persona.display_name or slug
        sheet = str(getattr(persona, "turnaround_url", "") or "")
        if sheets and sheet and not ctx.portrait_urls.get(slug):
            key = f"{slug}#sheet"
            if key not in ctx.portraits:
                from poindexter.services.model_sheets import crop_sheet_panel, sheet_panel_settings

                whole = await _fetch_presenter_portrait(
                    sheet, work_dir / f"reference_{slug}_sheet.png", http_client_factory,
                )
                panel, panels = sheet_panel_settings(site_config)
                ctx.portraits[key] = (
                    crop_sheet_panel(str(whole), str(work_dir / f"reference_{slug}_view.png"),
                                     panel=panel, panels=panels)
                    if whole else None
                )
            if ctx.portraits[key]:
                paths.append(str(ctx.portraits[key]))
                names.append(_sheet_name(name, site_config))
                continue
        if slug not in ctx.portraits:
            ctx.portraits[slug] = await _fetch_presenter_portrait(
                url, work_dir / f"reference_{slug}.png", http_client_factory,
            )
        if ctx.portraits[slug]:
            paths.append(str(ctx.portraits[slug]))
            names.append(name)
    return paths, names


def _sheet_name(name: str, site_config: Any) -> str:
    from poindexter.services.settings_defaults import DEFAULTS

    raw = site_config.get("video_reference_sheet_name_template", None) if site_config is not None else None
    template = str(DEFAULTS["video_reference_sheet_name_template"] if raw in (None, "") else raw)
    return template.replace("{name}", name)


async def _render_reference_still(
    shot: Shot,
    *,
    prompt: str,
    output_path: str,
    width: int,
    height: int,
    ctx: ReferenceContext | None,
    work_dir: Path,
    site_config: Any,
    http_client_factory: Any,
    speakers: list[str] | None = None,
) -> bool:
    """Draw ``output_path`` with the cast's portraits as references.

    References are ``speakers`` when given (a talking frame), else the shot's
    characters, else the whole cast as style-only references. False means
    "not drawn": the caller falls back to its text path.
    """
    from poindexter.services import reference_frames as rf

    if getattr(shot, "frame_url", None) and await _approved_frame(
        shot, Path(output_path), http_client_factory, width=width, height=height,
    ):
        # The storyboard's picture of this shot: the video starts from it.
        return True
    if ctx is None or not rf.enabled(site_config):
        return False
    wanted = list(speakers or shot.characters or [])
    if not speakers:
        # A cast member the picture NAMES is in it, whether or not the
        # director listed them: without their portrait the edit model draws a
        # generic human in their place (2026-10-13: "talking to dex" drew a man).
        for slug in _cast_named_in(prompt, ctx.cast, site_config):
            if slug not in wanted:
                wanted.append(slug)
    style_only = not wanted
    # The same picture in the same pass is drawn once. A re-roll renders into
    # its own repair dir, so it still gets a fresh draw.
    import hashlib

    reuse_key = hashlib.sha256(
        "|".join([str(work_dir), prompt, *sorted(wanted)]).encode("utf-8"),
    ).hexdigest()
    earlier = ctx.drawn.get(reuse_key)
    if earlier and os.path.exists(earlier) and earlier != output_path:
        shutil.copyfile(earlier, output_path)
        return True
    paths, names = await _reference_portraits(
        (wanted or list(ctx.cast))[: rf.MAX_REFERENCES], ctx,
        work_dir=work_dir, site_config=site_config, http_client_factory=http_client_factory,
        # A still is drawn from the characters' model sheets. A talking frame
        # (speakers) uses the sheet when its setup says full_body
        # (story_talking_framings), which every default setup does; one that
        # does not keeps the front portrait.
        sheets=bool(wanted) and (not speakers or bool(getattr(shot, "frame_full_body", False))),
    )
    if not paths and wanted and not speakers:
        # Nobody the shot names can be drawn (no portrait): draw it in the
        # cast's style rather than leave the reference path, whose fallback is
        # a text-to-image still in another style.
        wanted, style_only = [], True
        paths, names = await _reference_portraits(
            list(ctx.cast)[: rf.MAX_REFERENCES], ctx,
            work_dir=work_dir, site_config=site_config, http_client_factory=http_client_factory,
        )
    if not paths:
        return False
    place = None
    if len(paths) < rf.MAX_REFERENCES:
        place = await _place_for(
            shot, ctx, work_dir=work_dir, site_config=site_config, http_client_factory=http_client_factory,
        )
    references = [*paths, place] if place else paths
    if not ctx.card_cleared:
        await _clear_image_gen_for_hero(site_config)
        ctx.card_cleared = True
    # A still with characters must show exactly them: the edit model invents
    # extra people (a19363a9's re-direct drew a stranger into a reaction
    # shot). A talking frame is checked by its own caller, so only stills here.
    check = bool(wanted) and speakers is None and getattr(ctx, "pool", None) is not None
    attempts = _talking_frame_attempts(site_config) if check else 1
    ok, why = False, ""
    for attempt in range(1, attempts + 1):
        ok, why = await rf.render_reference_frame(
            prompt=rf.compose_reference_prompt(
                prompt, names, style_only=style_only, site_config=site_config, place=place is not None,
            ),
            reference_paths=references, output_path=output_path, width=width, height=height,
            site_config=site_config,
        )
        if not ok or not check:
            break
        verdict = await _check_still_cast(output_path, wanted, ctx=ctx, site_config=site_config)
        if verdict.ok is not False:
            break
        logger.warning(
            "[SHOT_LIST] still for shot %d rejected on draw %d/%d: %s people for %d "
            "character(s), %s", shot.idx, attempt, attempts, verdict.people,
            len(wanted), verdict.reason,
        )
        # The last draw stands if none passes: a still from the cast's own
        # portraits with a flaw beats a text-path still in another style.
    if not ok:
        logger.warning(
            "[SHOT_LIST] shot %d reference still failed (%s) — falling back to the text path",
            shot.idx, why,
        )
    else:
        ctx.drawn[reuse_key] = output_path
        if not shot.characters and not speakers:
            # A picture of nobody (a place's plate, a scene's landscape) is
            # drawn with the cast's portraits as style references, and the
            # edit model can draw one of them in.
            await _empty_the_plate(output_path, f"shot {shot.idx}", ctx, site_config)
        scene = _plate_key(shot)
        if (getattr(shot, "establishing", False) and scene and scene not in ctx.places
                and not getattr(shot, "place_prompt", None)):
            ctx.places[scene] = output_path
    return ok


async def _check_still_cast(
    path: str, slugs: list[str], *, ctx: ReferenceContext, site_config: Any,
) -> Any:
    from poindexter.services.persona_service import get_persona
    from poindexter.services.video_renderers.shot_vision_qa import check_cast_frame

    def _pair(slug: str) -> tuple[str, str]:
        persona = get_persona(site_config, slug)
        if persona is None:
            return slug, ""
        return (persona.display_name or slug), (getattr(persona, "appearance", "") or "")

    return await check_cast_frame(
        frame_path=path, required=[_pair(s) for s in slugs],
        cast=[_pair(s) for s in ctx.cast], site_config=site_config, pool=ctx.pool,
    )


async def _render_one_shot(
    shot: Shot,
    *,
    prior_clip: str | None,
    work_dir: Path,
    image_gen_url: str,
    site_config: Any,
    http_client_factory: Any,
    pexels_key: str = "",
    orientation: str = "landscape",
    post_id: str = "",
    attempt: int = 0,
    narration_path: str | None = None,
    niche_slug: str | None = None,
    heartbeat_cb: Any = None,
    presenter_window: tuple[float, float] | None = None,
    reference_ctx: ReferenceContext | None = None,
    canvas: tuple[int, int] | None = None,
) -> ShotRenderResult:
    """Produce a clip file for one shot.

    ``canvas`` is the output frame, ``(width, height)``. Only a ``card`` shot
    reads it: its graphic is drawn at the frame's own size so the type is not
    resampled. ``None`` is derived from ``orientation``.

    ``narration_path`` / ``niche_slug`` / ``presenter_window`` feed the
    ``presenter`` branch only: a talking-head shot cuts its own window from
    the narration track — the fitted window when the caller planned one —
    and speaks it with the niche's persona.

    Returns a ``ShotRenderResult`` with ``clip_path`` set on success.
    Holdover shots reuse ``prior_clip`` (V1 simplification — a true
    cross-fade is a follow-up).

    ``attempt`` is the regen-round counter from ``_repair_pass`` (0 on the
    initial render). Only the ``pexels`` branch consumes it today (picks the
    next-ranked search result — see ``_render_pexels_image``); other sources
    already get natural diversity from a fresh random seed each call.
    """
    source = shot.source

    if source == "holdover":
        if not prior_clip:
            return ShotRenderResult(
                idx=shot.idx,
                source=source,
                success=False,
                error="holdover shot at idx=0 has no prior clip to carry",
            )
        return ShotRenderResult(
            idx=shot.idx,
            source=source,
            success=True,
            clip_path=prior_clip,
            duration_s=shot.duration_s,
        )

    if source == "pexels":
        # Human / real-world subjects route here on purpose (the director's
        # HUMAN-SUBJECT POLICY) — AI faces/hands are the strongest "AI slop"
        # tell, so we fetch REAL Pexels footage instead of image-gen-generating
        # a person. On any Pexels miss we hold over the prior clip rather than
        # image-gen-faking the subject (#media-render-fixes: the short video shipped
        # a six-fingered AI human because this branch used to image-gen the query).
        query = (shot.query or shot.prompt or "").strip()
        if not query:
            return ShotRenderResult(
                idx=shot.idx,
                source=source,
                success=False,
                error="pexels shot missing query and prompt",
            )

        # Try a real VIDEO clip first — genuine motion beats a static hold,
        # and the director prompt already tells the LLM "pexels" IS real
        # footage/video (see _render_pexels_video's docstring). Gated by
        # video_pexels_video_enabled (default true) so an operator can drop
        # straight to the photo path without a code change if needed.
        video_enabled = True
        if site_config is not None:
            video_enabled = str(
                site_config.get("video_pexels_video_enabled", "true") or "true",
            ).strip().lower() in ("true", "1", "yes")
        if video_enabled:
            video_clip_path = str(work_dir / f"shot_{shot.idx:02d}_pexels.mp4")
            video_ok = await _render_pexels_video(
                query=query,
                output_path=video_clip_path,
                api_key=pexels_key,
                orientation=orientation,
                http_client_factory=http_client_factory,
                candidate_index=attempt,
            )
            if video_ok:
                return ShotRenderResult(
                    idx=shot.idx,
                    source=source,
                    success=True,
                    clip_path=video_clip_path,
                    duration_s=shot.duration_s,
                )

        # No video match (or the download failed) — fall back to a real
        # STILL PHOTO, same as before this fix.
        clip_path = str(work_dir / f"shot_{shot.idx:02d}.jpg")
        ok = await _render_pexels_image(
            query=query,
            output_path=clip_path,
            api_key=pexels_key,
            orientation=orientation,
            http_client_factory=http_client_factory,
            candidate_index=attempt,
        )
        if ok:
            return ShotRenderResult(
                idx=shot.idx,
                source=source,
                success=True,
                clip_path=clip_path,
                duration_s=shot.duration_s,
            )
        # Total Pexels miss — no video AND no photo (no key / no result /
        # download fail on both) — NEVER image-gen a human. Hold over the
        # prior clip if we have one; otherwise this shot drops out and the
        # rest of the video still renders.
        if prior_clip:
            logger.info(
                "[SHOT_LIST] pexels miss at idx=%d — holding over prior clip "
                "(no image-gen human fallback)", shot.idx,
            )
            return ShotRenderResult(
                idx=shot.idx,
                source=source,
                success=True,
                clip_path=prior_clip,
                duration_s=shot.duration_s,
            )
        return ShotRenderResult(
            idx=shot.idx,
            source=source,
            success=False,
            error="pexels miss at idx=0 with no prior clip to hold over",
        )

    if source == "cli_demo":
        clip_path, clip_dur, error = await _resolve_demo_clip(shot, site_config)
        if error:
            # Missing / unbaked clip is NOT fatal — fall through to the
            # backfill ladder (pexels substitute, then branded card) exactly
            # like any other failed source. A shot list frozen weeks ago can
            # legitimately name a demo that has since been retired.
            # Distinct kind from the ladder's own ``shot_fallback``: that one
            # says "a slot got filled", this one says WHICH demo is unbaked or
            # retired, which is the actionable half. The ladder still emits its
            # finding when it fills the slot — the two are complementary, not
            # duplicates.
            emit_finding(
                source="shot_list_renderer",
                kind="demo_clip_missing",
                title=f"demo clip {shot.demo_id!r} unavailable for shot {shot.idx}",
                body=(
                    f"{error}. The shot falls through to the fallback ladder so "
                    f"the timeline stays whole. Repeated hits mean the bake job "
                    f"is failing or the shot list names a retired demo."
                ),
                severity="warn",
                dedup_key=f"demo_clip_missing:{shot.demo_id}",
                extra={"shot_idx": shot.idx, "demo_id": shot.demo_id},
            )
            return ShotRenderResult(
                idx=shot.idx, source=source, success=False, error=error,
            )
        # Clamp to what the clip actually contains. The compositor
        # ``-stream_loop``s any non-still shorter than its scene duration, and
        # a looped terminal recording re-types the command mid-shot — visibly
        # broken in a way a looped abstract clip is not. ``shot_durs`` in
        # ``render_shot_list`` reads THIS value, so clamping here is what
        # reaches the scene plan.
        duration = min(float(shot.duration_s), clip_dur) if clip_dur > 0 else float(shot.duration_s)
        if clip_dur and duration < shot.duration_s:
            logger.info(
                "[SHOT_LIST] cli_demo idx=%d demo_id=%s: director asked %.1fs, "
                "clip is %.1fs — trimming the shot rather than looping it",
                shot.idx, shot.demo_id, shot.duration_s, clip_dur,
            )
        return ShotRenderResult(
            idx=shot.idx, source=source, success=True,
            clip_path=clip_path, duration_s=duration,
        )

    if source == "card":
        card = await _render_card_shot(
            shot, work_dir=work_dir, site_config=site_config,
            http_client_factory=http_client_factory, orientation=orientation, canvas=canvas,
        )
        if card is not None:
            return card
        # A photo card whose picture could not be had, with a prompt to draw
        # instead: the same slot as an illustrated still.
        source = "image_kenburns"

    if source in ("image_gen", "image_kenburns", "keyframes"):
        image_gen_prompt = shot.prompt if shot.prompt else (shot.query or "")
        if not image_gen_prompt:
            return ShotRenderResult(
                idx=shot.idx,
                source=source,
                success=False,
                error=f"{source} shot missing prompt and query",
            )
        clip_path = str(work_dir / f"shot_{shot.idx:02d}.png")
        _render_default = default_int("image_render_timeout_seconds")
        render_timeout = (
            site_config.get_int("image_render_timeout_seconds", _render_default)
            if site_config is not None else _render_default
        )
        ok = await _render_reference_still(
            shot, prompt=image_gen_prompt, output_path=clip_path,
            width=site_config.get_int("video_reference_width", default_int("video_reference_width"))
            if site_config is not None else default_int("video_reference_width"),
            height=site_config.get_int("video_reference_height", default_int("video_reference_height"))
            if site_config is not None else default_int("video_reference_height"),
            ctx=reference_ctx, work_dir=work_dir, site_config=site_config,
            http_client_factory=http_client_factory,
        ) or (not _no_fallbacks(reference_ctx, site_config) and await _render_image_gen_image(
            prompt=image_gen_prompt,
            output_path=clip_path,
            image_gen_url=image_gen_url,
            http_client_factory=http_client_factory,
            render_timeout=render_timeout,
        ))
        if not ok:
            return ShotRenderResult(
                idx=shot.idx,
                source=source,
                success=False,
                error="image-gen render returned no image",
            )
        if source == "keyframes":
            return await _render_keyframes(
                shot, before=clip_path, work_dir=work_dir, site_config=site_config,
                http_client_factory=http_client_factory,
            )
        return ShotRenderResult(
            idx=shot.idx,
            source=source,
            success=True,
            clip_path=clip_path,
            duration_s=shot.duration_s,
        )

    if source == _PRESENTER_SOURCE:
        return await _render_presenter_clip(
            shot,
            work_dir=work_dir,
            site_config=site_config,
            http_client_factory=http_client_factory,
            orientation=orientation,
            post_id=post_id,
            narration_path=narration_path,
            niche_slug=niche_slug,
            heartbeat_cb=heartbeat_cb,
            narration_window=presenter_window,
            reference_ctx=reference_ctx,
        )
    if source in ("generative", "wan21"):
        still_result = await _render_hero_still(
            shot,
            work_dir=work_dir,
            image_gen_url=image_gen_url,
            site_config=site_config,
            http_client_factory=http_client_factory,
            orientation=orientation,
            reference_ctx=reference_ctx,
        )
        if not still_result.success or not still_result.clip_path:
            return still_result
        return await _animate_hero(
            shot,
            still_path=still_result.clip_path,
            site_config=site_config,
            orientation=orientation,
            post_id=post_id,
            # The repair pass re-rolls a hero through here, and a ComfyUI
            # render runs minutes: without the heartbeat the task reads as
            # stalled for the whole re-roll.
            heartbeat_cb=heartbeat_cb,
        )

    return ShotRenderResult(
        idx=shot.idx,
        source=source,
        success=False,
        error=f"unknown source {source!r}",
    )


def _canvas_for(orientation: str, canvas: tuple[int, int] | None) -> tuple[int, int]:
    if canvas and canvas[0] > 0 and canvas[1] > 0:
        return int(canvas[0]), int(canvas[1])
    return (1080, 1920) if orientation == "portrait" else (1920, 1080)


async def _render_card_shot(
    shot: Shot,
    *,
    work_dir: Path,
    site_config: Any,
    http_client_factory: Any,
    orientation: str,
    canvas: tuple[int, int] | None,
) -> ShotRenderResult | None:
    """Draw a ``card`` shot's graphic (``services/short_graphics.py``).

    A failed result sends the slot down the fallback ladder like any other
    source. ``None`` is returned in one case only: a ``photo`` card whose
    picture could not be had while the shot carries a ``prompt``, so the
    caller draws that prompt as a still instead.
    """
    from poindexter.services import short_graphics as sg

    def _failed(error: str) -> ShotRenderResult:
        return ShotRenderResult(idx=shot.idx, source="card", success=False, error=error)

    try:
        spec = sg.clean_spec(shot.card)
    except sg.GraphicSpecError as exc:
        return _failed(f"card spec refused: {exc}")
    if spec["kind"] == "photo":
        source_image = spec["image_path"] or spec["image_url"]
        ext = os.path.splitext(source_image.split("?", 1)[0])[1].lower()
        local = await _fetch_presenter_portrait(
            source_image,
            work_dir / f"shot_{shot.idx:02d}_photo{ext if ext in ('.jpg', '.jpeg', '.png', '.webp') else '.jpg'}",
            http_client_factory,
        )
        if not local:
            if shot.prompt:
                logger.info(
                    "[SHOT_LIST] shot %d: photo card's picture could not be had; drawing its prompt",
                    shot.idx,
                )
                return None
            return _failed("photo card's picture could not be had")
        spec = {**spec, "image_path": local}
    width, height = _canvas_for(orientation, canvas)
    out = str(work_dir / f"shot_{shot.idx:02d}_card.png")
    drawn = await sg.render_graphics(
        [sg.GraphicJob(spec, out)], width=width, height=height, style=sg.style_from_settings(site_config),
    )
    if not drawn[0]:
        return _failed(f"{spec['kind']} card was not drawn")
    return ShotRenderResult(
        idx=shot.idx, source="card", success=True, clip_path=out, duration_s=shot.duration_s,
    )


def _is_locked_off(shot: Any) -> bool:
    """A card of type and bars holds still: a drift across a number reads as a
    mistake. A photo card keeps a slow push, into its centre (see
    ``_scenes_for_plan``): a drift toward a corner slid the card's header off
    the top of the frame."""
    if getattr(shot, "source", "") != "card":
        return False
    return str((getattr(shot, "card", None) or {}).get("kind") or "") != "photo"


async def _align_shots_to_lines(
    shots: list[Shot],
    *,
    audio_path: str | None,
    caption_path: str | None,
    site_config: Any,
    endcard_cta_text: str,
    narration_fit_hold_s: float | None,
) -> list[Shot]:
    """Cut a format shot list on the voice (``format_shots.align_to_lines``).

    Applies only when every shot carries its ``line`` and the narration has a
    caption track. The shots come back with the offsets and durations at which
    each line is really spoken, tiling the same window the assembly fits to,
    so that fit then has nothing to move. Anything missing keeps the plan.
    """
    from poindexter.services.video_renderers import format_shots

    if not shots or not audio_path or any(not (s.line or "").strip() for s in shots):
        return shots
    cues = _read_caption_cues(caption_path)
    narration_dur = await _probe_duration_s(audio_path)
    if not cues or not narration_dur:
        return shots
    content_end, _hold, _plan = _endcard_fit_target(
        narration_dur, site_config=site_config, caption_path=caption_path,
        endcard_cta_text=endcard_cta_text, narration_fit_hold_s=narration_fit_hold_s,
    )
    windows = format_shots.align_to_lines([s.line or "" for s in shots], cues, content_end)
    if windows is None:
        logger.info("[SHOT_LIST] format lines could not be placed on the narration; keeping planned durations")
        return shots
    def _seconds(key: str) -> float:
        try:
            raw = DEFAULTS[key] if site_config is None else site_config.get(key, DEFAULTS[key])
            return max(0.0, float(raw))
        except (TypeError, ValueError):
            return float(DEFAULTS[key])

    lingered = format_shots.linger_windows(
        windows, [_is_locked_off(s) for s in shots],
        _seconds("short_graphics_card_linger_seconds"),
        _seconds("short_graphics_card_linger_min_next_seconds"),
    )
    if lingered != windows:
        logger.info(
            "[SHOT_LIST] cards hold into the next line: %s",
            ", ".join(
                f"shot {s.idx} +{new[1] - old[1]:.1f}s"
                for s, old, new in zip(shots, windows, lingered, strict=True) if new[1] > old[1]
            ),
        )
        windows = lingered
    budget = _presenter_window_budget_s(site_config)
    if budget:
        fitted = format_shots.cap_windows(
            windows, [s.source == _PRESENTER_SOURCE for s in shots], budget,
        )
        late = [
            f"shot {s.idx} by {new[0] - old[0]:.2f}s"
            for s, old, new in zip(shots, windows, fitted, strict=True) if new[0] > old[0]
        ]
        if late:
            logger.info(
                "[SHOT_LIST] presenter line longer than one clip (%.2fs): %s comes in late, "
                "the shot before holds", budget, ", ".join(late),
            )
        windows = fitted
    logger.info(
        "[SHOT_LIST] %d shots cut on their lines: %s", len(shots),
        ", ".join(f"{start:.1f}+{dur:.1f}" for start, dur in windows),
    )
    return [
        s.model_copy(update={"narration_offset_s": start, "duration_s": dur})
        for s, (start, dur) in zip(shots, windows, strict=True)
    ]


async def _timed_overlays(
    shots: list[Shot],
    scene_plan: list[tuple[int, float]],
    rendered: list[ShotRenderResult],
    *,
    caption_path: str | None,
    work_dir: Path,
    site_config: Any,
    width: int,
    height: int,
) -> list[Any]:
    """The cut's overlays as ``CompositionOverlay`` rows, drawn and timed.

    Each shot's ``overlays`` are placed in its window of the fitted plan
    (``format_shots.schedule_overlays``) and drawn at the frame's size. One
    that cannot be drawn is left out; the cut is never held up for a label.
    """
    from poindexter.plugins.media_compositor import CompositionOverlay
    from poindexter.services import short_graphics as sg
    from poindexter.services.video_renderers import format_shots

    by_idx = {s.idx: s for s in shots}
    windows = format_shots.shot_windows(scene_plan, [r.idx for r in rendered])
    planned = []
    for idx, (start, duration) in windows.items():
        specs = []
        for raw in getattr(by_idx.get(idx), "overlays", None) or []:
            try:
                specs.append(sg.clean_spec(raw))
            except sg.GraphicSpecError as exc:
                logger.warning("[SHOT_LIST] shot %d: overlay left out: %s", idx, exc)
        if specs:
            planned.append((specs, start, duration))
    if not planned:
        return []

    def _num(key: str) -> float:
        try:
            raw = DEFAULTS[key] if site_config is None else site_config.get(key, DEFAULTS[key])
            return max(0.0, float(raw))
        except (TypeError, ValueError):
            return float(DEFAULTS[key])

    timed = format_shots.schedule_overlays(
        planned, _read_caption_cues(caption_path),
        lead_out_s=_num("short_graphics_overlay_lead_out_seconds"),
    )
    jobs = [sg.GraphicJob(t.spec, str(work_dir / f"overlay_{i:02d}.png")) for i, t in enumerate(timed)]
    drawn = await sg.render_graphics(
        jobs, width=width, height=height, style=sg.style_from_settings(site_config),
    )
    fade = _num("short_graphics_overlay_fade_seconds")
    out = [
        CompositionOverlay(path=job.output_path, start_s=t.start_s, end_s=t.end_s, fade_s=fade)
        for job, t, ok in zip(jobs, timed, drawn, strict=True) if ok
    ]
    if len(out) < len(timed):
        logger.warning("[SHOT_LIST] %d of %d overlay(s) were not drawn", len(timed) - len(out), len(timed))
    return out


def _is_cast_shot(shot: Shot) -> bool:
    """A presenter shot that names its ``speaker`` (a screenplay line,
    poindexter#1135). The niche-presenter rules — the per-video cap, the
    one-seamless-take tidy, and the niche's presenter availability — are
    conventions of the blog explainer format. A dialogue is back-to-back
    talking shots by design, so cast shots are exempt from all three and
    resolve their own persona at render time."""
    return shot.source == _PRESENTER_SOURCE and bool(getattr(shot, "speaker", None))


def _cap_presenter_shots(
    shots: list[Shot], max_presenter: int, *, available: bool,
) -> list[Shot]:
    """Keep at most ``max_presenter`` presenter shots (none at all when no
    enabled persona with a portrait resolves); the rest become
    ``image_kenburns`` carrying the shot's delivery note or intent as the
    prompt — the same downgrade the hero cap applies. A negative cap keeps
    every presenter shot. Order and other shots are preserved. Cast shots
    (``_is_cast_shot``) are neither counted nor downgraded."""
    out: list[Shot] = []
    seen = 0
    for s in shots:
        if s.source == _PRESENTER_SOURCE and not _is_cast_shot(s):
            seen += 1
            over = max_presenter >= 0 and seen > max_presenter
            if not available or over:
                out.append(s.model_copy(update={
                    "source": "image_kenburns",
                    "prompt": (s.prompt or s.intent or "a presenter addressing the viewer"),
                }))
                continue
        out.append(s)
    return out


def _tidy_presenter_sequence(shots: list[Shot], policy: Any) -> list[Shot]:
    """Apply ``media_subject_policy.tidy_presenter_sequence`` to rendered shots.

    ``closing`` follows the niche's format (the closing beat exists only when
    all three beats fit the presenter budget). Returns the shots unchanged when
    nothing needed tidying, so a clean list is never re-validated.
    """
    from poindexter.services.media_subject_policy import (
        PRESENTER_BEATS,
        presenter_beat_count,
        tidy_presenter_sequence,
        video_style_prefix,
    )

    if sum(1 for s in shots if s.source == _PRESENTER_SOURCE) < 2:
        return shots
    if any(_is_cast_shot(s) for s in shots):
        # A screenplay's talking shots are the dialogue; "no two back to back"
        # would cut the conversation apart.
        return shots
    dicts = [s.model_dump() for s in shots]
    notes = tidy_presenter_sequence(
        dicts,
        closing=presenter_beat_count(policy) >= len(PRESENTER_BEATS),
        style_prefix=video_style_prefix(policy),
        renumber=False,
    )
    if not notes:
        return shots
    for note in notes:
        logger.info("[SHOT_LIST] presenter sequence: %s", note)
    return [Shot.model_validate(d) for d in dicts]


# The interpolated presenter clip comes out a frame or two short of
# ``length / fps`` (77 frames @ 16 fps → 143 frames @ 30 fps = 4.767 s, not
# 4.8125), so the window a single chunk can cover keeps a margin.
_PRESENTER_WINDOW_MARGIN_S = 0.15


def _presenter_window_budget_s(site_config: Any) -> float | None:
    """Longest fitted window one presenter shot may speak; None = uncapped.

    ``video_presenter_max_chunks_per_shot`` S2V chunks of
    ``video_comfyui_s2v_length_frames / video_comfyui_fps`` seconds, less a
    margin. Every chunk seam jumps — the next chunk does not continue the
    previous chunk's pose, so the face lurches and the lips miss for about a
    second (12 of 12 seams measured on raw clips, 2026-10-05) — so the default
    of 1 keeps every presenter clip a single seamless chunk.
    """
    def _num(key: str, default: float) -> float:
        if site_config is None:
            return default
        try:
            return float(site_config.get(key, default))
        except (TypeError, ValueError):
            return default

    chunks = int(_num("video_presenter_max_chunks_per_shot", 1))
    if chunks <= 0:
        return None
    length = _num("video_comfyui_s2v_length_frames", 77)
    fps = _num("video_comfyui_fps", 16)
    if length <= 0 or fps <= 0:
        return None
    return max(1.0, chunks * length / fps - _PRESENTER_WINDOW_MARGIN_S)


def presenter_window_budget_s(site_config: Any) -> float | None:
    """Public read of the longest seamless talking shot (one S2V chunk by
    default). The screenplay director plans talking shots to fit it, so the
    renderer never has to move a cast shot's overflow onto a neighbour."""
    return _presenter_window_budget_s(site_config)


def _presenter_overflow_donor(position: int, sources: list[str]) -> int | None:
    """The neighbour that plays a presenter shot's overflow, or None.

    The opening and middle beats keep the START of their passage and the
    following shot plays the rest — the face introduces the thought, the
    b-roll carries it. The closing beat keeps the END, so the preceding shot
    takes the start and the sign-off stays on the face. Never another
    presenter shot: that would only move the seam.
    """
    last = len(sources) - 1
    order = [position - 1] if position == last else [position + 1, position - 1]
    for i in order:
        if 0 <= i <= last and sources[i] != _PRESENTER_SOURCE:
            return i
    return None


def _rebalance_presenter_slot(
    position: int,
    donor: int,
    shot_durations: list[float],
    budget_s: float,
    window_for: Any,
    *,
    max_rounds: int = 6,
) -> tuple[list[float], tuple[float, float], float]:
    """Move planned seconds from the presenter at ``position`` to ``donor``
    until its fitted window fits ``budget_s``.

    ``window_for(durations)`` returns the fitted ``(offset_s, duration_s)`` of
    ``position`` — the same narration fit the assembly runs, which is not
    strictly proportional (shots are clamped), hence the few rounds. The
    planned total never changes, so every other shot keeps its place on the
    timeline. Returns ``(durations, window, moved_s)``; pure, so testable.
    """
    durs = [float(d) for d in shot_durations]
    window = window_for(durs)
    moved = 0.0
    for _ in range(max_rounds):
        if window[1] <= budget_s + 1e-6 or durs[position] <= 0.5:
            break
        planned = durs[position]
        target = max(0.5, planned * budget_s / window[1] * 0.98)
        step = planned - target
        durs[position] = target
        durs[donor] += step
        moved += step
        window = window_for(durs)
    return durs, window, moved


def _fit_presenter_to_chunk_budget(
    position: int,
    states: list[Any],
    window_for: Any,
    site_config: Any,
) -> tuple[float, float]:
    """The fitted window the presenter at ``position`` will speak, kept within
    one seamless S2V chunk (:func:`_presenter_window_budget_s`).

    When the fit gives the shot more than the budget, the overflow moves to a
    b-roll neighbour (:func:`_presenter_overflow_donor`). Both the
    neighbour's plan and its rendered result carry the moved seconds, so the
    assembly — and any repair re-render, which reports the plan — lays out
    the same timeline this window was cut from. ``states`` is the render
    pass's ``_ShotState`` list, mutated in place; ``window_for(durations)`` is
    the narration fit for ``position``.
    """
    shot_durs = [
        float(st.result.duration_s)
        if st.result.success and st.result.clip_path and st.result.duration_s
        else float(st.shot.duration_s)
        for st in states
    ]
    window = window_for(shot_durs)
    budget = _presenter_window_budget_s(site_config)
    if budget is None or window[1] <= budget + 1e-6:
        return window
    shot = states[position].shot
    donor = _presenter_overflow_donor(position, [st.shot.source for st in states])
    if donor is None:
        logger.warning(
            "[SHOT_LIST] presenter shot %d speaks %.1fs (> %.1fs, one S2V chunk) "
            "with no b-roll neighbour to take the overflow — it renders "
            "multi-chunk, with a seam",
            shot.idx, window[1], budget,
        )
        return window
    new_durs, new_window, moved = _rebalance_presenter_slot(
        position, donor, shot_durs, budget, window_for,
    )
    if moved <= 0:
        return window
    pstate, dstate = states[position], states[donor]
    pstate.shot = pstate.shot.model_copy(
        update={"duration_s": round(new_durs[position], 3)},
    )
    dstate.shot = dstate.shot.model_copy(
        update={"duration_s": round(float(dstate.shot.duration_s) + moved, 3)},
    )
    if dstate.result.success and dstate.result.duration_s:
        dstate.result.duration_s = round(float(dstate.result.duration_s) + moved, 3)
    logger.info(
        "[SHOT_LIST] presenter shot %d: fitted window %.1fs > %.1fs (one S2V chunk) "
        "— %.1fs of plan moved to shot %d, so the face speaks %.1f+%.1fs in one "
        "seamless chunk",
        shot.idx, window[1], budget, moved, dstate.shot.idx,
        new_window[0], new_window[1],
    )
    return new_window


def _compose_presenter_prompt(shot: Shot, persona: Any, site_config: Any) -> str:
    """S2V render prompt: the DB template with the persona's name, then (a cast
    shot) the persona's looks (``video_cast_appearance_template``), then the
    persona's own suffix, then the shot's delivery note.

    A cast shot (a screenplay line) uses ``video_cast_render_prompt`` instead:
    the blog presenter template asks for a still, gesture-free studio read,
    which is the opposite of an animated character acting a line."""
    template = (
        "{display_name} speaks directly to the camera in a studio, calm and "
        "composed, nearly still, minimal head movement, relaxed shoulders, no hand "
        "gestures, natural blinking, lips synchronized with the speech, "
        "locked-off camera, soft key light, sharp focus"
    )
    template_key = "video_presenter_render_prompt"
    if _is_cast_shot(shot):
        template = DEFAULTS["video_cast_render_prompt"]
        template_key = "video_cast_render_prompt"
    if site_config is not None:
        try:
            template = str(site_config.get(template_key, "") or "").strip() or template
        except Exception:  # noqa: BLE001  # silent-ok: settings read must not
            # decide a render's fate; the code template stands.
            pass
    name = getattr(persona, "display_name", "") or getattr(persona, "slug", "") or "The presenter"
    parts = [template.replace("{display_name}", name)]
    appearance = (getattr(persona, "appearance", "") or "").strip()
    if _is_cast_shot(shot) and appearance:
        # Named, the character keeps their look: without it the model gave a
        # robot mouse's lens eyes pupils that came and went (2026-10-14).
        look = DEFAULTS["video_cast_appearance_template"]
        if site_config is not None:
            try:
                look = str(site_config.get("video_cast_appearance_template", look) or "").strip()
            except Exception:  # noqa: BLE001  # silent-ok: a settings read must not
                pass           # decide a render's fate; the default stands.
        if look:
            parts.append(look.replace("{display_name}", name).replace("{appearance}", appearance))
    suffix = (getattr(persona, "render_prompt_suffix", "") or "").strip()
    if suffix:
        parts.append(suffix)
    note = (shot.prompt or "").strip()
    if note:
        parts.append(note)
    return ". ".join(p.rstrip(".") for p in parts) + "."


def _presenter_negative_prompt(site_config: Any, *, cast: bool = False) -> dict[str, str]:
    """``{"negative_prompt": …}`` for the S2V render, or ``{}`` to inherit the
    shared Wan negative.

    The shared negative (``video_comfyui_negative_prompt``) is tuned for hero
    i2v clips and penalises stillness (静态 / 静止 / 静止不动的画面) — the right
    pressure for an illustration that should move, the wrong one for a
    person talking to camera, whom it pushes into head-bobbing and
    exaggerated expressions (operator feedback 2026-09-17). The presenter
    reads its own negative from ``video_presenter_negative_prompt``.

    A cast shot (``cast=True``) is an animated character acting a line, where
    expression and gesture are wanted, so it reads ``video_cast_negative_prompt``
    — quality terms only — and an empty one inherits the shared Wan negative.
    """
    if site_config is None:
        return {}
    key = "video_cast_negative_prompt" if cast else "video_presenter_negative_prompt"
    try:
        text = str(site_config.get(key, "") or "").strip()
    except Exception:  # noqa: BLE001
        # silent-ok: a settings read must not decide a render's fate; the
        # provider's shared negative applies.
        return {}
    return {"negative_prompt": text} if text else {}


async def draw_keyframe_after(
    shot: Shot, *, before: str, output_path: str, site_config: Any, http_client_factory: Any = None,
) -> bool:
    """A keyframes shot's second drawing at ``output_path``: the approved one, else an edit of ``before``.

    The edit is ``story_keyframe_after_template`` with the shot's
    ``after_prompt`` as ``{change}``, drawn with ``before`` as the only
    reference, so it is the same picture with one thing changed.
    """
    from PIL import Image

    from poindexter.services import reference_frames as rf

    with Image.open(before) as img:
        width, height = img.size
    if getattr(shot, "after_url", None):
        got = await _approved_frame(
            shot.model_copy(update={"frame_url": shot.after_url}), Path(output_path), http_client_factory,
            width=width, height=height,
        )
        if got:
            return True
    template = str(
        (site_config.get("story_keyframe_after_template", None) if site_config is not None else None)
        or DEFAULTS["story_keyframe_after_template"]
    )
    ok, why = await rf.render_reference_frame(
        prompt=template.replace("{change}", str(shot.after_prompt or "").strip().rstrip(".")),
        reference_paths=[before], output_path=output_path, width=width, height=height, site_config=site_config,
    )
    if not ok:
        logger.warning("[SHOT_LIST] shot %d: the second drawing failed (%s)", shot.idx, why)
    return bool(ok)


def keyframe_schedule(transition: str, duration: float, fps: int) -> list[float]:
    """How much of the second drawing each frame shows (0 = the first, 1 = the second).

    dissolve: held, a blend across the middle half, held. toggle: held, then
    switching every ~0.22 s (a twitch, a laugh, a flicker). cut: the first
    drawing until just before the middle, then the second.
    """
    n = max(1, int(round(duration * fps)))
    out = []
    for k in range(n):
        f = k / max(1, n - 1)
        if transition == "dissolve":
            out.append(max(0.0, min(1.0, (f - 0.25) / 0.5)))
        elif transition == "toggle":
            out.append(0.0 if f < 0.2 else float(int((k / fps) / 0.22) % 2))
        else:
            out.append(0.0 if f < 0.45 else 1.0)
    return out


def _write_keyframes_clip(before: str, after: str, transition: str, duration: float, out: str, fps: int) -> bool:
    """Both drawings, a slow push across the shot, joined by the transition; written as an MP4."""
    import subprocess

    from PIL import Image

    with Image.open(before) as a_img, Image.open(after) as b_img:
        a = a_img.convert("RGB")
        b = b_img.convert("RGB").resize(a.size, Image.Resampling.LANCZOS)
    w, h = a.size
    w, h = w - w % 2, h - h % 2
    a, b = a.crop((0, 0, w, h)), b.crop((0, 0, w, h))
    proc = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps),
         "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", out],
        stdin=subprocess.PIPE,
    )
    schedule = keyframe_schedule(transition, duration, fps)
    assert proc.stdin is not None
    try:
        for k, mix in enumerate(schedule):
            frame = a if mix <= 0 else b if mix >= 1 else Image.blend(a, b, mix)
            z = 1.0 + 0.05 * k / max(1, len(schedule) - 1)
            cw, ch = int(w / z), int(h / z)
            left, top = (w - cw) // 2, (h - ch) // 2
            frame = frame.crop((left, top, left + cw, top + ch)).resize((w, h), Image.Resampling.BILINEAR)
            proc.stdin.write(frame.tobytes())
    finally:
        proc.stdin.close()
        proc.wait()
    return proc.returncode == 0 and os.path.exists(out)


async def _render_keyframes(
    shot: Shot, *, before: str, work_dir: Path, site_config: Any, http_client_factory: Any,
) -> ShotRenderResult:
    """A keyframes shot: its first drawing, its second, and the clip that joins them.

    No frame between the drawings is generated. When the second drawing
    cannot be had, the shot is the first one held, as a still.
    """
    import asyncio

    after = str(work_dir / f"shot_{shot.idx:02d}_after.png")
    if not await draw_keyframe_after(
        shot, before=before, output_path=after, site_config=site_config, http_client_factory=http_client_factory,
    ):
        return ShotRenderResult(idx=shot.idx, source="keyframes", success=True, clip_path=before,
                                duration_s=shot.duration_s, still_path=before)
    clip = str(work_dir / f"shot_{shot.idx:02d}.mp4")
    ok = await asyncio.to_thread(
        _write_keyframes_clip, before, after, str(shot.transition or "dissolve"), float(shot.duration_s), clip, 30,
    )
    if not ok:
        return ShotRenderResult(idx=shot.idx, source="keyframes", success=True, clip_path=before,
                                duration_s=shot.duration_s, still_path=before)
    return ShotRenderResult(idx=shot.idx, source="keyframes", success=True, clip_path=clip,
                            duration_s=shot.duration_s, still_path=before)


async def _approved_frame(
    shot: Shot, dest: Path, http_client_factory: Any, *, width: int, height: int,
) -> str | None:
    """The shot's approved first frame (``frame_url``) at ``width x height``, or ``None``.

    A storyboard's picture of the shot: the render starts from it instead of
    drawing the shot again, so the cartoon keeps the pictures and backgrounds
    the operator approved (2026-10-14). Cropped to fill the frame, never
    stretched. ``None`` (and the shot is drawn as before) when it cannot be had.
    """
    url = str(getattr(shot, "frame_url", "") or "")
    if not url:
        return None
    raw = await _fetch_presenter_portrait(url, dest.with_name(f"{dest.stem}_src"), http_client_factory)
    if not raw:
        logger.warning("[SHOT_LIST] shot %d: approved frame %s could not be fetched; drawing it", shot.idx, url)
        return None
    try:
        from PIL import Image, ImageOps

        with Image.open(raw) as img:
            ImageOps.fit(img.convert("RGB"), (int(width), int(height)), method=Image.Resampling.LANCZOS).save(dest)
    except Exception as exc:  # noqa: BLE001 — an unreadable frame is drawn instead
        logger.warning("[SHOT_LIST] shot %d: approved frame unreadable (%s); drawing it", shot.idx, exc)
        return None
    return str(dest)


async def _fetch_presenter_portrait(
    url: str, dest: Path, http_client_factory: Any,
) -> str | None:
    """Materialise the persona portrait next to the render (a local path is
    copied, an http(s) URL is downloaded). ``None`` when it cannot be had."""
    try:
        if url.startswith("file://"):
            url = url[len("file://"):]
        if not url.lower().startswith(("http://", "https://")):
            if os.path.exists(url):
                shutil.copyfile(url, dest)
                return str(dest)
            return None
        factory = http_client_factory or httpx.AsyncClient
        async with factory(timeout=httpx.Timeout(30.0, connect=5.0)) as client:
            resp = await client.get(url)
        if resp.status_code != 200 or not resp.content:
            logger.warning(
                "[SHOT_LIST] presenter portrait fetch failed: HTTP %s for %s",
                getattr(resp, "status_code", "?"), url,
            )
            return None
        dest.write_bytes(resp.content)
        return str(dest)
    except Exception as exc:  # noqa: BLE001 — reported by the caller as a fallback finding
        logger.warning("[SHOT_LIST] presenter portrait fetch raised for %s: %s", url, describe_exception(exc))
        return None


async def _cut_narration_window(
    narration_path: str, dest: str, *, offset_s: float, duration_s: float,
) -> bool:
    """Cut ``[offset, offset+duration]`` of the narration to a mono 16 kHz WAV
    (what the S2V audio encoder expects)."""
    try:
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-loglevel", "error", "-y",
            "-ss", f"{max(0.0, offset_s):.3f}", "-t", f"{max(0.1, duration_s):.3f}",
            "-i", narration_path, "-ac", "1", "-ar", "16000", dest,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
        )
        await proc.communicate()
    except Exception as exc:  # noqa: BLE001 — reported by the caller as a fallback finding
        logger.warning("[SHOT_LIST] narration window cut raised: %s", describe_exception(exc))
        return False
    return proc.returncode == 0 and os.path.exists(dest) and os.path.getsize(dest) > 0


@dataclass(frozen=True)
class _HandsPolicy:
    enabled: bool
    max_skin_pct: float
    crop_max: float
    redraws: int


def _hands_policy(site_config: Any) -> _HandsPolicy:
    def _raw(key: str) -> str:
        try:
            value = DEFAULTS[key] if site_config is None else site_config.get(key, DEFAULTS[key])
        except Exception:  # noqa: BLE001  # silent-ok: a settings read must not decide a render's fate
            value = DEFAULTS[key]
        return str(value if value is not None else DEFAULTS[key]).strip()

    def _num(key: str) -> float:
        try:
            return max(0.0, float(_raw(key)))
        except ValueError:
            return float(DEFAULTS[key])

    return _HandsPolicy(
        enabled=_raw("video_presenter_hands_check_enabled").lower() in ("true", "1", "yes", "on"),
        max_skin_pct=_num("video_presenter_hands_max_skin_pct"),
        crop_max=min(0.5, _num("video_presenter_hands_crop_max_pct") / 100.0),
        redraws=int(_num("video_presenter_hands_redraw_attempts")),
    )


async def _keep_hands_out(
    shot: Shot,
    clip_path: str,
    *,
    portrait: str,
    draw: Any,
    close_up_url: str,
    work_dir: Path,
    site_config: Any,
    http_client_factory: Any,
    post_id: str,
    width: int,
    height: int,
) -> str:
    """The presenter clip to use: ``clip_path`` if no hand comes into it, else
    one that has been put right. Always returns a clip that exists.

    The clip is measured (``presenter_hands.probe_clip``). A hand that only
    reaches the bottom edge is cut away with a slight push in, which costs no
    render. A bigger one is drawn again, ``video_presenter_hands_redraw_attempts``
    times. After that the shot is drawn from the persona's close-up portrait
    where it has one (``close_up_url``), which leaves little room for a hand.
    Little is not none, so the close-up is measured too, and cut or drawn again
    the same way. When nothing comes out clean, the close-up that showed the
    least is kept, or with no close-up the attempt that did.
    Each step is taken only when the one before left a hand in, and a clip
    that cannot be measured is taken as drawn.
    """
    from poindexter.services.video_renderers import presenter_hands as ph

    policy = _hands_policy(site_config)
    if not policy.enabled:
        return clip_path

    def _hand_in(reading: ph.HandsReading | None) -> ph.HandsReading | None:
        """The reading when it shows a hand, else None (clean, or not judged)."""
        if reading is None or not reading.applicable or reading.worst_pct <= policy.max_skin_pct:
            return None
        return reading

    def _report(first: ph.HandsReading, outcome: str) -> None:
        logger.info(
            "[SHOT_LIST] presenter shot %d: a hand came into the frame (%.2f%% of the area below "
            "the neckline at %.1fs) — %s", shot.idx, first.worst_pct, first.at_s, outcome,
        )
        emit_finding(
            source="shot_list_renderer",
            kind="presenter_hands_in_frame",
            title=f"presenter shot {shot.idx}: a hand came into the frame",
            body=(
                f"Shot {shot.idx} of post {post_id}: skin-coloured area appeared below the "
                f"presenter's neckline ({first.worst_pct:.2f}% of that area, {first.at_s:.1f}s in), "
                f"which is a hand. Outcome: {outcome}."
            ),
            severity="info",
            dedup_key=f"presenter_hands_in_frame:{post_id}:{shot.idx}",
            extra={
                "shot_idx": shot.idx, "post_id": post_id, "worst_pct": first.worst_pct,
                "at_s": first.at_s, "outcome": outcome,
            },
        )

    first = _hand_in(await ph.probe_clip(clip_path, reference_path=portrait))
    if first is None:
        return clip_path
    current, reading = clip_path, first
    least = (first.worst_pct, clip_path)
    for attempt in range(policy.redraws + 1):
        share = reading.crop_needed()
        if 0.0 < share <= policy.crop_max:
            cropped = str(work_dir / f"presenter_{shot.idx}_cut{attempt}.mp4")
            if await ph.crop_bottom(current, cropped, share, width=width, height=height):
                _report(first, f"the bottom {share * 100:.0f}% of the frame was cut away"
                        + (f" on redraw {attempt}" if attempt else ""))
                return cropped
        if attempt >= policy.redraws:
            break
        redrawn = str(work_dir / f"presenter_{shot.idx}_redraw{attempt + 1}.mp4")
        ok, error = await draw(portrait, redrawn)
        if not ok:
            logger.warning("[SHOT_LIST] presenter shot %d: redraw for a hand failed: %s", shot.idx, error)
            break
        again = _hand_in(await ph.probe_clip(redrawn, reference_path=portrait))
        if again is None:
            _report(first, f"drawn again, clean on redraw {attempt + 1}")
            return redrawn
        current, reading = redrawn, again
        least = min(least, (again.worst_pct, redrawn))
    if close_up_url:
        close_up = await _fetch_presenter_portrait(
            close_up_url, work_dir / f"presenter_closeup_{shot.idx}.png", http_client_factory,
        )
        kept: tuple[float, str] | None = None
        for attempt in range(policy.redraws + 1 if close_up else 0):
            suffix = f"_redraw{attempt}" if attempt else ""
            tight = str(work_dir / f"presenter_{shot.idx}_closeup{suffix}.mp4")
            ok, error = await draw(close_up, tight)
            if not ok:
                logger.warning("[SHOT_LIST] presenter shot %d: close-up draw failed: %s", shot.idx, error)
                break
            on_redraw = f" on redraw {attempt}" if attempt else ""
            seen = _hand_in(await ph.probe_clip(tight, reference_path=close_up))
            if seen is None:
                _report(first, "drawn from the close-up portrait instead"
                        + (f", clean{on_redraw}" if attempt else ""))
                return tight
            share = seen.crop_needed()
            if 0.0 < share <= policy.crop_max:
                cropped = str(work_dir / f"presenter_{shot.idx}_closeup_cut{attempt}.mp4")
                if await ph.crop_bottom(tight, cropped, share, width=width, height=height):
                    _report(first, "drawn from the close-up portrait instead, and the bottom "
                            f"{share * 100:.0f}% of the frame was cut away{on_redraw}")
                    return cropped
            kept = min(kept, (seen.worst_pct, tight)) if kept else (seen.worst_pct, tight)
        if kept:
            _report(first, "NOT put right; a hand came into the close-up too, and the one that "
                    f"showed the least ({kept[0]:.2f}%) is used")
            return kept[1]
    _report(first, f"NOT put right; the attempt that showed the least ({least[0]:.2f}%) is used")
    return least[1]


def _emit_presenter_fallback_finding(*, shot: Shot, post_id: str, reason: str) -> None:
    emit_finding(
        source="shot_list_renderer",
        kind="presenter_render_fallback",
        title=f"presenter shot {shot.idx} not rendered — falling back",
        body=(
            f"Shot {shot.idx} of post {post_id} asked for the on-camera presenter "
            f"but the talking-head render did not happen: {reason}. The shot goes "
            "to the substitution ladder like any failed shot; the video still ships."
        ),
        severity="warn",
        dedup_key=f"presenter_render_fallback:{post_id}:{shot.idx}",
        extra={"shot_idx": shot.idx, "post_id": post_id, "reason": reason[:300]},
    )


def _no_fallbacks(reference_ctx: Any, site_config: Any) -> bool:
    """True for a cartoon render: it ships no stand-in for any of its shots.

    Matt, 2026-10-14: "There should be no fallbacks in the videos." A cartoon
    (a screenplay video drawn from its cast, ``reference_ctx``) had shipped a
    held-over close-up for each of five wide shots, the bare portrait for a
    talking frame, a text-to-image still in another style, and stock footage.
    Instead a shot is redrawn, a talking frame keeps its best draw, a shot
    under the bar keeps its own best attempt, and a shot that cannot be made
    at all fails the render, naming it. ``story_allow_fallbacks`` brings the
    stand-ins back. A blog video keeps its ladder (stock is normal there).
    """
    from poindexter.services import reference_frames as rf

    if reference_ctx is None or not rf.enabled(site_config):
        return False
    key = "story_allow_fallbacks"
    raw = DEFAULTS[key] if site_config is None else site_config.get(key, DEFAULTS[key])
    return str(raw).strip().lower() not in ("1", "true", "yes", "on")


def _shot_render_attempts(site_config: Any) -> int:
    key = "story_shot_render_attempts"
    try:
        raw = DEFAULTS[key] if site_config is None else site_config.get(key, DEFAULTS[key])
        return max(1, int(float(str(raw).strip())))
    except (TypeError, ValueError):
        return int(float(DEFAULTS[key]))


def _talking_frame_attempts(site_config: Any) -> int:
    key = "video_cast_talking_frame_attempts"
    try:
        raw = DEFAULTS[key] if site_config is None else site_config.get(key, DEFAULTS[key])
        return max(1, int(str(raw).strip()))
    except (TypeError, ValueError):
        return int(DEFAULTS[key])


async def _draw_talking_frame(
    shot: Shot,
    *,
    frame: Path,
    persona: Any,
    orientation: str,
    reference_ctx: ReferenceContext | None,
    work_dir: Path,
    site_config: Any,
    http_client_factory: Any,
) -> None:
    """Draw ``frame``, the speaker alone in this scene, and keep it only if it is.

    The lip-sync animates the frame for every line the speaker has in the
    scene, and a talking clip is never re-rolled, so a stranger in the frame
    stays on screen for the whole scene: render a19363a9's closing scene put
    a man nobody wrote beside Mira on all of her lines. Each draw is judged by
    ``check_talking_frame`` (the speaker, and no other character); a rejected
    draw is redrawn with a fresh seed, up to ``video_cast_talking_frame_attempts``
    draws. After that a cartoon keeps the last draw (``_no_fallbacks``): the
    bare portrait, the old stand-in, put the speaker in front of a blank wall
    in the middle of the scene. A check that cannot answer keeps the frame,
    so vision trouble never costs a shot.
    """
    from poindexter.services.video_renderers.shot_vision_qa import check_talking_frame

    fw, fh, _ = _hero_render_dims(orientation, site_config)
    attempts = _talking_frame_attempts(site_config)
    for attempt in range(1, attempts + 1):
        drawn = await _render_reference_still(
            shot, prompt=shot.frame_prompt or "", output_path=str(frame), width=fw, height=fh,
            ctx=reference_ctx, work_dir=work_dir, site_config=site_config,
            http_client_factory=http_client_factory, speakers=[persona.slug],
        )
        if not drawn:
            if frame.exists():
                frame.unlink()
            break
        verdict = await check_talking_frame(
            frame_path=str(frame), name=persona.display_name,
            appearance=getattr(persona, "appearance", "") or "",
            site_config=site_config, pool=getattr(reference_ctx, "pool", None),
        )
        if verdict.ok is not False:
            return
        logger.warning(
            "[SHOT_LIST] talking frame for %s (shot %d) rejected on draw %d/%d: "
            "%s people, %s",
            persona.slug, shot.idx, attempt, attempts, verdict.people, verdict.reason,
        )
        if attempt == attempts and _no_fallbacks(reference_ctx, site_config):
            logger.warning(
                "[SHOT_LIST] keeping draw %d of the talking frame for %s (shot %d): a "
                "cartoon takes no stand-in portrait", attempt, persona.slug, shot.idx,
            )
            return
        frame.unlink()
    logger.warning(
        "[SHOT_LIST] no talking frame for %s (shot %d) passed in %d draw(s) — "
        "lip-syncing the portrait instead", persona.slug, shot.idx, attempts,
    )


async def _render_presenter_clip(
    shot: Shot,
    *,
    work_dir: Path,
    site_config: Any,
    http_client_factory: Any,
    orientation: str,
    post_id: str,
    narration_path: str | None,
    niche_slug: str | None,
    heartbeat_cb: Any = None,
    narration_window: tuple[float, float] | None = None,
    reference_ctx: ReferenceContext | None = None,
) -> ShotRenderResult:
    """Render a talking-head clip: the shot's ``speaker`` persona (a cast
    shot), else the niche's persona, speaks this shot's narration window
    through the ComfyUI provider's speech path.

    ``narration_window`` is ``(offset_s, duration_s)`` in the REAL narration
    track — the window the assembled video will play under this shot. The
    director's ``shot.narration_offset_s`` / ``duration_s`` are a plan laid
    out on its own estimated timeline; the narration-fit at assembly
    rescales every scene to span the actual voiceover, so the audio under a
    shot lands wherever the fit puts it. Cutting the speech at the PLANNED
    offset lip-synced the persona to the wrong sentences (2026-09-17 render
    671c94b3: 13 shots planned at 209 s over a 284 s narration; the closing
    face spoke words that had played 38 s earlier). ``None`` keeps the
    planned window — the pre-fix contract for callers that do not fit.

    Every miss returns ``success=False`` with a ``presenter_render_fallback``
    finding so the substitution ladder fills the slot — a presenter that
    silently became a still would read as a broken promise to the viewer, and
    a hard failure would sink a whole video for one shot.
    """
    from poindexter.services.media_subject_policy import resolve_media_policy
    from poindexter.services.persona_service import get_persona, resolve_persona_for_niche

    def _fail(reason: str) -> ShotRenderResult:
        _emit_presenter_fallback_finding(shot=shot, post_id=post_id, reason=reason)
        return ShotRenderResult(idx=shot.idx, source=shot.source, success=False, error=reason)

    if _is_cast_shot(shot):
        # A screenplay line: the named speaker talks, whatever the niche's
        # presenter is. The cast is an explicit choice by the plan, so the
        # niche's presenter availability does not gate it.
        persona = get_persona(site_config, shot.speaker or "")
        if persona is None or not persona.enabled:
            return _fail(f"speaker {shot.speaker!r} is not an enabled persona")
        if not persona.has_portrait:
            return _fail(
                f"speaker {shot.speaker!r} has no portrait — run "
                f"`poindexter personas portrait {shot.speaker}`"
            )
    else:
        policy = resolve_media_policy(site_config, niche_slug)
        persona = resolve_persona_for_niche(site_config, niche_slug) if policy.presenter_available else None
        if persona is None or not persona.has_portrait:
            return _fail("no enabled persona with a portrait is allowed for this niche")
    if not narration_path or not os.path.exists(narration_path):
        return _fail("narration track missing — a presenter shot lip-syncs to the rendered narration")
    portrait_url = (
        _portrait_url(persona, reference_ctx) if _is_cast_shot(shot) else persona.portrait_for(orientation)
    )
    portrait = await _fetch_presenter_portrait(
        portrait_url, work_dir / f"presenter_{persona.slug}.png", http_client_factory,
    )
    if not portrait:
        return _fail(f"could not fetch the persona portrait {portrait_url}")
    fw, fh, _ = _hero_render_dims(orientation, site_config)
    approved = await _approved_frame(
        shot, work_dir / f"approved_{shot.idx:02d}.png", http_client_factory, width=fw, height=fh,
    )
    if approved:
        # The storyboard's talking frame, as approved: lip-synced as it is.
        portrait = approved
    elif _is_cast_shot(shot) and shot.frame_prompt:
        # The talking frame: the speaker drawn in THIS scene's setting and
        # style from their portrait, so the lip-synced shot matches the stills
        # around it instead of cutting back to the portrait's own background
        # (poindexter#1141). Drawn once per (speaker, frame prompt) — every
        # line the speaker has in a scene reuses it. The portrait stays the
        # fallback.
        import hashlib

        key = hashlib.sha256(shot.frame_prompt.encode("utf-8")).hexdigest()[:10]
        frame = work_dir / f"talkframe_{persona.slug}_{key}.png"
        if not frame.exists():
            await _draw_talking_frame(
                shot, frame=frame, persona=persona, orientation=orientation,
                reference_ctx=reference_ctx, work_dir=work_dir,
                site_config=site_config, http_client_factory=http_client_factory,
            )
        if frame.exists():
            portrait = str(frame)
    segment = str(work_dir / f"presenter_{shot.idx}.wav")
    cut_offset = float(shot.narration_offset_s)
    cut_duration = float(shot.duration_s)
    if narration_window is not None:
        cut_offset, cut_duration = float(narration_window[0]), float(narration_window[1])
        if abs(cut_offset - float(shot.narration_offset_s)) > 0.5 or abs(
            cut_duration - float(shot.duration_s)
        ) > 0.5:
            logger.info(
                "[SHOT_LIST] presenter shot %d speaks its FITTED window %.1f+%.1fs "
                "(director planned %.1f+%.1fs) — the assembly stretches scenes to "
                "the real narration, so the lips follow the audio that will play",
                shot.idx, cut_offset, cut_duration,
                float(shot.narration_offset_s), float(shot.duration_s),
            )
    if not await _cut_narration_window(
        narration_path, segment, offset_s=cut_offset, duration_s=cut_duration,
    ):
        return _fail("ffmpeg could not cut the narration window")
    # The speech path needs the WHOLE card, so run the shared ladder rather
    # than the image-gen + Ollama subset _clear_image_gen_for_hero covers.
    # Measured 2026-09-15: after the director's 18.5 GB model was evicted the
    # card still held stable-audio (~10 GB, resident from the ambient bed),
    # speaches and chatterbox — so free VRAM sat far below the 26 GB floor and
    # the presenter shot could never start. reclaim_render_vram is the one
    # ladder every caller needing render-GPU headroom is supposed to use
    # ("add new rungs HERE, not at a call site"); this path was not using it.
    # Best-effort, exactly like the helper it replaces: a reclaim that fails
    # must not turn a possible render into a certain skip — the floor check
    # below still refuses rather than OOM'ing mid-video.
    await _reclaim_card_for_presenter()
    min_free = _PRESENTER_MIN_FREE_VRAM_GB
    if site_config is not None:
        try:
            min_free = float(site_config.get_float(
                "video_presenter_min_free_vram_gb",
                _PRESENTER_MIN_FREE_VRAM_GB))
        except Exception:  # noqa: BLE001  # silent-ok: settings read must not
            # decide a render's fate; the code floor stands.
            min_free = _PRESENTER_MIN_FREE_VRAM_GB
    # Headroom = free VRAM + what ComfyUI already holds (it is the engine that
    # renders this clip, so its pool is reusable), polled while the ladder's
    # queued restarts land. 2026-09-16: shot 12 was refused at "0.7 GB free"
    # 0.2 s after restarts were queued, on a card where ComfyUI itself held
    # 16.8 GB of reusable pool — a second S2V chunk needed nothing new.
    free = await _wait_for_presenter_headroom(site_config, min_free)
    if free is not None and free < min_free:
        return _fail(
            f"only {free:.1f} GB usable on the card (free + ComfyUI's own pool) "
            f"after waiting for reclaim; a presenter chunk needs ~{min_free:.0f} GB "
            f"(video_presenter_min_free_vram_gb)"
        )
    width, height, fps = _hero_render_dims(orientation, site_config)
    clip_path = str(work_dir / f"presenter_{shot.idx}.mp4")

    async def _draw(image_path: str, output_path: str) -> tuple[bool, str]:
        return await _render_generative_clip(
            heartbeat_cb=heartbeat_cb,
            prompt=_compose_presenter_prompt(shot, persona, site_config),
            output_path=output_path,
            image_path=image_path,
            duration_s=int(math.ceil(cut_duration)),
            site_config=site_config,
            width=width,
            height=height,
            fps=fps,
            extra_config={
                "audio_path": segment,
                "audio_duration_s": cut_duration,
                **_presenter_negative_prompt(site_config, cast=_is_cast_shot(shot)),
            },
            provider_override="comfyui",
        )

    ok, error = await _draw(portrait, clip_path)
    if not ok:
        return _fail(error)
    if not _is_cast_shot(shot) and not approved:
        # The niche's presenter reading to camera: no hands in the frame. A
        # cast shot is a character acting a line, where a gesture is wanted,
        # and an approved storyboard frame is the operator's own choice.
        close_up_url = persona.portrait_url if persona.portrait_url != portrait_url else ""
        clip_path = await _keep_hands_out(
            shot, clip_path, portrait=portrait, draw=_draw, close_up_url=close_up_url,
            work_dir=work_dir, site_config=site_config, http_client_factory=http_client_factory,
            post_id=post_id, width=width, height=height,
        )
    # Report the DIRECTOR's duration, not the fitted one: the assembly fits
    # every rendered duration to the narration again, and the presenter's
    # fitted window was derived from that same plan — reporting the fitted
    # value would stretch it twice.
    return ShotRenderResult(
        idx=shot.idx, source=shot.source, success=True,
        clip_path=clip_path, duration_s=shot.duration_s,
    )


async def _render_hero_still(
    shot: Shot,
    *,
    work_dir: Path,
    image_gen_url: str,
    site_config: Any,
    http_client_factory: Any,
    orientation: str,
    reference_ctx: ReferenceContext | None = None,
) -> ShotRenderResult:
    """Render a hero shot's stylized image-gen INIT still (poindexter#966).

    Split out of the generative branch so ``_render_pass`` can produce every
    hero's still during the still phase — while image-gen is resident — and
    defer the wan animation to the hero phase. The still is both the
    image-to-video init frame and the Ken-Burns fallback if the clip render
    misses (spec §3.3); if even the still fails there's nothing to animate or
    fall back to, so the shot hard-fails into the backfill ladder. Requested
    at the lane's hero geometry so the i2v init frame needs no crop/stretch
    and the Ken-Burns fallback fills the frame.
    """
    if not shot.prompt:
        return ShotRenderResult(
            idx=shot.idx,
            source=shot.source,
            success=False,
            error=f"{shot.source} shot missing prompt",
        )
    hero_w, hero_h, _hero_fps = _hero_render_dims(orientation, site_config)
    still_path = str(work_dir / f"shot_{shot.idx:02d}.png")
    _render_default = default_int("image_render_timeout_seconds")
    render_timeout = (
        site_config.get_int("image_render_timeout_seconds", _render_default)
        if site_config is not None else _render_default
    )
    still_ok = await _render_reference_still(
        shot, prompt=shot.prompt, output_path=still_path, width=hero_w, height=hero_h,
        ctx=reference_ctx, work_dir=work_dir, site_config=site_config,
        http_client_factory=http_client_factory,
    ) or (not _no_fallbacks(reference_ctx, site_config) and await _render_image_gen_image(
        prompt=shot.prompt,
        output_path=still_path,
        image_gen_url=image_gen_url,
        http_client_factory=http_client_factory,
        render_timeout=render_timeout,
        width=hero_w,
        height=hero_h,
    ))
    if not still_ok:
        return ShotRenderResult(
            idx=shot.idx,
            source=shot.source,
            success=False,
            error="generative shot: image-gen still render failed",
        )
    return ShotRenderResult(
        idx=shot.idx,
        source=shot.source,
        success=True,
        clip_path=still_path,
        duration_s=shot.duration_s,
    )


async def _animate_hero(
    shot: Shot,
    *,
    still_path: str,
    site_config: Any,
    orientation: str,
    post_id: str,
    heartbeat_cb: Any = None,
) -> ShotRenderResult:
    """Animate a hero shot's pre-rendered still via wan (poindexter#966).

    The wan-side half of the generative branch. ``_render_generative_clip``
    hard-unloads image-gen before the wan load (#907 defect 2) — running the
    animations only AFTER every still has rendered means that unload fires
    when image-gen has no work left this pass, so it can no longer poison
    the remaining image-gen-family shots (the 2026-08-01 e68e renders
    substituted the identical 4 shots twice because the first mid-list hero
    evicted image-gen while ~24 GB of wan crowded the card).

    On an i2v miss the shot falls back to its own still (the compositor
    applies Ken Burns to a PNG scene automatically) with a
    ``hero_render_fallback`` finding — NOT a holdover of the prior clip
    (spec §3.3).
    """
    hero_w, hero_h, hero_fps = _hero_render_dims(orientation, site_config)
    # Right-size the plate to what the card can spare RIGHT NOW — the
    # dispatcher's pre-flight VRAM gate can't see the desktop allocating
    # afterwards (2026-08-08: wan OOM'd on its last 320 MiB against Chrome
    # and the COSMIC shell).
    # Reclaim BEFORE measuring. _render_generative_clip does this too, but it
    # runs after this point — so probing first measured the card with image-gen
    # still holding ~25GB and skipped every hero ("only 3.1GB free" while the
    # clear was about to free 25GB). The second call inside
    # _render_generative_clip is then a cheap no-op (it declines when nothing
    # is reserved), and other call paths keep their own reclaim.
    await _clear_image_gen_for_hero(site_config)
    plate = await _fit_hero_dims_to_free_vram(hero_w, hero_h, site_config)
    if plate is None:
        # Not enough VRAM for a plate that renders watchable motion. Ship the
        # still rather than neon morphing garbage (2026-08-09: every hero
        # rendered at the old 512x320 ladder floor came back as slop).
        _emit_hero_fallback_finding(
            shot=shot, post_id=post_id,
            reason=(
                "insufficient free VRAM for a quality hero plate — used the "
                "still rather than rendering a sub-floor clip, which produces "
                "unwatchable morphing"
            ),
        )
        return ShotRenderResult(
            idx=shot.idx,
            source=shot.source,
            success=True,
            clip_path=still_path,
            duration_s=shot.duration_s,
        )
    hero_w, hero_h = plate
    clip_path = str(Path(still_path).with_suffix(".mp4"))
    clip_ok, clip_error = await _render_generative_clip(
        heartbeat_cb=heartbeat_cb,
        prompt=_compose_hero_wan_prompt(shot.prompt, shot.motion, site_config),
        output_path=clip_path,
        image_path=still_path,
        duration_s=int(shot.duration_s),
        site_config=site_config,
        width=hero_w,
        height=hero_h,
        fps=hero_fps,
    )
    if clip_ok:
        # Motion check (poindexter#899): a clip can render structurally valid
        # with dead motion — single-frame vision QA can't see it. Frame-delta
        # gate; a dead clip falls back to its own still (which at least gets
        # honest Ken Burns motion) with a distinct finding.
        check_enabled = True
        min_delta = 2.0
        if site_config is not None:
            try:
                check_enabled = site_config.get_bool(
                    "video_hero_motion_check_enabled", True,
                )
                min_delta = site_config.get_float(
                    "video_hero_min_motion_delta", 2.0,
                )
            except Exception:  # noqa: BLE001  # silent-ok: settings read must
                # not decide a render's fate; fall back to code defaults.
                check_enabled, min_delta = True, 2.0
        if check_enabled and not await _clip_has_motion(
            clip_path, min_delta=min_delta, work_dir=Path(still_path).parent,
        ):
            emit_finding(
                source="shot_list_renderer",
                kind="hero_motion_dead",
                title=f"hero shot {shot.idx} rendered with no motion — using still",
                body=(
                    f"The wan clip for shot {shot.idx} (post {post_id}) passed "
                    f"render but its frames are near-identical (delta below "
                    f"video_hero_min_motion_delta={min_delta}). Falling back to "
                    "the Ken-Burns still so the shot at least moves. Recurring "
                    "hits mean the i2v motion prompt or the wan-server needs "
                    "attention (poindexter#899)."
                ),
                severity="warn",
                dedup_key=f"hero_motion_dead:{post_id}:{shot.idx}",
                extra={"shot_idx": shot.idx, "post_id": post_id, "min_delta": min_delta},
            )
            return ShotRenderResult(
                idx=shot.idx,
                source=shot.source,
                success=True,
                clip_path=still_path,
                duration_s=shot.duration_s,
            )
        return ShotRenderResult(
            idx=shot.idx,
            source=shot.source,
            success=True,
            clip_path=clip_path,
            duration_s=shot.duration_s,
            still_path=still_path,
        )
    _emit_hero_fallback_finding(shot=shot, post_id=post_id, reason=clip_error)
    return ShotRenderResult(
        idx=shot.idx,
        source=shot.source,
        success=True,
        clip_path=still_path,
        duration_s=shot.duration_s,
    )


async def _safe_progress(
    progress_cb: ProgressCb | None, step: str, pct: int | None
) -> None:
    """Fire a caller-supplied progress callback, swallowing any error. The
    callback is a live-activity heartbeat — an observability write that must
    never take the render down.
    """
    if progress_cb is None:
        return
    try:
        await progress_cb(step, pct)
    except Exception as exc:  # noqa: BLE001 — best-effort progress, never fatal
        # silent-ok: a progress callback is an observability heartbeat for the
        # live_activity pulse; its failure must never take the render down.
        logger.debug("[SHOT_LIST] progress_cb swallowed: %s", describe_exception(exc))


async def _render_pass(
    shots: list[Shot],
    *,
    render_kwargs: dict[str, Any],
    progress_cb: ProgressCb | None = None,
    presenter_window_fn: Any = None,
) -> list[_ShotState]:
    """Render every shot once, in two VRAM-coherent phases (poindexter#966).

    **Still phase** — every shot in list order, with image-gen resident for
    the whole phase: non-hero shots render fully via ``_render_one_shot``;
    hero shots render ONLY their image-gen init still
    (``_render_hero_still``). **Hero phase** — each pending hero's still is
    animated via wan (``_animate_hero``). The first animation hard-unloads
    image-gen for the wan load (#907 defect 2, via
    ``_render_generative_clip``); ordering the phases this way means that
    unload fires when image-gen has NO work left this pass. Before the split,
    a mid-list hero evicted image-gen while ~24 GB of wan crowded the card,
    so every later image-gen-family shot — and every later hero's own init
    still — failed deterministically into a Pexels substitute (2026-08-01:
    task e68e4fe8 rendered twice and substituted the identical 4 shots both
    times).

    Threads ``render_prior`` (the last successful fresh clip) so holdover and
    pexels-miss shots resolve against the prior clip exactly as the old
    sequential loop did. During the still phase a hero's ``render_prior``
    contribution is its still; after the hero phase, any reused result that
    held a hero's still is re-pointed to the finished clip so a
    holdover-after-hero carries the animated clip exactly as before the
    split.

    ``is_reused`` flags a shot whose result reused the prior clip (a holdover,
    or a pexels miss that held over) — those are never scored (the prior clip
    was already vetted) and get re-pointed to the post-QA prior in finalize.

    ``progress_cb`` (best-effort) fires ``("shot i/N", pct)`` at the top of
    each still-phase shot and ``("hero clip j/M", pct)`` per animation —
    the media pulse row's real per-shot progress.
    """
    # Between-lanes choreography: a PREVIOUS render's hero phase (e.g. the
    # long lane's, when this is the short's) may still have ~24 GB of wan
    # resident — evict it before this pass's image-gen work, mirroring the
    # pre-hero image-gen unload. Declined server-side when wan holds nothing.
    await _clear_wan_for_stills(shots, render_kwargs.get("site_config"))

    states: list[_ShotState] = []
    render_prior: str | None = None
    total = len(shots)
    pending_heroes: list[_ShotState] = []
    pending_presenters: list[_ShotState] = []

    # The previous render's hero phase exits image-gen to free the card, so
    # this still phase can arrive while it is still cold-booting. Wait for
    # /health rather than substituting recycled art for every shot.
    _sc_local = render_kwargs.get("site_config")
    try:
        _img_budget = (
            _sc_local.get_float("video_image_gen_ready_wait_s", 90.0)
            if _sc_local is not None else 90.0
        )
    except Exception:  # noqa: BLE001
        # silent-ok: a settings read must never decide whether the wait runs;
        # fall through to the documented default rather than skipping it.
        _img_budget = 90.0
    if _img_budget > 0:
        await _wait_image_gen_ready(
            render_kwargs.get("image_gen_url", ""), _sc_local,
            budget_s=_img_budget,
        )

    for i, shot in enumerate(shots, start=1):
        pct = min(99, max(1, round(100 * i / total))) if total else None
        await _safe_progress(progress_cb, f"shot {i}/{total}", pct)
        if shot.source in _HERO_SOURCES:
            result = await _render_hero_still(
                shot,
                work_dir=render_kwargs["work_dir"],
                image_gen_url=render_kwargs["image_gen_url"],
                site_config=render_kwargs["site_config"],
                http_client_factory=render_kwargs["http_client_factory"],
                orientation=render_kwargs["orientation"],
                reference_ctx=render_kwargs.get("reference_ctx"),
            )
            state = _ShotState(shot=shot, result=result, is_reused=False)
            if result.success and result.clip_path:
                pending_heroes.append(state)
        elif shot.source == _PRESENTER_SOURCE:
            # Deferred to the final phase. A presenter clip is a Wan S2V
            # render through ComfyUI, whose ~17 GB pool then stays resident;
            # run inside the still phase it starved image-gen (Z-Image, ~18
            # GB) for every illustration after it — 2026-09-16 render
            # ea9b3fff: "CUDA out of memory ... 193 MiB free", image-gen 503
            # on 8 of 15 shots, all filled with keyword stock. Stills first,
            # heroes next, presenters last: each model gets the card while
            # its whole batch runs.
            result = ShotRenderResult(
                idx=shot.idx, source=shot.source, success=False,
                error="deferred to the presenter phase",
            )
            state = _ShotState(shot=shot, result=result, is_reused=False)
            pending_presenters.append(state)
        else:
            result = await _render_one_shot(
                shot, prior_clip=render_prior, **render_kwargs,
            )
            state = _ShotState(
                shot=shot,
                result=result,
                is_reused=bool(
                    result.success and result.clip_path
                    and result.clip_path == render_prior,
                ),
            )
        states.append(state)
        if result.success and result.clip_path:
            render_prior = result.clip_path

    # Hero phase: animate every pre-rendered still. The first
    # _render_generative_clip call hard-unloads image-gen (once — later calls
    # find nothing_to_reclaim); by now image-gen's work this pass is done.
    # Ready-wait first (#899 reliability half): a wan-server mid-cold-boot
    # (its own idle exit, or the reclaim rung) fails every animate call it
    # races — 44 still-fallbacks in one week. Bounded + best-effort: a
    # timeout proceeds into the same still-fallback as before.
    hero_total = len(pending_heroes)
    if pending_heroes:
        sc = render_kwargs.get("site_config")
        try:
            wait_budget = (
                sc.get_float("video_hero_wan_ready_wait_s", 90.0)
                if sc is not None else 90.0
            )
        except Exception:  # noqa: BLE001  # silent-ok: a settings read must
            # not decide whether heroes render; default budget applies.
            wait_budget = 90.0
        if wait_budget > 0 and not await _wait_wan_ready(sc, budget_s=wait_budget):
            logger.warning(
                "[SHOT_LIST] wan-server not reachable within %.0fs — "
                "attempting %d hero animation(s) anyway", wait_budget, hero_total,
            )
    for j, state in enumerate(pending_heroes, start=1):
        await _safe_progress(progress_cb, f"hero clip {j}/{hero_total}", None)
        still_path = state.result.clip_path or ""
        state.result = await _animate_hero(
            state.shot,
            still_path=still_path,
            site_config=render_kwargs["site_config"],
            orientation=render_kwargs["orientation"],
            post_id=render_kwargs.get("post_id", ""),
            heartbeat_cb=render_kwargs.get("heartbeat_cb"),
        )
        # A holdover/pexels-miss that reused this hero's STILL during the
        # still phase now points at the finished clip — the pre-split
        # semantics, where a post-hero holdover carried the animated clip.
        if (
            state.result.success
            and state.result.clip_path
            and state.result.clip_path != still_path
        ):
            for other in states:
                if other.is_reused and other.result.clip_path == still_path:
                    other.result.clip_path = state.result.clip_path

    # Presenter phase, last: S2V through ComfyUI. Image-gen and wan have no
    # work left this pass, so the presenter floor's reclaim can take the card.
    # Running last also means every other shot's rendered duration is known,
    # which is what ``presenter_window_fn`` needs to place the persona's
    # speech on the timeline the assembly will actually build.
    presenter_total = len(pending_presenters)
    for j, state in enumerate(pending_presenters, start=1):
        await _safe_progress(progress_cb, f"presenter clip {j}/{presenter_total}", None)
        window: tuple[float, float] | None = None
        if presenter_window_fn is not None:
            try:
                window = await presenter_window_fn(state.shot, states)
            except Exception as exc:  # noqa: BLE001
                # silent-ok: the window is a refinement — without it the
                # planned window applies, exactly the pre-fix behaviour.
                logger.warning(
                    "[SHOT_LIST] presenter window planner failed for shot %d (%s) "
                    "— using the director's planned window",
                    state.shot.idx, describe_exception(exc),
                )
        state.result = await _render_one_shot(
            state.shot, prior_clip=None, presenter_window=window, **render_kwargs,
        )
    return states


def _holds_last_frame(result: ShotRenderResult) -> bool:
    """Presenter clips freeze on their final frame when shorter than their
    scene. Other video clips never reach the compositor's loop-to-fill
    default any more: :func:`_scenes_for_plan` plays them once and continues
    on their final frame."""
    return getattr(result, "source", None) == _PRESENTER_SOURCE


# A video clip shorter than its scene used to LOOP: the compositor feeds any
# short clip through ``-stream_loop -1``, so a ~5 s hero clip (81 frames at
# 16 fps) in an 18 s scene played three and a half times. That was the "single
# shot repeating" the operator flagged on 2026-09-23. A gap under this is too
# short to be worth a continuation scene, so the clip holds its final frame for
# it instead. It must NOT fall through to the compositor's loop: the first
# render with the continuation (2026-09-24) ended both Short hero scenes
# (5.000 s clips in 5.333 s slots) with a 0.33 s snap back to the clip's
# first frame.
_CONTINUE_MIN_GAP_S = 0.5


async def _last_frame_still(
    clip_path: str, *, width: int, height: int, max_trim_pct: float = 0.0,
) -> str | None:
    """The final frame of ``clip_path``, fitted to ``width``x``height`` exactly
    as the compositor fits a video scene (``build_fit_filter``). The
    continuation still then starts pixel-identical to where the clip stopped,
    so the cut between them is invisible. ``None`` on any failure: the caller
    keeps the single-scene layout."""
    out = f"{os.path.splitext(clip_path)[0]}_lastframe.png"
    fit = build_fit_filter(width=width, height=height, max_trim_pct=max_trim_pct)
    try:
        # -sseof seeks near the end; -update 1 rewrites one file per decoded
        # frame, so what is left on disk is the clip's very last frame.
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-loglevel", "error", "-y", "-sseof", "-0.5", "-i", clip_path,
            "-vf", fit, "-update", "1", out,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await proc.communicate()
        if proc.returncode != 0 or not os.path.exists(out) or os.path.getsize(out) == 0:
            return None
        return out
    except Exception as exc:  # noqa: BLE001  # silent-ok: fall back to the single scene
        logger.debug("[SHOT_LIST] last-frame grab failed for %s: %s", clip_path, describe_exception(exc))
        return None


def _merge_repeated_slots(
    scene_plan: list[tuple[int, float]], rendered: list[ShotRenderResult],
) -> list[tuple[int, float]]:
    """Fold a slot into the one before it when both resolve to the same clip.

    A holdover, a pexels miss, and a shot the QA finalize could not rescue all
    resolve to the PREVIOUS shot's clip, and as a separate scene that clip
    starts again from its first frame: the same image twice in a row (the
    f555bedc long video, 2026-09-24, showed three such repeats of 11 s each).
    Merged, it is one longer continuous shot. The combined duration is
    unchanged, so narration sync is unaffected, and a video clip that now runs
    short of its longer scene is continued on its final frame, never looped.
    """
    merged: list[tuple[int, float]] = []
    for idx, dur in scene_plan:
        clip = rendered[idx].clip_path or ""
        if merged and clip and (rendered[merged[-1][0]].clip_path or "") == clip:
            prev_idx, prev_dur = merged[-1]
            merged[-1] = (prev_idx, round(prev_dur + dur, 3))
            continue
        merged.append((idx, dur))
    if len(merged) < len(scene_plan):
        logger.info(
            "[SHOT_LIST] %d slot(s) run on from the previous shot instead of "
            "replaying its clip", len(scene_plan) - len(merged),
        )
    return merged


def transition_settings(site_config: Any) -> dict[str, Any]:
    """The cartoon transitions: ``{scene_kind, scene_s, shot_s}`` from settings.

    Between two scenes of the story, ``video_scene_transition`` (``dissolve``,
    ``fade_black``, or empty for a hard cut) over
    ``video_scene_transition_seconds``; between two shots of one scene a quick
    dissolve over ``video_shot_transition_seconds`` (0 = a hard cut). Matt on
    the Midnight Patch rough cut (2026-10-14): "need to have smoother
    transitions between scenes and clips".
    """
    from poindexter.services.settings_defaults import DEFAULTS

    def _get(key: str) -> str:
        raw = site_config.get(key, None) if site_config is not None else None
        return str(DEFAULTS[key] if raw is None or str(raw).strip() == "" else raw)

    def _secs(key: str) -> float:
        try:
            return max(0.0, float(_get(key)))
        except ValueError:
            return float(DEFAULTS[key])

    return {
        "scene_kind": _get("video_scene_transition").strip().lower(),
        "scene_s": _secs("video_scene_transition_seconds"),
        "shot_s": _secs("video_shot_transition_seconds"),
    }


def transition_into(prev_scene: str | None, scene: str | None, transitions: dict[str, Any] | None) -> tuple[str, float]:
    """How a shot of story scene ``scene`` comes in after one of ``prev_scene``.

    Only screenplay shots carry a scene, so every other video keeps its hard
    cuts. ``("", 0.0)`` is a hard cut.
    """
    if not transitions or not scene or not prev_scene:
        return "", 0.0
    if scene != prev_scene:
        kind = transitions.get("scene_kind") or ""
        return (kind, float(transitions.get("scene_s") or 0.0)) if kind else ("", 0.0)
    seconds = float(transitions.get("shot_s") or 0.0)
    return ("dissolve", seconds) if seconds > 0 else ("", 0.0)


async def _scenes_for_plan(
    scene_plan: list[tuple[int, float]],
    rendered: list[ShotRenderResult],
    shot_list: Any,
    *,
    width: int,
    height: int,
    probe: Any = None,
    grab: Any = None,
    transitions: dict[str, Any] | None = None,
    max_trim_pct: float = 0.0,
) -> list[CompositionScene]:
    """One composition scene per planned slot, with no clip ever looping.

    A video clip shorter than its slot by at least ``_CONTINUE_MIN_GAP_S``
    becomes two scenes: the clip once, then its final frame as a still with a
    slow centred push for the remainder. The compositor joins scenes with the
    concat demuxer, which is hard cuts with no overlap, so the split adds no
    time and the narration stays in sync. Every other video scene holds its
    final frame for whatever the clip does not cover (a sub-threshold sliver,
    or a probe/grab failure), so nothing reaches the compositor's loop.
    Presenter clips keep their hold, and stills are untouched.
    """
    from poindexter.services.media_compositors.ffmpeg_local import _is_still_image

    probe = probe or _probe_duration_s
    grab = grab or partial(_last_frame_still, max_trim_pct=max_trim_pct)
    scene_plan = _merge_repeated_slots(scene_plan, rendered)
    clip_s: dict[int, float | None] = {}
    stills: dict[int, str | None] = {}
    scenes: list[CompositionScene] = []
    continued = 0
    prev_scene: str | None = None
    for idx, dur in scene_plan:
        result = rendered[idx]
        clip = result.clip_path or ""
        shot_scene = (
            getattr(shot_list.shots[idx], "scene_id", None) if 0 <= idx < len(shot_list.shots) else None
        )
        kind, seconds = transition_into(prev_scene, shot_scene, transitions)
        prev_scene = shot_scene or prev_scene
        first = len(scenes)
        # The compositor cannot see the prompt; we can. A corridor shot zooms
        # to its vanishing point instead of drifting to a corner.
        # ``scene_plan`` may CYCLE indices to stretch a short plan over a long
        # narration, so index defensively rather than zip.
        variant = kenburns_variant_for(
            str(getattr(shot_list.shots[idx], "prompt", "") or "")
            if 0 <= idx < len(shot_list.shots) else ""
        )
        if result.source == "card":
            # A card is a laid-out page, not a picture with a subject: the
            # only move that keeps its layout is straight in.
            variant = KEN_BURNS_CENTER
        # A presenter clip covers its speech in whole S2V chunks capped by
        # video_comfyui_s2v_max_chunks, so it can run a little short of the
        # fitted scene; a face that jumps back to its first frame mid-sentence
        # breaks the lip-sync, so it holds its last frame instead.
        hold = _holds_last_frame(result)
        if clip and not hold and not _is_still_image(clip):
            if idx not in clip_s:
                clip_s[idx] = await probe(clip)
            played = clip_s[idx]
            if played and dur - played >= _CONTINUE_MIN_GAP_S:
                if idx not in stills:
                    stills[idx] = await grab(clip, width=width, height=height)
                if stills[idx]:
                    scenes.append(CompositionScene(
                        clip_path=clip, narration_path=None,
                        duration_s=round(played, 3), ken_burns_variant=variant,
                        # Covers the rounding sliver at the end of the clip.
                        hold_last_frame=True,
                    ))
                    scenes.append(CompositionScene(
                        clip_path=stills[idx] or "", narration_path=None,
                        duration_s=round(dur - played, 3),
                        # Push into the centre: the still starts as the exact
                        # frame the clip ended on, so any drift would read as
                        # the camera lurching sideways at the cut.
                        ken_burns_variant=KEN_BURNS_CENTER,
                    ))
                    continued += 1
                    _mark_transition(scenes, first, kind, seconds)
                    continue
        scenes.append(CompositionScene(
            clip_path=clip, narration_path=None, duration_s=dur,
            ken_burns_variant=variant,
            ken_burns=False if result.source == "card" and _is_locked_off(
                shot_list.shots[idx] if 0 <= idx < len(shot_list.shots) else None
            ) else None,
            # Never loop. For a clip longer than its slot ``-t`` trims it, so
            # the hold only ever covers a remainder.
            hold_last_frame=hold or bool(clip and not _is_still_image(clip)),
        ))
        _mark_transition(scenes, first, kind, seconds)
    if continued:
        logger.info(
            "[SHOT_LIST] %d clip(s) shorter than their scene play once and "
            "continue on their final frame (no looping)", continued,
        )
    return scenes


def _mark_transition(scenes: list[CompositionScene], first: int, kind: str, seconds: float) -> None:
    """Put the slot's transition on its first scene (never on a continuation still)."""
    if kind and seconds > 0 and first < len(scenes):
        scenes[first].transition_in = kind
        scenes[first].transition_s = seconds


def _fitted_shot_window(
    position: int,
    shot_durations: list[float],
    fit_target_s: float,
    *,
    max_shot_s: float,
    min_shot_s: float = 0.0,
    shortfall_hold_s: float | None = None,
) -> tuple[float, float]:
    """``(offset_s, duration_s)`` the shot at ``position`` occupies once the
    narration-fit has laid the scenes out — the same ``_fit_scene_durations``
    call the assembly makes, so the presenter speaks the audio that will
    actually play under it. In the pathological (cycling) regime the shot's
    FIRST occurrence is the window. Pure, so it is unit-testable."""
    layout = _fit_scene_durations(
        shot_durations, fit_target_s,
        max_shot_s=max_shot_s, min_shot_s=min_shot_s, shortfall_hold_s=shortfall_hold_s,
    )
    offset = 0.0
    for idx, dur in layout:
        if idx == position:
            return round(offset, 3), round(float(dur), 3)
        offset += float(dur)
    # Not in the layout (max_scenes cut the cycle short) — the planned window
    # is the only honest answer left.
    return round(sum(shot_durations[:position]), 3), round(float(shot_durations[position]), 3)


def _endcard_fit_target(
    narration_dur: float,
    *,
    site_config: Any,
    caption_path: str | None,
    endcard_cta_text: str,
    narration_fit_hold_s: float | None,
) -> tuple[float, float | None, tuple[float, float] | None]:
    """The fit target the assembly will use: ``(fit_target_s, fit_hold_s,
    endcard_plan)``. When a branded end-card covers the CTA tail, the content
    scenes are fitted to the narration MINUS the card window, so anything
    that must agree with the assembly's timeline (the presenter windows) has
    to carve the same window out. ``endcard_plan`` is ``(content_target,
    card_s)`` or None when no card will be laid."""
    fit_target = float(narration_dur)
    fit_hold = narration_fit_hold_s
    if _endcard_enabled(site_config) and (endcard_cta_text or "").strip():
        srt_text = ""
        if caption_path and os.path.exists(caption_path):
            try:
                with open(caption_path, encoding="utf-8") as fh:
                    srt_text = fh.read()
            except OSError:
                srt_text = ""
        min_card_s, max_card_s = _endcard_bounds(site_config)
        plan = _plan_endcard(
            narration_s=float(narration_dur),
            hold_s=narration_fit_hold_s or 0.0,
            cta_text=endcard_cta_text,
            srt_text=srt_text,
            min_card_s=min_card_s,
            max_card_s=max_card_s,
        )
        if plan:
            content_target, _card_s = plan
            return float(content_target), 0.0, plan
    return fit_target, fit_hold, None


async def _with_final_cast(
    result: Any,
    shot: Shot,
    clip_path: str,
    *,
    qa: _QAConfig,
    ctx: ReferenceContext | None,
    site_config: Any,
) -> Any:
    """A passing cartoon clip whose last frame is off-cast scores under the line.

    The quality judge grades craft, not who is in the frame: The Battery
    Drop's render (2026-10-15) passed all 19 shots at 60 or more while Bolt's
    head swelled to fill the frame by the end of three clips and Cinder ended
    one with another face. The final frame, the one the compositor holds,
    gets the stills' cast check (strangers, doubles, everyone present); a
    failure drops the score just under the threshold, so the shot is re-rolled
    and, if no re-roll passes, falls back to its still (its opening passed).
    ``video_clip_cast_check_enabled`` turns it off.
    """
    from poindexter.services.video_renderers.shot_vision_qa import _final_frame

    if (
        ctx is None or result is None or result.score is None or result.score < qa.threshold
        or not shot.characters or shot.source == "presenter"
        or str(clip_path).lower().endswith(_STILL_SUFFIXES)
    ):
        return result
    enabled = str(site_config.get("video_clip_cast_check_enabled", DEFAULTS["video_clip_cast_check_enabled"])
                  if site_config is not None else DEFAULTS["video_clip_cast_check_enabled"])
    if enabled.strip().lower() not in ("true", "1", "yes", "on"):
        return result
    frame = await _final_frame(clip_path)
    if not frame:
        return result
    verdict = await _check_still_cast(frame, list(shot.characters), ctx=ctx, site_config=site_config)
    if verdict.ok is not False:
        return result
    logger.info("[SHOT_QA] shot %d's final frame is off-cast (%s): scored under the line",
                shot.idx, verdict.reason)
    result.opening_score = result.score if result.opening_score is None else result.opening_score
    result.score = min(float(result.score), qa.threshold - 1)
    result.frame = "final"
    result.reason = f"final frame off-cast: {verdict.reason}"[:200]
    return result


async def _score_pass(
    states: list[_ShotState],
    *,
    qa: _QAConfig,
    site_config: Any,
    pool: Any,
    reference_ctx: ReferenceContext | None = None,
) -> None:
    """Score every fresh, non-reused clip — vision model resident across the pass.

    A ``None`` score (no model / infra down) is stored as-is; later passes treat
    it as "could not score, accept the shot" rather than penalising it. Reused
    clips (holdover / pexels-miss) and failed renders are skipped, matching the
    old per-shot early-return.
    """
    if not qa.enabled:
        return
    for st in states:
        if st.is_reused or st.rung == "kept" or not st.result.success or not st.result.clip_path:
            continue
        if st.result.source == "card":
            # Drawn by code from checked text: there is no picture for a vision
            # judge to find off-topic, and it reads a card's type as "garbled
            # text in an AI image".
            continue
        st.qa = await _with_final_cast(
            await score_shot_frame(
                frame_path=st.result.clip_path, shot=st.shot,
                site_config=site_config, pool=pool,
                topic=qa.topic, narration=qa.narration.get(st.shot.idx, ""),
            ),
            st.shot, str(st.result.clip_path), qa=qa, ctx=reference_ctx, site_config=site_config,
        )


def _needs_repair(st: _ShotState, *, qa: _QAConfig) -> bool:
    """True ⇒ this shot is a below-threshold, stochastic source worth re-rolling.

    A ``None`` score is excluded (couldn't score ⇒ accept); pexels/holdover are
    excluded (deterministic / no asset); a shot that has used its retry budget
    is excluded.
    """
    return bool(
        st.qa is not None
        and st.qa.score is not None
        and st.qa.score < qa.threshold
        and st.shot.source in _REGENERABLE_SOURCES
        and st.attempts < qa.max_retries,
    )


def _collapse_reroll_motion(site_config: Any) -> str:
    """``video_hero_collapse_reroll_motion``, or ``""`` when the operator has
    emptied it to keep the director's motion on every re-roll."""
    key = "video_hero_collapse_reroll_motion"
    if site_config is None:
        return DEFAULTS[key]
    try:
        return str(site_config.get(key, DEFAULTS[key]) or "").strip()
    except Exception:  # noqa: BLE001  # silent-ok: a settings read must not
        return DEFAULTS[key]        # decide a render's fate.


def _candidate_shot(st: _ShotState, site_config: Any) -> Shot:
    """The shot a re-roll renders: ``st.shot``, or for a hero whose render has
    ended in a detail collapse, a copy with the camera held on its subject.

    A collapse is usually the camera leaving its subject because the shot's
    motion asked it to: two of the three ComfyUI collapses on disk (2026-09-22
    to 09-25) were sent "slow zoom out" (the third's still prompt shrank its
    own subject). f555bedc long shot 15 asked for "slow zoom out ... glowing
    lines connect the desk to the horizon" and pulled back on all five renders
    of it, the one re-roll included, which collapsed again: a re-roll with the
    same motion spends ~5 min of GPU asking for the same pull-back. So the
    candidate's motion becomes ``video_hero_collapse_reroll_motion``. Replayed
    on that re-roll's own still and seed, only the motion changed, the ending's
    edge ratio went 0.20 -> 0.99 (docs/architecture/video-composition.md).
    The still prompt, and so the subject, stays the director's, and
    ``st.shot`` is left alone: the swap is for this candidate only.
    """
    if st.shot.source not in _HERO_SOURCES:
        return st.shot
    if not (st.collapse_seen or (st.qa is not None and st.qa.detail_collapse)):
        return st.shot
    motion = _collapse_reroll_motion(site_config)
    if not motion:
        return st.shot
    return st.shot.model_copy(update={"motion": motion})


def _collapse_reanimate_max(site_config: Any) -> int:
    """``video_hero_collapse_reroll_reanimate_max``: how many of one hero's
    collapse re-rolls may re-animate a vetted still (0 = never)."""
    key = "video_hero_collapse_reroll_reanimate_max"
    if site_config is None:
        return default_int(key)
    try:
        return max(0, int(site_config.get_int(key, default_int(key))))
    except Exception:  # noqa: BLE001  # silent-ok: a settings read must not
        return default_int(key)     # decide a render's fate.


def _reanimation_still(
    st: _ShotState, candidate: Shot, *, qa: _QAConfig, site_config: Any,
) -> str | None:
    """The still a collapse re-roll animates again as it is, or ``None`` to
    render a new one.

    A collapse whose opening frame passed vouches for the still: the frame
    emptied after it, usually because the motion took the camera off the
    subject. ``_candidate_shot`` has already replaced that motion, so the
    re-roll can change the motion alone and keep the still that passed. A new
    still cost 2 min 42 s of a 9 min re-roll on f555bedc shot 15 (image-gen
    cold after the hero phase exited it), for a still whose opening had
    passed at 92. All of:

    * the verdict being repaired is the collapse rule's. A judged ending
      (garbled text, a warped face) may be the still's own doing;
    * the candidate holds the camera. Re-animating a still with the motion
      that emptied it would change nothing but the seed;
    * ``_hero_still_fallback`` vouches for the still: a hero whose final frame
      decided the score, whose opening passed, with the still on disk;
    * this shot has re-animated fewer stills than
      ``video_hero_collapse_reroll_reanimate_max`` (default 1).

    The cap is the second-round decision. The held camera kept the frame on
    all 4 renders of the collapsed shot it was measured on
    (docs/architecture/video-composition.md), so a held re-animation that
    loses anyway points at this still, its composition, rather than at the
    seed. The next round renders a fresh still of the same prompt, the one
    draw the re-roll has not tried. That round is rare, so its extra minutes
    are too. If it loses as well, the incumbent keeps the vetted still for
    ``fallback_still``.
    """
    if st.qa is None or not st.qa.detail_collapse or candidate is st.shot:
        return None
    if st.reanimations >= _collapse_reanimate_max(site_config):
        return None
    return _hero_still_fallback(st, qa=qa)


async def _repair_pass(
    states: list[_ShotState],
    *,
    qa: _QAConfig,
    site_config: Any,
    render_kwargs: dict[str, Any],
    pool: Any,
    reference_ctx: ReferenceContext | None = None,
) -> None:
    """Batched keep-best regeneration for the sub-threshold stochastic shots.

    Each round re-renders the WHOLE failing batch (image model resident) then
    re-scores the WHOLE batch (vision model resident), so even a multi-failure
    video swaps models a bounded number of times (≤ ``max_retries`` swaps each
    way) instead of once per failure. A shot leaves the batch the moment its
    best score clears threshold or it exhausts ``max_retries``. Keep-best:
    a candidate replaces the incumbent only when it scores strictly higher.

    Candidates render into their own subdirectory, never over the incumbent's
    files, and the card is cleared before every image-gen-family candidate:
    this pass runs after the hero and presenter phases, which leave image-gen
    exited and ComfyUI holding the last clip's weights. That is the state in
    which escalation stills died on CUDA OOM (``_ready_card_for_escalation``),
    and a hero re-roll begins with exactly such a still.

    A hero whose render ended in a detail collapse is re-rolled with its
    camera held (``_candidate_shot``), not with the motion that emptied the
    frame. When the collapse verdict's opening passed, that re-roll animates
    a copy of the incumbent's still instead of rendering a new one
    (``_reanimation_still``), so image-gen sits it out.
    """
    if not qa.enabled or qa.max_retries <= 0:
        return
    for round_no in range(1, qa.max_retries + 1):
        pending = [st for st in states if _needs_repair(st, qa=qa)]
        if not pending:
            break
        round_kwargs = _candidate_render_kwargs(render_kwargs, f"repair{round_no}")
        # Re-render the batch (image model resident — no vision call between).
        cands: list[tuple[_ShotState, ShotRenderResult]] = []
        for st in pending:
            st.attempts += 1
            shot = _candidate_shot(st, site_config)
            if shot is not st.shot:
                logger.info(
                    "[SHOT_QA] shot %d re-roll %d holds the camera (a render of it "
                    "ended in a detail collapse): motion %r -> %r",
                    st.shot.idx, st.attempts, st.shot.motion, shot.motion,
                )
            cand: ShotRenderResult | None = None
            still = _reanimation_still(st, shot, qa=qa, site_config=site_config)
            if still:
                logger.info(
                    "[SHOT_QA] shot %d re-roll %d re-animates %s, whose opening "
                    "passed: no new still", st.shot.idx, st.attempts, still,
                )
                cand = await _reanimate_hero(shot, still=still, render_kwargs=round_kwargs)
                if cand is not None:
                    st.reanimations += 1
            if cand is None:
                if st.shot.source in _IMAGE_GEN_FAMILY:
                    # Before every one: a hero's animation re-fills the card
                    # that the previous candidate's clear emptied.
                    await _ready_card_for_escalation(render_kwargs)
                cand = await _render_one_shot(
                    shot, prior_clip=None, attempt=st.attempts, **round_kwargs,
                )
            logger.info(
                "[SHOT_QA] shot %d (%s) re-roll %d/%d: %s", st.shot.idx,
                st.shot.source, st.attempts, qa.max_retries,
                cand.clip_path if cand.success else (cand.error or "no clip"),
            )
            cands.append((st, cand))
        # Re-score the batch (vision model resident), keep-best per shot.
        for st, cand in cands:
            if not (cand.success and cand.clip_path):
                continue
            cand_qa = await _with_final_cast(
                await score_shot_frame(
                    frame_path=cand.clip_path, shot=st.shot,
                    site_config=site_config, pool=pool,
                    topic=qa.topic, narration=qa.narration.get(st.shot.idx, ""),
                ),
                st.shot, str(cand.clip_path), qa=qa, ctx=reference_ctx, site_config=site_config,
            )
            # Remembered even when this candidate loses keep-best, so the next
            # re-roll holds the camera either way.
            st.collapse_seen = st.collapse_seen or cand_qa.detail_collapse
            best = st.qa
            kept = bool(
                cand_qa.score is not None and best is not None
                and best.score is not None and cand_qa.score > best.score
            )
            # Both outcomes, as the escalation logs them: a re-roll that ran
            # and lost reads the same as one that never ran otherwise.
            logger.info(
                "[SHOT_QA] shot %d re-roll %d scored %s vs incumbent %s — %s",
                st.shot.idx, st.attempts,
                "unscorable" if cand_qa.score is None else f"{cand_qa.score:.0f}",
                "?" if best is None or best.score is None else f"{best.score:.0f}",
                "kept" if kept else f"discarded ({cand_qa.reason})",
            )
            if kept:
                # The verdict being replaced may be the collapse that brought
                # the shot here. The camera stays held for any later re-roll.
                st.collapse_seen = st.collapse_seen or bool(best and best.detail_collapse)
                st.result, st.qa = cand, cand_qa


def _candidate_render_kwargs(render_kwargs: dict[str, Any], tag: str) -> dict[str, Any]:
    """``render_kwargs`` rendering into ``work_dir/<tag>`` instead of ``work_dir``.

    Every source names its file after the shot index alone (``shot_04.png``,
    ``shot_04.mp4``, ``shot_04_pexels.mp4``), so a candidate rendered in the
    same directory overwrote the incumbent it was competing with. Keep-best
    then kept the incumbent's SCORE while its file held the candidate, and a
    hero re-roll replaced the init still a clip judged bad at its end falls
    back to.
    """
    work_dir = render_kwargs.get("work_dir")
    if not work_dir:
        return dict(render_kwargs)
    sub = Path(work_dir) / tag
    sub.mkdir(parents=True, exist_ok=True)
    return {**render_kwargs, "work_dir": sub}


async def _soft_clear_card(purpose: str) -> None:
    """Free the card with soft levers only, then settle: ComfyUI /free, Ollama
    evict, idle chatterbox / RIFE models.

    None queues a restart, so a card that is short because of someone else's
    model cannot set off the restart storm. speaches is not a lever: its
    unload API deadlocks it (2026-09-24), and its idle Whisper leaves on its
    own WHISPER__TTL timer. ``purpose`` names the caller in the logs.
    """
    try:
        from poindexter.services.gpu_scheduler import gpu

        levers = (
            ("comfyui", lambda: gpu._unload_comfyui(hard=False)),
            ("ollama", gpu._unload_ollama_models),
            ("chatterbox", gpu._unload_chatterbox),
            ("rife", gpu._unload_rife),
        )
        for name, lever in levers:
            try:
                await lever()
            except Exception as exc:  # noqa: BLE001  # silent-ok: best-effort, logged
                logger.warning(
                    "[SHOT_QA] pre-%s %s release failed (%s) — continuing",
                    purpose, name, describe_exception(exc),
                )
        await asyncio.sleep(3.0)
    except Exception as exc:  # noqa: BLE001  # silent-ok: the render is attempted regardless
        logger.warning("[SHOT_QA] pre-%s card clear failed: %s", purpose, describe_exception(exc))


async def _reanimate_hero(
    shot: Shot, *, still: str, render_kwargs: dict[str, Any],
) -> ShotRenderResult | None:
    """Animate a copy of the vetted ``still`` in the candidate's own directory.

    ``None`` when there is no directory to copy into or the copy fails; the
    caller then renders a fresh still, the path before this one existed.

    A copy, never the incumbent's file: ``_animate_hero`` writes the clip
    beside its still (``Path(still_path).with_suffix(".mp4")``), and beside
    the incumbent's still sits the incumbent's clip. Animated in place, the
    candidate would overwrite the clip it competes with, which is how
    keep-best came to keep a score whose file held the loser (#4028).

    The card gets ``_soft_clear_card`` and not the image-gen wait that
    ``_ready_card_for_escalation`` adds: no still renders. The soft levers
    still run first, because ``_animate_hero``'s own clear opens with
    image-gen's hard rung, and while ComfyUI still holds its last clip's pool
    that rung reads an idle image-gen's decline as a squat. A clip animated
    straight after another on 2026-09-25 did exactly that: 11.6 GB free, an
    image-gen restart queued for a server holding nothing. ComfyUI's own
    ready-wait runs in its provider.
    """
    work_dir = render_kwargs.get("work_dir")
    if not work_dir:
        return None
    dest = Path(work_dir) / Path(still).name
    try:
        # Handed the incumbent's own directory instead of the round's, this is
        # a copy onto itself, which copy2 refuses (SameFileError, an OSError):
        # a fresh still, never the in-place overwrite above.
        shutil.copy2(still, dest)
    except OSError as exc:
        logger.warning(
            "[SHOT_QA] could not copy the vetted still %s for re-animation (%s) "
            "— rendering a new still instead", still, describe_exception(exc),
        )
        return None
    await _soft_clear_card("re-animation")
    return await _animate_hero(
        shot,
        still_path=str(dest),
        site_config=render_kwargs.get("site_config"),
        orientation=render_kwargs.get("orientation", "landscape"),
        post_id=render_kwargs.get("post_id", ""),
        heartbeat_cb=render_kwargs.get("heartbeat_cb"),
    )


async def _ready_card_for_escalation(render_kwargs: dict[str, Any]) -> None:
    """Give image-gen the card before an escalation or repair still renders.

    Both run after the hero and presenter phases, when ComfyUI still
    holds the last clip's weights and something else may have loaded since. On
    f555bedc (2026-09-24) three of four escalation stills died on image-gen
    503 "CUDA out of memory" with 78 MiB free, and each of those shots fell back
    to replaying the one before it. ``_soft_clear_card`` frees the card, then
    this waits for image-gen /health, since the hero phase hard-exits it.
    """
    site_config = render_kwargs.get("site_config")
    await _soft_clear_card("escalation")
    try:
        budget = (
            float(site_config.get_float("video_image_gen_ready_wait_s", 90.0))
            if site_config is not None else 90.0
        )
    except Exception:  # noqa: BLE001  # silent-ok: fall back to the documented default
        budget = 90.0
    if budget > 0:
        await _wait_image_gen_ready(
            render_kwargs.get("image_gen_url", ""), site_config, budget_s=budget,
        )


async def _escalate_offtopic_stock(
    states: list[_ShotState],
    *,
    qa: _QAConfig,
    site_config: Any,
    render_kwargs: dict[str, Any],
    pool: Any,
    post_id: str,
) -> int:
    """Re-render still-off-topic STOCK shots as on-theme AI stills.

    The gap this closes (2026-08-27 operator report: "footage generally not
    related to the topic"): vision QA already detects the mismatch — 52
    pexels shots over 14 days averaged 29.9/100 against a 60 threshold — but
    the only repair for a stock shot is the next-ranked result of the SAME
    query, and a query that matched unrelated footage at rank 1 matches
    unrelated footage at rank 2. Those shots shipped anyway (holdover or
    keep-below-threshold), which is exactly the "feels very off" symptom.

    So after ``_repair_pass`` exhausts in-family retries, a still-off-topic
    stock shot climbs two rungs, keep-best at every step (a candidate must
    score strictly higher, so this can never make a shot worse):

    1. **Re-query** — an LLM rewrites the search string with the video's
       subject in view (the other shots' intents), and the shot re-renders as
       stock. The clip missed because the QUERY was wrong, not because stock
       footage was the wrong source, so the first repair fixes the search and
       keeps real footage. **People are fine on this rung** — the policy's one
       home for humans IS real footage (2026-08-27 operator call: "stock video
       should be fine if it illustrates the shot").
    2. **Cross-family** — if it's STILL off-topic, re-render as a stylized
       Ken-Burns still of a wordless visual metaphor the director model writes
       for the shot's intent (``video.escalation_image_subject``; the intent
       itself when that fails). The card is cleared before every still.

    The AI-human ban applies to rung 2 only, and stays: synthetic faces/hands
    are the strongest slop tell, so a human-subject shot keeps its real
    footage rather than becoming a rendered person.

    Returns the number of shots escalated. Gated by
    ``video_shot_topic_escalation_enabled`` (default on).
    """
    if not qa.enabled:
        return 0
    if site_config is not None:
        raw = str(
            site_config.get("video_shot_topic_escalation_enabled", "true")
            or "true",
        ).strip().lower()
        if raw not in ("true", "1", "yes"):
            return 0

    escalated = 0
    all_shots = [st.shot for st in states]
    # Each candidate carries the score it entered the pass with: the number
    # rung 1's re-query has to beat. Rung 2 re-reads ``st.qa`` instead,
    # because a rung-1 win replaces it.
    candidates = [
        (st, st.qa.score) for st in states
        if st.shot.source == "pexels"
        and st.qa is not None and st.qa.score is not None
        and st.qa.score < qa.threshold
    ]
    # One line per render saying the pass RAN and what it saw. Without it, a
    # pass that considered nothing and a pass that never executed produce the
    # same (empty) log — which cost two full verification renders to tell
    # apart on 2026-08-27.
    logger.info(
        "[SHOT_QA] topic-escalation pass: %d/%d shot(s) below threshold %.0f "
        "(stock scores: %s)",
        len(candidates), len(states), qa.threshold,
        ", ".join(
            f"{st.shot.idx}:{'?' if st.qa is None or st.qa.score is None else int(st.qa.score)}"
            for st in states if st.shot.source == "pexels"
        ) or "no stock shots",
    )
    for st, entry_score in candidates:

        # RUNG 1 — re-query stock with a better search string. The clip missed
        # because the QUERY was wrong, not because stock footage is wrong, so
        # the first repair keeps the source and fixes the search. Humans are
        # explicitly fine here: real footage is the policy's one home for
        # people (2026-08-27 operator call — "stock video should be fine if it
        # illustrates the shot").
        new_query = await _llm_restock_query(
            st.shot, all_shots=all_shots, site_config=site_config, pool=pool,
        )
        if new_query and new_query.lower() != (st.shot.query or "").lower():
            requeried = st.shot.model_copy(update={"query": new_query})
            # Its own directory: the re-query downloads to the incumbent's
            # file name (shot_NN_pexels.mp4), and a candidate that loses must
            # not have replaced the clip it lost to.
            cand = await _render_one_shot(
                requeried, prior_clip=None, attempt=0,
                **_candidate_render_kwargs(render_kwargs, "requery"),
            )
            if cand.success and cand.clip_path:
                cand_qa = await score_shot_frame(
                    frame_path=cand.clip_path, shot=requeried,
                    site_config=site_config, pool=pool,
                    topic=qa.topic, narration=qa.narration.get(st.shot.idx, ""),
                )
                if cand_qa.score is not None and cand_qa.score > entry_score:
                    logger.info(
                        "[SHOT_QA] shot %d re-queried %r -> %r (%.0f -> %.0f)",
                        st.shot.idx, st.shot.query, new_query,
                        entry_score, cand_qa.score,
                    )
                    emit_finding(
                        source="shot_list_renderer", kind="shot_requeried",
                        title=(
                            f"shot {st.shot.idx}: off-topic stock query rewritten"
                        ),
                        body=(
                            f"{st.shot.query!r} scored {entry_score:.0f} against "
                            f"threshold {qa.threshold}; re-queried as "
                            f"{new_query!r} and scored {cand_qa.score:.0f}. "
                            f"Advisory — a shot that re-queries every render is "
                            f"a director-prompt signal."
                        ),
                        severity="info",
                        dedup_key=f"shot_requeried:{post_id}:{st.shot.idx}",
                        extra={
                            "shot_idx": st.shot.idx,
                            "old_query": st.shot.query or "",
                            "new_query": new_query,
                            "old_score": entry_score, "new_score": cand_qa.score,
                        },
                    )
                    st.result, st.qa, st.shot = cand, cand_qa, requeried
                    escalated += 1
                    if cand_qa.score >= qa.threshold:
                        continue  # fixed — no need for the AI rung

        # RUNG 2 — still off-topic: swap FAMILY to an on-theme AI still. This
        # is where the AI-human ban bites (unchanged, and it should stay):
        # synthetic faces/hands are the slop tell, so a human-subject shot
        # keeps its real footage rather than becoming a rendered person.
        if st.qa is None or st.qa.score is None or st.qa.score >= qa.threshold:
            continue
        if _names_human_subject(
            st.shot.query or "", st.shot.intent or "",
        ) and not _ai_humans_allowed(site_config):
            logger.info(
                "[SHOT_QA] shot %d still %.0f but names a human subject and "
                "video_ai_human_subjects_enabled is off — keeping real footage",
                st.shot.idx, st.qa.score,
            )
            continue

        style = _select_ai_style(
            site_config, st.shot.idx, niche_slug=render_kwargs.get("niche_slug"))
        subject = await _llm_image_subject(
            st.shot, all_shots=all_shots, site_config=site_config, pool=pool,
        )
        try:
            ai_shot = st.shot.model_copy(update={
                "source": "image_kenburns",
                "prompt": _ai_prompt_from_stock_shot(st.shot, style=style, subject=subject),
                "query": None,
                "kenburns_zoom": (1.0, 1.12),
            })
        except Exception as exc:  # noqa: BLE001 — a shot copy must not kill the render
            logger.warning(
                "[SHOT_QA] shot %d escalation shot-copy failed: %s",
                st.shot.idx, describe_exception(exc),
            )
            continue

        logger.info(
            "[SHOT_QA] shot %d escalating pexels->image_kenburns (scored %.0f "
            "< %.0f) with prompt %r",
            st.shot.idx, st.qa.score, qa.threshold, ai_shot.prompt,
        )
        # Before EVERY still, not once per pass: rung 1's re-query and the
        # subject call above load the director model onto the render GPU, so
        # a card cleared for the previous shot is full again by now
        # (2026-09-24: shots 12 and 14 hit CUDA OOM with ~25 GB of it resident).
        await _ready_card_for_escalation(render_kwargs)
        escalate_kwargs = _candidate_render_kwargs(render_kwargs, "escalate")
        cand = await _render_one_shot(
            ai_shot, prior_clip=None, attempt=0, **escalate_kwargs,
        )
        if not (cand.success and cand.clip_path):
            # One retry after clearing again: whatever took the card between
            # escalations (an Ollama client, a sidecar) is usually evictable.
            logger.info(
                "[SHOT_QA] shot %d escalation render failed (%s) — clearing the "
                "card and retrying once",
                st.shot.idx, cand.error or "no clip produced",
            )
            await _ready_card_for_escalation(render_kwargs)
            cand = await _render_one_shot(
                ai_shot, prior_clip=None, attempt=1, **escalate_kwargs,
            )
        if not (cand.success and cand.clip_path):
            # Image-gen can be cold or evicted at this point in the render
            # (the hero phase hard-unloads it), and a silent `continue` here
            # was indistinguishable from the escalation never running.
            logger.warning(
                "[SHOT_QA] shot %d escalation render failed twice (%s) — the shot "
                "stays below threshold, so the previous shot runs on over it",
                st.shot.idx, cand.error or "no clip produced",
            )
            continue
        cand_qa = await score_shot_frame(
            frame_path=cand.clip_path, shot=ai_shot,
            site_config=site_config, pool=pool,
            topic=qa.topic, narration=qa.narration.get(st.shot.idx, ""),
        )
        if cand_qa.score is None or cand_qa.score <= st.qa.score:
            # Log the REJECTION too. A silent keep-best made the whole repair
            # look like it never ran (2026-08-27) — an attempted-and-rejected
            # escalation is a different diagnosis from one that never fired.
            logger.info(
                "[SHOT_QA] shot %d escalation candidate scored %s vs incumbent "
                "%.0f — keeping the stock frame",
                st.shot.idx,
                "unscorable" if cand_qa.score is None else f"{cand_qa.score:.0f}",
                st.qa.score,
            )
            continue

        logger.info(
            "[SHOT_QA] shot %d escalated pexels->image_kenburns on topic "
            "mismatch (%.0f -> %.0f)",
            st.shot.idx, st.qa.score, cand_qa.score,
        )
        emit_finding(
            source="shot_list_renderer", kind="shot_topic_escalated",
            title=(
                f"shot {st.shot.idx}: off-topic stock footage replaced with an "
                f"on-theme render"
            ),
            body=(
                f"Stock query {st.shot.query!r} scored {st.qa.score:.0f} against "
                f"threshold {qa.threshold} (the footage did not match the shot's "
                f"intent). Re-rendered as a stylized still from the shot's intent "
                f"and scored {cand_qa.score:.0f}. Advisory — a persistently "
                f"escalating query is a director-prompt signal."
            ),
            severity="info",
            dedup_key=f"shot_topic_escalated:{post_id}:{st.shot.idx}",
            extra={
                "shot_idx": st.shot.idx, "query": st.shot.query or "",
                "stock_score": st.qa.score, "ai_score": cand_qa.score,
                "threshold": qa.threshold,
            },
        )
        st.result, st.qa, st.shot = cand, cand_qa, ai_shot
        escalated += 1
    return escalated


def _emit_fallback_finding(
    *, shot: Shot, score: float, threshold: float, post_id: str,
    title: str, body: str,
) -> None:
    """Emit the ``shot_quality_fallback`` finding (shared shape for the holdover
    and idx-0 keep-below cases)."""
    emit_finding(
        source="shot_list_renderer", kind="shot_quality_fallback",
        title=title, body=body, severity="warn",
        dedup_key=f"shot_quality_fallback:{post_id}:{shot.idx}",
        extra={"shot_idx": shot.idx, "source": shot.source,
               "score": score, "threshold": threshold},
    )


def _emit_hero_fallback_finding(*, shot: Shot, post_id: str, reason: str = "") -> None:
    """Emit the ``hero_render_fallback`` finding — a generative hero shot's
    image-to-video render produced no clip, so the renderer fell back to the
    stylized image-gen still (Ken-Burns'd by the compositor). Distinct kind from
    ``shot_quality_fallback`` so the Findings dashboard can track i2v render
    misses separately from QA-score fallbacks (spec §3.3).

    ``reason`` carries WHY the render missed (from ``_render_generative_clip``)
    so the finding alone is diagnosable — the wan-server container that
    produced the miss may already be gone (recreated / recycled) by the time
    anyone looks at logs.
    """
    body = (f"shot {shot.idx} ({shot.source}) — image-to-video render "
            f"produced no clip; used the stylized image-gen still with Ken Burns "
            f"motion instead.")
    if reason:
        body += f" reason: {reason}"
    emit_finding(
        source="shot_list_renderer", kind="hero_render_fallback",
        title=f"hero shot {shot.idx} fell back to still (Ken Burns)",
        body=body,
        # info, NOT warn: this is per-shot forensics, and the aggregate view is
        # ProbeHeroFallbackJob's job (it counts a trailing window and pages once
        # as `hero_fallback_streak`, with a stable dedup_key so a sustained
        # outage is one page rather than one per shot). Emitting warn here
        # double-reported the same degradation through both paths and made this
        # the 4th-loudest finding kind in the system — 79 routed pages over the
        # 7d to 2026-08-27. Both `probe_hero_fallback`'s docstring and the
        # settings_defaults comment already documented these as "info-level by
        # design"; only the call site disagreed.
        severity="info",
        dedup_key=f"hero_render_fallback:{post_id}:{shot.idx}",
        extra={"shot_idx": shot.idx, "source": shot.source, "reason": reason},
    )


def _hero_still_fallback(st: _ShotState, *, qa: _QAConfig) -> str | None:
    """The init still a below-threshold hero clip can fall back to, or ``None``.

    Only when the clip's FINAL frame decided the score and its opening frame
    passed: the still is where the animation started, so an opening that
    passed vouches for it, while a clip that was wrong from the start (off
    topic, a bad still) keeps the holdover path. Mirrors ``_animate_hero``,
    which already ships the still when the i2v render misses or its motion is
    dead (spec §3.3: a hero falls back to its own still, not the prior clip).
    """
    if st.shot.source not in _HERO_SOURCES or st.qa is None:
        return None
    still = st.result.still_path
    if not still or still == st.result.clip_path or not os.path.exists(still):
        return None
    if st.qa.frame != "final" or st.qa.opening_score is None:
        return None
    if st.qa.opening_score < qa.threshold:
        return None
    return still


_PRESENTER_KWARGS = (
    "work_dir", "site_config", "http_client_factory", "orientation", "post_id",
    "narration_path", "niche_slug", "heartbeat_cb", "reference_ctx",
)


def _setting_int(site_config: Any, key: str) -> int:
    raw = site_config.get(key, None) if site_config is not None else None
    return int(float(raw if raw not in (None, "") else default_int(key)))


async def _talking_clip_pass(
    states: list[_ShotState],
    *,
    render_kwargs: dict[str, Any],
    site_config: Any,
    pool: Any,
    post_id: str,
) -> None:
    """Check each cartoon talking clip for slop tells; re-render a failing take.

    Chat drafting phase 5 (Matt, 2026-10-14: auto-fix slop shots). A talking
    frame is checked before it is animated, but melting hands and a mouth
    stretched past the face appear only once the lip-sync moves it (the Red
    Riding Hood render, 2026-10-13). So each finished cast talking clip is
    checked on a contact sheet of moments across the take
    (``check_talking_clip``). A failing take is re-rendered, which draws a new
    random S2V seed, up to ``video_cast_clip_redo_attempts`` times, within a
    per-render ``video_cast_clip_redo_budget`` (each redo costs minutes of
    GPU), and the take with fewer problems is kept. A clip the operator
    already watched (rung ``kept``) is never touched. A shot still flawed
    after its redos ships with a ``talking_clip_flawed`` finding.
    """
    from poindexter.services.persona_service import get_persona
    from poindexter.services.video_renderers.shot_vision_qa import check_talking_clip

    if site_config is None or pool is None:
        return
    if str(site_config.get("video_cast_clip_check_enabled", "true") or "true").strip().lower() not in (
        "true", "1", "yes", "on",
    ):
        return
    attempts = _setting_int(site_config, "video_cast_clip_redo_attempts")
    budget = _setting_int(site_config, "video_cast_clip_redo_budget")
    presenter_kwargs = {k: v for k, v in render_kwargs.items() if k in _PRESENTER_KWARGS}
    checked = redone = 0
    for st in states:
        shot = st.shot
        if (
            st.rung != "primary" or st.is_reused or not _is_cast_shot(shot)
            or not st.result.success or not st.result.clip_path
        ):
            continue
        persona = get_persona(site_config, shot.speaker or "")
        if persona is None:
            continue

        async def _check(path: str, persona: Any = persona) -> Any:
            return await check_talking_clip(
                clip_path=path, name=persona.display_name or persona.slug,
                appearance=persona.visual_description, site_config=site_config, pool=pool,
            )

        verdict = await _check(st.result.clip_path)
        checked += 1
        tries = 0
        while verdict.ok is False and tries < attempts and budget > 0:
            tries += 1
            budget -= 1
            redone += 1
            # The redo writes the same path: set the current take aside first.
            current = Path(st.result.clip_path)
            aside = current.with_name(f"{current.stem}_take{tries}{current.suffix}")
            shutil.move(str(current), aside)
            st.result = replace(st.result, clip_path=str(aside))
            logger.info(
                "[SHOT_LIST] talking shot %d (%s) failed its clip check (%s); re-rendering, try %d/%d",
                shot.idx, persona.slug, verdict.reason, tries, attempts,
            )
            redo = await _render_presenter_clip(shot, narration_window=None, **presenter_kwargs)
            if not redo.success or not redo.clip_path:
                break
            again = await _check(redo.clip_path)
            if again.ok is not None and again.problems < verdict.problems:
                st.result, verdict = redo, again
        if verdict.ok is False:
            emit_finding(
                source="shot_list_renderer",
                kind="talking_clip_flawed",
                title=f"talking shot {shot.idx} ({persona.slug}) still flawed after {tries} redo(s)",
                body=f"post {post_id}: {verdict.reason} ({verdict.problems} problem(s) on the best take)",
                severity="info",
                dedup_key=f"talking_clip_flawed:{post_id}:{shot.idx}",
                extra={"post_id": post_id, "shot_idx": shot.idx, "speaker": persona.slug,
                       "problems": verdict.problems, "redos": tries},
            )
    if checked:
        logger.info(
            "[SHOT_LIST] talking clip check: %d checked, %d re-rendered (%d redo budget left)",
            checked, redone, budget,
        )


async def _finalize_pass(
    states: list[_ShotState],
    *,
    qa: _QAConfig,
    pool: Any,
    post_id: str,
    keep_own: bool = False,
) -> list[ShotRenderResult]:
    """Assign per-shot outcomes, emit findings, and audit — threading the
    post-QA prior clip.

    Outcomes are preserved verbatim from the old per-shot loop:
    ``accepted`` / ``regenerated`` / ``fallback_holdover`` / ``kept_below``
    (or ``None`` when QA is off, the frame couldn't be scored, or the shot
    reused a prior clip), plus ``fallback_still``: a hero clip that went wrong
    only at its end ships the still it was animated from (see
    ``_hero_still_fallback``). Holdover / pexels-miss shots are re-pointed to the
    post-QA ``final_prior`` so a below-threshold frame never propagates into a
    following holdover (the old loop got this for free by being sequential).
    """
    final_prior: str | None = None
    out: list[ShotRenderResult] = []
    unscored: list[_ShotState] = []
    for st in states:
        shot = st.shot
        result = st.result
        qa_score: float | None = None
        qa_outcome: str | None = None

        if st.rung in ("substitute", "card", "kept"):
            # Backfilled slot — result is already final, no QA verdict applies.
            qa_outcome = st.rung
        elif st.is_reused:
            # Holdover / pexels-miss → carry the post-QA prior clip. (An idx-0
            # reuse can't happen: the render pass fails it for lack of a prior.)
            if final_prior:
                result = ShotRenderResult(
                    idx=shot.idx, source=shot.source, success=True,
                    clip_path=final_prior, duration_s=shot.duration_s,
                )
            if qa.enabled:
                # Distinguish "reused a vetted prior clip, skipped by design"
                # from "couldn't score" in the audit row — a NULL qa_score
                # alone conflates the two and hid weeks of scorer no-ops.
                qa_outcome = "skipped_reused"
        elif not qa.enabled or not result.success or not result.clip_path:
            pass  # accept the render verbatim — no QA verdict to apply
        elif result.source == "card":
            # Skipped by design in the score pass, not "could not score".
            qa_outcome = "code_drawn"
        elif st.qa is None or st.qa.score is None:
            # Could not score (no model / infra down / unparseable) → accept,
            # don't penalise — but stamp the outcome + collect for the
            # vision_scorer_unavailable finding so the fail-open is visible.
            qa_outcome = "unscored"
            unscored.append(st)
        elif st.qa.score < qa.threshold and keep_own:
            # A cartoon keeps the shot's own best attempt and flags it: a held
            # over close-up in its place was a different shot (_no_fallbacks).
            qa_score = st.qa.score
            _emit_fallback_finding(
                shot=shot, score=st.qa.score, threshold=qa.threshold, post_id=post_id,
                title=f"shot {shot.idx} ({shot.source}) kept below threshold",
                body=(f"shot {shot.idx} scored {st.qa.score:.0f} < {qa.threshold:.0f} after "
                      f"{st.attempts} regen(s); a cartoon keeps its own best attempt. "
                      f"reason: {st.qa.reason}"),
            )
            qa_outcome = "kept_below"
        elif st.qa.score < qa.threshold:
            qa_score = st.qa.score
            still = _hero_still_fallback(st, qa=qa)
            if still:
                # The clip went wrong only at its end (the frame the compositor
                # holds) and its opening passed, so the init still it was
                # animated from is sound: a Ken Burns still of the right
                # subject, not the previous shot running on over this one.
                _emit_fallback_finding(
                    shot=shot, score=st.qa.score, threshold=qa.threshold,
                    post_id=post_id,
                    title=f"shot {shot.idx} ({shot.source}) fell back to its still",
                    body=(f"shot {shot.idx} scored {st.qa.score:.0f} < "
                          f"{qa.threshold:.0f} after {st.attempts} regen(s) — "
                          f"{st.qa.reason}. Its opening frame scored "
                          f"{st.qa.opening_score:.0f}, so the shot uses the still "
                          f"it was animated from (Ken Burns) instead."),
                )
                result = ShotRenderResult(
                    idx=shot.idx, source=shot.source, success=True,
                    clip_path=still, duration_s=shot.duration_s,
                )
                qa_outcome = "fallback_still"
            elif final_prior:
                _emit_fallback_finding(
                    shot=shot, score=st.qa.score, threshold=qa.threshold,
                    post_id=post_id,
                    title=f"shot {shot.idx} ({shot.source}) fell back to holdover",
                    body=(f"shot {shot.idx} scored {st.qa.score:.0f} < "
                          f"{qa.threshold:.0f} after {st.attempts} regen(s); held "
                          f"over the prior clip. reason: {st.qa.reason}"),
                )
                result = ShotRenderResult(
                    idx=shot.idx, source=shot.source, success=True,
                    clip_path=final_prior, duration_s=shot.duration_s,
                )
                qa_outcome = "fallback_holdover"
            else:
                # idx 0 with no prior clip to hold over: ship the best, flag it.
                _emit_fallback_finding(
                    shot=shot, score=st.qa.score, threshold=qa.threshold,
                    post_id=post_id,
                    title=f"shot {shot.idx} ({shot.source}) kept below threshold",
                    body=(f"shot {shot.idx} scored {st.qa.score:.0f} < "
                          f"{qa.threshold:.0f} and has no prior clip to hold over; "
                          f"kept the best attempt. reason: {st.qa.reason}"),
                )
                qa_outcome = "kept_below"
        else:
            qa_score = st.qa.score
            qa_outcome = "regenerated" if st.attempts else "accepted"

        await _log_shot_audit(
            pool, post_id=post_id, shot_result=result,
            qa_score=qa_score, qa_outcome=qa_outcome, rung=st.rung,
        )
        out.append(result)
        if result.success and result.clip_path:
            final_prior = result.clip_path

    if unscored:
        # One finding per render, not per shot — this is a "fix the vision
        # infra" signal (the shots ship regardless, fail-open by design).
        # Routed per findings.vision_scorer_unavailable.delivery.
        reasons = sorted({(st.qa.reason or "unknown") for st in unscored if st.qa})
        emit_finding(
            source="shot_list_renderer",
            kind="vision_scorer_unavailable",
            title=(
                f"shot render-check could not score {len(unscored)} of "
                f"{len(states)} shot(s) — accepted unscored"
            ),
            body=(
                f"post {post_id}: {len(unscored)} rendered shot(s) were "
                f"accepted without a vision QA score (fail-open). "
                f"reasons: {'; '.join(reasons)}. Confirm the vision model "
                f"(qa_vision_model) is loaded and reachable."
            ),
            severity="warn",
            dedup_key=f"vision_scorer_unavailable:shot_list_renderer:{post_id}",
            extra={
                "surface": "shot_list_renderer",
                "post_id": post_id,
                "unscored": len(unscored),
                "shots_total": len(states),
                "reasons": reasons,
            },
        )
    return out


def _cap_hero_shots(shots: list[Shot], max_hero: int) -> list[Shot]:
    """Keep at most ``max_hero`` hero (generative/wan21) shots; downgrade the
    rest to ``image_kenburns`` — the still+Ken-Burns cousin, carrying the same
    prompt. The hero render is the most expensive + failure-prone source, so
    the director over-asking shouldn't blow the GPU budget (spec §3.3). A
    negative ``max_hero`` disables the cap (keep everything). Order and
    non-hero shots are preserved.
    """
    if max_hero < 0:
        return list(shots)
    out: list[Shot] = []
    seen = 0
    for s in shots:
        if s.source in _HERO_SOURCES:
            seen += 1
            if seen > max_hero:
                out.append(s.model_copy(update={"source": "image_kenburns"}))
                continue
        out.append(s)
    return out


async def _probe_duration_s(path: str, *, ffprobe: str = "ffprobe") -> float | None:
    """Return a media file's duration in seconds via ffprobe, or None if it
    can't be read.

    Async (non-blocking) — used to fit the short's visuals to the real narration
    length (issue #867). Best-effort: any failure returns None and the caller
    falls back to the director's durations (today's pad behavior), so a broken
    ffprobe can never crash a render.
    """
    if not path or not os.path.exists(path):
        return None
    try:
        proc = await asyncio.create_subprocess_exec(
            ffprobe,
            "-v",
            "quiet",
            "-print_format",
            "json",
            "-show_format",
            path,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        stdout, _ = await proc.communicate()
        if proc.returncode != 0:
            return None
        fmt = (json.loads(stdout.decode() or "{}") or {}).get("format") or {}
        dur = float(fmt.get("duration", 0.0))
        return dur if dur > 0 else None
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        logger.debug("[SHOT_LIST] narration ffprobe failed for %s: %s", path, describe_exception(exc))
        return None


def _fit_scene_durations(
    shot_durations: list[float],
    narration_dur_s: float,
    *,
    max_shot_s: float,
    min_shot_s: float = 0.0,
    shortfall_hold_s: float | None = None,
    max_scenes: int = 200,
    tail_pad_s: float = 0.0,
    overhang_tolerance_s: float = 1.0,
) -> list[tuple[int, float]]:
    """Lay out ``(shot_index, duration_s)`` pairs so the concat spans the
    narration — the fit for the frozen tail (issue #867) and, with
    ``shortfall_hold_s`` set, for the silent tail (2026-07-31 long-lane fix).

    No-op (returns the director's durations, one pair per shot in order) when the
    narration already fits: the overhang in either direction is within its
    tolerance (``overhang_tolerance_s`` when the narration runs longer — the
    compositor's tail-pad absorbs it; ``shortfall_hold_s`` when the visuals run
    longer — a short outro hold after the voice is deliberate).

    NARRATION LONGER THAN VISUALS (stretch):

    Gentle regime (``scale <= max_shot_s / avg_shot``): pure proportional
    rescale — every shot ×``narration/total`` — which spans the narration in one
    pass and preserves the director's pacing EXACTLY (the ~2s hook stays
    proportionally shortest). ``max_shot_s`` is a cycle-trigger, not a hard
    per-frame clamp, so the single longest shot may run modestly over it here —
    fine visually, and it avoids an ugly sub-second cycled fragment.

    Pathological regime (a large overshoot — the average shot would itself exceed
    the ceiling, e.g. re-rendering an old runaway script): cap each shot at
    ``max_shot_s`` and CYCLE the sequence (repeating visuals at a steady cadence)
    until the narration is filled, so no single image is held absurdly long.
    ``max_scenes`` bounds a pathological fill.

    VISUALS LONGER THAN NARRATION (compress — only when ``shortfall_hold_s`` is
    not None): proportional scale-down aimed at ``narration + shortfall_hold_s``
    (the visuals hold one deliberate beat after the voice stops instead of a
    hard cut), flooring every shot at ``min_shot_s`` so a deep over-plan can't
    compress the hook into a flicker. Floor collisions may leave the total
    modestly over the target — bounded by ``n × min_shot_s``, and strictly
    better than the minutes-long silent tail it replaces (a 300s director plan
    over a ~175s narration was the shape that got the 2026-07 long videos
    rejected). ``None`` (the default) disables compression entirely — the
    pre-fix contract, which every legacy caller keeps.
    """
    n = len(shot_durations)
    total = sum(shot_durations)
    originals = list(enumerate(shot_durations))
    if n == 0 or total <= 0 or narration_dur_s <= 0:
        return originals
    overhang = narration_dur_s - total
    if overhang > overhang_tolerance_s:
        # Stretch: the narration outruns the visuals (the #867 frozen tail).
        scale = narration_dur_s / total
        target = narration_dur_s + max(0.0, tail_pad_s)
        avg = total / n
        if scale <= max_shot_s / avg:
            # Gentle: pure proportional rescale, one pass, exact span, pacing kept.
            return [(i, round(d * scale, 3)) for i, d in enumerate(shot_durations)]
        # Pathological: cap each shot at the ceiling and cycle to fill the narration.
        capped = [min(d * scale, max_shot_s) for d in shot_durations]
        layout: list[tuple[int, float]] = []
        acc = 0.0
        i = 0
        while acc < target - 1e-6 and len(layout) < max_scenes:
            idx = i % n
            dur = capped[idx]
            remaining = target - acc
            if dur >= remaining:
                layout.append((idx, round(remaining, 3)))
                break
            layout.append((idx, round(dur, 3)))
            acc += dur
            i += 1
        return layout
    if shortfall_hold_s is not None:
        # Compress: the visuals outrun the voice (the long-lane silent tail).
        # Trigger only past hold+tolerance so a deliberate outro beat (or a
        # sub-second rounding gap) never churns a re-layout.
        shortfall = -overhang
        if shortfall > shortfall_hold_s + overhang_tolerance_s:
            target = narration_dur_s + max(0.0, shortfall_hold_s)
            scale = target / total
            floor = max(0.0, min_shot_s)
            return [
                (i, round(max(d * scale, floor), 3))
                for i, d in enumerate(shot_durations)
            ]
    return originals


async def render_shot_list(
    *,
    post_id: str,
    shot_list: VideoShotList,
    audio_path: str,
    output_path: str,
    image_gen_url: str,
    site_config: Any,
    pool: Any = None,
    http_client_factory: Any = None,
    width: int = 1920,
    height: int = 1080,
    ambient_path: str | None = None,
    caption_path: str | None = None,
    progress_cb: ProgressCb | None = None,
    narration_fit: bool = False,
    narration_fit_max_shot_s: float = 9.0,
    narration_fit_min_shot_s: float = 0.0,
    narration_fit_hold_s: float | None = None,
    endcard_cta_text: str = "",
    heartbeat_cb: Any = None,
    niche_slug: str | None = None,
    clip_cache_dir: str | None = None,
) -> ShotListRenderResult:
    """Render a full video from a shot list.

    ``clip_cache_dir`` (chat drafting phase 4, ``clip_cache``): reuse every
    cached shot clip whose render inputs still match and render only the
    rest, then store this render's clips there for the next revision.

    Args:
        post_id: For audit_log + temp-dir naming.
        shot_list: Validated ``VideoShotList`` from
            ``posts.video_shot_list`` (or in-memory).
        audio_path: Local path to the video's narration audio, rendered
            from the video's own script by ``media.render_narration``.
        output_path: Where to write the final MP4.
        image_gen_url: Base URL of the image-gen inference server.
        site_config: DI seam — required for Wan2.1 provider config.
        pool: asyncpg pool for audit-log inserts. Optional.
        http_client_factory: ``httpx.AsyncClient`` factory — defaults
            to the real client. Tests inject a mock.
        width: Output frame width. Default 1920 (16:9 long-form). Pass
            1080 for the 9:16 short profile (Gap A — the renderer used
            to hardcode 1920x1080).
        height: Output frame height. Default 1080 (16:9 long-form).
            Pass 1920 for the 9:16 short profile.
        ambient_path: Local path to the ambient music/SFX bed mixed
            under the narration as the soundtrack (#679). ``None`` =
            no soundtrack mix, so the narration plays clean. The
            narration itself rides ``CompositionRequest.narration_track_path``
            (laid full-volume over the whole concat); the ambient bed is
            mixed UNDER it, so passing the narration here too would
            double-use it.
        caption_path: Local path to an SRT/VTT caption track to burn
            into the video (#676 Plan 5). ``None`` = no captions
            (backcompat default — the existing ``video_service.py``
            caller and the Plan-4 render path render without captions).
            When set, it's threaded to ``CompositionRequest.caption_track_path``
            and the compositor burns the subtitles in.
        progress_cb: Optional async callback ``(step: str, pct: int | None)``
            fired once per shot as it renders (``"shot i/N"`` + honest
            position-pct, 1..99). Best-effort — a raising callback never fails
            the render. The Plan-4 media atom wires this to a live_activity
            ``media`` row so the console pulse shows real per-shot progress;
            ``None`` (the default, and the legacy caller) renders silently.
        narration_fit: Fit-to-narration (issue #867 + the 2026-07-31 long-lane
            silent-tail fix). When True and an ``audio_path`` exists, ffprobe
            the narration and lay out the scenes (via ``_fit_scene_durations``)
            to span its ACTUAL duration — so the compositor never clones the
            final frame to cover an overhang (the frozen tail), and — when
            ``narration_fit_hold_s`` is set — the visuals never outlive the
            voice by minutes (the silent tail). Both render atoms opt in;
            default False for the legacy ``video_service`` caller.
        narration_fit_max_shot_s: Per-shot ceiling for the fit rescale — no
            single image is held longer than this; beyond it the shot sequence
            cycles instead of stretching. Lane-appropriate: the short atom
            passes ``video_short_max_shot_seconds`` (9), the long atom
            ``video_long_max_shot_seconds`` (30 — long-form pacing legitimately
            holds a shot 15-30s, so the short ceiling would shred it). Only
            consulted when ``narration_fit``.
        narration_fit_min_shot_s: Per-shot floor for the compression direction —
            no shot is scaled below this when the visuals outrun the voice.
        narration_fit_hold_s: How long the visuals may outlive the voice before
            the fit compresses them (and the outro beat it compresses TO).
            ``None`` disables compression (stretch-only, the pre-fix contract).
        endcard_cta_text: The per-lane spoken CTA outro (the atoms resolve
            ``media.cta.video`` / ``media.cta.video_short``). Non-empty + the
            ``video_endcard_enabled`` switch ⇒ the CTA window renders over a
            branded end-card scene instead of the last content clip (see the
            end-card section above ``_plan_endcard``). ``""`` (the default,
            and every legacy caller) changes nothing. Only consulted when
            ``narration_fit`` is active — the card's timing rides the same
            probed narration duration the fit uses.

    Returns:
        ``ShotListRenderResult`` with file path on success.
    """
    if http_client_factory is None:
        import httpx
        http_client_factory = httpx.AsyncClient

    # Pexels secret + orientation for human/real-world shots. The key is
    # is_secret=true so it MUST come through get_secret (async, DB-backed);
    # orientation follows the shot list's aspect so portrait shorts fetch
    # portrait photos. An empty key just means pexels shots hold over the
    # prior clip rather than image-gen-faking a human (see _render_one_shot).
    pexels_key = ""
    if site_config is not None:
        pexels_key = (await site_config.get_secret("pexels_api_key", "")) or ""
    orientation = "portrait" if shot_list.aspect == "9:16" else "landscape"

    # Per-shot temp dir. Cleaned up unless the operator wants to
    # forensic-debug a failed render (kept on disk on exception).
    work_dir = Path(
        tempfile.mkdtemp(prefix=f"shotlist_{post_id}_", suffix=""),
    )
    logger.info(
        "[SHOT_LIST] rendering post_id=%s — %d shots, total=%.1fs, work_dir=%s",
        post_id, len(shot_list.shots), shot_list.total_duration_s, work_dir,
    )

    qa = _build_qa_config(site_config)
    # A screenplay video (timing="exact") draws its stills from the cast's
    # portraits (poindexter#1141); a blog video keeps the text path untouched.
    reference_ctx = reference_context_for(shot_list)
    if reference_ctx is not None:
        reference_ctx.pool = pool
        from poindexter.services.model_sheets import ensure_turnarounds

        # Each cast member's model sheet, drawn once (a character the story
        # has used before already has one).
        await ensure_turnarounds(list(reference_ctx.cast), site_config=site_config, pool=pool)
    render_kwargs = dict(
        work_dir=work_dir,
        image_gen_url=image_gen_url,
        site_config=site_config,
        http_client_factory=http_client_factory,
        pexels_key=pexels_key,
        orientation=orientation,
        post_id=post_id,
        narration_path=audio_path or None,
        niche_slug=niche_slug,
        heartbeat_cb=heartbeat_cb,
        reference_ctx=reference_ctx,
        canvas=(width, height),
    )

    # Two-pass to stop the image-gen↔vision-model GPU thrash: render every shot
    # (image model resident for the whole pass), then score every fresh frame
    # (vision model resident), then batched keep-best regen of the
    # sub-threshold stochastic shots, then assign outcomes + audit. The old
    # per-shot ``render → score`` loop evicted image-gen on every vision call, so
    # each next render paid a ~133s cold reload. See ``_ShotState``.
    # Cap the per-video hero-shot budget (spec §3.3) — excess generative shots
    # downgrade to image_kenburns so the director over-asking can't serialise a
    # dozen heavy i2v renders. shots_total below still counts the original list.
    max_hero = (
        site_config.get_int("video_hero_shots_max", 3)
        if site_config is not None else 3
    )
    if getattr(shot_list, "timing", "fit") == "exact":
        # A cartoon is animated throughout (Matt, 2026-10-14: "a fully
        # automated cartoon start to finish", not still pans): its own budget,
        # -1 = every shot the director animated.
        max_hero = site_config.get_int("story_max_animated_shots", -1) if site_config is not None else -1
    capped_shots = _cap_hero_shots(list(shot_list.shots), max_hero)
    # Presenter shots: same shape of cap (GPU budget), plus "none at all" when
    # no enabled persona with a portrait is allowed for this niche — the
    # director was told so, this is the safety net.
    from poindexter.services.media_subject_policy import resolve_media_policy

    _presenter_policy = resolve_media_policy(site_config, niche_slug)
    n_presenter = sum(
        1 for _s in capped_shots
        if _s.source == _PRESENTER_SOURCE and not _is_cast_shot(_s)
    )
    if n_presenter and not _presenter_policy.presenter_available:
        emit_finding(
            source="shot_list_renderer",
            kind="presenter_unavailable",
            title=f"{n_presenter} presenter shot(s) downgraded — no presenter for this niche",
            body=(
                f"The shot list for post {post_id} asked for {n_presenter} presenter "
                f"shot(s) but no enabled persona with a portrait is allowed for niche "
                f"{niche_slug!r} (see media_default_persona / niche.<slug>.media.persona "
                "and `poindexter personas`). They render as Ken-Burns stills."
            ),
            severity="warn",
            dedup_key=f"presenter_unavailable:{post_id}",
            extra={"post_id": post_id, "niche_slug": niche_slug or "", "count": n_presenter},
        )
    capped_shots = _cap_presenter_shots(
        capped_shots, _presenter_policy.presenter_max_shots,
        available=_presenter_policy.presenter_available,
    )
    # Every presenter shot one seamless take: no two back to back, nothing after
    # the closing one. The director stage does this before the list is stored;
    # here it also covers lists stored before that rule (and a reviewer that
    # re-introduced either shape). Never adds a face; keeps the stored idx.
    capped_shots = _tidy_presenter_sequence(capped_shots, _presenter_policy)
    # A presenter shot demoted to a still has only its planning note to be drawn
    # from; give it a real subject before anything renders. Not on an "exact"
    # list: a screenplay's intent IS its picture, on purpose.
    if getattr(shot_list, "timing", "fit") != "exact":
        capped_shots = await _write_subjects_for_intent_prompts(
            capped_shots, site_config=site_config, pool=pool, niche_slug=niche_slug,
        )
    # Recurring characters: each prompted shot's ``characters`` get their
    # persona appearance joined into the prompt here, in code, so a cast stays
    # on-model without the director repeating descriptions (poindexter#1135).
    from poindexter.services.character_prompt import apply_character_sheets

    capped_shots = apply_character_sheets(capped_shots, site_config)
    if narration_fit:
        # A show-format list carries its narration line by line: cut on the
        # voice before anything is timed against the plan (presenter windows
        # included).
        capped_shots = await _align_shots_to_lines(
            capped_shots, audio_path=audio_path, caption_path=caption_path,
            site_config=site_config, endcard_cta_text=endcard_cta_text,
            narration_fit_hold_s=narration_fit_hold_s,
        )

    presenter_window_fn = None
    if narration_fit and audio_path and any(
        _s.source == _PRESENTER_SOURCE for _s in capped_shots
    ):
        _probed: dict[str, float | None] = {}

        async def presenter_window_fn(
            shot: Shot, states_so_far: list[_ShotState],
        ) -> tuple[float, float] | None:
            """Where this presenter shot's audio will land after the fit."""
            if "dur" not in _probed:
                _probed["dur"] = await _probe_duration_s(audio_path)
            narration_dur = _probed["dur"]
            if not narration_dur:
                return None
            position = next(
                (i for i, st in enumerate(states_so_far) if st.shot.idx == shot.idx), None,
            )
            if position is None:
                return None
            fit_target, fit_hold, _plan = _endcard_fit_target(
                narration_dur,
                site_config=site_config,
                caption_path=caption_path,
                endcard_cta_text=endcard_cta_text,
                narration_fit_hold_s=narration_fit_hold_s,
            )

            # Every shot's best-known duration feeds the fit: rendered clips
            # as rendered (cli_demo clamps, etc.), everything else as planned
            # — _fit_presenter_to_chunk_budget builds that list.
            def _window_for(durs: list[float]) -> tuple[float, float]:
                return _fitted_shot_window(
                    position, durs, fit_target,
                    max_shot_s=narration_fit_max_shot_s,
                    min_shot_s=narration_fit_min_shot_s,
                    shortfall_hold_s=fit_hold,
                )

            return _fit_presenter_to_chunk_budget(
                position, states_so_far, _window_for, site_config,
            )

    from poindexter.services.video_renderers import clip_cache

    kept = clip_cache.reusable(clip_cache_dir, capped_shots, work_dir)
    fresh = [s for s in capped_shots if s.idx not in kept]
    fresh_states = await _render_pass(
        fresh, render_kwargs=render_kwargs, progress_cb=progress_cb,
        presenter_window_fn=presenter_window_fn,
    ) if fresh else []
    by_idx = {st.shot.idx: st for st in fresh_states}
    # A kept clip is one the operator already watched: final, never rescored
    # or re-rolled (rung "kept").
    states = [
        _ShotState(
            shot=s, is_reused=False, rung="kept",
            result=ShotRenderResult(
                idx=s.idx, source=s.source, success=True,
                clip_path=kept[s.idx][0], duration_s=kept[s.idx][1],
            ),
        ) if s.idx in kept else by_idx[s.idx]
        for s in capped_shots
        if s.idx in kept or s.idx in by_idx
    ]
    if qa.enabled:
        qa = replace(
            qa,
            topic=await _video_topic(pool, post_id),
            narration=_narration_by_shot(
                capped_shots, _read_caption_cues(caption_path),
                narration_s=await _probe_duration_s(audio_path) if audio_path else None,
            ),
        )
    await _score_pass(
        states, qa=qa, site_config=site_config, pool=pool, reference_ctx=reference_ctx,
    )
    await _repair_pass(
        states, qa=qa, site_config=site_config,
        render_kwargs=render_kwargs, pool=pool, reference_ctx=reference_ctx,
    )
    # Topic escalation: in-family retries can't fix a stock query that matched
    # unrelated footage, so a still-off-topic stock shot gets one cross-family
    # attempt as an on-theme AI still (never for human subjects).
    await _escalate_offtopic_stock(
        states, qa=qa, site_config=site_config,
        render_kwargs=render_kwargs, pool=pool, post_id=post_id,
    )
    wordmark = ""
    if site_config is not None:
        wordmark = str(site_config.get("site_name", "") or "").strip()
    await _backfill_pass(
        states, render_kwargs=render_kwargs, site_config=site_config,
        post_id=post_id, width=width, height=height, wordmark=wordmark,
        qa=qa, pool=pool,
    )
    if getattr(shot_list, "timing", "fit") == "exact":
        await _talking_clip_pass(
            states, render_kwargs=render_kwargs, site_config=site_config, pool=pool, post_id=post_id,
        )
    no_fallbacks = _no_fallbacks(reference_ctx, site_config)
    failed = [st for st in states if st.rung == "failed"] if no_fallbacks else []
    if failed:
        names = "; ".join(f"shot {st.shot.idx} ({st.shot.source}): {st.result.error}" for st in failed)
        logger.error("[SHOT_LIST] a cartoon takes no stand-in, and %d shot(s) could not be made: %s", len(failed), names)
        return ShotListRenderResult(
            success=False, shots_total=len(shot_list.shots),
            shots_rendered=sum(1 for st in states if st.result.success),
            error=f"{len(failed)} shot(s) could not be rendered and a cartoon takes no stand-in: {names}"[:1000],
        )
    shot_results = await _finalize_pass(
        states, qa=qa, pool=pool, post_id=post_id, keep_own=no_fallbacks,
    )
    if clip_cache_dir:
        try:
            saved = clip_cache.save(
                clip_cache_dir,
                [(st.shot, res, st.rung) for st, res in zip(states, shot_results, strict=False)],
            )
            logger.info("[SHOT_LIST] kept %d shot clip(s) in %s for revisions", saved, clip_cache_dir)
        except OSError as exc:
            logger.warning("[SHOT_LIST] could not keep shot clips in %s: %s", clip_cache_dir, exc)

    shots_substituted = sum(1 for st in states if st.rung == "substitute")
    shots_carded = sum(1 for st in states if st.rung == "card")

    rendered = [r for r in shot_results if r.success and r.clip_path]
    if not rendered:
        return ShotListRenderResult(
            success=False,
            shots_total=len(shot_list.shots),
            shots_rendered=0,
            shots_substituted=shots_substituted,
            shots_carded=shots_carded,
            error="no shots rendered — director output unrenderable",
        )

    # Build CompositionScenes. The compositor handles Ken Burns for
    # stills (per-scene zoompan via ``ken_burns_enabled``). Scenes are
    # SILENT — the narration is laid over the whole concat via
    # ``CompositionRequest.narration_track_path`` below. Binding the
    # multi-scene narration to scene 0's ``narration_path`` truncated it
    # at the first transition (#media-render-fixes: audio cut off after
    # scene 2). Per-shot narration slicing is a follow-up — the schema's
    # ``narration_offset_s`` field is the seam.
    # Narration-fit (issue #867 + the long-lane silent-tail fix): lay out the
    # scenes to span the ACTUAL narration so the compositor never clones the
    # final frame to cover an overhang (the frozen tail) and the visuals never
    # outlive the voice by minutes (the silent tail — a 300s director plan over
    # a ~175s narration got the 2026-07 long videos rejected). No-op when the
    # narration already fits. Cycling repeats a clip_path — free, no re-render.
    shot_durs = [float(r.duration_s) for r in rendered]
    scene_plan: list[tuple[int, float]] = list(enumerate(shot_durs))
    endcard_scene: CompositionScene | None = None
    if narration_fit and audio_path:
        narration_dur = await _probe_duration_s(audio_path)
        if narration_dur:
            # End-card: carve the CTA window out of the fit target BEFORE
            # fitting, so the content scenes end exactly where the card
            # begins and the total stays narration + hold. The card PNG is
            # rendered FIRST — if it somehow fails (PIL floor, so nearly
            # never), the fit falls back to the plain full-window layout
            # rather than leaving a hole where the card would have been.
            # One planner for the target the content scenes are fitted to,
            # shared with the presenter-window closure above — the presenter
            # speaks the timeline the assembly builds, so both must carve
            # the same end-card window out of the narration.
            fit_target, fit_hold, plan = _endcard_fit_target(
                narration_dur,
                site_config=site_config,
                caption_path=caption_path,
                endcard_cta_text=endcard_cta_text,
                narration_fit_hold_s=narration_fit_hold_s,
            )
            if plan:
                content_target, card_s = plan
                card_path = str(work_dir / "endcard.png")
                # On-theme card first (site gradient + flow motif + brand
                # fonts + operator logo, 2026-08-26); the plain brand card
                # stays the guaranteed floor when it declines.
                from poindexter.services.video_renderers.brand_endcard import (
                    render_endcard,
                )

                card_ok = render_endcard(
                    output_path=card_path,
                    width=width,
                    height=height,
                    wordmark=wordmark,
                    tagline=_resolve_endcard_tagline(site_config),
                    logo_path=str(
                        site_config.get("video_endcard_logo_path", "") or ""
                    ).strip() if site_config is not None else "",
                )
                if not card_ok:
                    card_ok = _render_brand_card(
                        output_path=card_path,
                        width=width,
                        height=height,
                        wordmark=wordmark,
                        tagline=_resolve_endcard_tagline(site_config),
                        # Portrait captions burn middle-center — keep the
                        # wordmark in the upper third so they never
                        # collide; landscape captions sit in the bottom
                        # band, so the wordmark rides just above true
                        # center. On the end-card the brand mark IS the
                        # shot — width/9 vs the ladder card's width/18.
                        wordmark_y_frac=0.30 if height > width else 0.44,
                        wordmark_px=max(48, width // 9),
                    )
                if card_ok:
                    fit_target = content_target
                    fit_hold = 0.0  # content must END where the card begins
                    endcard_scene = CompositionScene(
                        clip_path=card_path,
                        narration_path=None,
                        duration_s=card_s,
                        # A locked-off brand frame — a Ken Burns drift on
                        # the logo reads as a mistake (operator feedback
                        # 2026-08-26).
                        ken_burns=False,
                    )
                    logger.info(
                        "[SHOT_LIST] end-card: content fitted to %.1fs, "
                        "%.1fs branded card covers the CTA tail",
                        content_target, card_s,
                    )
            scene_plan = _fit_scene_durations(
                shot_durs,
                fit_target,
                max_shot_s=narration_fit_max_shot_s,
                min_shot_s=narration_fit_min_shot_s,
                shortfall_hold_s=fit_hold,
            )
            logger.info(
                "[SHOT_LIST] narration-fit: %d shots (%.1fs) -> %d scenes "
                "for %.1fs narration",
                len(rendered),
                sum(shot_durs),
                len(scene_plan),
                narration_dur,
            )
        else:
            logger.info(
                "[SHOT_LIST] narration-fit: ffprobe unreadable for %s, "
                "keeping director durations (compositor tail-pad handles it)",
                audio_path,
            )
    scenes = await _scenes_for_plan(
        scene_plan, rendered, shot_list, width=width, height=height,
        transitions=transition_settings(site_config),
        max_trim_pct=fill_max_trim_pct(site_config),
    )
    if endcard_scene is not None:
        # A SCENE, not a shot: shots_total / shots_carded stay untouched, so
        # the real-source ship gate never counts the deliberate end-card as a
        # fallback failure.
        scenes.append(endcard_scene)

    overlays = await _timed_overlays(
        [st.shot for st in states], scene_plan, rendered,
        caption_path=caption_path, work_dir=work_dir, site_config=site_config,
        width=width, height=height,
    )
    request = CompositionRequest(
        **_score_mix(shot_list, site_config),
        scenes=scenes,
        overlays=overlays,
        # Full-length narration laid over the WHOLE concat at full volume
        # (#media-render-fixes). The compositor overlays this before mixing
        # the ambient bed UNDER it, so the voiceover spans every scene
        # instead of dying at the first transition. None = no narration.
        narration_track_path=audio_path or None,
        # The soundtrack is the AMBIENT bed (#679), NOT the narration. It's
        # mixed under the narration_track_path above. None = clean narration.
        soundtrack_path=ambient_path,
        # SRT/VTT caption track to burn in (#676 Plan 5). None = no captions
        # (backcompat — the legacy video_service caller renders captionless).
        caption_track_path=caption_path,
        output_path=output_path,
        width=width,
        height=height,
        fps=30,
        codec="h264",
        container="mp4",
        metadata={
            "post_id": post_id,
            "renderer": "shot_list_renderer",
            "shot_count": len(scenes),
            "director_model": shot_list.director_model,
            "director_prompt_version": shot_list.director_prompt_version,
        },
    )

    from poindexter.services.media_compositors.ffmpeg_local import FFmpegLocalCompositor

    compositor = FFmpegLocalCompositor(site_config=site_config)
    composition = await compositor.compose(request)

    if not composition.success or not composition.output_path:
        return ShotListRenderResult(
            success=False,
            shots_total=len(shot_list.shots),
            shots_rendered=len(rendered),
            shots_substituted=shots_substituted,
            shots_carded=shots_carded,
            error=(
                f"compositor failed: {composition.error or 'no output_path'}"
            ),
        )

    return ShotListRenderResult(
        success=True,
        output_path=composition.output_path,
        file_size_bytes=composition.file_size_bytes,
        duration_s=composition.duration_s,
        shots_rendered=len(rendered),
        shots_total=len(shot_list.shots),
        shots_substituted=shots_substituted,
        shots_carded=shots_carded,
    )
