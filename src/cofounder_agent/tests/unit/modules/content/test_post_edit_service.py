"""Unit tests for PostEditService (poindexter#523).

Drafts-only body/image editing. Each test drives one service method against a
minimal fake pool that records ``execute`` calls and returns a canned
latest-``pipeline_versions``-row from ``fetchrow``.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from poindexter.modules.content.post_edit_service import EditResult, PostEditService
from poindexter.services.image_service import ImageGenOutcome


class _FakeAuditCap:
    """Stand-in for ``platform.audit`` — records ``write`` calls (no DB)."""

    def __init__(self):
        self.write = AsyncMock(return_value=None)


class _FakePlatform:
    """Minimal ``Platform`` handle exposing only the ``audit`` capability."""

    def __init__(self):
        self.audit = _FakeAuditCap()


class FakePool:
    """Minimal asyncpg-pool stand-in: a canned latest-version row, the statuses
    of the task's ``posts`` rows (none by default: a draft that was never
    approved), and a log of every write, ``execute`` and ``fetch`` alike."""

    def __init__(self, content: str = "body", version: int = 1, post_statuses: tuple = ()):
        self._content = content
        self._version = version
        self._post_statuses = list(post_statuses)
        self.executed: list[tuple] = []

    async def fetchrow(self, sql, *args):
        if "pipeline_versions" in sql:
            return {"content": self._content, "version": self._version}
        return None

    async def fetch(self, sql, *args):
        self.executed.append((sql, args))
        if sql.startswith("UPDATE posts"):
            return [{"status": s, "slug": f"post-{s}"} for s in self._post_statuses]
        return []

    async def execute(self, sql, *args):
        self.executed.append((sql, args))


# ---------------------------------------------------------------------------
# edit_body
# ---------------------------------------------------------------------------


async def test_edit_body_find_replace_writes_latest_version():
    pool = FakePool(content="Intro [memory/note.md] tail", version=5)
    svc = PostEditService(pool=pool)

    result = await svc.edit_body("task-1", find="[memory/note.md] ", replace="")

    assert isinstance(result, EditResult)
    assert result.ok is True
    assert result.field == "body"
    updates = [e for e in pool.executed if "UPDATE pipeline_versions" in e[0]]
    assert updates, "expected an UPDATE to pipeline_versions"
    sql, args = updates[0]
    assert args[0] == "Intro tail"   # new content (find removed)
    assert args[1] == "task-1"       # task_id bind
    assert args[2] == 5              # version bind


async def test_edit_body_new_content_overwrites():
    pool = FakePool(content="old", version=2)
    svc = PostEditService(pool=pool)

    result = await svc.edit_body("t9", new_content="brand new body")

    assert result.ok and result.field == "body"
    updates = [e for e in pool.executed if "UPDATE pipeline_versions" in e[0]]
    assert updates[0][1][0] == "brand new body"


async def test_edit_body_missing_find_raises():
    svc = PostEditService(pool=FakePool(content="no token here"))
    with pytest.raises(ValueError, match="find string not present"):
        await svc.edit_body("t1", find="ZZZ", replace="x")


async def test_edit_body_audits_through_platform_handle():
    """The audit row routes through ``platform.audit.write`` (capability seam),
    not a direct ``services.audit_log`` import (module-purity boundary)."""
    pool = FakePool(content="old body", version=3)
    platform = _FakePlatform()
    svc = PostEditService(pool=pool, platform=platform)

    await svc.edit_body("t7", new_content="new body")

    platform.audit.write.assert_awaited_once()
    args, kwargs = platform.audit.write.call_args
    assert args[0] == "post_edit_body"          # event_type (positional)
    assert kwargs["source"] == "post_edit_service"
    assert kwargs["task_id"] == "t7"
    assert kwargs["details"]["task_id"] == "t7"


async def test_edit_body_without_platform_skips_audit():
    """No handle wired → audit drops, edit still persists (best-effort posture)."""
    pool = FakePool(content="old body", version=1)
    svc = PostEditService(pool=pool)  # no platform

    result = await svc.edit_body("t1", new_content="new body")

    assert result.ok  # the edit itself still succeeded without a handle


async def test_edit_body_requires_an_edit_arg():
    svc = PostEditService(pool=FakePool())
    with pytest.raises(ValueError, match="new_content or find/replace"):
        await svc.edit_body("t1")


# ---------------------------------------------------------------------------
# replace_image
# ---------------------------------------------------------------------------


async def test_replace_inline_image_rewrites_nth_src():
    body = '<p>a</p><img src="old1.png"><p>b</p><img src="old2.png">'
    pool = FakePool(content=body, version=2)
    svc = PostEditService(pool=pool)

    result = await svc.replace_image("t1", which="inline:2", url="new2.png")

    assert result.ok and result.field == "inline:2" and result.new_url == "new2.png"
    updates = [e for e in pool.executed if "UPDATE pipeline_versions SET content" in e[0]]
    assert updates, "expected a content UPDATE"
    new_body = updates[0][1][0]
    assert 'src="new2.png"' in new_body   # 2nd img rewritten
    assert 'src="old1.png"' in new_body   # 1st img untouched


async def test_replace_inline_missing_index_raises():
    pool = FakePool(content='<img src="only.png">', version=1)
    svc = PostEditService(pool=pool)
    with pytest.raises(ValueError, match="inline image #3 not found"):
        await svc.replace_image("t1", which="inline:3", url="x.png")


async def test_replace_featured_updates_version_column():
    pool = FakePool(content="body", version=4)
    svc = PostEditService(pool=pool)

    result = await svc.replace_image("t1", which="featured", url="https://cdn/x.png")

    assert result.ok and result.field == "featured"
    assert result.new_url == "https://cdn/x.png"
    featured = [e for e in pool.executed if "featured_image_url" in e[0]]
    assert featured and featured[0][1][0] == "https://cdn/x.png"


async def test_replace_image_bad_which_raises():
    svc = PostEditService(pool=FakePool())
    with pytest.raises(ValueError, match="featured.*inline"):
        await svc.replace_image("t1", which="banner", url="x.png")


# ---------------------------------------------------------------------------
# regen_image
# ---------------------------------------------------------------------------


class _FakeImageSvc:
    """Writes dummy bytes to output_path and reports success/failure."""

    def __init__(self, ok: bool = True):
        self._ok = ok

    async def generate_image(self, *, prompt, output_path, negative_prompt=""):
        if self._ok:
            with open(output_path, "wb") as f:
                f.write(b"PNGDATA")
        return self._ok


async def test_regen_image_generates_then_replaces(monkeypatch):
    pool = FakePool(content="body", version=1)

    async def fake_upload(self, path, task_id):
        return "https://cdn/generated/new.webp"

    monkeypatch.setattr(PostEditService, "_upload_image", fake_upload, raising=True)
    svc = PostEditService(pool=pool, image_service=_FakeImageSvc())

    result = await svc.regen_image("t1", which="featured", prompt="a teal robot")

    assert result.ok and result.field == "featured"
    assert result.new_url == "https://cdn/generated/new.webp"
    assert any("featured_image_url" in e[0] for e in pool.executed)


async def test_regen_image_requires_image_service():
    svc = PostEditService(pool=FakePool())
    with pytest.raises(RuntimeError, match="image service not available"):
        await svc.regen_image("t1", which="featured", prompt="x")


async def test_regen_image_raises_when_generation_fails():
    """Legacy bool-only image services keep the original message (duck-typed
    fallback — the detailed API is preferred when the service exposes it)."""
    svc = PostEditService(pool=FakePool(), image_service=_FakeImageSvc(ok=False))
    with pytest.raises(RuntimeError, match="produced no output"):
        await svc.regen_image("t1", which="featured", prompt="x")


class _DetailedImageSvc:
    """Image service exposing generate_image_result (the real ImageService API)."""

    def __init__(self, outcome):
        self._outcome = outcome
        self.calls = 0
        self.task_ids: list = []

    async def generate_image_result(self, *, prompt, output_path, negative_prompt="", task_id=None):
        self.calls += 1
        self.task_ids.append(task_id)
        if self._outcome.ok:
            with open(output_path, "wb") as f:
                f.write(b"PNGDATA")
        return self._outcome


async def test_regen_image_surfaces_the_real_failure_reason():
    """poindexter#1005 — the reported bug. A CUDA OOM used to reach the operator
    as a flat "image generation produced no output", describing an output step
    the render never reached. The route maps this RuntimeError onto the 503
    body, so this message IS what the operator reads."""
    outcome = ImageGenOutcome(
        False, "server_error",
        "image-gen server returned HTTP 503: pipeline load failed: "
        "CUDA out of memory. Tried to allocate 76.00 MiB.",
    )
    svc = PostEditService(pool=FakePool(), image_service=_DetailedImageSvc(outcome))
    with pytest.raises(RuntimeError, match="CUDA out of memory"):
        await svc.regen_image("t1", which="featured", prompt="x")


async def test_regen_image_surfaces_gpu_busy_as_its_own_reason():
    """Contention reads differently from breakage: the operator should retry,
    not go looking for a broken renderer."""
    outcome = ImageGenOutcome(
        False, "gpu_busy", "GPU admission rejected: eta_exceeds_budget (holder ETA ~412s)",
    )
    svc = PostEditService(pool=FakePool(), image_service=_DetailedImageSvc(outcome))
    with pytest.raises(RuntimeError, match="gpu_busy.*412"):
        await svc.regen_image("t1", which="featured", prompt="x")


async def test_regen_image_prefers_the_detailed_api_when_available():
    pool = FakePool(content="body", version=1)

    async def fake_upload(self, path, task_id):
        return "https://cdn/generated/new.webp"

    img = _DetailedImageSvc(ImageGenOutcome(True))
    with patch.object(PostEditService, "_upload_image", fake_upload):
        svc = PostEditService(pool=pool, image_service=img)
        result = await svc.regen_image("t1", which="featured", prompt="a teal robot")

    assert result.ok
    assert img.calls == 1, "the bool API must not be used when the detailed one exists"


async def test_regen_image_names_the_task_on_the_render():
    """The task id reaches the render, so the GPU lease, the console's
    live-activity row and the image-gen server's image_ocr_gate_result audit
    row can all be joined back to the task being edited. It used to render
    anonymously: 62% of the OCR-gate audit rows in the 30 days to 2026-09-28
    carried no task id."""
    pool = FakePool(content="body", version=1)

    async def fake_upload(self, path, task_id):
        return "https://cdn/generated/new.webp"

    img = _DetailedImageSvc(ImageGenOutcome(True))
    with patch.object(PostEditService, "_upload_image", fake_upload):
        svc = PostEditService(pool=pool, image_service=img)
        await svc.regen_image("t1", which="featured", prompt="a teal robot")

    assert img.task_ids == ["t1"]


async def test_add_image_shares_the_same_generate_path():
    """regen_image and add_image had drifted into two copies of the same
    temp-file dance; both now report failures identically."""
    outcome = ImageGenOutcome(False, "server_error", "CUDA out of memory")
    svc = PostEditService(
        pool=FakePool(content="## Intro\n\ntext\n\n", version=1),
        image_service=_DetailedImageSvc(outcome),
    )
    with pytest.raises(RuntimeError, match="CUDA out of memory"):
        await svc.add_image("t1", section="Intro")


# ---------------------------------------------------------------------------
# _sync_post_featured — carrying a featured edit to the task's posts row
# ---------------------------------------------------------------------------


def _posts_updates(pool: FakePool) -> list[tuple]:
    return [e for e in pool.executed if e[0].startswith("UPDATE posts")]


@pytest.fixture
def rebuilds(monkeypatch):
    """Record export_full_rebuild calls instead of rebuilding anything."""
    calls: list = []

    async def _fake_rebuild(p, *, site_config):
        calls.append(site_config)
        return {"success": True}

    monkeypatch.setattr(
        "poindexter.services.static_export_service.export_full_rebuild", _fake_rebuild,
    )
    return calls


@pytest.fixture(autouse=True)
def revalidated(monkeypatch):
    """Record page refreshes; no test here may call the live site."""
    calls: list[str] = []

    async def _fake_revalidate(slug, *, site_config):
        calls.append(slug)
        return True

    monkeypatch.setattr(
        "poindexter.services.revalidation_service.trigger_isr_revalidate", _fake_revalidate,
    )
    return calls


async def test_sync_post_featured_updates_a_published_row(rebuilds):
    """posts.featured_image_url is what the static export reads, so a live
    post's row must change, not just pipeline_versions (the original bug)."""
    pool = FakePool(post_statuses=("published",))

    svc = PostEditService(pool=pool)  # no site_config → warns, no rebuild
    warnings = await svc._sync_post_featured("task-123", "https://cdn/new.png")

    (update,) = _posts_updates(pool)
    assert update[1] == ("https://cdn/new.png", "task-123")
    assert any("no site_config" in w for w in warnings)
    assert rebuilds == []


async def test_sync_post_featured_moves_cover_image_url_with_it():
    """Publish writes the same URL to both columns and readers fall back from
    one to the other (the static export serves featured or cover), so the
    cover must move too, or a removed hero comes back (poindexter#1103)."""
    pool = FakePool(post_statuses=("published",))

    await PostEditService(pool=pool)._sync_post_featured("task-123", "https://cdn/new.png")

    (update,) = _posts_updates(pool)
    assert "featured_image_url = $1" in update[0]
    assert "cover_image_url = $1" in update[0]


@pytest.mark.parametrize("status", ["approved", "scheduled"])
async def test_sync_post_featured_updates_a_staged_row(rebuilds, status):
    """An approved task already has a posts row, and promotion flips its status
    without re-reading the draft store. Skipping it (the old task-status gate)
    let the post go live with the image it was staged with (poindexter#1103).
    Not live yet, so no static-export rebuild."""
    from poindexter.services.site_config import SiteConfig

    pool = FakePool(post_statuses=(status,))
    svc = PostEditService(pool=pool, site_config=SiteConfig(initial_config={}))

    warnings = await svc._sync_post_featured("task-123", "https://cdn/new.png")

    (update,) = _posts_updates(pool)
    assert update[1] == ("https://cdn/new.png", "task-123")
    # The fake returns rows whatever the SQL says, so pin the SQL itself: the
    # UPDATE matches the task's row by task id alone, never by post status.
    where = update[0].split("WHERE", 1)[1].split("RETURNING", 1)[0]
    assert "status" not in where
    assert rebuilds == [], "a staged post isn't live: nothing to rebuild"
    assert warnings == [f"staged post updated ({status}) — it goes live with this image"]


async def test_sync_post_featured_without_a_posts_row_is_a_no_op(rebuilds):
    """A draft that was never approved has no posts row: the UPDATE matches
    nothing, nothing is rebuilt, and there is nothing to report."""
    from poindexter.services.site_config import SiteConfig

    pool = FakePool()
    svc = PostEditService(pool=pool, site_config=SiteConfig(initial_config={}))

    warnings = await svc._sync_post_featured("task-123", "https://cdn/new.png")

    assert len(_posts_updates(pool)) == 1
    assert rebuilds == []
    assert warnings == []


async def test_sync_post_featured_rebuilds_then_refreshes_a_live_page(rebuilds, revalidated):
    """A published row rebuilds the static export once, then refreshes its page."""
    from poindexter.services.site_config import SiteConfig

    sc = SiteConfig(initial_config={})
    svc = PostEditService(pool=FakePool(post_statuses=("published",)), site_config=sc)

    warnings = await svc._sync_post_featured("task-abc", "https://cdn/img.png")

    assert rebuilds == [sc], "export_full_rebuild should be called exactly once"
    assert revalidated == ["post-published"]
    assert warnings == ["static export rebuilt and the live page refreshed"]


async def test_sync_post_featured_says_when_the_page_was_not_refreshed(rebuilds, monkeypatch):
    from poindexter.services.site_config import SiteConfig

    async def _refused(slug, *, site_config):
        return False

    monkeypatch.setattr("poindexter.services.revalidation_service.trigger_isr_revalidate", _refused)
    svc = PostEditService(
        pool=FakePool(post_statuses=("published",)), site_config=SiteConfig(initial_config={}),
    )

    (warning,) = await svc._sync_post_featured("task-abc", "https://cdn/img.png")

    assert "could not be refreshed" in warning


async def test_a_failed_rebuild_does_not_refresh_the_page(monkeypatch, revalidated):
    """The page reads the export: refreshing it now would re-render the old image."""
    from poindexter.services.site_config import SiteConfig

    async def _failed(p, *, site_config):
        return {"success": False}

    monkeypatch.setattr("poindexter.services.static_export_service.export_full_rebuild", _failed)
    svc = PostEditService(
        pool=FakePool(post_statuses=("published",)), site_config=SiteConfig(initial_config={}),
    )
    await svc._sync_post_featured("task-abc", "https://cdn/img.png")

    assert revalidated == []


async def test_sync_post_featured_reports_a_failed_update(rebuilds):
    """A failed posts write is reported: the draft store has the edit, the
    post doesn't, and a rebuild would only republish the old image."""

    class _FailingPool(FakePool):
        async def fetch(self, sql, *args):
            raise RuntimeError("connection reset")

    svc = PostEditService(pool=_FailingPool(post_statuses=("published",)))

    warnings = await svc._sync_post_featured("task-123", "https://cdn/new.png")

    assert rebuilds == []
    assert len(warnings) == 1
    assert "update failed (connection reset)" in warnings[0]
    assert "keeps its previous image" in warnings[0]


async def test_replace_featured_reaches_a_staged_post():
    """Through the public method: approve staged the post, then the operator
    swapped the hero. The staged row must carry the new image."""
    pool = FakePool(content="body", version=2, post_statuses=("approved",))

    result = await PostEditService(pool=pool).replace_image(
        "t1", which="featured", url="https://cdn/new.png",
    )

    (update,) = _posts_updates(pool)
    assert update[1] == ("https://cdn/new.png", "t1")
    assert result.warnings == ["staged post updated (approved) — it goes live with this image"]


async def test_regen_image_propagates_warnings_from_published_post(monkeypatch):
    """Warnings from replace_image (e.g. rebuild triggered) surface in the regen result."""
    pool = FakePool(content="body", version=1, post_statuses=("published",))

    async def fake_upload(self, path, task_id):
        return "https://cdn/generated/new.webp"

    monkeypatch.setattr(PostEditService, "_upload_image", fake_upload, raising=True)

    async def _fake_rebuild(p, *, site_config):
        return {"success": True}

    monkeypatch.setattr("poindexter.services.static_export_service.export_full_rebuild", _fake_rebuild)

    from poindexter.services.site_config import SiteConfig

    sc = SiteConfig(initial_config={})
    svc = PostEditService(pool=pool, image_service=_FakeImageSvc(), site_config=sc)
    result = await svc.regen_image("t1", which="featured", prompt="a teal robot")

    assert result.ok
    assert any("rebuilt" in w for w in result.warnings), (
        "rebuild warning should propagate through regen_image → replace_image"
    )


# ---------------------------------------------------------------------------
# remove_image (poindexter#2233)
# ---------------------------------------------------------------------------


async def test_remove_inline_image_strips_nth_tag():
    body = '<p>a</p>\n\n<img src="one.png">\n\n<p>b</p>\n\n<img src="two.png">\n\n<p>c</p>'
    pool = FakePool(content=body, version=2)
    svc = PostEditService(pool=pool)

    result = await svc.remove_image("t1", which="inline:1")

    assert result.ok and result.field == "inline:1"
    updates = [e for e in pool.executed if "UPDATE pipeline_versions SET content" in e[0]]
    new_body = updates[0][1][0]
    assert 'src="one.png"' not in new_body
    assert 'src="two.png"' in new_body    # untouched, still present
    assert "\n\n\n" not in new_body       # no leaked blank-line gap


async def test_remove_inline_missing_index_raises():
    pool = FakePool(content='<img src="only.png">', version=1)
    svc = PostEditService(pool=pool)
    with pytest.raises(ValueError, match="inline image #3 not found"):
        await svc.remove_image("t1", which="inline:3")


async def test_remove_featured_clears_to_null():
    pool = FakePool(content="body", version=4)
    svc = PostEditService(pool=pool)

    result = await svc.remove_image("t1", which="featured")

    assert result.ok and result.field == "featured" and result.new_url is None
    featured = [e for e in pool.executed if "featured_image_url" in e[0]]
    assert featured and featured[0][1][0] is None


async def test_remove_featured_on_published_task_clears_posts_row(rebuilds):
    """No promote-an-inline-image magic: a published post's featured image
    goes to NULL, cover_image_url with it (the static export falls back to the
    cover, so leaving it republished the removed image), and the static
    export rebuild still fires."""
    from poindexter.services.site_config import SiteConfig

    pool = FakePool(content="body", version=1, post_statuses=("published",))
    svc = PostEditService(pool=pool, site_config=SiteConfig(initial_config={}))

    await svc.remove_image("t1", which="featured")

    (update,) = _posts_updates(pool)
    assert update[1] == (None, "t1")
    assert "cover_image_url = $1" in update[0]
    assert len(rebuilds) == 1


async def test_remove_image_bad_which_raises():
    svc = PostEditService(pool=FakePool())
    with pytest.raises(ValueError, match="featured.*inline"):
        await svc.remove_image("t1", which="banner")


# ---------------------------------------------------------------------------
# add_image (poindexter#2233)
# ---------------------------------------------------------------------------


class _RecordingImageSvc:
    """Like _FakeImageSvc but records every prompt it was called with."""

    def __init__(self, ok: bool = True):
        self._ok = ok
        self.prompts: list[str] = []

    async def generate_image(self, *, prompt, output_path, negative_prompt=""):
        self.prompts.append(prompt)
        if self._ok:
            with open(output_path, "wb") as f:
                f.write(b"PNGDATA")
        return self._ok


def _patch_upload(monkeypatch, url: str = "https://cdn/generated/added.webp") -> None:
    async def fake_upload(self, path, task_id):
        return url

    monkeypatch.setattr(PostEditService, "_upload_image", fake_upload, raising=True)


async def test_add_image_section_mode_inserts_after_heading_paragraph(monkeypatch):
    _patch_upload(monkeypatch)
    body = "## Intro\n\nSome intro text.\n\n## Setup\n\nSetup text."
    pool = FakePool(content=body, version=1)
    svc = PostEditService(pool=pool, image_service=_RecordingImageSvc())

    result = await svc.add_image("t1", section="Intro")

    assert result.ok and result.field == "inline:new"
    assert result.new_url == "https://cdn/generated/added.webp"
    updates = [e for e in pool.executed if "UPDATE pipeline_versions SET content" in e[0]]
    new_body = updates[0][1][0]
    assert new_body.index("<img") < new_body.index("## Setup")
    assert "Some intro text." in new_body


async def test_add_image_no_prompt_derives_from_named_section(monkeypatch):
    """Operator preference: prompts come from headings, not typed by hand."""
    _patch_upload(monkeypatch)
    body = "## Cooling Systems\n\nText about fans."
    pool = FakePool(content=body, version=1)
    img_svc = _RecordingImageSvc()
    svc = PostEditService(pool=pool, image_service=img_svc)

    await svc.add_image("t1", section="cooling")

    assert img_svc.prompts == ["Cooling Systems"]  # original casing preserved


async def test_add_image_after_inline_derives_prompt_from_preceding_heading(monkeypatch):
    _patch_upload(monkeypatch)
    body = '## Benchmarks\n\nSome text.\n\n<img src="a.png">\n\nMore text.'
    pool = FakePool(content=body, version=1)
    img_svc = _RecordingImageSvc()
    svc = PostEditService(pool=pool, image_service=img_svc)

    result = await svc.add_image("t1", after="inline:1")

    assert result.ok
    assert img_svc.prompts == ["Benchmarks"]


async def test_add_image_explicit_prompt_overrides_derivation(monkeypatch):
    _patch_upload(monkeypatch)
    body = "## Intro\n\nText."
    pool = FakePool(content=body, version=1)
    img_svc = _RecordingImageSvc()
    svc = PostEditService(pool=pool, image_service=img_svc)

    await svc.add_image("t1", section="Intro", prompt="a teal robot")

    assert img_svc.prompts == ["a teal robot"]


async def test_add_image_requires_exactly_one_of_after_or_section():
    svc = PostEditService(pool=FakePool(), image_service=_RecordingImageSvc())
    with pytest.raises(ValueError, match="exactly one of"):
        await svc.add_image("t1")
    with pytest.raises(ValueError, match="exactly one of"):
        await svc.add_image("t1", after="inline:1", section="Intro")


async def test_add_image_requires_image_service():
    svc = PostEditService(pool=FakePool(content="## Intro\n\ntext"))
    with pytest.raises(RuntimeError, match="image service not available"):
        await svc.add_image("t1", section="Intro")


async def test_add_image_raises_when_generation_fails():
    body = "## Intro\n\nText."
    svc = PostEditService(pool=FakePool(content=body), image_service=_RecordingImageSvc(ok=False))
    with pytest.raises(RuntimeError, match="produced no output"):
        await svc.add_image("t1", section="Intro")


async def test_add_image_unknown_section_raises():
    svc = PostEditService(
        pool=FakePool(content="## Real Heading\n\ntext"), image_service=_RecordingImageSvc(),
    )
    with pytest.raises(ValueError, match="no section heading matching"):
        await svc.add_image("t1", section="Nonexistent")


async def test_add_image_unknown_inline_index_raises():
    svc = PostEditService(pool=FakePool(content="no images here"), image_service=_RecordingImageSvc())
    with pytest.raises(ValueError, match="inline image #1 not found"):
        await svc.add_image("t1", after="inline:1")


async def test_add_image_no_prompt_no_heading_raises():
    """--after inline:N with no preceding heading and no --prompt must ask
    for one explicitly rather than silently generating a blank/junk prompt."""
    body = 'Some text with no heading.\n\n<img src="a.png">\n\nMore text.'
    svc = PostEditService(pool=FakePool(content=body), image_service=_RecordingImageSvc())
    with pytest.raises(ValueError, match="pass --prompt explicitly"):
        await svc.add_image("t1", after="inline:1")


# ---------------------------------------------------------------------------
# retitle — canonical title + slug + social-draft URL rewrite (2026-09-09)
# ---------------------------------------------------------------------------


class _RetitlePool:
    """Fake pool for retitle: task status/topic, latest version row, live
    social drafts; records every execute."""

    def __init__(self, *, status="awaiting_approval", title="Old Title Here", drafts=None,
                 topic="topic", version=3, content="## Heading\n\nbody"):
        self._status, self._title, self._topic = status, title, topic
        self._version, self._content = version, content
        self._drafts = drafts or []
        self.executed: list[tuple] = []

    async def fetchrow(self, sql, *args):
        if "FROM pipeline_tasks" in sql:
            return {"status": self._status, "topic": self._topic}
        if "FROM pipeline_versions" in sql:
            return {"title": self._title, "content": self._content, "version": self._version}
        return None

    async def fetch(self, sql, *args):
        if "social_post_drafts" in sql:
            return list(self._drafts)
        return []

    async def execute(self, sql, *args):
        self.executed.append((sql, args))


def _slug(title, task_id):
    from poindexter.services.publish_service import build_post_slug
    return build_post_slug(title, task_id)


async def test_retitle_writes_latest_version_and_rewrites_live_draft_urls():
    old, new = "Why I Built My Kid a MUD", "A Parent Built Their 8-Year-Old a MUD"
    old_slug = _slug(old, "task-1")
    drafts = [
        {"id": "d1", "content": f"promo https://www.gladlabs.io/posts/{old_slug}?utm_source=twitter"},
        {"id": "d2", "content": "unrelated promo with no url"},
    ]
    pool = _RetitlePool(title=old, drafts=drafts)
    platform = _FakePlatform()
    svc = PostEditService(pool=pool, platform=platform)

    res = await svc.retitle("task-1", title=f"  {new}  ")

    assert res.ok and res.field == "title"
    title_updates = [e for e in pool.executed if "SET title" in e[0]]
    assert title_updates and title_updates[0][1] == (new, "task-1", 3)
    draft_updates = [e for e in pool.executed if "social_post_drafts SET content" in e[0]]
    assert len(draft_updates) == 1
    new_body, draft_id = draft_updates[0][1]
    assert draft_id == "d1"
    assert f"/posts/{_slug(new, 'task-1')}?utm_source=twitter" in new_body
    assert old_slug not in new_body
    assert "1 social draft URL(s) rewritten" in res.detail
    platform.audit.write.assert_awaited_once()
    assert platform.audit.write.await_args.args[0] == "post_edit_title"


async def test_retitle_refuses_non_draft_statuses():
    for status in ("approved", "published", "in_progress", "rejected_final"):
        svc = PostEditService(pool=_RetitlePool(status=status))
        with pytest.raises(ValueError, match="drafts-only"):
            await svc.retitle("task-1", title="Something With Google in It")


async def test_retitle_rejects_blank_title():
    svc = PostEditService(pool=_RetitlePool())
    with pytest.raises(ValueError, match="blank"):
        await svc.retitle("task-1", title="   ")


async def test_retitle_unchanged_title_is_a_noop():
    pool = _RetitlePool(title="Same Title 2026")
    svc = PostEditService(pool=pool)
    res = await svc.retitle("task-1", title="Same Title 2026")
    assert res.ok and "unchanged" in res.detail
    assert not pool.executed


async def test_retitle_warns_when_title_has_no_searchable_entity():
    pool = _RetitlePool(title="Old Title 2026")
    svc = PostEditService(pool=pool)
    res = await svc.retitle("task-1", title="the gap nobody names")
    assert res.ok
    assert any("searchable entity" in w for w in res.warnings)
    assert [e for e in pool.executed if "SET title" in e[0]]  # warn-only: still written


async def test_brand_hero_uploads_under_the_composed_key_prefix(monkeypatch):
    """The brand hero is real type set in HTML — its text is intended. Its key
    carries `brand-` so image_text_scan classifies it `composed` and qa.vision
    does not deduct its lettering as generator garbage."""
    import poindexter.services.brand_hero as brand_hero

    monkeypatch.setattr(brand_hero, "render_hero_png", AsyncMock(return_value=b"PNG"))
    seen: dict = {}

    async def fake_upload(self, path, task_id, *, key_prefix=""):
        seen["key_prefix"] = key_prefix
        return f"https://cdn/images/featured/{key_prefix}{task_id}-x.jpg"

    monkeypatch.setattr(PostEditService, "_upload_image", fake_upload, raising=True)
    svc = PostEditService(pool=FakePool(content="body", version=1))
    monkeypatch.setattr(
        svc, "replace_image",
        AsyncMock(return_value=EditResult(task_id="t1", field="featured", ok=True, detail="")),
    )
    monkeypatch.setattr(svc, "_audit", AsyncMock())

    await svc.brand_hero("t1")

    assert seen["key_prefix"] == "brand-"


async def test_upload_key_prefix_is_classified_as_composed():
    from poindexter.services.image_text_scan import infer_image_kind_from_url
    from poindexter.services.site_config import SiteConfig

    keys: list[str] = []

    async def fake_r2(self, path, key, content_type=None):
        keys.append(key)
        return f"https://cdn.example/{key}"

    svc = PostEditService(pool=FakePool(), site_config=SiteConfig())
    with patch(
        "poindexter.services.r2_upload_service.R2UploadService.upload_to_r2", fake_r2,
    ):
        brand = await svc._upload_image("/tmp/x.png", "abcdef1234", key_prefix="brand-")
        plain = await svc._upload_image("/tmp/x.png", "abcdef1234")

    assert infer_image_kind_from_url(brand) == "composed"
    assert infer_image_kind_from_url(plain) == "generate"


# ---------------------------------------------------------------------------
# A swapped hero sheds the old image's description (poindexter#1105)
# ---------------------------------------------------------------------------


class _FakeTaskDb:
    def __init__(self, result, meta):
        self.task = {"result": result, "task_metadata": meta}
        self.updates: list[dict] = []

    async def get_task(self, task_id):
        return self.task

    async def update_task(self, task_id, fields):
        self.updates.append(fields)


_DESCRIBED = {
    "featured_image_url": "https://cdn/old.png",
    "featured_image_alt": "A teal robot reading a terminal",
    "featured_image_data": {"model": "sdxl", "seed": 7},
    "featured_image_width": 1280,
    "featured_image_height": 720,
    "featured_image_photographer": "someone",
    "featured_image_source": "pexels",
    "title": "kept",
}


async def test_a_new_featured_image_drops_the_old_ones_description():
    import json

    db = _FakeTaskDb(dict(_DESCRIBED), dict(_DESCRIBED))
    await PostEditService(pool=FakePool(), db_service=db)._sync_task_featured("t1", "https://cdn/new.png")

    (fields,) = db.updates
    for column in ("result", "task_metadata"):
        written = json.loads(fields[column])
        assert written == {"featured_image_url": "https://cdn/new.png", "title": "kept"}, column


async def test_the_same_image_keeps_its_description():
    import json

    db = _FakeTaskDb(dict(_DESCRIBED), dict(_DESCRIBED))
    await PostEditService(pool=FakePool(), db_service=db)._sync_task_featured("t1", "https://cdn/old.png")

    written = json.loads(db.updates[0]["result"])
    assert written["featured_image_alt"] == "A teal robot reading a terminal"


async def test_the_posts_row_sheds_alt_and_provenance_only_when_the_image_changes():
    pool = FakePool(post_statuses=("approved",))
    await PostEditService(pool=pool)._sync_post_featured("t1", "https://cdn/new.png")

    (update,) = _posts_updates(pool)
    sql = update[0]
    assert "featured_image_url IS DISTINCT FROM $1::varchar" in sql
    assert "- 'featured_image_alt'" in sql
    assert "featured_image_data = CASE" in sql


# ---------------------------------------------------------------------------
# A body edit keeps the excerpt and social drafts honest (2026-10-23: two
# drafts shipped their pre-edit opening as the excerpt, and a promo quoted a
# claim the corrected body had removed)
# ---------------------------------------------------------------------------

_OLD_BODY = (
    "## Intro\n\n"
    "Our workstation pulled 365 W on average for eighteen straight days. "
    "That works out to about $2.40 a day at our local electricity rate, "
    "which is more than we expected going in.\n\n"
    "## Method\n\nWe metered the wall socket with a smart plug the whole time.\n"
)
_NEW_BODY = _OLD_BODY.replace("$2.40", "$2.50")
_SEO_TITLE = "What 18 Days of a 365 W Workstation Cost Us"


def _derived(body: str, title: str = _SEO_TITLE) -> str:
    from poindexter.services.excerpt_generator import generate_excerpt

    return generate_excerpt(title=title, content=body)


class _ExcerptPool:
    """Fake pool for the excerpt/social-draft follow-ups: the latest version
    row, its excerpt columns, the task's topic, live social drafts and posts
    rows. Records every ``execute`` and ``fetch``."""

    def __init__(self, *, content=_OLD_BODY, excerpt=None, seo_title=_SEO_TITLE,
                 title="Workstation power", topic="workstation power cost",
                 drafts=(), post_statuses=()):
        self._content, self._excerpt = content, excerpt
        self._seo_title, self._title, self._topic = seo_title, title, topic
        self._drafts, self._post_statuses = list(drafts), list(post_statuses)
        self.executed: list[tuple] = []
        self.fetched: list[tuple] = []

    async def fetchrow(self, sql, *args):
        if sql.startswith("SELECT excerpt"):
            return {"excerpt": self._excerpt, "seo_title": self._seo_title, "title": self._title}
        if "FROM pipeline_tasks" in sql:
            return {"status": "awaiting_approval", "topic": self._topic}
        if "pipeline_versions" in sql:
            return {"content": self._content, "version": 1}
        return None

    async def fetch(self, sql, *args):
        self.fetched.append((sql, args))
        if "social_post_drafts" in sql:
            return [{"id": d} for d in self._drafts]
        if "FROM posts" in sql:
            return [{"status": s, "slug": f"post-{s}"} for s in self._post_statuses]
        return []

    async def execute(self, sql, *args):
        self.executed.append((sql, args))


class _TaskWriter:
    """Stand-in for ``db_service`` — records ``update_task`` calls; ``ok=False``
    mimics ``tasks_db.update_task`` swallowing a failure and returning None."""

    def __init__(self, ok: bool = True):
        self.ok = ok
        self.updates: list[tuple[str, dict]] = []

    async def update_task(self, task_id, fields):
        self.updates.append((task_id, fields))
        return {"task_id": task_id} if self.ok else None


async def test_edit_body_re_derives_an_excerpt_the_generator_wrote():
    stored = _derived(_OLD_BODY)
    assert "$2.40" in stored  # the fixture's opening reaches the excerpt
    writer = _TaskWriter()
    svc = PostEditService(pool=_ExcerptPool(excerpt=stored), db_service=writer)

    result = await svc.edit_body("t1", find="$2.40", replace="$2.50")

    assert writer.updates == [("t1", {"excerpt": _derived(_NEW_BODY)})]
    assert "$2.50" in writer.updates[0][1]["excerpt"]
    assert "excerpt re-derived" in result.detail
    assert not [w for w in result.warnings if "excerpt" in w]


async def test_edit_body_re_derives_when_the_generator_was_seeded_with_the_topic():
    """compile_meta seeds the generator with ``seo_title or topic``; a draft with
    no SEO title was derived from the topic and must still count as derived."""
    topic = "workstation power cost"
    writer = _TaskWriter()
    svc = PostEditService(
        pool=_ExcerptPool(excerpt=_derived(_OLD_BODY, topic), seo_title="", topic=topic),
        db_service=writer,
    )

    await svc.edit_body("t1", find="$2.40", replace="$2.50")

    assert writer.updates == [("t1", {"excerpt": _derived(_NEW_BODY, topic)})]


async def test_edit_body_leaves_a_hand_set_excerpt_alone_and_says_so():
    writer = _TaskWriter()
    svc = PostEditService(
        pool=_ExcerptPool(excerpt="Eighteen days of metering, one surprising bill."),
        db_service=writer,
    )

    result = await svc.edit_body("t1", find="$2.40", replace="$2.50")

    assert writer.updates == []
    assert any("set by hand" in w for w in result.warnings), result.warnings
    assert "excerpt re-derived" not in result.detail


async def test_a_hand_set_excerpt_is_not_flagged_when_the_opening_did_not_move():
    svc = PostEditService(
        pool=_ExcerptPool(excerpt="Eighteen days of metering, one surprising bill."),
        db_service=_TaskWriter(),
    )

    result = await svc.edit_body("t1", find="smart plug", replace="Shelly plug")

    assert not [w for w in result.warnings if "excerpt" in w]


async def test_edit_body_below_the_opening_does_not_rewrite_the_excerpt():
    writer = _TaskWriter()
    svc = PostEditService(pool=_ExcerptPool(excerpt=_derived(_OLD_BODY)), db_service=writer)

    await svc.edit_body("t1", find="smart plug", replace="Shelly plug")

    assert writer.updates == []


async def test_edit_body_reports_an_excerpt_write_that_returned_no_row():
    svc = PostEditService(
        pool=_ExcerptPool(excerpt=_derived(_OLD_BODY)), db_service=_TaskWriter(ok=False),
    )

    result = await svc.edit_body("t1", find="$2.40", replace="$2.50")

    assert any("excerpt refresh failed" in w for w in result.warnings), result.warnings
    assert "excerpt re-derived" not in result.detail


async def test_edit_body_names_live_social_drafts():
    from poindexter.services.social_drafts import _LIVE_STATUSES

    pool = _ExcerptPool(drafts=("d-111", "d-222"))
    svc = PostEditService(pool=pool)

    result = await svc.edit_body("t1", find="$2.40", replace="$2.50")

    (warning,) = [w for w in result.warnings if "social draft" in w]
    assert "2 live social draft(s)" in warning
    assert "d-111" in warning and "d-222" in warning
    (lookup,) = [f for f in pool.fetched if "social_post_drafts" in f[0]]
    assert lookup[1] == ("t1", list(_LIVE_STATUSES))
    # A warning only: the promo copy is the operator's to rewrite.
    assert not [e for e in pool.executed if "social_post_drafts" in e[0]]


async def test_edit_body_without_live_social_drafts_adds_no_warning():
    svc = PostEditService(pool=_ExcerptPool())

    result = await svc.edit_body("t1", find="$2.40", replace="$2.50")

    assert not [w for w in result.warnings if "social draft" in w]


# ---------------------------------------------------------------------------
# set_excerpt
# ---------------------------------------------------------------------------


async def test_set_excerpt_writes_through_the_task_update_path_and_audits():
    writer = _TaskWriter()
    platform = _FakePlatform()
    svc = PostEditService(pool=_ExcerptPool(excerpt="old"), db_service=writer, platform=platform)

    result = await svc.set_excerpt("t1", excerpt="  A  hand-written\nteaser. ")

    assert result.ok and result.field == "excerpt"
    assert writer.updates == [("t1", {"excerpt": "A hand-written teaser."})]
    assert result.warnings == []
    args, kwargs = platform.audit.write.call_args
    assert args[0] == "post_edit_excerpt"
    assert kwargs["details"]["new_excerpt"] == "A hand-written teaser."


async def test_set_excerpt_rejects_a_blank_excerpt():
    svc = PostEditService(pool=_ExcerptPool(), db_service=_TaskWriter())
    with pytest.raises(ValueError, match="blank"):
        await svc.set_excerpt("t1", excerpt="   ")


async def test_set_excerpt_unchanged_is_a_noop():
    writer = _TaskWriter()
    svc = PostEditService(pool=_ExcerptPool(excerpt="Same text."), db_service=writer)

    result = await svc.set_excerpt("t1", excerpt="Same text.")

    assert writer.updates == []
    assert "unchanged" in result.detail


async def test_set_excerpt_warns_when_the_post_is_already_staged():
    svc = PostEditService(
        pool=_ExcerptPool(excerpt="old", post_statuses=("approved",)), db_service=_TaskWriter(),
    )

    result = await svc.set_excerpt("t1", excerpt="New teaser for the post.")

    assert any("posts row (approved)" in w for w in result.warnings), result.warnings


async def test_set_excerpt_warns_on_a_title_echo():
    svc = PostEditService(pool=_ExcerptPool(excerpt="old"), db_service=_TaskWriter())

    result = await svc.set_excerpt("t1", excerpt=_SEO_TITLE.lower())

    assert any("repeats the title" in w for w in result.warnings), result.warnings


async def test_set_excerpt_raises_when_the_write_returns_no_row():
    svc = PostEditService(pool=_ExcerptPool(excerpt="old"), db_service=_TaskWriter(ok=False))
    with pytest.raises(RuntimeError, match="returned no row"):
        await svc.set_excerpt("t1", excerpt="New teaser for the post.")
