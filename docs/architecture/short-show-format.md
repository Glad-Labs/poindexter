# The news Short show format

A news Short used to be directed from scratch every time: a model wrote a
script, then a director model picked a source for each shot. Every Short looked
different, and none showed its story's numbers except in the captions. On the
Intel Crescent Island story (2026-12-22) the pictures were a server corridor, a
glowing chip, a calendar and a world map, with "$22 billion" and "2 million
chips" only spoken.

A studio that makes a daily Short does not direct each one. It has a format and
fills it in. `services/news_short_format.py` is that format. The creative
decisions were made once, by the operator, and live in code and settings. The
model's job per story is a form.

## "The number"

Six shots, always in this order. Each has one narration line and one graphic.

| #   | Shot       | On screen                                                      | Made by   |
| --- | ---------- | -------------------------------------------------------------- | --------- |
| 1   | The number | A card with the one figure the story turns on, and its source  | code      |
| 2   | Who        | The presenter, with a tag naming the companies or the role     | presenter |
| 3   | Context    | A card with two bars on one scale, or one fact                 | code      |
| 4   | The thing  | The story's own picture with its credit, and up to three specs | see below |
| 5   | The catch  | A card with what is not settled                                | code      |
| 6   | Takeaway   | The presenter, with a tag carrying a judgment and the source   | presenter |

The operator's four decisions (2026-12-22): the number card opens the Short,
the source is named on screen, the close takes a view, and shot 4 shows the
real product or a related image when one exists.

**Shot 4's picture** is the story page's lead image (`og:image`), fetched
through the scraper's SSRF guard, kept only when it is a real picture at least
`news_shorts_format_story_image_min_width` wide, and shown with the credit the
page gives it ("Image: Intel"), else "Image: via `<site>`". It is drawn contained
over a blurred copy of itself, so a landscape press photo is not cropped to a
sliver. The thing's name is an overlay at the top of the frame, not part of the
card, because the card moves under it. With no usable picture, one illustration of the object is drawn in the
niche's house style. Whether a publisher's lead image may be reused is the
operator's call; `news_shorts_format_story_image_enabled=false` turns it off.

**A niche with no presenter** gets a `statement` card in shots 2 and 6.

The branded end card and the spoken call to action follow shot 6 as on every
Short; the format does not add its own.

## The form and its checks

The script model (`news_shorts_script_model`) fills in `news_short.format_number`
(`skills/content/news-short/SKILL.md`): six lines and the text of each graphic,
as one JSON object. `clean_form` checks it and names every fault at once. Up to
`news_shorts_format_max_fixes` (2) corrective calls carry the faults back, each
with the model's whole previous form.

**The whole form matters.** Until 2026-12-27 the correction carried only the
first 400 characters of a form of about 2,000, while asking the model to keep
everything else. 3 of the 8 daily Shorts to that date failed their one
correction and were made the plain way, one of them over a label one character
too long. Those 3 were rejected in review; the 5 that kept the format were all
approved.

- **Lines.** Each is complete sentences. The two the presenter says are at most
  `news_shorts_format_presenter_max_words` (9): a presenter clip is one take of
  about 4.8 s. The others are at most `news_shorts_format_line_max_words` (16):
  a card held longer than its line is a still frame. Read together they pass
  the same checks as any news Short script (`news_shorts.clean_script`).
- **Numbers on screen, at their size.** The script check asks only that each
  digit is in the source. A graphic is held to more: "$22B" must match a
  "$22 billion" in the story, at that magnitude, so "$22M" is refused. "350 W"
  and "480 GB" are units, not magnitudes. In a range ("between $25 and $30
  billion") both ends carry the magnitude.
- **Bars.** A bar's `value` must be a number its own label shows, so the
  picture cannot disagree with the text beside it. When every bar shows a byte
  size, code draws them all in bytes: "18.3KB" beside "2,795 bytes" used to be
  accepted only as 18.3 against 2,795, which is backwards. Bars a card cannot draw
  legibly (one under 2% of another) are refused.
- **Nothing to compare.** Some figures have no second number beside them
  ("cloned in 20 minutes"). The form then has an empty `compare_rows` and one
  fact in `context_main`, and shot 3 is a `statement` card.
- **Source.** Every outlet the credit names must appear in the page or its
  address.
- **No person's name over the presenter.** Shots 2 and 6 put a tag over the
  presenter's face, and a name there reads as that face's name. On the Linux 7.5
  Short (2026-12-29) "Kiryl Shutsemau, Meta engineer" captioned the presenter.
  The form lists the people the story names in `people`, and a tag that carries
  a full name or a surname from it is refused; the tag names the company or the
  role ("A Meta engineer"), and the narration may still say the name. The check
  is only as good as the list: a person the model leaves out of `people` is not
  caught.
- **Length.** A field over its limit is refused, never cut.

A story with no figure to lead on makes the model answer `{"fits": false}`.
That, and a form that fails every correction, are not errors: the Short is made the old
way, and a `news_short_format_unfilled` finding says why. A plain Short beats a
wrong card.

## From form to video

`build_shot_list` turns a checked form into a `VideoShotList` whose
`director_model` starts with `format:`. `news_short.write_script` returns it
with the script, and the director and review stages that follow leave such a
list alone. The renderer does the rest with three capabilities described in
[video-composition.md](video-composition.md#cards-overlays-and-cuts-on-the-voice-2026-12-22):
cards drawn by code, overlays on the timeline, and cuts placed where each line
is spoken. A spec label names the word it belongs to ("350W TDP" listens for
"350"), so it appears as the voice says it.

To count which Shorts used the format, read the shot list's `director_model`
(`format:…`) or the finding above. `media_assets.metadata.news_short.format` is
only a story's own choice, and is empty on every Short that follows the setting.

## Turning it on

- One story: `poindexter integrations youtube news-short --queue --format number`
  (add `--draft` to see the filled form's plan without rendering).
- Every news Short: `poindexter settings set news_shorts_format number`. The
  default is empty, which is the director's own plan as before.

Look is the `short_graphics_*` settings. The faces must be installed in the
image that renders; the worker ships JetBrains Mono and Liberation.

## What it does not do yet

- One format. "What broke" (an incident) and "Head to head" (a launch or
  benchmark) reorder the same shots and are not built.
- No sound design: no hit on a cut, no music change.
- No review of the cut before the render, and no notes-then-recut loop.
