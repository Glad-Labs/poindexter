"""
Poindexter MCP Server — exposes all system capabilities as MCP tools.

Built by Glad Labs LLC. Connects Claude desktop app directly to the Poindexter platform:
- Content pipeline (create, approve, publish, list tasks)
- Site monitoring (health checks, post counts)
- Cost management (budget status)
- Settings management (read/write app_settings)
- System status (site, worker, GPUs)
- Semantic memory (pgvector search across all embeddings)
- Audit log (pipeline event history)

Usage:
    python mcp-server/server.py
    # Or via uvx in Claude desktop config
"""

import asyncio
import hashlib
import json
import logging
import os
import subprocess
import time
import urllib.parse
from collections import Counter
from typing import Any
from uuid import UUID

import asyncpg
import httpx
from mcp.server import MCPServer

# OAuth helper — local mirror of services.auth.oauth_client. See
# oauth_client.py docstring for why this is mirrored rather than
# imported from the worker tree (Glad-Labs/poindexter#243).
from oauth_client import (  # noqa: E402 — local module
    MCP_CLIENT_ID_KEY,
    MCP_CLIENT_SECRET_KEY,
    McpOAuthClient,
    oauth_client_from_pool,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("poindexter-mcp")

# Customer-facing env var names — POINDEXTER_*. Old GLADLABS_* names still
# accepted as fallback for users upgrading from the pre-rebrand release.
# #198: no hardcoded defaults. Every value must come from the environment;
# the MCP server fails loud on startup if something required is missing.


def _first_env(*names: str) -> str | None:
    """Return the first set env var in order, or None. Pure lookup — no exit.

    Validation happens in :func:`setup_runtime`, called by the stdio entry
    point AND by any other process that imports this module to mount the
    HTTP transport. Keeping module import side-effect-free (no
    ``sys.exit``) is what lets the worker (``cofounder_agent.main``)
    import ``mcp`` and call ``mcp.streamable_http_app()`` to expose
    these tools as a remote MCP server (Glad-Labs/poindexter#237).
    """
    for n in names:
        v = os.getenv(n)
        if v:
            return v
    return None


# Module globals — populated from env at import (lazy, no exit). Validated
# in setup_runtime(); read at call time inside individual tool functions.
API_URL: str | None = _first_env("POINDEXTER_API_URL", "GLADLABS_API_URL")
# POINDEXTER_API_TOKEN was removed in Phase 3 (#249) — worker auth uses
# OAuth JWTs minted via app_settings.mcp_oauth_client_*.
OLLAMA_URL: str | None = _first_env("OLLAMA_URL")
EMBED_MODEL = os.getenv("EMBED_MODEL", "nomic-embed-text")
LOCAL_DB_DSN: str | None = None  # Populated by setup_runtime()


# --- Tool error formatting helper (#259) -----------------------------------
# Anti-pattern being replaced: ``return f"X failed: {e}"`` swallowed the
# exception class and produced empty messages whenever ``str(e) == ""``
# (common with chained ``raise ... from None`` and some asyncpg / network
# errors). Every MCP tool now routes errors through ``_format_tool_error``
# so callers see the exception class, a correlation id, and the server logs
# carry the full traceback under that same id.
#
# Import is kept at module scope (not in setup_runtime) because the
# ``_format_tool_error`` symbol is referenced by tool functions defined
# at module scope below, which evaluate type hints / decorators at import
# time. The src/cofounder_agent path is injected here so the
# services.logger_config import resolves; both injections are no-ops if
# the directories don't exist (e.g. minimal CI shape).
import sys as _sys_boot
import uuid as _uuid  # noqa: E402
from pathlib import Path as _Path_boot

_repo_root_boot = _Path_boot(__file__).resolve().parents[1]
if str(_repo_root_boot) not in _sys_boot.path:
    _sys_boot.path.insert(0, str(_repo_root_boot))
_cofounder_root = _repo_root_boot / "src" / "cofounder_agent"
if _cofounder_root.is_dir() and str(_cofounder_root) not in _sys_boot.path:
    _sys_boot.path.insert(0, str(_cofounder_root))

try:  # pragma: no cover - import-shape only
    from poindexter.services.logger_config import get_logger as _get_logger

    _log = _get_logger(__name__)
except Exception:  # pragma: no cover - structlog/services optional
    _log = logging.getLogger(__name__)


def _format_tool_error(tool_name: str, e: Exception) -> str:
    """Return a user-visible error string and log the full traceback.

    The returned string always includes the exception class name and a short
    request id (``rid``); the server log carries the full traceback under the
    same id so an operator can grep for it. Use this in every MCP tool's
    ``except Exception`` block instead of ``f"... failed: {e}"``.
    """
    rid = _uuid.uuid4().hex[:8]
    _log.exception("[mcp-tool] %s failed [rid=%s]", tool_name, rid)
    return f"{tool_name} failed (rid={rid}): {type(e).__name__}: {e}"


def setup_runtime() -> None:
    """Validate required env + resolve DB DSN. Idempotent.

    Must be called before :data:`mcp` actually serves requests — i.e.
    before ``mcp.run()`` (stdio) or before mounting
    ``mcp.streamable_http_app()`` (HTTP). Raises ``RuntimeError`` if a
    required value is missing; callers are expected to surface that
    cleanly (operator-notify + exit for stdio, return 500 for HTTP).

    Auth note (#243, finalised in #249): MCP tools mint OAuth JWTs
    from app_settings (``mcp_oauth_client_id`` / ``mcp_oauth_client_secret``).
    ``POINDEXTER_API_TOKEN`` is no longer consulted — Phase 3 removed
    the static-Bearer fallback. Run ``poindexter auth migrate-mcp`` if
    the OAuth client hasn't been provisioned; the helper raises loudly
    on the first ``_api`` call with a pointer to the migration command.
    """
    global LOCAL_DB_DSN
    missing = []
    if not API_URL:
        missing.append("POINDEXTER_API_URL")
    if not OLLAMA_URL:
        missing.append("OLLAMA_URL")
    if missing:
        joined = ", ".join(missing)
        raise RuntimeError(
            f"MCP server missing required env vars: {joined}. "
            "For local dev the Claude desktop config exports these; "
            "for the worker-mounted HTTP transport, main.py wires them "
            "from app_settings before mounting (see issue #237)."
        )

    # POINDEXTER_API_TOKEN is no longer consulted (Phase 3 / #249).
    # The OAuth helper reads ``mcp_oauth_client_id`` /
    # ``mcp_oauth_client_secret`` from app_settings on the first
    # ``_api`` call and raises loudly with a pointer to
    # ``poindexter auth migrate-mcp`` if they're missing.

    if LOCAL_DB_DSN is None:
        # Route through the bootstrap resolver so
        # ~/.poindexter/bootstrap.toml works for the MCP server just like
        # it does for the brain daemon (#198).
        import sys as _sys_boot
        from pathlib import Path as _Path_boot

        _repo_root_boot = _Path_boot(__file__).resolve().parents[1]
        if str(_repo_root_boot) not in _sys_boot.path:
            _sys_boot.path.insert(0, str(_repo_root_boot))
        from poindexter.brain.bootstrap import require_database_url

        LOCAL_DB_DSN = require_database_url(source="mcp_server")

# Lazy-initialized connection pool and API clients
_pool: asyncpg.Pool | None = None
# Worker-API OAuth client. Built lazily on first call to ``_get_oauth``
# because we need the asyncpg pool already up to read credentials from
# app_settings (and we want to defer that until someone actually calls
# a tool that talks to the worker).
_oauth: McpOAuthClient | None = None
# SiteConfig — lazy-loaded on first topic-tool call (mirrors the
# ``_make_site_config`` helper in poindexter/cli/approval.py).
_site_config: Any = None
_site_config_loaded_at = 0.0
# The HTTP transport runs for weeks, so settings are re-read on this interval,
# the same one the worker uses.
_SITE_CONFIG_TTL_SECONDS = 60.0
# MemoryClient — lazy-initialized on first memory-tool call; owns its
# own asyncpg pool and httpx embed client.
_memory_client: Any = None


async def _get_pool() -> asyncpg.Pool:
    """Get or create the local pgvector connection pool."""
    global _pool
    if _pool is None:
        _pool = await asyncpg.create_pool(LOCAL_DB_DSN, min_size=1, max_size=3)
    return _pool



async def _get_oauth() -> McpOAuthClient:
    """Get or build the worker-API OAuth client.

    Resolution (Glad-Labs/poindexter#243, finalised in #249):

    1. ``app_settings.mcp_oauth_client_id`` + ``mcp_oauth_client_secret``
       → mints + caches a JWT against ``POST /token``.
    2. Otherwise raises loudly — run ``poindexter auth migrate-mcp`` to
       provision the OAuth client. The legacy static-Bearer fallback was
       removed in Phase 3 (#249).

    Re-uses the same asyncpg pool the rest of this module uses, so the
    credential read is one extra DB round-trip on first call.
    """
    global _oauth
    # Rebuild when there's no client yet OR the cached one came up without
    # usable credentials. The first ``_get_oauth`` call can land before this
    # process's env has a usable ``POINDEXTER_SECRET_KEY`` (e.g. the MCP
    # process was launched before bootstrap exported it), so the credential
    # read decrypts to "" and we'd otherwise cache a creds-less client for
    # the whole process lifetime — every worker-API call then fails with
    # "client_id/client_secret are required" and check_health shows a FALSE
    # "Worker: offline" until a manual restart (Glad-Labs/poindexter#243
    # follow-up). Rebuilding lets a later call self-heal once creds/env are
    # good. ``using_oauth`` is True only when both creds are non-empty.
    if _oauth is None or not _oauth.using_oauth:
        pool = await _get_pool()
        _oauth = await oauth_client_from_pool(
            pool,
            base_url=API_URL or "",
            client_id_key=MCP_CLIENT_ID_KEY,
            client_secret_key=MCP_CLIENT_SECRET_KEY,
            # Don't request a scope subset — let the client use its full
            # grant. The migration helper provisions ``api:read api:write``
            # by default; tighter scoping (e.g. mcp:read for a read-only
            # operator MCP variant) belongs in a follow-up.
            scopes=None,
        )
    return _oauth


async def _get_site_config() -> Any:
    """Get or build a SiteConfig loaded from app_settings.

    Re-read once it is older than ``_SITE_CONFIG_TTL_SECONDS``. A failed first
    load is retried on the next call; a failed re-read keeps the last good
    values.
    src/cofounder_agent is already on sys.path via the boot block above.
    """
    global _site_config, _site_config_loaded_at
    if _site_config is not None:
        if time.monotonic() - _site_config_loaded_at >= _SITE_CONFIG_TTL_SECONDS:
            await _site_config.reload(await _get_pool())
            _site_config_loaded_at = time.monotonic()
        return _site_config

    from poindexter.services.site_config import SiteConfig

    pool = await _get_pool()
    config = SiteConfig(pool=pool)
    try:
        await config.load(pool)
        loaded, reason = config.is_loaded, "app_settings could not be read"
    except Exception as exc:
        loaded, reason = False, f"{type(exc).__name__}: {exc}"
    if not loaded:
        # Usable, but every read returns the CODE default instead of the
        # operator's value, so say so and do not cache it.
        logger.warning(
            "SiteConfig load failed (%s) — this call uses BUILT-IN DEFAULTS "
            "for every app_settings read; the next call tries again.",
            reason,
        )
        return config
    _site_config, _site_config_loaded_at = config, time.monotonic()
    return _site_config


async def _get_memory_client() -> Any:
    """Get or lazily create a MemoryClient, reusing LOCAL_DB_DSN."""
    global _memory_client
    if _memory_client is None:
        from poindexter.memory.client import MemoryClient
        mc = MemoryClient(
            dsn=LOCAL_DB_DSN,
            ollama_url=OLLAMA_URL,
            embed_model=EMBED_MODEL,
        )
        await mc.connect()
        _memory_client = mc
    return _memory_client


mcp = MCPServer("Poindexter", instructions="""
Poindexter MCP server — your direct interface to the AI content pipeline.
Built by Glad Labs LLC. Use these tools to manage content, monitor the
system, and control operations.

SEMANTIC MEMORY: Use search_memory to recall prior decisions, context, and knowledge.
Search before asking the user — the answer may already be in memory.
""")


async def _api(
    method: str,
    path: str,
    data: dict | None = None,
    *,
    timeout: float = 15.0,
) -> dict:
    """Call the Poindexter worker API through the OAuth-aware client.

    Uses ``McpOAuthClient`` (mint + cache + 401 retry, with legacy
    static-Bearer fallback) so the MCP server gets the same auth surface
    as the CLI and brain — see Glad-Labs/poindexter#243. The function
    keeps its original error-flattening shape (``{"error": "..."}`` on
    failure) so existing tool callers don't need updates.

    ``timeout`` is the per-call httpx read timeout (seconds). It defaults
    to 15s — fast-fail is the right default so a genuinely hung endpoint
    surfaces quickly. Known-slow endpoints (e.g. the ~35s full static
    export, Glad-Labs/poindexter#657) pass a larger value so a slow-but-
    successful call isn't reported as a false failure.
    """
    try:
        oauth = await _get_oauth()
    except Exception as e:  # noqa: BLE001 — surfaced to caller as dict
        return {"error": f"oauth init failed: {type(e).__name__}: {str(e)[:200]}"}

    try:
        kwargs: dict[str, Any] = {"timeout": timeout}
        if data is not None:
            kwargs["json"] = data
        resp = await oauth.request(method, path, **kwargs)
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)[:200]}

    if resp.status_code // 100 != 2:
        # Mirror the previous urllib.HTTPError handling — try to surface
        # the structured error body, fall back to the status text.
        try:
            error_body = resp.json()
        except ValueError:
            return {"error": f"HTTP {resp.status_code}: {resp.text[:200]}"}
        return {"error": f"HTTP {resp.status_code}", **error_body}

    try:
        return resp.json()
    except ValueError:
        return {"error": f"non-JSON response: {resp.text[:200]}"}


def _api_error(result: dict) -> str:
    """One operator-facing error line from an ``_api`` failure result.

    ``_api`` flattens a failed response to ``{"error": "HTTP <code>", **body}``,
    so FastAPI's ``detail`` — where every route puts the actionable part —
    arrives as a SIBLING key. Printing only ``error`` reduces the whole thing
    to "HTTP 503" and throws the diagnosis away: "inline image #3 not found in
    draft body" (400), the near-duplicate remediation (409), and the render
    failure reason (503 — CUDA OOM, degraded server, GPU busy with a holder
    ETA; poindexter#1005) all live in ``detail``. The worker's own exception
    handler renames it to ``message``, so both are read.
    """
    error = result.get("error", "request failed")
    detail = result.get("detail") or result.get("message")
    return f"{error} — {detail}" if detail else str(error)


# ============================================================================
# CONTENT PIPELINE TOOLS
# ============================================================================

@mcp.tool()
async def create_post(topic: str, category: str = "technology", target_audience: str = "developers and founders", niche: str = "", force: bool = False) -> str:
    """Create a new blog post task in the content pipeline. The worker will generate it via AI.

    Args:
        niche: Niche slug this post belongs to (e.g. 'glad-labs', 'dev_diary'). Required to pass
               the publish allowlist gate — tasks with no niche are blocked at publish time.
        force: Bypass the semantic dedup guard. By default a topic too similar to an
               already-published post is refused (the pipeline returns 409) so the
               pipeline doesn't burn a run on a near-duplicate. Run find_similar_posts
               first if unsure; set force=True to create it anyway.
    """
    payload: dict = {
        "task_name": f"Blog post: {topic}",
        "topic": topic,
        "category": category,
        "target_audience": target_audience,
        "force": force,
    }
    if niche:
        payload["niche_slug"] = niche
    result = await _api("POST", "/api/tasks", payload)
    if "error" in result:
        # e.g. a near-duplicate refusal (HTTP 409) whose ``detail`` names the
        # colliding post and the force=true override — see _api_error.
        return f"Failed: {_api_error(result)}"
    return f"Task created: {result.get('task_id', '?')} — status: {result.get('status', '?')}"


@mcp.tool()
async def list_tasks(status: str = "all", limit: int = 10) -> str:
    """List content tasks, newest first, with status, quality score and title.

    ``status`` is one exact pipeline status, such as "awaiting_approval",
    "approved", "published" or "rejected_final", or "all". A status with no
    tasks answers with the ones that have some.
    """
    try:
        pool = await _get_pool()
        from poindexter.services import tasks_mcp
        rows = await tasks_mcp.list_tasks(pool, status=status, limit=limit)
        if not rows and status != "all":
            in_use = ", ".join(await tasks_mcp.statuses_in_use(pool))
            return f"No tasks with status '{status}'. Statuses in use: {in_use or 'none'}."
        if not rows:
            return "No tasks found."
        lines = [f"Tasks ({len(rows)}):"]
        for r in rows:
            tid = str(r["task_id"])
            tid_short = tid[:8] if len(tid) > 8 else tid
            qs = str(r["quality_score"]) if r["quality_score"] is not None else "-"
            title = (r.get("title") or r["topic"] or "?")[:70]
            # Self-heal-before-paging: ⚑ marks a draft QA flagged
            # (non-approvable but NOT discarded). Pull the per-rail reason with
            # the `poindexter pipeline qa <task>` CLI before deciding.
            flag = " ⚑" if r.get("qa_flagged") else ""
            lines.append(
                f"  {tid_short} | {r['status'] or '?':20s} | Q:{qs:5s} | {title}{flag}"
            )
        return "\n".join(lines)
    except Exception as e:
        return f"Error: {e}"


@mcp.tool()
async def approve_post(task_id: str) -> str:
    """Stage a content task for publishing — does NOT publish.

    Per the operator memory rule ``feedback_approve_does_not_mean_publish``:
    picking the best N from ``awaiting_approval`` is staging, not shipping.
    Status moves to ``approved`` after this call; the post stays off
    gladlabs.io until ``publish_post`` ships it. Use this when curating
    a batch of drafts. Use ``approve_and_publish_post`` when you've
    already reviewed and want to ship in a single call.
    """
    result = await _api("POST", f"/api/tasks/{task_id}/approve", {"approved": True})
    if result.get("error"):
        return f"Failed: {_api_error(result)}"
    return f"Status: {result.get('status', '?')}"


@mcp.tool()
async def approve_and_publish_post(task_id: str) -> str:
    """Approve and publish a content task in one step.

    Explicit opt-in to one-step publish. Use only when the task has
    already been reviewed and you want to skip the staging gate. The
    safer default is ``approve_post`` (stage) followed by
    ``publish_post`` (ship).
    """
    result = await _api(
        "POST",
        f"/api/tasks/{task_id}/approve",
        {"approved": True, "auto_publish": True},
    )
    if result.get("error"):
        return f"Failed: {_api_error(result)}"
    return f"Status: {result.get('status', '?')}"


@mcp.tool()
async def schedule_post(task_id: str, publish_at: str) -> str:
    """Approve a content task and queue it to publish at a given time.

    The third approval option beside ``approve_post`` (stage, never ship)
    and ``approve_and_publish_post`` (ship now): this stages the post AND
    assigns it a publish slot, so ``scheduled_publisher`` ships it within
    ~60s of the slot arriving. A slot in the past therefore publishes on
    the next tick rather than erroring.

    ``publish_at`` takes ISO 8601 (``2026-08-09T09:00:00-04:00``,
    ``2026-08-09 09:00``), ``"now"``, ``"tomorrow 9am"``, or
    ``"next monday 14:00"`` — the same parser ``poindexter schedule at``
    uses. Clock words resolve in the operator's timezone
    (``app_settings.operator_timezone``), so "tomorrow 9am" is 9am where
    the operator is; an ISO string carrying an explicit offset overrides
    that. An unparseable value is rejected before any state change, so the
    task is left untouched.

    Reports the slot the server COMMITTED, never the one requested. The
    approve itself commits before staging and slot assignment, so a
    staging or slot failure still returns HTTP 200 — with no slot. That
    case comes back as "Approved, but NOT scheduled — <reason>": the post
    is approved and sitting unqueued, and must not be read as success.
    """
    # No ``auto_publish`` key: the route 400s when it arrives alongside
    # ``publish_at`` by design ("ship now" and "ship Thursday" can't both be
    # true), and the request model already defaults it to False.
    result = await _api(
        "POST",
        f"/api/tasks/{task_id}/approve",
        {"approved": True, "publish_at": publish_at},
    )

    # Errors FIRST. A non-2xx body from utils/exception_handlers carries the
    # reason in ``message`` — the same key a 200 uses for "approved but not
    # scheduled" — so reading ``message`` before ``error`` would report a
    # rejected request as a partial success.
    if result.get("error"):
        detail = result.get("message") or result.get("detail") or ""
        return f"Error: {result['error']}{f' — {detail}' if detail else ''}"

    scheduled_for = result.get("scheduled_for")
    if scheduled_for:
        status = result.get("status", "approved")
        return f"Scheduled — publishes {scheduled_for} (task status: {status})"

    # 200 with no committed slot. The route's ``message`` is already a
    # complete sentence, so it renders verbatim — prefixing it here would
    # double-print the lede.
    return result.get("message") or (
        "Approved, but NOT scheduled — the server committed no slot and gave "
        "no reason. Check `poindexter schedule list` before assuming one exists."
    )


@mcp.tool()
async def reject_post(task_id: str, reason: str = "Rejected by reviewer") -> str:
    """Reject a content task. Provide a reason for feedback to the pipeline."""
    result = await _api("POST", f"/api/tasks/{task_id}/reject", data={
        "reason": reason,
        "feedback": reason,
        "allow_revisions": False,
    })
    if result.get("error"):
        return f"Not rejected: {_api_error(result)}"
    return f"Rejected: {result.get('status', '?')} — {reason}"


@mcp.tool()
async def unapprove_post(
    task_id: str, to: str = "awaiting_approval", feedback: str = "",
) -> str:
    """Revert an approved-but-not-yet-published task (undo an accidental approve).

    ``to`` is "awaiting_approval" (default — puts it back in the review
    queue, content unchanged), "rejected_retry", or "rejected_final".
    Feedback is required by the worker API when rejecting outright.
    """
    result = await _api("POST", f"/api/tasks/{task_id}/unapprove", data={
        "to": to,
        "feedback": feedback or None,
    })
    if result.get("error"):
        return f"Not reverted: {_api_error(result)}"
    return f"Reverted: {result.get('status', '?')}"


@mcp.tool()
async def publish_post(task_id: str) -> str:
    """Publish an approved content task to the configured site."""
    result = await _api("POST", f"/api/tasks/{task_id}/publish")
    if result.get("error"):
        return f"Failed: {_api_error(result)}"
    return f"Status: {result.get('status', '?')}"


@mcp.tool()
async def retitle_post(task_id: str, title: str) -> str:
    """Replace an awaiting_approval draft's title. Drafts only (enforced).

    Writes the canonical title publish reads first, re-derives the publish
    slug, and rewrites the URL baked into every live social draft. An approved
    task must be unapproved first (its posts row already carries the old
    title). The searchable-entity rule is advisory — warnings are reported and
    the retitle still applies.
    """
    if not (title or "").strip():
        return "Error: provide a non-blank `title`."
    result = await _api("POST", f"/api/tasks/{task_id}/retitle", {"title": title})
    if result.get("error"):
        return f"Error: {_api_error(result)}"
    warnings = result.get("warnings") or []
    suffix = f" (warnings: {'; '.join(warnings)})" if warnings else ""
    return f"{result.get('detail', 'retitled')}{suffix}"


@mcp.tool()
async def edit_post_body(
    task_id: str, find: str = "", replace: str = "", new_content: str = "",
) -> str:
    """Edit an awaiting_approval draft's body. Drafts only (NOT published posts).

    Provide ``find`` (+ optional ``replace``) for a surgical edit, OR
    ``new_content`` to overwrite the whole body. The anti-hallucination
    validator re-runs but is advisory — warnings are reported and the edit
    still applies (you are the human approval gate).

    Drafts-only is unguarded, not enforced: this writes
    pipeline_versions.content while the live site serves posts.content, so on a
    published post it reports success and changes nothing publicly visible.
    """
    if not new_content and not find:
        return (
            "Error: provide `find` (+ optional `replace`) for a surgical edit, "
            "or `new_content` to overwrite the body."
        )
    payload = (
        {"new_content": new_content} if new_content else {"find": find, "replace": replace}
    )
    result = await _api("POST", f"/api/tasks/{task_id}/edit-body", payload)
    if result.get("error"):
        return f"Error: {_api_error(result)}"
    warnings = result.get("warnings") or []
    suffix = f" (warnings: {'; '.join(warnings)})" if warnings else ""
    return f"{result.get('detail', 'edited')}{suffix}"


@mcp.tool()
async def replace_post_image(task_id: str, which: str, url: str) -> str:
    """Swap an image URL on a draft or a published post.

    ``which`` = ``featured`` or ``inline:N`` (1-based — the N-th inline <img>).

    ``featured`` works on PUBLISHED posts too: it updates
    posts.featured_image_url and triggers a full static-export rebuild.
    ``inline:N`` is draft-only — it edits pipeline_versions.content, which the
    live site never serves, so it reports success but changes nothing publicly
    visible on a published post.

    The published path does NOT bust the Vercel ISR cache, so the live page
    keeps serving the old image until the ``posts`` / ``post:<slug>`` tag is
    revalidated separately. The rebuild is slow enough to time out client-side;
    a timeout means it is still running, not that the edit failed.
    """
    result = await _api(
        "POST", f"/api/tasks/{task_id}/replace-image", {"which": which, "url": url},
    )
    if result.get("error"):
        return f"Error: {_api_error(result)}"
    return f"{result.get('detail', 'replaced')} → {result.get('new_url')}"


@mcp.tool()
async def regen_post_image(task_id: str, which: str, prompt: str) -> str:
    """Regenerate an image via the image capability and swap it in.

    ``which`` = ``featured`` or ``inline:N``. Honors the no-humans/no-hands +
    on-topic guardrails configured for image generation.

    Hands off to the same path as replace_post_image, so ``featured`` reaches
    PUBLISHED posts (updates posts.featured_image_url + rebuilds the static
    export) while ``inline:N`` stays draft-only and no-ops against the live
    site. The published path does not bust the ISR cache — the page serves the
    old image until the ``posts`` / ``post:<slug>`` tag is revalidated. Expect
    slow calls: a client timeout does not mean the edit failed.
    """
    result = await _api(
        "POST", f"/api/tasks/{task_id}/regen-image", {"which": which, "prompt": prompt},
    )
    if result.get("error"):
        return f"Error: {_api_error(result)}"
    return f"{result.get('detail', 'regenerated')} → {result.get('new_url')}"


@mcp.tool()
async def rebuild_images(task_id: str, allow_stock: bool = False) -> str:
    """Queue a rebuild of ALL images on an awaiting_approval draft.

    Enqueues the async ``image_rebuild`` pipeline and returns immediately
    with the queued rebuild task id: the worker re-plans every image
    (featured + inline) from the article text and regenerates — no prompts
    are typed, and the body text is untouched. The draft stays
    awaiting_approval throughout and refreshes in place when the job lands;
    approve it as usual once the rebuilt images look right.

    Prefers generated images: without ``allow_stock`` the rebuild task fails
    (changing nothing) if any slot would fall back to a Pexels stock photo.
    Re-planning is a fresh plan, not a 1-for-1 swap — the inline image count
    may change. Unlike the single-image tools, drafts-only is ENFORCED: any
    other status is refused loud.
    """
    result = await _api(
        "POST", f"/api/tasks/{task_id}/rebuild-images", {"allow_stock": allow_stock},
    )
    if result.get("error"):
        return f"Error: {_api_error(result)}"
    return result.get("detail") or f"image rebuild queued as task {result.get('task_id')}"


@mcp.tool()
async def remove_post_image(task_id: str, which: str) -> str:
    """Remove an image from a draft or a published post.

    ``which`` = ``featured`` or ``inline:N`` (1-based). Removing the featured
    image clears it to none (no auto-promote of an inline image); removing
    an inline image renumbers the rest naturally.

    ``featured`` reaches PUBLISHED posts — it also clears
    posts.featured_image_url and triggers a static-export rebuild, though it
    does NOT bust the Vercel ISR cache, so the live page keeps rendering the
    removed image until the ``posts`` / ``post:<slug>`` tag is revalidated
    separately. ``inline:N`` is draft-only and no-ops against the live site.
    """
    result = await _api("POST", f"/api/tasks/{task_id}/remove-image", {"which": which})
    if result.get("error"):
        return f"Error: {_api_error(result)}"
    return result.get("detail", "removed")


@mcp.tool()
async def add_post_image(
    task_id: str, after: str = "", section: str = "", prompt: str = "",
) -> str:
    """Generate a new image and insert it into a draft. Drafts only.

    Provide exactly one of ``after`` (``inline:N`` — insert right after that
    existing image) or ``section`` (an H2-H4 heading, fuzzy match) to
    position it. ``prompt`` is optional — without it, the prompt is derived
    from the target section's own heading text.

    Drafts-only is unguarded, not enforced: the new <img> lands in
    pipeline_versions.content, which the live site never serves, so this no-ops
    against a published post. There is no add-featured counterpart — use
    replace_post_image with ``featured``, which does reach published posts.
    """
    if bool(after) == bool(section):
        return "Error: provide exactly one of `after` (inline:N) or `section`."
    result = await _api(
        "POST", f"/api/tasks/{task_id}/add-image",
        {"after": after or None, "section": section or None, "prompt": prompt or None},
    )
    if result.get("error"):
        return f"Error: {_api_error(result)}"
    return f"{result.get('detail', 'added')} → {result.get('new_url')}"


@mcp.tool()
async def get_post_count() -> str:
    """Get the total number of published posts on the configured site."""
    try:
        from poindexter.modules.content.api import PostsService

        pool = await _get_pool()
        svc = PostsService(pool=pool)
        count = await svc.get_published_post_count()
        return f"Published posts: {count}"
    except Exception as e:
        return _format_tool_error("get_post_count", e)


# ============================================================================
# MONITORING TOOLS
# ============================================================================

def _classify_worker_health(result: dict) -> str:
    """Render the ``Worker:`` status fragment for :func:`check_health`.

    A failed *authenticated* probe must NOT masquerade as a downed worker.
    Before this, any ``{"error": ...}`` from ``_api`` (including an OAuth
    credential/401 error — exactly what happens when the MCP process came
    up before ``POINDEXTER_SECRET_KEY`` was usable) printed a flat
    ``Worker: offline``, which read as "the worker is down" when the real
    story was "we couldn't authenticate to ask" (Glad-Labs/poindexter#243).

    Now we distinguish:
      - auth / credential errors → ``unknown (auth: ...)`` (don't ask is not down)
      - any other error          → ``offline (...)``
      - success                  → ``running=..., processed=...``
    """
    if "error" in result:
        err = str(result.get("error", ""))
        low = err.lower()
        auth_markers = (
            "oauth", "client_id", "client_secret", "http 401", "http 403",
            "unauthorized", "forbidden", "token",
        )
        if any(m in low for m in auth_markers):
            return f"unknown (auth: {err[:120]})"
        return f"offline ({err[:120]})"
    te = result.get("components", {}).get("task_executor", {})
    return (
        f"running={te.get('running')}, processed={te.get('total_processed')}"
    )


async def _site_check() -> str:
    """One line on the public site named by ``app_settings.site_url``.

    It used to fetch ``localhost:3000`` unless a ``SITE_URL`` variable was set.
    On the operator stack that port is Grafana, so the tool answered "200 OK"
    whatever state the site was in.
    """
    site_url = str((await _get_site_config()).get("site_url", "") or "").strip()
    if not site_url:
        return "Site: not configured (set site_url)"
    try:
        # Cloudflare answers 403 to a library's default User-Agent.
        async with httpx.AsyncClient(
            timeout=10, follow_redirects=True, headers={"User-Agent": "poindexter-health"}
        ) as client:
            status = (await client.get(site_url)).status_code
    except Exception as e:  # noqa: BLE001 — a health line reports, it never raises
        return f"Site: DOWN ({site_url}: {type(e).__name__} {e})".rstrip()
    return f"Site: {status} OK ({site_url})" if status < 400 else f"Site: DOWN ({site_url}: HTTP {status})"


def _gpu_lines(csv: str) -> list[str]:
    """One line per card from ``nvidia-smi``'s csv, which prints one row each."""
    lines = []
    for row in csv.strip().splitlines():
        vals = [v.strip() for v in row.split(",")]
        if len(vals) == 5:
            name, util, temp, used, total = vals
            lines.append(f"GPU: {name}: {util}% util, {temp}C, {used}/{total} MiB VRAM")
    return lines or ["GPU: unavailable"]


@mcp.tool()
async def check_health() -> str:
    """Check the health of all Poindexter systems (site, API, worker, GPUs)."""
    checks = [await _site_check()]

    # API
    result = await _api("GET", "/api/health")
    checks.append(f"API: {result.get('status', result.get('error', '?'))}")

    # Posts
    posts = await _api("GET", "/api/posts?limit=1")
    checks.append(f"Posts: {posts.get('total', '?')}")

    # Worker — the same /api/health answer, read through the OAuth-aware client
    # so this diagnostic has the auth semantics of a real tool call.
    checks.append("Worker: " + _classify_worker_health(result))

    # GPU
    try:
        r = await asyncio.to_thread(
            subprocess.run,
            ["nvidia-smi", "--query-gpu=name,utilization.gpu,temperature.gpu,memory.used,memory.total",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5,
        )
        checks.extend(_gpu_lines(r.stdout))
    except Exception:  # noqa: BLE001 — no nvidia-smi on this machine
        checks.append("GPU: unavailable")

    return "\n".join(checks)


@mcp.tool()
async def get_budget() -> str:
    """Get today's and this month's spend, and the limits on it.

    The ``*_api_limit_usd`` values cap ``*_api_usd`` (paid model calls) only;
    electricity is reported but not capped.
    """
    try:
        pool = await _get_pool()
        from poindexter.services.cost_aggregation_service import get_spend_totals
        from poindexter.services.cost_guard import api_spend_limits
        site_config = await _get_site_config()
        totals = await get_spend_totals(pool, site_config=site_config)
        return json.dumps({**totals, **api_spend_limits(site_config)}, indent=2)
    except Exception as e:
        return f"Error: {e}"


# ============================================================================
# SETTINGS TOOLS
# ============================================================================

_MAX_SETTINGS_LISTED = 100
_MAX_SETTING_VALUE_CHARS = 200


def _strip_category_prefix(key: str) -> tuple[str, str | None]:
    """Strip an optional ``<category>/`` prefix from a settings key.

    ``list_settings`` renders rows as ``category/key`` (e.g.
    ``site/public_site_url``), so operators copy-paste that form into
    ``get_setting`` / ``set_setting``. The DB only stores the bare key,
    so we strip the prefix before lookup. The supplied prefix is
    returned alongside so callers can warn when it disagrees with the
    row's actual ``category`` column (Glad-Labs/poindexter#253).
    """
    if "/" not in key:
        return key, None
    cat, _, bare = key.partition("/")
    return bare, cat


@mcp.tool()
async def get_setting(key: str) -> str:
    """Get a configuration setting value from the database.

    Accepts either a bare ``key`` or the ``category/key`` form printed by
    :func:`list_settings`. If a category prefix is supplied but does not
    match the row's actual category, a warning is logged and the value
    is still returned (the supplied prefix is informational only).
    """
    try:
        pool = await _get_pool()
        bare_key, declared_category = _strip_category_prefix(key)
        from poindexter.services.admin_db import AdminDatabase
        setting = await AdminDatabase(pool).get_setting(bare_key)
        if not setting:
            return f"Setting '{key}' not found."
        if declared_category and declared_category != (setting.category or ""):
            logger.warning(
                "get_setting: supplied category prefix %r does not match "
                "row's actual category %r for key %r — proceeding anyway",
                declared_category, setting.category or "", bare_key,
            )
        return f"{setting.key} = {setting.value} (category: {setting.category or '?'})"
    except Exception as e:
        return f"Error: {e}"


@mcp.tool()
async def set_setting(key: str, value: str) -> str:
    """Update a configuration setting in the database.

    Accepts either a bare ``key`` or the ``category/key`` form printed by
    :func:`list_settings`. The category prefix is stripped before use; only
    the bare key is sent as the REST path parameter.

    Routes through ``PUT /api/settings/{key}`` so the service layer enforces
    read-only protection, secret handling, and cache invalidation.
    Respects the ``agent_permissions`` table; fails CLOSED — if the permission
    check errors, the write is blocked rather than passed through. poindexter#750.
    """
    bare_key, _declared_category = _strip_category_prefix(key)

    # Permission check — fail CLOSED: any exception blocks the write.
    # The previous `except Exception: pass` silently let writes through when
    # the agent_permissions query failed (poindexter#750).
    try:
        pool = await _get_pool()
        from poindexter.services.agent_permissions import check_write_permission, queue_for_approval
        allowed, requires_approval = await check_write_permission(
            pool, "mcp_server", "app_settings", "write"
        )
        if not allowed:
            if requires_approval:
                await queue_for_approval(
                    pool,
                    agent_name="mcp_server",
                    resource="app_settings",
                    action="write",
                    proposed_change={"key": bare_key, "value": value},
                    reason="MCP set_setting tool",
                )
                return f"Permission denied: change to {bare_key} queued for approval"
            return "Permission denied: mcp_server cannot write to app_settings"
    except Exception as e:
        return _format_tool_error("set_setting [permission_check]", e)

    # Route through the REST API — avoids bypassing read-only protection,
    # secret overwrite prevention, and settings-cache invalidation enforced
    # by the service layer.  poindexter#750.
    result = await _api("PUT", f"/api/settings/{bare_key}", {"value": value})
    if "error" in result:
        return f"Failed to update {bare_key}: {_api_error(result)}"
    return f"Updated: {bare_key} = {value}"


@mcp.tool()
async def list_settings(category: str = "", search: str = "") -> str:
    """Find configuration settings by category, by text, or both.

    There are thousands, so with no arguments this lists the categories and
    how many settings each holds.

    Args:
        category: One exact category name, such as "cost" or "identity".
        search: Text to look for in the key or description, ignoring case.

    Long values are shortened here; ``get_setting`` returns the whole value.
    """
    try:
        pool = await _get_pool()
        from poindexter.services.admin_db import AdminDatabase
        everything = await AdminDatabase(pool).get_all_settings()
        counts = Counter(s.category or "?" for s in everything)
        listing = "\n".join(f"  {name}: {n}" for name, n in counts.most_common())
        if not category and not search:
            return (
                f"{len(everything)} settings. Pass a category or a search text.\n"
                f"Categories:\n{listing}"
            )
        if category and category not in counts:
            return f"No category '{category}'. Categories:\n{listing}"
        needle = search.lower()
        settings = [
            s for s in everything
            if (not category or (s.category or "?") == category)
            and (needle in s.key.lower() or needle in (s.description or "").lower())
        ]
        if not settings:
            return f"No settings match '{search}'" + (f" in '{category}'." if category else ".")
        shown = settings[:_MAX_SETTINGS_LISTED]
        lines = [f"Settings ({len(settings)}):"]
        # Leftmost token is the bare key — see ``_strip_category_prefix``
        # for the phantom-key context (Glad-Labs/poindexter#253). Naive
        # copy-paste of the leftmost token into ``set_setting`` lands on
        # the canonical row.
        for s in shown:
            value = str(s.value)
            if len(value) > _MAX_SETTING_VALUE_CHARS:
                value = f"{value[:_MAX_SETTING_VALUE_CHARS]}… ({len(value)} characters)"
            lines.append(f"  {s.key} [{s.category or '?'}] = {value}")
        if len(settings) > len(shown):
            lines.append(f"  … {len(settings) - len(shown)} more; narrow it with search.")
        return "\n".join(lines)
    except Exception as e:
        return f"Error: {e}"


# ============================================================================
# SEMANTIC MEMORY TOOLS (pgvector)
# ============================================================================

# ``embeddings.source_table`` values. The singular names were documented here
# for months, so callers still send them.
_MEMORY_SOURCES = ("memory", "claude_sessions", "posts", "issues", "audit", "brain")
_MEMORY_SOURCE_ALIASES = {"post": "posts", "issue": "issues", "claude_session": "claude_sessions"}


@mcp.tool()
async def search_memory(
    query: str,
    top_k: int = 8,
    source_filter: str = "",
    min_similarity: float = 0.3,
    include_summaries: bool = True,
) -> str:
    """Search semantic memory (pgvector) using natural language.

    Searches all embedded content: memory files, past Claude sessions, blog posts,
    GitHub issues, audit events, and the brain's knowledge and decisions.
    Use this to recall prior decisions, find related content, or check what the system knows.

    Results below min_similarity are filtered out to reduce noise as the
    embedding count grows. The similarity score is shown per result so
    callers can gauge relevance.

    Args:
        query: Natural language search query (e.g. "cost tracking decisions", "ollama configuration")
        top_k: Number of results to return (default 8)
        source_filter: Optional, one of "memory", "claude_sessions", "posts", "issues", "audit", "brain"
        min_similarity: Minimum cosine similarity threshold (default 0.3). Results below this are dropped.
        include_summaries: If False, exclude collapsed-cluster summary rows from results
            (GH-81). Defaults to True — summaries preserve semantic signal from
            collapsed old embeddings and are usually what you want.
    """
    source_filter = _MEMORY_SOURCE_ALIASES.get(source_filter, source_filter)
    if source_filter and source_filter not in _MEMORY_SOURCES:
        return f"Unknown source_filter '{source_filter}'. Use one of: {', '.join(_MEMORY_SOURCES)}."
    try:
        # The worker runs the search, not this process: hybrid retrieval and
        # reranking need LlamaIndex and a cross-encoder, which this server's
        # venv does not carry. Searching in-process meant a different, weaker
        # ranking here than everywhere else.
        params = urllib.parse.urlencode({
            "q": query,
            "source_table": source_filter,
            "min_similarity": min_similarity,
            "limit": max(1, min(int(top_k), 50)),
            "include_summaries": str(bool(include_summaries)).lower(),
        })
        # The first search after a worker restart loads the reranker.
        result = await _api("GET", f"/api/memory/search?{params}", timeout=60.0)
        if "error" in result:
            return f"Memory search failed: {_api_error(result)}"
        hits = result.get("hits") or []
        if not hits:
            return f'No results for "{query}" above similarity threshold {min_similarity}.'

        lines = [f'Memory search: "{query}" ({len(hits)} results)\n']
        for i, hit in enumerate(hits, 1):
            meta = hit.get("metadata") or {}
            origin = meta.get("origin", hit.get("writer") or hit["source_table"])
            mtype = meta.get("type", meta.get("state", ""))
            # ``excerpt`` is the part of the chunk that matched; a worker that
            # predates it still sends the preview.
            preview = (hit.get("excerpt") or hit.get("text_preview") or "")[:200].replace("\n", " ")
            # A reranked hit's ``similarity`` is an unbounded logit; the
            # display score is the same ranking on a 0-1 scale.
            score = hit.get("display_similarity")
            if score is None:
                score = hit["similarity"]
            lines.append(
                f"{i}. [{score:.4f}] [{hit['source_table']}] {hit['source_id']}"
                + (f" (origin={origin}, type={mtype})" if mtype else f" (origin={origin})")
                + f"\n   {preview}"
            )
        return "\n".join(lines)
    except Exception as e:
        return _format_tool_error("Memory search", e)


@mcp.tool()
async def recall_decision(topic: str) -> str:
    """Search memory specifically for past decisions, feedback, and project context.

    Filters to memory-type embeddings only (Claude Code memory, OpenClaw memory, shared context).
    Best for: "why did we choose X", "what was decided about Y", "user preferences for Z".
    """
    return await search_memory(topic, top_k=5, source_filter="memory")


@mcp.tool()
async def find_similar_posts(topic: str, top_k: int = 5) -> str:
    """Find published blog posts similar to a topic. Use before creating new content to avoid duplicates.

    Filters to `source_table='posts'`. (Was `source_filter="post"` singular until
    2026-04-11 — that silently returned zero rows every call because the actual
    DB value is plural. Caught and fixed during shared-memory architecture work.)
    """
    return await search_memory(topic, top_k=top_k, source_filter="posts")


@mcp.tool()
async def store_memory(
    text: str,
    writer: str = "claude-code",
    source_id: str = "",
    tags: str = "",
    source_table: str = "memory",
) -> str:
    """Write a memory note directly into the shared pgvector store.

    Use this when an agent learns something worth recording DURING a session —
    a decision, a user preference, a non-obvious finding — and wants it to be
    immediately queryable from every other tool (Claude Code, OpenClaw, the
    worker's RAG context, the poindexter CLI). Skips the file-based flow
    entirely; the note is embedded and indexed before this function returns.

    The `writer` column added in migration 024 makes origin explicit, so two
    different tools writing to source_id="shared/decision_123.md" under
    different writers don't collide.

    Args:
        text: The full text to store. Usually 200-2000 chars. Will be embedded
              by nomic-embed-text (768 dim).
        writer: Origin label. Standard values: "claude-code", "openclaw",
                "worker", "user". New writers are fine — just stay consistent.
        source_id: Stable identifier for this memory entry. If empty, a
                   timestamp-based ID is generated. Use for dedup: calling
                   store_memory with the same source_id updates the existing
                   row in place rather than creating a duplicate.
        tags: Comma-separated tag list for metadata (e.g. "decision,pipeline,2026-q2").
        source_table: Top-level namespace. Default "memory" for notes; use
                      "audit" for sync-state events etc. Don't write to
                      "posts"/"issues" — those are managed by the auto-embed job.
    """
    try:
        text = (text or "").strip()
        if not text:
            return "store_memory failed: text is empty."
        if not writer:
            return "store_memory failed: writer is required (e.g. 'claude-code', 'openclaw', 'user')."

        tags_list = [t.strip() for t in tags.split(",") if t.strip()] if tags else None
        mc = await _get_memory_client()
        final_source_id = await mc.store(
            text=text,
            writer=writer,
            source_id=source_id or None,
            source_table=source_table,
            tags=tags_list,
            metadata={"stored_via": "mcp.store_memory"},
        )
        content_hash_value = hashlib.sha256(text.encode("utf-8")).hexdigest()
        return (
            f"Stored: [{source_table}/{writer}] {final_source_id}\n"
            f"  {len(text)} chars, 768-dim vector, content_hash={content_hash_value[:12]}...\n"
            f"  Queryable via search_memory immediately."
        )
    except Exception as e:
        return _format_tool_error("store_memory", e)


@mcp.tool()
async def memory_stats() -> str:
    """Get statistics about the semantic memory database — embedding counts by source type."""
    try:
        mc = await _get_memory_client()
        data = await mc.stats()
        by_source = data["by_source_table"]
        if not by_source:
            return "No embeddings in database."

        total = sum(v["count"] for v in by_source.values())
        lines = [f"Semantic Memory: {total} embeddings\n"]
        for key, info in sorted(by_source.items(), key=lambda x: -x[1]["count"]):
            oldest_str = info["oldest"].strftime("%Y-%m-%d") if info["oldest"] else "?"
            newest_str = info["newest"].strftime("%Y-%m-%d") if info["newest"] else "?"
            lines.append(
                f"  {key:15s} {info['count']:5d} vectors"
                f"  (oldest: {oldest_str}, newest: {newest_str})"
            )
        return "\n".join(lines)
    except Exception as e:
        return _format_tool_error("memory_stats", e)


# ============================================================================
# AUDIT LOG TOOLS
# ============================================================================

@mcp.tool()
async def get_audit_log(event_type: str = "", severity: str = "", limit: int = 20) -> str:
    """Query the pipeline audit log for recent events.

    Args:
        event_type: One exact event type, e.g. "qa_pass_completed", "finding", "job_run",
            "operator_paged". ``get_audit_summary`` lists the ones that occurred.
        severity: "info", "warning", "error" or "critical"
        limit: Number of events to return (default 20, max 100)
    """
    try:
        pool = await _get_pool()
        from poindexter.services.audit_log import AuditLogger
        rows = await AuditLogger(pool).query(
            event_type=event_type or None,
            severity=severity or None,
            limit=min(limit, 100),
        )

        if not rows:
            return "No audit log entries found."

        lines = [f"Audit log ({len(rows)} entries):\n"]
        for row in rows:
            ts = row["timestamp"].strftime("%m-%d %H:%M") if row["timestamp"] else "?"
            details = json.loads(row["details"]) if isinstance(row["details"], str) else (row["details"] or {})
            detail_str = json.dumps(details)[:120] if details else ""
            lines.append(
                f"  [{ts}] {row['severity']:8s} {row['event_type']:25s} "
                f"src={row['source'] or '?'} task={row['task_id'] or '-'}"
                + (f"\n           {detail_str}" if detail_str else "")
            )
        return "\n".join(lines)
    except Exception as e:
        return _format_tool_error("Audit log query", e)


@mcp.tool()
async def get_audit_summary(hours: int = 24) -> str:
    """Get a summary of audit log activity over the last N hours."""
    try:
        pool = await _get_pool()
        from poindexter.services.audit_log import query_summary
        rows = await query_summary(pool, hours=hours)

        if not rows:
            return f"No audit activity in the last {hours} hours."

        total = sum(row["count"] for row in rows)
        lines = [f"Audit summary (last {hours}h): {total} events\n"]
        for row in rows:
            lines.append(f"  {row['event_type']:30s} {row['severity']:8s} x{row['count']}")
        return "\n".join(lines)
    except Exception as e:
        return _format_tool_error("Audit summary", e)


@mcp.tool()
async def findings_list(
    kind: str = "",
    severity: str = "",
    hours: int = 168,
    pending_only: bool = False,
    limit: int = 30,
) -> str:
    """List quality-probe findings (audit_log event_type='finding') with each
    finding's resolved per-kind delivery policy and routed-vs-pending status.

    Findings are emitted by the brain's quality probes / jobs via
    ``utils.findings.emit_finding`` and routed to delivery channels by the
    ``findings_alert_router`` worker job, keyed on the
    ``findings.<kind>.delivery`` app_settings policy (auto_fix / github_issue /
    telegram / discord / log_only). This is the operator-triage surface for
    Glad-Labs/poindexter#461 — answers "what fired, how was it routed, and
    what's still waiting?".

    Status legend:
      routed   — already forwarded by the router (id <= route watermark)
      PENDING  — routable severity, not yet forwarded (awaiting delivery)
      log-only — info severity (never paged) or kind policy = log_only

    Args:
        kind: Filter by finding kind (e.g. "broken_external_link", "media_drift").
        severity: Filter by severity. "warn" and "warning" both match.
        hours: Look-back window in hours (default 168 = 7 days, max 720).
        pending_only: Only routable findings above the route watermark
            (i.e. still awaiting delivery).
        limit: Max rows to return (default 30, max 100).
    """
    try:
        pool = await _get_pool()
        from datetime import datetime as _dt

        from poindexter.services.findings_read import read_findings
        data = await read_findings(
            pool,
            kind=kind,
            severity=severity,
            hours=hours,
            pending_only=pending_only,
            limit=limit,
        )
        findings = data["findings"]
        watermark = data["watermark"]
        hours = data["hours"]

        if not findings:
            scope = "pending " if pending_only else ""
            return f"No {scope}findings in the last {hours}h."

        header = (
            f"Findings ({len(findings)}, last {hours}h"
            + (", pending only" if pending_only else "")
            + f"; route watermark id={watermark}):\n"
        )
        lines = [header]
        for f in findings:
            ts = _dt.fromisoformat(f["timestamp"]).strftime("%m-%d %H:%M") if f["timestamp"] else "?"
            lines.append(
                f"  [{ts}] {f['severity']:8s} {f['kind']:26s} → {f['delivery']:12s} [{f['status']}] "
                f"id={f['id']} src={f['source'] or '?'}"
                + (f"\n           {f['title'][:100]}" if f["title"] else "")
            )
        return "\n".join(lines)
    except Exception as e:
        return _format_tool_error("Findings list", e)


# ============================================================================
# STATIC EXPORT TOOLS
# ============================================================================

@mcp.tool()
async def rebuild_static_export() -> str:
    """Rebuild all static JSON files on CDN (posts, feed, sitemap, categories, authors).

    Triggers a full export of the headless CMS data to R2/S3 storage.
    Any frontend can consume these files without needing the API.
    """
    # A full rebuild is ~35s at current post volume (Glad-Labs/poindexter#657);
    # the default 15s read timeout fired before the 200 came back and the tool
    # reported a false "Export failed:" on a successful export. 120s gives the
    # worst case comfortable headroom without masking a truly hung worker.
    result = await _api("POST", "/api/export/rebuild", timeout=120.0)
    if "error" in result:
        return f"Export failed: {_api_error(result)}"
    posts = result.get("posts_exported", 0)
    errors = result.get("errors", [])
    status = "with errors" if errors else "successfully"
    return (
        f"Static export completed {status}.\n"
        f"  Posts: {posts}\n"
        f"  Categories: {result.get('categories_exported', 0)}\n"
        f"  Authors: {result.get('authors_exported', 0)}\n"
        f"  Total files: {result.get('total_files', 0)}\n"
        + (f"  Errors: {', '.join(errors)}\n" if errors else "")
    )


# ============================================================================
# BRAIN KNOWLEDGE TOOLS
# ============================================================================

@mcp.tool()
async def get_brain_knowledge(entity: str = "", attribute: str = "", limit: int = 20) -> str:
    """Query the brain's knowledge base (health probes, system state, learned facts).

    Args:
        entity: Filter by entity (e.g. "probe.db_ping", "probe.ollama_models")
        attribute: Filter by attribute (e.g. "health_status")
        limit: Max results
    """
    try:
        pool = await _get_pool()
        from poindexter.services.brain_knowledge_read import query_knowledge
        rows = await query_knowledge(pool, entity=entity, attribute=attribute, limit=limit)

        if not rows:
            return "No brain knowledge entries found."

        lines = [f"Brain knowledge ({len(rows)} entries):\n"]
        for row in rows:
            ts = row["updated_at"].strftime("%m-%d %H:%M") if row["updated_at"] else "?"
            val = str(row["value"])[:150] if row["value"] else ""
            lines.append(
                f"  [{ts}] {row['entity']}::{row['attribute']} "
                f"(confidence={row['confidence']:.1f})\n"
                f"    {val}"
            )
        return "\n".join(lines)
    except Exception as e:
        return _format_tool_error("Brain knowledge query", e)


# ============================================================================
# NICHE TOPIC-DISCOVERY TOOLS
# ============================================================================
# Mirror the ``poindexter topics ...`` CLI commands so an MCP client can drive
# the discover -> rank -> batch -> gate flow exposed by
# ``services.topic_batch_service.TopicBatchService``.


@mcp.tool()
async def topics_show_batch(niche: str) -> str:
    """Show the current open batch for a niche, sorted by effective_score."""
    try:
        pool = await _get_pool()
        from poindexter.services.niche_service import NicheService
        from poindexter.services.topic_batch_service import TopicBatchService
        n = await NicheService(pool).get_by_slug(niche)
        if not n:
            return f"unknown niche: {niche}"
        site_config = await _get_site_config()
        svc = TopicBatchService(pool, site_config=site_config)
        bid = await svc.get_open_batch_id(n.id)
        if bid is None:
            return f"No open batch for niche {niche}."
        view = await svc.show_batch(batch_id=bid)
        lines = [f"Batch {view.id} (status={view.status}, niche={niche})"]
        for c in view.candidates:
            marker = f"#{c.operator_rank}" if c.operator_rank else f"sys#{c.rank_in_batch}"
            lines.append(
                f"  {marker:6s} [{c.kind:8s}] eff={c.effective_score:5.1f} | {c.id} | {c.title}"
            )
        return "\n".join(lines)
    except Exception as e:
        return _format_tool_error("topics_show_batch", e)


@mcp.tool()
async def topics_rank_batch(batch_id: str, ordered_candidate_ids: list[str]) -> str:
    """Set operator ranking for a batch's candidates. Pass IDs in best-first order."""
    try:
        pool = await _get_pool()
        from poindexter.services.topic_batch_service import TopicBatchService
        site_config = await _get_site_config()
        await TopicBatchService(pool, site_config=site_config).rank_batch(
            batch_id=UUID(batch_id), ordered_candidate_ids=ordered_candidate_ids,
        )
        return f"Ranked {len(ordered_candidate_ids)} candidates in batch {batch_id}"
    except Exception as e:
        return _format_tool_error("topics_rank_batch", e)


@mcp.tool()
async def topics_edit_winner(batch_id: str, topic: str = "", angle: str = "") -> str:
    """Edit the title/angle of the rank-1 candidate before resolution."""
    if not topic and not angle:
        return "topics_edit_winner failed: provide topic and/or angle"
    try:
        pool = await _get_pool()
        from poindexter.services.topic_batch_service import TopicBatchService
        site_config = await _get_site_config()
        await TopicBatchService(pool, site_config=site_config).edit_winner(
            batch_id=UUID(batch_id),
            topic=topic or None,
            angle=angle or None,
        )
        return "Edited winner."
    except Exception as e:
        return _format_tool_error("topics_edit_winner", e)


@mcp.tool()
async def topics_resolve_batch(batch_id: str) -> str:
    """Resolve a batch — advance the rank-1 candidate into the content pipeline."""
    try:
        pool = await _get_pool()
        from poindexter.services.topic_batch_service import TopicBatchService
        site_config = await _get_site_config()
        await TopicBatchService(pool, site_config=site_config).resolve_batch(batch_id=UUID(batch_id))
        return f"Resolved {batch_id}"
    except Exception as e:
        return _format_tool_error("topics_resolve_batch", e)


@mcp.tool()
async def topics_reject_batch(batch_id: str, reason: str = "") -> str:
    """Reject a batch — discard candidates, allow a fresh sweep."""
    try:
        pool = await _get_pool()
        from poindexter.services.topic_batch_service import TopicBatchService
        site_config = await _get_site_config()
        await TopicBatchService(pool, site_config=site_config).reject_batch(batch_id=UUID(batch_id), reason=reason)
        return f"Rejected {batch_id}"
    except Exception as e:
        return _format_tool_error("topics_reject_batch", e)


# ============================================================================
# VOICE TOOLS (Half B — runtime brain-mode toggle + start_voice_call)
# ============================================================================
#
# The assistant calls `start_voice_call` when it wants to talk to Matt
# directly — typically when async chat is the wrong medium for the
# question (e.g. "I have a draft to review with you", "let's hop on a
# call", "talk to me about X", "demo this for me"). The tool optionally
# flips ``voice_agent_brain_mode`` so the next pipeline build picks
# the right brain (snappy ollama vs full Claude Code), then returns a
# tap-to-join URL the operator opens on phone or desktop.
#
# Defaults pulled from app_settings (NOT hardcoded here):
#   - voice_agent_public_join_url  → join URL ('voice' category)
#   - voice_agent_brain_mode       → effective brain after any flip
#
# Both keys are seeded by migration 20260506_220613.

# Mirrors _VALID_BRAIN_MODES in services/voice_agent_livekit.py. Kept
# duplicated here so the MCP server doesn't need to drag the pipecat
# dependency tree (livekit, kokoro, pipecat) onto the import path just
# to validate a two-string enum. If the list grows, promote both copies
# to a shared constants module.
_VALID_VOICE_BRAIN_MODES: tuple[str, ...] = ("ollama", "claude-code")


@mcp.tool()
async def start_voice_call(
    brain: str | None = None,
    note: str | None = None,
) -> str:
    """Hand the operator a tap-to-join voice call link.

    Use this when the conversation would go faster on a real call than
    over async chat — common triggers from the assistant side: "let's
    hop on a call", "I'd like to talk through this draft live",
    "I want to demo this for you", "easier if we just discuss it".

    The tool returns a join URL the operator clicks on their
    phone or desktop browser. The always-on ``voice-agent-livekit``
    container answers in the room when it is running. Voice is optional:
    while no join URL is configured, this returns an error saying so.

    Args:
        brain: Optional brain-mode flip applied BEFORE returning. Valid
            values: ``"ollama"`` (snappy local LLM, read-only Poindexter
            tools — good for "what's the post count" / status questions)
            or ``"claude-code"`` (Max-sub ``claude -p`` subprocess
            bridge — slower but full repo / MCP / edit access; use this
            for "let's pair on a bug", "review this draft with me", or
            anything where the voice agent needs to be Claude Code, not
            Emma). When ``None`` (default), the existing
            ``voice_agent_brain_mode`` setting is left as-is. The flip
            is persisted to ``app_settings`` so the always-on container
            picks it up on the next pipeline build — no restart needed.

        note: Optional one-line context the assistant wants the operator to see
            so they know why the call was initiated (e.g. "got a draft
            to review", "found a bug in the publish flow"). Echoed
            verbatim in the response and surfaced to the operator's
            client.

    Returns: a JSON string with ``join_url`` (clickable link),
        ``brain_mode`` (the effective mode after any flip), ``note``
        (echoed), and ``instructions`` (human-readable summary). Errors
        are returned as a JSON object with an ``error`` key — never a
        silent fallback (per ``feedback_no_silent_defaults``).
    """
    try:
        # Validate brain BEFORE touching the DB so a typo is rejected
        # without writing a half-applied state.
        if brain is not None:
            normalised = str(brain).strip().lower()
            if normalised not in _VALID_VOICE_BRAIN_MODES:
                return json.dumps({
                    "error": (
                        f"Invalid brain={brain!r}. "
                        f"Valid values: {', '.join(_VALID_VOICE_BRAIN_MODES)}."
                    ),
                    "valid_brains": list(_VALID_VOICE_BRAIN_MODES),
                })
            brain = normalised

        pool = await _get_pool()
        from poindexter.services.admin_db import AdminDatabase
        db = AdminDatabase(pool)

        # Optional brain flip — persist BEFORE we read back so the
        # response carries the just-flipped value, not whatever was
        # there before.
        if brain is not None:
            await db.set_setting(
                "voice_agent_brain_mode",
                brain,
                category="voice",
                description=(
                    "LLM stage the always-on voice agent uses "
                    "(written by start_voice_call MCP tool)."
                ),
            )

        # Read back the effective mode + the public join URL.
        brain_mode = (await db.get_setting_value("voice_agent_brain_mode")) or "ollama"
        brain_mode = str(brain_mode).strip().lower()
        join_url = str(await db.get_setting_value("voice_agent_public_join_url") or "").strip()

        if not join_url:
            # No silent fallback — fail loud so the operator notices and
            # seeds the migration / sets the value, instead of returning
            # a hardcoded URL that might not be reachable from their
            # network. (per feedback_no_silent_defaults)
            return json.dumps({
                "error": (
                    "Voice calls are not set up here: "
                    "voice_agent_public_join_url is unset. Once the voice "
                    "stack is running, set it with "
                    "`poindexter settings set voice_agent_public_join_url <url>`."
                ),
                "missing_setting": "voice_agent_public_join_url",
            })

        return json.dumps({
            "join_url": join_url,
            "brain_mode": brain_mode,
            "note": note,
            "instructions": (
                "Tap the join_url on your phone or click it on desktop "
                "to start the call. The voice agent answers if its "
                f"container is running ({brain_mode} brain). Allow microphone access "
                "when prompted; speak naturally."
            ),
        })
    except Exception as e:
        # _format_tool_error logs the traceback under a request id; the
        # JSON wrapper makes it parseable client-side without losing the
        # human-readable summary.
        return json.dumps({"error": _format_tool_error("start_voice_call", e)})


@mcp.tool()
async def list_social_drafts(
    post_id: str = "",
    task_id: str = "",
    status: str = "",
    limit: int = 50,
    offset: int = 0,
) -> str:
    """List social post drafts. Optionally filter by post_id, task_id, or status.

    Returns a capped page (limit 1-500, default 50) plus `total` and
    `status_counts` spanning the whole table — count from those, not from the
    returned `drafts` array, which is only the window. Live drafts
    (pending/scheduled/failed) always sort first, so the cap only ever hides
    posted/rejected history; page through it with `offset` when `total`
    exceeds what came back.

    Status `scheduled` means the draft is queued to post at its
    `scheduled_at` (UTC) — decided, awaiting its slot, not awaiting review.
    """
    params: list[str] = []
    if post_id:
        params.append(f"post_id={post_id}")
    if task_id:
        params.append(f"task_id={task_id}")
    if status:
        params.append(f"status={status}")
    params.append(f"limit={limit}")
    if offset:
        params.append(f"offset={offset}")
    path = f"/api/social/drafts?{'&'.join(params)}"
    result = await _api("GET", path)
    return json.dumps(result)


@mcp.tool()
async def approve_social_draft(draft_id: str) -> str:
    """Approve a social post draft — fires it to the platform via Postiz immediately."""
    result = await _api("POST", f"/api/social/drafts/{draft_id}/approve")
    return json.dumps(result)


@mcp.tool()
async def reject_social_draft(draft_id: str) -> str:
    """Reject a social post draft (terminal — no retry)."""
    result = await _api("POST", f"/api/social/drafts/{draft_id}/reject")
    return json.dumps(result)


@mcp.tool()
async def edit_social_draft(draft_id: str, content: str) -> str:
    """Edit the copy of a social post draft before approving it."""
    result = await _api("PATCH", f"/api/social/drafts/{draft_id}", {"content": content})
    return json.dumps(result)


@mcp.tool()
async def schedule_social_draft(
    draft_id: str, when: str, force: bool = False
) -> str:
    """Queue a social draft to post at a given time instead of immediately.

    `when` accepts 'tomorrow 9am', 'next monday 14:00', or ISO 8601
    ('2026-08-09 09:00'), interpreted in the operator's timezone.

    The promoted blog post does not need to be published yet — the publish
    gate is re-checked when the slot arrives, so a post that still isn't live
    holds its place rather than promoting a link that 404s.

    Refuses a time in the past unless `force=True` (which queues it for the
    next sweep, i.e. within a minute).
    """
    result = await _api(
        "POST",
        f"/api/social/drafts/{draft_id}/schedule",
        {"when": when, "force": force},
    )
    return json.dumps(result)


@mcp.tool()
async def unschedule_social_draft(draft_id: str) -> str:
    """Pull a scheduled social draft out of the queue, back to pending.

    "Not at that time" rather than "not at all" — use reject_social_draft to
    discard it outright.
    """
    result = await _api("POST", f"/api/social/drafts/{draft_id}/unschedule")
    return json.dumps(result)


@mcp.tool()
async def set_game_mode(action: str, hours: float = 0) -> str:
    """Claim the GPU for gaming for a bounded window, or release it early.

    The operator's PC is both the gaming rig and the inference server. Game
    mode parks the GPU containers, pauses pipeline GPU admission, and stops
    the Prefect flow claiming new content tasks — then expires on its own so a
    forgotten session cannot starve the pipeline indefinitely.

    This is the phone-side mirror of ``poindexter game``. One difference worth
    knowing: this process has no docker socket, so the parked containers are
    taken down by the brain's compose-drift cycle (within ~5 minutes) rather
    than instantly. GPU admission pauses immediately either way, and resident
    Ollama models are evicted over HTTP from here too.

    Args:
        action: "on", "off", or "status".
        hours: Window length for "on". 0 = use app_settings default (4h).
    """
    try:
        from poindexter.services import game_mode

        pool = await _get_pool()
        site_config = await _get_site_config()
        verb = (action or "").strip().lower()

        if verb == "status":
            status = await game_mode.status(pool, site_config)
        elif verb == "on":
            status = await game_mode.enable(
                pool, site_config, hours=hours if hours > 0 else None
            )
        elif verb == "off":
            status = await game_mode.disable(pool, site_config)
        else:
            return f"Unknown action {action!r} — expected 'on', 'off' or 'status'."

        payload = status.as_dict()
        if verb == "on":
            # Eviction is HTTP, so it works from here even without docker.
            from poindexter.services.llm_providers.ollama_unload import (
                ollama_base_urls,
                unload_loaded_ollama_models,
            )

            freed: list[str] = []
            for host in ollama_base_urls(site_config) or [""]:
                try:
                    freed.extend(
                        await unload_loaded_ollama_models(
                            site_config=site_config,
                            base_url_override=host,
                            confirm=True,
                        )
                    )
                except Exception as exc:  # noqa: BLE001 - reported, not swallowed
                    payload.setdefault("errors", []).append(
                        f"ollama {host or 'primary'}: {type(exc).__name__}"
                    )
            payload["ollama_evicted"] = freed
            payload["note"] = (
                "containers stop on the next brain cycle (~5 min); "
                "GPU admission is paused already"
            )
        return json.dumps(payload, indent=2)
    except ValueError as e:
        return f"Invalid game-mode request: {e}"
    except Exception as e:
        return _format_tool_error("Game mode", e)


def _stdio_main() -> None:
    """Entry point for the stdio transport (existing local clients).

    Validates env / DB DSN via setup_runtime; if anything's missing,
    surfaces it through the operator-notifier path that the original
    ``_require_env`` used to fire (Telegram → Discord → alerts.log)
    before exiting with a clear status.
    """
    try:
        setup_runtime()
    except RuntimeError as exc:
        import sys as _sys

        try:
            # src/cofounder_agent is on sys.path via the boot block above.
            from poindexter.brain.operator_notifier import notify_operator
            notify_operator(
                title="MCP server cannot start — missing required env var",
                detail=str(exc),
                source="mcp_server",
                severity="critical",
            )
        except Exception:  # noqa: BLE001 — notifier is best-effort
            # silent-ok: this is the alerting attempt on an already-fatal
            # path, and the failure is reported loudly one line below —
            # `print(f"FATAL: {exc}", stderr)` then `sys.exit(2)` run
            # unconditionally. Warning here would duplicate that with less
            # context, and the notifier itself is the thing that is broken.
            pass
        print(f"FATAL: {exc}", file=_sys.stderr)
        _sys.exit(2)

    mcp.run(transport="stdio")


if __name__ == "__main__":
    _stdio_main()
