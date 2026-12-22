"""``FinanceMercuryPollStale`` must be one alert that a worker restart can't reset.

The seeded rule read the worker's gauge with instant selectors in two arms
whose label sets differ. Each worker restart blanked the gauge, flipped the
match from one arm to the other, and so resolved the alert and re-fired it
15 minutes later: 10 pages in 24 hours for one unchanged condition
(glad-labs-stack#4713). The bridge migration rewrites the expression; these
tests hold the properties that stop the flap and the rule that it only touches
a row still holding the seed.
"""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest

from poindexter.services import prometheus_rule_builder as builder

_MIGRATIONS = Path(__file__).resolve().parents[4] / "poindexter" / "modules" / "finance" / "migrations"


def _load(filename: str):
    path = _MIGRATIONS / filename
    assert path.exists(), f"migration missing at {path}"
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_seed = _load("20260603_000000_seed_finance_poll_observability.py")
_bridge = _load("20261222_023947_bridge_finance_poll_stale_rule_over_restarts.py")

_GAUGE = "poindexter_finance_last_poll_success_timestamp_seconds"


class _Conn:
    def __init__(self, store: dict[str, str]) -> None:
        self.store = store

    async def fetchval(self, _sql: str, key: str):
        return self.store.get(key)

    async def execute(self, _sql: str, key: str, value: str) -> None:
        self.store[key] = value

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_exc) -> None:
        return None


class _Pool:
    def __init__(self, store: dict[str, str]) -> None:
        self.store = store

    def acquire(self) -> _Conn:
        return _Conn(self.store)


@pytest.mark.unit
def test_the_bridge_matches_the_expression_the_seed_wrote():
    # If the seed's expression is ever edited, the bridge would match nothing
    # and a fresh install would keep the flapping rule.
    assert _bridge.SEEDED_EXPR == _seed._FINANCE_POLL_STALE_RULE["expr"]


@pytest.mark.unit
def test_every_read_of_the_gauge_is_a_range_read():
    # An instant selector on a worker gauge goes empty on a restart's failed
    # scrape. Every occurrence of the gauge must be followed by a range.
    reads = re.findall(re.escape(_GAUGE) + r"(\[\w+\])?", _bridge.BRIDGED_EXPR)
    assert len(reads) == 2
    assert all(reads), f"instant read of the gauge in {_bridge.BRIDGED_EXPR!r}"


@pytest.mark.unit
def test_both_arms_carry_the_same_empty_label_set():
    # Two arms with different labels are two alerts to Prometheus, which is
    # what let a restart resolve one and start the other. absent_over_time()
    # of a bare selector and max() without ``by`` both yield no labels.
    left, right = _bridge.BRIDGED_EXPR.split(" or ", 1)
    assert left.startswith(f"absent_over_time({_GAUGE}[")
    assert f"max(last_over_time({_GAUGE}[" in right
    assert " by " not in right and " without " not in right


@pytest.mark.unit
def test_the_threshold_placeholder_still_renders():
    rendered = builder._substitute_thresholds(
        _bridge.BRIDGED_EXPR, {"finance_poll_stale_seconds": "10800"}
    )
    assert rendered.endswith("> 10800)")
    assert "{threshold." not in rendered


@pytest.mark.unit
def test_a_seeded_row_is_rewritten_and_keeps_its_other_fields():
    seeded = json.dumps(_seed._FINANCE_POLL_STALE_RULE)
    out = _bridge.rewrite_rule(
        seeded, from_expr=_bridge.SEEDED_EXPR, to_expr=_bridge.BRIDGED_EXPR
    )
    assert out is not None
    rule = json.loads(out)
    assert rule.pop("expr") == _bridge.BRIDGED_EXPR
    expected = dict(_seed._FINANCE_POLL_STALE_RULE)
    expected.pop("expr")
    assert rule == expected


@pytest.mark.unit
@pytest.mark.parametrize(
    "raw",
    [
        None,
        "",
        "not json",
        json.dumps(["a", "list"]),
        json.dumps({"expr": "vector(1)", "for": "5m"}),
    ],
    ids=["missing", "empty", "malformed", "not-an-object", "operator-edited"],
)
def test_anything_but_the_seed_is_left_alone(raw):
    assert (
        _bridge.rewrite_rule(raw, from_expr=_bridge.SEEDED_EXPR, to_expr=_bridge.BRIDGED_EXPR)
        is None
    )


@pytest.mark.unit
@pytest.mark.asyncio
async def test_up_then_down_round_trips_a_seeded_row():
    seeded = json.dumps(_seed._FINANCE_POLL_STALE_RULE)
    store = {_bridge.RULE_KEY: seeded}
    pool = _Pool(store)

    await _bridge.up(pool)
    assert json.loads(store[_bridge.RULE_KEY])["expr"] == _bridge.BRIDGED_EXPR

    await _bridge.up(pool)  # a second run finds nothing to change
    assert json.loads(store[_bridge.RULE_KEY])["expr"] == _bridge.BRIDGED_EXPR

    await _bridge.down(pool)
    assert json.loads(store[_bridge.RULE_KEY]) == _seed._FINANCE_POLL_STALE_RULE


@pytest.mark.unit
@pytest.mark.asyncio
async def test_up_leaves_an_operator_edited_row_untouched():
    edited = json.dumps({**_seed._FINANCE_POLL_STALE_RULE, "expr": "vector(1)"})
    store = {_bridge.RULE_KEY: edited}
    await _bridge.up(_Pool(store))
    assert store[_bridge.RULE_KEY] == edited
