# Video shots

**Last Updated:** 2026-12-26

How a video is planned as a list of shots, and how each shot is drawn, checked and
joined. The first half explains how it works. The second half records what was
measured and why each rule exists. For the whole path from article to YouTube, see
[The video pipeline](video-pipeline-redesign.md).

## Three parts

1. **The director** is a language model step (`stage.generate_video_shot_list`). It
   reads the narration and writes a shot list. A second step reviews and improves it.
   The prompts are in `skills/content/video-director/SKILL.md`, and the model is
   `video_director_model`.
2. **The renderer** (`services/video_renderers/shot_list_renderer.py`) draws every
   shot, checks each one with a vision model, and replaces the ones that fail.
3. **The compositor** (`services/media_compositors/ffmpeg_local.py`) joins the shots
   and adds the narration, background sound and captions.

## The shot list

`schemas/video_shot_list.py` is the definition. The long video and the Short each
have their own list, saved with the task in `pipeline_versions`. Publishing copies the
long one to `posts.video_shot_list`. A shot looks like this:

```json
{
  "idx": 1,
  "duration_s": 5,
  "intent": "abstract: illustrate the metaphor",
  "source": "image_kenburns",
  "prompt": "an open glass door with abstract data flowing through",
  "narration_offset_s": 6
}
```

- `source` says how the shot is made (next section).
- `prompt` is for generated pictures and `query` is for stock footage.
- `narration_offset_s` is where in the narration the shot starts. The narration is
  never cut up: it plays whole over the joined shots.
- An article's list has at most 30 shots, of at most 30 seconds each.

**Renaming a `source` needs a translation.** Lists are saved and can be rendered weeks
later. A renamed value makes every saved list unreadable, so its video can never
render. Add the old name to `_DEPRECATED_SOURCES` in the schema. In June 2026 `sdxl`
was renamed without this, and one task was retried about 31 times before anyone
noticed.

## The kinds of shot

| `source`         | What the viewer sees                                                                          |
| ---------------- | --------------------------------------------------------------------------------------------- |
| `image_gen`      | A generated picture, held still                                                               |
| `image_kenburns` | A generated picture with a slow camera move                                                   |
| `keyframes`      | Two generated pictures of one moment, before and after                                        |
| `generative`     | A generated picture brought to life by a video model (a "hero" shot). `wan21` is its old name |
| `pexels`         | Stock video, or a stock photo if no video matches                                             |
| `presenter`      | The niche's presenter speaking the line; see [media personas](media-personas.md)              |
| `card`           | A graphic drawn by code, such as a number or a comparison                                     |
| `cli_demo`       | A recording of the real command line; see `poindexter media demos`                            |
| `holdover`       | The previous shot, continued                                                                  |

`video_generative_provider` picks the video model for hero shots (`wan21` by default, or
`comfyui`), and `video_hero_shots_max` limits how many a video may have (default 3).

The director follows a few fixed rules: cut when the narration moves to a new idea,
never use the same source more than twice in a row, and don't open or close on a hero
shot.

## Shorter clips and longer scenes

No clip loops. A video clip shorter than its scene plays once, and the rest of the scene is a slow centred
Ken Burns push on its final frame (`shot_list_renderer._scenes_for_plan`). That
frame is extracted fitted exactly as the compositor fits the clip (contain +
centred pad), so the handoff is pixel-identical. Scenes are joined with the
concat demuxer (hard cuts, no overlap; storyboard lists with a `scene_id` can dissolve
instead), so the split adds no time and the
narration stays in sync. Presenter clips keep holding their last frame.

### Stock footage is judged on fit to the video (2026-09-24)

Stock clips used to be scored by the same vision judge as AI renders, against
the shot's intent and **its own search words**. Footage that matched its
search words passed whatever it showed: on f555bedc, geth blockchain node logs
("computer code scrolling"), street bokeh ("abstract blurred lights") and a
mostly black glitch clip ("glitchy digital screen noise") all scored 92.

`shot_vision_qa._score_stock` (prompt `qa.video_stock_fit`) now judges stock
against what the viewer experiences:

- **Context:** the video's topic (the post title, else the task topic) and the
  words narrated while the clip is on screen. The narration comes from the
  caption cues over the shot's planned window, scaled onto the narration's
  length. The search words are shown only as how the clip was found.
- **Frames:** `video_shot_qa_stock_frames` (default 3), spread across the part
  of the clip that actually plays. The worst frame decides. A black or blank
  frame scores 0 without a model call.
- **Label over number:** the judge returns `fits` / `loose` / `off`. `loose` is
  capped at 45 and `off` at 20, so both land under the escalation threshold
  (60) and `_escalate_offtopic_stock` re-queries, then swaps in an on-style
  still. Calibrated on the four f555bedc clips: the labels were right 4/4
  (server racks under a sentence about clusters `fits`; glitch `off`; logs and
  bokeh `loose`), while the numbers were not ("loose" came back as 65).

AI renders keep `qa.video_shot_quality`. Those are the director's own
illustrations, and judging them against the narration would re-roll
deliberate metaphors for nothing.

### No slot replays the previous clip (2026-09-24)

A slot that resolves to the previous shot's clip used to replay that clip
as its own scene: a holdover, a Pexels miss, or a shot the QA finalize could
not rescue (`fallback_holdover`). The viewer saw the same image twice in a
row. On f555bedc the stock-fit judge correctly flagged three stock clips, but
their replacement stills died on image-gen `503 CUDA out of memory`, and the
finalize held each slot over with the previous shot: three 11 s repeats.

- `_scenes_for_plan` now folds any slot whose clip equals the previous slot's
  into that scene (`_merge_repeated_slots`). It becomes one longer continuous
  shot with the same total time, and a video that runs short of the longer
  scene continues on its final frame.
- Escalation stills get the card first, before EVERY still
  (`_ready_card_for_escalation`: ComfyUI soft `/free`, Ollama evict, idle
  chatterbox / RIFE, then image-gen `/health`), and a failed render is retried
  once after clearing again. Once per pass is not enough: each shot's re-query
  (rung 1) and subject call load the 31B director model onto the render GPU,
  and on 2026-09-24 that ~25 GB OOM'd the next shot's still on a card cleared
  for the previous one. All of these levers are soft, so a card that is short
  because of someone else's model cannot queue a restart storm. speaches is not
  among them: its unload API deadlocks it (see `video-render-vram-gate.md`), and
  its idle Whisper leaves on its own 60 s timer.
- An escalation still draws a wordless subject. The director model writes a
  visual metaphor for the shot's intent (`video.escalation_image_subject`), and
  `_clean_image_subject` discards one that names something an image model
  draws writing on (screens, code, charts, documents…); the fallback is the
  intent alone. The failed stock query is never in the prompt: its camera nouns
  are what drew the text. On 2026-09-24 "diverging lines graph screen" and
  "computer code scrolling on monitor" put 26-235 legible characters in every
  attempt, image-gen's OCR gate rejected all of them, and both shots shipped as
  the previous shot running on for ~20 s.

### A failed still is drawn again, and its stand-in is checked (2026-12-22)

When an AI still fails to render, the fallback pass (`_backfill_pass`) used to
fetch stock footage straight away, searching Pexels with words cut from the
illustration prompt, and ship the clip unscored (`qa_score` NULL,
`qa_outcome='substitute'`). Every other stock clip in a render is scored
against its shot.

On 2026-12-20 and 12-21 every AI shot of four news Shorts failed because
image-gen could not load: Stable Audio held 11 GB of the card (fixed at its
source by stack#4765). 14 of 16 of those shots shipped as stock. The operator
rejected three of the four Shorts for "a random shot of a human doing a
backflip", "a random shot of traffic" and "a lock on a bridge". A director
prompt for "a shipping crate with a glowing holographic lock" becomes a
literal lock in a stock library.

The ladder for a failed AI still is now:

1. **Draw it again** (`_redraw_failed_still`). The card is freed and image-gen
   is waited for, the same step the escalation and repair stills take, then
   the shot renders once more (`video_failed_still_redraw_attempts`, default
   1; 0 turns it off). A hero is redrawn as its still, without the animation.
   The new picture is scored in place, and its audit row reads
   `rung='retried'`.
2. **Stock footage the vision check accepts** (`_substitute_is_on_topic`). The
   stand-in is scored like any stock clip. Under `video_shot_qa_threshold` it
   is not used, and a `shot_substitute_rejected` finding records the score and
   the judge's reason. A clip that cannot be scored is kept.
3. **The brand card.**

Read the ladder's health from the audit rows, not from one render:

```sql
SELECT date_trunc('week', "timestamp")::date AS week,
       details->>'rung' AS rung, count(*)
  FROM audit_log
 WHERE event_type = 'video_shot_rendered'
 GROUP BY 1, 2 ORDER BY 1, 2;
```

`substitute` ran at 3 to 8 percent of shots from September to October 2026 and
at 24 percent in the week of 12-21. A week where `retried` is common means
image-gen is losing the card at the start of the still phase, and the cause is
upstream of this ladder.

### Cards, overlays and cuts on the voice (2026-12-22)

A news Short's best material is its numbers, and an image model cannot set
type. Three renderer capabilities let a shot list put checked text on screen.
None of them changes a list that does not use them.

**A `card` shot is drawn by code.** `Shot.card` is a spec, `{kind, ...}`, and
`services/short_graphics.py` lays it out as HTML and captures it with the
chromium the worker already ships, the way thumbnails and charts are made.

| Card kind | Shows                                                                |
| --------- | -------------------------------------------------------------------- |
| `number`  | One figure, its label, a kicker and the source line                  |
| `compare` | Two or three quantities as bars on one scale                         |
| `catch`   | Up to two bars and three short facts                                 |
| `photo`   | A real picture, contained over a blurred copy of itself, with credit |

`clean_spec` is the one place a spec is checked. A field over its length limit
is refused, not cut: a clipped figure is a different claim. A card that cannot
be drawn fails its shot and the fallback ladder fills the slot. A `photo` card
whose picture cannot be had is drawn from the shot's `prompt` as an
illustrated still. Cards are not sent to the vision judge (audit rows read
`qa_outcome='code_drawn'`): it reads set type as garbled text in an AI image.
Cards of type hold still. A photo card keeps a slow push, straight into its
centre: a card is a laid-out page, and the usual drift toward a corner slid its
header out of the frame on the first full render.

**An overlay sits on the timeline, not in a shot.** `Shot.overlays` holds
transparent graphics (`tag`: a name line and headline, for the presenter;
`label`: one spec). They are drawn at the frame's size and passed to the
compositor as `CompositionRequest.overlays`, which lays them over the joined
picture in one ffmpeg pass before captions are burned. An overlay that names a
word (`on`) appears as that word is spoken; otherwise a tag or a `name` label
opens with its shot and the other labels are spaced across it. Text stays above
`short_graphics_safe_bottom_pct` of the frame, clear of the caption band.

**A list that carries its lines is cut on the voice.** A director plans on an
estimated timeline and the assembly stretches the plan to the narration in
proportion, which can land a card a second off its sentence. When every shot
has a `line`, `_align_shots_to_lines` finds each line's first words in the
caption track (a timed transcript of the finished narration) and re-times the
shots to those starts before anything else is timed against the plan,
presenter windows included. The shots then tile the window the fit targets, so
the fit moves nothing. A line the transcript heard differently takes its share
of the words; a result with a shot under 1.2 s is discarded and the plan kept.

A presenter shot is one clip of a fixed length (`presenter_window_budget_s`,
about 4.7 s). The renderer's usual rule gives a longer line's overflow to the
shot after, which suits b-roll. In a list cut on its lines the shot after is a
card made for the next sentence, so `format_shots.cap_windows` has the shot
_before_ hold instead: the presenter comes in late, on the words then being
spoken, and every card still lands on its own line. On the first full render
a 5.2 s line put the next card up 0.6 s early, over the end of her sentence.

**A card of type stays up into the next line.** A line is over the moment the
voice finishes it, and a slow reader loses the card mid-sentence. So the cut
after a locked-off card comes `short_graphics_card_linger_seconds` (1.0) late
and the next line starts under it (`format_shots.linger_windows`). The time
comes out of the shot after, which keeps at least
`short_graphics_card_linger_min_next_seconds` (2.5). A card never lingers into
another card of type, since that one would only be moved along, not shown for
longer. The linger is applied before the presenter cap, so a presenter who
follows a card usually fits one clip without the cap moving anything.

Look and timing are `short_graphics_*` settings. The faces must be installed in
the image that renders: the worker ships JetBrains Mono and Liberation only.

### A near-fit clip fills the frame (2026-12-24)

The video models draw at 832x480 or 480x832. That is 26:15, not 16:9, so the
compositor's contain-and-pad fit left a 24 px black bar on two sides of every
generated clip: left and right on a long video, top and bottom on a Short. The
first automatic daily news Short is where it was noticed; earlier ones have it.

`ffmpeg_local.build_fit_filter` now fills the frame when that costs at most
`video_clip_fill_max_trim_pct` (5) percent of the clip's width or height, cut
evenly from both edges. The model plates need 2.5. Any other shape is still
contained and padded, since cropping a landscape clip to a tall frame would
lose most of the picture. 0 always pads. ffmpeg makes the choice per input.

The still that continues a short clip (`_last_frame_still`) goes through the
same filter with the same setting. If the two fits differed, the picture would
jump at the cut. Stills with a Ken Burns move already filled the frame.

### Hero clips are judged on the frame the viewer sees longest (2026-09-25)

A hero clip is ~5 s against a scene of ~11 s, and `_scenes_for_plan` continues
it on its final frame for the rest of the scene. Shot QA judged one frame ~1 s
in (`_extract_video_frame`), so the frame on screen longest was never seen. On
the f555bedc re-renders, one hero panned until its cloud sat cut off at the
bottom of an almost empty navy frame (held ~4 s), and another grew a large
pseudo-text banner mid-animation (held ~6 s). Both had passed at 92. The
banner came from the video model: its init still had passed image-gen's OCR
gate.

`shot_vision_qa.score_shot_frame` now judges a hero clip (`generative`,
`wan21`) twice, at 1 s and on its final frame (the frame `_last_frame_still`
holds), and the worse frame wins, the same rule as the full-frame and crop
views of one frame. Two mechanisms feed the verdict, because the judge's
number misses both failures:

- **A text label, capped.** `qa.video_shot_quality` asks for
  `text: none | readable | garbled` about LARGE lettering (a headline, banner,
  sign or caption). Small marks on screens, panels, devices and objects are
  scenery. `garbled` on the full frame caps the score at
  `video_shot_qa_garbled_text_cap` (45), under the repair threshold. The number
  alone did not do it: the banner scored 65 while the judge's own reason said
  "garbled text". Only the full frame's label counts. The 2x crop turns a row
  of small marks on the subject into what the judge then calls large lettering
  (a cube in f555bedc hero 10: `none` at full frame, `garbled` cropped, on
  every run). The crop's score still counts as a view.
- **Detail collapse, no model call.** The judge scores an empty frame as a
  calm composition (the cloud frame: 87, 92). The final frame's edge density
  (central 80%, grayscale, `FIND_EDGES` at 640 px wide, 1 px filter border
  excluded) under `video_shot_qa_detail_collapse_ratio` (0.30) of the 1 s
  frame's scores `video_shot_qa_detail_collapse_score` (30). An opening under
  `video_shot_qa_detail_collapse_min_opening_edge` (1.0) has no detail to lose
  (a deliberately minimal shot), so the rule stays out of it.

The ratio was calibrated on 145 hero clips still on disk: the 30 ComfyUI
Wan 2.2 outputs from 2026-09-22 to 09-24 (every one labelled by eye from its
1 s and final frames) and 115 wan21 clips from August (the 14 under 0.63
labelled by eye).

| ending                                                   | ratio (final / 1 s) |
| -------------------------------------------------------- | ------------------- |
| ComfyUI, collapsed to a near-empty frame (3 of 30)       | 0.10, 0.10, 0.17    |
| ComfyUI, lowest acceptable ending (a clean single shape) | 0.39                |
| ComfyUI, the garbled banner (the text label's case)      | 0.48                |
| wan21, went black / grey / blown out / faded (5)         | 0.08 - 0.24         |
| wan21, lowest acceptable ending (a cube mid-dissolve)    | 0.38                |
| talking heads (51)                                       | 0.87 - 1.23         |

At 0.30 the rule flags no clean clip in either set: 0 of the 26 clean ComfyUI
clips, and all five wan21 clips it flags ended black, grey, blown out or
faded. No talking head comes near it. One miss is known: a wan21 clip whose
one object dissolved out of an already sparse frame (0.31). Smeared or
washed-out endings (wan21, 0.42 and up) are the judge's to catch, not this
rule's.

The judge side was calibrated on the 27 ComfyUI heroes whose shot could be
recovered (21 from the surviving shot lists, 6 from the judge's own prompts in
Langfuse). Each clip's 1 s and final frames were judged, full frame and crop,
twice, by the production judge (`qwen3-vl:30b-a3b-instruct`), and the
production decision was replayed per clip:

| per clip-run (two runs per clip)                                    | bad endings caught | clean clips flagged |
| ------------------------------------------------------------------- | ------------------ | ------------------- |
| old prompt judging the final frame too (no label, no collapse rule) | 3 of 8             | 0 of 2 controls     |
| this change                                                         | 8 of 8             | 0 of 45             |

The old prompt passed two of the three collapsed endings at 92 in both views,
and scored the banner 35 on one run and 65 on the other. The new label read
`garbled` on the banner's full frame both times and `none` on all 104 other
full hero frames. Clean hero frames scored 85-95. The 16 stills and the 15
presenter clips from the same renders all scored 92-95 with no `garbled`
label (a clock face read `readable`).

Presenters are not judged on their final frame. They cannot be re-rolled, so a
failing verdict could only swap the face and its lip-synced line for the
previous shot, which is worse than a short hold. `video_shot_qa_final_frame_enabled`
turns the whole final-frame pass off.

**The repair path this feeds had never run for a hero.** Over the 30 days to
2026-09-25, 125 generative shots were accepted and none was re-rolled, since
the judge scored nearly every one 92. Three defects were waiting for the first
re-roll:

- Every candidate rendered to the incumbent's file names (`shot_NN.png`,
  `shot_NN.mp4`, `shot_NN_pexels.mp4`), so a losing candidate overwrote the
  clip that beat it while keep-best kept the old score. Candidates now render
  into `work_dir/repairN` (the stock re-query into `requery`, escalation
  stills into `escalate`).
- The repair pass runs after the hero and presenter phases, the card state
  that OOM'd escalation stills. It now clears the card
  (`_ready_card_for_escalation`) before every image-gen-family candidate.
- The re-roll's ComfyUI render ran without the heartbeat callback.

A hero still below threshold after its re-rolls falls back to the still it was
animated from (`fallback_still`) when only its final frame failed and its
opening passed, not to the previous shot running on. This mirrors
`_animate_hero`'s own fallback for an i2v miss or dead motion.

### A collapse is re-rolled with the camera held (2026-09-25)

The first live re-roll of a collapsed hero asked for the same failure again.
The collapse rule sent f555bedc long shot 15 to `_repair_pass`, which rendered
the same `Shot` with a new still and a new seed but the same motion: "slow zoom
out from the screen to reveal the person's focused expression; glowing lines
connect the desk to the horizon". ComfyUI embeds each prompt's workflow in its
mp4, and it shows all five renders of the shot got exactly that text. All five
pulled the camera back:

| render (UTC)                 | plate   | ratio (final / 1 s) | ending                                      |
| ---------------------------- | ------- | ------------------- | ------------------------------------------- |
| hero_00012, 09-24 02:57      | 832x480 | 0.50                | the whole scene shrunk to mid-frame         |
| hero_00022, 09-24 16:11      | 704x400 | 0.71                | desk pushed left, a line out to a far cloud |
| hero_00027 (v4), 09-24 20:31 | 704x400 | 0.10                | empty navy frame, cloud cut off at bottom   |
| hero_00030 (v5), 09-24 23:06 | 704x400 | 0.52                | small desk bottom-left under a small cloud  |
| hero_00036 (re-roll), 09-25  | 704x400 | 0.21                | desk cut off at the bottom under a cloud    |

(Raw 16 fps ComfyUI clips, `shot_vision_qa._edge_density`.) Two of the three
ComfyUI collapses on disk had asked for a zoom out. The third (`hero_00004`,
0.10) had a push-in, but its still prompt shrank its own subject ("a massive
monolithic block of data shrinking rapidly into a small ... cube").

`ShotQAResult.detail_collapse` now marks a score that came from the collapse
rule rather than the judge. `_repair_pass` renders such a hero's candidate from
`shot.model_copy(update={"motion": video_hero_collapse_reroll_motion})`, a
slow, steady push-in that keeps the main subject centred and fully in frame to
the last frame. Only the candidate changes: `st.shot` keeps the director's
motion, keep-best decides as before, and candidates still render into
`work_dir/repairN`. A collapse on a candidate that lost keep-best also holds
the camera for the next round. Emptying the setting keeps the shot's own
motion on every re-roll.

The wording is positive, since a camera move the prompt names is one the model
is asked for. It asks for a push-in rather than a static camera because prod
renders at 20 steps / CFG 3.5, where the negative prompt is live, and Wan's
canonical negative lists 静态 and 静止 (static, still).

**Measured on the live stack**, as a paired replay: the init still the live
re-roll animated, its 704x400 plate, the production animate path (ComfyUI,
RIFE, motion check) under `gpu.lock("video")`, and one seed per pair. The
motion text is the only difference inside a pair. Pair 0 uses the re-roll's own
seed and reproduced it: ratio 0.199 post-RIFE against 0.21 raw, motion delta
26.37 against 26.31.

| seed                          | director's motion                   | held camera     |
| ----------------------------- | ----------------------------------- | --------------- |
| 2691865440545043204 (re-roll) | 0.199, collapse (30)                | 0.995, judge 92 |
| 1111111111                    | 0.691, judge 92 (still pulled back) | 0.980, judge 92 |
| 2222222222                    | 0.267, collapse (30)                | 1.090, judge 92 |

The director's motion pulled back on every seed. Two fell under the collapse
ratio, and the third shrank the scene to an island mid-frame that the rule
(0.69) and the judge (92) both passed. The held camera kept the whole scene
centred on every seed, with no garbled text, and stayed animated: the
renderer's own motion metric read 8.8-14.0, against the 2.0 dead-motion gate
and 22-29 for the pull-backs.

The real `_repair_pass` then re-rolled the collapsed clip once, end to end: a
fresh still, the provider's own seed, the plate the fit chose (832x480). The
workflow embedded in the output shows ComfyUI received the still prompt
followed by the held camera. The candidate ended on the full scene (ratio
1.00, judge 92, motion 6.6) and was kept over the incumbent's 30. The round
took 9 min under the lock: 2 min 42 s for the fresh still (image-gen cold after
the hero phase exited it), 6 min for the animation, and seconds for RIFE and
the judge. The incumbent's still had already passed at 92, so re-using it
would save the still's share.

### A collapse re-roll re-animates the vetted still (2026-09-25)

The held-camera re-roll above still rendered a new still before animating it,
and that still cost 2 min 42 s of the 9 min round. The incumbent's own still
had passed at 92. When the verdict being repaired is a detail collapse whose
opening frame passed, the still is sound: the frame emptied after it, usually
because the motion took the camera off the subject, and the re-roll has
already replaced the motion. So that re-roll animates the incumbent's still
again (`_reanimation_still`, `_reanimate_hero`) when all of these hold:

- the verdict is the collapse rule's (`ShotQAResult.detail_collapse`), not the
  judge's. A garbled or warped ending can be the still's own doing;
- the candidate holds the camera. With `video_hero_collapse_reroll_motion`
  emptied, a re-animation would re-run the render that collapsed with only the
  seed changed, so the re-roll renders a new still as before;
- `_hero_still_fallback` vouches for the still: a hero whose final frame
  decided the score, whose opening passed the threshold, with the still on
  disk.

The still is copied into the round's `work_dir/repairN` and animated there.
`_animate_hero` writes its clip beside its still, and beside the incumbent's
still sits the incumbent's clip, so animating the still in place would
overwrite the clip the candidate competes with (the #4028 bug). Keep-best is
unchanged: a losing candidate is discarded and the incumbent keeps its own
still for `fallback_still`. A winner that is still under the threshold falls
back to its copy, which is the same image.

No still renders, so the re-roll skips the image-gen half of
`_ready_card_for_escalation`: the wait for image-gen `/health`, and
image-gen's cold start with it. It keeps the soft levers (`_soft_clear_card`:
ComfyUI `/free`, Ollama evict, idle chatterbox and RIFE models). They run
before the animation because `_animate_hero`'s own clear opens with
image-gen's hard rung, and while ComfyUI still holds its last clip's pool that
rung reads an idle image-gen's `nothing_to_reclaim` as a squat. A clip
animated straight after another on 2026-09-25 did exactly that: 11.6 GB free,
and an image-gen restart queued for a server holding nothing. ComfyUI's own
ready-wait runs in its provider.

**The second round renders a new still.**
`video_hero_collapse_reroll_reanimate_max` (default 1) caps how many re-rolls
of one hero re-animate a vetted still. The held camera kept the frame on all 4
renders of the collapsed shot it was measured on (above), so when a held
re-animation loses anyway, the still is the suspect, its composition rather
than the seed. The next round draws a fresh still of the same prompt, the one
input the re-roll has not yet changed, and it still holds the camera. That
round is rare, and so are its extra minutes. If it loses too, the incumbent
ships the vetted still (`fallback_still`). A still prompt that moves its own
subject (hero_00004's shrinking monolith) collapses whichever still it gets;
neither path fixes that, and `fallback_still` is the floor either way. A cap
of 0 renders a new still on every re-roll.

A collapse is also remembered when a winning candidate replaces it. A held
re-roll can beat the collapse's 30 and still fall short, garbled at the end at
45 say. The next re-roll used to go back to the director's motion, the
pull-back that collapsed, because only a losing candidate's collapse was
recorded. It now keeps the camera held, as `_ShotState.collapse_seen` said it
did.

**Measured on the live stack** (2026-09-25 21:51–22:21 UTC), as a paired
before/after: the same collapsed incumbent (f555bedc long shot 15's
hero_00036, its still, its own collapse verdict) replayed through
`_repair_pass` end to end under `gpu.lock("video")`, once per package —
`old` (pre-this-PR: a fresh still every re-roll) and `new` (this PR) — with
production media work quiet first. Both re-rolls held the camera and both
candidates cleared the collapse (edge ratio 0.99 and 1.09 against the 0.30
rule, judge 92): the fix from the section above worked either way, so this
pair isolates only the still.

| package                 | round               | still render        | animate + RIFE | score  |
| ----------------------- | ------------------- | ------------------- | -------------- | ------ |
| old (fresh still)       | 610.7 s (10 m 11 s) | 152.5 s (2 m 33 s)  | 425.9 s        | 14.8 s |
| new (re-animated still) | 419.4 s (6 m 59 s)  | — (copy, no render) | 401.9 s        | 10.1 s |

191.3 s (3 m 11 s) faster — the whole eliminated still-render share, plus
the shorter card-clear (no `_wait_image_gen_ready`). `new`'s candidate still
is byte-identical to the vetted one (`_reanimate_hero`'s copy); `old`'s is a
different file, as its still render draws a fresh seed each time. Neither
incumbent file moved.

A second attempt at a warm-ComfyUI pair (`B2`/`A2`, 22:23–22:38 UTC) landed
in a window where production `classify_content_type`/`topic_ranking` work
and a separate session's director-prompt calls were both cycling through the
same GPU lock. Both packages' candidates hit `insufficient free VRAM for a
quality hero plate` — `new`'s fell back to Ken Burns on its re-animated
still (`hero_render_fallback`, info), `old`'s still render or animation
failed outright and the incumbent's own 30 stood. Both are the documented
fail-soft behavior, not a defect in either package, and neither touched the
incumbent's files — but the two rounds measured contention, not the
re-animation path, so they aren't in the table above.

### The director ends a hero's motion on its subject (2026-09-25)

The held camera above changes only a re-roll. A hero's first render follows the
director's motion, and nothing told the director where a move should end.
`skills/content/video-director/SKILL.md` never said the last frame is held, and
hard rule 7 still said a generative clip "loops when its shot is longer", which
stopped being true when `_scenes_for_plan` began holding every video scene's
final frame.

That frame is most of what a long-video hero shows. Heroes are planned at a
median 18 s (8-30 s across 78 heroes in the last 45 days of shot lists), so a
~5 s clip leaves its final frame on screen for about 13 of those 18 seconds.
Short heroes run a median 6 s. Across every stored shot list (long lists on
`posts`, short lists in `pipeline_versions`), 20 of 149 generative motions
asked the camera to zoom out or pull back: 7 of 40 long, 13 of 109 short.

The four templates that write or revise a motion (`video.director_v1`,
`video.director_short_v1`, `video.review_v1`, `video.review_short_v1`) now
carry one identical paragraph, HOW A HERO PLAYS:

- the clip runs about 5 seconds and plays once, and its last frame stays on
  screen for the rest of the shot, so it is the frame the viewer sees longest;
- the still in `"prompt"` is the clip's first frame, so everything the viewer
  should see goes into it;
- each motion ends on its subject, in frame and at least as large as in the
  first frame: a slow push-in, a pan, drift or orbit that keeps it in frame, or
  the subject's own motion under a gentle drift;
- the sentence names what fills the frame when the move ends.

The reviewers used to preserve every motion. They now keep one that ends on
its subject and rewrite one that ends anywhere else.

The wording follows three rules on purpose:

- **Positive only.** No template names a pull-back, and none frames a hero as
  a reveal. The worked example's hero was "the key reveal", and the long
  reviewer upgraded "a key reveal" beat to generative.
- **No quotable example motion.** The three `e.g.` motion quotes are gone. A
  model copies an example more readily than it follows a rule: the Short
  hook's one example sentence landed on 4 of 10 unrelated articles
  ([youtube-metadata](../operations/youtube-metadata.md)), and twenty example
  titles primed the habit they were meant to suppress
  ([title-variety](title-variety.md)). The one worked example now
  demonstrates the rule on its own subject.
- **Static text.** The director and reviewer call sites pass different
  variables. A placeholder one of them lacks raises `KeyError`, which both
  catch as "prompt render failed — skipping", so the stage would quietly stop.

The stale "keep duration_s ≤ 5 seconds; longer clips show seams" became the
fact it stood for: the clip covers about 5 seconds and its last frame the rest.
Prompt versions moved to `v1.5`, `short_v1.4`, `review_v1.1` and
`review_short_v1.1`, so a stored list says which rule produced it.

**Measured on two real posts (2026-09-25), both under real GPU contention**
(production traffic and a concurrent experiment were sharing the same
`gpu.lock`). Both runs went through the real `GenerateVideoShotListStage` —
same model (`ollama/gemma-4-31B-it-qat:latest`), same settings, same niche
policy (house style, presenter format) — with only `skills/content/video-director/SKILL.md`
swapped. Nothing persisted.

f555bedc ("Skip NCCL"): both arms were live regenerations.

| arm | long motions | long pull-backs            | short motions | short pull-backs                            |
| --- | ------------ | -------------------------- | ------------- | ------------------------------------------- |
| old | 2            | 0 (1 shrinks into a point) | 1             | 1 ("zoom out as the cable network expands") |
| new | 2            | 0                          | 1             | 0                                           |

243f3123 ("Beyond Arrival"): "old" is the shot list this post actually
SHIPPED WITH (`director_prompt_version=review_v1`, 2026-09-21) — a real
before, not a re-simulated one; "new" is a fresh live regeneration.

| arm           | long motions | long pull-backs                                   | short motions | short pull-backs |
| ------------- | ------------ | ------------------------------------------------- | ------------- | ---------------- |
| old (shipped) | 3            | 1 ("zoom out; the trophy fragments drift upward") | 2             | 0                |
| new (live)    | 2            | 0                                                 | 2             | 0                |

Combined: **old 2 of 8 pull back (0 name an ending); new 0 of 7 (6 of 7 name
an ending)** — e.g. "push-in toward the pupil as the reflected data
shifts... **ending on the center of the iris**", "orbit around the golden
cube **until it is centered and dominant in the frame**". Against the corpus
baseline above (20 of 149, 13.4%), two posts is not a large sample, but it
shows the fix changes real model output in the intended direction on real
posts — the corpus census is the "before" that matters at scale; these two
posts are "regenerate a shot list and count before vs after" done literally.
The classification (pull-back / ends-named) came from a small regex script run
against the stored motion strings, not a hand count.

`tests/unit/services/test_video_director_skill.py` pins the paragraph in all
four templates (identical, placeholder-free), and checks that no template says
a clip loops, names a pull-back or a reveal, or quotes an example motion. It
also checks that the worked example's hero moves toward its subject and names
an ending on it.

## What happens to rejected videos

A rejection saves its reason in `media_approvals.reject_reason`, and the Pipeline
board counts them. The director does not learn from them yet.
