"""Shared fixtures for all unit tests.

Two layers of isolation:

1. **site_config seed** — the legacy behavior of this file. Populates
   brand-identity keys so tests that call ``site_config.require("...")``
   don't blow up on a missing-key error.

2. **Autouse isolation fixtures** (Gitea #241) — reset module-level
   singletons + restore ``os.environ`` between every test. Fixes the
   test-ordering pollution that showed up as 85 failures + 13 errors
   in full-suite runs where every failing test passes in isolation.

Why the isolation fixtures are necessary:

- ``services/content_task_store.py`` holds a module-level
  ``_content_task_store`` singleton.
- ``services/text_utils.py`` holds a module-level ``_slug_cache`` set
  updated by the content-generation stage.
- ``services/image_style_rotation.py`` holds a module-level deque of
  recently-picked featured-image styles.
- ``plugins/registry.py`` caches entry-point discovery via lru_cache.
- Several test modules set ``os.environ`` values (``DATABASE_URL``,
  ``PEXELS_API_KEY``, etc.) that leak into every subsequent test.
- ``logging``'s root level is process-wide, and ``poindexter.cli.pipeline``
  lowers it to WARNING on every ``pipeline`` subcommand — which is correct for
  a CLI and silently disarms any later test asserting on an INFO record.
- ``poindexter.brain.operator_notifier`` appends every alert to the real
  ``~/.poindexter/alerts.log`` and, when Telegram/Discord credentials happen
  to be set in the process env, sends a real page. A fail-loud startup path
  or a probe's default ``notify_fn`` reaches it without asking — see
  ``_isolate_operator_notifier`` below.

Long-term fix (tracked separately): move each singleton to
FastAPI-Depends-injected factory so tests pass explicit instances.
For now the fixtures reset the shared state between tests.
"""

from __future__ import annotations

import os
import secrets
import sys
from pathlib import Path
from unittest.mock import _patch_dict
from urllib.parse import urlparse, urlunparse

from tests.unit._log_isolation import root_log_level_restored

# ``import litellm`` fetches its model-cost map from raw.githubusercontent.com
# AT IMPORT TIME unless this is set (litellm reads the env var during module
# init, so it must be set before the first import anywhere in the process).
# Full-suite runs got lucky — collection-time import chains pulled litellm in
# before the egress guard patched sockets — but any subset run whose first
# ``import litellm`` happens inside a test tripped the guard with a
# ``raw.githubusercontent.com:443`` offender (surfaced by the 2026-08-25
# cold-load-guard tests). The bundled local map is what unit tests should be
# priced against anyway; setdefault so an operator override still wins.
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")

# Langfuse span export is OFF for the unit tier. An ``@observe`` call
# (poindexter.services.langfuse_shim) builds a Langfuse client from the
# LANGFUSE_* env vars, and with a key present it starts an OTLP
# BatchSpanProcessor aimed at ``{LANGFUSE_HOST}/api/public/otel/v1/traces``:
# the live Langfuse on :3010 when the suite runs on the operator box. The
# processor exports on its own timer, so a 2026-09-25 harvest blamed whichever
# test was running (five different files), and an export during a baselined
# test, or in the flush at interpreter exit after the egress guard is unpatched,
# reached the real server. The SDK checks this switch in ``Langfuse.__init__``,
# so no processor or exporter is built however a client is made. SiteConfig
# falls back to the env var, so ``langfuse_tracing_enabled`` reads false for a
# test SiteConfig without that row, and configure_langfuse_callback registers
# no litellm exporter. Assigned, not setdefault: the worker containers set it
# "true" beside real keys, so an inherited value would re-arm export exactly
# where the credentials work. A test that exercises an exporter flips it with
# monkeypatch and injects its own.
os.environ["LANGFUSE_TRACING_ENABLED"] = "false"

# ---------------------------------------------------------------------------
# Repo-root discovery (poindexter#722)
# ---------------------------------------------------------------------------
# Walk up from any starting file until we find a directory that contains
# both pyproject.toml and src/ — that is the repo root.  This avoids the
# brittle ``parents[5]`` index which breaks in containers and worktrees
# where the bind-mount depth differs from the checkout depth.


def find_repo_root(start: Path = Path(__file__)) -> Path:
    """Return the repo root containing ``pyproject.toml`` and ``src/``.

    Walks upward from *start* (a file or directory) until a candidate
    directory passes both checks.  Raises ``RuntimeError`` if nothing
    matches.
    """
    anchor = start.resolve()
    candidates = [anchor] if anchor.is_dir() else [anchor.parent]
    candidates.extend(anchor.parents)
    for candidate in candidates:
        if (candidate / "pyproject.toml").exists() and (candidate / "src").exists():
            return candidate
    raise RuntimeError(
        f"repo root not found walking up from {start!r}; "
        "expected a directory containing both pyproject.toml and src/"
    )

# Glad-Labs/poindexter#410 follow-up. ``services.flows.content_generation``
# is the Prefect flow that owns dispatch (the legacy
# ``services.task_executor`` polling daemon was deleted in Stage 4,
# 2026-05-16). The flow module's ``@flow`` / ``@task`` decorators trigger
# Prefect's ephemeral-server fallback when ``PREFECT_API_URL`` is unset —
# a uvicorn subprocess on a random port whose ``GlobalEventLoopThread``
# never drains at pytest teardown, hanging the whole ``services
# (forked)`` step in CI for the full 30-minute workflow timeout. Setting
# these env vars at the top of the unit-tier conftest (before *any*
# services import) blocks the ephemeral fallback for every unit test.
# Tests that genuinely need a Prefect API still get one via the
# per-module ``prefect_test_harness`` fixture in
# ``services/flows/conftest.py``.
os.environ.setdefault("PREFECT_SERVER_ALLOW_EPHEMERAL_MODE", "false")
os.environ.setdefault("PREFECT_API_URL", "http://127.0.0.1:1/api")

import pytest
import pytest_asyncio

from poindexter.services.site_config import SiteConfig

# Single shared SiteConfig instance for the unit-test process. This
# replaces the deleted module-level singleton at
# ``services.site_config.site_config``. Every per-module ``site_config``
# attr (post-#330 sweep) is repointed at this instance below so tests
# that seed brand-config values via ``_TEST_BRAND_CONFIG`` see them
# everywhere.
site_config = SiteConfig()

# ---------------------------------------------------------------------------
# Layer 1 — brand-identity seed (legacy)
# ---------------------------------------------------------------------------


_TEST_BRAND_CONFIG = {
    "site_name": "Test Site",
    "site_url": "https://www.test-site.example.com",
    "site_domain": "test-site.example.com",
    "company_name": "Test Company, LLC",
    "support_email": "hello@test.example.com",
    "privacy_email": "privacy@test.example.com",
    "newsletter_email": "news@test.example.com",
    "podcast_name": "Test Podcast",
    "podcast_description": "A test podcast feed",
    "video_feed_name": "Test Video",
    "site_title": "Test Site",
    "site_tagline": "Testing",
    "site_description": "Test site description",
    "owner_name": "Tester",
    "owner_email": "owner@test.example.com",
    # 2026-05-12 (poindexter#485): podcast/video routes now bail with 503
    # when r2_public_url is unset (used to silently fall back to Matt's
    # specific bucket URL). Seeding a test-only base keeps the existing
    # feed-rendering tests green without re-introducing the hardcoded
    # bucket. Tests that want to exercise the unconfigured branch can
    # override via monkeypatch.
    "r2_public_url": "https://pub-test-bucket.r2.dev",
}

for _key, _value in _TEST_BRAND_CONFIG.items():
    site_config._config.setdefault(_key, _value)


# Post-#330 sweep: every module that previously read the global
# ``services.site_config.site_config`` singleton now owns its own
# ``site_config: SiteConfig`` attribute (default fresh empty instance,
# wired by main.py at lifespan startup). Tests that drive those
# modules directly need the SAME brand seed values present on each
# module-level instance — otherwise ``site_config.require("site_url")``
# raises in code paths that were previously satisfied by the test
# fixture's seed of the global singleton.
#
# Walking every module is too expensive (and triggers heavy imports);
# instead we point each known module's ``site_config`` attribute at the
# SAME instance the conftest seeds. This preserves the previous
# semantic (one shared seed surfaces everywhere) while keeping the new
# DI seam in place. ``set_site_config()`` is the canonical wiring path
# main.py uses; we use it here for parity.
_SHARED_TEST_MODULES = (
    # ``services.publish_service`` removed from _SHARED_TEST_MODULES 2026-05-29
    # (#272 Phase-2g); no module-level site_config attr to share. Tests pass
    # ``site_config=`` to ``publish_post_from_task`` /
    # ``fire_post_distribution_hooks`` / ``_ping_search_engines`` directly.
    # ``services.image_service`` removed from _SHARED_TEST_MODULES 2026-05-29
    # (#272 Phase-2e); no module-level site_config attr to share. Tests
    # construct ``ImageService(site_config=...)`` / ``get_image_service(
    # site_config=...)`` directly.
    # ``services.content_router_service`` removed from _SHARED_TEST_MODULES
    # 2026-05-29 (#272 Phase-2f); no module-level site_config attr to share.
    # The content-router pipeline tests thread a stub directly into
    # ``process_content_generation_task(site_config=...)``.
    # ``services.seo_content_generator`` migrated to constructor DI 2026-05-29
    # (#272 leaf batch 5); no module-level site_config attr to share. Tests
    # construct ``ContentMetadataGenerator(site_config=...)`` /
    # ``SEOOptimizedContentGenerator(ai, site_config=...)`` directly.
    # ``services.image_decision_agent`` + ``services.quality_scorers`` +
    # ``services.pipeline_architect`` + ``modules.content.ai_content_generator``
    # migrated to required-keyword DI 2026-05-29 (#272 Phase-2c); no
    # module-level site_config attr to share. Tests pass ``site_config=``
    # to ``plan_images`` / ``qa_cfg`` + ``score_*`` / ``compose`` /
    # ``AIContentGenerator(...)`` / ``generate_with_context`` directly (or
    # via ``UnifiedQualityService(site_config=...)``).
    # ``services.podcast_service`` removed from _SHARED_TEST_MODULES
    # 2026-05-29 (#272 Phase-2f); no module-level site_config attr to share.
    # Tests thread a shared ``_TEST_SC`` SiteConfig into
    # ``PodcastService(site_config=...)`` / ``generate_podcast_episode(
    # site_config=...)`` and the internal free functions.
    # ``services.video_service`` removed from _SHARED_TEST_MODULES 2026-05-29
    # (#272 Phase-2e); no module-level site_config attr to share. Tests pass
    # ``site_config=`` to the public entries + internal helpers (the
    # ``_seed_host_home`` fixture supplies a host_home-bearing stub).
    # ``services.newsletter_service`` migrated to required-keyword DI
    # 2026-05-29 (#272 Phase-2b); no module-level site_config attr to
    # share. Tests pass ``site_config=`` to ``send_post_newsletter`` /
    # ``_build_html`` / ``_send_via_resend`` / ``_send_via_smtp`` directly.
    # ``modules.content.content_validator`` removed from _SHARED_TEST_MODULES
    # 2026-05-29 (#272 Phase-2g); the module global + ``set_site_config`` are
    # deleted. Tests pass ``site_config=`` to ``validate_content`` /
    # ``_check_code_block_density`` / ``verify_content_urls`` directly (and the
    # import-time ``COMPANY_FACTS`` derives from a fresh env-fallback
    # SiteConfig, identical to before).
    # ``modules.content.multi_model_qa`` migrated to constructor DI 2026-05-29 (#272
    # Phase-2 bulk cleanup); no module-level site_config attr to wire — tests
    # pass ``site_config=`` to the MultiModelQA constructor.
    # ``services.research_service`` migrated to required-keyword DI
    # 2026-05-29 (#272 Phase-2b); no module-level site_config attr to
    # share. Tests construct ``ResearchService(site_config=...)`` and pass
    # ``site_config=`` to ``research_topic`` / ``get_known_references``.
    # ``services.research_quality_service`` migrated to constructor DI
    # 2026-05-29 (#272 leaf batch 4); no module-level site_config attr to
    # share. Tests construct ``ResearchQualityService(site_config=...)``
    # directly.
    # ``services.seed_url_fetcher`` + ``services.title_originality_external``
    # migrated to constructor DI 2026-05-29 (#272 leaf batch 2); no
    # module-level site_config attr to share. Tests construct
    # ``SeedURLFetcher(site_config=...)`` /
    # ``TitleOriginalityExternalChecker(site_config=...)`` directly.
    # ``services.self_review`` + ``services.title_generation`` +
    # ``services.scheduled_publisher`` migrated to required-keyword DI
    # 2026-05-29 (#272 Phase-2a); no module-level site_config attr to wire —
    # tests pass ``site_config=`` to the free functions
    # (``self_review_and_revise`` / ``generate_canonical_title`` /
    # ``check_title_originality`` / ``run_scheduled_publisher``).
    # ``services.internal_rag_source`` migrated to constructor DI 2026-05-29
    # (#272 leaf batch 5); no module-level site_config attr to share. Tests
    # construct ``InternalRagSource(pool, site_config=...)`` directly.
    # ``services.topic_ranking`` migrated to required-keyword DI
    # 2026-05-29 (#272 Phase-2b); no module-level site_config attr to
    # share. Tests pass ``site_config=`` to ``embed_text`` /
    # ``goal_vector_for`` / ``llm_final_score`` (and their fakes accept it).
    # ``services.topic_batch_service`` removed from _SHARED_TEST_MODULES
    # 2026-05-29 (#272 Phase-2d); no module-level site_config attr to share.
    # Tests construct ``TopicBatchService(pool, site_config=SiteConfig())``.
    # ``services.database_service`` removed from _SHARED_TEST_MODULES
    # 2026-05-29 (#272 Phase-2g); the module global + ``set_site_config`` are
    # deleted and ``DatabaseService.__init__`` takes a REQUIRED ``site_config``.
    # Tests construct ``DatabaseService(site_config=SiteConfig(...))`` directly.
    # ``services.quality_scorers`` removed from _SHARED_TEST_MODULES
    # 2026-05-29 (#272 Phase-2c) — see the batch note above.
    # ``services.quality_models`` migrated to constructor DI 2026-05-29 (#272
    # Phase-2 bulk cleanup); no module-level site_config attr to wire — tests
    # pass ``site_config=`` to the QualityDimensions dataclass.
    # ``modules.content.quality_service`` + ``services.validator_config`` removed from
    # _SHARED_TEST_MODULES 2026-05-29 (#272 Phase-2d); no module-level
    # site_config attr to share. Tests construct
    # ``UnifiedQualityService(site_config=...)`` and pass ``site_config=`` to
    # ``is_validator_enabled`` / ``UnifiedQualityService._score_llm_patterns``.
    # ``services.template_runner`` removed from _SHARED_TEST_MODULES
    # 2026-05-29 (#272 Phase-2f); no module-level site_config attr to share.
    # Tests construct ``TemplateRunner(pool, site_config=SiteConfig(...))``
    # (the flag_on/flag_off fixtures return the configured SiteConfig).
    # ``services.pipeline_architect`` removed from _SHARED_TEST_MODULES
    # 2026-05-29 (#272 Phase-2c) — see the batch note above.
    # ``services.prompt_manager`` migrated to the process-wide AppContainer
    # accessor 2026-05-29 (#272 capstone); the module global +
    # set_site_config setter are deleted. Its ctor / Langfuse-init path now
    # sources SiteConfig from ``container_registry.get_container()`` via the
    # module ``_sc()`` helper. The conftest's ``default_container_active``
    # fixture (below) registers the seeded test SiteConfig on a container so
    # ``get_prompt_manager()`` sees the brand seed.
    # ``services.retention_janitor`` migrated to constructor DI 2026-05-29
    # (#272 leaf batch 3); no module-level site_config attr to share. Tests
    # construct ``RetentionJanitor(site_config=...)`` directly.
    # ``modules.content.ai_content_generator`` removed from _SHARED_TEST_MODULES
    # 2026-05-29 (#272 Phase-2c) — see the batch note above.
    # ``services.social_poster`` removed from _SHARED_TEST_MODULES 2026-05-29
    # (#272 Phase-2e); no module-level site_config attr to share. Tests pass
    # ``site_config=`` to the public entries + internal helpers (shared
    # ``_TEST_SC`` env-backed instance).
    # ``services.gpu_scheduler`` migrated to the process-wide AppContainer
    # accessor 2026-05-29 (#272 capstone); the module global +
    # set_site_config setter are deleted. ``_sc()`` / ``_cfg_int`` /
    # ``_cfg_float`` now source SiteConfig from
    # ``container_registry.get_container()``; tests patch ``_sc`` directly
    # or rely on the ``default_container_active`` fixture below.
    # ``services.decorators`` migrated to AppContainer (DI migration PR 6,
    # 2026-05-28). The module-level ``Decorators`` facade is seeded below
    # via ``_share_test_decorators()`` using the same shared SiteConfig.
    # ``services.ollama_client`` migrated to the process-wide AppContainer
    # accessor 2026-05-29 (#272 capstone); the module global +
    # set_site_config setter are deleted. ``_sc_get`` stays the patchable
    # test seam — it now reads ``_sc()`` (container) when no instance is
    # injected. Tests that patch ``_sc_get`` are unaffected.
    # ``services.url_validator`` + ``services.url_scraper`` migrated to
    # constructor DI 2026-05-29 (#272 leaf batch 1); no module-level
    # site_config attr to share. Tests construct ``URLValidator(site_config=...)``
    # / ``URLScraper(site_config=...)`` directly.
    # ``services.web_research`` migrated to constructor DI 2026-05-29
    # (#272 leaf batch 2); no module-level site_config attr to share.
    # Tests construct ``WebResearcher(site_config=...)`` directly.
    # ``services.revalidation_service`` migrated to constructor DI 2026-05-29
    # (#272 leaf batch 3); no module-level site_config attr to share. Tests
    # construct ``RevalidationService(site_config=...)`` directly (or call
    # the back-compat free-function wrappers with an explicit site_config).
    # ``services.static_export_service`` removed from _SHARED_TEST_MODULES
    # 2026-05-29 (#272 Phase-2d); no module-level site_config attr to share.
    # Tests pass ``site_config=`` to ``export_post`` / ``export_full_rebuild`` /
    # ``_upload_json``.
    # ``services.telegram_config`` migrated to constructor DI 2026-05-28
    # (SiteConfig DI migration PR 3); no module-level site_config attr
    # to share. Tests construct ``TelegramConfig(site_config=...)``
    # directly.
    # ``services.webhook_delivery_service`` migrated to constructor DI
    # 2026-05-29 (#272 leaf batch 4); no module-level site_config attr to
    # share. Tests construct ``WebhookDeliveryService(pool, site_config=...)``
    # directly.
    "poindexter.services.devto_service",
    # ``utils.route_utils`` migrated to the process-wide AppContainer
    # accessor 2026-05-29 (#272 capstone); the module global +
    # set_site_config setter are deleted. ``get_site_config_dependency``
    # resolves from ``app.state.container`` / the registered container /
    # an empty fallback (the legacy ``app.state.site_config`` was retired).
)


def _share_test_site_config() -> None:
    """Point every migrated module's ``site_config`` attribute at the
    same instance the conftest seeded with _TEST_BRAND_CONFIG."""
    import importlib
    for _modname in _SHARED_TEST_MODULES:
        try:
            _mod = importlib.import_module(_modname)
        except Exception:
            continue
        _setter = getattr(_mod, "set_site_config", None)
        if callable(_setter):
            try:
                _setter(site_config)
            except Exception:
                pass


_share_test_site_config()


def _share_test_decorators() -> None:
    """SiteConfig DI migration PR 6 (decorators) seam.

    The ``services.decorators`` module no longer exposes a
    ``set_site_config`` setter (migrated to ``AppContainer.decorators``
    via the Option B facade). Tests still want their seeded brand config
    visible through ``log_query_performance``, so we construct a
    ``Decorators`` instance pinned to the shared test ``SiteConfig`` and
    install it as the module-level default.
    """
    try:
        from poindexter.services.decorators import Decorators, set_default_decorators
        set_default_decorators(Decorators(site_config=site_config))
    except Exception:
        pass


_share_test_decorators()


def _register_test_container() -> None:
    """Register a process-wide ``AppContainer`` holding the seeded test
    SiteConfig (#272 capstone).

    The final four ambient-singleton modules (gpu_scheduler /
    ollama_client / prompt_manager / utils.route_utils) now source their
    SiteConfig from ``services.container_registry.get_container()`` instead
    of a per-module global. Registering a container that wraps the SAME
    ``site_config`` instance the conftest seeded with ``_TEST_BRAND_CONFIG``
    preserves the previous semantic: those modules see the brand seed
    everywhere (e.g. ``get_prompt_manager()`` reading ``langfuse_*`` keys,
    ``gpu_scheduler._sc()`` reads). Best-effort — if the heavy
    ``services.container`` import fails, the modules fall back to their
    empty ``_FALLBACK_SITE_CONFIG``, which is also non-crashing.
    """
    try:
        from unittest.mock import MagicMock

        from poindexter.services.container import AppContainer
        from poindexter.services.container_registry import set_container

        set_container(
            AppContainer(
                site_config=site_config,
                pool=MagicMock(name="conftest_test_container.pool"),
            )
        )
    except Exception:
        pass


_register_test_container()


# ---------------------------------------------------------------------------
# Layer 2 — environment isolation
# ---------------------------------------------------------------------------


# Some production modules (notably ``agents/content_agent/config.py``)
# evaluate ``os.environ["DATABASE_URL"]`` at import time and raise
# ValueError if unset. We seed a dummy DSN at collection time so
# test-module imports don't crash when DATABASE_URL isn't already set
# from the developer's shell environment.
os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost/test")


# Env var names that tests / production code mutate and that leak between
# test cases if not restored. Extend as new leaks surface.
_ENV_KEYS_TO_ISOLATE = (
    "DATABASE_URL",
    "PEXELS_API_KEY",
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_CHAT_ID",
    "OLLAMA_URL",
    "OLLAMA_BASE_URL",
    "API_TOKEN",
    "SECRET_KEY",
    "JWT_SECRET_KEY",
    "REVALIDATE_SECRET",
    "SITE_URL",
    "SITE_NAME",
    "SITE_DOMAIN",
    "ENVIRONMENT",
    # configure_langfuse_callback and configure_cloud_api_keys copy credentials
    # into os.environ, and their tests' ``monkeypatch.delenv(..., raising=False)``
    # records nothing for a var that was absent, so the values outlived the
    # test. The Langfuse trio is what armed the span exporter the default at
    # the top of this file now disables. The switch itself is listed so a test
    # that writes it directly cannot re-enable export for the tests after it.
    "LANGFUSE_HOST",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
    "LANGFUSE_TRACING_ENABLED",
    "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY",
    "GEMINI_API_KEY",
)


@pytest.fixture(autouse=True)
def _reset_env_between_tests(monkeypatch):
    """Snapshot + restore os.environ for a curated set of keys."""
    snapshot: dict[str, str | None] = {
        key: os.environ.get(key) for key in _ENV_KEYS_TO_ISOLATE
    }
    yield
    for key, value in snapshot.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


# ---------------------------------------------------------------------------
# Layer 2.5 — root logger level isolation
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True, scope="session")
def _keep_the_clip_cache_off_the_real_home():
    """Point the default clip-cache root at the temp dir for the whole run.

    A render test with exact timing and a task id keeps its inputs under
    ``video_clip_cache_dir`` and prunes that root first. Its default is
    ``~/.poindexter/video/clips``, the directory the worker container
    mounts, so the suite wrote ``clips/t-1`` there as the host user on every
    run. The worker (another uid) could then save nothing in it: The Battery
    Drop's render (2026-10-15) kept no clips, so a revision had nothing to
    reuse. A test that wants its own root still passes one in its SiteConfig.
    """
    import tempfile

    from poindexter.services.settings_defaults import DEFAULTS

    old = DEFAULTS["video_clip_cache_dir"]
    DEFAULTS["video_clip_cache_dir"] = os.path.join(tempfile.gettempdir(), "poindexter-unit-clip-cache")
    yield
    DEFAULTS["video_clip_cache_dir"] = old


@pytest.fixture(autouse=True)
def _restore_root_log_level():
    """Stop a root-logger level written by the code under test from outliving
    the test that provoked it.

    The rationale — and the 2026-09-18 xdist flake that earned it — lives with
    the helper in ``tests/unit/_log_isolation.py``. Its companion fix is
    ``tests/unit/test_log_level_isolation.py``, which gates tests from
    depending on the ambient level at all; both are needed, because this
    fixture cannot help a run that starts with ``LOG_LEVEL=WARNING`` in the
    environment.
    """
    with root_log_level_restored():
        yield


# ---------------------------------------------------------------------------
# Layer 2.6 — settings read-telemetry sink isolation
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _isolate_settings_read_sink():
    """Start and end every test with an empty process-wide settings read sink.

    ``services.settings_read_sink`` is a module-global buffer. ``SettingsService.get``,
    ``DatabaseService.get_setting_value``, the raw-SQL helpers and every CLI
    ``SiteConfig`` (``cli_site_config``) record into it, and
    ``cli._bootstrap.close_cli_pool`` flushes it through the command's pool.
    A key left behind by an earlier test would make an unrelated CLI test's
    teardown run an extra query against its mock pool, so whether that test's
    call-count assertions hold would depend on test order.
    """
    from poindexter.services import settings_read_sink

    settings_read_sink.drain_read_keys()
    yield
    settings_read_sink.drain_read_keys()


# ---------------------------------------------------------------------------
# Layer 3 — module-level singleton resets
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _isolate_gpu_ollama_unload():
    """Keep unit tests off the real host Ollama via the GPU lock.

    ``gpu.lock("image_gen"|"video")`` — acquired deep inside image / media stages
    and atoms — calls ``GPUScheduler._unload_ollama_models``, which delegates
    to ``unload_loaded_ollama_models``: real HTTP to ``/api/ps`` plus a
    confirm poll that waits (up to
    ``pipeline_writer_unload_confirm_timeout_seconds``) for the model to
    actually leave VRAM. On a dev/CI box with a live Ollama that blocks for
    seconds per acquire and makes timing-sensitive tests (e.g. the GPU
    reentrancy 2s budget) flaky.

    Default the scheduler's delegated unloader to a no-op so the lock still
    serializes (asyncio + pg) but never touches the network. Tests that
    assert unload behavior re-patch the symbol inside their own
    ``with patch(...)``, which wins for that block.
    """
    from unittest.mock import AsyncMock, patch

    try:
        patcher = patch(
            "poindexter.services.gpu_scheduler.unload_loaded_ollama_models",
            new=AsyncMock(return_value=[]),
        )
        patcher.start()
    except (ImportError, AttributeError, ModuleNotFoundError):
        # gpu_scheduler unimportable in a minimal env — don't gate the suite.
        patcher = None
    try:
        yield
    finally:
        if patcher is not None:
            patcher.stop()


@pytest.fixture(autouse=True)
def _isolate_gpu_lock_direct_db(request):
    """Keep unit tests off the real Postgres via the GPU lock's own connections.

    Companion to ``_isolate_gpu_ollama_unload`` above, which neutralises the
    HTTP half of ``gpu.lock()`` and says in its own docstring that "the lock
    still serializes (asyncio + pg)". That remaining pg half is a real socket:
    ``GPUScheduler._acquire_pg_advisory_lock`` calls ``asyncpg.connect(dsn)``
    directly — its own connection, deliberately outside any injected pool,
    because a cross-PROCESS barrier cannot use a per-process pool.

    In a unit test there is no second process to serialize against, so the
    barrier buys nothing and costs a live connection. The asyncio lock still
    provides the in-process serialization these tests actually observe.

    This is the seam poindexter#1011 is about: a file can carry several
    autouse fixtures neutralising the network and still egress through the one
    nobody enumerated. ``dispatch_complete`` reaches it via
    ``gpu.lock("ollama", ...)``, which is three frames from anything the test
    mentions.

    There are TWO such connections, one at each end of the lock lifecycle, and
    finding the second only after stubbing the first is the whole lesson:

    - ``_acquire_pg_advisory_lock`` on acquire (the cross-process barrier);
    - ``_record_task_session`` on release (a ``gpu_task_sessions`` telemetry
      row, best-effort, also its own connection).

    Opt out with ``@pytest.mark.gpu_lock_real_db`` to assert on the real
    methods. Those tests already stub at the ``asyncpg`` boundary themselves
    ("Hermetic: no real asyncpg connection"), so they are safe from egress —
    they just need the methods present to observe.
    """
    from unittest.mock import AsyncMock, patch

    if request.node.get_closest_marker("gpu_lock_real_db"):
        yield
        return

    patchers = []
    for target in (
        "poindexter.services.gpu_scheduler.GPUScheduler._acquire_pg_advisory_lock",
        "poindexter.services.gpu_scheduler.GPUScheduler._record_task_session",
    ):
        try:
            patcher = patch(target, new=AsyncMock(return_value=None))
            patcher.start()
            patchers.append(patcher)
        except (ImportError, AttributeError, ModuleNotFoundError):
            # gpu_scheduler unimportable in a minimal env — don't gate the suite.
            continue
    try:
        yield
    finally:
        for patcher in patchers:
            patcher.stop()


@pytest.fixture(autouse=True)
def _isolate_ollama_model_arch_probe(request):
    """Keep unit tests off the real Ollama via the VRAM-clamp geometry probe.

    ``dispatch_complete`` calls ``services.vram_budget.read_model_arch`` to
    size the KV cache, which does ``GET /api/tags`` + ``POST /api/show``
    against ``ollama_base_url`` — defaulting to
    ``http://host.docker.internal:11434``.

    This is the seam that made the egress baseline environment-dependent, and
    the mechanism is worth stating because it also limits what a host-only
    measurement can see: on the host that hostname fails **DNS**, and a
    connection that never resolves never reaches ``socket.connect``, so the
    guard stays silent. In CI the same name resolves to the docker bridge
    (``172.17.0.1``), the connect happens, and the guard fires. The host
    therefore UNDER-reports egress — a file can look clean here and fail in
    CI, which is exactly what happened to
    ``test_llm_providers_dispatcher.py``.

    ``read_model_arch`` returns ``None`` when unreachable and the caller fails
    open with a finding, so returning None is the documented degraded path,
    not a fiction invented for tests.

    Opt out with ``@pytest.mark.real_model_arch``. ``test_vram_budget.py``
    does, to drive the real probe through an ``httpx.MockTransport`` client and
    assert a cloud model sends no ``/api/show`` at all.
    """
    from unittest.mock import AsyncMock, patch

    if request.node.get_closest_marker("real_model_arch"):
        yield
        return
    try:
        patcher = patch(
            "poindexter.services.vram_budget.read_model_arch",
            new=AsyncMock(return_value=None),
        )
        patcher.start()
    except (ImportError, AttributeError, ModuleNotFoundError):
        patcher = None
    try:
        yield
    finally:
        if patcher is not None:
            patcher.stop()


@pytest.fixture(autouse=True)
def _isolate_image_text_scan(request):
    """Keep unit tests off the real image-gen ``POST /scan``.

    ``services/image_text_scan.py`` OCR-scans images by posting them to the
    image-gen server (``image_gen_server_url``, default
    ``http://image-gen-server:9836``), and three hot paths now call it: the
    featured fan-out scans every candidate, ``flux_schnell`` scans its render,
    and the qa.vision rail scans ``generate``-kind images for a measured text
    coverage. Unstubbed, every such test either reaches the live server on the
    operator-box runner (the poindexter#1011 hazard) or burns the scan's
    transport-retry backoff against an unresolvable name.

    Default: the backend reports itself unavailable — the documented degraded
    path, which every consumer already handles (fan-out candidates compete
    with the scan recorded ``unavailable``; qa.vision falls back to the
    judge's estimate). Tests that need a verdict stub ``scan_image_text`` or
    pass their own backend; ``@pytest.mark.real_image_text_scan`` opts out for
    tests of the backend itself (which inject their own transport).
    """
    from unittest.mock import AsyncMock, patch

    if request.node.get_closest_marker("real_image_text_scan"):
        yield
        return
    try:
        from poindexter.services.image_text_scan import TextScanUnavailable

        patcher = patch(
            "poindexter.services.image_text_scan.ImageGenServerScanBackend.scan",
            new=AsyncMock(side_effect=TextScanUnavailable(
                "image-gen /scan isolated in unit tests (_isolate_image_text_scan)",
            )),
        )
        patcher.start()
    except (ImportError, AttributeError, ModuleNotFoundError):
        patcher = None
    try:
        yield
    finally:
        if patcher is not None:
            patcher.stop()


@pytest.fixture(autouse=True)
def _isolate_coldload_reclaim_guard():
    """Keep unit tests off the real host Ollama via the cold-load guard.

    ``LiteLLMProvider.complete()``/``stream()`` call
    ``maybe_reclaim_before_coldload`` whenever a local api_base attaches —
    which is most provider tests, since they configure
    ``host.docker.internal:11434``. The real guard probes ``/api/ps`` +
    ``/api/tags`` and, for a big non-resident model, fires the media VRAM
    reclaim ladder — on a dev/CI box with live sidecars that would hard-unload
    REAL render servers from a unit test (the partial-probe-stub trap, and an
    egress-guard offender besides).

    Same posture as ``_isolate_gpu_ollama_unload`` above: default the
    provider's imported reference to an inert no-op; the guard's own unit
    tests exercise the real function via ``services.llm_providers.
    coldload_guard`` directly, and wiring tests re-patch this symbol inside
    their own ``with patch(...)``, which wins for that block.
    """
    from unittest.mock import AsyncMock, patch

    try:
        patcher = patch(
            "poindexter.services.llm_providers.litellm_provider."
            "maybe_reclaim_before_coldload",
            new=AsyncMock(return_value=False),
        )
        patcher.start()
    except (ImportError, AttributeError, ModuleNotFoundError):
        # Provider unimportable in a minimal env (no litellm SDK) — the
        # module's own find_spec guard raises ImportError, and there is then
        # nothing to isolate.
        patcher = None
    try:
        yield
    finally:
        if patcher is not None:
            patcher.stop()


@pytest.fixture(autouse=True)
def _isolate_operator_notifier(request, monkeypatch):
    """Keep unit tests off every real operator-paging channel.

    ``poindexter.brain.operator_notifier.notify_operator`` always appends to
    the operator's real ``~/.poindexter/alerts.log`` (``_append_alerts_log``),
    and sends real Telegram/Discord whenever those credentials are set in the
    process env (``_try_telegram`` / ``_try_discord``). Nothing gates that —
    a fail-loud startup path (``StartupManager._check_module_syntax``,
    ``_initialize_database``) or a probe's default ``notify_fn`` (e.g.
    ``modules.finance.probes``) reaches the real function without the test
    asking for it. By 2026-09-25 this had appended 1,602 of 1,624 lines in
    the operator's real alerts.log — the file they read when Telegram and
    Discord are both down — including 4 fake CRITICAL "Worker cannot start"
    pages a day going back to July (poindexter#1084).

    Default: patch the three outbound seams to local recorders that return
    the same ``(ok, reason)`` shape as the real ones but touch no file or
    socket, and reset the notifier's cross-call module state
    (``_LAST_PAGED_AT``, ``_PAGE_COOLDOWN_SECONDS``, ``_NOTIFY_AUDIT_SINK``)
    so one test's page can't suppress or leak into another's. Formatting,
    redaction, and severity routing inside ``notify_operator`` still run in
    full — only the send/write at the bottom is stubbed — so a test can
    assert on the page it WOULD have sent via the ``operator_pages`` fixture
    below.

    A test whose actual subject is the notifier's own channel functions opts
    out with ``@pytest.mark.real_operator_notifier`` (see the class-level
    marks in ``test_operator_notifier.py``, which redirects ``_ALERTS_LOG``
    to ``tmp_path`` and clears the channel env vars itself instead). The
    ``_real_notifier`` helper in ``test_*_failure_episodes.py`` needs no such
    mark — it monkeypatches these same three seams itself, inside the test
    body, which runs after (and so wins over) this fixture's setup.
    """
    if request.node.get_closest_marker("real_operator_notifier"):
        yield []
        return

    try:
        from poindexter.brain import operator_notifier as on
    except (ImportError, AttributeError, ModuleNotFoundError):
        # operator_notifier unimportable in a minimal env — nothing to guard.
        yield []
        return

    pages: list[dict[str, str]] = []

    def _telegram(text: str) -> tuple[bool, str]:
        pages.append({"channel": "telegram", "text": text})
        return False, "isolated in unit tests (_isolate_operator_notifier)"

    def _discord(text: str) -> tuple[bool, str]:
        pages.append({"channel": "discord", "text": text})
        return False, "isolated in unit tests (_isolate_operator_notifier)"

    def _alerts_log(text: str) -> tuple[bool, str]:
        pages.append({"channel": "alerts_log", "text": text})
        return True, "alerts.log (isolated in unit tests)"

    monkeypatch.setattr(on, "_try_telegram", _telegram)
    monkeypatch.setattr(on, "_try_discord", _discord)
    monkeypatch.setattr(on, "_append_alerts_log", _alerts_log)
    monkeypatch.setattr(on, "_LAST_PAGED_AT", {})
    monkeypatch.setattr(on, "_PAGE_COOLDOWN_SECONDS", 0)
    monkeypatch.setattr(on, "_NOTIFY_AUDIT_SINK", None)

    yield pages


@pytest.fixture
def operator_pages(_isolate_operator_notifier):
    """The current test's intercepted ``notify_operator`` sends.

    Each entry is ``{"channel": "telegram"|"discord"|"alerts_log", "text":
    <the fully formatted page>}``. Request this fixture to assert a code path
    paged the operator (title/severity/detail are substrings of ``text``)
    without needing a real send. Empty unless the test's own code calls
    ``notify_operator`` (directly or via a fail-loud path) and unless
    ``@pytest.mark.real_operator_notifier`` opts the test out.
    """
    return _isolate_operator_notifier


@pytest.fixture(autouse=True)
def _reset_singletons_between_tests():
    """Clear shared mutable state exposed by various services modules.

    Each reset targets a specific known leak. Module imports are lazy +
    wrapped in try/except so tests that don't pull in the module don't
    pay the import cost, and optional modules that fail to import don't
    break unrelated tests.
    """
    yield

    # (content_task_store singleton removed in Phase G1 — no reset needed)

    # (text_utils _slug_cache singleton removed in Phase G1 —
    # scrub_fabricated_links now takes known_slugs as a parameter)

    # (image_style_rotation singleton removed in Phase G1 —
    # ImageStyleTracker is now a class; workers inject an instance.)

    # plugin registry entry-point cache (lru_cache).
    #
    # GH#311: some service tests stub ``sys.modules["plugins"]`` with a
    # bare ``types.ModuleType("plugins")`` (e.g. some CLI tests to
    # avoid dragging in apscheduler/etc.). When such a polluter mutates
    # ``sys.modules`` directly (without monkeypatch teardown), the
    # parent ``plugins`` module ends up without a ``registry`` attribute
    # even though ``sys.modules["poindexter.plugins.registry"]`` is still the real
    # module. A subsequent ``monkeypatch.setattr("plugins.registry.X",
    # ...)`` then fails with:
    #     'module' object at plugins.registry has no attribute 'registry'
    #
    # Defensive cleanup: re-bind the original ``plugins.registry``
    # submodule onto the (possibly stub) ``plugins`` package so attribute
    # lookups via the dotted path succeed. We deliberately do NOT
    # re-import plugins.registry — other test modules already hold
    # references to the original module's globals (e.g. ``get_taps``,
    # ``entry_points``), and a fresh import would create a parallel
    # module object whose globals nobody can patch from the outside.
    # Idempotent + cheap when nothing is wrong.
    try:
        registry = sys.modules.get("poindexter.plugins.registry")
        if registry is None:
            import importlib
            registry = importlib.import_module("poindexter.plugins.registry")
        plugins_pkg = sys.modules.get("poindexter.plugins")
        if plugins_pkg is not None and getattr(plugins_pkg, "registry", None) is not registry:
            plugins_pkg.registry = registry  # type: ignore[attr-defined]

        registry.clear_registry_cache()
    except Exception:
        pass

    # site_config has a module-level dict; preserve the brand keys we
    # seeded at conftest import time + drop anything set during the test.
    # Post-#330 sweep there's no global singleton — reset the conftest's
    # shared instance instead.
    try:
        site_config._config = {
            k: v for k, v in site_config._config.items() if k in _TEST_BRAND_CONFIG
        }
        # Re-seed in case a test wiped the brand keys.
        for k, v in _TEST_BRAND_CONFIG.items():
            site_config._config.setdefault(k, v)
        # Re-wire every shared module's ``site_config`` attr back to the
        # conftest's seeded instance. Required because tests like
        # ``test_di_wiring_prefect_474`` call ``wire_site_config_modules``
        # with a fresh empty ``SiteConfig`` sentinel, leaving downstream
        # modules pointing at an empty config that fails
        # ``site_config.require("site_url")`` in subsequent tests.
        _share_test_site_config()
        # Same reasoning for the migrated ``services.decorators`` facade.
        _share_test_decorators()
        # #272 capstone: re-register the process-wide container so the four
        # accessor-migrated modules (gpu_scheduler / ollama_client /
        # prompt_manager / utils.route_utils) keep seeing the seeded
        # SiteConfig after a test that bootstrapped its own container or
        # cleared the registration via ``set_container(None)``.
        _register_test_container()
    except Exception:
        pass

    # settings_service caches the DB read; clear to force re-fetch.
    try:
        import poindexter.services.settings_service as _ss
        if hasattr(_ss, "_settings_service"):
            _ss._settings_service = None
        if hasattr(_ss.SettingsService, "_cache"):
            # Instance cache — some tests build an instance with a fake pool,
            # later tests shouldn't see that cache.
            pass  # instance-scoped; no module-level state to reset here.
    except Exception:
        pass

    # container service registry (the DI holder used by get_service).
    try:
        from poindexter.services import container
        if hasattr(container, "_services"):
            container._services = {}
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Layer 3.4 — ``patch.dict(sys.modules, ...)`` forgets a module completely
# ---------------------------------------------------------------------------
#
# On exit ``patch.dict`` restores the whole dict, so a module FIRST imported
# inside the block is dropped from ``sys.modules`` while its parent package
# keeps the attribute. The next test then patches one copy
# (``monkeypatch.setattr("poindexter.services.x.f", ...)`` walks attributes)
# and the code under test imports another (``from poindexter.services.x import
# f`` reads ``sys.modules``), so the patch silently does nothing. Which test
# suffers depends on order: ``test_template_runner_silent_failures`` failed
# about one run in six next to the checkpointer tests (2026-12-28).
#
# Drop the parent's attribute as well, so the next import is a fresh one for
# everybody.
_unpatch_dict = _patch_dict._unpatch_dict


def _unpatch_dict_and_parents(self):
    if self.in_dict is not sys.modules:
        return _unpatch_dict(self)
    imported = {
        name: module for name, module in sys.modules.items()
        if name not in self._original and name not in self.values
    }
    _unpatch_dict(self)
    for name, module in imported.items():
        parent_name, _, child = name.rpartition(".")
        parent = sys.modules.get(parent_name)
        if parent is not None and vars(parent).get(child) is module:
            delattr(parent, child)


_patch_dict._unpatch_dict = _unpatch_dict_and_parents


# ---------------------------------------------------------------------------
# Layer 3.5 — cross-test ``sys.modules`` husk guard (fail-loud at the source)
# ---------------------------------------------------------------------------
#
# A test that installs a bare ``types.ModuleType("torch")`` stub (only
# ``.float16``/``.cuda``, no ``.Tensor``) into ``sys.modules`` and never
# restores it silently poisons the NEXT unrelated test's real ``import
# torch``: the husk has no ``.Tensor``, so a downstream
# ``ragas -> transformers -> safetensors`` import (which evaluates
# ``torch.Tensor`` in an annotation at def-time) dies with
# ``AttributeError: module 'torch' has no attribute 'Tensor'`` in whatever
# test happens to run next. Because it is order-dependent it surfaces as a
# seed-dependent flake in an innocent victim, which is expensive to trace —
# this class of leak bit us twice (#2209, #2214).
#
# Turn that into a deterministic, self-fingerprinting failure: after every
# test, if a watched module is present but hollow (missing the sentinel attr
# a real copy always carries), fail THAT test by ``nodeid`` and drop the husk
# so innocent downstream tests aren't collateral. A ``MagicMock`` stub is
# fine — it auto-vivifies attributes, so it never poisons a real import;
# only a genuine bare ``ModuleType`` husk trips this, which is exactly the
# class that breaks ``torch.Tensor`` at import time.
#
# torch-only for now: it is the sole proven offender and ``.Tensor`` is an
# eager, O(1) attribute on a real torch. ``transformers`` is intentionally
# NOT watched — its top-level ``__getattr__`` lazy-loads submodules, so
# probing a sentinel there would trigger heavy imports (and interact badly
# with a torch stub) at every teardown instead of staying O(1). Add a
# ``module -> sentinel-attr`` entry here if a new husk class ever shows up.
_HUSK_SENTINELS = {"torch": "Tensor"}


@pytest.hookimpl(trylast=True)
def pytest_runtest_teardown(item, nextitem):
    """Fail loudly if a test left a hollow module husk in ``sys.modules``.

    ``trylast`` so this runs AFTER the runner's own teardown phase (fixture
    finalizers, ``monkeypatch`` undo) — a properly-scoped stub is already
    restored by the time we look, so only genuine, unrestored leaks trip the
    guard.
    """
    for _name, _sentinel in _HUSK_SENTINELS.items():
        _mod = sys.modules.get(_name)
        if _mod is not None and not hasattr(_mod, _sentinel):
            sys.modules.pop(_name, None)  # self-heal so the next test runs clean
            pytest.fail(
                f"{item.nodeid} left a hollow '{_name}' in sys.modules "
                f"(a bare stub missing '{_name}.{_sentinel}'), which poisons "
                f"the next real 'import {_name}'. Some test installed a "
                f"types.ModuleType('{_name}') husk without restoring the "
                f"original. Scope the stub and restore only that key "
                f"(sys.modules.pop('{_name}', None) in a finally), or use "
                f"monkeypatch.setitem so it is undone automatically.",
                pytrace=False,
            )


# ---------------------------------------------------------------------------
# Layer 4 — optional real-Postgres ``db_pool`` fixture
# ---------------------------------------------------------------------------
#
# Some service tests need to roundtrip SQL against a real Postgres (e.g.
# tests that exercise CHECK constraints, UNIQUE indexes, or transactional
# behavior — anything a mock pool would silently let through). These tests
# request the ``db_pool`` fixture below.
#
# Mirrors the integration_db tier's skip pattern: if no live Postgres DSN
# resolves, the whole module is skipped at fixture time so unit-only CI
# runners don't blow up.


def _bootstrap_resolve_dsn() -> str | None:
    """Resolve the DSN through the brain's canonical resolver (bootstrap.toml, then
    the env); None when nothing resolves. ``poindexter.brain`` imports from the
    backend root like every other package -- no sys.path walk (poindexter#1046).
    """
    try:
        from poindexter.brain.bootstrap import resolve_database_url
        return resolve_database_url()
    except Exception:
        return None


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def _db_pool_session():
    """Session-scoped asyncpg pool against a disposable test database.

    Creates a fresh ``poindexter_unit_<hex>`` database, runs every
    migration in ``services/migrations/`` against it, and yields a pool.
    Drops the database at session teardown.

    Skips the test if no live Postgres DSN is reachable.
    """
    import asyncpg

    base = _bootstrap_resolve_dsn()
    if not base or base == "postgresql://test:test@localhost/test":
        pytest.skip(
            "No live Postgres DSN configured — db_pool fixture requires a reachable DB"
        )

    parsed = urlparse(base)
    admin_dsn = urlunparse(parsed._replace(path="/postgres"))
    test_db_name = f"poindexter_unit_{secrets.token_hex(6)}"
    test_dsn = urlunparse(parsed._replace(path=f"/{test_db_name}"))

    # The bootstrap DSN may resolve (e.g. points at a Docker-mapped port) but
    # the server isn't actually reachable when Docker is down. Treat that the
    # same as "no DSN configured" — skip rather than ERROR every db-backed test.
    try:
        admin = await asyncpg.connect(admin_dsn)
    except (OSError, asyncpg.exceptions.PostgresError) as exc:
        pytest.skip(
            f"Postgres unreachable at {admin_dsn} ({exc!r}) — "
            "db_pool fixture requires a running DB"
        )
    try:
        await admin.execute(f"DROP DATABASE IF EXISTS {test_db_name}")
        await admin.execute(f"CREATE DATABASE {test_db_name}")
    finally:
        await admin.close()

    # Install extensions before the baseline migration runs. CREATE
    # EXTENSION needs ownership of the database, which a worker-level
    # connection in this DSN already has. poindexter#328 deleted
    # ``infrastructure/local-db/init.sql`` — the schema it created is
    # owned by ``0000_baseline.schema.sql`` + the migrations runner.
    fresh = await asyncpg.connect(test_dsn)
    try:
        await fresh.execute("CREATE EXTENSION IF NOT EXISTS vector")
        await fresh.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
        await fresh.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
        await fresh.execute("CREATE EXTENSION IF NOT EXISTS pg_stat_statements")
    finally:
        await fresh.close()

    pool = await asyncpg.create_pool(test_dsn, min_size=1, max_size=4)
    try:
        from poindexter.services.migrations import run_migrations

        class _StubService:
            def __init__(self, pool):
                self.pool = pool

        ok = await run_migrations(_StubService(pool))
        if not ok:
            pytest.fail("Migrations failed against the unit-tier test DB")

        try:
            yield pool
        finally:
            await pool.close()
    finally:
        admin = await asyncpg.connect(admin_dsn)
        try:
            await admin.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = $1 AND pid <> pg_backend_pid()",
                test_db_name,
            )
            await admin.execute(f"DROP DATABASE IF EXISTS {test_db_name}")
        finally:
            await admin.close()


@pytest_asyncio.fixture(loop_scope="session")
async def db_pool(_db_pool_session):
    """Function-scoped wrapper around the session pool that wipes niche
    tables after each test so cross-test slug collisions don't leak.

    Tests just request ``db_pool`` — yields the same underlying pool, but
    handles cleanup transparently.
    """
    try:
        yield _db_pool_session
    finally:
        async with _db_pool_session.acquire() as conn:
            # Cascade-delete every test-created niche while leaving the
            # baseline-seeded ``dev_diary`` row in place — tests that
            # validate the seed (test_dev_diary_niche.py) need it
            # present every time, not freshly truncated. Pre-squash this
            # was ``TRUNCATE niches CASCADE`` because the fixture
            # re-imported migration 0134 to recreate the seed; that
            # migration file is now part of 0000_baseline and only runs
            # at session setup, so we keep the row instead of replaying.
            try:
                await conn.execute(
                    "DELETE FROM niches WHERE slug NOT IN ('dev_diary')"
                )
            except Exception:
                pass


# ---------------------------------------------------------------------------
# Layer 5 — AppContainer fixture (SiteConfig DI migration PR 2)
# ---------------------------------------------------------------------------
#
# Opt-in baseline ``AppContainer`` for tests that want one without going
# all the way to the real ``build_container(real_pool)`` bootstrap path.
# Tests that need a real container with real services should construct
# their own via ``services.bootstrap.build_container`` against a fixture
# pool.
#
# NOT autouse — most existing tests don't touch the container, and
# poking it into every fixture chain would force the module-level
# ``services.container`` import on tests that intentionally stub
# ``services``-tree modules.


@pytest.fixture(scope="session")
def default_container():
    """A baseline :class:`AppContainer` for tests that need one.

    Constructed with an empty :class:`SiteConfig` (override via
    ``SiteConfig(initial_config=...)`` per-test) and a mock pool. Tests
    that need real wiring should construct their own via
    ``services.bootstrap.build_container(real_pool)`` against the
    ``db_pool`` fixture above.
    """
    from unittest.mock import MagicMock

    from poindexter.services.container import AppContainer
    from poindexter.services.site_config import SiteConfig

    return AppContainer(site_config=SiteConfig(), pool=MagicMock(name="default_container.pool"))


@pytest.fixture(scope="session")
def repo_root() -> Path:
    """Session-scoped fixture that returns the repo root path.

    Delegates to :func:`find_repo_root` so tests never hard-code a
    ``parents[N]`` depth.  Prefer this fixture in test functions/methods;
    use ``find_repo_root(Path(__file__))`` at module level where a fixture
    parameter is not available.
    """
    return find_repo_root()


# ---------------------------------------------------------------------------
# Network egress guard (Glad-Labs/poindexter#1011)
# ---------------------------------------------------------------------------
#
# WHY. CI runs in containers on the operator box, so a unit test that opens a
# socket reaches the REAL services — Postgres on 5433, image-gen on 9836, the
# wan server, even api.telegram.org. Such a test stops grading the code and
# starts grading whatever the pipeline happens to be doing. That is not
# hypothetical: `_fit_hero_dims_to_free_vram` tests patched a FALLBACK seam
# while the code asked a live wan server first, so they passed at ~20GB free
# and failed at ~4.5GB — read as flakiness for weeks, blocked a PR, and cost a
# full debugging session (glad-labs-stack#3193).
#
# WHY A RATCHET, NOT A BAN. A full-suite probe on 2026-08-13 found 95 such
# tests across 27 files. Failing them all at once would be unlandable, so this
# follows the house pattern already used by lint_silent_excepts /
# adapter_purity_lint / bandit_lint: baseline what exists, forbid anything new,
# and let the baseline only shrink. Burn-down is per-file — stub the seam, then
# lower the count in network_egress_baseline.txt.
#
# WHY LOOPBACK COUNTS. 127.0.0.1 is the whole problem here; the services under
# test run locally. A guard that allowed loopback would allow the exact
# coupling this exists to stop.
#
# WHY SOME TARGETS OUTRANK THE BASELINE. The CI runners are containers on the
# PRODUCTION compose network, so a compose service name is the live sidecar. A
# baselined render test hard-unloaded the real image-gen server ~11 times per
# CI job until 2026-09-25, and made it exit at least 9 times in 30 days. Those
# names, and the GPU services' host ports, are refused for every test: see
# "Production endpoints" in tests/unit/_egress_guard.py.

# The exception + baseline loader live in tests/unit/_egress_guard.py, NOT here:
# pytest imports a conftest under its own module name, so `from
# tests.unit.conftest import UnitTestNetworkEgress` in a test yields a SECOND
# class object and `pytest.raises` silently misses. Same dual-identity trap as
# glad-labs-stack#3155. One module, one class.
from tests.unit._egress_guard import (  # noqa: E402
    EGRESS_REPORT_PREFIX,
    UnitTestNetworkEgress,
    display_host,
    guard_is_enforcing,
    load_egress_baseline,
    load_production_endpoints,
    production_refusal_message,
    record_egress,
    report_sink,
)

_EGRESS_ALLOWED = load_egress_baseline()
_PRODUCTION = load_production_endpoints()


@pytest.fixture(autouse=True)
def _no_network_egress(request, monkeypatch):
    """Fail a unit test that opens a socket, unless its file is baselined.

    Escape hatch for a test that must genuinely talk to a socket (e.g. one
    exercising a real local server it started itself):

        @pytest.mark.allow_network

    Neither the baseline nor the marker covers a PRODUCTION endpoint (a compose
    service name, or a GPU service's host port). Those are refused for every
    test, at name resolution as well as at connect.
    """
    import socket

    node_path = request.node.nodeid.split("::")[0]
    # Report mode deliberately IGNORES the baseline and the marker: a harvest
    # wants every offender, including the ones already known, or a regenerated
    # baseline would silently drop everything currently on it.
    grandfathered = guard_is_enforcing() and bool(
        request.node.get_closest_marker("allow_network") or node_path in _EGRESS_ALLOWED
    )

    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex
    real_create = socket.create_connection
    real_getaddrinfo = socket.getaddrinfo
    real_gethostbyname = socket.gethostbyname
    real_gethostbyname_ex = socket.gethostbyname_ex

    def _refuse_production(host, port, *, at_resolution: bool):
        if not guard_is_enforcing():
            # Report mode records a production target and then fails it the
            # way the host does (an unresolvable name, a refused port) with an
            # ordinary exception the code under test already handles. It never
            # lets it through: a harvest run on the CI runner would otherwise
            # do exactly the damage this refusal exists to stop.
            record_egress(request.node.nodeid, host, port)
            shown = display_host(host)
            if at_resolution:
                raise socket.gaierror(socket.EAI_NONAME, f"{shown}: production endpoint refused")
            raise ConnectionRefusedError(f"{shown}:{port}: production endpoint refused")
        raise UnitTestNetworkEgress(production_refusal_message(request.node.nodeid, host, port))

    def _refuse(addr):
        # AF_UNIX / odd address shapes are local IPC, not egress — let them by.
        if not (isinstance(addr, tuple) and len(addr) >= 2):
            return
        host, port = addr[0], addr[1]
        if _PRODUCTION.is_host(host) or _PRODUCTION.is_port(port):
            _refuse_production(host, port, at_resolution=False)
        if grandfathered:
            return
        if not guard_is_enforcing():
            # Report mode: record and let the connection proceed, so a whole CI
            # run surfaces its egress in one pass instead of one step at a time.
            record_egress(request.node.nodeid, host, port)
            return
        raise UnitTestNetworkEgress(
            f"{request.node.nodeid} opened a network connection to "
            f"{host}:{port}.\n"
            "Unit tests must not touch the network — on this box that reaches "
            "the REAL Postgres / image-gen / wan server, so the test grades "
            "live state instead of the code (poindexter#1011).\n"
            "Fix: stub the seam the code reaches through. Note it may not be "
            "the one you expect — patch the FIRST call in the chain, not a "
            "fallback (see glad-labs-stack#3193).\n"
            "If the socket is genuinely intended, mark the test "
            "@pytest.mark.allow_network."
        )

    def _resolve_guard(host, port=None):
        # A compose name fails DNS on the host and resolves to the live
        # container in CI, so refusing it HERE is what makes the two agree.
        if _PRODUCTION.is_host(host):
            _refuse_production(host, port, at_resolution=True)

    def _connect(self, addr, *a, **k):
        _refuse(addr)
        return real_connect(self, addr, *a, **k)

    def _connect_ex(self, addr, *a, **k):
        _refuse(addr)
        return real_connect_ex(self, addr, *a, **k)

    def _create_connection(addr, *a, **k):
        _refuse(addr)
        return real_create(addr, *a, **k)

    def _getaddrinfo(host, port, *a, **k):
        _resolve_guard(host, port)
        return real_getaddrinfo(host, port, *a, **k)

    def _gethostbyname(host):
        _resolve_guard(host)
        return real_gethostbyname(host)

    def _gethostbyname_ex(host):
        _resolve_guard(host)
        return real_gethostbyname_ex(host)

    monkeypatch.setattr(socket.socket, "connect", _connect, raising=False)
    monkeypatch.setattr(socket.socket, "connect_ex", _connect_ex, raising=False)
    monkeypatch.setattr(socket, "create_connection", _create_connection, raising=False)
    monkeypatch.setattr(socket, "getaddrinfo", _getaddrinfo, raising=False)
    monkeypatch.setattr(socket, "gethostbyname", _gethostbyname, raising=False)
    monkeypatch.setattr(socket, "gethostbyname_ex", _gethostbyname_ex, raising=False)
    yield

def pytest_sessionstart(session):  # noqa: ARG001
    """Truncate the report sink so a run cannot inherit an older run's results.

    ``record_egress`` APPENDS, and the sink is a fixed path
    (``/tmp/egress_report.txt`` by default). Without this, a second report-mode
    run shows the union of both — so a test you have just FIXED still appears
    in the summary, and a file you have just broken hides among old lines.
    Measured the confusing way round: a cleared-then-rerun file reported 52
    stale pairs and 0 real ones.

    Enforce mode leaves the file alone; it neither reads nor writes it.
    """
    if guard_is_enforcing():
        return
    try:
        report_sink().unlink(missing_ok=True)
    except OSError:
        # A sink we cannot clear is worse than none, but it must not stop a
        # run whose entire purpose is gathering information.
        pass




def pytest_terminal_summary(terminalreporter, exitstatus, config):
    """Surface report-mode findings where CI can actually see them.

    Terminal-summary output is not swallowed by pytest's per-test capture, and
    under xdist this hook runs on the controller — so it prints the union of
    every worker's appended lines.
    """
    if guard_is_enforcing():
        return
    sink = report_sink()
    if not sink.exists():
        return
    try:
        lines = sorted(set(sink.read_text(encoding="utf-8").splitlines()))
    except OSError:
        return
    if lines:
        terminalreporter.write_line("")
        terminalreporter.write_line(
            f"{EGRESS_REPORT_PREFIX}-SUMMARY {len(lines)} offending (test, target) pair(s):"
        )
        for line in lines:
            terminalreporter.write_line(line)
