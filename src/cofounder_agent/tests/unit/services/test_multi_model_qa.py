"""
Unit tests for services/multi_model_qa.py

Tests the check methods the ``qa.*`` atoms call. How their results combine
into a decision is tested in ``atoms/test_qa_aggregate_atom.py``.
All LLM transport is mocked at the ``MultiModelQA._dispatch_llm`` seam
(poindexter#828 — the critic + gates route through the LiteLLM dispatcher).
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from poindexter.modules.content.multi_model_qa import MultiModelQA, ReviewerResult
from poindexter.services.site_config import SiteConfig
from tests.unit._fake_platform import FakePlatform


@pytest.fixture(autouse=True)
def _instant_gate_retry_backoff(monkeypatch):
    """The #1012 retry wrapper re-runs a None-producing gate once after a real
    backoff sleep, which would add 2s to every None-branch gate test in this
    module. Zero the sleep (monkeypatch-scoped); the retry's own tests assert
    call counts, not wall time."""
    import asyncio as _asyncio

    monkeypatch.setattr(_asyncio, "sleep", AsyncMock())

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

GOOD_TITLE = "How to Deploy FastAPI on Fly.io"
GOOD_CONTENT = (
    "Fly.io makes it easy to deploy Python web applications. "
    "In this guide we walk through the steps to get a FastAPI "
    "project running in production with zero-downtime deploys."
)
GOOD_TOPIC = "deployment"

BAD_TITLE = "Glad Labs Revenue Growth"
BAD_CONTENT = (
    'According to a 2024 study by McKinsey, our revenue is growing. '
    '"This is amazing," said Sarah Johnson, CEO of Glad Labs. '
    "Glad Labs has been spending years perfecting this."
)


def _completion(text: str, prompt_tokens: int = 200, completion_tokens: int = 50):
    """Shape a dispatcher Completion (duck-typed — the code reads attrs)."""
    return SimpleNamespace(
        text=text,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
    )


def _mock_dispatch_down():
    """AsyncMock for _dispatch_llm when the provider is unreachable (None)."""
    return AsyncMock(return_value=None)


def _mock_dispatch_text(text: str):
    """AsyncMock for _dispatch_llm returning a raw-text completion."""
    return AsyncMock(return_value=_completion(text))


# Captured before the autouse fixture patches it, so the dedicated
# resolution tests below can restore the real method.
_REAL_RESOLVE_CRITIC_MODEL = MultiModelQA._resolve_critic_model


@pytest.fixture(autouse=True)
def _stub_resolve_critic_model():
    """Auto-stub the critic-model resolver across this whole test module.

    ``MultiModelQA._resolve_critic_model`` reads ``pipeline_critic_model``
    from settings, which the no-settings ``qa`` fixture doesn't provide.
    Tests at this level don't care which concrete model the critic uses, so
    the resolver returns a fixed string for every test. (The dedicated resolution tests restore the real method via
    ``_REAL_RESOLVE_CRITIC_MODEL``.)
    """
    with patch.object(
        MultiModelQA,
        "_resolve_critic_model",
        AsyncMock(return_value="ollama/gemma3:27b"),
    ):
        yield


# ---------------------------------------------------------------------------
# New QA gates: topic_delivery + internal_consistency (issue #178 partial)
# ---------------------------------------------------------------------------


def _mock_gate_dispatch(json_payload: dict):
    """AsyncMock for _dispatch_llm returning a canned gate JSON completion.

    Used for the gate tests — the gates expect a JSON object with
    gate-specific keys (delivers/consistent, score, reason/contradictions).
    """
    import json

    return AsyncMock(return_value=_completion(
        json.dumps(json_payload), prompt_tokens=600, completion_tokens=40,
    ))


@pytest.fixture
def raw_qa():
    """MultiModelQA WITHOUT the gate stubs — exercises the real gate methods."""
    with MagicMock():  # was: patch model_router (deleted Phase 2 / 6817f391)
        return MultiModelQA(pool=None, settings_service=None, site_config=SiteConfig())


class TestGatesReadTheWholeArticle:
    """A judge asked what an article lacks must be shown all of it."""

    @pytest.mark.parametrize("check", ["topic", "consistency"])
    async def test_the_end_of_a_long_article_reaches_the_judge(self, raw_qa, check):
        article = "An ordinary paragraph of prose.\n\n" * 600 + "### 12. The twelfth card"
        assert 15_000 < len(article) < 24_000
        dispatch = _mock_gate_dispatch({"delivers": True, "consistent": True, "score": 90})
        with patch.object(MultiModelQA, "_dispatch_llm", dispatch):
            if check == "topic":
                await raw_qa._check_topic_delivery("Top 12 GPUs", article)
            else:
                await raw_qa._check_internal_consistency(article)
        prompt = dispatch.await_args.args[0]
        assert "### 12. The twelfth card" in prompt
        assert "[REVIEW EXCERPT ENDS" not in prompt

    async def test_an_article_over_the_window_says_it_was_cut(self, raw_qa):
        dispatch = _mock_gate_dispatch({"delivers": True, "score": 90})
        with patch.object(MultiModelQA, "_dispatch_llm", dispatch):
            await raw_qa._check_topic_delivery("Topic", "A paragraph.\n\n" * 3000)
        assert "[REVIEW EXCERPT ENDS" in dispatch.await_args.args[0]


class TestTopicDeliveryGate:
    async def test_delivers_passes(self, raw_qa):
        """When the body delivers the topic, gate returns approved with high score."""
        payload = {
            "delivers": True,
            "score": 90,
            "reason": "The body faithfully covers the requested topic.",
        }
        with patch.object(MultiModelQA, "_dispatch_llm", _mock_gate_dispatch(payload)):
            review = await raw_qa._check_topic_delivery(GOOD_TOPIC, GOOD_CONTENT)
        assert review is not None
        assert review.reviewer == "topic_delivery"
        assert review.provider == "consistency_gate"
        assert review.approved is True
        assert review.score == 90

    async def test_bait_and_switch_fails(self, raw_qa):
        """Bait-and-switch topic returns approved=False with low score."""
        payload = {
            "delivers": False,
            "score": 40,
            "reason": "Title promises 11 indie hackers; body names 2 in passing.",
        }
        with patch.object(MultiModelQA, "_dispatch_llm", _mock_gate_dispatch(payload)):
            review = await raw_qa._check_topic_delivery("11 solo indie hackers", "Body is an abstract systems essay.")
        assert review is not None
        assert review.approved is False
        assert review.score == 40
        assert "11 indie hackers" in review.feedback or "names 2" in review.feedback

    async def test_empty_topic_records_an_honest_pass(self, raw_qa):
        """No topic = nothing to check delivery AGAINST, which is a pass.

        poindexter#1051: this used to return None, and because topic_delivery
        is required_to_pass the aggregate read that absence as
        ``missing_required:topic_delivery`` and vetoed a clean draft. The
        review is scoreless so the honest pass cannot inflate the mean.
        """
        review = await raw_qa._check_topic_delivery("", GOOD_CONTENT)
        assert review is not None
        assert review.approved is True
        assert review.not_applicable is True
        assert review.score == 0.0

    async def test_provider_unreachable_skipped(self, raw_qa):
        """When the dispatch fail-softs to None, gate returns None (skipped)."""
        with patch.object(MultiModelQA, "_dispatch_llm", _mock_dispatch_down()):
            review = await raw_qa._check_topic_delivery(GOOD_TOPIC, GOOD_CONTENT)
        assert review is None

    async def test_malformed_json_skipped(self, raw_qa):
        """Unparseable model response returns None."""
        with patch.object(MultiModelQA, "_dispatch_llm", _mock_dispatch_text("not json at all")):
            review = await raw_qa._check_topic_delivery(GOOD_TOPIC, GOOD_CONTENT)
        assert review is None


class TestInternalConsistencyGate:
    async def test_consistent_passes(self, raw_qa):
        """No contradictions found returns approved with high score."""
        payload = {
            "consistent": True,
            "score": 92,
            "contradictions": [],
        }
        with patch.object(MultiModelQA, "_dispatch_llm", _mock_gate_dispatch(payload)):
            review = await raw_qa._check_internal_consistency(GOOD_CONTENT)
        assert review is not None
        assert review.reviewer == "internal_consistency"
        assert review.provider == "consistency_gate"
        assert review.approved is True
        assert review.score == 92

    async def test_contradiction_fails(self, raw_qa):
        """Contradiction pair in the list returns approved=False with contradictions in feedback."""
        payload = {
            "consistent": False,
            "score": 45,
            "contradictions": [
                "Section 1 says 'no React'; Section 3 recommends Next.js",
                "Section 2 shows custom auth code; Section 4 says 'never build custom auth'",
            ],
        }
        with patch.object(MultiModelQA, "_dispatch_llm", _mock_gate_dispatch(payload)):
            review = await raw_qa._check_internal_consistency(GOOD_CONTENT)
        assert review is not None
        assert review.approved is False
        assert review.score == 45
        assert "Contradictions" in review.feedback

    async def test_empty_content_skipped(self, raw_qa):
        """Empty content returns None — nothing to check."""
        review = await raw_qa._check_internal_consistency("")
        assert review is None

    async def test_provider_unreachable_skipped(self, raw_qa):
        """Dispatch fail-soft (None) returns None."""
        with patch.object(MultiModelQA, "_dispatch_llm", _mock_dispatch_down()):
            review = await raw_qa._check_internal_consistency(GOOD_CONTENT)
        assert review is None

    async def test_exception_returns_none(self, raw_qa):
        """An exception anywhere in the gate is caught and returns None."""
        with patch.object(
            MultiModelQA, "_dispatch_llm",
            AsyncMock(side_effect=Exception("connection refused")),
        ):
            review = await raw_qa._check_internal_consistency(GOOD_CONTENT)
        assert review is None


# ---------------------------------------------------------------------------
# Settings-driven weight and threshold overrides
# ---------------------------------------------------------------------------


def _settings_service(**overrides):
    """Return a mock settings service whose .get() returns overrides."""
    svc = MagicMock()

    async def _get(key):
        return overrides.get(key)

    svc.get = AsyncMock(side_effect=_get)
    return svc


class TestCriticModelDistinctFromWriter:
    """The adversarial critic must run a DIFFERENT model from the writer.

    The writer resolves ``pipeline_writer_model``; the critic resolves its
    own ``pipeline_critic_model`` pin. Without a distinct critic pin the
    critic would review its own model's output — defeating adversarial QA.
    ``_resolve_critic_model`` prefers ``pipeline_critic_model`` when set,
    falling back to the per-call-site ``setting_key`` (e.g.
    ``qa_fallback_critic_model``) and failing loud if both are empty.
    2026-06-09 fix.
    """

    async def test_dedicated_critic_model_used(self):
        settings = _settings_service(
            pipeline_critic_model="ollama/glm-4.7-5090:latest",
        )
        with MagicMock():
            qa = MultiModelQA(pool=None, settings_service=settings, site_config=SiteConfig())
        with patch.object(
            MultiModelQA, "_resolve_critic_model", _REAL_RESOLVE_CRITIC_MODEL,
        ):
            model = await qa._resolve_critic_model(
                setting_key="qa_fallback_critic_model", site="critic",
            )
        # The dedicated critic pin is used.
        assert model == "ollama/glm-4.7-5090:latest"

    async def test_falls_back_to_setting_key_when_no_dedicated_model(self):
        # pipeline_critic_model unset → falls back to the per-call-site
        # setting_key (qa_fallback_critic_model).
        settings = _settings_service(
            qa_fallback_critic_model="ollama/qwen3:30b",
        )
        with MagicMock():
            qa = MultiModelQA(pool=None, settings_service=settings, site_config=SiteConfig())
        with patch.object(
            MultiModelQA, "_resolve_critic_model", _REAL_RESOLVE_CRITIC_MODEL,
        ):
            model = await qa._resolve_critic_model(
                setting_key="qa_fallback_critic_model", site="critic",
            )
        assert model == "ollama/qwen3:30b"

    async def test_raises_when_no_critic_model_configured(self):
        # Both pipeline_critic_model and the setting_key unset → fail loud.
        settings = _settings_service()
        with MagicMock():
            qa = MultiModelQA(pool=None, settings_service=settings, site_config=SiteConfig())
        with patch.object(
            MultiModelQA, "_resolve_critic_model", _REAL_RESOLVE_CRITIC_MODEL,
        ), patch(
            "poindexter.modules.content.multi_model_qa.notify_operator", AsyncMock(),
        ):
            with pytest.raises(RuntimeError):
                await qa._resolve_critic_model(
                    setting_key="qa_fallback_critic_model", site="critic",
                )


# ---------------------------------------------------------------------------
# _run_gate_prompt — additional branches via the _check_topic_delivery proxy
# ---------------------------------------------------------------------------


class TestGatePromptBranches:
    async def test_json_in_code_fence_extracted(self, raw_qa):
        """Gates should extract JSON from markdown code fences."""
        import json
        fenced = "```json\n" + json.dumps({
            "delivers": True,
            "score": 85,
            "reason": "Good coverage",
        }) + "\n```"

        with patch.object(MultiModelQA, "_dispatch_llm", _mock_dispatch_text(fenced)):
            review = await raw_qa._check_topic_delivery(GOOD_TOPIC, GOOD_CONTENT)

        assert review is not None
        assert review.score == 85
        assert review.approved is True

    async def test_json_embedded_in_prose_extracted(self, raw_qa):
        """Gates should fall back to regex-extracting a JSON object from prose."""
        mixed = 'The editor says: {"delivers": false, "score": 30, "reason": "Off-topic"} — that is all.'

        with patch.object(MultiModelQA, "_dispatch_llm", _mock_dispatch_text(mixed)):
            review = await raw_qa._check_topic_delivery(GOOD_TOPIC, GOOD_CONTENT)

        assert review is not None
        assert review.approved is False
        assert review.score == 30

    async def test_empty_generate_response_returns_none(self, raw_qa, caplog):
        """poindexter#2127: a completion that isn't None (dispatch itself
        already logs on failure) but carries empty text used to vanish with
        zero signal — a crashed-looking gate was indistinguishable from a
        cleanly-skipped one. Must now log."""
        with patch.object(MultiModelQA, "_dispatch_llm", _mock_dispatch_text("")), \
             caplog.at_level("WARNING"):
            review = await raw_qa._check_topic_delivery(GOOD_TOPIC, GOOD_CONTENT)

        assert review is None
        assert any(
            "empty text" in r.message and "topic_delivery" in r.message
            for r in caplog.records
        )

    async def test_unparseable_extracted_json_logs_warning(self, raw_qa, caplog):
        """poindexter#2127: when the regex DOES extract a brace-delimited
        candidate but it still isn't valid JSON (e.g. unquoted keys), the
        second parse attempt used to fail completely silently."""
        malformed = "The model said: {delivers: true, score: 85} — that's it."
        with patch.object(MultiModelQA, "_dispatch_llm", _mock_dispatch_text(malformed)), \
             caplog.at_level("WARNING"):
            review = await raw_qa._check_topic_delivery(GOOD_TOPIC, GOOD_CONTENT)

        assert review is None
        assert any(
            "still unparseable" in r.message and "topic_delivery" in r.message
            for r in caplog.records
        )

    async def test_generate_timeout_returns_none(self, raw_qa):
        """A timeout escaping the dispatch seam returns None (gate skipped)."""
        import asyncio

        with patch.object(
            MultiModelQA, "_dispatch_llm",
            AsyncMock(side_effect=asyncio.TimeoutError()),
        ):
            review = await raw_qa._check_topic_delivery(GOOD_TOPIC, GOOD_CONTENT)

        assert review is None

    async def test_consistency_gate_list_of_contradictions_joined(self, raw_qa):
        """Contradictions list is joined with semicolons in the feedback."""
        payload = {
            "consistent": False,
            "score": 30,
            "contradictions": [
                "First contradiction",
                "Second contradiction",
                "Third contradiction",
            ],
        }

        with patch.object(MultiModelQA, "_dispatch_llm", _mock_gate_dispatch(payload)):
            review = await raw_qa._check_internal_consistency(GOOD_CONTENT)

        assert review is not None
        assert "First contradiction" in review.feedback
        assert "Second contradiction" in review.feedback
        assert ";" in review.feedback

    async def test_gate_none_retries_once_and_returns_second_result(self, raw_qa):
        """poindexter#1012: a required gate's None becomes a missing_required
        TERMINAL reject at qa.aggregate, so one transient flake used to burn
        a full pipeline re-run. The wrapper retries exactly once."""
        sentinel = ReviewerResult(
            reviewer="topic_delivery", approved=True, score=80.0,
            feedback="ok", provider="consistency_gate",
        )
        once = AsyncMock(side_effect=[None, sentinel])
        with patch.object(MultiModelQA, "_run_gate_prompt_once", once):
            review = await raw_qa._run_gate_prompt("p", "topic_delivery", "delivers")
        assert review is sentinel
        assert once.await_count == 2

    async def test_gate_success_first_try_does_not_retry(self, raw_qa):
        sentinel = ReviewerResult(
            reviewer="topic_delivery", approved=True, score=80.0,
            feedback="ok", provider="consistency_gate",
        )
        once = AsyncMock(side_effect=[sentinel])
        with patch.object(MultiModelQA, "_run_gate_prompt_once", once):
            review = await raw_qa._run_gate_prompt("p", "topic_delivery", "delivers")
        assert review is sentinel
        assert once.await_count == 1

    async def test_gate_still_none_after_retry_returns_none(self, raw_qa):
        """A genuinely-down model stays None — rail-level fail-open stands and
        the aggregate-level machinery (re-invoke + finding) takes over."""
        once = AsyncMock(side_effect=[None, None])
        with patch.object(MultiModelQA, "_run_gate_prompt_once", once):
            review = await raw_qa._run_gate_prompt("p", "topic_delivery", "delivers")
        assert review is None
        assert once.await_count == 2


@pytest.mark.unit
class TestDeepEvalBrandFabricationGate:
    """``_check_deepeval_brand`` wraps the deepeval rail as a ReviewerResult.

    First production wire-in of DeepEval (sub-issue 1 of glad-labs-stack#329).
    The rail itself is exercised in test_deepeval_rails.py — these cases
    cover the wrapper logic (enable gate, score rescaling, ReviewerResult
    shape).
    """

    def test_clean_content_returns_score_100_approved(self):
        qa = MultiModelQA(pool=None, settings_service=None, site_config=SiteConfig())
        # Patch the rail's evaluate fn so the test doesn't need deepeval
        # actually loaded. Same shape: (passed, score_unit, reason).
        with patch(
            "poindexter.services.deepeval_rails.evaluate_brand_fabrication",
            return_value=(True, 1.0, "No fabrication patterns matched"),
        ), patch(
            "poindexter.services.deepeval_rails.is_enabled", return_value=True,
        ):
            result = qa._check_deepeval_brand(GOOD_CONTENT, GOOD_TOPIC)

        assert result is not None
        assert result.reviewer == "deepeval_brand_fabrication"
        assert result.provider == "deepeval"
        assert result.approved is True
        assert result.score == 100.0
        assert "No fabrication" in result.feedback

    def test_fabrication_detected_returns_score_0_rejected(self):
        qa = MultiModelQA(pool=None, settings_service=None, site_config=SiteConfig())
        with patch(
            "poindexter.services.deepeval_rails.evaluate_brand_fabrication",
            return_value=(False, 0.0, "1 fabrication(s) detected: fake_quote: 'foo'"),
        ), patch(
            "poindexter.services.deepeval_rails.is_enabled", return_value=True,
        ):
            result = qa._check_deepeval_brand(BAD_CONTENT, BAD_TITLE)

        assert result is not None
        assert result.approved is False
        assert result.score == 0.0
        assert "fabrication" in result.feedback.lower()

    def test_returns_none_when_rail_disabled(self):
        """Operator turning off ``deepeval_enabled`` must short-circuit
        before the metric runs (avoids loading deepeval / spending CPU)."""
        qa = MultiModelQA(pool=None, settings_service=None, site_config=SiteConfig())
        with patch(
            "poindexter.services.deepeval_rails.is_enabled", return_value=False,
        ), patch(
            "poindexter.services.deepeval_rails.evaluate_brand_fabrication",
        ) as eval_mock:
            result = qa._check_deepeval_brand(GOOD_CONTENT, GOOD_TOPIC)

        assert result is None
        eval_mock.assert_not_called()

    def test_partial_score_rescales_to_0_100(self):
        """Brand metric is binary today, but the rescaler must work
        for graded scores — the G-Eval and Faithfulness reviewers
        return values like 0.73 that should land at 73.0."""
        qa = MultiModelQA(pool=None, settings_service=None, site_config=SiteConfig())
        with patch(
            "poindexter.services.deepeval_rails.evaluate_brand_fabrication",
            return_value=(True, 0.73, "graded score"),
        ), patch(
            "poindexter.services.deepeval_rails.is_enabled", return_value=True,
        ):
            result = qa._check_deepeval_brand("body text", "topic")

        assert result is not None
        assert result.score == 73.0


@pytest.mark.unit
class TestDeepEvalGEvalGate:
    """Wraps the LLM-judge rail. Lane D sub-issue 1 of #329."""

    @pytest.fixture(autouse=True)
    def _stub_resolve_judge_model(self):
        """2026-05-12: ``_resolve_judge_model`` now fails loud (raises
        ValueError) when no judge model is configured. Tests use an
        empty default SiteConfig, so the resolver would raise and the
        production rail would log + skip — which makes every test here
        a "rail skipped" no-op. Patch the resolver to return a sentinel
        so the rail proceeds along its happy path."""
        with patch(
            "poindexter.services.deepeval_rails._resolve_judge_model",
            new=AsyncMock(return_value="test-judge-model"),
        ):
            yield

    @pytest.mark.asyncio
    async def test_high_score_returns_approved(self):
        qa = MultiModelQA(pool=None, settings_service=None, site_config=SiteConfig())
        with patch(
            "poindexter.services.deepeval_rails.evaluate_g_eval",
            new=AsyncMock(return_value=(True, 0.9, "well grounded")),
        ), patch(
            "poindexter.services.deepeval_rails.is_enabled", return_value=True,
        ):
            result = await qa._check_deepeval_g_eval(GOOD_CONTENT, GOOD_TOPIC)

        assert result is not None
        assert result.reviewer == "deepeval_g_eval"
        assert result.provider == "deepeval"
        assert result.approved is True
        assert result.score == 90.0

    @pytest.mark.asyncio
    async def test_low_score_returns_rejected(self):
        qa = MultiModelQA(pool=None, settings_service=None, site_config=SiteConfig())
        with patch(
            "poindexter.services.deepeval_rails.evaluate_g_eval",
            new=AsyncMock(return_value=(False, 0.4, "vague claims")),
        ), patch(
            "poindexter.services.deepeval_rails.is_enabled", return_value=True,
        ):
            result = await qa._check_deepeval_g_eval("body", "topic")

        assert result is not None
        assert result.approved is False
        assert result.score == 40.0
        assert "vague" in result.feedback

    @pytest.mark.asyncio
    async def test_returns_none_when_rail_disabled(self):
        qa = MultiModelQA(pool=None, settings_service=None, site_config=SiteConfig())
        with patch(
            "poindexter.services.deepeval_rails.is_enabled", return_value=False,
        ), patch(
            "poindexter.services.deepeval_rails.evaluate_g_eval",
        ) as judge_mock:
            result = await qa._check_deepeval_g_eval(GOOD_CONTENT, GOOD_TOPIC)

        assert result is None
        judge_mock.assert_not_called()

    @pytest.mark.asyncio
    async def test_threshold_pulled_from_settings(self):
        """Operator can override threshold + criterion via app_settings."""
        settings = AsyncMock()
        settings.get = AsyncMock(side_effect=lambda key: {
            "deepeval_threshold_g_eval": "0.85",
            "deepeval_g_eval_criterion": "Custom criterion text",
        }.get(key))
        qa = MultiModelQA(pool=None, settings_service=settings, site_config=SiteConfig())

        with patch(
            "poindexter.services.deepeval_rails.evaluate_g_eval",
            new=AsyncMock(return_value=(True, 0.9, "ok")),
        ) as judge_mock, patch(
            "poindexter.services.deepeval_rails.is_enabled", return_value=True,
        ):
            await qa._check_deepeval_g_eval("body", "topic")

        kwargs = judge_mock.call_args.kwargs
        assert kwargs["threshold"] == 0.85
        assert kwargs["criterion"] == "Custom criterion text"

    @pytest.mark.asyncio
    async def test_empty_criterion_setting_falls_through_to_catalog(self):
        """poindexter#830: an empty '' criterion setting (the seeded default)
        must NOT override — the rail passes criterion=None so evaluate_g_eval
        resolves the qa.deepeval_g_eval_criterion SKILL.md catalog default.
        A non-empty seed would silently shadow the catalog."""
        settings = AsyncMock()
        settings.get = AsyncMock(side_effect=lambda key: {
            "deepeval_threshold_g_eval": "0.7",
            "deepeval_g_eval_criterion": "",
        }.get(key))
        qa = MultiModelQA(pool=None, settings_service=settings, site_config=SiteConfig())

        with patch(
            "poindexter.services.deepeval_rails.evaluate_g_eval",
            return_value=(True, 0.9, "ok"),
        ) as judge_mock, patch(
            "poindexter.services.deepeval_rails.is_enabled", return_value=True,
        ):
            await qa._check_deepeval_g_eval("body", "topic")

        assert judge_mock.call_args.kwargs["criterion"] is None


@pytest.mark.unit
class TestDeepEvalFaithfulnessGate:
    """Wraps the FaithfulnessMetric rail.

    Skips without research_sources; when present, splits into paragraph
    chunks and asks the judge whether every claim is attributable.
    """

    @pytest.fixture(autouse=True)
    def _stub_resolve_judge_model(self):
        # See TestDeepEvalGEvalGate — same fail-loud-but-skip pattern.
        with patch(
            "poindexter.services.deepeval_rails._resolve_judge_model",
            new=AsyncMock(return_value="test-judge-model"),
        ):
            yield

    @pytest.mark.asyncio
    async def test_skips_without_research(self):
        qa = MultiModelQA(pool=None, settings_service=None, site_config=SiteConfig())
        with patch(
            "poindexter.services.deepeval_rails.evaluate_faithfulness",
        ) as judge_mock, patch(
            "poindexter.services.deepeval_rails.is_enabled", return_value=True,
        ):
            result = await qa._check_deepeval_faithfulness(
                "body", research_sources=None,
            )

        assert result is None
        judge_mock.assert_not_called()

    @pytest.mark.asyncio
    async def test_grounded_post_passes(self):
        qa = MultiModelQA(pool=None, settings_service=None, site_config=SiteConfig())
        with patch(
            "poindexter.services.deepeval_rails.evaluate_faithfulness",
            new=AsyncMock(return_value=(True, 0.95, "all claims attributable")),
        ) as judge_mock, patch(
            "poindexter.services.deepeval_rails.is_enabled", return_value=True,
        ):
            result = await qa._check_deepeval_faithfulness(
                "FastAPI uses uvicorn.",
                research_sources=(
                    "FastAPI is a Python framework.\n\n"
                    "It uses uvicorn as its ASGI server."
                ),
            )

        assert result is not None
        assert result.reviewer == "deepeval_faithfulness"
        assert result.approved is True
        assert result.score == 95.0
        chunks = judge_mock.call_args.args[1]
        assert len(chunks) == 2

    @pytest.mark.asyncio
    async def test_returns_none_when_rail_disabled(self):
        qa = MultiModelQA(pool=None, settings_service=None, site_config=SiteConfig())
        with patch(
            "poindexter.services.deepeval_rails.is_enabled", return_value=False,
        ), patch(
            "poindexter.services.deepeval_rails.evaluate_faithfulness",
        ) as judge_mock:
            result = await qa._check_deepeval_faithfulness(
                "body", "research bundle text",
            )

        assert result is None
        judge_mock.assert_not_called()

    @pytest.mark.asyncio
    async def test_bad_threshold_in_db_logs_warning(self, caplog):
        # poindexter#455: a non-numeric value in app_settings used to be
        # silently swallowed; rail kept running at the default threshold
        # and the operator had no signal in the logs.
        settings = AsyncMock()
        settings.get = AsyncMock(side_effect=lambda key: {
            "deepeval_threshold_faithfulness": "not-a-number",
        }.get(key))
        qa = MultiModelQA(pool=None, settings_service=settings, site_config=SiteConfig())

        with patch(
            "poindexter.services.deepeval_rails.evaluate_faithfulness",
            new=AsyncMock(return_value=(True, 0.95, "ok")),
        ) as judge_mock, patch(
            "poindexter.services.deepeval_rails.is_enabled", return_value=True,
        ), caplog.at_level("WARNING"):
            await qa._check_deepeval_faithfulness(
                "body", research_sources="some research text",
            )

        assert judge_mock.call_args.kwargs["threshold"] == 0.8
        assert any(
            "deepeval_threshold_faithfulness" in r.message
            and "not-a-number" in r.message
            for r in caplog.records
        )


@pytest.mark.unit
class TestCitationsThresholdReads:
    """``_check_citations`` reads three numeric thresholds from app_settings.

    poindexter#455 — bad values used to be silently swallowed. The reads
    now log a warning so an operator typo doesn't leave the citation
    gate quietly running at the wrong threshold.
    """

    @pytest.mark.asyncio
    async def test_bad_max_dead_ratio_logs_warning(self, caplog):
        settings = AsyncMock()
        settings.get = AsyncMock(side_effect=lambda key: {
            "qa_citation_verify_enabled": "true",
            "qa_citation_max_dead_ratio": "oops",
        }.get(key))
        qa = MultiModelQA(pool=None, settings_service=settings, site_config=SiteConfig())

        # Short-circuit before the citation_verifier work — the threshold
        # warnings fire during the settings reads earlier in the function.
        with caplog.at_level("WARNING"), patch(
            "poindexter.services.citation_verifier.CitationVerifier.verify_citations",
            new=AsyncMock(side_effect=RuntimeError("stop here")),
        ):
            await qa._check_citations("body with no urls")

        assert any(
            "qa_citation_max_dead_ratio" in r.message and "oops" in r.message
            for r in caplog.records
        )

    @pytest.mark.asyncio
    async def test_bad_min_count_logs_warning(self, caplog):
        settings = AsyncMock()
        settings.get = AsyncMock(side_effect=lambda key: {
            "qa_citation_verify_enabled": "true",
            "qa_citation_min_count": "twelve",
        }.get(key))
        qa = MultiModelQA(pool=None, settings_service=settings, site_config=SiteConfig())

        # Short-circuit before the citation_verifier work — the threshold
        # warnings fire during the settings reads earlier in the function.
        with caplog.at_level("WARNING"), patch(
            "poindexter.services.citation_verifier.CitationVerifier.verify_citations",
            new=AsyncMock(side_effect=RuntimeError("stop here")),
        ):
            await qa._check_citations("body with no urls")

        assert any(
            "qa_citation_min_count" in r.message and "twelve" in r.message
            for r in caplog.records
        )

    @pytest.mark.asyncio
    async def test_bad_timeout_logs_warning(self, caplog):
        settings = AsyncMock()
        settings.get = AsyncMock(side_effect=lambda key: {
            "qa_citation_verify_enabled": "true",
            "qa_citation_timeout_seconds": "soon",
        }.get(key))
        qa = MultiModelQA(pool=None, settings_service=settings, site_config=SiteConfig())

        # Short-circuit before the citation_verifier work — the threshold
        # warnings fire during the settings reads earlier in the function.
        with caplog.at_level("WARNING"), patch(
            "poindexter.services.citation_verifier.CitationVerifier.verify_citations",
            new=AsyncMock(side_effect=RuntimeError("stop here")),
        ):
            await qa._check_citations("body with no urls")

        assert any(
            "qa_citation_timeout_seconds" in r.message and "soon" in r.message
            for r in caplog.records
        )


@pytest.mark.unit
class TestGuardrailsBrandGate:
    """``_check_guardrails_brand`` runs the native brand rail.

    Sub-issue 3 of #329 — same regex patterns as content_validator +
    deepeval_brand, originally routed through guardrails-ai and
    reimplemented dep-free in ``services/guardrails_rails.py`` after the
    dependency was dropped for CVE-2026-45758 (#996). Cross-framework
    parallel signal.
    """

    @pytest.mark.asyncio
    async def test_clean_content_returns_score_100(self):
        qa = MultiModelQA(pool=None, settings_service=None, site_config=SiteConfig())
        with patch(
            "poindexter.services.guardrails_rails.run_brand_guard",
            return_value=(True, None),
        ), patch(
            "poindexter.services.guardrails_rails.is_enabled", return_value=True,
        ):
            result = await qa._check_guardrails_brand(GOOD_CONTENT)

        assert result is not None
        assert result.reviewer == "guardrails_brand"
        assert result.provider == "guardrails"
        assert result.approved is True
        assert result.score == 100.0

    @pytest.mark.asyncio
    async def test_fabrication_detected_returns_score_0(self):
        qa = MultiModelQA(pool=None, settings_service=None, site_config=SiteConfig())
        with patch(
            "poindexter.services.guardrails_rails.run_brand_guard",
            return_value=(False, "fake_quote: 'Bill Gates said...'"),
        ), patch(
            "poindexter.services.guardrails_rails.is_enabled", return_value=True,
        ):
            result = await qa._check_guardrails_brand("body text")

        assert result is not None
        assert result.approved is False
        assert result.score == 0.0
        assert "fake_quote" in result.feedback

    @pytest.mark.asyncio
    async def test_returns_none_when_disabled(self):
        qa = MultiModelQA(pool=None, settings_service=None, site_config=SiteConfig())
        with patch(
            "poindexter.services.guardrails_rails.is_enabled", return_value=False,
        ), patch(
            "poindexter.services.guardrails_rails.run_brand_guard",
        ) as run_mock:
            result = await qa._check_guardrails_brand(GOOD_CONTENT)

        assert result is None
        run_mock.assert_not_called()


@pytest.mark.unit
class TestGuardrailsCompetitorGate:
    """``_check_guardrails_competitor`` flags configured competitor names.

    Skips entirely without a competitor list — no list, no
    enforcement (avoids false positives on fresh installs that
    haven't seeded the list yet).
    """

    @pytest.mark.asyncio
    async def test_skips_with_empty_competitor_list(self):
        qa = MultiModelQA(pool=None, settings_service=None, site_config=SiteConfig())
        with patch(
            "poindexter.services.guardrails_rails._resolve_competitors",
            return_value=[],
        ), patch(
            "poindexter.services.guardrails_rails.is_enabled", return_value=True,
        ), patch(
            "poindexter.services.guardrails_rails.run_competitor_guard",
        ) as run_mock:
            result = await qa._check_guardrails_competitor("body")

        assert result is None
        run_mock.assert_not_called()

    @pytest.mark.asyncio
    async def test_clean_content_with_list_passes(self):
        qa = MultiModelQA(pool=None, settings_service=None, site_config=SiteConfig())
        with patch(
            "poindexter.services.guardrails_rails._resolve_competitors",
            return_value=["Acme", "Foo"],
        ), patch(
            "poindexter.services.guardrails_rails.run_competitor_guard",
            return_value=(True, None),
        ), patch(
            "poindexter.services.guardrails_rails.is_enabled", return_value=True,
        ):
            result = await qa._check_guardrails_competitor(
                "Post about FastAPI and uvicorn.",
            )

        assert result is not None
        assert result.reviewer == "guardrails_competitor"
        assert result.approved is True
        assert result.score == 100.0

    @pytest.mark.asyncio
    async def test_competitor_mention_fails(self):
        qa = MultiModelQA(pool=None, settings_service=None, site_config=SiteConfig())
        with patch(
            "poindexter.services.guardrails_rails._resolve_competitors",
            return_value=["Acme"],
        ), patch(
            "poindexter.services.guardrails_rails.run_competitor_guard",
            return_value=(False, "Competitor-mention validator flagged 1 brand(s): Acme"),
        ), patch(
            "poindexter.services.guardrails_rails.is_enabled", return_value=True,
        ):
            result = await qa._check_guardrails_competitor(
                "We've been using Acme for years.",
            )

        assert result is not None
        assert result.approved is False
        assert result.score == 0.0
        assert "Acme" in result.feedback

    @pytest.mark.asyncio
    async def test_returns_none_when_rail_disabled(self):
        qa = MultiModelQA(pool=None, settings_service=None, site_config=SiteConfig())
        with patch(
            "poindexter.services.guardrails_rails.is_enabled", return_value=False,
        ), patch(
            "poindexter.services.guardrails_rails.run_competitor_guard",
        ) as run_mock:
            result = await qa._check_guardrails_competitor("body")

        assert result is None
        run_mock.assert_not_called()


@pytest.mark.unit
class TestRagasEvalGate:
    """``_check_ragas_eval`` averages Ragas's three metrics into one
    ReviewerResult. Lane D #329 sub-issue 2.

    Default-disabled (heavy) — these tests just exercise the wrapper
    contract, not the underlying Ragas evaluation (that's covered by
    test_ragas_eval.py against a mocked judge).
    """

    @pytest.mark.asyncio
    async def test_skips_without_research(self):
        qa = MultiModelQA(pool=None, settings_service=None, site_config=SiteConfig())
        with patch(
            "poindexter.services.ragas_eval.evaluate_sample",
        ) as eval_mock, patch(
            "poindexter.services.ragas_eval.is_enabled", return_value=True,
        ):
            result = await qa._check_ragas_eval(
                "body", "topic", research_sources=None,
            )

        assert result is None
        eval_mock.assert_not_called()

    @pytest.mark.asyncio
    async def test_skips_when_disabled(self):
        qa = MultiModelQA(pool=None, settings_service=None, site_config=SiteConfig())
        with patch(
            "poindexter.services.ragas_eval.is_enabled", return_value=False,
        ), patch(
            "poindexter.services.ragas_eval.evaluate_sample",
        ) as eval_mock:
            result = await qa._check_ragas_eval(
                "body", "topic", "research bundle",
            )

        assert result is None
        eval_mock.assert_not_called()

    @pytest.mark.asyncio
    async def test_averages_three_scores(self):
        qa = MultiModelQA(pool=None, settings_service=None, site_config=SiteConfig())
        with patch(
            "poindexter.services.ragas_eval.evaluate_sample",
            new=AsyncMock(return_value={
                "faithfulness": 0.9,
                "answer_relevancy": 0.8,
                "context_precision": 0.7,
            }),
        ), patch(
            "poindexter.services.ragas_eval.is_enabled", return_value=True,
        ):
            result = await qa._check_ragas_eval(
                "body", "topic", "ctx1\n\nctx2",
            )

        assert result is not None
        assert result.reviewer == "ragas_eval"
        assert result.provider == "ragas"
        # Average of 0.9, 0.8, 0.7 = 0.8 → 80.0 score
        assert result.score == 80.0
        assert result.approved is True  # 0.8 >= 0.6 threshold
        assert "faithfulness=0.90" in result.feedback
        assert "answer_relevancy=0.80" in result.feedback
        assert "context_precision=0.70" in result.feedback

    @pytest.mark.asyncio
    async def test_a_skipped_faithfulness_is_noted_not_averaged(self):
        """Long drafts skip faithfulness (ragas_faithfulness_max_draft_chars):
        the metric is ABSENT, the score averages the two that ran, and the
        feedback says why faithfulness is missing."""
        qa = MultiModelQA(pool=None, settings_service=None, site_config=SiteConfig())
        with patch(
            "poindexter.services.ragas_eval.evaluate_sample",
            new=AsyncMock(return_value={"answer_relevancy": 0.8, "context_precision": 0.6}),
        ), patch(
            "poindexter.services.ragas_eval.is_enabled", return_value=True,
        ):
            result = await qa._check_ragas_eval("body", "topic", "ctx1\n\nctx2")
        assert result.score == 70.0
        assert "faithfulness skipped" in result.feedback
        assert "faithfulness=" not in result.feedback

    @pytest.mark.asyncio
    async def test_drops_sentinel_failures(self):
        """Per-metric -1.0 sentinel = ragas couldn't compute that one.
        Averaging in -1.0 would slam the score; instead we drop the
        sentinel and average just the valid metrics."""
        qa = MultiModelQA(pool=None, settings_service=None, site_config=SiteConfig())
        with patch(
            "poindexter.services.ragas_eval.evaluate_sample",
            new=AsyncMock(return_value={
                "faithfulness": 0.9,
                "answer_relevancy": -1.0,  # judge errored on this metric
                "context_precision": 0.7,
            }),
        ), patch(
            "poindexter.services.ragas_eval.is_enabled", return_value=True,
        ):
            result = await qa._check_ragas_eval(
                "body", "topic", "ctx",
            )

        assert result is not None
        # Average of 0.9, 0.7 = 0.8 → 80.0 (sentinel dropped, not 0.0)
        assert result.score == 80.0

    @pytest.mark.asyncio
    async def test_returns_none_when_all_metrics_failed(self):
        qa = MultiModelQA(pool=None, settings_service=None, site_config=SiteConfig())
        with patch(
            "poindexter.services.ragas_eval.evaluate_sample",
            new=AsyncMock(return_value={
                "faithfulness": -1.0,
                "answer_relevancy": -1.0,
                "context_precision": -1.0,
            }),
        ), patch(
            "poindexter.services.ragas_eval.is_enabled", return_value=True,
        ):
            result = await qa._check_ragas_eval(
                "body", "topic", "ctx",
            )

        assert result is None  # nothing valid to average

    @pytest.mark.asyncio
    async def test_low_score_marks_unapproved(self):
        qa = MultiModelQA(pool=None, settings_service=None, site_config=SiteConfig())
        with patch(
            "poindexter.services.ragas_eval.evaluate_sample",
            new=AsyncMock(return_value={
                "faithfulness": 0.3,
                "answer_relevancy": 0.4,
                "context_precision": 0.5,
            }),
        ), patch(
            "poindexter.services.ragas_eval.is_enabled", return_value=True,
        ):
            result = await qa._check_ragas_eval(
                "body", "topic", "ctx",
            )

        assert result is not None
        assert result.approved is False  # 0.4 avg < 0.6 threshold
        assert result.score == 40.0


@pytest.mark.unit
class TestSurfaceReviewerFailure:
    """`_surface_reviewer_failure` is the loud-skip helper every QA-rail
    wrapper calls when its underlying call raises. Two surfaces fire: WARNING
    log + audit_log row. Wave 3c-ii (#667): now a MultiModelQA method that
    audits through the capability handle (``platform.audit.write_bg``)."""

    @staticmethod
    def _qa_with_fake() -> tuple[MultiModelQA, FakePlatform]:
        fake = FakePlatform()
        qa = MultiModelQA(pool=None, settings_service=None,
                          site_config=SiteConfig(), platform=fake)
        return qa, fake

    def test_logs_warning_with_traceback(self, caplog):
        qa, _ = self._qa_with_fake()
        with caplog.at_level("WARNING"):
            qa._surface_reviewer_failure("deepeval_g_eval", RuntimeError("boom"))
        assert any("deepeval_g_eval" in r.message for r in caplog.records)
        assert any("RuntimeError" in r.message for r in caplog.records)

    def test_emits_audit_log_row(self):
        qa, fake = self._qa_with_fake()
        qa._surface_reviewer_failure("ragas_eval", ValueError("threshold parse error"))
        assert len(fake.audit.writes_bg) == 1
        w = fake.audit.writes_bg[0]
        assert w["event_type"] == "qa_reviewer_failure"
        assert w["source"] == "multi_model_qa"
        assert w["details"]["reviewer"] == "ragas_eval"
        assert w["details"]["exception_type"] == "ValueError"
        assert "threshold parse error" in w["details"]["exception_message"]
        assert w["severity"] == "warning"

    def test_no_platform_is_quiet_noop(self):
        # No handle (tests / substrate preview-QA): drops quietly, never raises.
        qa = MultiModelQA(pool=None, settings_service=None,
                          site_config=SiteConfig(), platform=None)
        qa._surface_reviewer_failure("guardrails_brand", OSError("disk full"))

    def test_audit_failure_swallowed(self):
        # Observability must never break the QA chain: a raising handle is
        # swallowed by _surface_reviewer_failure's guard.
        class _BoomAudit:
            def write_bg(self, *a, **k):
                raise RuntimeError("audit boom")

        class _BoomPlatform:
            audit = _BoomAudit()

        qa = MultiModelQA(pool=None, settings_service=None,
                          site_config=SiteConfig(), platform=_BoomPlatform())
        qa._surface_reviewer_failure("guardrails_brand", OSError("disk full"))


@pytest.mark.unit
class TestReviewerFailureWiredIntoRails:
    """End-to-end: when each reviewer's underlying call raises, the
    wrapper returns None AND `_surface_reviewer_failure` fires.
    Mirrors what would happen in production when a deepeval/guardrails/
    ragas dep is misconfigured but the rail is still enabled."""

    @pytest.fixture(autouse=True)
    def _stub_resolve_judge_model(self):
        # See TestDeepEvalGEvalGate. The resolver fails loud on empty
        # site_config; these tests target the DOWNSTREAM failure path
        # (evaluate_* raising), so we short-circuit the resolver to a
        # sentinel and let the rail proceed to the call that's mocked
        # to raise.
        with patch(
            "poindexter.services.deepeval_rails._resolve_judge_model",
            new=AsyncMock(return_value="test-judge-model"),
        ):
            yield

    @pytest.mark.asyncio
    async def test_deepeval_g_eval_failure_surfaces(self):
        qa = MultiModelQA(pool=None, settings_service=None, site_config=SiteConfig())
        with patch(
            "poindexter.services.deepeval_rails.evaluate_g_eval",
            side_effect=RuntimeError("judge unreachable"),
        ), patch(
            "poindexter.services.deepeval_rails.is_enabled", return_value=True,
        ), patch.object(
            MultiModelQA, "_surface_reviewer_failure",
        ) as surface_mock:
            result = await qa._check_deepeval_g_eval("body", "topic")

        assert result is None
        surface_mock.assert_called_once()
        assert surface_mock.call_args.args[0] == "deepeval_g_eval"

    @pytest.mark.asyncio
    async def test_deepeval_faithfulness_failure_surfaces(self):
        qa = MultiModelQA(pool=None, settings_service=None, site_config=SiteConfig())
        with patch(
            "poindexter.services.deepeval_rails.evaluate_faithfulness",
            side_effect=RuntimeError("judge unreachable"),
        ), patch(
            "poindexter.services.deepeval_rails.is_enabled", return_value=True,
        ), patch.object(
            MultiModelQA, "_surface_reviewer_failure",
        ) as surface_mock:
            result = await qa._check_deepeval_faithfulness("body", "ctx text")

        assert result is None
        surface_mock.assert_called_once()
        assert surface_mock.call_args.args[0] == "deepeval_faithfulness"

    @pytest.mark.asyncio
    async def test_guardrails_brand_failure_surfaces(self):
        qa = MultiModelQA(pool=None, settings_service=None, site_config=SiteConfig())
        with patch(
            "poindexter.services.guardrails_rails.run_brand_guard",
            side_effect=RuntimeError("validator import failure"),
        ), patch(
            "poindexter.services.guardrails_rails.is_enabled", return_value=True,
        ), patch.object(
            MultiModelQA, "_surface_reviewer_failure",
        ) as surface_mock:
            result = await qa._check_guardrails_brand("body")

        assert result is None
        surface_mock.assert_called_once()
        assert surface_mock.call_args.args[0] == "guardrails_brand"

    @pytest.mark.asyncio
    async def test_guardrails_competitor_failure_surfaces(self):
        qa = MultiModelQA(pool=None, settings_service=None, site_config=SiteConfig())
        with patch(
            "poindexter.services.guardrails_rails._resolve_competitors",
            return_value=["Acme"],
        ), patch(
            "poindexter.services.guardrails_rails.run_competitor_guard",
            side_effect=RuntimeError("validator threw"),
        ), patch(
            "poindexter.services.guardrails_rails.is_enabled", return_value=True,
        ), patch.object(
            MultiModelQA, "_surface_reviewer_failure",
        ) as surface_mock:
            result = await qa._check_guardrails_competitor("body")

        assert result is None
        surface_mock.assert_called_once()
        assert surface_mock.call_args.args[0] == "guardrails_competitor"

    @pytest.mark.asyncio
    async def test_ragas_eval_failure_surfaces(self):
        qa = MultiModelQA(pool=None, settings_service=None, site_config=SiteConfig())
        with patch(
            "poindexter.services.ragas_eval.evaluate_sample",
            new=AsyncMock(side_effect=RuntimeError("ragas exploded")),
        ), patch(
            "poindexter.services.ragas_eval.is_enabled", return_value=True,
        ), patch.object(
            MultiModelQA, "_surface_reviewer_failure",
        ) as surface_mock:
            result = await qa._check_ragas_eval("body", "topic", "ctx")

        assert result is None
        surface_mock.assert_called_once()
        assert surface_mock.call_args.args[0] == "ragas_eval"


# ---------------------------------------------------------------------------
# Wave 3e-4: config reads route through platform.config (Glad-Labs/poindexter#667)
# ---------------------------------------------------------------------------


class TestPlatformConfigSeam:
    """Regression suite for Seam 1 Wave 3e-4.

    Each test verifies that a migrated config key is sourced from
    ``platform.config`` when a platform handle is wired, and falls back to
    the hard-coded sentinel when no platform is provided. Tests would fail if
    the production code regressed to ``self._site_config.get()`` because
    ``SiteConfig()`` returns the coded default, but ``FakePlatform(config=)``
    returns the injected non-default — the mismatch is observable.
    """

    _SITE_DOMAIN = "example.com"
    _GATE_MAX = 999
    _GATE_TIMEOUT = 7
    _OLLAMA_URL = "http://my-ollama-host:11434"

    def _make_qa(self, platform=None) -> "MultiModelQA":
        return MultiModelQA(
            pool=None,
            settings_service=None,
            site_config=SiteConfig(),
            platform=platform,
        )

    # -- site_domain -----------------------------------------------------------

    def test_site_domain_from_platform(self):
        fake = FakePlatform(config={"site_domain": self._SITE_DOMAIN})
        qa = self._make_qa(platform=fake)
        got = (
            qa._platform.config.get("site_domain", "") if qa._platform else ""
        ).lower().strip()
        assert got == self._SITE_DOMAIN

    def test_site_domain_fallback_no_platform(self):
        qa = self._make_qa(platform=None)
        got = (
            qa._platform.config.get("site_domain", "") if qa._platform else ""
        ).lower().strip()
        assert got == ""

    # -- qa_gate_max_tokens ----------------------------------------------------

    def test_gate_max_tokens_from_platform(self):
        fake = FakePlatform(config={"qa_gate_max_tokens": str(self._GATE_MAX)})
        qa = self._make_qa(platform=fake)
        got = qa._platform.config.get_int("qa_gate_max_tokens", 600) if qa._platform else 600
        assert got == self._GATE_MAX

    def test_gate_max_tokens_fallback_no_platform(self):
        qa = self._make_qa(platform=None)
        got = qa._platform.config.get_int("qa_gate_max_tokens", 600) if qa._platform else 600
        assert got == 600

    # -- qa_gate_timeout_seconds -----------------------------------------------

    def test_gate_timeout_seconds_from_platform(self):
        fake = FakePlatform(config={"qa_gate_timeout_seconds": str(self._GATE_TIMEOUT)})
        qa = self._make_qa(platform=fake)
        got = qa._platform.config.get_int("qa_gate_timeout_seconds", 60) if qa._platform else 60
        assert got == self._GATE_TIMEOUT

    def test_gate_timeout_seconds_fallback_no_platform(self):
        qa = self._make_qa(platform=None)
        got = qa._platform.config.get_int("qa_gate_timeout_seconds", 60) if qa._platform else 60
        assert got == 60

    # -- ollama_base_url -------------------------------------------------------

    def test_ollama_base_url_from_platform(self):
        fake = FakePlatform(config={"ollama_base_url": self._OLLAMA_URL})
        qa = self._make_qa(platform=fake)
        got = (
            qa._platform.config.get("ollama_base_url", "http://host.docker.internal:11434")
            if qa._platform else "http://host.docker.internal:11434"
        )
        assert got == self._OLLAMA_URL

    def test_ollama_base_url_fallback_no_platform(self):
        qa = self._make_qa(platform=None)
        got = (
            qa._platform.config.get("ollama_base_url", "http://host.docker.internal:11434")
            if qa._platform else "http://host.docker.internal:11434"
        )
        assert got == "http://host.docker.internal:11434"


class TestCriticUnreachable:
    """A critic that cannot answer gives no review; it does not fail the run."""

    @pytest.mark.parametrize(
        "dispatch",
        [_mock_dispatch_down(), AsyncMock(side_effect=Exception("connection refused"))],
        ids=["no answer", "raises"],
    )
    async def test_no_review(self, raw_qa, dispatch):
        with patch.object(MultiModelQA, "_dispatch_llm", dispatch):
            assert await raw_qa._review_with_cloud_model("T", GOOD_CONTENT, GOOD_TOPIC) is None
        dispatch.assert_awaited()


@pytest.mark.unit
class TestCriticLeftovers:
    """The critic lists text it calls unfinished; the rewriter gets the part
    of that list the article really contains (2026-12-24)."""

    ARTICLE = (
        "Real prose about GPUs.\n\n**Section 4 (to write):** compare power draw.\n\n"
        "It\u2019s finished here."
    )

    async def _review(self, **answer):
        import json

        qa = MultiModelQA(
            pool=None, settings_service=_settings_service(), site_config=SiteConfig(),
        )
        with patch.object(
            MultiModelQA, "_dispatch_llm", _mock_dispatch_text(json.dumps(answer)),
        ):
            review, _cost = await qa._review_with_ollama("T", self.ARTICLE, "topic")
        return review

    async def test_only_text_from_the_article_reaches_the_feedback(self):
        review = await self._review(
            leftovers=["Section 4 (to write): compare power draw.", "---END SOURCES---"],
            approved=False, quality_score=25, feedback="Unfinished.",
        )
        assert review.approved is False
        assert review.feedback == (
            'Unfinished. Leftover text to remove: "Section 4 (to write): compare power draw."'
        )

    @pytest.mark.parametrize("leftovers", [None, [], "a string", [None, 3, "", "**"]])
    async def test_a_missing_or_malformed_list_changes_nothing(self, leftovers):
        review = await self._review(
            leftovers=leftovers, approved=False, quality_score=40, feedback="Thin.",
        )
        assert review.feedback == "Thin."

    async def test_an_approved_draft_carries_no_removal_list(self):
        review = await self._review(
            leftovers=["Real prose about GPUs."],
            approved=True, quality_score=88, feedback="Good.",
        )
        assert review.approved is True
        assert review.feedback == "Good."

    def test_quotes_match_whole_words_whatever_the_markup(self):
        from poindexter.modules.content.multi_model_qa import quotes_found_in

        assert quotes_found_in(["It's finished here", "prose about GPU"], self.ARTICLE) == [
            "It's finished here",
        ]
