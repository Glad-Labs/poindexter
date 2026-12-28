"""Every API route needs a token unless it is listed here as public.

Auth used to be applied per route, so one forgotten ``Depends`` on a new
operator route shipped an open endpoint (poindexter#752). This test finds every
``APIRouter`` in ``poindexter.routes`` and in the business modules by itself and
checks two things:

- a route that doesn't resolve ``verify_api_token`` must be in ``_PUBLIC``;
- a router with no public route must enforce the token at construction
  (``APIRouter(dependencies=[Depends(verify_api_token)])``), so the next route
  added to it is closed without anyone remembering.

Until 2026-12-27 it checked a hand-typed list of routers, and twelve newer
operator routers (chat, social, game mode, service restart and others) had never
been added to it. All twelve did require a token.
"""

from __future__ import annotations

import importlib
import importlib.util
import pkgutil

import pytest
from fastapi import APIRouter
from fastapi.routing import APIRoute

import poindexter.modules
import poindexter.routes
from middleware.api_token_auth import verify_api_token

pytestmark = pytest.mark.unit

# Routes anyone may call. Adding one here is a decision to expose it.
_PUBLIC: set[str] = {
    # Published content, read by the public site and feed readers.
    "GET /images/generated/{filename}",
    "GET /api/posts",
    "GET /api/posts/search",
    "GET /api/posts/{slug}",
    "GET /api/categories",
    "GET /api/categories/{slug}",
    "GET /api/tags",
    "GET /api/podcast/feed.xml",
    "GET /api/podcast/episodes/{task_id}.mp3",
    "GET /api/video/feed.xml",
    # Draft previews: the unguessable token in the path is the credential.
    "GET /api/posts/preview/{preview_token}",
    "GET /preview/{preview_token}",
    # Reader sign-up and opt-out.
    "POST /api/newsletter/subscribe",
    "POST /api/newsletter/unsubscribe",
    # The OAuth issuer: a client has no token until it has called these.
    "GET /.well-known/oauth-authorization-server",
    "GET /.well-known/openid-configuration",
    "GET /.well-known/oauth-protected-resource",
    "GET /.well-known/oauth-protected-resource/mcp",
    "GET,POST /authorize",
    "POST /register",
    "POST /revoke",
    "POST /token",
    # Webhooks check their own shared secret or signature.
    "POST /api/webhooks/alertmanager",
    "POST /api/webhooks/lemon-squeezy",
    "POST /api/webhooks/resend",
    # The tailnet-only voice page.
    "GET /voice/join",
}


def _route_requires_auth(route: APIRoute) -> bool:
    """True if ``verify_api_token`` is anywhere in the route's dependency
    tree — covers param-level, route-level, and router-level ``Depends``
    regardless of the parameter name."""
    dependant = getattr(route, "dependant", None)
    if dependant is None:
        return False
    seen: set[int] = set()
    stack = [dependant]
    while stack:
        dep = stack.pop()
        if id(dep) in seen:
            continue
        seen.add(id(dep))
        if getattr(dep, "call", None) is verify_api_token:
            return True
        stack.extend(getattr(dep, "dependencies", ()))
    return False


def _routers() -> dict[str, APIRouter]:
    """Every router defined in the routes package or a business module."""
    names = [
        f"{poindexter.routes.__name__}.{m.name}"
        for m in pkgutil.iter_modules(poindexter.routes.__path__)
    ]
    names += [
        f"{pkg.name}.routes"
        for pkg in pkgutil.iter_modules(
            poindexter.modules.__path__, poindexter.modules.__name__ + "."
        )
        if pkg.ispkg and importlib.util.find_spec(f"{pkg.name}.routes")
    ]
    found: dict[int, tuple[str, APIRouter]] = {}
    for name in names:
        for attr, value in vars(importlib.import_module(name)).items():
            if isinstance(value, APIRouter):
                found.setdefault(id(value), (f"{name}.{attr}", value))
    return dict(found.values())


_ROUTERS = _routers()


def _label(route: APIRoute) -> str:
    return f"{','.join(sorted(route.methods or []))} {route.path}"


def _open_routes(router: APIRouter) -> set[str]:
    return {
        _label(r)
        for r in router.routes
        if isinstance(r, APIRoute) and not _route_requires_auth(r)
    }


def test_the_scan_found_the_routers() -> None:
    """A renamed package must not turn the checks below into a pass on nothing."""
    assert len(_ROUTERS) >= 30
    assert sum(len(r.routes) for r in _ROUTERS.values()) >= 120


def test_only_the_listed_routes_are_open() -> None:
    found = {label for router in _ROUTERS.values() for label in _open_routes(router)}
    assert not found - _PUBLIC, (
        "These routes take no token. Add router-level "
        "`dependencies=[Depends(verify_api_token)]`, or list the route in _PUBLIC "
        f"if anyone may call it: {sorted(found - _PUBLIC)}"
    )
    assert not _PUBLIC - found, (
        f"Listed as public but not open, or gone; remove: {sorted(_PUBLIC - found)}"
    )


@pytest.mark.parametrize("name", sorted(_ROUTERS))
def test_a_closed_router_is_closed_at_construction(name: str) -> None:
    router = _ROUTERS[name]
    if _open_routes(router):
        pytest.skip("has public routes, which test_only_the_listed_routes_are_open covers")
    assert any(
        getattr(dep, "dependency", None) is verify_api_token
        for dep in router.dependencies
    ), (
        f"{name} has no router-level verify_api_token, so a new route on it would "
        "be open. Add `dependencies=[Depends(verify_api_token)]` to its APIRouter(...)."
    )
