"""What feeds a niche, why a sweep made no batch, and edits that keep each other.

Until 2026-12-30 `topics niche set-sources` wrote a table nothing read, so a
niche set up from the guide never got a topic and nothing said why.
"""

from __future__ import annotations

import pytest
import pytest_asyncio

from poindexter.services.niche_service import NicheGoal, NicheService
from poindexter.services.site_config import SiteConfig
from poindexter.services.tap_admin import create_tap, niche_topic_taps
from poindexter.services.topic_batch_service import TopicBatchService

pytestmark = [pytest.mark.integration_db, pytest.mark.asyncio(loop_scope="session")]

SLUG = "itest-niche-sources"


@pytest_asyncio.fixture(loop_scope="session")
async def niche(test_pool):
    svc = NicheService(test_pool)
    made = await svc.create(slug=SLUG, name="Sources", discovery_cadence_minute_floor=30)
    await svc.set_goals(made.id, [NicheGoal("TRAFFIC", 100)])
    yield made
    for sql in (
        "DELETE FROM external_taps WHERE niche_id = $1",
        "DELETE FROM discovery_runs WHERE niche_id = $1",
        "DELETE FROM topic_batches WHERE niche_id = $1",
        "DELETE FROM niches WHERE id = $1",
    ):
        await test_pool.execute(sql, made.id)


@pytest.fixture
def batches(test_pool):
    return TopicBatchService(test_pool, site_config=SiteConfig(initial_config={}))


async def _open_batch(pool, niche_id):
    batch = await pool.fetchval(
        "INSERT INTO topic_batches (niche_id, status, expires_at) "
        "VALUES ($1, 'open', NOW() + interval '7 days') RETURNING id", niche_id,
    )
    await pool.execute(
        """
        INSERT INTO topic_candidates (batch_id, niche_id, source_name, source_ref, title, summary,
                                      score, score_breakdown, rank_in_batch, operator_rank, decay_factor)
        VALUES ($1, $2, 'hackernews', 'ref-1', 'Title', 'Summary', 90, '{}'::jsonb, 1, 1, 1.0)
        """, batch, niche_id,
    )
    return batch


async def test_a_niches_sources_are_its_topic_taps(test_pool, niche):
    assert await niche_topic_taps(test_pool, niche.id) == []
    await create_tap(
        test_pool, name=f"{SLUG}_hackernews", tap_type="hackernews",
        niche_slug=SLUG, schedule="every 6 hours",
    )
    taps = await niche_topic_taps(test_pool, niche.id)
    assert [(t["tap_type"], t["enabled"]) for t in taps] == [("hackernews", True)]


async def test_each_way_of_making_no_batch_gives_its_own_reason(test_pool, niche, batches, monkeypatch):
    async def _no_scores(*_a, **_k):
        return {}

    async def _vector(*_a, **_k):
        return [0.0] * 768

    # No model server in CI; none of these reasons depends on one.
    monkeypatch.setattr("poindexter.services.topic_ranking.llm_final_score", _no_scores)
    monkeypatch.setattr("poindexter.services.topic_ranking.goal_vector_for", _vector)
    monkeypatch.setattr("poindexter.services.topic_ranking.embed_text", _vector)

    assert await batches.run_sweep(niche_id=niche.id) is None
    assert batches.last_skip_reason == "the niche has no topics waiting in its pool"

    # That run counts towards the floor.
    assert await batches.run_sweep(niche_id=niche.id) is None
    assert "at most every 30 minutes" in batches.last_skip_reason

    await test_pool.execute("DELETE FROM discovery_runs WHERE niche_id = $1", niche.id)
    batch = await _open_batch(test_pool, niche.id)
    assert await batches.run_sweep(niche_id=niche.id) is None
    assert str(batch) in batches.last_skip_reason
    left = (await batches.show_batch(batch_id=batch)).candidates
    assert [(c.title, c.operator_rank) for c in left] == [("Title", 1)]


async def test_editing_the_title_keeps_an_earlier_angle(test_pool, niche, batches):
    batch = await _open_batch(test_pool, niche.id)
    await batches.edit_winner(batch_id=batch, angle="My angle")
    await batches.edit_winner(batch_id=batch, topic="My title")
    winner = (await batches.show_batch(batch_id=batch)).candidates[0]
    assert (winner.operator_edited_topic, winner.operator_edited_angle) == ("My title", "My angle")

    await test_pool.execute("UPDATE topic_batches SET status = 'resolved' WHERE id = $1", batch)
    with pytest.raises(ValueError, match="already resolved"):
        await batches.edit_winner(batch_id=batch, topic="Too late")
