"""A route's own failure is a server fault, never an "invalid request".

``InputValidationMiddleware`` used to keep ``call_next`` inside the ``try``
that guards its validation steps, so it answered for every exception a route
raised. Seen in production on 2026-12-21: ``/api/logs`` and ``/api/traces``
hit an upstream ``ConnectTimeout`` and returned ``400 Invalid request:
ConnectTimeout`` under the log line "Request validation middleware error".
A route's ``ValueError`` was worse: its message went to the caller verbatim
as the 400's ``detail``.

These tests run a real app through the real middleware and the real
exception handlers, because the unit tests beside this file call
``dispatch`` with a mock ``call_next`` and so could not see where a raised
exception lands.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from starlette.requests import ClientDisconnect

from middleware.input_validation import InputValidationMiddleware
from poindexter.utils.exception_handlers import register_exception_handlers

_SECRET = "dsn=postgresql://user:hunter2@db/internal"
_SKIP_PATH = "/api/health"


@pytest.fixture
def client() -> TestClient:
    app = FastAPI()
    register_exception_handlers(app)
    app.add_middleware(InputValidationMiddleware)

    @app.get("/api/upstream-timeout")
    async def upstream_timeout():
        raise httpx.ConnectTimeout("upstream did not answer")

    @app.get("/api/value-error")
    async def value_error():
        raise ValueError(_SECRET)

    @app.post("/api/value-error")
    async def value_error_post():
        raise ValueError(_SECRET)

    @app.get("/api/not-found")
    async def not_found():
        raise HTTPException(status_code=404, detail="no such thing")

    @app.get(_SKIP_PATH)
    async def skipped_path_that_fails():
        raise RuntimeError("health route broke")

    @app.post("/api/echo")
    async def echo():
        return {"ok": True}

    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.unit
def test_the_skip_path_used_here_is_really_skipped():
    # The skip-path case below is only meaningful while this path is on the list.
    assert _SKIP_PATH in InputValidationMiddleware.SKIP_VALIDATION_PATHS


@pytest.mark.unit
@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/upstream-timeout"),
        ("GET", "/api/value-error"),
        ("POST", "/api/value-error"),
        ("GET", _SKIP_PATH),
    ],
)
def test_a_route_that_raises_is_a_500_in_the_error_envelope(client, method, path):
    kwargs = {"json": {}} if method == "POST" else {}
    resp = client.request(method, path, **kwargs)

    assert resp.status_code == 500
    body = resp.json()
    assert body["error_code"] == "INTERNAL_ERROR"
    assert "Invalid request" not in resp.text


@pytest.mark.unit
@pytest.mark.parametrize("method", ["GET", "POST"])
def test_a_routes_exception_message_never_reaches_the_caller(client, method):
    kwargs = {"json": {}} if method == "POST" else {}
    resp = client.request(method, "/api/value-error", **kwargs)

    assert "hunter2" not in resp.text
    assert _SECRET not in resp.text


@pytest.mark.unit
def test_a_routes_http_exception_keeps_its_status(client):
    assert client.get("/api/not-found").status_code == 404


@pytest.mark.unit
def test_a_bad_request_is_still_refused_before_the_route_runs(client):
    resp = client.post(
        "/api/echo", content=b"<x/>", headers={"content-type": "text/xml"}
    )
    assert resp.status_code == 400


@pytest.mark.unit
def test_a_good_request_still_reaches_the_route(client):
    resp = client.post("/api/echo", json={"a": 1})
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}


@pytest.mark.unit
@pytest.mark.asyncio
async def test_a_caller_who_hangs_up_mid_body_is_not_logged_as_an_error(monkeypatch):
    # /token logged "Request validation middleware error ... ClientDisconnect"
    # at error level; a dropped connection is not a fault on this side.
    from middleware import input_validation

    mw = InputValidationMiddleware(app=MagicMock())
    monkeypatch.setattr(mw, "_validate_headers", MagicMock())
    monkeypatch.setattr(mw, "_validate_body", AsyncMock(side_effect=ClientDisconnect()))
    log = MagicMock()
    monkeypatch.setattr(input_validation, "logger", log)

    req = MagicMock()
    req.scope = {"path": "/token"}
    req.method = "POST"
    req.headers = {"content-type": "application/x-www-form-urlencoded"}
    call_next = AsyncMock()

    await mw.dispatch(req, call_next)

    call_next.assert_not_awaited()
    log.error.assert_not_called()
    log.warning.assert_not_called()
