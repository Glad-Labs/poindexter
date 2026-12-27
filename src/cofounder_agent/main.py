"""
Poindexter — AI content pipeline (built by Glad Labs LLC).
FastAPI application serving as the central orchestrator for the Poindexter pipeline.
Implements PostgreSQL database with REST API command queue integration.
"""

import asyncio
import os
import sys
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timezone
from importlib.util import find_spec
from typing import Any

# Third-party imports
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, field_validator

from middleware.api_token_auth import verify_api_token

# Import configuration
from poindexter.config import get_config
from poindexter.modules.content.api import UnifiedQualityService
from poindexter.services.container import service_container

# Import services
from poindexter.services.logger_config import get_logger

try:
    from poindexter.services.sentry_integration import setup_sentry
except ImportError:
    def setup_sentry(*_args, **_kwargs):  # type: ignore[misc]
        """Stub when Sentry is not installed."""
        return

from poindexter.services.telemetry import setup_telemetry
from poindexter.utils.connection_health import ConnectionPoolHealth

# Local application imports (must come after path setup)
from poindexter.utils.exception_handlers import register_exception_handlers
from poindexter.utils.middleware_config import MiddlewareConfig
from poindexter.utils.openapi_auth import register_authed_openapi
from poindexter.utils.route_registration import register_all_routes
from poindexter.utils.route_utils import initialize_services
from poindexter.utils.startup_manager import StartupManager

# Load configuration
config = get_config()

SENTRY_AVAILABLE = find_spec("sentry_sdk") is not None

# PostgreSQL database service is now the primary service
DATABASE_SERVICE_AVAILABLE = True

logger = get_logger(__name__)

# Strong references to lifespan fire-and-forget tasks (reranker warmup).
# asyncio holds tasks only weakly; without this a pending task can be
# garbage-collected before it runs (RUF006 / asyncio.create_task docs).
_LIFESPAN_TASKS: set = set()


# ============================================================================
# LIFESPAN: Application Startup and Shutdown
# ============================================================================


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Application lifespan manager - handles startup and shutdown.

    Uses StartupManager to orchestrate all service initialization
    in the correct order with proper error handling.
    """
    startup_manager = StartupManager(site_config=_site_cfg)
    scheduled_publisher_task = None
    pool_health_task = None

    try:
        logger.info("=" * 80)
        logger.info("[LIFESPAN] Starting application startup sequence. ..")
        logger.info("=" * 80)

        # Initialize all services
        logger.info("[LIFESPAN] Calling startup_manager.initialize_all_services(). ..")
        services = await startup_manager.initialize_all_services()
        logger.info("[LIFESPAN] ✅ All services initialized by startup_manager")
        logger.debug(f"[LIFESPAN] Services dict keys: {services.keys()}")

        # Inject services into app state for access in routes
        logger.info("[LIFESPAN] Injecting services into app.state. ..")
        app.state.database = services["database"]
        app.state.redis_cache = services["redis_cache"]
        # app.state.orchestrator will be set to UnifiedOrchestrator below
        # (removed legacy Orchestrator)
        app.state.legacy_data_service = services.get("legacy_data_service")
        app.state.startup_error = services["startup_error"]
        app.state.startup_complete = True
        # Task dispatch is owned by the Prefect deployment registered via
        # ``scripts/deploy_content_flow.py``; the legacy in-process
        # ``TaskExecutor`` was deleted in Glad-Labs/poindexter#410 Stage 4.
        # Operators monitor dispatch in the Prefect UI at :4200.
        logger.info("[LIFESPAN] task dispatch: prefect (http://localhost:4200)")
        logger.debug("[LIFESPAN] ✅ All services injected into app.state")

        # The DatabaseService is already registered with the integrations
        # framework (services.integrations.shared_context), so helpers like
        # revalidation_service.trigger_nextjs_revalidation and the
        # notify_operator fallback route through outbound_dispatcher.deliver().
        # StartupManager does it right after migrations, so its own steps'
        # operator alerts are delivered too (they were dropped until
        # 2026-09-28, when this registration happened here).

        # Capability system removed (dead code, no consumers)

        # Initialize settings service (DB-backed key-value config)
        logger.info("[LIFESPAN] Initializing settings service. ..")
        try:
            from poindexter.services.settings_service import SettingsService
            db_pool = services["database"].pool
            settings_service = SettingsService(db_pool)
            await settings_service.refresh_cache()
            app.state.settings_service = settings_service
            service_container.register("settings", settings_service)
            logger.info("[LIFESPAN] Settings service initialized")

            # Sync secrets: DB is the source of truth.
            # On first run, auto-generated secrets are saved to DB.
            # On subsequent runs, DB values override the auto-generated ones.
            _secret_keys = {
                "secret_key": ("SECRET_KEY", "auth"),
                "jwt_secret_key": ("JWT_SECRET_KEY", "auth"),
                "jwt_secret": ("JWT_SECRET", "auth"),
                "revalidate_secret": ("REVALIDATE_SECRET", "integrations"),
                # Was "api_auth_token" pre-PR #116 — that key is the dead
                # twin that migration 0106/0125 explicitly delete. Pointing
                # the secrets-sync map here too means main.py stops
                # resurrecting the dead row (which migration 0125 was
                # consolidating away) on every worker boot. See PR for the
                # plaintext-secret regression that resurrection caused.
                "api_token": ("API_TOKEN", "security"),
            }
            secrets_loaded = 0
            secrets_saved = 0
            for db_key, (env_var, category) in _secret_keys.items():
                # env_fallback=False: this branch decides whether the DB
                # already holds the secret. With the fallback on, the
                # boot-generated env value (config._auto_secret) answered
                # for the missing row, so the persist branch below never
                # ran and the secret regenerated on every boot.
                db_val = await settings_service.get(db_key, env_fallback=False)
                env_val = os.environ.get(env_var, "")
                if db_val:
                    # DB has a value — use it (source of truth)
                    os.environ[env_var] = db_val
                    secrets_loaded += 1
                elif env_val:
                    # DB empty but env has a value — persist to DB
                    await settings_service.set(
                        db_key, env_val, category=category,
                        description=f"Auto-persisted from env var {env_var}",
                        is_secret=True,
                    )
                    secrets_saved += 1
            if secrets_loaded or secrets_saved:
                logger.info(
                    "[LIFESPAN] Secrets synced: %d loaded from DB, %d saved to DB",
                    secrets_loaded, secrets_saved,
                )
        except Exception as e:
            logger.warning(f"[LIFESPAN] Settings service failed (non-critical): {e}", exc_info=True)
            app.state.settings_service = None

        # ``_site_cfg`` (identity, settings — replaces env vars) is already
        # loaded from app_settings: StartupManager loads it right after
        # migrations, so the startup steps above read stored values. Until
        # 2026-09-28 the load happened here, after them, and every startup
        # read resolved from env vars and code defaults. ``_site_cfg`` is the
        # canonical instance: build_container (below) re-queries app_settings
        # into it (failing loud if the table is unreadable) and reuses it as
        # ``app.state.container.site_config`` — the seam routes + stages
        # reach via Depends() — and the scheduler reloads it in place, so one
        # object is shared process-wide (the legacy parallel
        # ``app.state.site_config`` attribute was retired, #272).

        # GH#330: wire the lifespan-bound SiteConfig into every module
        # that exposes a set_site_config() setter. Each module owns its
        # own per-module ``site_config`` attribute (defaults to a fresh
        # env-fallback SiteConfig at import); the setters point them all
        # at the SAME loaded ``_site_cfg`` (now the container's instance).
        # poindexter#477: the module list now lives in
        # ``services.di_wiring.WIRED_MODULES`` so Prefect-spawned
        # subprocesses (which never run this lifespan) can re-use the
        # same list via ``build_and_wire_for_subprocess``.
        try:
            from poindexter.services.di_wiring import wire_site_config_modules
            _wired_count = wire_site_config_modules(_site_cfg)
            logger.info(
                "[LIFESPAN] SiteConfig wired into %d modules", _wired_count,
            )
        except Exception as e:
            logger.warning(
                "[LIFESPAN] di_wiring import / call failed: %s", e,
            )

        # SiteConfig constructor-DI migration PR 2 (design doc:
        # ``docs/architecture/2026-05-28-site-config-di-migration.md``).
        # Build the ``AppContainer`` and stash it on ``app.state.container``
        # so route handlers can ``Depends(get_container_dependency)`` for
        # any migrated service. Coexists with the per-module
        # ``wire_site_config_modules`` call above for the duration of the
        # migration; the cleanup PR at the end retires the per-module
        # wiring once every service constructs through the container.
        #
        # Per ``feedback_no_silent_defaults``: build_container raises
        # RuntimeError loudly if app_settings can't be read — we let it
        # propagate so the lifespan's outer handler logs + records the
        # startup_error. A worker that can't read app_settings has a
        # real problem (DB not actually ready / schema not migrated) and
        # MUST surface, not silently boot with a missing container.
        #
        # Pass ``site_config=_site_cfg`` so the container REUSES the
        # lifespan instance instead of building a second one. This is
        # the runtime hot-reload fix: the periodic ``reload_site_config``
        # job refreshes ``_site_cfg`` (the scheduler-seeded instance),
        # and route handlers read ``app.state.container.site_config`` via
        # ``get_site_config_dependency``. Sharing ONE object means a
        # runtime ``settings set`` reaches routes within one reload cycle
        # — no restart. (A separate instance here is exactly what made
        # ``enforce_niche_allowlist`` go stale until restart, 2026-06-17.)
        from poindexter.services.bootstrap import build_container
        app.state.container = await build_container(
            services["database"].pool, site_config=_site_cfg
        )
        logger.info(
            "[LIFESPAN] AppContainer built and attached to app.state.container"
        )

        # Boot-time import audit (Glad-Labs/poindexter#504).
        # Closes the silent-degradation gap that caused the 2026-05-14
        # Langfuse v2→v3 incident: an optional-SDK ImportError was
        # caught, ``AVAILABLE = False`` got set, and traces stopped
        # flowing for weeks with no operator signal. The audit probes
        # every always-required module + the conditional-required
        # opentelemetry-when-tracing-on case; missing modules trigger
        # ``notify_operator`` (Telegram + Discord) so a packaging
        # regression pages loudly instead of silently degrading.
        # Runs AFTER site_config so the audit can read feature flags.
        try:
            from poindexter.utils.import_audit import audit_worker_imports
            _audit_failures = audit_worker_imports(_site_cfg)
            if _audit_failures:
                logger.error(
                    "[LIFESPAN] boot import audit: %d missing module(s) — "
                    "operator notified", len(_audit_failures),
                )
            # When clean, audit_worker_imports already logs at INFO.
        except Exception as e:
            logger.warning(
                "[LIFESPAN] import_audit unavailable (non-blocking): %s", e,
            )

        # Shared httpx.AsyncClient — process-wide connection-pool reuse.
        # Pre-2026-05-16 the codebase had 102 per-call instantiations
        # across 58 files; each ``async with httpx.AsyncClient(...)`` paid
        # the TCP + TLS handshake for a single request. A single shared
        # client keeps the underlying connection pool warm across the
        # whole pipeline run (Ollama / image-gen / Pexels / Discord / Vercel).
        # See ``services/http_client.py`` for the wiring contract.
        try:
            import httpx as _httpx

            from poindexter.services.http_client import wire_http_client_modules

            _shared_http_timeout = _site_cfg.get_float(
                "shared_http_client_timeout_seconds", 30.0,
            )
            _shared_http_limits = _httpx.Limits(
                max_connections=_site_cfg.get_int(
                    "shared_http_client_max_connections", 100,
                ),
                max_keepalive_connections=_site_cfg.get_int(
                    "shared_http_client_max_keepalive", 20,
                ),
            )
            app.state.http_client = _httpx.AsyncClient(
                timeout=_shared_http_timeout,
                limits=_shared_http_limits,
            )
            _http_wired = wire_http_client_modules(app.state.http_client)
            logger.info(
                "[LIFESPAN] Shared httpx.AsyncClient initialized "
                "(timeout=%.1fs, max_connections=%d, max_keepalive=%d) — "
                "wired into %d modules",
                _shared_http_timeout,
                _shared_http_limits.max_connections,
                _shared_http_limits.max_keepalive_connections,
                _http_wired,
            )
        except Exception as e:
            logger.warning(
                "[LIFESPAN] Shared httpx.AsyncClient init failed: %s — "
                "per-call clients will continue to work but pool reuse "
                "is disabled until this is fixed",
                e,
                exc_info=True,
            )
            app.state.http_client = None

        # TaskExecutor wiring block removed in Glad-Labs/poindexter#410
        # Stage 4 (2026-05-16). Task dispatch now lives in Prefect; the
        # site_config DI seam threads through Prefect-spawned subprocesses
        # via ``services.di_wiring.build_and_wire_for_subprocess`` instead.

        # Re-initialize observability stack now that site_config is loaded from
        # DB. Module-level setup() calls earlier saw empty values — this is the
        # first point where sentry_dsn / enable_pyroscope / enable_tracing are
        # actually populated. Each setup is guarded internally.
        try:
            setup_sentry(app, _site_cfg, service_name="poindexter-worker")
        except Exception as e:
            logger.warning("[LIFESPAN] sentry re-init failed: %s", e)
        try:
            setup_telemetry(app, _site_cfg)
        except Exception as e:
            logger.warning("[LIFESPAN] telemetry re-init failed: %s", e)
        try:
            from poindexter.services.profiling import setup_pyroscope
            # Glad-Labs/poindexter#406 — pass the loaded SiteConfig via the
            # DI seam (the keyword arg) and a service-specific name so the
            # Pyroscope flame graph in Grafana can slice on
            # service="poindexter-worker". Without an explicit name the
            # default "cofounder-agent" gets shared across worker / brain
            # / voice agents, defeating per-service profiling.
            setup_pyroscope(
                service_name="poindexter-worker", site_config=_site_cfg,
            )
        except Exception as e:
            logger.warning("[LIFESPAN] pyroscope re-init failed: %s", e)

        # Prompt-manager startup hook. Despite the name, no DB prompt rows
        # load anymore (prompt_templates retired, poindexter#47 Phase 2) —
        # this captures site_config for the Langfuse client init path and
        # pre-fetches the Langfuse secret; see load_from_db's docstring.
        try:
            from poindexter.services.prompt_manager import get_prompt_manager
            pm = get_prompt_manager()
            db_pool = services["database"].pool
            loaded = await pm.load_from_db(db_pool, site_config=_site_cfg)
            logger.info("[LIFESPAN] Prompt templates loaded from DB: %d", loaded)
        except Exception as e:
            logger.warning("[LIFESPAN] Prompt DB load failed (using YAML fallback): %s", e)

        # Wire LiteLLM → Langfuse success/failure callbacks
        # (poindexter#373). Registers a process-wide callback so every
        # LLM call routed through ``LiteLLMProvider`` emits a span.
        # Reads the same three credential rows the prompt manager
        # uses (langfuse_host / langfuse_public_key /
        # langfuse_secret_key) plus the ``langfuse_tracing_enabled``
        # kill switch (default true). Per ``feedback_no_silent_defaults``,
        # missing creds with tracing enabled raises LangfuseConfigError —
        # we log it as a warning here rather than failing lifespan
        # startup so the worker can still boot for non-tracing flows
        # (the operator gets a loud log line + can fix the row + restart).
        try:
            from poindexter.services.llm_providers.litellm_provider import (
                configure_langfuse_callback,
            )
            registered = await configure_langfuse_callback(_site_cfg)
            logger.info(
                "[LIFESPAN] Langfuse LLM tracing %s",
                "active" if registered else "disabled",
            )
        except Exception as e:
            logger.warning(
                "[LIFESPAN] Langfuse callback registration failed: %s — "
                "LLM calls will NOT emit spans until this is resolved",
                e,
            )

        # Stamp DB-stored cloud API keys (anthropic/openai/gemini secret
        # rows) into the env vars LiteLLM auto-discovers. DB-first: the
        # containers don't carry cloud keys in their env; this bridge is
        # what lets a paid model pin (e.g. pipeline_writer_model=
        # anthropic/claude-sonnet-5) authenticate once the operator opens
        # the allow_paid_base_url gate. Empty rows are the normal
        # local-only state — names-only logging, never values.
        try:
            from poindexter.services.llm_providers.litellm_provider import (
                configure_cloud_api_keys,
            )
            stamped = await configure_cloud_api_keys(_site_cfg)
            logger.info(
                "[LIFESPAN] Cloud LLM API keys in env: %s",
                ", ".join(stamped) if stamped else "none configured",
            )
        except Exception as e:
            logger.warning(
                "[LIFESPAN] Cloud API key injection failed: %s — paid-model "
                "dispatch will fail auth until this is resolved",
                e,
            )

        # Initialize quality service
        logger.info("[LIFESPAN] Initializing quality service. ..")
        # Phase H (GH#95): thread site_config through ctor so pattern-
        # based + LLM scorers don't import the module singleton.
        quality_service = UnifiedQualityService(site_config=_site_cfg)
        service_container.register("quality", quality_service)
        logger.info("[LIFESPAN] ✅ Quality service initialized")

        # Register services in the global DI container for dependency injection
        logger.info("[LIFESPAN] Registering services in global DI container. ..")
        initialize_services(
            app,
            database_service=services["database"],
            orchestrator=services.get("orchestrator"),
            intelligent_orchestrator=services.get("intelligent_orchestrator"),
            workflow_history=services.get("workflow_history"),
        )
        logger.info("[LIFESPAN] ✅ Services registered in global DI container")

        # Branch startup behaviour based on deployment mode
        deployment_mode = _deployment_mode
        logger.info(f"[LIFESPAN] Deployment mode: {deployment_mode}")

        if deployment_mode == "worker":
            # Worker mode: register worker + start heartbeat. Task dispatch
            # is owned by the Prefect deployment (Glad-Labs/poindexter#410);
            # the in-process polling daemon was deleted in Stage 4.
            try:
                from poindexter.services.worker_service import WorkerService

                worker_service = WorkerService(
                    services["database"].pool,
                    site_config=_site_cfg,
                )
                await worker_service.register()
                await worker_service.start_heartbeat()
                app.state.worker_service = worker_service
                logger.info("[LIFESPAN] Worker: registered and heartbeat started")
            except ImportError:
                logger.warning("[LIFESPAN] Worker: worker_service module not yet available, skipping")
            except Exception as e:
                logger.error(f"[LIFESPAN] Worker: failed to start worker service: {e}", exc_info=True)
        else:
            # Coordinator mode: start webhook delivery, scheduled publisher.
            # Task dispatch is owned by Prefect in both modes.
            try:
                from poindexter.services.webhook_delivery_service import WebhookDeliveryService

                webhook_service = WebhookDeliveryService(
                    services["database"].pool,
                    site_config=_site_cfg,
                )
                await webhook_service.start()
                app.state.webhook_service = webhook_service
                logger.info("[LIFESPAN] Coordinator: webhook delivery started")
            except ImportError:
                logger.warning("[LIFESPAN] Coordinator: webhook_delivery_service not yet available, skipping")
            except Exception as e:
                logger.error(f"[LIFESPAN] Coordinator: failed to start webhook delivery: {e}", exc_info=True)

        # Start the scheduled post publisher in BOTH deployment modes.
        # Captured 2026-05-25: this used to live inside the coordinator-
        # only `else` branch, but prod runs in worker mode, so the
        # daemon never started — `poindexter schedule batch` and
        # `poindexter publish-at` produced ``status='scheduled'`` rows
        # that sat in the queue forever with nothing to flip them.
        # The daemon is idempotent (UPDATE … WHERE status='scheduled'
        # AND published_at <= NOW() RETURNING …) so running one copy
        # per mode is safe even if both modes ever coexist on the same
        # DB; Postgres row locks prevent dupes.
        from poindexter.services.scheduled_publisher import run_scheduled_publisher

        db_pool = services["database"].pool

        async def _get_pool():
            return db_pool

        scheduled_publisher_task = asyncio.create_task(
            run_scheduled_publisher(_get_pool, site_config=_site_cfg)
        )
        logger.info(
            "[LIFESPAN] %s: scheduled post publisher started",
            "Worker" if deployment_mode == "worker" else "Coordinator",
        )

        # Start connection pool health monitor (#819)
        db_service = services.get("database")
        if db_service and getattr(db_service, "pool", None):
            pool_health = ConnectionPoolHealth(db_service.pool)
            pool_health_task = asyncio.create_task(pool_health.auto_health_check())
            app.state.pool_health = pool_health
            logger.info("[LIFESPAN] Connection pool health monitor started")

        # ModelRouter init removed in #199 Phase 2 — the singleton was
        # initialized here only so seed_spend_from_db could log a one-line
        # snapshot of month-to-date cloud spend at startup. Nothing read
        # the resulting in-memory counter (callers query cost_aggregation_
        # service or cost_guard directly, both of which hit cost_logs
        # fresh on every call). Audit confirmed zero production readers.

        # Atom registry — Phase 2 of dynamic-pipeline-composition.
        # Walks ``modules.content.atoms`` collecting ATOM_META declarations,
        # then writes them through to ``pipeline_atoms`` so the
        # architect-LLM (and operator dashboards) can query the live
        # block inventory by SQL. Best-effort — DB sync is non-fatal
        # because the in-process registry is the source of truth.
        if _deployment_mode == "worker" and db_service and getattr(db_service, "pool", None):
            try:
                from poindexter.services import atom_registry
                atom_registry.discover()
                synced = await atom_registry.sync_to_db(db_service.pool)
                logger.info(
                    "[LIFESPAN] atom_registry: %d atom(s) discovered, %d synced to DB",
                    len(atom_registry.list_atoms()), synced,
                )
            except Exception as e:
                logger.warning(
                    "[LIFESPAN] atom_registry boot failed (non-critical): %s", e,
                    exc_info=True,
                )

        # Plugin scheduler — apscheduler + entry_point + core-sample Jobs.
        # Runs housekeeping (sync_page_views, db_backup, render_prometheus_rules, ...)
        # on schedules declared by the Job class; PluginConfig in app_settings
        # overrides per install. Worker mode only — coordinator has no pool
        # it owns (reads cloud DB read-only).
        app.state.plugin_scheduler = None
        if _deployment_mode == "worker" and db_service and getattr(db_service, "pool", None):
            try:
                from poindexter.plugins.registry import get_core_samples, get_jobs
                from poindexter.plugins.scheduler import PluginScheduler

                scheduler = PluginScheduler(db_service.pool, site_config=_site_cfg)
                # entry_point-discovered jobs (third-party installs) + core
                # samples loaded imperatively (see registry.get_core_samples).
                jobs = list(get_jobs()) + list(get_core_samples().get("jobs", []))
                # Deduplicate by name — a core sample that also ships as an
                # entry_point shouldn't register twice.
                seen: set[str] = set()
                unique_jobs = []
                for job in jobs:
                    if job.name in seen:
                        continue
                    seen.add(job.name)
                    unique_jobs.append(job)
                accepted = await scheduler.register_all(unique_jobs)
                scheduler.start()
                app.state.plugin_scheduler = scheduler
                logger.info(
                    "[LIFESPAN] PluginScheduler started with %d jobs: %s",
                    len(accepted), accepted,
                )
            except Exception as e:
                logger.warning(
                    "[LIFESPAN] PluginScheduler failed (non-critical): %s", e,
                    exc_info=True,
                )

        # Module v1 Phase 4 lifecycle (Glad-Labs/poindexter#490) —
        # `register_routes` is already wired at module-load time inside
        # `register_all_routes` (see utils/route_registration.py). The
        # other three lifecycle methods (`register_cli`,
        # `register_dashboards`, `register_probes`) ship as safe no-ops
        # today: the worker process owns none of the three host
        # subsystems they target (CLI subparser lives in the
        # `poindexter` command, Grafana is its own container, brain is
        # a separate daemon). We call them anyway so:
        #   1) Modules can be wired up incrementally without revisiting
        #      this file every time a new subsystem becomes hosted.
        #   2) The Protocol contract is exercised end-to-end at boot —
        #      a misnamed method on a module surfaces here, not the
        #      first time someone tries to wire it later.
        # Per ``feedback_no_silent_defaults`` each call is logged and
        # failures are caught + logged loudly rather than silently
        # swallowed. The module stubs accept ``None`` (each method's
        # body is just ``del arg``), so a `None` is the canonical
        # "subsystem not present" sentinel.
        try:
            from poindexter.plugins.probe_registry import BrainProbeRegistry
            from poindexter.plugins.registry import get_modules as _get_modules

            _modules_for_lifecycle = _get_modules()
            # Shared registry — every module's ``register_probes`` writes
            # into the same instance so ``/api/modules/probes`` can return
            # the complete worker-wide view. Stashed on ``app.state`` so
            # request handlers + the brain daemon's HTTP poller can read
            # it. The registry is conceptually immutable after lifespan
            # completes (no production code mutates it post-startup).
            brain_probe_registry = BrainProbeRegistry()
            app.state.brain_probe_registry = brain_probe_registry
            if _modules_for_lifecycle:
                logger.info(
                    "[LIFESPAN] Module v1: invoking lifecycle hooks "
                    "for %d module(s)",
                    len(_modules_for_lifecycle),
                )
                for _mod in _modules_for_lifecycle:
                    _mod_name = "<unknown>"
                    try:
                        _mod_name = _mod.manifest().name
                    except Exception:
                        # Already validated by get_modules(), but be
                        # defensive — we don't want a manifest read to
                        # break the iteration.
                        pass
                    # CLI subparser — worker process has none; pass None
                    # so the module's del-arg stub accepts it.
                    try:
                        _mod.register_cli(None)
                    except Exception as _cli_err:
                        logger.warning(
                            "[LIFESPAN] Module v1: %s.register_cli "
                            "failed: %s",
                            _mod_name, _cli_err, exc_info=True,
                        )
                    # Grafana panels — handler is its own container.
                    try:
                        _mod.register_dashboards(None)
                    except Exception as _dash_err:
                        logger.warning(
                            "[LIFESPAN] Module v1: %s.register_dashboards "
                            "failed: %s",
                            _mod_name, _dash_err, exc_info=True,
                        )
                    # Brain probes — hand the shared registry so the
                    # module can contribute zero or more probes. A
                    # module that doesn't contribute probes still gets
                    # called; the no-op stub just ignores the argument.
                    try:
                        _mod.register_probes(brain_probe_registry)
                    except Exception as _probe_err:
                        logger.warning(
                            "[LIFESPAN] Module v1: %s.register_probes "
                            "failed: %s",
                            _mod_name, _probe_err, exc_info=True,
                        )
                    logger.info(
                        "[LIFESPAN] Module v1: %s lifecycle hooks "
                        "complete (cli/dashboards/probes)",
                        _mod_name,
                    )
                logger.info(
                    "[LIFESPAN] Module v1: %d brain probe(s) registered: %s",
                    len(brain_probe_registry),
                    [p.fqid for p in brain_probe_registry.probes()] or "(none)",
                )
        except Exception as e:
            logger.warning(
                "[LIFESPAN] Module v1 lifecycle iteration failed "
                "(non-critical): %s",
                e, exc_info=True,
            )

        # Seam 1 Wave 3b — construct the kernel Platform handle and bind a
        # capability-scoped view of it to each discovered module
        # (Glad-Labs/poindexter#667). This is the first time the handle (built
        # + tested across Waves 0-3a) is constructed from live services and
        # reaches the modules. It is *additive*: every module declares zero
        # capabilities today, so each receives an empty handle and keeps its
        # existing kernel access untouched until Wave 3c migrates them onto the
        # handle one capability at a time.
        #
        # Unlike the lifecycle hooks above (catch-and-continue, non-fatal),
        # platform wiring is FAIL-LOUD: a module declaring a capability the
        # kernel cannot supply is a real mis-wiring that must block boot, not
        # silently degrade (no-silent-defaults). The re-raise propagates to the
        # lifespan's outer handler (logged as a critical startup failure).
        try:
            from poindexter.plugins.kernel_platform import build_kernel_platform
            from poindexter.plugins.platform import bind_platform_to_modules
            from poindexter.plugins.registry import get_modules as _get_modules_for_platform
            from poindexter.services.audit_log import get_audit_logger
            from poindexter.services.llm_providers.dispatcher import dispatch_complete

            _audit_logger = get_audit_logger()
            if _audit_logger is None:
                raise RuntimeError(
                    "the kernel AuditLogger is not initialised — it must come "
                    "up with the database service before the Platform handle is "
                    "constructed."
                )
            _kernel_platform = build_kernel_platform(
                site_config=_site_cfg,
                pool=services["database"].pool,
                dispatch=dispatch_complete,
                audit_logger=_audit_logger,
            )
            app.state.kernel_platform = _kernel_platform
            _bound_count = bind_platform_to_modules(
                _get_modules_for_platform(), _kernel_platform
            )
            logger.info(
                "[LIFESPAN] Seam 1: Platform handle constructed + bound to "
                "%d module(s)",
                _bound_count,
            )
        except Exception as e:
            logger.error(
                "[LIFESPAN] Seam 1 platform wiring failed — aborting boot "
                "(fail-loud): %s",
                e, exc_info=True,
            )
            raise

        # Cross-encoder warmup (#210 Phase C). Pre-load the rerank
        # model at boot so the first query that hits hybrid+rerank
        # doesn't pay the 3-5s lazy-load latency. Skipped silently
        # when ``rag_rerank_enabled`` is off.
        try:
            _site_cfg_for_warm = _site_cfg
            _rerank_on = bool(
                _site_cfg_for_warm and _site_cfg_for_warm.get_bool(
                    "rag_rerank_enabled", False,
                )
            )
            if _rerank_on:
                # In a thread, not only a task: uvicorn opens the port when
                # the event loop is free, so a blocking load here keeps the
                # API down until it ends. ~5 s with the weights on disk; on
                # 2026-12-24 a rebuilt container had to download them over a
                # slow link and refused connections for minutes.
                async def _warm_reranker():
                    try:
                        from poindexter.services.rag_engine import (
                            _RERANKER_CACHE,
                            _build_rerank_retriever_class,
                        )
                        cls = _build_rerank_retriever_class()
                        # Synthesize a stub inner retriever so we can
                        # construct + warm the model without running a
                        # real query path.
                        class _NullInner:
                            async def _aretrieve(self, _qb):
                                return []
                        inst = cls(inner=_NullInner(), top_k=1, site_config=_site_cfg_for_warm)
                        await asyncio.to_thread(inst._get_model)
                        logger.info(
                            "[LIFESPAN] Cross-encoder reranker warmed: %s",
                            list(_RERANKER_CACHE.keys()),
                        )
                    except Exception as warm_err:
                        logger.warning(
                            "[LIFESPAN] Cross-encoder warmup failed (non-critical): %s",
                            warm_err,
                        )
                warm_task = asyncio.create_task(_warm_reranker())
                _LIFESPAN_TASKS.add(warm_task)
                warm_task.add_done_callback(_LIFESPAN_TASKS.discard)
        except Exception as e:
            logger.warning("[LIFESPAN] reranker warmup dispatch failed: %s", e)

        logger.info("[OK] Lifespan: Yielding control to FastAPI application. ..")
        try:
            logger.info("[OK] Application is now running")
        except UnicodeEncodeError:
            logger.info("[OK] Application is now running")

        yield  # Application runs here

    except Exception as e:
        logger.error(f"Critical startup failure: {e!s}", exc_info=True)
        try:
            logger.error(f"[ERROR] EXCEPTION IN LIFESPAN: {e!s}", exc_info=True)
        except UnicodeEncodeError:
            logger.error(f"[ERROR] EXCEPTION IN LIFESPAN: {e!s}", exc_info=True)
        app.state.startup_error = str(e)
        app.state.startup_complete = True
        raise

    finally:
        try:
            logger.info("[STOP] Shutting down application")
        except UnicodeEncodeError:
            logger.info("[STOP] Shutting down application")
        if scheduled_publisher_task is not None:
            scheduled_publisher_task.cancel()
            with suppress(asyncio.CancelledError):
                await scheduled_publisher_task
        if pool_health_task is not None:
            pool_health_task.cancel()
            with suppress(asyncio.CancelledError):
                await pool_health_task
        # Stop PluginScheduler before shutting the pool down — the scheduler
        # will try to run DB queries on the way out otherwise.
        if getattr(app.state, "plugin_scheduler", None) is not None:
            try:
                await app.state.plugin_scheduler.shutdown(wait=False)
                logger.info("[STOP] PluginScheduler stopped")
            except Exception as e:
                logger.error(f"[STOP] Error stopping PluginScheduler: {e}", exc_info=True)
        # Stop worker service if running in worker mode
        if hasattr(app.state, "worker_service"):
            try:
                await app.state.worker_service.stop()
                logger.info("[STOP] Worker service stopped")
            except Exception as e:
                logger.error(f"[STOP] Error stopping worker service: {e}", exc_info=True)
        # Stop webhook delivery service if running in coordinator mode
        if hasattr(app.state, "webhook_service"):
            try:
                await app.state.webhook_service.stop()
                logger.info("[STOP] Webhook delivery service stopped")
            except Exception as e:
                logger.error(f"[STOP] Error stopping webhook delivery: {e}", exc_info=True)

        # Close the GPUScheduler's shared httpx client so we don't leak
        # the underlying connection pool at process shutdown.
        try:
            from poindexter.services.gpu_scheduler import gpu as _gpu
            await _gpu.aclose()
        except Exception as e:
            logger.error(f"[STOP] Error closing gpu_scheduler httpx client: {e}", exc_info=True)

        # Same for the revalidation service's shared client (one TLS
        # session reused across all publish-time /api/revalidate calls).
        try:
            from poindexter.services import revalidation_service as _revalidation
            await _revalidation.aclose()
        except Exception as e:
            logger.error(
                f"[STOP] Error closing revalidation_service httpx client: {e}",
                exc_info=True,
            )

        # NOTE: URLValidator no longer has a process-wide singleton to
        # close at shutdown. As of the #272 SiteConfig DI migration the
        # ``url_validation`` pipeline stage builds a short-lived
        # ``URLValidator(site_config=...)`` per run (caller-bridge from
        # the context SiteConfig); each instance's httpx client is
        # released when the instance is GC'd at the end of the stage.

        # Close the process-wide shared httpx client last — every
        # migrated caller stops dereferencing it via the
        # ``set_http_client(None)`` fan-out, then we close the pool.
        try:
            from poindexter.services.http_client import wire_http_client_modules
            wire_http_client_modules(None)
            shared_client = getattr(app.state, "http_client", None)
            if shared_client is not None:
                await shared_client.aclose()
                logger.info("[STOP] Shared httpx.AsyncClient closed")
        except Exception as e:
            logger.error(
                f"[STOP] Error closing shared httpx client: {e}",
                exc_info=True,
            )

        await startup_manager.shutdown()


_deployment_mode = os.getenv("DEPLOYMENT_MODE", "coordinator")
_is_production = config.environment == "production"

# Phase H step 5 (GH#95): construct a fresh SiteConfig instance locally.
# Pre-lifespan reads come from env/defaults; in the lifespan, StartupManager
# loads DB values into this same instance right after migrations, and it is
# then handed to ``build_container(pool, site_config=_site_cfg)`` so it
# becomes ``app.state.container.site_config`` — the seam routes reach via DI.
from poindexter.services.site_config import SiteConfig  # noqa: E402

_site_cfg = SiteConfig()

_site_name = _site_cfg.get("site_name", "AI Content Pipeline")

app = FastAPI(
    title=f"{_site_name} ({_deployment_mode})",
    description=f"""
## AI-powered content pipeline and business co-founder

**Deployment mode: `{_deployment_mode}`** — {"always-on lightweight coordinator (cloud)" if _deployment_mode == "coordinator" else "heavy-compute worker (local PC)"}

This system provides autonomous agents and intelligent orchestration
for complete business operations including:
- **Task Planning & Execution**: Intelligent task decomposition and multi-agent execution
- **Content Generation**: AI-powered content creation with quality evaluation and multi-channel publishing
- **Business Intelligence**: Market analysis, trend detection, and strategic recommendations
- **CMS & Media Management**: Content management, featured image generation, and media organization
- **Social Media Integration**: Multi-platform content distribution and engagement tracking
- **Workflow Orchestration**: Complex business process automation with persistence and monitoring
- **Model Management**: Unified LLM access across Ollama, HuggingFace, OpenAI, Anthropic, and Google

### Quick Links
- **Documentation**: [Poindexter on GitHub](https://github.com/Glad-Labs/poindexter#readme)
- **API Base URL**: http://localhost:8002

### Authentication
Send `Authorization: Bearer <access token>`. Get a token from `POST /token`
with a registered OAuth client (`poindexter auth migrate-cli`).
""",
    version=config.app_version,
    lifespan=lifespan,
    contact={
        "name": f"{_site_name} Support",
        "email": _site_cfg.get("support_email", "support@example.com"),
        "url": _site_cfg.get("site_url", "https://localhost:3000"),
    },
    license_info={"name": "Apache-2.0", "url": "https://www.apache.org/licenses/LICENSE-2.0"},
    openapi_url=None if _is_production else "/api/openapi.json",
    docs_url=None if _is_production else "/api/docs",
    redoc_url=None if _is_production else "/api/redoc",
    swagger_ui_parameters={"defaultModelsExpandDepth": 1},
)

# poindexter#745: in production ``openapi_url=None`` keeps the spec from being
# anonymously enumerable, but the machine-readable catalog must stay reachable
# to authenticated API/LLM consumers (per the API-response-contracts ADR). Add
# an auth-gated ``GET /api/openapi.json`` (no-op outside production, where the
# built-in public route above already serves it).
register_authed_openapi(app, is_production=_is_production)

# Initialize OpenTelemetry tracing FIRST — once any later code path
# finalises the middleware stack, FastAPIInstrumentor.instrument_app
# fails with "Cannot add middleware after an application has started".
# Hooking OTel up here keeps the stack mutable when the instrumenter
# wraps it.
setup_telemetry(app, _site_cfg)

# Initialize Pyroscope continuous profiling (opt-in via
# app_settings.enable_pyroscope). LGTM+P stack, GH #75.
#
# Module-level call only sees env defaults — the canonical wiring runs
# in lifespan once _site_cfg is loaded (Glad-Labs/poindexter#406).
# Kept here only so the agent can configure pre-lifespan if the
# environment already has enable_pyroscope=true; otherwise the lifespan
# pass overrides with the DB-loaded values.
try:
    from poindexter.services.profiling import setup_pyroscope
    setup_pyroscope(
        service_name="poindexter-worker", site_config=_site_cfg,
    )
except Exception as _e:
    logger.debug(f"[PYROSCOPE] setup skipped: {_e}")

# ===== EXCEPTION HANDLERS =====
# Register all exception handlers (centralized in utils.exception_handlers)
register_exception_handlers(app)

# ===== ERROR TRACKING: SENTRY INTEGRATION =====
# Captures exceptions, performance metrics, and error tracking.
# main.py still reads the module singleton at module-import time (pending
# its own Phase H migration); pass it through so sentry_integration no
# longer imports it at module scope.
try:
    setup_sentry(app, _site_cfg, service_name="poindexter-worker")
except Exception as _e:
    logger.warning("[MODULE] sentry module-level init failed: %s", _e)

# ===== MIDDLEWARE CONFIGURATION =====
# Register all middleware (centralized in utils.middleware_config). Uses
# main.py's local _site_cfg — the same instance the lifespan's
# StartupManager loads from app_settings and build_container shares as
# `app.state.container.site_config`.
middleware_config = MiddlewareConfig()
middleware_config.register_all_middleware(app, site_config=_site_cfg)

# ===== INTEGRATIONS FRAMEWORK HANDLER LOAD =====
# Must run before route registration so the catch-all webhooks_router has
# every handler available when the first request lands.
from poindexter.services.integrations.handlers import load_all as _load_integration_handlers

_load_integration_handlers()

# ===== ROUTE REGISTRATION =====
# Register API routes based on deployment mode (coordinator or worker)
logger.info("[STARTUP] Registering routes for deployment mode: %s", _deployment_mode)
register_all_routes(app, deployment_mode=_deployment_mode)
logger.info("[STARTUP] ✅ Routes registered (mode=%s)", _deployment_mode)

# ===== OPENAPI SPEC TRUTHFULNESS OVERRIDE (poindexter#742) =====
# FastAPI auto-generates a ``422 + HTTPValidationError`` response on every
# operation that has a request body or path/query parameters. That is
# misleading here because:
#
#  1. The global ``RequestValidationError`` handler in
#     ``utils/exception_handlers.py`` converts all validation failures to
#     **400** with a ``{error_code, message, errors, request_id}`` envelope.
#
#  2. The ``422`` status code is *intentionally* repurposed by the app to
#     mean ``INVALID_STATE`` (see ``_STATUS_TO_ERROR_CODE`` in the same
#     module). A client reading the auto-generated 422 spec entry would
#     confuse the two.
#
# The override below is applied once at module load (not on every request —
# FastAPI caches the result after the first call). It:
#   * strips the auto-generated ``422`` entry from every path operation, and
#   * injects a ``400`` entry with the real validation-error envelope schema.
#
# The ``422`` entry is **not** added back anywhere: the actual INVALID_STATE
# 422s are raised via ``HTTPException(status_code=422, ...)`` and are already
# documented on the individual endpoints that can produce them. This override
# only affects the *default* validation-error documentation, not hand-authored
# response declarations.



def _patched_openapi() -> dict:
    """Return a truthful OpenAPI schema: 422 stripped, 400 documented."""
    # FastAPI lazily builds and caches the schema in app.openapi_schema the
    # first time. We must clear it before each call to avoid serving a stale
    # cached version that still contains 422 entries (the cache is populated
    # after the first get_openapi() call, so clearing it here is a no-op on
    # first invocation and ensures the patch always runs on subsequent ones).
    if app.openapi_schema:
        return app.openapi_schema  # already patched and cached — return fast

    # Build the raw schema via FastAPI's default generator.
    from fastapi.openapi.utils import get_openapi

    raw = get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        routes=app.routes,
        contact=app.contact,
        license_info=app.license_info,
    )

    # Define the real 400 validation-error response component once so we can
    # $ref it from every operation rather than inlining the full schema each
    # time (keeps the spec compact and consistent with how FastAPI handles the
    # HTTPValidationError component).
    _VALIDATION_400_SCHEMA = {
        "description": "Request validation failed",
        "content": {
            "application/json": {
                "schema": {
                    "type": "object",
                    "required": ["error_code", "message", "request_id"],
                    "properties": {
                        "error_code": {
                            "type": "string",
                            "example": "VALIDATION_ERROR",
                        },
                        "message": {"type": "string"},
                        "errors": {
                            "type": "object",
                            "additionalProperties": {"type": "string"},
                            "description": "Field-level validation errors (field path → message)",
                        },
                        "request_id": {"type": "string", "format": "uuid"},
                    },
                }
            }
        },
    }

    # Walk every path operation and swap 422 → 400.
    for _path_item in raw.get("paths", {}).values():
        for _op in _path_item.values():
            if not isinstance(_op, dict):
                continue
            responses = _op.get("responses", {})
            # Remove the auto-generated 422 / HTTPValidationError entry.
            responses.pop("422", None)
            # Add our truthful 400 entry (only if not already hand-authored).
            if "400" not in responses:
                responses["400"] = _VALIDATION_400_SCHEMA

    app.openapi_schema = raw
    return app.openapi_schema


# Only patch when the OpenAPI endpoint is actually enabled (it's disabled in
# production via ``openapi_url=None``).
if not _is_production:
    app.openapi = _patched_openapi  # type: ignore[method-assign]

# ===== OPERATOR CONSOLE (static SPA — Pro-tier overlay) =====
# Mounted after API routes so it never shadows /api/... paths.
# html=True serves index.html for bare /console/ requests.
# Not behind verify_api_token — the page loads freely; its /api/... calls carry the bearer token.
# Presence-based: the console/ dir is a Pro-tier overlay stripped from the public
# OSS mirror (scripts/sync-to-github.sh), so the mount is skipped — not crashed —
# when the directory is absent. See utils/operator_console.py.
from poindexter.utils.operator_console import mount_operator_console  # noqa: E402

mount_operator_console(app)

# ===== LOCAL SITE (storage_provider=local) =====
# Serves the local storage folder plus a small viewer at /site/, so a fresh
# install can read its published posts with no bucket and no account. Mounted
# unconditionally (after the API routes, like the console); the app checks
# storage_provider on each request and 404s when it isn't "local". Public by
# design, like the bucket it stands in for. See utils/local_site_mount.py.
from poindexter.utils.local_site_mount import mount_local_site  # noqa: E402

mount_local_site(app)

# ===== UNIFIED HEALTH CHECK ENDPOINT =====
# Consolidated from: /api/health, /status, /metrics/health, and route-specific health endpoints


@app.get("/api/health")
async def api_health():
    """
    Unified health check endpoint for cloud deployment and load balancers.

    Returns comprehensive status of all critical services:
    - Startup status (starting/degraded/healthy)
    - Database connectivity and health
    - Orchestrator initialization and status
    - LLM providers availability
    - Timestamp for monitoring systems

    Used by: Cloud load balancers, monitoring systems, external health checks
    Authentication: Not required (critical for load balancers)
    """
    try:
        # Build comprehensive health response
        health_data: dict[str, Any] = {
            "status": "healthy",
            "service": "poindexter",
            "version": config.app_version,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "components": {},
        }

        # Check startup status
        startup_error = getattr(app.state, "startup_error", None)
        startup_complete = getattr(app.state, "startup_complete", False)

        if startup_error:
            health_data["status"] = "degraded"
            health_data["startup_error"] = startup_error
            health_data["startup_complete"] = startup_complete
            logger.warning(f"Health check returning degraded status: {startup_error}")
        elif not startup_complete:
            health_data["status"] = "starting"
            health_data["startup_complete"] = False

        # Include database status if available
        database_service = getattr(app.state, "database", None)
        if database_service:
            try:
                db_health = await database_service.health_check()
                health_data["components"]["database"] = db_health.get("status", "unknown")
            except Exception as e:
                logger.warning(
                    "Database health check failed in /api/health: %s", str(e), exc_info=True
                )
                health_data["components"]["database"] = "degraded"
        else:
            health_data["components"]["database"] = "unavailable"

        # Connection pool stats (#140)
        pool_health: ConnectionPoolHealth | None = getattr(app.state, "pool_health", None)
        if database_service and getattr(database_service, "pool", None):
            pool = database_service.pool
            pool_stats = {
                "size": pool.get_size(),
                "idle": pool.get_idle_size(),
                "min_size": pool.get_min_size(),
                "max_size": pool.get_max_size(),
            }
            health_data["components"]["connection_pool"] = pool_stats
            # Flag degraded if pool health monitor reports issues
            if pool_health and pool_health.is_pool_degraded():
                if health_data["status"] == "healthy":
                    health_data["status"] = "degraded"
                health_data["components"]["connection_pool"]["degraded"] = True
            if pool_health and pool_health.is_pool_critical():
                health_data["components"]["connection_pool"]["critical"] = True

        # Task queue depth + dispatcher hint. Glad-Labs/poindexter#410
        # Stage 4 (2026-05-16) deleted the in-process polling daemon;
        # task dispatch lives in the Prefect server at :4200, so we no
        # longer report a ``running`` field for the worker. The
        # ``task_executor`` key name is retained for backwards compat
        # with the voice agent's status probe — ``running`` is replaced
        # by ``dispatcher='prefect'`` so consumers can detect the
        # cutover without breaking.
        try:
            pending_count = 0
            in_progress_count = 0
            if database_service:
                try:
                    task_counts = await database_service.tasks.get_task_counts()
                    pending_count = getattr(task_counts, "pending", 0)
                    in_progress_count = getattr(task_counts, "in_progress", 0)
                except Exception as e:
                    logger.warning(
                        "[health] task_counts DB read failed (queue-depth "
                        "metrics will read as 0): %s", e,
                    )
            # Run outcomes over a trailing window. These three counters were
            # hardcoded to 0 from the Prefect cutover (2026-05-16) until
            # 2026-12-22, which left the brain's critical worker_error_rate
            # probe, `poindexter costs` and the MCP status line reading
            # "nothing processed" whatever the pipeline did. None means the
            # count could not be read; it is never reported as zero.
            window_hours = _site_cfg.get_int("worker_error_rate_window_hours", 24)
            finished: int | None = None
            failed: int | None = None
            if database_service:
                try:
                    finished, failed = await database_service.tasks.get_run_outcome_counts(
                        window_hours
                    )
                except Exception as e:
                    logger.warning(
                        "[health] run-outcome DB read failed (reported as "
                        "unknown, not zero): %s", e,
                    )
            health_data["components"]["task_executor"] = {
                "dispatcher": "prefect",
                "running": True,  # Prefect deployment is the source of truth
                "pending_task_count": pending_count,
                "in_progress_count": in_progress_count,
                "window_hours": window_hours,
                "total_processed": finished,
                "success_count": None if finished is None or failed is None else finished - failed,
                "error_count": failed,
            }
        except Exception as e:
            logger.warning("Task queue health check failed: %s", str(e), exc_info=True)
            health_data["components"]["task_executor"] = "unavailable"

        # Migration drift surface. Brain's ``migration_drift_probe`` reads
        # this block to detect "worker shipped a new migration file but
        # the runner hasn't applied it". Before this was wired (today),
        # the block was missing from the response entirely — every probe
        # cycle emitted ``probe.migration_drift_unknown`` audit events
        # that the brain's triage LLM then mistook for evidence of an
        # "outdated worker build" on every unrelated incident. Three
        # confirmed misdiagnoses in 48h (2026-05-19 + two on 2026-05-20)
        # all leaned on those fake-evidence rows. See
        # ``feedback_verify_brain_triage_before_acting``.
        try:
            from poindexter.services.migrations import get_migration_status

            pool = getattr(database_service, "pool", None) if database_service else None
            health_data["components"]["migrations"] = await get_migration_status(pool)
        except Exception as e:
            logger.warning(
                "Migrations health probe failed: %s", str(e), exc_info=True,
            )
            health_data["components"]["migrations"] = {
                # /api/health is unauthenticated: the type is enough for a monitor, the
                # message stays in the log line above (CodeQL py/stack-trace-exposure #224).
                "error": type(e).__name__,
            }

        # LLM resilience layer (GH#192, generalized from GH#153) —
        # surface circuit state and in-flight call count for every
        # registered LLM provider's resilience manager. Visible in the
        # Grafana ops dashboard that scrapes this endpoint.
        #
        # The shape is now ``components.llm_resilience.<provider>``
        # (e.g. ``components.llm_resilience.ollama``,
        # ``...anthropic``, ``...openai_compat``, ``...gemini``).
        # Each provider's manager registers itself on construction with
        # ``ResilienceRegistry``; the health endpoint walks the registry
        # so adding a provider doesn't need a code change here.
        #
        # Backwards compat: the old top-level ``components.ollama_resilience``
        # key is preserved for one release so dashboards / alerts that
        # parse the old shape keep working — it points at the same
        # snapshot data that lives under ``components.llm_resilience.ollama``.
        try:
            from poindexter.plugins.llm_resilience import ResilienceRegistry
            from poindexter.services.ollama_resilience import get_default_manager

            site_cfg = getattr(getattr(app.state, "container", None), "site_config", None)
            # Ensure the Ollama default manager is registered even when
            # nobody has constructed an OllamaClient yet (warm start
            # path). Calling get_default_manager wires the registration.
            try:
                get_default_manager(site_config=site_cfg)
            except Exception as e:  # pragma: no cover — defensive
                logger.debug(
                    "[health] could not warm Ollama default manager: %s", e,
                )

            per_provider = ResilienceRegistry.snapshot_all()
            health_data["components"]["llm_resilience"] = per_provider

            # Degrade overall status if any provider's breaker is open.
            for provider_name, snapshot in per_provider.items():
                if snapshot.get("state") == "open":
                    if health_data["status"] == "healthy":
                        health_data["status"] = "degraded"
                    snapshot["degraded_reason"] = "circuit_breaker_open"
                    snapshot.setdefault("provider", provider_name)

            # Legacy alias — keep ``components.ollama_resilience`` for
            # one release so existing alert rules / dashboards survive
            # the rename. Drop in a follow-up once consumers migrate.
            ollama_snapshot = per_provider.get("ollama")
            if ollama_snapshot is not None:
                health_data["components"]["ollama_resilience"] = ollama_snapshot
        except Exception as e:
            logger.warning(
                "LLM resilience health probe failed: %s", e, exc_info=True,
            )
            health_data["components"]["llm_resilience"] = {
                "status": "error",
                "reason": "status probe failed",
                # message in the log line above; /api/health is unauthenticated (CodeQL #224)
                "error_type": type(e).__name__,
            }

        # GPU scheduler status (gaming detection).
        # Any failure here used to be swallowed silently — leaving the
        # gpu key absent from the response. A monitor/alert that
        # depended on `components.gpu` would then never fire on a real
        # GPU outage. Record the failure as an explicit error state
        # instead so the health endpoint stays the source of truth.
        try:
            from poindexter.services.gpu_scheduler import gpu
            # This process only. Renders and content runs hold the GPU from other
            # containers; GET /api/gpu/queue shows every holder.
            health_data["components"]["gpu"] = {"scope": "worker_process", **gpu.status}
        except Exception as e:
            logger.warning("GPU scheduler status probe failed: %s", e, exc_info=True)
            health_data["components"]["gpu"] = {
                "status": "error",
                # The exception text stays in the log line above: /health is
                # unauthenticated and the message can carry paths and internals
                # (CodeQL py/stack-trace-exposure #224). The type is enough here.
                "reason": "gpu scheduler status probe failed",
                "error_type": type(e).__name__,
            }

        # Return 503 when the service is unhealthy or degraded so that load
        # balancers and uptime monitors can act on the status code rather than
        # having to parse the JSON body.  "starting" keeps HTTP 200 — it is a
        # transient state during boot that should not trigger an alert.
        status_code = (
            503
            if health_data.get("status") in ("unhealthy", "degraded")
            else 200
        )
        return JSONResponse(content=health_data, status_code=status_code)
    except Exception as e:
        logger.error("Health check failed: %s", str(e), exc_info=True)
        return JSONResponse(
            content={"status": "unhealthy", "service": "poindexter", "error": "health_check_failed"},
            status_code=503,
        )


@app.get("/health")
async def health():
    """
    Quick health check endpoint (no dependencies) - for load balancers and monitoring.

    Returns: 200 OK if app is running
    Usage: External load balancers, uptime monitors, basic connectivity checks
    Performance: Instant response (doesn't check database)
    """
    return {"status": "ok", "service": "poindexter"}


# ===== PROMETHEUS METRICS ENDPOINT =====
# Phase D (GitHub #68): Prometheus exposition-format metrics at /metrics.
# Additive — the existing /api/metrics JSON endpoint below is unchanged.
# Once Alertmanager rules are in place and parallel-run confidence is high,
# the brain daemon's probe loop can start deleting functions that now have
# metric counterparts. See services/metrics_exporter.py.


@app.get("/metrics")
async def prometheus_metrics_canonical():
    """Prometheus scrape endpoint (canonical path).

    Returns exposition-format text via ``services.metrics_exporter``.
    Gitea #269 folded the legacy ``/api/prometheus`` exposer into this
    one — all 32 ``poindexter_*`` series are now served here via
    ``prometheus_client``.
    """
    from fastapi import Response

    from poindexter.services.metrics_exporter import refresh_metrics, render_exposition

    # app.state.database is the DatabaseService; its .pool is the asyncpg pool.
    db_service = getattr(app.state, "database", None)
    pool = getattr(db_service, "pool", None) if db_service else None
    # Ollama URL: read from app_settings via app.state.container if wired,
    # else fall back to the module-level _site_cfg (env/defaults only).
    sc = getattr(getattr(app.state, "container", None), "site_config", None) or _site_cfg
    try:
        ollama_url = sc.get("ollama_base_url", "http://host.docker.internal:11434")
    except Exception as e:
        # SiteConfig.get is sync and reads from in-memory cache, so this
        # path is defensive — but if it ever fires, surface it as DEBUG so
        # we know the cache is misbehaving rather than thinking the
        # operator never set ollama_base_url.
        logger.debug("[metrics] site_config.get(ollama_base_url) failed: %s", e)
        ollama_url = "http://host.docker.internal:11434"

    if pool is not None:
        try:
            # db_service passed so refresh_metrics can read the local pool
            # and content_tasks counts (Gitea #269 — metrics migrated off
            # /api/prometheus).
            await refresh_metrics(pool, ollama_url, db_service=db_service, site_config=sc)
        except Exception as e:
            # Never fail /metrics — Prometheus will alert on "endpoint down"
            # which is not what we want for a refresh hiccup.
            import logging as _logging
            _logging.getLogger(__name__).warning("/metrics refresh failed: %s", e)

    body, content_type = render_exposition()
    return Response(content=body, media_type=content_type)


# ===== METRICS ENDPOINT =====
# Consolidated from: /api/metrics, /metrics, /tasks/metrics, etc.


@app.get("/api/metrics")
async def get_metrics_endpoint(token: str = Depends(verify_api_token)):
    """
    Aggregated task and system metrics endpoint.

    Returns comprehensive metrics for the oversight dashboard:
    - Task statistics (total, completed, failed, pending)
    - Success rate percentage
    - Average execution time
    - Estimated costs

    **Returns:**
    - total_tasks: Total number of tasks created
    - completed_tasks: Successfully completed tasks
    - failed_tasks: Failed tasks
    - pending_tasks: Queued or in-progress tasks
    - success_rate: Success percentage (0-100)
    - avg_execution_time: Average task duration in seconds
    - total_cost: Estimated total cost in USD
    """
    try:
        database_service = getattr(app.state, "database", None)
        if not database_service:
            raise HTTPException(status_code=503, detail="metrics_unavailable")
        metrics = await database_service.get_metrics()
        return metrics
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Metrics retrieval failed: %s", str(e), exc_info=True)
        raise HTTPException(status_code=503, detail="metrics_unavailable") from e


# NOTE: The legacy /api/prometheus hand-built exposition endpoint was
# removed in Gitea #269. All of its 15 metrics are now served from
# /metrics via services/metrics_exporter.py with the same metric + label
# names. Grafana queries pointing at the legacy endpoint continue to
# work unchanged; the poindexter-worker-legacy scrape job should be
# removed in lockstep with this commit.


class CommandRequest(BaseModel):
    """Request model for processing a command.

    Attributes
    ----------
    command: The command string to be processed by the orchestrator.
    context: Optional context dictionary that can influence command execution.
    """

    command: str
    context: dict[str, Any] | None = None

    @field_validator("command")
    @classmethod
    def _command_must_not_be_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("command must be a non-empty string")
        return v


class CommandResponse(BaseModel):
    """Response model for the result of a command.

    Attributes
    ----------
    response: Human-readable response from the orchestrator.
    task_id: Optional identifier of a background task created by the command.
    metadata: Optional dictionary containing additional data returned by the orchestrator.
    """

    response: str
    task_id: str | None = None
    metadata: dict[str, Any] | None = None


@app.post("/command", response_model=CommandResponse)
async def process_command(
    request: Request,
    command: CommandRequest,
    background_tasks: BackgroundTasks,
    token: str = Depends(verify_api_token),
):
    """
    Processes a command sent to the Co-Founder agent.

    This endpoint receives a command, delegates it to the orchestrator logic,
    and returns the result. Can optionally execute tasks in the background.
    """
    try:
        logger.info(f"Received command: {command.command}")

        orchestrator = getattr(request.app.state, "orchestrator", None)
        if orchestrator is None:
            raise HTTPException(status_code=503, detail="Orchestrator not initialized")

        # Execute the command asynchronously
        response = await orchestrator.process_command_async(command.command, command.context)

        return CommandResponse(
            response=response.get("response", "Command processed"),
            task_id=response.get("task_id"),
            metadata=response.get("metadata"),
        )
    except HTTPException:
        # Preserve the deliberate 503 (orchestrator not initialized) and any
        # other intentional HTTP status — the broad handler below would
        # otherwise collapse it into a generic 500 (poindexter#741).
        raise
    except Exception as e:
        logger.error(
            f"Error processing command: {e!s} | command={command.command}", exc_info=True
        )
        raise HTTPException(status_code=500, detail="An internal error occurred") from e


@app.get("/")
async def root():
    """
    Root endpoint to confirm the server is running.
    """
    return {
        "message": "Poindexter is running",
        "service": "poindexter",
        "version": config.app_version,
        "database_enabled": hasattr(app.state, "database") and app.state.database is not None,
    }


@app.head("/")
async def root_head() -> Response:
    """
    HEAD / for uptime probes (uptime-kuma, docker host).

    Returns 200 with no body so probes don't fall back to GET and the
    405-then-200 noise stops polluting Loki + GlitchTip. See poindexter#396.
    """
    return Response(status_code=200)


if __name__ == "__main__":
    # Watch the entire src directory for changes to support agent development
    # NOTE: Use 'python -m uvicorn main:app --reload' instead of 'python main.py'
    # This file is imported by uvicorn when using the module syntax, so running
    # uvicorn.run() here creates nested server conflicts.
    logger.error("ERROR: Do not run 'python main.py' directly.")
    logger.error("Instead, use:")
    logger.error("  python -m uvicorn main:app --reload --host 0.0.0.0 --port 8002")
    sys.exit(1)
