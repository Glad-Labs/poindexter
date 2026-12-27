# Multi-Model QA

**File:** `src/cofounder_agent/poindexter/modules/content/multi_model_qa.py`
**Tested by:** `src/cofounder_agent/tests/unit/services/test_multi_model_qa.py`
**Last reviewed:** 2026-12-26

## What it does

`MultiModelQA` is the library behind the article QA checks. Each check is its
own step on the pipeline graph (a `qa.*` atom), and most of them call one method
here: the critic, DeepEval, Ragas, citations, topic delivery, consistency, image
relevance, the rendered preview, and web fact-check.

Each check returns a `ReviewerResult`. `qa.aggregate` combines them into the
final score and the decision to approve, rewrite or reject.

The checks differ on purpose. Fixed rules catch what models miss, a second model
catches what the writer's model misses, and web fact-check covers products newer
than either model.

**`MultiModelQA.review()` is not how articles are checked.** It ran everything in
one call until June 2026. Nothing calls it now, and three of its checks
(`url_verifier` and the two `guardrails_*`) have no atom, so they no longer run.

## Public API

- `MultiModelQA(pool, settings_service=None, *, site_config)`
- `ReviewerResult(reviewer, approved, score, feedback, provider, advisory=False)`
- `format_qa_feedback_from_reviews(qa_reviews, final_score, approved, max_chars)`:
  the feedback text you see when reviewing. It is stored in
  `pipeline_versions.qa_feedback`.

Whether a check runs, and whether it can reject a draft, is set per check in the
[`qa_gates` table](./qa_gates_db.md).

## Configuration

All settings come from `app_settings` via the injected `settings_service`.

Aggregation:

- `qa_validator_weight` (default `0.4`) — programmatic validator weight.
- `qa_critic_weight` (default `0.6`) — Ollama/Anthropic/Google critic weight.
- `qa_gate_weight` (seeded `0`; the code's fallback is `0.3`) — weight for
  consistency, vision, web fact-check, URL gates.
- `qa_final_score_threshold` (seeded `80`) — approval cut-off.
- `qa_consistency_veto_threshold` (seeded `30`) — consistency gate is
  advisory unless its score drops below this.
- `content_validator_warning_qa_penalty` (default `3` points/warning) —
  per-warning penalty applied to the final aggregated score (GH-91).

Critic:

- `pipeline_critic_model` (default `phi4:14b`) — primary critic.
- `qa_fallback_critic_model` (default `qwen2.5:32b`) — fallback when the
  primary returns empty or errors.
- `qa_thinking_model_max_tokens` (default `8000`) — used for thinking
  models like `glm-4.7`, `qwen3:30b`.
- `qa_standard_max_tokens` (seeded `4096`) — non-thinking models.
- `qa_temperature` (default `0.3`) — both critic and gates.
- `electricity_rate_kwh` — local critic cost telemetry input.

Gates (mostly opt-in):

- `qa_web_factcheck_enabled` (default `true`) — DuckDuckGo verification
  of product/spec claims.
- `qa_web_factcheck_match_ratio` (default `0.6`) — fraction of a claim's
  key terms that must appear in the search snippets to mark it VERIFIED.
- `qa_web_factcheck_num_results` / `_snippet_chars` / `_min_term_len` /
  `_max_claims` (defaults `3` / `500` / `2` / `3`) — search breadth and the
  claim-matching heuristics (previously hardcoded literals in the rail).
- `qa_citation_verify_enabled` (default `true`) — HTTP HEAD for cited URLs.
- `qa_citation_max_dead_ratio` (default `0.30`).
- `qa_citation_min_count` (default `0`).
- `qa_citation_timeout_seconds` (default `8.0`).
- `qa_vision_check_enabled` (seeded `true`) — inline image relevance
  via vision model (~10s/image).
- `qa_vision_model` (default `qwen3-vl:30b-a3b-instruct`).
- `qa_vision_max_images` (default `3`).
- `qa_vision_pass_threshold` (default `60`).
- `qa_vision_num_predict` (default `1024`) — output-token budget for the
  vision legs (shared by image-relevance + rendered-preview).
- `qa_vision_thinking_num_predict` (default `8000`) — the larger budget a
  _thinking_ vision model (e.g. `qwen3-vl`) gets so its `<think>` trace does
  not exhaust the budget before the JSON scores are emitted.
- `qa_preview_screenshot_enabled` (seeded `true`) — full-page
  screenshot of the draft's preview page + vision review. `qa.vision` renders
  the in-flight draft in-process (`services.preview_page`) because the served
  `/preview/{token}` page does not exist yet at QA time; see
  [../preview-links.md](../preview-links.md).
- `qa_preview_vision_model` (default `qwen3-vl:30b-a3b-instruct`).
- `qa_preview_pass_threshold` (default `70`).
- `qa_preview_viewport_width/height` (defaults `1280` × `1024`).
- `qa_gate_max_tokens` / `qa_gate_timeout_seconds` (seeded `600` / `240`).

## Dependencies

- **Reads from:**
  - `modules.content.content_validator.validate_content` (called by
    `qa.programmatic`).
  - `services.citation_verifier` (HTTP HEAD path).
  - `services.web_research.WebResearcher` (DuckDuckGo fact check).
  - `services.preview_screenshot.capture_html_tiles` (Playwright; the
    `qa.vision` leg's in-process render, cut into viewport-sized tiles the
    judge can read) and `capture_preview_screenshot` (the legacy URL path).
  - `services.vision_image_budget` — what an image costs the judge in context
    tokens; `_clamp_preview_tiles` uses it to keep the tile count inside the
    pinned judge's context.
  - `capture_html_tiles` also returns `PageFacts` (images that failed to load,
    horizontal overflow) read from the same browser session.
    `_check_rendered_preview_outcome` gives them to the prompt as exact facts and
    enforces them itself through `measured_issues`: they lead the review's issues,
    cap the score one under `qa_preview_pass_threshold` and un-approve it.
  - `services.preview_page.render_preview_page` — the page `qa.vision`
    screenshots, the same renderer `GET /preview/{token}` serves.
  - `services.ollama_client.OllamaClient` (deliberately concrete — it
    exposes `configure_electricity` + `check_health` features the
    Provider Protocol does not).
  - `services.cost_lookup` for per-token cost; the critic model is the `pipeline_critic_model` per-step pin (the `cost_tier.*` resolution was removed in PR #1907 — it had replaced the deleted `services.model_router.get_model_router` after the 2026-05-08 Phase 2 cleanup). See [`../cost-tier-routing.md`](../cost-tier-routing.md).
- **Writes to:**
  - `audit_log` via `audit_log_bg` for `critic_fallback` events.
  - Cost rows return through the caller (the `qa.*` rail atoms that
    replaced the `cross_model_qa` stage in #355) which persists them to
    `cost_logs`.
- **External APIs:**
  - Local Ollama HTTP (critic, gates, vision, web-factcheck post-processing).
  - Outbound HTTP HEAD/GET for citation checks and image download.
  - DuckDuckGo via `WebResearcher`.

## Failure modes

- **The fixed-rule check finds a critical issue** — the draft is rejected, but
  the other checks still run, so you see all their feedback.
- **Ollama unreachable / health check times out** — the critic and the
  model-based checks produce no review. A required check with no review
  rejects the draft; `qa.aggregate` first tries
  the critic, topic-delivery and consistency checks once more.
  Visible in logs as `[MULTI_QA] Ollama not available` or `health check
timed out after 5s`. Watch the `critic_fallback` audit event for
  primary-critic failures that triggered the fallback chain.
- **Critic returns unparseable JSON** — logged as warning with first
  200 chars, then the fallback model is tried. If neither gives a usable
  answer there is no critic review, and the critic is a required check.
- **Dead links** — `citation_verifier` fails the draft when the share of dead
  links passes `qa_citation_max_dead_ratio`.
- **Vision model OOM / timeout** — gates return `None`, no veto
  applied. Increase `qa_gate_timeout_seconds` or disable the gate.
- **Vision gate "passed open" (`vision_scorer_unavailable` finding)** —
  the `qa.vision` atom failed open (didn't block) because neither the
  image-relevance nor the rendered-preview leg produced a _scoreable_
  verdict. This does **not** mean the vision model is down: on the observed
  runs (2026-07-12) it acquired the GPU and spent thousands of tokens, then
  the leg still returned no scores. **Root cause:** `qwen3-vl` is a _thinking_
  model whose `<think>` trace shares the `num_predict` budget with the JSON
  answer; at the 1024 base the trace exhausts the budget before the scores
  are emitted, so the leg returns `None`. Fixed by
  `_maybe_bump_vision_thinking_budget`, which raises the budget to
  `qa_vision_thinking_num_predict` (default 8000) for thinking vision models,
  mirroring the text critic. Every no-verdict path also logs a specific
  `[VISION_QA] …` **WARNING** (shipped to Loki) naming the cause (unreachable
  model, unparseable/empty response, unreadable images, missing handle).
  Defense-in-depth: the cost-logging pool falls back to `site_config._pool`
  via the shared `resolve_pool` helper (with a loud `[POOL]` warning) when the
  threaded `database_service` carries no live pool — so a genuine handle gap is
  caught, not silent. NB: the earlier "pool is None" diagnosis was a
  `cost_logs` NULL-`task_id` artifact (the dispatch did happen). Triage: read
  the `[VISION_QA]` / `[POOL]` WARNING for the run, not just the page.
- **Web fact-check rate-limited** — DuckDuckGo errors are caught and
  logged as `[WEB_FACTCHECK] Failed (non-fatal)`. Reviewer skipped.

## Common ops

- **Let more drafts through:** lower `qa_final_score_threshold`, or lower
  `qa_critic_weight` so the critic counts for less. Both apply to every niche.
- **Swap critic model:** `poindexter settings set pipeline_critic_model
ollama/glm-4.7` (or `anthropic/claude-haiku-4-5` for cloud — note
  cost guard interactions).
- **Turn off image checks:** `qa_vision_check_enabled=false`.
- **Rendered-preview check:** on by default (`qa_preview_screenshot_enabled`). No URL is involved: `qa.vision`
  renders the draft in-process. A leg that is on but produces no verdict
  emits `qa_rail_degraded` with `rail=rendered_preview` naming the cause.
- **Audit recent critic fallbacks:**
  `SELECT timestamp, details FROM audit_log WHERE event_type = 'critic_fallback' ORDER BY timestamp DESC LIMIT 50;`
- **Read the full feedback for a specific task:**
  `SELECT version, qa_feedback FROM pipeline_versions WHERE task_id = '<uuid>' ORDER BY version DESC;`

## See also

- `docs/architecture/anti-hallucination.md` — full reviewer catalogue +
  pipeline ordering.
- `docs/architecture/services/content_router_service.md` — the calling
  pipeline.
- `project_qa_critic_cutoff` (operator design note)
  — why the web fact-check gate exists.
- `project_multi_model_qa` (operator design note)
  — design vision for adversarial multi-model review.
