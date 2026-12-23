"""integration_db: what the Grafana "Daily Cost Spike" rule sums, on real Postgres.

``cost_logs`` holds paid model calls and the brain's wall-power rows side by
side, both with a real ``cost_usd``. The rule is about paid calls. It summed
both until 2026-12-23: electricity was $1.16 of the $2.73 it saw in a day, so
it would have fired at $3.84 of API spend against a $5 threshold.

The SQL is read out of the template that Grafana is provisioned from, so this
fails if the rule is edited back. Rows are inserted inside ``test_txn`` and
the test measures the change they make; the tier shares one database.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from poindexter.services.grafana_alert_builder import (
    DEFAULT_GRAFANA_THRESHOLDS,
    _substitute_thresholds,
)

pytestmark = [
    pytest.mark.integration_db,
    pytest.mark.asyncio(loop_scope="session"),
]


def _template() -> Path:
    for parent in Path(__file__).resolve().parents:
        candidate = (
            parent / "infrastructure" / "grafana" / "provisioning"
            / "alerting" / "alert-rules.yml.tmpl"
        )
        if candidate.is_file():
            return candidate
    raise AssertionError("alert-rules.yml.tmpl not found above this test")


def _cost_spike_sql() -> str:
    rendered = _substitute_thresholds(
        _template().read_text(encoding="utf-8"), DEFAULT_GRAFANA_THRESHOLDS,
    )
    doc = yaml.safe_load(rendered)
    rules = [r for g in doc["groups"] for r in g["rules"]]
    (rule,) = [r for r in rules if r["uid"] == "brain-daily-cost-spike"]
    (sql,) = [d["model"]["rawSql"] for d in rule["data"] if "rawSql" in d["model"]]
    return sql


async def _cost_row(conn, *, provider: str, cost_type: str, usd: float) -> None:
    await conn.execute(
        """
        INSERT INTO cost_logs (phase, model, provider, cost_usd, cost_type)
        VALUES ('cost_spike_rule_test', 'test-model', $1, $2, $3)
        """,
        provider, usd, cost_type,
    )


async def test_electricity_rows_do_not_count_as_api_spend(test_txn):
    sql = _cost_spike_sql()
    before = float(await test_txn.fetchval(sql))

    await _cost_row(test_txn, provider="litellm", cost_type="inference", usd=0.50)
    await _cost_row(test_txn, provider="anthropic", cost_type="inference", usd=0.25)
    await _cost_row(
        test_txn, provider="electricity", cost_type="electricity_idle", usd=3.00,
    )
    await _cost_row(
        test_txn, provider="electricity", cost_type="electricity_active", usd=4.00,
    )

    after = float(await test_txn.fetchval(sql))
    assert after - before == pytest.approx(0.75)
