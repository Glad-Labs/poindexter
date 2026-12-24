"""image_fanout — graphs, winner selection, judge fail-soft, outcome rows.

Everything HTTP/GPU is mocked: candidate renders patch ``_render_via_comfy``,
the judge patches ``_score_candidate``, and the gpu unload rung is stubbed —
on the operator-box CI runner a real :8188/:9836 is reachable, so an
unmocked path here would silently exercise live services (the known
silent-test-network-hazard shape).
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from poindexter.services import image_fanout
from poindexter.services.image_fanout import (
    _COMFY_CANDIDATES,
    FanoutCandidate,
    _build_candidate_graph,
    _candidate_dimensions,
    _parse_score,
    _pick_winner,
    fanout_enabled,
    klein_graph,
    qwen_graph,
    run_featured_fanout,
    schnell_graph,
)
from tests.unit._nonempty import nonempty


class _FakeSiteConfig:
    def __init__(self, values: dict | None = None) -> None:
        self._values = values or {}

    def get(self, key, default=None):
        val = self._values.get(key)
        return default if val in (None, "") else val


class TestGraphs:
    def test_schnell_shape(self):
        g = schnell_graph(
            prompt="a console", seed=7, width=1024, height=1024,
            ckpt="s.safetensors", steps=4, cfg=1.0,
        )
        assert g["1"]["inputs"]["ckpt_name"] == "s.safetensors"
        # Positive prompt carries the textless clause; negative is empty
        # (schnell ignores negative guidance at cfg 1).
        assert "a console" in g["2"]["inputs"]["text"]
        assert "no text" in g["2"]["inputs"]["text"]
        assert g["3"]["inputs"]["text"] == ""
        assert g["5"]["inputs"]["steps"] == 4
        assert g["5"]["inputs"]["cfg"] == 1.0
        # VAE comes from the checkpoint bundle, not a separate loader.
        assert g["6"]["inputs"]["vae"] == ["1", 2]

    def test_qwen_shape(self):
        g = qwen_graph(
            prompt="a console", negative="ugly", seed=7,
            width=1024, height=1024, steps=20, cfg=2.5, shift=3.1,
        )
        assert g["4"]["class_type"] == "ModelSamplingAuraFlow"
        assert g["4"]["inputs"]["shift"] == 3.1
        # The KSampler must read the shift-wrapped model, not the bare UNET.
        assert g["8"]["inputs"]["model"] == ["4", 0]
        assert g["6"]["inputs"]["text"] == "ugly"
        assert g["2"]["inputs"]["type"] == "qwen_image"

    def test_klein_shape(self):
        g = klein_graph(
            prompt="a console", seed=7, width=1024, height=1024,
            model="k.safetensors", text_encoder="q3.safetensors",
            vae="v.safetensors", steps=4, cfg=1.0,
        )
        assert g["1"]["inputs"]["unet_name"] == "k.safetensors"
        # FLUX.2's text encoder is its own file loaded as type "flux2" —
        # not the checkpoint-bundled CLIP schnell uses.
        assert g["2"]["inputs"]["type"] == "flux2"
        assert g["2"]["inputs"]["clip_name"] == "q3.safetensors"
        assert "a console" in g["4"]["inputs"]["text"]
        assert "no text" in g["4"]["inputs"]["text"]
        # Negative = zeroed positive, NOT a second (8GB-encoder) text pass.
        assert g["5"]["class_type"] == "ConditioningZeroOut"
        assert g["5"]["inputs"]["conditioning"] == ["4", 0]
        assert g["6"]["inputs"]["negative"] == ["5", 0]
        assert g["6"]["inputs"]["cfg"] == 1.0
        # Sampling is the SamplerCustomAdvanced path: Flux2Scheduler emits
        # the sigmas, so steps/resolution live there and NOT on a KSampler.
        assert g["8"]["class_type"] == "Flux2Scheduler"
        assert g["8"]["inputs"]["steps"] == 4
        assert g["8"]["inputs"]["width"] == 1024
        assert g["11"]["inputs"]["sigmas"] == ["8", 0]
        assert g["11"]["inputs"]["guider"] == ["6", 0]
        assert g["10"]["class_type"] == "EmptyFlux2LatentImage"
        # Decode reads the sampler's slot 0, and the VAE is its own loader.
        assert g["12"]["inputs"]["samples"] == ["11", 0]
        assert g["12"]["inputs"]["vae"] == ["3", 0]
        assert not any(
            n["class_type"] == "KSampler" for n in g.values()
        ), "FLUX.2 cannot sample through KSampler — it needs SIGMAS"

    def test_every_comfy_candidate_builds_a_graph(self):
        """The wanted-filter and the graph dispatch are two places that must
        agree. A name in ``_COMFY_CANDIDATES`` with no builder branch would
        be silently skipped at render time (``graph is None`` → ``continue``),
        so the candidate would just never appear — no error, no audit row."""
        for name in nonempty(_COMFY_CANDIDATES, "_COMFY_CANDIDATES"):
            g = _build_candidate_graph(
                name, prompt="p", negative="n", seed=1,
                site_config=_FakeSiteConfig(),
            )
            assert g is not None, f"{name} has no graph builder"
            assert any(
                n["class_type"] == "SaveImage" for n in g.values()
            ), f"{name} graph never saves an image"

    def test_default_candidates_are_all_renderable(self):
        """Every name in the shipped default list is either the
        stage-rendered zimage or has a ComfyUI builder — a typo'd default
        would drop a candidate silently."""
        from poindexter.services.image_fanout import _DEFAULT_CANDIDATES, _DEFAULT_PRIORITY

        wanted = [n.strip() for n in _DEFAULT_CANDIDATES.split(",")]
        assert set(wanted) <= {"zimage", *_COMFY_CANDIDATES}
        # Priority must cover every candidate, or an unlisted one ranks last
        # on ties and in the judge-down fall-open.
        assert set(wanted) == {n.strip() for n in _DEFAULT_PRIORITY.split(",")}
        assert wanted[0] == "zimage", "judge-down must reproduce production"


class TestCandidateDimensions:
    """Per-candidate render size, falling back to the global."""

    def test_inherits_global_when_unset(self):
        sc = _FakeSiteConfig({
            "image_fanout_width": "1152", "image_fanout_height": "640"})
        for name in nonempty(_COMFY_CANDIDATES, "_COMFY_CANDIDATES"):
            assert _candidate_dimensions(name, sc) == (1152, 640)

    def test_empty_string_inherits(self):
        """'' is the app_settings convention for unset — it must inherit, not
        parse as 0 and render a zero-size latent."""
        sc = _FakeSiteConfig({
            "image_fanout_width": "1024", "image_fanout_height": "1024",
            "image_fanout_qwen_width": "", "image_fanout_qwen_height": "",
        })
        assert _candidate_dimensions("qwen", sc) == (1024, 1024)

    def test_per_candidate_overrides_global(self):
        sc = _FakeSiteConfig({
            "image_fanout_width": "1024", "image_fanout_height": "1024",
            "image_fanout_qwen_width": "1328",
            "image_fanout_qwen_height": "1328",
        })
        assert _candidate_dimensions("qwen", sc) == (1328, 1328)
        # ...and only for that candidate.
        assert _candidate_dimensions("schnell", sc) == (1024, 1024)

    def test_override_reaches_the_built_graph(self):
        """The knob is worthless if it stops at the resolver."""
        sc = _FakeSiteConfig({
            "image_fanout_qwen_width": "1328",
            "image_fanout_qwen_height": "1328",
            "image_fanout_klein_width": "768",
            "image_fanout_klein_height": "768",
        })
        q = _build_candidate_graph(
            "qwen", prompt="p", negative="n", seed=1, site_config=sc)
        assert q["7"]["inputs"]["width"] == 1328
        k = _build_candidate_graph(
            "klein", prompt="p", negative="n", seed=1, site_config=sc)
        # klein sizes BOTH the latent and the sigma schedule — Flux2Scheduler
        # is resolution-aware, so a missed one silently mis-shifts the render.
        assert k["10"]["inputs"]["width"] == 768
        assert k["8"]["inputs"]["width"] == 768

    def test_defaults_are_1024_with_no_config(self):
        assert _candidate_dimensions("schnell", None) == (1024, 1024)


class TestParseScore:
    def test_plain_json(self):
        assert _parse_score('{"score": 82, "reason": "clean"}') == (82.0, "clean")

    def test_fenced_json(self):
        s, r = _parse_score('```json\n{"score": 40, "reason": "text"}\n```')
        assert s == 40.0

    def test_garbage_is_none(self):
        s, r = _parse_score("I think this image is nice")
        assert s is None

    def test_empty_is_reported_as_empty_not_unparseable(self):
        """An empty completion and a malformed one are different failures and
        must not share a label. qwen3-vl burns the whole budget in its
        reasoning channel and returns empty content; calling that
        "unparseable" sent a real investigation hunting a parser bug that did
        not exist (31 of the first 115 candidate scores).
        """
        for blank in ("", "   ", "\n\t "):
            score, reason = _parse_score(blank)
            assert score is None
            assert "empty" in reason
            assert "unparseable" not in reason

    def test_malformed_still_reads_as_unparseable(self):
        _, reason = _parse_score("I think this image is nice")
        assert "unparseable" in reason


class TestPickWinner:
    def _c(self, name, score):
        return FanoutCandidate(name=name, path=f"/tmp/{name}.png", score=score)

    def test_argmax_wins(self):
        cands = [self._c("zimage", 60.0), self._c("qwen", 85.0)]
        assert _pick_winner(cands, ["zimage", "schnell", "qwen"]).name == "qwen"

    def test_tie_resolves_by_priority(self):
        cands = [self._c("qwen", 80.0), self._c("zimage", 80.0)]
        assert _pick_winner(cands, ["zimage", "schnell", "qwen"]).name == "zimage"

    def test_all_none_falls_open_to_priority(self):
        # Judge down → today's production model ships, exactly as before.
        cands = [self._c("qwen", None), self._c("zimage", None)]
        assert _pick_winner(cands, ["zimage", "schnell", "qwen"]).name == "zimage"

    def test_scored_beats_unscored(self):
        cands = [self._c("zimage", None), self._c("schnell", 30.0)]
        assert _pick_winner(cands, ["zimage", "schnell", "qwen"]).name == "schnell"

    def test_unknown_name_ranks_last(self):
        cands = [self._c("mystery", None), self._c("zimage", None)]
        assert _pick_winner(cands, ["zimage"]).name == "zimage"


class TestFanoutEnabled:
    def test_default_off(self):
        assert fanout_enabled(_FakeSiteConfig()) is False

    def test_string_true(self):
        assert fanout_enabled(
            _FakeSiteConfig({"image_fanout_enabled": "true"})) is True

    def test_none_site_config_off(self):
        assert fanout_enabled(None) is False


def _pool():
    pool = AsyncMock()
    pool.execute = AsyncMock()
    return pool


def _sc(**over):
    base = {"image_fanout_enabled": "true"}
    base.update(over)
    return _FakeSiteConfig(base)


@pytest.fixture(autouse=True)
def _no_live_object_store():
    """Candidate retention uploads to the object store, so this module now has
    a THIRD live-service edge alongside :8188/:9836 (see the module docstring).
    Stub it for every test by default — on a credentialed operator box a unit
    run would otherwise write real objects. Retention tests re-patch locally;
    the innermost patch wins, same idiom as the gpu rungs.
    """
    with patch("poindexter.services.r2_upload_service.R2UploadService.upload_to_r2",
               AsyncMock(return_value=None)):
        yield


@pytest.fixture
def zimage_file(tmp_path):
    f = tmp_path / "zimage.png"
    f.write_bytes(b"PNG")
    return str(f)


@pytest.fixture
def no_gpu_unload():
    # Stubs BOTH gpu rungs the fan-out touches. The post-fanout comfyui free
    # (2026-08-24 fix) otherwise fires a REAL GET /queue at the live sidecar
    # on the operator-box runner — the egress guard (poindexter#1011) caught
    # exactly that when this fixture only stubbed image-gen. Tests asserting
    # either rung re-patch locally; the innermost patch wins.
    with patch("poindexter.services.gpu_scheduler.gpu._unload_image_gen", AsyncMock()) as m, \
         patch("poindexter.services.gpu_scheduler.gpu._unload_comfyui", AsyncMock()):
        yield m


class TestRunFeaturedFanout:
    @pytest.mark.asyncio
    async def test_no_candidates_returns_none(self, no_gpu_unload):
        async def no_render(name, graph, **kw):
            return None, {"failure": "down"}

        with patch.object(image_fanout, "_render_via_comfy", no_render):
            out = await run_featured_fanout(
                prompt="p", negative="n", zimage_path=None, zimage_meta=None,
                site_config=_sc(), pool=_pool(), task_id="t1",
            )
        assert out is None

    @pytest.mark.asyncio
    async def test_zimage_only_wins_without_judging(
        self, zimage_file, no_gpu_unload,
    ):
        """Comfy candidates all fail → single candidate → no judge calls,
        zimage ships (current behaviour preserved under partial outage)."""
        async def no_render(name, graph, **kw):
            return None, {"failure": "down"}

        judge = AsyncMock()
        pool = _pool()
        with patch.object(image_fanout, "_render_via_comfy", no_render), \
             patch.object(image_fanout, "_score_candidate", judge):
            out = await run_featured_fanout(
                prompt="p", negative="n", zimage_path=zimage_file,
                zimage_meta={"model": "z_image_turbo"},
                site_config=_sc(), pool=pool, task_id="t1",
            )
        assert out is not None
        path, meta = out
        assert path == zimage_file
        assert meta["fanout"]["winner"] == "zimage"
        judge.assert_not_awaited()
        pool.execute.assert_awaited_once()  # outcome row still recorded

    @pytest.mark.asyncio
    async def test_judged_winner_ships_and_outcome_row_written(
        self, zimage_file, tmp_path, no_gpu_unload,
    ):
        qwen_file = tmp_path / "qwen.png"
        qwen_file.write_bytes(b"PNG2")

        async def render(name, graph, **kw):
            if name == "qwen":
                return str(qwen_file), {"model": "qwen", "elapsed_s": 24.0}
            return None, {"failure": "skip"}

        async def score(candidate, **kw):
            candidate.score = 90.0 if candidate.name == "qwen" else 55.0
            candidate.reason = "judged"

        pool = _pool()
        with patch.object(image_fanout, "_render_via_comfy", render), \
             patch.object(image_fanout, "_score_candidate", score):
            out = await run_featured_fanout(
                prompt="brief text", negative="n", zimage_path=zimage_file,
                zimage_meta={}, site_config=_sc(), pool=pool, task_id="t1",
            )
        assert out is not None
        path, meta = out
        assert path == str(qwen_file)
        assert meta["fanout"]["winner"] == "qwen"
        assert meta["fanout"]["judge_ran"] is True
        assert meta["fanout"]["scores"]["zimage"] == 55.0

        row = pool.execute.await_args
        assert row.args[1] == "image_fanout_judged"
        details = json.loads(row.args[4])
        assert details["winner"] == "qwen"
        assert {c["name"] for c in details["candidates"]} == {"zimage", "qwen"}

    @pytest.mark.asyncio
    async def test_judge_down_falls_open_to_priority(
        self, zimage_file, tmp_path, no_gpu_unload,
    ):
        schnell_file = tmp_path / "schnell.png"
        schnell_file.write_bytes(b"PNG3")

        async def render(name, graph, **kw):
            if name == "schnell":
                return str(schnell_file), {"model": "schnell"}
            return None, {"failure": "skip"}

        async def score(candidate, **kw):
            candidate.reason = "judge call failed"  # score stays None

        with patch.object(image_fanout, "_render_via_comfy", render), \
             patch.object(image_fanout, "_score_candidate", score):
            out = await run_featured_fanout(
                prompt="p", negative="n", zimage_path=zimage_file,
                zimage_meta={}, site_config=_sc(), pool=_pool(), task_id="t1",
            )
        assert out is not None
        _, meta = out
        # Priority default is zimage-first: a downed judge reproduces
        # today's single-model behaviour.
        assert meta["fanout"]["winner"] == "zimage"
        assert meta["fanout"]["judge_ran"] is False

    @pytest.mark.asyncio
    async def test_image_gen_unloaded_before_comfy_candidates(
        self, zimage_file, no_gpu_unload,
    ):
        async def no_render(name, graph, **kw):
            return None, {"failure": "down"}

        with patch.object(image_fanout, "_render_via_comfy", no_render):
            await run_featured_fanout(
                prompt="p", negative="n", zimage_path=zimage_file,
                zimage_meta={}, site_config=_sc(), pool=_pool(), task_id="t1",
            )
        no_gpu_unload.assert_awaited_once_with(hard=True)

    @pytest.mark.asyncio
    async def test_klein_renders_and_can_win(
        self, zimage_file, tmp_path, no_gpu_unload,
    ):
        """klein is reachable end-to-end on the default candidate list, and
        its render order sits between schnell and qwen (ascending VRAM)."""
        klein_file = tmp_path / "klein.png"
        klein_file.write_bytes(b"PNG4")
        rendered: list[str] = []

        async def render(name, graph, **kw):
            rendered.append(name)
            if name == "klein":
                return str(klein_file), {"model": "klein", "elapsed_s": 1.0}
            return None, {"failure": "skip"}

        async def score(candidate, **kw):
            candidate.score = 95.0 if candidate.name == "klein" else 50.0

        pool = _pool()
        with patch.object(image_fanout, "_render_via_comfy", render), \
             patch.object(image_fanout, "_score_candidate", score):
            out = await run_featured_fanout(
                prompt="p", negative="n", zimage_path=zimage_file,
                zimage_meta={}, site_config=_sc(), pool=pool, task_id="t1",
            )
        assert out is not None
        path, meta = out
        assert path == str(klein_file)
        assert meta["fanout"]["winner"] == "klein"
        assert rendered == ["schnell", "klein", "qwen"]
        details = json.loads(pool.execute.await_args.args[4])
        assert {c["name"] for c in details["candidates"]} == {"zimage", "klein"}

    @pytest.mark.asyncio
    async def test_outcome_row_records_per_candidate_resolution(
        self, zimage_file, tmp_path, no_gpu_unload,
    ):
        """Resolution is a confound the Phase-2 router has to be able to see:
        without it in the row, retuning a candidate's size splits the dataset
        into before/after halves that read identically."""
        f = tmp_path / "q.png"
        f.write_bytes(b"PNG")

        async def render(name, graph, **kw):
            if name == "qwen":
                return str(f), {"model": "qwen", "elapsed_s": 1.0}
            return None, {"failure": "skip"}

        pool = _pool()
        with patch.object(image_fanout, "_render_via_comfy", render), \
             patch.object(image_fanout, "_score_candidate", AsyncMock()):
            await run_featured_fanout(
                prompt="p", negative="n", zimage_path=zimage_file,
                zimage_meta={},
                site_config=_sc(image_fanout_qwen_width="1328",
                                image_fanout_qwen_height="1328"),
                pool=pool, task_id="t1",
            )
        details = json.loads(pool.execute.await_args.args[4])
        by_name = {c["name"]: c for c in details["candidates"]}
        assert (by_name["qwen"]["width"], by_name["qwen"]["height"]) == (1328, 1328)
        # zimage is rendered by the stage, not sized here, so it carries no
        # dimensions rather than a fabricated global that would misattribute
        # its size. The row omits the key entirely — validate_event_details
        # dumps with exclude_none, the same reason zimage has no elapsed_s.
        assert "width" not in by_name["zimage"]

    @pytest.mark.asyncio
    async def test_candidates_setting_filters(self, zimage_file, no_gpu_unload):
        """candidates='zimage' → no comfy renders, no unload needed."""
        render = AsyncMock()
        with patch.object(image_fanout, "_render_via_comfy", render):
            out = await run_featured_fanout(
                prompt="p", negative="n", zimage_path=zimage_file,
                zimage_meta={},
                site_config=_sc(image_fanout_candidates="zimage"),
                pool=_pool(), task_id="t1",
            )
        assert out is not None
        render.assert_not_awaited()
        no_gpu_unload.assert_not_awaited()


class TestAuditSchema:
    def test_registered_and_validates_producer_shape(self):
        from poindexter.services.audit_event_schemas import (
            EVENT_SCHEMAS,
            validate_event_details,
        )

        assert "image_fanout_judged" in EVENT_SCHEMAS
        out = validate_event_details("image_fanout_judged", {
            "winner": "qwen",
            "judge_ran": True,
            "brief": "b",
            "candidates": [
                {"name": "qwen", "score": 90.0, "reason": "r", "elapsed_s": 24.0},
                {"name": "zimage", "score": None, "reason": "", "elapsed_s": None},
            ],
        })
        assert out["winner"] == "qwen"


class TestVramFixAndDatasetCompleteness:
    """2026-08-24 fixes: post-fanout ComfyUI free (the 8-day silent-503
    starvation), judge token budget as a setting, and zimage-absence reasons
    in the audit row (24/32 early rows recorded absence with no why)."""

    @pytest.mark.asyncio
    async def test_comfy_freed_after_fanout_with_comfy_candidates(
        self, zimage_file, tmp_path, no_gpu_unload,
    ):
        qwen_file = tmp_path / "q.png"
        qwen_file.write_bytes(b"P")

        async def render(name, graph, **kw):
            return (str(qwen_file), {"model": name}) if name == "qwen" \
                else (None, {"failure": "skip"})

        async def score(candidate, **kw):
            candidate.score = 50.0

        free = AsyncMock()
        with patch.object(image_fanout, "_render_via_comfy", render), \
             patch.object(image_fanout, "_score_candidate", score), \
             patch("poindexter.services.gpu_scheduler.gpu._unload_comfyui", free):
            out = await run_featured_fanout(
                prompt="p", negative="n", zimage_path=zimage_file,
                zimage_meta={}, site_config=_sc(), pool=_pool(), task_id="t",
            )
        assert out is not None
        free.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_no_comfy_candidates_no_free(self, zimage_file, no_gpu_unload):
        free = AsyncMock()
        with patch("poindexter.services.gpu_scheduler.gpu._unload_comfyui", free):
            await run_featured_fanout(
                prompt="p", negative="n", zimage_path=zimage_file,
                zimage_meta={},
                site_config=_sc(image_fanout_candidates="zimage"),
                pool=_pool(), task_id="t",
            )
        free.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_zimage_absence_reason_recorded(
        self, tmp_path, no_gpu_unload,
    ):
        schnell_file = tmp_path / "s.png"
        schnell_file.write_bytes(b"P")

        async def render(name, graph, **kw):
            return (str(schnell_file), {"model": name}) if name == "schnell" \
                else (None, {"failure": "skip"})

        pool = _pool()
        with patch.object(image_fanout, "_render_via_comfy", render), \
             patch("poindexter.services.gpu_scheduler.gpu._unload_comfyui", AsyncMock()):
            await run_featured_fanout(
                prompt="p", negative="n", zimage_path=None,
                zimage_meta={"transient": True, "failure": "HTTP 503"},
                site_config=_sc(), pool=pool, task_id="t",
            )
        details = json.loads(pool.execute.await_args.args[4])
        assert details["zimage_absent_reason"] == "HTTP 503"

    @pytest.mark.asyncio
    async def test_zimage_deselected_records_not_in_candidates(
        self, tmp_path, no_gpu_unload,
    ):
        """A zimage-less row NEVER carries an empty reason.

        Deselecting zimage is the one absence that used to fall through
        silently, and silence reads identically to a producer bug — the
        08-27 unexplained row cost a round of forensics to rule out as a
        starvation before the candidate list explained it.
        """
        for name in ("schnell", "klein"):
            (tmp_path / f"{name}.png").write_bytes(b"P")

        async def render(name, graph, **kw):
            return str(tmp_path / f"{name}.png"), {"model": name}

        async def score(candidate, **kw):
            candidate.score = 50.0

        pool = _pool()
        with patch.object(image_fanout, "_render_via_comfy", render), \
             patch.object(image_fanout, "_score_candidate", score), \
             patch("poindexter.services.gpu_scheduler.gpu._unload_comfyui", AsyncMock()):
            await run_featured_fanout(
                prompt="p", negative="n", zimage_path=None, zimage_meta=None,
                site_config=_sc(image_fanout_candidates="schnell,klein"),
                pool=pool, task_id="t",
            )
        details = json.loads(pool.execute.await_args.args[4])
        assert details["zimage_absent_reason"] == "not in candidates"
        assert not any(c["name"] == "zimage" for c in details["candidates"])

    @pytest.mark.asyncio
    async def test_judge_token_budget_reads_setting(self, tmp_path):
        cand = FanoutCandidate(name="qwen", path=str(tmp_path / "c.png"))
        (tmp_path / "c.png").write_bytes(b"P")
        captured = {}

        async def fake_dispatch(pool, messages, model, **kw):
            captured.update(kw)
            return MagicMock(text='{"score": 70, "reason": "ok"}')

        prompt_mgr = MagicMock()
        prompt_mgr.get_prompt = MagicMock(return_value="judge prompt")
        with patch("poindexter.services.llm_providers.dispatcher.dispatch_complete",
                   fake_dispatch), \
             patch("poindexter.services.prompt_manager.get_prompt_manager",
                   MagicMock(return_value=prompt_mgr)):
            await image_fanout._score_candidate(
                cand, brief="b",
                site_config=_FakeSiteConfig({
                    # NON-thinking vision model: the configured base is the
                    # budget. A thinking model is lifted instead — see
                    # TestJudgeThinkingBudget below.
                    "qa_vision_model": "llava:13b",
                    "image_fanout_judge_max_tokens": "3000",
                }),
                pool=MagicMock(),
            )
        assert captured["max_tokens"] == 3000
        assert cand.score == 70.0


class TestJudgeThinkingBudget:
    """qwen3-vl's reasoning channel shares max_tokens with the JSON answer and
    returns EMPTY content when it loses that race — the same failure, model and
    fix as multi_model_qa._maybe_bump_vision_thinking_budget, which the fan-out
    judge never inherited. 31/115 live scores were lost this way.
    """

    def test_thinking_model_is_lifted_to_the_thinking_budget(self):
        assert image_fanout._judge_token_budget(
            "ollama/qwen3-vl:30b", 2048, _FakeSiteConfig({})) == 8000

    def test_non_thinking_model_keeps_the_base(self):
        assert image_fanout._judge_token_budget(
            "llava:13b", 2048, _FakeSiteConfig({})) == 2048

    def test_lift_never_lowers_a_larger_base(self):
        """max(), not assignment — an operator who raised the floor above the
        thinking budget keeps their value."""
        assert image_fanout._judge_token_budget(
            "ollama/qwen3-vl:30b", 12000, _FakeSiteConfig({})) == 12000

    def test_thinking_budget_is_db_configurable(self):
        sc = _FakeSiteConfig({"qa_vision_thinking_num_predict": "5000"})
        assert image_fanout._judge_token_budget(
            "ollama/qwen3-vl:30b", 2048, sc) == 5000

    def test_registry_failure_falls_back_to_base(self):
        with patch("poindexter.services.llm_providers.thinking_models.is_thinking_model",
                   side_effect=RuntimeError("registry down")):
            assert image_fanout._judge_token_budget(
                "ollama/qwen3-vl:30b", 2048, _FakeSiteConfig({})) == 2048


class TestCandidateRetention:
    """Without retention the fan-out is unauditable by construction: losing
    candidates are temp files nothing references, so a judged score cannot be
    checked against the image it describes — which is what blocked calibrating
    the judge across the first 48 rows.
    """

    @pytest.mark.asyncio
    async def test_uploads_every_candidate_and_records_the_url(self, tmp_path):
        a, b = tmp_path / "a.png", tmp_path / "b.png"
        a.write_bytes(b"A")
        b.write_bytes(b"B")
        cands = [FanoutCandidate(name="schnell", path=str(a)),
                 FanoutCandidate(name="klein", path=str(b))]
        seen = []

        async def fake_upload(self, local_path, key, content_type=None):
            seen.append(key)
            return f"https://cdn.example/{key}"

        with patch("poindexter.services.r2_upload_service.R2UploadService.upload_to_r2",
                   fake_upload):
            await image_fanout._retain_candidates(
                cands, task_id="t42", site_config=_sc())

        assert [c.meta["url"] for c in cands] == [
            "https://cdn.example/" + k for k in seen]
        # Keyed by task so a row's images are findable, and by day so age
        # pruning stays a list_keys away.
        assert all("t42" in k for k in seen)
        assert any("schnell" in k for k in seen)
        # Distinct per candidate, and never a bare name a re-run could clobber.
        assert len(set(seen)) == len(seen)
        assert not any(k.endswith("/schnell.png") for k in seen)

    @pytest.mark.asyncio
    async def test_disabled_setting_skips_upload(self, tmp_path):
        f = tmp_path / "a.png"
        f.write_bytes(b"A")
        cand = FanoutCandidate(name="schnell", path=str(f))
        upload = AsyncMock(return_value="https://cdn.example/x")
        with patch("poindexter.services.r2_upload_service.R2UploadService.upload_to_r2",
                   upload):
            await image_fanout._retain_candidates(
                [cand], task_id="t",
                site_config=_sc(image_fanout_retain_candidates="false"))
        upload.assert_not_awaited()
        assert "url" not in cand.meta

    @pytest.mark.asyncio
    async def test_upload_failure_is_soft(self, tmp_path):
        """A retention miss costs the audit trail, never the image."""
        f = tmp_path / "a.png"
        f.write_bytes(b"A")
        cand = FanoutCandidate(name="schnell", path=str(f))
        with patch("poindexter.services.r2_upload_service.R2UploadService.upload_to_r2",
                   AsyncMock(side_effect=RuntimeError("object store down"))):
            await image_fanout._retain_candidates(
                [cand], task_id="t", site_config=_sc())
        assert "url" not in cand.meta

    @pytest.mark.asyncio
    async def test_url_reaches_the_outcome_row(
        self, zimage_file, no_gpu_unload,
    ):
        async def no_render(name, graph, **kw):
            return None, {"failure": "skip"}

        async def fake_upload(self, local_path, key, content_type=None):
            return "https://cdn.example/" + key

        pool = _pool()
        with patch.object(image_fanout, "_render_via_comfy", no_render), \
             patch.object(image_fanout, "_score_candidate", AsyncMock()), \
             patch("poindexter.services.r2_upload_service.R2UploadService.upload_to_r2",
                   fake_upload):
            await run_featured_fanout(
                prompt="p", negative="n", zimage_path=zimage_file,
                zimage_meta={"model": "z_image_turbo"},
                site_config=_sc(), pool=pool, task_id="t9",
            )
        details = json.loads(pool.execute.await_args.args[4])
        entry = details["candidates"][0]
        assert entry["name"] == "zimage"
        assert entry["url"].startswith("https://cdn.example/")

    @pytest.mark.asyncio
    async def test_row_omits_url_when_retention_is_off(
        self, zimage_file, no_gpu_unload,
    ):
        """exclude_none: an absent image reference is absent, not null — same
        contract as the stage-rendered zimage's missing elapsed_s."""
        async def no_render(name, graph, **kw):
            return None, {"failure": "skip"}

        pool = _pool()
        with patch.object(image_fanout, "_render_via_comfy", no_render), \
             patch.object(image_fanout, "_score_candidate", AsyncMock()):
            await run_featured_fanout(
                prompt="p", negative="n", zimage_path=zimage_file,
                zimage_meta={"model": "z_image_turbo"},
                site_config=_sc(image_fanout_retain_candidates="false"),
                pool=pool, task_id="t9",
            )
        details = json.loads(pool.execute.await_args.args[4])
        assert "url" not in details["candidates"][0]


class TestJudgeModelPin:
    """The judge had no model pin and read ``qa_vision_model`` — the setting
    the ARTICLE vision rail is tuned on. Repointing that key for `qa.vision`
    (2026-09-09 14:21) silently changed the model generating the Phase-2
    router's training data, mid-calibration, and the rows carried no marker
    of it. These pin the seam and the marker.
    """

    def test_falls_back_to_qa_vision_model(self):
        """Backcompat: an install that never sets the pin judges with exactly
        the model it judges with today."""
        assert image_fanout.resolve_judge_model(
            _FakeSiteConfig({"qa_vision_model": "ollama/qwen3-vl:30b"}),
        ) == "ollama/qwen3-vl:30b"

    def test_pin_wins_over_qa_vision_model(self):
        assert image_fanout.resolve_judge_model(_FakeSiteConfig({
            "qa_vision_model": "ollama/qwen3-vl:30b-a3b-instruct",
            "image_fanout_judge_model": "ollama/llava:34b",
        })) == "ollama/llava:34b"

    def test_blank_pin_is_not_a_model(self):
        """An empty string is the documented 'unset', not a model name — a
        whitespace value must not dispatch against ''."""
        assert image_fanout.resolve_judge_model(_FakeSiteConfig({
            "qa_vision_model": "ollama/qwen3-vl:30b",
            "image_fanout_judge_model": "   ",
        })) == "ollama/qwen3-vl:30b"

    @pytest.mark.asyncio
    async def test_pinned_model_is_the_one_dispatched(self, tmp_path):
        cand = FanoutCandidate(name="qwen", path=str(tmp_path / "c.png"))
        (tmp_path / "c.png").write_bytes(b"P")
        seen = {}

        async def fake_dispatch(pool, messages, model, **kw):
            seen["model"] = model
            return MagicMock(text='{"score": 70, "reason": "ok"}')

        prompt_mgr = MagicMock()
        prompt_mgr.get_prompt = MagicMock(return_value="judge prompt")
        with patch("poindexter.services.llm_providers.dispatcher.dispatch_complete",
                   fake_dispatch), \
             patch("poindexter.services.prompt_manager.get_prompt_manager",
                   MagicMock(return_value=prompt_mgr)):
            await image_fanout._score_candidate(
                cand, brief="b",
                site_config=_FakeSiteConfig({
                    "qa_vision_model": "llava:13b",
                    "image_fanout_judge_model": "llava:34b",
                }),
                pool=MagicMock(),
            )
        assert seen["model"] == "llava:34b"
        assert cand.meta["judge_model"] == "llava:34b"

    @pytest.mark.asyncio
    async def test_model_is_stamped_even_when_the_judge_call_fails(
        self, tmp_path,
    ):
        """A failed judge call is still evidence ABOUT that model. Recording
        the model only on success would hide exactly the failures worth
        attributing to it."""
        cand = FanoutCandidate(name="qwen", path=str(tmp_path / "c.png"))
        (tmp_path / "c.png").write_bytes(b"P")

        async def boom(*a, **kw):
            raise RuntimeError("judge exploded")

        prompt_mgr = MagicMock()
        prompt_mgr.get_prompt = MagicMock(return_value="judge prompt")
        with patch("poindexter.services.llm_providers.dispatcher.dispatch_complete",
                   boom), \
             patch("poindexter.services.prompt_manager.get_prompt_manager",
                   MagicMock(return_value=prompt_mgr)):
            await image_fanout._score_candidate(
                cand, brief="b",
                site_config=_FakeSiteConfig({"qa_vision_model": "llava:13b"}),
                pool=MagicMock(),
            )
        assert cand.score is None
        assert cand.meta["judge_model"] == "llava:13b"

    @pytest.mark.asyncio
    async def test_judge_model_reaches_the_outcome_row(
        self, zimage_file, no_gpu_unload,
    ):
        """The marker has to land in the DATASET. Reconstructing a regime
        boundary from app_settings.updated_at after the fact is how the
        2026-09-09 swap was found — months late."""
        async def render(name, graph, **kw):
            return f"/tmp/{name}.png", {"elapsed_s": 1.0}

        async def score(c, **kw):
            c.score = 90.0
            c.meta["judge_model"] = "ollama/qwen3-vl:30b-a3b-instruct"

        pool = _pool()
        with patch.object(image_fanout, "_render_via_comfy", render), \
             patch.object(image_fanout, "_score_candidate", score), \
             patch.object(image_fanout, "_retain_candidates", AsyncMock()):
            await run_featured_fanout(
                prompt="p", negative="n", zimage_path=zimage_file,
                zimage_meta={"model": "z_image_turbo"},
                site_config=_sc(), pool=pool, task_id="t10",
            )
        details = json.loads(pool.execute.await_args.args[4])
        assert all(
            c["judge_model"] == "ollama/qwen3-vl:30b-a3b-instruct"
            for c in details["candidates"]
        )


class TestJudgePromptTextRule:
    """The cap is the scoring function, not one criterion of four: 83% of all
    sub-40 scores in the calibration corpus cite legible text. It was firing
    on garbled pseudo-glyphs while missing readable digits — in five audited
    rows the capped candidate carried LESS text than a sibling scoring >=90
    (row20: large legible caliper digits -> 95 and won; row31: four images
    with equally legible book text -> 45/65/92/92). The prompt is the only
    place that distinction can be made, so pin that it is made.
    """

    @staticmethod
    def _body() -> str:
        from pathlib import Path

        text = (
            Path(__file__).resolve().parents[3]
            / "poindexter" / "skills" / "content" / "content-qa" / "SKILL.md"
        ).read_text(encoding="utf-8")
        start = text.index("## qa.featured_image_fanout")
        body = text[start:text.index("```", text.index("```text", start) + 7)]
        # Collapse the prompt's line wrapping: these assertions are about what
        # the judge is TOLD, and a reflow must not fail them.
        return " ".join(body.split())

    def test_readable_text_still_caps_at_40(self):
        assert "Caps the score at 40" in self._body()

    def test_garbled_pseudo_text_deducts_instead_of_capping(self):
        """Garbled marks are an artifact, not text — the old wording banned
        'garbled or legible text' in CLEAN while the cap sentence said only
        'legible', so the judge resolved the conflict differently per
        candidate within the same row."""
        body = self._body()
        assert "GARBLED PSEUDO-TEXT" in body
        assert "Do NOT cap" in body

    def test_readability_is_the_test_not_text_shaped_marks(self):
        body = self._body()
        assert "could READ it" in body
        assert "transcribe" in body

    def test_text_adjacent_briefs_are_covered(self):
        """The brief itself sometimes asks for text-adjacent content ('floating
        syntax fragments', blueprint annotations, an open book) — row13 capped
        the candidate with the LEAST glyph content while a sibling rendering
        two full pseudo-code panels scored 97."""
        assert "text-adjacent" in self._body()


# ---------------------------------------------------------------------------
# Symmetric text scan (2026-09-23)
#
# Until this change only zimage faced the OCR gate (inside image-gen's
# /generate), so the one provider held to the no-text rule was the one being
# benched — ejected from 26% of contests while the unscanned ComfyUI three won
# 77% of heroes. Every candidate now faces services/image_text_scan.py before
# the judge sees it.
# ---------------------------------------------------------------------------


def _scan_stub(verdicts: dict[str, str], calls: list | None = None):
    """Stub ``scan_image_text``: ``verdicts`` maps a path substring to a
    status. Unlisted paths pass clean."""
    from poindexter.services.image_text_scan import ImageTextScan

    async def fake(image, *, kind, site_config=None, settings=None, backend=None):
        if calls is not None:
            calls.append((str(image), kind))
        for needle, status in verdicts.items():
            if needle in str(image):
                chars = 40 if status == "fail" else None
                cov = 35.0 if status == "fail" else None
                return ImageTextScan(
                    status=status, kind=kind, policy="forbidden",
                    text_chars=chars, coverage_pct=cov, max_chars=6,
                    reason="" if status == "fail" else "scanner down",
                )
        return ImageTextScan(
            status="pass", kind=kind, policy="forbidden",
            text_chars=0, coverage_pct=0.0, max_chars=6,
        )

    return fake


def _three_renders(tmp_path):
    files = {}
    for n in ("schnell", "klein", "qwen"):
        f = tmp_path / f"{n}.png"
        f.write_bytes(b"PNG")
        files[n] = str(f)

    async def render(name, graph, **kw):
        return files[name], {"model": name}

    return files, render


class TestSymmetricTextScan:
    @pytest.mark.asyncio
    async def test_every_candidate_is_scanned_as_generate(
        self, zimage_file, tmp_path, no_gpu_unload,
    ):
        files, render = _three_renders(tmp_path)
        calls: list = []
        with patch.object(image_fanout, "_render_via_comfy", render), \
             patch.object(image_fanout, "_score_candidate", AsyncMock()), \
             patch("poindexter.services.image_text_scan.scan_image_text",
                   _scan_stub({}, calls)):
            await run_featured_fanout(
                prompt="p", negative="n", zimage_path=zimage_file,
                zimage_meta={}, site_config=_sc(), pool=_pool(), task_id="t1",
            )
        assert {p for p, _ in calls} == {zimage_file, *files.values()}
        assert {k for _, k in calls} == {"generate"}

    @pytest.mark.asyncio
    async def test_text_rejected_candidate_never_faces_the_judge(
        self, zimage_file, tmp_path, no_gpu_unload,
    ):
        _, render = _three_renders(tmp_path)
        judged: list[str] = []

        async def score(candidate, **kw):
            judged.append(candidate.name)
            # Without the scan, the leaking render would win outright.
            candidate.score = 99.0 if candidate.name == "qwen" else 80.0

        pool = _pool()
        with patch.object(image_fanout, "_render_via_comfy", render), \
             patch.object(image_fanout, "_score_candidate", score), \
             patch("poindexter.services.image_text_scan.scan_image_text",
                   _scan_stub({"/qwen.png": "fail"})):
            path, meta = await run_featured_fanout(
                prompt="p", negative="n", zimage_path=zimage_file,
                zimage_meta={}, site_config=_sc(), pool=pool, task_id="t1",
            )
        assert "qwen" not in judged
        assert meta["fanout"]["winner"] != "qwen"
        assert meta["fanout"]["excluded"] == ["qwen"]

        details = json.loads(pool.execute.await_args.args[4])
        # Never competed ≠ lost: it is under `excluded`, not `candidates`.
        assert "qwen" not in {c["name"] for c in details["candidates"]}
        [ex] = details["excluded"]
        assert ex["name"] == "qwen"
        # Never judged: no score (the row drops None fields on validation).
        assert ex.get("score") is None
        assert ex["text_scan"]["status"] == "fail"
        assert ex["text_scan"]["text_chars"] == 40
        assert ex["text_scan"]["coverage_pct"] == 35.0
        # Competitors carry their measured scan too.
        assert all(c["text_scan"]["status"] == "pass" for c in details["candidates"])

    @pytest.mark.asyncio
    async def test_zimage_excluded_by_the_scan_reads_as_ocr_gate_rejected(
        self, zimage_file, tmp_path, no_gpu_unload,
    ):
        _, render = _three_renders(tmp_path)
        pool = _pool()
        with patch.object(image_fanout, "_render_via_comfy", render), \
             patch.object(image_fanout, "_score_candidate", AsyncMock()), \
             patch("poindexter.services.image_text_scan.scan_image_text",
                   _scan_stub({"/zimage.png": "fail"})):
            await run_featured_fanout(
                prompt="p", negative="n", zimage_path=zimage_file,
                zimage_meta={}, site_config=_sc(), pool=pool, task_id="t1",
            )
        details = json.loads(pool.execute.await_args.args[4])
        assert details["zimage_absent_reason"] == "ocr_gate_rejected"
        assert [e["name"] for e in details["excluded"]] == ["zimage"]

    @pytest.mark.asyncio
    async def test_all_rejected_is_a_verdict_not_a_fallback(
        self, zimage_file, tmp_path, no_gpu_unload,
    ):
        """(None, meta), NOT None: the stage must not fall back to shipping the
        zimage render the scan just rejected."""
        _, render = _three_renders(tmp_path)
        judge = AsyncMock()
        pool = _pool()
        verdicts = {f"/{n}.png": "fail" for n in ("zimage", "schnell", "klein", "qwen")}
        with patch.object(image_fanout, "_render_via_comfy", render), \
             patch.object(image_fanout, "_score_candidate", judge), \
             patch("poindexter.services.image_text_scan.scan_image_text",
                   _scan_stub(verdicts)):
            out = await run_featured_fanout(
                prompt="p", negative="n", zimage_path=zimage_file,
                zimage_meta={}, site_config=_sc(), pool=pool, task_id="t1",
            )
        assert out is not None
        path, meta = out
        assert path is None
        assert meta["ocr_gate_rejected"] is True
        assert meta["fanout"]["winner"] is None
        judge.assert_not_awaited()
        details = json.loads(pool.execute.await_args.args[4])
        # A None winner is dropped by the schema dump — absent, never a name.
        assert details.get("winner") is None
        assert details["candidates"] == []
        assert len(details["excluded"]) == 4

    @pytest.mark.asyncio
    async def test_unavailable_scan_competes_but_is_recorded(
        self, zimage_file, tmp_path, no_gpu_unload,
    ):
        """A dark scanner must not become 'no hero image' — nor read as clean."""
        _, render = _three_renders(tmp_path)
        pool = _pool()
        with patch.object(image_fanout, "_render_via_comfy", render), \
             patch.object(image_fanout, "_score_candidate", AsyncMock()), \
             patch("poindexter.services.image_text_scan.scan_image_text",
                   _scan_stub({"png": "unavailable"})):
            path, meta = await run_featured_fanout(
                prompt="p", negative="n", zimage_path=zimage_file,
                zimage_meta={}, site_config=_sc(), pool=pool, task_id="t1",
            )
        assert path is not None
        details = json.loads(pool.execute.await_args.args[4])
        assert details["excluded"] == []
        assert {c["text_scan"]["status"] for c in details["candidates"]} == {"unavailable"}
        assert all("text_chars" not in c["text_scan"] for c in details["candidates"])

    @pytest.mark.asyncio
    async def test_unavailable_excludes_when_fail_closed(
        self, zimage_file, tmp_path, no_gpu_unload,
    ):
        _, render = _three_renders(tmp_path)
        with patch.object(image_fanout, "_render_via_comfy", render), \
             patch.object(image_fanout, "_score_candidate", AsyncMock()), \
             patch("poindexter.services.image_text_scan.scan_image_text",
                   _scan_stub({"png": "unavailable"})):
            path, meta = await run_featured_fanout(
                prompt="p", negative="n", zimage_path=zimage_file,
                zimage_meta={},
                site_config=_sc(image_ocr_gate_fail_closed_when_unavailable="true"),
                pool=_pool(), task_id="t1",
            )
        assert path is None
        assert len(meta["fanout"]["excluded"]) == 4

    @pytest.mark.asyncio
    async def test_enforce_off_annotates_without_excluding(
        self, zimage_file, tmp_path, no_gpu_unload,
    ):
        _, render = _three_renders(tmp_path)
        with patch.object(image_fanout, "_render_via_comfy", render), \
             patch.object(image_fanout, "_score_candidate", AsyncMock()), \
             patch("poindexter.services.image_text_scan.scan_image_text",
                   _scan_stub({"/qwen.png": "fail"})):
            _, meta = await run_featured_fanout(
                prompt="p", negative="n", zimage_path=zimage_file,
                zimage_meta={}, site_config=_sc(image_ocr_gate_enforce="false"),
                pool=_pool(), task_id="t1",
            )
        assert meta["fanout"]["excluded"] == []
        assert "qwen" in meta["fanout"]["scores"]

    @pytest.mark.asyncio
    async def test_scanner_down_is_asked_once_per_fanout(
        self, zimage_file, tmp_path, no_gpu_unload,
    ):
        """A down server would otherwise cost every candidate the full retry
        budget and push the stage toward its node timeout."""
        _, render = _three_renders(tmp_path)
        calls: list = []
        with patch.object(image_fanout, "_render_via_comfy", render), \
             patch.object(image_fanout, "_score_candidate", AsyncMock()), \
             patch("poindexter.services.image_text_scan.scan_image_text",
                   _scan_stub({"png": "unavailable"}, calls)):
            await run_featured_fanout(
                prompt="p", negative="n", zimage_path=zimage_file,
                zimage_meta={}, site_config=_sc(), pool=_pool(), task_id="t1",
            )
        assert len(calls) == 1

    @pytest.mark.asyncio
    async def test_real_default_path_degrades_to_unavailable(
        self, zimage_file, tmp_path, no_gpu_unload,
    ):
        """No stub on scan_image_text: the conftest-isolated backend reports
        unavailable, and the fan-out still ships a winner."""
        _, render = _three_renders(tmp_path)
        pool = _pool()
        with patch.object(image_fanout, "_render_via_comfy", render), \
             patch.object(image_fanout, "_score_candidate", AsyncMock()):
            path, _ = await run_featured_fanout(
                prompt="p", negative="n", zimage_path=zimage_file,
                zimage_meta={}, site_config=_sc(), pool=pool, task_id="t1",
            )
        assert path is not None
        details = json.loads(pool.execute.await_args.args[4])
        assert details["candidates"][0]["text_scan"]["status"] == "unavailable"


class TestTextScanBudget:
    def test_budget_covers_one_full_retry_plus_a_request_per_other_candidate(self):
        sc = _sc(
            image_text_scan_timeout_seconds="90",
            image_text_scan_attempts="4",
            image_text_scan_retry_backoff_seconds="5",
        )
        # first: 4*90 + 3*5 = 375; others: 3 * 90 = 270
        assert image_fanout.text_scan_budget_seconds(sc) == 645

    def test_disabled_gate_needs_no_budget(self):
        assert image_fanout.text_scan_budget_seconds(
            _sc(image_ocr_gate_enabled="false"),
        ) == 0

    def test_stage_node_floor_includes_the_scan_budget(self):
        from poindexter.modules.content.stages.source_featured_image import (
            resolve_stage_timeout_seconds,
        )
        from poindexter.services.site_config import SiteConfig

        on = SiteConfig(initial_config={"image_fanout_enabled": "true"})
        off_scan = SiteConfig(initial_config={
            "image_fanout_enabled": "true", "image_ocr_gate_enabled": "false",
        })
        assert resolve_stage_timeout_seconds(on) - resolve_stage_timeout_seconds(
            off_scan,
        ) == image_fanout.text_scan_budget_seconds(on)


class TestAuditSchemaTextScan:
    def test_excluded_and_null_winner_validate(self):
        from poindexter.services.audit_event_schemas import validate_event_details

        out = validate_event_details("image_fanout_judged", {
            "winner": None,
            "judge_ran": False,
            "brief": "b",
            "candidates": [],
            "excluded": [{"name": "qwen", "score": None,
                          "text_scan": {"status": "fail", "text_chars": 40}}],
        })
        # Validated (not the error path, which returns the input unchanged
        # and would keep the key): model_dump(exclude_none) drops it.
        assert "winner" not in out
        assert out["excluded"][0]["text_scan"]["status"] == "fail"
