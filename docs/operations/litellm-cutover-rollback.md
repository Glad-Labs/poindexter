# Switching the LLM provider

Every model call goes through a **provider**: the part that knows how to talk to a model server. You shouldn't need to change it. This page is for when you suspect LiteLLM, the default, is causing a problem.

| Provider        | Talks to                                                           | Use it when                                                 |
| --------------- | ------------------------------------------------------------------ | ----------------------------------------------------------- |
| `litellm`       | Ollama, and cloud vendors if you allow them                        | Always. The default for every tier                          |
| `openai_compat` | One server that speaks the OpenAI API (vLLM, llama.cpp, LM Studio) | Your models run on such a server                            |
| `ollama_native` | Ollama only                                                        | You want to rule LiteLLM out, and all your models are local |

To change which **model** does a job, or which **machine** runs it, you don't need another provider. Set the model (`pipeline_writer_model` and so on), or see [Routing a model to another endpoint](model-endpoint-routing.md).

## Before you switch

`ollama_native` does less than LiteLLM:

- It can't call cloud models. A model named `anthropic/...` fails.
- It ignores `model_api_base_overrides`, so a model you moved to a second graphics card is asked for on the main one, and may not be installed there.
- It sends text only. Image checks don't work.
- It uses one context size, `ollama_num_ctx`, for everything.
- It has no tool calling, which the console chat needs.
- Its calls don't show up in Langfuse.

So on a setup with a cloud writer or a second Ollama, switch one tier for a test, not all of them.

## Switch and test

There are five tiers: `free`, `budget`, `standard`, `premium`, `flagship`. The pipeline mostly uses `standard`. The change applies to the next call; nothing needs a restart.

```bash
poindexter settings set plugin.llm_provider.primary.standard ollama_native
```

Watch the next run, then compare failures and speed in the database:

```sql
SELECT model, phase, success, count(*), round(avg(duration_ms)) AS avg_ms
  FROM cost_logs
 WHERE created_at > now() - interval '1 hour'
 GROUP BY 1, 2, 3
 ORDER BY 4 DESC;
```

## Switch back

```bash
poindexter settings set plugin.llm_provider.primary.standard litellm
```

Check that no tier was left behind:

```bash
poindexter settings list --search plugin.llm_provider.primary
```

If a tier's setting is missing, or names a provider that isn't installed, `ollama_native` is used. The second case logs `falling back to ollama_native`.

## If a LiteLLM update caused it

Switching provider only hides that. Put the previous version back: revert the pull request that changed `litellm` in `src/cofounder_agent/pyproject.toml` and `poetry.lock`, then let the deploy rebuild the images.

LiteLLM updates aren't merged automatically, because its unit tests use a fake server. Before merging one, run one real call of each kind you use: plain text, JSON output, images and embeddings.

## See also

- [LiteLLM provider](../architecture/services/litellm_provider.md): how it works inside.
- [Cost tiers](../architecture/cost-tier-routing.md): what the tiers mean.
