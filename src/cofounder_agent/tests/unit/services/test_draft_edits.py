"""services/draft_edits.py: an edit lands only when code can prove it is small."""

from __future__ import annotations

import pytest

from poindexter.services.draft_edits import apply_edits

_DRAFT = (
    "# Running models at home\n\n"
    "Over 30 days, one local model, gemma-4-31B, handled 27,130 calls. The bill was $0.00.\n\n"
    "[IMAGE: a desk with two graphics cards]\n\n"
    "It's a team of six using [the vLLM docs](https://docs.vllm.ai/) on Intel hosts, "
    "and every draft is reviewed before it ships, with a log line for each.\n"
)


def _one(find: str, replace: str):
    return apply_edits(_DRAFT, [{"find": find, "replace": replace}])


def test_a_qualifier_is_applied_and_nothing_else_moves():
    out = _one("The bill was $0.00.", "The cloud API bill was $0.00, not counting electricity.")
    assert out.text == _DRAFT.replace(
        "The bill was $0.00.", "The cloud API bill was $0.00, not counting electricity.",
    )
    assert out.skipped == []


@pytest.mark.parametrize(("find", "replace", "reason"), [
    # The first live run of this module: a measured count moved to another model.
    ("one local model, gemma-4-31B, handled", "our driver Qwen2.5-32B handled", "states a new fact"),
    ("a team of six", "a team of eight", "states a new fact"),
    ("handled 27,130 calls", "handled 30,000 calls", "states a new fact"),
    ("on Intel hosts", "on Nvidia hosts", "swaps a name"),
    ("[the vLLM docs](https://docs.vllm.ai/)", "the vLLM docs", "marker or a link"),
    ("[IMAGE: a desk with two graphics cards]", "", "marker or a link"),
    ("reviewed before it ships", "reviewed by a person.", "breaks the sentence"),
    ("Running models at home", "The homelab server", "changes a heading"),
    ("a sentence nobody wrote", "x", "not in the draft"),
    ("a", "b", "occurs"),
])
def test_an_edit_that_is_not_a_clarification_is_refused(find, replace, reason):
    out = _one(find, replace)
    assert out.text == _DRAFT
    assert out.applied == []
    assert reason in out.skipped[0]


def test_curly_quotes_and_line_breaks_do_not_lose_the_match():
    out = _one("It’s a team\nof six using", "It's a small team of six using")
    assert "It's a small team of six using" in out.text


def test_a_claim_can_be_cut():
    out = _one(" The bill was $0.00.", "")
    assert "$0.00" not in out.text


def test_good_edits_land_when_a_sibling_is_refused_and_overlaps_do_not_compound():
    out = apply_edits(_DRAFT, [
        {"find": "every draft is reviewed", "replace": "every finished draft is reviewed"},
        {"find": "draft is reviewed before", "replace": "draft is checked before"},
        {"find": "The bill was", "replace": "The cloud bill was"},
        "junk", {"find": 3, "replace": "x"}, {"find": "It's a team", "replace": "It's a team"},
    ])
    assert "every finished draft is reviewed before" in out.text
    assert "The cloud bill was $0.00." in out.text
    assert len(out.applied) == 2
    assert out.skipped == ["overlaps another edit", "malformed edit", "malformed edit", "no change"]


@pytest.mark.parametrize("edits", [None, {}, "text", []])
def test_a_reply_that_is_not_a_list_changes_nothing(edits):
    assert apply_edits(_DRAFT, edits).text == _DRAFT
