"""Text utilities for LLM-generated content.

Two pure functions the content pipeline relies on at multiple stages:

- :func:`normalize_text` — replace Unicode smart quotes / dashes / special
  whitespace with ASCII equivalents. Ollama (and other LLMs) produce these
  characters frequently and they trip up downstream rendering / search.

- :func:`scrub_fabricated_links` — strip markdown / bare URLs that are in
  neither the writer's research nor the trusted-host list, and drop internal ``/posts/<slug>``
  links whose slug doesn't exist in the real-slug cache. Local LLMs
  hallucinate URLs; this is the cheap defensive layer before URL
  validation catches the stragglers.

Lifted from ``services/content_router_service.py`` during Phase E2 —
these are referenced by multiple stage plugins, so the ``content_router_service``
re-exports the legacy names (``_normalize_text`` / ``_scrub_fabricated_links``)
until the stages switch to the canonical import path.
"""

from __future__ import annotations

import html
import logging
import re
from typing import Any
from urllib.parse import urlparse

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# normalize_text
# ---------------------------------------------------------------------------


_SMART_REPLACEMENTS: tuple[tuple[str, str], ...] = (
    ("\u2019", "'"),    # right single quote
    ("\u2018", "'"),    # left single quote
    ("\u201c", '"'),    # left double quote
    ("\u201d", '"'),    # right double quote
    ("\u2014", "--"),   # em dash
    ("\u2013", "-"),    # en dash
    ("\u2026", "..."),  # ellipsis
    ("\u00a0", " "),    # non-breaking space
    ("\u2011", "-"),    # non-breaking hyphen
)


def normalize_text(text: str) -> str:
    """Replace Unicode smart punctuation + special whitespace with ASCII."""
    if not text:
        return text
    out = text
    for src, dst in _SMART_REPLACEMENTS:
        out = out.replace(src, dst)
    return out


# ---------------------------------------------------------------------------
# scrub_fabricated_links
# ---------------------------------------------------------------------------


DEFAULT_TRUSTED_DOMAINS: frozenset[str] = frozenset({
    "github.com", "arxiv.org", "docs.python.org", "docs.rs",
    "developer.mozilla.org", "stackoverflow.com", "wikipedia.org",
    "en.wikipedia.org", "news.ycombinator.com", "dev.to",
    "kubernetes.io", "docker.com", "docs.docker.com",
    "vercel.com", "nextjs.org", "react.dev", "go.dev",
    "pytorch.org", "huggingface.co", "openai.com",
    "www.rust-lang.org", "blog.rust-lang.org", "crates.io",
    "pypi.org", "npmjs.com", "www.npmjs.com",
    "youtube.com", "www.youtube.com",
})


# ---------------------------------------------------------------------------
# Orphaned-anchor repair
# ---------------------------------------------------------------------------
#
# Scrubbing a fabricated markdown link by dropping only its href keeps the
# anchor text — fine when the anchor is inline prose ("A [fake source](url)
# claim." -> "A fake source claim.") but BROKEN when the writer appended a
# Title-Case citation reference ("...elsewhere too [Local LLM Hardware
# Requirements](url). The..." -> "...elsewhere too Local LLM Hardware
# Requirements. The...", a capitalized fragment that reads as broken English).
#
# Local writer models fabricate such cross-link citations on most runs, so we
# discriminate: an *appended citation* anchor gets the whole construct removed
# (sentence repairs itself); an *inline prose* anchor keeps its text as before.

# Words that, if left dangling by removing the following noun phrase, would
# read worse than the orphan ("...as explained in." / "...details for.").
# When one of these immediately precedes the link we keep the anchor text
# (the safe, non-regressing direction) instead of dropping the whole phrase.
_DANGLING_CONNECTORS: frozenset[str] = frozenset({
    # articles / determiners
    "a", "an", "the", "this", "that", "these", "those",
    "my", "our", "your", "its", "their",
    # prepositions
    "in", "on", "at", "to", "of", "for", "with", "from", "by", "via",
    "as", "into", "about", "over", "under", "through", "per",
    # cue verbs/words that take the title as their object
    "see", "read", "check", "visit", "like", "including",
    "called", "titled", "named",
    # conjunctions
    "and", "or", "but", "nor",
})

# Punctuation that marks the end of a clause/sentence. An appended citation is
# only dropped when it butts against one of these (or end-of-line/text) — i.e.
# it was tacked on at a clause boundary rather than woven into the prose.
_CLAUSE_END_PUNCT: frozenset[str] = frozenset({".", ",", ";", ":", "!", "?", ")"})

_PREV_TOKEN_RE = re.compile(r"(\S+)\s*$")


def _is_appended_citation_anchor(anchor: str) -> bool:
    """True if the anchor reads as an appended title/citation reference rather
    than inline prose — a Title-Case phrase (>=2 tokens, >=2 capitalized) or a
    truncated title ending in an ellipsis. Inline prose ("fake source") and
    single words ("docs", "GitHub") are not citations."""
    text = anchor.strip()
    if not text:
        return False
    if text.endswith(("...", "…")):
        return True
    tokens = text.split()
    if len(tokens) < 2:
        return False
    capitalized = sum(1 for t in tokens if t[:1].isupper())
    return capitalized >= 2


def _should_drop_scrubbed_link(
    anchor: str, preceding_text: str, following_char: str,
) -> bool:
    """Decide whether a scrubbed fabricated link should be removed whole
    (returns True) or collapsed to its anchor text (returns False).

    Drop the whole construct only when the anchor is an appended citation
    AND it sits at a clause boundary AND the preceding word is not a connector
    that would dangle. Otherwise keep the anchor text — the conservative
    direction that never makes prose worse than the legacy behavior."""
    if not _is_appended_citation_anchor(anchor):
        return False
    if following_char != "" and following_char != "\n" and following_char not in _CLAUSE_END_PUNCT:
        return False
    m = _PREV_TOKEN_RE.search(preceding_text)
    prev_tok = m.group(1).lower().rstrip(".,;:!?") if m else ""
    return prev_tok not in _DANGLING_CONNECTORS


_SOURCE_URL_RE = re.compile(r"https?://[^\s)\]\"'<>]+")


def _url_key(url: str) -> str:
    """A URL as compared between a draft and its research: scheme, ``www.``,
    fragment and trailing punctuation don't make it a different page."""
    key = html.unescape(url).split("#", 1)[0].rstrip("/.,;:!?")
    key = re.sub(r"^https?://(?:www\.)?", "", key, flags=re.IGNORECASE)
    host, slash, path = key.partition("/")
    return f"{host.lower()}{slash}{path}"


_FENCED_CODE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,}).*?^[ \t]*\1[^\n]*$", re.MULTILINE | re.DOTALL)
_INLINE_CODE_RE = re.compile(r"(?<!`)`[^`\n]+`(?!`)")


def _spans(pattern: re.Pattern[str], text: str) -> list[tuple[int, int]]:
    return [m.span() for m in pattern.finditer(text)]


def _inside(pos: int, spans: list[tuple[int, int]]) -> bool:
    return any(start <= pos < end for start, end in spans)


def scrub_fabricated_links(
    content: str,
    known_slugs: set[str] | None = None,
    site_config: Any = None,
    source_text: str | None = None,
) -> str:
    """Remove fabricated/hallucinated URLs from LLM-generated content.

    ``source_text`` is the research the writer was given. A URL that is in it is
    a citation, whatever its domain, and stays. Until 2026-12-28 only the domain
    list decided, and it names about 26 sites: over the 257 articles since July
    that cited anything, 1,193 of 1,227 outside links came from the research and
    984 of those were removed here, 42 of them with their words ("An 8B model in
    16-bit needs. Not 4."). A later step put back the ones whose sentence named
    the source.

    Keeps the link text for markdown links, drops the href. Removes bare
    URLs whose host isn't trusted. Internal ``/posts/<slug>`` links get
    an additional check against ``known_slugs``: if the slug isn't one
    the content generator actually saw, treat it as fabricated.

    When ``known_slugs`` is None (or empty), all internal links pass —
    the URL-validation stage later in the pipeline catches stragglers.
    Callers that DO have a real-slug set (e.g. the generate_content
    stage pulls it from ``content_generator._internal_links_cache``)
    should pass it explicitly.

    A URL inside code is part of a command, not a citation, and stays:
    ``curl http://localhost:11434/api/generate -d`` used to publish as
    ``curl  -d``.

    ``site_config`` is the DI seam (#330). When None, falls back to a
    fresh env-fallback SiteConfig, which does not know the site's own domain,
    so every absolute link to our own posts reads as fabricated. Production
    callers must thread the lifespan-bound instance through; until 2026-12-29
    neither did, and one draft lost all five of its links to our posts.
    """
    if site_config is None:
        from poindexter.services.site_config import SiteConfig
        site_config = SiteConfig()

    trusted = _resolve_trusted_domains(site_config)
    own_domain = (site_config.get("site_domain", "") or "").lower()
    slug_allowlist = known_slugs or set()
    sourced = {_url_key(u) for u in _SOURCE_URL_RE.findall(source_text or "")}

    scrubbed_count = 0

    def _is_trusted(url: str) -> bool:
        if _url_key(url) in sourced:
            return True
        try:
            host = (urlparse(url).hostname or "").lower()
            return any(
                host == d or host.endswith("." + d) for d in trusted
            )
        except Exception:
            return False

    def _is_real_internal_link(url: str) -> bool:
        """True if an internal /posts/<slug> link points to a known slug."""
        try:
            parsed = urlparse(url)
        except Exception:
            return True
        host = (parsed.hostname or "").lower()
        if own_domain and own_domain not in host:
            return True  # external link — not our concern
        path = parsed.path or ""
        if not path.startswith("/posts/"):
            return True  # non-post internal link (e.g. /about)
        slug = path.split("/posts/")[-1].strip("/")
        if not slug:
            return True
        if slug_allowlist:
            return slug in slug_allowlist
        # No cache provided — accept, URL validation stage will catch stragglers.
        return True

    def _replace_md_link(m: re.Match[str]) -> str:
        nonlocal scrubbed_count
        lead_ws, text, url = m.group(1), m.group(2), m.group(3)
        if _inside(m.start(2), fences):
            return m.group(0)
        if _is_trusted(url) and _is_real_internal_link(url):
            return m.group(0)  # keep link intact (incl. leading whitespace)
        scrubbed_count += 1
        if _should_drop_scrubbed_link(
            text, m.string[: m.start()], m.string[m.end(): m.end() + 1],
        ):
            # Appended Title-Case citation — remove the whole construct
            # (leading space + anchor + href) so the sentence repairs itself
            # instead of stranding the anchor mid-prose.
            return ""
        # Inline-prose anchor — drop only the href, keep the text as before.
        return f"{lead_ws}{text}"

    fences = _spans(_FENCED_CODE_RE, content)

    # The leading ``[ \t]*`` capture lets us absorb the link's preceding space
    # when we remove an appended citation outright ("too [Title](url). X" ->
    # "too. X"), without disturbing real markdown links we keep.
    content = re.sub(
        r"([ \t]*)\[([^\]]+)\]\((https?://[^\)]+)\)",
        _replace_md_link, content,
    )

    def _replace_bare_url(m: re.Match[str]) -> str:
        nonlocal scrubbed_count
        url = m.group(0)
        if _is_trusted(url) or _inside(m.start(), code):
            return url
        scrubbed_count += 1
        return ""

    # Recomputed: the pass above moved the offsets. Inline code counts only
    # here, because a link's anchor may itself be code.
    code = _spans(_FENCED_CODE_RE, content) + _spans(_INLINE_CODE_RE, content)
    content = re.sub(
        r"(?<!\()https?://[^\s\)\]\"'>,]+",
        _replace_bare_url, content,
    )

    if scrubbed_count > 0:
        logger.info(
            "[LINK_SCRUB] Removed %d fabricated link(s) from generated content",
            scrubbed_count,
        )
    return content


def _resolve_trusted_domains(site_config: Any) -> set[str]:
    """Build the trusted-domains set from settings override + defaults + own domain."""
    override_csv = site_config.get("trusted_source_domains", "")
    if override_csv:
        trusted = {
            d.strip().lower() for d in override_csv.split(",") if d.strip()
        }
    else:
        trusted = set(DEFAULT_TRUSTED_DOMAINS)

    own_domain = (site_config.get("site_domain", "") or "").lower()
    if own_domain:
        trusted.add(own_domain)
        trusted.add(f"www.{own_domain}")
    return trusted
