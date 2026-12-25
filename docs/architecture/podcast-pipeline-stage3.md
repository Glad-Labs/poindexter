# Podcast Pipeline — Stage 3 (`podcast_pipeline`)

**Status:** Podcast lane (§3 DISPATCH → STAGE 3 → DISTRIBUTE → FEED) **implemented
2026-06-12**, dormant behind `podcast_pipeline_trigger_enabled` (default off). The
video-side consolidation (drop `video_long`, reconciliation re-dispatch, delete the
backfill jobs) **shipped 2026-06-17 as the attended two-PR change #1460 — see §11**
(closes #573, #668, #569).
**Epic:** [Glad-Labs/poindexter#689](https://github.com/Glad-Labs/poindexter/issues/689) (media_pipeline redesign).
**Deviation from #689:** the approved `video-pipeline-redesign.md` keeps podcast as a
parallel branch inside the single `media_pipeline` graph. This design **splits podcast
into its own isolated Stage-3 graph_def** (`podcast_pipeline`) with its own dispatcher
and distribute lane, for hard process-level isolation from the video render lane (a
video-render crash can never touch podcast production). Operator decision, 2026-06-11.

---

## 1. Problem (the regression this fixes)

Podcasts stopped appearing on Spotify ~2026-05-28. Root cause: the podcast RSS feed
gates episodes on `media_approvals(medium='podcast', status='approved')`, but the
current producer (`media_reconciliation` watchdog) writes `media_assets` rows **without
ever seeding `media_approvals`**. The legacy `backfill_podcasts` job that _did_ seed
approvals is dead-on-arrival — the watchdog drops the MP3 on local disk first, so
`PodcastService.episode_exists()` is true and backfill skips before calling
`record_pending`. Net: every podcast generated since 2026-05-28 sits in R2, invisible to
the feed. Video (YouTube) is stalled by the identical seam — `media_approvals` for
`video`/`video_short` is equally frozen at 2026-05-28.

`media_assets` is the canonical file registry (#161). The fix makes podcast production a
first-class atom pipeline that writes `media_assets` **and** seeds `media_approvals`,
and repoints the feed at `media_assets` so it stops depending on a fragile local-disk
scan.

## 2. Goal & principles

- **Composable graph_def, not cron.** Podcast render/QA/persist run as atoms in a
  `podcast_pipeline` graph_def under `TemplateRunner`, with `atom_runs` observability —
  mirroring `canonical_blog` (#355) and `media_pipeline` (#689).
- **Hard isolation from video.** Own graph, own dispatcher, own distribute job, own
  dispatch marker. Podcast ships to Spotify while videos are rejected/regenerated, and
  a video-graph failure cannot halt podcast production.
- **`media_assets` is the single source of truth.** Both production and the feed read
  it. No local-disk episode scan.
- **Human approval, per-asset.** Podcast seeds its own `media_approvals` row via
  `record_pending` (auto-approve tiers apply). Reject → regenerate in isolation.
- **DB-first config.** Per-medium CTA, voice pool, all tunables in `app_settings`.
- **Flip live.** No cutover flag; `media_reconciliation` stays as the re-dispatch net.

## 3. Stage-3 flow

```
STAGE 1 — canonical_blog (existing)
  produces & persists podcast_script (+ intro-sting path, #690) in
  pipeline_versions.task_metadata
          │  Gate 1 (blog approve → publish) — existing
          ▼
DISPATCH — dispatch_podcast_pipeline (NEW job, every 5 min)
  eligible = task status in (approved, published)
           AND persisted podcast_script
           AND podcast_dispatched_at IS NULL
  claim (stamp podcast_dispatched_at) → run podcast_pipeline
          ▼
STAGE 3 — podcast_pipeline (NEW graph_def)
  podcast.load_script → podcast.render → qa.audio → podcast.persist → END
          ▼
DISTRIBUTE — podcast_distribute (NEW job, every 10 min)
  1. link: resolve post via posts.metadata->>'pipeline_task_id', back-stamp media_assets.post_id
  2. seed: record_pending(medium='podcast') for any podcast asset lacking an approval  ← heals backlog
  3. deliver (on approved): ensure R2 upload at podcast/v2/{post_id}.mp3 → rebuild podcast/feed.xml on R2 → record_dispatched
          ▼
FEED — GET /podcast-feed.xml (Next.js) → R2 podcast/feed.xml
  worker /api/podcast/feed.xml now reads media_assets ⋈ media_approvals(approved)

SAFETY NET — media_reconciliation
  drift detected (published podcast-wanting post, no asset) → re-dispatch podcast_pipeline
  (clear podcast_dispatched_at, capped attempts); keep drift alert. No inline regen.
  delivered episode whose object the BUCKET says is gone (authenticated HEAD, not the
  public URL — see "Delivered-episode integrity" in §4) → re-upload the durable local
  render; a store that can't answer → unverified, asked again next cycle.
```

> **Interim self-healing seed (shipped 2026-06-14, ahead of §11).** Until the
> §11 re-dispatch refactor lands, `media_reconciliation._record_media_asset`
> seeds the per-medium `media_approvals` gate inline (via `_seed_approval_gate`
> → `record_pending`, idempotent + non-fatal) for **every** stamped podcast /
> video asset. This closes the freeze vector directly: the watchdog can no
> longer stamp a `media_assets` row without also entering the asset into the
> approval queue — regardless of whether `podcast_distribute` is dormant. It's
> the durable fix for the 2026-05-27→06-13 Spotify/Apple freeze
> (`feedback_approval_gate_all_media`).

## 4. Components

### New files

| File                                           | Purpose                                                                                                                                                                                                                                                                                       |
| ---------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `services/podcast_pipeline_spec.py`            | `PODCAST_PIPELINE_GRAPH_DEF` (pure data, no heavy imports).                                                                                                                                                                                                                                   |
| `modules/content/atoms/podcast_load_script.py` | `podcast.load_script` — load `podcast_script` + intro path from `pipeline_versions.task_metadata` by `task_id`.                                                                                                                                                                               |
| `modules/content/atoms/podcast_render.py`      | `podcast.render` — TTS full read (via `PodcastService.synthesize`) + intro sting + **podcast CTA** outro → temp MP3 + `podcast_duration_s`.                                                                                                                                                   |
| `modules/content/atoms/podcast_persist.py`     | `podcast.persist` — durable move + `record_media_asset(type='podcast', task_id, post_id=None, duration_ms)`.                                                                                                                                                                                  |
| `services/jobs/dispatch_podcast_pipeline.py`   | `DispatchPodcastPipelineJob` — mirror of `DispatchMediaPipelineJob`, own `podcast_dispatched_at` claim, `thread_id=podcast-{task_id}`.                                                                                                                                                        |
| `services/jobs/podcast_distribute.py`          | `PodcastDistributeJob` — link → seed `record_pending` → R2 upload + feed rebuild on approval.                                                                                                                                                                                                 |
| `services/jobs/media_feed_reconciliation.py`   | `MediaFeedReconciliationJob` (2026-07-18) — 15-min convergence watchdog: renders each RSS feed, diffs it against the published R2 object, republishes on drift. Refuses a collapsed render. See "Feed reconciliation — state, not events" below.                                              |
| migration `*_podcast_pipeline_stage3.py`       | **As shipped:** add `pipeline_tasks.podcast_dispatched_at`; seed `podcast_pipeline` graph_def. (The `video_long`→`video` backfill was deferred to §11, which reuses the existing `media_pipeline_dispatched_at` marker rather than adding a separate `video_dispatched_at` column — see §11.) |

### Changed files

> **Legend:** ✅ shipped with the podcast lane (2026-06-12) · ✅ (#1460) shipped
> in the attended video-side cutover (2026-06-17, §11). The former ⏸ rows did not
> ship in the podcast PR but landed in #1460.

| File                                                  | Change                                                                                                                                                                                                                                           |
| ----------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| ✅ `services/podcast_service.py`                      | Add a pure `synthesize(script, *, output_path=None, key="") -> (path, duration)` alongside `generate_episode` (reuse, don't duplicate TTS).                                                                                                      |
| ✅ `routes/podcast_routes.py`                         | `podcast_feed` reads `posts ⋈ media_assets(type='podcast') ⋈ media_approvals(podcast,approved)`; drop the `episodes_on_disk` scan; enclosure/length/duration from the asset row. Add `limit`/`offset` to `/episodes` (closes #746 podcast part). |
| ✅ (#1460) `modules/content/atoms/media_persist.py`   | `_TARGETS` writes `video` (+ `video_short`), not `video_long`.                                                                                                                                                                                   |
| ✅ (#1460) `services/jobs/dispatch_media_pipeline.py` | Unchanged — already keys off `media_pipeline_dispatched_at`, which reconciliation now NULLs to re-dispatch.                                                                                                                                      |
| ✅ (#1460) `services/jobs/media_distribute.py`        | Identity `_TYPE_TO_MEDIUM`; join `mas.type = ma.medium`; `DISTINCT ON` dispatch de-dup (PR1) + a link-time guard that skips a second render for an already-covered post (`duplicate_video_asset` finding).                                       |
| ✅ `modules/content/atoms/media_render_narration.py`  | Each video lane renders its OWN narration audio (own script + `media.cta.video` / `media.cta.video_short` outro) via the shared `_narration_render` helper — no shared base narration. Shipped #689. (§6)                                        |
| ✅ (#1460) `services/jobs/media_reconciliation.py`    | Video drift re-dispatches Stage-2 (`_redispatch_video` clears the marker, capped by `media_pipeline_redispatch_count`); `_regen_video` removed. Podcast `_record_media_asset` + drift alert kept.                                                |
| ✅ `services/settings_defaults.py`                    | Seed `podcast_pipeline_trigger_enabled` (+ caps) and `media.cta.{podcast,video,video_short}`.                                                                                                                                                    |
| ✅ `plugins/registry.py`                              | Register `dispatch_podcast_pipeline` + `podcast_distribute` (2026-06-12). Deregister `backfill_podcasts` + `backfill_videos` from `_SAMPLES` + pyproject entry-points (#1460).                                                                   |

### Deletions

- ✅ (#1460) `services/jobs/backfill_podcasts.py` + `services/jobs/backfill_videos.py` deleted (closes #668). Their shared YouTube payload helpers (`_build_youtube_description` / `_parse_seo_keywords`) were extracted to `services/jobs/youtube_payload.py` in PR1 first.
- ✅ (#1460) type-valued `video_long` strings dropped (recorder mime map, `cli/posts.py`, `video_routes` feed query, reconciliation read-side; closes #573, #569). State channels `video_long_script` / `long_video_path` untouched.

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
> finding (§11) recommends. The video feed kept listing 69 items while 64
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

## 5. Vocabulary

End-state (shipped #1460): `media_assets.type ∈ {podcast, video, video_short}`;
`media_approvals.medium` identical. No `video_long`.

**Correction (2026-06-12, from prod data):** `video_long` is NOT 2 stray rows — it
is **10 linked rows, all with a sibling `video` row for the same post**, written by
a _second active producer_. Two producers + two distributors are keyed off the two
names today:

| Producer                   | writes `media_assets.type` | path key        | distributor                            |
| -------------------------- | -------------------------- | --------------- | -------------------------------------- |
| `media.persist` (pipeline) | `video_long`               | `{task_id}.mp4` | `media_distribute` (CASE → video_long) |
| `media_reconciliation`     | `video`                    | `{post_id}.mp4` | `backfill_videos` (disk scan)          |

`media_distribute`'s old join `mas.type = CASE ma.medium WHEN 'video' THEN 'video_long'`
was a **routing key**: it made that job deliver _only_ the pipeline render and skip
reconciliation's `video` rows. Collapsing both names to `video` makes the join match
**both** rows per post → with `media_pipeline_trigger_enabled=true` (live in prod) a
naive rename could **double-upload the same video to YouTube**. So the rename shipped
as one atomic unit with the reconciliation re-dispatch + backfill deletion + a de-dup
migration (#1460, §11): the existing dup rows were collapsed to one smart-priority
survivor per post (platform-id > pipeline > newest), then relabeled, and a partial
unique index `uniq_media_assets_post_video_type` now prevents recurrence — see §11.

## 6. CTAs (per-medium, DB-configurable)

`app_settings`: `media.cta.podcast` (default: "If you enjoyed this, rate and review the
show on Spotify or Apple Podcasts — it genuinely helps."), `media.cta.video` /
`media.cta.video_short` (default: "Like and subscribe for more.").

Each medium renders its OWN narration audio from its OWN script with the medium's
CTA appended before TTS — there is **no shared base narration** (#689). The
podcast lane (`podcast.render`) and the two video lanes (`media.render_narration`,
which produces `long_narration_audio_path` + `short_narration_audio_path`) all
delegate to the shared `_narration_render.render_narration(script, cta_key, …)`
helper, so the CTA-append + TTS + fail-soft contract lives in one place.
ML-tunable later.

## 6b. What the Stage-1 snapshot may NOT decide (2026-08-10)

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

### 6c. Two producers, one contract (2026-08-11)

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

## 7. Reject → recreate

Clearing a medium's dispatch marker re-runs that medium's graph **fresh** (new render).
Reject → dump = status stays `rejected`, no re-dispatch (optional R2/asset purge).

## 8. Testing (docs + tests default)

- Unit: each new atom (`podcast.render` TTS-mocked → path+duration; `podcast.persist`
  records the row; `podcast.load_script` reads task_metadata), `dispatch_podcast_pipeline`
  claim/skip, `podcast_distribute` link/seed/deliver, feed route media_assets query +
  pagination, CTA append, reconciliation re-dispatch + attempt cap.
- Integration: `podcast_pipeline` end-to-end emits a podcast asset → distribute seeds →
  tier-1 auto-approve → feed lists it (sourced from media_assets).
- Migration smoke + lint (imports stay light).

## 9. Issues

- **Closes with the podcast PR:** #746 (podcast `/episodes` pagination part).
- **Later removed:** the paginated `/episodes` list (Glad-Labs/poindexter#1089).
  It kept scanning the podcast directory after the feed moved to
  `media_assets`, so it labelled task-keyed files as post ids.
- **Closed by the §11 video-side cutover (#1460):** #573 (`video_long` rows), #668
  (delete backfill jobs), #569 (`video_long` strings).
- **References (deferred):** #685/#686/#687/#688/#669/#1193/#531/#449/#1343.
- New tracking issue under #689 at PR time (code → `glad-labs-stack`).

## 10. One-time backlog heal

**Prod data (2026-06-12):** 78 podcast `media_assets`, all post-linked, **16 with no
`media_approvals` row** — the stuck episodes. `podcast_distribute` Pass 2 calls
`record_pending('podcast')` for each on the first cycle after deploy, so the backlog
heals automatically (no separate data migration). The 59 already-approved episodes
surface immediately via the media_assets-sourced feed (§4 `routes/podcast_routes.py`),
which no longer requires the MP3 to be present on the worker's local disk — the actual
mechanism of the 2026-05-28 Spotify freeze.

## 11. Video-side consolidation (shipped 2026-06-17 — #1460)

The video half of #689 landed as a focused, **attended** two-PR change rather than an
unattended autonomous pass, because it was a coordinated all-or-nothing cutover on a
**live, flag-on** lane with an outward-facing double-upload risk (per §5):

- **PR1 (inert prep, mergeable anytime):** extract the YouTube payload helpers to
  `services/jobs/youtube_payload.py`; add `DISTINCT ON (post_id, medium)` to
  `media_distribute`'s approved-undispatched query (canonical priority: platform id
  > pipeline source > newest) so a post never double-dispatches.
- **PR2 (atomic cutover):** the seven pieces below, landing as one unit. Closes
  #573, #668, #569.

The root-cause fix is a de-dup migration (`*_dedup_and_collapse_video_long.py`) that
keeps one video-family survivor per post by smart priority, relabels
`video_long`→`video`, and adds the partial unique index
`uniq_media_assets_post_video_type` (backup → `media_assets_dedup_backup`; FK-safe);
all producers are conflict-aware so the one-video-per-post invariant holds going forward.

1. ✅ **Writer** — `media.persist` `_TARGETS` writes `video` (not `video_long`).
2. ✅ **Distributor** — `media_distribute`: identity `_TYPE_TO_MEDIUM`
   (`{video, video_short}`); join `mas.type = ma.medium`; `DISTINCT ON` dispatch
   de-dup (PR1) + a link-time guard that leaves a redundant render unlinked and emits
   a `duplicate_video_asset` finding when the post already holds that video type.
3. ✅ **Reconciliation** — stops writing `video` assets directly; on video drift it
   re-dispatches Stage-2 (`_redispatch_video` NULLs `media_pipeline_dispatched_at`,
   capped by `media_pipeline_redispatch_count`) so `media.persist` is the sole video
   producer. Drift alert retained; no-`task_id` posts surface in the finding
   (fail-loud), not silently healed.
4. ✅ **Backfill** — `backfill_videos` + `backfill_podcasts` deleted (closes #668);
   `_build_youtube_description` / `_parse_seo_keywords` extracted to `youtube_payload`
   (PR1) first. Deregistered from `_SAMPLES` + pyproject entry-points.
5. ✅ **Data migration** — `*_dedup_and_collapse_video_long.py` relabels/de-dups the
   existing `video_long` rows → one `video` row per post + the unique guard.
6. ✅ **Video CTA** — shipped (#689). Each video lane renders its OWN narration
   from its OWN script with its OWN spoken CTA (`media.cta.video` /
   `media.cta.video_short`) via `media.render_narration` → the shared
   `_narration_render` helper. (The earlier "video shares the base podcast
   narration" plan is superseded — Stage-2 never carried the podcast audio
   across, which is what left every rendered video silent.)
7. ✅ **`recorder` + `cli/posts.py` + `video_routes` + reconciliation read-side** —
   dropped the type-valued `video_long` strings (closes #573, #569). State-channel
   names (`video_long_script`, `long_video_path`) deliberately untouched.

> **Video-feed approval gate + grandfather (shipped 2026-06-14, ahead of the
> full §11 cutover).** `routes/video_routes.py::video_feed` now mirrors the
> podcast feed — sourced from `media_assets` and gated on
> `media_approvals(medium='video', status='approved')` plus the
> `media_to_generate` niche-policy seam — so un-reviewed video never reaches
> the public RSS feed (`feedback_approval_gate_all_media`). To avoid the
> footgun of freezing the already-live videos when the gate flips, a one-shot
> migration (`*_grandfather_video_media_approvals_for_already_live_videos.py`)
> inserts `status='approved'` rows (`decided_by='auto:grandfather'`) for every
> published post that already has a `video`/`video_long` asset but no `video`
> approval row. It's INSERT-where-absent (`NOT EXISTS` + `ON CONFLICT`), so
> genuine `pending`/`rejected` decisions are untouched and freshly-generated
> un-reviewed video correctly stays off the feed until approved. This gates the
> read-side surface independently of the §11 `video_long`→`video` rename +
> distributor re-dispatch cutover above.

### The video feed's copy in the bucket (shipped 2026-09-27 — poindexter#1085)

The cutover left one duty behind. Item 2 made `media_distribute` the only video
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
  backlog on its first cycle after deploy, as in §10. There is no backfill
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
public URL (§4, "Delivered-episode integrity"). The stamped URL keeps the
object in `media_orphan_sweep`'s keep-set, so that sweep won't delete it.

## 12. Podcast one-per-post parity (shipped 2026-07-17 — #884)

The §11 cutover gave the **video** lane a one-asset-per-post invariant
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

The fix brings podcast to full video parity (mirrors §11):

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
3. **Distributor** — `podcast_distribute` Pass 1 gains the §11 link-time guard:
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

## 12b. Re-rendering a delivered episode (2026-12-22, poindexter#1090)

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
(§ Delivered-episode integrity) from treating the unreviewed file as the
delivered one and re-uploading it if the bucket object went missing.

The feed's episode query is the module constant `_FEED_EPISODES_SQL` in
`routes/podcast_routes.py`. `tests/integration_db/test_podcast_rerender_sql.py`
runs it, the real upsert and every statement above on real Postgres.

## 13. How a podcast is graded (2026-09-18)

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
