# Anti-hallucination checks

**Last Updated:** 2026-12-26

A language model will invent people, statistics, sources and experience. Every
article passes three layers before you see it, cheapest first:

1. **The prompt** tells the writer to use only facts from its research.
2. **Fixed rules** (`content_validator.py`) catch invented names, fake quotes,
   leftover placeholders and cut-off text. No model is involved.
3. **Separate checks** read the finished draft: a second model, a dead-link check,
   a number check and others.

You still approve every article, unless you turn on auto-publish for a niche.

## The checks

They run in this order after the images are made. Each is one step (`qa.*`) in the
[content pipeline](multi-agent-pipeline.md). "Blocks" is the setting on a new install.

| Check                  | The question it asks                                                            | How          | Blocks |
| ---------------------- | ------------------------------------------------------------------------------- | ------------ | ------ |
| `programmatic`         | Does the text break a fixed rule?                                               | Rules        | Yes    |
| `critic`               | Is it accurate, coherent and finished?                                          | Model        | Yes    |
| `deepeval`             | Three scores: invented brand claims, overall soundness, support in the research | Rules, model | No     |
| `ragas`                | Do the claims match the research?                                               | Model        | No     |
| `vision`               | Do the images fit, and does the page look right?                                | Model        | No     |
| `topic_delivery`       | Does the article deliver what its topic promised?                               | Model        | No     |
| `citations`            | Do the links work?                                                              | Web request  | No     |
| `numeric_fidelity`     | Is each sourced number in the research?                                         | Arithmetic   | No     |
| `unlinked_attribution` | Does it name a source without linking it?                                       | Rules        | Yes    |
| `person_mention`       | Are the people it names described correctly?                                    | Model        | No     |
| `consistency`          | Does it contradict itself?                                                      | Model        | No     |
| `self_consistency`     | Does the model give the same answer when asked again?                           | Embeddings   | No     |
| `content_originality`  | Is any part nearly a copy of one of our posts?                                  | Embeddings   | No     |
| `title_coherence`      | Does the title describe the article?                                            | Model        | No     |
| `self_claim`           | Are its claims about our own system true?                                       | Records      | Yes    |
| `freshness`            | Is a news piece already out of date?                                            | Dates        | Yes    |
| `web_factcheck`        | Can product and spec claims be found on the web?                                | Web search   | No     |

`qa.aggregate` then combines the results.

See what blocks on your install with `poindexter qa-gates list`. The settings live in
the [`qa_gates` table](services/qa_gates_db.md):

- `enabled`: off means the check doesn't run at all.
- `required_to_pass`: on means it can block an article. Off means it only reports.

A few checks also have their own switch, such as `ragas_enabled`.

Three older checks no longer run, because no pipeline step calls them:
`guardrails_brand` **(RETIRED)**, `guardrails_competitor` **(RETIRED)** and
`url_verifier` **(RETIRED)**. Other checks cover the first and last. Turning their
settings on does nothing; bringing one back means adding a step.

## How the decision is made

An article passes when both are true:

1. **No blocking check failed it.**
2. **Its score is at least `qa_final_score_threshold`** (80). The score is the weighted
   average of the blocking checks only.

Reporting-only checks don't change the score or the decision. They were averaged in
until June 2026, and rejected good articles without any check having failed them.

A blocking check has three possible answers:

| Answer           | Example                 | Effect                                                        |
| ---------------- | ----------------------- | ------------------------------------------------------------- |
| A verdict        | "Two dead links"        | Passes or fails the article                                   |
| Nothing to judge | No links in the article | Counts as passed, and is left out of the score                |
| Could not run    | The model timed out     | Tried once more, then the article fails and a warning is sent |

### When an article fails

`qa.rewrite` revises it using the failed checks' comments, and every check runs again.
This happens at most `qa_rewrite_max_attempts` times (2), and the best-scoring version is
kept. Problems a rewrite can't fix skip this step: images, dead links, stale news, a
missing check, or text that was cut off.

If it still fails, `qa_flag_instead_of_reject` decides:

- **On (the default):** it goes to your review queue marked as flagged, with the reasons.
  A flagged article is never published automatically.
- **Off:** it is rejected.

One exception: if the only failure is a known-wrong-fact rule and `web_factcheck`
confirms the fact, the article passes. New products often look wrong to an old rule.

### Where to look

- `poindexter pipeline qa <task>` shows every check's score and comment.
- The [QA Rails board](http://localhost:3000/d/qa-rails) shows how often each check
  objects. "Shipped over an advisory objection" lists articles that passed although a
  reporting-only check scored them under 80. Use it to decide which checks should block.
- A check that stops working raises a `qa_rail_degraded` finding.

## The fixed rules

Each rule is **critical** (the article fails) or a **warning** (points off). More than
`content_validator_warning_reject_threshold` warnings of one kind (5) become critical.
`poindexter validators list` shows every rule; `validators disable <rule>` turns one off,
and `validators set-niches` limits it to some niches. How serious a rule is, is fixed in
code, and its limits are settings. Settings and internals are in
[Content validator](services/content_validator.md).

| Catches                   | Critical                                                                                                 | Warning                                                                                                                                                                                    |
| ------------------------- | -------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Invented facts            | `fake_person`, `fake_stat`, `fake_quote`, `fabricated_experience`, `company_claim`                       | `hallucinated_reference`, `anonymous_authority`                                                                                                                                            |
| Bad sources               | `hallucinated_link`, `placeholder_citation`                                                              | `unlinked_citation`, `citation_artifact`, `orphaned_attribution`                                                                                                                           |
| Leftovers from the writer | `prompt_leak`, `planning_dump`, `leaked_planning_scaffold`, `reasoning_token_leak`, `json_envelope_leak` | `leaked_image_prompt`, `leaked_path_token`, `internal_path_leak`                                                                                                                           |
| Unfinished text           | `truncated_content`, `truncated_at_heading`, `unresolved_placeholder`, `image_placeholder`               |                                                                                                                                                                                            |
| Weak style                |                                                                                                          | `filler_phrase`, `filler_intro`, `banned_header`, `banned_transition_opener`, `buzzword_density`, `title_diversity`, `late_acronym_expansion`, `code_block_density`, `brand_contradiction` |

`known_wrong_fact` rules come from the `fact_overrides` table, and each row sets its own
severity. `unlinked_citation` and `hallucinated_reference` never become critical, since a
pattern can't tell an invented source from an ordinary phrase.

## What still slips through

- **Wrong facts that sound right.** The web check confirms that the words appear
  together somewhere, not that the claim is true.
- **A sound argument built on a false start.** The consistency check looks for
  contradictions, not truth.
- **Invented package names that look real.**
- **Short lists.** `topic_delivery` can't count. Given a "Top 12" article cut to four
  entries, it still passed it in most tries (2026-12-26).
- **Taste.** See [the advisory taste review](#the-advisory-taste-review-2026-10-17).

The rest of this page explains why the rules are as they are, with what was measured.

## Notes on single checks

### `content_originality`: copying ourselves

The writer is given our closest published posts as background, so it can end up
paraphrasing them. In June 2026 four posts opened with the same sentence. The check
splits the draft into chunks, compares each with every published post, and scores the
closest match. `content_originality_max_similarity` (0.83) is the limit.

A draft at the limit scores exactly the pass mark, so a score under 80 always means "too
similar". Until 2026-12-26 the score was `(1 - similarity) x 100`. Two posts about the
same field are usually 0.7 to 0.8 similar, so original drafts scored about 20 and the
board counted an objection on every run. Scores from before that date use the old scale.

`content_originality_excluded_series` names the series that may repeat their opening,
such as the daily build log. Recalibrate with
`scripts/calibrate_content_originality_threshold.py` before letting this check block.

### `title_coherence`: the title must fit

A model reads the opening and the headings and says whether the title describes them. An
embedding comparison was tried first and couldn't do it: the worst title we had (0.629)
scored closer to its article than the average good one (0.612). It uses a local model,
never the paid writer.

### `self_claim`: what we say about ourselves

Research can't confirm a claim about our own system, so this check compares those claims
with our own records (poindexter#1007). The first six layers apply when a draft names our
product (`qa_self_claim_product_names`, `site_name`) or says "we" about a system. Another
product's version numbers are left alone.

| Layer | Claim                                      | Compared with                                              |
| ----- | ------------------------------------------ | ---------------------------------------------------------- |
| 1     | Our version number                         | The running `pyproject.toml`                               |
| 2     | A quality score ("a Q of 85")              | Real scores in `pipeline_tasks`, within 1 point            |
| 3     | A setting name in backticks                | `app_settings`                                             |
| 4     | A file path                                | The files on disk                                          |
| 5     | Something we run or use ("we also run X")  | The operating record (`services/operating_record.py`)      |
| 6     | Our hardware ("a 5090 with 128 GB of RAM") | The machine's memory, `operating_record_gpus`, `gpu_model` |

The operating record holds `qa_self_claim_known_components`, our product names, every
plugin with settings, and the models used in the last 90 days. "We built X" isn't checked,
because no record lists our features. A claim the records can't settle is skipped, never
guessed.

Layers 5 and 6 came from drafts that scored 95 to 97: one said we "also run Jettison",
another gave this PC twice its real memory. The check has blocked since 2026-09-15.

**Layers 7 and 8** cover claims no record can settle. Layer 7 fails first-person family and
childhood stories unless you declared the facts in `qa_self_claim_founder_facts`. Layer 8
checks claims that we ran an experiment or benchmark.

**Layer 9, record grounding (2026-10-09), is the only one that uses a model.**
An invented anecdote ("we moved the library to a slower PCIe 4 drive and
noticed nothing") has no structured record to check, so
`services/self_claim_grounding.py` searches the records of what we actually
did: work sessions, memory notes and issues, never published posts, and only
records written before the check. It extracts first-person event sentences
whose verb belongs to us ("we moved", "our topic source ran", not "the team
shipped… a pattern we keep running into"), skips disclaimers, asides and
sentences that link to our own posts, and finds candidate records by vector
search fused with a keyword pass weighted toward numbers, product names and
code tokens. A judge (`qa_self_claim_grounding_model`, else
`pipeline_critic_model`) answers supported / contradicted / no_evidence /
vague, and code checks it: a decisive verdict must quote words that exist in a
record it was shown, and a "contradicted" quote must share at least three
content words with the claim. `qa_self_claim_grounding_mode` is `note` by
default: unbacked claims are listed in the review feedback for the reviewer,
and the score and gate are untouched. On 2026-10-09 it caught 4 of 4 invented
anecdotes and passed 4 of 4 true ones in a labelled draft, and flagged 3 of the
20 newest published posts (14 of 20 before the precision pass), every one a
true claim it could not find. That is why it is a note, not a score. Measure
any change with `scripts/eval_self_claim_grounding.py` first.

### `freshness`: old news

In September 2026 a reaction to a six-day-old paper was still in the review queue saying
"this week". No other check knows what day it is.

If the draft uses words like "yesterday", "this week" or "just announced", this check
takes the newest dated source in its research (or the day the task was created) and fails
the draft when that is more than `qa_freshness_max_age_days` (5) old. A rewrite can't fix
it: publish the article today or drop it. Drafts without such words have nothing to judge.
`qa_freshness_enabled` turns the check off.

**The news-source signal is inactive.** `qa_freshness_news_sources` was meant to apply the
same limit to any topic from a news feed, but the writer step overwrites the field that
records where a topic came from. Don't simply reconnect it. Replayed over the 132 articles
from the last 150 days (2026-12-26), it would have failed 14 more, and 8 of those were
published. Seven of the 8 were how-to guides from search suggestions, with old but valid sources.

### `vision`: images and the rendered page

This check has two parts, and both report under `vision_gate`:

- **Image relevance** scores the main image and up to `qa_vision_max_images` in all
  against the text.
- **The rendered page** draws the draft with the same code as the preview page, takes
  screenshots and looks for broken layout. It never fetches the preview link, which
  doesn't exist yet at that point. See [Preview links](preview-links.md).

### The judge could not read a 13,000 px screenshot

A leg that renders is not yet a leg that _sees_. The judge's image encoder reads at
most 4.19 megapixels per image (Ollama 0.32.1 → llama.cpp, `image_max_pixels:
4194304`), so a 1280×13141 draft screenshot reached it at 0.47 scale: 16 px body text
arrived 7-8 px tall. It failed in both directions, and both are measured:

- **False objections.** On that draft (`3ceda1c0`) the unmodified leg flagged 12 of 20
  runs (score 75, `approved: false`) with claims the DOM disproves: a "placeholder"
  hero with a made-up filename, "missing images" under sections whose 720×720 images
  had loaded, the banner `IN_PROGRESS | Q: 82` read back as `TL_PROJECTS | 0:30`. The
  four shorter clean drafts drew 0 objections in 80 runs, so the noise tracks page height.
- **Missed defects.** Injecting one known defect into real pages and running each
  10 times (3 drafts × 10), the unmodified leg objected to a dead hero image in 13% of
  runs, a dead inline image 13%, literal `&lt;details&gt;` / `**bold**` text 20%, four
  empty headings in a row 27%, an overflowing table 63%, a page with no CSS 63%.

An advisory rail that both invents complaints and misses real ones puts noise on
exactly the instruments that decide whether `vision_gate` can graduate ("shipped over
an advisory objection", per-rail objection rate). The leg now shows the judge
viewport-sized tiles at native scale, in one call, with the page rows each covers:
[What the judge is shown](preview-links.md#what-the-judge-is-shown) has the design,
the measurements and the limits.

Tiles cured the invented complaints (12 of 100 clean-page runs objected before, 1 of
100 after; the evidence draft 12 of 20 → 0 of 20) and not the misses. A dead image is
a 16 px icon and a line of alt text, and the judge read it as a caption in every real
case, under five different prompts; a prompt that told it to hunt found "problems" on
every clean page instead. So the browser reports what it can measure and the leg
enforces it ([Measured facts](preview-links.md#measured-facts-not-the-judges-eyes)):
any `<img>` that did not load, and any horizontal overflow, becomes the first issue of
the review, caps the score under the pass line and un-approves it, whatever the judge
said. On the eight real drafts whose screenshot URLs now 404 the unmodified leg
objected in 1 of 80 runs and the new one in 80 of 80; injected dead images and a wide
table went from 13-63% to 100%. What the browser does not measure (leaked markup,
empty sections) still rests on a judge that did not object to any of 35 such pages, so
those stay with `qa.programmatic` and the text rails. The full tables are in
[Results](preview-links.md#results-before-and-after). Two related defects are fixed with it. Ollama
silently drops every second image of a multi-image message, so `LiteLLMProvider` now
sends one image per message over `/api/chat` (the same bug poindexter#1078 worked
around per call). And the worker image rendered the page in monospace, 21% taller
than a phone draws it, because JetBrains Mono had captured the generic font families.
`test_preview_screenshot.py`, `test_vision_image_budget.py`,
`test_litellm_multi_image_route.py` and `test_worker_generic_fonts.py` pin them.

### Before you make `vision_gate` block (#563)

Wiring the rail was necessary but not sufficient: when `vision_gate` was first
flipped to `required_to_pass=true` it rejected **100%** of posts. Three
independent defects stacked, each only fatal once the gate was load-bearing:

1. **WebP is undecodable by the vision model.** image-gen inline images are stored
   as WebP on R2 (`r2_upload_service` converts PNG/JPEG → WebP for the web), but
   `qwen3-vl` (via Ollama) cannot decode WebP — it receives no image and returns
   an empty / "no image" verdict. `_check_image_relevance` now normalizes every
   downloaded image to JPEG in-memory (`_normalize_image_for_vision`; Pillow,
   leaving the published WebP untouched). JPEG/PNG pass through unchanged.
2. **The `<think>` trace truncated the JSON verdict.** `qwen3-vl` emits a long
   reasoning trace even with `think=False`, and it shares the `num_predict`
   budget with the answer — at 400 the JSON (`{"scores":…,"overall":…}`) got cut
   off and the rail returned `None`. Budget is now the DB-tunable
   `qa_vision_num_predict` (default 1024).
3. **A vacuous run failed closed.** When neither leg produced a review,
   `qa.vision` returned `{}` — which the `qa.aggregate` vacuous-pass guard
   correctly reads as "required rail absent → reject". It now emits a
   **deliberate, advisory, non-vetoing** review instead (`reviewer=image_relevance`,
   which aliases to `vision_gate`): a _pass by vacuity_ when there are genuinely
   no inline images, or a _fail-open pass + operator page_ when images were
   present but the model couldn't assess them (operator policy:
   keep the pipeline moving, alert to fix the model — vision is 1 of 17 rails).
   Advisory means it satisfies the required-gate presence check without vetoing
   or feeding a fabricated score into the weighted mean.

A latent fourth bug: `rendered_preview` was missing from `_REVIEWER_TO_GATE`, so
a preview-only review didn't satisfy `vision_gate`; it now aliases there too
(both vision legs share the `vision_gate` row). `test_qa_vision_atom.py`,
`test_vision_image_normalization.py`, and `test_qa_gates_db_writer.py` pin all four.

### The rail scored subject relevance and credited text garbage as a title

`image_relevance` asks one question — does this picture match the article? — and
that question is **blind to rendered-text garbage**, which is the dominant
failure mode of the local diffusion models. Task `243f3123-711387d7`
(2026-09-23, hero for "Beyond Arrival: Why Shipping Isn't the Same as Impact")
is the case: the composition was genuinely on-concept — a figure on a broken
bridge, a trophy across the gap — but roughly the **top 40% of the frame** was a
giant nonsense headline reading `TÝMENEITUR`, with four more blocks of fake-text
noise elsewhere. The rail scored it **95**, and its own feedback cited the
gibberish as _"its title 'TÝMENEITUR'"_. The judge did not merely miss the
defect; it read unintended lettering as **evidence the image was well composed**.

The image is unusable, and it is unusable by construction rather than by taste:
the image negative prompt already carries `text, words, letters, numbers,
watermark, signature, logo`, so **any** legible — or legible-shaped — mark in a
generated illustration is something the generator was told not to draw. There is
no such thing as text the artist chose here.

So the rail now asks for two independent numbers per image. The
`qa.vision_image_relevance` prompt returns `scores` as before, plus a
`text_coverage` array: the share of the frame taken up by rendered text,
counting **both** readable words/digits and garbled pseudo-text (fake glyph
rows, unreadable squiggles standing in for copy — both are defects, because
neither was asked for). The prompt also tells the judge explicitly never to cite
words it can see in the image as a reason for a high relevance score.

`text_coverage_penalty()` converts that estimate into points subtracted from
**that image's own** relevance score, on a linear ramp between two DB-tunable
thresholds — the penalty is proportional on purpose, so a stray glyph in a
corner cannot tank an otherwise good illustration:

| Setting                              | Default | Meaning                                                                               |
| ------------------------------------ | ------- | ------------------------------------------------------------------------------------- |
| `qa_vision_text_ignore_coverage_pct` | `5`     | At or below this share, no deduction — a small artifact nobody sees at hero size.     |
| `qa_vision_text_full_penalty_pct`    | `40`    | At or above this share, the full deduction — a headline band or a block of fake copy. |
| `qa_vision_text_penalty_max`         | `60`    | The full deduction, in points.                                                        |

At the defaults the `TÝMENEITUR` hero takes the full 60 off its 95 and scores
**35**, under `qa_vision_pass_threshold` (60), so the rail fails it. A 3%-of-frame
smudge on a 92 stays a 92. Three details that are load-bearing:

- **Per-image, not smeared.** The penalty is applied to each image's own score
  before the average, and the original array index is carried alongside each
  score — dropping a non-numeric entry without remembering where it sat would
  shift every later image's deduction onto the wrong picture.
- **The model's `overall` cannot rescue a penalised image.** `overall` is formed
  from the same text-blind reading, so it is clamped to the penalised average.
  Text can only lower the verdict; a judge that was already harsher keeps its own.
- **A missing signal is not a clean frame.** If the response parses but carries
  no `text_coverage` array, nothing is deducted (no penalty is invented from an
  absent reading) — and a `vision_text_signal_missing` finding fires, because the
  rail silently reverting to relevance-only behind a green 95 is exactly the
  blind spot this closes. Delivery: Discord, 1440-minute cooldown (it is a
  prompt/model regression, not a per-post event).

The fail-open contract is unchanged: a judge that cannot be parsed at all still
returns `None` — no review, no fabricated verdict — which `qa.vision` turns into
a `vision_scorer_unavailable` finding. `vision_gate` stays advisory; this is a
scoring-accuracy fix, not a gating change. Pinned by
`test_vision_text_penalty.py`.

### Named sources without a link (#765)

The writer is told to cite the research corpus inline as markdown links but
does so **inconsistently** — naming a source in prose while dropping its URL
("as noted by M. Huzaifa Rizwan…", "GetMaxim points out…", "(Ai Insights)") even
as it links others correctly in the same post. Nothing in Layers 2–3 catches
this: `citation_verifier` (`qa.citations`) only HTTP-HEAD-checks URLs that
_already exist_ (a missing link is invisible to it), the `unlinked_citation`
validator rule is defanged + misses these phrasings, and the LLM critic reads
right past them. Because the corpus (name→URL) is still in `state['research_context']`
at draft time, the fix is a deterministic lookup, not a guess:

- **`content.reconcile_citations`** (repair, after the writer block, before
  `quality_evaluation`/`qa.*`): parses the corpus back out of `research_context`,
  then at every _attribution site_ whose named subject matches a corpus source by
  its distinctive **domain handle** (`getmaxim.ai` → "GetMaxim"), wraps the
  subject in a markdown link to that source's URL. Matching is tied to attribution
  grammar (a verb/preposition frame) — prose outside attribution sites is never
  touched, so a corpus domain like `python.org` can't turn every "python" into a
  link. High precision by construction; the inserted links then flow through
  `qa.citations`' dead-link check. Gated by `citation_reconcile_enabled` (default
  on). The pure matching core is `modules/content/atoms/_citation_match.py`.
  - **Verb frame (scan-1).** The subject-first site ("Keychron describes…",
    "GetMaxim points out…") recognises a **broader verb set for repair than for
    the advisory flag** below. "describes" & co. are common in plain prose
    ("Section 2 describes…", "Apple describes…"), so the advisory scan omits them
    to avoid over-flagging; the repair scan can afford them because it only ever
    links behind the **domain gate** — a broader verb widens the candidate set
    without risking a bad link ("Section" grounds to no corpus domain, so it's
    never linked). This mirrors the match-side asymmetry: repair is strict on
    MATCH, so it can be loose on FRAME; advisory is loose on match, so it stays
    strict on frame. The seam is `find_attributions(…, repair=True)`, broadening
    the conservative `_SUBJECT_VERBS` with `_REPAIR_EXTRA_VERBS`.
  - **What gets removed first (2026-12-28).** `scrub_fabricated_links` runs
    before this repair, in the writer and again in `content.normalize_draft`. It
    keeps a link whose URL is in the writer's research, on any domain, and
    otherwise falls back to the trusted-host list (`trusted_source_domains`, or
    about 26 built-in sites). Before, only the host list decided. Over the 257
    articles since July that is 1,227 outside links: 1,193 came from the
    research and 984 of those were removed. The repair put back the ones whose
    sentence named the source, so about 7 in 10 were linked again by
    publication; the rest reached the critic as unlinked claims. The research
    now also includes what the revise loop looked up (`FOUND WHILE REVISING:`).
  - **Our own posts, and code (2026-12-29).** Both callers of
    `scrub_fabricated_links` pass `site_config`, so it knows the site's domain,
    and a slug is real when any published post has it. Before that, every
    absolute link to our own posts was removed: the writer is handed them as
    `{site_url}/posts/<slug>`. A URL inside a code fence or inline code is part
    of a command and is never removed.
  - **Re-point pass (scan-3, same atom).** The writer also fabricates citations
    the other way: it wraps a brand in a markdown link to that brand's _own_
    domain but invents the **path** — a 404 the host-only `scrub_fabricated_links`
    keeps (the host is trusted) and that `qa.citations` then counts dead.
    `repoint_fabricated_citations` swaps the fabricated href for the corpus
    source's real URL when, and only when: (1) the link URL's registrable domain
    is **not** a multi-tenant platform, (2) exactly **one** corpus source sits on
    that domain (unambiguous target), (3) the link text names that brand by
    domain handle, and (4) the URL isn't already the corpus URL. The
    multi-tenant denylist (`DEFAULT_MULTITENANT_HOSTS`, override
    `citation_repoint_multitenant_hosts`) is load-bearing: on `github.com` /
    `arxiv.org` / `dev.to` a _different path is different content_ (a different
    repo/paper/article), so re-pointing there would silently mis-cite — the exact
    "a wrong auto-link is worse than a missing one" regression this machinery
    forbids. Gated by `citation_repoint_enabled` (default on). **Scope, measured:**
    real dead trusted-domain citations are dominated by fabricated links on those
    multi-tenant platforms _with no corpus source to re-point to_ (e.g. an
    invented `dev.to/<handle>/<slug>` article); those are out of reach of any
    deterministic same-domain repair and stay **advisory** under `qa.citations`.
    The durable lever for them is writer-prompt discipline (cite only
    corpus-provided URLs), not broader matching here.

- **`content.llm_reconcile_citations`** (grounded-LLM repair tail, right after
  `content.reconcile_citations`, before `quality_evaluation`/`qa.*`): the LLM
  half of the repair pair. It sees only the RESIDUAL the deterministic grammar
  couldn't frame-match — the case that motivated it was _"into what Full Brim
  Safety calls low-power mode"_, where the multi-word brand didn't collapse to
  its `fullbrimsafety.com` domain and no verb frame matched "calls". It asks a
  structured-extraction model for `{text, url}` link pairs + an `ungrounded` name
  list, then follows the **"LLM proposes, deterministic code verifies + applies"**
  rule: a proposed link is applied ONLY when its `url` is verbatim a corpus URL
  (no hallucinated targets) **and** its `text` occurs verbatim in the draft
  outside an existing link (no prose mangling, idempotent) — the LLM never edits
  prose. The `ungrounded` list is surfaced as an `unlinked_named_sources` finding
  **and** an advisory `citation_grounding` review, never used to mutate the body.
  Cost-gated (`candidate_corpus_sources` skips the LLM call when nothing is
  plausibly unlinked) and fail-open on every error (the deterministic pass
  already ran, so this is a pure enhancement). The review is **advisory by
  construction**: it emits only on a detection, so a _required_ gate would trip
  `qa.aggregate`'s vacuous-pass guard and hard-reject every clean post — the
  seeded `qa_gates.citation_grounding` row (`required_to_pass=false`, exec-order 165) exists for run-counter telemetry + `/d/qa-rails` visibility, not
  graduation. Gated by `citation_reconcile_llm_enabled` (default on); model pin
  `citation_reconcile_llm_model` (empty → `structured_extraction_model`).

- **`qa.unlinked_attribution`** (hard gate since 2026-09-15, after `qa.citations`): sees the
  RESIDUAL — attribution subjects that match no corpus source and aren't already
  linked (author names / unknown brands / phantom "pieces" a deterministic linker
  can't safely repair). It scores that density (gentle penalty, floored) and lists
  the offenders in its feedback (→ `qa_feedback` + the QA Rails dashboard). Born
  advisory (poindexter#765); **graduated to `required_to_pass=true`** by migration
  `20260915_013131` after the 2026-09-14 queue review found three phantom sources at
  QA 97 that the frames could not see — "the VRLA Tech piece", "the AiCybr
  writeup", "according to the breakdown at Tutorials Point" — plus an unlinked real
  one ("per a recent LinkedIn analysis"). The frames now cover `per <X> <noun>`,
  `the <X> <noun>` and `a <noun> from/by/at/in <X>`, with topic acronyms (AI, GPU,
  LLM…) stopworded so they never read as sources. A hit vetoes; the rescue cycle
  can link or drop the phrase before the terminal reject; the poindexter#454 lever
  demotes it back to advisory without a deploy. Returns nothing when there's no
  corpus (real-vs-fabricated is then `content.llm_reconcile_citations`' job).

`test_citation_match.py` (matching core),
`test_citation_atoms.py` (both atoms), and `test_canonical_blog_spec.py`
(wiring) pin it.

### Placeholder citations (#766)

A related but distinct failure: glm-4.7, told to "cite the SOURCES / internal
snippets **inline as markdown links**", invents a _placeholder_ citation when it
has a claim but no real URL — a bracketed label echoing the prompt's own
vocabulary (`[INTERNAL SNIPPET]`), a bare `` `source` `` tag, or a markdown link
whose href is a placeholder word (`[the analysis](internal_context_link)`,
`[x](url)`). These are draft artifacts, not real attributions, so the #765
reconciler (which links _named_ sources to corpus URLs) doesn't touch them, and
the advisory rails let them through: the `unlinked_citation` /
`citation_artifact` validator rules are `warning`-level (they only veto once a
per-category count threshold is exceeded), the dead-link check only validates
`http(s)://` hrefs so a `(internal_context_link)` target slips past, and the LLM
critic flags them in prose but scores above the gate. A 2026-06-11 niche rerun
shipped `[INTERNAL SNIPPET]` repeatedly plus a dead `(internal_context_link)` to
preview this way.

Two layers close it:

- **`placeholder_citation`** (programmatic, `content_validator.py`): a
  **critical** rule (so it bypasses the warning-promotion threshold and
  hard-rejects on the first match at `qa.programmatic`). Patterns:
  `[INTERNAL SNIPPET(S)]` / `[INTERNAL SOURCE(S)]` (the `internal` prefix is
  required so the bare word "snippet" as legitimate link text never fires),
  `[citation needed]`, and markdown links whose href is a placeholder word
  (`url` / `link` / `source` / `citation` / `internal[_ ]context[_ ]link` / …).
  Scanned over **code-span-blanked** text so a markdown tutorial showing
  `[text](url)` as an example doesn't false-positive. Zero-false-positive by
  construction — no reader-facing prose contains these tokens.

- **Writer-prompt tightening** (`modules/content/atoms/two_pass_writer.py::_draft_node`): the
  base + SOURCES instructions now state that `[EXTERNAL_NEEDED: …]` is the ONLY
  permitted placeholder and that an ungroundable claim must be written plainly
  **with no citation marker** — reducing the emission rate at the source while
  the hard-gate guarantees none reach preview.

`test_content_validator.py::TestPlaceholderCitation` pins the catches and the
false-positive guards.

## Notes on judging

### A check that didn't run must not score (2026-07)

`self_consistency` and the three DeepEval checks returned a perfect score when they were
skipped. One was broken for about seven days and reported 100 the whole time
(poindexter#875, #876). A skipped check now adds nothing to the result and raises
`qa_rail_degraded`. For a new check: if the value you would return on failure is also a
real score, it is a lie nobody can spot.

### A blocking check must say when it has nothing to judge

From 2026-09-15 every article failed at 95.5 to 97.6 points, with no check objecting.
`self_claim` and `freshness` had been made blocking, and both said nothing when an article
gave them nothing to judge, which counts as a missing check. Return
`_qa_rail_common.not_applicable_review(...)` in that case, never `{}`. The same goes for a
check switched off by its own setting.
`tests/integration_db/test_required_qa_gates_never_go_silent.py` runs every blocking
rule-based check on a draft with nothing to judge.

### A flaky model is not a bad article (poindexter#1012)

Between 2026-08-01 and 08-14, 16 of 19 final rejections were good drafts (83 to 98 points)
where one blocking check had timed out. Now each model check retries once, `qa.aggregate`
runs a missing check once more, and if it is still missing it raises
`qa_required_rail_unavailable`, so you can tell an outage from a bad article.

If the `qa_gates` table can't be read, the run stops and is retried. It used to treat every
check as blocking and reject the draft.

### Judges must see the whole article (2026-12-26)

`topic_delivery` read the first 6,000 characters and `consistency` the first 10,000. A
judge can't say what an article lacks without reading all of it. Both now get the whole
article, up to `qa_review_content_max_chars` (24,000), like the critic. Beyond that, the
text ends with a note saying it was cut.

Measured by replaying real drafts through the production judge:

| Test                                                             | Cut      | Whole        |
| ---------------------------------------------------------------- | -------- | ------------ |
| 14 drafts `topic_delivery` had failed: still failed              | 14 of 14 | 8 to 9 of 14 |
| 14 published drafts it had passed: still passed                  | 13 of 14 | 14 of 14     |
| 6 contradictions planted at the end: `consistency` score dropped | 0 of 6   | 6 of 6       |

The five reversed failures included two "Top 12" articles it had called four items long.

### Judge transport — JSON mode is unsafe for a THINKING judge

The three LLM-judge rails (`deepeval_g_eval`, `deepeval_faithfulness`,
`ragas_eval`) route through the LiteLLM dispatcher (poindexter#826) so judge
calls get `cost_logs` rows, Langfuse traces, and per-model `api_base`
overrides. Those adapters used to send `response_format={"type":
"json_object"}` unconditionally — the #1910 constrained-decoding fix that keeps
weaker local judges emitting parseable JSON.

**That constraint is fatal to a thinking judge.** `response_format` maps to
Ollama's `format: json`; a thinking model must emit its reasoning trace before
the answer, and that trace is not valid JSON. Under the constraint the model
emits ~30 tokens and returns **empty `content`** with `finish_reason='stop'`.
DeepEval then ran `json.loads("")` and reported `JSONDecodeError: Expecting
value: line 1 column 1 (char 0)`; Ragas recorded the `-1.0` sentinel for all
three metrics.

Measured against the pinned judge (`qwen3-vl:30b`, 2026-08-31), same prompt,
only `response_format` differing:

| call          | `completion_tokens` | `len(content)`    |
| ------------- | ------------------- | ----------------- |
| `json_object` | 30                  | `[0, 0, 0]`       |
| plain         | 960+                | `[147, 242, 234]` |

**The token budget is NOT the lever** — `max_tokens=8000` under JSON mode still
returned empty. `services/llm_providers/thinking_models.py::judge_json_mode_supported`
therefore withholds JSON mode from a thinking judge and keeps it for everyone
else; the prompt already asks for JSON and the model complies without the
constraint. `qa_judge_json_mode_thinking_enabled=true` forces it back on.

**Why it stayed invisible for four days.** All three rails are advisory, so a
QA pass still reported a `final_score` — computed from fewer reviewers than a
reader would assume. The 2026-08-27 QA-placement pass repointed both judges at
`qwen3-vl:30b`, and the failure _reason_ changed cleanly at that boundary:

    08-12 -> 08-26   GpuLockTimeoutError / GpuBusyError   (lock contention)
    08-27            both reasons (repoint day)
    08-28 -> 08-31   JSONDecodeError only, 100% of passes

Two distinct causes stacked. The contention half is what device-scoped GPU
locking addresses; this section is the other half. Diagnose with the _reason_
field on the `qa_rail_degraded` finding, not the fire count — and measure rail
presence per PASS (`audit_log.details->'reviews'`), because an advisory rail
that never ran leaves no trace in the score it was supposed to inform.

### What a judge is shown, and why it must not depend on the model (2026-10-09)

The research corpus is written for the writer. Some of its sections are
instructions rather than evidence: `EXISTING POSTS ON OUR SITE (link to
these where relevant)`, `CITATION GUIDANCE`, and `RELATED POSTS WE'VE
PUBLISHED`. A judge given them reads them as requirements. Qwen3.6-35B,
trialled as the 3090 judge, rejected three approved drafts because their
internal links were "not in the provided list" (it is a 5-post sample; the
links come from the full catalogue) and because the drafts did not cite the
suggested posts. `research_service.judge_evidence` now removes those sections
before the critic, DeepEval faithfulness and Ragas see the corpus. It keys on
the same header constants the renderers use, so a reworded header cannot
silently fall out of the filter.

The critic's SOURCES block was also capped at a literal 4,000 characters,
which cut the corpus before its later sources, so a judge read a cited source
as "not in SOURCES". It is now `qa_review_sources_max_chars` (12,000). The cut
marker tells the judge that absence below it is not evidence.

`qa.review` gained a "What is not evidence of fabrication" section:

- internal links;
- anything SOURCES names, even when the judge believes it does not exist
  yet (the same trial called SPEC CPU2026, the Core Ultra 9 285K and the
  RTX 5090 "non-existent");
- one sentence of advice to the reader.

That last exception is deliberately narrow. Its first wording let 2–3 of 8
"deliberation" fakes through in the critic bakeoff, against 3–5 of 8 on main.
The narrowed wording scored balanced accuracy 0.75–0.83 (main, same session:
0.67–0.81), mostly by passing more good posts.

These changes did not make Qwen3.6 a usable critic. It still rejected 8 of 8
approved drafts on its own beliefs about what exists. A judge whose priors
override its sources needs a different model, not a better prompt. Treat the
bakeoff (`poindexter model-eval run --slot critic`) together with a run of
the real rails on recent approved drafts with their research as the gate for
any judge change. The bakeoff alone never sees news newer than the model.

### The critic reviewed its own instructions (fixed 2026-12-24)

Between September and December, 23 of 51 first reviews were vetoes, and many were
false. The critic "quoted" unfinished text that was not in the article:
"Step 1 of 4" from a scraped source, or `---END SOURCES---`, `TODAY'S DATE`
and `[REVIEW EXCERPT ENDS ...]` from its own prompt. Each veto can cost two
paid rewrites. Three changes to `qa.review`:

- **The article comes last, inside `<article>` tags**, after every rule and
  after the `<sources>` block.
- **The rules no longer describe the excerpt marker.** It is added only to
  articles over the review window, and it explains itself.
- **The answer starts with `leftovers`:** every passage written for the writer
  or editor, copied exactly, before the verdict. `quotes_found_in` keeps only
  the quotes whose words are in the article and passes them to `qa.rewrite`.

Measured by replaying real drafts and planted faults through the production
judge (`qwen3-vl:30b-a3b-instruct`). Every number is drafts **passed**:

| Drafts                              | Should pass | Old prompt | Tags only | Shipped  |
| ----------------------------------- | ----------- | ---------- | --------- | -------- |
| Published or awaiting approval      | yes         | 33/36      | 32/36     | 35/36    |
| 11 drafts vetoed in production      | mostly      | 9/22       | 26/33     | 20/22    |
| Planning note in the middle         | no          | 8/12       | 6/12      | **0/12** |
| Planning preamble                   | no          | 3/12       | 7/12      | 0/12     |
| Reviewer thinking aloud, at the top | no          | 9/12       | 0/12      | 6/12     |
| Cut off mid-word                    | no          | 0/12       | 1/12      | 4/12     |

Both vetoes left in the second row are right: that draft still has two
`[EXTERNAL_NEEDED]` markers. Another of the 11 has a wrong year in its opening,
which the shipped prompt passes; the critic is not a date check.

The last row got worse, and half of the drafts in the row above it still pass.
That is acceptable only because `validate_content` rejects both kinds itself: `planning_dump` and
`truncated_content` / `truncated_at_heading` caught 12 of 12 each, and no good
draft. It caught 0 of the 12 mid-article notes, so those depend on the critic.
Don't trade that row away for the others. A variant that also asked "does the
text stop mid-sentence?" fixed the last row and passed preambles and notes
again.

`critic_review_once` and the critic golden set now carry each post's research,
so `poindexter model-eval run --slot critic` reviews with the sources the
production critic sees.

Model output is parsed with `utils.json_extract.extract_json_object` rather
than `json.loads`. Some models fence the object or add a sentence around it,
including models that honour JSON mode for one request shape and not
another. The topic-scope verdicts, internal-RAG distillation, self-claim
grounding and DeepEval's judge wrapper were strict until 2026-10-09.

### Judge model identity (2026-09-09)

The pinned judge on GPU 1 (`:11435`, `OLLAMA_MAX_LOADED_MODELS=1`, keep-alive
`-1`) is **`qwen3-vl:30b-a3b-instruct`**. Ollama's bare `qwen3-vl:30b` tag is
the **30b-a3b-thinking** build (registry manifest digest `eda0be100877` ==
`30b-a3b-thinking`; instruct is `c871fc73fabc`) and has no non-thinking mode:
`think:false` and `/no_think` are ignored, so it reasoned to exhaustion on
~25% of judge calls (EMPTY content at 11.8k–15.5k output tokens) and pushed
Ragas past its per-job clock. Calibration on the same instance — 12
faithfulness verdicts with ground truth plus 3 real hero images — read
instruct **92% / 12-of-12 JSON / 0.4 s p50 / 0 reasoning tokens** against
thinking 75% / 3 empty / 2.0 s, with equivalent vision descriptions. Same
architecture, 19 GB on disk, 22.1 GB VRAM at 32k context, ~150 tok/s decode.

Two rules follow. **Every setting that names the judge must name the same
tag** (`deepeval_judge_model`, `ragas_judge_model`, `qa_vision_model`,
`qa_preview_vision_model`, `qa_fallback_critic_model`, `vision_alt_model`,
`console_chat_model`, `pipeline_architect_model`, the brain's
`ollama_runner_ram_recycle_targets`, and the LiteLLM
`model_api_base_overrides`) — the instance holds one model, so a stray
reference to the old tag thrashes 19 GB per swap. And **read the tag, not the
family**: `thinking_model_substrings` matches `qwen3`, so
`non_thinking_model_substrings` (default `["-instruct"]`) vetoes the instruct
sibling before it inherits the reasoning budget or loses JSON mode. Verify any
tag's identity with
`curl -sH 'Accept: application/vnd.docker.distribution.manifest.v2+json' https://registry.ollama.ai/v2/library/<family>/manifests/<tag> | sha256sum`
against the `ID` column of `ollama list`.

### The advisory taste review (2026-10-17)

`services/taste_review.py` reads each draft that reaches
`awaiting_approval` against the operator's own rubric
(`taste_review_rubric`, written from the operator's rejection reasons) and puts a
verdict and a one-line reason in the approval message (`Taste check: reject:
…`). It never approves or rejects anything. Each verdict is written to
`audit_log` as `operator_taste_review`, and `poindexter auto-publish taste`
compares those rows with the task's final status: **leaked** (it said approve,
the operator rejected) is the number that decides whether it may ever gate
auto-publish. Off unless the niche is in `taste_review_niches` and a rubric is
set; the model is `taste_review_model` (empty = the local writer).

Measured before it shipped, on a held-out half of the operator's past
decisions (the rubric came from the other half): a local 31B judge was no
better than the score gate (11 of its 32 passes were drafts the operator rejected), and
Claude Sonnet caught all 20 reasoned rejections but passed only 4 of 20
approvals, all from an earlier, broader scope. Live agreement on current
drafts is the evidence that counts.

## Notes on the writer

### The prompt needs structure, not only facts

With only a topic and snippets, the local writer repeated whole sections, left
placeholders and stopped mid-sentence, while its facts were fine. The prompt now asks for
real headings, each point once, a complete ending, and links only to sources it was given.
"We" is welcome for work that appears in a source, never for invented work. Internal notes
are shown to the writer as plain prose, because it copied the `[source/ref]` labels they
used to carry.

The public prompts are plain by design; tuned packs are sold separately. See
[Prompt management](prompt-management.md).

### The research must contain real text, not just links

`ResearchService.build_context` assembles three source kinds into
`research_context`: verified reference links, internal post links, and **fresh
web sources**. The web slice is where the writer gets current, citable
facts/numbers, so two settings govern how much real text it carries:

- **`research_extract_web_content`** (default `true`) — when on, `_web_search`
  calls `WebResearcher.search()`, which fetches each DuckDuckGo result and
  extracts up to `web_research_max_content_chars` (2000) of clean page text via
  BeautifulSoup. When off, it falls back to `search_simple()` — titles, URLs,
  and DDG snippets only, **no page text**. Snippet-only grounding starves the
  writer: the prompt carries a title and a ~100-char teaser per source and zero
  numbers, so the model fills the gap by inventing them — which `qa.critic` and
  the `ragas` / `faithfulness` rails then (correctly) flag. This is the
  fabrication-pressure sibling of the RAG-corpus-pollution failure
  (`rag_source_filter`): one _starves_ the corpus, the other _poisons_ it; both
  surface as "QA rejects everything."
- **`research_web_content_chars_per_source`** (default `600`) — caps how much of
  each source's extracted text is injected into the generation prompt (~one
  substantial paragraph × up-to-5 sources ≈ 3 KB), keeping the prompt lean while
  still handing the writer real sourced material. Tune up for denser grounding,
  down for tighter token budgets.

`build_context` keeps the one-line DDG snippet **and** appends a bounded
`Source text:` excerpt per source, so the writer sees a titled, summarised, and
substantiated source rather than a bare link.

- **`research_require_fetched_source_for_citation`** (default `true`) — a result
  whose page could **not** be fetched comes back from `WebResearcher.search`
  with `content=""` (it is kept, not dropped — that is what its
  `web_research_extract_failed` finding reports). Such a result is now excluded
  from the `RECENT WEB SOURCES (cite if relevant)` list entirely. **A source we
  could not read is not a source the writer may cite**, for two independent
  reasons: we have nothing to ground the claim against, and the URL's liveness
  is unverified. On 2026-08-27 DuckDuckGo returned a since-deleted GitHub repo,
  `build_context` listed it, the writer dutifully cited it, and `qa.citations`
  HEAD'd it to a `404` and hard-vetoed the draft at _"50% of citations dead"_ —
  the pipeline arguing with itself about a decision made three stages earlier.
  The empty body also drags grounding: `research_context` is exactly what the
  `ragas` / `faithfulness` rails score against, and that run's
  `context_precision` was `0.33`. Only consulted when
  `research_extract_web_content` is `true` — the `search_simple` path has no
  content for _any_ result by design, so requiring it there would empty the
  section on every run. Flip false to restore the old behaviour. If **every**
  web result is unfetchable the section is omitted (no empty header) and a
  `research_web_sources_all_unfetchable` finding fires, because a corpus with no
  web tier sends the writer back to model knowledge — the ungrounded output this
  whole layer exists to prevent.

- **`ResearchQualityService.filter_and_score`** — what survives the fetch gate is
  then filtered, deduplicated and ranked before it is rendered. A result whose
  snippet is under `research_min_snippet_length` / `research_min_snippet_words` is
  dropped. In the stored corpora those were Telegram channel previews, cookie
  banners and an aggregator's "Visit the post for more." stub, each offered to
  the writer as a citation. Near-duplicate snippets collapse to the
  highest-scoring copy: the same paper as arXiv html + abs + a Hugging Face
  papers page, or a publisher PDF + article + RePEc, had been reaching the
  writer two or three times. That padded both the prompt and the corpus the
  faithfulness rails score against. Survivors are ordered by domain credibility,
  snippet quality, recency and uniqueness, blended with DuckDuckGo's own order so
  that the search order holds unless a more credible host sits right behind. The service sat unwired from
  Glad-Labs/poindexter#367 until 2026-09-28, which is why glad-labs-stack#3965's
  dedup fix had no effect until then. If the filter rejects every readable
  source, a `research_web_sources_all_filtered` finding fires. Full detail and
  the replay numbers are in
  [services/research-and-web-research.md](services/research-and-web-research.md).

> The `web_research_extract_failed` finding this depends on was keyed
> `dedup_key="web_research_extract_failed"` — a bare literal, so the
> dispatcher's fingerprint dedup collapsed every extract failure (any query, any
> site, forever) into the first fire and a newly-broken source never paged
> again. It is now keyed by failing host, so a known-bad site stays deduped while
> a new one surfaces. See [findings-routing.md](findings-routing.md) for why
> fingerprint dedup and per-kind cooldown are different throttles.

**Re-run de-duplication.** `_collect_research_context` layers three sources in
order: caller-attached research (`_extract_caller_research`, e.g. the seed-URL
`Source article:` block), the fresh `ResearchService.build_context` render, and
pgvector RAG. A stalled/retried task persists its `research_context`, and on the
next attempt `get_task` surfaces it as caller-attached research — so blindly
appending a fresh render on top **duplicated the entire SOURCES block** in the
writer prompt (task `f7a9ce17`: two ~4.2 KB renders ⇒ a ~9 KB research block,
~half redundant). Guard: when the caller blob already contains the
`RESEARCH_RENDER_SENTINEL` (the `CITATION GUIDANCE:` header every non-empty
`build_context` render ends with), the blob is already a complete render, so it
is returned as-is and the fresh `ResearchService` + RAG layers are skipped. A
genuine seed-URL attachment carries no sentinel, so first-run seed-URL and niche
tasks still get fresh research layered on.

### The writer must produce a draft

The `qa.*` rails all guard `if not content: return {}` — so on an **empty
draft** every rail emits nothing, `qa.aggregate` sees zero reviews, and
`aggregate_rail_reviews([])` rejects at `score 0` with `reviewer_count:0,
vetoed_by=[]`. That reject is a lie: the post wasn't bad, the writer produced
nothing, and the real cause is buried in the worker logs. A reasoning writer
model can intermittently emit all of its tokens into the thinking channel and
return an empty `content` field (the same failure mode that
`services/llm_text.py::resolve_structured_model` exists to avoid for
structured-extraction calls). Glad-Labs/poindexter#691 was exactly this — an
empty revise pass overwrote a good draft with `''`, which then flowed through
the whole graph to a misleading `reviewer_count:0` reject.

Two layers fix it, both before the rails ever see the draft:

- **Root cause (`two_pass_writer._revise_node`, default path):** an empty
  revise response is retried once with the same model (preserving writer
  quality — no downgrade to a weaker model for the article body), and if it's
  still empty the **prior draft is kept** (unresolved `[EXTERNAL_NEEDED]`
  markers stripped so the loop terminates) rather than zeroed. A
  `writer_empty_draft_kept_prior` finding keeps the self-heal visible.
  poindexter#806 (below) extends this same check to a
  non-empty-but-degenerate response (e.g. `...`) that clears this emptiness
  check trivially but has no real content.
- **Fail-loud guard (`GenerateContentStage`):** when the final draft is empty
  or shorter than `writer_min_draft_chars` (default 200 — a real
  `canonical_blog` post is never a single sentence) the stage does a
  **load-bearing terminal write** (`status='failed'` + a specific
  `error_message` + a `writer_empty_draft` finding) _before_ raising. The
  status sticks even though the graph_def node wrapper swallows the raise into
  an (unhonored) `_halt` and keeps running — the GH-90 terminal-write guard
  then blocks the downstream QA-reject write, so the writer-empty cause is what
  surfaces. This is the same load-bearing-DB-write idiom `qa.aggregate` uses on
  reject. `test_generate_content.py` + `test_two_pass_writer.py` pin both
  layers.

### Leaked prompts and plans

A weak writer model sometimes prints its own instructions, or its plan, instead of the
article. Longer isn't better here: the step that expands short drafts keeps the longer
version, so a leaked prompt used to win over a clean, short draft.

Every guard below works the same way. It checks text patterns without a model, repairs
the draft when an article is found underneath, never leaves the draft empty, and raises a
finding each time. If the finding keeps coming back, the fix is a better writer model.

| Problem                       | Repaired by the writer (`two_pass_writer.py`) | Finding                         | Failed by the fixed rule |
| ----------------------------- | --------------------------------------------- | ------------------------------- | ------------------------ |
| Prompt repeated at the start  | `_strip_echoed_preamble`                      | `writer_prompt_echo_stripped`   | `prompt_leak`            |
| Planning bullets at the start | `_strip_planning_dump_preamble`               | `writer_planning_dump_stripped` | `planning_dump`          |
| Same text over and over       | `_trim_repetition_loop`                       | `writer_output_capped`          | `truncated_content`      |
| Text cut off                  | One retry with more room                      | `qa_rewrite_truncated_revision` | `truncated_content`      |
| Almost no words ("...")       | One retry, else keep the earlier draft        | `writer_degenerate_draft_*`     | None                     |

**One detector, shared.** The planning repair calls the validator's own
`detect_planning_dump_preamble`, and the rewrite step calls its
`detect_truncated_content`. The repair and the rule can't drift apart. Keep it that way.

**Each pattern needs two signs.** One instruction-like line, or one planning word, can
open a real article. So:

- `prompt_leak` needs two different instruction shapes.
- `planning_dump` needs a bullet-heavy opening (at least 6 bullets and 60% of the lines)
  plus two kinds of planning vocabulary. Its second form needs at least three
  thinking-aloud phrases ("Wait, the prompt says…"), one kind of vocabulary, and an
  opening of 12 lines or more.

**Expect new vocabulary.** The model finds a new way to label its plan every few weeks:
the assignment ("Format:", "Length:"), the revision brief ("Role:", "Constraint 1:"), its
own review ("SEO Value:"). Add a new family to the detector. Then replay it over all
published posts, where every pattern so far fired on none, and over the drafts of past
leaks. The August 2026 version caught 7 of 7 known leaks; the one before it caught 3.

**Cut-off text (poindexter#984, #986).** The model hit its output limit mid-word. In July
2026, 38% of the critic's rejections were this one problem, found only after every check
had run. The rule looks for an open code block, a final heading with nothing under it, a
broken link or tag, or a last line without closing punctuation. A list that ends in a
complete `<https://…>` link is fine. A cut-off draft is never rewritten, because a rewrite
would have to invent the ending.

- The writer's calls are limited to the target length times
  `content_gen_token_mult_standard` or `content_gen_token_mult_thinking`. Until 2026-10-20
  local models had no limit and could loop until the 600-second timeout.
- To detect a capped answer, compare `completion_tokens` with `max_tokens`. On the local
  `ollama/` route LiteLLM always reports `finish_reason="stop"`, so the retry in
  `ai_content_generator` never fires there.

**Almost no words (poindexter#806).** A model can spend its whole budget on hidden
reasoning and return "...". The expand prompt contains only the draft, so given "..." it
invented an article about ellipses, and that longer text won. Drafts under
`writer_min_substance_words` (2) are now never expanded. They stay short and fail on
`writer_min_draft_chars`.

### Cleaning up every revision

**Placeholder scrub.** Every revision runs through
`scrub_unresolved_placeholders()` (`services/internal_link_placeholders.py`)
before the next QA pass. The loop never re-enters the resolver stage, so a
`[posts/<uuid>]` marker the model re-emitted would fail the
`unresolved_placeholder` rule on every pass until the attempts ran out. Links
are removed rather than looked up again: the resolver already had its turn on
the original draft.

**Reasoning-token strip (2026-06-09).** Mis-templated or
reasoning-channel models leak chat-template / reasoning control tokens
straight into prose. Two prod captures the same day — a mis-imported
`gemma-4-31B-it-qat` (broken Ollama `<|turn>` Modelfile template) and
`glm-4.7-5090` — both emitted article bodies that began, at char 1,
with a mangled-Harmony channel header
(`<|channel>thought\n<channel|>The release of …`), the whole article
living inside the `thought` channel. `strip_think_blocks` only knew
`<think>…</think>` and missed it. `strip_reasoning_artifacts`
(`services/llm_providers/thinking_models.py`) handles both forms —
`<think>` blocks (dropped when a real answer follows, **unwrapped** when
the answer is _inside_ the block, since some reasoning models put their
output there), mangled/proper channel headers, `<|turn>role` headers,
and standalone control markers (`<|message|>`, `<|end|>`,
`<|im_start|>`, …). It is **fence-aware**: a control token shown as an
example inside a fenced code block or inline code span (an AI/ML post
explaining the Harmony format) is left untouched, and the keyword
allowlist never touches semantic HTML such as `<article>` or `<section>`.
A control token must carry a pipe on at least one side, so a bare
`<user>` written as plain JSX is left alone; and the strip is **skipped
for JSON-mode calls** (`response_format=json_object`) — and, defensively,
on any payload that already parses as JSON — so a control-token literal
inside a JSON string value is never silently mutated. It runs at three
idempotent boundaries: the provider chokepoint (`litellm_provider.py`,
every dispatcher call), `ollama_chat_text` (beside `maybe_unwrap_json`,
for the httpx fallback), and `content.normalize_draft` (the body node
both writer paths converge on). Like `maybe_unwrap_json`, it is a no-op
on clean output.

**Planning-scaffold strip + gate (2026-06-28, #1963).** A sibling failure
to the reasoning-token leak, but **prose-shaped** rather than
token-shaped: the writer (`gemma-4-31B`) intermittently emits its
planning/outline scaffold as plain Markdown — a bulleted block of
meta-notes (`* Topic:`, `* Key elements from sources:`,
`* Models used/tested:`) and echoed prompt instructions (`Avoid "delve"`,
`Vary sentence length.`, `No placeholder brackets.`) — **before** the
article, gluing the article's first heading mid-line onto the last
bullet (prod task `0f70f736`: `…No placeholder brackets.## The Current
Ollama Model Stack`). Because there are no control tokens, the
reasoning-token strip above misses it; the draft reached
`awaiting_approval` at quality 82 and rendered as a wall of planning
bullets with the article buried below. Two defenses, both keyed on the
same echoed-instruction / planning-label tells:
`content.normalize_draft.strip_leaked_planning_scaffold` removes the
common case (re-anchoring the article from its first Markdown heading,
even when the writer glued it mid-line) and, as a QA-gate safety net for
any residual, the `leaked_planning_scaffold` rule in `content_validator`
hard-rejects (critical) so the post enters the QA rescue/rewrite cycle
instead of publishing. Both require **≥ 2 distinct tells** so a single
benign mention (a writing-tips post that says "vary sentence length")
never fires, and the gate is **fence-aware** — a post that shows these
rules as a code example is left alone. Like the reasoning-token strip,
both are no-ops on clean output and the gate is DB-toggleable via
`content_validator_rules` (`leaked_planning_scaffold`).
