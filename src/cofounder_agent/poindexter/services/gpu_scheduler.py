"""
GPU Scheduler — serializes access to the shared GPU across the stack's own
model consumers (Ollama LLM inference, image-gen image gen, wan video render), and
*optionally* yields to external (non-stack) GPU workloads when sharing the box.

A card runs one large workload at a time. The operator box has two (an RTX
5090 and an RTX 3090), and "Device scoping" below keys the lock per card.
This module provides an async lock so that:
  - Ollama LLM inference, image-gen image generation, and video render don't fight
    for VRAM
  - Before image-gen / video render starts, any loaded Ollama model is unloaded
  - Before Ollama starts, image-gen pipeline is released (if loaded)
  - If a non-stack app (e.g. a game) shares the GPU, optionally pause (gated;
    see "External-workload detection" below — off by default)

No size-based exemption (poindexter#872):
  Every caller of ``lock()`` serializes regardless of model size. The
  components that DO coexist with a resident model — the embedding path, the
  sentence-transformers reranker — do so by never taking the lock at all.
  That is a known VRAM HAZARD (they stack on the resident writer at the pinch
  point; see
  docs/superpowers/specs/2026-06-22-single-gpu-vram-budget-stability-design.md),
  not a designed exemption. An unread ``SMALL_MODEL_THRESHOLD_GB = 2.0``
  constant advertised the opposite here until 2026-07-17; it was deleted
  rather than implemented, because letting small models stack on an 18 GB
  resident writer is precisely the WDDM sysmem-fallback that freezes the
  desktop. A real coexist path would need a live free-VRAM headroom check,
  not a static size threshold.

Cross-process locking (poindexter#731):
  The in-process ``asyncio.Lock`` only serializes within one Python process.
  When ``poindexter-worker`` and ``poindexter-prefect-worker`` both need the
  GPU they race — image-gen model-loads evict each other's Ollama models.

  The fix: a PostgreSQL ``pg_advisory_lock`` held on a DEDICATED connection
  (not a pool checkout) acts as the cross-process barrier.  Session-level
  advisory locks are tied to the connection — returning a pooled connection
  to the pool while the lock is held would silently release it and let a
  second process acquire it.  A dedicated connection is opened before each
  ``pg_advisory_lock`` call and closed in the ``finally`` block.

  The ``asyncio.Lock`` is retained as an in-process guard so coroutines
  within the same event loop still serialize cheaply without hitting PG.

External-workload detection (off by default):
  Queries the nvidia-smi prometheus exporter (host.docker.internal:9835) for GPU
  utilization. If utilization is above the threshold and we don't hold the lock,
  a NON-STACK app (e.g. a game on the same box) may be using the GPU — we wait
  until it drops. The stack is normally the only thing running models, so this is
  gated behind ``gpu_external_workload_wait_enabled`` (default false): all
  stack-internal contention is already serialized by the pg_advisory_lock +
  asyncio.Lock, and treating a sibling process's legitimate GPU use as "gaming"
  only causes phantom pauses (validation finding 4a — a genuine 99% reading from
  the stack's own non-pipeline process was mislabelled external). Operators who
  share the GPU with a game set the flag true.

Usage:
    from poindexter.services.gpu_scheduler import gpu
    async with gpu.lock("ollama", model="glm-4.7-5090"):
        result = await ollama.generate(...)
"""

import asyncio
import itertools
import math
import time
import uuid
from collections.abc import Callable, Collection, Iterator
from contextlib import asynccontextmanager, contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx

# Stable int64 constant used as the pg_advisory_lock key.  Chosen to be
# unique across the application (no other caller uses this value).
# int64 range: -9223372036854775808 .. 9223372036854775807
GPU_ADVISORY_LOCK_KEY: int = 7_777_777_777

from poindexter.services.llm_providers.ollama_unload import unload_loaded_ollama_models
from poindexter.services.logger_config import get_logger
from poindexter.services.site_config import SiteConfig
from poindexter.utils.exception_format import describe_exception

logger = get_logger(__name__)

# Reentrancy guard for ``GPUScheduler.lock`` (GPU-serialize fix). Records
# whether the current async call chain already holds the GPU session, so a
# nested ``gpu.lock()`` acquire is a pass-through no-op instead of deadlocking
# the non-reentrant ``asyncio.Lock``. A ContextVar (not an instance attribute)
# because generator-based context managers run in the caller's context and
# distinct asyncio tasks get distinct context copies — preserving cross-task
# serialization while making same-chain nesting reentrant.
_gpu_session_active: ContextVar[bool] = ContextVar("gpu_session_active", default=False)


class ExternalPauseWatch:
    """Whether ONE run is parked in the outside-workload wait right now.

    ``GPUScheduler._wait_for_gaming_clear`` can hold a caller for as long as a
    game runs, and from outside that is indistinguishable from a hung node:
    no graph node starts, so ``pipeline_tasks.last_progress_at`` stands still
    and the brain's stuck-flow probe cancels a healthy run (2026-12-23). The
    run's heartbeat sidecar opens a watch around the graph and asks it.

    Counted, not a flag: parallel nodes of one run can wait at the same time,
    and the first to finish must not hide the others.
    """

    def __init__(self) -> None:
        self._waiting = 0
        self._since = 0.0

    def paused_seconds(self) -> float | None:
        """How long the current pause has lasted, or None when not paused."""
        return time.monotonic() - self._since if self._waiting else None

    @contextmanager
    def pausing(self) -> Iterator[None]:
        if not self._waiting:
            self._since = time.monotonic()
        self._waiting += 1
        try:
            yield
        finally:
            self._waiting -= 1


# A ContextVar for the same reason as the reentrancy guard above: the nodes a
# run spawns inherit it, and another task in this process does not, so one
# task's pause can never vouch for a different task that really is stuck.
_external_pause_watch: ContextVar[ExternalPauseWatch | None] = ContextVar(
    "external_pause_watch", default=None
)


@contextmanager
def watch_external_pause() -> Iterator[ExternalPauseWatch]:
    """Watch the outside-workload pauses of everything started in this block."""
    watch = ExternalPauseWatch()
    token = _external_pause_watch.set(watch)
    try:
        yield watch
    finally:
        _external_pause_watch.reset(token)

# Strong references to in-flight gpu_lease_stats capture tasks (P0,
# poindexter#914). asyncio only weakly references scheduled tasks; without
# this set a capture task can be garbage-collected before it runs.
_stats_capture_tasks: set = set()

# Process-wide empty-SiteConfig fallback (#272 capstone). When no
# AppContainer has been registered (CLI early paths, import time, tests
# that never bootstrap), ``_sc()`` returns this empty instance — behaving
# exactly like the old per-module ``site_config`` global did before its
# lifespan setter fired. Never crashes when the container is unset.
_FALLBACK_SITE_CONFIG = SiteConfig()


# Grace before a wait is mirrored into `gpu_queue` (poindexter#914 P0 follow-on).
#
# The mirror's whole point was to keep the uncontended fast path zero-I/O, and
# the original way of getting that was to mirror ONLY the in-process-gate
# branch — which is why a caller blocked at the pg_advisory stage behind
# another CONTAINER appeared nowhere. Mirroring every acquire instead would
# put two round-trips on the fast path. Deferring by a grace period gets both:
# a wait that resolves inside the grace writes nothing at all, and a wait long
# enough for an operator to be looking at the panel is always recorded,
# whichever stage it is parked at.
_DEFAULT_QUEUE_MIRROR_DELAY_S = 2.0


@dataclass
class _WaiterMirror:
    """One wait's mirror row, and whether the INSERT was ever attempted.

    ``attempted`` is what keeps the uncontended fast path at zero I/O while
    still closing the cancel-mid-INSERT leak. The id is minted UP FRONT, so
    cancelling the task after the INSERT landed but before it returned still
    leaves us able to delete the row; but a wait that resolved inside the
    grace period never set the flag, so it issues no statement at all. Without
    the flag the choice would be between a DELETE on every single acquire (and
    gpu.lock wraps every local LLM call) and a phantom waiter sitting on the
    console until the 1200s orphan horizon.
    """

    row_id: str
    attempted: bool = False


@dataclass
class _PgHold:
    """One session's cross-process advisory locks.

    The dedicated connection, the keys taken on it, and whether it also holds
    the base key shared. ``lock()`` keeps its own hold and releases exactly
    that one. The scheduler used to keep a single ``_pg_lock_conn`` slot, and
    under device scoping two sessions on different cards run concurrently in
    one process. The second acquire overwrote the first session's
    connection. asyncpg holds a connection only weakly from its protocol, so
    that dropped the last reference and ``Connection.__del__`` terminated it.
    Postgres then released the first session's keys mid-render, while its
    in-process gate was released by the wrong session or never at all.
    """

    conn: Any
    keys: list[int]
    shared_base: bool


@dataclass
class _GpuSession:
    """One ``lock()`` session in this process that holds its gates AND pg locks."""

    owner: str
    model: str | None
    phase: str
    keys: list[int]
    acquired_at: float


async def _mirror_waiter_after(
    delay_s: float,
    owner: str,
    *,
    state: _WaiterMirror,
    model: str | None,
    phase: str | None,
    priority: str,
) -> None:
    """Sleep ``delay_s``, then record this waiter under ``state.row_id``."""
    if delay_s > 0:
        await asyncio.sleep(delay_s)
    from poindexter.services.gpu_queue_mirror import enqueue as _queue_enqueue

    # Set BEFORE the await: from here on a row may exist, so the finally must
    # clean up even if this task never returns.
    state.attempted = True
    await _queue_enqueue(
        owner, model=model, phase=phase, priority=priority, row_id=state.row_id
    )


async def _finish_waiter_mirror(
    task: "asyncio.Task[None] | None", state: _WaiterMirror | None
) -> None:
    """Cancel a pending mirror task and delete any row it may have written.

    Runs in a ``finally`` on every wait outcome — acquire, timeout, or
    cancellation.

    If the OUTER task is being cancelled the awaits below re-raise, leaving
    the row for the orphan reap; that is the right trade, because swallowing a
    CancelledError here to tidy up a row would break cancellation semantics
    for the caller.
    """
    if task is not None:
        task.cancel()
        # `asyncio.wait` (unlike awaiting the task) does not raise the awaited
        # task's CancelledError back at us — see the note above on why
        # catching that exception here would be the wrong shape.
        await asyncio.wait({task})
    if state is None or not state.attempted:
        return
    try:
        from poindexter.services.gpu_queue_mirror import dequeue as _queue_dequeue

        await _queue_dequeue(state.row_id)
    except Exception:  # noqa: BLE001
        # silent-ok: a leaked row is reaped by the orphan horizon; the wait
        # outcome itself must propagate untouched.
        logger.debug("gpu_queue mirror dequeue failed", exc_info=True)


def _sc() -> SiteConfig:
    """Return the active container's SiteConfig, or the empty fallback.

    #272 capstone: sources SiteConfig from the process-wide
    ``AppContainer`` registered by ``bootstrap.build_container`` instead
    of a module-level global wired via the retired ``set_site_config``.
    Crash-safe — returns ``_FALLBACK_SITE_CONFIG`` (an empty SiteConfig)
    when no container has been registered yet.
    """
    from poindexter.services.container_registry import get_container

    container = get_container()
    return container.site_config if container is not None else _FALLBACK_SITE_CONFIG


# Monotonic timestamp of the last queued restart PER CONTAINER, so a sidecar
# that keeps squatting is not bounced on every ladder pass. In-process by
# design: a worker restart clearing it is acceptable for a storm guard.
_LAST_RESTART_REQUEST: dict[str, float] = {}

# The only two statuses that mean a self-exit sidecar ACTED on a hard unload.
# Everything else it can answer — nothing_to_reclaim / busy_generation_in_flight
# / already_unloaded / degraded — is a deliberate decline, and restarting on a
# decline would bounce a healthy (often actively rendering) service.
_UNLOAD_ACTED_STATUSES = frozenset({"unloaded", "exiting"})

# Declines that mean the sidecar is WORKING: a render or interpolation is in
# the server. The squat rule must never override these — a restart kills the
# job the VRAM is for, and the card is short precisely while a render runs.
_BUSY_DECLINE_STATUSES = frozenset({"busy_generation_in_flight", "busy"})


def _container_pool() -> Any:
    """The active container's DB pool, or None when nothing is registered.

    Mirrors ``_sc()``: the reclaim ladder is reachable from CLI/test paths
    that never bootstrap a container, and a missing pool must degrade the
    hard rung to soft rather than raise inside a best-effort lever.
    """
    from poindexter.services.container_registry import get_container

    container = get_container()
    return getattr(container, "pool", None) if container is not None else None


def _sc_get(key: str, default: str = "") -> str:
    return _sc().get(key, default)


def _prometheus_query_url() -> str:
    """Base URL for Prometheus instant queries of GPU metrics.

    GPU power/util are read from Prometheus — which already scrapes and
    caches the nvidia-smi exporter — rather than hitting the exporter
    directly. Prometheus serves the last scrape instantly and never blocks
    on a slow ``nvidia-smi`` under render load (the 2026-06-21
    RemoteDisconnected), and querying it over container-internal DNS
    (``prometheus:9090``) sidesteps the Windows Docker host-port-forward
    wedge that made the direct ``host.docker.internal:9835`` read flap.
    Lazy resolve so post-lifespan settings changes take effect.
    """
    return _sc_get("gpu_metrics_prometheus_url") or "http://prometheus:9090"


# Gaming detection defaults — all overridable via app_settings (DB-first config)
_DEFAULT_GPU_BUSY_THRESHOLD = 30  # GPU utilization % to consider "in use"
_DEFAULT_GAMING_CHECK_INTERVAL = 15  # seconds between checks while waiting
_DEFAULT_GAMING_CONFIRM_CHECKS = 2  # consecutive checks above threshold to confirm
_DEFAULT_GAMING_CLEAR_CHECKS = 3  # consecutive checks below threshold to resume

# poindexter#807 — lock acquisition/release must be bounded. 900s tolerates a
# legitimate long holder (a video render holds gpu.lock("video") for its whole
# duration, ~15-30 min worst case) while still guaranteeing a wedged holder
# (zombie process from a force-crashed flow run still holding the pg advisory
# lock) can't block a graph node forever. Operators tune via
# app_settings.gpu_lock_acquire_timeout_seconds; 0 restores the legacy
# unbounded wait.
_DEFAULT_LOCK_ACQUIRE_TIMEOUT_S = 900
_DEFAULT_LOCK_RELEASE_TIMEOUT_S = 15


class GpuLockTimeoutError(TimeoutError):
    """gpu.lock() acquisition exceeded gpu_lock_acquire_timeout_seconds.

    Raised instead of waiting forever behind a wedged lock holder. GPU call
    sites that are fail-soft (image_captioner, vision QA) catch this via
    their existing ``except Exception`` and skip; hard callers (the writer)
    fail the node loudly, which routes into the normal retry path instead of
    an invisible stall that the brain probe has to force-crash.
    """


def _cfg_int(key: str, default: int) -> int:
    """Read an int from site_config (DB) with fallback.

    poindexter#485 fail-loud sweep: previously a bare
    ``except Exception: return default`` silently masked SiteConfig
    failures (DB pool exhausted, missing column, etc.) as "using
    defaults". The scheduler still falls back so the lock lifecycle
    never breaks, but operators now see a warning log + persistent
    finding row for the outage. Dedup key folds repeats into one
    dispatcher notification per key.
    """
    try:
        return _sc().get_int(key, default)
    except Exception as exc:
        _emit_cfg_fetch_finding("int", key, default, exc)
        return default


def _cfg_float(key: str, default: float) -> float:
    """Read a float from site_config (DB) with fallback.

    Same fail-loud-but-recover pattern as :func:`_cfg_int`.
    """
    try:
        return _sc().get_float(key, default)
    except Exception as exc:
        _emit_cfg_fetch_finding("float", key, default, exc)
        return default


def external_pause_alert_seconds() -> float | None:
    """Pause length past which a run waiting for an outside GPU workload is reported.

    ``gpu_external_pause_alert_minutes``; 0 or less switches the report off.
    """
    minutes = _cfg_int("gpu_external_pause_alert_minutes", 120)
    return minutes * 60.0 if minutes > 0 else None


def qa_rail_wait_budget_s() -> float | None:
    """Wait budget (s) for fail-soft QA rails, or ``None`` to stay legacy.

    poindexter#914 P2 caller migration. QA rails are the first group to opt
    into admission because they are the cheapest to skip and the most
    expensive to block: a rail queued behind an image render waits on a
    ~230s p90 hold (``gpu_lease_stats``, 07-26..29 soak) and may burn the
    full 900s lock ceiling, while the rail's own work is seconds — the
    ``qa_ragas_judge`` p90 over 336 samples is 18.4s.

    ``0`` disables the budget (back to the unbounded legacy contract), which
    is also the escape hatch if skipping proves too aggressive in practice.
    The default is deliberately larger than a typical writer hold but smaller
    than an image-render hold, so a rail waits behind ordinary LLM traffic and
    skips behind a render.
    """
    budget = _cfg_float("gpu_sched_qa_rail_max_wait_s", 45.0)
    return budget if budget > 0 else None


def media_wait_budget_s() -> float | None:
    """Wait budget (s) for the fail-soft media stages, or ``None`` for legacy.

    poindexter#914 P2 caller migration, group 2. Same contract as
    :func:`qa_rail_wait_budget_s`, different number: these stages hold the
    GPU far longer than a QA rail, so the budget sits higher.

    All three media stages degrade without failing the post — the scripts
    stage logs "non-fatal" and continues, both video stages return ``None``
    and ship the post without a shot list — so skipping one under contention
    costs a nice-to-have, while blocking burns the 900s lock ceiling on an
    article that is otherwise finished.

    The default sits in the measured gap (``gpu_lease_stats``, 07-26..30):
    ABOVE ordinary LLM traffic they should queue behind (``generate_content``
    p90 105.3s) and BELOW every long holder they should skip behind —
    ``qa_rewrite`` 210.5s, ``featured_image`` 228.7s, ``inline_image_batch``
    240.0s, ``media_render`` 383.5s. ``0`` restores the unbounded legacy
    contract.
    """
    budget = _cfg_float("gpu_sched_media_max_wait_s", 120.0)
    return budget if budget > 0 else None


def operator_image_wait_budget_s() -> float | None:
    """Wait budget (s) for operator single-image renders, or ``None`` for legacy.

    poindexter#914 P2 caller migration, group 3 — the ``ImageService``
    generate path behind ``poindexter tasks regen-image`` / ``add-image``
    (``POST /api/tasks/{id}/generate-image`` was also one until it was
    retired to a 410 on 2026-09-28). Unlike groups 1-2 this caller is NOT fail-soft in
    itself: a human asked for an image and is holding an open HTTP request
    for it. What bounds it is the client, not the work — the CLI/API budget
    is ``post_edit_regen_image_timeout_s`` (300s) and the render alone can
    take most of ``image_render_timeout_seconds`` (300s). So a wait longer
    than this is not patience, it is a guaranteed client-side timeout with
    the GPU work thrown away at the end of it.

    Sized from the same soak (``gpu_lease_stats``, 07-26..30) as the media
    budget, one notch up: ABOVE the ordinary LLM traffic an operator should
    simply wait behind (``generate_content`` p90 105.3s) and BELOW every long
    holder where waiting cannot finish inside the client budget anyway
    (``qa_rewrite`` 210.5s, ``featured_image`` 228.7s, ``inline_image_batch``
    240.0s, ``media_render`` 383.5s). Behind one of those the operator gets
    an immediate, honest "GPU busy, holder ETA ~230s" they can act on instead
    of a 300s hang ending in a bare timeout.

    ``0`` restores the unbounded legacy contract.
    """
    budget = _cfg_float("gpu_sched_operator_image_max_wait_s", 150.0)
    return budget if budget > 0 else None


def _cfg_bool(key: str, default: bool) -> bool:
    """Read a bool from site_config (DB) with fallback.

    Same fail-loud-but-recover pattern as :func:`_cfg_int`.
    """
    try:
        return _sc().get_bool(key, default)
    except Exception as exc:
        _emit_cfg_fetch_finding("bool", key, default, exc)
        return default


# ---------------------------------------------------------------------------
# Device scoping (poindexter#3457 Phase 2)
# ---------------------------------------------------------------------------
#
# The lock exists to stop two workloads contending for the SAME CARD's VRAM.
# One global key therefore over-serialises: the QA judges are pinned to GPU 1
# while renders run on GPU 0, yet they queue behind each other. Measured over
# 7 days that cost 238 `gpu_lock_timeout` findings at the 45s admission budget
# and 73 `qa_rail_degraded`.
#
# The invariant is: **serialise iff the device sets intersect.** Everything
# here computes that. VRAM contention is a property of a CARD, not of what
# serves on it — which is what makes this survive a swap from Ollama to vLLM,
# a move to a managed API (empty set → no lock), or a second node.
#
# SHIPS INERT: `gpu_lock_per_device_enabled` defaults false, and even when
# enabled the default scope map gives `llm_primary` both cards, so every scope
# still overlaps and behaviour is unchanged. See
# docs/superpowers/specs/2026-08-28-gpu-lock-device-scoping-design.md.

#: Roles, not backends. `render`/`qa_judge`/`llm_primary` stay meaningful
#: across Ollama → vLLM → Bedrock; only the card list changes.
DEFAULT_GPU_LOCK_SCOPES: dict[str, list[int]] = {
    "render": [0],
    "qa_judge": [1],
    # Phase 3: ollama-primary is UUID-pinned to GPU 0 by
    # scripts/linux/ollama-primary.sh, which refuses to start unpinned — so
    # this [0] is ENFORCED, not merely declared. Widen it back to [0, 1] the
    # moment that pin is removed, or the lock stops serialising primary
    # against the judge while the hardware still lets them collide.
    "llm_primary": [0],
}


def _gpu_lock_scoping_enabled() -> bool:
    return _cfg_bool("gpu_lock_per_device_enabled", False)


def _running_in_container() -> bool:
    """True when this process's hostname is a container id, not a host name."""
    try:
        import os

        if os.path.exists("/.dockerenv"):
            return True
        with open("/proc/1/cgroup", encoding="utf-8") as fh:
            blob = fh.read()
        return "docker" in blob or "containerd" in blob or "kubepods" in blob
    except Exception:  # noqa: BLE001
        # silent-ok: this swallow PRODUCES the safe answer rather than hiding a
        # hazard — "cannot classify" returns True, which forces the explicit
        # gpu_lock_node_id and falls back to the whole-GPU lock. Warning here
        # would also spam: this runs on every lock acquire.
        return True


def gpu_lock_node_id() -> str:
    """Identity of the machine whose cards we are locking. Empty ⇒ unusable.

    A GPU index is only unique WITHIN a host: node A's GPU 0 and node B's GPU 0
    are different physical cards, so the key must carry the node.

    **A CONTAINER HOSTNAME IS NOT A NODE IDENTITY** — and defaulting to one was
    a real bug, caught on 2026-08-29 before it did damage. `socket.gethostname()`
    inside a container returns the container id, so poindexter-worker and
    poindexter-prefect-worker — two containers driving the SAME two cards —
    derived completely different keys:

        pop-os        gpu0=10738779002   (the host)
        4cca811f97a6  gpu0=9614431085    (worker)
        c7648be9330d  gpu0=9052941511    (prefect-worker)

    Different keys for one card means NO mutual exclusion between them, which
    is precisely the CUDA OOM this lock exists to prevent. Worse, a container id
    changes on every recreate, so the keys would drift silently.

    So: an explicit ``gpu_lock_node_id`` wins; a bare host (no container) may
    use its hostname; a containerised process with no explicit setting returns
    "" and the caller must fall back to the whole-GPU key. Fail closed —
    over-serialising costs throughput, mis-splitting costs a card.
    """
    explicit = _sc_get("gpu_lock_node_id", "").strip()
    if explicit:
        return explicit
    if _running_in_container():
        logger.warning(
            "[GPU] device scoping needs an explicit app_settings."
            "gpu_lock_node_id when running in a container — a container "
            "hostname is per-container and changes on recreate, so sibling "
            "containers would derive DIFFERENT keys for the SAME card and "
            "lose mutual exclusion. Falling back to the whole-GPU lock."
        )
        return ""
    try:
        import socket

        return socket.gethostname() or "localhost"
    except Exception:  # noqa: BLE001 — identity must never raise in the hot path
        # NOT silent-ok: if one process resolves a hostname and another falls
        # back here, the two compute DIFFERENT keys for the SAME card and lose
        # mutual exclusion entirely. Rare, but it is the failure this whole
        # design exists to prevent, so it must be visible. Set
        # `gpu_lock_node_id` explicitly to remove the dependency.
        logger.warning(
            "[GPU] hostname lookup failed — falling back to node id "
            "'localhost'. If another process on this host resolves a real "
            "hostname it will derive different lock keys and the GPU lock "
            "stops being mutually exclusive. Set app_settings.gpu_lock_node_id.",
            exc_info=True,
        )
        return "localhost"


def device_lock_key(node_id: str, gpu_index: int) -> int:
    """Advisory-lock key for one physical card.

    Derived rather than enumerated so a new card needs no new constant. Sits
    far above the sibling int32 namespaces (`_SOCIAL_POST_LOCK_NS` 0x50AC,
    `_MEDIA_DISPATCH_LOCK_NS` 0x4D44), matching the "stable arbitrary, distinct
    from the others" convention.

    A hash collision between two devices would merge their scopes — i.e.
    OVER-serialise. That is the safe direction (costs throughput, never
    correctness), which is why a plain crc32 is good enough here.
    """
    import zlib

    digest = zlib.crc32(f"{node_id}:{gpu_index}".encode()) & 0xFFFFFFFF
    return GPU_ADVISORY_LOCK_KEY + 1 + digest


# poindexter#1018 — name the holder in the 503.
#
# An operator image action that loses the race used to fail with
# "timed out ... waiting for in-process holder None (None)", because
# ``_current_owner`` describes THIS process and a cross-process holder is by
# definition somewhere else. "holder None" reads like a wedge, so the operator
# pauses the Prefect deployment to clear a lock that was simply in use.
#
# Postgres already knows who holds it: the advisory lock sits on a dedicated
# connection, so stamping that connection's ``application_name`` makes the
# holder self-describing, and any waiter can read it back out of
# ``pg_stat_activity``. No new table, and no second lifecycle to keep in sync
# with the lock's own.
_HOLDER_TAG_PREFIX = "poindexter-gpu"


def _holder_tag(
    owner: str | None, phase: str | None, task_id: str | None,
) -> dict[str, str]:
    """``server_settings`` stamping the advisory-lock connection.

    Postgres truncates ``application_name`` at NAMEDATALEN (63 bytes), so keep
    it short and put the most useful fields first.
    """
    import os

    parts = [_HOLDER_TAG_PREFIX, str(owner or "?"), str(phase or "?")]
    if task_id:
        parts.append(str(task_id)[:8])
    parts.append(f"pid{os.getpid()}")
    return {"application_name": ":".join(parts)[:63]}


def _parse_holder_tag(application_name: str) -> str:
    """Human phrasing for a tag this module wrote; pass anything else through."""
    if not application_name.startswith(_HOLDER_TAG_PREFIX + ":"):
        return application_name or "an untagged session"
    bits = application_name.split(":")[1:]
    owner = bits[0] if bits else "?"
    phase = bits[1] if len(bits) > 1 else "?"
    tail = " ".join(bits[2:])
    return f"{owner} (phase={phase}{' ' + tail if tail else ''})"


def parse_holder_tag_fields(application_name: str) -> dict[str, Any]:
    """Structured read of a holder tag — the machine-readable ``_parse_holder_tag``.

    Returns ``owner``/``phase``/``task_id``/``pid`` (any of which may be None
    for a session this module did not tag). An UNTAGGED holder is still a
    holder: it comes back as ``owner=None`` with the raw ``application_name``,
    never dropped. "Someone is holding it and won't say who" is a materially
    different answer from "nobody is holding it", and collapsing the two is
    the whole bug this function exists to stop repeating.
    """
    raw = application_name or ""
    out: dict[str, Any] = {
        "owner": None,
        "phase": None,
        "task_id": None,
        "pid": None,
        "application_name": raw,
    }
    if not raw.startswith(_HOLDER_TAG_PREFIX + ":"):
        return out
    bits = raw.split(":")[1:]
    if bits:
        out["owner"] = bits[0] or None
    if len(bits) > 1:
        out["phase"] = bits[1] or None
    for bit in bits[2:]:
        if bit.startswith("pid") and bit[3:].isdigit():
            out["pid"] = int(bit[3:])
        elif out["task_id"] is None:
            out["task_id"] = bit
    return out


# How long a holder has held the lock, measured from the LATER of the
# connection's start and its last state change.
#
# Both holder shapes take the lock and then stop issuing queries for its
# duration — gpu_scheduler on a dedicated connection that does nothing else
# until unlock, the brain's probes inside an `async with pool.acquire()` that
# runs the HTTP call off-connection — so `state_change` lands on the acquire
# itself and is the truer number. `backend_start` alone would report a pooled
# connection's whole lifetime as hold time (hours, for a brain probe holding
# it for seconds). GREATEST keeps the dedicated case correct too, where the
# two are milliseconds apart. The assumption this rests on is "a holder runs
# no other query while holding"; a future holder that does would under-report,
# which is why it is written down here rather than left in the SQL.
#
# Written inline below rather than interpolated from a constant: an f-string
# around SQL is a bandit B608, and the honest fix for a query with no user
# input is to have nothing to interpolate, not a `# nosec`.

# Every GPU holder — scoped or not — holds the BASE key: an unscoped caller
# takes it exclusively, a device-scoped one takes it shared (see
# _acquire_pg_advisory_lock). So one filter on the base key enumerates every
# holder without having to know the unbounded set of device keys.
#
# `exclusive_keys` names the keys held in ExclusiveLock mode, which is what
# admission needs to decide whether a holder blocks a caller
# (pg_holder_blocks). `exclusive` alone cannot answer that: a scoped holder
# (shared base + exclusive device key) and an unscoped one (exclusive base)
# both read `exclusive=true`, and only the unscoped one blocks a scoped caller
# on another card.
_PG_HOLDERS_SQL = """
WITH holders AS (
    SELECT DISTINCT l.pid
      FROM pg_locks l
     WHERE l.locktype = 'advisory' AND l.objsubid = 1 AND l.granted
       AND ((l.classid::bigint << 32) | l.objid::bigint) = $1
)
SELECT a.pid                                          AS backend_pid,
       coalesce(a.application_name, '')                AS app,
       host(a.client_addr)                             AS client_addr,
       EXTRACT(EPOCH FROM (now() - GREATEST(a.backend_start, a.state_change)))
                                                       AS held_for_s,
       array_agg(DISTINCT ((l.classid::bigint << 32) | l.objid::bigint))
                                                       AS keys,
       array_agg(DISTINCT ((l.classid::bigint << 32) | l.objid::bigint))
           FILTER (WHERE l.mode = 'ExclusiveLock')     AS exclusive_keys,
       bool_or(l.mode = 'ExclusiveLock')               AS exclusive
  FROM holders h
  JOIN pg_stat_activity a ON a.pid = h.pid
  JOIN pg_locks l ON l.pid = h.pid
                 AND l.locktype = 'advisory'
                 AND l.objsubid = 1
                 AND l.granted
 GROUP BY a.pid, a.application_name, a.client_addr, a.backend_start, a.state_change
 ORDER BY GREATEST(a.backend_start, a.state_change)
"""


async def list_pg_holders(dsn: str | None = None) -> list[dict[str, Any]]:
    """Who holds the GPU right now, ACROSS processes — Postgres as the truth.

    ``_current_owner`` answers only for the calling process, so every consumer
    outside the holding process (the console route, an operator error message,
    admission's ETA gate) read it as "nobody" while a render in another
    container held the card. Postgres already knows: the advisory lock sits on
    a connection this module stamps with ``_holder_tag``, so the holder is
    self-describing and any process can read it back.

    Fail-soft and honest-empty: every failure path returns ``[]``, and an
    empty list means "no holder found", never "the query broke" — callers that
    need to tell those apart should look at the log.

    Hermetic under pytest, same posture as ``gpu_lease_stats._connect``:
    ``resolve_database_url()`` reads bootstrap.toml, which on an operator box
    resolves the REAL prod DSN, so a unit test that merely times out a lock
    would open a live connection and grade prod state. Tests that exercise
    this function monkeypatch it (or ``_PG_HOLDERS_SQL``'s caller) directly.
    """
    import os

    if "PYTEST_CURRENT_TEST" in os.environ:
        return []
    try:
        import asyncpg  # type: ignore[import-untyped]

        from poindexter.brain.bootstrap import (
            resolve_database_url,  # type: ignore[import-untyped]
        )
    except ImportError:
        logger.debug("[GPU] asyncpg/brain.bootstrap unavailable — no holder lookup")
        return []

    resolved = dsn or resolve_database_url()
    if not resolved:
        return []

    try:
        conn = await asyncio.wait_for(asyncpg.connect(resolved), timeout=5.0)
    except Exception as exc:  # noqa: BLE001
        # silent-ok: an unreachable DB renders as "no holder" in the console,
        # exactly as the waiter mirror does; the panel's freshness chip is the
        # staleness signal.
        logger.debug("[GPU] holder lookup connect failed: %s", describe_exception(exc))
        return []
    try:
        rows = await asyncio.wait_for(
            conn.fetch(_PG_HOLDERS_SQL, GPU_ADVISORY_LOCK_KEY), timeout=5.0
        )
    except Exception as exc:  # noqa: BLE001
        # silent-ok: same posture — diagnostics must never raise into a caller
        # that is only trying to render a panel.
        logger.debug("[GPU] holder lookup query failed: %s", describe_exception(exc))
        return []
    finally:
        try:
            await conn.close()
        except Exception:  # noqa: BLE001
            # silent-ok: closing a short-lived diagnostic connection.
            pass

    holders: list[dict[str, Any]] = []
    for r in rows:
        fields = parse_holder_tag_fields(r["app"] or "")
        held = r["held_for_s"]
        holders.append(
            {
                "owner": fields["owner"],
                "phase": fields["phase"],
                "task_id": fields["task_id"],
                "pid": fields["pid"],
                "backend_pid": int(r["backend_pid"]),
                "client_addr": r["client_addr"],
                "application_name": fields["application_name"],
                "held_for_s": max(0.0, float(held)) if held is not None else None,
                "keys": [int(k) for k in (r["keys"] or [])],
                # NULL when every key is held shared (the FILTER matched no row).
                "exclusive_keys": [int(k) for k in (r["exclusive_keys"] or [])],
                "exclusive": bool(r["exclusive"]),
            }
        )
    return holders


def pg_holder_blocks(holder: dict[str, Any], want_keys: Collection[int]) -> bool:
    """Would ``holder`` (a ``list_pg_holders`` row) block a caller taking ``want_keys``?

    Mirrors the lock modes ``_acquire_pg_advisory_lock`` takes. An unscoped
    caller (``want_keys == [GPU_ADVISORY_LOCK_KEY]``) takes the base key
    EXCLUSIVELY, so any holder of it blocks, in either mode. A scoped caller
    takes the base key SHARED plus its device keys exclusively, so it is
    blocked only by an exclusive holder of the base key, or by any holder of
    one of its own device keys.

    That is what keeps a GPU-1 judge from being refused behind a GPU-0
    render: the render shares the base key and holds only GPU 0's device
    key, which the judge never asks for. It also skips a scoped WAITER, which
    holds the base key shared while it queues for its device key and so looks
    like a holder in ``list_pg_holders``, since it holds nothing a scoped
    caller conflicts with.

    ``want_keys`` empty means the caller takes no lock and nobody blocks it.
    A row missing ``exclusive_keys`` counts as holding everything shared:
    admission then under-counts blockers, which fails toward "grant".
    """
    want = {int(k) for k in want_keys}
    if not want:
        return False
    held = {int(k) for k in (holder.get("keys") or [])}
    if want == {GPU_ADVISORY_LOCK_KEY}:
        return GPU_ADVISORY_LOCK_KEY in held
    exclusive = {int(k) for k in (holder.get("exclusive_keys") or [])}
    return GPU_ADVISORY_LOCK_KEY in exclusive or bool(held & want)


def _holder_stats_key(holder: dict[str, Any]) -> tuple[str, str] | None:
    """The ``gpu_lease_stats`` key a Postgres holder's tag maps to, or None.

    ``lock()`` records releases under ``(owner, phase or owner)``, so a tag
    whose phase is missing (or the ``?`` placeholder ``_holder_tag`` writes
    for one) maps to the owner. An untagged session has no key: nothing
    profiles it, so admission cannot estimate its remaining time.
    """
    owner = holder.get("owner")
    if not owner or owner == "?":
        return None
    phase = holder.get("phase")
    if not phase or phase == "?":
        phase = owner
    return (str(owner), str(phase))


async def _describe_pg_holder(dsn: str, keys: list[int]) -> str:
    """Who currently holds ``keys``, phrased for the operator's error message.

    Deliberately NOT ``list_pg_holders``, despite the family resemblance: this
    one is scoped to the CALLER'S OWN keys ("who is blocking *me*", which on a
    device-scoped rig is a different and smaller set than "who holds a GPU"),
    and it runs on an already-failing path where the caller supplies the DSN it
    was using. ``list_pg_holders`` answers the panel's question instead — every
    holder, resolved from the base key — and is hermetic under pytest.

    Best-effort and fail-soft: this runs on a path that is ALREADY failing, so
    any error here must degrade the message rather than replace the timeout
    with a diagnostics crash.
    """
    try:
        import asyncpg

        conn = await asyncio.wait_for(asyncpg.connect(dsn), timeout=5.0)
    except Exception:  # noqa: BLE001
        # silent-ok: diagnostics only — the caller still raises the timeout,
        # it just keeps the generic wording.
        return "another process holds the GPU lock (holder unidentified)"
    try:
        rows = await asyncio.wait_for(
            conn.fetch(
                """
                SELECT a.application_name AS app,
                       a.pid              AS pid,
                       EXTRACT(EPOCH FROM (now() - a.backend_start))::int AS held_s
                  FROM pg_locks l
                  JOIN pg_stat_activity a ON a.pid = l.pid
                 WHERE l.locktype = 'advisory'
                   AND l.granted
                   AND l.objsubid = 1
                   AND ((l.classid::bigint << 32) | l.objid::bigint) = ANY($1::bigint[])
                 ORDER BY a.backend_start
                """,
                list(keys),
            ),
            timeout=5.0,
        )
    except Exception:  # noqa: BLE001
        # silent-ok: same as above — never let the diagnostic query mask the
        # timeout it is describing.
        return "another process holds the GPU lock (holder query failed)"
    finally:
        try:
            await conn.close()
        except Exception:  # noqa: BLE001
            # silent-ok: closing a short-lived diagnostic connection.
            pass
    if not rows:
        # The holder released between our timeout and this query — a race we
        # lost by a hair, not a wedge. Say so; it is the difference between
        # "retry" and "go restart the worker".
        return (
            "the GPU lock was held for the whole wait but is free now — "
            "a busy pipeline, not a wedge; retry"
        )
    described = "; ".join(
        f"{_parse_holder_tag(r['app'] or '')} held {r['held_s']}s"
        for r in rows[:3]
    )
    return f"held by {described}"


def _endpoint_pinned_models() -> frozenset[str]:
    """Models routed to a non-default endpoint by the LiteLLM plugin config.

    This is the SOURCE OF TRUTH for "this model is served somewhere else", so
    reading it here is what makes the unpin case self-correcting: delete the
    override and the model falls back to `llm_primary`, whose set overlaps
    everything, and serialisation returns with no code change.

    Any failure returns empty — every model then resolves to `llm_primary`,
    which overlaps, which serialises. Fail closed.
    """
    raw = _sc_get("plugin.llm_provider.litellm", "")
    if not raw:
        return frozenset()
    try:
        import json

        cfg = json.loads(raw) if isinstance(raw, str) else raw
        overrides = (cfg or {}).get("config", {}).get("model_api_base_overrides")
        if not isinstance(overrides, dict):
            return frozenset()
        # Compare on the bare model name: call sites pass `qwen3-vl:30b` while
        # the override map is keyed `ollama/qwen3-vl:30b`.
        names = set()
        for key in overrides:
            names.add(str(key))
            names.add(str(key).split("/", 1)[-1])
        return frozenset(names)
    except Exception:  # noqa: BLE001 — see docstring; unknown ⇒ shared scope
        # Fail-closed (every model then resolves to llm_primary, which
        # overlaps everything and serialises), but a malformed plugin config
        # is an operator problem and should not be inferred from a silent
        # loss of judge/render concurrency.
        logger.warning(
            "[GPU] could not read model_api_base_overrides — every model will "
            "use the shared scope, so device scoping is inert until this is "
            "fixed", exc_info=True,
        )
        return frozenset()


def resolve_lock_role(owner: str, model: str | None) -> str:
    """Map a caller onto a scope role. Empty string ⇒ the whole-GPU lock.

    Derived from arguments the 18 existing call sites ALREADY pass, so none of
    them change.
    """
    if owner in ("image_gen", "video"):
        return "render"
    if owner == "ollama":
        if model and model in _endpoint_pinned_models():
            return "qa_judge"
        return "llm_primary"
    return ""


def _parse_scope_map(raw: str) -> dict[str, list[int]]:
    """Parse a ``gpu_lock_scopes`` row. Raises on anything malformed."""
    import json

    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise ValueError("gpu_lock_scopes must be a JSON object")
    out: dict[str, list[int]] = {}
    for role, idxs in parsed.items():
        out[str(role)] = [int(i) for i in idxs]
    return out


def _configured_scopes() -> dict[str, list[int]]:
    raw = _sc_get("gpu_lock_scopes", "").strip()
    if not raw:
        return DEFAULT_GPU_LOCK_SCOPES
    try:
        return _parse_scope_map(raw)
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "[GPU] gpu_lock_scopes unparseable (%s) — using defaults", exc
        )
        return DEFAULT_GPU_LOCK_SCOPES


def resolve_lock_keys(owner: str, model: str | None) -> list[int]:
    """Advisory-lock keys this caller must hold, ascending.

    Returns ``[GPU_ADVISORY_LOCK_KEY]`` — today's exact behaviour — whenever
    scoping is off or the scope cannot be resolved. An EMPTY list means the
    caller occupies no GPU (managed API / serverless / CPU) and takes no lock
    at all.

    Fail closed: an unknown owner, an unknown role, or a malformed map all
    fall back to the single whole-GPU key. Wrong-but-serialised costs
    throughput; wrong-and-split costs a CUDA OOM.
    """
    if not _gpu_lock_scoping_enabled():
        return [GPU_ADVISORY_LOCK_KEY]
    role = resolve_lock_role(owner, model)
    if not role:
        # Unknown owner: block every card rather than take a key nobody else
        # holds. See _all_device_keys.
        return _all_device_keys()
    scopes = _configured_scopes()
    if role not in scopes:
        logger.warning(
            "[GPU] role %r missing from gpu_lock_scopes — taking EVERY device "
            "key (fail-closed)", role,
        )
        return _all_device_keys()
    indexes = scopes[role]
    if not indexes:
        return []  # no GPU: deliberately unserialised
    node = gpu_lock_node_id()
    if not node:
        # No trustworthy node identity ⇒ do not split. See gpu_lock_node_id.
        return [GPU_ADVISORY_LOCK_KEY]
    return sorted({device_lock_key(node, int(i)) for i in indexes})


def _all_device_keys() -> list[int]:
    """Every device key on this node — the maximally-exclusive set.

    This is what an UNRESOLVABLE caller must take. Returning the whole-GPU key
    instead was a real bug (observed live 2026-08-31): once some callers are
    scoped, the base key excludes nobody — it is simply a third key, and a
    caller holding it runs concurrently with a scoped render on the same card.
    "Fail closed" has to mean "block everyone", not "take the old key".
    """
    node = gpu_lock_node_id()
    if not node:
        return [GPU_ADVISORY_LOCK_KEY]
    idxs: set[int] = set()
    for indexes in _configured_scopes().values():
        idxs.update(int(i) for i in indexes)
    if not idxs:
        return [GPU_ADVISORY_LOCK_KEY]
    return sorted({device_lock_key(node, i) for i in idxs})


# ---------------------------------------------------------------------------
# Ollama instance placement (2026-09-25)
# ---------------------------------------------------------------------------
#
# The scope map says which CARDS each role occupies, and the lock reads it by
# role. The cold-load VRAM guard (services.llm_providers.coldload_guard) needs
# the same claim looked up by the Ollama INSTANCE a call is about to hit, to
# answer "will this load land on the render GPU?" before it runs the render
# reclaim ladder. Without an answer it ran the ladder for every big cold load,
# including the 19.6 GB judge cold-loading on the GPU-1-pinned :11435 instance
# in the middle of renders: RIFE and chatterbox unloaded, ComfyUI sent /free
# (and once restarted), wan / image-gen / stable-audio queued for restarts, all
# to clear a card the judge never touches.
#
# Keyed on the instance's base URL, never on a model name. A pin applies to a
# whole Ollama server (CUDA_VISIBLE_DEVICES on its systemd unit), so a model
# moved between instances takes its answer with it and no list of model names
# can go stale. Every "don't know" returns None, and a caller treats None
# exactly as it did before this section existed.

#: Host names that reach the same host port. ``localize_url`` in the brain
#: rewrites these to ``host.docker.internal`` for the same reason.
_LOOPBACK_HOST_ALIASES = ("localhost", "127.0.0.1")


def _canonical_base_url(url: str | None) -> str:
    """Comparable identity of a base URL; ``""`` when blank.

    Case and a trailing slash never name a different instance, and
    ``localhost`` / ``127.0.0.1`` name the host port a container reaches as
    ``host.docker.internal``. Nothing else is folded: a false match would
    borrow another instance's cards.
    """
    text = str(url or "").strip().rstrip("/").lower()
    for alias in _LOOPBACK_HOST_ALIASES:
        text = text.replace(f"://{alias}:", "://host.docker.internal:")
    return text


def ollama_host_role(api_base: str | None) -> str:
    """Scope role of the Ollama instance at ``api_base``; ``""`` when unknown.

    ``ollama_base_url`` (the primary) is ``llm_primary`` and
    ``ollama_vision_base_url`` (the judge-pinned second instance) is
    ``qa_judge``. Any other URL is unknown. The primary wins a tie: a vision
    URL that points back at the primary names the same server, which shares
    the primary's cards (``pinned_api_base_for`` treats an override pointing
    back at the default endpoint the same way).
    """
    host = _canonical_base_url(api_base)
    if not host:
        return ""
    from poindexter.services.bootstrap_defaults import DEFAULT_OLLAMA_URL

    primary = _canonical_base_url(
        _sc_get("ollama_base_url", "") or DEFAULT_OLLAMA_URL,
    )
    if host == primary:
        return "llm_primary"
    judge = _canonical_base_url(_sc_get("ollama_vision_base_url", ""))
    if judge and host == judge:
        return "qa_judge"
    return ""


def _placement_scopes() -> dict[str, list[int]] | None:
    """The scope map as a claim about hardware, or ``None`` when it is not one.

    Trusted only while ``gpu_lock_per_device_enabled`` is on. Turning that on
    is the last step of the scoping rollout, after each narrowed role's pin is
    verified; before then the SHIPPED map (two cards) describes the operator
    box, not necessarily this one. Unlike the lock, a malformed row gives
    ``None`` rather than the defaults: nothing here serialises anything, so a
    row that cannot be read must not be read as a split.
    """
    if not _gpu_lock_scoping_enabled():
        return None
    raw = _sc_get("gpu_lock_scopes", "").strip()
    if not raw:
        return DEFAULT_GPU_LOCK_SCOPES
    try:
        return _parse_scope_map(raw)
    except Exception:  # noqa: BLE001
        # silent-ok: the lock reads this same row on every acquire and warns
        # there (_configured_scopes); None sends the caller down its
        # pre-placement path, which is the safe one.
        return None


def ollama_host_devices(api_base: str | None) -> frozenset[int] | None:
    """Cards the Ollama instance at ``api_base`` loads models onto.

    ``None`` means unknown: the URL names no configured instance, its role is
    missing from ``gpu_lock_scopes``, or the map is not a trusted hardware
    claim (see :func:`_placement_scopes`). An empty set is the lock's
    "occupies no GPU".
    """
    scopes = _placement_scopes()
    if scopes is None:
        return None
    role = ollama_host_role(api_base)
    if not role or role not in scopes:
        return None
    return frozenset(int(i) for i in scopes[role])


def render_devices() -> frozenset[int] | None:
    """Cards the render reclaim ladder frees, or ``None`` when unknown.

    ``gpu_lock_scopes["render"]`` is where the media sidecars run and
    ``pipeline_gpu_index`` is the card the ladder itself measures. Both name
    the render GPU; if they ever disagree the union keeps every card either
    one claims, which errs toward "a load there might land beside the
    sidecars", i.e. toward reclaiming.
    """
    scopes = _placement_scopes()
    if scopes is None or "render" not in scopes:
        return None
    cards = {int(i) for i in scopes["render"]}
    cards.add(_cfg_int("pipeline_gpu_index", 0))
    return frozenset(cards)


def resolve_session_devices(owner: str, model: str | None) -> list[int]:
    """Cards a GPU session's work ran on, ascending. Its economics row reads these.

    ``gpu_task_sessions`` records each task session's card model, power and
    utilisation. Once device scoping split the box, "the GPU" stopped being
    one card: the judge instance runs on GPU 1 while ``pipeline_gpu_index``
    names GPU 0, so reading the pipeline card for every session recorded
    3090 work as 5090 work, at the 5090's draw.

    The answer follows the claim the lock follows. With scoping on, the
    session's role names its cards in ``gpu_lock_scopes``. A caller the lock
    cannot place (an unknown owner, or a role missing from the map) takes
    every device key, so it is attributed to every card the map names. ``[]``
    means the role occupies no GPU, and the row then carries no GPU figures.
    When the map is not a trusted hardware claim (scoping off, or a row that
    will not parse; see :func:`_placement_scopes`) the answer is the single
    card the scheduler has always read, ``pipeline_gpu_index``.
    """
    scopes = _placement_scopes()
    if scopes is None:
        return [_cfg_int("pipeline_gpu_index", 0)]
    role = resolve_lock_role(owner, model)
    if role and role in scopes:
        return sorted({int(i) for i in scopes[role]})
    every = sorted({int(i) for indexes in scopes.values() for i in indexes})
    # A map that names no cards at all sends the lock back to the legacy
    # whole-GPU key (_all_device_keys), and the pipeline card is what that
    # key has always stood for here.
    return every or [_cfg_int("pipeline_gpu_index", 0)]


@dataclass(frozen=True)
class _SessionGpuSample:
    """The GPU figures one ``gpu_task_sessions`` row records. ``None`` = unknown."""

    gpu_model: str | None = None
    avg_utilization_pct: float | None = None
    avg_power_watts: float | None = None
    peak_power_watts: float | None = None


def _values_by_card(series: list[dict[str, Any]] | None) -> dict[int, float]:
    """``{gpu index: value}`` from an instant vector labelled ``gpu``.

    A series with no readable ``gpu`` label or value is left out, so its card
    counts as unread and any figure that needed it stays ``None``.
    """
    out: dict[int, float] = {}
    for item in series or []:
        try:
            index = int(item["metric"]["gpu"])
            value = float(item["value"][1])
        except (KeyError, IndexError, TypeError, ValueError):
            continue
        # A "NaN" or "+Inf" sample parses as a float, and storing it would
        # carry into the row's kWh and cost.
        if math.isfinite(value):
            out[index] = value
    return out


def _names_by_card(series: list[dict[str, Any]] | None) -> dict[int, str]:
    """``{gpu index: product name}`` from the exporter's ``nvidia_gpu_info``."""
    out: dict[int, str] = {}
    for item in series or []:
        labels = item.get("metric") or {}
        name = str(labels.get("name") or "").strip()
        try:
            index = int(labels["gpu"])
        except (KeyError, TypeError, ValueError):
            continue
        if name:
            out.setdefault(index, name)
    return out


# Set once this process has said the exporter serves no ``nvidia_gpu_info``,
# so a stale exporter image costs one warning rather than one per release.
_warned_no_gpu_info = False


def _emit_cfg_fetch_finding(
    kind: str, key: str, default: Any, exc: BaseException,
) -> None:
    """Log + emit a finding when SiteConfig.get_{int,float} raises.

    Called from the scheduler's hot path so this function never raises
    or blocks. Dedup key is keyed on (kind, key) so a transient
    SiteConfig outage during a 5s scheduler tick produces one
    operator-visible finding per affected setting rather than one per
    tick.
    """
    logger.warning(
        "[gpu_scheduler] SiteConfig.get_%s(%r) raised %s: %s — "
        "falling back to default %r",
        kind, key, type(exc).__name__, exc, default,
    )
    try:
        from poindexter.utils.findings import emit_finding
        emit_finding(
            source="gpu_scheduler.cfg_fetch",
            kind="site_config_read_failed",
            severity="warn",
            title=f"gpu_scheduler cannot read {key} from SiteConfig",
            body=(
                f"SiteConfig.get_{kind}({key!r}) raised "
                f"{type(exc).__name__}: {exc}. The scheduler fell back "
                f"to its hardcoded safety default ({default!r}) so the "
                "GPU lock lifecycle stays intact, but the operator's "
                "tuned value is not in effect. Investigate the DB pool "
                "/ app_settings cache + restart the worker if site_config "
                "drift persists."
            ),
            dedup_key=f"gpu_scheduler_cfg_{kind}_{key}",
        )
    except Exception:
        # silent-ok: this IS the finding path (site_config_read_failed above) —
        # a failure emitting it can't be surfaced without recursing, and the
        # observability path must never gate the scheduler.
        logger.debug(
            "[gpu_scheduler] emit_finding for site_config_read_failed unavailable",
            exc_info=True,
        )


# Priority classes for the in-process wait queue (poindexter#914 P1, spec §2):
# pipeline (graph nodes) > operator (console/MCP-triggered) > background
# (scheduled jobs: taps, SEO, newsletter). Lower rank wakes first. Unknown
# strings map to the pipeline rank — a typo must never demote a graph node.
_PRIORITY_RANKS: dict[str, int] = {"pipeline": 0, "operator": 1, "background": 2}


def _default_aging_seconds() -> int:
    return _cfg_int("gpu_sched_aging_seconds", 300)


@dataclass
class _GateWaiter:
    rank: int
    seq: int
    enqueued: float
    fut: "asyncio.Future[bool]" = field(compare=False)


class _PriorityGate:
    """asyncio.Lock-compatible gate with priority-class wakeup + aging.

    Surface-identical to ``asyncio.Lock`` (``acquire``/``release``/``locked``)
    because ``lock()`` and several tests use exactly that trio — including
    direct ``gpu._lock.acquire()`` pokes, which enter at the default (pipeline)
    rank. **Neutrality proof (P1):** every legacy caller acquires at one rank,
    so the wake order is ``(rank, seq)`` with a constant rank — strict FIFO,
    behaviorally identical to ``asyncio.Lock``. Priority only reorders once
    callers opt into ``gpu.lock(..., priority=...)`` classes.

    Aging (spec §2): a parked waiter's effective rank drops by 1 per full
    ``gpu_sched_aging_seconds`` waited (floored at 0), so a ``background``
    waiter is eventually promoted past a stream of later ``pipeline`` arrivals
    — starvation-proof without ever jumping a same-rank elder (ties break on
    enqueue sequence). The aging window is read lazily at each wake so the DB
    setting applies without a restart; tests inject their own callable.
    """

    def __init__(self, *, aging_seconds: Callable[[], int] | None = None):
        self._held = False
        self._waiters: list[_GateWaiter] = []
        self._seq = itertools.count()
        self._aging_seconds = aging_seconds or _default_aging_seconds

    def locked(self) -> bool:
        return self._held

    async def acquire(self, *, rank: int = 0) -> bool:
        if not self._held and not self._waiters:
            self._held = True
            return True
        waiter = _GateWaiter(
            rank=rank,
            seq=next(self._seq),
            enqueued=time.monotonic(),
            fut=asyncio.get_running_loop().create_future(),
        )
        self._waiters.append(waiter)
        try:
            await waiter.fut
        except asyncio.CancelledError:
            if waiter.fut.done() and not waiter.fut.cancelled():
                # The grant landed concurrently with our cancellation (the
                # classic asyncio.Lock race): we technically held the gate for
                # an instant — hand it straight to the next waiter so the
                # grant chain never wedges.
                self._held = False
                self._wake_next()
            else:
                self._discard(waiter)
            raise
        return True

    def release(self) -> None:
        if not self._held:
            raise RuntimeError("_PriorityGate.release() called on an unheld gate")
        self._held = False
        self._wake_next()

    def _discard(self, waiter: _GateWaiter) -> None:
        try:
            self._waiters.remove(waiter)
        except ValueError:
            # silent-ok: already dropped by a concurrent _wake_next sweep —
            # double-removal is the expected race, not a fault.
            pass

    def _effective_rank(self, waiter: _GateWaiter, now: float, aging_s: int) -> int:
        if aging_s <= 0 or waiter.rank <= 0:
            return waiter.rank
        promoted = int((now - waiter.enqueued) // aging_s)
        return max(0, waiter.rank - promoted)

    def _wake_next(self) -> None:
        # Sweep waiters whose future is already done (cancelled while parked).
        self._waiters = [w for w in self._waiters if not w.fut.done()]
        if self._held or not self._waiters:
            return
        try:
            aging_s = int(self._aging_seconds())
        except Exception:
            # silent-ok: a broken cfg read degrades to no aging (strict class
            # order); the cfg reader itself already emits the operator finding.
            aging_s = 0
        now = time.monotonic()
        winner = min(
            self._waiters,
            key=lambda w: (self._effective_rank(w, now, aging_s), w.seq),
        )
        self._waiters.remove(winner)
        self._held = True
        winner.fut.set_result(True)


class GPUScheduler:
    """Async-safe GPU resource coordinator with gaming detection.

    Cross-process locking (poindexter#731):
        ``_lock`` (asyncio.Lock) serializes within one Python process. Each
        GPU session also holds ``pg_advisory_lock`` on a dedicated asyncpg
        connection (its ``_PgHold``) for its whole duration. Two containers
        sharing one physical GPU block on this Postgres-level lock even
        though they run in separate processes.

    Concurrent sessions:
        Device scoping lets sessions on different cards run at the same time
        in ONE process. So everything a release needs (gate keys, pg hold,
        acquire time) lives with the session inside ``lock()``, never in an
        instance slot another session can overwrite. The instance attributes
        below are introspection only.
    """

    def __init__(self) -> None:
        # _PriorityGate is asyncio.Lock-surface-compatible; all legacy callers
        # enter at one rank so ordering stays strict FIFO (poindexter#914 P1).
        self._lock = _PriorityGate()
        # Device scoping (#3457 Phase 2): one gate per advisory-lock key. The
        # whole-GPU key maps to ``self._lock`` so the legacy attribute — which
        # tests poke directly — stays the same object. With scoping off there
        # is exactly one gate and one key, i.e. today's behaviour.
        self._gates: dict[int, _PriorityGate] = {GPU_ADVISORY_LOCK_KEY: self._lock}
        #: Every gate key held in this process, ascending (the union across
        #: concurrent sessions). Introspection only: each session releases
        #: the keys it took itself.
        self._held_keys: list[int] = []
        #: Sessions holding their gates AND pg locks, in acquire order.
        #: Admission and the timeout messages read the one that blocks a
        #: caller from here.
        self._sessions: list[_GpuSession] = []
        #: The most recently acquired live session, as scalars. Kept for the
        #: console route, ``status`` and the gaming guard. With concurrent
        #: sessions they describe just one of them.
        self._current_owner: str | None = None  # "ollama", "image_gen", or "video"
        self._current_model: str | None = None
        self._current_phase: str | None = None
        # Lazily-built GPURegistry for admission's free/evictable VRAM reads.
        self._registry: Any = None
        self._acquired_at: float = 0
        self._gaming_detected: bool = False
        self._gaming_paused_since: float = 0
        self._total_gaming_paused_s: float = 0  # cumulative for metrics
        #: Every open pg advisory-lock hold, one per live session, so
        #: ``aclose`` can close them all and ``status`` can report them. Each
        #: holds a dedicated connection. It must NOT be a pool checkout:
        #: session-level advisory locks are released when the connection is
        #: returned to the pool.
        self._pg_holds: list[_PgHold] = []
        # Lazily-initialised shared httpx client. Every public-API call
        # used to spin up a fresh ``httpx.AsyncClient(...)`` for one GET
        # (nvidia-smi exporter, Ollama /api/ps, image-gen /unload) — that's
        # TCP handshake + httpx-init overhead amortised over a single
        # request. With a shared client the underlying connection pool
        # reuses keep-alive sockets across the scheduler's ~5s-cadence
        # ticks, which matters because all four hot-path callers talk
        # to localhost services (the nvidia-smi exporter, Ollama, image-gen
        # server) on a single host port each.
        self._http_client: httpx.AsyncClient | None = None

    def _get_http_client(self) -> httpx.AsyncClient:
        """Return the shared httpx client, building it on first use.

        Per-request timeouts override the conservative default (30s)
        when callers pass ``timeout=`` explicitly, so this single
        client serves the quick health-check and slow Ollama-unload
        paths alike.
        """
        if self._http_client is None or self._http_client.is_closed:
            self._http_client = httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=5.0))
        return self._http_client

    async def aclose(self) -> None:
        """Close shared resources. Idempotent. Called from main.py on app
        shutdown; safe to call when no client was ever built.

        Any pg advisory-lock connection still open (e.g. shutdown during an
        active GPU session) is closed here — Postgres will automatically
        release any session-level advisory locks held by a closing connection.
        """
        if self._http_client is not None and not self._http_client.is_closed:
            await self._http_client.aclose()
        self._http_client = None
        holds, self._pg_holds = self._pg_holds, []
        for hold in holds:
            try:
                await hold.conn.close()
            except Exception:
                # silent-ok: teardown close — the hold is already dropped from
                # the list, so a failed close leaks no usable handle and there
                # is nothing for an operator to act on.
                pass

    # ------------------------------------------------------------------
    # Cross-process pg_advisory_lock helpers (poindexter#731)
    # ------------------------------------------------------------------

    def _gate_for(self, key: int) -> _PriorityGate:
        """In-process gate for one advisory-lock key, created on first use."""
        gate = self._gates.get(key)
        if gate is None:
            gate = self._gates[key] = _PriorityGate()
        return gate

    def _any_gate_locked(self) -> bool:
        """True while any device gate is held.

        Replaces the old ``self._lock.locked()`` reads. Identical when scoping
        is off (one gate); under scoping "is the GPU busy" means "is ANY card
        busy", which is what the console, the status surface and the
        gaming/queue paths all actually mean.
        """
        return any(gate.locked() for gate in self._gates.values())

    async def _acquire_gates(
        self, keys: list[int], *, rank: int, timeout_s: float | None,
    ) -> None:
        """Acquire every in-process gate for ``keys``, ascending, or none.

        **Ascending order is the deadlock proof.** Two callers whose device
        sets overlap always contend on their lowest SHARED key first, so
        neither can end up holding one half of the other's pair. Callers must
        never acquire these gates in any other order.

        **All-or-nothing.** If key *n* times out, the *n-1* already held are
        released in reverse before raising — a partial acquisition would wedge
        every later caller in this process on a lock nobody owns.

        ``keys == []`` means the caller occupies no GPU (managed API,
        serverless, CPU) and takes nothing. With scoping off this is a
        one-element list and behaves exactly as the single gate always did.

        The caller releases with ``_release_gates(keys)``, passing the same
        list. Nothing on the instance says which session took which gate.
        """
        acquired: list[int] = []
        deadline = (
            time.monotonic() + timeout_s if timeout_s and timeout_s > 0 else None
        )
        try:
            for key in keys:  # already sorted by resolve_lock_keys
                gate = self._gate_for(key)
                if deadline is None:
                    await gate.acquire(rank=rank)
                else:
                    # Floor at 0.1s: a spent budget still makes one honest
                    # attempt rather than raising a zero-timeout that reads as
                    # contention when it is really a slow predecessor.
                    remaining = max(deadline - time.monotonic(), 0.1)
                    await asyncio.wait_for(gate.acquire(rank=rank), timeout=remaining)
                acquired.append(key)
        except BaseException:
            for key in reversed(acquired):
                try:
                    self._gates[key].release()
                except Exception:  # noqa: BLE001
                    logger.warning(
                        "[GPU] rollback release of gate %d failed", key, exc_info=True
                    )
            raise
        self._held_keys = sorted(set(self._held_keys) | set(keys))

    def _release_gates(self, keys: list[int]) -> None:
        """Release one session's gates (``keys``) in reverse acquire order.

        The keys come from the session itself. Reading them off the instance
        was how one session released another's gate: with two concurrent
        sessions on different cards the slot held whichever acquired last.
        """
        for key in reversed(keys):
            gate = self._gates.get(key)
            if gate is None:
                continue
            try:
                gate.release()
            except Exception:  # noqa: BLE001 — release must never raise into
                # the caller's finally block; a stuck gate is already logged
                # and the pg barrier has been dropped by this point.
                logger.warning(
                    "[GPU] release of gate %d failed", key, exc_info=True
                )
        self._held_keys = sorted(set(self._held_keys) - set(keys))

    def _drop_acquired(self, hold: _PgHold | None, keys: list[int]) -> None:
        """Release a fully-acquired session whose own ``finally`` will never run.

        Synchronous on purpose. It runs while a cancellation propagates, and
        another await there could be interrupted before the release
        completes. Terminating the connection releases its advisory locks
        server-side, the same terminate path ``_release_pg_advisory_lock``
        takes on a timeout.
        """
        if hold is not None:
            try:
                self._pg_holds.remove(hold)
            except ValueError:
                # silent-ok: not listed (a stubbed acquire in tests, or
                # already dropped) — the terminate below still runs.
                pass
            try:
                hold.conn.terminate()
            except Exception:
                logger.warning(
                    "[GPU] terminate() while dropping a cancelled session failed",
                    exc_info=True,
                )
        self._release_gates(keys)

    def _register_session(self, session: _GpuSession) -> None:
        """Record a fully-acquired session and point the scalars at it."""
        self._sessions.append(session)
        self._show_session(session)

    def _unregister_session(self, session: _GpuSession) -> None:
        """Drop a released session. The scalars fall back to the newest one left."""
        try:
            self._sessions.remove(session)
        except ValueError:
            # silent-ok: already gone. Unregistering twice must not raise
            # inside lock()'s release path.
            pass
        if self._sessions:
            self._show_session(self._sessions[-1])
        else:
            self._current_owner = None
            self._current_model = None
            self._current_phase = None

    def _show_session(self, session: _GpuSession) -> None:
        self._current_owner = session.owner
        self._current_model = session.model
        self._current_phase = session.phase
        self._acquired_at = session.acquired_at

    def _in_process_sessions_for(self, keys: Collection[int]) -> list[_GpuSession]:
        """Live sessions in this process holding a gate among ``keys``, newest first."""
        want = set(keys)
        return [s for s in reversed(self._sessions) if want & set(s.keys)]

    async def _describe_cross_process_holder(self) -> str:
        """One phrase naming whoever holds the GPU in another process.

        Fail-soft by construction: this only ever runs on a path that is
        already failing, so it must degrade the wording rather than replace a
        timeout with a diagnostics crash.
        """
        try:
            holders = await list_pg_holders()
        except Exception as exc:  # noqa: BLE001
            # silent-ok: diagnostics only — the caller still raises its
            # timeout, it just keeps the generic wording.
            logger.debug(
                "[GPU] cross-process holder lookup failed: %s",
                describe_exception(exc),
            )
            return "another process holds the GPU lock (holder unidentified)"
        if not holders:
            return (
                "the GPU lock was held for the whole wait but is free now — "
                "a busy pipeline, not a wedge; retry"
            )
        parts = []
        for h in holders[:3]:
            who = h["owner"] or (h["application_name"] or "an untagged session")
            phase = f" phase={h['phase']}" if h.get("phase") else ""
            held = h.get("held_for_s")
            for_s = f" for {held:.0f}s" if held is not None else ""
            parts.append(f"{who}{phase}{for_s} (backend pid {h['backend_pid']})")
        return "held by " + "; ".join(parts)

    async def _acquire_pg_advisory_lock(
        self,
        timeout_s: float | None = None,
        keys: list[int] | None = None,
        *,
        owner: str | None = None,
        phase: str | None = None,
        task_id: str | None = None,
    ) -> _PgHold | None:
        """Open a dedicated asyncpg connection and acquire the session-level
        GPU advisory lock.

        A DEDICATED connection (not a pool checkout) is required because
        session-level advisory locks are tied to the connection lifetime.
        Returning a connection to a pool while holding an advisory lock
        silently releases the lock — another process could then acquire it
        while our session still believes it holds the lock.

        Returns the session's :class:`_PgHold`, which the caller hands back
        to ``_release_pg_advisory_lock``. It is also listed on
        ``self._pg_holds``, which keeps a strong reference: asyncpg's
        protocol holds its connection only weakly, and a connection nobody
        references is terminated by ``Connection.__del__``, which releases
        its advisory locks.

        If Postgres is unavailable (DSN not resolved, network error) this
        logs a warning, returns ``None`` and falls back to the in-process
        asyncio.Lock only — the scheduler must remain functional in test
        environments and on first-boot before the DB is reachable.

        ``timeout_s`` (poindexter#807) bounds the wait for the advisory lock.
        A timeout means another SESSION HOLDS the lock (not that Postgres is
        down), so falling back to the local lock would break cross-process
        mutual exclusion — instead the connection is terminated and
        :class:`GpuLockTimeoutError` is raised for the caller to handle.
        ``None``/0 keeps the legacy unbounded wait.
        """
        try:
            import asyncpg  # type: ignore[import-untyped]

            from poindexter.brain.bootstrap import (
                resolve_database_url,  # type: ignore[import-untyped]
            )
        except ImportError:
            logger.debug("[GPU] asyncpg/brain.bootstrap unavailable — skipping pg advisory lock")
            return None

        dsn = resolve_database_url()
        if not dsn:
            logger.warning(
                "[GPU] database_url not resolved — cross-process GPU lock unavailable; "
                "two containers may race. Configure database_url in bootstrap.toml."
            )
            return None

        conn = None
        try:
            # Device scoping (#3457 Phase 2): take EVERY key this caller's
            # scope covers, ascending. Ascending order is the deadlock proof —
            # two callers whose sets overlap always contend on their lowest
            # shared key first, so neither can hold one half of the other's
            # pair. Default (scoping off) is a single-element list, i.e. the
            # exact statement this used to run.
            #
            # Rollback is free on this path: session-level advisory locks are
            # bound to the CONNECTION, so terminating/closing it below releases
            # every key already taken. There is no partial-acquire state to
            # unwind by hand.
            want = sorted(keys) if keys is not None else [GPU_ADVISORY_LOCK_KEY]
            # Cross-process transition safety (2026-08-31). Flipping
            # `gpu_lock_per_device_enabled` is NOT atomic across processes:
            # each reads its own SiteConfig cache, so for a window one worker
            # takes device keys while another still takes the whole-GPU key —
            # and two different keys exclude NOTHING. That was observed live,
            # with poindexter-worker holding 7777777777 and 10738779002 at the
            # same moment.
            #
            # Fix: a scoped session also holds the whole-GPU key in SHARED
            # mode. Shared holders do not block each other, so two scoped
            # callers on different cards still run concurrently — but an
            # UNSCOPED caller takes that same key EXCLUSIVELY and therefore
            # waits for them, and they for it. All four combinations are then
            # correct:
            #
            #   unscoped vs unscoped   exclusive/exclusive  -> serialise
            #   unscoped vs scoped     exclusive/shared     -> serialise
            #   scoped   vs scoped     shared/shared, same device key
            #                                               -> serialise
            #   scoped   vs scoped     shared/shared, different device keys
            #                                               -> CONCURRENT
            scoped = want != [GPU_ADVISORY_LOCK_KEY]
            deadline = (
                time.monotonic() + timeout_s if timeout_s and timeout_s > 0 else None
            )

            def _remaining() -> float | None:
                if deadline is None:
                    return None
                # Floor at 0.1s: a budget already spent must still make ONE
                # honest attempt rather than raising a zero-timeout that looks
                # like contention when it is really just a slow predecessor.
                return max(deadline - time.monotonic(), 0.1)

            if deadline is not None:
                conn = await asyncio.wait_for(
                    asyncpg.connect(dsn, server_settings=_holder_tag(owner, phase, task_id)),
                    timeout=_remaining(),
                )
            else:
                conn = await asyncpg.connect(
                    dsn, server_settings=_holder_tag(owner, phase, task_id)
                )
            async def _take(sql: str, key: int) -> None:
                if deadline is not None:
                    await asyncio.wait_for(
                        conn.execute(sql, key), timeout=_remaining()
                    )
                else:
                    await conn.execute(sql, key)

            # Shared base FIRST, then the device keys ascending — one order for
            # everyone, which is what keeps it deadlock-free.
            if scoped:
                await _take("SELECT pg_advisory_lock_shared($1)", GPU_ADVISORY_LOCK_KEY)
            for key in want:
                await _take("SELECT pg_advisory_lock($1)", key)
            hold = _PgHold(conn=conn, keys=list(want), shared_base=scoped)
            self._pg_holds.append(hold)
            logger.debug("[GPU] pg_advisory_lock acquired (keys=%s)", want)
            return hold
        except TimeoutError:
            # terminate() (not close()) — the session is mid-`pg_advisory_lock`
            # wait, so a graceful close would block behind the same wait.
            # Dropping the socket makes Postgres abandon the lock request.
            if conn is not None:
                try:
                    conn.terminate()
                except Exception:
                    logger.warning(
                        "[GPU] terminate() after pg acquire timeout failed", exc_info=True
                    )
            holder = await _describe_pg_holder(dsn, want)
            raise GpuLockTimeoutError(
                f"pg_advisory_lock wait exceeded {timeout_s}s — {holder}"
            ) from None
        except Exception as exc:
            logger.warning(
                "[GPU] pg_advisory_lock acquire failed (%s: %s) — "
                "falling back to process-local lock only",
                type(exc).__name__, exc,
            )
            # If we opened a connection before the lock call failed, close it
            # so it doesn't leak.
            if conn is not None:
                try:
                    await conn.close()
                except Exception:
                    # silent-ok: cleanup of the connection whose lock-acquire
                    # failure the outer handler ALREADY logged as a warning
                    # above — the operator-facing signal is emitted; this is
                    # just tidying up after it.
                    pass
            return None
        except BaseException:
            # Cancelled mid-acquire (a stage's asyncio.wait_for, a flow
            # cancel). CancelledError is a BaseException, so neither branch
            # above sees it. The connection may already hold the shared base
            # key, and left to the garbage collector it held that key for as
            # long as the propagating traceback kept it alive. Terminate, not
            # close: the session may be parked in pg_advisory_lock, and a
            # graceful close would wait behind that.
            if conn is not None:
                try:
                    conn.terminate()
                except Exception:
                    logger.warning(
                        "[GPU] terminate() after a cancelled pg acquire failed",
                        exc_info=True,
                    )
            raise

    async def _release_pg_advisory_lock(self, hold: _PgHold | None) -> None:
        """Release one session's GPU advisory locks and close its connection.

        ``hold`` is what ``_acquire_pg_advisory_lock`` returned for this
        session; ``None`` (the no-Postgres fallback) is a no-op.

        Bounded (poindexter#807): a hung ``pg_advisory_unlock`` here used to
        hang the lock's ``finally`` block — which meant even a stage-level
        ``asyncio.wait_for`` timeout could never complete its cancellation
        and the node blocked forever. On timeout the connection is
        terminated instead; Postgres releases session advisory locks when
        the session disconnects, so terminate-on-timeout is safe.
        """
        if hold is None:
            return
        # Dropped from the list HERE, not after the unlocks: every exit path
        # below (timeout, error, success) ends with the connection closed or
        # terminated, so the hold must not outlive this call on the list.
        # (Another session's hold is untouched by construction.)
        try:
            self._pg_holds.remove(hold)
        except ValueError:
            # silent-ok: already dropped (aclose, or a double release) —
            # releasing twice must not raise into lock()'s finally.
            pass
        conn = hold.conn
        release_timeout = _cfg_int(
            "gpu_lock_release_timeout_seconds", _DEFAULT_LOCK_RELEASE_TIMEOUT_S
        )
        try:
            # Reverse of the acquire order.
            held = list(hold.keys)
            if hold.shared_base:
                if release_timeout > 0:
                    await asyncio.wait_for(
                        conn.execute(
                            "SELECT pg_advisory_unlock_shared($1)",
                            GPU_ADVISORY_LOCK_KEY,
                        ),
                        timeout=release_timeout,
                    )
                else:
                    await conn.execute(
                        "SELECT pg_advisory_unlock_shared($1)", GPU_ADVISORY_LOCK_KEY
                    )
            for key in reversed(held):
                if release_timeout > 0:
                    await asyncio.wait_for(
                        conn.execute("SELECT pg_advisory_unlock($1)", key),
                        timeout=release_timeout,
                    )
                else:
                    await conn.execute("SELECT pg_advisory_unlock($1)", key)
            logger.debug("[GPU] pg_advisory_lock released (keys=%s)", held)
        except TimeoutError:
            logger.warning(
                "[GPU] pg_advisory_unlock timed out after %ss — terminating "
                "connection (server releases session advisory locks on "
                "disconnect)",
                release_timeout,
            )
            try:
                conn.terminate()
            except Exception:
                logger.warning(
                    "[GPU] terminate() after pg release timeout failed", exc_info=True
                )
            return
        except Exception as exc:
            logger.warning(
                "[GPU] pg_advisory_unlock failed (%s: %s) — closing connection anyway",
                type(exc).__name__, exc,
            )
        try:
            await asyncio.wait_for(
                conn.close(), timeout=release_timeout if release_timeout > 0 else None
            )
        except Exception:
            try:
                conn.terminate()
            except Exception:
                logger.warning(
                    "[GPU] terminate() after close failure failed", exc_info=True
                )

    def _emit_lock_timeout_finding(
        self,
        *,
        owner: str,
        stage: str,
        timeout_s: float,
        holder: str | None,
        phase: str | None = None,
        task_id: str | None = None,
        max_wait_s: float | None = None,
        priority: str | None = None,
    ) -> None:
        """Emit a warn ``gpu_lock_timeout`` finding. Never raises.

        Routed via the seeded ``findings.gpu_lock_timeout.delivery`` policy
        so lock-wait exhaustion is operator-visible (poindexter#807 — the
        stall→crash→requeue loop was previously silent).

        ``extra`` carries WHO lost the work, not just which lock (poindexter#914).
        The row recorded owner/stage/timeout only, so 408 of 429 timeouts in a
        30-day window were ``owner=ollama, stage=in_process`` and nothing more —
        a writer burning its budget and an advisory rail giving up are the same
        row, which makes the epic's remaining phase (deferred completion for
        work that would otherwise be lost) impossible to scope.

        ``max_wait_s`` is the load-bearing one. Admission
        (``services/gpu_admission.py``) only engages when a caller declares a
        budget; ``None`` means the caller went to the raw lock and waited out
        the full ceiling. That distinction is the difference between "admission
        judged this hopeless" and "admission never ran", and the rates diverge
        sharply: admission rejections fell 819 → 41 across two 30-day windows
        while lock timeouts held at 445 → 429.

        ``dedup_key`` stays keyed on ``owner`` deliberately — 390 ollama
        timeouts must not become 390 alerts. Dedup throttles DELIVERY; every
        row still lands in ``audit_log``, so this detail is queryable without
        changing alert volume.
        """
        try:
            from poindexter.utils.findings import emit_finding

            emit_finding(
                source="gpu_scheduler",
                kind="gpu_lock_timeout",
                title=f"GPU lock wait timed out ({owner}, {stage})",
                body=(
                    f"gpu.lock({owner!r}) gave up after {timeout_s}s at the "
                    f"{stage} step"
                    + (f" — in-process holder was {holder!r}" if holder else "")
                    + ". A wedged cross-process holder (e.g. a zombie from a "
                    "force-crashed flow run) or an unusually long render is "
                    "monopolising the GPU. The caller received "
                    "GpuLockTimeoutError instead of blocking forever."
                ),
                severity="warn",
                dedup_key=f"gpu-lock-timeout:{owner}",
                extra={
                    "owner": owner,
                    "stage": stage,
                    "timeout_s": timeout_s,
                    "phase": phase,
                    "task_id": task_id,
                    # None ⇒ the caller declared no budget, so admission never
                    # ran and this wait went to the full ceiling.
                    "max_wait_s": max_wait_s,
                    "admission_engaged": max_wait_s is not None,
                    "priority": priority,
                },
            )
        except Exception:
            logger.warning("[GPU] emit gpu_lock_timeout finding failed", exc_info=True)

    # ------------------------------------------------------------------
    # Public lock context manager
    # ------------------------------------------------------------------

    @asynccontextmanager
    async def lock(
        self,
        owner: str,
        model: str | None = None,
        task_id: str | None = None,
        phase: str | None = None,
        max_wait_s: float | None = None,
        priority: str = "pipeline",
    ):
        """Acquire exclusive GPU access.

        Two-tier locking (poindexter#731):
          1. _PriorityGate (asyncio.Lock-equivalent for legacy callers) —
             in-process serialization (cheap, fast).
          2. pg_advisory_lock — cross-process serialization via Postgres
             (blocks a second container from acquiring the GPU while the
             first holds it).  Held on a dedicated asyncpg connection for
             the full duration of the GPU session.

        Waits for any gaming/external workload to finish before acquiring.

        Wait contracts (poindexter#914 P1 — spec: docs/superpowers/specs/
        2026-07-26-gpu-scheduler-queue-admission-design.md):
          - ``max_wait_s`` opts this call into ADMISSION: before any wait, the
            pure calculator (``services.gpu_admission.decide``) estimates the
            holder's remaining time from its ``gpu_lease_stats`` p90 — the
            holder being this process's own session on a card the caller
            needs, else whichever session in another process Postgres shows
            blocking this caller's keys — and
            checks VRAM fit; a hopeless wait raises :class:`GpuBusyError`
            IMMEDIATELY (honest skip) instead of burning the budget, and the
            budget also caps the actual lock wait. ``None`` (the default) is
            the legacy unbounded-contract path — admission never runs.
          - ``priority`` orders the in-process wait queue: ``pipeline`` >
            ``operator`` > ``background``, FIFO within a class, background
            aged upward after ``gpu_sched_aging_seconds``.
          - Both are DOUBLY inert until ``app_settings.gpu_sched_enabled``
            is true AND a caller passes a budget — no production call site
            does yet (P2 migrates them group by group).

        Args:
            owner: "ollama" or "image_gen"
            model: model name (for logging/tracking)
            task_id: optional pipeline task UUID — when set, a row is
                written to ``gpu_task_sessions`` on release so the
                feedback loop (internal tracker Phase 3.A3) can attribute GPU
                utilisation + electricity cost to the originating task.
            phase: optional pipeline phase label (e.g. "generate_content",
                "featured_image"). Defaults to ``owner`` when unset.
            max_wait_s: this caller's wait budget in seconds (None = legacy).
            priority: wait-queue class — "pipeline" | "operator" | "background".
        """
        # Reentrancy (GPU-serialize fix): if this async call chain already
        # holds the GPU session, a nested acquire is a pass-through no-op — no
        # second asyncio.Lock / pg_advisory_lock acquire, no second Ollama
        # eviction. This lets dispatch_complete wrap every local LLM call in
        # gpu.lock("ollama") even inside content stages that already hold it,
        # without deadlocking on the non-reentrant asyncio.Lock. Distinct
        # asyncio tasks get distinct context copies, so cross-task
        # serialization is preserved.
        if _gpu_session_active.get():
            yield
            return

        # Which physical cards does this caller contend for? Derived from the
        # owner/model args every call site already passes (#3457 Phase 2).
        # Returns the single whole-GPU key when scoping is off or unresolvable
        # — today's exact behaviour — and [] when the caller occupies no GPU at
        # all (managed API / serverless / CPU). Resolved before admission,
        # which judges a holder by whether it blocks THESE keys, and before the
        # wait below, whose waiter mirror needs the same answer: a caller that
        # takes no key contends for nothing and must not appear in a GPU queue.
        want_keys = resolve_lock_keys(owner, model)

        # Admission (poindexter#914 P1) — BEFORE any wait, including the
        # gaming check. Doubly gated: the caller must declare a budget AND
        # the operator must have flipped gpu_sched_enabled. A reject raises
        # GpuBusyError here; "grant_after_unload" defers its eviction until
        # the lock is actually held (racing an unload against the current
        # holder would evict the model it is mid-inference on).
        evict_before_yield = False
        reclaim_sidecars_before_yield = False
        if max_wait_s is not None and _cfg_bool("gpu_sched_enabled", False):
            decision = await self._admission_check(
                owner=owner, model=model, phase=phase, max_wait_s=max_wait_s,
                lock_keys=want_keys,
            )
            evict_before_yield = decision.action == "grant_after_unload"
            # The fit only closed once the media sidecars were counted, so
            # unloading Ollama alone would not make the room admission
            # promised (poindexter#1054).
            reclaim_sidecars_before_yield = bool(
                getattr(decision, "needs_sidecar_reclaim", False)
            )

        # Wait for gaming to stop before acquiring lock
        await self._wait_for_gaming_clear()

        waited = self._any_gate_locked()
        if waited:
            logger.info(
                "GPU busy — waiting",
                waiting_for=owner,
                current_owner=self._current_owner,
                current_model=self._current_model,
            )

        # GPU-scheduler P0 (poindexter#914): mirror this waiter into the
        # gpu_queue table so the console/Grafana can show the queue
        # cross-process.
        #
        # This used to fire ONLY on the in-process-gate branch above, with a
        # note that "all observed contention is in-process within
        # prefect-worker". Device scoping (#3457 Phase 2) retired that
        # premise: a caller can now sit at the pg_advisory stage for the full
        # 900s behind a render in ANOTHER container, and it appeared in no
        # waiter list at all. So the mirror is armed for EVERY wait and
        # deferred by a grace period instead — the fast path still writes
        # nothing, and which stage the wait parks at no longer decides whether
        # it is visible. Best-effort throughout: a failed mirror only
        # under-reports the panel, never touches the wait.
        mirror_task: asyncio.Task[None] | None = None
        mirror_state: _WaiterMirror | None = None
        # This session's own hold. It is released by THIS session and never
        # read back off the instance, where a concurrent session on another
        # card could have replaced it. `acquired` says the gates and pg locks
        # are both held, which is what the cleanup below has to know.
        pg_hold: _PgHold | None = None
        acquired = False
        if want_keys:
            mirror_state = _WaiterMirror(row_id=str(uuid.uuid4()))
            mirror_task = asyncio.create_task(
                _mirror_waiter_after(
                    # A wait that ALREADY knows it is contended (an in-process
                    # holder is sitting on the gate) is recorded immediately —
                    # that is the pre-existing behaviour, unchanged. Only the
                    # not-yet-known-contended case pays the grace period.
                    0.0
                    if waited
                    else _cfg_float(
                        "gpu_queue_mirror_delay_seconds",
                        _DEFAULT_QUEUE_MIRROR_DELAY_S,
                    ),
                    owner,
                    state=mirror_state,
                    model=model,
                    phase=phase,
                    priority=priority,
                )
            )

        # poindexter#807 — bounded acquisition. An unbounded wait here let a
        # graph node block forever behind a wedged holder; the brain probe
        # then force-crashed the whole flow run and the sweep requeued the
        # task into the same wall (an invisible crash→requeue loop). Timing
        # out raises a typed error the caller can handle instead.
        # The outer try/finally dequeues the P0 queue-mirror row on EVERY
        # wait outcome — acquire, timeout, or cancellation (poindexter#914).
        try:
            acquire_timeout: float = _cfg_int(
                "gpu_lock_acquire_timeout_seconds", _DEFAULT_LOCK_ACQUIRE_TIMEOUT_S
            )
            # An admission-contract caller's budget also CAPS the real wait
            # (min with the operator ceiling) — poindexter#914 P1. Only under
            # the same double gate as admission itself, so legacy behavior is
            # untouched while gpu_sched_enabled is false.
            if (
                max_wait_s is not None
                and max_wait_s > 0
                and _cfg_bool("gpu_sched_enabled", False)
            ):
                acquire_timeout = (
                    min(acquire_timeout, max_wait_s) if acquire_timeout > 0 else max_wait_s
                )
            rank = _PRIORITY_RANKS.get(priority, 0)
            acquire_started = time.monotonic()

            # Acquire in-process lock first (fast path for same-process callers)
            if acquire_timeout > 0:
                try:
                    await self._acquire_gates(
                        want_keys, rank=rank, timeout_s=acquire_timeout
                    )
                except TimeoutError:
                    # poindexter#1018 covered the pg_advisory stage only, so
                    # this branch kept printing the exact phrasing it set out
                    # to kill: "in-process holder None (None)". No live session
                    # here holds the gate whenever the gate-holder in THIS
                    # process is itself still parked at the pg stage behind
                    # another container — the common case, not a rare one — so
                    # ask Postgres for the real holder before giving up. The
                    # session named is the one holding a gate THIS caller
                    # wants: with device scoping another session in this
                    # process may hold a different card entirely.
                    blocking = self._in_process_sessions_for(want_keys)
                    in_proc = (
                        f"{blocking[0].owner!r} ({blocking[0].model!r})"
                        if blocking
                        else None
                    )
                    cross = await self._describe_cross_process_holder()
                    self._emit_lock_timeout_finding(
                        owner=owner,
                        stage="in_process",
                        timeout_s=acquire_timeout,
                        # The finding used to carry `_current_owner`, which is
                        # None on exactly the path that most needs naming a
                        # holder. Fall back to what Postgres saw.
                        holder=blocking[0].owner if blocking else cross,
                        phase=phase,
                        task_id=task_id,
                        max_wait_s=max_wait_s,
                        priority=priority,
                    )
                    raise GpuLockTimeoutError(
                        f"gpu.lock({owner!r}) timed out after {acquire_timeout}s "
                        + (
                            f"waiting for in-process holder {in_proc}"
                            if in_proc
                            else "waiting for the in-process gate, held by a "
                            "caller that is itself queued behind another "
                            f"process — {cross}"
                        )
                    ) from None
            else:
                await self._acquire_gates(want_keys, rank=rank, timeout_s=None)

            # Then acquire the cross-process pg advisory lock so a second
            # container blocks here until we release. Spend whatever remains of
            # the acquire budget (floor 1s so a slow in-process wait can't turn
            # the pg step into an instant failure).
            pg_timeout: float | None = None
            if acquire_timeout > 0:
                pg_timeout = max(
                    acquire_timeout - (time.monotonic() - acquire_started), 1.0
                )
            try:
                if want_keys:
                    pg_hold = await self._acquire_pg_advisory_lock(
                        timeout_s=pg_timeout, keys=want_keys,
                        owner=owner, phase=phase, task_id=task_id,
                    )
                # else: no device, no cross-process barrier to raise. Opening a
                # connection to take zero locks would be pure cost.
            except GpuLockTimeoutError:
                # Never hold the in-process gates after a failed acquire —
                # that would wedge every later caller in THIS process too.
                self._release_gates(want_keys)
                self._emit_lock_timeout_finding(
                    owner=owner,
                    stage="pg_advisory",
                    timeout_s=acquire_timeout,
                    holder=None,
                    phase=phase,
                    task_id=task_id,
                    max_wait_s=max_wait_s,
                    priority=priority,
                )
                raise
            except BaseException:
                # Cancelled while parked at the pg step (a stage's
                # asyncio.wait_for expiring, a flow cancel). CancelledError is
                # a BaseException, so the branch above never saw it. The
                # gates stayed held with no session left to release them,
                # and every later caller for these cards in this process
                # waited out the full ceiling. poindexter#967's wedge, on the
                # acquire side.
                self._release_gates(want_keys)
                raise
            acquired = True
        finally:
            try:
                await _finish_waiter_mirror(mirror_task, mirror_state)
            except BaseException:
                # Cancelled during the mirror cleanup AFTER a successful
                # acquire: past this point nothing but the session's own
                # finally releases what it holds, and that finally is never
                # reached. A failed acquire released its gates above, so this
                # only ever drops a session that got everything.
                if acquired:
                    self._drop_acquired(pg_hold, want_keys)
                raise

        wait_msg = " (waited)" if waited else ""
        logger.info("GPU acquired%s", wait_msg, owner=owner, model=model)

        session = _GpuSession(
            owner=owner,
            model=model,
            phase=phase or owner,
            keys=list(want_keys),
            acquired_at=time.monotonic(),
        )
        self._register_session(session)
        session_start = datetime.now(UTC)

        # Mark the GPU session active so nested gpu.lock() calls within this
        # async chain (e.g. dispatch_complete inside a stage) are no-ops.
        token = _gpu_session_active.set(True)
        try:
            # Prepare GPU for the new owner. The video render is a wan + image-gen
            # consumer (no Ollama of its own), so it evicts Ollama exactly like
            # image-gen does to free VRAM for the render — validation finding 4b: the
            # render path never went through the lock, so the 18GB writer/director
            # stayed resident and starved wan+image-gen, failing the render.
            if owner in ("image_gen", "video"):
                await self._unload_ollama_models()
            elif evict_before_yield:
                # Admission said the model only fits with something evicted
                # (grant_after_unload) — load→compute→unload doctrine,
                # poindexter#914 P1. Safe here: the lock is held, so nothing
                # is mid-inference on what we evict.
                if reclaim_sidecars_before_yield:
                    # The credit that closed the fit came from the MEDIA
                    # SIDECARS, so run the whole ladder — unloading Ollama
                    # alone would leave the card exactly as full as it was
                    # and send the load at a GPU that cannot hold it.
                    logger.info(
                        "[GPU] admission granted on sidecar credit — running "
                        "the reclaim ladder before yielding",
                        owner=owner, model=model, phase=phase,
                    )
                    await self.reclaim_render_vram(include_ollama=True)
                else:
                    await self._unload_ollama_models()
            yield
        finally:
            # This session's own acquire time. The instance's _acquired_at
            # names whichever session acquired last, and folding a concurrent
            # session's start into this hold's duration corrupted the
            # gpu_lease_stats p90 that admission's ETA reads.
            duration = time.monotonic() - session.acquired_at
            logger.info("GPU released", owner=owner, model=model, duration_s=round(duration, 1))
            self._unregister_session(session)
            # Release pg advisory lock BEFORE releasing the in-process lock
            # so that the cross-process barrier stays up until we are done —
            # but NEVER at the cost of holding the in-process gate.
            #
            # poindexter#967: on 2026-08-01 a long video render released
            # cleanly and the next acquirer then starved the full 900s on
            # "in-process holder None (None)". Holder metadata is cleared
            # above, so "held but holder None" means the release got partway:
            # the pg step ran and the gate release did not.
            #
            # _release_pg_advisory_lock catches TimeoutError and Exception, so
            # an ordinary failure cannot do that. asyncio.CancelledError can —
            # it is a BaseException, and this release path runs inside the
            # media stages' asyncio.wait_for, so a stage timeout cancels the
            # task mid-release. One such cancellation wedged every later
            # same-owner acquire in the process until a worker restart.
            #
            # The gate release is therefore unconditional. Ordering intent is
            # preserved on the happy path; correctness no longer depends on
            # the cheap-to-lose half succeeding.
            try:
                await self._release_pg_advisory_lock(pg_hold)
            finally:
                self._release_gates(want_keys)
                _gpu_session_active.reset(token)
            # GPU-scheduler P0 (poindexter#914): fold this hold's duration
            # into the per-(owner, phase) rolling stats that feed the P1
            # admission ETA. Fires on EVERY release — including task-less
            # background jobs, which gpu_task_sessions below deliberately
            # skips — and observability is unconditional (never flag-gated).
            # Fire-and-forget with a strong reference held in
            # _stats_capture_tasks: a bare create_task can be GC'd mid-flight
            # ("Task was destroyed but it is pending"), and the write must
            # never extend the release path's latency, let alone gate it.
            try:
                import poindexter.services.gpu_lease_stats as _lease_stats

                _t = asyncio.get_running_loop().create_task(
                    _lease_stats.record_release(owner, phase or owner, duration * 1000.0)
                )
                _stats_capture_tasks.add(_t)
                _t.add_done_callback(_stats_capture_tasks.discard)
            except Exception:
                # silent-ok: observability capture must never gate the lock
                # lifecycle; a missed sample only delays ETA convergence.
                logger.debug("gpu_lease_stats capture scheduling failed")
            # internal tracker Phase 3.A3 — record the session so model/phase
            # compute economics are queryable per task. Best-effort; a
            # write failure never breaks the GPU lock lifecycle. Both locks
            # are already released above, and the cards are resolved inside
            # this guard, so nothing here can fail the release.
            if task_id:
                try:
                    await self._record_task_session(
                        task_id=task_id,
                        phase=phase or owner,
                        model=model,
                        devices=resolve_session_devices(owner, model),
                        started_at=session_start,
                        duration_seconds=duration,
                    )
                except Exception as exc:
                    # Best-effort economics — never gate the lock lifecycle on
                    # it — but a dropped row is invisible data loss for the
                    # gpu_task_sessions table with no other signal, so surface
                    # it as a non-paging finding rather than a debug log the
                    # prod level never ships.
                    from poindexter.utils.findings import emit_finding
                    try:
                        emit_finding(
                            source="gpu_scheduler",
                            kind="gpu_task_session_write_failed",
                            severity="info",
                            title="GPU task-session economics row not recorded",
                            body=(
                                f"Recording the gpu_task_sessions row for task "
                                f"{task_id} (phase {phase or owner}, model {model}) "
                                f"raised {describe_exception(exc)}. The GPU lock "
                                "released normally; only the per-task compute/power "
                                "economics sample was lost."
                            ),
                            dedup_key="gpu_task_session_write_failed",
                            extra={"task_id": task_id, "error_type": type(exc).__name__},
                        )
                    except Exception:
                        # silent-ok: the finding IS the observability path; a
                        # failure here can't itself be surfaced without
                        # recursing, and must never gate the lock release.
                        logger.debug("gpu_task_sessions write failed", error=str(exc))

    # ------------------------------------------------------------------
    # Admission (poindexter#914 P1)
    # ------------------------------------------------------------------

    def _get_registry(self) -> Any:
        """Lazily-built GPURegistry sharing the scheduler's SiteConfig seam."""
        if getattr(self, "_registry", None) is None:
            from poindexter.services.gpu_registry import GPURegistry

            self._registry = GPURegistry(site_config=_sc())
        return self._registry

    async def _admission_check(self, *, owner: str, model: str | None,
                               phase: str | None, max_wait_s: float,
                               lock_keys: list[int] | None = None):
        """Assemble live telemetry, run the pure calculator, act on a reject.

        Every read here is individually fail-open (None / 0.0) so admission
        can only ever be as strict as its data is real — a Prometheus blip or
        missing stats row degrades to "grant", never to a false reject.
        ``lock_keys`` are the advisory keys this caller is about to take; the
        holder admission weighs is one that blocks them (see
        ``_resolve_admission_holder``).
        Returns the AdmissionDecision; raises GpuBusyError on reject.
        """
        from poindexter.services import gpu_admission

        inputs = await self._assemble_admission_inputs(
            # Only an Ollama-served model has an /api/show arch to size. A
            # render owner's label (an image model, an audio engine) never
            # does, so sizing it could only come back None and skip the fit
            # gate anyway, after POSTing Ollama /api/show for a name it has
            # never heard of and logging the 404 as a warning on every acquire
            # (z_image_turbo from operator_image: 14 in 7 days).
            model=model if owner == "ollama" else None,
            max_wait_s=max_wait_s,
            lock_keys=lock_keys,
        )
        decision = gpu_admission.decide(inputs)
        if decision.action == "reject":
            holder_owner, holder_phase = inputs.holder_key or (None, None)
            self._emit_admission_rejected_finding(
                owner=owner,
                phase=phase or owner,
                reason=decision.reason or "unknown",
                eta_seconds=decision.eta_seconds,
                max_wait_s=max_wait_s,
                holder_owner=holder_owner,
                holder_phase=holder_phase,
                holder_source=inputs.holder_source,
                holder_elapsed_s=inputs.holder_elapsed_s,
            )
            logger.info(
                "GPU admission rejected",
                owner=owner,
                phase=phase or owner,
                reason=decision.reason,
                eta_seconds=decision.eta_seconds,
                max_wait_s=max_wait_s,
                holder_owner=holder_owner,
                holder_phase=holder_phase,
                holder_source=inputs.holder_source,
            )
            raise gpu_admission.GpuBusyError(
                decision.reason or "unknown", decision.eta_seconds
            )
        return decision

    def _admission_gpu_indexes(self) -> list[int]:
        """Cards the fit gate inspects (poindexter#1016).

        ``ollama_gpu_indexes`` (CSV, e.g. ``0,1``) names every card
        ollama-primary can place models on — on the operator box that is
        both cards, and a gate that only ever read GPU 0 was answering a
        question Ollama did not ask (18 CUDA OOMs in 30 days of
        internal_rag runs). Unset (the default) falls back to the
        single-card ``pipeline_gpu_index`` behaviour, which is correct for
        a one-GPU install.
        """
        raw = (_sc().get("ollama_gpu_indexes", "") or "").strip()
        if raw:
            indexes: list[int] = []
            for part in raw.split(","):
                part = part.strip()
                if not part:
                    continue
                try:
                    indexes.append(int(part))
                except ValueError:
                    logger.warning(
                        "ollama_gpu_indexes contains non-integer %r — ignoring it",
                        part,
                    )
            if indexes:
                return indexes
        return [_cfg_int("pipeline_gpu_index", 0)]

    def _card_headroom_gb(self, index: int) -> float:
        """Per-card reserve. GPU 0 reserves for the desktop
        (``gpu0_headroom_gb``); other cards read ``gpu<i>_headroom_gb``,
        defaulting to the eviction-insurance floor the operator box keeps
        on its compute-only card."""
        if index == 0:
            return _cfg_float("gpu0_headroom_gb", 6.0)
        return _cfg_float(f"gpu{index}_headroom_gb", 4.5)

    def _in_process_admission_holders(
        self, lock_keys: list[int] | None,
    ) -> list[_GpuSession]:
        """Sessions in THIS process that hold a card the caller needs, newest first.

        A session is registered only once it holds both its gates and its pg
        lock, so a gate-holder still parked at the pg step is not a holder
        here. It is waiting too, and the session it waits behind is found in
        Postgres instead.

        ``lock_keys=None`` means the caller did not say which keys it will
        take. Every live session then counts, which was admission's whole
        view before it learned about keys.
        """
        if lock_keys is None:
            return list(reversed(self._sessions))
        return self._in_process_sessions_for(lock_keys)

    async def _resolve_admission_holder(
        self, lock_keys: list[int] | None, eta_fallback_s: float,
    ) -> tuple[tuple[str, str], float | None, Any, str] | None:
        """The holder admission estimates against: ``(key, elapsed_s, stats, source)``.

        This process's own session comes first because it costs no extra I/O
        beyond the stats read admission always did. Failing that, the session
        is looked up in Postgres. The pipeline's GPU work is split across
        containers (content flows in ``poindexter-prefect-worker``, media
        renders in ``poindexter-worker``), and a budgeted caller that could
        see only its own process met a 40-minute render at the pg-advisory
        step. It burned its whole budget there and ended in
        ``GpuLockTimeoutError`` plus a warn finding, instead of the up-front
        ``GpuBusyError`` admission exists to give.

        ``None`` means no holder blocks this caller as far as admission can
        tell, and the ETA gate is skipped.
        """
        sessions = self._in_process_admission_holders(lock_keys)
        if sessions:
            from poindexter.services import gpu_lease_stats as _lease_stats
            from poindexter.services.gpu_admission import holder_remaining_s

            # Usually one. A caller spanning several cards can overlap one
            # session per card, and it has to outlast all of them, so the
            # longest estimated remaining time wins — as it does for
            # cross-process holders. `now` is read before any await so every
            # elapsed is measured at the same instant.
            now = time.monotonic()
            best: tuple[float, tuple[str, str], float, Any] | None = None
            for s in sessions:
                try:
                    stats = await _lease_stats.read_stats(s.owner, s.phase)
                except Exception:
                    # silent-ok: stats degrade to the fallback ETA inside decide().
                    stats = None
                elapsed = now - s.acquired_at
                remaining = holder_remaining_s(stats, elapsed, eta_fallback_s)
                if best is None or remaining > best[0]:
                    best = (remaining, (s.owner, s.phase), elapsed, stats)
            if best is not None:
                _, key, elapsed, stats = best
                return key, elapsed, stats, "in_process"
        if not lock_keys:
            # None: the caller did not name its keys, so overlap cannot be
            # judged. []: it takes no lock, so nothing can block it.
            return None
        try:
            return await self._cross_process_admission_holder(
                lock_keys, eta_fallback_s
            )
        except Exception:
            # Both reads below are fail-soft on their own (an unreachable DB
            # comes back as "no holders" / "no stats"), so reaching this is a
            # code defect rather than an outage — worth a warning. Admission
            # still fails OPEN: no holder, so the caller waits at the lock
            # exactly as it did before this lookup existed.
            logger.warning(
                "[GPU] cross-process holder lookup for admission failed — "
                "granting without an ETA", exc_info=True,
            )
            return None

    async def _cross_process_admission_holder(
        self, lock_keys: list[int], eta_fallback_s: float,
    ) -> tuple[tuple[str, str], float | None, Any, str] | None:
        """The session in another process this caller would wait longest behind.

        One ``list_pg_holders`` round-trip, filtered by ``pg_holder_blocks`` to
        the sessions that actually conflict with ``lock_keys``. Under device
        scoping that means a GPU-1 judge is never refused because of a GPU-0
        render. Then one ``read_stats_many`` round-trip covers every blocker.
        The caller has to outlast all of them, so the one with the longest
        estimated remaining time is the holder admission weighs.

        A blocker with no stats is left out, not given
        ``gpu_sched_eta_fallback_seconds``. In this process a holder is always
        a scheduler session, so "no stats" means a phase too new to have a
        p90. In Postgres it can be anything that takes the key. The brain's
        probes take it for seconds at a time and are never profiled, so the
        120 s fallback would refuse a 45 s QA rail behind a five-second probe.
        No evidence of a long hold means no reject. The caller waits at the
        lock, bounded by its budget, as it did before this lookup existed.
        """
        from poindexter.services import gpu_lease_stats as _lease_stats
        from poindexter.services.gpu_admission import holder_remaining_s

        blockers: list[tuple[tuple[str, str], float]] = []
        for holder in await list_pg_holders():
            if not pg_holder_blocks(holder, lock_keys):
                continue
            key = _holder_stats_key(holder)
            elapsed = holder.get("held_for_s")
            if key is None or elapsed is None:
                # Untagged, or no timing: nothing to estimate from.
                continue
            blockers.append((key, float(elapsed)))
        if not blockers:
            return None

        stats = await _lease_stats.read_stats_many([key for key, _ in blockers])
        best: tuple[float, tuple[str, str], float, Any] | None = None
        for key, elapsed in blockers:
            profile = stats.get(key)
            if profile is None or profile.p90_ms is None:
                continue
            remaining = holder_remaining_s(profile, elapsed, eta_fallback_s)
            if best is None or remaining > best[0]:
                best = (remaining, key, elapsed, profile)
        if best is None:
            return None
        _, key, elapsed, profile = best
        return key, elapsed, profile, "postgres"

    async def _assemble_admission_inputs(self, *, model: str | None,
                                         max_wait_s: float,
                                         lock_keys: list[int] | None = None):
        from poindexter.services.gpu_admission import AdmissionInputs, CardVram

        eta_fallback_s = _cfg_float("gpu_sched_eta_fallback_seconds", 120.0)
        holder_key = holder_elapsed = holder_stats = holder_source = None
        holder = await self._resolve_admission_holder(lock_keys, eta_fallback_s)
        if holder is not None:
            holder_key, holder_elapsed, holder_stats, holder_source = holder

        # Multi-card telemetry (poindexter#1016): one CardVram per card
        # ollama-primary can place on. Per-card None keeps the #914 contract
        # (unknown fails open inside decide()).
        cards: list[CardVram] = []
        try:
            registry = self._get_registry()
            for idx in self._admission_gpu_indexes():
                cards.append(CardVram(
                    index=idx,
                    free_gb=await registry.free_gb(idx),
                    evictable_gb=await registry.evictable_ollama_gb(idx),
                    sidecar_reclaimable_gb=await self._sidecar_credit_gb(registry, idx),
                    headroom_gb=self._card_headroom_gb(idx),
                ))
        except Exception:
            # silent-ok: missing VRAM telemetry skips the fit gate (fail-open);
            # a persistent outage already pages via nvidia_exporter_unreachable.
            cards = []

        estimate_gb: float | None = None
        if model:
            try:
                from poindexter.services.llm_providers.dispatcher import _read_arch_for_budget
                from poindexter.services.vram_budget import (
                    estimate_kv_cache_gb,
                    estimate_model_vram_gb,
                    kv_bytes_per_elem,
                )

                arch = await _read_arch_for_budget(model)
                if arch is not None:
                    # Weights + overhead + a KV term at the configured
                    # admission context. The old kv_cache_gb=0.0 dropped the
                    # KV entirely ("num_ctx unknown at admission"), which on
                    # a 31B model at OLLAMA_CONTEXT_LENGTH=8192 left several
                    # GB unaccounted — admission granted loads that then
                    # CUDA-OOM'd (poindexter#1016). The assumed ctx is the
                    # floor the runner actually allocates, not the caller's
                    # request; the dispatcher's num_ctx clamp remains the
                    # load-time backstop. effective_kv_ctx() keeps
                    # sliding-window models (gemma) honest. Non-Ollama
                    # models (image_gen/video) have no /api/show arch →
                    # None → fit gate skipped.
                    assumed_ctx = _cfg_int("gpu_admission_assumed_num_ctx", 8192)
                    kv_bytes = kv_bytes_per_elem(
                        _sc().get("ollama_kv_cache_type", "f16") or "f16"
                    )
                    kv_gb = estimate_kv_cache_gb(arch, assumed_ctx, kv_bytes)
                    estimate_gb = estimate_model_vram_gb(arch, kv_gb)
            except Exception:
                # silent-ok: unknown model size skips the fit gate (fail-open).
                estimate_gb = None

        return AdmissionInputs(
            max_wait_s=max_wait_s,
            holder_key=holder_key,
            holder_elapsed_s=holder_elapsed,
            holder_stats=holder_stats,
            holder_source=holder_source,
            eta_fallback_s=eta_fallback_s,
            cards=tuple(cards),
            model_estimate_gb=estimate_gb,
        )

    def _emit_admission_rejected_finding(
        self, *, owner: str, phase: str, reason: str,
        eta_seconds: float | None, max_wait_s: float,
        holder_owner: str | None = None,
        holder_phase: str | None = None,
        holder_source: str | None = None,
        holder_elapsed_s: float | None = None,
    ) -> None:
        """Emit an info ``gpu_admission_rejected`` finding. Never raises.

        Info, not warn: a reject is the mechanism WORKING (an honest skip
        instead of a doomed wait). Dedup folds repeats per (owner, phase,
        reason) so a busy render window produces one row, not one per rail.

        The ``holder_*`` fields name the session the ETA was computed against
        and where it was found (``in_process`` or ``postgres``). Without them a
        reject reads as "the GPU was busy" with no way to tell a render in
        another container from a slow writer in this one.
        """
        try:
            from poindexter.utils.findings import emit_finding

            eta_txt = (
                f"holder ETA ~{eta_seconds:.0f}s vs budget {max_wait_s:.0f}s"
                if eta_seconds is not None
                else f"budget {max_wait_s:.0f}s"
            )
            holder_txt = ""
            if holder_owner:
                where = (
                    "another process" if holder_source == "postgres" else "this process"
                )
                held_txt = (
                    f", held {holder_elapsed_s:.0f}s" if holder_elapsed_s is not None else ""
                )
                holder_txt = f" behind {holder_owner}/{holder_phase} ({where}{held_txt})"
            emit_finding(
                source="gpu_scheduler",
                kind="gpu_admission_rejected",
                severity="info",
                title=f"GPU admission rejected ({owner}, {phase}): {reason}",
                body=(
                    f"gpu.lock({owner!r}, phase={phase!r}) was admission-rejected "
                    f"({reason}; {eta_txt}){holder_txt} and raised GpuBusyError "
                    "before waiting. The caller skips honestly this cycle instead "
                    "of burning its budget behind the current holder "
                    "(poindexter#914 P1)."
                ),
                dedup_key=f"gpu-admission:{owner}:{phase}:{reason}",
                extra={
                    "owner": owner,
                    "phase": phase,
                    "reason": reason,
                    "eta_seconds": eta_seconds,
                    "max_wait_s": max_wait_s,
                    "holder_owner": holder_owner,
                    "holder_phase": holder_phase,
                    "holder_source": holder_source,
                    "holder_elapsed_s": holder_elapsed_s,
                },
            )
        except Exception:
            # silent-ok: the finding IS the observability path; a failure
            # emitting it can't be surfaced without recursing, and must never
            # gate admission.
            logger.debug("emit gpu_admission_rejected finding failed", exc_info=True)

    async def _record_task_session(
        self,
        *,
        task_id: str,
        phase: str,
        model: str | None,
        devices: list[int],
        started_at: datetime,
        duration_seconds: float,
    ) -> None:
        """Insert a row into gpu_task_sessions for internal tracker Phase 3.A3.

        ``devices`` are the cards the session's work ran on
        (:func:`resolve_session_devices`). Every GPU figure on the row comes
        from those cards: the card model, the power averaged over the hold,
        its peak, and utilisation (see :meth:`_sample_session_gpus`). So a
        judge call on GPU 1 is costed at GPU 1's draw rather than at whatever
        the pipeline card was doing.

        kWh is that average power times the hold, priced at
        ``electricity_rate_kwh``, the rate ``UpdateUtilityRatesJob`` keeps
        current and the cost ledger reads. The row used to read
        ``electricity_rate_kwh_usd``, a key nothing seeds, so every row was
        priced at the 0.12 code default whatever the real rate was.
        """
        # Lazy DB connection — the scheduler shouldn't carry a pool
        # reference; resolve via brain.bootstrap so it works the same in
        # worker + test environments.
        try:
            import asyncpg

            from poindexter.brain.bootstrap import resolve_database_url
        except Exception:
            # silent-ok: asyncpg + brain.bootstrap are core deps — an import
            # failure here is a systemic, constant condition (the worker is
            # already broken), not a per-task event worth a finding. The
            # economics row is skipped; the caller's finally treats a raise the
            # same way (gpu_task_session_write_failed) if it gets that far.
            return
        dsn = resolve_database_url()
        if not dsn:
            return

        sample = await self._sample_session_gpus(devices, duration_seconds)
        # Same key and default as cost_guard: the seeded bootstrap rate until
        # UpdateUtilityRatesJob writes the live one.
        electricity_rate = _cfg_float("electricity_rate_kwh", 0.16)
        kwh: float | None = None
        cost_usd: float | None = None
        if sample.avg_power_watts is not None and duration_seconds > 0:
            kwh = (sample.avg_power_watts / 1000.0) * (duration_seconds / 3600.0)
            cost_usd = kwh * electricity_rate

        conn = None
        try:
            conn = await asyncpg.connect(dsn)
            await conn.execute(
                """
                INSERT INTO gpu_task_sessions (
                    task_id, phase, started_at, ended_at,
                    duration_seconds, gpu_model, avg_utilization_pct,
                    avg_power_watts, peak_power_watts, kwh_consumed,
                    electricity_rate_kwh, electricity_cost_usd, model_name
                )
                VALUES ($1, $2, $3, NOW(), $4, $5, $6, $7, $8, $9, $10, $11, $12)
                """,
                str(task_id),
                phase,
                started_at,
                float(duration_seconds),
                sample.gpu_model,
                sample.avg_utilization_pct,
                sample.avg_power_watts,
                sample.peak_power_watts,
                kwh,
                float(electricity_rate),
                cost_usd,
                model,
            )
        finally:
            if conn is not None:
                await conn.close()

    async def _sample_session_gpus(
        self, devices: list[int], duration_seconds: float,
    ) -> _SessionGpuSample:
        """Card model, power and utilisation of ``devices`` over the session.

        Averaged over the hold (``avg_over_time`` across the session's own
        duration) rather than read once at release. The release-time read was
        off by up to ~9x: a 51-minute render averaged 307.7 W on GPU 0 and was
        recorded at the 36.8 W the card had dropped to once the lock came back,
        and a 107 s director call was recorded at a 399.8 W spike over a
        162.1 W average. A hold shorter than the scrape interval can contain
        no sample, so each query falls back (PromQL ``or``) to the latest one,
        which is the value the release-time read returned.

        With several cards, power is the SUM of the cards' averages and
        utilisation their MEAN. Peak is the sum of each card's maximum, an
        upper bound, since the cards need not peak together. A card with no
        reading leaves that figure ``None``: a partial sum would understate it.
        The card model is the exporter's ``nvidia_gpu_info`` name label
        (nvidia-smi's own product name), joined with " + " across cards.
        """
        global _warned_no_gpu_info

        cards = sorted({int(i) for i in devices})
        if not cards:
            return _SessionGpuSample()
        # PromQL range durations are whole seconds; anything shorter than a
        # scrape interval falls through to the instant sample either way.
        window = max(1, math.ceil(duration_seconds))
        # Regex label matches are anchored, so "1" never matches gpu="10".
        match = "|".join(str(i) for i in cards)

        def over_session(metric: str, over_time: str, combine: str) -> str:
            selector = f'{metric}{{gpu=~"{match}"}}'
            # `by (gpu)` folds any duplicate target into one series per card.
            return (
                f"{combine} by (gpu) "
                f"({over_time}({selector}[{window}s]) or {selector})"
            )

        power_avg, power_peak, util_avg, info = await asyncio.gather(
            self._query_prometheus_vector(
                over_session("nvidia_gpu_power_draw_watts", "avg_over_time", "avg"),
                metric="nvidia_gpu_power_draw_watts",
            ),
            self._query_prometheus_vector(
                over_session("nvidia_gpu_power_draw_watts", "max_over_time", "max"),
                metric="nvidia_gpu_power_draw_watts",
            ),
            self._query_prometheus_vector(
                over_session("nvidia_gpu_utilization_percent", "avg_over_time", "avg"),
                metric="nvidia_gpu_utilization_percent",
            ),
            self._query_prometheus_vector(
                f'nvidia_gpu_info{{gpu=~"{match}"}}', metric="nvidia_gpu_info",
            ),
        )
        avg_w = _values_by_card(power_avg)
        peak_w = _values_by_card(power_peak)
        util = _values_by_card(util_avg)
        names = _names_by_card(info)

        if info is not None and not names and avg_w and not _warned_no_gpu_info:
            # Prometheus answered and has power for these cards but no identity
            # series: the exporter image predates nvidia_gpu_info. The row
            # records gpu_model NULL (unknown) rather than guessing a card.
            _warned_no_gpu_info = True
            logger.warning(
                "[GPU] the exporter serves no nvidia_gpu_info series, so "
                "gpu_task_sessions.gpu_model is recorded NULL. Rebuild the "
                "gpu-exporter image (deploy-checkout-sync does this when "
                "scripts/nvidia-smi-exporter.py changes)."
            )

        def read_all(values: dict[int, Any]) -> bool:
            return all(card in values for card in cards)

        return _SessionGpuSample(
            gpu_model=(
                " + ".join(names[card] for card in cards) if read_all(names) else None
            ),
            avg_utilization_pct=(
                sum(util[card] for card in cards) / len(cards) if read_all(util) else None
            ),
            avg_power_watts=(
                sum(avg_w[card] for card in cards) if read_all(avg_w) else None
            ),
            peak_power_watts=(
                sum(peak_w[card] for card in cards) if read_all(peak_w) else None
            ),
        )

    async def _emit_exporter_finding(self, metric: str, detail: str) -> None:
        """Surface an nvidia-smi-exporter unreachability finding so the
        operator hears about persistently-broken telemetry instead of
        the scheduler silently treating it as "GPU idle".

        Dedup key folds repeated identical failures into one alert per
        operator cycle; the brain dispatcher applies its own dedup on
        top so this is upper-bound noise control.
        """
        try:
            from poindexter.utils.findings import emit_finding
            emit_finding(
                source="gpu_scheduler",
                kind="nvidia_exporter_unreachable",
                severity="warn",
                title=(
                    f"GPU scheduler cannot read {metric} from Prometheus"
                ),
                body=(
                    f"Prometheus instant query for {metric} failed: {detail} "
                    f"(GET {_prometheus_query_url()}/api/v1/query). The "
                    "scheduler treats the missing reading as unknown: the "
                    "gaming check proceeds as if the GPU were idle, and "
                    "gpu_task_sessions rows record NULL for the figure "
                    "(poindexter#455 — fail-loud, not silent). Check the "
                    "poindexter-prometheus container and that the nvidia-smi "
                    "scrape target (gpu-exporter:9835) is up."
                ),
                dedup_key=f"nvidia_exporter_unreachable_{metric}",
            )
        except Exception:
            # silent-ok: this IS the finding path (nvidia_exporter_unreachable
            # above) — a failure emitting it can't be surfaced without
            # recursing, and observability must never gate the scheduler.
            logger.debug(
                "emit_finding unavailable in gpu_scheduler", exc_info=True,
            )

    async def _query_prometheus_vector(
        self, query: str, *, metric: str | None = None,
    ) -> list[dict[str, Any]] | None:
        """Every series an instant query returns, or ``None`` when it failed.

        ``[]`` is a successful query with no series (no recent scrape), which
        is not an outage and stays quiet. A connectivity or non-200 failure
        logs a warning and emits the ``nvidia_exporter_unreachable`` finding,
        keyed on ``metric``: the metric FAMILY, not the expression, so a
        windowed query whose range changes on every call still folds into one
        alert per family. ``metric`` defaults to ``query`` for a bare selector.
        """
        family = metric or query
        url = f"{_prometheus_query_url()}/api/v1/query"
        try:
            client = self._get_http_client()
            resp = await client.get(url, params={"query": query}, timeout=5)
            if resp.status_code != 200:
                logger.warning(
                    "[GPU] Prometheus query %s returned HTTP %s — reading unavailable",
                    family, resp.status_code,
                )
                await self._emit_exporter_finding(family, f"HTTP {resp.status_code}")
                return None
            payload = resp.json()
            return list((payload.get("data") or {}).get("result") or [])
        except Exception as exc:
            logger.warning(
                "[GPU] Prometheus unreachable for %s: %s: %s",
                family, type(exc).__name__, exc,
            )
            await self._emit_exporter_finding(family, f"{type(exc).__name__}: {exc}")
            return None

    async def _query_prometheus_scalar(self, metric: str) -> float | None:
        """Return the latest scalar value of ``metric`` from Prometheus, or None.

        Runs an instant query against the Prometheus HTTP API and reads
        ``data.result[0].value[1]``. A genuine connectivity / non-200 failure
        emits the operator finding (telemetry is broken); an empty result
        (Prometheus is up but has no recent scrape of the metric) returns None
        quietly — a transient scrape gap is not a pageable outage.
        """
        result = await self._query_prometheus_vector(metric)
        if not result:
            if result is not None:
                logger.debug(
                    "[GPU] Prometheus has no series for %s yet (no recent scrape)",
                    metric,
                )
            return None
        try:
            # Instant-vector sample: value = [<unix_ts>, "<scalar as string>"].
            return float(result[0]["value"][1])
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            logger.warning(
                "[GPU] Prometheus returned an unreadable sample for %s: %s: %s",
                metric, type(exc).__name__, exc,
            )
            await self._emit_exporter_finding(metric, f"{type(exc).__name__}: {exc}")
            return None

    async def render_card_users(self, top: int = 3) -> str:
        """The programs holding the most memory on the render card, largest first.

        ``"ffxvi.exe 11.2 GB, python 1.3 GB"``, or ``""`` when the exporter
        doesn't say. For messages only: nothing decides on it.
        """
        idx = _cfg_int("pipeline_gpu_index", 0)
        rows = await self._query_prometheus_vector(
            f'topk({top}, sum by (process) (nvidia_gpu_process_memory_mib{{gpu="{idx}"}}))',
            metric="nvidia_gpu_process_memory_mib",
        )
        held = sorted(
            ((float(r["value"][1]), r["metric"].get("process") or "unknown") for r in rows or []),
            reverse=True,
        )
        return ", ".join(f"{name} {mib / 1024:.1f} GB" for mib, name in held)

    async def _get_gpu_utilization(self) -> float | None:
        """Current utilization (%) of the pipeline GPU, via Prometheus.

        The external-workload (gaming) check's reading, taken from
        ``pipeline_gpu_index``, the card that heuristic has always watched.
        Per-session figures come from :meth:`_sample_session_gpus` instead.
        """
        idx = _cfg_int("pipeline_gpu_index", 0)
        return await self._query_prometheus_scalar(
            f'nvidia_gpu_utilization_percent{{gpu="{idx}"}}'
        )

    async def _wait_for_gaming_clear(self) -> None:
        """Block until GPU is not being used by an external workload (gaming).

        Uses consecutive checks to avoid false positives from brief GPU spikes.
        All thresholds are DB-configurable via app_settings.

        Guard: if the pipeline already holds the GPU lock (self._current_owner
        is set), any high utilization is ours — not a game.  Without this check
        a queued task would see the running task's Ollama inference as "gaming"
        and stall for confirm_checks + clear_checks intervals (poindexter#579).
        """
        # Game mode (explicit operator signal) outranks every heuristic below,
        # and outranks the _current_owner guard too: the operator has claimed
        # the GPU for a known window, so a NEW acquire must be refused rather
        # than queued. Reentrant acquires never reach here — lock() returns on
        # _gpu_session_active before calling us — so this only rejects genuinely
        # new GPU work. Raising (instead of waiting out a multi-hour window)
        # lets fail-soft callers skip honestly this cycle; the eta is exact
        # rather than estimated, because game mode has a real expiry.
        from poindexter.services import game_mode, gpu_admission

        gm = game_mode.status_from_config(_sc())
        if gm.active:
            raise gpu_admission.GpuBusyError("game_mode", float(gm.seconds_remaining))

        if self._current_owner is not None:
            return

        # The stack is the only thing running models on this GPU, so all
        # cross-process contention is already serialized by the pg_advisory_lock
        # (and the in-process asyncio.Lock for same-process callers). A sibling
        # stack process holding the GPU is NOT an external workload — treating its
        # high utilisation as "gaming" here is what produced the 407s phantom
        # pause (validation finding 4a). The util-based wait below only makes
        # sense when the operator SHARES this GPU with a non-stack app (e.g. a
        # game on the same box); gated off by default.
        if not _cfg_bool("gpu_external_workload_wait_enabled", False):
            return

        threshold = _cfg_int("gpu_busy_threshold_percent", _DEFAULT_GPU_BUSY_THRESHOLD)
        check_interval = _cfg_int("gpu_gaming_check_interval", _DEFAULT_GAMING_CHECK_INTERVAL)
        confirm_checks = _cfg_int("gpu_gaming_confirm_checks", _DEFAULT_GAMING_CONFIRM_CHECKS)
        clear_checks = _cfg_int("gpu_gaming_clear_checks", _DEFAULT_GAMING_CLEAR_CHECKS)

        # Quick check — if GPU is idle, proceed immediately
        util = await self._get_gpu_utilization()
        if util is None or util < threshold:
            if self._gaming_detected:
                pause_duration = time.monotonic() - self._gaming_paused_since
                self._total_gaming_paused_s += pause_duration
                logger.info("[GPU] External GPU workload cleared — resuming pipeline (paused %.0fs)", pause_duration)
                self._gaming_detected = False
            return

        # GPU is busy — confirm it's sustained (not a brief spike)
        busy_count = 1
        while busy_count < confirm_checks:
            await asyncio.sleep(check_interval)
            util = await self._get_gpu_utilization()
            if util is not None and util >= threshold:
                busy_count += 1
            else:
                return  # Was just a spike, proceed

        # Confirmed: external workload detected
        if not self._gaming_detected:
            self._gaming_detected = True
            self._gaming_paused_since = time.monotonic()
            logger.info("[GPU] External/unowned GPU workload detected (util=%.0f%%) — pausing pipeline", util)

        # Wait until GPU usage drops for clear_checks consecutive checks. The
        # watch tells this run's heartbeat that it is waiting on purpose; it is
        # released on every exit, including a cancelled wait.
        watch = _external_pause_watch.get()
        clear_count = 0
        with watch.pausing() if watch is not None else nullcontext():
            while clear_count < clear_checks:
                await asyncio.sleep(check_interval)
                util = await self._get_gpu_utilization()
                if util is None or util < threshold:
                    clear_count += 1
                else:
                    clear_count = 0  # Reset — still gaming

        pause_duration = time.monotonic() - self._gaming_paused_since
        self._total_gaming_paused_s += pause_duration
        logger.info("[GPU] External GPU workload cleared — resuming pipeline (paused %.0fs)", pause_duration)
        self._gaming_detected = False

    async def _unload_ollama_models(self) -> None:
        """Unload all Ollama models to free VRAM for image-gen / the video render.

        Delegates to the unified ``unload_loaded_ollama_models`` so the
        eviction is *confirmed*: it re-polls ``/api/ps`` until the model is
        gone before returning, rather than firing ``keep_alive:0`` and hoping.
        The caller (the ``image_gen`` / ``video`` lock owner) loads its diffusion /
        video model the instant we return; on a single 32 GB GPU shared with
        the desktop, returning while the 18 GB writer is still resident
        overlaps the two models, exhausts VRAM, and freezes WDDM. Tunable via
        the ``pipeline_writer_unload_confirm_*`` app_settings.
        """
        # EVERY configured Ollama host, not just the primary (poindexter#992).
        # Per-model routing can pin a model to its own instance — the operator
        # box runs a second GPU-pinned Ollama for qwen3-vl — and the media
        # pipeline loads exactly that vision model right before the hero
        # render. Clearing only the primary left ~20 GB resident and wan
        # OOM'd anyway. One host = identical behaviour to before.
        from poindexter.services.llm_providers.ollama_unload import ollama_base_urls

        site_config = _sc()
        try:
            hosts = ollama_base_urls(site_config)
        except Exception:  # noqa: BLE001 — fall back to the primary-only path
            hosts = [""]
        for host in hosts or [""]:
            try:
                await unload_loaded_ollama_models(
                    site_config=site_config,
                    base_url_override=host,
                    confirm=_cfg_bool("pipeline_writer_unload_confirm_enabled", True),
                    confirm_timeout_seconds=_cfg_int(
                        "pipeline_writer_unload_confirm_timeout_seconds", 15,
                    ),
                    poll_interval_seconds=_cfg_float(
                        "pipeline_writer_unload_poll_interval_seconds", 0.5,
                    ),
                )
            except Exception as exc:  # noqa: BLE001 — eviction is best-effort;
                # a failure here must never wedge the GPU lock or fail the
                # task, and one unreachable host must not skip the others.
                logger.warning(
                    "Failed to unload Ollama models at %s: %s",
                    host or "primary", exc,
                )

    async def reclaim_render_vram(
        self, *, include_ollama: bool = True, exclude: Collection[str] = (),
        soft: Collection[str] = (),
    ) -> None:
        """Run the render-GPU VRAM reclaim ladder — every idle media sidecar.

        One ladder, shared by every caller that needs render-GPU headroom:
        the media dispatch free-VRAM gate
        (``dispatch_media_pipeline._attempt_vram_reclaim``), the LLM
        cold-load guard (``services.llm_providers.coldload_guard`` —
        2026-08-25: an ~18 GB ``structured_extraction_model`` cold-load hit
        the render GPU where ComfyUI idle-squatted 7.4 GB between renders;
        the CUDA OOM storm crashed Chrome + Claude Desktop, whose GPU
        processes render on that same card), and
        ``prepare_mode('ollama'/'idle')``. Divergent per-caller lever lists
        are how stable-audio sat unreachable while "the ladder" dutifully
        evicted services holding almost nothing (poindexter#999) — add new
        rungs HERE, not at a call site.

        ``exclude`` names levers the caller must keep alive because it is
        about to use that sidecar (the presenter render excludes ``comfyui``).
        A reclaimed-then-restarted callee loses the prompt the caller just
        submitted, so this is correctness, not an optimisation.

        ``soft`` names levers to run WITHOUT their hard rung — the sidecar is
        asked to drop what it holds (ComfyUI ``/free``) but is never queued
        for a restart. This is what the callee-protection above should have
        been for the presenter (2026-09-22): ``exclude=("comfyui",)`` skipped
        ComfyUI entirely, so the 13-17 GB of i2v/S2V weights it keeps
        between prompts stayed on the card, the presenter floor read
        "13.8 GB usable" for its whole wait, and both presenter shots of a
        render became brand cards. A soft ``/free`` measured on the same
        card released 13.7 GB -> 0.8 GB in six seconds, with nothing in
        flight, and ComfyUI reloads the next model from its RAM cache. A
        name in both ``exclude`` and ``soft`` is excluded.

        ``include_ollama=False`` is the LLM-side variant: it clears the
        media sidecars to make room FOR an Ollama load, where evicting
        Ollama's own models is pointless (its scheduler already evicts per
        ``OLLAMA_MAX_LOADED_MODELS``).

        Rung isolation: the callees are best-effort and catch internally,
        but that makes "never raises" an incidental property of their
        current implementations rather than a guarantee of this ladder. An
        exception escaping an early lever must not skip the later ones.
        """
        gentle = {str(x).strip().lower() for x in (soft or ())}

        def _hardness(name: str) -> bool:
            return name not in gentle

        levers: list[tuple[str, Callable[[], Any]]] = []
        if include_ollama:
            levers.append(("ollama", self._unload_ollama_models))
        levers.extend((
            ("image-gen", lambda: self._unload_image_gen(hard=_hardness("image-gen"))),
            ("chatterbox", self._unload_chatterbox),
            ("wan", lambda: self._unload_wan(hard=_hardness("wan"))),
            ("stable-audio", lambda: self._unload_stable_audio(hard=_hardness("stable-audio"))),
            ("comfyui", lambda: self._unload_comfyui(hard=_hardness("comfyui"))),
            # Soft-only rung (2026-09-23): drops RIFE's idle model, is never
            # queued for a restart, and RIFE refuses while it is interpolating.
            # speaches has no rung on purpose: see the note above _unload_rife.
            ("rife", self._unload_rife),
        ))
        skip = {str(x).strip().lower() for x in (exclude or ())}
        for name, call in levers:
            if name in skip:
                # The caller is about to USE this sidecar. Reclaiming it here
                # is self-defeating: the hard rung frees ~0 GB on an idle
                # ComfyUI, the squat rule (GPU short) then queues a RESTART,
                # and the brain bounces the container seconds after the
                # caller has submitted its prompt — the prompt dies with the
                # process and the caller polls a ghost until its timeout.
                # 2026-09-16 17:02Z: presenter render, restart request
                # 17:02:35, ComfyUI back at 17:02:56, hero prompt lost, the
                # render sat idle for its whole 900 s budget.
                logger.info("[GPU] VRAM reclaim lever %r skipped — the caller needs it", name)
                continue
            try:
                await call()
            except Exception as exc:  # noqa: BLE001 — best-effort by contract
                from poindexter.utils.exception_format import describe_exception

                logger.warning(
                    "[GPU] VRAM reclaim lever %r failed (continuing with "
                    "the rest): %s",
                    name, describe_exception(exc),
                )

    async def prepare_mode(self, mode: str):
        """Actively prepare GPU for a specific workload mode.

        Call this BEFORE a pipeline stage that needs a different GPU workload.
        The pipeline knows what's coming next — no idle timeouts needed.

        Modes:
            "ollama"    — clear every idle media sidecar; Ollama auto-loads
                          on the next request
            "image_gen" — unload Ollama models, image-gen server loads on next /generate
            "idle"      — unload everything, free all VRAM
        """
        if mode == "image_gen":
            await self._unload_ollama_models()
            # ComfyUI holds the fan-out image models (~17-28GB) between posts
            # and has NO idle unload — measured 2026-08-16..24: 36 silent
            # image-gen 503s in 8 days because z-image could not load beside
            # a resident Qwen, so the zimage candidate vanished from 24/32
            # fan-outs and inline images degraded. The rung declines while a
            # ComfyUI render is in flight and no-ops when the sidecar is
            # absent, so this is safe on every install.
            await self._unload_comfyui()
            logger.info(
                "[GPU] Prepared for image_gen — Ollama models + ComfyUI "
                "unloaded",
            )
        elif mode == "ollama":
            # The 2026-08-25 cold-load OOM went straight through the old
            # image-gen-only variant of this mode: ComfyUI (not image-gen)
            # was the squatter. "Room for Ollama" means every media rung.
            await self.reclaim_render_vram(include_ollama=False)
            logger.info("[GPU] Prepared for Ollama — media sidecars unloaded")
        elif mode == "idle":
            await self.reclaim_render_vram(include_ollama=True)
            logger.info("[GPU] All models unloaded — VRAM freed")

    async def _unload_image_gen(self, hard: bool = False):
        """Tell the image-gen server to unload its model and free VRAM immediately.

        ``hard=True`` (the render-GPU VRAM reclaim path — 2026-07-12
        desktop-lockup fix, PR 2) asks the server to exit its process after
        unloading, since ``torch.cuda.empty_cache()`` alone does not return
        the CUDA context to the host under WSL2. Docker's
        ``restart: unless-stopped`` brings it back; it lazy-loads on the next
        ``/generate``. Default stays soft (no body) for the pre-existing
        ``prepare_mode('ollama'/'idle')`` callers.
        """
        from poindexter.services.bootstrap_defaults import DEFAULT_IMAGE_GEN_URL
        image_gen_url = _sc_get("image_gen_server_url", DEFAULT_IMAGE_GEN_URL)
        try:
            client = self._get_http_client()
            kwargs: dict = {"timeout": 10}
            if hard:
                kwargs["json"] = {"hard": True}
            # Read BEFORE the unload so the verifier can tell "released
            # nothing" from "there was nothing to release".
            before_gb = await self._render_free_vram_gb() if hard else None
            declined = False
            trusted: str | None = None
            resp = await client.post(f"{image_gen_url}/unload", **kwargs)
            if resp.status_code == 200:
                declined = self._declined_hard_unload(resp)
                trusted = self._trusted_decline(resp) if declined else None
                logger.info(
                    "[GPU] image-gen model unloaded via /unload endpoint%s",
                    " (hard)" if hard else "",
                )
            if hard:
                # No busy_check: image-gen has no in-flight guard at all
                # (poindexter#1024 — a reclaim mid-still-phase self-exits it
                # and fails every remaining shot). This verification cannot
                # make that worse: it only ever fires when the unload freed
                # NOTHING, i.e. when the self-exit did not happen and there
                # is no in-flight work to lose. Fixing the guard is #1024.
                await self._verify_reclaim_or_restart(
                    service="image-gen",
                    container="poindexter-image-gen-server",
                    before_gb=before_gb,
                    declined=declined,
                    trusted_decline=trusted,
                )
        except Exception as exc:
            # silent-ok: poindexter#455 — used to be `except: pass`. Log at
            # debug because the image-gen server being offline is the common
            # case (it's only running when image-gen phase is active), not a
            # genuine bug. A persistent failure would surface via the
            # nvidia-exporter finding when image-gen is supposed to be up.
            #
            # For hard=True this exception is the EXPECTED path: os._exit(0)
            # kills the process before uvicorn can flush the response, so the
            # connection resets — that's the reclaim working, not a failure.
            logger.debug(
                "[GPU] image-gen /unload call failed (%s): %s: %s",
                "expected — hard unload exits before responding" if hard
                else "server likely offline",
                type(exc).__name__, exc,
            )

    async def _unload_chatterbox(self, hard: bool = False):
        """Tell the chatterbox TTS sidecar to release its model's VRAM.

        Chatterbox holds VRAM outside this scheduler entirely — it isn't a
        lock owner, it just caches its model after narrating. Before the
        idle-unload existed it squatted through the whole subsequent video
        render (Glad-Labs/poindexter#940: dispatch_media_pipeline deferring on
        "free VRAM 24.0 GB < 25 GB required"). The sidecar unloads itself on
        an idle timer; this is the on-demand lever for the reclaim path, for
        when the render can't wait out the timeout.

        The ladder calls it soft: the model (3.9 GB) goes now, and the CUDA
        context it leaves (660-704 MiB) goes when the sidecar's own idle pass
        exits, ``CHATTERBOX_IDLE_TIMEOUT_S`` after the last request (2026-09-25).
        The sidecar answers ``busy`` while a synthesis is in flight rather than
        waiting it out.

        Unlike image-gen, a hard unload here DOES answer before exiting (the
        sidecar defers its ``os._exit`` briefly), so a reset connection is a
        real failure rather than the expected path.

        Best-effort: the `tts-hq` profile is opt-in, so the sidecar being
        absent is the common case, not a bug.
        """
        from poindexter.services.bootstrap_defaults import DEFAULT_CHATTERBOX_URL

        # One source of truth for where chatterbox lives: the provider's
        # base_url, minus the OpenAI-shaped `/v1` suffix that /unload isn't
        # under. `or` (not a get-default) because the app_settings unset
        # sentinel is '', which would otherwise yield a bare "/unload".
        base = _sc_get(
            "plugin.tts_provider.chatterbox.base_url", DEFAULT_CHATTERBOX_URL,
        ) or DEFAULT_CHATTERBOX_URL
        root = base.rstrip("/").removesuffix("/v1")
        try:
            client = self._get_http_client()
            resp = await client.post(
                f"{root}/unload", timeout=15, json={"hard": hard},
            )
            if resp.status_code == 200:
                logger.info(
                    "[GPU] chatterbox /unload%s answered: %s",
                    " (hard)" if hard else "", resp.text[:160],
                )
            else:
                logger.warning(
                    "[GPU] chatterbox /unload returned %d: %s",
                    resp.status_code, (getattr(resp, "text", "") or "")[:200],
                )
        except Exception as exc:
            # silent-ok: a transport failure here means the sidecar isn't
            # listening, and `tts-hq` is an opt-in compose profile — on most
            # installs it is never running, so warning would be pure noise on
            # every reclaim. A chatterbox that IS up but failing to unload
            # answers with a non-200 and takes the warning branch above, and
            # a persistent leak shows up as VRAM on the Hardware & Power
            # dashboard. Same posture as _unload_image_gen (poindexter#455).
            logger.debug(
                "[GPU] chatterbox /unload call failed (sidecar likely not "
                "running — tts-hq is opt-in): %s: %s",
                type(exc).__name__, exc,
            )

    async def _unload_wan(self, hard: bool = False):
        """Tell the wan-server to release its VRAM (poindexter#962).

        The wan idle unloader drops the pipeline OBJECTS on its own timer,
        but torch's caching allocator keeps the multi-GB reserved pool + CUDA
        context until the process exits — observed 10,240 MiB still held
        ~6.5h after the last render, pinning the render GPU under the
        dispatch free-VRAM gate all night with nothing on the reclaim ladder
        able to touch it. ``hard=True`` asks the server to exit after
        unloading (mirroring image-gen's contract, including its
        ``nothing_to_reclaim`` decline when the reserved pool is below the
        ``WAN_HARD_UNLOAD_MIN_RESERVED_MB`` floor); Docker's
        ``restart: unless-stopped`` brings it back and it lazy-loads on the
        next ``/generate``.

        URL resolution reuses the provider's own chain
        (``wan_server_url`` → plugin namespace → default ``:9840``) so the
        reclaim hits the exact server the render will.
        """
        from poindexter.services.video_providers.wan2_1 import _resolve_server_url

        base = _resolve_server_url({}, _sc()).rstrip("/")
        try:
            client = self._get_http_client()
            kwargs: dict = {"timeout": 10}
            if hard:
                kwargs["json"] = {"hard": True}
            # Read BEFORE the unload so the verifier can tell "released
            # nothing" from "there was nothing to release".
            before_gb = await self._render_free_vram_gb() if hard else None
            declined = False
            trusted: str | None = None
            resp = await client.post(f"{base}/unload", **kwargs)
            if resp.status_code == 200:
                declined = self._declined_hard_unload(resp)
                trusted = self._trusted_decline(resp) if declined else None
                logger.info(
                    "[GPU] wan model unloaded via /unload endpoint%s (%s)",
                    " (hard)" if hard else "",
                    (getattr(resp, "text", "") or "")[:120],
                )
            if hard:
                await self._verify_reclaim_or_restart(
                    service="wan",
                    container="poindexter-wan-server",
                    before_gb=before_gb,
                    declined=declined,
                    trusted_decline=trusted,
                )
        except Exception as exc:
            # silent-ok: same posture as _unload_image_gen — for hard=True a
            # reset connection IS the reclaim working (os._exit(0) fires
            # before uvicorn flushes the response when the floor is met), and
            # for soft the server being down between renders is the common
            # case, not a bug.
            logger.debug(
                "[GPU] wan /unload call failed (%s): %s: %s",
                "expected — hard unload may exit before responding" if hard
                else "server likely offline",
                type(exc).__name__, exc,
            )

    async def _comfyui_busy(self, client: Any, base: str) -> bool:
        """True when ComfyUI has work running or queued.

        Unparseable/absent queue reads as BUSY: skipping one reclaim is far
        cheaper than evicting a render we could not see (poindexter#3094).
        """
        try:
            queue = await client.get(f"{base}/queue", timeout=10)
        except Exception:  # noqa: BLE001
            # silent-ok: the profile-gated sidecar being down is the common
            # case, and the caller's own /free attempt reports it. "Not busy"
            # is the right answer for a server that isn't running.
            return False
        if queue.status_code != 200:
            return False
        try:
            q = queue.json()
            return bool(
                (q.get("queue_running") or []) or (q.get("queue_pending") or []),
            )
        except Exception:  # noqa: BLE001
            # silent-ok: an unparseable queue must read as BUSY — skipping one
            # reclaim is far cheaper than evicting a render we couldn't see
            # (poindexter#3094). Failing safe IS the handling.
            return True

    @staticmethod
    def _declined_hard_unload(resp: Any) -> bool:
        """True when a self-exit sidecar answered WITHOUT acting.

        wan / image-gen / stable-audio ``os._exit(0)`` on a real hard unload,
        and that fires before uvicorn flushes — so for these three **a 200 at
        all means they did not exit**. Only ``unloaded`` / ``exiting`` say
        they acted; every other status is the server deliberately declining:

            nothing_to_reclaim         below the reserved-pool floor
            busy_generation_in_flight  a render is running (poindexter#992,
                                       #1024) — the one case where obeying
                                       destroys the very GPU work the reclaim
                                       is trying to make room for
            already_unloaded           nothing left to drop
            degraded                   stable-audio in its degraded state

        Enumerating only ``nothing_to_reclaim`` was not enough and would have
        been actively harmful: wan and stable-audio ALREADY return
        ``busy_generation_in_flight``, so a verifier that missed it would
        measure no VRAM change and restart a service **mid-render** — exactly
        the failure #3094 fixed.

        Unknown/unparseable 200 also counts as a decline. The asymmetry is
        deliberate: a spurious restart costs GPU-minutes and a piece's
        re-dispatch cap, while a missed restart just leaves VRAM squatting
        until the next ladder pass ~10 minutes later, which retries.

        ComfyUI does not use this — its ``/free`` is a native endpoint with no
        status field, and its in-flight protection is the ``/queue`` check.
        """
        if getattr(resp, "status_code", None) != 200:
            # Not a 200: the server errored rather than declining. Fall
            # through to the VRAM measurement, which decides on evidence.
            return False
        try:
            body = resp.json()
        except Exception:  # noqa: BLE001
            # silent-ok: for a self-exit sidecar a 200 means it did NOT exit,
            # so an unreadable reason is still a decline. Failing toward "do
            # not restart" is the safe direction (see the asymmetry above).
            return True
        if not isinstance(body, dict):
            return True
        return body.get("status") not in _UNLOAD_ACTED_STATUSES

    @staticmethod
    def _trusted_decline(resp: Any) -> str | None:
        """Why a hard-unload decline needs no second opinion, or ``None``.

        ``_verify_reclaim_or_restart`` overrides a decline while the render GPU
        is short (the squat rule), because a sidecar that measured itself with
        ``torch.cuda.memory_reserved()`` cannot see its own CUDA context:
        stable-audio answered ``nothing_to_reclaim`` at reserved=0 while its
        process held 9-11 GB. Two declines carry their own proof and are not
        overridden:

        - ``busy_generation_in_flight`` / ``busy``: the sidecar is working.
          Before 2026-09-25 the squat rule restarted it anyway whenever the
          card was short, and a card is short precisely while a render runs;
          the brain's footprint guard then saw a render-sized footprint and
          let the restart through.
        - ``nothing_to_reclaim`` with ``vram_process_source: "nvml"``
          (2026-09-25): the sidecar counted itself with the driver, CUDA
          context included, and holds less than its exit floor. A restart
          could return no more than that.
        """
        if getattr(resp, "status_code", None) != 200:
            return None
        try:
            body = resp.json()
        except Exception:  # noqa: BLE001
            # silent-ok: an unreadable body proves nothing, so the decline
            # stays subject to the squat rule, exactly as before this existed.
            return None
        if not isinstance(body, dict):
            return None
        status = body.get("status")
        if status in _BUSY_DECLINE_STATUSES:
            return f"{status}: work in flight, a restart would kill it"
        if status == "nothing_to_reclaim" and body.get("vram_process_source") == "nvml":
            return (
                f"it holds {body.get('vram_process_mb')} MiB as the driver counts "
                f"it, below its {body.get('min_process_mb')} MiB exit floor"
            )
        return None

    @staticmethod
    async def _sidecar_credit_gb(registry: Any, gpu_index: int) -> float | None:
        """Sidecar reclaim credit for one card, or ``None`` when unanswerable.

        Guarded on its own, deliberately. The card-assembly loop that calls
        this is wrapped in a broad ``except`` that empties ``cards`` — which
        DISABLES the fit gate entirely (it fails open). A registry that
        predates this tier, or any future failure inside it, must therefore
        degrade to "unknown sidecar credit" and leave the free-VRAM and Ollama
        tiers intact; it must never take the whole gate down with it. Same
        lesson as the partial-probe-stub GPU flake: stub every seam the path
        crosses, and make a missing one local.
        """
        fn = getattr(registry, "reclaimable_sidecar_gb", None)
        if fn is None:
            return None
        try:
            return await fn(gpu_index)
        except Exception as exc:  # noqa: BLE001 — one tier's failure is not the gate's
            logger.warning(
                "[GPU] sidecar reclaim credit unreadable for gpu%d (%s: %s) — "
                "treating as unknown; the free/Ollama tiers still apply",
                gpu_index, type(exc).__name__, exc,
            )
            return None

    async def _verify_reclaim_or_restart(
        self,
        *,
        service: str,
        container: str,
        before_gb: float | None,
        declined: bool = False,
        trusted_decline: str | None = None,
        busy_check: Any = None,
    ) -> None:
        """Bounce ``container`` when its hard unload freed nothing.

        Shared by every hard rung, because the failure it catches has now
        recurred four times across four different services and a per-rung
        copy is how the ladder drifted apart before (poindexter#999: a rung
        missing from "the ladder" is invisible precisely when it matters).

        **The success signal differs per service, so the caller decides what
        it saw and this function only measures the consequence.**

        - ComfyUI answers ``/free`` with 200 whether or not it freed anything.
        - wan / image-gen / stable-audio ``os._exit(0)`` on a real hard unload,
          which fires BEFORE uvicorn flushes — so a *reset connection* is the
          reclaim working, and a clean 200 carrying
          ``status: nothing_to_reclaim`` is a legitimate decline below the
          reserved-pool floor.

        ``declined=True`` means the server said there was nothing to reclaim.
        While the render GPU has room that is trusted: restarting then would
        bounce a healthy service for doing its job, which is the mistake this
        guard exists to avoid. While it is short, a decline measured on
        torch's allocator view is treated as a squat (the allocator cannot see
        a CUDA context). ``trusted_decline`` (from ``_trusted_decline``) names
        the declines that carry their own proof, busy or measured by the
        driver: those are never restarted, however short the card.

        Measured 2026-08-25 (poindexter#1019): ComfyUI held **20,700 MiB**
        with an empty queue, ``/free`` returned 200 and released **0**, and a
        ``docker restart`` freed ~20 GB immediately. What squats is the
        caching-allocator pool + CUDA context, which only a process exit
        returns — the identical lesson poindexter#999 recorded for
        stable-audio (soft unload freed 3 MiB, restart freed 10.96 GiB).

        The worker has no docker.sock, so the bounce goes through the
        ``service_restart_requests`` queue that brain executes — the same
        mechanism the console restart button uses.

        Fail-safe in five places, because a spurious restart kills renders:
        a trusted decline (busy, or measured by the driver) is never
        restarted, any decline is trusted while the GPU has room, an
        unreadable VRAM figure declines (never bounce blind), an optional
        ``busy_check`` is re-run after the settle (a render may have started),
        and a per-container cooldown stops a squatting sidecar from being
        restarted on every ladder pass.
        """
        if declined and trusted_decline:
            logger.info(
                "[GPU] %s declined the hard unload (%s) — not a squat, no restart",
                service, trusted_decline,
            )
            return
        sc = _sc()
        # A restart is only ever worth it while the render GPU is actually
        # short. Below this much free VRAM a squat matters; above it, a sidecar
        # that freed nothing is simply one that held nothing (ComfyUI idles at
        # ~0.5 GB and can never "free 1 GB" — it was bounced eight times on
        # 2026-09-15 for exactly that), and a sidecar that DECLINED may still be
        # the squatter: stable-audio answered nothing_to_reclaim from its
        # caching allocator's view (reserved=0) while its process held 9-11 GB
        # the driver never returned (poindexter#999 measured the same for a
        # soft unload) — the director then got no_fit on a "full" GPU.
        below_free_gb = sc.get_float("vram_reclaim_restart_below_free_gb", 12.0) or 12.0

        if declined:
            after_gb = await self._render_free_vram_gb()
            if after_gb is None or after_gb >= below_free_gb:
                logger.info(
                    "[GPU] %s declined the hard unload (nothing_to_reclaim) — "
                    "render GPU free=%s GB, trusting the decline",
                    service, "?" if after_gb is None else f"{after_gb:.1f}",
                )
                return
            logger.warning(
                "[GPU] %s declined the hard unload (nothing_to_reclaim) but the "
                "render GPU has only %.1f GB free (< %.1f GB) — its allocator view "
                "cannot see a CUDA context the driver never returned; treating "
                "the decline as a squat",
                service, after_gb, below_free_gb,
            )
            freed = 0.0
            min_freed = sc.get_float("vram_reclaim_min_freed_gb", 1.0) or 1.0
        else:
            if before_gb is None:
                logger.info(
                    "[GPU] %s hard rung: free-VRAM unreadable, cannot verify the "
                    "unload — declining restart rather than bouncing blind",
                    service,
                )
                return

            settle = sc.get_float("vram_reclaim_settle_seconds", 6.0) or 6.0
            await asyncio.sleep(settle)

            after_gb = await self._render_free_vram_gb()
            if after_gb is None:
                logger.info(
                    "[GPU] %s hard rung: post-unload VRAM unreadable — declining restart",
                    service,
                )
                return

            freed = after_gb - before_gb
            min_freed = sc.get_float("vram_reclaim_min_freed_gb", 1.0) or 1.0
            if freed >= min_freed:
                logger.info(
                    "[GPU] %s released %.1f GB (>= %.1f GB floor) — no restart needed",
                    service, freed, min_freed,
                )
                return
            if after_gb >= below_free_gb:
                logger.info(
                    "[GPU] %s hard unload: render GPU free VRAM %.1f -> %.1f GB, "
                    "at or above %.1f GB — nothing to reclaim from it, no restart",
                    service, before_gb, after_gb, below_free_gb,
                )
                return

        # What the findings below report, named per service. This verifier
        # serves every hard rung, yet through 2026-09-25 each finding said
        # "ComfyUI held its VRAM through /free", while ~73% of the restarts it
        # queued in 30 days were image-gen, wan and stable-audio. A declined
        # unload never checks `before_gb`, so it can be unread here; the
        # finding used to raise formatting it and was dropped (648 findings
        # for 667 queued restarts).
        if declined:
            what_happened = (
                f"{service} declined the hard unload (it reported nothing to "
                f"reclaim) while the render GPU had only {after_gb:.1f} GB free, "
                f"under the {below_free_gb:.1f} GB restart threshold"
            )
        else:
            before_text = "unread" if before_gb is None else f"{before_gb:.1f} GB"
            if freed <= -min_freed:
                # Free VRAM FELL during the settle: another load landed on the
                # card, so the unload's own effect cannot be measured. Worded
                # as a fall because "freed -20.6 GB" (what the finding said on
                # 2026-09-28, 30.0 -> 9.3 GB) reads as an arithmetic slip.
                # The brain's footprint check then decides; it skipped that one.
                what_happened = (
                    f"render GPU free VRAM fell {-freed:.1f} GB ({before_text} "
                    f"-> {after_gb:.1f} GB) while {service}'s hard unload "
                    f"settled, so another load landed on the card and what the "
                    f"unload itself freed cannot be measured"
                )
            else:
                # A dip smaller than the floor is noise (desktop transients):
                # "freed 0.0 GB", never "-0.0 GB".
                what_happened = (
                    f"{service}'s hard unload freed {max(freed, 0.0):.1f} GB "
                    f"(render GPU free VRAM {before_text} -> {after_gb:.1f} GB), "
                    f"under the {min_freed:.1f} GB floor"
                )
        squat_extra = {
            "service": service,
            "container": container,
            "declined": declined,
            "freed_gb": round(freed, 2),
            "before_gb": round(before_gb, 2) if before_gb is not None else None,
            "after_gb": round(after_gb, 2),
            "min_freed_gb": min_freed,
        }

        # A render may have started during the settle window.
        if busy_check is not None and await busy_check():
            logger.info(
                "[GPU] %s restart declined — work started during the settle "
                "window (poindexter#3094 posture)",
                service,
            )
            return

        cooldown_min = sc.get_float("vram_reclaim_restart_cooldown_minutes", 5.0) or 5.0
        now = time.monotonic()
        last = _LAST_RESTART_REQUEST.get(container)
        if last is not None and (now - last) < cooldown_min * 60:
            logger.info(
                "[GPU] %s — a restart of %s was already requested %.0fs ago, "
                "within the %.0f-minute cooldown",
                what_happened, container, now - last, cooldown_min,
            )
            return

        pool = _container_pool()
        if pool is not None:
            # The in-memory cooldown above dies with this process (Prefect runs
            # each flow in a fresh subprocess); the queue is the durable record.
            from poindexter.services.service_restart_requests import seconds_since_last_request

            age_s = await seconds_since_last_request(pool, container)
            if age_s is not None and age_s < cooldown_min * 60:
                logger.info(
                    "[GPU] %s — a restart of %s was already queued %.0fs ago by "
                    "another pass, within the %.0f-minute cooldown",
                    what_happened, container, age_s, cooldown_min,
                )
                return
        if pool is None:
            logger.warning(
                "[GPU] %s — a restart of %s is warranted, but no DB pool is "
                "registered to queue it",
                what_happened, container,
            )
            # This is the case a human matters for: the card is short and the
            # self-heal could NOT engage. Warn-level (Discord) — the queued
            # path below is info because the restart itself is the remedy.
            try:
                from poindexter.utils.findings import emit_finding
                emit_finding(
                    source="services.gpu_scheduler",
                    # Historical name: this kind routes every sidecar's squat.
                    kind="comfyui_vram_squat",
                    # States what the verifier OBSERVED (the card is short), not
                    # that this sidecar holds the VRAM: it cannot see a
                    # per-process footprint, and the brain often measures the
                    # suspect at under a gigabyte.
                    title=(
                        f"Render GPU still short after {service}'s hard unload "
                        f"— restart of {container} could NOT be queued"
                    ),
                    body=(
                        f"{what_happened}. No DB pool is registered in this "
                        f"process, so the restart request could not be written "
                        f"to `service_restart_requests`. If {service} is what "
                        f"fills the card, it stays short until something "
                        f"restarts `{container}` by hand."
                    ),
                    severity="warn",
                    dedup_key="comfyui_vram_squat:unqueued",
                    extra=squat_extra,
                )
            except Exception:  # noqa: BLE001
                # silent-ok: already logged at WARNING above; the finding is a
                # second channel, not the outcome.
                logger.debug("[GPU] %s squat (unqueued) finding failed", service, exc_info=True)
            return

        from poindexter.services.service_restart_requests import create_restart_request

        row = await create_restart_request(
            pool, container, requested_by="gpu_vram_reclaim",
        )
        _LAST_RESTART_REQUEST[container] = now
        logger.warning(
            "[GPU] %s — queued a restart of %s (%s); the brain checks its "
            "footprint before acting",
            what_happened, container, row.get("id"),
        )
        try:
            from poindexter.utils.findings import emit_finding

            emit_finding(
                source="services.gpu_scheduler",
                # Historical name: this kind routes every sidecar's squat.
                kind="comfyui_vram_squat",
                # The observation, not a verdict: the verifier sees the card,
                # not the process. The brain measures the suspect's own
                # footprint before acting (stack#3838), and on 2026-09-26 it
                # skipped all six requests with the sidecar at 0.00-0.71 GB.
                title=(
                    f"Render GPU still short after {service}'s hard unload "
                    f"— restart of {container} requested"
                ),
                body=(
                    f"{what_happened}. A restart of `{container}` is queued "
                    f"on `service_restart_requests`.\n\n"
                    f"Queued is not restarted: the brain measures the "
                    f"container's own GPU footprint first and skips the "
                    f"restart when it holds less than the squat floor "
                    f"(stack#3838). The request's `detail` records which "
                    f"happened. A real squat is the caching-allocator pool + "
                    f"CUDA context, which only a process exit returns "
                    f"(poindexter#1019, and #999 before it for stable-audio). "
                    f"A run of skipped restarts means the card is full of "
                    f"something other than {service}."
                ),
                # info, not warn (stack#3585): the restart IS the designed
                # remedy for the caching-allocator squat (poindexter#1019) and
                # it engages ~10x/day on the operator box — every one of those
                # was reaching Discord as if it were a failure. The Findings
                # board keeps the trail; delivery is reserved for the case
                # above where the self-heal could not engage.
                severity="info",
                dedup_key="comfyui_vram_squat",
                extra=squat_extra,
            )
        except Exception:  # noqa: BLE001
            # silent-ok: the restart is already queued and logged at WARNING by
            # this point; a findings-emit failure must not undo it. The
            # operator-visible outcome does not depend on this call.
            logger.debug("[GPU] %s squat finding failed", service, exc_info=True)

    async def _render_free_vram_gb(self) -> float | None:
        """Free VRAM on the render GPU, or None when unreadable."""
        try:
            from poindexter.services.render_vram import render_gpu_free_vram_gb

            return await render_gpu_free_vram_gb(_sc())
        except Exception:  # noqa: BLE001
            # silent-ok: None is a MEANINGFUL return the caller acts on — it
            # declines the restart rather than bouncing blind. Escalating here
            # would page on an unreachable Prometheus, which is already its
            # own signal.
            logger.debug("[GPU] render free-VRAM read failed", exc_info=True)
            return None

    async def _unload_comfyui(self, hard: bool = False):
        """Ask the ComfyUI sidecar to release models + free its torch cache.

        ComfyUI's native ``POST /free {"unload_models": true, "free_memory":
        true}`` is supposed to drop the loaded models AND empty the CUDA
        caching allocator. **It is not reliable.** Measured 2026-08-25
        (poindexter#1019): 20,700 MiB held with an empty queue, ``/free``
        returned 200 and released 0, ``docker restart`` freed ~20 GB.

        So ``hard=True`` now has a real hard path: measure free VRAM before
        and after, and if ``/free`` did not actually release anything, queue
        a container restart through ``service_restart_requests`` (the worker
        has no docker.sock). ``hard=False`` is unchanged — soft callers get
        exactly the old best-effort ``/free``.

        **Declines while a render is in flight** (poindexter#3094's lesson,
        learned on wan: a running renderer IS the "unhealthy GPU" state the
        reclaim fires for, and unloading it mid-generation kills the render
        this ladder exists to enable): checks ``/queue`` first and no-ops
        when anything is running or pending — and re-checks it after the
        settle window before any restart.

        URL resolution reuses the provider's chain
        (``video_comfyui_server_url`` → default ``:8188``) so the reclaim
        hits the exact server the render will. Server absent = debug-log
        no-op, same posture as the other rungs (the profile-gated sidecar
        simply isn't up on installs that use wan21).
        """
        from poindexter.services.video_providers.comfyui import _resolve_server_url

        base = _resolve_server_url({}, _sc()).rstrip("/")
        try:
            client = self._get_http_client()
            if await self._comfyui_busy(client, base):
                logger.info(
                    "[GPU] comfyui /free declined — render in flight "
                    "(poindexter#3094 posture)",
                )
                return
            # Read BEFORE /free so the hard rung can tell "released nothing"
            # from "there was nothing to release".
            before_gb = await self._render_free_vram_gb() if hard else None
            resp = await client.post(
                f"{base}/free",
                json={"unload_models": True, "free_memory": True},
                timeout=10,
            )
            if resp.status_code == 200:
                logger.info(
                    "[GPU] comfyui models unloaded + cache freed via /free%s",
                    " (hard)" if hard else "",
                )
                if hard:
                    await self._verify_reclaim_or_restart(
                        service="comfyui",
                        container="poindexter-comfyui",
                        before_gb=before_gb,
                        busy_check=lambda: self._comfyui_busy(client, base),
                    )
        except Exception as exc:
            # silent-ok: same posture as _unload_wan — the sidecar being
            # down between renders is the common case (profile-gated), not
            # a bug.
            logger.debug(
                "[GPU] comfyui /free call failed (server likely offline): "
                "%s: %s",
                type(exc).__name__, exc,
            )

    async def _unload_stable_audio(self, hard: bool = False):
        """Tell the stable-audio server to release its VRAM (poindexter#999).

        The third instance of one defect: its idle unloader drops the model
        objects but the process keeps the caching-allocator pool, and unlike
        wan / image-gen it had no hard-unload contract AND no seat on the
        reclaim ladder — so nothing in the system could reach it. Measured
        2026-08-07: **10,952 MiB held on the render GPU with
        ``model_loaded: false``**; a soft ``/unload`` freed **3 MiB**, a
        process restart freed **10.96 GiB**. wan needs 25.4 GiB on a 31.8 GiB
        card, so that ghost alone made every hero render impossible and
        produced the "VRAM reclaim freed nothing" findings — the ladder was
        faithfully evicting four services that between them held almost
        nothing.

        ``hard=True`` asks the server to exit after unloading (same contract
        as wan / image-gen, including the ``nothing_to_reclaim`` decline below
        its floor); Docker's restart policy brings it back and it lazy-loads
        on the next ``/generate``.

        URL resolution reuses the provider's own chain so the reclaim hits the
        exact server a render will.
        """
        from poindexter.services.audio_gen_providers.stable_audio_open import (
            _resolve_server_url,
        )

        base = _resolve_server_url({}, _sc()).rstrip("/")
        try:
            client = self._get_http_client()
            kwargs: dict = {"timeout": 10}
            if hard:
                kwargs["json"] = {"hard": True}
            # Read BEFORE the unload so the verifier can tell "released
            # nothing" from "there was nothing to release".
            before_gb = await self._render_free_vram_gb() if hard else None
            declined = False
            trusted: str | None = None
            resp = await client.post(f"{base}/unload", **kwargs)
            if resp.status_code == 200:
                declined = self._declined_hard_unload(resp)
                trusted = self._trusted_decline(resp) if declined else None
                logger.info(
                    "[GPU] stable-audio unloaded via /unload endpoint%s (%s)",
                    " (hard)" if hard else "",
                    (getattr(resp, "text", "") or "")[:120],
                )
            if hard:
                await self._verify_reclaim_or_restart(
                    service="stable-audio",
                    container="poindexter-stable-audio",
                    before_gb=before_gb,
                    declined=declined,
                    trusted_decline=trusted,
                )
        except Exception as exc:
            # silent-ok: identical posture to _unload_wan / _unload_image_gen —
            # for hard=True a reset connection IS the reclaim working
            # (os._exit(0) fires before uvicorn flushes), and for soft the
            # server being idle-down between renders is the common case.
            logger.debug(
                "[GPU] stable-audio /unload call failed (%s): %s: %s",
                "expected — hard unload may exit before responding" if hard
                else "server likely offline",
                type(exc).__name__, exc,
            )

    # speaches has no unload rung (2026-09-24). Its model API cannot drop an
    # idle Whisper model safely: DELETE /api/ps/{model} holds the Whisper
    # manager's threading.Lock while unloading, and the unload callback takes
    # that same non-reentrant lock again on the same thread. The request never
    # returns, and every later transcription blocks on the lock while /health
    # keeps answering 200. Reproduced on a throwaway container of the pinned
    # image. Prod showed the same signature on 2026-09-24, an off-timer unload
    # right after a GET /api/ps and then loads that never acquired the lock,
    # and speaches stayed wedged from 13:19 to 18:48; every render in between
    # lost its captions. Idle Whisper leaves the card on speaches' own
    # WHISPER__TTL timer instead: the timer thread does not hold the manager
    # lock, so that path cannot deadlock.

    async def _unload_rife(self) -> None:
        """Ask the RIFE interpolation sidecar to drop its model. Soft only.

        RIFE keeps its model after interpolating a hero clip, about 0.86 GB
        on the card, which on 2026-09-23 was exactly the 0.2 GB a later hero
        wait fell short by. The soft unload frees the model and the cached
        allocator pool. The CUDA context (622 MiB, measured 2026-09-25) stays
        until RIFE's own idle pass exits it, ``RIFE_IDLE_TIMEOUT`` after the
        last clip. This rung stays soft on purpose: it runs before every hero
        and on every newcomer eviction, and exiting RIFE each time costs the
        next clip ~2 s of cold start and bumps its restart count once per
        clip, while the restart-loop probe pages at three per brain cycle.
        The sidecar answers ``busy`` while an interpolation is in flight, so
        this can never cut one short.
        """
        base = _sc_get("rife_server_url", "")
        if not base:
            return
        try:
            client = self._get_http_client()
            resp = await client.post(
                f"{base.rstrip('/')}/unload", timeout=15, json={"hard": False},
            )
            if resp.status_code == 200:
                logger.info("[GPU] rife /unload answered: %s", resp.text[:160])
            else:
                logger.warning(
                    "[GPU] rife /unload returned %d: %s",
                    resp.status_code, (getattr(resp, "text", "") or "")[:200],
                )
        except Exception as exc:
            # silent-ok: RIFE is an optional sidecar; unreachable = not on the card.
            logger.debug(
                "[GPU] rife /unload call failed (sidecar likely offline): %s: %s",
                type(exc).__name__, exc,
            )

    @property
    def is_busy(self) -> bool:
        return self._any_gate_locked()

    @property
    def is_gaming(self) -> bool:
        return self._gaming_detected

    @property
    def status(self) -> dict:
        current_pause = round(time.monotonic() - self._gaming_paused_since, 1) if self._gaming_detected else 0
        return {
            "busy": self._any_gate_locked(),
            "owner": self._current_owner,
            "model": self._current_model,
            # A live session, not merely a held gate: a gate-holder still
            # parked at the pg step has no acquire time of its own yet.
            "duration_s": round(time.monotonic() - self._acquired_at, 1) if self._sessions else 0,
            "gaming_detected": self._gaming_detected,
            "gaming_paused_s": current_pause,
            "total_gaming_paused_s": round(self._total_gaming_paused_s + current_pause, 1),
            # poindexter#731 — cross-process lock observability
            "pg_advisory_lock_held": bool(self._pg_holds),
            # The whole-GPU key stays the headline for backcompat (console +
            # existing tests read it). `pg_advisory_lock_keys` is what this
            # process's sessions ACTUALLY hold once device scoping is on — a
            # list, because a caller spanning two cards holds two keys and two
            # sessions on different cards hold one each.
            "pg_advisory_lock_key": GPU_ADVISORY_LOCK_KEY,
            "pg_advisory_lock_keys": sorted({k for h in self._pg_holds for k in h.keys}),
            "gpu_lock_scoping_enabled": _gpu_lock_scoping_enabled(),
            "config": {
                "threshold_percent": _cfg_int("gpu_busy_threshold_percent", _DEFAULT_GPU_BUSY_THRESHOLD),
                "check_interval_s": _cfg_int("gpu_gaming_check_interval", _DEFAULT_GAMING_CHECK_INTERVAL),
                "confirm_checks": _cfg_int("gpu_gaming_confirm_checks", _DEFAULT_GAMING_CONFIRM_CHECKS),
                "clear_checks": _cfg_int("gpu_gaming_clear_checks", _DEFAULT_GAMING_CLEAR_CHECKS),
            },
        }


# Module-level singleton
gpu = GPUScheduler()
