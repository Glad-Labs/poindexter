"""``poindexter costs budget`` must survive the day the budget has an alert.

The API sends alerts as records. The command joined them as if they were
strings, so it crashed only when there was something to report.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from click.testing import CliRunner

from poindexter.cli.costs import costs_group

pytestmark = pytest.mark.unit


def _run(payload: dict):
    client = MagicMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=None)
    client.get = AsyncMock()
    client.json_or_raise = AsyncMock(return_value=payload)
    with patch("poindexter.cli.costs.WorkerClient", return_value=client):
        return CliRunner().invoke(costs_group, ["budget"])


def test_alerts_are_printed():
    result = _run(
        {
            "status": "warning",
            "alerts": [{"level": "warning", "message": "90% of monthly budget used ($13.60)"}],
        }
    )
    assert result.exit_code == 0, result.output
    assert "warning: 90% of monthly budget used ($13.60)" in result.output


def test_no_alerts_prints_no_alert_section():
    result = _run({"status": "healthy", "alerts": []})
    assert result.exit_code == 0, result.output
    assert "alerts" not in result.output
