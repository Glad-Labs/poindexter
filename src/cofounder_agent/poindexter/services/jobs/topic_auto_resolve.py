"""TopicAutoResolveJob — auto-rank + auto-resolve open topic_batches.

Closes the gap between topic discovery (which runs automatically via the
niche sweep) and pipeline kickoff (which previously required the operator
to manually run ``poindexter topics rank-batch`` + ``resolve-batch``).

In the niche-aware operator flow (the only flow since the Gen-1
TopicDiscovery retirement, poindexter#812 b3), open topic_batches
accumulate candidates but nothing promotes them into ``content_tasks``. As of 2026-05-12 the pipeline went dark for 2+
days because the operator (Matt) didn't have time to run the CLI flow.

This job runs on a schedule, scans for OPEN batches with candidates, and:
  1. Copies ``rank_in_batch`` → ``operator_rank`` (the candidates were
     already LLM-ranked at discovery time; the score-based order is
     what an operator would replicate manually anyway).
  2. Calls :meth:`TopicBatchService.resolve_batch` which promotes the
     rank-1 candidate into the content pipeline.
  3. Writes an ``audit_log`` row tagged ``topic_auto_resolved`` so the
     operator can see what ran without them.

## Master switch + safety rails

- **``topic_auto_resolve_enabled``** — seeded ``true`` by the baseline, so
  a fresh install produces content without anyone ranking batches by hand.
  With no row at all the job reads it as off. Operators who want to review
  candidates before they go live set it to ``false``.
- **Queue full**: respects ``pipeline_throttle.is_queue_full``. Won't
  stuff more tasks behind a full HITL approval gate.
- **Per-cycle cap**: ``topic_auto_resolve_max_per_cycle`` (default 1)
  limits how many batches resolve per run, so a backlog doesn't all
  fire at once.
- **Niche cooldown**: ``topic_auto_resolve_niche_cooldown_hours``
  (default 12) — at most one resolve per niche per window.

## Schedule

Default cron ``0 */2 * * *`` (every 2 hours). The job is cheap when
there's nothing to resolve (one indexed query); the work only fires
when an open batch with candidates is waiting.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from poindexter.plugins.job import JobResult
from poindexter.services.settings_read_sink import record_read
from poindexter.utils.exception_format import describe_exception

logger = logging.getLogger(__name__)


_DEFAULT_MAX_PER_CYCLE = 1
_DEFAULT_NICHE_COOLDOWN_HOURS = 12


class TopicAutoResolveJob:
    name = "topic_auto_resolve"
    description = (
        "Auto-rank + auto-resolve open topic_batches → content_tasks "
        "when the operator-driven CLI flow isn't being run manually"
    )
    # Every 2 hours. Cheap no-op when there's nothing to do.
    schedule = "0 */2 * * *"
    idempotent = True

    async def run(self, pool: Any, config: dict[str, Any]) -> JobResult:
        # ---- Master switch ----
        enabled = await _read_bool_setting(
            pool, "topic_auto_resolve_enabled", False,
        )
        if not enabled:
            return JobResult(
                ok=True,
                detail="disabled (set topic_auto_resolve_enabled=true to opt in)",
                changes_made=0,
            )

        # ---- Queue throttle ----
        # Don't stuff more tasks behind a full approval queue. Reuses the
        # same gate the legacy idle_worker topic-discovery path uses.
        # site_config MUST be passed: the bare `is_queue_full(pool)` call
        # silently fell back to the hardcoded max_approval_queue=3 while the
        # operator's DB value was 100 — every review backlog of ≥3 posts
        # then wedged the niche sweeps behind a phantom "queue full (3/3)"
        # for months (found by the 2026-07-25 alarm audit; the recurring
        # topic_batch_stuck pages were this).
        try:
            from poindexter.services.pipeline_throttle import is_queue_full
            full, queue_size, queue_limit = await is_queue_full(
                pool, site_config=config.get("_site_config"),
            )
            if full:
                return JobResult(
                    ok=True,
                    detail=(
                        f"queue full ({queue_size}/{queue_limit}); "
                        f"deferring auto-resolve until operator clears queue"
                    ),
                    changes_made=0,
                )
        except Exception as exc:
            # Non-fatal: if the throttle check fails we still run.
            # The downstream resolve_batch will fail loud if the task
            # row insertion has its own conflict.
            logger.warning(
                "[topic_auto_resolve] queue throttle check failed: %s — proceeding anyway",
                describe_exception(exc),
            )

        max_per_cycle = int(
            config.get("max_per_cycle")
            or await _read_int_setting(
                pool, "topic_auto_resolve_max_per_cycle", _DEFAULT_MAX_PER_CYCLE,
            )
            or _DEFAULT_MAX_PER_CYCLE
        )
        niche_cooldown_hours = int(
            config.get("niche_cooldown_hours")
            or await _read_int_setting(
                pool,
                "topic_auto_resolve_niche_cooldown_hours",
                _DEFAULT_NICHE_COOLDOWN_HOURS,
            )
            or _DEFAULT_NICHE_COOLDOWN_HOURS
        )

        # ---- Find candidates ----
        # Pull open, non-expired batches with at least one candidate in
        # EITHER candidate table, plus the time of the most-recent
        # ``topic_auto_resolved`` audit_log row per niche so we can enforce
        # the per-niche cooldown. ``picked_candidate_id`` is NULL on open
        # batches by definition.
        #
        # Candidates live in TWO tables — ``topic_candidates`` (external:
        # Hacker News / dev.to / web-search taps) and
        # ``internal_topic_candidates`` (internal RAG: brain_knowledge /
        # posts / decisions). ``rank_in_batch`` is computed across both
        # pools combined, so a batch's entire top-N can land in either
        # table. The eligibility check MUST consider both: a batch whose
        # winners are all internal (zero external) is still resolvable, and
        # the downstream ``operator_rank`` fix-up + ``resolve_batch`` already
        # read both tables. Checking only ``topic_candidates`` here silently
        # wedged the glad-labs niche for ~2 days on 2026-06-11 (batch
        # ad54f70d: 5 internal / 0 external → invisible to this query →
        # never resolved → the niche sweep then refused to open a
        # replacement while the dead batch stayed ``open``).
        #
        # ``expires_at > NOW()`` skips stale batches so we never resolve one
        # past its review window into content — and so a long-dead open
        # batch from a niche that has since moved to a different content
        # path (e.g. dev_diary, whose posts come from its own daily cron)
        # is not resurrected here.
        rows = await pool.fetch(
            """
            SELECT
                tb.id AS batch_id,
                tb.niche_id,
                n.slug AS niche_slug,
                (
                    (SELECT COUNT(*) FROM topic_candidates tc
                      WHERE tc.batch_id = tb.id)
                  + (SELECT COUNT(*) FROM internal_topic_candidates ic
                      WHERE ic.batch_id = tb.id)
                ) AS candidate_count
            FROM topic_batches tb
            JOIN niches n ON n.id = tb.niche_id
            WHERE tb.status = 'open'
              AND n.active = TRUE
              AND tb.expires_at > NOW()
              AND (
                    EXISTS (SELECT 1 FROM topic_candidates tc
                             WHERE tc.batch_id = tb.id)
                 OR EXISTS (SELECT 1 FROM internal_topic_candidates ic
                             WHERE ic.batch_id = tb.id)
              )
            ORDER BY tb.created_at ASC
            LIMIT $1
            """,
            max_per_cycle * 4,  # over-fetch; cooldown filter may discard some
        )

        if not rows:
            return JobResult(
                ok=True,
                detail="no open batches with candidates",
                changes_made=0,
            )

        # ---- Filter by per-niche cooldown ----
        cooldown_cutoff = datetime.now(timezone.utc) - timedelta(
            hours=niche_cooldown_hours,
        )
        eligible: list[dict[str, Any]] = []
        for row in rows:
            recent = await pool.fetchval(
                """
                SELECT MAX(timestamp) FROM audit_log
                WHERE event_type = 'topic_auto_resolved'
                  AND details::jsonb ->> 'niche_id' = $1
                """,
                str(row["niche_id"]),
            )
            if recent is not None and recent > cooldown_cutoff:
                logger.info(
                    "[topic_auto_resolve] niche %s skipped — last auto-resolve at %s (within %dh cooldown)",
                    row["niche_slug"], recent.isoformat(), niche_cooldown_hours,
                )
                continue
            eligible.append(dict(row))
            if len(eligible) >= max_per_cycle:
                break

        if not eligible:
            return JobResult(
                ok=True,
                detail=f"all {len(rows)} open batch(es) within per-niche cooldown",
                changes_made=0,
            )

        # ---- Resolve each eligible batch ----
        # Import here to avoid a module-load cycle (topic_batch_service
        # pulls in plenty of pipeline machinery; jobs/__init__ stays
        # light).
        from poindexter.services.topic_batch_service import TopicBatchService
        from poindexter.services.topic_recent_coverage import RecentCoverageError
        from poindexter.services.topic_sanity import TopicSanityError

        # #272 Phase-2d: TopicBatchService requires an explicit site_config.
        # The scheduler seeds the run-bound instance into
        # ``config["_site_config"]`` before invoking the job.
        svc = TopicBatchService(pool, site_config=config["_site_config"])
        resolved_count = 0
        expired_count = 0
        errors: list[str] = []

        for batch in eligible:
            batch_id = batch["batch_id"]
            try:
                # 1. Apply operator_rank = rank_in_batch for all candidates
                #    in this batch. The candidates were already LLM-ranked
                #    at discovery time; we're just transcribing that
                #    score-based order into the operator-rank column that
                #    resolve_batch reads.
                #
                # The unified rank is split across TWO tables:
                #   - ``topic_candidates`` (external — Hacker News, dev.to,
                #     web search taps)
                #   - ``internal_topic_candidates`` (internal — embedding-
                #     corpus-derived from brain_knowledge / posts)
                # ``rank_in_batch`` is computed across both pools combined,
                # so the rank-1 winner can live in either table.
                # ``TopicBatchService.resolve_batch`` reads from the
                # unified view — we just need to make sure operator_rank
                # is set wherever the candidate lives.
                await pool.execute(
                    """
                    UPDATE topic_candidates
                    SET operator_rank = rank_in_batch
                    WHERE batch_id = $1
                      AND operator_rank IS NULL
                      AND rank_in_batch IS NOT NULL
                    """,
                    batch_id,
                )
                await pool.execute(
                    """
                    UPDATE internal_topic_candidates
                    SET operator_rank = rank_in_batch
                    WHERE batch_id = $1
                      AND operator_rank IS NULL
                      AND rank_in_batch IS NOT NULL
                    """,
                    batch_id,
                )
                # 2. Resolve — TopicBatchService picks operator_rank=1
                #    and promotes to a canonical_blog content_task.
                await svc.resolve_batch(batch_id=UUID(str(batch_id)))
                resolved_count += 1
                # 3. Audit log — searchable trail of every auto-resolution.
                await pool.execute(
                    """
                    INSERT INTO audit_log (event_type, source, details)
                    VALUES (
                        'topic_auto_resolved',
                        'topic_auto_resolve_job',
                        $1::jsonb
                    )
                    """,
                    _audit_details(batch),
                )
                logger.info(
                    "[topic_auto_resolve] resolved batch=%s niche=%s (candidate_count=%d)",
                    batch_id, batch["niche_slug"], batch["candidate_count"],
                )
            except (TopicSanityError, RecentCoverageError) as exc:
                # Self-heal (feedback_self_heal_not_suppress): a winner the
                # handoff gates reject — contentless (2026-06-30: a dots-only
                # headline the LLM ranked top of its batch) or near-duplicate
                # of recent coverage (2026-07-23: internal_rag re-proposing an
                # already-published theme) — fails identically every retry
                # cycle while its open batch blocks new sweeps — the recurring
                # "content dark" niche wedge. Expire the batch so the next
                # sweep starts fresh; the sweep-intake filters keep new
                # batches clean. The topic_sanity_rejected /
                # topic_duplicate_rejected finding was already emitted at the
                # handoff gate.
                logger.warning(
                    "[topic_auto_resolve] batch=%s niche=%s winner failed "
                    "handoff gate (%s) — expiring batch instead of "
                    "retrying",
                    batch_id, batch["niche_slug"], describe_exception(exc),
                )
                try:
                    await svc.reject_batch(
                        batch_id=UUID(str(batch_id)),
                        reason=f"auto-expired: {exc}",
                    )
                    await pool.execute(
                        """
                        INSERT INTO audit_log (event_type, source, details)
                        VALUES (
                            'topic_batch_auto_expired',
                            'topic_auto_resolve_job',
                            $1::jsonb
                        )
                        """,
                        _expiry_details(batch, exc),
                    )
                    expired_count += 1
                except Exception as heal_exc:
                    errors.append(
                        f"batch={batch_id} niche={batch['niche_slug']}: "
                        f"sanity-expiry failed: "
                        f"{type(heal_exc).__name__}: {heal_exc}"
                    )
                    logger.error(
                        "[topic_auto_resolve] failed to expire batch=%s "
                        "after topic-sanity reject: %s",
                        batch_id, heal_exc, exc_info=True,
                    )
            except Exception as exc:
                errors.append(
                    f"batch={batch_id} niche={batch['niche_slug']}: "
                    f"{type(exc).__name__}: {exc}"
                )
                logger.error(
                    "[topic_auto_resolve] resolve failed for batch=%s: %s",
                    batch_id, describe_exception(exc), exc_info=True,
                )

        if errors and resolved_count == 0 and expired_count == 0:
            return JobResult(
                ok=False,
                detail="all resolves failed: " + "; ".join(errors),
                changes_made=0,
            )
        return JobResult(
            ok=True,
            detail=(
                f"resolved {resolved_count}/{len(eligible)} batch(es)"
                + (
                    f"; expired {expired_count} for topic sanity"
                    if expired_count else ""
                )
                + (f"; {len(errors)} error(s)" if errors else "")
            ),
            changes_made=resolved_count + expired_count,
        )


def _audit_details(batch: dict[str, Any]) -> str:
    """Build a JSON details payload for the audit_log row."""
    import json
    return json.dumps({
        "batch_id": str(batch["batch_id"]),
        "niche_id": str(batch["niche_id"]),
        "niche_slug": batch["niche_slug"],
        "candidate_count": batch["candidate_count"],
        "triggered_by": "topic_auto_resolve_job",
    })


def _expiry_details(batch: dict[str, Any], exc: Exception) -> str:
    """JSON details for a ``topic_batch_auto_expired`` audit_log row.

    ``reason`` names the handoff gate that rejected the winner —
    ``topic_sanity`` (contentless title) or ``recent_coverage``
    (near-duplicate of a recently published post / in-flight task).
    """
    import json
    reason = (
        "recent_coverage"
        if type(exc).__name__ == "RecentCoverageError"
        else "topic_sanity"
    )
    return json.dumps({
        "batch_id": str(batch["batch_id"]),
        "niche_id": str(batch["niche_id"]),
        "niche_slug": batch["niche_slug"],
        "reason": reason,
        "error": str(exc)[:300],
        "triggered_by": "topic_auto_resolve_job",
    })


# ---- app_settings helpers -----------------------------------------------
#
# Local copies so this module doesn't pull in the full admin_db /
# settings_service stack just to read a few bools. Matches the helper
# pattern used by morning_brief.py and other job modules.

async def _read_setting(pool, key: str, default: str) -> str:
    """Fetch a plaintext app_settings value, or default if missing/empty."""
    # read-telemetry: raw-SQL read bypasses SiteConfig; stamp the sink so the
    # zero-reader probe doesn't flag the key as an orphan (poindexter#756).
    record_read(key)
    row = await pool.fetchrow(
        "SELECT value FROM app_settings WHERE key = $1", key,
    )
    if not row or not row["value"]:
        return default
    return row["value"]


async def _read_bool_setting(pool, key: str, default: bool) -> bool:
    raw = await _read_setting(pool, key, "true" if default else "false")
    return raw.strip().lower() in ("true", "1", "yes", "on")


async def _read_int_setting(pool, key: str, default: int) -> int:
    raw = await _read_setting(pool, key, str(default))
    try:
        return int(raw)
    except (ValueError, TypeError):
        return default
