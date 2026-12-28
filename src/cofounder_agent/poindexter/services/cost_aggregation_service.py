"""Month-to-date spend against the monthly budget, and the spend totals.

- :meth:`CostAggregationService.get_budget_status`: spend, burn rate, projection
  and alerts for the console, the chat tool and ``GET /api/metrics/costs/budget``.
- :func:`get_spend_totals`: month and day spend for the MCP ``get_budget`` tool.

Both read the ``cost_ledger`` seam, which keeps API spend and electricity apart.
"""

from datetime import datetime, timezone
from typing import Any

from poindexter.services import cost_ledger
from poindexter.services.logger_config import get_logger

logger = get_logger(__name__)


class CostAggregationService:
    """Budget status for the current month."""

    def __init__(self, db_service=None, site_config=None):
        """
        Initialize cost aggregation service

        Args:
            db_service: DatabaseService instance (injected)
            site_config: SiteConfig supplying the electricity rate and coverage
                knobs; None uses the ledger's documented defaults.
        """
        self.db = db_service
        self._site_config = site_config
        # Unset sentinel — NOT a hardcoded budget. The real monthly cap is read
        # per call from app_settings.monthly_spend_limit_usd (the single
        # cost_guard cap); 0.0 means "no budget configured" so
        # get_budget_status never alerts against a made-up budget.
        self.monthly_budget = 0.0

    async def get_budget_status(
        self, monthly_budget: float | None = None
    ) -> dict[str, Any]:
        """
        Get current budget status and alerts — ADVISORY / observability only.

        Enforcement lives solely in ``cost_guard`` (the dispatch-time gate);
        this is the dashboard/pre-flight *display*. ``monthly_budget=None``
        reads the operator's real cap from ``app_settings.monthly_spend_limit_usd``
        (no hardcoded $150); an explicit value still wins. ``amount_spent`` is
        the ledger's **api axis** (genuinely-paid cloud), since that cap is an
        API cap and the P1 write invariant keeps local rows at $0.

        Returns: {
            "monthly_budget": 10.0,
            "amount_spent": 12.50,
            "amount_remaining": 137.50,
            "percent_used": 8.33,
            "days_in_month": 31,
            "days_remaining": 12,
            "daily_burn_rate": 0.42,
            "projected_final_cost": 45.00,
            "alerts": [...],
            "status": "healthy",
            "last_updated": "2025-12-19T..."
        }
        """
        try:
            if not self.db or not self.db.pool:
                return self._get_empty_budget_status(monthly_budget or 0.0)

            # Budget from app_settings (the single cost_guard cap), NOT a
            # hardcoded $150. An explicit caller-supplied budget still wins
            # (the metrics route + tests pass one); None reads the cap.
            if monthly_budget is None:
                monthly_budget = await self._read_monthly_budget_cap(self.db.pool)

            # month_start is still needed below for days_elapsed / the burn-rate
            # projection; only the spend SUM moved to the ledger.
            month_start = datetime.now(timezone.utc).replace(
                day=1, hour=0, minute=0, second=0, microsecond=0
            )

            # Spend from the one honest ledger seam. amount_spent is the api
            # axis (genuinely-paid cloud): monthly_spend_limit_usd is an API
            # cap, electricity has its own throttle ceiling (P3), and the P1
            # write invariant keeps local rows at $0 so the api axis is clean.
            month = await cost_ledger.get_spend(
                self.db.pool, window="month", site_config=self._site_config
            )
            amount_spent = month.api_usd

            # Calculate days
            now = datetime.now(timezone.utc)
            days_elapsed = (now - month_start).days + 1

            # Assume 30-day months for simplicity
            days_in_month = 30
            days_remaining = max(0, days_in_month - days_elapsed)

            # Warm-up window before the linear projection is trustworthy
            # enough to *alert* on. In the first day or two of a month,
            # month-to-date spend divided by 1-2 elapsed days wildly
            # over-extrapolates (a single batch job looks like a $300/mo
            # trend), which would fire a false-positive budget alert every
            # month-start. Must stay below the smallest days_elapsed any
            # legitimate projection alert needs to fire at.
            projection_warmup_days = 3

            # Calculate burn rate
            daily_burn_rate = amount_spent / days_elapsed if days_elapsed > 0 else 0

            # Project final cost
            projected_final_cost = daily_burn_rate * days_in_month

            # Calculate budget metrics
            amount_remaining = monthly_budget - amount_spent
            percent_used = (amount_spent / monthly_budget * 100) if monthly_budget > 0 else 0

            # Generate alerts
            alerts = []

            if percent_used >= 100:
                alerts.append(
                    {
                        "level": "critical",
                        "message": f"Budget exceeded! Spent ${amount_spent:.2f} of ${monthly_budget:.2f}",
                        "threshold_percent": 100,
                        "current_percent": percent_used,
                    }
                )
                status = "critical"
            elif percent_used >= 90:
                alerts.append(
                    {
                        "level": "warning",
                        "message": f"90% of monthly budget used (${amount_spent:.2f})",
                        "threshold_percent": 90,
                        "current_percent": percent_used,
                    }
                )
                status = "warning"
            elif percent_used >= 80:
                alerts.append(
                    {
                        "level": "warning",
                        "message": f"Approaching budget limit at {percent_used:.1f}%",
                        "threshold_percent": 80,
                        "current_percent": percent_used,
                    }
                )
                status = "warning"
            else:
                status = "healthy"

            # Add projection alert if trending high — but only once enough
            # of the month has elapsed for the extrapolation to be meaningful
            # (see projection_warmup_days above). This suppresses the
            # divide-by-few-days false positive at month-start.
            if days_elapsed >= projection_warmup_days and projected_final_cost > monthly_budget * 1.1:
                alerts.append(
                    {
                        "level": "warning",
                        "message": f"Projected monthly cost ${projected_final_cost:.2f} exceeds budget",
                        "threshold_percent": 100,
                        "current_percent": (
                            (projected_final_cost / monthly_budget * 100)
                            if monthly_budget > 0
                            else 0
                        ),
                    }
                )

            return {
                "monthly_budget": monthly_budget,
                "amount_spent": round(amount_spent, 2),
                "amount_remaining": round(amount_remaining, 2),
                "percent_used": round(percent_used, 2),
                "days_in_month": days_in_month,
                "days_remaining": days_remaining,
                "daily_burn_rate": round(daily_burn_rate, 4),
                "projected_final_cost": round(projected_final_cost, 2),
                "alerts": alerts,
                "status": status,
                "electricity_usd": round(month.electricity_usd, 2),
                "electricity_source": month.electricity_source,
                "electricity_coverage_pct": round(month.electricity_coverage_pct, 1),
                "last_updated": datetime.now(timezone.utc).isoformat(),
            }
        except Exception as e:
            logger.error("[_get_budget_status] Error getting budget status: %s", e, exc_info=True)
            return self._get_empty_budget_status(monthly_budget or 0.0)

    # ========================================================================
    # Helper methods for empty/default responses
    # ========================================================================

    async def _read_monthly_budget_cap(self, executor: Any) -> float:
        """Read the operator's monthly spend cap from app_settings.

        The single budget source of truth — ``monthly_spend_limit_usd`` (the
        cost_guard cap). Returns ``0.0`` when unset (the ``''`` sentinel) or
        unreadable, per ``feedback_no_silent_defaults`` (no fake default).
        ``executor`` is anything with an async ``fetchval`` — a pool or an
        already-acquired connection.
        """
        try:
            raw = await executor.fetchval(
                "SELECT value FROM app_settings WHERE key = 'monthly_spend_limit_usd'"
            )
        except Exception as e:
            # Advisory-only read — don't crash the dashboard/pre-flight — but
            # surface it (no silent swallow per feedback_no_silent_defaults): an
            # unreadable app_settings degrades the budget advisory to $0.
            logger.warning(
                "[cost] monthly_spend_limit_usd cap unreadable; budget advisory "
                "falls back to $0 (unconfigured): %s", e,
            )
            return 0.0
        try:
            return float(raw) if raw not in (None, "") else 0.0
        except (TypeError, ValueError):
            logger.warning(
                "[cost] monthly_spend_limit_usd has a non-numeric value %r; "
                "budget advisory falls back to $0", raw,
            )
            return 0.0

    def _get_empty_budget_status(self, monthly_budget: float) -> dict[str, Any]:
        return {
            "monthly_budget": monthly_budget,
            "amount_spent": 0.0,
            "amount_remaining": monthly_budget,
            "percent_used": 0.0,
            "days_in_month": 30,
            "days_remaining": 30,
            "daily_burn_rate": 0.0,
            "projected_final_cost": 0.0,
            "alerts": [],
            "status": "healthy",
            "last_updated": datetime.now(timezone.utc).isoformat(),
        }


# ---------------------------------------------------------------------------
# Module-level helper — no class instantiation required.
# ---------------------------------------------------------------------------

async def get_spend_totals(
    pool: Any, *, site_config: Any = None
) -> dict[str, Any]:
    """Return current month + day spend from the cost ledger (honest split).

    Backward-compatible superset: ``monthly_total_usd`` / ``daily_total_usd``
    stay (now the ledger's ``total_usd``) so the MCP ``get_budget`` tool keeps
    serializing the same keys, while the api/electricity split and
    ``electricity_source`` are added for the phone/dashboard. The single
    ``cost_ledger.get_spend`` seam relies on the P1 write invariant (local rows
    ``cost_usd=0``), so the api axis sums only genuinely-paid cloud spend.

    ``site_config`` (optional) supplies the electricity coverage/rate knobs to
    the ledger's estimate fallback; ``None`` uses the documented defaults.
    """
    month = await cost_ledger.get_spend(pool, window="month", site_config=site_config)
    day = await cost_ledger.get_spend(pool, window="day", site_config=site_config)
    return {
        "monthly_total_usd": month.total_usd,
        "daily_total_usd": day.total_usd,
        "monthly_api_usd": month.api_usd,
        "monthly_electricity_usd": month.electricity_usd,
        "daily_api_usd": day.api_usd,
        "daily_electricity_usd": day.electricity_usd,
        "electricity_source": month.electricity_source,
    }
