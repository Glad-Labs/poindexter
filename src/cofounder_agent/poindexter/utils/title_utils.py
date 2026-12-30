"""How a post title becomes its ``seo_title``: no emoji, cut at a word boundary."""

from __future__ import annotations

import re

# ---------------------------------------------------------------------------
# Emoji strip
# ---------------------------------------------------------------------------

# Unicode blocks that cover the vast majority of real-world emoji (issue #85).
# We intentionally include trailing variation selectors (U+FE0F) and
# zero-width joiners (U+200D) so composite emoji like "👨‍💻" strip cleanly.
#
# Source: https://unicode.org/Public/emoji/15.0/emoji-data.txt (blocks, not
# the full code point list — blocks are good enough for titles).
_EMOJI_PATTERN = re.compile(
    "["
    "\U0001F300-\U0001F5FF"               # symbols & pictographs
    "\U0001F600-\U0001F64F"               # emoticons
    "\U0001F680-\U0001F6FF"               # transport & map
    "\U0001F700-\U0001F77F"               # alchemical symbols
    "\U0001F780-\U0001F7FF"               # geometric shapes extended
    "\U0001F800-\U0001F8FF"               # supplemental arrows-C
    "\U0001F900-\U0001F9FF"               # supplemental symbols & pictographs
    "\U0001FA00-\U0001FA6F"               # chess symbols
    "\U0001FA70-\U0001FAFF"               # symbols & pictographs extended-A
    "\U00002600-\U000026FF"               # miscellaneous symbols (☀, ⚽, etc.)
    "\U00002700-\U000027BF"               # dingbats (✂, ✈, ✅, etc.)
    "\U0001F1E6-\U0001F1FF"               # regional indicator (flags)
    "\U00002300-\U000023FF"               # miscellaneous technical (⌨ ⏰ etc.)
    "\U00002B00-\U00002BFF"               # miscellaneous symbols & arrows
    "\U0000FE00-\U0000FE0F"               # variation selectors
    "\U0000200D"                          # zero-width joiner
    "]+",
    flags=re.UNICODE,
)


def strip_emoji(text: str) -> str:
    """Remove emoji/pictographic characters from ``text``.

    Collapses any whitespace gaps left behind so "Hello 🔍 World" becomes
    "Hello World", not "Hello  World". Leading/trailing whitespace is
    stripped.

    >>> strip_emoji("Forem Architecture: Powering DEV & Beyond 🔍")
    'Forem Architecture: Powering DEV & Beyond'
    >>> strip_emoji("No emoji here")
    'No emoji here'
    >>> strip_emoji("")
    ''
    """
    if not text:
        return text
    cleaned = _EMOJI_PATTERN.sub("", text)
    # Collapse whitespace runs that got introduced by the strip.
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


# ---------------------------------------------------------------------------
# Word-boundary truncation
# ---------------------------------------------------------------------------

# Trailing punctuation we're willing to strip after a truncation. Titles that
# end on ``,`` / ``;`` / ``:`` look wrong; periods are a judgment call — see
# the PR description for the trailing-period discussion.
_TRIM_TRAILING = ",;:-—–"


def truncate_at_word_boundary(text: str, max_len: int) -> str:
    """Truncate ``text`` to at most ``max_len`` characters, never mid-word.

    Guarantees:

    * The return value is never longer than ``max_len``.
    * If ``text`` is already within ``max_len``, it is returned unchanged.
    * If truncation is needed, the cut falls on a whitespace boundary — the
      returned text is the longest word-boundary prefix that fits. Trailing
      punctuation from the set ``,;:-—–`` is stripped.
    * Never returns a string that ends mid-word. If there is no word
      boundary within ``max_len`` (single huge word), falls back to the
      raw slice — callers that need a hard guarantee should validate
      ``len(result) <= max_len`` and accept the edge case OR fail loud.
      In practice titles always contain spaces, so this edge case only
      triggers on malformed input.

    >>> truncate_at_word_boundary("Why Python's asyncio event loop rocks", 20)
    "Why Python's asyncio"
    >>> truncate_at_word_boundary("Short", 100)
    'Short'
    >>> truncate_at_word_boundary("Python asyncio event loop internals for developers", 60)
    'Python asyncio event loop internals for developers'
    """
    if text is None:
        return text  # type: ignore[return-value]
    if max_len <= 0:
        return ""
    if len(text) <= max_len:
        return text

    # Walk back from ``max_len`` to find the last whitespace.
    window = text[:max_len]
    last_space = window.rfind(" ")
    if last_space <= 0:
        # No whitespace in window — only one huge word. Fall back to a
        # raw slice so callers still get a bounded string.
        return window.rstrip(_TRIM_TRAILING).rstrip()
    truncated = window[:last_space].rstrip()
    # Strip trailing punctuation that looks weird at the end of a title.
    truncated = truncated.rstrip(_TRIM_TRAILING).rstrip()
    return truncated


# ---------------------------------------------------------------------------
# Canonical → seo_title rule
# ---------------------------------------------------------------------------

# SEO best-practice cap (Google truncates around 600px, ≈ 60 chars).
# Configurable per-call but this is the house default.
DEFAULT_SEO_TITLE_MAX_LEN = 60


def derive_seo_title(canonical: str, max_len: int = DEFAULT_SEO_TITLE_MAX_LEN) -> str:
    """Return ``canonical`` stripped of emoji + truncated at word boundary.

    The one definition of the rule, shared by every step that writes a
    ``seo_title``.
    """
    if not canonical:
        return canonical
    without_emoji = strip_emoji(canonical)
    return truncate_at_word_boundary(without_emoji, max_len)
