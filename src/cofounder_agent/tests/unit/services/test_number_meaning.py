"""Does a number in a published line still measure what the source says? (services/number_meaning.py)

The replies are the production judge's own, from the 80 stored Short titles.
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, patch

import pytest

from poindexter.services import number_meaning as nm

_MEXICO = "Mexico AI Server Exports Hit Record $600 Billion Mark"
_MEXICO_SOURCE = "Mexico's exports to the US topped $600 billion this year, a reported record."


def _entry(number, line_measures, source_measures, same=False, **over):
    return {
        "number": number, "is_name": False, "source_quote": "q", "source_measures": source_measures,
        "line_measures": line_measures, "same": same, **over,
    }


def _reply(*entries):
    return json.dumps({"numbers": list(entries)})


_WRONG = _entry("600", "Mexico's AI server exports in dollars", "Mexico's total exports to the US in dollars.")


def test_a_number_moved_to_something_else_is_found():
    assert nm.mismatches(_reply(_WRONG), _MEXICO) == [{
        "number": "600", "line_says": "Mexico's AI server exports in dollars",
        "source_says": "Mexico's total exports to the US in dollars.",
    }]


@pytest.mark.parametrize("line, raw", [
    ("DeepSeek's Apache 2.0 framework", _reply(_entry("2023", "a", "b"))),  # not in the line
    ("Intel Core i5 4670K breaks a record", _reply(_entry("4670K", "a chip", "an old chip", is_name=True))),
    ("12 reactors", _reply(_entry("12", "Reactors planned", "reactors planned"))),  # the same thing twice
    ("12 reactors", _reply(_entry("12", "reactors", ""))),  # nothing to set it right with
    ("12 reactors", _reply(_entry("12", "a", "b", same=True))),
    ("12 reactors", '{"numbers": [{"number": "12", "same": fal'),  # cut short
    ("12 reactors", "I cannot help with that."),
    ("12 reactors", '{"numbers": "none"}'),
    ("12 reactors", '{"numbers": ["12"]}'),
])
def test_an_answer_that_settles_nothing_is_not_a_finding(line, raw):
    assert nm.mismatches(raw, line) == []


def test_thousands_separators_do_not_hide_a_number():
    raw = _reply(_entry("155472", "tokens per second", "parameters"))
    assert nm.mismatches(raw, "Casio chatbot: 155,472 tokens per second")


async def _ask(dispatch, line=_MEXICO, source=_MEXICO_SOURCE, model="ollama/judge", **kw):
    with patch("poindexter.services.llm_providers.dispatcher.dispatch_complete", dispatch):
        return await nm.misused_number(line, source=source, pool=object(), model=model, phase="p", **kw)


@pytest.mark.asyncio
async def test_the_reason_tells_the_writer_what_the_number_is():
    dispatch = AsyncMock(return_value=type("C", (), {"text": _reply(_WRONG)})())
    reason = await _ask(dispatch, task_id="t1")
    assert reason == (
        "600 in the source is: Mexico's total exports to the US in dollars. "
        "The line uses it as: Mexico's AI server exports in dollars"
    )
    call = dispatch.await_args
    prompt = call.args[1][0]["content"]
    assert f"LINE: {_MEXICO}" in prompt and _MEXICO_SOURCE in prompt
    assert '{"numbers": [{"number"' in prompt  # the braces survived formatting
    assert call.args[2] == "ollama/judge" and call.kwargs["task_id"] == "t1"
    assert call.kwargs["response_format"] == {"type": "json_object"}


@pytest.mark.asyncio
@pytest.mark.parametrize("over", [{"line": "Why software beats silicon"}, {"model": ""}, {"source": "  "}])
async def test_no_call_when_there_is_nothing_to_check(over):
    dispatch = AsyncMock()
    assert await _ask(dispatch, **over) == ""
    dispatch.assert_not_awaited()


@pytest.mark.asyncio
async def test_no_verdict_is_not_a_verdict_against_the_line():
    assert await _ask(AsyncMock(side_effect=TimeoutError("slow"))) == ""


@pytest.mark.asyncio
async def test_the_source_is_cut_to_its_limit():
    dispatch = AsyncMock(return_value=type("C", (), {"text": "{}"})())
    await _ask(dispatch, source="x" * 5000, max_source_chars=1000)
    assert dispatch.await_args.args[1][0]["content"].count("x" * 1000) == 1
    assert "x" * 1001 not in dispatch.await_args.args[1][0]["content"]
