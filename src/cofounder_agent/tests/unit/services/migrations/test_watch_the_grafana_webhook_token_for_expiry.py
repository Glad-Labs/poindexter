"""The Grafana webhook token is on the credential-expiry watch list."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from poindexter.services.settings_defaults import DEFAULTS

_BACKEND = Path(__file__).resolve().parents[4]
_KEY = "credential_expiry_watch_keys"
_MIGRATION = next(
    (_BACKEND / "poindexter/services/migrations").glob("*_watch_the_grafana_webhook_token_for_expiry.py")
)


def _load():
    spec = importlib.util.spec_from_file_location(_MIGRATION.stem, _MIGRATION)
    module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


class _Pool:
    """Applies the migration's one compare-and-swap UPDATE to a dict."""

    def __init__(self, value: str) -> None:
        self.value = value

    def acquire(self):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_exc) -> None:
        return None

    async def execute(self, _sql: str, new: str, key: str, old: str) -> str:
        assert key == _KEY
        if self.value != old:
            return "UPDATE 0"
        self.value = new
        return "UPDATE 1"


def test_the_token_is_watched_by_default() -> None:
    assert "grafana_webhook_oauth_jwt" in DEFAULTS[_KEY].split(",")


@pytest.mark.asyncio
async def test_old_default_is_rewritten_to_the_current_default_and_back() -> None:
    migration = _load()
    pool = _Pool(migration._OLD_DEFAULT)
    await migration.up(pool)
    assert pool.value == DEFAULTS[_KEY]
    await migration.up(pool)
    assert pool.value == DEFAULTS[_KEY]
    await migration.down(pool)
    assert pool.value == migration._OLD_DEFAULT


@pytest.mark.asyncio
async def test_an_operators_own_list_is_left_alone() -> None:
    pool = _Pool("some_other_key")
    await _load().up(pool)
    assert pool.value == "some_other_key"
