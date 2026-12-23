"""Cuts and labels that follow the voice (``format_shots``)."""

from __future__ import annotations

from poindexter.services.video_renderers import format_shots as fs

# A transcript the way whisper returns one: short cues, numbers as it heard them.
CUES = [
    (0.0, 2.0, "Intel has reportedly landed"),
    (2.0, 4.6, "up to 22 billion dollars in commitments."),
    (4.6, 7.0, "The buyers are Alibaba, ByteDance"),
    (7.0, 9.4, "and Tencent, and they want 2 million chips."),
    (9.4, 12.0, "The chip is Crescent Island:"),
    (12.0, 15.0, "350 watts and 480 gigabytes of memory."),
    (15.0, 18.0, "Follow for more, like and subscribe."),
]
LINES = [
    "Intel has reportedly landed up to $22 billion in commitments.",
    "The buyers are Alibaba, ByteDance and Tencent, and they want 2 million chips.",
    "The chip is Crescent Island: 350 watts and 480 gigabytes of memory.",
]


def test_each_shot_starts_where_its_line_is_spoken():
    windows = fs.align_to_lines(LINES, CUES, 15.0)
    assert windows == [(0.0, 4.6), (4.6, 4.8), (9.4, 5.6)]
    assert round(sum(d for _, d in windows), 3) == 15.0


def test_a_line_the_transcript_misheard_takes_its_share_of_the_words():
    lines = [LINES[0], "Zebra quokka wombat want 2 million chips now.", LINES[2]]
    windows = fs.align_to_lines(lines, CUES, 15.0)
    assert windows is not None
    assert windows[0][0] == 0.0 and windows[2][0] == 9.4
    # 10 of 30 words are said before line two.
    assert abs(windows[1][0] - 5.0) < 0.6


def test_a_repeated_opening_matches_the_later_occurrence():
    cues = [(0.0, 2.0, "The chip is fast."), (2.0, 4.0, "Nobody ordered it."), (4.0, 6.0, "The chip is late.")]
    windows = fs.align_to_lines(["The chip is fast.", "Nobody ordered it.", "The chip is late."], cues, 6.0)
    assert [w[0] for w in windows] == [0.0, 2.0, 4.0]


def test_a_shot_too_short_to_read_discards_the_alignment():
    cues = [(0.0, 0.5, "One two three."), (0.5, 1.0, "Four five six."), (1.0, 9.0, "Seven eight nine.")]
    assert fs.align_to_lines(["One two three.", "Four five six.", "Seven eight nine."], cues, 9.0) is None


def test_no_lines_no_alignment():
    assert fs.align_to_lines([], CUES, 15.0) is None
    assert fs.align_to_lines(["a b", ""], CUES, 15.0) is None
    assert fs.align_to_lines(LINES, CUES, 0.0) is None


def test_with_no_cues_the_lines_split_by_word_count():
    windows = fs.align_to_lines(["one two three four five", "six seven eight nine ten"], [], 10.0)
    assert windows == [(0.0, 5.0), (5.0, 5.0)]


def test_a_label_appears_on_its_word_and_leaves_before_the_cut():
    overlays = [
        {"kind": "label", "text": "350 W", "on": "350"},
        {"kind": "label", "text": "480 GB", "on": "480"},
    ]
    timed = fs.schedule_overlays([(overlays, 9.4, 5.6)], CUES, lead_out_s=0.15)
    assert [t.spec["text"] for t in timed] == ["350 W", "480 GB"]
    assert timed[0].start_s == 11.9  # "350" is the first word of the 12.0 cue, a beat early
    assert 12.0 < timed[1].start_s < 14.0
    assert all(t.end_s == 14.85 for t in timed)


def test_untimed_overlays_open_with_the_shot_or_spread_across_it():
    tag = {"kind": "tag", "main": "want 2M+ chips"}
    labels = [{"kind": "label", "text": "a"}, {"kind": "label", "text": "b"}]
    timed = fs.schedule_overlays([([tag], 4.6, 4.8), (labels, 9.4, 5.6)], [], lead_out_s=0.15)
    assert timed[0].start_s == 4.95
    assert 9.4 < timed[1].start_s < timed[2].start_s < 15.0


def test_the_name_of_what_is_shown_is_there_from_the_first_frame():
    name = {"kind": "label", "text": "Crescent Island", "name": True}
    labels = [{"kind": "label", "text": "a"}, {"kind": "label", "text": "b"}]
    timed = fs.schedule_overlays([([name, *labels], 9.4, 5.6)], [], lead_out_s=0.15)
    assert timed[0].start_s == 9.5
    # The name is not one of the points spaced across the shot.
    alone = fs.schedule_overlays([(labels, 9.4, 5.6)], [], lead_out_s=0.15)
    assert [t.start_s for t in timed[1:]] == [t.start_s for t in alone]


def test_a_card_stays_up_into_the_next_line():
    # card, presenter, card, photo: the two cards each run a second longer.
    windows = [(0.0, 5.4), (5.4, 5.1), (10.5, 4.7), (15.2, 7.8)]
    out = fs.linger_windows(windows, [True, False, True, False], 1.0, 2.5)
    assert out == [(0.0, 6.4), (6.4, 4.1), (10.5, 5.7), (16.2, 6.8)]
    assert round(sum(d for _, d in out), 3) == round(sum(d for _, d in windows), 3)


def test_a_card_takes_only_what_the_next_shot_can_spare():
    # The shot after keeps 2.5 s: a 3.0 s line gives up half a second, not one.
    assert fs.linger_windows([(0.0, 4.0), (4.0, 3.0)], [True, False], 1.0, 2.5) == [(0.0, 4.5), (4.5, 2.5)]
    # Nothing to spare, and a sliver is not worth leaving the line for.
    tight = [(0.0, 4.0), (4.0, 2.6)]
    assert fs.linger_windows(tight, [True, False], 1.0, 2.5) == tight


def test_a_card_does_not_linger_into_another_card_or_past_the_end():
    cards = [(0.0, 4.0), (4.0, 4.0), (8.0, 4.0)]
    # The middle card would only be moved along, not shown for longer.
    assert fs.linger_windows(cards, [True, True, True], 1.0, 2.5) == cards
    assert fs.linger_windows(cards, [False, False, True], 1.0, 2.5) == cards
    assert fs.linger_windows(cards, [True, False, False], 0.0, 2.5) == cards


def test_a_line_longer_than_the_speakers_clip_is_held_by_the_shot_before():
    # A card, a 5.2 s presenter line, a card: one clip covers 4.66 s of it.
    windows = [(0.0, 5.6), (5.6, 5.2), (10.8, 4.4)]
    out = fs.cap_windows(windows, [False, True, False], 4.66)
    # The speaker comes in 0.54 s late; the card after still lands on its line.
    assert out == [(0.0, 6.14), (6.14, 4.66), (10.8, 4.4)]
    assert round(sum(d for _, d in out), 3) == round(sum(d for _, d in windows), 3)


def test_a_speaker_who_opens_the_video_hands_the_overflow_to_the_shot_after():
    out = fs.cap_windows([(0.0, 6.0), (6.0, 4.0)], [True, False], 4.5)
    assert out == [(0.0, 4.5), (4.5, 5.5)]


def test_a_line_within_the_clip_and_a_run_of_speakers_are_left_alone():
    fits = [(0.0, 5.0), (5.0, 4.0), (9.0, 3.0)]
    assert fs.cap_windows(fits, [False, True, False], 4.66) == fits
    # Two speakers back to back: moving the overflow would only move the seam.
    run = [(0.0, 6.0), (6.0, 6.0)]
    assert fs.cap_windows(run, [True, True], 4.66) == run


def test_a_word_from_another_shot_does_not_trigger_a_label():
    timed = fs.schedule_overlays(
        [([{"kind": "label", "text": "2M", "on": "million"}], 9.4, 5.6)], CUES, lead_out_s=0.15,
    )
    # "million" is said at ~8.5 s, in the shot before; here the label is spaced instead.
    assert timed[0].start_s > 9.4


def test_an_overlay_with_no_time_left_is_dropped():
    assert fs.schedule_overlays([([{"kind": "label", "text": "x", "on": "memory"}], 9.4, 5.6)], CUES) == []


def test_windows_come_from_the_fitted_plan_not_the_shot_list():
    # Rendered positions 0..2 are shots 0, 2 and 5 (shots 1, 3, 4 produced nothing).
    windows = fs.shot_windows([(0, 4.0), (1, 5.0), (1, 2.0), (2, 3.0), (0, 1.0)], [0, 2, 5])
    assert windows == {0: (0.0, 4.0), 2: (4.0, 7.0), 5: (11.0, 3.0)}
