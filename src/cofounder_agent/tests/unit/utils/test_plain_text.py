"""What podcast and video apps show under an episode."""

from __future__ import annotations

import pytest

from poindexter.utils.plain_text import feed_description, plain_text

SEO = "Learn how one card changes local inference."


@pytest.mark.unit
class TestFeedDescription:
    def test_a_real_excerpt_is_kept_without_its_markup(self):
        excerpt = "Our **workstation** pulled 365 W on average for [18 days](https://x.example)."
        assert feed_description("Idle power", excerpt, SEO) == (
            "Our workstation pulled 365 W on average for 18 days."
        )

    @pytest.mark.parametrize("excerpt", [
        None, "", "---",
        "Claude Is Not Your Architect. Stop. Artificial intelligence is exploding, and so",
        "# Claude is not your architect. Stop.",
    ])
    def test_an_unusable_excerpt_gives_way_to_the_search_description(self, excerpt):
        """All shapes seen in the live feed on 2026-12-24."""
        assert feed_description("Claude Is Not Your Architect. Stop.", excerpt, SEO) == SEO

    def test_without_a_search_description_the_excerpt_is_better_than_nothing(self):
        assert feed_description("T", "Short but real.", None) == "Short but real."
        assert feed_description("T", None, None) == ""


@pytest.mark.unit
def test_a_tag_cut_off_by_the_length_limit_is_removed():
    assert plain_text('A job queue. <img src="https://pub-1432fdefa18e47ad9') == "A job queue."
