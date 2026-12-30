# Niches and the writer

Poindexter discovers topics per **niche** and writes with one two-pass,
corpus-grounded writer. The engine does not assume an evergreen-tech
editorial voice: your install is one of many possible niches (real estate,
fashion, finance, indie game devlog, etc.), each with its own goals,
sources, topic scope and, optionally, its own writer prompt.

This doc is for operators who want to understand what the flow does and how
to drive it from the CLI or MCP. This page is the operator surface only.

> **Changed since this page was first written.** It used to describe four
> writer modes chosen per niche (`TOPIC_ONLY`, `CITATION_BUDGET`,
> `STORY_SPINE`, `TWO_PASS`). Three were removed on 2026-05-28 along with the
> `writer_rag_mode` column; every niche now uses the two-pass writer. It also
> showed a top-level `niche` command group and a `topics discover` command
> that never shipped under those names. The commands below are the real ones
> (corrected 2026-12-23).

## Why this exists

Before 1.0, the pipeline summarized external content (Hacker News,
dev.to, web search) and proposed one topic at a time. Most proposals
were rejected by the operator at the title gate, which meant the full
research → draft → QA cost was burned on posts that lost at the first
human touch.

The new flow gates earlier and grounds deeper:

- **Earlier:** one LLM call ranks a batch of 5 candidates against your
  niche's weighted goals. You pick a winner before any draft is written.
- **Deeper:** the writer can pull from your own corpus (past sessions,
  brain knowledge, audit log, git history, prior decisions, memory
  files, post history) instead of paraphrasing what someone else
  already published.

Fresh installs are seeded with a `starter-blog` niche. It has goals and a writer
prompt but no topic sources, so it finds nothing until you give it one
([Configuring a niche](#configuring-a-niche)). You can add more niches to run
the same engine on different editorial voices.

## Concepts

### Niche

A row in the `niches` table. One row per audience the operator
publishes for. Each niche owns its `batch_size`,
`discovery_cadence_minute_floor`, an optional writer prompt override, a
list of `target_audience_tags`, and an optional **topic scope**
(`topic_subject` plus `topic_exclusions`: what the niche covers and what it
does not; see [niche-topic-scope.md](niche-topic-scope.md)).

### Niche goal

A weighted entry in `niche_goals`. Each goal pulls from a fixed
vocabulary so the ranker can score candidates consistently across
niches:

| Goal type     | What it scores for                                                                |
| ------------- | --------------------------------------------------------------------------------- |
| `TRAFFIC`     | Organic search potential — trending keyword, broad appeal, evergreen demand.      |
| `EDUCATION`   | Teaches the reader something concrete and useful they didn't know.                |
| `BRAND`       | Reinforces the operator's positioning and unique perspective.                     |
| `AUTHORITY`   | Demonstrates depth and expertise on something specific.                           |
| `REVENUE`     | Drives a commercial outcome: signups, sales, conversions, paid feature awareness. |
| `COMMUNITY`   | Resonates with the existing audience; sparks discussion, shares, replies.         |
| `NICHE_DEPTH` | Goes deep on the niche specialty rather than broad-audience content.              |

Weights are integer percentages and must sum to ~100 per niche.

### Topic batch

The unit of operator interaction. A discovery sweep produces one
`topic_batches` row per niche with `status='open'` and `batch_size`
candidates (default 5). At most one open batch per niche exists at a
time (enforced by a partial unique index). Open batches expire after a
configurable window so dead batches don't block the niche forever.

### Candidate

Either a `topic_candidates` row (external — HN, dev.to, web_search,
etc.) or an `internal_topic_candidates` row (RAG-derived from your
corpus). Both carry a `score`, a `score_breakdown` JSONB of
goal-contribution percentages, a `rank_in_batch`, an `operator_rank`,
and an optional operator title/angle rewrite.

Unpicked candidates **carry forward** with a `decay_factor` of 0.7
applied each cycle, so a near-miss this week stays in the running next
week with diminishing weight.

## Discovery flow

A sweep runs **per niche** and is triggered by either:

- **The scheduler** — the `run_niche_topic_sweep` job runs every 30
  minutes and sweeps each active niche whose
  `discovery_cadence_minute_floor` has elapsed.
- **Operator on demand** — `poindexter topics sweep --niche <slug>`. It is
  the same call, so the floor still applies; when it makes no batch it says
  why. There is no flag to bypass it.

An open batch nobody has touched is refreshed in place. One you have ranked or
edited is left alone until you resolve or reject it.

The sweep:

1. Checks the niche's floor and its open batch.
2. Reads the niche's waiting topics from `topic_pool`, best-scored first, at most
   `niche_pool_read_per_source_limit` (20) per source. The niche's taps put them
   there on their own schedules
   ([tap.builtin_topic_source](../integrations/tap_builtin_topic_source.md)).
3. Loads carry-forward candidates from the previous batch and applies
   the 0.7 decay.
4. **Embedding pre-rank.** Cosine-similarity against a precomputed
   "goal vector" per goal type, weighted-summed across the niche's
   goals × the candidate's `decay_factor`. The top
   `niche_top_n_per_pool` (5) of the external pool and of the internal
   pool advance.
5. **LLM final scoring.** One call returns a JSON object
   mapping each `candidate_id` to its `score` and `score_breakdown`, against
   the niche's weighted goals.
6. Top `batch_size` candidates land in `topic_candidates` /
   `internal_topic_candidates` and a new `topic_batches` row opens.
7. The run is logged to `discovery_runs` for observability.

With a topic scope set and its filter on, out-of-scope candidates are
dropped before step 4 ([niche-topic-scope.md](niche-topic-scope.md)); demand
signals then adjust the pre-rank score
([topic-demand-signals.md](topic-demand-signals.md)).

**What happens to the open batch.** With `topic_auto_resolve_enabled` on
(the seeded default) the `topic_auto_resolve` job promotes the top-ranked
candidate to a content task without waiting for you: at most
`topic_auto_resolve_max_per_cycle` batches per run and one per niche every
`topic_auto_resolve_niche_cooldown_hours`. With it off, the batch waits for
`rank-batch` / `resolve-batch`. Either way an unresolved batch expires
after `niche_batch_expires_days` (7).

### External-candidate internal grounding (#822)

External sources (hackernews / devto / `web_search`) are a **popularity signal**
— but a popular headline with no first-party angle produces a zero-new-value
rewrite. So during **step 4**, each _external_ candidate's pre-rank score is
additionally weighted by whether the operator's own corpus already covers the
topic. `services/topic_grounding.py` runs one pgvector nearest-neighbor query
for the candidate's (already-computed) embedding against the **content-bearing**
corpus — posts + memory (`decision_log` / `memory_file`) + `claude_sessions`,
tunable via `niche_external_grounding_source_kinds`. Ops-noise kinds (`audit`,
`brain`) are deliberately excluded so a status row can't manufacture grounding.

If the best cosine similarity is below `niche_external_grounding_threshold`
(default `0.55`, **provisional** — calibrate from a real sweep's logged
`_grounding` distribution), the score is multiplied by
`niche_external_grounding_penalty_factor` (default `0.6`). This is a **soft**
penalty: a highly popular ungrounded topic can still win, but a grounded one of
similar popularity is preferred. **Internal candidates come _from_ the corpus
and are never penalized.** The lookup **fails open** (treated as grounded) on
any error or empty corpus, so it never sinks a sweep. Master switch:
`niche_external_grounding_enabled` (default `true`).

The matched internal snippet is persisted on the winning row
(`topic_candidates.grounding_ref`) and threaded into the task handoff metadata
(`metadata.internal_grounding`), which the writer then opens on (see
**Writer consumer** below). Penalized candidates emit an advisory
`external_topic_ungrounded` finding (visible on the Findings board plus a
dedicated Pipeline-board panel). Full design:
`docs/superpowers/specs/2026-07-10-822-external-internal-grounding-design.md`.

**Writer consumer (#822 half 2).** When a grounded external topic reaches the
`canonical_blog` writer, `GenerateContentStage._read_internal_grounding` reads
the threaded match from `stage_data.metadata.internal_grounding` and passes it
into `two_pass_writer.run(internal_grounding=…)`. `_draft_node` renders it as a
soft **PRIOR WORK** section appended after the `SOURCES` block — a framing
anchor the writer is told to use only where there's a genuine throughline, in
our own voice, and never to parrot. Eligibility rides the writer's existing
`writer_rag_source_filter` (default `posts`-only, so ops content stays out of
the public prompt unless opted in); a `posts` match gets an inline
`/posts/<slug>` link. Governed by `writer_internal_grounding_enabled` (default
`true`); fail-open (no match / disabled / ineligible / scrub failure →
byte-identical prompt) and scrub fail-closed on the preview. Full design:
`docs/superpowers/specs/2026-07-10-822-writer-internal-grounding-design.md`.

> This is the complementary half of #820 (`internal_rag` storyworthiness):
> #820 makes the _internal_ source pick material worth writing; #822 makes
> _external_ sources bend toward what the operator already knows.

## The writer

Every niche is written by the same two-pass writer
(`modules/content/atoms/two_pass_writer.py`). A niche changes what the
writer is told (its `writer_prompt_override`, set with
`poindexter topics niche set-writer-prompt`), not which writer runs.

### How the two passes work

1. **First pass:** internal-context-only draft. No external research
   call. The writer uses only the corpus snippets the retriever
   pulled.
2. **Second pass:** the writer detects `[EXTERNAL_NEEDED]` markers in
   its own draft, runs a bounded external research step for each, and
   revises. The state machine is capped at **3 revision loops** so it
   can't run away.
3. **Expansion (optional):** a draft under `target_length ×
writer_min_length_ratio` words gets ONE expansion pass, and the longer
   of the two is kept.

The loop runs at most `writer_rag_two_pass_max_revision_loops` times (3). The
last pass uses its own prompt, `atoms.two_pass_writer.revise_final_prompt`,
because the ordinary one lets the writer leave a marker "so the next pass can
fill it": where research has no answer it rewrites the passage without the fact.
Anything still left is removed in code before the length expansion
(`_strip_revision_leftovers`): the marker, a list item that was only a label and
a marker, and a "Note: the marker stays for the next pass" paragraph at the top
or bottom. Six first drafts from October to December 2026 carried one of these.
None was published, but each cost a QA rewrite.

**Output budget.** Every one of those calls (draft, revise, expand) is capped
at `target_length × content_gen_token_mult_standard` tokens (8 by default;
`content_gen_token_mult_thinking`, 12, for a thinking model), the same budget
`ai_content_generator` uses. Until 2026-10-20 they sent no `max_tokens`, and
Ollama's default is unlimited, so a model that fell into a repetition loop and
never emitted EOS generated until the 600 s `niche_ollama_chat_timeout_seconds`
and the task failed with a `litellm.Timeout` (8 of 28 quickstart-e2e runs). A
call that hits the cap is logged and raised as a `writer_output_capped`
finding. If the text is looping (a sentence or line repeated
`writer_repetition_loop_min_repeats` times), the loop is cut at its first
repeat and the text before it is kept. Otherwise the capped text is kept as
written, and the `truncated_content` rail rejects it if it ends mid-sentence
([anti-hallucination.md](anti-hallucination.md)). The cap is detected from the
token count as well as `finish_reason`, because LiteLLM's `ollama/` route
reports `finish_reason="stop"` even when Ollama stopped at `num_predict`.

The writer is implemented as a LangGraph state machine, which gives the
flow operator-interrupt checkpointing for free — a batch sitting with
the operator for days resumes cleanly when they come back.

## CLI

Everything lives under `poindexter topics`; niche management is the
`poindexter topics niche` subgroup.

```bash
# Trigger a sweep now (the niche's cadence floor still applies):
poindexter topics sweep --niche starter-blog

# Inspect the current open batch for a niche:
poindexter topics show-batch --niche starter-blog

# Rank the batch, best first (UUIDs, or the sys#N / #N markers show-batch prints):
poindexter topics rank-batch <batch_id> --order sys#2,sys#1,sys#3

# Optionally rewrite the winner's title or angle:
poindexter topics edit-winner <batch_id> --topic "New title" --angle "New framing"

# Finalize: closes the batch and sends its rank-1 candidate to the pipeline:
poindexter topics resolve-batch <batch_id>

# Or discard the whole batch so the niche can sweep again:
poindexter topics reject-batch <batch_id> --reason "all stale"
```

Niche management:

```bash
poindexter topics niche list
poindexter topics niche show <slug>
poindexter topics niche create <slug> --name "..."
poindexter topics niche set-goals <slug> AUTHORITY=60 EDUCATION=40
poindexter topics niche set-scope <slug> --subject "what this niche covers"
poindexter topics niche check-scope <slug>
poindexter topics niche set-cadence <slug> 1
poindexter topics niche set-writer-prompt <slug> --file prompt.md
```

`set-goals` **replaces** the whole list: a goal you leave out is removed. A niche's
topic sources are taps, managed with `poindexter taps` (`create`, `set-config`,
`set-schedule`, `enable`, `disable`, `delete`).

## MCP

The batch surface is exposed as MCP tools so Claude Code can drive it:

- `topics_show_batch`
- `topics_rank_batch`
- `topics_edit_winner`
- `topics_resolve_batch`
- `topics_reject_batch`

They are thin wrappers over the same service functions the CLI uses.

## Configuring a niche

A minimal configuration: create the niche, set goal weights summing to
100, give it sources, and say what it covers.

```bash
# Create the niche (it starts active, with no goals or sources)
poindexter topics niche create real-estate \
  --name "Real Estate Investing" \
  --batch-size 5 \
  --cadence-floor 120

# Goal weights (must sum to 100)
poindexter topics niche set-goals real-estate \
  AUTHORITY=40 EDUCATION=30 TRAFFIC=20 REVENUE=10

# At least one topic source; without one the niche never gets a topic
poindexter taps create real-estate_web_search --type web_search --niche real-estate \
  --config '{"categories": ["housing market", "mortgage rates"]}' --schedule "every 6 hours"

# What the niche is about, so off-subject candidates are dropped
poindexter topics niche set-scope real-estate \
  --subject "buying, financing and operating rental property"
```

Fill the pool, then sweep it:

```bash
poindexter taps run real-estate_web_search
poindexter topics sweep --niche real-estate
poindexter topics show-batch --niche real-estate
```

## Provenance

The content task a batch produces carries a `topic_batch_id` pointer
(`pipeline_tasks.topic_batch_id`) back to the batch its topic came from, and
a post points at its task through `posts.metadata->>'pipeline_task_id'`. So
`posts → pipeline_tasks → topic_batches → topic_candidates` answers "which
batch did this post come from, what were the alternatives, and how did they
score?" A task queued by hand (`poindexter tasks create`) has no batch.

This is the data trail behind any future analytics on which goal
weights drive your accept rate.

## Compatibility notes

- Installs are seeded with a `starter-blog` niche. The batch flow starts once it
  has a topic source.
- A task created outside the niche layer (`poindexter tasks create`, or a
  direct `POST /api/tasks`) skips discovery and runs through the same
  pipeline and the same writer.
- The scheduled sweep visits niches one after another, not in parallel.

## Telling a niche what it covers

Goals say why to write something, not what about. To keep a niche on its
subject, give it a topic scope: `poindexter topics niche set-scope <slug>
--subject "..." --exclude "..."`. Out-of-scope candidates are then dropped
before ranking. See [niche-topic-scope.md](niche-topic-scope.md).
