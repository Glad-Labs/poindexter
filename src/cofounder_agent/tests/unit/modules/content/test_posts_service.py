"""Unit tests for ``modules.content.posts_service.PostsService``.

All tests construct the service directly with an asyncpg-like mock pool —
no real DB connection required. The mock simulates ``pool.acquire()`` as an
async context manager yielding a connection with ``fetch``, ``fetchrow``,
``fetchval``, and ``execute`` as ``AsyncMock``.
"""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from poindexter.modules.content.posts_service import PostsService

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

NOW = datetime(2026, 3, 1, 10, 0, 0, tzinfo=timezone.utc)


def _make_pool(
    *,
    fetch_return=None,
    fetchrow_return=None,
    fetchval_return=None,
    execute_return="DELETE 1",
):
    """Return (pool, conn) with AsyncMock DB methods.

    ``pool.acquire()`` is an async context manager that yields ``conn``.
    """
    conn = MagicMock()
    conn.fetch = AsyncMock(return_value=fetch_return or [])
    conn.fetchrow = AsyncMock(return_value=fetchrow_return)
    conn.fetchval = AsyncMock(return_value=fetchval_return)
    conn.execute = AsyncMock(return_value=execute_return)

    acquire_cm = MagicMock()
    acquire_cm.__aenter__ = AsyncMock(return_value=conn)
    acquire_cm.__aexit__ = AsyncMock(return_value=None)

    pool = MagicMock()
    pool.acquire = MagicMock(return_value=acquire_cm)
    return pool, conn


def _post_row(overrides=None):
    """Build a minimal post row dict suitable for fetch() returns."""
    row = {
        "id": "post-001",
        "title": "Test Post",
        "slug": "test-post",
        "excerpt": None,
        "featured_image_url": None,
        "cover_image_url": None,
        "category_id": None,
        "published_at": NOW,
        "created_at": NOW,
        "updated_at": NOW,
        "seo_title": "SEO Title",
        "seo_description": "SEO Desc",
        "seo_keywords": "test",
        "status": "published",
        "content": "# Hello\n\nContent here.",
        "author_id": "author-001",
        "total_count": 1,
    }
    if overrides:
        row.update(overrides)
    return row


# ---------------------------------------------------------------------------
# get_published_post_count
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestGetPublishedPostCount:
    async def test_returns_count_from_db(self):
        pool, _ = _make_pool(fetchval_return=42)
        svc = PostsService(pool=pool)
        assert await svc.get_published_post_count() == 42

    async def test_returns_zero_when_none(self):
        pool, _ = _make_pool(fetchval_return=None)
        svc = PostsService(pool=pool)
        assert await svc.get_published_post_count() == 0


# ---------------------------------------------------------------------------
# list_posts
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestListPosts:
    async def test_empty_returns_standard_envelope(self):
        pool, _ = _make_pool(fetch_return=[])
        svc = PostsService(pool=pool)
        result = await svc.list_posts()
        assert result == {"posts": [], "total": 0, "offset": 0, "limit": 20}

    async def test_returns_post_with_timestamps_iso(self):
        row = _post_row()
        pool, _ = _make_pool(fetch_return=[row])
        svc = PostsService(pool=pool)
        result = await svc.list_posts()
        posts = result["posts"]
        assert len(posts) == 1
        assert posts[0]["published_at"] == NOW.isoformat()

    async def test_custom_offset_and_limit(self):
        pool, _ = _make_pool(fetch_return=[])
        svc = PostsService(pool=pool)
        result = await svc.list_posts(offset=10, limit=5)
        assert result["offset"] == 10
        assert result["limit"] == 5

    async def test_total_from_window_function(self):
        row = _post_row({"total_count": 99})
        pool, _ = _make_pool(fetch_return=[row])
        svc = PostsService(pool=pool)
        result = await svc.list_posts()
        assert result["total"] == 99

    async def test_content_converted_to_html(self):
        row = _post_row({"content": "**bold**"})
        pool, _ = _make_pool(fetch_return=[row])
        svc = PostsService(pool=pool)
        result = await svc.list_posts()
        # Markdown should be converted; total_count removed from post dict
        post = result["posts"][0]
        assert "total_count" not in post
        assert "<strong>" in post["content"] or "<b>" in post["content"]

    async def test_excerpt_generated_when_missing(self):
        row = _post_row({"excerpt": None, "content": "This is a plain paragraph."})
        pool, _ = _make_pool(fetch_return=[row])
        svc = PostsService(pool=pool)
        result = await svc.list_posts()
        assert result["posts"][0]["excerpt"]

    async def test_quality_score_selected_and_passed_through(self):
        """The console KPI strip reads quality_score off /api/posts
        (2026-07 audit). The query must resolve it via the post's own
        metadata OR the source task's latest pipeline_versions row (the
        posts.metadata->>'pipeline_task_id' seam), and the value must
        survive into the payload — NULL included (consumers render
        honest-empty, never 0)."""
        row = _post_row({"quality_score": 87.0})
        pool, conn = _make_pool(fetch_return=[row])
        svc = PostsService(pool=pool)
        result = await svc.list_posts()
        assert result["posts"][0]["quality_score"] == 87.0

        query = conn.fetch.call_args.args[0]
        assert "quality_score" in query
        assert "pipeline_versions" in query
        assert "pipeline_task_id" in query

    async def test_quality_score_null_stays_null(self):
        """Pre-seam posts with no resolvable score must expose NULL, not 0."""
        row = _post_row({"quality_score": None})
        pool, _ = _make_pool(fetch_return=[row])
        svc = PostsService(pool=pool)
        result = await svc.list_posts()
        assert result["posts"][0]["quality_score"] is None


# ---------------------------------------------------------------------------
# search_posts
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestSearchPosts:
    async def test_empty_query_returns_empty(self):
        pool, _ = _make_pool()
        svc = PostsService(pool=pool)
        result = await svc.search_posts(q="   ")
        assert result == {"posts": [], "total": 0, "offset": 0, "limit": 50}

    async def test_returns_matching_posts(self):
        row = _post_row()
        pool, _ = _make_pool(fetch_return=[row])
        svc = PostsService(pool=pool)
        result = await svc.search_posts(q="Hello")
        assert len(result["posts"]) == 1
        assert result["total"] == 1

    async def test_custom_limit_respected(self):
        pool, _ = _make_pool(fetch_return=[])
        svc = PostsService(pool=pool)
        result = await svc.search_posts(q="test", limit=10)
        assert result["limit"] == 10


# ---------------------------------------------------------------------------
# get_post_by_slug
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestGetPostBySlug:
    async def test_returns_none_when_not_found(self):
        pool, _ = _make_pool(fetchrow_return=None, fetch_return=[])
        svc = PostsService(pool=pool)
        result = await svc.get_post_by_slug("nonexistent")
        assert result is None

    async def test_returns_data_and_meta(self):
        row = _post_row()
        # fetchrow returns the post; fetch returns tags
        pool, _ = _make_pool(fetchrow_return=row, fetch_return=[])
        svc = PostsService(pool=pool)
        result = await svc.get_post_by_slug("test-post")
        assert result is not None
        assert "data" in result
        assert "meta" in result
        assert "tags" in result["meta"]
        assert "category" in result["meta"]

    async def test_content_is_rendered_html_by_default(self):
        pool, _ = _make_pool(fetchrow_return=_post_row(), fetch_return=[])
        result = await PostsService(pool=pool).get_post_by_slug("test-post")
        assert "<h1" in result["data"]["content"]

    async def test_raw_content_returns_stored_markdown(self):
        """`posts edit-body` writes content back through PATCH; reading it as
        HTML would replace the markdown source with HTML."""
        pool, _ = _make_pool(fetchrow_return=_post_row(), fetch_return=[])
        result = await PostsService(pool=pool).get_post_by_slug(
            "test-post", raw_content=True
        )
        assert result["data"]["content"] == "# Hello\n\nContent here."

    async def test_timestamps_are_iso(self):
        row = _post_row()
        pool, _ = _make_pool(fetchrow_return=row, fetch_return=[])
        svc = PostsService(pool=pool)
        result = await svc.get_post_by_slug("test-post")
        assert result["data"]["published_at"] == NOW.isoformat()

    async def test_tags_included_in_meta(self):
        row = _post_row()
        tag_row = {"id": "t-1", "name": "Python", "slug": "python"}
        pool, _ = _make_pool(fetchrow_return=row, fetch_return=[tag_row])
        svc = PostsService(pool=pool)
        result = await svc.get_post_by_slug("test-post")
        assert result["meta"]["tags"] == [tag_row]


# ---------------------------------------------------------------------------
# delete_post
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestDeletePost:
    async def test_returns_the_slug_when_deleted(self):
        pool, _ = _make_pool(fetchrow_return={"slug": "gone"})
        svc = PostsService(pool=pool)
        assert await svc.delete_post("post-001") == {"slug": "gone"}

    async def test_returns_none_when_not_found(self):
        pool, _ = _make_pool(fetchrow_return=None)
        svc = PostsService(pool=pool)
        assert await svc.delete_post("missing") is None


# ---------------------------------------------------------------------------
# list_categories
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestListCategories:
    async def test_empty_returns_standard_envelope(self):
        pool, _ = _make_pool(fetch_return=[])
        svc = PostsService(pool=pool)
        result = await svc.list_categories()
        assert result == {"categories": [], "total": 0, "offset": 0, "limit": 100}

    async def test_pagination_pushed_into_sql(self):
        """poindexter#644: LIMIT/OFFSET must be pushed into the query (like
        list_posts's COUNT(*) OVER() pattern), not fetch-all-then-slice in
        Python. The mock simulates what the DB itself would return for
        offset=3/limit=2 over a 5-row table -- exactly 2 rows, each
        carrying the full-table total_count via the window function.
        offset != limit so the param-order assertion below is meaningful."""
        cats = [
            {"id": "c-3", "name": "Cat 3", "slug": "cat-3",
             "description": None, "created_at": NOW, "updated_at": NOW,
             "total_count": 5},
            {"id": "c-4", "name": "Cat 4", "slug": "cat-4",
             "description": None, "created_at": NOW, "updated_at": NOW,
             "total_count": 5},
        ]
        pool, conn = _make_pool(fetch_return=cats)
        svc = PostsService(pool=pool)
        result = await svc.list_categories(offset=3, limit=2)
        assert result["total"] == 5
        assert len(result["categories"]) == 2
        assert result["categories"][0]["name"] == "Cat 3"
        assert "total_count" not in result["categories"][0]

        query = conn.fetch.call_args.args[0]
        assert "LIMIT" in query and "OFFSET" in query
        assert "COUNT(*) OVER" in query
        assert conn.fetch.call_args.args[1:] == (2, 3)  # ($1=limit, $2=offset)


# ---------------------------------------------------------------------------
# list_tags
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestListTags:
    async def test_empty_returns_standard_envelope(self):
        pool, _ = _make_pool(fetch_return=[])
        svc = PostsService(pool=pool)
        result = await svc.list_tags()
        assert result == {"tags": [], "total": 0, "offset": 0, "limit": 100}

    async def test_timestamps_iso_formatted(self):
        tag = {
            "id": "t-1", "name": "Python", "slug": "python",
            "description": None, "created_at": NOW, "updated_at": NOW,
            "total_count": 1,
        }
        pool, _ = _make_pool(fetch_return=[tag])
        svc = PostsService(pool=pool)
        result = await svc.list_tags()
        assert result["tags"][0]["created_at"] == NOW.isoformat()
        assert "total_count" not in result["tags"][0]

    async def test_pagination_pushed_into_sql(self):
        """poindexter#644: same SQL-side LIMIT/OFFSET treatment as
        list_categories, not fetch-all-then-slice in Python. offset !=
        limit so the param-order assertion below is meaningful."""
        tags = [
            {"id": "t-3", "name": "Tag 3", "slug": "tag-3",
             "description": None, "created_at": NOW, "updated_at": NOW,
             "total_count": 5},
            {"id": "t-4", "name": "Tag 4", "slug": "tag-4",
             "description": None, "created_at": NOW, "updated_at": NOW,
             "total_count": 5},
        ]
        pool, conn = _make_pool(fetch_return=tags)
        svc = PostsService(pool=pool)
        result = await svc.list_tags(offset=3, limit=2)
        assert result["total"] == 5
        assert len(result["tags"]) == 2
        assert result["tags"][0]["name"] == "Tag 3"

        query = conn.fetch.call_args.args[0]
        assert "LIMIT" in query and "OFFSET" in query
        assert "COUNT(*) OVER" in query
        assert conn.fetch.call_args.args[1:] == (2, 3)  # ($1=limit, $2=offset)
