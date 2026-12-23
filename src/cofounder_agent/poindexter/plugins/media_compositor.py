"""MediaCompositor — assemble scenes / audio / captions into a
finished media file.

The video pipeline's ``stitch`` Stage drives a media compositor to
turn:

  - per-scene visual clips (from VideoProvider / ImageProvider+KB),
  - per-scene narration audio (from TTSProvider),
  - a soundtrack track (from AudioGenProvider),
  - optional caption overlays (from CaptionProvider),

…into one publishable MP4. That work is "outside Poindexter" — it
calls a local ffmpeg binary or, in a future world, a cloud
encoder (Mux, Cloudinary, AWS MediaConvert). Wrapping it as a
Protocol keeps that swap cheap.

Two implementation styles in mind:

- **Local-binary compositors** (ffmpeg via subprocess) — talk to a
  process on the host. Cost is electricity; ``is_local=True`` on
  the cost-guard record. Default first-line implementation.
- **Cloud compositors** (Mux, Cloudinary, AWS MediaConvert) —
  upload inputs, queue a render job, poll for completion, fetch
  output. Cost is dollars; ``is_local=False``. Useful at scale or
  when the operator wants HEVC / AV1 transcoding the local box
  isn't sized for.

Register a MediaCompositor via ``pyproject.toml``:

.. code:: toml

    [project.entry-points."poindexter.media_compositors"]
    ffmpeg_local = "poindexter.services.media_compositors.ffmpeg_local:FFmpegLocalCompositor"

Per-install config lives in
``app_settings.plugin.media_compositor.<name>`` —
binary path, default video / audio codec, target bitrate,
hardware-acceleration toggles, cloud-API credentials, etc.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, runtime_checkable


@dataclass
class CompositionScene:
    """One scene the compositor will stitch into the output.

    Attributes:
        clip_path: Local filesystem path to the visual clip MP4
            (or PNG/JPG sequence — composition adapters render
            stills via Ken-Burns themselves).
        narration_path: Local path to the per-scene narration
            audio (typically TTSProvider output). ``None`` skips
            narration on this scene.
        duration_s: Target duration of this scene in the final
            output. The compositor extends or truncates the clip
            to match. ``0`` means "use the clip's native
            duration."
        caption_text: Optional plain text shown as a burned-in
            caption during this scene. Use a CaptionProvider for
            full SRT/VTT timing — this field is for one-off
            overlays.
        ken_burns: Per-scene Ken Burns override for still images.
            ``None`` (default) follows the compositor's global
            ``ken_burns_enabled`` setting; ``False`` forces a
            locked-off static hold (the branded end-card — a
            drifting brand frame reads as a mistake, 2026-08-26
            operator feedback); ``True`` forces motion on even
            when the global is off.
        ken_burns_variant: Pin which Ken Burns motion this still gets,
            overriding the by-index rotation. The rotation is blind to what
            the picture SHOWS, so an image composed down a corridor to a
            central vanishing point can be handed the drift-to-a-corner
            variant and pan away from the very thing it is looking at
            (operator feedback 2026-09-23). The caller knows the prompt;
            the compositor does not. ``None`` keeps the rotation.
        hold_last_frame: For a VIDEO clip shorter than ``duration_s``,
            hold the final frame for the remainder instead of looping
            the clip from the start. A loop restarts a talking head
            mid-sentence (2026-09-17) and plays a hero clip several times
            over (2026-09-23), so the shot-list renderer never hands the
            compositor a clip to loop: it plays each short clip once and
            continues on its final frame as a separate still scene
            (``shot_list_renderer._scenes_for_plan``). Stills are unaffected
            (they are already a held frame).
        transition_in / transition_s: how the scene comes in from the one
            before it (see the fields). The first scene's is ignored.
    """

    clip_path: str
    narration_path: str | None = None
    duration_s: float = 0.0
    caption_text: str = ""
    ken_burns: bool | None = None
    hold_last_frame: bool = False
    ken_burns_variant: int | None = None
    # How this scene comes in from the one before it: "" is a hard cut,
    # "dissolve" a crossfade, "fade_black" a dip through black, over
    # ``transition_s`` seconds centred on the cut. The compositor holds the
    # frames either side of the cut to make the overlap, so the total length
    # (and everything timed to it: narration, captions, lip-sync) is unchanged.
    transition_in: str = ""
    transition_s: float = 0.0


@dataclass
class CompositionOverlay:
    """A transparent image laid over the finished cut for a stretch of it.

    ``path`` is a PNG the size of the output frame, transparent wherever the
    picture should show through. It is on screen from ``start_s`` to ``end_s``
    of the final timeline, fading in over ``fade_s``. Used for a format
    Short's lower thirds and spec labels (``services/short_graphics.py``),
    which have to sit on the timeline, not on a shot: a label drawn into a
    still would zoom and drift with it.
    """

    path: str
    start_s: float
    end_s: float
    fade_s: float = 0.25


@dataclass
class CompositionRequest:
    """Inputs to one composition job. Compositors read this
    dataclass instead of taking a long kwargs list."""

    scenes: list[CompositionScene]
    # Full-length narration laid over the WHOLE concatenated video at full
    # volume (the soundtrack/ambient, if any, is mixed UNDER it). This is the
    # correct home for voiceover that spans every scene — the per-scene
    # ``CompositionScene.narration_path`` only covers its own scene's duration,
    # so binding a multi-scene narration to scene 0 truncated it at the first
    # transition (#media-render-fixes). ``None`` = no full-length narration.
    narration_track_path: str | None = None
    soundtrack_path: str | None = None
    caption_track_path: str | None = None
    output_path: str = ""
    width: int = 1920
    height: int = 1080
    fps: int = 30
    codec: str = "h264"
    container: str = "mp4"
    soundtrack_dbfs: float = -18.0
    # Duck the soundtrack under the narration (sidechain-compressed by it):
    # the music plays at ``soundtrack_dbfs`` where nobody speaks and drops
    # under each line. Off = one constant level, the blog videos' bed.
    soundtrack_duck: bool = False
    # Laid over the picture after the scenes are joined and before captions
    # are burned, so captions stay on top. Empty = the cut as before.
    overlays: list[CompositionOverlay] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class CompositionResult:
    """Outcome of one composition job.

    Attributes:
        success: True when the compositor wrote a complete output
            file. False on subprocess failure, OOM, codec
            unavailable, etc.
        output_path: Local path the finished file was written to.
            ``None`` on failure.
        duration_s: Actual duration of the output in seconds.
        width, height, fps: Verified physical attributes of the
            output (post-encode), not the requested ones.
        codec: Verified container/codec combination.
        file_size_bytes: Output size on disk.
        error: Human-readable failure summary. ``None`` on
            success.
        cost_usd: Cloud-compositor billing for this job. ``0.0``
            for local compositors.
        electricity_kwh: Local compositors compute this from
            CPU+GPU watts × encode duration. Cloud compositors
            estimate from input duration × a per-codec average.
        metadata: Free-form per-compositor extras (FFmpeg log
            tail, cloud job ID, encoder version, etc.).
    """

    success: bool
    output_path: str | None = None
    duration_s: float = 0.0
    width: int = 0
    height: int = 0
    fps: int = 0
    codec: str = ""
    file_size_bytes: int = 0
    error: str | None = None
    cost_usd: float = 0.0
    electricity_kwh: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)


@runtime_checkable
class MediaCompositor(Protocol):
    """Stitch scenes + audio + captions into a finished media file.

    Implementations MUST:

    1. Read their config from ``site_config.get`` /
       ``site_config.get_secret`` under
       ``plugin.media_compositor.<self.name>.*``. Never from env.
    2. Validate every input file exists and is readable BEFORE
       starting the encode — long encodes that fail at minute 9
       because a TTS file was missing are pure waste.
    3. Route every outbound call (cloud upload, cloud render API)
       through the cost-guard with
       ``provider=f"compositor.{self.name}"``.
    4. Set ``is_local`` on cost_guard records correctly: True for
       ffmpeg / local-encoder compositors, False for cloud
       services.

    Attributes:
        name: Compositor name. Matches the entry_point key
            (``"ffmpeg_local"``, ``"mux"``, etc.).
        supports_burned_captions: True when the compositor can
            burn caption text into the visual stream. Compositors
            that only support sidecar SRT/VTT files return False
            and the calling Stage routes captions through a
            separate track instead.
        supported_codecs: Codec identifiers the compositor can
            output (``"h264"``, ``"hevc"``, ``"vp9"``, ``"av1"``).
            Used for capability negotiation when the operator
            requests a codec the default compositor can't handle.
    """

    name: str
    supports_burned_captions: bool
    supported_codecs: tuple[str, ...]

    async def compose(
        self,
        request: CompositionRequest,
        **kwargs: Any,
    ) -> CompositionResult:
        """Render the composition described by ``request``.

        Long-running. Caller awaits to completion; no progress
        callback in V0 (add when a real consumer needs it).

        Compositors MUST NOT raise on a recoverable error —
        return ``success=False`` with ``error`` populated. Raise
        only on programmer error (bad request shape).
        """
        ...

    async def probe(
        self,
        media_path: str,
    ) -> dict[str, Any]:
        """Inspect a media file and return its physical attributes.

        Used by callers that received a media file from another
        Stage and want to know its duration / dimensions before
        deciding what to do with it (e.g., the upload Stage
        rejects a 9:16 short that exceeds 60s).

        Return shape (compositors MUST populate at least the
        first three when the data is available):

            {
                "duration_s": float,
                "width": int,
                "height": int,
                "fps": float,
                "codec": str,
                "container": str,
                "file_size_bytes": int,
                ...
            }
        """
        ...

    def supports(
        self,
        *,
        codec: str,
        container: Literal["mp4", "webm", "mov", "mkv"],
    ) -> bool:
        """Capability check used by the dispatch layer when
        multiple compositors are registered.

        Default implementation should compare ``codec`` against
        :attr:`supported_codecs` and accept a small documented
        set of containers.
        """
        ...
