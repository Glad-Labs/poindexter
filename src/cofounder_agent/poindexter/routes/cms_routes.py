"""
Content Management System API Routes

ASYNC REST endpoints for blog content, categories, and tags.
Using pure asyncpg for non-blocking database access.
"""

from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse

from middleware.api_token_auth import verify_api_token, verify_api_token_optional
from poindexter.modules.content.api import PostsService
from poindexter.services.logger_config import get_logger
from poindexter.services.media_approval_service import get_preview_media
from poindexter.services.preview_page import (
    PREVIEW_PAGE_CSP,
    preview_content_html,
    render_preview_page,
)
from poindexter.utils.error_handler import handle_route_error
from poindexter.utils.rate_limiter import limiter
from poindexter.utils.route_utils import get_database_dependency, get_site_config_dependency
from poindexter.utils.uuid_prefix import resolve_uuid_prefix

logger = get_logger(__name__)
router = APIRouter(tags=["cms"])


@router.get("/images/generated/{filename}")
async def serve_generated_image(filename: str):
    """Serve image-gen-generated images from the local output directory."""
    import os

    from fastapi.responses import FileResponse

    # Sanitize filename to prevent directory traversal: basename strips
    # separators, and the realpath containment check catches what basename
    # can't (e.g. a bare ".." or symlink tricks).
    safe_name = os.path.basename(filename)
    image_dir = os.path.realpath(
        os.path.join(os.path.expanduser("~"), "Downloads", "glad-labs-generated-images"),
    )
    path = os.path.realpath(os.path.join(image_dir, safe_name))

    if os.path.commonpath([path, image_dir]) != image_dir or not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="Image not found")
    return FileResponse(path, media_type="image/png")


# generate_excerpt_from_content and map_featured_image_to_coverimage live in
# utils.content_formatting (Glad-Labs/poindexter#1341 — shared with PostsService
# to avoid duplication). The preview page's markdown -> HTML step and its HTML
# document live in services.preview_page, shared with the qa.vision
# rendered-preview screenshot so both render the same page.


async def get_db_pool():
    """Get database pool from the shared DatabaseService (injected at startup).

    Uses the centralized service container instead of instantiating a new
    DatabaseService mid-request, which would bypass the connection pool.
    """
    db_service = get_database_dependency()
    return db_service.pool


# ============================================================================
# POSTS ENDPOINTS
# ============================================================================


@router.get("/api/posts")
@limiter.limit("60/minute")
async def list_posts(
    request: Request,
    offset: int = Query(0, ge=0, le=10000, description="Number of posts to skip"),
    skip: int = Query(
        0,
        ge=0,
        le=10000,
        # `deprecated=True` → OpenAPI param `deprecated: true` (poindexter#752
        # item 4), so the legacy alias is machine-visible, not prose-only.
        deprecated=True,
        description="Alias for offset (deprecated — use offset)",
    ),
    limit: int = Query(20, ge=1, le=100),
    published_only: bool = Query(True),
    token: str | None = Depends(verify_api_token_optional),
):
    """
    List all blog posts with pagination (ASYNC).
    Returns: {posts: [...], total: N, offset: N, limit: N}

    Note: 'skip' is accepted as a deprecated alias for 'offset' for backwards compatibility.
    Unauthenticated callers always receive published posts only (published_only=True enforced).
    """
    # Resolve offset: explicit 'offset' param wins; fall back to legacy 'skip'
    offset = offset if offset != 0 else skip
    # Unauthenticated callers cannot request draft/unpublished posts
    if token is None:
        published_only = True
    try:
        pool = await get_db_pool()
        svc = PostsService(pool=pool)
        return await svc.list_posts(offset=offset, limit=limit, published_only=published_only)
    except Exception as e:
        raise await handle_route_error(e, "list_posts", logger) from e


async def _attach_preview_media(
    conn: Any,
    target: dict[str, Any],
    site_config: Any,
    *,
    post_id: str | None = None,
    task_id: str | None = None,
) -> None:
    """Fill a preview's media fields from ``media_assets``.

    ``has_podcast`` / ``has_video`` say an asset is recorded. ``podcast_url`` /
    ``video_url`` are set only when a published copy exists to play: see
    ``media_approval_service.get_preview_media``. Both preview pages, this
    router's HTML one and the public site's, read exactly these four fields.
    """
    media = await get_preview_media(
        conn, site_config=site_config, post_id=post_id, task_id=task_id,
    )
    target["has_podcast"] = "podcast" in media
    target["has_video"] = "video" in media
    if media.get("podcast"):
        target["podcast_url"] = media["podcast"]
    if media.get("video"):
        target["video_url"] = media["video"]


@router.get("/api/posts/preview/{preview_token}")
async def preview_post(
    preview_token: str,
    site_config_dep = Depends(get_site_config_dependency),
):
    """
    Preview a draft post using a secret token. No auth required — the token IS the auth.
    Used for mobile preview before publishing.
    """
    import re
    # Validate token format (hex only, prevent injection)
    if not re.match(r'^[a-f0-9]{32}$', preview_token):
        raise HTTPException(status_code=404, detail="Post not found")
    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT id, title, slug, content, excerpt, featured_image_url, cover_image_url,
                       category_id, published_at, created_at, updated_at,
                       seo_title, seo_description, seo_keywords, status, author_id,
                       preview_token, metadata
                FROM posts
                WHERE preview_token = $1
                """,
                preview_token,
            )
            if row:
                post = dict(row)
                for dt_field in ("published_at", "created_at", "updated_at"):
                    if post.get(dt_field):
                        post[dt_field] = post[dt_field].isoformat()
                await _attach_preview_media(
                    conn, post, site_config_dep, post_id=str(post["id"]),
                )
                post["is_preview"] = True

                # Render content the SAME way as the task path (and the
                # published page): unwrap any leaked writer JSON envelope, then
                # markdown -> HTML so headings/emphasis AND inline images (both
                # `![](…)` markdown and embedded `<img>` HTML) render — instead
                # of returning raw content where `###` shows as literal text and
                # markdown images never appear. This is what made the preview
                # diverge from the published output. (#540)
                if post.get("content"):
                    post["content"] = preview_content_html(post["content"])

                return post

            # No post row yet — check content_tasks (pre-approval preview)
            # Use COALESCE(title, topic) so the generated canonical title
            # is preferred over the raw topic string.
            task_row = await conn.fetchrow(
                """
                SELECT task_id, COALESCE(title, topic) AS title, content, excerpt,
                       featured_image_url, seo_title, seo_description, seo_keywords,
                       category, quality_score, status, created_at, updated_at, metadata
                FROM content_tasks
                WHERE metadata->>'preview_token' = $1
                """,
                preview_token,
            )
            if not task_row:
                raise HTTPException(status_code=404, detail="Post not found")

            task = dict(task_row)
            for dt_field in ("created_at", "updated_at"):
                if task.get(dt_field):
                    task[dt_field] = task[dt_field].isoformat()
            # Unwrap any leaked writer JSON envelope (e.g. a ```json-fenced
            # {"title": ..., "post_body": "<markdown>"} that slipped past the
            # generation-time unwrap) BEFORE rendering, so the preview shows
            # the article — not a raw JSON code block — matching the published
            # output. Then convert markdown to HTML for frontend rendering.
            if task.get("content"):
                task["content"] = preview_content_html(task["content"])
            task["id"] = task.get("task_id", "")  # Frontend expects 'id'
            task["is_preview"] = True
            task["is_task_preview"] = True  # Flag: this is a task, not a published post
            task["slug"] = None
            # Media renders once the task clears Gate 1, so an approved or
            # published task's preview has some; an awaiting-approval one has
            # none yet. This branch serves nearly every preview link: the
            # pipeline no longer writes posts.preview_token.
            await _attach_preview_media(
                conn, task, site_config_dep, task_id=task["task_id"],
            )
            return task
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Preview fetch error: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to fetch preview") from e


@router.get("/preview/{preview_token}", response_class=Response)
async def preview_post_html(
    preview_token: str,
    site_config_dep = Depends(get_site_config_dependency),
):
    """
    Render a mobile-friendly HTML preview page for a draft post.
    Accessible over Tailscale — no Next.js needed.
    """
    import re as _re
    if not _re.match(r'^[a-f0-9]{32}$', preview_token):
        return Response(content="Not found", status_code=404, media_type="text/html")

    # Reuse the JSON preview endpoint logic. Forward the resolved SiteConfig —
    # calling preview_post() bare left site_config_dep as an unresolved
    # Depends sentinel, 500-ing the posts path at the storage_public_url read.
    post = await preview_post(preview_token, site_config_dep)
    if not post:
        return Response(content="Not found", status_code=404, media_type="text/html")

    # Handle both dict (from task preview) and response model
    if hasattr(post, "body"):
        import json as _json
        post = _json.loads(post.body)

    # One renderer for the operator's page and the qa.vision screenshot of
    # the in-flight draft (services/preview_page.py), so the vision verdict
    # is about the page this route serves.
    html = render_preview_page(post)

    return Response(
        content=html,
        media_type="text/html; charset=utf-8",
        headers={
            "Content-Security-Policy": PREVIEW_PAGE_CSP,
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            # No-cache so a rotated/revoked preview token doesn't sit
            # in a CDN edge after the operator burns it.
            "Cache-Control": "private, no-cache, no-store, must-revalidate",
        },
    )


@router.get("/api/posts/search")
@limiter.limit("30/minute")
async def search_posts(
    request: Request,
    q: str = Query("", description="Search term to match against title, content, or slug"),
    limit: int = Query(50, ge=1, le=100, description="Maximum posts to return"),
):
    """
    Search published posts by title, content, or slug (ASYNC).
    Returns: {posts: [...], total: N, offset: 0, limit: N}
    No auth required (public endpoint).
    """
    try:
        pool = await get_db_pool()
        svc = PostsService(pool=pool)
        return await svc.search_posts(q=q, limit=limit)
    except Exception as e:
        raise await handle_route_error(e, "search_posts", logger) from e


@router.get("/api/posts/{slug}")
@limiter.limit("60/minute")
async def get_post_by_slug(
    request: Request,
    slug: str,
    format: Literal["html", "markdown"] = "html",  # noqa: A002 — public query parameter name
):
    """
    Get single post by slug with full content and tags (ASYNC).
    Returns: {data: {...}, meta: {tags: [...]}}

    ``content`` is rendered HTML by default. ``?format=markdown`` returns the
    stored markdown instead, which is what ``poindexter posts edit-body``
    edits and PATCHes back.
    """
    try:
        pool = await get_db_pool()
        svc = PostsService(pool=pool)
        result = await svc.get_post_by_slug(slug, raw_content=format == "markdown")
        if result is None:
            raise HTTPException(status_code=404, detail="Post not found")
        return result
    except HTTPException:
        raise
    except Exception as e:
        raise await handle_route_error(e, "get_post_by_slug", logger) from e


@router.patch("/api/posts/{post_id}")
async def update_post(
    post_id: str,
    updates: dict,
    token: str = Depends(verify_api_token),
    site_config_dep=Depends(get_site_config_dependency),
):
    """
    Update a blog post by ID.
    Allowed fields: title, slug, content, excerpt, featured_image_url, status,
    tags, seo_title, seo_description, seo_keywords, published_at.

    When status is set to 'scheduled', published_at must be a valid future
    ISO 8601 datetime. When status is 'published' and published_at is not
    provided, it defaults to the current UTC time, except on a post that is
    already published, which keeps its date. A post this takes out of
    'published' is removed from the live site before the call returns.
    """
    try:
        allowed = {
            "title",
            "slug",
            "content",
            "excerpt",
            "featured_image_url",
            "cover_image_url",
            "status",
            "tags",
            "seo_title",
            "seo_description",
            "seo_keywords",
            "published_at",
        }
        filtered = {k: v for k, v in updates.items() if k in allowed}
        if not filtered:
            raise HTTPException(status_code=400, detail="No valid fields to update")

        # Parse and validate published_at if provided
        parsed_published_at = None
        if "published_at" in filtered:
            raw = filtered["published_at"]
            if isinstance(raw, datetime):
                parsed = raw
            elif isinstance(raw, str):
                value = raw.strip()
                if value.endswith("Z"):
                    value = value[:-1] + "+00:00"
                try:
                    parsed = datetime.fromisoformat(value)
                except ValueError as exc:
                    raise HTTPException(
                        status_code=400, detail="published_at must be a valid ISO 8601 datetime"
                    ) from exc
            else:
                raise HTTPException(
                    status_code=400, detail="published_at must be a datetime or ISO 8601 string"
                )

            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            parsed_published_at = parsed
            filtered["published_at"] = parsed_published_at

        # Handle scheduling: if status is 'scheduled', published_at must be a future date
        if filtered.get("status") == "scheduled":
            if parsed_published_at is None:
                raise HTTPException(
                    status_code=400, detail="published_at is required when scheduling a post"
                )
            if parsed_published_at <= datetime.now(timezone.utc):
                raise HTTPException(
                    status_code=400,
                    detail="published_at must be a future datetime when status is 'scheduled'",
                )
        # Validate column identifiers to prevent SQL injection
        from poindexter.utils.sql_safety import SQLIdentifierValidator

        pool = await get_db_pool()
        # Operators paste 8-char id prefixes from the dashboards / `poindexter
        # posts list`. posts.id is a real `uuid`, so a bare prefix in the
        # exact-match `WHERE id = $N` below would crash asyncpg's client-side
        # cast (a 500). Expand it to the full id first — 404 if it matches no
        # post, 409 if the prefix is ambiguous. A full UUID passes through
        # untouched (no DB round trip), keeping behaviour identical for the
        # MCP server / brain daemon callers.
        post_id = await resolve_uuid_prefix(
            pool, table="posts", column="id", value=post_id, noun="post"
        )

        before = (
            await PostsService(pool=pool).get_slug_and_status(post_id)
            if filtered.keys() & {"slug", "status"}
            else None
        )
        old_slug = before["slug"] if before else None
        was_published = before is not None and before["status"] == "published"

        # Publishing now sets published_at to now, unless the post already is
        # published: running `posts publish` twice must not re-date it.
        if (
            filtered.get("status") == "published"
            and "published_at" not in filtered
            and not was_published
        ):
            filtered["published_at"] = datetime.now(timezone.utc)

        set_parts = []
        params = []
        for i, (raw_col, val) in enumerate(filtered.items(), 1):
            col = SQLIdentifierValidator.safe_identifier(raw_col, "column")
            set_parts.append(f"{col} = ${i}")
            params.append(val)
        params.append(post_id)
        set_clause = ", ".join(set_parts)

        async with pool.acquire() as conn:
            result = await conn.execute(
                f"UPDATE posts SET {set_clause}, updated_at = NOW() WHERE id = ${len(params)}",  # nosec B608  # set_clause built from `allowed` allowlist (line 637) + SQLIdentifierValidator.safe_identifier (line 702); values use $N params
                *params,
            )
            if result == "UPDATE 0":
                raise HTTPException(status_code=404, detail="Post not found")
        # A published post is served from its static JSON, so the edit
        # reaches readers only once it is re-exported (publish_service).
        from poindexter.services.publish_service import refresh_live_post

        live = await refresh_live_post(
            pool, post_id, site_config=site_config_dep, was_published=was_published,
        )
        if old_slug and old_slug != filtered.get("slug", old_slug):
            # No row carries the old slug any more, so nothing else retires it.
            from poindexter.services.static_export_service import _retire_slug

            await _retire_slug(old_slug, site_config=site_config_dep)
        body = {"success": True, "message": "Post updated", "live": live}
        if "status" in filtered:
            body["status"] = filtered["status"]
        return body
    except HTTPException:
        raise
    except Exception as e:
        raise await handle_route_error(e, "update_post", logger) from e


@router.post("/api/posts/{post_id}/unpublish")
async def unpublish_post_route(
    post_id: str,
    token: str = Depends(verify_api_token),
    site_config_dep=Depends(get_site_config_dependency),
):
    """Take a published post offline — immediate rollback for a bad publish.

    Flips ``status`` ``published`` → ``draft`` (and its task back to
    ``approved``) and removes the post from the live site. Idempotent: a post that isn't currently published returns
    ``unpublished: false`` with a reason. Accepts a full UUID or 8-char prefix.
    """
    try:
        from poindexter.services.publish_service import unpublish_post

        pool = await get_db_pool()
        # 404 if the prefix matches no post, 409 if ambiguous; a full UUID
        # passes through untouched (same as update_post / delete_post).
        post_id = await resolve_uuid_prefix(
            pool, table="posts", column="id", value=post_id, noun="post"
        )
        return await unpublish_post(pool, post_id, site_config=site_config_dep)
    except HTTPException:
        raise
    except Exception as e:
        raise await handle_route_error(e, "unpublish_post", logger) from e


@router.delete("/api/posts/{post_id}", status_code=204)
async def delete_post(
    post_id: str,
    token: str = Depends(verify_api_token),
    site_config_dep=Depends(get_site_config_dependency),
):
    """Delete a blog post by ID, and its public file with it."""
    try:
        pool = await get_db_pool()
        svc = PostsService(pool=pool)
        deleted = await svc.delete_post(post_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Post not found")
        if deleted["slug"]:
            from poindexter.services.static_export_service import _retire_slug

            await _retire_slug(deleted["slug"], site_config=site_config_dep)
    except HTTPException:
        raise
    except Exception as e:
        raise await handle_route_error(e, "delete_post", logger) from e


# ============================================================================
# CATEGORIES ENDPOINTS
# ============================================================================


@router.get("/api/categories")
@limiter.limit("60/minute")
async def list_categories(
    request: Request,
    offset: int = Query(0, ge=0, description="Number of categories to skip"),
    limit: int = Query(100, ge=1, le=500, description="Maximum categories to return"),
):
    """
    List categories with optional pagination (ASYNC).
    Returns: {categories: [...], total: N, offset: N, limit: N}
    """
    try:
        pool = await get_db_pool()
        svc = PostsService(pool=pool)
        return await svc.list_categories(offset=offset, limit=limit)
    except Exception as e:
        raise await handle_route_error(e, "list_categories", logger) from e


@router.get("/api/categories/{slug}")
@limiter.limit("60/minute")
async def get_category_by_slug(request: Request, slug: str) -> dict[str, Any]:
    """
    Get a single category by slug (ASYNC).
    Returns: {data: {...}}
    No auth required (public endpoint).
    """
    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT id, name, slug, description, created_at, updated_at
                FROM categories
                WHERE slug = $1
                """,
                slug,
            )

            if not row:
                raise HTTPException(status_code=404, detail="Category not found")

            category = dict(row)
            category["created_at"] = (
                category["created_at"].isoformat() if category["created_at"] else None
            )
            category["updated_at"] = (
                category["updated_at"].isoformat() if category["updated_at"] else None
            )

            return {"data": category}
    except HTTPException:
        raise
    except Exception as e:
        raise await handle_route_error(e, "get_category_by_slug", logger) from e


# ============================================================================
# TAGS ENDPOINTS
# ============================================================================


@router.get("/api/tags")
@limiter.limit("60/minute")
async def list_tags(
    request: Request,
    offset: int = Query(0, ge=0, description="Number of tags to skip"),
    limit: int = Query(100, ge=1, le=500, description="Maximum tags to return"),
):
    """
    List tags with optional pagination (ASYNC).
    Returns: {tags: [...], total: N, offset: N, limit: N}
    """
    try:
        pool = await get_db_pool()
        svc = PostsService(pool=pool)
        return await svc.list_tags(offset=offset, limit=limit)
    except Exception as e:
        raise await handle_route_error(e, "list_tags", logger) from e


# ============================================================================
# ANALYTICS — page-view aggregates from CF Analytics Engine
# ============================================================================
#
# The legacy /api/track/view endpoint was deleted 2026-05-28 along with the
# Vercel proxy that fronted it (web/public-site/app/api/page-views/route.ts).
# The endpoint had been receiving zero traffic since 2026-04-09 because the
# Vercel serverless functions that fronted it cannot reach the operator's
# local Docker network (poindexter-worker:8002).
#
# The replacement is a Cloudflare Worker beacon at
# infrastructure/cloudflare/page-views-beacon/ that writes one data point
# per view to Cloudflare Analytics Engine. Backend job
# services/jobs/sync_cloudflare_analytics.py pulls aggregated rows out
# via the CF AE SQL HTTP API every 5 minutes and inserts them into the
# existing page_views table — the consumer surfaces (Grafana panels,
# posts.view_count updates, lab_outcomes_v1.views_*_post_publish columns)
# all keep reading from page_views unchanged.


@router.get("/api/analytics/views")
@limiter.limit("30/minute")
async def get_view_stats(
    request: Request,
    days: int = Query(7, ge=1, le=90),
    token: str = Depends(verify_api_token),
):
    """Get page view statistics. Auth required."""
    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            # Reader KPI reads page_views_human (is_bot=false) — bot floods are
            # excluded here; liveness/anomaly signals stay on raw page_views.
            # Views per day
            daily = await conn.fetch(
                "SELECT date_trunc('day', created_at)::date as day, COUNT(*) as views "
                "FROM page_views_human WHERE created_at > NOW() - ($1 || ' days')::interval "
                "GROUP BY 1 ORDER BY 1",
                str(days),
            )
            # Top posts
            top = await conn.fetch(
                "SELECT slug, COUNT(*) as views FROM page_views_human "
                "WHERE slug IS NOT NULL AND slug != '' "
                "AND created_at > NOW() - ($1 || ' days')::interval "
                "GROUP BY slug ORDER BY views DESC LIMIT 20",
                str(days),
            )
            # Top referrers
            refs = await conn.fetch(
                "SELECT referrer, COUNT(*) as views FROM page_views_human "
                "WHERE referrer IS NOT NULL AND referrer != '' "
                "AND created_at > NOW() - ($1 || ' days')::interval "
                "GROUP BY referrer ORDER BY views DESC LIMIT 10",
                str(days),
            )
        return {
            "period_days": days,
            "daily": [{"day": str(r["day"]), "views": r["views"]} for r in daily],
            "top_posts": [{"slug": r["slug"], "views": r["views"]} for r in top],
            "top_referrers": [{"referrer": r["referrer"], "views": r["views"]} for r in refs],
        }
    except Exception as e:
        logger.error("[ANALYTICS] Failed: %s", e, exc_info=True)
        # Signal the failure via the HTTP status, not a 200 with an {error}
        # body that monitors/clients read as success (poindexter#637).
        raise HTTPException(status_code=503, detail="analytics_unavailable") from e


# ============================================================================
# STATIC EXPORT — push-only headless CMS output
# ============================================================================


@router.post("/api/export/rebuild", dependencies=[Depends(verify_api_token)])
async def rebuild_static_export(
    db_service=Depends(get_database_dependency),
    site_config_dep=Depends(get_site_config_dependency),
):
    """Full rebuild of all static JSON files on CDN.

    Regenerates: posts index, individual post files, JSON feed,
    categories, authors, sitemap, and manifest.
    """
    pool = db_service.pool

    try:
        from poindexter.services.static_export_service import export_full_rebuild
        # #272 Phase-2d: export_full_rebuild requires an explicit site_config.
        result = await export_full_rebuild(pool, site_config=site_config_dep)

        # A full rebuild re-uploads every JSON file to R2, but the Next.js
        # data cache has NO TTL — it serves the old JSON until a tag
        # invalidation fires (see web/public-site/lib/posts.ts). Without
        # this, an operator rebuild silently leaves the live site stale:
        # the export path was decoupled from revalidation, so only the
        # publish path ever busted the cache. Revalidate the canonical post
        # tags — per-slug pages are tagged 'posts' too, so one revalidate
        # refreshes the index AND every post page. Non-fatal: a revalidation
        # failure must not fail the rebuild (the R2 write already landed).
        revalidation_success = False
        if result.get("success"):
            try:
                from poindexter.services.revalidation_service import (
                    trigger_nextjs_revalidation,
                )

                revalidation_success = await trigger_nextjs_revalidation(
                    paths=["/", "/archive", "/posts", "/sitemap.xml", "/feed.xml"],
                    tags=["posts", "post-index"],
                    site_config=site_config_dep,
                )
                if not revalidation_success:
                    logger.warning(
                        "[STATIC_EXPORT] rebuild succeeded but ISR "
                        "revalidation returned failure — live site may "
                        "serve stale cached JSON until the next publish"
                    )
            except Exception as reval_err:  # noqa: BLE001 — non-fatal
                logger.warning(
                    "[STATIC_EXPORT] rebuild revalidation error (non-fatal): %s",
                    reval_err,
                )
        result["revalidation_success"] = revalidation_success
        status_code = 200 if result.get("success") else 207
        return JSONResponse(content=result, status_code=status_code)
    except Exception as e:
        logger.error("[STATIC_EXPORT] Rebuild failed: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Static export rebuild failed") from e
