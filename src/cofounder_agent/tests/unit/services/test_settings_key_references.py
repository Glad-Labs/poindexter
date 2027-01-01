"""Tests for ``services/settings_key_references.py``: what counts as naming a key."""

from __future__ import annotations

from pathlib import Path

import pytest

import poindexter
from poindexter.services.settings_defaults import DEFAULTS, METADATA
from poindexter.services.settings_key_references import (
    KeyReferences,
    package_sources,
    scan,
    seeded_keys,
)

PACKAGE = Path(poindexter.__file__).resolve().parent


def _refs(text: str, suffix: str = ".py") -> KeyReferences:
    refs = KeyReferences()
    refs.add(text, suffix)
    return refs


@pytest.mark.parametrize(
    ("source", "suffix", "key"),
    [
        ('sc.get("daily_post_limit", 1)', ".py", "daily_post_limit"),
        ("sql = \"SELECT value FROM app_settings WHERE key = 'grafana_url'\"", ".py", "grafana_url"),
        ("sql = f\"... key = 'grafana_url' {tail}\"", ".py", "grafana_url"),
        ('f"regen_{kind}_max_attempts"', ".py", "regen_images_max_attempts"),
        ('f"{slug}_auto_publish_threshold"', ".py", "dev_diary_auto_publish_threshold"),
        ('PREFIX = "persona."', ".py", "persona.bolt.voice"),
        ("sql = \"... LIKE 'findings.%.%'\"", ".py", "findings.broken_link.delivery"),
        ('pattern = "plugin.job.%"', ".py", "plugin.job.morning_brief"),
        ('local k="backup_${BACKUP_TIER}_enabled"', ".sh", "backup_daily_enabled"),
        ("const k = `operator_theme_${name}`;", ".js", "operator_theme_dark"),
        ('{"rawSql": "... WHERE key = \'pipeline_gate_slo\'"}', ".json", "pipeline_gate_slo"),
    ],
)
def test_a_key_the_code_reads_is_named(source: str, suffix: str, key: str) -> None:
    assert _refs(source, suffix).names(key)


@pytest.mark.parametrize(
    ("source", "key"),
    [
        ("# reads seo_scope\nx = 1", "seo_scope"),
        ('"""Reads ``seo_scope``."""\nx = 1', "seo_scope"),
        ('def f():\n    """Reads seo_scope."""\n    return 1', "seo_scope"),
        # Another key that merely starts or ends the same way.
        ('sc.get("discord_ops_webhook_url")', "discord_ops_channel_id"),
        ('sc.get("pipeline_writer_model_fallback")', "pipeline_writer_model"),
        # A piece of an f-string is not a prefix.
        ('f"regen_{kind}_max_attempts"', "regen_something_else"),
        # Too vague to vouch for anything.
        ('f"{name}_enabled"', "daily_enabled"),
        ('f"{a}{b}"', "daily_enabled"),
    ],
)
def test_a_mention_that_is_not_a_read_does_not_count(source: str, key: str) -> None:
    assert not _refs(source).names(key)


def test_seeded_keys_agree_with_the_real_defaults() -> None:
    """Parsed from text, because the CI runner can't import the package."""
    deprecated = {k for k, meta in METADATA.items() if meta.get("deprecated")}
    assert deprecated, "no deprecated key left: drop this half of the test"
    seeded = seeded_keys(PACKAGE)
    assert set(DEFAULTS) - deprecated <= seeded
    assert not deprecated & seeded


def test_declaration_files_are_not_sources() -> None:
    names = {p.relative_to(PACKAGE).as_posix() for p in package_sources(PACKAGE)}
    assert "services/settings_service.py" in names
    assert "services/settings_defaults.py" not in names
    assert not [n for n in names if n.startswith("services/migrations/")]


def test_the_real_package_names_real_settings() -> None:
    refs = scan(package_sources(PACKAGE))
    assert refs.files > 500
    assert refs.names("daily_post_limit")
    assert not refs.names("a_setting_nobody_ever_wrote")
