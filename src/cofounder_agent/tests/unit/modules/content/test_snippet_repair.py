"""Search snippet repair (2026-10-28): what counts as broken, what a fix must pass."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from poindexter.modules.content import snippet_repair as sr

CUT = ("Stop relying on benchmarks alone to choose your inference engine. Learn why "
       "llama.cpp excels at local flexibility while vLLM and SGLang are built for")


def test_a_long_description_without_closing_punctuation_is_cut():
    assert sr.description_is_cut(CUT)
    assert not sr.description_is_cut(CUT + " serving many users.")
    assert not sr.description_is_cut("Short and unpunctuated")


def test_the_dev_diary_placeholder_is_broken():
    assert sr.description_is_placeholder("_What we shipped on 2026-08-01_")
    assert not sr.description_is_placeholder("What we shipped and why it mattered.")


@pytest.mark.parametrize(("seo", "full", "cut"), [
    ("Llama.cpp vs vLLM vs SGLang: Choosing Between Local",
     "Llama.cpp vs vLLM vs SGLang: Choosing Between Local and Server Inference", True),
    ("Mechanical Keyboard Switches Explained: Linear vs Tactile",
     "Mechanical Keyboard Switches Explained: Linear vs Tactile vs Clicky for Programming", True),
    # Stops at a natural break: a whole title on its own.
    ("Why Your Favorite Indie Game Stopped Getting Updates",
     "Why Your Favorite Indie Game Stopped Getting Updates: The Live-Service Trap", False),
    ("Claude Is Not Your Architect. Stop", "Claude Is Not Your Architect. Stop.", False),
    ("Same Title", "Same Title", False),
    ("Different", "Not a prefix at all", False),
])
def test_seo_title_is_cut_only_mid_phrase(seo, full, cut):
    assert sr.seo_title_is_cut(seo, full) is cut


def test_a_leaked_batch_label_is_stripped():
    title = "Why Your Favorite Indie Game Stopped Getting Updates: The Live-Service Trap (2026-05-11 17:48 batch C #5)"
    assert sr.strip_batch_label(title).endswith("The Live-Service Trap")
    assert sr.diagnose({"title": title, "seo_title": "", "seo_description": "Fine."}) == ["title"]


@pytest.mark.parametrize(("text", "ok"), [
    ("Compare vLLM, SGLang and llama.cpp to pick the right engine for local or multi-user serving.", True),
    ("* The surprising diversity of revenue streams beyond typical SaaS subscriptions.", False),
    ("## Overview of the approach taken in this article and why it works.", False),
    (CUT, False),
    ("Too short.", False),
])
def test_a_replacement_description_must_be_complete_prose(text, ok):
    assert sr.usable_description(text) is ok


@pytest.mark.parametrize(("text", "ok"), [
    ("vLLM vs SGLang vs llama.cpp: Choosing the Right Engine", True),
    ("What You'll Learn", False),
    ("Short", False),
    ("A" * 61, False),
])
def test_a_replacement_title_must_be_a_real_title(text, ok):
    assert sr.usable_title(text) is ok


@pytest.mark.asyncio
async def test_plan_repair_changes_only_broken_fields_and_reports_weak_output():
    post = {"id": "p1", "slug": "s", "title": "Llama.cpp vs vLLM vs SGLang: Choosing Between Local and Server",
            "seo_title": "Llama.cpp vs vLLM vs SGLang: Choosing Between Local",
            "seo_description": CUT, "content": "body"}
    generated = {"seo_title": "What You'll Learn",
                 "seo_description": "Compare vLLM, SGLang and llama.cpp to pick the right engine for your setup."}
    with patch("poindexter.modules.content.atoms.seo_generate_all_metadata.run",
               AsyncMock(return_value=generated)):
        rep = await sr.plan_repair(post, site_config=MagicMock(), pool=None)
    assert set(rep.changes) == {"seo_description"}
    assert rep.changes["seo_description"][1].startswith("Compare vLLM")
    assert rep.unfixed and rep.unfixed[0].startswith("seo_title")


@pytest.mark.asyncio
async def test_a_post_with_nothing_broken_makes_no_llm_call():
    post = {"id": "p1", "slug": "s", "title": "Fine Title", "seo_title": "Fine Title",
            "seo_description": "A complete description.", "content": "body"}
    with patch("poindexter.modules.content.atoms.seo_generate_all_metadata.run", AsyncMock()) as run:
        rep = await sr.plan_repair(post, site_config=MagicMock(), pool=None)
    run.assert_not_awaited()
    assert rep.changes == {} and rep.unfixed == []


# --- posts.seo_title at publish, and the backfill (2026-10-30) ---------------
# publish_post_from_task stored the page title as posts.seo_title, so the
# search title the SEO atom fitted to 60 chars never reached a page.

LONG = "Solidigm Will Spend $45 Billion on a US Flash Memory Plant, and the Timing Is the Story"


def test_a_title_cut_mid_bracket_is_not_usable():
    assert not sr.usable_title("What Burnout Actually Feels Like (Not What Instagram Tells")
    assert sr.usable_title("What Burnout Actually Feels Like (Not on Instagram)")


def test_a_long_seo_title_is_broken():
    assert sr.seo_title_is_long(LONG)
    assert not sr.seo_title_is_long("Solidigm Plans $45 Billion US Flash Memory Plant")
    assert sr.diagnose({"title": LONG, "seo_title": LONG, "seo_description": "Fine."}) == ["seo_title"]


def test_the_generated_search_title_wins():
    assert sr.choose_seo_title(
        [("pipeline_versions", "Solidigm Plans $45 Billion US Flash Memory Plant")], title=LONG,
    ) == ("Solidigm Plans $45 Billion US Flash Memory Plant", "pipeline_versions")


@pytest.mark.parametrize("bad", [
    None, "",
    "What You'll Learn",                                   # section label
    "Solidigm Will Spend $45 Billion on a US Flash",       # the page title cut mid-phrase
    "Solidigm Will Spend $45 Billion on a US Flash Memory Plant, and the Timing",  # over 60
    "Beyond the Hustle (A Guide to Recognizing",           # unbalanced bracket
])
def test_an_unusable_candidate_is_skipped_for_the_next(bad):
    assert sr.choose_seo_title(
        [("pipeline_versions", bad), ("task_metadata", "Solidigm's $45 Billion US Flash Memory Plant")],
        title=LONG,
    ) == ("Solidigm's $45 Billion US Flash Memory Plant", "task_metadata")


def test_a_topic_echo_is_skipped():
    topic = "Expand coverage of the Insights category with a practical post"
    assert sr.choose_seo_title(
        [("pipeline_versions", topic)], title="How We Read Our Own Search Console Data",
        topic=topic,
    ) == ("How We Read Our Own Search Console Data", "title")


def test_a_short_title_that_is_also_the_topic_is_kept():
    assert sr.choose_seo_title(
        [("pipeline_versions", "Local LLM Decode Speed on an RTX 5090")],
        title="Local LLM Decode Speed on an RTX 5090", topic="Local LLM Decode Speed on an RTX 5090",
    )[1] == "pipeline_versions"


def test_with_no_candidate_the_title_is_cut_only_at_a_natural_break():
    title = "Why Your Favorite Indie Game Stopped Getting Updates: The Live-Service Trap"
    assert sr.choose_seo_title([], title=title) == (
        "Why Your Favorite Indie Game Stopped Getting Updates", "title_head")
    # No break that leaves a title: the whole title, never a mid-phrase cut.
    assert sr.choose_seo_title([], title=LONG) == (LONG, "title")


class _Pool:
    def __init__(self, rows):
        self.rows = rows
        self.args = None

    async def fetch(self, sql, *args):
        self.args = args
        return self.rows


@pytest.mark.asyncio
async def test_backfill_plan_lists_every_long_title_and_writes_nothing():
    rows = [
        {"id": "a" * 36, "slug": "solidigm", "status": "published", "title": LONG, "seo_title": LONG,
         "generated_seo_title": "Solidigm Plans $45 Billion US Flash Memory Plant", "topic": "Solidigm fab"},
        {"id": "b" * 36, "slug": "no-gen", "status": "published", "title": LONG, "seo_title": LONG,
         "generated_seo_title": None, "topic": ""},
    ]
    pool = _Pool(rows)
    fixes = await sr.plan_seo_title_backfill(pool)
    assert pool.args == (list(sr.BACKFILL_STATUSES), sr.TITLE_MAX)
    assert [(f.slug, f.changes, f.source) for f in fixes] == [
        ("solidigm", True, "generated"), ("no-gen", False, "title"),
    ]
    assert fixes[0].new == "Solidigm Plans $45 Billion US Flash Memory Plant"
    assert fixes[1].new == fixes[1].old == LONG
