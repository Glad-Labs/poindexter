"""TemplateRunner — LangGraph-based orchestration backbone (v1 POC).

The Phase 1 lift from the dynamic-pipeline-composition lift.

What this is in v1 (POC):

- A thin wrapper around LangGraph's ``StateGraph.compile().ainvoke()``.
- Identity-adapter for existing Stage instances → LangGraph nodes (the
  12 canonical stages run unchanged when wrapped via :func:`make_stage_node`).
- Lookup of named template factories from
  ``services.pipeline_templates.TEMPLATES`` (stub for now; templates
  land in their own module).
- Postgres-backed checkpointer (Phase 1.5,
  Glad-Labs/poindexter#371). Gated by app_setting
  ``template_runner_use_postgres_checkpointer`` (default **true** as
  of 2026-05-17 — Glad-Labs/poindexter#412). When on, ``run()``
  constructs an ``AsyncPostgresSaver.from_conn_string`` per
  invocation, calls ``setup()``, and passes it to
  ``StateGraph.compile(checkpointer=...)`` so LangGraph state
  survives worker restarts and can be resumed by ``thread_id``.
  Falls back to ``MemorySaver`` on construction or setup failure
  (warning logged) — the pipeline still runs, just without
  cross-restart durability.

What this is NOT in v1 (deferred to Phase 2-5):

- No atom granularity refactor — existing stages stay coarse.
- No streaming events to operator (silent multi-minute waits remain).
- No LLM-architect composition (templates are hand-coded Python).
- No outcome-feedback loop on the router (Phase 2).

Sole pipeline orchestrator as of the 2026-05-16 Lane C Stage 4 cleanup. The
legacy chunked ``StageRunner`` flow that ``content_router_service`` ran when
``template_slug`` was NULL was deleted in the same sweep; a NULL slug now
fails loud at dispatch time (see ``feedback_no_silent_defaults``).

Implements: Glad-Labs/poindexter#356, Glad-Labs/poindexter#371.
"""

from __future__ import annotations

import asyncio
import logging
import operator
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Annotated, Any, TypedDict

import ormsgpack
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver
from langgraph.errors import GraphInterrupt
from langgraph.graph import END, StateGraph
from langgraph.types import Command
from prometheus_client import Histogram

from poindexter.services import gpu_scheduler, live_activity
from poindexter.services.live_activity_content import content_step_pct
from poindexter.services.site_config import SiteConfig
from poindexter.utils.exception_format import describe_exception

# SiteConfig is now injected exclusively via constructor DI (#272
# Phase-2f). The module-level ``site_config`` global + ``set_site_config``
# setter were deleted; ``TemplateRunner`` requires a ``site_config=``
# ctor kwarg and the node-level ``_emit_progress`` calls thread
# ``context.get("site_config")`` (seeded by
# ``content_router_service.process_content_generation_task`` and the
# dev_diary runner). The run-level ``_emit_progress`` calls use
# ``self._site_config``.

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# on_event streaming callback contract (Glad-Labs/poindexter#361 part 2)
#
# ``on_event(event_type, payload)`` is an async callback the operator can
# pass to ``TemplateRunner.run`` to receive a live stream of pipeline
# progress — so multi-minute runs surface per-node instead of staying
# silent. It is threaded down through ``_emit_progress`` (run-level + stage
# nodes) and ``pipeline_architect._wrap_atom`` (atom nodes), so BOTH node
# kinds emit. A callback failure must NEVER break the run — every invocation
# is wrapped in try/except (see ``_emit_progress`` / ``_safe_on_event``).
#
# event_type ∈ {
#   "run_started", "node_started", "node_completed", "node_failed",
#   "node_halted", "run_completed", "run_failed",
# }
# payload carries: {task_id, node?, template_slug?, elapsed_ms?, index?,
#                   total?, reason?}
#
# Note the event_type values above are the CONTRACT names exposed to
# on_event callbacks. The internal ``_emit_progress`` event_type strings
# (``template.node_started`` etc.) are mapped to these via _CONTRACT_EVENT.
# ---------------------------------------------------------------------------

OnEventCallback = Callable[[str, dict[str, Any]], Awaitable[None]]

# Map the internal ``template.*`` event_type strings to the public on_event
# contract names. Internal run-level "halted"/"completed" both collapse to
# the contract's run_completed/run_halted distinction below.
_CONTRACT_EVENT: dict[str, str] = {
    "template.run_started": "run_started",
    "template.node_started": "node_started",
    "template.node_completed": "node_completed",
    "template.node_failed": "node_failed",
    "template.node_halted": "node_halted",
    "template.node_skipped": "node_completed",
    "template.run_completed": "run_completed",
    "template.run_halted": "run_completed",
    "template.run_failed": "run_failed",
}


async def _safe_on_event(
    on_event: OnEventCallback | None,
    event_type: str,
    payload: dict[str, Any],
) -> None:
    """Invoke ``on_event`` with the public-contract event_type, never raising.

    ``event_type`` is the INTERNAL ``template.*`` string; it is mapped to
    the public contract name before the callback sees it. A callback that
    raises (or hangs synchronously) must not break the pipeline — per the
    #361 rule, every failure is swallowed + logged at debug.
    """
    if on_event is None:
        return
    contract = _CONTRACT_EVENT.get(event_type, event_type)
    try:
        await on_event(contract, payload)
    except Exception as exc:  # noqa: BLE001 — callback must never break the run
        # silent-ok: per the #361 contract the on_event callback is a CALLER's
        # observer — its failure is the caller's concern, not the pipeline's,
        # and must never break the run. The callback owner surfaces its own errors.
        logger.debug(
            "[template_runner] on_event callback failed for %s: %s",
            contract, exc,
        )


# Per-node execution latency (audit gap close — 2026-06-02). Every
# make_stage_node terminal branch already computed ``elapsed`` (ms) and
# shipped it ONLY to the operator-notify / Discord progress feed via
# ``_emit_progress`` — so per-stage timing was computed every run and then
# discarded, never queryable. This Histogram persists it on the default
# Prometheus registry that ``/metrics`` scrapes, making "which stage is
# slow" answerable on the Pipeline dashboard via histogram_quantile().
# Labeled by node name + terminal outcome (ok / halted / timeout / error).
# Module-level so it registers once at import. Buckets span sub-second
# guard stages up to the multi-minute LLM writer.
NODE_DURATION_SECONDS = Histogram(
    "poindexter_pipeline_node_duration_seconds",
    "Per-node (stage/atom) execution latency in the LangGraph template runner",
    ["node", "outcome"],
    buckets=(0.25, 0.5, 1, 2, 5, 10, 20, 30, 60, 120, 300),
)


# ---------------------------------------------------------------------------
# State-vs-services partition (Glad-Labs/poindexter#382)
#
# LangGraph's checkpointer (MemorySaver, AsyncPostgresSaver) serializes the
# entire StateGraph state via ``ormsgpack`` so it can survive worker
# restarts. The legacy content_router code seeded live Python service
# handles (DatabaseService, ImageService, settings_service, image_style_
# tracker) onto the state dict — those are not msgpack-serializable, so
# every checkpoint write raised
#
#   TypeError: Type is not msgpack serializable: DatabaseService
#
# in the checkpointer's encoder. The error was non-fatal (LangGraph
# logged + continued) but spammed every dev_diary run.
#
# Fix: partition the runner's input. Pure-data values stay on the
# StateGraph (and thus get checkpointed). Service handles ride alongside
# in ``RunnableConfig.configurable["__services__"]``, which LangGraph
# threads through to node functions WITHOUT serializing. The make_stage_
# node adapter merges the services back into the legacy ``context`` dict
# before invoking the wrapped Stage, so existing stages that read
# ``context.get("database_service")`` keep working unchanged.
# ---------------------------------------------------------------------------


_CONFIG_SERVICES_KEY = "__services__"
"""Key under ``RunnableConfig.configurable`` where service handles live.

Off-limits for normal state keys; we never let a node write through this
slot (services flow only one direction: caller → node, never node →
state)."""


# Well-known keys seeded by ``content_router_service`` /
# ``run_dev_diary_post`` that always carry live service handles. We
# always partition these out, even if the value happens to be None,
# so the partition is deterministic and easy to reason about.
_KNOWN_SERVICE_KEYS: frozenset[str] = frozenset({
    "database_service",
    "image_service",
    "settings_service",
    "image_style_tracker",
    "site_config",
    # ``platform`` is content's capability-scoped kernel handle (Seam 1
    # Wave 3c/3f, Glad-Labs/poindexter#667). It's a live service handle —
    # never checkpointed data — so register it explicitly: the partition
    # then threads it to EVERY node via __services__ regardless of whether
    # the concrete handle (or a None placeholder) happens to round-trip
    # through ormsgpack. Before this, a real handle reached services only by
    # the msgpack heuristic while a ``None`` (or any future serializable
    # handle) routed to the data state — where, being undeclared in
    # PipelineState, LangGraph silently dropped it, so the image stages'
    # LLM prompt build fell back to a generic style-only prompt (#667 3f).
    "platform",
})


def _is_msgpack_serializable(value: Any) -> bool:
    """Return True if ``value`` round-trips through ormsgpack cleanly.

    Used as the fallback heuristic for keys not in
    ``_KNOWN_SERVICE_KEYS`` — same encoder LangGraph's JsonPlusSerializer
    invokes, so the answer here matches what the checkpointer would do.
    """
    try:
        ormsgpack.packb(value)
        return True
    except (TypeError, ValueError):
        return False


def _partition_state_and_services(
    initial_state: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Split ``initial_state`` into (data_state, services).

    Keys whose values are Python objects ormsgpack can't encode (live
    service handles, custom dataclasses without ``__getstate__``, etc.)
    move to the services bucket. Everything else stays on the data
    state. Known service keys (``_KNOWN_SERVICE_KEYS``) are always
    routed to services regardless of their value, so a None handle
    still partitions consistently.

    The data_state is what LangGraph sees + checkpoints. The services
    dict is threaded through ``RunnableConfig.configurable`` so node
    functions can reach the live handles without serialization.
    """
    data: dict[str, Any] = {}
    services: dict[str, Any] = {}
    for key, value in initial_state.items():
        if key in _KNOWN_SERVICE_KEYS:
            services[key] = value
            continue
        if _is_msgpack_serializable(value):
            data[key] = value
        else:
            services[key] = value
    return data, services


def _services_from_config(config: RunnableConfig | None) -> dict[str, Any]:
    """Extract the services dict from a LangGraph ``RunnableConfig``.

    Returns an empty dict when no services were threaded — the caller
    decides whether a missing handle is fatal (per
    ``feedback_no_silent_defaults``, stages that REQUIRE a handle should
    raise loud, not return None).

    NOTE: LangGraph only injects the ``config`` kwarg when its
    annotation matches ``RunnableConfig`` (or ``Optional[RunnableConfig]``,
    or no annotation at all) — see
    ``langgraph._internal._runnable.KWARGS_CONFIG_KEYS``. Using
    ``dict[str, Any] | None`` as the annotation will silently get the
    node called with ``config=None``. This wrapper accepts the right
    type so both the public helpers and node adapters get LangGraph's
    runtime injection.
    """
    if not config:
        return {}
    configurable = config.get("configurable") or {}
    services = configurable.get(_CONFIG_SERVICES_KEY) or {}
    return dict(services) if isinstance(services, dict) else {}


# ---------------------------------------------------------------------------
# Progress streaming — Phase 2 of the dynamic-pipeline-composition spec.
#
# Emit one notification per node start / completion / failure so the
# operator's Discord chat shows live progress instead of silent
# multi-minute waits.
#
# History: this used to also INSERT into ``pipeline_events`` for "future
# EventBus listeners + Grafana panels for replay/audit," but the 2026-05-04
# audit (poindexter#366) found no consumer ever materialized — Grafana
# panels read audit_log instead, no listener subscribed to NOTIFY,
# nothing replayed the rows. Phase 4 of the split-migration drops the
# write here; Langfuse traces are the future replacement when we wire
# full per-run tracing.
#
# Discord routing: gated by ``template_runner_progress_streaming``
# setting; default ON because Discord is meant to be noisy. NEVER
# routes to Telegram — Matt's phone is for critical alerts only
# (worker offline, GPU temp, cost overrun).
# ---------------------------------------------------------------------------


async def _emit_progress(
    pool: Any,
    *,
    event_type: str,
    payload: dict[str, Any],
    notify_operator_message: str | None = None,
    site_config: SiteConfig | None,
    on_event: OnEventCallback | None = None,
) -> None:
    """Fan progress events out to Discord (when enabled) + ``on_event``.

    Two independent sinks:

    1. **Discord** — gated by ``template_runner_progress_streaming`` (default
       ON). Posts ``notify_operator_message`` via
       ``notify_operator(critical=False)``. Unchanged from before — Discord
       is the routine spam channel, NEVER Telegram for routine progress.
    2. **on_event** (Glad-Labs/poindexter#361 part 2) — when a callback is
       set, ALWAYS fires ``on_event(event_type, payload)`` regardless of the
       Discord flag, so an opt-in streaming channel (e.g. Telegram
       edit-streaming) sees every node event. A callback failure is swallowed
       (``_safe_on_event``) — it must never break the run.

    The ``pool`` parameter is kept on the signature so the dozen call sites
    don't churn — it's unused at this layer.

    ``site_config`` is optional: run-level callers pass ``self._site_config``
    (always present); node-level callers pass ``context.get("site_config")``,
    which can be ``None`` before the seam is threaded. When ``None`` the
    Discord progress ping is skipped (the ``on_event`` sink still fires). The
    module global it replaced (#272 Phase-2f) stays deleted either way.
    """
    del pool  # kept for source-compat — unused at this layer
    # on_event ALWAYS fires (independent of the Discord progress flag) so an
    # opt-in streaming channel gets every event. _safe_on_event maps the
    # internal event_type to the public contract name + swallows failures.
    await _safe_on_event(on_event, event_type, payload)

    if not notify_operator_message:
        return
    if site_config is None:
        # Best-effort: without a SiteConfig we can't read the streaming
        # flag, so skip the Discord ping. The on_event sink above already
        # fired, so the streaming channel loses no progress signal.
        return
    _sc = site_config
    try:
        from poindexter.services.integrations.operator_notify import notify_operator
        stream_on = bool(
            _sc.get_bool(
                "template_runner_progress_streaming", True,
            )
        )
        if stream_on:
            # critical=False routes to Discord — the spam channel.
            # Never bump to critical=True for routine progress.
            await notify_operator(notify_operator_message, critical=False)
    except Exception as exc:  # noqa: BLE001
        # silent-ok: this is the routine progress ping to the Discord "spam"
        # channel (critical=False) — losing one progress notification is
        # inconsequential and a finding per run would itself be spam.
        logger.debug("[template_runner] operator notify failed: %s", exc)


# ---------------------------------------------------------------------------
# State shape
# ---------------------------------------------------------------------------


def _merge_rail_reviews(existing: list, incoming: list) -> list:
    """Reducer for the ``qa_rail_reviews`` channel.

    Behaves like ``operator.add`` (list concat so parallel rail atoms can
    each append) EXCEPT it honors a reset sentinel ``{"__reset__": True}``.
    ``qa.rewrite`` emits the sentinel before the rescue cycle's second QA
    pass so stale first-pass reviews (which carry the now-addressed veto)
    don't accumulate and re-reject. When the sentinel is present in
    ``incoming``, the prior reviews are dropped and only the non-sentinel
    elements of ``incoming`` survive. Backward-compatible: nothing else
    emits a dict element with ``__reset__``.
    """
    for item in incoming:
        if isinstance(item, dict) and item.get("__reset__"):
            return [
                x for x in incoming
                if not (isinstance(x, dict) and x.get("__reset__"))
            ]
    return list(existing) + list(incoming)


class PipelineState(TypedDict, total=False):
    """Permissive state for v1 POC.

    Mirrors the loose dict shape that ``content_router_service`` /
    ``StageRunner`` already use as ``context``. Keys are added by stages
    as they run; nothing is required up-front other than ``task_id``.

    A future iteration (Phase 2) tightens this with pydantic-validated
    sub-models per atom, but for the v1 lift we just want the existing
    coarse stages running unchanged.
    """

    # Always present at task entry:
    task_id: str
    topic: str
    # niche_slug (RCA 2026-07-11): the durable routing seam
    # (``pipeline_tasks.niche_slug``), seeded onto the initial context by
    # ``content_router_service`` since 2026-05-28. Previously undeclared →
    # LangGraph dropped it at ainvoke input-mapping on BOTH template paths,
    # so ``finalize_task`` / ``content.evaluate_auto_publish`` passed
    # ``niche_slug=None`` to the auto-publish gate and it returned
    # ``disabled: "niche_slug missing"`` on every run — dev_diary never
    # auto-published despite the operator opt-in. Consumers:
    # ``modules/content/stages/finalize_task.py``,
    # ``modules/content/atoms/content_evaluate_auto_publish.py``,
    # ``modules/content/stages/generate_content.py`` (niche metrics).
    niche_slug: str

    # Graph identity for checkpoint compatibility (poindexter#755). Seeded by
    # TemplateRunner.run on the graph_def path so a checkpoint records which
    # graph signature produced it; declared here or LangGraph would drop it on
    # the graph_def path (undeclared-key lesson). A checkpoint whose stored
    # value differs from the current graph's is discarded before resume.
    __graph_signature__: str

    # Filled by various stages:
    content: str
    title: str
    excerpt: str
    quality_score: float
    qa_final_score: float
    seo_title: str
    seo_description: str
    seo_keywords: list[str]
    # seo_keywords_list (#362): declared so the seo.extract_keywords atom's
    # structured list survives. Previously undeclared → LangGraph dropped it on
    # the graph_def path and finalize_task read []; posts landed with empty
    # keywords. Declaring it as a last-value channel repairs that.
    seo_keywords_list: list[str]
    featured_image_url: str
    featured_image_data: dict
    # The hero image's scalar attributes, written by stage.source_featured_image
    # (its module docstring lists them as outputs) and REWRITTEN by
    # stage.caption_images, which re-captions the alt text from the actual
    # rendered pixels. task_metadata.py persists all five, and
    # static_export_service serves posts.metadata->>'featured_image_alt' to the
    # public site. Undeclared, they were dropped at ainvoke on the graph_def
    # path: 171 of 193 published posts with a hero image carry EMPTY alt text
    # and none carry photographer attribution, with coverage falling to zero
    # from 2026-07 on — the vision re-caption ran every time and its output
    # evaporated. Same defect as vetoed_by below; declaring them is the fix.
    featured_image_alt: str
    featured_image_width: int
    featured_image_height: int
    featured_image_photographer: str
    featured_image_source: str
    # Writer's [HERO-IMAGE:] subject, extracted by content.plan_image_markers;
    # source_featured_image._resolve_featured_subject grounds the hero image on it.
    featured_image_subject: str
    style: str
    tone: str
    target_length: int
    target_audience: str
    primary_keyword: str
    tags: list[str]
    # research_context is the grounding corpus the writer consulted, threaded
    # to the qa.ragas / qa.deepeval faithfulness rails so they can score
    # against the same sources. Produced by stage.generate_content
    # (_collect_research_context returns a str) and read as a string by the
    # rails (research_sources.strip()). Was previously annotated ``dict``,
    # which was wrong — a last-value str channel is what actually flows
    # (Glad-Labs/poindexter#553).
    research_context: str
    research_results: list
    quality_result: object  # modules.content.quality_service.QualityResult
    quality_passing: bool
    quality_details_initial: dict
    # qa_reviews uses operator.add as its reducer so parallel critic
    # atoms (architect-composed fan-out: narrate -> [critic_1, critic_2]
    # -> aggregate) can both append a Review on the same step. Without
    # the reducer, LangGraph's default last-value channel rejects
    # concurrent writes with InvalidUpdateError. Each critic returns
    # its review wrapped in a one-element list; the reducer concats
    # them. The aggregator atom reads the merged list as a normal
    # state value.
    qa_reviews: Annotated[list, operator.add]
    # qa_rail_reviews (#355 Plan 3): the per-rail ReviewerResult dicts
    # emitted by the qa.* rail atoms (qa.deepeval / qa.ragas / qa.critic).
    # Uses _merge_rail_reviews (not bare operator.add)
    # so the QA rescue cycle's qa.rewrite atom can emit a {"__reset__": True}
    # sentinel to clear stale first-pass reviews before the second QA pass.
    # Parallel rail atoms still append concurrently (the reducer concats when
    # no sentinel is present). qa.aggregate reads the merged list.
    qa_rail_reviews: Annotated[list, _merge_rail_reviews]
    # qa_known_wrong_fact_only (#661): qa.programmatic sets this last-value flag
    # when EVERY critical it found is a known_wrong_fact (the stale-regex
    # false-positive on a real post-cutoff product). qa.aggregate reads it +
    # the qa.web_factcheck verdict to apply the known_wrong_fact rescue —
    # suppressing the validator veto when the web confirmed the claims. Declared
    # so it survives the graph_def adapter's last-value channel merge.
    qa_known_wrong_fact_only: bool
    qa_rewrite_attempts: int
    # qa_best_content / qa_best_score (keep-best regression guard): the
    # best-scoring draft body + its aggregate score seen so far across the QA
    # rescue cycle. qa.aggregate updates these last-value channels on each
    # rescuable-reject DEFER pass; on a terminal REJECT it restores the best
    # body when the final rescue revision regressed below an earlier draft (a
    # revision can amplify placeholders and drop the score 52 -> 35). Last-value
    # channels so they survive qa.rewrite (which doesn't write them) and the
    # graph_def adapter's state merge — undeclared keys are dropped on the
    # graph_def path (same lesson as seo_keywords_list / research_context).
    qa_best_content: str
    qa_best_score: float
    # qa_all_rail_score / qa_rail_breakdown (#2125): informational-only QA
    # visibility. qa.aggregate emits an all-rail weighted score (advisory rails
    # included, unlike the gated qa_final_score) and a per-rail breakdown
    # (score / pass / advisory / feedback) so the operator can see what EVERY
    # rail scored and said — diagnosing false positives instead of flying
    # blind. NEITHER gates; only programmatic_validator + llm_critic reject.
    # Declared as last-value channels so they survive the graph_def adapter's
    # state merge (undeclared keys are dropped on the graph_def path).
    qa_all_rail_score: float
    qa_rail_breakdown: list
    # preview_token / preview_url (#563): the rendered-preview QA rail
    # (qa.vision) screenshots the post's /preview/{token} page, so it needs a
    # preview_url DURING the qa.* block — which runs BEFORE finalize_task. The
    # token is minted early by stage.verify_task and surfaced as both channels
    # here so they survive the graph_def adapter (make_stage_node merges only
    # context_updates — same last-value-channel lesson as seo_keywords_list /
    # research_context). finalize_task reuses an existing preview_token rather
    # than minting a second one, keeping the dashboard link + the QA screenshot
    # pointed at the same URL.
    preview_token: str
    preview_url: str
    # Media artifacts (#674): the media stages produce these for the
    # downstream media_pipeline. Declared as last-value channels so they
    # survive LangGraph's graph_def state merge — undeclared keys are
    # silently dropped on the graph_def path (same lesson as
    # seo_keywords_list / research_context above).
    podcast_script: str
    video_scenes: list
    short_summary_script: str
    video_shot_list: dict
    # short_shot_list (#517 Plan 3): the purpose-built 9:16 short-form director
    # output, sibling to the 16:9 video_shot_list. Same last-value-channel
    # discipline — undeclared keys are dropped on the graph_def path.
    short_shot_list: dict
    video_ambient_audio_path: str
    # podcast audio assets (#690): TTS narration + intro sting. Same
    # last-value-channel discipline as video_ambient_audio_path — undeclared
    # keys are dropped on the graph_def path.
    podcast_audio_path: str
    podcast_intro_audio_path: str
    # rendered video paths (#675 Plan 4): the media_pipeline render atoms
    # (media.render_long_video / media.render_short_video) produce these.
    # Same last-value-channel discipline — undeclared keys are dropped on
    # the graph_def path, so a render atom's output would vanish without them.
    long_video_path: str
    short_video_path: str
    # custom YouTube thumbnail (2026-09-25): media.render_thumbnail composes it
    # after the renders, media.persist makes it durable. Same last-value-channel
    # discipline — undeclared keys are dropped on the graph_def path.
    long_thumbnail_path: str
    long_thumbnail_meta: dict
    # The Short's YouTube package (2026-10-13): media.package_short writes its
    # title + description lead and composes its vertical thumbnail;
    # media.persist stores them with the Short. Same last-value-channel
    # discipline — undeclared keys are dropped on the graph_def path.
    short_package: dict
    short_thumbnail_path: str
    short_thumbnail_meta: dict
    # ASR caption track + transcript (#676 Plan 5): media.transcribe_narration
    # runs one whisper pass over podcast_audio_path BEFORE the renders and
    # produces these. caption_srt_path is read opportunistically by the render
    # atoms (_media_render) to burn captions in; asr_transcript feeds the
    # fidelity QA check. Same last-value-channel discipline — undeclared keys
    # are dropped on the graph_def path, so the captions would vanish without them.
    caption_srt_path: str
    asr_transcript: str
    # Per-media narration (poindexter#689): each video lane renders its OWN
    # narration audio from its own script + CTA, replacing the shared
    # podcast_audio_path the renders used to read. media.render_narration
    # produces the audio paths; media.transcribe_narration produces the per-lane
    # SRTs. Same #674 last-value-channel discipline — undeclared keys are dropped
    # on the graph_def path.
    video_long_script: str
    long_narration_audio_path: str
    short_narration_audio_path: str
    long_caption_srt_path: str
    short_caption_srt_path: str
    # Stage-2 media QA result (#1193 Plan 6): media.qa runs AFTER the renders
    # and produces a per-asset QA signals dict (A/V duration sync, caption
    # presence, gated frame human-detection). Same last-value-channel
    # discipline — undeclared keys are dropped on the graph_def path, so the
    # QA result would vanish without this declaration (#674 trap).
    media_qa_result: dict
    # Creative studio (poindexter#1134): the screenplay story.write_screenplay
    # writes and the dialogue + director steps read. Declared for the same
    # reason as every channel here — an undeclared key is dropped between
    # nodes on the graph_def path.
    screenplay: dict
    # story.cast_characters' decisions, read by story.write_screenplay
    # (cast, narrator) and media.direct_screenplay (style). Without these
    # declarations the cast would vanish before the writer ran.
    screenplay_cast: list
    screenplay_visual_style: str
    screenplay_narrator: str
    cast_sheet: dict
    # Reused characters redrawn in this piece's style (slug -> portrait URL),
    # read by media.direct_screenplay into the shot list.
    cast_portraits: dict
    # story.load_draft's node config: the chat draft (and its cast draft) a
    # render starts from (creative_drafts phase 3).
    creative_draft: str
    cast_draft: str
    # Chat drafting phase 4: a render revision's source clip cache, and the
    # media.load_render_revision node config naming it.
    video_clip_cache_key: str
    render_source: str
    shot_list_file: str
    # Chat drafting phase 8: media.director_notes' outcome (status, note
    # count); the review itself is stored on the video's asset row.
    director_notes: dict
    # media.render_dialogue's measured beat timeline (start_s/end_s per line
    # and action beat), read by media.direct_screenplay.
    dialogue_timeline: list
    # Stage-2 audio QA result (#1193 Phase 2): qa.audio runs after
    # transcribe_narration (before the renders) and checks the raw narration
    # audio for long silences, volume levels (clipping / too quiet), and
    # duration vs script-word-count estimate. All deterministic (no AI model).
    # Same last-value-channel discipline (#674 trap).
    audio_qa_result: dict
    # Pipeline progress fields (#1282): content.persist_task stamps these on
    # every run so the dashboard can show awaiting_approval + 100% completion.
    # Declared as last-value channels — undeclared keys are dropped on the
    # graph_def path (same last-value-channel lesson as seo_keywords_list).
    stage: str
    percentage: int
    stages: dict
    generate_metrics: dict
    cost_log: dict
    model_used: str
    models_used_by_phase: dict
    model_selection_log: dict

    # Halt + approval-gate channels (#363). ``_halt`` / ``_halt_reason``
    # short-circuit the graph via the conditional-edge routers
    # (halt_or_continue / pipeline_architect._halt_router_*). The
    # approval_gate atom surfaces awaiting_gate / gate_artifact for operator
    # dashboards. These are declared as last-value channels so they survive
    # the graph_def adapter's state merge (same lesson as seo_keywords_list —
    # undeclared keys get dropped by LangGraph on the graph_def path).
    _halt: bool
    _halt_reason: str
    # _goto (QA rescue cycle): qa.aggregate sets this to "qa_rewrite" on a
    # rescuable reject so build_graph_from_spec's branch router routes to the
    # qa.rewrite node instead of halting/continuing. Cleared to "" on approve
    # and on hard reject. Declared as a last-value channel so it survives the
    # graph_def adapter (undeclared keys are dropped on the graph_def path).
    _goto: str
    # qa_flagged (self-heal-before-paging): qa.aggregate sets this True when a
    # non-approvable draft is flag-and-continued (the qa_flag_instead_of_reject
    # switch) instead of discarded. Read by content.evaluate_auto_publish (never
    # auto-publish a flagged post) and carried into task_metadata for the
    # operator surface. Last-value channel so it survives the graph_def merge.
    qa_flagged: bool
    gate_name: str
    awaiting_gate: str
    gate_artifact: dict
    gate_artifact_keys: list
    # Lock-2 graduation opt-in: app_settings key naming the gate's clean-run
    # threshold. Config-seeded per node like gate_name; declared so a value
    # arriving via initial state survives the graph_def merge (same
    # undeclared-channel trap as niche_slug, 2026-07-11).
    graduation_setting: str

    # Plumbing the runner needs but doesn't constrain:
    database_service: object
    settings_service: object
    image_service: object
    image_style: str
    image_style_tracker: object
    experiment_assignment: object
    quality_preference: str
    title_originality: dict
    generate_featured_image: bool
    inline_images_replaced: list
    featured_image_plan: dict
    category: str
    content_task_id: int
    content_length: int
    models_by_phase: dict
    # Added by #362 atom granularity refactor
    image_plans: list                # content.plan_image_markers output: [{num, desc}, ...]
    image_results: list              # content.generate_images output: [{num, url, alt_text, source}, ...]
    qa_feedback_formatted: str       # content.compile_meta: formatted QA rail feedback
    # content.detect_contradictions -> content.revise_contradictions. MUST be a
    # declared channel: LangGraph drops undeclared keys at ainvoke, which would
    # silently starve the revise node on every run (the same failure that left
    # the auto-publish gate reading `niche_slug missing` for six weeks).
    contradiction_review: str

    # dev_diary / narrate_bundle seam (#753): atoms.narrate_bundle requires
    # context_bundle — the structured dev-diary JSON assembled by
    # run_dev_diary_post.py and stored in pipeline_tasks.stage_data. Without
    # this declaration LangGraph would silently drop it on the graph_def path
    # (same last-value-channel trap as the other #753 entries below).
    context_bundle: dict               # atoms.narrate_bundle: dev-diary context assembled by the job

    # Finalize-block outputs (#753): content.persist_task writes these; without
    # declarations LangGraph silently drops them on the graph_def path — the
    # same last-value-channel trap that hit seo_keywords_list, research_context,
    # and preview_token in earlier incidents.
    status: str                      # content.persist_task: 'awaiting_approval' | 'approved' | ...
    approval_status: str             # content.persist_task: mirrors pipeline_tasks.status
    post_id: int                     # content.persist_task: inserted posts.id
    post_slug: str                   # content.persist_task: URL slug of the published post
    task_metadata: dict              # content.persist_task: snapshot of pipeline_tasks metadata

    # QA aggregate output (#753): qa.aggregate writes qa_final_verdict, the
    # string pass/fail summary read by downstream consumers.
    qa_final_verdict: str            # qa.aggregate: 'pass' | 'fail' | advisory summary
    # vetoed_by: the rails that actually rejected — non-advisory reviews with
    # approved=False, plus "missing_required:<rail>" entries from the
    # vacuous-pass guard. modules/content/task_metadata.py persists it as
    # task_metadata.qa_vetoed_by, which the CLI + approval card read to show
    # WHY a draft was flagged. Declared here because undeclared keys are
    # DROPPED by LangGraph on the graph_def path (the prod path) — same lesson
    # as seo_keywords_list / research_context / qa_rail_breakdown. Without the
    # declaration the 2026-08-20 "flag with no reason" fix was dead on arrival:
    # qa.aggregate computed vetoed_by correctly, the channel evaporated at
    # ainvoke, and every rejected task persisted qa_vetoed_by=[] — a hard veto
    # that named no rail.
    vetoed_by: list                  # qa.aggregate: reviewers that hard-vetoed this draft

    # Auto-publish gate output (#753): content.evaluate_auto_publish writes this;
    # consumed downstream to decide whether to auto-publish or halt for approval.
    auto_publish_gate: bool          # content.evaluate_auto_publish: True = auto-publish eligible

    # Media-pipeline outputs (#753): media.persist writes this confirmation flag.
    media_assets_recorded: bool      # media.persist: True = media rows written to DB

    # SEO Harvest Loop Phase 2 (#763): the seo_refresh graph hydrates these
    # from the source posts row + its seo_opportunities row at entry. Declared
    # so build_graph_from_spec's #753 schema gate accepts the new atoms'
    # requires/produces (undeclared keys raise ValueError at seed time).
    target_query: str            # the GSC query the refresh optimizes toward ('' = page-level only)
    seo_opportunity_id: str      # seo_opportunities.id (uuid) — stamped on republish for outcome tracking
    seo_refresh_scope: str       # 'meta_only' | 'meta_and_intro' | 'full' (default meta_only)

    # image_rebuild graph: the entry atom hydrates these from the target
    # awaiting_approval draft (target_task_id + allow_stock arrive via the
    # rebuild task's metadata, flattened onto initial state by
    # content_router_service — the same seam seo_refresh's post_id uses).
    # Declared for the #753 schema gate, same as the seo_refresh block above.
    target_task_id: str          # pipeline_tasks.task_id of the draft being rebuilt
    target_version: int          # pipeline_versions.version the rebuild writes back to
    allow_stock: bool            # operator opt-in to Pexels stock fallback slots
    featured_source: str         # content.rebuild_featured_image: image_gen | pexels | none

    # atoms.set_task_status config (generic status-mutation node; image_rebuild's
    # `finalize` node seeds target_status='completed'). Declared for the #753
    # schema gate — atoms.set_task_status.requires includes target_status, so an
    # undeclared key would raise ValueError at seed time.
    target_status: str           # atoms.set_task_status: status to transition the running task to

    # News Shorts (services/news_shorts.py, 2026-10-18). ``news_short`` is the
    # story the task was queued with (hydrated from its metadata), enriched by
    # news_short.research with the page text and related post and stamped by
    # news_short.finalize. ``short_only`` is the generate_video_shot_list node
    # config that skips the long director (a news Short has no long lane).
    news_short: dict             # news_short.*: the story, its page text, related post, released ids
    short_only: bool             # stage.generate_video_shot_list node config: plan the 9:16 lane only


# ---------------------------------------------------------------------------
# Run record types — mirror StageRunRecord/StageRunSummary so callers that
# already integrate with StageRunner can swap in TemplateRunner with minimal
# refactor.
# ---------------------------------------------------------------------------


@dataclass
class TemplateRunRecord:
    """One node's execution result, mirroring StageRunRecord shape."""

    name: str
    ok: bool
    detail: str = ""
    halted: bool = False
    skipped: bool = False
    elapsed_ms: int = 0
    metrics: dict[str, Any] = field(default_factory=dict)
    # Graph node id (architect/graph_def composition). None for legacy
    # stage nodes that don't carry a distinct id (atom-cutover #355).
    node_id: str | None = None
    # Bounded, readable snapshot of the node's changed output values, for the
    # console task-trace (atom_runs.output_preview). None on records written by
    # paths that don't capture it (e.g. dev_diary narrate_bundle).
    output_preview: str | None = None


@dataclass
class TemplateRunSummary:
    """Aggregate return from :meth:`TemplateRunner.run`."""

    ok: bool
    template_slug: str
    halted_at: str | None = None
    records: list[TemplateRunRecord] = field(default_factory=list)
    final_state: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "template_slug": self.template_slug,
            "halted_at": self.halted_at,
            "records": [
                {
                    "name": r.name,
                    "ok": r.ok,
                    "detail": r.detail,
                    "halted": r.halted,
                    "skipped": r.skipped,
                    "elapsed_ms": r.elapsed_ms,
                    "metrics": r.metrics,
                    "node_id": r.node_id,
                }
                for r in self.records
            ],
        }


# ---------------------------------------------------------------------------
# Stage → LangGraph node identity adapter
# ---------------------------------------------------------------------------


def _resolve_node_timeout(
    stage: Any,
    cfg: Any,
    site_config: SiteConfig | None,
    name: str,
) -> int:
    """Node timeout, floored by what the stage says its own work needs.

    A stage whose internal budget is settings-driven (retry counts, per-request
    timeouts) cannot express that as a static class attribute, so the wrapper
    would happily kill work it had itself asked for — and, for a stage with
    ``halts_on_failure = False``, discard the result silently. Such a stage may
    expose ``resolve_timeout_seconds(site_config) -> int``; when it returns more
    than the configured value we take the larger, so the wrapper can never
    truncate the stage's own retry budget.

    The floor is one-directional on purpose: raising the plugin-config
    ``timeout_seconds`` above the stage's number is honoured, lowering it below
    is not. Stages without the hook keep the plain configured value.

    RCA 2026-07-31 — ``source_featured_image`` carried a hardcoded 300s while
    its configured render budget was 483s; a hero image that had already
    rendered and uploaded was dropped two seconds before the stage returned it.
    """
    configured = int(
        cfg.get("timeout_seconds", getattr(stage, "timeout_seconds", 120))
    )
    resolver = getattr(stage, "resolve_timeout_seconds", None)
    if resolver is None:
        return configured
    try:
        required = int(resolver(site_config))
    except Exception as exc:  # noqa: BLE001 — never let the hook break the run
        logger.warning(
            "template_runner: stage %r resolve_timeout_seconds failed (%s) — "
            "using configured %ds", name, exc, configured,
        )
        return configured
    if required <= configured:
        return configured
    logger.info(
        "template_runner: stage %r node timeout raised %ds -> %ds so it can "
        "contain the stage's own retry budget", name, configured, required,
    )
    return required


def _emit_swallowed_stage_finding(
    *, name: str, task_id: Any, reason: str, elapsed_ms: int,
) -> None:
    """Surface a non-halting stage failure that the graph swallowed.

    ``halts_on_failure = False`` means "don't kill the run over this" — it does
    NOT mean "don't tell anyone". Before this, such a failure produced an empty
    state update plus one routine progress ping into the Discord spam channel,
    where it sat among hundreds of per-node lines; the durable record
    (``atom_runs``) showed the node as clean. A whole hero image was lost that
    way without a single triage-visible signal.

    Deduped per stage name so an outage window collapses to one delivery while
    every occurrence still lands in ``audit_log`` for the Findings dashboard.
    """
    from poindexter.utils.findings import emit_finding

    emit_finding(
        source="services.template_runner",
        kind="stage_failure_swallowed",
        title=f"Stage {name!r} failed and the run continued without its output",
        body=(
            f"`{name}` did not complete ({reason}) after {elapsed_ms}ms. The "
            "stage is configured `halts_on_failure=False`, so the graph "
            "continued and every state update the stage would have produced "
            "was discarded — the post ships without whatever it contributes.\n\n"
            "If this is a timeout, check whether the stage's internal budget "
            "(retry count x per-request timeout) actually fits inside its node "
            "timeout; a stage that exposes `resolve_timeout_seconds` floors "
            "that automatically."
        ),
        severity="warn",
        dedup_key=f"stage-swallowed:{name}",
        extra={
            "stage": name,
            "task_id": str(task_id or ""),
            "reason": reason,
            "elapsed_ms": elapsed_ms,
        },
    )


def make_stage_node(
    stage: Any,
    pool: Any,
    *,
    record_sink: list[TemplateRunRecord] | None = None,
    on_event: OnEventCallback | None = None,
) -> Callable[..., Awaitable[dict[str, Any]]]:
    """Wrap an existing Stage instance as a LangGraph node.

    The returned coroutine reads the stage's plugin config from
    ``app_settings`` (same as StageRunner does), enforces the stage's
    timeout, calls ``stage.execute(context, cfg.config)``, and merges
    the resulting ``StageResult.context_updates`` back into the state.

    The node accepts the standard LangGraph ``(state, config)``
    signature. Service handles (``database_service``, ``image_service``,
    etc.) are pulled from ``config["configurable"]["__services__"]`` —
    NOT from the state — and merged into the legacy ``context`` dict
    before invoking the stage. This keeps service handles off the
    checkpointed state (see Glad-Labs/poindexter#382) without forcing
    every wrapped stage to change how it reads them.

    On failure with halts_on_failure=True (the stage default), the node
    raises so LangGraph stops the run. ``record_sink`` (if provided)
    receives a per-node :class:`TemplateRunRecord` for downstream
    summary aggregation — analogous to StageRunSummary.records.

    The wrapped stage code is NOT modified — Phase 1 keeps coarse stages
    coarse.

    Implements: Glad-Labs/poindexter#357, Glad-Labs/poindexter#382.
    """

    from poindexter.plugins.config import PluginConfig
    from poindexter.plugins.stage import StageResult  # type only, but useful for clarity

    name = getattr(stage, "name", stage.__class__.__name__)

    # NOTE: ``config`` MUST be annotated as ``RunnableConfig`` (or
    # ``Optional[RunnableConfig]``, or no annotation) — LangGraph's
    # injection checks the runtime annotation against a fixed allow-
    # list (``langgraph._internal._runnable.KWARGS_CONFIG_KEYS``). With
    # ``from __future__ import annotations`` active, the annotation is
    # a string at runtime, so ``RunnableConfig | None`` becomes the
    # string "RunnableConfig | None" — which is NOT in the allow-list.
    # The result: LangGraph silently calls the node with config=None
    # and our service injection breaks. Use ``RunnableConfig`` here
    # (default ``None`` keeps the call ergonomics).
    async def node(
        state: PipelineState,
        config: RunnableConfig = None,  # type: ignore[assignment]
    ) -> dict[str, Any]:
        # Treat the LangGraph state dict as the legacy ``context`` dict
        # plus the live service handles threaded via RunnableConfig.
        # In v1 they're the same shape (services merged in on top);
        # Phase 3 will tighten with atom I/O contracts.
        context: dict[str, Any] = dict(state)
        services = _services_from_config(config)
        # State takes precedence on collision — a stage that explicitly
        # wrote ``database_service`` into context_updates wins over the
        # caller-provided handle. In practice no stage does this, but
        # the precedence rule keeps behavior identical to the pre-#382
        # "everything in one dict" model.
        for svc_key, svc_value in services.items():
            context.setdefault(svc_key, svc_value)
        task_id = context.get("task_id")
        # SiteConfig is threaded through the pipeline context (one of the
        # _KNOWN_SERVICE_KEYS partitioned onto RunnableConfig by the runner
        # and merged back here). Best-effort for progress emission: a node
        # can run before the seam is threaded (e.g. the make_stage_node unit
        # tests), so this may be None — _emit_progress skips the Discord ping
        # when it is, while the on_event sink still fires. (#272 Phase-2f
        # deleted the module global; callers thread the instance instead.)
        node_site_config: SiteConfig | None = context.get("site_config")

        # Lazy import (pipeline_architect ⇄ template_runner import cycle — pa
        # imports this module inside _wrap_atom; both are fully loaded by
        # node-execution time). _emit_record routes every stage record through
        # the incremental-persist notify when the sink is a _RecordingSink, so
        # stage.* nodes join the live + partial-on-kill trace alongside atoms.
        from poindexter.services.pipeline_architect import (
            _emit_record,
            _preview,
            _preview_max_bytes,
        )

        cfg = await PluginConfig.load(pool, "stage", name)
        if not cfg.enabled:
            logger.info("template_runner: stage %r disabled — skipping", name)
            if record_sink is not None:
                await _emit_record(
                    record_sink,
                    TemplateRunRecord(
                        name=name, ok=True, detail="disabled", skipped=True,
                    ),
                )
            await _emit_progress(
                pool,
                event_type="template.node_skipped",
                payload={"task_id": str(task_id or ""), "node": name},
                site_config=node_site_config,
                on_event=on_event,
            )
            return {}

        # Best-effort: stamp pipeline_tasks.stage so observability
        # surfaces show in-flight progress (mirrors StageRunner._mark_stage,
        # see Glad-Labs/poindexter#350).
        await _mark_stage_column(pool, context.get("task_id"), name)
        await _emit_progress(
            pool,
            event_type="template.node_started",
            payload={"task_id": str(task_id or ""), "node": name},
            notify_operator_message=f"⚙️ {name}… (task {str(task_id or '')[:8]})",
            site_config=node_site_config,
            on_event=on_event,
        )

        timeout = _resolve_node_timeout(stage, cfg, node_site_config, name)
        halts = bool(
            cfg.get("halts_on_failure", getattr(stage, "halts_on_failure", True))
        )

        t0 = time.time()
        try:
            result: StageResult = await asyncio.wait_for(
                stage.execute(context, cfg.config),
                timeout=timeout,
            )
        except asyncio.TimeoutError as te:
            elapsed = int((time.time() - t0) * 1000)
            NODE_DURATION_SECONDS.labels(node=name, outcome="timeout").observe(elapsed / 1000.0)
            logger.exception("template_runner: stage %r timed out after %ds", name, timeout)
            if record_sink is not None:
                await _emit_record(
                    record_sink,
                    TemplateRunRecord(
                        name=name, ok=False,
                        detail=f"timed out after {timeout}s",
                        halted=halts, elapsed_ms=elapsed,
                    ),
                )
            await _emit_progress(
                pool,
                event_type="template.node_failed",
                payload={
                    "task_id": str(task_id or ""), "node": name,
                    "reason": f"timeout {timeout}s", "elapsed_ms": elapsed,
                },
                notify_operator_message=(
                    f"❌ {name} timed out after {timeout}s "
                    f"(task {str(task_id or '')[:8]})"
                ),
                site_config=node_site_config,
                on_event=on_event,
            )
            if halts:
                raise RuntimeError(f"stage {name!r} timed out after {timeout}s") from te
            _emit_swallowed_stage_finding(
                name=name, task_id=task_id,
                reason=f"timed out after {timeout}s", elapsed_ms=elapsed,
            )
            return {}
        except GraphInterrupt:
            # Control-flow signal — a stage (or an atom surfaced as a
            # ``stage.*`` virtual atom that calls interrupt()) suspended the
            # graph for operator approval. LangGraph checkpoints here and
            # bubbles this to ainvoke; swallowing it into an error record
            # would defeat true interrupt()-based resume
            # (Glad-Labs/poindexter#363). Re-raise untouched.
            raise
        except Exception as exc:
            elapsed = int((time.time() - t0) * 1000)
            NODE_DURATION_SECONDS.labels(node=name, outcome="error").observe(elapsed / 1000.0)
            logger.exception("template_runner: stage %r raised: %s", name, exc)
            if record_sink is not None:
                await _emit_record(
                    record_sink,
                    TemplateRunRecord(
                        name=name, ok=False,
                        detail=f"raised {type(exc).__name__}: {exc}",
                        halted=halts, elapsed_ms=elapsed,
                    ),
                )
            await _emit_progress(
                pool,
                event_type="template.node_failed",
                payload={
                    "task_id": str(task_id or ""), "node": name,
                    "reason": f"{type(exc).__name__}: {exc}",
                    "elapsed_ms": elapsed,
                },
                notify_operator_message=(
                    f"❌ {name} raised {type(exc).__name__} "
                    f"(task {str(task_id or '')[:8]})"
                ),
                site_config=node_site_config,
                on_event=on_event,
            )
            if halts:
                raise
            _emit_swallowed_stage_finding(
                name=name, task_id=task_id,
                reason=f"raised {type(exc).__name__}: {exc}", elapsed_ms=elapsed,
            )
            return {}

        elapsed = int((time.time() - t0) * 1000)
        updates = dict(result.context_updates or {})

        # Halt-on-success: a stage may set continue_workflow=False (e.g.
        # qa.aggregate rejecting a post). LangGraph doesn't have a
        # "halt the graph" primitive at the node level; we surface this
        # via the record + a state flag the template can read on its
        # conditional edges.
        halted = (not result.ok and halts) or (not result.continue_workflow)
        if halted:
            updates["_halt"] = True
            updates["_halt_reason"] = result.detail or "stage requested halt"

        NODE_DURATION_SECONDS.labels(
            node=name, outcome="halted" if halted else "ok"
        ).observe(elapsed / 1000.0)

        if record_sink is not None:
            await _emit_record(
                record_sink,
                TemplateRunRecord(
                    name=name, ok=result.ok, detail=result.detail,
                    halted=halted, elapsed_ms=elapsed,
                    metrics=dict(result.metrics or {}),
                    output_preview=_preview(
                        updates,
                        sorted(str(k) for k in updates.keys()),
                        _preview_max_bytes(node_site_config),
                    ),
                ),
            )

        if halted:
            await _emit_progress(
                pool,
                event_type="template.node_halted",
                payload={
                    "task_id": str(task_id or ""), "node": name,
                    "reason": result.detail or "stage requested halt",
                    "elapsed_ms": elapsed,
                },
                notify_operator_message=(
                    f"⛔ {name} halted: {(result.detail or 'requested halt')[:80]} "
                    f"(task {str(task_id or '')[:8]})"
                ),
                site_config=node_site_config,
                on_event=on_event,
            )
        else:
            await _emit_progress(
                pool,
                event_type="template.node_completed",
                payload={
                    "task_id": str(task_id or ""), "node": name,
                    "ok": bool(result.ok), "elapsed_ms": elapsed,
                },
                notify_operator_message=(
                    f"✓ {name} ({elapsed}ms) "
                    f"(task {str(task_id or '')[:8]})"
                ),
                site_config=node_site_config,
                on_event=on_event,
            )

        return updates

    node.__name__ = f"stage_node_{name}"
    return node


async def _mark_stage_column(pool: Any, task_id: Any, stage_name: str) -> None:
    """Stamp ``pipeline_tasks.stage`` for observability. Best-effort."""
    if pool is None or not task_id:
        return
    try:
        async with pool.acquire() as conn:
            await conn.execute(
                "UPDATE pipeline_tasks SET stage = $1, updated_at = NOW(), "
                "last_progress_at = NOW() WHERE task_id::text = $2",
                stage_name, str(task_id),
            )
    except Exception as exc:  # noqa: BLE001
        # silent-ok: per-node observability stamp that folds the last_progress_at
        # heartbeat — consistent with the already-silent-ok'd _mark_progress
        # below (brain probe falls back to the duration threshold; a finding
        # would spam once per node on any DB hiccup).
        logger.debug("template_runner: stage column UPDATE failed: %s", exc)


async def _mark_progress(pool: Any, task_id: Any) -> None:
    """Stamp ``pipeline_tasks.last_progress_at = now()`` for the in-flight task.

    The per-node progress heartbeat the brain's prefect_stuck_flow_probe reads
    to tell a progressing run from a wedged one. Called on every node start
    (stage nodes fold this into ``_mark_stage_column``; atom nodes call this
    directly). Best-effort: a no-op when ``pool``/``task_id`` is missing, and
    any DB error is swallowed so a heartbeat write can never break the run.
    """
    if pool is None or not task_id:
        return
    try:
        async with pool.acquire() as conn:
            await conn.execute(
                "UPDATE pipeline_tasks SET last_progress_at = NOW() "
                "WHERE task_id::text = $1",
                str(task_id),
            )
    except Exception as exc:  # noqa: BLE001
        # silent-ok: heartbeat write is best-effort — the brain's probe falls
        # back to the legacy duration threshold when last_progress_at is missing,
        # and warning-level here would spam once per node on any DB hiccup.
        logger.debug("template_runner: progress heartbeat UPDATE failed: %s", exc)


async def _record_capability_outcomes(
    pool: Any,
    *,
    ok: bool,
    template_slug: str,
    halted_at: Any,
    records: Any,
    final_state: Any,
    initial_state: dict,
) -> None:
    """Write one capability_outcomes row per node so the router can score
    (atom, tier, model) combinations in production. Best-effort — never fails
    the run — but a persistent silent failure means the router stops learning
    with no signal, so surface it as a non-paging finding (once per run, deduped)
    rather than a debug log the prod level never ships.
    """
    try:
        from poindexter.services.capability_outcomes import record_run as _record_run
        interim = TemplateRunSummary(
            ok=ok,
            template_slug=template_slug,
            halted_at=halted_at,
            records=records,
            final_state=dict(final_state) if isinstance(final_state, dict) else {},
        )
        written = await _record_run(pool, interim, initial_state)
        logger.debug(
            "[template_runner] capability_outcomes wrote %d row(s)", written,
        )
    except Exception as exc:  # noqa: BLE001
        from poindexter.utils.findings import emit_finding
        emit_finding(
            source="services.template_runner",
            kind="capability_outcomes_write_failed",
            title="Router-feedback (capability_outcomes) write failed",
            body=(
                f"record_run raised {describe_exception(exc)}. This run's "
                "(atom, tier, model) outcomes were not recorded, so the model "
                "router loses this datapoint; a persistent failure silently "
                "stops the router learning."
            ),
            severity="info",
            dedup_key="capability_outcomes_write_failed",
            extra={"template_slug": template_slug, "error_type": type(exc).__name__},
        )


async def _capture_atom_runs(
    pool: Any,
    *,
    run_id: Any,
    task_id: str | None,
    template_slug: str,
    records: Any,
    site_config: Any,
) -> None:
    """Write one atom_runs row per node record so the (composition → outcome)
    substrate populates. Complementary to capability_outcomes; gated internally
    by ``atom_runs_capture_enabled``. Best-effort — never fails the run — but a
    silent failure leaves the composition-capture blind, so surface it.
    """
    try:
        from poindexter.services.atom_runs import persist_atom_runs
        n_atom_runs = await persist_atom_runs(
            pool,
            run_id=run_id,
            task_id=task_id,
            template_slug=template_slug,
            records=records,
            site_config=site_config,
        )
        logger.debug(
            "[template_runner] atom_runs wrote %d row(s)", n_atom_runs,
        )
    except Exception as exc:  # noqa: BLE001
        from poindexter.utils.findings import emit_finding
        emit_finding(
            source="services.template_runner",
            kind="atom_runs_capture_failed",
            title="atom_runs composition capture failed",
            body=(
                f"persist_atom_runs raised {describe_exception(exc)}. The "
                "per-invocation composition→outcome rows for this run were not "
                "written, so the atom-runs substrate is missing this run."
            ),
            severity="info",
            dedup_key="atom_runs_capture_failed",
            extra={"template_slug": template_slug, "error_type": type(exc).__name__},
        )


# ---------------------------------------------------------------------------
# Halt-aware conditional edge helper
# ---------------------------------------------------------------------------


def halt_or_continue(next_node: str) -> Callable[[PipelineState], str]:
    """Return a LangGraph conditional-edge router that respects ``_halt``.

    Use this between every pair of nodes in v1 templates so a stage that
    returns ``continue_workflow=False`` (or fails with halts_on_failure)
    short-circuits the rest of the graph the same way StageRunner does.
    """

    def _route(state: PipelineState) -> str:
        if state.get("_halt"):
            return END
        return next_node

    _route.__name__ = f"route_to_{next_node}_or_end"
    return _route


# ---------------------------------------------------------------------------
# Checkpoint introspection (resume-atomicity c1)
# ---------------------------------------------------------------------------


async def has_resumable_checkpoint(pool: Any, thread_id: str) -> bool:
    """Return True iff a durable LangGraph checkpoint exists for ``thread_id``.

    Used by ``poindexter pipeline resume`` to allow a *continue-resume* of a
    task stranded PAST its gate — ``awaiting_gate`` already cleared by approve,
    but a downstream node crashed mid-resume so the checkpoint sits past the
    gate and the task is still ``in_progress``. The default guard
    (``awaiting_gate IS NOT NULL``) would refuse it; this lets the operator
    continue from the checkpoint instead of waiting for the stale sweep.

    The content pipeline keys checkpoints by the bare ``task_id`` (see
    :meth:`TemplateRunner.run`), so ``thread_id == task_id`` here. Guarded by
    ``to_regclass`` so it is a safe no-op (returns False) on installs where the
    Postgres checkpointer was never initialised. Never raises — any error
    degrades to False, since this only gates an extra recovery convenience and
    must never break the at-gate resume path.
    """
    if not pool or not thread_id:
        return False
    try:
        async with pool.acquire() as conn:
            present = await conn.fetchval(
                "SELECT to_regclass('public.checkpoints') IS NOT NULL"
            )
            if not present:
                return False
            return bool(
                await conn.fetchval(
                    "SELECT EXISTS(SELECT 1 FROM checkpoints WHERE thread_id = $1)",
                    str(thread_id),
                )
            )
    except Exception as exc:  # noqa: BLE001
        # silent-ok: per this function's own docstring, this only gates an
        # extra recovery convenience (resume vs restart-from-scratch) and
        # must never break the at-gate resume path. Worst case on failure
        # is a redundant from-scratch run, not lost data or a correctness
        # issue — and if the checkpoints table itself is broken, that
        # surfaces separately via the checkpointer's own write path.
        logger.debug(
            "[template_runner] has_resumable_checkpoint(%s) failed: %s",
            thread_id, exc,
        )
        return False


async def _discard_thread_checkpoints(pool: Any, thread_id: str) -> int:
    """Delete LangGraph checkpoint rows for ``thread_id`` (poindexter#755).

    Mirrors ``TasksDatabase._clear_checkpoints_for_threads``: guarded by
    ``to_regclass`` so it is a safe no-op when the Postgres checkpointer was
    never initialised. ``thread_id`` is text — never cast to uuid. Returns the
    number of rows deleted across the three checkpoint tables (0 when skipped).
    Never raises — checkpoint discard is defense-in-depth, never blocks the run.
    """
    if not pool or not thread_id:
        return 0
    try:
        async with pool.acquire() as conn:
            present = await conn.fetchval(
                "SELECT to_regclass('public.checkpoints') IS NOT NULL"
            )
            if not present:
                return 0
            total = 0
            for tbl in ("checkpoint_writes", "checkpoint_blobs", "checkpoints"):
                res = await conn.execute(
                    f"DELETE FROM {tbl} WHERE thread_id = $1::text", str(thread_id)  # nosec B608 - tbl iterates the hardcoded checkpoint-table tuple above, never external input
                )
                # asyncpg returns a status tag like "DELETE 2"; take the count
                # when present without a swallowing try/except.
                tag = str(res).split()
                if tag and tag[-1].isdigit():
                    total += int(tag[-1])
            return total
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "[template_runner] _discard_thread_checkpoints(%s) failed: %s",
            thread_id, exc,
        )
        return 0


def _content_heartbeat_interval_seconds(site_config: Any) -> float:
    """Heartbeat cadence (seconds) for the content-run live_activity row.

    From ``live_activity_heartbeat_seconds`` (default 30). MUST be shorter than
    ``live_activity_freshness_seconds`` so a single node longer than the
    freshness window (a full writer draft, an image-gen call) doesn't let the
    row go stale mid-node and get hidden from the pulse.
    """
    default = 30.0
    if site_config is None:
        return default
    try:
        return float(site_config.get("live_activity_heartbeat_seconds", default))
    except (TypeError, ValueError):
        return default


def _emit_long_external_pause_finding(
    task_id: str, paused_s: float, bound_s: float
) -> None:
    """Report a run that has waited on an outside GPU workload past the bound."""
    from poindexter.utils.findings import emit_finding

    minutes = paused_s / 60.0
    emit_finding(
        source="template_runner",
        kind="gpu_external_pause_long",
        title=f"Pipeline paused {minutes:.0f}m for an outside GPU workload",
        body=(
            f"Task {task_id} has been waiting {minutes:.0f} minutes for the "
            "render card to go quiet: something outside the stack (a game, "
            "for example) keeps it above gpu_busy_threshold_percent. The task "
            "is alive and was not reset; it resumes by itself when the card is "
            "free. It holds the only content slot until then. If nothing "
            "should be using the card, run nvidia-smi on the host to see what "
            "is."
        ),
        severity="warn",
        dedup_key=f"gpu-external-pause-long:{task_id}",
        extra={
            "task_id": task_id,
            "paused_minutes": round(minutes, 1),
            "alert_after_minutes": round(bound_s / 60.0, 1),
        },
    )


async def _pipeline_task_heartbeat_loop(
    pool: Any,
    task_id: str,
    *,
    interval_seconds: float,
    pause_watch: gpu_scheduler.ExternalPauseWatch | None = None,
) -> None:
    """Sidecar loop: refresh ``pipeline_tasks.updated_at`` via
    ``TasksDatabase.heartbeat_task`` while the graph runs.

    poindexter#757 / GH-90: the stale-task sweep (``sweep_stale_tasks``)
    reclaims any ``in_progress`` row whose ``updated_at`` is older than
    its threshold — it has no way to distinguish "genuinely still
    running" from "worker died mid-stage" other than that one wall-clock
    timestamp, frozen at claim time. ``heartbeat_task`` was built for
    exactly this (GH-90), but its only caller was ``TaskExecutor``,
    deleted in the 2026-05-16 Prefect cutover (poindexter#410 Stage 4) —
    it went dark. This re-wires it as a sidecar alongside the pre-existing
    ``live_activity`` heartbeat, torn down the same way.

    ``updated_at`` only proves the process is alive, so the brain's stuck-flow
    probe reads ``last_progress_at`` instead, which moves when a graph node
    starts. A run parked on purpose for an outside GPU workload starts none, so
    while ``pause_watch`` says this run is paused the loop stamps that column
    too. Only then: a run stuck on anything else must keep going quiet. A pause
    longer than ``gpu_external_pause_alert_minutes`` raises
    ``gpu_external_pause_long``, again for each further multiple.
    """
    from poindexter.services.tasks_db import TasksDatabase

    db = TasksDatabase(pool)
    bounds_reported = 0
    while True:
        try:
            await asyncio.sleep(interval_seconds)
            await db.heartbeat_task(task_id)
            paused_s = pause_watch.paused_seconds() if pause_watch else None
            if paused_s is None:
                bounds_reported = 0
                continue
            await _mark_progress(pool, task_id)
            bound_s = gpu_scheduler.external_pause_alert_seconds()
            if bound_s and paused_s // bound_s > bounds_reported:
                bounds_reported = int(paused_s // bound_s)
                _emit_long_external_pause_finding(task_id, paused_s, bound_s)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            # silent-ok: best-effort lease refresh — heartbeat_task already
            # swallows+emits its own findings; a failure here must never
            # kill the sidecar or the graph run it shadows. The sweep's
            # wall-clock check still eventually reclaims a truly-dead run.
            logger.debug(
                "pipeline_task heartbeat swallowed for %s: %s", task_id, exc,
            )


async def _ainvoke_with_content_heartbeat(
    compiled: Any,
    invoke_input: Any,
    config: Any,
    *,
    pool: Any,
    activity_id: int | None,
    interval_seconds: float,
    task_id: str | None = None,
) -> Any:
    """Run the compiled graph, keeping the content live_activity row fresh with
    a sidecar heartbeat for the whole ``ainvoke``.

    The per-node ``_persist_record`` callback only bumps ``updated_at`` as each
    node COMPLETES, so a single node longer than the freshness window would let
    the row go stale mid-node and be hidden even though the run is still going.
    The sidecar bumps it on an interval; the ``finally`` tears it down on every
    exit path (success, exception, cancellation) so it never outlives the run.

    A second, independent sidecar (poindexter#757) does the same for
    ``pipeline_tasks.updated_at`` when ``task_id`` is given — see
    ``_pipeline_task_heartbeat_loop``. The graph runs inside
    ``watch_external_pause`` so that sidecar can tell a deliberate GPU pause of
    this run from a hang.
    """
    hb = None
    if activity_id is not None:
        hb = asyncio.create_task(
            live_activity.heartbeat(
                pool, activity_id, interval_seconds=interval_seconds
            )
        )
    task_hb = None
    try:
        with gpu_scheduler.watch_external_pause() as pause_watch:
            if task_id:
                task_hb = asyncio.create_task(
                    _pipeline_task_heartbeat_loop(
                        pool,
                        task_id,
                        interval_seconds=interval_seconds,
                        pause_watch=pause_watch,
                    )
                )
            return await compiled.ainvoke(invoke_input, config)
    finally:
        if hb is not None:
            hb.cancel()
            try:
                await hb
            except asyncio.CancelledError:
                pass  # silent-ok: expected — we cancelled the heartbeat ourselves
        if task_hb is not None:
            task_hb.cancel()
            try:
                await task_hb
            except asyncio.CancelledError:
                pass  # silent-ok: expected — we cancelled the heartbeat ourselves


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------


class TemplateRunner:
    """Execute a named LangGraph template against a starting state.

    Construction takes the DB pool (so adapters can read plugin config +
    stamp the stage column). ``run`` accepts a template slug and an
    initial state, looks up the template factory from
    ``services.pipeline_templates.TEMPLATES``, compiles the StateGraph
    with the resolved checkpointer (Postgres if
    ``template_runner_use_postgres_checkpointer`` is on, else
    MemorySaver), and invokes it.

    Postgres checkpointer is gated by app_settings —
    ``template_runner_use_postgres_checkpointer`` must be true AND a
    DSN must be resolvable (constructor kwarg, then
    ``brain.bootstrap.resolve_database_url``). Failures during
    construction or schema setup degrade to MemorySaver with a logged
    warning, matching the spec for Glad-Labs/poindexter#371.

    The returned :class:`TemplateRunSummary` carries the per-stage outcome
    list and aggregate metrics that ``content_router_service`` consumes
    when dispatching tasks through this runner.
    """

    def __init__(
        self,
        pool: Any,
        *,
        checkpointer_dsn: str | None = None,
        site_config: SiteConfig,
    ) -> None:
        self._pool = pool
        # Optional override; production resolves via brain.bootstrap when
        # None. Tests inject a sandbox DSN explicitly.
        self._checkpointer_dsn = checkpointer_dsn
        # SiteConfig is mandatory (#272 Phase-2f — the module global +
        # set_site_config setter were deleted). content_router_service
        # threads its run-bound instance; tests pass a constructed
        # ``SiteConfig(initial_config=...)``.
        self._site_config = site_config

    async def run(
        self,
        template_slug: str,
        initial_state: dict[str, Any],
        *,
        thread_id: str | None = None,
        resume: bool = False,
        resume_value: Any = None,
        on_event: OnEventCallback | None = None,
    ) -> TemplateRunSummary:
        """Run a template by slug.

        ``thread_id`` is the LangGraph checkpointer thread ID. Defaults
        to the task_id from initial_state, falling back to the slug
        itself for ad-hoc runs.

        Resume (Glad-Labs/poindexter#363)
        ---------------------------------

        When ``resume=True``, the graph is NOT restarted from
        ``initial_state``; instead LangGraph loads the durable checkpoint
        for ``thread_id`` and continues from the ``interrupt()`` that paused
        it. The runner invokes ``ainvoke(Command(resume=resume_value),
        config)`` so the paused ``interrupt()`` call returns ``resume_value``
        and execution proceeds past the gate (skipping every already-run
        node).

        ``resume=True`` REQUIRES a durable checkpointer — set
        ``template_runner_use_postgres_checkpointer=true`` (the prod
        default). With MemorySaver the checkpoint does not survive the
        process that created it, so a resume in a fresh process finds no
        saved state and LangGraph re-runs from the entry point.

        ``initial_state`` is still partitioned on resume so the live
        service handles (DatabaseService etc.) are re-threaded into the
        RunnableConfig — services are never checkpointed, so they must be
        re-supplied on every invocation, including resume. The data half of
        the partition is ignored by ``ainvoke(Command(...))`` (LangGraph
        reads the checkpoint), but partitioning it keeps the services dict
        correct.

        Progress streaming (Glad-Labs/poindexter#361 part 2)
        ----------------------------------------------------

        ``on_event`` is an optional async callback
        ``on_event(event_type, payload)`` that receives a live stream of
        per-node progress (run_started / node_started / node_completed /
        node_failed / node_halted / run_completed / run_failed) so a
        multi-minute run surfaces incrementally instead of staying silent.
        It is threaded into BOTH the stage-node adapter (``make_stage_node``)
        and the atom-node adapter (``build_graph_from_spec`` →
        ``_wrap_atom``), so every node emits regardless of kind. A callback
        failure NEVER breaks the run (each invocation is wrapped). Independent
        of the Discord ``_emit_progress`` feed — both can be active at once.
        ``content_router_service`` wires a default callback per the
        ``pipeline_streaming_channel`` setting (default ``discord`` → no-op
        callback so Discord isn't double-posted; ``telegram`` → edit-stream).
        """
        # Bind the ambient task id (services.task_context) around the whole
        # run so every LLM dispatch inside it — however deep, whether or not
        # the call site threads task_id — attributes to this task (Langfuse
        # session grouping + cost_logs rows, poindexter#902).
        from poindexter.services.task_context import bind_task_id, reset_task_id

        token = bind_task_id((initial_state or {}).get("task_id"))
        try:
            return await self._run_impl(
                template_slug,
                initial_state,
                thread_id=thread_id,
                resume=resume,
                resume_value=resume_value,
                on_event=on_event,
            )
        finally:
            reset_task_id(token)

    async def _run_impl(
        self,
        template_slug: str,
        initial_state: dict[str, Any],
        *,
        thread_id: str | None = None,
        resume: bool = False,
        resume_value: Any = None,
        on_event: OnEventCallback | None = None,
    ) -> TemplateRunSummary:
        """Body of :meth:`run` (see its docstring) — split out so ``run`` can
        bind the ambient task-id context around the entire execution."""
        # Lazy import to avoid module-load cycle: pipeline_templates.__init__
        # imports adapters from here, here imports from there → cycle if
        # done at top level.
        from poindexter.services.pipeline_architect import _RecordingSink
        from poindexter.services.pipeline_templates import TEMPLATES, load_active_graph_def

        # A _RecordingSink is a drop-in list that also fires an async
        # on_record(seq, record) per append (via append_and_notify, which the
        # node adapters call), so each node's atom_runs row is persisted the
        # instant it lands — a live trace, and a partial trail if the run is
        # killed mid-graph. The on_record callback is attached below, once
        # thread_id (== run_id) is finalized. The end-of-run batch stays as an
        # idempotent safety net (it upserts the same (run_id, seq) rows).
        records: list[TemplateRunRecord] = _RecordingSink()

        # Cutover seam (#355 Plan 4): prefer the DB-stored graph_def
        # (compiled by build_graph_from_spec) when the operator has enabled
        # it AND an active graph_def row exists for this slug; otherwise fall
        # back to the legacy Python TEMPLATES factory. Flag default False →
        # dormant until an operator flips pipeline_use_graph_def. Everything
        # downstream (partition / checkpointer / compile / ainvoke / outcome)
        # is identical for both paths.
        graph: StateGraph | None = None
        # Graph signature for checkpoint compatibility (poindexter#755); stays
        # None on the legacy-factory path (no spec → no signature → no discard).
        current_graph_sig: str | None = None
        if self._site_config.get_bool("pipeline_use_graph_def", False):
            graph_def = await load_active_graph_def(self._pool, template_slug)
            if graph_def:
                from poindexter.services.pipeline_architect import (
                    GraphContractError,
                    assert_graph_def_current,
                    build_graph_from_spec,
                    graph_signature,
                )

                # poindexter#755 — refuse to run a graph whose atoms have
                # drifted from the registry it was seeded against. Fail loud +
                # notify; do NOT degrade to the legacy factory (deleted for
                # canonical_blog → KeyError would be a silent failure).
                try:
                    assert_graph_def_current(graph_def)
                except GraphContractError as exc:
                    await _emit_progress(
                        self._pool,
                        event_type="template.contract_drift",
                        payload={"template_slug": template_slug, "error": str(exc)},
                        notify_operator_message=(
                            f"⛔ {template_slug}: graph_def contract drift — "
                            f"refusing to run.\n{exc}"
                        ),
                        site_config=self._site_config,
                        on_event=on_event,
                    )
                    raise
                logger.info(
                    "[template_runner] graph_def path for slug=%r "
                    "(pipeline_use_graph_def on)", template_slug,
                )
                graph = build_graph_from_spec(
                    graph_def, pool=self._pool, record_sink=records,
                    on_event=on_event,
                )
                current_graph_sig = graph_signature(graph_def)

        if graph is None:
            factory = TEMPLATES.get(template_slug)
            if factory is None:
                raise KeyError(
                    f"unknown template_slug={template_slug!r}; "
                    f"registered={sorted(TEMPLATES)}"
                )
            # Legacy TEMPLATES factories don't all accept on_event; thread it
            # only when the factory's signature advertises it (dev_diary's
            # factory threads to make_stage_node). Probe via inspect so older
            # factories stay callable unchanged.
            import inspect
            if "on_event" in inspect.signature(factory).parameters:
                graph = factory(
                    pool=self._pool, record_sink=records, on_event=on_event,
                )
            else:
                graph = factory(pool=self._pool, record_sink=records)

        # Both branches above assign graph; narrow away the Optional so
        # the later graph.compile() call type-checks.
        assert graph is not None

        thread_id = (
            thread_id
            or str(initial_state.get("task_id") or "")
            or template_slug
        )

        # ── live-activity: content-in-production row (best-effort) — one row
        # per pipeline run, updated per node, closed on success/halt/error.
        # graph.nodes is the LangGraph StateGraph's node dict, so its length is
        # the honest denominator for node-position progress. ──
        _content_total = len(getattr(graph, "nodes", {}) or {})
        _content_aid = await live_activity.begin(
            self._pool,
            kind="content",
            ref_id=str(initial_state.get("task_id") or thread_id),
            title=str(
                initial_state.get("topic")
                or initial_state.get("task_name")
                or f"task {initial_state.get('task_id')}"
            ),
            detail={"template": template_slug},
        )

        # Now that run_id (== thread_id) is known, attach the incremental-persist
        # callback to the sink. It fires per node during ainvoke (below), writing
        # one atom_runs row as each node completes — so the console task-trace
        # sees a run live and a killed run keeps its finished nodes. Guarded by
        # atom_runs_capture_enabled inside persist_one_atom_run; a persist error
        # is swallowed in append_and_notify, so capture never breaks the run.
        if isinstance(records, _RecordingSink):
            _trace_run_id = thread_id
            _trace_task_id = str(initial_state.get("task_id") or "") or None

            async def _persist_record(seq: int, rec: TemplateRunRecord) -> None:
                # Live progress first (cheap heartbeat), then the durable capture.
                _step, _pct = content_step_pct(rec, seq, _content_total)
                await live_activity.update(
                    self._pool, _content_aid, step=_step, pct=_pct
                )
                from poindexter.services.atom_runs import persist_one_atom_run

                await persist_one_atom_run(
                    self._pool,
                    run_id=_trace_run_id,
                    task_id=_trace_task_id,
                    template_slug=template_slug,
                    seq=seq,
                    record=rec,
                    site_config=self._site_config,
                )

            records.set_on_record(_persist_record)

        logger.info(
            "[template_runner] running template=%r thread_id=%r initial_keys=%s",
            template_slug, thread_id, sorted(initial_state.keys()),
        )

        await _emit_progress(
            self._pool,
            event_type="template.run_started",
            payload={
                "task_id": str(initial_state.get("task_id") or ""),
                "template_slug": template_slug,
                "thread_id": thread_id,
            },
            notify_operator_message=(
                f"▶️ Pipeline {template_slug} {'resuming' if resume else 'starting'} "
                f"(task {str(initial_state.get('task_id') or '')[:8]})"
            ),
            site_config=self._site_config,
            on_event=on_event,
        )

        # Partition input into (data_state, services) so the
        # checkpointer only sees msgpack-serializable values. Service
        # handles ride in RunnableConfig.configurable["__services__"]
        # and are merged back into the legacy ``context`` dict by the
        # node adapters (see Glad-Labs/poindexter#382).
        data_state, services = _partition_state_and_services(initial_state)
        if services:
            logger.debug(
                "[template_runner] partitioned %d service handle(s) out of "
                "state: %s",
                len(services), sorted(services.keys()),
            )

        # Resolve the checkpointer. The Postgres path is opt-in via
        # app_settings (default false) so Phase 1.5 cutover stays under
        # operator control — see Glad-Labs/poindexter#371. With the
        # state/services partition (#382) the checkpointer now sees
        # only msgpack-serializable data — the live service handles
        # never enter the StateGraph, so MemorySaver and
        # AsyncPostgresSaver both encode cleanly.
        try:
            async with self._resolve_checkpointer() as checkpointer:
                config = {
                    "configurable": {
                        "thread_id": thread_id,
                        _CONFIG_SERVICES_KEY: services,
                    },
                }
                # poindexter#755 — if a durable checkpoint exists for this
                # thread but was produced under a different graph signature,
                # discard it so we never resume across a graph change (the
                # checkpoint-poisoning class). Best-effort: never break the run.
                if current_graph_sig is not None and checkpointer is not None:
                    try:
                        existing = await checkpointer.aget_tuple(config)  # type: ignore[arg-type]
                    except Exception as exc:  # noqa: BLE001
                        logger.warning(
                            "[template_runner] checkpoint introspection failed "
                            "for thread %s (%s) — proceeding without the "
                            "graph-signature check", thread_id, exc,
                        )
                        existing = None
                    if existing is not None:
                        prev_sig = (
                            (existing.checkpoint or {})
                            .get("channel_values", {})
                            .get("__graph_signature__")
                        )
                        if prev_sig is not None and prev_sig != current_graph_sig:
                            discarded = await _discard_thread_checkpoints(
                                self._pool, thread_id
                            )
                            logger.warning(
                                "[template_runner] graph signature changed for "
                                "thread %s (checkpoint %s != current %s) — "
                                "discarded %d checkpoint row(s), starting fresh "
                                "(poindexter#755)",
                                thread_id, prev_sig, current_graph_sig, discarded,
                            )
                            resume = False
                    data_state["__graph_signature__"] = current_graph_sig
                compiled = graph.compile(checkpointer=checkpointer)
                # Resume seam (#363): on resume LangGraph loads the durable
                # checkpoint for thread_id and continues from the paused
                # interrupt() — so we pass Command(resume=...) instead of the
                # full data_state. The paused interrupt() call returns
                # resume_value; execution proceeds past the gate without
                # re-running already-completed nodes. Normal runs pass the
                # full data_state (graph starts at the entry point).
                invoke_input: Any = (
                    Command(resume=resume_value) if resume else data_state
                )
                try:
                    final_state = await _ainvoke_with_content_heartbeat(
                        compiled,
                        invoke_input,
                        config,
                        pool=self._pool,
                        activity_id=_content_aid,
                        interval_seconds=_content_heartbeat_interval_seconds(
                            self._site_config
                        ),
                        task_id=str(initial_state.get("task_id") or "") or None,
                    )
                except Exception as exc:
                    await live_activity.finish(
                        self._pool, _content_aid, status="fail"
                    )
                    return await self._handle_run_exception(
                        exc, template_slug, initial_state, records,
                        on_event=on_event,
                    )
        except _CheckpointerSetupError:
            # Re-raise — _handle_run_exception already logged the upstream
            # failure. This indicates a Postgres-was-reachable-but-failed-
            # to-setup case which we surface loudly per
            # feedback_no_silent_defaults.
            await live_activity.finish(self._pool, _content_aid, status="fail")
            raise

        ok = not any(r.halted for r in records)
        halted_at = next((r.name for r in records if r.halted), None)
        # Close the content-in-production row — a halt (QA reject) reads as
        # 'fail' in the trail, an unhalted run as 'ok' (best-effort; the reaper
        # backstops any terminal path that doesn't reach here).
        await live_activity.finish(
            self._pool, _content_aid, status="ok" if ok else "fail"
        )

        await _emit_progress(
            self._pool,
            event_type=("template.run_completed" if ok else "template.run_halted"),
            payload={
                "task_id": str(initial_state.get("task_id") or ""),
                "template_slug": template_slug,
                "ok": ok,
                "halted_at": halted_at,
                "node_count": len(records),
            },
            notify_operator_message=(
                f"🏁 Pipeline {template_slug} {'complete' if ok else f'halted at {halted_at}'} "
                f"(task {str(initial_state.get('task_id') or '')[:8]}, {len(records)} nodes)"
            ),
            site_config=self._site_config,
            on_event=on_event,
        )

        # Outcome feedback loop + atom-runs capture (#355 Plan 2 / #552) —
        # per-run telemetry substrates the router + composition analysis read.
        # Both best-effort (never fail the run) but now surface a finding on a
        # persistent failure instead of vanishing at debug level. run_id ==
        # thread_id (the per-run identity LangGraph threads; defaults to
        # task_id); atom_runs is additionally gated by atom_runs_capture_enabled
        # inside persist_atom_runs.
        await _record_capability_outcomes(
            self._pool,
            ok=ok,
            template_slug=template_slug,
            halted_at=halted_at,
            records=records,
            final_state=final_state,
            initial_state=initial_state,
        )
        await _capture_atom_runs(
            self._pool,
            run_id=thread_id,
            task_id=str(initial_state.get("task_id") or "") or None,
            template_slug=template_slug,
            records=records,
            site_config=self._site_config,
        )

        return TemplateRunSummary(
            ok=ok,
            template_slug=template_slug,
            halted_at=halted_at,
            records=records,
            final_state=dict(final_state) if isinstance(final_state, dict) else {},
        )

    async def _handle_run_exception(
        self,
        exc: Exception,
        template_slug: str,
        initial_state: dict[str, Any],
        records: list[TemplateRunRecord],
        *,
        on_event: OnEventCallback | None = None,
    ) -> TemplateRunSummary:
        """Build the run-failed summary + emit progress. Centralized so
        the new checkpointer-context-managed call site stays readable."""
        logger.exception(
            "[template_runner] template %r raised: %s", template_slug, exc,
        )
        await _emit_progress(
            self._pool,
            event_type="template.run_failed",
            payload={
                "task_id": str(initial_state.get("task_id") or ""),
                "template_slug": template_slug,
                "reason": f"{type(exc).__name__}: {exc}",
            },
            notify_operator_message=(
                f"💥 Pipeline {template_slug} crashed: {type(exc).__name__} "
                f"(task {str(initial_state.get('task_id') or '')[:8]})"
            ),
            site_config=self._site_config,
            on_event=on_event,
        )
        return TemplateRunSummary(
            ok=False,
            template_slug=template_slug,
            halted_at=records[-1].name if records else None,
            records=records,
            final_state=dict(initial_state),
        )

    @asynccontextmanager
    async def _resolve_checkpointer(
        self,
    ) -> AsyncIterator[BaseCheckpointSaver]:
        """Yield a checkpointer for one ``run()`` invocation.

        Resolution order:

        1. If ``template_runner_use_postgres_checkpointer`` is false
           (operator-overridden — true by default since 2026-05-17,
           Glad-Labs/poindexter#412), yield a transient ``MemorySaver``.
           Identical to pre-#371 behavior; useful for opt-out testing.
        2. If true, attempt ``AsyncPostgresSaver.from_conn_string(dsn)``
           + ``setup()``. On success, yield it (the async-context-
           manager scope owns the underlying psycopg connection).
        3. On import error, missing DSN, or connection failure: log a
           warning and fall back to ``MemorySaver``. Pipelines keep
           running with in-memory checkpoints.
        4. On *partial* failure (Postgres reachable but ``setup()``
           raised — e.g. permission denied creating tables, schema
           drift), re-raise as ``_CheckpointerSetupError`` so the
           pipeline halts loudly. Per ``feedback_no_silent_defaults``,
           a half-broken Postgres MUST NOT silently degrade — that
           masks real config issues.
        """
        use_postgres = await self._postgres_enabled()
        if not use_postgres:
            yield MemorySaver()
            return

        dsn = self._resolve_dsn()
        if not dsn:
            logger.warning(
                "[template_runner] template_runner_use_postgres_checkpointer "
                "is true but no DSN resolved — falling back to MemorySaver. "
                "Set DATABASE_URL or write database_url to bootstrap.toml."
            )
            yield MemorySaver()
            return

        try:
            from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
        except ImportError as exc:
            logger.warning(
                "[template_runner] langgraph-checkpoint-postgres not "
                "installed (%s) — falling back to MemorySaver. Run "
                "`poetry install` to pick up the dep.",
                exc,
            )
            yield MemorySaver()
            return

        # Connection construction — failures here mean Postgres is
        # unreachable, which we treat as the same class of degradation
        # as a missing dep: warn + fall back. Setup-time failures are
        # treated differently (see below) because they signal Postgres
        # IS reachable but the schema migration broke.
        try:
            cm = AsyncPostgresSaver.from_conn_string(dsn)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "[template_runner] AsyncPostgresSaver.from_conn_string "
                "failed (%s: %s) — falling back to MemorySaver",
                type(exc).__name__, exc,
            )
            yield MemorySaver()
            return

        try:
            async with cm as checkpointer:
                try:
                    await checkpointer.setup()
                except Exception as exc:
                    # Postgres was REACHABLE (we got an open
                    # checkpointer) but schema setup failed. Per
                    # feedback_no_silent_defaults: don't quietly switch
                    # to MemorySaver — surface the failure so the
                    # operator notices and fixes the underlying schema/
                    # permission issue.
                    logger.error(
                        "[template_runner] AsyncPostgresSaver.setup() "
                        "raised %s: %s — refusing to silently fall back "
                        "to MemorySaver (Postgres is reachable; this is "
                        "a real schema/permission problem)",
                        type(exc).__name__, exc,
                    )
                    raise _CheckpointerSetupError(
                        f"AsyncPostgresSaver.setup() failed: {exc}"
                    ) from exc
                logger.debug(
                    "[template_runner] using AsyncPostgresSaver checkpointer",
                )
                yield checkpointer
        except _CheckpointerSetupError:
            raise
        except Exception as exc:  # noqa: BLE001
            # Any failure inside the async-context boundary other than
            # the explicit setup-failed marker — e.g. connect timeout
            # while opening the underlying psycopg connection — counts
            # as "Postgres unreachable" and falls back to MemorySaver.
            logger.warning(
                "[template_runner] AsyncPostgresSaver context failed "
                "(%s: %s) — falling back to MemorySaver",
                type(exc).__name__, exc,
            )
            yield MemorySaver()
            return

    async def _postgres_enabled(self) -> bool:
        """Read the gating flag from app_settings. Lazy import to avoid
        the SiteConfig DI cycle at module import time."""
        try:
            return bool(
                self._site_config.get_bool(
                    "template_runner_use_postgres_checkpointer", False,
                )
            )
        except Exception as exc:  # noqa: BLE001
            logger.debug(
                "[template_runner] could not read flag, defaulting to "
                "MemorySaver: %s", exc,
            )
            from poindexter.utils.findings import emit_finding

            emit_finding(
                source="template_runner",
                kind="postgres_checkpointer_flag_read_failed",
                title="Could not read template_runner_use_postgres_checkpointer",
                body=(
                    f"_postgres_enabled: {describe_exception(exc)}. Defaulted to MemorySaver "
                    "for this run — if the operator actually enabled "
                    "Postgres-backed checkpointing, this run silently "
                    "used the non-persistent in-process saver instead, "
                    "losing resume-across-restart capability."
                ),
                dedup_key="postgres_checkpointer_flag_read_failed",
            )
            return False

    def _resolve_dsn(self) -> str | None:
        """Resolve the Postgres DSN for the checkpointer.

        Order: explicit ctor kwarg → ``brain.bootstrap.resolve_database_url``
        (which itself unifies bootstrap.toml + DATABASE_URL +
        LOCAL_DATABASE_URL + POINDEXTER_MEMORY_DSN). Returns None if
        nothing is configured — caller falls back to MemorySaver.
        """
        if self._checkpointer_dsn:
            return self._checkpointer_dsn
        try:
            from poindexter.brain.bootstrap import resolve_database_url
            return resolve_database_url()
        except Exception as exc:  # noqa: BLE001
            # Warn, not debug: this swallow is what made the seo_refresh
            # resume failure a two-step mystery. Before poindexter#1046 the
            # installed CLI venv had no ``brain.bootstrap`` at all (the old
            # wheel shipped only ``cofounder_agent``), so this fallback raised
            # ModuleNotFoundError there; it ships now, but a missing DSN still
            # lands here. Surfacing the
            # cause makes the downstream "no DSN resolved — MemorySaver" line
            # self-diagnosing instead of silent.
            logger.warning(
                "[template_runner] checkpointer DSN fallback via "
                "brain.bootstrap failed (%s: %s) — pass checkpointer_dsn "
                "explicitly or set DATABASE_URL. Falling back to MemorySaver "
                "(no durable checkpoints).",
                type(exc).__name__, exc,
            )
            return None


class _CheckpointerSetupError(RuntimeError):
    """Raised when AsyncPostgresSaver.setup() fails on a reachable DB.

    Distinct from connection-time failures (which fall back silently to
    MemorySaver) because a successful connect + failed setup() means
    Postgres IS available but the schema migration broke — silent
    fallback would mask a real config problem (per
    ``feedback_no_silent_defaults``).
    """
