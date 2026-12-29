# Media personas — a face bound to a voice

**Status:** shipped 2026-09-14 — persona records, voice seam, CLI, and the
`presenter` shot source that puts the persona on camera inside a video.

## Why

The 2026-09-14 talking-head spike proved Wan 2.2 S2V renders a lip-synced
presenter from a portrait plus narration. It also rendered a female narration
onto a male portrait, because the voice was a setting (`podcast_tts_voice`) and
the face was a file, chosen separately. A presenter has to be one object.

## Shape

A persona is the key family **`persona.<slug>.<field>`** in `app_settings` —
the same shape as the per-niche media policy (`niche.<slug>.media.*`), not a
new table. That means no migration, synchronous reads from the cached
`SiteConfig` wherever the TTS seam and prompt renders already live, and the
existing settings CLI / API / MCP edit it from a phone today.
`poindexter/services/persona_service.py` adds validation, listing by prefix,
niche resolution, voice inheritance and the portrait render.

| Field (`persona.<slug>.`)                          | Meaning                                                                                                                         |
| -------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------- |
| `display_name`, `description`                      | Who the presenter is; the description seeds the portrait prompt                                                                 |
| `voice_provider`, `voice_id`                       | `kokoro` or `chatterbox`; the voice id. **Empty `voice_id` inherits `podcast_tts_voice`**                                       |
| `voice_ref_audio_url`                              | Chatterbox clone reference (optional)                                                                                           |
| `voice_exaggeration`                               | Chatterbox emotion strength for this persona (0-2); empty keeps the shared `plugin.tts_provider.chatterbox.exaggeration`        |
| `portrait_url`, `portrait_prompt`, `portrait_seed` | The canonical reference still (R2) and how to regenerate it                                                                     |
| `portrait_url_vertical`                            | The same person framed for a 9:16 frame; empty uses `portrait_url` for every frame shape                                        |
| `style_policy`                                     | `photoreal` or `stylized`; must agree with the niche media policy                                                               |
| `enabled`                                          | A disabled persona resolves to none, never to a different one                                                                   |
| `render_prompt_suffix`                             | Per-persona shaping for the S2V prompt (framing, mood)                                                                          |
| `appearance`                                       | Character sheet: the canonical visual description joined into every still that shows this persona (falls back to `description`) |
| `personality`                                      | Character sheet: how the character talks and behaves; read only by the screenplay writer                                        |

**Selection:** `niche.<slug>.media.persona` → `media_default_persona` → none.
The seeded default is `presenter` (photoreal, voice inherited), so a fresh
install keeps exactly the narration voice it had.

**Voice seam:** `podcast_service._select_voice(site_config, key, niche_slug=)`
returns the persona's `voice_id` when one resolves and rotation is off; the
narration atoms pass the task's niche through `render_narration(niche_slug=)`.
Rotation (`tts_voice_rotation_enabled`) stays an explicit opt-in that wins over
the persona — an operator who turned rotation on asked for variety.

**Engine follows the persona.** `synthesize` resolves the persona once: a
`voice_provider=chatterbox` persona renders through the Chatterbox sidecar
with its own `voice_ref_audio_url` as the zero-shot clone reference (a path
inside the sidecar, e.g. `/app/voices/matt-voice.wav`), whatever
`podcast_tts_engine` says; a `kokoro` persona renders through Speaches. If the
persona's `voice_exaggeration`, when set, replaces the shared emotion strength
for its lines only, so a lively character and a calm narrator can share the
sidecar. Kai is a Chatterbox clone of a clip of his own earlier Kokoro voice
(`/app/voices/kai-ref.wav`) at 0.9, picked by ear on 2026-10-13 over Kokoro,
which has no emotion control. If the
clone fails, the ladder falls back to the install's normal voices _without_
the persona, so a broken reference degrades to the house voice, never to
silence.

## Operator surface

```bash
poindexter personas list
poindexter personas show presenter
poindexter personas create host --display-name "Host" --voice-id bm_george --style stylized \
    --description "a calm technology host in his forties"
poindexter personas set presenter voice_id bf_emma
poindexter personas portrait presenter --seed 21         # render + upload, stores portrait_url
poindexter personas set-portrait presenter ./face.png    # upload an existing still
poindexter personas set-portrait presenter ./tall.png --vertical   # the portrait for 9:16 frames
poindexter settings set niche.glad-labs.media.persona presenter
```

`portrait` renders through `ImageService.generate_image_result` (GPU lock,
operator priority) and uploads to `personas/<slug>-<seed>.png` on the
configured storage; the previous portrait stays in the bucket.

## Presenter shots in a video

`source: "presenter"` in a shot list is a talking-head clip of the niche's
persona speaking that shot's narration window. The director learns about it
from the `{presenter_policy}` section of both director prompts (and both
review prompts), which `media_subject_policy.resolve_media_policy` fills:
"PRESENTER AVAILABLE — `<name>` …" when an enabled persona with a portrait is
allowed by the niche's media policy, otherwise "NEVER emit presenter". A
photoreal persona needs `human_subjects=allow` + `style_policy=any`; a
stylized one needs people allowed at all.

**The portrait sets the framing.** The clip starts from the portrait cropped
to the frame's shape, about its centre. The presenter's portrait is a wide
head-and-shoulders picture, and the middle of it in a 9:16 frame is a face
that fills the screen. `portrait_url_vertical` is the same person drawn for a
tall frame (head and shoulders, cut just below the neckline), and a Short
uses it when it is set (`Persona.portrait_for`). It was made from the wide
portrait with the image-edit model (`reference_frames.render_reference_frame`,
one reference), which kept the face, then cropped. Cast shots are unchanged.

**No hands in the frame.** The operator's rule for the presenter is a talking
head with no hands, and asking the speech model for none is not enough. Once
the portrait shows shoulders and chest the model moves the arms it can see:
of the first seven clips drawn from the head-and-shoulders portrait
(2026-12-23), four had a hand in them, three as a fingertip at the bottom
edge and one as a full gesture at chest height. Two clips checked by eye
beforehand had shown none.

So each clip is measured (`services/video_renderers/presenter_hands.py`). The
portrait says where the person's skin ends, the neckline; below it the picture
is clothing, and skin-coloured area that turns up there in any frame is a
hand. Clean clips read 0.00% of that area; the four with a hand read 0.22% to
9.4%. More than `video_presenter_hands_max_skin_pct` (0.1) is a hand, and the
renderer puts it right, taking each step only if the one before left it in:

1. A hand that needs no more than `video_presenter_hands_crop_max_pct` (10) of
   the frame cut from the bottom is cut away, with the same share off the
   sides so the picture keeps its shape. No render.
2. A bigger one is drawn again, `video_presenter_hands_redraw_attempts` (1)
   times, and measured again.
3. The shot is drawn from the persona's wide `portrait_url`, which in a tall
   frame is nearly all face. A hand can still come in beside the neck, so this
   clip is measured as well, and cut or drawn again the same way.
4. When nothing comes out clean, the close-up that showed the least is used, or
   with no second portrait the attempt that did.

**A close-up is measured differently.** Its neck runs off the bottom of the
frame, so there is no neckline to look below. The bottom quarter is watched
instead, wherever the portrait does not already show skin. Until 2026-12-28
the close-up was used unmeasured, and the Short for "Low Vram Lora Training"
shipped to review with a hand in it for five seconds. Of the 40 close-up runs
in the Shorts then on disk, two had a hand (12.9% and 14.2%) and the other 38
read 0.07% or less, where a turn of the jaw is what shows.

Every hand is recorded as a `presenter_hands_in_frame` finding with what was
done (log only: the renderer has already dealt with it, except in step 4,
whose outcome reads "NOT put right"). The check does not judge what it cannot:
a portrait that is skin right across the bottom of the frame, or one with no
skin tone in it, is taken as drawn, and so is a clip whose frames cannot be read.
It is a colour test, so a costume in a skin tone reads as skin. Cast shots
are not checked: a character acting a line is meant to gesture.
`video_presenter_hands_check_enabled=false` turns it off.

Render (`shot_list_renderer._render_presenter_clip`): fetch the portrait →
cut `[narration_offset_s, +duration_s]` of the narration to mono 16 kHz →
reclaim image-gen and check `video_presenter_min_free_vram_gb` → call the
ComfyUI provider with `audio_path` (speech path, provider pinned to
`comfyui`). The compositor maps only the narration track's audio, so the
clip's own muxed speech is never doubled. Every miss returns a failed shot
with a `presenter_render_fallback` finding and the substitution ladder fills
the slot.

Format (2026-09-23): the presenter opens the video (the hook, to camera),
returns at the midpoint (the turn) and closes it (the takeaway), and the
director adds as many further presenter shots as the script earns. The four
prompts carry the format through `{presenter_policy}`, and
`media_subject_policy.place_presenter_beats` enforces it on every director and
review output before the list is stored. It has to be the stored list: the
YouTube synthetic-media disclosure reads it, so a face added only at render
time would ship undisclosed. A missing beat adopts a presenter shot the
director put beside it (for the midpoint, anywhere in the middle third) or
else promotes the target shot, dropping its visual fields. A `holdover` or
`cli_demo` is never overwritten, and three presenter shots are never stacked,
because the schema rejects any source three times running.

One chunk per shot (2026-10-05): S2V renders speech in 4.8 s chunks, and
every chunk seam jumps. The next chunk does not continue the previous chunk's
pose, so the face lurches and the lips miss for about a second (12 of 12 seams
on raw clips, each a 7-10x spike in frame-to-frame change at exactly 4.81 s;
the operator saw it on a Short's closing beat). The narration fit stretches
planned durations by up to ~1.36x, so a cap on the director's plan cannot
hold; the renderer applies it to the FITTED window instead.
`_fit_presenter_to_chunk_budget` runs in the presenter phase, after every other
shot has rendered. When the fitted window exceeds
`video_presenter_max_chunks_per_shot` chunks (default 1; `0` = uncapped),
planned seconds move to a b-roll neighbour until it fits, and the total does
not change, so no other shot moves. The opening and middle beats keep the
start of their passage and the next shot plays the rest; the closing beat
keeps the end, so the sign-off stays on the face. The neighbour's plan and its
rendered result both carry the moved seconds, so the assembly and any repair
re-render lay out the timeline the speech was cut from.

A neighbour has to exist, so two shapes are tidied away
(`media_subject_policy.tidy_presenter_sequence`, 2026-10-07). Both shipped in
the 2026-10-06 renders. **No two presenter shots back to back.** Unsealed closed
on a pair: the face cut to the face (framing, head and light all jump), and the
closing one had no b-roll beside it, so it rendered two chunks and the second
turned the frame green and blurred the face. In a run of adjacent presenter
shots the first is kept, or the last when the run ends the video, and the rest
become `image_kenburns` stills of their intent. **Nothing after the closing
presenter.** DeepSeek's director appended a 16 s "buffer for the branded end
card" that drew the logo, so 21 s of narration played over a white wordmark
after the face had signed off. When the format has a closing beat, shots after
the last presenter shot move in front of it, and `narration_offset_s` is laid
out again over the moved span. `place_presenter_beats` runs the tidy before the
list is stored, and the renderer runs it again (`_tidy_presenter_sequence`) so
a list stored before the rule, or a reviewer that re-introduced either shape,
is still covered. It never adds a face, and at render time it keeps the stored
`idx`. The director is told both rules in the PRESENTER section of its prompt.

Budget: `video_presenter_shots_max` defaults to `-1`, meaning no ceiling. The
operator's rule is no limit the render does not need in order to work. A
value of 0 or more is an optional GPU budget (each clip is a full S2V render,
about 12 minutes on the 5090): it trims the beats in priority order (opening,
midpoint, closing) and demotes extra presenter shots to `image_kenburns`
stills of their intent. Any presenter shot on a niche with no available
persona is downgraded to `image_kenburns` at render time
(`presenter_unavailable` finding). Presenter shots are not vision-QA
regenerable — a regen would cost a full render for a stochastic gain.
`video_presenter_render_prompt` is the S2V prompt template
(`{display_name}`), followed by the persona's `render_prompt_suffix` and the
shot's optional delivery note.

A demoted shot has no picture prompt of its own, only its intent, which is the
director's note to itself. Until 2026-12-29 that note was the picture prompt,
and "the 'turn' — reframing the redundant checks as a waste of time" came back
as the word TURN across the frame. The renderer now has the director model
write a wordless subject for such a still
(`_write_subjects_for_intent_prompts`), and takes the label, quotes and planning
verbs off the note when the model gives nothing usable. Screenplay lists are
left alone: there the intent is the picture.

## Characters and cast shots (creative studio)

A persona is also a **character** that a screenplay can cast (the creative
studio, poindexter#1134). Two optional shot fields carry the cast:

- `Shot.characters` lists the persona slugs in frame. Before rendering,
  `services/character_prompt.py` joins each one's `appearance` in front of
  the still's prompt (for `image_gen`, `image_kenburns` and `generative`
  shots). The description lives once, on the persona, so it is identical in
  every shot. Measured 2026-10-12: that plus a fixed seed kept one character
  consistent across three styles and two scenes. An unknown or
  description-less character is skipped with a warning, not a failed render.
- `Shot.speaker` names who talks in a `presenter` shot (a **cast shot**). The
  renderer lip-syncs that persona's portrait to the shot's slice of the
  dialogue track. The blog-format presenter rules do not apply to cast shots:
  the per-video cap (`video_presenter_shots_max`), the one-seamless-take tidy,
  and the niche's presenter availability. A dialogue is back-to-back talking
  shots by design, and the cast is an explicit choice by the plan. The schema's
  pacing rule counts a presenter streak per speaker, so cutting between two
  speakers is fine but one speaker three times running is not.

`VideoShotList` holds up to 120 shots (`MAX_SHOTS`); the blog director keeps
its own 30-shot cap.

Set up a character:

```bash
poindexter personas create dex --display-name Dex --style stylized
poindexter personas set dex appearance "a cheerful young fox engineer, orange fur, round amber goggles pushed up on his head, teal lab jacket over a black t-shirt"
poindexter personas set dex personality "eager, curious, loves puns, explains things simply"
poindexter personas set dex voice_id am_puck
poindexter personas portrait dex
```

## Rules that follow

- A persona's `style_policy` must be allowed by the niche's media policy
  ([media-subject-policy](media-subject-policy.md)); the shot-list validator
  will refuse a photoreal presenter on a niche that forbids people.
- Publishing a realistic synthetic presenter to YouTube carries the
  altered/synthetic-content disclosure: `media_distribute` sets
  `status.containsSyntheticMedia` from the post's shot list + persona
  (`video_contains_synthetic_media`: a `presenter` shot with a photoreal
  persona → true; a stylized presenter is a character, not a likeness). A cast
  shot is judged by its own speaker's persona; one that cannot be looked up
  counts as photoreal, so a gap over-discloses rather than under-discloses.
  `youtube_contains_synthetic_media` = `auto` | `true` | `false` overrides
  per channel.
- Speech-to-video cost: ~420 s and ~31.9 GB per 4.8 s chunk on a 5090
  ([comfyui-video-provider](comfyui-video-provider.md)).
