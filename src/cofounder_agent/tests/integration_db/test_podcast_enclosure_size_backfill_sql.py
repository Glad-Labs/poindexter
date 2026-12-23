"""integration_db: the watchdog fills in a delivered podcast's missing size.

The podcast feed takes ``<enclosure length>`` from ``media_assets.file_size_bytes``.
The reconciliation job's row-stamp pass writes a URL and no size, so on
2026-12-22 the feed listed ``length="0"`` for 21 of 100 episodes, each a ~3 MB
file that was in the bucket the whole time.

The statements that pick those rows and write the size run here on real
Postgres. The bucket is a stub: it is the one thing a test database cannot
hold. Each test owns its posts inside ``test_txn`` (rolled back at teardown)
and asserts on those rows only.
"""

from __future__ import annotations

import uuid

import pytest

from poindexter.routes.podcast_routes import _FEED_EPISODES_SQL
from poindexter.services.jobs.media_reconciliation import MediaReconciliationJob, _BucketCheck
from poindexter.services.r2_upload_service import podcast_episode_key

pytestmark = [
    pytest.mark.integration_db,
    pytest.mark.asyncio(loop_scope="session"),
]

CDN = "v2"


class _Bucket:
    """Answers ``object_size`` from a dict; records what it was asked."""

    def __init__(self, sizes: dict[str, int | None], *, fail: bool = False):
        self.sizes = sizes
        self.fail = fail
        self.asked: list[str] = []

    async def object_size(self, key: str) -> int | None:
        self.asked.append(key)
        if self.fail:
            raise RuntimeError("store unreachable")
        return self.sizes.get(key)


async def _episode(
    conn, *, size, provider="cloudflare_r2", approved=True, created="2000-01-01",
) -> tuple[str, str]:
    post_id = str(await conn.fetchval(
        """
        INSERT INTO posts (slug, title, status, media_to_generate, published_at)
        VALUES ($1, 'enclosure size', 'published', ARRAY['podcast'], NOW())
        RETURNING id
        """,
        f"pod-size-{uuid.uuid4().hex[:12]}",
    ))
    asset_id = str(await conn.fetchval(
        """
        INSERT INTO media_assets
            (post_id, type, source, storage_provider, url, file_size_bytes, duration_ms,
             created_at)
        VALUES ($1::uuid, 'podcast', 'reconciliation', $2, $3, $4, 200000,
                $5::text::timestamptz)
        RETURNING id
        """,
        post_id, provider, f"https://cdn.example.test/{podcast_episode_key(post_id, CDN)}", size,
        created,
    ))
    if approved:
        await conn.execute(
            "INSERT INTO media_approvals (post_id, medium, status) "
            "VALUES ($1::uuid, 'podcast', 'approved')",
            post_id,
        )
    return post_id, asset_id


async def _size(conn, asset_id) -> int | None:
    return await conn.fetchval(
        "SELECT file_size_bytes FROM media_assets WHERE id = $1::uuid", asset_id,
    )


async def _run(conn, bucket: _Bucket, *, cap: int = 500) -> int:
    return await MediaReconciliationJob()._backfill_podcast_sizes(
        conn, _BucketCheck(bucket), cdn_ver=CDN, cap=cap,
    )


async def test_a_delivered_row_with_no_size_gets_the_buckets_size(test_txn):
    post_id, asset_id = await _episode(test_txn, size=0)
    bucket = _Bucket({podcast_episode_key(post_id, CDN): 3_067_056})

    assert await _run(test_txn, bucket) >= 1

    assert await _size(test_txn, asset_id) == 3_067_056
    feed = [r for r in await test_txn.fetch(_FEED_EPISODES_SQL) if r["post_id"] == post_id]
    assert feed and feed[0]["file_size_bytes"] == 3_067_056   # what the enclosure prints


async def test_a_null_size_counts_as_missing_too(test_txn):
    post_id, asset_id = await _episode(test_txn, size=None)
    await _run(test_txn, _Bucket({podcast_episode_key(post_id, CDN): 4_100_000}))
    assert await _size(test_txn, asset_id) == 4_100_000


async def test_a_row_that_has_a_size_is_not_asked_about_or_changed(test_txn):
    post_id, asset_id = await _episode(test_txn, size=2_500_000)
    key = podcast_episode_key(post_id, CDN)
    bucket = _Bucket({key: 9_999_999})

    await _run(test_txn, bucket)

    assert key not in bucket.asked
    assert await _size(test_txn, asset_id) == 2_500_000


async def test_a_row_held_for_review_is_left_alone(test_txn):
    # services/podcast_rerender.py marks a held re-render 'local': its file
    # is not the one at the delivery key, so the bucket's size is not its size.
    post_id, asset_id = await _episode(test_txn, size=0, provider="local")
    key = podcast_episode_key(post_id, CDN)
    bucket = _Bucket({key: 3_000_000})

    await _run(test_txn, bucket)

    assert key not in bucket.asked
    assert await _size(test_txn, asset_id) == 0


async def test_an_object_the_bucket_does_not_have_writes_nothing(test_txn):
    post_id, asset_id = await _episode(test_txn, size=0)
    await _run(test_txn, _Bucket({}))          # "no such key"
    assert await _size(test_txn, asset_id) == 0


async def test_an_unreachable_store_writes_nothing_and_asks_once(test_txn):
    _, first = await _episode(test_txn, size=0)
    _, second = await _episode(test_txn, size=0)
    bucket = _Bucket({}, fail=True)

    assert await _run(test_txn, bucket) == 0

    assert len(bucket.asked) == 1              # one timeout, not one per episode
    assert await _size(test_txn, first) == 0 and await _size(test_txn, second) == 0


async def test_the_cap_bounds_the_pass_and_zero_turns_it_off(test_txn):
    made = []
    for _ in range(3):
        made.append(await _episode(test_txn, size=0))
    sizes = {podcast_episode_key(pid, CDN): 1_000_000 for pid, _ in made}

    assert await _run(test_txn, _Bucket(sizes), cap=0) == 0
    for _, asset_id in made:
        assert await _size(test_txn, asset_id) == 0

    # Oldest first, and these rows are dated 2000-01-01, so a cap of 2 takes
    # two of the three whatever else the shared database holds.
    bucket = _Bucket(sizes)
    assert await _run(test_txn, bucket, cap=2) == 2
    assert len(bucket.asked) == 2
    after = []
    for _, asset_id in made:
        after.append(await _size(test_txn, asset_id))
    assert sorted(after) == [0, 1_000_000, 1_000_000]


async def test_the_oldest_backlog_is_drained_first(test_txn):
    # With more sizeless rows than the cap, the pass works forward from the
    # oldest, so a backlog empties in a bounded number of cycles instead of
    # the newest rows being re-picked while old ones wait.
    newer_post, newer = await _episode(test_txn, size=0, created="1999-06-01")
    older_post, older = await _episode(test_txn, size=0, created="1999-01-01")
    bucket = _Bucket({
        podcast_episode_key(newer_post, CDN): 1_111_111,
        podcast_episode_key(older_post, CDN): 2_222_222,
    })

    assert await _run(test_txn, bucket, cap=1) == 1

    assert await _size(test_txn, older) == 2_222_222
    assert await _size(test_txn, newer) == 0
