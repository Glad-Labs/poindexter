"""news_short.* atoms: adapt graph state to services.news_shorts."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from poindexter.modules.content.atoms import (
    news_short_finalize,
    news_short_research,
    news_short_write_script,
)

STORY = {"pool_id": "p1", "source": "rss", "title": "Cards vanish", "url": "https://e.com/s",
         "summary": "", "score": 1.0}


def _state(**kw):
    return {"task_id": "t1", "database_service": SimpleNamespace(pool="POOL"),
            "site_config": "SC", "niche_slug": "starter-blog", **kw}


@pytest.mark.asyncio
async def test_research_puts_the_page_on_content_and_keeps_the_story():
    found = {"source_text": "page text", "related_post": {"slug": "s"}, "subject": "AI"}
    with patch("poindexter.services.news_shorts.research", AsyncMock(return_value=found)) as research:
        out = await news_short_research.run(_state(news_short=STORY))
    assert out["title"] == "Cards vanish"
    assert out["content"] == "page text"
    assert out["news_short"]["url"] == "https://e.com/s"
    assert out["news_short"]["related_post"] == {"slug": "s"}
    assert research.call_args.args[0] == "POOL"
    assert research.call_args.kwargs == {"niche": "starter-blog"}


@pytest.mark.asyncio
async def test_research_without_a_story_fails_loud():
    with pytest.raises(ValueError, match="no news_short story"):
        await news_short_research.run(_state(news_short={}))


@pytest.mark.asyncio
async def test_write_script_produces_the_short_script_and_no_long_one():
    story = {**STORY, "source_text": "page", "subject": "AI"}
    with patch("poindexter.services.news_shorts.write_script",
               AsyncMock(return_value=("the script", ""))) as write:
        out = await news_short_write_script.run(_state(news_short=story))
    assert out == {"short_summary_script": "the script", "podcast_script": ""}
    assert write.call_args.kwargs["subject"] == "AI"
    assert write.call_args.kwargs["source_text"] == "page"


@pytest.mark.asyncio
async def test_a_script_that_fails_its_checks_fails_the_task():
    story = {**STORY, "source_text": "page"}
    with patch("poindexter.services.news_shorts.write_script",
               AsyncMock(return_value=("", "rejected twice (numbers)"))):
        with pytest.raises(ValueError, match="rejected twice"):
            await news_short_write_script.run(_state(news_short=story))


@pytest.mark.asyncio
async def test_write_script_needs_research_first():
    with pytest.raises(ValueError, match="news_short.research first"):
        await news_short_write_script.run(_state(news_short=STORY))


@pytest.mark.asyncio
async def test_finalize_releases_the_short_and_drops_the_page_text():
    story = {**STORY, "source_text": "page", "related_post": {"slug": "s"}}
    with patch("poindexter.services.news_shorts.mark_standalone",
               AsyncMock(return_value=["a1"])) as mark:
        out = await news_short_finalize.run(_state(news_short=story, short_summary_script="sc"))
    assert out["news_short"]["released_asset_ids"] == ["a1"]
    assert "source_text" not in out["news_short"]
    assert mark.call_args.kwargs == {"related": {"slug": "s"}, "script": "sc"}


@pytest.mark.asyncio
async def test_finalize_fails_when_nothing_was_rendered():
    with patch("poindexter.services.news_shorts.mark_standalone", AsyncMock(return_value=[])):
        with pytest.raises(RuntimeError, match="no rendered video_short"):
            await news_short_finalize.run(_state(news_short=STORY))


# --- show format (services/news_short_format.py) ---------------------------


@pytest.mark.asyncio
async def test_a_story_in_a_show_format_leaves_with_its_shot_list():
    from poindexter.services.news_short_format import FormatResult

    story = {**STORY, "source_text": "page", "subject": "AI", "format": "number"}
    made = FormatResult(script="six lines", shot_list={"director_model": "format:m", "shots": []})
    with patch("poindexter.services.news_short_format.make", AsyncMock(return_value=made)) as make, \
         patch("poindexter.services.news_shorts.write_script", AsyncMock()) as write:
        out = await news_short_write_script.run(_state(news_short=story))
    assert out == {
        "short_summary_script": "six lines", "podcast_script": "",
        "short_shot_list": {"director_model": "format:m", "shots": []},
    }
    assert make.call_args.kwargs["niche_slug"] == "starter-blog"
    assert make.call_args.kwargs["task_id"] == "t1"
    assert make.call_args.kwargs["image_dir"].endswith("video")
    write.assert_not_called()


@pytest.mark.asyncio
async def test_a_story_the_format_cannot_take_is_written_the_plain_way_and_says_so():
    from poindexter.services.news_short_format import FormatResult

    story = {**STORY, "source_text": "page", "format": "number"}
    seen: list[dict] = []
    with patch("poindexter.services.news_short_format.make",
               AsyncMock(return_value=FormatResult(note="the story does not fit the format"))), \
         patch("poindexter.services.news_shorts.write_script", AsyncMock(return_value=("plain script", ""))), \
         patch("poindexter.utils.findings.emit_finding", lambda **kw: seen.append(kw)):
        out = await news_short_write_script.run(_state(news_short=story))
    assert out == {"short_summary_script": "plain script", "podcast_script": ""}
    assert [f["kind"] for f in seen] == ["news_short_format_unfilled"]
    assert "does not fit" in seen[0]["body"] and seen[0]["extra"]["template"] == "number"


@pytest.mark.asyncio
async def test_with_no_format_named_the_form_is_never_asked_for():
    story = {**STORY, "source_text": "page"}
    with patch("poindexter.services.news_short_format.make", AsyncMock()) as make, \
         patch("poindexter.services.news_shorts.write_script", AsyncMock(return_value=("plain", ""))):
        await news_short_write_script.run(_state(news_short=story))
    make.assert_not_called()


@pytest.mark.asyncio
async def test_the_director_and_reviewer_leave_a_formats_shot_list_alone():
    from poindexter.modules.content.stages.generate_video_shot_list import (
        GenerateVideoShotListStage,
    )
    from poindexter.modules.content.stages.review_video_shot_list import ReviewVideoShotListStage

    built = {"director_model": "format:anthropic/claude-x", "shots": [{"idx": 0}]}
    context = {"title": "t", "content": "page", "short_only": True, "short_shot_list": built,
               "short_summary_script": "six lines", "task_id": "t1"}
    planned = await GenerateVideoShotListStage().execute(dict(context), {})
    reviewed = await ReviewVideoShotListStage().execute(dict(context), {})
    for result in (planned, reviewed):
        assert result.ok and result.metrics == {"skipped": True, "format": True}
        assert not (result.context_updates or {}).get("short_shot_list")
