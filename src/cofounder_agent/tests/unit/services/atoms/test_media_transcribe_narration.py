"""Unit tests for media.transcribe_narration — per-lane ASR atom (#676/#689).

``_transcribe_one`` runs one ASR pass over a single lane's narration → its SRT
path (or "" on any no-op/failure). ``run`` calls it per lane (long + short) and
surfaces ``long_caption_srt_path`` / ``short_caption_srt_path``.

Captions are best-effort — a caption failure must NEVER halt the graph. The
fidelity check is advisory: a low ASR-vs-script ratio emits a finding but does
not fail. We patch the caption-provider factory (``get_caption_provider``) +
``emit_finding`` where they are imported in the call-site module, per the
standard mocking discipline.
"""
from __future__ import annotations

import os
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from poindexter.modules.content.atoms import media_transcribe_narration
from poindexter.modules.content.atoms.media_transcribe_narration import _transcribe_one
from poindexter.modules.content.atoms.media_transcribe_narration import run as transcribe_run
from poindexter.plugins.caption_provider import CaptionResult, CaptionSegment


def _caption_result(*, success=True, srt_text="1\n00:00:00,000 --> 00:00:02,000\nhi\n", segments=None):
    if segments is None:
        segments = [CaptionSegment(start_s=0.0, end_s=2.0, text="hello world")]
    return CaptionResult(success=success, segments=segments, srt_text=srt_text)


def _patch_provider(result):
    """Patch the provider factory with one returning a stub whose transcribe()
    returns ``result``. The atom selects its provider via
    ``get_caption_provider(site_config)``, so we patch that seam (not a concrete
    class) — the configured engine is what production resolves."""
    provider = MagicMock()
    provider.transcribe = AsyncMock(return_value=result)
    factory = MagicMock(return_value=provider)
    return patch.object(
        media_transcribe_narration, "get_caption_provider", factory
    ), provider, factory


# ---------------------------------------------------------------------------
# _transcribe_one — single-lane ASR logic
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_transcribe_one_writes_lane_srt():
    result = _caption_result(
        segments=[
            CaptionSegment(start_s=0.0, end_s=1.0, text="hello"),
            CaptionSegment(start_s=1.0, end_s=2.0, text="world"),
        ],
        srt_text="SRT-DOC",
    )
    ctx, provider, _ = _patch_provider(result)
    with ctx:
        srt = await _transcribe_one(
            audio_path="/tmp/narration.wav", script="", task_id="t-success",
            label="long", site_config=None,
        )
    assert srt and os.path.exists(srt)
    assert srt.endswith("captions_t-success_long.srt")
    with open(srt, encoding="utf-8") as f:
        content = f.read()
    # The SRT is rebuilt from the (aligned/chunked/retimed) display segments
    # since 2026-08-26 — identical formatting to the provider document, so
    # assert the cue content rather than byte-equality with the stub string.
    assert "hello" in content and "world" in content
    assert "00:00:00,000 --> 00:00:01,000" in content
    assert provider.transcribe.await_args.kwargs["audio_path"] == "/tmp/narration.wav"


@pytest.mark.asyncio
async def test_transcribe_one_no_audio_noop():
    ctx, provider, factory = _patch_provider(_caption_result())
    with ctx:
        srt = await _transcribe_one(
            audio_path="", script="", task_id="t-noaudio", label="long",
            site_config=None,
        )
    assert srt == ""
    factory.assert_not_called()
    provider.transcribe.assert_not_awaited()


@pytest.mark.asyncio
async def test_transcribe_one_provider_unavailable_returns_empty():
    result = _caption_result(success=False, srt_text="", segments=[])
    ctx, _, _ = _patch_provider(result)
    with ctx:
        srt = await _transcribe_one(
            audio_path="/tmp/narration.wav", script="", task_id="t-fail",
            label="short", site_config=None,
        )
    assert srt == ""


@pytest.mark.asyncio
async def test_transcribe_one_raises_emits_caption_failed_no_raise():
    provider = MagicMock()
    provider.transcribe = AsyncMock(side_effect=RuntimeError("boom"))
    factory = MagicMock(return_value=provider)
    mock_emit = MagicMock()
    with patch.object(
        media_transcribe_narration, "get_caption_provider", factory
    ), patch.object(media_transcribe_narration, "emit_finding", mock_emit):
        srt = await _transcribe_one(
            audio_path="/tmp/narration.wav", script="", task_id="t-raise",
            label="long", site_config=None,
        )
    assert srt == ""
    assert mock_emit.call_count == 1
    kwargs = mock_emit.call_args.kwargs
    assert kwargs["kind"] == "caption_failed"
    assert kwargs["severity"] == "warn"
    assert kwargs["dedup_key"] == "caption_failed:t-raise:long"


@pytest.mark.asyncio
async def test_transcribe_one_fidelity_below_threshold_emits_finding():
    script = " ".join(["the quick brown fox jumps over the lazy dog"] * 5)
    asr = "the quick brown fox"
    result = _caption_result(
        segments=[CaptionSegment(start_s=0.0, end_s=1.0, text=asr)], srt_text="SRT",
    )
    ctx, _, _ = _patch_provider(result)
    mock_emit = MagicMock()
    with ctx, patch.object(media_transcribe_narration, "emit_finding", mock_emit):
        srt = await _transcribe_one(
            audio_path="/tmp/narration.wav", script=script, task_id="t-lowfid",
            label="long", site_config=None,
        )
    assert srt  # still produced (advisory only)
    assert mock_emit.call_count == 1
    kwargs = mock_emit.call_args.kwargs
    assert kwargs["kind"] == "caption_fidelity"
    assert kwargs["extra"]["ratio"] < 0.80
    assert kwargs["extra"]["threshold"] == 0.80
    assert kwargs["extra"]["lane"] == "long"


@pytest.mark.asyncio
async def test_transcribe_one_fidelity_above_threshold_no_finding():
    script = "the quick brown fox jumps over the lazy dog"
    result = _caption_result(
        segments=[CaptionSegment(start_s=0.0, end_s=1.0, text=script)], srt_text="SRT",
    )
    ctx, _, _ = _patch_provider(result)
    mock_emit = MagicMock()
    with ctx, patch.object(media_transcribe_narration, "emit_finding", mock_emit):
        await _transcribe_one(
            audio_path="/tmp/narration.wav", script=script, task_id="t-hifid",
            label="long", site_config=None,
        )
    mock_emit.assert_not_called()


@pytest.mark.asyncio
async def test_transcribe_one_no_script_skips_fidelity():
    result = _caption_result(srt_text="SRT")
    ctx, _, _ = _patch_provider(result)
    mock_emit = MagicMock()
    with ctx, patch.object(media_transcribe_narration, "emit_finding", mock_emit):
        srt = await _transcribe_one(
            audio_path="/tmp/narration.wav", script="", task_id="t-noscript",
            label="short", site_config=None,
        )
    assert srt
    mock_emit.assert_not_called()


@pytest.mark.asyncio
async def test_transcribe_one_threshold_from_site_config():
    script = "the quick brown fox jumps over the lazy dog"
    result = _caption_result(
        segments=[CaptionSegment(start_s=0.0, end_s=1.0, text=script)], srt_text="SRT",
    )
    ctx, _, _ = _patch_provider(result)
    mock_emit = MagicMock()
    site_config = SimpleNamespace(
        get=lambda key, default=None: "1.01"
        if key == "media.caption.fidelity_min_ratio" else default
    )
    with ctx, patch.object(media_transcribe_narration, "emit_finding", mock_emit):
        await _transcribe_one(
            audio_path="/tmp/narration.wav", script=script, task_id="t-cfg",
            label="long", site_config=site_config,
        )
    assert mock_emit.call_count == 1
    assert mock_emit.call_args.kwargs["extra"]["threshold"] == pytest.approx(1.01)


# ---------------------------------------------------------------------------
# run() — dual-lane orchestration
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_run_transcribes_both_lanes(monkeypatch):
    seen = []

    async def _fake_one(*, audio_path, script, caption_text="", task_id, label, site_config):
        seen.append((label, audio_path, script))
        return f"/tmp/{task_id}_{label}.srt"

    monkeypatch.setattr(media_transcribe_narration, "_transcribe_one", _fake_one)
    out = await transcribe_run({
        "task_id": "t1",
        "long_narration_audio_path": "/tmp/long.mp3",
        "short_narration_audio_path": "/tmp/short.mp3",
        "video_long_script": "long script", "short_summary_script": "short script",
    })
    assert out["long_caption_srt_path"] == "/tmp/t1_long.srt"
    assert out["short_caption_srt_path"] == "/tmp/t1_short.srt"
    by_label = {lbl: (a, s) for (lbl, a, s) in seen}
    assert by_label["long"] == ("/tmp/long.mp3", "long script")
    assert by_label["short"] == ("/tmp/short.mp3", "short script")


@pytest.mark.asyncio
async def test_run_failsoft_returns_empty_both_lanes():
    """No narration audio in either lane → both caption paths empty, no raise."""
    out = await transcribe_run({"task_id": "t-empty"})
    assert out == {"long_caption_srt_path": "", "short_caption_srt_path": ""}


@pytest.mark.asyncio
async def test_run_diffs_against_voiced_text_script_plus_cta(monkeypatch):
    """run() diffs the ASR against the VOICED text — labels stripped + the
    per-lane CTA outro — not the raw script. render_narration voices
    ``script + CTA``, so comparing against the bare script tanks fidelity
    (worst on the short lane, where the CTA dominates) — the false positive
    behind the caption_fidelity 0.00 alerts."""
    seen = {}

    async def _fake_one(*, audio_path, script, caption_text="", task_id, label, site_config):
        seen[label] = script
        return f"/tmp/{task_id}_{label}.srt"

    monkeypatch.setattr(media_transcribe_narration, "_transcribe_one", _fake_one)
    site_config = SimpleNamespace(
        get=lambda key, default=None: {
            "media.cta.video": "Subscribe to the channel.",
            "media.cta.video_short": "Follow for more.",
        }.get(key, default)
    )
    await transcribe_run({
        "task_id": "t1",
        "long_narration_audio_path": "/tmp/long.mp3",
        "short_narration_audio_path": "/tmp/short.mp3",
        "video_long_script": "Hook\nLong-form body.",
        "short_summary_script": "Short summary body.",
        "site_config": site_config,
    })
    # Label stripped, per-lane CTA appended — exactly what TTS voiced.
    # "Long-form" arrives de-hyphenated because the reference is the TTS
    # INPUT, and the render boundary spaces compound hyphens (the engine
    # breathes at them). Fidelity itself is unaffected either way: the ratio
    # tokenizer strips punctuation before diffing.
    assert seen["long"] == "Long form body.\n\nSubscribe to the channel."
    assert seen["short"] == "Short summary body.\n\nFollow for more."


@pytest.mark.asyncio
async def test_dialogue_track_captions_carry_no_cta(monkeypatch):
    """A screenplay's dialogue track never voices the video CTA, so neither its
    fidelity reference nor its captions may carry one (a 2026-10-12 cartoon
    captioned "If this helped, like the video and subscribe" over its last
    line)."""
    seen = {}

    async def _fake_one(*, audio_path, script, caption_text="", task_id, label, site_config):
        seen[label] = (script, caption_text)
        return f"/tmp/{task_id}_{label}.srt"

    monkeypatch.setattr(media_transcribe_narration, "_transcribe_one", _fake_one)
    site_config = SimpleNamespace(
        get=lambda key, default=None: {"media.cta.video": "Subscribe to the channel."}.get(key, default)
    )
    await transcribe_run({
        "task_id": "t1",
        "long_narration_audio_path": "/tmp/dialogue.wav",
        "video_long_script": "Hey Nova.\nHello Dex.",
        "dialogue_timeline": [{"kind": "line"}],
        "site_config": site_config,
    })
    script, caption = seen["long"]
    assert "Subscribe" not in script and "Subscribe" not in caption
    assert caption == "Hey Nova.\nHello Dex."


def test_atom_meta_shape():
    from poindexter.modules.content.atoms.media_transcribe_narration import ATOM_META

    assert ATOM_META.name == "media.transcribe_narration"
    assert ATOM_META.requires == ("task_id",)
    assert set(ATOM_META.produces) == {"long_caption_srt_path", "short_caption_srt_path"}


# ---------------------------------------------------------------------------
# Script-alignment (2026-08-03): burned captions read the SCRIPT text on ASR
# timings — Whisper's homophones ("gait") and phonetic names ("PHY 4") never
# reach the video.
# ---------------------------------------------------------------------------


def _aligned_provider(monkeypatch, segments):
    from poindexter.plugins.caption_provider import CaptionResult

    result = CaptionResult(
        success=True,
        segments=segments,
        srt_text="1\n00:00:00,000 --> 00:00:04,000\n" + segments[0].text + "\n",
        error=None,
    )

    class _P:
        async def transcribe(self, *, audio_path, task_id, **kwargs):
            return result

    monkeypatch.setattr(
        media_transcribe_narration, "get_caption_provider", lambda sc: _P(),
    )
    return result


@pytest.mark.asyncio
async def test_alignment_rewrites_captions_from_script(tmp_path, monkeypatch):
    from poindexter.plugins.caption_provider import CaptionSegment

    audio = tmp_path / "narration.mp3"
    audio.write_bytes(b"x")
    _aligned_provider(monkeypatch, [
        CaptionSegment(start_s=0.0, end_s=4.0, text="the PHY 4 model guards the gait"),
    ])
    srt_path = await media_transcribe_narration._transcribe_one(
        audio_path=str(audio),
        script="the Phi-4 model guards the gate",
        caption_text="The Phi-4 model guards the gate.",
        task_id="t-align", label="long", site_config=None,
    )
    content = open(srt_path, encoding="utf-8").read()
    assert "Phi-4" in content
    assert "gate." in content
    assert "PHY" not in content
    assert "gait" not in content


@pytest.mark.asyncio
async def test_alignment_disabled_keeps_asr_text(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from poindexter.plugins.caption_provider import CaptionSegment

    audio = tmp_path / "narration.mp3"
    audio.write_bytes(b"x")
    _aligned_provider(monkeypatch, [
        CaptionSegment(start_s=0.0, end_s=4.0, text="the PHY 4 model guards the gait"),
    ])
    sc = SimpleNamespace(
        get=lambda key, default=None: default,
        get_bool=lambda key, default=True: (
            False if key == "media.caption.script_alignment_enabled" else default
        ),
    )
    srt_path = await media_transcribe_narration._transcribe_one(
        audio_path=str(audio),
        script="the Phi-4 model guards the gate",
        caption_text="The Phi-4 model guards the gate.",
        task_id="t-alignoff", label="long", site_config=sc,
    )
    content = open(srt_path, encoding="utf-8").read()
    assert "PHY 4" in content  # legacy ASR text preserved


@pytest.mark.asyncio
async def test_alignment_low_match_falls_back_to_asr(tmp_path, monkeypatch):
    from poindexter.plugins.caption_provider import CaptionSegment

    audio = tmp_path / "narration.mp3"
    audio.write_bytes(b"x")
    _aligned_provider(monkeypatch, [
        CaptionSegment(start_s=0.0, end_s=4.0, text="totally unrelated audio content here"),
    ])
    srt_path = await media_transcribe_narration._transcribe_one(
        audio_path=str(audio),
        script="quarterly numbers tell a different story",
        caption_text="Quarterly numbers tell a different story.",
        task_id="t-alignlow", label="long", site_config=None,
    )
    content = open(srt_path, encoding="utf-8").read()
    assert "unrelated audio" in content  # ASR kept — bad alignment never burned

# ---------------------------------------------------------------------------
# Display chunking (2026-08-24): sentence-sized whisper segments are re-cut
# into short cues before the SRT is written, so the burn never renders a
# frame-filling text wall on the 9:16 short.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_short_lane_chunks_long_segment_into_display_cues(tmp_path, monkeypatch):
    from poindexter.plugins.caption_provider import CaptionSegment

    audio = tmp_path / "narration.mp3"
    audio.write_bytes(b"x")
    text = (
        "one two three four five six seven eight "
        "nine ten eleven twelve thirteen fourteen fifteen sixteen"
    )
    _aligned_provider(monkeypatch, [
        CaptionSegment(start_s=0.0, end_s=8.0, text=text),
    ])
    srt_path = await media_transcribe_narration._transcribe_one(
        audio_path=str(audio),
        script=text,
        caption_text="",  # no alignment — chunking applies to raw ASR text too
        task_id="t-chunk-short", label="short", site_config=None,
    )
    content = open(srt_path, encoding="utf-8").read()
    # 16 words at the short lane's default 5-word budget → 4 cues of 4 words.
    assert "\n4\n" in content
    assert "\n5\n" not in content
    cue_lines = [
        block.splitlines()[2]
        for block in content.strip().split("\n\n")
    ]
    assert all(len(line.split()) <= 5 for line in cue_lines)
    assert " ".join(cue_lines) == text


@pytest.mark.asyncio
async def test_long_lane_budget_tolerates_subtitle_sized_cues(tmp_path, monkeypatch):
    from poindexter.plugins.caption_provider import CaptionSegment

    audio = tmp_path / "narration.mp3"
    audio.write_bytes(b"x")
    text = "one two three four five six seven eight nine ten eleven twelve"
    _aligned_provider(monkeypatch, [
        CaptionSegment(start_s=0.0, end_s=6.0, text=text),
    ])
    srt_path = await media_transcribe_narration._transcribe_one(
        audio_path=str(audio),
        script=text,
        caption_text="",
        task_id="t-chunk-long", label="long", site_config=None,
    )
    content = open(srt_path, encoding="utf-8").read()
    # 12 words fit the long lane's default 14-word budget — one cue, untouched.
    assert "\n2\n" not in content
    assert text in content


@pytest.mark.asyncio
async def test_chunking_disabled_via_zero_budget(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from poindexter.plugins.caption_provider import CaptionSegment

    audio = tmp_path / "narration.mp3"
    audio.write_bytes(b"x")
    text = (
        "one two three four five six seven eight "
        "nine ten eleven twelve thirteen fourteen fifteen sixteen"
    )
    _aligned_provider(monkeypatch, [
        CaptionSegment(start_s=0.0, end_s=8.0, text=text),
    ])
    sc = SimpleNamespace(
        get=lambda key, default=None: (
            0 if key == "media.caption.short_max_cue_words" else default
        ),
        get_bool=lambda key, default=True: default,
    )
    srt_path = await media_transcribe_narration._transcribe_one(
        audio_path=str(audio),
        script=text,
        caption_text="",
        task_id="t-chunk-off", label="short", site_config=sc,
    )
    content = open(srt_path, encoding="utf-8").read()
    assert "\n2\n" not in content  # single provider cue preserved verbatim


@pytest.mark.asyncio
async def test_chunking_composes_with_alignment(tmp_path, monkeypatch):
    from poindexter.plugins.caption_provider import CaptionSegment

    audio = tmp_path / "narration.mp3"
    audio.write_bytes(b"x")
    # ASR heard phonetic junk; the aligner rewrites the text from the clean
    # script, THEN the splitter cuts the aligned text into display cues.
    _aligned_provider(monkeypatch, [
        CaptionSegment(
            start_s=0.0, end_s=8.0,
            text="the PHY 4 model guards the gait against errors in production loads today",
        ),
    ])
    script = "the Phi-4 model guards the gate against errors in production loads today"
    srt_path = await media_transcribe_narration._transcribe_one(
        audio_path=str(audio),
        script=script,
        caption_text=script,
        task_id="t-chunk-align", label="short", site_config=None,
    )
    content = open(srt_path, encoding="utf-8").read()
    assert "Phi-4" in content and "PHY" not in content
    assert "gate" in content and "gait" not in content
    assert "\n3\n" in content  # 13 words / 5-word budget → 3 cues


@pytest.mark.asyncio
async def test_word_timestamps_retime_display_cues(tmp_path, monkeypatch):
    """Word timings snap cue starts to real speech (2026-08-26 lag report):
    the provider's segment says the text spans 0-8s, but the words start at
    2.0 — the burned cue must start at the word onset minus the lead, not at
    the interpolated segment position."""
    from poindexter.plugins.caption_provider import CaptionResult, CaptionSegment, CaptionWord

    audio = tmp_path / "narration.mp3"
    audio.write_bytes(b"x")
    text = "one two three four five six seven eight nine ten"
    result = CaptionResult(
        success=True,
        segments=[CaptionSegment(start_s=0.0, end_s=8.0, text=text)],
        words=[
            CaptionWord(start_s=2.0 + i * 0.5, end_s=2.4 + i * 0.5, text=w)
            for i, w in enumerate(text.split())
        ],
        srt_text="1\n00:00:00,000 --> 00:00:08,000\n" + text + "\n",
    )

    class _P:
        async def transcribe(self, *, audio_path, task_id, **kwargs):
            assert kwargs.get("granularity") == "word"
            return result

    monkeypatch.setattr(
        media_transcribe_narration, "get_caption_provider", lambda sc: _P(),
    )
    srt_path = await media_transcribe_narration._transcribe_one(
        audio_path=str(audio), script=text, caption_text="",
        task_id="t-retime", label="short", site_config=None,
    )
    content = open(srt_path, encoding="utf-8").read()
    # 10 words → 2 cues of 5; cue 1 starts at word onset 2.0 − 0.12 lead.
    assert "00:00:01,880 --> " in content
    # Cue 2's first word ("six") starts at 4.5 → 4.38 with lead, but cue 1
    # ends at word-5's offset 4.40 and the lead never eats the previous cue.
    assert "00:00:04,400 --> " in content
    # The interpolated 0.0 start is gone.
    assert "00:00:00,000 --> " not in content


# ---------------------------------------------------------------------------
# Reclaim-then-retry on a transient ASR failure (2026-09-22)
# ---------------------------------------------------------------------------
#
# The speaches whisper load is a render-GPU allocation; Stage 2 starts seconds
# after the director's LLMs finished, so it OOM'd (HTTP 500) and both lanes
# rendered without captions behind an info finding. One VRAM reclaim + one
# retry is the fix; a non-transient failure never triggers it.


def _patch_provider_sequence(results):
    """Provider whose transcribe() returns ``results`` in order."""
    provider = MagicMock()
    provider.transcribe = AsyncMock(side_effect=list(results))
    factory = MagicMock(return_value=provider)
    return patch.object(media_transcribe_narration, "get_caption_provider", factory), provider


def _oom_result():
    return CaptionResult(
        success=False, segments=[], srt_text="",
        error="speaches transcription HTTP 500: Internal Server Error",
    )


@pytest.mark.asyncio
async def test_transient_failure_reclaims_once_and_retries(monkeypatch):
    reclaims: list[int] = []

    async def fake_reclaim():
        reclaims.append(1)

    monkeypatch.setattr(media_transcribe_narration, "_reclaim_for_captions", fake_reclaim)
    findings: list[dict] = []
    monkeypatch.setattr(
        media_transcribe_narration, "emit_finding", lambda **kw: findings.append(kw),
    )
    ctx, provider = _patch_provider_sequence([_oom_result(), _caption_result(srt_text="SRT-DOC")])
    with ctx:
        srt = await _transcribe_one(
            audio_path="/tmp/narration.wav", script="", task_id="t-retry",
            label="short", site_config=None,
        )

    assert srt and os.path.exists(srt)
    assert reclaims == [1], "exactly one reclaim between the two attempts"
    assert provider.transcribe.await_count == 2
    kinds = [f["kind"] for f in findings]
    assert "caption_retry_recovered" in kinds and "caption_unavailable" not in kinds


@pytest.mark.asyncio
async def test_retry_still_failing_reports_unavailable_as_retried(monkeypatch):
    monkeypatch.setattr(media_transcribe_narration, "_reclaim_for_captions", AsyncMock())
    findings: list[dict] = []
    monkeypatch.setattr(
        media_transcribe_narration, "emit_finding", lambda **kw: findings.append(kw),
    )
    ctx, provider = _patch_provider_sequence([_oom_result(), _oom_result()])
    with ctx:
        srt = await _transcribe_one(
            audio_path="/tmp/narration.wav", script="", task_id="t-retry-fail",
            label="long", site_config=None,
        )

    assert srt == ""
    assert provider.transcribe.await_count == 2
    (unavailable,) = [f for f in findings if f["kind"] == "caption_unavailable"]
    assert unavailable["extra"]["retried"] is True
    assert unavailable["severity"] == "warn"  # a reclaim did not help: louder than the first miss


@pytest.mark.asyncio
async def test_non_transient_failure_does_not_reclaim_or_retry(monkeypatch):
    reclaim = AsyncMock()
    monkeypatch.setattr(media_transcribe_narration, "_reclaim_for_captions", reclaim)
    monkeypatch.setattr(media_transcribe_narration, "emit_finding", lambda **kw: None)
    no_segments = CaptionResult(
        success=False, segments=[], srt_text="", error="speaches returned no usable segments",
    )
    ctx, provider = _patch_provider_sequence([no_segments])
    with ctx:
        srt = await _transcribe_one(
            audio_path="/tmp/narration.wav", script="", task_id="t-nontransient",
            label="short", site_config=None,
        )

    assert srt == ""
    reclaim.assert_not_awaited()
    assert provider.transcribe.await_count == 1


@pytest.mark.asyncio
async def test_retry_disabled_by_setting(monkeypatch):
    reclaim = AsyncMock()
    monkeypatch.setattr(media_transcribe_narration, "_reclaim_for_captions", reclaim)
    monkeypatch.setattr(media_transcribe_narration, "emit_finding", lambda **kw: None)
    site_config = SimpleNamespace(get=lambda key, default=None: "false"
                                  if key == "media.caption.reclaim_retry_enabled" else default)
    ctx, provider = _patch_provider_sequence([_oom_result()])
    with ctx:
        srt = await _transcribe_one(
            audio_path="/tmp/narration.wav", script="", task_id="t-disabled",
            label="short", site_config=site_config,
        )

    assert srt == ""
    reclaim.assert_not_awaited()
    assert provider.transcribe.await_count == 1


@pytest.mark.asyncio
async def test_reclaim_raising_still_retries(monkeypatch):
    async def boom():
        raise RuntimeError("scheduler unavailable")

    monkeypatch.setattr(media_transcribe_narration, "_reclaim_for_captions", boom)
    monkeypatch.setattr(media_transcribe_narration, "emit_finding", lambda **kw: None)
    ctx, provider = _patch_provider_sequence([_oom_result(), _caption_result(srt_text="SRT-DOC")])
    with ctx:
        srt = await _transcribe_one(
            audio_path="/tmp/narration.wav", script="", task_id="t-reclaim-boom",
            label="short", site_config=None,
        )

    assert srt and os.path.exists(srt)
    assert provider.transcribe.await_count == 2


def test_transient_classifier():
    ok = _oom_result()
    assert media_transcribe_narration._is_transient_caption_failure(ok)
    assert media_transcribe_narration._is_transient_caption_failure(
        CaptionResult(success=False, segments=[], srt_text="", error="ConnectError: [Errno 111] Connection refused"),
    )
    assert not media_transcribe_narration._is_transient_caption_failure(
        CaptionResult(success=False, segments=[], srt_text="", error="audio_path does not exist"),
    )
    assert not media_transcribe_narration._is_transient_caption_failure(_caption_result())


# ~600 words of VARIED prose, the size of a 4-minute narration. Varied on
# purpose: a fixture that repeats one sentence hands the character matcher
# huge identical blocks to lock onto, which masks the very collapse these
# tests exist to pin — the repetitive first draft scored 0.65 where real prose
# scores 0.04.
_FIDELITY_VOCAB = (
    "distributed reinforcement learning keeps policy weights synchronized across "
    "separate jobs without a high speed interconnect the adapter becomes the "
    "transport and a storage bucket stands in for the shared network so trainer "
    "and inference replicas agree on which version they are serving while drift "
    "quietly scores rollouts against an obsolete policy"
).split()
_FIDELITY_SCRIPT = " ".join(
    _FIDELITY_VOCAB[(i * 7 + (i * i) % 11) % len(_FIDELITY_VOCAB)] for i in range(600)
)


class TestFidelityIsMeasuredInWords:
    """The check scored 0.400 on the 2026-09-22 NCCL long form while 548 of its
    591 words matched, and its finding blamed "a TTS dropout or truncation"
    that never happened.

    Cause: `SequenceMatcher` compares CHARACTERS when given strings, and past
    200 elements its autojunk heuristic drops every element occurring in more
    than 1% of the sequence — in a 3,800-character narration, every common
    letter. The old fixtures here were a few dozen characters, under that
    floor, so they could not see it. Every fixture below is realistically long
    on purpose.
    """

    SCRIPT = _FIDELITY_SCRIPT

    @staticmethod
    def _drop_words(text: str, keep: float) -> str:
        words = text.split()
        return " ".join(words[: int(len(words) * keep)])

    def test_a_near_perfect_long_transcript_scores_high(self):
        """One word in 30 misheard — the normal ASR case."""
        words = self.SCRIPT.split()
        asr = " ".join(w if i % 30 else "misheard" for i, w in enumerate(words))
        assert len(self.SCRIPT) > 3000, "fixture must clear the autojunk floor"
        assert media_transcribe_narration._fidelity_ratio(asr, self.SCRIPT) > 0.9

    def test_the_old_char_level_call_would_have_failed_that_same_pair(self):
        """The guard: this is the exact comparison that shipped, and it scores
        a near-perfect transcript far below the 0.80 threshold."""
        import difflib

        words = self.SCRIPT.split()
        asr = " ".join(w if i % 30 else "misheard" for i, w in enumerate(words))
        shipped = difflib.SequenceMatcher(
            None,
            media_transcribe_narration._normalize(asr),
            media_transcribe_narration._normalize(self.SCRIPT),
        ).ratio()
        assert shipped < 0.5, "autojunk no longer collapses the ratio; re-check the fix"
        assert media_transcribe_narration._fidelity_ratio(asr, self.SCRIPT) > 0.9

    def test_a_real_dropout_is_still_caught(self):
        """Half the narration missing must still fall under 0.80, or the fix
        would have traded a false alarm for a blind spot."""
        asr = self._drop_words(self.SCRIPT, 0.5)
        assert media_transcribe_narration._fidelity_ratio(asr, self.SCRIPT) < 0.80

    def test_a_third_missing_is_the_threshold(self):
        """What 0.80 means in words: ratio is 2k/(k+1) for a transcript holding
        fraction k of the script, so 0.80 sits at k = 2/3. Stated here so the
        setting's sensitivity is on the record."""
        assert media_transcribe_narration._fidelity_ratio(
            self._drop_words(self.SCRIPT, 0.60), self.SCRIPT) < 0.80
        assert media_transcribe_narration._fidelity_ratio(
            self._drop_words(self.SCRIPT, 0.75), self.SCRIPT) > 0.80

    def test_spelled_out_acronyms_cost_only_a_few_points(self):
        """The reference is the text TTS received, so it carries "v l l m"
        where ASR writes "vllm". Real, expected, and must not trip the gate."""
        script = self.SCRIPT + " the v l l m server reached one point one four"
        asr = self.SCRIPT + " the vllm server reached 1 14"
        assert media_transcribe_narration._fidelity_ratio(asr, script) > 0.90

    def test_detail_reports_the_word_counts(self):
        ratio, matched, total = media_transcribe_narration._fidelity_detail(
            self.SCRIPT, self.SCRIPT)
        assert ratio == 1.0 and matched == total == len(self.SCRIPT.split())

    def test_empty_either_side_is_zero_not_a_crash(self):
        assert media_transcribe_narration._fidelity_detail("", self.SCRIPT)[0] == 0.0
        assert media_transcribe_narration._fidelity_detail(self.SCRIPT, "")[0] == 0.0


class TestNumbersAreComparedAsSpoken:
    """TTS gets "one hundred fifty five thousand"; Whisper writes "155,472"."""

    SCRIPT = (
        "A developer built a 155,472-parameter chatbot. It takes 98.25 KiB of flash "
        "and about 67.8 KiB of RAM, with 300 million training tokens."
    )
    HEARD = (
        "A developer built a 155,472 parameter chatbot. It takes 98.25 KB of flash "
        "and about 67.8 KB of RAM with 300 million training tokens."
    )

    def _ratio(self, heard: str) -> float:
        from poindexter.services.site_config import SiteConfig

        sc = SiteConfig(initial_config={})
        spoken = media_transcribe_narration._as_spoken
        return media_transcribe_narration._fidelity_ratio(
            spoken(heard, sc), spoken(self.SCRIPT, sc),
        )

    def test_a_complete_number_heavy_short_passes(self):
        """Task 217aa4e5 (2026-12-24) scored 0.79 with nothing missing."""
        assert self._ratio(self.HEARD) > 0.9

    def test_missing_speech_is_still_caught(self):
        words = self.HEARD.split()
        assert self._ratio(" ".join(words[: len(words) // 2])) < 0.8

    def test_without_settings_the_text_is_left_alone(self):
        assert media_transcribe_narration._as_spoken("155,472", None) == "155,472"
