"""A client that signed in through a browser stays signed in.

Runs the real ``/authorize`` and ``/token`` routes, through the MCP SDK's own
handlers, against Postgres. The claude.ai connector is such a client: until
2026-12-30 it got a one-hour access token and nothing to renew it with.
"""

from __future__ import annotations

import base64
import hashlib
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI

from poindexter.routes.oauth_routes import authorization_router
from poindexter.services.auth.oauth_issuer import hash_refresh_token, signing_key, verify_token
from poindexter.services.auth.oauth_provider import PoindexterOAuthProvider
from poindexter.services.site_config import SiteConfig
from poindexter.utils.rate_limiter import limiter
from poindexter.utils.route_utils import get_database_dependency, get_site_config_dependency

pytestmark = [pytest.mark.integration_db, pytest.mark.asyncio(loop_scope="session")]

SECRET = "connector-secret"
CALLBACK = "https://claude.ai/api/mcp/auth_callback"
VERIFIER = "v" * 64
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).decode().rstrip("=")
ALL_SCOPES = "api:read api:write mcp:read mcp:write"


@pytest_asyncio.fixture(loop_scope="session")
async def connector(test_pool, monkeypatch):
    """``connector(...)`` registers a client and returns it with an HTTP client."""
    monkeypatch.setenv("POINDEXTER_SECRET_KEY", "test-oauth-signing-key-0123456789")
    monkeypatch.setattr(limiter, "enabled", False)  # one shared counter for every test here
    made: list[str] = []
    https: list[httpx.AsyncClient] = []

    async def make(name: str, *, grants=("authorization_code", "refresh_token"), ttl_days="90"):
        client_id = f"pdx_test_{name}"
        await test_pool.execute(
            """
            INSERT INTO oauth_clients (client_id, name, scopes, redirect_uris, grant_types,
                                       client_secret_encrypted)
            VALUES ($1::varchar, $1::text, $2, $3, $4, encode(pgp_sym_encrypt($5::text, $6::text), 'base64'))
            """,
            client_id, ALL_SCOPES.split(), [CALLBACK], list(grants), SECRET, signing_key(),
        )
        made.append(client_id)
        app = FastAPI()
        app.include_router(authorization_router)
        config = SiteConfig(initial_config={
            "oauth_issuer_url": "https://box.example.test",
            "oauth_refresh_token_ttl_days": ttl_days,
        })
        app.dependency_overrides[get_database_dependency] = lambda: SimpleNamespace(pool=test_pool)
        app.dependency_overrides[get_site_config_dependency] = lambda: config
        http = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="https://box.example.test",
        )
        https.append(http)
        return client_id, http

    yield make
    for http in https:
        await http.aclose()
    await test_pool.execute("DELETE FROM oauth_clients WHERE client_id = ANY($1::text[])", made)


async def _sign_in(client_id: str, http: httpx.AsyncClient) -> dict:
    sent = await http.get("/authorize", params={
        "response_type": "code", "client_id": client_id, "redirect_uri": CALLBACK,
        "code_challenge": CHALLENGE, "code_challenge_method": "S256", "state": "s",
        "scope": ALL_SCOPES,
    })
    assert sent.status_code == 302, sent.text
    code = parse_qs(urlparse(sent.headers["location"]).query)["code"][0]
    got = await http.post("/token", data={
        "grant_type": "authorization_code", "code": code, "redirect_uri": CALLBACK,
        "code_verifier": VERIFIER, "client_id": client_id, "client_secret": SECRET,
    })
    assert got.status_code == 200, got.text
    return got.json()


async def _refresh(client_id: str, http: httpx.AsyncClient, token: str, **extra) -> httpx.Response:
    return await http.post("/token", data={
        "grant_type": "refresh_token", "refresh_token": token,
        "client_id": client_id, "client_secret": SECRET, **extra,
    })


async def test_a_signed_in_client_renews_its_access_token(connector, test_pool):
    client_id, http = await connector("renews")
    first = await _sign_in(client_id, http)
    await test_pool.execute(
        "UPDATE oauth_refresh_tokens SET expires_at = NOW() + interval '1 day' WHERE client_id = $1",
        client_id,
    )

    for _ in range(2):  # the same token keeps working
        renewed = await _refresh(client_id, http, first["refresh_token"])
        assert renewed.status_code == 200, renewed.text
        body = renewed.json()
        claims = verify_token(body["access_token"])
        assert claims.client_id == client_id
        assert claims.scopes == frozenset(ALL_SCOPES.split())
        assert body["refresh_token"] == first["refresh_token"]

    row = await test_pool.fetchrow(
        "SELECT last_used_at, expires_at > NOW() + interval '89 days' AS full_term "
        "FROM oauth_refresh_tokens WHERE client_id = $1", client_id,
    )
    assert row["last_used_at"] is not None
    assert row["full_term"], "using it should buy another full term"


async def test_only_a_hash_is_stored(connector, test_pool):
    client_id, http = await connector("hash")
    token = (await _sign_in(client_id, http))["refresh_token"]
    row = await test_pool.fetchrow(
        "SELECT t::text AS whole, token_hash FROM oauth_refresh_tokens t WHERE client_id = $1", client_id,
    )
    assert row["token_hash"] == hash_refresh_token(token)
    assert token not in row["whole"]


async def test_a_refresh_token_is_not_an_access_token(connector):
    from poindexter.services.auth.oauth_issuer import InvalidToken

    client_id, http = await connector("notaccess")
    token = (await _sign_in(client_id, http))["refresh_token"]
    with pytest.raises(InvalidToken):
        verify_token(token)


@pytest.mark.parametrize("case", ["wrong_secret", "other_client", "expired", "client_revoked", "unknown"])
async def test_refused(connector, test_pool, case):
    client_id, http = await connector(f"refused_{case}")
    token = (await _sign_in(client_id, http))["refresh_token"]
    extra: dict[str, str] = {}
    if case == "wrong_secret":
        extra["client_secret"] = "nope"
    elif case == "other_client":
        client_id, http = await connector("refused_thief")
    elif case == "expired":
        await test_pool.execute(
            "UPDATE oauth_refresh_tokens SET expires_at = NOW() - interval '1 s' WHERE client_id = $1", client_id,
        )
    elif case == "client_revoked":
        await test_pool.execute("UPDATE oauth_clients SET revoked_at = NOW() WHERE client_id = $1", client_id)
    else:
        token = "pdxr_made_up"

    got = await _refresh(client_id, http, token, **extra)

    assert got.status_code in (400, 401), got.text
    assert "access_token" not in got.json()


async def test_disconnecting_ends_the_sign_in_and_leaves_the_client(connector, test_pool):
    client_id, http = await connector("disconnect")
    token = (await _sign_in(client_id, http))["refresh_token"]
    gone = await http.post("/revoke", data={
        "token": token, "client_id": client_id, "client_secret": SECRET,
    })
    assert gone.status_code == 200, gone.text
    assert (await _refresh(client_id, http, token)).status_code == 400
    assert "access_token" in await _sign_in(client_id, http), "it can connect again"


async def test_a_scope_taken_off_the_client_is_not_renewed(connector, test_pool):
    client_id, http = await connector("narrowed")
    token = (await _sign_in(client_id, http))["refresh_token"]
    await test_pool.execute("UPDATE oauth_clients SET scopes = '{mcp:read}' WHERE client_id = $1", client_id)
    body = (await _refresh(client_id, http, token)).json()
    assert verify_token(body["access_token"]).scopes == frozenset({"mcp:read"})


@pytest.mark.parametrize("options", [{"ttl_days": "0"}, {"grants": ("authorization_code",)}])
async def test_none_is_issued_where_it_is_off_or_not_granted(connector, test_pool, options):
    client_id, http = await connector(f"none_{len(options.get('grants', ()))}", **options)
    assert not (await _sign_in(client_id, http)).get("refresh_token")
    assert await test_pool.fetchval(
        "SELECT count(*) FROM oauth_refresh_tokens WHERE client_id = $1", client_id,
    ) == 0


async def test_is_active_follows_registration_and_revocation(connector, test_pool):
    """`auth mint-grafana-token` asks this before signing for a stored client."""
    provider = PoindexterOAuthProvider(test_pool)
    await connector("activity")
    assert await provider.is_active("pdx_test_activity")
    await test_pool.execute(
        "UPDATE oauth_clients SET revoked_at = NOW() WHERE client_id = 'pdx_test_activity'"
    )
    assert not await provider.is_active("pdx_test_activity")
    assert not await provider.is_active("pdx_never_registered")
