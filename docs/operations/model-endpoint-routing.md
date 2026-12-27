# Routing a model to another endpoint

By default every model call goes to one Ollama. You can send a specific model somewhere else, without changing code. With one graphics card and one Ollama you can skip this page.

It helps when:

- **You have a second graphics card.** Give one model its own Ollama there, and loading another model can no longer push it out of memory.
- **Another machine has spare video memory**, such as an old gaming PC on your network.
- **A small model should run on the CPU** and stay off the graphics card.

## Set it up

Add the model to `model_api_base_overrides` in the `plugin.llm_provider.litellm` setting:

```json
{
  "enabled": true,
  "config": {
    "api_base": "http://host.docker.internal:11434",
    "timeout_seconds": 300,
    "drop_params": true,
    "model_api_base_overrides": {
      "ollama/qwen3-vl:30b-a3b-instruct": "http://host.docker.internal:11435"
    }
  }
}
```

This setting holds everything in one value, so start from your current one and change only the last part:

```bash
poindexter settings get plugin.llm_provider.litellm
```

- **Write the model with `ollama/` in front.** The name must match exactly. `ollama_chat/` is a different name and would not match.
- A model that isn't in the list uses `api_base`.
- If the list isn't valid JSON it is ignored, with a warning in the log, and everything goes to `api_base`.
- A cloud address is refused unless `plugin.llm_provider.litellm.allow_paid_base_url` is `true`.

## What changes for a routed model

**It always runs at one context size**, `pinned_llm_endpoint_num_ctx` (16384). Ollama reloads a model whenever a request asks for another size, which takes 10 to 40 seconds for a large one. So this value replaces the per-step `*_num_ctx` settings. `0` turns that off.

**It doesn't wait for the graphics card.** Other local models take turns with image and video rendering. A routed model is assumed to be on its own card. If both servers share one card, set `gpu_pinned_endpoint_skips_lock` to `false`.

**It is kept loaded.** A job checks every 5 minutes and loads it again if needed.

**Loading it can still clear the render card.** Before a model of 8 GB or more loads, idle image and video services are cleared off the render card to make room. To skip that for a model on another card, tell Poindexter which card it is on:

| Setting                       | Example                                                |
| ----------------------------- | ------------------------------------------------------ |
| `ollama_vision_base_url`      | `http://host.docker.internal:11435`                    |
| `gpu_lock_per_device_enabled` | `true`                                                 |
| `gpu_lock_scopes`             | `{"render": [0], "qa_judge": [1], "llm_primary": [0]}` |

All three are needed. If one is missing, the render card is cleared, which is slower but safe.

## A second Ollama on its own card

One Ollama uses every card it can see. To keep a model on one card, run a second Ollama that sees only that card.

### Linux

The repository has a script and a systemd unit for the second card (number 1 in `nvidia-smi -L`), on port 11435:

```bash
sudo install -m 644 infrastructure/systemd/ollama-vision.service /etc/systemd/system/
```

Set `User=` and the path in `ExecStart=` to yours, with `sudo systemctl edit --full ollama-vision`. If your models are not in `/data/ollama/models`, add `Environment=OLLAMA_MODELS=<your folder>` under `[Service]`. The user has to be able to read that folder. Then start it:

```bash
sudo systemctl enable --now ollama-vision
```

It listens on all network interfaces, because containers can't reach a server that listens only on `127.0.0.1`. Block port 11435 in your firewall if you don't trust the network.

If you write your own, these are the settings that matter:

| Setting                       | Why                                                                                                |
| ----------------------------- | -------------------------------------------------------------------------------------------------- |
| `CUDA_VISIBLE_DEVICES=GPU-…`  | The card's ID from `nvidia-smi -L`. A plain number can point to another card after a driver update |
| `OLLAMA_VULKAN=false`         | Otherwise Ollama still finds the other card through Vulkan and may use it                          |
| `OLLAMA_KEEP_ALIVE=-1`        | Never unload the model                                                                             |
| `OLLAMA_MAX_LOADED_MODELS=1`  | One model only                                                                                     |
| `OLLAMA_CONTEXT_LENGTH=16384` | For programs that don't ask for a size. Keep it equal to `pinned_llm_endpoint_num_ctx`             |
| `LLAMA_ARG_CACHE_RAM=3072`    | Limits the system memory used to remember earlier prompts                                          |

### Windows

`scripts/ollama-vision-gpu1.ps1` does the same, and `scripts/background-services.ps1` starts it at logon and checks every 5 minutes that it is still running. Listening on `127.0.0.1` is enough there, because Docker Desktop forwards to it. A scheduled task doesn't see changes to your own environment variables right away, so the script reads `OLLAMA_MODELS` and similar ones itself.

## Check that it works

1. Can the worker reach it?

   ```bash
   docker exec poindexter-worker curl -s http://host.docker.internal:11435/api/version
   ```

2. Is the model loaded, at the right size? `context_length` should equal `pinned_llm_endpoint_num_ctx`.

   ```bash
   curl -s http://localhost:11435/api/ps
   ```

3. After a pipeline run, the main Ollama should not have loaded it:

   ```bash
   curl -s http://localhost:11434/api/ps
   ```

## When something is wrong

**It answers slowly although it generates fast.** It is probably reloading. Count how often it loaded, and at which sizes:

```bash
journalctl -u ollama-vision --since today | grep -o 'starting llama-server.* -c [0-9]*' | grep -o ' -c [0-9]*$' | sort | uniq -c
```

One size, with a few loads a day, is normal. Two sizes mean another program asks for its own size. You also get a `pinned_endpoint_context_mismatch` notice. The requests logged right after each load show who sent them: `::1` is a program on this machine, a `172.` address is a container.

**It is on the wrong card.** Look for `inference compute` in the log (`journalctl -u ollama-vision`). That names the card Ollama really uses.

**The connection is refused at once.** The second Ollama isn't running. The image check is then skipped, not failed, so posts keep going without it.

## Several images in one request

Ollama 0.32.1 loses every second image when several are sent in one message, without an error. Poindexter avoids this by sending each image in its own message, so you don't have to do anything. Don't rename a model to `ollama_chat/` to get this: it would no longer match the list above and would load on the main card. Each 1280×1024 image uses about 1,300 tokens of the context, and a request that doesn't fit is refused. See [preview links](../architecture/preview-links.md#why-the-judge-sees-every-tile).
