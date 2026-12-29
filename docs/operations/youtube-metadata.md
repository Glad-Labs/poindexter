# YouTube metadata — what we send, and how to fix what we already sent

## What each upload carries

| Field       | Long form                                                                                                                 | Short                                                                                                                                                                             | Limit enforced                 |
| ----------- | ------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------ |
| Title       | `posts.title`                                                                                                             | its reviewed package title (written as a title, checked, kept whole) + `#Shorts`; else the first sentence of its narration                                                        | 100 chars (adapter clamps)     |
| Description | `posts.excerpt` · tagged back-link (`utm_medium=video`) · "Watch the Short" when live · optional body snippet             | its package lead (else its first two sentences) · "Watch the full breakdown" when the long form is live · tagged back-link (`utm_medium=shorts`) · `#Shorts` + N keyword hashtags | 4,800 composed / 5,000 API cap |
| Tags        | `posts.seo_keywords`, comma-split                                                                                         | same                                                                                                                                                                              | 30 tags / 500 joined chars     |
| Captions    | an SRT transcribed from the uploaded video's own audio, attached after the upload (see [Caption tracks](#caption-tracks)) | same                                                                                                                                                                              | one track per language + name  |
| Thumbnail   | composed at render time and reviewed with the video ([youtube-thumbnails.md](youtube-thumbnails.md))                      | composed too, but YouTube takes a custom Short thumbnail only from Partner Program channels                                                                                       | —                              |
| Chapters    | `M:SS Title` lines from 0:00, written from the video's transcript and checked (see [Chapters](#chapters))                 | none                                                                                                                                                                              | 3 to 8, at least 20 s apart    |

A **news Short** (a Short made from one news story with no post,
[news-shorts.md](../architecture/news-shorts.md)) differs in two places. Its
description credits the story with `Source: <url>` under the lead, and its
back-link goes to the most related post, labelled `More on this:` (it is
omitted when no post is close enough). `sync-metadata` rebuilds both lines (see
[Videos with no post](#videos-with-no-post)).

Composed by `services/jobs/youtube_payload.py`, dispatched by
`services/jobs/media_distribute.py`. The back-link carries
`?utm_source=youtube&utm_medium=video` (long form) or `utm_medium=shorts`
(Short) so a click from a description is attributable, and the two renders
stay separable in analytics — see
[distribution-attribution.md](../architecture/distribution-attribution.md).

**The description does not carry the article.** `youtube_description_body_chars`
defaults to `0`. Set it positive to append a sentence-trimmed plain-text
snippet after the link; it is deduped against the excerpt (which _is_ the
post's opening paragraph) and rendered through a markdown→plaintext pass, so
`[text](/go/…)` link syntax and `## heading` markers never reach a viewer.

This default was set 2026-08-31 after auditing the live channel: every one of
the 12 uploads to that point carried the entire stripped article as one
4,800-character paragraph, complete with raw markdown, a duplicated opener,
and a mid-word truncation.

## When an upload goes public: upload slots

Since 2026-10-18 an approved video no longer goes public the moment it is
approved (`services/youtube_upload_slots.py`). Before, uploads landed at
whatever hour the approval happened, and daily views spiked on upload days and
fell to almost nothing between them.

The upload still happens right after approval, but **private with
`publishAt`**: YouTube's own scheduled publishing makes it public at the next
free slot for its type, so nothing of ours has to be running at slot time.
`youtube_upload_slots` lists the times, operator-local (`operator_timezone`):
`short=12:00,19:00; long=17:00` as seeded. Each upload takes the earliest slot
at least `youtube_upload_slot_min_lead_minutes` (30) away that no other upload
of the same type holds, so an evening of approvals spreads over the following
slots. A type with no times, `youtube_upload_slots_enabled=false`, or no free
slot within 14 days publishes immediately, as before. The chosen time is stamped
on `media_assets.metadata.youtube_publish_at`; the YouTube board's "Queued to go
public" table lists what is waiting. The slot scan is the social scheduler's
(`social_drafts.next_prime_slot`), so both queues pick slots the same way.

**Cross-links wait for the slot.** A post's Short and long video link to each
other ("Watch the full breakdown" / "Watch the Short"). A scheduled upload is
private until its slot, so two rules keep those links from opening a video
that isn't public yet:

- **At upload,** a video links its twin only if the twin is public by this
  video's own slot. This applies to `media_distribute`'s twin lookup and to
  `sync-metadata`.
- **At the slot,** each `media_distribute` cycle finds videos whose
  `youtube_publish_at` has passed. It gives each one's twin the cross-link
  through the same recompose `sync-metadata --apply` uses, then stamps
  `youtube_went_public_at` so each video is handled once. Look-back:
  `youtube_went_public_window_hours`, 72. The upload-time refresh skips a
  video that is still private.

Before 2026-10-18 the link was written at upload. For the hours between the
pair's two slots, one of the two links opened a private video.

## Editing videos already on the channel

```bash
# Dry run — prints what would be sent, touches nothing
poindexter integrations youtube sync-metadata

# One video, one post, or one task (a news Short has no post)
poindexter integrations youtube sync-metadata --post dZxk7FuodZo

# Actually push
poindexter integrations youtube sync-metadata --apply
```

The sync recomposes from the post row using **the same call the upload path
makes** (`compose_youtube_metadata` in `services/jobs/youtube_payload.py`), so a future change to the composition rules reaches new and old
videos through one code path instead of two that can disagree. Dry run is the
default because this writes to a public channel.

It sends the title, description and tags only (`videos.update` with
`part=snippet`), so it cannot change a video's privacy or its publish time.

### Videos with no post

A standalone video (a news Short, or a creative-studio video) has no post, so
its `pipeline_distributions` row carries `post_id` NULL. Its title,
description, tags, `Source:` URL and related post come from its own
`media_assets` row. The upload and the sync read them through one shared column
list, `STANDALONE_COPY_COLUMNS_SQL`, and
`tests/integration_db/test_youtube_sync_standalone.py` fails if the two ever
compose different text.

Until 2026-12-27 the sync inner-joined `posts`, so it skipped these videos
without saying so: all 25 news Shorts on the channel, while
`youtube short-package` told the operator to push their new titles with it. The
other backfills (`captions`, `thumbnails`, `playlists`, `chapters`,
`short-package`) start from `media_assets` and always reached them.

- **Their hooks are not repaired** (next section). The repair writes from the
  article, and a news Short's script was checked against a story page that is
  not stored.
- **A row whose post was deleted is skipped.** It has no copy of its own, and
  composing it would push an empty title and description.

### A Short with a bad stored hook is repaired, not stumped

The gate that writes a good opening line runs at **script-generation** time.
This path can only SHORTEN, so a Short rendered before that gate existed keeps
whatever the model first wrote — and shortening an unfinished sentence gives a
title cut mid-phrase. Measured 2026-09-23, that was **4 of the 9** live Shorts:

```
The hidden debt of five tech giants, including Alphabet, Microsoft #Shorts
Imagine your child learning to code through an adventure filled with #Shorts
```

So `--apply` now repairs a Short whose stored hook has a CONTENT defect — a
question, a run-on, a restatement of the title — with one local LLM call, and
**writes the improved narration back to the task**. The cost is paid once, not
per sync, and the presenter says the better line on any future re-render.

Length alone is never a defect here: over-long is a shortening problem and the
title builder handles it, so a merely-long good claim buys no call.

A **dry run never repairs and never writes.** It still names the defects, so
you can see what `--apply` would fix without spending the calls to find out:

```
Q2Sc2niHIgI    312     4  The hidden debt of five tech giants…  ⚠ hook runaway — --apply would repair
```

The repair is **injected, not imported**: it lives in `modules.content` and the
sync is kernel, so the CLI owns the wiring and passes the callable in
(`scripts/ci/kernel_purity_lint.py`, poindexter#666). A caller that injects
nothing — `media_distribute`'s twin cross-link refresh, for instance — composes
from whatever is stored, which is deliberate: that path runs right after a
render whose script already passed the script-time gate, so a second call there
would buy nothing.

### What it can reach

`pipeline_distributions` is the list of uploads, and until 2026-09-01 it could
not hold all of them. The table was keyed `UNIQUE (task_id, target)`, but one
post ships **two** renders — a long-form `video` and a `video_short` — to the
same `target='youtube'` under the same `task_id`, so the second upsert
overwrote the first. Five of the twelve YouTube rows on prod were collisions;
in every one the Short inserted first and the long form clobbered it, leaving
the Short with no row at all. Nothing was lost outright —
`media_assets.platform_video_ids` keeps one handle per asset row and never
collided — but the sync reads the distribution table, so those Shorts were
simply invisible to it. They kept their 4,800-char description, never got the
`#Shorts` suffix, and stayed byte-identically titled to their long-form twin.

The table now carries a `medium` column and is keyed
`UNIQUE (task_id, target, medium)`. `medium` reuses the `media_approvals`
vocabulary (`video` / `video_short` / `podcast`); `'default'` is the sentinel
for a target that gets one undifferentiated artifact, which is every own-site
row (`target='site'` — see
[distribution-target-vocabulary](../architecture/distribution-target-vocabulary.md)).

`sync-metadata` also cross-checks itself against `media_assets` on every run
and prints a warning naming any handle that has no distribution row. It should
stay permanently silent — `media_distribute` writes both records in one
transaction, and the key now admits every render — but "should be impossible"
is exactly what was believed about the old key, and the failure mode is a sync
that covers N-1 videos and reports success.

`pipeline_distributions` remains the source it _reads_: it is the row the
dispatcher writes transactionally with the upload, and the only one carrying a
`status`, so it is the only place a deleted upload can be recorded.
`media_assets` is the cross-check, not a second source of truth.

**Why the medium and not the video id.** `(task_id, target, external_id)` looks
like the obvious key and is the wrong one twice over: `external_id` is NULL for
every blog-publish row and NULLs are distinct in a unique index, so those would
duplicate without bound — and a genuine re-dispatch mints a _new_ video id, so
it would append a second row rather than superseding the one it replaces. The
medium is stable across re-dispatch, which is what keeps the upsert's
"same render updates in place" contract.

### Videos that are no longer there

`--apply` also reconciles in the one direction the upload path never did. When
YouTube reports a video is not on the channel, the sync demotes its row to
`status='deleted'` and raises a `youtube_upload_vanished` finding.

Nothing else revisits that row, so before this a deleted upload claimed to be
published forever: it inflated the published count and failed every subsequent
`--apply`. Two rows on prod were in exactly that state, both uploaded
2026-06-15.

Only the API's own "not found" demotes a row — never a string match on the
error text, and never a dry run, which makes no call and so has no evidence. An
oembed 404 is _not_ sufficient either: a private video returns one too. The
demotion is keyed on the video handle, so a task's other render stays published.

### It needs a scope you probably don't have yet

`videos.update` requires `youtube.force-ssl`. The original consent requested
`youtube.upload`, which is **insert-only** — verified against the live token
on 2026-08-31, which came back holding exactly that one scope.

Scopes live in the _token_, not in our code: widening the constant grants
nothing. Re-consent once:

```bash
poindexter integrations youtube setup --with-update
```

No flags beyond that: when no client is named on the command line, setup reuses
the OAuth client already in `app_settings` from the first run — only the scopes
being requested differ on a re-consent. Pass `--client-secret-file` to switch to
a different OAuth client.

That opens a browser, requests `youtube.upload` + `youtube.force-ssl`, and
replaces the stored `refresh_token`. It is a superset — uploading keeps
working. Until you run it, `sync-metadata --apply` fails on the first video
with the remediation printed in full rather than a raw Google 403.

**Re-consent is additive.** Consent replaces the refresh token, so a
re-consent that named only a new scope used to drop the old ones: running
`setup --with-analytics` after a `--with-update` grant would have broken
`sync-metadata`. When setup reuses the stored client, it now reads the live
grant from Google and requests it again alongside anything new, and it prints
each scope with the feature it unlocks. `--reset-scopes` narrows on purpose.

| Flag               | Scope added             | Unlocks                                                                                                           |
| ------------------ | ----------------------- | ----------------------------------------------------------------------------------------------------------------- |
| _(none)_           | `youtube.upload`        | uploads, custom thumbnails                                                                                        |
| `--with-update`    | `youtube.force-ssl`     | `youtube sync-metadata` (`videos.update`), caption tracks (`captions.insert`)                                     |
| `--with-analytics` | `yt-analytics.readonly` | the [YouTube reporting taps](/docs/integrations/tap_youtube_reporting): reach, views, watch time, traffic sources |

`poindexter integrations youtube scopes` shows what the stored token holds
right now. It asks Google with one refresh exchange; it does not read code.

A fresh `setup` with nothing stored still requests upload-only, so an operator
who never edits metadata keeps the narrower grant.

## Never pin a scope list on the Credentials object

`Credentials(scopes=…)` is **not** a local hint. google-auth forwards the list
as the `scope` parameter of the refresh request, and Google rejects the entire
refresh with `invalid_scope` when it exceeds what the token was granted — so
naming the update superset there breaks token refresh outright, **uploads
included**, on a channel whose consent was upload-only. Measured against the
live token:

| `scopes=`                     | refresh result                |
| ----------------------------- | ----------------------------- |
| upload-only                   | OK                            |
| upload + force-ssl (superset) | `RefreshError: invalid_scope` |
| `None`                        | OK                            |

`None` is also the only value correct in both states: Google returns a token
carrying everything the refresh token actually holds, so uploads keep working
today and `videos.update` starts working the moment the operator re-consents,
with no second code change. Pinning a _subset_ would be worse than useless —
it mints a token missing force-ssl and 403s the update forever.

Pinned by `test_credentials_do_not_pin_a_scope_list`.

## Two traps worth knowing

**`videos.update` replaces the whole snippet.** Any mutable field left out of
the request is reset to its default — sending only a description would blank
the title, tags and `categoryId` of a live video. The adapter therefore does a
read-modify-write: `videos.list` for the current snippet, overlay only the
fields the caller passed, write the merged result back. `title` and
`categoryId` are additionally _required_ by the API on any snippet update,
which the merge satisfies by construction.

**A 403 is not always a scope problem.** A suspended channel returns 403 too.
`_is_insufficient_scope` requires both the status code and a scope-ish reason
before it tells the operator to re-consent, so a different failure doesn't
send them down the wrong path.

## Chapters

Since 2026-10-18 a long video's description carries chapters
(`services/youtube_chapters.py`). YouTube turns `M:SS Title` lines that start at
0:00 into labelled sections on the progress bar and into "key moments" in
search, so one video can be found by each part it covers. Before this none
had them.

Before the upload, the video's own audio is transcribed (the same
`<video>.srt` the caption track reuses) and the director model
(`youtube_chapters_model`, else `video_director_model`) proposes the split.
Code then holds it to the transcript and to YouTube's rules: the first chapter
is moved to 0:00, every other start is **snapped back to a real cue start** so
nothing begins at a time nobody speaks, starts must be at least
`youtube_chapter_min_seconds` (20) apart, 3 to `youtube_chapter_max` (8)
chapters, titles at most `youtube_chapter_title_max_chars` (60) with no number
the transcript lacks and no "Chapter 1" labels. One corrective retry
(`video.chapters_fix`), then no chapters: a wrong list in public is worse than
none. A Short never gets chapters.

The list is stored on `media_assets.metadata.youtube_chapters` and composed into
the description at upload and by every `sync-metadata`, so a later re-sync keeps
it. For videos already up:

```bash
# Write + store (local, nothing sent), then push them into the descriptions
docker exec poindexter-worker python -m poindexter.cli integrations youtube chapters
docker exec poindexter-worker python -m poindexter.cli integrations youtube sync-metadata --post <video id> --apply
```

First live runs: "The Gap Nobody Names" split into five (0:00 RAG retrieval
challenges and embedding limits · 0:44 Symmetric vs Asymmetric encoding · …);
the ASML video into three, because the gap rule kept it from crowding.

## Caption tracks

Since 2026-10-18 every upload also gets a caption track
(`services/youtube_captions.py`). The render already burns captions into the
picture, but those are pixels; YouTube search reads only a caption track, and
YouTube search is one of the channel's two biggest view sources. Until then no
upload carried one.

Right after a successful upload, `media_distribute` runs one ASR pass over the
**uploaded file's own audio** (ffmpeg pulls a 16 kHz mono WAV; the engine is
`video_caption_engine`, Speaches by default), keeps the result as
`<video>.srt` beside the video, and attaches it with `captions.insert`. Before
inserting it lists the video's tracks, so a track with the same language and
name is never added twice (YouTube's own speech track, `trackKind=asr`, does
not count). The outcome is stamped on the video's
`media_assets.metadata.youtube_captions` (`set` / `already there` /
`failed: …`). A failure never fails the upload: it raises
`youtube_caption_failed` (Discord), and the backfill below retries it.

```bash
# Videos already on the channel. Dry run: transcribe + store <video>.srt, send nothing
docker exec poindexter-worker python -m poindexter.cli integrations youtube captions
# Upload exactly the stored files
docker exec poindexter-worker python -m poindexter.cli integrations youtube captions --apply
# One video
docker exec poindexter-worker python -m poindexter.cli integrations youtube captions --post <video id> --apply
```

A video whose file is gone from disk is fetched from its stored URL when it
has one; otherwise it is reported and skipped. Settings:
`youtube_captions_enabled` (`true`), `youtube_caption_language` (`en`),
`youtube_caption_track_name` (`English`). `captions.insert` needs the
`youtube.force-ssl` scope (`setup --with-update`).

The cues are the engine's, so they carry its slips (a Short about TileLang
came back "tile-line"): the same class of error YouTube's own automatic
captions make, now under our control and editable as a file.

## Quota

The YouTube Data API v3 is free. It has two daily allowances
([Google's table](https://developers.google.com/youtube/v3/determine_quota_cost)):

| Allowance       | Default            | Spent by                                                                                                       |
| --------------- | ------------------ | -------------------------------------------------------------------------------------------------------------- |
| Uploads         | 100 calls a day    | `videos.insert`                                                                                                |
| Everything else | 10,000 units a day | metadata update 51 · caption track 450 · thumbnail 50 · playlist placement about 52 · new playlist or shelf 50 |

Both reset at midnight Pacific. An upload used to cost 1,600 of the shared units,
which is where older notes get "about 6 uploads a day".

**Backfills share the 10,000 units with each other and with what follows an
upload** (its captions, thumbnail and playlists). On 2026-10-18 a caption backfill
(20 videos x 450 units) spent most of the day's units, and the playlist backfill
run straight after it failed on every remaining video with the same 403. Since
then:

- the `captions`, `playlists` and `sync-metadata` dry runs print what `--apply`
  would spend (`QUOTA_UNITS` in `publish_adapters/youtube.py` holds the
  per-call costs);
- every backfill (`captions`, `playlists`, `sync-metadata`, `thumbnails`) stops
  at the first quota error (`is_quota_exhausted`) and lists the rest as "not
  tried", so re-running after midnight Pacific picks up where it stopped.

## Topic playlists

Since 2026-10-18 each upload joins its topic playlists
(`services/youtube_playlists.py`). The channel had none, while "related videos"
was already its third-biggest view source; a playlist keeps a viewer on the
next video of the same topic. Post categories cannot do the grouping (27 of the
first 29 videos were "Technology", all in one niche), so the playlists are the
`youtube_playlists` setting, a JSON list of `{title, description, keywords}`:

| Playlist (seeded)           | Joins when the title or SEO keywords mention                              |
| --------------------------- | ------------------------------------------------------------------------- |
| Local AI on Your Own GPU    | vram, undervolt, local llm / local ai, ollama, quantiz…, rtx, cuda…       |
| AI Models and Industry News | openai, deepseek, qwen, moonshot, anthropic, gemini, asml, chip…          |
| Building AI Systems         | rag, embedding, pipeline, schema, docker, lora, training, code, compiler… |
| Content and Distribution    | content marketing / strategy / distribution, zero click, seo…             |

A video joins every playlist it matches, in list order, at most
`youtube_playlist_max_per_video` (2). A keyword of three characters or fewer
must be a whole word (`ci` never matches "circuit"); a longer one matches the
start of a word (`undervolt` matches "undervolting"). "gpu" and "content" are
deliberately absent: they put ASML lead times in the local-AI playlist and a
RAG bug in the content one.

On YouTube a playlist is found by its **exact title** among the channel's own
and created on first use (`youtube_playlist_privacy`, `public`), so renaming
one in the setting starts a new playlist. A video already in a playlist is never
added twice. A just-created playlist answers 404 for a few seconds (seen live),
so its first insert skips the membership check and retries briefly. The outcome
is stamped on `media_assets.metadata.youtube_playlists`; a failure never fails
the upload and raises `youtube_playlist_failed`. Needs `youtube.force-ssl`
(`setup --with-update`); `playlistItems.insert` and `playlists.insert` are 50
units each.

```bash
# Videos already on the channel: dry run prints each video's matches
docker exec poindexter-worker python -m poindexter.cli integrations youtube playlists
docker exec poindexter-worker python -m poindexter.cli integrations youtube playlists --apply
```

**Shelves on the channel page** (2026-10-18). Each playlist is also shown as a
section on the channel home page, in the order of `youtube_playlists`
(`youtube_playlist_shelves_enabled`; `channelSections.insert`, 50 units). A
placement that adds a video checks the shelves afterwards, so a playlist created
by its first video gets its shelf the same run; one that already has a shelf is
left alone. The channel had no sections at all before this.

```bash
docker exec poindexter-worker python -m poindexter.cli integrations youtube playlists --shelves          # dry run
docker exec poindexter-worker python -m poindexter.cli integrations youtube playlists --shelves --apply
```

## Long-form vs Short: titles, descriptions, cross-links

A post can produce both a long-form video and a Short. Until 2026-09-22 the
pair shipped as near-copies: both took `posts.title` (the Short with a
`#Shorts` suffix that the Shorts feed, showing ~40 characters, never
displayed), and both carried one identical description — the excerpt plus an
article link tagged `utm_medium=video`, so a click from a Short was
indistinguishable from a long-form click. The Short's own narration hook
(`short_summary_script`, written to open the clip) went unused, and the two
never linked to each other, which is the one lever YouTube gives for turning
Shorts viewers into long-form viewers.

Now (`services/jobs/youtube_payload.py`, both the upload and the sync go
through the same builders):

- **Short title** = its reviewed package title when it has one (next
  section), else the first sentence of its narration, shortened on a word
  boundary to `youtube_short_title_max_chars` (default **70** — punchy
  without clipping; see the budget note below), then the suffix. That first
  sentence is
  gated and, when it has a CONTENT defect, repaired at script time by
  `modules/content/short_hook_repair.py`, so the fixed line is what the
  presenter says as well as what the title shows.
  `youtube_short_title_source=post_title` restores the article title; an empty
  script falls back to it too.
- **Suffix** (`youtube_short_title_suffix`, default `" #Shorts"`) still applies
  either way — it separates the pair in every listing and is one of the
  markers YouTube keys off for Shorts classification. Budget-aware (a title
  near the 100-char cap is trimmed to make room) and idempotent (a re-sync
  never stacks a second marker). Empty = no suffix.
- **Short description** = its first two sentences · `Watch the full breakdown:
https://www.youtube.com/watch?v=<long id>` · `Read the full post: …
utm_medium=shorts` · `#Shorts` plus up to `youtube_short_hashtags_max`
  CamelCase hashtags from `seo_keywords`. No body snippet on a Short.
- **Long-form description** gains `Watch the Short:
https://www.youtube.com/shorts/<short id>` after the article link.

### The Short's own title and description (2026-10-13)

Titling a Short from its narration kept producing spoken lines cut to fit. On
the channel on 2026-10-13, the live Short titles included:

```
DeepSeek and Huawei's open-source tools for Ascend chips signify a #Shorts
On June 19th, a GPU lock bug was quietly wreaking havoc on our #Shorts
Three hundred fifty days have passed since OpenAI's last #Shorts
```

The first two were cut mid-phrase. The third carries the speech engine's
spelling of a number, because narration is normalised for TTS. The
description opened with the same spoken text.

So a Short now gets its own **package**, written at render time by the
`media.package_short` node (`services/short_package.py`). The director model
writes a title from the `video.short_title` prompt and a one- or two-sentence
lead from `video.short_description`, both in
`skills/content/video-director/SKILL.md`. Code checks each one:

| Check      | Title                                                                        | Description lead                                           |
| ---------- | ---------------------------------------------------------------------------- | ---------------------------------------------------------- |
| length     | fits **whole** in `youtube_short_title_max_chars`, never cut                 | ≤ `youtube_short_description_max_chars` (300)              |
| numbers    | every number appears in the post or the narration                            | same                                                       |
| opener     | no describes-the-video opener; a run-up is stripped if a whole title remains | no run-up or describes-the-video opener, judged as written |
| searchable | names an entity (`services/title_searchability.py`)                          | —                                                          |
| distinct   | not a restatement of the long video's title                                  | not the title again; no links or hashtags (code adds them) |

A line that passes and carries a number then gets a second look from another
model (`services/number_meaning.py`). Code can see that a number is in the
source, not what it counts: a news Short whose source put $600 billion on all of
Mexico's exports to the US was titled "Mexico AI Server Exports Hit Record $600
Billion Mark" (2026-12-28). The judge quotes the source sentence behind each
number and compares what the two sides measure. On 28 deliberately broken
titles it caught 25, and on the 80 stored ones it found three real errors and
raised one false alarm, so read the numbers yourself when you review a Short. No
verdict (a failed call, an unreadable reply) passes the line.

A rejected line gets one corrective retry carrying the reason
(`services/checked_llm_line.py`, shared with the thumbnail hook). A line that
fails twice is left empty, and that field falls back to the narration as
before. The package is stored on the Short's `video_short` row as
`metadata.youtube_package` and shown in the console's media drawer under
"YouTube — uploads with this Short", title exactly as it will upload.
`media_distribute` and `sync-metadata` both read it. A Short with a package
title no longer has its narration hook repaired by `sync-metadata`, since the
narration no longer reaches the title.

Measured over the 10 Shorts live on 2026-10-13 with the production director
model (gemma-4-31B), about 3 s per Short:

| Before (live)                                                                  | Package title                                      |
| ------------------------------------------------------------------------------ | -------------------------------------------------- |
| Three hundred fifty days have passed since OpenAI's last #Shorts               | OpenAI gpt-oss: No new models in 350 days          |
| DeepSeek and Huawei's open-source tools for Ascend chips signify a #Shorts     | DeepSeek & Huawei: Breaking AI Software Monopolies |
| In distributed reinforcement learning training, keeping policy weights #Shorts | GRPO Training: Sync LoRA Adapters to Skip NCCL     |
| On June 19th, a GPU lock bug was quietly wreaking havoc on our #Shorts         | GPU Lock Bug: How we fixed our RAG sweep           |

All 10 titles passed on the first try. 7 of 10 leads needed the retry, and 2
failed twice at 222 and 224 characters, which is why the lead limit is 300 and
not the 220 first tried.

**Shorts rendered before packages existed.** Write packages for every Short
on YouTube or awaiting approval (a local write, nothing sent), read them, then
push the live ones (a pending Short uploads with its package when approved):

```bash
docker exec poindexter-worker python -m poindexter.cli integrations youtube short-package
```

```bash
docker exec poindexter-worker python -m poindexter.cli integrations youtube sync-metadata --apply
```

`short-package --recompose` re-rolls stored packages, and
`--post <id> --title "TEXT"` (or `--description`) sets one Short's text by
hand, with no model call and no checks.

| Key                                       | Default | What it does                                                                               |
| ----------------------------------------- | ------- | ------------------------------------------------------------------------------------------ |
| `youtube_short_package_enabled`           | `true`  | Write the package at render time. Off: Shorts keep the narration-derived title and opener. |
| `youtube_short_package_model`             | empty   | Model for both lines. Empty = `video_thumbnail_hook_model`, then `video_director_model`.   |
| `youtube_short_package_temperature`       | `0.6`   | Sampling temperature.                                                                      |
| `youtube_short_package_max_tokens`        | `256`   | Reply budget per call.                                                                     |
| `youtube_short_package_timeout_seconds`   | `90`    | How long a call may run before that line falls back.                                       |
| `youtube_short_number_check_enabled`      | `true`  | Ask a second model whether each number still measures what the source says.                |
| `youtube_short_number_check_model`        | empty   | That model. Empty = `structured_extraction_model`. Pick one that did not write the line.   |
| `youtube_short_number_check_source_chars` | `24000` | How much of the narration and article it reads.                                            |
| `youtube_short_title_max_words`           | `10`    | Asked of the model. `youtube_short_title_max_chars` (70) is what code enforces.            |
| `youtube_short_description_max_chars`     | `300`   | Longest lead accepted.                                                                     |

### The hook the title comes from

Measured 2026-09-22 over the ten most recent published posts, with the
production scene model (`video_scene_model`, phi4:14b):

|                                         | result                                                                               |
| --------------------------------------- | ------------------------------------------------------------------------------------ |
| a verbatim example in the script prompt | copied onto 4 of 10 unrelated articles (#3951, reverted #3952)                       |
| example removed                         | 0/10 parrot, but 4/10 opened "Discover how …" and 10/10 overran the feed's ~40 chars |
| `services/short_hook.py` strip + gate   | every title on-topic and inside the budget                                           |

Two lessons are baked into the design:

- **Never put a quotable example sentence in a prompt whose output is
  published.** The model copied it verbatim. `build_hook_prompt` names the
  shapes to avoid instead of demonstrating one.
- **Length is a shortening problem; content is a regeneration problem.** Only
  a CONTENT defect (`services/short_hook.CONTENT_DEFECTS` — run-up, describes
  the article, question, not a claim, restates the title, fragment, runaway)
  buys the one corrective LLM call. Over-long is shortened at a word boundary
  by the title builder, because the sentences phi4 wrote at 59-92 characters
  were good claims.

### What comes off the hook before it becomes a title

Two passes run before either the gate or the title builder sees the sentence.

**Scaffolding** (`strip_scaffold`) is wrapper the model added around the line
instead of writing the line. Over the same 489 stored scripts, **157 first
sentences carried some** and every one became a YouTube title verbatim:

| wrapper                    | count | example                                                |
| -------------------------- | ----- | ------------------------------------------------------ |
| a quote character          | 144   | `"Imagine having an AI assistant that never goes down` |
| a code fence               | 7     | an opened fence the model never closed                 |
| a stage direction or label | 6     | `[ Hook ]` · `[0:00]` · `HOOK:` · `**Narration:**`     |

Only a wrapper comes off. An INTERNAL quote is part of the claim, so
`He said "no" to the merge` keeps its quotes, and a bracketed token the
sentence is about (`Shipping [skip-public-sync] keeps a commit private`) is
not a stage direction. A line that is ONLY scaffolding comes back empty,
which the gate reads as the `empty` defect and regenerates — better than a
title reading `[Intro music plays]`.

### Which opening clauses the strip eats, and which it must not

A census of all 489 stored `short_summary_script` rows: the strip fires on 24
first sentences, and 34 more open with a leading clause. Nine of those 34 are
genuine run-ups, in three families — `In a surprising twist,` /
`In a groundbreaking study,` (6), `In a world where …,` (1), and the bare
stance adverbs `Surprisingly,` / `Finally,` (2), which editorialise the claim
instead of making it.

The other 25 must survive, and are pinned by test as must-survive:

| clause                                                      | why it stays                                               |
| ----------------------------------------------------------- | ---------------------------------------------------------- |
| `In 2026,` · `On June 19th,` · `In December 2025,`          | a date is usually the most concrete thing in the hook      |
| `In production environments,` · `In our development stack,` | a real qualifier scopes the claim rather than delaying it  |
| `In a single afternoon,`                                    | `In a <noun>,` only goes when the noun is a framing device |

`Imagine you're building …` needs no strip: it is already a `question`
defect, so it buys the corrective call instead.

### "This article proves"

The script prompt used to ask for "a flat claim THIS article proves", and the
model read the phrase back: from mid-October to 2026-12-25 almost every blog
Short opened with it. `proves` was not in the strip's verb list, and the strip
only ran on the title, so the presenter would have said it either way. Now the
prompt no longer contains the phrase, the strip cuts it, and `open_on_claim`
applies the strip to the narration too: when the script is written and again
when a render loads a stored one.

### Openers that announce the article

A second census (491 rows, 2026-09-24, poindexter#1072) found 27 first
sentences that survive both strips yet only announce the article. They need
two different treatments, which is why there are two regexes:

| opener                              | count                               | treatment                                         | why                                                                   |
| ----------------------------------- | ----------------------------------- | ------------------------------------------------- | --------------------------------------------------------------------- |
| `Get ready to <verb> …`             | 12                                  | **stripped** (`_DESCRIBES_RE`)                    | what's left is an imperative: `Supercharge your local LLM inference!` |
| `Welcome to …`                      | 9                                   | **flagged** `describes_article` (`_ANNOUNCES_RE`) | cutting it leaves a noun phrase (`The era of cheap inference`)        |
| `Get ready for …`                   | 3                                   | flagged                                           | same: `A game-changing upgrade!` isn't a claim                        |
| `Discover / Unlock / Explore the …` | 3                                   | flagged                                           | `Secrets to building …` is a noun phrase                              |
| `Dive into …`                       | (what one `Get ready to` strips to) | flagged                                           | still an announcement after the strip                                 |

A flagged opener buys the one corrective call, the same as a question.
`_DESCRIBES_RE` only lists prefixes that are safe to cut. Adding a
noun-phrase opener to it would cut the opener and publish the stump.

### When the corrective call's answer is accepted

A candidate replaces the original only when it is **strictly better**, ranked
on `(content defects, characters over budget)` — not on defect count alone.

Defect count cannot tell a 201-character run-on from the 119-character
finished claim offered to replace it: both carry exactly `runaway`, so
`len(new) < len(old)` is `1 < 1` and the better sentence is thrown away along
with the call that bought it. Measured on prod 2026-09-22, that was 2 of 2
repair attempts on the published corpus, which holds 16 runaway hooks.

The overage is only a tie-break, so it can never let a candidate in on length
alone: more content defects always ranks worse, whatever the length. Two
sentences both inside the budget tie at 0 overage, so a same-defect swap is
correctly no improvement.

The hook model defaults to the **scene model**, not a bigger one, and that is
measured rather than assumed: given the focused prompt, `gemma-4-31B` restated
the brief on 10 of 10 (`Goal: Write the opening line for a 45-second …`) while
phi4 wrote clean claims, and alternating an 8 GB scene model with a 17 GB hook
model made GPU admission refuse 7 of 10 script calls. Override per install
with `media.short_hook.model`.

### The budget, and why it is 70 and not 42

42 is the Shorts feed's visible window, and it was tried first. Measured over
the same ten posts, the stripped first sentences land at **33, 55, 59, 59, 67,
70, 78, 82, 114, 149** characters — median 70:

| budget | hooks that survive whole |
| ------ | ------------------------ |
| 42     | 1 of 10                  |
| 55     | 2 of 10                  |
| 60     | 4 of 10                  |
| **70** | **6 of 10**              |
| 85     | 8 of 10                  |

At 42 the builder was cutting 9 of 10 mid-phrase ("JPMorgan's 2026 report
confirms tech") to win a truncation the feed performs anyway — the feed shows
an ellipsis, the title builder shows a stump, and only the stump is ours.
Asking the model for "at most 42 characters" did not work either. 60 was still
cutting two finished claims at 67 and 70 characters, so the budget is the
median, 70: punchy, not clipped. With the 8-character `" #Shorts"` suffix that
is 78, well inside YouTube's 100-character cap.

**The budget is not a hard cut.** `short_hook_title` keeps a sentence whole
when it is within the budget _plus a quarter_ (70 → 87) and only shortens
past that, because chopping a claim that is barely over buys nothing. So the
ten measured hooks land as **8 kept whole, 0 shortened, 2 regenerated** — the
shortening band between 87 and the runaway threshold at 105 is deliberately
narrow. The suffix still fits: 87 + `" #Shorts"` = 95, under the 100 cap.

The two worst hooks in that set were 114 and 149 characters — run-ons the
model never finished, where shortening leaves a stump no matter the budget.
Those are now a `runaway` CONTENT defect past
`media.short_hook.runaway_factor` × the budget (default 1.5, i.e. 105
characters — in the gap between the longest real claim at 82 and those two),
so they buy the corrective call instead. A merely-long good claim is still
just shortened.

**Cross-links follow what is live, never what is planned.** The two renders
are approved, rejected and uploaded independently (7 of 13 posts on the
channel had one of the pair up when this shipped), so:

- the "Watch …" line is composed from `pipeline_distributions` rows with
  `status='published'` for the _other_ medium of the same task — absent twin,
  absent line, nothing dangling;
- whichever render lands **second** knows both ids: right after its upload
  `media_distribute` recomposes the already-live twin through
  `sync_youtube_metadata(selector=<twin id>, apply=True)` and pushes one
  `videos.update` (`youtube_pair_cross_links=false` disables both the lines
  and the refresh);
- a twin that later vanishes is demoted to `status='deleted'` by the reconcile
  above, so the next recompose drops the dead link;
- `sync-metadata --apply` remains the sweeper: it recomposes every video from
  the same table, so the channel converges in one pass.

`sync-metadata` reads `pipeline_distributions.medium` for "which render is
this" — one source of truth, the same column that fixed the overwrite bug
above.
