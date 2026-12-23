"""The brain's public-site check looks at the install's own site.

It read only the ``SITE_URL`` environment variable, and the public compose
file defaulted that to the author's site. So every install polled
``www.gladlabs.io`` every five minutes, reported that site's post count as its
own health, and restarted its own worker whenever that site did not answer.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from poindexter.brain import health_probes as hp


def _settings(values: dict[str, str]):
    async def read(_pool, key, default=""):
        return values.get(key, default)

    return read


def _http(result):
    seen: list[str] = []

    def fake(url, timeout=None):
        seen.append(url)
        return result

    return fake, seen


@pytest.fixture
def no_env_site(monkeypatch):
    monkeypatch.delenv("SITE_URL", raising=False)


async def test_checks_the_site_the_install_is_configured_with(monkeypatch, no_env_site):
    monkeypatch.setattr(hp, "_read_app_setting", _settings({
        "site_url": "https://blog.example.com/", "storage_provider": "s3",
    }))
    fake, seen = _http((True, {"items": [{"title": "Hello"}], "total": 3}))
    monkeypatch.setattr(hp, "_http_json", fake)

    result = await hp.probe_public_site(MagicMock())

    assert seen == ["https://blog.example.com/api/posts?limit=1"]
    assert result["ok"] is True
    assert "3 posts" in result["detail"]


async def test_the_setting_wins_over_the_environment(monkeypatch):
    # The env var is what the compose file sets; the database is what the
    # operator configured.
    monkeypatch.setenv("SITE_URL", "https://www.gladlabs.io")
    monkeypatch.setattr(hp, "_read_app_setting", _settings({
        "site_url": "https://mine.example.org", "storage_provider": "s3",
    }))
    fake, seen = _http((True, {"items": [{"title": "x"}], "total": 1}))
    monkeypatch.setattr(hp, "_http_json", fake)

    await hp.probe_public_site(MagicMock())

    assert seen == ["https://mine.example.org/api/posts?limit=1"]


async def test_no_site_configured_checks_nothing(monkeypatch, no_env_site):
    monkeypatch.setattr(hp, "_read_app_setting", _settings({}))
    fake, seen = _http((False, {"error": "should not be called"}))
    monkeypatch.setattr(hp, "_http_json", fake)

    result = await hp.probe_public_site(MagicMock())

    assert seen == []
    assert result["ok"] is True
    assert "not set" in result["detail"]
    # Never a reason to restart the worker.
    assert result["self_heal"] is False


async def test_a_local_storage_install_checks_nothing(monkeypatch, no_env_site):
    """A fresh install: ``storage_provider=local`` and ``site_url`` set to the
    worker's own ``/site/`` preview. There is no remote site to poll."""
    monkeypatch.setattr(hp, "_read_app_setting", _settings({
        "site_url": "http://localhost:8002/site", "storage_provider": "local",
    }))
    fake, seen = _http((False, {"error": "should not be called"}))
    monkeypatch.setattr(hp, "_http_json", fake)

    result = await hp.probe_public_site(MagicMock())

    assert seen == []
    assert result["ok"] is True
    assert "local storage" in result["detail"]


async def test_the_environment_is_only_a_fallback_for_an_unreadable_database(monkeypatch):
    async def boom(_pool, key, default=""):
        raise RuntimeError("pool closed")

    monkeypatch.setenv("SITE_URL", "https://fallback.example.net")
    monkeypatch.setattr(hp, "_read_app_setting", boom)
    fake, seen = _http((True, {"items": [{"title": "x"}], "total": 2}))
    monkeypatch.setattr(hp, "_http_json", fake)

    result = await hp.probe_public_site(MagicMock())

    assert seen == ["https://fallback.example.net/api/posts?limit=1"]
    assert result["ok"] is True


async def test_a_configured_site_that_is_down_still_fails(monkeypatch, no_env_site):
    monkeypatch.setattr(hp, "_read_app_setting", _settings({
        "site_url": "https://blog.example.com", "storage_provider": "s3",
    }))
    fake, _ = _http((False, {"error": "connection refused"}))
    monkeypatch.setattr(hp, "_http_json", fake)

    result = await hp.probe_public_site(MagicMock())

    assert result["ok"] is False
    assert "connection refused" in result["detail"]


def test_the_public_compose_file_has_no_site_default():
    """The default that made every install poll the author's site."""
    for parent in Path(__file__).resolve().parents:
        compose = parent / "docker-compose.consumer.yml"
        if compose.is_file():
            break
    else:
        raise AssertionError("docker-compose.consumer.yml not found above this test")
    lines = [
        line.strip() for line in compose.read_text(encoding="utf-8").splitlines()
        if line.strip().startswith("SITE_URL:")
    ]
    assert lines, "the brain service no longer declares SITE_URL at all"
    assert all(line == "SITE_URL: ${SITE_URL:-}" for line in lines), lines
