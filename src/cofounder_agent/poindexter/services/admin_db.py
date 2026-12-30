"""
Admin Database Module

Handles administrative database operations including:
- Logging and audit trails
- Financial tracking and cost management
- Agent status monitoring
- System settings management
- Health checks
"""

import json
import time
from datetime import datetime, timezone
from typing import Any

from asyncpg import Pool

from poindexter.plugins.secrets import encrypt_if_secret
from poindexter.schemas.database_response_models import (
    CostLogResponse,
    SettingResponse,
    TaskCostBreakdownResponse,
)
from poindexter.schemas.model_converter import ModelConverter
from poindexter.services.logger_config import get_logger
from poindexter.services.settings_categories import resolve_category
from poindexter.services.settings_read_sink import record_read
from poindexter.utils.exception_format import describe_exception

from .database_mixin import DatabaseServiceMixin
from .decorators import log_query_performance

logger = get_logger(__name__)


async def _mirror_model_performance(conn: Any, cost_log: dict[str, Any]) -> None:
    """Mirror a cost row into ``model_performance`` (router-learning signal;
    internal tracker Phase 3.A1).

    Best-effort — **never raises**, so a mirror failure never breaks the
    hot-path :meth:`AdminDatabase.log_cost` — but a failure is surfaced as a
    non-paging ``info`` finding so a persistent schema/constraint break in the
    learning substrate does not degrade the model router in the dark (batch-6
    ``_record_capability_outcomes`` precedent). The primary ``cost_logs`` write
    has already succeeded by the time ``log_cost`` calls this, so the pool is
    healthy and ``emit_finding`` (an ``audit_log`` write) will land.
    """
    try:
        await conn.execute(
            """
            INSERT INTO model_performance (
                model_name, task_type, task_id,
                quality_score, generation_time_ms,
                tokens_input, tokens_output, cost_usd,
                gpu_watts_avg, electricity_cost_usd
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
            """,
            cost_log["model"],
            cost_log.get("task_type") or cost_log.get("phase") or "blog_post",
            str(cost_log["task_id"]) if cost_log.get("task_id") else None,
            cost_log.get("quality_score"),
            cost_log.get("duration_ms"),
            cost_log.get("input_tokens", 0),
            cost_log.get("output_tokens", 0),
            float(cost_log.get("cost_usd", 0.0)),
            cost_log.get("gpu_watts_avg"),
            # Per-call electricity is no longer carried on the inference row's
            # cost_usd. Under the P1 write invariant a local call logs
            # cost_usd=0 and its electricity is attributed to
            # cost_logs.electricity_kwh (summed via the cost_ledger seam), while
            # the brain's measured PSU rows are the bill. Mirror 0.0; read
            # electricity from the ledger / electricity_kwh, not this column.
            0.0,
        )
    except Exception as mp_err:  # noqa: BLE001 — mirror is additive; never break log_cost
        logger.debug(
            "[log_cost] model_performance mirror write failed (non-fatal): %s",
            mp_err,
        )
        from poindexter.utils.findings import emit_finding

        emit_finding(
            source="services.admin_db",
            kind="model_performance_mirror_write_failed",
            title="model_performance mirror write failed in log_cost",
            body=(
                f"The additive model_performance mirror write raised "
                f"{describe_exception(mp_err)}. The primary cost_logs row "
                f"was written (accounting is intact), but the router-learning "
                f"mirror row was dropped. A persistent failure here silently "
                f"degrades the model-performance feedback signal. Likely causes: "
                f"model_performance schema drift, a constraint/NOT NULL "
                f"violation, or a column type mismatch."
            ),
            severity="info",
            dedup_key=f"model_performance_mirror_write_failed:{type(mp_err).__name__}",
            extra={"error_type": type(mp_err).__name__, "model": cost_log.get("model")},
        )


async def _mirror_routing_outcome(conn: Any, cost_log: dict[str, Any]) -> None:
    """Mirror a routing decision into ``routing_outcomes`` — one row per
    decision so the ML gateway (GH#32) can learn ``(task_type, model) ->
    outcome``.

    Same contract as :func:`_mirror_model_performance`: never raises, surfaces
    a persistent failure as a non-paging ``info`` finding rather than starving
    the routing-outcome learning signal in the dark.
    """
    try:
        await conn.execute(
            """
            INSERT INTO routing_outcomes (
                task_id, task_type, task_category, worker_id,
                model_used, compute_tier, estimated_cost, actual_cost,
                quality_score, duration_ms, success
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
            """,
            str(cost_log["task_id"]) if cost_log.get("task_id") else None,
            cost_log.get("task_type") or cost_log.get("phase") or "blog_post",
            cost_log.get("task_category"),
            cost_log.get("worker_id"),
            cost_log["model"],
            cost_log.get("compute_tier") or cost_log.get("provider"),
            cost_log.get("estimated_cost_usd"),
            float(cost_log.get("cost_usd", 0.0)),
            cost_log.get("quality_score"),
            cost_log.get("duration_ms"),
            cost_log.get("success", True),
        )
    except Exception as ro_err:  # noqa: BLE001 — mirror is additive; never break log_cost
        logger.debug(
            "[log_cost] routing_outcomes mirror write failed (non-fatal): %s",
            ro_err,
        )
        from poindexter.utils.findings import emit_finding

        emit_finding(
            source="services.admin_db",
            kind="routing_outcomes_mirror_write_failed",
            title="routing_outcomes mirror write failed in log_cost",
            body=(
                f"The additive routing_outcomes mirror write raised "
                f"{describe_exception(ro_err)}. The primary cost_logs row "
                f"was written, but the ML-gateway routing-outcome row was "
                f"dropped. A persistent failure here silently starves the "
                f"(task_type, model) -> outcome learning signal. Likely causes: "
                f"routing_outcomes schema drift or a constraint violation."
            ),
            severity="info",
            dedup_key=f"routing_outcomes_mirror_write_failed:{type(ro_err).__name__}",
            extra={"error_type": type(ro_err).__name__, "model": cost_log.get("model")},
        )


class AdminDatabase(DatabaseServiceMixin):
    """Administrative database operations (logs, financial, settings, health)."""

    # In-memory TTL cache for settings (rarely changed, frequently read)
    _SETTINGS_CACHE_TTL = 60  # seconds

    def __init__(self, pool: Pool):
        """
        Initialize admin database module.

        Args:
            pool: asyncpg connection pool
        """
        self.pool = pool
        self._settings_cache: dict[str, Any] = {}  # key -> {"value": ..., "ts": monotonic}
        self._all_settings_cache: dict[str, Any] = {}  # category_key -> {"value": ..., "ts": ...}

    def _invalidate_settings_cache(self) -> None:
        """Clear all settings caches (call after set/delete)."""
        self._settings_cache.clear()
        self._all_settings_cache.clear()

    # ========================================================================
    # COST LOGGING
    # ========================================================================

    @log_query_performance(operation="log_cost", category="cost_write")
    async def log_cost(self, cost_log: dict[str, Any]) -> CostLogResponse:
        """
        Log cost of LLM API call to cost_logs table.

        Args:
            cost_log: Dict with:
                - task_id (UUID or str)
                - user_id (UUID or str, optional)
                - phase (str): research, outline, draft, assess, refine, finalize
                - model (str): cost tier (ultra_cheap, cheap, balanced, premium) or resolved model name
                - provider (str): ollama
                - cost_usd (float): Cost in USD
                - input_tokens (int, optional): Input token count
                - output_tokens (int, optional): Output token count
                - total_tokens (int, optional): Total token count
                - quality_score (float, optional): 1-5 star rating
                - duration_ms (int, optional): Execution time in milliseconds
                - success (bool, optional): Whether call succeeded (default: True)
                - error_message (str, optional): Error details if failed
                - task_type (str, optional): Task type for the model_performance
                  mirror write (default "blog_post")
                - gpu_watts_avg (float, optional): Average GPU wattage during
                  the call for the model_performance mirror

        Returns:
            Created cost_log record

        Side effect (internal tracker Phase 3.A1): mirror-writes a row into
        model_performance with the subset of fields the feedback-loop
        analytics need. The mirror is best-effort — a failure there never
        blocks the cost_logs insert, so the primary accounting path is
        unaffected.
        """
        try:
            sql = """
                INSERT INTO cost_logs (
                    task_id, user_id, phase, model, provider,
                    input_tokens, output_tokens, total_tokens,
                    cost_usd, quality_score, duration_ms, success, error_message,
                    created_at, updated_at
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, NOW(), NOW())
                RETURNING *
            """
            params = [
                cost_log["task_id"],
                cost_log.get("user_id"),
                cost_log["phase"],
                cost_log["model"],
                cost_log["provider"],
                cost_log.get("input_tokens", 0),
                cost_log.get("output_tokens", 0),
                cost_log.get("total_tokens", 0),
                float(cost_log.get("cost_usd", 0.0)),
                cost_log.get("quality_score"),
                cost_log.get("duration_ms"),
                cost_log.get("success", True),
                cost_log.get("error_message"),
            ]

            async with self.pool.acquire() as conn:
                row = await conn.fetchrow(sql, *params)
                logger.info(
                    "Logged cost for %s: $%.6f (%s)",
                    cost_log['phase'], cost_log.get('cost_usd', 0), cost_log['model'],
                )
                # Mirror-writes (internal tracker Phase 3.A1 + 3.A4). Never raise —
                # these are additive observability.
                # Skip entries from the 'system' pseudo-model (idle warmup,
                # health probes). They have no associated task and pollute
                # the learning-signal aggregates.
                if cost_log.get("model") != "system":
                    await _mirror_model_performance(conn, cost_log)
                # routing_outcomes — one row per routing decision so the
                # ML gateway (GH#32) can learn (task_type, model) → outcome.
                # Same 'system' exclusion as model_performance — no point
                # training on idle warmup/probe calls.
                if cost_log.get("model") == "system":
                    return ModelConverter.to_cost_log_response(row)
                await _mirror_routing_outcome(conn, cost_log)
                return ModelConverter.to_cost_log_response(row)
        except Exception as e:
            logger.error(
                "[log_cost] Error logging cost for task_id=%s, phase=%s, model=%s: %s",
                cost_log.get('task_id'), cost_log.get('phase'), cost_log.get('model'), e,
                exc_info=True,
            )
            raise

    async def mark_model_performance_outcome(
        self,
        task_id: str,
        *,
        human_approved: bool | None = None,
        post_published: bool | None = None,
    ) -> None:
        """Flip the outcome columns on every model_performance row for a task.

        Part of internal tracker Phase 3.A1 — model_performance rows are written at
        LLM-call time when the verdict is still unknown. Approval + publish
        are downstream events, so each call site pokes them back here.
        Best-effort: swallows errors since this is analytics, not accounting.
        """
        if human_approved is None and post_published is None:
            return
        sets: list[str] = []
        params: list[Any] = [str(task_id)]
        if human_approved is not None:
            params.append(human_approved)
            sets.append(f"human_approved = ${len(params)}")
        if post_published is not None:
            params.append(post_published)
            sets.append(f"post_published = ${len(params)}")
        sql = f"UPDATE model_performance SET {', '.join(sets)} WHERE task_id = $1"  # nosec B608  # interpolation builds SET clause from local literals (human_approved/post_published); values use $N params
        try:
            async with self.pool.acquire() as conn:
                await conn.execute(sql, *params)
        except Exception as e:  # noqa: BLE001 — analytics, not accounting; never raise
            logger.debug(
                "[mark_model_performance_outcome] Update failed for %s: %s",
                task_id, e,
            )
            from poindexter.utils.findings import emit_finding

            emit_finding(
                source="services.admin_db",
                kind="model_performance_outcome_update_failed",
                title="model_performance outcome flip failed",
                body=(
                    f"Updating the outcome columns (human_approved/post_published) "
                    f"on model_performance for task {task_id} raised "
                    f"{describe_exception(e)}. This is the downstream approval/"
                    f"publish signal the model router learns from; a persistent "
                    f"failure means the router never sees which models produced "
                    f"approved, published content."
                ),
                severity="info",
                dedup_key=f"model_performance_outcome_update_failed:{type(e).__name__}",
                extra={"error_type": type(e).__name__, "task_id": str(task_id)},
            )

    @log_query_performance(operation="get_task_costs", category="cost_retrieval")
    async def get_task_costs(self, task_id: str) -> TaskCostBreakdownResponse:
        """
        Get cost breakdown for a task by phase.

        Args:
            task_id: Task ID

        Returns:
            {
                "research": {"cost": 0.0, "model": "ultra_cheap", "count": 1},
                "outline": {"cost": 0.00075, "model": "cheap", "count": 1},
                "draft": {"cost": 0.0015, "model": "premium", "count": 1},
                "total": 0.00225,
                "entries": [...]
            }
        """
        try:
            async with self.pool.acquire() as conn:
                rows = await conn.fetch(
                    """
                    SELECT id, task_id, user_id, phase, model, provider,
                           input_tokens, output_tokens, total_tokens, cost_usd,
                           quality_score, duration_ms, success, error_message,
                           created_at, updated_at
                    FROM cost_logs
                    WHERE task_id = $1
                    ORDER BY created_at ASC
                    """,
                    str(task_id),
                )

                if not rows:
                    return TaskCostBreakdownResponse(total=0.0, entries=[])  # type: ignore[call-arg]

                # Group by phase
                breakdown = {}
                total_cost = 0.0
                entries = []

                for row in rows:
                    entries.append(ModelConverter.to_cost_log_response(row))

                    phase = row["phase"]
                    cost = float(row["cost_usd"] or 0.0)

                    if phase not in breakdown:
                        breakdown[phase] = {"cost": 0.0, "model": row["model"], "count": 0}

                    breakdown[phase]["cost"] += cost
                    breakdown[phase]["count"] += 1
                    total_cost += cost

                # Create response with appropriate fields
                response_data = {
                    "total": round(total_cost, 6),
                    "entries": entries,
                }

                # Add phase-specific costs
                for phase in ["research", "outline", "draft", "assess", "refine", "finalize"]:
                    if phase in breakdown:
                        response_data[phase] = breakdown[phase]

                logger.info(
                    "Retrieved costs for task %s: $%.6f across %d entries",
                    task_id, total_cost, len(entries),
                )
                return TaskCostBreakdownResponse(**response_data)  # type: ignore[arg-type]
        except Exception as e:
            logger.error(
                "[get_task_costs] Error getting task costs for task_id=%s: %s",
                task_id, e,
                exc_info=True,
            )
            return TaskCostBreakdownResponse(total=0.0, entries=[])  # type: ignore[call-arg]

    # ========================================================================
    # HEALTH CHECK
    # ========================================================================

    @log_query_performance(operation="health_check", category="settings_retrieval")
    async def health_check(self, service: str = "cofounder") -> dict[str, Any]:
        """
        Check database health.

        Args:
            service: Service name

        Returns:
            Health status dict
        """
        try:
            async with self.pool.acquire() as conn:
                result = await conn.fetchval("SELECT NOW()")

            # Report connection pool utilization alongside connectivity result
            pool_size = self.pool.get_size()
            pool_idle = self.pool.get_idle_size()
            pool_used = pool_size - pool_idle
            pool_utilization = pool_used / pool_size if pool_size > 0 else 0.0

            if pool_utilization > 0.8:
                logger.warning(
                    "[db_pool] Connection pool near exhaustion: used=%d total=%d utilization=%.1f%%",
                    pool_used, pool_size, pool_utilization * 100,
                )

            return {
                "status": "healthy",
                "service": service,
                "database": "postgresql",
                "timestamp": result.isoformat() if result else None,
                "pool": {
                    "size": pool_size,
                    "used": pool_used,
                    "idle": pool_idle,
                    "utilization": round(pool_utilization, 3),
                },
            }
        except Exception as e:
            logger.error(
                "[health_check] Health check failed for service=%s: %s",
                service, e,
                exc_info=True,
            )
            return {
                "status": "unhealthy",
                "service": service,
                "error": str(e),
            }

    # ========================================================================
    # SETTINGS MANAGEMENT
    # ========================================================================

    # NOTE 2026-04-12: These methods used to query the `settings` table, which
    # is an abandoned schema with 4 stale rows. The live configuration lives in
    # `app_settings` (237+ rows, actively written by MCP, `site_config`, the
    # worker, and migration 023 / 024). Migrating here so GET /api/settings
    # and PUT /api/settings/{key} return the real data. Tracked during
    # Gitea #192 slice work on 2026-04-12. The old `settings` table should
    # be dropped in a follow-up migration once everything is verified.
    #
    # The `app_settings` schema is simpler than the old `settings` schema:
    # it lacks `display_name`, `is_active`, `modified_at`, `updated_by`.
    # `display_name` is dropped (the key itself is the display name).
    # `is_active` is dropped (every row is always active — delete == hard
    # delete now).
    # The lifecycle-metadata tail (owner / value_type / deprecated /
    # superseded_by) is the #756 annotation set, written on every boot by
    # `settings_defaults.seed_all_defaults` from its METADATA table. Selected
    # here so the settings API can report it (poindexter#956) — every column
    # added to this list MUST also be declared on
    # `schemas.database_response_models.SettingResponse`, or Pydantic's default
    # `extra="ignore"` drops it silently between the SELECT and the route
    # (poindexter#954).
    _APP_SETTINGS_COLUMNS = (
        "id, key, value, category, description, is_secret, is_active, "
        "created_at, updated_at, owner, value_type, deprecated, superseded_by"
    )

    @log_query_performance(operation="get_setting", category="settings_retrieval")
    async def get_setting(
        self, key: str, include_inactive: bool = False
    ) -> SettingResponse | None:
        """Get a setting by key from `app_settings` (60s in-memory TTL cache).

        By default, only active rows (`is_active = true`) are returned —
        soft-deleted rows are hidden. Pass `include_inactive=True` for admin
        or debug workflows that need to see disabled keys.

        Returns the whole row, and does NOT count as a read for read telemetry
        (`app_settings.last_read_at`, poindexter#756). Its callers are the
        settings-admin surfaces: `GET/POST/PUT /api/settings/{key}` (behind
        `poindexter settings get`, the console's settings editor and the MCP
        `set_setting` tool) and the MCP `get_setting` tool, each fetching a
        key someone named. Until 2026-09-28 this recorded the read, so a key
        was stamped the moment an operator looked at it, and the zero-reader
        probe, which lists only never-stamped keys, never reported it again.
        Code that reads a value to use it goes through `get_setting_value`,
        which records.
        """
        cache_key = f"{key}|{include_inactive}"
        cached = self._settings_cache.get(cache_key)
        if cached and (time.monotonic() - cached["ts"]) < self._SETTINGS_CACHE_TTL:
            return cached["value"]

        where = "key = $1" if include_inactive else "key = $1 AND is_active = true"
        sql = f"SELECT {self._APP_SETTINGS_COLUMNS} FROM app_settings WHERE {where}"  # nosec B608  # _APP_SETTINGS_COLUMNS is a class constant; where is a literal; key value uses $1

        try:
            async with self.pool.acquire() as conn:
                row = await conn.fetchrow(sql, key)
                result = ModelConverter.to_setting_response(row) if row else None
                self._settings_cache[cache_key] = {"value": result, "ts": time.monotonic()}
                return result
        except Exception as e:
            logger.error(
                "[get_setting] Failed to get setting key=%s: %s",
                key, e,
                exc_info=True,
            )
            return None

    @log_query_performance(operation="get_all_settings", category="settings_retrieval")
    async def get_all_settings(
        self, category: str | None = None, include_inactive: bool = False
    ) -> list[SettingResponse]:
        """Get all settings from `app_settings`, optionally filtered by category.

        By default, only active rows are returned. Pass `include_inactive=True`
        to surface soft-deleted rows too (useful for admin/debug).
        """
        cache_key = f"{category or '__all__'}|{include_inactive}"
        cached = self._all_settings_cache.get(cache_key)
        if cached and (time.monotonic() - cached["ts"]) < self._SETTINGS_CACHE_TTL:
            return cached["value"]

        where_clauses: list[str] = []
        params: list[Any] = []
        if category:
            where_clauses.append(f"category = ${len(params) + 1}")
            params.append(category)
        if not include_inactive:
            where_clauses.append("is_active = true")

        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
        sql = (
            f"SELECT {self._APP_SETTINGS_COLUMNS} FROM app_settings "  # nosec B608  # _APP_SETTINGS_COLUMNS is a class constant
            f"{where_sql} ORDER BY key"
        )

        try:
            async with self.pool.acquire() as conn:
                rows = await conn.fetch(sql, *params)
                result = [ModelConverter.to_setting_response(row) for row in rows]
                self._all_settings_cache[cache_key] = {"value": result, "ts": time.monotonic()}
                return result
        except Exception as e:
            logger.error(
                "[get_all_settings] Failed to get settings for category=%s: %s",
                category, e,
                exc_info=True,
            )
            return []

    @log_query_performance(operation="set_setting", category="settings_write")
    async def set_setting(
        self,
        key: str,
        value: Any,
        category: str | None = None,
        display_name: str | None = None,
        description: str | None = None,
    ) -> bool:
        """Create or update a setting in `app_settings`.

        Upserts always set `is_active = true` — writing a value is an
        implicit "bring this setting back" operation. To disable a key
        without losing the value, call `set_setting_active(key, False)`.

        `value=None` keeps an existing row's value (a new row starts with '').
        A value for a row marked `is_secret` is stored encrypted.

        `description=None` keeps an existing row's description (a new row
        starts with ''); an explicit value, including '', is written.
        `category=None` is resolved from the key (see below), so it does NOT
        keep the row's own category — pass the existing category to keep it.

        `display_name` is accepted for back-compat but ignored.
        """
        del display_name
        try:
            value_str = (
                None if value is None
                else json.dumps(value) if isinstance(value, (dict, list))
                else str(value)
            )
            # Close the third category writer: an ad-hoc set_setting with no
            # category previously defaulted to 'general' (and, on UPDATE, could
            # clobber a good category back to 'general'). Defer to the resolver
            # so every writer agrees. See services.settings_categories.
            if category is None:
                category = resolve_category(key)

            # The description arm reads the bound $4, NOT EXCLUDED: EXCLUDED
            # is the row proposed for insertion, and COALESCE($4, '') in
            # VALUES makes its description non-NULL, so COALESCE(EXCLUDED.
            # description, <existing>) could never reach <existing> and every
            # call without a description blanked the row's. (The category arm
            # is safe only because `category` was resolved above and is never
            # NULL here, so EXCLUDED.category is the explicit-or-resolved
            # value, which is meant to win.) $4 is reused, hence the casts.
            async with self.pool.acquire() as conn:
                if value_str is not None:
                    value_str = await encrypt_if_secret(conn, key, value_str)
                await conn.execute(
                    """
                    INSERT INTO app_settings (key, value, category, description, is_active)
                    VALUES ($1, COALESCE($2::text, ''), COALESCE($3, 'general'), COALESCE($4::text, ''), true)
                    ON CONFLICT (key) DO UPDATE SET
                        value       = COALESCE($2::text, app_settings.value),
                        category    = COALESCE(EXCLUDED.category, app_settings.category),
                        description = COALESCE($4::text, app_settings.description),
                        is_active   = true,
                        updated_at  = NOW()
                    """,
                    key,
                    value_str,
                    category,
                    description,
                )
                self._invalidate_settings_cache()
                # Never log the value — some keys are credentials and this
                # runs at INFO so it lands in persistent log files. Key
                # name + length is enough to confirm the write happened.
                logger.info("Setting saved: %s (value length=%d)", key, len(value_str or ""))
                return True
        except Exception as e:
            logger.error(
                "[set_setting] Failed to set setting key=%s: %s",
                key, e,
                exc_info=True,
            )
            return False

    @log_query_performance(operation="set_setting_active", category="settings_write")
    async def set_setting_active(self, key: str, active: bool) -> bool:
        """Toggle `is_active` without touching the value.

        Use this for fallback / A-B testing: flip the setting off to test
        default behavior, flip it back on to restore. Returns True if a
        row was found and updated, False if the key doesn't exist.
        """
        try:
            async with self.pool.acquire() as conn:
                result = await conn.execute(
                    "UPDATE app_settings SET is_active = $2, updated_at = NOW() WHERE key = $1",
                    key,
                    active,
                )
                affected = int(result.split()[-1]) if result else 0
                self._invalidate_settings_cache()
                logger.info(
                    "Setting %s %s (rows affected=%d)",
                    key,
                    "enabled" if active else "disabled",
                    affected,
                )
                return affected > 0
        except Exception as e:
            logger.error(
                "[set_setting_active] Failed for key=%s active=%s: %s",
                key, active, e,
                exc_info=True,
            )
            return False

    @log_query_performance(operation="delete_setting", category="settings_write")
    async def delete_setting(self, key: str, hard: bool = False) -> bool:
        """Delete a setting.

        Default is SOFT delete (sets `is_active = false`) — the row + value
        stays recoverable via `set_setting_active(key, True)`. Pass
        `hard=True` for tests and admin cleanup that needs the row
        permanently removed.
        """
        try:
            async with self.pool.acquire() as conn:
                if hard:
                    await conn.execute("DELETE FROM app_settings WHERE key = $1", key)
                    logger.info("Setting hard-deleted: %s", key)
                else:
                    await conn.execute(
                        "UPDATE app_settings SET is_active = false, updated_at = NOW() WHERE key = $1",
                        key,
                    )
                    logger.info("Setting soft-deleted: %s", key)
                self._invalidate_settings_cache()
                return True
        except Exception as e:
            logger.error(
                "[delete_setting] Failed to delete setting key=%s: %s",
                key, e,
                exc_info=True,
            )
            return False

    @log_query_performance(operation="get_setting_value", category="settings_retrieval")
    async def get_setting_value(self, key: str, default: Any = None) -> Any:
        """
        Get just the value of a setting, with optional default.

        Args:
            key: Setting key identifier
            default: Default value if not found

        Returns:
            Setting value or default
        """
        # Read-telemetry: record the ask so the process's flush can stamp
        # app_settings.last_read_at. These are raw-SQL reads that never reach
        # SiteConfig / SettingsService, so without this the zero-reader probe
        # flags live keys (max_posts_per_day, publish_spacing_hours, …) as
        # orphans (poindexter#756 follow-up). Recorded before the lookup so a
        # cache hit still counts, mirroring SettingsService.get. Here and not in
        # get_setting: that is the row fetch behind the settings-admin API.
        record_read(key)

        setting = await self.get_setting(key)
        if not setting:
            return default

        # Handle both Pydantic model and dict returns
        value_str = (
            setting.get("value") if isinstance(setting, dict) else getattr(setting, "value", None)
        )
        if not value_str:
            return default
        try:
            return json.loads(value_str)
        except (json.JSONDecodeError, ValueError, TypeError):
            return value_str

    @log_query_performance(operation="setting_exists", category="settings_retrieval")
    async def setting_exists(self, key: str) -> bool:
        """
        Check if a setting exists and is active.

        Args:
            key: Setting key identifier

        Returns:
            True if setting exists and is active
        """
        sql = "SELECT EXISTS(SELECT 1 FROM app_settings WHERE key = $1)"
        try:
            async with self.pool.acquire() as conn:
                result = await conn.fetchval(sql, key)
                return result or False
        except Exception as e:
            logger.error(
                "[setting_exists] Failed to check setting key=%s: %s",
                key, e,
                exc_info=True,
            )
            return False

    # ================================================================
    # Financial Operations (delegated from DatabaseService)
    # ================================================================

    @log_query_performance(operation="add_financial_entry", category="financial_write")
    async def add_financial_entry(self, entry_data: dict[str, Any]) -> dict[str, Any]:
        """Add a financial entry."""
        sql = """
            INSERT INTO financial_entries (entry_type, amount, currency, description, category, date, metadata, created_at)
            VALUES ($1, $2, $3, $4, $5, $6, $7, NOW())
            RETURNING *
        """
        try:
            async with self.pool.acquire() as conn:
                row = await conn.fetchrow(
                    sql,
                    entry_data.get("entry_type", "expense"),
                    entry_data.get("amount", 0),
                    entry_data.get("currency", "USD"),
                    entry_data.get("description"),
                    entry_data.get("category"),
                    entry_data.get("date", datetime.now(timezone.utc).date()),
                    json.dumps(entry_data.get("metadata", {})),
                )
                return dict(row) if row else {}
        except Exception:
            logger.error("[add_financial_entry] Failed to add financial entry", exc_info=True)
            return {}

    @log_query_performance(operation="get_financial_summary", category="financial_retrieval")
    async def get_financial_summary(self, days: int = 30) -> dict[str, Any]:
        """Get financial summary for the specified period."""
        # Use parameterized query instead of string formatting to prevent SQL injection.
        # Even though `days` is typed as int, callers may pass unsanitized input.
        sql = """
            SELECT
                COALESCE(SUM(amount), 0) as total_amount,
                COUNT(*) as entry_count,
                COALESCE(SUM(CASE WHEN entry_type = 'revenue' THEN amount ELSE 0 END), 0) as total_revenue,
                COALESCE(SUM(CASE WHEN entry_type = 'expense' THEN amount ELSE 0 END), 0) as total_expenses
            FROM financial_entries
            WHERE created_at >= NOW() - make_interval(days => $1)
        """
        try:
            async with self.pool.acquire() as conn:
                row = await conn.fetchrow(sql, int(days))
                return dict(row) if row else {"total_amount": 0, "entry_count": 0}
        except Exception:
            logger.error("[get_financial_summary] Failed to get financial summary", exc_info=True)
            return {"total_amount": 0, "entry_count": 0, "total_revenue": 0, "total_expenses": 0}

    # ================================================================
    # Agent Status Operations (delegated from DatabaseService)
    # ================================================================

    @log_query_performance(operation="update_agent_status", category="agent_write")
    async def update_agent_status(
        self, agent_name: str, status: str, last_run=None, metadata: dict | None = None
    ) -> bool:
        """Update or insert agent status."""
        sql = """
            INSERT INTO agent_status (agent_name, status, last_heartbeat, metadata, updated_at)
            VALUES ($1, $2, $3, $4, NOW())
            ON CONFLICT (agent_name) DO UPDATE SET
                status = EXCLUDED.status,
                last_heartbeat = EXCLUDED.last_heartbeat,
                metadata = COALESCE(EXCLUDED.metadata, agent_status.metadata),
                updated_at = NOW()
        """
        try:
            async with self.pool.acquire() as conn:
                await conn.execute(
                    sql,
                    agent_name,
                    status,
                    last_run or datetime.now(timezone.utc),
                    json.dumps(metadata) if metadata else None,
                )
                return True
        except Exception:
            logger.error("[update_agent_status] Failed to update agent status", exc_info=True)
            return False

    async def get_agent_status(self, agent_name: str) -> dict[str, Any] | None:
        """Get current status of an agent."""
        sql = "SELECT * FROM agent_status WHERE agent_name = $1"
        try:
            async with self.pool.acquire() as conn:
                row = await conn.fetchrow(sql, agent_name)
                return dict(row) if row else None
        except Exception:
            logger.error("[get_agent_status] Failed to get agent status", exc_info=True)
            return None
