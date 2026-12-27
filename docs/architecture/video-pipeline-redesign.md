# The video pipeline

**Last Updated:** 2026-12-26

How an approved article becomes a long video and a Short on YouTube. For how each
shot is chosen, drawn and checked, see [Video shots](video-composition.md).
Podcasts have [their own pipeline](podcast-pipeline-stage3.md), so a failed video
never stops an episode.

## The path of a video

1. **Planning, with the article.** The [content pipeline](multi-agent-pipeline.md)
   writes the two narration scripts and a shot list for each video. Both scripts are
   written from the whole article (up to `media_scripts_article_max_chars`, 24,000
   characters). They are saved with the task, so rendering again later never invents a
   new plan.
2. **You approve the article.** That also releases the video plan.
3. **Rendering.** `dispatch_media_pipeline` looks every five minutes for approved
   articles with a plan and no video, checks that the GPU services are healthy, and
   runs `media_pipeline`. It is off until you set `media_pipeline_trigger_enabled`
   to `true`.
4. **You approve each video.** The long video and the Short are separate: rejecting
   one doesn't affect the other. Use the console's media drawer, or
   `poindexter media pending`, `approve` and `reject`. A rejection can carry a reason
   (`--reason`).
5. **Uploading.** `media_distribute` runs every ten minutes and sends approved videos
   to YouTube, as well as copying the long video to storage for the video feed.

`media_reconciliation` runs every 15 minutes and re-queues a video that should exist
but doesn't, up to `media_pipeline_redispatch_max` times (default 3).

## The steps of `media_pipeline`

`services/media_pipeline_spec.py` is the definition. In order:

| Step                   | What it does                                               |
| ---------------------- | ---------------------------------------------------------- |
| `load_scripts`         | Reads the saved scripts and shot lists                     |
| `render_narration`     | Speaks both scripts                                        |
| `transcribe_narration` | Times the words, for captions and for checking the speech  |
| `qa_audio`             | Checks for silence, low volume and wrong length            |
| `render_long_video`    | Draws and joins the long video (16:9)                      |
| `render_short_video`   | The same for the Short (9:16)                              |
| `render_thumbnail`     | Makes the [thumbnail](../operations/youtube-thumbnails.md) |
| `package_short`        | Writes the Short's title and description                   |
| `media_qa`             | Checks length, captions and unwanted people in frame       |
| `persist_media`        | Records the finished files for review                      |

## Which videos an article gets

The niche decides, in `niches.default_media_to_generate`. A niche that names the
Short but not the long video gets a Short only.

A niche can also skip your review of a video type with
`niche.<slug>.media.<medium>.auto_approve`. It is off by default.

## The closing card

The last spoken lines of a video play over a brand card instead of leftover
footage. The renderer finds where the outro starts from the captions, ends the shots
there, and draws the card in code. If your logo file (`video_endcard_logo_path`) is
missing or the drawing fails, a plain card with the site name is used. The
`video_endcard_*` settings control it.

## Narration, captions and checks

- **Per-lane TTS narration (#689)** — the `media.render_narration` atom
  regenerates the long AND short narration audio in Stage 2 from their OWN
  scripts (`video_long_script` / `short_summary_script`) with their OWN CTAs
  (`media.cta.video` / `media.cta.video_short`), into
  `long_narration_audio_path` / `short_narration_audio_path`. There is **no
  shared `podcast_audio_path` base** — the earlier "both renders narrate the
  same podcast audio" plan left every rendered video **silent**, because
  Stage 2 never carried the podcast audio across from Stage 1. The podcast and
  both video lanes all synthesize through the shared `_narration_render` helper
  (`podcast_service` / `tts_providers`). The voice is a setting; see
  [One voice or several](#one-voice-or-several).
- **One ASR pass _per lane_** (`media.transcribe_narration`) over that lane's
  own narration audio does double duty:
  - **(a) Captions** — emits the lane's `.srt` (`long_caption_srt_path` /
    `short_caption_srt_path`) burned in by that lane's render (#676). Caption
    TEXT is the clean script force-aligned onto the ASR timings
    (`caption_align`, 2026-08-03), then re-cut into short **display cues**
    (2026-08-24: `media.caption.{short,long}_max_cue_words`, defaults 5 / 14 —
    whisper's sentence-sized segments burned whole wrapped into a
    frame-filling text wall on the 9:16 short). Burn styling is
    resolution-normalized: `caption_font_height_pct` expresses glyph height
    as a percent of frame height (ASS FontSize is a fraction of PlayResY=288,
    so raw units silently doubled between the 16:9 and 9:16 lanes), and
    position resolves per orientation (portrait → middle, landscape →
    bottom) — see the `FFmpegLocalCompositor` module docstring for the knobs.
  - **(b) Fidelity QA** — diff the lane's ASR transcript against that lane's
    source script to catch TTS dropouts / mispronunciations / truncation.
    (The fidelity reference is built from the provider's original segments —
    display chunking never affects QA.)
- **`qa.audio` atom (#1193, dual-lane #689)** — runs the deterministic
  ffprobe/ffmpeg checks (silence / volume / duration-vs-script) on **each**
  narration lane, nesting the results under `audio_qa_result['long']` /
  `['short']`. (The audio-native model — Qwen2-Audio 7B-Instruct / Ola — that
  _listens_ for pacing / repetition / tone mismatch is deferred until the model
  is available.)
- **`media_qa` also runs:** frame **human-detection** (catches photoreal-human policy violations before ship), caption-presence, and A/V duration sync — replacing the audit-era check that only validated duration + file size.

### One duration contract per lane (silent-tail fix, 2026-07-31)

The lane's **narration audio is the timing source of truth**, end to end. The
2026-07 long videos were rejected for running ~2 minutes past end-of-speech
because three components each used a different reference:

- **Stage 1 (director)** planned shots over the **podcast script** — content
  AND `target_duration_s` (`words/2.5`, clamped ≤300s) — while
  `media.render_narration` voices the much shorter `video_long_script`. When
  #689 split the narration scripts, the director stage was never moved over.
  Now the long director + `review_video_shot_list` take script AND target from
  `video_long_script` (fallback `podcast_script` — the exact resolution order
  the narration atom uses), and the `video.long_form_narration` prompt carries
  a `~{target_seconds}s / ~{target_words}w` ask from `video_long_target_seconds`
  (it previously had **no length target at all**), with a sentence-safe trim +
  `long_script_trimmed` finding above `video_long_max_seconds` — the same
  ceiling the director's estimate clamps to.
- **Stage 2 (render)** — narration-fit now covers **both lanes and both
  directions**. Stretch (#867) fills a narration overhang by proportional
  rescale or cycling; the new **compress** regime scales an over-planned list
  down to `narration + video_fit_trailing_hold_seconds` (default 3s outro
  beat), flooring shots at `video_fit_min_shot_seconds` so a deep over-plan
  can't flicker. Ceilings are lane-appropriate: `video_short_max_shot_seconds`
  (9) vs `video_long_max_shot_seconds` (30 — long-form legitimately holds a
  shot 15-30s; the short ceiling would shred it into cycled fragments).
  Because the fit is render-side, **rejected posts fix themselves on
  re-render** (re-render ≠ regen: Stage-1 scripts stay frozen).
- **QA (`media.qa` Check A)** compares the rendered video against the lane's
  **actual narration audio** when present (asymmetric bounds: under-run beyond
  `media.qa.av_sync_tolerance_s` = the speaker is cut off; over-run beyond
  `video_fit_trailing_hold_seconds` + tolerance = a silent tail), falling back
  to the plan total only when no narration exists. Comparing against the plan
  both missed the silent-tail rejections (the video matched its over-long plan
  perfectly) and false-alarmed on every narration-fitted short.
  `media.persist` likewise records the **probed** file duration into
  `media_assets` (plan total only as fallback).

### Narration outage + empty-script hardening (2026-08-15)

Narration is fail-soft (a TTS failure must not halt the graph), which left two
degradation paths that both ended in operator rejections:

- **TTS outage → silent videos.** The chatterbox sidecar is an opt-in
  `--profile tts-hq` compose service: a stack stop leaves it stopped and a
  plain `compose up -d` never restarts it. During the 2026-08-13 two-day
  outage every render shipped voiceless AND caption-less (captions are ASR of
  the narration), while the per-render `narration_synthesis_failed` warns
  routed to Discord and scrolled past. Three layers now close this:
  1. **Dispatch preflight** — `check_media_infra_health` probes the configured
     engine's `/health` (`media_tts_gate_enabled`, skipped when
     `podcast_tts_enabled` is off), so an outage **defers** renders instead of
     degrading them; burned re-dispatch attempts self-heal on recovery via the
     existing cap-reset machinery. See
     [video-render-vram-gate.md](video-render-vram-gate.md).
  2. **Escalation** — `ProbeNarrationFailureJob` (hourly) pages **critical →
     Telegram** on a `narration_synthesis_failed` cluster
     (`narration_failure_min_count` per `narration_failure_window_hours`) OR
     on its own live TTS probe staying down
     `narration_failure_min_consecutive_probes` consecutive runs. The second
     trigger exists because the dispatch gate turns a total outage into
     silent deferral — zero failure findings exactly when it matters.
  3. The per-render finding (poindexter#910) stays as the forensic record.

- **Empty frozen scripts → podcast-voiced videos.** A GPU-admission skip of
  Stage-1 `media_scripts` freezes `video_long_script=''` permanently, and the
  narration atom's deliberate `video_long_script → podcast_script` fallback
  then voices the **entire podcast episode** over the video (a 371s video
  narrating a 5,375-char podcast script). `BackfillMediaScriptsJob`
  (6-hourly, batch `backfill_media_scripts_batch`) finds publishable,
  media-bearing pieces with an empty long script and **no operator-approved
  video**, and runs the shared `modules/content/media_regen.py` core: regen
  the video scripts in **video-only mode** (`media_scripts_video_only`
  context flag — no podcast LLM call, no TTS/sting/ambient side effects;
  published podcast artifacts are never touched), replan the shot lists over
  the NEW long script, write back the five video keys, delete the bad-script
  renders, reset their approvals, clear the dispatch marker. The
  `regen_media_scripts.py` operator CLI is a thin wrapper over the same core.
  Fail-conservative: any step that produces nothing usable writes nothing and
  leaves the piece for the next cycle.

## One voice or several

Every video uses one configured voice. To vary it, set `tts_voice_rotation_enabled`
to `true` and list voices in `tts_voice_pool`. The choice depends only on the task, so
rendering again gives the same voice.

## Where to look when something is wrong

- The Pipeline board in Grafana: videos waiting for review, and why videos were
  rejected.
- `atom_runs` has one row per step of each run, with its time and result.
- `audit_log` has a `video_shot_rendered` row per shot; see
  [Video shots](video-composition.md).
- [GPU memory during renders](video-render-vram-gate.md): why a render waits.

This page replaced the June 2026 design
([poindexter#689](https://github.com/Glad-Labs/poindexter/issues/689)). TikTok and
Instagram, which that design planned as a later phase, are not finished.
