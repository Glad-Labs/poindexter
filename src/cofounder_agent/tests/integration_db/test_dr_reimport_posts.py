"""The re-import tool rebuilds the posts a database has lost from the public files.

``scripts/dr-reimport-posts-from-r2.py`` runs only when the database is gone, so
nothing noticed it had stopped working: it named itself ``Python-urllib`` (which
Cloudflare answers 403 on the bucket host) and wrote a ``featured_image_alt``
column ``posts`` does not have. This runs it on the real schema, with files built
by the exporter itself, so a change to either side fails here.
"""

from __future__ import annotations

import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from poindexter.services.static_export_service import _post_full, _post_summary

pytestmark = [pytest.mark.integration_db, pytest.mark.asyncio(loop_scope="session")]

_CAT = "11111111-aaaa-4aaa-8aaa-000000000001"
_AUTHOR = "11111111-aaaa-4aaa-8aaa-000000000002"
_LOST = "11111111-aaaa-4aaa-8aaa-000000000003"
_KEPT = "11111111-aaaa-4aaa-8aaa-000000000004"
_WHEN = datetime(2026, 5, 1, 12, 0, tzinfo=timezone.utc)


def _tool() -> Any:
    for parent in Path(__file__).resolve().parents:
        path = parent / "scripts" / "dr-reimport-posts-from-r2.py"
        if path.is_file():
            spec = importlib.util.spec_from_file_location("dr_reimport", path)
            assert spec and spec.loader
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
    pytest.skip("scripts/ is not in this checkout")


def _post(post_id: str, slug: str) -> dict[str, Any]:
    return {
        "id": post_id, "title": f"Title of {slug}", "slug": slug,
        "content": "# Heading\n\nBody.", "excerpt": "An excerpt.",
        "featured_image_url": "https://img/x.jpg", "cover_image_url": "https://img/x.jpg",
        "featured_image_alt": "A rack of servers", "summary": "In brief.",
        "author_id": _AUTHOR, "category_id": _CAT, "status": "published",
        "seo_title": "SEO", "seo_description": "Desc", "seo_keywords": "a, b",
        "published_at": _WHEN, "created_at": _WHEN, "updated_at": _WHEN,
        "distributed_at": _WHEN, "tags": ["dr-local-llm", "dr-gpus"],
    }


async def test_fills_the_gaps_and_leaves_surviving_posts_alone(
    schema_loaded, test_pool, monkeypatch,
):
    tool = _tool()
    posts = [_post(_LOST, "dr-lost-post"), _post(_KEPT, "dr-kept-post")]
    files: dict[str, Any] = {
        "posts/index.json": {"posts": [_post_summary(p) for p in posts]},
        "categories.json": [{"id": _CAT, "name": "DR Cat", "slug": "dr-cat", "description": None}],
        "authors.json": [{"id": _AUTHOR, "name": "DR Author"}],
        **{f"posts/{p['slug']}.json": _post_full(p) for p in posts},
    }
    monkeypatch.setattr(
        tool, "_fetch_json", lambda url: json.loads(json.dumps(files[url.removeprefix("r2/")])),
    )

    async with test_pool.acquire() as conn:
        # The same category under the id a fresh install gave it.
        other_cat = await conn.fetchval(
            "INSERT INTO categories (name, slug) VALUES ('DR Cat', 'dr-cat') RETURNING id",
        )
        await conn.execute(
            "INSERT INTO posts (id, title, slug, content, status) "
            "VALUES ($1::uuid, 'Edited since', 'dr-kept-post', '# Markdown source', 'archived')",
            _KEPT,
        )
    try:
        assert await tool._reimport("r2", schema_loaded, dry_run=False) == {
            "imported": 1, "kept": 1,
        }
        async with test_pool.acquire() as conn:
            row = await conn.fetchrow("SELECT * FROM posts WHERE slug = 'dr-lost-post'")
            tags = await conn.fetch(
                "SELECT t.name, t.slug FROM post_tags pt JOIN tags t ON t.id = pt.tag_id "
                "WHERE pt.post_id = $1::uuid ORDER BY t.slug", _LOST,
            )
            kept = await conn.fetchrow("SELECT * FROM posts WHERE slug = 'dr-kept-post'")
        assert str(row["id"]) == _LOST
        assert row["status"] == "published"
        assert row["published_at"] == row["distributed_at"] == _WHEN
        assert row["category_id"] == other_cat
        assert str(row["author_id"]) == _AUTHOR
        assert "<h1" in row["content"]
        assert json.loads(row["metadata"]) == {
            "featured_image_alt": "A rack of servers", "summary": "In brief.",
            "restored_from": "public_export",
        }
        assert [tuple(t) for t in tags] == [
            ("dr gpus", "dr-gpus"), ("dr local llm", "dr-local-llm"),
        ]
        assert (kept["content"], kept["status"]) == ("# Markdown source", "archived")

        # Safe to run twice, and by name when the index no longer lists the post.
        files["posts/index.json"] = {"posts": []}
        assert await tool._reimport(
            "r2", schema_loaded, dry_run=False, only_slugs=["dr-lost-post"],
        ) == {"imported": 0, "kept": 1}
        with pytest.raises(SystemExit, match="lists no posts"):
            await tool._reimport("r2", schema_loaded, dry_run=False)
    finally:
        async with test_pool.acquire() as conn:
            await conn.execute("DELETE FROM posts WHERE slug LIKE 'dr-%-post'")
            await conn.execute("DELETE FROM tags WHERE slug IN ('dr-local-llm', 'dr-gpus')")
            await conn.execute("DELETE FROM categories WHERE slug = 'dr-cat'")
            await conn.execute("DELETE FROM authors WHERE id = $1::uuid", _AUTHOR)


async def test_names_itself_to_the_bucket_host(monkeypatch):
    """Cloudflare refuses urllib's default client name on the public bucket."""
    tool = _tool()
    seen: list[Any] = []

    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def read(self):
            return b"{}"

    monkeypatch.setattr(
        tool.urllib.request, "urlopen", lambda req, timeout: seen.append(req) or _Resp(),
    )
    tool._fetch_json("https://bucket.example/x.json")
    assert seen[0].get_header("User-agent", "").startswith("poindexter-")
