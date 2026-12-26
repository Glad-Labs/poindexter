"""Migration 20261226_013208: drop the object_stores table nothing reads

``object_stores`` was meant to become the declarative home for storage
configuration (one row per bucket, see the declarative-data-plane RFC). Uploads
never moved: ``R2UploadService`` has always read the ``storage_*`` settings. The
only code that touched the table was ``poindexter stores``, which edited a row
nobody read, and that command was removed 2026-12-24.

Checked on the reference install before writing this:

* no tracked file outside the baseline schema and two docs names the table;
* no view, foreign key, dashboard panel, setting, tap, retention policy or alert
  rule refers to it, and the one function that does is its own trigger;
* it holds the single row the old CLI seeded, a copy of the ``storage_*``
  settings, last written 2026-04-30.

Follows the choices recorded in ``20260928_231739`` (the first table drop): no
``CASCADE``, so an operator's own view over the table fails the migration rather
than vanishing with it; the frozen baseline still creates the table; ``down()``
restores the structure, not the row.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


async def up(pool) -> None:
    """Drop the table and its trigger function. No-op where already gone."""
    async with pool.acquire() as conn, conn.transaction():
        present = await conn.fetchval("SELECT to_regclass('object_stores') IS NOT NULL")
        rows = await conn.fetchval("SELECT count(*) FROM object_stores") if present else 0
        await conn.execute("DROP TABLE IF EXISTS object_stores")
        # Only the table's own trigger used it, and that went with the table.
        await conn.execute("DROP FUNCTION IF EXISTS object_stores_touch_updated_at()")
    logger.info(
        "Migration drop_the_object_stores_table_nothing_reads: applied (%s)",
        f"dropped object_stores with {rows} row(s)" if present else "object_stores not present",
    )


async def down(pool) -> None:
    """Recreate the empty table as the baseline defines it."""
    async with pool.acquire() as conn, conn.transaction():
        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS object_stores (
                id uuid DEFAULT gen_random_uuid() NOT NULL PRIMARY KEY,
                name text NOT NULL UNIQUE,
                provider text NOT NULL,
                endpoint_url text,
                bucket text NOT NULL,
                public_url text,
                credentials_ref text DEFAULT 'storage_credentials' NOT NULL,
                cache_busting_strategy text DEFAULT 'none' NOT NULL,
                cache_busting_config jsonb DEFAULT '{}'::jsonb NOT NULL,
                enabled boolean DEFAULT false NOT NULL,
                metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
                last_upload_at timestamptz,
                last_upload_status text,
                last_error text,
                total_uploads bigint DEFAULT 0 NOT NULL,
                total_failures bigint DEFAULT 0 NOT NULL,
                total_bytes_uploaded bigint DEFAULT 0 NOT NULL,
                created_at timestamptz DEFAULT now() NOT NULL,
                updated_at timestamptz DEFAULT now() NOT NULL
            )
            """
        )
        await conn.execute(
            """
            CREATE OR REPLACE FUNCTION object_stores_touch_updated_at() RETURNS trigger
                LANGUAGE plpgsql AS $$
            BEGIN
                NEW.updated_at = now();
                RETURN NEW;
            END;
            $$
            """
        )
        await conn.execute(
            """
            CREATE OR REPLACE TRIGGER object_stores_touch_updated_at_trg
            BEFORE UPDATE ON object_stores
            FOR EACH ROW EXECUTE FUNCTION object_stores_touch_updated_at()
            """
        )
        await conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_object_stores_enabled ON object_stores (enabled)"
        )
        await conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_object_stores_name ON object_stores (name)"
        )
    logger.info(
        "Migration drop_the_object_stores_table_nothing_reads: reverted (empty table recreated)"
    )
