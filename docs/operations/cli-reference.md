# Poindexter CLI Reference

**Last Updated:** 2026-12-23

The `poindexter` command is installed as a console script when you
`pip install -e src/cofounder_agent`. It's the primary operator
interface for everything you'd otherwise do by hand with `psql` or
`curl`.

> **Operator hosts that run the stack from a deploy clone (Linux)** install
> the CLI with `bash ~/.poindexter/deploy/glad-labs-stack/scripts/linux/install-host-cli.sh`
> instead. That makes `poindexter` run the **deployed** code, the same tree
> the worker bind-mounts, and keeps its dependencies on the deployed
> `poetry.lock`. An editable install of a working checkout runs that
> checkout's code. That's right for developing the CLI and wrong for
> operating the stack: many commands call service code in-process, so a
> checkout that has fallen behind `main` quietly runs old behaviour. See
> [the host CLI surface](ci-deploy-chain.md#the-host-poindexter-command).

All commands take `--help` for inline documentation. This page explains the
groups you will use most. The complete list (every command, argument and
option, generated from the CLI itself) is the
[CLI command index](../reference/cli-commands.md).

---

## Quick reference

| Command group | What it does                                                                                                           |
| ------------- | ---------------------------------------------------------------------------------------------------------------------- |
| `setup`       | First-run wizard — generates secrets, tests DB, writes bootstrap                                                       |
| `memory`      | Query and write the shared pgvector memory store                                                                       |
| `tasks`       | Manage the content pipeline task queue                                                                                 |
| `posts`       | Query and manage published/draft blog posts                                                                            |
| `settings`    | Read and write `app_settings` (DB-first config)                                                                        |
| `costs`       | Pipeline spending and operational metrics                                                                              |
| `vercel`      | Vercel deployment status via the REST API                                                                              |
| `pro`         | Operate the Pro delivery chain — subscription status, reconcile sync, GitHub access link/unlink                        |
| `newsletter`  | Newsletter signup path — pull the Resend signup segment into `newsletter_subscribers`, run the signup canary           |
| `schedule`    | Scheduled-publish queue (batch/list/show/shift/clear/at) + publish-approval gate (approve/reject/pending/show-pending) |
| `topics`      | Topic discovery — sweep a niche, rank/resolve/reject its batch, and manage niches (goals, sources, scope)              |
| `gates`       | HITL pipeline gates — approve/reject/pending/show + list/set toggles                                                   |
| `migrate`     | Schema migration runner (status / up / down)                                                                           |
| `game`        | Claim the GPU for a bounded window — parks GPU services, pauses pipeline GPU work ([game-mode.md](game-mode.md))       |

Run `poindexter --help` for the top-level list and
`poindexter <group> --help` for subcommands.

> **Deprecated flat aliases (#1652).** The former top-level verbs
> `approve` / `reject` / `list-pending` / `show-pending` (now under `gates`),
> `approve-publish` / `reject-publish` / `list-pending-publish` /
> `show-pending-publish` (now under `schedule`), `publish-at` (now
> `schedule at`), and the singular `post` group (now `posts`) still work as
> **hidden, deprecated aliases** — each prints a one-line deprecation notice to
> stderr and delegates to its grouped command. Update scripts to the grouped
> form; the aliases will be removed in a later cleanup.

---

## `setup`

First-run wizard. Generates secrets, tests DB connectivity, and writes
`~/.poindexter/bootstrap.toml`.

```bash
poindexter setup                # Interactive wizard
poindexter setup --auto         # Quick-start path: the Docker stack's own Postgres
poindexter setup --check        # Validate an existing bootstrap.toml
poindexter setup --force        # Rewrite bootstrap.toml, keeping the secrets it holds
poindexter setup --db-url postgresql://...   # Non-interactive, your own Postgres
```

`--auto` must run from a Poindexter checkout: it starts the
`postgres-local` service of the compose file `scripts/start-stack.sh`
launches (in the same compose project) and points `bootstrap.toml` at
it, so the CLI and every container share one database. It also
generates every secret that compose file requires, including
`poindexter_secret_key`. `--force` never regenerates a secret the file
already holds — Postgres keeps the password its volume was initialised
with, and encrypted settings need the key they were written with. Use
`--check` in CI to validate that an operator's config is well-formed.

---

## `memory`

Semantic memory store (pgvector). Shared spine for all agents.

### `memory search <query>`

Semantic search across the memory store. Top-k cosine similarity.

```bash
poindexter memory search "how do we handle hallucinations"
poindexter memory search "retention policy" --min-similarity 0.7 --limit 10
poindexter memory search "deploy" --source-table audit --writer brain
poindexter memory search "topic" --json
```

Flags:

- `--writer TEXT` — filter by writer (e.g. `brain`, `claude`, `operator`)
- `--source-table TEXT` — filter by source (`brain`, `audit`, `posts`, `memory`, `claude_sessions`, `issues`)
- `--min-similarity FLOAT` — default 0.3
- `--limit INT` — default 10
- `--json` — machine-readable JSON

### `memory status`

Aggregate counts per `source_table` and per `writer`.

```bash
poindexter memory status
poindexter memory status --json
```

### `memory store`

Store a memory note.

```bash
poindexter memory store --text "Decision: use Ollama-only" --writer operator --tag decision --tag ollama
poindexter memory store --file notes.md --writer operator
```

Flags:

- `--text TEXT` or `--file PATH` — content source (pick one)
- `--writer TEXT` — required
- `--source-id TEXT` — stable id; storing the same id again replaces the note
- `--source-table TEXT` — defaults to `memory`
- `--tag TEXT` — a label; repeat it for more than one

### `memory embed <text>`

Print the raw 768-dim embedding vector for debugging.

```bash
poindexter memory embed "hello world" --json
```

### `memory backfill-posts`

Embed published posts into pgvector (source_table='posts') now, instead of waiting
for the hourly pass. A post whose text has not changed is skipped. `--since` takes a
window (`12h`, `7d`, `1y`) or `all`; the default is `7d`.

```bash
poindexter memory backfill-posts --dry-run
poindexter memory backfill-posts --since 30d
```

---

## `tasks`

Content pipeline task queue.

### `tasks list`

```bash
poindexter tasks list                              # Most recent 20
poindexter tasks list --status awaiting_approval   # Queue for review
poindexter tasks list --limit 50 --json
```

### `tasks get <task_id>`

```bash
poindexter tasks get 842                # by numeric id
poindexter tasks get 7038e408           # prefix match on UUID
poindexter tasks get 842 --content      # include full post body
poindexter tasks get 842 --json
```

### `tasks qa <task_id>`

What each QA check said about the task's latest draft: the verdict, the score
against the bar, then one row per check. The checks that can block a post come
first, then the advisory ones, objections first in each. An advisory check
that failed shows as `warn`, since it cannot block. A check that ran with
nothing to judge (no claims to fact-check, no citations) shows as `n/a` with
no score: its stored 0 is not a verdict.

```bash
poindexter tasks qa 7038e408            # prefix match on UUID
poindexter tasks qa 7038e408 --json     # the same, from GET /api/tasks/{id}/qa
```

It reads the task's newest `qa_pass_completed` row in `audit_log`, the same
rows the QA Rails board aggregates, and exits 1 when the task has not been
through QA yet.

### `tasks create <topic>`

Queue a new content task.

```bash
poindexter tasks create "Self-hosting Qwen 3 on a 5090" \
  --category technology \
  --audience "self-hosting developers" \
  --keyword "self-hosted AI" \
  --style journalistic \
  --tone analytical \
  --length 2500 \
  --niche starter-blog
```

`--niche` names the niche the post belongs to (`poindexter topics niche list`;
a fresh install seeds `starter-blog`). A post can only be published once its
task has one: without it the task still generates and `tasks approve` still
succeeds, but nothing is staged for publishing, and `approve` prints a warning
saying so. An unknown slug fails the request with the list of known niches.

It first waits for the worker API to answer — up to
`--wait-for-worker` seconds (default 180; `0` fails fast) — because the
worker spends about a minute booting after `start-stack.sh up -d`, and the
quick start queues a task right after starting the stack.

### `tasks approve <task_id>` / `tasks reject <task_id>`

```bash
poindexter tasks approve 842
poindexter tasks reject 842 --feedback "Off-topic for the brand" --retry
poindexter tasks reject 842 --feedback "Duplicate topic" --final
```

`--feedback` is required on reject — the worker API enforces it.

`--retry` (the default, with a warning when omitted) sets
`rejected_retry`: the regen flow re-claims the task, re-runs the
pipeline with your feedback, and it lands back in `awaiting_approval`.
`--final` sets `rejected_final`: terminal, no regen.

**Changed your mind after a `--retry`?** Re-run the reject with
`--final` — the endpoint permits the `rejected_retry → rejected_final`
escalation (and re-finalizing a `rejected_final` task is an idempotent
no-op), so a duplicate/off-brand topic can be closed out without a
manual DB update. The escalation races the regen claim: once the flow
has picked the task up (`in_progress`) you get a 409 — wait for it to
land back in `awaiting_approval` and reject `--final` there.
Re-rejecting an already-rejected task with `--retry` stays a 409;
re-queueing is the regen flow's job.

### `tasks publish <task_id>`

Manually publish an approved task (normally handled automatically on
approval, but this is the manual override).

---

## `posts`

Published/draft blog post management.

### `posts create`

Upload a finished markdown post you wrote by hand — the **manual** counterpart
to the AI pipeline (the `create_post` MCP tool / `POST /api/tasks`, which
_generates_ a post from a topic). You supply the body; a complete `posts` row is
inserted directly and no writer LLM runs.

```bash
# Body from a file; title taken from the first markdown H1 in the file
poindexter posts create --from-file my-post.md --niche ai_ml

# Body piped via stdin, explicit title, routed to the approval queue
cat my-post.md | poindexter posts create \
  --title "Why Docker Changed Everything" \
  --niche pc_hardware --status awaiting_approval

poindexter posts create --from-file my-post.md --niche gaming --json
```

The body is **required** (from `--from-file PATH` or stdin); an empty body fails
loud. Flags:

- `--from-file PATH` — markdown file to upload. Omit to read the body from stdin.
- `--title TEXT` — post title. Omit to derive it from the first markdown `# H1`
  in the body; if neither is present the command fails loud.
- `--slug TEXT` — URL slug. Omit to derive from the slugified title plus a short
  random suffix.
- `--niche SLUG` — stored in `metadata.niche_slug` (e.g. `ai_ml`, `gaming`,
  `pc_hardware`). Omitting it warns — niche-gated publishing skips a post with no
  niche.
- `--excerpt TEXT` — optional excerpt / SEO description.
- `--status {draft,awaiting_approval}` — initial status (default `draft`).
  `awaiting_approval` routes it into the approval queue.
- `--media A,B` — media this post wants (`podcast`, `video`, `video_short`;
  `short` is an alias for `video_short`). Defaults to
  `default_media_to_generate`. **Recorded only, not yet rendered:** the media
  pipeline renders from a source pipeline task and its Stage-1 scripts, which a
  hand-written post doesn't have (stack#4099). For a podcast today, publish
  the post and call
  `POST /api/podcast/generate/{post_id}`.
- `--force` — bypass the semantic dedup guard **and** idempotency.
- `--json` — machine-readable output.

Two safety rails, shared with the AI path:

- **Semantic dedup** — the resolved title is checked against already-published
  posts and refused if cosine similarity ≥ `create_post_dedup_threshold`
  (default `0.75`). Re-run with `--force` to override.
- **Idempotency (#338)** — a key derived from `body + operator` makes an
  accidental same-file re-upload within
  `cli_post_create_idempotency_window_minutes` (default 30) return the existing
  post instead of a duplicate; an edited body is a new post. `--force` bypasses
  it, or set `cli_post_create_idempotency_enabled=false` to disable.

### `posts list`

```bash
poindexter posts list
poindexter posts list --include-drafts --limit 50 --offset 100
poindexter posts list --json
```

### `posts search <query>`

```bash
poindexter posts search "docker"                   # substring on title+content
poindexter posts search "docker" --semantic        # pgvector similarity
poindexter posts search "docker" --limit 10 --json
```

### `posts get <slug>`

```bash
poindexter posts get my-post-slug
poindexter posts get my-post-slug --content        # include body
poindexter posts get my-post-slug --json
```

### `posts publish <post_id>` / `posts archive <post_id>` / `posts unpublish <post_id>`

```bash
poindexter posts publish 481           # status='published', dated now (a post that
                                       # is already published keeps its date)
poindexter posts archive 481           # status='archived' (soft delete), and off
                                       # the live site
poindexter posts unpublish 481         # status='draft', its task back to 'approved',
                                       # and off the live site
```

`archive` and `unpublish` both remove the page and drop the post from the
listings, feed and sitemap before the command returns. Use `unpublish` to roll
back a bad publish you mean to fix, and `archive` to file a post away. If the
change was saved but the site could not be updated, the command prints a warning,
and the scheduled export jobs retry within 30 minutes. `unpublish` on a post that
isn't published reports `No change`. It is also exposed as
`POST /api/posts/{post_id}/unpublish`.

### `posts retitle <post_id> <title>`

```bash
poindexter posts retitle 481 "Why Docker Changed Everything"
```

Useful when you need to fix a title without going through the full
approval queue again (e.g. remove a first-person pronoun caught late).

### `posts edit-body <slug>`

```bash
# Surgical fix: must match exactly once (or pass --all)
poindexter posts edit-body my-post --find "8 GB" --replace "16 GB"

# Replace the whole body, and the SEO title + excerpt with it
poindexter posts edit-body my-post --from-file rewrite.md \
  --seo-title "New title" --excerpt "One-line summary."

# Open the stored markdown in $EDITOR; --dry-run shows the change and stops
poindexter posts edit-body my-post --dry-run
```

Edits a post's stored markdown (it reads `GET /api/posts/{slug}?format=markdown`,
never the rendered HTML) and writes it through `PATCH /api/posts/{id}`, which
re-exports a published post and refreshes the site cache. The edit is live
when the command returns. `--seo-title`, `--seo-description` and `--excerpt`
work alone too, for a meta-only change. Before writing, the pre-edit post is
saved as JSON under `~/.poindexter/backups/posts/` (`--backup-dir` overrides).
A body edit that leaves the old excerpt in place prints a warning, because
listings, RSS and social cards show the excerpt. For drafts still awaiting
approval use `tasks edit-body`, which edits the draft store instead.

### `posts seo-titles`

```bash
poindexter posts seo-titles           # list only
poindexter posts seo-titles --json
poindexter posts seo-titles --apply   # write the listed replacements
```

Lists published, scheduled and staged posts whose SEO `<title>` is over 60
characters, each with the replacement publish would pick today: the search
title `seo.generate_all_metadata` wrote for the post's task, or the title's
head at a natural break ("Head: tail" becomes "Head"). A generated title is
skipped when it is not a complete title (20-60 chars, brackets closed, not a
section label), is the page title cut mid-phrase, or echoes the topic. A post
with no complete replacement is listed with a pointer to
`posts edit-body --seo-title`. It calls no model. `--apply` writes each change
through `PATCH /api/posts/{id}`, so a published post goes live as it is
written. Until 2026-10-30 publish stored the page title as the SEO title,
which is the backlog this clears.

---

## `settings`

Read and write `app_settings` — the DB-first config plane.

### `settings list`

```bash
poindexter settings list
poindexter settings list --category quality         # filter by category
poindexter settings list --search threshold         # substring match
poindexter settings list --include-inactive         # show disabled keys
poindexter settings list --limit 100 --json
```

### `settings get <key>`

`--reveal` decrypts an `is_secret` row and prints the bare plaintext to
stdout (a warning goes to stderr), so it's safe to capture in a script —
e.g. a webhook HMAC test-fire. Without `--reveal`, encrypted values stay
redacted as `******* (encrypted)`.

```bash
poindexter settings get qa_final_score_threshold
poindexter settings get cli_oauth_client_id --json
poindexter settings get lemon_squeezy_webhook_secret --reveal   # decrypt for a test-fire
```

### `settings set <key> <value>`

Upsert — creates if missing (with `--allow-new`), updates if present.

`--category` and `--description` are written **only when you pass them**.
A bare `settings set <key> <value>` changes the value (and re-activates a
disabled row) and nothing else:

|                         | flag passed                | flag omitted                                                                                        |
| ----------------------- | -------------------------- | --------------------------------------------------------------------------------------------------- |
| existing key            | overwrites the row's value | keeps the row's own value                                                                           |
| new key (`--allow-new`) | uses it                    | category is resolved from the key (the same answer the boot seeder gives); description starts empty |

`--description ""` clears a description (not with `--secret`, whose write
always keeps an existing one); `--category general` files a key under
`general` on purpose. Both used to be silently defaulted (`general` /
empty), which re-filed every key you touched and blanked its description —
see the history note in `settings_set`'s docstring.

Category is display-only (it groups the console's settings sidebar), and
the worker re-derives every row's category from its key on each start
(`services/settings_categories.py`, applied by `seed_all_defaults`). So an
explicit `--category` that the resolver disagrees with holds only until the
next worker start. To file a key somewhere permanently, add an override or
prefix rule to `settings_categories.py` instead.

`--secret` stores the value **encrypted at rest** (pgcrypto) and flags the
row `is_secret=true`, routing through the same path as the per-surface
`<surface> set-secret` commands. The plaintext is never echoed back, and
`--allow-new` is implied (operator credentials aren't phantom-key-guarded).
A **new** secret is filed under `secrets` unless you pass `--category`; an
**existing** row always keeps its category (the encrypted write never
re-files a row), and a differing `--category` prints a warning saying it
was not applied. The confirmation line reports the category the row actually
holds. Read one back with `settings get <key> --reveal`.

```bash
poindexter settings set qa_final_score_threshold 75          # value only; category + description untouched
poindexter settings set qa_gate_weight 0 --category quality --description "Gates are veto-only, not scored"
poindexter settings set qa_new_threshold 0.5 --allow-new     # new key, filed under 'quality' (resolved from `qa_`)

# Encrypted secrets — generic app_settings keys with no dedicated surface row:
poindexter settings set google_oauth_client_secret '<value>' --secret
poindexter settings set acme_api_token '<value>' --secret --category integrations
```

### `settings disable <key>` / `settings enable <key>`

Soft-delete a setting (`is_active=false`) while preserving the value.

```bash
poindexter settings disable feature_x_enabled
poindexter settings enable feature_x_enabled
```

---

## `costs`

Spend and operational metrics.

### `costs budget`

Month-to-date spend vs. the configured monthly budget.

```bash
poindexter costs budget
poindexter costs budget --json
```

### `costs operational`

Task counts, worker state, websocket connections.

```bash
poindexter costs operational
poindexter costs operational --json
```

---

## `vercel`

Vercel deployment status via the Vercel REST API. Requires
`vercel_token` in `app_settings`.

```bash
poindexter vercel deployments
poindexter vercel deployments --limit 10 --target production
poindexter vercel production           # Latest production deploy
poindexter vercel domains              # Linked domains
```

---

## `pro`

Operate the Poindexter Pro pay→deliver chain (glad-labs-stack#3216):
Lemon Squeezy subscriptions in, GitHub collaborator access to the private
`poindexter-pro` repo out. The scheduled sync handles the steady state;
these commands are for status checks and the manual username-link path.

> `poindexter premium` (machine-side license-key activation) was retired
> 2026-08-24 — it stamped `premium_*` settings that nothing read. There is
> no license key to activate anymore; buying Pro gets you a GitHub invite.
> The old name survives one release as a hidden stub that prints this
> pointer and exits non-zero.

### `pro status`

```bash
poindexter pro status
poindexter pro status --limit 10 --json
```

Shows delivery config presence, subscription counts, and recent
subscription rows.

### `pro sync`

Runs one reconcile pass NOW (ignores `pro_delivery_enabled` — invoking
the command is the operator intent).

```bash
poindexter pro sync
```

### `pro link <sub> <github-username>`

Attaches a buyer's GitHub username and delivers access immediately.
`<sub>` is a subscription id, id prefix, or customer email — this is the
manual half of delivery when Lemon Squeezy doesn't hand the sync a
username (the `pro_delivery_action_needed` finding names the exact
command to run).

```bash
poindexter pro link 8f3a buyer-github-handle
```

### `pro unlink <sub>`

Revokes repo access and detaches the GitHub account.

```bash
poindexter pro unlink 8f3a
```

---

## `newsletter`

Operate the newsletter signup path. The public site's form captures each
signup into a Resend segment (the site cannot reach the worker, which has no
public ingress), and `SyncNewsletterAudienceJob` pulls that segment into
`newsletter_subscribers` every 15 minutes. These commands run the same
service functions now. Design and opt-out rules:
[newsletter-signup-capture.md](../architecture/newsletter-signup-capture.md).

### `newsletter sync`

Pulls the segment named by `resend_audience_id` now. New contacts become
subscribers, opt-outs made in Resend are applied, and an address unsubscribed
here is never re-subscribed. `--dry-run` reports what would change and writes
nothing; run it before a backfill. Exits non-zero on any error.

```bash
poindexter newsletter sync --dry-run
poindexter newsletter sync
poindexter newsletter sync --json
```

### `newsletter canary`

Signs a Resend test inbox up through the public signup endpoint, checks with
the worker's key that it reached the segment the worker pulls, then deletes
it. Each run sends one welcome email to the test inbox. Without `--url` it
uses `newsletter_signup_canary_url`, which also switches on the daily
`ProbeNewsletterSignupJob`. Exits non-zero, naming the cause, when the signup
is not captured.

```bash
poindexter newsletter canary --url https://<site>/api/newsletter/subscribe
poindexter newsletter canary --json
```

---

## `topics`

Operator commands for topic discovery. Topics are found per **niche**, in
**batches**: a sweep collects candidates from the niche's sources, ranks them
against the niche's goals, and opens one batch (`batch_size` candidates). One
candidate from the batch becomes a content task.

Sweeps run on their own (`run_niche_topic_sweep`, every 30 minutes, subject to
the niche's cadence floor and to there being no batch already open). What
happens to an open batch depends on `topic_auto_resolve_enabled`:

- **`true`** (the seeded default): the `topic_auto_resolve` job promotes the
  top-ranked candidate, at most `topic_auto_resolve_max_per_cycle` batches per
  run and one per niche every `topic_auto_resolve_niche_cooldown_hours`. You
  can still re-rank or reject a batch before it fires.
- **`false`**: batches wait for you. Use the commands below.

A batch nobody resolves expires after `niche_batch_expires_days` (7).

See [Niches and the writer](../architecture/niches-and-rag-modes.md) for how a
sweep ranks, and the [operator guide](niche-topic-discovery-operator-guide.md)
for the day-to-day flow.

### `topics sweep --niche <slug>`

Run a discovery sweep now. It is the same call the scheduled job makes, so the
cadence floor still applies and a batch you have started ranking is left alone.
When it makes no batch it prints why, and says so if nothing feeds the niche.

### `topics show-batch --niche <slug>`

Show the niche's open batch: each candidate with its system rank (`sys#N`),
your rank if you set one (`#N`), score and title.

### `topics rank-batch <batch_id> --order A,B,C`

Set your own order, best first. Each entry is a candidate UUID, a `sys#N`
marker or a `#N` marker, exactly as `show-batch` prints them.

### `topics edit-winner <batch_id> [--topic TEXT] [--angle TEXT]`

Rewrite the title or angle of the rank-1 candidate before it is resolved. What you
leave out keeps its earlier edit.

### `topics resolve-batch <batch_id>`

Close the batch and send its rank-1 candidate to the pipeline as a content
task.

### `topics reject-batch <batch_id> [--reason TEXT]`

Discard the batch. Its candidates go back to the pool and the niche is free to
sweep again.

### `topics niche …`

| Command                                             | What it does                                                                     |
| --------------------------------------------------- | -------------------------------------------------------------------------------- |
| `topics niche list`                                 | List active niches.                                                              |
| `topics niche show <slug>`                          | Print a niche's goals, sources, scope and batch settings as JSON.                |
| `topics niche create <slug> --name "..."`           | Create a niche (`--batch-size`, `--cadence-floor`, repeatable `--audience-tag`). |
| `topics niche set-goals <slug> GOAL=WEIGHT ...`     | Replace the ranking goals; weights sum to 100.                                   |
| `topics niche set-scope <slug> --subject "..."`     | Say what the niche covers (`--exclude`, `--no-filter`, `--clear`).               |
| `topics niche check-scope <slug>`                   | Judge the current topic pool against the scope. Read-only.                       |
| `topics niche set-cadence <slug> <posts/day>`       | Per-niche override of the cadence SLO the brain checks.                          |
| `topics niche set-writer-prompt <slug> --file PATH` | Set a writer prompt override for the niche (`--clear` removes it).               |

### Worked example

```bash
$ poindexter topics niche create real-estate --name "Real Estate Investing" --cadence-floor 120
$ poindexter topics niche set-goals real-estate AUTHORITY=40 EDUCATION=30 TRAFFIC=20 REVENUE=10
$ poindexter taps create real-estate_hackernews --type hackernews --niche real-estate --schedule "every 6 hours"
$ poindexter topics niche set-scope real-estate --subject "buying and operating rental property"

$ poindexter taps run real-estate_hackernews
$ poindexter topics sweep --niche real-estate
$ poindexter topics show-batch --niche real-estate
$ poindexter topics rank-batch <batch_id> --order sys#2,sys#1,sys#3
$ poindexter topics resolve-batch <batch_id>
```

### Queueing one topic by hand

To put a specific topic straight into the pipeline, skipping discovery, use
[`tasks create`](#tasks-create-topic). There is no `topics propose`.

### Topics held at a gate

A task paused at a pipeline gate (any gate, including a topic gate when one is
enabled) is handled with the `gates` group, not `topics`: `gates pending`,
`gates show <task_id>`, `gates approve <task_id>`, `gates reject <task_id>`.

> Before 2026-12-23 this section documented `topics list`, `show`, `approve`,
> `reject` and `propose`. Those belonged to the single-topic proposal queue
> that the batch flow replaced; the commands no longer exist.

---

## `schedule`

Operator interface for the scheduled-publishing queue
([Glad-Labs/poindexter#147][issue-147]). Poindexter already has a
background loop (`services/scheduled_publisher.py`) that publishes
posts whose `posts.published_at` slot has arrived and whose
`status='scheduled'`. These commands populate, inspect, and rewrite
that queue. The group also hosts the **publish-approval gate** verbs
(`approve` / `reject` / `pending` / `show-pending`) for the post-scheduling
HITL gate.

[issue-147]: https://github.com/Glad-Labs/poindexter/issues/147

A post becomes eligible for batch scheduling once it has been
approved (`status IN ('approved', 'awaiting_approval')`) and has no
publish slot yet (`published_at IS NULL`). The batch command pulls
the oldest-approved-first by default; pass `--ordered-by` to change
the source ordering.

### `schedule at <post_id> <when>`

Schedule a single approved post. A post in any other state is refused, `--force`
included: the scheduler publishes whatever is in the queue. (Formerly the
top-level `publish-at`, which still works as a hidden deprecated alias.)

```bash
poindexter schedule at 0fe7… "2026-04-28 09:00"
poindexter schedule at 0fe7… --in 2h
poindexter schedule at 0fe7… --in 7d
poindexter schedule at 0fe7… "tomorrow 9am"
poindexter schedule at 0fe7… "next monday 14:00"
```

Flags:

- `--in DUR` — relative scheduling (`30m`, `2h`, `1d`, `1h30m`).
- `--force` — overwrite an existing schedule.
- `--json` — machine-readable output.

### `schedule approve` / `reject` / `pending` / `show-pending`

Operate the `final_publish_approval` gate on the `posts` table — the operator's
last veto before a **scheduled** post is auto-promoted to `published`. When the
gate is enabled, `scheduled_publisher` pauses each due scheduled post here
instead of publishing it (writing `posts.awaiting_gate`), notifies the operator,
and waits; approve clears the gate and the next publisher tick (≤60s) promotes
it. This gate only fires on the scheduled→published timer path — the manual
approve→go-live flow is already a human action and is unaffected. Formerly the
top-level `approve-publish` / `reject-publish` / `list-pending-publish` /
`show-pending-publish`, which still work as hidden deprecated aliases.

```bash
poindexter schedule pending                       # list posts at the gate
poindexter schedule show-pending <post_id>        # gate state + artifact
poindexter schedule approve <post_id> --feedback "ship it"
poindexter schedule reject  <post_id> --reason "off-brand"
```

Enable the gate like any other: `poindexter gates set final_publish_approval on`.

### `schedule batch`

Bulk-assign slots to the approved queue.

```bash
poindexter schedule batch \
  --count 20 --interval 30m --start "tomorrow 9am" \
  --quiet-hours 22:00-07:00
```

Flags:

- `--count N` (required) — how many posts to schedule.
- `--interval DUR` (required) — slot spacing (`30m`, `1h`, `1h30m`, `1d`).
- `--start TIME` (required) — first slot. ISO 8601, `now`,
  `tomorrow 9am`, or `next monday 14:00`.
- `--quiet-hours HH:MM-HH:MM` — slots inside the window are skipped
  to the next allowed time. Falls back to the `publish_quiet_hours`
  app_setting when omitted.
- `--ordered-by` — `approved_at` (default) | `created_at` | `id` |
  `title`.
- `--force` — also re-schedule posts that already have a future slot.
- `--json` — machine-readable output.

If no posts are eligible the command exits non-zero with an
informative message — no silent no-op.

### `schedule list [--all] [--json]`

Print the upcoming queue in publish-time order. `--all` lists every post
with a publish date, published and rejected ones included.

### `schedule show <post_id> [--json]`

Schedule + status detail for a single post.

### `schedule shift <post_id> --by DUR` / `schedule shift --all --by DUR`

Push one schedule (or every still-future scheduled post with `--all`)
back by `DUR`. Only scheduled posts move; a published post keeps its date.

### `schedule clear <post_id>` / `schedule clear --all`

Drop the schedule on a single post (or every still-future scheduled
post). Clearing rolls the row back to `status='approved'` so it can
be re-scheduled.

### Worked examples

**1. Schedule 20 approved posts to publish every 30m starting tomorrow
at 9am, skipping 22:00-07:00 quiet hours**

```bash
poindexter schedule batch \
  --count 20 \
  --interval 30m \
  --start "tomorrow 9am" \
  --quiet-hours 22:00-07:00
```

Slots that would land between 22:00 and 07:00 jump forward to the
next 07:00; subsequent slots step from there. These 20 end at 18:30, so
none moves. With `--count 30`, the 27th would be 22:00: it becomes 07:00
the next morning, and the rest continue at 07:30, 08:00, …

**2. Show what's scheduled in the next 7 days**

```bash
poindexter schedule list --json | jq '
  .rows
  | map(select(.published_at <= (now + 7*86400 | strftime("%Y-%m-%dT%H:%M:%S+00:00"))))
'
```

For a quick human-readable view, plain `poindexter schedule list`
prints publish-time-ordered rows.

**3. Push the entire queue back by 1 hour**

```bash
poindexter schedule shift --all --by 1h
```

Every post still in the future has its `published_at` advanced by
one hour. The audit trail records the operation as a single
`schedule.shifted` event with the post-id list in the payload.

---

## `migrate`

Schema migration runner ([Glad-Labs/poindexter#226][issue-226]). The
worker auto-runs migrations on boot, but operators who don't restart
their container can have unapplied migrations sitting on disk. This
group exposes the same runner as a direct CLI surface — no worker
round-trip, no container restart.

[issue-226]: https://github.com/Glad-Labs/poindexter/issues/226

The CLI operates on the same `services/migrations/` directory and the
`schema_migrations` tracking table the worker uses, so it's safe to
mix and match (CLI `migrate up` then a worker reboot, or vice versa).

### `migrate status [--json]`

List every migration file on disk alongside its applied state.

```bash
poindexter migrate status
poindexter migrate status --json
```

Sample output:

```
[x] 0000_baseline.py                                   applied 2026-05-08
[x] 20260510_040315_seed_rag_engine_master_switch.py   applied 2026-05-10
[x] 20260510_044707_seed_default_template_slug.py      applied 2026-05-10
[x] 20260510_065631_drop_experiments_tables.py         applied 2026-05-10
[ ] 20260523_120000_add_new_thing.py                   pending

Total: 5 migrations — 4 applied, 1 pending
```

`0000_baseline.py` is the only legacy 4-digit file remaining — it
captures the squashed history (collapsed into one baseline, re-rolled
most recently by the Phase F squash on 2026-06-22). Every NEW migration uses a UTC timestamp
prefix `YYYYMMDD_HHMMSS_<slug>.py` per Glad-Labs/poindexter#378
(2026-05-05). See [`migrations.md`](migrations) for the naming
convention.

### `migrate up [--to NAME] [--json]`

Apply all pending migrations. Idempotent — already-applied migrations
are skipped via `schema_migrations`.

```bash
poindexter migrate up                                          # apply everything pending
poindexter migrate up --to 20260510_065631                     # stop at that timestamp (everything ≤ it)
poindexter migrate up --to 20260510_065631_drop_experiments_tables.py  # also accepted
poindexter migrate up --json
```

`--to` accepts either a timestamp prefix (`YYYYMMDD_HHMMSS`) or a full
filename, and applies that one too. It stops at the first migration that
fails. The summary line at the end reads
`applied N, skipped M, failed K, pending P`.

### `migrate down [--to NAME] [--all] [--yes] [--json]`

Roll back applied migrations. Migrations are rolled back in reverse
order. Without flags, only the most recent applied migration is
rolled back.

```bash
poindexter migrate down                                            # roll back only the latest
poindexter migrate down --to 20260510_044707                       # roll back everything newer; that one stays
poindexter migrate down --all                                      # roll back EVERYTHING (asks first)
poindexter migrate down --all --yes                                # skip the confirmation
poindexter migrate down --json
```

A migration's rollback path is whichever of these the migration
module exposes (in priority order):

- `async def down(pool)` — pool-based, the modern convention
- `async def rollback_migration(conn)` — connection-based, the older
  convention

If a migration defines neither, or its rollback fails, `migrate down` stops
there and exits non-zero. Everything older stays applied, because it may be what
that migration still depends on.

`--all` and `--to` are mutually exclusive. `--all` prompts for
confirmation unless `--yes` is set. `--all --json` cannot ask, so it needs
`--yes`.

---

## Environment variables

The CLI respects a small set of env vars for non-interactive use (the
static `POINDEXTER_TOKEN` bearer was removed with OAuth 2.1, poindexter#249):

| Variable             | Purpose                                                                                                                                                   |
| -------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `DATABASE_URL`       | PostgreSQL DSN, used only when bootstrap.toml has no `database_url` (bootstrap.toml wins).                                                                |
| `POINDEXTER_API_URL` | Worker API base URL. Unset: `app_settings.api_base_url`, with a compose-internal host (`worker`) rewritten to `localhost`. There is no hardcoded default. |

Everything else comes from `~/.poindexter/bootstrap.toml` and the
`app_settings` DB table.

---

## JSON output mode

Every list/search/get subcommand supports `--json`. Use it for
piping into `jq` or building shell automation:

```bash
poindexter tasks list --status rejected --json | jq '.[] | {id, score: .quality_score, error: .error_message}'
```

Pretty-printed tables are the default for humans. JSON is for scripts.
