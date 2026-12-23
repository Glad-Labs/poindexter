"""
Unit tests for services/publish_service.py

Covers the unified publish_post_from_task function — the single code path
that ALL publish routes call.  A bug here breaks the entire content pipeline.

Test groups:
- Happy path: mock db_service, verify post created with correct fields
- Missing content: task_data has no content, returns error gracefully
- Scheduling logic (_calculate_scheduled_publish_time):
    - Under daily cap with no posts today: publishes immediately (None)
    - At daily cap: schedules for tomorrow
    - Spacing check: published recently with spacing -> returns future time
    - DB failure in scheduling: falls through to immediate publish
- Search engine ping is fire-and-forget (doesn't block on failure)
- Dev.to cross-post is non-blocking (failure doesn't break publish)
- PublishResult and helper coverage
"""

import json
import sys
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from poindexter.services.publish_service import (
    PublishResult,
    _calculate_scheduled_publish_time,
    _parse_json_field,
    publish_post_from_task,
)
from poindexter.services.site_config import SiteConfig

# #272 Phase-2g: publish_service's module-level ``site_config`` global +
# ``set_site_config`` (and the ``_resolve_site_config`` fallback) were
# deleted; ``publish_post_from_task`` / ``fire_post_distribution_hooks`` /
# ``_ping_search_engines`` now take a REQUIRED ``site_config=``. Tests pass
# this shared env-fallback instance (seeded with the brand keys the publish
# path reads — chiefly ``site_url`` for the search-engine ping).
_TEST_SC = SiteConfig(initial_config={"site_url": "https://www.test-site.example.com"})

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_db(
    *,
    today_count: int = 0,
    latest_today=None,
    max_per_day: str = "3",
    spacing_hours: str = "4",
):
    """Build a mock db_service with sensible defaults for publishing."""
    db = AsyncMock()

    # create_post returns an object with an .id
    created_post = SimpleNamespace(id="post-abc-123")
    db.create_post = AsyncMock(return_value=created_post)

    # update_task_status is fire-and-forget
    db.update_task_status = AsyncMock()

    # Settings lookup
    async def _get_setting(key, default=None):
        mapping = {
            "max_posts_per_day": max_per_day,
            "publish_spacing_hours": spacing_hours,
        }
        return mapping.get(key, default)

    db.get_setting_value = AsyncMock(side_effect=_get_setting)

    # Pool with acquire context manager for scheduling queries
    conn = AsyncMock()
    row = {"cnt": today_count, "latest": latest_today}
    conn.fetchrow = AsyncMock(return_value=row)
    # conn.transaction() must yield a real async context manager because
    # publish_service wraps the promote + fire_post_distribution_hooks
    # UPDATEs in ``async with conn.transaction()`` (2026-05-28 status-
    # sync fix). Without this stub, the publisher crashes the moment it
    # opens a transaction inside the existing-approved promote branch.
    txn_cm = MagicMock()
    txn_cm.__aenter__ = AsyncMock(return_value=conn)
    txn_cm.__aexit__ = AsyncMock(return_value=False)
    conn.transaction = MagicMock(return_value=txn_cm)

    pool = AsyncMock()
    ctx = AsyncMock()
    ctx.__aenter__ = AsyncMock(return_value=conn)
    ctx.__aexit__ = AsyncMock(return_value=False)
    pool.acquire = MagicMock(return_value=ctx)

    # Idempotency guard in publish_service calls pool.fetchrow directly
    pool.fetchrow = AsyncMock(return_value=None)
    db.pool = pool

    return db


def _make_task(
    *,
    topic: str = "AI Revolution",
    content: str = "# Great Title\n\nSome article body here.",
    result: dict | None = None,
    task_metadata: dict | None = None,
    extra: dict | None = None,
):
    """Build a minimal task dict for publish_post_from_task."""
    task = {
        "topic": topic,
        "content": content,
        "result": json.dumps(result) if result else "{}",
        "task_metadata": json.dumps(task_metadata) if task_metadata else "{}",
    }
    if extra:
        task.update(extra)
    return task


def _stub_lazy_imports():
    """Return a dict of patches for all lazy imports inside publish_post_from_task.

    The function uses local `from X import Y` statements. We must patch the
    source modules so that when the function does `from services.foo import bar`,
    the import system finds our mock.
    """
    # utils.json_encoder — needed at the top of the function
    json_encoder_mod = MagicMock()
    json_encoder_mod.convert_decimals = lambda x: x
    json_encoder_mod.safe_json_dumps = json.dumps

    # services.default_author + services.category_resolver — author/category
    # helpers lifted out of content_router_service during Phase E2.
    default_author_mod = MagicMock()
    default_author_mod.get_or_create_default_author = AsyncMock(return_value="author-1")
    category_resolver_mod = MagicMock()
    category_resolver_mod.select_category_for_topic = AsyncMock(return_value="cat-1")

    # services.webhook_delivery_service
    webhook_mod = MagicMock()
    webhook_mod.emit_webhook_event = AsyncMock()

    # services.social_poster (no longer imported on the publish path — kept as a
    # harmless sys.modules stub so the patch.dict shape stays uniform)
    social_mod = MagicMock()

    # services.devto_service
    devto_svc_instance = AsyncMock()
    devto_svc_instance.cross_post_by_post_id = AsyncMock()
    devto_mod = MagicMock()
    devto_mod.DevToCrossPostService = MagicMock(return_value=devto_svc_instance)

    # services.revalidation_service — Glad-Labs/poindexter#327: publish_service
    # now imports trigger_isr_revalidate (the slug-aware wrapper) from
    # services.revalidation_service, not trigger_nextjs_revalidation from
    # routes.revalidate_routes. Keep the legacy stub too for tests that
    # still reach for the old import path.
    reval_mod = MagicMock()
    reval_mod.trigger_nextjs_revalidation = AsyncMock(return_value=True)
    reval_mod.trigger_isr_revalidate = AsyncMock(return_value=True)
    legacy_reval_routes = MagicMock()
    legacy_reval_routes.trigger_nextjs_revalidation = AsyncMock(return_value=True)

    # services.integrations.operator_notify — replaces the legacy
    # services.task_executor._notify_openclaw stub. publish_service now
    # imports notify_operator from this module.
    operator_notify_mod = MagicMock()
    operator_notify_mod.notify_operator = AsyncMock()

    # services.podcast_service
    podcast_mod = MagicMock()
    podcast_mod.generate_podcast_episode = AsyncMock()

    return {
        "poindexter.utils.json_encoder": json_encoder_mod,
        "poindexter.services.default_author": default_author_mod,
        "poindexter.services.category_resolver": category_resolver_mod,
        "poindexter.services.webhook_delivery_service": webhook_mod,
        "poindexter.services.social_poster": social_mod,
        "poindexter.services.devto_service": devto_mod,
        "poindexter.services.revalidation_service": reval_mod,
        "poindexter.routes.revalidate_routes": legacy_reval_routes,
        "poindexter.services.integrations.operator_notify": operator_notify_mod,
        "poindexter.services.podcast_service": podcast_mod,
    }


class _LazyImportContext:
    """Context manager that injects mock modules for lazy imports, then restores originals."""

    def __init__(self, overrides=None):
        self.stubs = _stub_lazy_imports()
        if overrides:
            for mod_name, mod_mock in overrides.items():
                self.stubs[mod_name] = mod_mock
        self._saved = {}

    def __enter__(self):
        for mod_name, mock_mod in self.stubs.items():
            self._saved[mod_name] = sys.modules.get(mod_name)
            sys.modules[mod_name] = mock_mod
        return self.stubs

    def __exit__(self, *exc):
        for mod_name, original in self._saved.items():
            if original is None:
                sys.modules.pop(mod_name, None)
            else:
                sys.modules[mod_name] = original
        return False


# ---------------------------------------------------------------------------
# PublishResult
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestPublishResult:
    """PublishResult dataclass-like behavior."""

    def test_success_result_to_dict(self):
        r = PublishResult(
            success=True,
            post_id="p1",
            post_slug="my-slug",
            published_url="/posts/my-slug",
            post_title="My Title",
            revalidation_success=True,
            static_export_success=True,
        )
        d = r.to_dict()
        assert d["success"] is True
        assert d["post_id"] == "p1"
        assert d["post_slug"] == "my-slug"
        assert d["error"] is None
        assert d["static_export_success"] is True

    def test_error_result_to_dict(self):
        r = PublishResult(success=False, error="boom")
        d = r.to_dict()
        assert d["success"] is False
        assert d["error"] == "boom"
        assert d["post_id"] is None
        # Default: static_export_success is False on an error result
        assert d["static_export_success"] is False

    def test_static_export_success_defaults_false(self):
        """The new field defaults to False so existing callers keep working
        without having to set it, but the field is always present in to_dict()."""
        r = PublishResult(success=True, post_id="p1")
        assert r.static_export_success is False
        assert r.to_dict()["static_export_success"] is False


# ---------------------------------------------------------------------------
# _parse_json_field
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestParseJsonField:
    """_parse_json_field safely handles strings, dicts, None, and junk."""

    def test_parses_json_string(self):
        assert _parse_json_field('{"a": 1}', "test") == {"a": 1}

    def test_returns_dict_as_is(self):
        d = {"x": 2}
        assert _parse_json_field(d, "test") is d

    def test_returns_empty_for_none(self):
        assert _parse_json_field(None, "test") == {}

    def test_returns_empty_for_empty_string(self):
        assert _parse_json_field("", "test") == {}

    def test_returns_empty_for_invalid_json(self):
        assert _parse_json_field("{bad json", "test") == {}

    def test_returns_empty_for_non_dict_type(self):
        assert _parse_json_field([1, 2], "test") == {}


# ---------------------------------------------------------------------------
# Happy path: publish_post_from_task
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestPublishHappyPath:
    """publish_post_from_task with valid data creates a post and returns success."""

    @pytest.mark.asyncio
    @patch("poindexter.services.static_export_service.export_post", new_callable=AsyncMock)
    @patch("poindexter.services.publish_service._should_run_post_publish_hooks", return_value=False)
    @patch("poindexter.services.publish_service._ping_search_engines", new_callable=AsyncMock)
    @patch("poindexter.services.publish_service._calculate_scheduled_publish_time", new_callable=AsyncMock, return_value=None)
    async def test_creates_post_with_correct_fields(self, mock_sched, mock_ping, mock_hooks, mock_export):
        db = _make_db()
        task = _make_task(
            topic="AI Revolution",
            content="# Great Title\n\nBody text here.",
            result={"seo_description": "A great post", "seo_keywords": ["ai", "ml"]},
        )

        with _LazyImportContext():
            result = await publish_post_from_task(
                db_service=db,
                task=task,
                task_id="aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
                publisher="test-user",
                trigger_revalidation=True,
                queue_social=False,
                site_config=_TEST_SC,
            )

        assert result.success is True
        assert result.post_id == "post-abc-123"
        assert result.post_title == "Great Title"
        assert "great-title" in result.post_slug
        assert result.published_url.startswith("/posts/")

        # Verify create_post was called with the right shape
        db.create_post.assert_awaited_once()
        post_data = db.create_post.call_args[0][0]
        assert post_data["title"] == "Great Title"
        assert post_data["author_id"] == "author-1"
        assert post_data["category_id"] == "cat-1"
        assert post_data["status"] == "published"
        assert post_data["seo_description"] == "A great post"
        assert post_data["seo_keywords"] == "ai, ml"
        # No generated search title on the task: the page title stands in.
        assert post_data["seo_title"] == "Great Title"
        # featured_image_data — sourced from merged task data when
        # source_featured_image populated it. Empty dict when the
        # task didn't carry the blob (this test). Closes the
        # 2026-05-19 jank-audit dead-seam contract.
        assert post_data["featured_image_data"] == {}

    @pytest.mark.asyncio
    @patch("poindexter.services.static_export_service.export_post", new_callable=AsyncMock)
    @patch("poindexter.services.publish_service._should_run_post_publish_hooks", return_value=False)
    @patch("poindexter.services.publish_service._ping_search_engines", new_callable=AsyncMock)
    @patch("poindexter.services.publish_service._calculate_scheduled_publish_time", new_callable=AsyncMock, return_value=None)
    async def test_seo_title_is_the_generated_search_title_not_the_page_title(
        self, mock_sched, mock_ping, mock_hooks, mock_export,
    ):
        """posts.seo_title was the page title until 2026-10-30 (43 live posts
        at 61-106 chars); the SEO atom's fitted search title was discarded."""
        long_title = (
            "Solidigm Will Spend $45 Billion on a US Flash Memory Plant, "
            "and the Timing Is the Story"
        )
        db = _make_db()
        task = _make_task(
            content="Body text here.",
            extra={"title": long_title,
                   "seo_title": "Solidigm Plans $45 Billion US Flash Memory Plant"},
        )
        with _LazyImportContext():
            result = await publish_post_from_task(
                db_service=db, task=task, task_id="aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
                publisher="test-user", trigger_revalidation=False, queue_social=False,
                site_config=_TEST_SC,
            )
        assert result.success is True
        post_data = db.create_post.call_args[0][0]
        assert post_data["title"] == long_title
        assert post_data["seo_title"] == "Solidigm Plans $45 Billion US Flash Memory Plant"

    @pytest.mark.asyncio
    @patch("poindexter.services.static_export_service.export_post", new_callable=AsyncMock)
    @patch("poindexter.services.publish_service._should_run_post_publish_hooks", return_value=False)
    @patch("poindexter.services.publish_service._ping_search_engines", new_callable=AsyncMock)
    @patch("poindexter.services.publish_service._calculate_scheduled_publish_time", new_callable=AsyncMock, return_value=None)
    async def test_threads_featured_image_data_from_task_result(self, mock_sched, mock_ping, mock_hooks, mock_export):
        """image-gen reproducibility blob flows task.result → post_data.

        ``source_featured_image`` writes ``featured_image_data`` into
        the pipeline state, which lands on ``pipeline_versions.stage_data``
        and then on ``task.result`` via the finalize_task hand-off.
        ``publish_post_from_task`` must pluck it through to
        ``content_db.create_post`` so it ends up on
        ``posts.featured_image_data``.

        Note: the fixture below uses historical sdxl_* key names — this
        test is checking opaque pass-through, not the current key schema.
        """
        db = _make_db()
        gen_blob = {
            "source": "sdxl_local",
            "provider_plugin": "image.sdxl_local",
            "sdxl_model": "sdxl_lightning",
            "sdxl_seed": 1234,
            "sdxl_prompt": "editorial illustration",
            "generation_seconds": 2.05,
            "width": 1024,
            "height": 1024,
            "topic": "AI",
        }
        task = _make_task(
            content="# Hello\n\nBody.",
            result={
                "seo_description": "desc",
                "seo_keywords": ["ai"],
                "featured_image_data": gen_blob,
            },
        )

        with _LazyImportContext():
            await publish_post_from_task(
                db_service=db,
                task=task,
                task_id="11111111-2222-3333-4444-555555555555",
                publisher="t",
                trigger_revalidation=False,
                queue_social=False,
                site_config=_TEST_SC,
            )

        db.create_post.assert_awaited_once()
        post_data = db.create_post.call_args[0][0]
        assert post_data["featured_image_data"] == gen_blob

    @pytest.mark.asyncio
    @patch("poindexter.services.static_export_service.export_post", new_callable=AsyncMock)
    @patch("poindexter.services.publish_service._should_run_post_publish_hooks", return_value=False)
    @patch("poindexter.services.publish_service._ping_search_engines", new_callable=AsyncMock)
    @patch("poindexter.services.publish_service._calculate_scheduled_publish_time", new_callable=AsyncMock, return_value=None)
    async def test_featured_image_data_coerces_non_dict_to_empty(self, mock_sched, mock_ping, mock_hooks, mock_export):
        """A legacy non-dict featured_image_data on the task is coerced safely.

        Defensive — stage_data round-trips through JSONB so the value
        should always be a dict on arrival, but the publisher must
        never crash on a string / None.
        """
        db = _make_db()
        task = _make_task(
            content="# Hello\n\nBody.",
            result={
                "seo_description": "desc",
                "seo_keywords": [],
                "featured_image_data": "junk-string-value",
            },
        )

        with _LazyImportContext():
            await publish_post_from_task(
                db_service=db,
                task=task,
                task_id="22222222-2222-3333-4444-555555555555",
                publisher="t",
                trigger_revalidation=False,
                queue_social=False,
                site_config=_TEST_SC,
            )

        post_data = db.create_post.call_args[0][0]
        assert post_data["featured_image_data"] == {}

    @pytest.mark.asyncio
    @patch("poindexter.services.static_export_service.export_post", new_callable=AsyncMock)
    @patch("poindexter.services.publish_service._should_run_post_publish_hooks", return_value=False)
    @patch("poindexter.services.publish_service._ping_search_engines", new_callable=AsyncMock)
    @patch("poindexter.services.publish_service._calculate_scheduled_publish_time", new_callable=AsyncMock, return_value=None)
    async def test_metadata_pipeline_task_id_stamped_on_insert(
        self, mock_sched, mock_ping, mock_hooks, mock_export,
    ):
        """The 2026-05-28 status-sync fix: every post inserted via
        ``publish_post_from_task`` must carry the source task_id in
        ``metadata.pipeline_task_id``. This is the canonical seam back
        to ``pipeline_tasks`` per ``feedback_filter_on_seams_not_slugs``
        — ``scheduled_publisher`` reads it to keep ``pipeline_tasks.status``
        in lockstep with ``posts.status`` promotions. Before this stamp
        existed, posts published 2026-05-26/27 left their tasks stuck at
        ``approved`` forever, making ``poindexter tasks list`` lie to the
        operator."""
        db = _make_db()
        task = _make_task(
            content="# Hello\n\nBody.",
            result={"seo_description": "desc", "seo_keywords": ["ai"]},
        )
        tid = "deadbeef-cafe-1234-5678-abcdef012345"

        with _LazyImportContext():
            await publish_post_from_task(
                db_service=db, task=task, task_id=tid,
                publisher="t", trigger_revalidation=False,
                queue_social=False,
                site_config=_TEST_SC,
            )

        post_data = db.create_post.call_args[0][0]
        assert "metadata" in post_data, (
            "publish_post_from_task must populate post_data['metadata']"
        )
        assert isinstance(post_data["metadata"], dict)
        assert post_data["metadata"].get("pipeline_task_id") == tid, (
            f"Expected metadata.pipeline_task_id={tid!r}, got "
            f"{post_data['metadata'].get('pipeline_task_id')!r}"
        )

    @pytest.mark.asyncio
    @patch("poindexter.services.static_export_service.export_post", new_callable=AsyncMock)
    @patch("poindexter.services.publish_service._should_run_post_publish_hooks", return_value=False)
    @patch("poindexter.services.publish_service._ping_search_engines", new_callable=AsyncMock)
    @patch("poindexter.services.publish_service._calculate_scheduled_publish_time", new_callable=AsyncMock, return_value=None)
    async def test_metadata_pipeline_task_id_preserves_existing_keys(
        self, mock_sched, mock_ping, mock_hooks, mock_export,
    ):
        """Stamping pipeline_task_id must not clobber other metadata keys
        the task may have brought along (devto_*, featured_image
        provenance, etc.). The merge happens in-place on the dict from
        the task's merged result/task_metadata."""
        db = _make_db()
        task = _make_task(
            content="# Hello\n\nBody.",
            result={
                "seo_description": "desc",
                "seo_keywords": [],
                "metadata": {"devto_status": "queued", "custom_key": "x"},
            },
        )
        tid = "11111111-2222-3333-4444-555566667777"

        with _LazyImportContext():
            await publish_post_from_task(
                db_service=db, task=task, task_id=tid,
                publisher="t", trigger_revalidation=False,
                queue_social=False,
                site_config=_TEST_SC,
            )

        post_data = db.create_post.call_args[0][0]
        meta = post_data["metadata"]
        assert meta.get("pipeline_task_id") == tid
        assert meta.get("devto_status") == "queued"
        assert meta.get("custom_key") == "x"

    @pytest.mark.asyncio
    async def test_idempotency_guard_skips_duplicate(self):
        """If a post already exists for this task, return success without creating another."""
        db = _make_db()
        # Simulate existing post matching the task_id suffix in slug
        task_id = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
        existing_row = {"id": "existing-post-id", "slug": f"great-title-{task_id[:8]}", "title": "Great Title"}
        db.pool.fetchrow = AsyncMock(return_value=existing_row)
        task = _make_task()

        result = await publish_post_from_task(
            db_service=db, task=task, task_id=task_id, queue_social=False,
            site_config=_TEST_SC,
        )

        assert result.success is True
        assert result.post_id == "existing-post-id"
        assert result.post_slug == f"great-title-{task_id[:8]}"
        db.create_post.assert_not_awaited()  # No new post created

    @pytest.mark.asyncio
    @patch("poindexter.services.static_export_service.export_post", new_callable=AsyncMock)
    async def test_promote_existing_approved_revalidates(self, mock_export):
        """Glad-Labs/poindexter#575: promoting an existing *approved* post to
        published must ISR-revalidate (not only static-export), so the post
        appears in nav + sitemap — not just on its own URL. The 2026-05-27
        fix added the inline export_post but missed the revalidate, leaving
        index pages stale after a `tasks publish` promote.
        """
        mock_export.return_value = True
        db = _make_db()
        task_id = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
        slug = f"great-title-{task_id[:8]}"
        # status='approved' (vs the no-status row above) takes the PROMOTE
        # branch rather than the skip-duplicate branch.
        db.pool.fetchrow = AsyncMock(return_value={
            "id": "existing-post-id", "slug": slug,
            "title": "Great Title", "status": "approved",
        })
        task = _make_task()

        reval_mod = MagicMock()
        reval_mod.trigger_isr_revalidate = AsyncMock(return_value=True)
        with _LazyImportContext(overrides={"poindexter.services.revalidation_service": reval_mod}):
            result = await publish_post_from_task(
                db_service=db, task=task, task_id=task_id, queue_social=False,
                site_config=_TEST_SC,
            )

        assert result.success is True
        assert result.post_id == "existing-post-id"
        # The fix: promote path now reports + actually fires revalidation.
        assert result.revalidation_success is True
        reval_mod.trigger_isr_revalidate.assert_awaited_once()
        assert reval_mod.trigger_isr_revalidate.await_args.args[0] == slug
        mock_export.assert_awaited_once()  # static export still happens too
        db.create_post.assert_not_awaited()

    @pytest.mark.asyncio
    @patch("poindexter.services.publish_service._should_run_post_publish_hooks", return_value=False)
    @patch("poindexter.services.publish_service._ping_search_engines", new_callable=AsyncMock)
    @patch("poindexter.services.publish_service._calculate_scheduled_publish_time", new_callable=AsyncMock, return_value=None)
    async def test_updates_task_status_to_published(self, mock_sched, mock_ping, mock_hooks):
        db = _make_db()
        task = _make_task()

        with _LazyImportContext():
            await publish_post_from_task(
                db_service=db, task=task, task_id="tid-12345678", queue_social=False,
                site_config=_TEST_SC,
            )

        db.update_task_status.assert_awaited_once()
        call_args = db.update_task_status.call_args
        assert call_args[0][0] == "tid-12345678"
        assert call_args[0][1] == "published"

    @pytest.mark.asyncio
    @patch("poindexter.services.publish_service._should_run_post_publish_hooks", return_value=False)
    @patch("poindexter.services.publish_service._ping_search_engines", new_callable=AsyncMock)
    @patch("poindexter.services.publish_service._calculate_scheduled_publish_time", new_callable=AsyncMock, return_value=None)
    async def test_slug_format(self, mock_sched, mock_ping, mock_hooks):
        """Slug is lowercase, hyphenated, with task_id suffix."""
        db = _make_db()
        task = _make_task(content="# My Cool Post!\n\nBody here.")
        tid = "abcd1234-0000-0000-0000-000000000000"

        with _LazyImportContext():
            result = await publish_post_from_task(
                db_service=db, task=task, task_id=tid, queue_social=False,
                site_config=_TEST_SC,
            )

        assert result.success is True
        assert result.post_slug.endswith("-abcd1234")
        assert "my-cool-post" in result.post_slug


# ---------------------------------------------------------------------------
# Missing content
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestPublishMissingContent:
    """publish_post_from_task returns error when content or topic is missing."""

    @pytest.mark.asyncio
    async def test_missing_content_returns_error(self):
        db = _make_db()
        task = _make_task(topic="AI", content="")

        result = await publish_post_from_task(
            db_service=db, task=task, task_id="tid-00000000", site_config=_TEST_SC,
        )

        assert result.success is False
        assert "Missing content or topic" in result.error
        db.create_post.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_missing_topic_returns_error(self):
        db = _make_db()
        task = _make_task(topic="", content="")

        result = await publish_post_from_task(
            db_service=db, task=task, task_id="tid-00000001", site_config=_TEST_SC,
        )

        assert result.success is False
        assert "Missing content or topic" in result.error

    @pytest.mark.asyncio
    @patch("poindexter.services.publish_service._should_run_post_publish_hooks", return_value=False)
    @patch("poindexter.services.publish_service._ping_search_engines", new_callable=AsyncMock)
    @patch("poindexter.services.publish_service._calculate_scheduled_publish_time", new_callable=AsyncMock, return_value=None)
    async def test_content_from_result_fallback(self, mock_sched, mock_ping, mock_hooks):
        """Content found in result.draft_content when task.content is empty."""
        db = _make_db()
        task = _make_task(
            topic="Robots",
            content="",
            result={"draft_content": "# Robot Post\n\nRobots are cool."},
        )

        with _LazyImportContext():
            result = await publish_post_from_task(
                db_service=db, task=task, task_id="tid-fallback", queue_social=False,
                site_config=_TEST_SC,
            )

        assert result.success is True
        assert result.post_title == "Robot Post"


# ---------------------------------------------------------------------------
# DB failure on create_post
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestPublishDbFailure:
    """create_post raising an exception returns a clean error."""

    @pytest.mark.asyncio
    @patch("poindexter.services.publish_service._should_run_post_publish_hooks", return_value=False)
    @patch("poindexter.services.publish_service._ping_search_engines", new_callable=AsyncMock)
    @patch("poindexter.services.publish_service._calculate_scheduled_publish_time", new_callable=AsyncMock, return_value=None)
    async def test_create_post_exception_returns_error(self, mock_sched, mock_ping, mock_hooks):
        db = _make_db()
        db.create_post = AsyncMock(side_effect=RuntimeError("connection lost"))
        task = _make_task()

        with _LazyImportContext():
            result = await publish_post_from_task(
                db_service=db, task=task, task_id="tid-fail", queue_social=False,
                site_config=_TEST_SC,
            )

        assert result.success is False
        assert "connection lost" in result.error


# ---------------------------------------------------------------------------
# Scheduling logic: _calculate_scheduled_publish_time
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestSchedulingLogic:
    """_calculate_scheduled_publish_time spacing and daily-cap logic."""

    @pytest.mark.asyncio
    async def test_no_posts_today_returns_none(self):
        """Under daily cap with zero posts today -> publish immediately."""
        db = _make_db(today_count=0, latest_today=None)
        result = await _calculate_scheduled_publish_time(db)
        assert result is None

    @pytest.mark.asyncio
    async def test_under_cap_with_enough_spacing_returns_none(self):
        """Under cap and last post was 5 hours ago (spacing=4) -> publish now."""
        five_hours_ago = datetime.now(timezone.utc) - timedelta(hours=5)
        db = _make_db(today_count=1, latest_today=five_hours_ago, spacing_hours="4")
        result = await _calculate_scheduled_publish_time(db)
        assert result is None

    @pytest.mark.asyncio
    async def test_under_cap_within_spacing_returns_future(self):
        """Under cap but last post was recent (spacing=4) -> returns future time.

        We set latest_today to (now - 1 hour) so that earliest_next = now + 3h,
        which is definitely in the future AND on the same UTC day (we use a
        short spacing of 4h and only 1h ago, so 3h ahead stays within the day
        unless we're very close to midnight -- handled by the fallback branch).
        """
        now = datetime.now(timezone.utc)
        latest = now - timedelta(hours=1)
        earliest_next = latest + timedelta(hours=4)  # now + 3h

        db = _make_db(today_count=1, latest_today=latest, spacing_hours="4")
        result = await _calculate_scheduled_publish_time(db)

        assert result is not None
        assert result > now
        # If spacing stays within today, we get the exact spaced time
        if earliest_next.date() == now.date():
            assert abs((result - earliest_next).total_seconds()) < 5
        else:
            # Near midnight: code falls through to next-day scheduler
            assert result.date() >= (now + timedelta(days=1)).date()

    @pytest.mark.asyncio
    async def test_naive_datetime_gets_utc_timezone(self):
        """If DB returns a naive datetime, it should be treated as UTC."""
        one_hour_ago = datetime.utcnow() - timedelta(hours=1)
        db = _make_db(today_count=1, latest_today=one_hour_ago, spacing_hours="4")
        result = await _calculate_scheduled_publish_time(db)
        assert result is not None
        assert result.tzinfo is not None

    @pytest.mark.asyncio
    async def test_daily_cap_reached_schedules_future(self):
        """At daily cap (3/3) -> schedules for a future date."""
        db = _make_db(today_count=3, max_per_day="3")

        # For the next-day query, return 0 posts so it picks that day
        next_day_conn = AsyncMock()
        next_day_conn.fetchrow = AsyncMock(return_value={"cnt": 0, "latest": None})
        next_day_ctx = AsyncMock()
        next_day_ctx.__aenter__ = AsyncMock(return_value=next_day_conn)
        next_day_ctx.__aexit__ = AsyncMock(return_value=False)

        # First acquire() is for the today query (already returns cnt=3),
        # second acquire() is for the next-day query.
        call_count = 0
        today_ctx = db.pool.acquire()  # grab the original context

        def _acquire():
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return today_ctx
            return next_day_ctx

        db.pool.acquire = MagicMock(side_effect=_acquire)

        result = await _calculate_scheduled_publish_time(db)
        assert result is not None
        tomorrow = (datetime.now(timezone.utc) + timedelta(days=1)).date()
        assert result.date() >= tomorrow
        # Should be in the 8-18 UTC window
        assert 8 <= result.hour <= 18

    @pytest.mark.asyncio
    async def test_settings_lookup_failure_returns_none(self):
        """If get_setting_value raises, fall through to immediate publish."""
        db = _make_db()
        db.get_setting_value = AsyncMock(side_effect=RuntimeError("settings dead"))
        result = await _calculate_scheduled_publish_time(db)
        assert result is None

    @pytest.mark.asyncio
    async def test_db_query_failure_returns_none(self):
        """If the pool query fails, fall through to immediate publish."""
        db = _make_db()
        conn = AsyncMock()
        conn.fetchrow = AsyncMock(side_effect=RuntimeError("connection reset"))
        ctx = AsyncMock()
        ctx.__aenter__ = AsyncMock(return_value=conn)
        ctx.__aexit__ = AsyncMock(return_value=False)
        db.pool.acquire = MagicMock(return_value=ctx)

        result = await _calculate_scheduled_publish_time(db)
        assert result is None


# ---------------------------------------------------------------------------
# Search engine ping is fire-and-forget
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestSearchEnginePing:
    """_ping_search_engines failures don't propagate."""

    @pytest.mark.asyncio
    async def test_ping_failure_does_not_raise(self):
        """Even if httpx calls fail, the function completes silently."""

        from poindexter.services.publish_service import _ping_search_engines

        mock_client = AsyncMock()
        mock_client.get = AsyncMock(side_effect=Exception("network down"))

        with patch("httpx.AsyncClient") as mock_cls:
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            # Should not raise
            await _ping_search_engines("https://gladlabs.io", "https://gladlabs.io/posts/test", site_config=_TEST_SC)

    @staticmethod
    async def _ping(site_url, *, key="k3y", sitemap_ping="https://engine.example/ping"):
        from poindexter.services.publish_service import _ping_search_engines

        sc = SiteConfig(initial_config={"google_sitemap_ping_url": sitemap_ping})
        sc.get_secret = AsyncMock(return_value=key)  # type: ignore[method-assign]
        mock_client = AsyncMock()
        mock_client.get = AsyncMock(return_value=MagicMock(status_code=200))
        with patch("httpx.AsyncClient") as mock_cls:
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)
            await _ping_search_engines(site_url, f"{site_url}/posts/test", site_config=sc)
        return [c.args[0] for c in mock_client.get.await_args_list]

    @pytest.mark.asyncio
    async def test_a_public_site_with_a_key_pings_both(self):
        urls = await self._ping("https://gladlabs.io")
        assert urls == ["https://api.indexnow.org/indexnow", "https://engine.example/ping"]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("site_url", [
        "http://localhost:8002/site",
        "http://127.0.0.1:8002",
        "http://192.168.1.20",
        "http://10.0.0.5:3000",
        "http://[::1]:8002",
        "http://worker:8002",
        "http://nas.local",
        "http://box.home.arpa",
        "",
    ])
    async def test_a_site_no_engine_can_reach_is_never_announced(self, site_url):
        """poindexter#1123: a fresh install's local preview URL went to
        IndexNow and Google on every immediate publish."""
        assert await self._ping(site_url) == []

    @pytest.mark.asyncio
    async def test_no_indexnow_key_skips_only_indexnow(self):
        urls = await self._ping("https://gladlabs.io", key="")
        assert urls == ["https://engine.example/ping"]

    @pytest.mark.asyncio
    async def test_the_sitemap_ping_is_off_by_default(self):
        """Google's /ping answers 404; the default no longer calls it."""
        from poindexter.services.settings_defaults import DEFAULTS

        assert DEFAULTS["google_sitemap_ping_url"] == ""
        urls = await self._ping("https://gladlabs.io", sitemap_ping="")
        assert urls == ["https://api.indexnow.org/indexnow"]


# ---------------------------------------------------------------------------
# Dev.to cross-post is non-blocking
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestDevtoCrossPost:
    """Dev.to cross-post failure doesn't break the publish flow."""

    @pytest.mark.asyncio
    @patch("poindexter.services.publish_service._should_run_post_publish_hooks", return_value=False)
    @patch("poindexter.services.publish_service._ping_search_engines", new_callable=AsyncMock)
    @patch("poindexter.services.publish_service._calculate_scheduled_publish_time", new_callable=AsyncMock, return_value=None)
    async def test_devto_import_failure_still_succeeds(self, mock_sched, mock_ping, mock_hooks):
        """If DevToCrossPostService init fails, publish still succeeds."""
        db = _make_db()
        task = _make_task()

        # Override devto_service to raise on import
        devto_mod = MagicMock()
        devto_mod.DevToCrossPostService = MagicMock(side_effect=ImportError("no devto"))

        with _LazyImportContext(overrides={"poindexter.services.devto_service": devto_mod}):
            result = await publish_post_from_task(
                db_service=db, task=task, task_id="tid-devto", queue_social=False,
                site_config=_TEST_SC,
            )

        assert result.success is True


# ---------------------------------------------------------------------------
# Scheduled publish time is applied to post_data
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestScheduledPublishApplied:
    """When scheduling returns a future time, it gets set on the post."""

    @pytest.mark.asyncio
    @patch("poindexter.services.publish_service._should_run_post_publish_hooks", return_value=False)
    @patch("poindexter.services.publish_service._ping_search_engines", new_callable=AsyncMock)
    async def test_scheduled_time_set_on_post_data(self, mock_ping, mock_hooks):
        # honor_pacing=True opts into the scheduling path. The default
        # changed to False in commit 3f60ec4c because human approval is
        # the gate — callers that want pacing must opt in explicitly.
        future_time = datetime.now(timezone.utc) + timedelta(hours=10)
        db = _make_db()
        task = _make_task()

        with (
            patch(
                "poindexter.services.publish_service._calculate_scheduled_publish_time",
                new_callable=AsyncMock, return_value=future_time,
            ),
            _LazyImportContext(),
        ):
            result = await publish_post_from_task(
                db_service=db, task=task, task_id="tid-sched",
                queue_social=False, honor_pacing=True,
                site_config=_TEST_SC,
            )

        assert result.success is True
        post_data = db.create_post.call_args[0][0]
        assert post_data["published_at"] == future_time

    @pytest.mark.asyncio
    @patch("poindexter.services.publish_service._should_run_post_publish_hooks", return_value=False)
    @patch("poindexter.services.publish_service._ping_search_engines", new_callable=AsyncMock)
    async def test_no_schedule_means_no_published_at_key(self, mock_ping, mock_hooks):
        db = _make_db()
        task = _make_task()

        with (
            patch(
                "poindexter.services.publish_service._calculate_scheduled_publish_time",
                new_callable=AsyncMock, return_value=None,
            ),
            _LazyImportContext(),
        ):
            await publish_post_from_task(
                db_service=db, task=task, task_id="tid-nosched",
                queue_social=False, honor_pacing=True,
                site_config=_TEST_SC,
            )

        post_data = db.create_post.call_args[0][0]
        assert "published_at" not in post_data


# ---------------------------------------------------------------------------
# Webhook emission is non-blocking
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestWebhookNonBlocking:
    """Webhook failure doesn't break publish."""

    @pytest.mark.asyncio
    @patch("poindexter.services.publish_service._should_run_post_publish_hooks", return_value=False)
    @patch("poindexter.services.publish_service._ping_search_engines", new_callable=AsyncMock)
    @patch("poindexter.services.publish_service._calculate_scheduled_publish_time", new_callable=AsyncMock, return_value=None)
    async def test_webhook_failure_still_succeeds(self, mock_sched, mock_ping, mock_hooks):
        db = _make_db()
        task = _make_task()

        webhook_mod = MagicMock()
        webhook_mod.emit_webhook_event = AsyncMock(side_effect=RuntimeError("webhook dead"))

        with _LazyImportContext(overrides={"poindexter.services.webhook_delivery_service": webhook_mod}):
            result = await publish_post_from_task(
                db_service=db, task=task, task_id="tid-webhook", queue_social=False,
                site_config=_TEST_SC,
            )

        assert result.success is True


# ---------------------------------------------------------------------------
# ISR revalidation
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestRevalidation:
    """ISR revalidation behavior."""

    @pytest.mark.asyncio
    @patch("poindexter.services.publish_service._should_run_post_publish_hooks", return_value=False)
    @patch("poindexter.services.publish_service._ping_search_engines", new_callable=AsyncMock)
    @patch("poindexter.services.publish_service._calculate_scheduled_publish_time", new_callable=AsyncMock, return_value=None)
    async def test_revalidation_success_reflected_in_result(self, mock_sched, mock_ping, mock_hooks):
        db = _make_db()
        task = _make_task()

        # #327: publish_service now imports trigger_isr_revalidate from
        # services.revalidation_service (not the legacy
        # trigger_nextjs_revalidation). Stub both so this test stays
        # valid regardless of which symbol is referenced inside.
        reval_mod = MagicMock()
        reval_mod.trigger_nextjs_revalidation = AsyncMock(return_value=True)
        reval_mod.trigger_isr_revalidate = AsyncMock(return_value=True)

        with _LazyImportContext(overrides={"poindexter.services.revalidation_service": reval_mod}):
            result = await publish_post_from_task(
                db_service=db, task=task, task_id="tid-reval",
                trigger_revalidation=True, queue_social=False,
                site_config=_TEST_SC,
            )

        assert result.success is True
        assert result.revalidation_success is True

    @pytest.mark.asyncio
    @patch("poindexter.services.publish_service._should_run_post_publish_hooks", return_value=False)
    @patch("poindexter.services.publish_service._ping_search_engines", new_callable=AsyncMock)
    @patch("poindexter.services.publish_service._calculate_scheduled_publish_time", new_callable=AsyncMock, return_value=None)
    async def test_revalidation_skipped_when_disabled(self, mock_sched, mock_ping, mock_hooks):
        db = _make_db()
        task = _make_task()

        with _LazyImportContext():
            result = await publish_post_from_task(
                db_service=db, task=task, task_id="tid-noreval",
                trigger_revalidation=False, queue_social=False,
                site_config=_TEST_SC,
            )

        assert result.success is True
        assert result.revalidation_success is False


# ===========================================================================
# Coverage fills for previously-untested helpers + fire_post_distribution_hooks
# ===========================================================================
#
# Targets the 277 uncovered lines reported by:
#   pytest --cov=services.publish_service ... → 48% baseline
# Specifically:
#   - _queue_embed: the embed is the only background task Phase 8 schedules
#     (the cloud sync it once queued beside it was removed)
#   - 203-224: _embed_published_post happy path + provider-missing skip
#   - 1066-1236: fire_post_distribution_hooks (entire function)


# ---------------------------------------------------------------------------
# _queue_embed
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestQueueEmbed:
    """Phase 8 of the publish tail queues the pgvector embed, and only that.

    ``_queue_embed`` used to schedule a cloud-DB push (``_sync_published_post``)
    beside the embed. That push had no target: on a stock stack both of its
    pools resolved to the one local database and it upserted each post over
    itself. Glad-Labs/poindexter#1112 removed it, so the embed is the only
    background task this helper may schedule.
    """

    _POST = ("post-xyz", "Title", "An excerpt", "body text")

    @patch("poindexter.services.publish_service._should_run_post_publish_hooks", return_value=False)
    def test_no_ops_when_hooks_are_off(self, _hooks):
        from poindexter.services.publish_service import _queue_embed
        background_tasks = MagicMock()

        with patch("poindexter.services.publish_service._spawn_background") as spawn:
            _queue_embed(MagicMock(), background_tasks, *self._POST)

        background_tasks.add_task.assert_not_called()
        spawn.assert_not_called()

    @patch("poindexter.services.publish_service._should_run_post_publish_hooks", return_value=True)
    def test_queues_only_the_embed_on_fastapi_background_tasks(self, _hooks):
        from poindexter.services.publish_service import _embed_published_post, _queue_embed
        db = MagicMock()
        background_tasks = MagicMock()

        _queue_embed(db, background_tasks, *self._POST, site_config=_TEST_SC)

        background_tasks.add_task.assert_called_once()
        func, *args = background_tasks.add_task.call_args.args
        assert func is _embed_published_post
        assert args == [
            db,
            {"id": "post-xyz", "title": "Title", "excerpt": "An excerpt", "content": "body text"},
            _TEST_SC,
        ]

    @patch("poindexter.services.publish_service._should_run_post_publish_hooks", return_value=True)
    def test_spawns_only_the_embed_without_background_tasks(self, _hooks):
        from poindexter.services.publish_service import _queue_embed

        with patch(
            "poindexter.services.publish_service._embed_published_post", new_callable=MagicMock,
        ) as embed, patch("poindexter.services.publish_service._spawn_background") as spawn:
            _queue_embed(MagicMock(), None, *self._POST)

        embed.assert_called_once()
        spawn.assert_called_once()
        assert spawn.call_args.kwargs["name"] == "embed_published_post(post-xyz)"


# ---------------------------------------------------------------------------
# _embed_published_post
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestEmbedPublishedPost:
    """pgvector embedding of a freshly-published post (RAG fodder).

    Coverage target: lines 203-224 of services/publish_service.py.
    """

    @pytest.mark.asyncio
    async def test_skips_when_embeddings_db_unavailable(self):
        from poindexter.services.publish_service import _embed_published_post
        db = MagicMock()
        db.embeddings = None
        # Should no-op silently
        await _embed_published_post(db, {"id": "p", "title": "t", "content": "c"})

    @pytest.mark.asyncio
    async def test_skips_when_ollama_provider_not_registered(self):
        from poindexter.services.publish_service import _embed_published_post
        db = MagicMock()
        db.embeddings = MagicMock()

        registry_mod = MagicMock()
        registry_mod.get_all_llm_providers = MagicMock(return_value=[])  # no ollama
        embed_svc_mod = MagicMock()

        with patch.dict(sys.modules, {
            "poindexter.plugins.registry": registry_mod,
            "poindexter.services.embedding_service": embed_svc_mod,
        }):
            await _embed_published_post(db, {"id": "p", "title": "t", "content": "c"})

    @pytest.mark.asyncio
    async def test_happy_path_embeds_post(self):
        from poindexter.services.publish_service import _embed_published_post
        db = MagicMock()
        db.embeddings = MagicMock()

        ollama_provider = MagicMock()
        ollama_provider.name = "ollama_native"
        registry_mod = MagicMock()
        registry_mod.get_all_llm_providers = MagicMock(return_value=[ollama_provider])

        embed_instance = MagicMock()
        embed_instance.embed_post = AsyncMock()
        embed_svc_mod = MagicMock()
        embed_svc_mod.EmbeddingService = MagicMock(return_value=embed_instance)

        post = {"id": "p1", "title": "Title", "content": "body"}
        with patch.dict(sys.modules, {
            "poindexter.plugins.registry": registry_mod,
            "poindexter.services.embedding_service": embed_svc_mod,
        }):
            await _embed_published_post(db, post)

        embed_instance.embed_post.assert_awaited_once_with(post)

    @pytest.mark.asyncio
    async def test_swallows_embedding_exception(self):
        """Embedding failure is non-fatal — the published post is already live."""
        from poindexter.services.publish_service import _embed_published_post
        db = MagicMock()
        db.embeddings = MagicMock()

        registry_mod = MagicMock()
        registry_mod.get_all_llm_providers = MagicMock(side_effect=RuntimeError("registry boom"))
        embed_svc_mod = MagicMock()

        with patch.dict(sys.modules, {
            "poindexter.plugins.registry": registry_mod,
            "poindexter.services.embedding_service": embed_svc_mod,
        }):
            # Must not raise
            await _embed_published_post(db, {"id": "p", "title": "t", "content": "c"})


# ---------------------------------------------------------------------------
# fire_post_distribution_hooks — distribution re-trigger
# ---------------------------------------------------------------------------


def _make_post_row(
    *, post_id="post-1", title="My Title", slug="my-title",
    content="body", excerpt="excerpt", keywords="ai,ml",
    media: list[str] | None = None,
):
    return {
        "id": post_id,
        "title": title,
        "slug": slug,
        "content": content,
        "excerpt": excerpt,
        "seo_keywords": keywords,
        "media_to_generate": media or [],
    }


def _make_pool_for_fire(post_row, pending_gates: bool = False, status_flip: bool = True):
    """Build a pool that:
    - First acquire(): SELECT post by id → returns post_row
    - Second acquire(): UPDATE posts SET status='published' → returns 'UPDATE 1' or 'UPDATE 0'
      AND in the same conn.transaction(), a second execute for the
      pipeline_tasks status sync (2026-05-28 fix).

    Note: ``pending_gates`` parameter is retained for call-site compatibility
    but ignored — gate checks were removed in poindexter#559.
    """
    # Connections for each acquire() — same conn instance, but separate
    # fetchrow / execute return values per call.
    conn = AsyncMock()
    conn.fetchrow = AsyncMock(side_effect=[post_row])
    # The status-flip UPDATE returns "UPDATE 1"/"UPDATE 0" depending on
    # whether the row was at awaiting_gates. The pipeline_tasks sync
    # UPDATE inside the same transaction returns a benign default — the
    # caller only inspects the first execute's return value.
    conn.execute = AsyncMock(return_value="UPDATE 1" if status_flip else "UPDATE 0")
    # 2026-05-28: fire_post_distribution_hooks wraps the status flip in
    # ``async with conn.transaction()`` to atomically sync
    # pipeline_tasks.status. The mock must yield a real async context
    # manager so the publisher doesn't crash entering it.
    txn_cm = MagicMock()
    txn_cm.__aenter__ = AsyncMock(return_value=conn)
    txn_cm.__aexit__ = AsyncMock(return_value=False)
    conn.transaction = MagicMock(return_value=txn_cm)

    ctx = AsyncMock()
    ctx.__aenter__ = AsyncMock(return_value=conn)
    ctx.__aexit__ = AsyncMock(return_value=False)
    pool = MagicMock()
    pool.acquire = MagicMock(return_value=ctx)
    return pool, conn


@pytest.mark.unit
class TestFirePostDistributionHooks:
    """fire_post_distribution_hooks re-fires distribution hooks.

    Coverage target: lines 1051-1236 (the entire function).
    """

    @pytest.mark.asyncio
    async def test_returns_post_not_found_when_select_returns_none(self):
        from poindexter.services.publish_service import fire_post_distribution_hooks
        # fetchrow (post lookup) → None
        conn = AsyncMock()
        conn.fetchrow = AsyncMock(side_effect=[None])
        ctx = AsyncMock()
        ctx.__aenter__ = AsyncMock(return_value=conn)
        ctx.__aexit__ = AsyncMock(return_value=False)
        pool = MagicMock()
        pool.acquire = MagicMock(return_value=ctx)

        db = MagicMock()
        db.pool = pool

        result = await fire_post_distribution_hooks(db, "ghost-post", site_config=_TEST_SC)
        assert result == {"fired": False, "reason": "post_not_found"}

    @pytest.mark.asyncio
    @patch("poindexter.services.publish_service._should_run_post_publish_hooks", return_value=False)
    async def test_happy_path_flips_status_and_leaves_devto_to_the_job(self, _hooks):
        from poindexter.services.publish_service import fire_post_distribution_hooks
        post_row = _make_post_row()
        pool, _conn = _make_pool_for_fire(post_row, pending_gates=False, status_flip=True)
        db = MagicMock()
        db.pool = pool

        # All the lazy imports
        social_mod = MagicMock()
        devto_instance = AsyncMock()
        devto_instance.cross_post_by_post_id = AsyncMock()
        devto_mod = MagicMock()
        devto_mod.DevToCrossPostService = MagicMock(return_value=devto_instance)
        export_mod = MagicMock()
        export_mod.export_post = AsyncMock()
        reval_mod = MagicMock()
        reval_mod.trigger_isr_revalidate = AsyncMock(return_value=True)

        with patch.dict(sys.modules, {
            "poindexter.services.social_poster": social_mod,
            "poindexter.services.devto_service": devto_mod,
            "poindexter.services.static_export_service": export_mod,
            "poindexter.services.revalidation_service": reval_mod,
        }):
            result = await fire_post_distribution_hooks(db, "post-1", site_config=_TEST_SC)

        assert result["fired"] is True
        assert result["status_flipped"] is True
        # social distribution moved to the social.generate_drafts atom (Postiz);
        # gate-clear no longer re-fires it (legacy path removed 2026-06-29).
        assert "social" not in result["hooks"]
        # Dev.to is the cross-post job's to send (content-type + quality
        # gate); no publish seam fires it.
        assert "devto" not in result["hooks"]
        assert "static_export" in result["hooks"]
        assert "isr_revalidate" in result["hooks"]
        # search_engines hook also fires (uses site_config.require)
        assert "search_engines" in result["hooks"]

    @pytest.mark.asyncio
    @patch("poindexter.services.publish_service._should_run_post_publish_hooks", return_value=False)
    async def test_no_status_flip_when_post_already_published(self, _hooks):
        """If the UPDATE returns 'UPDATE 0' (post not in awaiting_gates),
        status_flipped is NOT in the response and static_export/ISR don't fire
        (since they're inside the UPDATE-1 branch)."""
        from poindexter.services.publish_service import fire_post_distribution_hooks
        post_row = _make_post_row()
        pool, _conn = _make_pool_for_fire(post_row, pending_gates=False, status_flip=False)
        db = MagicMock()
        db.pool = pool

        social_mod = MagicMock()
        devto_mod = MagicMock()
        devto_mod.DevToCrossPostService = MagicMock(return_value=AsyncMock(
            cross_post_by_post_id=AsyncMock(),
        ))

        with patch.dict(sys.modules, {
            "poindexter.services.social_poster": social_mod,
            "poindexter.services.devto_service": devto_mod,
        }):
            result = await fire_post_distribution_hooks(db, "post-1", site_config=_TEST_SC)

        assert result["fired"] is True
        assert "status_flipped" not in result
        assert "static_export" not in result["hooks"]
        assert "isr_revalidate" not in result["hooks"]
        # The other hooks still fire — they're outside the UPDATE-1 branch. social moved to
        # the social.generate_drafts atom (Postiz) — no longer a gate-clear hook.
        assert "social" not in result["hooks"]
        # Dev.to is the cross-post job's to send (content-type + quality
        # gate); no publish seam fires it.
        assert "devto" not in result["hooks"]

    @pytest.mark.asyncio
    @patch("poindexter.services.publish_service._should_run_post_publish_hooks", return_value=True)
    async def test_does_not_fire_media_generation_on_distribution_trigger(self, _hooks):
        """Media generation is the gate driver's job (poindexter#24) —
        fire_post_distribution_hooks must NOT (re)generate podcast/video/short,
        only re-fire distribution (social/devto/static)."""
        from poindexter.services.publish_service import fire_post_distribution_hooks

        post_row = _make_post_row(media=["podcast", "video", "short"])
        pool, _conn = _make_pool_for_fire(post_row, pending_gates=False, status_flip=False)
        db = MagicMock()
        db.pool = pool

        social_mod = MagicMock()
        devto_mod = MagicMock()
        devto_mod.DevToCrossPostService = MagicMock(return_value=AsyncMock(
            cross_post_by_post_id=AsyncMock(),
        ))

        with patch.dict(sys.modules, {
            "poindexter.services.social_poster": social_mod,
            "poindexter.services.devto_service": devto_mod,
        }):
            result = await fire_post_distribution_hooks(db, "post-1", site_config=_TEST_SC)

        # No media regeneration on publish.
        assert "podcast" not in result["hooks"]
        assert "video" not in result["hooks"]
        assert "short" not in result["hooks"]
        # Distribution still fires (only media-gen was removed). social moved to
        # the social.generate_drafts atom (Postiz) — no longer a gate-clear hook.
        assert "social" not in result["hooks"]
        # Dev.to is the cross-post job's to send (content-type + quality
        # gate); no publish seam fires it.
        assert "devto" not in result["hooks"]

    @pytest.mark.asyncio
    @patch("poindexter.services.publish_service._should_run_post_publish_hooks", return_value=False)
    async def test_swallows_individual_hook_failures(self, _hooks):
        """Each hook is wrapped in try/except — one failure doesn't kill the rest."""
        from poindexter.services.publish_service import fire_post_distribution_hooks
        post_row = _make_post_row()
        pool, _conn = _make_pool_for_fire(post_row, pending_gates=False, status_flip=False)
        db = MagicMock()
        db.pool = pool

        # devto raises, the search-engine ping succeeds — overall result still
        # fired=True, devto NOT in hooks, the sibling hook still fires. Proves
        # one hook's failure is isolated from the rest. (social used to be the
        # failing hook here; it moved to the social.generate_drafts atom.)
        devto_mod = MagicMock()
        devto_mod.DevToCrossPostService = MagicMock(
            side_effect=RuntimeError("devto busted"),
        )

        with patch.dict(sys.modules, {
            "poindexter.services.devto_service": devto_mod,
        }):
            result = await fire_post_distribution_hooks(db, "post-1", site_config=_TEST_SC)

        assert result["fired"] is True
        assert "devto" not in result["hooks"]
        assert "search_engines" in result["hooks"]

    @pytest.mark.asyncio
    @patch("poindexter.services.publish_service._should_run_post_publish_hooks", return_value=False)
    async def test_uses_the_single_db_pool(self, _hooks):
        """fire_post_distribution_hooks reads through db_service.pool, the only pool.

        This used to prefer ``db_service.cloud_pool`` over ``db_service.pool``
        (Glad-Labs/poindexter#1115 retired the dual-pool mode), so a stray
        ``cloud_pool`` attribute on a double must no longer be consulted.
        """
        from poindexter.services.publish_service import fire_post_distribution_hooks
        post_row = _make_post_row()
        pool, _conn = _make_pool_for_fire(post_row, pending_gates=False)

        # A leftover attribute must be ignored: acquiring from it fails the test.
        stale = MagicMock()
        stale.acquire = MagicMock(side_effect=AssertionError("cloud_pool must not be used"))

        db = MagicMock()
        db.pool = pool
        db.cloud_pool = stale

        social_mod = MagicMock()
        devto_mod = MagicMock()
        devto_mod.DevToCrossPostService = MagicMock(return_value=AsyncMock(
            cross_post_by_post_id=AsyncMock(),
        ))

        with patch.dict(sys.modules, {
            "poindexter.services.social_poster": social_mod,
            "poindexter.services.devto_service": devto_mod,
        }):
            result = await fire_post_distribution_hooks(db, "post-1", site_config=_TEST_SC)

        assert result["fired"] is True


# ---------------------------------------------------------------------------
# _ping_search_engines — empty-key/empty-url skip branches (#198)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestPingSearchEnginesEmptyConfig:
    """Lines 169-198: when site_config returns '' for the ping URLs the
    function skips that ping entirely."""

    @pytest.mark.asyncio
    async def test_empty_indexnow_url_skips_indexnow(self):
        """indexnow_ping_url='' → IndexNow ping is skipped."""
        from poindexter.services.publish_service import _ping_search_engines

        sc = MagicMock()
        # IndexNow disabled, sitemap ping disabled too
        sc.get = MagicMock(side_effect=lambda k, default="": "" if "indexnow" in k or "sitemap" in k else default)
        # indexnow_key is is_secret=true since the 2026-05-12 hotfix —
        # _ping_search_engines now awaits get_secret() for it. Mock as
        # AsyncMock so the await resolves to '' (key absent → ping skipped).
        sc.get_secret = AsyncMock(return_value="")

        # #272 Phase-2g: site_config is injected, not patched on a module
        # global. Pass the empty-URL MagicMock directly.
        mock_client = AsyncMock()
        mock_client.get = AsyncMock()
        with patch("httpx.AsyncClient") as mock_cls:
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            await _ping_search_engines("https://gladlabs.io", "https://gladlabs.io/posts/test", site_config=sc)

        # Both pings were skipped → no GET calls
        mock_client.get.assert_not_called()


@pytest.mark.unit
class TestMediaSpawnRespectsPolicy:
    """Media generation is no longer a publish-path hook (poindexter#24).

    Historically ``publish_post_from_task`` sections 11b/c/d spawned
    podcast/video/short generation at publish time (gated on the post's
    ``media_to_generate`` policy — finding #196). That responsibility now
    belongs to the Stage-2 ``media_pipeline`` lane — dispatched once a task
    clears its approval gate by ``services/jobs/dispatch_media_pipeline.py``,
    with ``services/jobs/media_reconciliation.py`` as the backfill watchdog.
    These tests pin the new contract: publish resolves the media policy ONTO
    the post (so the Stage-2 dispatcher knows what to generate) but spawns NO
    media.
    """

    @pytest.mark.asyncio
    @patch("poindexter.services.static_export_service.export_post", new_callable=AsyncMock)
    @patch("poindexter.services.publish_service._should_run_post_publish_hooks", return_value=True)
    @patch("poindexter.services.publish_service._ping_search_engines", new_callable=AsyncMock)
    @patch("poindexter.services.publish_service._calculate_scheduled_publish_time", new_callable=AsyncMock, return_value=None)
    @patch("poindexter.services.publish_service._spawn_background")
    @patch("poindexter.services.podcast_service.generate_podcast_episode", new_callable=AsyncMock)
    async def test_dev_diary_post_skips_all_media_spawns(
        self,
        mock_podcast, mock_spawn,
        mock_sched, mock_ping, mock_hooks, mock_export,
    ):
        """A dev_diary task (niche_slug='dev_diary') should produce a
        post whose policy is ``[]`` (per niche seed) and trigger NO
        podcast / video / short spawns at publish time."""
        db = _make_db()
        task = _make_task(
            topic="What we shipped",
            content="# Daily diary\n\nSome work today.",
        )
        task["niche_slug"] = "dev_diary"
        # Simulate the niches lookup returning an empty array.
        # publish_service hits db_service.pool.acquire().fetchrow — the
        # _make_db helper builds a db with a pool that returns whatever
        # the niches lookup needs. Patch the niches lookup directly so
        # the test stays self-contained.
        async def _fake_niche_fetchrow(query, *args):
            if "FROM niches" in query:
                return {"default_media_to_generate": []}
            return {"value": "https://test.example", "is_secret": False}
        db.pool.acquire().__aenter__.return_value.fetchrow.side_effect = _fake_niche_fetchrow

        with _LazyImportContext():
            result = await publish_post_from_task(
                db_service=db,
                task=task,
                task_id="dev-diary-task-id",
                publisher="test-user",
                trigger_revalidation=False,
                queue_social=False,
                site_config=_TEST_SC,
            )

        assert result.success is True
        # The post was created with empty media_to_generate.
        post_data = db.create_post.call_args[0][0]
        assert post_data["media_to_generate"] == []

        # None of the media services should have been called.
        mock_podcast.assert_not_called()
        # _spawn_background may have been called for other things
        # (ping_search_engines etc) but NOT with podcast/video/short
        # task names.
        spawn_names = [
            c.kwargs.get("name", "")
            for c in mock_spawn.call_args_list
        ]
        for nm in spawn_names:
            assert "podcast_episode" not in nm
            assert "video_episode" not in nm
            assert "short_video" not in nm

    @pytest.mark.asyncio
    @patch("poindexter.services.static_export_service.export_post", new_callable=AsyncMock)
    @patch("poindexter.services.publish_service._should_run_post_publish_hooks", return_value=True)
    @patch("poindexter.services.publish_service._ping_search_engines", new_callable=AsyncMock)
    @patch("poindexter.services.publish_service._calculate_scheduled_publish_time", new_callable=AsyncMock, return_value=None)
    @patch("poindexter.services.publish_service._spawn_background")
    async def test_glad_labs_post_resolves_media_but_spawns_none(
        self, mock_spawn, mock_sched, mock_ping, mock_hooks, mock_export,
    ):
        """Glad-labs niche policy is ``{podcast,video,video_short}`` — the
        media policy is resolved ONTO the post (the driver reads it to know
        what to gate + generate) but publish spawns NO media generation."""
        db = _make_db()
        task = _make_task(
            topic="AI Revolution",
            content="# Great title\n\nBody.",
        )
        task["niche_slug"] = "glad-labs"

        async def _fake_niche_fetchrow(query, *args):
            if "FROM niches" in query:
                return {
                    "default_media_to_generate": [
                        "podcast", "video", "video_short",
                    ],
                }
            return {"value": "https://test.example", "is_secret": False}
        db.pool.acquire().__aenter__.return_value.fetchrow.side_effect = _fake_niche_fetchrow

        with _LazyImportContext():
            result = await publish_post_from_task(
                db_service=db,
                task=task,
                task_id="glad-labs-task-id",
                publisher="test-user",
                trigger_revalidation=False,
                queue_social=False,
                site_config=_TEST_SC,
            )

        assert result.success is True
        post_data = db.create_post.call_args[0][0]
        # Policy still lands on the post — the driver gates + generates from it.
        assert set(post_data["media_to_generate"]) == {
            "podcast", "video", "video_short",
        }

        # ...but NO media generation is spawned at publish (driver's job now).
        spawn_names = [
            c.kwargs.get("name", "")
            for c in mock_spawn.call_args_list
        ]
        joined = " ".join(spawn_names)
        assert "podcast_episode" not in joined
        assert "video_episode" not in joined
        assert "short_video" not in joined


class TestUploadMediaToR2BgRetired:
    """The "11e" fire-and-forget tail (``_upload_media_to_r2_bg``) was
    retired 2026-09-25 as dead code: unreachable from the default
    approve->stage_only->promote flow (measured 30 days, zero spawns), and
    its own drain timeout cancelled it mid-sleep on the rare path that did
    reach it. See ``docs/architecture/services/publish_service.md`` and the
    migration
    ``20260925_222741_drop_the_media_upload_delay_seconds_setting_orphaned_by_the_11e_tail_retirement``.

    This pins the retirement so it can't silently regress back in.
    """

    def test_function_and_setting_are_gone(self):
        import inspect

        import poindexter.services.publish_service as ps

        assert not hasattr(ps, "_upload_media_to_r2_bg"), (
            "_upload_media_to_r2_bg was retired — do not re-add it to the "
            "immediate-publish tail; podcast/video delivery + RSS rebuilds "
            "are owned by jobs/podcast_distribute.py and "
            "jobs/media_distribute.py."
        )
        src = inspect.getsource(ps)
        # A historical comment naming the retired key/methods is fine (and
        # present, explaining the retirement); what must never come back is
        # an actual read or call.
        assert '.get("media_upload_delay_seconds"' not in src
        assert ".upload_podcast_episode(" not in src
        assert ".upload_video_episode(" not in src

    @pytest.mark.asyncio
    @patch("poindexter.services.static_export_service.export_post", new_callable=AsyncMock)
    @patch("poindexter.services.publish_service._should_run_post_publish_hooks", return_value=True)
    @patch("poindexter.services.publish_service._ping_search_engines", new_callable=AsyncMock)
    @patch("poindexter.services.publish_service._calculate_scheduled_publish_time", new_callable=AsyncMock, return_value=None)
    @patch("poindexter.services.publish_service._spawn_background")
    async def test_immediate_publish_tail_never_spawns_r2_media_upload(
        self, mock_spawn, mock_sched, mock_ping, mock_hooks, mock_export,
    ):
        """The immediate-publish tail — the one exit that used to spawn
        ``_upload_media_to_r2_bg`` — no longer names any such background
        task."""
        db = _make_db()
        task = _make_task(
            topic="AI Revolution",
            content="# Great title\n\nBody.",
        )

        with _LazyImportContext():
            result = await publish_post_from_task(
                db_service=db,
                task=task,
                task_id="no-r2-upload-task-id",
                publisher="test-user",
                trigger_revalidation=False,
                queue_social=False,
                site_config=_TEST_SC,
            )

        assert result.success is True
        spawn_names = " ".join(
            c.kwargs.get("name", "") for c in mock_spawn.call_args_list
        )
        assert "upload_media_r2" not in spawn_names


class TestPublishSeamsNeverCrossPostToDevto:
    """Dev.to has one sender: ``CrosspostToDevtoJob``, behind its gate."""

    def test_publish_service_does_not_reach_the_devto_service(self):
        # The three publish seams used to call ``cross_post_by_post_id`` on
        # every post, skipping the job's content-type and quality checks. A
        # source check, because each seam swallowed its own errors and no
        # behavioural test can tell "did not call" from "called and failed".
        import inspect

        from poindexter.services import publish_service

        source = inspect.getsource(publish_service)
        assert "DevToCrossPostService" not in source
        assert "cross_post_by_post_id" not in source.replace(
            "``cross_post_by_post_id``", ""
        )
