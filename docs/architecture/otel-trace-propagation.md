# OpenTelemetry trace propagation — bring your own collector

Poindexter emits standards-compliant [OpenTelemetry](https://opentelemetry.io/)
traces over OTLP. Point it at **your own** OTLP-compatible backend (Grafana
Tempo, Honeycomb, Datadog, Jaeger, …) and you get the pipeline's spans in the
tooling you already run — no coupling to the backends this repo happens to ship.

## Turn it on

Two settings (both in `app_settings`, DB-backed):

| Setting                       | Value                                                                              |
| ----------------------------- | ---------------------------------------------------------------------------------- |
| `enable_tracing`              | `true`                                                                             |
| `otel_exporter_otlp_endpoint` | your collector's OTLP/HTTP traces endpoint, e.g. `http://localhost:4318/v1/traces` |

When `enable_tracing=true` but no endpoint is set, spans are still created but
not exported (a warning is logged) — so nothing breaks, you just see no traces
until you point it somewhere. When `enable_tracing` is false, tracing is a
no-op. The minimal `docker-compose.consumer.yml` stack ships **no** tracing
backend, so this is opt-in there.

## What's instrumented

`services/telemetry.py::setup_telemetry` wires:

- **Inbound HTTP** — `FastAPIInstrumentor` extracts the W3C `traceparent`
  header off incoming requests, so a trace started upstream continues here.
- **Outbound HTTP (egress)** — `HTTPXClientInstrumentor` emits a client span
  for every outbound `httpx` call (Ollama, LiteLLM, web research, publish) and
  **injects the W3C `traceparent` header** so the downstream service joins the
  same trace.
- **Global propagator** — pinned to W3C Trace Context
  (`TraceContextTextMapPropagator`). The OTel default is already W3C; pinning it
  makes the standards contract explicit and guarantees header injection.
- **Hot-path spans** — `@traced_method` on the Ollama client (`ollama.generate`
  / `chat` / `embed`), with long prompt attributes truncated to keep span size
  sane (full prompt bodies live in Langfuse via `@observe`).
- **LLM auto-spans** — `OpenAIInstrumentor`, where the OpenAI SDK path is used.
- **LiteLLM request spans** — every call through the LiteLLM router gets a
  `litellm_request` span carrying the `gen_ai.*` attributes (model, token
  counts, cost), as a child of the `llm.dispatch_complete` /
  `llm.dispatch_embed` span that made the call. See
  [LiteLLM logs after the call returns](#litellm-logs-after-the-call-returns).
- **DB queue (enqueue → claim)** — `tasks_db.add_task` injects the enqueuer's
  W3C carrier into the new row's `pipeline_tasks.trace_context` column; the
  Prefect content-generation flow re-hydrates it at claim time and attaches it
  around its root span. This carries `traceparent` across the one boundary an
  HTTP propagator can't see — a database row — so a content run links back to
  the API request or scheduled job that created it instead of starting a
  disconnected trace.

All of it degrades gracefully: if an OpenTelemetry distribution isn't installed,
the corresponding symbol is `None` and that instrumentation is skipped without
error.

## Cross-linking to Langfuse (optional)

If you run [Langfuse](https://langfuse.com/) for LLM observability alongside your
OTLP trace backend, the content-pipeline root span carries a `langfuse.trace_url`
(and `langfuse.trace_id`) attribute — a clickable deep-link from the Tempo/Jaeger
span straight to the matching Langfuse trace.

This works because the two systems already share a trace id. LiteLLM's Langfuse
integration emits each LLM call as an OTel span parented under the **active**
span (it auto-detects the current context), and Langfuse keys its trace on the
ingested OTLP `trace_id`. So once W3C propagation is coherent (above), the run's
generations land in Langfuse under the **same** `trace_id` the root span already
has — the deep-link is just `{langfuse_host}/trace/{trace_id}`, built by
`plugins.tracing.stamp_langfuse_trace_url`. No Langfuse host configured → the
attribute is simply absent.

## LiteLLM logs after the call returns

LiteLLM runs its OpenTelemetry callback from a background task, after
`acompletion` / `aembedding` has already returned to the caller. The task
inherits the caller's context, so the "active span" it sees is
`llm.dispatch_complete` or `llm.dispatch_embed`, and that span has ended by the
time the callback runs.

By default LiteLLM does not create a span of its own when it finds an active
one; it writes its status and about 58 attributes onto that parent. On an ended
span the SDK drops every write and logs `Setting attribute on ended span.` once
per attribute. On prod that was 164,000 warnings in six hours (2026-12-20),
arriving in bursts with each topic-dedup embedding batch, and none of LiteLLM's
attributes reached a trace.

`litellm_provider.build_langfuse_otel_callback` therefore sets LiteLLM's
`USE_OTEL_LITELLM_REQUEST_SPAN=true` whenever it builds the callback. LiteLLM
then starts a `litellm_request` span parented to the caller's span (an ended
span is still a valid parent), back-dated to the call's real start and end
times. The value is forced on, so there is nothing to configure.
`tests/unit/services/llm_providers/test_litellm_otel_ended_span.py` drives real
LiteLLM calls through that callback and fails on any write to an ended span.

If the warning comes back, a new caller is holding a span past its `with`
block: the SDK message carries no stack, so reproduce it with an in-memory
exporter the way that test does. Do not lower the log level for
`opentelemetry.sdk.trace`, because each warning is a dropped attribute.

### One generation holds the token counts

Langfuse reads `litellm_request` as a generation with the call's usage, and it
sums usage over every generation in a trace. A caller that wraps the call in
its own `@observe` generation must therefore leave usage off it. Once the
request span existed, `ollama_chat_text` recorded the same counts a second
time: all six of its traces between 16:01 and 19:04 UTC on 2026-12-20 held two
generations with identical usage (3,097 in / 383 out twice on one call).

`LiteLLMProvider.complete` sets `Completion.raw["langfuse_usage_recorded"]`
(`LANGFUSE_USAGE_RECORDED_KEY` in `plugins/llm_provider.py`) when the Langfuse
callback is registered, and `ollama_chat_text` skips `usage_details` when it
sees that marker. A completion without it (another provider, tracing off, the
direct-httpx fallback) keeps its usage on the `ollama_chat_text` generation,
which is then the only record. A new `@observe` generation around a dispatch
should record usage the same way, or not at all: `topic_ranking._ollama_chat_json`
records none and reads correctly.

## Coverage

Trace context survives every **HTTP** hop (FastAPI inbound + httpx egress) **and
the `pipeline_tasks` DB queue** (enqueue → claim). When a task is created inside
an active trace — an API request, an MCP call — `add_task` stamps the W3C carrier
onto the row; the Prefect flow re-hydrates it at claim and parents its root span
to that trace. The whole content-generation run, from the enqueuing request
through every pipeline node and LLM call, renders as **one trace** in your
backend.

Tasks created with no active trace (scheduled jobs, CLI invocations) store a
NULL `trace_context` and the flow starts a fresh root span — exactly the
pre-propagation behaviour, so the column is purely additive.

One seam remains by design: the carrier links a run to its **enqueuer's** trace,
not across an in-flight `traceparent` propagated live through the Prefect worker
subprocess at runtime. The flow already owns a root span per run (#711); the DB
carrier parents it. Point your collector at the endpoint above and you get
coherent end-to-end traces today.
