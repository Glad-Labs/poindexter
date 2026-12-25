"""integration_db: only a live social draft can be rejected or edited.

A posted draft holds its (task, platform, subreddit) key. Rejecting one released
the key, so the next finalize of that task would write the promo again and post
it a second time. Both methods also answered "ok" for a draft that never existed.
"""

from __future__ import annotations

import pytest

from poindexter.services.site_config import SiteConfig
from poindexter.services.social_drafts import (
    _KEY_HELD_STATUSES,
    _LIVE_STATUSES,
    SocialDraftsService,
    SocialDraftStateError,
)

pytestmark = [
    pytest.mark.integration_db,
    pytest.mark.asyncio(loop_scope="session"),
]

_TASK = "itest-social-draft-state-guards"
_SVC = SocialDraftsService()


class _OneConnection:
    """The pool surface the service uses, over the rolled-back connection."""

    def __init__(self, conn):
        self._conn = conn

    def acquire(self):
        return self

    async def __aenter__(self):
        return self._conn

    async def __aexit__(self, *_exc):
        return None


async def _draft(conn, status: str) -> str:
    await conn.execute(
        "INSERT INTO pipeline_tasks (task_id, task_type, topic, status) "
        "VALUES ($1, 'blog_post', 'itest', 'published')",
        _TASK,
    )
    return str(await conn.fetchval(
        "INSERT INTO social_post_drafts (pipeline_task_id, platform, content, platform_config, status) "
        "VALUES ($1, 'bluesky', 'original', '{}', $2) RETURNING id",
        _TASK, status,
    ))


async def _row(conn, draft_id: str):
    return await conn.fetchrow("SELECT status, content FROM social_post_drafts WHERE id = $1", draft_id)


async def _edit(pool, draft_id: str) -> None:
    await _SVC.edit_draft(draft_id, "changed", None, pool, site_config=SiteConfig())


@pytest.mark.parametrize("status", _LIVE_STATUSES)
async def test_a_live_draft_can_be_edited_then_rejected(test_txn, status):
    pool, draft_id = _OneConnection(test_txn), await _draft(test_txn, status)
    await _edit(pool, draft_id)
    assert dict(await _row(test_txn, draft_id)) == {"status": status, "content": "changed"}
    await _SVC.reject_draft(draft_id, pool)
    assert (await _row(test_txn, draft_id))["status"] == "rejected"


async def test_a_posted_draft_keeps_its_status_its_copy_and_its_key(test_txn):
    pool, draft_id = _OneConnection(test_txn), await _draft(test_txn, "posted")
    with pytest.raises(SocialDraftStateError, match="is posted"):
        await _SVC.reject_draft(draft_id, pool)
    with pytest.raises(SocialDraftStateError, match="is posted"):
        await _edit(pool, draft_id)
    row = await _row(test_txn, draft_id)
    assert dict(row) == {"status": "posted", "content": "original"}
    assert row["status"] in _KEY_HELD_STATUSES


async def test_rejecting_twice_is_harmless_and_a_rejected_draft_stays_as_it_was(test_txn):
    pool, draft_id = _OneConnection(test_txn), await _draft(test_txn, "rejected")
    await _SVC.reject_draft(draft_id, pool)
    with pytest.raises(SocialDraftStateError, match="is rejected"):
        await _edit(pool, draft_id)


async def test_a_draft_that_does_not_exist_is_an_error(test_txn):
    pool, missing = _OneConnection(test_txn), "00000000-0000-4000-8000-00000000dead"
    with pytest.raises(SocialDraftStateError, match="not found"):
        await _SVC.reject_draft(missing, pool)
    with pytest.raises(SocialDraftStateError, match="not found"):
        await _edit(pool, missing)
