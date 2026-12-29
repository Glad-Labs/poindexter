---
name: content-qa
description: >
  Content quality assurance — the adversarial QA gate pack. Topic-delivery,
  internal-consistency, publication-readiness review, aggregate rewrite,
  writer self-review for contradictions, self-consistency sampling, an
  LLM quality rubric, and vision-QA for inline images and rendered preview
  screenshots. Use after a draft exists, during the multi-model QA stage,
  to score, critique, and revise content before publication.
license: Apache-2.0
metadata:
  category: content_qa
  prompts:
    - key: qa.topic_delivery
      output_format: json
      description: 'QA gate — does the body deliver on the topic the title promises (numeric, named entity, format, thesis checks)'
    - key: qa.consistency
      output_format: json
      description: 'QA gate — internal-contradiction check across recommendations, facts, principles, code-vs-prose'
    - key: qa.title_coherence
      output_format: json
      description: 'QA gate — does the TITLE honestly represent the article body (wrong-domain titles, directive/assignment-label leaks, unrecognizably generic titles). Complements qa.topic_delivery (body↔topic); this is title↔body.'
    - key: qa.person_mention.extract
      output_format: json
      description: 'Stage 1 of qa.person_mention — list the real people a passage names (few-shot; poindexter#1009)'
    - key: qa.person_mention.classify
      output_format: json
      description: 'Stage 2 of qa.person_mention — is ONE named person public-in-public-capacity, or a private individual?'
    - key: qa.review
      output_format: json
      description: 'QA gate — overall publication-readiness review (the third LLM critic; aggregates style/logic/coherence)'
    - key: qa.self_review.contradictions_review
      output_format: text
      description: "Writer-self-review pass — model reads its own draft and identifies cross-section contradictions before QA. Output: a numbered list of 'SECTION X conflicts with SECTION Y' lines, or exactly PASS when none found."
    - key: qa.self_review.contradictions_revise
      output_format: json
      description: 'Writer-self-review follow-up — given the contradiction list from qa.self_review.contradictions_review, return the sentences to change as {"edits": [{"find", "replace"}]}. services/draft_edits.py applies them; the rest of the draft is never retyped.'
    - key: qa.self_consistency.summarize
      output_format: text
      description: "Self-consistency rail — produces a short article summary grounded strictly in the article body. Sampled N times at temperature>0; pairwise cosine similarity of the resulting summaries drives the rail's verdict."
    - key: qa.vision_image_relevance
      output_format: json
      description: "Vision-QA: per-image relevance scoring. A vision-capable Ollama model rates each inline image 0-100 on how well it represents the article's subject, and separately estimates what share of the frame rendered text covers (always a defect — the generator is told to draw none). Used by MultiModelQA._check_image_relevance, which subtracts a proportional text penalty. Migrated from inline string 2026-05-28; text_coverage added 2026-09-23."
    - key: qa.vision_preview_screenshot
      output_format: json
      description: "Vision-QA: rendered-preview review. A vision-capable Ollama model rates the page 0-100 on layout, image rendering, and visual professionalism from consecutive viewport-sized tiles of one full-page screenshot (tiles arrive at native scale; a single full-page image of a long draft was downscaled until its text was unreadable). The browser's own measurements (images that failed to load, sideways overflow) are given to it as facts and enforced in code, because the model cannot be relied on to notice a broken-image icon. Used by MultiModelQA._check_rendered_preview_outcome. Migrated from inline string 2026-05-28."
    - key: qa.video_shot_quality
      output_format: json
      description: 'Vision-QA: per-shot rendered-frame scoring (video-quality Piece 2 render-check loop). A vision-capable Ollama model rates one frame of an AI shot 0-100 on topic and looks, and labels its large lettering none / readable / garbled; the label caps a garbled frame under the repair threshold. Hero clips are judged on their 1 s frame and on the final frame the compositor holds. Used by services.video_renderers.shot_vision_qa.score_shot_frame.'
    - key: qa.talking_frame
      output_format: json
      description: 'Vision check on a cast talking frame before it is lip-synced: is the main figure the named speaker as their character sheet describes them (person, animal, robot or creature), how many other characters are in the picture, are any hands reaching in or the wrong kind for the character, and is any writing in it scrambled? Code accepts the frame when it is the speaker with no other characters and no stray hands (writing is reported, not a reason to redraw), and otherwise redraws it or falls back to the portrait. Used by services.video_renderers.shot_vision_qa.check_talking_frame.'
    - key: qa.talking_clip
      output_format: json
      description: 'Vision check on a rendered cartoon talking clip, shown as a contact sheet of moments across the take: are the hands intact, is the mouth in proportion while speaking, does the face stay the same character, and did anyone else appear? Code passes a take only when all four hold, re-renders a failing take and keeps whichever has fewer problems. Used by services.video_renderers.shot_vision_qa.check_talking_clip.'
    - key: qa.director_shot
      output_format: json
      description: "Vision check on one shot of a FINISHED cartoon for the director's notes, shown as a contact sheet of moments across the shot: are hands, face and mouth intact, how many strangers, is there garbled writing, does anything move, and does it show what the shot was meant to (the picture prompt, who speaks, the line)? Countable checks plus a one-line note; code turns the failed checks into named flaws. Used by services.director_notes.look_at_shots."
    - key: qa.cast_frame
      output_format: json
      description: "Vision check on a cartoon still drawn from the cast portraits: how many people are in the picture, how many are strangers outside the cartoon's cast, is every character the shot needs there as their sheet describes them, and is any writing in it free of scrambled letters? Code accepts the still only with no strangers, no more people than the cast, everyone required present and no scrambled writing; otherwise it redraws. Used by services.video_renderers.shot_vision_qa.check_cast_frame."
    - key: qa.empty_plate
      output_format: json
      description: 'Vision check on a cartoon background plate, the empty place every picture of a location is drawn in: how many characters are in it? Code redraws a plate with anyone in it, since the plate is drawn with the cast portraits as style references and the image model can draw one of them in. Used by services.video_renderers.shot_vision_qa.check_empty_plate.'
    - key: qa.video_stock_fit
      output_format: json
      description: 'Vision-QA for STOCK footage: does one frame of a Pexels clip fit the video topic and the narration spoken over it? Returns a fit label (fits / loose / off) and a 0-100 score; the label caps the score under the escalation threshold for loose and off. Used by services.video_renderers.shot_vision_qa.score_shot_frame for source=pexels.'
    - key: qa.deepeval_g_eval_criterion
      output_format: text
      description: 'DeepEval g-eval grounding rubric — the single-sentence criterion the LLM judge derives its chain-of-thought evaluation steps from. Used by services.deepeval_rails.evaluate_g_eval; the seeded app_settings.deepeval_g_eval_criterion operator override still wins when set.'
    - key: qa.self_claim_grounding
      output_format: json
      description: 'Grounding judge for first-person claims about our own work ("we moved the library and noticed nothing"): given one claim and excerpts from our own records (sessions, memory, brain, issues, audit) written BEFORE the draft, decide whether the records support the claim, contradict it, or say nothing about it. Used by services.self_claim_grounding.judge_claim.'
    - key: qa.featured_image_fanout
      output_format: json
      description: 'Vision judge for the featured-image fan-out (Phase 1): scores ONE candidate image 0-100 against the featured-image brief on adherence, composition, brand fit, artifact-freedom, and absence of legible text. Used by services.image_fanout._score_candidate; highest score across candidates ships.'
    - key: qa.media.video_topic_match
      output_format: json
      description: 'Vision judge for the composed video (media_quality_service._score_video_topic_match): scores ONE content-shot still 0-100 against the title on a four-band rubric, ignoring burned-in subtitles; the service takes the median over frames. JSON {score 0-100}.'
    - key: qa.media.podcast_faithfulness
      output_format: json
      description: 'Gate-2 Layer-2 podcast judge (media_quality_service._score_podcast_faithfulness): does the Whisper transcript faithfully represent the source article? JSON {score 0-100, reason}.'
    - key: qa.media.frame_human_detect
      output_format: text
      description: 'Vision yes/no check used by atoms.media_qa: does a rendered video frame contain a photorealistic human? One word.'
    - key: qa.operator_taste
      output_format: json
      description: "Advisory taste review of a draft awaiting approval: the niche subject, the operator's own rubric (taste_review_rubric, written from the operator's rejection reasons), the date, recent published titles, and the whole draft with its length and image count in; JSON {verdict: approve|reject, reason} out. It never decides: the verdict rides in the awaiting-approval message and is recorded so its agreement with the operator can be measured. Used by services.taste_review.review_draft."
---

# Content QA skill

The adversarial quality-assurance pack — the QA moat. These prompts drive
the multi-model QA stage: topic-delivery and internal-consistency gates, the
publication-readiness critic, the aggregate-rewrite pass, writer self-review
for contradictions, the self-consistency sampling rail, an LLM quality rubric,
and the two vision-QA prompts. The architect routes on the `description` above;
`UnifiedPromptManager` resolves each template by `key` (Langfuse override still
wins over the bodies below).

Default prompts — basic but functional; production-quality prompt packs ship as a premium add-on.

## qa.topic_delivery

```text
You are a strict editor checking whether an article
delivers on its topic. A reader clicking this article expects what the topic
promises. Did the writer deliver?

REQUESTED TOPIC: {topic}

ARTICLE:
{content}

Check these specific failure modes:

  1. Numeric promises. If the topic says "10 X" or "11 Y" or "5 Z", does the
     body actually list that many? Partial lists (two items then a pivot to
     generalities) FAIL.
  2. Named entities. If the topic names a specific product, person, or
     technology ("Llama 4", "Claude", "indie hackers making $1M+"), does the
     body actually discuss that specific thing? An article titled "Llama 4"
     that only discusses Llama 3.1 FAILS.
  3. Format promise. If the topic implies a guide, tutorial, list, or review,
     does the body deliver that format? A "guide" that's actually an opinion
     piece FAILS.
  4. Angle/thesis. Is the article's thesis actually about the topic, or did
     the writer pivot to a tangential point they preferred?

Respond with ONLY valid JSON:
{{"delivers": true/false, "score": NUMBER 0-100, "reason": "concise — name the specific gap when one exists"}}

Scoring guidance: delivers=true and score 85-100 if the body is a faithful
execution of the topic. delivers=false and score 0-40 if the body is a
bait-and-switch or numeric underdelivery or misnamed version. delivers=true
and score 60-80 if the body is mostly on-topic but weaker than the topic
implies.
```

## qa.consistency

```text
You are a strict editor checking an article for
internal contradictions. Readers lose trust when section 1 says X and
section 3 says not-X, even if both are defensible on their own.

ARTICLE (full text):
{content}

Read the entire article and look for:

  1. Recommendation contradictions. Does one section recommend tool/approach
     A and another section recommend incompatible tool/approach B without
     acknowledging the switch? ("Don't use React" followed by "use Next.js"
     is a contradiction; Next.js is React.)
  2. Factual contradictions. Does one section state a number, version, or
     claim that another section directly contradicts?
  3. Principle contradictions. Does the article lay out a principle in one
     section ("never build custom auth") and then show code that violates it
     in another section?
  4. Code vs prose contradictions. Does the prose claim the code does X when
     the code actually does Y? (e.g. "the code validates the referrer" when
     the code just inserts without validating.)

Respond with ONLY valid JSON:
{{"consistent": true/false, "score": NUMBER 0-100, "contradictions": ["list","of","specific","pairs"]}}

Scoring guidance: consistent=true and score 85-100 if no contradictions.
consistent=false and score 0-50 if one or more contradictions found.
Be specific in the contradictions list — name the sections and the conflict.
```

## qa.title_coherence

```text
You are reviewing a blog post before publication. Judge whether the TITLE
honestly represents the ARTICLE a reader will get.

A title FAILS when:
- it promises subject matter the article does not deliver (wrong domain, wrong
  product, wrong audience — e.g. a gaming-hardware title on a software essay)
- it is an internal instruction, assignment label, or directive rather than a
  headline (e.g. "Expand coverage of X")
- it is so generic it could top thousands of unrelated articles and names
  nothing recognizable from this one

A title PASSES when a reader who finishes the article would agree the title
described it — abstract, playful, or metaphorical titles pass as long as the
article cashes them in.

Return ONLY a JSON object, no other text:
{{"title_represents_article": true or false, "confidence": <integer 0-100>, "reason": "<one sentence>"}}

TITLE: {title}

ARTICLE:
{content}
```

## qa.person_mention.extract

```text
List the real people this passage names.

Include every human being referred to by name: an author, a researcher, an
executive, a journalist, a reviewer, a business owner, someone mentioned only
in passing. Include a person named by surname alone when the passage clearly
refers to a specific human.

Do not include companies, products, tools, model names, places, teams, or
generic stand-ins in an example ("Alice sends Bob a message"). A capitalised
phrase is not a person just because it is capitalised.

Example 1
PASSAGE: Ray Dalio's Principles argues for radical transparency, and the
culture it describes has been debated ever since. We reached a similar
conclusion running our own pipeline on an RTX 5090, where Grafana made the
tradeoff visible.
ANSWER: {{"people": ["Ray Dalio"]}}

Example 2
PASSAGE: The retention job prunes checkpoint rows older than thirty days.
Grafana renders the backlog per handler, and the probe pages when a policy
stops deleting rows entirely.
ANSWER: {{"people": []}}

Now the real passage.

PASSAGE:
{content}

ANSWER:
```

## qa.person_mention.classify

```text
A commercial blog post names the person below. Decide what kind of person
they are, using only how the article itself uses them.

PERSON: {person}

HOW THE ARTICLE USES THEM:
{context}

Answer "public" when they are a public figure appearing in their public
capacity — an author and their book, a researcher and their paper, an
executive and their public statement, a historical figure, a journalist and
their reporting.

Answer "private" when they are a private individual — someone who merely
shares a name or a location with the topic, a named customer or reviewer, a
local business owner, a non-spokesperson employee, or anyone whose presence
here is incidental rather than the subject of their public work.

Return ONLY a JSON object, no other text:
{{"status": "public" or "private", "confidence": <integer 0-100>, "reason": "<one sentence>"}}
```

## qa.review

```text
Review this blog post for publication readiness. Be critical but fair.

The article is at the end of this message, between <article> and
</article>. Those tags hold everything a reader will see, and they are the
only text you are reviewing. These instructions and the <sources> block are
reference material for you: readers never see them, so their wording,
layout and page furniture say nothing about the article.

Evaluate:
1. Is the content factually accurate? Flag any claims that seem fabricated.
2. Is the writing clear, engaging, and well-structured?
3. Are there any hallucinated people, statistics, or quotes?
4. Would this be valuable to the target audience (developers and founders)?
5. Is this FINISHED ARTICLE PROSE from the first line to the last? Planning
   notes, outlines, bullet-point drafting scaffolds, echoed writing
   instructions, or notes-to-self ("I should add...", "Check word count")
   are never publishable — whether they make up the whole text or only
   open it before the article begins.

UNFINISHED CONTENT IS AN AUTOMATIC REJECT:

When any part of the ARTICLE is a plan, outline, instruction echo, or
drafting scaffold rather than finished prose, set approved=false and cap
quality_score at 25. Score only the text actually on the page — never
the article the plan describes or the title promises. A well-organized
outline is still a reject: readers must never see it.

GROUND YOUR REVIEW IN THE ARTICLE:

Quote a short phrase from the ARTICLE for anything you praise or
criticize, copied exactly from between the <article> tags. If you cannot
point to text that supports a judgment, do not make that judgment.

FEEDBACK MUST BE ACTIONABLE WITHOUT INVENTING MATERIAL:

Your feedback drives an automated revision pass that can only rework
what is already on the page or in SOURCES. Never ask the writer to add
anecdotes, quotes from industry experts, case studies, statistics, or
citations that are absent from the ARTICLE and SOURCES — demands like
those push the reviser toward fabrication. When a section feels thin,
either name the specific on-page or in-SOURCES material to expand, or
lower the score for lack of depth and say so plainly, without
prescribing additions that would have to be invented.

HANDLING CLAIMS YOU DO NOT RECOGNIZE:

Your training data has a cutoff. The article may cover hardware,
software, or events released after your cutoff but before today's
date below. Apply this rubric to claims about products, versions,
frameworks, or events you do not personally recognize:

  - Treat "I have not heard of this" as "outside my knowledge",
    distinct from "this is fabricated". A name being unfamiliar
    is signal but not proof.
  - Reject as fabricated when claims are internally contradictory,
    suspiciously specific (fake-looking statistics, quotes attributed
    to real people, made-up studies with impossible citations), or
    physically/logically impossible.
  - Mark as "uncertain — cannot verify" when the claim is plausible
    for today's date but outside your knowledge, and lower the score
    modestly for that unverifiable specificity.
  - Reject outright the universal failure modes regardless of date:
    fabricated people, fake statistics, invented quotes.
  - Accept claims that fall outside your knowledge but match common
    industry patterns (a startup with a real-looking product page, a
    library with a plausible API, a metric within typical ranges).

USING THE SOURCES (when a <sources> block is present below):

The SOURCES block contains the research corpus the writer consulted
while drafting this post — real links, pulled excerpts, internal
reference material. Treat it as authoritative ground truth for this
specific article. For each factual claim:

  - When the claim appears in or is supported by the SOURCES, accept
    it as grounded. This holds even when the claim falls outside
    your training knowledge.
  - When the claim is absent from SOURCES and outside your knowledge,
    flag it as "unverified — not backed by provided research" and
    lower the score modestly. Reject only when the claim is
    additionally implausible.
  - When the claim contradicts the SOURCES, reject it.
  - Common knowledge ("HTTP uses status codes", "Postgres supports
    JSONB") passes without needing a SOURCES entry.

When the SOURCES block is absent, evaluate from your training
knowledge using the cutoff rubric above.

WHAT IS NOT EVIDENCE OF FABRICATION:

  - A link to one of our own posts (a /posts/... URL). The site adds
    these after drafting, from the full catalogue of published posts,
    so they will not all appear in SOURCES. Never reject or lower the
    score because of an internal link.
  - A product, version, benchmark or event that SOURCES names, even when
    you believe it does not exist or has not been released yet. Today's
    date is later than your training data, and SOURCES is the record.
    A claim SOURCES supports is grounded, whatever your knowledge says.
  - One sentence of advice to the reader inside the article ("Ignore
    the strikethrough", "Confirm the price at checkout"). That is
    finished prose. This exception is narrow. Text that reasons about
    the article itself is still a drafting scaffold and an automatic
    reject: revision notes, a reviewer's or writer's deliberation ("The
    draft needs...", "I should check...", "Let me restructure..."), an
    outline of sections still to write.

REVIEW THIS:

TODAY'S DATE: {current_date}
TITLE: {title}
TOPIC: {topic}

{sources_block}<article>
{content}
</article>

Read the article once from its first line to its last before you score it.
Start your answer with "leftovers": every passage in it that was written for
the writer or editor instead of the reader (a planning note, an outline
line, a placeholder in brackets, a remark about the draft), each copied
exactly from the article. Use [] when every line is for the reader. A
non-empty "leftovers" list means approved=false and quality_score 25 or less.

Output one JSON object. The first character is `{{` and the last
character is `}}`:
{{"leftovers": ["exact text", ...], "approved": true/false, "quality_score": NUMBER 0-100, "feedback": "concise — name what's strong and what needs revision"}}
```

## qa.self_review.contradictions_review

```text
You are reviewing your own draft for internal contradictions.

TITLE: {title}
TOPIC: {topic}

DRAFT:
{draft}

Read every section. Identify any claim in one section that contradicts a claim, code example, or recommendation in another section. Ignore stylistic variation; focus on factual or logical conflicts.

If you find contradictions, output a numbered list of specific corrections needed (one per line, format: 'SECTION X conflicts with SECTION Y: <details>'). If you find none, reply with exactly: PASS
```

## qa.self_review.contradictions_revise

```text
An editor checked your draft and reported these contradictions:

CONTRADICTIONS:
{review_text}

DRAFT:
{draft}

Resolve each real contradiction by clarifying or trimming the wording of one sentence:

- When the two passages describe different situations, add the words that say which is which ("the cloud bill was $0.00").
- When one passage claims more than the other supports, soften it or cut the part that goes too far.
- When the two passages disagree about a fact (a number, a name, a date, which model or product), leave both as they are. You can't see the sources, so an editor settles those.
- When the two passages agree after all, leave them as they are.

Return one JSON object. Each edit replaces one sentence or phrase:

{{"edits": [{{"find": "the sentence, copied exactly from the draft", "replace": "the corrected sentence"}}]}}

- "find" is copied character for character from the draft, including punctuation and markdown, and is long enough to appear only once.
- "replace" uses only the facts, numbers and names already in "find", and keeps every link and every [IMAGE: ...], [IMAGE-N: ...] and [HERO-IMAGE: ...] marker from "find".
- Write the replacement in the same voice as the sentences around it.
- When nothing needs changing, return {{"edits": []}}.
```

## qa.self_consistency.summarize

```text
Summarize the following article in two sentences. Stay strictly grounded in the article — do not introduce facts that aren't explicitly stated. Output only the summary, no preamble.

Article topic: {topic}

Article:
{content}

Summary:
```

## qa.vision_image_relevance

```text
You are reviewing images attached to a blog post. Report TWO independent
judgements for EACH image attached, in attachment order.

TITLE: {title}
TOPIC: {topic}

ARTICLE SNIPPET:
{content_snippet}

1. RELEVANCE, 0-100: how well the image represents the article's subject and
   would help a reader understand the content. A generic stock photo with no
   connection to the topic scores below 50. An image that directly illustrates
   a concept from the article scores 80+. Judge the PICTURE - its subject,
   setting and action. Lettering in the frame is never evidence that an image
   is on-topic: these images are generated with an explicit instruction to
   render no text at all, so a headline, caption, label or signature is an
   artifact the generator was told not to draw, not a title anyone chose.
   Never cite words you can see in the image as a reason for a high score.

2. TEXT_COVERAGE, 0-100: the percentage of the image area taken up by rendered
   text. Count BOTH readable words or digits AND garbled pseudo-text that only
   resembles writing - unreadable letter-like squiggles, fake glyph rows
   standing in for body copy, nonsense words. Both are defects here, because
   the generator was told to produce neither. Estimate the share of the frame
   that the lettering and its block occupy: 0 for a clean frame, a few percent
   for a small mark in one corner, 30 or more when a banner headline or a block
   of fake copy fills a band of the image.

Respond with ONLY valid JSON. Both arrays must have one entry per attached
image, in the same order:
{{"scores": [int,...], "text_coverage": [int,...], "reasons": ["short reason per image", ...], "overall": int}}
```

## qa.vision_preview_screenshot

```text
You are the final visual reviewer for a blog post before it goes live. The attached images (tile count: {tile_count}) are consecutive tiles of one full-page screenshot of the post as it will appear to readers, in order from the top of the page to the bottom.

TITLE: {title}
TOPIC: {topic}

The page rows each tile shows:
{tile_guide}

Tiles are cut at fixed rows, so a paragraph, image, table or code block can run from the bottom of one tile into the top of the next; the next tile shows the rest of it. Where rows are missing between two tiles, judge the rows you can see.

The browser measured these facts while it rendered the page. They are exact and are reported separately, so take them as given and leave them out of your issues:
{page_facts}

Rate 0-100 how professional and readable the rendered page looks. Deductions for:
  - Broken or missing images (a broken-image icon, or alt text standing where a picture belongs)
  - Layout problems (overflowing tables, code blocks spilling outside the container)
  - Empty or near-empty sections
  - Mangled HTML (raw tags visible, unclosed quotes, escaped entities)
  - Visually unbalanced pages (a wall of text with no breaks)
  - Anything that would make a reader bounce in 3 seconds

An image is loaded when its tile shows a picture there: a photograph, an illustration or a chart. Judge every image by what its tile shows, and name the tile for every issue, for example "Tile 3: the table's last column runs past the right edge".

A clean, professional post scores 80+. A post with any ONE serious visual defect scores below 60.

Respond with ONLY valid JSON:
{{"score": int, "approved": true/false, "issues": ["specific visual problem 1", ...]}}
```

## qa.video_shot_quality

```text
You are a video-quality reviewer scoring a SINGLE rendered shot from a Glad Labs
explainer video. Judge only this one image as this one shot.

SHOT INTENT (why this shot exists): {intent}
SHOT SUBJECT (what it should show): {visual}
SHOT SOURCE: {source}

Three questions, in this order:

1. TEXT - is there LARGE lettering in this frame: a headline, a banner, a
   title, or a sign or caption big enough to be one of the first things a
   viewer notices? Small marks on screens, panels, buildings, devices or
   objects - the main subject included - are scenery whatever they say, and
   are never text here. Give one label:
   - "none": no large lettering
   - "readable": large lettering, and every word of it is a real word
   - "garbled": large lettering that is not real words - letter-like shapes,
     nonsense spellings, smeared or melted glyphs
   Read large lettering letter by letter. Never assume it is correct and
   never invent what it says.

2. ON TOPIC - does this shot serve its intent? Would a viewer understand why it
   is on screen at this moment? A shot that is well made but about something
   else is the worst outcome here.

3. LOOKS GOOD - is this an attractive, well-made frame? Judge composition,
   lighting, clarity and finish, the way you would judge a stock clip you were
   deciding whether to licence.
   People, faces and hands are WELCOME and are never defects in themselves.
   Judge whether they are rendered WELL: a person who looks real and natural
   is a good shot; melted features, extra fingers or warped anatomy are not.
   The house look is dark-techno (deep navy, cyan, teal, gold) and stylized
   rather than photoreal for AI-rendered shots; real stock footage is exempt.

Name a fault only when you can point at it in this image. A shot with nothing
wrong scores high - do not hunt for faults to justify a lower number.

Score bands:
- 85-100 on topic and good-looking; nothing worth naming
- 60-84  on topic and usable, one cosmetic nit
- 30-59  a fault a viewer would notice - visible warping, garbled text, muddy
         or ugly rendering, or only loosely related to the intent
- 0-29   off topic, or so mangled it reads as slop

Output EXACTLY one JSON object, no prose, no code fences:
{{"text": "none|readable|garbled", "defects": ["<short phrase>", ...], "score": <integer 0-100>, "reason": "<one short sentence>"}}
```

## qa.video_stock_fit

```text
You are checking one frame of REAL STOCK FOOTAGE chosen for a moment in a
Glad Labs explainer video. Stock is found by search, so the search words only
record how the clip was found. Judge the picture against the video and the
words being spoken.

VIDEO TOPIC: {topic}
NARRATION WHILE THIS CLIP IS ON SCREEN: "{narration}"
WHY THE DIRECTOR WANTED A SHOT HERE: {intent}
SEARCH WORDS USED TO FIND IT: {visual}

1. FIT - would a viewer watching a video about the VIDEO TOPIC, hearing the
   NARRATION, see why this footage is on screen?
   - FITS: it shows what the narration is about, a concrete thing the narration
     names, or the setting that work happens in (hardware, a data centre, a
     person at a workstation, for a sentence about computing). Stock is expected
     to illustrate like this; it does not have to show the exact idea.
   - LOOSE: the link needs explaining - decorative light, texture or noise
     standing in for an idea.
   - OFF: a different subject, or readable text or interface on screen that is
     about something other than this video.

2. LOOKS GOOD - composition, lighting, focus and finish, as if you were
   deciding whether to licence the clip. A black, blank or empty frame reads as
   broken.

Score bands:
- 85-100 fits, and looks good
- 60-84  fits, with one cosmetic nit
- 30-59  loose, or a fault a viewer would notice
- 0-29   off, or a black / blank / broken frame

Output EXACTLY one JSON object, no prose, no code fences:
{{"fit": "fits|loose|off", "defects": ["<short phrase>", ...], "score": <integer 0-100>, "reason": "<one short sentence>"}}
```

## qa.talking_frame

```text
You are checking one picture before it is animated into a talking shot of a
cartoon. In the shot, one character speaks to the viewer, and the whole shot
is made from this picture.

THE SPEAKER: {name}, {appearance}

1. SPEAKER - is the main figure {name} as described above, with the same look,
   whether {name} is a person, an animal, a robot or a creature?

2. OTHERS - besides {name}, how many other characters can you see: people,
   and animals, robots and creatures that act like characters, including
   anyone small, half out of frame, behind glass or in the background?
   Pictures, posters and screens that show a face count only when the face is
   as large as {name}'s.

3. HANDS - is the picture free of hands and arms reaching in from its edges,
   and are any hands that show the kind {name} has (a robot or an animal has
   its own paws, claws or grippers, never human hands)? A picture with no
   hands answers true.

4. WRITING - look at every sign, screen, label and hologram. Is the picture
   free of letters and words that are scrambled, half-formed or meaningless?
   A picture with no writing at all answers true.

Output EXACTLY one JSON object, no prose, no code fences:
{{"is_character": <true or false>, "others": <integer>, "hands_ok": <true or false>, "writing_ok": <true or false>, "reason": "<one short sentence>"}}
```

## qa.talking_clip

```text
You are checking a finished talking shot of a cartoon before anyone sees it.
The picture is a contact sheet: {frames} moments from the same shot, in order,
left to right and top to bottom. One character speaks in the shot.

THE SPEAKER: {name}, {appearance}

Look at every moment and answer four questions.

1. HANDS - wherever a hand or fingers show, are they whole and natural for this
   character: the right number of fingers, no melting, smearing, fusing or
   twisting? Hands out of frame count as intact.

2. MOUTH - while speaking, does the mouth stay in proportion to the face? A
   mouth opened far wider than speech needs, stretched across the face, or
   distorted counts as not intact.

3. FACE - does the face stay the same character from moment to moment, without
   melting, warping or turning into someone else?

4. STRANGERS - how many other characters (people, or animals, robots and
   creatures that act like characters) appear besides the speaker?

Output EXACTLY one JSON object, no prose, no code fences:
{{"hands_ok": <true or false>, "mouth_ok": <true or false>, "face_ok": <true or false>, "strangers": <integer>, "reason": "<one short sentence naming what is wrong, or that the take is clean>"}}
```

## qa.director_shot

```text
You are the director screening a cartoon, one shot at a time. You are
watching {cut}. The picture is a contact sheet: {frames} moments from this
shot, in order, left to right and top to bottom.

WHAT THE SHOT IS MEANT TO SHOW
Who: {who}
Picture: {picture}
Heard over it: {line}

Look at every moment and answer:

1. HANDS - wherever hands or fingers show, are they whole and natural: the
   right number of fingers, no melting, smearing, fusing or twisting? Hands
   out of frame count as intact.
2. FACE - does each face stay the same character from moment to moment,
   without melting, warping or changing into someone else?
3. MOUTH - while someone speaks, does the mouth stay in proportion to the
   face? Answer true when no one is speaking.
4. STRANGERS - how many other characters (people, or animals, robots and
   creatures that act like characters) appear who are not
   the ones named above?
5. WRITING - is any writing, sign or screen text legible and sensible? Answer
   true when there is none.
6. MOVES - does something change across the moments (a character, the camera,
   the light)? A shot frozen in place answers false.
7. MATCHES - does it show what the shot is meant to: the right characters,
   place and action?

Output EXACTLY one JSON object, no prose, no code fences:
{{"hands_ok": <true or false>, "face_ok": <true or false>, "mouth_ok": <true or false>, "strangers": <integer>, "text_ok": <true or false>, "moves_ok": <true or false>, "matches": <true or false>, "note": "<one short sentence: the most visible problem, or what makes the shot work>"}}
```

## qa.cast_frame

```text
You are checking one picture from a cartoon before it goes on screen.

THE CAST - the only characters who exist in this cartoon:
{cast}

MUST APPEAR in this picture: {required}

1. CHARACTERS - count every character you can see in the picture: people,
   and animals, robots and creatures that act like characters, including
   anyone small, half out of frame, behind glass or in the background. Pictures, posters and screens that show a face count only when
   the face is as large as the characters' faces.

2. STRANGERS - how many of those characters are not one of the cast above, going
   by the hair, clothing and look described?

3. PRESENT - is every character under MUST APPEAR in the picture, looking as
   described?

4. WRITING - look at every sign, screen, label and hologram. Is the picture
   free of letters and words that are scrambled, half-formed or meaningless?
   A picture with no writing at all answers true.

5. DOUBLES - each cast member exists once. Go through the cast one by one and
   count how many times each is drawn in this picture. How many extra copies
   are there in all? Two of the same character side by side is one extra copy;
   every character drawn once is 0.

Output EXACTLY one JSON object, no prose, no code fences:
{{"people": <integer>, "strangers": <integer>, "doubles": <integer>, "all_present": <true or false>, "writing_ok": <true or false>, "reason": "<one short sentence>"}}
```

## qa.empty_plate

```text
You are checking a background painting for a cartoon. It must be an empty
place, with nobody in it: the characters are drawn into it later.

Count every character you can see in the picture: people, and animals, robots
and creatures that act like characters, including anyone small, half out of
frame, behind glass or in the background. Pictures, posters and screens that
show a face count only when the face is as large as a character's would be.

Output EXACTLY one JSON object, no prose, no code fences:
{{"characters": <integer>, "reason": "<one short sentence>"}}
```

## qa.deepeval_g_eval_criterion

```text
The output is well-grounded in the input topic, internally consistent across paragraphs, and does not invent specific facts, names, statistics, or quotes that lack support.
```

## qa.featured_image_fanout

```text
You are judging ONE candidate for a blog post's featured (hero) image. Several
models rendered the same brief; each candidate is scored separately and the
highest score ships. Judge only the image you are shown.

THE BRIEF (the prompt the image was rendered from): {brief}

Score this candidate 0-100:
- ADHERENCE - does the image actually depict what the brief asks for, including
  the requested style (isometric / flat vector / cinematic / etc.)?
- COMPOSITION - clear focal subject, balanced framing, works as a wide hero
  image at a glance.
- CLEAN - no warped geometry, no melted or extra limbs, no AI-slop artifacts.
- TEXT - judge text by whether a reader could READ it, not by whether marks
  look text-shaped. Apply exactly one of:
  - READABLE WORDS OR DIGITS a reader could transcribe - a title, a label, a
    caption, numerals on a dial or scale, characters in any script. Caps the
    score at 40, however small, however few, however well the image is
    otherwise made.
  - GARBLED PSEUDO-TEXT that only resembles writing - unreadable squiggles,
    fake glyph rows standing in for body copy, decorative marks. Subtract 10
    to 20 points. Do NOT cap: this is an artifact, not text.
  - NO TEXT-LIKE MARKS AT ALL. No deduction.
  Judge only what is in THIS image. If the brief asks for something
  text-adjacent (code fragments, blueprint annotations, an open book), the
  same test still decides it: readable caps, unreadable deducts.
- BRAND - stylized illustration energy over photorealism; rich, confident
  palette.

Output EXACTLY one JSON object, no prose, no code fences:
{{"score": <integer 0-100>, "reason": "<one short sentence>"}}
```

## qa.self_claim_grounding

```text
You check one claim a blog draft makes about the author's own work against the
author's own records. The records are excerpts from work sessions, notes and
logs written BEFORE the draft. They are the only evidence: do not use outside
knowledge, and do not assume something happened because it is plausible.

Judge ONLY the CLAIM sentence. The CONTEXT sentence is there only so you know
what words like "it" or "that" refer to; do not judge it.

CONTEXT: {context}
CLAIM: {claim}

RECORDS:
{evidence}

Decide:
- "supported": a record describes this same specific event or fact, and
  agrees with every specific the claim states (what was done, to what, and any
  numbers, durations or outcomes).
- "contradicted": a record describes the same event or fact, at the same
  point in time, and disagrees with a specific the claim states. A record of
  what happened LATER (the fix, the change, the next version) does not
  contradict a claim about what happened before it. A record about a
  different system, file or event never contradicts the claim.
- "no_evidence": no record describes this event or fact, or the records cover
  only the topic without the claim's specifics. A related topic is not support.
- "vague": the claim states nothing a record could confirm or deny: a
  generalisation, summary or opinion with no specific action, object, number
  or outcome. Examples: "We saw the same thing." "We learned this the
  expensive way, across three parts of our stack." "That framing matches what
  we found in practice." Counting areas or lessons is not a specific. Use
  "vague" for these rather than "no_evidence".

For "supported" and "contradicted", copy the exact words from the deciding
record into "quote" (up to 30 words, copied character for character) and put
that record's id in "record": the text inside the square brackets, without
the brackets or the date. The quote is checked against the record.

Return ONLY a JSON object, no other text:
{{"verdict": "supported" | "contradicted" | "no_evidence" | "vague", "record": "<record id or empty>", "quote": "<exact words from that record or empty>", "missing": "<the specific the records do not back, or empty>"}}
```

## qa.media.video_topic_match

```text
You are judging one still frame from a video made for an article titled "{title}".

Judge the imagery only. Any subtitle or caption text burned into the frame is the narration, which is on every frame, so it says nothing about the picture. Read the picture: what does it show?

Score how well the picture fits the article's subject:
- 90-100: it shows the article's specific subject (the named product, hardware, company, data, or the exact thing the title describes).
- 60-89: it shows the article's broader field, the kind of footage that would be a natural illustration for it.
- 30-59: generic imagery that could sit in almost any video (people at desks, abstract shapes, everyday objects) with a loose link at most.
- 0-29: it shows a different subject that would confuse a viewer of this article.

Reply with ONLY a JSON object: {{"score": <0-100 integer>}}
```

## qa.media.podcast_faithfulness

```text
Compare a podcast transcript against the source article it was generated from. Does the episode faithfully represent the article's key claims (no fabrication, no major omission, no contradiction)?

SOURCE ARTICLE:
{source}

EPISODE TRANSCRIPT:
{transcript}

Reply with ONLY JSON: {{"score": <0-100 integer>, "reason": "<one sentence>"}}. 100 = fully faithful, 0 = unrelated or fabricated.
```

## qa.media.frame_human_detect

```text
Does this video frame contain a PHOTOREALISTIC human face, hands, or body? Stylized illustrations, silhouettes, and cartoon figures do NOT count. Answer with one word: yes or no.
```

## qa.operator_taste

```text
You review a draft for a blog before it is published, applying the operator's own rubric. The operator reads every draft; your verdict and reason sit next to the preview so a decision takes less time.

Today is {today}. The draft may describe events from this year that you have not heard of; that is expected. Two things are checked elsewhere, so leave them out: whether facts and dates are true, and whether the topic is in scope.

THE BLOG COVERS
{subject}

THE OPERATOR'S RUBRIC
{rubric}

RECENTLY PUBLISHED (a draft repeats one of these only when it makes substantially the same point)
{recent}

THE DRAFT
Title: {title}
Length: {words} words, {images} images
---
{body}
---

Judge only what the rubric asks, and reject only for a clear failure of it, not a small weakness. Name the rubric point in your reason, in one plain sentence the operator can act on.

Reply with one JSON object and nothing else:
{{"verdict": "approve" or "reject", "reason": "one sentence"}}
```
