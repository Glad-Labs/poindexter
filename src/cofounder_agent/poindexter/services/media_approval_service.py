"""Media Approval Service — per-medium distribution gate.

Single source of truth for whether a generated podcast / video / short
is allowed to leave the operator's machine.

Workflow
========
1. Pipeline generates a post (no media yet)
2. Operator approves the post → post publishes immediately
3. Background jobs (or inline post-publish hooks) generate media
4. Each generated medium calls ``record_pending`` here, which inserts
   a ``status='pending'`` row in ``media_approvals``
5. Operator reviews + calls ``approve(post_id, medium)`` or
   ``reject(post_id, medium)`` (typically via ``poindexter media`` CLI)
6. Distribution paths (RSS feed query, YouTube publish adapter) call
   ``is_approved(post_id, medium)`` before exposing the media

Auto-approve tiers
==================
``record_pending`` checks three tiers in order; the first match wins:

**Tier 1 — manual opt-in** (per-niche-per-medium):
``niche.<slug>.media.<medium>.auto_approve = true``
When set, the row is inserted with ``status='approved'``,
``decided_by='auto:niche.<slug>'``. Operator flips this once they
unconditionally trust a niche/medium combo.

**Tier 2 — earned autonomy** (#531):
When ``media.gate2.earned_autonomy_enabled = true`` AND the last N
successfully-dispatched rows for the same (niche_slug, medium) were all
``dispatch_success=true`` (N = ``media.gate2.earned_autonomy_min_dispatches``,
default 5), the new medium is approved automatically with
``decided_by='auto:earned_autonomy:<niche_slug>'``. Observability: an
``audit_log`` finding (kind=``media_earned_autonomy_granted``) is emitted.

**Tier 3 — manual review** (default):
Row is inserted with ``status='pending'``; operator reviews via
``poindexter media pending``.

All tiers default to the conservative path (Tier 3) on any missing
setting or query error — explicit opt-in, no silent default per
``feedback_no_silent_defaults``.

**The quality eval is tier-independent.** Every tier runs
``_evaluate_and_notify``; only the Discord ping is tier-gated. It used to be
called from the Tier-3 branch alone, so flipping on a niche ``auto_approve``
or earned autonomy silently turned OFF podcast/video grading rather than just
the human review step — the file shipped with ``quality_score`` NULL and
Layer 1 never got to see it. Auto-approve is a statement about trusting
content judgment, not a licence to ship a 0-byte render: an auto-approved row
that fails Layer 1 is still overturned (``_LAYER1_REJECT_SQL``), while an
operator's decision is never overturned.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from poindexter.services.r2_upload_service import podcast_episode_key, video_episode_key
from poindexter.utils.exception_format import describe_exception
from poindexter.utils.findings import emit_finding  # noqa: E402 — audit observability

logger = logging.getLogger(__name__)


_VALID_MEDIA = frozenset({"podcast", "video", "video_short"})


class InvalidMediumError(ValueError):
    """Raised when a caller passes a medium not in ``_VALID_MEDIA``.

    Fail loud per ``feedback_no_silent_defaults`` — a typo'd medium
    silently dropping a generated podcast or video is exactly the
    silent-failure mode the operator playbook calls out.
    """


def _validate_medium(medium: str) -> None:
    if medium not in _VALID_MEDIA:
        raise InvalidMediumError(
            f"Unknown medium {medium!r}; expected one of "
            f"{sorted(_VALID_MEDIA)}",
        )


class UnknownRejectReasonError(ValueError):
    """A reject reason code that is not in the ``media_reject_reasons`` setting."""


#: The setting that lists the reject reasons (seeded in settings_defaults).
_REJECT_REASON_SETTING = "media_reject_reasons"


def parse_reject_reasons(raw: str | None) -> list[tuple[str, str]]:
    """``"voice=Voice; hook=Weak opening"`` → ``[("voice", "Voice"), ("hook", "Weak opening")]``.

    A pair without ``=`` uses its code as the label. Blank pairs and repeated
    codes are dropped (first wins). Codes are lower-cased.
    """
    reasons: list[tuple[str, str]] = []
    seen: set[str] = set()
    for part in (raw or "").split(";"):
        code, _, label = part.partition("=")
        code = code.strip().lower()
        if not code or code in seen:
            continue
        seen.add(code)
        reasons.append((code, label.strip() or code))
    return reasons


def reject_reasons(site_config: Any) -> list[tuple[str, str]]:
    """The configured reject reasons, as ``(code, label)`` in display order."""
    return parse_reject_reasons(site_config.get(_REJECT_REASON_SETTING, "") or "")


def _checked_reject_reason(reason: str | None, *, approved: bool, site_config: Any) -> str | None:
    """Normalise ``reason`` and refuse one the setting does not list.

    An approval never carries a reason. A reason needs a ``site_config`` to be
    checked against; without one it is refused rather than stored unchecked.
    """
    code = (reason or "").strip().lower() or None
    if code is None:
        return None
    if approved:
        raise UnknownRejectReasonError("a reject reason was given for an approval")
    if site_config is None:
        raise UnknownRejectReasonError(
            "a reject reason needs site_config to be checked against media_reject_reasons"
        )
    known = [c for c, _ in reject_reasons(site_config)]
    if code not in known:
        raise UnknownRejectReasonError(
            f"unknown reject reason {code!r}; media_reject_reasons lists: {', '.join(known) or '(none)'}"
        )
    return code


async def _niche_auto_approve_enabled(
    db: Any, post_id: str, medium: str,
) -> tuple[bool, str | None]:
    """Return ``(enabled, niche_slug)`` for the per-niche-per-medium
    auto-approve setting.

    Looks up the post's niche via the canonical
    ``posts.metadata->>'pipeline_task_id'`` → ``pipeline_tasks.niche_slug``
    seam (``posts`` has no ``niche_slug`` column — the niche lives on the
    source task), then reads ``niche.<slug>.media.<medium>.auto_approve``
    from app_settings. Missing setting → not enabled (the conservative
    default).

    ``db`` may be either an asyncpg Pool or Connection — both expose
    the same ``.fetchrow`` / ``.execute`` interface so we don't need
    to acquire a separate connection (which would deadlock if the
    caller already holds the pool's only free connection).
    """
    niche_row = await db.fetchrow(
        """
        SELECT pt.niche_slug
        FROM posts p
        LEFT JOIN pipeline_tasks pt
            ON pt.task_id = (p.metadata ->> 'pipeline_task_id')
        WHERE p.id = $1::uuid
        """,
        post_id,
    )
    if not niche_row or not niche_row["niche_slug"]:
        # No niche on the post (legacy data, dev_diary edge case) —
        # default to manual approval. Conservative + safe.
        return (False, None)
    niche_slug = str(niche_row["niche_slug"])

    setting_key = f"niche.{niche_slug}.media.{medium}.auto_approve"
    setting_row = await db.fetchrow(
        "SELECT value FROM app_settings WHERE key = $1 AND is_active = true",
        setting_key,
    )
    if not setting_row:
        return (False, niche_slug)

    # Match the app_settings convention: 'true' / '1' / 'yes' all
    # count as enabled, anything else (including empty string)
    # disables. Same shape as ``site_config.get_bool``.
    raw = str(setting_row["value"] or "").strip().lower()
    enabled = raw in {"true", "1", "yes", "on"}
    return (enabled, niche_slug)


async def _earned_autonomy_check(
    db: Any, niche_slug: str, medium: str,
) -> bool:
    """Return True iff the (niche_slug, medium) combo has earned autonomous
    Gate-2 approval based on its dispatch track record (#531).

    Reads the global master switch (``media.gate2.earned_autonomy_enabled``)
    and the consecutive-success threshold
    (``media.gate2.earned_autonomy_min_dispatches``; per-niche override
    ``niche.<slug>.media.<medium>.earned_autonomy_min_dispatches`` takes
    precedence when set).

    Returns ``False`` conservatively on any missing setting, insufficient
    history, or any failure in the recent dispatch record.
    """
    # Master switch — off by default, explicit opt-in.
    enabled_row = await db.fetchrow(
        "SELECT value FROM app_settings "
        "WHERE key = 'media.gate2.earned_autonomy_enabled' AND is_active = true",
    )
    if not enabled_row:
        return False
    raw = str(enabled_row["value"] or "").strip().lower()
    if raw not in ("true", "1", "yes", "on"):
        return False

    # Per-niche threshold override → global default.
    override_key = (
        f"niche.{niche_slug}.media.{medium}.earned_autonomy_min_dispatches"
    )
    threshold_row = await db.fetchrow(
        "SELECT value FROM app_settings WHERE key = $1 AND is_active = true",
        override_key,
    )
    if not threshold_row:
        threshold_row = await db.fetchrow(
            "SELECT value FROM app_settings "
            "WHERE key = 'media.gate2.earned_autonomy_min_dispatches' "
            "AND is_active = true",
        )

    try:
        min_dispatches = int(threshold_row["value"]) if threshold_row else 5
    except (TypeError, ValueError):
        min_dispatches = 5

    if min_dispatches <= 0:
        return False

    # Fetch the last N dispatched rows for this niche + medium.
    rows = await db.fetch(
        """
        SELECT ma.dispatch_success
        FROM media_approvals ma
        JOIN posts p ON p.id = ma.post_id
        JOIN pipeline_tasks pt
            ON pt.task_id = (p.metadata ->> 'pipeline_task_id')
        WHERE pt.niche_slug = $1
          AND ma.medium = $2
          AND ma.dispatched_at IS NOT NULL
        ORDER BY ma.dispatched_at DESC
        LIMIT $3
        """,
        niche_slug, medium, min_dispatches,
    )

    if len(rows) < min_dispatches:
        return False  # Not enough history yet — conservative.

    return all(r["dispatch_success"] is True for r in rows)


async def record_pending(
    db: Any, post_id: str, medium: str, *, file_path: str | None = None,
    site_config: Any = None,
) -> str:
    """Insert a row for a freshly generated medium.

    Returns the resulting ``status`` (``'pending'`` or ``'approved'``
    if any auto-approve tier fired). Idempotent via ``ON CONFLICT DO NOTHING``
    on the ``(post_id, medium)`` PK — re-generation events don't
    clobber prior decisions.

    Call this from the generation path (backfill jobs + inline
    post-publish hooks) as soon as the media file is on disk.

    ``file_path`` (poindexter#816): the on-disk asset path (or an R2
    URL — ffprobe reads both). When the row lands ``pending`` and has
    never been quality-evaluated, the Layer-1 eval
    (``media_quality_service.evaluate_*``) runs on it — populating
    ``quality_score`` / ``quality_signals``, auto-rejecting obvious
    garbage (``decided_by='auto:layer1'``), and firing the
    ``notify_pending_for_review`` Discord ping on pass. Without a
    path the eval is skipped but the ping still fires, so a pending
    medium is never seeded silently. Seeding this at the choke point
    (rather than each caller) is deliberate: the original #648 chain
    died because its callers were retired (#1460) and the replacement
    seeders never re-attached the eval.

    ``db`` accepts either an asyncpg Pool or Connection.
    """
    _validate_medium(medium)

    auto_enabled, niche_slug = await _niche_auto_approve_enabled(
        db, post_id, medium,
    )

    # Tier 1: per-niche manual opt-in.
    if auto_enabled:
        await db.execute(
            """
            INSERT INTO media_approvals
                (post_id, medium, status, decided_at, decided_by)
            VALUES ($1::uuid, $2, 'approved', now(), $3)
            ON CONFLICT (post_id, medium) DO NOTHING
            """,
            post_id, medium, f"auto:niche.{niche_slug}",
        )
        logger.info(
            "[media_approval] tier-1 auto-approved %s for post %s (niche=%s)",
            medium, post_id, niche_slug,
        )
        # Grade it anyway — auto-approve skips the operator, not the checks.
        await _evaluate_and_notify(db, post_id, medium, file_path, site_config)
        return "approved"

    # Tier 2: earned autonomy (#531) — only when niche is known.
    if niche_slug and await _earned_autonomy_check(db, niche_slug, medium):
        decided_by = f"auto:earned_autonomy:{niche_slug}"
        await db.execute(
            """
            INSERT INTO media_approvals
                (post_id, medium, status, decided_at, decided_by)
            VALUES ($1::uuid, $2, 'approved', now(), $3)
            ON CONFLICT (post_id, medium) DO NOTHING
            """,
            post_id, medium, decided_by,
        )
        logger.info(
            "[media_approval] tier-2 earned-autonomy approved %s for post %s "
            "(niche=%s, decided_by=%s)",
            medium, post_id, niche_slug, decided_by,
        )
        # Observability: emit a finding so Grafana / findings-dispatcher can see
        # when autonomy is exercised (audit trail, not an alert).
        emit_finding(
            source="media_approval",
            kind="media_earned_autonomy_granted",
            title=(
                f"Earned-autonomy Gate-2 approved: {medium} for "
                f"niche={niche_slug}"
            ),
            body=(
                f"post {post_id}: Gate-2 approval bypassed via earned-autonomy "
                f"track record (niche={niche_slug}, medium={medium}). "
                f"decided_by={decided_by}."
            ),
            severity="info",
            dedup_key=f"media_earned_autonomy:{post_id}:{medium}",
            extra={
                "post_id": post_id,
                "niche_slug": niche_slug,
                "medium": medium,
            },
        )
        # Grade it anyway — earned autonomy skips the operator, not the checks.
        await _evaluate_and_notify(db, post_id, medium, file_path, site_config)
        return "approved"

    # Tier 3: manual review.
    await db.execute(
        """
        INSERT INTO media_approvals (post_id, medium, status)
        VALUES ($1::uuid, $2, 'pending')
        ON CONFLICT (post_id, medium) DO NOTHING
        """,
        post_id, medium,
    )
    logger.info(
        "[media_approval] pending: %s for post %s (awaiting operator)",
        medium, post_id,
    )
    await _evaluate_and_notify(db, post_id, medium, file_path, site_config)
    return "pending"


async def record_pending_standalone(
    db: Any, task_id: str, medium: str, *, file_path: str | None = None,
    site_config: Any = None,
) -> str:
    """Seed the review row for a video that has no blog post (poindexter#1140).

    A creative-studio cartoon is the whole piece, not media for an article, so
    no post ever exists to key its row on. The row is keyed on the pipeline
    task instead (``task_id`` set, ``post_id`` NULL); its ``subject_id`` is the
    task id, which is the id every other function here takes in place of a
    post id.

    Always manual review. Both auto-approve tiers trust a niche's track record
    with the media of its articles, and that record says nothing about a
    cartoon. The quality eval and the review ping run exactly as for a post.
    Idempotent, like ``record_pending``.
    """
    _validate_medium(medium)
    task_id = str(task_id)
    await db.execute(
        """
        INSERT INTO media_approvals (task_id, medium, status)
        VALUES ($1, $2, 'pending')
        ON CONFLICT (subject_id, medium) DO NOTHING
        """,
        task_id, medium,
    )
    logger.info(
        "[media_approval] pending: standalone %s for task %s (awaiting operator)",
        medium, task_id,
    )
    await _evaluate_and_notify(db, task_id, medium, file_path, site_config)
    return "pending"


async def _evaluate_and_notify(
    db: Any, post_id: str, medium: str, file_path: str | None,
    site_config: Any = None,
) -> None:
    """Quality eval + operator ping for a freshly seeded row (#816).

    Additive — a failure here MUST NOT fail the seed (the gate row is already
    inserted), so everything is wrapped and swallowed.

    Runs on EVERY approval tier, not just Tier 3. Gating it on
    ``status == 'pending'`` meant a niche ``auto_approve`` or an earned-autonomy
    grant silently disabled grading for that niche instead of only skipping the
    human step, so the medium shipped with no Layer-1 checks and no semantic
    score at all.

    Skips when the row is missing (insert raced/failed), when a HUMAN already
    decided it (never re-judge or clobber an operator's call — an ``auto:*``
    decision is still fair game, since the eval is what auto-approval was
    trusting in the first place), or when it was already evaluated
    (``quality_evaluated_at`` set — re-seed events don't re-run ffprobe or
    re-ping Discord).

    With a ``file_path`` the eval owns the ping (it fires
    ``notify_pending_for_review`` on pass and stays silent on
    auto-reject). Without one — e.g. a reconciliation stamp that only
    knows the R2 URL failed to resolve a local render — the ping fires
    directly so the pending row still surfaces in Discord; the quality
    columns stay NULL rather than fabricating signals
    (``feedback_no_dummy_data``).
    """
    try:
        row = await db.fetchrow(
            """
            SELECT status, decided_by, quality_evaluated_at FROM media_approvals
            WHERE subject_id = $1 AND medium = $2
            """,
            str(post_id), medium,
        )
        if row is None:
            return
        # A human decision is final; an auto decision is exactly what this
        # eval underwrites, so it stays eligible.
        # .get() (asyncpg Record supports it) — decided_by is NULL on a
        # pending row, and a KeyError here would be swallowed by the outer
        # except and silently disable grading, which is the exact failure
        # class this change exists to remove.
        decided_by = str(row.get("decided_by") or "")
        human_decided = (
            row["status"] != "pending" and not decided_by.startswith("auto:")
        )
        if human_decided:
            return
        if row["quality_evaluated_at"] is not None:
            return

        if file_path:
            # Lazy import — media_quality_service lazy-imports this module
            # for its notify hook; a top-level import here would close the
            # cycle eagerly.
            from poindexter.services import media_quality_service

            if medium == "podcast":
                await media_quality_service.evaluate_podcast(
                    db, post_id, file_path, site_config=site_config,
                )
            else:
                await media_quality_service.evaluate_video(
                    db, post_id, file_path, medium=medium,
                    site_config=site_config,
                )
        else:
            await notify_pending_for_review(db, post_id, medium)
    except Exception as e:  # noqa: BLE001 — additive; the seed must stand
        logger.warning(
            "[media_approval] quality eval/notify failed for %s/%s: %s",
            medium, post_id[:8], e,
        )


async def notify_pending_for_review(
    db: Any, post_id: str, medium: str,
) -> bool:
    """Ping Discord ops that a new medium has Layer 1 signals + needs review.

    Called by ``media_quality_service.evaluate_*`` after the quality
    eval has populated ``quality_score`` / ``quality_signals`` /
    ``quality_evaluated_at`` on the row. Pure observability — failure
    here MUST NOT roll back the eval or the gate, so the helper wraps
    its own dispatch in ``try/except``.

    Skips when:
    - The row was already auto-approved (niche fast path) — operator
      doesn't need to act, Discord notification would be noise.
    - The row was auto-rejected by Layer 1 — same reason; the file
      will never reach the public surface and the operator can find
      it via ``poindexter media pending`` if they want to inspect.
    - The row is missing (race: notify called before record_pending
      landed). The conservative default is to skip; the next
      generation pass will trip the notification.

    Returns ``True`` when a notification was dispatched, ``False`` when
    it was skipped (any reason: status not pending, row missing,
    notification disabled).

    Medium-approval is ROUTINE traffic per
    ``feedback_telegram_vs_discord`` — Discord only, never Telegram.
    """
    _validate_medium(medium)

    # Discord notification is opt-in via app_settings — defaults to
    # ENABLED so the first time the operator generates a podcast they
    # see the ping in Discord without flipping a switch first. They
    # can turn it off if it becomes noise.
    enabled_row = await db.fetchrow(
        "SELECT value FROM app_settings "
        "WHERE key = 'media_approval_discord_notify_enabled' "
        "AND is_active = true",
    )
    if enabled_row:
        raw = str(enabled_row["value"] or "").strip().lower()
        if raw not in ("true", "1", "yes", "on", ""):
            return False

    row = await db.fetchrow(
        """
        SELECT
            ma.status,
            ma.quality_score,
            ma.quality_signals,
            ma.post_id IS NULL AS standalone,
            COALESCE(p.title, sa.title) AS title,
            p.slug
        FROM media_approvals ma
        LEFT JOIN posts p ON p.id = ma.post_id
        LEFT JOIN LATERAL (
            SELECT mas.title FROM media_assets mas
             WHERE ma.post_id IS NULL AND mas.task_id = ma.task_id
               AND mas.type = ma.medium
             ORDER BY mas.created_at DESC LIMIT 1
        ) sa ON true
        WHERE ma.subject_id = $1 AND ma.medium = $2
        """,
        str(post_id), medium,
    )
    if row is None:
        logger.debug(
            "[media_approval] notify skipped — no row for post=%s medium=%s",
            post_id[:8], medium,
        )
        return False

    if row["status"] != "pending":
        # Auto-approved (niche fast path) OR auto-rejected (Layer 1).
        # Either way, the operator doesn't have a pending decision —
        # no notification needed.
        logger.debug(
            "[media_approval] notify skipped — status=%s for post=%s medium=%s",
            row["status"], post_id[:8], medium,
        )
        return False

    signals_raw = row.get("quality_signals")
    signals: dict[str, Any] = {}
    if isinstance(signals_raw, str):
        try:
            signals = json.loads(signals_raw)
        except (json.JSONDecodeError, TypeError):
            signals = {}
    elif isinstance(signals_raw, dict):
        signals = signals_raw

    score = row.get("quality_score")
    dur = signals.get("duration_seconds")
    sil = signals.get("silence_ratio")
    size = signals.get("file_size_bytes")
    title = (row.get("title") or "(untitled)")[:80]
    post_id_short = post_id[:8]

    # quality_score is 0-100 (spec 2026-07-09) — render as a whole number.
    # A NULL score is "nothing graded this on content", NOT "scored zero", and
    # the operator has to be able to tell those apart at a glance — so the
    # Layer-2 status rides along whenever the number is missing.
    score_str = f"{float(score):.0f}" if score is not None else "—"
    if score is None:
        why = signals.get("layer2_unavailable_reason") or signals.get(
            "layer2_status",
        ) or "not evaluated"
        score_str = f"— (ungraded: {why})"
    dur_str = f"{dur:.0f}s" if dur is not None else "—"
    sil_str = f"{sil:.0%}" if sil is not None else "—"
    size_str = f"{int(size) // 1024}KB" if size is not None else "—"

    medium_emoji = {"podcast": "\U0001F3A7", "video": "\U0001F3AC", "video_short": "\U0001F39E"}
    emoji = medium_emoji.get(medium, "\U0001F3AC")

    # A standalone video (poindexter#1140) has no post; its id is its task.
    subject = "standalone" if row.get("standalone") else "post"
    message = (
        f"{emoji} New {medium} awaiting approval\n"
        f"{subject}: {post_id_short} — {title}\n"
        f"quality: score={score_str}  duration={dur_str}  "
        f"silence={sil_str}  size={size_str}\n"
        f"review: poindexter media pending --medium {medium}\n"
        f"preview: poindexter media open {post_id_short} {medium}"
    )

    try:
        # Lazy-import to avoid pulling the integrations framework into
        # the approval service's import path (keeps the test surface
        # small + lets callers mock notify_operator at one seam).
        from poindexter.services.integrations.operator_notify import notify_operator

        await notify_operator(message, critical=False)
        logger.info(
            "[media_approval] notified ops: %s pending for post %s",
            medium, post_id_short,
        )
        return True
    except Exception as e:  # noqa: BLE001
        # Pure observability — never bubble a notification failure up
        # into the eval / approval path. Matt explicitly called this
        # out in the task spec.
        logger.warning(
            "[media_approval] Discord notify failed for %s/%s: %s",
            medium, post_id_short, e,
        )
        return False


async def is_approved(db: Any, post_id: str, medium: str) -> bool:
    """Return True iff the row exists AND status is ``'approved'``.

    Distribution paths (RSS feed query, YouTube publish adapter) call
    this before exposing the media. Missing row → not approved —
    means generation never reached ``record_pending`` (race) or the
    medium isn't in the post's niche policy (shouldn't have been
    generated in the first place).

    ``db`` accepts either an asyncpg Pool or Connection.
    """
    _validate_medium(medium)
    row = await db.fetchrow(
        """
        SELECT status FROM media_approvals
        WHERE subject_id = $1 AND medium = $2
        """,
        str(post_id), medium,
    )
    return bool(row and row["status"] == "approved")


async def decide(
    db: Any,
    post_id: str,
    medium: str,
    *,
    approved: bool,
    decided_by: str,
    notes: str | None = None,
    site_config: Any = None,
    reason: str | None = None,
) -> None:
    """Operator decision — set status to ``approved`` or ``rejected``.

    ``reason`` is why a rejection was made: a code from the
    ``media_reject_reasons`` setting, stored in ``reject_reason`` next to the
    free-text ``notes``. An unknown code raises
    :class:`UnknownRejectReasonError` before anything is written. Optional, so
    older callers keep working, but every operator surface asks for one: until
    2026-10-18 no rejection said why, and the media grade had nothing to be
    checked against.

    ``decided_by`` should be the operator identity (``operator:<user>``
    in production). Tests + CLI default to ``operator:cli`` /
    ``operator:test`` so the provenance still records the surface.

    Raises ``ValueError`` if the row doesn't exist — the operator is
    deciding on something that was never generated. Fail loud per
    ``feedback_no_silent_defaults``; a silent INSERT-on-decide would
    let an operator pre-approve a not-yet-generated medium, which
    bypasses the whole gate.

    When a ``site_config`` is supplied, the matching R2 RSS feed is rebuilt
    after EVERY decision (non-fatal), because a decision in either
    direction can change what the feed lists: an approve adds the item to
    ``podcast/feed.xml`` / ``video/feed.xml``, and rejecting an item that
    was already approved takes it back out. Both then reach Apple / Spotify
    / the video feed right away instead of waiting for the
    ``media_feed_reconciliation`` watchdog (up to 15 min). The watchdog
    also reports every removal it converges as a missed upstream rebuild
    (``media_feed_drift``), which is wrong when the operator removed the
    item on purpose. Rebuilds used to run on approve only, so every reject
    of an approved item was left for the watchdog (poindexter#1088).

    A decision that can't change the feed (pending → rejected) re-renders
    and re-uploads an identical feed. That is cheap at operator pace, and it
    makes re-issuing a decision a retry for a rebuild that failed.
    ``video_short`` has no RSS surface, so its decisions rebuild nothing.
    Callers without a ``site_config`` (jobs, tests, legacy call sites) skip
    the rebuild; the watchdog still converges the feed, just not instantly
    (``feedback_backcompat_now_required``).

    ``db`` accepts either an asyncpg Pool or Connection. The rebuild renders
    the feed through the worker's feed route on its own connection, so it
    sees this decision only once it is committed: pass a pool or an
    autocommit connection, not one inside an open transaction.
    """
    _validate_medium(medium)
    new_status = "approved" if approved else "rejected"
    reject_reason = _checked_reject_reason(reason, approved=approved, site_config=site_config)

    row = await db.fetchrow(
        """
        UPDATE media_approvals
        SET status = $3, decided_at = now(),
            decided_by = $4, notes = $5, reject_reason = $6
        WHERE subject_id = $1 AND medium = $2
        RETURNING status
        """,
        str(post_id), medium, new_status, decided_by, notes, reject_reason,
    )
    if row is None:
        raise ValueError(
            f"No media_approvals row for post={post_id!r} medium={medium!r}; "
            f"the medium hasn't been generated yet — decide() can't "
            f"pre-approve un-generated media.",
        )
    logger.info(
        "[media_approval] %s by %s: %s for post %s%s",
        new_status, decided_by, medium, post_id,
        f" (reason: {reject_reason})" if reject_reason else "",
    )

    # Rejecting a re-render of a delivered podcast episode rejects the new
    # file, not the episode: the row goes back to the delivered facts and the
    # approval to approved-and-dispatched (services/podcast_rerender.py). The
    # rejection stays readable in decided_by / notes / reject_reason. Not
    # swallowed: a failed restore would leave the delivered episode marked
    # rejected, and the caller has to know.
    if medium == "podcast" and not approved:
        from poindexter.services import podcast_rerender

        await podcast_rerender.restore_delivered(db, str(post_id))

    # Propagate the decision to the published feed now, in both directions
    # (see the docstring for why a reject needs it as much as an approve).
    #
    # A reject shrinks the feed, and the feed has a shrink guard
    # (media_feed_reconcile_max_shrink, default 5). This goes through
    # rebuild_feed_for_medium rather than reconcile_feed on purpose:
    # - Both paths apply the same guard (_shrink_guard_verdict), so a render
    #   that collapsed on a DB error is refused here exactly as the watchdog
    #   would refuse it. reconcile_feed would add no protection.
    # - The rebuild escalates a refusal itself (media_feed_render_collapse).
    #   reconcile_feed only returns a verdict and leaves the finding to its
    #   caller, the watchdog.
    # - rebuild_feed_for_medium treats video_short as a no-op. reconcile_feed
    #   raises for it, since there it would be a programming error.
    # - Rebuilding per decision is what keeps a deliberate removal under the
    #   guard: each reject shrinks the feed by one. Left to the watchdog,
    #   more than max_shrink rejects between two passes look the same as a
    #   collapsed render. Every pass then refuses the shrink (and pages as
    #   media_feed_render_collapse) while the rejected items stay live.
    #
    # Non-fatal: the decision is already committed above, so a rebuild
    # failure must not bubble. The watchdog converges whatever this misses.
    if site_config is not None:
        try:
            from poindexter.services.media_feed_rebuild import rebuild_feed_for_medium

            await rebuild_feed_for_medium(site_config, medium)
        except Exception as e:  # noqa: BLE001 — feed rebuild is additive
            logger.warning(
                "[media_approval] feed rebuild after %s was %s for post %s "
                "failed (non-fatal): %s",
                medium, new_status, post_id, describe_exception(e),
            )


async def record_dispatched(
    db: Any, post_id: str, medium: str, *, success: bool,
) -> None:
    """Stamp a dispatch attempt on the media_approvals row.

    ``dispatched_at`` is set to ``now()`` on the first successful call;
    subsequent calls update ``dispatch_success`` but leave the original
    timestamp intact (the column records when the FIRST successful
    delivery happened, not the most recent attempt).

    ``success=False`` records the failed attempt so operators can see
    retry history, but does NOT set ``dispatched_at`` — the row remains
    eligible for re-dispatch on the next media_distribute cycle.
    """
    _validate_medium(medium)
    if success:
        await db.execute(
            """
            UPDATE media_approvals
               SET dispatched_at    = COALESCE(dispatched_at, now()),
                   dispatch_success = true
             WHERE subject_id = $1 AND medium = $2
            """,
            str(post_id), medium,
        )
    else:
        await db.execute(
            """
            UPDATE media_approvals
               SET dispatch_success = false
             WHERE subject_id = $1 AND medium = $2
            """,
            str(post_id), medium,
        )
    logger.info(
        "[media_approval] dispatch %s: %s for post %s",
        "OK" if success else "FAILED", medium, post_id,
    )


async def list_approved_undispatched(
    db: Any, *, medium: str | None = None, limit: int = 100,
) -> list[dict[str, Any]]:
    """Return approved rows that have never been successfully dispatched.

    Used by media_distribute to find videos approved before dispatch
    tracking was introduced (poindexter#558), or for any retry pass
    on transiently-failed uploads.

    Excludes ``decided_by LIKE '%grandfather%'`` rows. Grandfathering blesses
    already-live media as ``approved`` so a newly-gated RSS feed keeps showing
    it (``is_approved`` / the feed query rightly KEEP those rows) — but the
    media is already distributed, so the *upload* dispatchers must never queue
    it. Conflating the two re-uploaded 9 videos to YouTube on 2026-06-15
    (glad-labs-stack#1596); this exclusion is defense-in-depth against a future
    grandfather migration that forgets to stamp ``dispatched_at`` at insert.
    NULL-safe via COALESCE so operator rows with a NULL ``decided_by`` dispatch.
    """
    if medium is not None:
        _validate_medium(medium)
    rows = await db.fetch(
        """
        SELECT
            ma.post_id::text AS post_id,
            ma.medium,
            p.title,
            p.content,
            p.excerpt,
            p.seo_keywords,
            p.slug
        FROM media_approvals ma
        JOIN posts p ON p.id = ma.post_id
        WHERE ma.status = 'approved'
          AND ma.dispatched_at IS NULL
          AND COALESCE(ma.decided_by, '') NOT LIKE '%grandfather%'
          AND ($1::text IS NULL OR ma.medium = $1)
        ORDER BY ma.created_at ASC
        LIMIT $2
        """,
        medium, limit,
    )
    return [dict(r) for r in rows]


async def list_pending(
    db: Any, *, medium: str | None = None, limit: int = 50, site_config: Any = None,
) -> list[dict[str, Any]]:
    """Operator listing — pending media awaiting review.

    ``medium`` filter is optional (None = all media). Joined with
    ``posts`` so the operator sees the post title in the listing
    rather than just a uuid.

    A standalone video (poindexter#1140) has no post: its ``post_id`` is
    None, ``standalone`` is true, and its title is the one ``media.persist``
    stored on the asset (else the task's topic). ``subject_id`` is the id to
    decide, preview or open either kind by.

    A Short also carries its reviewed YouTube package
    (``services/short_package.py``): ``youtube_title`` as it will upload
    (composed with ``site_config``, so the suffix is the configured one) and
    ``youtube_description``, its opening lines. Both are None when it has no
    package, and the upload then uses the narration-derived title.

    ``db`` accepts either an asyncpg Pool or Connection.
    """
    if medium is not None:
        _validate_medium(medium)

    rows = await db.fetch(
        """
        SELECT
            ma.subject_id,
            ma.post_id::text AS post_id,
            ma.task_id,
            ma.post_id IS NULL AS standalone,
            ma.medium,
            ma.created_at,
            ma.quality_score,
            ma.quality_signals,
            ma.quality_evaluated_at,
            COALESCE(p.title, sa.title, pt.topic) AS title,
            p.slug,
            pkg.youtube_package
        FROM media_approvals ma
        LEFT JOIN posts p ON p.id = ma.post_id
        LEFT JOIN pipeline_tasks pt
               ON ma.post_id IS NULL AND pt.task_id = ma.task_id
        LEFT JOIN LATERAL (
            SELECT mas.title FROM media_assets mas
             WHERE ma.post_id IS NULL AND mas.task_id = ma.task_id
               AND mas.type = ma.medium AND COALESCE(mas.title, '') <> ''
             ORDER BY mas.created_at DESC LIMIT 1
        ) sa ON true
        LEFT JOIN LATERAL (
            SELECT mas.metadata -> 'youtube_package' AS youtube_package FROM media_assets mas
             WHERE ma.medium = 'video_short' AND mas.type = 'video_short'
               AND (mas.post_id = ma.post_id
                    OR mas.task_id::text = COALESCE(ma.task_id::text, p.metadata->>'pipeline_task_id'))
             ORDER BY mas.created_at DESC LIMIT 1
        ) pkg ON true
        WHERE ma.status = 'pending'
          AND ($1::text IS NULL OR ma.medium = $1)
        ORDER BY ma.created_at DESC
        LIMIT $2
        """,
        medium, limit,
    )
    return [_with_short_package(dict(r), site_config) for r in rows]


def _with_short_package(row: dict[str, Any], site_config: Any) -> dict[str, Any]:
    """Replace the raw ``youtube_package`` column with the reviewable title + lead."""
    from poindexter.services.jobs.youtube_payload import _build_youtube_title
    from poindexter.services.short_package import ShortPackage

    raw = row.pop("youtube_package", None)
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = None
    package = ShortPackage.from_metadata(raw)
    if package is not None and package.title:
        row["youtube_title"] = _build_youtube_title(
            row.get("title") or "", shorts=True, site_config=site_config, hook=package.title,
        )
    if package is not None and package.description:
        row["youtube_description"] = package.description
    return row


async def get_asset_storage_path(
    db: Any, post_id: str, medium: str,
) -> str | None:
    """Return the canonical ``storage_path`` for the most-recent asset of
    ``medium`` type belonging to ``post_id``, or ``None`` when no row exists.

    ``post_id`` is a review subject: a post id, or the task id of a
    standalone video (poindexter#1140), whose asset never gets a post.

    Used by the ``poindexter media open`` CLI to resolve the on-disk path
    without coupling the transport layer to raw SQL.

    ``db`` accepts either an asyncpg Pool or Connection.
    """
    row = await db.fetchrow(
        """
        SELECT storage_path
          FROM media_assets
         WHERE (post_id::text = $1 OR (post_id IS NULL AND task_id = $1))
           AND type = $2
           AND COALESCE(storage_path, '') <> ''
         ORDER BY created_at DESC
         LIMIT 1
        """,
        str(post_id),
        medium,
    )
    return row["storage_path"] if row is not None else None


#: The thumbnail asset each reviewable medium uploads with.
_THUMBNAIL_TYPE_BY_MEDIUM = {"video": "video_thumbnail", "video_short": "video_short_thumbnail"}


async def get_thumbnail_storage_path(db: Any, post_id: str, medium: str = "video") -> str | None:
    """The composed YouTube thumbnail for ``post_id``'s long video (or Short), or ``None``.

    ``medium`` ``video_short`` returns the Short's vertical thumbnail; any
    medium without one returns ``None``.

    The ``video_thumbnail`` row is written at render time, when the post may
    not exist yet, so it is matched by ``post_id`` OR by the post's
    ``pipeline_task_id``. Reviewed beside the video in the approval drawer:
    the thumbnail is public the moment the video is, so it is approved with it.
    """
    asset_type = _THUMBNAIL_TYPE_BY_MEDIUM.get(medium)
    if asset_type is None:
        return None
    row = await db.fetchrow(
        """
        SELECT ma.storage_path
          FROM media_assets ma
         WHERE ma.type = $2
           AND COALESCE(ma.storage_path, '') <> ''
           AND (
                ma.post_id::text = $1
             -- a standalone video's subject is its task (poindexter#1140)
             OR ma.task_id::text = $1
             OR ma.task_id::text = (
                    SELECT p.metadata->>'pipeline_task_id' FROM posts p WHERE p.id::text = $1
                )
           )
         ORDER BY ma.created_at DESC
         LIMIT 1
        """,
        str(post_id), asset_type,
    )
    return row["storage_path"] if row is not None else None


async def get_preview_media(
    db: Any,
    *,
    site_config: Any,
    post_id: str | None = None,
    task_id: str | None = None,
) -> dict[str, str | None]:
    """The podcast and long-form video a draft preview can show.

    Returns ``{medium: url}``, with a key for ``podcast`` / ``video`` when an
    asset of that type is recorded (with a URL or a local file). The value is
    the URL of the copy the RSS feed publishes, or ``None`` when there is none.

    Backs both branches of ``routes/cms_routes.py::preview_post``: a legacy
    post carrying ``posts.preview_token`` (pass ``post_id``), and a pipeline
    task carrying the token in its metadata (pass ``task_id``). Either key is
    followed across the ``posts.metadata->>'pipeline_task_id'`` seam. A render
    is recorded against its task, with ``post_id`` NULL until the distribute
    jobs link it; pre-cutover rows carry only the post.

    Only an approved medium has a URL, by the feed's own rule: the stamped
    ``media_assets.url``, else the delivery key under ``storage_public_url``
    (26 approved podcast rows had no URL on 2026-09-28; see
    Glad-Labs/poindexter#1090). Either way the preview plays the file the feed
    serves. A pending or rejected medium has no public copy, so the preview
    shows that it exists and plays nothing; Gate 2 decides whether it leaves
    the machine.
    The preview used to build both URLs from post-keyed file names, which match
    no render since the task-keyed cutover (Glad-Labs/poindexter#1089).

    ``db`` accepts either an asyncpg Pool or Connection.
    """
    if not post_id and not task_id:
        return {}
    rows = await db.fetch(
        """
        SELECT ma.type, ma.post_id::text AS post_id, ma.url,
               apr.status AS approval
          FROM media_assets ma
          LEFT JOIN media_approvals apr
                 ON apr.post_id = ma.post_id AND apr.medium = ma.type
         WHERE ma.type IN ('podcast', 'video')
           AND (COALESCE(ma.url, '') <> '' OR COALESCE(ma.storage_path, '') <> '')
           AND (
                ma.post_id = $1::uuid
             OR ma.task_id = $2::text
             OR ma.task_id = (
                    SELECT p.metadata->>'pipeline_task_id' FROM posts p WHERE p.id = $1::uuid
                )
             OR ma.post_id IN (
                    SELECT p.id FROM posts p WHERE p.metadata->>'pipeline_task_id' = $2::text
                )
           )
         ORDER BY ma.created_at DESC NULLS LAST
        """,
        post_id,
        task_id,
    )
    base = (site_config.get("storage_public_url", "") or "").rstrip("/")
    cdn_version = site_config.get("podcast_cdn_version", "v2")
    media: dict[str, str | None] = {}
    for row in rows:  # newest first, so the newest approved asset wins
        medium = row["type"]
        media.setdefault(medium, None)
        if media[medium] is None and row["approval"] == "approved":
            media[medium] = _feed_url(
                medium, row["post_id"], row["url"],
                base=base, cdn_version=cdn_version,
            )
    return media


def _feed_url(
    medium: str, post_id: str | None, url: str | None, *, base: str, cdn_version: str,
) -> str | None:
    """The URL the RSS feed gives an approved asset: its stamped ``url``, else
    the delivery key under ``base``. ``None`` when neither can be formed."""
    if url:
        return url
    if not base or not post_id:
        return None
    if medium == "podcast":
        return f"{base}/{podcast_episode_key(post_id, cdn_version)}"
    return f"{base}/{video_episode_key(post_id)}"
