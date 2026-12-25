"""Handler: ``retention.downsample``.

Keeps recent raw data, aggregates older data into a coarser rollup
table, then deletes the raw rows the rollup replaces. The classic
"store 1-minute GPU metrics for 30 days, hourly aggregates for 365".

Configuration lives in ``row.downsample_rule`` (jsonb):

.. code:: json

    {
      "keep_raw_days": 30,
      "rollup_table": "gpu_metrics_hourly",
      "rollup_interval": "1 hour",
      "aggregations": [
        {"col": "utilization_pct", "fn": "avg", "as": "avg_utilization"},
        {"col": "power_watts",     "fn": "max", "as": "peak_watts"}
      ],
      "group_by": []
    }

The handler:

1. Inserts aggregated rows into ``rollup_table`` for buckets older
   than ``keep_raw_days`` that don't already have a rollup row.
2. Deletes the raw rows of those same buckets.

Both steps run in one transaction and stop at the start of the bucket that
holds ``now() - keep_raw_days``, so **only whole buckets are rolled up**. Until
2026-12-25 the cutoff fell mid-bucket: a run rolled up the first part of an
hour, the next run found that hour already present, skipped it (``ON CONFLICT
DO NOTHING``) and then deleted the rest of it unrecorded. The bucket was also
always an hour, whatever ``rollup_interval`` said.

``rollup_interval`` is a whole number of seconds, minutes, hours, days or
weeks, or exactly ``1 month`` / ``1 year``.

The rollup table schema must be created separately by an explicit
migration — this handler doesn't auto-create. That's intentional:
every rollup schema decision (indexes, constraints, column types)
is a deliberate choice the operator should review.

``group_by`` is an optional list of extra column names to group by in
addition to the time bucket (e.g. ``["source", "metric_name"]`` for the
``sensor_samples_hourly`` rollup). When non-empty, those columns must
appear in the rollup table and the rollup table's UNIQUE constraint must
cover ``(bucket_start, <group_by columns...>)`` so the
``ON CONFLICT DO NOTHING`` idempotency works correctly. Defaults to
``[]`` (single time-bucket, no extra grouping).

``aggregations`` accepts ``avg``, ``min``, ``max``, ``sum``, ``count``
— same as the tests cover. Additional aggregation functions require
whitelist extension below.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from typing import Any

from poindexter.services.integrations.registry import register_handler
from poindexter.services.integrations.retention_backlog import (
    BacklogQuery,
    register_backlog,
    run_anchor,
)

logger = logging.getLogger(__name__)


_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)?$")
_ALLOWED_FNS = {"avg", "min", "max", "sum", "count"}
_INTERVAL_RE = re.compile(
    r"^(\d+)\s+(second|minute|hour|day|week|month|year)s?$", re.IGNORECASE
)


def _validate_identifier(value: str, field_name: str) -> str:
    if not value or not _IDENT_RE.match(value):
        raise ValueError(
            f"retention.downsample: invalid {field_name}={value!r}"
        )
    return value


def _parse_interval(value: str) -> tuple[int, str]:
    """``'30 minutes'`` → ``(30, 'minute')``; anything unsupported raises."""
    match = _INTERVAL_RE.match(value or "")
    count, unit = (int(match[1]), match[2].lower()) if match else (0, "")
    if count < 1 or (unit in ("month", "year") and count != 1):
        raise ValueError(
            f"retention.downsample: invalid rollup_interval={value!r} "
            "— expected e.g. '1 hour', '30 seconds', '7 days', '1 month'"
        )
    return count, unit


def _bucket_start(interval: str, expr: str) -> str:
    """SQL for the start of the ``interval`` bucket that holds ``expr``."""
    count, unit = _parse_interval(interval)
    if count == 1:
        return f"date_trunc('{unit}', {expr})"
    # 2001-01-01 is a Monday, so week buckets start on one, as date_trunc's do.
    return f"date_bin('{count} {unit}', {expr}, '2001-01-01')"


def _build_aggregations(rule_aggs: list[dict[str, Any]]) -> tuple[str, str]:
    """Return ``(select_exprs, insert_cols)`` SQL fragments.

    ``select_exprs`` is the SELECT-list form (``fn(col) AS alias, ...``)
    and ``insert_cols`` is the matching INSERT column-list form
    (``alias, ...``). Built together so the two stay in sync.
    """
    select_parts: list[str] = []
    insert_parts: list[str] = []
    for agg in rule_aggs:
        col = _validate_identifier(agg.get("col", ""), "aggregation.col")
        fn = (agg.get("fn") or "").lower()
        if fn not in _ALLOWED_FNS:
            raise ValueError(
                f"retention.downsample: aggregation fn={fn!r} "
                f"not in {sorted(_ALLOWED_FNS)}"
            )
        alias = agg.get("as") or f"{fn}_{col}"
        alias = _validate_identifier(alias, "aggregation.as")
        select_parts.append(f"{fn}({col}) AS {alias}")
        insert_parts.append(alias)
    if not select_parts:
        raise ValueError("retention.downsample: aggregations list is empty")
    return ", ".join(select_parts), ", ".join(insert_parts)


@register_handler("retention", "downsample")
async def downsample(
    payload: Any,
    *,
    site_config: Any,
    row: dict[str, Any],
    pool: Any,
) -> dict[str, Any]:
    """Aggregate old rows into ``rollup_table``, delete the raw ones."""
    if pool is None:
        raise RuntimeError("retention.downsample: pool unavailable")

    rule = row.get("downsample_rule") or {}
    if not isinstance(rule, dict) or not rule:
        raise ValueError("retention.downsample: downsample_rule is required")

    keep_raw_days = rule.get("keep_raw_days")
    if keep_raw_days is None:
        raise ValueError("retention.downsample: keep_raw_days is required")
    keep_raw_days = int(keep_raw_days)

    table_name = _validate_identifier(row.get("table_name") or "", "table_name")
    age_column = _validate_identifier(row.get("age_column") or "created_at", "age_column")
    rollup_table = _validate_identifier(rule.get("rollup_table") or "", "rollup_table")
    interval = str(rule.get("rollup_interval") or "")
    select_exprs, insert_cols = _build_aggregations(rule.get("aggregations") or [])

    raw_groups = rule.get("group_by") or []
    if not isinstance(raw_groups, list):
        raw_groups = []
    group_cols = [_validate_identifier(str(c), "group_by") for c in raw_groups]
    group_csv = ", ".join(group_cols)
    bucket = _bucket_start(interval, age_column)
    # now() is fixed for the whole transaction, so both statements below agree.
    cutoff = _bucket_start(interval, "now() - make_interval(days => $1)")

    config = row.get("config") or {}
    if not isinstance(config, dict):
        config = {}
    dry_run = bool(config.get("dry_run", False))

    async with pool.acquire() as conn, conn.transaction():
        # (1) How many raw rows would we affect?
        count_sql = (
            f"SELECT COUNT(*)::bigint FROM {table_name} "  # nosec B608  # table_name validated by _validate_identifier (regex whitelist)
            f"WHERE {age_column} < {cutoff}"
        )
        raw_count = int(await conn.fetchval(count_sql, keep_raw_days) or 0)

        if raw_count == 0:
            logger.info(
                "[retention.downsample] %s: nothing older than %d days",
                row.get("name"), keep_raw_days,
            )
            return {"rolled_up": 0, "deleted": 0, "bucket_interval": interval}

        if dry_run:
            logger.info(
                "[retention.downsample] %s: DRY RUN — %d raw rows would be "
                "bucketed into %s at %s and then deleted",
                row.get("name"), raw_count, rollup_table, interval,
            )
            return {
                "dry_run": True,
                "would_affect": raw_count,
                "bucket_interval": interval,
                "rolled_up": 0,
                "deleted": 0,
            }

        # (2) Insert rollup buckets that don't yet exist in the rollup
        # table. We rely on the rollup_table having a unique constraint
        # on (bucket_start[, group_by cols...]) so ON CONFLICT prevents
        # double-inserting the same bucket if the job overlaps itself.
        if group_csv:
            full_insert = f"bucket_start, {group_csv}, {insert_cols}"
            full_select = (
                f"{bucket} AS bucket_start, "
                f"{group_csv}, {select_exprs}"
            )
            group_by_clause = f"1, {group_csv}"
            conflict_target = f"(bucket_start, {group_csv})"
        else:
            full_insert = f"bucket_start, {insert_cols}"
            full_select = f"{bucket} AS bucket_start, {select_exprs}"
            group_by_clause = "1"
            conflict_target = "(bucket_start)"

        insert_sql = f"""
            INSERT INTO {rollup_table}
                ({full_insert})
            SELECT
                {full_select}
              FROM {table_name}
             WHERE {age_column} < {cutoff}
             GROUP BY {group_by_clause}
             ON CONFLICT {conflict_target} DO NOTHING
        """  # nosec B608  # rollup_table/age_column/table_name/insert_cols/group_csv validated by _validate_identifier; bucket/cutoff built by _bucket_start from a validated interval; select_exprs built by _build_aggregations against _ALLOWED_FNS whitelist
        insert_result = await conn.execute(insert_sql, keep_raw_days)
        try:
            rolled_up = int(insert_result.rsplit(" ", 1)[-1])
        except (ValueError, IndexError):
            rolled_up = 0

        # (3) Delete the raw rows we just aggregated.
        delete_sql = (
            f"DELETE FROM {table_name} "  # nosec B608  # table_name validated by _validate_identifier (regex whitelist)
            f"WHERE {age_column} < {cutoff}"
        )
        del_result = await conn.execute(delete_sql, keep_raw_days)
        try:
            deleted = int(del_result.rsplit(" ", 1)[-1])
        except (ValueError, IndexError):
            deleted = 0

    logger.info(
        "[retention.downsample] %s: rolled %d buckets into %s, deleted %d raw rows",
        row.get("name"), rolled_up, rollup_table, deleted,
    )
    return {
        "rolled_up": rolled_up,
        "deleted": deleted,
        "bucket_interval": interval,
    }


@register_backlog("downsample")
def downsample_backlog(row: Mapping[str, Any]) -> BacklogQuery | None:
    """Raw rows past ``keep_raw_days`` that the last pass left behind (poindexter#1067).

    The invariant is the rule's own: no raw bucket wholly older than
    ``keep_raw_days`` survives a pass, because the handler rolls those rows up
    and then deletes them. The bucket the cutoff falls in is kept on purpose. Anchored at the policy's ``last_run_at`` like ``ttl_prune`` — only
    rows that were ALREADY past the window when the pass ran count, so a
    high-inflow table (``gpu_metrics``, ``sensor_samples``) reads ~0 after a
    healthy pass instead of the minutes of inflow since. A rollup that keeps
    failing (bad aggregation, missing rollup table) leaves the raw rows in
    place and reads as a growing number here. ``dry_run`` deletes nothing by
    design, so it declares no backlog.
    """
    config = row.get("config") or {}
    if isinstance(config, dict) and bool(config.get("dry_run", False)):
        return None
    rule = row.get("downsample_rule") or {}
    if not isinstance(rule, dict) or rule.get("keep_raw_days") is None:
        return None
    keep_raw_days = int(rule["keep_raw_days"])
    table_name = _validate_identifier(row.get("table_name") or "", "table_name")
    age_column = _validate_identifier(row.get("age_column") or "created_at", "age_column")
    interval = str(rule.get("rollup_interval") or "")
    anchor = run_anchor(row.get("last_run_at"))
    if anchor is not None:
        return BacklogQuery(
            sql=(
                f"SELECT COUNT(*)::bigint FROM {table_name} "  # nosec B608  # identifiers validated by _validate_identifier
                f"WHERE {age_column} < "
                + _bucket_start(interval, "$2::timestamptz - make_interval(days => $1)")
            ),
            params=(keep_raw_days, anchor),
        )
    return BacklogQuery(
        sql=(
            f"SELECT COUNT(*)::bigint FROM {table_name} "  # nosec B608  # identifiers validated by _validate_identifier
            f"WHERE {age_column} < "
            + _bucket_start(interval, "now() - make_interval(days => $1)")
        ),
        params=(keep_raw_days,),
    )
