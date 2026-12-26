"""Rotating the key that encrypts app_settings secrets is all or nothing."""

import asyncpg
import pytest
import pytest_asyncio

from poindexter.plugins.secrets import rotate_key

pytestmark = [
    pytest.mark.integration_db,
    pytest.mark.asyncio(loop_scope="session"),
]

_OLD, _NEW = "old-key-0000000000000000", "new-key-1111111111111111"
_READ = "SELECT pgp_sym_decrypt(decode(substr(value, 8), 'base64'), $2)::text FROM app_settings WHERE key = $1"


@pytest_asyncio.fixture(loop_scope="session")
async def conn(test_pool):
    """Only this test's secrets exist, and everything is undone afterwards."""
    async with test_pool.acquire() as c:
        tx = c.transaction()
        await tx.start()
        await c.execute("UPDATE app_settings SET is_secret = FALSE WHERE is_secret")
        try:
            yield c
        finally:
            await tx.rollback()


async def _add(conn, key, value, enc_key):
    await conn.execute(
        "INSERT INTO app_settings (key, value, is_secret) "
        "VALUES ($1, 'enc:v1:' || encode(pgp_sym_encrypt($2, $3), 'base64'), TRUE)",
        key, value, enc_key,
    )


async def test_every_secret_moves_to_the_new_key(conn):
    await _add(conn, "rot_a", "value-a", _OLD)
    await _add(conn, "rot_b", "value-b", _OLD)
    assert await rotate_key(conn, _OLD, _NEW) == 2
    assert [await conn.fetchval(_READ, k, _NEW) for k in ("rot_a", "rot_b")] == ["value-a", "value-b"]


async def test_one_unreadable_secret_leaves_all_of_them_on_the_old_key(conn):
    await _add(conn, "rot_a", "value-a", _OLD)
    await _add(conn, "rot_b", "value-b", "some-other-key")
    await _add(conn, "rot_c", "value-c", _OLD)
    with pytest.raises(asyncpg.PostgresError):
        await rotate_key(conn, _OLD, _NEW)
    assert [await conn.fetchval(_READ, k, _OLD) for k in ("rot_a", "rot_c")] == ["value-a", "value-c"]
