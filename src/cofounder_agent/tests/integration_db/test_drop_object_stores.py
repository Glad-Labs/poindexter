"""integration_db: the unused ``object_stores`` table is gone, and can come back.

Runs the real migration against the migrated test database; ``test_txn`` rolls
everything back.
"""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest

pytestmark = [
    pytest.mark.integration_db,
    pytest.mark.asyncio(loop_scope="session"),
]

migration = importlib.import_module("poindexter.services.migrations.20261226_013208_drop_the_object_stores_table_nothing_reads")
_BASELINE = Path(migration.__file__).with_name("0000_baseline.schema.sql")


class _TxnPool:
    def __init__(self, conn):
        self._conn = conn

    def acquire(self):
        return self

    async def __aenter__(self):
        return self._conn

    async def __aexit__(self, *a):
        return False


async def _exists(conn) -> tuple[bool, bool]:
    return (
        await conn.fetchval("SELECT to_regclass('object_stores') IS NOT NULL"),
        await conn.fetchval("SELECT to_regproc('object_stores_touch_updated_at') IS NOT NULL"),
    )


async def _shape(conn) -> tuple[list, list, list]:
    """Columns, indexes and triggers, as Postgres itself describes them."""
    return (
        [tuple(r) for r in await conn.fetch(
            "SELECT column_name, data_type, is_nullable, column_default "
            "FROM information_schema.columns WHERE table_name = 'object_stores' ORDER BY 1")],
        [r[0] for r in await conn.fetch(
            "SELECT indexdef FROM pg_indexes WHERE tablename = 'object_stores' ORDER BY 1")],
        [r[0] for r in await conn.fetch(
            "SELECT pg_get_triggerdef(oid) FROM pg_trigger "
            "WHERE tgrelid = 'object_stores'::regclass AND NOT tgisinternal")],
    )


async def test_a_migrated_database_has_neither_the_table_nor_its_function(test_txn):
    assert await _exists(test_txn) == (False, False)
    await migration.up(_TxnPool(test_txn))  # a second run is harmless


async def test_down_restores_what_the_baseline_creates_and_up_removes_it_again(test_txn):
    await migration.down(_TxnPool(test_txn))
    restored = await _shape(test_txn)
    await test_txn.execute("INSERT INTO object_stores (name, provider, bucket) VALUES ('a', 's3', 'b')")
    await migration.up(_TxnPool(test_txn))
    assert await _exists(test_txn) == (False, False)

    statements = [
        s for s in importlib.import_module("poindexter.services.migrations.0000_baseline")
        ._split_sql_statements(_BASELINE.read_text(encoding="utf-8")) if "object_stores" in s
    ]
    assert len(statements) >= 6
    for statement in statements:
        await test_txn.execute(statement)
    assert restored == await _shape(test_txn)
