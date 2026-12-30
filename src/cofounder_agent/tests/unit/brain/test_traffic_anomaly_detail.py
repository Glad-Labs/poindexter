"""The traffic probe's message must say which way traffic moved.

It printed the size of the drop, so a day with twice the usual views read
"-102% change" in ``poindexter doctor``.
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from poindexter.brain.health_probes import probe_traffic_anomaly


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("last_24h", "ok", "expected"),
    [
        (64, True, "(+100%)"),
        (24, True, "(-25%)"),
        (8, False, "(75% drop — ANOMALY)"),
    ],
)
async def test_detail_says_which_way_traffic_moved(last_24h, ok, expected):
    pool = AsyncMock()
    pool.fetchrow.return_value = {"last_24h": last_24h, "daily_avg": 32}

    result = await probe_traffic_anomaly(pool)

    assert result["ok"] is ok
    assert result["detail"].endswith(expected)
