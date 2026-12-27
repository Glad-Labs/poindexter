"""Migration 20261226_225339: the off-site config backup skips every virtualenv.

ISSUE: none filed. Found reviewing docs/operations/backups.md, which said the
config snapshot leaves virtualenvs out.

``offsite_backup_config_excludes`` named one of them, ``singer-venv``. Two more
have appeared under ``~/.poindexter`` since (``cli-venv``, ``oauth-venv``), so
every nightly snapshot carried 1.3 GB of installed Python packages that the
installers rebuild. The default now excludes ``*-venv``.

Only a row that still holds the old default is rewritten. ``seed_all_defaults``
never touches a row that exists, and any other list is an operator's choice.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

_KEY = "offsite_backup_config_excludes"
_OLD_ENTRY = "/config/poindexter/singer-venv"
_NEW_ENTRY = "/config/poindexter/*-venv"
_OLD_DEFAULT = (
    "/config/poindexter/backups,/config/poindexter/video,"
    "/config/poindexter/generated-images,/config/poindexter/generated-videos,"
    "/config/poindexter/podcast,/config/poindexter/demo-clips,"
    "/config/poindexter/singer-venv,/config/poindexter/deploy,"
    "/config/poindexter/build,/config/poindexter/logs,"
    "/config/poindexter/*.log,/config/poindexter/*.log.1,"
    "/config/claude/shell-snapshots,/config/claude/session-env,"
    "/config/claude/cache,/config/claude/uploads"
)
_NEW_DEFAULT = _OLD_DEFAULT.replace(_OLD_ENTRY, _NEW_ENTRY)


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
