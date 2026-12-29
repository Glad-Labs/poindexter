"""Unit tests for ``services/text_utils.py``."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from poindexter.services.text_utils import (
    DEFAULT_TRUSTED_DOMAINS,
    normalize_text,
    scrub_fabricated_links,
)


class TestNormalizeText:
    def test_empty_returns_unchanged(self):
        assert normalize_text("") == ""
        assert normalize_text(None) is None  # type: ignore[arg-type]

    def test_replaces_smart_punctuation(self):
        raw = "\u201chello\u201d \u2019 \u2014 \u2013 \u2026"
        assert normalize_text(raw) == '"hello" \' -- - ...'

    def test_replaces_special_whitespace(self):
        assert normalize_text("a\u00a0b") == "a b"
        assert normalize_text("a\u2011b") == "a-b"

    def test_leaves_ascii_alone(self):
        assert normalize_text("plain ascii text") == "plain ascii text"


class TestScrubFabricatedLinks:
    def _site_cfg(self, **kwargs):
        defaults = {
            "trusted_source_domains": "",
            "site_domain": "",
        }
        defaults.update(kwargs)
        return SimpleNamespace(get=lambda k, d="": defaults.get(k, d))

    @pytest.mark.parametrize("body", [
        "Run it:\n\n```bash\ncurl http://localhost:11434/api/generate -d '{}'\n```\n\nDone.",
        "```python\nurl = 'http://localhost:8000/v1'  # [x](https://made-up.example/a)\n```",
        "Point it at `http://localhost:11434` first.",
    ])
    def test_a_url_in_code_is_kept(self, body):
        """Published once as ``curl  -d '{``: the command lost its address."""
        assert scrub_fabricated_links(body, site_config=self._site_cfg()) == body

    def test_a_url_outside_code_is_still_removed_beside_a_fence(self):
        body = "```\nhttp://localhost:1\n```\n\nSee https://made-up.example/a and [`x`](https://made-up.example/b)."
        out = scrub_fabricated_links(body, site_config=self._site_cfg())
        assert "http://localhost:1" in out and "made-up" not in out and "`x`" in out

    def test_keeps_trusted_markdown_link(self):
        body = "See [docs](https://github.com/python/cpython) for more."
        out = scrub_fabricated_links(body, site_config=self._site_cfg())
        assert "https://github.com/python/cpython" in out

    def test_removes_untrusted_markdown_link_keeps_text(self):
        body = "A [fake source](https://totally-made-up.example) claim."
        out = scrub_fabricated_links(body, site_config=self._site_cfg())
        assert "made-up.example" not in out
        assert "fake source" in out  # text preserved

    def test_strips_untrusted_bare_url(self):
        body = "Check https://totally-made-up.example here"
        out = scrub_fabricated_links(body, site_config=self._site_cfg())
        assert "made-up.example" not in out
        assert "here" in out

    def test_respects_csv_override(self):
        body = "See [x](https://niche-reference.example/a)"
        out = scrub_fabricated_links(body, site_config=self._site_cfg(trusted_source_domains="niche-reference.example"),)
        assert "niche-reference.example" in out  # now trusted

    def test_trusts_own_domain_plus_www_variant(self):
        body = "See [x](https://example.com/about) and [y](https://www.example.com/blog)"
        out = scrub_fabricated_links(body, site_config=self._site_cfg(site_domain="example.com"),)
        assert "example.com/about" in out
        assert "www.example.com/blog" in out

    def test_internal_posts_slug_allowlist_filters_fakes(self):
        body = "See [real](https://example.com/posts/real-slug) vs [fake](https://example.com/posts/made-up)."
        out = scrub_fabricated_links(body, known_slugs={"real-slug"}, site_config=self._site_cfg(site_domain="example.com"),)
        assert "posts/real-slug" in out
        assert "posts/made-up" not in out  # dropped; text "fake" preserved
        assert "fake" in out

    def test_no_slug_allowlist_accepts_internal_links(self):
        body = "See [x](https://example.com/posts/any-slug)."
        out = scrub_fabricated_links(
            body, site_config=self._site_cfg(site_domain="example.com")
        )  # known_slugs defaults to None
        assert "posts/any-slug" in out

    # --- orphaned-anchor repair (regression) -------------------------------
    # When the scrubbed link's anchor is an *appended Title-Case citation*
    # (not inline prose), dropping only the href strands the anchor mid-
    # sentence as broken English. These assert the whole construct is
    # removed and the sentence reads cleanly. Shapes match what local
    # writer models fabricate when inventing cross-links.

    def test_removes_appended_titlecase_citation_without_orphan(self):
        body = (
            "We've seen the trend elsewhere too "
            "[Local LLM Hardware Requirements](https://made-up.example/x). "
            "The hardware press is full of benchmarks."
        )
        out = scrub_fabricated_links(body, site_config=self._site_cfg())
        assert "made-up.example" not in out  # href dropped
        assert "Local LLM Hardware Requirements" not in out  # no orphan anchor
        assert "elsewhere too. The hardware press" in out  # sentence repaired

    def test_removes_ellipsis_truncated_title_without_orphan(self):
        body = (
            "the idea that more FLOPS equals faster LLMs "
            "[Optimizing Local...](https://made-up.example/y). It isn't."
        )
        out = scrub_fabricated_links(body, site_config=self._site_cfg())
        assert "made-up.example" not in out
        assert "Optimizing Local" not in out  # no orphan anchor
        assert "faster LLMs. It isn't." in out  # sentence repaired

    def test_removes_fabricated_internal_titlecase_without_orphan(self):
        # Own-domain /posts/<fake-slug> link whose slug fails the allowlist:
        # own_domain is trusted, so it survives _is_trusted but is dropped by
        # the slug check — must not orphan the Title-Case anchor either.
        body = (
            "We covered this before too "
            "[The Decode Phase Trap](https://example.com/posts/made-up-slug). "
            "Memory dominates."
        )
        out = scrub_fabricated_links(
            body,
            known_slugs={"real-slug"},
            site_config=self._site_cfg(site_domain="example.com"),
        )
        assert "posts/made-up-slug" not in out
        assert "The Decode Phase Trap" not in out  # no orphan anchor
        assert "this before too. Memory dominates." in out

    def test_keeps_titlecase_anchor_after_connector_to_avoid_dangling(self):
        # Guard: when a connector (preposition/article) precedes the link,
        # removing the whole phrase would dangle the connector ("...live in.").
        # Keep the anchor text instead — the safe, grammatical direction.
        body = "Details live in [The CUDA Programming Guide](https://made-up.example/z)."
        out = scrub_fabricated_links(body, site_config=self._site_cfg())
        assert "made-up.example" not in out  # href still dropped
        assert "live in The CUDA Programming Guide." in out  # anchor kept

    def test_a_link_from_the_research_stays_whatever_its_domain(self):
        # Task 71f9220f, 2026-12-28: this shipped as "An 8B model in 16-bit
        # needs. Not 4." although the page was in the writer's SOURCES.
        url = "https://ailocalcheck.com/guides/gguf-quantization-explained"
        body = f"An 8B model in 16-bit needs [over 16 GB, and the Q4_K_M version weighs 4.68 GB]({url}). Not 4."
        research = f"- [GGUF Quantization Explained]({url}): Q4_K_M is 4.68 GB."
        assert scrub_fabricated_links(body, site_config=self._site_cfg(), source_text=research) == body
        assert url not in scrub_fabricated_links(body, site_config=self._site_cfg(), source_text="- other")

    @pytest.mark.parametrize("cited", [
        "https://www.example-news.com/a/story/",
        "http://example-news.com/a/story",
        "https://Example-News.com/a/story#section",
    ])
    def test_the_same_page_spelled_differently_still_counts(self, cited):
        research = "- [Story](https://example-news.com/a/story): text"
        body = f"It [was reported]({cited}) today."
        assert scrub_fabricated_links(body, site_config=self._site_cfg(), source_text=research) == body

    def test_a_sourced_query_string_survives_html_escaping(self):
        research = "See https://example-news.com/a?x=1&amp;y=2."
        body = "It [was reported](https://example-news.com/a?x=1&y=2)."
        assert scrub_fabricated_links(body, site_config=self._site_cfg(), source_text=research) == body

    def test_another_page_on_a_researched_site_is_still_invented(self):
        research = "- [Story](https://example-news.com/a/story): text"
        out = scrub_fabricated_links(
            "It [was reported](https://example-news.com/a/other) and https://example-news.com/b too.",
            site_config=self._site_cfg(), source_text=research,
        )
        assert "example-news.com" not in out and "It was reported and" in out

    def test_a_bare_researched_url_stays(self):
        body = "Read it at https://example-news.com/a/story."
        assert scrub_fabricated_links(
            body, site_config=self._site_cfg(), source_text="https://example-news.com/a/story",
        ) == body

    def test_the_research_does_not_vouch_for_our_own_unknown_post(self):
        body = "As [we said](https://example.com/posts/made-up)."
        out = scrub_fabricated_links(
            body, known_slugs={"real"}, site_config=self._site_cfg(site_domain="example.com"),
            source_text="https://example.com/posts/made-up",
        )
        assert "/posts/made-up" not in out

    def test_default_trusted_domains_freezeset(self):
        # Sanity — the frozenset should include canonical references.
        assert "github.com" in DEFAULT_TRUSTED_DOMAINS
        assert "docs.python.org" in DEFAULT_TRUSTED_DOMAINS
