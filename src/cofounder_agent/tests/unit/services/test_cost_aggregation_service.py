"""
Unit tests for services/cost_aggregation_service.py.

The asyncpg pool is fully mocked; no real database access.
"""

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from poindexter.services import cost_ledger
from poindexter.services.cost_aggregation_service import (
    CostAggregationService,
    get_spend_totals,
)
from poindexter.services.cost_ledger import SpendBreakdown

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_row(data: dict):
    """Build a mock asyncpg Record-like object from a dict."""
    row = MagicMock()
    row.__getitem__ = lambda self, key, _d=data: _d[key]
    return row


def _make_conn(fetchval_values=None, fetch_rows=None, fetchrow_value=None):
    """Build a mock asyncpg connection.

    fetchval_values: list of values returned in order for each fetchval call.
    fetch_rows: list of row dicts returned by fetch (converted to MagicMock).
    fetchrow_value: dict returned by fetchrow (converted to MagicMock row).
    """
    conn = MagicMock()

    # fetchval returns values in sequence
    fetchval_values = fetchval_values or []
    conn.fetchval = AsyncMock(side_effect=fetchval_values + [0] * 20)

    # fetchrow returns a single mock row
    if fetchrow_value is not None:
        conn.fetchrow = AsyncMock(return_value=_make_row(fetchrow_value))
    else:
        conn.fetchrow = AsyncMock(return_value=None)

    # fetch returns mock rows
    rows = []
    for row_dict in fetch_rows or []:
        row = _make_row(row_dict)
        rows.append(row)
    conn.fetch = AsyncMock(return_value=rows)

    return conn


def _make_db(conn=None):
    """Build a mock db_service with a pool."""
    db = MagicMock()
    _conn = conn or _make_conn()

    @asynccontextmanager
    async def _acquire():
        yield _conn

    db.pool = MagicMock()
    db.pool.acquire = _acquire
    return db


def _make_service(db=None):
    svc = CostAggregationService(db_service=db)
    return svc


def _patch_month_api(
    monkeypatch,
    api_usd,
    *,
    electricity_usd=0.0,
    electricity_source="measured",
    electricity_coverage_pct=0.0,
):
    """Patch the cost_ledger seam so get_budget_status sees a given month spend.

    Since get_budget_status now reads spend from cost_ledger.get_spend (not raw
    pool SQL), spend is injected here. amount_spent reflects the api axis.
    """
    async def _fake(pool, *, window="day", strict=False, site_config=None):
        return SpendBreakdown(
            api_usd=api_usd,
            electricity_usd=electricity_usd,
            total_usd=api_usd + electricity_usd,
            electricity_source=electricity_source,
            electricity_coverage_pct=electricity_coverage_pct,
        )

    monkeypatch.setattr(cost_ledger, "get_spend", _fake)


# ---------------------------------------------------------------------------
# get_budget_status
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestGetBudgetStatus:
    @pytest.mark.asyncio
    async def test_no_db_raises(self):
        with pytest.raises(RuntimeError, match="no database pool"):
            await _make_service().get_budget_status(monthly_budget=100.0)

    @pytest.mark.asyncio
    async def test_budget_reads_app_settings_cap_not_150(self, monkeypatch):
        # monthly_budget=None must read app_settings.monthly_spend_limit_usd
        # (the single cost_guard cap), NOT a hardcoded $150.
        _patch_month_api(monkeypatch, 5.0)
        db = _make_db()
        db.pool.fetchval = AsyncMock(return_value="10.0")  # the app_settings cap
        svc = _make_service(db=db)
        result = await svc.get_budget_status()  # no explicit budget
        assert result["monthly_budget"] == 10.0
        assert result["amount_spent"] == 5.0
        assert result["percent_used"] == 50.0

    @pytest.mark.asyncio
    async def test_amount_spent_is_api_axis(self, monkeypatch):
        # amount_spent reflects the api axis (paid cloud), not electricity:
        # electricity has its own throttle ceiling, this cap is an API cap.
        _patch_month_api(monkeypatch, 4.0, electricity_usd=30.0)
        svc = _make_service(db=_make_db())
        result = await svc.get_budget_status(monthly_budget=150.0)
        assert result["amount_spent"] == 4.0  # 30.0 electricity excluded

    @pytest.mark.asyncio
    async def test_electricity_axis_included(self, monkeypatch):
        _patch_month_api(
            monkeypatch,
            4.0,
            electricity_usd=27.94,
            electricity_source="measured",
            electricity_coverage_pct=98.3,
        )
        svc = _make_service(db=_make_db())
        result = await svc.get_budget_status(monthly_budget=150.0)
        assert result["electricity_usd"] == 27.94
        assert result["electricity_source"] == "measured"
        assert result["electricity_coverage_pct"] == 98.3
        # Still excluded from the LLM/API budget-cap figure:
        assert result["amount_spent"] == 4.0

    @pytest.mark.asyncio
    async def test_healthy_status_under_80_percent(self, monkeypatch):
        # Spent $50 of $150 budget = 33% — status is healthy. (Projection
        # alerts may still append, but they don't change the status field.)
        _patch_month_api(monkeypatch, 50.0)
        svc = _make_service(db=_make_db())
        result = await svc.get_budget_status(monthly_budget=150.0)
        assert result["status"] == "healthy"
        assert result["amount_spent"] == 50.0

    @pytest.mark.asyncio
    async def test_warning_at_80_percent(self, monkeypatch):
        # Spent $120 of $150 = 80%
        _patch_month_api(monkeypatch, 120.0)
        svc = _make_service(db=_make_db())
        result = await svc.get_budget_status(monthly_budget=150.0)
        assert result["status"] == "warning"
        assert len(result["alerts"]) >= 1

    @pytest.mark.asyncio
    async def test_critical_at_100_percent(self, monkeypatch):
        # Spent $150 of $150 = 100%
        _patch_month_api(monkeypatch, 150.0)
        svc = _make_service(db=_make_db())
        result = await svc.get_budget_status(monthly_budget=150.0)
        assert result["status"] == "critical"
        critical_alerts = [a for a in result["alerts"] if a["level"] == "critical"]
        assert len(critical_alerts) >= 1

    @pytest.mark.asyncio
    async def test_required_fields_present(self, monkeypatch):
        _patch_month_api(monkeypatch, 10.0)
        svc = _make_service(db=_make_db())
        result = await svc.get_budget_status(monthly_budget=150.0)
        for field in [
            "monthly_budget",
            "amount_spent",
            "amount_remaining",
            "percent_used",
            "days_remaining",
            "daily_burn_rate",
            "projected_final_cost",
            "alerts",
            "status",
            "last_updated",
        ]:
            assert field in result

    @pytest.mark.asyncio
    async def test_an_unreadable_ledger_raises_instead_of_reading_as_no_spend(self):
        # The real ledger over a failing database. This answered "healthy, $0".
        db = _make_db()
        db.pool.fetchval = AsyncMock(side_effect=RuntimeError("DB down"))
        with pytest.raises(RuntimeError, match="DB down"):
            await _make_service(db=db).get_budget_status(monthly_budget=150.0)
        with pytest.raises(RuntimeError, match="DB down"):
            await get_spend_totals(db.pool)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("now", "days_in_month", "days_remaining", "projected"),
        [
            (datetime(2026, 12, 30, 3, tzinfo=timezone.utc), 31, 1, 31.0),
            (datetime(2027, 2, 27, 3, tzinfo=timezone.utc), 28, 1, 28.0),
        ],
    )
    async def test_the_month_has_its_real_length(
        self, monkeypatch, now, days_in_month, days_remaining, projected
    ):
        # Every month counted as 30 days: on 30 December none were left.
        _patch_month_api(monkeypatch, float(now.day))
        monkeypatch.setattr(
            "poindexter.services.cost_aggregation_service.datetime",
            MagicMock(now=MagicMock(return_value=now)),
        )
        result = await _make_service(db=_make_db()).get_budget_status(monthly_budget=150.0)
        assert result["days_in_month"] == days_in_month
        assert result["days_remaining"] == days_remaining
        assert result["projected_final_cost"] == projected


# ---------------------------------------------------------------------------
# get_budget_status — alert thresholds + projection alert
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestGetBudgetStatusProjection:
    @pytest.mark.asyncio
    async def test_projection_over_110_percent_adds_alert(self, monkeypatch):
        """If projected cost > 110% of budget, a projection alert is added."""
        from unittest.mock import patch
        # amount_spent high enough that daily_burn_rate * 30 > monthly_budget * 1.1
        _patch_month_api(monkeypatch, 50.0)
        svc = _make_service(db=_make_db())

        # Freeze "now" so days_elapsed is deterministic. With a high burn rate
        # projected_final_cost can reliably exceed 110% of the budget.
        with patch("poindexter.services.cost_aggregation_service.datetime") as mock_dt:
            from datetime import datetime, timezone
            fixed_now = datetime(2026, 4, 5, 12, 0, 0, tzinfo=timezone.utc)
            mock_dt.now = MagicMock(return_value=fixed_now)
            # Pass-through for other datetime usage (timedelta constructor etc.)
            mock_dt.side_effect = lambda *a, **k: datetime(*a, **k)
            # Make timezone accessible
            mock_dt.timezone = timezone
            result = await svc.get_budget_status(monthly_budget=100.0)

        # 50 spent over ~5 days = $10/day * 30 days = $300 projected > $110
        # Should include a projection alert
        projection_alerts = [
            a for a in result["alerts"]
            if "projected" in a.get("message", "").lower()
        ]
        assert len(projection_alerts) >= 1

    @pytest.mark.asyncio
    async def test_projection_below_110_no_alert(self, monkeypatch):
        """Normal burn rate = no projection alert.

        "now" is pinned to mid-month so this exercises the genuine
        below-110% path (a stable, sub-budget burn rate) rather than
        depending on the real calendar. With "now" left floating this
        test fired a false projection alert on the 1st of the month,
        where month-to-date spend divided by a single elapsed day
        over-extrapolates (the 2026-06-01 CI flake).
        """
        from unittest.mock import patch
        _patch_month_api(monkeypatch, 10.0)
        svc = _make_service(db=_make_db())

        with patch("poindexter.services.cost_aggregation_service.datetime") as mock_dt:
            from datetime import datetime, timezone
            fixed_now = datetime(2026, 4, 15, 12, 0, 0, tzinfo=timezone.utc)
            mock_dt.now = MagicMock(return_value=fixed_now)
            mock_dt.side_effect = lambda *a, **k: datetime(*a, **k)
            mock_dt.timezone = timezone
            # $10 over 15 elapsed days = ~$0.67/day * 30 = ~$20 projected,
            # far below 110% of the $200 budget ($220) -> no alert.
            result = await svc.get_budget_status(monthly_budget=200.0)

        projection_alerts = [
            a for a in result["alerts"]
            if "projected" in a.get("message", "").lower()
        ]
        assert len(projection_alerts) == 0

    @pytest.mark.asyncio
    async def test_projection_first_days_of_month_no_false_alert(self, monkeypatch):
        """No projection alert in the first days of a month.

        Early in a month, dividing month-to-date spend by 1-2 elapsed
        days wildly over-projects a 30-day total (a single batch job
        looks like a runaway monthly trend). The projection alert must
        stay quiet during this warm-up window so it doesn't fire a
        false positive every month-start. This pins the service-side
        guard and reproduces the 2026-06-01 incident with a fixed clock.
        """
        from unittest.mock import patch
        # $10 spent on day 1 -> naive extrapolation is $300/mo, which would
        # trip 110% of the $200 budget ($220) WITHOUT the warm-up guard.
        _patch_month_api(monkeypatch, 10.0)
        svc = _make_service(db=_make_db())

        with patch("poindexter.services.cost_aggregation_service.datetime") as mock_dt:
            from datetime import datetime, timezone
            fixed_now = datetime(2026, 6, 1, 2, 0, 0, tzinfo=timezone.utc)
            mock_dt.now = MagicMock(return_value=fixed_now)
            mock_dt.side_effect = lambda *a, **k: datetime(*a, **k)
            mock_dt.timezone = timezone
            result = await svc.get_budget_status(monthly_budget=200.0)

        projection_alerts = [
            a for a in result["alerts"]
            if "projected" in a.get("message", "").lower()
        ]
        assert len(projection_alerts) == 0

    @pytest.mark.asyncio
    async def test_zero_budget_safe_percent_used(self, monkeypatch):
        """monthly_budget=0 should not divide by zero."""
        _patch_month_api(monkeypatch, 5.0)
        svc = _make_service(db=_make_db())

        result = await svc.get_budget_status(monthly_budget=0.0)
        assert result["percent_used"] == 0  # safe fallback
