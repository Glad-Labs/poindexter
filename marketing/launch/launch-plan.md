# Poindexter Launch Plan

**Goal:** get Poindexter in front of the people who'd actually run it — solo operators, self-hosters, local-AI enthusiasts — using pre-written artifacts instead of performance, inside a 9pm–1am work window.

**The division of labor, up front:** Claude drafts every piece of writing in this plan. Your job is three things only: record what's on your screen, edit drafts for truth, and press buttons. Estimated _your-time_ is listed on every task. Nothing here requires charisma.

**Short on time?** [`checklist.md`](checklist.md) is this plan boiled down to
one page, in the order to do things.

---

## Operating rules

1. **One task per night.** Each task below fits in one 9pm–1am session (most take far less). Never start two.
2. **Product freeze.** No new features until Phase 2 is complete. Bug fixes only. The product stopped being the bottleneck months ago.
3. **The tripwire (replaces a deadline).** You said no deadline — fine. Instead: **launch goes live the first Tuesday after the last Phase 1 checkbox is ticked.** No re-polishing pass, no "one more thing." The tripwire is the deadline.
4. **Launch days are phone-compatible.** Posting takes 2 minutes from your phone. Comment replies can happen at lunch and after bedtime. No launch step requires daytime desk hours.
5. **When in doubt, ship the honest version.** The README's register — real numbers, real rough edges — is the voice for everything. It's also the one you don't have to fake.

---

> **Status as of 2026-09-16** (audited against the repo, not from memory):
> **1.4 the copy pack is DONE** — all five artifacts exist, and every factual
> claim in them has been verified against the live system (stack#3818/#3819/#3822).
> **1.1 Evening A is DONE** — the capture toolkit is committed at `scripts/demo/`.
> Remaining before launch: **record the demo** (1.1 Evening B, needs you and a
> running stack), **three README items** (demo config, the one-line provenance
> link, embedding the GIF), **the funnel check** (1.3), and the four remaining
> `[FILL]`s in the copy — now down to the 1am failure, the relicensing reason,
> and tooling/subscription spend.

> **Status as of 2026-10-05** (audited against the repo): the "four remaining
> `[FILL]`s" above is out of date, because no `[FILL]` markers are left in the
> copy pack. No demo has been committed (`docs/assets/readme/` has no
> `demo.gif`) and the README doesn't embed one. The field-guide waitlist page is
> built but off. The order to finish in is [`checklist.md`](checklist.md).

> **2026-12-19: the field-guide waitlist is skipped for now.** The story post
> no longer links to it and `/field-guide` stays off, so item 3 of the strategy
> update below and the waitlist decision rule don't apply unless it is turned
> on later ("Turning it on" in `marketing/field-guide/README.md`).

---

## Strategy update — 2026-09-26

A monetization review of the whole repo, audited against the code rather than
from memory. It changes the plan in five places, marked **(changed)** below.
The rest of the plan stands.

### What the review found

- **Distribution, not product, is the bottleneck, and the freeze isn't
  holding.** 271 PRs merged between the freeze above (2026-09-16) and
  2026-09-26, mostly GPU, video and watchdog fixes. The stars were 5 as of the
  copy pack. No Phase 2 box is ticked.
- **The content site can't be the pitch.** Search Console: ~45,500 impressions
  and ~70 clicks lifetime (2026-08-09 audit); the August cohort got 3.4
  impressions per post in its first 21 days and zero clicks. "Run a content
  business from one machine" invites the question "what does yours earn?", so
  the copy must never imply income. It doesn't today; keep it that way.
- **The installable audience is narrow by construction.** A 16 GB+ NVIDIA GPU,
  ~30 GB of models, and 23–45 containers. The audience for _how it was built_
  is much larger and needs none of that.
- **Pro was described five different ways, and three of them were false.**
  Prompts and dashboards were sold as premium but ship free. The README
  captioned the console "ships with the repo" when the mirror strips it. The
  storefront advertised 1,800+ settings (the build had 1,228) and a hardware
  spec the deliverable doesn't contain. **Fixed** in the same PR as this
  update. `marketing/pro-offer.md` is now the one canonical description, with
  the list of every surface that paraphrases it.

### Changes to the plan

1. **(changed) The truth pass is done — keep it done.** Before any launch post
   goes out, re-read `marketing/pro-offer.md` against the Pro repo's latest
   CHANGELOG entry. An HN reader who clones the repo and finds no `/console`
   ends the thread's goodwill in one comment.
2. **(changed) Story-first.** The story post (`copy/01-story-post.md`) becomes
   **the** HN submission: a plain link, not Show HN. r/LocalLLaMA stays the dry
   run before it. Its audience, everyone directing coding agents, is far larger
   than the audience that can run the stack, and it's the strongest thing in
   the pack. The tool is its call to action. The Show HN follows later, or is
   dropped if the story's thread already carries it. The posting notes in the
   story draft are updated to match.
3. **(changed) Give story readers somewhere to go that needs no GPU.**
   **Decided 2026-09-27: the field guide is a Pro perk with a free waitlist,
   not a second product**, so the June spec's single Pro SKU stands. The
   package is in `marketing/field-guide/`: the plan, an outline sourced from the
   repo, a fully drafted sample chapter, and a storefront page at
   `/field-guide` that 404s until you turn it on. Before the guide ships, the
   page is a waitlist ("one email when it ships") and says the guide is coming
   to Pro; after, it sells Pro. The turn-on checklist is in that README, and
   the story's closing paragraph links to the waitlist.
4. **(changed) Make the freeze mechanical, not aspirational.** Until the
   tripwire fires, merge only launch blockers plus the automated sessions
   (dependency review, CLAUDE.md sync, test-health). Everything else waits in
   the issue tracker. The review's two engine follow-ups are already filed and
   can wait there:
   - **stack#4100** — no-GPU "try it tonight" profile. This is the real version
     of 1.2's "kick the tires in 10 minutes" item, and pairs with **#1922**
     (starter profile for 8–16 GB).
   - **stack#4099** — hand-written posts get no video or Shorts. The biggest
     widening of the engine's audience ("you write it, Poindexter ships it
     everywhere"), and the CLI help now stops claiming otherwise.
   - **stack#4101** — Pro's recurring value: a monthly measured model-routing
     update per VRAM tier.
5. **(changed) Money goes on the scoreboard.** Add to Phase 3's monthly
   scoreboard: Pro trials started, trials converted, field-guide waitlist
   signups (if live). **First money milestone: ~18 monthly Pro subscribers
   covers the ~$310/month run cost** (~$69 electricity + API and ~$240
   subscriptions, per the story draft; $19 nets ~$17.55 after Lemon Squeezy's
   5% + 50¢).

### Decision rules at ~90 days after the sweep

- **Story readers fill the field-guide waitlist** → the method is the product;
  write v1 and ship it into Pro, and Poindexter becomes its living case study.
  If waitlisters then don't start Pro trials, a standalone edition is the
  question to reopen, with numbers.
- **Self-hosters install and start Pro trials** → invest in #1922, #4100 and
  #4101, the three things that make Pro worth renewing.
- **Both quiet after the full sweep, including one HN repost** → the plan's
  original rule stands: that's real information. The next conversation is about
  the skill (issue #327), not more channels.

### What not to do

- **No hosted/managed version** — it conflicts with the "zero customer
  service" constraint, and nobody has asked for it yet.
- **No hardware bundle.**
- **No income claims anywhere.**
- **No AdSense work** — at ~70 lifetime clicks it can't move the needle. Record
  the decision #1309 never recorded, and shelve it.

---

## Phase 1 — Prep (≈ 6 evenings, ~8–10 hours of your time)

### 1.1 Demo GIF/video — 2 evenings ~ 3 hrs · **[YOU record, Claude scripts]**

The single highest-value asset you're missing.

- [x] Evening A (DONE 2026-09-16 — `scripts/demo/` committed: build-demo.sh, VHS tape templates, capture-frames.mjs, README): Have a Claude Code session extend `scripts/capture-readme-screenshots.mjs` (or use asciinema + a screen recorder) into a capture plan for the core loop: `poindexter tasks create` → Grafana pipeline filling in → draft landing in approval queue with QA scores → approve → post live on gladlabs.io.
- [ ] Evening B: Record it against your running stack, trim to 30–60 seconds, compress (GIF <10 MB for GitHub, or an MP4 link). Place it directly under the banner in the README.
- Done when: a stranger can watch the full loop without reading a word.

### 1.2 README fixes — 1 evening ~ 1.5 hrs · **[CLAUDE DRAFTS, you review]**

- [x] Retitle away from "factory" → lead with rejection (e.g., "the content pipeline that rejects half of what it writes").
- [x] Put the actual Pro price in the tier table. **(DONE 2026-09-16 — $19/mo / $180/yr now in the table, replacing the "See gladlabs.ai" deferral.)**
- [ ] Add a "kick the tires in 10 minutes" demo config (one small model in every role, clearly labeled demo-quality) for people below 8 GB VRAM or below 30 GB of patience. **(Parked in #4100 by the 2026-09-26 update; not a launch blocker.)**
- [x] Add one line + link in Project Status: built by one person directing AI agents (links to the story post from 1.4). **(line added 2026-09-26; add the story's URL to it the day the story publishes)**
- [x] Enable GitHub Discussions (verified on 2026-09-16) and seed it with 2–3 starter threads (a welcome/intro thread, a "what are you running it on?" thread).

### 1.3 Funnel check — 1 evening ~ 1 hr · **[YOU]**

Before sending traffic, make sure it has somewhere to land.

- [ ] gladlabs.ai: price visible, checkout actually works end-to-end (test it yourself), page loads fast.
- [ ] Newsletter signup works on gladlabs.io; add one to the docs site if trivial.
- [ ] Confirm GitHub repo Insights → Traffic is something you know how to read (it's your scoreboard for the next 90 days).

### 1.4 The launch copy pack — 2 evenings ~ 3 hrs of editing · **[CLAUDE DRAFTS ALL]**

Claude writes all of these; you edit for truth only. Five artifacts:

- [ ] **The story post** (canonical, on gladlabs.io dev diary): _"One person, ~10,500+ commits, zero hand-written code: a year of directing Claude Code to build a content pipeline."_ This is your best material — the thing you've been calling your fraud is the hook. Honest about what worked and what was painful.
- [ ] **Show HN submission**: title options + a first-comment written in your register (who you are, why local-first, why it rejects half its drafts, what's rough). Show HN norms: it must be something people can try, no signup wall — you're fine on both.
- [ ] **r/LocalLLaMA post**: leads with the cross-family QA design (gemma3 writes, phi4 criticizes — biases don't cancel), exact models and VRAM numbers. That sub rewards precisely this level of detail.
- [ ] **r/selfhosted post**: leads with Docker, the watchdog daemon, self-healing, DB-as-config, S3-push output. Different audience, different hook.
- [ ] **The FAQ crib sheet** (private, for you): pre-written answers to the predictable comments — "isn't this just slop generation?", "why not write it yourself?", "did an AI write this reply?", licensing, benchmark asks, "what's the catch with Pro?". You will be answering these at 10pm after a full day of job and kids; the crib sheet means you're never improvising while exhausted. This is the confidence prosthetic.

**Phase 1 exit → tripwire arms:** launch is the first Tuesday after all boxes above are ticked.

---

## Phase 2 — The launch sweep (3 "on" days + 2 quiet evenings, spread over ~2–3 weeks)

Staggered on purpose: each post is a feedback dry-run for the next, and simultaneous cross-posting splits attention and reads as spam.

### 2.1 Launch #1: r/LocalLLaMA — evening-friendly dry run

- [ ] Re-read the sub's current self-promo rules the night before (they shift; open-source + technical detail is the safe lane).
- [ ] Post at ~9pm your time (the sub is global; timing barely matters). Engage that night, check phone next morning and at lunch.
- What you learn here (questions asked, objections raised) gets folded into the HN first-comment before launch #2.

### 2.2 Launch #2: Show HN — the big one, ~4–7 days later

> **(changed 2026-09-26)** Submit the **story post** here as a plain link, not the Show HN — see "Strategy update" item 2. The timing, first-comment and repost advice below still applies.

- [ ] Night before: publish the story post on gladlabs.io (canonical) — HN gets that link. Syndication to dev.to follows in 2.3.
- [ ] Night before: final read of submission + first-comment, crib sheet on your phone.
- [ ] Submit **Tue/Wed/Thu ~8–10am ET from your phone** (2 minutes — this is the one daytime action in the whole plan; conventional wisdom on timing, not gospel).
- [ ] Post your prepared first comment immediately after submitting.
- [ ] Check at lunch and breaks; real engagement session that night 9pm–1am. One day of presence, then you're released.
- [ ] If it stalls (<10 points, little discussion): that's normal, not a verdict — HN's own FAQ allows a small number of reposts for stories that got no significant attention. Wait 3–4 weeks, improve the angle from what Reddit taught you, repost once.

### 2.3 Launch #3: r/selfhosted + the story post — the following week

> **(changed 2026-09-26)** The story post already went out in 2.2, so this step is r/selfhosted plus, optionally, the Show HN for the tool.

- [ ] Syndicate the story post to dev.to with the canonical link (it was published on gladlabs.io before 2.2).
- [ ] Post to r/selfhosted (their audience loves a well-tested self-hosted alternative to SaaS).
- [ ] The story post is also independently HN-submittable later — it's a second lottery ticket, separate from the Show HN.

### 2.4 The quiet sweep — 1–2 evenings, zero social exposure · **[CLAUDE DRAFTS PRs/blurbs]**

Pure introvert channels — submission forms and pull requests, no performing, and they compound for years:

- [ ] PR to **awesome-selfhosted** (read their CONTRIBUTING first — strict criteria, but your year of history and test suite are exactly what they filter for).
- [ ] Relevant **awesome-\*** lists: Ollama, LangGraph/LangChain, AI-agents lists.
- [ ] **alternativeto.net** listing — position as self-hosted alternative to Jasper/Copy.ai.
- [ ] **selfh.st** weekly roundup submission; **Console.dev** devtools newsletter submission form; Ollama community Discord showcase channel; LangChain community showcase if open.

---

## Phase 3 — The sustainable loop (~2–3 hrs/week, indefinitely)

This is the part sized for real life. Three habits, nothing else:

1. **First-10-users white glove.** Anyone who opens a Discussion, issue, or installs it gets a real, prompt, warm reply. Ten actual users teach you what Pro should be; they are worth more than 10,000 pageviews. This is the highest-ROI hour of your week.
2. **One dev-diary post a month** — Claude drafts it from your changelog + whatever you fought with that month; you edit for truth; syndicate to whichever channels responded in Phase 2. Release-note posts to r/selfhosted when there's a meaty release.
3. **Scoreboard, monthly, 15 minutes:** GitHub stars + traffic + clones, Discussions activity, newsletter signups, Pro page clicks, **Pro trials started and converted, field-guide waitlist signups (if live)**. Pageviews on gladlabs.io are explicitly **not** on the scoreboard. First money milestone: ~18 monthly Pro subscribers covers the run cost (see "Strategy update" item 5).

---

## What the next 90 days should tell you

- **Good signal:** 100+ stars, a handful of real installs asking questions, first newsletter subscribers, any Pro inquiry. → Double down on whatever channel produced the users.
- **Mixed signal:** stars but silence — people find it interesting but aren't running it. → The friction is setup cost; invest in the 10-minute path and a hosted demo, not new features.
- **Silence everywhere after the full sweep including one HN repost:** that's real information a year of building couldn't give you — the self-hosted content-automation market may be too small. Then the pivot conversation is about the _skill_ (you directing AI agents to production quality is consultable, tonight, without an audience), not more channels. But you don't get to conclude this until the sweep is actually done.

---

## Total cost of this plan

|         | Your hours | Calendar              |
| ------- | ---------- | --------------------- |
| Phase 1 | ~8–10      | ~2 weeks at your pace |
| Phase 2 | ~8–10      | ~2–3 weeks            |
| Phase 3 | 2–3/week   | ongoing               |

Roughly five weeks of evenings, three days of being visible, everything pre-written before anyone can see you. That's the whole price of finding out whether a year of work has a market.
