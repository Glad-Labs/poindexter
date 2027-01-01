"""Migration 20270101_230856_report_worker_stalls_after_fifteen_seconds: report worker stalls after fifteen seconds

``worker_hang_dump_seconds`` was 300, longer than any freeze the worker has had,
so a job that held it for over a minute every morning left no trace. The seeder
never changes a row that exists, so this moves it to the new default of 15. A
value somebody chose stays.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


async def up(pool) -> None:
    """Safe to re-run: the second pass finds no row at the old default."""
    async with pool.acquire() as conn:
        result = await conn.execute(
            "UPDATE app_settings SET value = '15', updated_at = NOW() "
            "WHERE key = 'worker_hang_dump_seconds' AND value = '300'"
        )
    logger.info("worker_hang_dump_seconds 300 -> 15: %s", result)


async def down(pool) -> None:
    """Back to the old default, for a row still at the new one."""
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE app_settings SET value = '300', updated_at = NOW() "
            "WHERE key = 'worker_hang_dump_seconds' AND value = '15'"
        )
