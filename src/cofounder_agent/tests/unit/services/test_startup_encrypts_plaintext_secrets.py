"""The worker encrypts ``is_secret`` rows left in the clear, on every boot.

``migrate_plaintext_secrets`` was documented as a boot step from the day it was
written and had no caller, so two credentials a script inserted unencrypted
stayed readable in ``app_settings``.
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from poindexter.utils.startup_manager import StartupManager


async def _boot(encrypt: AsyncMock) -> object:
    conn = object()
    pool = MagicMock()
    pool.acquire.return_value.__aenter__ = AsyncMock(return_value=conn)
    pool.acquire.return_value.__aexit__ = AsyncMock(return_value=False)
    manager = StartupManager.__new__(StartupManager)
    manager.database_service = SimpleNamespace(pool=pool)
    with (
        patch("poindexter.services.migrations.run_migrations", AsyncMock()),
        patch("poindexter.services.settings_defaults.seed_all_defaults", AsyncMock(return_value=0)),
        patch("poindexter.services.settings_defaults.apply_operator_overrides", AsyncMock(return_value=0)),
        patch("poindexter.services.local_site.fill_local_site_identity", AsyncMock()),
        patch("poindexter.plugins.secrets.migrate_plaintext_secrets", encrypt),
    ):
        await manager._run_migrations()
    return conn


@pytest.mark.asyncio
async def test_boot_encrypts_leftover_plaintext_secrets():
    encrypt = AsyncMock(return_value=2)
    conn = await _boot(encrypt)
    encrypt.assert_awaited_once_with(conn)


@pytest.mark.asyncio
async def test_a_missing_key_does_not_stop_the_worker():
    await _boot(AsyncMock(side_effect=RuntimeError("POINDEXTER_SECRET_KEY env var is required")))
