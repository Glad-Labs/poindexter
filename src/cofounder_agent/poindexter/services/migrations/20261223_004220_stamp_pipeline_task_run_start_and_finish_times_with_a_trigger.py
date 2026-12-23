"""Migration 20261223_004220_stamp_pipeline_task_run_start_and_finish_times_with_a_trigger: stamp pipeline task run start and finish times with a trigger

``pipeline_tasks.started_at`` and ``completed_at`` are what the operator
console turns into a run's elapsed and wall time (the active-runs board, the
recent-runs board, the task trace). Since the Prefect cutover (2026-05-16)
nothing has written ``started_at``: the in-process executor that stamped it
was deleted, and the flow's claim statement sets only ``status``. On
2026-12-22 it was NULL on all 57 tasks of the previous 60 days, so every
duration in the console read "—". ``completed_at`` was set only on failures
and rejections: the ``content_tasks`` view's redirect trigger stamps it for a
fixed list of statuses, and only for writes that go through the view, which
the flow's own final writes do not.

About fifteen statements move a task's status (the claim, the flow's final
writes, the stale sweep, gate approve and reject, publish, the manual status
routes). A stamp added to each is a stamp the sixteenth will forget, which is
how these columns went dark in the first place. So the rule lives once, in the
database, on the column every one of those statements writes:

* **A claim starts a run.** ``pending`` or ``rejected_retry`` -> ``in_progress``
  sets ``started_at`` and clears ``completed_at``. A retry is a new run.
* **Resuming is not starting.** ``awaiting_gate`` -> ``in_progress`` (an
  approved gate) leaves ``started_at`` alone; the wait is part of the run.
* **The first status that is not a running one finishes it.** Leaving
  ``in_progress`` / ``awaiting_gate`` for anything except a return to the
  queue sets ``completed_at``.
* **A finish time does not move.** Later steps (approved, published,
  archived) keep it, even where a statement sets ``completed_at`` itself, as
  the view's redirect trigger does on ``published``: the run ended when it
  reached review, not when the post went live.

Existing rows are not backfilled. Their start times were never recorded, and
an estimate would show a made-up duration next to real ones.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

_FUNCTION_SQL = """
CREATE OR REPLACE FUNCTION public.pipeline_tasks_stamp_run_times() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status = 'in_progress' AND NEW.started_at IS NULL THEN
            NEW.started_at := now();
        END IF;
        RETURN NEW;
    END IF;

    -- A claim: a new run starts.
    IF NEW.status = 'in_progress' AND OLD.status IN ('pending', 'rejected_retry') THEN
        NEW.started_at := now();
        NEW.completed_at := NULL;
        RETURN NEW;
    END IF;

    -- The run stops at the first status that is not a running one. A return
    -- to the queue is not a finish: the next claim starts a new run.
    IF OLD.status IN ('in_progress', 'awaiting_gate')
       AND NEW.status NOT IN ('in_progress', 'awaiting_gate', 'pending', 'rejected_retry') THEN
        NEW.completed_at := now();
        RETURN NEW;
    END IF;

    -- A finished run's finish time does not move while it stays finished.
    IF OLD.completed_at IS NOT NULL
       AND OLD.status NOT IN ('in_progress', 'awaiting_gate', 'pending', 'rejected_retry')
       AND NEW.status NOT IN ('in_progress', 'pending', 'rejected_retry') THEN
        NEW.completed_at := OLD.completed_at;
    END IF;

    RETURN NEW;
END;
$$
"""

_DROP_TRIGGER_SQL = (
    "DROP TRIGGER IF EXISTS pipeline_tasks_stamp_run_times ON public.pipeline_tasks"
)

# UPDATE OF status: fires for every statement that names the column, whatever
# else it sets, and for none that does not (a heartbeat touching only
# last_progress_at costs nothing).
_CREATE_TRIGGER_SQL = """
CREATE TRIGGER pipeline_tasks_stamp_run_times
    BEFORE INSERT OR UPDATE OF status ON public.pipeline_tasks
    FOR EACH ROW EXECUTE FUNCTION public.pipeline_tasks_stamp_run_times()
"""


async def up(pool) -> None:
    """Create the function and (re)create the trigger. Safe to re-run."""
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute(_FUNCTION_SQL)
            await conn.execute(_DROP_TRIGGER_SQL)
            await conn.execute(_CREATE_TRIGGER_SQL)
    logger.info(
        "Migration stamp_pipeline_task_run_start_and_finish_times_with_a_trigger: "
        "applied (pipeline_tasks_stamp_run_times trigger in place)"
    )


async def down(pool) -> None:
    """Remove the trigger and its function. Stamped values stay."""
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute(_DROP_TRIGGER_SQL)
            await conn.execute(
                "DROP FUNCTION IF EXISTS public.pipeline_tasks_stamp_run_times()"
            )
