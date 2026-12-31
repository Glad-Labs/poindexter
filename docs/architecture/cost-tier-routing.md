# Model selection: per-step pins

**Status:** Active. Each pipeline step reads its own `*_model` `app_settings`
pin and fails loud when it's unset. The earlier `cost_tier.<tier>.model`
indirection (a five-tier `free`/`budget`/`standard`/`premium`/`flagship` ladder
resolved by `resolve_tier_model()`) was **removed in PR #1907** in favour of
granular per-step control. The filename is kept for URL stability; the doc now
describes the per-step-pin model that replaced it.

> **Migrating from the tier API?** Replace `resolve_tier_model(pool, "standard")`
> at a call site with a direct read of that step's `*_model` pin (see the
> inventory below), and seed the pin in `settings_defaults.py` /
> `0000_baseline.seeds.sql`. No install carries `cost_tier.*.model` rows any
> more: the migration that dropped them is folded into the baseline.

## Why this exists

Pre-2026-05, ~22 production call sites embedded specific LLM model identifiers as
Python literals — `"gemma3:27b"`, `"llama3:latest"`, `"qwen3-coder:30b"`, etc.
Each was hardcoded for the model that worked best at that call site at that time.
The cost: every operator running a fork had to either accept Matt's specific
model selection or fork the code. There was no DB-tunable seam.

Per-step pins make model selection a configuration concern, not a code concern.
Each call site reads a **named `*_model` setting scoped to that step**, and the
operator's `app_settings` row decides which concrete model fires there. Tuning
one step never moves another.

The tier API was an intermediate step toward this (it replaced the literals with
a five-tier ladder), but the ladder coupled unrelated steps: changing
`cost_tier.standard.model` moved the writer, the critic, title-gen, podcast
scripts, social copy, and image-search-query gen all at once. Per-step pins
decouple them — the granularity the ladder gave up.

## Two decoupled axes — only one was removed

Model selection and provider selection are **separate** namespaces. Removing the
tier→model bridge did not touch the tier→provider one:

| Axis                | Key shape                            | Status                                                                                     |
| ------------------- | ------------------------------------ | ------------------------------------------------------------------------------------------ |
| tier → **model**    | `cost_tier.<tier>.model`             | **Removed** (PR #1907). Each step reads its own `*_model` pin instead.                     |
| tier → **provider** | `plugin.llm_provider.primary.<tier>` | **Kept.** `dispatch_complete(..., tier="standard")` still selects the provider for a call. |

`dispatch_complete` still takes a `tier=` kwarg — it routes to the provider
(`ollama_native` / `litellm` / …) configured for that tier. The model passed to
it now comes from the call site's own pin, not from a tier→model lookup.

## The contract: fail loud, no silent default

Every step resolves its pin and **does not fall back to a hardcoded literal**.
Per `feedback_no_silent_defaults.md`, an unset pin is a
configuration bug, not a quiet default. The reaction depends on whether the step
is on the critical content path:

- **Critical steps** (critic, the LLM-judge QA rails, social copy) →
  `notify_operator(critical=True)` + raise. The step fails loudly rather than
  degrade output quality silently.
- **Non-critical enhancers** (title regen, the media/video director stages, the
  image-gen prompt synthesiser) → log + soft-skip or return `None`, so a missing
  optional pin degrades that one enhancement without killing the post. Several
  still `notify_operator(critical=False)` so the gap is visible.

```python
# Critical-step shape (e.g. the QA critic):
model = (site_config.get("pipeline_critic_model") or "").strip()
if not model:
    await notify_operator(
        "multi_model_qa: pipeline_critic_model is unset — QA critic cannot run",
        critical=True, site_config=site_config,
    )
    raise RuntimeError("no critic model configured — set pipeline_critic_model")
return model.removeprefix("ollama/")  # OllamaClient wants the bare name
```

## Per-step pin inventory

The model-selecting call sites of the content, media, QA and ops paths, and the
pin each one reads. To move a step to a different model, set its pin; nothing
else is affected. "Local writer" is the resolver described
[below](#satellite-phases-the-local-writer-resolver).

| Call site                                                | Pin (`app_settings` key)                                              | On unset                                                         |
| -------------------------------------------------------- | --------------------------------------------------------------------- | ---------------------------------------------------------------- |
| `two_pass_writer` (writer on `canonical_blog`)           | `pipeline_writer_model`                                               | raise; the draft fails                                           |
| `ai_content_generator` (direct writer path)              | `pipeline_writer_model` → `pipeline_fallback_model`                   | logs "no writer model configured" and serves template filler     |
| `multi_model_qa` critic + gate critics                   | `pipeline_critic_model` → `qa_fallback_critic_model`                  | notify(critical) + raise                                         |
| `qa.rewrite` (QA rescue)                                 | `qa_rewrite_model` → `pipeline_writer_model`                          | raise                                                            |
| `qa.title_coherence`, `qa.person_mention`                | own pin → `pipeline_seo_model` → `pipeline_local_writer_model`        | dispatcher default                                               |
| `self_review` (detect)                                   | `writer_self_review_review_model` → `writer_self_review_model`        | as below                                                         |
| `self_review` (revise)                                   | `writer_self_review_model`                                            | notify(advisory) + raise; the step is skipped                    |
| `title_generation`                                       | `pipeline_title_model` → `pipeline_writer_model`                      | notify(advisory) + return None                                   |
| `seo.*` metadata atoms                                   | `pipeline_seo_model` → `pipeline_writer_model`                        | code-written metadata, logged                                    |
| `podcast_service` (script generation)                    | `podcast_script_model` → `default_ollama_model`                       | notify + regex-script fallback                                   |
| `image_providers.pexels` (search-query gen)              | `image_search_query_model`                                            | notify(advisory) + searches on the raw topic                     |
| `image_decision_agent` (image direction)                 | `model_role_image_decision`                                           | notify(advisory) + empty plan                                    |
| `image_providers.ai_generation` (image-gen prompt synth) | `image_prompt_model`                                                  | soft fallback prompt                                             |
| `stages.generate_media_scripts`                          | `video_scene_model` → `default_ollama_model`                          | skip stage (non-critical)                                        |
| `stages.generate_video_shot_list` / `review_…`           | `video_director_model` → `video_scene_model` → `default_ollama_model` | skip stage (non-critical)                                        |
| `screenplay` (video stories)                             | `story_writer_model` → local writer                                   | raise                                                            |
| `news_shorts` (Short script)                             | `news_shorts_script_model` → `video_director_model`                   | the run stops with that reason                                   |
| `post_summaries` (AI-search summaries)                   | `post_summary_model` → local writer                                   | raise                                                            |
| `taste_review` (topic and draft taste)                   | `taste_review_model` → local writer                                   | raise                                                            |
| `retention_embeddings_collapse`                          | `memory_compression_summary_model`                                    | raise; nothing is deleted, and the policy's `last_error` says so |
| `retention_summarize_to_table`                           | `memory_compression_summary_model`                                    | notify(critical) + a joined preview instead of a summary         |
| `social_poster` (social copy gen)                        | `social_poster_fallback_model`                                        | notify(critical) + raise                                         |
| `ragas_eval` (judge model)                               | `ragas_judge_model`                                                   | notify(critical) + raise                                         |
| `deepeval_rails` (judge model)                           | `deepeval_judge_model`                                                | notify(critical) + raise                                         |
| `self_consistency_rail` (agreement probe)                | local writer                                                          | advisory — degrade to skipped                                    |
| `narrate_bundle` (dev-diary narration)                   | local writer                                                          | raise                                                            |
| `pipeline_architect` (graph composition)                 | `pipeline_architect_model` → local writer                             | raise                                                            |
| `triage_routes` (alert triage)                           | `ops_triage_writer_model` → local writer                              | advisory — empty diagnosis                                       |
| `remediation_routes` (firefighter select)                | `ops_firefighter_model` → local writer                                | advisory — degrade to abstain                                    |

The list is the main paths, not every pin. `docs/reference/app-settings.md` has
them all.

The two LLM-judge advisory rails (`ragas_eval`, `deepeval_rails`) and the two
hygiene-summary jobs (`retention_embeddings_collapse`, `retention_summarize_to_table`)
should point at a **sub-writer-size** model (e.g. `ollama/phi4:14b`, ~8 GB) so
background/advisory work doesn't load the ~17 GB writer into VRAM. That contract
is pinned by `tests/unit/services/migrations/test_hygiene_summary_model_rightsize.py`.

### Satellite phases: the local-writer resolver

**Satellite** phases — the `self_consistency` QA probe, the `narrate_bundle`
dev-diary writer, the `pipeline_architect` graph-composition LLM, the
`triage_routes` / `remediation_routes` firefighter routers, and since then the
screenplay, post-summary and taste-review steps — need a writer-grade model but
must not bill cloud prices because the writer does. They bill only when their own
pin names a cloud model. Without one they resolve through
`llm_text.resolve_local_writer_model`, which returns the
`pipeline_local_writer_model` pin, else `pipeline_writer_model` **only when it
is itself local** (reusing `dispatcher._is_paid_llm_call` to decide), else fails
loud. This closes the 2026-07-07 **Sonnet-canary** leak: pinning
`pipeline_writer_model` to a paid model for a blog-writer experiment used to bill
the self-consistency probe (~247 calls / 10 days) and every dev-diary post at
cloud rates, because both resolved the writer via the shared `resolve_writer_model`
(formerly `resolve_local_model` — Glad-Labs/poindexter#866 renamed it, since it
may resolve a paid/cloud model, so "local" was a misnomer; the old name is kept
as a back-compat alias). The architect and the two firefighter routers
were the same latent class — dormant at migration (0 cloud `cost_logs` rows / 10
days) but a paid-writer pin would have leaked into them too, so they moved onto
the resolver to finish the pattern (Refs Glad-Labs/poindexter#866).
`pipeline_local_writer_model` defaults to **empty** and self-adjusts to the writer
on all-local installs (zero config); set it to a local Ollama tag on any install
running a **paid** writer. The main blog draft is unaffected — it has its own
resolver in `ai_content_generator` and still honors `pipeline_writer_model`.

## What didn't migrate (and why)

Some model references are deliberately **not** per-step pins:

- **Model-class detection** — sites doing `is_thinking_model(model)` branch on
  whether a model emits `<think>…</think>` blocks (a capability test), not a
  model choice. Routed through `services.llm_providers.thinking_models`, which
  reads `app_settings.thinking_model_substrings` (a JSON array).
- **Reference / canonical-default tables** — `cost_guard.py`'s energy-per-1K-Wh
  table, each provider plugin's `default_model`, and `settings_defaults.py`
  seed defaults. Already overridable per-row; not model-selection codepaths.

## How operators tune the system

### "I want the QA critic on a heavier local model"

```sql
UPDATE app_settings SET value = 'ollama/qwen2.5:72b' WHERE key = 'pipeline_critic_model';
```

Affects only the critic — the writer, title-gen, podcast, etc. are untouched
(each has its own pin). Under the old tier ladder this single change moved all of
them; that coupling is what per-step pins removed.

### "I want image-decision on a more accurate model"

```sql
UPDATE app_settings SET value = 'ollama/gemma3:27b' WHERE key = 'model_role_image_decision';
```

### "I want a cloud model on one of these pins"

Point the pin at the model
(`poindexter settings set pipeline_critic_model anthropic/claude-sonnet-5`), then
set up three things before the first call succeeds. All three live in `app_settings`; nothing goes in
container env files.

1. **Credential.** Put the API key in the matching `is_secret=true` row —
   `anthropic_api_key` / `openai_api_key` / `gemini_api_key`. At startup the
   worker AND the Prefect flow subprocess run
   `configure_cloud_api_keys` (`services/llm_providers/litellm_provider.py`),
   which stamps the decrypted value into the `*_API_KEY` env var LiteLLM
   auto-discovers. Empty rows are the normal local-only state and stamp
   nothing.
2. **Paid-endpoint gate.** The provider refuses non-local models until you
   opt in:

   ```bash
   poindexter settings set plugin.llm_provider.litellm.allow_paid_base_url true
   ```

3. **Budget headroom.** `daily_spend_limit_usd` / `monthly_spend_limit_usd`
   are enforced before every paid dispatch (fails closed). Size them for the
   expected traffic or calls past the cap run on a local model instead (see
   [Cost guard](services/cost_guard.md)).

One knob to know about: cloud calls that don't pass an explicit `max_tokens`
get the `cloud_max_tokens` floor (default 8192, tunable on the same nested
`config` object). LiteLLM's own Anthropic default is 4096, and
adaptive-thinking Claude models (Sonnet 5+) spend thinking + visible text from
that one budget — 4096 truncates long-form drafts mid-word. Local prefixes are
never capped by this.

### "I want to see which model fired for which call"

Every call goes through `cost_logs` (the LiteLLM cost-tracking path), which
records `model`, `input_tokens`, `output_tokens`, `cost_usd` and `phase` (the
step that made the call). The Cost & Analytics dashboard shows them.

## Reasoning models and structured extraction

Independent of model selection, two guards handle reasoning models (e.g.
`glm-4.7-5090`) that can emit all their tokens into a thinking channel and return
an **empty `content`** field under JSON mode — which used to crash structured
extraction (`json.loads("")`):

1. **Separate model for structured extraction.** `resolve_structured_model()`
   reads `structured_extraction_model` (default `gemma3:27b`, a JSON-reliable
   instruct model) instead of the writer pin, so a reasoning writer doesn't break
   extraction:

   ```sql
   UPDATE app_settings SET value = 'ollama/gemma3:27b' WHERE key = 'structured_extraction_model';
   ```

2. **Reasoning-content fallback in the provider.** When `LiteLLMProvider` gets an
   empty `content` it recovers the payload from the response's `reasoning_content`
   (stripping any `<think>` wrapper). Toggle via
   `plugin.llm_provider.litellm.config.reasoning_content_fallback` (default
   `true`). It triggers on the observed empty-content symptom, so it catches new
   reasoning models even before they're added to `thinking_model_substrings`.

## Related docs

- [`docs/reference/app-settings.md`](../reference/app-settings.md) — every settings key, including the per-step `*_model` pins
- [`docs/architecture/services/litellm_provider.md`](services/litellm_provider.md) — the provider that consumes the resolved model + tracks cost
- [`docs/architecture/anti-hallucination.md`](anti-hallucination.md) — the QA rails whose judge models are per-step pins
