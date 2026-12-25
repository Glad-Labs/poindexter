"""Unit tests for the qa.aggregate atom (atom-cutover Plan 3, #355)."""

from __future__ import annotations

import pytest

from poindexter.modules.content.atoms import qa_aggregate
from tests.unit._fake_platform import FakePlatform


@pytest.mark.unit
class TestQaAggregateAtom:
    def test_meta(self):
        m = qa_aggregate.ATOM_META
        assert m.name == "qa.aggregate"
        assert "qa_rail_reviews" in m.requires
        assert "qa_final_score" in m.produces
        assert "qa_final_verdict" in m.produces

    async def test_approve_path(self):
        state = {
            "platform": FakePlatform(),
            "qa_rail_reviews": [
                {"reviewer": "ollama_qa", "approved": True, "score": 90.0, "provider": "ollama", "advisory": False},
            ],
        }
        out = await qa_aggregate.run(state)
        assert out["qa_final_verdict"] == "approve"
        assert out["qa_final_score"] == 90.0
        assert "_halt" not in out

    async def test_reject_halts(self):
        state = {
            # rescue disabled (max_attempts=0) — this test pins the hard-reject/halt path
            "platform": FakePlatform(config={"qa_rewrite_max_attempts": "0"}),
            "qa_rail_reviews": [
                {"reviewer": "ollama_qa", "approved": False, "score": 95.0, "provider": "ollama", "advisory": False},
            ],
        }
        out = await qa_aggregate.run(state)
        assert out["qa_final_verdict"] == "reject"
        assert out["_halt"] is True
        assert "ollama_qa" in out["_halt_reason"]

    async def test_reads_threshold_from_config_handle(self):
        # Seam 1 Wave 3e (#667): the threshold is read via platform.config.
        # Threshold 95 → an 90-scoring all-pass run now REJECTS.
        state = {
            "platform": FakePlatform(config={"qa_final_score_threshold": "95"}),
            "qa_rail_reviews": [
                {"reviewer": "ollama_qa", "approved": True, "score": 90.0, "provider": "ollama", "advisory": False},
            ],
        }
        out = await qa_aggregate.run(state)
        assert out["qa_final_verdict"] == "reject"

    async def test_weights_fall_back_to_defaults_without_platform(self):
        # No handle (tests / ad-hoc CLI) → _weight returns its defaults, so the
        # default 70.0 threshold applies: a 90-scoring all-pass run APPROVES.
        # Mirrors the prior site_config-None seam — None-tolerant, no raise.
        out = await qa_aggregate.run({
            "qa_rail_reviews": [
                {"reviewer": "ollama_qa", "approved": True, "score": 90.0, "provider": "ollama", "advisory": False},
            ],
        })
        assert out["qa_final_verdict"] == "approve"
        assert out["qa_final_score"] == 90.0

    async def test_missing_reviews_key_rejects_at_zero(self):
        # rescue disabled (max_attempts=0) — this test pins the hard-reject/halt path
        out = await qa_aggregate.run(
            {"platform": FakePlatform(config={"qa_rewrite_max_attempts": "0"})}
        )
        assert out["qa_final_score"] == 0.0
        assert out["_halt"] is True

    async def test_known_wrong_fact_rescue_suppresses_validator_veto(self):
        """#661: the qa_known_wrong_fact_only flag (set by qa.programmatic) +
        an approved web_factcheck rail suppresses the programmatic_validator
        veto — qa.aggregate APPROVES instead of wrongly hard-rejecting legit
        post-cutoff content."""
        state = {
            "platform": FakePlatform(),
            "qa_known_wrong_fact_only": True,
            "qa_rail_reviews": [
                {"reviewer": "programmatic_validator", "approved": False, "score": 0.0,
                 "provider": "programmatic", "advisory": False,
                 "feedback": "known_wrong_fact: RTX 5090"},
                {"reviewer": "web_factcheck", "approved": True, "score": 100.0,
                 "provider": "web_factcheck", "advisory": True, "feedback": "verified"},
                {"reviewer": "llm_critic", "approved": True, "score": 90.0,
                 "provider": "ollama", "advisory": False, "feedback": "ok"},
            ],
        }
        out = await qa_aggregate.run(state)
        assert out["qa_final_verdict"] == "approve"
        assert "_halt" not in out

    async def test_no_rescue_when_web_failed_still_rejects(self):
        """Same flag, but the web check did NOT confirm → the validator veto
        STANDS and qa.aggregate rejects + halts (the genuinely-wrong case)."""
        state = {
            "platform": FakePlatform(),
            "qa_known_wrong_fact_only": True,
            "qa_rail_reviews": [
                {"reviewer": "programmatic_validator", "approved": False, "score": 0.0,
                 "provider": "programmatic", "advisory": False, "feedback": "known_wrong_fact"},
                {"reviewer": "web_factcheck", "approved": False, "score": 0.0,
                 "provider": "web_factcheck", "advisory": True, "feedback": "unverified"},
            ],
        }
        out = await qa_aggregate.run(state)
        assert out["qa_final_verdict"] == "reject"
        assert out["_halt"] is True

    async def test_no_flag_means_validator_veto_stands(self):
        """Without the flag (a normal fabrication), an approved web_factcheck does
        NOT rescue the validator veto — only stale-regex known_wrong_fact does."""
        state = {
            "platform": FakePlatform(),
            "qa_rail_reviews": [
                {"reviewer": "programmatic_validator", "approved": False, "score": 0.0,
                 "provider": "programmatic", "advisory": False, "feedback": "fake_person"},
                {"reviewer": "web_factcheck", "approved": True, "score": 100.0,
                 "provider": "web_factcheck", "advisory": True, "feedback": "verified"},
            ],
        }
        out = await qa_aggregate.run(state)
        assert out["qa_final_verdict"] == "reject"
        assert out["_halt"] is True


class _Pool2:
    def __init__(self):
        self.execs = []

    async def execute(self, sql, *args):
        self.execs.append((sql, args))


class _DB2:
    def __init__(self):
        self.pool = _Pool2()
        self.update_task_calls = []
        self.mark_calls = []

    async def update_task(self, task_id, fields):
        self.update_task_calls.append((task_id, fields))

    async def mark_model_performance_outcome(self, task_id, human_approved):
        self.mark_calls.append((task_id, human_approved))


@pytest.mark.unit
class TestQaAggregateParity:
    async def test_approve_sets_downstream_keys(self):
        state = {
            "platform": FakePlatform(),
            "quality_score": 60.0,
            "qa_rail_reviews": [
                {"reviewer": "ollama_qa", "approved": True, "score": 90.0, "provider": "ollama", "advisory": False, "feedback": "good"},
            ],
        }
        out = await qa_aggregate.run(state)
        assert out["qa_final_verdict"] == "approve"
        assert out["quality_score"] == 90.0          # promoted = real judge-rail score (90), not the 60 early estimate
        assert out["qa_reviews"] == state["qa_rail_reviews"]  # populated for finalize_task
        assert out["qa_rewrite_attempts"] == 0
        assert "_halt" not in out

    async def test_approve_ignores_higher_early_score(self):
        # Regression for glad-labs-stack#2129: a cheap pre-QA pattern-based
        # heuristic must never outrank what the real judge rails concluded.
        # The early estimate (95) is HIGHER than the real judged score (80) —
        # the real score must win, not the heuristic.
        state = {"platform": FakePlatform(), "quality_score": 95.0,
                 "qa_rail_reviews": [{"reviewer": "x", "approved": True, "score": 80.0, "provider": "ollama", "advisory": False, "feedback": ""}]}
        out = await qa_aggregate.run(state)
        assert out["quality_score"] == 80.0

    async def test_falls_back_to_early_when_no_reviews_at_all(self):
        # Degenerate case: a custom architect-composed graph_def with zero
        # qa.* nodes produces no reviews — aggregate_rail_reviews([]) always
        # rejects at score 0 (empty reviews can't clear a positive threshold),
        # so this exercises the reject path. `quality_score` still falls back
        # to the early pattern-based estimate (65) rather than collapsing to
        # the artificial 0 `qa_final_score` — better a rough number than none.
        state = {
            "platform": FakePlatform(config={"qa_rewrite_max_attempts": "0"}),
            "quality_score": 65.0,
        }
        out = await qa_aggregate.run(state)
        assert out["qa_final_verdict"] == "reject"
        assert out["qa_final_score"] == 0.0     # no rail scored anything
        assert out["quality_score"] == 65.0     # falls back to the early estimate

    async def test_reject_does_db_writes_and_halts(self, monkeypatch):
        class _FakePipelineDB:
            def __init__(self, pool): pass
            async def upsert_version(self, task_id, fields): pass

        monkeypatch.setattr("poindexter.services.pipeline_db.PipelineDB", _FakePipelineDB)
        db = _DB2()
        state = {
            # rescue disabled (max_attempts=0) — this test pins the hard-reject/halt path
            "platform": FakePlatform(config={"qa_rewrite_max_attempts": "0"}),
            "task_id": "task-9",
            "content": "the body.",
            "title": "A Title",
            "models_used_by_phase": {},
            "database_service": db,
            "qa_rail_reviews": [
                {"reviewer": "ollama_qa", "approved": False, "score": 40.0, "provider": "ollama", "advisory": False, "feedback": "weak"},
            ],
        }
        out = await qa_aggregate.run(state)
        assert out["qa_final_verdict"] == "reject"
        assert out["_halt"] is True
        assert out["status"] == "rejected"
        # DB writes happened.
        assert db.update_task_calls[0][1]["status"] == "rejected"
        assert db.mark_calls[0] == ("task-9", False)
        assert any("pipeline_gate_history" in sql for sql, _ in db.pool.execs)

    async def test_reject_without_db_service_still_halts(self):
        # rescue disabled (max_attempts=0) — this test pins the hard-reject/halt path
        state = {"platform": FakePlatform(config={"qa_rewrite_max_attempts": "0"}), "task_id": "t",
                 "qa_rail_reviews": [{"reviewer": "x", "approved": False, "score": 10.0, "provider": "ollama", "advisory": False, "feedback": "no"}]}
        out = await qa_aggregate.run(state)  # no database_service
        assert out["_halt"] is True
        assert out["qa_final_verdict"] == "reject"


class _GateConn:
    """Supports the acquire()/transaction()/execute() protocol that
    qa_gates_db_writer.record_chain_run uses."""

    def __init__(self, recorder):
        self._rec = recorder

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    def transaction(self):
        return self

    async def execute(self, sql, *args):
        self._rec.append((sql, args))


class _GatePool:
    def __init__(self):
        self.gate_execs = []   # qa_gates counter UPDATEs (via acquire/transaction)
        self.direct_execs = []  # direct .execute() (e.g. gate_history INSERT)

    def acquire(self):
        return _GateConn(self.gate_execs)

    async def execute(self, sql, *args):
        self.direct_execs.append((sql, args))


class _GateDB:
    """database_service stand-in exposing the asyncpg-style .pool plus the
    update_task / mark_model_performance_outcome the reject path needs."""

    def __init__(self):
        self.pool = _GatePool()
        self.update_task_calls = []
        self.mark_calls = []

    async def update_task(self, task_id, fields):
        self.update_task_calls.append((task_id, fields))

    async def mark_model_performance_outcome(self, task_id, human_approved):
        self.mark_calls.append((task_id, human_approved))


def _bumped_gates(db):
    return {args[0] for _, args in db.pool.gate_execs}


@pytest.mark.unit
class TestQaAggregateBumpsGateCounters:
    """poindexter#553: the #355 atom-cutover routed QA through the qa.*
    atoms → qa.aggregate, bypassing MultiModelQA.review() where
    record_chain_run lived. So qa_gates.total_runs froze at 0 on the prod
    graph_def path. qa.aggregate must bump the per-rail counters on EVERY
    run (approve and reject)."""

    async def test_approve_bumps_per_rail_counters(self):
        db = _GateDB()
        state = {
            "platform": FakePlatform(),
            "database_service": db,
            "qa_rail_reviews": [
                {"reviewer": "ollama_critic", "approved": True, "score": 90.0,
                 "provider": "ollama", "advisory": False},
                {"reviewer": "ragas_eval", "approved": True, "score": 85.0,
                 "provider": "ollama", "advisory": True},
            ],
        }
        out = await qa_aggregate.run(state)
        assert out["qa_final_verdict"] == "approve"
        # ollama_critic aliases to the llm_critic gate row.
        assert _bumped_gates(db) == {"llm_critic", "ragas_eval"}

    async def test_reject_also_bumps_counters(self, monkeypatch):
        class _FakePipelineDB:
            def __init__(self, pool): pass
            async def upsert_version(self, task_id, fields): pass

        monkeypatch.setattr("poindexter.services.pipeline_db.PipelineDB", _FakePipelineDB)
        db = _GateDB()
        state = {
            "platform": FakePlatform(),
            "task_id": "task-553",
            "content": "body.",
            "title": "T",
            "models_used_by_phase": {},
            "database_service": db,
            "qa_rail_reviews": [
                {"reviewer": "guardrails_brand", "approved": False, "score": 30.0,
                 "provider": "consistency_gate", "advisory": False, "feedback": "off-brand"},
            ],
        }
        out = await qa_aggregate.run(state)
        assert out["qa_final_verdict"] == "reject"
        assert out["_halt"] is True
        # Counter still bumps on the reject path...
        assert _bumped_gates(db) == {"guardrails_brand"}
        # ...AND the existing reject persistence still happens.
        assert db.update_task_calls[0][1]["status"] == "rejected"

    async def test_a_reject_sent_for_rewrite_is_counted_too(self):
        """qa.rewrite clears the review channel, so this pass is the only one
        that ever sees these reviews: until 2026-12-24 every rewritten
        rejection was missing from the gate totals."""
        db = _GateDB()
        out = await qa_aggregate.run({
            "platform": FakePlatform(),
            "task_id": "task-rescue",
            "content": "body.", "title": "T",
            "database_service": db,
            "qa_rail_reviews": [
                {"reviewer": "ollama_critic", "approved": False, "score": 40.0,
                 "provider": "ollama", "advisory": False, "feedback": "thin"},
                {"reviewer": "citation_grounding", "approved": False, "score": 88.0,
                 "provider": "citation_grounding", "advisory": True, "feedback": "x"},
            ],
        })
        assert out["_goto"] == "qa_rewrite"
        assert _bumped_gates(db) == {"llm_critic", "citation_grounding"}
        assert db.update_task_calls == [], "a deferred reject is not persisted"

    async def test_no_db_service_does_not_raise(self):
        # The counter bump is best-effort: with no database_service the
        # atom must still produce its decision without raising.
        out = await qa_aggregate.run({
            "platform": FakePlatform(),
            "qa_rail_reviews": [
                {"reviewer": "ollama_critic", "approved": True, "score": 90.0,
                 "provider": "ollama", "advisory": False},
            ],
        })
        assert out["qa_final_verdict"] == "approve"


@pytest.mark.unit
class TestQaAggregateEmitsPassAudit:
    """poindexter#553: #355 bypassed MultiModelQA.review(), which was the
    sole emitter of the ``qa_pass_completed`` audit row that powers the
    /d/qa-rails dashboard AND is the denominator for the rail-skip-rate
    alert. qa.aggregate must re-emit it (one row per QA pass, full
    reviewer breakdown), mirroring the legacy stage."""

    @staticmethod
    def _passes(fake: FakePlatform) -> list[dict]:
        # Seam 1 Wave 3c (#667): the atom now emits through the capability
        # handle (``state['platform'].audit.write_bg``), recorded on the fake's
        # ``writes_bg``, rather than the global ``audit_log_bg``.
        return [w for w in fake.audit.writes_bg if w["event_type"] == "qa_pass_completed"]

    async def test_approve_emits_qa_pass_completed(self):
        fake = FakePlatform()
        state = {
            "platform": fake,
            "task_id": "task-abc",
            "qa_rail_reviews": [
                {"reviewer": "ollama_critic", "approved": True, "score": 90.0,
                 "provider": "ollama", "advisory": False, "feedback": "solid"},
                {"reviewer": "ragas_eval", "approved": True, "score": 88.0,
                 "provider": "ollama", "advisory": True, "feedback": ""},
            ],
        }
        out = await qa_aggregate.run(state)
        assert out["qa_final_verdict"] == "approve"
        passes = self._passes(fake)
        assert len(passes) == 1
        d = passes[0]["details"]
        assert d["approved"] is True
        assert d["reviewer_count"] == 2
        assert passes[0]["task_id"] == "task-abc"
        # The reviews breakdown the dashboard's per-reviewer panels read.
        reviewers = {r["reviewer"] for r in d["reviews"]}
        assert reviewers == {"ollama_critic", "ragas_eval"}
        assert all({"provider", "approved", "score", "advisory"} <= set(r) for r in d["reviews"])

    async def test_the_rules_the_validator_fired_reach_the_audit_row(self):
        """The Pipeline board charts them from there; no metric crosses from
        the flow process that runs QA."""
        fake = FakePlatform()
        review = {"approved": True, "score": 90.0, "advisory": False, "feedback": "ok"}
        await qa_aggregate.run({
            "platform": fake,
            "task_id": "task-rules",
            "qa_rail_reviews": [
                {**review, "reviewer": "ollama_critic", "provider": "ollama"},
                {**review, "reviewer": "programmatic_validator", "provider": "programmatic",
                 "rules_fired": {"filler_phrase": 2}},
            ],
        })
        by_reviewer = {r["reviewer"]: r for r in self._passes(fake)[0]["details"]["reviews"]}
        assert by_reviewer["programmatic_validator"]["rules_fired"] == {"filler_phrase": 2}
        assert "rules_fired" not in by_reviewer["ollama_critic"]

    async def test_a_rail_with_nothing_to_judge_is_recorded_so(self):
        """``tasks qa`` reads the flag to show "n/a" instead of a score of 0."""
        fake = FakePlatform()
        state = {
            "platform": fake,
            "task_id": "task-na",
            "qa_rail_reviews": [
                {"reviewer": "ollama_critic", "approved": True, "score": 90.0,
                 "provider": "ollama", "advisory": False, "feedback": "solid"},
                {"reviewer": "web_factcheck", "approved": True, "score": 0.0,
                 "provider": "web_factcheck", "advisory": False, "feedback": "nothing to check",
                 "not_applicable": True},
            ],
        }
        await qa_aggregate.run(state)
        by_reviewer = {r["reviewer"]: r for r in self._passes(fake)[0]["details"]["reviews"]}
        assert by_reviewer["web_factcheck"]["not_applicable"] is True
        assert by_reviewer["ollama_critic"]["not_applicable"] is False

    async def test_reject_emits_warning_severity_pass(self):
        fake = FakePlatform()
        state = {
            "platform": fake,
            "task_id": "task-xyz",
            "qa_rail_reviews": [
                {"reviewer": "guardrails_brand", "approved": False, "score": 20.0,
                 "provider": "consistency_gate", "advisory": False, "feedback": "off-brand"},
            ],
        }
        out = await qa_aggregate.run(state)
        assert out["qa_final_verdict"] == "reject"
        passes = self._passes(fake)
        assert len(passes) == 1
        assert passes[0]["details"]["approved"] is False
        # Rejected passes are severity=warning (mirrors the legacy stage).
        assert passes[0]["severity"] == "warning"

    async def test_details_are_schema_version_stamped(self):
        """poindexter#758 — the shape registry stamps schema_version=1 on
        the validated details before the write."""
        fake = FakePlatform()
        state = {
            "platform": fake,
            "task_id": "task-abc",
            "qa_rail_reviews": [
                {"reviewer": "ollama_critic", "approved": True, "score": 90.0,
                 "provider": "ollama", "advisory": False, "feedback": "solid"},
            ],
        }
        await qa_aggregate.run(state)
        passes = self._passes(fake)
        assert passes[0]["details"]["schema_version"] == 1


class _FakeSiteConfig:
    def get(self, key, default=None):
        return default


class _VacuousPool:
    async def execute(self, *a):
        pass

    def acquire(self):
        pass


class _VacuousDB:
    def __init__(self):
        self.pool = _VacuousPool()
    async def update_task(self, *a, **kw):
        pass
    async def mark_model_performance_outcome(self, *a, **kw):
        pass


@pytest.mark.unit
class TestQaAggregateVacuousPassGuard:
    """poindexter#680: a required rail that emits no review must fail closed,
    not wave content through as if the rail passed."""

    async def test_missing_required_rail_rejects(self, monkeypatch):
        # Patch resolve_gate_states to report deepeval_g_eval as required+enabled.
        async def _fake_gate_states(_qa):
            return {"deepeval_g_eval": (True, True), "ragas_eval": (True, False)}

        monkeypatch.setattr(
            "poindexter.modules.content.atoms.qa_aggregate.resolve_gate_states",
            _fake_gate_states,
        )
        # Also stub MultiModelQA construction (it requires Ollama + DB).
        monkeypatch.setattr(
            "poindexter.modules.content.multi_model_qa.MultiModelQA.__init__",
            lambda self, **kw: None,
        )

        state = {
            "platform": FakePlatform(),
            "database_service": _VacuousDB(),
            "site_config": _FakeSiteConfig(),
            # One non-required rail approved; the required deepeval_g_eval is absent.
            "qa_rail_reviews": [
                {"reviewer": "ragas_eval", "approved": True, "score": 90.0,
                 "provider": "ollama", "advisory": True, "feedback": ""},
            ],
        }
        out = await qa_aggregate.run(state)
        assert out["qa_final_verdict"] == "reject"
        assert out["_halt"] is True
        assert any("missing_required:deepeval_g_eval" in v for v in out.get("vetoed_by", []))

    async def test_all_required_present_approves(self, monkeypatch):
        # All required rails present → normal approve path.
        async def _fake_gate_states(_qa):
            return {"deepeval_g_eval": (True, True)}

        monkeypatch.setattr(
            "poindexter.modules.content.atoms.qa_aggregate.resolve_gate_states",
            _fake_gate_states,
        )
        monkeypatch.setattr(
            "poindexter.modules.content.multi_model_qa.MultiModelQA.__init__",
            lambda self, **kw: None,
        )

        state = {
            "platform": FakePlatform(),
            "database_service": _VacuousDB(),
            "site_config": _FakeSiteConfig(),
            "qa_rail_reviews": [
                {"reviewer": "deepeval_g_eval", "approved": True, "score": 88.0,
                 "provider": "ollama", "advisory": False, "feedback": "good"},
            ],
        }
        out = await qa_aggregate.run(state)
        assert out["qa_final_verdict"] == "approve"
        assert "_halt" not in out

    async def test_gate_states_unavailable_propagates(self, monkeypatch):
        """2026-07-02 latent-path fix: a live pool that can't read qa_gates
        must fail the node loudly (retryable infra halt) — not silently skip
        the vacuous-pass guard and approve unverified content."""
        from poindexter.modules.content.atoms._qa_rail_common import GateStatesUnavailable

        async def _unavailable(_qa):
            raise GateStatesUnavailable("qa_gates read blip")

        monkeypatch.setattr(
            "poindexter.modules.content.atoms.qa_aggregate.resolve_gate_states",
            _unavailable,
        )
        monkeypatch.setattr(
            "poindexter.modules.content.multi_model_qa.MultiModelQA.__init__",
            lambda self, **kw: None,
        )
        state = {
            "platform": FakePlatform(),
            "database_service": _VacuousDB(),
            "site_config": _FakeSiteConfig(),
            "qa_rail_reviews": [
                {"reviewer": "deepeval_g_eval", "approved": True, "score": 88.0,
                 "provider": "ollama", "advisory": False, "feedback": "good"},
            ],
        }
        with pytest.raises(GateStatesUnavailable):
            await qa_aggregate.run(state)


@pytest.mark.unit
class TestQaAggregateRescueDispatch:
    """QA rescue cycle: a rescuable reject defers to qa.rewrite (emits _goto,
    no _halt, no DB persist) while attempts remain; a non-rescuable or
    exhausted reject hard-rejects as before."""

    def _critic_reject_state(self, **extra):
        # ollama_critic (provider ollama) fails non-advisory, score below 70.
        state = {
            "platform": FakePlatform(),  # default max_attempts -> 2 (rescue on)
            "task_id": "task-r",
            "content": "the body.",
            "title": "T",
            "qa_rail_reviews": [
                {"reviewer": "ollama_critic", "approved": False, "score": 55.0,
                 "provider": "ollama", "advisory": False, "feedback": "weak intro"},
            ],
        }
        state.update(extra)
        return state

    async def test_critic_veto_defers_to_rewrite(self):
        out = await qa_aggregate.run(self._critic_reject_state())
        assert out["_goto"] == "qa_rewrite"
        assert "_halt" not in out
        assert "status" not in out           # no reject persistence
        # The attempt counter is passed through unchanged (qa.rewrite bumps it).
        assert out["qa_rewrite_attempts"] == 0

    async def test_rescue_dispatch_does_no_db_writes(self, monkeypatch):
        # persist_qa_reject must NOT be called on a deferred rescue.
        called = {"persist": False}

        async def _spy_persist(*a, **kw):
            called["persist"] = True

        monkeypatch.setattr(
            "poindexter.modules.content.atoms._qa_persist.persist_qa_reject", _spy_persist,
        )
        out = await qa_aggregate.run(self._critic_reject_state())
        assert out["_goto"] == "qa_rewrite"
        assert called["persist"] is False

    async def test_rescue_dispatch_omits_qa_reviews(self):
        # qa_reviews uses operator.add; emitting it on the deferred pass would
        # concat stale+fresh on the terminal pass. The rescue path must omit it.
        out = await qa_aggregate.run(self._critic_reject_state())
        assert "qa_reviews" not in out

    async def test_rescue_emits_qa_rescue_scheduled_audit(self):
        fake = FakePlatform()
        state = self._critic_reject_state(platform=fake)
        await qa_aggregate.run(state)
        events = [w for w in fake.audit.writes_bg if w["event_type"] == "qa_rescue_scheduled"]
        assert len(events) == 1
        assert events[0]["details"]["attempt"] == 1
        # 2026-07-03: the deferred pass now ALSO emits qa_pass_completed
        # (marked non-terminal) so rescue passes are visible in audit_log —
        # previously only the terminal pass emitted, making rewrite
        # conversions invisible on /d/qa-rails.
        passes = [w for w in fake.audit.writes_bg if w["event_type"] == "qa_pass_completed"]
        assert len(passes) == 1
        assert passes[0]["details"]["terminal"] is False
        assert passes[0]["details"]["rescue_deferred"] is True

    async def test_score_threshold_reject_defers(self):
        # Critic APPROVED, but the weighted score (62) is below the 70 floor.
        state = {
            "platform": FakePlatform(),
            "task_id": "task-s",
            "content": "body.", "title": "T",
            "qa_rail_reviews": [
                {"reviewer": "ollama_critic", "approved": True, "score": 62.0,
                 "provider": "ollama", "advisory": False, "feedback": "ok-ish"},
            ],
        }
        out = await qa_aggregate.run(state)
        assert out["qa_final_verdict"] == "reject"
        assert out["_goto"] == "qa_rewrite"
        assert "_halt" not in out

    async def test_exhausted_attempts_hard_rejects(self, monkeypatch):
        # attempts already == max: no more rescue → hard reject + halt + persist.
        # Pin max_attempts=1 so attempts=1 is exhausted regardless of the global
        # default (which is now 2, #1692 follow-up).
        class _FakePipelineDB:
            def __init__(self, pool): pass
            async def upsert_version(self, task_id, fields): pass

        monkeypatch.setattr("poindexter.services.pipeline_db.PipelineDB", _FakePipelineDB)
        db = _DB2()
        state = self._critic_reject_state(
            platform=FakePlatform(config={"qa_rewrite_max_attempts": "1"}),
            qa_rewrite_attempts=1, database_service=db, models_used_by_phase={},
        )
        out = await qa_aggregate.run(state)
        assert out["qa_final_verdict"] == "reject"
        assert out["_halt"] is True
        assert out["_goto"] == ""
        assert out["status"] == "rejected"
        assert db.update_task_calls[0][1]["status"] == "rejected"

    async def test_fabrication_veto_never_rescues(self, monkeypatch):
        # programmatic_validator veto (fabrication) is NON-rescuable even with
        # attempts available → hard reject immediately, no _goto to rewrite.
        class _FakePipelineDB:
            def __init__(self, pool): pass
            async def upsert_version(self, task_id, fields): pass

        monkeypatch.setattr("poindexter.services.pipeline_db.PipelineDB", _FakePipelineDB)
        db = _DB2()
        state = {
            "platform": FakePlatform(),       # rescue ON (max 1)
            "task_id": "task-fab",
            "content": "body.", "title": "T",
            "models_used_by_phase": {},
            "database_service": db,
            "qa_rail_reviews": [
                {"reviewer": "programmatic_validator", "approved": False, "score": 0.0,
                 "provider": "programmatic", "advisory": False, "feedback": "fake_person"},
            ],
        }
        out = await qa_aggregate.run(state)
        assert out["qa_final_verdict"] == "reject"
        assert out["_halt"] is True
        assert out["_goto"] == ""
        assert out.get("status") == "rejected"

    async def test_approve_clears_goto(self):
        state = {
            "platform": FakePlatform(),
            "qa_rail_reviews": [
                {"reviewer": "ollama_critic", "approved": True, "score": 90.0,
                 "provider": "ollama", "advisory": False, "feedback": "great"},
            ],
        }
        out = await qa_aggregate.run(state)
        assert out["qa_final_verdict"] == "approve"
        assert out["_goto"] == ""
        assert "_halt" not in out


@pytest.mark.unit
class TestQaAggregateMaxAttemptsDefault:
    """#1692 follow-up: the default qa_rewrite_max_attempts is now 2, so the
    rescue cycle can do write -> qa -> revise -> qa -> revise before hard-reject.
    Pins the new default via the no-explicit-config FakePlatform path."""

    def _critic_reject_state(self, **extra):
        state = {
            "platform": FakePlatform(),  # no qa_rewrite_max_attempts -> default
            "task_id": "task-ma",
            "content": "the body.",
            "title": "T",
            "qa_rail_reviews": [
                {"reviewer": "ollama_critic", "approved": False, "score": 55.0,
                 "provider": "ollama", "advisory": False, "feedback": "weak"},
            ],
        }
        state.update(extra)
        return state

    async def test_default_allows_second_revision_pass(self):
        # attempts=1 would have hard-rejected under the old default of 1; under
        # the new default of 2 it still DEFERS for a second revision.
        out = await qa_aggregate.run(self._critic_reject_state(qa_rewrite_attempts=1))
        assert out["_goto"] == "qa_rewrite"
        assert "_halt" not in out

    async def test_default_exhausts_at_two(self, monkeypatch):
        # attempts=2 == default max -> terminal hard reject (no third pass).
        class _FakePipelineDB:
            def __init__(self, pool): pass
            async def upsert_version(self, task_id, fields): pass

        monkeypatch.setattr("poindexter.services.pipeline_db.PipelineDB", _FakePipelineDB)
        db = _DB2()
        out = await qa_aggregate.run(self._critic_reject_state(
            qa_rewrite_attempts=2, database_service=db, models_used_by_phase={},
        ))
        assert out["qa_final_verdict"] == "reject"
        assert out["_halt"] is True
        assert out["_goto"] == ""


@pytest.mark.unit
class TestQaAggregateKeepBest:
    """Keep-best regression guard (#1692 follow-up): a rescue revision can score
    LOWER than the draft it replaced (observed: placeholders amplified, critic
    score 52 -> 35). qa.aggregate tracks the best-scoring body across the rescue
    cycle in the qa_best_content / qa_best_score channels and, on a terminal
    REJECT, retains the higher-scoring draft. On APPROVE the revision always
    wins (it cleared the gate the earlier drafts failed)."""

    async def test_defer_stashes_running_best_first_pass(self):
        # First rescuable-reject defer: the current draft + its score become the
        # running best carried forward for the next pass.
        state = {
            "platform": FakePlatform(),
            "task_id": "task-kb1",
            "content": "draft v0.",
            "title": "T",
            "qa_rewrite_attempts": 0,
            "qa_rail_reviews": [
                {"reviewer": "ollama_critic", "approved": False, "score": 50.0,
                 "provider": "ollama", "advisory": False, "feedback": "weak"},
            ],
        }
        out = await qa_aggregate.run(state)
        assert out["_goto"] == "qa_rewrite"
        assert out["qa_best_content"] == "draft v0."
        assert out["qa_best_score"] == 50.0

    async def test_defer_keeps_prior_higher_stash(self):
        # Second defer: the current revision (40) scored BELOW the stashed
        # earlier draft (55) -> the running best stays the earlier, higher draft.
        state = {
            "platform": FakePlatform(),
            "task_id": "task-kb2",
            "content": "draft v1 (worse)",
            "title": "T",
            "qa_rewrite_attempts": 1,            # 1 < default max 2 -> still defers
            "qa_best_content": "draft v0 (better)",
            "qa_best_score": 55.0,
            "qa_rail_reviews": [
                {"reviewer": "ollama_critic", "approved": False, "score": 40.0,
                 "provider": "ollama", "advisory": False, "feedback": "worse"},
            ],
        }
        out = await qa_aggregate.run(state)
        assert out["_goto"] == "qa_rewrite"
        assert out["qa_best_content"] == "draft v0 (better)"
        assert out["qa_best_score"] == 55.0

    async def test_defer_adopts_improved_current_as_best(self):
        # Second defer where the revision (60) IMPROVED over the stash (52) but is
        # still a reject -> the running best advances to the current draft.
        state = {
            "platform": FakePlatform(),
            "task_id": "task-kb3",
            "content": "draft v1 (better)",
            "title": "T",
            "qa_rewrite_attempts": 1,
            "qa_best_content": "draft v0",
            "qa_best_score": 52.0,
            "qa_rail_reviews": [
                # critic approves but weighted score 60 < 70 threshold -> reject.
                {"reviewer": "ollama_critic", "approved": True, "score": 60.0,
                 "provider": "ollama", "advisory": False, "feedback": "closer"},
            ],
        }
        out = await qa_aggregate.run(state)
        assert out["_goto"] == "qa_rewrite"
        assert out["qa_best_content"] == "draft v1 (better)"
        assert out["qa_best_score"] == 60.0

    async def test_terminal_reject_restores_higher_scoring_earlier_draft(self, monkeypatch):
        # The exhausting revision (35) regressed below the stashed earlier draft
        # (52) -> keep-best restores the earlier body + score for persistence.
        captured = {}

        class _FakePipelineDB:
            def __init__(self, pool): pass
            async def upsert_version(self, task_id, fields):
                captured["version"] = fields

        monkeypatch.setattr("poindexter.services.pipeline_db.PipelineDB", _FakePipelineDB)
        db = _DB2()
        state = {
            "platform": FakePlatform(config={"qa_rewrite_max_attempts": "1"}),
            "task_id": "task-kb4",
            "content": "regressed revision body",      # the worse final revision
            "title": "T",
            "models_used_by_phase": {},
            "database_service": db,
            "qa_rewrite_attempts": 1,                  # == max -> terminal
            "qa_best_content": "original better body",
            "qa_best_score": 52.0,
            "qa_rail_reviews": [
                {"reviewer": "ollama_critic", "approved": False, "score": 35.0,
                 "provider": "ollama", "advisory": False, "feedback": "now worse"},
            ],
        }
        out = await qa_aggregate.run(state)
        assert out["qa_final_verdict"] == "reject"
        assert out["_halt"] is True
        # Higher-scoring earlier draft retained — not the regression.
        assert out["content"] == "original better body"
        assert out["qa_final_score"] == 52.0
        assert out["quality_score"] == 52.0
        # ...and that is what lands in pipeline_versions + pipeline_tasks.
        assert captured["version"]["content"] == "original better body"
        assert db.update_task_calls[0][1]["quality_score"] == 52.0

    async def test_terminal_reject_keeps_improved_revision(self, monkeypatch):
        # The final revision (60) beat the stash (52) but is still below the 70
        # threshold -> reject, and the improved revision is kept (no restore).
        captured = {}

        class _FakePipelineDB:
            def __init__(self, pool): pass
            async def upsert_version(self, task_id, fields):
                captured["version"] = fields

        monkeypatch.setattr("poindexter.services.pipeline_db.PipelineDB", _FakePipelineDB)
        db = _DB2()
        state = {
            "platform": FakePlatform(config={"qa_rewrite_max_attempts": "1"}),
            "task_id": "task-kb5",
            "content": "improved revision body",
            "title": "T",
            "models_used_by_phase": {},
            "database_service": db,
            "qa_rewrite_attempts": 1,
            "qa_best_content": "older worse body",
            "qa_best_score": 52.0,
            "qa_rail_reviews": [
                {"reviewer": "ollama_critic", "approved": True, "score": 60.0,
                 "provider": "ollama", "advisory": False, "feedback": "better but low"},
            ],
        }
        out = await qa_aggregate.run(state)
        assert out["qa_final_verdict"] == "reject"
        assert out["_halt"] is True
        # No restore: the higher-scoring current revision stays.
        assert "content" not in out
        assert out["qa_final_score"] == 60.0
        assert captured["version"]["content"] == "improved revision body"

    async def test_approve_never_restores_vetoed_higher_scoring_draft(self):
        # The pre-rescue draft scored 90 but was critic-VETOED (rescuable). The
        # revision scores 75 and the critic now approves -> APPROVE. The approved
        # (lower-scoring) body must win; a vetoed draft is never published just
        # because its weighted score was higher.
        state = {
            "platform": FakePlatform(),
            "task_id": "task-kb6",
            "content": "approved revision body",
            "qa_rewrite_attempts": 1,
            "qa_best_content": "vetoed original body",
            "qa_best_score": 90.0,
            "qa_rail_reviews": [
                {"reviewer": "ollama_critic", "approved": True, "score": 75.0,
                 "provider": "ollama", "advisory": False, "feedback": "good now"},
            ],
        }
        out = await qa_aggregate.run(state)
        assert out["qa_final_verdict"] == "approve"
        assert "_halt" not in out
        assert "content" not in out          # revision body left untouched in state
        assert out["quality_score"] == 75.0  # not the vetoed draft's 90

    async def test_first_pass_hard_reject_does_not_restore(self, monkeypatch):
        # A non-rescuable first-pass reject (no prior stash) must behave exactly
        # as before keep-best: persist the current body, no spurious content key.
        class _FakePipelineDB:
            def __init__(self, pool): pass
            async def upsert_version(self, task_id, fields): pass

        monkeypatch.setattr("poindexter.services.pipeline_db.PipelineDB", _FakePipelineDB)
        db = _DB2()
        state = {
            "platform": FakePlatform(config={"qa_rewrite_max_attempts": "0"}),
            "task_id": "task-kb7",
            "content": "the only body",
            "title": "T",
            "models_used_by_phase": {},
            "database_service": db,
            "qa_rail_reviews": [
                {"reviewer": "programmatic_validator", "approved": False, "score": 0.0,
                 "provider": "programmatic", "advisory": False, "feedback": "fake_person"},
            ],
        }
        out = await qa_aggregate.run(state)
        assert out["qa_final_verdict"] == "reject"
        assert out["_halt"] is True
        assert "content" not in out
        assert db.update_task_calls[0][1]["status"] == "rejected"


@pytest.mark.unit
class TestQaAggregateFlagAndContinue:
    """self-heal-before-paging (#qa-self-heal): with qa_flag_instead_of_reject
    on, a terminal non-approvable draft is FLAGGED and rides the forward edge to
    awaiting_approval instead of being discarded — no _halt, no status=rejected,
    no persist_qa_reject. Switch off keeps today's discard behavior byte-for-byte."""

    def _reject_state(self, config=None, **extra):
        cfg = {"qa_rewrite_max_attempts": "0"}  # rescue off -> straight to terminal
        if config:
            cfg.update(config)
        state = {
            "platform": FakePlatform(config=cfg),
            "task_id": "task-flag",
            "content": "the body.",
            "title": "T",
            "models_used_by_phase": {},
            "qa_rail_reviews": [
                {"reviewer": "ollama_critic", "approved": False, "score": 55.0,
                 "provider": "ollama", "advisory": False, "feedback": "weak"},
            ],
        }
        state.update(extra)
        return state

    async def test_switch_on_flags_and_continues(self):
        out = await qa_aggregate.run(
            self._reject_state(config={"qa_flag_instead_of_reject": "true"})
        )
        assert out.get("qa_flagged") is True
        assert "_halt" not in out                 # rides the forward edge
        assert out.get("status") != "rejected"    # never discarded
        assert out.get("_goto") == ""             # default forward edge -> seo
        assert out.get("qa_reviews")              # surfaced via compile_meta
        assert out["qa_final_verdict"] == "reject"

    async def test_switch_on_does_no_reject_persist(self, monkeypatch):
        called = {"persist": False}

        async def _spy_persist(*a, **kw):
            called["persist"] = True

        monkeypatch.setattr(
            "poindexter.modules.content.atoms._qa_persist.persist_qa_reject", _spy_persist,
        )
        db = _DB2()
        await qa_aggregate.run(
            self._reject_state(config={"qa_flag_instead_of_reject": "true"},
                               database_service=db)
        )
        assert called["persist"] is False
        # No reject status write either.
        assert not any(c[1].get("status") == "rejected" for c in db.update_task_calls)

    async def test_switch_off_still_discards(self, monkeypatch):
        class _FakePipelineDB:
            def __init__(self, pool): pass
            async def upsert_version(self, task_id, fields): pass

        monkeypatch.setattr("poindexter.services.pipeline_db.PipelineDB", _FakePipelineDB)
        db = _DB2()
        out = await qa_aggregate.run(
            self._reject_state(config={"qa_flag_instead_of_reject": "false"},
                               database_service=db)
        )
        assert out["_halt"] is True
        assert out["status"] == "rejected"
        assert out.get("qa_flagged") is not True
        assert db.update_task_calls[0][1]["status"] == "rejected"

    async def test_switch_on_emits_flagged_surfaced_audit(self):
        state = self._reject_state(config={"qa_flag_instead_of_reject": "true"})
        fake = state["platform"]
        await qa_aggregate.run(state)
        flagged = [w for w in fake.audit.writes_bg if w["event_type"] == "qa_flagged_surfaced"]
        assert len(flagged) == 1
        # qa_pass_completed still fires (the /d/qa-rails denominator).
        passes = [w for w in fake.audit.writes_bg if w["event_type"] == "qa_pass_completed"]
        assert len(passes) == 1

    async def test_switch_on_broadens_rescue_for_programmatic(self):
        # With rescue available (max 1) + switch on, a programmatic veto now
        # DEFERS to qa.rewrite (broaden=True) instead of hard-rejecting.
        out = await qa_aggregate.run(self._reject_state(
            config={"qa_rewrite_max_attempts": "1", "qa_flag_instead_of_reject": "true"},
            qa_rail_reviews=[
                {"reviewer": "programmatic_validator", "approved": False, "score": 0.0,
                 "provider": "programmatic", "advisory": False, "feedback": "fake"},
            ],
        ))
        assert out["_goto"] == "qa_rewrite"
        assert "_halt" not in out


@pytest.mark.unit
class TestQaAggregateDurableApproval:
    """2026-07-03 stale-reclaim incident: a crash between QA approval (node 28)
    and content.persist_task (node ~35) lost the approved draft — the sweep
    cleared the checkpoint and the re-run regenerated from scratch, usually
    worse (last-run-wins). qa.aggregate now persists an approved-draft snapshot
    to pipeline_versions the moment it approves, and stamps every
    qa_pass_completed event with terminal/rescue metadata so rescue passes are
    visible in audit_log."""

    def _approve_state(self, **extra):
        state = {
            "platform": FakePlatform(),
            "task_id": "task-snap",
            "content": "approved body.",
            "title": "The Title",
            "featured_image_url": "https://img/x.png",
            "models_used_by_phase": {"writer": "gemma"},
            "database_service": _DB2(),
            "qa_rail_reviews": [
                {"reviewer": "ollama_critic", "approved": True, "score": 88.0,
                 "provider": "ollama", "advisory": False, "feedback": "solid"},
            ],
        }
        state.update(extra)
        return state

    async def test_terminal_approve_persists_snapshot(self, monkeypatch):
        calls: list[dict] = []

        async def _spy(db, **kw):
            calls.append(kw)

        monkeypatch.setattr(
            "poindexter.modules.content.atoms._qa_persist.persist_qa_approved_snapshot", _spy,
        )
        out = await qa_aggregate.run(self._approve_state())
        assert out["qa_final_verdict"] == "approve"
        assert len(calls) == 1
        assert calls[0]["task_id"] == "task-snap"
        assert calls[0]["content"] == "approved body."
        assert calls[0]["final_score"] == 88.0
        assert calls[0]["featured_image_url"] == "https://img/x.png"

    async def test_snapshot_failure_never_blocks_approve(self, monkeypatch):
        async def _boom(db, **kw):
            raise RuntimeError("version write down")

        monkeypatch.setattr(
            "poindexter.modules.content.atoms._qa_persist.persist_qa_approved_snapshot", _boom,
        )
        out = await qa_aggregate.run(self._approve_state())
        assert out["qa_final_verdict"] == "approve"
        assert "_halt" not in out

    async def test_deferred_rescue_does_not_snapshot(self, monkeypatch):
        calls: list[dict] = []

        async def _spy(db, **kw):
            calls.append(kw)

        monkeypatch.setattr(
            "poindexter.modules.content.atoms._qa_persist.persist_qa_approved_snapshot", _spy,
        )
        out = await qa_aggregate.run(self._approve_state(
            qa_rail_reviews=[
                {"reviewer": "ollama_critic", "approved": False, "score": 55.0,
                 "provider": "ollama", "advisory": False, "feedback": "weak"},
            ],
        ))
        assert out["_goto"] == "qa_rewrite"
        assert calls == []

    async def test_terminal_reject_does_not_snapshot(self, monkeypatch):
        calls: list[dict] = []

        async def _spy(db, **kw):
            calls.append(kw)

        monkeypatch.setattr(
            "poindexter.modules.content.atoms._qa_persist.persist_qa_approved_snapshot", _spy,
        )

        class _FakePipelineDB:
            def __init__(self, pool): pass
            async def upsert_version(self, task_id, fields): pass

        monkeypatch.setattr("poindexter.services.pipeline_db.PipelineDB", _FakePipelineDB)
        out = await qa_aggregate.run(self._approve_state(
            platform=FakePlatform(config={"qa_rewrite_max_attempts": "0"}),
            qa_rail_reviews=[
                {"reviewer": "ollama_critic", "approved": False, "score": 40.0,
                 "provider": "ollama", "advisory": False, "feedback": "bad"},
            ],
        ))
        assert out["_halt"] is True
        assert calls == []

    async def test_kept_qa_approved_outcome_restores_awaiting_approval(self, monkeypatch):
        # persist_qa_reject reports it kept an earlier QA-approved version →
        # the state must reflect awaiting_approval, not rejected, and still halt
        # (continuing the graph would re-persist the worse draft).
        async def _kept(*a, **kw):
            return "kept_qa_approved"

        monkeypatch.setattr(
            "poindexter.modules.content.atoms._qa_persist.persist_qa_reject", _kept,
        )
        out = await qa_aggregate.run(self._approve_state(
            platform=FakePlatform(config={"qa_rewrite_max_attempts": "0"}),
            qa_rail_reviews=[
                {"reviewer": "ollama_critic", "approved": False, "score": 40.0,
                 "provider": "ollama", "advisory": False, "feedback": "bad"},
            ],
        ))
        assert out["_halt"] is True
        assert out["status"] == "awaiting_approval"
        assert "kept" in out["_halt_reason"]

    async def test_terminal_event_carries_rescue_metadata(self):
        fake = FakePlatform()
        out = await qa_aggregate.run(self._approve_state(
            platform=fake, qa_rewrite_attempts=1,
        ))
        assert out["qa_final_verdict"] == "approve"
        passes = [w for w in fake.audit.writes_bg if w["event_type"] == "qa_pass_completed"]
        assert len(passes) == 1
        d = passes[0]["details"]
        assert d["terminal"] is True
        assert d["qa_rewrite_attempts"] == 1
        assert d["rescued"] is True

    async def test_terminal_event_unrescued_run(self):
        fake = FakePlatform()
        await qa_aggregate.run(self._approve_state(platform=fake))
        passes = [w for w in fake.audit.writes_bg if w["event_type"] == "qa_pass_completed"]
        d = passes[0]["details"]
        assert d["terminal"] is True
        assert d["qa_rewrite_attempts"] == 0
        assert d["rescued"] is False


@pytest.mark.unit
class TestQaAggregateAllRailVisibility:
    """glad-labs-stack#2125 — the advisory-rail visibility half.

    #2136 computed ``qa_all_rail_score`` + the per-rail breakdown but left both
    in pipeline state, so neither reached ``audit_log`` and the QA Rails
    dashboard could not read them. These pin the audit-row shape the new
    'Advisory Rails — What the Gate Ignores' panels query.
    """

    @staticmethod
    def _passes(fake: FakePlatform) -> list[dict]:
        return [w for w in fake.audit.writes_bg if w["event_type"] == "qa_pass_completed"]

    async def test_audit_row_carries_all_rail_score_and_counts(self):
        """The gap between final_score (gating rails only) and qa_all_rail_score
        (every rail) is the whole operator-facing signal. It has to be IN the
        row — a number computed and dropped is invisible."""
        fake = FakePlatform()
        state = {
            "platform": fake,
            "task_id": "task-gap",
            "qa_rail_reviews": [
                {"reviewer": "llm_critic", "approved": True, "score": 94.0,
                 "provider": "ollama", "advisory": False, "feedback": "good"},
                # The advisory rail nobody hears — the content_originality:17.6
                # shape observed on a real approved pass.
                {"reviewer": "content_originality", "approved": False, "score": 17.6,
                 "provider": "ollama", "advisory": True, "feedback": "derivative"},
            ],
        }
        out = await qa_aggregate.run(state)
        d = self._passes(fake)[0]["details"]

        assert "qa_all_rail_score" in d
        assert d["advisory_rail_count"] == 1
        assert d["gating_rail_count"] == 1
        # The all-rail score must be dragged DOWN by the advisory rail, i.e.
        # strictly below the gated score. If they were equal the panel would
        # show a permanent zero gap and the feature would be decorative.
        assert d["qa_all_rail_score"] < d["final_score"]
        # ...and the gating decision itself is untouched by any of this.
        assert out["qa_final_verdict"] == "approve"

    async def test_all_rail_score_matches_state_output(self):
        """The audit row and the pipeline-state channel must not drift — they
        are two consumers of one number."""
        fake = FakePlatform()
        state = {
            "platform": fake,
            "task_id": "task-consistent",
            "qa_rail_reviews": [
                {"reviewer": "llm_critic", "approved": True, "score": 88.0,
                 "provider": "ollama", "advisory": False, "feedback": ""},
                {"reviewer": "ragas_eval", "approved": True, "score": 40.0,
                 "provider": "ollama", "advisory": True, "feedback": ""},
            ],
        }
        out = await qa_aggregate.run(state)
        d = self._passes(fake)[0]["details"]
        assert d["qa_all_rail_score"] == pytest.approx(out["qa_all_rail_score"], abs=0.01)

    async def test_counts_are_present_even_with_no_advisory_rails(self):
        """A zero must be written as 0, not omitted — an absent key and a
        genuine zero look identical to a dashboard, and 'no advisory rails ran'
        is a meaningful state."""
        fake = FakePlatform()
        state = {
            "platform": fake,
            "task_id": "task-nogating",
            "qa_rail_reviews": [
                {"reviewer": "llm_critic", "approved": True, "score": 91.0,
                 "provider": "ollama", "advisory": False, "feedback": ""},
            ],
        }
        await qa_aggregate.run(state)
        d = self._passes(fake)[0]["details"]
        assert d["advisory_rail_count"] == 0
        assert d["gating_rail_count"] == 1


@pytest.mark.unit
class TestVetoingRailDragsTheScore:
    """2026-08-20: three flagged drafts sat in the approval queue at Q:95–100
    beside a hard FAIL, because ``aggregate_rail_reviews`` dropped any review
    with score 0 from the gating mean — including the non-advisory rail that
    VETOED at 0/100. A veto's 0 is a verdict, not "didn't run" (a degraded
    rail emits no review at all), so it must count."""

    def test_non_advisory_veto_at_zero_counts_in_gating_mean(self):
        from poindexter.modules.content.atoms._qa_rail_common import aggregate_rail_reviews
        reviews = [
            {"reviewer": "programmatic_validator", "provider": "programmatic",
             "approved": False, "score": 0.0, "advisory": False},
            {"reviewer": "llm_critic", "provider": "ollama",
             "approved": True, "score": 100.0, "advisory": False},
        ]
        out = aggregate_rail_reviews(reviews)
        assert out["approved"] is False
        assert "programmatic_validator" in out["vetoed_by"]
        # The old behaviour promoted 100.0 here.
        assert out["qa_final_score"] < 100.0

    def test_advisory_zero_still_excluded(self):
        from poindexter.modules.content.atoms._qa_rail_common import aggregate_rail_reviews
        reviews = [
            {"reviewer": "deepeval_brand_fabrication", "provider": "deepeval",
             "approved": False, "score": 0.0, "advisory": True},
            {"reviewer": "llm_critic", "provider": "ollama",
             "approved": True, "score": 90.0, "advisory": False},
        ]
        out = aggregate_rail_reviews(reviews)
        assert out["approved"] is True
        assert out["qa_final_score"] == pytest.approx(90.0)

    def test_passing_zero_is_still_treated_as_unscored(self):
        # approved=True with score 0 is the legacy "ran but produced no
        # number" shape — unchanged: it neither vetoes nor drags.
        from poindexter.modules.content.atoms._qa_rail_common import aggregate_rail_reviews
        reviews = [
            {"reviewer": "url_verifier", "provider": "http_head",
             "approved": True, "score": 0.0, "advisory": False},
            {"reviewer": "llm_critic", "provider": "ollama",
             "approved": True, "score": 90.0, "advisory": False},
        ]
        out = aggregate_rail_reviews(reviews)
        assert out["qa_final_score"] == pytest.approx(90.0)


@pytest.mark.unit
@pytest.mark.asyncio
class TestQaAggregateRailReinvoke:
    """poindexter#1012: availability is not a content verdict. When the ONLY
    reject reason is a required rail's absence (zero vetoes, score over
    threshold), the aggregate re-invokes just the absent rail(s) once against
    the unchanged content before going terminal — and a reject that stands
    afterward is emitted as a distinguishable infra finding."""

    def _state(self):
        return {
            "platform": FakePlatform(),
            "database_service": _VacuousDB(),
            "site_config": _FakeSiteConfig(),
            "content": "the draft body",
            "topic": "T",
            # A passing advisory rail puts the score over threshold with zero
            # vetoes; the required topic_delivery is absent.
            "qa_rail_reviews": [
                {"reviewer": "ragas_eval", "approved": True, "score": 90.0,
                 "provider": "ollama", "advisory": True, "feedback": ""},
            ],
        }

    def _patch_gates(self, monkeypatch):
        async def _fake_gate_states(_qa):
            return {"topic_delivery": (True, True), "ragas_eval": (True, False)}

        monkeypatch.setattr(
            "poindexter.modules.content.atoms.qa_aggregate.resolve_gate_states",
            _fake_gate_states,
        )
        monkeypatch.setattr(
            "poindexter.modules.content.multi_model_qa.MultiModelQA.__init__",
            lambda self, **kw: None,
        )

    async def test_recovered_rail_turns_absence_into_approve(self, monkeypatch):
        self._patch_gates(monkeypatch)
        late = [{"reviewer": "topic_delivery", "approved": True, "score": 85.0,
                 "provider": "consistency_gate", "advisory": False,
                 "feedback": "on topic"}]

        async def _fake_rerun(_qa, _gates, _state, missing):
            assert missing == ["topic_delivery"]
            return late

        monkeypatch.setattr(
            "poindexter.modules.content.atoms.qa_aggregate.rerun_missing_rails",
            _fake_rerun,
        )
        out = await qa_aggregate.run(self._state())
        assert out["qa_final_verdict"] == "approve"
        assert "_halt" not in out
        assert not any("missing_required" in v for v in out.get("vetoed_by", []))
        # The late review lands on the durable channel and the operator list.
        assert out.get("qa_rail_reviews") == late
        assert any(r["reviewer"] == "topic_delivery" for r in out["qa_reviews"])

    async def test_still_absent_after_reinvoke_rejects_with_finding(self, monkeypatch):
        self._patch_gates(monkeypatch)

        async def _fake_rerun(_qa, _gates, _state, missing):
            return []

        findings: list = []
        monkeypatch.setattr(
            "poindexter.modules.content.atoms.qa_aggregate.rerun_missing_rails",
            _fake_rerun,
        )
        monkeypatch.setattr(
            "poindexter.modules.content.atoms.qa_aggregate.emit_finding",
            lambda **kw: findings.append(kw),
        )
        out = await qa_aggregate.run(self._state())
        assert out["qa_final_verdict"] == "reject"
        assert any("missing_required:topic_delivery" in v for v in out["vetoed_by"])
        # Proposal 3: the infra-reject is distinguishable from content rejects.
        (f,) = findings
        assert f["kind"] == "qa_required_rail_unavailable"
        assert f["severity"] == "warning"
        assert "topic_delivery" in f["title"]

    async def test_late_review_veto_is_a_content_verdict_not_missing(self, monkeypatch):
        """The retry recovers the rail's VERDICT — a late hard veto rejects on
        the merits (no missing_required marker, no infra finding)."""
        self._patch_gates(monkeypatch)
        late = [{"reviewer": "topic_delivery", "approved": False, "score": 20.0,
                 "provider": "consistency_gate", "advisory": False,
                 "feedback": "bait and switch"}]

        async def _fake_rerun(_qa, _gates, _state, missing):
            return late

        findings: list = []
        monkeypatch.setattr(
            "poindexter.modules.content.atoms.qa_aggregate.rerun_missing_rails",
            _fake_rerun,
        )
        monkeypatch.setattr(
            "poindexter.modules.content.atoms.qa_aggregate.emit_finding",
            lambda **kw: findings.append(kw),
        )
        out = await qa_aggregate.run(self._state())
        assert out["qa_final_verdict"] == "reject"
        assert not any("missing_required" in v for v in out.get("vetoed_by", []))
        assert findings == []
