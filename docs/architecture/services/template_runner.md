# Template Runner

**File:** `src/cofounder_agent/poindexter/services/template_runner.py`
**Tested by:** `tests/unit/services/test_template_runner_postgres_checkpointer.py`, `test_template_runner_state_partition.py`, `test_checkpoint_resumable.py`
**Last reviewed:** 2026-12-26

## What it does

`TemplateRunner` runs every pipeline: articles, the dev diary, media renders and
the maintenance graphs. It loads the pipeline's graph from the
`pipeline_templates` table, runs its steps with LangGraph, saves progress after
each one, and returns a summary.

## Public API

- `TemplateRunner(pool, *, site_config, checkpointer_dsn=None)`
- `await runner.run(template_slug, initial_state, *, thread_id=None, resume=False, resume_value=None, on_event=None) -> TemplateRunSummary`
  - `thread_id` names the saved progress. It defaults to the task id.
  - `resume=True` continues a paused run instead of starting again.
  - `on_event` receives live progress.
- `TemplateRunSummary`: `ok`, `template_slug`, `halted_at`, `records` (one per
  step), `final_state`.
- `await has_resumable_checkpoint(pool, thread_id) -> bool`

## How it works

- **Data and services travel separately.** Plain values stay in the saved state.
  Live objects (database, settings, image service) are passed alongside and are
  never saved.
- **A step's output must be declared.** LangGraph drops any key missing from
  `PipelineState`, without an error. Add new keys there.
- **QA steps share one list.** Each appends to `qa_rail_reviews`, which keeps
  them all. `qa.rewrite` clears the list before the second pass.
- **Progress survives a restart.** With
  `template_runner_use_postgres_checkpointer` on (the default), progress is saved
  in Postgres. Saved progress from an older version of a graph is thrown away.
- **Each step is recorded** in `atom_runs` (what ran, and how it ended) and
  `capability_outcomes` (which model did it, and how well).

One trap when writing a step: annotate its `config` argument as
`RunnableConfig`, never `RunnableConfig | None`. LangGraph does not recognise the
second form and passes `None`.

## Settings

| Setting                                     | Default | Effect                                       |
| ------------------------------------------- | ------- | -------------------------------------------- |
| `pipeline_use_graph_def`                    | `true`  | Load graphs from the database                |
| `template_runner_use_postgres_checkpointer` | `true`  | Save progress in Postgres                    |
| `template_runner_progress_streaming`        | `true`  | Post progress to Discord (never to Telegram) |
| `atom_runs_capture_enabled`                 | `true`  | Record each step in `atom_runs`              |

## Failure modes

- **A step raises:** the run stops there. The summary has `ok=False`, and the
  step's record holds the error.
- **A step stops the run on purpose:** an approval gate waiting for you, or QA
  rejecting a draft. The step's record has `ok=True`.
- **Postgres can't be reached for saving progress:** a WARNING, and progress is
  kept in memory for that run, so it can't be resumed later. If Postgres answers
  but its progress tables can't be set up, the run fails instead.
- **A resume fails before passing the gate:** `poindexter pipeline resume` takes
  back the approval, so the task is waiting for you again. If a later step fails,
  resume continues from the saved progress.

## See also

- [Content router](./content_router_service.md): the main caller.
- [Multi-agent pipeline](../multi-agent-pipeline.md): the graphs and their steps.
- `services/pipeline_architect.py` builds a graph from its stored definition.
- `services/atom_registry.py` lists every available step.
