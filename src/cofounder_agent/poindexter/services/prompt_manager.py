"""
Unified Prompt Manager

Consolidates ALL LLM prompts from across the codebase into a single,
versioned, and documented system.

Replaces:
- agents/content_agent/prompts.json (blog generation prompts)
- services/prompt_templates.py (utility prompt builders)
- Hardcoded prompts in ai_content_generator.py, unified_metadata_service.py, etc.

Benefits:
- Single source of truth for all prompts
- Easy version control and A/B testing
- Consistent output format specifications
- Built-in documentation and examples
- Centralized temperature/parameter management
- Easy to add new prompts without scattered changes

Version History:
- v1.0 (2026-02-07): Initial consolidation from scattered prompts across codebase
- v1.1 (2026-03-25): Extracted prompt templates to YAML files in prompts/ directory
"""

import json
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

import yaml  # type: ignore[import-untyped]

from poindexter.services.logger_config import get_logger
from poindexter.services.site_config import SiteConfig
from poindexter.services.skill_frontmatter import extract_section, parse_frontmatter

# Process-wide empty-SiteConfig fallback (#272 capstone). Used by the
# ctor / Langfuse-init path when no SiteConfig is injected AND no
# AppContainer has been registered (import time, CLI early paths, tests
# that never bootstrap). Behaves exactly like the old per-module
# ``site_config`` global did before its lifespan setter fired.
_FALLBACK_SITE_CONFIG = SiteConfig()


# <pkg>/skills — __file__ is <pkg>/services/prompt_manager.py.
_PACKAGE_SKILLS_DIR = Path(__file__).resolve().parents[1] / "skills"
# Where the packs, and anything `poindexter skills import` wrote, lived before
# they moved into the package. A checkout that imported a pack still has it there.
_LEGACY_SKILLS_DIR = Path(__file__).resolve().parents[2] / "skills"


def _legacy_packs(legacy_dir: Path) -> list[Path]:
    """Packs left at the pre-move location, with a warning naming the fix."""
    packs = sorted(legacy_dir.glob("*/*/SKILL.md")) if legacy_dir.is_dir() else []
    if packs:
        logger.warning(
            "[prompt_manager] %d prompt pack(s) still at %s — loaded, but move "
            "them to %s: the packs live inside the package now",
            len(packs), legacy_dir, _PACKAGE_SKILLS_DIR,
        )
    return packs


def _sc() -> SiteConfig:
    """Return the active container's SiteConfig, or the empty fallback.

    #272 capstone: sources SiteConfig from the process-wide
    ``AppContainer`` registered by ``bootstrap.build_container`` instead
    of a module-level global wired via the retired ``set_site_config``.
    The ``get_prompt_manager()`` singleton factory builds
    ``UnifiedPromptManager()`` with no ctor arg, so the instance pulls
    its SiteConfig from here. Crash-safe — returns ``_FALLBACK_SITE_CONFIG``
    when no container is registered yet.
    """
    from poindexter.services.container_registry import get_container

    container = get_container()
    return container.site_config if container is not None else _FALLBACK_SITE_CONFIG


logger = get_logger(__name__)


class PromptVersion(str, Enum):
    """Prompt versions for A/B testing and rollouts"""

    V1_0 = "v1.0"  # Initial consolidated version
    V1_1 = "v1.1"  # Current production


class PromptCategory(str, Enum):
    """Prompt categories for organization"""

    BLOG_GENERATION = "blog_generation"
    CONTENT_QA = "content_qa"
    SEO_METADATA = "seo_metadata"
    SOCIAL_MEDIA = "social_media"
    RESEARCH = "research"
    FINANCIAL = "financial"
    MARKET_ANALYSIS = "market_analysis"
    IMAGE_GENERATION = "image_generation"
    UTILITY = "utility"
    VIDEO = "video"
    PODCAST = "podcast"
    VOICE = "voice"
    CHAT = "chat"
    STORY = "story"  # creative studio screenplays (poindexter#1134)


@dataclass
class PromptMetadata:
    """Metadata about a prompt for versioning and tracking"""

    category: PromptCategory
    version: PromptVersion
    created_date: str  # ISO format: YYYY-MM-DD
    last_modified: str  # ISO format: YYYY-MM-DD
    deprecated: bool = False
    replacement_prompt_key: str | None = None
    description: str = ""
    output_format: str = ""  # "json", "text", "markdown", etc.
    example_output: str | None = None
    notes: str = ""  # A/B test results, performance notes, etc.


@dataclass(frozen=True)
class PromptResolution:
    """A resolved prompt — the rendered text plus the provenance metadata
    callers need to stamp on outcome rows.

    Returned by :meth:`UnifiedPromptManager.get_prompt_resolution`. The
    plain :meth:`UnifiedPromptManager.get_prompt` API still returns a
    bare string so the dozen existing call sites don't churn.

    ``source`` is one of ``"langfuse"`` / ``"yaml"`` / ``"fallback"`` —
    a coarse provenance signal for the lab. When Langfuse is the
    active edit surface, ``version`` is the Langfuse prompt version
    integer (when the SDK reports one); on the YAML path, it's the
    YAML-registered prompt version cast to an int when possible, else
    None.

    The dataclass is frozen so callers can stash it in state dicts
    without worrying about accidental mutation downstream.
    """

    text: str
    key: str
    version: int | None = None
    source: str = "yaml"


class UnifiedPromptManager:
    """
    Central manager for all LLM prompts.

    Usage:
        pm = UnifiedPromptManager()
        prompt = pm.get_prompt("blog_generation.initial_draft", topic="AI Trends")
        metadata = pm.get_metadata("blog_generation.initial_draft")
    """

    # Mapping from YAML category strings to PromptCategory enum values
    _CATEGORY_MAP: dict[str, PromptCategory] = {
        "blog_generation": PromptCategory.BLOG_GENERATION,
        "content_qa": PromptCategory.CONTENT_QA,
        "seo_metadata": PromptCategory.SEO_METADATA,
        "social_media": PromptCategory.SOCIAL_MEDIA,
        "research": PromptCategory.RESEARCH,
        "financial": PromptCategory.FINANCIAL,
        "market_analysis": PromptCategory.MARKET_ANALYSIS,
        "image_generation": PromptCategory.IMAGE_GENERATION,
        "utility": PromptCategory.UTILITY,
        "video": PromptCategory.VIDEO,
        "podcast": PromptCategory.PODCAST,
        "voice": PromptCategory.VOICE,
        "chat": PromptCategory.CHAT,
        "story": PromptCategory.STORY,
    }

    def __init__(self, site_config: "SiteConfig | None" = None):
        self.prompts: dict[str, dict[str, Any]] = {}
        self.metadata: dict[str, PromptMetadata] = {}
        self._db_overrides: dict[str, str] = {}  # DB prompt overrides (loaded async)
        # Site config injected via ctor (DI shim, #272) or by
        # load_from_db — used by the Langfuse init path. The container's
        # SiteConfig may not be .load()'d at construction time, so we
        # capture the loaded one at the same DI seam as the DB pool.
        #
        # #272 capstone: when no instance is injected, source it from the
        # process-wide ``AppContainer`` via ``_sc()`` (empty fallback when
        # no container is registered). ``load_from_db`` may overwrite
        # ``self._site_config`` later with the DI seam's instance — that
        # path is unchanged.
        self._site_config: Any = (
            site_config if site_config is not None else _sc()
        )
        # Langfuse secret pre-fetched at load_from_db time. The Langfuse
        # client init runs in a sync code path (get_prompt is sync), so
        # the async-only get_secret call has to happen earlier and the
        # value gets cached here.
        self._langfuse_secret_key: str = ""
        # Langfuse client — lazy-initialized on first get_prompt call so
        # apps that don't use Langfuse don't pay the connect cost. None
        # when langfuse SDK isn't installed OR app_settings lacks the
        # connection config OR the connection failed. Per
        # feedback_prompts_must_be_db_configurable, Langfuse is the
        # editing/observability surface above the DB+YAML stack.
        self._langfuse_client: Any = None
        self._langfuse_enabled: bool | None = None  # None = unevaluated
        # poindexter#815 — "configured but unusable" finding fires once per
        # manager instance (the lazy init re-runs on every get_prompt while
        # the client is None; ~47 prompts resolve per pipeline run).
        self._langfuse_unavailable_reported = False
        self._initialize_prompts()
        # Skills load AFTER YAML so a migrated SKILL.md transparently takes
        # precedence over any leftover YAML entry for the same key — lets us
        # migrate one prompt file at a time without a flag day. See
        # docs/architecture/business-os-endgame.md.
        self._initialize_skills()

    def _initialize_skills(self, skills_dir: "Path | None" = None):
        """Load pipeline prompts from agentskills.io SKILL.md packs.

        The packs ship inside the package at ``poindexter/skills/``, namespaced
        by pack: ``skills/<pack>/<skill>/SKILL.md`` (e.g.
        ``skills/content/research/SKILL.md``), so an installed wheel, the worker
        image and a source checkout all find them the same way. Until 2026-12-24
        they sat beside the package, and ``pip install poindexter`` had no
        prompts at all (poindexter#1133).

        A prompt-bearing skill's frontmatter declares ``metadata.category`` +
        ``metadata.prompts`` (the keys it provides); the body holds one
        ``## <key>`` section per prompt with the template in a fenced block.

        Operator *action* skills (the repo-root ``skills/poindexter/`` pack that
        wraps the CLI/MCP) are a different layer, consumed by the Claude/agent
        runtime, not the worker — they are NOT under this tree and aren't
        loaded here. (Even if one were, the absence of ``metadata.prompts``
        would skip it.)

        Each key registers exactly like :meth:`_initialize_prompts` does for
        YAML, so the resolution chain (Langfuse override -> in-memory default)
        is unchanged. See docs/architecture/business-os-endgame.md.
        """
        # ``skills_dir`` overrides the default (DI seam).
        packs: list[Path] = []
        if skills_dir is None:
            skills_dir = _PACKAGE_SKILLS_DIR
            packs = _legacy_packs(_LEGACY_SKILLS_DIR)
        if not skills_dir.is_dir():
            # Loud, not silent: every pipeline prompt lives in these packs and
            # code carries no copies (2026-10-09), so a missing directory means
            # every get_prompt raises. Name the path so the KeyError is traceable.
            self._missing_skills_dir = str(skills_dir)
            logger.error(
                "[prompt_manager] no SKILL.md prompt packs at %s — every "
                "get_prompt() will raise KeyError until the packs are present",
                skills_dir,
            )
            return

        # Shipped packs last, so they win over an old copy of the same key.
        packs += sorted(skills_dir.glob("*/*/SKILL.md"))
        for skill_md in packs:
            try:
                # One robust parser shared with the importer — a '---' inside a
                # frontmatter value is NOT mistaken for the closing delimiter.
                frontmatter, body = parse_frontmatter(
                    skill_md.read_text(encoding="utf-8")
                )
            except Exception:
                # Malformed frontmatter / invalid YAML — skip this skill but
                # keep the worker booting (fail-loud lives at import time).
                logger.error("Failed to load skill: %s", skill_md, exc_info=True)
                continue

            meta = frontmatter.get("metadata", {}) or {}
            prompts = meta.get("prompts") or []
            if not prompts:
                # Not a prompt-bearing skill (operator action skill, etc.) —
                # different layer, silently ignore.
                continue

            # Pack-level default category. A prompt entry MAY override it
            # with its own ``category`` (a pack can mix categories — e.g.
            # the atoms pack spans blog_generation / content_qa / utility).
            pack_category = self._CATEGORY_MAP.get(meta.get("category", ""))
            if pack_category is None:
                logger.warning(
                    "Skill %s declares prompts but has unknown/absent "
                    "metadata.category — skipping", skill_md,
                )
                continue

            for prompt in prompts:
                key = prompt.get("key")
                if not key:
                    continue
                category = pack_category
                prompt_category_str = prompt.get("category")
                if prompt_category_str:
                    resolved = self._CATEGORY_MAP.get(prompt_category_str)
                    if resolved is None:
                        logger.warning(
                            "Skill %s key %r declares unknown category %r — "
                            "falling back to pack category",
                            skill_md.parent.name, key, prompt_category_str,
                        )
                    else:
                        category = resolved
                template = self._extract_skill_section(body, key)
                if not template:
                    logger.warning(
                        "Skill %s declares key %r with no '## %s' section",
                        skill_md.parent.name, key, key,
                    )
                    continue
                self._register_prompt(
                    key=key,
                    category=category,
                    template=template,
                    description=prompt.get(
                        "description", frontmatter.get("description", ""),
                    ),
                    output_format=prompt.get("output_format", "text"),
                )

    @staticmethod
    def _extract_skill_section(body: str, key: str) -> str:
        """Return the fenced template under a ``## <key>`` heading, or ''.

        Normalizes to YAML ``|`` (literal block, clip-chomp) semantics — a
        single trailing newline — so a migrated SKILL.md template is
        byte-identical to the YAML ``template: |`` it replaced. Downstream
        snapshot tests pin that trailing ``\\n`` (e.g.
        test_topic_ranking_prompt.py) and rendered prompts assume it.
        """
        return extract_section(body, key)

    def _initialize_prompts(self):
        """Load all prompts from YAML files in the prompts/ directory."""
        prompts_dir = Path(__file__).resolve().parents[2] / "prompts"
        if not prompts_dir.is_dir():
            # The legacy prompts/ YAML tree was retired once every default
            # migrated into skills/<pack>/<skill>/SKILL.md (see
            # _initialize_skills). Its absence is now the normal state.
            logger.debug(
                "No prompts/ YAML dir (defaults now ship as skills): %s",
                prompts_dir,
            )
            return

        for yaml_path in sorted(prompts_dir.glob("*.yaml")):
            try:
                with open(yaml_path, encoding="utf-8") as f:
                    entries: list[dict[str, Any]] = yaml.safe_load(f) or []
            except Exception:
                logger.error("Failed to load prompt file: %s", yaml_path, exc_info=True)
                continue

            for entry in entries:
                category_str = entry.get("category", "")
                category = self._CATEGORY_MAP.get(category_str)
                if category is None:
                    logger.warning(
                        f"Unknown category '{category_str}' in {yaml_path.name}, "
                        f"skipping prompt '{entry.get('key', '?')}'"
                    )
                    continue

                self._register_prompt(
                    key=entry["key"],
                    category=category,
                    template=entry.get("template", ""),
                    description=entry.get("description", ""),
                    output_format=entry.get("output_format", "text"),
                    example_output=entry.get("example_output"),
                    notes=entry.get("notes", ""),
                )

    def _register_prompt(
        self,
        key: str,
        category: PromptCategory,
        template: str,
        description: str = "",
        output_format: str = "text",
        example_output: str | None = None,
        notes: str = "",
        version: PromptVersion = PromptVersion.V1_1,
        created_date: str = "2026-02-07",
        last_modified: str = "2026-02-07",
    ):
        """Register a prompt with metadata"""
        self.prompts[key] = {
            "template": template,
            "version": version.value,
        }
        self.metadata[key] = PromptMetadata(
            category=category,
            version=version,
            created_date=created_date,
            last_modified=last_modified,
            description=description,
            output_format=output_format,
            example_output=example_output,
            notes=notes,
        )
        logger.debug("Registered prompt: %s (%s)", key, category.value)

    async def load_from_db(self, pool, *, site_config=None) -> int:
        """Worker-startup hook: capture site_config + pre-fetch Langfuse secret.

        This used to ALSO load prompt overrides from the
        ``prompt_templates`` table (migrations 0092 + 0141 wired premium
        gating via the ``source`` column). Phase 2 of poindexter#47
        retired the table — Langfuse is the live edit surface, YAML is
        the OSS distribution default, and the parallel DB store added
        no value over those two layers. The ``pool`` argument is kept
        on the signature so the dozen callers don't churn.

        ``site_config`` is captured on ``self._site_config`` for the
        Langfuse client init path (sync code can't await get_secret).
        Pre-fetching the Langfuse secret here is best-effort; an empty
        cache trips the "Langfuse not configured" log + falls through
        to YAML, which is the documented OSS path.

        Returns 0 (no rows loaded — the DB layer is gone). The return
        type stays `int` so callers that ignore-or-log the count don't
        churn either.
        """
        del pool  # parameter kept for source-compat; see docstring
        # Only rebind when an instance is actually supplied — a None
        # arg here must not clobber the ctor-injected / module-global
        # fallback captured in __init__ (Phase-1 DI shim, #272).
        if site_config is not None:
            self._site_config = site_config

        if site_config is not None:
            try:
                self._langfuse_secret_key = (
                    await site_config.get_secret("langfuse_secret_key", "") or ""
                )
            except Exception as exc:  # noqa: BLE001
                logger.debug(
                    "[prompt_manager] langfuse secret pre-fetch failed: %s", exc,
                )

        return 0

    def get_prompt(self, key: str, **kwargs) -> str:
        """
        Get a prompt by key and format with provided kwargs.

        The SKILL.md pack default is authoritative (poindexter#824
        follow-up): prompts are edited in the repo (PR + contract
        tests) and Langfuse is a **read-only mirror** maintained by
        ``SyncPromptCatalogToLangfuseJob`` for review in the UI.

        The legacy Langfuse-first override lookup still exists behind
        ``app_settings.langfuse_prompt_overrides_enabled`` (default
        ``false``). It was the default until 2026-07 and produced the
        masking trap: a one-time bulk import left every key shadowed,
        so SKILL.md edits shipped green through CI while production
        kept serving stale Langfuse snapshots. Enable it only for
        deliberate live prompt experiments.

        Phase 2 of poindexter#47 dropped the prompt_templates DB
        override layer; the parallel store added no value over Langfuse
        + YAML and made it harder to know "which prompt is live."

        Args:
            key: Prompt key (e.g., "blog_generation.initial_draft")
            **kwargs: Values to format into prompt template

        Returns:
            Formatted prompt ready for LLM

        Raises:
            KeyError: If prompt key not found in any source
        """
        return self.get_prompt_resolution(key, **kwargs).text

    def get_prompt_resolution(self, key: str, **kwargs) -> "PromptResolution":
        """Resolve a prompt and return both the rendered text and its
        provenance (key + version + source).

        This is the lab-instrumentation seam. Atoms that want to stamp
        ``prompt_template_key`` + ``prompt_template_version`` onto a
        capability_outcomes row call this instead of the plain
        :meth:`get_prompt` and then stash ``.key`` + ``.version`` on
        the return dict. Existing call sites that only want the text
        keep using :meth:`get_prompt` — backwards-compatible.

        Priority is the same as :meth:`get_prompt`: Langfuse production
        label > YAML defaults > KeyError. The Langfuse SDK exposes the
        ``version`` attribute on its Prompt object when present; we
        use it when integer-castable, else None.
        """
        template, source, version = self._resolve_template_with_meta(key)
        try:
            rendered = template.format(**kwargs)
        except KeyError as e:
            missing_var = e.args[0]
            raise KeyError(
                f"Prompt '{key}' missing required variable: {missing_var}. "
                f"Please provide: {missing_var}=..."
            ) from e
        return PromptResolution(
            text=rendered, key=key, version=version, source=source,
        )

    def _langfuse_overrides_enabled(self) -> bool:
        """Whether the legacy Langfuse-first override lookup is on.

        Off by default: SKILL.md packs are authoritative and Langfuse
        is a read-only mirror. Read as a raw string (not ``get_bool``)
        so MagicMock site_configs in tests coerce to False rather than
        truthy-mock.
        """
        try:
            raw = self._site_config.get("langfuse_prompt_overrides_enabled", "")
        except Exception:  # noqa: BLE001
            # silent-ok: an unreadable flag means "overrides off" — the safe
            # default; prompt resolution must never crash on a config read.
            return False
        return str(raw).strip().lower() in ("1", "true", "yes", "on")

    def _resolve_template_with_meta(
        self, key: str,
    ) -> tuple[str, str, int | None]:
        """Return (template_str, source, version) for a key.

        ``source`` is one of ``"langfuse"`` / ``"yaml"``. Raises
        ``KeyError`` when the key isn't registered in either source.
        """
        # Legacy override layer — only consulted when the operator has
        # explicitly opted in (langfuse_prompt_overrides_enabled=true).
        # Default path is SKILL.md-authoritative; Langfuse is a mirror.
        if self._langfuse_overrides_enabled():
            lf = self._fetch_from_langfuse_with_meta(key)
            if lf is not None:
                template, version = lf
                return template, "langfuse", version

        # Fall back to YAML-loaded prompts (the OSS default).
        if key not in self.prompts:
            available = ", ".join(self.prompts.keys())
            raise KeyError(f"Prompt '{key}' not found. Available: {available}")
        entry = self.prompts[key]
        template = entry["template"]
        # YAML "version" is a string like "v1.1" — try to extract the
        # major-int for the outcome row. Non-numeric versions land as
        # None; consumers expect that.
        version: int | None = None  # type: ignore[no-redef]
        raw_version = entry.get("version") or ""
        if isinstance(raw_version, str) and raw_version.startswith("v"):
            head = raw_version[1:].split(".", 1)[0]
            if head.isdigit():
                version = int(head)
        return template, "yaml", version

    def _fetch_from_langfuse(self, key: str) -> str | None:
        """Look up the production prompt from Langfuse, or return None.

        Thin wrapper over :meth:`_fetch_from_langfuse_with_meta` that
        keeps the historical "just give me the text" call sites green.
        Behavior is identical — same lazy client init, same error
        swallowing — but discards the version metadata.
        """
        result = self._fetch_from_langfuse_with_meta(key)
        return result[0] if result is not None else None

    def _fetch_from_langfuse_with_meta(
        self, key: str,
    ) -> tuple[str, int | None] | None:
        """Look up the production prompt from Langfuse with version.

        Lazy-initializes the Langfuse client on first call. Caches the
        client + the per-prompt response (Langfuse SDK does its own
        caching; we just don't fight it). All errors are swallowed —
        the caller falls through to DB+YAML on any Langfuse failure.

        Returns ``(template_string, version)`` when Langfuse has a
        ``production``-labeled version of the prompt; ``None``
        otherwise. ``version`` is the Langfuse prompt version integer
        when the SDK reports one (it does for normal prompts), else
        ``None``.
        """
        # Has Langfuse been wired up at all?
        if self._langfuse_enabled is False:
            return None

        client = self._init_langfuse_client()
        if client is None:
            self._langfuse_enabled = False
            return None

        try:
            prompt = client.get_prompt(name=key, label="production")
            # Langfuse Prompt objects expose .prompt for the template
            # body. The SDK normalizes string + chat prompts; for our
            # use we want the string form.
            template = getattr(prompt, "prompt", None)
            if isinstance(template, list):
                # chat-prompt shape: render as a flattened single string
                # for compatibility with the existing get_prompt API.
                # Rare path; chat prompts are rare in our system.
                template = "\n\n".join(
                    f"{m.get('role', 'user')}: {m.get('content', '')}"
                    for m in template
                    if isinstance(m, dict)
                )
            if isinstance(template, str) and template.strip():
                # version is an int on the Langfuse Prompt object when
                # the SDK reports one. Coerce defensively.
                raw_version = getattr(prompt, "version", None)
                version: int | None = None
                if isinstance(raw_version, int):
                    version = raw_version
                elif isinstance(raw_version, str) and raw_version.isdigit():
                    version = int(raw_version)
                return template, version
        except Exception as exc:  # noqa: BLE001
            # Either the prompt doesn't exist in Langfuse yet (expected
            # before the import script runs) or the API is unreachable.
            # Demote to debug — this fires on every get_prompt call when
            # Langfuse is configured but the specific prompt isn't yet
            # synced. Caller falls through to DB+YAML.
            logger.debug("[prompt_manager] Langfuse lookup for %r failed: %s", key, exc)
        return None

    def _emit_langfuse_init_finding(self, reason: str, exc: Exception) -> None:
        """One shared finding for _init_langfuse_client's two failure points.

        Both mean the same thing operationally — Langfuse client init
        aborted and the caller falls back to DB+YAML for this lookup —
        so they share one kind/dedup_key rather than paging separately.
        """
        from poindexter.utils.findings import emit_finding

        emit_finding(
            source="prompt_manager",
            kind="langfuse_client_init_failed",
            title="Langfuse client init aborted before host/key check",
            body=(
                f"_init_langfuse_client: {reason}: {exc}. Falls back to "
                "DB+YAML for this prompt lookup — Langfuse 'production' "
                "versions are silently ignored while this persists."
            ),
            dedup_key="langfuse_client_init_failed",
        )

    def _init_langfuse_client(self):
        """Build the Langfuse client lazily on first use.

        Reads connection config from ``app_settings`` via the SiteConfig
        the worker handed us at ``load_from_db`` time (no env-var
        dependency per Matt's preference). When any required setting is
        missing, returns None — the caller gracefully falls through to
        the DB+YAML stack and Langfuse becomes a no-op until the
        operator provisions credentials.

        Per CLAUDE.md §Configuration: the per-module ``site_config``
        global + ``set_site_config`` setter were retired in the #272
        capstone. The DI seam is the one passed to ``load_from_db``;
        falling back to the process-wide container's SiteConfig (via
        ``_sc()``) keeps the no-DB unit-test paths green when
        ``load_from_db`` was never called.
        """
        if self._langfuse_client is not None:
            return self._langfuse_client
        try:
            from langfuse import Langfuse
        except ImportError:
            return None

        # __init__ now guarantees self._site_config is non-None (ctor
        # injection or the container/empty-fallback via ``_sc()``). The
        # None-guard stays for defensiveness; #272 capstone sources the
        # fallback from the process-wide AppContainer.
        site_config = self._site_config
        if site_config is None:
            try:
                site_config = _sc()
            except Exception as exc:  # noqa: BLE001
                logger.debug("[prompt_manager] site_config unavailable: %s", exc)
                self._emit_langfuse_init_finding("site_config unavailable", exc)
                return None

        try:
            host = site_config.get("langfuse_host", "")
            public_key = site_config.get("langfuse_public_key", "")
            # Secret pre-fetched at load_from_db time (async path);
            # this sync init can't await get_secret itself.
            secret_key = self._langfuse_secret_key
        except Exception as exc:  # noqa: BLE001
            logger.debug("[prompt_manager] site_config read failed: %s", exc)
            self._emit_langfuse_init_finding("site_config read failed", exc)
            return None

        host = (host or "").strip()
        public_key = (public_key or "").strip()
        secret_key = (secret_key or "").strip()
        if not (host and public_key and secret_key):
            if host or public_key:
                # Partially configured — the operator INTENDED Langfuse but
                # the client can't come up. The classic shape is
                # secret_key=False: the async secret preload
                # (``load_from_db``) never ran in this process, so the
                # prompt surface silently downgrades to YAML and Langfuse
                # ``production`` versions are ignored (poindexter#815).
                # That's a misconfiguration, not the OSS default — be loud.
                logger.warning(
                    "[prompt_manager] Langfuse PARTIALLY configured "
                    "(host=%s public_key=%s secret_key=%s) — falling back to "
                    "DB+YAML; Langfuse `production` prompt versions will NOT "
                    "apply in this process. If secret_key=False, the async "
                    "preload (load_from_db) did not run before first "
                    "get_prompt.",
                    bool(host), bool(public_key), bool(secret_key),
                )
                self._emit_unavailable_finding(
                    host=bool(host),
                    public_key=bool(public_key),
                    secret_key=bool(secret_key),
                )
            else:
                # Nothing configured — the documented OSS default; stay quiet.
                logger.info(
                    "[prompt_manager] Langfuse not configured "
                    "(host=%s public_key=%s secret_key=%s) — using DB+YAML fallback. "
                    "Set langfuse_host / langfuse_public_key / langfuse_secret_key "
                    "in app_settings to enable.",
                    bool(host), bool(public_key), bool(secret_key),
                )
            return None

        try:
            self._langfuse_client = Langfuse(
                host=host,
                public_key=public_key,
                secret_key=secret_key,
            )
            self._langfuse_enabled = True
            logger.info(
                "[prompt_manager] Langfuse prompt management active (host=%s)",
                host,
            )
            return self._langfuse_client
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "[prompt_manager] Langfuse client init failed: %s — "
                "using DB+YAML fallback",
                exc,
            )
            self._langfuse_enabled = False
            return None

    def _emit_unavailable_finding(
        self, *, host: bool, public_key: bool, secret_key: bool
    ) -> None:
        """Emit a warn ``langfuse_prompts_unavailable`` finding, once per
        instance. Never raises (a broken emitter must not break prompt
        resolution — the YAML fallback still has to serve)."""
        if self._langfuse_unavailable_reported:
            return
        self._langfuse_unavailable_reported = True
        try:
            from poindexter.utils.findings import emit_finding

            emit_finding(
                source="prompt_manager",
                kind="langfuse_prompts_unavailable",
                title="Langfuse configured but unusable — serving YAML default prompts",
                body=(
                    "Langfuse prompt management is partially configured "
                    f"(host={host} public_key={public_key} "
                    f"secret_key={secret_key}) so the client could not "
                    "initialise. This process is serving the baked-in YAML "
                    "defaults; Langfuse `production` prompt versions do NOT "
                    "apply. If secret_key=False, the async preload "
                    "(load_from_db) did not run before the first get_prompt "
                    "in this process (poindexter#815)."
                ),
                severity="warn",
                dedup_key="langfuse-prompts-unavailable",
                extra={
                    "host": host,
                    "public_key": public_key,
                    "secret_key": secret_key,
                },
            )
        except Exception as exc:  # noqa: BLE001
            # silent-ok: best-effort telemetry — the WARNING log two frames up
            # already surfaced the misconfig; a broken finding emitter must
            # not break prompt resolution (YAML fallback still has to serve).
            logger.debug(
                "[prompt_manager] emit langfuse_prompts_unavailable failed: %s",
                exc,
            )

    def get_metadata(self, key: str) -> PromptMetadata:
        """Get metadata for a prompt"""
        if key not in self.metadata:
            raise KeyError(f"Prompt '{key}' not found")
        return self.metadata[key]

    def list_prompts(self, category: PromptCategory | None = None) -> dict[str, dict[str, Any]]:
        """List all prompts, optionally filtered by category"""
        result = {}
        for key, metadata in self.metadata.items():
            if category is None or metadata.category == category:
                result[key] = {
                    "category": metadata.category.value,
                    "description": metadata.description,
                    "output_format": metadata.output_format,
                    "version": metadata.version.value,
                    "example": metadata.example_output,
                }
        return result

    def export_prompts_as_json(self) -> str:
        """Export all prompts as JSON for documentation/migration"""
        export_data = {}
        for key, prompt_data in self.prompts.items():
            meta = self.metadata[key]
            export_data[key] = {
                "template": prompt_data["template"],
                "category": meta.category.value,
                "description": meta.description,
                "output_format": meta.output_format,
                "example_output": meta.example_output,
                "version": meta.version.value,
                "created": meta.created_date,
                "modified": meta.last_modified,
                "notes": meta.notes,
            }
        return json.dumps(export_data, indent=2)


# Global singleton instance
_prompt_manager: UnifiedPromptManager | None = None


def get_prompt_manager() -> UnifiedPromptManager:
    """Get or create the global prompt manager instance"""
    global _prompt_manager
    if _prompt_manager is None:
        _prompt_manager = UnifiedPromptManager()
    return _prompt_manager
