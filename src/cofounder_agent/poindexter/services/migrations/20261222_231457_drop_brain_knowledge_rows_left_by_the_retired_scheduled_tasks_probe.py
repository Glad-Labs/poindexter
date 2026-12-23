"""Migration 20261222_231457_drop_brain_knowledge_rows_left_by_the_retired_scheduled_tasks_probe: drop brain_knowledge rows left by the retired scheduled_tasks probe

``brain/health_probes.py::probe_scheduled_tasks`` was retired on 2026-08-09
(its job moved to the ``PoindexterSystemdTimerStale`` Prometheus rule; see
``20260809_020020_drop_settings_orphaned_by_the_retired_gate_and_scheduled_tasks_probes``).
That migration removed the probe's settings but not the probe's last verdict,
which stayed in ``brain_knowledge`` as ``probe.scheduled_tasks`` /
``health_status``.

``poindexter doctor`` reads every such row, so for four and a half months it
listed ``scheduled_tasks`` under OK, with the detail "recovery agent
URL/token unset", from a row no running code had written since the day the
probe was deleted. The doctor now marks any result older than
``doctor_check_max_age_hours`` stale; this removes the one row known to be
orphaned so a clean install and this one read the same.

The entity is named explicitly (no LIKE pattern) so this can never widen to a
probe that is still live.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

RETIRED_PROBE_ENTITY = "probe.scheduled_tasks"


async def up(pool) -> None:
    """Delete the retired probe's rows. Safe to re-run: a second pass deletes nothing."""
    async with pool.acquire() as conn:
        deleted = await conn.fetch(
            "DELETE FROM brain_knowledge WHERE entity = $1 RETURNING attribute",
            RETIRED_PROBE_ENTITY,
        )
    logger.info(
        "Migration drop_brain_knowledge_rows_left_by_the_retired_scheduled_tasks_probe: "
        "applied (%d row(s) deleted: %s)",
        len(deleted),
        ", ".join(sorted(r["attribute"] for r in deleted)) or "none present",
    )


async def down(pool) -> None:
    """One-way. The rows were the last output of a probe that no longer
    exists; nothing reads them and nothing could write them again."""
    return
