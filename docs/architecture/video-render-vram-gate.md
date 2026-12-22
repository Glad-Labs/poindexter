# Video-render VRAM gate + reclaim

**Status:** gate live (PR 1, 2026-07-12). Reclaim live (PR 2, 2026-07-12) — the idle-WSL-reset half of PR 2 ships disabled pending a supervised live run (see below). **Related:** [`video-pipeline-redesign.md`](video-pipeline-redesign.md), plan `docs/superpowers/plans/2026-07-12-video-render-vram-gate-reclaim.md`.

## Problem

The Wan 2.2 TI2V-5B hero renderer (`scripts/wan-server.py`) loads **~24 GB resident** onto `pipeline_gpu_index` — on the operator box that's the **RTX 5090, which also drives the desktop**. When stale WSL2/Docker GPU retention (`vmwp`/`vmmemWSL`) plus the desktop compositor already hold ~18 GB, the render's 24 GB pushes demand past the card's 32 GB:

- **CUDA OOM** → the render process crashes/SIGKILLs (and can leak its allocation into the WSL VM, shrinking headroom further), and
- **WDDM spills to shared system RAM** → the display compositor starves → **the desktop locks up.**

Root-cause investigation (2026-07-12): the scheduler's pre-render eviction only frees Ollama (~0.3 GB resident), never the ~18 GB actually occupying the card, so the render dispatched blind and oversubscribed. Renders succeeded only overnight, when the desktop was idle and the card was clear.

## The gate

`services/media_infra_health.py::check_media_infra_health` — already the Stage‑2 dispatch health gate for the hero animator (wan-server, or ComfyUI since 2026-09-25, see [Animator probe](#animator-probe-2026-09-25)) / image-gen / DNS — gains a **render‑GPU free‑VRAM preflight**:

1. `services/render_vram.py::render_gpu_free_vram_gb(site_config)` reads live free VRAM on `pipeline_gpu_index` from Prometheus: `nvidia_gpu_memory_total_mib{gpu="<idx>"} − nvidia_gpu_memory_used_mib{gpu="<idx>"}` (base URL `gpu_metrics_prometheus_url`, default `http://prometheus:9090` — the same seam the GPU scheduler already uses). Returns `None` when unreadable.
2. If free VRAM `< media_render_min_free_vram_gb` **or** unreadable, the pass is `unhealthy` (with `vram_insufficient=True`).
3. `services/jobs/dispatch_media_pipeline.py` already **defers the whole cycle** on an unhealthy pass and leaves the piece intact for the next cycle — so a render can never start unless the card has room.

**Fail-closed by design.** An unreadable VRAM reading defers rather than rendering blind — the cost of a false defer (video waits) is trivial next to the cost of a false render (desktop freeze). This mirrors the existing wan/image-gen probes, which also defer on failure.

`vram_insufficient` distinguishes a VRAM-only defer from a wan/image-gen/DNS outage, so the reclaim follow-up (PR 2) can attempt to free VRAM before deferring — a reclaim during an infra outage would be pointless.

### TTS probe (2026-08-15)

The same pass also probes the **configured TTS engine's `/health`** —
`podcast_tts_engine='chatterbox'` → `plugin.tts_provider.chatterbox.base_url`,
anything else → Speaches via `podcast_tts_base_url` (URL resolution shared
with `probe_narration_failure` via `resolve_tts_health_url`). Narration is
fail-soft by design, so before this probe a TTS outage did not defer anything:
it shipped **silent, caption-less videos** (captions are Whisper ASR _of the
narration_, so they die together). The 2026-08-13 outage — the chatterbox
container is an opt-in `--profile tts-hq` service that a stack stop leaves
stopped and a plain `compose up -d` never restarts — ran two days and every
render in the window was operator-rejected. A wan outage defers; a TTS outage
must too.

Skipped entirely when `podcast_tts_enabled` is off (an install that
deliberately runs without TTS keeps rendering, silent by choice) or when no
engine URL resolves. A TTS failure never sets `vram_insufficient` — a VRAM
reclaim can't fix a stopped sidecar. Because `media_reconciliation` requires a
healthy pass before resetting a cap-wedged task's re-dispatch counter, attempts
burned during a TTS outage now also self-heal on recovery, same as wan outages.

### Animator probe (2026-09-25)

Until 2026-09-25 the pass probed wan-server's `/health` whatever
`video_generative_provider` said. Under `comfyui`, which prod runs, wan renders
nothing: it is only the renderer's live VRAM probe. So a wan outage deferred
every media dispatch for a server the render would never call, while ComfyUI,
which renders every hero clip and every presenter shot, was never probed. A
ComfyUI outage let the render go ahead and ship each hero as its still and each
presenter shot as a brand card.

The pass now probes the animator the render will actually call. It resolves
the setting through `video_providers.configured_animator`, the same function
the renderer builds its provider from, so the two cannot disagree:

| `video_generative_provider`                                 | Probe                                                                                      | Down means                                                               |
| ----------------------------------------------------------- | ------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------ |
| `wan21` (the default, and any value no provider implements) | wan-server `GET /health`                                                                   | defer, as before                                                         |
| `comfyui`                                                   | ComfyUI `GET /system_stats` (the route its provider's ready-wait and its healthcheck poll) | defer; the detail names `docker compose --profile comfyui up -d comfyui` |

Under `comfyui` a wan-server outage no longer defers anything. The hero plate
gate then sizes plates from Prometheus, which lags the card by up to ~40 s, and
logs a warning per hero saying so (`live VRAM probe (wan-server /health)
unreadable`). Still not gated: presenter shots render through ComfyUI whatever
the setting says, so an install that animates heroes with `wan21` and also
runs presenters does not defer on a ComfyUI outage. Probing ComfyUI there
would block dispatch on every install that doesn't run it (it is
profile-gated), so doing it right means gating on the persona configuration.
That is a separate change.

## Settings (`settings_defaults.py`, DB-tunable)

| Key                              | Default                  | Meaning                                                                                |
| -------------------------------- | ------------------------ | -------------------------------------------------------------------------------------- |
| `media_render_vram_gate_enabled` | `true`                   | Master switch for the preflight.                                                       |
| `media_render_min_free_vram_gb`  | `25`                     | Min free VRAM on `pipeline_gpu_index` to allow a render (~24 GB model + ~1 GB margin). |
| `pipeline_gpu_index`             | `0`                      | The render/display GPU (existing key — the 5090).                                      |
| `gpu_metrics_prometheus_url`     | `http://prometheus:9090` | Prometheus base URL (existing key).                                                    |
| `media_tts_gate_enabled`         | `true`                   | TTS-engine probe; only consulted while `podcast_tts_enabled=true`.                     |

## Observability

The **Hardware & Power** dashboard carries a dedicated **"Render VRAM gate — free (render GPU)"** stat panel (`gpu="0"` free VRAM in GB, background red below the 25 GB gate / green at or above) — the at-a-glance "is video gated right now?" signal, so a quiet video lane during desktop use reads as _expected deferral_, not a failure. The broader per-GPU trend stays on the adjacent "VRAM headroom" panel (`nvidia_gpu_memory_used_mib` / `nvidia_gpu_memory_total_mib`). A deferral is also visible as a `dispatch_media_pipeline` scheduler log `detail='… render-GPU free VRAM … < 25 GB required …'`.

> The panel's `gpu="0"` filter mirrors the `pipeline_gpu_index` default; a static dashboard can't read `app_settings`, so if you retune `pipeline_gpu_index`, update the panel query to match.

## Reclaim (PR 2, 2026-07-12)

The gate alone only _prevents_ the lockup — it doesn't free anything, so with the WSL GPU baseline high, renders would mostly just **defer forever**. PR 2 adds an active, bounded reclaim before giving up:

1. **Hard image-gen unload** — `POST /unload {"hard": true}` (`scripts/image-gen-server.py`) now unloads the pipeline _and exits the process_. `torch.cuda.empty_cache()` alone does **not** return the CUDA context/reserved pool to the host under WSL2 (confirmed 2026-07-12: soft `/unload` freed 0 GB; a container restart freed ~7 GB) — only a process exit does. Docker's `restart: unless-stopped` on `poindexter-image-gen-server` brings it back; it lazy-loads on the next `/generate`. The pre-existing soft `/unload` (no body) remains the default for direct `_unload_image_gen()` calls; since 2026-08-25, `prepare_mode('ollama'/'idle')` ride the shared hard ladder instead (see below).
2. **`gpu_scheduler._unload_image_gen(hard: bool = False)`** — the scheduler's existing eviction helper gained the `hard` param; it POSTs `{"hard": true}` when set. A hard call's HTTP response commonly reads as a connection error (the process exits before uvicorn can flush the response) — that's the reclaim _working_, not a failure; logged at debug, distinct from the "server likely offline" case.
3. **`services/jobs/dispatch_media_pipeline.py::_attempt_vram_reclaim`** — when the gate's pre-dispatch probe is unhealthy **specifically because `vram_insufficient=True`** (never for a wan/image-gen/DNS outage — restarting image-gen mid-outage is pointless), the job: evicts Ollama (`gpu._unload_ollama_models()`, ~0.3 GB) → hard-unloads image-gen (~7 GB) → soft-unloads chatterbox → hard-unloads wan → sleeps `media_render_reclaim_settle_seconds` (default `8`, lets the freed VRAM show up in the next Prometheus scrape) → re-probes the gate **once**. A healthy re-probe lets the cycle dispatch immediately; still-unhealthy falls through to the pre-existing defer path unchanged. Bounded to one reclaim attempt per cycle — never a retry loop.

   The **wan rung** (poindexter#962, 2026-08-01) exists because wan's own idle unloader frees only the pipeline _objects_: the process keeps its multi-GB CUDA reserved pool until exit — observed **10,240 MiB still held ~6.5 h after the last render**, pinning the gate under its floor all night with no lever able to touch it. `POST /unload {"hard": true}` mirrors image-gen's contract exactly: measures `memory_reserved` (allocated is ~0 by construction after the object drop), declines with `nothing_to_reclaim` below the `WAN_HARD_UNLOAD_MIN_RESERVED_MB` floor (default 512, env — the wan-server is deliberately DB-free), else exits so Docker's `restart: unless-stopped` revives it cold. `scripts/wan-server.py` is **baked into its image** — activating a change there needs `start-stack.sh build wan-server`, not a restart.

### The ghost on the ladder (poindexter#999, 2026-08-07)

`stable-audio` — the SFX server — was squatting **~11 GiB on the render GPU** with `"model_loaded": false`, and no lever in the system could touch it: its `/unload` was soft-only, and it had never been added to `_attempt_vram_reclaim`.

| step                      | GPU0                           |
| ------------------------- | ------------------------------ |
| before                    | 13071 MiB                      |
| after soft `POST /unload` | 13068 MiB — **freed 3 MiB**    |
| after process restart     | 2107 MiB — **freed 10.96 GiB** |

This is the same defect as wan (#962) and image-gen before it — dropping the model objects returns nothing, because what squats is torch's caching-allocator pool plus the CUDA context, and only a process exit returns those. It is the third instance, so **treat it as a class, not an incident**: any GPU sidecar that lazy-loads a model needs the hard-unload contract _and_ a seat on the ladder, or it becomes invisible dead weight.

It also explains the `vram_reclaim_ineffective` findings. wan peaks at **25.4 GiB** (measured, production geometry 480x832 x117f x50steps — 144.1s, matching the live server's logged 147.3s / 147.8s renders) on a 31.8 GiB card. With an 11 GiB ghost the arithmetic was 36.4 GiB on a 31.8 GiB card: **impossible**, and the reclaim reported "freed nothing" because it was dutifully evicting four services that between them held almost nothing.

Fixed by mirroring wan's contract exactly — floor-gated `os._exit(0)` behind `{"hard": true}` (`STABLE_AUDIO_HARD_UNLOAD_MIN_RESERVED_MB`, default 512), the in-flight decline from #992 so the reclaim can never kill a render it is trying to make room for, a self-driven hard exit on the idle path, and `vram_reserved_mb` + `inflight` on `/health` so the next squat is one curl away instead of an nvidia-smi PID hunt.

### One ladder, and the other direction (2026-08-25)

The #999 lesson generalized: a rung missing from "the ladder" is invisible precisely when it matters, and by 2026-08 there were about to be **two** hand-maintained lever lists (`_attempt_vram_reclaim` plus a new LLM-side caller). The lever list therefore moved to **`GPUScheduler.reclaim_render_vram(include_ollama=...)`** — ollama → image-gen(hard) → chatterbox → wan(hard) → stable-audio(hard) → comfyui(hard) — and every caller (`_attempt_vram_reclaim`, `prepare_mode('ollama'/'idle')`, the cold-load guard below) runs that one method. New GPU sidecars get their rung there, once.

The same day supplied the reverse-direction incident the ladder had never covered: the hourly topic harvest requested `structured_extraction_model` (`gemma-4-31B-it-qat:latest`, ~18 GB) from the primary Ollama, which cold-loaded it onto the render GPU while **ComfyUI idle-squatted 7.4 GB** between renders. The fit failed — `CUDA error: out of memory`, a llama-server segfault, a CPU-projector retry — and the OOM storm took down Chrome and Claude Desktop, whose GPU processes render on the same card. Media renders had always evicted Ollama first (`ollama_unload`); nothing evicted media before a big Ollama load.

**The cold-load guard** (`services/llm_providers/coldload_guard.py`) closes that: before `LiteLLMProvider.complete()`/`stream()` dispatches to a local Ollama-prefixed model, it checks `/api/ps` (resident → no-op, the steady-state cost is one ~2 ms local GET) and `/api/tags` (below `coldload_reclaim_min_gb`, default 8 → no-op), and only for a big non-resident model runs `reclaim_render_vram(include_ollama=False)`. Every rung declines mid-render and no-ops when its sidecar is absent, so the guard is safe on every install; it never raises and never blocks the LLM call. Tunables live on the `plugin.llm_provider.litellm` config row: `coldload_reclaim_enabled` / `coldload_reclaim_min_gb`.

**Only for loads that land on the render GPU (2026-09-25).** The guard first shipped on the belief that the GPU-1-pinned judge instance (:11435, `KEEP_ALIVE=-1`) is always warm and so never fires it. It is not always warm. The judge reloads several times a day, and each cold call (qwen3-vl, 19.6 GB) ran the full ladder against GPU 0. That included the shot-QA score pass inside video renders. RIFE and chatterbox unloaded, ComfyUI got a hard `/free`, and wan / image-gen / stable-audio were queued for restarts. At 14:58Z one such pass, during an image fan-out, got ComfyUI (holding 19.8 GB) restarted by the brain's squat rule, and all of it cleared a card the judge never touches. The guard now asks where the instance the call resolves to loads its models: `gpu_scheduler.ollama_host_devices(api_base)` maps `ollama_base_url` → `llm_primary` and `ollama_vision_base_url` → `qa_judge` and reads their cards from `gpu_lock_scopes`, the same hardware claim the device-scoped GPU lock serialises on. `render_devices()` is `gpu_lock_scopes["render"]` ∪ `pipeline_gpu_index`. The ladder is skipped only when both sets are known and disjoint; the skip is logged with both card lists. Anything unproven runs the ladder as before: an unrecognised host, a role missing from the map, a malformed map, or `gpu_lock_per_device_enabled=false` (the shipped two-card map describes the operator box until an operator turns scoping on). Placement is keyed on the instance URL, never on model names, so moving a model back to :11434 re-arms the ladder with no config change. Unpinning the judge is the same one edit the lock already requires: widen `qa_judge` in `gpu_lock_scopes`.

> **Measured, not computed.** CPU offload was evaluated as an alternative (`enable_model_cpu_offload`): it does work now that the old ~23 GB WSL RAM ceiling is gone, cutting wan's peak to **15.5 GiB** — but at **324.8s vs 144.1s**, a 2.25× penalty. Reclaiming the ghost buys more headroom for free, so offload stays unused. Keep it in mind only for a card that genuinely cannot be cleared.

### The ghost's host-RAM twin (2026-08-26, `poindexter/brain/comfyui_ram_watch.py`)

The #999 lesson has a second axis. On 2026-08-26 the ComfyUI sidecar's main python had accumulated a **28.6 GB host-memory footprint (13.9 GB RSS + 14.8 GB swap)** across renders, filling the box's 47 GB swap. Every lever on the ladder was useless against it by construction: `_unload_comfyui`'s `POST /free` drops the model objects and empties the CUDA allocator — that returns **VRAM** — but the process's own heap and its swapped-out pages belong to the same "only a process exit returns it" class as the VRAM ghost. A queue-idle `docker restart poindexter-comfyui` returned ~30 GB instantly, and the sidecar lazy-reloads weights on the next render, so an idle recycle costs one cold load and nothing else.

The automated lever is a **brain-daemon probe**, not a worker job, because the worker container has no docker API access — the brain runs with the docker socket for exactly this class of self-heal (same home as the Postiz queue-wedge restart, whose shape it mirrors). Each 5-minute cycle, `run_comfyui_ram_watch_probe`:

1. no-ops when `GET {video_comfyui_server_url}/queue` is unreachable — the profile-gated sidecar simply isn't up on most installs, and a hung-but-running sidecar is deliberately out of scope (a queue you cannot read is a queue you cannot prove idle);
2. no-ops when anything is in `queue_running`/`queue_pending` (the poindexter#3094 posture, same as the `/free` rung: a running renderer must never be bounced by a reclaim lever), **or while any process holds the GPU lock as `video`**. A multi-clip render holds that lock for the whole render, but ComfyUI's queue sits empty for the 10-20 s between its clips while the renderer clears VRAM and uploads the next frame. On 2026-10-16 a recycle landed in one of those gaps: the next clip was submitted to the restarting sidecar, and the render waited out its 1500 s timeout on a prompt the new process had never heard of. The probe reads the lock straight from `pg_locks` (base key `GPU_ADVISORY_LOCK_KEY`, holder `application_name` `poindexter-gpu:video:…`), since the brain does not import the scheduler; a test pins both constants to the scheduler's. An unreadable lock counts as held. The provider's poll was fixed in the same change: a prompt in neither `/history` nor `/queue` for three polls in a row now fails as "lost" within seconds;
3. reads PID 1's `VmRSS` + `VmSwap` via `docker exec … cat /proc/1/status` — PID 1 **is** the accumulator, since the compose service runs an exec-form `command: ["python", "main.py", …]`;
4. above the watermark, **re-checks `/queue` immediately before acting** (a render enqueued between qualify and restart defers the recycle — an unknown queue counts as busy), then `docker restart`s the container.

Every recycle emits a `comfyui_ram_recycled` finding (`info` — Findings-board visibility, never pages); a failed restart emits `comfyui_ram_recycle_failed` at `warn` so a broken lever routes per the `findings.<kind>` policy instead of failing silent. The cooldown exists for one reason: a watermark set below the sidecar's healthy working set must degrade into an hourly bounce, not a bounce per 5-minute brain cycle.

| Key                                    | Default | Meaning                                                                                                                    |
| -------------------------------------- | ------- | -------------------------------------------------------------------------------------------------------------------------- |
| `comfyui_ram_recycle_enabled`          | `true`  | Master switch for the brain-side recycle probe.                                                                            |
| `comfyui_ram_recycle_watermark_gb`     | `20`    | PID-1 RSS+swap (GB) above which a verified-idle sidecar is restarted. Generous: only cross-render accumulation crosses it. |
| `comfyui_ram_recycle_cooldown_minutes` | `60`    | Minimum gap between recycles (restart-loop protection). `0` disables the cooldown.                                         |

### Two-phase render order (poindexter#966, 2026-08-01)

The per-clip pre-hero unload above turned out to need the render order #907 originally proposed. The render pass was sequential, so a **mid-list** hero evicted image-gen while ~24 GB of wan crowded the card — every later image-gen-family shot, and every later hero's own init still, failed deterministically into a Pexels substitute (task e68e4fe8 rendered twice, substituting the identical 4 shots both times; QA can't see it because substitutes are real footage). `_render_pass` (`shot_list_renderer.py`) now runs two VRAM-coherent phases: **still phase** — every non-hero shot plus every hero's image-gen init still, in list order, with image-gen resident throughout; **hero phase** — each pre-rendered still animated via wan (`_render_hero_still` / `_animate_hero`). The first animation's hard-unload now fires when image-gen has no work left in the pass; later heroes' unload calls no-op via the `nothing_to_reclaim` decline.

This closes the ~7 GB image-gen slice of the deficit. The remaining ~8.6 GB stuck in WSL2's `vmwp`/`vmmemWSL` (stale Docker GPU retention that outlives any container restart) needs a host-side `wsl --shutdown` + Docker Desktop restart — that's the idle-only WSL reset below.

### The still phase reclaims through the ladder too (2026-12-22)

`_clear_wan_for_stills` clears the card before a render's stills. It named two
sidecars itself, wan and ComfyUI, which is the per-caller lever list the ladder
exists to replace, and it missed the same one the ladder once did. A news Short
generates its music bed immediately before the render, and Stable Audio keeps
about 11 GB on the card after it finishes. image-gen needs about 18 GB of the
32 GB card, so its load failed with `CUDA out of memory` and every
image-gen-family shot shipped as a substitute: 4 of the 4 news Shorts rendered
on 2026-12-20 and 12-21, and 10 of 29 in October. Per-process VRAM from
Prometheus at one failure: stable-audio 10,968 MiB, image-gen 17,904 MiB,
117 MiB free.

It now calls `reclaim_render_vram(include_ollama=False, exclude=("image-gen",),
soft=("comfyui",))`. image-gen is excluded because the stills are about to use
it, ComfyUI stays a soft `/free`, and Ollama is left to the eviction the render
already runs before this point. `test_stills_reclaim_ladder.py` derives the
rung set from the scheduler, so a rung added to the ladder is covered here the
day it lands.

### The reclaim is not free — two guards (2026-07-28)

A hard unload costs image-gen a cold start plus a lazy model reload, and **any `/generate` landing in that window fails**. On the article path a failed render used to silently become a stock photo, so an over-eager reclaim degrades blog images to buy VRAM for a video render that may never happen. Two guards keep that trade honest:

1. **Server-side floor.** `/unload {"hard": true}` now refuses to exit unless at least `image_gen_hard_unload_min_reserved_mb` (default `512`) is actually **reserved**. The endpoint previously logged `torch.cuda.memory_allocated()`, which is `0` by construction immediately after `unload_pipeline()` drops the tensors — so the number it printed could never detect the thing it was trying to reclaim. `torch.cuda.memory_reserved()` is the caching-allocator pool a process exit really returns, and it is what the gate reads.
2. **Caller-side cooldown.** The per-cycle conditions were already correct (eligible work **and** a specifically-VRAM failure), but nothing remembered across cycles, so on a 5-minute cron a reclaim that _cannot_ help simply repeated forever. After a reclaim that runs and leaves the gate unhealthy, `dispatch_media_pipeline` now sits out `media_render_reclaim_cooldown_minutes` (default `30`) and emits a `vram_reclaim_ineffective` finding. A reclaim that works clears the marker immediately.

**Observed 2026-07-27** (the regression these guards close): image-gen hard-unloaded every 5 minutes for 2+ hours, each exit logging `vram_used=0 MB`, each freeing nothing, each opening a cold-start window — while the re-probe kept failing and the render never ran. Every one of those exits was pure loss, paid for in downgraded article images.

### The gate holds no reservation — mid-flow choreography (2026-07-29, poindexter#907)

The preflight checks free VRAM **once**, before the flow starts, and nothing keeps that VRAM reserved for the minutes a render takes. So the gate can pass honestly and the render still lose the card to a concurrent consumer.

Measured on the operator box, 2026-07-29:

| time        | event                                                               |
| ----------- | ------------------------------------------------------------------- |
| 05:03:45    | gate passes — **29.4 GB free** on GPU0, render dispatches           |
| 05:03–05:07 | **image-gen loads 25.1 GB** to illustrate the _next_ article        |
| 05:06:36    | wan OOMs — **98 MB free**, its own process holding just **1.82 GB** |
|             | → `hero_render_fallback`; the clip ships as a Ken-Burns still       |

wan was **crowded out, not too big** — note it held only 1.82 GB of its own at the moment it failed. This is why no `media_render_min_free_vram_gb` value fixes it: the crowding happens _after_ the check, so raising the bar just admits fewer renders that fail the same way. 18 `hero_render_fallback` findings trace to this.

Two fixes, matching the two defects in the issue:

1. **Clear the card at the point of use.** `shot_list_renderer._clear_image_gen_for_hero` hard-unloads image-gen immediately before each wan load (`video_hero_unload_image_gen`, default on). Best-effort — a failed reclaim must not turn a _possible_ render into a _certain_ skip. Cheap to repeat: once image-gen holds nothing the server declines the exit (`nothing_to_reclaim`), so only the first call of a run actually pays.
2. **Stop a failed load from latching.** `wan-server._ensure_pipeline_loaded` now releases the partial load (`_release_partial_load` — an OOM part-way through `.to("cuda")` used to strand ~14.9 GB with no handle) and only latches `degraded` for _persistent_ causes. An OOM is a statement about the card at that moment, not about the model, so it stays retryable instead of 503-ing every later request until a container restart.

### The finding carries the server's own reason (poindexter#996, 2026-08-07)

Every failure above surfaces as a `hero_render_fallback` finding — and until this fix all of them said the same thing:

> `wan provider returned no result — check wan-server logs/health`

That is the least useful true statement available. It points at a server that had usually answered, and answered precisely: `500 OutOfMemoryError: CUDA out of memory. Tried to allocate 1.48 GiB. GPU 0 has a total capacity of 31.34 GiB of which 1.47 GiB is free.` And because wan hard-exits after an OOM (and after a reclaim), the container that produced the miss is normally gone by the time anyone reads the finding — the logs it directs you to no longer exist.

The plumbing for this was already correct end to end: `_emit_hero_fallback_finding` takes a `reason` and puts it in `extra.reason`, and `_render_generative_clip` returns `(ok, reason)`. The break was one layer down — `wan2_1._generate_to_path` returned a bare `bool`, logging the status and body at ERROR level and discarding both.

Now:

- `_generate_to_path` returns `(ok, reason)`, unwrapping FastAPI's `{"detail": …}` so the reason reads as the exception the server actually hit.
- `Wan21Provider.last_error` carries it out of `fetch()`. The `VideoProvider` contract is unchanged — `fetch` still returns `[]` — so no other consumer is affected. It is reset at the top of every `fetch`, so a reused instance can never report a stale reason.
- `_render_generative_clip` prefers it; the old generic string survives only as the last resort for a provider that somehow reported nothing (an unlabelled miss being worse than a vague one).

The reason is capped at `_MAX_REASON_CHARS` (400) — deliberately more generous than the 200-char log clip, because the _tail_ of a CUDA OOM message ("Tried to allocate 1.48 GiB … 1.47 GiB is free") is its diagnostic half.

### Idle models, and tenants that arrive mid-wait (2026-09-23)

One render of f555bedc lost two of its three long-video heroes to stills even
though the ladder was working. Two separate things were on the card:

- **Our own idle models.** The render's caption-fidelity check transcribes the
  narration through speaches, which then keeps faster-whisper-medium and
  Kokoro resident on its idle timer (`WHISPER__TTL=300`), about 2.1 GB. That
  speaches process was running Kokoro on the CPU (see
  `docs/operations/speaches-kokoro-gpu.md`), so none of the 2.1 GB was Kokoro.
  A Kokoro session on the GPU also holds an onnxruntime CUDA arena until the
  same timer fires, which reached 6.8 GB after one 5,069-character read. RIFE
  keeps its model after interpolating a hero, about 0.86 GB. Neither was a
  rung, so every hero wait started just under the 27 GB plate (25.8, 26.8 GB).
  One hero only animated because speaches' timer fired 23 s into its wait,
  and the log credited "the ladder's evictions". RIFE is now a soft rung in
  `reclaim_render_vram` and in the pre-hero clear: it answers `busy`
  mid-interpolation and is never restarted. speaches is handled by its own
  timer, now `WHISPER__TTL=60` (see below): it was a rung for one day and
  that rung wedged it.
- **A tenant that loads DURING the wait.** The pre-hero clear runs once, before
  the wait. An unrelated local app (a dev server calling `ollama-primary` on
  `:11434`, which is pinned to the render GPU with a 1 h keep-alive) loaded an
  18 GB model 78 s into a hero wait: headroom went 25.8 → 7.4 GB and nothing
  evicted it. Both the hero and the presenter waits now treat a reading ≥ 2 GB
  below the previous one as a newcomer and evict again, using only levers
  with no restart side effect: Ollama (confirmed against `/api/ps`) and
  RIFE. Never the image-gen hard rung, whose squat rule would queue a
  restart on a card that is short because of someone else's model (the
  restart-storm trap). `video_reclaim_reclear_max` bounds the re-clears per
  wait: each one makes that client reload on its next call, and an unbounded
  eviction/reload loop is a model-thrash loop.

### speaches is never unloaded through its API (2026-09-24)

The speaches rung added on 2026-09-23 called `DELETE /api/ps/{model}`, and that
call deadlocks speaches' Whisper manager. `WhisperModelManager.unload_model`
holds the manager's `threading.Lock` while it unloads, and the unload callback
(`_handle_model_unloaded`) takes the same non-reentrant lock again on the same
thread. The request never returns, and every later transcription logs
`Loading model …` and then waits on the lock forever. `/health` keeps answering
200, so the Docker healthcheck is a slow witness: in prod speaches was wedged
from 13:19, was only marked unhealthy at 16:14, and stayed wedged until a
manual restart at 18:48. Every render in between shipped without captions. A throwaway container of the pinned image reproduces it on CPU:
transcribe, `DELETE /api/ps/Systran/faster-whisper-medium`, transcribe again,
and the second transcription never returns. Kokoro's and Piper's managers have
the same structure (same lock, same callback), so neither may be unloaded
through the API either.

The timer path is safe: `SelfDisposingModel`'s idle timer unloads on its own
thread, which does not hold the manager lock. So idle Whisper now leaves the
card on that timer, shortened from 300 s to 60 s because a render's caption
check runs right before its hero clips. A cold load costs about 2 s.
`TestSpeachesHasNoUnloadLever` in `test_gpu_scheduler.py` fails if a
`DELETE …/api/ps/…` call comes back into the scheduler under any name, and the
choreography tests fail if the pre-hero clear or the mid-wait eviction touches
speaches at all.

Finding who loaded something is `journalctl -u ollama-primary` around the drop:
a `starting llama-server` line plus its `[GIN] POST`. Client `::1` means a
host process; `172.18.0.x` means a container.

### Plate thresholds per animator, measured at 1 s (2026-09-25)

On the 2026-09-24 re-render of f555bedc every hero logged `hero headroom
26.9GB -> 26.9GB after 24 poll(s) / 120s budget (needs 27GB)` and shipped at
704x400. The 27.0 GB bar was wan's: diffusers wan peaks at 25.2 GB at
832x480 and cannot offload, so short of that it OOMs. ComfyUI took over as
the animator (`video_generative_provider=comfyui`) and inherited the bar
without ever being measured, except as 30 s Prometheus samples.

**Method.** One real f555bedc hero (shot 4's still and prompt), prod regime
(Wan 2.2 14B fp8 two-expert i2v, 20 steps, cfg 3.5, no LoRA, 81 frames),
driven through `ComfyUIProvider` from the prefect-worker. Each run held
`gpu.lock("video")` and ran the production pre-hero clear first, like a real
render. `nvidia-smi` sampled per-process memory every 1 s and device memory
every 250 ms. For the lower readings, a throwaway container held a fixed torch
allocation on the 5090 (a "ballast"). It existed only while the lock was
held, and each run ended with a soft `/free` so ComfyUI gave the card back.
Scratch MP4s only; nothing was approved or published.

| run | plate   | gate reading | render (s/step) | ComfyUI peak / steady | lowest card free | card < 2 GiB free |
| --- | ------- | ------------ | --------------- | --------------------- | ---------------- | ----------------- |
| R1  | 832x480 | 26.5 GiB     | 392 s (17.1)    | 24.7 / 18.8 GiB       | 2,296 MiB        | 0 s               |
| R2  | 704x400 | 26.3 GiB     | 226 s (10.0)    | 23.9 / 21.1-23.0 GiB  | 2,249 MiB        | 0 s               |
| R3  | 832x480 | 21.9 GiB     | 368 s (17.2)    | 20.5 / 14.4 GiB       | 2,053 MiB        | 0 s               |
| R4  | 832x480 | 15.9 GiB     | 382 s (17.6)    | 15.7 / 12.3 GiB       | **673 MiB**      | 1.75 s            |
| R5  | 704x400 | 20.3 GiB     | 237 s (10.0)    | 18.8 / 15.1-16.2 GiB  | 2,257 MiB        | 0 s               |

"Gate reading" is what `_hero_headroom_gb` returned after the clear: live
device free from wan's `/health` plus ComfyUI's pool, which reads ~0 under
cudaMallocAsync. "Steady" is ComfyUI's footprint while sampling; "lowest
card free" is the whole 32,607 MiB card at 250 ms. Before each run ComfyUI
idled at 0.5-0.7 GiB. The other residents were chatterbox 0.7, RIFE 0.6,
speaches 0.5, wan-server 0.5, image-gen 0.5 GiB, and ~1 GiB of desktop.

What the runs show:

- **ComfyUI's peak is not its requirement.** ComfyUI 0.36 runs comfy-aimdo
  (`--reserve-vram 1.5`, NVML pressure). It grows into whatever the card has
  free and pages weights back out when other processes need the room. On an
  empty card both plates drove the card to ~2.2 GiB free, and each peak was a
  three-sample transient of cache on top of the work: in R1 the text encoder
  was still cached when the first step's activations landed, in R2 the second
  expert paged in over the first. 704x400 held _more_ than 832x480 in its first
  phase, because its smaller activations left room for the encoder. A
  threshold of "peak + margin" would describe the card, not the render.
- **Paging is nearly free.** At 15.9 GiB, 832x480 still ran at 17.6 s/step
  against 17.1 on the empty card. Each step is ~17 s of compute, and
  re-streaming the 14 GB fp8 expert over PCIe takes well under a second.
- **The desktop is the real limit.** At 15.9 GiB the load transient, with the
  encoder still cached while the 13.6 GB expert paged in, took the whole card
  to 673 MiB free for about 1 s before aimdo reacted. The 5090 also drives the
  display, and that is the zone where Chrome and XWayland crashed on
  2026-07-26. At 21.9 GiB the worst second still left 2,053 MiB.

So each ComfyUI threshold is the lowest measured reading where the render ran
at full speed _and_ the card kept 2 GiB free: **832x480 = 22.0 GiB**
(measured at 21.9) and **704x400 = 20.5 GiB** (measured at 20.3). The ≥2 GiB
left at the worst second is the margin for everything else on the card. The
idle contexts are already inside the reading. Against the readings the gate
actually sees after the clear (26.1-26.9 GiB), 832x480 now clears with 4 GiB
to spare, and the wait no longer spends its 120 s budget chasing a bar
ComfyUI does not need. wan keeps 27.0 / 22.0.

Thresholds are **per animator** (`_HERO_PLATE_MIN_FREE_GB`, DB-tunable as
`video_hero_{full,floor}_plate_min_free_gb_{wan21,comfyui}`), because one
shared bar is how this happened: the footprint belongs to the engine, not the
plate. The renderer picks the pair per render from `video_generative_provider`,
so a provider flip brings its own calibration. Re-measure after a ComfyUI
model or regime change. The prod regime is the heavy one (cfg 3.5 batches
cond + uncond; the code-default 4-step LoRA regime runs cfg 1.0), so these
defaults are conservative for the fast regime. A value that is not a positive
number falls back to the calibrated default with a warning.

**The idle wan-server stays off the pre-hero clear, and now holds nothing.**
Its ~0.5 GB looked like the obvious lever (it alone was bigger than the 0.1 GB
miss), but a throwaway container of the wan-server image showed what it was.
Importing torch, `is_available`, device properties and allocator stats: 0 MiB.
The instant `torch.cuda.mem_get_info(0)` ran: 498 MiB, with 0 MB reserved and
0 MB allocated. That call was `/health`'s `device_free_mb`, which the hero gate
polls every 5 s and the Docker healthcheck every 30 s, so the context never
left. The hard unload is floor-gated on reserved memory, so it declined
(`nothing_to_reclaim`, as the cold-load guard logs), and the brain's restart
executor skipped the same process as "0.49 GB, below the 1.0 GB squat floor".
A forced exit would only have blinded the gate until the next poll created the
context again.

**`/health` reads NVML since the same day.** `device_free_mb` now comes from
`nvmlDeviceGetMemoryInfo` (`nvidia-ml-py`, installed in its own image layer so
the cached dependency layer is reused unchanged). The NVML handle is matched
to CUDA device 0 by UUID, so CUDA and NVML device ordering cannot disagree.
NVML reads the driver's counter without a context: in the throwaway container
the NVML calls held 0 MiB, and NVML free and `mem_get_info` free were both
21,673 MiB at the same instant. `/health` names the read in
`device_free_source`. If NVML is unusable (an image without the binding, or no
`utility` driver capability), it falls back to `mem_get_info`, logs one
warning and reports `"cuda"`, which is the old behaviour, context included.
`vram_used_mb` is still this process's torch allocations, which the renderer
adds back. `vram_total_mb` still comes from `get_device_properties` (32,088
MiB, CUDA's usable total; NVML's 32,607 includes the driver's reserve).

Verified live after the rebuild, per PID from the host's nvidia-smi every 2 s:

| state                                                                                  | wan process                         | `/health`                                     | nvidia-smi free |
| -------------------------------------------------------------------------------------- | ----------------------------------- | --------------------------------------------- | --------------- |
| old image, idle                                                                        | 498 MiB                             | `idle`, 26,785 (no source field)              | 26,786 MiB      |
| new image, idle through 3 healthchecks (47 samples)                                    | 0 MiB                               | `idle`, 27,292, `nvml`                        | 27,293 MiB      |
| after the first `/generate` (256x256, 5 frames, 2 steps, under `gpu.lock("video")`)    | 23,081 MB resident (62 s cold load) | `ready`, 2,091, `nvml`, `vram_used_mb` 23,090 | 2,092 MiB       |
| after `POST /unload {"hard": true}` (exited at 9,610 MB reserved; Docker restarted it) | 0 MiB                               | `idle`, 27,292, `nvml`                        | 27,293 MiB      |

The render returned a 5-frame h264 clip in 2.2 s. The renderer's own
`_live_free_vram_gb` read 26.65 GB before it and 24.59 GB after (free plus
wan's own pool, as designed). An idle wan now leaves its ~0.5 GB to the gate
reading instead of squatting on it. The pre-hero clear still leaves wan alone,
because there is nothing left to reclaim and a forced exit would only blind
the gate while the container restarts.

> **Correction, same day.** "An idle wan now leaves its ~0.5 GB to the gate
> reading" is true only for a wan that has **never loaded a model** — the
> healthcheck-only row in the table above. A wan that loaded and then
> soft-unloaded (its own idle timer, or the ladder's soft rung) is a different
> case, and it is not fixed by the `/health` change: see the next section,
> where the same live container is caught holding exactly that context.

### The context outlives the reserved pool too — RIFE, chatterbox, stable-audio, and wan's own hard-unload floor (2026-09-25)

The `/health` fix above stopped `/health` itself from creating a context. It
did nothing for the **hard-unload floor**, which has the identical blind spot
for a different reason: `_hard_exit_if_reserved_pool` (wan) and its siblings
(`_hard_exit_if_reserved_pool` on stable-audio, RIFE's floor, chatterbox's
idle timer) all measure `torch.cuda.memory_reserved()`, and dropping the model
objects takes that to ~0 by construction — the context is not reserved memory,
so the floor reads "nothing to reclaim" forever once the model is gone. This
is the identical defect the [ghost on the
ladder](#the-ghost-on-the-ladder-poindexter999-2026-08-07) fixed for
stable-audio's multi-GB reserved pool, one layer deeper: after that fix
correctly returns the pool, a few hundred MiB of context is still left behind,
and the pool-based floor cannot see it either.

**Measured** (throwaway containers of each image, per PID from the host's
nvidia-smi; wan's row is the live production container, caught mid-session
with `restarts=0` — no throwaway needed):

| sidecar      | after first use | after the model is dropped | `memory_reserved` then |
| ------------ | --------------- | -------------------------- | ---------------------- |
| RIFE         | 720 MiB         | 622 MiB                    | 0 MB                   |
| chatterbox   | 3.9 GB          | 660-704 MiB                | 20 MB                  |
| stable-audio | 10,952 MiB      | 670 MiB                    | 40 MB                  |
| wan          | 23,081 MB       | 498 MiB                    | 0 MB                   |

Each of these is small next to the multi-GB ghosts #999 and #962 fixed, but
they are **permanent** in exactly the same way: nothing on the reclaim ladder,
the brain's restart executor, or either sidecar's own idle path could ever
return them, so they were a standing ~2 GB tax on the render GPU with no lever
reaching it. wan's case matters most: `no_fit` on a card that reads 498 MiB
short is indistinguishable from one that is genuinely full, and the director
step reads exactly that gate.

**Fix: an exit gate that reads what the driver counts for the process, not
what the allocator has returned.** Each of the four sidecars gained
`_process_vram_mb()` — `nvmlDeviceGetComputeRunningProcesses` on every visible
GPU, filtered to `os.getpid()`, summed — reusing the same `nvidia-ml-py`
dependency and UUID-matching approach the `/health` fix above already proved.
wan's version reuses the NVML module `/health` already resolved rather than
initialising a second time. `_exit_gate()` gates the hard `/unload` **and**
the idle/self-unload path on this count against a small floor
(`*_HARD_UNLOAD_MIN_PROCESS_MB`, default 128 — every context measured above
clears it), falling back to `memory_reserved` only when NVML is unusable
(missing binding, no `utility` driver capability), exactly like the `/health`
fallback. A response now reports `vram_process_mb` / `vram_process_source`
alongside the pre-existing `vram_reserved_mb`, so a decline carries its own
evidence instead of requiring an nvidia-smi PID hunt to interpret.

RIFE's ladder rung stays **soft-only** on purpose — it runs before every hero
render and on every mid-wait newcomer eviction (see [Idle models, and tenants
that arrive mid-wait](#idle-models-and-tenants-that-arrive-mid-wait-2026-09-23)),
and exiting it that often would cost a cold start per hero. Its own idle
timer (`RIFE_IDLE_TIMEOUT`, default 300s) is where the exit happens instead.
Those exits still climb its `RestartCount` (87 in ten days by 2026-10-07), so
all five sidecars that `os._exit(0)` to hand a context back (image-gen, wan,
rife, stable-audio, chatterbox) are listed in
`container_restart_loop_planned_exit_containers`. The [restart-loop
probe](../../src/cofounder_agent/poindexter/brain/container_restart_loop_probe.py)
excuses their growth only while the exit was clean: code 0, running again, not
unhealthy, and at most `container_restart_loop_planned_exit_max_per_cycle`
(10) restarts in one cycle. Before that list existed, a render that hard-unloaded
image-gen three times inside one cycle paged a critical "restart-looping"
(2026-10-06). Chatterbox's idle unloader gained the same second stage wan
and stable-audio already had — drop the model, then exit if a context is left
— plus an `_inflight` counter (mirroring wan/stable-audio's) so neither
`/unload` nor the new idle exit can act while a synthesis is running or
queued on the model lock.

**The squat rule had to learn the difference between "blind" and "measured
empty".** `gpu_scheduler._verify_reclaim_or_restart`'s existing rule — a
decline while the render GPU reads short is a squat, because the allocator
view can't see a context (poindexter#999) — was right for a
`memory_reserved`-sourced decline, but wrong for one of these NVML-measured
declines: a sidecar that answers `nothing_to_reclaim` after counting its own
context via the driver has already answered the squat question, and a sidecar
that answers `busy_generation_in_flight` is not squatting at all. Restarting
either whenever the card was short (which a render makes true by
construction) bounced a working or an honestly-declining sidecar mid-job.
`GPUScheduler._trusted_decline` names the two response shapes that carry
their own proof — a busy status, or `nothing_to_reclaim` with
`vram_process_source: "nvml"` — and `_verify_reclaim_or_restart` returns
before the render-GPU check for either, regardless of how short the card
reads. Every other decline (an unmeasured `nothing_to_reclaim`, `degraded`,
`already_unloaded`) is unchanged: still weighed against
`vram_reclaim_restart_below_free_gb` as before.

**The clients retry the connection across the sidecar's own restart.** An
exit is followed by Docker's `restart: unless-stopped`; measured across one
(SIGTERM, then a real exit), a caller sees "Connection refused", a DNS
failure while the container is down, "Connection refused" again, then a clean
200 — about 2 s end to end. `net_transient.sidecar_connect_retries` (new)
reads `gpu_sidecar_connect_retries` (default 5) and builds the same
connect-retrying `httpx.AsyncHTTPTransport` `net_transient` already used for
resolver blips (stack#3161), with its 0/0.5/1/2/4 s backoff comfortably
covering the window. Only the **connection** is retried — a request already
in flight is never sent twice — so this is safe for the wan/stable-audio
generate calls and the RIFE upload alike. Wired into all four call sites:
`shot_list_renderer._rife_interpolate`, `tts_service.render_openai_tts` (used
by the chatterbox provider, and threaded through `podcast_service`'s
chatterbox config), `stable_audio_open._generate_to_path`, and
`wan2_1._generate_to_path`.

| Key                                             | Default | Meaning                                                                                              |
| ----------------------------------------------- | ------- | ---------------------------------------------------------------------------------------------------- |
| `RIFE_HARD_UNLOAD_MIN_PROCESS_MB` (env)         | `128`   | Below this driver-counted MiB for the RIFE process, an exit would reclaim nothing.                   |
| `CHATTERBOX_HARD_UNLOAD_MIN_PROCESS_MB` (env)   | `128`   | Same, chatterbox.                                                                                    |
| `STABLE_AUDIO_HARD_UNLOAD_MIN_PROCESS_MB` (env) | `128`   | Same, stable-audio.                                                                                  |
| `WAN_HARD_UNLOAD_MIN_PROCESS_MB` (env)          | `128`   | Same, wan.                                                                                           |
| `gpu_sidecar_connect_retries`                   | `5`     | Connect-phase retries for a request to any of the four sidecars, to ride out its own restart window. |

The process floors are env, not `app_settings`, for the same reason their
`*_HARD_UNLOAD_MIN_RESERVED_MB` siblings are: each sidecar must be able to
reclaim VRAM without a reachable DB.

### Settings (`settings_defaults.py`)

| Key                                          | Default | Meaning                                                                                                                  |
| -------------------------------------------- | ------- | ------------------------------------------------------------------------------------------------------------------------ |
| `media_render_reclaim_enabled`               | `true`  | Master switch for the reclaim-then-reprobe attempt.                                                                      |
| `media_render_reclaim_settle_seconds`        | `8`     | Delay between the reclaim and the re-probe, so Prometheus has re-scraped.                                                |
| `media_render_reclaim_cooldown_minutes`      | `30`    | Pause after a reclaim that left the gate unhealthy. `0` restores the old every-cycle behaviour.                          |
| `image_gen_hard_unload_min_reserved_mb`      | `512`   | Reserved-VRAM floor below which image-gen refuses a hard unload (nothing worth the exit).                                |
| `video_hero_unload_image_gen`                | `true`  | Hard-unload image-gen immediately before each wan hero load (#907). Off = skip the cold reload on a card that fits both. |
| `video_hero_unload_settle_seconds`           | `3`     | Pause after that unload so the CUDA context returns to the host before wan asks for it.                                  |
| `video_reclaim_reclear_max`                  | `2`     | Newcomer evictions per headroom wait (hero and presenter). `0` = the single up-front clear.                              |
| `video_hero_full_plate_min_free_gb_comfyui`  | `22.0`  | Hero gate reading (GiB) ComfyUI needs for the 832x480 plate. Measured 2026-09-25, see above.                             |
| `video_hero_floor_plate_min_free_gb_comfyui` | `20.5`  | Same for the 704x400 floor plate; below it the hero ships as its still.                                                  |
| `video_hero_full_plate_min_free_gb_wan21`    | `27.0`  | wan-server's 832x480 bar (measured peak 25.2 GB, no offload).                                                            |
| `video_hero_floor_plate_min_free_gb_wan21`   | `22.0`  | wan-server's 704x400 floor.                                                                                              |

### The un-claim is bounded (poindexter#995, 2026-08-07)

When a `media_pipeline` run raises **and** the post-failure probe is unhealthy, `dispatch_media_pipeline` un-claims the piece (`media_pipeline_dispatched_at` back to `NULL`) instead of leaving it for the watchdog. That is deliberate: an outage fast-fail must never consume one of the task's bounded `media_pipeline_redispatch_count` attempts — six posts wedged permanently at that cap before the health gate existed.

The gap that made it a **loop**: the post-failure probe cannot distinguish _"infra died independently"_ from _"this render's own VRAM footprint is why the probe fails."_ wan holds 23–27 GB mid-render, so any failure leaves the card under `media_render_min_free_vram_gb` and reads as an outage. A piece that fails **because of itself** was therefore re-claimed for free, forever, on a 5-minute cron. Task `8faf3617` (published 2026-07-17, no `video_url`) rode that loop for weeks — three full ~15-minute GPU renders a day, **40 of 147 findings in one 24h window (27%)**, with `media_pipeline_redispatch_count` still reading `0` because no capped path ever ran.

So the un-claim now carries its own budget, `media_pipeline_unclaim_max`, tracked on `pipeline_tasks.media_pipeline_unclaim_count`:

- The un-claim UPDATE is guarded (`AND media_pipeline_unclaim_count < $2`) and bumps the counter atomically. A 0-row result means the budget is spent.
- **Spent → the marker stays set.** The piece stops re-rendering and a `media_unclaim_budget_exhausted` finding fires, because "stopped looping" must not be indistinguishable from "silently wedged".
- The counter **resets on any successful dispatch**, and on either `media_reconciliation` re-arm path (`_CLEAR_MARKER_SQL` / `_CAP_RESET_SQL`) — those are deliberately-authorised fresh attempts and should start with a full budget. So the ceiling caps _consecutive self-inflicted_ retries; it is not a lifetime quota, and a task that fails once a month never accumulates its way to it.

It is a **separate** budget from `media_pipeline_redispatch_max` on purpose. Sharing one would re-create the 2026-07-03 wedge, where a genuine multi-hour outage burns every in-flight piece's cap in minutes.

The full escalation ladder is now finite at every rung: **N free outage retries → the bounded watchdog re-dispatches → the 24h cap-reset self-heal.**

| Key                          | Default | Meaning                                                                                                             |
| ---------------------------- | ------- | ------------------------------------------------------------------------------------------------------------------- |
| `media_pipeline_unclaim_max` | `3`     | Free outage retries per task before the dispatch marker is left set. `0` disables the un-claim (watchdog owns all). |

## Idle-only WSL/Docker reset (PR 2, host-side — build shipped, registration deferred)

The ~8.6 GB `vmwp`/`vmmemWSL` retention only returns to the host on `wsl --shutdown` + a Docker Desktop restart — a container restart doesn't touch it, and `wsl --shutdown` alone breaks GPU passthrough until Docker restarts too. The containerized worker runs _inside_ WSL and cannot reset it; this has to be a Windows host task.

`scripts/idle-wsl-gpu-reset.ps1` acts only when **all** hold: the user has been idle ≥ `idle_wsl_reset_min_idle_minutes` minutes (`GetLastInputInfo`), no `pipeline_tasks` are `in_progress`/`claimed` and no media dispatch is in flight, render-GPU free VRAM is below `idle_wsl_reset_trigger_free_vram_gb` AND GPU utilization is low (not gaming), and the last reset was ≥ `idle_wsl_reset_cooldown_hours` ago. `-DryRun` evaluates every condition and prints the decision without resetting anything.

`scripts/register-idle-wsl-reset.ps1` registers the Windows Scheduled Task — **shipped but not yet run against this machine.** Per `feedback_rebuild_authority` / the explicit-permission tier for persistent host configuration, actually registering the task (even disabled) and running the first live reset are held for a session with Matt at the keyboard: `-DryRun` gets validated against live state first, then the task registers **disabled**, then one **supervised** live reset confirms the stack bounces cleanly and self-heals before it's ever enabled to run unattended. Runbook: [`docs/operations/idle-wsl-gpu-reset.md`](../operations/idle-wsl-gpu-reset.md).

## What this does and doesn't do

- **Does:** guarantee a video render never oversubscribes the display GPU → **no more desktop freezes.** Actively reclaims the ~7 GB image-gen slice before giving up on a cycle. Bounds the outage un-claim so a piece that fails on its own footprint stops re-rendering instead of looping on the 5-minute cron. Recycles the ComfyUI sidecar's **host-RAM** footprint too (PID-1 RSS+swap watermark, queue-idle verified twice) via the brain-side `comfyui_ram_watch` probe — the #999 class's second axis.
- **Doesn't (yet):** touch the ~8.6 GB WSL2 retention — that needs the idle-only host reset, which is built but not yet enabled on this machine (supervised activation pending).
