"""writer_self_review minimal-edit contract (Glad-Labs/poindexter#1000).

Prod task 1bdf0360 (2026-08-07): the contradiction-revise pass returned 87
lines of its own deliberation — "Role: Reviewer checking for internal
contradictions.", "Wait, let me re-read carefully…", "I'll provide the
original text." — with the article fused onto the last bullet. It was
13,567 chars from a ~4,760-char draft (2.85x) and rode to awaiting_approval
at quality 94, because the only length guard was a FLOOR (>= 0.7x).

Since 2026-12-29 the reviser returns sentence edits as JSON and code applies
them, so a dump can no longer become the draft at all. Up to then it retyped the
article, and 11 of 15 detected contradictions stayed in because the retyped
version was thrown away. These tests pin that only a list of edits is read, both
length bounds, and that anything else keeps the ORIGINAL draft.
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from poindexter.services.self_review import _extract_findings, self_review_and_revise

_DRAFT = "The bill was zero. " + "This draft has enough substance for a cross-section review. " * 15
_CONTRADICTIONS = "1. SECTION A conflicts with SECTION B: the claims disagree."

# Verbatim shape of the 1bdf0360 leak, fused onto the article with no blank
# line — exactly how it arrived in prod.
_DELIBERATION_DUMP = (
    "*   Role: Reviewer checking for internal contradictions.\n"
    '    *   Input: A draft titled "Why Revenue is Exhaust".\n'
    "    *   Task: Fix specific contradictions and *nothing else*.\n"
    "    *   Output Format: Revised draft only. Preserve image markers.\n"
    "    *   Constraint 1: Fix *only* the identified contradictions.\n"
    "    *   Constraint 2: Output only the revised draft.\n"
    "    *   Section 1: MRR charts hide the struggle.\n"
    "    *   Section 2: Money is a byproduct of excellence.\n"
    "    Wait, let me re-read carefully. The prompt says fix contradictions.\n"
    "    Let's double-check the sections one more time.\n"
    "    If the user's own analysis concludes PASS, there is nothing to fix.\n"
    "    Is there any other interpretation? I don't think so.\n"
    "    I'll provide the original text." + _DRAFT
)


def _edits(*pairs: tuple[str, str]) -> str:
    return json.dumps({"edits": [{"find": f, "replace": r} for f, r in pairs]})


def _result(text: str) -> MagicMock:
    r = MagicMock()
    r.text = text
    return r


def _sc(*, min_ratio: float = 0.7, max_ratio: float = 1.3) -> MagicMock:
    sc = MagicMock()

    def _get(key: str, default: object = None) -> object:
        if key == "enable_writer_self_review":
            return "true"
        if key == "writer_self_review_model":
            return "ollama/gemma-4-31B-it-qat:latest"
        return default

    def _get_float(key: str, default: float = 0.0) -> float:
        if key == "writer_self_review_min_length_ratio":
            return min_ratio
        if key == "writer_self_review_max_length_ratio":
            return max_ratio
        return default

    sc.get.side_effect = _get
    sc.get_float.side_effect = _get_float
    sc.get_int.return_value = 8000
    return sc


async def _run(revision: str, site_config: MagicMock | None = None):
    """Drive one self-review round-trip whose revise call returns ``revision``."""
    dispatch = AsyncMock(side_effect=[_result(_CONTRADICTIONS), _result(revision)])
    findings: list[dict] = []
    with patch(
             "poindexter.services.llm_providers.dispatcher.dispatch_complete", new=dispatch,
         ), \
         patch("poindexter.services.prompt_manager.get_prompt_manager") as pm, \
         patch("poindexter.utils.findings.emit_finding", side_effect=lambda **kw: findings.append(kw)):
        pm.return_value.get_prompt.return_value = "PROMPT"
        out, stats = await self_review_and_revise(
            _DRAFT, "A Title", "A Topic",
            pool=object(),
            site_config=site_config or _sc(),
        )
    return out, stats, findings


@pytest.mark.unit
class TestMinimalEditContract:
    async def test_deliberation_dump_is_rejected_and_original_kept(self):
        """THE regression: the verbatim prod leak must not become the draft."""
        out, stats, findings = await _run(_DELIBERATION_DUMP)
        assert out == _DRAFT, "the clean original draft must survive"
        assert stats["revised"] is False
        assert "rejected_reason" in stats
        assert [f["kind"] for f in findings] == ["self_review_revision_rejected"]

    async def test_a_retyped_article_is_not_a_reply(self):
        """The old contract: even a clean full draft is refused, because only
        the named sentences may change."""
        out, stats, _ = await _run(_DRAFT.replace("substance", "substance and clarity"))
        assert out == _DRAFT
        assert stats["rejected_reason"] == "the reply is not a list of edits"

    async def test_overlong_revision_rejected(self):
        out, stats, _ = await _run(_edits(("The bill was zero.", "word " * len(_DRAFT) + ".")))
        assert out == _DRAFT
        assert stats["revised"] is False
        assert "too long" in stats["rejected_reason"]

    async def test_too_short_revision_rejected(self):
        out, stats, _ = await _run(_edits((_DRAFT.strip(), "Gone.")))
        assert out == _DRAFT
        assert stats["revised"] is False
        assert "too short" in stats["rejected_reason"]

    async def test_an_edit_is_applied_and_the_rest_is_untouched(self):
        out, stats, findings = await _run(_edits(("The bill was zero.", "The cloud bill was zero.")))
        assert out == _DRAFT.replace("The bill", "The cloud bill")
        assert stats["revised"] is True
        assert stats["edits_applied"] == 1
        assert findings == []

    async def test_an_empty_list_is_an_answer_not_a_failure(self):
        out, stats, findings = await _run(_edits())
        assert out == _DRAFT
        assert stats["declined"] is True
        assert "rejected_reason" not in stats
        assert findings == []

    async def test_a_refused_edit_says_why(self):
        _, stats, findings = await _run(_edits(("The bill was zero.", "The bill was $40.")))
        assert "states a new fact: 40" in stats["rejected_reason"]
        assert "still in it" in findings[0]["body"]

    async def test_bounds_are_db_tunable(self):
        """Widening the ceiling admits a revision the default would reject
        (the knobs are real app_settings, not constants)."""
        long = "word " * int(len(_DRAFT) * 0.15) + "."
        assert (await _run(_edits(("The bill was zero.", long))))[1]["revised"] is False
        _, stats, _ = await _run(
            _edits(("The bill was zero.", long)), site_config=_sc(max_ratio=2.0),
        )
        assert stats["revised"] is True


@pytest.mark.unit
class TestExtractFindings:
    def test_the_list_format_is_read_with_its_continuation_lines(self):
        assert _extract_findings(
            "Two problems:\n\n1. SECTION A conflicts with SECTION B: one says\nyes, one says no.\n"
            "2) INTRO contradicts SECTION C: dates.\n\nFix both."
        ) == [
            "1. SECTION A conflicts with SECTION B: one says yes, one says no.",
            "2) INTRO contradicts SECTION C: dates.",
        ]

    def test_a_reasoning_transcript_is_not_a_list_of_findings(self):
        """2026-10-27: 28,037 characters like this went to the reviser."""
        assert _extract_findings(
            "Here's a thinking process:\n\n1.  **Analyze User Input:**\n"
            "   - **Task:** Review a draft for internal contradictions.\n"
            "2.  **Scan for Contradictions (Section by Section):**\n"
            "   - No.\n     - I will output PASS."
        ) == []
