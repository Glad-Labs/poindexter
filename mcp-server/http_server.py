"""http_server.py — Remote (HTTP) entry point for the Poindexter MCP server.

The legacy entry point (``server.py`` invoked directly) speaks **stdio**,
which only works for clients that spawn the MCP server as a subprocess
(Claude Code CLI, Claude Desktop). Mobile and web Claude apps can only
talk to a **remote MCP server** registered as a Custom Connector at
https://claude.ai/settings/connectors — that requires an HTTPS endpoint.

This entry point exposes the same MCPServer instance + tool set over the
``streamable-http`` transport, wrapped in a tiny FastAPI app that
enforces **OAuth 2.1 Bearer-JWT** auth — closes Glad-Labs/poindexter#240
as Phase 1 of the umbrella OAuth migration (#241).

## Auth

Every HTTP request must carry ``Authorization: Bearer <jwt>`` where
``<jwt>`` was minted by the worker at ``POST /token``. A client registered
with ``poindexter auth register-client`` gets one in either of two ways:

- **claude.ai** signs in through the browser (``/authorize``, then ``/token``)
  and renews with a refresh token, so it stays connected as long as it is used
  within ``oauth_refresh_token_ttl_days`` (default 90).
- **A script** posts its own credentials:

    curl -s -X POST http://localhost:8002/token \\
        -d grant_type=client_credentials \\
        -d client_id=<id> -d client_secret=<secret> \\
      | jq -r .access_token

The static-Bearer path that earlier revisions of this file accepted is
GONE — there's no longer any way to call this server with the legacy
``app_settings.api_token``. The worker's other endpoints align with
the same posture: Phase 3 (#249) closed the dual-auth window across
the entire surface — every consumer must mint OAuth JWTs.

## Run

    uv run http_server.py

Env vars:

- ``POINDEXTER_MCP_HTTP_HOST``  (default ``127.0.0.1``)
- ``POINDEXTER_MCP_HTTP_PORT``  (default ``8004``)
- ``POINDEXTER_API_URL``        (default ``http://localhost:8002``)
- ``POINDEXTER_SECRET_KEY``     (sourced from bootstrap.toml; required —
                                 the JWT signing key shared with the issuer)
- ``OLLAMA_URL``                (default ``http://localhost:11434``)
- ``POINDEXTER_MCP_HTTP_TOOL_ALLOWLIST``  (optional, comma-separated tool
                                 names — see ``DEFAULT_VOICE_MOBILE_ALLOWLIST``
                                 below for the recommended read-only set
                                 used for phone/voice connectors. Unset
                                 means "expose all registered tools",
                                 matching pre-#239 behaviour. Only the HTTP
                                 transport honours this; stdio is unaffected.)

## Reaching it from a phone

claude.ai calls from Anthropic's servers, so the host has to be public:
Tailscale Funnel, or any reverse proxy with a stable HTTPS name. Route
``/mcp`` to this server and the sign-in paths to the worker (``:8002``):

    tailscale funnel --bg --set-path=/mcp http://127.0.0.1:8004/mcp
    for p in authorize token revoke register \\
             .well-known/oauth-protected-resource \\
             .well-known/oauth-authorization-server; do
        tailscale funnel --bg --set-path=/$p http://127.0.0.1:8002/$p
    done

Set ``oauth_issuer_url`` to ``https://<your-funnel-host>.ts.net`` so the
sign-in documents name that host. Then register a client. claude.ai asks for
every scope the server advertises, so grant all four:

    poindexter auth register-client --name claude-ai \\
        --scopes "api:read api:write mcp:read mcp:write" \\
        --redirect-uri https://claude.ai/api/mcp/auth_callback \\
        --redirect-uri https://claude.com/api/mcp/auth_callback

Add the connector at https://claude.ai/settings/connectors with the URL
``https://<your-funnel-host>.ts.net/mcp`` and, under advanced settings, that
client's ID and secret (the secret is shown once).

Tracking issues: Glad-Labs/poindexter#237 (parent), #240 (this file),
#241 (OAuth umbrella).
"""

from __future__ import annotations

import logging
import os
import sys
from collections.abc import Awaitable, Callable, MutableMapping
from pathlib import Path
from typing import Any

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("poindexter-mcp-http")


# ---------------------------------------------------------------------------
# Tool allowlist (#239)
# ---------------------------------------------------------------------------

#: Recommended read-only set for "phone voice mode" / mobile Custom
#: Connector use. Set ``POINDEXTER_MCP_HTTP_TOOL_ALLOWLIST`` to this
#: comma-joined list to drop every write-capable tool from the HTTP
#: surface — covers "what's the system state", "what did I decide
#: about X", "what's in the queue" without risking a misheard query
#: publishing or rejecting content. See Glad-Labs/poindexter#239.
#:
#: Adjust per-deployment by exporting your own comma-separated list;
#: this constant is documentation, not the default at runtime — an
#: unset env var means "expose ALL registered tools" so behaviour
#: stays backwards compatible with pre-#239 deployments.
DEFAULT_VOICE_MOBILE_ALLOWLIST: tuple[str, ...] = (
    "search_memory",
    "recall_decision",
    "find_similar_posts",
    "list_tasks",
    "get_post_count",
    "get_setting",
    "list_settings",
    "get_audit_log",
    "get_audit_summary",
    "get_brain_knowledge",
    "check_health",
    "get_budget",
    "memory_stats",
)


def _parse_tool_allowlist(raw: str | None) -> frozenset[str] | None:
    """Parse the comma-separated allowlist env var.

    Returns:
        ``None`` when ``raw`` is unset (env var absent) — caller
        should NOT filter the registry, matching pre-#239 behaviour.
        A ``frozenset`` of names otherwise — including the empty
        set, which is the explicit "no tools exposed" choice for
        operators who want to hard-stop access without unmounting
        the route. Whitespace is stripped from each entry; empty
        entries (e.g. trailing commas) are dropped.
    """
    if raw is None:
        return None
    return frozenset(name.strip() for name in raw.split(",") if name.strip())


def _apply_tool_allowlist(mcp_instance, allowlist: frozenset[str]) -> list[str]:
    """Trim the MCPServer tool manager's registry down to ``allowlist``.

    Mutates ``mcp_instance._tool_manager`` in place via the public
    ``remove_tool`` method, so subsequent ``list_tools`` / ``call_tool``
    calls (whether reached via HTTP or any other transport sharing the
    same instance) see only the allowed names. Run this BEFORE
    ``streamable_http_app()`` to keep the HTTP ``tools/list`` response
    in sync with the filter.

    Names in the allowlist that aren't actually registered are silently
    ignored — easier to maintain a static "voice mode" list across
    versions than to keep it perfectly aligned with the current tool
    set.

    Returns the names that were REMOVED — useful for logging.
    """
    tm = mcp_instance._tool_manager
    registered = {t.name for t in tm.list_tools()}
    to_remove = sorted(registered - allowlist)
    for name in to_remove:
        tm.remove_tool(name)
    return to_remove


# ---------------------------------------------------------------------------
# Bootstrap helpers
# ---------------------------------------------------------------------------


def _seed_env_from_bootstrap() -> None:
    """Populate the env vars ``server.setup_runtime`` expects, sourcing
    from ``~/.poindexter/bootstrap.toml`` where appropriate.

    Pulls one secret:

    - ``poindexter_secret_key`` → ``POINDEXTER_SECRET_KEY`` — the JWT
      signing key. Required for *inbound* auth on this server; without
      it we can't verify any token.

    Outbound worker calls authenticate via OAuth JWTs minted from
    ``app_settings.mcp_oauth_client_*`` — no env var is required.
    Phase 3 (#249) removed the legacy static-Bearer path.
    """
    # The bootstrap reader ships in the worker tree, not in this server's venv;
    # put src/cofounder_agent on sys.path BEFORE importing it. This function runs
    # first in main(), ahead of every other path bootstrap -- when step 3 of
    # poindexter#1046 spelled the import `poindexter.brain.bootstrap` it stopped
    # resolving here, and the unit crash-looped for 27 h (2026-09-11 06:09 EDT ->
    # 09-12) with `No module named 'poindexter'` while the probe's restarts were
    # capped and deduped. tests/test_http_server_bootstrap_order.py pins this.
    _ensure_poindexter_on_path()
    from poindexter.brain.bootstrap import get_bootstrap_value  # type: ignore[import-not-found]

    secret_key = (
        os.environ.get("POINDEXTER_SECRET_KEY")
        or get_bootstrap_value("poindexter_secret_key", "")
    )
    if not secret_key:
        raise RuntimeError(
            "POINDEXTER_SECRET_KEY not found — required for OAuth JWT "
            "verification (#241). Set the env var or ensure "
            "~/.poindexter/bootstrap.toml has poindexter_secret_key = '...'.",
        )

    os.environ.setdefault("POINDEXTER_API_URL", "http://localhost:8002")
    os.environ["POINDEXTER_SECRET_KEY"] = secret_key
    os.environ.setdefault("OLLAMA_URL", "http://localhost:11434")


# ---------------------------------------------------------------------------
# ASGI auth wrapper
# ---------------------------------------------------------------------------


def _init_sentry() -> bool:
    """Best-effort Sentry (GlitchTip) init for the connector process.

    The worker, brain and Prefect flow all report to GlitchTip; the connector
    did not, so its 27-hour outage on 2026-09-12 left no trace there. Reads
    ``sentry_dsn`` / ``sentry_enabled`` / ``sentry_environment`` straight from
    ``app_settings`` (the DSN is not a secret) via the bootstrap DSN, tags the
    process ``poindexter-mcp-http`` and the tree's version. Never raises and
    never blocks startup: no SDK, no DB, no DSN all mean "run without it".
    """
    try:
        import sentry_sdk
    except ImportError:
        logger.info("[mcp-http] sentry-sdk not installed — connector errors will not reach GlitchTip")
        return False
    try:
        _ensure_poindexter_on_path()
        import asyncio

        import asyncpg  # type: ignore[import-not-found]
        from poindexter import package_version  # type: ignore[import-not-found]
        from poindexter.brain.bootstrap import (
            resolve_database_url,  # type: ignore[import-not-found]
        )
        from poindexter.brain.docker_utils import (
            hostside_service_url,  # type: ignore[import-not-found]
        )

        # No SQL in an adapter (adapter-purity ratchet): the brain's shared
        # app_settings reader owns the query; this only opens a short-lived pool.
        from poindexter.brain.secret_reader import (
            read_app_setting,  # type: ignore[import-not-found]
        )

        # Credentials stay out of GlitchTip: the same breadcrumb/event scrubber
        # and local-variables switch as the worker and the brain. Imported
        # before the SDK is initialised, so a tree without it runs without
        # Sentry rather than with an unscrubbed one.
        from poindexter.brain.sentry_scrub import (  # type: ignore[import-not-found]
            init_options,
            setting_enabled,
        )
        from poindexter.services.settings_defaults import DEFAULTS  # type: ignore[import-not-found]

        async def _read() -> dict[str, str]:
            pool = await asyncpg.create_pool(resolve_database_url(), min_size=1, max_size=1, timeout=5)
            try:
                out: dict[str, str] = {}
                for key in (
                    "sentry_dsn",
                    "sentry_enabled",
                    "sentry_environment",
                    "environment",
                    "sentry_include_local_variables",
                    "sentry_secret_scrub_patterns",
                    "glitchtip_base_url",
                    "glitchtip_host_url",
                ):
                    out[key] = (await read_app_setting(pool, key)) or ""
                return out
            finally:
                await pool.close()

        cfg = asyncio.run(_read())
    except Exception as exc:  # noqa: BLE001 — telemetry must never block the connector
        logger.warning("[mcp-http] Sentry init skipped: settings unreadable (%s: %s)", type(exc).__name__, exc)
        return False
    # The stored DSN names the compose service; this process runs on the host,
    # where that name does not resolve and every report was dropped.
    dsn = hostside_service_url(
        cfg.get("sentry_dsn", "").strip(),
        cfg.get("glitchtip_base_url", "").strip(),
        # This reads once, at startup, which on the deploy that adds the key can
        # be before the worker has seeded it.
        (cfg.get("glitchtip_host_url") or DEFAULTS["glitchtip_host_url"]).strip(),
    )
    enabled = (cfg.get("sentry_enabled") or "true").strip().lower() in ("true", "1", "yes")
    if not dsn or not enabled:
        logger.info("[mcp-http] Sentry not configured (sentry_dsn empty or sentry_enabled=false)")
        return False
    try:
        sentry_sdk.init(
            dsn=dsn,
            environment=(cfg.get("sentry_environment") or cfg.get("environment") or "production").strip(),
            release=package_version(),
            server_name="poindexter-mcp-http",
            traces_sample_rate=0.0,
            **init_options(
                extra_patterns=cfg.get("sentry_secret_scrub_patterns", ""),
                include_local_variables=setting_enabled(cfg.get("sentry_include_local_variables")),
            ),
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("[mcp-http] Sentry init failed: %s", exc)
        return False
    logger.info("[mcp-http] Sentry initialised (errors → GlitchTip as poindexter-mcp-http)")
    return True


def _ensure_poindexter_on_path() -> None:
    """Add ``src/cofounder_agent/`` to sys.path so we can import the
    OAuth issuer module that ships in the worker tree.

    Mirrors the trick in ``server._ensure_poindexter_on_path`` — the
    poindexter package isn't installed into this server's venv (we run
    via ``uv --directory mcp-server run http_server.py``), so we rely
    on the side-by-side checkout layout.
    """
    here = Path(__file__).resolve().parent
    candidate = (here / ".." / "src" / "cofounder_agent").resolve()
    candidate_str = str(candidate)
    if candidate_str not in sys.path:
        sys.path.insert(0, candidate_str)


def _oauth_jwt_wrapper(
    inner_app: Callable[
        [MutableMapping[str, Any], Callable, Callable], Awaitable[None],
    ],
) -> Callable[[MutableMapping[str, Any], Callable, Callable], Awaitable[None]]:
    """Wrap an ASGI app so every HTTP request requires a valid OAuth
    JWT in ``Authorization: Bearer <jwt>``.

    Verification is delegated to :mod:`services.auth.oauth_issuer` so
    the wire format / signing key / claim shape stay defined in one
    place. RFC 6750 §3.1 error responses (``WWW-Authenticate`` with the
    ``error`` attribute) so a Custom Connector can distinguish "token
    expired, refresh me" from "I never had a valid token".
    """
    _ensure_poindexter_on_path()
    from poindexter.services.auth.oauth_issuer import (  # type: ignore[import-not-found]
        InvalidToken,
        verify_token,
    )

    def _resource_metadata_url(scope: MutableMapping[str, Any]) -> str:
        """Build the public ``/.well-known/oauth-protected-resource`` URL.

        Reads the Host header (Tailscale Funnel / reverse proxy sets
        this to the public hostname clients connect to) and the
        forwarded scheme so the URL is what the *client* should fetch, not what
        we'd see internally on 127.0.0.1:8004.
        """
        host = ""
        scheme = "https"  # behind Funnel, always TLS-fronted
        for name, value in scope.get("headers", ()):
            lname = name.lower()
            if lname == b"host" and not host:
                host = value.decode("latin-1", errors="replace")
            elif lname == b"x-forwarded-host":
                host = value.decode("latin-1", errors="replace")
            elif lname == b"x-forwarded-proto":
                scheme = value.decode("latin-1", errors="replace")
        if not host:
            host = "127.0.0.1:8004"
            scheme = "http"
        return f"{scheme}://{host}/.well-known/oauth-protected-resource"

    async def asgi_app(
        scope: MutableMapping[str, Any],
        receive: Callable,
        send: Callable,
    ) -> None:
        if scope["type"] != "http":
            await inner_app(scope, receive, send)
            return

        async def _reject(status: int, error: str, description: str) -> None:
            # MCP 2025-03-26 §authorization REQUIRES resource_metadata=
            # so the client can discover the authorization server. Without
            # it Anthropic's Custom Connector aborts before the OAuth dance.
            metadata_url = _resource_metadata_url(scope)
            challenge = (
                f'Bearer realm="poindexter-mcp", '
                f'error="{error}", error_description="{description}", '
                f'resource_metadata="{metadata_url}"'
            ).encode("ascii")
            await send(
                {
                    "type": "http.response.start",
                    "status": status,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"www-authenticate", challenge),
                    ],
                },
            )
            body = (
                b'{"error":"' + error.encode("ascii")
                + b'","error_description":"' + description.encode("ascii") + b'"}'
            )
            await send({"type": "http.response.body", "body": body})

        provided = ""
        for name, value in scope.get("headers", ()):
            if name == b"authorization":
                provided = value.decode("latin-1", errors="replace")
                break

        if not provided.lower().startswith("bearer "):
            await _reject(401, "invalid_request", "missing bearer token")
            return

        token = provided[len("Bearer ") :].strip()
        try:
            claims = verify_token(token)
        except InvalidToken as e:
            await _reject(401, "invalid_token", str(e))
            return

        # Stash the verified claims on the scope so downstream handlers
        # (or logging middleware) can attribute the request. Doesn't
        # affect MCPServer's behaviour — it ignores keys it doesn't know.
        scope["oauth_client_id"] = claims.client_id
        scope["oauth_scopes"] = sorted(claims.scopes)

        await inner_app(scope, receive, send)

    return asgi_app


# ---------------------------------------------------------------------------
# App + entry point
# ---------------------------------------------------------------------------


def build_app():
    """Construct the FastAPI app: health route + OAuth-JWT-wrapped MCP mount.

    The MCP session manager owns a long-lived task group that handles
    streaming responses. MCPServer wires that into its inner Starlette app
    via ``lifespan=lambda app: self.session_manager.run()`` (see
    ``mcp/server/mcpserver/server.py`` ``streamable_http_app``). When we
    mount the inner Starlette app as a sub-app, FastAPI does NOT
    auto-invoke nested lifespans — so without the explicit hook below
    every MCP request fails with ``RuntimeError: Task group is not
    initialized``.
    """
    from contextlib import asynccontextmanager

    import server as poindexter_mcp  # type: ignore[import-not-found]
    from fastapi import FastAPI

    # MCPServer auto-enables DNS-rebinding protection when bound to
    # localhost, with an empty allowed_hosts list. Behind a reverse
    # proxy / Tailscale Funnel the Host header is the public hostname
    # (e.g. ``<your-funnel-host>.ts.net``) which the empty allowlist
    # rejects with HTTP 421 "Invalid Host header". The OAuth-JWT
    # wrapper above already gates access; turning off the (redundant)
    # rebinding check lets the proxy work without per-deployment
    # hostname configuration. Operators who need both can set
    # ``POINDEXTER_MCP_ALLOWED_HOSTS`` (comma-separated) instead.
    from mcp.server.transport_security import TransportSecuritySettings
    allowed = [
        h.strip()
        for h in os.environ.get("POINDEXTER_MCP_ALLOWED_HOSTS", "").split(",")
        if h.strip()
    ]
    transport_security = TransportSecuritySettings(
        enable_dns_rebinding_protection=bool(allowed),
        allowed_hosts=allowed,
    )

    # Tool allowlist (#239) — drop write-capable tools from the HTTP
    # surface BEFORE building the streamable_http app so that
    # ``tools/list`` and ``tools/call`` both reflect the trimmed set.
    # Stdio (``server.py`` direct entry point) doesn't go through
    # build_app, so it stays unaffected and exposes the full registry.
    allowlist = _parse_tool_allowlist(
        os.environ.get("POINDEXTER_MCP_HTTP_TOOL_ALLOWLIST"),
    )
    if allowlist is not None:
        removed = _apply_tool_allowlist(poindexter_mcp.mcp, allowlist)
        logger.info(
            "Tool allowlist active: %d tool(s) exposed, %d removed (%s)",
            len({t.name for t in poindexter_mcp.mcp._tool_manager.list_tools()}),
            len(removed),
            ", ".join(removed) if removed else "none",
        )

    # ``streamable_http_path="/"``: MCPServer defaults its internal route
    # to ``/mcp``. We're already FastAPI-mounting at ``/mcp`` — if we left
    # the inner path at ``/mcp`` too, the Custom Connector URL would
    # become ``/mcp/mcp``. Re-anchoring to ``/`` keeps the clean external
    # URL of ``/mcp/`` (single segment).
    inner = poindexter_mcp.mcp.streamable_http_app(  # also creates session_manager
        streamable_http_path="/",
        transport_security=transport_security,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        # Drive the MCPServer session_manager's task group for the lifetime
        # of the worker. Without this, handle_request() raises because
        # the task group never enters its async context.
        async with poindexter_mcp.mcp.session_manager.run():
            yield

    app = FastAPI(
        title="Poindexter MCP (HTTP)",
        version="1.0.0",
        lifespan=lifespan,
    )

    @app.get("/healthz")
    async def _healthz() -> dict[str, Any]:
        tools = []
        try:
            tm = getattr(poindexter_mcp.mcp, "_tool_manager", None)
            if tm is not None:
                tools = list(getattr(tm, "_tools", {}).keys())
        except Exception:  # noqa: BLE001
            # silent-ok: this introspects MCPServer PRIVATE internals
            # (`_tool_manager` / `_tools`) purely to decorate the health
            # payload with a tool count, so it is expected to break across
            # upstream versions. Degrading `tool_count` to 0 is strictly
            # better than failing the health check itself — liveness, which
            # is what /healthz exists to answer, is unaffected.
            pass
        return {
            "status": "ok",
            "service": "poindexter-mcp-http",
            "transport": "streamable-http",
            "tool_count": len(tools),
        }

    wrapped = _oauth_jwt_wrapper(inner)
    app.mount("/mcp", wrapped)
    return app


def main() -> None:
    _seed_env_from_bootstrap()
    _init_sentry()

    # mcp-server/server.py is in the same dir as this file
    here = Path(__file__).resolve().parent
    if str(here) not in sys.path:
        sys.path.insert(0, str(here))

    import server as poindexter_mcp  # type: ignore[import-not-found]

    poindexter_mcp.setup_runtime()

    import uvicorn

    host = os.environ.get("POINDEXTER_MCP_HTTP_HOST", "127.0.0.1")
    port = int(os.environ.get("POINDEXTER_MCP_HTTP_PORT", "8004"))
    logger.info(
        "Poindexter MCP HTTP transport starting on %s:%d (OAuth JWT required)",
        host, port,
    )
    app = build_app()
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
