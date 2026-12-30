# Niche Topic Discovery — Operator Guide

Day-to-day operator instructions for niche-aware topic discovery
(Glad-Labs/poindexter#278). Checked against the CLI and the seeded settings
on 2026-12-23.

For the architecture rationale (why this exists, table layout, decay math,
provenance trail) see
[`docs/architecture/niches-and-rag-modes.md`](../architecture/niches-and-rag-modes).
This page is the action surface — what to type, when to type it.

## What this is, in 3 sentences

Topic discovery runs **per niche**. You configure a niche once, then it
produces a stream of candidate batches. One candidate from each batch becomes
a content task that flows through the regular pipeline: the auto-resolver
picks the top-ranked one by default, or you pick it yourself.

## Day-zero setup

A fresh install is seeded with a `starter-blog` niche (goals and a writer prompt
included), but nothing feeds it: it has no topic sources, so discovery finds
nothing until you add one. See what you have:

```bash
poindexter topics niche list
poindexter topics niche show starter-blog
```

Give it a source:

```bash
poindexter taps create starter-blog_hackernews --type hackernews --niche starter-blog --schedule "every 6 hours"
poindexter taps run starter-blog_hackernews
poindexter topics sweep --niche starter-blog
```

With `topic_auto_resolve_enabled` on (the default), the best topic in each batch
then becomes an article on its own, which waits for your approval. Turn it off
first if you want to pick topics yourself.

Add a niche of your own:

```bash
poindexter topics niche create real-estate --name "Real Estate Investing" \
  --audience-tag investors --audience-tag agents --cadence-floor 120
poindexter topics niche set-goals real-estate AUTHORITY=40 EDUCATION=30 TRAFFIC=20 REVENUE=10
poindexter taps create real-estate_web_search --type web_search --niche real-estate \
  --config '{"categories": ["housing market", "mortgage rates"]}' --schedule "every 6 hours"
poindexter topics niche set-scope real-estate --subject "buying, financing and operating rental property"
```

A new niche has no goals and no sources, so it discovers nothing until you
set both. `set-goals` replaces the whole list each time. A source is a tap: one
row per source per niche, with its own schedule and options. `--type` is
`web_search`, `internal_rag`, `hackernews`, `devto`, `knowledge`, `rss` and so on.
`poindexter topics niche show <slug>` prints the ones a niche has, and
[the tap page](../integrations/tap_builtin_topic_source.md) covers changing them.

## The daily workflow

### 1. Trigger a sweep

Sweeps run one of two ways:

- **Scheduled `run_niche_topic_sweep` job** — every 30 minutes, for each
  active niche whose `discovery_cadence_minute_floor` has elapsed. This is the
  hands-off default. An open batch you haven't touched is refreshed in place;
  one you have ranked or edited is left alone.
- **`poindexter topics sweep --niche <slug>`** — an immediate sweep on
  demand. It calls the same `TopicBatchService.run_sweep` the scheduler
  uses, so the same rules apply. It prints the batch id and candidate count,
  or the reason there is no new batch.

```bash
poindexter topics sweep --niche starter-blog
```

**If you do nothing after a sweep**, the `topic_auto_resolve` job (every two
hours, on when `topic_auto_resolve_enabled` is `true`, which is the seeded
default) promotes the batch's top-ranked candidate. Steps 2 to 6 are for
when you want a say first, or have turned the auto-resolver off.

### 2. View the open batch

```bash
poindexter topics show-batch --niche glad-labs
```

You'll see candidate IDs, kinds (`external` / `internal`), effective scores,
and titles.

### 3. Rank candidates

Pick your preferred order, best-first. The operator rank is the source of
truth — it does **not** have to match the system rank.

```bash
poindexter topics rank-batch <batch_id> --order sys#2,sys#1,sys#3
```

### 4. (Optional) Edit the winner's title or angle

```bash
poindexter topics edit-winner <batch_id> --topic "Sharper title"
poindexter topics edit-winner <batch_id> --angle "New framing"
poindexter topics edit-winner <batch_id> --topic "..." --angle "..."
```

### 5. Resolve — push the winner into the pipeline

```bash
poindexter topics resolve-batch <batch_id>
```

This marks the batch `resolved`, advances `operator_rank=1` to a
`content_task`, and unblocks the next sweep for that niche (subject to the
cadence floor).

### 6. Or — reject everything and ask for a fresh sweep

```bash
poindexter topics reject-batch <batch_id> --reason "all stale"
```

Unpicked candidates carry forward into the next batch with their score
multiplied by `niche_carry_forward_decay_factor` (default 0.7).

## The writer

Every niche is written by the same two-pass writer: an internal-only first
draft from up to `writer_rag_two_pass_snippet_limit` (20) corpus snippets,
then the writer marks `[EXTERNAL_NEEDED: ...]` where a fact is missing, a
bounded external research step fills each one, and the draft is revised.

The revision loop is hard-capped at `writer_rag_two_pass_max_revision_loops`
(3), and each research step at `writer_rag_two_pass_research_max_sources`
(2 sources per marker). The model is `pipeline_writer_model`.

A niche changes what the writer is told, through its prompt override
(`poindexter topics niche set-writer-prompt <slug> --file prompt.md`), not
which writer runs. The `TOPIC_ONLY`, `CITATION_BUDGET` and `STORY_SPINE`
modes this page used to list were removed on 2026-05-28, along with the
`niches.writer_rag_mode` column and their settings.

## Duplicate suppression — the dedup layers

Candidates are deduplicated at three seams before any GPU run starts:

1. **Tap ingest + sweep intake** — the engine selected by
   `topic_dedup_engine` (default `content_embedding`) runs two passes:
   - **Recent-coverage** (`services/topic_recent_coverage.py`): the
     candidate's title+angle composite is embedded and compared against
     composites of recently published posts (title + source-task topic +
     winning candidate's angle) **and in-flight tasks**. Like-for-like
     short text is what separates a re-tread from a same-domain neighbour
     — the 2026-07-23 incident pair ("Ditching Grafana for Native
     Telemetry" vs the published "The Shift to Native Telemetry") scored
     0.79–0.86 here while sitting _below_ the content threshold on the
     title-vs-content signal. Matches are **named**: the sweep emits one
     aggregated `topic_duplicate_suppressed` finding listing each dropped
     candidate and the post that blocked it.
   - **Content-embedding**: the bare title against published-post content
     chunks at `topic_dedup_existing_threshold_content` (catches re-treads
     whose angle is new but whose body would re-state an existing post).
2. **Batch handoff** (`resolve-batch` / auto-resolve) — the winner that
   actually ships (operator edits included) is re-checked against recent
   coverage. A match raises a 400 (CLI/HTTP) naming the colliding post; the
   auto-resolver self-heals by expiring the batch (audit row
   `topic_batch_auto_expired`, reason `recent_coverage`) so the niche never
   wedges. This seam also protects batches swept _before_ a similar post
   published, and operator picks made from the phone.
3. **QA rail backstop** — `qa.content_originality` compares the finished
   draft's chunks against published posts (advisory by default; see the
   anti-hallucination doc for graduation via `qa_gates`).

Dev-diary founder-log posts never block glad-labs evergreen treatments of
the same work (refs are niche-scoped; niche-less legacy posts participate
everywhere).

## Tuning knobs you'll actually touch

Most of these live in `app_settings` and are seeded with sane defaults. The
two `niches` table columns at the top are per-niche, not app_setting; set
them when you create the niche.

| Knob                                       | Where                 | Default            | What it controls                                                  |
| ------------------------------------------ | --------------------- | ------------------ | ----------------------------------------------------------------- |
| `niches.batch_size`                        | per-niche column      | 5                  | Candidates per batch                                              |
| `niches.discovery_cadence_minute_floor`    | per-niche column      | 60 min             | Minimum gap between sweeps for that niche                         |
| `niche_carry_forward_decay_factor`         | `app_settings`        | `0.7`              | How fast unpicked candidates fade across batches                  |
| `niche_top_n_per_pool`                     | `app_settings`        | `5`                | Top-N per pool fed to the LLM final-score stage                   |
| `niche_internal_rag_per_kind_limit`        | `app_settings`        | `4`                | Items per source-kind fed into the internal RAG candidate pool    |
| `niche_batch_expires_days`                 | `app_settings`        | `7`                | How long an open batch can sit before it expires                  |
| `topic_recent_coverage_enabled`            | `app_settings`        | `true`             | Master switch for the recent-coverage dedup guard                 |
| `topic_recent_coverage_threshold`          | `app_settings`        | `0.80`             | Cosine floor for a composite near-duplicate (calibrated 2026-07)  |
| `topic_recent_coverage_lookback_days`      | `app_settings`        | `90`               | Published-post window that blocks re-coverage (0 = all time)      |
| `niche_embedding_model`                    | `app_settings`        | `nomic-embed-text` | Ollama embedding model (must match embeddings dim)                |
| `niche_ollama_chat_timeout_seconds`        | `app_settings`        | `600`              | Per-call HTTP timeout for the LLM scorer / distillation calls     |
| `niche_goal_descriptions`                  | `app_settings` (JSON) | (7-key dict)       | Prose anchors for each `goal_type` — drives goal-vector embedding |
| `writer_rag_two_pass_snippet_limit`        | `app_settings`        | `20`               | Snippet count for the writer's first draft                        |
| `writer_rag_two_pass_max_revision_loops`   | `app_settings`        | `3`                | Hard cap on the writer's revise loop                              |
| `writer_rag_two_pass_research_max_sources` | `app_settings`        | `2`                | Sources fetched per `[EXTERNAL_NEEDED]` marker                    |
| `writer_rag_context_snippet_max_chars`     | `app_settings`        | `2000`             | Per-snippet character cap when building the writer prompt block   |

Set any app_setting via:

```bash
poindexter settings set <key> <value> --category <category>
```

`batch_size` and `discovery_cadence_minute_floor` are set by `topics niche
create`; changing them on an existing niche still takes a SQL `UPDATE niches
SET ... WHERE slug=...`. The cadence target has its own command:

```bash
poindexter topics niche set-cadence <slug> <posts-per-day>
```

Sets `niches.cadence_target_posts_per_day` — a per-niche override that
`probe_cadence_slo` (`poindexter/brain/health_probes.py`) checks _in addition to_ the
site-wide `cadence_slo_expected_posts_per_day` target. A niche without this
set isn't checked individually; it's only covered by the site-wide check.

## Troubleshooting

| Symptom                                                                                                   | Likely cause                                                                           | Fix                                                                                                                                           |
| --------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------- |
| Tasks land in `awaiting_approval` you never queued                                                        | The auto-resolver promoted a batch (`topic_auto_resolve_enabled` is `true` by default) | To pick topics yourself: `poindexter settings set topic_auto_resolve_enabled false`                                                           |
| `topics show-batch` says "No open batch"                                                                  | Either no sweep has run yet, or the last batch is still resolving                      | `poindexter topics sweep --niche <slug>` (see daily workflow §1)                                                                              |
| `topics sweep` says the niche has no topics waiting                                                       | Nothing feeds it, or its taps haven't run yet                                          | `poindexter topics niche show <slug>` lists its sources; add one with `poindexter taps create`, or fire one with `poindexter taps run <name>` |
| Writer keeps citing the wrong source                                                                      | The niche prompt does not say which sources to prefer                                  | Refine the niche's prompt override: `poindexter topics niche set-writer-prompt <slug> --file prompt.md`                                       |
| The writer keeps hitting the revision cap and ships drafts with `[EXTERNAL_NEEDED]` markers still in them | Hard cap of 3 loops reached                                                            | Bump `writer_rag_two_pass_max_revision_loops` cautiously — high values risk runaway cost                                                      |
| Scoring LLM call times out                                                                                | Local Ollama model is slow or wedged                                                   | Bump `niche_ollama_chat_timeout_seconds` or check Ollama health                                                                               |
| `resolve-batch` 400s with "near-duplicates recent coverage"                                               | The winner re-treads a recently published post / in-flight task (named in the error)   | Rank a different candidate or `edit-winner` to a fresh angle; tune `topic_recent_coverage_*` knobs                                            |
| A batch expired on its own with audit reason `recent_coverage`                                            | Auto-resolve hit the same guard and self-healed instead of wedging the niche           | Nothing — next sweep starts clean; the `topic_duplicate_rejected` finding names the colliding post                                            |

## What's not yet built

Gap list as of 2026-12-23:

- **No command to edit `batch_size` or `discovery_cadence_minute_floor` on
  an existing niche**, or to deactivate one. `topics niche create` sets them;
  after that it is a SQL `UPDATE niches`.
- **One writer model for every niche.** The writer uses
  `pipeline_writer_model`; there is no per-niche model pin.
- **`niche_goal_descriptions` is a single global JSON blob in app_settings.**
  It applies to every niche. A niche's own subject is set with
  `topics niche set-scope`, which also steers what `NICHE_DEPTH` means for it.
