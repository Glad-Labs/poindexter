"""Timing for a show-format shot list: cuts and labels that follow the voice.

A director's shot list is planned before the narration exists, on an estimated
timeline, and the assembly stretches it to the real track in proportion. That
is close enough for b-roll. It is not close enough for a card that shows "$22B"
while the voice says it: a proportional fit lands the card a second early or
late, over the wrong sentence.

A format shot list carries the line each shot plays under (``Shot.line``). The
caption track is a transcript of the finished narration with a time on every
cue, so each line's first words can be found in it and the cut put where the
voice starts that line. Overlays work the same way: a label that names the
word it belongs to (``on``) appears when that word is spoken.

Everything here is pure and takes the cues as data, so it is tested without a
render. ``None`` from :func:`align_to_lines` means "keep the plan": a line that
cannot be found is estimated from its share of the words, and a result with a
shot too short to read is discarded whole.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any

Cue = tuple[float, float, str]

# A cut closer than this to the one before it is a flash, not a shot.
MIN_SHOT_S = 1.2
# An overlay on screen for less than this cannot be read.
MIN_OVERLAY_S = 0.6
# A cut moved by less than this is not worth a card that leaves its line.
_MIN_LINGER_S = 0.2
_WORD_RE = re.compile(r"[A-Za-z0-9]+(?:'[A-Za-z]+)?")
_LINE_KEY_WORDS = 3


def _norm(word: str) -> str:
    return word.lower().replace("'", "")


def words(text: str) -> list[str]:
    return [_norm(w) for w in _WORD_RE.findall(text or "")]


def word_times(cues: list[Cue]) -> list[tuple[float, str]]:
    """Every spoken word with the time it starts, spread evenly inside its cue."""
    out: list[tuple[float, str]] = []
    for start, end, text in cues:
        cue_words = words(text)
        if not cue_words:
            continue
        step = max(0.0, float(end) - float(start)) / len(cue_words)
        out.extend((float(start) + i * step, w) for i, w in enumerate(cue_words))
    return out


def _find(spoken: list[tuple[float, str]], keys: list[str], begin: int) -> int | None:
    """Index in ``spoken`` where ``keys`` is said in order, at or after ``begin``.

    Letters only on both sides: a transcript writes "22 billion" where the
    script says "$22 billion", so digits are skipped rather than matched.
    """
    alpha = [(i, w) for i, (_, w) in enumerate(spoken) if w.isalpha() and i >= begin]
    for want in (keys, keys[:2]):
        if len(want) < 2:
            continue
        for j in range(len(alpha) - len(want) + 1):
            if [w for _, w in alpha[j:j + len(want)]] == want:
                return alpha[j][0]
    return None


def line_starts(lines: list[str], cues: list[Cue], content_end_s: float) -> list[float]:
    """When each line starts in the narration. The first starts at 0."""
    spoken = word_times(cues)
    counts = [max(1, len(words(line))) for line in lines]
    total = float(sum(counts))
    starts: list[float] = []
    cursor = 0
    said = 0
    for i, line in enumerate(lines):
        if i == 0:
            starts.append(0.0)
        else:
            keys = [w for w in words(line) if w.isalpha()][:_LINE_KEY_WORDS]
            at = _find(spoken, keys, cursor) if spoken else None
            if at is not None:
                starts.append(spoken[at][0])
                cursor = at + 1
            else:
                # Not found (the transcript heard it differently): its share
                # of the words, which is what the proportional fit would do.
                starts.append(content_end_s * said / total)
        said += counts[i]
    return starts


def align_to_lines(
    lines: list[str], cues: list[Cue], content_end_s: float,
) -> list[tuple[float, float]] | None:
    """``(offset_s, duration_s)`` per line, tiling ``0..content_end_s``, or ``None``."""
    if not lines or content_end_s <= 0 or any(not (line or "").strip() for line in lines):
        return None
    starts = line_starts(lines, cues, content_end_s)
    out: list[tuple[float, float]] = []
    for i, start in enumerate(starts):
        end = starts[i + 1] if i + 1 < len(starts) else content_end_s
        if end - start < MIN_SHOT_S:
            return None
        out.append((round(start, 3), round(end - start, 3)))
    return out


def linger_windows(
    windows: list[tuple[float, float]], holds: list[bool], linger_s: float, min_next_s: float,
) -> list[tuple[float, float]]:
    """Let each shot marked in ``holds`` stay up ``linger_s`` into the next line.

    A card is read, and a line is over the moment the voice finishes it: a
    slow reader loses the card mid-sentence. So the cut after a card comes
    late and the next line starts under it, the way an editor lets a picture
    run on under the following words. The time comes out of the shot after,
    which keeps at least ``min_next_s``; it is never another card that
    holds, since that card would only be moved along, not shown for longer.
    """
    out = [(float(start), float(dur)) for start, dur in windows]
    if linger_s <= 0:
        return out
    for i in range(len(out) - 1):
        if not holds[i] or holds[i + 1]:
            continue
        next_start, next_dur = out[i + 1]
        give = round(min(linger_s, next_dur - max(min_next_s, MIN_SHOT_S)), 3)
        if give < _MIN_LINGER_S:
            continue
        start, dur = out[i]
        out[i] = (start, round(dur + give, 3))
        out[i + 1] = (round(next_start + give, 3), round(next_dur - give, 3))
    return out


def cap_windows(
    windows: list[tuple[float, float]], capped: list[bool], budget_s: float,
) -> list[tuple[float, float]]:
    """Keep each ``capped`` shot within ``budget_s`` without moving any other cut.

    A talking shot is one clip of a fixed length, and a line can run longer
    than it. The renderer's own rule for that gives the overflow to the shot
    AFTER, which suits b-roll. Here the shot after is a card made for its own
    line, and it would come up over the end of somebody else's sentence. So
    the shot BEFORE holds for the overflow and the speaker comes in that much
    late, on the words they are then saying, and every card still lands on
    its line. With no uncapped shot before it, the one after takes it; with
    neither, or where the shot left over would be a flash, the window is
    left for the renderer's rule.
    """
    # Whole milliseconds, rounded down: a window a hair over the budget would
    # set off the renderer's own rule for the difference.
    cap = math.floor(budget_s * 1000) / 1000
    out = [(float(start), float(dur)) for start, dur in windows]
    for i, (start, dur) in enumerate(out):
        if not capped[i] or cap < MIN_SHOT_S or dur <= cap:
            continue
        over = round(dur - cap, 3)
        if i > 0 and not capped[i - 1]:
            before_start, before_dur = out[i - 1]
            out[i - 1] = (before_start, round(before_dur + over, 3))
            out[i] = (round(start + over, 3), cap)
        elif i + 1 < len(out) and not capped[i + 1]:
            after_start, after_dur = out[i + 1]
            out[i] = (start, cap)
            out[i + 1] = (round(after_start - over, 3), round(after_dur + over, 3))
    return out


@dataclass(frozen=True)
class TimedOverlay:
    """One overlay spec with the stretch of the final cut it is on screen for."""

    spec: dict[str, Any]
    start_s: float
    end_s: float


def schedule_overlays(
    shots: list[tuple[list[dict[str, Any]], float, float]],
    cues: list[Cue],
    *,
    lead_out_s: float = 0.15,
) -> list[TimedOverlay]:
    """When each overlay shows. ``shots`` is ``(overlays, start_s, duration_s)`` per shot.

    An overlay with ``on`` appears as that word is spoken inside its shot.
    Without one, a ``tag`` or a ``name`` label opens with the shot and the
    other labels are spaced across it in order. Each stays until just before
    the shot ends.
    """
    spoken = word_times(cues)
    out: list[TimedOverlay] = []
    for overlays, start, duration in shots:
        if not overlays or duration <= 0:
            continue
        end = start + duration - max(0.0, lead_out_s)
        untimed = [
            o for o in overlays
            if not o.get("name") and not _on_time(o, spoken, start, start + duration)
        ]
        for spec in overlays:
            at = _on_time(spec, spoken, start, start + duration)
            if at is None:
                if spec.get("kind") == "tag":
                    at = start + min(0.35, duration / 4)
                elif spec.get("name"):
                    # The name of what is on screen is its header, not a point
                    # made about it: there from the first frame.
                    at = start
                else:
                    rank = untimed.index(spec)
                    at = start + duration * (rank + 1) / (len(untimed) + 1.5)
            at = max(start + 0.1, at)
            if end - at >= MIN_OVERLAY_S:
                out.append(TimedOverlay(spec=spec, start_s=round(at, 3), end_s=round(end, 3)))
    return out


def _on_time(
    spec: dict[str, Any], spoken: list[tuple[float, str]], start: float, end: float,
) -> float | None:
    keys = words(str(spec.get("on") or ""))
    if not keys:
        return None
    for at, word in spoken:
        if start - 0.3 <= at < end and word == keys[0]:
            # A beat early: the eye should land on the label as the word lands.
            return at - 0.1
    return None


def shot_windows(scene_plan: list[tuple[int, float]], shot_idx: list[int]) -> dict[int, tuple[float, float]]:
    """``{shot idx: (start_s, duration_s)}`` in the final cut, from the fitted plan.

    ``scene_plan`` indexes the rendered list; ``shot_idx`` maps that position
    to the shot's own ``idx``. A shot the fit repeats keeps its first window.
    """
    out: dict[int, tuple[float, float]] = {}
    clock = 0.0
    previous: int | None = None
    for position, duration in scene_plan:
        if 0 <= position < len(shot_idx):
            idx = shot_idx[position]
            if idx not in out:
                out[idx] = (round(clock, 3), float(duration))
            elif previous == position:
                first_start, first_dur = out[idx]
                out[idx] = (first_start, first_dur + float(duration))
        clock += float(duration)
        previous = position
    return out


__all__ = [
    "MIN_OVERLAY_S",
    "MIN_SHOT_S",
    "TimedOverlay",
    "align_to_lines",
    "cap_windows",
    "line_starts",
    "linger_windows",
    "schedule_overlays",
    "shot_windows",
    "word_times",
    "words",
]
