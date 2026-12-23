"""A re-render of a delivered podcast episode waits for review before it replaces it.

A post holds one podcast ``media_assets`` row and one ``media_approvals`` row.
Rendering the episode again (``POST /api/podcast/generate/{post_id}``, or any
caller of ``PodcastService.generate_episode`` for a post whose episode is
already out) used to overwrite that row with the new file's size and duration
and blank its ``url``, while the approval stayed ``approved`` and dispatched.
Nothing ever delivered the new file, so the feed went on serving the old
audio under the new file's ``length`` and ``itunes:duration``
(Glad-Labs/poindexter#1090: 21 of 25 such episodes had an object in the
bucket whose size disagreed with the row).

The rule (Matt, 2026-12-22): a re-render goes back through review, and the
delivered episode is not replaced until that review passes.

How it is held
--------------

* **Snapshot.** Before the new render's facts are written, the delivered
  facts (``url``, size, duration, ``storage_provider``, ``dispatched_at``) are
  copied into ``media_assets.metadata['delivered']``.
* **Reopen.** The approval goes back to ``pending`` and is graded and
  announced again, so the new render sits in the operator's queue like any
  other. The asset's ``storage_provider`` becomes ``local``, so the bucket
  reconciliation watchdog does not treat the unreviewed file as the delivered
  one.
* **The feed keeps the delivered episode.** While the snapshot exists the feed
  lists the episode and describes it from the snapshot, whatever the approval
  status. A review that takes a week leaves no gap in Apple or Spotify.
* **Approve, then deliver.** ``podcast_distribute`` uploads the new file to
  the same key, stamps the row and clears the snapshot. Until that upload the
  snapshot still describes what the bucket holds.
* **Reject.** :func:`restore_delivered` puts the row back to the delivered
  facts, drops the snapshot and returns the approval to approved and
  dispatched: the operator rejected the new render, not the episode.

A second re-render while the first is still held keeps the first snapshot. It
describes the bucket, and the bucket has not changed.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

#: ``media_assets.metadata`` key holding the delivered episode's facts while a
#: re-render waits for review. The feed route and ``podcast_distribute`` read
#: it by this name.
DELIVERED_KEY = "delivered"

_REOPEN_NOTE = " [reset: episode re-rendered, awaiting review]"
_REJECTED_NOTE = " [re-render rejected; delivered episode kept]"

# Only an approved AND dispatched episode has something in the bucket to
# protect. NOT ? 'delivered' keeps an existing snapshot (see module docstring).
_SNAPSHOT_SQL = f"""
    UPDATE media_assets mas
       SET metadata = jsonb_set(
               COALESCE(mas.metadata, '{{}}'::jsonb), '{{{DELIVERED_KEY}}}',
               jsonb_build_object(
                   'url', COALESCE(mas.url, ''),
                   'storage_path', COALESCE(mas.storage_path, ''),
                   'storage_provider', COALESCE(mas.storage_provider, ''),
                   'file_size_bytes', mas.file_size_bytes,
                   'duration_ms', mas.duration_ms,
                   'dispatched_at', ma.dispatched_at,
                   'held_at', now()
               )),
           updated_at = now()
      FROM media_approvals ma
     WHERE mas.post_id = $1::uuid
       AND mas.type = 'podcast'
       AND ma.post_id = mas.post_id
       AND ma.medium = 'podcast'
       AND ma.status = 'approved'
       AND ma.dispatched_at IS NOT NULL
       AND NOT (COALESCE(mas.metadata, '{{}}'::jsonb) ? '{DELIVERED_KEY}')
    RETURNING mas.id
"""  # nosec B608 - DELIVERED_KEY is a module constant, never external input

_DROP_SNAPSHOT_SQL = f"""
    UPDATE media_assets
       SET metadata = metadata - '{DELIVERED_KEY}', updated_at = now()
     WHERE post_id = $1::uuid AND type = 'podcast' AND metadata ? '{DELIVERED_KEY}'
"""  # nosec B608 - DELIVERED_KEY is a module constant, never external input

_MARK_HELD_LOCAL_SQL = f"""
    UPDATE media_assets
       SET storage_provider = 'local', updated_at = now()
     WHERE post_id = $1::uuid AND type = 'podcast' AND metadata ? '{DELIVERED_KEY}'
"""  # nosec B608 - DELIVERED_KEY is a module constant, never external input

# Clearing the quality columns is what makes _evaluate_and_notify grade the
# new file: it skips a row that was already evaluated.
_REOPEN_APPROVAL_SQL = """
    UPDATE media_approvals
       SET status = 'pending',
           decided_at = NULL, decided_by = NULL, reject_reason = NULL,
           dispatched_at = NULL, dispatch_success = NULL,
           quality_score = NULL, quality_signals = NULL, quality_evaluated_at = NULL,
           notes = COALESCE(notes, '') || $2
     WHERE post_id = $1::uuid AND medium = 'podcast'
    RETURNING post_id
"""

# One statement: the asset goes back to the delivered facts and the approval
# to approved-and-dispatched, or neither does. The local file at the episode's
# usual path now holds the rejected render, so a row that pointed there no
# longer claims a local copy of the delivered audio.
_RESTORE_SQL = f"""
    WITH snap AS (
        SELECT id, metadata->'{DELIVERED_KEY}' AS d
          FROM media_assets
         WHERE post_id = $1::uuid AND type = 'podcast' AND metadata ? '{DELIVERED_KEY}'
           FOR UPDATE
    ), asset AS (
        UPDATE media_assets m
           SET url = snap.d->>'url',
               storage_provider = COALESCE(
                   NULLIF(snap.d->>'storage_provider', ''), m.storage_provider),
               storage_path = CASE
                   WHEN snap.d->>'storage_path' = m.storage_path THEN ''
                   ELSE COALESCE(snap.d->>'storage_path', '')
               END,
               file_size_bytes = (snap.d->>'file_size_bytes')::bigint,
               duration_ms = (snap.d->>'duration_ms')::int,
               metadata = m.metadata - '{DELIVERED_KEY}',
               updated_at = now()
          FROM snap
         WHERE m.id = snap.id
        RETURNING snap.d AS d
    )
    UPDATE media_approvals ma
       SET status = 'approved',
           dispatched_at = (asset.d->>'dispatched_at')::timestamptz,
           dispatch_success = true,
           notes = COALESCE(ma.notes, '') || $2
      FROM asset
     WHERE ma.post_id = $1::uuid AND ma.medium = 'podcast'
    RETURNING ma.post_id
"""  # nosec B608 - DELIVERED_KEY is a module constant, never external input


async def snapshot_delivered(db: Any, post_id: str) -> bool:
    """Copy a delivered episode's facts aside before a new render overwrites them.

    Call BEFORE the new render is recorded. True when a snapshot was taken
    now; False when there was nothing delivered to protect, or a snapshot
    from an earlier, still-held re-render is already there.
    """
    row = await db.fetchrow(_SNAPSHOT_SQL, str(post_id))
    return row is not None


async def drop_snapshot(db: Any, post_id: str) -> None:
    """Remove a snapshot whose re-render was never recorded after all."""
    await db.execute(_DROP_SNAPSHOT_SQL, str(post_id))


async def send_to_review(
    db: Any, post_id: str, *, file_path: str | None, site_config: Any = None,
) -> str:
    """Put a freshly recorded render in front of the operator.

    Call AFTER the new render is recorded. An episode with no approval row
    yet is seeded the usual way (``record_pending``, which honours a niche's
    auto-approve). One that already has a decision goes back to ``pending``
    whatever the decision was: nobody has heard this file. Returns the
    resulting status.
    """
    from poindexter.services import media_approval_service as approvals

    reopened = await db.fetchrow(_REOPEN_APPROVAL_SQL, str(post_id), _REOPEN_NOTE)
    if reopened is None:
        return await approvals.record_pending(
            db, str(post_id), "podcast", file_path=file_path, site_config=site_config,
        )
    await db.execute(_MARK_HELD_LOCAL_SQL, str(post_id))
    logger.info(
        "[podcast_rerender] post %s: re-render sent back to review (approval reset to pending)",
        post_id,
    )
    await approvals._evaluate_and_notify(db, str(post_id), "podcast", file_path, site_config)
    return "pending"


async def restore_delivered(db: Any, post_id: str) -> bool:
    """A held re-render was rejected: put the delivered episode's row back.

    True when a snapshot was restored. False when the episode had no held
    re-render, in which case the rejection stands as an ordinary one.
    """
    row = await db.fetchrow(_RESTORE_SQL, str(post_id), _REJECTED_NOTE)
    if row is None:
        return False
    logger.info(
        "[podcast_rerender] post %s: re-render rejected, delivered episode restored", post_id,
    )
    return True


__all__ = [
    "DELIVERED_KEY",
    "drop_snapshot",
    "restore_delivered",
    "send_to_review",
    "snapshot_delivered",
]
