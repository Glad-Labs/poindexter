"""The shared call-check-correct loop: what the corrective call is shown, and when it stops."""

from __future__ import annotations

import pytest

from poindexter.services import checked_llm_line as cll


async def _run(monkeypatch, replies, **kwargs):
    left = iter(replies)
    calls = []

    async def _dispatch(_pool, messages, _model, **_kw):
        calls.append(messages)
        return type("C", (), {"text": next(left)})()

    monkeypatch.setattr("poindexter.services.llm_providers.dispatcher.dispatch_complete", _dispatch)
    result = await cll.generate_checked_line(
        pool=None, model="m", prompt="write", check=lambda raw: ("ok", "") if raw == "good" else ("", "bad line"),
        fix_prompt=lambda reason: f"FIX: {reason}", phase="t", temperature=0.1, max_tokens=10, timeout_s=5.0,
        **kwargs,
    )
    return result, calls


@pytest.mark.asyncio
async def test_the_correction_is_shown_the_whole_rejected_reply(monkeypatch):
    """Cut at 400 characters, a form's fix prompt said "keep everything else"
    about fields the model could no longer see (2026-12-27)."""
    long_reply = "x" * 2500
    result, calls = await _run(monkeypatch, [long_reply, "good"])
    assert result == ("ok", "retry")
    assert calls[1][1] == {"role": "assistant", "content": long_reply}
    assert calls[1][2]["content"] == "FIX: bad line"


@pytest.mark.asyncio
@pytest.mark.parametrize(("kwargs", "made", "times"), [({}, 2, "twice"), ({"max_fixes": 2}, 3, "3 times"), ({"max_fixes": 0}, 1, "once")])
async def test_it_stops_after_the_allowed_corrections(monkeypatch, kwargs, made, times):
    result, calls = await _run(monkeypatch, ["a", "b", "c", "d"], **kwargs)
    assert result == ("", f"rejected {times} (bad line)")
    assert len(calls) == made


@pytest.mark.asyncio
async def test_a_second_look_can_send_a_line_back_with_its_reason(monkeypatch):
    seen = []

    async def _verify(text):
        seen.append(text)
        return "" if len(seen) > 1 else "600 counts something else"

    result, calls = await _run(monkeypatch, ["good", "good"], verify=_verify)
    assert result == ("ok", "retry")
    assert calls[1][2]["content"] == "FIX: 600 counts something else"
    assert seen == ["ok", "ok"]  # it reads the checked text, not the raw reply


@pytest.mark.asyncio
async def test_the_second_look_never_sees_a_line_code_already_refused(monkeypatch):
    async def _verify(_text):
        raise AssertionError("called on a rejected line")

    result, _ = await _run(monkeypatch, ["a", "b"], verify=_verify)
    assert result == ("", "rejected twice (bad line)")


@pytest.mark.asyncio
async def test_a_second_look_that_breaks_passes_the_line(monkeypatch):
    async def _verify(_text):
        raise TimeoutError("slow")

    result, calls = await _run(monkeypatch, ["good"], verify=_verify)
    assert result == ("ok", "") and len(calls) == 1
