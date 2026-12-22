"""integration_db: the brain's embeddings-freshness count, on real Postgres.

The unit tests hand the probe two numbers from a fake pool, so they cannot see
what the SQL counts. Until 2026-12-22 it compared the number of published
posts with the number of posts of ANY status that had an embedding: six
embedded rejected and archived posts made production read "238/232" and
would have hidden six published posts with no embedding.

Each test measures the change its own rows make inside ``test_txn`` (rolled
back at teardown); the tier shares one database and other tests commit posts.
"""

from __future__ import annotations

import uuid

import pytest

from poindexter.brain.health_probes import probe_embeddings_freshness

pytestmark = [
    pytest.mark.integration_db,
    pytest.mark.asyncio(loop_scope="session"),
]


async def _post(conn, status: str, *, embedded: bool, source_table: str = "posts") -> None:
    post_id = await conn.fetchval(
        "INSERT INTO posts (slug, title, status) VALUES ($1, $2, $3) RETURNING id",
        f"emb-fresh-{uuid.uuid4().hex[:12]}", "embeddings freshness probe", status,
    )
    if embedded:
        for chunk in (0, 1):  # two chunks: a post must still count once
            await conn.execute(
                """
                INSERT INTO embeddings
                    (source_table, source_id, content_hash, chunk_index, text_preview,
                     embedding_model, embedding)
                VALUES ($4, $1, $2, $3, 'preview', 'test-model',
                        array_fill(0, ARRAY[768])::vector)
                """,
                str(post_id), uuid.uuid4().hex, chunk, source_table,
            )


async def _counts(conn) -> tuple[int, int]:
    result = await probe_embeddings_freshness(conn)
    assert "total_posts" in result, result
    return result["total_posts"], result["embedded_posts"]


async def test_only_published_posts_with_an_embedding_count_as_embedded(test_txn):
    total_0, embedded_0 = await _counts(test_txn)

    await _post(test_txn, "published", embedded=True)
    await _post(test_txn, "published", embedded=False)
    await _post(test_txn, "rejected", embedded=True)
    await _post(test_txn, "archived", embedded=True)
    await _post(test_txn, "draft", embedded=True)

    total_1, embedded_1 = await _counts(test_txn)
    assert total_1 - total_0 == 2
    assert embedded_1 - embedded_0 == 1


async def test_embedded_non_published_posts_cannot_hide_a_missing_published_post(test_txn):
    # The production shape: more embedded non-published posts than the
    # 3-post buffer, and published posts with no embedding.
    before = await probe_embeddings_freshness(test_txn)
    for _ in range(6):
        await _post(test_txn, "rejected", embedded=True)
    for _ in range(4):
        await _post(test_txn, "published", embedded=False)

    after = await probe_embeddings_freshness(test_txn)
    assert after["gap"] - before["gap"] == 4
    assert after["ok"] is False
    assert "missing embeddings" in after["detail"]


async def test_the_gap_is_never_negative(test_txn):
    for _ in range(5):
        await _post(test_txn, "rejected", embedded=True)
    result = await probe_embeddings_freshness(test_txn)
    assert result["gap"] >= 0
    assert result["embedded_posts"] <= result["total_posts"]


async def test_an_embedding_from_another_source_does_not_count_for_a_post(test_txn):
    # embeddings.source_id is shared by every source table; a memory or issue
    # row that happened to carry a post's id is not that post's embedding.
    total_0, embedded_0 = await _counts(test_txn)
    await _post(test_txn, "published", embedded=True, source_table="memory")
    total_1, embedded_1 = await _counts(test_txn)
    assert total_1 - total_0 == 1
    assert embedded_1 - embedded_0 == 0
