"""Migration 20270101_135358: degree units reach an existing tts_unit_expansions row."""

from __future__ import annotations

import importlib.util
import json
from contextlib import asynccontextmanager
from pathlib import Path

import pytest

import poindexter.services as services_pkg

_MIGRATION = (
    Path(services_pkg.__file__).parent
    / "migrations"
    / "20270101_135358_add_degree_units_to_tts_unit_expansions.py"
)


def _load():
    spec = importlib.util.spec_from_file_location("_mig_degree_units", _MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _Pool:
    def __init__(self, value):
        self.value = value
        self.writes = 0

    @asynccontextmanager
    async def acquire(self):
        yield self

    async def fetchval(self, _sql, _key):
        return self.value

    async def execute(self, _sql, _key, value):
        self.value = value
        self.writes += 1


@pytest.mark.asyncio
async def test_adds_missing_units_keeps_operator_spelling_and_is_idempotent():
    pool = _Pool(json.dumps({"GB/s": "gigabytes per second", "°C": "degrees"}))
    await _load().up(pool)
    units = json.loads(pool.value)
    assert units["GB/s"] == "gigabytes per second"
    assert units["°C"] == "degrees"
    assert units["°C/W"] == "degrees Celsius per watt"
    assert units["°F"] == "degrees Fahrenheit"
    await _load().up(pool)
    assert pool.writes == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("value", [None, "", "not json", "[]"])
async def test_leaves_a_missing_empty_or_unreadable_row_alone(value):
    pool = _Pool(value)
    await _load().up(pool)
    assert pool.writes == 0
    assert pool.value == value
