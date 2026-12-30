# Extending Poindexter

**Last Updated:** 2026-12-26

How to add a capability without forking the project. Each section names the
interface to implement, where to register it, and a real example to copy.

File paths are relative to `src/cofounder_agent/poindexter/` unless they start
with another folder. For the design behind this, read
[plugin-architecture.md](../architecture/plugin-architecture.md).

---

## Quick picker

| I want to...                                        | Add a...                                                   | Interface                                                    | Copy this example                                          |
| --------------------------------------------------- | ---------------------------------------------------------- | ------------------------------------------------------------ | ---------------------------------------------------------- |
| Run a new step in a pipeline                        | [Atom](#1-add-a-pipeline-step-atom)                        | `plugins/atom.py::AtomMeta` + `run(state)`                   | `modules/content/atoms/content_check_title_originality.py` |
| Check drafts against a new quality rule             | [QA rail](#2-add-a-quality-check-qa-rail)                  | an atom that returns `qa_rail_reviews`                       | `modules/content/atoms/qa_ragas.py`                        |
| Send finished video to a new platform               | [Publishing handler](#3-add-a-publishing-platform)         | `@register_handler("publishing", …)`                         | `services/integrations/handlers/publishing_youtube.py`     |
| Use a different LLM backend                         | [Setting, or LLM provider](#4-use-a-different-llm-backend) | `plugins/llm_provider.py::LLMProvider`                       | `services/llm_providers/openai_compat.py`                  |
| Generate images, audio, video or speech another way | Media provider                                             | `plugins/{image,audio_gen,video,tts,caption}_provider.py`    | `services/image_providers/pexels.py`                       |
| Pull in topic ideas from a new source               | [Topic source](#5-add-a-topic-source)                      | `plugins/topic_source.py::TopicSource`                       | `services/topic_sources/hackernews.py`                     |
| Make more text searchable by the writer             | Memory tap                                                 | `plugins/tap.py::Tap`                                        | `services/taps/`                                           |
| Run something on a schedule                         | [Job](#6-add-a-scheduled-job)                              | `plugins/job.py::Job`                                        | `services/jobs/reload_site_config.py`                      |
| Watch the system's health                           | [Alert or brain probe](#7-add-a-health-check)              | a Prometheus rule, or a function in `brain/health_probes.py` | `probe_db_ping`                                            |
| Pause for a person's decision                       | [Approval gate](#8-add-an-approval-gate)                   | the `atoms.approval_gate` atom                               | `draft_gate` in `services/canonical_blog_spec.py`          |
| Add a whole business function (finance, HR, …)      | [Module](#9-add-a-module-a-whole-business-function)        | `plugins/module.py::Module`                                  | `modules/content/`                                         |

Everything above the last row is one piece that the core uses directly. A
**module** bundles several pieces with their own tables, routes and jobs. For one
new step or one new source you don't need a module.

**Registering.** Core plugins are listed in `_SAMPLES` in `plugins/registry.py`
as `(group, module path, class name)`. A separate pip package registers through
an entry point instead (`poindexter.jobs`, `poindexter.topic_sources` and so on).
Only eight kinds load that way; [Plugin architecture](../architecture/plugin-architecture.md#which-kinds-you-can-add)
lists them. Atoms and modules are found
by scanning their folders, so they need neither.

---

## 1. Add a pipeline step (atom)

A pipeline is a graph stored in the `pipeline_templates` table. Each node runs one
**atom**: a file that exports `ATOM_META` and an async `run(state)`. It reads what
it needs from `state` and returns only the keys it changed.

Create `modules/content/atoms/content_count_words.py`:

```python
"""content.count_words — record how long the draft is."""

from __future__ import annotations

from typing import Any

from poindexter.plugins.atom import AtomMeta, FieldSpec

ATOM_META = AtomMeta(
    name="content.count_words",
    type="atom",
    version="1.0.0",
    description="Count the words in the draft.",
    inputs=(FieldSpec(name="content", type="str", description="the draft"),),
    outputs=(FieldSpec(name="word_count", type="int", description="words in the draft"),),
    requires=("content",),
    produces=("word_count",),
    cost_class="free",
    idempotent=True,
)


async def run(state: dict[str, Any]) -> dict[str, Any]:
    content = (state.get("content") or "").strip()
    return {"word_count": len(content.split())}


__all__ = ["ATOM_META", "run"]
```

Four rules:

- **Declare every key you return.** Add it to `PipelineState` in
  `services/template_runner.py`. LangGraph drops a key that isn't declared there,
  without an error.
- **Don't import another atom or a stage.** The graph has to show everything that
  runs. Shared code goes in a file whose name starts with `_`, or in `services/`.
  `scripts/ci/atom_independence_lint.py` enforces this.
- **Raise when the step fails**, unless the pipeline should carry on without it.
- **Read settings from `state["site_config"]`**, never from the environment.

### Put it in the graph

Add a node and its edges to the graph's spec. For blog posts that is
`CANONICAL_BLOG_GRAPH_DEF` in `services/canonical_blog_spec.py`:

```python
{"id": "count_words", "atom": "content.count_words"},
# ...and in "edges", replace the edge you are splitting:
{"from": "normalize_draft", "to": "count_words"},
{"from": "count_words", "to": "draft_gate"},
```

The live graph is the database row, not this file, so also write a migration that
reseeds it. [migrations.md](migrations.md#reseed-a-graph_def) has the pattern. CI
fails if the spec changes and no migration does. The compiler rejects a graph in
which nothing upstream produces something a node `requires`.

### Stages (older steps)

Some steps are **stages**: classes in `modules/content/stages/`, listed in
`_SAMPLES` and used in a graph as `stage.<name>`. Write new steps as atoms. If you
are changing a stage:

- `plugin.stage.<name>` in `app_settings` can set `enabled`, `timeout_seconds` and
  `halts_on_failure`.
- `halts_on_failure = False` means "keep the run going", not "stay quiet". The
  failure still raises a `stage_failure_swallowed` finding and shows as an error in
  `atom_runs`.
- A stage that retries internally should define
  `resolve_timeout_seconds(site_config) -> int`. The runner uses it as a minimum.
  Without it, a node timeout shorter than the stage's own retries kills work that
  was about to finish. A post once shipped without its hero image that way.
- When a stage is cancelled, anything it would have logged at the end is lost.
  Detect "this step produced nothing" outside the stage.

---

## 2. Add a quality check (QA rail)

A rail is an atom that returns a review in the `qa_rail_reviews` list.
`qa.aggregate` combines the reviews and decides.

```python
"""qa.no_shouting — flag drafts with words in capitals."""

from __future__ import annotations

import re
from typing import Any

from poindexter.modules.content.atoms._pool import resolve_pool
from poindexter.modules.content.atoms._qa_rail_common import resolve_gate_states, reviewer_to_dict
from poindexter.modules.content.multi_model_qa import MultiModelQA, ReviewerResult
from poindexter.plugins.atom import AtomMeta, FieldSpec

ATOM_META = AtomMeta(
    name="qa.no_shouting",
    type="atom",
    version="1.0.0",
    description="Flag long words written in capitals.",
    inputs=(FieldSpec(name="content", type="str", description="draft to review"),),
    outputs=(FieldSpec(name="qa_rail_reviews", type="list[dict]", description="the review"),),
    requires=("content",),
    produces=("qa_rail_reviews",),
    cost_class="free",
    parallelizable=True,
)


async def run(state: dict[str, Any]) -> dict[str, Any]:
    content = (state.get("content") or "").strip()
    site_config = state.get("site_config")
    if not content or site_config is None:
        return {}

    shouted = re.findall(r"\b[A-Z]{8,}\b", content)
    review = ReviewerResult(
        reviewer="no_shouting",
        approved=not shouted,
        score=max(0, 100 - 10 * len(shouted)),
        feedback=f"words in capitals: {', '.join(shouted[:5])}" if shouted else "none found",
        provider="programmatic",
    )

    qa = MultiModelQA(
        pool=resolve_pool(state, atom="qa.no_shouting"),
        settings_service=state.get("settings_service"),
        site_config=site_config,
        platform=state.get("platform"),
    )
    gate_states = await resolve_gate_states(qa)
    MultiModelQA._mark_advisory_if_configured(review, gate_states, "no_shouting")
    return {"qa_rail_reviews": [reviewer_to_dict(review)]}


__all__ = ["ATOM_META", "run"]
```

Then:

1. **Add a `qa_gates` row** named after the rail, in a migration. Start with
   `required_to_pass = false`, so it scores drafts without blocking them. Look at
   the QA Rails dashboard for a few weeks before you turn blocking on.
2. **Map the reviewer to its gate** in `_REVIEWER_TO_GATE`
   (`services/qa_gates_db_writer.py`). Without that the gate's run counter stays at
   zero and the rail looks dead.
3. **Add the node to the graph** between the other `qa.*` nodes and `qa.aggregate`.

`provider` decides how much the score counts:

| `provider`                                                         | Setting               | Seeded value                       |
| ------------------------------------------------------------------ | --------------------- | ---------------------------------- |
| `programmatic`                                                     | `qa_validator_weight` | 0.4                                |
| `anthropic`, `google`, `ollama`                                    | `qa_critic_weight`    | 0.6                                |
| `consistency_gate`, `url_verifier`, `vision_gate`, `web_factcheck` | `qa_gate_weight`      | 0 (it can veto, but adds no score) |

**A rail that blocks must always answer.** The aggregator treats a missing required
review as a rejection. When there is nothing to judge, return
`_qa_rail_common.not_applicable_review(...)` instead of nothing.

[anti-hallucination.md](../architecture/anti-hallucination.md) describes every rail
in use.

---

## 3. Add a publishing platform

**For text posts, you probably don't need code.** Social posts go out through
Postiz, which supports most networks. Connect the account there and copy its
integration id into settings: see [postiz.md](postiz.md).

**For video**, write a handler. It is chosen by a row in `publishing_adapters`:

```python
from typing import Any

from poindexter.services.integrations.registry import register_handler


@register_handler("publishing", "my_platform")
async def my_platform(
    payload: Any,
    *,
    site_config: Any,
    row: dict[str, Any],
    pool: Any = None,
) -> dict[str, Any]:
    token = await site_config.get_secret("my_platform_api_token")
    if not token:
        return {"success": False, "platform": "my_platform", "post_id": None,
                "url": None, "error": "my_platform_api_token is not set"}
    ...
```

`payload` holds `media_path` (the file on disk), `title`, `description`, `tags`,
`post_id`, `shorts`, and sometimes `thumbnail_path` and `scheduled_at`. Return
`success`, `post_id`, `url` and `error`.

1. Save it as `services/integrations/handlers/publishing_my_platform.py`.
2. Import it in `load_all()` in that folder's `__init__.py`. A handler that nothing
   imports is never registered, and a test fails if you forget.
3. Store the credential:

   ```bash
   poindexter settings set my_platform_api_token "xxx" --secret
   ```

4. Add the platform to `_VIDEO_PLATFORMS` in `services/jobs/media_distribute.py`,
   which is the job that sends approved videos.
5. Add a `publishing_adapters` row in a migration, with `handler_name =
'my_platform'` and `surface = 'media'`. Then check it with
   `poindexter publishers list`.

---

## 4. Use a different LLM backend

**Try settings first.** Every model call goes through LiteLLM, which already
supports most providers and any OpenAI-compatible server. Name the model with its
prefix and store the key:

```bash
poindexter settings set pipeline_writer_model "anthropic/claude-sonnet-5-6"
```

[litellm_provider.md](../architecture/services/litellm_provider.md) covers keys,
custom endpoints and per-model addresses.

Write a provider only when LiteLLM can't do what you need. Implement `complete`,
`stream` and `embed` from `plugins/llm_provider.py::LLMProvider`:

```python
from collections.abc import AsyncIterator
from typing import Any

from poindexter.plugins.llm_provider import Completion, Token


class MyProvider:
    name = "my_provider"
    supports_streaming = False
    supports_embeddings = False

    async def complete(
        self, messages: list[dict[str, str]], model: str, **kwargs: Any
    ) -> Completion:
        config = kwargs.get("_provider_config") or {}
        text = await call_my_server(config["base_url"], model, messages)
        return Completion(text=text, model=model)

    async def stream(
        self, messages: list[dict[str, str]], model: str, **kwargs: Any
    ) -> AsyncIterator[Token]:
        raise NotImplementedError("my_provider does not stream")

    async def embed(self, text: str, model: str, **kwargs: Any) -> list[float]:
        raise NotImplementedError("my_provider does not embed")
```

Register it under `llm_providers`. `plugin.llm_provider.my_provider` in
`app_settings` holds its config, which arrives as `_provider_config`. Send calls to
it by setting `plugin.llm_provider.primary.standard` (and the `free`, `budget` and
`premium` tiers if you use them) to `my_provider`.

---

## 5. Add a topic source

**For an RSS or Atom feed, you don't need code:**

```bash
poindexter taps create my-niche_rss_example --type rss --niche my-niche --config '{"feed_url": "https://example.com/feed"}' --schedule "every 6 hours"
```

For anything else, write a source that returns candidate topics:

```python
from typing import Any

import httpx

from poindexter.plugins.topic_source import DiscoveredTopic


class MySource:
    name = "my_source"

    async def extract(self, pool: Any, config: dict[str, Any]) -> list[DiscoveredTopic]:
        del pool  # this source needs only HTTP
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get(config["api_url"])
            response.raise_for_status()
        return [
            DiscoveredTopic(
                title=item["title"],
                category="technology",
                source=self.name,
                source_url=item["url"],
                description=item.get("summary", ""),
            )
            for item in response.json()
        ]
```

`description` is worth filling in: it follows the topic to the writer as research.

Register the class under `topic_sources`, restart the worker, then create a tap row
with `poindexter taps create … --type my_source --niche my-niche`. **The tap row is
what schedules it.** Registering a source without a row fetches nothing. Each niche
needs its own row.

To check it, run `poindexter taps run <name>`, then `poindexter taps show <name>`.

---

## 6. Add a scheduled job

```python
from typing import Any

from poindexter.plugins.job import JobResult


class CountDraftsJob:
    name = "count_drafts"
    description = "Record how many posts are waiting as drafts"
    schedule = "every 6 hours"  # or a cron line such as "0 7 * * *"
    idempotent = True

    async def run(self, pool: Any, config: dict[str, Any]) -> JobResult:
        async with pool.acquire() as conn:
            drafts = await conn.fetchval("SELECT count(*) FROM posts WHERE status = 'draft'")
        return JobResult(ok=True, detail=f"{drafts} drafts", metrics={"drafts": drafts})
```

- Put it in `services/jobs/` and add it to `_SAMPLES` under `jobs`.
- Return `JobResult(ok=False, detail=...)` for an ordinary failure instead of
  raising.
- `config["_site_config"]` gives you settings.
- Cron times are in the operator's time zone (`operator_timezone`).
- `metrics` are saved to `audit_log`, so a Grafana panel can chart them.
- **The class attribute sets the schedule only once.** The first start copies it to
  `plugin.job.<name>` in `app_settings`, and that row wins from then on. To change
  the schedule later, change the row.

---

## 7. Add a health check

Pick the first of these that can see the problem:

1. **A Prometheus alert**, when a metric already shows it. Add a rule to
   `DEFAULT_RULES` in `services/prometheus_rule_builder.py`, and read
   [alert-rule-authoring.md](alert-rule-authoring.md) first.
2. **A job that raises a finding**, when it takes a database query.
   `utils/findings.py::emit_finding` sends it on. Every new `kind` needs a
   `findings.<kind>.delivery` setting, and CI checks that. See
   [findings-routing.md](../architecture/findings-routing.md).
3. **A brain probe**, when it must still work while the worker is down.

A brain probe is an async function in `brain/health_probes.py`:

```python
async def probe_my_service(pool) -> dict:
    """Probe: my service answers."""
    try:
        await pool.fetchval("SELECT 1")
        return {"ok": True, "detail": "responsive"}
    except Exception as e:
        return {"ok": False, "detail": str(e)[:200]}
```

Add it to the `PROBES` dict in the same file. The brain has to keep running when the
rest is broken, so it may import only the standard library, `asyncpg` and other
brain files (`scripts/ci/brain_import_isolation_lint.py` checks). It runs from a
built image, so a change needs a rebuild. [self-healing.md](self-healing.md)
explains how a failing probe turns into a page or a repair.

`plugins/probe.py` and a module's `register_probes` hook also exist, but nothing
runs probes registered that way yet.

---

## 8. Add an approval gate

A gate pauses the pipeline until a person approves. Use the `atoms.approval_gate`
atom with a name of your own:

```python
{"id": "legal_gate", "atom": "atoms.approval_gate", "config": {"gate_name": "legal_gate"}},
```

Add its edges and a reseed migration, as in
[section 1](#put-it-in-the-graph). A new gate does nothing until you switch it on:

```bash
poindexter gates set legal_gate on
```

When a task reaches it, the run is saved, the task's status becomes
`awaiting_gate`, and you get a Telegram and a Discord message. Then:

```bash
poindexter gates pending
```

```bash
poindexter gates show <task_id>
```

```bash
poindexter gates approve <task_id>
```

```bash
poindexter gates reject <task_id> --reason "off-brand"
```

Approving continues from the gate. Earlier steps don't run again.

- A rejected task gets the status `rejected`. Set
  `approval_gate_<gate_name>_reject_status` to use a different one, such as
  `dismissed`.
- The MCP tools `approve`, `reject`, `list_pending`, `show_pending`, `gates_list`
  and `gates_set` do the same from a chat client.

---

## 9. Add a module (a whole business function)

A module is a folder that owns one business function: its tables, routes, jobs and
pipeline steps, described by a manifest. Use one when you are adding a function such
as customer support or HR. For a single step, source or check, use the sections
above. `modules/content/` is the example to copy.

### Step 1 — Create the folder

```
src/cofounder_agent/poindexter/modules/<name>/
├── __init__.py            # re-exports the module class
├── <name>_module.py       # the module class
├── migrations/            # optional: the module's own migrations
│   └── __init__.py
└── jobs/                  # optional: the module's scheduled jobs
    └── __init__.py
```

### Step 2 — Write the module class

```python
# modules/<name>/<name>_module.py
from pathlib import Path

from poindexter.plugins.module import ModuleManifest


_MANIFEST = ModuleManifest(
    name="<name>",                  # ^[a-z][a-z0-9_]*$
    version="0.1.0",
    visibility="public",            # or "private" for operator overlay
    description="One-line human description.",
    requires=(),
)


class <Name>Module:
    @property
    def migrations_dir(self) -> Path:
        return Path(__file__).parent / "migrations"

    def manifest(self) -> ModuleManifest:
        return _MANIFEST

    async def migrate(self, pool: object) -> None:
        from poindexter.services.module_runner import run_module_migrations
        await run_module_migrations(pool, _MANIFEST.name, self.migrations_dir)

    # Lifecycle hooks. Leave the ones you don't need as no-ops.
    def register_routes(self, app: object) -> None:
        del app

    def register_cli(self, parser: object) -> None:
        del parser

    def register_dashboards(self, grafana: object) -> None:
        del grafana

    def register_probes(self, brain: object) -> None:
        del brain

    def bind_platform(self, platform: object) -> None:
        self._platform = platform

    async def healthcheck(self, pool: object) -> object:
        del pool
        return None


__all__ = ["<Name>Module"]
```

### Step 3 — Nothing to register

A folder under `modules/` that contains `<name>_module.py` is found by itself. A
module that is present but broken stops the start, on purpose. Check that yours is
seen:

```bash
cd src/cofounder_agent && poetry run python -c "from poindexter.plugins.registry import get_modules; print([m.manifest().name for m in get_modules()])"
```

### Step 4 — Add a migration, if it owns tables

```bash
python scripts/new-migration.py "create <name> tables"
```

Move the new file from `services/migrations/` to `modules/<name>/migrations/`. It
must define `async def up(pool)`. Applied files are recorded per module in
`module_schema_migrations`.

### Step 5 — Add jobs, if it needs any

Write them as in [section 6](#6-add-a-scheduled-job), in `modules/<name>/jobs/`,
and list the classes in that folder's `__init__.py`:

```python
from .my_job import MyJob

JOBS = [MyJob]
```

### Step 6 — Check it

Restart the worker. Its log should show
`module <name> — register_routes() complete`, and a line starting with
`module_migrations: <name>`. Your routes should answer.

### What modules can't do yet

`register_dashboards` and `register_probes` are called, but nothing loads the
dashboards and the brain doesn't run module probes. Until then, add a dashboard to
`infrastructure/grafana/dashboards/`.

`register_cli(parser)` does work: the `poindexter` command passes its command group,
so `parser.add_command(...)` adds yours. The worker also calls it, with `None`, so
return early in that case.

A module marked `visibility="private"` is **not** hidden from the public mirror by
that alone. Its folder must also be listed in `scripts/sync-to-github.sh`.

---

## 10. Add a database migration

```bash
python scripts/new-migration.py "describe what the migration does"
```

[migrations.md](migrations.md) covers naming, patterns and testing. New settings
don't go in a migration. Add them to `DEFAULTS` in `services/settings_defaults.py`.

---

## Rules for all of them

- **Write a test.** Put it in the matching folder under
  `src/cofounder_agent/tests/unit/`.
- **Settings, not constants.** If someone might want to change it, it goes in
  `app_settings`. That includes model names.
- **Read settings through `site_config`**, never `os.getenv()`. Secrets need
  `await site_config.get_secret(...)`.
- **Never log a secret.**
- **Fail loudly.** A missing required setting should stop the work and say which
  setting it is.

---

## See also

- [Module v1](../architecture/module-v1.md): the design of modules
- [Plugin architecture](../architecture/plugin-architecture.md): the design of plugins
- [Template runner](../architecture/services/template_runner.md): how a graph runs
- [Services reference](../reference/services.md): every service
- [App settings reference](../reference/app-settings.md): every setting
- [Test a fresh database](fresh-db-setup.md)
