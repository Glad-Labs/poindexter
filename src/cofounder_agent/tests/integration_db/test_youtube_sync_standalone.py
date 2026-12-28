"""``sync-metadata`` reaches a video with no post, and rebuilds what was uploaded.

``_TARGETS_SQL`` inner-joined ``posts``, so every news Short (its distribution
row carries ``post_id`` NULL) was invisible to the re-sync: 25 live Shorts on
prod, 2026-12-27. These run the upload's real SELECT and composition and the
sync's real SELECT and composition over ONE set of rows, so the two cannot
disagree about a standalone video without failing here.
"""

import json
import uuid
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

pytestmark = [
    pytest.mark.integration_db,
    pytest.mark.asyncio(loop_scope="session"),
]

_STORY = "https://example.com/gpu-story"
_SCRIPT = "A GPU rack burned down last week. It is back on sale this week."


class _TxnPool:
    """A pool over the test's one rolled-back connection, with a YouTube adapter row."""

    def __init__(self, conn):
        self._conn = conn

    @asynccontextmanager
    async def _acquire(self):
        yield self._conn

    def acquire(self):
        return self._acquire()

    async def fetch(self, sql, *args):
        if "FROM publishing_adapters" in sql:
            return [{"name": "yt", "platform": "youtube", "handler_name": "youtube",
                     "config": {}, "metadata": {}}]
        return await self._conn.fetch(sql, *args)

    async def fetchrow(self, sql, *args):
        return await self._conn.fetchrow(sql, *args)

    async def fetchval(self, sql, *args):
        return await self._conn.fetchval(sql, *args)

    async def execute(self, sql, *args):
        return await self._conn.execute(sql, *args)


def _sc():
    from poindexter.services.site_config import SiteConfig

    return SiteConfig(initial_config={"site_url": "https://www.gladlabs.io"})


async def _standalone(conn, *, medium: str, metadata: dict, description: str) -> tuple[str, str]:
    """An approved, not yet uploaded video with no post. ``(task_id, asset_id)``."""
    from poindexter.services import media_approval_service as mas

    task_id = str(uuid.uuid4())
    await conn.execute(
        "INSERT INTO pipeline_tasks (task_id, topic) VALUES ($1, 'a story')", task_id,
    )
    await conn.execute(
        "INSERT INTO pipeline_versions (task_id, version, title, stage_data) "
        "VALUES ($1, 1, 'a story', $2::jsonb)",
        task_id, json.dumps({"task_metadata": {"short_summary_script": _SCRIPT}}),
    )
    asset_id = await conn.fetchval(
        """
        INSERT INTO media_assets (type, source, storage_provider, storage_path, task_id,
                                  title, description, metadata)
        VALUES ($1, 'pipeline', 'local', $2, $3, 'Nvidia servers destroyed in a fire', $4, $5::jsonb)
        RETURNING id::text
        """,
        medium, f"/tmp/{task_id}.mp4", task_id, description,
        json.dumps({"standalone": True, **metadata}),
    )
    await mas.record_pending_standalone(conn, task_id, medium)
    await mas.decide(conn, task_id, medium, approved=True, decided_by="operator:test")
    return task_id, asset_id


@pytest.fixture
def uploads(monkeypatch):
    """Capture the upload payload and stub everything an upload does besides compose."""
    from poindexter.services.jobs import media_distribute as md

    dispatch = AsyncMock(return_value={"success": True, "post_id": "NEWSvid0001", "url": "u"})
    monkeypatch.setattr("poindexter.services.integrations.registry.dispatch", dispatch)
    monkeypatch.setattr("poindexter.services.integrations.handlers.load_all", lambda: None)
    monkeypatch.setattr(
        "poindexter.services.integrations.operator_notify.notify_operator", AsyncMock(),
    )
    monkeypatch.setattr(
        "poindexter.services.publishing_adapters_db.record_adapter_run", AsyncMock(),
    )
    monkeypatch.setattr(md, "next_upload_slot", AsyncMock(return_value=None))
    monkeypatch.setattr(md, "caption_after_upload", AsyncMock())
    monkeypatch.setattr(md, "playlists_after_upload", AsyncMock())
    monkeypatch.setattr(md, "chapters_for_upload", AsyncMock(return_value=""))
    return dispatch


@pytest.fixture
def updates(monkeypatch):
    """Capture every ``videos.update`` the sync would send."""
    sent: list[dict] = []

    class _Adapter:
        def __init__(self, **_kw):
            pass

        async def update_metadata(self, **kwargs):
            sent.append(kwargs)
            return SimpleNamespace(success=True, error=None, status="ok")

    monkeypatch.setattr("poindexter.services.publish_adapters.youtube.YouTubePublishAdapter", _Adapter)
    return sent


async def _upload(pool, dispatch, *, task_id: str, asset_id: str, medium: str) -> dict:
    """Upload through the real dispatch pass and record it. Returns the payload sent."""
    from poindexter.services.jobs import media_distribute as md

    rows = await pool.fetch(md._APPROVED_UNDISPATCHED_SQL, list(md._TYPE_TO_MEDIUM.values()), 500)
    row = dict(next(r for r in rows if r["task_id"] == task_id))
    results = await md._dispatch_asset(pool, _sc(), row, shorts=medium == "video_short")
    await md._persist_dispatch_result(
        pool, post_id=None, medium=medium, asset_id=asset_id, task_id=task_id,
        results=results, subject_id=task_id,
    )
    return dispatch.await_args.args[2]


@pytest.mark.parametrize("package", [
    {"title": "Smugglers sold 'burned' Nvidia servers", "description": "They were written off, then sold."},
    None,  # no package: both paths fall back to the narration
])
async def test_a_news_short_re_syncs_to_exactly_what_was_uploaded(test_txn, uploads, updates, package):
    from poindexter.services.youtube_metadata_sync import sync_youtube_metadata

    metadata = {"news_source_url": _STORY, "related_post_slug": "gpu-smuggling-abc123"}
    if package:
        metadata["youtube_package"] = package
    task_id, asset_id = await _standalone(
        test_txn, medium="video_short", metadata=metadata, description=f"Source: {_STORY}",
    )
    pool = _TxnPool(test_txn)
    sent = await _upload(pool, uploads, task_id=task_id, asset_id=asset_id, medium="video_short")
    assert f"Source: {_STORY}" in sent["description"]
    assert "More on this: https://www.gladlabs.io/posts/gpu-smuggling-abc123" in sent["description"]

    out = await sync_youtube_metadata(pool, _sc(), selector="NEWSvid0001", apply=True)

    assert [(o.video_id, o.post_id, o.applied) for o in out] == [("NEWSvid0001", None, True)]
    # Exactly these fields: a sync never sends privacy or publishAt.
    assert updates == [{
        "video_id": "NEWSvid0001", "title": sent["title"],
        "description": sent["description"], "tags": sent["tags"],
    }]


async def test_a_creative_long_video_re_syncs_to_exactly_what_was_uploaded(test_txn, uploads, updates):
    from poindexter.services.youtube_metadata_sync import sync_youtube_metadata

    task_id, asset_id = await _standalone(
        test_txn, medium="video", description="Two friends, one GPU.",
        metadata={"youtube_package": {"tags": ["vram", "local llm"]}},
    )
    pool = _TxnPool(test_txn)
    sent = await _upload(pool, uploads, task_id=task_id, asset_id=asset_id, medium="video")
    await sync_youtube_metadata(pool, _sc(), selector=task_id, apply=True)

    assert sent["tags"] == ["vram", "local llm"]
    assert "Source:" not in sent["description"] and "/posts/" not in sent["description"]
    assert [(u["title"], u["description"], u["tags"]) for u in updates] == [
        (sent["title"], sent["description"], sent["tags"]),
    ]


async def test_the_copy_comes_from_the_render_that_is_on_youtube(test_txn):
    """A re-rendered task holds two rows; the newer one was never uploaded."""
    from poindexter.services.youtube_metadata_sync import _TARGETS_SQL

    task_id, asset_id = await _standalone(
        test_txn, medium="video_short", metadata={"news_source_url": _STORY}, description="x",
    )
    await test_txn.execute(
        "UPDATE media_assets SET platform_video_ids = '{\"youtube\": \"OLDrender01\"}'::jsonb, "
        "created_at = NOW() - INTERVAL '1 day' WHERE id = $1::uuid", asset_id,
    )
    await test_txn.execute(
        "INSERT INTO media_assets (type, source, storage_provider, storage_path, task_id, title, metadata) "
        "VALUES ('video_short', 'pipeline', 'local', '/tmp/new.mp4', $1, 'newer render', '{}'::jsonb)",
        task_id,
    )
    await test_txn.execute(
        "INSERT INTO pipeline_distributions (task_id, target, medium, status, external_id) "
        "VALUES ($1, 'youtube', 'video_short', 'published', 'OLDrender01')", task_id,
    )
    rows = await test_txn.fetch(_TARGETS_SQL, "OLDrender01")
    assert [(r["title"], r["source_url"]) for r in rows] == [
        ("Nvidia servers destroyed in a fire", _STORY),
    ]


async def test_a_row_whose_post_is_gone_is_left_alone(test_txn):
    """No post and no copy of its own: composing it would blank a live video."""
    from poindexter.services.youtube_metadata_sync import _TARGETS_SQL

    task_id, _ = await _standalone(test_txn, medium="video", metadata={}, description="x")
    await test_txn.execute(
        "INSERT INTO pipeline_distributions (task_id, target, medium, status, external_id, post_id) "
        "VALUES ($1, 'youtube', 'video', 'published', 'GONEpost001', gen_random_uuid())", task_id,
    )
    assert await test_txn.fetch(_TARGETS_SQL, "GONEpost001") == []
