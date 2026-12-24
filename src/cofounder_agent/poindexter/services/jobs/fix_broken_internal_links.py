"""FixBrokenInternalLinksJob — strip ``/posts/<slug>`` links to non-published posts.

Replaces ``IdleWorker._fix_broken_internal_links``. Runs every 24h by
default. Pulls the set of currently-published slugs, scans every
published post's content for ``/posts/<slug>`` references, and removes
anchors / markdown links / sidebar list items pointing at slugs that
are no longer in the published set (drafted, rejected, or deleted).

Both spellings of a link to this site count: relative (``/posts/x``) and
absolute (``https://www.<site>/posts/x``, matched against ``site_url``). Until
2026-12-24 the job FOUND absolute links but could only strip relative ones, so
two dead links sat in published posts while every run reported "rewrote 0". A
stale link that survives the strip is now reported (``links_unresolved``).

Keeps the link *text* in place for markdown/anchor forms so the reader
doesn't get a broken dangling reference; the list-item form is stripped
wholesale because it's usually a "Related Posts" bullet that stops
making sense once the target is gone.

Writes back to ``posts.content`` + updates ``updated_at``, then re-exports the
post, because the site reads the export. This is a
content-modifying job (one of the few), so ``idempotent`` stays True
(re-running is safe: the same stale links will no-op on the second
pass).

Config (``plugin.job.fix_broken_internal_links``):
- ``config.file_gitea_issue`` (default true) — file a dedup'd issue
  when any posts were rewritten.
"""

from __future__ import annotations

import logging
import re
from typing import Any
from urllib.parse import urlsplit

from poindexter.plugins.job import JobResult
from poindexter.services.static_export_service import reexport_posts
from poindexter.utils.exception_format import describe_exception
from poindexter.utils.findings import emit_finding

logger = logging.getLogger(__name__)

# What may follow the slug inside a link target: a slash, query or fragment.
_AFTER_SLUG = r"(?:[/?#][^)\s\"]*)?"


def _own_site_prefix(site_url: str) -> str:
    """Regex for what may precede ``/posts/`` in a link to this site.

    Nothing (a relative link), or this site's own origin with or without
    ``www.``. Another site's ``/posts/<slug>`` is not ours to judge.
    """
    host = (urlsplit(site_url or "").hostname or "").removeprefix("www.")
    if not host:
        return ""
    return r"(?:https?://(?:www\.)?" + re.escape(host) + r")?"


def _linked_slugs(content: str, prefix: str = "") -> set[str]:
    """Slugs this content LINKS to (markdown or anchor), not merely mentions."""
    return set(re.findall(r"(?:\]\(|href=\")" + prefix + r"/posts/([a-z0-9-]+)", content))


def _strip_slug_references(content: str, slug: str, prefix: str = "") -> str:
    """Remove every link form pointing at ``/posts/<slug>`` on this site.

    List items go first: a bullet that is nothing but the link is a "related
    posts" entry and drops out whole, so it must be matched while the link is
    still there. Everywhere else the link text stays.
    """
    target = prefix + r"/posts/" + re.escape(slug) + r"(?![a-z0-9-])" + _AFTER_SLUG
    md_link = r"\[([^\]]+)\]\(" + target + r"(?:\s+\"[^\"]*\")?\)"
    # <li> whose link points there. The tempered dot keeps the match inside
    # ONE item: a plain ``.*?`` starts at an earlier <li> and eats live entries.
    content = re.sub(
        r"<li[^>]*>(?:(?!</li>).)*?href=\"" + target + r"\"[^>]*>[^<]*</a>\s*</li>",
        "",
        content,
        flags=re.DOTALL,
    )
    # Markdown bullet that is only the link.
    content = re.sub(r"^[ \t]*[-*+][ \t]+" + md_link + r"[ \t]*(?:\n|\Z)", "", content, flags=re.MULTILINE)
    # Markdown link: "[anchor text](/posts/slug)" → "anchor text"
    content = re.sub(md_link, r"\1", content)
    # HTML anchor: <a href="/posts/slug">label</a> → label
    return re.sub(r"<a[^>]*href=\"" + target + r"\"[^>]*>([^<]*)</a>", r"\1", content)


class FixBrokenInternalLinksJob:
    name = "fix_broken_internal_links"
    description = "Strip internal links pointing at unpublished/deleted posts"
    schedule = "every 24 hours"
    idempotent = True  # Re-running is a no-op once stale links are gone

    async def run(self, pool: Any, config: dict[str, Any]) -> JobResult:
        file_issue = bool(config.get("file_gitea_issue", True))

        try:
            async with pool.acquire() as conn:
                pub_rows = await conn.fetch(
                    "SELECT slug FROM posts WHERE status = 'published'"
                )
                published_slugs = {r["slug"] for r in pub_rows if r["slug"]}

                candidates = await conn.fetch(
                    "SELECT id, slug, title, content FROM posts "
                    "WHERE status = 'published' AND content LIKE '%/posts/%'"
                )
        except Exception as e:
            logger.exception("FixBrokenInternalLinksJob: fetch failed: %s", describe_exception(e))
            return JobResult(ok=False, detail=f"fetch failed: {describe_exception(e)}", changes_made=0)

        if not candidates:
            return JobResult(
                ok=True,
                detail="no posts contain /posts/ links",
                changes_made=0,
            )

        site_config = config.get("_site_config")
        prefix = _own_site_prefix(site_config.get("site_url", "") if site_config is not None else "")
        rewritten: list[str] = []
        unresolved: list[str] = []
        for row in candidates:
            content = row["content"] or ""
            new_content = content
            stale = _linked_slugs(content, prefix) - published_slugs
            if not stale:
                continue
            for slug in stale:
                new_content = _strip_slug_references(new_content, slug, prefix)
            unresolved.extend(
                f"/posts/{row['slug']} → /posts/{slug}"
                for slug in sorted(_linked_slugs(new_content, prefix) & stale)
            )
            if new_content != content:
                try:
                    async with pool.acquire() as conn:
                        await conn.execute(
                            "UPDATE posts SET content = $1, updated_at = NOW() "
                            "WHERE id = $2",
                            new_content, row["id"],
                        )
                    rewritten.append(row["slug"])
                except Exception as e:
                    logger.warning(
                        "FixBrokenInternalLinksJob: update failed for %s: %s",
                        row.get("id"), describe_exception(e),
                    )

        fixed = len(rewritten)
        exported = await reexport_posts(pool, rewritten, site_config=site_config)

        if unresolved and file_issue:
            emit_finding(
                source="fix_broken_internal_links",
                kind="broken_link",
                severity="warn",
                title=f"links: {len(unresolved)} dead internal link(s) the fixer could not remove",
                body="\n".join(f"- {u}" for u in unresolved[:20]),
                dedup_key="broken_internal_links_unresolved",
                extra={"unresolved": len(unresolved)},
            )

        if fixed and file_issue:
            emit_finding(
                source="fix_broken_internal_links",
                kind="broken_internal_link_autofixed",
                title=f"links: removed broken internal links from {fixed} posts",
                body=(
                    "Auto-cleaned links to unpublished/deleted posts. "
                    "Anchor text preserved; sidebar list items removed wholesale."
                ),
                dedup_key="broken_internal_links_autofix",
                extra={"posts_fixed": fixed, "slugs": rewritten[:20]},
            )

        detail = (
            f"scanned {len(candidates)} post(s), rewrote {fixed} "
            f"({exported} re-exported), {len(unresolved)} dead link(s) left"
        )
        logger.info("FixBrokenInternalLinksJob: %s", detail)
        return JobResult(
            ok=True,
            detail=detail,
            changes_made=fixed,
            metrics={
                "posts_scanned": len(candidates),
                "posts_rewritten": fixed,
                "posts_exported": exported,
                "links_unresolved": len(unresolved),
            },
        )
