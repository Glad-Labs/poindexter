"""Tests for ``services/video_renderers/shot_list_renderer.py``.

Glad-Labs/glad-labs-stack#649 PR 2 — the director-driven renderer that
turns a ``VideoShotList`` into an MP4 by composing per-shot clips and
running them through ``FFmpegLocalCompositor``.
"""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from poindexter.schemas.video_shot_list import Shot, VideoShotList
from poindexter.services.video_renderers.shot_list_renderer import (
    ShotListRenderResult,
    _render_one_shot,
    render_shot_list,
)


@pytest.fixture(autouse=True)
def _neutralize_image_gen_ready_wait():
    """The still phase now polls image-gen /health before rendering shots
    (poindexter#992 — the hero phase exits image-gen, so the next render's
    stills raced its cold boot and 7 of 11 shots substituted recycled art).
    Unpatched, every render-pass test would attempt real HTTP for up to the
    90s budget; tests asserting the wait re-patch locally."""
    from unittest.mock import AsyncMock as _AsyncMock

    with patch(
        "poindexter.services.video_renderers.shot_list_renderer._wait_image_gen_ready",
        _AsyncMock(return_value=True),
    ):
        yield


@pytest.fixture(autouse=True)
def _neutralize_live_vram_probe():
    """Same hermeticity contract as the waits above, for the adaptive hero
    plate. ``_fit_hero_dims_to_free_vram`` asks the wan server for live free
    VRAM before sizing the plate, so unpatched these tests read the REAL GPU
    — and the dimension assertions (``832x480``) then hold only while the card
    happens to be idle.

    That is not hypothetical: on 2026-08-10 a hero render was in flight, the
    live read returned ~4.5GB free, the plate correctly stepped down to
    704x400, and `test_wan21_calls_provider_with_image_path` failed with
    `assert 704 == 832` — blocking an unrelated PR. The CI runners are
    containers on the operator box, so they see that same busy card.

    Returning an ample reading keeps the full plate (what these tests assert)
    without touching the network, and skips the 4-sample fallback loop.
    Tests about the ladder itself live in test_hero_vram_choreography.py.
    """
    from unittest.mock import AsyncMock as _AsyncMock

    with patch(
        "poindexter.services.video_renderers.shot_list_renderer._live_free_vram_gb",
        _AsyncMock(return_value=40.0),
    ):
        yield


@pytest.fixture(autouse=True)
def _neutralize_wan_ready_wait():
    """The hero phase now polls wan /health before animating (#899
    reliability half). Unpatched, every hero-phase test would attempt real
    HTTP for up to the 90s budget — same hermeticity contract as the wan
    unload fixture below; tests asserting the wait re-patch locally."""
    from unittest.mock import AsyncMock as _AsyncMock

    with patch(
        "poindexter.services.video_renderers.shot_list_renderer._wait_wan_ready",
        _AsyncMock(return_value=True),
    ):
        yield


@pytest.fixture(autouse=True)
def _neutralize_unload_settles():
    """Skip the post-unload settle waits.

    The reclaim helpers sleep a few seconds after asking image-gen / wan to
    unload, giving the driver time to actually return the VRAM before the next
    load starts. That is load-bearing in production and pure wall-clock cost
    under test: ~6s per render-path test, ~52s across this file, for behaviour
    no test here asserts (the unload CALLS are already stubbed above, and the
    tests that assert unload ordering live in test_hero_vram_choreography.py).

    Patching `asyncio.sleep` on the module rather than the helpers keeps the
    real reclaim code path — ordering, best-effort excepts, settings reads —
    exercised; only the waiting is removed.
    """
    from unittest.mock import AsyncMock as _AsyncMock

    with patch(
        "poindexter.services.video_renderers.shot_list_renderer.asyncio.sleep",
        _AsyncMock(),
    ):
        yield


@pytest.fixture(autouse=True)
def _neutralize_reclaim_rungs(monkeypatch):
    """Every GPU reclaim rung the render pass can fire is an AsyncMock here.

    A render pass hard-unloads wan and frees ComfyUI before its stills
    (`_clear_wan_for_stills`, poindexter#966) and hard-unloads image-gen before
    a hero clip (`_clear_image_gen_for_hero`). Each is a REAL POST to a sidecar
    addressed by its compose service name, absorbed by a best-effort except, so
    an unpatched test stays green while it reaches the network.

    This fixture used to name two rungs, wan and ComfyUI. The image-gen rung it
    missed sent ~11 `POST /unload {"hard": true}` per CI job to the PRODUCTION
    image-gen server, because the self-hosted runner sits on the live compose
    network. That ran until 2026-09-25 and made image-gen exit at least 9 times
    in 30 days. The rung list is now derived from the scheduler
    (tests/unit/_gpu_isolation.py). Tests asserting an unload re-patch it
    locally; the innermost patch wins."""
    from tests.unit._gpu_isolation import make_reclaim_rungs_inert

    make_reclaim_rungs_inert(monkeypatch)


@pytest.fixture(autouse=True)
def _neutralize_card_clear(monkeypatch):
    """The repair pass clears the card before every image-gen-family re-roll
    (``_ready_card_for_escalation``: ComfyUI /free, Ollama evict, chatterbox /
    RIFE unload, image-gen /health). Unpatched, a render-check test that fails
    a shot would evict the REAL Ollama models on the operator box, where the
    CI runners live. Tests asserting the clear re-patch locally.

    ``monkeypatch``, not ``patch()``: the escalation tests re-patch this same
    name with ``monkeypatch``, which the conftest's autouse fixtures set up
    BEFORE this one, so it tears down AFTER. It then restored the value it had
    recorded (this fixture's mock) over the real function, and every later
    test in the process got the mock: in CI, the choreography test calling
    ``_ready_card_for_escalation`` directly. One monkeypatch undoes in order."""
    from unittest.mock import AsyncMock as _AsyncMock

    from poindexter.services.video_renderers import shot_list_renderer as _slr

    monkeypatch.setattr(_slr, "_ready_card_for_escalation", _AsyncMock())


def _build_shot_list(shots: list[Shot]) -> VideoShotList:
    """Convenience: wrap shots in a valid VideoShotList."""
    total = sum(s.duration_s for s in shots)
    return VideoShotList(
        version=1,
        total_duration_s=total,
        shots=shots,
        director_model="ollama/test-model",
        director_prompt_version="v1",
        director_decided_at=datetime.now(timezone.utc),
    )


class TestRenderOneShot:
    """Per-source shot rendering dispatches to the right backend."""

    @pytest.mark.asyncio
    async def test_image_kenburns_calls_image_gen_with_correct_body(self, tmp_path):
        """The image-gen render must POST {'prompt': ..., 'negative_prompt': ...}
        to ``/generate`` and OMIT steps / guidance_scale so the server's
        per-model registry drives them (z_image_turbo wants 9 / CFG0;
        hardcoding image-gen model settings blew the render past the timeout).
        Wan21's wrong-body 422 issue should never resurface here."""
        shot = Shot(
            idx=0,
            duration_s=5.0,
            intent="opening shot",
            source="image_kenburns",
            prompt="a clean modern desk with a monitor",
            kenburns_zoom=(1.0, 1.2),
            narration_offset_s=0.0,
        )

        # Mock the image-gen response with image bytes content-type.
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.headers = {"content-type": "image/png"}
        mock_resp.content = b"fake-png-bytes"

        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.post = AsyncMock(return_value=mock_resp)

        def _factory(*args, **kwargs):
            return mock_client

        result = await _render_one_shot(
            shot,
            prior_clip=None,
            work_dir=tmp_path,
            image_gen_url="http://image-gen:9836",
            site_config=None,
            http_client_factory=_factory,
        )

        assert result.success is True
        assert result.clip_path is not None
        assert result.clip_path.endswith(".png")

        # Verify the image-gen POST body shape — must include 'prompt' and
        # 'negative_prompt', NOT image_paths / audio_path / ken_burns.
        call_kwargs = mock_client.post.call_args.kwargs
        body = call_kwargs.get("json")
        assert body is not None
        assert body["prompt"] == "a clean modern desk with a monitor"
        assert "negative_prompt" in body
        assert "image_paths" not in body
        assert "audio_path" not in body
        assert "ken_burns" not in body
        # Params omitted — server's per-model registry drives them (z_image_turbo).
        assert "steps" not in body
        assert "guidance_scale" not in body

    @pytest.mark.asyncio
    async def test_image_gen_render_timeout_comes_from_site_config(self, tmp_path):
        """The image-gen render timeout is read from image_render_timeout_seconds so a
        cold Z-Image load (~133s) survives — not a hardcoded 60s cap."""
        from poindexter.services.site_config import SiteConfig

        shot = Shot(
            idx=0,
            duration_s=5.0,
            intent="opening shot",
            source="image_kenburns",
            prompt="a clean modern desk",
            kenburns_zoom=(1.0, 1.2),
            narration_offset_s=0.0,
        )
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.headers = {"content-type": "image/png"}
        mock_resp.content = b"fake-png-bytes"
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.post = AsyncMock(return_value=mock_resp)

        captured: dict = {}

        def _factory(*args, **kwargs):
            captured["timeout"] = kwargs.get("timeout")
            return mock_client

        sc = SiteConfig(initial_config={"image_render_timeout_seconds": "234"})
        await _render_one_shot(
            shot,
            prior_clip=None,
            work_dir=tmp_path,
            image_gen_url="http://image-gen:9836",
            site_config=sc,
            http_client_factory=_factory,
        )
        # httpx.Timeout(read) reflects the configured value, not the 60s default.
        assert captured["timeout"] is not None
        assert captured["timeout"].read == 234.0

    @pytest.mark.asyncio
    async def test_wan21_calls_provider_with_image_path(self, tmp_path):
        """A hero shot (wan21/generative) renders its image-gen still first, then
        routes through ``Wan21Provider.fetch`` with that still as ``image_path``
        (i2v conditioning). This pins the 422 fix too: the body MUST NOT carry
        the old slideshow fields image_paths/audio_path/ken_burns."""
        import poindexter.services.video_renderers.shot_list_renderer as mod

        shot = Shot(
            idx=0,
            duration_s=5.0,
            intent="dynamic transition",
            source="wan21",
            prompt="abstract glowing data particles",
            narration_offset_s=0.0,
        )

        # Spy on Wan21Provider.fetch — capture the config dict so we
        # can assert no slideshow fields leaked in.
        from poindexter.services.video_providers import wan2_1 as wan21_mod

        captured_config: dict = {}

        async def _fake_fetch(self, prompt, config):
            captured_config.update(config)
            # Materialise an output file the way the real provider would.
            output = config.get("output_path", "")
            if output:
                with open(output, "wb") as f:
                    f.write(b"\x00\x00\x00\x18ftypisom" + b"fake_mp4")
            return [MagicMock(file_path=output)]

        async def _fake_image_gen(*, prompt, output_path, **kw):
            with open(output_path, "wb") as f:
                f.write(b"\x89PNG")
            return True

        with patch.object(wan21_mod.Wan21Provider, "fetch", _fake_fetch), \
                patch.object(mod, "_render_image_gen_image", _fake_image_gen):
            result = await _render_one_shot(
                shot,
                prior_clip=None,
                work_dir=tmp_path,
                image_gen_url="http://image-gen:9836",
                site_config=None,
                http_client_factory=AsyncMock,
            )

        assert result.success is True
        assert result.clip_path is not None
        assert result.clip_path.endswith(".mp4")

        # The provider config carries duration + output_path + the i2v init
        # image. It must NOT carry image_paths / audio_path / ken_burns —
        # that was the 2026-05-26 422-causing body.
        assert "output_path" in captured_config
        assert "duration_s" in captured_config
        assert captured_config["duration_s"] <= 5  # wan-server 121-frame cap
        assert captured_config["image_path"].endswith(".png")  # i2v init still
        # Hero geometry rides the config — TI2V-5B's 480P@24 working range
        # (landscape lane, no site_config → code defaults). 720P was the
        # default until poindexter#992: it peaked ~25-26GB and OOM'd against
        # a single co-resident on a 32GB card.
        assert captured_config["width"] == 832
        assert captured_config["height"] == 480
        assert captured_config["fps"] == 24
        assert "image_paths" not in captured_config
        assert "audio_path" not in captured_config
        assert "ken_burns" not in captured_config

    @pytest.mark.asyncio
    async def test_wan21_caps_duration_at_five_seconds(self, tmp_path):
        """Director-specified durations beyond 5s get capped — the
        wan-server truncates at 121 frames (~5s @ 24fps), so a longer ask
        comes back short and loop-fills with a visible jump cut."""
        shot = Shot(
            idx=0,
            duration_s=10.0,
            intent="long shot",
            source="wan21",
            prompt="prompt text",
            narration_offset_s=0.0,
        )

        import poindexter.services.video_renderers.shot_list_renderer as mod
        from poindexter.services.video_providers import wan2_1 as wan21_mod

        captured_config: dict = {}

        async def _fake_fetch(self, prompt, config):
            captured_config.update(config)
            with open(config["output_path"], "wb") as f:
                f.write(b"fake")
            return [MagicMock(file_path=config["output_path"])]

        async def _fake_image_gen(*, prompt, output_path, **kw):
            with open(output_path, "wb") as f:
                f.write(b"\x89PNG")
            return True

        with patch.object(wan21_mod.Wan21Provider, "fetch", _fake_fetch), \
                patch.object(mod, "_render_image_gen_image", _fake_image_gen):
            await _render_one_shot(
                shot,
                prior_clip=None,
                work_dir=tmp_path,
                image_gen_url="http://image-gen:9836",
                site_config=None,
                http_client_factory=AsyncMock,
            )

        assert captured_config["duration_s"] == 5

    @pytest.mark.asyncio
    async def test_generative_animates_image_gen_still(self, tmp_path):
        """Piece 4: a ``generative`` hero shot renders the stylized image-gen still
        first, then animates it into a clip — the success path returns the
        .mp4."""
        import poindexter.services.video_renderers.shot_list_renderer as mod

        shot = Shot(idx=0, duration_s=5.0, intent="hero", source="generative",
                    prompt="neon GPU die, cyberpunk", narration_offset_s=0.0)

        async def _fake_image_gen(*, prompt, output_path, **kw):
            with open(output_path, "wb") as f:
                f.write(b"\x89PNG")
            return True

        async def _fake_clip(*, prompt, output_path, image_path, duration_s,
                             site_config, **kw):
            assert image_path and image_path.endswith(".png")  # the i2v init still
            with open(output_path, "wb") as f:
                f.write(b"MP4")
            return True, ""

        with patch.object(mod, "_render_image_gen_image", _fake_image_gen), \
                patch.object(mod, "_render_generative_clip", _fake_clip):
            result = await _render_one_shot(
                shot, prior_clip=None, work_dir=tmp_path, image_gen_url="http://x",
                site_config=None, http_client_factory=AsyncMock)

        assert result.success is True
        assert result.clip_path.endswith(".mp4")

    @pytest.mark.asyncio
    async def test_generative_falls_back_to_still_on_clip_miss(self, tmp_path):
        """When i2v produces no clip, fall back to the image-gen still (the
        compositor Ken-Burns it) and emit a ``hero_render_fallback`` finding —
        NOT a holdover of the prior clip."""
        import poindexter.services.video_renderers.shot_list_renderer as mod

        shot = Shot(idx=1, duration_s=5.0, intent="hero", source="generative",
                    prompt="neon GPU die", narration_offset_s=0.0)
        findings: list[dict] = []

        async def _fake_image_gen(*, prompt, output_path, **kw):
            with open(output_path, "wb") as f:
                f.write(b"\x89PNG")
            return True

        async def _fake_clip(**kw):
            return False, "i2v miss"

        with patch.object(mod, "_render_image_gen_image", _fake_image_gen), \
                patch.object(mod, "_render_generative_clip", _fake_clip), \
                patch.object(mod, "emit_finding",
                             lambda **kw: findings.append(kw)):
            result = await _render_one_shot(
                shot, prior_clip="/prior/clip.mp4", work_dir=tmp_path,
                image_gen_url="http://x", site_config=None,
                http_client_factory=AsyncMock, post_id="post-1")

        assert result.success is True
        assert result.clip_path.endswith(".png")  # the still, not the prior clip
        assert "/prior/clip.mp4" not in (result.clip_path or "")
        assert any(f.get("kind") == "hero_render_fallback" for f in findings)

    @pytest.mark.asyncio
    async def test_generative_fallback_finding_carries_failure_reason(self, tmp_path):
        """The hero_render_fallback finding must carry WHY the i2v render
        missed (timeout / unreachable / empty result) — not just that it
        did. Without this, diagnosing a miss means grepping wan-server logs
        that may already be gone (e.g. after the container recycled)."""
        import poindexter.services.video_renderers.shot_list_renderer as mod

        shot = Shot(idx=1, duration_s=5.0, intent="hero", source="generative",
                    prompt="neon GPU die", narration_offset_s=0.0)
        findings: list[dict] = []

        async def _fake_image_gen(*, prompt, output_path, **kw):
            with open(output_path, "wb") as f:
                f.write(b"\x89PNG")
            return True

        async def _fake_clip(**kw):
            return False, "TimeoutError: wan-server /generate exceeded 900s"

        with patch.object(mod, "_render_image_gen_image", _fake_image_gen), \
                patch.object(mod, "_render_generative_clip", _fake_clip), \
                patch.object(mod, "emit_finding",
                             lambda **kw: findings.append(kw)):
            await _render_one_shot(
                shot, prior_clip="/prior/clip.mp4", work_dir=tmp_path,
                image_gen_url="http://x", site_config=None,
                http_client_factory=AsyncMock, post_id="post-1")

        f = next(f for f in findings if f["kind"] == "hero_render_fallback")
        assert "TimeoutError" in f["body"]
        assert f["extra"]["reason"] == "TimeoutError: wan-server /generate exceeded 900s"

    @pytest.mark.asyncio
    async def test_generative_still_render_failure_is_hard_fail(self, tmp_path):
        """If even the image-gen still can't render, there's nothing to fall back
        to — the shot fails (the render pass drops it)."""
        import poindexter.services.video_renderers.shot_list_renderer as mod

        shot = Shot(idx=0, duration_s=5.0, intent="hero", source="generative",
                    prompt="neon GPU die", narration_offset_s=0.0)

        async def _fake_image_gen(*, prompt, output_path, **kw):
            return False

        with patch.object(mod, "_render_image_gen_image", _fake_image_gen):
            result = await _render_one_shot(
                shot, prior_clip=None, work_dir=tmp_path, image_gen_url="http://x",
                site_config=None, http_client_factory=AsyncMock)

        assert result.success is False

    def test_generative_is_regenerable(self):
        import poindexter.services.video_renderers.shot_list_renderer as mod
        assert "generative" in mod._REGENERABLE_SOURCES

    def test_pexels_is_regenerable(self):
        """Pexels gets a real second chance on a QA miss (next search
        result), not an immediate holdover — see the fix rationale on
        ``test_pexels_regenerated_with_different_candidate_on_miss``."""
        import poindexter.services.video_renderers.shot_list_renderer as mod
        assert "pexels" in mod._REGENERABLE_SOURCES

    @pytest.mark.asyncio
    async def test_holdover_carries_prior_clip(self, tmp_path):
        """Holdover shots reuse the prior clip path — they're pure
        transitions, no asset to fetch."""
        shot = Shot(
            idx=2,
            duration_s=1.0,
            intent="hold on the prior shot",
            source="holdover",
            narration_offset_s=10.0,
        )

        prior = str(tmp_path / "shot_01.png")
        with open(prior, "wb") as f:
            f.write(b"existing image bytes")

        result = await _render_one_shot(
            shot,
            prior_clip=prior,
            work_dir=tmp_path,
            image_gen_url="http://image-gen:9836",
            site_config=None,
            http_client_factory=AsyncMock,
        )

        assert result.success is True
        assert result.clip_path == prior

    @pytest.mark.asyncio
    async def test_holdover_at_idx_zero_fails(self, tmp_path):
        """Holdover as the FIRST shot has nothing to carry — fail
        rather than produce silently broken output."""
        shot = Shot(
            idx=0,
            duration_s=1.0,
            intent="bad: holdover with no prior",
            source="holdover",
            narration_offset_s=0.0,
        )

        result = await _render_one_shot(
            shot,
            prior_clip=None,
            work_dir=tmp_path,
            image_gen_url="http://image-gen:9836",
            site_config=None,
            http_client_factory=AsyncMock,
        )

        assert result.success is False
        assert result.error is not None
        assert "prior clip" in result.error


class TestRenderShotList:
    """Full-shot-list render — exercises the concat pipeline."""

    @pytest.mark.asyncio
    async def test_three_shot_pipeline_composes_via_ffmpeg(self, tmp_path):
        """A 3-shot list (image_kenburns + pexels + wan21) renders each
        shot then calls ``FFmpegLocalCompositor.compose`` with the
        per-shot scenes. Pins the seam between per-shot rendering and
        the concat pipeline."""
        shots = [
            Shot(
                idx=0,
                duration_s=3.0,
                intent="opening still",
                source="image_kenburns",
                prompt="modern server room with cool blue lighting",
                kenburns_zoom=(1.0, 1.15),
                narration_offset_s=0.0,
            ),
            Shot(
                idx=1,
                duration_s=2.0,
                intent="real footage",
                source="pexels",
                query="server hardware",
                narration_offset_s=3.0,
            ),
            Shot(
                idx=2,
                duration_s=4.0,
                intent="dynamic clip",
                source="wan21",
                prompt="flowing data particles abstract",
                narration_offset_s=5.0,
            ),
        ]
        shot_list = _build_shot_list(shots)
        audio_path = str(tmp_path / "narration.mp3")
        with open(audio_path, "wb") as f:
            f.write(b"fake audio")
        output_path = str(tmp_path / "final.mp4")

        # Mock image-gen responses (covers image_kenburns + pexels fallback).
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.headers = {"content-type": "image/png"}
        mock_resp.content = b"fake-png-bytes"

        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.post = AsyncMock(return_value=mock_resp)

        def _factory(*args, **kwargs):
            return mock_client

        # Mock Wan21Provider.fetch.
        from poindexter.services.video_providers import wan2_1 as wan21_mod

        async def _fake_wan_fetch(self, prompt, config):
            with open(config["output_path"], "wb") as f:
                f.write(b"fake wan mp4")
            return [MagicMock(file_path=config["output_path"])]

        # Mock the compositor.

        captured_request = {}

        class _MockCompositor:
            def __init__(self, site_config=None):
                self._sc = site_config

            async def compose(self, request, **kwargs):
                captured_request["scenes"] = list(request.scenes)
                captured_request["soundtrack_path"] = request.soundtrack_path
                captured_request["narration_track_path"] = (
                    request.narration_track_path
                )
                captured_request["output_path"] = request.output_path
                with open(request.output_path, "wb") as f:
                    f.write(b"fake composed mp4 bytes")
                return MagicMock(
                    success=True,
                    output_path=request.output_path,
                    file_size_bytes=len(b"fake composed mp4 bytes"),
                    duration_s=9.0,
                )

        with patch.object(wan21_mod.Wan21Provider, "fetch", _fake_wan_fetch), \
             patch(
                "poindexter.services.media_compositors.ffmpeg_local.FFmpegLocalCompositor",
                _MockCompositor,
             ):
            result = await render_shot_list(
                post_id="post-test",
                shot_list=shot_list,
                audio_path=audio_path,
                output_path=output_path,
                image_gen_url="http://image-gen:9836",
                site_config=None,
                pool=None,
                http_client_factory=_factory,
            )

        assert isinstance(result, ShotListRenderResult)
        assert result.success is True
        assert result.shots_rendered == 3
        assert result.shots_total == 3
        assert result.output_path == output_path

        # The compositor must have been called with 3 scenes in order.
        # The pexels shot misses here (the fake HTTP client answers every
        # call with a PNG), so its slot resolves to shot 0's still. Since
        # 2026-09-24 that runs on as ONE longer shot instead of replaying the
        # still as a second scene; the slot's time is kept, so the total is 9 s.
        assert len(captured_request["scenes"]) == 2
        scenes = captured_request["scenes"]
        assert scenes[0].duration_s == 5.0  # shot 0 (3 s) + the missed slot (2 s)
        assert scenes[1].duration_s == 4.0
        # ALL scenes are silent — the narration is laid over the whole
        # concat via narration_track_path, not bound to scene 0 (binding
        # to scene 0 truncated the voiceover at the first transition;
        # #media-render-fixes).
        assert all(scene.narration_path is None for scene in scenes)
        # The full-length narration rides narration_track_path.
        assert captured_request["narration_track_path"] == audio_path
        # The soundtrack is the AMBIENT bed (None here, since no ambient
        # was passed) — NOT the narration. Passing narration as the
        # soundtrack double-used it. #679 fix.
        assert captured_request["soundtrack_path"] is None


class TestRenderShotListAspectAndAmbient:
    """Gaps A + B (#679): aspect-profile dimensions and the ambient bed.

    These exercise the new ``width`` / ``height`` / ``ambient_path``
    kwargs on ``render_shot_list``. They mock the compositor and capture
    the ``CompositionRequest`` so we can assert the dims + soundtrack.
    """

    def _single_image_gen_shot_list(self):
        shots = [
            Shot(
                idx=0,
                duration_s=3.0,
                intent="opening still",
                source="image_gen",
                prompt="a clean abstract gradient backdrop",
                narration_offset_s=0.0,
            ),
        ]
        return _build_shot_list(shots)

    def _image_gen_client_factory(self):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.headers = {"content-type": "image/png"}
        mock_resp.content = b"fake-png-bytes"

        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.post = AsyncMock(return_value=mock_resp)

        def _factory(*args, **kwargs):
            return mock_client

        return _factory

    def _capturing_compositor(self, captured: dict):
        class _MockCompositor:
            def __init__(self, site_config=None):
                self._sc = site_config

            async def compose(self, request, **kwargs):
                captured["width"] = request.width
                captured["height"] = request.height
                captured["soundtrack_path"] = request.soundtrack_path
                captured["caption_track_path"] = request.caption_track_path
                with open(request.output_path, "wb") as f:
                    f.write(b"fake composed mp4 bytes")
                return MagicMock(
                    success=True,
                    output_path=request.output_path,
                    file_size_bytes=len(b"fake composed mp4 bytes"),
                    duration_s=3.0,
                )

        return _MockCompositor

    @pytest.mark.asyncio
    async def test_short_dims_produce_9_16_composition_request(self, tmp_path):
        """Passing width=1080, height=1920 (the 9:16 short profile) sets
        those dims on the CompositionRequest — Gap A. The renderer must
        not hardcode 1920x1080 anymore."""
        shot_list = self._single_image_gen_shot_list()
        audio_path = str(tmp_path / "narration.mp3")
        with open(audio_path, "wb") as f:
            f.write(b"fake audio")
        output_path = str(tmp_path / "short.mp4")

        captured: dict = {}
        with patch(
            "poindexter.services.media_compositors.ffmpeg_local.FFmpegLocalCompositor",
            self._capturing_compositor(captured),
        ):
            result = await render_shot_list(
                post_id="post-short",
                shot_list=shot_list,
                audio_path=audio_path,
                output_path=output_path,
                image_gen_url="http://image-gen:9836",
                site_config=None,
                pool=None,
                http_client_factory=self._image_gen_client_factory(),
                width=1080,
                height=1920,
            )

        assert result.success is True
        assert captured["width"] == 1080
        assert captured["height"] == 1920

    @pytest.mark.asyncio
    async def test_default_dims_remain_16_9(self, tmp_path):
        """No width/height args → backcompat 1920x1080 (16:9 long-form)."""
        shot_list = self._single_image_gen_shot_list()
        audio_path = str(tmp_path / "narration.mp3")
        with open(audio_path, "wb") as f:
            f.write(b"fake audio")
        output_path = str(tmp_path / "long.mp4")

        captured: dict = {}
        with patch(
            "poindexter.services.media_compositors.ffmpeg_local.FFmpegLocalCompositor",
            self._capturing_compositor(captured),
        ):
            await render_shot_list(
                post_id="post-long",
                shot_list=shot_list,
                audio_path=audio_path,
                output_path=output_path,
                image_gen_url="http://image-gen:9836",
                site_config=None,
                pool=None,
                http_client_factory=self._image_gen_client_factory(),
            )

        assert captured["width"] == 1920
        assert captured["height"] == 1080

    @pytest.mark.asyncio
    async def test_ambient_path_sets_soundtrack(self, tmp_path):
        """Passing ambient_path routes it to soundtrack_path — the ambient
        bed channel (#679) is now consumed, and narration is no longer
        double-used as the soundtrack."""
        shot_list = self._single_image_gen_shot_list()
        audio_path = str(tmp_path / "narration.mp3")
        with open(audio_path, "wb") as f:
            f.write(b"fake audio")
        output_path = str(tmp_path / "with_amb.mp4")

        captured: dict = {}
        with patch(
            "poindexter.services.media_compositors.ffmpeg_local.FFmpegLocalCompositor",
            self._capturing_compositor(captured),
        ):
            await render_shot_list(
                post_id="post-amb",
                shot_list=shot_list,
                audio_path=audio_path,
                output_path=output_path,
                image_gen_url="http://image-gen:9836",
                site_config=None,
                pool=None,
                http_client_factory=self._image_gen_client_factory(),
                ambient_path="/x/amb.wav",
            )

        assert captured["soundtrack_path"] == "/x/amb.wav"

    @pytest.mark.asyncio
    async def test_no_ambient_leaves_soundtrack_none(self, tmp_path):
        """No ambient_path → soundtrack_path is None (clean narration,
        no -18dB second copy of the voice over the whole video)."""
        shot_list = self._single_image_gen_shot_list()
        audio_path = str(tmp_path / "narration.mp3")
        with open(audio_path, "wb") as f:
            f.write(b"fake audio")
        output_path = str(tmp_path / "no_amb.mp4")

        captured: dict = {}
        with patch(
            "poindexter.services.media_compositors.ffmpeg_local.FFmpegLocalCompositor",
            self._capturing_compositor(captured),
        ):
            await render_shot_list(
                post_id="post-noamb",
                shot_list=shot_list,
                audio_path=audio_path,
                output_path=output_path,
                image_gen_url="http://image-gen:9836",
                site_config=None,
                pool=None,
                http_client_factory=self._image_gen_client_factory(),
            )

        assert captured["soundtrack_path"] is None

    @pytest.mark.asyncio
    async def test_caption_path_sets_caption_track(self, tmp_path):
        """Passing caption_path routes it to caption_track_path on the
        CompositionRequest so the compositor burns the captions into the
        video (#676 Plan 5)."""
        shot_list = self._single_image_gen_shot_list()
        audio_path = str(tmp_path / "narration.mp3")
        with open(audio_path, "wb") as f:
            f.write(b"fake audio")
        output_path = str(tmp_path / "with_caps.mp4")

        captured: dict = {}
        with patch(
            "poindexter.services.media_compositors.ffmpeg_local.FFmpegLocalCompositor",
            self._capturing_compositor(captured),
        ):
            await render_shot_list(
                post_id="post-caps",
                shot_list=shot_list,
                audio_path=audio_path,
                output_path=output_path,
                image_gen_url="http://image-gen:9836",
                site_config=None,
                pool=None,
                http_client_factory=self._image_gen_client_factory(),
                caption_path="/x/c.srt",
            )

        assert captured["caption_track_path"] == "/x/c.srt"

    @pytest.mark.asyncio
    async def test_no_caption_path_leaves_caption_track_none(self, tmp_path):
        """No caption_path → caption_track_path is None (backcompat: the
        existing video_service.py caller renders without captions)."""
        shot_list = self._single_image_gen_shot_list()
        audio_path = str(tmp_path / "narration.mp3")
        with open(audio_path, "wb") as f:
            f.write(b"fake audio")
        output_path = str(tmp_path / "no_caps.mp4")

        captured: dict = {}
        with patch(
            "poindexter.services.media_compositors.ffmpeg_local.FFmpegLocalCompositor",
            self._capturing_compositor(captured),
        ):
            await render_shot_list(
                post_id="post-nocaps",
                shot_list=shot_list,
                audio_path=audio_path,
                output_path=output_path,
                image_gen_url="http://image-gen:9836",
                site_config=None,
                pool=None,
                http_client_factory=self._image_gen_client_factory(),
            )

        assert captured["caption_track_path"] is None


class TestPexelsSource:
    """#media-render-fixes: pexels shots fetch REAL Pexels footage and NEVER
    fall back to image-gen — AI-generated humans (six-fingered hands) are a
    hard brand no-no. A genuine VIDEO clip is tried first (the director
    prompt has always told the LLM "pexels" shots are real footage/video —
    this closes the gap where the renderer only ever delivered a still); a
    real STILL PHOTO is the fallback when no video matches; holding over the
    prior clip is the last resort on a total miss.
    """

    def _pexels_shot(self, *, idx=0, offset=0.0):
        return Shot(
            idx=idx,
            duration_s=4.0,
            intent="a real developer at a desk",
            source="pexels",
            query="developer working at desk",
            narration_offset_s=offset,
        )

    def _no_video_match(self):
        """Patch context: the Pexels VIDEO search returns nothing, so the
        pexels branch falls through to the photo path — isolates the
        pre-existing photo-path tests from the new video-first step."""
        from poindexter.services.image_providers import pexels_video as pexels_video_mod
        return patch.object(
            pexels_video_mod.PexelsVideoProvider, "fetch",
            AsyncMock(return_value=[]),
        )

    @pytest.mark.asyncio
    async def test_pexels_video_used_when_available(self, tmp_path):
        """A configured key + a Pexels VIDEO hit writes an .mp4 and never
        touches the photo path or image-gen — real motion beats a static
        photo when Pexels actually has footage for the query."""
        mock_resp = MagicMock()
        mock_resp.content = b"fake-mp4-bytes"
        mock_resp.raise_for_status = MagicMock()
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.get = AsyncMock(return_value=mock_resp)

        def _factory(*args, **kwargs):
            return mock_client

        from poindexter.services.image_providers import pexels_video as pexels_video_mod

        async def _fake_video_fetch(self, query, config):
            return [MagicMock(file_url="https://videos.pexels.com/x/hd.mp4")]

        photo_spy = AsyncMock()
        image_gen_spy = AsyncMock()
        with patch.object(pexels_video_mod.PexelsVideoProvider, "fetch",
                           _fake_video_fetch), \
             patch(
                "poindexter.services.video_renderers.shot_list_renderer._render_pexels_image",
                photo_spy,
             ), \
             patch(
                "poindexter.services.video_renderers.shot_list_renderer._render_image_gen_image",
                image_gen_spy,
             ):
            result = await _render_one_shot(
                self._pexels_shot(),
                prior_clip=None,
                work_dir=tmp_path,
                image_gen_url="http://image-gen:9836",
                site_config=None,
                http_client_factory=_factory,
                pexels_key="PEXELS-KEY",
                orientation="landscape",
            )

        assert result.success is True
        assert result.clip_path is not None
        assert result.clip_path.endswith(".mp4")
        photo_spy.assert_not_called()
        image_gen_spy.assert_not_called()

    @pytest.mark.asyncio
    async def test_pexels_video_disabled_via_flag_skips_straight_to_photo(self, tmp_path):
        """video_pexels_video_enabled=false skips the video attempt entirely
        — goes straight to the photo path. Deliberately does NOT patch the
        video provider at all: if the gate ever regresses, this becomes a
        slow/flaky real-network test instead of silently passing, which is
        the point (photo_spy succeeding alone doesn't prove video was never
        tried)."""
        photo_spy = AsyncMock(return_value=True)

        class _SC:
            def get(self, k, d=None):
                return "false" if k == "video_pexels_video_enabled" else d

        with patch(
            "poindexter.services.video_renderers.shot_list_renderer._render_pexels_image",
            photo_spy,
        ):
            result = await _render_one_shot(
                self._pexels_shot(),
                prior_clip=None,
                work_dir=tmp_path,
                image_gen_url="http://image-gen:9836",
                site_config=_SC(),
                http_client_factory=AsyncMock,
                pexels_key="PEXELS-KEY",
                orientation="landscape",
            )

        assert result.success is True
        photo_spy.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_pexels_video_download_failure_falls_back_to_photo(self, tmp_path):
        """The video SEARCH finds a candidate but the DOWNLOAD fails (dead
        link, network blip) — falls through to the real-photo path rather
        than holding over or image-gen-faking the subject."""
        from poindexter.services.image_providers import pexels_video as pexels_video_mod

        async def _fake_video_fetch(self, query, config):
            return [MagicMock(file_url="https://videos.pexels.com/x/hd.mp4")]

        async def _failing_get(url, **kw):
            raise ConnectionError("simulated download failure")

        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.get = _failing_get

        def _factory(*args, **kwargs):
            return mock_client

        photo_spy = AsyncMock(return_value=True)
        with patch.object(pexels_video_mod.PexelsVideoProvider, "fetch",
                           _fake_video_fetch), \
             patch(
                "poindexter.services.video_renderers.shot_list_renderer._render_pexels_image",
                photo_spy,
             ):
            result = await _render_one_shot(
                self._pexels_shot(),
                prior_clip=None,
                work_dir=tmp_path,
                image_gen_url="http://image-gen:9836",
                site_config=None,
                http_client_factory=_factory,
                pexels_key="PEXELS-KEY",
                orientation="landscape",
            )

        assert result.success is True
        photo_spy.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_pexels_fetches_real_photo_not_image_gen(self, tmp_path):
        """No video match (the common case for niche/abstract queries) →
        a Pexels PHOTO hit writes a .jpg and never touches image-gen."""
        # Download client returns jpeg bytes.
        mock_resp = MagicMock()
        mock_resp.content = b"\xff\xd8\xff\xe0_fake_jpeg_bytes"
        mock_resp.raise_for_status = MagicMock()
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.get = AsyncMock(return_value=mock_resp)

        def _factory(*args, **kwargs):
            return mock_client

        from poindexter.services.image_providers import pexels as pexels_mod

        async def _fake_fetch(self, query, config):
            return [MagicMock(url="https://images.pexels.com/photos/x.jpg")]

        image_gen_spy = AsyncMock()
        with self._no_video_match(), \
             patch.object(pexels_mod.PexelsProvider, "fetch", _fake_fetch), \
             patch(
                "poindexter.services.video_renderers.shot_list_renderer._render_image_gen_image",
                image_gen_spy,
             ):
            result = await _render_one_shot(
                self._pexels_shot(),
                prior_clip=None,
                work_dir=tmp_path,
                image_gen_url="http://image-gen:9836",
                site_config=None,
                http_client_factory=_factory,
                pexels_key="PEXELS-KEY",
                orientation="landscape",
            )

        assert result.success is True
        assert result.clip_path is not None
        assert result.clip_path.endswith(".jpg")
        image_gen_spy.assert_not_called()  # the whole point: no AI human

    @pytest.mark.asyncio
    async def test_pexels_miss_holds_over_prior_never_image_gen(self, tmp_path):
        """No key (or no result) → hold over the prior clip; image-gen is never
        invoked to fake the human."""
        prior = str(tmp_path / "shot_00.png")
        with open(prior, "wb") as f:
            f.write(b"prior image bytes")

        image_gen_spy = AsyncMock()
        with patch(
            "poindexter.services.video_renderers.shot_list_renderer._render_image_gen_image",
            image_gen_spy,
        ):
            result = await _render_one_shot(
                self._pexels_shot(idx=1, offset=4.0),
                prior_clip=prior,
                work_dir=tmp_path,
                image_gen_url="http://image-gen:9836",
                site_config=None,
                http_client_factory=AsyncMock,
                pexels_key="",  # no key → Pexels miss
                orientation="landscape",
            )

        assert result.success is True
        assert result.clip_path == prior  # held over
        image_gen_spy.assert_not_called()

    @pytest.mark.asyncio
    async def test_pexels_miss_at_idx0_fails_never_image_gen(self, tmp_path):
        """A Pexels miss as the FIRST shot has nothing to hold over — fail
        (the shot drops out) rather than image-gen-faking a person."""
        image_gen_spy = AsyncMock()
        with patch(
            "poindexter.services.video_renderers.shot_list_renderer._render_image_gen_image",
            image_gen_spy,
        ):
            result = await _render_one_shot(
                self._pexels_shot(idx=0),
                prior_clip=None,
                work_dir=tmp_path,
                image_gen_url="http://image-gen:9836",
                site_config=None,
                http_client_factory=AsyncMock,
                pexels_key="",
                orientation="landscape",
            )

        assert result.success is False
        assert "pexels" in (result.error or "")
        image_gen_spy.assert_not_called()

    @pytest.mark.asyncio
    async def test_render_shot_list_threads_secret_key_and_aspect(self, tmp_path):
        """render_shot_list loads pexels_api_key via get_secret and derives
        orientation from the shot list's aspect, threading both to the
        pexels render."""
        shots = [self._pexels_shot(idx=0)]
        shot_list = VideoShotList(
            version=1,
            aspect="9:16",
            total_duration_s=4.0,
            shots=shots,
            director_model="ollama/test-model",
            director_prompt_version="v1",
            director_decided_at=datetime.now(timezone.utc),
        )
        audio_path = str(tmp_path / "narration.mp3")
        with open(audio_path, "wb") as f:
            f.write(b"fake audio")
        output_path = str(tmp_path / "short.mp4")

        captured: dict = {}

        async def _fake_pexels(
            *, query, output_path, api_key, orientation, http_client_factory,
            candidate_index=0,
        ):
            captured["api_key"] = api_key
            captured["orientation"] = orientation
            with open(output_path, "wb") as f:
                f.write(b"jpg")
            return True

        class _SC:
            def get(self, k, d=None):
                return d

            def get_int(self, k, d=0):
                return d

            async def get_secret(self, k, d=None):
                return "SEKRIT" if k == "pexels_api_key" else d

        class _MockCompositor:
            def __init__(self, site_config=None):
                pass

            async def compose(self, request, **kwargs):
                with open(request.output_path, "wb") as f:
                    f.write(b"mp4")
                return MagicMock(
                    success=True,
                    output_path=request.output_path,
                    file_size_bytes=3,
                    duration_s=4.0,
                )

        with self._no_video_match(), patch(
            "poindexter.services.video_renderers.shot_list_renderer._render_pexels_image",
            _fake_pexels,
        ), patch(
            "poindexter.services.media_compositors.ffmpeg_local.FFmpegLocalCompositor",
            _MockCompositor,
        ):
            result = await render_shot_list(
                post_id="p",
                shot_list=shot_list,
                audio_path=audio_path,
                output_path=output_path,
                image_gen_url="http://image-gen:9836",
                site_config=_SC(),
                pool=None,
                http_client_factory=AsyncMock,
            )

        assert result.success is True
        assert captured["api_key"] == "SEKRIT"
        assert captured["orientation"] == "portrait"  # 9:16 → portrait

    @pytest.mark.asyncio
    async def test_pexels_first_attempt_fetches_single_candidate(self, tmp_path):
        """The common case (no QA miss) must not over-fetch — attempt=0 (the
        default) asks Pexels for exactly one result, same as before this
        change. Regen diversity only costs extra API calls when actually
        needed."""
        mock_resp = MagicMock()
        mock_resp.content = b"\xff\xd8\xff\xe0_fake_jpeg_bytes"
        mock_resp.raise_for_status = MagicMock()
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.get = AsyncMock(return_value=mock_resp)

        def _factory(*args, **kwargs):
            return mock_client

        from poindexter.services.image_providers import pexels as pexels_mod

        captured_config: dict = {}

        async def _fake_fetch(self, query, config):
            captured_config.update(config)
            return [MagicMock(url="https://images.pexels.com/photos/1.jpg")]

        with self._no_video_match(), \
             patch.object(pexels_mod.PexelsProvider, "fetch", _fake_fetch):
            result = await _render_one_shot(
                self._pexels_shot(),
                prior_clip=None,
                work_dir=tmp_path,
                image_gen_url="http://image-gen:9836",
                site_config=None,
                http_client_factory=_factory,
                pexels_key="PEXELS-KEY",
                orientation="landscape",
            )

        assert result.success is True
        assert captured_config["per_page"] == 1

    @pytest.mark.asyncio
    async def test_pexels_regen_attempt_fetches_next_ranked_result(self, tmp_path):
        """A repair-pass regen (attempt=1) must fetch a candidate list long
        enough to include a second photo, and pick THAT one — not the same
        top result the first attempt already failed QA on."""
        mock_resp = MagicMock()
        mock_resp.content = b"\xff\xd8\xff\xe0_fake_jpeg_bytes"
        mock_resp.raise_for_status = MagicMock()
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)

        downloaded_urls: list[str] = []

        async def _tracking_get(url, **kw):
            downloaded_urls.append(url)
            return mock_resp
        mock_client.get = _tracking_get

        def _factory(*args, **kwargs):
            return mock_client

        from poindexter.services.image_providers import pexels as pexels_mod

        captured_config: dict = {}
        fetched_urls = [
            "https://images.pexels.com/photos/1.jpg",
            "https://images.pexels.com/photos/2.jpg",
        ]

        async def _fake_fetch(self, query, config):
            captured_config.update(config)
            return [MagicMock(url=u) for u in fetched_urls[: config["per_page"]]]

        with self._no_video_match(), \
             patch.object(pexels_mod.PexelsProvider, "fetch", _fake_fetch):
            result = await _render_one_shot(
                self._pexels_shot(),
                prior_clip=None,
                work_dir=tmp_path,
                image_gen_url="http://image-gen:9836",
                site_config=None,
                http_client_factory=_factory,
                pexels_key="PEXELS-KEY",
                orientation="landscape",
                attempt=1,
            )

        assert result.success is True
        assert captured_config["per_page"] == 2
        assert downloaded_urls == [fetched_urls[1]]  # picked the SECOND result

    @pytest.mark.asyncio
    async def test_pexels_regen_clamps_to_available_results(self, tmp_path):
        """If Pexels has fewer results than the attempt index wants (a niche
        query), clamp to the last available result instead of an
        IndexError — a thin result set must degrade, never crash."""
        mock_resp = MagicMock()
        mock_resp.content = b"\xff\xd8\xff\xe0_fake_jpeg_bytes"
        mock_resp.raise_for_status = MagicMock()
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.get = AsyncMock(return_value=mock_resp)

        def _factory(*args, **kwargs):
            return mock_client

        from poindexter.services.image_providers import pexels as pexels_mod

        async def _fake_fetch(self, query, config):
            # A niche query — only one result exists, regardless of per_page.
            return [MagicMock(url="https://images.pexels.com/photos/only.jpg")]

        with self._no_video_match(), \
             patch.object(pexels_mod.PexelsProvider, "fetch", _fake_fetch):
            result = await _render_one_shot(
                self._pexels_shot(),
                prior_clip=None,
                work_dir=tmp_path,
                image_gen_url="http://image-gen:9836",
                site_config=None,
                http_client_factory=_factory,
                pexels_key="PEXELS-KEY",
                orientation="landscape",
                attempt=2,
            )

        assert result.success is True  # no IndexError — reuses the only result


class _QASC:
    """site_config stub for the render-check loop tests.

    Sync ``.get`` for the ``video_shot_qa_*`` tunables + ``qa_vision_model``,
    async ``.get_secret`` for the pexels key ``render_shot_list`` fetches.
    """

    def __init__(self, **over):
        self._cfg = {
            "video_shot_qa_enabled": "true",
            "video_shot_qa_threshold": "60",
            "video_shot_qa_max_retries": "2",
            "qa_vision_model": "qwen3-vl:30b",
        }
        self._cfg.update(over)

    def get(self, k, d=None):
        return self._cfg.get(k, d)

    def get_int(self, k, d=0):
        try:
            return int(self._cfg.get(k, d))
        except (TypeError, ValueError):
            return d

    async def get_secret(self, k, d=None):
        return d


class TestRenderCheckLoop:
    """Per-shot vision-QA verify-and-repair loop (video-quality Piece 2, §3.2)."""

    def _image_gen_factory(self):
        resp = MagicMock()
        resp.status_code = 200
        resp.headers = {"content-type": "image/png"}
        resp.content = b"fake-png-bytes"
        client = AsyncMock()
        client.__aenter__ = AsyncMock(return_value=client)
        client.__aexit__ = AsyncMock(return_value=False)
        client.post = AsyncMock(return_value=resp)
        return lambda *a, **k: client

    def _mock_compositor(self):
        class _C:
            def __init__(self, site_config=None):
                pass

            async def compose(self, request, **kw):
                with open(request.output_path, "wb") as f:
                    f.write(b"mp4")
                return MagicMock(
                    success=True, output_path=request.output_path,
                    file_size_bytes=3, duration_s=request.scenes[0].duration_s,
                )
        return _C

    @pytest.mark.asyncio
    async def test_accept_above_threshold_no_regen(self, tmp_path):
        import poindexter.services.video_renderers.shot_list_renderer as mod
        from poindexter.services.video_renderers.shot_vision_qa import ShotQAResult
        shots = [Shot(idx=0, duration_s=3.0, intent="open", source="image_gen",
                      prompt="a cyan abstract circuit", narration_offset_s=0.0)]
        scorer = AsyncMock(return_value=ShotQAResult(score=90.0, reason="great"))
        with patch.object(mod, "score_shot_frame", scorer), \
             patch("poindexter.services.media_compositors.ffmpeg_local.FFmpegLocalCompositor",
                   self._mock_compositor()):
            result = await render_shot_list(
                post_id="p", shot_list=_build_shot_list(shots),
                audio_path=str(tmp_path / "a.mp3"), output_path=str(tmp_path / "o.mp4"),
                image_gen_url="http://image-gen:9836", site_config=_QASC(),
                http_client_factory=self._image_gen_factory())
        assert result.success is True
        assert scorer.await_count == 1  # scored once, accepted, no regen

    @pytest.mark.asyncio
    async def test_regenerate_then_fallback_emits_finding(self, tmp_path):
        import poindexter.services.video_renderers.shot_list_renderer as mod
        from poindexter.services.video_renderers.shot_vision_qa import ShotQAResult
        shots = [Shot(idx=0, duration_s=3.0, intent="open", source="image_gen",
                      prompt="cyan grid", narration_offset_s=0.0),
                 Shot(idx=1, duration_s=3.0, intent="beat", source="image_gen",
                      prompt="teal mesh", narration_offset_s=3.0)]
        # shot 0 passes (90, gives a prior clip); shot 1 fails every attempt.
        scorer = AsyncMock(side_effect=[ShotQAResult(90.0), ShotQAResult(20.0),
                                        ShotQAResult(25.0), ShotQAResult(30.0)])
        findings = []
        with patch.object(mod, "score_shot_frame", scorer), \
             patch.object(mod, "emit_finding", lambda **kw: findings.append(kw)), \
             patch("poindexter.services.media_compositors.ffmpeg_local.FFmpegLocalCompositor",
                   self._mock_compositor()):
            result = await render_shot_list(
                post_id="p", shot_list=_build_shot_list(shots),
                audio_path=str(tmp_path / "a.mp3"), output_path=str(tmp_path / "o.mp4"),
                image_gen_url="http://image-gen:9836", site_config=_QASC(),
                http_client_factory=self._image_gen_factory())
        assert result.success is True
        # shot 0: 1 score; shot 1: 1 initial + 2 regens = 3 → 4 total.
        assert scorer.await_count == 4
        assert any(f["kind"] == "shot_quality_fallback" for f in findings)

    @pytest.mark.asyncio
    async def test_qa_disabled_when_site_config_none(self, tmp_path):
        """site_config=None ⇒ QA never runs (backcompat for the existing suite)."""
        import poindexter.services.video_renderers.shot_list_renderer as mod
        shots = [Shot(idx=0, duration_s=3.0, intent="open", source="image_gen",
                      prompt="cyan grid", narration_offset_s=0.0)]
        scorer = AsyncMock()
        with patch.object(mod, "score_shot_frame", scorer), \
             patch("poindexter.services.media_compositors.ffmpeg_local.FFmpegLocalCompositor",
                   self._mock_compositor()):
            result = await render_shot_list(
                post_id="p", shot_list=_build_shot_list(shots),
                audio_path=str(tmp_path / "a.mp3"), output_path=str(tmp_path / "o.mp4"),
                image_gen_url="http://image-gen:9836", site_config=None,
                http_client_factory=self._image_gen_factory())
        assert result.success is True
        scorer.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_disabled_via_flag(self, tmp_path):
        import poindexter.services.video_renderers.shot_list_renderer as mod
        shots = [Shot(idx=0, duration_s=3.0, intent="open", source="image_gen",
                      prompt="cyan grid", narration_offset_s=0.0)]
        scorer = AsyncMock()
        with patch.object(mod, "score_shot_frame", scorer), \
             patch("poindexter.services.media_compositors.ffmpeg_local.FFmpegLocalCompositor",
                   self._mock_compositor()):
            await render_shot_list(
                post_id="p", shot_list=_build_shot_list(shots),
                audio_path=str(tmp_path / "a.mp3"), output_path=str(tmp_path / "o.mp4"),
                image_gen_url="http://image-gen:9836",
                site_config=_QASC(video_shot_qa_enabled="false"),
                http_client_factory=self._image_gen_factory())
        scorer.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_pexels_regenerated_with_different_candidate_on_miss(self, tmp_path):
        """A pexels shot that misses vision-QA gets ONE more real chance — a
        fresh fetch for the NEXT-ranked search result, not an immediate
        holdover. Pexels can't reseed like a diffusion model, but it CAN ask
        for the next result, which is a genuinely different photo (evidenced
        fix: 8/8 shot_quality_fallback findings in 30 days of production were
        pexels shots, 0 on regenerable sources — pexels had no retry path)."""
        import poindexter.services.video_renderers.shot_list_renderer as mod
        from poindexter.services.video_renderers.shot_vision_qa import ShotQAResult
        shots = [Shot(idx=0, duration_s=3.0, intent="open", source="image_gen",
                      prompt="cyan grid", narration_offset_s=0.0),
                 Shot(idx=1, duration_s=3.0, intent="person", source="pexels",
                      query="developer at desk", narration_offset_s=3.0)]
        # image_gen shot passes; pexels shot fails first, passes on the regen.
        scorer = AsyncMock(side_effect=[
            ShotQAResult(90.0), ShotQAResult(10.0), ShotQAResult(75.0),
        ])
        candidates_requested: list[int] = []

        async def _fake_pexels(*, query, output_path, api_key, orientation,
                                http_client_factory, candidate_index=0):
            candidates_requested.append(candidate_index)
            with open(output_path, "wb") as f:
                f.write(f"candidate-{candidate_index}".encode())
            return True

        with patch.object(mod, "score_shot_frame", scorer), \
             patch.object(mod, "_render_pexels_image", _fake_pexels), \
             patch.object(mod, "emit_finding", lambda **kw: None), \
             patch("poindexter.services.media_compositors.ffmpeg_local.FFmpegLocalCompositor",
                   self._mock_compositor()):
            result = await render_shot_list(
                post_id="p", shot_list=_build_shot_list(shots),
                audio_path=str(tmp_path / "a.mp3"), output_path=str(tmp_path / "o.mp4"),
                image_gen_url="http://image-gen:9836", site_config=_QASC(),
                http_client_factory=self._image_gen_factory())
        assert result.success is True
        # pexels fetched TWICE — the initial candidate (index 0), then a
        # genuinely different one (index 1) after the QA miss, not a repeat.
        assert candidates_requested == [0, 1]
        assert scorer.await_count == 3  # image_gen(1) + pexels initial(1) + pexels regen(1)

    @pytest.mark.asyncio
    async def test_fallback_finding_shape_is_dashboard_ready(self, tmp_path):
        import poindexter.services.video_renderers.shot_list_renderer as mod
        from poindexter.services.video_renderers.shot_vision_qa import ShotQAResult
        shots = [Shot(idx=0, duration_s=3.0, intent="open", source="image_gen",
                      prompt="cyan grid", narration_offset_s=0.0),
                 Shot(idx=1, duration_s=3.0, intent="beat", source="image_gen",
                      prompt="teal mesh", narration_offset_s=3.0)]
        scorer = AsyncMock(side_effect=[ShotQAResult(90.0)] + [ShotQAResult(15.0)] * 3)
        captured = []
        with patch.object(mod, "score_shot_frame", scorer), \
             patch.object(mod, "emit_finding", lambda **kw: captured.append(kw)), \
             patch("poindexter.services.media_compositors.ffmpeg_local.FFmpegLocalCompositor",
                   self._mock_compositor()):
            await render_shot_list(
                post_id="post-xyz", shot_list=_build_shot_list(shots),
                audio_path=str(tmp_path / "a.mp3"), output_path=str(tmp_path / "o.mp4"),
                image_gen_url="http://image-gen:9836", site_config=_QASC(),
                http_client_factory=self._image_gen_factory())
        f = next(f for f in captured if f["kind"] == "shot_quality_fallback")
        assert f["source"] == "shot_list_renderer"
        assert f["severity"] == "warn"
        assert f["dedup_key"] == "shot_quality_fallback:post-xyz:1"
        assert f["extra"]["score"] == 15.0

    @pytest.mark.asyncio
    async def test_unscored_shot_stamps_outcome_and_emits_finding(self, tmp_path):
        """A shot the scorer could NOT score (score=None: model/infra down) is
        accepted fail-open, but the audit row says qa_outcome='unscored' and a
        vision_scorer_unavailable finding fires — the no-op must be visible,
        not a bare NULL qa_score (which also means 'reused' or 'QA off')."""
        import json as _json

        import poindexter.services.video_renderers.shot_list_renderer as mod
        from poindexter.services.video_renderers.shot_vision_qa import ShotQAResult
        shots = [Shot(idx=0, duration_s=3.0, intent="open", source="image_gen",
                      prompt="cyan grid", narration_offset_s=0.0),
                 Shot(idx=1, duration_s=3.0, intent="beat", source="image_gen",
                      prompt="teal mesh", narration_offset_s=3.0)]
        scorer = AsyncMock(side_effect=[
            ShotQAResult(90.0),
            ShotQAResult(score=None, reason="vision call failed"),
        ])
        pool = AsyncMock()
        captured = []
        with patch.object(mod, "score_shot_frame", scorer), \
             patch.object(mod, "emit_finding", lambda **kw: captured.append(kw)), \
             patch("poindexter.services.media_compositors.ffmpeg_local.FFmpegLocalCompositor",
                   self._mock_compositor()):
            result = await render_shot_list(
                post_id="post-abc", shot_list=_build_shot_list(shots),
                audio_path=str(tmp_path / "a.mp3"), output_path=str(tmp_path / "o.mp4"),
                image_gen_url="http://image-gen:9836", site_config=_QASC(),
                pool=pool, http_client_factory=self._image_gen_factory())
        assert result.success is True  # fail-open: the shot still ships
        audits = [_json.loads(c.args[2]) for c in pool.execute.await_args_list]
        unscored = [a for a in audits if a["qa_outcome"] == "unscored"]
        assert len(unscored) == 1
        assert unscored[0]["shot_idx"] == 1
        assert unscored[0]["qa_score"] is None
        f = next(f for f in captured if f["kind"] == "vision_scorer_unavailable")
        assert f["severity"] == "warn"
        assert f["dedup_key"] == "vision_scorer_unavailable:shot_list_renderer:post-abc"
        assert f["extra"]["unscored"] == 1
        assert f["extra"]["shots_total"] == 2
        assert "vision call failed" in f["body"]

    @pytest.mark.asyncio
    async def test_reused_shot_stamps_skipped_reused_no_finding(self, tmp_path):
        """Holdover shots reuse an already-vetted prior clip — they're skipped
        by design, stamped qa_outcome='skipped_reused', and never counted as
        scorer no-ops (no vision_scorer_unavailable finding)."""
        import json as _json

        import poindexter.services.video_renderers.shot_list_renderer as mod
        from poindexter.services.video_renderers.shot_vision_qa import ShotQAResult
        shots = [Shot(idx=0, duration_s=3.0, intent="open", source="image_gen",
                      prompt="cyan grid", narration_offset_s=0.0),
                 Shot(idx=1, duration_s=2.0, intent="carry", source="holdover",
                      narration_offset_s=3.0)]
        scorer = AsyncMock(return_value=ShotQAResult(90.0))
        pool = AsyncMock()
        captured = []
        with patch.object(mod, "score_shot_frame", scorer), \
             patch.object(mod, "emit_finding", lambda **kw: captured.append(kw)), \
             patch("poindexter.services.media_compositors.ffmpeg_local.FFmpegLocalCompositor",
                   self._mock_compositor()):
            result = await render_shot_list(
                post_id="post-def", shot_list=_build_shot_list(shots),
                audio_path=str(tmp_path / "a.mp3"), output_path=str(tmp_path / "o.mp4"),
                image_gen_url="http://image-gen:9836", site_config=_QASC(),
                pool=pool, http_client_factory=self._image_gen_factory())
        assert result.success is True
        assert scorer.await_count == 1  # only the fresh image_gen shot scored
        audits = [_json.loads(c.args[2]) for c in pool.execute.await_args_list]
        by_idx = {a["shot_idx"]: a for a in audits}
        assert by_idx[1]["qa_outcome"] == "skipped_reused"
        assert not [f for f in captured if f["kind"] == "vision_scorer_unavailable"]

    @pytest.mark.asyncio
    async def test_all_renders_precede_any_vision_call(self, tmp_path):
        """Anti-thrash invariant: with QA on, EVERY shot is rendered before
        ANY vision score runs — so image-gen stays resident for the whole render
        pass instead of being evicted by an interleaved Ollama call per shot.

        On the old interleaved loop the timeline was
        ``[render0, score0, render1, score1, ...]`` and this assert fails; the
        two-pass renderer produces ``[render0, render1, ..., score0, score1]``.
        """
        import poindexter.services.video_renderers.shot_list_renderer as mod
        from poindexter.services.video_renderers.shot_list_renderer import ShotRenderResult
        from poindexter.services.video_renderers.shot_vision_qa import ShotQAResult

        # Distinct sources keep the ≤2-consecutive-same-source streak guard
        # happy; all three are fresh-render sources, so each is scored once.
        shots = [
            Shot(idx=0, duration_s=3.0, intent="open", source="image_gen",
                 prompt="cyan circuit", narration_offset_s=0.0),
            Shot(idx=1, duration_s=3.0, intent="beat", source="wan21",
                 prompt="teal mesh in motion", narration_offset_s=3.0),
            Shot(idx=2, duration_s=3.0, intent="close", source="image_gen",
                 prompt="gold grid", narration_offset_s=6.0),
        ]
        timeline: list[tuple[str, int]] = []

        async def _fake_render(shot, *, prior_clip, **kwargs):
            timeline.append(("render", shot.idx))
            clip = str(tmp_path / f"shot_{shot.idx:02d}.png")
            with open(clip, "wb") as fh:
                fh.write(b"png")
            return ShotRenderResult(
                idx=shot.idx, source=shot.source, success=True,
                clip_path=clip, duration_s=shot.duration_s,
            )

        async def _fake_score(*, frame_path, shot, **kwargs):
            timeline.append(("score", shot.idx))
            return ShotQAResult(score=90.0, reason="great")

        # poindexter#966: heroes route through the split still/animate helpers,
        # not _render_one_shot — record both halves as "render" so the
        # anti-thrash invariant (every render precedes every score) keeps
        # covering the whole two-phase pass.
        async def _fake_hero_still(shot, **kwargs):
            timeline.append(("render", shot.idx))
            still = str(tmp_path / f"shot_{shot.idx:02d}.png")
            with open(still, "wb") as fh:
                fh.write(b"png")
            return ShotRenderResult(
                idx=shot.idx, source=shot.source, success=True,
                clip_path=still, duration_s=shot.duration_s,
            )

        async def _fake_animate(shot, *, still_path, **kwargs):
            timeline.append(("render", shot.idx))
            clip = str(tmp_path / f"shot_{shot.idx:02d}.mp4")
            with open(clip, "wb") as fh:
                fh.write(b"mp4")
            return ShotRenderResult(
                idx=shot.idx, source=shot.source, success=True,
                clip_path=clip, duration_s=shot.duration_s,
            )

        with patch.object(mod, "_render_one_shot", _fake_render), \
             patch.object(mod, "_render_hero_still", _fake_hero_still), \
             patch.object(mod, "_animate_hero", _fake_animate), \
             patch.object(mod, "score_shot_frame", _fake_score), \
             patch("poindexter.services.media_compositors.ffmpeg_local.FFmpegLocalCompositor",
                   self._mock_compositor()):
            result = await render_shot_list(
                post_id="p", shot_list=_build_shot_list(shots),
                audio_path=str(tmp_path / "a.mp3"), output_path=str(tmp_path / "o.mp4"),
                image_gen_url="http://image-gen:9836", site_config=_QASC(),
                http_client_factory=self._image_gen_factory())

        assert result.success is True
        # All three passed (90 ≥ 60) → each scored exactly once, no repair.
        # 4 render events: idx0 + idx2 stills, and the hero's still + animate.
        assert [k for k, _ in timeline].count("render") == 4
        assert [k for k, _ in timeline].count("score") == 3
        render_positions = [i for i, (k, _) in enumerate(timeline) if k == "render"]
        score_positions = [i for i, (k, _) in enumerate(timeline) if k == "score"]
        assert max(render_positions) < min(score_positions), (
            f"renders must all precede scores (anti-thrash); timeline={timeline}"
        )


# ---------------------------------------------------------------------------
# Piece 4 — hero-shot budget cap (video_hero_shots_max)
# ---------------------------------------------------------------------------


def test_cap_hero_shots_downgrades_excess_to_kenburns():
    """Past ``max_hero`` generative/wan21 shots, the rest downgrade to
    image_kenburns (same prompt) so the director over-asking can't blow the
    GPU budget (spec §3.3). Non-hero shots are untouched, order preserved."""
    import poindexter.services.video_renderers.shot_list_renderer as mod

    def _gen(i):
        return Shot(idx=i, duration_s=4.0, intent="hero", source="generative",
                    prompt="neon die", narration_offset_s=float(i) * 4.0)

    shots = [
        _gen(0),
        _gen(1),
        Shot(idx=2, duration_s=4.0, intent="b-roll", source="pexels",
             query="data center", narration_offset_s=8.0),
        _gen(3),
        _gen(4),
    ]
    out = mod._cap_hero_shots(shots, 2)

    assert [s.source for s in out] == [
        "generative", "generative", "pexels", "image_kenburns", "image_kenburns",
    ]
    # Downgraded shots keep their prompt (image_kenburns needs one too).
    assert out[3].prompt == "neon die"
    assert out[4].prompt == "neon die"
    # Idx order preserved.
    assert [s.idx for s in out] == [0, 1, 2, 3, 4]


def test_cap_hero_shots_noop_under_budget():
    """Two generative shots under a cap of 3 are left as-is."""
    import poindexter.services.video_renderers.shot_list_renderer as mod

    shots = [
        Shot(idx=0, duration_s=4.0, intent="hero", source="generative",
             prompt="a", narration_offset_s=0.0),
        Shot(idx=1, duration_s=4.0, intent="hero", source="wan21",
             prompt="b", narration_offset_s=4.0),
    ]
    out = mod._cap_hero_shots(shots, 3)
    assert [s.source for s in out] == ["generative", "wan21"]


class TestRenderBrandCard:
    """The guaranteed rung-3 card — pure PIL, no network, cannot fail."""

    def test_card_writes_valid_png_at_requested_dims(self, tmp_path):
        from PIL import Image

        from poindexter.services.video_renderers.shot_list_renderer import _render_brand_card

        out = str(tmp_path / "card.png")
        ok = _render_brand_card(
            output_path=out, width=1920, height=1080, wordmark="Glad Labs"
        )

        assert ok is True
        with Image.open(out) as im:
            assert im.size == (1920, 1080)
            assert im.mode == "RGB"

    def test_card_renders_solid_field_when_wordmark_empty(self, tmp_path):
        from PIL import Image

        from poindexter.services.video_renderers.shot_list_renderer import _render_brand_card

        out = str(tmp_path / "card_blank.png")
        ok = _render_brand_card(
            output_path=out, width=1080, height=1920, wordmark=""
        )

        assert ok is True
        with Image.open(out) as im:
            assert im.size == (1080, 1920)

    def test_card_survives_font_load_failure(self, tmp_path, monkeypatch):
        """Even if every font path fails, the solid navy field still saves."""
        from PIL import Image, ImageFont

        from poindexter.services.video_renderers import shot_list_renderer as slr

        def _boom(*a, **k):
            raise OSError("no fonts")

        monkeypatch.setattr(ImageFont, "truetype", _boom)
        monkeypatch.setattr(ImageFont, "load_default", _boom)

        out = str(tmp_path / "card_nofont.png")
        ok = slr._render_brand_card(
            output_path=out, width=640, height=360, wordmark="X"
        )

        assert ok is True
        with Image.open(out) as im:
            assert im.size == (640, 360)

    def test_wordmark_font_scales_without_linux_truetype_paths(self, monkeypatch):
        """On a host WITHOUT the Linux DejaVu paths (Windows/macOS operator or a
        fresh OSS install), the wordmark must still scale via
        load_default(size=…) — not collapse to the ~10px bitmap default that
        ignores size. Force truetype to miss and assert the rendered text height
        tracks the requested size."""
        from PIL import Image, ImageDraw, ImageFont

        from poindexter.services.video_renderers import shot_list_renderer as slr

        # Simulate a host with no DejaVu font FILES on disk: fail truetype for a
        # path string (the on-disk lookups) but let a file-like buffer through,
        # so Pillow's own load_default(size=…) — which builds its bundled font
        # from a BytesIO — still works. This is the Windows/macOS/OSS-install
        # shape the fix targets, reproduced on any CI platform.
        real_truetype = ImageFont.truetype

        def _no_font_files(font=None, *a, **k):
            if isinstance(font, str):
                raise OSError("no dejavu font files on this host")
            return real_truetype(font, *a, **k)

        monkeypatch.setattr(ImageFont, "truetype", _no_font_files)
        draw = ImageDraw.Draw(Image.new("RGB", (1920, 1080)))

        small = draw.textbbox((0, 0), "Glad Labs", font=slr._load_card_font(24))
        large = draw.textbbox((0, 0), "Glad Labs", font=slr._load_card_font(106))
        small_h = small[3] - small[1]
        large_h = large[3] - large[1]

        # The 106px font must render markedly taller than the 24px one, and far
        # above the ~11px bitmap floor that would prove the size was ignored.
        assert large_h > small_h * 2
        assert large_h > 40


class TestRenderPassHeroOrdering:
    """poindexter#966: the render pass is two VRAM-coherent phases — every
    image-gen call (non-hero shots AND hero init stills) completes before ANY
    wan animation, so the hero path's image-gen hard-unload can no longer
    poison the rest of the pass (e68e4fe8 substituted the identical 4 shots
    on two consecutive renders because a mid-list hero evicted image-gen)."""

    def _mixed_shots(self):
        return [
            Shot(idx=0, duration_s=5.0, intent="open", source="image_gen",
                 prompt="abstract gradient one", narration_offset_s=0.0),
            Shot(idx=1, duration_s=5.0, intent="hero a", source="generative",
                 prompt="hero subject one", motion="slow push-in",
                 narration_offset_s=5.0),
            Shot(idx=2, duration_s=5.0, intent="mid", source="image_kenburns",
                 prompt="abstract gradient two", kenburns_zoom=(1.0, 1.1),
                 narration_offset_s=10.0),
            Shot(idx=3, duration_s=5.0, intent="hero b", source="generative",
                 prompt="hero subject two", motion="gentle parallax",
                 narration_offset_s=15.0),
            Shot(idx=4, duration_s=5.0, intent="close", source="holdover",
                 narration_offset_s=20.0),
        ]

    @pytest.mark.asyncio
    async def test_all_stills_render_before_any_wan_animation(self, tmp_path):
        from poindexter.services.video_renderers import shot_list_renderer as slr

        calls: list[str] = []

        async def fake_still(*, prompt, output_path, **kwargs):
            calls.append(f"image_gen:{prompt}")
            with open(output_path, "wb") as fh:
                fh.write(b"png")
            return True

        async def fake_clip(*, prompt, output_path, image_path, **kwargs):
            calls.append(f"wan:{image_path}")
            with open(output_path, "wb") as fh:
                fh.write(b"mp4")
            return True, ""

        render_kwargs = dict(
            work_dir=tmp_path, image_gen_url="http://image-gen:9836",
            site_config=None, http_client_factory=None, pexels_key="",
            orientation="landscape", post_id="p-order",
        )
        with patch.object(slr, "_render_image_gen_image", fake_still), \
             patch.object(slr, "_render_generative_clip", fake_clip):
            states = await slr._render_pass(
                self._mixed_shots(), render_kwargs=render_kwargs,
            )

        # Phase property: every image-gen call precedes every wan call.
        first_wan = next(i for i, c in enumerate(calls) if c.startswith("wan:"))
        assert all(not c.startswith("image_gen:") for c in calls[first_wan:]), calls
        # 4 image-gen renders (idx 0 + idx 2 stills, idx 1 + idx 3 hero
        # init stills — idx 4 is a holdover) then 2 wan animations.
        assert sum(c.startswith("image_gen:") for c in calls) == 4
        assert sum(c.startswith("wan:") for c in calls) == 2

        # Results keyed to the right shots: heroes end as .mp4 clips.
        by_idx = {st.shot.idx: st for st in states}
        assert by_idx[1].result.success and by_idx[1].result.clip_path.endswith(".mp4")
        assert by_idx[3].result.success and by_idx[3].result.clip_path.endswith(".mp4")
        # The trailing holdover re-pointed from the hero's interim still to
        # the finished clip (pre-split semantics preserved).
        assert by_idx[4].is_reused
        assert by_idx[4].result.clip_path == by_idx[3].result.clip_path

    @pytest.mark.asyncio
    async def test_failed_hero_animation_falls_back_to_its_still(self, tmp_path):
        from poindexter.services.video_renderers import shot_list_renderer as slr

        async def fake_still(*, prompt, output_path, **kwargs):
            with open(output_path, "wb") as fh:
                fh.write(b"png")
            return True

        async def fake_clip(*, prompt, output_path, image_path, **kwargs):
            return False, "wan OOM"

        render_kwargs = dict(
            work_dir=tmp_path, image_gen_url="http://image-gen:9836",
            site_config=None, http_client_factory=None, pexels_key="",
            orientation="landscape", post_id="p-fb",
        )
        shots = [s for s in self._mixed_shots() if s.idx in (0, 1)]
        with patch.object(slr, "_render_image_gen_image", fake_still), \
             patch.object(slr, "_render_generative_clip", fake_clip), \
             patch.object(slr, "_emit_hero_fallback_finding") as fb:
            states = await slr._render_pass(shots, render_kwargs=render_kwargs)

        hero = next(st for st in states if st.shot.idx == 1)
        assert hero.result.success
        assert hero.result.clip_path.endswith(".png")  # Ken-Burns still fallback
        fb.assert_called_once()

    @pytest.mark.asyncio
    async def test_render_pass_clears_wan_before_stills(self, tmp_path):
        """Between-lanes half of poindexter#966: the prior lane's hero phase
        leaves wan resident, so the pass hard-unloads wan before its still
        phase whenever the list has image-gen-family work (1d10e119's long
        rendered clean while its short substituted 5/8 against resident wan)."""
        from poindexter.services.gpu_scheduler import gpu as real_gpu
        from poindexter.services.video_renderers import shot_list_renderer as slr

        async def fake_still(*, prompt, output_path, **kwargs):
            with open(output_path, "wb") as fh:
                fh.write(b"png")
            return True

        wan_unload = AsyncMock()
        render_kwargs = dict(
            work_dir=tmp_path, image_gen_url="http://image-gen:9836",
            site_config=None, http_client_factory=None, pexels_key="",
            orientation="landscape", post_id="p-wanclear",
        )
        shots = [s for s in self._mixed_shots() if s.idx == 0]  # image_gen only
        comfyui_unload = AsyncMock()
        with patch.object(slr, "_render_image_gen_image", fake_still), \
             patch.object(real_gpu, "_unload_wan", wan_unload), \
             patch.object(real_gpu, "_unload_comfyui", comfyui_unload):
            await slr._render_pass(shots, render_kwargs=render_kwargs)

        wan_unload.assert_awaited_once_with(hard=True)
        # The comfyui rung clears alongside wan (2026-08-15) — it holds its
        # loaded experts the same way and its /free declines when busy/absent.
        # Since 2026-12-22 both go through the shared ladder, which spells the
        # soft rung ``hard=False``; the full rung set is pinned in
        # test_stills_reclaim_ladder.py.
        comfyui_unload.assert_awaited_once_with(hard=False)

    @pytest.mark.asyncio
    async def test_render_pass_skips_wan_clear_without_image_gen_work(self, tmp_path):
        """An all-pexels/holdover list needs no image-gen, so evicting wan
        would be a pointless cold-reload tax on the next hero."""
        from poindexter.services.gpu_scheduler import gpu as real_gpu
        from poindexter.services.video_renderers import shot_list_renderer as slr

        wan_unload = AsyncMock()
        render_kwargs = dict(
            work_dir=tmp_path, image_gen_url="http://image-gen:9836",
            site_config=None, http_client_factory=None, pexels_key="",
            orientation="landscape", post_id="p-nowan",
        )
        shots = [
            Shot(idx=0, duration_s=5.0, intent="open", source="pexels",
                 query="server room", narration_offset_s=0.0),
        ]

        async def fake_pexels_video(**kwargs):
            return False

        async def fake_pexels_image(*, output_path, **kwargs):
            with open(output_path, "wb") as fh:
                fh.write(b"jpg")
            return True

        comfyui_unload = AsyncMock()
        with patch.object(slr, "_render_pexels_video", fake_pexels_video), \
             patch.object(slr, "_render_pexels_image", fake_pexels_image), \
             patch.object(real_gpu, "_unload_wan", wan_unload), \
             patch.object(real_gpu, "_unload_comfyui", comfyui_unload):
            await slr._render_pass(shots, render_kwargs=render_kwargs)

        wan_unload.assert_not_awaited()
        comfyui_unload.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_failed_hero_still_reaches_backfill_ladder(self, tmp_path):
        from poindexter.services.video_renderers import shot_list_renderer as slr

        async def fake_still(*, prompt, output_path, **kwargs):
            return False

        async def fake_clip(*args, **kwargs):
            raise AssertionError("wan must not be called when the still failed")

        render_kwargs = dict(
            work_dir=tmp_path, image_gen_url="http://image-gen:9836",
            site_config=None, http_client_factory=None, pexels_key="",
            orientation="landscape", post_id="p-nostill",
        )
        shots = [s for s in self._mixed_shots() if s.idx == 1]
        with patch.object(slr, "_render_image_gen_image", fake_still), \
             patch.object(slr, "_render_generative_clip", fake_clip):
            states = await slr._render_pass(shots, render_kwargs=render_kwargs)

        assert states[0].result.success is False
        assert "still render failed" in (states[0].result.error or "")


class TestBackfillPass:
    """A failed shot is filled with a card, not dropped."""

    def _failed_state(self, idx=0, source="image_gen"):
        from poindexter.schemas.video_shot_list import Shot
        from poindexter.services.video_renderers.shot_list_renderer import (
            ShotRenderResult,
            _ShotState,
        )

        shot = Shot(
            idx=idx, duration_s=6.0, intent="establish topic", source=source,
            prompt="isometric 3d, empty server hall", narration_offset_s=0.0,
        )
        res = ShotRenderResult(
            idx=idx, source=source, success=False,
            error="image-gen render returned no image",
        )
        return _ShotState(shot=shot, result=res, is_reused=False)

    @pytest.mark.asyncio
    async def test_failed_shot_filled_with_card(self, tmp_path):
        from poindexter.services.video_renderers.shot_list_renderer import _backfill_pass

        st = self._failed_state()
        render_kwargs = dict(
            work_dir=tmp_path, image_gen_url="", site_config=None,
            http_client_factory=None, pexels_key="", orientation="landscape",
            post_id="p1",
        )

        await _backfill_pass(
            [st], render_kwargs=render_kwargs, site_config=None,
            post_id="p1", width=1920, height=1080, wordmark="Glad Labs",
        )

        assert st.result.success is True
        assert st.result.clip_path.endswith("_card.png")
        assert st.rung == "card"
        assert st.result.duration_s == 6.0  # timeline slot preserved

    @pytest.mark.asyncio
    async def test_fallback_finding_carries_the_primary_failure_reason(
        self, tmp_path, monkeypatch
    ):
        """The finding must name WHY the primary failed, on both rungs.

        The reason has to be read before the ladder overwrites ``st.result``
        with its own success row — that row carries no error, so a read taken
        afterwards reports an empty reason on every single fallback. 306 of
        these findings accumulated saying only THAT a shot fell back.
        """
        from poindexter.services.video_renderers import shot_list_renderer as slr

        seen = []
        monkeypatch.setattr(
            slr, "emit_finding",
            lambda **kw: seen.append(kw) if kw.get("kind") == "shot_fallback" else None,
        )

        # rung 2 — cross-family substitute
        async def _fake_video(*, output_path, **kwargs):
            with open(output_path, "wb") as fh:
                fh.write(b"mp4")
            return True

        monkeypatch.setattr(slr, "_render_pexels_video", _fake_video)
        st = self._failed_state(source="image_gen")
        await slr._backfill_pass(
            [st], render_kwargs=dict(
                work_dir=tmp_path, image_gen_url="", site_config=None,
                http_client_factory=None, pexels_key="KEY",
                orientation="landscape", post_id="p1",
            ),
            site_config=None, post_id="p1", width=1920, height=1080,
            wordmark="Glad Labs",
        )
        assert st.rung == "substitute"
        assert seen, "no shot_fallback finding emitted"
        assert "image-gen render returned no image" in seen[-1]["body"]
        assert seen[-1]["extra"]["reason"] == "image-gen render returned no image"

        # rung 3 — brand card (no pexels key ⇒ substitute skipped)
        seen.clear()
        st2 = self._failed_state(source="image_gen")
        await slr._backfill_pass(
            [st2], render_kwargs=dict(
                work_dir=tmp_path, image_gen_url="", site_config=None,
                http_client_factory=None, pexels_key="",
                orientation="landscape", post_id="p2",
            ),
            site_config=None, post_id="p2", width=1920, height=1080,
            wordmark="Glad Labs",
        )
        assert st2.rung == "card"
        assert seen[-1]["extra"]["reason"] == "image-gen render returned no image"

    @pytest.mark.asyncio
    async def test_card_disabled_leaves_shot_dropped(self, tmp_path):
        from unittest.mock import MagicMock

        from poindexter.services.video_renderers.shot_list_renderer import _backfill_pass

        sc = MagicMock()
        sc.get.return_value = "false"  # video_fallback_card_enabled=false
        st = self._failed_state()
        render_kwargs = dict(
            work_dir=tmp_path, image_gen_url="", site_config=sc,
            http_client_factory=None, pexels_key="", orientation="landscape",
            post_id="p1",
        )

        await _backfill_pass(
            [st], render_kwargs=render_kwargs, site_config=sc,
            post_id="p1", width=1920, height=1080, wordmark="Glad Labs",
        )

        assert st.result.success is False
        assert st.rung == "dropped"

    @pytest.mark.asyncio
    async def test_successful_shot_untouched(self, tmp_path):
        from poindexter.schemas.video_shot_list import Shot
        from poindexter.services.video_renderers.shot_list_renderer import (
            ShotRenderResult,
            _backfill_pass,
            _ShotState,
        )

        shot = Shot(
            idx=1, duration_s=5.0, intent="x", source="pexels",
            query="server room", narration_offset_s=6.0,
        )
        st = _ShotState(
            shot=shot,
            result=ShotRenderResult(
                idx=1, source="pexels", success=True,
                clip_path="/tmp/real.mp4", duration_s=5.0,
            ),
            is_reused=False,
        )
        render_kwargs = dict(
            work_dir=tmp_path, image_gen_url="", site_config=None,
            http_client_factory=None, pexels_key="", orientation="landscape",
            post_id="p1",
        )

        await _backfill_pass(
            [st], render_kwargs=render_kwargs, site_config=None,
            post_id="p1", width=1920, height=1080, wordmark="Glad Labs",
        )

        assert st.result.clip_path == "/tmp/real.mp4"
        assert st.rung == "primary"


class TestCrossFamilySubstitute:
    """Rung 2: an image-gen-family failure retries as real Pexels footage;
    a pexels failure never routes to image-gen (no-AI-humans policy)."""

    def test_query_strips_style_modifier(self):
        from poindexter.schemas.video_shot_list import Shot
        from poindexter.services.video_renderers.shot_list_renderer import (
            _pexels_query_from_shot,
        )

        shot = Shot(
            idx=0, duration_s=6.0, intent="establish the data center",
            source="image_kenburns",
            prompt="flat vector illustration, empty server hall, cyan palette",
            kenburns_zoom=(1.0, 1.2),
            narration_offset_s=0.0,
        )
        assert _pexels_query_from_shot(shot) == "empty server hall"

    def test_query_falls_back_to_intent_when_prompt_has_no_subject(self):
        """A prompt that is only a style modifier yields no subject → intent."""
        from poindexter.schemas.video_shot_list import Shot
        from poindexter.services.video_renderers.shot_list_renderer import (
            _pexels_query_from_shot,
        )

        shot = Shot(
            idx=0, duration_s=6.0, intent="city skyline at night",
            source="image_gen", prompt="cyberpunk neon", narration_offset_s=0.0,
        )
        assert _pexels_query_from_shot(shot) == "city skyline at night"

    def test_query_survives_every_style_modifier_plus_noun(self):
        """EVERY modifier followed by a style noun must still yield the subject.

        Iterating ``_STYLE_MODIFIERS`` itself is the point: the original test
        only covered "flat vector illustration", one of the two entries that
        already carry the noun, so the broken eight went unnoticed until two
        published videos opened on the same stock muralist. A modifier added
        later cannot silently reintroduce the bug.
        """
        from poindexter.schemas.video_shot_list import Shot
        from poindexter.services.video_renderers.shot_list_renderer import (
            _STYLE_MODIFIERS,
            _pexels_query_from_shot,
        )

        for mod in _STYLE_MODIFIERS:
            for noun in ("illustration", "style", "render", "art"):
                prompt = f"{mod} {noun}, empty server hall, cyan palette"
                shot = Shot(
                    idx=0, duration_s=6.0, intent="INTENT-NOT-USED",
                    source="image_gen", prompt=prompt, narration_offset_s=0.0,
                )
                assert _pexels_query_from_shot(shot) == "empty server hall", (
                    f"{prompt!r} lost its subject"
                )

    def test_query_never_returns_a_bare_style_word(self):
        """A style word as the whole query is what fetched the muralist.

        ``Shot.intent`` is ``min_length=1``, so a subject-less prompt always
        lands on the intent rather than on the empty string — the empty return
        inside the helper is a belt-and-braces guard for non-schema callers,
        deliberately not asserted here as if it were reachable.
        """
        from poindexter.schemas.video_shot_list import Shot
        from poindexter.services.video_renderers.shot_list_renderer import (
            _STYLE_NOUNS,
            _pexels_query_from_shot,
        )

        for prompt in ("isometric 3d illustration", "low poly illustration",
                       "glassmorphism style", "watercolor render"):
            shot = Shot(
                idx=0, duration_s=6.0,
                intent="wind turbines beside a data center",
                source="image_gen", prompt=prompt, narration_offset_s=0.0,
            )
            got = _pexels_query_from_shot(shot)
            assert got == "wind turbines beside a data center", prompt
            assert got.lower() not in _STYLE_NOUNS

    def test_query_handles_production_prompts_that_shipped_the_muralist(self):
        """The exact shapes from the two affected published shot lists."""
        from poindexter.schemas.video_shot_list import Shot
        from poindexter.services.video_renderers.shot_list_renderer import (
            _pexels_query_from_shot,
        )

        cases = {
            "cyberpunk neon illustration, a contrast between old grey servers":
                "a contrast between old grey servers",
            "isometric 3D illustration, a massive foundation of concrete":
                "a massive foundation of concrete",
            "glassmorphism style, a series of translucent cubes":
                "a series of translucent cubes",
            "low poly illustration, a futuristic data center":
                "a futuristic data center",
            # the two that always worked must keep working
            "flat vector illustration, a cross-section of a cooling loop":
                "a cross-section of a cooling loop",
            "line art, a schematic of a GPU die":
                "a schematic of a GPU die",
        }
        for prompt, expected in cases.items():
            shot = Shot(
                idx=0, duration_s=6.0, intent="INTENT-NOT-USED",
                source="image_gen", prompt=prompt, narration_offset_s=0.0,
            )
            assert _pexels_query_from_shot(shot) == expected, prompt

    @pytest.mark.asyncio
    async def test_image_gen_failure_substitutes_pexels_video(
        self, tmp_path, monkeypatch
    ):
        from poindexter.services.video_renderers import shot_list_renderer as slr

        async def _fake_video(*, output_path, **kwargs):
            with open(output_path, "wb") as f:
                f.write(b"mp4")
            return True

        monkeypatch.setattr(slr, "_render_pexels_video", _fake_video)

        st = TestBackfillPass()._failed_state(source="image_gen")
        render_kwargs = dict(
            work_dir=tmp_path, image_gen_url="", site_config=None,
            http_client_factory=None, pexels_key="KEY",
            orientation="landscape", post_id="p1",
        )

        await slr._backfill_pass(
            [st], render_kwargs=render_kwargs, site_config=None,
            post_id="p1", width=1920, height=1080, wordmark="GL",
        )

        assert st.rung == "substitute"
        assert st.result.success is True
        assert st.result.clip_path.endswith("_sub.mp4")

    @pytest.mark.asyncio
    async def test_pexels_source_never_substitutes_to_image_gen(self, tmp_path):
        """A missed pexels shot must go straight to the card, never image-gen."""
        from poindexter.schemas.video_shot_list import Shot
        from poindexter.services.video_renderers.shot_list_renderer import (
            ShotRenderResult,
            _backfill_pass,
            _ShotState,
        )

        shot = Shot(
            idx=0, duration_s=5.0, intent="developer at desk",
            source="pexels", query="developer typing", narration_offset_s=0.0,
        )
        st = _ShotState(
            shot=shot,
            result=ShotRenderResult(
                idx=0, source="pexels", success=False,
                error="pexels miss at idx=0",
            ),
            is_reused=False,
        )
        render_kwargs = dict(
            work_dir=tmp_path, image_gen_url="", site_config=None,
            http_client_factory=None, pexels_key="KEY",
            orientation="landscape", post_id="p1",
        )

        await _backfill_pass(
            [st], render_kwargs=render_kwargs, site_config=None,
            post_id="p1", width=1920, height=1080, wordmark="GL",
        )

        assert st.rung == "card"  # NOT substitute — pexels never routes to image-gen


class TestFitSceneDurations:
    """Pure narration-fit layout: rescale director shots to span the voiceover."""

    def test_fits_already_is_noop(self):
        from poindexter.services.video_renderers.shot_list_renderer import _fit_scene_durations
        durs = [2.0, 5.0, 6.0, 5.0]
        # narration (17s) within tolerance of total (18s) → keep director durations
        out = _fit_scene_durations(durs, 17.0, max_shot_s=9.0)
        assert out == [(0, 2.0), (1, 5.0), (2, 6.0), (3, 5.0)]

    def test_video_longer_than_narration_is_noop(self):
        # Without shortfall_hold_s (the pre-compression contract every legacy
        # caller keeps) a shorter narration never triggers a re-layout.
        from poindexter.services.video_renderers.shot_list_renderer import _fit_scene_durations
        durs = [5.0, 5.0, 5.0]
        out = _fit_scene_durations(durs, 8.0, max_shot_s=9.0)  # narration shorter
        assert out == [(0, 5.0), (1, 5.0), (2, 5.0)]

    def test_compression_scales_down_to_narration_plus_hold(self):
        # The 2026-07 silent-tail shape: a ~300s director plan (estimated off
        # the podcast script) over a ~175s narration shipped ~2 minutes of
        # silent footage. With the hold set, the fit compresses proportionally
        # to narration + hold and preserves the director's pacing ratios.
        from poindexter.services.video_renderers.shot_list_renderer import _fit_scene_durations
        durs = [15.0, 25.0, 30.0, 30.0, 30.0, 30.0, 30.0, 30.0, 30.0, 30.0, 20.0]  # 300s
        out = _fit_scene_durations(
            durs, 175.0, max_shot_s=30.0, min_shot_s=2.0, shortfall_hold_s=3.0,
        )
        total = sum(d for _, d in out)
        assert abs(total - 178.0) < 0.05          # narration + hold
        assert len(out) == len(durs)              # no shot dropped, no cycling
        # Pacing preserved: the 15s hook stays exactly half a 30s hold.
        assert abs(out[0][1] * 2 - out[2][1]) < 0.01
        assert all(d >= 2.0 for _, d in out)      # floor holds

    def test_compression_noop_within_hold(self):
        # A deliberate outro beat (shortfall ≤ hold + tolerance) never churns
        # a re-layout — the video may outlive the voice by the hold.
        from poindexter.services.video_renderers.shot_list_renderer import _fit_scene_durations
        durs = [5.0, 5.0, 5.0]  # 15s
        out = _fit_scene_durations(
            durs, 12.0, max_shot_s=9.0, min_shot_s=2.0, shortfall_hold_s=3.0,
        )  # shortfall 3.0 ≤ hold(3) + tolerance(1)
        assert out == [(0, 5.0), (1, 5.0), (2, 5.0)]

    def test_compression_respects_min_shot_floor(self):
        # A pathological over-plan can't compress a shot into a subliminal
        # flicker: every shot floors at min_shot_s (the total then runs
        # modestly over the target — bounded, and strictly better than the
        # minutes-long silent tail it replaces).
        from poindexter.services.video_renderers.shot_list_renderer import _fit_scene_durations
        durs = [2.0, 30.0]
        out = _fit_scene_durations(
            durs, 3.0, max_shot_s=30.0, min_shot_s=2.0, shortfall_hold_s=0.0,
        )
        assert out[0][1] == 2.0                   # floored, not 0.19
        assert all(d >= 2.0 for _, d in out)

    def test_proportional_rescale_spans_narration_and_preserves_pacing(self):
        from poindexter.services.video_renderers.shot_list_renderer import _fit_scene_durations
        durs = [2.0, 5.0, 6.0, 5.0, 6.0, 6.0, 7.0, 8.0]  # 45s, avg 5.625
        out = _fit_scene_durations(durs, 54.0, max_shot_s=9.0)  # scale 1.2, gentle
        # Gentle regime = pure proportional rescale: exact span, one pass, the
        # director's pacing preserved. The 9s ceiling is a cycle-trigger, so the
        # longest shot may sit modestly over it here (9.6) rather than cycle.
        assert out == [
            (0, 2.4), (1, 6.0), (2, 7.2), (3, 6.0),
            (4, 7.2), (5, 7.2), (6, 8.4), (7, 9.6),
        ]
        assert abs(sum(d for _, d in out) - 54.0) < 0.05

    def test_large_scale_caps_per_shot_and_cycles(self):
        from poindexter.services.video_renderers.shot_list_renderer import _fit_scene_durations
        durs = [2.0, 5.0, 6.0, 5.0, 6.0, 6.0, 7.0, 8.0]  # 45s
        out = _fit_scene_durations(durs, 158.0, max_shot_s=9.0)  # scale 3.5
        total = sum(d for _, d in out)
        assert abs(total - 158.0) < 0.05
        assert all(d <= 9.0 + 1e-6 for _, d in out)   # ceiling holds
        assert len(out) > 8                            # cycled past the 8 shots
        assert out[8][0] == 0                          # wrapped back to shot 0

    def test_scene_count_guard_bounds_pathological_fill(self):
        from poindexter.services.video_renderers.shot_list_renderer import _fit_scene_durations
        out = _fit_scene_durations([1.0], 10_000.0, max_shot_s=1.0, max_scenes=50)
        assert len(out) == 50

    def test_empty_or_zero_total_returns_originals(self):
        from poindexter.services.video_renderers.shot_list_renderer import _fit_scene_durations
        assert _fit_scene_durations([], 30.0, max_shot_s=9.0) == []
        assert _fit_scene_durations([0.0, 0.0], 30.0, max_shot_s=9.0) == [(0, 0.0), (1, 0.0)]


class TestRenderShotListNarrationFit:
    """Part 1 (#867 + the 2026-07-31 silent-tail fix):
    ``render_shot_list(narration_fit=True)`` lays out the scenes to span the
    ACTUAL narration (probed via ffprobe) — stretching so the compositor never
    clones the final frame over an overhang (the frozen tail), and, with
    ``narration_fit_hold_s`` set, compressing so the visuals never outlive the
    voice by minutes (the silent tail). Off by default for the legacy
    ``video_service`` caller."""

    def _image_gen_shots(self, durations: list[float]) -> VideoShotList:
        # Alternate image_kenburns/image_gen (both render via the mocked
        # image-gen path) so the schema's "no >2 consecutive same-source" rule
        # never trips regardless of shot count.
        shots = [
            Shot(
                idx=i,
                duration_s=d,
                intent=f"still {i}",
                source="image_kenburns" if i % 2 == 0 else "image_gen",
                prompt=f"a clean abstract gradient backdrop variant {i}",
                kenburns_zoom=(1.0, 1.15) if i % 2 == 0 else None,
                narration_offset_s=float(sum(durations[:i])),
            )
            for i, d in enumerate(durations)
        ]
        return _build_shot_list(shots)

    async def _render_capture(self, tmp_path, monkeypatch, *, durations, probe_s, fit_kwargs):
        """Render a shot list through a mocked image-gen + compositor, returning
        ``(result, captured_scene_durations, probe_calls)``. ``probe_s`` is the
        stubbed narration duration; ``probe_calls`` counts ffprobe consultations
        so we can assert the OFF path never probes."""
        from poindexter.services.video_renderers import shot_list_renderer as slr

        shot_list = self._image_gen_shots(durations)
        audio_path = str(tmp_path / "narration.mp3")
        with open(audio_path, "wb") as f:
            f.write(b"fake audio")
        output_path = str(tmp_path / "final.mp4")

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.headers = {"content-type": "image/png"}
        mock_resp.content = b"fake-png-bytes"
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.post = AsyncMock(return_value=mock_resp)

        def _factory(*args, **kwargs):
            return mock_client

        captured: dict = {}

        class _MockCompositor:
            def __init__(self, site_config=None):
                self._sc = site_config

            async def compose(self, request, **kwargs):
                captured["scene_durs"] = [s.duration_s for s in request.scenes]
                with open(request.output_path, "wb") as fh:
                    fh.write(b"fake composed mp4 bytes")
                return MagicMock(
                    success=True,
                    output_path=request.output_path,
                    file_size_bytes=len(b"fake composed mp4 bytes"),
                    duration_s=probe_s,
                )

        probe_calls = {"n": 0}

        async def _fake_probe(path, *, ffprobe="ffprobe"):
            probe_calls["n"] += 1
            return probe_s

        monkeypatch.setattr(slr, "_probe_duration_s", _fake_probe, raising=False)

        with patch(
            "poindexter.services.media_compositors.ffmpeg_local.FFmpegLocalCompositor",
            _MockCompositor,
        ):
            result = await slr.render_shot_list(
                post_id="post-fit",
                shot_list=shot_list,
                audio_path=audio_path,
                output_path=output_path,
                image_gen_url="http://image-gen:9836",
                site_config=None,
                pool=None,
                http_client_factory=_factory,
                **fit_kwargs,
            )
        return result, captured.get("scene_durs", []), probe_calls["n"]

    @pytest.mark.asyncio
    async def test_narration_fit_rescales_scenes_to_narration(self, tmp_path, monkeypatch):
        """3×15s = 45s of shots, narration 54s → scenes laid out to span ~54s."""
        result, scene_durs, probe_calls = await self._render_capture(
            tmp_path,
            monkeypatch,
            durations=[15.0, 15.0, 15.0],
            probe_s=54.0,
            fit_kwargs={"narration_fit": True, "narration_fit_max_shot_s": 20.0},
        )
        assert result.success is True
        assert probe_calls == 1
        assert abs(sum(scene_durs) - 54.0) < 0.1

    @pytest.mark.asyncio
    async def test_narration_fit_compresses_over_planned_scenes(self, tmp_path, monkeypatch):
        """45s of shots over a 30s narration + 3s hold → scenes span ~33s
        (the silent-tail fix: the visuals no longer outlive the voice)."""
        result, scene_durs, probe_calls = await self._render_capture(
            tmp_path,
            monkeypatch,
            durations=[15.0, 15.0, 15.0],
            probe_s=30.0,
            fit_kwargs={
                "narration_fit": True,
                "narration_fit_max_shot_s": 30.0,
                "narration_fit_min_shot_s": 2.0,
                "narration_fit_hold_s": 3.0,
            },
        )
        assert result.success is True
        assert probe_calls == 1
        assert abs(sum(scene_durs) - 33.0) < 0.1

    @pytest.mark.asyncio
    async def test_narration_fit_off_keeps_director_durations(self, tmp_path, monkeypatch):
        """Default (legacy video_service caller): scenes keep the director's
        45s total; no probe. (Both media atoms opt IN since the silent-tail
        fix — this pins the renderer's own default, not the atom wiring.)"""
        result, scene_durs, probe_calls = await self._render_capture(
            tmp_path,
            monkeypatch,
            durations=[15.0, 15.0, 15.0],
            probe_s=54.0,
            fit_kwargs={},  # narration_fit defaults False
        )
        assert result.success is True
        assert probe_calls == 0
        assert scene_durs == [15.0, 15.0, 15.0]


class _HeroSC:
    """Minimal SiteConfig stub for the hero geometry / motion tests."""

    def __init__(self, cfg: dict | None = None):
        self._cfg = cfg or {}

    def get(self, k, d=None):
        return self._cfg.get(k, d)

    def get_int(self, k, d=0):
        return int(self._cfg.get(k, d))


class TestHeroRenderDims:
    """_hero_render_dims — TI2V-5B geometry resolution + portrait swap."""

    def test_defaults_landscape(self):
        """480P, not 720P (poindexter#992): i2v activation memory scales
        ~quadratically with the plate, and at 1280x704 the model peaked
        ~25-26GB — OOM against a single co-resident on a 32GB card, and
        impossible on a consumer 8-16GB one."""
        import poindexter.services.video_renderers.shot_list_renderer as mod
        assert mod._hero_render_dims("landscape", None) == (832, 480, 24)

    def test_portrait_swaps_width_height(self):
        """The 9:16 short lane gets a vertical hero clip — before this,
        shorts letterboxed a landscape clip into a 1080×1920 canvas."""
        import poindexter.services.video_renderers.shot_list_renderer as mod
        assert mod._hero_render_dims("portrait", None) == (480, 832, 24)

    def test_settings_override(self):
        import poindexter.services.video_renderers.shot_list_renderer as mod
        sc = _HeroSC({
            "video_hero_width": "832",
            "video_hero_height": "480",
            "video_hero_fps": "16",
        })
        assert mod._hero_render_dims("landscape", sc) == (832, 480, 16)
        assert mod._hero_render_dims("portrait", sc) == (480, 832, 16)


class TestComposeHeroWanPrompt:
    """_compose_hero_wan_prompt — the i2v prompt = still description + motion."""

    def test_directors_motion_rides_the_prompt(self):
        import poindexter.services.video_renderers.shot_list_renderer as mod
        out = mod._compose_hero_wan_prompt(
            "flat vector illustration, data river",
            "slow push-in; particles drift upward",
            None,
        )
        assert out == (
            "flat vector illustration, data river. "
            "Camera and motion: slow push-in; particles drift upward"
        )

    def test_missing_motion_gets_default_direction(self):
        """A frozen pre-motion-field list still gets motion language —
        re-sending only the still's description animates nothing."""
        import poindexter.services.video_renderers.shot_list_renderer as mod
        out = mod._compose_hero_wan_prompt("neon GPU die", None, None)
        assert out.startswith("neon GPU die. Camera and motion: ")
        assert mod._HERO_MOTION_FALLBACK in out

    def test_default_direction_is_operator_tunable(self):
        import poindexter.services.video_renderers.shot_list_renderer as mod
        sc = _HeroSC({"video_hero_motion_default": "gentle ripple only"})
        out = mod._compose_hero_wan_prompt("neon GPU die", "", sc)
        assert out == "neon GPU die. Camera and motion: gentle ripple only"

    def test_blank_still_prompt_returns_direction_alone(self):
        import poindexter.services.video_renderers.shot_list_renderer as mod
        assert mod._compose_hero_wan_prompt("", "drift", None) == "drift"

    def test_missing_still_prompt_returns_direction_alone(self):
        """``Shot.prompt`` is optional, and the renderer passes it straight in."""
        import poindexter.services.video_renderers.shot_list_renderer as mod
        assert mod._compose_hero_wan_prompt(None, "drift", None) == "drift"


class TestHeroMotionThreading:
    """The composed prompt + lane geometry reach Wan21Provider.fetch."""

    @pytest.mark.asyncio
    async def test_provider_receives_motion_composed_prompt(self, tmp_path):
        import poindexter.services.video_renderers.shot_list_renderer as mod
        from poindexter.services.video_providers import wan2_1 as wan21_mod

        shot = Shot(
            idx=0, duration_s=5.0, intent="hero", source="generative",
            prompt="cinematic illustration, data canyon",
            motion="slow dolly forward as streams flow",
            narration_offset_s=0.0,
        )
        captured: dict = {}

        async def _fake_fetch(self, prompt, config):
            captured["prompt"] = prompt
            captured.update(config)
            with open(config["output_path"], "wb") as f:
                f.write(b"MP4")
            return [MagicMock(file_path=config["output_path"])]

        async def _fake_image_gen(*, prompt, output_path, **kw):
            captured["still_prompt"] = prompt
            captured["still_dims"] = (kw.get("width"), kw.get("height"))
            with open(output_path, "wb") as f:
                f.write(b"\x89PNG")
            return True

        with patch.object(wan21_mod.Wan21Provider, "fetch", _fake_fetch), \
                patch.object(mod, "_render_image_gen_image", _fake_image_gen):
            result = await _render_one_shot(
                shot, prior_clip=None, work_dir=tmp_path,
                image_gen_url="http://x", site_config=None,
                http_client_factory=AsyncMock, orientation="portrait")

        assert result.success is True
        # The still keeps the raw image prompt; the wan call gets the
        # motion-composed one.
        assert captured["still_prompt"] == "cinematic illustration, data canyon"
        assert captured["prompt"] == (
            "cinematic illustration, data canyon. "
            "Camera and motion: slow dolly forward as streams flow"
        )
        # Portrait lane: the still AND the clip are requested vertical.
        assert captured["still_dims"] == (480, 832)
        assert (captured["width"], captured["height"]) == (480, 832)
        assert captured["fps"] == 24


class TestHeroReliability:
    """#899 reliability half: wan ready-wait before the hero phase + the
    frame-delta motion gate — 44 still-fallbacks in one week traced mostly to
    animate calls racing a cold-booting wan-server, and dead-motion clips
    sailing past single-frame vision QA."""

    def _hero_shot(self):
        return Shot(idx=0, duration_s=5.0, intent="hero", source="generative",
                    prompt="hero subject", motion="slow push", narration_offset_s=0.0)

    @pytest.mark.asyncio
    async def test_hero_phase_waits_for_wan(self, tmp_path):
        from poindexter.services.video_renderers import shot_list_renderer as slr

        async def fake_still(*, prompt, output_path, **kwargs):
            with open(output_path, "wb") as fh:
                fh.write(b"png")
            return True

        async def fake_clip(*, output_path, **kwargs):
            with open(output_path, "wb") as fh:
                fh.write(b"mp4")
            return True, ""

        wait_mock = AsyncMock(return_value=True)
        render_kwargs = dict(
            work_dir=tmp_path, image_gen_url="http://image-gen:9836",
            site_config=None, http_client_factory=None, pexels_key="",
            orientation="landscape", post_id="p-wait",
        )
        with patch.object(slr, "_render_image_gen_image", fake_still), \
             patch.object(slr, "_render_generative_clip", fake_clip), \
             patch.object(slr, "_wait_wan_ready", wait_mock), \
             patch.object(slr, "_clip_has_motion", AsyncMock(return_value=True)):
            await slr._render_pass([self._hero_shot()], render_kwargs=render_kwargs)
        wait_mock.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_no_heroes_no_wait(self, tmp_path):
        from poindexter.services.video_renderers import shot_list_renderer as slr

        async def fake_still(*, prompt, output_path, **kwargs):
            with open(output_path, "wb") as fh:
                fh.write(b"png")
            return True

        wait_mock = AsyncMock(return_value=True)
        shots = [Shot(idx=0, duration_s=5.0, intent="still", source="image_gen",
                      prompt="backdrop", narration_offset_s=0.0)]
        render_kwargs = dict(
            work_dir=tmp_path, image_gen_url="http://image-gen:9836",
            site_config=None, http_client_factory=None, pexels_key="",
            orientation="landscape", post_id="p-nowait",
        )
        with patch.object(slr, "_render_image_gen_image", fake_still), \
             patch.object(slr, "_wait_wan_ready", wait_mock):
            await slr._render_pass(shots, render_kwargs=render_kwargs)
        wait_mock.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_dead_motion_clip_falls_back_to_still_with_finding(self, tmp_path):
        from poindexter.services.video_renderers import shot_list_renderer as slr

        still = tmp_path / "shot_00.png"
        still.write_bytes(b"png")

        async def fake_clip(*, output_path, **kwargs):
            with open(output_path, "wb") as fh:
                fh.write(b"mp4")
            return True, ""

        with patch.object(slr, "_render_generative_clip", fake_clip), \
             patch.object(slr, "_clip_has_motion", AsyncMock(return_value=False)), \
             patch.object(slr, "emit_finding") as fb:
            result = await slr._animate_hero(
                self._hero_shot(), still_path=str(still),
                site_config=None, orientation="landscape", post_id="p-dead",
            )
        assert result.success
        assert result.clip_path == str(still)  # fell back to its own still
        kinds = [c.kwargs.get("kind") for c in fb.call_args_list]
        assert "hero_motion_dead" in kinds

    @pytest.mark.asyncio
    async def test_live_motion_clip_kept(self, tmp_path):
        from poindexter.services.video_renderers import shot_list_renderer as slr

        still = tmp_path / "shot_00.png"
        still.write_bytes(b"png")

        async def fake_clip(*, output_path, **kwargs):
            with open(output_path, "wb") as fh:
                fh.write(b"mp4")
            return True, ""

        with patch.object(slr, "_render_generative_clip", fake_clip), \
             patch.object(slr, "_clip_has_motion", AsyncMock(return_value=True)):
            result = await slr._animate_hero(
                self._hero_shot(), still_path=str(still),
                site_config=None, orientation="landscape", post_id="p-live",
            )
        assert result.clip_path.endswith(".mp4")

    @pytest.mark.asyncio
    async def test_motion_check_fails_open_on_probe_error(self, tmp_path):
        from poindexter.services.video_renderers import shot_list_renderer as slr

        with patch.object(slr, "_probe_duration_s", AsyncMock(return_value=None)):
            assert await slr._clip_has_motion(
                "/nonexistent.mp4", min_delta=2.0, work_dir=tmp_path,
            ) is True


class TestGenerativeProviderSelection:
    """``video_generative_provider`` seam (2026-08-15): the renderer picks
    the animator per clip from settings — ``wan21`` (default) or
    ``comfyui`` — and surfaces the chosen provider's ``last_error`` when it
    returns nothing (poindexter#996's intent, now honoured for both)."""

    class _Sc:
        def __init__(self, provider):
            self._provider = provider

        def get(self, key, default=None):
            if key == "video_generative_provider":
                return self._provider
            return default

    @staticmethod
    def _provider_mock(name, results=None, last_error=""):
        inst = MagicMock()
        inst.fetch = AsyncMock(return_value=results or [])
        inst.last_error = last_error
        cls = MagicMock(return_value=inst)
        cls.__name__ = name
        return cls, inst

    @pytest.mark.asyncio
    async def test_default_routes_to_wan(self, tmp_path):
        from poindexter.services.video_renderers import shot_list_renderer as slr

        wan_cls, wan_inst = self._provider_mock("Wan21Provider")
        comfy_cls, comfy_inst = self._provider_mock("ComfyUIProvider")
        with patch("poindexter.services.video_providers.wan2_1.Wan21Provider", wan_cls), \
             patch(
                 "poindexter.services.video_providers.comfyui.ComfyUIProvider", comfy_cls,
             ), \
             patch.object(slr, "_clear_image_gen_for_hero", AsyncMock()):
            ok, reason = await slr._render_generative_clip(
                prompt="p", output_path=str(tmp_path / "o.mp4"),
                image_path=None, duration_s=5, site_config=self._Sc(""),
            )
        assert not ok
        wan_inst.fetch.assert_awaited_once()
        comfy_inst.fetch.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_comfyui_setting_routes_to_comfyui(self, tmp_path):
        from poindexter.services.video_renderers import shot_list_renderer as slr

        wan_cls, wan_inst = self._provider_mock("Wan21Provider")
        comfy_cls, comfy_inst = self._provider_mock(
            "ComfyUIProvider",
            last_error="comfyui not ready at http://x:8188 after 90s",
        )
        with patch("poindexter.services.video_providers.wan2_1.Wan21Provider", wan_cls), \
             patch(
                 "poindexter.services.video_providers.comfyui.ComfyUIProvider", comfy_cls,
             ), \
             patch.object(slr, "_clear_image_gen_for_hero", AsyncMock()):
            ok, reason = await slr._render_generative_clip(
                prompt="p", output_path=str(tmp_path / "o.mp4"),
                image_path=None, duration_s=5,
                site_config=self._Sc("comfyui"),
            )
        assert not ok
        comfy_inst.fetch.assert_awaited_once()
        wan_inst.fetch.assert_not_awaited()
        # The provider's own diagnosis travels into the fallback finding.
        assert "comfyui not ready" in reason

    @pytest.mark.asyncio
    async def test_settings_failure_falls_back_to_wan(self, tmp_path):
        from poindexter.services.video_renderers import shot_list_renderer as slr

        class _BrokenSc:
            def get(self, key, default=None):
                raise RuntimeError("settings store down")

        wan_cls, wan_inst = self._provider_mock("Wan21Provider")
        with patch("poindexter.services.video_providers.wan2_1.Wan21Provider", wan_cls), \
             patch.object(slr, "_clear_image_gen_for_hero", AsyncMock()):
            ok, _ = await slr._render_generative_clip(
                prompt="p", output_path=str(tmp_path / "o.mp4"),
                image_path=None, duration_s=5, site_config=_BrokenSc(),
            )
        assert not ok
        wan_inst.fetch.assert_awaited_once()


class TestEndcardPlanning:
    """Pure end-card planning (2026-08-25): SRT parsing, CTA-start detection,
    and the content/card window split. The invariant under test everywhere:
    ``content_target + card_s == narration + hold`` — the card absorbs the
    trailing hold so media.qa's Check A total never moves."""

    _SRT = (
        "1\n00:00:00,000 --> 00:00:25,000\nthe body of the video runs here\n\n"
        "2\n00:00:25,000 --> 00:00:50,000\nmore body content before the outro\n\n"
        "3\n00:00:50,000 --> 00:00:52,000\nFollow for more —\n\n"
        "4\n00:00:52,000 --> 00:00:54,000\nlike and subscribe.\n"
    )
    _CTA = "Follow for more — like and subscribe."

    def test_parse_srt_cues(self):
        from poindexter.services.video_renderers.shot_list_renderer import _parse_srt_cues

        cues = _parse_srt_cues(self._SRT)
        assert len(cues) == 4
        assert cues[2] == (50.0, 52.0, "Follow for more —")

    def test_parse_srt_tolerates_junk_blocks(self):
        from poindexter.services.video_renderers.shot_list_renderer import _parse_srt_cues

        assert _parse_srt_cues("") == []
        assert _parse_srt_cues("not\nan srt\n\nat all") == []

    def test_detect_cta_start_exact_tail(self):
        from poindexter.services.video_renderers.shot_list_renderer import (
            _detect_cta_start_s,
            _parse_srt_cues,
        )

        start = _detect_cta_start_s(_parse_srt_cues(self._SRT), self._CTA)
        assert start == 50.0

    def test_detect_cta_anchored_at_end_ignores_body_echo(self):
        # The CTA phrase appearing in the BODY must not pull the card early —
        # detection accumulates from the END only.
        from poindexter.services.video_renderers.shot_list_renderer import (
            _detect_cta_start_s,
            _parse_srt_cues,
        )

        srt = (
            "1\n00:00:00,000 --> 00:00:10,000\nfollow for more like and subscribe early echo\n\n"
            "2\n00:00:10,000 --> 00:00:50,000\nbody content continues at length here\n\n"
            "3\n00:00:50,000 --> 00:00:54,000\nFollow for more — like and subscribe.\n"
        )
        assert _detect_cta_start_s(_parse_srt_cues(srt), self._CTA) == 50.0

    def test_detect_cta_fuzzy_asr_text(self):
        # Raw-ASR fallback captions mishear a word — still above the 0.7 floor.
        from poindexter.services.video_renderers.shot_list_renderer import (
            _detect_cta_start_s,
            _parse_srt_cues,
        )

        srt = (
            "1\n00:00:00,000 --> 00:00:50,000\nbody\n\n"
            "2\n00:00:50,000 --> 00:00:54,000\nfollow four more like and subscribe\n"
        )
        assert _detect_cta_start_s(_parse_srt_cues(srt), self._CTA) == 50.0

    def test_detect_cta_no_match_returns_none(self):
        from poindexter.services.video_renderers.shot_list_renderer import (
            _detect_cta_start_s,
            _parse_srt_cues,
        )

        srt = "1\n00:00:50,000 --> 00:00:54,000\ncompletely unrelated closing words here\n"
        assert _detect_cta_start_s(_parse_srt_cues(srt), self._CTA) is None
        assert _detect_cta_start_s([], self._CTA) is None
        assert _detect_cta_start_s(_parse_srt_cues(srt), "") is None

    def test_plan_srt_timed_window(self):
        from poindexter.services.video_renderers.shot_list_renderer import _plan_endcard

        plan = _plan_endcard(
            narration_s=54.0, hold_s=3.0, cta_text=self._CTA,
            srt_text=self._SRT, min_card_s=2.5, max_card_s=8.0,
        )
        assert plan is not None
        content, card = plan
        assert card == 7.0  # (54 + 3) − 50
        assert content == 50.0
        assert abs((content + card) - 57.0) < 1e-6

    def test_plan_rate_estimate_fallback(self):
        from poindexter.services.video_renderers.shot_list_renderer import _plan_endcard

        plan = _plan_endcard(
            narration_s=54.0, hold_s=3.0, cta_text="six words in this cta here",
            srt_text="", min_card_s=2.5, max_card_s=8.0,
        )
        assert plan is not None
        content, card = plan
        # 6 words / 2.5 wps = 2.4s of CTA + 3s hold = 5.4s card.
        assert abs(card - 5.4) < 0.05
        assert abs((content + card) - 57.0) < 1e-6

    def test_plan_clamps_to_max(self):
        from poindexter.services.video_renderers.shot_list_renderer import _plan_endcard

        srt = (
            "1\n00:00:00,000 --> 00:00:40,000\nbody\n\n"
            "2\n00:00:40,000 --> 00:00:54,000\nFollow for more — like and subscribe.\n"
        )
        plan = _plan_endcard(
            narration_s=54.0, hold_s=3.0, cta_text=self._CTA,
            srt_text=srt, min_card_s=2.5, max_card_s=8.0,
        )
        assert plan is not None
        content, card = plan
        assert card == 8.0  # raw 17s window clamped to max
        assert content == 49.0  # invariant holds

    def test_plan_skips_when_no_cta(self):
        from poindexter.services.video_renderers.shot_list_renderer import _plan_endcard

        assert _plan_endcard(
            narration_s=54.0, hold_s=3.0, cta_text="  ",
            srt_text=self._SRT, min_card_s=2.5, max_card_s=8.0,
        ) is None

    def test_plan_skips_tiny_video(self):
        # total/3 cap would shrink the card below min → skip, not flash.
        from poindexter.services.video_renderers.shot_list_renderer import _plan_endcard

        assert _plan_endcard(
            narration_s=5.0, hold_s=1.0, cta_text=self._CTA,
            srt_text="", min_card_s=2.5, max_card_s=8.0,
        ) is None

    def test_tagline_resolution(self):
        from poindexter.services.video_renderers.shot_list_renderer import (
            _resolve_endcard_tagline,
        )

        class _SC:
            def __init__(self, values):
                self._v = values

            def get(self, key, default=None):
                return self._v.get(key, default)

        assert _resolve_endcard_tagline(None) == ""
        assert _resolve_endcard_tagline(
            _SC({"video_endcard_tagline": "watch more at gladlabs.io"}),
        ) == "watch more at gladlabs.io"
        # Unset ⇒ derive from site_domain.
        assert _resolve_endcard_tagline(
            _SC({"site_domain": "gladlabs.io"}),
        ) == "gladlabs.io"
        # Whitespace-only = explicit wordmark-only opt-out, no derivation.
        assert _resolve_endcard_tagline(
            _SC({"video_endcard_tagline": " ", "site_domain": "gladlabs.io"}),
        ) == ""

    def test_brand_card_tagline_and_placement(self, tmp_path):
        # Portrait end-card: wordmark centered in the UPPER third (y_frac
        # 0.30) so the middle-centered burned captions never cover it, with
        # the tagline line below. Verified by pixel bands: cyan-ish pixels in
        # the upper band, none dead-center.
        from PIL import Image

        from poindexter.services.video_renderers.shot_list_renderer import _render_brand_card

        out = str(tmp_path / "endcard.png")
        ok = _render_brand_card(
            output_path=out, width=540, height=960, wordmark="Glad Labs",
            tagline="gladlabs.io", wordmark_y_frac=0.30,
        )
        assert ok
        img = Image.open(out)
        px = img.load()

        def band_has_text(y0, y1):
            for y in range(y0, y1, 3):
                for x in range(0, 540, 5):
                    r, g, b = px[x, y][:3]
                    if g > 120 and b > 120:  # cyan wordmark / slate tagline
                        return True
            return False

        assert band_has_text(int(960 * 0.2), int(960 * 0.45))  # wordmark+tagline
        assert not band_has_text(int(960 * 0.55), int(960 * 0.75))  # clear center


class TestRenderShotListEndcard:
    """Integration: ``render_shot_list`` appends the branded card as a SCENE
    covering the CTA window — content fitted to end where the card begins,
    ``shots_*`` counters untouched (the card is never a fallback failure)."""

    _CTA = "Follow for more — like and subscribe."

    def _image_gen_shots(self, durations: list[float]) -> VideoShotList:
        shots = [
            Shot(
                idx=i,
                duration_s=d,
                intent=f"still {i}",
                source="image_kenburns" if i % 2 == 0 else "image_gen",
                prompt=f"a clean abstract gradient backdrop variant {i}",
                kenburns_zoom=(1.0, 1.15) if i % 2 == 0 else None,
                narration_offset_s=float(sum(durations[:i])),
            )
            for i, d in enumerate(durations)
        ]
        return _build_shot_list(shots)

    async def _render(self, tmp_path, monkeypatch, *, cta_text, srt_text=None,
                      endcard_off=False):
        from poindexter.services.video_renderers import shot_list_renderer as slr

        shot_list = self._image_gen_shots([15.0, 15.0, 15.0])
        audio_path = str(tmp_path / "narration.mp3")
        with open(audio_path, "wb") as f:
            f.write(b"fake audio")
        caption_path = None
        if srt_text is not None:
            caption_path = str(tmp_path / "caps.srt")
            with open(caption_path, "w", encoding="utf-8") as f:
                f.write(srt_text)

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.headers = {"content-type": "image/png"}
        mock_resp.content = b"fake-png-bytes"
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.post = AsyncMock(return_value=mock_resp)

        captured: dict = {}

        class _MockCompositor:
            def __init__(self, site_config=None):
                pass

            async def compose(self, request, **kwargs):
                captured["scenes"] = [
                    (s.clip_path, s.duration_s) for s in request.scenes
                ]
                with open(request.output_path, "wb") as fh:
                    fh.write(b"fake mp4")
                return MagicMock(
                    success=True, output_path=request.output_path,
                    file_size_bytes=8, duration_s=57.0,
                )

        async def _fake_probe(path, *, ffprobe="ffprobe"):
            return 54.0

        monkeypatch.setattr(slr, "_probe_duration_s", _fake_probe, raising=False)
        if endcard_off:
            monkeypatch.setattr(slr, "_endcard_enabled", lambda sc: False)

        with patch(
            "poindexter.services.media_compositors.ffmpeg_local.FFmpegLocalCompositor",
            _MockCompositor,
        ):
            result = await slr.render_shot_list(
                post_id="post-endcard",
                shot_list=shot_list,
                audio_path=audio_path,
                output_path=str(tmp_path / "final.mp4"),
                image_gen_url="http://image-gen:9836",
                site_config=None,
                pool=None,
                http_client_factory=lambda *a, **k: mock_client,
                narration_fit=True,
                narration_fit_max_shot_s=20.0,
                narration_fit_min_shot_s=2.0,
                narration_fit_hold_s=3.0,
                caption_path=caption_path,
                endcard_cta_text=cta_text,
            )
        return result, captured.get("scenes", [])

    @pytest.mark.asyncio
    async def test_endcard_scene_appended_with_srt_timing(self, tmp_path, monkeypatch):
        srt = (
            "1\n00:00:00,000 --> 00:00:25,000\nbody one\n\n"
            "2\n00:00:25,000 --> 00:00:50,000\nbody two\n\n"
            "3\n00:00:50,000 --> 00:00:52,000\nFollow for more —\n\n"
            "4\n00:00:52,000 --> 00:00:54,000\nlike and subscribe.\n"
        )
        result, scenes = await self._render(
            tmp_path, monkeypatch, cta_text=self._CTA, srt_text=srt,
        )
        assert result.success is True
        assert len(scenes) == 4  # 3 content + 1 card
        clip, dur = scenes[-1]
        assert clip.endswith("endcard.png")
        assert abs(dur - 7.0) < 0.01  # (54 + 3) − 50
        assert abs(sum(d for _, d in scenes) - 57.0) < 0.1  # narration + hold
        assert abs(sum(d for _, d in scenes[:-1]) - 50.0) < 0.1
        # The deliberate card is a SCENE, never a shot: the real-source ship
        # gate's counters must not see it.
        assert result.shots_total == 3
        assert result.shots_carded == 0

    @pytest.mark.asyncio
    async def test_endcard_disabled_keeps_layout(self, tmp_path, monkeypatch):
        result, scenes = await self._render(
            tmp_path, monkeypatch, cta_text=self._CTA, endcard_off=True,
        )
        assert result.success is True
        assert len(scenes) == 3
        assert not any(c.endswith("endcard.png") for c, _ in scenes)

    @pytest.mark.asyncio
    async def test_empty_cta_keeps_layout(self, tmp_path, monkeypatch):
        result, scenes = await self._render(tmp_path, monkeypatch, cta_text="")
        assert result.success is True
        assert len(scenes) == 3
        assert not any(c.endswith("endcard.png") for c, _ in scenes)

    @pytest.mark.asyncio
    async def test_rate_estimate_without_srt(self, tmp_path, monkeypatch):
        # No caption track: the card window comes from the speech-rate
        # estimate — still appended, invariant still holds.
        result, scenes = await self._render(
            tmp_path, monkeypatch, cta_text=self._CTA, srt_text=None,
        )
        assert result.success is True
        assert len(scenes) == 4
        assert scenes[-1][0].endswith("endcard.png")
        assert abs(sum(d for _, d in scenes) - 57.0) < 0.1


class TestTopicEscalationHelpers:
    """Off-topic stock escalation (2026-08-27 operator report: "footage
    generally not related to the topic"). Vision QA already flagged these —
    52 pexels shots over 14 days averaged 29.9/100 — but the only repair was
    the next-ranked result of the same bad query."""

    def test_human_nouns_veto_escalation(self):
        from poindexter.services.video_renderers.shot_list_renderer import (
            _names_human_subject,
        )

        assert _names_human_subject("a developer at a laptop", "")
        assert _names_human_subject("", "show the team celebrating")
        assert _names_human_subject("close up of hands typing", "")
        assert not _names_human_subject("circuit board macro", "abstract data")
        assert not _names_human_subject("", "")
        # Substring-only matches must NOT trip it ("human" inside "humanity"
        # is a word; "manual" contains "man" but is not a person).
        assert not _names_human_subject("manual override switch", "")

    def test_ai_prompt_uses_the_intent_and_never_the_failed_query(self):
        from poindexter.services.video_renderers.shot_list_renderer import (
            _ai_prompt_from_stock_shot,
        )

        shot = Shot(
            idx=2, duration_s=4.0,
            intent="error rates climb on multi-speaker audio",
            source="pexels", query="analyst reading dashboard screen",
            narration_offset_s=0.0,
        )
        out = _ai_prompt_from_stock_shot(shot, style="cyberpunk neon")
        assert out.startswith("cyberpunk neon,")
        assert "error rates climb" in out
        # The query missed twice, and its camera nouns (a dashboard screen)
        # come out of an image model covered in writing the OCR gate rejects.
        assert "dashboard" not in out
        assert "empty unpopulated scene" in out  # human-free by construction

    def test_ai_prompt_prefers_the_wordless_subject(self):
        from poindexter.services.video_renderers.shot_list_renderer import (
            _ai_prompt_from_stock_shot,
        )

        shot = Shot(
            idx=2, duration_s=4.0, intent="error rates climb", source="pexels",
            query="busy city street", narration_offset_s=0.0,
        )
        out = _ai_prompt_from_stock_shot(
            shot, style="line art", subject="a dam wall cracking under rising water",
        )
        assert "a dam wall cracking under rising water" in out
        assert "error rates climb" not in out and "busy city street" not in out

    def test_clean_image_subject_keeps_a_wordless_metaphor(self):
        from poindexter.services.video_renderers.shot_list_renderer import (
            _clean_image_subject,
        )

        good = "small drones lining up at a single glowing gate"
        assert _clean_image_subject(good) == good
        assert _clean_image_subject(f'Subject: "{good}."\nextra') == good

    def test_clean_image_subject_rejects_writing_echoes_and_bad_lengths(self):
        from poindexter.services.video_renderers.shot_list_renderer import (
            _clean_image_subject,
        )

        for bad in (
            "diverging lines graph screen with glowing axes",   # draws labels
            "close up of computer code scrolling on monitor",   # draws code
            "a dashboard of glowing numbers above a server",
            "Here is a wordless subject for the shot",          # preamble
            "Describe two towers linked by light",              # echo
            "the subject is a bridge of light",                 # echo
            "towers",                                           # too short
            " ".join(["light"] * 30),                           # runaway
            "",
        ):
            assert _clean_image_subject(bad) == "", bad

    def test_ai_prompt_survives_missing_fields(self):
        from poindexter.services.video_renderers.shot_list_renderer import (
            _ai_prompt_from_stock_shot,
        )

        shot = Shot(
            idx=0, duration_s=2.0, intent="hook", source="pexels",
            query="anything", narration_offset_s=0.0,
        )
        assert "hook" in _ai_prompt_from_stock_shot(shot, style="line art")

    def test_style_rotation_and_operator_override(self):
        from poindexter.services.video_renderers.shot_list_renderer import (
            _STYLE_MODIFIERS,
            _select_ai_style,
        )

        class _SC:
            def __init__(self, v=""):
                self._v = v

            def get(self, key, default=None):
                return self._v if key == "video_shot_escalation_styles" else default

        # Rotation by index so sibling escalations differ.
        assert _select_ai_style(None, 0) == _STYLE_MODIFIERS[0]
        assert _select_ai_style(None, 1) == _STYLE_MODIFIERS[1]
        assert _select_ai_style(None, 0) != _select_ai_style(None, 1)
        # Operator pool wins.
        sc = _SC("low poly, line art")
        assert _select_ai_style(sc, 0) == "low poly"
        assert _select_ai_style(sc, 1) == "line art"
        # Blank falls back to the built-in rotation.
        assert _select_ai_style(_SC(""), 0) == _STYLE_MODIFIERS[0]


class TestEscalateOfftopicStock:
    """The escalation pass itself: cross-family retry, keep-best, and the
    human-subject veto that must never regress."""

    def _state(self, *, source="pexels", score=30.0, query="busy city street",
               intent="benchmark scores collapse in production"):
        from poindexter.services.video_renderers.shot_list_renderer import (
            ShotRenderResult,
            _ShotState,
        )
        from poindexter.services.video_renderers.shot_vision_qa import ShotQAResult

        shot = Shot(
            idx=1, duration_s=4.0, intent=intent, source=source,
            query=query if source == "pexels" else None,
            prompt=None if source == "pexels" else "a stylized abstract render",
            narration_offset_s=0.0,
        )
        st = _ShotState(
            shot=shot,
            result=ShotRenderResult(
                idx=1, source=source, success=True,
                clip_path="/tmp/stock.mp4", duration_s=4.0,
            ),
            is_reused=False,
            qa=ShotQAResult(score=score, reason="off topic"),
        )
        return st

    async def _run(self, states, monkeypatch, *, cand_score=85.0,
                   cand_ok=True, site_config=None):
        from poindexter.services.video_renderers import shot_list_renderer as slr
        from poindexter.services.video_renderers.shot_vision_qa import ShotQAResult

        rendered: list = []

        async def _fake_render(shot, **kwargs):
            rendered.append(shot)
            return slr.ShotRenderResult(
                idx=shot.idx, source=shot.source, success=cand_ok,
                clip_path="/tmp/ai.png" if cand_ok else None,
                duration_s=shot.duration_s,
            )

        async def _fake_score(*, frame_path, shot, site_config, pool, **_ctx):
            return ShotQAResult(score=cand_score, reason="on topic")

        monkeypatch.setattr(slr, "_render_one_shot", _fake_render)
        monkeypatch.setattr(slr, "score_shot_frame", _fake_score)
        # The pre-escalation card clear talks to real sidecars; tests that
        # care inspect self._ready.
        from unittest.mock import AsyncMock

        self._ready = AsyncMock()
        monkeypatch.setattr(slr, "_ready_card_for_escalation", self._ready)
        # Rung 1 (LLM re-query) off unless a test opts in — these cases pin
        # rung 2 (cross-family) behaviour.
        if not hasattr(self, "_restock"):
            async def _no_restock(shot, **kwargs):
                return ""
            monkeypatch.setattr(slr, "_llm_restock_query", _no_restock)
        # Rung 2's illustration subject: "" (fall back to the intent) unless a
        # test sets self._subject.
        subject = getattr(self, "_subject", "")

        async def _fake_subject(shot, **kwargs):
            return subject
        monkeypatch.setattr(slr, "_llm_image_subject", _fake_subject)
        qa = slr._QAConfig(enabled=True, threshold=60.0, max_retries=2)
        n = await slr._escalate_offtopic_stock(
            states, qa=qa, site_config=site_config, render_kwargs={},
            pool=object(), post_id="p1",
        )
        return n, rendered

    @pytest.mark.asyncio
    async def test_the_card_is_cleared_before_every_escalation_still(self, monkeypatch):
        # 2026-09-24: three of four escalation stills died on image-gen 503
        # CUDA OOM because ComfyUI still held the presenter weights. A
        # once-per-pass clear then failed the NEXT day: each shot's re-query
        # reloads the 31B director model onto the render GPU, so shots 12 and
        # 14 hit OOM on a card cleared for shot 6.
        states = [self._state(), self._state()]
        states[1].shot = states[1].shot.model_copy(update={"idx": 2})
        n, _ = await self._run(states, monkeypatch)
        assert n == 2
        assert self._ready.await_count == 2

    @pytest.mark.asyncio
    async def test_the_still_is_drawn_from_the_wordless_subject(self, monkeypatch):
        self._subject = "a bridge of light snapping between two floating islands"
        st = self._state(query="computer code scrolling on monitor")
        n, rendered = await self._run([st], monkeypatch)
        assert n == 1
        prompt = rendered[0].prompt
        assert self._subject in prompt
        assert "computer code" not in prompt and "benchmark scores" not in prompt

    @pytest.mark.asyncio
    async def test_without_a_subject_the_still_uses_the_intent_not_the_query(self, monkeypatch):
        st = self._state(query="computer code scrolling on monitor")
        n, rendered = await self._run([st], monkeypatch)
        prompt = rendered[0].prompt
        assert "benchmark scores collapse in production" in prompt
        assert "computer code" not in prompt  # the failed query draws writing

    @pytest.mark.asyncio
    async def test_a_failed_escalation_still_is_retried_after_another_clear(self, monkeypatch):
        from poindexter.services.video_renderers import shot_list_renderer as slr

        st = self._state()
        n, _ = await self._run([st], monkeypatch, cand_ok=False)  # installs the fakes
        calls: list[int] = []

        async def _fail_then_render(shot, **kwargs):
            calls.append(kwargs.get("attempt", 0))
            ok = len(calls) > 1
            return slr.ShotRenderResult(
                idx=shot.idx, source=shot.source, success=ok,
                clip_path="/tmp/ai.png" if ok else None, duration_s=shot.duration_s,
                error=None if ok else "image-gen returned 503",
            )

        monkeypatch.setattr(slr, "_render_one_shot", _fail_then_render)
        self._ready.reset_mock()
        st = self._state()
        n = await slr._escalate_offtopic_stock(
            [st], qa=slr._QAConfig(enabled=True, threshold=60.0, max_retries=2),
            site_config=None, render_kwargs={}, pool=object(), post_id="p1",
        )
        assert n == 1 and calls == [0, 1]
        assert self._ready.await_count == 2  # before the first try, and before the retry

    @pytest.mark.asyncio
    async def test_an_escalation_that_fails_twice_leaves_the_shot_for_the_merge(self, monkeypatch):
        st = self._state()
        n, rendered = await self._run([st], monkeypatch, cand_ok=False)
        assert n == 0 and len(rendered) == 2
        assert st.shot.source == "pexels" and st.qa.score == 30.0
        assert self._ready.await_count == 2

    @pytest.mark.asyncio
    async def test_offtopic_stock_escalates_to_ai_still(self, monkeypatch):
        st = self._state()
        n, rendered = await self._run([st], monkeypatch)
        assert n == 1
        assert rendered[0].source == "image_kenburns"
        assert rendered[0].query is None      # stock query dropped
        assert rendered[0].prompt            # AI prompt built from intent
        assert "benchmark scores collapse" in rendered[0].prompt
        assert st.qa.score == 85.0           # state swapped to the better shot
        assert st.shot.source == "image_kenburns"

    @pytest.mark.asyncio
    async def test_human_subject_escalates_by_default(self, monkeypatch):
        """2026-08-27: the blanket AI-human ban retired after the current
        image model rendered clean faces/hands in the house stylized styles.
        A human-subject shot now escalates like any other."""
        st = self._state(query="developer typing at a laptop")
        n, rendered = await self._run([st], monkeypatch)
        assert n == 1
        assert rendered[0].source == "image_kenburns"

    @pytest.mark.asyncio
    async def test_human_subject_veto_restorable_by_setting(self, monkeypatch):
        """The old behaviour is one switch away."""
        class _SC:
            def get(self, key, default=None):
                if key == "video_ai_human_subjects_enabled":
                    return "false"
                return default

        st = self._state(query="developer typing at a laptop")
        n, rendered = await self._run([st], monkeypatch, site_config=_SC())
        assert n == 0
        assert rendered == []                 # no AI render attempted
        assert st.shot.source == "pexels"     # real footage kept

    @pytest.mark.asyncio
    async def test_passing_shot_untouched(self, monkeypatch):
        st = self._state(score=75.0)
        n, rendered = await self._run([st], monkeypatch)
        assert n == 0 and rendered == []

    @pytest.mark.asyncio
    async def test_non_stock_shot_untouched(self, monkeypatch):
        st = self._state(source="image_kenburns", score=30.0)
        n, rendered = await self._run([st], monkeypatch)
        assert n == 0 and rendered == []

    @pytest.mark.asyncio
    async def test_keep_best_rejects_worse_candidate(self, monkeypatch):
        st = self._state(score=45.0)
        n, _ = await self._run([st], monkeypatch, cand_score=20.0)
        assert n == 0
        assert st.qa.score == 45.0            # incumbent kept
        assert st.shot.source == "pexels"

    @pytest.mark.asyncio
    async def test_failed_candidate_render_keeps_incumbent(self, monkeypatch):
        st = self._state()
        n, _ = await self._run([st], monkeypatch, cand_ok=False)
        assert n == 0
        assert st.result.clip_path == "/tmp/stock.mp4"

    @pytest.mark.asyncio
    async def test_disabled_via_setting(self, monkeypatch):
        class _SC:
            def get(self, key, default=None):
                if key == "video_shot_topic_escalation_enabled":
                    return "false"
                return default

        st = self._state()
        n, rendered = await self._run([st], monkeypatch, site_config=_SC())
        assert n == 0 and rendered == []


class TestRestockQuery:
    """Rung 1 — rewrite the stock query rather than abandoning stock footage.

    The 2026-08-27 operator call: the AI-human ban was only ever about
    hallucinated faces, so stock footage of people is fine when it
    illustrates the shot. An off-topic HUMAN shot must therefore be
    repairable by re-querying, not just vetoed.
    """

    def test_clean_stock_query_strips_model_chatter(self):
        from poindexter.services.video_renderers.shot_list_renderer import (
            _clean_stock_query,
        )

        assert _clean_stock_query('"headset microphone closeup"') == (
            "headset microphone closeup"
        )
        assert _clean_stock_query("Query: server rack lights\n") == (
            "server rack lights"
        )
        assert _clean_stock_query(
            "\n\nspeech recognition waveform screen\nextra chatter",
        ) == "speech recognition waveform screen"
        assert _clean_stock_query("") == ""
        assert _clean_stock_query("   ") == ""
        # Punctuation poisons a literal stock search — dropped.
        assert _clean_stock_query("call-center, headset!") == "call center headset"

    @pytest.mark.asyncio
    async def test_requery_fixes_human_subject_shot(self, monkeypatch):
        """The case that motivated this: a person shot that's off-topic gets a
        better query and STAYS real footage (never AI-rendered)."""
        from poindexter.services.video_renderers import shot_list_renderer as slr
        from poindexter.services.video_renderers.shot_vision_qa import ShotQAResult

        shot = Shot(
            idx=0, duration_s=4.0,
            intent="contrast benchmark success with real-world speech chaos",
            source="pexels",
            query="person talking on phone stressed city background noise",
            narration_offset_s=0.0,
        )
        st = slr._ShotState(
            shot=shot,
            result=slr.ShotRenderResult(
                idx=0, source="pexels", success=True,
                clip_path="/tmp/bad.mp4", duration_s=4.0,
            ),
            is_reused=False,
            qa=ShotQAResult(score=25.0, reason="unrelated b-roll"),
        )

        async def _fake_restock(shot, **kwargs):
            return "person speaking into headset microphone"

        rendered: list = []

        async def _fake_render(shot, **kwargs):
            rendered.append(shot)
            return slr.ShotRenderResult(
                idx=shot.idx, source=shot.source, success=True,
                clip_path="/tmp/good.mp4", duration_s=shot.duration_s,
            )

        async def _fake_score(*, frame_path, shot, site_config, pool, **_ctx):
            return ShotQAResult(score=82.0, reason="on topic")

        monkeypatch.setattr(slr, "_llm_restock_query", _fake_restock)
        monkeypatch.setattr(slr, "_render_one_shot", _fake_render)
        monkeypatch.setattr(slr, "score_shot_frame", _fake_score)

        n = await slr._escalate_offtopic_stock(
            [st], qa=slr._QAConfig(enabled=True, threshold=60.0, max_retries=2),
            site_config=None, render_kwargs={}, pool=object(), post_id="p1",
        )
        assert n == 1
        # Repaired by re-query: still pexels, new query, human intact.
        assert st.shot.source == "pexels"
        assert st.shot.query == "person speaking into headset microphone"
        assert st.qa.score == 82.0
        # Rung 2 never ran — only the one re-query render.
        assert len(rendered) == 1
        assert rendered[0].source == "pexels"

    @pytest.mark.asyncio
    async def test_requery_keep_best_rejects_worse(self, monkeypatch):
        from poindexter.services.video_renderers import shot_list_renderer as slr
        from poindexter.services.video_renderers.shot_vision_qa import ShotQAResult

        shot = Shot(
            idx=0, duration_s=4.0, intent="a human moment", source="pexels",
            query="people laughing", narration_offset_s=0.0,
        )
        st = slr._ShotState(
            shot=shot,
            result=slr.ShotRenderResult(
                idx=0, source="pexels", success=True,
                clip_path="/tmp/incumbent.mp4", duration_s=4.0,
            ),
            is_reused=False,
            qa=ShotQAResult(score=40.0, reason="meh"),
        )

        async def _fake_restock(shot, **kwargs):
            return "totally different query"

        async def _fake_render(shot, **kwargs):
            return slr.ShotRenderResult(
                idx=shot.idx, source=shot.source, success=True,
                clip_path="/tmp/worse.mp4", duration_s=shot.duration_s,
            )

        async def _fake_score(*, frame_path, shot, site_config, pool, **_ctx):
            return ShotQAResult(score=15.0, reason="worse")

        monkeypatch.setattr(slr, "_llm_restock_query", _fake_restock)
        monkeypatch.setattr(slr, "_render_one_shot", _fake_render)
        monkeypatch.setattr(slr, "score_shot_frame", _fake_score)

        n = await slr._escalate_offtopic_stock(
            [st], qa=slr._QAConfig(enabled=True, threshold=60.0, max_retries=2),
            site_config=None, render_kwargs={}, pool=object(), post_id="p1",
        )
        # Worse candidate rejected on both rungs; incumbent kept.
        assert n == 0
        assert st.qa.score == 40.0
        assert st.result.clip_path == "/tmp/incumbent.mp4"
        assert st.shot.query == "people laughing"

    @pytest.mark.asyncio
    async def test_empty_restock_falls_through_to_rung_two(self, monkeypatch):
        """No usable re-query + non-human subject ⇒ the AI still rung runs."""
        from poindexter.services.video_renderers import shot_list_renderer as slr
        from poindexter.services.video_renderers.shot_vision_qa import ShotQAResult

        shot = Shot(
            idx=1, duration_s=4.0, intent="abstract data drift",
            source="pexels", query="busy street", narration_offset_s=0.0,
        )
        st = slr._ShotState(
            shot=shot,
            result=slr.ShotRenderResult(
                idx=1, source="pexels", success=True,
                clip_path="/tmp/bad.mp4", duration_s=4.0,
            ),
            is_reused=False,
            qa=ShotQAResult(score=30.0, reason="off topic"),
        )

        async def _no_restock(shot, **kwargs):
            return ""

        rendered: list = []

        async def _fake_render(shot, **kwargs):
            rendered.append(shot)
            return slr.ShotRenderResult(
                idx=shot.idx, source=shot.source, success=True,
                clip_path="/tmp/ai.png", duration_s=shot.duration_s,
            )

        async def _fake_score(*, frame_path, shot, site_config, pool, **_ctx):
            return ShotQAResult(score=78.0, reason="on theme")

        monkeypatch.setattr(slr, "_llm_restock_query", _no_restock)
        monkeypatch.setattr(slr, "_render_one_shot", _fake_render)
        monkeypatch.setattr(slr, "score_shot_frame", _fake_score)

        n = await slr._escalate_offtopic_stock(
            [st], qa=slr._QAConfig(enabled=True, threshold=60.0, max_retries=2),
            site_config=None, render_kwargs={}, pool=object(), post_id="p1",
        )
        assert n == 1
        assert rendered[0].source == "image_kenburns"
        assert st.shot.source == "image_kenburns"


class TestLlmImageSubject:
    """Rung 2's subject call: director model, wordless output, fail to ""."""

    class _SC:
        def __init__(self, **values):
            self._v = {"video_director_model": "ollama/gemma", **values}

        def get(self, key, default=None):
            return self._v.get(key, default)

    def _shot(self):
        return Shot(idx=3, duration_s=4.0, intent="the risk of policy drift",
                    source="pexels", query="graph screen", narration_offset_s=0.0)

    @pytest.mark.asyncio
    async def test_no_model_or_pool_means_no_call(self):
        from poindexter.services.video_renderers.shot_list_renderer import _llm_image_subject

        shot = self._shot()
        assert await _llm_image_subject(shot, all_shots=[shot], site_config=None, pool=object()) == ""
        assert await _llm_image_subject(
            shot, all_shots=[shot], site_config=self._SC(video_director_model=""), pool=object(),
        ) == ""

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("reply", "want"), [
        ("two glowing paths splitting apart across a dark grid", "two glowing paths splitting apart across a dark grid"),
        ("a line chart diverging on a monitor screen", ""),  # text magnet -> intent fallback
    ])
    async def test_reply_is_cleaned(self, monkeypatch, reply, want):
        from poindexter.plugins.llm_provider import Completion
        from poindexter.services.video_renderers.shot_list_renderer import _llm_image_subject

        seen = {}

        async def _fake_dispatch(pool, messages, model, **kwargs):
            seen.update(kwargs, model=model, prompt=messages[0]["content"])
            return Completion(text=reply, model=model)

        monkeypatch.setattr(
            "poindexter.services.llm_providers.dispatcher.dispatch_complete", _fake_dispatch,
        )
        shot = self._shot()
        other = Shot(idx=4, duration_s=4.0, intent="replicas load the new adapter",
                     source="image_kenburns", prompt="p", narration_offset_s=4.0)
        got = await _llm_image_subject(
            shot, all_shots=[shot, other], site_config=self._SC(), pool=object(),
        )
        assert got == want
        assert seen["model"] == "ollama/gemma" and seen["think"] is False
        assert "the risk of policy drift" in seen["prompt"]
        assert "replicas load the new adapter" in seen["prompt"]


class TestRestockQueryEchoRejection:
    """Instruction-echo rejection (2026-08-27 production finding).

    The director model answered "Write a better search query for a stock
    footage clip" — the task restated. Un-caught, that string became a literal
    Pexels search and keep-best then discarded the result SILENTLY, so the
    whole repair looked like it never ran.
    """

    def test_rejects_the_observed_production_echo(self):
        from poindexter.services.video_renderers.shot_list_renderer import (
            _clean_stock_query,
        )

        assert _clean_stock_query(
            "Write a better search query for a stock footage clip",
        ) == ""

    def test_rejects_meta_words_and_preambles(self):
        from poindexter.services.video_renderers.shot_list_renderer import (
            _clean_stock_query,
        )

        for echo in (
            "a better query for this shot",
            "search for server racks",
            "Sure! server room cooling fans",
            "Here is the query",
            "stock footage of a datacenter",
            "the clip should show a microphone",
        ):
            assert _clean_stock_query(echo) == "", echo

    def test_rejects_degenerate_lengths(self):
        from poindexter.services.video_renderers.shot_list_renderer import (
            _clean_stock_query,
        )

        assert _clean_stock_query("microphone") == ""          # 1 word
        assert _clean_stock_query(" ".join(["word"] * 15)) == ""  # runaway

    def test_accepts_real_queries(self):
        from poindexter.services.video_renderers.shot_list_renderer import (
            _clean_stock_query,
        )

        for good in (
            "speaking into headset microphone",
            "server room cooling fans",
            "analyst reading dashboard screen",
            "circuit board macro closeup",
        ):
            assert _clean_stock_query(good) == good, good
        # Still strips punctuation + labels around a genuine answer.
        assert _clean_stock_query('Query: "server room cooling fans"') == (
            "server room cooling fans"
        )


class TestPresenterRendersAfterStillsAndHeroes:
    """2026-09-16 render ea9b3fff: the presenter S2V (ComfyUI, ~17 GB pool that
    stays resident) ran inside the still phase, and every illustration after it
    hit image-gen's "CUDA out of memory ... 193 MiB free" → 503 on 8 of 15
    shots, all filled with keyword stock. Stills first, heroes next, presenters
    last — each model gets the card for its whole batch."""

    def _shots(self):
        return [
            Shot(idx=0, duration_s=8.0, intent="open", source="presenter",
                 prompt="the persona speaks", narration_offset_s=0.0),
            Shot(idx=1, duration_s=5.0, intent="mid", source="image_kenburns",
                 prompt="abstract gradient", kenburns_zoom=(1.0, 1.1), narration_offset_s=8.0),
            Shot(idx=2, duration_s=5.0, intent="hero", source="generative",
                 prompt="hero subject", motion="slow push-in", narration_offset_s=13.0),
            Shot(idx=3, duration_s=7.0, intent="close", source="presenter",
                 prompt="the persona closes", narration_offset_s=18.0),
        ]

    @pytest.mark.asyncio
    async def test_presenter_clips_render_last_and_land_on_their_shots(self, tmp_path):
        from poindexter.services.video_renderers import shot_list_renderer as slr

        order: list[str] = []

        async def fake_still(*, prompt, output_path, **kwargs):
            order.append("still")
            with open(output_path, "wb") as fh:
                fh.write(b"png")
            return True

        async def fake_clip(*, prompt, output_path, image_path, **kwargs):
            order.append("hero")
            with open(output_path, "wb") as fh:
                fh.write(b"mp4")
            return True, ""

        real_one_shot = slr._render_one_shot

        async def fake_one_shot(shot, *, prior_clip, **kwargs):
            if shot.source == "presenter":
                order.append(f"presenter:{shot.idx}")
                p = tmp_path / f"presenter_{shot.idx}.mp4"
                p.write_bytes(b"mp4")
                return slr.ShotRenderResult(idx=shot.idx, source="presenter", success=True, clip_path=str(p), duration_s=shot.duration_s)
            order.append(f"other:{shot.source}")
            return await real_one_shot(shot, prior_clip=prior_clip, **kwargs)

        render_kwargs = dict(
            work_dir=tmp_path, image_gen_url="http://image-gen:9836",
            site_config=None, http_client_factory=None, pexels_key="",
            orientation="landscape", post_id="p-presenter-order",
        )
        with patch.object(slr, "_render_image_gen_image", fake_still), \
             patch.object(slr, "_render_generative_clip", fake_clip), \
             patch.object(slr, "_render_one_shot", fake_one_shot):
            states = await slr._render_pass(self._shots(), render_kwargs=render_kwargs)

        # Every presenter render comes after every still and every hero.
        first_presenter = next(i for i, c in enumerate(order) if c.startswith("presenter:"))
        assert all(c.startswith("presenter:") for c in order[first_presenter:]), order
        assert "hero" in order[:first_presenter] and "still" in order[:first_presenter], order
        # Both presenter shots got real clips, in their original positions.
        by_idx = {st.shot.idx: st for st in states}
        assert [st.shot.idx for st in states] == [0, 1, 2, 3]
        assert by_idx[0].result.success and by_idx[0].result.clip_path.endswith("presenter_0.mp4")
        assert by_idx[3].result.success and by_idx[3].result.clip_path.endswith("presenter_3.mp4")
        assert order.count("presenter:0") == 1 and order.count("presenter:3") == 1


class TestPresenterWindowHandoff:
    """The presenter phase asks the planner where each presenter's audio will
    land and hands that window to the render (2026-09-17 lip-sync fix)."""

    @pytest.mark.asyncio
    async def test_render_pass_passes_the_planned_window_to_presenter_shots(self, tmp_path):
        from poindexter.services.video_renderers import shot_list_renderer as slr

        shots = [
            Shot(idx=0, duration_s=8.0, intent="open", source="presenter",
                 prompt="the persona speaks", narration_offset_s=0.0),
            Shot(idx=1, duration_s=5.0, intent="mid", source="image_kenburns",
                 prompt="abstract gradient", kenburns_zoom=(1.0, 1.1), narration_offset_s=8.0),
            Shot(idx=2, duration_s=7.0, intent="close", source="presenter",
                 prompt="the persona closes", narration_offset_s=13.0),
        ]
        seen: dict[int, tuple[float, float] | None] = {}
        asked: list[tuple[int, list[float]]] = []

        async def fake_still(*, prompt, output_path, **kwargs):
            with open(output_path, "wb") as fh:
                fh.write(b"png")
            return True

        real_one_shot = slr._render_one_shot

        async def fake_one_shot(shot, *, prior_clip, presenter_window=None, **kwargs):
            if shot.source == "presenter":
                seen[shot.idx] = presenter_window
                p = tmp_path / f"presenter_{shot.idx}.mp4"
                p.write_bytes(b"mp4")
                return slr.ShotRenderResult(idx=shot.idx, source="presenter", success=True,
                                            clip_path=str(p), duration_s=shot.duration_s)
            return await real_one_shot(shot, prior_clip=prior_clip, **kwargs)

        async def planner(shot, states):
            asked.append((shot.idx, [float(st.shot.duration_s) for st in states]))
            return (shot.narration_offset_s * 1.5, shot.duration_s * 1.5)

        render_kwargs = dict(
            work_dir=tmp_path, image_gen_url="http://image-gen:9836",
            site_config=None, http_client_factory=None, pexels_key="",
            orientation="landscape", post_id="p-window",
        )
        with patch.object(slr, "_render_image_gen_image", fake_still), \
             patch.object(slr, "_render_one_shot", fake_one_shot):
            await slr._render_pass(shots, render_kwargs=render_kwargs, presenter_window_fn=planner)

        assert seen == {0: (0.0, 12.0), 2: (19.5, 10.5)}
        # The planner saw every shot's state (all three) for both presenters.
        assert [n for n, _ in asked] == [0, 2] and all(d == [8.0, 5.0, 7.0] for _, d in asked)

    @pytest.mark.asyncio
    async def test_planner_failure_falls_back_to_the_planned_window(self, tmp_path):
        from poindexter.services.video_renderers import shot_list_renderer as slr

        shots = [Shot(idx=0, duration_s=8.0, intent="open", source="presenter",
                      prompt="the persona speaks", narration_offset_s=0.0)]
        seen = {}

        async def fake_one_shot(shot, *, prior_clip, presenter_window=None, **kwargs):
            seen[shot.idx] = presenter_window
            return slr.ShotRenderResult(idx=shot.idx, source="presenter", success=True,
                                        clip_path=str(tmp_path / "p.mp4"), duration_s=8.0)

        async def boom(shot, states):
            raise RuntimeError("ffprobe missing")

        render_kwargs = dict(work_dir=tmp_path, image_gen_url="", site_config=None,
                             http_client_factory=None, pexels_key="", orientation="landscape", post_id="p")
        with patch.object(slr, "_render_one_shot", fake_one_shot):
            await slr._render_pass(shots, render_kwargs=render_kwargs, presenter_window_fn=boom)
        assert seen == {0: None}


class TestHouseStyle:
    """One look per video must reach escalations, and must not leak into Pexels."""

    def _sc(self, **kv):
        from poindexter.services.site_config import SiteConfig
        return SiteConfig(initial_config={k: str(v) for k, v in kv.items()})

    def test_escalation_uses_the_house_style_regardless_of_index(self):
        from poindexter.services.video_renderers.shot_list_renderer import _select_ai_style
        sc = self._sc(media_house_style="retro-tech cyberpunk illustration")
        assert _select_ai_style(sc, 0) == "retro-tech cyberpunk illustration"
        assert _select_ai_style(sc, 1) == "retro-tech cyberpunk illustration"
        assert _select_ai_style(sc, 7) == "retro-tech cyberpunk illustration"

    def test_niche_override_wins_for_escalation(self):
        from poindexter.services.video_renderers.shot_list_renderer import _select_ai_style
        sc = self._sc(**{"media_house_style": "line art",
                         "niche.glad-labs.media.house_style": "retro-tech cyberpunk"})
        assert _select_ai_style(sc, 3, niche_slug="glad-labs") == "retro-tech cyberpunk"
        assert _select_ai_style(sc, 3, niche_slug="other") == "line art"

    def test_no_house_style_keeps_rotation(self):
        from poindexter.services.video_renderers.shot_list_renderer import (
            _STYLE_MODIFIERS,
            _select_ai_style,
        )
        sc = self._sc()
        assert _select_ai_style(sc, 0) == _STYLE_MODIFIERS[0]
        assert _select_ai_style(sc, 1) == _STYLE_MODIFIERS[1]

    def test_pexels_fallback_strips_the_house_style(self):
        """The #3884 invariant, extended: the subject must survive a house-style prefix."""
        from poindexter.schemas.video_shot_list import Shot
        from poindexter.services.video_renderers.shot_list_renderer import _pexels_query_from_shot
        hs = "retro-tech cyberpunk illustration"
        shot = Shot(idx=0, duration_s=6.0, intent="INTENT-NOT-USED", source="image_gen",
                    prompt=f"{hs}, empty server hall, cyan palette", narration_offset_s=0.0)
        assert _pexels_query_from_shot(shot, house_style=hs) == "empty server hall"
        # without the hint the modifier is NOT in _STYLE_MODIFIERS and would leak
        assert _pexels_query_from_shot(shot).startswith("retro-tech")

    def test_house_style_then_a_known_modifier_both_strip(self):
        from poindexter.schemas.video_shot_list import Shot
        from poindexter.services.video_renderers.shot_list_renderer import _pexels_query_from_shot
        shot = Shot(idx=0, duration_s=6.0, intent="x", source="image_gen",
                    prompt="retro-tech, cyberpunk neon illustration, glowing racks", narration_offset_s=0.0)
        assert _pexels_query_from_shot(shot, house_style="retro-tech") == "glowing racks"
