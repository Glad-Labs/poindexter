"""Migration 20261230_020716: add oauth_refresh_tokens

A browser sign-in (the claude.ai connector) got a one-hour access token and no
refresh token, although the server's metadata advertised the grant. An hour
later every call was refused until someone reconnected by hand.

The table keeps the SHA-256 of each refresh token, never the token, so a
database dump holds nothing that signs in.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


async def up(pool) -> None:
    async with pool.acquire() as conn, conn.transaction():
        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS oauth_refresh_tokens (
                token_hash text PRIMARY KEY,
                client_id varchar(64) NOT NULL
                    REFERENCES oauth_clients(client_id) ON DELETE CASCADE,
                scopes text[] DEFAULT '{}'::text[] NOT NULL,
                created_at timestamptz DEFAULT now() NOT NULL,
                last_used_at timestamptz,
                expires_at timestamptz NOT NULL
            )
            """
        )
        await conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_oauth_refresh_tokens_client "
            "ON oauth_refresh_tokens (client_id)"
        )
    logger.info("Migration add_oauth_refresh_tokens: applied")


async def down(pool) -> None:
    """Every browser-signed-in client has to connect again afterwards."""
    async with pool.acquire() as conn:
        await conn.execute("DROP TABLE IF EXISTS oauth_refresh_tokens")
