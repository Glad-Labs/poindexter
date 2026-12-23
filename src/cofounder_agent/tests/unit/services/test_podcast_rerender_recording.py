"""How ``PodcastService`` records a render when an episode may already be out.

The SQL is tested on real Postgres in
``tests/integration_db/test_podcast_rerender_sql.py``. This covers the order
of the three steps around it and what happens when one of them fails:
copy the delivered facts aside, record the new render, send it to review.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from poindexter.services import media_asset_recorder, podcast_rerender
from poindexter.services.podcast_service import EpisodeResult, PodcastService

POST = "00000000-0000-0000-0000-0000000000aa"


def _service(tmp_path, *, pool):
    sc = MagicMock()
    sc.get.side_effect = lambda key, default="": default
    sc._pool = pool
    return PodcastService(output_dir=tmp_path, site_config=sc), sc


def _result(tmp_path):
    return EpisodeResult(
        success=True, file_path=str(tmp_path / f"{POST}.mp3"),
        file_size_bytes=5_500_000, duration_seconds=410,
    )


async def _record(tmp_path, *, pool, snapshot, recorded, review=None):
    svc, sc = _service(tmp_path, pool=pool)
    order: list[str] = []

    async def _snapshot(db, post_id):
        order.append("snapshot")
        if isinstance(snapshot, Exception):
            raise snapshot
        return snapshot

    async def _recorder(**kwargs):
        order.append("record")
        return recorded

    async def _drop(db, post_id):
        order.append("drop")

    async def _review(db, post_id, *, file_path, site_config=None):
        order.append("review")
        if isinstance(review, Exception):
            raise review
        return "pending"

    review_mock = AsyncMock(side_effect=_review)
    with patch.object(podcast_rerender, "snapshot_delivered", _snapshot), \
         patch.object(podcast_rerender, "drop_snapshot", _drop), \
         patch.object(podcast_rerender, "send_to_review", review_mock), \
         patch.object(media_asset_recorder, "record_media_asset", _recorder):
        await svc._record_episode_asset(
            post_id=POST, result=_result(tmp_path), voice="af_heart", title="T",
        )
    return SimpleNamespace(order=order, review=review_mock, site_config=sc)


@pytest.mark.asyncio
async def test_the_delivered_facts_are_copied_before_the_render_is_recorded(tmp_path):
    pool = object()
    out = await _record(tmp_path, pool=pool, snapshot=True, recorded="asset-1")
    assert out.order == ["snapshot", "record", "review"]
    out.review.assert_awaited_once_with(
        pool, POST, file_path=str(tmp_path / f"{POST}.mp3"), site_config=out.site_config,
    )


@pytest.mark.asyncio
async def test_a_first_render_is_sent_to_review_too(tmp_path):
    out = await _record(tmp_path, pool=object(), snapshot=False, recorded="asset-1")
    assert out.order == ["snapshot", "record", "review"]


@pytest.mark.asyncio
async def test_if_the_copy_fails_the_render_is_not_recorded(tmp_path):
    # Recording it would overwrite the delivered facts with nothing kept:
    # the exact state poindexter#1090 was about.
    out = await _record(
        tmp_path, pool=object(), snapshot=RuntimeError("db gone"), recorded="asset-1",
    )
    assert out.order == ["snapshot"]


@pytest.mark.asyncio
async def test_a_render_that_was_not_recorded_takes_its_copy_back_out(tmp_path):
    out = await _record(tmp_path, pool=object(), snapshot=True, recorded=None)
    assert out.order == ["snapshot", "record", "drop"]


@pytest.mark.asyncio
async def test_nothing_recorded_and_nothing_copied_changes_nothing(tmp_path):
    out = await _record(tmp_path, pool=object(), snapshot=False, recorded=None)
    assert out.order == ["snapshot", "record"]


@pytest.mark.asyncio
async def test_a_review_failure_does_not_fail_the_render(tmp_path):
    out = await _record(
        tmp_path, pool=object(), snapshot=True, recorded="asset-1",
        review=RuntimeError("discord down"),
    )
    assert out.order == ["snapshot", "record", "review"]   # and no exception


@pytest.mark.asyncio
async def test_without_a_database_only_the_recorder_is_called(tmp_path):
    # The recorder no-ops on a missing pool; there is nothing to hold or review.
    out = await _record(tmp_path, pool=None, snapshot=True, recorded=None)
    assert out.order == ["record"]
