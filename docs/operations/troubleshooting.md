# Troubleshooting

Known symptoms, what causes them, and what to do. Grouped by where you see the problem. For an alert that fired, start with [`incident-response.md`](./incident-response). For lost data or a dead machine, see [`disaster-recovery.md`](./disaster-recovery).

Commands assume a Linux host with the stack running. Settings changed with `poindexter settings set` reach the running services within a minute.

---

# Tasks and drafts

## A new task never leaves "pending"

**Symptom.** `poindexter tasks create` printed `Created: <id> status=pending`, and minutes later `poindexter tasks list` still shows it `pending`. Nothing in `docker logs poindexter-worker` mentions it.

**Root cause.** The worker API only queues the task. Prefect is the only dispatcher: its scheduler (`poindexter-prefect-services`) turns the `content-generation` deployment's cron into flow runs, and `poindexter-prefect-worker` claims the pending row. So a stuck `pending` means one link in that chain is missing. On a fresh install all three used to be: the public quick start launched a stack with no Prefect, the Prefect server could not start because nothing created its `prefect` database, and nothing registered the deployment.

**Check, in order.**

1. `docker ps --filter name=prefect` — `prefect-server`, `prefect-services` and `prefect-worker` all up. If the server restart-loops, `docker logs poindexter-prefect-server` names the reason; its first line on start is `[prefect-db] database 'prefect' exists|created`.
2. `docker logs poindexter-prefect-worker | head` — the first lines are `deploy_content_flow.py --if-missing`: either "registered" or "already registered". If you see neither, the worker never got past registration and is restarting.
3. The Prefect UI at [localhost:4200](http://localhost:4200) → Deployments → `content-generation` exists and is not paused, and flow runs appear every two minutes (`app_settings.prefect_content_flow_cron`).
4. `poindexter tasks create` and the stack share one database: `grep database_url ~/.poindexter/bootstrap.toml` names `localhost:5433` (the stack's `postgres-local`). Older `setup --auto` runs wrote port 5434 — a separate container the stack never reads. Re-run `poindexter setup --auto --force` (it keeps your secrets).

**Fix.** Whatever step 1-4 finds. To re-register the deployment by hand (it also re-applies the cron and concurrency from `app_settings`): `docker exec poindexter-prefect-worker python /app/scripts/deploy_content_flow.py`.

**Related.** `.github/workflows/quickstart-e2e.yml` runs the README quick start on a clean runner and fails unless the task reaches `awaiting_approval`, which covers every link above.

---

## A finished task went to "rejected" instead of the approval queue

**Symptom.** `poindexter tasks create` ran to the end (the Prefect run finished and every stage completed), but `poindexter tasks list --status awaiting_approval` is empty. The task is under `poindexter tasks list --status rejected`, with a `Q:` score below 75.

**Root cause.** Not a failure: the auto-curator. The last thing the pipeline does with a finished draft is compare its quality score to `app_settings.min_curation_score` (seeded at 75 by `poindexter setup`), and a draft under the bar is rejected before you see it. A writer smaller than the default 27B (the 8-16 GB GPU case) scores lower, and a tiny model's score is close to random: the 0.5B stand-in the quick-start CI job uses scored 94 in one run and 54 in another. QA findings alone do not do this. With the default `qa_flag_instead_of_reject=true` a draft QA objects to is flagged and still queued for you.

**See why.** The verdict and the score are in `pipeline_gate_history`:

```sql
-- docker exec -it poindexter-postgres-local psql -U poindexter -d poindexter_brain
SELECT created_at, feedback FROM pipeline_gate_history
WHERE task_id = '<the-uuid>' AND gate_name = 'auto_curator';
-- e.g. "Quality score 54.0 below threshold 75.0"
```

**Fix.** Pick one:

- **A stronger writer.** `poindexter settings set pipeline_writer_model ollama/<model-you-pulled>` (the seeded value is `ollama/gemma3:27b`; the README's model section lists upgrades).
- **A lower bar,** so weaker drafts reach you and you judge them yourself: `poindexter settings set min_curation_score 50`. **`0` turns the auto-curator off**, so every finished draft is queued however it scored. It takes effect on the next task; a rejected one is not brought back, so queue a new one.

**Related.** `.github/workflows/quickstart-e2e.yml` zeroes this bar for its stand-in model (its score is noise), which is why that job asserts the machine runs and says nothing about draft quality.

---

## Pipeline task stuck "in_progress"

**Symptom.** A task has shown `in_progress` for much longer than a normal run (10 to 40 minutes) and nothing new appears in the logs.

**Usually it clears by itself.** Every content flow run starts by looking for tasks with no progress for `content_flow_stale_inprogress_minutes` (default 30). It puts them back to `pending`, or marks them `failed` once they are out of retries. A task that had already passed QA goes to `awaiting_approval` instead of being written again.

**Check, in order.**

1. The Prefect UI at [localhost:4200](http://localhost:4200): is the run still going? A run waiting for the GPU is alive, not stuck. `docker logs poindexter-prefect-worker --since 30m` says what it waits for.
2. `poindexter game status`: with game mode on, GPU work is paused on purpose ([game-mode.md](game-mode.md)).
3. Are new flow runs starting? If not, nothing runs the cleanup either. Go through "A new task never leaves pending" above.

**Clear one by hand.** Cancel its run in the Prefect UI first, or the run carries on beside your change. Then:

```sql
-- docker exec -it poindexter-postgres-local psql -U poindexter -d poindexter_brain
UPDATE pipeline_tasks
SET status = 'failed', error_message = 'cleared by hand: stuck in_progress'
WHERE task_id = '<the-uuid>' AND status = 'in_progress';
```

---

## No new topics are picked while drafts wait for review

**Symptom.** The pipeline is healthy but no new articles start on their own, and several drafts are waiting for approval.

**Root cause.** On purpose. Automatic topic picking stops while the number of drafts in `awaiting_approval` is at or over `max_approval_queue`, so unreviewed work doesn't pile up. A task you create yourself still runs; the reply only tells you the queue is full.

**Fix.** Review the queue, or raise the limit:

```bash
poindexter tasks list --status awaiting_approval
poindexter settings get max_approval_queue
poindexter settings set max_approval_queue 10   # 0 turns the limit off
```

---

## Approval rate drops to ~0%

**Symptom.** New tasks run to the end, but nearly every one ends `rejected`, and `NoPublishedPostsRecently` may fire.

**Root cause.** Almost always one change that moves every score at once: a different writer model, a different judge model, or a rule that has started matching ordinary prose. A bad week of topics does not reject everything.

**Find it.** Start with why the drafts were rejected, then look for a setting changed on the day it began:

```bash
poindexter tasks list --status rejected
poindexter tasks qa <task-id>     # what each check said about that draft
```

```sql
-- Models and score bars, newest change first
SELECT key, value, updated_at FROM app_settings
WHERE key LIKE '%\_model' OR key IN ('min_curation_score', 'qa_final_score_threshold')
ORDER BY updated_at DESC LIMIT 15;

-- Outcomes per day, and which model wrote each draft
SELECT DATE(created_at) AS day, model_used, status, COUNT(*)
FROM pipeline_tasks
WHERE created_at > NOW() - INTERVAL '14 days' AND model_used IS NOT NULL
GROUP BY 1, 2, 3 ORDER BY 1 DESC;
```

**Fix.**

- A model changed: put the old value back with `poindexter settings set <key> <model>`. The judge counts as much as the writer, because a new judge moves every score while the writing stays the same.
- One check objects to every draft: read the text it quotes. If the text is fine, the rule is wrong. `poindexter validators list` shows the rules, and `poindexter validators disable` turns one off while you fix it.
- The scores are simply lower because your writer is a smaller model: see "A finished task went to rejected" above.

---

## A real product or library is flagged as invented

**Symptom.** A draft loses points for `Likely hallucinated library/API reference: '<name>'`, and the name is real.

**Root cause.** The check compares names in code formatting against the Python standard library, the most-used PyPI packages, installed models and a built-in list of known products. Anything real but missing from those looks invented.

**Fix.** Add the name. The list is comma-separated and replaces the old value, so include what is already there:

```bash
poindexter settings get hallucination_whitelist_additions
poindexter settings set hallucination_whitelist_additions "existing,names,newname"
```

---

## Topic discovery keeps generating the same rejected topic genre

**Symptom.** Several near-identical topics arrive in a day, and you or QA reject them all for the same reason.

**Root cause.** The sources repeat whatever is trending, and duplicate checks compare topics with each other and with published posts. They can't tell that you don't want the subject at all.

**Fix.** Tell the niche what it covers, or drop the source:

```bash
poindexter topics niche show <slug>          # goals, sources and scope
poindexter topics niche set-scope --help     # state what the niche is about and what it excludes
poindexter topics niche check-scope <slug>   # judge the current pool against that scope
poindexter topics niche set-sources --help   # replaces the whole list, so name every source to keep
```

How the scope check works: [niche-topic-scope.md](../architecture/niche-topic-scope.md).

---

## The "Preview:" link in an approval message does not open

**Symptom.** The awaiting-approval Discord/Telegram message (or the Title link
on the Grafana "Posts Awaiting Your Approval" panel) points at a page that
times out on your phone.

**Root cause.** The link's base is `app_settings.preview_base_url`, or, when
that is empty, `http://{operator_service_host}:8002`. A value holding a tailnet
IP dies when the node re-registers. That happened in the Pop!_OS migration and
went unnoticed for about ten weeks, because the URL probe had `preview_base_url`
in its mute list.

**Fix.** Use the MagicDNS name; it follows the node:

```bash
poindexter settings set preview_base_url http://<host>.<tailnet>.ts.net:8002 --category infrastructure
curl -s -o /dev/null -w '%{http_code}\n' http://<host>.<tailnet>.ts.net:8002/api/health
```

(Pass `--category`: without it `settings set` resets the row's category to
`general` until the worker's next boot re-files it.) The brain's operator URL
probe checks this link every 15 minutes through the tailnet resolver, so a dead
value now pages. See
[../architecture/preview-links.md](../architecture/preview-links.md).

---

## `qa_rail_degraded` with `rail=rendered_preview`

**Symptom.** A Discord finding "rendered_preview rail could not run", and the
worker log shows `[qa.vision] rendered-preview leg produced no verdict`.

**Root cause.** `qa_preview_screenshot_enabled` is on, but the rendered-preview
leg got no verdict. The finding's reason names which step failed:

- `screenshot of the rendered draft failed: …`: chromium in the
  prefect-worker (`playwright install chromium` missing, a crash, or out of
  memory);
- `qa_preview_vision_model is not set`: set it, or turn the leg off;
- `vision model … returned no text` / `unparseable vision verdict`: the judge
  model (see the `[VISION_QA]` lines for the dispatch-level cause). If that line
  says `exceed_context_size_error` (HTTP 400, "request (N tokens) exceeds the
  available context size"), the tiles no longer fit the judge's context: lower
  `qa_preview_max_tiles`, or raise `pinned_llm_endpoint_num_ctx` after checking
  the judge GPU's VRAM headroom. The judge rejects an oversized request; it does
  not truncate one.

The leg renders the draft in-process and fetches no URL, so a URL or DNS
problem is never the cause here. The draft still goes through every other
rail. See
[../architecture/preview-links.md](../architecture/preview-links.md).

**A `[PREVIEW_QA] qa_preview_max_tiles=N does not fit the judge's … context`
warning** is the guard doing its job, not a fault. The leg sent fewer tiles than
configured (10 at most on the 16,384-token judge, at 1280×1024 per tile). The
verdict is still produced. Change the cap or the context to make the warning
stop.

**The verdict lists `Image failed to load: "<alt>" …` or `Content spills N px past
the right edge`.** Those two are measured by the browser, not judged by the model,
so they are true whatever the judge thought. A failed image means the `<img>` URL
does not serve an image: open the draft's HTML, or the tile the verdict names, and
check the URL: the object it names does not exist (eight drafts from late August
and early September point at `/images/screenshots/…` objects that 404 now).
Chromium blocks the HTML error page it gets back
(`net::ERR_BLOCKED_BY_ORB`), which is why `naturalWidth` is 0. Overflow means
something on the page is wider than the viewport: usually a table, a code block, or
a long bare URL. Neither is a judge or a tile-budget problem, so do not change the
model or the tile settings for them.

**The verdict says `sampled N tiles of a Mpx page`.** The draft is taller than
`qa_preview_max_tiles` tiles can cover at `qa_preview_min_scale`, so the judge saw
an even spread of it with gaps rather than every row. A 1280 px wide page in the
default config is whole up to about 22,700 px.

**The judge seems to read only some of the tiles.** Ollama silently drops every
second image of a multi-image message. `LiteLLMProvider` prevents that by sending
one image per message over `/api/chat`. If a caller does not go through the
provider (a script posting to `:11435` directly), send one image per message
yourself. Do not change a model's prefix to `ollama_chat/` in a `*_model` setting
to get this: the pin map is keyed on the exact resolved name and the call would
load the judge on the wrong GPU
([model-endpoint-routing.md](model-endpoint-routing.md)).

---

# The public site

## Post is Not Found, or the site still shows old content

**Symptom.** You published or edited a post and the site shows a "not found" page, the old text, or a list without it.

**How a change reaches a reader.** Each step keeps its own copy:

1. **Storage.** Publishing writes `static/posts/<slug>.json` and `static/posts/index.json` to the bucket.
2. **The site.** Publishing then calls the site's `/api/revalidate`, which drops its stored copies for the `posts` and `post:<slug>` tags. Pages also expire after an hour.
3. **The CDN.** Cloudflare can hold a page for up to an hour.
4. **The browser.** Cloudflare tells browsers they may reuse a page for four hours (its "Browser Cache TTL" setting), so someone who already opened the page can see the old one for longer.

**Find the step that is behind.**

```bash
# Is the new version in storage? <public-url> is the storage_public_url setting
curl -s <public-url>/static/posts/<slug>.json | head -c 300

# What does the CDN serve? "age" is how many seconds old its copy is
curl -sD- -o /dev/null https://www.gladlabs.io/posts/<slug> | grep -iE '^(age|cf-cache-status|cache-control)'

# What does the site itself serve? The extra query skips the CDN's copy
curl -s "https://www.gladlabs.io/posts/<slug>?cb=$RANDOM" | grep -o '<title>[^<]*'
```

**Fix.**

- Not in storage: `docker logs poindexter-worker --since 1h | grep STATIC_EXPORT`, then rebuild everything with the `rebuild_static_export` MCP tool or `POST /api/export/rebuild`. That takes a minute or two.
- In storage but the site is old: the revalidate call failed. `docker logs poindexter-worker --since 1h | grep -i revalidat` shows why. A rejected secret means the `REVALIDATE_SECRET` in Vercel no longer matches the `revalidate_secret` setting.
- Only the CDN is old: wait out the hour, or purge that URL in the Cloudflare dashboard.
- Only your browser is old: reload with Ctrl+Shift+R.

---

## "Vercel deploy is failing" but the test suite looks green locally

**Root cause.** Vercel builds the site itself on every push to `main`. The GitHub test workflows don't gate it. A red deploy with green tests is a real build failure in Vercel's own environment: a missing environment variable, another Node version, or a build error.

**Fix.** Read the failed deployment's build log in the Vercel dashboard. Reproduce with `cd web/public-site && npm run build`. The live site keeps serving the last good build meanwhile. The whole chain: [ci-deploy-chain.md](./ci-deploy-chain).

---

## `/site/` says "The local site is off", or a published post never shows up there

**Symptom.** `http://localhost:8002/site/` returns a 404 that reads "The local site is off", or the page loads but a post you published is missing or has broken images.

**Checks, in order.**

1. `poindexter settings get storage_provider` must print `local`. An install that had a bucket configured before local mode existed was pinned to `s3` on upgrade on purpose; switch with `poindexter settings set storage_provider local`.
2. Worker logs: `[STORAGE] Stored locally: <url>` means the write worked. `[STORAGE] Local write failed for <key> under <folder>` means the folder isn't writable by the worker (uid 1001). On the consumer stack the folder is the `poindexter-site` named volume, which `Dockerfile.worker` creates owned by `appuser`. A host bind mount put there instead starts out root-owned.
3. Images missing but text present: the volume isn't mounted on `prefect-worker`. Images are stored during the flow run, so they land in that container's own filesystem, which the worker can't see.
4. Nothing exported at all and a `require("site_url")` error at publish: `site_url` is empty. On the Docker stacks the brain's seed fills it; where no brain runs, the worker fills it at boot in local mode (`{api_url}/site`). In `s3` mode, set it to your real site.
5. Post links or images pointing at `http://localhost:3000`: an install seeded before local mode existed got the brain's old placeholder, which is Grafana's port on the consumer stack. Run `poindexter settings set site_url http://localhost:8002/site` (and `public_site_url` the same), then publish again or rebuild the export.

Design and limits: [local-storage-provider.md](../architecture/local-storage-provider.md).

---

# Images and video

## image-gen server "degraded": posts get stock photos

**Symptom.** `curl -s http://localhost:9836/health` says `"status":"degraded"`. Posts are published with stock photos, and videos may fail for lack of images.

**Root cause.** The server is running but can't draw. `degraded_reason` says why.

**Fix.**

- **It mentions the database.** After a reboot the server can start before Postgres. It retries by itself within a minute. To force it: `curl -X POST http://localhost:9836/reload`.
- **It names a model.** The value of `image_generation_model` isn't one the server knows, or its weights didn't load. Correct the setting, then call `/reload`.
- **It's a Python import error** after an image change. Rebuild the image; anything installed inside the running container is lost when it is recreated:

  ```bash
  bash scripts/start-stack.sh build image-gen-server
  bash scripts/start-stack.sh up -d image-gen-server
  ```

`docker ps` keeps showing the container as healthy throughout, because `/health` still answers.

---

## Wan server enters DEGRADED state

**Symptom.** `curl -s http://localhost:9840/health` shows `"degraded":true`, and every `/generate` call returns `503 server degraded: <reason>`.

**Root cause.** The model failed to load for a reason that won't fix itself: damaged or incomplete weights, a wrong model id, or no GPU visible in the container. Running out of video memory does **not** cause this. The server drops the partial load and tries again on the next request.

**Fix.** The state lasts until the container restarts.

1. `docker logs poindexter-wan-server --tail 100` for the full error.
2. **Damaged weights** (`SafetensorError`, "file not found"): delete that model's folder under `~/.cache/huggingface/hub/` on the host. The next request downloads it again, about 34 GB, so check `df -h ~` first.
3. **"CUDA not available"**: check that `nvidia-smi` works on the host. If it does and other GPU containers fail too, restart Docker.
4. `docker restart poindexter-wan-server`

When animated shots fall back to still images several times in a day, the `hero_fallback_streak` finding reports it, whichever video server is behind it.

---

## `poindexter-wan-server` keeps restarting

**First rule out the normal case.** The server exits on purpose to hand its video memory back, and Docker starts it again. That is an exit code of 0, now and then, between renders:

```bash
docker inspect poindexter-wan-server --format '{{.RestartCount}} exit={{.State.ExitCode}} oom={{.State.OOMKilled}}'
docker logs poindexter-wan-server --tail 100
```

**If it's a crash,** the log ends in a traceback:

- **An import error:** the image has mismatched packages. Rebuild with `bash scripts/start-stack.sh build --no-cache wan-server`, then `up -d wan-server`.
- **"CUDA driver version is insufficient":** update the host's NVIDIA driver to one that supports CUDA 12.8.
- **`oom=true`:** the host ran out of memory. See [host-oom-protection.md](host-oom-protection.md).

---

## Video renders are slow, or run out of video memory

**A clip takes several extra minutes.** The model was unloaded and had to load again. The server unloads after `WAN_IDLE_TIMEOUT_S` without work (900 seconds in the operator compose file). If your renders have longer gaps between clips, raise it there and recreate the container.

**`CUDA out of memory`.** The Wan 2.2 5B model needs about 24 GB, so nothing else large can be on the card. Look at what is with `nvidia-smi`. Lowering the size or length of the clip helps; the server's working range is 1280×704 at 24 frames per second for up to 5 seconds.

**`no kernel image is available for execution on the device`.** The container's PyTorch is too old for the GPU. RTX 50-series cards need PyTorch 2.7 or newer built for CUDA 12.8; the shipped Dockerfiles use that.

---

## Pipeline pauses with "External/unowned GPU workload detected"

**Symptom.** Runs sit still while the log shows `[GPU] External/unowned GPU workload detected (util=NN%)`, and nobody is playing a game.

**Root cause.** With `gpu_external_workload_wait_enabled` on, a run waits while the GPU is busier than `gpu_busy_threshold_percent`. It can't tell a game from another part of Poindexter using the same card, so it sometimes waits for its own neighbours. Those waits normally last a minute or two.

**Fix.** If you don't share the card with games, turn it off (off is the default):

```bash
poindexter settings set gpu_external_workload_wait_enabled false
```

If you do, `poindexter game on` is the reliable way to claim the card, and works with this setting off. See [game-mode.md](game-mode.md) and [gpu-scheduler.md](gpu-scheduler.md#pausing-for-an-outside-workload).

---

## `CUDA out of memory` when a draft reaches the image step

**Symptom.** On a 24 GB card, a run fails when image generation starts, while the writer model is still loaded.

**Root cause.** A local writer uses about 20 GB and the image model needs its own share. The pipeline unloads the writer first and waits until Ollama confirms it is gone. The log shows it:

```
[CONTENT.PLAN_IMAGE_MARKERS] Unloaded writer model <name> before image-gen phase (confirm-poll, timeout=15s)
```

**Fix.** If that line is missing, check that `pipeline_writer_unload_before_image_gen` and `pipeline_writer_unload_confirm_enabled` are both `true`. If the line is there and the run still fails, something else holds the card: look at `nvidia-smi`, and raise `pipeline_writer_unload_confirm_timeout_seconds` if Ollama is slow to let go.

---

## Too many content runs at once fill the GPU

**Symptom.** Several content runs are active together and video memory is nearly full.

**Root cause.** `prefect_content_flow_concurrency` sets how many run at once, and `content_flow_max_concurrency` is a ceiling it may not pass. Both are 3 by default, measured as safe on a 32 GB card; five filled the card and finished no sooner. On a smaller card, use 1.

**Fix.** The limit lives in Prefect, so register the deployment again after changing it:

```bash
poindexter settings set prefect_content_flow_concurrency 1
docker exec poindexter-prefect-worker python /app/scripts/deploy_content_flow.py
```

It refuses a value above the ceiling. On a bigger card, raise the ceiling first.

---

# Podcasts and videos after publishing

## Published posts are missing a podcast or video

**Symptom.** A `media_drift` finding, or a worker log line like `drift detected — 0 missing podcast, 17 missing video`.

**What happens by itself.** `media_reconciliation` runs every 15 minutes. For posts published in the last `lookback_days` (14), it sends missing media back through the normal pipeline, a few at a time. Older posts are only reported: their number stays the same until you act, and the finding repeats only when the list changes. A podcast file that exists without a database row gets its row back at any age.

**Fix.** Look at the counts from the last run:

```sql
SELECT timestamp, details->'metrics' FROM audit_log
WHERE event_type = 'job_run' AND source = 'media_reconciliation'
ORDER BY id DESC LIMIT 1;
```

`missing_*` that stays up with `redispatch_unresolved` above 0 means recent posts can't be retried: the post has no source task, or it used up its retries. To retry older posts, raise `config.lookback_days` in the `plugin.job.media_reconciliation` setting. Each one costs a full render, so mind the number first.

---

## `media_reconciliation` says delivered podcasts are "unverified", or its public HEAD "failed for N" (Glad-Labs/poindexter#1086)

**Two log lines, only one of them a fault.**

- `public HEAD failed for 52 delivered podcast(s); the bucket has 52, 0 gone, 0 unverified` (INFO) is **routine**. The public `*.r2.dev` URL is rate-limited and the job HEADs every scanned post at once, so a throttled burst misses dozens of episodes. The bucket's authenticated HEAD overruled every miss, and nothing was re-uploaded. Before this was fixed, the same burst logged `drift detected — … 44 podcast R2-lost` and re-uploaded up to three of the newest episodes each time, 89 uploads of 19 episodes from 2026-09-10 to 09-28.
- `object store couldn't confirm podcast/v2/<post_id>.mp3 (...) — no more authenticated HEADs this cycle` (WARNING), with `unverified_podcast > 0` in the job's metrics, **is the fault**. The authenticated HEAD (`R2UploadService.object_size`) couldn't answer, so the delivered episodes whose public HEAD missed are unknown this cycle.

**What "unverified" costs.** Nothing is re-uploaded on a guess, and nothing is counted as lost. But an episode that really is gone isn't restored either until the store answers again. Each cycle asks again, starting with one HEAD.

**Fix.** The warning carries the reason:

- `object store not configured …`: one of `storage_endpoint`, `storage_bucket`, `storage_access_key`, or `storage_secret_key` (secret) is empty, or `boto3` is missing from the worker image.
- `HEAD … failed: …` with a 403: the access key lost read access to the bucket.
- Any other `HEAD … failed`: the S3 endpoint itself (network, 5xx). Check it before assuming data loss.
- `local stat <key> under <folder> failed …`: `storage_provider=local` and the folder can't be read. On the consumer stack it is the `poindexter-site` volume; check it is mounted on both `worker` and `prefect-worker`.

---

# Models and QA

## Boot warning: `Ollama model validation warning at startup: Missing (not installed)`

**Symptom.** The worker logs this at startup and sends it to the operator channel:

```
[model_validator] MISSING: key='<key>' references model '<name>' which is not installed in Ollama
[model_validator] **Ollama model validation warning at startup:**
Missing (not installed): <name>
```

A clean boot logs `All N configured model(s) validated OK` instead.

**What it checks.** `StartupManager._validate_ollama_model_settings` (`src/cofounder_agent/poindexter/utils/startup_manager.py`) reads every `app_settings` key ending in `_model` and looks each Ollama model up in `GET <ollama_base_url>/api/tags`. Many `*_model` keys configure other backends, so it classifies each value first, in this order (poindexter#941):

1. **Sentinels** (`auto`, `default`, `none`) and empty values are skipped.
2. **A value containing `/` names its own namespace.** `ollama/…` and `ollama_chat/…` are both Ollama: the second prefix is the `/api/chat` endpoint on the same server, which tool-calling pins need. These values are checked with the prefix removed. Any other namespace is skipped: another provider (`anthropic/…`) or a HuggingFace repo (`cross-encoder/ms-marco-MiniLM-L-6-v2`).
3. **A weights-file suffix** (`.safetensors`, `.ckpt`, `.gguf`, `.pt`, `.pth`, `.bin`) names a checkpoint on a sidecar's disk, so the value is skipped.
4. **A `<key>_revision` row** pins the key to a HuggingFace commit (poindexter#879), so its value is a Hub model. That is how `topic_dedup_embedding_model` = `all-MiniLM-L6-v2` is skipped.
5. **Any other bare value is ambiguous**: `all-MiniLM-L6-v2` looks like an Ollama tag. So the key decides. Keys in `_NON_OLLAMA_MODEL_KEYS` (in that file) or in the `ollama_model_validation_skip_keys` setting are skipped, and every other key is checked.

**Real miss or a misclassified key?** Find the code that reads the key:

```bash
grep -rn "'<key>'" src/cofounder_agent/poindexter
```

If the value ends up at Ollama, the model really is missing. That covers `dispatch_complete` and `dispatch_embed` (LiteLLM gives a bare name the `ollama/` prefix), `ollama_chat_text`, and the Ollama provider. Run `ollama pull <name>` or point the key at an installed model. If the value goes to another backend, such as sentence-transformers, a sidecar or a cloud SDK, the key is misclassified.

**Fixing a misclassified key.**

- On one install, today: `poindexter settings set ollama_model_validation_skip_keys "<key>,<other_key>"`. The list is comma-separated and read at boot.
- In code, when the key ships in a seed: add it to `_NON_OLLAMA_MODEL_KEYS` with a one-line comment naming its backend. `TestSeededModelKeysAreClassified` in `tests/unit/services/test_ollama_model_validator.py` requires this decision (poindexter#1098). It takes every seeded `*_model` value that only its key can classify from all three seed sources, and fails until each key is in `_NON_OLLAMA_MODEL_KEYS` or in the test's `_BARE_OLLAMA_KEYS` (bare values that really are Ollama tags, each with its reader). It also fails on stale entries in either list.

A value that says it is Ollama (`ollama/…`, `ollama_chat/…`) is always checked, whatever its key: failing to report a model that really is missing is worse than one false alarm. Until poindexter#1098, `ollama_chat/` counted as a foreign provider, so a missing model behind a pin like `console_chat_model` was never reported.

---

# Startup, sign-in and settings

## Startup fails with `DatabaseService no longer supports two databases`

**Symptom.** The worker, a Prefect flow run or a `poindexter` command exits at startup with `ValueError: DatabaseService no longer supports two databases. DATABASE_URL names <host>:<port>/<db> but the local URL (LOCAL_DATABASE_URL / local_database_url=) names <host>:<port>/<db>.` The message names both databases without their credentials.

**Root cause.** `DatabaseService` used to open a second, "local" pool when `LOCAL_DATABASE_URL` was set, for a two-database setup: a local brain DB beside a hosted public-content DB. That mode was retired in Glad-Labs/poindexter#1115. The hosted database and the sync that fed it are gone, and on every shipped setup the two URLs were the same database. A `LOCAL_DATABASE_URL` that names a _different_ database can no longer be honoured, and ignoring it quietly would point the worker at the wrong database, so startup refuses. No shipped compose file sets the variable, so on a stock stack the culprit is a stale export in a shell profile or an `.env` file.

**Fix.** Decide which database is the real one: the one that holds `app_settings` (`poindexter_brain` on a standard install). Point `DATABASE_URL` (or `database_url` in `~/.poindexter/bootstrap.toml`) at it, then `unset LOCAL_DATABASE_URL` or set it to the same URL. `LOCAL_DATABASE_URL` is still accepted as an alias for the single database elsewhere in the URL-resolution chain, so a same-database value is fine. An explicit `database_url=` argument is never checked against the environment variable.

**Related.** Glad-Labs/poindexter#1115; `services/database_service.py::_same_database`.

---

## `poindexter <cmd>` fails with `CredentialStoreUnreachable`

**Symptom.** A command fails with "This is a DATABASE CONNECTIVITY problem, not missing credentials".

**Root cause.** The CLI reads its sign-in details from the database, and the database didn't answer. The credentials themselves are fine.

**Fix.** `docker ps --filter name=postgres` must show `poindexter-postgres-local` as healthy, and `grep '^database_url' ~/.poindexter/bootstrap.toml | sed 's/:[^:@]*@/:***@/'` must name `localhost:5433`. On Docker Desktop (Windows or macOS) the port forward itself sometimes drops for half a minute after a container restart; wait and run the command again.

**Don't run `poindexter auth migrate-cli` for this.** It makes a new client over the same broken connection. Run it only when the message really says "No CLI OAuth credentials configured".

A good token is kept in `~/.poindexter/cli_token_cache.json` until it expires. `POINDEXTER_CLI_TOKEN_CACHE=0` turns that off if you suspect it.

---

## `check_health` says `Worker: unknown (auth: ...)`

**Symptom.** The MCP `check_health` tool can't sign in, so it can't tell whether the worker is up. The worker may be fine.

**Root cause.** The MCP server decrypts its sign-in details with the secret key. It found no key, or its client was never set up or was revoked.

**Fix.**

1. The key must exist in the bootstrap file. This prints only whether it does:

   ```bash
   grep -c '^poindexter_secret_key' ~/.poindexter/bootstrap.toml
   ```

2. Set up the client again: `poindexter auth migrate-mcp`.
3. Restart the MCP server, or the app that starts it.

---

## Alerts stop reaching Discord or Telegram

**Symptom.** Nothing arrives, and the worker log or GlitchTip has `discord_post: no webhook URL` or the Telegram equivalent.

**Check, in order.**

1. What the channel's row says. `last_error` names the failure:

   ```sql
   SELECT name, enabled, secret_key_ref, last_error FROM webhook_endpoints WHERE direction = 'outbound';
   ```

2. Whether the secret can be decrypted. This prints only its length:

   ```bash
   poindexter settings get discord_ops_webhook_url --reveal 2>/dev/null | wc -c
   ```

   About 120 characters is right for a Discord webhook. Near zero means it's empty, or was encrypted with a key you no longer have.

3. `docker logs poindexter-worker --since 1h 2>&1 | grep "no site_config in scope"`. A match means a code fault, not a setting: the alert code was started without its settings. Report it.

**Fix.** Store the secret again: `poindexter settings set discord_ops_webhook_url '<url>' --secret`. After a key change, every secret needs this treatment: [secret-rotation.md](./secret-rotation).

---

## `poindexter-pipeline-bot` is `Up (healthy)` but never answers on Telegram

**Symptom.** The container is `Up … (healthy)`, but `/health`, `/tasks` and the other commands get no reply in Telegram. `docker logs poindexter-pipeline-bot` shows one message and nothing after it:

```
[BOT] Telegram is not configured (unset: telegram_bot_token, telegram_chat_id); idling until it is:
[BOT]   poindexter settings set telegram_bot_token <token> --secret
[BOT]   poindexter settings set telegram_chat_id <chat id>
```

**Root cause.** Telegram is optional, and a fresh install has neither setting: `poindexter setup` writes neither. The bot waits for them instead of exiting, so an install without Telegram costs nothing and never restart-loops. Before poindexter#1118 it exited with status 1 here, and the container's `restart: unless-stopped` restarted it every few seconds, so `docker ps` showed `Restarting (1)` and the log repeated `ERROR: telegram_bot_token not in app_settings.` If you still see that, the container is running an older `scripts/telegram-bot.py`: update the checkout and `docker restart poindexter-pipeline-bot`.

**Fix.** Set both settings, using the token from @BotFather and the id of the chat you will message the bot from:

```bash
poindexter settings set telegram_bot_token <token> --secret
poindexter settings set telegram_chat_id <chat id>
```

The bot re-reads `app_settings` every 30 seconds, so there is no restart to do. The log then reads `Telegram settings found; starting.` and `Listening for commands from chat <id>`. A blank or whitespace-only value counts as unset, and when only one of the two is set the message names the other.

The commands call the worker API as the `scripts` OAuth client, which a fresh install does not have. If the bot answers with an error pointing at `poindexter auth migrate-scripts`, run that once.

**Related.** poindexter#1118. The bot's restart policy has to stay `unless-stopped`, with no compose profile and the `pgrep` healthcheck, for the waiting to work; `tests/unit/scripts/test_pipeline_bot_compose_contract.py` pins all three and says why.

---

## A non-interactive Claude session is denied an MCP tool

**Symptom.** A scheduled or `dontAsk` Claude Code session reports "Permission denied" for an MCP tool, although `permissions.allow` has `mcp__*`.

**Fix.** Name each server: `mcp__poindexter__*`, not `mcp__*`. Details and a working list: [claude-code-permissions.md](claude-code-permissions.md).

---

# The host and the database

## Drive health isn't being checked

**Symptom.** The Drive Health row on the Hardware & Power dashboard is empty, or `audit_log` has `probe.smart_monitor_no_drives` or `probe.smart_monitor_skipped_tool_missing` from `brain.smart_monitor`.

**Root cause.** The brain's own drive check needs `smartctl` and access to the drives. In the Docker stack it has the tool but can't see the host's drives, so it checks nothing. There, drive health comes from a host package instead.

**Fix.** Install the package on the host. The alerts and the dashboard pick it up within 15 minutes:

```bash
sudo apt install prometheus-node-exporter-collectors nvme-cli
```

It covers NVMe drives. What each alert means: [incident-response.md](./incident-response#drive-health).

---

## `pg_stat_user_tables` counts are far too low

**Symptom.** `n_live_tup`, `n_dead_tup` or `autovacuum_count` read 0 or a small part of the real number, and so do the Database dashboard's row counts.

**Root cause.** Postgres keeps these counters in memory and throws them away when it recovers from a crash or a power cut. A restore starts them from zero too. The data is fine. Autovacuum uses the same counters, so it may skip a table that needs it until more rows change.

**Check.** `docker logs poindexter-postgres-local 2>&1 | grep -c "was interrupted"` counts recoveries since the container was created.

**Fix.** Usually nothing: the `postgres_vacuum` job vacuums and re-counts the busiest tables every 6 hours. For one table now, run `VACUUM (ANALYZE) <table>;`. `VACUUM FULL` also gives disk space back to the system, but it locks the table while it runs.

---

## Tempo finds no traces

**Symptom.** The `TempoBlocksUnreadable` alert fires, or trace search in Grafana comes back empty for anything older than a few minutes. Tempo's log repeats `failed to poll tenant blocks: ... unexpected end of JSON input`, and its volume keeps growing.

**Root cause.** A crash or power cut left a trace block with empty files. Tempo reads every block's `meta.json` to build its list, and gives up on the whole list at the first one it can't read. Search and the 24-hour cleanup both need that list.

**Fix.** Move the empty blocks out of the way. They hold no traces:

```bash
docker run --rm -v gladlabs-tempo-data:/v alpine:3.24 sh -c '
mkdir -p /v/damaged
find /v/traces -name meta.json -size 0 -mmin +60 | while read -r meta; do
  mv "$(dirname "$meta")" /v/damaged/
done'
```

Tempo reads the list again within five minutes, without a restart. It then deletes every trace older than `block_retention` in `infrastructure/tempo/tempo-config.yml`, including the ones that piled up while it was stuck. Copy the volume first if you want to keep them.

---

# Working on the repository

## A shell script fails with `set: pipefail: invalid option name`

**Root cause.** The file has Windows line endings, so bash reads the option as `pipefail\r`. It happens on a checkout made before `.gitattributes` existed, or when an editor saved the file with CRLF.

**Fix.** On a clean working tree (the last command throws away uncommitted changes):

```bash
git add --renormalize -- '*.sh' '*.bash'
git commit -m "chore: re-normalize shell scripts to LF"
git rm --cached -r . && git reset --hard
```

CI runs `scripts/ci/check-shell-line-endings.py` on every pull request, so this can't be merged.

---

## A PowerShell script dies with `Unexpected token '}'`

**Root cause.** Windows PowerShell 5.1 reads a file without a byte-order mark as Windows-1252, not UTF-8. An em-dash or curly quote in the file then decodes to a stray quote character, and the parser gives up some lines later, at a brace that is fine.

**Fix.** Replace the typographic characters with plain ones (`-`, `"`), or run the script with PowerShell 7 (`pwsh -File <script>`), which reads UTF-8. CI runs `scripts/ci/check-powershell-encoding.py` to keep new ones out.

---

## Gitleaks suddenly reports hundreds of "new" leaks

**Symptom.** The Security workflow reports about as many leaks as `.gitleaks-baseline.json` has entries, right after someone edited that file.

**Root cause.** Gitleaks matches a baseline entry only when every field is equal, including the author's email. Editing a field, for example to hide an email address, stops all of those entries from matching.

**Fix.** Restore the file from before the edit. The emails are in the public commit history anyway.

---

## How to add an entry

If something took you more than ten minutes to work out, add it here: what you saw, what was wrong, what fixed it, in that order. Put it in the group where someone would look for the symptom. When the cause is fixed for good, delete the entry; the commit history keeps it.
