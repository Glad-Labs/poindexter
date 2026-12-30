"""The publish queue takes approved posts and nothing else.

``scheduled_publisher`` ships whatever is ``scheduled``. Until 2026-12-30 any
post could be given a slot, so scheduling a rejected or draft one would have
published it without approval.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio

from poindexter.services.scheduling_service import assign_batch, assign_slot, shift
from poindexter.services.site_config import SiteConfig

pytestmark = [pytest.mark.integration_db, pytest.mark.asyncio(loop_scope="session")]

CFG = SiteConfig(initial_config={})
SOON = datetime.now(timezone.utc) + timedelta(days=2)


@pytest_asyncio.fixture(loop_scope="session")
async def make_post(test_pool):
    made: list[str] = []

    async def make(status: str, published_at: datetime | None = None) -> str:
        pid = await test_pool.fetchval(
            "INSERT INTO posts (title, slug, content, status, published_at) "
            "VALUES ('Test', $1, 'body', $2, $3) RETURNING id::text",
            f"itest-sched-{status}-{len(made)}", status, published_at,
        )
        made.append(pid)
        return pid

    yield make
    await test_pool.execute("DELETE FROM posts WHERE id::text = ANY($1::text[])", made)


async def _row(pool, pid):
    return tuple(await pool.fetchrow("SELECT status, published_at FROM posts WHERE id::text = $1", pid))


@pytest.mark.parametrize("status", ["rejected", "draft", "published", "archived"])
@pytest.mark.parametrize("force", [False, True])
async def test_an_unapproved_post_never_gets_a_slot(test_pool, make_post, status, force):
    pid = await make_post(status)
    result = await assign_slot(pid, SOON, pool=test_pool, site_config=CFG, force=force)
    assert not result.ok
    assert status in result.detail
    assert await _row(test_pool, pid) == (status, None)


async def test_an_approved_post_gets_one_and_force_moves_it(test_pool, make_post):
    pid = await make_post("approved")
    assert (await assign_slot(pid, SOON, pool=test_pool, site_config=CFG)).ok
    later = SOON + timedelta(days=1)
    assert not (await assign_slot(pid, later, pool=test_pool, site_config=CFG)).ok
    assert (await assign_slot(pid, later, pool=test_pool, site_config=CFG, force=True)).ok
    assert await _row(test_pool, pid) == ("scheduled", later)


async def test_a_batch_takes_approved_posts_and_force_adds_waiting_ones(test_pool, make_post):
    approved, waiting = await make_post("approved"), await make_post("scheduled", SOON)
    others = [await make_post(s) for s in ("rejected", "draft")]
    due = await make_post("scheduled", datetime.now(timezone.utc) - timedelta(minutes=1))

    async def batch(**kw):
        got = await assign_batch(
            count=50, interval="1h", start=SOON + timedelta(days=5),
            pool=test_pool, site_config=CFG, **kw,
        )
        return {r["post_id"] for r in got.rows}

    first = await batch()
    assert approved in first
    assert not first & {waiting, due, *others}

    forced = await batch(force=True)
    assert {approved, waiting} <= forced
    assert not forced & {due, *others}, "one that is already due is about to publish"


async def test_shifting_a_published_post_keeps_its_date(test_pool, make_post):
    when = datetime(2026, 5, 1, 9, 0, tzinfo=timezone.utc)
    pid = await make_post("published", when)
    assert not (await shift(by_delta="1h", post_ids=[pid], pool=test_pool, site_config=CFG)).ok
    assert await _row(test_pool, pid) == ("published", when)
