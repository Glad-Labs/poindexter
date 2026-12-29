"""
Unified AI Content Generator Service

Handles blog post generation by routing every LLM call through the
LLMProvider dispatcher (``services/llm_providers/dispatcher.py``) so
LiteLLM is the single trip point for cost tracking + Langfuse OTLP
spans + provider routing.

Features:
- Per-step writer-model resolution (operator pins via
  ``app_settings.pipeline_writer_model``; per-task override via
  ``models_by_phase`` still honored)
- Self-checking and validation throughout generation
- Quality assurance with refinement loops
- Content metrics and performance tracking
- Cost / token attribution surfaced from the dispatcher's Completion

ASYNC-FIRST: All I/O operations use httpx async client (no blocking calls)

v2.9 (Glad-Labs/poindexter#407): the writer pipeline now routes through
``dispatch_complete`` instead of constructing ``OllamaClient`` directly.
Migration 0160 flipped every cost tier's provider to ``litellm``, so
each call now passes through ``litellm.acompletion`` — which fires the
``langfuse_otel`` success/failure callback registered at lifespan
startup (``main.py``). Net effect: every writer call lands a Langfuse
trace with prompt + cost + model attribution.

HuggingFace fallback path removed in v2.8 per the no-paid-APIs policy —
the HF gate was always returning False via ProviderChecker in
production, so the ~70 LOC of HF retry plumbing was dead weight.
"""

import asyncio
import re
import time
from datetime import datetime, timezone
from typing import Any

import httpx

from poindexter.services.data_chart import prompt_block as data_chart_prompt_block
from poindexter.services.logger_config import get_logger
from poindexter.services.media_subject_policy import resolve_media_policy, writer_image_subject_rule
from poindexter.services.prompt_manager import get_prompt_manager
from poindexter.services.rag_excerpt import excerpt_around_query

# Phase-2c (#272): the module-global ``site_config`` + ``set_site_config``
# shim + ``_resolve_module_site_config`` helper were removed.
# ``AIContentGenerator.__init__`` requires a ``site_config=`` kwarg; the
# free functions ``generate_with_context`` + ``_resolve_rag_writer_model``
# require a ``site_config=`` kwarg too. Callers thread the run-bound
# instance (stages → ``context.get("site_config")``; the
# ``two_pass_writer`` atom → its run-bound SiteConfig). This module is no
# longer in ``di_wiring.WIRED_MODULES``.


logger = get_logger(__name__)


def _describe_chart_targets(site_config: Any) -> str:
    """Render the ``[CHART: …]`` allowlist for the writer prompt.

    Thin wrapper over ``services.chart_catalog`` — the writer can only name a
    catalogued key, so the prompt must enumerate them or the model invents
    plausible ones that each resolve to an empty slot.
    """
    from poindexter.services.chart_catalog import describe_for_prompt

    try:
        return describe_for_prompt(site_config)
    except Exception as e:  # noqa: BLE001
        # A catalog problem must not take the whole draft down with a
        # KeyError-shaped prompt failure; the resolver logs loudly on its own
        # when a marker actually tries to resolve.
        logger.warning("[chart_targets] catalog unreadable: %s", e)
        return "none available — do not use [CHART: …] markers"


def _describe_screenshot_targets(site_config: Any) -> str:
    """Render the ``[SCREENSHOT: …]`` allowlist for the writer prompt.

    The writer can only name a target the operator has configured, so the
    prompt has to enumerate them — otherwise the model invents plausible keys
    and every one resolves to an empty slot plus a finding. An install with no
    configured targets gets an explicit "none", which the prompt reads as
    "don't place screenshot markers".
    """
    from poindexter.services.image_providers.screenshot import parse_targets

    if site_config is None:
        return "none configured — do not use [SCREENSHOT: …] markers"
    try:
        targets = parse_targets(
            site_config.get("plugin.image_provider.screenshot.targets", ""),
        )
    except Exception as e:
        # A malformed allowlist must not take the whole draft down with a
        # KeyError-shaped prompt failure; the provider logs the parse error
        # loudly on its own when a marker actually tries to resolve.
        logger.warning("[screenshot_targets] allowlist unreadable: %s", e)
        return "none configured — do not use [SCREENSHOT: …] markers"

    if not targets:
        return "none configured — do not use [SCREENSHOT: …] markers"
    return "\n".join(
        f"- {key}: {spec.get('alt') or spec.get('description') or key}"
        for key, spec in sorted(targets.items())
    )


_SCREENSHOTS_OFF_TOPIC = (
    "none for this post — it is not about this system, so do not use "
    "[SCREENSHOT: …] markers"
)


def is_post_about_this_system(
    site_config: Any, *, topic_kind: str | None, texts: tuple[str, ...] = (),
) -> bool:
    """Should this post be offered the operator's dashboards as evidence?

    ``[SCREENSHOT:]`` exists for posts about Poindexter itself (poindexter#1002:
    "Poindexter writes about Poindexter"). The prompt used to enumerate the
    allowlist on EVERY draft with no topic gate, and the writer took the offer
    where it made no sense — a Findings-board capture was the sole image on a
    post about forever chemicals (2026-09-05), and a QA Rails capture on posts
    about a MUD, web tricks, and a dad's 90s coding advice. Two signals decide,
    both operator-tunable and OR-ed:

    * ``screenshot_topic_kinds`` (CSV, default ``internal``) — the topic
      batch's ``picked_candidate_kind``. Internal candidates are drawn from the
      operator's own prior work, so a post built on one is about this system by
      construction; external candidates come from HN / RSS / search.
    * ``screenshot_topic_keywords`` (CSV, default ``poindexter``) — a
      case-insensitive substring match over ``texts`` (topic, angle, tags), for
      operator-created tasks that carry no batch lineage.

    Both CSVs empty means no post qualifies — the allowlist is then never
    offered, which is the explicit way to switch screenshots off.
    """
    if site_config is None:
        return False
    try:
        kinds = {k.lower() for k in site_config.get_list("screenshot_topic_kinds", "internal")}
        keywords = [k.lower() for k in site_config.get_list("screenshot_topic_keywords", "poindexter")]
    except Exception as e:  # noqa: BLE001 — a config stub must not fail the draft
        logger.warning("[screenshot_targets] topic gate settings unreadable: %s", e)
        return False
    if (topic_kind or "").strip().lower() in kinds and kinds:
        return True
    haystack = " ".join(t for t in texts if t).lower()
    return any(kw in haystack for kw in keywords if kw)


def screenshot_targets_for_post(
    site_config: Any, *, topic_kind: str | None, texts: tuple[str, ...] = (),
) -> str:
    """The ``{screenshot_targets}`` prompt block, gated on the post's subject.

    Off-topic posts get an explicit "none for this post" line rather than an
    empty list, for the same reason an unconfigured install does: a blank list
    is one the model fills in with guesses.
    """
    if not is_post_about_this_system(site_config, topic_kind=topic_kind, texts=texts):
        return _SCREENSHOTS_OFF_TOPIC
    return _describe_screenshot_targets(site_config)


class ContentValidationResult:
    """Result of content validation check"""

    def __init__(
        self,
        is_valid: bool,
        quality_score: float,
        issues: list[str] | None = None,
        feedback: str = "",
    ):
        self.is_valid = is_valid
        self.quality_score = quality_score  # 0-10 scale
        self.issues = issues if issues is not None else []
        self.feedback = feedback


class AIContentGenerator:
    """Unified content generation with provider fallback and self-checking"""

    def __init__(
        self,
        quality_threshold: float = 5.0,
        *,
        site_config: Any,
        platform: Any = None,
    ):
        """Initialize content generator

        Args:
            quality_threshold: Minimum quality score (0-10) for content acceptance
            site_config: REQUIRED DI seam (#272 Phase-2c). Callers thread
                the run-bound instance (the ``generate_content`` stage via
                ``get_content_generator(site_config=...)``).
        """
        self.quality_threshold = quality_threshold
        # Every instance-method read goes through ``self._site_config``.
        self._site_config = site_config
        # Seam 1 Wave 3f (#667): platform handle for dispatch.complete.
        self._platform = platform
        self.ollama_available = False
        self.ollama_checked = False  # Track if we've checked Ollama async
        self.generation_attempts = 0
        # #198: tunable via app_settings so operators can widen/tighten
        # refinement loops without a redeploy.
        _sc = self._site_config
        self.max_refinement_attempts = _sc.get_int("content_gen_max_refinement_attempts", 3)

        logger.info("AIContentGenerator initialized (Ollama check deferred to first async call)")

    async def _check_ollama_async(self):
        """Async check if Ollama is running - call this once before using Ollama"""
        if self.ollama_checked:
            logger.debug("Ollama already checked previously: %s", self.ollama_available)
            return

        _sc = self._site_config
        ollama_url = _sc.get("ollama_base_url") or _sc.get("ollama_host", "http://host.docker.internal:11434")
        logger.info("Checking if Ollama server is running at %s...", ollama_url)
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(5.0, connect=2.0)
            ) as client:
                response = await client.get(f"{ollama_url}/api/tags", timeout=5)
                self.ollama_available = response.status_code == 200

            if self.ollama_available:
                logger.info("[OK] Ollama IS running at %s", ollama_url)
            else:
                logger.warning("Ollama returned non-200 status: %s", response.status_code)
        except Exception as e:
            logger.warning("Ollama health check failed: %s: %s", type(e).__name__, e)
            self.ollama_available = False
        finally:
            self.ollama_checked = True

    async def _populate_internal_links_cache(self):
        """Fetch published post titles + slugs so the LLM can include real internal links."""
        try:
            _sc = self._site_config
            site_url = _sc.get("site_url", "")

            import asyncpg
            # brain.bootstrap.resolve_database_url() is the canonical DSN
            # resolver across the project — it already checks
            # LOCAL_DATABASE_URL / DATABASE_URL / bootstrap.toml in order,
            # so services shouldn't reach into os.getenv directly.
            try:
                from poindexter.brain.bootstrap import resolve_database_url
                dsn = resolve_database_url() or ""
            except Exception:
                dsn = ""
            if not dsn:
                self._internal_links_cache = []
                return

            conn = await asyncpg.connect(dsn)
            try:
                rows = await conn.fetch(
                    "SELECT title, slug FROM posts WHERE status = 'published' ORDER BY published_at DESC"
                )
                # Every published slug is a real link target, for the link
                # scrub: the writer also meets older posts, as snippets. Only
                # the newest 20 are listed in the prompt.
                self._published_slugs = {row["slug"] for row in rows}
                self._internal_links_cache = [
                    f"- \"{row['title']}\" -> {site_url}/posts/{row['slug']}"
                    for row in rows[:20]
                ]
                logger.info("[INTERNAL_LINKS] Loaded %d published posts for linking", len(rows))
            finally:
                await conn.close()
        except Exception as e:
            logger.debug("[INTERNAL_LINKS] Failed to load internal links: %s", e)
            self._internal_links_cache = []

    @staticmethod
    def _completion_truncated(completion: Any) -> bool:
        """True when the provider reports the completion stopped at its
        output-token cap rather than finishing — LiteLLM/OpenAI ``length``,
        Anthropic ``max_tokens``, Ollama ``done_reason='length'``, all
        normalized onto ``finish_reason`` by the provider layer."""
        finish = str(getattr(completion, "finish_reason", "") or "").strip().lower()
        return finish in {"length", "max_tokens"}

    async def _dispatch_with_truncation_retry(
        self,
        *,
        pool: Any,
        messages: list[dict[str, str]],
        model_name: str,
        max_tokens: int,
    ) -> Any:
        """``dispatch.complete`` with one bounded cap-bump retry on truncation.

        A completion that stops at ``max_tokens`` is guillotined mid-word —
        unusable, and previously undetected until the QA critic burned a
        full LLM pass to say so (Glad-Labs/poindexter#984). Retry once at
        ``content_gen_truncation_retry_mult`` × the cap; callers re-check
        :meth:`_completion_truncated` and treat a still-truncated result as
        a failed attempt.
        """
        completion = await self._platform.dispatch.complete(
            pool=pool,
            messages=messages,
            model=model_name,
            tier="standard",
            max_tokens=max_tokens,
        )
        if not self._completion_truncated(completion):
            return completion
        retry_mult = self._site_config.get_float(
            "content_gen_truncation_retry_mult", 2.0
        )
        raised_cap = int(max_tokens * retry_mult)
        logger.warning(
            "      Output hit the %d-token cap (finish_reason=length) — "
            "retrying %s once at %d tokens",
            max_tokens, model_name, raised_cap,
        )
        return await self._platform.dispatch.complete(
            pool=pool,
            messages=messages,
            model=model_name,
            tier="standard",
            max_tokens=raised_cap,
        )

    def _validate_content(
        self, content: str, topic: str, target_length: int
    ) -> ContentValidationResult:
        """
        Internal writer self-revision gate — a cheap keyword/structure LINT,
        not a real readability/completeness measurement (glad-labs-stack
        #2129). Used only to decide whether THIS writer pass should retry
        with feedback (see the two call sites below); its score is never
        promoted as the operator-facing quality_score — that comes from the
        real ``qa.*`` judge rails via ``qa.aggregate``.

        Checks:
        1. Content length (target ±30%)
        2. Structure (has headings, sections)
        3. Heading count + presence of a conclusion/bullet/CTA keyword
           (a structural proxy for "readability, completeness" — not an
           actual readability or completeness assessment)
        4. Markdown formatting
        5. Presence of practical examples

        Returns:
            ContentValidationResult with a lint score and issues, for the
            writer's own retry decision.
        """
        issues = []
        score = 10.0

        # 0. Truncation gate (Glad-Labs/poindexter#984) — a draft that ends
        # mid-word/mid-structure is unusable no matter how the lint below
        # scores it. Same detector as the qa.programmatic rail's
        # ``truncated_content`` rule, applied here so THIS writer pass
        # retries instead of shipping a severed draft into the pipeline.
        from poindexter.modules.content.content_validator import detect_truncated_content
        truncation_reasons = detect_truncated_content(content)
        if truncation_reasons:
            issues.append(
                "CRITICAL: Truncated output ("
                + "; ".join(truncation_reasons[:3])
                + ") — the completion hit its output-token cap"
            )
            score -= 4.0

        # 1. Check length
        word_count = len(content.split())
        critical_min = int(target_length * 0.7)
        soft_min = int(target_length * 0.9)
        soft_max = int(target_length * 1.1)

        if word_count < critical_min:
            issues.append(
                f"CRITICAL: Content too short: {word_count} words (target: {target_length})"
            )
            score -= 3.0
        elif word_count < soft_min:
            issues.append(f"Content too short: {word_count} words (target: {target_length})")
            score -= 2.0
        elif word_count > soft_max:
            issues.append(f"Content too long: {word_count} words (target: {target_length})")
            score -= 1.0

        # 2. Check structure (headings)
        heading_count = len(re.findall(r"^##+ ", content, re.MULTILINE))
        if heading_count < 3:
            issues.append(f"Insufficient structure: {heading_count} sections (recommend 3-5)")
            score -= 1.5

        # 3. Check for introduction
        if not re.search(r"^# ", content, re.MULTILINE):
            issues.append("Missing title (# heading)")
            score -= 1.0

        # 4. Check for conclusion
        conclusion_keywords = ["conclusion", "summary", "next steps", "takeaway"]
        has_conclusion = any(keyword in content.lower() for keyword in conclusion_keywords)
        if not has_conclusion:
            issues.append("Missing conclusion section")
            score -= 1.5

        # 5. Check for practical examples/lists
        has_examples = "- " in content or "* " in content or "1. " in content
        if not has_examples:
            issues.append("Missing practical examples or bullet points")
            score -= 1.0

        # 6. Check for call-to-action
        cta_keywords = ["ready", "start", "begin", "try", "implement", "action", "next"]
        has_cta = any(keyword in content.lower() for keyword in cta_keywords)
        if not has_cta:
            issues.append("Missing call-to-action")
            score -= 0.5

        # 7. Check for topic mentions (relevance)
        topic_words = topic.lower().split()[:3]  # First 3 words
        topic_mentions = sum(1 for word in topic_words if word in content.lower())
        if topic_mentions < 2:
            issues.append(f"Topic '{topic}' mentioned too few times")
            score -= 1.0

        # Ensure score stays in valid range
        score = max(0, min(10, score))

        # A truncated draft can never be valid regardless of lint score —
        # the severed tail is unusable and un-fixable by prompt feedback.
        is_valid = score >= self.quality_threshold and not truncation_reasons

        feedback = ""
        if is_valid:
            feedback = f"[OK] Content approved (quality score: {score:.1f}/10)"
        else:
            feedback = f"[FAIL] Content needs improvement (quality score: {score:.1f}/10, threshold: {self.quality_threshold})"

        logger.info("Content validation: %s", feedback)
        if issues:
            logger.debug("Issues found: %s", issues)

        return ContentValidationResult(
            is_valid=is_valid, quality_score=score, issues=issues, feedback=feedback
        )

    def _load_generation_prompts(
        self,
        topic: str,
        style: str,
        tone: str,
        target_length: int,
        tags: list[str],
        research_context: str = "",
        target_audience: str | None = None,
        domain: str | None = None,
        topic_kind: str | None = None,
        niche_slug: str | None = None,
    ) -> tuple[str, str, Any]:
        """Load system prompt, generation prompt, and refinement prompt getter from prompt manager.

        Returns (system_prompt, generation_prompt, get_refinement_prompt_fn).

        ``target_audience`` and ``domain`` flow in from the
        ``pipeline_tasks`` row (target_audience column + category column,
        respectively) via ``content_router_service`` -> ``stages.
        generate_content`` -> ``generate_blog_post``. Both are required
        placeholders in the YAML default
        ``blog_generation.blog_system_prompt``; missing them used to
        fall through to a DB-override prompt that didn't reference them,
        but Phase 2 of poindexter#47 dropped that DB layer (commit
        5b2cc543), so the call site has to supply them now. See
        Glad-Labs/poindexter#369.

        When a task row has these columns NULL (older tasks created
        before the niche-pivot wiring) the values fall back to visible
        sentinel strings -- ``"a general audience"`` / ``"general"`` --
        chosen so the operator can grep for them in published posts and
        retrofit the missing data. Per CLAUDE.md
        ``feedback_no_silent_defaults``: the fallback is observable, not
        an invisible empty-string substitution.
        """
        # Get prompt manager for centralized prompt management
        try:
            pm = get_prompt_manager()
            logger.info("[OK] Prompt manager loaded successfully")
        except Exception as e:
            logger.error("Failed to load prompt manager: %s", e, exc_info=True)
            raise

        # Fetch prompts from centralized manager instead of hardcoding
        # This ensures all prompts are versioned, documented, and easy to maintain
        try:
            logger.info("Loading system prompt...")
            # Word-count window buffers — tunable via app_settings (#198).
            _sc = self._site_config
            _min_ratio = _sc.get_float("content_gen_min_word_ratio", 0.9)
            _max_ratio = _sc.get_float("content_gen_max_word_ratio", 1.1)
            min_words = int(target_length * _min_ratio)
            max_words = int(target_length * _max_ratio)
            # Sentinels for missing target_audience / domain are
            # intentionally visible strings so the operator can spot
            # them in rendered prompts + published posts and retrofit
            # the missing pipeline_tasks columns. Per CLAUDE.md
            # feedback_no_silent_defaults.
            _audience = (target_audience or "").strip() or "a general audience"
            _domain = (domain or "").strip() or "general"
            if not (target_audience or "").strip():
                logger.warning(
                    "[blog_system_prompt] target_audience missing -- "
                    "rendering with sentinel %r. Backfill the "
                    "pipeline_tasks.target_audience column for this "
                    "task to silence this warning.",
                    _audience,
                )
            if not (domain or "").strip():
                logger.warning(
                    "[blog_system_prompt] domain missing -- rendering "
                    "with sentinel %r. Supply a content-domain hint when "
                    "creating the task to silence this warning.",
                    _domain,
                )
            system_prompt = pm.get_prompt(
                "blog_generation.blog_system_prompt",
                style=style,
                tone=tone,
                target_length=target_length,
                min_words=min_words,
                max_words=max_words,
                tags=", ".join(tags) if tags else "general",
                target_audience=_audience,
                domain=_domain,
            )
            logger.info("[OK] System prompt loaded (%d chars)", len(system_prompt))
        except Exception as e:
            logger.error("Failed to load system prompt: %s", e, exc_info=True)
            raise

        try:
            logger.info("Loading generation prompt...")
            # Internal links populated by caller (generate_blog_post) via self._internal_links_cache
            internal_link_titles = getattr(self, "_internal_links_cache", [])
            internal_links_str = "\n".join(internal_link_titles) if internal_link_titles else "No existing articles to link to."

            # Kwargs match BOTH the YAML default placeholders
            # ({topic}, {style}, {tone}, {target_length},
            # {research_context}) AND the historical premium-prompt
            # placeholders ({target_audience}, {primary_keyword},
            # {internal_link_titles}). str.format ignores extras, so
            # passing both shapes keeps Langfuse premium overrides
            # working without the call site needing to know which
            # variant is live. See Glad-Labs/poindexter#369 for why
            # the historical-only set started crashing once the
            # prompt_templates DB layer was retired (commit 5b2cc543).
            generation_prompt = pm.get_prompt(
                "blog_generation.initial_draft",
                topic=topic,
                target_audience=_audience,
                primary_keyword=tags[0] if tags else "",
                research_context=research_context,
                internal_link_titles=internal_links_str,
                # Gated on the post's subject (see screenshot_targets_for_post):
                # the allowlist is only offered when the post is about this
                # system, never on every draft.
                screenshot_targets=screenshot_targets_for_post(
                    self._site_config, topic_kind=topic_kind,
                    texts=(topic, ", ".join(tags) if tags else ""),
                ),
                chart_targets=_describe_chart_targets(self._site_config),
                # The niche's media policy (people allowed? photoreal or
                # stylized?) shapes the writer's image-subject rule. It used
                # to read getattr(self, "niche_slug", None) — an attribute
                # nothing ever set — so every draft was written against the
                # global default policy regardless of niche.
                image_subject_rule=writer_image_subject_rule(
                    resolve_media_policy(self._site_config, niche_slug)
                ),
                target_length=target_length,
                word_count=target_length,  # legacy alias for premium override
                style=style,
                tone=tone,
            )
            logger.info("[OK] Generation prompt loaded (%d chars)", len(generation_prompt))
        except Exception as e:
            logger.error(
                "Failed to load generation prompt: %s: %s", type(e).__name__, e, exc_info=True
            )
            raise

        # Create a callable refinement prompt getter
        def get_refinement_prompt(feedback: str, issues: list, content: str) -> str:
            try:
                # Same dual-shape kwarg pattern as the initial_draft
                # call above -- {content}/{feedback} are the YAML
                # default placeholders; {draft}/{critique}/
                # {word_count_constraint}/{target_audience} are the
                # historical premium-prompt placeholders. Pass both
                # so either variant renders cleanly. See #369.
                _critique = (
                    f"FEEDBACK: {feedback}\nISSUES: {chr(10).join(issues)}"
                )
                return pm.get_prompt(
                    "blog_generation.iterative_refinement",
                    content=content,
                    feedback=_critique,
                    draft=content,  # legacy alias for premium override
                    critique=_critique,  # legacy alias for premium override
                    word_count_constraint=f"Target: {target_length} words",
                    target_audience=_audience,
                )
            except Exception as e:
                logger.error("Failed to load refinement prompt: %s", e, exc_info=True)
                raise

        return system_prompt, generation_prompt, get_refinement_prompt

    async def _prepare_generation_context(
        self,
        topic: str,
        style: str,
        tone: str,
        target_length: int,
        tags: list[str],
        preferred_model: str | None,
        preferred_provider: str | None,
        writing_style_context: str | None = None,
        research_context: str | None = None,
        target_audience: str | None = None,
        domain: str | None = None,
        topic_kind: str | None = None,
        niche_slug: str | None = None,
    ) -> dict[str, Any]:
        """Set up logging, check providers, load prompts, and initialize metrics.

        Returns a context dict containing all shared state needed by provider methods.
        """
        logger.info("\n%s", "=" * 80)
        logger.info("BLOG GENERATION STARTED")
        logger.info("%s", "=" * 80)
        logger.info("Topic: %s", topic)
        logger.info("Style: %s | Tone: %s", style, tone)
        logger.info("Target length: %d words | Tags: %s", target_length, tags)
        logger.info("Quality threshold: %s", self.quality_threshold)
        logger.info("Preferred model: %s", preferred_model or "auto")
        logger.info("Preferred provider: %s", preferred_provider or "auto")
        logger.info("%s\n", "=" * 80)

        # Provider priority: Ollama → template (HF removed in v2.8).
        effective_provider = preferred_provider
        if not effective_provider:
            logger.info("No provider specified, will try fallback chain (Ollama first)")

        skip_ollama = effective_provider and effective_provider.lower() not in ["ollama", "auto"]

        # Use local variable to avoid polluting instance state across requests
        use_ollama = False
        if skip_ollama:
            logger.info("Skipping Ollama (user selected: %s)", effective_provider)
            use_ollama = False
        else:
            await self._check_ollama_async()
            use_ollama = self.ollama_available
            logger.info("Ollama check result: %s", use_ollama)

        # Load all prompts (research context injected into generation prompt)
        system_prompt, generation_prompt, get_refinement_prompt = self._load_generation_prompts(
            topic,
            style,
            tone,
            target_length,
            tags,
            research_context=research_context or "",
            target_audience=target_audience,
            domain=domain,
            topic_kind=topic_kind,
            niche_slug=niche_slug,
        )

        # Inject writing style context into system prompt if provided
        if writing_style_context:
            system_prompt = (
                system_prompt
                + "\n\n## Writing Style Reference\n"
                "Match the tone, voice, and stylistic patterns demonstrated in these "
                "writing samples from the operator. Do not copy them verbatim — use them "
                "as a style guide.\n\n"
                + writing_style_context
            )
            logger.info("Writing style context injected into system prompt (%d chars)", len(writing_style_context))

        # Track metrics
        metrics = {
            "topic": topic,
            "generation_attempts": 0,
            "refinement_attempts": 0,
            "validation_results": [],
            "model_used": None,
            "final_quality_score": 0.0,
            "generation_time_seconds": 0,
            "preferred_model": preferred_model,
            "preferred_provider": preferred_provider,
            "models_used_by_phase": {},  # NEW: Track models at each phase
            "model_selection_log": {  # NEW: Track decision tree
                "requested_provider": preferred_provider,
                "requested_model": preferred_model,
                "attempted_providers": [],
                "skipped_ollama": skip_ollama,
                "decision_tree": {
                    "ollama_available": use_ollama,
                },
            },
        }

        start_time = time.time()

        # Log provider decision tree
        logger.info("\n%s", "=" * 80)
        logger.info("PROVIDER DECISION TREE:")
        logger.info("%s", "=" * 80)
        logger.info("   User selection: provider=%s, model=%s", preferred_provider, preferred_model)
        logger.info("   Effective provider: %s", effective_provider)
        logger.info("")
        logger.info("   Provider Status:")
        logger.info(
            "   ├─ Ollama (local):     %s",
            "available" if use_ollama else "not available/skipped",
        )
        logger.info("   └─ Fallback:           Available (generic template)")
        logger.info("%s\n", "=" * 80)

        return {
            "effective_provider": effective_provider,
            "skip_ollama": skip_ollama,
            "use_ollama": use_ollama,
            "system_prompt": system_prompt,
            "generation_prompt": generation_prompt,
            "get_refinement_prompt": get_refinement_prompt,
            "metrics": metrics,
            "start_time": start_time,
            "attempts": [],
            "topic": topic,
            "style": style,
            "tone": tone,
            "target_length": target_length,
            "tags": tags,
            "preferred_model": preferred_model,
        }

    def _extract_ollama_response(self, response) -> str:
        """Extract text content from an Ollama response (dict or string)."""
        # OllamaClient.generate() returns dict with 'text' key (not 'response')
        logger.info("      Raw response type: %s", type(response))
        if isinstance(response, dict):
            logger.info("      Response is dict with keys: %s", list(response.keys()))

        generated_content = ""
        if isinstance(response, dict):
            # Try multiple possible keys: 'text' (OllamaClient), 'response' (Ollama API), 'content'
            generated_content = (
                response.get("text", "")
                or response.get("response", "")
                or response.get("content", "")
            )
            logger.info("      Extracted from dict: %d chars", len(generated_content))
            if generated_content:
                logger.debug(
                    "      Response type: dict | Extracted text: %d chars", len(generated_content)
                )
            else:
                logger.warning(
                    "      No text found in response dict keys: %s", list(response.keys())
                )
        elif isinstance(response, str):
            generated_content = response
            logger.info("      Got direct string: %d chars", len(generated_content))
            logger.debug("      Response type: str | Content: %d chars", len(generated_content))
        else:
            logger.warning("      Unexpected response type: %s", type(response))
            generated_content = ""

        return generated_content

    async def _refine_ollama_content(
        self, pool: Any, model_name: str, generated_content: str, validation, ctx: dict[str, Any]
    ) -> tuple[str, str, dict[str, Any]] | None:
        """Attempt to refine generated content that failed QA.

        Routes the refinement call through the dispatcher (#407) so the
        retry pass also fires Langfuse traces and benefits from the
        configured per-tier provider. ``pool`` is the asyncpg pool the
        dispatcher needs to look up the tier→provider mapping.

        Returns result tuple if refinement produces acceptable content,
        or None. Also updates generated_content in the caller via the
        return value.
        """
        metrics = ctx["metrics"]
        system_prompt = ctx["system_prompt"]
        get_refinement_prompt = ctx["get_refinement_prompt"]
        target_length = ctx["target_length"]
        topic = ctx["topic"]
        start_time = ctx["start_time"]

        if metrics["refinement_attempts"] >= self.max_refinement_attempts:
            return None

        logger.info(
            "      Content below threshold. Refining (%d/%d)...",
            metrics["refinement_attempts"] + 1, self.max_refinement_attempts,
        )

        metrics["refinement_attempts"] += 1
        refinement_prompt = get_refinement_prompt(
            feedback=validation.feedback,
            issues=validation.issues,
            content=generated_content,
        )

        # Calculate max tokens for refinement pass — extra headroom for thinking models.
        # Token multipliers are tunable via app_settings (#198).
        max_tokens_refinement = writer_max_tokens(
            self._site_config, target_length=target_length, model=model_name,
        )
        if self._platform is not None:
            completion = await self._dispatch_with_truncation_retry(
                pool=pool,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": refinement_prompt},
                ],
                model_name=model_name,
                max_tokens=max_tokens_refinement,
            )
        else:
            raise RuntimeError(
                "platform handle required for dispatch — check pipeline context threading"
            )

        if self._completion_truncated(completion):
            logger.warning(
                "      Refinement output still truncated after the cap-bump "
                "retry — keeping the pre-refinement draft",
            )
            return None

        refined_content = (getattr(completion, "text", "") or "").strip()
        logger.debug(
            "      Refined response: %d chars", len(refined_content),
        )

        if refined_content and len(refined_content) > 100:
            logger.info("      [OK] Refined content generated: %d characters", len(refined_content))

            # Validate refined content
            logger.info("      Validating refined content...")
            refined_validation = self._validate_content(refined_content, topic, target_length)
            metrics["validation_results"].append(
                {
                    "attempt": metrics["generation_attempts"],
                    "refinement": metrics["refinement_attempts"],
                    "score": refined_validation.quality_score,
                    "issues": refined_validation.issues,
                    "passed": refined_validation.is_valid,
                }
            )

            refined_word_count = len(refined_content.split())
            logger.info(
                "      Refined Quality: %.1f/%s | Words: %d | Issues: %d",
                refined_validation.quality_score, self.quality_threshold, refined_word_count, len(refined_validation.issues),
            )

            if refined_validation.is_valid:
                logger.info("      [OK] Refined content APPROVED")
                metrics["model_used"] = model_name
                metrics["models_used_by_phase"]["draft"] = metrics["model_used"]  # Track phase
                metrics["final_quality_score"] = refined_validation.quality_score
                metrics["generation_time_seconds"] = time.time() - start_time
                logger.info("\n%s", "=" * 80)
                logger.info("[OK] GENERATION COMPLETE (with refinement)")
                logger.info("   Model: %s", metrics["model_used"])
                logger.info(
                    "   Quality: %.1f/%s", refined_validation.quality_score, self.quality_threshold
                )
                logger.info("   Time: %.1fs", metrics["generation_time_seconds"])
                logger.info("%s\n", "=" * 80)
                return refined_content, metrics["model_used"], metrics

        # Return None but signal the refined content via a special key
        # so the caller can use it for further checks
        if refined_content and len(refined_content) > 100:
            ctx["_refined_content"] = refined_content
        return None

    async def _resolve_writer_models(
        self, preferred_model: str | None, pool: Any,
    ) -> list[str]:
        """Build the ordered writer-model fallback list.

        Order:
        1. ``preferred_model`` (task-row override from ``models_by_phase``)
        2. ``app_settings.pipeline_writer_model`` — the operator-pinned writer.
        3. ``app_settings.pipeline_fallback_model`` — per-call-site backstop.

        Returns the bare model identifiers (``ollama/`` prefix stripped)
        so logs / metrics stay backwards-compatible. The dispatcher's
        provider is responsible for re-applying any namespacing it needs
        (e.g. LiteLLM auto-prepends ``ollama/`` for bare names). The
        ``cost_tier.*`` tier fallback was removed; an empty result (every pin
        unset) is the caller's fail-loud condition. ``pool`` is retained for
        signature stability with the call site.
        """
        ordered: list[str] = []

        def _push(candidate: str | None) -> None:
            if not candidate:
                return
            # bare-model: dedup key — "ollama/X" and "X" are one candidate
            clean = candidate.removeprefix("ollama/")
            if clean and clean not in ordered:
                ordered.append(clean)

        # 1. Task-row override
        _push(preferred_model)

        # A read that raises here is only fail-loud when it empties the whole
        # list (see the docstring). PARTIAL failure is the dangerous case: the
        # surviving pin keeps `ordered` non-empty, so the pipeline writes every
        # post with the wrong model and nothing anywhere says so. Collect the
        # failures and warn once below, where the effective model is known.
        failed_reads: list[str] = []

        # 2. pipeline_writer_model — operator-pinned writer (primary).
        # This matches llm_text.resolve_writer_model (the canonical reference).
        _sc = self._site_config
        try:
            _push(_sc.get("pipeline_writer_model", ""))
        except Exception as e:
            failed_reads.append(f"pipeline_writer_model ({type(e).__name__}: {e})")

        # 3. pipeline_fallback_model — per-call-site backstop.
        try:
            _push(_sc.get("pipeline_fallback_model", ""))
        except Exception as e:
            failed_reads.append(f"pipeline_fallback_model ({type(e).__name__}: {e})")

        if failed_reads and ordered:
            # Loud on purpose: `feedback_model_selection` sends the operator to
            # `pipeline_writer_model` when QA rejects everything. Without this
            # line they check the pin, find it correctly set, and have no way
            # to learn it was never successfully read.
            logger.warning(
                "writer-model resolution partially failed (%s) — this post is "
                "being written by %r instead of the operator's configured pin. "
                "Candidate ladder is now %s.",
                "; ".join(failed_reads), ordered[0], ordered,
            )

        return ordered

    def _build_cost_log(
        self,
        completion: Any,
        model_name: str,
        generated_content: str,
    ) -> dict[str, Any]:
        """Construct a cost-log row from a dispatcher Completion.

        LiteLLM provider exposes ``response_cost`` in ``Completion.raw``;
        OllamaNative provider exposes the original Ollama dict (with
        ``cost`` / ``duration_seconds`` fields). Try both shapes so the
        cost_logs table stays populated regardless of which provider
        served the request. The Langfuse trace itself remains the
        canonical UI; cost_logs is the parallel record per the issue's
        out-of-scope clause.
        """
        raw = getattr(completion, "raw", {}) or {}
        cost_usd = 0.0
        if "response_cost" in raw and raw["response_cost"] is not None:
            try:
                cost_usd = float(raw["response_cost"])
            except (TypeError, ValueError):
                cost_usd = 0.0
        elif "cost" in raw:
            try:
                cost_usd = float(raw["cost"] or 0.0)
            except (TypeError, ValueError):
                cost_usd = 0.0

        duration_s = 0.0
        if "duration_seconds" in raw:
            try:
                duration_s = float(raw["duration_seconds"] or 0.0)
            except (TypeError, ValueError):
                duration_s = 0.0
        elif "_response_ms" in raw:
            try:
                duration_s = float(raw["_response_ms"] or 0.0) / 1000.0
            except (TypeError, ValueError):
                duration_s = 0.0

        input_tokens = int(getattr(completion, "prompt_tokens", 0) or 0)
        output_tokens = int(getattr(completion, "completion_tokens", 0) or 0)
        if not output_tokens:
            output_tokens = int(len(generated_content.split()) * 1.3)

        # Provider attribution: prefer the real model identifier on the
        # Completion (which LiteLLM stamps with the provider prefix
        # e.g. ``ollama/glm-4.7-5090:latest``); fall back to a literal
        # ``dispatcher`` tag so cost_logs is never empty on this column.
        completion_model = getattr(completion, "model", "") or model_name
        provider_prefix = (
            completion_model.split("/", 1)[0]
            if "/" in completion_model else "dispatcher"
        )

        return {
            "provider": provider_prefix,
            "model": model_name,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "cost_usd": round(cost_usd, 6),
            "phase": "content_generation",
            "duration_seconds": round(duration_s, 2),
        }

    async def _try_ollama(self, ctx: dict[str, Any]) -> tuple[str, str, dict[str, Any]] | None:
        """Run the writer pipeline via the LLMProvider dispatcher.

        Renamed semantically to "dispatcher route" but the public method
        name is preserved for callers + tests. The dispatcher resolves
        the configured provider per cost tier
        (``plugin.llm_provider.primary.standard``), so on default
        installs every call lands in LiteLLM and fires the registered
        ``langfuse_otel`` callback. See Glad-Labs/poindexter#407.

        Returns result tuple ``(content, model_used, metrics)`` or None
        when the dispatcher path produces no usable content.
        """
        use_ollama = ctx["use_ollama"]
        skip_ollama = ctx["skip_ollama"]
        effective_provider = ctx["effective_provider"]
        preferred_model = ctx["preferred_model"]
        metrics = ctx["metrics"]
        system_prompt = ctx["system_prompt"]
        generation_prompt = ctx["generation_prompt"]
        target_length = ctx["target_length"]
        topic = ctx["topic"]
        attempts = ctx["attempts"]
        start_time = ctx["start_time"]

        # ``use_ollama`` keeps its semantics for back-compat with tests:
        # when the operator explicitly disables Ollama by setting a
        # non-ollama provider in the request OR when the local reachability
        # probe in ``_check_ollama_async`` fails, fall through to the
        # template. The probe checks the legacy ``ollama_base_url``
        # endpoint regardless of which provider the dispatcher is set to,
        # so it stays useful as a fast-fail signal on default installs.
        if not use_ollama:
            logger.info(
                "SKIPPING dispatcher path (skip_ollama=%s, effective_provider=%s)",
                skip_ollama, effective_provider,
            )
            return None

        if self._platform is None:
            raise RuntimeError(
                "platform handle required for dispatch — check pipeline context threading"
            )

        # Pool needed for the dispatcher's tier→provider lookup (the provider
        # routing axis — plugin.llm_provider.primary.<tier> — which is separate
        # from model resolution). The lifespan-bound SiteConfig holds it via
        # ``_pool``; pool-less SiteConfigs (tests) let the dispatcher's
        # get_provider_name swallow the read error and use registered defaults.
        pool = getattr(self._site_config, "_pool", None)
        logger.info("[ATTEMPT 1/3] Dispatching via LLMProvider (tier=standard)...")

        model_list = await self._resolve_writer_models(preferred_model, pool)
        if not model_list:
            logger.warning(
                "   No writer model resolvable (preferred=%r, pipeline_writer_model "
                "and pipeline_fallback_model unset) — skipping dispatcher path",
                preferred_model,
            )
            attempts.append(("dispatcher", "no writer model configured"))
            return None

        logger.info(
            "   ├─ Will try %d model(s): %s",
            len(model_list), [m.split(":")[0] for m in model_list[:5]],
        )

        for model_idx, model_name in enumerate(model_list, 1):
            try:
                logger.info(
                    "   └─ Testing model %d/%d: %s",
                    model_idx, len(model_list), model_name,
                )
                metrics["generation_attempts"] += 1

                # Calculate max tokens: thinking models (qwen3, glm-4.7) split
                # output between reasoning + answer; give them extra headroom.
                # Same app_settings keys as the refinement pass — the writer
                # overshoots the word target with markdown structure (links,
                # fences, image markers). The old hardcoded 4.0× cap sat
                # exactly at the observed need: sonnet-5 drafts stopped AT
                # the cap mid-word and the critic vetoed every one
                # (Glad-Labs/poindexter#984).
                max_tokens = writer_max_tokens(
                    self._site_config, target_length=target_length, model=model_name,
                )
                logger.debug(
                    "      Max tokens: %d (target_length: %d)",
                    max_tokens, target_length,
                )

                logger.info("      Generating content via dispatcher...")
                completion = await self._dispatch_with_truncation_retry(
                    pool=pool,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": generation_prompt},
                    ],
                    model_name=model_name,
                    max_tokens=max_tokens,
                )
                if self._completion_truncated(completion):
                    logger.warning(
                        "      Output still truncated after the cap-bump "
                        "retry — failing this attempt",
                    )
                    attempts.append((
                        "dispatcher",
                        f"{model_name}: output truncated at max_tokens cap",
                    ))
                    continue
                generated_content = (getattr(completion, "text", "") or "").strip()

                logger.info(
                    "      Final check: bool(content)=%s, len=%d, threshold=100",
                    bool(generated_content), len(generated_content),
                )
                if generated_content and len(generated_content) > 100:
                    logger.info(
                        "      [OK] Content generated: %d characters",
                        len(generated_content),
                    )

                    # Self-check: validate content quality.
                    logger.info("      Validating content quality...")
                    validation = self._validate_content(
                        generated_content, topic, target_length,
                    )
                    metrics["validation_results"].append(
                        {
                            "attempt": metrics["generation_attempts"],
                            "score": validation.quality_score,
                            "issues": validation.issues,
                            "passed": validation.is_valid,
                        }
                    )

                    word_count = len(generated_content.split())
                    logger.info(
                        "      Quality Score: %.1f/%s | Words: %d | Issues: %d",
                        validation.quality_score, self.quality_threshold,
                        word_count, len(validation.issues),
                    )

                    if validation.issues:
                        for issue in validation.issues:
                            logger.debug("         %s", issue)

                    # If content passes QA, return it
                    if validation.is_valid:
                        logger.info("      [OK] Content APPROVED by QA")
                        metrics["model_used"] = model_name
                        metrics["models_used_by_phase"]["draft"] = metrics["model_used"]
                        metrics["final_quality_score"] = validation.quality_score
                        metrics["generation_time_seconds"] = time.time() - start_time
                        metrics["cost_log"] = self._build_cost_log(
                            completion, model_name, generated_content,
                        )
                        logger.info("\n%s", "=" * 80)
                        logger.info("[OK] GENERATION COMPLETE")
                        logger.info("   Model: %s", metrics["model_used"])
                        logger.info(
                            "   Quality: %.1f/%s",
                            validation.quality_score, self.quality_threshold,
                        )
                        logger.info(
                            "   Time: %.1fs", metrics["generation_time_seconds"],
                        )
                        logger.info("%s\n", "=" * 80)
                        return generated_content, metrics["model_used"], metrics

                    # If content fails QA but we have refinement attempts left, try to improve.
                    refinement_result = await self._refine_ollama_content(
                        pool, model_name, generated_content, validation, ctx,
                    )
                    if refinement_result:
                        return refinement_result

                    # Check if refinement produced updated content.
                    if "_refined_content" in ctx:
                        generated_content = ctx.pop("_refined_content")

                    # If still not passing after refinement, return best attempt.
                    if metrics["generation_attempts"] == len(model_list):
                        logger.warning(
                            "      Content below quality threshold but no more refinements available",
                        )
                        metrics["model_used"] = model_name
                        metrics["models_used_by_phase"]["draft"] = metrics["model_used"]
                        metrics["final_quality_score"] = validation.quality_score
                        metrics["generation_time_seconds"] = time.time() - start_time
                        metrics["cost_log"] = self._build_cost_log(
                            completion, model_name, generated_content,
                        )
                        logger.info("\n%s", "=" * 80)
                        logger.warning("GENERATION COMPLETE (below quality threshold)")
                        logger.info("   Model: %s", metrics["model_used"])
                        logger.info(
                            "   Quality: %.1f/%s",
                            validation.quality_score, self.quality_threshold,
                        )
                        logger.info(
                            "   Time: %.1fs", metrics["generation_time_seconds"],
                        )
                        logger.info("%s\n", "=" * 80)
                        return generated_content, metrics["model_used"], metrics
                else:
                    logger.warning("      [FAIL] Generated content too short or empty")

            except asyncio.TimeoutError:
                error_msg = f"Timeout exceeded with {model_name}"
                logger.warning(
                    "Dispatcher call for model %s timed out: %s",
                    model_name, error_msg, exc_info=True,
                )
                attempts.append(("dispatcher", error_msg))
                continue
            except Exception as e:
                error_msg = str(e)[:150]
                logger.warning(
                    "Dispatcher call for model %s failed: %s",
                    model_name, error_msg, exc_info=True,
                )
                attempts.append(("dispatcher", f"{model_name}: {error_msg}"))
                continue

        return None

    # v2.8 removed _try_huggingface + all paid-provider fallback methods.
    # Only the Ollama path + fallback template remain.

    def _handle_all_providers_failed(self, ctx: dict[str, Any]) -> tuple[str, str, dict[str, Any]]:
        """Handle the case where all AI providers failed. Returns fallback content."""
        metrics = ctx["metrics"]
        attempts = ctx["attempts"]
        start_time = ctx["start_time"]
        use_ollama = ctx["use_ollama"]
        topic = ctx["topic"]
        style = ctx["style"]
        tone = ctx["tone"]
        tags = ctx["tags"]

        # If all models fail, use fallback
        logger.warning("\n%s", "=" * 80)
        logger.warning("[FAIL] ALL AI MODELS FAILED - Using fallback template")
        logger.warning("%s", "=" * 80)
        logger.warning("Attempts made: %d", len(attempts))
        for provider, error in attempts:
            logger.warning("   [FAIL] %s: %s", provider, error)
        logger.warning("Provider summary:")
        logger.warning("   - Ollama:      %s (tried/available)", use_ollama)
        logger.warning("%s\n", "=" * 80)

        # Capture in Sentry as a distinct message so alert rules can target it.
        # Generated content will be a stub template, not AI output (issue #556).
        try:
            import sentry_sdk

            if sentry_sdk.is_initialized():  # type: ignore[attr-defined]
                sentry_sdk.capture_message(  # type: ignore[attr-defined]
                    "ALL AI MODELS FAILED — serving fallback template content",
                    level="error",
                    extras={"attempts": [{"provider": p, "error": e} for p, e in attempts]},
                )
        except Exception:
            # Never let Sentry integration block content delivery, but do log the failure
            logger.error(
                "[ai_content_generator] Failed to capture all-models-failed event in Sentry",
                exc_info=True,
            )

        fallback_content = self._generate_fallback_content(topic, style, tone, tags)
        metrics["model_used"] = "Fallback (no AI models available)"
        metrics["models_used_by_phase"]["draft"] = metrics["model_used"]  # Track phase
        metrics["final_quality_score"] = 0.0
        metrics["generation_time_seconds"] = time.time() - start_time
        return fallback_content, metrics["model_used"], metrics

    async def generate_blog_post(
        self,
        topic: str,
        style: str,
        tone: str,
        target_length: int,
        tags: list[str],
        preferred_model: str | None = None,
        preferred_provider: str | None = None,
        writing_style_context: str | None = None,
        research_context: str | None = None,
        target_audience: str | None = None,
        domain: str | None = None,
        topic_kind: str | None = None,
        niche_slug: str | None = None,
    ) -> tuple[str, str, dict[str, Any]]:
        """
        Generate a blog post using best available model with self-checking.

        Features:
        - User-selected model support (respects frontend UI choices)
        - Ollama-only generation with fallback template if unreachable
        - Self-validation and quality checking
        - Refinement loop for rejected content
        - Full metrics tracking

        Args:
            topic: Blog post topic
            style: Writing style (technical, narrative, etc.)
            tone: Content tone (professional, casual, etc.)
            target_length: Target word count
            tags: Content tags
            preferred_model: User-selected model (e.g., 'qwen3.5:35b')
            preferred_provider: User-selected provider (accepts 'ollama';
                any other value routes straight to the fallback template)
            writing_style_context: Optional writing style excerpts to include in the prompt
                for voice/tone matching

        Returns:
            Tuple of (content, model_used, metrics_dict)
        """
        # Populate internal links cache so the prompt includes real links to our posts
        await self._populate_internal_links_cache()

        ctx = await self._prepare_generation_context(
            topic, style, tone, target_length, tags, preferred_model, preferred_provider,
            writing_style_context=writing_style_context,
            research_context=research_context,
            target_audience=target_audience,
            domain=domain,
            topic_kind=topic_kind,
            niche_slug=niche_slug,
        )

        # 1. Try Ollama (local, free, no internet, RTX 5070 optimized)
        result = await self._try_ollama(ctx)
        if result:
            return result

        # Ollama failed — return fallback template. (HF path removed v2.8.)
        return self._handle_all_providers_failed(ctx)

    def _generate_fallback_content(
        self,
        topic: str,
        style: str,
        tone: str,
        tags: list[str],
    ) -> str:
        """Generate fallback content when AI models are unavailable"""

        tag_str = ", ".join(tags) if tags else "general"

        return f"""# {topic}

## Introduction

{topic} is an important area that deserves careful attention and exploration. This article provides insights and practical considerations for understanding this topic better.

## Key Aspects

### Understanding the Basics

When exploring {topic}, it's essential to understand the foundational concepts. The {style} approach ensures clarity and depth, delivered in a {tone.lower()} manner that resonates with our audience.

### Practical Applications

{topic} has several real-world applications:

- **Strategic Implementation**: How to apply these concepts in practice
- **Common Challenges**: Obstacles to watch for and how to overcome them
- **Success Metrics**: How to measure progress and impact

### Emerging Trends

Looking ahead, {topic} continues to evolve:

- New opportunities and possibilities
- Challenges that may emerge
- Best practices for staying current

## Why This Matters

Understanding {topic} provides significant advantages:

1. Better decision-making capabilities
2. Improved efficiency and effectiveness
3. Competitive advantage in your field

## Practical Next Steps

Ready to dive deeper into {topic}?

1. **Learn More**: Research additional resources and case studies
2. **Experiment**: Try implementing one strategy this week
3. **Share**: Discuss what you've learned with colleagues
4. **Iterate**: Refine your approach based on results

## Conclusion

{topic} represents a valuable area for professional and personal development. By understanding the concepts and practices outlined in this article, you can make better decisions and achieve improved outcomes.

Take action today—the insights you gain will compound over time.

---

*Tags: {tag_str}*
*Last updated: {datetime.now(timezone.utc).strftime('%Y-%m-%d')}*
"""


# Global instance
_generator: AIContentGenerator | None = None


def get_content_generator(*, site_config: Any, platform: Any = None) -> AIContentGenerator:
    """Get or create the global content generator.

    ``site_config`` is REQUIRED (#272 Phase-2c). The cached instance
    binds the first-supplied run-bound SiteConfig — which is the single
    shared lifespan instance (``.reload()`` mutates it in place), so the
    cache stays correct across reloads.

    ``platform`` is the Seam 1 Wave 3f (#667) dispatch handle that
    ``_try_ollama`` requires. The factory threads it into construction
    AND back-fills the cached singleton: if a previous caller built the
    instance without a platform (``_platform is None``) and a later
    caller supplies a real one, the live handle is grafted on so dispatch
    works for the rest of the run. Without this back-fill every non-niche
    ``canonical_blog`` generation aborts with "platform handle required
    for dispatch" because the factory was never updated alongside the
    ``__init__`` seam (this regression).
    """
    global _generator
    if _generator is None:
        _generator = AIContentGenerator(site_config=site_config, platform=platform)
    elif platform is not None and getattr(_generator, "_platform", None) is None:
        _generator._platform = platform
    return _generator


async def test_generation():
    """Test content generation"""
    logger = get_logger(__name__)
    generator = AIContentGenerator(site_config=None)

    logger.info("Testing content generation...")
    logger.debug("Ollama available: %s", generator.ollama_available)

    logger.info("Generating blog post...")
    content, model, metrics = await generator.generate_blog_post(
        topic="AI-Powered Content Creation for Modern Marketing",
        style="technical",
        tone="professional",
        target_length=1500,
        tags=["AI", "Marketing", "Technology"],
    )

    logger.info("Model used: %s", model)
    logger.info("Content length: %d characters", len(content))
    logger.info("Quality score: %s/10", metrics["final_quality_score"])
    logger.info("Generation attempts: %s", metrics["generation_attempts"])
    logger.info("Time taken: %.2f seconds", metrics["generation_time_seconds"])
    logger.info("First 500 characters:\n%s...", content[:500])


# ---------------------------------------------------------------------------
# Writer-RAG-mode helpers (Task 14 of the niche-discovery RAG pivot)
# ---------------------------------------------------------------------------
#
# The four writer modes in services/writer_rag_modes/* call into these two
# functions to render a draft from a topic + angle + retrieved snippets.
# They are deliberately thin wrappers around _ollama_chat_json so unit tests
# can monkeypatch this module to avoid a real Ollama call.


def writer_max_tokens(site_config: Any, *, target_length: int, model: str) -> int:
    """Output-token budget for one full-article writer call.

    ``target_length`` (words) × ``content_gen_token_mult_thinking`` for a
    thinking model (reasoning spends from the same budget) or
    ``content_gen_token_mult_standard`` otherwise. The multiple is generous on
    purpose: the writer overshoots its word target with markdown structure,
    and a 4× cap severed real sonnet-5 drafts mid-word (poindexter#984). The
    cap buys no tokens; it bounds a model that never emits EOS, which on the
    two-pass writer used to run until the request timeout instead.
    """
    from poindexter.services.llm_providers.thinking_models import (
        is_thinking_model,
        resolve_thinking_substrings,
    )

    thinking = is_thinking_model(
        model, substrings=resolve_thinking_substrings(site_config),
    )
    multiplier = site_config.get_float(
        "content_gen_token_mult_thinking" if thinking else "content_gen_token_mult_standard",
        12.0 if thinking else 8.0,
    )
    return max(1, int(int(target_length) * multiplier))


async def _resolve_rag_writer_model(
    *, site_config: Any,
) -> str:
    """Resolve writer model for the RAG ``generate_with_*`` helpers.

    Canonical precedence (matches ``llm_text.resolve_writer_model``):

    1. ``app_settings[pipeline_writer_model]`` — operator-pinned writer
       (primary). This is the setting operators are directed to tune.
    2. ``notify_operator()`` + raise — fail loud (the ``cost_tier.*`` fallback
       was removed; each step reads its own dedicated ``*_model`` pin).

    See glad-labs-stack#1281: the order below was previously inverted,
    causing the cost-tier model to silently override ``pipeline_writer_model``.

    Returns the configured name verbatim. Its one consumer is
    ``ollama_chat_text``, which strips ``ollama/`` itself before its direct
    Ollama fallback, and dispatch re-applies the prefix (poindexter#1030).

    Note: the model-class detection at lines 607 + 776
    (``is_thinking_model = any(t in model.lower() for t in ...)``) is
    NOT a tier-migration target — it branches on model identity to pick
    a token budget, not to pick which model to call. Leave it in place
    pending the future ``is_thinking_model`` registry tracked in the
    Lane B inventory.
    """
    from poindexter.services.integrations.operator_notify import notify_operator

    _sc = site_config

    # 1. pipeline_writer_model — primary (operator-pinned).
    primary = (_sc.get("pipeline_writer_model") or "").strip()
    if primary:
        return primary

    # 2. No writer model resolvable — fail loud. The cost_tier.* fallback was
    #    removed; pipeline_writer_model is the single source for the writer.
    await notify_operator(
        "ai_content_generator (RAG): pipeline_writer_model is empty — "
        "RAG draft generation aborted (set pipeline_writer_model)",
        critical=True,
        site_config=_sc,
    )
    raise RuntimeError(
        "ai_content_generator: no writer model resolvable — set "
        "pipeline_writer_model"
    )


def _format_snippet_block(
    snippets: list[dict[str, Any]], max_chars: int, query: str = ""
) -> str:
    """Render background snippets as plainly-labelled notes for the writer.

    Deliberately avoids the old ``[source/ref] text`` form. Weak/thinking
    models mimic whatever bracket shape their context is shown in and emit the
    internal snippet identifiers into the prose as pseudo-citations (e.g.
    ``[token_efficiency.md feedback_token]``) — the #1 residual on the
    post-#1676 re-run (task 601283cc), which the citation validator flags. A
    plain ``From <source>:`` prefix keeps the framing the writer needs (whose
    work this is, for first- vs third-person voice) with no inline-bracket
    template to copy, and drops the ``ref`` slug entirely (it was the
    most-echoed token and the writer has no use for it).

    ``max_chars`` is the per-snippet budget, and it is REAL now: snippets
    carry the full retrieved chunk (up to 6000 chars) rather than the
    500-char preview they used to, so this is what keeps the block inside
    ``num_ctx``. Passing ``query`` spends that budget on the part of the
    chunk the query matched instead of head-slicing — the retrieval reason
    can sit anywhere in a chunk, so the opening need not contain it. Empty
    ``query`` (older callers) falls back to the head slice unchanged.
    """
    return "\n\n".join(
        f"From {s.get('source') or 'a prior note'}:\n"
        f"{excerpt_around_query(s['snippet'], query, max_chars)}"
        for s in snippets
        if s.get("snippet")
    )


async def generate_with_context(
    *, topic: str, angle: str, snippets: list[dict],
    extra_instructions: str | None = None,
    site_config: Any,
    pool: Any = None,
    task_id: str | None = None,
    target_length: int = 1200,
    think: bool | None = None,
    prompt_metrics: dict[str, int] | None = None,
    topic_kind: str | None = None,
    niche_slug: str | None = None,
    completion_info: dict[str, Any] | None = None,
) -> str:
    """Build a prompt using the snippets as background context, generate the
    draft. Wraps the existing generation path; tests can monkeypatch here.

    ``topic_kind`` (the topic batch's ``picked_candidate_kind``) feeds the
    ``[SCREENSHOT:]`` topic gate — see :func:`screenshot_targets_for_post`.
    ``None`` for manual tasks, which then qualify only by keyword.

    Per-snippet length cap is operator-tunable via
    ``writer_rag_context_snippet_max_chars`` — and since snippets started
    carrying the full retrieved chunk, that setting is the writer's actual
    grounding budget rather than a cap that could never bind. Raising it
    gives the writer more evidence per snippet; it also grows the prompt,
    which shares ``num_ctx`` with the draft being generated, so raise
    ``draft_generation_num_ctx`` alongside it. Writer model is resolved
    from the per-step ``app_settings.pipeline_writer_model`` pin (fails loud
    when unset; the cost_tier.* fallback was removed).

    ``site_config`` is REQUIRED (#272 Phase-2c) — the ``two_pass_writer``
    atom threads its run-bound instance.

    ``think`` (2026-07-06): when ``False``, disables the writer model's
    reasoning channel so a thinking-capable model doesn't burn its generation
    budget reasoning and truncate the visible draft. Threaded to
    ``ollama_chat_text``; ``None`` leaves the call unchanged.

    ``prompt_metrics`` (poindexter#868): when passed a dict, populates it
    with ``{"prompt_chars": <int>, "snippet_chars": <int>}`` — the size of
    the fully-rendered prompt actually sent to the model, and the portion of
    it from the snippet block. Optional and side-effect-only: every existing
    caller (including test fakes that stub this function out entirely) is
    unaffected. ``None`` (the default) is a no-op.

    The call is capped at :func:`writer_max_tokens` for ``target_length``, so
    a model that loops without emitting EOS stops at the budget rather than at
    the request timeout. ``completion_info`` (same side-effect contract as
    ``prompt_metrics``) receives the provider's report, including whether the
    cap was hit — see ``llm_text.ollama_chat_text`` — plus ``model``, the
    writer model this call resolved to.
    """
    from poindexter.services.llm_text import ollama_chat_text

    _sc = site_config
    snippet_max_chars = _sc.get_int(
        "writer_rag_context_snippet_max_chars", 500,
    )
    model = await _resolve_rag_writer_model(site_config=_sc)
    # Same string ``_embed_and_fetch_snippets`` embedded to retrieve these
    # chunks, so the window this picks is the one the vector search matched.
    snippet_block = _format_snippet_block(
        snippets, snippet_max_chars, f"{topic} — {angle}"
    )
    instructions = extra_instructions or ""
    prompt = get_prompt_manager().get_prompt(
        "atoms.two_pass_writer.generate_with_context",
        topic=topic,
        angle=angle,
        instructions=instructions,
        snippet_block=snippet_block,
        target_length=target_length,
        # The [CHART:] allowlist. two_pass is the writer canonical_blog
        # actually runs, so a chart marker offered ONLY on the initial_draft
        # prompt would never fire — which is precisely what happened to
        # [SCREENSHOT:] (poindexter#1002): zero image.screenshot assets have
        # ever been produced, because this prompt offers no markers at all.
        # Only the CHART marker is added here; image placement stays with the
        # decision agent, so the blast radius is one allowlisted, code-defined
        # chart rather than a change to how every post gets illustrated.
        chart_targets=_describe_chart_targets(_sc),
        # [SCREENSHOT:] was offered ONLY on blog_generation.initial_draft, but
        # canonical_blog runs THIS writer — so poindexter#1002 shipped inert:
        # zero image.screenshot media assets have ever been produced and 0 of
        # 199 recent drafts carried the marker, despite a qa-rails target being
        # configured the whole time. A marker the live writer is never told
        # about is indistinguishable from one it declined to use.
        #
        # …and offered on EVERY draft it was taken on posts about forever
        # chemicals, a MUD, and web tricks (2026-09-05 → 09-08), each shipping
        # a dashboard capture as its only image. Gated on the post's subject.
        screenshot_targets=screenshot_targets_for_post(
            _sc, topic_kind=topic_kind, texts=(topic, angle),
        ),
        image_subject_rule=writer_image_subject_rule(resolve_media_policy(_sc, niche_slug)),
        # [DATA-CHART:] — a chart of figures the research states, verified
        # number-by-number before it is drawn (services.data_chart). Rendered
        # by code so a niche that switches it off is never offered it.
        data_chart_instructions=data_chart_prompt_block(_sc, niche_slug),
    )
    if prompt_metrics is not None:
        prompt_metrics["prompt_chars"] = len(prompt)
        prompt_metrics["snippet_chars"] = len(snippet_block)
    if completion_info is not None:
        # The model this draft is dispatched to, resolved here and nowhere
        # else, so the caller records it instead of guessing (see
        # ``two_pass_writer`` ``draft_model``).
        completion_info["model"] = model
    # 2026-06-02 (poindexter#572): switched from ``_ollama_chat_json``
    # (which forces ``format=json`` on Ollama) to the plain-text
    # ``ollama_chat_text`` helper — mirrors the same fix already applied
    # to ``_revise_node`` on 2026-05-16. Thinking models (glm-4.7-5090,
    # qwen3) under ``response_format=json_object`` spend their whole token
    # budget in the reasoning channel and return EMPTY ``content`` — which
    # surfaced as canonical_blog "no content produced" on every task.
    # ``ollama_chat_text`` routes through ``dispatch_complete`` when a pool
    # is available and runs ``maybe_unwrap_json`` as belt-and-braces if a
    # model still emits a JSON envelope unprompted.
    return await ollama_chat_text(
        prompt,
        model=model,
        site_config=_sc,
        pool=pool,
        timeout_setting="niche_ollama_chat_timeout_seconds",
        task_id=task_id,
        phase="draft_generation",
        think=think,
        max_tokens=writer_max_tokens(_sc, target_length=target_length, model=model),
        completion_info=completion_info,
    )


if __name__ == "__main__":
    asyncio.run(test_generation())
