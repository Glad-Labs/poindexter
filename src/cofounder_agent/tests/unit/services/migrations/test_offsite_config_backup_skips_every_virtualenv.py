"""The off-site config backup leaves out every virtualenv, not one by name."""

from __future__ import annotations

import importlib.util
import re
from fnmatch import fnmatch
from pathlib import Path

import pytest

from poindexter.services.settings_defaults import DEFAULTS

_BACKEND = Path(__file__).resolve().parents[4]
_KEY = "offsite_backup_config_excludes"
_MIGRATION = next(
    (_BACKEND / "poindexter/services/migrations").glob("*_offsite_config_backup_skips_every_virtualenv.py")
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


@pytest.mark.parametrize("venv", ["cli-venv", "oauth-venv", "singer-venv"])
def test_default_excludes_every_venv(venv: str) -> None:
    patterns = DEFAULTS[_KEY].split(",")
    assert any(fnmatch(f"/config/poindexter/{venv}", p) for p in patterns)


def test_the_runner_script_ships_the_same_default() -> None:
    script = _BACKEND.parents[1] / "scripts/backup-offsite/run.sh"
    match = re.search(r'^DEFAULT_CONFIG_EXCLUDES="([^"]+)"', script.read_text(encoding="utf-8"), re.M)
    assert match and match.group(1) == DEFAULTS[_KEY]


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
    pool = _Pool("/config/poindexter/backups")
    await _load().up(pool)
    assert pool.value == "/config/poindexter/backups"
