"""
Health probes — exercise each service with real inputs to verify they work.

Unlike basic HTTP checks, these probes send actual requests and validate responses.
Each probe runs on its own schedule, tracked by last-run times that survive a
brain restart (see probe_schedule.py). Consecutive-failure counts and self-heal
cooldowns survive one too (see probe_failure_state.py).
Results are stored in brain_knowledge for trend analysis.

Standalone: only depends on asyncpg + urllib (no FastAPI imports).
"""

import asyncio
import inspect
import json
import logging
import os
import platform
import shutil
import time
import urllib.error
import urllib.request
from datetime import UTC
from typing import Any

from poindexter.brain import (
    cycle_stage,
    docker_utils,
    probe_failure_state,
    probe_schedule,
    probe_severity,
)
from poindexter.brain.docker_utils import localize_url, resolve_url
from poindexter.brain.secret_reader import read_app_setting as _read_app_setting

try:  # httpx is pinned in the brain image; guard for minimal dev envs.
    import httpx
except ImportError:  # pragma: no cover
    httpx = None  # type: ignore[assignment]

logger = logging.getLogger("brain.probes")


async def _maybe_await(value: Any) -> Any:
    """Await ``value`` when notify_fn returned a coroutine; pass through otherwise.

    brain's production ``notify`` (``brain_daemon.notify``) is async since #344,
    but legacy tests pass a sync ``MagicMock`` / lambda. Without this shim the
    async call site emits ``RuntimeWarning: coroutine 'notify' was never
    awaited`` and the probe-failure page silently dies. Mirrors the identical
    helper already shipped in business_probes / post_performance.
    """
    if inspect.isawaitable(value):
        return await value
    return value


def _is_missing_relation(exc: Exception) -> bool:
    """True only for a missing table/view (postgres: ``relation "x" does
    not exist``) — the benign not-bootstrapped-yet state. A missing
    *column* (``column "y" does not exist``) is schema drift in probe SQL
    and must fail loud, not be masked as bootstrap (2026-07-11 incident:
    two probes reported green for weeks on drifted column names).
    """
    message = str(exc)
    return 'relation "' in message and "does not exist" in message


# OpenTelemetry is optional — health probes work with or without it.
# When the opentelemetry SDK isn't installed, ``_tracer`` is a no-op
# implementation that matches the real API's ``start_as_current_span``
# contract. Same shape as src/cofounder_agent/poindexter/services/llm_providers/dispatcher.py
# so behavior stays uniform across the codebase.
try:
    from opentelemetry import trace as _otel_trace  # type: ignore[import-untyped]

    _tracer = _otel_trace.get_tracer("poindexter.brain.probes")
except ImportError:  # pragma: no cover - exercised in minimal dev envs
    from contextlib import contextmanager

    @contextmanager
    def _noop_span(_name: str, **_kwargs: Any):
        class _NoopSpan:
            def set_attribute(self, *_a: Any, **_k: Any) -> None:
                pass

            def record_exception(self, *_a: Any, **_k: Any) -> None:
                pass

            def set_status(self, *_a: Any, **_k: Any) -> None:
                pass

        yield _NoopSpan()

    class _NoopTracer:
        start_as_current_span = staticmethod(_noop_span)

    _tracer = _NoopTracer()  # type: ignore[assignment]

# Podcast staleness — the operator-tunable app_settings key and the default
# the probe falls back to. The default is DERIVED FROM OBSERVED CADENCE, not
# picked: podcasts are a side-effect of the canonical_blog graph, so they
# arrive in bursts. Measured over the 90 days to 2026-08-15 (media_assets,
# type='podcast', distinct production days):
#
#   median gap 2d · p95 gap 8.75d · largest NORMAL gap 9d
#
# The old hardcoded 7d therefore guaranteed recurring false alarms — 8d and
# 9d gaps are routine (2026-07-17→07-26, 2026-07-29→08-06). 14d clears that
# normal band with headroom while still catching a real outage: the one gap
# in the window that exceeded it (2026-06-04→06-19, 15d) was a genuine
# stall — 15 posts published, zero podcasts produced — and would have paged
# on its 15th day. Re-derive from the same query rather than nudging this
# number when the cadence changes.
PODCAST_STALE_DAYS_SETTING = "podcast_staleness_max_age_days"
PODCAST_STALE_DAYS_DEFAULT = 14.0

# cost_freshness — how long cost_logs may go without an inference row before
# the probe reports STALE. Derived from observed gaps, not picked: over the 90
# days to 2026-09-28 (cost_logs inference rows against brain_decisions), the
# longest inference gap while the brain was running was 10.0h (2026-08-16).
# Every longer gap had the brain silent for all but minutes of it — host or
# stack outages, 73.8h from 2026-07-20 and 47.5h from 2026-08-04 among them —
# and a brain that is down reports nothing either way. 24h clears the quiet
# band with room. Re-derive from the same two tables before moving it.
COST_FRESHNESS_MAX_AGE_SETTING = "cost_freshness_max_age_hours"
COST_FRESHNESS_MAX_AGE_DEFAULT = 24.0

# The approval-queue throttle's limit, read from the key the throttle itself
# reads (services/pipeline_throttle.is_queue_full). The brain can't import the
# worker's services (stdlib + asyncpg only), so the fallback the throttle uses
# when the row is missing is mirrored by value here, and
# test_brain_health_probes.py runs both on the same raw values so the two can't
# drift apart. 0 or below turns the throttle off.
MAX_APPROVAL_QUEUE_SETTING = "max_approval_queue"
MAX_APPROVAL_QUEUE_FALLBACK = 3

# Bootstrap defaults — overridden from app_settings on first probe run.
# localize_url rewrites `localhost` to `host.docker.internal` when running
# inside a container, so the same DB value works in both environments.
API_URL = localize_url(os.getenv("API_URL") or "http://localhost:8002")
LOCAL_OLLAMA = localize_url(os.getenv("OLLAMA_URL") or "http://localhost:11434")
# Second, vision/judge-pinned Ollama (the documented ":11434 all-GPU + :11435
# vision-pinned" layout). EMPTY BY DEFAULT and deliberately so — most installs
# run one instance, and a probe that alerts about an endpoint the operator
# never configured is noise. `probe_ollama_vision_models` reports
# `not_configured` while this is blank, which is a clean skip, not a failure.
VISION_OLLAMA = localize_url(os.getenv("OLLAMA_VISION_URL") or "")

# Cross-process GPU arbitration key. MUST stay in sync, BY VALUE, with
# ``services.gpu_scheduler.GPU_ADVISORY_LOCK_KEY`` (same int64). The brain runs
# in its own container (stdlib + asyncpg only) and cannot import the worker's
# gpu_scheduler, so the key is duplicated here rather than imported. The
# worker's GPUScheduler holds ``pg_advisory_lock(this key)`` on a dedicated
# connection for the whole of every GPU session (Ollama inference, image-gen
# gen, wan video render); the brain's writer-model probe takes the same lock
# NON-BLOCKINGLY (``pg_try_advisory_lock``) so it never loads the ~19GB writer
# into VRAM mid-render (would oversubscribe the 32GB card → image-gen CUDA-OOM →
# degraded video; observed 2026-06-21).
GPU_ADVISORY_LOCK_KEY: int = 7_777_777_777

# Holder self-identification. MUST stay in sync, BY VALUE, with
# ``services.gpu_scheduler._HOLDER_TAG_PREFIX`` and the tag shape
# ``<prefix>:<owner>:<phase>[:<task>]:pid<N>`` that ``_parse_holder_tag`` /
# ``parse_holder_tag_fields`` read back — duplicated for the same reason the
# key above is.
#
# Why the brain bothers: the worker stamps its advisory-lock connection so any
# process can name the holder (poindexter#1018), but the two probes below took
# the SAME lock from an unlabelled pooled connection. A brain-held lock
# therefore surfaced as "an untagged session" to the operator's 503 message
# and as a nameless holder on the console panel — a GPU that is demonstrably
# busy, held by nobody you can go look at. Tagging is the whole fix.
#
# Unlike the worker's dedicated connection, these run on a POOLED one, so the
# tag is set at lock time and restored at unlock: the name must describe the
# lock, not the connection that happens to be carrying it.
_HOLDER_TAG_PREFIX = "poindexter-gpu"


async def _gpu_lock_tag(conn, phase: str) -> str | None:
    """Stamp ``application_name`` for the life of a probe's GPU lock.

    Returns the previous value so the caller can restore it. Fail-soft: a
    failure here loses a label, and must never cost us the probe.
    """
    tag = f"{_HOLDER_TAG_PREFIX}:brain_probe:{phase}:pid{os.getpid()}"[:63]
    try:
        previous = await conn.fetchval("SHOW application_name")
        await conn.fetchval("SELECT set_config('application_name', $1, false)", tag)
        return previous or ""
    except Exception as exc:  # noqa: BLE001
        # silent-ok: labelling is observability — an unlabelled lock is the
        # old behaviour, not a new failure.
        logger.debug("[gpu_lock] application_name stamp failed: %s", exc)
        return None


async def _gpu_lock_untag(conn, previous: str | None) -> None:
    """Restore the connection's ``application_name`` before it returns to the pool."""
    if previous is None:
        return
    try:
        await conn.fetchval(
            "SELECT set_config('application_name', $1, false)", previous
        )
    except Exception as exc:  # noqa: BLE001
        # silent-ok: a stale label on a pooled connection is cosmetic; the
        # lock itself is already released by the caller's finally.
        logger.debug("[gpu_lock] application_name restore failed: %s", exc)
# Where Alertmanager is reachable from the brain. Used to decide whether the
# PROMETHEUS_COVERED suppression is safe (#304): if Alertmanager is down, the
# brain must NOT defer covered-probe alerts to it (that would be a double-blind).
ALERTMANAGER_URL = localize_url(
    os.getenv("ALERTMANAGER_URL") or "http://alertmanager:9093"
)

# Pristine env/import-time baselines. Re-resolution ALWAYS starts from these,
# never from the current globals: `resolve_url` falls back to `default` when
# neither the env var nor the DB has a value, so passing the live global would
# make a CLEARED setting sticky — the operator empties the row, the probe keeps
# the value it resolved an hour ago, and nothing says so.
_CONFIG_BASELINE = {
    "API_URL": API_URL,
    "LOCAL_OLLAMA": LOCAL_OLLAMA,
    "VISION_OLLAMA": VISION_OLLAMA,
    "ALERTMANAGER_URL": ALERTMANAGER_URL,
}


async def _sync_config_from_db(pool: Any) -> None:
    """Re-resolve URL/connection config from app_settings each probe cycle.

    Env vars take priority (Docker sets them correctly for the container
    network), DB values are the fallback for local dev where env vars may not
    be set.

    **This used to run exactly once per process** (`if _config_synced: return`),
    which made every URL here immune to an app_settings change until the daemon
    was restarted. On 2026-09-20 `ollama_vision_base_url` was set on prod and
    the vision probe kept reading an empty endpoint; the running process was
    already on the new code, so nothing about the deploy looked wrong. The
    re-read machinery was already there — it was called at the top of every
    cycle and returned immediately.

    Re-resolving costs four `resolve_url` calls per CYCLE_SECONDS (300s), which
    is nothing, and it makes these settings behave like every other one in the
    system (`reload_site_config` refreshes SiteConfig every 60s).

    Logging is on CHANGE only. Logging every cycle would add ~288 lines/day of
    "nothing happened"; logging never is what hid the original bug. A line here
    means a value actually moved, which is the only time anyone wants one.
    """
    global API_URL, LOCAL_OLLAMA, VISION_OLLAMA, ALERTMANAGER_URL
    before = (API_URL, LOCAL_OLLAMA, VISION_OLLAMA, ALERTMANAGER_URL)
    try:
        # URLs: shared resolver handles env-wins-over-DB + localize_url in one call.
        API_URL = await resolve_url(
            pool, "internal_api_base_url", "api_url",
            default=_CONFIG_BASELINE["API_URL"], env_var="API_URL",
        )
        LOCAL_OLLAMA = await resolve_url(
            pool, "ollama_base_url",
            default=_CONFIG_BASELINE["LOCAL_OLLAMA"], env_var="OLLAMA_URL",
        )
        VISION_OLLAMA = await resolve_url(
            pool, "ollama_vision_base_url",
            default=_CONFIG_BASELINE["VISION_OLLAMA"], env_var="OLLAMA_VISION_URL",
        )
        ALERTMANAGER_URL = await resolve_url(
            pool, "alertmanager_url",
            default=_CONFIG_BASELINE["ALERTMANAGER_URL"], env_var="ALERTMANAGER_URL",
        )
        after = (API_URL, LOCAL_OLLAMA, VISION_OLLAMA, ALERTMANAGER_URL)
        if after != before:
            # Name every URL, including the ones that resolve to EMPTY: a probe
            # silently reading a blank endpoint is indistinguishable in the log
            # from one that is working, which is the failure this file exists to
            # catch elsewhere. `(unset)` is a configuration state, not a fault.
            logger.info(
                "[PROBES] Config resolved: API=%s, Ollama=%s, VisionOllama=%s, "
                "Alertmanager=%s (env wins over DB; URLs localized; "
                "'(unset)' = probe inactive by configuration, not a fault)",
                API_URL,
                LOCAL_OLLAMA,
                VISION_OLLAMA or "(unset)",
                ALERTMANAGER_URL,
            )
    except Exception as e:
        logger.warning("[PROBES] Failed to sync config from DB, using env defaults: %s", e)

# Probe schedules (seconds between runs)
PROBE_SCHEDULES = {
    "db_ping": 300,            # 5 min
    "ollama_models": 300,      # 5 min
    "ollama_embedding": 300,   # 5 min — tests the embed endpoint specifically
    "quality_score": 1800,     # 30 min
    "content_gen": 1800,       # 30 min
    "research_service": 3600,  # 1 hour
    "image_search": 3600,      # 1 hour
    "grafana_datasources": 300,  # 5 min
    "grafana_dashboard_links": 1800,  # 30 min — a render that no-opped stays no-opped
    "public_site": 300,          # 5 min
    "disk_space": 3600,          # 1 hour
    "gpu_temperature": 300,      # 5 min — temp can spike fast under image-gen + LLM
    # P0 — pipeline health
    "stuck_tasks": 1800,         # 30 min
    "approval_queue": 3600,      # 1 hour
    "failed_task_spike": 3600,   # 1 hour
    "worker_error_rate": 300,    # 5 min — catches 100% failure rate fast
    # P1 — business continuity
    "publish_rate": 21600,       # 6 hours
    "cost_freshness": 3600,      # 1 hour
    "podcast_health": 21600,     # 6 hours
    "newsletter_health": 21600,  # 6 hours
    # P2 — quality & reliability
    "embeddings_freshness": 21600,  # 6 hours
    "r2_connectivity": 3600,        # 1 hour
    "traffic_anomaly": 21600,       # 6 hours
    "quality_trend": 21600,         # 6 hours
    "topic_quality": 21600,          # 6 hours
    "pipeline_throughput": 21600,    # 6 hours
    "cadence_slo": 3600,             # 1 hour — catch a cadence shortfall within hours, not days
}

def _is_due(probe_name: str) -> bool:
    """Check if a probe is due to run based on its schedule."""
    return probe_schedule.schedule.is_due(
        probe_name, PROBE_SCHEDULES.get(probe_name, 3600),
    )


async def _mark_run(pool, probe_name: str) -> None:
    """Mark a probe as having just run, in memory and in brain_knowledge."""
    await probe_schedule.schedule.mark_run(pool, probe_name)


# --- app_settings value coercion -------------------------------------------
# Shared by every probe that reads its thresholds from app_settings. The
# brain is stdlib + asyncpg only (no SettingsService / SiteConfig), so
# values arrive as raw text and an unparseable one must fall back to the
# probe's documented default rather than crash a monitoring cycle.


def _setting_bool(val: str | None, default: bool) -> bool:
    if val is None or val == "":
        return default
    return str(val).strip().lower() in ("1", "true", "yes", "on")


def _setting_float(val: str | None, default: float) -> float:
    if val is None or val == "":
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _setting_int(val: str | None, default: int) -> int:
    # Same parse as SiteConfig.get_int (int() of the raw text, the default on
    # anything else, "5.0" included), so a key the worker also reads through
    # SiteConfig resolves to the same number in the brain.
    if val is None or val == "":
        return default
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _http_json(url: str, method: str = "GET", data: dict | None = None,
               timeout: int = 15) -> tuple[bool, dict]:
    """Make an HTTP request and parse JSON response. Returns (ok, data_or_error)."""
    try:
        body = json.dumps(data).encode() if data else None
        req = urllib.request.Request(url, data=body, method=method)
        # Vercel's edge protection (BotID + bot-blocking ruleset) returns 403
        # for the default Python-urllib UA. Identify as the brain probe so the
        # public site treats us like any other infra check.
        req.add_header("User-Agent", "brain-probe")
        if body:
            req.add_header("Content-Type", "application/json")
        resp = urllib.request.urlopen(req, timeout=timeout)
        return True, json.loads(resp.read())
    except urllib.error.HTTPError as e:
        return False, {"error": f"HTTP {e.code}: {str(e.reason)[:100]}"}
    except Exception as e:
        return False, {"error": str(e)[:200]}


async def probe_db_ping(pool) -> dict:
    """Probe: SELECT 1 — verify DB is responsive and measure latency."""
    start = time.time()
    try:
        row = await pool.fetchrow("SELECT 1 AS ok")
        latency_ms = (time.time() - start) * 1000
        ok = row is not None and row["ok"] == 1
        return {
            "ok": ok,
            "latency_ms": round(latency_ms, 1),
            "detail": "responsive" if ok else "unexpected result",
        }
    except Exception as e:
        return {"ok": False, "latency_ms": -1, "detail": str(e)[:200]}


async def probe_ollama_models(_pool) -> dict:
    """Probe: List Ollama models — verify expected models are loaded."""
    ok, result = await asyncio.to_thread(_http_json, f"{LOCAL_OLLAMA}/api/tags", timeout=5)
    if not ok:
        return {"ok": False, "detail": f"Ollama unreachable: {result.get('error', 'unknown')}", "models": []}

    models = [m.get("name", "") for m in result.get("models", [])]
    # Check for at least one model present
    has_models = len(models) > 0
    return {
        "ok": has_models,
        "model_count": len(models),
        "models": models[:10],  # Cap for storage
        "detail": "models loaded" if has_models else "no models found",
    }


async def probe_ollama_vision_models(_pool) -> dict:
    """Probe: the SECOND, vision/judge-pinned Ollama (``ollama_vision_base_url``).

    ``probe_ollama_models`` only ever sees ``LOCAL_OLLAMA`` (:11434). An install
    that pins its judge to a second instance — the documented ":11434 all-GPU +
    :11435 vision-pinned" layout — was running the model that grades every
    article and every frame behind NO health probe at all: the endpoint could be
    down for days and nothing would say so.

    **Unconfigured is a skip, not a failure.** Most installs run one Ollama, and
    a probe that pages about an endpoint the operator never set up is noise that
    trains people to ignore probes. A blank setting returns ``ok: True`` with
    ``status='not_configured'`` — the same non-alerting shape
    ``probe_ollama_embedding`` uses for ``skipped_gpu_busy`` — and
    ``services/host_service_health`` omits the service entirely rather than
    rendering a permanently grey row on every single-instance install.

    **The model count is host-wide, not instance-specific.** ``/api/tags`` lists
    the on-disk model LIBRARY, which both instances share, so this reports the
    same count as ``probe_ollama_models`` — measured 13/13 on 2026-09-20 while
    ``/api/ps`` showed ``nomic-embed-text`` resident on :11434 and
    ``qwen3-vl:30b-a3b-instruct`` on :11435. That is fine for the question this
    probe asks ("is the endpoint serving?"), and it is why ``/api/ps`` is NOT
    used instead: an idle instance has unloaded its model and would report
    empty, which is healthy, not down.
    """
    if not VISION_OLLAMA:
        return {
            "ok": True,
            "status": "not_configured",
            "models": [],
            "detail": (
                "skipped — app_settings.ollama_vision_base_url is unset, so "
                "this install has no second Ollama to probe (not a fault)"
            ),
        }

    ok, result = await asyncio.to_thread(
        _http_json, f"{VISION_OLLAMA}/api/tags", timeout=5
    )
    if not ok:
        return {
            "ok": False,
            "status": "unreachable",
            "detail": f"Vision Ollama unreachable: {result.get('error', 'unknown')}",
            "models": [],
        }

    models = [m.get("name", "") for m in result.get("models", [])]
    return {
        "ok": len(models) > 0,
        "status": "ok" if models else "no_models",
        "model_count": len(models),
        "models": models[:10],
        "detail": "models loaded" if models else "no models found",
    }


async def probe_ollama_embedding(_pool) -> dict:
    """Probe: call /api/embed and validate the response contains a float vector.

    ``probe_ollama_models`` only checks ``/api/tags`` (model list). That misses
    the "chat works, embed refuses" failure mode: under GPU-heavy load Ollama
    can serve inference requests while the embedding endpoint backs up and refuses
    new connections. This probe exercises the actual embedding path so the brain
    detects RAG-grounding outages before the writer produces low-quality drafts.

    Uses ``nomic-embed-text`` — the model baked into the embeddings table schema.
    The model should be CPU-pinned (``num_gpu 0`` Modelfile) so it doesn't
    compete for VRAM with the writer or image-gen during inference.

    **Busy is not down.** This probe hits the SAME Ollama instance the
    pipeline drives with 200–300 s gemma-31B QA calls; with the writer, the
    vision model and image-gen resident, the embedder is evicted and the
    embed request queues behind the generation. Every ``timed out`` failure
    on 2026-08-22/23 (25 pages) sat inside such a hold, while the pipeline's
    own embeds never failed once — and the rule's remediation (restart
    Ollama) would have killed the very generation in flight. So, like
    ``probe_content_gen``, the probe first takes the cross-process GPU
    advisory lock NON-BLOCKINGLY: held → non-alerting ``skipped_gpu_busy``;
    free → the embed path is exercised for real, so a genuine embed outage
    is still caught the moment the GPU is idle.
    """
    model = "nomic-embed-text"

    def _call_embed() -> tuple[bool, dict]:
        return _http_json(
            f"{LOCAL_OLLAMA}/api/embed",
            method="POST",
            data={"model": model, "input": "ping"},
            timeout=30,  # CPU-only embedding may be slow on first call
        )

    async with _pool.acquire() as conn:
        acquired = bool(
            await conn.fetchval(
                "SELECT pg_try_advisory_lock($1)", GPU_ADVISORY_LOCK_KEY
            )
        )
        if not acquired:
            logger.info(
                "[ollama_embedding] GPU advisory lock (key=%d) is held — a "
                "pipeline generation or render is using Ollama; the embed "
                "request would queue behind it and time out. Deferred this "
                "cycle (NOT an embed outage).",
                GPU_ADVISORY_LOCK_KEY,
            )
            return {
                "ok": True,
                "status": "skipped_gpu_busy",
                "model": model,
                "detail": (
                    "skipped — GPU busy (advisory lock held by an active "
                    "pipeline generation or render); embed probe deferred to "
                    "the next cycle — not an embed outage"
                ),
            }
        previous_app_name = await _gpu_lock_tag(conn, "ollama_embedding")
        try:
            ok, result = await asyncio.to_thread(_call_embed)
        finally:
            await conn.execute(
                "SELECT pg_advisory_unlock($1)", GPU_ADVISORY_LOCK_KEY
            )
            await _gpu_lock_untag(conn, previous_app_name)
    if not ok:
        return {
            "ok": False,
            "model": model,
            "detail": f"Ollama embed endpoint failed: {result.get('error', 'unknown')}",
        }

    embeddings = result.get("embeddings", [])
    has_vector = (
        isinstance(embeddings, list)
        and len(embeddings) > 0
        and isinstance(embeddings[0], list)
        and len(embeddings[0]) > 0
    )
    dim = len(embeddings[0]) if has_vector else 0
    return {
        "ok": has_vector,
        "model": model,
        "vector_dim": dim,
        "detail": f"embed ok, dim={dim}" if has_vector else "no embeddings returned",
    }


async def probe_quality_score(pool) -> dict:
    """Probe: Score a known-good snippet — verify quality service returns sane scores."""
    # Check that quality scoring is functional by verifying recent scored tasks

    # The real check: can we reach the quality evaluation endpoint?
    # Since there's no standalone quality endpoint, we verify the API is healthy
    # and check that quality_service data exists in recent tasks
    try:
        row = await pool.fetchrow("""
            SELECT quality_score FROM pipeline_tasks_view
            WHERE quality_score IS NOT NULL
            ORDER BY updated_at DESC LIMIT 1
        """)
        if row:
            score = float(row["quality_score"])
            return {
                "ok": 50 <= score <= 100,
                "last_score": score,
                "detail": f"last quality score: {score:.0f}",
            }
        return {"ok": True, "detail": "no scored tasks yet (pipeline idle)"}
    except Exception as e:
        return {"ok": False, "detail": str(e)[:200]}


# Final safety literal for the content-gen probe — only used when neither
# app_settings nor /api/tags yields a usable model. gemma3:27b is the prod
# default writer (settings_defaults.pipeline_writer_model), so it's the most
# likely-installed fallback if every dynamic source comes up empty.
_CONTENT_GEN_FALLBACK_MODEL = "gemma3:27b"


def _strip_ollama_prefix(model: str) -> str:
    """Drop a leading ``ollama/`` or ``ollama_chat/`` LiteLLM routing prefix.

    LiteLLM stores the writer model with an ``ollama/`` provider prefix
    (e.g. ``ollama/gemma3:27b``), but Ollama's native ``/api/generate``
    404s on a prefixed name — it wants the bare tag. Strip it here so the
    probe queries the model Ollama actually knows about.
    """
    model = (model or "").strip()
    for prefix in ("ollama_chat/", "ollama/"):
        if model.startswith(prefix):
            return model[len(prefix):]
    return model


# Non-tag sentinels that must never reach /api/generate. 'auto' is the seeded
# default for default_ollama_model (settings_defaults) — a "let the system pick"
# marker, not a pulled Ollama tag.
_NON_TAG_SENTINELS = frozenset({"auto"})


def _is_local_ollama_tag(candidate: str) -> bool:
    """True when ``candidate`` (already ``ollama/``-stripped) is a bare Ollama
    tag the LOCAL ``/api/generate`` can serve.

    Rejects two shapes that make ``/api/generate`` 404:

    * **Cloud / remote models** — a residual ``/`` after the ``ollama/`` prefix
      is stripped signals a foreign LiteLLM provider prefix (``anthropic/…``,
      ``openai/…``, ``gemini/…``). Ollama runs local tags only. This is the
      2026-07-07 Sonnet-canary regression: ``pipeline_writer_model`` was flipped
      to ``anthropic/claude-sonnet-5`` and the probe 3x-paged POSTing that name
      to Ollama.
    * **Non-tag sentinels** — ``auto`` / empty are markers, not pulled tags.

    Dependency-free by design: the brain is a stdlib+asyncpg container and can't
    import LiteLLM's provider registry. The rare namespaced Ollama tag
    (``ollama/hf.co/…``) is conservatively treated as non-local and falls
    through to installed-model detection, which returns a real tag — so the
    fallthrough is self-correcting, never a hard failure.
    """
    c = (candidate or "").strip()
    if not c or c.lower() in _NON_TAG_SENTINELS:
        return False
    return "/" not in c


def _smallest_installed_generative_model() -> str:
    """Return the SMALLEST installed non-embedding model from ``/api/tags``
    (by reported ``size`` in bytes).

    The content-gen probe is a *local generation liveness* check, so its
    fallback model just needs to prove Ollama can emit a sentence — it must NOT
    cold-load a 40GB 70B behemoth (blows the probe's 30s timeout and triggers
    the VRAM oversubscription the GPU lock guards against). A ~2GB 3B model
    answers the liveness question in a fraction of the time and VRAM, so we pick
    the smallest generative tag rather than whatever ``/api/tags`` lists first.

    Best-effort, sync (called via ``asyncio.to_thread``): returns ``""`` if
    Ollama is unreachable or only embedding models are installed. Embedding
    models can't serve ``/api/generate`` (they 400/500), so names that look like
    embedders are skipped. A model whose payload omits ``size`` sorts last
    (treated as +inf), so a sized small model always wins; when no sizes are
    present it degrades to declaration order.
    """
    ok, result = _http_json(f"{LOCAL_OLLAMA}/api/tags", timeout=5)
    if not ok:
        return ""
    best_name = ""
    best_size: float | None = None
    for m in result.get("models", []):
        name = (m.get("name") or "").strip()
        if not name:
            continue
        lowered = name.lower()
        if "embed" in lowered or "bge" in lowered:
            continue
        size = m.get("size")
        size = float(size) if isinstance(size, (int, float)) else float("inf")
        if best_size is None or size < best_size:
            best_size = size
            best_name = name
    return best_name


async def _resolve_content_gen_model(pool) -> str:
    """Resolve the LOCAL Ollama model the content-gen probe should exercise.

    Resolution order (first *locally-servable* value wins):

    1. ``app_settings.pipeline_writer_model`` — the configured writer
       (``ollama/`` prefix stripped), **only if it is a local Ollama tag**.
       A cloud/remote writer (e.g. ``anthropic/claude-sonnet-5``) is skipped —
       the brain runs Ollama's local ``/api/generate``, which can't serve it.
    2. ``app_settings.default_ollama_model`` — same local-tag filter (its seeded
       default is the ``auto`` sentinel, which is skipped).
    3. The smallest installed non-embedding model from ``/api/tags`` (a light
       liveness pick — never the biggest model on disk).
    4. ``_CONTENT_GEN_FALLBACK_MODEL`` — a safe literal.

    The probe verifies *local Ollama generation health*, so it must always land
    on a tag Ollama actually has. When the writer is a cloud model the probe
    still exercises a real local model (steps 2-4) rather than false-paging; the
    cloud writer path is covered elsewhere (cost_guard / pipeline retries), not
    by this stdlib brain probe.

    Best-effort — never raises; a DB hiccup just falls through to the
    next source.
    """
    for key in ("pipeline_writer_model", "default_ollama_model"):
        try:
            raw = await pool.fetchval(
                "SELECT value FROM app_settings WHERE key = $1", key
            )
        except Exception as exc:
            logger.warning(
                "[content_gen] could not read %s from app_settings: %s", key, exc
            )
            raw = None
        model = _strip_ollama_prefix(str(raw) if raw is not None else "")
        if model and _is_local_ollama_tag(model):
            return model
        if model:
            logger.info(
                "[content_gen] %s=%r is not a local Ollama tag (cloud model or "
                "sentinel); falling through so the probe exercises local "
                "generation instead of 404ing on it.",
                key, model,
            )

    # No locally-servable setting resolved — ask Ollama what's actually installed.
    installed = await asyncio.to_thread(_smallest_installed_generative_model)
    if installed:
        return installed

    return _CONTENT_GEN_FALLBACK_MODEL


async def _probe_content_gen_inner(pool) -> dict:
    """Exercise the writer model (resolve + ``/api/generate``).

    Split out from ``probe_content_gen`` so the latter stays a thin GPU-lock
    wrapper. Runs ONLY while the caller holds the GPU advisory lock — it loads
    the ~19GB writer into VRAM, so it must never run concurrently with a render.
    """
    model = await _resolve_content_gen_model(pool)
    ok, result = await asyncio.to_thread(
        _http_json,
        f"{LOCAL_OLLAMA}/api/generate",
        method="POST",
        data={
            "model": model,
            "prompt": "Respond with exactly one sentence: What is FastAPI?",
            "stream": False,
            "options": {"num_predict": 50},
        },
        timeout=30,
    )

    if not ok:
        return {
            "ok": False,
            "model": model,
            "detail": (
                f"Ollama generate failed for model {model!r}: "
                f"{result.get('error', 'unknown')}"
            ),
        }

    response_text = result.get("response", "")
    has_content = len(response_text.strip()) > 10
    return {
        "ok": has_content,
        "model": model,
        "response_length": len(response_text),
        "detail": "generation working" if has_content else "empty response",
    }


async def probe_content_gen(pool) -> dict:
    """Probe: Check Ollama can generate text — 1-sentence test.

    GPU arbitration (2026-06-21): exercising the writer loads the ~19GB model
    into VRAM. Firing during a media render (wan + image-gen already near the 32GB
    ceiling) oversubscribes the GPU → image-gen CUDA-OOM → degraded video. The brain
    can't import ``services.gpu_scheduler`` (separate stdlib+asyncpg container),
    but it shares Postgres, so it takes the SAME cross-process GPU advisory lock
    NON-BLOCKINGLY: if a render/LLM job holds it, the probe SKIPS this cycle
    with a non-alerting status (NOT a writer-down failure — that would fire a
    false writer/Ollama page). Lock and unlock run on one pinned connection
    (advisory locks are session-scoped) and the release is in a ``finally`` so a
    crash can't leak the lock and wedge the worker's real GPU scheduler.

    Uses the DB-configured writer model (``pipeline_writer_model``, then
    ``default_ollama_model``) rather than a hardcoded tag, so the probe
    exercises a model that's actually installed. A hardcoded model that
    isn't pulled makes ``/api/generate`` 404 and the probe falsely
    reports content generation broken (#228 follow-up).
    """
    async with pool.acquire() as conn:
        acquired = bool(
            await conn.fetchval(
                "SELECT pg_try_advisory_lock($1)", GPU_ADVISORY_LOCK_KEY
            )
        )
        if not acquired:
            # A render or LLM job holds the GPU. The skip is observable (this
            # log line + the ``skipped_gpu_busy`` status persisted to
            # brain_knowledge) and non-alerting (ok=True), so monitoring is
            # never blinded and we never report the writer DOWN just because
            # the GPU is legitimately busy.
            logger.info(
                "[content_gen] GPU advisory lock (key=%d) is held — a media "
                "render or LLM job is using the GPU; skipping the writer-model "
                "probe this cycle to avoid loading the ~19GB writer into VRAM "
                "during contention (deferred, NOT a writer-down condition).",
                GPU_ADVISORY_LOCK_KEY,
            )
            return {
                "ok": True,
                "status": "skipped_gpu_busy",
                "detail": (
                    "skipped — GPU busy (advisory lock held by an active "
                    "render or LLM job); writer-model probe deferred to the "
                    "next cycle to avoid VRAM oversubscription"
                ),
            }
        previous_app_name = await _gpu_lock_tag(conn, "content_gen")
        try:
            return await _probe_content_gen_inner(pool)
        finally:
            await conn.execute(
                "SELECT pg_advisory_unlock($1)", GPU_ADVISORY_LOCK_KEY
            )
            await _gpu_lock_untag(conn, previous_app_name)


async def probe_research_service(pool) -> dict:
    """Probe: Verify research service endpoint responds."""
    api_reachable = True
    ok, result = await asyncio.to_thread(_http_json, f"{API_URL}/api/health", timeout=5)
    if not ok:
        # API unreachable is degraded, not a hard failure — the DB check still matters
        api_reachable = False

    # Check that published posts exist (research service uses these for internal links)
    try:
        row = await pool.fetchrow(
            "SELECT COUNT(*) as c FROM posts WHERE status = 'published'"
        )
        count = row["c"] if row else 0
        if not api_reachable:
            return {
                "ok": True,
                "status": "degraded",
                "published_posts": count,
                "detail": f"API unreachable (degraded) but DB has {count} posts for internal linking",
            }
        return {
            "ok": count > 0,
            "published_posts": count,
            "detail": f"{count} posts available for internal linking",
        }
    except Exception as e:
        return {"ok": False, "detail": str(e)[:200]}


PEXELS_KEY_SETTING = "pexels_api_key"
PEXELS_BASE_SETTING = "pexels_api_base"
PEXELS_DEFAULT_BASE = "https://api.pexels.com/v1"


def _check_pexels_search_sync(api_base: str, api_key: str) -> dict:
    """Sync helper: one real one-result Pexels search with the stored key."""
    if not api_base.startswith(("http://", "https://")):
        return {"ok": False, "detail": f"{PEXELS_BASE_SETTING} is not an http(s) URL, so Pexels was not asked"}
    req = urllib.request.Request(
        f"{api_base.rstrip('/')}/search?query=computer&per_page=1",
        headers={"Authorization": api_key, "User-Agent": "brain-probe"},
    )
    try:
        resp = urllib.request.urlopen(req, timeout=10)  # nosec B310 - scheme checked above
        photos = json.loads(resp.read()).get("photos") or []
    except urllib.error.HTTPError as e:
        hint = (
            f" - Pexels rejected the key in {PEXELS_KEY_SETTING}"
            if e.code in (401, 403) else ""
        )
        return {"ok": False, "detail": f"Pexels search answered HTTP {e.code}{hint}"}
    except Exception as e:
        return {"ok": False, "detail": f"Pexels search failed: {str(e)[:120]}"}
    if not photos:
        return {"ok": False, "detail": "Pexels search answered 200 with no photos for a common query"}
    return {"ok": True, "detail": "Pexels search returned a photo with the stored key"}


async def probe_image_search(pool) -> dict:
    """Probe: the stored Pexels key still gets a photo from a real search.

    Until 2026-12-22 this looked only for a ``PEXELS_API_KEY`` environment
    variable, which compose gives the worker and not the brain, never read the
    ``app_settings`` secret the pipeline uses, and returned ok on every
    branch. It reported "Pexels key not set" while the key was set, and a
    revoked key would have shown as healthy.

    The key is resolved the way the worker resolves it: the ``app_settings``
    secret, then the environment variable. Pexels is optional (stock photos
    behind generated images), so an install with no key passes and says the
    check was skipped. A key that is set has to work.
    """
    api_key = (
        (await _read_app_setting(pool, PEXELS_KEY_SETTING, "")).strip()
        or os.getenv(PEXELS_KEY_SETTING.upper(), "").strip()
    )
    if not api_key:
        # The reader returns "" for an empty row and for a failed decrypt
        # alike. Only the first is "not configured".
        try:
            stored = bool(await pool.fetchval(
                "SELECT COALESCE(value, '') <> '' FROM app_settings WHERE key = $1",
                PEXELS_KEY_SETTING,
            ))
        except Exception as e:
            return {"ok": False, "detail": f"could not read {PEXELS_KEY_SETTING}: {str(e)[:120]}"}
        if stored:
            return {
                "ok": False,
                "configured": True,
                "detail": (
                    f"{PEXELS_KEY_SETTING} holds a value the brain could not decrypt, "
                    "so Pexels was not asked"
                ),
            }
        return {
            "ok": True,
            "configured": False,
            "detail": (
                f"no Pexels key in app_settings ({PEXELS_KEY_SETTING}) or the brain's "
                "environment, so the search was not tried; Pexels is optional"
            ),
        }
    api_base = (
        await _read_app_setting(pool, PEXELS_BASE_SETTING, PEXELS_DEFAULT_BASE)
    ).strip() or PEXELS_DEFAULT_BASE
    result = await asyncio.to_thread(_check_pexels_search_sync, api_base, api_key)
    return {**result, "configured": True}


def _check_grafana_datasources_sync(grafana_url: str, grafana_user: str, grafana_pass: str) -> dict:
    """Sync helper: list Grafana datasources + health-check each. Called via
    asyncio.to_thread from the async probe so the loop doesn't block on
    several urllib.urlopen calls in series.
    """
    try:
        import base64
        auth = base64.b64encode(f"{grafana_user}:{grafana_pass}".encode()).decode()
        # List datasources
        req = urllib.request.Request(
            f"{grafana_url}/api/datasources",
            headers={"Authorization": f"Basic {auth}", "User-Agent": "brain-probe"},
        )
        resp = urllib.request.urlopen(req, timeout=10)
        datasources = json.loads(resp.read())

        # Health check each datasource
        broken = []
        for ds in datasources:
            uid = ds.get("uid", "")
            name = ds.get("name", "")
            try:
                hc_req = urllib.request.Request(
                    f"{grafana_url}/api/datasources/uid/{uid}/health",
                    headers={"Authorization": f"Basic {auth}", "User-Agent": "brain-probe"},
                )
                hc_resp = urllib.request.urlopen(hc_req, timeout=10)
                hc_data = json.loads(hc_resp.read())
                if hc_data.get("status") != "OK":
                    broken.append(f"{name}: {hc_data.get('message', 'unhealthy')}")
            except Exception as e:
                broken.append(f"{name}: {str(e)[:80]}")

        if broken:
            return {"ok": False, "detail": f"{len(broken)} datasource(s) broken: {'; '.join(broken[:3])}", "broken": broken}
        return {"ok": True, "detail": f"all {len(datasources)} datasources healthy"}
    except Exception as e:
        return {"ok": False, "detail": f"Grafana unreachable: {str(e)[:100]}"}


async def probe_grafana_datasources(_pool) -> dict:
    """Probe: Check all Grafana datasources can connect."""
    return await asyncio.to_thread(
        _check_grafana_datasources_sync,
        os.getenv("GRAFANA_URL", "http://localhost:3000"),
        os.getenv("GRAFANA_USER", "admin"),
        os.getenv("GRAFANA_PASSWORD", "admin"),
    )


# The token dashboards ship with where a link needs the host an operator's
# browser can reach. Grafana does not interpolate it: the container entrypoint
# rewrites each board into the directory Grafana provisions from.
DASHBOARD_HOST_PLACEHOLDER = "__POINDEXTER_SERVICE_HOST__"


def _check_grafana_dashboard_links_sync(
    grafana_url: str, grafana_user: str, grafana_pass: str
) -> dict:
    """Sync helper: read every dashboard Grafana SERVES and look for a
    cross-service link that still carries the unrendered host placeholder.

    Asks Grafana's API, not the rendered directory: the question is what an
    operator's click lands on, and that is whatever Grafana has loaded.
    """
    import base64

    auth = base64.b64encode(f"{grafana_user}:{grafana_pass}".encode()).decode()
    headers = {"Authorization": f"Basic {auth}", "User-Agent": "brain-probe"}

    if not grafana_url.startswith(("http://", "https://")):
        return {"ok": False, "detail": "GRAFANA_URL is not an http(s) URL, so Grafana was not asked"}

    def _get(path: str):
        req = urllib.request.Request(f"{grafana_url}{path}", headers=headers)
        resp = urllib.request.urlopen(req, timeout=10)  # nosec B310 - scheme checked above
        return json.loads(resp.read())

    try:
        boards = _get("/api/search?type=dash-db&limit=1000")
    except Exception as e:
        return {"ok": False, "detail": f"Grafana unreachable: {str(e)[:100]}"}
    if not boards:
        # Zero boards is not a clean result: nothing was checked.
        return {"ok": False, "detail": "Grafana serves no dashboards, so no link was checked"}

    unrendered: list[str] = []
    unread: list[str] = []
    for board in boards:
        uid = str(board.get("uid") or "")
        try:
            served = _get(f"/api/dashboards/uid/{uid}")
        except Exception as e:
            unread.append(f"{uid}: {str(e)[:60]}")
            continue
        if DASHBOARD_HOST_PLACEHOLDER in json.dumps(served.get("dashboard") or {}):
            unrendered.append(uid)

    if unrendered:
        return {
            "ok": False,
            "detail": (
                f"{len(unrendered)} of {len(boards)} dashboard(s) still carry "
                f"{DASHBOARD_HOST_PLACEHOLDER}, so their cross-service links go to a "
                f"dead hostname: {', '.join(sorted(unrendered)[:5])}. The Grafana "
                "entrypoint's render did not run; see docs/architecture/"
                "grafana-dashboard-links.md"
            ),
            "unrendered": sorted(unrendered),
        }
    if unread:
        return {
            "ok": False,
            "detail": f"{len(unread)} of {len(boards)} dashboard(s) could not be read: "
                      f"{'; '.join(unread[:3])}",
        }
    return {"ok": True, "detail": f"all {len(boards)} dashboards served with their links rendered"}


async def probe_grafana_dashboard_links(_pool) -> dict:
    """Probe: no dashboard Grafana serves still holds the host placeholder.

    A surviving placeholder means the entrypoint's render silently no-opped.
    Every board still loads and every panel still draws, so nothing else goes
    red while each cross-service link points at a hostname that does not
    exist. Until 2026-12-22 the only check for this lived in an operator
    shell script that no timer, job or session ran.
    """
    return await asyncio.to_thread(
        _check_grafana_dashboard_links_sync,
        os.getenv("GRAFANA_URL", "http://localhost:3000"),
        os.getenv("GRAFANA_USER", "admin"),
        os.getenv("GRAFANA_PASSWORD", "admin"),
    )


SITE_URL_SETTING = "site_url"
STORAGE_PROVIDER_SETTING = "storage_provider"


async def _public_site_target(pool) -> tuple[str, str]:
    """``(url, why_not)``: the site to check, or why there is nothing to check.

    The install's own ``app_settings.site_url`` wins; the ``SITE_URL`` env var
    is only a fallback for a database that cannot be read. Until 2026-12-23
    this probe read the env var alone, and the public compose file defaulted
    it to the author's site: every install polled ``www.gladlabs.io`` every
    five minutes, reported that site's post count as its own health, and
    restarted its own worker (the remediation below) whenever that site did
    not answer.

    An install on local storage has no remote site: the worker serves
    ``/site/`` itself, and the worker has its own check.
    """
    try:
        url = (await _read_app_setting(pool, SITE_URL_SETTING, "")).strip()
        provider = (await _read_app_setting(pool, STORAGE_PROVIDER_SETTING, "")).strip().lower()
    except Exception:  # noqa: BLE001 — fall back to the env var; an unreadable DB has its own probe
        url, provider = "", ""
    if not url:
        url = os.getenv("SITE_URL", "").strip()
    if not url:
        return "", "site_url is not set — no public site to check"
    if provider == "local":
        return "", "local storage: the worker serves the site and has its own check"
    return url.rstrip("/"), ""


async def probe_public_site(pool) -> dict:
    """Probe: Check the public site returns content (not just 200)."""
    try:
        site_url, why_not = await _public_site_target(pool)
        if not site_url:
            # Nothing to check is not a fault, and never a reason to restart
            # the worker.
            return {"ok": True, "detail": why_not, "self_heal": False}
        ok, data = await asyncio.to_thread(_http_json, f"{site_url}/api/posts?limit=1", timeout=10)
        if not ok:
            return {"ok": False, "detail": f"API unreachable: {data.get('error', 'unknown')}"}
        # Check that posts are actually returned
        items = data.get("items", [])
        total = data.get("total", 0)
        if total == 0 or (isinstance(items, list) and len(items) == 0):
            return {"ok": False, "detail": "Site returns 0 posts — DB connection may be broken"}
        return {"ok": True, "detail": f"{total} posts available", "sample": items[0].get("title", "")[:50] if items else ""}
    except Exception as e:
        return {"ok": False, "detail": f"Public site check failed: {str(e)[:100]}"}


# The host Recovery Agent URL + token — SHARED with mcp_http_probe and
# compose_drift_probe (same physical agent). Read here by
# ``_call_agent_recovery`` for host-side service restarts.
RECOVERY_URL_KEY = "mcp_http_probe_recovery_url"
RECOVERY_TOKEN_KEY = "mcp_http_probe_recovery_token"  # noqa: S105 — setting key, not a secret


async def probe_gpu_temperature(pool) -> dict:
    """Probe: alert when GPU core temperature crosses the operator-tuned
    threshold.

    Reads ``gpu_temperature_high_threshold_c`` from app_settings (default
    85 — see baseline seed). The 5-minute brain cycle samples the latest
    row in ``gpu_metrics``; any temperature above the threshold flips the
    probe to ``ok=False`` so the alert dispatcher pages on Telegram.

    The threshold setting was seeded by the 2026-02-07 baseline but had
    no probe consumer until #236 — operators tuning the row got no
    behavior change. Wired here so the setting becomes load-bearing.
    """
    try:
        row = await pool.fetchrow(
            "SELECT temperature, timestamp FROM gpu_metrics "
            "ORDER BY timestamp DESC LIMIT 1"
        )
        if row is None or row["temperature"] is None:
            # No GPU metrics yet (fresh install, no GPU exporter wired).
            # Return ok=True with a detail describing the absence so the
            # operator can debug — never a hard fail when GPU is simply
            # not present. The integer comparison below short-circuits.
            return {
                "ok": True,
                "detail": "no gpu_metrics rows yet — exporter not wired or no GPU",
            }
        # Freshness gate (#536): a live exporter that stopped WRITING leaves a
        # stale row with a normal temperature, so the threshold check below
        # would falsely report healthy. Distinguish "process alive" from
        # "writing fresh data" — a frozen feed means GPU monitoring is blind.
        stale_row = await pool.fetchrow(
            "SELECT value FROM app_settings "
            "WHERE key = 'gpu_metrics_staleness_threshold_minutes'"
        )
        try:
            stale_minutes = int(stale_row["value"]) if stale_row else 15
        except (TypeError, ValueError):
            stale_minutes = 15
        ts = row["timestamp"]
        if ts is not None and stale_minutes > 0:
            from datetime import datetime
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=UTC)
            age_min = (datetime.now(UTC) - ts).total_seconds() / 60.0
            if age_min > stale_minutes:
                return {
                    "ok": False,
                    "detail": (
                        f"GPU metrics STALE: newest gpu_metrics row is "
                        f"{age_min:.0f}min old (> {stale_minutes}min threshold). "
                        f"Exporter is likely alive but not writing — GPU "
                        f"monitoring is blind. Check the nvidia metrics exporter."
                    ),
                    "stale_minutes": round(age_min),
                    "threshold_minutes": stale_minutes,
                }
        threshold_row = await pool.fetchrow(
            "SELECT value FROM app_settings "
            "WHERE key = 'gpu_temperature_high_threshold_c'"
        )
        try:
            threshold_c = int(threshold_row["value"]) if threshold_row else 85
        except (TypeError, ValueError):
            threshold_c = 85
        try:
            temp_c = int(row["temperature"])
        except (TypeError, ValueError):
            return {
                "ok": True,
                "detail": f"gpu_metrics.temperature unparseable: {row['temperature']!r}",
            }
        if temp_c > threshold_c:
            return {
                "ok": False,
                "detail": (
                    f"GPU at {temp_c}C exceeds threshold "
                    f"{threshold_c}C (gpu_temperature_high_threshold_c). "
                    f"Most consumer NVIDIA cards throttle ~90C — check "
                    f"airflow / fan curve / current workload."
                ),
                "temperature_c": temp_c,
                "threshold_c": threshold_c,
            }
        return {
            "ok": True,
            "detail": f"GPU {temp_c}C / {threshold_c}C threshold",
            "temperature_c": temp_c,
            "threshold_c": threshold_c,
        }
    except Exception as e:
        return {"ok": False, "detail": f"gpu_temperature probe failed: {str(e)[:150]}"}


async def probe_disk_space(_pool) -> dict:
    """Probe: Alert if any drive drops below 10% free space."""
    try:
        warnings = []
        if platform.system() == "Windows":
            # Check all lettered drives
            for letter in "CDEFGH":
                drive = f"{letter}:\\"
                try:
                    usage = shutil.disk_usage(drive)
                    pct_free = (usage.free / usage.total) * 100
                    if pct_free < 10:
                        gb_free = usage.free / (1024 ** 3)
                        warnings.append(f"{drive} {pct_free:.1f}% free ({gb_free:.1f} GB)")
                except (FileNotFoundError, OSError):
                    # silent-ok: expected — this walks candidate drive
                    # letters C..H and most are absent on any given machine.
                    # An absent drive is simply not reported, which is the
                    # correct result, not a swallowed failure.
                    pass  # Drive doesn't exist
        else:
            # Linux/Mac — check root
            usage = shutil.disk_usage("/")
            pct_free = (usage.free / usage.total) * 100
            if pct_free < 10:
                gb_free = usage.free / (1024 ** 3)
                warnings.append(f"/ {pct_free:.1f}% free ({gb_free:.1f} GB)")

        if warnings:
            return {
                "ok": False,
                "low_drives": warnings,
                "detail": f"Low disk space: {', '.join(warnings)}",
            }
        return {"ok": True, "detail": "all drives above 10% free"}
    except Exception as e:
        return {"ok": False, "detail": f"disk check failed: {str(e)[:150]}"}


# ---------------------------------------------------------------------------
# P0 — Pipeline health probes
# ---------------------------------------------------------------------------


async def probe_stuck_tasks(pool) -> dict:
    """Probe: Detect tasks stuck in_progress for more than 4 hours."""
    try:
        rows = await pool.fetch("""
            SELECT task_id, topic, updated_at
            FROM pipeline_tasks_view
            WHERE status = 'in_progress'
              AND updated_at < NOW() - INTERVAL '4 hours'
            ORDER BY updated_at ASC LIMIT 5
        """)
        if rows:
            stuck = [f"{r['task_id'][:8]} ({r.get('topic', 'unknown')[:30]})" for r in rows]
            return {
                "ok": False,
                "stuck_count": len(rows),
                "stuck_tasks": stuck,
                "detail": f"{len(rows)} task(s) stuck in_progress > 4h: {', '.join(stuck[:3])}",
            }
        return {"ok": True, "detail": "no stuck tasks"}
    except Exception as e:
        return {"ok": False, "detail": str(e)[:200]}


async def probe_approval_queue(pool) -> dict:
    """Probe: Alert if approval queue backs up beyond threshold."""
    try:
        row = await pool.fetchrow("""
            SELECT COUNT(*) as c FROM pipeline_tasks_view
            WHERE status = 'awaiting_approval'
        """)
        count = row["c"] if row else 0
        threshold = 5
        return {
            "ok": count <= threshold,
            "queue_size": count,
            "threshold": threshold,
            "detail": f"{count} tasks awaiting approval" + (f" (exceeds {threshold})" if count > threshold else ""),
        }
    except Exception as e:
        return {"ok": False, "detail": str(e)[:200]}


async def probe_failed_task_spike(pool) -> dict:
    """Probe: Detect spike in task failures (24h vs 7d average)."""
    try:
        row = await pool.fetchrow("""
            SELECT
                (SELECT COUNT(*) FROM pipeline_tasks_view
                 WHERE status = 'failed' AND updated_at > NOW() - INTERVAL '24 hours') as recent_failures,
                (SELECT COUNT(*) FROM pipeline_tasks_view
                 WHERE status = 'failed' AND updated_at > NOW() - INTERVAL '7 days') as week_failures
        """)
        recent = row["recent_failures"] if row else 0
        week = row["week_failures"] if row else 0
        daily_avg = week / 7.0 if week > 0 else 0
        spike = recent > max(daily_avg * 2, 3)  # 2x average or 3+ failures
        return {
            "ok": not spike,
            "recent_24h": recent,
            "weekly_total": week,
            "daily_avg": round(daily_avg, 1),
            "detail": f"{recent} failures in 24h (avg {daily_avg:.1f}/day)" + (" — SPIKE" if spike else ""),
        }
    except Exception as e:
        return {"ok": False, "detail": str(e)[:200]}


WORKER_ERROR_MIN_FAILURES_KEY = "worker_error_rate_min_failures"
WORKER_ERROR_MIN_FAILURES_DEFAULT = 3


async def probe_worker_error_rate(pool) -> dict:
    """Probe: most pipeline runs in the trailing window failed.

    Catches the case where everything is up and healthy but the runs
    themselves fail. Reads the worker's ``/api/health``, whose
    ``task_executor`` block counts runs that reached an outcome over
    ``worker_error_rate_window_hours``.

    Until 2026-12-22 those counters were hardcoded to 0 (the in-process
    executor that kept them was deleted in the 2026-05-16 Prefect cutover),
    so this probe, the only thing that pages a failing pipeline, answered
    "No tasks processed yet" on every run for seven months.

    It fails when at least ``worker_error_rate_min_failures`` runs failed
    AND they are more than half of the runs that finished. The floor is why
    one failed task on a quiet day does not page: in the 150 days to
    2026-12-22 no day had more than two failures.

    Two different failures, two different responses. A worker that does not
    answer is restarted by this probe's self-heal. A failing majority is not:
    runs execute in Prefect flow subprocesses, so restarting the API worker
    would fix nothing and would repeat every cooldown until the window
    cleared. That verdict carries ``self_heal: False`` and only pages.
    """
    try:
        ok, data = await asyncio.to_thread(_http_json, f"{API_URL}/api/health")
        if not ok:
            return {"ok": False, "detail": f"Worker API unreachable: {data.get('error', 'unknown')}"}

        executor = data.get("components", {}).get("task_executor", {})
        if isinstance(executor, str):
            # executor might be "unavailable"
            return {"ok": False, "detail": f"Task executor: {executor}"}

        running = executor.get("running", False)
        if not running:
            return {"ok": False, "detail": "Task executor is not running"}

        total = executor.get("total_processed")
        errors = executor.get("error_count")
        window = executor.get("window_hours")
        if not isinstance(total, int) or not isinstance(errors, int) or not window:
            # Missing or null counters are "unknown", never "no failures":
            # an older worker, or one that could not read the task table.
            return {
                "ok": False,
                "self_heal": False,
                "detail": (
                    "worker /api/health reports no run counts "
                    f"(total_processed={total!r}, error_count={errors!r}, "
                    f"window_hours={window!r}), so the failure rate is unknown"
                ),
            }

        try:
            min_failures = int(
                await _read_app_setting(
                    pool, WORKER_ERROR_MIN_FAILURES_KEY, str(WORKER_ERROR_MIN_FAILURES_DEFAULT),
                )
            )
        except (TypeError, ValueError):
            min_failures = WORKER_ERROR_MIN_FAILURES_DEFAULT
        min_failures = max(1, min_failures)

        success = total - errors
        if total == 0:
            return {
                "ok": True, "success": 0, "errors": 0, "total": 0, "window_hours": window,
                "detail": f"no runs finished in the last {window}h",
            }

        error_rate = errors / total
        failing = errors >= min_failures and errors * 2 > total
        return {
            "ok": not failing,
            "self_heal": False,
            "error_rate": round(error_rate * 100, 1),
            "success": success,
            "errors": errors,
            "total": total,
            "window_hours": window,
            "detail": (
                f"{errors} of {total} runs failed in the last {window}h "
                f"({error_rate * 100:.0f}%)"
                + (" — most runs are failing" if failing else "")
            ),
        }
    except Exception as e:
        return {"ok": False, "detail": str(e)[:200]}


# ---------------------------------------------------------------------------
# P1 — Business continuity probes
# ---------------------------------------------------------------------------


async def probe_publish_rate(pool) -> dict:
    """Probe: Alert if no posts published in 3 days."""
    try:
        row = await pool.fetchrow("""
            SELECT COUNT(*) as c, MAX(published_at) as last_published
            FROM posts
            WHERE published_at > NOW() - INTERVAL '3 days' AND status = 'published'
        """)
        count = row["c"] if row else 0
        last = row["last_published"] if row else None
        if count == 0:
            return {
                "ok": False,
                "posts_3d": 0,
                "last_published": str(last) if last else "never",
                "detail": f"0 posts published in 3 days (last: {last or 'never'})",
            }
        return {
            "ok": True,
            "posts_3d": count,
            "last_published": str(last),
            "detail": f"{count} post(s) published in last 3 days",
        }
    except Exception as e:
        return {"ok": False, "detail": str(e)[:200]}


async def probe_cost_freshness(pool) -> dict:
    """Probe: has any LLM inference been cost-logged recently?

    Fails when ``cost_logs`` has had no inference row for
    ``cost_freshness_max_age_hours`` (default 24) and the approval-queue
    throttle doesn't explain it. Two different faults look like that:

    * the pipeline has stopped calling LLMs (no tasks, a wedged flow), or
    * it still calls them and the calls no longer reach ``cost_logs``, which
      leaves the spend gauges, the Cost dashboard and cost_guard's daily cap
      reading $0 of API spend.

    The brain reports this probe itself, at its own severity (``warning``, a
    Discord notice). It is not in ``PROMETHEUS_COVERING_RULES``: no Prometheus
    rule measures cost_logs freshness, and the spend-level rules it deferred
    to from 2026-04-19 to 2026-09-28 read low in exactly this condition, so
    for those five months a drought reached no one while Alertmanager was up.

    **Expected idle.** A full approval queue throttles the pipeline, so a
    drought then is back-pressure, not a fault: the probe passes with
    ``status='expected_idle'``. "Full" is the throttle's own test
    (``services/pipeline_throttle.is_queue_full``): at least
    ``max_approval_queue`` tasks awaiting approval, counted on the same view,
    and never when the limit is 0 or below (throttle off). This was a
    hardcoded 3 while the throttle read the setting (5 on prod, 100 by
    default), so on prod 3 or 4 waiting tasks turned a real drought into
    "approval queue full (3/3), pipeline throttled".

    Only inference rows count (``cost_type`` NULL or ``'inference'``). The
    electricity rows the brain writes every cycle would make any drought look
    fresh, which is what the old fallback query did: when its first query
    failed for any reason it re-read ``MAX(created_at)`` over every row. It
    was a shim for migration 0061 adding ``cost_type`` (2026-04-07); the
    column has been in ``0000_baseline`` since the 2026-05-08 squash, so any
    error now fails the probe with the real message.
    """
    try:
        rows = await pool.fetch(
            "SELECT key, value FROM app_settings WHERE key = ANY($1::text[])",
            [COST_FRESHNESS_MAX_AGE_SETTING, MAX_APPROVAL_QUEUE_SETTING],
        )
        settings = {r["key"]: r["value"] for r in rows}
        max_age_hours = _setting_float(
            settings.get(COST_FRESHNESS_MAX_AGE_SETTING),
            COST_FRESHNESS_MAX_AGE_DEFAULT,
        )
        queue_limit = _setting_int(
            settings.get(MAX_APPROVAL_QUEUE_SETTING), MAX_APPROVAL_QUEUE_FALLBACK,
        )

        row = await pool.fetchrow("""
            SELECT
                (SELECT MAX(created_at) FROM cost_logs
                  WHERE cost_type IS NULL OR cost_type = 'inference') AS last_inference,
                (SELECT COUNT(*) FROM content_tasks
                  WHERE status = 'awaiting_approval') AS approval_queue
        """)
        last = row["last_inference"] if row else None
        if last is None:
            return {
                "ok": True,
                "status": "no_inference_yet",
                "detail": "no inference rows in cost_logs yet (no LLM call logged)",
            }
        from datetime import datetime
        if last.tzinfo is None:
            last = last.replace(tzinfo=UTC)
        age_hours = (datetime.now(UTC) - last).total_seconds() / 3600
        approval_queue = int(row["approval_queue"] or 0)
        measured = {
            "age_hours": round(age_hours, 1),
            "max_age_hours": max_age_hours,
            "approval_queue": approval_queue,
            "approval_queue_limit": queue_limit,
        }
        if age_hours <= max_age_hours:
            return {
                "ok": True,
                **measured,
                "detail": (
                    f"inference costs last entry {age_hours:.1f}h ago "
                    f"(threshold {max_age_hours:g}h)"
                ),
            }
        if queue_limit > 0 and approval_queue >= queue_limit:
            return {
                "ok": True,  # back-pressure, not a fault
                "status": "expected_idle",
                **measured,
                "detail": (
                    f"inference idle {age_hours:.0f}h — approval queue full "
                    f"({approval_queue}/{queue_limit}), pipeline throttled"
                ),
            }
        queue = (
            f"{approval_queue}/{queue_limit}"
            if queue_limit > 0
            else f"{approval_queue}, throttle off"
        )
        return {
            "ok": False,
            **measured,
            "detail": (
                f"no inference cost-logged for {age_hours:.1f}h (threshold "
                f"{max_age_hours:g}h) — STALE. The approval queue ({queue}) "
                "is not throttling the pipeline, so either nothing is calling "
                "an LLM or the calls are not reaching cost_logs"
            ),
        }
    except Exception as e:
        if _is_missing_relation(e):
            return {"ok": True, "detail": "cost_logs / content_tasks not created yet"}
        return {"ok": False, "detail": str(e)[:200]}


async def probe_podcast_health(pool) -> dict:
    """Probe: Check podcast episodes are still being PRODUCED.

    Measures ``media_assets`` rows of ``type = 'podcast'`` — the actual
    output artefact, the same table the video / video_short surfaces are
    judged from.

    Why not pipeline_tasks (2026-08-15 false positive)
    --------------------------------------------------
    This probe used to count ``pipeline_tasks_view WHERE task_type =
    'podcast' OR topic ILIKE '%podcast%'``, which was wrong twice over:

    * Podcasts are a **side-effect of the canonical_blog graph** (the
      ``generate_media_scripts`` node), not dedicated ``task_type =
      'podcast'`` rows. Only 5 such task rows have ever existed against
      99 produced assets — the probe was watching a near-dead legacy
      signal that stops moving while production is perfectly healthy.
    * The ``topic ILIKE '%podcast%'`` clause swept in ordinary blog posts
      that merely *discuss* podcasting (3 of the 8 matched rows), so a
      post about podcasts read as podcast output.

    Result on 2026-08-15: FAIL "podcast last activity 8.0d ago — stale"
    (newest matched task 2026-08-07) while ``media_assets`` held a
    4-day-old episode. It cost 20 points of ``poindexter doctor`` health
    score for a healthy subsystem.

    ``created_at``, not ``updated_at``
    ----------------------------------
    ``updated_at`` is bumped long after production by the distribution
    and reconciliation jobs (``podcast_distribute`` stamps the R2 URL,
    ``media_reconciliation`` back-links post ids — 96 of 99 live rows
    carry an ``updated_at`` later than their ``created_at``). Keying on
    it would let a distribution touch impersonate fresh production and
    mask exactly the stall this probe exists to catch.

    Settings (DB-first per project rule; defaults in
    ``services/settings_defaults.py``):

    * ``podcast_staleness_max_age_days`` (default ``14``) — see
      ``PODCAST_STALE_DAYS_DEFAULT`` for how that number was derived.
    * ``podcast_pipeline_trigger_enabled`` — when the operator has turned
      the lane off, report ``disabled`` rather than paging forever about
      a feature that is off on purpose.
    """
    try:
        rows = await pool.fetch(
            "SELECT key, value FROM app_settings WHERE key = ANY($1::text[])",
            [PODCAST_STALE_DAYS_SETTING, "podcast_pipeline_trigger_enabled"],
        )
        settings = {r["key"]: r["value"] for r in rows}

        # A lane the operator has switched off is not a failure. Default
        # True: an install whose settings row hasn't seeded yet still gets
        # the check rather than silently opting out of it.
        if not _setting_bool(settings.get("podcast_pipeline_trigger_enabled"), True):
            return {
                "ok": True,
                "status": "disabled",
                "detail": (
                    "podcast lane disabled "
                    "(podcast_pipeline_trigger_enabled=false)"
                ),
            }

        max_age_days = _setting_float(
            settings.get(PODCAST_STALE_DAYS_SETTING), PODCAST_STALE_DAYS_DEFAULT
        )

        row = await pool.fetchrow("""
            SELECT COUNT(*) AS total,
                   MAX(created_at) AS last_created
            FROM media_assets
            WHERE type = 'podcast'
        """)
        total = row["total"] if row else 0
        if total == 0:
            return {
                "ok": True,
                "total_episodes": 0,
                "detail": "no podcast episodes produced yet (feature may not be active)",
            }

        last = row["last_created"]
        if not last:
            # COUNT > 0 with a NULL MAX(created_at) means rows exist whose
            # created_at was never populated — report it instead of
            # guessing, so the schema oddity is visible.
            return {
                "ok": False,
                "total_episodes": total,
                "detail": (
                    f"{total} podcast episode(s) but none carry a created_at "
                    "timestamp — cannot judge freshness"
                ),
            }

        from datetime import datetime
        if last.tzinfo is None:
            last = last.replace(tzinfo=UTC)
        age_days = (datetime.now(UTC) - last).total_seconds() / 86400
        stale = age_days > max_age_days
        return {
            "ok": not stale,
            "total_episodes": total,
            "last_episode_days": round(age_days, 1),
            "max_age_days": max_age_days,
            "detail": (
                f"{total} podcast episode(s), newest {age_days:.1f}d ago"
                + (
                    f" — STALE (>{max_age_days:g}d)"
                    if stale
                    else f" (threshold {max_age_days:g}d)"
                )
            ),
        }
    except Exception as e:
        if _is_missing_relation(e):
            return {"ok": True, "detail": "media_assets table not created yet"}
        return {"ok": False, "detail": str(e)[:200]}


async def probe_newsletter_health(pool) -> dict:
    """Probe: Check newsletter delivery is working if subscribers exist."""
    try:
        # Check subscriber count — same active-subscriber predicate as
        # newsletter_service._get_active_subscribers (the send path).
        sub_row = await pool.fetchrow("""
            SELECT COUNT(*) as c FROM newsletter_subscribers
            WHERE unsubscribed_at IS NULL AND verified = TRUE
        """)
        subs = sub_row["c"] if sub_row else 0
        if subs == 0:
            return {"ok": True, "subscribers": 0, "detail": "no verified subscribers yet"}

        # Check last send
        send_row = await pool.fetchrow("""
            SELECT MAX(sent_at) as last_sent FROM campaign_email_logs
        """)
        if not send_row or not send_row["last_sent"]:
            return {
                "ok": False,
                "subscribers": subs,
                "detail": f"{subs} subscribers but no sends recorded — check newsletter service",
            }
        from datetime import datetime
        last = send_row["last_sent"]
        if last.tzinfo is None:
            last = last.replace(tzinfo=UTC)
        age_days = (datetime.now(UTC) - last).total_seconds() / 86400
        stale = age_days > 7
        return {
            "ok": not stale,
            "subscribers": subs,
            "last_send_days": round(age_days, 1),
            "detail": f"{subs} subs, last send {age_days:.1f}d ago" + (" — overdue" if stale else ""),
        }
    except Exception as e:
        if _is_missing_relation(e):
            return {"ok": True, "detail": "newsletter tables not created yet"}
        return {"ok": False, "detail": str(e)[:200]}


# ---------------------------------------------------------------------------
# P2 — Quality & reliability probes
# ---------------------------------------------------------------------------


async def probe_embeddings_freshness(pool) -> dict:
    """Probe: Check embeddings are up to date with published posts.

    ``embedded_posts`` counts PUBLISHED posts that have an embedding. Until
    2026-12-22 it counted every post with one, whatever its status, against
    the number published: six embedded rejected and archived posts made the
    result read "238/232" and would have hidden six missing published posts
    on top of the three the buffer allows.
    """
    try:
        row = await pool.fetchrow("""
            SELECT
                (SELECT COUNT(*) FROM posts WHERE status = 'published') as total_posts,
                (SELECT COUNT(*) FROM posts
                  WHERE status = 'published'
                    AND EXISTS (
                        SELECT 1 FROM embeddings
                         WHERE source_table = 'posts' AND source_id = posts.id::text
                    )) as embedded_posts,
                (SELECT MAX(created_at) FROM embeddings) as last_embedding
        """)
        total = row["total_posts"] if row else 0
        embedded = row["embedded_posts"] if row else 0
        last = row["last_embedding"]
        gap = total - embedded
        stale = gap > 3  # Allow small buffer
        detail = f"{embedded}/{total} posts embedded"
        if last:
            from datetime import datetime
            if last.tzinfo is None:
                last = last.replace(tzinfo=UTC)
            age_hours = (datetime.now(UTC) - last).total_seconds() / 3600
            detail += f", last {age_hours:.0f}h ago"
        if stale:
            detail += f" — {gap} posts missing embeddings"
        return {
            "ok": not stale,
            "total_posts": total,
            "embedded_posts": embedded,
            "gap": gap,
            "detail": detail,
        }
    except Exception as e:
        if _is_missing_relation(e):
            return {"ok": True, "detail": "embeddings table not created yet"}
        return {"ok": False, "detail": str(e)[:200]}


def _check_r2_sync(r2_url: str) -> dict:
    """Sync helper: GET-with-Range to verify R2 CDN reachability. Called via
    asyncio.to_thread from the async probe so the urllib call doesn't
    block the event loop."""
    try:
        # Use GET with Range header to minimize data transfer (R2 blocks HEAD)
        req = urllib.request.Request(
            f"{r2_url}/podcast/feed.xml",
            headers={"User-Agent": "brain-probe"},
        )
        req.add_header("Range", "bytes=0-64")
        resp = urllib.request.urlopen(req, timeout=10)
        ok = resp.status in (200, 206)
        return {
            "ok": ok,
            "status_code": resp.status,
            "detail": f"R2 CDN reachable (HTTP {resp.status})",
        }
    except urllib.error.HTTPError as e:
        # 404 is OK — means R2 is reachable, feed just doesn't exist yet
        # 403 with GET likely means the file doesn't exist on public bucket
        if e.code in (404, 403):
            return {"ok": True, "status_code": e.code, "detail": f"R2 CDN reachable (feed.xml: HTTP {e.code})"}
        return {"ok": False, "status_code": e.code, "detail": f"R2 CDN error: HTTP {e.code}"}
    except Exception as e:
        return {"ok": False, "detail": f"R2 CDN unreachable: {str(e)[:100]}"}


async def probe_r2_connectivity(pool) -> dict:
    """Probe: Verify the public R2 bucket is reachable by fetching the podcast feed.

    The bucket is ``app_settings.storage_public_url``, the setting the worker
    builds every public object URL from, so the probe watches the bucket the
    install actually publishes to. There is deliberately no default. This
    module ships in the public package, and a literal here made every install
    probe (and report as its own) one operator's bucket. An install with no
    public bucket configured reports ``not_configured``, which is not a fault.
    """
    try:
        raw = await pool.fetchval(
            "SELECT value FROM app_settings WHERE key = $1", "storage_public_url"
        )
    except Exception as exc:
        return {
            "ok": False,
            "detail": (
                "could not read app_settings.storage_public_url: "
                f"{str(exc)[:160]}"
            ),
        }
    r2_url = str(raw or "").strip().rstrip("/")
    if not r2_url:
        return {
            "ok": True,
            "status": "not_configured",
            "detail": (
                "skipped — app_settings.storage_public_url is unset, so this "
                "install has no public R2 bucket to probe (not a fault)"
            ),
        }
    return await asyncio.to_thread(_check_r2_sync, r2_url)


async def probe_traffic_anomaly(pool) -> dict:
    """Probe: Alert if trailing-24h traffic drops >60% vs 7-day average.

    Uses a rolling 24h window, NOT "since midnight UTC" — comparing a
    partial calendar day against a full-day average mechanically reads as
    a ~60-100% "drop" every day until ~10am UTC regardless of actual
    traffic (confirmed live: 44 of 45 issue-firings over a 14d sample
    landed in the 00:00-06:00 UTC hours). poindexter#1301 fixed a
    different false positive here (a low-traffic minimum-baseline floor)
    but left this time-of-day bias live.

    Reads ``page_views_human`` (``is_bot = false``), not the raw table. A
    relative-drop check on raw rows measures the crawlers: one that visits
    ~100 pages every other day sets the 7-day average, and each day it stays
    away reads as a collapse. The Grafana traffic-anomaly alert was moved to
    the human view for this on 2026-07-25 (113 false fires in a month); this
    probe was its unfixed twin until 2026-12-22, when it reported a 79% drop
    on a day human views were inside their usual range. Whether rows are
    arriving at all is a different question, and the capture-dead alert
    answers it from the raw table.
    """
    try:
        row = await pool.fetchrow("""
            SELECT
                (SELECT COUNT(*) FROM page_views_human
                 WHERE created_at >= NOW() - INTERVAL '24 hours') as last_24h,
                (SELECT COUNT(*) / 7.0 FROM page_views_human
                 WHERE created_at >= NOW() - INTERVAL '7 days') as daily_avg
        """)
        last_24h = row["last_24h"] if row else 0
        avg = float(row["daily_avg"]) if row and row["daily_avg"] else 0
        if avg < 10:
            return {"ok": True, "last_24h": last_24h, "daily_avg": round(avg, 1), "detail": "not enough history for anomaly detection"}
        drop_pct = ((avg - last_24h) / avg * 100) if avg > 0 else 0
        anomaly = drop_pct > 60
        return {
            "ok": not anomaly,
            "last_24h": last_24h,
            "daily_avg": round(avg, 1),
            "drop_pct": round(drop_pct, 1),
            "detail": f"{last_24h} views in last 24h vs {avg:.0f}/day avg ({f'{drop_pct:.0f}% drop — ANOMALY' if anomaly else f'{-drop_pct:+.0f}%'})",
        }
    except Exception as e:
        return {"ok": False, "detail": str(e)[:200]}


async def probe_quality_trend(pool) -> dict:
    """Probe: Detect declining quality scores (7d vs prior 7d)."""
    try:
        row = await pool.fetchrow("""
            SELECT
                (SELECT AVG(quality_score) FROM pipeline_tasks_view
                 WHERE quality_score IS NOT NULL AND updated_at > NOW() - INTERVAL '7 days') as recent_avg,
                (SELECT AVG(quality_score) FROM pipeline_tasks_view
                 WHERE quality_score IS NOT NULL
                   AND updated_at BETWEEN NOW() - INTERVAL '14 days' AND NOW() - INTERVAL '7 days') as prior_avg
        """)
        recent = float(row["recent_avg"]) if row and row["recent_avg"] else None
        prior = float(row["prior_avg"]) if row and row["prior_avg"] else None
        if recent is None:
            return {"ok": True, "detail": "no quality scores in last 7 days (pipeline idle)"}
        if prior is None:
            return {"ok": True, "recent_avg": round(recent, 1), "detail": f"recent avg {recent:.1f}, no prior data to compare"}
        decline = prior - recent
        declining = decline > 10
        return {
            "ok": not declining,
            "recent_avg": round(recent, 1),
            "prior_avg": round(prior, 1),
            "decline": round(decline, 1),
            "detail": f"quality {recent:.1f} (was {prior:.1f})" + (f" — declining {decline:.0f}pts" if declining else ""),
        }
    except Exception as e:
        return {"ok": False, "detail": str(e)[:200]}


# ``pipeline_gate_history.gate_name`` -> what it means for a rejected article.
_REJECTION_CAUSES = {
    "auto_curator": "scored under min_curation_score",
    "multi_model_qa": "failed the QA review",
    "final_approval": "rejected by the operator",
}


async def probe_topic_quality(pool) -> dict:
    """Probe: how many of the last 7 days' articles were rejected, and by what.

    Counts articles only (``task_type='blog_post'``) and both rejected
    statuses. Until 2026-12-27 it counted every task and ``rejected`` alone,
    so it reported 3% in a week when 3 of 7 articles were rejected: news
    Shorts and SEO refreshes filled the total, and an operator's rejection is
    stored as ``rejected_final``. It also took the cause from five audit
    events nothing writes any more, so it could only say "cause unknown".
    The cause now comes from ``pipeline_gate_history``, the table every
    rejection path writes.

    Settings: ``topic_quality_max_rejection_pct`` (60; a hand-reviewed queue
    normally loses 25-70%) and ``topic_quality_min_articles`` (5; a small week
    says nothing about a rate).
    """
    try:
        setting_rows = await pool.fetch(
            "SELECT key, value FROM app_settings WHERE key = ANY($1::text[])",
            ["topic_quality_max_rejection_pct", "topic_quality_min_articles"],
        )
        settings = {r["key"]: r["value"] for r in setting_rows}
        max_pct = _setting_float(settings.get("topic_quality_max_rejection_pct"), 60.0)
        min_articles = _setting_int(settings.get("topic_quality_min_articles"), 5)

        row = await pool.fetchrow("""
            SELECT
                COUNT(*) as total,
                COUNT(*) FILTER (WHERE status IN ('rejected', 'rejected_final')) as rejected,
                COUNT(*) FILTER (WHERE quality_score IS NOT NULL AND quality_score < 70) as low_quality
            FROM pipeline_tasks_view
            WHERE task_type = 'blog_post'
              AND created_at > NOW() - INTERVAL '7 days'
        """)
        total = row["total"] if row else 0
        rejected = row["rejected"] if row else 0
        low_quality = row["low_quality"] if row else 0
        if total == 0:
            return {"ok": True, "detail": "no articles created in last 7 days (pipeline idle)"}
        rejection_rate = rejected / total * 100
        low_quality_rate = low_quality / total * 100

        # The last gate to reject a task is the one that ended it: an earlier
        # ``rejected_retry`` sent it back for another draft.
        driver_rows = await pool.fetch("""
            SELECT COALESCE(h.gate_name, 'unrecorded') AS gate_name, COUNT(*) AS n
            FROM pipeline_tasks t
            LEFT JOIN LATERAL (
                SELECT gate_name FROM pipeline_gate_history
                WHERE task_id = t.task_id::text
                  AND event_kind IN ('rejected', 'rejected_final')
                ORDER BY id DESC LIMIT 1
            ) h ON TRUE
            WHERE t.task_type = 'blog_post'
              AND t.status IN ('rejected', 'rejected_final')
              AND t.created_at > NOW() - INTERVAL '7 days'
            GROUP BY 1
            ORDER BY n DESC, 1
        """)
        drivers = {r["gate_name"]: r["n"] for r in driver_rows}
        top_driver = next(iter(drivers), None)

        healthy = total < min_articles or rejection_rate <= max_pct
        causes = ", ".join(
            f"{n} {_REJECTION_CAUSES.get(gate, 'with no reason recorded' if gate == 'unrecorded' else f'rejected at {gate}')}"
            for gate, n in drivers.items()
        )

        return {
            "ok": healthy,
            "total_tasks": total,
            "rejected": rejected,
            "rejection_rate": round(rejection_rate, 1),
            "low_quality_count": low_quality,
            "low_quality_rate": round(low_quality_rate, 1),
            "drivers": drivers,
            "top_driver": top_driver,
            "detail": (
                f"{rejected} of {total} articles rejected in 7 days ({rejection_rate:.0f}%), "
                f"{low_quality} scored below 70"
                + (f"; {causes}" if causes else "")
            ),
        }
    except Exception as e:
        return {"ok": False, "detail": str(e)[:200]}


async def probe_pipeline_throughput(pool) -> dict:
    """Probe: Compare 7-day publish throughput vs prior 7 days."""
    try:
        row = await pool.fetchrow("""
            SELECT
                (SELECT COUNT(*) FROM posts
                 WHERE status = 'published' AND published_at > NOW() - INTERVAL '7 days') as recent,
                (SELECT COUNT(*) FROM posts
                 WHERE status = 'published'
                   AND published_at BETWEEN NOW() - INTERVAL '14 days' AND NOW() - INTERVAL '7 days') as prior
        """)
        recent = row["recent"] if row else 0
        prior = row["prior"] if row else 0
        if prior == 0:
            return {"ok": True, "recent_7d": recent, "prior_7d": prior,
                    "detail": f"{recent} posts this week, no prior data to compare"}
        change_pct = (recent - prior) / prior * 100
        concerning = change_pct < -50
        return {
            "ok": not concerning,
            "recent_7d": recent,
            "prior_7d": prior,
            "change_pct": round(change_pct, 1),
            "detail": f"{recent} posts (was {prior}), {change_pct:+.0f}% change"
            + ("" if not concerning else " — throughput dropped >50%"),
        }
    except Exception as e:
        return {"ok": False, "detail": str(e)[:200]}


async def probe_cadence_slo(pool) -> dict:
    """Probe: page when ACTUAL publish output falls materially below the
    operator-CONFIGURED cadence target — within hours, not days.

    Why this exists (issue #525)
    ----------------------------
    On 2026-05-28 a cadence change quietly slowed the pipeline and NO probe
    caught it: ``probe_publish_rate`` only fires on 0 posts in 3 days, and
    ``probe_pipeline_throughput`` only fires on a >50% drop vs the prior
    7 days. Both are too coarse to notice "producing materially less than
    the target" promptly.

    This probe compares actual output against a CONFIGURED cadence stored
    in app_settings — deliberately NOT derived from
    ``prefect_content_flow_cron`` (that cron is the flow's tick/drain rate,
    ~every 2 min, not the content *production target*).

    Settings (all DB-first per project rule; defaults seeded in
    ``services/settings_defaults.py`` + a seed migration):

    * ``cadence_slo_enabled`` (default ``true``) — skip cleanly when false.
    * ``cadence_slo_expected_posts_per_day`` (default ``1``) — the target.
    * ``cadence_slo_window_hours`` (default ``24``) — trailing window.
    * ``cadence_slo_shortfall_ratio`` (default ``0.5``) — page when
      ``actual < ratio * expected_for_window``.

    expected_for_window = expected_posts_per_day * (window_hours / 24)

    Per-niche overrides (poindexter#538)
    -------------------------------------
    Purely additive on top of the site-wide check above. Any niche with a
    non-NULL ``niches.cadence_target_posts_per_day`` (set via
    ``poindexter topics niche set-cadence``) gets its own check using the
    same ``window_hours`` / ``shortfall_ratio``, counting only posts whose
    source task belongs to that niche (via the
    ``posts.metadata->>'pipeline_task_id'`` → ``pipeline_tasks.niche_slug``
    seam). A niche without an override isn't checked at all — the
    site-wide target is the only safety net for it, same as before this
    existed. Reported per-niche breaches never suppress the overall
    ``ok`` when healthy; either the global check OR any niche check can
    fail the probe.
    """
    try:
        # Load the four settings in one round-trip. Missing rows fall back to
        # the documented defaults (a fresh DB seeds them via
        # settings_defaults + the seed migration, but a brain that races
        # ahead of the seeder still behaves predictably).
        rows = await pool.fetch(
            "SELECT key, value FROM app_settings WHERE key = ANY($1::text[])",
            [
                "cadence_slo_enabled",
                "cadence_slo_expected_posts_per_day",
                "cadence_slo_window_hours",
                "cadence_slo_shortfall_ratio",
            ],
        )
        settings = {r["key"]: r["value"] for r in rows}

        enabled = _setting_bool(settings.get("cadence_slo_enabled"), True)
        if not enabled:
            return {
                "ok": True,
                "status": "disabled",
                "detail": "cadence SLO disabled (cadence_slo_enabled=false)",
            }

        expected_per_day = _setting_float(
            settings.get("cadence_slo_expected_posts_per_day"), 1.0
        )
        window_hours = _setting_float(settings.get("cadence_slo_window_hours"), 24.0)
        shortfall_ratio = _setting_float(
            settings.get("cadence_slo_shortfall_ratio"), 0.5
        )

        expected_for_window = expected_per_day * (window_hours / 24.0)
        threshold = shortfall_ratio * expected_for_window

        # Count posts actually published in the trailing window.
        # window_hours is interpolated (not a bind param) because asyncpg
        # can't parameterise an INTERVAL literal cleanly; it's float-coerced
        # above so no injection surface (matches sibling probes' INTERVAL use).
        row = await pool.fetchrow(
            f"""
            SELECT COUNT(*) AS c, MAX(published_at) AS last_published
            FROM posts
            WHERE status = 'published'
              AND published_at >= NOW() - INTERVAL '{window_hours} hours'
            """  # nosec B608 - window_hours is float-cast via the _setting_float() helper (ValueError falls back to a hardcoded default), never raw text
        )
        actual = row["c"] if row else 0
        last = row["last_published"] if row else None

        breach = actual < threshold
        detail = (
            f"cadence SLO breach: {actual} posts in {window_hours:g}h, "
            f"expected ~{expected_for_window:.1f} "
            f"(target {expected_per_day:g}/day)"
            if breach
            else (
                f"cadence OK: {actual} posts in {window_hours:g}h "
                f"(expected ~{expected_for_window:.1f}, "
                f"target {expected_per_day:g}/day)"
            )
        )

        # Per-niche overrides (poindexter#538) — additive, see docstring.
        niche_breaches: list[dict] = []
        niche_rows = await pool.fetch(
            "SELECT slug, cadence_target_posts_per_day FROM niches "
            "WHERE cadence_target_posts_per_day IS NOT NULL"
        )
        for n in niche_rows:
            niche_target = float(n["cadence_target_posts_per_day"])
            niche_expected_for_window = niche_target * (window_hours / 24.0)
            niche_threshold = shortfall_ratio * niche_expected_for_window
            niche_row = await pool.fetchrow(
                f"""
                SELECT COUNT(*) AS c
                FROM posts p
                JOIN pipeline_tasks pt
                    ON pt.task_id = (p.metadata ->> 'pipeline_task_id')
                WHERE pt.niche_slug = $1
                  AND p.status = 'published'
                  AND p.published_at >= NOW() - INTERVAL '{window_hours} hours'
                """,  # nosec B608 - window_hours is float-cast via the _setting_float() helper (ValueError falls back to a hardcoded default), never raw text; niche_slug is bound as $1
                n["slug"],
            )
            niche_actual = niche_row["c"] if niche_row else 0
            if niche_actual < niche_threshold:
                niche_breaches.append({
                    "niche": n["slug"],
                    "actual": niche_actual,
                    "expected_for_window": round(niche_expected_for_window, 2),
                    "target_per_day": niche_target,
                })

        if niche_breaches:
            niche_detail = "; ".join(
                f"{b['niche']}: {b['actual']} posts, expected "
                f"~{b['expected_for_window']:.1f} (target "
                f"{b['target_per_day']:g}/day)"
                for b in niche_breaches
            )
            detail = f"{detail} | niche cadence breach: {niche_detail}"

        return {
            "ok": not breach and not niche_breaches,
            "actual": actual,
            "expected_for_window": round(expected_for_window, 2),
            "expected_posts_per_day": expected_per_day,
            "window_hours": window_hours,
            "shortfall_ratio": shortfall_ratio,
            "threshold": round(threshold, 2),
            "last_published": str(last) if last else "never",
            "niche_breaches": niche_breaches,
            "detail": detail,
        }
    except Exception as e:
        return {"ok": False, "detail": str(e)[:200]}


# All probes in execution order
PROBES = {
    # Infrastructure
    "db_ping": probe_db_ping,
    "ollama_models": probe_ollama_models,
    "ollama_vision_models": probe_ollama_vision_models,
    "ollama_embedding": probe_ollama_embedding,
    "content_gen": probe_content_gen,
    "grafana_datasources": probe_grafana_datasources,
    "grafana_dashboard_links": probe_grafana_dashboard_links,
    "public_site": probe_public_site,
    "disk_space": probe_disk_space,
    "gpu_temperature": probe_gpu_temperature,
    "r2_connectivity": probe_r2_connectivity,
    # Pipeline health (P0)
    "stuck_tasks": probe_stuck_tasks,
    "approval_queue": probe_approval_queue,
    "failed_task_spike": probe_failed_task_spike,
    "worker_error_rate": probe_worker_error_rate,
    # Content quality
    "quality_score": probe_quality_score,
    "quality_trend": probe_quality_trend,
    # Business continuity (P1)
    "publish_rate": probe_publish_rate,
    "cost_freshness": probe_cost_freshness,
    "podcast_health": probe_podcast_health,
    "newsletter_health": probe_newsletter_health,
    # Data health
    "research_service": probe_research_service,
    "image_search": probe_image_search,
    "embeddings_freshness": probe_embeddings_freshness,
    # Analytics
    "traffic_anomaly": probe_traffic_anomaly,
    # Topic & throughput monitoring
    "topic_quality": probe_topic_quality,
    "pipeline_throughput": probe_pipeline_throughput,
    # Cadence SLO — actual output vs operator-configured target (issue #525)
    "cadence_slo": probe_cadence_slo,
}

# A probe's failure notice goes out on its third failure in a row, at the
# probe's severity. The counts are kept in probe_failure_state.
ALERT_AFTER_FAILURES = 3

# Probes whose alerts are now owned by Prometheus + Alertmanager
# (Phase D cutover). They still RUN — their results land in brain_knowledge
# for observability and trigger remediation — they just don't fire duplicate
# Telegram alerts. Moving them fully out of this file is tracked as a
# follow-up; this set is the "one source of truth for pages" boundary.
#
# Each covered probe maps to the Prometheus rule(s) that notify in its place:
# static rules in infrastructure/prometheus/alerts/*.yml, or DB-rendered ones
# from services/prometheus_rule_builder.DEFAULT_RULES (tunable per install
# through app_settings prometheus.rule.*). While Alertmanager is healthy the
# brain says nothing about these probes, so a covering rule that is gone, or
# that doesn't page when the probe's own severity says it should, silences
# the signal outright. PoindexterOllamaDown was warning (Discord only) from
# 2026-04-19 to 2026-09-28 while ollama_models was critical.
# tests/unit/brain/test_prometheus_covered_probes.py checks both.
#
# What no test can check is that a rule watches the same thing as the probe,
# so a rule belongs here only if it fires in the probe's own failure
# condition. A rule on a related number is worse than none: the brain goes
# quiet and the rule stays quiet with it.
PROMETHEUS_COVERING_RULES: dict[str, tuple[str, ...]] = {
    "db_ping": ("PoindexterPostgresDown",),
    "ollama_models": ("PoindexterOllamaDown",),
    "embeddings_freshness": ("EmbeddingsStale",),
    # cost_freshness is deliberately absent. It fails when no inference has
    # been cost-logged for cost_freshness_max_age_hours (24), and from
    # 2026-04-19 to 2026-09-28 it deferred to DailySpendApproachingLimit,
    # DailySpendOverBudget and MonthlySpendHigh. Those fire on spend LEVEL,
    # which reads low in exactly that condition, and none of the 67 alerting
    # rules live on prod (20 static, 47 DB-rendered; checked 2026-09-28)
    # measures cost_logs freshness. Grafana's "Ollama Unresponsive" overlaps
    # only while tasks are pending. So the brain reports it itself, as a
    # warning (a Discord notice). Map it again only to a rule that fires on
    # staleness.
    "publish_rate": ("NoPublishedPostsRecently",),
}
PROMETHEUS_COVERED_PROBES: frozenset[str] = frozenset(PROMETHEUS_COVERING_RULES)


def _alertmanager_healthy_blocking(base_url: str, timeout: float = 3.0) -> bool:
    """GET ``/-/healthy``; True only on HTTP 200. Blocking (urllib)."""
    url = f"{base_url.rstrip('/')}/-/healthy"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:  # nosec B310 — fixed internal scheme
            return resp.status == 200
    except (urllib.error.URLError, OSError, ValueError):
        return False


async def _alertmanager_healthy() -> bool:
    """Is Alertmanager up and able to deliver alerts?

    Fail-safe (#304): any inability to CONFIRM health returns False, so the
    PROMETHEUS_COVERED suppression is disabled and the brain pages directly
    rather than deferring to an Alertmanager that may be down. Never raises.
    """
    try:
        return await asyncio.to_thread(_alertmanager_healthy_blocking, ALERTMANAGER_URL)
    except Exception:  # pragma: no cover — to_thread plumbing
        # silent-ok: False is the FAIL-SAFE answer, not a swallowed error.
        # The only caller uses this to decide whether Alertmanager can
        # deliver; answering "no" makes the brain STOP suppressing its own
        # alerts for Prometheus-covered probes (see the comment at the call
        # site), so an error here makes the system louder, never quieter.
        return False


async def run_health_probes(pool, notify_fn=None, info_fn=None):
    """Run all due health probes, store results in brain_knowledge, alert on failures.

    ``notify_fn`` pages: a probe classified ``critical``/``error`` (see
    ``probe_severity``) failing or crashing ``ALERT_AFTER_FAILURES`` times,
    and a self-heal that did not work, whatever the probe's severity.
    ``info_fn`` carries everything that must not page: a probe that
    recovered, a self-heal that worked, and a failure or crash of a probe
    classified ``warning``/``info`` (the default for any probe
    ``probe_severity.PROBE_DEFAULT_SEVERITY`` doesn't name; see its module
    docstring for why that list is deliberately small). A
    Prometheus-covered probe is silent while Alertmanager can deliver and
    goes out at its own severity when it can't. The brain passes ``brain_daemon.notify``
    (Telegram + Discord) and ``brain_daemon.notify_discord_ops`` (Discord
    #ops only). With no ``info_fn`` every notice falls back to
    ``notify_fn``, the behaviour before 2026-09-25 (recovery/self-heal
    notices) and before the severity classification below (a business
    signal like ``cadence_slo`` paged the phone exactly like a database
    outage — 20 such pages in the 30 days to 2026-09-25).
    """
    await _sync_config_from_db(pool)
    await probe_schedule.schedule.load(pool)
    failure_state = probe_failure_state.state
    await failure_state.load(pool)
    results = {}
    info = info_fn or notify_fn
    severity_overrides = await probe_severity.load_overrides(pool)

    # Whether Prometheus/Alertmanager can actually deliver right now. When it
    # can't, the brain must NOT suppress alerts for PROMETHEUS_COVERED probes
    # (otherwise a real outage + Alertmanager outage = double-blind). Checked
    # once per cycle; only consulted for covered-probe suppression below.
    am_healthy = await _alertmanager_healthy()
    if not am_healthy:
        logger.warning(
            "[PROBES] Alertmanager unhealthy/unreachable at %s — disabling "
            "PROMETHEUS_COVERED alert suppression for this cycle (brain will "
            "page covered-probe failures directly)", ALERTMANAGER_URL,
        )

    for name, probe_fn in PROBES.items():
        cycle_stage.set_stage(f"health_probe:{name}")
        if not _is_due(name):
            continue

        await _mark_run(pool, name)
        # Per-probe child span — gives Tempo a flame-graph entry per probe so
        # slow/failing probes are visible instead of aggregating under the
        # parent run_health_probes span (issue #176).
        with _tracer.start_as_current_span(
            f"brain.probe.{name}",
            attributes={"probe.name": name},
        ) as span:
            start = time.monotonic()
            try:
                try:
                    result = await probe_fn(pool)
                except Exception as e:
                    # ``crashed`` distinguishes a bug in the PROBE itself (the
                    # monitoring code threw) from a clean ``ok=False`` meaning
                    # the monitored SERVICE is down. They need different
                    # operator responses (#304) and a crash always pages.
                    result = {
                        "ok": False,
                        "detail": f"probe crashed: {e}",
                        "crashed": True,
                    }
                    span.record_exception(e)
                span.set_attribute("probe.ok", bool(result.get("ok", False)))
            finally:
                span.set_attribute(
                    "probe.duration_s", time.monotonic() - start,
                )

        results[name] = result
        ok = result.get("ok", False)

        # Store in brain_knowledge
        try:
            await pool.execute("""
                INSERT INTO brain_knowledge (entity, attribute, value, confidence, source, tags)
                VALUES ($1, $2, $3, $4, 'health_probe', $5)
                ON CONFLICT (entity, attribute)
                DO UPDATE SET value = EXCLUDED.value, confidence = EXCLUDED.confidence,
                             updated_at = NOW(), tags = EXCLUDED.tags
            """,
                f"probe.{name}",
                "health_status",
                json.dumps(result),
                1.0 if ok else 0.3,
                ["health", "probe", name],
            )
        except Exception as e:
            # silent-ok: this is the knowledge-graph MIRROR of the probe
            # result. The failure-tracking / alerting / remediation /
            # issue-filing block immediately below is entirely independent of
            # this write, and the statement is ON CONFLICT DO UPDATE, so the
            # next probe cycle self-corrects a lost row.
            logger.debug("[PROBES] Failed to store result for %s: %s", name, e)

        # Track failures and alert.
        # Probes in PROMETHEUS_COVERED_PROBES no longer Telegram-alert —
        # Prometheus + Alertmanager own human-visible alerts for those
        # signals. Their failures are still counted, so their self-heals
        # still run.
        prom_covered = name in PROMETHEUS_COVERED_PROBES
        crashed = bool(result.get("crashed"))
        # Suppress brain-side notices ONLY when Prometheus/Alertmanager truly
        # owns this signal AND can deliver. A probe CRASH is never suppressed
        # — it means the monitoring code is broken, which Prometheus does not
        # cover. And when Alertmanager is down, suppression would be a
        # double-blind, so the brain delivers it itself (#304).
        suppress = prom_covered and am_healthy and not crashed
        if ok:
            if (
                failure_state.failures.get(name, 0) >= ALERT_AFTER_FAILURES
                and info
                and not suppress
            ):
                await _maybe_await(
                    info(f"✅ Probe '{name}' recovered: {result.get('detail', '')}")
                )
            await failure_state.record_success(pool, name)
        else:
            failures = await failure_state.record_failure(pool, name)
            logger.warning("[PROBES] %s %s (%d consecutive): %s",
                           name, "CRASHED" if crashed else "FAILED",
                           failures, result.get("detail", ""))
            if failures == ALERT_AFTER_FAILURES:
                detail = result.get('detail', 'unknown error')
                if notify_fn and not suppress:
                    # Every failure-side notice — a plain failure, a crash,
                    # and the Alertmanager double-blind — goes out at the
                    # probe's own severity (probe_severity). Most probes
                    # default to a Discord notice; only the few named in
                    # PROBE_DEFAULT_SEVERITY (or promoted through
                    # brain_probe_severity_overrides) page. A crash follows
                    # it too: being blind to a warning-class signal is a
                    # warning, the rule #4051 set for the branch-drift
                    # canary, and a critical probe's crash still pages. The
                    # double-blind case needs delivery, not specifically
                    # Telegram; any delivery ends the blindness.
                    severity = probe_severity.severity_for(name, severity_overrides)
                    pages = probe_severity.is_paging_severity(severity)
                    send = notify_fn if pages else info
                    mark = "🔴" if pages else "⚠️"
                    if crashed:
                        await _maybe_await(send(
                            f"⚠️ Probe '{name}' ERRORED {ALERT_AFTER_FAILURES}x "
                            f"({severity}; a bug in the probe — monitoring is "
                            f"BLIND for this check, not necessarily a service "
                            f"outage): {detail}"
                        ))
                    elif prom_covered and not am_healthy:
                        await _maybe_await(send(
                            f"{mark} Probe '{name}' failed {ALERT_AFTER_FAILURES}x "
                            f"({severity}) AND Alertmanager is unreachable — "
                            f"Prometheus coverage is BLIND, the brain is "
                            f"reporting it directly: {detail}"
                        ))
                    elif pages:
                        await _maybe_await(send(
                            f"🔴 Probe '{name}' failed {ALERT_AFTER_FAILURES}x: {detail}"
                        ))
                    else:
                        await _maybe_await(send(
                            f"⚠️ Probe '{name}' failed {ALERT_AFTER_FAILURES}x "
                            f"({severity}): {detail}"
                        ))

    # --- Self-healing: execute remediation actions for persistent failures ---
    # Walks PROBES rather than the counts: a count read back from
    # brain_knowledge can outlive a probe that has since been removed.
    for name in PROBES:
        if (
            failure_state.failures.get(name, 0) >= ALERT_AFTER_FAILURES
            and name in REMEDIATIONS
            # A probe can say its self-heal does not apply to this verdict
            # (worker_error_rate: a failing majority is not cured by
            # restarting the API worker).
            and results.get(name, {}).get("self_heal") is not False
        ):
            await _try_remediation(
                name, results.get(name, {}), notify_fn, pool=pool, info_fn=info_fn,
            )

    if results:
        passed = sum(1 for r in results.values() if r.get("ok"))
        total = len(results)
        logger.info("[PROBES] Ran %d probes: %d passed, %d failed", total, passed, total - passed)

    return results


# ---------------------------------------------------------------------------
# Self-healing: remediation actions
# ---------------------------------------------------------------------------

# Minimum time between the starts of two remediation attempts for one probe
# (prevents restart loops). The start times are kept in probe_failure_state.
REMEDIATION_COOLDOWN = 900  # 15 minutes


def _agent_said(response) -> str:
    """The recovery agent's own words from its JSON body, or "".

    ``detail`` when it ran an action (``restarted ollama-primary.service
    (system)``, or systemd's error when the restart failed), ``error`` when it
    refused the request (``invalid token``, ``unknown service: 'x'``).
    """
    try:
        body = response.json()
    except Exception:
        # silent-ok: this only ENRICHES the "HTTP <status>" detail with the
        # response body. On a non-JSON body the caller keeps the plain status,
        # and a failure is still returned as (False, detail).
        return ""
    if not isinstance(body, dict):
        return ""
    for key in ("detail", "error"):
        said = body.get(key)
        if isinstance(said, str) and said.strip():
            return said.strip()
    return ""


async def _call_agent_recovery(pool, service: str, *, timeout: float = 15.0) -> tuple[bool, str]:
    """POST to the host recovery agent to restart a host-side service.

    Container-safe: the agent runs on the host at the URL stored in
    ``mcp_http_probe_recovery_url`` and is reachable via ``host.docker.internal``
    from the brain container. Mirrors ``mcp_http_probe._try_http_recovery`` but
    reads the URL/token from the DB. Called from health_probes remediation and
    from the firefighter's ``restart_host_service`` action
    (``remediation/host_services.py``), which passes a ``timeout`` longer than
    the agent's own 30 s wait on ``systemctl restart``.

    The detail carries what the agent said as well as the status, on success
    too, so a remediation record names the unit that was restarted.
    """
    if pool is None:
        return False, "pool unavailable — cannot read recovery agent config"

    recovery_url = (await _read_app_setting(pool, RECOVERY_URL_KEY, "")).strip()
    recovery_token = (await _read_app_setting(pool, RECOVERY_TOKEN_KEY, "")).strip()

    if not recovery_url or not recovery_token:
        return False, "recovery agent URL/token not configured in app_settings"
    # Stored in its container form; `poindexter doctor --fix` runs this on the host.
    recovery_url = docker_utils.hostside_url(recovery_url)

    if httpx is None:
        return False, "httpx not installed in brain image"

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(
                recovery_url,
                json={"service": service},
                headers={"Authorization": f"Bearer {recovery_token}"},
            )
            ok = 200 <= response.status_code < 300
            detail = f"HTTP {response.status_code}"
            said = _agent_said(response)
            if said:
                detail += f" — {said}"
            return ok, detail
    except Exception as exc:  # noqa: BLE001
        return False, f"{type(exc).__name__}: {exc}"


# The brain's shared ``docker restart`` implementation (inspect pre-check,
# app_settings.brain_docker_restart_timeout_seconds, off the event loop),
# bound under the name the self-heal below calls so tests can stub it here.
_restart_container = docker_utils.restart_container

# Outcomes where the container was neither restarted nor failed to restart, so a
# self-heal that got nothing else has nothing to report: the container is
# mid-recreate, or it started too recently to restart again.
_NOTHING_RESTARTED = (docker_utils.RESTART_MISSING, docker_utils.RESTART_RECENTLY_STARTED)


async def _try_remediation(
    probe_name: str, result: dict, notify_fn=None, *, pool=None, info_fn=None,
):
    """Execute a remediation action if cooldown has elapsed.

    A heal that worked is reported through ``info_fn`` (a notice, falling
    back to ``notify_fn`` when none is given); a heal that failed pages
    through ``notify_fn``. See ``run_health_probes``.

    A container restart whose target is missing (``docker compose up
    --force-recreate`` leaves the name unbound for a second or two) did
    nothing, so it sends nothing. Its cooldown has already started, which
    also keeps the next attempt off the container that was just recreated:
    an error-rate probe can still be counting failures from before it. The
    probe's failure has already been reported, and a container that stays
    missing is ``compose_drift_probe``'s to report.

    A container that was restarted moments ago (``RESTART_RECENTLY_STARTED``:
    another path's heal, deploy-sync, compose) is treated the same way. The
    restart this heal wanted has effectively happened, the container may still
    be starting, and a second one would kill it mid-boot. Its cooldown stands
    too, so the next attempt waits out ``REMEDIATION_COOLDOWN`` from this one.
    """
    failure_state = probe_failure_state.state
    if not failure_state.remediation_due(probe_name, REMEDIATION_COOLDOWN):
        return  # Too soon since last attempt

    action = REMEDIATIONS.get(probe_name)
    if not action:
        return

    logger.info("[SELF-HEAL] Attempting remediation for '%s': %s",
                probe_name, action.get("description", "unknown"))
    # The cooldown starts before the action does, so an attempt that never
    # finishes still counts: the cycle watchdog can cancel the cycle during a
    # container restart, and the brain itself can restart during one.
    await failure_state.mark_remediation(pool, probe_name)

    ok, msg = False, "no action taken"
    action_type = action.get("type")

    if action_type in ("restart_container", "restart_multiple"):
        containers = (
            [action["container"]] if action_type == "restart_container"
            else list(action["containers"])
        )
        outcomes = [await _restart_container(c, pool=pool) for c in containers]
        if all(o.status in _NOTHING_RESTARTED for o in outcomes):
            logger.info(
                "[SELF-HEAL] Skipped remediation for '%s': %s — nothing restarted; "
                "the next attempt waits out the cooldown",
                probe_name, "; ".join(o.detail for o in outcomes),
            )
            return
        ok = any(o.ok for o in outcomes)
        msg = "; ".join(o.detail for o in outcomes)
    elif action_type == "recover_via_agent":
        ok, msg = await _call_agent_recovery(pool, action["service"])

    detail = result.get("detail", "")
    send = (info_fn or notify_fn) if ok else notify_fn
    if send:
        emoji = "🔧" if ok else "⚠️"
        await _maybe_await(send(
            f"{emoji} Self-heal '{probe_name}': {msg}\n"
            f"Trigger: {detail}"
        ))
    logger.info("[SELF-HEAL] %s — %s (probe: %s)",
                "SUCCESS" if ok else "FAILED", msg, probe_name)


# Map probe names to remediation actions.
# Only non-destructive, data-safe actions — restart services, never delete data.
REMEDIATIONS = {
    "worker_error_rate": {
        "type": "restart_container",
        "container": "poindexter-worker",
        "description": "Restart worker when error rate is critical",
    },
    "stuck_tasks": {
        "type": "restart_container",
        "container": "poindexter-worker",
        "description": "Restart worker when tasks are stuck",
    },
    "grafana_datasources": {
        "type": "restart_container",
        "container": "poindexter-grafana",
        "description": "Restart Grafana when datasources are unhealthy",
    },
    "public_site": {
        "type": "restart_container",
        "container": "poindexter-worker",
        "description": "Restart worker when public site API is down",
    },
    # Ollama is a host process (not a Docker container) — cannot docker-restart
    # it. Both probes target the same service: ollama_models detects total
    # Ollama outage; ollama_embedding detects the embed-refuses-while-chat-works
    # failure mode. Both route through the host recovery agent.
    "ollama_models": {
        "type": "recover_via_agent",
        "service": "ollama",
        "description": "Restart Ollama via recovery agent when model list is unreachable",
    },
    "ollama_embedding": {
        "type": "recover_via_agent",
        "service": "ollama",
        "description": "Restart Ollama via recovery agent when embed endpoint fails",
    },
}
