# Poindexter architecture

**Last Updated:** 2026-12-26
**Status:** Public alpha. It runs daily on its author's own machine.

Poindexter researches, writes, checks and publishes blog content on your own
computer, and waits for your approval before anything goes live. This page
explains the parts and how they fit together. To install it, use the
[quickstart](../quickstart.mdx).

## What it is, and isn't

It is for a solo creator or small business that wants help from AI without
publishing careless AI writing. It makes blog posts first. The same system can
also make podcasts, videos, images and social posts.

- **Not a hosted service.** It runs on your machine.
- **One person, one site.** An install can cover several niches, each with its own
  goals, sources and writing instructions, but they all publish to one site.
- **Not a CMS or a website builder.** It writes files to storage. Any website that can
  read JSON can show them.

## The parts

```mermaid
flowchart TB
  you[You: CLI, console, MCP, phone alerts]
  subgraph machine[Your machine]
    worker[Worker<br/>API and scheduled jobs]
    prefect[Prefect<br/>runs the pipelines]
    brain[Brain<br/>watches and restarts]
    pg[(PostgreSQL<br/>content, settings, queue, memory)]
    ollama[Ollama<br/>local models]
    media[GPU services<br/>images, video, speech]
  end
  store[(Storage<br/>S3-compatible or local folder)]
  site[Your website]
  you --> worker
  worker <--> pg
  prefect <--> pg
  brain <--> pg
  brain -.->|checks| worker
  prefect --> ollama
  prefect --> media
  prefect --> store
  worker --> store
  store --> site
```

| Part           | What it does                                                                                      | Where                                    |
| -------------- | ------------------------------------------------------------------------------------------------- | ---------------------------------------- |
| **Worker**     | The HTTP API, the operator console, and scheduled jobs such as topic discovery and publishing     | `src/cofounder_agent/main.py`, port 8002 |
| **Prefect**    | Picks up waiting tasks and runs their pipelines, each in its own process                          | `poindexter/services/flows/`, port 4200  |
| **Brain**      | A separate small program that checks the other parts, restarts what it safely can, and alerts you | `poindexter/brain/`                      |
| **PostgreSQL** | Holds everything: content, settings, the task queue, history, and searchable memory (pgvector)    | port 5433                                |
| **Models**     | Ollama by default. Every model call goes through one place, which also records its cost           | `poindexter/services/llm_providers/`     |
| **Media**      | Images, video, music and speech, each in its own optional container                               | `scripts/`, `docker-compose.*.yml`       |
| **Monitoring** | Grafana and Prometheus. The full operator stack adds logs, traces and error tracking              | `infrastructure/`                        |
| **Website**    | Not part of the engine. Glad Labs runs its own Next.js site from the same export                  | your choice                              |

## The path of an article

1. A topic arrives from discovery, or you add one.
2. The [content pipeline](./multi-agent-pipeline.md) researches, writes,
   illustrates and checks it.
3. The article waits for you at `awaiting_approval`.
4. You approve it. It publishes now or at a time you choose.
5. The post is exported as JSON, along with the RSS and JSON feeds, and the website is told to
   refresh. See [Static export](./static-export-pipeline.md).
6. Podcast and video versions are made afterwards and wait for their own approval.

## Principles

1. **Local first.** A fresh install uses only local models and costs nothing per article. You can point any step at a
   cloud model, which needs an explicit switch and is held to a spending limit.
2. **The database connects the parts.** They read and write shared tables rather
   than calling each other's code, so one can fail or restart without the rest.
3. **Settings live in the database.** Almost everything you can tune is a row in
   `app_settings`. Most changes apply within a minute, with no restart.
4. **Nothing invented.** Instructions, model review and fixed rules each look for
   made-up facts. See [Anti-hallucination](./anti-hallucination.md).
5. **You approve.** Automatic publishing exists but is off until you turn it on.
6. **It looks after itself.** The brain restarts what it can and tells you about
   the rest. See [Self-healing](../operations/self-healing.md).

## How the code is organised

Everything ships in one Python package, `poindexter`
(`src/cofounder_agent/poindexter/`):

- **The kernel** (`services/`, `plugins/`): the pipeline engine, settings, model
  calls and the job scheduler. It knows nothing about blogging.
- **Modules** (`modules/`): business functions built on the kernel. `content` is
  the one that ships. See [Modules](./module-v1.md).
- **Plugins**: swappable pieces such as a model provider, an image generator or a
  topic source. See [Plugins](./plugin-architecture.md).
- **Ways in** (`routes/`, `cli/`, and `mcp-server/` at the top of the repo): thin layers
  that call the same services. None holds business logic.

To read the code itself, start with the [code tour](https://github.com/Glad-Labs/poindexter/blob/main/CODE_TOUR.md).

## Security

- **API access** uses OAuth 2.1 tokens from `POST /token`. Each client has its own
  credentials, and you can revoke one without touching the others.
- **Secrets** are encrypted in the database. The few needed to start the system are in
  `~/.poindexter/bootstrap.toml`.
- See [SECURITY.md](../../SECURITY.md).

## Where to go next

- [Content pipeline](./multi-agent-pipeline.md): every step of an article
- [Model selection](./cost-tier-routing.md): which setting picks which model
- [Database](./database-schema.md): the tables
- [API reference](../api/index.mdx) and [CLI reference](../operations/cli-reference.md)
- [Milestones](https://github.com/Glad-Labs/poindexter/milestones): what is planned
