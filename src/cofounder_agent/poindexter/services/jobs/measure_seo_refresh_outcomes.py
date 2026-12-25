"""Scheduled job: measure the GSC outcome of an seo_refresh, N days later.

SEO Harvest Loop Phase 2c (#763). Read-only / safe-on (no master switch — it only
ever touches status='refreshed' rows; no refreshes -> no-op). For each refreshed
opportunity older than seo.refresh.outcome_measure_after_days with no outcome
yet, reads the search figures for the days AFTER the refresh from our local
copy (no Google API call), records outcome_position / outcome_ctr /
outcome_measured_at, and emits a finding with the delta vs the pre-refresh
baseline. This is the empirical proof the harvest loop works.

Only days after the refresh count. Until 2026-12-25 a page-level row was judged
on the latest 30-day snapshot, taken 14 days after the refresh, so more than
half of its "after" was before.

A query-targeted row (``target_query <> ''``) is measured against its own
query (``services/seo/query_targets.measure_query_since``), because its
baseline is that query's position and CTR; a page-level row against the page
(``services/seo/page_metrics.measure_page_since``). When Search Console has not
shown the post at all since, the row is stamped measured with NULL position and
CTR: nothing to measure is not a position of zero.
"""

from __future__ import annotations

import logging
from typing import Any

from poindexter.plugins.job import JobResult
from poindexter.services.seo.page_metrics import latest_search_day, measure_page_since
from poindexter.services.seo.query_targets import measure_query_since
from poindexter.utils.exception_format import describe_exception
from poindexter.utils.findings import emit_finding

logger = logging.getLogger(__name__)

_SELECT_DUE_SQL = """
SELECT o.id AS opportunity_id, o.post_id, o.slug, o.target_query,
       o.baseline_position, o.baseline_ctr, o.refreshed_at
FROM seo_opportunities o
WHERE o.status = 'refreshed'
  AND o.outcome_measured_at IS NULL
  AND o.refreshed_at IS NOT NULL
  AND o.refreshed_at < NOW() - ($1::int * INTERVAL '1 day')
"""

_WRITE_OUTCOME_SQL = """
UPDATE seo_opportunities
   SET outcome_position    = $2,
       outcome_ctr         = $3,
       outcome_measured_at = NOW()
 WHERE id = $1::uuid
"""


def _fmt_delta(baseline: Any, outcome: float | None, lower_is_better: bool) -> str:
    """Human-readable 'baseline->outcome (improved/flat/regressed)' for findings."""
    if baseline is None or outcome is None:
        return "n/a"
    delta = float(baseline) - outcome if lower_is_better else outcome - float(baseline)
    arrow = "improved" if delta > 0 else ("flat" if delta == 0 else "regressed")
    return f"{float(baseline):.2f}->{outcome:.2f} ({arrow})"


class MeasureSeoRefreshOutcomesJob:
    name = "measure_seo_refresh_outcomes"
    description = (
        "Measure GSC position/CTR delta N days after an seo_refresh "
        "(reads the local copy of the search data)"
    )
    schedule = "every 24 hours"
    idempotent = True  # outcome_measured_at guard makes it write-once

    async def run(self, pool: Any, config: dict[str, Any]) -> JobResult:
        sc = config.get("_site_config")
        after_days = (
            int(sc.get_float("seo.refresh.outcome_measure_after_days", 14))
            if sc
            else 14
        )

        measured: list[dict[str, Any]] = []
        try:
            async with pool.acquire() as conn:
                due = await conn.fetch(_SELECT_DUE_SQL, after_days)
                newest = await latest_search_day(conn) if due else None
                for r in due:
                    try:
                        query = r.get("target_query") or ""
                        refreshed = r["refreshed_at"].date()
                        if newest is None or newest <= refreshed:
                            # Search Console has reported nothing since the
                            # refresh. That is our feed being behind, not the
                            # post vanishing from search: try again tomorrow.
                            continue
                        since = (
                            await measure_query_since(
                                conn, slug=r["slug"], query=query, since=refreshed
                            )
                            if query
                            else await measure_page_since(
                                conn, slug=r["slug"], since=refreshed
                            )
                        )
                        position = since["position"] if since else None
                        ctr = round(since["ctr"], 5) if since else None
                        await conn.execute(
                            _WRITE_OUTCOME_SQL,
                            str(r["opportunity_id"]),
                            position,
                            ctr,
                        )
                        if position is None:
                            measured.append(
                                {
                                    "slug": r["slug"],
                                    "query": query,
                                    "position": "no impressions since the refresh",
                                    "ctr": "n/a",
                                }
                            )
                            continue
                        measured.append(
                            {
                                "slug": r["slug"],
                                "query": query,
                                "position": _fmt_delta(
                                    r["baseline_position"], position, True
                                ),
                                "ctr": _fmt_delta(r["baseline_ctr"], ctr, False),
                            }
                        )
                    except Exception as e:  # noqa: BLE001 — one bad row never aborts
                        logger.warning(
                            "[measure_seo_refresh_outcomes] failed for %s: %s",
                            r["slug"],
                            describe_exception(e),
                        )
        except Exception as e:  # noqa: BLE001
            logger.warning(
                "[measure_seo_refresh_outcomes] due query failed: %s", describe_exception(e), exc_info=True
            )
            return JobResult(
                ok=False, detail=f"due query failed: {describe_exception(e)}"
            )

        if measured:
            body = "## SEO refresh — outcomes measured\n\n" + "\n".join(
                f"- **{m['slug']}**"
                + (f' for the search "{m["query"]}"' if m["query"] else "")
                + f" — pos {m['position']}, ctr {m['ctr']}"
                for m in measured
            )
            emit_finding(
                source="measure_seo_refresh_outcomes",
                kind="seo_refresh_outcome",
                title=f"SEO: {len(measured)} refresh outcome(s) measured",
                body=body,
                # 'warn' so findings_alert_router fetches it (it filters out
                # 'info'); findings.seo_refresh_outcome.delivery='discord' then
                # pins the ops channel. Routine notification, not a page.
                severity="warn",
                extra={"count": len(measured)},
            )

        logger.info(
            "[measure_seo_refresh_outcomes] measured %d outcome(s)", len(measured)
        )
        return JobResult(
            ok=True,
            detail=f"measured {len(measured)} outcome(s)",
            changes_made=len(measured),
            metrics={"measured": len(measured)},
        )
