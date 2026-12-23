"""A failed AI still is drawn again, and its stand-in stock clip is checked.

Earned 2026-12-20/21: every AI shot of four news Shorts failed on a full card
and 14 of 16 were filled with stock footage cut from an illustration prompt,
unscored. Three of the four Shorts were rejected for a random off-topic shot.
"""

from __future__ import annotations

from typing import Any

import pytest

from poindexter.schemas.video_shot_list import Shot
from poindexter.services.video_renderers import shot_list_renderer as slr
from poindexter.services.video_renderers.shot_vision_qa import ShotQAResult


def _failed(source: str = "image_kenburns") -> Any:
    extra = {"motion": "slow push in"} if source == "generative" else {}
    shot = Shot(
        idx=3, duration_s=6.0, intent="the export rule blocks the shipment", source=source,
        prompt="retro-tech illustration, a shipping crate with a glowing lock",
        narration_offset_s=12.0, **extra,
    )
    res = slr.ShotRenderResult(idx=3, source=source, success=False, error="CUDA out of memory")
    return slr._ShotState(shot=shot, result=res, is_reused=False)


def _kwargs(tmp_path: Any) -> dict[str, Any]:
    return dict(
        work_dir=tmp_path, image_gen_url="http://image-gen", site_config=None,
        http_client_factory=None, pexels_key="KEY", orientation="portrait", post_id="p1",
    )


def _qa(enabled: bool = True) -> Any:
    return slr._QAConfig(enabled=enabled, threshold=60.0, max_retries=1, topic="Nvidia export rules")


class _Rig:
    """Stubs every side effect of the ladder and records what ran."""

    def __init__(self, monkeypatch: Any, *, redraw_ok: bool, stock_score: float | None = 80.0) -> None:
        self.calls: list[str] = []
        self.rendered: list[Shot] = []
        self.findings: list[dict[str, Any]] = []
        self.scored: list[str] = []

        async def _ready(_render_kwargs: dict[str, Any]) -> None:
            self.calls.append("free_card")

        async def _render(shot: Shot, **kw: Any) -> Any:
            self.calls.append("redraw")
            self.rendered.append(shot)
            if not redraw_ok:
                return slr.ShotRenderResult(idx=shot.idx, source=shot.source, success=False, error="still OOM")
            path = kw["work_dir"] / "redrawn.png"
            path.write_bytes(b"png")
            return slr.ShotRenderResult(
                idx=shot.idx, source=shot.source, success=True, clip_path=str(path), duration_s=shot.duration_s,
            )

        async def _stock(*, output_path: str, **_kw: Any) -> bool:
            self.calls.append("stock")
            with open(output_path, "wb") as fh:
                fh.write(b"mp4")
            return True

        async def _score(*, frame_path: str, **_kw: Any) -> ShotQAResult:
            self.scored.append(str(frame_path))
            if str(frame_path).endswith("_sub.mp4"):
                return ShotQAResult(score=stock_score, reason="a padlock on a bridge railing")
            return ShotQAResult(score=88.0, reason="matches")

        monkeypatch.setattr(slr, "_ready_card_for_escalation", _ready)
        monkeypatch.setattr(slr, "_render_one_shot", _render)
        monkeypatch.setattr(slr, "_render_pexels_video", _stock)
        monkeypatch.setattr(slr, "score_shot_frame", _score)
        monkeypatch.setattr(slr, "_render_brand_card", lambda **_kw: True)
        monkeypatch.setattr(slr, "emit_finding", lambda **kw: self.findings.append(kw))

    async def run(self, st: Any, tmp_path: Any, *, qa: Any) -> None:
        await slr._backfill_pass(
            [st], render_kwargs=_kwargs(tmp_path), site_config=None, post_id="p1",
            width=1080, height=1920, wordmark="Glad Labs", qa=qa, pool=None,
        )

    def kinds(self) -> list[str]:
        return [f["kind"] for f in self.findings]


@pytest.mark.asyncio
async def test_a_failed_still_is_drawn_again_before_any_stock_is_fetched(monkeypatch, tmp_path):
    rig = _Rig(monkeypatch, redraw_ok=True)
    st = _failed()
    await rig.run(st, tmp_path, qa=_qa())
    assert rig.calls == ["free_card", "redraw"]
    assert st.rung == "retried" and st.result.success
    assert st.result.clip_path.endswith("redrawn.png")
    # Scored here, so the finalize pass does not report the judge as down.
    assert st.qa is not None and st.qa.score == 88.0
    assert rig.findings[-1]["extra"]["reason"] == "CUDA out of memory"


@pytest.mark.asyncio
async def test_a_hero_is_redrawn_as_its_still_and_keeps_its_own_source_on_record(monkeypatch, tmp_path):
    rig = _Rig(monkeypatch, redraw_ok=True)
    st = _failed("generative")
    await rig.run(st, tmp_path, qa=_qa())
    assert [s.source for s in rig.rendered] == ["image_kenburns"]
    assert st.shot.source == "generative"
    assert st.rung == "retried"


@pytest.mark.asyncio
async def test_an_off_topic_stand_in_is_not_used_and_the_card_takes_the_slot(monkeypatch, tmp_path):
    rig = _Rig(monkeypatch, redraw_ok=False, stock_score=30.0)
    st = _failed()
    await rig.run(st, tmp_path, qa=_qa())
    assert rig.calls == ["free_card", "redraw", "stock"]
    assert st.rung == "card"
    assert "shot_substitute_rejected" in rig.kinds()
    rejected = next(f for f in rig.findings if f["kind"] == "shot_substitute_rejected")
    assert rejected["extra"]["score"] == 30.0 and "padlock" in rejected["body"]


@pytest.mark.asyncio
async def test_an_on_topic_stand_in_is_still_used(monkeypatch, tmp_path):
    rig = _Rig(monkeypatch, redraw_ok=False, stock_score=75.0)
    st = _failed()
    await rig.run(st, tmp_path, qa=_qa())
    assert st.rung == "substitute"
    assert "shot_substitute_rejected" not in rig.kinds()


@pytest.mark.asyncio
async def test_a_stand_in_that_cannot_be_scored_is_kept(monkeypatch, tmp_path):
    rig = _Rig(monkeypatch, redraw_ok=False, stock_score=None)
    st = _failed()
    await rig.run(st, tmp_path, qa=_qa())
    assert st.rung == "substitute"


@pytest.mark.asyncio
async def test_with_the_check_off_the_stand_in_ships_unscored_but_the_redraw_still_runs(monkeypatch, tmp_path):
    rig = _Rig(monkeypatch, redraw_ok=False, stock_score=10.0)
    st = _failed()
    await rig.run(st, tmp_path, qa=_qa(enabled=False))
    assert rig.calls == ["free_card", "redraw", "stock"]
    assert st.rung == "substitute" and rig.scored == []


@pytest.mark.asyncio
async def test_zero_attempts_turns_the_redraw_off(monkeypatch, tmp_path):
    rig = _Rig(monkeypatch, redraw_ok=True)
    monkeypatch.setitem(slr.DEFAULTS, "video_failed_still_redraw_attempts", "0")
    st = _failed()
    await rig.run(st, tmp_path, qa=_qa())
    assert rig.calls == ["stock"]
    assert st.rung == "substitute"


@pytest.mark.asyncio
async def test_a_caller_that_passes_no_qa_gets_the_old_ladder(monkeypatch, tmp_path):
    rig = _Rig(monkeypatch, redraw_ok=True, stock_score=10.0)
    st = _failed()
    await rig.run(st, tmp_path, qa=None)
    assert rig.calls == ["stock"]
    assert st.rung == "substitute" and rig.scored == []
