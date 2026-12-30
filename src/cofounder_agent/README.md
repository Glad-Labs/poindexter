# Poindexter backend

The FastAPI worker, the content pipeline and everything behind them. The code
lives in the [`poindexter`](poindexter/README.md) package, which is also what
`pip install poindexter` ships. The files beside it (`main.py`, `middleware/`,
`tests/`, `console/`) belong to the worker checkout.

- **Runtime:** Python 3.13, FastAPI, asyncpg (raw SQL, no ORM)
- **Port:** 8002
- **Database:** PostgreSQL with pgvector

## Run it

From the repo root, with Docker:

```bash
poindexter setup --auto
bash scripts/start-stack.sh up -d
```

The [local development guide](../../docs/operations/local-development-setup.md)
covers the full setup, including models.

For Python development against a running Postgres:

```bash
cd src/cofounder_agent
poetry install --extras "pipeline qa rag"
poetry run uvicorn main:app --reload --port 8002
```

The cross-encoder reranker (`sentence-transformers` and `torch`) is a separate
`rerank` extra. Without it, search results keep their original order.

The backend reads one file, `~/.poindexter/bootstrap.toml`, written by
`poindexter setup`. Everything else is a row in the `app_settings` table; see
the [settings reference](../../docs/reference/app-settings.md). The seeded
defaults use local models through Ollama, so no cloud API key is needed.

## Layout

```text
src/cofounder_agent/
├── main.py              # FastAPI app entry point
├── middleware/          # auth, input validation, request ids, metrics
├── console/             # operator console, served at /console/
├── tests/               # unit, integration, integration_db
└── poindexter/          # the package
    ├── services/        # the service layer: every adapter calls this
    │   ├── flows/       # the Prefect flow that claims and runs tasks
    │   ├── llm_providers/
    │   ├── jobs/        # scheduled jobs
    │   └── migrations/
    ├── modules/         # business modules; content/ holds the pipeline steps
    ├── plugins/         # plugin protocols and registry
    ├── skills/          # prompts, as SKILL.md packs
    ├── routes/          # HTTP API
    ├── cli/             # the `poindexter` command
    └── brain/           # watchdog daemon, runs on its own
```

## How it fits together

**Tasks.** Prefect runs `content_generation_flow`
(`services/flows/content_generation.py`), which claims a pending
`pipeline_tasks` row and hands it to `TemplateRunner`.

**The pipeline is data.** `TemplateRunner` compiles a graph stored in the
`pipeline_templates` table. `services/canonical_blog_spec.py` is the source for
the blog graph and the place to read its current steps: write, illustrate, check,
add SEO data, prepare media, finalize. The steps themselves are atoms in
`modules/content/atoms/` and stages in `modules/content/stages/`.

**Models.** Model calls go through `dispatch_complete`
(`services/llm_providers/dispatcher.py`), which routes them with LiteLLM and logs
the cost. Each step names its model in its own `*_model` setting. See
[cost-tier routing](../../docs/architecture/cost-tier-routing.md).

**Prompts.** `services/prompt_manager.py` loads them from the packs in
`poindexter/skills/`. Change a prompt by editing its `SKILL.md`; Langfuse holds
a read-only copy.

**Approval.** A finished draft waits for a person unless a niche has opted in to
auto-publishing. See
[anti-hallucination](../../docs/architecture/anti-hallucination.md) for the
checks a draft goes through first.

## API

Outside production mode, `/api/docs` lists every endpoint. Most need a token:
register a client with `poindexter auth register-client`, then exchange its credentials at
`POST /token`. `/api/health` is open.

## Tests

```bash
poetry run pytest tests/unit/ -q
poetry run pytest tests/unit/routes/test_task_routes.py -q
poetry run pytest tests/integration_db/ -q   # creates and drops its own database
```

[Migrations](../../docs/operations/migrations.md) ·
[Extending Poindexter](../../docs/operations/extending-poindexter.md) ·
[Troubleshooting](../../docs/operations/troubleshooting.md)
