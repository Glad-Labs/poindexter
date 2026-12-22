# Poindexter Operator Console

Action-first operator UI for Poindexter. Where the Grafana dashboards are
read-only, this console also lets you _act_: approve/publish content, retry or
cancel tasks, triage findings, approve Gate-2 media, reschedule the publish
queue, trigger a static-export rebuild, and edit `app_settings` inline. Built on
the `@glad-labs/brand` (E3) system.

It is meant to be the day-to-day **cockpit**; the deep-dive telemetry stays in
Grafana — Tempo traces, Pyroscope flame graphs, and the Loki log explorer are
linked out from the console rather than reimplemented.

## What's here

```
console/
├── index.html        ← entry (already served at /console/ — see §1)
├── css/              ← brand tokens + console styles
└── js/               ← React app (in-browser Babel), data, API adapter
```

**A browser always boots LIVE.** The mock dataset in `js/data.js` is a
dev/demo seed: it renders only behind the page seam `window.PX_API_LIVE = false`
(with a fixed "MOCK DATA" banner) and in the windowless test harness. In live
mode nothing from the seed is ever drawn. A panel whose read has not loaded says
so, and a console with no saved credentials says "NOT SIGNED IN" across the top
from its first paint (see [Live mode never shows the seed](#live-mode-never-shows-the-seed)).
Sign in from **App Settings → Connection**.

---

## 1. It's already served from the worker (same-origin, no CORS)

`main.py` mounts this folder at `/console/` (`NoCacheStaticFiles(..., html=True)`
via `utils/operator_console.py`, mounted **after** the API routers so it never
shadows `/api`). With the worker running:

> Open **http://localhost:8002/console/**

The static mount is **not** behind `verify_api_token`, so the page itself loads
freely; the `/api/...` calls it makes carry a short-lived OAuth JWT (below).

### Caching — why a deploy doesn't need a hard refresh

Every asset here is served with **`Cache-Control: no-cache`**. That means _cache
it, but revalidate before every use_ — not "don't cache" (that would be
`no-store`). The browser keeps each file and re-asks with the ETag `StaticFiles`
already emits, so an unchanged asset costs a bodiless `304` and a changed one
comes back `200` with fresh bytes.

This matters because the console has **no build step and no hashed filenames**.
`index.html` names ~33 plain `<script>`/`<link>` tags that share one global
lexical scope and the `window.PX`/`PXR` contract, so a browser holding _some_
files from cache while fetching others fresh runs a **mixed version** of the app
— partial rendering, strobing, runtime errors. Revalidating everything on every
load makes that state unrepresentable: after a deploy you get all-new or
all-old, never a blend.

It wasn't always this way. `StaticFiles` sets no `Cache-Control` of its own, so
console assets used to fall through to a catch-all in
`middleware/cache_control.py` and come back **`private, max-age=60`** — a
60-second window per file in which the browser reused its copy _without asking_.
Reload inside that window after a deploy and a freshly revalidated `index.html`
could pull cached copies of the very scripts it names. That is what bit on
2026-07-31, when four console PRs landed the same day and the console needed a
hard refresh to come back. Setting the header at the mount is also what makes
the middleware stand down — it explicitly defers to any response that already
carries a `Cache-Control`, so the two never disagree.

That catch-all is gone: auditing it turned up 68 more routes inheriting the
same silent caching, including the `/api/*` endpoints this console polls for
live data, so the middleware is now deny-by-default —
[`docs/architecture/2026-08-01-http-cache-policy.md`](../../../docs/architecture/2026-08-01-http-cache-policy.md).
The mount still sets its own header rather than relying on that default,
because `no-cache` (revalidate, keep the 304s) is specifically right for
unhashed static assets, where the blanket `no-store` would re-send 2.9 MB of
Babel on every load.

The cost is ~33 conditional requests per full page load, all `304`s with no
body, against a worker on localhost or the tailnet. Vendored `js/vendor/` files
revalidate on the same terms; `babel.min.js` is 2.9 MB but a `304` carries none
of it, and keeping the rule uniform means there's no asset that _can_ go stale.

Pinned by `tests/unit/utils/test_operator_console.py` (including the
middleware-defers case, which is the one that would silently regress).

---

## 2. Go live (App Settings → Connection panel)

Auth is **OAuth 2.1 client-credentials only** — the static `API_TOKEN` Bearer
was removed in #249. Provision a dedicated console client, then hand the adapter
its credentials:

```bash
poindexter auth register-client \
  --name poindexter-console \
  --scopes "api:read api:write" \
  --grant-type client_credentials
# prints client_id + client_secret ONCE
```

1. **Worker base URL** — leave **blank** (same-origin → relative `/api/...`).
2. **Client ID + secret** — paste the two values from above
   (`PX.api.setClient(id, secret)` under the hood). The adapter mints a JWT from
   `POST /token` and refreshes it automatically; the secret is kept in
   `localStorage`, never sent anywhere but `/token`.
3. **Test connection.** It checks two things and reports them separately: the
   worker answers (`GET /api/health`, which needs no token) and the credentials
   work (`PX.api.verifyAuth()` mints a fresh JWT). A wrong client reads
   "Worker reachable, but sign-in failed — …", not "Connected". On success the
   sign-in banner clears and every panel refetches at once; no reload needed.

There is no Live toggle (it was removed after a persisted `px_live='0'` locked a
phone into the mock simulation): a browser is always live.

Settings then read/write your real `app_settings` table. Most read surfaces are
already wired (below); anything without a live route renders an explicit
"no live source yet" state rather than mock numbers.

### Live mode never shows the seed

Until 2026-12-22 a live console could draw the mock seed as if it were the
stack. `app.jsx` initialised its state from the seed and fell back to it
(`xR.data || PX.x`) whenever a read had not loaded, so a browser with no saved
OAuth client showed two fake posts awaiting approval, a fake failed task and
"CLOUD SPEND $11.42", with a small "stale" chip per panel as the only cue. One
route failing on first load did the same to its own panel.

The rules now, and where each lives:

| Rule                                                                                                                                                                                                                                                                                                | Seam                                                |
| --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------- |
| The UI gets a starting value only from `PX.base(key)`: the seed in mock, an **empty shape** in live (lists empty, **no number anywhere**). An unknown key throws.                                                                                                                                   | `js/data.js` (`LIVE_EMPTY`)                         |
| A resource that has never loaded is `PXR.unloaded(res)`. `<Panel fresh=…>` / `<Panel load=…>` then draws a "NO DATA" notice in place of the body and drops the header meta and Detail action, so no panel reads "0 FINDINGS" or "inbox zero" about a read that never happened.                      | `js/reliability.js`, `js/primitives.jsx` (`NoData`) |
| The notice names the cause: not signed in, credentials rejected, this read failed (with its error), or still loading.                                                                                                                                                                               | `PXR.describeNoData`                                |
| Sign-in state is known without a request: `PX.api.authState()` is `missing` at boot when no client is saved, `rejected` when `POST /token` answers 400/401/403 (a 429 or 5xx says nothing about the credentials), `ok` after a mint. `<AuthBanner>` reads it, so the banner is in the first render. | `js/api.js`, `js/primitives.jsx`                    |
| The heartbeat is reachability only. `PX.api.health()` sends no token, so a signed-out console is not misreported as "Backend unreachable".                                                                                                                                                          | `js/api.js`                                         |
| The hand-rolled effects (approvals, tasks, memory, social, gates, GPU, events) record their first load in `PXR.loadsReducer`, so their panels follow the same rule.                                                                                                                                 | `js/app.jsx`                                        |
| Live adapters do not fall back to seed values. `gpu()` returns `null` for a metric Prometheus did not return; `serviceHealth()` blanks the roster's demo readings before building rows.                                                                                                             | `js/api.js`                                         |

Two panels have **no console read at all** and say "NO LIVE SOURCE YET" in live
mode, with a link to where the numbers are: **QA Rails** (the rail list and
which rails gate are DB values in `qa_gates`; pass rates are `audit_log` rows)
and **Revenue** (no `/api/revenue` route; `revenue_events` is on the Grafana
Revenue board). In mock mode both still draw the seed.

Adding a panel: take its starting value from `PX.base('<key>')` (add the empty
shape to `LIVE_EMPTY`), pass its resource as `fresh`, and render `null` numbers
with `dash()`. `js/__tests__/live.noseed.test.js` renders the real console in a
vm realm (every script `index.html` names, JSX compiled by the vendored Babel,
effects not run) signed out, signed in with every read failed, and in mock, in
each top-level view, and fails if any seed string or seed figure is in the
output.

---

## 3. The API adapter — `js/api.js`

One file is the only seam between UI and your stack: `window.PX.api`. Every
method has a `live:` branch (real `fetch`) and a `mock:` branch via
`pick(liveFn, mockFn)`. Endpoint map (verified against
`src/cofounder_agent/poindexter/routes/`):

| Surface           | Endpoint(s)                                                                                                                                          |
| ----------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------- |
| token             | `POST /token` (grant_type=client_credentials → JWT)                                                                                                  |
| health            | `GET /api/health`                                                                                                                                    |
| settings          | `GET /api/settings` · `PUT /api/settings/{id}`                                                                                                       |
| approvals         | `GET /api/tasks/pending-approval` · `POST /api/tasks/{id}/{approve\|reject\|publish}` (approve ≠ publish)                                            |
| ↳ reject mode     | `reject(id,notes,{final:true})` → `allow_revisions:false` → `rejected_final`; default → `rejected_retry`                                             |
| ↳ draft images    | `POST /api/tasks/{id}/rebuild-images` (queue async all-image rebuild) · `POST /api/tasks/{id}/regen-image` (`{which, prompt}`, 300s ceiling)         |
| draft preview     | same-origin `/preview/{preview_token}` link (token rides each pending-approval row's `metadata`)                                                     |
| tasks             | `GET /api/tasks`, `/{id}` · `PUT /api/tasks/{id}/status` (retry→pending) · `DELETE /api/tasks/{id}` (cancel)                                         |
| events            | `GET /api/pipeline/events` (the live audit feed)                                                                                                     |
| brain / memory    | `GET /api/memory/stats` · `GET /api/memory/search`                                                                                                   |
| brain activity    | `GET /api/brain/stats` (decisions_24h/7d + knowledge_total + recent 10 decisions)                                                                    |
| cost              | `GET /api/metrics/costs/budget` (spend vs cap)                                                                                                       |
| findings          | `GET /api/findings` (probe-routing triage, #461)                                                                                                     |
| media (Gate-2)    | `GET /api/media-approval/pending` · `POST /{post_id}/{medium}/decide`                                                                                |
| schedule          | `GET /api/scheduling` · `PATCH /api/scheduling/shift` (reschedule)                                                                                   |
| ↳ Schedule action | `POST /api/tasks/{id}/approve` with `publish_at` (approve + slot in one call; response `scheduled_for` is the committed slot)                        |
| ↳ slot cadence    | `GET /api/settings?search=publish_spacing_hours` (drives the picker's "After queue" preset)                                                          |
| seo               | `GET /api/seo` (SEO-refresh queue + outcomes, #1466)                                                                                                 |
| social            | `GET /api/social/drafts` (per-post per-platform) · `POST /api/social/drafts/{id}/{approve\|reject}`                                                  |
| newsletter        | `GET /api/newsletter/stats` (subscriber count + 30d delivery summary + recent campaigns)                                                             |
| voice             | `GET /api/settings` → `voice_agent_public_join_url` (operator config)                                                                                |
| rebuild           | `POST /api/export/rebuild` (full static re-export + ISR revalidate)                                                                                  |
| restart           | `POST /api/services/{container}/restart` (queue) · `GET /api/services/restart/{id}` (poll, #909)                                                     |
| posts / analytics | `GET /api/posts` · `GET /api/analytics/views`                                                                                                        |
| service health    | Prometheus `GET /api/v1/query` — cAdvisor `container_last_seen` (`:9091`) + `/api/health`                                                            |
| GPU               | Prometheus `GET /api/v1/query` — `nvidia_gpu_*` (`:9091`)                                                                                            |
| logs              | `GET /api/logs` (worker proxy → Loki `query_range`)                                                                                                  |
| traces            | `GET /api/traces` (worker proxy → Langfuse `/api/public/traces`)                                                                                     |
| cofounder chat    | `GET /api/chat/tools` · `GET/POST /api/chat/conversations` · `GET /…/{id}` · `POST /…/{id}/archive` · `POST /…/{id}/messages` (streamed NDJSON turn) |

### Draft images (approve drawer · Images action)

The approve drawer's **Images** button is the surgical middle path between
Approve and Reject for "the text is fine, an image is bad" — neither action
touches the body, and the draft stays `awaiting_approval` in the inbox
(a reject would regenerate the text too). Two verbs:

- **Rebuild all** queues the async `image_rebuild` pipeline
  (`POST /api/tasks/{id}/rebuild-images`) — every image (featured + inline)
  re-planned from the article text; the drawer closes and the draft refreshes
  when the job lands. Stock-photo fallback is opt-in (`allow_stock`),
  otherwise a failed generation fails the rebuild loudly.
- **Regenerate selected** renders ONE image in-request
  (`POST /api/tasks/{id}/regen-image`, `which` = `featured` | `inline:N`)
  from an operator prompt, prefilled from the image's section heading. Slow
  by nature (a real GPU render), so the call rides a 300s abort ceiling
  mirroring the CLI's `post_edit_regen_image_timeout_s` — not the default 8s.

The thumbnail strip parses the draft via `GET /api/tasks/{id}` with
`js/image-helpers.js` (`window.PXImages`), whose `inline:N` numbering
deliberately mirrors `PostEditService`'s src-carrying-`<img>` regex over the
same max-version `pipeline_versions` content — contract-tested in
`__tests__/image-helpers.test.js` + `__tests__/api.images.test.js` so a
console click can never regenerate a different image than the server swaps.
Live-only (mock mode has no draft body to parse); hidden for podcast tasks.

### Now-running band (live activity)

Pinned above the KPI strip, the **NOW RUNNING** band (`js/nowrunning.jsx`)
answers "what is the system doing _right now_" at a glance — three columns of
in-flight content tasks, media renders, and system vitals. Content tasks reuse
the same `GET /api/tasks` poll the Pipeline panel already runs (no new read):
rows with `status: 'run'` render with their pipeline stage and a
phase-proportional progress bar. Media-render **progress** has no HTTP route on
the worker yet, so in live mode that column renders honest-empty with the count
of renders already awaiting Gate-2 (`— · no render-progress route yet · N
rendered await gate-2`) rather than fabricated bars — wire a feed into the
`renders` prop when that read lands. The SYSTEM VITALS column (GPU
util/temp/power/VRAM, tasks in flight, embed queue, last brain cycle) reuses the
same live `gpu`/`brain` objects the GPU and brain panels already render, and
collapses out below 1280px (the band drops to two columns, then one at 920px).

### Overview KPI strip (live)

The headline KPI strip is live-wired through a pure mapper (`js/kpis.js` →
`PX.kpisFromLive`, contract-tested by `js/__tests__/kpis.test.js` via
`npm run test:console`): **spend** reuses the
same `budget()` read the Cost panel renders (so the two can't disagree),
**awaiting-approval** comes from the live inbox, **published (30d)** + **page
views (24h)** from `GET /api/posts` + `GET /api/analytics/views`,
**avg-quality (30d)** from the SAME `/api/posts` read (`quality_score` landed
on the payload 2026-07 — the post's own metadata score, falling back to its
source task's latest `pipeline_versions` score via the
`posts.metadata->>'pipeline_task_id'` seam; unscored pre-seam posts are
excluded, zero scored posts renders `—`), and **failed (24h)** from
`GET /api/tasks?status=failed` windowed client-side off the failure timestamp
(a clean day is a real `0`; a failed read is `—`, and so is every tile before
its read has loaded). Mock mode keeps the static `PX.kpis`. The **Wall** view
renders this same projection; it used to be handed the raw seed in both modes.
The Revenue and QA panels have no live read and say so in live mode (see
[Live mode never shows the seed](#live-mode-never-shows-the-seed)); graduating a
rail is a `qa_gates.<rail>.required_to_pass` change via
`poindexter qa-gates require <rail>` / `… advisory <rail>`, not a console edit.

### Service restarts (#909)

The Service Health panel's **Restart** button is live for every container the
page lists (the full roster, not just the top-level services — db/redis/minio
sidecars and backups included). It goes through the **brain
via the DB spinal cord**, not a direct container kill from the worker (the
worker has no docker.sock — only `poindexter-brain-daemon` does): a click
POSTs `/api/services/{container}/restart`, which queues a
`service_restart_requests` row; brain's own poll loop
(`poindexter/brain/service_restart.py`, ~10s cadence) claims it and restarts the
container via the same `docker_restart_container` primitive the self-healing
firefighter uses. The console polls the request's status and reports the
REAL outcome — done, failed (with the reason), or still-in-progress — never
an optimistic guess. `host:true` rows (ollama) have no container to restart
and say so instead of pretending to act.

### Host processes have liveness too (2026-09-20)

cAdvisor sees containers. A **host** process — Ollama at `:11434` — has none, so
`serviceHealth()` returned a flat `off` / `host · not scraped` for those rows.
That fabricated nothing, which was right, but it meant the runtime every LLM
call in the pipeline goes through rendered permanently dark on the Services page
and the System Map, identically whether it was serving or stopped.

Nothing new probes it. The brain daemon has run `probe_ollama_models`
(`GET /api/tags`) on every 5-minute cycle all along and mirrors the result into
`brain_knowledge` as `probe.ollama_models` / `health_status`. The signal was
being produced, persisted and alerted on; nothing read it back.
`GET /api/services/host-health` (→ `services/host_service_health.py`) is that
read side, and it is deliberately a _reader_: a second probe firing its own
`/api/tags` on every console poll would duplicate a working mechanism, add load
to the thing it measures, and give the operator two answers that can disagree.

**The reading is aged, and that is the point.** The probe row is written
`ON CONFLICT DO UPDATE`, so it keeps its last value forever once the writer
stops. Serving that as current would make a dead brain daemon render Ollama
permanently green — worse than the dark node it replaces, and the same trap that
let a retention policy prune nothing for months behind a green panel. A row older
than `app_settings.host_probe_staleness_seconds` (default 900 = three brain
cycles) reports **stale**, never its last status; a service never probed reports
**unknown**. Both render neutral, with the age shown, so "I don't know" stays
visibly different from "it's up".

`ollama_models` is the liveness probe rather than the deeper `ollama_embedding`
one on purpose — the latter legitimately reports `skipped_gpu_busy` while the
pipeline holds the GPU lock, and busy is not down.

**A second, vision-pinned Ollama** (`ollama_vision_base_url`, the documented
":11434 all-GPU + :11435 vision-pinned" layout) is covered by
`probe_ollama_vision_models`. An install that pins its judge to a second
endpoint was running the model that grades every article and every frame behind
no probe at all. It stays silent where it does not apply: a blank setting makes
the probe report `not_configured`, the endpoint **omits** that service, and the
console shows no row and the Map no node — rather than a permanently grey
placeholder on every single-instance install. Configure the URL and a row and a
node appear on their own, because the console unions host services it has no
roster entry for, exactly as it unions containers cAdvisor reports.

Note the probe's own caveat: `/api/tags` lists the host-wide model _library_,
which both instances share, so the model count is not instance-specific.
`/api/ps` is deliberately not used instead — an idle instance has unloaded its
model and would report empty, which is healthy, not down.

Contracts: `js/__tests__/api.hosthealth.test.js`,
`tests/unit/services/test_host_service_health.py`.

### The service list is a union, not the roster (2026-09-19)

`serviceHealth()` returns **the roster in `js/data.js` ∪ whatever cAdvisor
actually reports**, not the roster alone. It used to end in
`mock().services.map(...)`: the full `{name=~"poindexter.+"}` vector was
queried and every container the roster didn't declare was read and discarded.
Five real containers were up and unseeable that way — `comfyui`, `rife`,
`stable-audio`, `nut-exporter`, `grafana-renderer` — and unrestartable with
them, since Restart is driven off these same rows. Nothing surfaced the gap:
the page looked complete because it listed everything it had been told about.

A container found this way is appended after the roster and flagged
`discovered: true`, with `sub: 'discovered · not in roster'` — honest that the
row was _found_, not declared. Curated rows keep their metadata; discovery
never overwrites a declared `sub`/`port` or reorders the list. Adding the
service to `js/data.js` upgrades it from discovered to curated.

Contract: `js/__tests__/api.servicehealth.union.test.js`.

### Game mode parks sidecars; parked is not down (2026-09-20)

`poindexter game on` stops the GPU sidecars so the operator can use the machine
(`services/game_mode.py`). Nothing outside the CLI and the brain could see that
state, so the console rendered five deliberately-stopped containers as five
faults: a red **"5 SERVICE DOWN"** banner, a rail badge, and five Restart
suggestions — for a mode the operator switched on themselves. That is the same
defect class as the Map's old hardcoded red edge, and it is the one that does
real damage: a surface that cries wolf during every gaming session teaches the
operator to stop reading red.

`serviceHealth()` now reads `GET /api/game-mode/status`. A container that is
**absent from cAdvisor AND on the active park list** renders neutral
(`parked · game mode`, probe `parked ⏸`) instead of `err`, which drops it out of
the banner, the badge, and the restart list.

Three properties keep this from hiding a real outage:

- **Parked is never `ok`.** The container genuinely is stopped; we only know
  _why_. It reads neutral, like `stale` and `unknown` — not healthy.
- **The suppression cannot outlive the mode.** `status_from_config` returns an
  EMPTY `parked_containers` whenever game mode is inactive or its timestamp is
  unparseable, so the console cannot soften anything once the mode expires. The
  safety is structural, not a caller remembering to check `active`.
- **It fails safe, not quiet.** An unreachable endpoint leaves the set empty, so
  a stopped sidecar reads `down` as before. Excusing a real outage because we
  could not ask would be worse than a red row.

A parked service that is actually _running_ has a cAdvisor series and never
enters this branch — the list means "may be parked", not "is parked".

Contracts: `js/__tests__/api.gamemode.parked.test.js`,
`tests/unit/services/test_game_mode_parked_containers.py`.

### System Map — what it may and may not assert

The Map (`js/modes.jsx`, topology + GPU helpers in `js/map-helpers.js`,
`window.PXMap`) renders live health only. Three rules, each earned:

- **Edge colour is derived, never authored.** `MAP_EDGES` carries flow
  _emphasis_ (`'hot'`) only. A literal `'err'`/`'amber'` in that table painted a
  permanent red link out of `prefect-server` and a permanent amber one out of
  `image-gen-server`, on infrastructure that was healthy the whole time.
  `flowKind(statusA, statusB)` decides at render.
- **One node per GPU, labelled by index.** `gpuCardNodes()` reads the per-card
  `gpu.gpus` array `api.gpu()` has returned since poindexter#921 (the
  `[gpu]` fallback mirrors `panels.jsx`). The map previously showed a single
  node with `'RTX 5090'` hardcoded, reading only the lowest-indexed card — so
  the second card was invisible, and the label was invented (`nvidia_gpu_*`
  exports no model name; `api.gpu()` deliberately returns `name: ''`).
- **The convergence point is a labelled node.** Every GPU consumer's edge lands
  on `gpu-scheduler` (`services/gpu_scheduler.py`, `GET /api/gpu/queue`), which
  is what actually serializes them. It was an _invisible anchor_ until
  2026-09-20 — eight edges fanning into a blank spot, which reads as an
  unlabelled node rather than as the lock arbitrating them.
  **Read the semantics before changing its label:** `holder` is the API
  process's own in-process view, but the pipeline runs in
  `poindexter-prefect-worker`, so a live generation appears here as
  `holder: null`. `waiters` is the cross-process truth (DB-mirrored `gpu_queue`
  rows). An empty queue therefore reports **"no contention"** and never "idle"
  or "free" — nothing is _queued_, but this surface cannot see whether another
  process is mid-render. Contention is never an error state, for the same
  reason a card at 100% util isn't. A failed poll reads "queue unavailable",
  distinct from a quiet one, because both otherwise arrive as an empty object.
- **GPU consumers draw to the pool, never to a card.** Which card a consumer
  lands on is a scheduling fact this surface doesn't have, so a consumer→card
  edge would assert a pinning we'd be making up. A card reporting nothing is
  `off`, never healthy; a card _warns_ on temperature at the same threshold
  the Prometheus rules alert on (`GpuTemperatureHigh`), not on utilisation —
  a card at 100% is doing the work it exists for.

Contract: `js/__tests__/map-helpers.test.js`.

### Note on Prometheus

The local stack runs Prometheus on **`:9091`** (not the upstream default
`:9090`). Set the Prometheus base in the Connection panel if yours differs.

### Dev tip

The Connection panel has a **Dev simulation** dropdown (mock only:
normal / slow / error / empty) so you can exercise loading/error/empty states
without a backend.

---

## 4. Telemetry surface (logs · traces · native history charts)

The **Telemetry** rail tab brings the deep-dive surfaces into the console so
day-to-day operation no longer requires opening Grafana directly:

- **Logs** — native panel, live-tails Loki through the worker proxy
  `GET /api/logs` (the worker reads `data_fabric_loki_url`). Filter by the
  `service` and `level` Loki labels; honest-empty when Loki has nothing.
- **Traces** — native list of recent Langfuse traces (model · latency · QA
  score) via `GET /api/traces` (worker proxy over Langfuse's public API). The
  full **waterfall opens in Langfuse in a new tab** (deeplink) — by design, not
  reimplemented. Requires `langfuse_host` + `langfuse_public_key` +
  `langfuse_secret_key`. The last two are **secrets** — set them via
  `poindexter setup` / `set_secret`, never in `settings_defaults.py`. Until
  they're set, the route 503s and the panel renders honest-empty. The
  waterfall deeplink is built from `langfuse_public_url` (browser-facing,
  default `http://localhost:3010`) — **not** `langfuse_host`, which is the
  Docker-internal name (`http://langfuse-web:3000`) the worker uses server-side
  and the browser can't resolve. Set `langfuse_public_url` to your tailnet URL
  if you drive the console from another device.
- **History charts — native, zero iframes.** Three sections of time-series
  charts rendered by the console's own zero-dep SVG `TimeChart`
  (`js/charts.jsx`; chart math in `js/timeseries.js`, colorblind-safe via
  dash + end-label rather than hue):
  - **HISTORY** — API request/error rate + p95/p99 latency, pipeline
    throughput, spend (API vs electricity axes, never blended), QA
    pass-rate, findings by severity.
  - **GPU & POWER** — GPU utilization / temperature / VRAM / power draw,
    system power, electricity cost.
  - **DATABASE** — connections (total + by state), cache-hit ratio,
    transaction rate, database size, dead tuples.

  Each section has its own range control (1h / 6h / 24h / 7d, ~240 points per
  range) and every chart polls on a 30s cadence with an explicit
  freshness/stale marker. Series come from Prometheus
  `GET /api/v1/query_range` (the `:9091` base from the Connection panel) for
  the API/GPU/power/database reads, and from worker trend routes
  (`GET /api/qa/trend`, `GET /api/findings/trend`) for the QA + findings
  reads.

- **Grafana** — a **deeplink now, not an embed**: the LAUNCH panel tiles and
  the ⌘K Launch group open Grafana (alongside Prefect / Langfuse / GlitchTip /
  Pyroscope / pgAdmin / Prometheus) host-relative in a new tab. The embedded
  `/d-solo` iframes this section used to document are gone — see the "Killing
  the Iframe" dev-diary post — so `GF_SECURITY_ALLOW_EMBEDDING` is **no longer
  a console prerequisite** (the compose files still set it, and anonymous
  Viewer still makes the deeplinked boards render sign-in-free, but the
  console renders fully without either).

---

## 5. Cofounder tab (chat surface, poindexter#948)

The first rail entry opens the **Cofounder** mode — a conversation surface
over the P1 chat backend (`/api/chat/*`, poindexter#947): thread with typed
message parts (markdown, expandable tool chips, task-link cards), an activity
rail (live tool events while a turn streams + session totals), and a composer
with `/` shortcuts. Turns stream as NDJSON over a plain fetch; the parsing +
event→view fold live in `js/chat-helpers.js` (`window.PXChat`) and are
contract-tested in `__tests__/chat-helpers.test.js` + `__tests__/api.chat.test.js`.

- **Mock mode** ships a scripted brain: sends stream the same event kinds the
  real backend emits and persist into the mock thread, so the zero-backend
  demo exercises every render path (including an interrupted turn + Retry).
- **Live mode** requires `console_chat_enabled=true` on the worker (plus a
  tool-capable LLM provider — see `docs/architecture/cofounder-chat.md`).
  Disabled installs render the enablement instructions instead of a dead tab.
- A turn's task-link card deep-links into the existing task-trace mode.
- Reconnect honesty: reopening a thread renders exactly what the store says
  (`complete` / `failed` / `INTERRUPTED` + Retry) — the lazy repair on the
  backend flips stranded turns, so no eternal spinners.

## Notes

- **No build step.** React + Babel run in-browser via pinned vendored scripts
  (`js/vendor/`). Fine for a local operator tool. If it ever needs to ship
  production-fast, the future move is an esbuild/vite precompile of the `.jsx`
  into one bundle and dropping the Babel runtime — documented as a follow-up,
  not done here. That move would also supersede the `no-cache` policy in §1:
  content-hashed bundle filenames are self-busting, so they'd want a long
  `max-age` instead. Until then, revalidation is what keeps a deploy atomic.
- **One token mint per load.** Going live mounts ~11 panels that each hit the
  API; `getToken()` coalesces their concurrent OAuth mints behind a single
  in-flight `POST /token` (and backs off + retries once on a `429`), so a live
  page load mints exactly one JWT instead of a thundering herd that trips the
  worker's rate limiter. Contract-tested in `js/__tests__/api.token.test.js`
  (`npm run test:console`; also gated by the `console-unit` CI workflow).
- **Mobile.** At ≤920px the left rail collapses to a bottom tab bar and the
  masonry becomes a single column; verified down to a 390px phone viewport.
- **Brand.** E3 tokens (cyan/amber, JetBrains Mono + Space Grotesk, square
  corners, colorblind-safe glyphs).
- **Modes.** Console / Feed / Map / Wall + ⌘K command palette + App Settings.
- **Pipeline stage strip.** The seven blocks in `PX.pipeline.stages`
  (`js/data.js`) must cover every node of the live `canonical_blog` graph_def:
  `withLiveCounts()` counts a task only when its `stage` resolves to a block, so
  an unmapped node is counted in _no_ block and vanishes from the strip rather
  than landing in a fallback. Gated by
  `tests/unit/console/test_console_stage_map_covers_graph_def.py`, which fails
  in both directions — a spec node this table lacks, and a fossil node the spec
  has dropped.
