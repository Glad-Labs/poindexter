"""``extract_urls``: what counts as a citation in a finished article."""

from __future__ import annotations

import pytest

from poindexter.services.citation_verifier import append_sources_section, extract_urls


@pytest.mark.unit
class TestExtractUrls:
    def test_links_autolinks_and_bare_urls_are_citations(self):
        content = (
            "Read [the guide](https://a.example/guide), see <https://b.example/x>, "
            "or go to https://c.example/y."
        )
        assert extract_urls(content) == [
            "https://a.example/guide", "https://b.example/x", "https://c.example/y",
        ]

    def test_own_site_and_repeats_are_skipped(self):
        content = "[a](https://me.example/p) [b](https://x.example) [c](https://x.example)"
        assert extract_urls(content, site_url="https://me.example") == ["https://x.example"]

    @pytest.mark.parametrize("code", [
        "```bash\ncurl http://<server-ip>:8000/v1/models\n```",
        "~~~\ncurl https://api.example/v1\n~~~",
        "````md\n```\nhttps://nested.example\n```\n````",
        "Run `curl http://localhost:8000/health` first.",
        "Use ``https://t.example/`x` `` here.",
        "```\nhttps://never-closed.example",
    ])
    def test_a_url_in_code_is_not_a_citation(self, code):
        """A live post listed "http://<server-ip>" as a source, from its curl
        example (found 2026-12-24)."""
        content = f"Before [src](https://real.example).\n\n{code}"
        assert extract_urls(content) == ["https://real.example"]

    def test_prose_after_a_code_block_still_counts(self):
        content = "```\nhttps://code.example\n```\n\nThen [src](https://real.example)."
        assert extract_urls(content) == ["https://real.example"]

    def test_sources_section_lists_only_the_citation(self):
        content = "Per [docs](https://real.example).\n\n```\ncurl http://<server-ip>:8000\n```\n"
        out = append_sources_section(content, extract_urls(content))
        assert out.endswith("## Sources\n- <https://real.example>\n")
