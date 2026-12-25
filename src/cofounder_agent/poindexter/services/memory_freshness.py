"""When has a pgvector writer gone quiet?

One rule for the two readers: ``CheckMemoryStalenessJob`` (the alert) and
``GET /api/memory/stats`` (the red rows on ``/memory``).

A writer's newest row says when its source last CHANGED, not when its tap last
ran: the runner skips a document whose text is unchanged. Until 2026-12-24 row
age was the only signal, so a day with no GitHub issue activity raised
"writer `github` hasn't been embedded" about ten times. So each auto-embed pass
names the writers whose documents it read (``RunSummary.writers_seen``, stored
on its ``auto_embed_succeeded`` audit row), and that counts as a sign of life.

A writer no tap feeds (``collapse_handler``, which writes when a retention run
has something to collapse) has no such sign and needs its own
``memory_stale_threshold_seconds_<writer>``.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, NamedTuple

from poindexter.utils.exception_format import describe_exception

logger = logging.getLogger(__name__)


class WriterRun(NamedTuple):
    last_seen: datetime
    interval_s: int


async def load_writer_runs(db: Any) -> dict[str, WriterRun]:
    """The last auto-embed pass that read each writer's documents.

    Unreadable history gives ``{}``: callers fall back to row age, which errs
    towards calling a writer stale.
    """
    try:
        rows = await db.fetch(
            """
            SELECT w.key AS writer, max(a.timestamp) AS last_seen,
                   (array_agg(w.value::int ORDER BY a.timestamp DESC))[1] AS interval_s
              FROM audit_log a
             CROSS JOIN LATERAL jsonb_each_text(a.details->'writers') w
             WHERE a.event_type = 'auto_embed_succeeded'
               AND a.timestamp > now() - interval '30 days'
               AND jsonb_typeof(a.details->'writers') = 'object'
             GROUP BY w.key
            """
        )
        return {r["writer"]: WriterRun(r["last_seen"], r["interval_s"]) for r in rows}
    except Exception as exc:  # noqa: BLE001 — the row-age check still runs
        logger.warning(
            "[MEMORY_FRESHNESS] could not read auto-embed history (%s); using row age only",
            describe_exception(exc),
        )
        return {}


def last_sign_of_life(newest: datetime, run: WriterRun | None) -> datetime:
    """The later of the newest row and the last pass that read the writer."""
    return max(newest, run.last_seen) if run else newest


def stale_after_seconds(explicit: int | None, default: int, run: WriterRun | None) -> int:
    """How long a writer may be quiet.

    The writer's own setting wins. Otherwise the default, but never less than
    two of its tap's intervals: a tap that runs every six hours is always about
    to look late against a six-hour limit.
    """
    if explicit is not None:
        return explicit
    return max(default, 2 * run.interval_s) if run else default
