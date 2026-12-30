"""
Unit tests for routes/cms_routes.py.

Tests cover:
- GET /api/posts                      — list_posts
- GET /api/posts/{slug}               — get_post_by_slug
- GET /api/categories                 — list_categories
- GET /api/tags                       — list_tags
- GET /api/cms/status                 — cms_status (requires auth)

All tests patch `routes.cms_routes.get_db_pool` to return an asyncpg-like
mock pool so no real database connection is required.
cms_status requires authentication — get_current_user overridden with TEST_USER.
"""

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from middleware.api_token_auth import verify_api_token
from poindexter.routes.cms_routes import router

# ---------------------------------------------------------------------------
# Helper: build a minimal app.
# cms_status requires auth — get_current_user overridden to return TEST_USER.
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _stub_live_refresh():
    """update_post re-exports a published post (publish_service.refresh_live_post);
    the pool mocks here model only the UPDATE, so the refresh is stubbed and
    asserted where it matters (TestUpdatePostRefreshesLiveSite)."""
    with patch(
        "poindexter.services.publish_service.refresh_live_post",
        new=AsyncMock(return_value={"refreshed": False, "reason": "not_published"}),
    ) as stub:
        yield stub


def _build_app():
    app = FastAPI()
    app.include_router(router)
    # Override auth for protected endpoints (cms_status)
    app.dependency_overrides[verify_api_token] = lambda: "test-token"
    return app


# ---------------------------------------------------------------------------
# DB pool mock helpers
# ---------------------------------------------------------------------------

NOW = datetime(2026, 3, 1, 10, 0, 0, tzinfo=timezone.utc)

# A full dashed UUID — resolve_uuid_prefix short-circuits these (no DB lookup),
# so update_post tests that pass one exercise the exact-match write path.
POST_UUID = "550e8400-e29b-41d4-a716-446655440000"
POST_UUID_2 = "550e8400-e29b-41d4-a716-4466554400ff"

SAMPLE_POST_ROW = {
    "id": "post-001",
    "title": "Test Post",
    "slug": "test-post",
    "excerpt": "A test excerpt",
    "featured_image_url": None,
    "cover_image_url": None,
    "category_id": None,
    "published_at": NOW,
    "created_at": NOW,
    "updated_at": NOW,
    "seo_title": "Test Post SEO",
    "seo_description": "SEO description",
    "seo_keywords": "test",
    "status": "published",
    "content": "# Hello\n\nThis is test content.",
    "author_id": "author-001",
    # Window function column added by list_posts single-query path
    "total_count": 1,
}

SAMPLE_CATEGORY_ROW = {
    "id": "cat-001",
    "name": "Technology",
    "slug": "technology",
    "description": "Tech articles",
    "created_at": NOW,
    "updated_at": NOW,
    # poindexter#644: list_categories pushes COUNT(*) OVER () into SQL now.
    "total_count": 1,
}

SAMPLE_TAG_ROW = {
    "id": "tag-001",
    "name": "Python",
    "slug": "python",
    "description": "Python articles",
    "created_at": NOW,
    "updated_at": NOW,
    # poindexter#644: list_tags pushes COUNT(*) OVER () into SQL now.
    "total_count": 1,
}


_SENTINEL = object()  # Used to distinguish explicit None from "not provided"


def _make_pool_mock(
    fetchrow_return=_SENTINEL,
    fetch_return=_SENTINEL,
    count_return=_SENTINEL,
):
    """
    Return an async context-manager pool mock that yields a conn mock.
    conn.fetchrow returns fetchrow_return (or a fake count row by default).
    conn.fetch returns fetch_return (default: []).

    Pass fetchrow_return=None explicitly to simulate "no row found".
    """
    conn = MagicMock()

    # fetchrow: first call often used for COUNT(*), second for row lookup
    if fetchrow_return is _SENTINEL:
        # Default: count row with total=0
        conn.fetchrow = AsyncMock(return_value={"total": 0})
    else:
        conn.fetchrow = AsyncMock(return_value=fetchrow_return)

    if fetch_return is _SENTINEL:
        conn.fetch = AsyncMock(return_value=[])
    else:
        conn.fetch = AsyncMock(return_value=fetch_return)

    # asyncpg uses async context manager: `async with pool.acquire() as conn:`
    acquire_cm = MagicMock()
    acquire_cm.__aenter__ = AsyncMock(return_value=conn)
    acquire_cm.__aexit__ = AsyncMock(return_value=None)

    pool = MagicMock()
    pool.acquire = MagicMock(return_value=acquire_cm)

    return pool, conn


# ---------------------------------------------------------------------------
# GET /api/posts
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestListPosts:
    def test_returns_200_with_empty_posts(self):
        # No rows → total_count comes from empty list (total=0 branch)
        pool, conn = _make_pool_mock(fetch_return=[])
        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)):
            client = TestClient(_build_app())
            resp = client.get("/api/posts")
        assert resp.status_code == 200

    def test_response_has_standard_envelope(self):
        pool, conn = _make_pool_mock(fetch_return=[])
        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)):
            client = TestClient(_build_app())
            data = client.get("/api/posts").json()
        assert "posts" in data
        assert "total" in data
        assert "offset" in data
        assert "limit" in data

    def test_default_pagination_values(self):
        pool, conn = _make_pool_mock(fetch_return=[])
        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)):
            client = TestClient(_build_app())
            data = client.get("/api/posts").json()
        assert data["offset"] == 0
        assert data["limit"] == 20

    def test_custom_offset_and_limit(self):
        pool, conn = _make_pool_mock(fetch_return=[])
        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)):
            client = TestClient(_build_app())
            data = client.get("/api/posts?offset=10&limit=5").json()
        assert data["offset"] == 10
        assert data["limit"] == 5

    def test_deprecated_skip_falls_back_to_offset(self):
        """The skip param should be accepted as alias for offset."""
        pool, conn = _make_pool_mock(fetch_return=[])
        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)):
            client = TestClient(_build_app())
            data = client.get("/api/posts?skip=5").json()
        assert data["offset"] == 5

    def test_total_count_from_window_function(self):
        """total in response comes from total_count window column, not a separate fetchrow."""
        row = {**SAMPLE_POST_ROW, "total_count": 42}
        pool, conn = _make_pool_mock(fetch_return=[row])
        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)):
            client = TestClient(_build_app())
            data = client.get("/api/posts").json()
        assert data["total"] == 42

    def test_total_count_not_in_post_fields(self):
        """The internal total_count window column must be stripped from the post objects."""
        row = {**SAMPLE_POST_ROW, "total_count": 7}
        pool, conn = _make_pool_mock(fetch_return=[row])
        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)):
            client = TestClient(_build_app())
            data = client.get("/api/posts").json()
        assert len(data["posts"]) == 1
        assert "total_count" not in data["posts"][0]

    def test_db_error_returns_500(self):
        with patch(
            "poindexter.routes.cms_routes.get_db_pool",
            new=AsyncMock(side_effect=RuntimeError("DB down")),
        ):
            client = TestClient(_build_app())
            resp = client.get("/api/posts")
        assert resp.status_code == 500


# ---------------------------------------------------------------------------
# GET /api/posts/{slug}
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestGetPostBySlug:
    def test_found_post_returns_200(self):
        pool, conn = _make_pool_mock(fetchrow_return=SAMPLE_POST_ROW)
        # tags fetch returns empty list
        conn.fetch = AsyncMock(return_value=[])
        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)):
            client = TestClient(_build_app())
            resp = client.get("/api/posts/test-post")
        assert resp.status_code == 200

    def test_found_post_has_data_and_meta_keys(self):
        pool, conn = _make_pool_mock(fetchrow_return=SAMPLE_POST_ROW)
        conn.fetch = AsyncMock(return_value=[])
        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)):
            client = TestClient(_build_app())
            data = client.get("/api/posts/test-post").json()
        assert "data" in data
        assert "meta" in data
        assert "tags" in data["meta"]

    def test_format_markdown_passes_raw_content(self):
        pool, conn = _make_pool_mock(fetchrow_return=SAMPLE_POST_ROW)
        conn.fetch = AsyncMock(return_value=[])
        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)), \
             patch("poindexter.routes.cms_routes.PostsService.get_post_by_slug",
                   new=AsyncMock(return_value={"data": {}, "meta": {}})) as svc:
            client = TestClient(_build_app())
            assert client.get("/api/posts/test-post?format=markdown").status_code == 200
            assert client.get("/api/posts/test-post").status_code == 200
            assert client.get("/api/posts/test-post?format=pdf").status_code == 422
        assert [c.kwargs["raw_content"] for c in svc.await_args_list] == [True, False]

    def test_found_post_has_slug_in_data(self):
        pool, conn = _make_pool_mock(fetchrow_return=SAMPLE_POST_ROW)
        conn.fetch = AsyncMock(return_value=[])
        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)):
            client = TestClient(_build_app())
            data = client.get("/api/posts/test-post").json()
        assert data["data"]["slug"] == "test-post"

    def test_missing_post_returns_404(self):
        pool, conn = _make_pool_mock(fetchrow_return=None)
        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)):
            client = TestClient(_build_app())
            resp = client.get("/api/posts/nonexistent-slug")
        assert resp.status_code == 404

    def test_db_error_returns_500(self):
        with patch(
            "poindexter.routes.cms_routes.get_db_pool",
            new=AsyncMock(side_effect=RuntimeError("DB down")),
        ):
            client = TestClient(_build_app())
            resp = client.get("/api/posts/any-slug")
        assert resp.status_code == 500


# ---------------------------------------------------------------------------
# GET /api/categories
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestListCategories:
    def test_returns_200_with_empty_list(self):
        pool, conn = _make_pool_mock(fetch_return=[])
        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)):
            client = TestClient(_build_app())
            resp = client.get("/api/categories")
        assert resp.status_code == 200

    def test_response_has_standard_envelope(self):
        pool, conn = _make_pool_mock(fetch_return=[])
        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)):
            client = TestClient(_build_app())
            data = client.get("/api/categories").json()
        assert "categories" in data
        assert "total" in data
        assert "offset" in data
        assert "limit" in data

    def test_returns_categories_from_db(self):
        pool, conn = _make_pool_mock(fetch_return=[SAMPLE_CATEGORY_ROW])
        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)):
            client = TestClient(_build_app())
            data = client.get("/api/categories").json()
        assert data["total"] == 1
        assert data["categories"][0]["slug"] == "technology"

    def test_default_limit_is_100(self):
        pool, conn = _make_pool_mock(fetch_return=[])
        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)):
            client = TestClient(_build_app())
            data = client.get("/api/categories").json()
        assert data["limit"] == 100

    def test_db_error_returns_500(self):
        with patch(
            "poindexter.routes.cms_routes.get_db_pool",
            new=AsyncMock(side_effect=RuntimeError("DB down")),
        ):
            client = TestClient(_build_app())
            resp = client.get("/api/categories")
        assert resp.status_code == 500


# ---------------------------------------------------------------------------
# GET /api/tags
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestListTags:
    def test_returns_200_with_empty_list(self):
        pool, conn = _make_pool_mock(fetch_return=[])
        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)):
            client = TestClient(_build_app())
            resp = client.get("/api/tags")
        assert resp.status_code == 200

    def test_response_has_standard_envelope(self):
        pool, conn = _make_pool_mock(fetch_return=[])
        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)):
            client = TestClient(_build_app())
            data = client.get("/api/tags").json()
        assert "tags" in data
        assert "total" in data
        assert "offset" in data
        assert "limit" in data

    def test_returns_tags_from_db(self):
        pool, conn = _make_pool_mock(fetch_return=[SAMPLE_TAG_ROW])
        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)):
            client = TestClient(_build_app())
            data = client.get("/api/tags").json()
        assert data["total"] == 1
        assert data["tags"][0]["slug"] == "python"

    def test_db_error_returns_500(self):
        with patch(
            "poindexter.routes.cms_routes.get_db_pool",
            new=AsyncMock(side_effect=RuntimeError("DB down")),
        ):
            client = TestClient(_build_app())
            resp = client.get("/api/tags")
        assert resp.status_code == 500


# ---------------------------------------------------------------------------
# GET /api/cms/status
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestCmsStatus:
    def _make_status_pool(self, all_tables_exist=True):
        """Build a pool mock where information_schema queries return table-exists status."""
        conn = MagicMock()
        # fetchrow is called twice per table: exists check + count
        exists_row = {"exists": all_tables_exist}
        count_row = {"cnt": 5 if all_tables_exist else 0}

        # Alternate between exists_row and count_row based on query patterns
        # Since the same mock is called multiple times, use side_effect list
        calls = []
        for _ in range(4):  # 4 tables
            calls.append(exists_row)
            if all_tables_exist:
                calls.append(count_row)
        conn.fetchrow = AsyncMock(side_effect=calls)

        acquire_cm = MagicMock()
        acquire_cm.__aenter__ = AsyncMock(return_value=conn)
        acquire_cm.__aexit__ = AsyncMock(return_value=None)

        pool = MagicMock()
        pool.acquire = MagicMock(return_value=acquire_cm)
        return pool

    def test_error_detail_does_not_leak_exception_message(self):
        """Ensure raw exception text is not exposed in the HTTP response."""
        with patch(
            "poindexter.routes.cms_routes.get_db_pool",
            new=AsyncMock(side_effect=RuntimeError("SECRET_DB_PASSWORD_EXPOSED")),
        ):
            client = TestClient(_build_app())
            resp = client.get("/api/cms/status")
        body = resp.text
        # The raw exception message must NOT appear in the response
        assert "SECRET_DB_PASSWORD_EXPOSED" not in body


# ---------------------------------------------------------------------------
# convert_markdown_to_html — pure helper (utils.content_formatting; the preview
# route reaches it through services.preview_page.preview_content_html)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestConvertMarkdownToHtml:
    def test_empty_returns_empty(self):
        from poindexter.utils.content_formatting import convert_markdown_to_html
        assert convert_markdown_to_html("") == ""

    def test_none_returns_empty(self):
        from poindexter.utils.content_formatting import convert_markdown_to_html
        assert convert_markdown_to_html(None) == ""  # type: ignore[arg-type]

    def test_headings_convert_to_h_tags(self):
        from poindexter.utils.content_formatting import convert_markdown_to_html
        html = convert_markdown_to_html("# Title\n\nParagraph.")
        assert "<h1>" in html
        assert "</h1>" in html
        assert "Title" in html
        assert "<p>" in html

    def test_bold_and_italic(self):
        from poindexter.utils.content_formatting import convert_markdown_to_html
        html = convert_markdown_to_html("**bold** and *italic*.")
        assert "<strong>" in html or "<b>" in html
        assert "<em>" in html or "<i>" in html

    def test_code_fence(self):
        from poindexter.utils.content_formatting import convert_markdown_to_html
        html = convert_markdown_to_html("```python\nprint('hi')\n```")
        assert "<code" in html or "<pre" in html

    def test_already_html_passed_through(self):
        """Content that is pure HTML (no markdown markers) passes through unchanged."""
        from poindexter.utils.content_formatting import convert_markdown_to_html
        already_html = "<article><p>Hello</p></article>"
        result = convert_markdown_to_html(already_html)
        assert result == already_html

    def test_leading_img_with_markdown_body_converts(self):
        """#198 regression: posts with leading <img> + markdown body now
        convert instead of being returned raw. The old early-return
        shipped `## Heading` and `**bold**` markers to the live site."""
        from poindexter.utils.content_formatting import convert_markdown_to_html
        mixed = (
            '<img src="x"/>\n\n'
            "## Heading\n\nSome **bold** text.\n\n"
            "- item 1\n- item 2"
        )
        html = convert_markdown_to_html(mixed)
        assert "<h2>" in html
        assert "<strong>" in html
        assert "<ul>" in html
        assert '<img src="x"/>' in html  # HTML survived passthrough

    def test_comment_block_not_treated_as_html(self):
        """Content starting with <![ is markdown (CDATA), not HTML."""
        from poindexter.utils.content_formatting import convert_markdown_to_html
        # This should still get markdown processing because it starts with <!
        content = "<![CDATA[stuff]]> after the cdata"
        result = convert_markdown_to_html(content)
        # Result should be processed (though CDATA may be kept as-is)
        assert result is not None

    def test_markdown_inline_image_renders_img_tag(self):
        """#540: a markdown image must become an <img> so the preview shows
        it (not literal ![alt](url) text)."""
        from poindexter.utils.content_formatting import convert_markdown_to_html
        html = convert_markdown_to_html("Intro.\n\n![a chart](https://x/y.png)\n\nMore.")
        assert "<img" in html
        assert "https://x/y.png" in html
        assert "![a chart]" not in html  # no literal markdown left

    def test_embedded_inline_img_html_preserved_mid_content(self):
        """#540: published posts carry inline images as raw <img> between
        markdown blocks (replace_inline_images output). They must survive +
        the surrounding markdown must still render."""
        from poindexter.utils.content_formatting import convert_markdown_to_html
        mixed = (
            "## Section\n\nText before.\n\n"
            '<img src="https://r2/image-gen/pic.png" alt="diagram" width="1024" loading="lazy" />\n\n'
            "Text after with *emphasis*."
        )
        html = convert_markdown_to_html(mixed)
        assert "<h2>" in html
        assert 'src="https://r2/image-gen/pic.png"' in html
        assert "<em>" in html

    def test_lists_convert(self):
        from poindexter.utils.content_formatting import convert_markdown_to_html
        html = convert_markdown_to_html("- item one\n- item two\n- item three")
        assert "<ul>" in html
        assert "<li>" in html

    def test_error_falls_back_to_original(self):
        """If markdown library raises, return the raw content unchanged."""
        from unittest.mock import patch

        from poindexter.utils.content_formatting import convert_markdown_to_html
        with patch("markdown.markdown", side_effect=RuntimeError("parser broke")):
            result = convert_markdown_to_html("# Title\n\nBody.")
        assert result == "# Title\n\nBody."


@pytest.mark.unit
@pytest.mark.asyncio
class TestPreviewHtmlForwardsSiteConfig:
    """#540 regression: preview_post_html must FORWARD the resolved SiteConfig
    to preview_post. Calling it bare left site_config_dep as an unresolved
    Depends sentinel and 500'd the posts path at the storage_public_url read.
    That read now lives in the media lookup, which both branches run
    (Glad-Labs/poindexter#1089)."""

    async def test_preview_html_passes_site_config_to_preview_post(self):
        import poindexter.routes.cms_routes as cms
        minimal_post = {
            "title": "T", "content": "## H\n\nbody", "status": "draft",
            "quality_score": 90, "excerpt": "", "featured_image_url": "",
            "has_podcast": False, "has_video": False,
        }
        with patch.object(cms, "preview_post", new=AsyncMock(return_value=minimal_post)) as pp:
            resp = await cms.preview_post_html("a" * 32)
        # preview_post must be awaited with TWO args (token + site_config),
        # never bare with just the token.
        assert pp.await_count == 1
        assert len(pp.await_args.args) == 2
        assert pp.await_args.args[0] == "a" * 32
        # The rendered page came back (not a 500).
        assert resp.status_code == 200


# ---------------------------------------------------------------------------
# generate_excerpt_from_content
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestGenerateExcerpt:
    def test_empty_returns_empty(self):
        from poindexter.utils.content_formatting import generate_excerpt_from_content
        assert generate_excerpt_from_content("") == ""

    def test_skips_headers(self):
        from poindexter.utils.content_formatting import generate_excerpt_from_content
        content = "# Main Heading\n\n## Subheading\n\nActual content goes here."
        excerpt = generate_excerpt_from_content(content)
        assert "Main Heading" not in excerpt
        assert "Actual content" in excerpt

    def test_respects_length_limit(self):
        from poindexter.utils.content_formatting import generate_excerpt_from_content
        long_content = "word " * 200
        excerpt = generate_excerpt_from_content(long_content, length=100)
        assert len(excerpt) <= 110  # allow for ellipsis padding

    def test_adds_ellipsis_when_truncated(self):
        from poindexter.utils.content_formatting import generate_excerpt_from_content
        long = "This is a long paragraph that should definitely exceed the limit. " * 5
        excerpt = generate_excerpt_from_content(long, length=80)
        assert excerpt.endswith("...")

    def test_no_ellipsis_when_short(self):
        from poindexter.utils.content_formatting import generate_excerpt_from_content
        short = "Just a brief sentence."
        excerpt = generate_excerpt_from_content(short, length=200)
        assert not excerpt.endswith("...")

    def test_removes_markdown_brackets(self):
        from poindexter.utils.content_formatting import generate_excerpt_from_content
        content = "See [this link](https://example.com) for details."
        excerpt = generate_excerpt_from_content(content)
        assert "[" not in excerpt
        assert "]" not in excerpt
        # Parens also stripped
        assert "(" not in excerpt

    def test_removes_backticks(self):
        from poindexter.utils.content_formatting import generate_excerpt_from_content
        content = "Use `pip install foo` to install."
        excerpt = generate_excerpt_from_content(content)
        assert "`" not in excerpt


# ---------------------------------------------------------------------------
# map_featured_image_to_coverimage
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestMapFeaturedImageToCoverimage:
    def test_adds_coverimage_when_featured_set(self):
        from poindexter.utils.content_formatting import map_featured_image_to_coverimage
        post = {"title": "My Post", "featured_image_url": "https://img/hero.jpg"}
        result = map_featured_image_to_coverimage(post)
        assert result["coverImage"] is not None
        assert result["coverImage"]["data"]["attributes"]["url"] == "https://img/hero.jpg"

    def test_alt_text_includes_title(self):
        from poindexter.utils.content_formatting import map_featured_image_to_coverimage
        post = {"title": "My Post", "featured_image_url": "https://img/x.jpg"}
        result = map_featured_image_to_coverimage(post)
        alt = result["coverImage"]["data"]["attributes"]["alternativeText"]
        assert "My Post" in alt

    def test_no_image_returns_null_coverimage(self):
        from poindexter.utils.content_formatting import map_featured_image_to_coverimage
        post = {"title": "Post", "featured_image_url": None}
        result = map_featured_image_to_coverimage(post)
        assert result["coverImage"] is None

    def test_empty_string_returns_null(self):
        from poindexter.utils.content_formatting import map_featured_image_to_coverimage
        post = {"title": "Post", "featured_image_url": ""}
        result = map_featured_image_to_coverimage(post)
        assert result["coverImage"] is None

    def test_missing_title_uses_fallback_alt(self):
        from poindexter.utils.content_formatting import map_featured_image_to_coverimage
        post = {"featured_image_url": "https://img/x.jpg"}
        result = map_featured_image_to_coverimage(post)
        alt = result["coverImage"]["data"]["attributes"]["alternativeText"]
        assert "post" in alt.lower()

    def test_returns_same_dict_mutated(self):
        from poindexter.utils.content_formatting import map_featured_image_to_coverimage
        post = {"title": "P", "featured_image_url": "https://img/x.jpg"}
        result = map_featured_image_to_coverimage(post)
        assert result is post  # same dict, mutated in place


# ---------------------------------------------------------------------------
# PATCH /api/posts/{post_id} — update_post
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestUpdatePost:
    def test_success_returns_200(self):
        conn = MagicMock()
        conn.execute = AsyncMock(return_value="UPDATE 1")
        cm = MagicMock()
        cm.__aenter__ = AsyncMock(return_value=conn)
        cm.__aexit__ = AsyncMock(return_value=None)
        pool = MagicMock()
        pool.acquire = MagicMock(return_value=cm)

        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)):
            client = TestClient(_build_app())
            resp = client.patch(
                f"/api/posts/{POST_UUID}",
                json={"title": "New Title", "content": "New body"},
                headers={"Authorization": "Bearer test-token"},
            )

        assert resp.status_code == 200
        assert resp.json()["success"] is True

    @pytest.mark.parametrize(("new_slug", "retired"), [("moved", True), ("same", False)])
    def test_a_changed_slug_retires_the_old_public_file(self, new_slug, retired):
        conn = MagicMock()
        conn.execute = AsyncMock(return_value="UPDATE 1")
        conn.fetchrow = AsyncMock(return_value={"slug": "same", "status": "published"})
        cm = MagicMock()
        cm.__aenter__ = AsyncMock(return_value=conn)
        cm.__aexit__ = AsyncMock(return_value=None)
        pool = MagicMock()
        pool.acquire = MagicMock(return_value=cm)

        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)), \
             patch("poindexter.services.static_export_service._retire_slug", new=AsyncMock()) as retire:
            resp = TestClient(_build_app()).patch(
                f"/api/posts/{POST_UUID}",
                json={"slug": new_slug},
                headers={"Authorization": "Bearer test-token"},
            )

        assert resp.status_code == 200
        assert [c.args[0] for c in retire.await_args_list] == (["same"] if retired else [])

    def test_no_valid_fields_returns_400(self):
        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=MagicMock())):
            client = TestClient(_build_app())
            resp = client.patch(
                "/api/posts/post-001",
                json={"bogus_field": "value"},
                headers={"Authorization": "Bearer test-token"},
            )
        assert resp.status_code == 400
        assert "No valid fields" in resp.json()["detail"]

    def test_post_not_found_returns_404(self):
        conn = MagicMock()
        conn.execute = AsyncMock(return_value="UPDATE 0")
        cm = MagicMock()
        cm.__aenter__ = AsyncMock(return_value=conn)
        cm.__aexit__ = AsyncMock(return_value=None)
        pool = MagicMock()
        pool.acquire = MagicMock(return_value=cm)

        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)):
            client = TestClient(_build_app())
            resp = client.patch(
                f"/api/posts/{POST_UUID}",
                json={"title": "x"},
                headers={"Authorization": "Bearer test-token"},
            )
        assert resp.status_code == 404

    def test_invalid_published_at_returns_400(self):
        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=MagicMock())):
            client = TestClient(_build_app())
            resp = client.patch(
                "/api/posts/post-001",
                json={"title": "x", "published_at": "not-a-date"},
                headers={"Authorization": "Bearer test-token"},
            )
        assert resp.status_code == 400
        assert "ISO 8601" in resp.json()["detail"]

    def test_scheduled_without_published_at_returns_400(self):
        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=MagicMock())):
            client = TestClient(_build_app())
            resp = client.patch(
                "/api/posts/post-001",
                json={"status": "scheduled"},
                headers={"Authorization": "Bearer test-token"},
            )
        assert resp.status_code == 400
        assert "published_at is required" in resp.json()["detail"]

    def test_scheduled_with_past_date_returns_400(self):
        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=MagicMock())):
            client = TestClient(_build_app())
            resp = client.patch(
                "/api/posts/post-001",
                json={
                    "status": "scheduled",
                    "published_at": "2020-01-01T00:00:00Z",
                },
                headers={"Authorization": "Bearer test-token"},
            )
        assert resp.status_code == 400
        assert "future" in resp.json()["detail"]

    def test_scheduled_with_future_date_succeeds(self):
        conn = MagicMock()
        conn.execute = AsyncMock(return_value="UPDATE 1")
        conn.fetchrow = AsyncMock(return_value={"slug": "s", "status": "draft"})
        cm = MagicMock()
        cm.__aenter__ = AsyncMock(return_value=conn)
        cm.__aexit__ = AsyncMock(return_value=None)
        pool = MagicMock()
        pool.acquire = MagicMock(return_value=cm)

        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)):
            client = TestClient(_build_app())
            resp = client.patch(
                f"/api/posts/{POST_UUID}",
                json={
                    "status": "scheduled",
                    "published_at": "2099-01-01T00:00:00Z",
                },
                headers={"Authorization": "Bearer test-token"},
            )
        assert resp.status_code == 200

    def test_z_suffix_normalized_to_utc(self):
        """ISO dates ending in Z should be accepted."""
        conn = MagicMock()
        conn.execute = AsyncMock(return_value="UPDATE 1")
        cm = MagicMock()
        cm.__aenter__ = AsyncMock(return_value=conn)
        cm.__aexit__ = AsyncMock(return_value=None)
        pool = MagicMock()
        pool.acquire = MagicMock(return_value=cm)

        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)):
            client = TestClient(_build_app())
            resp = client.patch(
                f"/api/posts/{POST_UUID}",
                json={"published_at": "2099-06-15T12:00:00Z", "title": "x"},
                headers={"Authorization": "Bearer test-token"},
            )
        assert resp.status_code == 200

    def test_filters_out_disallowed_fields(self):
        """Fields not in the allowed set get dropped before SQL."""
        conn = MagicMock()
        conn.execute = AsyncMock(return_value="UPDATE 1")
        cm = MagicMock()
        cm.__aenter__ = AsyncMock(return_value=conn)
        cm.__aexit__ = AsyncMock(return_value=None)
        pool = MagicMock()
        pool.acquire = MagicMock(return_value=cm)

        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)):
            client = TestClient(_build_app())
            resp = client.patch(
                f"/api/posts/{POST_UUID}",
                json={
                    "title": "x",
                    "admin_override": "bypass",  # not in allowed list
                    "deleted_at": "now",  # not in allowed list
                },
                headers={"Authorization": "Bearer test-token"},
            )
        assert resp.status_code == 200
        # The UPDATE SQL should not mention admin_override or deleted_at
        sql_arg = conn.execute.await_args.args[0]
        assert "admin_override" not in sql_arg
        assert "deleted_at" not in sql_arg


# ---------------------------------------------------------------------------
# PATCH /api/posts/{post_id} — short-prefix resolution
#
# `posts.id` is a real `uuid` column, so before this fix a pasted 8-char prefix
# (`poindexter posts publish/archive/retitle 0bc9badd`) hit `WHERE id = $1` and
# crashed asyncpg's client-side UUID cast → a 500. The handler now resolves the
# prefix to the full id first (exact-then-unique-LIKE on `id::text`), 404s a
# prefix that matches nothing, and 409s an ambiguous one.
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestUpdatePostPrefixResolution:
    @staticmethod
    def _make_pool(fetch_rows, execute_result="UPDATE 1"):
        conn = MagicMock()
        conn.fetch = AsyncMock(return_value=fetch_rows)
        conn.execute = AsyncMock(return_value=execute_result)
        cm = MagicMock()
        cm.__aenter__ = AsyncMock(return_value=conn)
        cm.__aexit__ = AsyncMock(return_value=None)
        pool = MagicMock()
        pool.acquire = MagicMock(return_value=cm)
        return pool, conn

    def test_unique_prefix_resolves_then_updates_full_id(self):
        pool, conn = self._make_pool(fetch_rows=[{"id": POST_UUID}])
        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)):
            client = TestClient(_build_app())
            resp = client.patch(
                "/api/posts/550e8400",  # 8-char prefix an operator pasted
                json={"title": "Retitled"},
                headers={"Authorization": "Bearer test-token"},
            )
        assert resp.status_code == 200
        # The UPDATE must bind the resolved FULL id, never the bare prefix —
        # otherwise the uuid column cast still fails / matches nothing.
        update_args = conn.execute.await_args.args
        assert "UPDATE posts" in update_args[0]
        assert update_args[-1] == POST_UUID

    def test_ambiguous_prefix_returns_409_without_updating(self):
        pool, conn = self._make_pool(fetch_rows=[{"id": POST_UUID}, {"id": POST_UUID_2}])
        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)):
            client = TestClient(_build_app())
            resp = client.patch(
                "/api/posts/550e8400",
                json={"title": "Retitled"},
                headers={"Authorization": "Bearer test-token"},
            )
        assert resp.status_code == 409
        assert "Ambiguous" in resp.json()["detail"]
        conn.execute.assert_not_called()

    def test_unknown_prefix_returns_404_without_updating(self):
        pool, conn = self._make_pool(fetch_rows=[])
        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)):
            client = TestClient(_build_app())
            resp = client.patch(
                "/api/posts/deadbeef",
                json={"title": "Retitled"},
                headers={"Authorization": "Bearer test-token"},
            )
        assert resp.status_code == 404
        conn.execute.assert_not_called()


# ---------------------------------------------------------------------------
# DELETE /api/posts/{post_id} — delete_post
# ---------------------------------------------------------------------------


_RETIRE = "poindexter.services.static_export_service._retire_slug"


@pytest.mark.unit
class TestDeletePost:
    def test_success_returns_204(self):
        conn = MagicMock()
        conn.fetchrow = AsyncMock(return_value={"slug": "gone"})
        cm = MagicMock()
        cm.__aenter__ = AsyncMock(return_value=conn)
        cm.__aexit__ = AsyncMock(return_value=None)
        pool = MagicMock()
        pool.acquire = MagicMock(return_value=cm)

        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)), \
             patch(_RETIRE, new=AsyncMock()) as retire:
            client = TestClient(_build_app())
            resp = client.delete(
                "/api/posts/post-001",
                headers={"Authorization": "Bearer test-token"},
            )

        assert resp.status_code == 204
        assert retire.await_args.args[0] == "gone"

    def test_not_found_returns_404(self):
        conn = MagicMock()
        conn.fetchrow = AsyncMock(return_value=None)
        cm = MagicMock()
        cm.__aenter__ = AsyncMock(return_value=conn)
        cm.__aexit__ = AsyncMock(return_value=None)
        pool = MagicMock()
        pool.acquire = MagicMock(return_value=cm)

        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)), \
             patch(_RETIRE, new=AsyncMock()) as retire:
            client = TestClient(_build_app())
            resp = client.delete(
                "/api/posts/missing-id",
                headers={"Authorization": "Bearer test-token"},
            )
        assert resp.status_code == 404
        retire.assert_not_awaited()

    def test_delete_uses_id_param(self):
        """Verify the SQL uses the post_id from the URL."""
        conn = MagicMock()
        conn.fetchrow = AsyncMock(return_value={"slug": "gone"})
        cm = MagicMock()
        cm.__aenter__ = AsyncMock(return_value=conn)
        cm.__aexit__ = AsyncMock(return_value=None)
        pool = MagicMock()
        pool.acquire = MagicMock(return_value=cm)

        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)), \
             patch(_RETIRE, new=AsyncMock()):
            client = TestClient(_build_app())
            client.delete(
                "/api/posts/abc-123",
                headers={"Authorization": "Bearer test-token"},
            )

        args = conn.fetchrow.await_args.args
        assert "DELETE FROM posts" in args[0]
        assert args[1] == "abc-123"


# ---------------------------------------------------------------------------
# POST /api/posts/{post_id}/unpublish — unpublish_post_route (#684)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestUnpublishPostRoute:
    """The route is a thin adapter: resolve the id prefix, then delegate to
    services.publish_service.unpublish_post and return its result verbatim."""

    @staticmethod
    def _app_with_site_config():
        from poindexter.services.site_config import SiteConfig
        from poindexter.utils.route_utils import get_site_config_dependency

        app = _build_app()
        app.dependency_overrides[get_site_config_dependency] = lambda: SiteConfig(
            initial_config={"site_url": "https://www.test-site.example.com"}
        )
        return app

    def test_delegates_to_service_and_returns_result(self):
        # A full UUID short-circuits resolve_uuid_prefix (no DB lookup), so the
        # route hands the id straight to the service.
        pool, _conn = _make_pool_mock()
        service_result = {
            "unpublished": True,
            "post_id": POST_UUID,
            "slug": "bad-post",
            "hooks": ["retired"],
        }
        unpublish = AsyncMock(return_value=service_result)
        with patch(
            "poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)
        ), patch("poindexter.services.publish_service.unpublish_post", new=unpublish):
            client = TestClient(self._app_with_site_config())
            resp = client.post(
                f"/api/posts/{POST_UUID}/unpublish",
                headers={"Authorization": "Bearer test-token"},
            )
        assert resp.status_code == 200
        assert resp.json() == service_result
        # Delegated with the resolved full id (positional arg 1 after pool).
        assert unpublish.await_args.args[1] == POST_UUID

    def test_idempotent_noop_surfaces_as_200_with_reason(self):
        pool, _conn = _make_pool_mock()
        unpublish = AsyncMock(
            return_value={
                "unpublished": False,
                "post_id": POST_UUID,
                "reason": "not_published",
                "hooks": [],
            }
        )
        with patch(
            "poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)
        ), patch("poindexter.services.publish_service.unpublish_post", new=unpublish):
            client = TestClient(self._app_with_site_config())
            resp = client.post(
                f"/api/posts/{POST_UUID}/unpublish",
                headers={"Authorization": "Bearer test-token"},
            )
        # An idempotent no-op is a 200 with a reason, not an error.
        assert resp.status_code == 200
        body = resp.json()
        assert body["unpublished"] is False
        assert body["reason"] == "not_published"


# ---------------------------------------------------------------------------
# GET /api/categories/{slug} — get_category_by_slug
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestGetCategoryBySlug:
    def test_success_returns_category(self):
        conn = MagicMock()
        conn.fetchrow = AsyncMock(return_value={
            "id": "cat-1",
            "name": "Tech",
            "slug": "tech",
            "description": "Tech stuff",
            "created_at": NOW,
            "updated_at": NOW,
        })
        cm = MagicMock()
        cm.__aenter__ = AsyncMock(return_value=conn)
        cm.__aexit__ = AsyncMock(return_value=None)
        pool = MagicMock()
        pool.acquire = MagicMock(return_value=cm)

        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)):
            client = TestClient(_build_app())
            resp = client.get("/api/categories/tech")

        assert resp.status_code == 200
        body = resp.json()
        assert body["data"]["slug"] == "tech"
        assert body["data"]["name"] == "Tech"

    def test_not_found_returns_404(self):
        conn = MagicMock()
        conn.fetchrow = AsyncMock(return_value=None)
        cm = MagicMock()
        cm.__aenter__ = AsyncMock(return_value=conn)
        cm.__aexit__ = AsyncMock(return_value=None)
        pool = MagicMock()
        pool.acquire = MagicMock(return_value=cm)

        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)):
            client = TestClient(_build_app())
            resp = client.get("/api/categories/missing")
        assert resp.status_code == 404

    def test_timestamps_isoformatted(self):
        conn = MagicMock()
        conn.fetchrow = AsyncMock(return_value={
            "id": "c1", "name": "T", "slug": "t",
            "description": None, "created_at": NOW, "updated_at": NOW,
        })
        cm = MagicMock()
        cm.__aenter__ = AsyncMock(return_value=conn)
        cm.__aexit__ = AsyncMock(return_value=None)
        pool = MagicMock()
        pool.acquire = MagicMock(return_value=cm)

        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)):
            client = TestClient(_build_app())
            data = client.get("/api/categories/t").json()

        # Timestamps should be ISO format strings
        assert isinstance(data["data"]["created_at"], str)
        assert "T" in data["data"]["created_at"]

    def test_null_timestamps_become_none(self):
        conn = MagicMock()
        conn.fetchrow = AsyncMock(return_value={
            "id": "c1", "name": "T", "slug": "t",
            "description": None, "created_at": None, "updated_at": None,
        })
        cm = MagicMock()
        cm.__aenter__ = AsyncMock(return_value=conn)
        cm.__aexit__ = AsyncMock(return_value=None)
        pool = MagicMock()
        pool.acquire = MagicMock(return_value=cm)

        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)):
            client = TestClient(_build_app())
            data = client.get("/api/categories/t").json()

        assert data["data"]["created_at"] is None
        assert data["data"]["updated_at"] is None


# ---------------------------------------------------------------------------
# POST /api/track/view — DELETED 2026-05-28
#
# The track_page_view endpoint was deleted along with the Vercel proxy at
# web/public-site/app/api/page-views/route.ts. The path had been silent
# since 2026-04-09 because Vercel serverless functions can't reach the
# operator's local Docker network. Replacement is a Cloudflare Worker
# beacon (infrastructure/cloudflare/page-views-beacon/) + the
# sync_cloudflare_analytics job that pulls aggregated rows into the
# page_views table via the CF AE SQL HTTP API.
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# GET /preview/{preview_token} — XSS hardening (audit P0 #6)
#
# The preview HTML page is reachable over Tailscale Funnel (public internet
# in practice). The post fields it renders — title, excerpt, status —
# originate from LLM output that reads attacker-controllable web research,
# so a poisoned page could plant `<script>` or `<img onerror=>` payloads.
# The fix has two layers:
#   1. html-escape every interpolated post field at the Python level
#   2. ship a strict `Content-Security-Policy` so even a markdown-derived
#      script tag in the body cannot execute.
# Both layers are pinned here.
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestPreviewPostHtmlSecurity:
    """Pin the XSS + CSP hardening on `GET /preview/{preview_token}`."""

    _VALID_TOKEN = "a" * 32  # 32-char hex passes the format guard

    def _poisoned_post(self, **overrides):
        """A preview post payload with XSS payloads in every field that
        flows into the HTML template. ``preview_post`` (the underlying
        JSON endpoint) returns the same shape this test inlines below.
        """
        base = {
            "id": "post-xss",
            "title": "<script>alert('xss-title')</script>",
            "excerpt": "<img src=x onerror=alert('xss-excerpt')>",
            "status": "<svg onload=alert('xss-status')>",
            "quality_score": "<b>not-a-number</b>",
            "content": "Body text. <script>alert('xss-body')</script>",
            "featured_image_url": "",
            "has_podcast": False,
            "has_video": False,
            "podcast_url": "",
            "video_url": "",
            "is_preview": True,
        }
        base.update(overrides)
        return base

    def _client_with_stub_preview(self, post):
        """Patch the underlying `preview_post` JSON endpoint to skip the DB
        path entirely — we're testing the HTML renderer's escape contract,
        not the DB lookup.
        """
        from unittest.mock import AsyncMock as _AM
        client = TestClient(_build_app())
        return client, patch(
            "poindexter.routes.cms_routes.preview_post",
            new=_AM(return_value=post),
        )

    def test_rejects_malformed_token_with_404(self):
        client = TestClient(_build_app())
        resp = client.get("/preview/not-hex")
        assert resp.status_code == 404

    def test_xss_in_title_is_html_escaped(self):
        post = self._poisoned_post()
        client, patcher = self._client_with_stub_preview(post)
        with patcher:
            resp = client.get(f"/preview/{self._VALID_TOKEN}")
        assert resp.status_code == 200
        body = resp.text
        # Title appears in <title>, <h1>, and as an <img alt> — all three
        # must be escaped. Raw `<script>` from the title MUST NOT survive.
        assert "<script>alert('xss-title')</script>" not in body
        assert "&lt;script&gt;alert(&#x27;xss-title&#x27;)&lt;/script&gt;" in body

    def test_xss_in_excerpt_and_status_and_quality_are_escaped(self):
        post = self._poisoned_post()
        client, patcher = self._client_with_stub_preview(post)
        with patcher:
            resp = client.get(f"/preview/{self._VALID_TOKEN}")
        body = resp.text
        # Excerpt: `<img onerror=>` payload neutralised.
        assert "<img src=x onerror=" not in body.lower()
        assert "&lt;img src=x onerror=alert(&#x27;xss-excerpt&#x27;)&gt;" in body
        # Status: <svg onload=> neutralised. Note the page uppercases via
        # str.upper(), so the escaped form is also uppercased — the
        # critical contract is that no raw `<svg` survives.
        assert "<svg onload=" not in body.lower()
        # Quality_score: `<b>` markup neutralised even though it's not a
        # scripting tag (the rule is "escape everything operator-facing").
        assert "<b>not-a-number</b>" not in body

    def test_csp_header_blocks_inline_scripts(self):
        """Defense-in-depth: even if a markdown body smuggles a `<script>`
        through (the body is interpolated raw at line 468), the CSP must
        block it. Audit P0 #6 hard requirement.
        """
        post = self._poisoned_post()
        client, patcher = self._client_with_stub_preview(post)
        with patcher:
            resp = client.get(f"/preview/{self._VALID_TOKEN}")
        csp = resp.headers.get("Content-Security-Policy", "")
        assert "default-src 'none'" in csp, (
            f"CSP must default-deny; got: {csp!r}"
        )
        # No 'unsafe-inline' / 'unsafe-eval' for scripts — script-src is
        # absent which means scripts inherit default-src 'none'.
        assert "script-src" not in csp or "'unsafe-inline'" not in csp.split("script-src", 1)[1].split(";", 1)[0]
        # Frames denied so the page can't be embedded for clickjacking.
        assert "frame-ancestors 'none'" in csp

    def test_response_carries_supporting_security_headers(self):
        """The three headers that pair with the CSP — sniff guard,
        Referer suppression, and a 'don't cache the secret token URL'
        directive. All three are part of the audit fix and shouldn't
        silently regress.
        """
        post = self._poisoned_post()
        client, patcher = self._client_with_stub_preview(post)
        with patcher:
            resp = client.get(f"/preview/{self._VALID_TOKEN}")
        assert resp.headers.get("X-Content-Type-Options") == "nosniff"
        assert resp.headers.get("Referrer-Policy") == "no-referrer"
        cache = resp.headers.get("Cache-Control", "")
        assert "no-store" in cache, (
            f"Preview URLs leak the secret token in browser history "
            f"caches unless no-store is set; got Cache-Control={cache!r}"
        )


# ---------------------------------------------------------------------------
# Preview media (Glad-Labs/poindexter#1089)
#
# Both preview branches read their media from media_assets through
# media_approval_service.get_preview_media. They used to check post-keyed files
# ({post_id}.mp3 / .mp4), which match no render since the task-keyed cutover
# (#1460), and the task branch hard-coded "no media" — the branch nearly every
# preview link hits.
# ---------------------------------------------------------------------------

_PREVIEW_TOKEN = "b" * 32

_TASK_PREVIEW_ROW = {
    "task_id": "task-1089",
    "title": "Draft",
    "content": "# Draft\n\nBody.",
    "excerpt": "",
    "featured_image_url": None,
    "seo_title": None,
    "seo_description": None,
    "seo_keywords": None,
    "category": None,
    "quality_score": 88,
    "status": "published",
    "created_at": NOW,
    "updated_at": NOW,
    "metadata": {},
}

_POST_PREVIEW_ROW = {
    **SAMPLE_POST_ROW,
    "id": POST_UUID,
    "preview_token": _PREVIEW_TOKEN,
    "metadata": {},
}


def _preview_client(fetchrow_side_effect, media):
    """TestClient over the real preview_post with the DB and the media lookup
    faked. Returns (client, patches, media_mock)."""
    pool, conn = _make_pool_mock()
    conn.fetchrow = AsyncMock(side_effect=fetchrow_side_effect)
    media_mock = AsyncMock(return_value=media)
    patches = (
        patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)),
        patch("poindexter.routes.cms_routes.get_preview_media", new=media_mock),
    )
    return TestClient(_build_app()), patches, media_mock


@pytest.mark.unit
class TestPreviewMedia:
    def test_task_preview_reads_media_by_task_id(self):
        client, patches, media_mock = _preview_client(
            [None, dict(_TASK_PREVIEW_ROW)],  # no posts row → the task branch
            {"podcast": "https://cdn.example/podcast/v2/p.mp3", "video": None},
        )
        with patches[0], patches[1]:
            resp = client.get(f"/api/posts/preview/{_PREVIEW_TOKEN}")
        assert resp.status_code == 200
        body = resp.json()
        assert body["is_task_preview"] is True
        assert body["has_podcast"] is True
        assert body["podcast_url"] == "https://cdn.example/podcast/v2/p.mp3"
        # A rendered video that isn't approved yet: shown as present, no player.
        assert body["has_video"] is True
        assert "video_url" not in body
        kwargs = media_mock.await_args.kwargs
        assert kwargs["task_id"] == "task-1089"
        assert kwargs["post_id"] is None

    def test_post_preview_reads_media_by_post_id(self):
        client, patches, media_mock = _preview_client(
            [dict(_POST_PREVIEW_ROW)],
            {"video": "https://cdn.example/video/p.mp4"},
        )
        with patches[0], patches[1]:
            resp = client.get(f"/api/posts/preview/{_PREVIEW_TOKEN}")
        assert resp.status_code == 200
        body = resp.json()
        assert body["has_podcast"] is False
        assert "podcast_url" not in body
        assert body["has_video"] is True
        assert body["video_url"] == "https://cdn.example/video/p.mp4"
        assert media_mock.await_args.kwargs["post_id"] == POST_UUID

    def test_preview_without_media_has_no_players(self):
        client, patches, _ = _preview_client([None, dict(_TASK_PREVIEW_ROW)], {})
        with patches[0], patches[1]:
            body = client.get(f"/api/posts/preview/{_PREVIEW_TOKEN}").json()
        assert body["has_podcast"] is False and body["has_video"] is False
        assert "podcast_url" not in body and "video_url" not in body

    def test_preview_never_stats_post_keyed_files(self):
        """The lookup is media_assets only; the old post-keyed file checks
        must not come back."""
        import inspect

        import poindexter.routes.cms_routes as cms

        source = inspect.getsource(cms.preview_post)
        assert "PODCAST_DIR" not in source
        assert "VIDEO_DIR" not in source

    async def test_html_page_renders_the_players(self):
        import poindexter.routes.cms_routes as cms

        post = {
            "title": "T", "content": "body", "status": "published",
            "quality_score": 90, "excerpt": "", "featured_image_url": "",
            "has_podcast": True, "has_video": True,
            "podcast_url": "https://cdn.example/podcast/v2/p.mp3",
            "video_url": "https://cdn.example/video/p.mp4",
        }
        with patch.object(cms, "preview_post", new=AsyncMock(return_value=post)):
            resp = await cms.preview_post_html(_PREVIEW_TOKEN)
        html = resp.body.decode()
        assert '<source src="https://cdn.example/podcast/v2/p.mp3" type="audio/mpeg">' in html
        assert '<source src="https://cdn.example/video/p.mp4" type="video/mp4">' in html
        assert "Podcast Ready" in html and "Video Ready" in html


@pytest.mark.unit
class TestUpdatePostRefreshesLiveSite:
    def test_the_edit_is_pushed_to_the_live_site(self, _stub_live_refresh):
        """2026-10-18: a retitle changed the DB only; the site kept the old title."""
        _stub_live_refresh.return_value = {"refreshed": True, "slug": "kumo",
                                           "exported": True, "revalidated": True}
        conn = MagicMock()
        conn.execute = AsyncMock(return_value="UPDATE 1")
        cm = MagicMock()
        cm.__aenter__ = AsyncMock(return_value=conn)
        cm.__aexit__ = AsyncMock(return_value=None)
        pool = MagicMock()
        pool.acquire = MagicMock(return_value=cm)
        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)):
            app = _build_app()
            from poindexter.utils.route_utils import get_site_config_dependency
            app.dependency_overrides[get_site_config_dependency] = lambda: "SC"
            resp = TestClient(app).patch(
                f"/api/posts/{POST_UUID}", json={"title": "New"},
                headers={"Authorization": "Bearer test-token"},
            )
        assert resp.status_code == 200
        assert resp.json()["live"]["refreshed"] is True
        _stub_live_refresh.assert_awaited_once_with(
            pool, POST_UUID, site_config="SC", was_published=False,
        )

    @pytest.mark.parametrize(
        ("was", "now", "told_it_was_live", "dated"),
        [
            ("published", "archived", True, False),
            ("draft", "archived", False, False),
            ("draft", "published", False, True),
            # `posts publish` on a live post used to move its date to today.
            ("published", "published", True, False),
        ],
    )
    def test_a_status_change_knows_whether_the_post_was_live(
        self, _stub_live_refresh, was, now, told_it_was_live, dated,
    ):
        conn = MagicMock()
        conn.execute = AsyncMock(return_value="UPDATE 1")
        conn.fetchrow = AsyncMock(return_value={"slug": "kumo", "status": was})
        cm = MagicMock()
        cm.__aenter__ = AsyncMock(return_value=conn)
        cm.__aexit__ = AsyncMock(return_value=None)
        pool = MagicMock()
        pool.acquire = MagicMock(return_value=cm)
        with patch("poindexter.routes.cms_routes.get_db_pool", new=AsyncMock(return_value=pool)):
            resp = TestClient(_build_app()).patch(
                f"/api/posts/{POST_UUID}", json={"status": now},
                headers={"Authorization": "Bearer test-token"},
            )
        assert resp.status_code == 200
        assert resp.json()["status"] == now
        assert _stub_live_refresh.await_args.kwargs["was_published"] is told_it_was_live
        assert ("published_at" in conn.execute.await_args.args[0]) is dated
