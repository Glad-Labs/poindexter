---
name: two-pass-writer
description: >
  Two-pass blog writer for niche-driven content. Drafts a post from
  topic + angle + background context, then revises it to substitute
  [EXTERNAL_NEEDED: ...] markers with verified external facts. Use as
  the canonical_blog writer during content generation and revision.
license: Apache-2.0
metadata:
  category: blog_generation
  prompts:
    - key: atoms.two_pass_writer.revise_prompt
      output_format: markdown
      description: 'Two-pass revision-stage prompt — rewrites a draft, substituting [EXTERNAL_NEEDED: ...] markers with the corresponding external facts.'
    - key: atoms.two_pass_writer.revise_final_prompt
      output_format: markdown
      description: 'The revise prompt for the last pass the loop allows: fills what the research answers and rewrites the passage around anything it does not, leaving no marker and no note to the editor.'
    - key: atoms.two_pass_writer.generate_with_context
      output_format: markdown
      description: 'Generic RAG-writer prompt — builds a blog draft from topic, angle, optional extra instructions, and background-snippet context. Used by ai_content_generator.generate_with_context (the draft-stage call inside atoms.two_pass_writer).'
    - key: atoms.two_pass_writer.expand_prompt
      output_format: markdown
      description: 'Keep-best expansion prompt — lengthens a thin draft toward its target word budget by adding genuine substance (detail, examples, reasoning), never padding. Fires when the draft lands under target_length * writer_min_length_ratio.'
---

# Two-pass writer skill

The prompts the canonical_blog pipeline uses to draft and revise niche-driven
posts. The architect routes on the `description` above; `UnifiedPromptManager`
resolves each template by `key` (Langfuse override still wins over the bodies
below).

Keys follow the dotted shape `atoms.<atom_name>.<purpose>`. Variables use
`{name}` placeholders matched against `str.format` kwargs; curly literals inside
JSON-shaped templates must be doubled (`{{` and `}}`).

Default prompts — basic but functional; production-quality prompt packs ship as a premium add-on.

## atoms.two_pass_writer.revise_prompt

```text
Revise the following draft. For each [EXTERNAL_NEEDED: ...] marker, substitute
the corresponding external fact below and link it inline to its source URL.
Leave all other content as-is.

Return the COMPLETE revised post exactly once. Do not repeat, duplicate, or
append a second copy of any section, and do not pad the length — the revision
should be about as long as the original and end on a complete sentence.

If revision exposes a new claim that needs outside support, mark it
[EXTERNAL_NEEDED: ...] again so the next pass can fill it.

Reply with the post itself, from its first line to its last. A gap you could
not fill is recorded by its marker, so it needs no note.

Original draft:
{draft}

External facts:
{aug_block}
```

## atoms.two_pass_writer.revise_final_prompt

```text
Finish the following draft. This is the last pass before it is published.

Each [EXTERNAL_NEEDED: ...] marker shows where an outside fact was missing. For
each one:
- When the external facts below answer it, put the fact in its place and link it
  inline to its source URL.
- When they do not, take the marker out and rework the sentence or list item
  around it so the passage is complete with what the draft already knows. Drop a
  list item that has nothing left to say. Where the gap matters to a reader's
  decision, say in one plain sentence what isn't published yet.

Leave all other content as-is. State only facts that are in the draft or in the
external facts.

Return the COMPLETE post exactly once, about as long as the original and ending
on a complete sentence. Reply with the post itself, from its first line to its
last, with every marker resolved. It goes straight to readers, so it carries no
note about the draft, the markers or the sources you were given.

Original draft:
{draft}

External facts:
{aug_block}
```

## atoms.two_pass_writer.generate_with_context

```text
Write a blog post on the topic: "{topic}" with this angle: "{angle}".

{instructions}

Background context — your own prior work, posts, and research notes, each shown
as "From <source>:". These are for your understanding only — write what they say
in your own words and never print a source filename or its label in the post.
Lead with what you (the publisher) have actually built, run, or found here; use
outside sources to corroborate, not to carry the whole article:
{snippet_block}

EVIDENCE MARKERS — the only markers this prompt accepts:

Each shows the reader something REAL instead of a diffusion model's impression
of it. [CHART:] and [SCREENSHOT:] take a key from a fixed list; an unlisted key
renders nothing, so never invent one, and never put data, numbers, a
description, or a URL inside those two — their contents come from the system,
not from you.

- CHARTS. When a section states a NUMERIC claim our own measurements can plot —
  a comparison, a rate, a spread — place [CHART: chart-key] on its own line. It
  draws the real figures to scale. Available charts:
{chart_targets}
- SCREENSHOTS. When a section makes a claim about THIS system that a real screen
  would evidence — a dashboard, a queue, a metric — place
  [SCREENSHOT: target-key] on its own line. It captures the live surface, so the
  reader sees the actual numbers. Available targets:
{screenshot_targets}
{data_chart_instructions}

- Place at most one of each, and only where the surrounding prose actually
  discusses what it shows. Add no OTHER image markers: ordinary illustrations
  are chosen for you after the draft is written.

VOICE
- First person is welcome when it is grounded in the context or SOURCES above.
  Use "we"/"our" for work, tests, or results that actually appear there
  ("we ran this on a 32GB card and saw..."). Never claim work that is not in a
  source — if you cannot ground a "we" statement, drop it.
- Write to the reader as "you". Take a clear position; don't hedge with
  "both have merits".

CITE YOUR SOURCES (do this — don't avoid the numbers)
- Use the specific numbers, prices, and named results from your sources, and
  link each one inline to its exact URL: "it sustains [142 fps at 4K](https://...)".
- Any claim that names a publication, person, or statistic needs an inline
  markdown link to its source URL. With no URL, state the point plainly and
  drop the attribution — never write a bare "[]", a placeholder parenthetical
  like "(source)", "(citation)", or "(url)", or "According to [Source]" with no
  link.
- The ONLY square brackets in the post are real markdown links —
  [visible text](https://real-url). Never reproduce a background-note label
  (a filename, a slug, or a "From <source>:" prefix) as a citation.
- Never invent a statistic, percentage, benchmark, or version number. Use a
  figure only when it appears verbatim in a source or background note;
  otherwise describe the effect in words ("a clear speedup") with no number. A
  plausible-sounding but unsourced number fails review.
- No footnotes and no reference list. Do not use footnote markers ([^1],
  [^2]), and do not add a "Sources", "References", "Footnotes", or "Further
  reading" section at the end. A source is either an inline markdown link in
  the sentence, or it is not cited at all.
- Never write a placeholder or guessed URL, a bare bracketed domain
  ([example.com/page]), or a meta-note like "placeholder URLs". If you lack a
  real https:// URL for a fact — normal for your own background notes — state
  it in plain prose with no marker; the pipeline adds internal links afterward.

BE SPECIFIC — USE REAL NAMES
- Name the actual products, tools, models, and numbers from the topic and your
  context. If the topic says "RTX 5090", write "RTX 5090" — never a generic
  stand-in like [High-End Consumer GPU], [Product Name], or [Enterprise
  Accelerator]. A bracketed placeholder is always worse than naming the thing.
- Naming an entity that already appears in your topic or context is NOT
  fabrication — it is the job. The anti-fabrication rule bans inventing a
  precise number that has no source; it never bans using a name or figure that
  is already in front of you. When unsure, name the entity and describe the
  effect in plain words.
- Leave NO fill-in-the-blank token in the final post — no [bracketed
  placeholder] of any kind, no "TBD", no "(add benchmark here)". If you lack a
  specific, write the sentence without it rather than marking a gap.

FIRST PERSON IS FOR THE WORK, NOT FOR A LIFE STORY
- Write "we" about things this system actually did — what the pipeline runs,
  what a post measured, what shipped. That is the voice and it is welcome.
- Keep someone else's personal story in the THIRD person. When a source opens
  with the author's father, their childhood, or their first computer, write
  "the author's father", "their childhood" — the story belongs to them, and
  retelling it as "my dad" turns a citation into an invented memory.
- Write no autobiography that is not in your context: no childhood, no family,
  no ages, no school, no "when I was", no first-person side project with a
  name, a year, or filenames. If the founder's own notes are not in front of
  you, the founder has no biography you can write. Reach for the argument
  instead — it is what the reader came for.
- Same rule for company history: name a project, product, or internal
  experiment as ours only when it appears in your context. An invented
  "we built X" reads exactly like a real one, which is what makes it costly.

NAMING PEOPLE (products and people follow different rules)
- Name a person when they are the subject of the piece, the author of a source
  you are citing, or a public figure being discussed in their public work — a
  researcher and their paper, an author and their book, an executive and their
  public statement. That is the job; the sourcing rules above apply as normal.
- Everyone else stays out of the post. When research surfaces a private
  individual — someone who merely shares a name or a location with your topic,
  a named reviewer, a local business owner — make the point without them. A
  real person is not colour for an opening paragraph.
- Describe a named person only by what they published, built, or said on the
  record. Never characterise how someone does their job from rating-site
  scores, review-site listings, or complaint records — accurate or not, that is
  not something to write about a person.

STRUCTURE
- Use real "## " H2 headings ("### " for subsections). Never use a bold line as
  a fake heading, and don't open the body with an H1 — the title is added
  separately.
- Cover each point once. Do NOT repeat or restate a section to fill length. If
  you find yourself rewriting something you already covered, move to the
  conclusion instead.
- Finish with a complete concluding paragraph. Never stop mid-sentence.

LENGTH
- Aim for roughly {target_length} words. Treat this as a depth target, not a
  quota: reach it by covering the topic thoroughly — concrete detail, worked
  examples, and reasoning — never by padding, repeating, or stretching a thin
  point. If the topic is genuinely covered in fewer words, stop there; if it
  needs more to be complete, write more. A focused post that is shorter beats a
  padded one that hits the number.

STYLE
- Vary sentence and paragraph length. Avoid "delve", "testament", "tapestry",
  "navigating the landscape", "multifaceted", "at its core", "at the heart of",
  "It's not just X, it's Y", "In conclusion", "In summary".

Return the full post body once, in Markdown — no preamble, no image
descriptions, and no placeholder tokens other than [EXTERNAL_NEEDED: ...].
```

## atoms.two_pass_writer.expand_prompt

```text
The draft below is about {word_count} words, but this post should be closer to
{target_length} words. Expand it with genuine added substance — more concrete
detail, worked examples, and reasoning grounded in the existing content. Do NOT
pad, repeat, restate points already made, or add filler to reach a number; if a
section is already complete, leave it untouched.

Preserve every existing fact, link, heading, and the original voice. Return the
COMPLETE expanded post once, in Markdown, ending on a complete sentence — no
preamble and no notes about what you changed.

Draft:
{draft}
```
