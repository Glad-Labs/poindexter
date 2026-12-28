"""Build RAG (retrieval-augmented generation) context for a new draft.

Lifted from content_router_service.py during Phase E2. Searches the
pgvector embedding store for already-published posts similar to the
given topic, then formats them as a reference block the writer can
consult for internal linking + angle diversity.

Migrated 2026-04-11 from direct ``database_service.embeddings.search_similar``
calls to ``poindexter.memory.MemoryClient.find_similar_posts`` per Gitea #192
slice 3. The MemoryClient helper hardcodes ``source_table='posts'`` so the
singular/plural silent-zero-result bug can never recur here.
"""

from __future__ import annotations

import logging
from typing import Any

from poindexter.utils.exception_format import describe_exception

logger = logging.getLogger(__name__)


async def build_rag_context(
    database_service: Any | None,
    topic: str,
    current_post_id: str | None = None,
) -> str | None:
    """Search pgvector for similar published posts. Returns None if unavailable.

    poindexter#470: every candidate is re-checked against
    ``posts.status = 'published'`` during slug resolution. The pgvector
    embeddings table happily indexes drafts / rejected / archived posts,
    so a similarity hit alone is not proof the target post is live —
    without this filter, draft links could point at slugs that 404 on
    gladlabs.io once the draft itself ships.
    """
    if not topic or not topic.strip():
        return None

    try:
        from poindexter.memory import MemoryClient

        async with MemoryClient() as mem:
            # Fetch more than the 5 we keep: hits on posts that are not
            # published are dropped below.
            similar_posts = await mem.find_similar_posts(
                topic, limit=15, min_similarity=0.3,
            )

        if not similar_posts:
            return None

        pool = getattr(database_service, "pool", None) if database_service else None

        # Resolve slug + excerpt for every hit up front.
        #
        # poindexter#470: filter by ``status = 'published'`` here so a
        # rejected / awaiting_approval / archived target never reaches the
        # writer prompt. Self-link suppression via ``current_post_id`` is
        # the natural sibling — a post should not link to itself. If a hit
        # doesn't survive the filter the row simply isn't returned and the
        # candidate is dropped (we log the count below — no silent default).
        resolved: list[dict[str, Any]] = []
        dropped_non_published = 0
        dropped_self = 0
        dropped_db_error = 0
        normalized_current_post_id = (
            current_post_id.removeprefix("post/") if current_post_id else None
        )
        for hit in similar_posts:
            post_id = hit.source_id
            similarity = hit.similarity
            # display_similarity is set only on the rerank path (a 0-1 sigmoid
            # of the cross-encoder logit); None on the cosine path. getattr keeps
            # us robust to any hit-shaped object that predates the field.
            display_similarity = getattr(hit, "display_similarity", None)
            title = (hit.metadata or {}).get("title", "Untitled")
            lookup_id = post_id.removeprefix("post/")

            # Self-link suppression — short-circuit before the DB hit.
            if (
                normalized_current_post_id
                and lookup_id == normalized_current_post_id
            ):
                dropped_self += 1
                continue

            slug = ""
            excerpt = ""
            if pool:
                try:
                    row = await pool.fetchrow(
                        """
                        SELECT slug, excerpt
                        FROM posts
                        WHERE id::text = $1
                          AND status = 'published'
                        LIMIT 1
                        """,
                        lookup_id,
                    )
                    if row:
                        slug = row.get("slug") or ""
                        excerpt = row.get("excerpt") or ""
                    else:
                        # Either the post doesn't exist or it isn't
                        # published. Either way, it's not a valid link
                        # target.
                        dropped_non_published += 1
                        continue
                except Exception:
                    # DB error fetching the row — be defensive and skip
                    # this candidate rather than emitting an unverified
                    # link to the writer.
                    dropped_db_error += 1
                    continue
            resolved.append({
                "post_id": post_id,
                "similarity": similarity,
                "display_similarity": display_similarity,
                "title": title,
                "slug": slug,
                "excerpt": excerpt,
            })

        if dropped_non_published or dropped_self:
            # No silent defaults — surface the filter activity so we can
            # spot regressions in the embeddings table (e.g. drafts being
            # auto-embedded) and tune accordingly.
            logger.info(
                "[RAG_CONTEXT] dropped %d non-published / %d self-link "
                "candidate(s) from %d hits",
                dropped_non_published,
                dropped_self,
                len(similar_posts),
            )

        if dropped_db_error:
            # Distinct from the routine-filtering log above: this is a real
            # infra failure, not intentional filtering, so it gets its own
            # non-paging finding rather than being buried in the info log.
            # One finding per call (never per-candidate).
            from poindexter.utils.findings import emit_finding

            emit_finding(
                source="research_context",
                kind="rag_context_slug_lookup_failed",
                title=(
                    f"Slug/excerpt lookup failed for {dropped_db_error} "
                    "RAG candidate(s)"
                ),
                body=(
                    f"build_rag_context: {dropped_db_error} of "
                    f"{len(similar_posts)} similarity hit(s) were dropped "
                    "because the posts-table slug/excerpt lookup raised. "
                    "Those candidates never reach the writer prompt "
                    "this run."
                ),
                dedup_key="rag_context_slug_lookup_failed",
            )

        # Keep the 5 closest that are published.
        resolved = resolved[:5]
        if not resolved:
            return None

        from poindexter.services.research_service import RELATED_POSTS_HEADER

        lines: list[str] = [RELATED_POSTS_HEADER]
        for i, r in enumerate(resolved, 1):
            excerpt_short = (
                (r["excerpt"][:120] + "...")
                if len(r["excerpt"]) > 120
                else r["excerpt"]
            )
            url = f"/posts/{r['slug']}" if r["slug"] else f"(post id: {r['post_id']})"
            # Prefer the display-normalized 0-1 score (rerank path); fall back to
            # the raw similarity (cosine path, already 0-1). Prevents a raw
            # cross-encoder logit like -7.86 surfacing as a negative "similarity".
            sim_display = (
                r["display_similarity"]
                if r.get("display_similarity") is not None
                else r["similarity"]
            )
            lines.append(
                f"{i}. [{r['title']}] -- {excerpt_short} ({url}) "
                f"[similarity: {sim_display:.2f}]"
            )

        return "\n".join(lines)

    except Exception as e:
        logger.debug("RAG context build failed (non-fatal): %s", e)
        # Outer catch-all — distinct from the inner dropped_db_error/
        # coherence-filter findings above, this covers anything else in
        # the function (e.g. MemoryClient construction itself failing).
        from poindexter.utils.findings import emit_finding

        emit_finding(
            source="research_context",
            kind="rag_context_build_failed",
            title=f"RAG context build failed for topic {topic[:50]!r}",
            body=(
                f"build_rag_context: {describe_exception(e)}. The writer got zero related-"
                "posts context for this topic — no internal-linking "
                "candidates at all this run."
            ),
            dedup_key="rag_context_build_failed",
        )
        return None
