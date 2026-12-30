"""Unit tests for title_utils (issue GH-85).

Covers:
* emoji strip over the common Unicode blocks
* word-boundary truncation — never mid-word, ≤ max_len
* derive_seo_title combining both rules with the 60-char cap
"""


from poindexter.utils.title_utils import (
    DEFAULT_SEO_TITLE_MAX_LEN,
    derive_seo_title,
    strip_emoji,
    truncate_at_word_boundary,
)

# ---------------------------------------------------------------------------
# strip_emoji
# ---------------------------------------------------------------------------


class TestStripEmoji:
    def test_removes_magnifying_glass(self):
        # The exact bug from issue GH-85 — task f4965103
        assert (
            strip_emoji("Forem Architecture: Powering DEV & Beyond 🔍")
            == "Forem Architecture: Powering DEV & Beyond"
        )

    def test_removes_rocket(self):
        assert strip_emoji("🚀 Ship it fast") == "Ship it fast"

    def test_removes_multiple_emoji(self):
        assert strip_emoji("AI 🤖 + Code 💻 = ❤️") == "AI + Code ="

    def test_removes_composite_emoji(self):
        # ZWJ sequences (person + laptop, family, etc.)
        assert strip_emoji("Developer 👨‍💻 life") == "Developer life"

    def test_removes_flag(self):
        assert strip_emoji("US 🇺🇸 tech policy") == "US tech policy"

    def test_preserves_ampersand_and_punctuation(self):
        # GH-85 explicitly wants '&', ':', '-' preserved
        assert strip_emoji("AI & ML: A Deep-Dive") == "AI & ML: A Deep-Dive"

    def test_returns_empty_on_empty(self):
        assert strip_emoji("") == ""

    def test_returns_text_without_emoji_unchanged(self):
        assert (
            strip_emoji("Python asyncio event loop internals for developers")
            == "Python asyncio event loop internals for developers"
        )

    def test_none_passes_through(self):
        assert strip_emoji(None) is None  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# truncate_at_word_boundary
# ---------------------------------------------------------------------------


class TestTruncateAtWordBoundary:
    def test_short_text_unchanged(self):
        assert truncate_at_word_boundary("Short title", 100) == "Short title"

    def test_exact_length_unchanged(self):
        text = "x" * 60
        assert truncate_at_word_boundary(text, 60) == text

    def test_truncation_never_mid_word(self):
        # The exact bug pattern — "About Custom AI Models" cut to "About C"
        long = "Everything You Need To Know About Custom AI Models Today"
        out = truncate_at_word_boundary(long, 40)
        assert len(out) <= 40
        # Every word in ``out`` must be a complete prefix-word from ``long``
        words_out = out.split()
        words_in = long.split()
        for i, w in enumerate(words_out):
            assert w == words_in[i], f"word {i} mid-cut: {w!r}"

    def test_truncation_strips_trailing_comma(self):
        # Window = first 15 chars = "One, two, three"; last space at idx 9
        # → "One, two," then trim trailing ',' → "One, two"
        assert truncate_at_word_boundary("One, two, three, four, five", 15) == "One, two"

    def test_truncation_strips_trailing_colon(self):
        # Window = first 10 chars = "Title: A S"; last space at idx 8
        # → "Title: A" (valid word boundary)
        assert truncate_at_word_boundary("Title: A Subtitle Extension", 10) == "Title: A"

    def test_truncation_strips_trailing_em_dash(self):
        # Window = 15 chars "One two — three"; last space before '—' at idx 7
        # → "One two —" then trim trailing '—' → "One two"
        assert truncate_at_word_boundary("One two — three four five", 15) == "One two"

    def test_zero_max_len(self):
        assert truncate_at_word_boundary("Anything", 0) == ""

    def test_none_passes_through(self):
        assert truncate_at_word_boundary(None, 10) is None  # type: ignore[arg-type]

    def test_single_huge_word_falls_back_to_slice(self):
        # Edge case: no whitespace at all — bounded slice is the safest fallback.
        out = truncate_at_word_boundary("supercalifragilisticexpialidocious", 10)
        assert len(out) <= 10

    def test_never_exceeds_max_len_fuzz(self):
        # Real-world SEO title cap — try a bunch of lengths/texts.
        samples = [
            "Everything You Need To Know About Custom AI Models Today",
            "Python asyncio event loop internals for developers explained",
            "The Synthetic Music Surge: What Deezer's 44% AI Upload Rate Means for the Industry",
            "AI Security: Kubernetes Pod Standards for Workloads Running in Production",
        ]
        for sample in samples:
            for cap in (30, 45, 60, 70):
                out = truncate_at_word_boundary(sample, cap)
                assert len(out) <= cap, f"{sample!r} @ {cap} → {out!r} ({len(out)})"
                if out and " " in sample:
                    # The returned text (possibly with trailing punctuation
                    # trimmed back) must be a *prefix* of ``sample`` ending
                    # on a word boundary — i.e. ``sample`` must either equal
                    # ``out`` exactly or continue with whitespace or the
                    # trimmed trailing punctuation.
                    if sample == out:
                        continue
                    # Allow ``out`` plus any trimmed trailing punctuation from
                    # the trim set to be a prefix of ``sample``, followed by
                    # whitespace (word boundary).
                    matched = False
                    for trim_suffix in ("", ",", ";", ":", "-", "—", "–"):
                        candidate = out + trim_suffix
                        if sample.startswith(candidate + " ") or sample == candidate:
                            matched = True
                            break
                    assert matched, (
                        f"truncation not at word boundary: {out!r} from {sample!r}"
                    )


# ---------------------------------------------------------------------------
# derive_seo_title
# ---------------------------------------------------------------------------


class TestDeriveSeoTitle:
    def test_strips_emoji_and_caps_at_60(self):
        # Canonical with emoji that's also over 60 chars
        canonical = (
            "The Synthetic Music Surge: What Deezer's 44% AI Upload Rate Means 🎵"
        )
        out = derive_seo_title(canonical)
        assert "🎵" not in out
        assert len(out) <= DEFAULT_SEO_TITLE_MAX_LEN

    def test_no_mid_word_truncation(self):
        canonical = "Everything You Need To Know About Custom AI Models"
        out = derive_seo_title(canonical, max_len=30)
        # Must not end with a half-word like "About C"
        assert not out.endswith("C")
        assert " C" not in out + " "  # sanity — ensure no lone 'C'
        # Every word fully present in canonical
        for w in out.split():
            assert w in canonical

    def test_short_title_passes_through(self):
        assert derive_seo_title("Short & Punchy") == "Short & Punchy"

    def test_empty_string_returns_empty(self):
        assert derive_seo_title("") == ""
