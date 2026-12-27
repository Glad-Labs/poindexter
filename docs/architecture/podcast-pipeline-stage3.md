# The podcast pipeline

**Last Updated:** 2026-12-26

How an approved article becomes a podcast episode. It runs apart from the
[video pipeline](video-pipeline-redesign.md), so a failed video never stops an
episode.

It is off by default. To turn it on, set `podcast_tts_enabled` and
`podcast_pipeline_trigger_enabled` to `true`, and include `podcast` in the niche's
`default_media_to_generate`.

## The path of an episode

1. **The script** is written with the article and saved with the task.
2. **You approve the article.**
3. **Rendering.** `dispatch_podcast_pipeline` looks every five minutes for approved
   articles with a script and no episode yet, and runs `podcast_pipeline`:

   | Step          | What it does                                                              |
   | ------------- | ------------------------------------------------------------------------- |
   | `load_script` | Reads the saved script                                                    |
   | `render`      | Speaks it, with the intro music and a closing line                        |
   | `qa_audio`    | Checks for silence, low volume and wrong length. It reports, never blocks |
   | `persist`     | Records the finished file                                                 |

4. **You approve the episode**, in the console or with `poindexter media approve`.
5. **Publishing.** `podcast_distribute` runs every ten minutes, uploads approved
   episodes to storage and rebuilds `podcast/feed.xml`. Apple Podcasts, Spotify and
   other apps read that feed.

To render an episode again, see
[Re-rendering a delivered episode](#re-rendering-a-delivered-episode-2026-12-22-poindexter1090).

Two watchdogs run every 15 minutes: `media_reconciliation` re-queues an episode that
should exist but doesn't, and `media_feed_reconciliation` republishes a feed that no
longer matches the database.

## Settings worth knowing

| Setting                   | What it does                                                                        |
| ------------------------- | ----------------------------------------------------------------------------------- |
| `podcast_tts_engine`      | `chatterbox`, or empty for the default Kokoro voice                                 |
| `podcast_tts_voice`       | The voice                                                                           |
| `podcast_script_model`    | The model that writes the script                                                    |
| `podcast_name`            | The show's name                                                                     |
| `podcast_sting_file_path` | Intro music                                                                         |
| `media.cta.podcast`       | The closing line. Videos have their own: `media.cta.video`, `media.cta.video_short` |

The rest of this page records rules that came from real failures, with what was
measured.

## Keeping the feed correct

### Feed rebuild on approval (shipped 2026-06-14)

Media is approved _after_ the post publishes, but R2 feed copies are rebuilt
only at publish time (`publish_service`), so an approval never propagated to
Apple/Spotify/the video feed until some _later_ publish — a second mechanism of
the 2026-05-27→06-13 freeze. Fixed: `media_approval_service.decide()` rebuilds
the matching R2 feed on approve (when `approved` and a `site_config` is passed),
via a shared `services/media_feed_rebuild.py` helper — `rebuild_feed_for_medium`
routes podcast → `podcast/feed.xml`, video → `video/feed.xml`, and `video_short`
→ no-op (shorts have no RSS surface). `podcast_distribute._rebuild_feed` now
delegates to the same helper (one rebuild seam, not two copies). Both the CLI
(`poindexter media approve`) and the HTTP route
(`POST /api/media-approval/{post_id}/{medium}/decide`) load + pass a
`site_config`. Non-fatal + idempotent — a rebuild failure never breaks the
already-committed approval.

> **Update (2026-09-28): a reject rebuilds too
> ([poindexter#1088](https://github.com/Glad-Labs/poindexter/issues/1088)).**
> The rebuild above ran on approve only. Rejecting an item that was already
> approved, and so already in `podcast/feed.xml` or `video/feed.xml`,
> rebuilt nothing, from the CLI (`poindexter media reject`) and the HTTP
> route alike. The item stayed live until `media_feed_reconciliation`
> converged it, and that pass then reported a missed upstream rebuild
> (`media_feed_drift`) for a removal the operator made on purpose. On
> 2026-09-28, 7 approved videos whose renders were lost were rejected in two
> batches (5, then 2). That is the removal the `video_r2_mirror_blocked`
> finding recommends. The video feed kept listing 69 items while 64
> were eligible, until it was reconciled by hand. `decide()` now rebuilds
> after every decision when a `site_config` is passed. A pending → rejected
> decision can't change the feed, so its rebuild re-uploads an identical
> one. That is cheap at operator pace, and it makes re-issuing a decision a
> retry for a rebuild that failed.
>
> A reject shrinks the feed, and it goes through `rebuild_feed_for_medium`
> rather than `reconcile_feed` on purpose. Since 2026-09-27 every
> event-driven rebuild applies the reconciler's shrink guard
> (`media_feed_reconcile_max_shrink`, default 5), so `reconcile_feed` would
> add no protection. The rebuild also escalates a refusal itself
> (`media_feed_render_collapse`) and treats `video_short` as a no-op, where
> `reconcile_feed` raises. Rebuilding per decision is also what keeps a
> deliberate removal under the guard: each reject shrinks the feed by one.
> Left to the reconciler, more than 5 rejects between two passes look the
> same as a collapsed render. Every pass then refuses the shrink and pages,
> while the rejected items stay live. The first batch above was exactly at
> the limit.

### Feed reconciliation — state, not events (shipped 2026-07-18)

The approval-time rebuild above narrowed the window but did not close the class.
Every rebuild trigger is still a **discrete event**, and every one of them
swallows its own failures:

| Trigger                           | Why it can miss                                                                                 |
| --------------------------------- | ----------------------------------------------------------------------------------------------- |
| `publish_service`                 | Fires at publish, _before_ the medium is approved — it can never contain the post it fired for. |
| `media_approval_service.decide()` | Only when the calling surface threads a `site_config` through, and inside a bare `except`.      |
| `podcast_distribute` Pass 3       | Only when that cycle delivered a **new** approved-and-undispatched asset.                       |
| `media_distribute` (video)        | Rebuilt nothing at all until 2026-07-18.                                                        |

Miss one and the published feed stays wrong until an unrelated later event
happens to rebuild it. Measured 2026-07-18: `podcast/feed.xml` on R2 listed
**71** episodes while **72** were DB-eligible — one episode
(`671255df`) stranded for hours after its approval, cleared only by a manual
`rebuild_podcast_feed`.

> **Correction (same day).** The first version of this note claimed a
> 29-episode backlog (71 vs 100). That "100" came from an LLM summarising a long
> XML document, not from a count — treating it as a measurement was the error.
> An authoritative in-container count (`get_object_text` + regex, against the
> DB's own eligibility predicate) gives **72 eligible / 72 published**, i.e. the
> drift was exactly the one episode originally reported. The _mechanism_ below
> is unchanged and still worth the watchdog — a one-episode gap that needs a
> human to notice is the same failure as a thirty-episode one — but the
> magnitude was overstated. Count public surfaces with a parser, not a prompt.

> **Update (2026-09-25).** The `publish_service` row in the table above no
> longer applies — its immediate-publish tail (`_upload_media_to_r2_bg`, the
> only place it ever rebuilt a feed) was retired entirely. It was unreachable
> from the default approve→`stage_only`→promote flow (the tail is the third
> of three exits from `publish_post_from_task`, and the other two never spawn
> it), and even on the rare path that did reach it, `DatabaseService.close()`
> cancelled it mid-sleep before any upload. Its file-naming convention was
> also stale on both media types — every podcast/video file on disk is
> task-keyed, never the post-keyed name it looked for. The reconciliation loop
> below is now the only one of these triggers that never depended on
> `publish_service` having worked in the first place.

`services/jobs/media_feed_reconciliation.py` (`MediaFeedReconciliationJob`, every
15 min, `media_feed_reconciliation_enabled` default **true**) makes the feed a
function of DB **state** instead of events. Per medium with an RSS surface
(`podcast`, `video` — never `video_short`): render the feed from the worker
route, read the published object out of the bucket, republish when they differ.
No future delivery path can starve the feed, including ones not written yet.

Three implementation details carry the weight:

- **The published copy is read via authenticated S3 `GetObject`**
  (`R2UploadService.get_object_text`), not by fetching the public
  `pub-*.r2.dev` URL. The CDN caches; comparing against a cached copy would
  manufacture phantom drift and an R2 write every cycle.
- **The comparison is newline-insensitive.** The live `video/feed.xml` carries
  `\r\n` in its XML declaration — written at some point by a host-side (Windows)
  writer doing text-mode newline translation — while the container renders
  `\n`. Identical 64 guids, identical content, two bytes apart. A raw
  byte-compare called that drift on every cycle: a needless R2 write every 15
  minutes plus a recurring finding, and a ping-pong risk against whatever host
  path wrote the CRLF. Caught only by running the check against production;
  the mocked tests all passed.
- **The loop is deliberately asymmetric.** `podcast_feed` catches its own DB
  error and returns a _valid zero-item feed_. A convergence loop that trusted
  every render would publish that and wipe the podcast off Apple/Spotify —
  turning a staleness bug into an outage. The reconciler grows a feed freely but
  refuses to remove more than `media_feed_reconcile_max_shrink` items (default 5) in one pass, leaving the published feed untouched and escalating instead.

A render can also fail a level below "zero items": the feed route itself can
answer with a non-2xx status — `storage_public_url` unset 503s both routes,
and a missing `site_url` raises, which the app's generic exception handler
turns into a 500. That response body is not a feed (it's an `HTTPException`
detail or a 500 handler's JSON envelope), so `_fetch_rendered_feed` checks the
status code and treats a non-2xx the same as "nothing to publish" — every
caller used to upload that error body to R2 as the feed itself, whichever
route hit it first. The two callers diverge on purpose: the event-coupled
rebuilds (`rebuild_podcast_feed`/`rebuild_video_feed`) just skip the upload,
same as an unreachable worker, since they already swallow every failure
silently and the reconciler is the backstop. `reconcile_feed` does not stay
quiet — a non-2xx response means the _route_ is broken, which is strictly
more actionable than "nothing changed" (an unreachable worker), so it refuses
to publish and reports through the same escalation path a collapsed render
uses (`media_feed_render_collapse`), with the HTTP status in the finding body
in place of an (invented) item count.

Findings follow the `media_reconciliation` fail-loud contract — a self-heal that
stayed quiet would hide the upstream regression:

| Finding                      | Severity | Route        | Meaning                                                                                                             |
| ---------------------------- | -------- | ------------ | ------------------------------------------------------------------------------------------------------------------- |
| `media_feed_drift`           | `warn`   | Discord, 6h  | Feed had drifted and was republished. An upstream rebuild was dropped.                                              |
| `media_feed_render_collapse` | `error`  | Telegram, 2h | Republish **refused** — either the render collapsed (renderer/DB broken) or the feed route itself returned non-2xx. |

A drift where every episode and its media file already matched, and only the
text around them moved, records `media_feed_drift` at `info` and is not sent. A
post edit or a deploy that changes how the feed renders causes it, not a dropped
rebuild.

The same commit also gave `media_distribute` the podcast lane's long-missing
`rebuild_video_feed` call after a long-form delivery (shorts excluded — no RSS
surface). That is defense-in-depth for latency, not correctness: the watchdog is
what guarantees convergence.

> **Known residual — the public proxy caches.** `web/public-site/app/podcast-feed.xml/route.ts`
> sets `revalidate = 3600` plus `Cache-Control: max-age=3600, stale-while-revalidate=86400`.
> So even a correct R2 rebuild takes up to an hour to reach
> `www.gladlabs.io/podcast-feed.xml`, and a CDN edge may serve up to 24h stale.
> This is why the public feed can still lag R2 right after a reconcile. Not
> changed here — shortening it is a deploy-side cost/freshness call, not a
> pipeline fix.

### Delivered-episode integrity: ask the bucket (2026-09-28, poindexter#1086)

`media_reconciliation` re-uploads a delivered (`cloudflare_r2`) episode whose
object has vanished. It uses the durable local render, so there is no
re-render and no Gate-2 re-entry. Until this fix it decided "vanished" from an
unauthenticated HEAD on the public URL
(`{storage_public_url}/podcast/v2/{post_id}.mp3`), fired for every scanned
post at once. The public `*.r2.dev` URL is rate-limited, so a throttled burst
read as data loss.

Measured in the worker's Loki logs from 2026-09-10 to 09-28 (1,718 cycles):

- **39 cycles each read 18–64 delivered episodes as "R2-lost".** At the
  worst, on 09-28, that was 64 of the 65 delivered episodes. The objects were
  in the bucket: the next clean cycle read them all present again, and the
  only uploads in between were the throttled cycles' own re-uploads.
- Each of those cycles re-uploaded up to three of the newest episodes (the
  per-cycle cap). That came to **89 uploads of 19 episodes**, two of them 17
  times each, and it was still happening on the day of the fix. None caused a
  re-render: when a local render was missing, the re-dispatch fallback was
  stopped by its caps.
- `missing_podcast` (no row at all) held at 9–10 through every one of those
  cycles. Only the delivered verdict was hit, never the no-row one.

The decisions:

- **A public miss is only a suspicion, and the bucket decides.** A delivered
  episode whose public HEAD fails is re-asked with
  `R2UploadService.object_size`, the authenticated S3 `HeadObject` the video
  mirror uses. There are three answers:
  - a size means present, so nothing happens;
  - `None` means gone, so the episode is re-delivered;
  - `ObjectStoreUnavailable`, or any other error, means unverified. The
    episode is skipped this cycle, never re-delivered, and never counted as
    R2-lost.

  An episode counts as lost only when the store itself answers "no such key".

- **The public HEAD stays as the first filter.** A clean cycle sends no
  authenticated HEADs, since only misses are re-asked. The public HEAD alone
  still drives the #560 row-stamp pass, where a false negative only delays a
  stamp.
- **One HEAD at a time, and the first error ends the asking for that cycle.**
  Every remaining HEAD would fail the same way, which is the video mirror's
  rule too. A store that can't be reached costs one timeout, not one per
  episode.
- **Visible, not silent.** Whenever the public HEAD missed a delivered episode,
  the job logs one line per cycle, of the form
  `public HEAD failed for N delivered podcast(s); the bucket has N, …`.
  `r2_lost_podcast` and `unverified_podcast` are now part of the job's metrics.

A read-only dry run of the fixed decision path ran against prod on 2026-09-28:
real rows, real HEADs, no writes. It scanned 121 posts, 65 of them with a
delivered episode. An authenticated HEAD on each of the 65 found every one
present, in 7.5 s one at a time.

### Sizes the row-stamp never knew (2026-12-23)

The feed takes each `<enclosure length>` from `media_assets.file_size_bytes`.
`media_reconciliation`'s row-stamp pass learns a file is in the bucket from a
public HEAD and writes the URL, but never the size. On 2026-12-22 the feed
listed `length="0"` for 21 of its 100 episodes: every one a row stamped on
2026-06-03/04, each for a file of about 3 MB that had been in the bucket the
whole time.

The job now has a pass after the stamp: for each delivered
(`storage_provider = 'cloudflare_r2'`) podcast row with no size it asks the
bucket (the authenticated HeadObject the integrity check uses) and writes the
answer. Oldest first, at most `podcast_size_backfill_cap_per_cycle` (25) a
cycle, `0` to turn it off. A row whose re-render is waiting for review is
`local` and is skipped: its file is not the one at the delivery key. The count
is the job's `sized_podcast` metric. The feed's copy in the bucket follows on
the next `media_feed_reconciliation` pass.

### The video feed's copy in the bucket (shipped 2026-09-27 — poindexter#1085)

The June 2026 cutover (#1460) left one duty behind. It made `media_distribute` the only video
distributor, but it only uploaded to YouTube. The video RSS feed gives each
approved, published long-form video an enclosure built from `media_assets.url`,
falling back to `video/{post_id}.mp4`. Everything that used to write that key
was post-keyed: the retired `_regen_video`, and `publish_service`'s
publish-time upload (itself dead and retired in #4086). From #1460 on, renders
were task-keyed (`{task_id}.mp4`, `storage_provider='local'`, `url=''`), so
nothing wrote the key or stamped the URL. Every long-form video approved since
then shipped a dead enclosure. The podcast lane never had this gap:
`podcast_distribute._deliver_podcast` uploads the MP3 and stamps its URL.

Measured 2026-09-25 and re-checked 2026-09-27:

- The feed had 69 items and **11 enclosures returned 404**, all task-keyed
  renders published 2026-06-23 to 09-15.
- 13 feed items had no stamped URL: those 11, plus 2 whose key did resolve,
  but to a pre-cutover render of another size (61.7 MB and 5.4 MB, against
  rows recording 39.2 MB and 46.4 MB).
- Of the 11, **6 still had their local render** (41–97 MB). **5 did not.** The
  oldest file left in the video dir is from 2026-08-02.
- A dry run of the new pass against prod on 2026-09-27 (the real query and
  real HEADs; writes recorded, not executed) chose exactly that: upload 6
  (420 MB), park 5 as `source_missing` and the 2 as `mismatch`, and raise one
  finding for the 7.

**The fix is a mirror pass in `media_distribute`** (`services/video_r2_mirror.py`),
the video twin of `_deliver_podcast`. It uploads the render to
`video/{post_id}.mp4` and stamps `url` + `storage_provider='cloudflare_r2'`.
The decisions:

- **It is its own pass, keyed on state.** It is not a step inside the YouTube
  pass (pass 3), because pass 3 selects `dispatched_at IS NULL` and never
  revisits a row once YouTube lands. An upload that failed after a YouTube
  success could never be retried there, and the backlog (all dispatched
  months ago) was invisible to it. The mirror selects "feed items with no
  stamped URL" using the feed's own gates. A test compares the two queries
  gate by gate. So the pass retries its own failures, and it clears the
  backlog on its first cycle after deploy. There is no backfill
  script.
- **The key is `video/{post_id}.mp4`, unversioned.** It is the key the feed's
  fallback already advertised, and the key all 59 pre-cutover rows were stamped
  with. So the URL a subscriber already holds for a dead item starts resolving
  where it is, and the rendered feed doesn't change when the stamp lands. No
  republish is needed. There is no `cdn_ver` as podcast has, because a post
  holds one long-form video (`uniq_media_assets_post_video_type`) and the
  object is written once. The key is now spelled in one place,
  `r2_upload_service.video_episode_key`, which the feed and the mirror both call.
- **It checks the bucket before uploading, with an authenticated HEAD.**
  `R2UploadService.object_size` sends an S3 `HeadObject` rather than hitting the
  rate-limited public URL. It returns a size, "absent", or raises
  `ObjectStoreUnavailable`. An object matching the render's size is only
  stamped, so there is no 100 MB re-upload. A different object under a present
  render is replaced with the approved one, since that render is what the
  operator reviewed at Gate 2. A store that can't answer ends the pass for
  that cycle; it never counts as "absent".
- **Rows it can't deliver are parked, not retried every cycle.** When the
  render is gone, the pass writes `media_assets.metadata->'r2_mirror'`
  (`source_missing`, or `mismatch` when the key holds another file) and
  re-checks the row every `video_r2_mirror_recheck_hours` (24). A render
  restored to its `storage_path` is picked up with no flag to clear. One
  `video_r2_mirror_blocked` finding (Discord) fires per newly blocked set,
  never per cycle. The finding lists the recovery options:
  - restore the render (YouTube Studio can download the approved upload);
  - drop the item from the feed with `poindexter media reject <post> video`;
  - re-render. That means deleting the `video` row first, and the new render
    inherits the existing approval.
- **The upload runs off the event loop.** `upload_to_r2` now runs the boto3
  transfer in `asyncio.to_thread`, for every caller. The measured uplink is
  ~10 MB/s, with 20–54 s stalls on 5 MB podcasts. A 97 MB video on the loop
  would stall the worker's `/api/health` long enough for the brain to restart
  the worker mid-upload.
- **`video_short` is not mirrored, by choice.** Shorts go to YouTube Shorts and
  have no RSS surface, so a copy in the bucket would have no reader.
- `video_r2_mirror_enabled` (default `true`) turns the pass off for an install
  that doesn't publish the video feed. The pass also runs only while
  `media_pipeline_trigger_enabled` is on, like the rest of `media_distribute`.

**Still open:** `media_reconciliation` treats video presence as "has a `video`
row" and never HEADs video objects. Nothing checks whether a delivered video's
object is still there, which the podcast lane does with
`podcast_delivered_gone`. A video twin should decide "gone" the way the podcast
check does since poindexter#1086: an authenticated `object_size`, never the
public URL ("Delivered-episode integrity", above). The stamped URL keeps the
object in `media_orphan_sweep`'s keep-set, so that sweep won't delete it.

## What the Stage-1 snapshot may NOT decide (2026-08-10)

Stage 1 persists `podcast_script` + `podcast_intro_audio_path` into
`pipeline_versions.task_metadata`, and Stage 3 replays them **days later**. That
gap makes the snapshot a poor place to freeze anything that can change or expire
in between — two live bugs proved it on the same episode:

- **The sting went missing.** Task `69c3fb56` was scripted 2026-08-06, the
  operator pinned `podcast_sting_file_path` on 08-07, and the episode rendered
  08-10 — replaying the empty 08-06 snapshot and shipping dry while the curated
  theme sat readable on disk. Generated stings fail the same way from the other
  end: they snapshot a `/tmp/tmpXXXX.wav` that no longer exists at render.
  **Fix:** `podcast_sting_mixer.resolve_sting_path` treats the snapshot as the
  _first choice only_ and falls back to the curated `podcast_sting_file_path` at
  render time, where it is a durable show-wide constant. The old code also
  skipped the mix **silently** when the path was empty; an unusable-but-expected
  sting now raises a `podcast_sting_missing` finding.
- **The episode name was said twice.** `_build_intro` announces
  `"Welcome to {show}. Today's episode: {title}."`, and the script model — handed
  `ARTICLE TITLE:` — opened with its own greeting or a bare title echo on 3 of
  the 4 episodes rendered 08-06..08. **Fix:** a prompt rule in
  `skills/content/podcast/SKILL.md` (soft) plus `dedupe_episode_title` (the
  guarantee), applied both where the intro is prepended and again in
  `podcast.render`, so the already-persisted backlog self-heals on re-render
  instead of stuttering forever behind a generator-only fix.

The general rule: **anything Stage 3 can resolve for itself, Stage 3 should
resolve** — a Stage-1 snapshot is for content, not for configuration or paths.

The same rule retired Stage 1's own Speaches read of the script (2026-09-25).
`generate_media_scripts` synthesized `podcast_script` into a `{task}_tts.mp3`
and froze its path into `task_metadata`, but no loader ever read it:
`podcast.render` always synthesizes the episode here, and each video lane
renders its own narration in Stage 2. By then there were 70 such files (392 MB),
and the read was the slowest step in the stage (334 s of a 581 s run, against a
600 s node-timeout floor that never counted it).

### Two producers, one contract (2026-08-11)

There are **two** podcast producers, and polish added to one silently skips the
other. `PodcastService.generate_episode` (manual regenerate — `POST` via
`routes/podcast_routes.py`, the `generate_podcast_episode` wrapper) is not the
Stage-3 graph, so every feature added to `podcast.render` has to be mirrored or
the console button quietly produces a lesser episode. This has now happened
twice: the per-medium CTA (fixed by `_append_podcast_cta`) and the intro sting
(fixed by `_maybe_mix_sting`). Both were invisible — the regenerate returned
success and the file looked fine.

The manual path differs from the graph in one deliberate way: it has no Stage-1
snapshot, so it asks `resolve_sting_path(None, …)` and always lands on the
curated show theme. A per-episode _generated_ sting belongs to the pipeline run
that made it, and its temp path would be long gone by the time an operator hits
regenerate.

Two ordering constraints there are load-bearing, both marked in the code:

- the mix runs **before** `_record_episode_asset`, which stamps
  `media_assets.duration_ms` / `file_size_bytes` straight off the returned
  `EpisodeResult` — mix afterwards and the row describes the dry cut forever;
- the mixed temp file is installed with `shutil.move`, **not** `os.replace`:
  the mix lands in a tempdir on a different mount from the podcast volume,
  where `os.replace` raises `EXDEV`.

When adding the next bit of podcast polish, grep both producers.

## One episode per post (shipped 2026-07-17 — #884)

The June 2026 cutover (#1460) gave the **video** lane a one-asset-per-post invariant
(`uniq_media_assets_post_video_type` + a conflict-aware recorder + a link-time
prune + `DISTINCT ON` delivery). The **podcast** lane was its unfinished twin —
`record_media_asset` only upserted the video family, so `type='podcast'` fell
through to a plain `INSERT`:

- `PodcastService.generate_episode(force=True)` / `POST /podcast/generate/{post_id}`
  re-INSERTed a fresh post-keyed `{post_id}.mp3` row on every regen.
- Cross-path duplicates compounded it: the Stage-3 `podcast.persist` atom writes
  a **task-keyed** `{task_id}.mp3` row (`post_id=NULL`, linked later), while
  `PodcastService` writes a **post-keyed** `{post_id}.mp3` row — two rows, two
  files, one post.

Because `podcast_distribute`'s approved-undispatched query joined
`media_assets` on `(post_id, type='podcast')` with **no newest-row filter**, a
post with duplicate rows returned one row per duplicate; the deliver loop
uploaded **each** render to the same deterministic key
`podcast/{cdn_ver}/{post_id}.mp3` in a single cycle (last-write-wins,
non-deterministic which render went live on Apple/Spotify), and `_STAMP_URL_SQL`
stamped **all** the post's podcast rows. Observed in prod at fix time: **30
redundant podcast rows across 29 posts; 27 of those posts already approved +
dispatched** — the stale-render-to-feed path had fired, not merely a latent risk.

The fix brings podcast to full video parity:

1. **Recorder** — `record_media_asset` now selects a `_PODCAST_UPSERT_CONFLICT`
   `ON CONFLICT (post_id, type) … DO UPDATE` clause for a post-keyed podcast row,
   so a regen refreshes the existing row instead of duplicating.
2. **Migration** (`*_dedup_podcast_media_assets_and_add_unique_index.py`) — backs
   up the redundant rows to `media_assets_dedup_backup`, deletes all-but-newest
   per post (`created_at DESC, id DESC` — the same "newest render" rule delivery
   uses), then creates the partial unique index
   `uniq_media_assets_post_podcast_type` `(post_id, type) WHERE post_id IS NOT
NULL AND type='podcast'` — the target the recorder's `ON CONFLICT` infers
   against. Delete-before-create ordering, one transaction; idempotent.
3. **Distributor** — `podcast_distribute` Pass 1 gains the same link-time guard:
   before back-stamping a task-keyed render, `_EXISTING_PODCAST_SQL` checks the
   post doesn't already hold a podcast asset; if it does, the orphan render row is
   pruned (`_PRUNE_ORPHAN_SQL`) and a `duplicate_podcast_asset` finding is emitted
   (self-heal, not silent). The approved-undispatched query gains
   `DISTINCT ON (post_id) … ORDER BY post_id, created_at DESC` so delivery
   collapses to the single newest render even if a duplicate ever slips through.

Contract tests: `test_media_asset_recorder` (podcast `ON CONFLICT` shape),
`test_podcast_distribute` (link-guard prune + `DISTINCT ON`), and the real-DB
`tests/integration_db/test_dedup_podcast_media_asset` (unique guard blocks a 2nd
row; recorder upsert is idempotent against the real index; migration de-dups +
backs up losers). Closes [Glad-Labs/poindexter#884](https://github.com/Glad-Labs/poindexter/issues/884).

## Re-rendering a delivered episode (2026-12-22, poindexter#1090)

A post holds one podcast `media_assets` row and one `media_approvals` row.
Rendering an episode again (`POST /api/podcast/generate/{post_id}`, or any
caller of `PodcastService.generate_episode` for a post whose episode is already
out) used to overwrite that row with the new file's size and duration and blank
its `url`, while the approval stayed approved and dispatched. Nothing delivered
the new file, so the feed served the old audio under the new file's `length`
and `itunes:duration`. On 2026-09-28, 21 of 25 such episodes had a bucket
object whose size disagreed with their row. The rows were repaired that day
(`scripts/repair_podcast_rows_to_delivered.py`); the path that produced them
stayed open.

The rule: **a re-render goes back through review, and the delivered episode is
not replaced until that review passes.** `services/podcast_rerender.py` holds
it:

| Step              | What happens                                                                                                                                                                                              |
| ----------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Render recorded   | The delivered facts (`url`, size, duration, `storage_provider`, `dispatched_at`) are copied into `media_assets.metadata['delivered']` first. Then the row takes the new file's facts, with `url` empty.   |
| Sent to review    | The approval goes back to `pending`, its grade is cleared so the new file is graded, and the operator is pinged. The asset's `storage_provider` becomes `local`.                                          |
| While it waits    | The feed lists the episode from the copy, whatever the approval status. The bucket still holds the delivered file, so the feed and the bucket agree, and a slow review leaves no gap in Apple or Spotify. |
| Approved          | Nothing changes for listeners until `podcast_distribute` uploads the new file to the same key. That write stamps the row and drops the copy.                                                              |
| Rejected          | `media_approval_service.decide` restores the row from the copy and returns the approval to approved and dispatched. The operator rejected the new file, not the episode.                                  |
| Re-rendered again | The first copy is kept. It describes the bucket, and the bucket has not changed.                                                                                                                          |

Three consequences worth knowing:

- **Every render recorded on this path is sent to review**, including a first
  one. `podcast_distribute` seeds approvals too, but only while
  `podcast_pipeline_trigger_enabled` is on, and it never reopens an approval
  that was already decided. A rejected episode that is re-rendered therefore
  returns to the queue.
- **If the copy cannot be taken, the render is not recorded.** Recording it
  would reproduce the fault. The audio file is still on disk.
- **A rejected re-render does not show on the "Why media was rejected" panel.**
  That panel counts rows whose status is `rejected`, and this row goes back to
  `approved`. The rejection stays readable on the row (`decided_by`, `notes`,
  `reject_reason`) with the note "re-render rejected; delivered episode kept".

`storage_provider = 'local'` on a held row is what keeps the bucket watchdog
("Delivered-episode integrity", above) from treating the unreviewed file as the
delivered one and re-uploading it if the bucket object went missing.

The feed's episode query is the module constant `_FEED_EPISODES_SQL` in
`routes/podcast_routes.py`. `tests/integration_db/test_podcast_rerender_sql.py`
runs it, the real upsert and every statement above on real Postgres.

## How a podcast is graded (2026-09-18)

Three mechanisms grade an episode, and **none of them is the `qa.*` rail system
that grades the article**. The post is graded by `qa.aggregate` in block 4 of
`canonical_blog`; `generate_media_scripts` runs later in block 6, so the podcast
script is never graded as text, and no `qa_gates` row matches audio or podcast —
the whole advisory / `required_to_pass` machinery is out of the picture here.

| Where                                  | What it measures                                                                                            | Can it block?                                             |
| -------------------------------------- | ----------------------------------------------------------------------------------------------------------- | --------------------------------------------------------- |
| `qa.audio` (in-graph, Stage 3)         | silence segments ≥ `media.qa.audio.max_silence_s`; clipping / inaudible dBFS; duration vs script word-count | **No** — fail-soft by design, emits findings              |
| Gate-2 Layer 1 (`evaluate_podcast`)    | file size, duration, silence ratio                                                                          | **Yes** — `status='rejected'`, `decided_by='auto:layer1'` |
| Gate-2 Layer 2 (`_run_podcast_layer2`) | full-episode Whisper transcript judged against `posts.content`                                              | No — advisory, emits `podcast_faithfulness_low`           |

### The five holes this section exists to record

Each was measured on prod before it was fixed; the numbers are the point, not
the code.

1. **The judge was the writer.** `podcast_script_model` and
   `media.podcast.faithfulness_model` were both
   `ollama/gemma-4-31B-it-qat:latest`. Across 21 scored episodes the self-grade
   never went below 92 and hit exactly 100 fifteen times — while the operator
   was independently rejecting episodes that scored 100.
   `_resolve_faithfulness_model` now refuses a judge whose normalized id
   matches the writer's, falls back to `ragas_judge_model`, and emits
   `media_judge_is_writer` so the override is visible. Comparison is
   prefix-normalized: `gemma-4-31b` and `ollama/gemma-4-31b` are one model
   (see [cost-logs-model-identity.md](cost-logs-model-identity.md)).

2. **An unmeasured episode was stamped 100.** `score = l2_score if … else 100.0`
   meant a transcription failure, an unparseable judge reply and a genuinely
   perfect episode were identical on the row — 12 of 39 evaluated podcasts sat
   at 100 with nothing having read them. `quality_score` is now NULL in that
   case, `quality_signals.layer2_unavailable_reason` names the failing step
   (`no_judge_model` / `judge_is_writer` / `no_source_body` /
   `transcribe_error` / `transcribe_failed` / `empty_transcript` /
   `judge_dispatch_error` / `judge_unparsed`), and a `media_layer2_unavailable`
   finding routes. A deliberately `disabled` Layer 2 emits nothing — that is a
   choice, not a failure. The video lane had the identical bug and got the
   identical fix.

3. **`qa.audio` had no reader.** The atom produced `audio_qa_result`, the
   channel was declared on `PipelineState`, the checks ran on every episode —
   and the only trace that survived the graph was a findings row. `podcast.persist`
   now stamps the podcast lane onto `media_assets.metadata->'audio_qa'` and
   `media_quality_service._fetch_render_audio_qa` folds it into
   `quality_signals.render_audio_qa`, so the render-time measurements (silence
   positions, mean/max dBFS — none of which Gate-2 re-derives) reach the
   surface the operator reviews. **Surfacing only, deliberately:** 23 shipped
   episodes carry a long-silence finding and the operator approved them, so
   promoting the measurement straight to a gate would start rejecting work that
   is currently acceptable. Graduating it is a separate, evidence-led decision.

4. **Every finding routed to nowhere.** No `findings.audio_*` /
   `findings.podcast_*` policy existed, so all of them inherited
   `findings.default.delivery = log_only`, which is deliberately inert: 74
   long-silence findings (23 on shipped episodes) and every faithfulness result
   reached `audit_log` and told nobody for three months. All eight kinds now
   carry an explicit Discord policy (routine ops, never Telegram, per
   `feedback_telegram_vs_discord`). The cooldown matters more here than
   elsewhere — the `dedup_key` carries the task/post id, so every episode is a
   fresh fingerprint and dispatcher dedup structurally cannot collapse a batch
   (see [findings-routing.md](findings-routing.md)).

5. **Auto-approve silently disabled grading.** `_evaluate_and_notify` was
   called only from `record_pending`'s Tier-3 branch, so flipping on a niche
   `auto_approve` or earned autonomy turned OFF Layer 1 and Layer 2 for that
   niche rather than only skipping the human step — the file shipped with
   `quality_score` NULL and nothing had looked at it. Every tier now runs the
   eval; only the Discord ping stays gated on `pending`. Auto-approve is a
   statement about trusting content judgment, not a licence to ship a 0-byte
   render, so `_LAYER1_REJECT_SQL` can overturn an `auto:*` decision — and its
   `CASE WHEN status = 'pending' OR decided_by LIKE 'auto:%'` guard means it can
   never overturn an operator's, while the quality columns are written either
   way so a human-decided row still records what was measured.

### What is still open

- **The grade and the operator disagree.** Three episodes in the 60 days to
  2026-09-18 were rejected by operator carrying scores of 100, 92 and 100.
  Whatever made those unshippable, nothing in this stack measures. Fix 1 should
  move the numbers; if a real judge still reports ~100 on an episode the
  operator rejects, the missing signal is a new rail, not a threshold.
  It was not only podcasts: in the 45 days to 2026-10-18 the operator rejected
  10 of 19 Shorts and 24 of 29 long videos, most graded 95-100, and **not one
  rejection said why**. Since then a rejection records a reason code
  (`media_approvals.reject_reason`, from the `media_reject_reasons` setting:
  voice, visuals, captions, hook, pacing, facts, title, topic, other) plus an
  optional note. The console's Reject opens those as chips (the inbox and Media
  page buttons open the drawer on them rather than rejecting blind),
  `poindexter media reject --reason <code>` takes one, and `decide()` refuses a
  code the setting does not list. The Pipeline board's "Why media was
  rejected" panel counts them. Those reasons are what a new rail, or
  earned-autonomy auto-approval, has to be checked against: earned autonomy
  today counts successful uploads, not the operator's calls.
- **Layer 1 has never fired.** Zero `auto:layer1` rows on any podcast. Its
  thresholds (30s, 50% silence, 10KB) are loose enough to only catch a
  catastrophically broken render, which is the intent — but it means Layer 1 is
  unproven in production, not proven safe.
- **The script is ungraded as text.** The only content check is the
  post-hoc transcript comparison at Gate-2. A rail on `podcast_script` before
  the TTS spend would be cheaper and earlier.
