"""Is a hand in a presenter clip?

A presenter shot is a talking head, and the operator's rule for it is no hands
in the frame. The speech model is asked for none, and that is not enough: once
the portrait shows the shoulders and chest, it moves the arms it can now see.
The first seven clips drawn from a head-and-shoulders portrait (2026-12-23)
had a hand in three: a fingertip at the bottom edge in two, a full gesture at
chest height in the third. Four frames spot-checked by eye had shown none.

So the clip is measured. The portrait says where the person's skin ends (the
neckline); below that the picture is clothing. Skin-coloured area that turns
up there in any frame is a hand. On those seven clips the four clean ones
read 0.00% and the three with a hand read 0.36%, 1.23% and 13.3%.

A close-up has no neckline to look below: the neck runs off the bottom of the
frame. There the lower part of the frame is watched instead, everywhere the
portrait does not already show skin (the hair and jacket either side of the
neck). A hand that came in beside the neck shipped in two Shorts before that
was checked. On the 40 close-up runs in the Shorts on disk (2026-12-28) those
two read 12.9% and 14.2%, and the other 38 read 0.07% or less.

What this cannot judge, it does not judge: a portrait that is skin across the
whole bottom of the frame leaves nowhere to watch, and a portrait with no skin
tone in it gives no neckline at all. Both come back ``applicable=False`` and the clip is taken as drawn. The skin
test is a colour range, so a costume in a skin tone reads the same way.

Pillow only, on small frames: no GPU and no model.
"""

from __future__ import annotations

import asyncio
import glob
import os
import tempfile
from dataclasses import dataclass
from typing import Any

from poindexter.services.logger_config import get_logger
from poindexter.utils.exception_format import describe_exception

logger = get_logger(__name__)

# Frames are read at this width and rate. At 5 a second a fingertip that was
# up for a quarter of a second fell between two frames; at 10 it does not.
PROBE_WIDTH = 240
PROBE_FPS = 10.0
# The watched area starts this far (of the frame's height) below the portrait's
# lowest skin, so a nod or a breath does not carry the neck into it.
NECKLINE_MARGIN = 0.08
# A row is skin when at least this share of its width is.
_ROW_SKIN_SHARE = 0.02
# Below this much skin in the whole portrait there is no neckline to find.
_MIN_REFERENCE_SKIN = 0.01
# With less than this much of the frame below the neckline there is nothing to watch.
_MIN_WATCHED_SHARE = 0.05
# In a close-up, the watched area starts this far down the frame...
_CLOSE_UP_TOP = 0.75
# ...and keeps this far (of the frame's width) from the portrait's own skin, so
# a turn of the head does not carry the neck into it.
_CLOSE_UP_MARGIN = 0.06
# Room left above the highest skin when the bottom of a clip is cut away.
CROP_PAD = 0.02


@dataclass(frozen=True)
class HandsReading:
    """What was seen below the neckline over a clip's frames."""

    applicable: bool
    worst_pct: float = 0.0  # most skin in the watched area in any frame, % of that area
    at_s: float = 0.0  # when that frame is
    top: float = 1.0  # highest that skin reached, 0 (top of frame) to 1 (none)
    neckline: float = 1.0  # where the portrait's own skin ends

    def crop_needed(self) -> float:
        """Share of the frame's height to cut from the bottom to lose the hand."""
        return 0.0 if self.top >= 1.0 else min(1.0, (1.0 - self.top) + CROP_PAD)


def _lut(low: int, high: int) -> list[int]:
    return [255 if low <= v <= high else 0 for v in range(256)]


_Y_LUT = _lut(71, 255)
_CB_LUT = _lut(77, 127)
_CR_LUT = _lut(135, 175)


def skin_mask(image: Any) -> Any:
    """An ``L`` image, 255 where ``image`` is skin-coloured."""
    from PIL import ImageChops

    y, cb, cr = image.convert("YCbCr").split()
    return ImageChops.multiply(y.point(_Y_LUT), ImageChops.multiply(cb.point(_CB_LUT), cr.point(_CR_LUT)))


def _share(mask: Any) -> float:
    width, height = mask.size
    return mask.histogram()[255] / float(width * height) if width and height else 0.0


def neckline_of(reference: Any) -> float | None:
    """Where the portrait's skin ends, as a share of its height. ``None`` when
    it shows too little skin to tell."""
    from PIL import Image

    mask = skin_mask(reference)
    if _share(mask) < _MIN_REFERENCE_SKIN:
        return None
    width, height = mask.size
    # One column, each pixel the mean of its row.
    rows = list(mask.resize((1, height), Image.Resampling.BOX).getdata())
    skin_rows = [i for i, v in enumerate(rows) if v >= 255 * _ROW_SKIN_SHARE]
    return (skin_rows[-1] + 1) / float(height) if skin_rows else None


def _beside_the_neck(reference: Any) -> Any | None:
    """For a portrait whose skin runs off the bottom: an ``L`` image, 255 where a
    clip should show no skin. ``None`` when that leaves too little to watch."""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter

    width, height = reference.size
    own_skin = skin_mask(reference).filter(ImageFilter.MaxFilter(int(width * _CLOSE_UP_MARGIN) * 2 + 1))
    lower = Image.new("L", (width, height), 0)
    ImageDraw.Draw(lower).rectangle((0, int(round(height * _CLOSE_UP_TOP)), width, height), fill=255)
    watched = ImageChops.multiply(lower, ImageChops.invert(own_skin))
    return watched if _share(watched) >= _MIN_WATCHED_SHARE else None


def read_frames(frames: list[Any], reference: Any | None = None, *, fps: float = PROBE_FPS) -> HandsReading:
    """Read a clip's frames (PIL images, in order) against its portrait.

    ``reference`` is the portrait fitted to the frame; without one the first
    frame stands in, which is blind to a hand that is already up when the clip
    starts.
    """
    from PIL import ImageChops

    if not frames:
        return HandsReading(applicable=False)
    width, height = frames[0].size
    neckline = neckline_of(reference if reference is not None else frames[0])
    if neckline is None:
        return HandsReading(applicable=False)
    top_px = int(round(height * min(1.0, neckline + NECKLINE_MARGIN)))
    beside = None
    if height - top_px < height * _MIN_WATCHED_SHARE:
        # A close-up. Only the portrait can say which skin is its own.
        beside = _beside_the_neck(reference) if reference is not None else None
        if beside is None:
            return HandsReading(applicable=False, neckline=neckline)
        top_px = int(round(height * _CLOSE_UP_TOP))
    worst, worst_i, highest = 0.0, 0, 1.0
    for i, frame in enumerate(frames):
        # The mask is read as it is. Eroding it to drop speckle also dropped a
        # fingertip three pixels wide, and clean clips read 0.00% without it.
        skin = skin_mask(frame)
        if beside is not None:
            skin = ImageChops.multiply(skin, beside)
        band = skin.crop((0, top_px, width, height))
        share = _share(band)
        if share > worst:
            worst, worst_i = share, i
        box = band.getbbox()
        if box is not None:
            highest = min(highest, (top_px + box[1]) / float(height))
    return HandsReading(
        applicable=True, worst_pct=round(worst * 100.0, 3), at_s=round(worst_i / fps, 2) if fps > 0 else 0.0,
        top=round(highest, 4), neckline=round(neckline, 4),
    )


def fit_reference(reference_path: str, size: tuple[int, int]) -> Any | None:
    """The portrait as the speech model frames it: scaled to cover, cut about its centre."""
    from PIL import Image, ImageOps

    try:
        with Image.open(reference_path) as raw:
            return ImageOps.fit(raw.convert("RGB"), size, Image.Resampling.BILINEAR, centering=(0.5, 0.5))
    except Exception as exc:  # noqa: BLE001 — the first frame stands in
        logger.warning("[presenter_hands] portrait %s could not be read: %s", reference_path, describe_exception(exc))
        return None


async def probe_clip(clip_path: str, *, reference_path: str | None = None) -> HandsReading | None:
    """Read ``clip_path``. ``None`` when its frames could not be had: the caller
    takes the clip as drawn rather than hold a render up for a check."""
    from PIL import Image

    try:
        with tempfile.TemporaryDirectory(prefix="presenter_hands_") as tmp:
            proc = await asyncio.create_subprocess_exec(
                "ffmpeg", "-loglevel", "error", "-y", "-i", clip_path,
                "-vf", f"fps={PROBE_FPS},scale={PROBE_WIDTH}:-2", os.path.join(tmp, "f_%04d.png"),
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
            )
            await proc.communicate()
            paths = sorted(glob.glob(os.path.join(tmp, "f_*.png")))
            if proc.returncode != 0 or not paths:
                logger.warning("[presenter_hands] no frames from %s", clip_path)
                return None
            frames = []
            for path in paths:
                with Image.open(path) as frame:
                    frames.append(frame.convert("RGB"))
        reference = fit_reference(reference_path, frames[0].size) if reference_path else None
        return read_frames(frames, reference)
    except Exception as exc:  # noqa: BLE001 — a check that cannot run never fails a render
        logger.warning("[presenter_hands] could not read %s: %s", clip_path, describe_exception(exc))
        return None


async def crop_bottom(clip_path: str, output_path: str, share: float, *, width: int, height: int) -> bool:
    """Write ``clip_path`` with the bottom ``share`` of its height cut away.

    The same share comes off the sides, half each, so the picture keeps its
    shape and the head stays centred; the result is scaled back to
    ``width`` x ``height``. Any sound in the clip is kept.
    """
    keep = max(0.1, min(1.0, 1.0 - share))
    crop = f"crop=trunc(iw*{keep:.4f}/2)*2:trunc(ih*{keep:.4f}/2)*2:(iw-ow)/2:0,scale={int(width)}:{int(height)}"
    try:
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-loglevel", "error", "-y", "-i", clip_path, "-vf", crop,
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p", "-c:a", "copy",
            output_path,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
        )
        await proc.communicate()
    except Exception as exc:  # noqa: BLE001 — the caller goes to the next remedy
        logger.warning("[presenter_hands] crop of %s raised: %s", clip_path, describe_exception(exc))
        return False
    return proc.returncode == 0 and os.path.exists(output_path) and os.path.getsize(output_path) > 0


__all__ = [
    "CROP_PAD",
    "HandsReading",
    "NECKLINE_MARGIN",
    "crop_bottom",
    "fit_reference",
    "neckline_of",
    "probe_clip",
    "read_frames",
    "skin_mask",
]
