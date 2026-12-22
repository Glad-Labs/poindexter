"""Scheduled job: auto-enqueue seo_refresh tasks from open SEO opportunities.

SEO Harvest Loop Phase 2b (#763). Picks the top-N open opportunities by
gap_score and creates a gated seo_refresh pipeline_task for each, skipping any
post that already has an ACTIVE refresh task, then parks the opportunity at
status='queued'. Content-MUTATING (creates a gated task) — gates on
seo.refresh.enabled (default off). The approval gate (seo_refresh_gate, ships
enabled) still requires operator sign-off before any republish, so the worst
case of a bug here is an extra task that pauses for review.

Dedup: the task<->post link is pipeline_versions.stage_data->'task_metadata'->>
'post_id' (the seam tasks_db.add_task writes and content_router._load_task_metadata
reads). "Active" is an explicit whitelist of in-flight statuses so a future
status can't slip through as active.

Query-targeted rows (``target_query <> ''``, written by
``services/seo/query_targets.py``) ride the same job with three differences:

- **They always wait for a person.** ``seo_refresh_gate`` earned auto-approval
  on page-level refreshes (128 clean sign-offs, then 23 unattended passes by
  2026-12-21). A query-targeted rewrite is a different kind of change — it
  retitles a post toward a search phrase — and has no track record, so its
  task names its own graduation setting (``QUERY_GRADUATION_SETTING``, seeded
  ``0`` = never). The gate reads that key from the task instead of the graph's
  default and pauses. The gate's approval history is shared, so a rejection
  here resets the page-level streak too; that is the conservative direction.
- **Their own impressions floor.** One query is a slice of a page's
  impressions; ``seo.refresh.min_impressions`` would screen every one out.
- **A cooldown per post** (``seo.query_targets.post_cooldown_days``), so a
  post whose top query shifts is not retitled again every week.

For every row, a post that was refreshed inside the outcome-measurement window
is skipped: a second rewrite before the first is measured makes both
unreadable. One row per post per run, the query row first when both exist.
"""

from __future__ import annotations

import logging
from typing import Any

from poindexter.plugins.job import JobResult
from poindexter.services.seo.query_targets import QUERY_GRADUATION_SETTING
from poindexter.services.tasks_db import TasksDatabase
from poindexter.utils.exception_format import describe_exception
from poindexter.utils.findings import emit_finding

logger = logging.getLogger(__name__)

# $1 max_per_run, $2 page-level impressions floor, $3 query-level floor,
# $4 outcome_measure_after_days, $5 query cooldown days.
_SELECT_CANDIDATES_SQL = """
WITH eligible AS (
    SELECT o.id AS opportunity_id, o.post_id, o.slug, o.target_query,
           o.gap_score, o.tier,
           ROW_NUMBER() OVER (
               PARTITION BY o.post_id
               ORDER BY (o.target_query <> '') DESC, o.gap_score DESC
           ) AS rank_in_post
    FROM seo_opportunities o
    WHERE o.status = 'open'
      AND o.post_id IS NOT NULL
      AND o.impressions >= CASE WHEN o.target_query <> '' THEN $3::int ELSE $2::int END
      AND NOT EXISTS (
          SELECT 1
          FROM pipeline_tasks t
          JOIN pipeline_versions v ON v.task_id = t.task_id
          WHERE t.template_slug = 'seo_refresh'
            AND t.status IN ('pending','in_progress','awaiting_gate','awaiting_approval')
            AND v.stage_data->'task_metadata'->>'post_id' = o.post_id::text
      )
      -- One experiment per post at a time: a refresh still inside its
      -- measurement window has no outcome yet, and a second rewrite on top of
      -- it would make both unreadable.
      AND NOT EXISTS (
          SELECT 1 FROM seo_opportunities r
          WHERE r.post_id = o.post_id
            AND r.id <> o.id
            AND r.refreshed_at > NOW() - ($4::int * INTERVAL '1 day')
      )
      -- A post's top query drifts. Without a cooldown each drift is a new row
      -- and a new retitle.
      AND (
          o.target_query = ''
          OR NOT EXISTS (
              SELECT 1 FROM seo_opportunities r
              WHERE r.post_id = o.post_id
                AND r.id <> o.id
                AND r.target_query <> ''
                AND r.refreshed_at > NOW() - ($5::int * INTERVAL '1 day')
          )
      )
)
SELECT opportunity_id, post_id, slug, target_query, gap_score, tier
FROM eligible
WHERE rank_in_post = 1
-- A meta_only refresh moves CTR, not ranking, so target the tiers where the
-- meta IS the lever (page1_push / low_ctr) before striking_distance, whose
-- page-2 posts are ranking-limited — meta can't lift a metric that stays ~0 at
-- position 15. gap_score orders within each bucket. (SEO targeting audit, 2026-07.)
ORDER BY (CASE WHEN tier = 'striking_distance' THEN 1 ELSE 0 END),
         gap_score DESC
LIMIT $1
"""

_MARK_QUEUED_SQL = "UPDATE seo_opportunities SET status='queued' WHERE id=$1::uuid"


class EnqueueSeoRefreshesJob:
    name = "enqueue_seo_refreshes"
    description = (
        "Auto-enqueue seo_refresh tasks from the top open SEO opportunities "
        "(gated on seo.refresh.enabled; capped by seo.refresh.max_per_run)"
    )
    schedule = "every 6 hours"
    idempotent = False  # creates tasks

    async def run(self, pool: Any, config: dict[str, Any]) -> JobResult:
        sc = config.get("_site_config")
        if sc is None or not sc.get_bool("seo.refresh.enabled", False):
            return JobResult(ok=True, detail="seo.refresh.enabled is off; skipped")

        max_per_run = int(sc.get_float("seo.refresh.max_per_run", 3))
        # Spend floor — a meta refresh needs real search demand to convert, and
        # every refresh costs an operator a gate review. Distinct from the
        # classifier's per-tier floor (which governs what becomes an
        # opportunity at all): this governs what is worth refreshing NOW, and
        # also screens stale 'open' rows classified before a floor existed.
        min_impressions = int(sc.get_float("seo.refresh.min_impressions", 100))
        query_min_impressions = int(
            sc.get_float("seo.query_targets.min_impressions", 50)
        )
        measure_after_days = int(
            sc.get_float("seo.refresh.outcome_measure_after_days", 14)
        )
        query_cooldown_days = int(
            sc.get_float("seo.query_targets.post_cooldown_days", 90)
        )
        try:
            async with pool.acquire() as conn:
                rows = await conn.fetch(
                    _SELECT_CANDIDATES_SQL,
                    max_per_run,
                    min_impressions,
                    query_min_impressions,
                    measure_after_days,
                    query_cooldown_days,
                )
        except Exception as e:  # noqa: BLE001
            logger.warning(
                "[enqueue_seo_refreshes] candidate query failed: %s", describe_exception(e), exc_info=True
            )
            return JobResult(
                ok=False, detail=f"candidate query failed: {describe_exception(e)}"
            )

        tasks_db = TasksDatabase(pool)
        queued: list[dict[str, Any]] = []
        for r in rows:
            target_query = r["target_query"] or ""
            task_metadata = {
                "post_id": str(r["post_id"]),
                "seo_opportunity_id": str(r["opportunity_id"]),
                "target_query": target_query,
            }
            if target_query:
                # Read by atoms.approval_gate in place of the graph's default
                # (task state beats node config), so this task's gate follows
                # the query tier's own threshold. See the module docstring.
                task_metadata["graduation_setting"] = QUERY_GRADUATION_SETTING
            try:
                task_id = await tasks_db.add_task(
                    {
                        "task_type": "seo_refresh",
                        "template_slug": "seo_refresh",
                        "topic": r["slug"],
                        "status": "pending",
                        "task_metadata": task_metadata,
                    }
                )
                async with pool.acquire() as conn:
                    await conn.execute(_MARK_QUEUED_SQL, str(r["opportunity_id"]))
                queued.append(
                    {
                        "slug": r["slug"],
                        "gap_score": float(r["gap_score"] or 0),
                        "task_id": task_id,
                        "target_query": target_query,
                    }
                )
            except Exception as e:  # noqa: BLE001 — one bad candidate never aborts the run
                logger.warning(
                    "[enqueue_seo_refreshes] enqueue failed for %s: %s", r["slug"], describe_exception(e)
                )

        if queued:
            body = "## SEO refresh — queued for review\n\n" + "\n".join(
                f"- **{q['slug']}**"
                + (f' for the search "{q["target_query"]}"' if q["target_query"] else "")
                + f" — gap≈{q['gap_score']:.0f} clicks (task {q['task_id']})"
                for q in queued
            )
            emit_finding(
                source="enqueue_seo_refreshes",
                kind="seo_refresh_queued",
                title=f"SEO: {len(queued)} refresh task(s) queued for sign-off",
                body=body,
                # 'warn' so findings_alert_router fetches it (it filters out
                # 'info'); findings.seo_refresh_queued.delivery='discord' then
                # pins the ops channel. Routine notification, not a page.
                severity="warn",
                extra={"count": len(queued)},
            )

        logger.info("[enqueue_seo_refreshes] queued %d refresh task(s)", len(queued))
        return JobResult(
            ok=True,
            detail=f"queued {len(queued)} refresh task(s)",
            changes_made=len(queued),
            metrics={
                "queued": len(queued),
                "queued_query_targeted": sum(1 for q in queued if q["target_query"]),
            },
        )
