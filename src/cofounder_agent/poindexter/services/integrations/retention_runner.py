"""Retention runner — walk enabled policies and execute their handlers.

Single entry point for lifecycle management. Intended to be called
once a day by the scheduler (or on demand via ``poindexter retention
run``). For each enabled row in ``retention_policies``, looks up the
handler by name, invokes it with the row as config, and records
success/failure counters on the row.

Isolation: a failure on one policy doesn't kill the run — the runner
records the error on that row and continues. The policy's
``last_error`` surfaces the issue on the Integration Health dashboard.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from poindexter.services.integrations import registry

logger = logging.getLogger(__name__)

#: Handlers that read ``config.dry_run``. A dry run never calls any other one:
#: it would do its real deletes.
DRY_RUN_HANDLERS = frozenset({
    "checkpoint_prune", "downsample", "embeddings_orphan_prune",
    "summarize_to_table", "ttl_prune",
})


@dataclass
class PolicyResult:
    name: str
    ok: bool
    duration_ms: int
    deleted: int = 0
    summarized: int = 0
    error: str | None = None
    #: Dry run only: what the handler said it would do, or why it was not asked.
    detail: dict[str, Any] | None = None


@dataclass
class RunSummary:
    policies: list[PolicyResult]
    total_deleted: int
    total_summarized: int
    total_failed: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "policies": [p.__dict__ for p in self.policies],
            "total_deleted": self.total_deleted,
            "total_summarized": self.total_summarized,
            "total_failed": self.total_failed,
        }


async def run_all(
    pool: Any,
    *,
    site_config: Any = None,
    only_names: list[str] | None = None,
    dry_run: bool = False,
) -> RunSummary:
    """Execute every enabled retention policy once.

    Args:
        pool: asyncpg pool for row lookup + handler dispatch.
        site_config: SiteConfig (handlers that need external config).
        only_names: restrict to these row names (CLI "run <name>" path). They
            run now, whatever their ``min_interval_hours`` says.
        dry_run: report what each policy would do and write nothing, not even
            the row's run counters. The flag goes on the row in memory, so a
            scheduled run at the same moment still deletes for real, and a
            crash can't leave a policy switched off. A policy named here may
            be disabled: this is how you check one before enabling it.

    Returns a :class:`RunSummary` describing per-policy outcomes.
    """
    rows = (
        await _load_enabled_policies(pool, only_names, include_disabled=True)
        if dry_run and only_names
        else await _load_enabled_policies(pool, only_names)
    )
    results: list[PolicyResult] = []
    total_deleted = total_summarized = total_failed = 0

    for row in rows:
        name = row["name"]

        # Per-policy cadence throttle: skip if last run was within min_interval_hours.
        min_h = row.get("min_interval_hours")
        last_ran = row.get("last_run_at")
        if min_h and last_ran and not only_names and not dry_run:
            if last_ran.tzinfo is None:
                last_ran = last_ran.replace(tzinfo=timezone.utc)
            next_due = last_ran + timedelta(hours=float(min_h))
            if datetime.now(timezone.utc) < next_due:
                logger.debug("[retention-runner] %s: not due for %.0fh", name, min_h)
                continue

        if dry_run:
            if row["handler_name"] not in DRY_RUN_HANDLERS:
                results.append(PolicyResult(
                    name=name, ok=True, duration_ms=0,
                    detail={"not_run": f"{row['handler_name']} has no dry run"},
                ))
                continue
            config = row.get("config")
            row = {**row, "config": {**(config if isinstance(config, dict) else {}), "dry_run": True}}

        start = time.perf_counter()
        try:
            result = await registry.dispatch(
                "retention",
                row["handler_name"],
                None,  # payload unused for retention handlers
                site_config=site_config,
                row=dict(row),
                pool=pool,
            )
            duration_ms = int((time.perf_counter() - start) * 1000)
            deleted = int(result.get("deleted", 0)) if isinstance(result, dict) else 0
            summarized = (
                int(result.get("summarized", 0)) if isinstance(result, dict) else 0
            )
            total_deleted += deleted
            total_summarized += summarized
            if dry_run:
                results.append(PolicyResult(
                    name=name, ok=True, duration_ms=duration_ms, detail=dict(result),
                ))
                continue
            await _record_success(pool, row["id"], duration_ms, deleted, summarized)
            results.append(
                PolicyResult(
                    name=name, ok=True, duration_ms=duration_ms,
                    deleted=deleted, summarized=summarized,
                )
            )
            logger.info(
                "[retention-runner] %s: deleted=%d summarized=%d (%dms)",
                name, deleted, summarized, duration_ms,
            )
        except Exception as exc:
            duration_ms = int((time.perf_counter() - start) * 1000)
            total_failed += 1
            err = f"{type(exc).__name__}: {exc}"
            if not dry_run:
                await _record_failure(pool, row["id"], duration_ms, err)
            results.append(
                PolicyResult(
                    name=name, ok=False, duration_ms=duration_ms, error=err,
                )
            )
            logger.warning(
                "[retention-runner] %s failed: %s", name, err, exc_info=True,
            )

    return RunSummary(
        policies=results,
        total_deleted=total_deleted,
        total_summarized=total_summarized,
        total_failed=total_failed,
    )


async def _load_enabled_policies(
    pool: Any, only_names: list[str] | None, *, include_disabled: bool = False,
) -> list[dict[str, Any]]:
    if pool is None:
        return []
    if only_names:
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT * FROM retention_policies
                 WHERE (enabled = TRUE OR $2::boolean) AND name = ANY($1::text[])
              ORDER BY name
                """,
                only_names, include_disabled,
            )
    else:
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT * FROM retention_policies
                 WHERE enabled = TRUE
              ORDER BY name
                """,
            )
    # asyncpg returns JSONB columns as raw JSON strings unless a codec
    # is registered on the pool. Handlers expect dicts (downsample reads
    # `row["downsample_rule"]["aggregations"]`, summarize_to_table reads
    # `row["config"]["bucket"]`), so parse JSONB columns once here. Same
    # fix as outbound_dispatcher._load_row (PR #133).
    out = []
    for r in rows:
        d = dict(r)
        for k in ("downsample_rule", "config", "metadata"):
            v = d.get(k)
            if isinstance(v, str) and v:
                try:
                    d[k] = json.loads(v)
                except json.JSONDecodeError as exc:
                    # poindexter#455 — used to be silent. Same rationale
                    # as tap_runner: a malformed JSONB cell hands a string
                    # to handlers that index into the dict, so the loud
                    # error appears in the handler, not here — log here
                    # to make the bad row identifiable.
                    logger.warning(
                        "[retention-runner] policy %r has malformed JSONB "
                        "in %r (%s) — leaving raw string; handler will "
                        "likely raise downstream",
                        d.get("name"), k, exc,
                    )
        out.append(d)
    return out


async def _record_success(
    pool: Any,
    row_id: Any,
    duration_ms: int,
    deleted: int,
    summarized: int,
) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            """
            UPDATE retention_policies
               SET last_run_at = now(),
                   last_run_duration_ms = $2,
                   last_run_deleted = $3,
                   last_run_summarized = $4,
                   last_error = NULL,
                   total_runs = total_runs + 1,
                   total_deleted = total_deleted + $3
             WHERE id = $1
            """,
            row_id, duration_ms, deleted, summarized,
        )


async def _record_failure(
    pool: Any,
    row_id: Any,
    duration_ms: int,
    error: str,
) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            """
            UPDATE retention_policies
               SET last_run_at = now(),
                   last_run_duration_ms = $2,
                   last_error = $3,
                   total_runs = total_runs + 1
             WHERE id = $1
            """,
            row_id, duration_ms, error,
        )
