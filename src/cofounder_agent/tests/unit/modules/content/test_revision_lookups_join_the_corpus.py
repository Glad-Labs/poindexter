"""What the revise loop looks up is part of the research the draft is judged on (writer_core)."""

from __future__ import annotations

import inspect

import pytest

from poindexter.modules.content import writer_core as wc
from poindexter.modules.content.atoms._citation_match import parse_corpus

_CORPUS = "CITATION GUIDANCE:\nCite inline.\n\n- [One](https://a.example/one): first"
_LOOKUP = {
    "need": "the benchmark",
    "research": "CITATION GUIDANCE:\nCite inline.\n\n- [Two](https://b.example/two): second\n- [One](https://a.example/one): first",
}


def test_new_sources_are_added_once_and_without_the_guidance():
    out = wc._with_revision_lookups(_CORPUS, [_LOOKUP, _LOOKUP])
    assert out == f"{_CORPUS}\n\nFOUND WHILE REVISING:\n- [Two](https://b.example/two): second"
    assert [s.url for s in parse_corpus(out)] == ["https://a.example/one", "https://b.example/two"]
    assert wc._with_revision_lookups(out, [_LOOKUP]) == out  # a re-run


@pytest.mark.parametrize("lookups", [None, [], "x", [None], [{"need": "n", "research": "[research stub for: n]"}]])
def test_nothing_found_leaves_the_corpus_alone(lookups):
    assert wc._with_revision_lookups(_CORPUS, lookups) == _CORPUS


def test_a_draft_with_no_other_research_still_gets_its_lookups():
    assert wc._with_revision_lookups("", [_LOOKUP]).startswith("FOUND WHILE REVISING:\n- [Two]")


def test_both_link_scrubs_are_given_the_research():
    from poindexter.modules.content.atoms import content_normalize_draft as nd

    for source in (inspect.getsource(wc), inspect.getsource(nd)):
        calls = source.split("scrub_fabricated_links(\n")[1:]
        assert calls and all("source_text=" in c.split("\n    )")[0][:300] for c in calls)
        # Without it the scrub doesn't know our own domain and deletes every
        # absolute link to our posts (2026-12-29: five of five in one draft).
        assert all("site_config=" in c.split("\n    )")[0][:300] for c in calls)


@pytest.mark.asyncio
async def test_normalize_draft_keeps_an_absolute_link_to_an_older_post():
    """The writer is handed our posts as absolute URLs, and older ones only as
    snippets, so neither the domain nor the 20-post prompt list may drop them."""
    from types import SimpleNamespace

    from poindexter.modules.content.atoms import content_normalize_draft as nd
    from poindexter.services.site_config import SiteConfig

    real = "See [our undervolting guide](https://www.example.com/posts/undervolting-1a2b) first."
    fake = "And [our other guide](https://www.example.com/posts/never-written) too."
    out = await nd.run({
        "content": f"{real}\n\n{fake}",
        "site_config": SiteConfig(initial_config={"site_domain": "example.com"}),
        "_content_generator": SimpleNamespace(
            _internal_links_cache=['- "New" -> https://www.example.com/posts/new-post'],
            _published_slugs={"new-post", "undervolting-1a2b"},
        ),
    })
    assert real in out["content"]
    assert "never-written" not in out["content"]
