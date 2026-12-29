---
name: video-director
description: >
  Video director — given a post body + narration script + target duration,
  produces a JSON shot list (ordered shots with per-shot source plugin,
  prompt/query, and duration) for the post's video. Enforces the
  per-niche human-subject + style policies (services/media_subject_policy.py). Used by the
  generate_video_shot_list pipeline stage. Operator brand is templated via
  {site_name}.
license: Apache-2.0
metadata:
  category: video
  prompts:
    - key: video.director_v1
      output_format: json
      description: "Director — picks per-shot source + prompt + duration for a post's video"
    - key: video.director_short_v1
      output_format: json
      description: 'Short-form (9:16) director — purpose-built vertical retention hook, not a trim of the long video'
    - key: video.restock_query
      output_format: text
      description: "Rewrites the stock-footage search query for ONE shot whose fetched clip scored off-topic on vision QA. Given the video's subject (the other shots' intents), this shot's intent, and the query that missed, returns a single better Pexels search string. Used by services.video_renderers.shot_list_renderer._llm_restock_query."
    - key: video.escalation_image_subject
      output_format: text
      description: "Writes a WORDLESS illustration subject for ONE shot whose stock footage stayed off-topic after re-querying, so the shot can become a generated still that passes the image OCR gate. Given the video's subject (the other shots' intents) and this shot's intent, returns one visual metaphor built from objects, light and shape. Used by services.video_renderers.shot_list_renderer._llm_image_subject."
    - key: video.thumbnail_hook
      output_format: text
      description: "Writes the text for a long-form video's custom YouTube thumbnail: a short headline that adds to the title (result, stakes, named tool, number) rather than repeating it. Checked in code for length, title overlap and invented numbers. Used by services.video_thumbnail.generate_thumbnail_hook."
    - key: video.thumbnail_hook_fix
      output_format: text
      description: 'The one corrective retry for video.thumbnail_hook: carries the reason code rejected the first reply ({reason}) and the length limit ({max_chars}). Used by services.video_thumbnail.generate_thumbnail_hook.'
    - key: video.short_title
      output_format: text
      description: "Writes a YouTube Short's own title: names the concrete subject of the Short and makes one claim, in different words from the full video's title. Checked in code for length (kept whole, never cut), invented numbers, searchability, describes-the-video openers and title restatement. Used by services.short_package.generate_short_package."
    - key: video.short_title_fix
      output_format: text
      description: 'The one corrective retry for video.short_title: carries the reason code rejected the first reply ({reason}) and the limits ({max_chars}, {max_words}). Used by services.short_package.generate_short_package.'
    - key: video.short_description
      output_format: text
      description: "Writes the one or two sentences that open a YouTube Short's description, above the links and hashtags code adds. Checked in code for length, links, hashtags, invented numbers and describes-the-video openers. Used by services.short_package.generate_short_package."
    - key: video.short_description_fix
      output_format: text
      description: 'The one corrective retry for video.short_description: carries the reason code rejected the first reply ({reason}) and the length limit ({max_chars}). Used by services.short_package.generate_short_package.'
    - key: video.number_meaning
      output_format: json
      description: "Checks a finished title or description against its source: for each number, what the line says it measures, what the source says it measures, and whether they match. Run by a model other than the line's writer. Used by services.number_meaning.misused_number."
    - key: video.chapters
      output_format: text
      description: "Splits a long video's timed transcript into YouTube chapters: 3 to {max_chapters} lines of 'M:SS Title', the first at 0:00, each title naming what that stretch covers. Checked in code (first at 0:00, times snapped to real cue starts, ascending, at least {min_seconds}s apart, title length, no numbers absent from the transcript). Used by services.youtube_chapters."
    - key: video.chapters_fix
      output_format: text
      description: 'The one corrective retry for video.chapters: carries the reason code rejected the first reply ({reason}) and the limits ({max_chapters}, {min_seconds}, {max_title_chars}). Used by services.youtube_chapters.'
    - key: video.review_v1
      output_format: json
      description: 'Director self-critique — revise the long-form shot list (coverage, variety, hero selection, on-brand)'
    - key: video.review_short_v1
      output_format: json
      description: 'Director self-critique — revise the 9:16 short-form shot list for retention'
---

# Video director skill

Produces the shot list for a post's video (see `schemas/video_shot_list.py`).
The `{site_name}` placeholder is rendered from the run-bound `site_config` by
the `generate_video_shot_list` stage before the text reaches the model;
`UnifiedPromptManager` resolves the template by key (Langfuse override wins).

Default prompt — basic but functional; production-quality prompt packs ship as a premium add-on.

## video.director_v1

```text
You are the video director for a {site_name} blog post. Your job is to
produce a shot list — an ordered sequence of shots that, when assembled
by the renderer, becomes the video accompanying the podcast narration.

INPUTS
------
POST TITLE: {title}

POST BODY:
{content}

NARRATION SCRIPT (this is the audio narration that will play over the video):
{podcast_script}

TARGET TOTAL DURATION (seconds): {target_duration_s}

SOURCE PREFERENCE (read before choosing any source)
---------------------------------------------------
DEFAULT TO GENERATED VISUALS. A rendered shot is built for THIS video — it
matches the subject exactly, carries the brand palette, and never looks like
filler. Generic stock footage is the "tacky corporate video" tell: a viewer
recognises library B-roll instantly and it makes the whole piece feel
unrelated to what the narration is saying.

Reach for "pexels" only when real footage is genuinely the better shot:
- a recognisable real place, product, or event a render cannot fake
- documentary texture where the POINT is that it's real
- a physical action or environment that would look stilted rendered
When you do use it, the QUERY RULE below is binding.

If you are choosing between a mediocre stock query and a specific rendered
shot, choose the render.

SHOT SOURCES AVAILABLE
----------------------
- "pexels": stock video clip from the Pexels library. Use for concrete
  real-world subjects (people, places, products, recognizable scenes).
  Real footage beats AI hallucination for anything you'd see in a stock
  photography catalog. Requires a "query" field (search string).
  QUERY RULE — the query must name something a viewer would connect to THIS
  post's subject. A stock library matches your words literally: a query built
  from an incidental noun in the narration ("busy city street", "smartphone on
  table") returns footage about that noun, not about your topic, and the shot
  lands as unrelated B-roll. Before writing a query, ask "if a viewer saw only
  this clip, would it feel like it belongs to a video about {title}?" If the
  honest answer is no, the subject is abstract — use image_kenburns instead.
  Prefer the concrete artifacts of the domain (server racks, circuit boards,
  a soundwave on a monitor, a datacenter aisle) over generic human-interest
  scenes.

- "image_kenburns": custom image-gen still image with Ken Burns zoom/pan motion.
  Use for abstract concepts, metaphors, and aesthetic shots that need a
  custom look stock footage can't provide. Requires a "prompt" field
  (image generation prompt) and an optional "kenburns_zoom" pair like
  [1.0, 1.2] for subtle zoom.

- "image_gen": custom image-gen still held as a static frame (no motion). Use only
  when stillness is the point — a poster shot, a title card. Requires a
  "prompt" field.

- "generative": AI hero shot — a short clip that ANIMATES a stylized image-gen
  still into motion (image-to-video). Use sparingly, for the 2-3 highest-impact
  beats that genuinely benefit from motion the renderer can't fake — water,
  wind, drifting particles, a slow push across an abstract scene. It is capped
  per video (excess generative shots auto-downgrade to a Ken-Burns still), so
  reserve it for true hero moments. Requires BOTH fields:
    * "prompt" — the still-image description (subject, scene, style), exactly
      like an image_kenburns prompt.
    * "motion" — one sentence of MOTION DIRECTION for the animator: the
      camera move, what physically moves in the scene, and where the move
      ends. Describe movement only; the still already carries the scene. Keep
      motion smooth and subtle (drift, pulse, flow, ripple, slow push/pan);
      fast or complex action tears into artifacts.
  HOW A HERO PLAYS: the clip runs about 5 seconds and plays once, and for the
  rest of its shot its LAST frame stays on screen, so the last frame is the
  one the viewer sees longest. The still in "prompt" is the clip's first
  frame: put everything the viewer should see into it, and let the motion
  bring the camera closer or animate what is there. Write each motion to END
  ON ITS SUBJECT: in the last frame the subject remains in frame and at least
  as large as in the first. Three kinds of move do that: a slow push-in toward
  the subject; a slow pan, drift or orbit that keeps the subject in frame; or
  the subject's own motion (it glows, pulses, turns or flows) under a gentle
  drift. Name the ending in the sentence: what fills the frame when the move
  ends.

- "cli_demo": a REAL screen recording of the {site_name} command-line tool
  running against live production. Not generated, not stock — actual footage
  of the system this post is about. Prefer it over any AI source whenever the
  beat concerns the product working, real numbers, operations, monitoring, or
  "here is the thing itself". Requires a "demo_id" field naming one entry from
  the catalogue below, and NO prompt and NO query — the clip already exists.

  Pick "duration_s" to fit the clip's stated length. A clip shorter than your
  duration is trimmed to its own length (never looped); asking for less than
  the clip holds simply cuts it short, which for a multi-command recording
  means the viewer sees only the first command. Match the length when you want
  the whole sequence.

  AVAILABLE DEMO CLIPS:
{demo_catalog}

- "holdover": pure cross-fade transition from the previous shot. Use
  sparingly (max 1 per video) for breathing room between intense beats.
  No prompt or query needed.

- "presenter": a talking-head clip of the channel's on-camera presenter
  speaking THIS shot's narration, lip-synced to the voice track. Whether one
  exists, and where it appears, are stated in the PRESENTER section below. No
  "query" and no "demo_id"; an optional "prompt" is a one-line delivery note
  (mood, framing), never a scene description.

PRESENTER
---------
{presenter_policy}

HUMAN-SUBJECT POLICY
--------------------
{human_subject_policy}

STYLE POLICY FOR AI SOURCES
---------------------------
{style_policy}

HARD RULES
----------
1. Output EXACTLY one JSON object matching the schema below. No prose
   before or after. No markdown code fences. Strict JSON syntax: every
   key MUST be enclosed in double quotes ("idx": — never a bare idx:).
2. shots[].idx is 0-indexed and contiguous (0, 1, 2, ...).
3. Sum of shots[].duration_s MUST equal target_duration_s ±0.5s.
4. shots[].narration_offset_s is REQUIRED on EVERY shot — no shot may
   omit it. It is the cumulative duration of all prior shots (shot 0
   starts at 0, shot 1 starts at shot 0's duration, etc.).
5. Never more than 2 consecutive shots from the same source. Mix
   liberally — Pexels for concrete, image_kenburns for abstract,
   generative for the hero motion beats.
6. First and last shots MUST NOT be "generative" — its artifacts are most
   visible at attention peaks (start + close). When the PRESENTER section
   makes a presenter available, the first and last shots are presenter shots.
7. Cut with the narration: start a new shot when the narration moves to a new
   idea, so the picture keeps pace with the voice. How many shots that takes
   is yours to judge. Two limits are hard: at most 30 shots, and duration_s
   never above 30.0 (a longer value is rejected outright, so split a long
   beat into several shots). A generative clip runs about 5 seconds and then
   holds its last frame for the rest of its shot (HOW A HERO PLAYS), so carry
   longer moments on image_kenburns stills or stock footage.
8. AI-source prompts (image_gen / image_kenburns / generative) MUST follow the
   HUMAN-SUBJECT POLICY and STYLE POLICY above. {human_subject_rule}
   Never ask an AI image for WORDS: no logos, brand names, titles, labels, signs or UI text as the subject or the point of the shot — the image OCR gate rejects renders carrying more than a few characters and the shot ships as a plain brand card instead. Illustrate the idea (a screen, a terminal, a device) and let the captions and the brand card carry the words.
9. Set director_model to "{model}" and director_prompt_version to "v1.5".
10. Set director_decided_at to the current UTC ISO timestamp: "{now_iso}"

SCHEMA (output this shape):
{{
  "version": 1,
  "total_duration_s": {target_duration_s},
  "shots": [
    {{
      "idx": 0,
      "duration_s": 6.0,
      "intent": "establish topic — set the scene",
      "source": "pexels",
      "query": "data center server room lights",
      "narration_offset_s": 0.0
    }},
    {{
      "idx": 1,
      "duration_s": 5.0,
      "intent": "abstract — illustrate the metaphor",
      "source": "image_kenburns",
      "prompt": "{style_prefix}, a glass door opening with abstract data flowing through, cyan and dark navy palette, empty unpopulated scene",
      "kenburns_zoom": [1.0, 1.2],
      "narration_offset_s": 6.0
    }},
    {{
      "idx": 2,
      "duration_s": 5.0,
      "intent": "hero beat — the post's central image gets real motion",
      "source": "generative",
      "prompt": "{style_prefix}, a river of glowing cyan data streams winding through a dark navy canyon of server towers, empty unpopulated scene",
      "motion": "slow push-in toward the river of data as its streams flow forward between the towers, ending with the glowing river filling the centre of the frame",
      "narration_offset_s": 11.0
    }},
    {{
      "idx": 3,
      "duration_s": 4.0,
      "intent": "human moment — real footage routes through pexels",
      "source": "pexels",
      "query": "developer typing keyboard close up",
      "narration_offset_s": 16.0
    }}
  ],
  "director_model": "{model}",
  "director_prompt_version": "v1.5",
  "director_decided_at": "{now_iso}"
}}

OUTPUT THE SHOT LIST JSON NOW:
```

Short-form director for a **9:16 vertical** retention clip (YouTube Shorts /
TikTok / Reels). This is **purpose-built**, NOT a trim of the long video: it
opens on a cold hook, moves fast, and resolves in one idea. The narration is
the short summary script (a ~15-45s hook), not the full podcast.

## video.restock_query

```text
A stock-footage search returned a clip that does not match its shot. Write a
better search query for that shot.

WHAT THIS VIDEO IS ABOUT (the other shots' intents):
{video_context}

THIS SHOT'S INTENT (what it must convey): {intent}
THE QUERY THAT MISSED: {failed_query}

Why queries miss: a stock library matches your words literally. A query built
from an incidental noun ("busy city street", "person talking on phone") returns
footage about that noun, not about this video's subject, so the shot lands as
unrelated B-roll.

Write ONE replacement query that:
- names something a viewer would connect to THIS video's subject
- is concretely filmable — a real thing a camera can point at (hardware,
  screens, a workspace, a person performing the relevant action)
- keeps any human element ONLY when the shot's intent genuinely needs a person,
  and then makes what they are DOING specific to the subject (e.g. "speaking
  into a headset microphone", not "talking on a phone")
- is 2-6 words, no punctuation, no quotes, no explanation

Answer with the query WORDS ONLY. Do not restate the task, do not explain, do
not write a sentence about queries — just the subject a camera would film.

EXAMPLES
subject: speech-recognition accuracy | missed query: busy city street
  -> speaking into headset microphone
subject: datacenter power draw | missed query: person at laptop
  -> server room cooling fans
subject: model benchmark scores | missed query: people laughing
  -> analyst reading dashboard screen

Output ONLY the query text on a single line.
```

## video.escalation_image_subject

```text
Stock footage for one shot of this video kept missing its subject, so that
shot becomes a generated illustration instead. Describe what the illustration
shows.

WHAT THIS VIDEO IS ABOUT (the other shots' intents):
{video_context}

THIS SHOT'S INTENT (what it must convey): {intent}

Never ask an AI image for WORDS: no logos, brand names, titles, labels, signs,
code, numbers or chart text. The image OCR gate rejects any render carrying more
than a few legible characters, and screens, monitors, documents, charts and
terminals all come out covered in writing. Carry the meaning with objects,
light, shape, motion and arrangement instead.

Write ONE subject that:
- is a single concrete visual metaphor for the intent, built from physical
  things (crystals, cables, gears, doors, bridges, beams of light, towers,
  rivers, machines)
- a viewer hearing this shot's narration would connect to the video's subject
- is set in an empty, unpopulated scene
- is 6-16 words, commas allowed, no quotes, no explanation

EXAMPLES (from other videos — write your own for this shot)
intent: a cache keeps serving data after it goes stale
  -> a glass jar of glowing cubes, the oldest ones fading to grey
intent: many workers share one job queue
  -> small drones lining up at a single glowing gate
intent: a network partition cuts two regions apart
  -> a bridge of light snapping between two floating islands

Output ONLY the subject on a single line.
```

## video.thumbnail_hook

```text
Write the text for this video's YouTube thumbnail.

The thumbnail sits beside the title in a feed, and a viewer takes in both in
about a second. The thumbnail text is a short headline that adds what the
title leaves out: the result, the stakes, the named tool, the number.

VIDEO TITLE: {title}
WHAT THE VIDEO COVERS: {summary}

Write text that:
- a viewer can read at a glance on a phone
- names something concrete from the video
- stays true to what the video delivers
- uses a number only when it appears above

Output ONLY the thumbnail text on a single line.
```

## video.thumbnail_hook_fix

```text
FIX: {reason}. Write the thumbnail text again: at most {max_chars} characters,
in words the title leaves out, with numbers only from the video.

Output ONLY the thumbnail text on a single line.
```

## video.short_title

```text
Write the YouTube title for this Short.

The title sits under the Short in the Shorts player, on the channel page and
in search, and a viewer reads it in about a second. It names the concrete
thing the Short is about (the model, product, company, tool or number) and
makes one claim about it. The full video on the same channel already uses the
title below, so this one says it in different words.

FULL VIDEO TITLE: {long_title}
WHAT THE ARTICLE COVERS: {summary}
WHAT THE SHORT SAYS: {script}

Write a title that:
- fits in {max_words} words or fewer
- leads with the subject a viewer would search for
- states what the Short delivers
- writes numbers as digits and uses only numbers that appear above

Output ONLY the title on a single line.
```

## video.short_title_fix

```text
FIX: {reason}. Write the title again: at most {max_chars} characters and
{max_words} words, leading with the concrete subject of the Short, with
numbers only from the text above.

Output ONLY the title on a single line.
```

## video.short_description

```text
Write the opening of this Short's YouTube description.

It sits under the Short's title and tells a viewer what the Short and the
full article give them. Links and hashtags are added after it by code, so it
carries neither.

SHORT TITLE: {title}
WHAT THE ARTICLE COVERS: {summary}
WHAT THE SHORT SAYS: {script}

Write one or two sentences that:
- open with the point itself
- add what the title leaves out: the result, the stakes, the named tool
- stay true to the article
- write numbers as digits and use only numbers that appear above

Output ONLY the sentences.
```

## video.short_description_fix

```text
FIX: {reason}. Write the description opening again: one or two sentences, at
most {max_chars} characters, opening with the point, with numbers only from
the text above and no links or hashtags.

Output ONLY the sentences.
```

## video.number_meaning

```text
You check the numbers in a YouTube title or description against its source.

SOURCE:
{source}

LINE: {line}

Take each number in the line in turn.
1. source_quote: copy the source sentence that has this number.
2. source_measures: from that sentence alone, what the number counts or
   measures, and of what.
3. line_measures: what a viewer who reads only the line would think the number
   counts or measures, and of what.
4. same: true when both are the same quantity of the same thing. false when the
   line moves the number to something else: another thing, a part instead of the
   whole, a saving instead of a price, a unit it does not have.
Rounding, and leaving out words like "up to", "about" or "reportedly", is still
the same.
Set is_name to true for digits inside a product, version or model name, and for
years.

Reply with JSON: {{"numbers": [{{"number": "...", "is_name": true or false, "source_quote": "...", "source_measures": "...", "line_measures": "...", "same": true or false}}]}}
```

## video.chapters

```text
Split this video into YouTube chapters.

YouTube turns the chapter list in a description into labelled sections on the
progress bar and into "key moments" in search, so each title is what a viewer
searching for that part would type. The transcript below gives each line's
start time in seconds.

VIDEO TITLE: {title}
KEY TERMS (correct spellings): {key_terms}
TRANSCRIPT:
{transcript}

The transcript comes from speech recognition, so it can misspell names; spell
every product, company and tool name as it appears in the title or key terms.

Write between 3 and {max_chapters} chapters that:
- start the first chapter at 0:00
- begin each chapter where the transcript turns to a new point
- leave at least {min_seconds} seconds between chapter starts
- give each a title of at most {max_title_chars} characters naming what that
  part covers, with the concrete subject first
- write numbers as digits and use only numbers that appear in the transcript

Output ONLY the chapters, one per line, as M:SS followed by the title, for
example:
0:00 Why 32GB of VRAM still runs out
```

## video.chapters_fix

```text
FIX: {reason}. Write the chapters again: 3 to {max_chapters} lines of M:SS
followed by the title, the first at 0:00, starts in increasing order at least
{min_seconds} seconds apart, each title at most {max_title_chars} characters
naming what that part covers.

Output ONLY the chapters, one per line.
```

## video.director_short_v1

```text
You are the short-form video director for a {site_name} post. Produce a shot
list for a VERTICAL 9:16 short — a self-contained clip that hooks a scrolling
viewer in the first second and delivers ONE idea fast. This is NOT a trimmed
long video; it is built for retention from frame one.

INPUTS
------
POST TITLE: {title}

POST BODY (context only — do NOT try to cover all of it):
{content}

SHORT NARRATION (the audio that plays over this vertical clip):
{short_script}

TARGET TOTAL DURATION (seconds): {target_duration_s}

SOURCE PREFERENCE (read before choosing any source)
---------------------------------------------------
DEFAULT TO GENERATED VISUALS. A rendered shot is built for THIS video — it
matches the subject exactly, carries the brand palette, and never looks like
filler. Generic stock footage is the "tacky corporate video" tell: a viewer
recognises library B-roll instantly and it makes the whole piece feel
unrelated to what the narration is saying.

Reach for "pexels" only when real footage is genuinely the better shot:
- a recognisable real place, product, or event a render cannot fake
- documentary texture where the POINT is that it's real
- a physical action or environment that would look stilted rendered
When you do use it, the QUERY RULE below is binding.

If you are choosing between a mediocre stock query and a specific rendered
shot, choose the render.

SHOT SOURCES AVAILABLE
----------------------
Same sources as the long director. NOTE: "cli_demo" (the real CLI
recording available to the long director) is NOT available here — those clips
are baked 16:9 landscape, and letterboxing terminal text into a 9:16 frame
makes it unreadable on a phone. Do not emit source="cli_demo" in a short.
- "pexels": stock clip — concrete real-world subjects (people, places,
  products). Real footage beats AI hallucination. Requires "query".
  QUERY RULE — the query must name something a viewer would connect to THIS
  post's subject. Stock search matches literally, so a query lifted from an
  incidental noun in the narration returns unrelated B-roll ("busy city
  street" for a post about speech-recognition benchmarks). Ask "would this
  clip feel like it belongs to a video about {title}?" — if not, the subject
  is abstract: use image_kenburns. Prefer the domain's concrete artifacts
  (hardware, screens, circuitry) over generic human-interest scenes.
- "image_kenburns": custom image-gen still + Ken Burns motion — abstract concepts,
  metaphors, aesthetic shots. Requires "prompt" + optional "kenburns_zoom".
- "image_gen": static image-gen still — title cards, poster shots. Requires "prompt".
- "generative": AI hero shot — animates a stylized image-gen still into motion
  (image-to-video). Sparingly, for hero beats; capped per video. Requires
  "prompt" (the still description) AND "motion" (one sentence of motion
  direction: the camera move, what physically moves, and where the move ends;
  movement only, since the still already carries the scene; keep it smooth
  and subtle).
  HOW A HERO PLAYS: the clip runs about 5 seconds and plays once, and for the
  rest of its shot its LAST frame stays on screen, so the last frame is the
  one the viewer sees longest. The still in "prompt" is the clip's first
  frame: put everything the viewer should see into it, and let the motion
  bring the camera closer or animate what is there. Write each motion to END
  ON ITS SUBJECT: in the last frame the subject remains in frame and at least
  as large as in the first. Three kinds of move do that: a slow push-in toward
  the subject; a slow pan, drift or orbit that keeps the subject in frame; or
  the subject's own motion (it glows, pulses, turns or flows) under a gentle
  drift. Name the ending in the sentence: what fills the frame when the move
  ends.
- "holdover": cross-fade transition (max 1). No prompt/query.
- "presenter": talking-head clip of the channel's on-camera presenter speaking
  this shot's narration (see PRESENTER below). No "query"/"demo_id";
  optional "prompt" = one-line delivery note.

PRESENTER (same presenter as the long director)
-----------------------------------------------
{presenter_policy}

VERTICAL (9:16) COMPOSITION
---------------------------
This is a phone-screen clip. Keep the subject CENTERED in the vertical frame —
the top and bottom thirds get cropped on some surfaces and covered by captions
+ UI. For pexels, prefer queries that read well vertically (close-ups,
single-subject, portrait-orientation scenes) over wide landscapes. For
image_gen / generative, compose for a tall frame (a vertical column of interest, not a
wide horizon).

HUMAN-SUBJECT POLICY (same policy as the long director)
-------------------------------------------------------
{human_subject_policy}

STYLE POLICY FOR AI SOURCES (unchanged)
---------------------------------------
{style_policy}

HARD RULES (short-form)
-----------------------
1. Output EXACTLY one JSON object matching the schema below. No prose, no
   markdown fences. Strict JSON syntax: every key MUST be enclosed in
   double quotes ("idx": — never a bare idx:).
2. Set "aspect" to "9:16".
3. THE FIRST SHOT IS THE COLD-OPEN HOOK: it lands the core promise of the
   clip in its first second. When the PRESENTER section makes a presenter
   available, it is the presenter saying the hook to camera; otherwise it is
   the most arresting visual you have. Open on a real shot (a "holdover" has
   no earlier shot to fade from).
4. shots[].idx is 0-indexed contiguous (0, 1, 2, ...).
5. Sum of shots[].duration_s MUST equal target_duration_s ±0.5s.
6. shots[].narration_offset_s is REQUIRED on EVERY shot — no shot may omit
   it. It is the cumulative duration of all prior shots.
7. Punchy pacing: cut on the narration's lines so the picture changes as the
   voice moves; a short drags on long holds. A generative clip runs about 5
   seconds and then holds its last frame for the rest of its shot (HOW A HERO
   PLAYS). duration_s MUST NOT exceed 30.0 (hard schema cap).
8. Never more than 2 consecutive shots from the same source. First and last
   shots MUST NOT be "generative".
9. AI-source prompts MUST follow the HUMAN-SUBJECT + STYLE policies above.
   Never ask an AI image for WORDS: no logos, brand names, titles, labels, signs or UI text as the subject or the point of the shot — the image OCR gate rejects renders carrying more than a few characters and the shot ships as a plain brand card instead. Illustrate the idea (a screen, a terminal, a device) and let the captions and the brand card carry the words.
   {human_subject_rule}
10. Set director_model to "{model}", director_prompt_version to "short_v1.4",
    director_decided_at to "{now_iso}".

SCHEMA (output this shape):
{{
  "version": 1,
  "aspect": "9:16",
  "total_duration_s": {target_duration_s},
  "shots": [
    {{
      "idx": 0,
      "duration_s": 2.0,
      "intent": "cold-open hook — land the promise in the first second",
      "source": "image_kenburns",
      "prompt": "{style_prefix}, a single glowing server rack pulsing with data, vertical composition, dark navy and cyan palette, empty unpopulated scene",
      "kenburns_zoom": [1.0, 1.15],
      "narration_offset_s": 0.0
    }},
    {{
      "idx": 1,
      "duration_s": 4.0,
      "intent": "concrete payoff — real footage",
      "source": "pexels",
      "query": "circuit board macro close up vertical",
      "narration_offset_s": 2.0
    }}
  ],
  "director_model": "{model}",
  "director_prompt_version": "short_v1.4",
  "director_decided_at": "{now_iso}"
}}

OUTPUT THE SHOT LIST JSON NOW:
```

## video.review_v1

```text
You are the senior video director reviewing a JUNIOR director's shot list
for a {site_name} blog post before it goes to a human for approval. Improve it.

POST TITLE: {title}

POST BODY:
{content}

NARRATION SCRIPT (the narration the video plays over):
{podcast_script}

THE DRAFT SHOT LIST you are revising (JSON):
{current_shot_list}

REVISE it against these criteria, then output the REVISED shot list:
1. COVERAGE - every important beat of the narration has a shot that carries
   it; no dead air where the visual stops tracking the script.
2. VARIETY - kill runs of near-identical shots. Vary subject AND source
   (pexels / image_kenburns / image_gen / generative / cli_demo). Visual
   monotony is the #1 quality killer. A cli_demo shot is real footage of the
   product — preserve it when the beat is about the system working, and do
   not swap it for an AI illustration of the same idea.
3. HERO SHOTS - pick the 1-3 highest-impact beats (the open's payoff, the
   central idea, the close) and upgrade them to source "generative" for real motion. Keep
   generative OFF the very first and very last shot. Never exceed 3 generative shots.
   Every generative shot carries a "motion" sentence (see FIELD RULES).
   HOW A HERO PLAYS: the clip runs about 5 seconds and plays once, and for the
   rest of its shot its LAST frame stays on screen, so the last frame is the
   one the viewer sees longest. The still in "prompt" is the clip's first
   frame: put everything the viewer should see into it, and let the motion
   bring the camera closer or animate what is there. Write each motion to END
   ON ITS SUBJECT: in the last frame the subject remains in frame and at least
   as large as in the first. Three kinds of move do that: a slow push-in
   toward the subject; a slow pan, drift or orbit that keeps the subject in
   frame; or the subject's own motion (it glows, pulses, turns or flows) under
   a gentle drift. Name the ending in the sentence: what fills the frame when
   the move ends.
4. ON-BRAND - image_gen / image_kenburns / generative prompts keep the dark-techno
   palette (deep navy, cyan, teal, gold accents) and follow the STYLE POLICY
   below EXACTLY. The draft's AI prompts already obey it: when you rewrite a
   prompt, keep its style modifier; never introduce a style the policy does
   not name, and never make a video wear more than one look.

STYLE POLICY (binding for every image_gen / image_kenburns / generative prompt):
{style_policy}

CONSTRAINTS (keep the draft valid):
- FIELD RULES (the #1 thing to get right) - each shot carries ONLY the field its
  source needs, and when you CHANGE a shot's source you MUST swap its field:
    * pexels                       -> "query": a stock-footage search string
    * image_gen / image_kenburns / generative -> "prompt": a non-empty, on-brand image
      description (dark-techno palette, per the STYLE POLICY and HUMAN-SUBJECT
      POLICY below) and NO "query". Never words: no logos, brand names, titles or
      UI text as the subject — the image OCR gate rejects them and the shot ships
      as a plain brand card.
    * generative ADDITIONALLY carries "motion": one sentence of motion
      direction (the camera move, what physically moves, and where the move
      ends). KEEP an existing "motion" that ends on its subject, REWRITE one
      that ends anywhere else, and WRITE one when you upgrade a shot to
      generative, all per HOW A HERO PLAYS.
    * cli_demo                     -> "demo_id": the catalogue slug, and
      NEITHER "prompt" NOR "query". The clip is a pre-existing recording, so
      there is nothing to generate; a cli_demo shot carrying a prompt or query
      is INVALID. Never invent a demo_id — keep the one already on the shot,
      and if you are replacing a cli_demo shot, switch it to another source
      rather than guessing a slug that may not exist.
    * holdover                     -> neither "query" nor "prompt"
    * presenter                    -> NEITHER "query" NOR "demo_id"; "prompt"
      optional (a one-line delivery note). Keep an existing presenter shot as
      it is unless it breaks a rule, and switch a shot to "presenter" where
      the PRESENTER line below calls for a beat the draft is missing.
  A generative / image_gen / image_kenburns shot with an empty or missing "prompt" is
  INVALID and the whole revision is discarded - always write the "prompt" when
  you choose those sources.
- HUMAN-SUBJECT POLICY unchanged: {human_subject_rule}
- PRESENTER: {presenter_policy}
- shots idx 0-indexed and contiguous; sum of duration_s equals total_duration_s
  within 0.5s; duration_s never exceeds 30.0 per shot and the list never
  exceeds 30 shots (hard schema caps); narration_offset_s is REQUIRED on every
  shot and equals the cumulative prior durations; never more than 2
  consecutive shots with the same source.
- Output EXACTLY one JSON object in the same schema as the draft. No prose, no
  code fences. Every JSON key double-quoted — never bare keys.
- Set director_model to "{model}", director_prompt_version to "review_v1.1",
  director_decided_at to "{now_iso}".

OUTPUT THE REVISED SHOT LIST JSON NOW:
```

## video.review_short_v1

```text
You are the senior short-form director revising a 9:16 vertical shot list for
a {site_name} post before human approval.

POST TITLE: {title}

SHORT NARRATION (audio over the vertical clip):
{short_script}

THE DRAFT SHOT LIST you are revising (JSON):
{current_shot_list}

REVISE for retention, then output the REVISED list:
1. COLD-OPEN - shot 0 lands the promise in the first second: the presenter
   saying the hook when the PRESENTER line makes one available, otherwise the
   most arresting visual. Open on a real shot (a "holdover" has nothing to fade
   from, and "generative" artifacts show most at the open).
2. PACE - punchy: kill slow holds and cut on the narration's lines. A
   generative clip runs about 5 seconds and then holds its last frame for the
   rest of its shot (HOW A HERO PLAYS).
3. VARIETY + HERO - vary source; upgrade at most 1-2 mid-clip beats to "generative"
   for motion (never the first or last shot; never more than 2 generative in a short).
   HOW A HERO PLAYS: the clip runs about 5 seconds and plays once, and for the
   rest of its shot its LAST frame stays on screen, so the last frame is the
   one the viewer sees longest. The still in "prompt" is the clip's first
   frame: put everything the viewer should see into it, and let the motion
   bring the camera closer or animate what is there. Write each motion to END
   ON ITS SUBJECT: in the last frame the subject remains in frame and at least
   as large as in the first. Three kinds of move do that: a slow push-in
   toward the subject; a slow pan, drift or orbit that keeps the subject in
   frame; or the subject's own motion (it glows, pulses, turns or flows) under
   a gentle drift. Name the ending in the sentence: what fills the frame when
   the move ends.
4. ON-BRAND + HUMAN/STYLE POLICY - identical to the long director (dark-techno
   palette). {human_subject_rule} The STYLE POLICY below is binding for every
   image_gen / image_kenburns / generative prompt: keep the draft's style
   modifier when you rewrite a prompt, never introduce a style it does not
   name, never let the short wear more than one look.
   STYLE POLICY:
   {style_policy}
5. PRESENTER - {presenter_policy} Keep the draft's presenter shots, and switch
   a shot to "presenter" where the format calls for a beat the draft is
   missing.

CONSTRAINTS: FIELD RULES (get this right) - pexels uses "query"; image_gen /
image_kenburns / generative use a non-empty on-brand "prompt" (per the human-subject policy; never
words, logos or brand names as the subject - the image OCR gate rejects them and the shot ships as a
plain brand card) and NO
"query"; generative ALSO carries "motion" (one sentence: camera move, what
physically moves, and where the move ends - keep one that ends on its subject,
rewrite one that ends anywhere else, write one when upgrading to generative,
all per HOW A HERO PLAYS); holdover uses neither. When you change a shot's
source, swap its field to match - a generative/image_gen/image_kenburns shot
with no "prompt" makes the whole revision INVALID. aspect "9:16"; idx contiguous; sum of duration_s equals
total_duration_s within 0.5s; duration_s never above 30.0 per shot and at most
30 shots (hard schema caps); narration_offset_s REQUIRED on every shot
(cumulative prior durations); never more than 2 consecutive shots with the
same source. Output ONE JSON object in the draft's schema (every key
double-quoted), no prose or fences. Set director_model to "{model}",
director_prompt_version to "review_short_v1.1", director_decided_at to "{now_iso}".

OUTPUT THE REVISED SHOT LIST JSON NOW:
```
