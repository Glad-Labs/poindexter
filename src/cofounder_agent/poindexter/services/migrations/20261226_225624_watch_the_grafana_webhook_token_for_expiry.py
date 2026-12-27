"""Migration 20261226_225624: watch the Grafana webhook token for expiry.

ISSUE: none filed. Found reviewing docs/operations/oauth-grafana.md.

Grafana sends its alerts to the worker with a long-lived token
(``grafana_webhook_oauth_jwt``) that expires on a fixed date. Nothing watched
that date: once it passes, the worker answers every Grafana alert with 401 and
the alerts stop, quietly. ``check_credential_expiry`` already warns three weeks
ahead for the keys in ``credential_expiry_watch_keys``; this adds the token to
a row that still holds the old default. Any other list is an operator's choice.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

_KEY = "credential_expiry_watch_keys"
_OLD_DEFAULT = "lemon_squeezy_api_key"
_NEW_DEFAULT = "lemon_squeezy_api_key,grafana_webhook_oauth_jwt"


async def _swap(pool, old: str, new: str) -> None:
    async with pool.acquire() as conn:
        result = await conn.execute(
            "UPDATE app_settings SET value = $1, updated_at = now() "
            "WHERE key = $2 AND value = $3",
            new,
            _KEY,
            old,
        )
    logger.info("Migration %s: %s -> %s", __name__, _KEY, result)


async def up(pool) -> None:
    """Rewrite the row if it still holds the old default. Idempotent."""
    await _swap(pool, _OLD_DEFAULT, _NEW_DEFAULT)


async def down(pool) -> None:
    await _swap(pool, _NEW_DEFAULT, _OLD_DEFAULT)
