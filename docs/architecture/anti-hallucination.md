# Anti-Hallucination Architecture

Poindexter ships with a three-layer guard against AI fabrication. The
guards are layered intentionally: each catches a different failure mode,
and the cheap layers run first so we don't pay LLM cycles on drafts that
a regex would have caught for free.

This doc maps each layer to its source files so you can audit, tune, or
extend the behavior.

## Pipeline ordering

The programmatic validator and the cross-model review were historically
one step: the `cross_model_qa` stage called `MultiModelQA.review()`,
which ran the programmatic validator first internally, then fanned out
to the LLM and HTTP reviewers.

**Atom-cutover #355 (live 2026-06-02) split that apart.** The
`cross_model_qa` stage is deleted; on the live `canonical_blog`
`graph_def` path the cross-model review runs as composable atoms in
`src/cofounder_agent/poindexter/modules/content/atoms/` — `qa.programmatic` → `qa.critic` →
`qa.deepeval` → `qa.ragas` → `qa.vision` →
`qa.topic_delivery` → `qa.citations` → `qa.unlinked_attribution` →
`qa.consistency` → `qa.self_consistency` → `qa.content_originality` →
`qa.title_coherence` → `qa.self_claim` → `qa.freshness` → `qa.web_factcheck` →
`qa.aggregate`.
Each rail atom delegates to the matching `MultiModelQA` rail methods (the
`_review_with_cloud_model` critic plus the per-rail DeepEval, Ragas, vision,
topic-delivery, citation, consistency, self-consistency, and web-factcheck
checks) and appends its `ReviewerResult` to the `qa_rail_reviews` state channel.
`qa.content_originality` is the exception — it delegates to no `MultiModelQA`
method. It is self-contained: it chunks the whole draft (paragraph-merged,
section-windowed), embeds each chunk, and flags the draft when its worst chunk
near-duplicates an existing published post (the RAG self-echo class — the
two_pass writer grounds each draft on prior posts, so a dense topic cluster
makes every new post paraphrase the sibling it retrieved; the 2026-06 "VRAM is
the only currency that matters" cluster is the exemplar, and the echo can land
anywhere in the body, not just the opening). Advisory-first via
`qa_gates.content_originality` (scores on every run, visible on the QA Rails
dashboard); graduate it to a hard veto with `required_to_pass=true`. Graduation
is guarded by `content_originality_excluded_series` (CSV of `template_slug`),
which downgrades the hard veto back to advisory for recurring series like the
`dev_diary` "what-we-shipped" logs that share an opening cadence by template and
would otherwise be false-vetoed (future-defensive: `dev_diary` runs no `qa.*`
atoms today). The default ceiling is `0.83`, inherited from the opening-only
calibration (2026-07-07: opening-vs-stored median ~0.73, p95 ~0.83) and
provisional for the broadened whole-post scan — max-over-chunks shifts the
distribution up, so recalibrate with
`scripts/calibrate_content_originality_threshold.py` before graduating.
`qa.title_coherence` (2026-07-24) is the second self-contained rail: an LLM
verdict on whether the display TITLE honestly represents the article body —
wrong-domain titles (topic "The Console Transition" titled as gaming hardware
over an operator-console essay, task 1149dfc8), directive/assignment-label
leaks, and unrecognizably generic titles. It complements `qa.topic_delivery`
(body↔topic) with the title↔body seam that failure passed through. The
mechanism is an LLM judge, deliberately NOT embedding cosine — calibration
against the live corpus (2026-07-24) falsified the embedding approach: every
real failure's title↔body cosine sat inside or above the legit corpus band
(the bad gaming title scored 0.629 vs the legit median 0.612; legit abstract
titles go as low as 0.42), because the failures are topically-overlapping
framing mismatches. The judge runs on the local-model chain
(`qa_title_coherence_model` → `pipeline_seo_model` →
`pipeline_local_writer_model`; never the possibly-cloud writer pin), reads a
draft digest (opening excerpt + section headings,
`qa_title_coherence_digest_chars`), and returns
`{title_represents_article, confidence, reason}`. Advisory-first via
`qa_gates.title_coherence`; sits inside the QA loop so a `qa.rewrite` rescue
re-judges the title against the revised body. Fail-open per the
`qa_rail_degraded` convention below.
`qa.self_claim` (2026-08-16, poindexter#1007) is the third self-contained
rail, and it is fully deterministic — no LLM call. When a draft is about our
OWN system (product-name markers from `qa_self_claim_product_names` +
`site_name`, or first-person-plural system prose — the precision gate that
keeps another product's version numbers out of scope), it verifies the
claims the truth-oriented rails structurally cannot: the corpus for these is
the repo, the live database and the host, not the research bundle. Six layers:
version strings claimed for our release vs the running `pyproject.toml`
version; quality-score claims ("a Q of 85") vs the real `pipeline_tasks`
distribution (±1); backticked settings-shaped keys vs `app_settings`;
package-relative file paths vs the tree on disk; **named capabilities** ("we
run/use/rely on X", "our X tool") vs the **operating record**
(`services/operating_record.py`: `qa_self_claim_known_components` + product
names + `site_name` + every `plugin.<kind>.<name>.*` settings segment + the
`cost_logs` models of the trailing 90 days); and **install specs** in our-system
context (system RAM vs `/proc/meminfo`, VRAM and GPU model vs
`operating_record_gpus` / `gpu_model`). Build-class verbs ("we built X") are
not extracted — they name our own features, which no record enumerates. The
last two layers landed 2026-09-15 after the queue review found "We also run
Jettison" (a contrast lifted from one of our own published posts) and "a 5090
with 128GB of system RAM" (the host has 64) at QA 95–97; earlier, three
fabricated/stale self-claims reached `awaiting_approval` at Q94–95 on
2026-08-09 (invented scores, a stale version). The invented-mechanism class
still needs the grounded-LLM treatment. A draft with no falsifiable self-claims
appends a scoreless `not_applicable` review — dev-diary prose must not fire and
a vacuous 100 must not skew the all-rail average, and `not_applicable` gives
both while still satisfying the required gate honestly instead of by absence
(see "Nothing to judge" below; silence here vetoed every post that simply does
not talk about us). A fact the record cannot derive is skipped, never guessed.
**Required since 2026-09-15** (migration `20260915_014128`); the
poindexter#454 lever demotes it without a deploy.

**Layer 9, record grounding (2026-10-09), is the one LLM call in this rail.**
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
`qa.aggregate` combines them into the gate decision and halts the graph
on reject. `multi_model_qa.py` stays as the rail library the (other) atoms
delegate to.

#### The scoring contract: advisory rails inform, they don't gate (2026-06)

`aggregate_rail_reviews` (`modules/content/atoms/_qa_rail_common.py`) folds the
rail reviews into one decision via two **independent** gates:

1. **Veto** — any _non-advisory_ rail with `approved=False` rejects outright
   (`vetoed_by`), regardless of score.
2. **Threshold** — `qa_final_score` = the provider-weighted mean of the
   _non-advisory_ rail scores; a pass also needs
   `qa_final_score >= qa_final_score_threshold` (prod `80`).

**Advisory rails (`qa_gates.<rail>.required_to_pass=false`) are excluded from
both gates** — they cannot veto _and_ their scores no longer feed the weighted
mean. Previously they were vetoless but still averaged in, so a cluster of
low-scoring advisory rails (`deepeval_g_eval`, `ragas_eval`,
`internal_consistency`, all ~65-70) silently dragged otherwise-clean posts under
the 80 bar and rejected them — the 2026-06 "nothing passes QA" throughput
incident. The required rails alone averaged ~87 at the time, comfortably clear
of 80, so dropping the advisory drag makes the gate reachable _without lowering
the threshold_. A degenerate all-advisory review set falls back to scoring
everything, so the score can't collapse to a spurious `0`. Pinned by
`test_qa_rail_common.py::test_advisory_reviews_excluded_from_score`.

> **Which rails are actually required (verified against live prod + the
> `qa_gates` baseline seed, 2026-07-17): only `programmatic_validator` and
> `llm_critic`.** This paragraph previously listed
> `deepeval_brand_fabrication` and `deepeval_faithfulness` as required too;
> both are `required_to_pass=false` in the seed _and_ in the live DB, as is
> every other rail. The ~87 figure above dates from the 2026-06 incident and
> was not re-measured against the current two-rail required set — treat it as
> historical, not a current reading. `qa_gates` is operator-tunable at runtime,
> so a doc list of required rails goes stale silently; query the table rather
> than trusting a prose list:
> `SELECT name, required_to_pass FROM qa_gates ORDER BY required_to_pass DESC;`

##### Seeing what the gate ignores (glad-labs-stack#2125)

Excluding advisory rails from both gates is correct — it fixed a real throughput
incident — but it created a blind spot: a rail could object loudly and nothing
downstream showed it. A post shipped at `Q:94.1` carrying a `content_originality`
score of **17.6**; three fabrication classes reached `awaiting_approval` at Q:94–95
(poindexter#1007 / #1008 / #1009). The evidence was in `audit_log` the whole time,
but no surface aggregated it.

Two numbers now ride every `qa_pass_completed` row:

| field               | what it counts                                                                     |
| ------------------- | ---------------------------------------------------------------------------------- |
| `final_score`       | the gating rails only — **this is what decides**                                   |
| `qa_all_rail_score` | every rail, advisory included — **informational, never compared to the threshold** |

**The gap between them is the signal.** It is the size of what the gate is
choosing not to hear. `advisory_rail_count` / `gating_rail_count` accompany them
so a pass's composition is legible without re-deriving it from `reviews[]`.

The **"Advisory Rails — What the Gate Ignores"** row on `/d/qa-rails` reads these:

- **Score gap (window avg)** — gated minus all-rail. A persistent large gap means
  the gate consistently scores higher than the full evidence supports.
- **Shipped over an advisory objection** — every advisory rail that scored below
  the pass's own threshold on a pass that was **approved anyway**, worst first.
  This is the direct answer to _"what did we ship that a rail objected to?"_
  Empty is the good state. (Validating this panel against 90 days of history
  surfaced task `7cb5f455` — the same draft poindexter#1007 had found by hand.)
- **Per-rail objection rate** — runs, objection %, avg score, and whether the rail
  can actually reject (joined from `qa_gates`). This is the graduation instrument:
  a rail objecting constantly while advisory is a candidate for
  `required_to_pass=true`; a rail that never objects is burning tokens to agree.

Both new fields are **optional** in `audit_event_schemas.QaPassCompletedDetails` —
rows written before this shipped have neither, and the dev_diary producer
(`multi_model_qa.py`) computes no all-rail score at all. The panels use NULL-safe
filters, so the two score-gap panels stay empty until enough new passes accumulate.

> Re-verified 2026-08-10: **4** rails are `required_to_pass=true`, not the 2 the
> paragraph above records for 2026-07-17 — `citation_verifier` and `topic_delivery`
> were graduated in between. That drift in three weeks is exactly why the rule is
> _query `qa_gates`, don't trust prose_. The count here will go stale too.

**Gate-config read failures fail loud, not required-everything (2026-07).**
The advisory flag comes from a `qa_gates` read at rail-atom time
(`resolve_gate_states` → `MultiModelQA._load_gate_states`), and
`_mark_advisory_if_configured` treats a gate name absent from the loaded
states as "required". That made a transient DB blip a silent config flip:
the read failed, came back `{}`, and every advisory rail became a hard
veto — rejecting a finished draft over infra noise. Since 2026-07,
`resolve_gate_states` raises `GateStatesUnavailable` when a **live pool**
fails the read (or returns zero rows — `qa_gates` is baseline-seeded, so
that never legitimately happens), which halts the node as a retryable
infra failure instead of producing a wrong content rejection; the failure
also logs at WARNING and emits a `qa_gate_states_unavailable` audit event.
The `{}` → "everything required" fallback survives only for genuinely
no-DB callers (`pool=None`: unit tests, fresh checkouts). Pinned by
`test_qa_rail_common.py::TestResolveGateStates` and
`test_qa_ragas_atom.py::test_live_pool_gate_lookup_failure_fails_loud`.

**A rail that measured nothing appends no review (2026-07, poindexter#875).**
Fail-open and fail-silent are different things, and `self_consistency` conflated
them. `self_consistency_rail.evaluate()` is contractually
never-raises, and it implemented that by returning `(True, 1.0, "…skipped: …")`
on all four skip paths (empty content, &lt;2 valid samples, embedding step down,
caught exception). `passed=True` was right — an advisory rail that cannot run
must not veto — but `score=1.0` was a fabricated **measurement**: `1.0` is a
legitimate cosine similarity, so "didn't check" and "checked, perfect" became
indistinguishable. `qa.self_consistency` recorded it as `100.0`, and prod
`audit_log` rows carried a perfect self-consistency score whose own feedback
read `self-consistency-skipped: embedding step failed`. Advisory-excluded-from-
the-mean limited the blast radius to pass-rate inflation on the QA Rails board
plus a masked embedding outage — but graduation is where it bit: at
`required_to_pass=true` the fake `100` joins the weighted mean and counts as a
pass, lifting a lone `72.0` peer to `86.0` (+14 points from a check that never
ran, enough to clear the prod bar of `80`). Since 2026-07 `evaluate()` returns
`score=None` on every skip path (contract is `tuple[bool, float | None, str]`)
and the atom branches on `score is None` → **no review appended**, reusing its
own existing "didn't run" convention, plus a `warn`-severity
`qa_rail_degraded` finding (stable `dedup_key`, so a run of skips is one Discord
ping while every occurrence still lands on the Findings dashboard). The general
rule for any new rail: **a skip must be absent from the aggregate, never a
passing member of it** — and if the neutral value you'd return on failure is
inside the metric's own domain, it is a lie the type-checker cannot catch. Pinned
by `test_qa_self_consistency_atom.py::TestNoMeasurement` and the `score is None`
assertions in `test_self_consistency_rail.py`.

**The same disease was live in all three `deepeval_rails` rails
(2026-07, poindexter#876) — and it had already bitten us.** `evaluate_
brand_fabrication` / `evaluate_g_eval` / `evaluate_faithfulness` each returned
`(True, 1.0, "…")` on every skip path (empty content, `deepeval-not-installed`,
judge error, `no-context`), which `multi_model_qa._check_deepeval_*` rescaled to
a `100.0` review. The brand metric makes the trap vivid: it is binary, so clean
content genuinely scores `1.0` — "clean" and "deepeval isn't installed" were
literally the same value. This is exactly the #601 incident: g*eval was
`OPENAI_API_KEY`-erroring on every call and **reported a perfect 100 advisory for
~7 days** before anyone noticed. That fix wired the judge to Ollama (the cause);
#876 removed the mechanism, so the next cause surfaces at once. All three now
return `score=None` on skip (`passed=True` retained) and their `\_check_deepeval*\*`callers append no review; genuine failures emit the finding, benign
inapplicability (empty / no-context) does not. Pinned by`test_deepeval_rails.py::TestDegradedRailIsLoud`and the`score is None`
assertions there.

**One finding kind across all QA rails: `qa_rail_degraded`.** `ragas_eval`
established it (poindexter#847); deepeval and (as of #876) self_consistency use
it too. #2655 briefly shipped a one-off `qa_rail_no_measurement` for
self_consistency; that was consolidated in #876 so a rail going dark routes and
dedups identically no matter which rail it is, instead of fragmenting the
Findings board across near-synonym kinds. `dedup_key` shape is
`qa_rail_degraded:<rail>[:<detail>]`.

The programmatic validator's warning penalty is gentler and DB-tunable too: each
non-critical warning shaves `qa_validator_warning_penalty` points (default `5`,
was a hard-coded `10`) so soft nits nudge the score instead of sinking a clean
draft (7 warnings → 65, not 30). A _critical_ fabrication still zeroes the score
and vetoes.

#### The bounded rescue cycle: one rewrite pass before a salvageable reject

Before hard-rejecting, `qa.aggregate` checks whether the reject is _rescuable_
(`_qa_rail_common.is_rescuable_reject`): a soft LLM-critic veto (every vetoing
reviewer's `provider ∈ {anthropic, google, ollama}`), or a below-threshold
score with no hard veto at all (`vetoed_by == []`, `final_score < threshold` —
exactly the scoring-contract reject described above). A `programmatic_validator`
veto (fabrication), a gate-provider veto (consistency / vision / web_factcheck /
url), or a synthetic `missing_required:*` veto is **never** rescuable. On a
rescuable reject (and while the durable `qa_rewrite_attempts` counter is under
`app_settings.qa_rewrite_max_attempts`, default 2), `qa.aggregate` defers — it
emits `_goto="qa_rewrite"` instead of persisting the reject, and the compiler's
branch router routes to the `qa.rewrite` atom for one targeted revision pass.
`qa.rewrite` increments the counter and resets the `qa_rail_reviews` channel (a
`{"__reset__": True}` sentinel honored by the `_merge_rail_reviews` reducer) so
the re-run scores the revised draft cleanly; a `loop`-flagged back-edge re-runs
the whole QA block. The counter lives in the LangGraph checkpoint, so the cycle
is bounded even across a kill-and-resume. Like the `known_wrong_fact` rescue
below, this only ever PREVENTS a salvageable hard-reject — a fabrication veto
still halts immediately. Pinned by `test_qa_rail_common.py`
(`is_rescuable_reject`), `test_qa_rewrite_atom.py`, and
`test_qa_aggregate_atom.py::TestQaAggregateRescueDispatch`.

#### Availability is not a content verdict (poindexter#1012)

A required rail returning `None` (timeout, empty completion, unparseable JSON)
used to become a `missing_required` **terminal** reject at `qa.aggregate` — a
one-shot infra flake burning a full pipeline re-run and landing a 90+ draft in
the manual queue. 16 of 19 terminal rejects in the 2026-08-01→08-14 window were
that shape (score 83–98, zero vetoes, one rail absent). Three layers now stand
between a flake and a terminal reject:

1. **Gate-level retry** — `_run_gate_prompt` (topic-delivery + consistency
   plumbing) retries once after `qa_gate_retry_backoff_seconds` (default 2s)
   before returning `None`, turning transient contention into latency instead
   of absence. The critic path already retried.
2. **Aggregate-level re-invoke** — when the ONLY reject reason is absence
   (zero vetoes, score ≥ threshold), `qa.aggregate` re-invokes just the absent
   rail(s) once against the unchanged content
   (`_qa_rail_common.rerun_missing_rails`; `RERUNNABLE_GATES` maps `llm_critic`
   / `topic_delivery` / `consistency` — deterministic and HTTP rails are a
   different failure class and stay out). The retry recovers the rail's
   **verdict**, whatever it is: a late review may legitimately veto, and that
   reject then stands on the merits. No rewrite, no regen — content unchanged.
3. **Distinguishable infra-reject** — if the rail is still absent, the
   fail-closed reject stands (poindexter#680 is not weakened) but emits a
   `qa_required_rail_unavailable` finding (warning, routed to Discord, 60-min
   cooldown) so availability artifacts stop polluting the approval-rate signal
   the auto-publish ramp reads.

Pinned by `test_qa_rail_common.py` (rerun dispatch table),
`test_qa_aggregate_atom.py::TestQaAggregateRailReinvoke`, and the retry tests
in `test_multi_model_qa.py::TestGatePromptBranches`.

#### "Nothing to judge" is a verdict a required rail must SAY (poindexter#1051, #1060)

The section above is about a rail that **could not run**. This one is the
opposite and is far easier to get wrong: a rail that ran fine and found the
draft gives it nothing to check. `missing_required_gates` cannot tell the two
apart — it only sees whether a review with that reviewer name exists — so a
required rail that returns `{}` hard-vetoes the post either way.

That makes _"this rail is silent on most drafts"_ an argument **against**
`required_to_pass`, not for it. Both graduations that got this backwards said
so in their own migration docstring:

> Required from day one because the rail only speaks when a draft is
> news-shaped AND past `qa_freshness_max_age_days` — evergreen posts never see
> it.
> — `20260915_015618_add_the_qa_freshness_rail_and_reseed_canonical_blog.py`

From 2026-09-15 every `canonical_blog` run was vetoed by
`missing_required:self_claim, missing_required:freshness` at 95.5–97.6 against
a threshold of 80, with no rail having objected to anything; `auto_publish_gate`
last recorded `pass` on 09-07. `qa.unlinked_attribution` was the same shape one
step rarer — silent whenever the run carries no corpus, which is 42% of runs.

**The contract.** A rail has three possible answers, not two:

| Outcome               | Returns                                                                            | Gate effect                                                                                         |
| --------------------- | ---------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------- |
| Verdict               | a scored review                                                                    | approves or vetoes on the merits                                                                    |
| Ran, nothing to judge | `not_applicable_review(...)` — `approved=True`, `score=0.0`, `not_applicable=True` | satisfies the required gate; **excluded from both means**, so an evergreen post pays nothing for it |
| Could not run         | `{}` + a finding                                                                   | fail-closed veto — the poindexter#680 guard doing its job                                           |

Use `_qa_rail_common.not_applicable_review` rather than hand-rolling the dict:
#1051 fixed `citation_verifier` and `topic_delivery` by hand, and the next
three required rails each re-invented `return {}` instead.

**A master switch is not a gate lever.** `qa_<rail>_enabled` says whether the
rail RUNS; `qa_gates.<rail>.required_to_pass` says whether it GATES. A disabled
rail that returns `{}` makes the off switch hard-reject every post, so the two
levers fight — disabling now yields a `not_applicable` review naming the
setting.

Pinned by `tests/integration_db/test_required_qa_gates_never_go_silent.py`,
which reads the **real seeded** `qa_gates` and runs every required deterministic
rail (`capability_tier is None`) against a draft engineered to give it nothing
to judge. That join is what was missing: _rail may be silent_ is a fact about
code and _gate is required_ is a fact about a seeded row, so neither half looks
wrong on its own and the unit tests that asserted `await run(...) == {}` were
green and correct in isolation. A newly-required gate missing from that test's
`_GATE_TO_ATOM` map fails rather than being skipped.

#### Self-heal before paging: flag-and-continue, never silent-discard (2026-06)

Hard QA was throwing away finished drafts. A single rail veto — frequently a
false positive — discarded an avg-79 draft outright, even though a human
approval gate (`awaiting_approval`) already sits downstream. That is the content
analogue of paging an operator instead of self-healing, except worse: it
self-_destructs_. The redesign makes `qa.aggregate`'s terminal behavior a
DB-master-switched choice (`app_settings.qa_flag_instead_of_reject`):

- **`false` (legacy)** — a non-rescuable reject halts the graph and persists
  `status=rejected` (`persist_qa_reject` → `_halt`). The draft is discarded.
- **`true` (self-heal)** — `qa.aggregate` does **not** halt. It sets the
  `qa_flagged` state channel `True`, emits a `qa_flagged_surfaced` audit row
  (severity `warning`, with `final_score` / `threshold` / `vetoed_by` /
  `attempts`), and rides the existing forward edge to `awaiting_approval` like
  any other draft. `compile_meta` formats the rail breakdown into `qa_feedback`
  and `persist_task` writes it; the flag rides `task_metadata->>'qa_flagged'`.
  The bounded rewrite cycle above still runs first — flag-and-continue is only
  what happens _after_ a rescue is exhausted or was never eligible.

Under the self-heal switch the rescue eligibility also **broadens**
(`is_rescuable_reject(..., broaden=True)`): every veto becomes regen-eligible
except the two that text can't fix — `vision_gate` and `url_verifier`
(`_NON_TEXT_FIXABLE_PROVIDERS`) — so even a programmatic/fabrication veto gets
its one rewrite pass before being flagged rather than discarded.

A flagged draft is never auto-published: `auto_publish_gate.evaluate(...,
qa_flagged=True)` short-circuits to `gate_state="block_qa_flagged"`,
`would_fire=False`. **`rejected_final` is now operator-only** — the pipeline
flags and surfaces; the operator (CLI `poindexter pipeline qa <task>`, the `⚑`
marker in `pipeline list-paused` / MCP `list_tasks`, the **Self-Heal Before
Paging** row on the QA Rails dashboard) decides discard vs. approve vs. regen.
The switch ships `false` (inert) and is flipped to `true` after the in-Docker
e2e. Pinned by `test_qa_aggregate_atom.py` (flag-and-continue) +
`test_qa_rail_common.py` (`broaden`).

The rails call the individual per-rail check methods, **not** the full
`MultiModelQA.review()` — so the programmatic validator that `review()`
ran as its first step (Layer 2, below) is no longer co-located in the QA
block. The validator code still exists (`MultiModelQA.review()` and the
`atoms.run_validators` atom both wrap `content_validator.validate_content`),
but it is not currently wired as a `canonical_blog` graph_def node; the
pattern-based `quality_evaluation` stage (node 5) is the only
programmatic scorer on the live graph_def path.

#### Grounding the rails: `research_context` must ride `context_updates`

The two grounding rails — `ragas_eval` and `deepeval_faithfulness` — score
content against the **retrieved research corpus** the writer consulted.
On the graph_def path that corpus reaches them through the
`research_context` PipelineState channel: `stage.generate_content` builds
it (`_collect_research_context` — caller-attached context + `ResearchService`

- pgvector RAG) and the `qa.ragas` / `qa.deepeval` atoms read
  `state.get("research_context")`, forwarding it to `_check_ragas_eval` /
  `_check_deepeval_faithfulness`.

The thread only survives if the producer returns `research_context` in its
**`StageResult.context_updates`**. `make_stage_node`
(`services/template_runner.py`) merges _only_ `context_updates` back into the
shared LangGraph state — a bare `context["research_context"] = ...` mutation
of the stage's local dict is discarded. Glad-Labs/poindexter#553 was exactly
this: `generate_content` mutated the local context but didn't echo the value
into `context_updates`, so after the #355 graph_def flip every grounding rail
read `None` and skipped 100% of the time ("research_sources empty — needs a
corpus"). The fix returns `research_context` in `context_updates`; the
`test_research_context_threading.py` suite pins the producer→adapter→state
contract so this can't silently regress. (This is the same channel-dropping
failure mode the `seo_keywords_list` channel hit — see the PipelineState
comment in `template_runner.py`.)

#### Grounding the writer: the corpus must carry real source text, not just links

Threading the corpus into state (above) is necessary but not sufficient — the
corpus also has to _contain_ something worth grounding on.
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

#### Assembling the draft: the canonical_blog writer prompt must carry structure

Good grounding (above) is necessary but not sufficient: a local writer model
also has to _assemble_ 1,000+ words cleanly. The `canonical_blog` niche writer
is `atoms.two_pass_writer`, whose draft prompt is
`atoms.two_pass_writer.generate_with_context`
(`skills/content/two-pass-writer/SKILL.md`) — **not** the richer
`blog-generation/SKILL.md` (that's the non-niche `generate_with_ai` path). When
the niche prompt was bare (topic + angle + snippets, no structure/length/voice
guidance), the local model rambled: it duplicated whole sections, left
placeholder scaffolding unresolved, emitted prose citations instead of inline
links, and overran into a mid-sentence truncation — the `ollama_critic` +
`programmatic` hard-gate vetoes that reject a draft even when
`deepeval_faithfulness` scores a perfect 100 (grounding fine, assembly broken;
glad-labs-stack#1672 follow-up).

The enriched prompt carries the discipline the rails grade against: real `##`
H2 headings (not bold-text fakes), "cover each point once — no duplication or
padding, finish on a complete sentence", positive citation ("use the numbers,
link each inline to its source URL"), and **grounded first person** — "we"/"our"
is welcome for work that appears in a source, never for invented work. The voice
change ships with its scorer: `qa_allow_first_person_niches` names the blog
niche (`starter-blog` in the OSS seed) so `quality_scorers`'
`first_person_claims` rail stops penalising the publisher's real first-hand
voice. The `revise_prompt` carries the same
"return the post exactly once, do not duplicate" guard, and its inline
`_REVISE_PROMPT_FALLBACK` is pinned byte-for-byte to the skill default by
`test_two_pass_writer_prompts.py`.

Re-running the enriched prompt end-to-end (task `601283cc`) cleared all four
assembly vetoes — the draft came back tight (5K chars, no duplication, no
`[verbatim]` echoes, complete ending) and `ollama_critic` rose 35 → 92 — leaving
two narrower residuals that the **citation-discipline** follow-up targets. (1)
The writer invented a statistic ("~25% increase") with no source; the prompt now
bans it outright — "never invent a statistic, percentage, benchmark, or version
number; use a figure only when it appears verbatim in a source". (2) The writer
echoed the internal `[source/ref]` labels its background snippets were _shown_
in, inline, as pseudo-citations (`[token_efficiency.md feedback_token]`). The
root cause is the snippet renderer itself, so the fix lives there
(`ai_content_generator._format_snippet_block`): background notes are now rendered
as plain `From <source>:` prose with **no inline-bracket template to copy** and
the `ref` slug dropped (it was the most-echoed token), and the prompt reinforces
that "the only square brackets in the post are real markdown links — never
reproduce a background-note label". Both prompt directives are pinned by
`test_two_pass_writer_skill.py::test_generate_prompt_carries_citation_and_antifabrication_directives`
and the renderer by its `test_format_snippet_block_*` cases.

The re-run of _that_ fix (task `2b0255ad`) cleared the fabrication veto and
**passed the gate** (`awaiting_approval`, score 88 — the first canonical*blog
post through QA in the thread), but the citation behaviour \_mutated* rather than
resolved: denied the inline `[source/ref]` echo, the writer switched to academic
footnotes (`[^1]`) plus a bottom reference block of guessed/placeholder URLs
(`[markaicode.com/...]`, a literal "Placeholder URLs derived from text snippet
domains" note). The fix is structural — the writer has internal facts with no
URL and keeps trying to cite them — so the prompt now bans the leaky forms
outright: no footnote markers, no "Sources/References/Footnotes/Further reading"
section, no placeholder/guessed URLs. Un-URLed (internal) facts go in plain prose
with no marker; the pipeline's `resolve_internal_link_placeholders` /
`internal_link_coherence` stages add the real `/posts/<slug>` links afterward.
Pinned by `test_generate_prompt_bans_footnotes_and_placeholder_urls`.

#### The draft-presence gate: the writer must produce a non-empty draft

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
  poindexter#806 (below, end of Layer 1.5) extends this same check to a
  non-empty-but-degenerate response (e.g. `...`) that clears this emptiness
  check trivially but has no real content.
- **Fail-loud guard (`GenerateContentStage`):** when the final draft is empty
  or shorter than `writer_min_draft_chars` (default 200 — a real
  canonical*blog post is never a single sentence) the stage does a
  **load-bearing terminal write** (`status='failed'` + a specific
  `error_message` + a `writer_empty_draft` finding) \_before* raising. The
  status sticks even though the graph_def node wrapper swallows the raise into
  an (unhonored) `_halt` and keeps running — the GH-90 terminal-write guard
  then blocks the downstream QA-reject write, so the writer-empty cause is what
  surfaces. This is the same load-bearing-DB-write idiom `qa.aggregate` uses on
  reject. `test_generate_content.py` + `test_two_pass_writer.py` pin both
  layers.

#### The vision/preview gate: `qa.vision`

The `qa.vision` rail runs two vision-model checks the deleted
`MultiModelQA.review()` ran inline:

- **Image relevance** (`_check_image_relevance` → reviewer `image_relevance`,
  aliased to the `vision_gate` qa_gates row) — does each image match the
  content? Scores the featured/hero image (`state['featured_image_url']`)
  **plus** the inline body images, deduped via `_images_to_score`. The hero
  leads the scan set so it always survives the `qa_vision_max_images` cap (an
  N≥cap inline-image post would otherwise push the hero past truncation and
  leave it unscored). Opt-in via `qa_vision_check_enabled`. Needs no URL.
- **Rendered-preview screenshot** (`_check_rendered_preview_outcome` →
  reviewer `rendered_preview`) — renders THIS draft as the operator's preview
  page (`services/preview_page.py`, the renderer `GET /preview/{token}`
  serves), screenshots it with headless chromium (JavaScript off), and shows a
  vision model the page as viewport-sized **tiles** (not one image, see below)
  to catch layout breaks, missing CSS, overflowing tables, broken images.
  Opt-in via `qa_preview_screenshot_enabled`. **Needs no URL** (see below).

Both checks went cold after the #355 cutover (Glad-Labs/poindexter#563): they
only ever lived inside `review()`, which the live path stopped calling, and
the rendered-preview gate had a `if preview_url:` guard that was never reached
on the pipeline because `review()` was never called with a `preview_url`. The
fix wires a `qa.vision` rail (between `qa.ragas` and `qa.aggregate`) that runs
both checks and appends their `vision_gate`-provider reviews to
`qa_rail_reviews`.

The first fix threaded a `preview_url` into the QA block: `stage.verify_task`
mints the token at the top of the pipeline and surfaces `preview_token` +
`preview_url` in its `context_updates`, and `qa.vision` screenshotted that URL.
It never produced a real verdict. The QA block runs BEFORE
`content.persist_task`, so the served page does not exist yet: from
2026-07-08 to 07-18, when the URL was reachable, **33 of 34** reviews scored a
"Post not found" page at 25-45/100. After that the URL (`preview_base_url`, the
operator's tailnet link) was unreachable from the container and the leg
returned a silent `None` on every run: 0 verdicts in 53 runs by 2026-09-28.
The leg now renders the draft in-process from graph state and never fetches a
URL; `preview_url` stays the operator's link. A leg that is on but produces no
verdict emits the shared `qa_rail_degraded` finding (`rail=rendered_preview`) with the cause. Full
account: [preview-links.md](preview-links.md). `test_qa_vision_atom.py`,
`test_multi_model_qa_rendered_preview.py` and `test_verify_task_preview.py`
pin it.

##### The judge could not read a 13,000 px screenshot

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

##### Graduating `vision_gate` to `required_to_pass` (#563)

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

##### The rail scored subject relevance and credited text garbage as a title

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

#### Four more dropped checks: topic-delivery, citations, consistency, web-factcheck

Four additional `MultiModelQA.review()` checks went cold the same way the
vision gate did — they only ever lived inside the deleted `review()`, so the
#355 cutover stopped running them on the live path. Each is restored as a thin
rail atom (between `qa.vision` and `qa.aggregate`), mirroring `qa.vision`'s
shape, and is **advisory-first**: it scores + surfaces feedback but neither
vetoes nor feeds the gated score (advisory rails are excluded from the weighted
mean — see the scoring contract above), to be graduated later via
`qa_gates.<gate>.required_to_pass` (poindexter#454) once verified live.

- **`qa.topic_delivery`** (`_check_topic_delivery` → reviewer `topic_delivery`,
  `consistency_gate` provider; Glad-Labs/poindexter#658) — the bait-and-switch
  veto (title promises something the body never delivers). It ran
  _unconditionally_ in `review()` (no gate row); the fix seeds a NEW
  `qa_gates.topic_delivery` row, advisory-first (`required_to_pass=false`).
  Flip it `true` to restore the legacy binary veto.
- **`qa.citations`** (`_check_citations` → reviewer `citation_verifier`,
  `http_head` provider; Glad-Labs/poindexter#659) — the default-on dead-link /
  minimum-citation gate (the `qa_citation_*` settings family). Distinct from
  the advisory `url_verifier` rail (which the live path never halted on). The
  fix seeds a NEW `qa_gates.citation_verifier` row, advisory-first.
- **`qa.consistency`** (`_check_internal_consistency` → reviewer
  `internal_consistency`, `consistency_gate` provider; Glad-Labs/poindexter#660)
  — cross-section self-contradiction. The baseline `qa_gates.consistency` row
  was already advisory; the rail just makes it run again. The legacy low-score
  hard-veto escape (`< qa_consistency_veto_threshold`) lived in `review()`, not
  the rail aggregator, and is intentionally NOT re-introduced — that would be a
  new veto path, out of scope for the additive restore.
- **`qa.freshness`** (no `MultiModelQA` method — deterministic, reviewer and
  provider `freshness`; 2026-09-15) — the stale news-take veto. The
  2026-09-14 queue review found a reaction to OpenAI's September 8 paper that
  reached approval on the 11th reading "OpenAI put out a paper this week" and
  was still there on the 14th; every truth rail passed it because none of them
  knows what day it is. Two signals: relative-time phrasing in the draft
  ("this week", "yesterday", "earlier today", "just announced", "hours ago",
  "breaking") and the event's age — the newest dated source line in
  `research_context` ("Sep 8, 2026" / "8 September 2026" / "2026-09-08"), else
  the task's `created_at`. A draft is news-shaped when it carries that
  phrasing or its topic came from a source in `qa_freshness_news_sources`
  (`pipeline_tasks.metadata->>'discovered_by'`); news-shaped and older than
  `qa_freshness_max_age_days` (default 5) → veto. The veto is deliberately
  **non-rescuable** (`freshness` sits in
  `_qa_rail_common._NON_TEXT_FIXABLE_PROVIDERS`): a rewrite can make the words
  current but not the piece — publish today or drop it. Evergreen drafts get a
  scoreless `not_applicable` review, and so does anchored prose with nothing to
  date it (the rail never guesses an age) — **not** silence, which as a hard
  gate would veto every evergreen post; see "Nothing to judge" above. A hard
  gate from day one (`qa_gates.freshness.required_to_pass=true`);
  `qa_freshness_enabled` is the master switch, and turning it off also yields
  `not_applicable` so the switch cannot reject by itself. Ordered after
  `qa.self_claim`, before `qa.web_factcheck`.
- **`qa.web_factcheck`** (`_web_fact_check` → reviewer `web_factcheck`,
  `web_factcheck` provider; Glad-Labs/poindexter#661) — DuckDuckGo product/spec
  verification (the training-cutoff override). Ordered **last** in the qa block,
  immediately before `qa.aggregate`, because of the rescue below.

##### The `known_wrong_fact` web-rescue (the #661 regression fix)

`review()` had a rescue: when the programmatic validator's _only_ critical was a
`known_wrong_fact` (the stale-regex false-positive on a real post-cutoff
product — see Layer 2's `known_wrong_fact` rule, and `project_qa_critic_cutoff`),
the rejection was deferred to the web fact-check, which could **override** it if
the web confirmed the claim. After #355 that rescue path no longer existed:
`qa.programmatic` emitted a non-advisory `known_wrong_fact` veto that
**hard-rejected legit post-cutoff content with no web second opinion**. This is
a behavior regression, not just a dropped advisory rail.

The fix restores the rescue across two atoms:

1. `qa.programmatic` flags the condition — when every critical it found is a
   `known_wrong_fact`, it sets the `qa_known_wrong_fact_only` PipelineState
   channel.
2. `qa.aggregate` (which owns the veto decision) reads that flag + the
   `qa.web_factcheck` rail's verdict via
   `_qa_rail_common.known_wrong_fact_rescued`: when the _only_ non-advisory veto
   is `programmatic_validator`, the flag is set, AND `web_factcheck` approved,
   the validator veto is **suppressed** and the pass is approved — mirroring
   `review()`'s `_fact_only_rejection` carve-out. A missing/failed web check
   upholds the rejection (the genuinely-wrong-fact case).

This rescue only ever PREVENTS a wrong hard-reject; it never introduces a new
veto. `test_qa_web_factcheck_atom.py` (rail + rescue helper + end-to-end
aggregation), `test_qa_programmatic_atom.py` (the flag), and
`test_qa_aggregate_atom.py` (the state-read) pin it.

#### Named-source attributions: deterministic repair + advisory flag (#765)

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

A grounded LLM citation pass is intentionally deferred — measure the
deterministic coverage first. `test_citation_match.py` (matching core),
`test_citation_atoms.py` (both atoms), and `test_canonical_blog_spec.py`
(wiring) pin it.

#### Placeholder citations: programmatic hard-gate + prompt tightening (#766)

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

## Layer 1 — Prompt-level guards

Files:

- `skills/content/blog-generation/SKILL.md` (migrated from
  `prompts/blog_generation.yaml`, #528)
- `src/cofounder_agent/poindexter/skills/content/two-pass-writer/SKILL.md` (the writer
  canonical_blog runs; the old `content/writer` pack was removed 2026-10-10 with
  its dead `narrative.system` and `task.creative_blog_generation` prompts)
- `src/cofounder_agent/poindexter/modules/content/ai_content_generator.py:248-327`
  (`_load_prompts_for_generation` — fetches templates via
  `prompt_manager.get_prompt(...)`)

The public blog-generation skill and `system.yaml` files are
**intentionally minimal**. They tell the writer what the article is
about, what length to hit, and the bare-minimum hygiene rules ("write
ONLY the article in markdown") plus the image-marker placement rules —
the writer nominates images with short `[HERO-IMAGE:]` / `[IMAGE:]`
subject markers, not verbose scene descriptions (image-direction-grounding
2026-07-10).
They do not contain the dense fabrication-avoidance instructions, voice
calibration, citation framing, or anti-pattern catalogues that production
content relies on.

Those production-grade instructions live in a separate **Glad Labs
Premium Prompts** pack (sold separately, not part of the public OSS
release). Each public template carries the description:

> "Default prompt — upgrade to Glad Labs Premium Prompts for
> production-quality output"

This is deliberate — it's a freemium gap, not an oversight. See the
`feedback_prompt_quality_gap` design note for the rationale.

**What this layer catches with the public prompts:**

- Image-prompt leakage in the article body — the strippers at
  `content.generate_draft` (node 2) and `content.normalize_draft` (node 5)
  remove italic scene placeholders, alt-text prose, and `[FIGURE:]`, but
  **preserve** the writer's intentional `[IMAGE:]` / `[HERO-IMAGE:]` subject
  markers (owned downstream by `content.plan_image_markers`)
- Wrong output format (markdown vs JSON for the SEO/social step)

**What it doesn't catch on its own:** every fabrication category
covered by Layers 2 and 3. The minimal public prompt does not try to
talk the model out of inventing people, stats, citations, or company
claims — that work is done downstream where regex and a second LLM can
enforce it deterministically.

### Layer 1.5 — prompt-echo guard (writer-output sanitizer)

File: `src/cofounder_agent/poindexter/modules/content/atoms/two_pass_writer.py`
(`_strip_echoed_preamble`).

A weak/quantized writer model can _regurgitate its own prompt_ instead
of executing it — dumping the topic line, the angle, the niche
`writer_prompt_override`, the revise/expand instructions, the citation
rules, and its own planning notes as the OPENING of the "article".
Captured 2026-06-29 (task `ba4d627a`, `gemma-4-31B-it-qat`): the stored
draft opened with the topic, then `Technical/Professional.`, then the
niche descriptor, then `Expand from ~57 words to closer to 1500 words.
Add genuine substance...`, with the real body underneath. The #2009
keep-best expansion pass _compounded_ it — an echoed expansion is
"longer" than a thin original, so keep-best adopted the contaminated
version.

The guard deterministically strips a contiguous echoed/scaffolding
preamble off the front of the draft (no LLM call), both on the graph
draft and on the expansion output before the keep-best comparison. It is
**gated on a high-precision echo signature** with two independent
triggers: an _identity echo_ — the first lines restating ≥2 of topic,
angle and niche-override — or an _instruction echo_ — ≥2 of the first six
non-blank lines matching the instruction-imperative patterns (`Expand a
draft...`, `Do NOT pad...`, `Preserve all facts...`), or one of each.
The instruction trigger was added 2026-07-01 after tasks `e46b449c` /
`9921678f` / `ecaf0c01` leaked a **paraphrased** expand prompt (`Expand
a draft from ~416 words ... to closer to 651 words. Genuine added
substance...`) with zero identity lines, which the identity-only gate
could not see. One instruction-shaped line alone never triggers — a real
article can legitimately open with a single imperative. The guard is a
no-op on clean drafts and **never zeroes a draft** (if no substantial
body survives the strip it keeps the original and the contamination
becomes a human-review signal). Every strip emits a
`writer_prompt_echo_stripped` finding (`severity=warn` → Discord) so a
recurring echo surfaces the real fix: a writer model that can't follow
instructions on long prompts (memory: `feedback_writer_model_canary`,
`feedback_self_heal_not_suppress`). This is distinct from the off-topic
_research_ that can co-occur (free DuckDuckGo occasionally returns
unrelated results); the echo guard cleans the model's self-dump, not the
research corpus.

Downstream backstop: the Layer 2 validator's `prompt_leak` rule (10b)
pairs its exact-marker list with `detect_prompt_echo_paraphrase` —
regexes matching the _structure_ of the expand/revise instructions
("expand a … draft", "to approximately N words", "no padding", "no
preamble", "preserve all facts", …). ≥2 distinct shapes in the
code-span-stripped body is a CRITICAL `prompt_leak` issue, so a novel
echo shape the writer-side guard misses is still rejected at
`qa.programmatic` instead of reaching the approval queue (an FP scan
over all 302 published posts at introduction time found zero posts with
even one shape hit).

Second backstop — `planning_dump` (10c, 2026-07-01 follow-up): a
planning/outline dump with **no instruction lines at all** evades both
detectors above (task `e46b449c` persisted `*   Topic: Ellipses...`,
`*   Source Material provided:`, an inventory of source bullets, then
the article fused mid-line onto the last bullet — 0 markers, 0 shapes,
1 scaffold tell — and reached `awaiting_approval` at quality 85).
`detect_planning_dump_preamble` closes that residual STRUCTURALLY: a
finished article never _opens_ with a wall of outline bullets, so ≥6
bullet lines dominating (≥60%) the pre-heading opening PLUS ≥2 distinct
planning-vocabulary families ("\* Topic:", source-inventory phrases,
notes-to-self like "I should provide…", format-meta like "Check word
count") is a CRITICAL `planning_dump` issue. Vocabulary alone never
fires without the structure (an article ABOUT writing can discuss word
count in prose), and structure alone never fires without the vocabulary
(a legitimate opening list survives). FP scan at introduction time: 0
fires across all 301 `posts` bodies; the only fires in the last 200
`pipeline_versions` were the three 2026-07-01 incident drafts plus the
three prior known leak incidents (`ba4d627a`, `06715fb0`, `0f70f736`) —
the detector independently rediscovers every historical leak. The
`qa.review` critic prompt carries the same criterion LLM-side (see the
`ollama_critic` row in Layer 3): the 2026-07-01 incident showed the
judge anchoring its review on the TITLE — praising "the introduction
effectively defines meta-automation" over a body that was ellipsis
planning bullets — and landing at exactly 70, where the score-over-
boolean parse (`approved = score >= 70 or approved`) discards the
model's own `approved=false`.

Writer-side self-heal for the same shape (2026-07-01 follow-up):
`two_pass_writer._strip_planning_dump_preamble` gates on the validator's
own `detect_planning_dump_preamble` — one detector, two consumers, so
the strip fires exactly when the gate would reject and the two can never
drift. Where the validator reject costs the whole run (the dump is only
discovered at `qa.programmatic`, after images and every rail), the strip
recovers the article at generation time for free: it removes the
pre-heading opening through its **last bullet** only (a substantial
intro paragraph between the last bullet and the first heading survives —
a naive strip-to-first-heading would amputate it), splits an intro the
writer FUSED onto the last bullet (`…crime novel).An **ellipsis**…`) at
the glued sentence boundary, eats a short (&lt;10-word) narration tail
(`(Proceeding to generate based on these steps).`) while re-anchoring a
glued heading, and keeps the original untouched whenever &lt;50 words would
survive. It runs on the graph draft AND on the expansion output _before_
the keep-best word comparison — a dump-inflated expansion must not beat
a clean original (the #2009 compounding, planning-dump flavour). Each
strip emits a `writer_planning_dump_stripped` finding (warn → Discord)
so the self-heal stays visible per `feedback_self_heal_not_suppress`.
Replay over prod data at introduction time: fired on 5/300 recent
`pipeline_versions` — every known dump incident, zero others — and
0/302 published `posts` bodies. The same change added the
`task-receipt` vocabulary family (bulleted `*   User wants…` /
`*   I have several provided sources:` assignment narration) and
widened `source-triage` to `irrelevant snippets/material`: the
e46b449c REGENERATION (2026-07-01, hours after #2036 merged) switched
to that dialect and matched only one family — detector silent, gate
and strip both blind. Lesson recorded: gemma invents new planning
dialects per incident, so expect this vocabulary table to grow; each
family is bullet-anchored or phrase-anchored precisely so additions
don't move the FP floor (re-run the posts replay when adding one).

2026-07-02 dialect addition (proactive, from a bare-prompt gemma-4-31B
benchmark capture rather than a prod incident): the `assignment-spec`
family — the model restating the BRIEF as bullet labels (`*   Format:
Blog post section.`, `*   Length: Approximately 400 words.`,
`*   Requirements: …`) — plus `key concept` joining
`planning-bullet-label`. Two same-prompt captures both opened a
mangled-Harmony `<|channel>thought` block (the wrapper itself is
already stripped by `strip_reasoning_artifacts`; these families catch
the surviving bullets) whose planning block matched only `Topic:` —
one family, detector silent. `assignment-spec` is a separate family
from `planning-bullet-label` on purpose: the two label blocks
co-occurring is what crosses the ≥2-family bar, while a hardware
review legitimately opening with a spec-sheet list (`*   Length:
304 mm`) hits `assignment-spec` alone and stays silent. Posts replay
re-run at introduction: 0 fires across all 301 `posts` bodies.

2026-08-08 dialect addition #3 (poindexter#1000, from prod task
`1bdf0360` reaching awaiting_approval at quality 94): the
`revision-brief-label` family (`*   Role: Reviewer…`, `*   Task: Fix
specific contradictions…`, `*   Goal:`, `*   Output Format: Revised draft
only.`) + `constraint-enumeration` (`*   Constraint 1:`) +
`qa-directive-vocab` (`image markers`, `unlinked citation`, `revised draft
only`). These catch the REVISE brief, which uses a different label set from
the WRITE brief `assignment-spec` already covered — six leaks between
2026-07-04 and 2026-08-07 matched zero families while the bullet structure
screamed (41/50 opening lines on the escape). **Path B — deliberation
stream:** the same producer sometimes leaks its reasoning as indented
PROSE rather than bullets (task `f7df9674`: 11/50 = 0.22 bullet share,
below the 0.6 bar, with all four vocabulary families matching), so
`detect_planning_dump_preamble` grew a second structural path keyed on
first-person deliberation voice — "Wait, the prompt says…", "Let's re-read
carefully:", "am I overstepping?", "I'll provide the original text." —
requiring ≥3 distinct tells + ≥1 vocab family + a ≥12-line opening.
Finished prose never discusses the prompt that produced it. Corpus replay
at introduction: **7/7 known leaks caught (was 3/7), 0 fires across all 172
published `posts` bodies**; the other recent `pipeline_versions` fires are
the documented historical incidents already caught by untouched families.

2026-07-02 dialect addition #2 (from the June 2026 `pipeline_versions`
**title**-leak captures, 2026-06-13..06-20): the `draft-meta-commentary`
family — the writer reviewing its own draft as label-colon lines
(`SEO Value: They target high-intent keywords…`, `Neutral Tone: They
are helpful and instructional…`, `Clarity: They immediately signal…`) —
plus the `draft-meta-narration` family — elided-subject narration verb +
preposition opening a line (`Shifted from a "Guide" format to…`,
`Focuses on specific metrics (TPS) rather than…`). This is the same
dialect the title junk guard hardens against at the title seam
(`services/title_generation.py`, `_is_meta_commentary_title` — one
dialect, two seams); these families catch it opening a BODY. Kept as
two families on the `assignment-spec` precedent: a pure self-review
dump contains both shapes, and the two co-occurring is what crosses
the ≥2-family bar, while a comparison list legitimately opening
bullets with `Focuses on raster performance…` hits narration alone and
stays silent. Posts replay re-run at introduction: 0 fires across all
302 `posts` bodies; the extended title screen flagged 21/1664
`pipeline_versions` titles — every one a genuine planning-note or
blockquote-prefix leak, zero FPs.

Truncation rule rework — `truncated_content` (rule 10, reworked
2026-08-06, poindexter#984): the content ends mid-word / mid-structure
because the **producing call hit its output-token cap** (Ollama
`num_ctx`, cloud `max_tokens` — a completion stopped at the cap is
guillotined mid-token). In 2026-07, 38% of `ollama_critic` vetoes were
exactly this shape (`### Wha`, `the wrong shape for th`, a URL severed
mid-path), each burning the full 13-rail chain + critic to conclude
what a string check proves for free — and the qa.rewrite rescue loop
went 0-for-116 largely because the reviser (capped at LiteLLM's 8192
default) re-truncated its own revisions. Rule 10 existed but
blanket-exempted list items — exactly where those truncations lived
(source lists severed mid-URL). The rework moves detection into
`detect_truncated_content` (structural only: unclosed code fence,
dangling final heading, severed markdown link text/URL, unclosed HTML
tag, final line without terminal punctuation) with the list exemption
replaced by a terminal set that includes `>` — published posts
routinely end on a source list of autolinks (`- <https://…>`), and the
closing angle bracket is exactly what separates a complete final link
from one severed mid-URL. The b9aab2fe emphasis peel and the distinct
`json_envelope_leak` / `truncated_at_heading` categories are preserved.
Corpus tuning at introduction: 165/168 published `posts` bodies clean,
and the 3 fires were genuinely truncated live posts
(`the-silent-killer-of-startup-growth` ends "the lean, the agile, and
the"). One detector, three consumers, same no-drift idiom as
`planning_dump`: the writer's `_validate_content` retry lint (a
truncated draft can never be `is_valid` — the writer retries instead
of shipping it), rule 10 via `qa.programmatic` (a hard gate — and rescue is blocked
deterministically in BOTH `is_rescuable_reject` modes when the draft
fails the detector, closing the broaden-mode gap where a programmatic
truncation veto was still rewrite-eligible; poindexter#986), and the `qa.rewrite` reviser guard (a truncated
revision is discarded like an empty one — prior draft kept, attempt
burned, `qa_rewrite_truncated_revision` finding emitted). Upstream of
all three, the writer now checks `finish_reason` at the dispatch
boundary and retries once at `content_gen_truncation_retry_mult`× the
cap before failing the attempt, and the caps themselves got
data-derived headroom (`content_gen_token_mult_standard/thinking`
4.5/7.0 → 8.0/12.0; `content_router_qa_rewrite_max_tokens` re-wired to
the atom and raised 8000 → 16384).

That retry only covered `ai_content_generator`. The two-pass writer that
`canonical_blog` actually runs sent **no** `max_tokens` on its draft, revise
or expand calls until 2026-10-20: cloud routes fell to LiteLLM's
`cloud_max_tokens` (8192) and local Ollama to unlimited, so a looping model
ran to the 600 s request timeout instead of reaching this rail. All three now
cap at the same `target_length × content_gen_token_mult_*` budget. A capped
completion that is a repetition loop has the loop cut off
(`two_pass_writer._trim_repetition_loop`, then trimmed back to a line this
detector accepts); one that is not stays as written, so this rail rejects it
by name. Either way a `writer_output_capped` finding is raised. Two notes for
anyone extending it: the cap is detected from `completion_tokens >=
max_tokens` as well as `finish_reason`, because LiteLLM's `ollama/` (generate)
transform hard-codes `finish_reason="stop"` and drops Ollama's
`done_reason="length"` (which also means the `ai_content_generator` retry
above never fires on a local `ollama/` route); and on a cloud writer the new
cap is larger than the old 8192 default for any target over 1,024 words.

**Third guard — degenerate-draft floor (2026-07-14 follow-up,
Glad-Labs/poindexter#806):** the echo and planning-dump guards above
recover a draft that regurgitates its OWN prompt scaffolding — they
assume real article content sits somewhere underneath the contamination.
A third failure shape has no article underneath at all: the writer's
visible output is near-empty (a handful of ellipsis/punctuation
characters, e.g. `...`), most often when the model burns its whole
generation budget in a hidden reasoning channel. `.strip()` on `"..."` is
truthy, so the poindexter#691 empty-only check (above) let this shape
through as a "successful" call.

Confirmed against the SAME three prod tasks the guards above were built
to catch (`9921678f` / `e46b449c` / `ecaf0c01`): `9921678f`'s
`pipeline_tasks.topic` was itself a garbled string of dots (a separate,
upstream topic-generation bug, out of scope here), while `e46b449c` and
`ecaf0c01` had perfectly legitimate topics (`Automating Content
Automation`, `Avoiding AI Hallucinations in Technical Writing`) yet still
produced ellipsis-themed articles. The common mechanism: the keep-best
expansion prompt (`_maybe_expand_to_target` → `_resolve_expand_prompt`)
includes ONLY the draft text — by design, it never restates the
topic/angle, since expansion is meant to add substance to an
already-topical draft. Once the incoming draft is degenerate, the expand
model has nothing to work with but its own punctuation and invents an
unrelated subject; `9921678f`'s persisted `pipeline_versions` row even
leaked the expand model's own framing verbatim — `"Expand a draft (which
was provided as a set of dots/ellipses, but the actual content is found
in the 'Background Context' and 'Internal Snippets') to approximately
1954 words..."` — followed by 10K+ characters of confused
meta-narration. Because keep-best adopts whichever of (original,
expanded) has more words, and a 3-character original loses to almost
anything, the contaminated expansion always won.

`_classify_draft_substance` (a real-word floor, DB-tunable via
`writer_min_substance_words`, default 2) gates three points, all
following the same retry-once / keep-best / never-zero / loud-finding
shape as the other guards in this section:

- **First draft** (`_draft_node`): a degenerate first-pass response is
  retried once; if still degenerate it's kept as-is (no prior draft
  exists yet) and a `writer_degenerate_draft_kept` finding fires.
- **Default-path revise** (`_revise_node`): extends the poindexter#691
  empty-only check — a degenerate (non-empty) response is retried once,
  and if still degenerate the PRIOR draft is kept (same recovery as the
  empty case) with a distinct `writer_degenerate_draft_kept_prior`
  finding, so the empty and degenerate failure shapes stay separable on
  the Findings dashboard.
- **Expansion entry** (`_maybe_expand_to_target`) — the guard that
  actually closes the observed failure: a degenerate draft never reaches
  the expand LLM call at all. The draft is left unchanged (short,
  obviously broken) and a `writer_degenerate_draft_input` finding fires.
  This composes with the existing `writer_min_draft_chars` fail-loud
  guard (`GenerateContentStage`, described above under poindexter#691):
  because expansion never inflates the degenerate draft into something
  long-but-wrong, the final draft stays under the char floor and gets a
  clean, loud, terminal `status='failed'` instead of silently reaching QA
  as a plausible-but-wrong article.

## Layer 2 — Programmatic validator

File: `src/cofounder_agent/poindexter/modules/content/content_validator.py`

Entry point: `validate_content(title, content, topic, tags)` at line
`686`. Runs synchronously, no LLM calls, returns a `ValidationResult`
with a list of `ValidationIssue` objects (each tagged `severity` =
`critical` | `warning` and a `category`).

A second async entry point, `verify_content_urls(content)` at line
`1086`, makes HTTP HEAD requests against every cited URL and is run
separately by the orchestrator (see Layer 3 below).

### Rule groups

| Category                 | Severity           | What it catches                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| ------------------------ | ------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `fake_person`            | critical           | Common LLM-fabricated name + title combos (`FAKE_NAME_PATTERNS`, line 98). Examples: "Sarah Chen, CTO at Acme", "Dr. John Smith".                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| `fake_stat`              | critical           | Suspiciously round percentage claims and "according to a 2024 study" patterns (`FAKE_STAT_PATTERNS`, line 105).                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| `company_claim`          | critical           | Impossible company claims — N years of operation, N-person team, named clients, specific revenue figures. Uses the configured company name from `COMPANY_FACTS` (`COMPANY_IMPOSSIBLE`; named `glad_labs_claim` / `GLAD_LABS_IMPOSSIBLE` before 2026-07).                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| `fake_quote`             | critical           | Quoted speech attributed to a name, with no link or citation (`FAKE_QUOTE_PATTERNS`, line 123).                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| `fabricated_experience`  | critical           | First-person anecdotes the AI made up — "I was on a call with...", "at my company...", "saved us $X" (`FABRICATED_EXPERIENCE_PATTERNS`, line 166).                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| `hallucinated_link`      | critical           | Phrases claiming an internal article exists when none does — "as we discussed in our guide on...", "check out our post" (`HALLUCINATED_LINK_PATTERNS`, line 129).                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| `unlinked_citation`      | warning (advisory) | Paper/study references with no URL — "introduced in `<Title>`", "et al.", bare `arXiv:` and `doi:` IDs (`UNLINKED_CITATION_PATTERNS`, line 139). **Demoted to a non-promotable warning 2026-06-09 (Glad-Labs/poindexter#692):** the pattern can't tell a fabricated external ref from a rhetorical phrase ("According to our analysis"), a self-reference ("Published in Glad Labs"), or a legitimate news citation, so accumulated false positives were vetoing high-quality posts. Count-promotion default is now `0` (never); the hard veto for genuinely fabricated external refs lives with the LLM critic + `qa.web_factcheck`. Re-arm via `content_validator_unlinked_citation_warning_threshold` > 0. The named-source-without-URL promoter is still available behind `content_validator_named_source_promote_enabled` (default off).                                                                                                                                                                                                                                                                     |
| `brand_contradiction`    | warning            | Recommends paid cloud APIs in violation of the local-Ollama brand stance (`BRAND_CONTRADICTION_PATTERNS`, line 159).                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| `image_placeholder`      | critical           | LLM left literal `[IMAGE: ...]`, `[FIGURE: ...]`, etc. in the body (`IMAGE_PLACEHOLDER_PATTERNS`, line 297).                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      |
| `leaked_image_prompt`    | warning            | Italic image-description text the writer was supposed to suppress (`LEAKED_IMAGE_PROMPT_PATTERNS`, line 182).                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| `known_wrong_fact`       | configurable       | Patterns loaded from the `fact_overrides` DB table at runtime, cached 5 min (`_load_fact_overrides_sync`, line 212). Each row carries its own severity and explanation, manageable via pgAdmin without a redeploy. Special handling: a fact-only rejection gets a second chance via web fact-check (see Layer 3).                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| `filler_phrase`          | warning            | LLM crutch phrases — "many organizations have found", "in today's fast-paced", "unlock the full potential of" (`FILLER_PHRASE_PATTERNS`, line 285).                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `filler_intro`           | warning            | "In this post...", "In today's digital..." openers in the first 500 chars.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| `banned_header`          | warning            | Generic section titles — `## Introduction`, `## Conclusion`, `## Summary`, `## Background`.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `buzzword_density`       | warning            | LLM-tell vocabulary above the per-post distinct-trigger threshold (`buzzword_density_threshold`, default 2). Banned set: `delve` / `delves` / `delving` / `delved`, `testament`, `tapestry`, `multifaceted`, `at its core`, `at the heart of` (`LLM_TELL_BUZZWORDS`, line 403). Word-boundary anchored — won't false-positive on `delver` or `manifested`. Fires only when the _distinct_ trigger count exceeds the threshold so a single accidental "delve" doesn't reject.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      |
| `late_acronym_expansion` | warning            | An acronym was used 2+ times bare and only expanded later — "CRM (Customer Relationship Management)" after several uses.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| `truncated_content`      | critical           | Content longer than 200 chars that doesn't end with terminal punctuation, code fence, list item, or heading. Indicates the LLM hit its token limit mid-sentence.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `title_diversity`        | warning            | Title starts with an overused opener — "Beyond the", "Unlocking", "The Ultimate", "Mastering", etc.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `hallucinated_reference` | warning (advisory) | Library / API names that don't appear in the Python stdlib, top-500 PyPI packages, or known Ollama models (`_detect_hallucinated_references`, line 611). Pulls candidates from backtick-wrapped tokens and narrative prose ("explore CadQuery to see..."). Also fires when a known library is mentioned in a topic-mismatched post. Source lists live in `poindexter/brain/hallucination-check/` (`stdlib-python-312.txt`, `pypi-top-500.txt`, `ollama-models.txt`, `library-topics.json`). **Internal project files / repo paths are exempt** (`_looks_like_file_or_path`): a backtick token ending in a source/config extension (`api_token_auth.py`, `Component.tsx`) or containing a path separator is the author referencing a repo file, not a library, and is skipped before any list lookup. **Demoted to a non-promotable warning 2026-06-09 (Glad-Labs/poindexter#692):** the pattern can't tell a fabricated lib from a brand-new post-cutoff product (`Claude Mythos 5`), so count-promotion default is now `0` (never); re-arm via `content_validator_hallucinated_reference_warning_threshold` > 0. |
| `citation_artifact`      | warning            | Bracketed numeric citations (`[12]`) and parenthetical academic citations (`(Smith, 2023)`, `(Smith et al., 2024)`) the LLM emits from training on papers/Wikipedia — real sources must be Markdown links, not dangling markers (`CITATION_ARTIFACT_PATTERNS`). poindexter#532.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| `placeholder_citation`   | critical           | Placeholder citations the writer invents when it lacks a real URL — bracketed labels echoing the prompt vocabulary (`[INTERNAL SNIPPET]` / `[INTERNAL SOURCE]`), `[citation needed]`, and markdown links with a placeholder href (`(url)` / `(link)` / `(source)` / `(internal_context_link)`) (`PLACEHOLDER_CITATION_PATTERNS`). The `internal` prefix is required on the snippet/source labels so "snippet" as legitimate link text never fires; scanned over code-span-blanked text so a markdown tutorial showing `[text](url)` as an example doesn't false-positive. Zero-false-positive by construction → critical (hard-reject on first match). Closes the #765-adjacent gap that shipped `[INTERNAL SNIPPET]` + a dead `(internal_context_link)` past the advisory rails (a 2026-06-11 niche rerun). #766.                                                                                                                                                                                                                                                                                                |
| `leaked_path_token`      | warning            | poindexter's own source identifiers leaking into published niche content — `src/cofounder_agent`, `cofounder_agent`, `glad-labs-stack` (`LEAKED_PATH_TOKEN_PATTERNS`). Kept to unambiguous internal tokens so generic coding prose doesn't false-positive; dev_diary opts out via `applies_to_niches`. poindexter#532.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            |
| `orphaned_attribution`   | warning → critical | Orphaned attribution fragment — the writer dropped the named source, leaving a sentence that opens with a lowercase attribution verb ("... is enough. points out that this approach misses the mark.") (`ORPHANED_ATTRIBUTION_PATTERNS`). Case-sensitive (`(?-i:...)`) so well-formed "He points out that..." prose doesn't fire; requires a trailing "that". Distinct from `citation_artifact` above (numeric/parenthetical refs). Warning first per poindexter#532; the GH-91 per-category threshold promotes to critical once several fire in one post.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| `internal_path_leak`     | warning            | Internal reference tokens like `[memory/...]` / `[poindexter/brain/...]` bleeding into reader-facing prose (`INTERNAL_PATH_LEAK_PATTERNS`). Sibling of `unresolved_placeholder` (which owns `[posts/...]`); anchored on a known internal-store namespace + slash so genuine prose brackets don't fire, and skips real Markdown links via `(?!\()`. poindexter#532.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |

### Severity promotion (GH-91)

Two passes after the main rule sweep, in `validate_content()` around
line 970:

1. **Per-category threshold** — if any single warning category fires
   more than `content_validator_warning_reject_threshold` times
   (default 3, DB-tunable), every warning in that category is promoted
   to critical. This catches "writer hallucinated 9 Medium articles"
   patterns that would otherwise pass. **Per-category overrides** in
   `_per_category_overrides` raise or lower the bar for a specific
   category (a threshold of `0` disables promotion entirely). As of
   2026-06-09 (Glad-Labs/poindexter#692), `unlinked_citation` and
   `hallucinated_reference` both default to `0` — they are advisory-only
   warnings that never single-handedly veto a post, because the regex
   can't distinguish a fabrication from a rhetorical phrase, a real
   post-cutoff product, or an internal file. Genuinely fabricated
   _external_ refs are caught by the LLM critic (`qa.critic`) + the
   `qa.web_factcheck` rescue (#661). Other warning categories still use
   the global threshold.
2. **Named-source-without-URL** — for every `unlinked_citation`
   warning whose matched text contains source-type keywords ("Medium",
   "article", "blog post", "documentation", "paper", "study"), if no
   URL appears within ~100 chars of the match, that warning is
   individually promoted to critical. Gated off by default
   (`content_validator_named_source_promote_enabled`, default false), so
   it does not override the advisory demotion above unless an operator
   explicitly re-enables it.

### Scoring

`score_penalty = 10 × critical_count + 3 × warning_count` (line 1060).
The `MultiModelQA` orchestrator turns this into the validator's
sub-score: `100 - score_penalty` (capped at 0). It also applies an
**additional** flat penalty to the final aggregated QA score:
`warning_count × content_validator_warning_qa_penalty` (default 3, line
524 of `multi_model_qa.py`). This is GH-91's fix for the case where
9 warnings only shaved ~11 pts off the weighted average — not enough to
cross the Q70 reject threshold when the LLM critic scored 85.

A post fails the validator outright if it has any **critical** issue
remaining after promotion.

## Layer 3 — Cross-model review

File: `src/cofounder_agent/poindexter/modules/content/multi_model_qa.py`

Entry point: `MultiModelQA.review(title, content, topic,
research_sources, preview_url)` at line `276`. Returns a
`MultiModelResult` with a final aggregate score, an approval boolean,
and the per-reviewer `ReviewerResult` list.

The review function calls Layer 2's `validate_content()` first (line
309). If the validator produces any critical issue **other than**
`known_wrong_fact`, it short-circuits and returns immediately — no LLM
cycles spent on drafts that can't be saved. A `known_wrong_fact`-only
rejection is held for the web fact-check gate to confirm or override.

### Reviewers

Each reviewer is independent. A None return means "skipped, no veto"
(reviewer was disabled, the model was unreachable, or there was
nothing to evaluate).

The `ollama_critic`, `topic_delivery`, and `internal_consistency`
reviewers route their LLM calls through the LiteLLM dispatcher via the
shared `MultiModelQA._dispatch_llm` seam (poindexter#828 — the vision
gates already dispatched via `_dispatch_vision_message`), so every
critic/gate call lands in `cost_logs` (with `electricity_kwh`
attribution), traces to Langfuse, honors per-model `api_base` overrides
(GPU-pinned instances), and serializes under `gpu.lock("ollama")`. The
critic timeout is `qa_critic_timeout_seconds` (seeded 240); the gates
use `qa_gate_timeout_seconds` (seeded 240). The code falls back to 90 and
60 only if the rows are deleted.

> **RETIRED 2026-09-10 — `guardrails_brand`, `guardrails_competitor`, `url_verifier` do not run.**
> No atom wires them. The #355 atom cutover replaced `MultiModelQA.review()`
> with the `qa.*` chain and left these three legs behind; they produced **0
> reviews in 60 days** while their `qa_gates` rows read `enabled`,
> `guardrails_enabled` read `true`, and the rows below described them as live.
> The rows are now disabled and the code kept. Nothing was lost:
> `guardrails_brand` re-ran `programmatic_validator`'s own pattern sets (287
> reviews in the window) as an admitted third lens, `url_verifier`'s dead-link
> job is `citation_verifier`'s (262 reviews), and `guardrails_competitor` had
> nothing to catch across 203 published posts. **Rewiring means adding a
> `qa.guardrails` atom, not flipping a flag** — see the retirement migration
> `20260910_144500`.

| Reviewer                              | Provider tag       | Source line                          | Prompt / mechanism                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    |
| ------------------------------------- | ------------------ | ------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `programmatic_validator`              | `programmatic`     | 309                                  | Calls Layer 2's `validate_content()`. Score = `100 - score_penalty`.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `citation_verifier`                   | `http_head`        | 946 (`_check_citations`)             | HTTP HEAD against every external URL via `services.citation_verifier`. Fails if dead-link ratio > `qa_citation_max_dead_ratio` (default 0.30) or count < `qa_citation_min_count`.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| `ollama_critic`                       | `ollama`           | 652 (`_review_with_ollama`)          | Runs the `qa.review` prompt (in `skills/content/content-qa/SKILL.md`, sourced through `UnifiedPromptManager`) on local Ollama. Configurable model via `pipeline_critic_model` (OSS default `phi4:14b` — a deliberately different family from the `gemma3:27b` writer so cross-model QA biases don't cancel). The prompt explicitly handles the training-cutoff case: "do NOT automatically reject just because you lack knowledge", and grounds factual claims against the optional `SOURCES` block built from `ResearchService.build_context()`. Criterion 5 (2026-07-01) vetoes UNFINISHED content — planning notes / outlines / drafting scaffolds cap `quality_score` at 25 with `approved=false`, below the parse-side `score >= 70` auto-approve that otherwise overrides the model's own boolean — and the "GROUND YOUR REVIEW IN THE CONTENT" clause forces feedback to quote the page, countering the judge's tendency to anchor on the TITLE and review the article it imagines instead (the 2026-07-01 planning-dump incident). **Review window (2026-08-06, poindexter#985):** the critic sees `content` bounded by `qa_review_content_max_chars` (default 24000) via `build_review_excerpt` — a paragraph-boundary cut plus an explicit `[REVIEW EXCERPT ENDS …]` marker the prompt explains. It replaced a bare `content[:8000]` slice that presented every complete >8K-char draft as prose cut mid-word, tripping criterion 5's unfinished-content auto-reject on good articles — the structural driver of the 2026-06-29 approval collapse (approval ~50%→10% the week average draft length crossed 8K chars; the critic's "truncation" quotes were verbatim slice boundaries of complete drafts). Judge changes are now announced (`quality_model_changed` finding from the reload watch; `critic_fallback_engaged` when the pin is empty) and calibrated via `poindexter model-eval run --slot critic` — balanced accuracy on published-post known-goods vs deterministic corruptions (truncation + planning-scaffold), scored through this exact review path. Langfuse override note: `qa.review` is registered in Langfuse (production label wins over SKILL.md), so prompt fixes must also be pushed as a new Langfuse version. |
| `topic_delivery`                      | `consistency_gate` | 1038 (`_check_topic_delivery`)       | Runs the `qa.topic_delivery` prompt (in `skills/content/content-qa/SKILL.md`) — checks numeric promises ("10 X" → does the body actually list 10?), named entities ("Llama 4" → not Llama 3), format promise (guide vs opinion), and angle/thesis. Hard binary veto when it fails — bait-and-switch can't be fixed by targeted edits.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| `internal_consistency`                | `consistency_gate` | 1055 (`_check_internal_consistency`) | Runs the `qa.consistency` prompt (in `skills/content/content-qa/SKILL.md`) — looks for recommendation contradictions ("don't use React" + "use Next.js"), factual contradictions, principle contradictions, and code-vs-prose contradictions. Soft veto: only fires a hard reject when its own score is unambiguously low (< `qa_consistency_veto_threshold`, seeded 30).                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| `image_relevance`                     | `vision_gate`      | 1071 (`_check_image_relevance`)      | On by default (`qa_vision_check_enabled`, seeded `true`). Downloads up to `qa_vision_max_images` (default 3) inline images, base64-encodes them, sends to `qa_vision_model` (default `qwen3-vl:30b-a3b-instruct`) with a "rate 0-100 how well the image represents the article's subject" prompt. Catches stock-photo-for-a-FastAPI-post mismatches.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `web_factcheck`                       | `web_factcheck`    | 1457 (`_web_fact_check`)             | Opt-in via `qa_web_factcheck_enabled` (default true). Extracts product / hardware / version claims via regex (RTX/Llama/Python version patterns), runs DuckDuckGo searches via `WebResearcher`, scores by fuzzy term-match ratio. The **fix** for the training-cutoff problem: local critics reject "RTX 5090 has 32GB VRAM" because they were trained before release; this gate confirms it on the live web. Special role: if the validator's only critical issue was `known_wrong_fact` and this gate confirms the claim, the validator's rejection is overridden.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `url_verifier` **(RETIRED)**          | `programmatic`     | 416-465 (inline in `review()`)       | Calls Layer 2's `verify_content_urls()`. Dead links → score=`max(0, 100 - 20×dead_count)`, approved=False (hard veto). All URLs alive → score=`min(100, 80 + 5×external_citation_count)`, capped +15 bonus. Carrot-and-stick: dead links block, good citations are rewarded.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| `rendered_preview`                    | `vision_gate`      | `_check_rendered_preview_outcome`    | Opt-in via `qa_preview_screenshot_enabled`. `qa.vision` renders the in-flight draft with the preview page's own renderer (`services/preview_page.py`), captures a full-page chromium screenshot (JavaScript off), and sends it to `qa_preview_vision_model` for layout / readability / broken-image / mangled-HTML detection. The final "yup looks good" sanity check that no text-only QA can do. No verdict while on = a `qa_rail_degraded` finding (`rail=rendered_preview`) naming the cause ([preview-links.md](preview-links.md)).                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| `deepeval_brand_fabrication`          | `deepeval`         | 1044 (`_check_deepeval_brand`)       | DeepEval-wrapped regex check — wraps Layer 2's `FAKE_*` / `HALLUCINATED_*` / `BRAND_CONTRADICTION` patterns as a `BaseMetric`. Pure-CPU, no LLM call. Score is binary (0.0 or 1.0). First production wire-in of DeepEval (#329 sub-issue 1, advisory by default).                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| `deepeval_g_eval`                     | `deepeval`         | (`_check_deepeval_g_eval`)           | DeepEval `GEval` — chain-of-thought LLM-judge metric grading the post against `deepeval_g_eval_criterion` (default: groundedness + internal consistency + no invented facts). Threshold via `deepeval_threshold_g_eval` (default 0.7). Judge model resolved via `deepeval_rails._resolve_judge_model`: the `deepeval_judge_model` pin → `notify_operator(critical=True)` + raise (the `cost_tier.standard.model` and cross-step `pipeline_writer_model` fallbacks were removed in PR #1907; Glad-Labs/poindexter#455 Phase 1). Judge calls dispatch through the LiteLLM dispatcher when a pool is wired (`a_measure` + `_DispatcherJudgeLLM`, poindexter#826 — cost_logs + Langfuse + per-model `api_base` overrides); direct `OllamaModel` only as the pool-less fallback. Advisory by default.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      |
| `deepeval_faithfulness`               | `deepeval`         | (`_check_deepeval_faithfulness`)     | DeepEval `FaithfulnessMetric` — every claim in the post must be attributable to a paragraph chunk of `research_sources` (the corpus the writer was given). Skips entirely without research. Threshold via `deepeval_threshold_faithfulness` (default 0.8). Same dispatcher-backed judge as `deepeval_g_eval` (poindexter#826). Advisory by default.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| `guardrails_brand` **(RETIRED)**      | `guardrails`       | (`_check_guardrails_brand`)          | **Native** brand-fabrication rail (`services/guardrails_rails.run_brand_guard`) — runs the same `content_validator` regex pattern sets directly. Originally a `guardrails-ai` wrapper; reimplemented dependency-free after `guardrails-ai` was quarantined on PyPI (CVE-2026-45758 supply-chain compromise) and reinstated for #996. Cross-rail parallel signal (brand check now reports through three lenses: `programmatic_validator`, `deepeval_brand_fabrication`, and this rail; correlation drift = wrapper bug). Master switch `guardrails_enabled` (seeded `false` since the rail was retired). Advisory.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| `guardrails_competitor` **(RETIRED)** | `guardrails`       | (`_check_guardrails_competitor`)     | **Native** competitor-mention rail (`services/guardrails_rails.run_competitor_guard`) — `re` word-boundary, case-insensitive scan for any name in `app_settings.guardrails_competitor_list` (CSV). No third-party dependency (was a `guardrails-ai` `CompetitorMentionValidator` before the CVE-2026-45758 quarantine; reinstated for #996). Skipped entirely when the list is empty (no list = no enforcement). Fills a gap DeepEval doesn't cover. Advisory.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| `ragas_eval`                          | `ragas`            | (`_check_ragas_eval`)                | Ragas RAG-quality reviewer — averages `faithfulness` + `answer_relevancy` + `context_precision` into one score; per-metric breakdown surfaces in the feedback string. On by default and advisory: the `qa_gates` row is seeded enabled with `required_to_pass=false`, and the `ragas_enabled` master switch is seeded `true`. Each call costs ~6K judge tokens. Skipped when `research_sources` is empty (Ragas needs grounding context). Judge model resolved via the `ragas_judge_model` pin (the `cost_tier='budget'` resolution was removed in PR #1907). Judge + embedding calls dispatch through the LiteLLM dispatcher when a pool is wired (`_DispatcherChatModel` / `_DispatcherEmbeddings`, poindexter#826; the #1910 JSON-mode constraint rides `response_format={"type": "json_object"}`); direct langchain-ollama only as the pool-less fallback. Advisory when enabled.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |

### Aggregation

Inside `MultiModelQA.review()` around line 485:

1. **Filter** — only reviewers with `score > 0` count toward the
   weighted average (`scored_reviews` at line 496). A skipped reviewer
   doesn't drag anything down.
2. **Weighted average** — weights are keyed by `provider`, all
   DB-tunable via `app_settings`:
   - `programmatic` → `qa_validator_weight` (default 0.4)
   - `anthropic` / `google` / `ollama` → `qa_critic_weight`
     (default 0.6)
   - `consistency_gate` / `vision_gate` / `web_factcheck` /
     `url_verifier` → `qa_gate_weight` (seeded 0; the code's fallback is 0.3)
   - `deepeval` (brand-fab, g-eval, faithfulness) → 0.5 fallback
     (no dedicated weight key yet — the rails are advisory while
     we calibrate against published-post archives, so the
     fallback weight is the intentional default)
   - `guardrails` (brand, competitor) → 0.5 fallback (same
     calibration posture as the deepeval rails)
   - `ragas` (single combined eval) → 0.5 fallback (default-off so
     it doesn't normally enter the average; flips on once the
     operator opts in to the RAG-quality signal)
3. **Direct warning penalty** — `final_score -= warning_count ×
content_validator_warning_qa_penalty` (default 3 pts/warning, line
   524). GH-91 fix: this lands on the final score, not the validator
   sub-score, so 9 warnings shave 27 pts instead of 11.
4. **Asymmetric vetoes** — `_reviewer_vetoes()` at line 553. Most
   non-approved reviewers veto outright. The `internal_consistency`
   gate is asymmetric: its non-approval only counts as a veto if its
   own score is < `qa_consistency_veto_threshold` (seeded 30). A flaky
   "I think section 1 contradicts section 3" report from the critic
   model won't kill an otherwise 85-scoring post.
5. **Fact-check override** — if Layer 2 rejected for
   `known_wrong_fact`-only and the `web_factcheck` reviewer approved
   the claim, the validator's rejection is reversed (line 568). **On the
   live graph_def path** this rescue is restored in `qa.aggregate` via
   `_qa_rail_common.known_wrong_fact_rescued` (driven by the
   `qa_known_wrong_fact_only` flag that `qa.programmatic` sets) — see the
   "`known_wrong_fact` web-rescue" subsection under Pipeline ordering
   (Glad-Labs/poindexter#661).
6. **Final decision** — `approved = all_passed and final_score >=
qa_final_score_threshold` (default 70).

> **Live-path note.** Items 1, 2, 4 (the non-advisory veto), 5, and 6
> are mirrored on the live graph_def path by
> `_qa_rail_common.aggregate_rail_reviews` (called from `qa.aggregate`).
> The provider→weight buckets are identical. Item 3 (the warning penalty)
> and the consistency low-score escape in item 4 live only in the legacy
> `review()` and are intentionally not ported (the rail aggregation is
> quality-canary-validated, not parity-checked — see `_qa_rail_common`).
> The restored `qa.consistency` rail is advisory on the live path until
> graduated; the `qa.topic_delivery` / `qa.citations` rails are seeded
> advisory-first and graduate to vetoes via `required_to_pass=true`.

### Degraded-pool guard

When the cross-model critic is unreachable (Ollama down, model not
pulled, timeout), `_review_with_cloud_model()` first tries the
`qa_fallback_critic_model` (default `qwen2.5:32b`). If that also fails,
`cross_result` is None and the orchestrator sets `critic_skipped = True`
(line 367). At aggregation time, the final score collapses back to the
validator's raw score (line 561) — the system does **not** pretend the
critic passed. A `critic_fallback` audit-log event is also emitted so
the degradation shows up on the `/pipeline` dashboard instead of
silently rotting.

The same "skip, don't veto" pattern applies to every other LLM-backed
reviewer (`topic_delivery`, `internal_consistency`, `image_relevance`,
`rendered_preview`, `web_factcheck`). They return `None` on
unavailability and are dropped from `scored_reviews`. Combined with the
`score > 0` filter, this means a fully-degraded environment with only
the validator running still produces a coherent score, instead of
artificially passing because all the critics returned 0. Skipping is not
the same as staying quiet: `rendered_preview` and `web_factcheck` also say
WHY there is no review (`_check_rendered_preview_outcome`,
`_web_fact_check_outcome`), so a dark leg raises a finding instead of reading
as switched off.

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

#### The critic reviewed its own instructions (fixed 2026-12-24)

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

### Rewrite loop (legacy — removed in atom-cutover #355)

> **Retired stage — live path has a bounded rescue cycle instead.** The
> unbounded rewrite loop described below was owned by the `cross_model_qa`
> stage, which #355 deleted. In its place the live `canonical_blog`
> graph*def has a `qa.rewrite` rescue node: `qa.aggregate` branches to
> `qa.rewrite` only for a \_rescuable* reject (soft critic veto or
> below-threshold score — never fabrication/gate/`missing_required`), which
> gets one targeted revision pass, then re-enters from `qa.programmatic`.
> Hard rejects halt immediately. The rescue cycle is bounded by
> `qa_rewrite_attempts` vs `qa_rewrite_max_attempts` (default 2). The
> description below is retained as the historical cross_model_qa reference.

Owned by the stage, not the orchestrator:
`src/cofounder_agent/poindexter/services/stages/cross_model_qa.py`. When
`MultiModelQA.review()` returns `approved=False` AND
`aggregate_issues_to_fix()` finds at least one blocking issue, the
stage calls `_rewrite_draft()` with the `qa.aggregate_rewrite`
prompt (in `prompts/content_qa.yaml`). The prompt feeds every
flagged issue (validator + LLM critics + consistency checker) into a
single targeted rewrite — minimum changes, same structure, same
length within 10%. Up to `qa_max_rewrites` attempts (default 2). A
topic-delivery failure bails immediately — those can't be patched.

If the primary writer returns less than 50% of the original length
(thinking-mode models eating their token budget on `<think>` tags),
the rewrite falls back to `qa_fallback_writer_model` (default
`gemma3:27b`) and emits a `writer_fallback` audit event.

**Rewrite-loop placeholder scrub (2026-05-25).** Every rewriter
output is run through `scrub_unresolved_placeholders()` from
`resolve_internal_link_placeholders.py` before the next QA pass.
Without it, the rewriter LLM can re-emit `[posts/<uuid>]` patterns
the template-stage-4 resolver already cleaned — the
`unresolved_placeholder` validator rule then fires `critical`,
which forces ANOTHER rewrite, which leaks again, until
`qa_max_rewrites` burns out and the post is rejected with score=0.
The scrub also runs once defensively before the first QA pass to
cover the case where the resolver stage bailed (no pool / DB error).
Strip-only is the right tool here: preserving a hypothetical
cross-link matters less than escaping the rewrite cycle, and the
resolver at template stage 4 already had its lookup-and-link shot
at the original draft.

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

## What still slips through

- **Plausible-but-wrong factual claims** that don't trigger a regex
  rule, aren't named in the `fact_overrides` table, and don't trip the
  LLM critic or the web fact-check. The web gate is a fuzzy term-match,
  not real verification — it confirms "the words appear together
  somewhere on the web" rather than "the claim is true".
- **Fabricated reasoning** the critic doesn't catch — a coherent
  argument built on top of one false premise reads as internally
  consistent. The consistency gate looks for self-contradiction, not
  truth.
- **Stylistic AI-tells** the filler-phrase list doesn't yet cover.
- **Hallucinated libraries with names that happen to look real** — a
  fake `pyrequests-async` package name beats both the stdlib list and
  the top-500 PyPI list.
- **Prompt-level fabrication discipline** in the public OSS release.
  The freemium prompt gap is intentional; production-grade
  fabrication-avoidance language ships in Glad Labs Premium Prompts.
- **Taste.** A draft can clear every rail and still be one the operator
  rejects: off topic, dull, a theme the blog has already covered, or someone
  else's work told as our own. On glad-labs the auto-publish gate passed 24
  drafts in 90 days and the operator rejected 9 of them (2026-10-17).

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

## Judge model identity (2026-09-09)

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
