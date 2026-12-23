"""integration_db: a re-render of a delivered podcast episode, on real Postgres.

Glad-Labs/poindexter#1090. Every step here is SQL: copying the delivered
facts aside, reopening the approval, what the feed lists and says meanwhile,
putting the row back on a reject, and dropping the copy on delivery. The real
statements and the real ``record_media_asset`` upsert run against the baseline
schema. Only the grading/notification call is stubbed, because it reaches
ffprobe and Discord.

Each test owns the post it inserts inside ``test_txn`` (rolled back at
teardown) and asserts only on that post.
"""

from __future__ import annotations

import json
import uuid

import pytest

from poindexter.routes.podcast_routes import _FEED_EPISODES_SQL
from poindexter.services import media_approval_service as approvals
from poindexter.services import media_asset_recorder, podcast_rerender
from poindexter.services.jobs.podcast_distribute import _STAMP_URL_SQL

pytestmark = [
    pytest.mark.integration_db,
    pytest.mark.asyncio(loop_scope="session"),
]

DELIVERED_URL = "https://cdn.example.test/podcast/v2/{post_id}.mp3"
OLD = {"file_size_bytes": 4_000_000, "duration_ms": 300_000}
NEW = {"file_size_bytes": 5_500_000, "duration_ms": 410_000}


class _TxnPool:
    """Lets the pool-taking recorder run on the rolled-back test_txn."""

    def __init__(self, conn):
        self._conn = conn

    def acquire(self):
        return self

    async def __aenter__(self):
        return self._conn

    async def __aexit__(self, *a):
        return False


@pytest.fixture(autouse=True)
def _no_grading(monkeypatch):
    """The eval runs ffprobe and pings Discord; record that it was asked."""
    calls = []

    async def fake(db, post_id, medium, file_path, site_config=None):
        calls.append((post_id, medium, file_path))

    monkeypatch.setattr(approvals, "_evaluate_and_notify", fake)
    return calls


async def _post(conn) -> str:
    return str(await conn.fetchval(
        """
        INSERT INTO posts (slug, title, status, media_to_generate, published_at)
        VALUES ($1, 'podcast rerender', 'published', ARRAY['podcast'], NOW())
        RETURNING id
        """,
        f"pod-rerender-{uuid.uuid4().hex[:12]}",
    ))


async def _episode(conn, post_id, *, status="approved", dispatched=True, with_url=True):
    """A podcast row plus its approval, in the given state."""
    url = DELIVERED_URL.format(post_id=post_id) if with_url else ""
    await conn.execute(
        """
        INSERT INTO media_assets
            (post_id, type, source, storage_provider, url, storage_path,
             file_size_bytes, duration_ms, mime_type, metadata)
        VALUES ($1::uuid, 'podcast', 'pipeline', $2, $3, $4, $5, $6, 'audio/mpeg',
                '{"voice": "af_heart"}'::jsonb)
        """,
        post_id, "cloudflare_r2" if with_url else "local", url,
        f"/data/podcast/{post_id}.mp3", OLD["file_size_bytes"], OLD["duration_ms"],
    )
    await conn.execute(
        """
        INSERT INTO media_approvals
            (post_id, medium, status, decided_at, decided_by,
             dispatched_at, dispatch_success, quality_score, quality_evaluated_at)
        VALUES ($1::uuid, 'podcast', $2,
                CASE WHEN $2 = 'pending' THEN NULL ELSE NOW() - INTERVAL '30 days' END,
                CASE WHEN $2 = 'pending' THEN NULL ELSE 'operator:test' END,
                CASE WHEN $3 THEN NOW() - INTERVAL '29 days' ELSE NULL END,
                CASE WHEN $3 THEN true ELSE NULL END,
                88, NOW() - INTERVAL '30 days')
        """,
        post_id, status, dispatched,
    )


async def _rerender(conn, post_id) -> str:
    """What PodcastService._record_episode_asset does around a new render."""
    await podcast_rerender.snapshot_delivered(conn, post_id)
    asset_id = await media_asset_recorder.record_media_asset(
        pool=_TxnPool(conn), post_id=post_id, asset_type="podcast",
        storage_path=f"/data/podcast/{post_id}.mp3", public_url="",
        mime_type="audio/mpeg", storage_provider="local", source="pipeline",
        provider_plugin="tts.test", metadata={"voice": "am_new"}, **NEW,
    )
    assert asset_id, "the real upsert recorded nothing"
    return await podcast_rerender.send_to_review(
        conn, post_id, file_path=f"/data/podcast/{post_id}.mp3",
    )


async def _asset(conn, post_id):
    row = await conn.fetchrow(
        "SELECT url, storage_provider, storage_path, file_size_bytes, duration_ms, metadata "
        "FROM media_assets WHERE post_id = $1::uuid AND type = 'podcast'", post_id,
    )
    data = dict(row)
    meta = data["metadata"]
    data["metadata"] = json.loads(meta) if isinstance(meta, str) else (meta or {})
    return data


async def _approval(conn, post_id):
    return dict(await conn.fetchrow(
        "SELECT status, decided_by, dispatched_at, dispatch_success, quality_score, "
        "quality_evaluated_at, reject_reason, notes "
        "FROM media_approvals WHERE post_id = $1::uuid AND medium = 'podcast'", post_id,
    ))


async def _feed_entry(conn, post_id):
    rows = [r for r in await conn.fetch(_FEED_EPISODES_SQL) if r["post_id"] == post_id]
    assert len(rows) <= 1
    return dict(rows[0]) if rows else None


# --------------------------------------------------------------------------
# A delivered episode is re-rendered
# --------------------------------------------------------------------------

async def test_rerender_of_a_delivered_episode_waits_for_review(test_txn, _no_grading):
    post_id = await _post(test_txn)
    await _episode(test_txn, post_id)

    assert await _rerender(test_txn, post_id) == "pending"

    asset = await _asset(test_txn, post_id)
    assert asset["url"] == ""                              # the new file is not delivered
    assert asset["file_size_bytes"] == NEW["file_size_bytes"]
    assert asset["storage_provider"] == "local"            # not the bucket's copy
    kept = asset["metadata"][podcast_rerender.DELIVERED_KEY]
    assert kept["url"] == DELIVERED_URL.format(post_id=post_id)
    assert kept["file_size_bytes"] == OLD["file_size_bytes"]
    assert kept["duration_ms"] == OLD["duration_ms"]
    assert kept["storage_provider"] == "cloudflare_r2"
    assert kept["dispatched_at"]
    assert asset["metadata"]["voice"] == "af_heart"        # the rest of metadata survives

    approval = await _approval(test_txn, post_id)
    assert approval["status"] == "pending"
    assert approval["dispatched_at"] is None and approval["dispatch_success"] is None
    assert approval["decided_by"] is None
    assert approval["quality_score"] is None and approval["quality_evaluated_at"] is None
    assert "re-rendered" in approval["notes"]
    assert _no_grading == [(post_id, "podcast", f"/data/podcast/{post_id}.mp3")]


async def test_the_feed_keeps_serving_the_delivered_episode_meanwhile(test_txn):
    post_id = await _post(test_txn)
    await _episode(test_txn, post_id)
    before = await _feed_entry(test_txn, post_id)

    await _rerender(test_txn, post_id)

    during = await _feed_entry(test_txn, post_id)
    assert during is not None, "the episode left the feed while its re-render awaits review"
    # Described by what the bucket holds, not by the unreviewed file.
    assert during["url"] == before["url"] == DELIVERED_URL.format(post_id=post_id)
    assert during["file_size_bytes"] == OLD["file_size_bytes"]
    assert during["duration_ms"] == OLD["duration_ms"]


async def test_rejecting_the_rerender_restores_the_delivered_episode(test_txn):
    post_id = await _post(test_txn)
    await _episode(test_txn, post_id)
    await _rerender(test_txn, post_id)

    await approvals.decide(
        test_txn, post_id, "podcast", approved=False,
        decided_by="operator:test", notes="voice is wrong",
    )

    asset = await _asset(test_txn, post_id)
    assert asset["url"] == DELIVERED_URL.format(post_id=post_id)
    assert asset["file_size_bytes"] == OLD["file_size_bytes"]
    assert asset["duration_ms"] == OLD["duration_ms"]
    assert asset["storage_provider"] == "cloudflare_r2"
    assert podcast_rerender.DELIVERED_KEY not in asset["metadata"]
    # The file at the usual path is now the rejected render, so the row no
    # longer claims a local copy of the delivered audio.
    assert asset["storage_path"] == ""

    approval = await _approval(test_txn, post_id)
    assert approval["status"] == "approved"
    assert approval["dispatched_at"] is not None and approval["dispatch_success"] is True
    assert approval["decided_by"] == "operator:test"       # the rejection stays readable
    assert "voice is wrong" in approval["notes"]
    assert "re-render rejected" in approval["notes"]

    entry = await _feed_entry(test_txn, post_id)
    assert entry["file_size_bytes"] == OLD["file_size_bytes"]


async def test_approving_keeps_the_delivered_facts_until_the_new_file_is_delivered(test_txn):
    post_id = await _post(test_txn)
    await _episode(test_txn, post_id)
    await _rerender(test_txn, post_id)

    await approvals.decide(test_txn, post_id, "podcast", approved=True, decided_by="operator:test")

    # Approved but not uploaded yet: the bucket still holds the old file.
    waiting = await _feed_entry(test_txn, post_id)
    assert waiting["file_size_bytes"] == OLD["file_size_bytes"]

    # What podcast_distribute's deliver pass writes after the upload.
    new_url = DELIVERED_URL.format(post_id=post_id)
    await test_txn.execute(_STAMP_URL_SQL, new_url, post_id)
    await approvals.record_dispatched(test_txn, post_id, "podcast", success=True)

    asset = await _asset(test_txn, post_id)
    assert podcast_rerender.DELIVERED_KEY not in asset["metadata"]
    assert asset["storage_provider"] == "cloudflare_r2"
    assert asset["metadata"]["voice"] == "af_heart"

    delivered = await _feed_entry(test_txn, post_id)
    assert delivered["file_size_bytes"] == NEW["file_size_bytes"]
    assert delivered["duration_ms"] == NEW["duration_ms"]
    assert delivered["url"] == new_url


async def test_a_second_rerender_keeps_the_first_copy_of_the_delivered_facts(test_txn):
    post_id = await _post(test_txn)
    await _episode(test_txn, post_id)
    await _rerender(test_txn, post_id)
    first = (await _asset(test_txn, post_id))["metadata"][podcast_rerender.DELIVERED_KEY]

    assert await podcast_rerender.snapshot_delivered(test_txn, post_id) is False
    await _rerender(test_txn, post_id)

    second = (await _asset(test_txn, post_id))["metadata"][podcast_rerender.DELIVERED_KEY]
    assert second == first      # still the bucket's file, never the first re-render


async def test_an_existing_copy_is_never_overwritten(test_txn):
    # In the normal sequence the approval is pending by the time a second
    # render arrives, so no second copy is attempted. This builds the state
    # where only the explicit guard protects it: a copy already present on a
    # row whose approval reads approved and dispatched (a hand edit, or a
    # restore that half-applied).
    post_id = await _post(test_txn)
    await _episode(test_txn, post_id)
    await test_txn.execute(
        """
        UPDATE media_assets
           SET metadata = metadata || '{"delivered": {"url": "kept", "file_size_bytes": 1}}'::jsonb
         WHERE post_id = $1::uuid AND type = 'podcast'
        """,
        post_id,
    )

    assert await podcast_rerender.snapshot_delivered(test_txn, post_id) is False

    kept = (await _asset(test_txn, post_id))["metadata"][podcast_rerender.DELIVERED_KEY]
    assert kept == {"url": "kept", "file_size_bytes": 1}


# --------------------------------------------------------------------------
# Episodes with nothing delivered
# --------------------------------------------------------------------------

@pytest.mark.parametrize(
    "status,dispatched",
    [("rejected", False), ("approved", False), ("pending", False)],
)
async def test_rerender_with_nothing_delivered_takes_no_copy_but_is_reviewed(
    test_txn, status, dispatched,
):
    post_id = await _post(test_txn)
    await _episode(test_txn, post_id, status=status, dispatched=dispatched, with_url=False)

    assert await _rerender(test_txn, post_id) == "pending"

    asset = await _asset(test_txn, post_id)
    assert podcast_rerender.DELIVERED_KEY not in asset["metadata"]
    assert asset["file_size_bytes"] == NEW["file_size_bytes"]
    assert (await _approval(test_txn, post_id))["status"] == "pending"
    # Never approved and delivered, so it is not in the feed.
    assert await _feed_entry(test_txn, post_id) is None


async def test_a_first_render_is_seeded_for_review(test_txn, _no_grading):
    post_id = await _post(test_txn)

    assert await _rerender(test_txn, post_id) == "pending"

    assert (await _approval(test_txn, post_id))["status"] == "pending"
    assert _no_grading and _no_grading[0][0] == post_id


async def test_an_ordinary_reject_still_takes_the_episode_out_of_the_feed(test_txn):
    # No held re-render: the operator is rejecting the episode itself.
    post_id = await _post(test_txn)
    await _episode(test_txn, post_id)

    await approvals.decide(test_txn, post_id, "podcast", approved=False, decided_by="operator:test")

    assert (await _approval(test_txn, post_id))["status"] == "rejected"
    assert await _feed_entry(test_txn, post_id) is None


async def test_dropping_an_unused_copy_leaves_the_row_as_it_was(test_txn):
    post_id = await _post(test_txn)
    await _episode(test_txn, post_id)
    before = await _asset(test_txn, post_id)

    assert await podcast_rerender.snapshot_delivered(test_txn, post_id) is True
    await podcast_rerender.drop_snapshot(test_txn, post_id)

    after = await _asset(test_txn, post_id)
    assert after == before
    assert (await _approval(test_txn, post_id))["status"] == "approved"
