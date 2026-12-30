"""``poindexter retention run --dry-run`` deletes nothing, whichever handler runs.

It set ``config.dry_run`` on the row and reverted it. Two handlers never read
the flag, so they deleted for real; the revert also cleared a flag an operator
had set on purpose, which put that policy live.
"""

from __future__ import annotations

import importlib
import inspect
import json
import pkgutil
import uuid

import pytest

from poindexter.services.integrations import handlers
from poindexter.services.integrations.retention_runner import DRY_RUN_HANDLERS, run_all

pytestmark = [pytest.mark.integration_db, pytest.mark.asyncio(loop_scope="session")]


async def _policy(pool, handler: str, config: dict, *, enabled: bool, table: str = "embeddings") -> str:
    name = f"dry-run-test-{uuid.uuid4()}"
    await pool.execute(
        "INSERT INTO retention_policies "
        "(name, handler_name, table_name, age_column, ttl_days, enabled, config) "
        "VALUES ($1, $2, $3, 'created_at', 1, $4, $5::jsonb)",
        name, handler, table, enabled, json.dumps(config),
    )
    return name


async def _run(pool, name: str):
    handlers.load_all()
    return (await run_all(pool, only_names=[name], dry_run=True)).policies


async def _untouched(pool, name: str, config: dict) -> None:
    row = await pool.fetchrow(
        "SELECT config::text, total_runs, last_run_at FROM retention_policies WHERE name = $1", name,
    )
    assert json.loads(row["config"]) == config
    assert (row["total_runs"], row["last_run_at"]) == (0, None)


async def test_orphan_prune_counts_and_keeps_the_rows(test_pool):
    source_id = str(uuid.uuid4())
    await test_pool.execute(
        "INSERT INTO embeddings (source_table, source_id, content_hash, embedding_model, text_preview, embedding) "
        "VALUES ('posts', $1, $1, 'test', 'x', array_fill(0.1::real, ARRAY[768])::vector)",
        source_id,
    )
    config = {"source_table": "posts"}
    name = await _policy(test_pool, "embeddings_orphan_prune", config, enabled=False)
    try:
        (result,) = await _run(test_pool, name)
        assert result.ok and result.detail["would_delete"] >= 1
        assert await test_pool.fetchval(
            "SELECT count(*) FROM embeddings WHERE source_id = $1", source_id,
        ) == 1
        await _untouched(test_pool, name, config)
    finally:
        await test_pool.execute("DELETE FROM embeddings WHERE source_id = $1", source_id)
        await test_pool.execute("DELETE FROM retention_policies WHERE name = $1", name)


async def test_a_handler_with_no_dry_run_is_not_called(test_pool):
    config = {"source_table": "claude_sessions"}
    name = await _policy(test_pool, "embeddings_collapse", config, enabled=True)
    try:
        (result,) = await _run(test_pool, name)
        assert result.detail == {"not_run": "embeddings_collapse has no dry run"}
        await _untouched(test_pool, name, config)
    finally:
        await test_pool.execute("DELETE FROM retention_policies WHERE name = $1", name)


async def test_a_flag_the_operator_set_survives(test_pool):
    config = {"dry_run": True}
    name = await _policy(test_pool, "ttl_prune", config, enabled=True, table="audit_log")
    await test_pool.execute(
        "UPDATE retention_policies SET age_column = 'timestamp' WHERE name = $1", name,
    )
    try:
        (result,) = await _run(test_pool, name)
        assert result.ok, result.error
        assert result.detail["dry_run"] is True
        await _untouched(test_pool, name, config)
    finally:
        await test_pool.execute("DELETE FROM retention_policies WHERE name = $1", name)


async def test_the_list_names_exactly_the_handlers_that_read_the_flag():
    reads = {
        info.name.removeprefix("retention_")
        for info in pkgutil.iter_modules(handlers.__path__)
        if info.name.startswith("retention_") and 'config.get("dry_run"' in inspect.getsource(
            importlib.import_module(f"{handlers.__name__}.{info.name}"),
        )
    }
    assert reads == DRY_RUN_HANDLERS
