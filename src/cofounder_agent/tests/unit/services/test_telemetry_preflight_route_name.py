"""A request that only partial-matches a route must not crash span naming.

opentelemetry-instrumentation-fastapi up to 0.62b1 read ``route.path`` on a
PARTIAL match without a guard. FastAPI >= 0.137 lists each ``include_router``
block in ``app.routes`` as a node with no ``.path``, and a CORS preflight
``OPTIONS`` partial-matches it, so the instrumentation raised
``AttributeError`` outside every middleware and the request returned 500
before CORS could answer. Found live 2026-08-02 on the first preflight the
worker ever received, and carried as a monkeypatch in ``services/telemetry.py``
until the instrumentation started flattening included routers itself (0.67).

The monkeypatch is gone. These tests hold the behaviour it stood in for,
against a real FastAPI app, so a downgrade or an upstream regression fails
here instead of in production.
"""

import pytest

otel_fastapi = pytest.importorskip(
    "opentelemetry.instrumentation.fastapi",
    reason="opentelemetry instrumentation is an optional dependency",
)


def _scope(method: str) -> dict:
    from fastapi import APIRouter, FastAPI

    app = FastAPI()
    router = APIRouter()

    @router.get("/api/probe/{item}")
    async def _probe(item: str):  # pragma: no cover - never dispatched
        return {"item": item}

    app.include_router(router)
    return {
        "type": "http",
        "app": app,
        "method": method,
        "path": "/api/probe/7",
        "root_path": "",
        "headers": [],
    }


@pytest.mark.parametrize("method", ["OPTIONS", "DELETE"])
def test_a_method_mismatch_names_the_span_instead_of_raising(method):
    assert otel_fastapi._get_route_details(_scope(method)) == "/api/probe/{item}"


def test_a_full_match_keeps_the_route_template():
    assert otel_fastapi._get_route_details(_scope("GET")) == "/api/probe/{item}"


def test_the_instrumented_app_answers_a_preflight():
    """End to end through the ASGI wrapper, the way the worker runs it."""
    from fastapi import APIRouter, FastAPI
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.testclient import TestClient
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

    app = FastAPI()
    router = APIRouter()

    @router.get("/api/probe")
    async def _probe():
        return {"ok": True}

    app.include_router(router)
    app.add_middleware(CORSMiddleware, allow_origins=["https://example.test"], allow_methods=["GET"])
    FastAPIInstrumentor.instrument_app(app)
    try:
        client = TestClient(app)
        preflight = client.options(
            "/api/probe",
            headers={"Origin": "https://example.test", "Access-Control-Request-Method": "GET"},
        )
        assert preflight.status_code == 200
        assert client.get("/api/probe").json() == {"ok": True}
    finally:
        FastAPIInstrumentor.uninstrument_app(app)
