"""``qa_gates.enabled = false`` must stop a rail, whichever atom runs it.

``MultiModelQA.review()`` read the column; the atoms that replaced it (#355)
did not, so for months ``poindexter qa-gates disable <name>`` reported success
and the rail kept running, and kept vetoing when the gate was also required.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from poindexter.modules.content.atoms import _qa_rail_common as common
from poindexter.modules.content.atoms._qa_rail_common import obeys_gate_switch
from poindexter.services import qa_gates_db
from poindexter.services.atom_registry import discover, get_atom_callable, list_atoms
from poindexter.services.qa_gates_db import QAGateSpec
from poindexter.services.qa_gates_db_writer import _REVIEWER_TO_GATE

# Gate rows whose rail no atom runs (retired 2026-09-10, rows disabled).
_NO_ATOM = {"url_verifier", "guardrails_brand", "guardrails_competitor"}


def _atoms_by_gate() -> dict[str, list[str]]:
    discover()
    out: dict[str, list[str]] = {}
    for meta in list_atoms():
        for gate in getattr(get_atom_callable(meta.name), "gate_switches", ()):
            out.setdefault(gate, []).append(meta.name)
    return out


def _specs(**enabled: bool) -> list[QAGateSpec]:
    return [
        QAGateSpec(
            name=name, stage_name="qa", execution_order=1, reviewer=name,
            required_to_pass=True, enabled=on,
        )
        for name, on in enabled.items()
    ]


@pytest.fixture
def gates(monkeypatch):
    rows: list[QAGateSpec] = []

    async def fake_chain(pool, *, stage_name="qa", only_enabled=True):
        assert only_enabled is False
        return list(rows)

    monkeypatch.setattr(qa_gates_db, "load_qa_gate_chain", fake_chain)
    return rows


class _Untouchable:
    """A SiteConfig that fails the test if the rail body gets as far as using it."""

    def __getattr__(self, name):
        raise AssertionError(f"a disabled rail read site_config.{name}")


def test_every_gate_with_a_rail_is_wired_to_its_switch():
    missing = set(_REVIEWER_TO_GATE.values()) - _NO_ATOM - set(_atoms_by_gate())
    assert not missing, f"no atom obeys the enabled switch for: {sorted(missing)}"


def test_atoms_only_name_gates_that_exist():
    assert not set(_atoms_by_gate()) - set(_REVIEWER_TO_GATE.values())


@pytest.mark.asyncio
async def test_no_rail_runs_when_its_gates_are_disabled(gates):
    names = sorted({a for atoms in _atoms_by_gate().values() for a in atoms if a.startswith("qa.")})
    assert len(names) == 17
    gates.extend(_specs(**dict.fromkeys(_REVIEWER_TO_GATE.values(), False)))
    state = {
        "content": "A draft.",
        "title": "T",
        "topic": "T",
        "database_service": SimpleNamespace(pool=object()),
        "site_config": _Untouchable(),
    }
    for name in names:
        assert await get_atom_callable(name)(dict(state)) == {}, name


def _review(reviewer: str) -> dict:
    return {"reviewer": reviewer, "approved": True, "score": 90.0}


@pytest.mark.asyncio
async def test_one_of_several_gates_off_drops_only_its_review(gates):
    @obeys_gate_switch("deepeval_g_eval", "deepeval_faithfulness")
    async def run(state):
        return {"qa_rail_reviews": [_review("deepeval_g_eval"), _review("deepeval_faithfulness")]}

    gates.extend(_specs(deepeval_g_eval=False, deepeval_faithfulness=True))
    out = await run({})
    assert [r["reviewer"] for r in out["qa_rail_reviews"]] == ["deepeval_faithfulness"]


@pytest.mark.asyncio
async def test_an_atom_with_another_job_still_does_it(gates):
    @obeys_gate_switch("citation_grounding", skip_run=False)
    async def run(state):
        return {"content": "linked", "qa_rail_reviews": [_review("citation_grounding")]}

    gates.extend(_specs(citation_grounding=False))
    assert await run({}) == {"content": "linked"}


@pytest.mark.asyncio
@pytest.mark.parametrize("rows", [[], _specs(llm_critic=True)], ids=["no rows", "enabled"])
async def test_an_enabled_or_unknown_gate_runs(gates, rows):
    @obeys_gate_switch("llm_critic")
    async def run(state):
        return {"qa_rail_reviews": [_review("ollama_critic")]}

    gates.extend(rows)
    assert (await run({}))["qa_rail_reviews"]


@pytest.mark.asyncio
async def test_an_unreadable_table_switches_nothing_off(monkeypatch):
    async def boom(*_a, **_k):
        raise RuntimeError("db away")

    monkeypatch.setattr(qa_gates_db, "load_qa_gate_chain", boom)
    assert await common._gates_switched_off({}, ("llm_critic",)) == set()
