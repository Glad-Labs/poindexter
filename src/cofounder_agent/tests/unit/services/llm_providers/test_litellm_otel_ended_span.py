"""LiteLLM's OTel callback must not write onto a span that already ended.

LiteLLM runs its success/failure logging AFTER ``acompletion`` /
``aembedding`` has returned, in a task that inherited the caller's context.
By then the caller's span (``llm.dispatch_complete`` / ``llm.dispatch_embed``)
is closed. Left at its default, LiteLLM "keeps the hierarchy shallow" by
calling ``set_status`` + ~58 ``set_attribute`` on that closed parent: the SDK
drops every one and logs ``Setting attribute on ended span.`` each time
(164,000 lines in 6 h on prod, 2026-12-20), and the model / token / cost
attributes never reach a trace.

The callback :func:`build_langfuse_otel_callback` returns has LiteLLM write
its own ``litellm_request`` child span instead. These tests drive real
``litellm`` calls (``mock_response``, no network) through that callback with
an in-memory exporter and fail if any attribute lands on an ended span.
"""

from __future__ import annotations

import asyncio
import logging
import os

import pytest

litellm = pytest.importorskip("litellm")
pytest.importorskip("opentelemetry.sdk.trace")

from opentelemetry.sdk.trace import TracerProvider  # noqa: E402
from opentelemetry.sdk.trace.export import SimpleSpanProcessor  # noqa: E402
from opentelemetry.sdk.trace.export.in_memory_span_exporter import (  # noqa: E402
    InMemorySpanExporter,
)

from poindexter.services.llm_providers import litellm_provider  # noqa: E402

_ENDED_SPAN_MARKERS = ("ended span",)


class _EndedSpanWarnings(logging.Handler):
    """Collects the SDK's dropped-write warnings (it logs, never raises)."""

    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        message = record.getMessage()
        if any(marker in message for marker in _ENDED_SPAN_MARKERS):
            self.messages.append(message)


_CALLBACK_LISTS = (
    "callbacks",
    "success_callback",
    "failure_callback",
    "_async_success_callback",
    "_async_failure_callback",
)


@pytest.fixture(scope="module")
def _shared_rig():
    """One provider + one production-built callback for the whole module.

    Module-scoped because LiteLLM copies a callback into process-wide lists on
    first use and keeps one instance per callback class: a second instance
    built for a later test would never fire.
    """
    patcher = pytest.MonkeyPatch()
    patcher.delenv(litellm_provider.LITELLM_REQUEST_SPAN_ENV, raising=False)
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))

    callback = litellm_provider.build_langfuse_otel_callback(
        host="http://langfuse.invalid",
        public_key="pk-test",
        secret_key="sk-test",
        tracer_provider=provider,
    )
    patcher.setattr(litellm, "callbacks", [callback])

    handler = _EndedSpanWarnings()
    sdk_logger = logging.getLogger("opentelemetry.sdk.trace")
    sdk_logger.addHandler(handler)
    try:
        yield provider.get_tracer("test"), exporter, handler
    finally:
        sdk_logger.removeHandler(handler)
        patcher.undo()
        for name in _CALLBACK_LISTS:
            registered = getattr(litellm, name, None)
            if isinstance(registered, list):
                registered[:] = [cb for cb in registered if cb is not callback]
        provider.shutdown()


@pytest.fixture
def otel_rig(_shared_rig):
    tracer, exporter, handler = _shared_rig
    exporter.clear()
    handler.messages.clear()
    return tracer, exporter, handler


async def _settle(exporter: InMemorySpanExporter, parent_name: str) -> None:
    """LiteLLM logs after the call returns; give that logging time to run."""
    for _ in range(100):
        names = {s.name for s in exporter.get_finished_spans()}
        if names - {parent_name}:
            break
        await asyncio.sleep(0.05)
    await asyncio.sleep(0.2)


async def _call(kind: str) -> None:
    # OpenAI-shaped names on purpose: for an ``ollama/`` model LiteLLM's cost
    # lookup asks the local Ollama server for model info, mock or not.
    if kind == "embed":
        await litellm.aembedding(
            model="openai/text-embedding-3-small", input=["hello"], mock_response=[0.1, 0.2],
        )
    else:
        await litellm.acompletion(
            model="openai/gpt-4o-mini",
            messages=[{"role": "user", "content": "hello"}],
            mock_response="hi",
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "kind, parent_name",
    [("embed", "llm.dispatch_embed"), ("complete", "llm.dispatch_complete")],
)
async def test_no_attribute_is_set_on_the_ended_caller_span(otel_rig, kind, parent_name):
    tracer, exporter, warnings = otel_rig

    with tracer.start_as_current_span(parent_name) as parent:
        await _call(kind)
    # The caller's span is closed here, before LiteLLM's logging has run.
    assert not parent.is_recording()

    await _settle(exporter, parent_name)

    assert warnings.messages == [], (
        f"{len(warnings.messages)} write(s) hit an ended span, e.g. "
        f"{warnings.messages[0]!r}: LiteLLM is stamping the caller's closed span "
        "instead of its own litellm_request span"
    )
    request_spans = [s for s in exporter.get_finished_spans() if s.name == "litellm_request"]
    assert len(request_spans) == 1, [s.name for s in exporter.get_finished_spans()]
    (request_span,) = request_spans
    # The data is kept, on a child of the caller's span in the same trace.
    assert request_span.parent is not None
    assert request_span.parent.span_id == parent.get_span_context().span_id
    assert request_span.context.trace_id == parent.get_span_context().trace_id
    assert any(key.startswith("gen_ai.") for key in request_span.attributes), (
        f"litellm_request carries no gen_ai.* attributes: {dict(request_span.attributes)}"
    )


def test_builder_overrides_an_operator_false(monkeypatch):
    """A stray ``false`` in the environment must not bring the flood back."""
    monkeypatch.setenv(litellm_provider.LITELLM_REQUEST_SPAN_ENV, "false")
    litellm_provider.build_langfuse_otel_callback(
        host="http://langfuse.invalid",
        public_key="pk-test",
        secret_key="sk-test",
        tracer_provider=TracerProvider(),
    )

    assert os.environ[litellm_provider.LITELLM_REQUEST_SPAN_ENV] == "true"
