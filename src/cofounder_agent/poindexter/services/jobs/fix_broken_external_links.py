"""FixBrokenExternalLinksJob — strip external links that are gone.

Replaces ``IdleWorker._fix_broken_external_links``. Extracts external URLs
(markdown + HTML anchor forms) from every published post, GETs each distinct
URL, and removes the anchor (keeping link text) where the server says the page
is gone: 404 or 410, twice, a few seconds apart.

**A URL we could not reach is never removed.** The rewrite is permanent, and a
timeout or DNS failure is as likely to be our network as theirs: until
2026-12-24 any exception counted as broken, so one Wi-Fi dropout during the
nightly run would have stripped every link from the posts it sampled.
Unreachable URLs are counted (``urls_unreachable``) and named by
``CheckPublishedLinksJob``'s report instead.

Skips domains that match the site itself (internal) and known-noisy
domains like ``pexels`` / ``cloudinary`` that serve legitimate
expiring-CDN 404s.

Unlike ``CheckPublishedLinksJob``, this one *rewrites* posts — broken
URLs removed, not just reported. A Gitea issue is still filed when
cleanups happen so the operator has an audit trail.

Config (``plugin.job.fix_broken_external_links``):
- ``config.sample_size`` (default 0 = every published post). It was 5 at
  random, about six weeks per lap of 230 posts, while 12 dead links were live.
- ``config.urls_per_post`` (default 50)
- ``config.concurrency`` (default 8) — requests in flight at once
- ``config.recheck_delay_seconds`` (default 5) — wait before the second look
- ``config.skip_domains`` (default ("pexels", "cloudinary")) — URL
  substrings whose links are always skipped
- ``config.file_gitea_issue`` (default true)
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

import httpx

from poindexter.plugins.job import JobResult
from poindexter.services.static_export_service import reexport_posts
from poindexter.utils.crawler_ua import build_crawler_ua
from poindexter.utils.exception_format import describe_exception
from poindexter.utils.findings import emit_finding

logger = logging.getLogger(__name__)

_MD_URL_RE = re.compile(r"\]\((https?://[^\s\)]+)\)")
_HTML_URL_RE = re.compile(r'href="(https?://[^"]+)"')
_DEFAULT_SKIP_DOMAINS: tuple[str, ...] = ("pexels", "cloudinary")
# The only answers that mean "this page is gone".
_GONE_STATUSES = frozenset({404, 410})


def _extract_external_urls(
    content: str,
    site_domain: str,
    skip_domains: tuple[str, ...],
) -> set[str]:
    """Pull external URLs from content, minus internal + skip-domain entries.

    Pulled out of Job.run for unit-testability — the URL extraction +
    filter logic is worth pinning down in isolation.
    """
    md_urls = _MD_URL_RE.findall(content)
    html_urls = _HTML_URL_RE.findall(content)
    return {
        u.rstrip(".,;:)")
        for u in md_urls + html_urls
        if site_domain not in u and not any(s in u for s in skip_domains)
    }


def _strip_url_from_content(content: str, url: str) -> str:
    """Remove markdown + HTML anchor forms of ``url`` from content.

    Link text is preserved; only the anchor wrapper is stripped so the
    narrative stays readable.
    """
    esc = re.escape(url)
    content = re.sub(r"\[([^\]]+)\]\(" + esc + r"\)", r"\1", content)
    content = re.sub(
        r'<a[^>]*href="' + esc + r'"[^>]*>([^<]*)</a>',
        r"\1",
        content,
    )
    return content


async def _find_gone(
    client: Any, urls: list[str], *, concurrency: int, recheck_delay: float,
) -> tuple[set[str], int]:
    """``(urls confirmed gone, how many could not be reached)``."""
    gate = asyncio.Semaphore(max(1, concurrency))

    async def status(url: str) -> int | None:
        async with gate:
            try:
                return (await client.get(url, timeout=8)).status_code
            except (httpx.HTTPError, httpx.InvalidURL) as exc:
                logger.info("fix_broken_external_links: %s unreachable (%s)", url, describe_exception(exc))
                return None

    first = await asyncio.gather(*(status(u) for u in urls))
    suspects = [u for u, code in zip(urls, first, strict=True) if code in _GONE_STATUSES]
    if suspects and recheck_delay > 0:
        await asyncio.sleep(recheck_delay)
    second = await asyncio.gather(*(status(u) for u in suspects))
    gone = {u for u, code in zip(suspects, second, strict=True) if code in _GONE_STATUSES}
    return gone, sum(1 for code in first if code is None)


class FixBrokenExternalLinksJob:
    name = "fix_broken_external_links"
    description = "Strip external URLs that are gone (404 / 410) from published posts"
    schedule = "every 24 hours"
    idempotent = True  # Re-running is safe: removed links won't be re-checked

    async def run(self, pool: Any, config: dict[str, Any]) -> JobResult:
        sample_size = int(config.get("sample_size", 0))
        urls_per_post = int(config.get("urls_per_post", 50))
        concurrency = int(config.get("concurrency", 8))
        recheck_delay = float(config.get("recheck_delay_seconds", 5))
        file_issue = bool(config.get("file_gitea_issue", True))
        skip_domains_cfg = config.get("skip_domains")
        if skip_domains_cfg is None:
            skip_domains = _DEFAULT_SKIP_DOMAINS
        else:
            skip_domains = tuple(str(s) for s in skip_domains_cfg)

        try:
            async with pool.acquire() as conn:
                rows = await conn.fetch(
                    "SELECT id, slug, title, content FROM posts "
                    "WHERE status = 'published' AND content LIKE '%http%' "
                    "ORDER BY RANDOM() LIMIT $1",
                    sample_size if sample_size > 0 else None,  # LIMIT NULL = all
                )
        except Exception as e:
            logger.exception("FixBrokenExternalLinksJob: fetch failed: %s", describe_exception(e))
            return JobResult(ok=False, detail=f"fetch failed: {describe_exception(e)}", changes_made=0)

        if not rows:
            return JobResult(
                ok=True,
                detail="no published posts with http links",
                changes_made=0,
            )

        # DI seam (glad-labs-stack#330)
        sc = config.get("_site_config")
        site_domain = sc.get("site_domain", "localhost") if sc is not None else "localhost"
        # Send the shared crawler UA (folds in crawler_contact_url with the
        # OSS contact-URL leak guard) rather than the bare httpx UA, which
        # many WAFs 403 into a false "broken link". #1969.
        user_agent = build_crawler_ua(sc, product="PoindexterLinkFix")
        broken_total = 0
        rewritten: list[str] = []
        urls_by_post = {
            row["id"]: sorted(
                _extract_external_urls(row["content"] or "", site_domain, skip_domains)
            )[:urls_per_post]
            for row in rows
        }
        all_urls = sorted({u for urls in urls_by_post.values() for u in urls})

        async with httpx.AsyncClient(
            timeout=httpx.Timeout(8.0, connect=3.0),
            follow_redirects=True,
            headers={"User-Agent": user_agent},
        ) as client:
            gone, unreachable = await _find_gone(
                client, all_urls, concurrency=concurrency, recheck_delay=recheck_delay,
            )

        for row in rows:
            content = row["content"] or ""
            new_content = content
            removed = 0
            for url in urls_by_post[row["id"]]:
                if url in gone:
                    stripped = _strip_url_from_content(new_content, url)
                    removed += stripped != new_content
                    new_content = stripped
            if not removed:
                continue
            try:
                async with pool.acquire() as conn:
                    await conn.execute(
                        "UPDATE posts SET content = $1, updated_at = NOW() "
                        "WHERE id = $2",
                        new_content, row["id"],
                    )
                broken_total += removed
                rewritten.append(row["slug"])
            except Exception as e:
                logger.warning(
                    "FixBrokenExternalLinksJob: update failed for %s: %s",
                    row.get("id"), describe_exception(e),
                )

        posts_fixed = len(rewritten)
        exported = await reexport_posts(pool, rewritten, site_config=sc)

        if posts_fixed and file_issue:
            emit_finding(
                source="fix_broken_external_links",
                kind="broken_external_link_autofixed",
                title=f"links: removed {broken_total} broken external URLs from {posts_fixed} posts",
                body=(
                    "Auto-cleaned external links whose page is gone (404 / 410, "
                    "confirmed twice). Link text preserved; anchors stripped.\n"
                    + "\n".join(f"- {u}" for u in sorted(gone)[:20])
                ),
                dedup_key="broken_external_links_autofix",
                extra={"posts_fixed": posts_fixed, "broken_total": broken_total},
            )

        detail = (
            f"scanned {len(rows)} post(s), checked {len(all_urls)} URL(s), "
            f"{unreachable} unreachable (left alone), rewrote {posts_fixed} "
            f"({exported} re-exported)"
        )
        logger.info("FixBrokenExternalLinksJob: %s", detail)
        return JobResult(
            ok=True,
            detail=detail,
            changes_made=posts_fixed,
            metrics={
                "posts_scanned": len(rows),
                "urls_checked": len(all_urls),
                "urls_unreachable": unreachable,
                "posts_exported": exported,
                "urls_removed": broken_total,
                "posts_rewritten": posts_fixed,
            },
        )
