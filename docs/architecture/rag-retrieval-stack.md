# Searching our own content

Many parts of the system need to find related text: our posts, memory notes, issues and
work sessions. All of it is stored as chunks with embeddings in one Postgres table,
`embeddings`.

| Search              | Used by                                                                                                | How it finds text                                            |
| ------------------- | ------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------ |
| **Hybrid**          | Everything that calls `MemoryClient.search`: duplicate checks, internal links, memory search, the chat | Meaning plus keywords, then an optional reranker             |
| **Simple**          | The same callers, when hybrid search is off, fails, or can't take the filter                           | Meaning only                                                 |
| **Writer snippets** | The article writer                                                                                     | Meaning only, limited to our posts, with near-copies removed |

Hybrid search is on by default. The reranker is off by default because it needs the
`rerank` extra (`rag_rerank_enabled`).

## The retrieval payload — `chunk_text` vs `text_preview` (poindexter#1033)

Two columns on `embeddings` hold text, and conflating them cost us most of the
corpus for months.

| Column         | Type           | Holds                                           | Read by                                                                                  |
| -------------- | -------------- | ----------------------------------------------- | ---------------------------------------------------------------------------------------- |
| `chunk_text`   | `text`         | The **full chunk the vector was computed over** | Retrieval payload, cross-encoder reranker, any consumer feeding retrieved text to an LLM |
| `text_preview` | `varchar(500)` | A short **display** snippet                     | Memory dashboard, `poindexter memory` CLI, `chat_tools`, voice agent                     |

The tap runner chunks at `app_settings.tap_chunk_max_chars` (default 6000) and
embeds each chunk **in full**. Before #1033 only `text_preview` was persisted,
and both `rag_engine` retriever paths built their `TextNode` from it. Measured
on the live 196-post corpus:

- 313 chunks, median **4,284** chars each (p90 5,751)
- **1,079,141 of 1,234,626 chars discarded — 87.4%**
- only 4/313 chunks (1.3%) fit inside the preview
- across 40 sampled queries the best-matching 500-char window was **not** the
  first one 40% of the time (median **+0.073 cosine** left on the table)

The reranker consequence was unconditional: `rag_engine._rerank` scores
`node.text`, so the cross-encoder — the most expensive stage in the stack — saw
~12% of every candidate regardless of where the match sat.

**Invariants to preserve:**

- `_retrieval_text(row)` in `services/rag_engine.py` is the single seam that
  decides what a consumer sees. It returns `chunk_text` and falls back to
  `text_preview`. **The fallback is load-bearing, not defensive** — `chunk_text`
  is NULL on every pre-migration row, so the column ships ahead of the backfill
  without blanking retrieval.
- `MemoryHit.text_preview` is **always** a preview and `MemoryHit.chunk_text`
  **always** the full payload. The two search paths used to disagree (the
  direct-pgvector path stored a preview, the rag_engine path stored
  `node.text`); `_node_preview` re-clips on the rag path so they agree.
- Don't add whole-chunk text to a display surface. Dashboards render 240 chars,
  the CLI 80, voice 10 words — they must not pull 6 KB rows to do it.

**Backfill.** Taps dedup on chunk-0 `content_hash`, so an unchanged document is
skipped forever and would keep `chunk_text` NULL indefinitely. Use
`scripts/backfill_embeddings_chunk_text.py`, which re-derives text from each
Tap's own `extract()` and writes it only when two interlocks both hold: chunk 0's
stored hash equals `content_hash(text)` (proving the source is unchanged since
the vector was made) **and** the recomputed chunk count matches the stored row
count. Anything failing either check is skipped and reported — writing the wrong
text against a real vector is worse than NULL, because the fallback at least
degrades honestly. No embedding calls; vectors are never touched. Verified
196/196 posts (313 rows) recoverable at time of writing.

```bash
docker exec poindexter-worker python /app/scripts/backfill_embeddings_chunk_text.py --dry-run
```

### Lexical search reads the payload too

`text_search` — the generated tsvector the hybrid retriever's BM25 half matches
against — is `GENERATED ALWAYS AS (to_tsvector('simple', COALESCE(chunk_text,
text_preview)))`. It indexed `text_preview` alone until migration
`20260829_003232`, which left the _lexical_ half with the exact blind spot the
vector half had just been cured of: a document whose matching term sits past
character 500 was unfindable by BM25 no matter how well `chunk_text` served the
consumer that finally received it. Verified against a throwaway database — a
term planted at character 775 returns zero rows before the migration and one
after.

Redefining a generation expression needs drop + re-add, so the migration guards
on the _expression_ rather than the column name: the column always exists, and a
name check would rebuild the old definition on every re-run — a silent revert
that logs as a successful apply.

### Spending a capped budget on the right window

Some consumers cannot afford a whole chunk. The writer's snippet block shares
one `num_ctx` with the draft it is producing; the cross-encoder truncates at its
own model window. Those call sites cap, and a naive `text[:max_chars]` recreates
the original defect one layer up — the measurement behind #3452 found the best
500-char window was **not** the first one 40% of the time.

`services/rag_excerpt.py::excerpt_around_query` spends the same budget on the
part of the chunk the query matched: lexical term-overlap scoring over sliding
windows, no model call, deterministic, head-slice fallback when the query has no
content words or none appear in the chunk. Applied at:

| Call site                                      | Budget setting                         | Default                                                                                                                                                   |
| ---------------------------------------------- | -------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Writer snippet block (`_format_snippet_block`) | `writer_rag_context_snippet_max_chars` | `2000`                                                                                                                                                    |
| Cross-encoder reranker                         | `rag_rerank_max_chars`                 | `2000`                                                                                                                                                    |
| MCP `search_memory`, cofounder chat lines      | fixed (200 / 180)                      | locators, not payloads. The MCP tool searches through the worker's `GET /api/memory/search`, because its own venv has neither LlamaIndex nor the reranker |

`rag_rerank_max_chars` defaults to roughly the 512 tokens
`cross-encoder/ms-marco-MiniLM-L-6-v2` accepts. Past that **the model**
head-truncates, silently — so handing it a 6000-char chunk does not mean it
reads one. `0` disables the cap.

> **`writer_rag_context_snippet_max_chars` is a live knob for the first time.**
> It sat _above_ the old 500-char payload ceiling, so it could never bind. It is
> now the writer's actual grounding budget. Raising it gives the writer more
> evidence per snippet and grows the prompt by `snippet_limit × max_chars` —
> raise `draft_generation_num_ctx` alongside it, or the draft loses the room it
> needs to be written.

## Measuring retrieval — the eval harness (poindexter#1033 step 2)

`scripts/eval_retrieval.py` + `services/retrieval_eval.py` answer the question
neither existing evaluator can: **given the whole corpus, does retrieval
surface the chunk that holds the answer, and does the consumer receive that
text?**

- `ragas evaluate` scores _generated content_ given whatever retrieval returned.
  A missed document looks like a thin answer.
- `model_eval`'s reranker scorer ranks a _fixed candidate list_. It cannot see a
  candidate the retriever never produced.

### The golden set

`services/model_eval/golden_sets/retrieval.py` mines cases from the live
corpus: pick a real chunk, pick a real span inside it, ask a **pinned local
model** to write a question that span answers. Cases are labelled by where the
span sits:

- `head` — span starts inside the first 500 chars (the pre-#1033 payload)
- `deep` — span starts past it

**Reporting recall per region is the point.** The obvious eval (post title → its
own chunk) probes only a document's opening and would have scored clean straight
through the #1033 truncation bug.

Question generation deliberately passes `pool=None` to `ollama_chat_text` so it
takes the direct-httpx path to local Ollama. Passing a pool routes through
`dispatch_complete` → LiteLLM → **Anthropic** on the `budget` tier, i.e. a
120-case golden-set build would spend real API money writing test questions.

Two filters run on every generated question, and they are not cosmetic — they
rejected **42 of 162** candidates on the first live build:

- **meta** — the model was told not to say "passage"/"excerpt"/"the text", and
  when it disobeys the question names no subject ("What does the passage suggest
  about leverage?"). A miss there measures the question, not the retriever.
- **vague** — fewer than 2 content words shared with the span. _Caveat: this
  tilts the set slightly toward lexical retrieval. The floor is deliberately low
  and `question_span_overlap` is recorded per case so the tilt is measurable._

### Metrics

`recall@{1,5,10}` / `MRR` / `nDCG@5`, plus two payload-aware ones:

- `payload_contains_span` — did the **delivered text** contain the answer? A
  correctly-ranked hit whose payload stops before the answer is not a hit for
  any consumer.
- `legacy_payload_contains_span` — would the pre-#1033 500-char preview have
  contained it? The gap between these two is what the payload repair bought,
  measured on today's corpus without reverting anything.

Headline: **`deep_head_recall_gap`** = head recall@5 − deep recall@5.

### Two traps this harness must keep guarding against

**1. It must mirror the real consumer, not the config.** `score_retrieval` calls
`get_rag_retriever` with the arguments `MemoryClient._search_via_rag_engine`
passes: the settings, plus `source_filter=[]` when no table is named. Leaving
`source_filter` at `None` applies `rag_source_filter` (`'posts'` on this install).
The first run did exactly that and scored `claude_sessions`/`memory`/`audit` at a
flat `0.000` across 82 of 120 cases. That was not a quality finding; it was a scope
no consumer uses.

> So `rag_source_filter` has no effect on `MemoryClient` searches. It only reaches the
> writer's snippets, when `writer_rag_source_filter` is empty.

**2. A degraded stage must not be silently measured as an enabled one.** When
`rerank=True` but `sentence_transformers` is absent (it is an optional poetry
extra, so a host run lacks it), `get_rag_retriever` degrades to passthrough with
only a WARNING. Correct for production, wrong for an eval: the run gets labelled
"prod" while measuring hybrid-without-rerank, and the two variants come back
byte-identical — which reads as "the reranker does nothing" instead of "the
reranker never ran." `score_retrieval` detects this and relabels the variant
`[rerank-DEGRADED]`.

Consequence: **a host run cannot measure the reranker.** Run in the worker
container (or a throwaway container off the worker image) for a
production-faithful number.

### Running it

```bash
docker cp scripts/eval_retrieval.py poindexter-worker:/tmp/eval_retrieval.py
docker exec poindexter-worker python /tmp/eval_retrieval.py --build --run --compare
```

`--build` regenerates the golden set (one small local LLM call per case),
`--run` scores it, `--compare` also scores vector-only and hybrid-without-rerank
against the identical cases, `--persist` writes to `audit_log`
(`event_type='retrieval_eval'`).

## Hybrid search

`MemoryClient.search` uses `services/rag_engine.py` when `rag_engine_enabled` is on. Two
kinds of search skip it, because it has no such filter: those limited to one `writer`, and
those that leave out summaries.

1. **Meaning.** Finds the chunks closest to the query.
2. **Keywords** (`rag_hybrid_enabled`, on). Finds chunks that contain every word of the
   query, and merges both lists by rank (`rag_rrf_k`, 60).
3. **Rerank** (`rag_rerank_enabled`, off). A small model reads four times as many
   candidates and puts the best first.

A fourth stage, `rag_graph_expand_enabled`, adds linked documents. It is off, and
`MemoryClient` never turns it on.

### Where the settings come from

`MemoryClient` has a database pool and no `SiteConfig`, so before each search it loads every
`rag_*` setting, plus the three named in `rag_engine.RAG_SETTING_KEYS`, and hands them to
`get_rag_retriever`. A change applies to the next search.

It used to pass single values by hand, and each one nobody passed was a code default that
no setting could change: hybrid and rerank until 2026-05-27, the Ollama address until
2026-07-11 (every search came back empty), and the rest until 2026-12-31. The last batch
included `rag_rerank_model_revision`. The worker warmed the pinned reranker at boot, then
its searches loaded a second copy from upstream `main`.

Three things are deliberately not taken from the settings: the tables searched
(`rag_source_filter`), linked documents (`rag_graph_expand_enabled`), and the embedding
model. A query has to be embedded with the model its stored vectors were made with, so
`MemoryClient` passes its own and `embedding_model` does not reach these searches.

### Every hit has cleared `min_similarity`

The similarity limit applies to keyword matches too. Callers rely on this: the topic
duplicate checks (`topic_dedup_content.py`, `topic_dedup_guard.py`) refuse a topic as soon
as one hit comes back.

Until 2026-12-26 keyword matches skipped the limit, so any short topic whose words all
appeared somewhere in one post was refused. "Local Text To Speech Model" was dropped as a
copy of "Chatterbox swallows minus signs", at 0.59 against a limit of 0.70. Of the 118
topics refused in the 30 days before, 84 weren't close to any post. Most were real
searches from Google autocomplete. Replayed with the fix, those 84 pass and the other 34
are still refused.

### When it fails

If hybrid search raises an error, the search falls back to simple search, so callers still
get an answer. You are told in three places: a warning in the log, a
`rag_engine_fallback` row in `audit_log` (counted on the Observability board), and a
Discord message.

A failed query embedding counts as an error. It used to return an empty list, which looked
the same as "nothing similar", and hid a wrong model address for weeks. `MemoryClient`
passes `local_llm_api_url` in for that reason: inside a container, `localhost` has no
Ollama.

#### Rerank scores are logits — normalized only for display

The cross-encoder rerank wrapper re-scores candidates with raw relevance
**logits** (`cross-encoder/ms-marco-MiniLM-L-6-v2`), not cosines. Live samples
span roughly **+6 … −10**, so `NodeWithScore.score` — and therefore
`MemoryHit.similarity` on the rerank path — is routinely negative. That is
correct for _ordering_ (higher = more relevant) but wrong to render verbatim: a
writer-prompt line reading `[similarity: -7.86]` is nonsense to a human or LLM.

`MemoryClient._search_via_rag_engine` therefore attaches a **display-only**
`MemoryHit.display_similarity` — the logistic sigmoid of the logit (0-1,
monotonic, so it preserves rerank order) — but _only on the rerank path_. It
stays `None` on the cosine + legacy paths, where `.similarity` is already a 0-1
cosine. Surfaces that render a number to a human/LLM (today:
`services/research_context.py::build_rag_context`'s internal-linking block) show
`display_similarity` when present, else fall back to `.similarity`. The
transform is `poindexter/memory/client.py::_rerank_logit_to_similarity`.

`.similarity` keeps the raw rerank score. **Never compare it with a cosine limit**: pass
`min_similarity` to the search instead.

### The writer's snippet retrieval is a separate, source-scoped path

The `canonical_blog` writer atom
(`modules/content/atoms/two_pass_writer._embed_and_fetch_snippets`)
does **not** go through `MemoryClient` — it runs its own
direct pgvector nearest-neighbour query for the "internal snippets"
it grounds the draft in. That query is **independently source-scoped**
via `_resolve_snippet_source_filter`, which reads `writer_rag_source_filter`, then
`rag_source_filter`, with a stricter empty-value rule: the
writer **never queries the embeddings table unfiltered**. An empty/unset
value falls back to the `posts` content allowlist rather than "all
tables", because the corpus is ~⅔ `claude_sessions` / `brain` / `audit`
ops-logs and grounding a published draft in operational telemetry
reproduces session transcripts / agent instructions into the post (the
2026-06 contamination incident; memory: `project_rag_corpus_pollution`).
A complementary deterministic **prompt-echo guard** in the same atom
strips any prompt preamble the writer model regurgitates as content —
see "Leaked prompts and plans" in [Anti-hallucination checks](anti-hallucination.md).

Because it is a separate path, the poindexter#1033 payload fix did not reach
it: the atom kept selecting `text_preview` while every `rag_engine` consumer
moved to `chunk_text`, leaving the **largest** consumer of retrieved text
grounding drafts in prefixes. It now selects
`COALESCE(chunk_text, text_preview)` like the rest, and the truncation happens
once — at prompt-build time, windowed onto `"{topic} — {angle}"`, the same
string that was embedded to retrieve the snippets.

#### Retrieval de-echo — MMR + near-duplicate ceiling

Source-scoping fixed _ops-log_ pollution, but `posts` itself becomes the
contaminant when topics cluster: the raw top-N nearest `posts` for a dense
topic are the same _sibling_ posts restating the same opening, and the writer
(instructed to draw ONLY from the snippets) parrots it. This is the **inverse
self-echo** failure — the 2026-06 "VRAM is the only currency" cluster where
four published posts opened near-identically, each echoing the last. Every
per-post QA rail scores a draft in isolation, so nothing catches it;
`qa.content_originality` flags it advisorily post-hoc (whole-post chunked scan,
so a self-echo anywhere in the body — not just the opening — is caught), and
this is the retrieval-side root fix.

`_embed_and_fetch_snippets` now selects a **diverse** grounding set from an
oversampled candidate pool rather than taking the raw top-N:

1. **Oversample** — fetch `writer_rag_two_pass_snippet_limit ×
writer_rag_candidate_multiplier` candidates (with their `embedding` +
   query-similarity) so the selector has room to work.
2. **Near-duplicate ceiling** — drop any candidate whose query cosine is
   `>= writer_rag_dedup_ceiling` (default `0.93`, above the corpus p95
   nearest-neighbour cosine of ~0.89 — so only the pathological near-republish
   tail is struck). **Fail-open**: if that would empty the pool, the originals
   are kept, so the ceiling can never zero grounding.
3. **MMR** — greedily maximise `λ·relevance − (1−λ)·max_sim_to_selected`
   (`writer_rag_mmr_lambda`, default `0.5`), so an echo cluster collapses to a
   single representative snippet and the remaining slots go to diverse posts.
   `writer_rag_mmr_lambda = 1.0` disables the diversity term (pure relevance —
   the MMR escape hatch).

All three knobs are DB-tunable app_settings. memory:
`project_rag_corpus_pollution` (the INVERSE self-echo failure).

## Turning stages on and off

```bash
poindexter settings set rag_rerank_enabled true    # needs the `rerank` extra
poindexter settings set rag_hybrid_enabled false   # meaning only
poindexter settings set rag_engine_enabled false   # simple search for everything
```

Measure before and after with [the eval harness](#running-it), not by looking at a few
results.

## Code

- [`services/rag_engine.py`](../../src/cofounder_agent/poindexter/services/rag_engine.py): hybrid search and the reranker
- [`memory/client.py`](../../src/cofounder_agent/poindexter/memory/client.py): the entry point, and simple search
- [`services/rag_excerpt.py`](../../src/cofounder_agent/poindexter/services/rag_excerpt.py): picks the best part of a chunk
- [`atoms/two_pass_writer.py`](../../src/cofounder_agent/poindexter/modules/content/atoms/two_pass_writer.py): the writer's snippets
- `tests/integration_db/test_hybrid_similarity_floor.py`: the similarity limit, on a real database

## Writer prompt-size observability (poindexter#868)

Every `content.generate_draft` run on the two-pass (niche) path records how
large the assembled writer prompt actually was, broken down by which part of
this RAG/research stack contributed how many characters. Fields live on
`atom_runs.metrics` (JSONB) for rows where `atom = 'content.generate_draft'`:

| Field                                    | What it measures                                                                                                                         |
| ---------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------- |
| `writer_prompt_draft_chars`              | Total size of the fully-rendered draft prompt                                                                                            |
| `writer_prompt_snippet_chars`            | Portion from this atom's own internal RAG snippet block                                                                                  |
| `writer_prompt_research_chars`           | Portion from the `research_context`/SOURCES block (caller-attached + `ResearchService.build_context()` + `build_rag_context()`, layered) |
| `writer_prompt_context_bundle_chars`     | Portion from the dev_diary GROUND TRUTH bundle (0 outside dev_diary)                                                                     |
| `writer_prompt_override_chars`           | Portion from the niche `writer_prompt_override` + operator `writing_style_reference`                                                     |
| `writer_prompt_internal_grounding_chars` | Portion from the #822 prior-work-anchor section                                                                                          |
| `writer_prompt_revise_chars`             | Sum of every QA-rescue revise-pass prompt for this task                                                                                  |
| `writer_prompt_revise_calls`             | How many revise passes ran (same value as `revision_loops`)                                                                              |

Visible on the **Pipeline** dashboard's "Writer Context Size" row. See
the design doc (`docs/superpowers/specs/2026-07-16-writer-prompt-size-metrics-design.md`)
for the full rationale and the forks considered.

> **Always filter `atom_runs.metrics` queries by `atom`.** Generic keys
> (`content_length`, `model_used`) are emitted by many nodes, so a query without
> an `atom = '<name>'` predicate blends unrelated nodes into a meaningless
> average. The `writer_prompt_*` fields come from `content.generate_draft`
> alone — one row per task.
>
> These fields only reach `atom_runs.metrics` as of
> [poindexter#873](https://github.com/Glad-Labs/poindexter/issues/873), which
> fixed the two points where `StageResult.metrics` was discarded on the
> graph_def path. Before that fix the panels read "No data".
