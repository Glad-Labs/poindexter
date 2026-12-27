# QA Gates DB

**File:** `src/cofounder_agent/poindexter/services/qa_gates_db.py` (reads), `qa_gates_db_writer.py` (run counters)
**Tested by:** `tests/unit/services/test_qa_gates.py`, `tests/unit/services/atoms/test_gate_switch.py`
**Last reviewed:** 2026-12-26

## What it does

The `qa_gates` table holds one row per QA check. Two columns decide what a
check may do to a draft:

| Column             | Meaning                                                                      |
| ------------------ | ---------------------------------------------------------------------------- |
| `enabled`          | Whether the check runs at all                                                |
| `required_to_pass` | Whether its failure rejects the draft (`true`) or is only reported (`false`) |

Each QA check is its own step (a `qa.*` atom) on the `canonical_blog` graph.
Every atom reads this table when it runs, so a change applies to the next
draft with no restart.

- **`enabled`** is honoured by `@obeys_gate_switch(...)` in
  `modules/content/atoms/_qa_rail_common.py`. When every gate an atom reports
  under is off, the atom does not run. When only some are (DeepEval has three),
  the others still run. Until 2026-12-26 nothing on this path read the column:
  a disabled check kept running, and kept vetoing if it was also required.
- **`required_to_pass`** is read by `resolve_gate_states()` and applied by
  `MultiModelQA._mark_advisory_if_configured`. `qa.aggregate` also rejects a
  draft when a gate that is both required and enabled produced no review.

Settings can also switch a check off (`ragas_enabled`, `deepeval_enabled`, …).
A gate that is enabled while its setting is off does nothing, and making it
required would reject every draft, so the CLI refuses that change and
`qa-gates list` warns about it. The map is `RAIL_MASTER_SWITCHES`.

## Public API

- `await load_qa_gate_chain(pool, *, stage_name="qa", only_enabled=True) -> list[QAGateSpec]`,
  ordered by `execution_order`, then `name`.
- `QAGateSpec`: one row (`name`, `stage_name`, `execution_order`, `reviewer`,
  `required_to_pass`, `enabled`, `config`).
- `qa_gates_db_writer.record_chain_run(pool, reviews)`: called by
  `qa.aggregate`. Bumps `total_runs`, `total_rejections`, `last_run_at` and
  `last_run_status`.
- `qa_gates_db_writer.reviewer_to_gate(reviewer)`: maps the name a check
  reports under to its gate row. A new check needs an entry here, or its
  counters stay at zero.

`execution_order` only affects how rows are listed. The graph decides the order
the checks run in. `config.applies_to_styles` is not read by anything today.

## Commands

```bash
poindexter qa-gates list
```

| Command                                  | Effect                          |
| ---------------------------------------- | ------------------------------- |
| `poindexter qa-gates show <name>`        | The full row, with its counters |
| `poindexter qa-gates enable <name>`      | Run the check                   |
| `poindexter qa-gates disable <name>`     | Skip the check                  |
| `poindexter qa-gates require <name>`     | Its failure rejects the draft   |
| `poindexter qa-gates advisory <name>`    | Its failure is only reported    |
| `poindexter qa-gates reorder <name> <n>` | Move it in the list             |

The CLI writes through `services/declarative_config_service.py`.

## Failure modes

- **No pool** (unit tests): returns `[]`, and checks run with their defaults.
- **Table missing** (not migrated yet): returns `[]`, logged at DEBUG.
- **The query fails on a live database:** returns `[]` with a WARNING. The atom
  then raises `GateStatesUnavailable` and the run stops, because without the
  table every advisory check would act as a hard veto.
- **`config` is not a JSON object:** treated as `{}`, with a WARNING naming the
  gate.
- **Counter update fails:** a `qa_gates_counter_update_failed` finding. The
  draft is not affected, but the QA Rails board under-reports that run.

## Adding a check

1. Write the atom, and wrap its `run` with `@obeys_gate_switch("<gate>")`.
2. Add its reviewer name to `_REVIEWER_TO_GATE`.
3. Seed a `qa_gates` row in a migration, with `required_to_pass=false`.
4. Put the atom on the graph (`services/canonical_blog_spec.py`) and reseed it.

Before making it required, read
[Anti-hallucination layers](../anti-hallucination.md): a check that says nothing
on some drafts rejects all of them once it is required.

## See also

- [Multi-model QA](./multi_model_qa.md): the checks the atoms call.
- [Anti-hallucination layers](../anti-hallucination.md): what each check does.
