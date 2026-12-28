"""Chat tool registry — the Cofounder agent's curated capability catalog.

A fourth thin adapter per the transport-adapter contract (ADR 2026-06-10):
every handler delegates to the same service functions the HTTP / CLI / MCP
adapters call — declarations here are bindings, never business logic and
never inline SQL against business tables.

Registry shape (poindexter#947): each tool declares an OpenAI-style JSON
schema (sent through ``dispatch_complete(tools=...)``), a permission
``tier``, and an async handler ``(ctx, **args) -> str``. Handlers return
operator-readable text — the agent loop digests it to
``console_chat_tool_result_max_chars`` before it enters model context
(cards/DB rows carry full payloads; small local models get summaries).

Tiers (P1): ``read`` tools auto-run. ``create_post`` is the one ``write``
tool and ALSO auto-runs — its output lands in the existing approval inbox,
so the human gate is already downstream. The in-chat approval-card gate for
other write tools (publish / settings / restart) arrives with P3; add new
write tools only alongside that machinery.

Error style: handlers raise ``ChatToolError`` with an operator/LLM-readable
message (feedback_design_for_llm_consumers — the message is the model's
repair signal). The loop catches it, surfaces it as a failed tool result,
and lets the model try again; any other exception is reported generically
and audited.
"""

from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from poindexter.services.logger_config import get_logger

logger = get_logger(__name__)


class ChatToolError(Exception):
    """Tool failure whose message is safe + useful to show the model."""


@dataclass
class ChatToolContext:
    """Per-turn context threaded into every handler.

    ``linked_task_ids`` is an out-band channel: a handler that created or
    touched a pipeline task appends its id, and the agent loop drains it
    after the call to write ``chat_task_links`` rows + emit ``task_linked``
    stream events (the P3 activity rail watches those links).

    ``emitted_cards`` (P4) is the sibling channel for rich card parts a
    handler produced (the architect's plan card): the loop drains it into
    the message parts + streams each as a ``card`` event. ``message_id``
    is the assistant row the current turn writes — handlers that persist
    card-backing rows (chat_plans) need it for later card stamping.
    """

    db_service: Any
    site_config: Any
    pool: Any
    user_id: str = "operator"
    conversation_id: str = ""
    message_id: str = ""
    linked_task_ids: list[str] = field(default_factory=list)
    emitted_cards: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True)
class ChatToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]
    tier: str  # "read" | "write"
    handler: Callable[..., Awaitable[str]]
    # P3 (poindexter#949): write tools with requires_approval=True are NOT
    # executed by the agent loop. The loop queues a chat_approvals row +
    # renders an approval card; the operator's Approve click executes the
    # handler via services/chat_approvals.py. An agent_permissions row
    # (agent_name='console_chat', resource=<tool>, action='execute') can
    # relax this (requires_approval=false → run inline) or forbid the tool
    # outright (allowed=false); an indeterminate check fails CLOSED to the
    # card. create_post stays approval-free by design — its output already
    # lands in the operator's approval inbox downstream.
    requires_approval: bool = False


# ---------------------------------------------------------------------------
# Handlers — thin bindings onto the service layer
# ---------------------------------------------------------------------------


async def _list_tasks(ctx: ChatToolContext, *, status: str = "", limit: int = 10) -> str:
    limit = max(1, min(int(limit), 50))
    # ``get_tasks_paginated`` returns ``(rows, total)`` — the
    # ``PaginatedTasksResult`` type name "was a long-standing lie" per its
    # own docstring (#201). Reading ``.tasks`` off the tuple silently
    # yielded "No tasks found" against a 1,900-task table (caught by the
    # 2026-08-01 live verification once the ollama_chat transport fix
    # stopped masking tool results).
    rows, total = await ctx.db_service.get_tasks_paginated(
        offset=0, limit=limit, status=(status or None), light=True,
    )
    rows = rows or []
    if not rows:
        return f"No tasks found (status filter: {status or 'all'})."
    lines = []
    for t in rows:
        row = t if isinstance(t, dict) else dict(t)
        lines.append(
            f"- {str(row.get('task_id') or row.get('id') or '?')[:8]} "
            f"[{row.get('status', '?')}] {row.get('topic') or row.get('task_name') or ''}"
            f" (created {str(row.get('created_at') or '')[:16]})"
        )
    total_note = f" of {total} total" if total and total > len(lines) else ""
    return f"{len(lines)} task(s){total_note}:\n" + "\n".join(lines)


async def _get_task(ctx: ChatToolContext, *, task_id: str) -> str:
    from poindexter.utils.uuid_prefix import resolve_task_id_prefix

    resolved = await resolve_task_id_prefix(ctx.pool, task_id.strip())
    record = await ctx.db_service.get_task(resolved)
    if record is None:
        raise ChatToolError(f"No task found for id {task_id!r}.")
    row = record if isinstance(record, dict) else getattr(record, "__dict__", {})
    keep = (
        "task_id", "status", "topic", "task_name", "task_type", "niche_slug",
        "category", "quality_score", "created_at", "updated_at",
    )
    summary = {k: str(row.get(k)) for k in keep if row.get(k) is not None}
    return json.dumps(summary, default=str)


async def _get_budget(ctx: ChatToolContext) -> str:
    from poindexter.services.cost_aggregation_service import CostAggregationService

    svc = CostAggregationService(  # type: ignore[no-untyped-call]
        ctx.db_service, site_config=ctx.site_config,
    )
    status = await svc.get_budget_status()
    keep = (
        "monthly_budget", "amount_spent", "amount_remaining", "percent_used",
        "daily_burn_rate", "projected_final_cost", "status",
        "electricity_usd", "electricity_source",
    )
    slim = {k: status.get(k) for k in keep if k in status}
    alerts = status.get("alerts") or []
    if alerts:
        slim["alerts"] = alerts[:3]
    return json.dumps(slim, default=str)


async def _search_memory(ctx: ChatToolContext, *, query: str, limit: int = 5) -> str:
    return await _memory_search_text(query=query, limit=limit, source_table=None)


async def _find_similar_posts(ctx: ChatToolContext, *, topic: str, limit: int = 5) -> str:
    return await _memory_search_text(query=topic, limit=limit, source_table="posts")


async def _memory_search_text(
    *, query: str, limit: int, source_table: str | None,
) -> str:
    from poindexter.memory import MemoryClient

    limit = max(1, min(int(limit), 10))
    mem = MemoryClient()
    try:
        await mem.connect()
        hits = await mem.search(
            query, source_table=source_table, min_similarity=0.3, limit=limit,
        )
    finally:
        await mem.close()
    if not hits:
        scope = source_table or "memory"
        return f"No {scope} hits for {query!r} (min similarity 0.3)."
    # 180 chars per hit, windowed onto the query rather than head-sliced: this
    # is a locator — enough for the model to decide what to read next — so the
    # chars should be the ones that MATCHED. A chunk runs to 6000 characters
    # and its opening frequently says nothing about why it came back.
    from poindexter.services.rag_excerpt import excerpt_around_query
    lines = [
        f"- [{h.source_table}/{str(h.source_id)[:12]}] "
        f"(sim {h.similarity:.2f}) "
        f"{excerpt_around_query(h.chunk_text or h.text_preview, query, 180)}"
        for h in hits
    ]
    return f"{len(lines)} hit(s) for {query!r}:\n" + "\n".join(lines)


async def _get_audit_summary(ctx: ChatToolContext, *, hours: int = 24) -> str:
    from poindexter.services.audit_log import query_summary

    hours = max(1, min(int(hours), 720))
    rows = await query_summary(ctx.pool, hours=hours)
    if not rows:
        return f"No audit events in the last {hours}h."
    lines = [
        f"- {r.get('event_type')}: {r.get('count')} ({r.get('severity', 'info')})"
        for r in rows[:20]
    ]
    return f"Audit events, last {hours}h:\n" + "\n".join(lines)


async def _get_setting(ctx: ChatToolContext, *, key: str) -> str:
    key = key.strip()
    # peek, not get: the operator (or the model) named this key, so looking it
    # up is not the system reading it, and must not stamp last_read_at.
    value = ctx.site_config.peek(key, None)
    if value is None:
        raise ChatToolError(
            f"Setting {key!r} is not set, does not exist, or is a secret — "
            "secrets are never exposed in chat."
        )
    return f"{key} = {value!r}"


async def _create_post(
    ctx: ChatToolContext,
    *,
    topic: str,
    category: str = "technology",
    target_audience: str = "developers and founders",
    niche_slug: str = "",
    force: bool = False,
) -> str:
    from poindexter.schemas.task_schemas import UnifiedTaskRequest
    from poindexter.services.blog_task_creation import (
        BlogTaskCreationError,
        create_blog_post_task,
    )

    fields: dict[str, Any] = {
        "task_type": "blog_post",
        "topic": topic,
        "category": category,
        "target_audience": target_audience,
        "niche_slug": niche_slug or None,
        "force": bool(force),
    }
    request = UnifiedTaskRequest(**fields)
    try:
        result = await create_blog_post_task(
            request,
            db_service=ctx.db_service,
            site_config=ctx.site_config,
            user_id=ctx.user_id,
        )
    except BlogTaskCreationError as e:
        # 409 duplicate-topic detail names the colliding post + the
        # force=true override — exactly the repair signal the model needs.
        raise ChatToolError(e.detail) from e
    task_id = str(result.get("task_id") or "")
    if task_id:
        ctx.linked_task_ids.append(task_id)
    return json.dumps(
        {k: result.get(k) for k in ("task_id", "topic", "status", "message")},
        default=str,
    )


async def _set_setting(ctx: ChatToolContext, *, key: str, value: str) -> str:
    from poindexter.services.settings_service import SettingsService

    key = key.strip()
    row = await ctx.pool.fetchrow(
        "SELECT is_secret FROM app_settings WHERE key = $1", key,
    )
    if row is None:
        raise ChatToolError(
            f"Setting {key!r} does not exist — chat can update existing "
            "settings but never invent new keys (new keys land in "
            "settings_defaults.py via PR)."
        )
    if row["is_secret"]:
        raise ChatToolError(
            f"Setting {key!r} is a secret — secrets are managed via "
            "`poindexter setup` / set_secret, never through chat."
        )
    svc = SettingsService(ctx.pool)  # type: ignore[no-untyped-call]
    await svc.set(key, str(value))
    return f"{key} set to {value!r}. Live within ~60s (reload_site_config)."


async def _restart_service(ctx: ChatToolContext, *, container: str) -> str:
    from poindexter.services.service_restart_requests import (
        InvalidContainerName,
        SelfDefeatingRestart,
        create_restart_request,
    )

    try:
        row = await create_restart_request(
            ctx.pool, container.strip(), requested_by="console_chat",
        )
    except InvalidContainerName as exc:
        raise ChatToolError(f"Invalid container name: {exc}") from exc
    except SelfDefeatingRestart as exc:
        raise ChatToolError(str(exc)) from exc
    return (
        f"Restart queued for {container!r} (request {str(row.get('id'))[:8]}) — "
        "the brain daemon claims and executes it within ~10s."
    )


async def _cancel_task(ctx: ChatToolContext, *, task_id: str) -> str:
    import json as _json
    from datetime import datetime, timezone

    from poindexter.utils.uuid_prefix import resolve_task_id_prefix

    resolved = await resolve_task_id_prefix(ctx.pool, task_id.strip())
    task = await ctx.db_service.get_task(resolved)
    if task is None:
        raise ChatToolError(f"No task found for id {task_id!r}.")
    # Same soft-cancel the DELETE /api/tasks/{id} route performs.
    deleted_metadata = {
        "deleted_at": datetime.now(timezone.utc).isoformat(),
        "deleted_by": "console_chat",
        "soft_delete": True,
    }
    await ctx.db_service.update_task_status(
        resolved, "cancelled", result=_json.dumps({"metadata": deleted_metadata}),
    )
    return f"Task {resolved[:8]} cancelled."


async def _plan_pipeline(
    ctx: ChatToolContext, *, intent: str, topic: str = "",
) -> str:
    """Compose an ad-hoc pipeline (poindexter#950) and emit a plan card.

    Read-tier on purpose: composing designs a plan, it runs nothing —
    execution happens only via the card's one-shot Run action.
    ``max_attempts=2`` keeps the FIX-retry loop inside the chat turn's
    deadline (the full 3-attempt budget belongs to offline callers).
    """
    from poindexter.services.chat_plans import create_plan
    from poindexter.services.pipeline_architect import compose

    result = await compose(
        intent,
        site_config=ctx.site_config,
        pool=ctx.pool,
        max_attempts=2,
    )
    if not result.ok or not result.spec:
        errors = "\n".join((result.errors or ["unknown compose failure"])[:5])
        raise ChatToolError(
            "The architect could not produce a valid plan:\n"
            f"{errors[:800]}\n"
            "Rephrase the intent (name concrete steps to add/skip) and try again."
        )
    plan = await create_plan(
        ctx.pool,
        conversation_id=ctx.conversation_id,
        message_id=ctx.message_id,
        intent=intent,
        topic=topic or "",
        spec=result.spec,
    )
    ctx.emitted_cards.append({
        "kind": "plan",
        "plan_id": plan["plan_id"],
        "slug": plan["slug"],
        "intent": plan["intent"],
        "topic": plan["topic"],
        "node_count": plan["node_count"],
        "nodes": plan["nodes"],
        "overrides": plan.get("overrides") or [],
        "state": "draft",
    })
    changed = plan.get("overrides") or []
    changes = (
        " It changes these settings for this plan only: " + "; ".join(changed) + "."
        if changed else ""
    )
    return (
        f"Plan ready: {plan['node_count']} steps, cached as "
        f"{plan['slug']} (plan {plan['plan_id'][:8]}).{changes} The plan card shows "
        "the steps — the operator clicks Run pipeline to execute it or "
        "Adjust to refine. Summarize the plan in one sentence and stop."
    )


# --- Creative drafts (chat drafting, phase 1) -------------------------------


def _story_inputs(
    *, topic: str, brief: str = "", style: str = "", story_format: str = "",
    cast: str = "", narrator: str = "", target_seconds: int = 0, tone: str = "",
    niche_slug: str = "", source: str = "",
) -> dict[str, Any]:
    """Tool arguments as the atom input keys casting and the writer read."""
    inputs: dict[str, Any] = {"topic": topic.strip()}
    for key, value in (
        ("screenplay_brief", brief), ("screenplay_visual_style", style),
        ("screenplay_format", story_format), ("screenplay_cast", cast),
        ("screenplay_narrator", narrator), ("screenplay_tone", tone), ("niche_slug", niche_slug),
        ("screenplay_source", source),
    ):
        if str(value or "").strip():
            inputs[key] = str(value).strip()
    if target_seconds:
        inputs["screenplay_target_seconds"] = int(target_seconds)
    return inputs


async def _start_draft(ctx: ChatToolContext, kind: str, inputs: dict[str, Any]) -> str:
    from poindexter.services import creative_drafts as cd

    try:
        draft = await cd.start_draft(
            ctx.pool, kind=kind, request=inputs, site_config=ctx.site_config,
            conversation_id=ctx.conversation_id or None,
        )
    except cd.DraftError as exc:
        raise ChatToolError(str(exc)) from exc
    ctx.emitted_cards.append(cd.card(draft))
    took = {
        "cast": "a minute or two, longer while a video renders",
        "storyboard": "a few minutes (it voices the lines, draws every shot, scores them and cuts a rough cut "
                      "with director's notes), longer while a video renders",
    }.get(kind, "about a minute")
    return (
        f"Started {kind} draft {draft['id'][:8]} (v1). It takes {took}; the draft "
        "card fills in when it is ready. Tell the operator it is on its way and stop; "
        "read it later with show_draft."
    )


async def _draft_cast(
    ctx: ChatToolContext, *, topic: str, brief: str = "", style: str = "",
    story_format: str = "story", characters: str = "", narrator: str = "",
    target_seconds: int = 0, niche_slug: str = "",
) -> str:
    inputs = _story_inputs(
        topic=topic, brief=brief, style=style, story_format=story_format, cast=characters,
        narrator=narrator, target_seconds=target_seconds, niche_slug=niche_slug,
    )
    return await _start_draft(ctx, "cast", inputs)


async def _draft_screenplay(
    ctx: ChatToolContext, *, topic: str, cast: str, brief: str = "",
    story_format: str = "story", narrator: str = "", target_seconds: int = 0, tone: str = "",
    source: str = "",
) -> str:
    inputs = _story_inputs(
        topic=topic, brief=brief, story_format=story_format, cast=cast,
        narrator=narrator, target_seconds=target_seconds, tone=tone, source=source,
    )
    return await _start_draft(ctx, "screenplay", inputs)


async def _storyboard_draft(
    ctx: ChatToolContext, *, screenplay_draft: str, scenes: str = "", cast_draft: str = "",
    style: str = "", niche_slug: str = "",
) -> str:
    inputs: dict[str, Any] = {
        "screenplay_draft": screenplay_draft.strip(),
        "scenes": [p.strip() for p in scenes.split(",") if p.strip() and p.strip().lower() != "all"],
    }
    for key, value in (("cast_draft", cast_draft), ("style", style), ("niche_slug", niche_slug)):
        if value.strip():
            inputs[key] = value.strip()
    return await _start_draft(ctx, "storyboard", inputs)


def _parse_overrides(raw: str) -> dict[str, Any]:
    if not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
    except ValueError as exc:
        raise ChatToolError(
            'setting_overrides must be a JSON object, e.g. {"persona.kai.voice_exaggeration": 0.6}'
        ) from exc
    if not isinstance(parsed, dict):
        raise ChatToolError("setting_overrides must be a JSON object of setting key to value")
    return parsed


async def _render_draft(
    ctx: ChatToolContext, *, draft_id: str, cast_draft: str = "", setting_overrides: str = "",
    niche_slug: str = "",
) -> str:
    from poindexter.services import creative_drafts as cd

    overrides = _parse_overrides(setting_overrides)
    if not ctx.conversation_id or not ctx.message_id:
        raise ChatToolError("render_draft runs from a chat conversation")
    try:
        run = await cd.start_render(
            ctx.pool, ctx.db_service, draft_id=draft_id, site_config=ctx.site_config,
            conversation_id=ctx.conversation_id, message_id=ctx.message_id,
            cast_draft=cast_draft.strip() or None, setting_overrides=overrides or None,
            niche_slug=niche_slug.strip() or None,
        )
    except cd.DraftError as exc:
        raise ChatToolError(str(exc)) from exc
    ctx.linked_task_ids.append(run["task_id"])
    ctx.emitted_cards.append({
        "kind": "render", "task_id": run["task_id"], "draft_id": draft_id,
        "title": run["title"], "overrides": run.get("overrides") or [],
    })
    changed = (" with " + "; ".join(run["overrides"])) if run.get("overrides") else ""
    return (
        f"Render of {run['title']!r} queued as task {run['task_id'][:8]}{changed}. A render "
        "takes about an hour or two; the render card shows its progress and plays the "
        "video when it is done, with Approve / Reject. Say so and stop."
    )


async def _revise_render(
    ctx: ChatToolContext, *, task_id: str, instruction: str, setting_overrides: str = "",
) -> str:
    from poindexter.services import render_revision as rr
    from poindexter.utils.uuid_prefix import resolve_task_id_prefix

    overrides = _parse_overrides(setting_overrides)
    if not ctx.conversation_id or not ctx.message_id:
        raise ChatToolError("revise_render runs from a chat conversation")
    resolved = await resolve_task_id_prefix(ctx.pool, task_id.strip())
    try:
        run = await rr.start_render_revision(
            ctx.pool, ctx.db_service, task_id=resolved, instruction=instruction,
            site_config=ctx.site_config, conversation_id=ctx.conversation_id,
            message_id=ctx.message_id, setting_overrides=overrides or None,
        )
    except rr.RevisionError as exc:
        raise ChatToolError(str(exc)) from exc
    ctx.linked_task_ids.append(run["task_id"])
    ctx.emitted_cards.append({
        "kind": "render", "task_id": run["task_id"], "title": run["title"],
        "overrides": run.get("overrides") or [], "revises": resolved,
    })
    shots = ", ".join(str(i) for i in run["changed"])
    return (
        f"Revision queued as task {run['task_id'][:8]}: re-rendering shot(s) {shots} and "
        "reusing every other shot, so it takes minutes rather than hours. The render card "
        "plays it when it is done. Say so and stop."
    )


async def _review_render(ctx: ChatToolContext, *, task_id: str, again: bool = False) -> str:
    from poindexter.services import director_notes as dn
    from poindexter.utils.uuid_prefix import resolve_task_id_prefix

    resolved = await resolve_task_id_prefix(ctx.pool, task_id.strip())
    review = await dn.get_review(ctx.pool, task_id=resolved, site_config=ctx.site_config)
    if review and review.get("status") in ("ready", "working") and not again:
        ctx.emitted_cards.append({"kind": "notes", "task_id": resolved, "title": review.get("title") or ""})
        return dn.describe(review)
    try:
        await dn.start_review(ctx.pool, task_id=resolved, site_config=ctx.site_config)
    except dn.ReviewError as exc:
        raise ChatToolError(str(exc)) from exc
    ctx.emitted_cards.append({"kind": "notes", "task_id": resolved, "title": ""})
    return (
        f"Director's notes for {resolved[:8]} started: the judge looks at every shot, then the "
        "notes are written (a few minutes). The notes card fills in when they are ready. Say so and stop."
    )


async def _apply_director_notes(ctx: ChatToolContext, *, task_id: str, notes: str) -> str:
    from poindexter.services import director_notes as dn
    from poindexter.utils.uuid_prefix import resolve_task_id_prefix

    resolved = await resolve_task_id_prefix(ctx.pool, task_id.strip())
    review = await dn.get_review(ctx.pool, task_id=resolved, site_config=ctx.site_config)
    if not review or review.get("status") != "ready":
        raise ChatToolError("this render has no finished director's notes; run review_render first")
    raw = notes.strip().lower()
    if raw in ("", "all"):
        picks = [int(n["n"]) for n in review.get("notes") or [] if n["kind"] == "redo"]
    else:
        try:
            picks = sorted({int(p) for p in re.split(r"[,\s]+", raw) if p})
        except ValueError as exc:
            raise ChatToolError('notes is a list of note numbers ("1, 3") or "all"') from exc
    if not picks:
        raise ChatToolError("the review has no redo notes; its other notes are for the script")
    try:
        instruction = dn.revision_instruction(review, picks)
    except dn.ReviewError as exc:
        raise ChatToolError(str(exc)) from exc
    return await _revise_render(ctx, task_id=resolved, instruction=instruction)


async def _package_video(ctx: ChatToolContext, *, task_id: str) -> str:
    return await _start_draft(ctx, "package", {"task_id": task_id.strip()})


async def _revise_draft(ctx: ChatToolContext, *, draft_id: str, instruction: str, scope: str = "") -> str:
    from poindexter.services import creative_drafts as cd

    try:
        draft = await cd.revise_draft(
            ctx.pool, draft_id, instruction, site_config=ctx.site_config,
            conversation_id=ctx.conversation_id or None, scope=scope,
        )
    except cd.DraftError as exc:
        raise ChatToolError(str(exc)) from exc
    ctx.emitted_cards.append(cd.card(draft))
    return (
        f"Started {draft['kind']} draft {draft['id'][:8]} v{draft['version']}, revising "
        f"v{draft['version'] - 1} for: {instruction[:200]}. The new card fills in when "
        "it is ready. Say so and stop."
    )


async def _show_draft(ctx: ChatToolContext, *, draft_id: str) -> str:
    from poindexter.services import creative_drafts as cd

    draft = await cd.get_draft(ctx.pool, draft_id, site_config=ctx.site_config)
    if draft is None:
        raise ChatToolError(f"No draft {draft_id!r}; use the 8-character id from a draft card.")
    return cd.describe(draft)


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

_STR = {"type": "string"}
_INT = {"type": "integer"}


def _params(props: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": props,
        "required": required or [],
    }


CHAT_TOOLS: tuple[ChatToolSpec, ...] = (
    ChatToolSpec(
        name="list_tasks",
        description=(
            "List content pipeline tasks, newest first. Optional status filter: "
            "pending, in_progress, awaiting_approval, published, rejected, "
            "failed, cancelled."
        ),
        parameters=_params({"status": _STR, "limit": _INT}),
        tier="read",
        handler=_list_tasks,
    ),
    ChatToolSpec(
        name="get_task",
        description="Get one pipeline task's detail by id (short prefixes ok).",
        parameters=_params({"task_id": _STR}, ["task_id"]),
        tier="read",
        handler=_get_task,
    ),
    ChatToolSpec(
        name="get_budget",
        description=(
            "This month's spend. amount_spent is paid AI APIs, the only thing the "
            "monthly budget caps; electricity_usd is the power bill on top of it. "
            "Give both when asked what the month cost."
        ),
        parameters=_params({}),
        tier="read",
        handler=_get_budget,
    ),
    ChatToolSpec(
        name="search_memory",
        description=(
            "Semantic search across the operator's memory (decisions, notes, "
            "issues, audit). Use for 'what do we know / what was decided "
            "about X'. NOT for published-post coverage questions — that is "
            "find_similar_posts."
        ),
        parameters=_params({"query": _STR, "limit": _INT}, ["query"]),
        tier="read",
        handler=_search_memory,
    ),
    ChatToolSpec(
        name="find_similar_posts",
        description=(
            "Find published posts semantically similar to a topic. Use for "
            "'have we written about X' / 'do we have coverage of X' "
            "questions. Not needed before create_post — the pipeline "
            "dedup-checks on its own."
        ),
        parameters=_params({"topic": _STR, "limit": _INT}, ["topic"]),
        tier="read",
        handler=_find_similar_posts,
    ),
    ChatToolSpec(
        name="get_audit_summary",
        description="System activity summary from the audit log (counts by event type).",
        parameters=_params({"hours": _INT}),
        tier="read",
        handler=_get_audit_summary,
    ),
    ChatToolSpec(
        name="get_setting",
        description="Read one non-secret app_settings value by key.",
        parameters=_params({"key": _STR}, ["key"]),
        tier="read",
        handler=_get_setting,
    ),
    ChatToolSpec(
        name="create_post",
        description=(
            "Create a blog post pipeline task on a topic (pass 'auto' to pick "
            "the best pooled topic). The draft goes through the full pipeline "
            "and waits for operator approval — nothing publishes directly. "
            "On a duplicate-topic conflict, relay the error and ask before "
            "retrying with force=true."
        ),
        parameters=_params(
            {
                "topic": _STR,
                "category": _STR,
                "target_audience": _STR,
                "niche_slug": _STR,
                "force": {"type": "boolean"},
            },
            ["topic"],
        ),
        tier="write",
        handler=_create_post,
    ),
    ChatToolSpec(
        name="plan_pipeline",
        description=(
            "Design a custom content pipeline from a plain-language intent "
            "(e.g. 'write about X but skip video and double the "
            "fact-checking'). Produces a plan card the operator can Run or "
            "Adjust — nothing executes until they click Run. Pass the "
            "article subject as topic; pipeline-shape wishes go in intent."
        ),
        parameters=_params({"intent": _STR, "topic": _STR}, ["intent"]),
        tier="read",
        handler=_plan_pipeline,
    ),
    ChatToolSpec(
        name="draft_cast",
        description=(
            "Draft the characters for an animated piece: designs them (looks, "
            "personality, voice), draws each a portrait and voices a sample line, "
            "WITHOUT saving them. Returns at once; a draft card fills in a minute "
            "or two later with faces and playable voices, plus Keep / Discard "
            "buttons. Pass the story as topic; style is the look the operator asks "
            "for (leave it out for the house style); characters lists existing "
            "character ids that must be in it."
        ),
        parameters=_params(
            {
                "topic": _STR, "brief": _STR, "style": _STR, "story_format": _STR,
                "characters": _STR, "narrator": _STR, "target_seconds": _INT, "niche_slug": _STR,
            },
            ["topic"],
        ),
        tier="read",
        handler=_draft_cast,
    ),
    ChatToolSpec(
        name="draft_screenplay",
        description=(
            "Draft a short animated screenplay for existing characters (kept cast "
            "drafts count). Returns at once; a draft card fills in about a minute "
            "later with the script. cast is a comma-separated list of character "
            "ids; story_format is story, explainer, dialogue or sketch. source "
            "adapts a traditional public-domain tale (a fable or fairy tale, by "
            "title) with this cast, keeping its plot; leave it empty for an "
            "original. A story needs at least two minutes."
        ),
        parameters=_params(
            {
                "topic": _STR, "cast": _STR, "brief": _STR, "story_format": _STR,
                "narrator": _STR, "target_seconds": _INT, "tone": _STR, "source": _STR,
            },
            ["topic", "cast"],
        ),
        tier="read",
        handler=_draft_screenplay,
    ),
    ChatToolSpec(
        name="storyboard_draft",
        description=(
            "Storyboard scenes of a script draft before anything is animated: "
            "voices the lines and draws a still for every shot, exactly as the "
            "render will start them, so a shot can be fixed as a picture, "
            "then cuts them into a rough-cut video with music and captions and "
            "gives director's notes on it, all before anything is animated. "
            "screenplay_draft is the script draft's id; scenes is a comma list "
            "of scene ids or numbers ('2', 's1,s3'; empty = all); cast_draft "
            "(the cast draft's id) carries the art style. Returns at once; the "
            "card fills in a few minutes later. A note on it ('shot 3 wider', "
            "'make the alley darker') goes to revise_draft, which redraws only "
            "those shots."
        ),
        parameters=_params(
            {"screenplay_draft": _STR, "scenes": _STR, "cast_draft": _STR, "style": _STR, "niche_slug": _STR},
            ["screenplay_draft"],
        ),
        tier="read",
        handler=_storyboard_draft,
    ),
    ChatToolSpec(
        name="render_draft",
        description=(
            "Render a script or storyboard draft into the full video: a "
            "storyboard renders exactly the shots it shows, a script is voiced "
            "and directed first. Use it when the operator says to render or make "
            "the video. cast_draft (a cast draft id) carries the art style; "
            "setting_overrides is an optional JSON object of creative settings "
            "for this render only (e.g. a calmer voice). Takes an hour or two; "
            "the render card tracks it and plays the video with Approve / Reject."
        ),
        parameters=_params(
            {"draft_id": _STR, "cast_draft": _STR, "setting_overrides": _STR, "niche_slug": _STR},
            ["draft_id"],
        ),
        tier="write",
        handler=_render_draft,
    ),
    ChatToolSpec(
        name="revise_render",
        description=(
            "Redo only some shots of a finished cartoon render from the "
            "operator's note ('redo the shot where Ruby meets the wolf, hands "
            "lower', 'shot 4 wider'). Every other shot's clip is reused, so it "
            "takes minutes, not hours. task_id is the render's task id (from its "
            "render card); setting_overrides is an optional JSON object for this "
            "revision only. The new video lands in the approval queue."
        ),
        parameters=_params(
            {"task_id": _STR, "instruction": _STR, "setting_overrides": _STR},
            ["task_id", "instruction"],
        ),
        tier="write",
        handler=_revise_render,
    ),
    ChatToolSpec(
        name="review_render",
        description=(
            "Director's notes on a finished cartoon render: the vision judge "
            "screens every shot (hands, faces, mouths, strangers, garbled "
            "writing, frozen shots, shots that miss their moment) and the "
            "writer gives a verdict and ranked notes. Every cartoon render "
            "gets them automatically; this reads them (or starts them, or "
            "again=true redoes them). task_id is the render's task id. Use it "
            "when the operator asks what is wrong with a render or how to "
            "make it better."
        ),
        parameters=_params({"task_id": _STR, "again": {"type": "boolean"}}, ["task_id"]),
        tier="read",
        handler=_review_render,
    ),
    ChatToolSpec(
        name="apply_director_notes",
        description=(
            "Redo the shots a render's director's notes name: notes is the "
            "note numbers to apply ('1, 3') or 'all' for every redo note. "
            "Only redo notes apply; story, pacing and sound notes are for the "
            "script. Every other shot is reused, so it takes minutes; the new "
            "video lands in the approval queue."
        ),
        parameters=_params({"task_id": _STR, "notes": _STR}, ["task_id", "notes"]),
        tier="write",
        handler=_apply_director_notes,
    ),
    ChatToolSpec(
        name="package_video",
        description=(
            "Write a finished cartoon's YouTube package: its title, "
            "description, tags and a thumbnail composed from one of its shots "
            "with a few words on it. Use it when the operator wants to publish "
            "or upload a render, or asks for its title or thumbnail. task_id is "
            "the render's task id (from its render card). Returns at once; a "
            "draft card fills in about a minute later. A note on it ('punchier "
            "title', 'use the shot of the prince') goes to revise_draft; the "
            "card's Publish button is the operator's: it stores the package on "
            "the video and approves it for upload."
        ),
        parameters=_params({"task_id": _STR}, ["task_id"]),
        tier="read",
        handler=_package_video,
    ),
    ChatToolSpec(
        name="revise_draft",
        description=(
            "Make the next version of a cast, screenplay, storyboard or "
            "YouTube package draft from the operator's note (e.g. 'make the "
            "wolf scarier', 'cut scene 2', 'a punchier title'). Untouched parts "
            "carry over; a cast revision redraws only the characters whose "
            "looks changed. For a storyboard, scope 'pictures' (the default) "
            "redraws the shots the note is about, and scope 'story' rewrites "
            "its script from the note (a story, pacing or sound note) and "
            "storyboards it again, re-voicing only changed lines and redrawing "
            "only changed scenes. Returns at once; the new card fills in when ready."
        ),
        parameters=_params(
            {"draft_id": _STR, "instruction": _STR, "scope": {"type": "string", "enum": ["pictures", "story"]}},
            ["draft_id", "instruction"],
        ),
        tier="read",
        handler=_revise_draft,
    ),
    ChatToolSpec(
        name="show_draft",
        description=(
            "Read a draft as text (status, then the characters, the script, "
            "the shots or the YouTube package) by its 8-character id, to "
            "discuss or revise it."
        ),
        parameters=_params({"draft_id": _STR}, ["draft_id"]),
        tier="read",
        handler=_show_draft,
    ),
    ChatToolSpec(
        name="set_setting",
        description=(
            "Update one existing non-secret app_settings value. Queues an "
            "approval card — the change happens only after the operator "
            "clicks Approve."
        ),
        parameters=_params({"key": _STR, "value": _STR}, ["key", "value"]),
        tier="write",
        handler=_set_setting,
        requires_approval=True,
    ),
    ChatToolSpec(
        name="restart_service",
        description=(
            "Queue a container restart (executed by the brain daemon). "
            "Queues an approval card — restarts happen only after the "
            "operator clicks Approve."
        ),
        parameters=_params({"container": _STR}, ["container"]),
        tier="write",
        handler=_restart_service,
        requires_approval=True,
    ),
    ChatToolSpec(
        name="cancel_task",
        description=(
            "Cancel a pipeline task (soft-cancel, same as the console's "
            "Kill). Queues an approval card — cancellation happens only "
            "after the operator clicks Approve."
        ),
        parameters=_params({"task_id": _STR}, ["task_id"]),
        tier="write",
        handler=_cancel_task,
        requires_approval=True,
    ),
)

_BY_NAME: dict[str, ChatToolSpec] = {t.name: t for t in CHAT_TOOLS}


def get_tool(name: str) -> ChatToolSpec | None:
    return _BY_NAME.get(name)


def tool_names_csv() -> str:
    return ", ".join(t.name for t in CHAT_TOOLS)


def to_openai_tools() -> list[dict[str, Any]]:
    """The ``tools=`` payload for ``dispatch_complete`` (OpenAI function shape)."""
    return [
        {
            "type": "function",
            "function": {
                "name": t.name,
                "description": t.description,
                "parameters": t.parameters,
            },
        }
        for t in CHAT_TOOLS
    ]


__all__ = [
    "CHAT_TOOLS",
    "ChatToolContext",
    "ChatToolError",
    "ChatToolSpec",
    "get_tool",
    "to_openai_tools",
    "tool_names_csv",
]
