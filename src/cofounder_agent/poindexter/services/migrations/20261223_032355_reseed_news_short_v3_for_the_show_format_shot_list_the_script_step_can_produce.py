"""Reseed ``news_short`` v3: the script step can produce the Short's shot list.

``news_short.write_script`` now declares ``short_shot_list`` as an optional
output and ``niche_slug`` as an input. In a show format
(``services/news_short_format.py``, opt-in through ``news_shorts_format`` or the
story's own ``format``) the script is the six lines of a filled-in form, and
the shot list of cards is built from the same form by code, so it leaves this
node together with the script. The director and review stages that follow
leave such a list alone. With no format set the node writes the script as
before and produces no shot list.

The graph's nodes and edges are unchanged, but an atom's contract is part of
the graph signature, so the stored v2 row would fail the load-time drift gate
(``pipeline_architect.assert_graph_def_current``) without this reseed. Declares
the signature the row is brought to, per the ``20260922_021635`` convention
(``test_graph_def_reseed_gate``); printed with
``REGEN_GRAPH_DEF_FP=1 pytest …::test__print_graph_signatures -s``.
"""

from __future__ import annotations

import logging

from poindexter.services.graph_def_reseed import apply_reseeds

logger = logging.getLogger(__name__)

# (slug, new_version, spec module, spec attr, graph signature the reseed brings the row to)
_RESEEDS = (
    (
        "news_short",
        3,
        "poindexter.services.news_short_spec",
        "NEWS_SHORT_GRAPH_DEF",
        "04030d85c0cf",
    ),
)


async def up(pool) -> None:
    """Re-seed ``news_short`` for the script step's new contract."""
    written = await apply_reseeds(pool, _RESEEDS, log_prefix="reseed_news_short_v3_show_format")
    logger.info("reseed_news_short_v3_show_format up: %d row(s) written", written)


async def down(pool) -> None:
    """One-way forward reseed — explicit no-op.

    Reverting would re-open the load-time drift failure; the contract lives in
    code, not in this row.
    """
    logger.info("reseed_news_short_v3_show_format down: no-op (one-way reseed)")
