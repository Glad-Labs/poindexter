# LiteLLM provider

**File:** `src/cofounder_agent/poindexter/services/llm_providers/litellm_provider.py`
**Tested by:** `tests/unit/services/llm_providers/test_litellm_*.py`, `tests/unit/services/test_litellm_provider.py`, `tests/integration/test_litellm_cost_parity.py`
**Last reviewed:** 2026-12-26

## What it does

`LiteLLMProvider` is the default LLM router. Every call that goes through
`dispatch_complete` reaches it, because all five
`plugin.llm_provider.primary.<tier>` settings (`free`, `budget`, `standard`,
`premium`, `flagship`) are seeded to `litellm`. The LiteLLM library handles each
vendor's auth, base URL, request shape and prices; this class adds the local
rules around it.

It has three methods, all async:

- **`complete(messages, model, **kwargs)`** returns a `Completion` with the
  text, token counts, finish reason and any tool calls. Its `raw` dict carries
  `response_cost` when LiteLLM knows the model's price, Anthropic cache-token
  counts, and Ollama's decode and prefill times
  ([decode-split-capture.md](../decode-split-capture.md)).
- **`stream(messages, model, **kwargs)`** yields `Token(text, finish_reason)`
  per chunk.
- **`embed(text, model)`** returns a list of floats.

## Model names

LiteLLM reads the provider off the front of the model name. A bare name gets
`default_prefix`:

| Setting holds                 | Sent as                         |
| ----------------------------- | ------------------------------- |
| `gemma3:27b`                  | `ollama/gemma3:27b`             |
| `ollama/phi4:14b`             | unchanged                       |
| `anthropic/<model>`           | unchanged, a paid call          |
| `openrouter/<vendor>/<model>` | unchanged, a paid call          |
| `http://host:port/v1`         | unchanged, used as the endpoint |

Do not rename a `*_model` setting to `ollama_chat/` yourself.
`model_api_base_overrides` matches the exact resolved name, so the renamed model
would miss its pinned server and load on the other GPU. When a message holds
several images, the provider makes that switch itself, after the lookup.

## Paid calls are refused by default

A call is paid when its endpoint is not local, or when its prefix is not one of
`ollama`, `ollama_chat`, `vllm`, `lm_studio`, `openai_compat`, `custom`,
`text-completion-openai-compatible`. Paid calls raise `RuntimeError` until you
opt in:

```bash
poindexter settings set plugin.llm_provider.litellm.allow_paid_base_url true
```

Cloud keys come from encrypted settings, not from the environment
(`configure_cloud_api_keys`). The spend caps are separate and still apply; see
[cost-tier-routing.md](../cost-tier-routing.md).

## Configuration

The `plugin.llm_provider.litellm` setting holds a JSON `config` object, read on
every call:

| Key                                                    | Code default                              | What it does                                                           |
| ------------------------------------------------------ | ----------------------------------------- | ---------------------------------------------------------------------- |
| `api_base`                                             | `OLLAMA_API_BASE`, then `OLLAMA_BASE_URL` | Endpoint for local models                                              |
| `model_api_base_overrides`                             | none                                      | Resolved model name to endpoint, for a model pinned to a second server |
| `timeout_seconds`                                      | `120` (seeded `300`)                      | Default timeout; a caller's `timeout_s` wins                           |
| `drop_params`                                          | `true`                                    | Drop OpenAI parameters the target does not support                     |
| `default_prefix`                                       | `ollama/`                                 | Prefix for bare names                                                  |
| `reasoning_content_fallback`                           | `true`                                    | Use the reasoning text when a thinking model returns empty content     |
| `cloud_max_tokens`                                     | `8192`                                    | Output budget for a paid call that set none                            |
| `coldload_reclaim_enabled` / `coldload_reclaim_min_gb` | `true` / `8`                              | Free idle GPU sidecars before a model this large loads                 |

Four more are flat settings, so you can change one without editing JSON:
`plugin.llm_provider.litellm.allow_paid_base_url`,
`plugin.llm_provider.litellm.anthropic_prompt_caching`,
`plugin.llm_provider.litellm.unpriced_cost_per_1k_usd` (below), and
`plugin.llm_provider.litellm.disable_aiohttp_transport` (this one needs a worker
restart). A value inside the JSON wins over the flat setting.

## Switching away from it

Point one tier at the direct Ollama provider:

```bash
poindexter settings set plugin.llm_provider.primary.standard ollama_native
```

The next call uses it. It speaks only to Ollama, so paid models stop working on
that tier. The full procedure is in
[litellm-cutover-rollback.md](../../operations/litellm-cutover-rollback.md).

## When something goes wrong

- **The call fails.** The error reaches the caller. There is no chain of
  providers to fall through: only an unknown provider name falls back, to
  `ollama_native`, with a warning. A call stopped by a spend cap is retried on
  the local model in `cost_guard_local_fallback_model`.
- **The model returns nothing.** `text` is empty and the call still counts as
  successful, so the caller has to check. A recovery from the reasoning text is
  logged as a warning.
- **LiteLLM does not know the model.** Prices and per-model rules come from a
  list LiteLLM downloads from GitHub when a process starts. If the download
  fails, or a call beats it, a model newer than the bundled copy is unknown.
  Two things then keep the call working:
  - A parameter the model refuses is dropped after the first 400, and the call
    is retried once. Newer Claude models refuse `temperature`, and without the
    list LiteLLM sends it.
  - The cost is estimated at
    `plugin.llm_provider.litellm.unpriced_cost_per_1k_usd` (default `0.01`, $10
    per million tokens), so the spend cap still counts it, and an
    `llm_price_unknown` finding goes to Discord. A local model is never
    estimated.

The provider writes nothing to the database. The dispatcher logs each call to
`cost_logs`.

## See also

- [cost-tier-routing.md](../cost-tier-routing.md): which setting picks the model for each step.
- [model-endpoint-routing.md](../../operations/model-endpoint-routing.md): which server a model runs on.
- [cost-logs-model-identity.md](../cost-logs-model-identity.md): how the model name is recorded.
