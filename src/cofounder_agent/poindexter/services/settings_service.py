"""
Settings Service - DB-backed key-value configuration.

Reads from the `app_settings` table, with an in-memory cache that refreshes
every `_cache_ttl` seconds. Falls back to environment variables when a DB
value is empty, providing a smooth migration path from env-var-only config.

Managed via OpenClaw; secrets are masked in `get_all()` unless explicitly
requested.
"""

import os
import time

from poindexter.plugins.secrets import encrypt_if_secret
from poindexter.services.logger_config import get_logger
from poindexter.services.settings_categories import resolve_category
from poindexter.services.settings_read_sink import record_read

logger = get_logger(__name__)

_SECRET_MASK = "********"


class SettingsService:
    """Async key-value settings backed by the app_settings table."""

    def __init__(self, pool):
        self.pool = pool
        self._cache: dict[str, dict] = {}
        self._cache_ttl = 60  # seconds
        self._last_refresh: float = 0

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def get(
        self,
        key: str,
        default: str | None = None,
        *,
        env_fallback: bool = True,
    ) -> str | None:
        """Get a setting value, using cache.

        Falls back to the matching environment variable (upper-cased key) when
        the DB value is empty, so services keep working during migration.
        Pass ``env_fallback=False`` to ask what the DB itself holds — the
        lifespan secrets-sync needs that distinction: with the fallback on,
        a boot-generated env secret answers for the missing DB row and the
        persist-once branch becomes unreachable, so the secret regenerates
        every boot instead of being saved on the first one.

        Whenever the env-var fallback fires the call emits a ``logger.warning``
        naming the key. Per `feedback_no_silent_defaults` an operator must
        be able to see in worker logs when an env-var is silently overriding
        DB state — env-var override is exactly the misconfiguration trap
        DB-first config was meant to prevent. The warning preserves
        bootstrap viability for tests/CI that don't seed the DB while
        surfacing the override in prod.
        """
        # Read-telemetry (poindexter#756): record the access into the shared
        # sink regardless of where it resolves (DB / env / default), mirroring
        # SiteConfig.get. The flush job unions this with the SiteConfig drain and
        # stamps app_settings.last_read_at — so a key read only via this path is
        # no longer a false "never read" orphan. Only single-key get() records;
        # get_all()/get_by_category() deliberately do NOT (they back the admin
        # UI / bulk reads and would stamp the whole table, blinding the probe).
        record_read(key)

        await self._ensure_cache()

        entry = self._cache.get(key)
        if entry is not None and entry["value"]:
            return entry["value"]

        if not env_fallback:
            return default

        # Fallback: try env var (e.g. key "anthropic_api_key" -> "ANTHROPIC_API_KEY")
        env_key = key.upper()
        env_val = os.getenv(env_key)
        if env_val:
            # Name the key and env var but NEVER the value — this path
            # resolves secrets (jwt_secret et al.), and the old %r on the
            # value shipped signing material to Loki in plaintext.
            logger.warning(
                "[SETTINGS] env-var fallback fired for key=%r — using "
                "%s from environment (value redacted, %d chars) because "
                "the DB value is empty or missing. DB-first config means "
                "env overrides should be rare; verify this is intentional.",
                key,
                env_key,
                len(env_val),
            )
            return env_val

        return default

    async def get_by_category(self, category: str) -> dict:
        """Get all settings in a category as ``{key: value}``."""
        await self._ensure_cache()
        return {
            k: v["value"]
            for k, v in self._cache.items()
            if v.get("category") == category
        }

    async def set(
        self,
        key: str,
        value: str,
        category: str | None = None,
        description: str | None = None,
        is_secret: bool | None = None,
    ):
        """Set a setting value (upsert).

        Only non-None optional fields are updated on conflict: an omitted
        ``category`` / ``description`` / ``is_secret`` leaves the existing
        row's column alone. A NEW row takes ``category`` from
        ``resolve_category(key)`` when none is given (the same answer the boot
        seeder and ``AdminDatabase.set_setting`` give) and ``is_secret``
        FALSE. A value for a secret row is stored encrypted.

        The DO UPDATE arms read the bound parameters, NOT ``EXCLUDED``.
        ``EXCLUDED`` is the row proposed for insertion, and the new-row
        fallbacks in VALUES make its category / is_secret non-NULL, so
        ``COALESCE(EXCLUDED.x, app_settings.x)`` could never reach the
        existing value. It used to: ``set(key, value)`` re-filed an existing
        row under ``general`` (the console chat's ``set_setting`` tool does
        exactly that) and would have cleared ``is_secret`` on a secret row.
        The ``::text`` / ``::boolean`` casts give each reused parameter one
        type.
        """
        async with self.pool.acquire() as conn:
            value = await encrypt_if_secret(conn, key, value, is_secret=is_secret)
            await conn.execute(
                """
                INSERT INTO app_settings (key, value, category, description, is_secret, updated_at)
                VALUES ($1, $2, COALESCE($3::text, $6::text), $4::text, COALESCE($5::boolean, FALSE), NOW())
                ON CONFLICT (key) DO UPDATE SET
                    value = EXCLUDED.value,
                    category = COALESCE($3::text, app_settings.category),
                    description = COALESCE($4::text, app_settings.description),
                    is_secret = COALESCE($5::boolean, app_settings.is_secret),
                    updated_at = NOW()
                """,
                key,
                value,
                category,
                description,
                is_secret,
                resolve_category(key),
            )

        # Invalidate cache so next read picks up the change
        self._last_refresh = 0
        logger.info("[SETTINGS] Updated key=%r", key)

    async def delete(self, key: str):
        """Delete a setting."""
        async with self.pool.acquire() as conn:
            result = await conn.execute(
                "DELETE FROM app_settings WHERE key = $1", key
            )
        self._last_refresh = 0
        logger.info("[SETTINGS] Deleted key=%r (%s)", key, result)

    async def get_all(self, include_secrets: bool = False) -> list[dict]:
        """Get all settings. Masks secret values unless *include_secrets*."""
        await self._ensure_cache()

        out: list[dict] = []
        for key, entry in sorted(self._cache.items()):
            row = {
                "key": key,
                "value": (
                    entry["value"]
                    if (include_secrets or not entry.get("is_secret"))
                    else _SECRET_MASK
                ),
                "category": entry.get("category", "general"),
                "description": entry.get("description"),
                "is_secret": entry.get("is_secret", False),
                "updated_at": entry.get("updated_at"),
                "owner": entry.get("owner"),
                "value_type": entry.get("value_type"),
                "deprecated": entry.get("deprecated", False),
                "superseded_by": entry.get("superseded_by"),
            }
            out.append(row)
        return out

    async def refresh_cache(self):
        """Force refresh the in-memory cache from DB."""
        try:
            async with self.pool.acquire() as conn:
                try:
                    rows = await conn.fetch(
                        "SELECT key, value, category, description, is_secret, "
                        "updated_at, owner, value_type, deprecated, superseded_by "
                        "FROM app_settings"
                    )
                    self._cache = {
                        row["key"]: {
                            "value": row["value"],
                            "category": row["category"],
                            "description": row["description"],
                            "is_secret": row["is_secret"],
                            "updated_at": (
                                row["updated_at"].isoformat() if row["updated_at"] else None
                            ),
                            "owner": row["owner"],
                            "value_type": row["value_type"],
                            "deprecated": row["deprecated"],
                            "superseded_by": row["superseded_by"],
                        }
                        for row in rows
                    }
                except Exception:
                    # Lifecycle columns absent (pre-migration schema).
                    rows = await conn.fetch(
                        "SELECT key, value, category, description, is_secret, updated_at "
                        "FROM app_settings"
                    )
                    self._cache = {
                        row["key"]: {
                            "value": row["value"],
                            "category": row["category"],
                            "description": row["description"],
                            "is_secret": row["is_secret"],
                            "updated_at": (
                                row["updated_at"].isoformat() if row["updated_at"] else None
                            ),
                            "owner": None,
                            "value_type": None,
                            "deprecated": False,
                            "superseded_by": None,
                        }
                        for row in rows
                    }
            self._last_refresh = time.monotonic()
            logger.debug("[SETTINGS] Cache refreshed -- %d keys loaded", len(self._cache))
        except Exception:
            logger.error("[SETTINGS] Failed to refresh cache from DB", exc_info=True)

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    async def _ensure_cache(self):
        """Refresh cache if stale or empty."""
        now = time.monotonic()
        if not self._cache or (now - self._last_refresh) > self._cache_ttl:
            await self.refresh_cache()
