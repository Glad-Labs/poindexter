"""The settings dropped since 2026-12-27 stay unread, and only they are deleted.

``settings_seed_drift_lint`` already fails if a seed brings a key back. These
tests cover what it doesn't: that no code reads the keys, and that the
migrations name no key code still uses.
"""

from __future__ import annotations

import re
from importlib import import_module
from pathlib import Path

import pytest

_MIGRATIONS = [
    import_module(f"poindexter.services.migrations.{name}")
    for name in (
        "20261227_152858_drop_settings_and_the_topic_gate_nothing_reads",
        "20261227_153329_drop_the_settings_only_the_old_qa_review_read",
        "20261227_154934_drop_the_redis_cache_switch",
        "20261230_030215_drop_the_gpu_settings_only_the_old_setup_script_filled_in",
    )
]
_DROPPED = [key for migration in _MIGRATIONS for key in migration.ORPHANED_KEYS]
_PKG = Path(_MIGRATIONS[0].__file__).resolve().parents[2]
_LIVE_NEIGHBOURS = {
    "plugin.job.sync_affiliate_clicks",
    "redis_url",
    "gpu_model",
    "voice_agent_brain_mode",
    "qa_fallback_critic_model",
    "qa_final_score_threshold",
    "qa_web_factcheck_max_claims",
    "pipeline_gate_preview_gate",
    "topic_discovery_length_distribution",
}


@pytest.fixture(scope="module")
def sources() -> str:
    files = [p for p in _PKG.rglob("*.py") if "migrations" not in p.parts]
    assert len(files) > 500, f"only {len(files)} modules scanned; has the package moved?"
    return "\n".join(p.read_text(encoding="utf-8") for p in files)


@pytest.mark.parametrize("key", _DROPPED)
def test_no_code_reads_the_key(sources: str, key: str) -> None:
    assert not re.search(rf"""['"]{re.escape(key)}['"]""", sources)


@pytest.mark.parametrize("key", sorted(_LIVE_NEIGHBOURS))
def test_a_live_key_with_a_similar_name_is_kept(key: str) -> None:
    assert key not in _DROPPED
