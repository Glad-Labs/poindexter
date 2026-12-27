"""Operator-grade post editing — body + images — for awaiting_approval tasks.

Single owner of draft mutations (``pipeline_versions`` + ``audit_log``).
Reached from the CLI / MCP / API adapters: the API routes construct it from
``app.state`` deps and are the real seam; the CLI and MCP tools are OAuth HTTP
clients of those routes.

Scope is decided by WHAT each edit writes — there is no status guard here or on
the routes. Body edits and ``inline:N`` image edits write
``pipeline_versions.content``; the live site serves ``posts.content``, so on a
published task they succeed against the draft store and change nothing publicly
visible. ``which="featured"`` is the deliberate exception: it also rewrites the
task's ``posts`` row whenever one exists (staged, scheduled or published), and
rebuilds the static export when that row is live (see ``_sync_post_featured``).
That makes it the one edit that reaches a post after approval. Editing
published ``posts.content`` remains out of scope (poindexter#523).

A body edit also keeps the two things finalize derived from the body honest:
the excerpt is re-derived when it is still the generator's own output (a
hand-set one, see ``set_excerpt``, is left alone), and live social drafts are
named in the warnings, since their copy quotes the pre-edit body.
"""
from __future__ import annotations

import logging
import re
import uuid
from contextlib import suppress
from dataclasses import dataclass
from dataclasses import field as dc_field
from typing import Any

logger = logging.getLogger(__name__)

_LATEST_VERSION_SQL = (
    "SELECT content, version FROM pipeline_versions "
    "WHERE task_id = $1 ORDER BY version DESC LIMIT 1"
)
_UPDATE_CONTENT_SQL = (
    "UPDATE pipeline_versions SET content = $1 "
    "WHERE task_id = $2 AND version = $3"
)
_UPDATE_FEATURED_SQL = (
    "UPDATE pipeline_versions SET featured_image_url = $1 "
    "WHERE task_id = $2 AND version = $3"
)
_LATEST_TITLE_SQL = (
    "SELECT title, content, version FROM pipeline_versions "
    "WHERE task_id = $1 ORDER BY version DESC LIMIT 1"
)
_UPDATE_TITLE_SQL = (
    "UPDATE pipeline_versions SET title = $1 "
    "WHERE task_id = $2 AND version = $3"
)
_TASK_STATUS_TOPIC_SQL = (
    "SELECT status, topic FROM pipeline_tasks WHERE task_id = $1"
)
_LIVE_DRAFTS_SQL = (
    "SELECT id, content FROM social_post_drafts "
    "WHERE pipeline_task_id = $1 AND status = ANY($2::text[])"
)
_UPDATE_DRAFT_CONTENT_SQL = (
    "UPDATE social_post_drafts SET content = $1 WHERE id = $2"
)
_LIVE_DRAFT_IDS_SQL = (
    "SELECT id FROM social_post_drafts "
    "WHERE pipeline_task_id = $1 AND status = ANY($2::text[]) "
    "ORDER BY created_at"
)
#: The excerpt lives in the ``pipeline_versions.excerpt`` column (projected as
#: ``content_tasks.excerpt``; ``ModelConverter`` folds it into the
#: ``task_metadata`` that ``publish_service.choose_excerpt`` reads). ``seo_title``
#: and ``title`` ride along because the generator was seeded with
#: ``seo_title or topic`` and publish drops an excerpt equal to the title.
_EXCERPT_ROW_SQL = (
    "SELECT excerpt, seo_title, title FROM pipeline_versions "
    "WHERE task_id = $1 AND version = $2"
)
_POST_STATUS_SQL = (
    "SELECT status FROM posts WHERE metadata->>'pipeline_task_id' = $1"
)
#: The only status a retitle may touch. ``approved`` already has a posts row
#: carrying the old title + slug, so a title change there would fork the two
#: records — unapprove first (``poindexter tasks unapprove``), retitle, approve.
_RETITLE_STATUSES: frozenset[str] = frozenset({"awaiting_approval"})
#: Moves ``cover_image_url`` with ``featured_image_url``: publish writes the
#: same URL to both, and readers fall back from one to the other (the static
#: export serves ``featured_image_url or cover_image_url``), so clearing only
#: the featured column republished a removed image. RETURNING says which rows
#: changed and whether any of them is live.
#:
#: When the image actually changes, the fields that DESCRIBE the old one go
#: with it: the alt text in ``metadata`` and the render provenance in
#: ``featured_image_data`` (poindexter#1105). On the right of ``SET`` the
#: columns still read the row's old values, so the comparison is against the
#: image being replaced.
#: ``$1`` is cast at every use: it appears both as a column value and in a
#: comparison, and Postgres refuses a parameter it deduces two types for
#: ("inconsistent types deduced for parameter $1: text versus character varying").
_UPDATE_POST_FEATURED_SQL = (
    "UPDATE posts SET featured_image_url = $1::varchar, cover_image_url = $1::varchar, "
    "metadata = CASE WHEN featured_image_url IS DISTINCT FROM $1::varchar "
    "THEN COALESCE(metadata, '{}'::jsonb) - 'featured_image_alt' ELSE metadata END, "
    "featured_image_data = CASE WHEN featured_image_url IS DISTINCT FROM $1::varchar "
    "THEN '{}'::jsonb ELSE featured_image_data END, "
    "updated_at = NOW() "
    "WHERE metadata->>'pipeline_task_id' = $2 "
    "RETURNING status, slug"
)
#: Keys in a task's ``result`` / ``task_metadata`` that describe the featured
#: image rather than locate it. A swap that kept them published the old
#: image's caption as the new one's alt text, and its model, prompt and seed
#: as the new one's provenance (poindexter#1105).
_FEATURED_DESCRIPTION_KEYS: tuple[str, ...] = (
    "featured_image_alt",
    "featured_image_data",
    "featured_image_width",
    "featured_image_height",
    "featured_image_photographer",
    "featured_image_source",
)
#: posts statuses that a later promotion makes public without re-reading the
#: draft store (``scheduled_publisher``, ``publish_service._promote_or_skip_existing``).
_STAGED_POST_STATUSES: frozenset[str] = frozenset({"approved", "scheduled"})
_IMG_TAG_RE = re.compile(r'(<img\b[^>]*?\bsrc=")([^"]*)(")', re.IGNORECASE)
_IMG_TAG_FULL_RE = re.compile(r"<img\b[^>]*?/?>", re.IGNORECASE)
# Mirrors modules/content/atoms/_image_helpers.py's heading matchers. Kept as
# a local copy rather than imported — PostEditService is a plain service, not
# a pipeline atom, and the atoms/ tree is the pipeline-time layer; importing
# from it here would run the atom->service dependency direction backwards.
_HEADING_RE = re.compile(r"^#{2,4}\s+(.+)$", re.MULTILINE)
_BOLD_HEADING_RE = re.compile(r"^\*\*(.{1,80}?)\*\*\s*$", re.MULTILINE)


def _as_dict(value: Any) -> dict:
    """Coerce a JSON-string-or-dict task field into a dict (mirrors the route helper)."""
    import json

    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value.strip():
        try:
            parsed = json.loads(value)
        except ValueError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


@dataclass
class EditResult:
    """Outcome of one draft edit, returned identically across all adapters."""

    task_id: str
    field: str            # "body" | "title" | "excerpt" | "featured" | "inline:N"
    ok: bool
    detail: str
    warnings: list[str] = dc_field(default_factory=list)
    new_url: str | None = None


class PostEditService:
    """Edit a task's body and images — drafts, plus the featured image of a
    published post (see the module docstring for the scope split).

    Constructed per-request by the API route with the live ``app.state`` deps;
    unit tests pass fakes. Only ``pool`` is required for body edits; image ops
    additionally need ``image_service`` (regen) and optionally ``db_service``
    (featured-image mirror into ``pipeline_tasks.result``/``task_metadata``).

    ``platform`` is the module→kernel handle (``app.state.kernel_platform``).
    The audit-trail row for each edit is written through ``platform.audit`` —
    the capability seam — rather than importing the kernel ``AuditLogger``
    directly, which the module-purity boundary forbids
    (``scripts/ci/module_purity_lint.py``). Optional + guarded: when no handle
    is wired (unit tests omit it) the audit row drops, mirroring the
    best-effort posture the pipeline atoms take with ``state['platform']``.
    """

    def __init__(
        self,
        *,
        pool: Any,
        site_config: Any = None,
        image_service: Any = None,
        db_service: Any = None,
        platform: Any = None,
    ) -> None:
        self._pool = pool
        self._site_config = site_config
        self._image_service = image_service
        self._db_service = db_service
        self._platform = platform

    # -- body ---------------------------------------------------------------

    async def edit_body(
        self,
        task_id: str,
        *,
        new_content: str | None = None,
        find: str | None = None,
        replace: str | None = None,
    ) -> EditResult:
        """Overwrite (``new_content``) or surgically patch (``find``/``replace``)
        the latest ``pipeline_versions.content``. Validation is warn-only — the
        operator is the human approval gate, so a flagged edit still persists.
        """
        content, version = await self._latest(task_id)
        if new_content is not None:
            body = new_content
        elif find is not None:
            if find not in content:
                raise ValueError("find string not present in draft body")
            body = content.replace(find, replace or "")
        else:
            raise ValueError("edit_body requires new_content or find/replace")

        warnings = self._validate_warn_only(body)
        await self._pool.execute(_UPDATE_CONTENT_SQL, body, task_id, version)
        excerpt_refreshed, excerpt_warnings = await self._refresh_derived_excerpt(
            task_id, version, before=content, after=body,
        )
        warnings.extend(excerpt_warnings)
        warnings.extend(await self._live_social_draft_warnings(task_id))
        await self._audit(
            "post_edit_body", task_id,
            {"version": version, "before_len": len(content),
             "after_len": len(body), "excerpt_refreshed": excerpt_refreshed,
             "warnings": warnings},
        )
        detail = f"edited body (v{version}, {len(body)} chars)"
        if excerpt_refreshed:
            detail += "; excerpt re-derived from the new opening"
        return EditResult(task_id, "body", True, detail, warnings=warnings)

    async def _refresh_derived_excerpt(
        self, task_id: str, version: int, *, before: str, after: str,
    ) -> tuple[bool, list[str]]:
        """Re-derive the excerpt after a body edit, unless an operator set it.

        The pipeline lifts the excerpt from the opening prose at finalize
        (``content.compile_meta`` → ``services/excerpt_generator``) and publish
        prefers it over the SEO description, so a rewritten opening used to
        ship with the OLD opening as its excerpt (listings, RSS, social cards).

        The stored excerpt counts as derived when the same deterministic
        generator, run on the PRE-edit body, reproduces it exactly. Only then is
        it replaced, so a hand-set excerpt is never clobbered: it is left alone,
        with a warning when the edit moved the opening it was written against.
        Returns ``(refreshed, warnings)``; never raises — the body edit has
        already landed.
        """
        try:
            row = await self._pool.fetchrow(_EXCERPT_ROW_SQL, task_id, version)
            stored = ((row.get("excerpt") if row else None) or "").strip()
            if not stored:
                # Never derived (or publish already falls back to the SEO
                # description): nothing of the pipeline's to keep in step.
                return False, []
            task = await self._pool.fetchrow(_TASK_STATUS_TOPIC_SQL, task_id)
            topic = ((task.get("topic") if task else None) or "").strip()
            seo_title = ((row.get("seo_title") if row else None) or "").strip()

            from poindexter.services.excerpt_generator import generate_excerpt

            # compile_meta seeds the generator with ``seo_title or topic``; the
            # title only rejects title-echo paragraphs, so try both seeds.
            seeds = list(dict.fromkeys([seo_title or topic, topic]))
            seed = next(
                (t for t in seeds if generate_excerpt(title=t, content=before) == stored),
                None,
            )
            if seed is None:
                if generate_excerpt(title=seeds[0], content=before) != generate_excerpt(
                    title=seeds[0], content=after,
                ):
                    return False, [
                        "excerpt was set by hand, so it was left as is — check it "
                        "still matches the edited opening "
                        "(poindexter tasks set-excerpt <task_id> \"<text>\")"
                    ]
                return False, []

            fresh = generate_excerpt(title=seed, content=after)
            if fresh == stored:
                return False, []
            if self._db_service is None:
                return False, [
                    "excerpt not refreshed: no task writer wired — it still "
                    "quotes the pre-edit opening"
                ]
            # The content PATCH route's write path: the content_tasks view
            # trigger carries ``excerpt`` onto pipeline_versions.
            updated = await self._db_service.update_task(task_id, {"excerpt": fresh})
            if not updated:
                return False, [
                    "excerpt refresh failed to write — it still quotes the "
                    "pre-edit opening (poindexter tasks set-excerpt to fix)"
                ]
            logger.info("[post_edit] excerpt re-derived for %s after a body edit", task_id)
            if not fresh:
                return True, [
                    "the edited body has no prose opening to lift an excerpt "
                    "from — publish falls back to the SEO description"
                ]
            return True, []
        except Exception as e:  # noqa: BLE001 — the body edit already persisted; report, don't fail
            logger.warning("[post_edit] excerpt refresh skipped for %s: %s", task_id, e)
            return False, [f"excerpt refresh skipped ({e!s}) — check the excerpt by hand"]

    async def _live_social_draft_warnings(self, task_id: str) -> list[str]:
        """Name the task's live social drafts after a body edit.

        ``social.generate_drafts`` wrote the promo copy from the body at
        finalize, so after the body changes it can quote text that is no longer
        there (2026-10-23: a promo claimed the weights couldn't be downloaded
        after the post was corrected to say they shipped). Regenerating copy is
        the operator's call, so this only points at the drafts.
        """
        try:
            from poindexter.services.social_drafts import _LIVE_STATUSES

            rows = await self._pool.fetch(_LIVE_DRAFT_IDS_SQL, task_id, list(_LIVE_STATUSES))
        except Exception as e:  # noqa: BLE001 — advisory lookup; the edit already landed
            logger.warning("[post_edit] live social-draft lookup failed for %s: %s", task_id, e)
            return [f"could not check social drafts ({e!s}) — re-check them by hand"]
        ids = [str(r["id"]) for r in rows or []]
        if not ids:
            return []
        return [
            f"{len(ids)} live social draft(s) were written from the pre-edit body "
            f"and may quote text you changed — re-check before they post: "
            f"{', '.join(ids)} (poindexter social list --task-id {task_id}; "
            "fix with `social edit` or `social reject`)"
        ]

    # -- excerpt ------------------------------------------------------------

    async def set_excerpt(self, task_id: str, *, excerpt: str) -> EditResult:
        """Set a draft's excerpt by hand (``pipeline_versions.excerpt``).

        Written through the task update path (``db_service.update_task``, the
        same write the content PATCH route makes). A hand-set excerpt is what
        :meth:`edit_body` leaves alone: a later body edit only re-derives an
        excerpt the generator would have produced.

        Like ``edit_body`` this writes the draft store, so once the task has a
        ``posts`` row (approved or published) the post keeps the excerpt it
        was staged with — warned, not refused.
        """
        text = " ".join((excerpt or "").split())
        if not text:
            raise ValueError("excerpt must not be blank")
        if self._db_service is None:
            raise ValueError("set_excerpt needs the task writer (db_service) wired")
        _, version = await self._latest(task_id)
        row = await self._pool.fetchrow(_EXCERPT_ROW_SQL, task_id, version)
        old = ((row.get("excerpt") if row else None) or "").strip()
        if text == old:
            return EditResult(task_id, "excerpt", True, f"excerpt unchanged (v{version})")

        warnings: list[str] = []
        titles = {
            ((row.get(k) if row else None) or "").strip().casefold()
            for k in ("title", "seo_title")
        } - {""}
        if text.casefold() in titles:
            warnings.append(
                "excerpt repeats the title — publish drops an excerpt equal to "
                "the title, so the post would ship with none"
            )
        updated = await self._db_service.update_task(task_id, {"excerpt": text})
        if not updated:
            raise RuntimeError(f"excerpt write for task {task_id} returned no row")
        try:
            posts = await self._pool.fetch(_POST_STATUS_SQL, task_id)
        except Exception as e:  # noqa: BLE001 — advisory lookup; the excerpt already landed
            logger.warning("[post_edit] posts lookup failed for %s: %s", task_id, e)
            posts = []
        statuses = sorted({str(r["status"]) for r in posts or []})
        if statuses:
            warnings.append(
                f"task already has a posts row ({', '.join(statuses)}) — the post "
                "keeps the excerpt it was staged with (an approved task: "
                "`tasks unapprove`, set it, re-approve)"
            )
        await self._audit(
            "post_edit_excerpt", task_id,
            {"version": version, "old_excerpt": old, "new_excerpt": text,
             "warnings": warnings},
        )
        return EditResult(
            task_id, "excerpt", True,
            f"excerpt set (v{version}, {len(text)} chars)", warnings=warnings,
        )

    # -- title --------------------------------------------------------------

    async def retitle(self, task_id: str, *, title: str) -> EditResult:
        """Replace the canonical title of an ``awaiting_approval`` draft.

        The canonical title is ``pipeline_versions.title`` (what
        ``content.generate_title`` persisted and what ``publish_post_from_task``
        reads first — see ``resolve_canonical_title``). The publish slug derives
        from it, and the ``social.generate_drafts`` atom baked the *predicted*
        slug into every promo's URL at finalize time, so a retitle re-derives the
        slug through the same ``derive_publish_identity`` chain and rewrites the
        URL in every live (pending/scheduled/failed) social draft. Without that
        second half a retitled post ships with promos pointing at a 404.

        Drafts only, ENFORCED (unlike ``edit_body``): an ``approved`` task
        already has a ``posts`` row carrying the old title + slug, so a change
        here would fork the two records. Unapprove, retitle, re-approve.

        The searchable-entity rule (``services/title_searchability.py``) runs
        warn-only — the operator is the gate, and a deliberately unsearchable
        title is their call to make with the warning in front of them.
        """
        new_title = " ".join((title or "").split()).strip()
        if not new_title:
            raise ValueError("title must not be blank")
        task = await self._pool.fetchrow(_TASK_STATUS_TOPIC_SQL, task_id)
        status = (task or {}).get("status") if task else None
        if status not in _RETITLE_STATUSES:
            raise ValueError(
                f"retitle is drafts-only: task {task_id} is {status!r}, "
                f"expected one of {sorted(_RETITLE_STATUSES)} "
                "(an approved task must be unapproved first — its posts row "
                "already carries the old title and slug)"
            )
        row = await self._pool.fetchrow(_LATEST_TITLE_SQL, task_id)
        if not row:
            raise ValueError(f"no pipeline_versions row for task {task_id}")
        old_title = (row["title"] or "").strip()
        content = row["content"] or ""
        version = int(row["version"])
        if new_title == old_title:
            return EditResult(task_id, "title", True, f"title unchanged (v{version})")

        from poindexter.services.publish_service import derive_publish_identity

        topic = (task or {}).get("topic") or ""
        _, _, old_slug = derive_publish_identity(
            content, old_title, topic, task_id, site_config=self._site_config,
        )
        _, _, new_slug = derive_publish_identity(
            content, new_title, topic, task_id, site_config=self._site_config,
        )

        warnings: list[str] = []
        try:
            from poindexter.services.title_searchability import find_searchable_entities

            report = find_searchable_entities(new_title)
            if not report.ok:
                warnings.append(
                    "title carries no searchable entity (digit / proper noun / "
                    "article keyword): " + "; ".join(report.reasons)
                )
        except Exception as exc:  # noqa: BLE001 — advisory check must never block the edit
            logger.warning("[post_edit] searchability check skipped: %s", exc)

        await self._pool.execute(_UPDATE_TITLE_SQL, new_title, task_id, version)

        rewritten = 0
        if old_slug != new_slug:
            from poindexter.services.social_drafts import _LIVE_STATUSES

            old_path, new_path = f"/posts/{old_slug}", f"/posts/{new_slug}"
            drafts = await self._pool.fetch(_LIVE_DRAFTS_SQL, task_id, list(_LIVE_STATUSES))
            for draft in drafts or []:
                body = draft["content"] or ""
                if old_path in body:
                    await self._pool.execute(
                        _UPDATE_DRAFT_CONTENT_SQL, body.replace(old_path, new_path), draft["id"],
                    )
                    rewritten += 1

        await self._audit(
            "post_edit_title", task_id,
            {"version": version, "old_title": old_title, "new_title": new_title,
             "old_slug": old_slug, "new_slug": new_slug,
             "social_drafts_rewritten": rewritten, "warnings": warnings},
        )
        detail = f"retitled (v{version}): {new_title!r}"
        if old_slug != new_slug:
            detail += f"; slug {old_slug} -> {new_slug}; {rewritten} social draft URL(s) rewritten"
        return EditResult(task_id, "title", True, detail, warnings=warnings)

    # -- images -------------------------------------------------------------

    async def replace_image(self, task_id: str, *, which: str, url: str) -> EditResult:
        """Swap an image URL. ``which`` = ``featured`` or ``inline:N`` (1-based).

        ``featured`` updates ``pipeline_versions.featured_image_url`` (canonical)
        and best-effort mirrors it into ``pipeline_tasks.result``/``task_metadata``.
        When the task already has a ``posts`` row (staged, scheduled or
        published) it rewrites that row too, and rebuilds the static export if
        the row is live, so this path reaches the post in every state.
        ``inline:N`` rewrites the ``src`` of the N-th ``<img>`` in the body —
        draft store only, invisible to a published post.
        """
        norm = which.strip().lower()
        if norm == "featured":
            _, version = await self._latest(task_id)
            await self._pool.execute(_UPDATE_FEATURED_SQL, url, task_id, version)
            await self._sync_task_featured(task_id, url)
            warnings = await self._sync_post_featured(task_id, url)
            await self._audit("post_image_replace", task_id, {"which": "featured", "url": url})
            return EditResult(task_id, "featured", True, f"featured image → {url}", new_url=url, warnings=warnings)

        if norm.startswith("inline:"):
            try:
                n = int(norm.split(":", 1)[1])
            except ValueError as e:
                raise ValueError(f"bad inline index in {which!r}") from e
            content, version = await self._latest(task_id)
            new_content, found = self._replace_nth_img_src(content, n, url)
            if not found:
                raise ValueError(f"inline image #{n} not found in draft body")
            await self._pool.execute(_UPDATE_CONTENT_SQL, new_content, task_id, version)
            await self._audit("post_image_replace", task_id, {"which": norm, "url": url})
            return EditResult(
                task_id, f"inline:{n}", True, f"inline image #{n} → {url}", new_url=url,
            )

        raise ValueError(f"--which must be 'featured' or 'inline:N', got {which!r}")

    async def remove_image(self, task_id: str, *, which: str) -> EditResult:
        """Remove an image. ``which`` = ``featured`` or ``inline:N`` (1-based).

        ``featured`` clears ``pipeline_versions.featured_image_url`` to NULL
        (nullable column — no promote-an-inline-image magic; the draft simply
        has no featured image until an operator sets one). When the task has a
        ``posts`` row it clears ``featured_image_url`` and ``cover_image_url``
        there, rebuilding the static export if the row is live.
        ``inline:N`` strips the whole ``<img>`` tag from the body — draft store
        only, invisible to a published post. Removal doesn't renumber
        anything on disk — ``inline:N`` is always counted live off the
        current body, so the next command naturally sees one fewer image.
        """
        norm = which.strip().lower()
        if norm == "featured":
            _, version = await self._latest(task_id)
            await self._pool.execute(_UPDATE_FEATURED_SQL, None, task_id, version)
            await self._sync_task_featured(task_id, None)
            warnings = await self._sync_post_featured(task_id, None)
            await self._audit("post_image_remove", task_id, {"which": "featured"})
            return EditResult(task_id, "featured", True, "featured image removed", warnings=warnings)

        if norm.startswith("inline:"):
            try:
                n = int(norm.split(":", 1)[1])
            except ValueError as e:
                raise ValueError(f"bad inline index in {which!r}") from e
            content, version = await self._latest(task_id)
            new_content, found = self._remove_nth_img(content, n)
            if not found:
                raise ValueError(f"inline image #{n} not found in draft body")
            await self._pool.execute(_UPDATE_CONTENT_SQL, new_content, task_id, version)
            await self._audit("post_image_remove", task_id, {"which": norm})
            return EditResult(task_id, f"inline:{n}", True, f"inline image #{n} removed")

        raise ValueError(f"--which must be 'featured' or 'inline:N', got {which!r}")

    async def add_image(
        self,
        task_id: str,
        *,
        after: str | None = None,
        section: str | None = None,
        prompt: str | None = None,
    ) -> EditResult:
        """Generate a new image and insert it into a draft — the missing
        counterpart to ``replace_image``/``regen_image``, which can only
        operate on a slot that already exists (poindexter#2233).

        Exactly one of ``after`` (``inline:N`` — insert right after that
        existing inline image) or ``section`` (an H2-H4 heading, fuzzy
        substring match) positions the new image. ``prompt`` is optional:
        if omitted, it's derived from the target section's own heading text
        (operator preference: image prompts come from headings, not body
        prose) — the section the operator named directly for ``section``
        mode, or the nearest heading before the anchor image for ``after``
        mode. Raises if neither a prompt nor a derivable heading is
        available.
        """
        if bool(after) == bool(section):
            raise ValueError("add_image requires exactly one of 'after' or 'section'")
        if self._image_service is None:
            raise RuntimeError("image service not available for add-image")

        content, version = await self._latest(task_id)

        if section is not None:
            pos, resolved_heading = self._find_section_insert_point(content, section)
            if pos is None:
                raise ValueError(f"no section heading matching {section!r} found in draft body")
            anchor_detail = f"section {resolved_heading!r}"
        else:
            norm = (after or "").strip().lower()
            if not norm.startswith("inline:"):
                raise ValueError(f"--after must be 'inline:N', got {after!r}")
            try:
                n = int(norm.split(":", 1)[1])
            except ValueError as e:
                raise ValueError(f"bad inline index in {after!r}") from e
            pos = self._find_nth_img_end(content, n)
            if pos is None:
                raise ValueError(f"inline image #{n} not found in draft body")
            resolved_heading = self._find_preceding_heading(content, pos)
            anchor_detail = f"inline:{n}"

        final_prompt = prompt or resolved_heading
        if not final_prompt:
            raise ValueError(
                "no --prompt given and no section heading could be found to "
                "derive one from — pass --prompt explicitly"
            )

        url = await self._generate_and_upload(task_id, final_prompt)

        tag = (
            f'\n\n<img src="{url}" alt="{final_prompt[:200]}" '
            f'width="1024" height="1024" loading="lazy" />\n\n'
        )
        new_content = content[:pos] + tag + content[pos:]
        new_content = re.sub(r"\n{3,}", "\n\n", new_content)
        await self._pool.execute(_UPDATE_CONTENT_SQL, new_content, task_id, version)
        await self._audit(
            "post_image_add", task_id,
            {"after": after, "section": section, "prompt": final_prompt[:200], "url": url},
        )
        return EditResult(
            task_id, "inline:new", True, f"added image after {anchor_detail}",
            new_url=url,
        )

    async def regen_image(self, task_id: str, *, which: str, prompt: str) -> EditResult:
        """Generate a fresh image via the image capability and swap it into the draft.

        ``which`` = ``featured`` or ``inline:N``. Honors the configured
        no-humans/on-topic negative prompt. Requires a wired image service.
        """
        if self._image_service is None:
            raise RuntimeError("image service not available for regen")

        url = await self._generate_and_upload(task_id, prompt)

        res = await self.replace_image(task_id, which=which, url=url)
        await self._audit(
            "post_image_regen", task_id,
            {"which": res.field, "prompt": prompt[:200], "url": url},
        )
        return EditResult(
            task_id, res.field, True, f"regenerated {res.field} image",
            new_url=url, warnings=res.warnings,
        )

    async def brand_hero(
        self, task_id: str, *, tagline: str | None = None, title: str | None = None,
    ) -> EditResult:
        """Compose an on-brand hero from the brand tokens and set it as featured.

        Deterministic sibling of :meth:`regen_image`: same upload + swap + audit
        path, but the image is RENDERED from HTML rather than generated. A hero
        wants the brand mark, a mark means type, and diffusion cannot set type —
        asked for one it produced mangled letterforms over six-fingered hands.
        This costs no GPU and cannot trip the OCR text gate, because the text is
        intentional. See ``services/brand_hero.py``.
        """
        import os
        import tempfile

        from poindexter.services.brand_hero import HeroSpec, render_hero_png

        overrides: dict[str, str] = {}
        if tagline:
            overrides["tagline"] = tagline
        if title:
            overrides["title"] = title
        png = await render_hero_png(HeroSpec(**overrides))
        if not png:
            raise RuntimeError("brand hero render produced no output")

        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
            tmp.write(png)
            out_path = tmp.name
        try:
            # `brand-` prefix: this hero is composed from real type, so the
            # text in it is intended. image_text_scan.infer_image_kind_from_url
            # keys on it to exempt the hero from qa.vision's text penalty.
            url = await self._upload_image(out_path, task_id, key_prefix="brand-")
        finally:
            with suppress(OSError):
                os.remove(out_path)

        res = await self.replace_image(task_id, which="featured", url=url)
        await self._audit(
            "post_brand_hero", task_id,
            {"which": res.field, "url": url, "tagline": (tagline or "")[:200]},
        )
        return EditResult(
            task_id, res.field, True, "composed brand hero",
            new_url=url, warnings=res.warnings,
        )

    # -- helpers ------------------------------------------------------------

    async def _generate_and_upload(self, task_id: str, prompt: str) -> str:
        """Render one image and return its uploaded URL. Raises on failure.

        The single generate path for both ``regen_image`` and ``add_image``,
        which had drifted into two copies of the same temp-file dance.

        Failure carries the reason. ``ImageService`` renders under
        ``gpu.lock("image_gen")`` and reports WHY it failed via
        ``generate_image_result`` (poindexter#1005) — a CUDA OOM, a degraded
        server, a GPU busy beyond the operator wait budget. The route maps the
        RuntimeError raised here onto a 503, so whatever we put in the message
        is what the operator reads; the old fixed "produced no output" told
        them nothing and, for the OOM case, actively misdirected — the render
        never started, so there was no output to produce.

        ``task_id`` rides along on the detailed call, so the GPU lease, the
        console's live-activity row and the image-gen server's
        ``image_ocr_gate_result`` audit row all name the task being edited.

        Falls back to the bool ``generate_image`` when the injected service
        predates the detailed API (duck-typed seam — tests inject fakes).
        """
        import os
        import tempfile

        negative = ""
        if self._site_config is not None:
            from poindexter.services.media_subject_policy import (
                negative_prompt,
                resolve_media_policy,
            )

            negative = negative_prompt(
                resolve_media_policy(self._site_config, None),
                self._site_config.get("image_negative_prompt", "") or "",
            )

        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
            out_path = tmp.name
        try:
            detailed = getattr(self._image_service, "generate_image_result", None)
            if detailed is not None:
                outcome = await detailed(
                    prompt=prompt, output_path=out_path, negative_prompt=negative,
                    task_id=task_id,
                )
                ok, why = bool(outcome.ok), outcome.message
            else:
                ok = await self._image_service.generate_image(
                    prompt=prompt, output_path=out_path, negative_prompt=negative,
                )
                why = "image generation produced no output"
            if not ok:
                raise RuntimeError(why)
            if not os.path.exists(out_path):
                # Backend claimed success but wrote nothing — a real defect
                # rather than a capacity problem, so say that plainly instead
                # of reusing the generic message and hiding it among OOMs.
                raise RuntimeError(
                    "image generation reported success but wrote no file "
                    f"to {out_path}"
                )
            return await self._upload_image(out_path, task_id)
        finally:
            with suppress(OSError):
                os.remove(out_path)

    async def _latest(self, task_id: str) -> tuple[str, int]:
        """Return (content, version) for the highest-version draft row."""
        row = await self._pool.fetchrow(_LATEST_VERSION_SQL, task_id)
        if not row:
            raise ValueError(f"no pipeline_versions row for task {task_id}")
        return (row["content"] or ""), int(row["version"])

    @staticmethod
    def _replace_nth_img_src(content: str, n: int, url: str) -> tuple[str, bool]:
        """Rewrite the ``src`` of the n-th ``<img>`` (1-based). Returns (new, found)."""
        counter = {"i": 0}

        def _sub(match: re.Match[str]) -> str:
            counter["i"] += 1
            if counter["i"] == n:
                return f"{match.group(1)}{url}{match.group(3)}"
            return match.group(0)

        new = _IMG_TAG_RE.sub(_sub, content)
        return new, counter["i"] >= n

    @staticmethod
    def _remove_nth_img(content: str, n: int) -> tuple[str, bool]:
        """Strip the whole n-th ``<img>`` tag (1-based). Returns (new, found).

        Uses ``_IMG_TAG_FULL_RE`` (matches the whole tag) rather than
        ``_IMG_TAG_RE`` (matches up to ``src="..."`` only) — both match the
        same set of tags in the same order for every body this codebase
        generates (every ``<img>`` always carries ``src``), so "n-th image"
        stays consistent between replace/remove/add.
        """
        counter = {"i": 0}
        removed = {"ok": False}

        def _sub(match: re.Match[str]) -> str:
            counter["i"] += 1
            if counter["i"] == n:
                removed["ok"] = True
                return ""
            return match.group(0)

        new = _IMG_TAG_FULL_RE.sub(_sub, content)
        if removed["ok"]:
            new = re.sub(r"\n{3,}", "\n\n", new)
        return new, removed["ok"]

    @staticmethod
    def _find_nth_img_end(content: str, n: int) -> int | None:
        """Return the end offset of the n-th (1-based) ``<img>`` tag, or None."""
        matches = list(_IMG_TAG_FULL_RE.finditer(content))
        if n < 1 or n > len(matches):
            return None
        return matches[n - 1].end()

    @staticmethod
    def _find_section_insert_point(content: str, section: str) -> tuple[int | None, str | None]:
        """Fuzzy-match ``section`` against H2-H4 (or bold pseudo-heading) text;
        anchor at the next paragraph break after the match — the same
        placement convention ``_plan_and_inject_placeholders`` uses at
        generation time. Returns (offset, matched_heading_text) or (None, None).
        """
        # Compare case-insensitively but return the heading in its original
        # casing — it doubles as the auto-derived prompt text, and natural
        # casing ("Cooling Systems") reads better there than a forced-lower
        # comparison key would. Must match _find_preceding_heading's casing.
        needle = section.strip().lower()
        for m in _HEADING_RE.finditer(content):
            raw_text = re.sub(r"^#+\s*", "", m.group()).strip()
            if needle in raw_text.lower() or raw_text.lower() in needle:
                para_end = content.find("\n\n", m.end())
                return (para_end if para_end >= 0 else len(content)), raw_text
        for m in _BOLD_HEADING_RE.finditer(content):
            raw_text = m.group(1).strip()
            if needle in raw_text.lower() or raw_text.lower() in needle:
                para_end = content.find("\n\n", m.end())
                return (para_end if para_end >= 0 else len(content)), raw_text
        return None, None

    @staticmethod
    def _find_preceding_heading(content: str, pos: int) -> str | None:
        """Return the text of the nearest H2-H4 (or bold pseudo-heading) before ``pos``."""
        best_end = -1
        best_text: str | None = None
        for pattern, group in ((_HEADING_RE, 0), (_BOLD_HEADING_RE, 1)):
            for m in pattern.finditer(content, 0, pos):
                if m.end() > best_end:
                    best_end = m.end()
                    text = m.group() if group == 0 else m.group(1)
                    best_text = re.sub(r"^#+\s*", "", text).strip()
        return best_text

    async def _sync_task_featured(self, task_id: str, url: str | None) -> None:
        """Best-effort mirror of the featured URL into ``pipeline_tasks.result`` /
        ``task_metadata``, the pair ``publish_post_from_task`` reads a featured
        image from (the retired generate-image route wrote the same pair). Advisory
        only — the canonical field is ``pipeline_versions.featured_image_url``,
        already written.

        When the URL changes, the keys that describe the previous image
        (:data:`_FEATURED_DESCRIPTION_KEYS`) are dropped in the same write, so
        publish can't carry the old caption or provenance onto the new image."""
        if self._db_service is None:
            return
        import json

        try:
            task = await self._db_service.get_task(task_id)
            result = _as_dict(task.get("result"))
            meta = _as_dict(task.get("task_metadata"))
            previous = result.get("featured_image_url") or meta.get("featured_image_url")
            if previous != url:
                for key in _FEATURED_DESCRIPTION_KEYS:
                    result.pop(key, None)
                    meta.pop(key, None)
            result["featured_image_url"] = url
            meta["featured_image_url"] = url
            await self._db_service.update_task(
                task_id,
                {"result": json.dumps(result), "task_metadata": json.dumps(meta)},
            )
        except Exception as e:  # noqa: BLE001 — advisory mirror; canonical field already persisted
            # warning (not debug) so the failed mirror is operator-visible in
            # Loki — the canonical featured_image_url is already saved, so this
            # never blocks the edit, but a silent drop would hide DB trouble.
            logger.warning(
                "featured-image task mirror skipped for %s (canonical field "
                "already saved): %s", task_id, e,
            )

    async def _sync_post_featured(self, task_id: str, url: str | None) -> list[str]:
        """Carry a featured-image edit to the task's ``posts`` row, and rebuild
        the static export when that row is live.

        ``publish_post_from_task`` copies the featured image onto the posts row
        when it creates it, and nothing reads the draft store for it again:
        promotion (``scheduled_publisher``, ``_promote_or_skip_existing``) only
        flips the row's status. So once a row exists, an edit that stops at
        ``pipeline_versions`` never reaches readers. This used to return early
        unless the TASK was ``published``, so an edit made between approve
        (which stages the post at ``approved``, or ``scheduled`` with a slot)
        and publish reported success while the post went live with the image
        it was staged with (poindexter#1103). It now rewrites whatever row
        exists, whatever its status. A draft with no row yet is a no-op here:
        publish copies the draft store across when it creates one.

        The static export reads ``posts``, so only a live (``published``) row
        needs a rebuild. A staged row reaches readers when it is promoted.

        After the rebuild it revalidates each live post's page, in that order:
        the page reads the exported JSON, so revalidating first would render
        the old image again. Until 2026-12-26 it stopped at the rebuild and
        said the site "will reflect the new image", which was up to an hour
        away (the page's own ``revalidate``).

        The rebuild re-uploads every published post's JSON, so it can outlast
        an adapter's HTTP timeout — the DB writes above have already committed
        by then, making a client-side timeout a slow success rather than a
        failed edit.
        """
        warnings: list[str] = []
        try:
            rows = await self._pool.fetch(_UPDATE_POST_FEATURED_SQL, url, task_id)
        except Exception as e:  # noqa: BLE001 — the draft store already has the edit; report the miss
            logger.warning(
                "posts featured-image sync failed for %s: %s — the post keeps "
                "its previous image until the edit is re-run",
                task_id, e,
            )
            warnings.append(
                f"posts.featured_image_url update failed ({e!s})"
                " — the post keeps its previous image; re-run the edit"
            )
            return warnings
        statuses = sorted({str(row["status"]) for row in rows or []})
        if not statuses:
            return warnings  # no posts row yet: publish copies the draft store across
        logger.info(
            "posts featured image updated for task %s (post status: %s)",
            task_id, ", ".join(statuses),
        )
        if "published" not in statuses:
            staged = [s for s in statuses if s in _STAGED_POST_STATUSES]
            if staged:
                warnings.append(
                    f"staged post updated ({', '.join(staged)}) — it goes live with this image"
                )
            return warnings
        if self._site_config is None:
            warnings.append(
                "no site_config wired — run rebuild_static_export manually to update the live site"
            )
            return warnings
        try:
            from poindexter.services.static_export_service import export_full_rebuild

            result = await export_full_rebuild(self._pool, site_config=self._site_config)
            if result.get("success"):
                warnings.append(await self._revalidate_live_posts(rows))
            else:
                warnings.append(
                    "static export rebuild did not fully succeed"
                    " — verify on Grafana or run rebuild_static_export manually"
                )
        except Exception as e:  # noqa: BLE001 — export failure must not block the image swap
            logger.warning(
                "static export rebuild failed after image update for %s: %s", task_id, e,
            )
            warnings.append(
                f"static export rebuild failed ({e!s}) — run rebuild_static_export manually"
            )
        return warnings

    async def _revalidate_live_posts(self, rows: Any) -> str:
        """Refresh the page of every live row; returns the line the operator reads."""
        from poindexter.services.revalidation_service import trigger_isr_revalidate

        slugs = [str(row["slug"]) for row in rows if row["status"] == "published" and row["slug"]]
        refreshed = [
            await trigger_isr_revalidate(slug, site_config=self._site_config) for slug in slugs
        ]
        if refreshed and all(refreshed):
            return "static export rebuilt and the live page refreshed"
        return (
            "static export rebuilt, but the live page could not be refreshed"
            " — it picks up the new image within an hour"
        )

    def _validate_warn_only(self, body: str) -> list[str]:
        """Re-run the programmatic validator; never block. Returns warning strings.

        Skips silently when no SiteConfig is wired (validator requires it) or if
        the validator raises — advisory only, must never fail an operator edit.
        """
        if self._site_config is None:
            return []
        try:
            from poindexter.modules.content.api import validate_content

            result = validate_content(
                title="", content=body, site_config=self._site_config,
            )
            return [f"{i.severity}: {i.description}" for i in result.issues]
        except Exception as e:  # noqa: BLE001 — validation is advisory, never blocks an edit
            # Surface the validator crash (warning → Loki) instead of dropping
            # it: the edit still applies (warn-only gate), but the operator
            # should see that QA failed to run on this draft.
            logger.warning("post-edit validator failed (edit still applies): %s", e)
            return []

    async def _upload_image(
        self, path: str, task_id: str, *, key_prefix: str = "",
    ) -> str:
        """Upload a generated image to R2 and return its servable URL.

        Mirrors the pipeline's featured path (``source_featured_image``'s
        ``_upload_featured_to_r2``): ``R2UploadService`` converts PNG→WebP and
        returns the public URL. ``task_id`` seeds a stable-ish object key.
        """
        from poindexter.services.r2_upload_service import R2UploadService

        if self._site_config is None:
            raise RuntimeError("site_config required to upload generated image")
        svc = R2UploadService(site_config=self._site_config)
        key = f"images/featured/{key_prefix}{task_id[:8]}-{uuid.uuid4().hex[:8]}.jpg"
        url = await svc.upload_to_r2(path, key, content_type="image/jpeg")
        if not url:
            raise RuntimeError("image upload returned no URL")
        return url

    async def _audit(self, event_type: str, task_id: str, details: dict) -> None:
        """Append this edit's ``audit_log`` row through the Platform handle.

        Routed via ``platform.audit.write`` (capability seam, awaited for
        durability — an audit-of-mutation should persist before we return)
        rather than the kernel ``AuditLogger``. Dropped when no handle is wired
        (see ``__init__``); the route always supplies ``app.state.kernel_platform``."""
        if self._platform is None:
            return
        await self._platform.audit.write(
            event_type,
            source="post_edit_service",
            details={"task_id": task_id, **details},
            task_id=task_id,
            severity="info",
        )
