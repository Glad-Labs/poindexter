"""Text a reader sees as text: list intros, search fields, feed descriptions."""

from __future__ import annotations

import re

#: Shorter than this, an excerpt says nothing about the episode ("---").
_MIN_DESCRIPTION_CHARS = 40

# An HTML tag, or one cut off by the length limit that made the excerpt.
_TAG_RE = re.compile(r"<[a-zA-Z/!][^>]*(?:>|$)")
# A markdown link, or one cut off inside its address the same way.
_MD_LINK_RE = re.compile(r"!?\[([^\]]*)\]\([^)]*(?:\)|$)")
# A bullet at a line start, or one flattened mid-line ("home. - **Gap:** Why").
# A plain " - " is punctuation and stays.
_BULLET_RE = re.compile(r"(?m)^[ \t]*[-*] |(?<= )[-*] (?=\*\*)")


def plain_text(value: str | None) -> str | None:
    """A one-line field as the reader should see it: no markup.

    Excerpts and search fields are shown as text, so markup in them is printed.
    Eleven published posts had some on 2026-12-24, one of them a truncated
    ``<img src="https://…`` in the intro paragraph.
    """
    if not value:
        return value
    text = _TAG_RE.sub(" ", value)
    text = _MD_LINK_RE.sub(r"\1", text)
    text = _BULLET_RE.sub("", text)
    text = text.replace("**", "").replace("`", "").replace("\\$", "$")
    return " ".join(text.split())


def feed_description(title: str, excerpt: str | None, seo_description: str | None) -> str:
    """What a podcast or video app shows under an episode.

    The excerpt, unless it is empty, a leftover ("---") or the title said
    again; then the search description. Twelve of the 100 podcast episodes
    listed one of those, or raw markup, on 2026-12-24.
    """
    def words(text: str) -> str:
        return " ".join(re.findall(r"[^\W_]+", text.lower()))

    own = plain_text(excerpt) or ""
    search = plain_text(seo_description) or ""
    repeats_title = bool(words(title)) and words(own).startswith(words(title))
    if len(own) >= _MIN_DESCRIPTION_CHARS and not repeats_title:
        return own
    return search or own
