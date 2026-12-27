# Content Router Service

**File:** `src/cofounder_agent/poindexter/services/content_router_service.py`
**Tested by:** `src/cofounder_agent/tests/unit/services/test_content_router_service.py`
**Last reviewed:** 2026-12-26

## What it does

`process_content_generation_task()` runs one task through its pipeline. It
collects what the pipeline needs (settings, image service, style history, model
choices, the active experiment), reads the task's `template_slug`, and hands
everything to [`TemplateRunner`](./template_runner.md). The graph decides which
steps run and in what order. The router knows nothing about them.

It is called by the Prefect flow, `services/flows/content_generation.py`.

## Public API

- `await process_content_generation_task(topic, style, tone, target_length, tags=None, generate_featured_image=True, database_service=None, task_id=None, models_by_phase=None, quality_preference=None, category=None, target_audience=None, *, site_config, platform=None) -> dict`

`database_service` and `site_config` are required in practice. The result is the
pipeline's final state, and `result["status"]` says how it ended.

## What it writes

| Event in `audit_log`            | When                                                                |
| ------------------------------- | ------------------------------------------------------------------- |
| `task_started`                  | The run is about to start                                           |
| `template_completed`            | The graph finished or stopped, with the step it stopped at          |
| `missing_template_slug`         | The task has no template                                            |
| `error`                         | A step raised, or the runner did                                    |
| `dry_run_halt`                  | The run failed because `pipeline_dry_run_mode` is on                |
| `image_rebuild_target_moved_on` | An image rebuild's draft was approved or rejected before it started |

`pipeline_complete`, `generation_complete`, `writer_fallback`, `qa_passed` and
`qa_failed` are old events that nothing writes any more.

It also updates `pipeline_tasks` on failure, and sends a `task.failed` webhook
event when the runner raises.

## Failure modes

- **No `template_slug`:** the task is marked `failed`. There is no default
  pipeline to fall back to. Set `default_template_slug`, which is copied onto
  each task as it is created.
- **A step raises:** the task is marked `failed` with the step's name and error.
- **The runner raises:** the task is marked `failed`, and whatever was generated
  is kept in `task_metadata` for review.
- **QA rejects the draft:** not an error. `qa.aggregate` saves the rejection and
  stops the graph.
- **An image rebuild arrives too late:** the task is marked `cancelled`, because
  trying again can never work.

## Common ops

See why recent runs failed:

```sql
SELECT timestamp, task_id, details->>'error' AS error
FROM audit_log
WHERE event_type = 'error' AND source = 'content_router'
ORDER BY timestamp DESC LIMIT 20;
```

## See also

- [Template runner](./template_runner.md): runs the graph.
- [Multi-agent pipeline](../multi-agent-pipeline.md): what each step does.
- [Multi-model QA](./multi_model_qa.md): the checks.
