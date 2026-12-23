"""
Dev.to Cross-Posting Service

Automatically cross-posts published blog content to Dev.to with a canonical URL
pointing back to the site. Articles are created as drafts so they can be
reviewed before going live on Dev.to.

The Dev.to API key is stored in app_settings (key: devto_api_key). If not
configured, all operations gracefully skip.

Usage:
    from poindexter.services.devto_service import DevToCrossPostService

    svc = DevToCrossPostService(pool)
    result = await svc.cross_post(
        title="Why Local LLMs Beat Cloud APIs",
        content_markdown="## Introduction\n\nLocal LLMs are...",
        canonical_url="https://example.com/posts/why-local-llms-beat-cloud-apis",
        tags=["llm", "selfhosting", "ai"],
    )
"""

import json
import re
import uuid
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import urlparse

import httpx

from poindexter.services.distribution_ref import tag_for
from poindexter.services.logger_config import get_logger
from poindexter.utils.exception_format import describe_exception

logger = get_logger(__name__)


def _resolve_site_config(site_config: Any) -> Any:
    """Return the caller-supplied site_config, falling back to a fresh
    env-fallback SiteConfig when None.

    Production paths (publish_service / crosspost_to_devto job) pass an
    explicit instance threaded from the lifespan-bound SiteConfig in
    main.py.
    """
    if site_config is not None:
        return site_config
    from poindexter.services.site_config import SiteConfig
    return SiteConfig()


# Terminal markers we write into ``posts.metadata->>'devto_status'`` so
# the crosspost cron can dedup. ``posted`` blocks the row from re-entry
# because the URL was recorded; ``gave_up`` blocks it after a permanent
# Dev.to rejection that wasn't a canonical-URL collision (e.g. 415
# unsupported media). ``already_exists`` blocks it after Dev.to
# specifically reports the canonical URL has already been taken — i.e.
# the article IS on Dev.to (just not from this run / this account), so
# we treat it as success-at-destination instead of a rejection (#404).
DEVTO_STATUS_POSTED = "posted"
DEVTO_STATUS_GAVE_UP = "gave_up"
DEVTO_STATUS_ALREADY_EXISTS = "already_exists"

# HTTP statuses that say the *credential* was refused, not the article. They
# are true of every post until the key is replaced, so they must never be
# written onto a post: from 2026-09-29 to 2026-12-23 a dead key answered 401
# and 20 posts in a row were marked ``gave_up`` for good, one per run, while
# the job reported success.
DEVTO_AUTH_FAILURE_STATUSES = frozenset({401, 403})


class DevToAuthError(RuntimeError):
    """Dev.to refused the API key (HTTP 401 / 403).

    Raised by :meth:`DevToCrossPostService.cross_post_by_post_id` instead of
    marking the post, so the caller can stop the batch and fail loudly. The
    post's metadata is left untouched and it is tried again once the key
    works.
    """

    def __init__(self, http_status: int | None, error: str | None) -> None:
        self.http_status = http_status
        self.error = (error or "")[:500]
        super().__init__(
            f"Dev.to refused the API key (HTTP {http_status}): {self.error}"
        )


# The exact dev.to error message for a canonical-URL collision. Match
# is case-insensitive so future capitalization tweaks on Dev.to's side
# don't break dedup. Substring match (not equality) so the trailing
# "Email support@dev.to..." sentence doesn't have to match verbatim.
_DEVTO_CANONICAL_TAKEN_FRAGMENT = "canonical url has already been taken"


@dataclass
class CrossPostResult:
    """Outcome of a single Dev.to cross-post attempt.

    See ``DevToCrossPostService.cross_post`` for the status enum.
    Callers (notably ``cross_post_by_post_id`` and the
    ``CrosspostToDevtoJob``) branch on ``status`` to decide whether
    to record success metadata, mark the post as ``already_exists``
    or ``gave_up`` so the cron stops retrying, or leave the row alone
    for the next tick.
    """

    status: Literal[
        "posted", "already_exists", "gave_up", "auth_failed", "transient", "skipped",
    ]
    url: str | None = None
    article_id: str | None = None
    http_status: int | None = None
    error: str | None = None


def _devto_api_base(site_config: Any) -> str:
    """Dev.to (or self-hosted Forem) API base. Tunable so customers
    running a private Forem instance — or pointing at a future Dev.to
    API version — can swap without a code change (#198).

    site_config is the DI seam (glad-labs-stack#330) — None falls back
    to the module-level singleton so legacy callers + tests that
    construct ``DevToCrossPostService(pool)`` without an explicit
    instance keep working under the main.py lifespan shim.
    """
    return _resolve_site_config(site_config).get(
        "devto_api_base", "https://dev.to/api"
    )


def _append_origin_backlink(body: str, canonical_url: str, site_config: Any) -> str:
    """Append the tagged "originally published at" footer to a syndicated body.

    Dev.to renders its own "Originally published at …" line from the article's
    ``canonical_url``, but that URL must stay UNTAGGED — it is the
    canonicalisation signal search engines consolidate on, and a query string
    there is a different URL. So the attributable path is a second, explicit
    link in the body, which is also the more visible one: the platform's own
    line is small print above the title, this sits where a reader who finished
    the piece is looking.

    Template lives in ``devto_origin_backlink_template`` so the wording is the
    operator's. An empty template is a real choice — "no footer" — not a
    fallback; it is spelled out in ``settings_defaults`` so nobody has to guess
    whether blank means off or means default.

    Idempotent: a retried cross-post must not stack two footers, so an existing
    tagged link to the same post short-circuits.
    """
    sc = _resolve_site_config(site_config)
    template = str(sc.get("devto_origin_backlink_template", "") or "")
    if not template.strip():
        return body

    tagged = tag_for(site_config, canonical_url, surface="devto")
    if tagged in body:
        return body

    try:
        host = urlparse(canonical_url).netloc or "the original"
    except Exception:  # noqa: BLE001 — a malformed URL must not block the crosspost
        host = "the original"

    try:
        footer = template.format(url=tagged, site_host=host)
    except (KeyError, IndexError) as exc:
        # A typo'd placeholder is an operator config error, not a reason to
        # publish a broken footer or to lose the crosspost. Log it and ship the
        # body unchanged so the failure is visible in the absence of a link.
        logger.warning(
            "[DEVTO] devto_origin_backlink_template has an unknown placeholder "
            "(%s) — publishing without the origin back-link", exc,
        )
        return body

    return f"{body.rstrip()}\n\n{footer.strip()}\n"


def _site_url(site_config: Any) -> str:
    """Return the canonical site URL. Fails loud (RuntimeError) if the
    setting is missing — an empty canonical URL silently produces
    broken relative paths."""
    return _resolve_site_config(site_config).require("site_url")


class DevToCrossPostService:
    """Cross-post blog content to Dev.to as drafts with canonical URLs."""

    def __init__(self, pool, *, site_config: Any = None):
        self.pool = pool
        self._site_config = site_config
        self._api_key: str | None = None
        self._api_key_loaded = False

    async def _get_api_key(self) -> str | None:
        """Fetch + decrypt the Dev.to API key from app_settings.

        Cached per instance — one DB round-trip per DevtoService.
        ``devto_api_key`` is flagged ``is_secret=true`` after the
        2026-04-20 hardening sweep, so this goes through
        ``plugins.secrets.get_secret`` to handle the ``enc:v1:``
        ciphertext prefix.

        Raises on pool/decryption failure (no try/except — caller
        handles). Previous implementation swallowed every exception,
        which hid misconfiguration (wrong DSN, missing key) behind a
        generic "posting skipped" log entry.
        """
        if self._api_key_loaded:
            return self._api_key

        from poindexter.plugins.secrets import get_secret
        async with self.pool.acquire() as conn:
            self._api_key = await get_secret(conn, "devto_api_key")
        self._api_key_loaded = True
        return self._api_key

    @staticmethod
    def _clean_markdown(content: str, site_config: Any = None) -> str:
        """Prepare markdown for Dev.to.

        - Converts relative internal links to absolute URLs
        - Strips HTML-only elements (iframes, script tags, custom components)
        - Removes any HTML comments

        ``site_config`` is the DI seam (glad-labs-stack#330) — None
        falls back to the module singleton via ``_site_url``. Kept as
        an optional positional so existing test callers that invoke
        ``DevToCrossPostService._clean_markdown(md)`` directly still
        work without an instance.
        """
        site_url = _site_url(site_config)

        # Convert relative links like [text](/posts/slug) to absolute, tagged
        # so a reader who follows an internal link out of the syndicated copy
        # is counted against Dev.to. These are the real click path: the
        # canonical_url Dev.to renders as "Originally published at …" is a
        # single link at the top, while a long post carries several of these.
        # ``(?<!!)`` is load-bearing now that the replacement differs by kind:
        # ``![alt](/x.png)`` ALSO matches a bare ``\[…\]\(…\)`` (the ``!`` sits
        # outside the match), so without the lookbehind this branch would claim
        # every image too and the image branch below would be dead code —
        # which is exactly how it behaved before, harmlessly, when both
        # branches produced the same absolute URL.
        content = re.sub(
            r'(?<!!)\[([^\]]+)\]\((/[^)]+)\)',
            lambda m: f'[{m.group(1)}]({tag_for(site_config, site_url + m.group(2), surface="devto")})',
            content,
        )

        # Convert relative image paths to absolute. NOT tagged — an <img> src
        # is fetched by the platform, never clicked, so a tag here would only
        # manufacture phantom "devto" traffic against our own asset URLs.
        content = re.sub(
            r'!\[([^\]]*)\]\((/[^)]+)\)',
            lambda m: f'![{m.group(1)}]({site_url}{m.group(2)})',
            content,
        )

        # Strip <script> tags — match end tag with anything-but-``>`` between
        # the tag name and the closing ``>``. HTML / CodeQL py/bad-tag-filter
        # accept ``</script foo>``, ``</script\t\n bar>``, etc. as valid
        # end tags; the previous ``</script\s*>`` form let those through.
        content = re.sub(r'<script\b[^>]*>.*?</script\b[^>]*>', '', content, flags=re.DOTALL | re.IGNORECASE)

        # Strip <iframe> tags (same tolerance as <script>).
        content = re.sub(r'<iframe\b[^>]*>.*?</iframe\b[^>]*>', '', content, flags=re.DOTALL | re.IGNORECASE)

        # Strip HTML comments
        content = re.sub(r'<!--.*?-->', '', content, flags=re.DOTALL)

        # Strip custom React/Next.js components (e.g., <ViewTracker />, <AdSense />)
        content = re.sub(r'<[A-Z][a-zA-Z]*\s*[^>]*/>', '', content)

        return content.strip()

    @staticmethod
    def _normalize_tags(tags: list[str]) -> list[str]:
        """Normalize tags for Dev.to: max 4, lowercase, no spaces, alphanumeric only.

        Handles edge case where seo_keywords are stored as individual characters
        (e.g., 'g,o,o,g,l,e' instead of 'google'). Detects and reconstructs words.
        """
        # Detect character-level split: if most tags are 1 char, reconstruct words
        if len(tags) > 5 and sum(1 for t in tags if len(t.strip()) <= 1) > len(tags) * 0.5:
            # Reconstruct: join all chars, split on double-space or triple-comma patterns
            raw = "".join(t for t in tags)
            # Try splitting on spaces that were preserved as empty entries
            words = [w.strip() for w in raw.split("  ") if w.strip()]
            if len(words) <= 2:
                # Fallback: just use the raw joined string and split on common delimiters
                words = [w.strip() for w in raw.replace("   ", ",").split(",") if len(w.strip()) > 2]
            if words:
                tags = words

        cleaned = []
        for tag in tags:
            # Lowercase, strip spaces, keep only alphanumeric
            normalized = re.sub(r'[^a-z0-9]', '', tag.lower().strip())
            # Dev.to enforces max 30 chars per tag
            if len(normalized) > 30:
                normalized = normalized[:30]
            if len(normalized) >= 2 and normalized not in cleaned:  # Min 2 chars
                cleaned.append(normalized)
            if len(cleaned) >= 4:
                break
        return cleaned

    async def cross_post(
        self,
        title: str,
        content_markdown: str,
        canonical_url: str,
        tags: list[str] | None = None,
    ) -> "CrossPostResult":
        """Cross-post an article to Dev.to as a draft.

        Args:
            title: Article title
            content_markdown: Full markdown body
            canonical_url: The original post URL (set as canonical for SEO)
            tags: Up to 4 tags (will be normalized)

        Returns:
            A ``CrossPostResult`` describing the outcome. Callers
            distinguish four terminal cases:

            - ``status='posted'`` — 2xx, ``url`` populated.
            - ``status='already_exists'`` — Dev.to returned 422
              "Canonical url has already been taken" — the post IS on
              Dev.to, just not from this run. Treated as
              success-at-destination so the cron stops looping (#404).
            - ``status='gave_up'`` — Dev.to rejected the ARTICLE with
              a 4xx that retrying won't fix (e.g. 415, or a generic 422
              with a different message). Callers should mark the post
              as gave_up so the cron stops re-submitting.
            - ``status='auth_failed'`` — Dev.to refused the API KEY
              (401 / 403). Nothing about the post is wrong, so callers
              must not mark it; every other post would fail the same
              way until the key is replaced.
            - ``status='transient'`` — 5xx / network error. Safe (and
              expected) to retry on the next tick.

            On ``status='skipped'`` the API key isn't configured —
            treat as a no-op, neither success nor failure.
        """
        api_key = await self._get_api_key()
        if not api_key:
            logger.debug("[DEVTO] No API key configured — skipping cross-post")
            return CrossPostResult(status="skipped")

        cleaned_content = self._clean_markdown(content_markdown, self._site_config)
        cleaned_content = _append_origin_backlink(
            cleaned_content, canonical_url, self._site_config
        )
        normalized_tags = self._normalize_tags(tags or [])

        # Auto-publish on Dev.to if configured (default: True — one approval is enough).
        # 2026-05-12 fail-loud sweep: previously this used a bare
        # `except: pass` which silently defaulted to auto_publish=True
        # if the DB read failed. That inverts operator intent — a
        # transient DB blip during the read could push held posts live.
        # Now: log loud + emit_finding, and fail CLOSED (keep the
        # current value of auto_publish, which a future-tightening can
        # flip to False if we decide hold-by-default is safer).
        auto_publish = True
        try:
            row = await self.pool.fetchrow(
                "SELECT value FROM app_settings WHERE key = 'devto_publish_immediately'"
            )
            if row and row["value"].lower() in ("false", "0", "no"):
                auto_publish = False
        except Exception as e:
            logger.warning(
                "[DEVTO] Failed to read devto_publish_immediately setting; "
                "defaulting to auto_publish=%s: %s",
                auto_publish, e, exc_info=True,
            )
            try:
                from poindexter.utils.findings import emit_finding
                emit_finding(
                    source="devto_service.cross_post",
                    kind="devto_publish_setting_read_failed",
                    severity="warning",
                    title="devto_publish_immediately read failed — defaulting to auto-publish",
                    body=(
                        f"Could not read app_settings.devto_publish_immediately: "
                        f"{describe_exception(e)}. Falling back to auto_publish="
                        f"{auto_publish}. If you intended to hold posts for "
                        "review, the next cross-post may go live without you "
                        "seeing it. Investigate DB connectivity / pool state."
                    ),
                    dedup_key=f"devto_publish_setting_read_failed_{type(e).__name__}",
                )
            except Exception:
                # findings emission is observability — never gate the publish path.
                logger.debug("emit_finding unavailable in devto_service", exc_info=True)

        payload = {
            "article": {
                "title": title,
                "body_markdown": cleaned_content,
                "published": auto_publish,
                "canonical_url": canonical_url,
                "tags": normalized_tags,
            }
        }

        sc = _resolve_site_config(self._site_config)
        company_name = sc.get("company_name", "ContentEngine")
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                resp = await client.post(
                    f"{_devto_api_base(self._site_config)}/articles",
                    headers={
                        "api-key": api_key,
                        "Content-Type": "application/json",
                        "User-Agent": f"{company_name}/1.0",
                    },
                    json=payload,
                )

                if resp.status_code in (200, 201):
                    data = resp.json()
                    devto_url = data.get("url", "")
                    devto_id = data.get("id", "")
                    logger.info(
                        "[DEVTO] Cross-posted draft: %s (id=%s)", devto_url, devto_id
                    )
                    return CrossPostResult(
                        status="posted",
                        url=devto_url or None,
                        article_id=str(devto_id) if devto_id else None,
                    )

                # 422 with the canonical-URL-already-taken message is
                # NOT a real error — the post is already on Dev.to (just
                # not from this run, e.g. a previous run posted but the
                # response was lost, or someone else's account claimed
                # the URL). Treat as success-at-destination so the cron
                # stops looping AND we don't pollute the error counter
                # / WARNING log with noise on every 4-hour tick (#404).
                #
                # Match against the parsed JSON ``error`` field rather
                # than raw response text — case-insensitive substring
                # check so future capitalization tweaks on Dev.to's
                # side don't reopen the loop. Falls through to the
                # generic gave_up branch on JSON-parse failure or any
                # other 422 message (415, 401, generic 422, etc. still
                # error loudly).
                if resp.status_code == 422:
                    devto_error_msg = ""
                    try:
                        devto_error_msg = resp.json().get("error", "") or ""
                    except (ValueError, TypeError):
                        devto_error_msg = ""
                    if (
                        _DEVTO_CANONICAL_TAKEN_FRAGMENT
                        in devto_error_msg.lower()
                    ):
                        logger.info(
                            "[DEVTO] Canonical URL already on Dev.to — "
                            "marking already_exists (no retry, no error): %s",
                            devto_error_msg[:200],
                        )
                        return CrossPostResult(
                            status="already_exists",
                            http_status=resp.status_code,
                            error=devto_error_msg[:500],
                        )

                # 401 / 403 refuse the key, not the article. Report it
                # as its own outcome so no post is marked for it.
                if resp.status_code in DEVTO_AUTH_FAILURE_STATUSES:
                    error_text = resp.text[:500]
                    logger.warning(
                        "[DEVTO] API refused the key (HTTP %d); the post is "
                        "left unmarked: %s",
                        resp.status_code,
                        error_text,
                    )
                    return CrossPostResult(
                        status="auth_failed",
                        http_status=resp.status_code,
                        error=error_text,
                    )

                # Any other 4xx (rate-limit and the canonical-URL 422
                # handled above aside) is a permanent reject of this
                # article — 415 unsupported media, generic 422 validation
                # error, etc. Don't keep hammering Dev.to. 429 is
                # rate-limit (transient); everything else 4xx we treat as
                # terminal so the cron stops looping.
                if 400 <= resp.status_code < 500 and resp.status_code != 429:
                    error_text = resp.text[:500]
                    logger.warning(
                        "[DEVTO] API returned %d (giving up, will not retry): %s",
                        resp.status_code,
                        error_text,
                    )
                    return CrossPostResult(
                        status="gave_up",
                        http_status=resp.status_code,
                        error=error_text,
                    )

                # 5xx + 429 — transient, will retry on the next tick.
                error_text = resp.text[:500]
                logger.warning(
                    "[DEVTO] API returned %d (transient, will retry): %s",
                    resp.status_code,
                    error_text,
                )
                return CrossPostResult(
                    status="transient",
                    http_status=resp.status_code,
                    error=error_text,
                )

        except Exception as e:
            logger.warning("[DEVTO] Cross-post failed: %s", e)
            return CrossPostResult(status="transient", error=str(e))

    async def cross_post_by_post_id(self, post_id: str) -> str | None:
        """Cross-post a published post by its database ID.

        Fetches the post from DB, cross-posts to Dev.to, and updates
        the post's metadata with one of:

        - On 2xx success — ``devto_url``, ``devto_article_id``,
          ``devto_status='posted'`` so the row is permanently
          excluded from the cron's candidate set.
        - On Dev.to 422 "Canonical url has already been taken" —
          ``devto_status='already_exists'`` (success-at-destination,
          not a rejection). The post IS on Dev.to; this run just
          didn't put it there. Returns the canonical URL so callers
          count it as success (#404).
        - On a refused API key (401 / 403) — nothing is written and
          :class:`DevToAuthError` is raised: the fault is the key's,
          and marking the post would retire it for a reason that has
          nothing to do with it.
        - On a permanent Dev.to rejection (other 4xx — 415, generic
          422 with a different message) —
          ``devto_status='gave_up'`` plus ``devto_last_error`` /
          ``devto_last_http_status`` for operator visibility. This
          is what stops the every-tick retry loop seeded in #397.
        - On a transient failure (5xx, 429, network) — no metadata
          change, so the cron retries on its next tick.

        Returns:
            A truthy URL on ``posted`` (the Dev.to article URL) or
            ``already_exists`` (the local canonical URL — we don't
            get a Dev.to URL back from the 422). ``None`` for every
            other outcome (transient retry, gave_up, skipped, missing
            post). Callers that need to distinguish the cases should
            invoke ``cross_post()`` directly and inspect the
            ``CrossPostResult.status``.
        """
        try:
            row = await self.pool.fetchrow(
                "SELECT id, title, slug, content, seo_keywords, metadata "
                "FROM posts WHERE id = $1 AND status = 'published'",
                post_id if not isinstance(post_id, str) else uuid.UUID(post_id),
            )
        except Exception as e:
            logger.warning("[DEVTO] Failed to fetch post %s: %s", post_id, e)
            return None

        if not row:
            logger.debug("[DEVTO] Post %s not found or not published", post_id)
            return None

        # Build canonical URL
        canonical_url = f"{_site_url(self._site_config)}/posts/{row['slug']}"

        # Parse tags from seo_keywords
        tags = []
        if row["seo_keywords"]:
            tags = [k.strip() for k in row["seo_keywords"].split(",") if k.strip()]

        result = await self.cross_post(
            title=row["title"],
            content_markdown=row["content"],
            canonical_url=canonical_url,
            tags=tags,
        )

        if result.status == "posted" and result.url:
            metadata_patch: dict[str, str] = {
                "devto_url": result.url,
                "devto_status": DEVTO_STATUS_POSTED,
            }
            if result.article_id:
                metadata_patch["devto_article_id"] = result.article_id
            await self._merge_post_metadata(row["id"], metadata_patch)
            logger.info("[DEVTO] Stored devto_url in post metadata: %s", post_id)
            return result.url

        if result.status == "already_exists":
            # Dev.to confirms the canonical URL is already on the
            # platform — the post IS crossposted, we just didn't do it
            # this run. Persist the distinct sentinel (NOT 'posted',
            # NOT 'gave_up') so the audit trail preserves the truth
            # while still excluding this row from the cron's candidate
            # set. We don't have a Dev.to article URL to record (the
            # 422 response doesn't include one), so we skip
            # ``devto_url`` and surface the canonical URL to the
            # caller — the JOB uses the truthy return as its "count
            # as success, not error" signal. (#404)
            metadata_patch = {
                "devto_status": DEVTO_STATUS_ALREADY_EXISTS,
                "devto_last_http_status": str(result.http_status or ""),
                "devto_last_error": (result.error or "")[:500],
            }
            await self._merge_post_metadata(row["id"], metadata_patch)
            logger.info(
                "[DEVTO] Post %s already on Dev.to (canonical URL taken) — "
                "marked already_exists, will not retry.",
                post_id,
            )
            return canonical_url

        if result.status == "auth_failed":
            raise DevToAuthError(result.http_status, result.error)

        if result.status == "gave_up":
            # Permanent reject — the most common case is 422
            # "Canonical url has already been taken" when a previous
            # run posted to Dev.to but we lost the response (network
            # blip, worker crash, missing devto_url write). The post
            # exists on Dev.to; retrying every tick wastes a request
            # and litters the log with WARNING (#397).
            metadata_patch = {
                "devto_status": DEVTO_STATUS_GAVE_UP,
                "devto_last_http_status": str(result.http_status or ""),
                "devto_last_error": (result.error or "")[:500],
            }
            await self._merge_post_metadata(row["id"], metadata_patch)
            logger.warning(
                "[DEVTO] Marked post %s as gave_up (HTTP %s) — will not retry. "
                "Reason: %s",
                post_id,
                result.http_status,
                (result.error or "")[:200],
            )

        # status == "transient" — leave metadata untouched so the
        # cron picks the post up again next tick.
        return None

    async def _merge_post_metadata(self, post_uuid, patch: dict[str, str]) -> None:
        """Shallow-merge a dict into ``posts.metadata`` JSONB.

        Best-effort: a UPDATE failure here is logged and swallowed so
        a transient DB hiccup doesn't poison the in-memory state of a
        successful cross-post. The cron's dedup will recover on the
        next tick once the DB is reachable.
        """
        try:
            await self.pool.execute(
                """
                UPDATE posts
                SET metadata = COALESCE(metadata, '{}'::jsonb) || $1::jsonb,
                    updated_at = NOW()
                WHERE id = $2
                """,
                json.dumps(patch),
                post_uuid,
            )
        except Exception as e:
            logger.warning(
                "[DEVTO] Failed to merge metadata %s (non-fatal): %s", patch, e
            )
