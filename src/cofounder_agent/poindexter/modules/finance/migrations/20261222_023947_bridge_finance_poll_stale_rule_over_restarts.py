"""Stop ``FinanceMercuryPollStale`` re-paging after every worker restart.

FinanceModule migration (2026-12-22, glad-labs-stack#4713).

The rule seeded by ``20260603_000000_seed_finance_poll_observability`` read
the success gauge with two instant selectors::

    absent(<gauge>) or (time() - <gauge> > {threshold})

The gauge comes from the worker's own exporter, so every worker restart blanks
it for a scrape or two. During that hole the staleness arm stops matching and
the ``absent()`` arm starts, and the two arms carry different label sets (the
gauge's ``instance`` / ``job`` / ``source`` against ``absent()``'s empty set).
Prometheus treats them as two alerts: the firing one resolves, and when the
gauge returns a fresh one serves ``for: 15m`` and fires again. While Mercury
auth was lost on 2026-12-21 that produced 6 resolve / re-fire pairs and 10
pages in 24 hours for one unchanged condition, each pair on a worker restart
(7 scrape holes in the gauge that day).

The bridged expression reads the gauge through a 1 h range and collapses both
arms to the empty label set, so there is one alert and a scrape hole does not
touch it::

    absent_over_time(<gauge>[1h])
      or (time() - max(last_over_time(<gauge>[1h])) > {threshold})

Replayed over the same 26 h of stored samples, the old expression returns two
series with 13 gaps between them and the new one returns one series with none.

The cost is that a gauge that disappears for good (worker down, or the
exporter clearing it) is noticed by this rule up to 1 h later than before.
The staleness threshold is 3 h and a down worker has its own alerts, so the
rule's job, "no successful poll for hours", is unaffected. This is the
restart-gap policy written at the top of ``DEFAULT_RULES`` in
``services/prometheus_rule_builder.py``, applied to a rule that lives in the
operator overlay and was missed by that audit.

Only a row that still holds the seeded expression is rewritten, so an
operator-edited rule is left alone. ``down()`` restores the seeded expression
under the same condition.
"""

from __future__ import annotations

import json
import logging

logger = logging.getLogger(__name__)

RULE_KEY = "prometheus.rule.FinanceMercuryPollStale"

_GAUGE = "poindexter_finance_last_poll_success_timestamp_seconds"
_THRESHOLD = "{threshold.finance_poll_stale_seconds}"

SEEDED_EXPR = f"absent({_GAUGE}) or (time() - {_GAUGE} > {_THRESHOLD})"

BRIDGED_EXPR = (
    f"absent_over_time({_GAUGE}[1h]) "
    f"or (time() - max(last_over_time({_GAUGE}[1h])) > {_THRESHOLD})"
)


def rewrite_rule(raw: str | None, *, from_expr: str, to_expr: str) -> str | None:
    """Return the rule JSON with its ``expr`` swapped, or ``None`` to leave it.

    ``None`` comes back when the row is missing, is not a JSON object, or
    carries an expression other than ``from_expr`` (an operator edit).
    """
    if not raw:
        return None
    try:
        rule = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(rule, dict) or rule.get("expr") != from_expr:
        return None
    rule["expr"] = to_expr
    return json.dumps(rule)


async def _swap(pool, *, from_expr: str, to_expr: str, label: str) -> None:
    async with pool.acquire() as conn:
        raw = await conn.fetchval("SELECT value FROM app_settings WHERE key = $1", RULE_KEY)
        new_value = rewrite_rule(raw, from_expr=from_expr, to_expr=to_expr)
        if new_value is None:
            logger.info(
                "FinanceModule: %s left as is (%s): row missing or expression edited",
                RULE_KEY,
                label,
            )
            return
        await conn.execute(
            "UPDATE app_settings SET value = $2, updated_at = NOW() WHERE key = $1",
            RULE_KEY,
            new_value,
        )
        logger.info("FinanceModule: %s expression %s", RULE_KEY, label)


async def up(pool) -> None:
    await _swap(pool, from_expr=SEEDED_EXPR, to_expr=BRIDGED_EXPR, label="bridged over restarts")


async def down(pool) -> None:
    await _swap(pool, from_expr=BRIDGED_EXPR, to_expr=SEEDED_EXPR, label="restored to the seed")
