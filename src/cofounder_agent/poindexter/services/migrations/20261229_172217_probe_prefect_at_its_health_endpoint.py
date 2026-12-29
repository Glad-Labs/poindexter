"""Migration 20261229_172217_probe_prefect_at_its_health_endpoint: probe Prefect at its health endpoint

``prefect_api_base_url`` is the API's base path, which has no handler of its
own. Prefect 3.6 answered it with the web UI's page, so the brain's operator URL
probe read it as alive. Since the move to 3.8.9 (2026-12-29) a plain request
there is a 404 and the probe would page about a healthy server. Like the other
bare base URLs, it now gets an override that asks ``/api/health``.

Fresh installs take the same entry from ``0000_baseline.seeds.sql``.
"""

from __future__ import annotations

import json
import logging

logger = logging.getLogger(__name__)

SETTING = "operator_url_probe_target_overrides"
TARGET = "prefect_api_base_url"
OVERRIDE = {
    "method": "GET",
    "probe_url": "http://prefect-server:4200/api/health",
    "reason": (
        "The Prefect API base path has no handler of its own: since server 3.8 a bare "
        "request to /api answers 404 (3.6 served the web UI's page there). /api/health "
        "is the liveness endpoint (200)."
    ),
}


async def up(pool) -> None:
    """Add the override unless one is already set. Safe to re-run."""
    async with pool.acquire() as conn:
        raw = await conn.fetchval("SELECT value FROM app_settings WHERE key = $1", SETTING)
        try:
            overrides = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            overrides = None
        if raw is None or not isinstance(overrides, dict) or TARGET in overrides:
            logger.info("Migration probe_prefect_at_its_health_endpoint: nothing to add")
            return
        overrides[TARGET] = OVERRIDE
        await conn.execute(
            "UPDATE app_settings SET value = $2, updated_at = NOW() WHERE key = $1",
            SETTING, json.dumps(overrides),
        )
    logger.info("Migration probe_prefect_at_its_health_endpoint: override added")
