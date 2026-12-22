import pytest

from poindexter.modules.content.atoms import seo_optimize_metadata as atom


@pytest.mark.asyncio
async def test_optimizes_toward_target_query(monkeypatch):
    async def fake_llm(state, key, **kw):
        assert kw["target_query"] == "best gpu 2026"   # query threaded into the prompt
        return '{"title": "Best GPU 2026: Tested", "description": "We benchmarked every card."}'
    monkeypatch.setattr(atom.sc, "run_seo_llm", fake_llm)
    state = {"content": "body", "title": "Old", "topic": "Old", "target_query": "best gpu 2026",
             "seo_title": "Old SEO", "seo_description": "old", "site_config": object()}
    out = await atom.run(state)
    assert out["seo_title"].startswith("Best GPU 2026")
    assert len(out["seo_description"]) <= 160
    assert out["stages"]["seo_metadata_optimized"] is True

@pytest.mark.asyncio
async def test_query_empty_falls_back_to_topic(monkeypatch):
    seen = {}
    async def fake_llm(state, key, **kw):
        seen["primary_keyword"] = kw["target_query"] or kw["primary_keyword"]
        return '{"title": "T", "description": "D"}'
    monkeypatch.setattr(atom.sc, "run_seo_llm", fake_llm)
    state = {"content": "b", "title": "Old", "topic": "GPU guide", "target_query": "",
             "tags": ["gpu"], "site_config": object()}
    await atom.run(state)
    assert seen["primary_keyword"] in ("gpu", "GPU guide")   # falls back, never empties

@pytest.mark.asyncio
async def test_llm_failure_preserves_existing_meta(monkeypatch):
    async def boom(*a, **k): raise RuntimeError("ollama down")
    monkeypatch.setattr(atom.sc, "run_seo_llm", boom)
    state = {"content": "b", "title": "Old", "topic": "Old", "target_query": "q",
             "seo_title": "KEEP ME", "seo_description": "KEEP DESC", "site_config": object()}
    out = await atom.run(state)
    # meta_only safety: a failed optimization must NOT blank the live post's meta
    assert out["seo_title"] == "KEEP ME"
    assert out["seo_description"] == "KEEP DESC"


# --------------------------------------------------------------------------
# A description is whole sentences or it is not replaced
# --------------------------------------------------------------------------

# 213 characters, one sentence: the shape the model returns about half the time.
_OVERLONG = (
    "Move beyond basic tutorials with nine FastAPI best practices derived from a "
    "live production system and learn how to manage resource pools while avoiding "
    "the async and sync trap that slows most services down"
)
_LIVE = "Nine FastAPI best practices with code, from a production backend."


def _state(**extra):
    return {"content": "body", "title": "Old", "topic": "Old",
            "target_query": "fastapi best practices", "seo_title": "Old SEO",
            "seo_description": _LIVE, "site_config": object(), **extra}


def _llm(monkeypatch, *answers):
    """Stub run_seo_llm with successive answers; returns the list of calls made."""
    calls = []
    queue = list(answers)

    async def fake(state, key, **kw):
        calls.append(kw)
        answer = queue.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(atom.sc, "run_seo_llm", fake)
    return calls


def _json(desc):
    import json

    return json.dumps({"title": "FastAPI Best Practices: 9 Patterns", "description": desc})


@pytest.mark.asyncio
async def test_overlong_description_gets_one_retry_and_the_retry_is_used(monkeypatch):
    fixed = "Nine FastAPI best practices from a live backend. Pools, typed dependencies, tests."
    calls = _llm(monkeypatch, _json(_OVERLONG), _json(fixed))
    out = await atom.run(_state())
    assert out["seo_description"] == fixed
    assert len(calls) == 2
    assert "too long" in calls[1]["prompt_suffix"]
    assert str(len(_OVERLONG)) in calls[1]["prompt_suffix"]


@pytest.mark.asyncio
async def test_description_that_never_fits_leaves_the_live_one(monkeypatch):
    # The fault this guards: 14 of 29 refreshed posts carried a description
    # cut at a word ("... Learn why these gains don't"). A refresh must not
    # leave a published post worse than it found it.
    _llm(monkeypatch, _json(_OVERLONG), _json(_OVERLONG))
    out = await atom.run(_state())
    assert out["seo_description"] == _LIVE
    assert out["seo_title"].startswith("FastAPI Best Practices")  # the title still lands


@pytest.mark.asyncio
async def test_failed_retry_leaves_the_live_description(monkeypatch):
    _llm(monkeypatch, _json(_OVERLONG), RuntimeError("ollama down"))
    out = await atom.run(_state())
    assert out["seo_description"] == _LIVE


@pytest.mark.asyncio
async def test_long_answer_with_complete_leading_sentences_is_trimmed_not_retried(monkeypatch):
    two = "Nine FastAPI practices from a live backend. Pools and typed dependencies, with code."
    calls = _llm(monkeypatch, _json(two + " " + _OVERLONG))
    out = await atom.run(_state())
    assert out["seo_description"] == two
    assert len(calls) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("answers", [(_json(_OVERLONG), _json(_OVERLONG)), (_json(_OVERLONG),)])
async def test_no_path_returns_a_fragment(monkeypatch, answers):
    import re

    queue = list(answers) + [RuntimeError("no more answers")] * 2
    _llm(monkeypatch, *queue)
    out = await atom.run(_state())
    assert re.search(r"[.!?][\"')\]]?$", out["seo_description"]), out["seo_description"]


def test_no_atom_cuts_a_description_at_a_word():
    # Third time for this fault: the generation path was fixed 2026-10-28
    # (132 of 227 descriptions ended mid-sentence), and two atoms kept calling
    # clamp_words. Derived from the tree, so a new atom is covered on arrival.
    from pathlib import Path

    atoms = Path(atom.__file__).parent
    files = [p for p in atoms.glob("*.py") if p.name != "_seo_common.py"]
    assert len(files) > 50, "atoms directory not found where expected"
    offenders = [p.name for p in files if "clamp_words(" in p.read_text(encoding="utf-8")]
    assert offenders == [], f"use sc.fit_sentences for prose, not clamp_words: {offenders}"
