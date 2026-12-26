#!/usr/bin/env python3
"""
DR tool — re-import published posts from R2 static export into a fresh
poindexter_brain database. Used in DB-2 (volume-loss) recovery when no
pg_restore backup is available.

Source: static/posts/index.json + static/posts/<slug>.json on R2/CDN.
Target: `posts` table in poindexter_brain.

Usage:
  python scripts/dr-reimport-posts-from-r2.py \\
      --r2-url https://pub-xxx.r2.dev/static \\
      --database-url postgresql://poindexter:<pw>@localhost:5433/poindexter_brain

If --r2-url is omitted, reads NEXT_PUBLIC_STATIC_URL env var (same source the
Next.js frontend uses). If --database-url is omitted, reads bootstrap.toml via
brain.bootstrap.resolve_database_url().

Only fills gaps: a post the database already has, in any status, is left alone, so
it is safe on a database restored from an older dump and safe to run twice.

Restores the published posts with their categories, authors and tags. The public
files do not hold the markdown source (bodies come back as HTML), the pipeline task
behind each post, view counts, drafts, or any settings.

Run it BEFORE starting the worker: the worker rebuilds the public index from the
database, and this tool reads that index.
"""

import argparse
import asyncio
import json
import logging
import os
import urllib.request
from datetime import UTC, datetime
from typing import Any

logger = logging.getLogger("dr-reimport")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

# A literal on purpose: this tool runs when the database is gone, so it cannot
# read ``storage_public_url``. It must name the same bucket as the public
# site's ``DEFAULT_STATIC_URL``, path included, and
# ``tests/unit/test_bucket_host_agreement.py`` fails when the two drift. A stale
# default would restore from the OLD bucket, and only on the day it is needed.
_DEFAULT_R2_URL = "https://pub-1432fdefa18e47ad98f213a8a2bf14d5.r2.dev/static"


def _fetch_json(url: str) -> Any:
    logger.info("  GET %s", url)
    # Cloudflare answers 403 to urllib's default "Python-urllib/3.x" on the
    # public bucket host, so without a name of its own this tool fetched nothing.
    req = urllib.request.Request(url, headers={"User-Agent": "poindexter-dr-reimport/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())


def _resolve_r2_url(arg: str | None) -> str:
    if arg:
        return arg.rstrip("/")
    env = os.environ.get("NEXT_PUBLIC_STATIC_URL")
    if env:
        return env.rstrip("/")
    return _DEFAULT_R2_URL


def _resolve_database_url(arg: str | None) -> str:
    # Force IPv4 on every path: on Windows ``localhost`` resolves to ``::1``
    # first and Docker Desktop's IPv6 port-proxy silently drops connections.
    # (mirrors scripts/gpu-scraper.py, #1796)
    if arg:
        return arg.replace("@localhost:", "@127.0.0.1:")
    try:
        from poindexter.brain.bootstrap import resolve_database_url  # type: ignore[import]

        maybe = resolve_database_url()
        url = asyncio.run(maybe) if asyncio.iscoroutine(maybe) else maybe  # type: ignore[arg-type]
        if url:
            return url.replace("@localhost:", "@127.0.0.1:")
    except Exception:
        pass
    # Last resort: standard env vars
    for key in ("DATABASE_URL", "LOCAL_DATABASE_URL", "POINDEXTER_MEMORY_DSN"):
        val = os.environ.get(key)
        if val:
            return val.replace("@localhost:", "@127.0.0.1:")
    raise SystemExit(
        "Cannot resolve database URL. Pass --database-url or set DATABASE_URL."
    )


# Only the empty places: a post the database still has is never touched. The public
# file holds rendered HTML, so writing it over a surviving row would replace that
# post's markdown source.
_INSERT_POST_SQL = """
INSERT INTO posts (
    id, title, slug, content, excerpt,
    featured_image_url, cover_image_url,
    author_id, category_id, status,
    seo_title, seo_description, seo_keywords,
    published_at, created_at, updated_at, distributed_at, metadata
)
VALUES (
    $1::uuid, $2, $3, $4, $5,
    $6, $7,
    $8::uuid, $9::uuid, 'published',
    $10, $11, $12,
    $13::timestamptz, $14::timestamptz, $15::timestamptz, $16::timestamptz, $17::jsonb
)
ON CONFLICT DO NOTHING
RETURNING id
"""


def _parse_ts(val: str | None) -> datetime | None:
    if not val:
        return None
    try:
        return datetime.fromisoformat(val.replace("Z", "+00:00"))
    except Exception:
        return None


async def _import_lookups(conn: Any, r2_url: str) -> dict[str, str]:
    """Restore categories and authors. Returns old category id -> id in this database."""
    ids: dict[str, str] = {}
    for cat in _fetch_json(f"{r2_url}/categories.json"):
        await conn.execute(
            "INSERT INTO categories (id, name, slug, description) "
            "VALUES ($1::uuid, $2, $3, $4) ON CONFLICT DO NOTHING",
            cat["id"], cat["name"], cat["slug"], cat.get("description"),
        )
        # A fresh install may already hold the category under another id.
        found = await conn.fetchval("SELECT id FROM categories WHERE slug = $1", cat["slug"])
        if found:
            ids[cat["id"]] = str(found)
    for author in _fetch_json(f"{r2_url}/authors.json"):
        await conn.execute(
            "INSERT INTO authors (id, name) VALUES ($1::uuid, $2) ON CONFLICT DO NOTHING",
            author["id"], author["name"],
        )
    return ids


async def _import_tags(conn: Any, post_id: str, slugs: list[str]) -> None:
    for slug in slugs:
        # The public file carries tag slugs only; the site's tag names are the
        # slugs with spaces.
        await conn.execute(
            "INSERT INTO tags (name, slug) VALUES ($1, $2) ON CONFLICT DO NOTHING",
            slug.replace("-", " "), slug,
        )
        await conn.execute(
            "INSERT INTO post_tags (post_id, tag_id) "
            "SELECT $1::uuid, id FROM tags WHERE slug = $2 ON CONFLICT DO NOTHING",
            post_id, slug,
        )


async def _reimport(
    r2_url: str, database_url: str, dry_run: bool, only_slugs: list[str] | None = None,
) -> dict[str, int]:
    import asyncpg  # type: ignore[import]

    if only_slugs:
        slugs = list(only_slugs)
    else:
        index = _fetch_json(f"{r2_url}/posts/index.json")
        # index.json is either a list of post objects or {"posts": [...]}
        posts_meta: list[dict] = index if isinstance(index, list) else index.get("posts", [])
        slugs = [m["slug"] for m in posts_meta if m.get("slug")]
        logger.info("Index lists %d post(s)", len(slugs))
        if not slugs:
            raise SystemExit(
                "The public index lists no posts. If the files are still there, "
                "name them with --slug (repeatable)."
            )

    imported = kept = errors = 0
    now = datetime.now(tz=UTC)

    conn = await asyncpg.connect(database_url)
    try:
        category_ids = {} if dry_run else await _import_lookups(conn, r2_url)

        for slug in slugs:
            if await conn.fetchval("SELECT 1 FROM posts WHERE slug = $1", slug):
                kept += 1
                continue
            try:
                full = _fetch_json(f"{r2_url}/posts/{slug}.json")
                post_id = full["id"]
            except Exception as exc:
                logger.error("  FAILED to fetch posts/%s.json: %r", slug, exc)
                errors += 1
                continue

            if dry_run:
                logger.info("  [DRY-RUN] would import %s (%s)", slug, post_id)
                imported += 1
                continue

            metadata = {
                key: full[key] for key in ("featured_image_alt", "summary") if full.get(key)
            }
            metadata["restored_from"] = "public_export"
            category_id = full.get("category_id")
            async with conn.transaction():
                inserted = await conn.fetchval(
                    _INSERT_POST_SQL,
                    post_id,
                    full.get("title", ""),
                    slug,
                    full.get("content", ""),
                    full.get("excerpt"),
                    full.get("featured_image_url"),
                    full.get("cover_image_url"),
                    full.get("author_id"),
                    category_ids.get(category_id, category_id),
                    full.get("seo_title"),
                    full.get("seo_description"),
                    full.get("seo_keywords"),
                    _parse_ts(full.get("published_at")),
                    _parse_ts(full.get("created_at")) or now,
                    _parse_ts(full.get("updated_at")) or now,
                    _parse_ts(full.get("distributed_at")),
                    json.dumps(metadata),
                )
                if inserted is None:  # the id exists under another slug
                    logger.warning("  %s: id %s is already in posts, kept it", slug, post_id)
                    kept += 1
                    continue
                await _import_tags(conn, post_id, full.get("tags") or [])
            logger.info("  imported %s", slug)
            imported += 1
    finally:
        await conn.close()

    logger.info(
        "Done. imported=%d  already in the database=%d  errors=%d%s",
        imported,
        kept,
        errors,
        "  (DRY-RUN — nothing written)" if dry_run else "",
    )
    if errors:
        raise SystemExit(f"{errors} post(s) failed to fetch — check logs above.")
    return {"imported": imported, "kept": kept}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--r2-url", help="Base R2 static URL (without trailing /)")
    parser.add_argument("--database-url", help="PostgreSQL DSN")
    parser.add_argument(
        "--slug",
        action="append",
        metavar="SLUG",
        help="Import this post only, without reading the public index (repeatable)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Fetch and validate but do not write to the database",
    )
    args = parser.parse_args()

    r2_url = _resolve_r2_url(args.r2_url)
    database_url = _resolve_database_url(args.database_url)

    logger.info("R2 source : %s", r2_url)
    logger.info("DB target : %s", database_url.split("@")[-1])  # hide creds

    asyncio.run(_reimport(r2_url, database_url, args.dry_run, args.slug))


if __name__ == "__main__":
    main()
