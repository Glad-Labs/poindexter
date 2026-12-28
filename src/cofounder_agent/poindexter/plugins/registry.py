"""Plugin registry — discover plugins via setuptools entry_points.

No custom registry, no decorators, no pkgutil auto-imports. We use
``importlib.metadata.entry_points()`` — the same mechanism pytest,
click, and flask use.

**18 entry-point groups** are wired here (see ``ENTRY_POINT_GROUPS``
below — that dict is the source of truth, not this docstring). 17 are
capability plugins (Tap, Stage, Reviewer, Adapter, Provider, …) and
the 18th is ``modules`` — the Module v1 group (Glad-Labs/poindexter#490),
the unit of business-function composition. See ``plugins/module.py``
and ``docs/architecture/module-v1.md`` for the Module Protocol; this
file's ``get_modules()`` accessor is the registry side.

Each plugin package declares its contributions in its ``pyproject.toml``:

.. code:: toml

    [project.entry-points."poindexter.taps"]
    gitea = "poindexter_tap_gitea:GiteaTap"

At runtime Poindexter discovers them:

.. code:: python

    from poindexter.plugins.registry import get_taps
    for tap in get_taps():
        ...

Each ``get_*`` function returns *instances*, not classes — the entry_point
target is called with no arguments to instantiate the plugin. Plugins that
need more than parameterless construction should expose a factory function
as their entry_point target.

Results are cached for the lifetime of the process; call
:func:`clear_registry_cache` in tests or after a ``pip install`` if you
need to re-discover.
"""

from __future__ import annotations

import importlib
import logging
import re
from collections.abc import Iterable
from functools import cache
from importlib.metadata import EntryPoint, entry_points
from pathlib import Path
from typing import Any

from poindexter.services.module_paths import resolve_module_path

logger = logging.getLogger(__name__)


_MODULE_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")
"""Module names must be a lowercase slug — used as a Grafana folder
name, MCP namespace prefix, DB-migration prefix, and HTTP route
prefix. Same constraints as Python package names but stricter
(no uppercase, no dashes).
"""


# Canonical entry_point group names. Kept as module-level constants so
# plugin authors can reference them and stay in sync. Being listed here does
# not mean a group is loaded: docs/architecture/plugin-architecture.md says
# which ones are, and test_registry_loaded_groups.py holds it to the code.
ENTRY_POINT_GROUPS: dict[str, str] = {
    "taps": "poindexter.taps",
    "probes": "poindexter.probes",
    "jobs": "poindexter.jobs",
    "stages": "poindexter.stages",
    "reviewers": "poindexter.reviewers",
    "adapters": "poindexter.adapters",
    "providers": "poindexter.providers",
    "packs": "poindexter.packs",
    "llm_providers": "poindexter.llm_providers",
    "topic_sources": "poindexter.topic_sources",
    "image_providers": "poindexter.image_providers",
    "audio_gen_providers": "poindexter.audio_gen_providers",
    "video_providers": "poindexter.video_providers",
    "tts_providers": "poindexter.tts_providers",
    "caption_providers": "poindexter.caption_providers",
    "publish_adapters": "poindexter.publish_adapters",
    "media_compositors": "poindexter.media_compositors",
    # Module v1 (Glad-Labs/poindexter#490) — bundles the lower-level
    # plugin contributions into installable, versioned business
    # functions. See docs/architecture/module-v1.md.
    "modules": "poindexter.modules",
}


class ModuleDiscoveryError(RuntimeError):
    """Raised when an in-tree module directory is present but fails to
    load or validate. In-tree modules are first-party code, so a broken
    one is a real bug that must fail loud (feedback_no_silent_defaults) —
    unlike entry-point (third-party) modules, which are dropped-and-warned
    by ``_validate_modules``."""


_INTREE_MODULES_IMPORT_ROOT = "poindexter.modules"
"""Import root for in-tree business modules (e.g. ``modules.content``).
The worker/CLI run with ``src/cofounder_agent`` on ``sys.path``, so this is
a top-level package."""


def _intree_modules_path() -> Path:
    """Filesystem path of the in-tree ``modules`` package."""
    pkg = importlib.import_module(resolve_module_path(_INTREE_MODULES_IMPORT_ROOT))
    return Path(pkg.__path__[0])


def _intree_module_names() -> list[str]:
    """List in-tree module slugs — every ``modules/<name>/`` directory
    that contains a ``<name>_module.py`` and whose name is a valid module
    slug. This is the single presence signal: a name appears here iff its
    package directory is on disk. Tests monkeypatch this to simulate a
    stripped mirror.
    """
    base = _intree_modules_path()
    names: list[str] = []
    for entry in sorted(base.iterdir()):
        if not entry.is_dir():
            continue
        if entry.name.startswith(("_", ".")):
            continue
        if not _MODULE_NAME_RE.match(entry.name):
            continue
        if not (entry / f"{entry.name}_module.py").exists():
            continue
        names.append(entry.name)
    return names


def _load_intree_module(name: str) -> Any:
    """Import ``modules.<name>.<name>_module`` and instantiate its Module
    class. The class is found via the module's ``__all__`` (both shipped
    modules declare it) with a fallback to the first class defined in the
    file that exposes a ``manifest`` method."""
    mod = importlib.import_module(
        resolve_module_path(f"{_INTREE_MODULES_IMPORT_ROOT}.{name}.{name}_module")
    )
    cls = None
    exported = getattr(mod, "__all__", None)
    if exported:
        cls = getattr(mod, exported[0], None)
    if cls is None or not hasattr(cls, "manifest"):
        for obj in vars(mod).values():
            if (
                isinstance(obj, type)
                and obj.__module__ == mod.__name__
                and hasattr(obj, "manifest")
            ):
                cls = obj
                break
    if cls is None:
        raise ModuleDiscoveryError(
            f"in-tree module {name!r}: no Module class with a manifest() "
            f"method found in {mod.__name__}"
        )
    return cls()


def _load_intree_module_jobs(name: str) -> list[Any]:
    """Return the module-owned jobs declared in
    ``modules/<name>/jobs/__init__.py`` as a ``JOBS`` list. A module
    without a ``jobs`` package contributes none.

    Only the *absence* of the module's own ``jobs`` package is treated as
    "no jobs" — a ``jobs`` package that IS present but whose import chain
    is broken (e.g. a broken ``from .<job_module> import ...``) re-raises
    so ``_scan_intree_modules`` wraps it into a loud ``ModuleDiscoveryError``
    rather than silently dropping the job (feedback_no_silent_defaults)."""
    jobs_pkg_path = f"{_INTREE_MODULES_IMPORT_ROOT}.{name}.jobs"
    try:
        jobs_pkg = importlib.import_module(jobs_pkg_path)
    except ModuleNotFoundError as exc:
        # The jobs package itself is absent → no jobs. A DIFFERENT missing
        # name means a broken inner import → real bug, let it propagate.
        if exc.name == jobs_pkg_path:
            return []
        raise
    return [job_cls() for job_cls in getattr(jobs_pkg, "JOBS", [])]


def _scan_intree_modules() -> dict[str, list[Any]]:
    """Discover in-tree modules (and their owned jobs) by directory scan.

    Returns ``{"modules": [...], "jobs": [...]}``. A directory listed by
    ``_intree_module_names`` that fails to load raises
    ``ModuleDiscoveryError`` (present-but-broken = loud); an absent
    directory is simply never listed (expected-absent = silent, but the
    final discovered set is logged).

    If the ``modules`` package itself is not on ``sys.path`` (e.g.
    lightweight satellite runners like auto-embed that ship only
    ``services/taps/``) the scan returns empty lists rather than
    crashing — absent-root is not the same as present-but-broken."""
    try:
        names = _intree_module_names()
    except ImportError:
        logger.debug("module discovery: 'modules' package absent — skipping in-tree scan")
        return {"modules": [], "jobs": []}
    modules_out: list[Any] = []
    jobs_out: list[Any] = []
    for name in names:
        try:
            modules_out.append(_load_intree_module(name))
            jobs_out.extend(_load_intree_module_jobs(name))
        except ModuleDiscoveryError:
            raise
        except Exception as exc:  # noqa: BLE001 - re-raised as loud domain error
            raise ModuleDiscoveryError(
                f"in-tree module {name!r} is present but failed to load: "
                f"{type(exc).__name__}: {exc}"
            ) from exc
    logger.debug(
        "module discovery: in-tree modules=%s jobs=%s",
        [m.manifest().name for m in modules_out],
        [getattr(j, "name", "?") for j in jobs_out],
    )
    return {"modules": modules_out, "jobs": jobs_out}


def _load_group(group: str) -> list[Any]:
    """Load every entry_point in ``group``, instantiate each, and return
    the resulting objects.

    Entry_points that fail to import or instantiate are logged and
    skipped — one broken plugin must not block discovery of the others.
    """
    try:
        # Python 3.10+: entry_points() accepts a group kwarg.
        eps: Iterable[EntryPoint] = entry_points(group=group)
    except TypeError:
        # Fallback for older 3.9 shape, just in case.
        all_eps = entry_points()
        eps = all_eps.get(group, []) if isinstance(all_eps, dict) else []

    instances: list[Any] = []
    for ep in eps:
        try:
            target = ep.load()
        except Exception as e:
            logger.exception(
                "plugin discovery: failed to load %s entry_point %r: %s",
                group, ep.name, e,
            )
            continue
        try:
            instance = target() if callable(target) else target
        except Exception as e:
            logger.exception(
                "plugin discovery: failed to instantiate %s plugin %r: %s",
                group, ep.name, e,
            )
            continue
        instances.append(instance)
    return instances


@cache
def _cached(group: str) -> tuple[Any, ...]:
    """Cached tuple wrapper around ``_load_group``.

    Tuple return so ``lru_cache`` works (lists are unhashable — though
    that doesn't affect the cache key here, keeping it a tuple means
    callers can't mutate the cached list by accident).
    """
    return tuple(_load_group(group))


def _dedup_key(inst: Any) -> Any:
    """De-dup identity for a discovered plugin/module instance.

    Capability plugins (LLMProvider, Tap, Stage, …) carry a ``.name``
    attribute, so that's the key — the entry_point copy and the core-sample
    copy collapse to one entry (entry_point wins, see ``_merge_with_core_samples``).

    ``Module`` instances are the exception: their canonical slug lives on
    ``manifest().name``, not a ``.name`` attribute (see ``_validate_modules``).
    Falling back to ``manifest().name`` keeps Modules on the same de-dup path
    as everything else. Without it a Module keys on ``id()`` — which never
    collides across the two discovery sources — so ``content`` / ``finance``
    survived twice and tripped the 'duplicate module' WARNING in
    ``_validate_modules`` on every boot once the package was editable-installed.
    """
    name = getattr(inst, "name", None)
    if isinstance(name, str) and name:
        return name
    manifest_fn = getattr(inst, "manifest", None)
    if callable(manifest_fn):
        try:
            mname = getattr(manifest_fn(), "name", None)
        except Exception:
            mname = None
        if isinstance(mname, str) and mname:
            return mname
    return id(inst)


def _merge_with_core_samples(group_key: str, ep_group: str) -> list[Any]:
    """Merge entry_point-discovered plugins with imperatively-loaded
    core samples.

    Background: this project's poetry packaging doesn't (yet) install
    the backend as an editable distribution inside the worker image, so
    the entry_points the pyproject declares are not actually visible to
    ``importlib.metadata.entry_points()`` at runtime. The fallback is
    the imperative ``get_core_samples()`` list. Without merging here,
    every consumer that calls a typed getter (``get_llm_providers()``,
    ``get_topic_sources()``, etc.) silently sees an empty list — which
    is how niche topic discovery has been quietly broken.

    De-dup is by :func:`_dedup_key` (``.name`` attribute, falling back to
    ``manifest().name`` for Modules): an entry_point instance with the same
    key as a core sample wins, so third-party overrides still take precedence
    once the package is editable-installed. Modules MUST share this path or
    they survive twice and warn — see :func:`_dedup_key`.
    """
    ep_instances = list(_cached(ep_group))
    samples = get_core_samples().get(group_key, [])
    by_name: dict[Any, Any] = {}
    for inst in samples:
        by_name[_dedup_key(inst)] = inst
    for inst in ep_instances:
        by_name[_dedup_key(inst)] = inst
    return list(by_name.values())


def get_taps() -> list[Any]:
    """Return all registered Tap instances."""
    return _merge_with_core_samples("taps", ENTRY_POINT_GROUPS["taps"])


def get_probes() -> list[Any]:
    """Return all registered Probe instances."""
    return _merge_with_core_samples("probes", ENTRY_POINT_GROUPS["probes"])


def get_jobs() -> list[Any]:
    """Return all registered Job instances."""
    return _merge_with_core_samples("jobs", ENTRY_POINT_GROUPS["jobs"])


def get_stages() -> list[Any]:
    """Return all registered Stage instances (excluding specializations)."""
    return _merge_with_core_samples("stages", ENTRY_POINT_GROUPS["stages"])


def get_reviewers() -> list[Any]:
    """Return all registered Reviewer instances."""
    return _merge_with_core_samples("reviewers", ENTRY_POINT_GROUPS["reviewers"])


def get_adapters() -> list[Any]:
    """Return all registered Adapter instances."""
    return _merge_with_core_samples("adapters", ENTRY_POINT_GROUPS["adapters"])


def get_providers() -> list[Any]:
    """Return all registered Provider instances."""
    return _merge_with_core_samples("providers", ENTRY_POINT_GROUPS["providers"])


def get_packs() -> list[Any]:
    """Return all registered Pack instances."""
    return _merge_with_core_samples("packs", ENTRY_POINT_GROUPS["packs"])


def get_llm_providers() -> list[Any]:
    """Return every registered LLMProvider — entry_points + core samples.

    Merges entry_points-discovered plugins with the imperatively-loaded
    core samples (``ollama_native``, ``openai_compat``, ``litellm``,
    etc.). Without the merge this returned ``[]`` in every development
    checkout because ``poetry install`` is never run on the package
    itself, leaving ``importlib.metadata.entry_points`` empty — which
    silently broke embedding writes, niche topic discovery, cross-model
    QA, and image semantic queries.

    On name conflict the entry_points instance wins, so installed
    plugin distributions still override the in-tree default.
    """
    return _merge_with_core_samples("llm_providers", ENTRY_POINT_GROUPS["llm_providers"])


def get_all_llm_providers() -> list[Any]:
    """Backward-compat alias for :func:`get_llm_providers`.

    Predates the registry-merge fix (poindexter#220) — when
    ``get_llm_providers`` returned entry_points-only and silently
    produced empty lists, this function was added as the merged view
    that production should use. The merge now lives inside
    ``get_llm_providers`` itself, so the two return the same list.
    Kept as an alias so any test or third-party code calling this
    name keeps working.
    """
    return get_llm_providers()


def get_topic_sources() -> list[Any]:
    """Return all registered TopicSource instances."""
    return _merge_with_core_samples("topic_sources", ENTRY_POINT_GROUPS["topic_sources"])


def get_image_providers() -> list[Any]:
    """Return all registered ImageProvider instances."""
    return _merge_with_core_samples("image_providers", ENTRY_POINT_GROUPS["image_providers"])


def get_audio_gen_providers() -> list[Any]:
    """Return all registered AudioGenProvider instances."""
    return _merge_with_core_samples(
        "audio_gen_providers", ENTRY_POINT_GROUPS["audio_gen_providers"],
    )


def get_video_providers() -> list[Any]:
    """Return all registered VideoProvider instances."""
    return _merge_with_core_samples("video_providers", ENTRY_POINT_GROUPS["video_providers"])


def get_tts_providers() -> list[Any]:
    """Return all registered TTSProvider instances."""
    return _merge_with_core_samples("tts_providers", ENTRY_POINT_GROUPS["tts_providers"])


def get_caption_providers() -> list[Any]:
    """Return all registered CaptionProvider instances."""
    return _merge_with_core_samples(
        "caption_providers", ENTRY_POINT_GROUPS["caption_providers"],
    )


def get_publish_adapters() -> list[Any]:
    """Return all registered PublishAdapter instances."""
    return _merge_with_core_samples(
        "publish_adapters", ENTRY_POINT_GROUPS["publish_adapters"],
    )


def get_media_compositors() -> list[Any]:
    """Return all registered MediaCompositor instances."""
    return _merge_with_core_samples(
        "media_compositors", ENTRY_POINT_GROUPS["media_compositors"],
    )


def _validate_modules(modules: list[Any]) -> list[Any]:
    """Drop modules whose manifest is malformed. Logs a warning per
    drop so a typo in a downstream package's manifest doesn't silently
    disappear from ``poindexter modules list``.

    Validation rules (Phase 1):
    - ``manifest()`` callable + returns a ``ModuleManifest``
    - ``manifest().name`` matches ``_MODULE_NAME_RE``
    - No two surviving modules share a name (first-discovered wins;
      collisions log a warning)
    """
    from poindexter.plugins.module import ModuleManifest

    valid: list[Any] = []
    seen_names: set[str] = set()
    for mod in modules:
        manifest_fn = getattr(mod, "manifest", None)
        if not callable(manifest_fn):
            logger.warning(
                "plugins.registry: dropping module %r — no callable "
                "manifest() method",
                mod,
            )
            continue
        try:
            m = manifest_fn()
        except Exception as exc:
            logger.warning(
                "plugins.registry: dropping module %r — manifest() "
                "raised %s: %s",
                mod, type(exc).__name__, exc,
            )
            continue
        if not isinstance(m, ModuleManifest):
            logger.warning(
                "plugins.registry: dropping module %r — manifest() "
                "returned %s, expected ModuleManifest",
                mod, type(m).__name__,
            )
            continue
        if not _MODULE_NAME_RE.match(m.name):
            logger.warning(
                "plugins.registry: dropping module %r — manifest name "
                "%r does not match %s",
                mod, m.name, _MODULE_NAME_RE.pattern,
            )
            continue
        if m.name in seen_names:
            logger.warning(
                "plugins.registry: dropping duplicate module %r — "
                "name %r already registered (first-discovered wins)",
                mod, m.name,
            )
            continue
        seen_names.add(m.name)
        valid.append(mod)
    return valid


def get_modules() -> list[Any]:
    """Return all ``Module`` instances discovered via the
    ``poindexter.modules`` entry-point group, filtered to those with
    valid manifests.

    Merges entry_points-discovered modules with core-sample modules
    (registered imperatively in ``get_core_samples()``). The merge
    matches the pattern every other ``get_*`` accessor uses — see
    ``_merge_with_core_samples``. Without the merge, in-tree modules
    that haven't gone through ``pip install`` are invisible to the
    boot loader.

    Validation drops modules whose manifest is malformed; see
    ``_validate_modules`` for the rules.

    Results are cached for the process lifetime. Call
    ``clear_registry_cache`` after a ``pip install`` if you need to
    re-discover.

    See ``docs/architecture/module-v1.md``.
    """
    return _validate_modules(
        _merge_with_core_samples("modules", ENTRY_POINT_GROUPS["modules"])
    )


# ---------------------------------------------------------------------------
# Core sample plugins — registered imperatively because entry_points discovery
# does not work in the container images. This is LOAD-BEARING IN PRODUCTION;
# do not remove it on the assumption that entry_points cover it.
#
# Measured 2026-07-28:
#   poetry venv (host/dev)  -> `poindexter-backend` installed;
#                              entry_points: taps 8, jobs 26, llm_providers 3
#   poindexter-prefect-worker -> NO distribution installed;
#                              entry_points: 0 in every group
#
# The images build with `poetry install --no-root`, so no distribution
# metadata exists and `importlib.metadata.entry_points()` returns nothing.
# The three blockers that force --no-root are spelled out in
# src/cofounder_agent/Dockerfile above that install line — that is the real
# explanation. (This comment used to say "see pyproject.toml note"; there is
# no such note there, only the entry-point declarations themselves.)
#
# THIRD-PARTY PLUGINS STILL WORK — do not "fix" this by installing the root
# package. The zero above means only that nothing third-party is installed and
# our own package is --no-root; the discovery mechanism itself is healthy. A
# pip-installed plugin declares its OWN module path (``my_plugin.tap:MyTap``),
# which never touches the ``cofounder_agent`` namespace. Verified 2026-07-28 by
# pip-installing a throwaway distribution into a container off this image:
# ``entry_points(group="poindexter.taps")`` returned it and ``.load()``
# succeeded.
#
# Installing the root package here would be actively HARMFUL. The images lay
# the tree out flat at /app (PYTHONPATH=/app) and 1,175 files import flat
# (``from services.x``, ``from plugins.x``), while the entry-point values are
# package-qualified (``cofounder_agent.plugins...``). Installing the
# distribution would add a SECOND copy under site-packages, so sys.modules
# would hold ``plugins.registry`` and ``cofounder_agent.plugins.registry`` as
# distinct objects over different files — duplicating every @cache and
# singleton in this module (get_core_samples, _cached) and in AppContainer /
# SiteConfig. That split already exists on the host, where the editable
# install resolves ``cofounder_agent.*`` to the MAIN checkout while flat
# imports resolve to the cwd — in a worktree they are different trees.
#
# Making the root package installable would therefore require unifying the
# import root first (a 1,175-file flat -> package-qualified migration), and it
# buys nothing, because third-party extension already works.
# ---------------------------------------------------------------------------


@cache
def get_core_samples() -> dict[str, list[Any]]:
    """Discover sample plugins shipped under ``plugins.samples.*``.

    Imports each sample module + instantiates its plugin class. Returns
    a dict keyed by plugin type (``"taps"`` / ``"probes"`` / ``"jobs"`` /
    etc.) so callers that want to merge core samples with entry_point-
    discovered third-party plugins can do so cleanly.

    Import failures are logged + skipped per the same policy as
    ``_load_group()``.

    ``@cache`` (poindexter#851): this runs the full ~100-entry ``_SAMPLES``
    list plus a directory walk (``_scan_intree_modules``) on every call,
    regardless of which single ``group_key`` the caller wants. Every
    embed goes through ``dispatch_embed`` → ``get_provider`` →
    ``get_all_llm_providers`` → here, so an uncached version reran the
    whole list once per *document* — on a large tap backlog that's
    thousands of full rescans, each re-attempting (and re-failing, in
    slimmer sidecar images) every entry, which CPU-storms the caller.
    Callers only ever read the returned dict (``.get()`` / iteration /
    ``list()``-copy), never mutate it in place, so sharing one cached
    instance for the process lifetime is safe. Invalidated alongside
    ``_cached`` by :func:`clear_registry_cache`.
    """
    samples: dict[str, list[Any]] = {k: [] for k in ENTRY_POINT_GROUPS}

    # In-tree business modules + their owned jobs are discovered by
    # directory scan (Module v1 Phase 5) — not hardcoded below — so a
    # stripped private module disappears from every bucket by deleting its
    # package directory alone. See ``_scan_intree_modules`` +
    # ``docs/architecture/2026-06-04-module-visibility-sync-design.md``.
    _scanned = _scan_intree_modules()
    samples["modules"].extend(_scanned["modules"])
    samples["jobs"].extend(_scanned["jobs"])

    _SAMPLES: list[tuple[str, str, str]] = [
        # (plugin_type, module_path, class_name)
        ("taps", "poindexter.plugins.samples.hello_tap", "HelloTap"),
        ("probes", "poindexter.plugins.samples.database_probe", "DatabaseProbe"),
        # NoopJob sample registration removed 2026-06-02 (#936 cleanup) — it
        # was occupying a prod scheduler slot with an hourly no-op. The sample
        # file plugins/samples/noop_job.py is retained as a reference.
        # Core Taps — same imperative load path as samples. Keeps them
        # discoverable in-container without relying on a `pip install .`
        # of the distribution itself (the images install --no-root).
        ("taps", "poindexter.services.taps.memory", "MemoryFilesTap"),
        ("taps", "poindexter.services.taps.published_posts", "PostsTap"),
        ("taps", "poindexter.services.taps.audit", "AuditTap"),
        ("taps", "poindexter.services.taps.brain_knowledge", "BrainKnowledgeTap"),
        ("taps", "poindexter.services.taps.brain_decisions", "BrainDecisionsTap"),
        # GiteaIssuesTap retired 2026-05-08 — Gitea was decommissioned
        # 2026-04-30; the corresponding settings.taps.gitea_issues row
        # is harmless and is left in app_settings for historical reference.
        # Its replacement took 3 months to arrive: nothing kept
        # source_table='issues' current in the meantime, so it sat frozen at
        # the 2026-04-02 backfill until the corpus-staleness panel
        # (poindexter#989) surfaced it. GitHubIssuesTap covers both the
        # public mirror and the private stack repo (poindexter#991).
        ("taps", "poindexter.services.taps.github_issues", "GitHubIssuesTap"),
        ("taps", "poindexter.services.taps.claude_code_sessions", "ClaudeCodeSessionsTap"),
        # OpenClawSQLiteTap — ingests pre-embedded chunks from OpenClaw
        # into pgvector. Registered 2026-05-20 (finding #189): had the
        # pyproject.toml entry_point but was never added here, so it's
        # never run in production despite the seed settings being live.
        ("taps", "poindexter.services.taps.openclaw_sqlite", "OpenClawSQLiteTap"),
        # Core Jobs — apscheduler-driven housekeeping. Ship as imperative
        # loads until the poetry packaging issue is resolved.
        # sync_page_views removed 2026-06-02 (#936 cleanup) — legacy cloud->local
        # copy from the retired two-DB era (poindexter_brain IS prod now), so it
        # could only ever no-op. sync_cloudflare_analytics is the go-forward
        # page_views ingest.
        # CF Analytics Engine → page_views ingest. Closes the 50-day silent
        # gap (page_views beacon broken since 2026-04-09 because the Vercel
        # proxy couldn't reach the local worker). Now: Worker beacon at
        # infrastructure/cloudflare/page-views-beacon/ writes to CF AE; this
        # job pulls every 5 min via the SQL HTTP API.
        (
            "jobs",
            "poindexter.services.jobs.sync_cloudflare_analytics",
            "SyncCloudflareAnalyticsJob",
        ),
        # Sibling CF Analytics Engine ingest — the affiliate-redirect Worker at
        # infrastructure/cloudflare/affiliate-redirect/ writes one AE data point
        # per /go click; this job pulls the affiliate_clicks dataset every 5 min
        # into affiliate_link_clicks and rolls per-code totals into
        # affiliate_links.clicks. Opt-in (affiliate_injection_enabled default
        # false), so it skips quietly when CF isn't configured.
        (
            "jobs",
            "poindexter.services.jobs.sync_affiliate_clicks",
            "SyncAffiliateClicksJob",
        ),
        # Podcast downloads from Cloudflare R2 analytics (2026-10-27): the
        # only first-party record of a listen. Same CF token as page views.
        (
            "jobs",
            "poindexter.services.jobs.sync_podcast_downloads",
            "SyncPodcastDownloadsJob",
        ),
        # Warns before a stored API key reaches its expiry date (2026-10-30):
        # the Lemon Squeezy key expired unannounced on 2026-10-24.
        (
            "jobs",
            "poindexter.services.jobs.check_credential_expiry",
            "CheckCredentialExpiryJob",
        ),
        # CI benchmark ingest (glad-labs-stack#3337 follow-up). The nightly
        # benchmarks workflow measures endpoint latency on a HOSTED runner
        # that can't reach this DB, so this job pulls its
        # benchmark_results.json artifacts via the GitHub API into
        # benchmark_results for the Observability board. Skips quietly until
        # benchmark_ingest_repo is set (fresh-install posture).
        (
            "jobs",
            "poindexter.services.jobs.ingest_benchmark_results",
            "IngestBenchmarkResultsJob",
        ),
        # Stealth-bot sweep for the ingested page_views (the sync job above drops
        # only DECLARED crawler UAs; browser-UA scrapers slip through and inflate
        # the beacon KPI ~10x). Windowed (user_agent, path) flood-cap flags them
        # is_bot=true; reader surfaces read page_views_human. 15-min cadence.
        (
            "jobs",
            "poindexter.services.jobs.flag_bot_page_views",
            "FlagBotPageViewsJob",
        ),
        # Active outage detector for the page-views beacon Worker (the ingest
        # side above goes silent if the Worker is down). POSTs a side-effect-
        # free health ping every 5 min, sets the
        # poindexter_cloudflare_beacon_reachable gauge (→
        # PoindexterCloudflareBeaconDown alert) and emits a finding on failure.
        # Decoupled from refresh_metrics so the external round-trip stays off
        # the /metrics scrape path.
        (
            "jobs",
            "poindexter.services.jobs.probe_cloudflare_beacon",
            "ProbeCloudflareBeaconJob",
        ),
        # Sibling detector for the /go affiliate Worker. Two tiers: an
        # unknown-code request every run exercises config + map load with
        # ZERO Analytics Engine writes (the Worker only logs a click once a
        # target resolves), and a throttled daily request for a real code
        # catches a Worker resolving against a stale or foreign link map.
        # Sets poindexter_affiliate_redirect_healthy (->
        # PoindexterAffiliateRedirectDown) and emits a finding on failure.
        (
            "jobs",
            "poindexter.services.jobs.probe_affiliate_redirect",
            "ProbeAffiliateRedirectJob",
        ),
        # Records this host's public egress IP and emits a finding when it
        # moves. Several integrations (Mercury) authorise by source-IP
        # allowlist, and a re-leased residential WAN address makes them 401
        # in a way indistinguishable from an expired token — this makes the
        # cause legible at the moment it changes.
        (
            "jobs",
            "poindexter.services.jobs.probe_wan_ip_change",
            "ProbeWanIpChangeJob",
        ),
        ("jobs", "poindexter.services.jobs.expire_stale_approvals", "ExpireStaleApprovalsJob"),
        ("jobs", "poindexter.services.jobs.db_backup", "DbBackupJob"),
        ("jobs", "poindexter.services.jobs.render_prometheus_rules", "RenderPrometheusRulesJob"),
        (
            "jobs",
            "poindexter.services.jobs.render_alertmanager_config",
            "RenderAlertmanagerConfigJob",
        ),
        ("jobs", "poindexter.services.jobs.render_grafana_alerts", "RenderGrafanaAlertsJob"),
        ("jobs", "poindexter.services.jobs.postgres_vacuum", "PostgresVacuumJob"),
        ("jobs", "poindexter.services.jobs.check_published_links", "CheckPublishedLinksJob"),
        ("jobs", "poindexter.services.jobs.flag_missing_seo", "FlagMissingSeoJob"),
        ("jobs", "poindexter.services.jobs.fix_missing_seo", "FixMissingSeoJob"),
        ("jobs", "poindexter.services.jobs.generate_post_summaries", "GeneratePostSummariesJob"),
        ("jobs", "poindexter.services.jobs.detect_duplicate_posts", "DetectDuplicatePostsJob"),
        ("jobs", "poindexter.services.jobs.audit_published_quality", "AuditPublishedQualityJob"),
        ("jobs", "poindexter.services.jobs.fix_broken_internal_links", "FixBrokenInternalLinksJob"),
        ("jobs", "poindexter.services.jobs.fix_broken_external_links", "FixBrokenExternalLinksJob"),
        ("jobs", "poindexter.services.jobs.fix_uncategorized_posts", "FixUncategorizedPostsJob"),
        ("jobs", "poindexter.services.jobs.tune_publish_threshold", "TunePublishThresholdJob"),
        ("jobs", "poindexter.services.jobs.verify_published_posts", "VerifyPublishedPostsJob"),
        # Static-export reconciliation — 15-min DB ↔ R2 drift watchdog. The
        # public site reads R2 static/posts/index.json as source of truth;
        # publish_service used to fire export_post as a fire-and-forget asyncio
        # task that died silently when cancelled (Prefect teardown / worker
        # restart), freezing the bucket for days. This job rebuilds the index
        # whenever count or latest-published-at drift between DB and R2.
        (
            "jobs",
            "poindexter.services.jobs.static_export_reconciliation",
            "StaticExportReconciliationJob",
        ),
        # Static-export orphan sweep — retires per-post JSONs whose slug is no
        # longer published (rejected/archived/deleted) by deleting the R2 JSON
        # and busting the /posts/<slug> ISR cache. Without it a takedown leaves
        # a stale soft-404 (HTTP 200 + framework noindex) that Search Console
        # files under "Excluded by noindex" instead of dropping (#1146).
        (
            "jobs",
            "poindexter.services.jobs.static_export_orphan_sweep",
            "StaticExportOrphanSweepJob",
        ),
        # Media-generation reconciliation — sibling watchdog for podcast +
        # video MP3/MP4 assets on R2. Catches the same fire-and-forget
        # anti-pattern that froze the static index, but for media files:
        # the 2026-04-29 → 2026-05-11 silent media outage motivated this
        # job. Self-heals by regenerating missing files, capped per cycle
        # so the GPU/disk don't pile up under backlog.
        (
            "jobs",
            "poindexter.services.jobs.media_reconciliation",
            "MediaReconciliationJob",
        ),
        # Media-FEED reconciliation — the same watchdog one level up:
        # media_reconciliation converges the MP3/MP4 files, this converges the
        # RSS feeds that index them. Every feed rebuild is event-coupled and
        # best-effort (publish_service fires before approval; decide() needs a
        # site_config; podcast_distribute only fires when it delivered a NEW
        # asset), so one dropped event stranded the published feed until some
        # unrelated later event rebuilt it — on 2026-07-18 R2 listed 71 episodes
        # against 100 DB-eligible. Renders the feed, diffs it against the
        # published object, republishes on drift. Refuses to publish a collapsed
        # render (the feed route returns a valid EMPTY feed when its DB query
        # fails) and escalates instead.
        (
            "jobs",
            "poindexter.services.jobs.media_feed_reconciliation",
            "MediaFeedReconciliationJob",
        ),
        # Media orphan sweep — reaps unreferenced images/video/podcast objects
        # from R2 that pile up because image/video keys are UUID-per-regen and
        # nothing else deletes them. Dry-run unless media_orphan_sweep_armed=true;
        # keep-set = non-terminal posts + media_assets + feed XML. Design spec
        # 2026-07-11-r2-media-reaper-design.md.
        (
            "jobs",
            "poindexter.services.jobs.media_orphan_sweep",
            "MediaOrphanSweepJob",
        ),
        # Fan-out candidate prune — ages out the retained featured-fanout
        # candidate images (fanout/**) that image_fanout._retain_candidates
        # writes so judged rows stay checkable. Pure TTL on a prefix we own;
        # deliberately NOT part of media_orphan_sweep, whose keep-set is
        # reference-based and would read every candidate as an orphan.
        (
            "jobs",
            "poindexter.services.jobs.fanout_candidate_prune",
            "FanoutCandidatePruneJob",
        ),
        ("jobs", "poindexter.services.jobs.crosspost_to_devto", "CrosspostToDevtoJob"),
        ("jobs", "poindexter.services.jobs.classify_content_types", "ClassifyContentTypesJob"),
        ("jobs", "poindexter.services.jobs.retry_failed_social_drafts", "RetryFailedSocialDraftsJob"),
        ("jobs", "poindexter.services.jobs.chat_task_watch", "ChatTaskWatchJob"),
        (
            "jobs",
            "poindexter.services.jobs.cancel_orphaned_social_drafts",
            "CancelOrphanedSocialDraftsJob",
        ),
        (
            "jobs",
            "poindexter.services.jobs.backfill_missing_social_drafts",
            "BackfillMissingSocialDraftsJob",
        ),
        (
            "jobs",
            "poindexter.services.jobs.schedule_social_drafts",
            "ScheduleSocialDraftsJob",
        ),
        # Postiz accepts an enqueue (HTTP 200) before the platform publish
        # actually runs — a draft can sit 'posted' on our side while the
        # tweet never existed (X 402 credits-depleted, 2026-08-26). This job
        # closes the loop: ERROR → demote to failed + finding; PUBLISHED →
        # stamp the permalink.
        (
            "jobs",
            "poindexter.services.jobs.sync_postiz_delivery_state",
            "SyncPostizDeliveryStateJob",
        ),
        # SyncProSubscriptionsJob — pay→deliver chain (glad-labs-stack#3216):
        # polls Lemon Squeezy and reconciles GitHub collaborator access on
        # the Pro deliverable repo. No-op until pro_delivery_enabled=true.
        (
            "jobs",
            "poindexter.services.jobs.sync_pro_subscriptions",
            "SyncProSubscriptionsJob",
        ),
        # SyncResendDeliveryEventsJob — the newsletter's receipt feed.
        # campaign_email_logs records that we HANDED a message to Resend;
        # this records what happened to it. Its predecessor was the
        # unreachable POST /api/webhooks/resend route, so receipts stopped
        # 2026-07-19 while sending stayed healthy.
        (
            "jobs",
            "poindexter.services.jobs.sync_resend_delivery",
            "SyncResendDeliveryEventsJob",
        ),
        # ApplyUnsubscribeRequestsJob — drains the edge unsubscribe relay.
        # The click needs public ingress (a human in a mail client); the DB
        # write stays outbound-only. No-op until the relay URL is set.
        (
            "jobs",
            "poindexter.services.jobs.apply_unsubscribe_requests",
            "ApplyUnsubscribeRequestsJob",
        ),
        # SyncNewsletterAudienceJob — the owned copy's producer. The public
        # signup form captures into a Resend segment (the site cannot reach
        # the worker); this pulls it into newsletter_subscribers outbound-only.
        # No-op until resend_audience_id is set.
        (
            "jobs",
            "poindexter.services.jobs.sync_newsletter_audience",
            "SyncNewsletterAudienceJob",
        ),
        # ProbeNewsletterSignupJob — daily end-to-end canary through the
        # public signup endpoint. The only detector that can tell "nobody
        # signed up" from "signups are broken". Off until
        # newsletter_signup_canary_url is set.
        (
            "jobs",
            "poindexter.services.jobs.probe_newsletter_signup",
            "ProbeNewsletterSignupJob",
        ),
        # DrainSentryRelayJob — drains the edge error relay into GlitchTip.
        # Site errors need a public endpoint (browsers and serverless
        # functions send them); the hop into the LAN-only tracker stays
        # outbound-only. No-op until the relay URL is set.
        (
            "jobs",
            "poindexter.services.jobs.drain_sentry_relay",
            "DrainSentryRelayJob",
        ),
        ("jobs", "poindexter.services.jobs.update_utility_rates", "UpdateUtilityRatesJob"),
        ("jobs", "poindexter.services.jobs.rollup_post_performance", "RollupPostPerformanceJob"),
        # One-shot backfill — patches google_* columns on existing
        # post_performance snapshots from external_metrics. Runs every
        # 30d as a maintenance pass; the rollup job above keeps new
        # rows accurate. Glad-Labs/poindexter#27.
        (
            "jobs",
            "poindexter.services.jobs.backfill_post_performance_gsc",
            "BackfillPostPerformanceGscJob",
        ),
        # ReloadSiteConfigJob — every-minute refresh of the in-memory
        # site_config cache so SQL/UI edits to app_settings take effect
        # without a container restart (internal tracker).
        ("jobs", "poindexter.services.jobs.reload_site_config", "ReloadSiteConfigJob"),
        # WarmPinnedLlmEndpointsJob — loads each model that
        # model_api_base_overrides pins to its own GPU-bound Ollama, so a
        # restart never leaves that GPU cold until the first rail call
        # cold-loads mid-pipeline. OLLAMA_KEEP_ALIVE=-1 never evicts but also
        # never loads; this is the missing half of stack#2051 (see #2938).
        ("jobs", "poindexter.services.jobs.warm_pinned_llm_endpoints", "WarmPinnedLlmEndpointsJob"),
        # FlushSettingsReadTelemetryJob — drains SiteConfig.drain_read_keys()
        # every minute and stamps app_settings.last_read_at, so an
        # never-read key keeps a NULL stamp (orphan candidate). Pairs with
        # ProbeZeroReaderSettingsJob below (poindexter#756 item 2).
        ("jobs", "poindexter.services.jobs.flush_settings_read_telemetry", "FlushSettingsReadTelemetryJob"),
        # ProbeZeroReaderSettingsJob — 6-hourly inverse of the flush job:
        # app_settings keys whose last_read_at is still NULL past the grace
        # window are emitted as an advisory settings_zero_reader_keys finding
        # (orphan candidates -> Discord ops). poindexter#756 item 3.
        ("jobs", "poindexter.services.jobs.probe_retention_backlog", "ProbeRetentionBacklogJob"),
        ("jobs", "poindexter.services.jobs.probe_zero_reader_settings", "ProbeZeroReaderSettingsJob"),
        # ProbeDisabledCapabilitiesJob — daily check of a curated list of
        # opt-in capability flags (writer self-review, self-consistency QA,
        # video/podcast/newsletter/social) that ship disabled. Emits an
        # advisory disabled_capabilities finding so silence never reads as
        # "working" (glad-labs-stack#2133).
        ("jobs", "poindexter.services.jobs.probe_disabled_capabilities", "ProbeDisabledCapabilitiesJob"),
        # ProbeUnproductiveCapabilitiesJob — the complement: capabilities that
        # are ON and have never produced their artifact. Seven such bugs landed
        # inside two weeks, none of which raised anything.
        ("jobs", "poindexter.services.jobs.probe_unproductive_capabilities", "ProbeUnproductiveCapabilitiesJob"),
        # ProbeRescueYieldJob — daily watchdog for the QA rescue loop's
        # conversion rate: emits an advisory qa_rescue_yield_zero finding on a
        # 0-for-N rewrite streak so rescue burn is never silent again (the
        # 2026-07 collapse ran 0-for-116 unnoticed; poindexter#986).
        ("jobs", "poindexter.services.jobs.probe_rescue_yield", "ProbeRescueYieldJob"),
        # ProbeDecodeSplitCoverageJob — watchdog on the Ollama decode/prefill
        # capture. That seam is a fail-open monkey-patch over LiteLLM internals,
        # so a version bump can stop it SILENTLY while every call still
        # succeeds; the signature-pin test only catches an upgrade in CI. The
        # denominator self-calibrates (a model that ever reported a split is
        # entitled to one) rather than hardcoding a local-model list that would
        # rot on the next pin change.
        (
            "jobs",
            "poindexter.services.jobs.probe_decode_split_coverage",
            "ProbeDecodeSplitCoverageJob",
        ),
        # ProbeFanoutDatasetHealthJob — the featured fan-out exists to collect
        # the Phase-2 router's training data, and images shipping correctly to
        # readers says nothing about whether that data measures what the router
        # needs. The 2026-08-27 audit (poindexter#1032) found 27% of candidate
        # scores lost to judge truncation and losing renders discarded to /tmp,
        # so only 42% of recorded wins were comparative preferences. Both are
        # fixed; nothing watched either, and a total judge failure still looks
        # identical to a healthy run in the row.
        (
            "jobs",
            "poindexter.services.jobs.probe_fanout_dataset_health",
            "ProbeFanoutDatasetHealthJob",
        ),
        # ProbePipelineIdleJob — hourly watchdog on pipeline OUTPUT. Every
        # other health signal is liveness (containers up, scheduler firing,
        # jobs ok=True) and all of them stayed green through a 46-hour content
        # outage: one unactioned topic batch blocks run_niche_topic_sweep, and
        # its 7-day expiry meant the reaper would not free it either
        # (poindexter#1036). Watching output catches every cause, not just that
        # one.
        ("jobs", "poindexter.services.jobs.probe_pipeline_idle", "ProbePipelineIdleJob"),
        # ProbeHeroFallbackJob — 6-hourly watchdog for hero (i2v) animation:
        # per-shot hero_render_fallback findings are info-level and invisible
        # in aggregate, so a four-day outage shipped stills as "video" while
        # the operator, not the system, noticed the missing motion
        # (poindexter#992). Pages once per window on a fallback cluster.
        ("jobs", "poindexter.services.jobs.probe_hero_fallback", "ProbeHeroFallbackJob"),
        # ProbeNarrationFailureJob — hourly watchdog for the narration lane:
        # per-render narration_synthesis_failed warns route to Discord and
        # scroll past (the 2026-08-13 chatterbox outage ran two days, 30+
        # sends, three silent renders rejected). Pages critical → Telegram
        # on a failure cluster OR a live TTS probe staying down N runs —
        # the latter because the media_tts_gate turns an outage into silent
        # deferral, so failure findings alone go quiet exactly then.
        ("jobs", "poindexter.services.jobs.probe_narration_failure", "ProbeNarrationFailureJob"),
        # ProbeMediaRenderLoopJob — pages critical when the SAME task keeps
        # failing its render: a repeat cluster means a broken frozen input
        # (not an outage), and the daily cap-reset re-arm turns it into
        # multi-day model-load churn — the 2026-08-24 OOM's amplifier
        # (poindexter#1021).
        ("jobs", "poindexter.services.jobs.probe_media_render_loop", "ProbeMediaRenderLoopJob"),
        # BackfillVideoShotListsJob — recovery for pieces whose Stage-1
        # director was skipped on a busy GPU, leaving video_shot_list = {}.
        # Those pieces were dispatched once, produced nothing, and kept their
        # marker — permanently un-renderable. 27 of them on 2026-08-08
        # (poindexter#1001). Small batches: the director is real GPU work.
        # Lives in the MODULE, not services/jobs/: it drives the Stage-1
        # director, so a kernel home would need a Seam 2 exemption.
        ("jobs", "poindexter.modules.content.jobs.backfill_video_shot_lists", "BackfillVideoShotListsJob"),
        # BackfillMediaScriptsJob — the scripts-side sibling of the shot-list
        # backfill: a GPU-skipped media_scripts leaves video_long_script
        # empty FOREVER, and the narration atom's podcast_script fallback
        # then voices the whole podcast episode over the video (operator-
        # rejected 2026-08-15). Regenerates the video scripts + replans the
        # shot lists via the shared media_regen core. Module home for the
        # same Seam 2 reason as its sibling.
        ("jobs", "poindexter.modules.content.jobs.backfill_media_scripts", "BackfillMediaScriptsJob"),
        # SyncPromptCatalogToLangfuseJob — 6-hourly one-way mirror: pushes
        # every SKILL.md prompt-catalog default into Langfuse (production
        # label + skill_sync provenance marker) so the UI shows all live
        # prompts for review. SKILL.md is authoritative; hand edits in the
        # Langfuse UI get replaced + flagged, orphaned names get an advisory
        # prompt_catalog_drift finding -> Discord ops. See
        # docs/architecture/prompt-management.md.
        ("jobs", "poindexter.services.jobs.sync_prompt_catalog_to_langfuse", "SyncPromptCatalogToLangfuseJob"),
        ("jobs", "poindexter.services.jobs.analyze_topic_gaps", "AnalyzeTopicGapsJob"),
        # SEO Harvest Loop Phase 1 — read-only analyzer that classifies
        # published posts into opportunity tiers from the latest GSC snapshot.
        ("jobs", "poindexter.services.jobs.run_seo_opportunity_analyzer", "RunSeoOpportunityAnalyzerJob"),
        # SEO Harvest Loop Phase 2b — auto-enqueue seo_refresh tasks from the
        # analyzer's ranked open opportunities. Gated on seo.refresh.enabled
        # (default off); fires every 6h but no-ops until the operator opts in.
        ("jobs", "poindexter.services.jobs.enqueue_seo_refreshes", "EnqueueSeoRefreshesJob"),
        # SEO Harvest Loop Phase 2c — measure GSC position/CTR delta N days after
        # a refresh (read-only). Proves the loop works.
        ("jobs", "poindexter.services.jobs.measure_seo_refresh_outcomes", "MeasureSeoRefreshOutcomesJob"),
        # SEO Harvest gate hygiene — dismiss seo_refresh runs parked at the
        # approval gate past seo.refresh.gate_max_parked_days (default 14; 0
        # disables) and reopen their opportunity rows. The gate-parked
        # complement of the flow's reclaim_stale_inprogress_tasks sweep.
        ("jobs", "poindexter.services.jobs.expire_stale_seo_refresh_gates", "ExpireStaleSeoRefreshGatesJob"),
        # Niche topic-discovery sweep — calls TopicBatchService.run_sweep
        # per active niche on a 30-min cadence. Per-niche cadence floor
        # (niches.discovery_cadence_minute_floor) gates the actual work.
        # Layer 1 of the topic-UX rollout (niche pivot).
        ("jobs", "poindexter.services.jobs.run_niche_topic_sweep", "RunNicheTopicSweepJob"),
        # Daily dev_diary auto-post (PR #160). Cron 0 13 * * * UTC = 9am EDT.
        # The pyproject.toml entry-point is also registered but isn't read
        # at runtime per the imperative-load pattern this list enforces.
        ("jobs", "poindexter.services.jobs.run_dev_diary_post", "RunDevDiaryPostJob"),
        # Daily morning brief (cron 0 7 * * * — local container time).
        # Posts a consolidated 24h digest to Discord ops and only pings
        # Telegram when overnight criticals appear, so the operator wakes
        # up to one summary instead of 50+ individual Captain Hook pings.
        ("jobs", "poindexter.services.jobs.morning_brief", "MorningBriefJob"),
        # Daily findings digest (cron 0 9 * * * — local container time).
        # Posts a once-a-day Discord rollup of audit_log findings by kind +
        # delivery policy + the pending-delivery backlog — the last unbuilt
        # #461 Phase-4 triage surface (#549). Routine, so Discord not Telegram.
        # Master switch ``findings_daily_digest_enabled`` (default true).
        ("jobs", "poindexter.services.jobs.findings_daily_digest", "FindingsDailyDigestJob"),
        # Topic auto-resolve (every 2h). Closes the gap when the operator
        # is not running ``poindexter topics rank-batch / resolve-batch``
        # manually. Scans open topic_batches, applies LLM-rank as
        # operator-rank, promotes the rank-1 candidate to a
        # canonical_blog content_task. Master switch is
        # ``topic_auto_resolve_enabled`` (default false). See
        # services/jobs/topic_auto_resolve.py docstring for rails.
        ("jobs", "poindexter.services.jobs.topic_auto_resolve", "TopicAutoResolveJob"),
        # Stale-batch reaper (hourly). Self-heal watchdog for the recurring
        # "content went dark" wedge: a topic_batch stuck status='open' blocks
        # every future sweep for its niche (uq_one_open_batch_per_niche).
        # Alerts on any batch open past ``topic_batch_stuck_hours`` and —
        # when ``topic_batch_reaper_enabled`` (default false) — auto-expires
        # the dead (past expires_at) ones so the niche self-recovers. See
        # services/jobs/reap_stale_topic_batches.py docstring for the rails.
        ("jobs", "poindexter.services.jobs.reap_stale_topic_batches", "ReapStaleTopicBatchesJob"),
        # Reaper: flip orphaned 'running' live_activity rows (a producer that
        # died mid-run) to 'stale' every minute so the console pulse's recent
        # trail advances and rows don't accumulate. activity_silent — it must
        # not write its own live_activity row every minute.
        ("jobs", "poindexter.services.jobs.reap_stale_activity", "ReapStaleActivityJob"),
        # Bridge: ``audit_log`` findings -> ``alert_events`` so the brain's
        # existing alert_dispatcher (with its dedup matrix) actually pages
        # operators on severity>=warn findings. Closes the "audit_log row
        # IS the finding" silent-route gap noted in utils/findings.py's
        # docstring. Captured 2026-05-15: 108 critical findings written
        # to audit_log in 7 days, zero reached the operator. Runs every
        # 60s; uses ``app_settings.findings_alert_route_watermark`` to
        # track progress.
        ("jobs", "poindexter.services.jobs.findings_alert_router", "FindingsAlertRouterJob"),
        # Integrations runners — wrap tap_runner / retention_runner as
        # scheduled Jobs. Pre-2026-05-09 these only ran via the
        # poindexter CLI, so external_taps + retention_policies had been
        # dark since 2026-05-01. RunTapsJob fires hourly (matches the
        # hackernews tap's "every 1 hour" floor); RunRetentionJob fires
        # every 6 hours (retention is a sweep-everything operation).
        ("jobs", "poindexter.services.jobs.run_taps", "RunTapsJob"),
        # The local iCUE sensor feed (corsair_csv) needs a faster cadence than
        # the hourly RunTapsJob: iCUE rewrites the CSV every 30s, so hourly
        # ingest leaves sensor_samples up to ~60m stale even when healthy —
        # which forced the data_freshness_probe corsair threshold to 120m.
        # This scoped job re-ingests corsair_csv every 5m (run_all(only_names))
        # so the feed stays ~5-10m fresh and the threshold can drop to 30m.
        # Other taps stay on the hourly walk; the corsair handler is idempotent
        # so the two paths don't collide.
        ("jobs", "poindexter.services.jobs.ingest_corsair_csv", "IngestCorsairCsvJob"),
        ("jobs", "poindexter.services.jobs.run_retention", "RunRetentionJob"),
        # Memory + embedding hygiene — registered 2026-05-09 after the
        # deletion-candidates audit found these had pyproject.toml
        # entry_points but were missing from this in-process discovery
        # path. All 4 are idempotent sweeps with valid schedule attrs.
        # CheckMemoryStaleness alerts when a pgvector writer goes silent
        # (every 30m). PruneOrphan/PruneStale handle embedding cleanup
        # (cron 03:23 / 03:17).
        # CollapseOldEmbeddings clusters+summarizes old per-source_table
        # rows (every 7 days, opt-in via embedding_collapse_enabled) —
        # added 2026-05-20 (finding #189): entry_point was declared in
        # pyproject.toml since the writer joined the registry but the
        # imperative discovery path never registered it, so the job
        # never ran and ``memory_sync_stale`` was paging on its
        # never-updating ``writer='collapse_job'``.
        ("jobs", "poindexter.services.jobs.check_memory_staleness", "CheckMemoryStalenessJob"),
        ("jobs", "poindexter.services.jobs.extract_knowledge_edges", "ExtractKnowledgeEdgesJob"),
        # prune_orphan_embeddings / prune_stale_embeddings / collapse_old_embeddings
        # retired 2026-06-24 — folded into retention_policies declarative framework
        # as embeddings_orphan_prune and embeddings_collapse handlers.
        # (backfill_podcasts / backfill_videos removed #1460 — subsumed by
        # media_distribute (video) + the podcast lane / reconciliation
        # approval-seed (podcast); the disk-scan producers are retired.)
        # Stage-2 trigger (#689 Plan 7): runs media_pipeline for Gate-1-approved
        # pieces that have persisted Stage-1 scripts. Scheduled but DORMANT —
        # gated on ``media_pipeline_trigger_enabled`` (default off), so it is a
        # behaviour no-op until the operator opts in. Becomes the primary
        # Stage-2 producer; the backfill jobs above demote to reconciliation
        # (Plan 8).
        ("jobs", "poindexter.services.jobs.dispatch_media_pipeline", "DispatchMediaPipelineJob"),
        # Stage-2 link + Gate-2-seed pass (#689 Plan 8 / 8b-2): links
        # media_pipeline-rendered media_assets to their published post (via the
        # posts.metadata->>'pipeline_task_id' seam) and seeds the Gate-2 approval
        # rows. Same dormant master switch (``media_pipeline_trigger_enabled``).
        ("jobs", "poindexter.services.jobs.media_distribute", "MediaDistributeJob"),
        # News Shorts (services/news_shorts.py, 2026-10-18): hourly, queues at
        # most one ``news_short`` task (a YouTube Short from one news story, no
        # blog post) up to news_shorts_per_day. Off behind news_shorts_enabled.
        ("jobs", "poindexter.services.jobs.enqueue_news_shorts", "EnqueueNewsShortsJob"),
        # Stage-3 podcast lane (#689 deviation — separate isolated graph). The
        # dispatch job runs ``podcast_pipeline`` (render+persist) for Gate-1
        # pieces with a persisted podcast_script; the distribute job links the
        # asset to its post, seeds the Gate-2 podcast approval (incl. backlog
        # heal), and delivers approved episodes to R2 + RSS. Both DORMANT behind
        # ``podcast_pipeline_trigger_enabled`` (default off).
        ("jobs", "poindexter.services.jobs.dispatch_podcast_pipeline", "DispatchPodcastPipelineJob"),
        ("jobs", "poindexter.services.jobs.podcast_distribute", "PodcastDistributeJob"),
        # Gate-2 earned-autonomy re-evaluation (#531): periodically promotes
        # pending Gate-2 rows where the niche has since met the consecutive-
        # dispatch-success threshold. Dormant behind the same
        # ``media_pipeline_trigger_enabled`` gate as the other Stage-2 jobs.
        ("jobs", "poindexter.services.jobs.evaluate_earned_autonomy_gate2", "EvaluateEarnedAutonomyGate2Job"),
        # Anomaly detection — z-score outlier detection across failure
        # rate, quality, cost, and error-log rate (every 4h). Emits a
        # finding via utils.findings (routes through notify_operator
        # to Discord + Telegram) when 2+ metrics breach 2-sigma. The
        # docstring's "files a Gitea issue" was stale — actual code
        # uses emit_finding (post-Gitea-retirement path). Doc updated
        # 2026-05-09.
        ("jobs", "poindexter.services.jobs.detect_anomalies", "DetectAnomaliesJob"),
        # Core TopicSources — Phase F migration. HackerNews + Dev.to first;
        # pgvector-knowledge / codebase-scan / web-search migrate later.
        ("topic_sources", "poindexter.services.topic_sources.hackernews", "HackerNewsSource"),
        ("topic_sources", "poindexter.services.topic_sources.devto", "DevtoSource"),
        ("topic_sources", "poindexter.services.topic_sources.web_search", "WebSearchSource"),
        ("topic_sources", "poindexter.services.topic_sources.knowledge", "KnowledgeSource"),
        # ("topic_sources", ...codebase..., "CodebaseSource") — RETIRED 2026-09-15.
        # Superseded by InternalRagSource (poindexter#822), which the
        # builtin_topic_source handler branches to directly. CodebaseSource never
        # produced a topic on any install while its successor produced 6,508.
        # Registering it again would let an operator schedule a source whose own
        # docstring says the non-posts tables "generate noise". See codebase.py.
        # Dev_diary topic source — pulls 24h of PRs/commits/decisions for
        # the daily build-in-public post (PR #160).
        ("topic_sources", "poindexter.services.topic_sources.dev_diary_source", "DevDiarySource"),
        # IGDB topic source — recent indie game releases for the gaming
        # niche. Registered 2026-05-20 (finding #189): seed migration
        # 20260512_182304 created the app_settings rows but the source
        # was never plugged into the imperative load path.
        ("topic_sources", "poindexter.services.topic_sources.igdb", "IGDBSource"),
        # GscQueryGapSource — surfaces high-impression/poor-position GSC
        # queries as new topic candidates (poindexter#764). Ships inert:
        # gated on app_settings.seo.query_ingestion.enabled (default false).
        ("topic_sources", "poindexter.services.topic_sources.gsc_query_gap", "GscQueryGapSource"),
        # BenchmarkFindingsSource — the only topic source that reads our OWN
        # instrumentation instead of the outside world. Proposes a post only
        # when cost_logs supports a claim nobody else can make, and carries the
        # measurements along as the task's research_context so the writer is
        # grounded on them and qa.numeric_fidelity can check the draft against
        # them. Ships disabled.
        (
            "topic_sources",
            "poindexter.services.topic_sources.benchmark_findings",
            "BenchmarkFindingsSource",
        ),
        # RssSource — generic RSS/Atom ingestion (poindexter#1017). One plugin,
        # N feeds: every feed is an external_taps row with tap_type='rss' and
        # config.feed_url. No engagement signal by design — a feed's signal is
        # that the operator curated it; candidates carry a flat configurable
        # relevance_score and the ranking layer differentiates from there.
        ("topic_sources", "poindexter.services.topic_sources.rss", "RssSource"),
        # SearchAutocompleteSource — the only source that measures search DEMAND
        # rather than what's being published/discussed. gsc_query_gap is
        # demand-driven but circular (it only sees queries the site already
        # ranks for); autocomplete can discover uncovered need. Ships inert:
        # plugin.topic_source.search_autocomplete.enabled defaults false because
        # it calls a third-party endpoint unauthenticated.
        (
            "topic_sources",
            "poindexter.services.topic_sources.search_autocomplete",
            "SearchAutocompleteSource",
        ),
        # Core ImageProviders — Phase G migration. Pexels first (search);
        # image-gen generation provider lands in a follow-up slice.
        ("image_providers", "poindexter.services.image_providers.pexels", "PexelsProvider"),
        # Pexels video search — sibling of the photo provider above, same
        # kind="search" contract; gives video shot-list sources real
        # stock-footage motion instead of a static photo (2026-07-14).
        ("image_providers", "poindexter.services.image_providers.pexels_video", "PexelsVideoProvider"),
        ("image_providers", "poindexter.services.image_providers.image_gen", "ImageGenProvider"),
        ("image_providers", "poindexter.services.image_providers.ai_generation", "AIGenerationProvider"),
        # FLUX.1-schnell — second-generation text-to-image alternative to
        # image-gen Lightning. Apache-2.0 licensed (the non-commercial flux_dev
        # variant is intentionally NOT registered). GH#123.
        ("image_providers", "poindexter.services.image_providers.flux_schnell", "FluxSchnellProvider"),
        # Screenshot capture — kind="screenshot", the third ImageProvider
        # style. Renders an ALLOW-LISTED operator surface with the same
        # headless chromium the vision QA rail drives, for posts about
        # Poindexter itself. Diffusion cannot draw a real dashboard, so a
        # [SCREENSHOT: target] marker routes here instead. poindexter#1002.
        ("image_providers", "poindexter.services.image_providers.screenshot", "ScreenshotProvider"),
        # ChartProvider — the other half of the same gap: for a MEASUREMENT
        # post the honest illustration is the numbers drawn to scale. Takes a
        # data spec and renders it; deliberately has no query surface, so a
        # writer-emitted marker can never make it fetch its own data.
        ("image_providers", "poindexter.services.image_providers.chart", "ChartProvider"),
        # Core VideoProviders. Imperative load until the packaging issue
        # (entry_points discovery in Docker) is resolved — same pattern
        # as the image_providers above.
        ("video_providers", "poindexter.services.video_providers.wan2_1", "Wan21Provider"),
        ("video_providers", "poindexter.services.video_providers.comfyui", "ComfyUIProvider"),
        # Core AudioGenProviders. Stable Audio Open 1.0 — text-to-music/SFX
        # via dedicated inference server (Stability AI Community license,
        # free <$1M ARR). GH-Glad-Labs/poindexter#125.
        (
            "audio_gen_providers",
            "poindexter.services.audio_gen_providers.stable_audio_open",
            "StableAudioOpenProvider",
        ),
        # Core LLM providers.
        ("llm_providers", "poindexter.services.llm_providers.ollama_native", "OllamaNativeProvider"),
        ("llm_providers", "poindexter.services.llm_providers.openai_compat", "OpenAICompatProvider"),
        ("llm_providers", "poindexter.services.llm_providers.litellm_provider", "LiteLLMProvider"),
        # Plugin-namespaced LLM providers (paid-vendor SDKs, opt-in via
        # ``app_settings.plugin.llm_provider.<name>.enabled``). Each ships
        # disabled by default so the core install stays free + self-hostable.
        ("llm_providers", "poindexter.plugins.llm_providers.gemini", "GeminiProvider"),
        # Core Stages (Phase E migration — one per file, unblocks tearing
        # down content_router_service.py over a handful of commits).
        ("stages", "poindexter.modules.content.stages.verify_task", "VerifyTaskStage"),
        ("stages", "poindexter.modules.content.stages.generate_content", "GenerateContentStage"),
        # Resolve ``[posts/<slug>]`` placeholders before validation. The
        # writer LLM emits these as hints to internal posts but NO code
        # ever resolved them; the validator (added 2026-05-12) catches
        # them as ``critical`` and vetoes the multi_model_qa gate. ~95%
        # canonical_blog rejection rate traced to this leak on 2026-05-15.
        # Stage looks slugs/ids up in ``posts`` and rewrites to real
        # markdown links, or strips unknown placeholders.
        (
            "stages",
            "poindexter.modules.content.stages.resolve_internal_link_placeholders",
            "ResolveInternalLinkPlaceholdersStage",
        ),
        ("stages", "poindexter.modules.content.stages.quality_evaluation", "QualityEvaluationStage"),
        ("stages", "poindexter.modules.content.stages.url_validation", "UrlValidationStage"),
        ("stages", "poindexter.modules.content.stages.source_featured_image", "SourceFeaturedImageStage"),
        ("stages", "poindexter.modules.content.stages.caption_images", "CaptionImagesStage"),
        ("stages", "poindexter.modules.content.stages.generate_seo_metadata", "GenerateSeoMetadataStage"),
        ("stages", "poindexter.modules.content.stages.generate_media_scripts", "GenerateMediaScriptsStage"),
        ("stages", "poindexter.modules.content.stages.generate_video_shot_list", "GenerateVideoShotListStage"),
        ("stages", "poindexter.modules.content.stages.review_video_shot_list", "ReviewVideoShotListStage"),
        ("stages", "poindexter.modules.content.stages.capture_training_data", "CaptureTrainingDataStage"),
        ("stages", "poindexter.modules.content.stages.finalize_task", "FinalizeTaskStage"),
    ]

    for plugin_type, module_path, class_name in _SAMPLES:
        _load_core_sample(samples, plugin_type, module_path, class_name)

    return samples


def _load_core_sample(
    samples: dict[str, list[Any]], plugin_type: str, module_path: str, class_name: str
) -> None:
    """Import one ``_SAMPLES`` entry and append an instance, logging at the level the
    failure deserves.

    Two failures are expected in some builds and must not print a traceback on
    every process start (a plain ``pip install poindexter`` runs this on ``--help``):

    * the sample's OWN module is not in this build -- the public mirror strips the
      operator-only files (``taps.claude_code_sessions``) while ``_SAMPLES`` still
      names them;
    * the sample needs an optional extra that is not installed -- providers raise
      ``ImportError`` with an actionable message (``LiteLLMProvider requires the
      'litellm' package``), and ``pipeline`` / ``qa`` / ``rag`` are opt-in.

    Both get ONE warning line naming what is missing. Anything else is a real
    defect and keeps the full traceback (poindexter#849: a missing COPY in the
    auto-embed image showed up here).
    """
    try:
        module = importlib.import_module(resolve_module_path(module_path))
        cls = getattr(module, class_name)
        samples[plugin_type].append(cls())
    except ModuleNotFoundError as e:
        missing = e.name or ""
        if missing and (module_path == missing or module_path.startswith(missing + ".")):
            logger.warning(
                "core sample %s.%s is not shipped in this build (no module %r) -- skipped",
                module_path, class_name, missing,
            )
        else:
            logger.warning(
                "core sample %s.%s needs %r, which is not installed (an optional extra?) -- skipped",
                module_path, class_name, missing or str(e),
            )
    except ImportError as e:
        logger.warning(
            "core sample %s.%s skipped: %s", module_path, class_name, str(e).splitlines()[0]
        )
    except Exception as e:
        logger.exception("core sample load failed: %s.%s: %s", module_path, class_name, e)


def clear_registry_cache() -> None:
    """Invalidate the discovery cache.

    Useful in tests, after a ``pip install`` during a running session,
    or when a new plugin has been dynamically loaded. Production code
    should rarely need this — the cache lives for the process lifetime
    and container restarts pick up newly-installed plugins.
    """
    _cached.cache_clear()
    get_core_samples.cache_clear()
