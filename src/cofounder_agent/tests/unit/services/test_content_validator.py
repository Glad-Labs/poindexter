"""
Unit tests for services/content_validator.py

Tests the programmatic quality gate: fake names, stats, impossible claims,
fabricated quotes, and company fact validation.
"""

import pytest

from poindexter.services.site_config import SiteConfig

_SC = SiteConfig()

from poindexter.modules.content.content_validator import (
    ValidationResult,
    _get_company_facts,
    validate_content,
)
from tests.unit._nonempty import nonempty


class TestValidateContentClean:
    """Content that should pass validation."""

    def test_clean_content_passes(self):
        result = validate_content(
            "How to Use FastAPI",
            "FastAPI is a modern web framework for building APIs with Python. "
            "It provides automatic documentation and type checking.",
            "FastAPI", site_config=_SC)
        assert result.passed is True
        assert result.critical_count == 0

    def test_long_technical_content(self):
        content = (
            "Docker containers provide isolated environments for applications. "
            "When you run docker build, the Dockerfile instructions create layers. "
            "Each layer is cached, making subsequent builds faster. "
            "The best practice is to use multi-stage builds to reduce image size. "
        ) * 10  # ~400 words
        result = validate_content("Docker Best Practices", content, "Docker", site_config=_SC)
        assert result.passed is True


class TestFakeNames:
    """Detect fabricated people cited as authorities."""

    def test_catches_fake_ceo(self):
        content = "Sarah Johnson, CEO at some company, said this was transformative."
        result = validate_content("AI Trends", content, "AI", site_config=_SC)
        assert any("fabricated" in i.description.lower() or "name" in i.description.lower()
                    for i in result.issues)

    def test_catches_fake_doctor(self):
        content = "Dr. Smith Williams published a groundbreaking study on AI."
        result = validate_content("AI Research", content, "AI", site_config=_SC)
        assert any("name" in i.description.lower() or "fabricated" in i.description.lower()
                    for i in result.issues)


class TestFakeStatistics:
    """Detect hallucinated statistics and studies."""

    def test_catches_fake_percentage(self):
        content = "Studies show a 47% reduction in deployment time when using Docker."
        result = validate_content("Docker", content, "Docker", site_config=_SC)
        has_stat_warning = any("statistic" in i.description.lower() or "percentage" in i.description.lower()
                              for i in result.issues)
        # This should flag as a potential hallucinated stat
        assert has_stat_warning or result.warning_count > 0

    def test_catches_fake_research_firm(self):
        content = "According to a 2024 study by McKinsey, AI adoption has increased 300%."
        result = validate_content("AI Adoption", content, "AI", site_config=_SC)
        assert any("statistic" in i.description.lower() or "study" in i.description.lower() or "citation" in i.description.lower()
                    for i in result.issues)


class TestCitationArtifactsAndPathLeaks:
    """#532 — flag citation artifacts + leaked internal path tokens."""

    def test_numeric_citation_bracket_flagged(self):
        content = "Transformers changed everything in NLP as the benchmarks show [12]. " * 3
        result = validate_content("AI Models", content, "AI", site_config=_SC)
        assert any(i.category == "citation_artifact" for i in result.issues)

    def test_parenthetical_citation_flagged(self):
        content = "The attention mechanism was a turning point (Vaswani et al., 2017) for the field. " * 3
        result = validate_content("AI Models", content, "AI", site_config=_SC)
        assert any(i.category == "citation_artifact" for i in result.issues)

    def test_author_year_citation_flagged(self):
        content = "Scaling laws are now well understood (Kaplan, 2020) across model sizes. " * 3
        result = validate_content("AI Models", content, "AI", site_config=_SC)
        assert any(i.category == "citation_artifact" for i in result.issues)

    def test_real_markdown_link_not_flagged_as_citation(self):
        # A genuine Markdown link must NOT trip the numeric-citation rule.
        content = "See the [official docs](https://example.com/guide) for setup details. " * 3
        result = validate_content("Docker", content, "Docker", site_config=_SC)
        assert not any(i.category == "citation_artifact" for i in result.issues)

    def test_leaked_internal_repo_path_flagged(self):
        content = "The fix lives in src/cofounder_agent/poindexter/services/image_service.py for the pipeline. " * 3
        result = validate_content("AI Pipelines", content, "AI", site_config=_SC)
        assert any(i.category == "leaked_path_token" for i in result.issues)

    def test_internal_package_name_flagged(self):
        content = "We refactored the cofounder_agent package into smaller modules this week. " * 3
        result = validate_content("Refactoring", content, "tech", site_config=_SC)
        assert any(i.category == "leaked_path_token" for i in result.issues)

    def test_generic_tech_path_not_flagged(self):
        # Generic coding prose must not false-positive on the internal-token rule.
        content = "Put your handler in app/routes/users.py and import the router. " * 3
        result = validate_content("Flask", content, "tech", site_config=_SC)
        assert not any(i.category == "leaked_path_token" for i in result.issues)


class TestCompanyFactValidation:
    """Detect impossible claims about the company."""

    def test_facts_are_configurable(self):
        """Company facts come from the site_config passed at call time (Wave 3f #667).

        The module-level COMPANY_FACTS is intentionally {} at import (no
        SiteConfig() fallback); _get_company_facts(site_config) populates per-call.
        """
        facts = _get_company_facts(_SC)
        assert "company_name" in facts
        assert "founded_year" in facts
        assert "team_size" in facts

    def test_catches_impossible_age_claim(self):
        company = _get_company_facts(_SC)["company_name"]
        content = f"{company} has been operating for over 10 years in the AI space."
        result = validate_content("About Us", content, "company", site_config=_SC)
        assert any("claim" in i.description.lower() or "years" in i.description.lower()
                    for i in result.issues)

    def test_second_person_your_revenue_is_not_a_company_claim(self):
        # 2026-08-20: "your revenue goal" matched the unbounded ``our`` in the
        # company_claim pattern and hard-vetoed an article addressing the
        # reader — two rewrite cycles chasing a phantom. Advice to the reader
        # is not a claim about the company.
        content = (
            "If you're running a one-person shop, your revenue goal is usually "
            "vague on purpose. An hour of funding talk won't fix that."
        )
        result = validate_content("Anti-goals", content, "business", site_config=_SC)
        assert not [i for i in result.issues if i.category == "company_claim"]

    def test_first_person_our_revenue_still_caught(self):
        content = "Last quarter our revenue tripled and our profit followed."
        result = validate_content("Update", content, "business", site_config=_SC)
        assert [i for i in result.issues if i.category == "company_claim"]


class TestFabricatedQuotes:
    """Detect made-up quotes attributed to people."""

    def test_catches_attributed_quote(self):
        content = '"This changes everything for our industry," says Marcus Chen, VP of Engineering.'
        result = validate_content("Industry News", content, "tech", site_config=_SC)
        assert any("quote" in i.description.lower() or "fabricated" in i.description.lower() or "name" in i.description.lower()
                    for i in result.issues)


class TestImagePlaceholders:
    """Detect LLM image placeholder artifacts left in content."""

    def test_catches_image_placeholder(self):
        content = "Here is some text.\n[IMAGE-1: A futuristic cityscape with AI robots]\nMore text follows."
        result = validate_content("AI Future", content, "AI", site_config=_SC)
        assert not result.passed
        assert any("placeholder" in i.description.lower() for i in result.issues)
        assert any(i.category == "image_placeholder" for i in result.issues)

    def test_catches_figure_placeholder(self):
        content = "The architecture is shown below.\n[FIGURE: System architecture diagram]\nAs you can see..."
        result = validate_content("Architecture", content, "tech", site_config=_SC)
        assert any(i.category == "image_placeholder" for i in result.issues)

    def test_catches_diagram_placeholder(self):
        content = "[DIAGRAM: Flow chart showing the data pipeline]"
        result = validate_content("Pipeline", content, "tech", site_config=_SC)
        assert any(i.category == "image_placeholder" for i in result.issues)

    def test_catches_screenshot_placeholder(self):
        content = "[SCREENSHOT: Dashboard showing metrics]"
        result = validate_content("Metrics", content, "tech", site_config=_SC)
        assert any(i.category == "image_placeholder" for i in result.issues)

    def test_no_false_positive_on_markdown_links(self):
        content = "Check out [this article](https://example.com) for more details."
        result = validate_content("Links", content, "tech", site_config=_SC)
        assert not any(i.category == "image_placeholder" for i in result.issues)

    def test_image_placeholder_is_critical(self):
        content = "[IMAGE-1: A beautiful sunset over the ocean]"
        result = validate_content("Sunset", content, "nature", site_config=_SC)
        image_issues = [i for i in result.issues if i.category == "image_placeholder"]
        assert all(i.severity == "critical" for i in image_issues)


class TestPlaceholderCitation:
    """#766 — hard-reject placeholder citations the writer invents (e.g. glm-4.7

    echoing the prompt's "internal snippets" vocabulary as "[INTERNAL SNIPPET]",
    or a markdown link whose href is a placeholder word like "(url)").
    """

    def test_catches_internal_snippet_label(self):
        content = "Token expansion is a common mistake [INTERNAL SNIPPET]."
        result = validate_content("Memory", content, "AI", site_config=_SC)
        assert not result.passed
        assert any(i.category == "placeholder_citation" for i in result.issues)

    def test_catches_internal_snippets_plural_and_indexed(self):
        for token in ("[INTERNAL SNIPPETS]", "[INTERNAL SNIPPET 2]"):
            content = f"As discussed {token}, the approach scales."
            result = validate_content("Scaling", content, "AI", site_config=_SC)
            assert any(i.category == "placeholder_citation" for i in result.issues), token

    def test_catches_internal_source_label(self):
        content = "The benchmark figures [INTERNAL SOURCE] show a 2x gain."
        result = validate_content("Benchmarks", content, "AI", site_config=_SC)
        assert any(i.category == "placeholder_citation" for i in result.issues)

    def test_catches_citation_needed(self):
        content = "GPUs draw more power than CPUs [citation needed]."
        result = validate_content("Power", content, "hardware", site_config=_SC)
        assert any(i.category == "placeholder_citation" for i in result.issues)

    def test_catches_placeholder_link_href_url(self):
        content = "Read [the original analysis](url) for the full breakdown."
        result = validate_content("Analysis", content, "AI", site_config=_SC)
        assert any(i.category == "placeholder_citation" for i in result.issues)

    def test_catches_internal_context_link_href(self):
        content = "See [our earlier post](internal_context_link) on this."
        result = validate_content("Earlier", content, "AI", site_config=_SC)
        assert any(i.category == "placeholder_citation" for i in result.issues)

    def test_placeholder_citation_is_critical(self):
        content = "A claim with no source [INTERNAL SNIPPET]."
        result = validate_content("Claim", content, "AI", site_config=_SC)
        pc = [i for i in result.issues if i.category == "placeholder_citation"]
        assert pc and all(i.severity == "critical" for i in pc)

    def test_no_false_positive_on_real_link(self):
        content = "Read [the paper](https://arxiv.org/abs/2401.00001) for details."
        result = validate_content("Paper", content, "AI", site_config=_SC)
        assert not any(i.category == "placeholder_citation" for i in result.issues)

    def test_no_false_positive_snippet_as_link_text(self):
        # "snippet" is legitimate link text when the href is a real URL; the
        # rule requires the "internal" prefix, so this must NOT fire.
        content = "Here's a handy [snippet](https://gist.github.com/x) to copy."
        result = validate_content("Snippet", content, "tech", site_config=_SC)
        assert not any(i.category == "placeholder_citation" for i in result.issues)

    def test_no_false_positive_on_relative_post_link(self):
        content = "See [our related guide](/posts/related-guide) for more."
        result = validate_content("Related", content, "AI", site_config=_SC)
        assert not any(i.category == "placeholder_citation" for i in result.issues)

    def test_catches_bare_source_parenthetical(self):
        # Finding #3 (2026-06-19 validation): the gemma writer dropped a literal
        # "(source)" placeholder instead of a real link. It reached the
        # awaiting_approval draft because the rule only modeled the "](source)"
        # markdown-href form, never a bare parenthetical.
        content = "Frame pacing matters more than raw FPS (source)."
        result = validate_content("Frametime", content, "gaming", site_config=_SC)
        assert not result.passed
        assert any(i.category == "placeholder_citation" for i in result.issues)

    def test_catches_bare_citation_parentheticals(self):
        for token in ("(citation)", "(Citation Needed)", "(add source)",
                      "(cite)", "(insert a link)", "(reference)"):
            content = f"Latency rises sharply under sustained load {token}."
            result = validate_content("Latency", content, "hardware", site_config=_SC)
            assert any(i.category == "placeholder_citation"
                       for i in result.issues), token

    def test_bare_parenthetical_placeholder_is_critical(self):
        content = "GPUs draw more power than CPUs (source)."
        result = validate_content("Power", content, "hardware", site_config=_SC)
        pc = [i for i in result.issues if i.category == "placeholder_citation"]
        assert pc and all(i.severity == "critical" for i in pc)

    def test_no_false_positive_on_real_parenthetical(self):
        # Only a parenthetical that is ONLY the placeholder word fires; one that
        # merely CONTAINS such a word is normal prose and must pass.
        for ok in (
            "The driver is open (source code is on GitHub).",
            "Check the numbers (see the benchmark chart below).",
            "Read the [spec](https://example.com/source) for full details.",
            "Wire the callback (a reference to the handler) before mounting.",
        ):
            result = validate_content("OK", ok, "AI", site_config=_SC)
            assert not any(i.category == "placeholder_citation"
                           for i in result.issues), ok

    def test_no_false_positive_markdown_tutorial_in_code_block(self):
        # A markdown tutorial may show "[text](url)" as an EXAMPLE inside a
        # fenced code block. Code spans are blanked before scanning, so it
        # must NOT fire.
        content = (
            "Markdown links use this syntax:\n\n"
            "```\n[text](url)\n```\n\n"
            "Inline, you can also write `[text](url)` to link out."
        )
        result = validate_content("Markdown 101", content, "tech", site_config=_SC)
        assert not any(i.category == "placeholder_citation" for i in result.issues)


class TestUnresolvedPlaceholders:
    """poindexter#489 — catch [posts/...] template tokens leaking to publish."""

    def test_catches_curly_brace_template(self):
        content = "Related reading: [posts/{slug}] on this topic."
        result = validate_content("Title", content, "tech", site_config=_SC)
        assert not result.passed
        assert any(i.category == "unresolved_placeholder" for i in result.issues)

    def test_catches_bare_uuid_reference(self):
        content = "Related: [posts/a1b2c3d4-e5f6-7890-abcd-1234567890ef] explains more."
        result = validate_content("Title", content, "tech", site_config=_SC)
        assert not result.passed
        assert any(i.category == "unresolved_placeholder" for i in result.issues)

    def test_catches_bare_slug_reference(self):
        content = "More on this in [posts/llm-workforce-thesis]."
        result = validate_content("Title", content, "tech", site_config=_SC)
        assert any(i.category == "unresolved_placeholder" for i in result.issues)

    def test_catches_post_id_variant(self):
        content = "Cross-reference: [POST_ID: 12345] for details."
        result = validate_content("Title", content, "tech", site_config=_SC)
        assert any(i.category == "unresolved_placeholder" for i in result.issues)

    def test_does_not_fire_on_resolved_markdown_link(self):
        # Real Markdown link: bracket immediately followed by paren.
        content = "Read [posts/llm-workforce-thesis](/posts/llm-workforce-thesis) for more."
        result = validate_content("Title", content, "tech", site_config=_SC)
        assert not any(i.category == "unresolved_placeholder" for i in result.issues)

    def test_does_not_fire_on_prose_brackets(self):
        # A real sentence with brackets but no posts/ path.
        content = "The system [logs everything] for audit purposes."
        result = validate_content("Title", content, "tech", site_config=_SC)
        assert not any(i.category == "unresolved_placeholder" for i in result.issues)

    @pytest.mark.parametrize("marker", [
        "[EXTERNAL_NEEDED: TDP figures for SP8 and SP7 EPYC 9006]",
        "[EXTERNAL_NEEDED]",
    ])
    def test_catches_the_writers_lookup_marker(self, marker):
        """89cf9aaf (2026-12-22) kept two of these and scored 100 here."""
        content = f"What we do not know yet:\n\n- {marker}\n"
        result = validate_content("Title", content, "tech", site_config=_SC)
        assert not result.passed
        assert any(i.category == "unresolved_placeholder" for i in result.issues)

    def test_unresolved_placeholder_is_critical(self):
        content = "See [posts/llm-workforce-thesis] for context."
        result = validate_content("Title", content, "tech", site_config=_SC)
        ph_issues = [i for i in result.issues if i.category == "unresolved_placeholder"]
        assert ph_issues, "expected at least one unresolved_placeholder issue"
        assert all(i.severity == "critical" for i in ph_issues)


class TestOrphanedAttribution:
    """poindexter#532 — orphaned attribution fragments (the writer dropped the
    subject of an attribution clause, leaving a sentence that opens with a
    lowercase 'points out that…' verb). Distinct from the numeric/parenthetical
    `citation_artifact` rule (TestCitationArtifactsAndPathLeaks); this rule was
    renamed to `orphaned_attribution` on merge to avoid colliding with the
    `citation_artifact` rule main already shipped for #532."""

    def test_catches_dangling_points_out_that(self):
        # The reported case: the named source was dropped, so a sentence
        # begins lowercase with "points out that".
        content = (
            "The tooling is barely enough. points out that this 'AI-enabled' "
            "approach often misses the mark for real teams."
        )
        result = validate_content("AI Tooling", content, "ai", site_config=_SC)
        assert any(i.category == "orphaned_attribution" for i in result.issues)

    def test_catches_dangling_argues_that(self):
        content = (
            "Latency was the real bottleneck. argues that caching alone never "
            "closed the gap on cold starts."
        )
        result = validate_content("Performance", content, "tech", site_config=_SC)
        assert any(i.category == "orphaned_attribution" for i in result.issues)

    def test_catches_orphan_at_line_start(self):
        # The orphan can also land at the start of a line when the prior
        # sentence ended the previous paragraph.
        content = (
            "The migration is finally complete.\n"
            "notes that the rollback path was never exercised under load."
        )
        result = validate_content("Migration", content, "tech", site_config=_SC)
        assert any(i.category == "orphaned_attribution" for i in result.issues)

    def test_no_false_positive_on_well_formed_attribution(self):
        # A complete sentence with a subject must NOT fire.
        content = (
            "Andrej Karpathy points out that prompt engineering is still "
            "an empirical craft. The author notes that this will change."
        )
        result = validate_content("LLMs", content, "ai", site_config=_SC)
        assert not any(i.category == "orphaned_attribution" for i in result.issues)

    def test_no_false_positive_on_decimal_then_verb(self):
        # "3.5 points" should not look like a sentence boundary + verb.
        content = "The model scored 3.5 points out of five on the eval suite."
        result = validate_content("Eval", content, "ai", site_config=_SC)
        assert not any(i.category == "orphaned_attribution" for i in result.issues)

    def test_orphaned_attribution_is_warning(self):
        content = (
            "The result was solid. explains that the cache hit rate climbed "
            "to ninety percent after the change."
        )
        result = validate_content("Caching", content, "tech", site_config=_SC)
        oa = [i for i in result.issues if i.category == "orphaned_attribution"]
        assert oa, "expected at least one orphaned_attribution issue"
        assert all(i.severity == "warning" for i in oa)


class TestInternalPathLeak:
    """poindexter#532 — internal reference tokens like [memory/...] bleeding
    into reader-facing prose."""

    def test_catches_memory_path_token(self):
        content = "As we decided earlier [memory/feedback_no_paid_apis] this stays local."
        result = validate_content("Decisions", content, "tech", site_config=_SC)
        assert any(i.category == "internal_path_leak" for i in result.issues)

    def test_catches_brain_path_token(self):
        content = "The watchdog logic [brain/bootstrap] handles restarts."
        result = validate_content("Self-healing", content, "tech", site_config=_SC)
        assert any(i.category == "internal_path_leak" for i in result.issues)

    def test_no_false_positive_on_resolved_markdown_link(self):
        content = "See [memory/notes](/notes) for the full write-up."
        result = validate_content("Notes", content, "tech", site_config=_SC)
        assert not any(i.category == "internal_path_leak" for i in result.issues)

    def test_no_false_positive_on_prose_brackets(self):
        content = "The system [logs everything] to a file for audit purposes."
        result = validate_content("Audit", content, "tech", site_config=_SC)
        assert not any(i.category == "internal_path_leak" for i in result.issues)

    def test_internal_path_leak_is_warning(self):
        content = "Context lives in [memory/decision_log] if you want the why."
        result = validate_content("Context", content, "tech", site_config=_SC)
        leaks = [i for i in result.issues if i.category == "internal_path_leak"]
        assert leaks, "expected at least one internal_path_leak issue"
        assert all(i.severity == "warning" for i in leaks)


class TestLeakedImagePrompts:
    """Detect leaked image generation prompts in content."""

    def test_catches_italic_image_prompt(self):
        content = "Here is the header image.\n*A split-screen comparison showing old vs new architecture with dramatic lighting*"
        result = validate_content("Architecture", content, "tech", site_config=_SC)
        assert any(i.category == "leaked_image_prompt" for i in result.issues)

    def test_no_false_positive_on_short_italic(self):
        content = "This is *important* text."
        result = validate_content("Test", content, "test", site_config=_SC)
        assert not any(i.category == "leaked_image_prompt" for i in result.issues)


class TestValidationResult:
    """Test the ValidationResult data structure."""

    def test_passed_when_no_critical(self):
        result = validate_content("Clean Title", "This is clean content with no issues.", "topic", site_config=_SC)
        assert result.passed is True
        assert isinstance(result.issues, list)

    def test_score_penalty_calculation(self):
        result = validate_content("Clean Title", "Clean content.", "topic", site_config=_SC)
        assert result.score_penalty >= 0
        assert result.score_penalty <= 100

    def test_critical_count_property(self):
        result = validate_content("Clean", "[IMAGE-1: a photo]", "topic", site_config=_SC)
        assert result.critical_count >= 1

    def test_warning_count_property(self):
        # Use a late_acronym_expansion example since fabrication
        # categories were promoted to critical on 2026-04-11.
        content = (
            "We rely on AWS for hosting. AWS provides everything. "
            "AWS makes deployment easy. AWS (Amazon Web Services) keeps "
            "adding services."
        )
        result = validate_content("Clean", content, "topic", site_config=_SC)
        assert result.warning_count >= 1

    def test_score_penalty_critical_is_10(self):
        result = validate_content("Clean", "[IMAGE-1: photo]", "topic", site_config=_SC)
        # 1 critical → at least 10 penalty
        assert result.score_penalty >= 10

    def test_score_penalty_warning_is_3(self):
        """A single warning issue contributes 3 to score_penalty."""
        content = (
            "We rely on AWS for hosting. AWS provides everything. "
            "AWS makes deployment easy. AWS (Amazon Web Services) keeps "
            "adding services."
        )
        result = validate_content("Clean", content, "topic", site_config=_SC)
        if result.warning_count > 0 and result.critical_count == 0:
            # Penalty should be a multiple of 3
            assert result.score_penalty % 3 == 0


# ---------------------------------------------------------------------------
# Hallucinated internal links
# ---------------------------------------------------------------------------


class TestHallucinatedLinks:
    def test_catches_our_guide_reference(self):
        content = "For more details, check out our guide on building scalable systems."
        result = validate_content("Title", content, "tech", site_config=_SC)
        assert any(i.category == "hallucinated_link" for i in result.issues)

    def test_catches_as_we_discussed_in_previous(self):
        content = "As we discussed in a previous post, this approach has tradeoffs."
        result = validate_content("Title", content, "tech", site_config=_SC)
        assert any(i.category == "hallucinated_link" for i in result.issues)

    def test_catches_check_out_our_post(self):
        content = "Check out our post on Docker best practices for more info."
        result = validate_content("Title", content, "tech", site_config=_SC)
        assert any(i.category == "hallucinated_link" for i in result.issues)

    def test_hallucinated_link_is_critical(self):
        # Promoted to critical on 2026-04-11 per Matt's "a fabrication
        # is a fail" direction — a link that looks valid but leads
        # nowhere is functionally a lie to the reader.
        content = "Read our guide on optimization techniques."
        result = validate_content("Title", content, "tech", site_config=_SC)
        link_issues = [i for i in result.issues if i.category == "hallucinated_link"]
        assert link_issues, "expected a hallucinated_link issue"
        assert all(i.severity == "critical" for i in link_issues)


# ---------------------------------------------------------------------------
# Brand contradictions
# ---------------------------------------------------------------------------


class TestBrandContradictions:
    def test_catches_openai_pricing_reference(self):
        content = "Compared to OpenAI API pricing, the local model is cheaper."
        result = validate_content("Title", content, "AI", site_config=_SC)
        assert any(i.category == "brand_contradiction" for i in result.issues)

    def test_catches_anthropic_subscription(self):
        content = "After paying for the Anthropic API subscription, costs added up fast."
        result = validate_content("Title", content, "AI", site_config=_SC)
        assert any(i.category == "brand_contradiction" for i in result.issues)

    def test_catches_paying_per_token(self):
        content = "Instead of paying per token to OpenAI, we run everything locally."
        result = validate_content("Title", content, "AI", site_config=_SC)
        assert any(i.category == "brand_contradiction" for i in result.issues)

    def test_brand_contradiction_is_warning(self):
        content = "OpenAI API costs eat into margins."
        result = validate_content("Title", content, "AI", site_config=_SC)
        contradictions = [i for i in result.issues if i.category == "brand_contradiction"]
        assert all(i.severity == "warning" for i in contradictions)


# ---------------------------------------------------------------------------
# Fabricated personal experiences
# ---------------------------------------------------------------------------


class TestFabricatedExperiences:
    def test_catches_sat_in_meeting(self):
        content = "Last week I sat in a meeting with a startup founder who needed help."
        result = validate_content("Title", content, "tech", site_config=_SC)
        assert any(i.category == "fabricated_experience" for i in result.issues)

    def test_catches_at_my_company(self):
        content = "At my current company, we use this exact pattern."
        result = validate_content("Title", content, "tech", site_config=_SC)
        assert any(i.category == "fabricated_experience" for i in result.issues)

    def test_catches_client_of_mine(self):
        content = "A client of mine asked about this issue last week."
        result = validate_content("Title", content, "tech", site_config=_SC)
        assert any(i.category == "fabricated_experience" for i in result.issues)

    def test_catches_recent_anecdote(self):
        content = "Last month we deployed this to production and it worked."
        result = validate_content("Title", content, "tech", site_config=_SC)
        assert any(i.category == "fabricated_experience" for i in result.issues)

    def test_catches_dollar_amount_anecdote(self):
        content = "It saved us $1,200/month in compute costs."
        result = validate_content("Title", content, "tech", site_config=_SC)
        assert any(i.category == "fabricated_experience" for i in result.issues)

    def test_catches_fabricated_dialogue(self):
        content = '"This is a great approach for our use case," he said with a smile.'
        result = validate_content("Title", content, "tech", site_config=_SC)
        assert any(i.category == "fabricated_experience" for i in result.issues)


# ---------------------------------------------------------------------------
# Title-based age/year claims
# ---------------------------------------------------------------------------


class TestTitleYearClaims:
    def test_catches_numeric_year_in_title(self):
        result = validate_content(
            "What I Learned in 5 Years of Building AI Systems",
            "Some content here.",
            "AI", site_config=_SC)
        # Critical because company is < 1 year old
        assert any(
            i.category == "company_claim" and "year" in i.description.lower()
            for i in result.issues
        )

    def test_catches_written_year_in_title(self):
        result = validate_content(
            "Three Years of Lessons from Production",
            "Some content here.",
            "tech", site_config=_SC)
        assert any(
            i.category == "company_claim" and "year" in i.description.lower()
            for i in result.issues
        )

    def test_does_not_flag_one_year(self):
        result = validate_content("After 1 Year of Building", "content", "tech", site_config=_SC)
        # Singular year is valid since company is ~1 year old
        year_claims = [
            i for i in result.issues
            if i.category == "company_claim" and "year" in i.description.lower()
        ]
        assert len(year_claims) == 0

    def test_numeric_year_claim_is_critical(self):
        result = validate_content("10 Years of Wisdom", "content", "tech", site_config=_SC)
        year_issues = [
            i for i in result.issues
            if i.category == "company_claim" and "year" in i.description.lower()
        ]
        assert all(i.severity == "critical" for i in year_issues)


# ---------------------------------------------------------------------------
# Late acronym expansion
# ---------------------------------------------------------------------------


class TestLateAcronymExpansion:
    def test_catches_late_expansion(self):
        content = (
            "We use a CRM for tracking leads. The CRM integrates with our other tools. "
            "Our CRM (Customer Relationship Management) is essential to operations."
        )
        result = validate_content("Title", content, "tech", site_config=_SC)
        assert any(i.category == "late_acronym_expansion" for i in result.issues)

    def test_does_not_flag_first_use_expansion(self):
        content = (
            "Our CRM (Customer Relationship Management) is essential. The CRM tracks leads."
        )
        result = validate_content("Title", content, "tech", site_config=_SC)
        # Expansion was on first use, not flagged
        assert not any(i.category == "late_acronym_expansion" for i in result.issues)

    def test_late_expansion_is_warning(self):
        content = (
            "We rely on AWS for hosting. AWS provides everything. AWS makes deployment easy. "
            "AWS (Amazon Web Services) keeps adding services."
        )
        result = validate_content("Title", content, "tech", site_config=_SC)
        late_issues = [i for i in result.issues if i.category == "late_acronym_expansion"]
        # If matched, should be warning severity
        for i in nonempty(late_issues, "late_issues"):
            assert i.severity == "warning"


# ---------------------------------------------------------------------------
# _strip_html
# ---------------------------------------------------------------------------


class TestStripHtml:
    def test_removes_simple_tags(self):
        from poindexter.modules.content.content_validator import _strip_html
        assert _strip_html("<p>Hello</p>") == "Hello"

    def test_removes_nested_tags(self):
        from poindexter.modules.content.content_validator import _strip_html
        result = _strip_html("<div><p>nested <span>text</span></p></div>")
        assert "<" not in result
        assert ">" not in result

    def test_removes_attributes(self):
        from poindexter.modules.content.content_validator import _strip_html
        assert _strip_html('<a href="https://x.com">link</a>') == "link"

    def test_plain_text_unchanged(self):
        from poindexter.modules.content.content_validator import _strip_html
        assert _strip_html("plain text no tags") == "plain text no tags"


# ---------------------------------------------------------------------------
# Edge cases: empty/None inputs
# ---------------------------------------------------------------------------


class TestEdgeCases:
    def test_empty_title_and_content(self):
        result = validate_content("", "", "", site_config=_SC)
        assert result.passed is True
        assert result.issues == []

    def test_none_title_treated_as_empty(self):
        result = validate_content(None, "content here", "topic", site_config=_SC)  # type: ignore[arg-type]
        assert isinstance(result, ValidationResult)

    def test_none_content_treated_as_empty(self):
        result = validate_content("title", None, "topic", site_config=_SC)  # type: ignore[arg-type]
        assert isinstance(result, ValidationResult)
        assert result.passed is True

    def test_html_stripped_before_pattern_matching(self):
        """HTML tags should not interfere with pattern matching."""
        content = "<p>[IMAGE-1: a photo]</p>"
        result = validate_content("Title", content, "topic", site_config=_SC)
        assert any(i.category == "image_placeholder" for i in result.issues)

    def test_line_numbers_recorded_in_issues(self):
        """Issues should have a line_number > 0 when matched."""
        content = "First line.\nSecond line.\n[IMAGE-1: third line photo]"
        result = validate_content("Title", content, "topic", site_config=_SC)
        image_issues = [i for i in result.issues if i.category == "image_placeholder"]
        assert all(i.line_number > 0 for i in image_issues)

    def test_matched_text_truncated_to_100_chars(self):
        long_match = "[IMAGE-1: " + "x" * 200 + "]"
        result = validate_content("Title", long_match, "topic", site_config=_SC)
        image_issues = [i for i in result.issues if i.category == "image_placeholder"]
        for i in nonempty(image_issues, "image_issues"):
            assert len(i.matched_text) <= 100


class TestBannedHeaders:
    """Structural warning when posts use generic section titles. The prompt
    already tells the LLM not to, but some models ignore it — this is a
    backstop that penalizes the score (warning, not critical)."""

    def test_conclusion_header_is_warning(self):
        content = "Some intro paragraph.\n\n## Conclusion\n\nwrap up.\n"
        result = validate_content("Title", content, "topic", site_config=_SC)
        banned = [i for i in result.issues if i.category == "banned_header"]
        assert banned, "Expected banned_header issue for ## Conclusion"
        assert banned[0].severity == "warning"
        assert result.passed is True  # warning does not fail content

    def test_introduction_header_is_warning(self):
        content = "First line.\n\n## Introduction\n\nhi there.\n"
        result = validate_content("Title", content, "topic", site_config=_SC)
        assert any(i.category == "banned_header" for i in result.issues)

    def test_summary_header_is_warning(self):
        content = "Some content.\n\n## Summary\n\nhere it is.\n"
        result = validate_content("Title", content, "topic", site_config=_SC)
        assert any(i.category == "banned_header" for i in result.issues)

    def test_creative_header_is_ok(self):
        content = "Content.\n\n## Why Most Developers Get This Wrong\n\nBody.\n"
        result = validate_content("Title", content, "topic", site_config=_SC)
        assert not any(i.category == "banned_header" for i in result.issues)

    def test_conclusion_case_insensitive(self):
        content = "Body.\n\n### CONCLUSION\n\nwrap.\n"
        result = validate_content("Title", content, "topic", site_config=_SC)
        assert any(i.category == "banned_header" for i in result.issues)

    def test_trailing_colon_still_caught(self):
        content = "Body.\n\n## Conclusion:\n\nwrap.\n"
        result = validate_content("Title", content, "topic", site_config=_SC)
        assert any(i.category == "banned_header" for i in result.issues)


class TestFillerIntros:
    """'In this post/article' and 'In today's fast-paced' are common LLM
    crutches. Warning-level, same policy as banned headers."""

    def test_in_this_post_intro_flagged(self):
        content = "In this post, we will explore how to build a thing.\n\n## Body\n\ncontent.\n"
        result = validate_content("Title", content, "topic", site_config=_SC)
        assert any(i.category == "filler_intro" for i in result.issues)

    def test_in_this_article_intro_flagged(self):
        content = "In this article we will cover the steps.\n\n## Section\n\ncontent.\n"
        result = validate_content("Title", content, "topic", site_config=_SC)
        assert any(i.category == "filler_intro" for i in result.issues)

    def test_in_todays_fast_paced_flagged(self):
        content = "In today's fast-paced digital world, things move quickly.\n\n## Body\n\nx.\n"
        result = validate_content("Title", content, "topic", site_config=_SC)
        assert any(i.category == "filler_intro" for i in result.issues)

    def test_strong_hook_is_fine(self):
        content = "PostgreSQL will crumble under load if you ignore connection pooling.\n\n## Body\n\nx.\n"
        result = validate_content("Title", content, "topic", site_config=_SC)
        assert not any(i.category == "filler_intro" for i in result.issues)

    def test_only_checks_first_500_chars(self):
        """Filler phrases deep in the body should NOT trigger (intro-only check)."""
        content = "Strong hook about concrete problem. " + ("Body text. " * 60) + "In this post, deep content.\n"
        result = validate_content("Title", content, "topic", site_config=_SC)
        assert not any(i.category == "filler_intro" for i in result.issues)


# ============================================================================
# Banned-transition openers (poindexter#232)
# ============================================================================


class TestBannedTransitionOpeners:
    """Stock-LLM transition words at sentence start are linguistic tells.

    Rule fires once when the post crosses the threshold (default >2 — i.e.
    three or more occurrences). Below the threshold is allowed because one
    or two of these openers is normal English.
    """

    def test_over_threshold_emits_one_warning(self):
        content = (
            "Caching changes the math of expensive queries. "
            "Furthermore, it reduces tail latency for cold reads. "
            "Moreover, it shrinks the blast radius of a stuck upstream. "
            "Additionally, the operator can tune the TTL per route. "
            "In conclusion, the trade-off lands on the side of caching.\n"
        )
        result = validate_content("Caching post", content, "infra", site_config=_SC)
        warnings = [i for i in result.issues if i.category == "banned_transition_opener"]
        assert len(warnings) == 1
        assert "4" in warnings[0].description or "4×" in warnings[0].description

    def test_under_threshold_is_silent(self):
        """Two or fewer banned openers stay below the threshold."""
        content = (
            "Caching is a real lever. "
            "Furthermore, it reduces tail latency for cold reads. "
            "Moreover, it shrinks the blast radius of a stuck upstream.\n"
        )
        result = validate_content("Caching post", content, "infra", site_config=_SC)
        assert not any(i.category == "banned_transition_opener" for i in result.issues)

    def test_midsentence_match_is_ignored(self):
        """A banned word inside a sentence (not at sentence start) is fine."""
        content = (
            "There is, furthermore, no obvious win in moreover-style writing. "
            "The team would, additionally, prefer concrete examples. "
            "Notably-named patterns aside, prose carries the post.\n"
        )
        result = validate_content("Style post", content, "writing", site_config=_SC)
        assert not any(i.category == "banned_transition_opener" for i in result.issues)

    def test_clean_post_passes(self):
        content = (
            "Postgres connection pooling deserves a real budget. "
            "Without it, a burst of cold-cache reads will queue behind every "
            "long write. PgBouncer in transaction mode is the default we reach for.\n"
        )
        result = validate_content("Pooling", content, "infra", site_config=_SC)
        assert not any(i.category == "banned_transition_opener" for i in result.issues)


# ============================================================================
# Buzzword-density (LLM-tell vocabulary) — anti-LLM-tells follow-up to #493
# ============================================================================


class TestBuzzwordDensity:
    """Distinct LLM-tell buzzwords (delve / testament / tapestry / etc.) above
    the threshold = 2 should emit ONE warning per post. From the 2026-05-19
    feedback_writing_anti_llm_tells memory: ≥3 distinct buzzwords reads as
    clearly machine-written and trips the rule.
    """

    def test_three_distinct_buzzwords_emits_warning(self):
        content = (
            "Let's delve into the architecture. The new system is a testament "
            "to careful design. It weaves together a tapestry of components, "
            "each well-tested.\n"
        )
        result = validate_content("Arch post", content, "infra", site_config=_SC)
        warnings = [i for i in result.issues if i.category == "buzzword_density"]
        assert len(warnings) == 1
        # Description should call out the count and list the offenders.
        assert "delve" in warnings[0].description
        assert "testament" in warnings[0].description
        assert "tapestry" in warnings[0].description

    def test_two_distinct_buzzwords_stays_silent(self):
        """Two distinct stays at the threshold (not >threshold), no fire."""
        content = (
            "We delve into the topic. The result is a testament to discipline. "
            "Nothing else is going on here.\n"
        )
        result = validate_content("Two buzzwords", content, "infra", site_config=_SC)
        assert not any(i.category == "buzzword_density" for i in result.issues)

    def test_one_buzzword_repeated_many_times_stays_silent(self):
        """One word four times = one writer in love with one word, NOT the
        LLM-cadence pattern. The rule counts DISTINCT buzzwords, not total."""
        content = (
            "We delve into the topic. We delve more deeply. We delve further. "
            "And we delve again, because the topic is rich.\n"
        )
        result = validate_content("Delvers anonymous", content, "infra", site_config=_SC)
        assert not any(i.category == "buzzword_density" for i in result.issues)

    def test_multiword_phrase_at_its_core_counts(self):
        """``at its core`` and ``at the heart of`` are multi-word LLM tells."""
        content = (
            "At its core, the design is simple. At the heart of the system "
            "is a queue. The multifaceted approach pays off.\n"
        )
        result = validate_content("Multi-word", content, "infra", site_config=_SC)
        warnings = [i for i in result.issues if i.category == "buzzword_density"]
        assert len(warnings) == 1
        assert "at its core" in warnings[0].description
        assert "at the heart of" in warnings[0].description
        assert "multifaceted" in warnings[0].description

    def test_case_insensitive_matching(self):
        """Sentence-start "Delve..." should match as well as lowercase."""
        content = (
            "Delve into this. The system is a Testament to good design. "
            "It's a multifaceted approach.\n"
        )
        result = validate_content("Caps post", content, "infra", site_config=_SC)
        warnings = [i for i in result.issues if i.category == "buzzword_density"]
        assert len(warnings) == 1

    def test_word_boundaries_no_false_positive_on_substring(self):
        """``delver`` (not a banned word) shouldn't match ``delve``."""
        content = (
            "A delver into ancient lore. A testament that holds promise. "
            "Multifaceted means many-sided.\n"
        )
        result = validate_content("Word boundaries", content, "infra", site_config=_SC)
        warnings = [i for i in result.issues if i.category == "buzzword_density"]
        # "testament" + "multifaceted" = 2 distinct ≤ threshold 2 → no fire
        assert not warnings

    def test_clean_post_passes(self):
        content = (
            "Postgres connection pooling deserves a real budget. "
            "Without it, a burst of cold-cache reads will queue behind every "
            "long write. PgBouncer in transaction mode is the default.\n"
        )
        result = validate_content("Pooling", content, "infra", site_config=_SC)
        assert not any(i.category == "buzzword_density" for i in result.issues)


# ============================================================================
# Known-Wrong Hardware Facts (added 2026-04-11, Gitea #192)
# ============================================================================


class TestKnownWrongHardwareFacts:
    """Regression tests for the RTX 5090 24GB VRAM false claim.

    The writer (gemma3:27b) has a training cutoff before the 5090 launch
    and "remembers" it as having 24GB VRAM. The actual spec is 32GB.
    This validator catches that specific false claim as a CRITICAL issue.

    Patterns are now loaded from the fact_overrides DB table at runtime.
    Tests mock _load_fact_overrides_sync to inject the patterns without a DB.
    """

    # The same patterns that are seeded in the fact_overrides table
    _TEST_OVERRIDES = [
        (
            r"(?:RTX\s*)?5090[^.]{0,80}?(?:24\s*GB|24GB|24\s*gigabytes)(?!\s*(?:/|per|plus))",
            "RTX 5090 has 32GB VRAM, not 24GB.",
            "critical",
        ),
        (
            r"(?:24\s*GB|24GB|24\s*gigabytes)(?:\s+of)?\s+(?:VRAM|video\s+memory|GDDR\w*)[^.]{0,80}?(?:RTX\s*)?5090",
            "RTX 5090 has 32GB VRAM, not 24GB.",
            "critical",
        ),
    ]

    @pytest.fixture(autouse=True)
    def _mock_fact_overrides(self, monkeypatch):
        """Inject test patterns without hitting the DB."""
        import poindexter.modules.content.content_validator as cv
        monkeypatch.setattr(
            cv, "_load_fact_overrides_sync", lambda *_a, **_kw: self._TEST_OVERRIDES
        )

    def test_rtx_5090_24gb_detected(self):
        content = "The NVIDIA GeForce RTX 5090, with its massive VRAM (24GB), allows local inference."
        result = validate_content("Title", content, "topic", site_config=_SC)
        hw_issues = [i for i in result.issues if i.category == "known_wrong_fact"]
        assert len(hw_issues) >= 1
        assert result.passed is False  # critical = blocks approval

    def test_rtx_5090_24gb_reversed_order(self):
        """'24GB VRAM on the 5090' (number before product name) is also caught."""
        content = "With 24GB of VRAM, the RTX 5090 is a beast for local AI."
        result = validate_content("Title", content, "topic", site_config=_SC)
        hw_issues = [i for i in result.issues if i.category == "known_wrong_fact"]
        assert len(hw_issues) >= 1

    def test_rtx_5090_32gb_is_fine(self):
        """Correct spec (32GB) should NOT be flagged."""
        content = "The RTX 5090 ships with 32GB GDDR7 VRAM for local LLM inference."
        result = validate_content("Title", content, "topic", site_config=_SC)
        hw_issues = [i for i in result.issues if i.category == "known_wrong_fact"]
        assert hw_issues == []

    def test_false_positive_cost_not_triggered(self):
        """'5090 costs $24,000' should NOT match (24 is a dollar amount, not GB)."""
        content = "The RTX 5090 system costs approximately $24,000 fully loaded."
        result = validate_content("Title", content, "topic", site_config=_SC)
        hw_issues = [i for i in result.issues if i.category == "known_wrong_fact"]
        assert hw_issues == []

    def test_false_positive_other_gpu_not_triggered(self):
        """'RTX 4090 24GB' should NOT match (4090 actually has 24GB — it's correct)."""
        content = "The RTX 4090 with its 24GB VRAM was the previous king of consumer AI."
        result = validate_content("Title", content, "topic", site_config=_SC)
        hw_issues = [i for i in result.issues if i.category == "known_wrong_fact"]
        assert hw_issues == []


# ============================================================================
# Filler Phrase Patterns (added 2026-04-11)
# ============================================================================


class TestFillerPhrases:
    """Test filler-phrase detector in the body text."""

    def test_many_organizations_have_found(self):
        content = "Many organizations have found that self-hosting is cost-effective. Details here."
        result = validate_content("Title", content, "topic", site_config=_SC)
        filler = [i for i in result.issues if i.category == "filler_phrase"]
        assert len(filler) >= 1
        assert result.passed is True  # warning, not critical

    def test_future_of_ai_is_here(self):
        content = "The future of AI is here and it's running on local hardware."
        result = validate_content("Title", content, "topic", site_config=_SC)
        filler = [i for i in result.issues if i.category == "filler_phrase"]
        assert len(filler) >= 1

    def test_unlock_the_potential(self):
        content = "Unlock the full potential of your local GPU with these techniques."
        result = validate_content("Title", content, "topic", site_config=_SC)
        filler = [i for i in result.issues if i.category == "filler_phrase"]
        assert len(filler) >= 1

    def test_concrete_claim_not_flagged(self):
        content = "Quantized 4-bit models run at 45 tokens/second on the RTX 5090."
        result = validate_content("Title", content, "topic", site_config=_SC)
        filler = [i for i in result.issues if i.category == "filler_phrase"]
        assert filler == []


# ============================================================================
# GH-91: Warning → critical promotion + Prometheus counter
# ============================================================================


class TestWarningThresholdPromotion:
    """When a single warning category exceeds the reject threshold, every
    warning in that category should be promoted to critical. This is the
    fix for the bug where a post with 9 `unlinked_citation` warnings
    still passed QA at Q80."""

    def _many_filler_phrases(self) -> str:
        # Construct a body with multiple `filler_phrase` warnings.
        # `filler_phrase` is a pure warning category with no separate
        # severity promotion path, so it isolates the count-based
        # promotion. Ends with a period so the truncation detector
        # stays quiet.
        lines = [
            "Many organizations have found this approach useful.",
            "The future of AI is here and it runs locally.",
            "Unlock the full potential of your GPU with these techniques.",
            "In today's fast-paced digital world, things change quickly.",
            "Many companies have found success with self-hosting.",
        ]
        # Pad with neutral prose so the truncation detector stays happy
        # and the post is long enough for other validators to not care.
        return " ".join(lines) + " End of body text."

    def test_many_warnings_promotes_to_critical(self):
        content = self._many_filler_phrases()
        result = validate_content("Title", content, "topic", site_config=_SC)
        filler = [i for i in result.issues if i.category == "filler_phrase"]
        assert len(filler) >= 4, (
            f"expected many filler_phrase matches, got {len(filler)}"
        )
        # Count (>= 4) exceeds default threshold of 3, so every
        # filler_phrase warning should be promoted to critical.
        assert all(i.severity == "critical" for i in filler), (
            f"expected all filler warnings promoted to critical, "
            f"got severities {[i.severity for i in filler]}"
        )
        assert result.passed is False, (
            "promoted warnings should block the post"
        )

    def test_two_warnings_stay_as_warnings(self):
        # Two filler_phrase matches — BELOW the default threshold of 3,
        # so they should remain warnings and the post should pass.
        content = (
            "Many organizations have found this helpful. "
            "The future of local inference is here today. "
            "Regular prose continues without any filler afterwards."
        )
        result = validate_content("Title", content, "topic", site_config=_SC)
        filler = [i for i in result.issues if i.category == "filler_phrase"]
        assert len(filler) == 2, (
            f"expected exactly 2 filler matches, got {len(filler)}"
        )
        # No promotion — count 2 <= threshold 3
        assert all(i.severity == "warning" for i in filler)
        assert result.passed is True


class TestNamedSourceNoUrlPromotion:
    """Unlinked citations that name a source type (Medium / article /
    blog post / documentation / paper / study) without a URL.

    The per-instance promotion path was gated off in 2026-05-03 (default
    ``content_validator_named_source_promote_enabled = false``) after
    task 1738's dev_diary post tripped it 7+ times on legitimate
    citations the writer hadn't yet wrapped in Markdown links and the
    veto killed the post. The (a) per-category threshold path still
    catches genuine spam — that's enough signal without a single
    instance being a hard veto.

    These tests assert the new default-off behavior. To re-enable the
    aggressive per-instance promotion (e.g. if a future writer
    regression starts emitting fabricated attributions and the
    threshold path doesn't catch them), set
    ``content_validator_named_source_promote_enabled=true`` in
    app_settings; the legacy behavior is preserved behind the flag."""

    def test_medium_article_without_url_stays_warning_by_default(self):
        # Exact log example from GH-91 — "Medium article" with no URL.
        # Pre-2026-05-03 this promoted to critical; after the gate-off
        # default it stays at warning. A single warning is not enough to
        # veto the post.
        content = (
            "This technique works well in practice, as highlighted in this Medium article."
        )
        result = validate_content("Title", content, "topic", site_config=_SC)
        unlinked = [i for i in result.issues if i.category == "unlinked_citation"]
        assert unlinked, "expected an unlinked_citation match"
        assert all(i.severity == "warning" for i in unlinked), \
            "named-source-without-URL promotion is gated off by default; should stay warning"
        # One warning is not a hard veto — passed should be True.
        assert result.passed is True

    def test_article_on_redis_memory_usage_without_url_stays_warning_by_default(self):
        content = "As noted in this article on Redis memory usage, caching matters."
        result = validate_content("Title", content, "topic", site_config=_SC)
        unlinked = [i for i in result.issues if i.category == "unlinked_citation"]
        assert unlinked
        assert all(i.severity == "warning" for i in unlinked)

    def test_medium_article_with_url_stays_warning(self):
        # The detector still flags the prose, but because a URL sits within
        # 100 chars the named-source promoter does not fire. Severity stays
        # at warning (post still passes since it's only one warning).
        content = (
            "This technique works, as highlighted in this Medium article "
            "https://medium.com/@someone/example-post-12345 which explains the details."
        )
        result = validate_content("Title", content, "topic", site_config=_SC)
        unlinked = [i for i in result.issues if i.category == "unlinked_citation"]
        if unlinked:
            assert all(i.severity == "warning" for i in unlinked)

    def test_generic_unlinked_citation_stays_warning(self):
        # An unlinked_citation that does NOT name a source type should
        # remain a warning (unless the count threshold fires, which it
        # doesn't here since we only have one match).
        content = "The Shadow Price of Speed: What Tech Teams Get Wrong Every Time"
        result = validate_content("Title", content, "topic", site_config=_SC)
        unlinked = [i for i in result.issues if i.category == "unlinked_citation"]
        if unlinked:
            assert all(i.severity == "warning" for i in unlinked)


class TestPrometheusCounterEmission:
    """The Prometheus counter exposed as
    ``content_validator_warnings_total{rule=...}`` should increment once
    per warning, labeled by the validator rule category. We test by
    reading the in-process counter's value directly.
    """

    def _read_counter(self, rule: str) -> float:
        """Read the current value of the warnings counter for ``rule``."""
        from poindexter.modules.content.content_validator import CONTENT_VALIDATOR_WARNINGS_TOTAL

        # prometheus_client Counter stores per-label data on the internal
        # metric. We read the value via the public `_metrics` dict. If
        # the counter is the no-op shim (no prometheus_client installed),
        # skip the test — there's nothing to observe.
        labeled = CONTENT_VALIDATOR_WARNINGS_TOTAL.labels(rule=rule)
        # Counter._value is an exposed synchronization primitive; .get()
        # returns the current count.
        val = getattr(labeled, "_value", None)
        if val is None or not hasattr(val, "get"):
            pytest.skip("prometheus_client not installed in this environment")
        return float(val.get())

    def test_counter_increments_per_warning(self):
        rule = "filler_phrase"
        before = self._read_counter(rule)
        # Three filler phrases → three counter increments
        content = (
            "Many organizations have found that self-hosting is cost-effective.\n"
            "The future of AI is here and it's running on local hardware.\n"
            "Unlock the full potential of your local GPU with these techniques.\n"
        )
        validate_content("Title", content, "topic", site_config=_SC)
        after = self._read_counter(rule)
        assert after - before >= 3, (
            f"expected counter to advance by at least 3, went from {before} to {after}"
        )

    def test_counter_label_matches_rule_category(self):
        """Each rule increments its own labeled series, not a shared one."""
        rule_filler = "filler_phrase"
        rule_unlinked = "unlinked_citation"
        before_filler = self._read_counter(rule_filler)
        before_unlinked = self._read_counter(rule_unlinked)
        # Only a filler phrase in this input; unlinked_citation must NOT
        # advance. (The detector doesn't fire on clean prose.)
        validate_content(
            "Title",
            "Many organizations have found this approach works.",
            "topic", site_config=_SC)
        after_filler = self._read_counter(rule_filler)
        after_unlinked = self._read_counter(rule_unlinked)
        assert after_filler > before_filler
        assert after_unlinked == before_unlinked


class TestHallucinatedReferenceDetection:
    """GH-83 part b — catch hallucinated library/API references + topic
    mismatches. Built on top of #91's validator-warning plumbing; the
    ``hallucinated_reference`` category uses the same per-rule threshold
    promotion and QA-score penalty as ``unlinked_citation``.

    Real cases from the production log that motivated this rule:
      * ``schedule_callback(event)`` described as a central asyncio
        function — asyncio has no such thing (actual API: ``loop.call_soon``,
        ``loop.call_later``, etc.).
      * ``CadQuery`` recommended from an ai-ml asyncio post — CadQuery is
        a 3D CAD library, topically orthogonal to asyncio.
    """

    def _hallucinated_issues(self, result):
        return [i for i in result.issues if i.category == "hallucinated_reference"]

    def test_real_asyncio_api_not_flagged(self):
        """``asyncio.run`` / ``loop.call_soon()`` are real — no flags."""
        content = (
            "Use `asyncio.run()` to start the event loop. "
            "Within the loop, `loop.call_soon(callback)` schedules work "
            "and `loop.call_later(0.1, callback)` defers it. "
            "`asyncio.create_task(coro)` wraps a coroutine in a Task."
        )
        result = validate_content(
            "How asyncio Works",
            content,
            topic="asyncio",
            tags=["ai-ml", "backend"], site_config=_SC)
        hallucinated = self._hallucinated_issues(result)
        assert not hallucinated, (
            f"real asyncio APIs should not be flagged, got: {[h.matched_text for h in hallucinated]}"
        )

    def test_quantization_precision_vocab_not_flagged(self):
        """Precision / quantization formats (fp16, int8, int4, bf16, qat, gguf,
        gptq, awq) are core AI/ML + hardware vocabulary, not libraries. A
        quantization post — squarely an AI/ML brand niche — was hard-rejected
        when ``FP16`` got flagged as a 'hallucinated library/API reference'
        (prod task 2d81e084: 98/100 quality, critic called it publication-ready,
        every other rail passed). They belong in the shipped base whitelist
        beside ``vram`` / ``gpu`` / ``llm`` / ``gemma``.

        Content deliberately uses the two shapes the extractor actually picks
        up (verified against ``_HALLUCINATED_REF_PATTERNS``): backtick-lowercase
        (`` `int8` ``, pattern 3) and verb-prefixed uppercase (``use FP16`` —
        the real prod trigger, pattern 5). A naive `` `FP16` `` (backtick-upper)
        matches no pattern and would never reach the whitelist, so it can't
        guard the fix. ``_SC`` has no ``hallucination_whitelist_additions`` key
        set, so additions are empty here without any patching — this pins the
        CODE base list, not an operator override."""
        content = (
            "Quantization shrinks models to fit consumer VRAM. Most ship in "
            "`fp16`, and teams adopt `int8` or `int4` to halve or quarter the "
            "memory footprint. `bf16` keeps more dynamic range, and `qat` "
            "recovers accuracy lost to rounding. In practice you use FP16 at "
            "inference, then import GGUF checkpoints and try GPTQ kernels; "
            "`gguf`, `gptq`, and `awq` are the common local-inference formats."
        )
        result = validate_content(
            "Quantization and VRAM",
            content,
            topic="quantization vram",
            tags=["ai-ml", "hardware"], site_config=_SC)
        hallucinated = self._hallucinated_issues(result)
        assert not hallucinated, (
            "precision/quant vocab must not be flagged as hallucinated libraries, "
            f"got: {[h.matched_text for h in hallucinated]}"
        )

    def test_schedule_callback_flagged_as_hallucinated(self):
        """Fabricated asyncio function should fire hallucinated_reference."""
        content = (
            "The `schedule_callback(event)` is a central function "
            "responsible for adding tasks to the loop's processing queue."
        )
        result = validate_content(
            "How asyncio Works",
            content,
            topic="asyncio",
            tags=["ai-ml"], site_config=_SC)
        hallucinated = self._hallucinated_issues(result)
        assert any(
            "schedule_callback" in h.matched_text for h in hallucinated
        ), f"expected schedule_callback to be flagged, got: {[h.matched_text for h in hallucinated]}"

    def test_cadquery_in_ai_ml_post_flagged_as_topic_mismatch(self):
        """Real library but off-topic — flagged with topic-mismatch wording."""
        content = (
            "Consider exploring CadQuery to see how asyncio is used "
            "in a more complex application."
        )
        result = validate_content(
            "Asyncio Deep Dive",
            content,
            topic="asyncio",
            tags=["ai-ml"], site_config=_SC)
        hallucinated = self._hallucinated_issues(result)
        cadquery_hits = [
            h for h in hallucinated if "cadquery" in h.matched_text.lower()
        ]
        assert cadquery_hits, (
            f"expected CadQuery topic mismatch, got: "
            f"{[h.matched_text for h in hallucinated]}"
        )
        # Topic mismatch path uses specific wording ("off-topic" /
        # "expected topics"); hallucinated-unknown path says "not found".
        # CadQuery is in the top-500 supplement so this must be the
        # mismatch branch.
        assert any(
            "off-topic" in h.description.lower()
            or "expected topics" in h.description.lower()
            for h in cadquery_hits
        ), f"expected topic-mismatch description, got: {[h.description for h in cadquery_hits]}"

    def test_bare_prose_capitalized_words_not_flagged(self):
        """Capitalized proper nouns in prose should not trip the detector."""
        content = (
            "London is a city in England. Matt teaches Python, JavaScript, "
            "and TypeScript to students. Tuesday is the best day for reviews. "
            "Apple sells computers. Netflix streams movies. "
            "The Ferrari team won the race in Monaco. "
        )
        result = validate_content(
            "Prose Test",
            content,
            topic="general",
            tags=["business"], site_config=_SC)
        hallucinated = self._hallucinated_issues(result)
        assert not hallucinated, (
            f"bare prose should not be flagged as hallucinated, got: "
            f"{[h.matched_text for h in hallucinated]}"
        )

    def test_backticked_common_content_words_not_flagged(self):
        """Common English/content nouns wrapped in backticks (`source`,
        `target`, `content`, `audience`) are NOT library references.

        The bare-module pattern (`` `[a-z]{3,}` ``) flagged `source` as a
        'hallucinated library/API reference', which the writer's citation
        placeholders (`[source]`) tripped — failing the programmatic gate
        0/100 and rejecting every post that used the word (2026-06-09
        false positive). These belong in the whitelist alongside the
        existing common-variable names (`data`, `result`, `value`, ...).
        """
        content = (
            "Always cite your `source` when you make a claim. "
            "Pick a `target` `audience` and tailor the `content` to it. "
            "List your `sources` at the end."
        )
        result = validate_content(
            "Citing Sources",
            content,
            topic="content strategy",
            tags=["business"], site_config=_SC)
        hallucinated = self._hallucinated_issues(result)
        assert not hallucinated, (
            f"common backticked content nouns should not be flagged, got: "
            f"{[h.matched_text for h in hallucinated]}"
        )

    def test_instance_variables_not_flagged(self):
        """Dotted names rooted at common vars (loop, app, db) must be ignored."""
        content = (
            "Set up `app.state.db = conn`. Later, `client.session.get(...)` "
            "fetches data. The `response.headers` dict has keys. "
            "Inside `loop.create_task(coro)` the task gets scheduled."
        )
        result = validate_content(
            "Common variable patterns",
            content,
            topic="asyncio",
            tags=["backend"], site_config=_SC)
        # None of those dotted expressions should fire hallucinated_reference
        # because the roots (app, client, response, loop) are whitelisted.
        hallucinated = self._hallucinated_issues(result)
        assert not hallucinated, (
            f"instance-variable dotted access should not be flagged, got: "
            f"{[h.matched_text for h in hallucinated]}"
        )

    def test_known_pypi_package_backtick_passes(self):
        """A plain ``fastapi`` / ``django`` reference should be fine."""
        content = (
            "We use `fastapi` with `uvicorn` behind the scenes. "
            "`django` works too. `pytest` runs the suite."
        )
        result = validate_content(
            "Web Stack",
            content,
            topic="web-dev",
            tags=["web-dev", "backend"], site_config=_SC)
        hallucinated = self._hallucinated_issues(result)
        assert not hallucinated, (
            f"top-500 PyPI packages should pass, got: "
            f"{[h.matched_text for h in hallucinated]}"
        )

    def test_ollama_model_names_not_flagged(self):
        """Common Ollama model names are a real source list — must pass."""
        content = (
            "We run `llama3` locally alongside `gemma3` and `qwen2.5`. "
            "For coding tasks, `qwen2.5-coder` outperforms `codellama`."
        )
        result = validate_content(
            "Local Models",
            content,
            topic="ollama",
            tags=["ai-ml"], site_config=_SC)
        hallucinated = self._hallucinated_issues(result)
        assert not hallucinated, (
            f"Ollama model names should pass, got: "
            f"{[h.matched_text for h in hallucinated]}"
        )

    def test_hallucinated_reference_stays_warning_not_promoted(self):
        """Many fake-library references stay WARNINGS and never hard-reject.

        Demoted 2026-06-09 (Glad-Labs/poindexter#692): the programmatic regex
        cannot tell a fabricated ``fakelib_one`` from a real post-cutoff product
        (``Mythos 5``) or an internal project file (``api_token_auth.py``) — so
        ``hallucinated_reference`` no longer promotes to critical
        (``content_validator_hallucinated_reference_warning_threshold`` defaults
        to ``0`` = never promote). Detection is INTACT — the warnings still fire
        (score penalty + rewrite signal + Grafana counter) — but the hard veto
        moves to the LLM critic + the qa.web_factcheck rescue (#661), which CAN
        distinguish a real new library from a fabricated one.
        """
        content = (
            "The post name-drops `fakelib_one(event)`, then suggests "
            "`fakelib_two.method(arg)`, then adds `fakelib_three.do(x)`, "
            "and also relies on `fakelib_four.process(buf)` for the "
            "final step of the process."
        )
        result = validate_content(
            "Fake References",
            content,
            topic="python",
            tags=["backend"], site_config=_SC)
        hallucinated = self._hallucinated_issues(result)
        # Still DETECTED — the demotion changes severity, not detection.
        assert len(hallucinated) >= 4, (
            f"expected 4+ hallucinated matches, got {len(hallucinated)}: "
            f"{[h.matched_text for h in hallucinated]}"
        )
        assert all(h.severity == "warning" for h in hallucinated), (
            f"hallucinated_reference must stay non-fatal warning, "
            f"got severities {[h.severity for h in hallucinated]}"
        )
        assert result.passed is True

    def test_tags_parameter_is_optional(self):
        """Calling validate_content without tags must still work."""
        content = "The `schedule_callback(event)` is not a real function."
        # Positional form — no regression in legacy callers.
        result = validate_content("Asyncio", content, "asyncio", site_config=_SC)
        hallucinated = self._hallucinated_issues(result)
        assert hallucinated, (
            "schedule_callback should still be flagged without tags"
        )

    def test_topic_coherence_uses_title_fallback_when_no_tags(self):
        """Without tags, the title/topic text should drive topic coherence."""
        content = "Consider exploring CadQuery alongside your workflow."
        # Title text hints ai-ml. No tags provided. CadQuery should still
        # be flagged as off-topic because the title/topic tokens ("ai-ml",
        # "asyncio") share no overlap with ["cad", "3d-modeling"].
        result = validate_content(
            "Ai-ml Asyncio Deep Dive",
            content,
            topic="asyncio", site_config=_SC)
        hallucinated = self._hallucinated_issues(result)
        assert any(
            "cadquery" in h.matched_text.lower() for h in hallucinated
        ), f"expected CadQuery flagged without tags, got: {[h.matched_text for h in hallucinated]}"

    def test_stdlib_and_pypi_lists_actually_loaded(self):
        """Guard against the data files going missing in deployment."""
        from poindexter.modules.content.content_validator import (
            _get_ollama_names,
            _get_pypi_names,
            _get_stdlib_names,
        )
        stdlib = _get_stdlib_names()
        pypi = _get_pypi_names()
        ollama = _get_ollama_names()
        # Sanity anchors: asyncio is stdlib, fastapi is top-500, llama3 is ollama.
        assert "asyncio" in stdlib
        assert "os" in stdlib
        assert "fastapi" in pypi
        assert "requests" in pypi
        assert "numpy" in pypi
        assert "llama3" in ollama or "llama" in ollama
        # Loose sanity — we expect 100+ stdlib and 400+ PyPI entries.
        assert len(stdlib) > 100, f"stdlib list unexpectedly small: {len(stdlib)}"
        assert len(pypi) > 400, f"pypi list unexpectedly small: {len(pypi)}"


# ---------------------------------------------------------------------------
# JSON envelope leak vs truncation — 2026-05-16 split (rule #10)
# ---------------------------------------------------------------------------
#
# Pins the contract that closed the ``pipeline_versions.id=1851`` failure
# mode. ``two_pass._revise_node`` was calling ``_ollama_chat_json`` (which
# forces ``format=json`` on Ollama). When the writer responded with
# ``{"content": "...the post body..."}`` and nothing un-wrapped it, the
# validator's truncation rule fired because the last line was ``}``.
# Same severity — still critical, post still rejected — but the operator
# now sees ``json_envelope_leak`` in ``qa_feedback`` and can fix the
# producer instead of chasing a token-budget red herring.


class TestJsonEnvelopeLeakDetection:
    """A lone ``}`` / ``]`` final line is a JSON-envelope leak, not a
    truncation. The validator splits the diagnostic so operators chase
    the right root cause."""

    _LONG_BODY = (
        "FastAPI is a modern Python web framework for building APIs. "
        "It uses Pydantic for validation and supports async natively. "
        "Type hints make endpoints self-documenting through OpenAPI. "
    ) * 4  # ~600 chars — well past the 200-char minimum for rule #10

    def test_lone_brace_terminator_flagged_as_envelope_leak(self):
        """Final line is just ``}`` → ``json_envelope_leak`` (NOT truncation)."""
        content = self._LONG_BODY + '"\n}'
        result = validate_content("FastAPI Intro", content, "FastAPI", site_config=_SC)
        cats = [i.category for i in result.issues]
        assert "json_envelope_leak" in cats
        assert "truncated_content" not in cats
        # Severity preserved
        leak = next(i for i in result.issues if i.category == "json_envelope_leak")
        assert leak.severity == "critical"
        # Description points at the producer, not at the LLM token budget
        assert "envelope" in leak.description.lower()
        assert "format=json" in leak.description.lower() or "writer" in leak.description.lower()

    def test_lone_bracket_terminator_flagged_as_envelope_leak(self):
        """``]`` final line — same shape but JSON array wrapper."""
        content = self._LONG_BODY + '"\n]'
        result = validate_content("FastAPI Intro", content, "FastAPI", site_config=_SC)
        cats = [i.category for i in result.issues]
        assert "json_envelope_leak" in cats

    def test_quoted_brace_terminator_flagged_as_envelope_leak(self):
        """``"}`` line — common when the writer dumped a quoted string
        immediately followed by the envelope close."""
        content = self._LONG_BODY + '\n"}'
        result = validate_content("FastAPI Intro", content, "FastAPI", site_config=_SC)
        cats = [i.category for i in result.issues]
        assert "json_envelope_leak" in cats

    def test_real_truncation_still_flagged_separately(self):
        """Mid-sentence cutoff (no trailing brace) — keep firing
        ``truncated_content``. The split must not weaken truncation
        detection."""
        # Ends mid-sentence with no terminator at all
        content = self._LONG_BODY + " The team began to investigate when"
        result = validate_content("FastAPI Intro", content, "FastAPI", site_config=_SC)
        cats = [i.category for i in result.issues]
        assert "truncated_content" in cats
        assert "json_envelope_leak" not in cats

    def test_clean_prose_passes_both_rules(self):
        """A complete sentence-terminated body fires neither rule —
        baseline."""
        content = self._LONG_BODY + " Conclusion: the framework wins."
        result = validate_content("FastAPI Intro", content, "FastAPI", site_config=_SC)
        cats = [i.category for i in result.issues]
        assert "truncated_content" not in cats
        assert "json_envelope_leak" not in cats


# ---------------------------------------------------------------------------
# Markdown-emphasis truncation false-positive — 2026-06-06
# ---------------------------------------------------------------------------
#
# Captured live: task b9aab2fe ("Eliminating Technical Debt…", quality 97)
# was hard-rejected with ``truncated_content`` because the body's final
# line was a complete sentence wrapped in italics —
# ``*Read more on AI Health and monitoring.*`` — and the truncation rule
# only accepted a final char in ``.!?"”)’``. The closing ``*`` is not in
# that set, so a finished sentence read as a token-limit cutoff and the
# restored programmatic hard-gate (qa.programmatic) vetoed the post. These
# "*Read more …*"/"**…**" emphasis-wrapped CTA/closer lines are a normal,
# legitimate way to end a post.
#
# The fix peels a trailing run of markdown emphasis/format markers
# (``* _ ``` ``) before the terminal-punctuation check. It must NOT mask a
# genuine cutoff: a sentence cut off *inside* emphasis (no terminal punct
# before the markers) still fires.


class TestMarkdownEmphasisTruncationFalsePositive:
    """A complete sentence wrapped in markdown emphasis is finished, not
    truncated. Peeling trailing ``* _ ``` `` before the terminal-punctuation
    check must not weaken genuine-truncation detection."""

    _BODY = (
        "Technical debt in AI-generated codebases compounds quietly. "
        "Each prompt adds plausible-looking code that nobody fully owns. "
        "The fix is a retrieval pipeline backed by a real schema, not flat files. "
    ) * 3  # ~600 chars, well past the 200-char minimum for rule #10

    def test_italic_closer_sentence_not_truncated(self):
        """``*Read more on AI Health and monitoring.*`` — the exact b9aab2fe
        ending — is a finished sentence, not a truncation."""
        content = self._BODY + "\n\n*Read more on AI Health and monitoring.*"
        result = validate_content(
            "Eliminating Technical Debt", content, "AI", site_config=_SC
        )
        cats = [i.category for i in result.issues]
        assert "truncated_content" not in cats

    def test_bold_closer_sentence_not_truncated(self):
        """``**…point.**`` — bold wrapper, same principle."""
        content = self._BODY + "\n\n**That is the entire point.**"
        result = validate_content(
            "Eliminating Technical Debt", content, "AI", site_config=_SC
        )
        cats = [i.category for i in result.issues]
        assert "truncated_content" not in cats

    def test_genuine_truncation_inside_emphasis_still_flagged(self):
        """Regression guard: a sentence cut off *inside* italics (no terminal
        punctuation before the marker) is still a real truncation."""
        content = self._BODY + "\n\n*the migration script will*"
        result = validate_content(
            "Eliminating Technical Debt", content, "AI", site_config=_SC
        )
        cats = [i.category for i in result.issues]
        assert "truncated_content" in cats


# ---------------------------------------------------------------------------
# Internal-file / path exemption from the hallucinated-library rule
# (Glad-Labs/poindexter#692, 2026-06-09)
# ---------------------------------------------------------------------------
#
# Captured live: prod task ba847e88 hard-rejected a post the LLM critic scored
# 92/100 because the backtick reference `api_token_auth.py` — an INTERNAL
# project file the post legitimately discussed — was extracted as a
# library-candidate (root ``api_token_auth``), found nowhere in stdlib /
# top-500 PyPI / Ollama lists, and flagged ``hallucinated_reference``. A
# dev_diary-style post about the codebase references several such ``*.py``
# files, so the per-category count promotion (prod threshold 5) escalated them
# to critical and vetoed the whole post.
#
# A backtick token that ends in a known source/config file extension
# (``api_token_auth.py``, ``Component.tsx``, ``config.json``) or is path-like
# (``services/foo.py``) is the author pointing at a file in the repo — never an
# external library to check against PyPI. The exemption is structural (suffix /
# separator), so it needs no repo I/O and works for any operator's tree.


class TestInternalFilePathExemption:
    """Internal project files / repo paths are NOT hallucinated libraries."""

    def test_looks_like_file_or_path_predicate(self):
        from poindexter.modules.content.content_validator import _looks_like_file_or_path

        # Files (known source / config extensions) and paths → True.
        assert _looks_like_file_or_path("api_token_auth.py")
        assert _looks_like_file_or_path("Component.tsx")
        assert _looks_like_file_or_path("worker_service.py")
        assert _looks_like_file_or_path("poindexter.config.json")
        assert _looks_like_file_or_path("services/foo.py")
        assert _looks_like_file_or_path("web\\public-site\\lib\\posts.ts")
        # Real library / attribute references → False (still validated).
        assert not _looks_like_file_or_path("asyncio.run")
        assert not _looks_like_file_or_path("np.array")
        assert not _looks_like_file_or_path("requests")
        assert not _looks_like_file_or_path("fakelib_one")
        assert not _looks_like_file_or_path("")

    def test_extract_candidates_skips_internal_py_file(self):
        from poindexter.modules.content.content_validator import _extract_library_candidates

        cands = _extract_library_candidates(
            "We split the auth layer into `api_token_auth.py` this week."
        )
        assert not any("api_token_auth" in raw for raw, _ in cands), (
            f"internal .py file must not be a library candidate, got: {cands}"
        )

    def test_internal_py_file_not_flagged_as_hallucinated(self):
        # The exact ba847e88 trigger.
        content = (
            "We split the auth layer out into `api_token_auth.py` this week. "
            "The module centralises token verification for every route."
        )
        result = validate_content(
            "Auth Refactor", content, "tech", tags=["tech"], site_config=_SC
        )
        hallucinated = [
            i for i in result.issues if i.category == "hallucinated_reference"
        ]
        assert not any("api_token_auth" in h.matched_text for h in hallucinated), (
            f"internal file flagged as hallucinated library: "
            f"{[h.matched_text for h in hallucinated]}"
        )

    def test_codebase_discussion_post_not_hard_rejected(self):
        """A dev_diary post about the codebase references many internal files.

        Before the fix each ``*.py`` backtick ref became a
        ``hallucinated_reference`` warning and the count threshold promoted them
        to critical (the ba847e88 failure mode). They must not produce ANY
        critical now.
        """
        content = (
            "This week we refactored the worker. We moved token logic into "
            "`api_token_auth.py`, split the dispatcher into `worker_service.py`, "
            "and pulled the gate into `auto_publish_gate.py`. The validator now "
            "lives in `content_validator.py`, the rail in `qa_programmatic.py`, "
            "and the runner in `template_runner.py`. The frontend hook moved to "
            "`usePosts.tsx` and config to `vercel.json`."
        )
        result = validate_content(
            "Refactor Diary", content, "tech", tags=["tech"], site_config=_SC
        )
        crit = [i for i in result.issues if i.severity == "critical"]
        assert not crit, (
            f"internal-file references must not hard-reject; got criticals: "
            f"{[(c.category, c.matched_text) for c in crit]}"
        )
        assert result.passed is True

    def test_real_fake_library_still_detected(self):
        """The exemption must NOT swallow genuine fabricated libraries: a
        non-file token (`fakelib_one`) is still detected (as a warning)."""
        content = "The post relies on `fakelib_one(event)` to schedule work."
        result = validate_content(
            "Fakes", content, "python", tags=["backend"], site_config=_SC
        )
        hallucinated = [
            i for i in result.issues if i.category == "hallucinated_reference"
        ]
        assert any("fakelib_one" in h.matched_text for h in hallucinated)


class TestInternalPipelineVocabExemption:
    """Poindexter-internal pipeline vocabulary (function / node / table names
    like ``generate_content``, ``qa_aggregate``, ``auto_publish_gate``) recurs
    in dev_diary posts ABOUT the pipeline. Unlike the ``.py`` file refs in
    ``TestInternalFilePathExemption`` these carry no extension, so the
    file-path predicate doesn't exempt them — they must be whitelisted so a
    post discussing the pipeline internals isn't flagged as citing fabricated
    libraries (self-heal-before-paging §7)."""

    def test_extract_candidates_skips_internal_pipeline_terms(self):
        from poindexter.modules.content.content_validator import _extract_library_candidates

        cands = _extract_library_candidates(
            "The graph runs `generate_content`, then `qa_aggregate` decides, "
            "and `auto_publish_gate` evaluates publish."
        )
        flagged = {raw for raw, _ in cands}
        assert "generate_content" not in flagged
        assert "qa_aggregate" not in flagged
        assert "auto_publish_gate" not in flagged

    def test_internal_pipeline_term_not_flagged_as_hallucinated(self):
        content = (
            "This week we reworked the graph. `generate_content` now hands off "
            "to `qa_aggregate`, which on a soft reject routes to `qa_rewrite` "
            "before `auto_publish_gate` runs. State rides `pipeline_versions`."
        )
        result = validate_content(
            "Pipeline Diary", content, "tech", tags=["tech"], site_config=_SC
        )
        hallucinated = [
            i for i in result.issues if i.category == "hallucinated_reference"
        ]
        flagged_text = " ".join(h.matched_text for h in hallucinated)
        for term in (
            "generate_content", "qa_aggregate", "qa_rewrite",
            "auto_publish_gate", "pipeline_versions",
        ):
            assert term not in flagged_text, (
                f"internal pipeline term flagged as hallucinated: {term} "
                f"(all: {[h.matched_text for h in hallucinated]})"
            )

    def test_unknown_backticked_lib_still_flagged(self):
        """Guard against over-whitelisting: a genuinely unknown backticked
        module is STILL a candidate (the fix must be a precise allowlist, not
        a blanket suppression of underscore/lowercase tokens)."""
        from poindexter.modules.content.content_validator import _extract_library_candidates

        cands = _extract_library_candidates("Install `zzfakelibxyz` to start.")
        assert any("zzfakelibxyz" in raw for raw, _ in cands)


# ---------------------------------------------------------------------------
# Demotion: unlinked_citation + hallucinated_reference are non-fatal warnings
# (Glad-Labs/poindexter#692, 2026-06-09)
# ---------------------------------------------------------------------------
#
# Captured live: prod tasks 5979b399 / 29921a2d / b0ee40b9 were hard-rejected
# at 0/100 by the programmatic rail when rhetorical / self-referential phrases
# ("According to our analysis", "As noted in the Indie Hackers blueprint",
# "Published in Glad Labs") tripped UNLINKED_CITATION_PATTERNS 7+ times and the
# count threshold promoted them to critical — despite high LLM-critic scores.
#
# Both categories are pattern-based heuristics that cannot distinguish a
# fabricated external reference from a rhetorical phrase, a real new product, or
# a legitimate news citation. They are demoted to non-promotable warnings; the
# hard veto for genuinely fabricated EXTERNAL refs moves to the LLM critic +
# qa.web_factcheck (#661). Fake people / stats / quotes / company claims stay
# hard-critical (emitted at critical severity directly, unaffected here).


class TestUnlinkedCitationDemotion:
    """Rhetorical / self-referential citation phrases never hard-reject."""

    def test_rhetorical_citations_stay_warning_and_pass(self):
        content = (
            "According to our analysis, the trend is clear. As noted in the "
            "Indie Hackers blueprint, distribution beats product. According to "
            "our data, retention rose. As highlighted in the Founder Playbook, "
            "focus wins. According to our research, churn fell. As reported in "
            "the Growth Memo, loops compound. According to our findings, the "
            "model holds. As shown in the Weekly Review, momentum matters."
        )
        result = validate_content(
            "Growth Notes", content, "business", site_config=_SC
        )
        unlinked = [
            i for i in result.issues if i.category == "unlinked_citation"
        ]
        # Detection intact — the heuristic still matches the rhetorical prose.
        assert len(unlinked) >= 3, (
            f"expected the citation patterns to still fire, got {len(unlinked)}"
        )
        # But never promoted to critical, and nothing else hard-fails.
        assert all(i.severity == "warning" for i in unlinked)
        assert not [i for i in result.issues if i.severity == "critical"]
        assert result.passed is True

    def test_published_in_company_name_does_not_hard_reject(self):
        content = (
            "Published in Glad Labs, this note recaps the week. " * 8
        )
        result = validate_content(
            "Weekly Recap", content, "business", site_config=_SC
        )
        assert not [i for i in result.issues if i.severity == "critical"]
        assert result.passed is True


class TestPostCutoffProductArticle:
    """Forward guard for the upcoming Anthropic-models article (Claude Fable 5
    / Mythos 5 / Opus 4.8 / "Project Glasswing", announced 2026-06-09). Brand-
    new proper nouns trip the hallucinated-library rule and the announcement
    citations trip the unlinked-citation rule — none are fabrications, so the
    programmatic gate must not hard-reject."""

    def test_new_model_announcement_not_hard_rejected(self):
        # Enough proper-noun library refs (>4) AND news citations (>6) to trip
        # BOTH count thresholds in the test env (global=3, unlinked=6) — i.e.
        # this content hard-rejected before the 2026-06-09 demotion.
        content = (
            "Anthropic announced Claude Fable 5 and Mythos 5 today, alongside "
            "Opus 4.8. According to the Anthropic announcement, Project "
            "Glasswing powers the new reasoning core. Developers can call the "
            "Fable API and explore the Mythos SDK. The Glasswing framework "
            "underpins all three, and the Fable library ships with a Mythos "
            "package for tool use. As reported in the Anthropic blog, latency "
            "dropped. According to the release notes, the models ship this "
            "week. As noted in the changelog, pricing is unchanged. According "
            "to the technical report, context grew. As described in the model "
            "card, safety held. According to the pricing page, tiers are flat. "
            "As highlighted in the developer guide, migration is one line."
        )
        result = validate_content(
            "Anthropic Ships Fable 5",
            content,
            topic="ai-ml",
            tags=["ai-ml"],
            site_config=_SC,
        )
        crit = [i for i in result.issues if i.severity == "critical"]
        assert not crit, (
            f"post-cutoff proper nouns + news citations must not hard-reject; "
            f"got: {[(c.category, c.matched_text) for c in crit]}"
        )
        assert result.passed is True


class TestGenuineFabricationStillHardFails:
    """Regression guard: the demotion must NOT weaken real fabrication
    detection. Fake people / stats / quotes stay hard-critical."""

    def test_fake_person_still_hard_fails(self):
        content = "Sarah Johnson, CEO at Acme, said our tool was transformative."
        result = validate_content("AI Trends", content, "ai", site_config=_SC)
        assert any(
            i.category == "fake_person" and i.severity == "critical"
            for i in result.issues
        )
        assert result.passed is False

    def test_fabricated_study_still_hard_fails(self):
        content = (
            "A 2024 report by Gartner found a 50% reduction in costs after "
            "teams adopted the approach across the board."
        )
        result = validate_content("AI Adoption", content, "ai", site_config=_SC)
        assert any(i.severity == "critical" for i in result.issues)
        assert result.passed is False


# ---------------------------------------------------------------------------
# Reasoning / control-token leak detection (#1283)
# ---------------------------------------------------------------------------


class TestReasoningTokenLeak:
    """#1283 — defence-in-depth rule for leaked reasoning/control tokens.

    The generation-boundary stripper (thinking_models.strip_reasoning_artifacts)
    already removes these before persistence; this validator rule catches the
    cases where the stripper is bypassed (e.g. a JSON-mode helper path).
    """

    def test_catches_glm_channel_header_in_body(self):
        """<|channel>thought leak (GLM-4 / Harmony format) → critical finding."""
        content = (
            "<|channel>thought\n"
            "<channel|>The release of local LLMs has changed how developers "
            "think about inference costs. Running models on-device eliminates "
            "the per-token billing that cloud APIs impose."
        )
        result = validate_content("LLM Inference", content, "ai-ml", site_config=_SC)
        assert not result.passed
        token_issues = [i for i in result.issues if i.category == "reasoning_token_leak"]
        assert token_issues, "expected at least one reasoning_token_leak issue"
        assert all(i.severity == "critical" for i in token_issues)

    def test_catches_chatml_im_start_in_body(self):
        """<|im_start|> marker (ChatML / Qwen / Mistral) → critical finding."""
        content = (
            "<|im_start|>assistant\n"
            "Modern quantization techniques allow 70B models to run on "
            "consumer hardware with modest VRAM budgets."
        )
        result = validate_content("Quantization", content, "hardware", site_config=_SC)
        token_issues = [i for i in result.issues if i.category == "reasoning_token_leak"]
        assert token_issues, "expected at least one reasoning_token_leak issue"
        assert all(i.severity == "critical" for i in token_issues)

    def test_catches_think_block_in_body(self):
        """<think>…</think> tags (DeepSeek / QwQ) → critical finding."""
        content = (
            "<think>I need to explain how transformers work clearly.</think>\n"
            "Transformer architectures replaced RNNs for sequence modelling "
            "tasks thanks to their parallelisable attention mechanism."
        )
        result = validate_content("Transformers", content, "ai-ml", site_config=_SC)
        token_issues = [i for i in result.issues if i.category == "reasoning_token_leak"]
        assert token_issues, "expected at least one reasoning_token_leak issue"

    def test_catches_im_end_token(self):
        """<|im_end|> marker → critical finding."""
        content = (
            "The model outputs tokens until it emits the stop sequence.\n"
            "<|im_end|>\n"
            "Local inference gives full control over generation parameters."
        )
        result = validate_content("Inference", content, "ai-ml", site_config=_SC)
        token_issues = [i for i in result.issues if i.category == "reasoning_token_leak"]
        assert token_issues, "expected at least one reasoning_token_leak issue"

    def test_no_false_positive_inside_triple_backtick_fence(self):
        """Token inside a triple-backtick code fence must NOT fire."""
        content = (
            "Here is an example of the ChatML format used by Qwen:\n\n"
            "```\n"
            "<|im_start|>system\n"
            "You are a helpful assistant.\n"
            "<|im_end|>\n"
            "```\n\n"
            "This format tells the model where each turn begins and ends."
        )
        result = validate_content("ChatML Format", content, "ai-ml", site_config=_SC)
        assert not any(
            i.category == "reasoning_token_leak" for i in result.issues
        ), "token inside triple-backtick fence should not fire"

    def test_no_false_positive_inside_inline_backtick(self):
        """Token inside inline backtick code must NOT fire."""
        content = (
            "The ``<|im_start|>`` token marks the beginning of a turn in "
            "the ChatML template. Some models also use `<think>` and "
            "`</think>` to delimit reasoning blocks."
        )
        result = validate_content("ChatML Tokens", content, "ai-ml", site_config=_SC)
        assert not any(
            i.category == "reasoning_token_leak" for i in result.issues
        ), "token inside inline backtick should not fire"

    def test_no_false_positive_on_clean_content(self):
        """Normal prose with no control tokens must NOT fire."""
        content = (
            "Running large language models locally has become practical thanks "
            "to advances in quantization and hardware acceleration. "
            "A 30B-parameter model can now fit in 16 GB of VRAM with 4-bit "
            "quantization, delivering quality close to cloud-hosted alternatives."
        )
        result = validate_content("Local LLMs", content, "ai-ml", site_config=_SC)
        assert not any(i.category == "reasoning_token_leak" for i in result.issues)

    def test_reasoning_token_leak_is_critical_not_warning(self):
        """Severity must be 'critical' — this is a publishing-blocker."""
        content = "<|im_start|>user\nExplain gradient descent simply.\n<|im_end|>"
        result = validate_content("ML Basics", content, "ai-ml", site_config=_SC)
        token_issues = [i for i in result.issues if i.category == "reasoning_token_leak"]
        assert token_issues, "expected at least one reasoning_token_leak issue"
        assert all(i.severity == "critical" for i in token_issues)

    def test_mid_body_token_detected_not_just_final_line(self):
        """A control token mid-body (not just the last line) must be caught.

        The json_envelope_leak rule only inspects the final line; this rule
        must scan the entire body (#1283 motivation).
        """
        content = (
            "AI hardware has matured significantly in the last two years.\n"
            "<|channel>thought\n"
            "<channel|>\n"
            "The jump from 8 GB to 24 GB consumer GPUs opened up 13B-class "
            "models for local inference without expensive cloud subscriptions."
        )
        result = validate_content("GPU Hardware", content, "hardware", site_config=_SC)
        token_issues = [i for i in result.issues if i.category == "reasoning_token_leak"]
        assert token_issues, "mid-body control token must be detected"


class TestDetectPromptLeak:
    """Unit tests for the shared prompt-leak detector."""

    def test_returns_marker_for_reviser_echo(self):
        from poindexter.modules.content.content_validator import detect_prompt_leak
        hits = detect_prompt_leak(
            "Please revise a draft article based on the listed fixes."
        )
        assert "revise a draft article based on" in hits

    def test_returns_marker_for_writer_instruction(self):
        from poindexter.modules.content.content_validator import detect_prompt_leak
        hits = detect_prompt_leak(
            "Grounding: use only provided snippets and never invent facts."
        )
        assert "use only provided snippets" in hits

    def test_case_insensitive(self):
        from poindexter.modules.content.content_validator import detect_prompt_leak
        assert detect_prompt_leak("LEAD WITH STAKES, then explain.")

    def test_clean_prose_returns_empty(self):
        from poindexter.modules.content.content_validator import detect_prompt_leak
        assert detect_prompt_leak(
            "Docker containers isolate application dependencies."
        ) == []

    def test_empty_returns_empty(self):
        from poindexter.modules.content.content_validator import detect_prompt_leak
        assert detect_prompt_leak("") == []


class TestPromptLeakRule:
    """validate_content flags writer/reviser prompt scaffolding leaked into the
    body as a CRITICAL prompt_leak issue (2026-06-29 canonical incident: the
    operator console previews the raw draft, so leaked instructions/persona/
    outline reach the approval queue). Sibling to json_envelope_leak — same
    "producer emitted non-prose" failure class."""

    def test_reviser_prompt_echo_is_critical(self):
        # Shape of task ba4d627a: the qa.rewrite reviser echoed its prompt.
        content = (
            "Revise a draft article based on specific fixes.\n"
            '"Knowledge Distillation of Black-Box LLMs (2024) Guide."\n'
            "Return complete Markdown body only.\n\n"
            "Knowledge distillation transfers a large teacher model's behavior "
            "into a smaller student model to cut latency and cost."
        )
        result = validate_content("KD Guide", content, "AI", site_config=_SC)
        leak = [i for i in result.issues if i.category == "prompt_leak"]
        assert leak, "expected a prompt_leak issue"
        assert all(i.severity == "critical" for i in leak)
        assert result.passed is False

    def test_writer_persona_and_instruction_leak_is_critical(self):
        # Shape of task 06715fb0: the canonical writer leaked persona + bullets.
        content = (
            "Avoiding Common Pitfalls in AI Video Workflows.\n"
            "Technical | Professional.\n"
            "    *   Grounding: Use only provided snippets and web sources.\n"
            "    *   Verify links; no placeholders like [INTERNAL SNIPPET].\n\n"
            "AI video generation has moved past surrealist fever dreams into "
            "genuinely cinematic output."
        )
        result = validate_content("AI Video", content, "AI", site_config=_SC)
        assert any(i.category == "prompt_leak" for i in result.issues)
        assert result.passed is False

    def test_dev_diary_scaffolding_leak_detected(self):
        # Shape of task 07217583: narrate_bundle persona/outline scaffolding.
        content = (
            "Lead with stakes/surprising thing/broken thing.\n"
            "Thread bundle facts through the narrative.\n"
            "Close with reflection.\n\n"
            "We shipped a real fix to the pipeline today."
        )
        result = validate_content("Dev Diary", content, "AI", site_config=_SC)
        assert any(i.category == "prompt_leak" for i in result.issues)

    def test_clean_article_has_no_prompt_leak(self):
        content = (
            "Knowledge distillation is a machine learning technique where a "
            "smaller student model learns to reproduce the behavior of a larger "
            "teacher model. It reduces latency and hardware needs for local use."
        )
        result = validate_content("KD", content, "AI", site_config=_SC)
        assert not any(i.category == "prompt_leak" for i in result.issues)
        assert result.passed is True

    def test_prompt_text_inside_code_fence_not_flagged(self):
        # A prompt-engineering article may quote instructions in a code block;
        # the rule strips code spans first, so this is not a false positive.
        content = (
            "Here is the reviser prompt we ship:\n\n"
            "```\n"
            "Revise a draft article based on specific fixes.\n"
            "Return complete Markdown body only.\n"
            "```\n\n"
            "The model then emits the finished article, nothing else."
        )
        result = validate_content("Prompt Design", content, "AI", site_config=_SC)
        assert not any(i.category == "prompt_leak" for i in result.issues)


class TestParaphrasedInstructionEchoRule:
    """The exact-marker list misses PARAPHRASED instruction echo — the
    2026-07-01 regression (tasks e46b449c + 9921678f): gemma restated the
    expand-pass prompt in its own words ("Expand a draft from ~416 words ...
    to closer to 651 words"), so no `_PROMPT_LEAK_MARKERS` substring hit and
    the drafts sailed through qa.programmatic at 82-85. The paraphrase
    detector matches instruction SHAPES (regex) and requires >=2 distinct
    shapes before flagging, keeping single incidental matches in real prose
    below the bar."""

    def test_e46_paraphrased_expand_instructions_critical(self):
        # Verbatim opening of task e46b449c (2026-07-01).
        content = (
            'Expand a draft from ~416 words (actually the provided "Draft" is '
            "more like 250-300 words of content, though the prompt says it's "
            "about 416) to closer to 651 words.\n"
            "Genuine added substance, concrete details, worked examples, and "
            "reasoning grounded in existing content.\n"
            "Do NOT pad, repeat, restate points, or add filler. Preserve all "
            "facts, links, headings, and original voice. No preamble/notes. "
            "Markdown format.\n\n"
            "An **ellipsis** (plural: ellipses) is a punctuation mark "
            "consisting of three dots, used to indicate the omission of text "
            "or a pause in speech across both formal and casual writing."
        )
        result = validate_content("Ellipsis", content, "AI", site_config=_SC)
        leak = [i for i in result.issues if i.category == "prompt_leak"]
        assert leak, "expected paraphrased instruction echo to be flagged"
        assert all(i.severity == "critical" for i in leak)
        assert result.passed is False

    def test_9921_bullet_instruction_echo_critical(self):
        # Verbatim shape of task 9921678f: instruction bullets mid-body
        # (below a narration line the preamble-strip cannot cross).
        content = (
            "Expand a draft (the *actual* content is found in the "
            '"Background Context") to approximately 1954 words.\n'
            "System alerts regarding `operator_paged [warning]` errors.\n\n"
            "    *   Preserve existing facts, links, headings, and voice.\n"
            "    *   NO padding, repeating, or filler.\n"
            "    *   No preamble/notes in the output.\n"
            "    *   End on a complete sentence.\n\n"
            "When a monitoring surface goes quiet, the silence itself is the "
            "signal, and the diagnosis usually comes down to a handful of "
            "failure classes worth walking through in detail."
        )
        result = validate_content("Alert Triage", content, "AI", site_config=_SC)
        assert any(
            i.category == "prompt_leak" and i.severity == "critical"
            for i in result.issues
        )
        assert result.passed is False

    def test_single_shape_in_real_prose_not_flagged(self):
        # ONE incidental shape match must stay below the >=2 bar — articles
        # on AI-writing topics can legitimately use one of these phrases.
        content = (
            "A common workflow is to ask the model to expand a draft into a "
            "full post overnight. The trick is judging the output: length is "
            "cheap, substance is not, and a reviewer who only counts words "
            "will approve padding that says nothing new about the topic."
        )
        result = validate_content("AI Writing", content, "AI", site_config=_SC)
        assert not any(i.category == "prompt_leak" for i in result.issues)

    def test_two_shapes_inside_code_fence_not_flagged(self):
        # Quoting the expansion prompt in a fenced block is legitimate
        # prompt-engineering content; code spans are stripped first.
        content = (
            "Our expansion prompt looks like this:\n\n"
            "```\n"
            "Expand a draft from ~400 words to closer to 900 words.\n"
            "Do NOT pad, repeat, or add filler. No preamble.\n"
            "```\n\n"
            "In practice the model honors the word budget more reliably when "
            "the target appears in the first line of the instruction."
        )
        result = validate_content("Prompt Design", content, "AI", site_config=_SC)
        assert not any(i.category == "prompt_leak" for i in result.issues)

    def test_detector_reports_distinct_shape_names(self):
        from poindexter.modules.content.content_validator import (
            detect_prompt_echo_paraphrase,
        )
        hits = detect_prompt_echo_paraphrase(
            "Expand a draft to closer to 651 words. Do NOT pad. No preamble."
        )
        assert len(hits) >= 2
        assert len(hits) == len(set(hits))  # names, deduped

    def test_expand_shape_tolerates_adjectives(self):
        # Task ecaf0c01 variant: adjective between article and "draft".
        from poindexter.modules.content.content_validator import (
            detect_prompt_echo_paraphrase,
        )
        hits = detect_prompt_echo_paraphrase(
            "Expand a 323-word draft to approximately 1057 words."
        )
        assert "expand-draft" in hits
        assert "word-target" in hits


# Verbatim-trimmed opening of task e46b449c (2026-07-01): a pure planning
# dump — outline bullets inventorying topic/sources/facts, then the article
# fused mid-line onto the last bullet — with ZERO instruction-echo lines.
# detect_prompt_leak (exact markers), detect_prompt_echo_paraphrase (0
# shapes), and the >=2-tell leaked_planning_scaffold rule (1 tell) all
# stayed silent on it, so it reached awaiting_approval at quality 85.
_E46_PLANNING_DUMP = """*   Topic: Ellipses and triple-dot punctuation marks.
    *   Source Material provided:
        *   Unicode categories ("Other Punctuation").
        *   Wikipedia (Ellipsis).
        *   Compart (Unicode characters).
        *   Graphemica (Arabic triple dot).
        *   (Irrelevant source: "Un doppio sospetto" book description).

    *   Definition of an ellipsis.
    *   Unicode characters associated with triple dots/ellipses.
    *   Usage in writing (omissions, pauses, etc.).
    *   Etymology and terminology.

    *   Ensure inline links use `[Tool Name](url)`.
    *   Attribute facts clearly (e.g., "According to...").
    *   Discard irrelevant data (the crime novel).An **ellipsis** (plural: ellipses) is a punctuation mark consisting of three dots used primarily to indicate the omission of words, phrases, or paragraphs from a quoted passage.

### Etymology and Terminology
The term originates from the Ancient Greek word *elleipsis*, which literally means "leave out."
"""


class TestDetectPlanningDumpPreamble:
    """Unit tests for the structural planning-dump detector.

    Unlike the vocabulary-keyed scaffold/echo rules, this detector is
    STRUCTURAL: a finished article never OPENS with a wall of outline
    bullets, so bullet dominance of the pre-heading opening plus >=2
    planning-vocabulary families is the signature. Closes the residual gap
    from tasks e46b449c / 9921678f / ecaf0c01 (2026-06-30..07-01): a
    planning/thinking dump WITHOUT instruction lines passed every rail.
    """

    def test_e46_planning_dump_detected(self):
        from poindexter.modules.content.content_validator import detect_planning_dump_preamble
        evidence = detect_planning_dump_preamble(_E46_PLANNING_DUMP)
        assert evidence, "e46b449c-shape planning dump must be detected"
        assert any(e.startswith("opening_bullets:") for e in evidence)
        assert sum(1 for e in evidence if e.startswith("vocab:")) >= 2

    def test_ecaf_style_section_plan_outline_detected(self):
        # Shape of task ecaf0c01's outline block: section-by-section plan
        # labels + notes-to-self + word-count checklist, no expand/word-target
        # instruction lines at all.
        from poindexter.modules.content.content_validator import detect_planning_dump_preamble
        content = (
            "*   *Introduction:* Define hallucination using Wikipedia/IBM.\n"
            "    *   Connect to technical writing via the content problem.\n"
            "    *   Establish the stakes: precision is non-negotiable.\n"
            "*   *The Operational Bottleneck:* Discuss the current loop.\n"
            "    *   I should provide specific before-and-after quote "
            "examples to demonstrate the workflow.\n"
            "*   *Conclusion:* Summarize the path to enterprise-readiness.\n"
            "    *   Check word count (aiming for ~1057).\n"
            "    *   Ensure all links are preserved.\n\n"
            "# Addressing Hallucinations in Open-Source LLM Agents\n\n"
            "An AI hallucination occurs when a large language model generates "
            "fabricated information presented as fact.\n"
        )
        evidence = detect_planning_dump_preamble(content)
        assert evidence, "section-plan outline must be detected"

    def test_dump_below_leading_h1_detected(self):
        # A dump placed right below the generated H1 title is still a dump —
        # the detector skips one leading heading line before scanning.
        from poindexter.modules.content.content_validator import detect_planning_dump_preamble
        content = "# Decoding the Dots\n\n" + _E46_PLANNING_DUMP
        assert detect_planning_dump_preamble(content)

    def test_task_receipt_inventory_dump_detected(self):
        # Verbatim-trimmed opening of the e46b449c REGENERATION (2026-07-01,
        # post-#2036): gemma switched planning dialects — bulleted task-receipt
        # narration ("User wants...", "I have several provided sources") and
        # "irrelevant snippets" instead of "Topic:" labels — leaving only ONE
        # of the original vocabulary families matched, so the rule stayed
        # silent on a 13-bullet dump with the article fused onto the last
        # bullet. The task-receipt family + the snippet/material widening of
        # source-triage close that dialect.
        from poindexter.modules.content.content_validator import detect_planning_dump_preamble
        content = (
            '*   User wants a comprehensive explanation of an "ellipsis."\n'
            "    *   I have several provided sources: Wikipedia (Ellipsis and "
            "Full stop), GrammarBook.com, The Editor's Manual, and some "
            "irrelevant snippets (about a crime novel, description logic, "
            "Salton Sea, etc.).\n\n"
            "    *   Definition: A punctuation mark consisting of three dots (...).\n"
            '    *   Origin: Ancient Greek *élleipsis*, meaning "leave out" '
            "[Ellipsis - Wikipedia](https://en.wikipedia.org/wiki/Ellipsis).\n"
            "    *   Usage in Quotations: Used to omit words, phrases, lines, "
            "or paragraphs from a quoted passage.\n"
            "    *   Usage in Dialogue/Narrative: Indicates faltering speech, "
            "a pause, or an incomplete thought.\n"
            "    *   Formatting: May be separated by spaces (. . .) or not "
            "(...), depending on the style guide (e.g., AP, Chicago).\n"
            "    *   Distinction: Different from a full stop (period).\n\n"
            "    *   Introduction (Definition and Origin).\n"
            "    *   Primary Uses (Quotations vs. Dialogue/Narrative).\n"
            "    *   Formatting Styles.\n"
            "    *   Distinction from other marks.An **ellipsis** (plural: "
            "**ellipses**) is a punctuation mark consisting of three dots "
            "(...).\n\n"
            "### 1. Use in Quotations\n"
            "In formal writing, an ellipsis indicates omitted words.\n"
        )
        evidence = detect_planning_dump_preamble(content)
        assert evidence, "task-receipt inventory dump must be detected"
        assert sum(1 for e in evidence if e.startswith("vocab:")) >= 2

    def test_assignment_spec_dump_detected(self):
        # Verbatim-trimmed opening of a 2026-07-02 bare-prompt gemma-4-31B
        # capture (two runs, same dialect): a mangled-Harmony thought channel
        # whose planning block restates the ASSIGNMENT as bullet labels
        # ("Format:", "Length:", "Requirements:") plus concept notes ("Key
        # concept:"), with none of the section-plan / instruction-echo
        # vocabulary — only "Topic:" matched, ONE family, so the rule stayed
        # silent. The assignment-spec family + the key-concept label widening
        # close that dialect. (The <|channel>thought wrapper itself is
        # stripped upstream by strip_reasoning_artifacts; this is the
        # post-strip body the validator actually sees.)
        from poindexter.modules.content.content_validator import detect_planning_dump_preamble
        content = (
            "*   Topic: Why VRAM capacity > Raw Compute (TFLOPS/CUDA cores) "
            "for local LLMs.\n"
            "    *   Format: Blog post section.\n"
            "    *   Length: Approximately 400 words.\n"
            "    *   Requirements: Specific numbers, model examples.\n\n"
            "    *   Compute = Speed of processing (how fast tokens are "
            "generated).\n"
            "    *   VRAM = Storage space for the model's weights and KV "
            "cache (whether the model can even load/run).\n"
            "    *   Key concept: Memory bandwidth vs. Compute throughput. "
            "LLM inference is memory-bound.\n"
            "    *   ~400 words? Yes.\n"
            "    *   Specific numbers? (8B, 70B, 16GB, 40GB). Yes."
            '### The "Hard Wall": Why VRAM Capacity Trumps Raw Compute\n\n'
            "When shopping for a GPU to run Large Language Models (LLMs), "
            "it's easy to get distracted by raw compute.\n"
        )
        evidence = detect_planning_dump_preamble(content)
        assert evidence, "assignment-spec planning dump must be detected"
        assert "vocab:assignment-spec" in evidence
        assert sum(1 for e in evidence if e.startswith("vocab:")) >= 2

    def test_hardware_spec_list_not_flagged(self):
        # FP guard for the assignment-spec family: a hardware review can
        # legitimately OPEN with a spec-sheet bullet list whose labels
        # include "Length:" / "Format:". That matches assignment-spec — but
        # only that one family, so the >=2-family bar holds it silent.
        from poindexter.modules.content.content_validator import detect_planning_dump_preamble
        content = (
            "*   Length: 304 mm (blocks the bottom drive cage in most "
            "mid-towers).\n"
            "*   Format: Triple-slot, 2.9 kg — bring a support bracket.\n"
            "*   Memory: 24 GB GDDR6X on a 384-bit bus.\n"
            "*   TDP: 350 W stock, 400 W with the OC BIOS.\n"
            "*   Power connectors: 3x 8-pin.\n"
            "*   Ports: 3x DisplayPort 1.4a, 1x HDMI 2.1.\n\n"
            "## How it actually performs\n\n"
            "On paper the card looks unbeatable for the price.\n"
        )
        assert detect_planning_dump_preamble(content) == []

    def test_prose_about_irrelevant_snippets_not_flagged(self):
        # FP guard for the source-triage widening: an article ABOUT RAG can
        # discuss irrelevant snippets in prose — vocabulary never fires
        # without the bullet-dominated opening structure.
        from poindexter.modules.content.content_validator import detect_planning_dump_preamble
        content = (
            "Retrieval quality decides everything downstream. When the "
            "retriever returns irrelevant snippets, the writer grounds its "
            "draft in noise, and no amount of prompt engineering recovers "
            "the post. The user wants an article, not a lottery.\n\n"
            "## Filtering the corpus\n\n"
            "Start with a source_table allowlist.\n"
        )
        assert detect_planning_dump_preamble(content) == []

    def test_clean_prose_intro_returns_empty(self):
        from poindexter.modules.content.content_validator import detect_planning_dump_preamble
        content = (
            "Local model routing sounds simple until you meet the failure "
            "modes. Here is what actually breaks in production, and what we "
            "changed after each incident.\n\n"
            "## Cold-load timeouts\n\n"
            "The first symptom is a request that hangs for thirty seconds.\n"
        )
        assert detect_planning_dump_preamble(content) == []

    def test_bullet_list_after_heading_not_flagged(self):
        # An article that opens with a heading then a legitimate bullet list
        # has an empty pre-heading opening — never flagged.
        from poindexter.modules.content.content_validator import detect_planning_dump_preamble
        content = (
            "## What You Will Need\n\n"
            "*   A GPU with at least 12 GB of VRAM.\n"
            "*   Ollama 0.5 or newer.\n"
            "*   A Postgres instance for the task queue.\n"
            "*   Roughly 40 GB of free disk for model weights.\n"
            "*   Patience for the first cold load.\n"
            "*   A terminal you are comfortable in.\n"
            "*   An afternoon to burn.\n\n"
            "Start by pulling the base model.\n"
        )
        assert detect_planning_dump_preamble(content) == []

    def test_leading_bullets_without_planning_vocab_not_flagged(self):
        # Structure alone is not enough: a (rare) legitimate opening list
        # without planning vocabulary stays below the bar.
        from poindexter.modules.content.content_validator import detect_planning_dump_preamble
        content = (
            "*   Timeouts on cold model loads.\n"
            "*   VRAM fragmentation after repeated swaps.\n"
            "*   Silent fallbacks that mask misconfigured pins.\n"
            "*   Retry storms when the queue backs up.\n"
            "*   Checkpoint corruption on mid-run kills.\n"
            "*   Disk pressure from orphaned model blobs.\n\n"
            "## The common thread\n\n"
            "Every one of these traces back to treating the GPU as free.\n"
        )
        assert detect_planning_dump_preamble(content) == []

    def test_planning_vocab_in_prose_without_bullets_not_flagged(self):
        # Vocabulary alone is not enough either: an article ABOUT writing
        # can discuss word count and markdown format in prose.
        from poindexter.modules.content.content_validator import detect_planning_dump_preamble
        content = (
            "Our style guide bans filler. We track word count per section, "
            "require markdown format for every draft, and reject anything "
            "written in first person that is not a founder diary.\n\n"
            "## Why the rules exist\n\n"
            "Readers notice padding faster than writers do.\n"
        )
        assert detect_planning_dump_preamble(content) == []

    def test_short_bullet_opening_not_flagged(self):
        # Below the minimum-bullet floor (a TL;DR list) — never flagged,
        # even with planning-adjacent vocabulary nearby.
        from poindexter.modules.content.content_validator import detect_planning_dump_preamble
        content = (
            "*   Word count matters less than substance.\n"
            "*   Markdown format is table stakes.\n"
            "*   First person belongs in diaries.\n\n"
            "That is the short version. The long version follows.\n\n"
            "## The long version\n\n"
            "Substance is the only metric a reader feels.\n"
        )
        assert detect_planning_dump_preamble(content) == []

    def test_draft_meta_commentary_dump_detected(self):
        # The June 2026 pipeline_versions.title leak dialect (tasks 3a0330b3 /
        # 51bf6244 / 99bd5f15 / 856d9c6c, 2026-06-13..06-18) as a BODY
        # opening: the writer reviewing its own draft choices — self-review
        # label bullets ("SEO Value:", "Neutral Tone:") plus elided-subject
        # narration verbs ("Shifted from…", "Focuses on…"). Neither prior
        # family matches any of these lines; the two new families
        # (draft-meta-commentary + draft-meta-narration) co-occurring is what
        # crosses the >=2-family bar, per the assignment-spec precedent.
        from poindexter.modules.content.content_validator import detect_planning_dump_preamble
        content = (
            '*   SEO Value: They target high-intent keywords like "eliminating '
            'downtime," "architecting systems," and "zero-issue stability."\n'
            "*   Neutral Tone: They are helpful and instructional rather than "
            "provocative or opinionated.\n"
            "*   Clarity: They immediately signal that this is a technical "
            "solution piece rather than a diary entry.\n"
            '*   Shifted from a "Guide" format to "Case/Perspective/'
            'Architecture" formats.\n'
            "*   Focuses on specific metrics (TPS) rather than high-level "
            "conceptual changes.\n"
            '*   No Provocative Tone: These avoid the "X is Y" opinionated '
            "style.\n\n"
            "## Why Frame Time Matters More Than FPS\n\n"
            "Smooth gaming is about consistency, not peaks.\n"
        )
        evidence = detect_planning_dump_preamble(content)
        assert evidence, "draft meta-commentary dump must be detected"
        assert "vocab:draft-meta-commentary" in evidence
        assert "vocab:draft-meta-narration" in evidence

    def test_feature_comparison_bullets_not_flagged(self):
        # FP guard for the draft-meta-narration family: a legitimate
        # comparison list can open bullets with "Focuses on…" — that matches
        # narration alone, ONE family, and stays below the >=2-family bar.
        from poindexter.modules.content.content_validator import detect_planning_dump_preamble
        content = (
            "*   Focuses on raster performance over ray tracing.\n"
            "*   Ships with 16 GB of VRAM on a 256-bit bus.\n"
            "*   Draws 220 W under sustained load.\n"
            "*   Runs whisper-quiet below 60% fan speed.\n"
            "*   Undercuts the 5070 Ti by $120 at MSRP.\n"
            "*   Fits two-slot small-form-factor builds.\n\n"
            "## The verdict\n\n"
            "For pure raster value nothing else comes close this year.\n"
        )
        assert detect_planning_dump_preamble(content) == []

    def test_participial_prose_opening_not_flagged(self):
        # FP guard: a participial phrase can legitimately START a prose line
        # ("Focused on performance, the RTX 5090 …") — vocabulary never fires
        # without the bullet-dominated opening structure.
        from poindexter.modules.content.content_validator import detect_planning_dump_preamble
        content = (
            "Focused on performance, the RTX 5090 rewrites what a consumer "
            "card can do for local inference. Shifted from the compute-bound "
            "regime of earlier generations, today's bottleneck is memory "
            "bandwidth, and the 5090 attacks exactly that.\n\n"
            "## The numbers\n\n"
            "Tokens per second tell the story better than TFLOPS.\n"
        )
        assert detect_planning_dump_preamble(content) == []

    def test_empty_returns_empty(self):
        from poindexter.modules.content.content_validator import detect_planning_dump_preamble
        assert detect_planning_dump_preamble("") == []
        assert detect_planning_dump_preamble("   \n\n  ") == []


class TestPlanningDumpRule:
    """validate_content flags an opening planning/outline dump as a CRITICAL
    planning_dump issue. Residual-gap closer for the 2026-06-30..07-01
    incidents: prompt_leak needs instruction lines (exact or paraphrased)
    and leaked_planning_scaffold needs >=2 known tells — a pure outline dump
    (task e46b449c) had neither and reached awaiting_approval at 85."""

    def test_e46_planning_dump_body_critical(self):
        result = validate_content(
            "The Meta-Loop: Building Systems That Automate Your Content "
            "Automation",
            _E46_PLANNING_DUMP,
            "Automating Content Automation",
            site_config=_SC,
        )
        dump = [i for i in result.issues if i.category == "planning_dump"]
        assert dump, "expected a planning_dump issue"
        assert all(i.severity == "critical" for i in dump)
        assert result.passed is False

    def test_dump_inside_code_fence_not_flagged(self):
        # An article that QUOTES a planning dump in a fenced block (e.g. a
        # post about this very bug class) is legitimate; code spans are
        # stripped before scanning.
        content = (
            "We caught our writer emitting its plan instead of the article. "
            "The leaked scaffold looked like this:\n\n"
            "```\n" + _E46_PLANNING_DUMP + "```\n\n"
            "The fix was a structural detector on the opening bullet block, "
            "wired into the programmatic validator as a hard gate.\n"
        )
        result = validate_content("Catching Planning Dumps", content, "AI", site_config=_SC)
        assert not any(i.category == "planning_dump" for i in result.issues)

    def test_article_with_midbody_bullets_not_flagged(self):
        content = (
            "Quantization decides whether a 30B model fits your GPU at all. "
            "The trade-offs are not subtle, and picking wrong costs you "
            "either quality or VRAM you do not have.\n\n"
            "## The formats that matter\n\n"
            "*   GGUF for llama.cpp and Ollama deployments.\n"
            "*   AWQ when you want activation-aware accuracy.\n"
            "*   GPTQ for the widest tooling support.\n"
            "*   QAT checkpoints when the vendor ships them.\n"
            "*   FP8 on hardware new enough to run it natively.\n"
            "*   INT4 when VRAM is the only constraint you have.\n\n"
            "Every format above trades precision for memory differently.\n"
        )
        result = validate_content("Quantization Guide", content, "hardware", site_config=_SC)
        assert not any(i.category == "planning_dump" for i in result.issues)


class TestTruncatedAtHeading:
    """A draft ending at a bare section heading is an early-stop truncation
    shape the generic truncated_content rule used to exempt (headings lack
    terminal punctuation). 2026-07-06 gemma thinking-channel investigation."""

    _BODY = (
        "Running a 27B model at Q4 on a 24GB card works, but it is not fast. "
        "The honest tradeoff is matching the tool to how often you actually use "
        "it, and how long you are willing to wait for a response.\n\n"
        "## The VRAM Math\n\n"
        "A 27B model at FP16 needs roughly 54GB just for the weights, which is "
        "impossible on a consumer card. Quantizing to Q4 cuts that to about "
        "13.5GB and leaves a few GB of headroom for the KV cache.\n\n"
        "## Local Inference vs"
    )

    def test_flags_draft_ending_at_bare_heading(self):
        result = validate_content(
            "Local 27B Inference", self._BODY, "hardware", site_config=_SC)
        assert any(i.category == "truncated_at_heading" for i in result.issues)
        # It is a distinct diagnostic, not the generic mid-sentence category.
        assert not any(i.category == "truncated_content" for i in result.issues)
        assert result.critical_count >= 1

    def test_clean_ending_not_flagged(self):
        body = self._BODY.rsplit("\n\n## Local Inference vs", 1)[0]
        body += "\n\n## Verdict\n\nLocal wins when you value privacy and control."
        result = validate_content(
            "Local 27B Inference", body, "hardware", site_config=_SC)
        assert not any(i.category == "truncated_at_heading" for i in result.issues)

    def test_midbody_heading_not_flagged(self):
        # A heading in the MIDDLE of the body (with prose after it) is normal.
        body = (
            "Intro paragraph with enough words to clear the length gate for the "
            "truncation rule to even consider the tail of this article body.\n\n"
            "## A Real Section\n\n"
            "This section has a full paragraph of prose under its heading, so "
            "the article does not end at a bare heading and must not be flagged."
        )
        result = validate_content("Midbody", body, "hardware", site_config=_SC)
        assert not any(i.category == "truncated_at_heading" for i in result.issues)
