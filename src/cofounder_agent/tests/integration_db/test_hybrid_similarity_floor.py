"""Keyword matches obey ``min_similarity``, on the real schema.

The topic duplicate checks refuse a topic on the first hit, so a hit under the
floor refuses a topic nobody has written about. The floor is SQL, so only a
real query shows it working.
"""
import uuid
from unittest.mock import AsyncMock, patch

import pytest

pytest.importorskip("llama_index.core")

pytestmark = [
    pytest.mark.integration_db,
    pytest.mark.asyncio(loop_scope="session"),
]


def _vec(*head: float) -> list[float]:
    return [*head, *([0.0] * (768 - len(head)))]


async def test_only_keyword_matches_over_the_floor_are_returned(test_pool):
    from poindexter.services.rag_engine import get_rag_retriever

    tag = uuid.uuid4().hex[:12]
    word = f"zqx{tag}"
    # Both hold the query's word. Cosine to the query [1, 0]: 0.8 and 0.6.
    for name, vec in (("near", _vec(0.8, 0.6)), ("far", _vec(0.6, 0.8))):
        await test_pool.execute(
            "INSERT INTO embeddings (source_table, source_id, content_hash, "
            "text_preview, chunk_text, embedding_model, embedding) "
            "VALUES ('posts', $1, $2, $3::text, $3::text, 'test', $4::vector)",
            f"{name}-{tag}", uuid.uuid4().hex, f"about {word}",
            "[" + ",".join(map(str, vec)) + "]",
        )
    try:
        async def ids(floor: float) -> set[str]:
            retriever = await get_rag_retriever(
                test_pool, top_k=5, min_similarity=floor,
                source_filter=["posts"], hybrid=True,
            )
            with patch(
                "poindexter.services.rag_engine._aembed_query_with_retry",
                AsyncMock(return_value=_vec(1.0)),
            ):
                nodes = await retriever.aretrieve(word)
            return {n.node.metadata["source_id"] for n in nodes} & {f"near-{tag}", f"far-{tag}"}

        assert await ids(0.7) == {f"near-{tag}"}
        assert await ids(0.5) == {f"near-{tag}", f"far-{tag}"}
    finally:
        await test_pool.execute("DELETE FROM embeddings WHERE source_id LIKE $1", f"%-{tag}")
