---
name: news-short
description: >
  News Short narration. Turn one news story's page into the spoken script of
  a 30-45 second YouTube Short, with no blog post behind it. Every number is
  checked in code against the story's page. Use in the news_short pipeline,
  after the story's page is read.
license: Apache-2.0
metadata:
  category: video
  prompts:
    - key: news_short.script
      output_format: text
      description: "Writes a news Short's narration from the story's headline ({title}), page text ({source}) and the niche's topic subject ({subject}), sized {min_words}-{max_words} words around {target_words}. Checked in code for length, spoken prose (no links, markdown or emoji), a claim as the first sentence, and every number present in the source. Used by services.news_shorts.write_script."
    - key: news_short.script_fix
      output_format: text
      description: 'The one corrective retry for news_short.script: carries the reason code rejected the first reply ({reason}) and the word range ({min_words}, {max_words}). Used by services.news_shorts.write_script.'
    - key: news_short.format_number
      output_format: json
      description: 'Fills in the form for a news Short in "The number" show format from the story''s headline ({title}), page text ({source}) and the niche''s topic subject ({subject}): six narration lines sized {min_words}-{max_words} words in total (the two the presenter says at most {presenter_words} words each, the rest at most {line_words}) and the text of each on-screen graphic. Returns one JSON object, or {{"fits": false}} for a story with no figure to lead on; a story with a figure but nothing to compare it with gets one fact on shot 3 instead of bars. Code checks every line and every number against the source and builds the shot list. Used by services.news_short_format.fill_form.'
    - key: news_short.format_fix
      output_format: json
      description: 'The corrective retry for news_short.format_number (sent up to news_shorts_format_max_fixes times): carries the reason code rejected the first form ({reason}). Used by services.news_short_format.fill_form.'
    - key: news_short.hook_pick
      output_format: json
      description: 'Picks which of several in-scope news stories ({stories}, one "[label] headline — summary" per line) makes the strongest Short for a channel about {subject}: the one with a concrete hook, a named company, product or person plus a specific number, record, incident or reversal. Returns JSON {pick, reason}; code checks the pick is one of the labels and falls back to the best feed score. Used by services.news_shorts.pick_story.'
---

# News Short skill

The prompts the `news_short` pipeline uses to write a YouTube Short from one
news story (`services/news_shorts.py`, `services/news_short_spec.py`). The
architect routes on the `description` above; `UnifiedPromptManager` resolves
the template by `key`.

The script is narrated as it is written, so it is plain spoken prose. A
like-and-subscribe line is appended after it by the narration step
(`media.cta.video_short`), so the script ends on the story. The Short's
YouTube title and description lead are written later, from this script, by
`video.short_title` / `video.short_description`.

Default prompts — basic but functional; production-quality prompt packs ship as a premium add-on.

## news_short.script

```text
Write the narration for a YouTube Short about this news story.

The Short is the story told aloud in under a minute, to someone scrolling who
has not read it. The narration is read by a text-to-speech voice over
pictures, so it is plain spoken sentences.

HEADLINE: {title}

THE STORY (the text of its page; it may include navigation or other leftovers
from the page, which you leave out):
{source}

Write {min_words} to {max_words} words, about {target_words}, that:
- open with the news itself in one short sentence: who did what, or what changed
- say why it matters to the channel's viewers, who follow: {subject}
- give the two or three facts from the story that carry it: names, figures, dates
- use only facts and numbers the story states, writing numbers as digits
- end on a sentence that completes the thought, such as what happens next or
  what is still unknown

Write it as one paragraph of spoken sentences.

Output ONLY the narration.
```

## news_short.script_fix

```text
FIX: {reason}. Write the narration again: {min_words} to {max_words} words of
plain spoken sentences in one paragraph, opening with the news itself, using
only facts and numbers the story states.

Output ONLY the narration.
```

## news_short.hook_pick

```text
You choose which news story becomes a 40-second YouTube Short for a channel about {subject}.

Choose the story with the most concrete hook, the one a viewer understands from a single line. A strong hook names a specific company, product or person and gives a specific number, record, incident or reversal: a price, a benchmark result, a count, a theft, a shutdown, a broken record.

Prefer a story where something happened over a story about an opinion, a trend or advice.

Stories:
{stories}

Return JSON only:
{{"pick": "<label of the story you choose>", "reason": "<one sentence naming its hook>"}}
```

> **Why a hook pick (2026-10-27).** The first 21 Shorts on the channel showed a
> clear pattern: the best by views named a company or product with a concrete
> number or event (ASML EUV bottleneck 108 views, "probed OpenAI with 16,000
> requests" 82, "67% hallucinations" 76, a broken overclocking record 64), and
> the worst were abstract (6, 3, 1). The pool's feed score measures popularity
> where the story was posted, not whether it makes a Short.

## news_short.format_number

```text
You fill in the form for a YouTube Short about one news story. The Short has a
fixed format called "The number": six shots in a set order, each with one line
of narration and one graphic. You write the lines and the text on the graphics.
Code draws the graphics and makes the video.

HEADLINE: {title}

THE STORY (the text of its page; it may include navigation or other leftovers
from the page, which you leave out):
{source}

The viewers follow: {subject}

THE SIX SHOTS

1. THE NUMBER. A full-screen card with the one figure the story turns on: a
   single number, the most striking one the story states, never a range.
   line_1 says the news in one sentence: who did what.
2. WHO. The presenter, on camera, says who is involved. line_2 is at most
   {presenter_words} words, and may name a person. The text on screen names
   companies, or a person by role ("A Meta engineer"): a person's name there
   would read as the presenter's own.
3. CONTEXT. A card with two bars that make the figure mean something: before
   and after, one company against another, wanted against available. Both bars
   measure the same thing in the same unit. line_3 says the comparison.
   When the story gives no second number to set beside the first, the card
   carries one short fact instead: return "compare_rows": [] and write the
   fact in "context_main". line_3 says that fact.
4. THE THING. A picture of the product or thing the story is about, with up to
   three short specs or facts as labels. line_4 names the thing and says those
   specs, in the labels' order.
5. THE CATCH. A card with what is not settled or what could stop it: up to two
   bars and up to three short facts. line_5 says it.
6. THE TAKEAWAY. The presenter closes with a judgment the facts support, the
   kind a sharp colleague would make. line_6 is at most {presenter_words} words.

RULES
- The six lines read aloud in order are the whole narration: {min_words} to
  {max_words} words in total, about {target_words}. line_1, line_3, line_4 and
  line_5 are at most {line_words} words each. Each line is complete sentences
  of plain spoken words, and each makes sense heard straight after the one
  before it.
- Use only facts and numbers the story states. Write numbers as digits.
- On the graphics, shorten large numbers the way a headline does: $22B, 2M+,
  500K. Every number on a graphic is in the story.
- A bar's "value" is the plain number its "text" shows: text "3M+ cards" has
  value 3000000.
- "source" names where the story is from, as the story credits it, such as
  "Reuters, via Tom's Hardware".
- If the story has no figure to lead on, return {{"fits": false}} and nothing
  else.

Return ONE JSON object with exactly these keys:

{{
  "people": ["the full name of every person the story names; [] when it names none"],
  "kicker": "company and product, at most 40 characters",
  "figure": "the figure, at most 10 characters",
  "figure_label": "what the figure is, at most 70 characters",
  "source": "who reported it, at most 48 characters",
  "line_1": "…",
  "who_top": "the companies, or the person's role, at most 48 characters",
  "who_main": "what they did or want, naming no person, at most 40 characters",
  "who_accent": "the part of who_main to highlight, copied from it exactly",
  "line_2": "…",
  "compare_kicker": "what the bars compare, or what the fact is about, at most 40 characters",
  "compare_rows": [
    {{"name": "at most 18 characters", "value": 0, "text": "at most 34 characters", "tag": "at most 34 characters"}},
    {{"name": "…", "value": 0, "text": "…", "tag": "…"}}
  ],
  "context_main": "the fact, at most 60 characters; empty when compare_rows has two bars",
  "context_accent": "the part of context_main to highlight, copied from it exactly",
  "line_3": "…",
  "thing_name": "the product or thing, at most 22 characters",
  "thing_labels": ["at most 22 characters each, 1 to 3 of them"],
  "thing_picture": "the physical object to draw if no photo exists, in one plain sentence",
  "line_4": "…",
  "catch_bars": [{{"label": "at most 40 characters", "value": 0, "text": "at most 20 characters"}}],
  "catch_facts": ["at most 38 characters each, up to 3"],
  "line_5": "…",
  "close_main": "the takeaway as it appears on screen, naming no person, at most 40 characters",
  "close_accent": "the part of close_main to highlight, copied from it exactly",
  "line_6": "…"
}}

Output ONLY the JSON object.
```

## news_short.format_fix

```text
The form has these faults: {reason}.

Fill the form in again with every one of them corrected and everything else
kept. Stay inside each field's character and word limit. Use only facts and
numbers the story states.

Output ONLY the JSON object.
```
