# Fitting local models in GPU memory

How Poindexter decides whether a local model fits on your graphics card, what it does when it doesn't, and which settings change the answer. The last section is for Windows, where running out of video memory can freeze the desktop.

## What uses the memory

A loaded model needs three things on the card:

| Part              | How big                                                                                                  |
| ----------------- | -------------------------------------------------------------------------------------------------------- |
| The weights       | About the size `ollama list` shows. Fixed.                                                               |
| The context cache | Grows with the context size (`num_ctx`) on most models. Models with a sliding window stop growing early. |
| Working space     | Poindexter allows 1.5 GB.                                                                                |

`ollama ps` shows what is loaded now. `100% GPU` in the PROCESSOR column means it fits. A split such as `48%/52% CPU/GPU` means it doesn't: Ollama runs the rest on the CPU, which works but is many times slower.

## What Poindexter does before each call

Before a call to a local model, the dispatcher estimates its size at the requested context and compares it with what the card can give:

```
available = card total - gpu_desktop_reserve_gb
```

- **It fits:** the call goes ahead unchanged.
- **It would fit with a smaller context:** the context is reduced to the largest that fits, and a `num_ctx_clamped` finding says so.
- **It doesn't fit even at `vram_budget_min_num_ctx`:** the call goes ahead with the context it asked for, partly on the CPU, and a `model_exceeds_vram` finding names the model. Choose a smaller model for the settings that name it: `poindexter settings list --search _model`.

Both findings are on the Findings dashboard (`/d/findings`).

The context itself comes from `<phase>_num_ctx`, then `ollama_num_ctx`, then 8192. So a step that needs a long context can have one without raising it everywhere. Models pinned to a second Ollama server skip this check and always run at `pinned_llm_endpoint_num_ctx`, because a second size would reload the model ([model-endpoint-routing.md](model-endpoint-routing.md)). Calls to cloud models are not affected.

## Settings

| Setting                           | Default | What it does                                                                                  |
| --------------------------------- | ------- | --------------------------------------------------------------------------------------------- |
| `vram_budget_guard_enabled`       | `true`  | Turns the check on or off                                                                     |
| `gpu_vram_total_gb`               | `auto`  | The card's memory in GB. `auto` reads it from Prometheus; a number overrides that             |
| `gpu_vram_autodetect_fallback_gb` | `32`    | Used when `auto` can't read it. A `vram_autodetect_failed` finding says when that happens     |
| `gpu_desktop_reserve_gb`          | `3`     | Kept free for the desktop and other programs                                                  |
| `ollama_kv_cache_type`            | `f16`   | The cache type your Ollama server was started with. This only informs the estimate; see below |
| `vram_budget_min_num_ctx`         | `2048`  | The check never reduces a context below this                                                  |

**On the consumer stack, set `gpu_vram_total_gb` yourself.** That stack has no GPU exporter, so `auto` can't read your card and assumes 32 GB:

```bash
poindexter settings set gpu_vram_total_gb 16
```

## Halve the context cache

Ollama can store the cache in 8 bits instead of 16, which halves it with very little loss. It is a setting of the Ollama server, for all its models at once, and it needs flash attention. If Ollama runs as a systemd service:

```bash
sudo systemctl edit ollama
```

Use your unit's name; on the operator stack the two are `ollama-primary` and `ollama-vision`. Add:

```ini
[Service]
Environment=OLLAMA_FLASH_ATTENTION=1
Environment=OLLAMA_KV_CACHE_TYPE=q8_0
```

Then restart that service while no task is running, and tell Poindexter, so its estimate matches:

```bash
poindexter settings set ollama_kv_cache_type q8_0
```

The two must agree. If the setting says `q8_0` and the server runs `f16`, the estimate counts half the cache and lets through models that don't fit. Changing the setting alone does nothing to Ollama.

If a model gets worse with it, remove the two lines, restart, and set `ollama_kv_cache_type` back to `f16`.

## Two or more cards

With `auto`, the check uses the memory of the cards that serve the model:

- **Each Ollama server pinned to its own card** (`gpu_lock_per_device_enabled=true`, with `gpu_lock_scopes` saying which): the memory of that card. A 32 GB card next to a 24 GB one is budgeted at 32, not 56.
- **One Ollama server that can use every card:** the sum of all cards. Ollama splits a model that is too big for one card across them.

A split model works, but data crosses the PCIe bus for every token, so a card on a narrow slot or an older card slows the whole model down. Measure before relying on it.

## Watch it in Grafana

The **VRAM headroom (dedicated)** panel on the Hardware & Power dashboard (`/d/hardware-power`) plots, for each card, its total minus 3 GB minus what is in use. Near 0 means the card is full. The 3 GB is written into the panel, so it doesn't follow `gpu_desktop_reserve_gb` if you change that.

If it stays near 0 in normal runs: use a smaller model, lower the `<phase>_num_ctx` of the step that is running, or halve the cache as above.

## Windows: stop a full card from freezing the desktop

On Windows, the NVIDIA driver doesn't refuse when video memory runs out. It moves some of it to system memory without saying so. That traffic fills the link to the card, and the desktop, which is drawn by the same card, stutters or stops responding to keyboard and mouse. The fix is to make the driver refuse instead.

1. Open **NVIDIA Control Panel**, then **Manage 3D Settings**.
2. Find **CUDA - Sysmem Fallback Policy** (driver 535 or newer).
3. Set it to **Prefer No Sysmem Fallback**, for everything or only for Ollama.

**Check whether it is happening.** `nvidia-smi` doesn't show the borrowed system memory. This does:

```powershell
Get-Counter '\GPU Adapter Memory(*)\Shared Usage' -Continuous -SampleInterval 2
```

Under 1 GB when idle is normal. Several GB, climbing while the card fills up, is the problem. After the change it should stay flat through a whole content run.

**Set the cache type on Windows** with `setx`, then quit Ollama from the system tray and start it again. `setx` only affects programs started afterwards:

```powershell
setx OLLAMA_FLASH_ATTENTION 1
setx OLLAMA_KV_CACHE_TYPE q8_0
```
