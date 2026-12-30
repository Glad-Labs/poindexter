"""``get_budget`` must price electricity at the operator's rate, not the default."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

HERE = Path(__file__).resolve().parent
MCP_SERVER_DIR = HERE.parent
if str(MCP_SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(MCP_SERVER_DIR))

import server  # noqa: E402
from poindexter.services.site_config import SiteConfig  # noqa: E402


@pytest.mark.asyncio
async def test_get_budget_passes_the_loaded_settings() -> None:
    pool, cfg = object(), SiteConfig(initial_config={})
    totals = AsyncMock(return_value={"monthly_total_usd": 1.0})
    with (
        patch.object(server, "_get_pool", AsyncMock(return_value=pool)),
        patch.object(server, "_get_site_config", AsyncMock(return_value=cfg)),
        patch("poindexter.services.cost_aggregation_service.get_spend_totals", totals),
    ):
        out = await server.get_budget()

    assert json.loads(out)["monthly_total_usd"] == 1.0
    totals.assert_awaited_once_with(pool, site_config=cfg)
