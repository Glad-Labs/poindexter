"""Unit tests for services/settings_defaults.py (#379).

Covers the static registry shape (every key is a non-empty string, no
duplicates, no secret-looking names slip in) and the seed_all_defaults
helper's behavioural contract:

* No-pool no-op
* Idempotence (running twice doesn't double-count)
* Operator-tuned values aren't clobbered (ON CONFLICT DO NOTHING)
* Returns the count of newly-inserted rows

The integration-ish "fresh-DB ends with ~450 rows" test lives in
``tests/integration_db/test_settings_defaults_integration.py`` and only
runs when a live Postgres is reachable.
"""
from __future__ import annotations

import asyncio
import re
from unittest.mock import AsyncMock, MagicMock

from tests.unit._nonempty import nonempty


def _run(coro):
    return asyncio.run(coro)


def test_ops_triage_defaults_to_small_model_not_heavy_writer():
    """Alert triage is a one-paragraph ops task; it must NOT default to the
    19 GB content writer. With no default the route fell through to
    ``pipeline_writer_model``, so a triage reloaded the writer into VRAM
    mid-media-render and CUDA-OOM'd the image-gen server (2026-06-21). A fresh
    install now gets a small model (matching ``cost_tier.free.model``)."""
    from poindexter.services.settings_defaults import DEFAULTS

    assert DEFAULTS["ops_triage_writer_model"] == "ollama/granite4.2:3b"
    assert DEFAULTS["ops_triage_writer_model"] != DEFAULTS["pipeline_writer_model"]


def test_image_direction_defaults_present():
    """Writer places images; local prompt-builder is a strong public model.

    The public OSS default is gemma3:27b (better than the old llama3/phi4 pins);
    Matt's rig overlays these onto his private gemma-4-31B fine-tune via
    operator_overrides.OPERATOR_MODEL_PINS. Cloud models stay writer-only.
    """
    from poindexter.services.settings_defaults import DEFAULTS, METADATA

    assert DEFAULTS["writer_max_inline_images"] == "3"
    assert DEFAULTS["image_decision_section_body_chars"] == "500"
    assert DEFAULTS["inline_image_prompt_model"] == "ollama/gemma3:27b"
    assert DEFAULTS["model_role_image_decision"] == "ollama/gemma3:27b"
    assert METADATA["writer_max_inline_images"]["value_type"] == "integer"
    assert METADATA["image_decision_section_body_chars"]["value_type"] == "integer"
    assert METADATA["inline_image_prompt_model"]["value_type"] == "model"
    assert METADATA["model_role_image_decision"]["value_type"] == "model"


def test_external_grounding_defaults_present():
    """External-candidate internal grounding (poindexter#822) tunables seed
    with sane defaults: soft-penalty on by default, content-bearing corpus,
    provisional 0.55 threshold, 0.6 penalty multiplier."""
    from poindexter.services.settings_defaults import DEFAULTS, METADATA

    assert DEFAULTS["niche_external_grounding_enabled"] == "true"
    assert (
        DEFAULTS["niche_external_grounding_source_kinds"]
        == "post_history,decision_log,memory_file,claude_session"
    )
    assert DEFAULTS["niche_external_grounding_threshold"] == "0.55"
    assert DEFAULTS["niche_external_grounding_penalty_factor"] == "0.6"

    for key, vtype in [
        ("niche_external_grounding_enabled", "boolean"),
        ("niche_external_grounding_source_kinds", "csv"),
        ("niche_external_grounding_threshold", "float"),
        ("niche_external_grounding_penalty_factor", "float"),
    ]:
        assert METADATA[key]["owner"] == "topic_grounding"
        assert METADATA[key]["value_type"] == vtype


def test_writer_internal_grounding_default_present():
    """Writer-side prior-work anchor (poindexter#822 consumer half): the master
    switch seeds on-by-default as a boolean, owned by two_pass_writer and
    independent of the discovery-side niche_external_grounding_enabled."""
    from poindexter.services.settings_defaults import DEFAULTS, METADATA

    assert DEFAULTS["writer_internal_grounding_enabled"] == "true"
    meta = METADATA["writer_internal_grounding_enabled"]
    assert meta["value_type"] == "boolean"
    assert meta["owner"] == "two_pass_writer"


def test_media_layer2_defaults_seeded():
    """Media Quality Layer 2 (spec 2026-07-09) tunables seed with sane defaults.

    Model keys default empty → resolved from qa_vision_model / ragas_judge_model
    at read time (empty = "not separately configured"), per the spec's
    no-silent-defaults rule."""
    from poindexter.services.settings_defaults import DEFAULTS

    assert DEFAULTS["media.layer2.enabled"] == "true"
    assert DEFAULTS["media.video.topic_match_frames"] == "5"
    assert DEFAULTS["media.video.topic_match_skip_sources"] == "presenter"
    assert DEFAULTS["media.video.topic_match_min"] == "30"
    assert DEFAULTS["media.video.shot_fidelity_min"] == "60"
    assert DEFAULTS["media.podcast.faithfulness_min"] == "60"
    assert DEFAULTS["media.video.topic_match_model"] == ""
    assert DEFAULTS["media.podcast.faithfulness_model"] == ""


def test_rag_rerank_device_default_is_cpu():
    """The cross-encoder reranker must default to CPU so it stops stacking
    on the resident ~18 GB writer in VRAM (single-GPU stability core). The
    device is DB-tunable via rag_rerank_device."""
    from poindexter.services.settings_defaults import DEFAULTS, METADATA

    assert DEFAULTS["rag_rerank_device"] == "cpu"
    assert METADATA["rag_rerank_device"]["value_type"] == "string"


def test_electricity_rate_kwh_default_present():
    # UpdateUtilityRatesJob only writes this key after its first successful
    # EIA call; without a seeded default it's unset from boot until then (or
    # forever, if the shared EIA DEMO_KEY is rate-limited). Every other
    # cost_guard-adjacent tunable has a bootstrap default — this one was
    # missing.
    from poindexter.services.settings_defaults import DEFAULTS
    assert DEFAULTS["electricity_rate_kwh"] == "0.16"


def test_claude_projects_dir_seeded_empty_meaning_auto_detect():
    # Every reader falls back to ~/.claude/projects when this is empty, so the
    # empty seed changes no behaviour. A non-empty default would aim every
    # fresh install at one machine's path. An absent one left the key a phantom
    # read, excused by a lint allowlist entry that named a mirror-stripped file.
    from poindexter.services.settings_defaults import DEFAULTS, METADATA
    assert DEFAULTS["claude_projects_dir"] == ""
    assert METADATA["claude_projects_dir"]["value_type"] == "string"


def test_openclaw_memory_dir_seeded_empty_meaning_its_standard_location():
    # Empty is the reader's own fallback (~/.openclaw/workspace/memory), so the
    # seed changes no behaviour. The key name stays: it is a persisted setting
    # and OpenClaw is still a supported optional integration.
    from poindexter.services.settings_defaults import DEFAULTS, METADATA
    assert DEFAULTS["openclaw_memory_dir"] == ""
    assert METADATA["openclaw_memory_dir"] == {"owner": "memory_tap", "value_type": "string"}


def test_shared_context_dir_seeded_empty_meaning_the_source_is_off():
    # Empty must mean OFF. The reader used to default to one operator's own
    # checkout folder, so a non-empty seed here would re-bake a single
    # machine's directory layout into every install.
    from poindexter.services.settings_defaults import DEFAULTS, METADATA
    assert DEFAULTS["shared_context_dir"] == ""
    assert METADATA["shared_context_dir"] == {"owner": "memory_tap", "value_type": "string"}


def _memory_tap_setting_keys() -> set[str]:
    """Every settings key the memory tap resolves, read from its own source.

    The tap passes each key to ``_resolve`` as a string literal, but only as an
    argument to a helper, so ``settings_phantom_read_lint`` (which looks for
    ``site_config.get("<literal>")``) never sees them. Deriving the set here
    means a directory added to the tap tomorrow is checked the day it lands,
    instead of by whoever remembers to extend a hand-typed list.
    """
    import ast
    import inspect

    from poindexter.services.taps import memory

    keys: set[str] = set()
    for node in ast.walk(ast.parse(inspect.getsource(memory))):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "_resolve"
            and len(node.args) >= 2
            and isinstance(node.args[1], ast.Constant)
            and isinstance(node.args[1].value, str)
        ):
            keys.add(node.args[1].value)
    return keys


def test_every_directory_key_the_memory_tap_resolves_is_seeded():
    from poindexter.services.settings_categories import resolve_category
    from poindexter.services.settings_defaults import DEFAULTS, METADATA

    keys = _memory_tap_setting_keys()
    # A scan that found nothing has not passed: floor it on the three known
    # sources so a rename of ``_resolve`` cannot turn this into a no-op.
    assert keys >= {"claude_projects_dir", "openclaw_memory_dir", "shared_context_dir"}, keys

    for key in sorted(keys):
        assert key in DEFAULTS, f"{key} is read by the memory tap but not seeded"
        # Empty is the only safe seed: each reader has its own fallback, and a
        # path here would be one machine's path on every fresh install.
        assert DEFAULTS[key] == "", f"{key} must be seeded empty, not {DEFAULTS[key]!r}"
        assert METADATA[key]["owner"] == "memory_tap"
        assert METADATA[key]["value_type"] == "string"
        assert resolve_category(key) == "integrations"


def test_vram_budget_defaults_present():
    """The VRAM budget guard reads five DB-tunable knobs: total VRAM, the
    desktop reserve carved out so the WDDM compositor never starves, the KV
    cache dtype that sets bytes/element, the smallest context it may clamp
    to, and the on/off switch."""
    from poindexter.services.settings_defaults import DEFAULTS, METADATA

    # gpu_vram_total_gb defaults to "auto" — detected from the GPU pool, not
    # hand-set (2026-06-28). Any explicit number still overrides.
    assert DEFAULTS["gpu_vram_total_gb"] == "auto"
    assert DEFAULTS["gpu_desktop_reserve_gb"] == "3"
    # Fallback used only when auto-detection has never succeeded; tunable.
    assert DEFAULTS["gpu_vram_autodetect_fallback_gb"] == "32"
    # What Ollama runs when nobody sets OLLAMA_KV_CACHE_TYPE.
    assert DEFAULTS["ollama_kv_cache_type"] == "f16"
    assert DEFAULTS["vram_budget_min_num_ctx"] == "2048"
    assert DEFAULTS["vram_budget_guard_enabled"] == "true"
    assert METADATA["gpu_vram_total_gb"]["value_type"] == "string"
    assert METADATA["gpu_desktop_reserve_gb"]["value_type"] == "float"
    assert METADATA["gpu_vram_autodetect_fallback_gb"]["value_type"] == "float"
    assert METADATA["ollama_kv_cache_type"]["value_type"] == "string"
    assert METADATA["vram_budget_guard_enabled"]["value_type"] == "boolean"


def test_brain_cycle_watchdog_defaults_present():
    """2026-06-29 hang hardening: the brain's independent liveness-heartbeat
    cadence and faulthandler hang-dump ceiling are DB-tunable, alongside the
    merged cycle-watchdog ceiling. The cross-key invariants matter — the
    heartbeat must beat the dead-man's-switch stale threshold, and the hang-dump
    must sit above the cycle ceiling so only a genuine freeze trips it."""
    from poindexter.services.settings_defaults import DEFAULTS, METADATA

    assert DEFAULTS["brain_cycle_timeout_seconds"] == "240"
    assert DEFAULTS["brain_heartbeat_interval_seconds"] == "60"
    assert DEFAULTS["brain_hang_dump_seconds"] == "300"
    # Heartbeat cadence must stay well under the 900s dead-man's-switch stale
    # threshold or the switch fires between ticks.
    assert int(DEFAULTS["brain_heartbeat_interval_seconds"]) < 900
    # Hang-dump fires only AFTER the cycle-watchdog ceiling, so a normal
    # recoverable hang (cancelled at the ceiling, then disarmed) never triggers
    # a spurious traceback dump — only a genuine frozen loop reaches it.
    assert int(DEFAULTS["brain_hang_dump_seconds"]) > int(
        DEFAULTS["brain_cycle_timeout_seconds"]
    )
    for key in (
        "brain_cycle_timeout_seconds",
        "brain_heartbeat_interval_seconds",
        "brain_hang_dump_seconds",
    ):
        assert METADATA[key]["value_type"] == "integer"
        assert METADATA[key]["owner"] == "brain_daemon"


def test_piece4_video_hero_defaults_present():
    """Video-quality Piece 4: the swappable generative-video model seam and the
    per-video hero-shot budget cap (spec §3.3)."""
    from poindexter.services.settings_defaults import DEFAULTS, METADATA

    assert DEFAULTS["generative_video_model"] == "Wan-AI/Wan2.2-TI2V-5B"
    assert DEFAULTS["video_hero_shots_max"] == "3"
    assert METADATA["generative_video_model"]["value_type"] == "model"
    assert METADATA["video_hero_shots_max"]["value_type"] == "integer"


def test_presenter_shots_are_uncapped_by_default():
    """The opening / midpoint / closing beats are the format and the director
    adds as many more presenter shots as the script earns (operator,
    2026-09-23); a number >= 0 remains available as a GPU budget. The code
    default and the seeded default must agree."""
    from poindexter.services.media_subject_policy import DEFAULT_PRESENTER_MAX_SHOTS
    from poindexter.services.settings_defaults import DEFAULTS, METADATA

    assert DEFAULTS["video_presenter_shots_max"] == "-1"
    assert int(DEFAULTS["video_presenter_shots_max"]) == DEFAULT_PRESENTER_MAX_SHOTS
    assert METADATA["video_presenter_shots_max"]["value_type"] == "integer"


def test_qa_vision_num_predict_has_headroom_for_thinking_plus_json():
    """qwen3-vl's <think> trace shares the num_predict budget with the JSON
    verdict; the old hardcoded 400 truncated the JSON and the vision rail
    returned None on good images (#563). The default must leave real headroom
    and be int-parseable + DB-tunable."""
    from poindexter.services.settings_defaults import DEFAULTS, METADATA

    assert int(DEFAULTS["qa_vision_num_predict"]) >= 768  # > the broken 400
    assert METADATA["qa_vision_num_predict"]["value_type"] == "integer"


# ---------------------------------------------------------------------------
# Registry shape
# ---------------------------------------------------------------------------

class TestRegistryShape:
    def test_module_imports(self):
        from poindexter.services import settings_defaults
        assert hasattr(settings_defaults, "DEFAULTS")
        assert hasattr(settings_defaults, "seed_all_defaults")
        assert hasattr(settings_defaults, "keys")

    def test_defaults_is_dict_of_strings(self):
        from poindexter.services.settings_defaults import DEFAULTS
        assert isinstance(DEFAULTS, dict)
        assert len(DEFAULTS) > 0
        for k, v in DEFAULTS.items():
            assert isinstance(k, str), f"key {k!r} is not a string"
            assert k, "empty key in DEFAULTS"
            assert isinstance(v, str), f"value for {k!r} is not str: {type(v).__name__}"

    def test_video_director_model_is_writer_grade(self):
        # Director + self-critique run on the writer model, not the standard
        # tier (video-quality spec §3.1) — shared video_director_model key.
        from poindexter.services.settings_defaults import DEFAULTS, METADATA
        assert DEFAULTS["video_director_model"] == DEFAULTS["pipeline_writer_model"]
        assert METADATA["video_director_model"]["value_type"] == "model"

    def test_video_shot_qa_keys_seeded(self):
        # Per-shot vision-QA render-check loop tunables (video-quality spec §3.2).
        from poindexter.services.settings_defaults import DEFAULTS, METADATA
        assert DEFAULTS["video_shot_qa_enabled"] == "true"
        assert DEFAULTS["video_shot_qa_threshold"] == "60"
        assert DEFAULTS["video_shot_qa_max_retries"] == "2"
        assert METADATA["video_shot_qa_enabled"]["value_type"] == "boolean"
        assert METADATA["video_shot_qa_threshold"]["value_type"] == "integer"

    def test_preview_gate_keys_seeded_off(self):
        # preview_gate (component-scoped regen) ships DISABLED — develop behind
        # the flag; the default flip to 'on' is gated on end-to-end verification
        # (plan Task 12). The two caps bound the per-component regen loop (the
        # HITL runaway guard; the surface refuses past them).
        from poindexter.services.settings_defaults import DEFAULTS, METADATA
        assert DEFAULTS["pipeline_gate_preview_gate"] == "off"
        assert DEFAULTS["regen_images_max_attempts"] == "3"
        assert DEFAULTS["regen_text_max_attempts"] == "2"
        assert METADATA["pipeline_gate_preview_gate"]["value_type"] == "string"
        assert METADATA["regen_images_max_attempts"]["value_type"] == "integer"
        assert METADATA["regen_text_max_attempts"]["value_type"] == "integer"

    def test_caption_provider_keys_seeded(self):
        # media.transcribe_narration selects its ASR provider via
        # get_caption_provider → video_caption_engine (default 'speaches', the
        # already-running faster-whisper sidecar). The prior hardcoded
        # whisper_local default shelled a whisper-cli binary that was never
        # installed in the worker image, so captions silently never burned in.
        from poindexter.services.settings_defaults import DEFAULTS, METADATA
        assert DEFAULTS["video_caption_engine"] == "speaches"
        assert DEFAULTS["plugin.caption_provider.speaches.enabled"] == "true"
        assert (
            DEFAULTS["plugin.caption_provider.speaches.base_url"]
            == "http://speaches:8000/v1"
        )
        assert (
            DEFAULTS["plugin.caption_provider.speaches.model"]
            == "Systran/faster-whisper-medium"
        )
        assert METADATA["video_caption_engine"]["value_type"] == "string"
        assert (
            METADATA["plugin.caption_provider.speaches.enabled"]["value_type"]
            == "boolean"
        )
        assert (
            METADATA["plugin.caption_provider.speaches.base_url"]["value_type"]
            == "url"
        )
        # initial_prompt biases the ASR toward proper nouns (brand-name fix).
        # Defaults to '' (the NOT-NULL "unset" sentinel) so the public OSS
        # default ships no operator vocabulary and behaves as before; the
        # operator sets brand terms in their own DB.
        assert DEFAULTS["plugin.caption_provider.speaches.initial_prompt"] == ""
        assert (
            METADATA["plugin.caption_provider.speaches.initial_prompt"]["value_type"]
            == "string"
        )

    def test_no_duplicate_keys(self):
        # Python dicts can't actually contain duplicates — but verify that
        # the post-import iteration order is stable and matches the
        # ``keys()`` helper.
        from poindexter.services.settings_defaults import DEFAULTS, keys
        assert sorted(DEFAULTS.keys()) == keys()
        assert len(set(DEFAULTS.keys())) == len(DEFAULTS)

    def test_keys_helper_is_sorted_unique(self):
        from poindexter.services.settings_defaults import keys
        ks = keys()
        assert ks == sorted(ks)
        assert len(ks) == len(set(ks))

    def test_registry_size_in_expected_range(self):
        """Sanity floor/ceiling — caught accidental wholesale deletes."""
        from poindexter.services.settings_defaults import DEFAULTS
        # ~1202 today (was ~601 when this was written, ~812 at the last
        # bump). The range is meant to be generous — the floor catches a
        # wholesale delete, the ceiling a runaway/double-counting extractor
        # bug — and organic growth keeps consuming it. On 2026-09-01 TWO
        # separate PRs hit the 1200 ceiling on the same day (#3540 nudged it
        # to 1300; this one landed right behind it), which is the clearest
        # possible evidence for this comment's own standing principle: a
        # ceiling that needs raising every few PRs is measuring growth, not a
        # bug. Raised to 2500 rather than nudged again. A doubling from an
        # extractor regression (2400+) is still caught.
        assert 150 <= len(DEFAULTS) <= 2500, (
            f"Registry size {len(DEFAULTS)} outside expected range "
            f"(150-2500). Did the AST extractor regression?"
        )


# ---------------------------------------------------------------------------
# Secret-name guard
# ---------------------------------------------------------------------------

# Patterns that should NEVER appear in DEFAULTS — these belong to the
# secrets path (set_secret) and the migration auto-encrypt trigger
# (migration 0130) would mangle a placeholder value if seeded.
SECRET_NAME_PATTERNS = [
    re.compile(r".*_api_key$"),
    re.compile(r".*_api_token$"),
    re.compile(r".*_password$"),
    re.compile(r".*_secret$"),
    re.compile(r".*_secret_key$"),
    re.compile(r".*_dsn$"),
    re.compile(r".*_bot_token$"),
    re.compile(r"^api_token$"),
    re.compile(r"^cli_oauth_client_secret$"),
    re.compile(r"^jwt_secret(_key)?$"),
    re.compile(r"^session_secret$"),
    re.compile(r"^encryption_master_key$"),
    re.compile(r"^database_url$"),
    re.compile(r"^litellm_master_key$"),
]


class TestNoSecretsInRegistry:
    def test_no_secret_keys_in_defaults(self):
        from poindexter.services.settings_defaults import DEFAULTS
        offenders = [
            k for k in DEFAULTS
            if any(p.match(k) for p in SECRET_NAME_PATTERNS)
        ]
        assert offenders == [], (
            "Registry contains keys that look like secrets — these must "
            f"stay unset on fresh install: {offenders}"
        )

    def test_known_secrets_explicitly_absent(self):
        """A handful of known-secret keys we explicitly never want seeded."""
        from poindexter.services.settings_defaults import DEFAULTS
        forbidden = {
            "anthropic_api_key",
            "openai_api_key",
            "gemini_api_key",
            "google_api_key",
            "huggingface_api_key",
            "serper_api_key",
            "pexels_api_key",
            "smtp_password",
            "smtp_user",
            "telegram_bot_token",
            "telegram_chat_id",
            "discord_bot_token",
            "operator_id",
            "owner_email",
            "database_url",
            "jwt_secret_key",
            "encryption_master_key",
            "cli_oauth_client_id",
            "cli_oauth_client_secret",
            "local_postgres_password",
            "grafana_password",
            "pgadmin_password",
            "langfuse_secret_key",
            "litellm_master_key",
            "github_token",
            "vercel_token",
            "host_home",  # operator-specific path
            "gitea_password",
        }
        leaked = forbidden & set(DEFAULTS)
        assert leaked == set(), f"Forbidden secret keys present in registry: {leaked}"


# ---------------------------------------------------------------------------
# seed_all_defaults() behaviour
# ---------------------------------------------------------------------------

def _make_pool(insert_status: str = "INSERT 0 1"):
    """Build an asyncpg-shape pool whose execute() returns ``insert_status``."""
    conn = AsyncMock()
    conn.execute = AsyncMock(return_value=insert_status)

    pool = MagicMock()
    pool.acquire = MagicMock()
    pool.acquire.return_value.__aenter__ = AsyncMock(return_value=conn)
    pool.acquire.return_value.__aexit__ = AsyncMock(return_value=None)
    return pool, conn


class TestSeedAllDefaults:
    def test_no_pool_returns_zero(self):
        from poindexter.services.settings_defaults import seed_all_defaults
        assert _run(seed_all_defaults(None)) == 0

    def test_inserts_count_matches_status_strings(self):
        """When every execute() returns 'INSERT 0 1', inserted count == len(DEFAULTS).

        The total execute() call count is len(DEFAULTS) INSERTs + len(METADATA)
        UPDATE metadata passes (poindexter#756).
        """
        from poindexter.services.settings_defaults import DEFAULTS, METADATA, seed_all_defaults

        pool, conn = _make_pool("INSERT 0 1")
        n = _run(seed_all_defaults(pool))
        assert n == len(DEFAULTS)
        assert conn.execute.await_count == len(DEFAULTS) + len(METADATA)

    def test_idempotent_on_full_conflict(self):
        """When every INSERT returns 'INSERT 0 0' (ON CONFLICT fired), count is 0.

        The UPDATE metadata pass still runs (len(METADATA) calls) even when all
        INSERTs conflict — metadata is applied to both new and existing rows.
        """
        from poindexter.services.settings_defaults import DEFAULTS, METADATA, seed_all_defaults

        pool, conn = _make_pool("INSERT 0 0")
        n = _run(seed_all_defaults(pool))
        assert n == 0
        # Still issued all SQL — that's by design.
        assert conn.execute.await_count == len(DEFAULTS) + len(METADATA)

    def test_uses_on_conflict_do_nothing(self):
        """Verify INSERT calls do NOT overwrite operator-tuned values.

        The seeder also issues UPDATE calls for METADATA — those are intentional
        and don't have ON CONFLICT DO NOTHING (they're not INSERTs).  Only the
        INSERT calls are checked here.
        """
        from poindexter.services.settings_defaults import seed_all_defaults

        pool, conn = _make_pool("INSERT 0 0")
        _run(seed_all_defaults(pool))

        # Inspect only INSERT SQL calls (not UPDATE metadata calls)
        for call in nonempty(conn.execute.await_args_list, "conn.execute.await_args_list"):

            sql = call.args[0]
            if "INSERT INTO app_settings" not in sql:
                continue  # skip METADATA UPDATE calls
            assert "ON CONFLICT (key) DO NOTHING" in sql, (
                f"Seeder must use ON CONFLICT DO NOTHING — found:\n{sql}"
            )
            # And must NOT use UPSERT-style DO UPDATE — that would clobber
            # operator-tuned rows.
            assert "DO UPDATE" not in sql, (
                f"Seeder uses DO UPDATE — would clobber operator values:\n{sql}"
            )

    def test_seeds_with_is_secret_false(self):
        """Verify is_secret column is FALSE in the INSERT — never accidentally TRUE."""
        from poindexter.services.settings_defaults import seed_all_defaults

        pool, conn = _make_pool("INSERT 0 1")
        _run(seed_all_defaults(pool))

        # Look at the SQL the first call made
        first_call = conn.execute.await_args_list[0]
        sql = first_call.args[0]
        # Tolerate either case, with surrounding whitespace
        assert re.search(r"\bFALSE\b", sql, re.IGNORECASE), (
            "Seeder must mark seeded rows is_secret=FALSE so the encrypt "
            f"trigger doesn't mangle the placeholder value:\n{sql}"
        )


# ---------------------------------------------------------------------------
# Group-classification stays sensible
# ---------------------------------------------------------------------------

class TestGroupingMakesSense:
    def test_qa_keys_are_grouped_together(self):
        """All qa_* keys in DEFAULTS should appear in the same logical block.

        Catches the regression where a new section splits qa_* across
        non-adjacent blocks in the DEFAULTS dict (annoying for grep/review).
        Only DEFAULTS is checked — the METADATA dict groups keys by concern
        (security, QA, RAG, …) not by name prefix, so qa_ entries scattered
        across METADATA are expected.
        """
        from pathlib import Path

        import poindexter.services.settings_defaults as mod
        text = Path(mod.__file__).read_text(encoding="utf-8")

        # Restrict to lines inside the DEFAULTS dict only (stop at METADATA).
        lines = text.splitlines()
        defaults_lines = []
        in_defaults = False
        for line in lines:
            if line.startswith("DEFAULTS"):
                in_defaults = True
            if in_defaults and line.startswith("METADATA"):
                break
            if in_defaults:
                defaults_lines.append(line)

        qa_lines = []
        for i, line in enumerate(defaults_lines, start=1):
            stripped = line.lstrip()
            if stripped.startswith("'qa_") or stripped.startswith('"qa_'):
                qa_lines.append(i)

        if len(qa_lines) < 2:
            return  # Nothing to check
        span = qa_lines[-1] - qa_lines[0]
        # All qa_ keys in DEFAULTS should fit inside a contiguous-ish block
        # (some interleaving with comments is fine). Two legitimate clusters
        # exist: the qa_*_model config keys that live with the other model keys
        # (qa_fallback_writer_model / qa_rewrite_model / qa_*_vision_*), and the
        # qa scoring + gate-behavior cluster (qa_accuracy_* … qa_rewrite_max_attempts
        # / qa_flag_instead_of_reject). The slack accommodates that ~210-line gap
        # plus the non-qa keys that legitimately live in it (e.g. the writer_*
        # block — writer_length_expansion_enabled / writer_min_length_ratio, the
        # RAG section's niche_internal_rag_* storyworthy-selection keys and the
        # niche_external_grounding_* keys (#822), writer_rag_source_filter, and
        # the plugin.llm_provider.litellm.* provider flags — allow_paid_base_url
        # / disable_aiohttp_transport / anthropic_prompt_caching); a genuinely
        # new far-flung qa_ section (keys hundreds of lines from the cluster)
        # would still overshoot it. Bumped 315→319 for writer_min_substance_words
        # (poindexter#806), a 4-line sibling of writer_min_draft_chars in the
        # same already-tolerated writer_* interleave. Bumped 319→323 for a
        # 3-line comment on rag_hybrid_enabled (glad-labs-stack#2133), same
        # already-tolerated RAG-section interleave. Bumped 323→345 for the
        # qa.title_coherence rail block (2026-07-24): three qa_title_coherence_*
        # keys with their comments plus the title_content_excerpt_chars sibling,
        # all inside the existing qa cluster's tolerated interleave. Bumped
        # 345→349 for ollama_model_validation_skip_keys (poindexter#941), a
        # 4-line sibling of ollama_model_validation_enabled in the same
        # already-tolerated interleave — it belongs beside use_ollama, and the
        # only way to keep it out of this span would be to exile it ~300 lines
        # from the setting it extends. Bumped 349→355 for the judge-calibration
        # block (poindexter#985): qa_review_content_max_chars +
        # model_eval_critic_* + quality_model_watch_keys with their comments
        # live beside the model-eval section inside the qa cluster's
        # tolerated interleave. Bumped 355→364 for the rescue-yield watchdog
        # keys (poindexter#986): qa_rescue_yield_* with their comment sit
        # directly beside qa_rewrite_max_attempts — the setting they extend —
        # inside the same cluster. Bumped 364→371 for the screenshot provider
        # (poindexter#1002): three plugin.image_provider.screenshot.* keys with
        # their comment sit beside plugin.image_provider.flux_schnell.server_url
        # — the same plugin.* interleave this span already tolerates for the
        # plugin.llm_provider.litellm.* flags noted above. Bumped 371→381 for
        # the judge-call timeout keys (2026-08-14): qa_critic_timeout_seconds +
        # qa_gate_timeout_seconds with their comment sit directly beside
        # qa_review_content_max_chars — the #985 judge block they extend —
        # inside the same cluster. Bumped 381→387 for
        # qa_gate_retry_backoff_seconds (poindexter#1012), which sits directly
        # under the qa_gate_timeout_seconds key it complements; 387→397 for
        # the qa_self_claim_* trio (poindexter#1007), seated directly under
        # the qa_title_coherence_* rail block they mirror. Bumped 397→406 for
        # research_require_fetched_source_for_citation, seated directly beside
        # research_extract_web_content — the setting it gates — inside the
        # web-research interleave this span already tolerates. Bumped 406→416
        # for writer_self_review_review_model (2026-08-28), seated directly
        # beside writer_self_review_model — the pin it splits off — inside the
        # self-review block this span already contains. Bumped 416→428 for the
        # writer_self_review_thinking_* pair (2026-08-28), seated in that same
        # self-review block beside the pin whose thinking budget they set.
        # Bumped 428→434 for rag_rerank_max_chars, seated directly beside
        # rag_rerank_device inside the RAG-section interleave noted above —
        # it is the third knob of the same reranker. Bumped 434→442 for the
        # writer_rag_context_snippet_max_chars raise (2026-08-29) — a comment
        # on a key already inside the tolerated writer_rag interleave,
        # recording why 500 could never bind and what bounds the new value.
        # Bumped 442->460 for the poindexter#1033 step-2/3 keys (2026-08-29):
        # rag_graph_expand_{enabled,max_neighbours,seed_k} seated beside
        # rag_hybrid_enabled (graph expansion is a retrieval stage stacked with
        # hybrid and rerank), and the retrieval_eval_* block seated beside
        # rag_rerank_max_chars. Both sit inside the RAG-section interleave this
        # span already tolerates rather than opening a new one. Bumped 460->470
        # for the 12-line plugin.image_provider.chart.* block: the chart
        # provider's four keys belong beside plugin.image_provider.screenshot.*
        # (same capability, adjacent for grep/review), and those already sit
        # inside this tolerated interleave — moving them out to shrink the
        # number would separate siblings, which is the readability cost this
        # test exists to prevent. Bumped 470->500 for the six
        # qa_numeric_fidelity_* keys: they are qa_ keys seated directly beside
        # their sibling deterministic rail's qa_self_claim_* block, i.e. INSIDE
        # the cluster this test wants them in — the span grew because the
        # cluster did, which is the healthy direction.
        #
        # Bumped 500->700 rather than nudged again. The recurring pressure is
        # STRUCTURAL, not qa_ drift: the whole `plugin.image_provider.*` block
        # sits inside this span (DEFAULTS lines ~1425-1451 of a ~1318-1821
        # window), so every image-provider key ever added widens it without
        # scattering a single qa_ key. This test measures qa_ CONTIGUITY, and
        # that is still what it catches — a genuinely far-flung new qa_
        # section (hundreds of lines out) still overshoots 700. Re-tightening
        # means moving the image block out of the window, which is a layout
        # change with its own review, not a side effect of adding a chart key.
        assert span < 700, (
            f"qa_ keys span {span} lines in DEFAULTS — likely split across "
            "non-adjacent sections (regression in GROUPS classifier)."
        )


# ---------------------------------------------------------------------------
# No dangling (uninstalled) model defaults
# ---------------------------------------------------------------------------

# A deleted local model that must never back a seeded ``*_model`` default:
# ``gemma4:31b`` was removed 2026-06-28 (redundant with the custom QAT writer —
# both 18-19GB, so keeping both just thrashed VRAM on swaps). ``gemma3`` was
# forbidden here too (uninstalled on the operator rig in a 2026-06 upgrade), but
# it's since back as the public OSS writer default AND present on the rig, so
# it's allowed again. The opposite concern — operator-PRIVATE custom tags
# (gemma-4-31B-it-qat / glm-4.7-5090) must NOT leak into the OSS seeds — is
# guarded by tests/unit/services/test_oss_seed_model_hygiene.py.
# See the ops memory note ``ollama-model-settings-dangle-after-upgrade``.
_UNINSTALLED_MODEL_SUBSTRS = ("gemma4:31b",)


class TestNoDanglingModelDefaults:
    """Guard both surfaces that re-seed ``*_model`` app_settings on a clean
    boot: the Python ``DEFAULTS`` registry (the settings-reset path) and the
    squashed ``0000_baseline.seeds.sql`` (the fresh-install path that actually
    wins, because migrations run before ``seed_all_defaults`` and both use
    ``ON CONFLICT DO NOTHING``).
    """

    def test_registry_defaults_have_no_uninstalled_model(self):
        from poindexter.services.settings_defaults import DEFAULTS

        offenders = {
            k: v for k, v in DEFAULTS.items()
            if any(s in v for s in _UNINSTALLED_MODEL_SUBSTRS)
        }
        assert offenders == {}, (
            "settings_defaults.DEFAULTS still seed a deleted model "
            f"{_UNINSTALLED_MODEL_SUBSTRS}: {offenders}. Repoint to a public "
            "successor (gemma3:27b / qwen3:8b / phi4:14b)."
        )

    def test_baseline_seed_values_have_no_uninstalled_model(self):
        import re
        from pathlib import Path

        from poindexter.services import settings_defaults

        seeds = (
            Path(settings_defaults.__file__).parent
            / "migrations"
            / "0000_baseline.seeds.sql"
        )
        text = seeds.read_text(encoding="utf-8")

        # Pull (key, value) from each app_settings INSERT. The key and value
        # are the first two single-quoted fields and never contain embedded
        # quotes; descriptions (which may legitimately reference model
        # history) come later and are deliberately ignored.
        row_re = re.compile(
            r"INSERT INTO app_settings \([^)]*\) VALUES \('([^']*)',\s*'([^']*)'"
        )
        offenders = {
            key: value
            for key, value in row_re.findall(text)
            if any(s in value for s in _UNINSTALLED_MODEL_SUBSTRS)
        }
        assert offenders == {}, (
            "0000_baseline.seeds.sql seeds an uninstalled model "
            f"{_UNINSTALLED_MODEL_SUBSTRS} on fresh installs "
            f"(baseline wins over settings_defaults): {offenders}. Repoint "
            "each seeded value to an installed successor."
        )


# ---------------------------------------------------------------------------
# qa.rewrite rescue reviser must not silently default back to glm-4.7-5090
# ---------------------------------------------------------------------------

class TestQaRewriteReviserDefault:
    """``qa_rewrite_model`` (the qa.rewrite rescue reviser) must NOT default to
    ``glm-4.7-5090`` on either seed surface.

    The #1692 bakeoff (2026-06-18) chose ``glm-4.7-5090`` here as a cautious,
    cross-model final-pass reviser. But on the 5090+3090 rig (3 hot models, 2
    cards) glm cannot stay resident beside the 24GB gemma writer, so every
    rescue cold-loaded a 19GB thinking model that timed out mid-``<think>`` and
    returned empty ~2x/day (``qa_rewrite_empty_revision``) — turning a rescuable
    post into a final reject. Reverted to the resident writer (empty default)
    2026-06-28.

    Empty = reuse ``pipeline_writer_model`` (gemma), already resident, so the
    rescue never reloads. If you restore ``glm-4.7-5090`` here you MUST first
    pin it warm on the 3090 (``project_multi_gpu_pool``) — then delete this
    test and explain why in the PR. Mirrors the dual-surface guard in
    ``TestNoDanglingModelDefaults`` (baseline wins on fresh install because
    migrations run before ``seed_all_defaults`` and both use ON CONFLICT DO
    NOTHING).
    """

    _THRASH_REVISER = "glm-4.7-5090"

    def test_registry_default_not_thrash_reviser(self):
        from poindexter.services.settings_defaults import DEFAULTS

        val = DEFAULTS.get("qa_rewrite_model", "")
        assert self._THRASH_REVISER not in val, (
            f"settings_defaults.DEFAULTS re-points qa_rewrite_model at "
            f"{self._THRASH_REVISER!r} ({val!r}) — it cold-loads under 5090+3090 "
            "VRAM thrash and returns empty. Keep it empty (reuse the resident "
            "writer) unless glm is pinned warm on the 3090."
        )

    def test_baseline_seed_default_not_thrash_reviser(self):
        import re
        from pathlib import Path

        from poindexter.services import settings_defaults

        seeds = (
            Path(settings_defaults.__file__).parent
            / "migrations"
            / "0000_baseline.seeds.sql"
        )
        text = seeds.read_text(encoding="utf-8")
        row_re = re.compile(
            r"INSERT INTO app_settings \([^)]*\) VALUES \('([^']*)',\s*'([^']*)'"
        )
        seeded = dict(row_re.findall(text))
        val = seeded.get("qa_rewrite_model", "")
        assert self._THRASH_REVISER not in val, (
            f"0000_baseline.seeds.sql seeds qa_rewrite_model={val!r} on fresh "
            f"installs (baseline wins over settings_defaults) — re-points the "
            f"rescue reviser at {self._THRASH_REVISER!r}, which thrashes VRAM and "
            "returns empty. Seed it empty unless glm is pinned warm on the 3090."
        )


# ---------------------------------------------------------------------------
# Retired settings must stay retired
# ---------------------------------------------------------------------------

class TestRetiredSettings:
    """Pin settings that were deliberately removed so they can't creep back.

    ``findings.topic_gap.min_severity`` was seeded as ``'info'`` in the
    baseline, but that value was always wrong: ``findings_alert_router``
    has a SQL floor that drops ``info`` findings BEFORE per-kind
    ``min_severity`` policy is consulted, so the row was inert and
    misleading. ``glad-labs-stack#1471`` fixed the emit site
    (``analyze_topic_gaps.py``) to emit at ``severity="warn"``;
    migration ``20260612_060000_drop_topic_gap_min_severity`` deletes the
    stale row from prod. The key must not re-appear in the seeder.

    If you need to add a CORRECT ``findings.topic_gap.min_severity``
    value (e.g. ``"warning"`` or ``"critical"``), delete this test and
    explain why in the PR — the current correct behaviour is to rely on
    ``_delivery_for``'s default floor (``"warning"``), which is right
    for a Discord-routed finding.
    """

    def test_topic_gap_min_severity_absent_from_defaults(self):
        from poindexter.services.settings_defaults import DEFAULTS

        assert "findings.topic_gap.min_severity" not in DEFAULTS, (
            "findings.topic_gap.min_severity must NOT be seeded — the default "
            "'info' was inert (SQL floor drops info before per-kind policy runs) "
            "and the 'warn' emit in analyze_topic_gaps.py makes it redundant. "
            "See glad-labs-stack#1471 and migration "
            "20260612_060000_drop_topic_gap_min_severity."
        )


# ---------------------------------------------------------------------------
# Deprecated settings (lifecycle columns, not hard-delete)
# ---------------------------------------------------------------------------

class TestDeprecatedSettings:
    """Keys kept as tombstones via the lifecycle columns (deprecated +
    superseded_by) instead of hard-deleted. ``seed_settings_metadata`` applies
    the flag every boot (fresh + prod via ``UPDATE … IS DISTINCT FROM``) and
    ``SiteConfig.get()`` warns once-per-boot on read, pointing callers at the
    replacement key.
    """

    def test_nvidia_exporter_url_deprecated(self):
        """nvidia_exporter_url went dead when PR #1827 moved gpu_scheduler onto
        Prometheus (gpu_metrics_prometheus_url); nothing reads it anymore."""
        from poindexter.services.settings_defaults import DEFAULTS, METADATA

        meta = METADATA.get("nvidia_exporter_url")
        assert meta is not None, "nvidia_exporter_url must be marked in METADATA"
        assert meta.get("deprecated") is True
        assert meta.get("superseded_by") == "gpu_metrics_prometheus_url"
        # The replacement must be a live, seeded key (breadcrumb can't dangle).
        assert "gpu_metrics_prometheus_url" in DEFAULTS

    def test_every_deprecated_key_supersedes_a_live_key(self):
        """Invariant guarding all future deprecations: a deprecated key's
        superseded_by must point at a key that still exists in DEFAULTS."""
        from poindexter.services.settings_defaults import DEFAULTS, METADATA

        for key, meta in nonempty(METADATA.items(), "METADATA.items()"):
            if not meta.get("deprecated"):
                continue
            target = meta.get("superseded_by")
            assert target, f"{key} is deprecated but has no superseded_by"
            assert target in DEFAULTS, (
                f"{key} superseded_by={target!r}, which is not a live "
                "DEFAULTS key"
            )


# ---------------------------------------------------------------------------
# DataFabric URLs must seed internal DNS, never localhost
# ---------------------------------------------------------------------------

class TestDataFabricUrlsAreInternalDns:
    """DataFabric clients run inside the worker/brain containers, so the
    seeded ``data_fabric_*_url`` defaults must use compose-service DNS — a
    ``localhost`` value resolves to the container itself (the in-container
    footgun PR #1827 fixed for the GPU URL). Companion to the DEFAULT_URL
    constant test in tests/unit/services/data_fabric/test_data_fabric.py;
    this guards the *seed* surface that populates fresh installs.
    """

    EXPECTED = {
        "data_fabric_prometheus_url": "http://prometheus:9090",
        "data_fabric_loki_url": "http://loki:3100",
        "data_fabric_tempo_url": "http://tempo:3200",
        "data_fabric_pyroscope_url": "http://pyroscope:4040",
    }

    def test_data_fabric_defaults_use_internal_dns(self):
        from poindexter.services.settings_defaults import DEFAULTS

        for key, expected in nonempty(self.EXPECTED.items(), "self.EXPECTED.items()"):

            actual = DEFAULTS.get(key)
            assert actual == expected, (
                f"{key} default = {actual!r}; expected {expected!r}. A "
                "localhost default resolves to the container itself."
            )


# ---------------------------------------------------------------------------
# Hardcoded-value externalisation audit keys
# ---------------------------------------------------------------------------

class TestConfigExternalisationAuditKeys:
    """Keys added by the hardcoded-value externalisation audit. Each replaced
    a literal that used to bypass app_settings; the seeded default must match
    the prior in-code constant so the cutover is behaviour-preserving.
    """

    # key -> seeded default (must equal the old in-code literal)
    EXPECTED = {
        # Web fact-check rail (modules/content/multi_model_qa.py)
        "qa_web_factcheck_match_ratio": "0.6",
        "qa_web_factcheck_num_results": "3",
        "qa_web_factcheck_snippet_chars": "500",
        "qa_web_factcheck_min_term_len": "2",
        "qa_web_factcheck_max_claims": "3",
        # Image-style rotation window (services/image_style_rotation.py)
        "image_style_history_size": "10",
        "image_style_history_ttl_seconds": "3600",
        # Local GPU render timeouts (image / audio providers).
        # image_render_timeout_seconds is NOT in this audit list: its default
        # was deliberately bumped 240->300 on 2026-07-13 for the OCR gate's
        # retry budget (see settings_defaults.py), so it's no longer tracking
        # a behaviour-preserving cutover of an old in-code literal.
        "audio_render_timeout_seconds": "180",
        # Worker heartbeat cadence (services/worker_service.py)
        "worker_heartbeat_interval_seconds": "30",
        # URL scraper limits (services/url_scraper.py)
        "url_scraper_timeout_seconds": "15",
        "url_scraper_max_content_chars": "50000",
        # Tap ingest chunk size (services/taps/_chunking.py)
        "tap_chunk_max_chars": "6000",
    }

    def test_audit_keys_present_with_expected_defaults(self):
        from poindexter.services.settings_defaults import DEFAULTS

        for key, val in nonempty(self.EXPECTED.items(), "self.EXPECTED.items()"):

            assert key in DEFAULTS, f"{key} missing from DEFAULTS (audit regression)"
            assert DEFAULTS[key] == val, (
                f"{key} default drifted: {DEFAULTS[key]!r} != {val!r}"
            )

    def test_audit_numeric_defaults_parse(self):
        """Every audit key is consumed via get_int/get_float — the seeded
        string default must parse as the right numeric type."""
        from poindexter.services.settings_defaults import DEFAULTS

        float_keys = {"qa_web_factcheck_match_ratio"}
        for key in self.EXPECTED:
            if key in float_keys:
                float(DEFAULTS[key])
            else:
                int(DEFAULTS[key])  # raises if the default isn't an int string


def test_rebuild_images_timeout_default_present():
    from poindexter.services.settings_defaults import DEFAULTS

    assert DEFAULTS["post_edit_rebuild_images_timeout_s"] == "600"


def test_post_edit_image_timeout_default_covers_a_full_corpus_rebuild():
    """replace-image / remove-image --which featured run export_full_rebuild
    inline on a published post, re-uploading every published post's JSON.

    Measured 2026-07-31: 43.4s at 164 posts. The old hardcoded 30s client
    timeout was already below that, so a successful edit surfaced to the
    operator as a ReadTimeout. Keep enough headroom for corpus growth.
    """
    from poindexter.services.settings_defaults import DEFAULTS

    assert float(DEFAULTS["post_edit_image_timeout_s"]) >= 120.0


def test_seed_insert_binds_resolved_category(monkeypatch):
    """The seed INSERT must bind resolve_category(key), never a literal
    'general'. Otherwise every seeded key piles into the 'general' bucket
    (the mess this whole taxonomy work fixes)."""
    import poindexter.services.settings_defaults as sd

    captured: dict = {}

    class _FakeConn:
        async def execute(self, sql, *args):
            if "INSERT INTO app_settings" in sql and "category" in sql:
                captured["sql"] = sql
                captured["args"] = args
            return "INSERT 0 1"

        # fetch/executemany stubbed so this test survives the boot-reconcile
        # pass (which runs on the same connection).
        async def fetch(self, sql, *args):
            return []

        async def executemany(self, sql, args):
            return None

    class _FakeAcquire:
        async def __aenter__(self):
            return _FakeConn()

        async def __aexit__(self, *a):
            return False

    class _FakePool:
        def acquire(self):
            return _FakeAcquire()

    # findings_alert_route_watermark resolves to 'observability'.
    monkeypatch.setattr(sd, "DEFAULTS", {"findings_alert_route_watermark": "0.5"})
    monkeypatch.setattr(sd, "METADATA", {})
    _run(sd.seed_all_defaults(_FakePool()))

    assert "'general'" not in captured["sql"]
    assert "observability" in captured["args"]


def test_boot_reconcile_restamps_only_wrong_categories(monkeypatch):
    """seed_all_defaults re-stamps rows whose category != resolve_category(key)
    and leaves already-correct rows untouched (0 writes in steady state)."""
    import poindexter.services.settings_defaults as sd

    planted = [
        {"key": "findings_alert_route_watermark", "category": "general"},  # -> observability
        {"key": "qa_pass_threshold", "category": "quality"},  # already correct
        {"key": "monthly_spend_limit_usd", "category": "general"},  # -> cost
    ]
    captured: dict = {}

    class _FakeConn:
        async def execute(self, sql, *args):
            return "INSERT 0 0"

        async def fetch(self, sql, *args):
            return [dict(r) for r in planted]

        async def executemany(self, sql, args):
            captured["updates"] = list(args)

    class _FakeAcquire:
        async def __aenter__(self):
            return _FakeConn()

        async def __aexit__(self, *a):
            return False

    class _FakePool:
        def acquire(self):
            return _FakeAcquire()

    monkeypatch.setattr(sd, "DEFAULTS", {})
    monkeypatch.setattr(sd, "METADATA", {})
    _run(sd.seed_all_defaults(_FakePool()))

    updates = {key: cat for (cat, key) in captured["updates"]}
    assert updates == {
        "findings_alert_route_watermark": "observability",
        "monthly_spend_limit_usd": "cost",
    }
    # the already-correct row is NOT rewritten
    assert "qa_pass_threshold" not in updates


def test_caption_display_defaults_seeded():
    """Caption sizing/chunking knobs (2026-08-24 giant-caption fix).

    Size is a PERCENT of frame height (resolution-independent — the legacy
    raw-ASS ``caption_font_size`` rendered ~10% of frame height per line on
    the 9:16 short); cues are word-budgeted per lane before the SRT is
    written. All of it must be operator-tunable from the DB.
    """
    from poindexter.services.settings_defaults import DEFAULTS, METADATA

    assert DEFAULTS["media.caption.short_max_cue_words"] == "5"
    assert DEFAULTS["media.caption.long_max_cue_words"] == "14"
    assert DEFAULTS["media.caption.min_cue_seconds"] == "0.6"
    assert DEFAULTS["media.caption.cue_lead_ms"] == "120"
    assert DEFAULTS[
        "plugin.media_compositor.ffmpeg_local.caption_font_height_pct"
    ] == "4.5"
    assert DEFAULTS[
        "plugin.media_compositor.ffmpeg_local.caption_position_portrait"
    ] == "middle"
    assert DEFAULTS[
        "plugin.media_compositor.ffmpeg_local.caption_position_landscape"
    ] == "bottom"
    assert DEFAULTS[
        "plugin.media_compositor.ffmpeg_local.caption_force_style_extra"
    ] == ""

    assert METADATA["media.caption.short_max_cue_words"]["value_type"] == "integer"
    assert METADATA["media.caption.min_cue_seconds"]["value_type"] == "float"
    assert METADATA["media.caption.cue_lead_ms"]["value_type"] == "integer"
    assert METADATA[
        "plugin.media_compositor.ffmpeg_local.caption_font_height_pct"
    ]["value_type"] == "float"
    # The legacy raw-ASS-unit + single-position keys stay UNSEEDED: '' /
    # absent means unset, and the compositor only honors them when an
    # operator explicitly set them pre-2026-08.
    assert "plugin.media_compositor.ffmpeg_local.caption_font_size" not in DEFAULTS
    assert "plugin.media_compositor.ffmpeg_local.caption_position" not in DEFAULTS


def test_video_topic_escalation_defaults_seeded():
    """Off-topic stock escalation (2026-08-27): a stock shot the vision QA
    keeps scoring below threshold is re-rendered as an on-theme AI still
    rather than shipped as unrelated B-roll."""
    from poindexter.services.settings_defaults import DEFAULTS, METADATA

    assert DEFAULTS["video_shot_topic_escalation_enabled"] == "true"
    assert DEFAULTS["video_shot_escalation_styles"] == ""
    assert METADATA["video_shot_topic_escalation_enabled"]["value_type"] == "boolean"
    assert METADATA["video_shot_escalation_styles"]["value_type"] == "string"


def test_video_endcard_defaults_seeded():
    """Branded CTA end-card knobs (2026-08-25): the CTA tail renders over the
    pure-PIL brand card instead of a leftover stock clip."""
    from poindexter.services.settings_defaults import DEFAULTS, METADATA

    assert DEFAULTS["video_endcard_enabled"] == "true"
    assert DEFAULTS["video_endcard_min_seconds"] == "2.5"
    assert DEFAULTS["video_endcard_max_seconds"] == "8"
    assert DEFAULTS["video_endcard_tagline"] == ""
    assert METADATA["video_endcard_enabled"]["value_type"] == "boolean"
    assert METADATA["video_endcard_min_seconds"]["value_type"] == "float"
    assert METADATA["video_endcard_max_seconds"]["value_type"] == "float"
    assert METADATA["video_endcard_tagline"]["value_type"] == "string"
    assert METADATA["video_endcard_enabled"]["owner"] == "media_render"
    # On-theme card (2026-08-26): operator logo path — a worker-container
    # FILE path (never a repo asset; branding must not reach the public
    # mirror). '' = no logo.
    assert DEFAULTS["video_endcard_logo_path"] == ""
    assert METADATA["video_endcard_logo_path"]["value_type"] == "string"



def test_metadata_value_types_are_accepted_by_the_db_check():
    """Every METADATA value_type must be one the app_settings CHECK admits.

    Nine entries said 'number' / 'enum' (not in the set); the seeder's UPDATE
    for the first of them raised, the whole lifecycle pass died in a silent
    except, and 192 rows kept owner=NULL for months (2026-09-12). The allowed
    set is read from the baseline schema so this cannot drift from the DB.
    """
    import re
    from pathlib import Path

    from poindexter.services.settings_defaults import METADATA

    schema = (
        Path(__file__).resolve().parents[3]
        / "poindexter" / "services" / "migrations" / "0000_baseline.schema.sql"
    ).read_text(encoding="utf-8")
    m = re.search(r"app_settings_value_type_check CHECK \(\(value_type = ANY \(ARRAY\[(.*?)\]", schema)
    assert m, "value_type CHECK not found in the baseline schema"
    allowed = set(re.findall(r"'([a-z_]+)'::text", m.group(1)))
    assert {"string", "integer", "float", "boolean"} <= allowed
    bad = {k: v.get("value_type") for k, v in METADATA.items() if v.get("value_type") not in allowed | {None}}
    assert not bad, f"METADATA value_type outside the DB CHECK set: {bad}"


def test_media_qa_findings_are_routed_not_log_only():
    """Every media-QA finding kind must carry its own delivery policy.

    Without one they inherit ``findings.default.delivery='log_only'``, which
    is deliberately inert — so the whole podcast/video QA surface emitted into
    audit_log and told nobody. On prod that was 74 long-silence findings (23 of
    them on shipped episodes) and every faithfulness result, routed nowhere for
    three months while four config surfaces read "on".

    Routine-ops → Discord per ``feedback_telegram_vs_discord``; none of these
    is a page.
    """
    from poindexter.services.settings_defaults import DEFAULTS

    kinds = (
        "audio_long_silence",
        "audio_clipping",
        "audio_too_quiet",
        "audio_duration_mismatch",
        "podcast_faithfulness_low",
        "podcast_persist_failed",
        "media_layer2_unavailable",
        "media_judge_is_writer",
    )
    for kind in kinds:
        delivery = DEFAULTS.get(f"findings.{kind}.delivery")
        assert delivery == "discord", f"{kind} delivery={delivery!r}"
        # min_severity must admit the severity these are actually emitted at.
        assert DEFAULTS[f"findings.{kind}.min_severity"] == "warn", kind
        # A cooldown is required: the dedup_key carries the task/post id, so
        # every episode is a fresh fingerprint and dispatcher dedup cannot
        # collapse a batch — the per-kind cooldown is the only throttle.
        assert int(DEFAULTS[f"findings.{kind}.cooldown_minutes"]) > 0, kind
        assert DEFAULTS[f"findings.{kind}.fallback"], kind
