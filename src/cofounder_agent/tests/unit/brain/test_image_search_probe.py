"""The brain's Pexels check makes a real search with the stored key.

It used to look only for a ``PEXELS_API_KEY`` environment variable the brain
container never receives, return ok on every branch, and report "Pexels key
not set" while the key was set as an encrypted ``app_settings`` secret.
"""

from __future__ import annotations

import inspect
import json
import urllib.error
from io import BytesIO
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from poindexter.brain import health_probes as hp

_BASE = "https://api.pexels.example/v1"


def _pool(*, stored: bool = False):
    pool = MagicMock()
    pool.fetchval = AsyncMock(return_value=stored)
    return pool


def _settings(values: dict[str, str]):
    async def read(_pool, key, default=""):
        return values.get(key, default)

    return read


def _urlopen(*, photos=1, error=None):
    seen = []

    def fake(req, timeout=None):
        seen.append(req)
        if error is not None:
            raise error
        return BytesIO(json.dumps({"photos": [{"id": i} for i in range(photos)]}).encode())

    return fake, seen


async def _run(values, *, stored=False, env_key="", **net):
    fake, seen = _urlopen(**net)
    with patch.dict(hp.os.environ, {"PEXELS_API_KEY": env_key}), \
         patch.object(hp, "_read_app_setting", _settings(values)), \
         patch.object(hp.urllib.request, "urlopen", fake):
        out = await hp.probe_image_search(_pool(stored=stored))
    return out, seen


@pytest.mark.asyncio
async def test_a_working_key_passes_on_a_real_search():
    out, seen = await _run({hp.PEXELS_KEY_SETTING: "k-123", hp.PEXELS_BASE_SETTING: _BASE})
    assert out["ok"] is True and out["configured"] is True
    assert len(seen) == 1
    assert seen[0].full_url == f"{_BASE}/search?query=computer&per_page=1"
    assert seen[0].get_header("Authorization") == "k-123"


@pytest.mark.asyncio
@pytest.mark.parametrize("code", [401, 403])
async def test_a_rejected_key_fails_and_names_the_setting(code):
    err = urllib.error.HTTPError(_BASE, code, "Unauthorized", {}, None)
    out, _ = await _run({hp.PEXELS_KEY_SETTING: "revoked"}, error=err)
    assert out["ok"] is False
    assert f"HTTP {code}" in out["detail"]
    assert hp.PEXELS_KEY_SETTING in out["detail"]


@pytest.mark.asyncio
async def test_a_rate_limit_fails_without_blaming_the_key():
    err = urllib.error.HTTPError(_BASE, 429, "Too Many Requests", {}, None)
    out, _ = await _run({hp.PEXELS_KEY_SETTING: "k"}, error=err)
    assert out["ok"] is False
    assert "HTTP 429" in out["detail"]
    assert "rejected the key" not in out["detail"]


@pytest.mark.asyncio
async def test_a_network_failure_fails():
    out, _ = await _run({hp.PEXELS_KEY_SETTING: "k"}, error=urllib.error.URLError("no route"))
    assert out["ok"] is False
    assert "Pexels search failed" in out["detail"]


@pytest.mark.asyncio
async def test_a_200_with_no_photos_fails():
    out, _ = await _run({hp.PEXELS_KEY_SETTING: "k"}, photos=0)
    assert out["ok"] is False
    assert "no photos" in out["detail"]


@pytest.mark.asyncio
async def test_no_key_is_an_honest_pass_and_makes_no_request():
    out, seen = await _run({}, stored=False)
    assert out["ok"] is True and out["configured"] is False
    assert "not tried" in out["detail"]
    assert seen == []


@pytest.mark.asyncio
async def test_a_stored_key_that_cannot_be_decrypted_fails():
    # read_app_setting returns "" for an empty row and for a failed decrypt.
    out, seen = await _run({}, stored=True)
    assert out["ok"] is False
    assert "could not decrypt" in out["detail"]
    assert seen == []


@pytest.mark.asyncio
async def test_the_default_base_is_used_when_the_setting_is_blank():
    out, seen = await _run({hp.PEXELS_KEY_SETTING: "k", hp.PEXELS_BASE_SETTING: "  "})
    assert out["ok"] is True
    assert seen[0].full_url.startswith(hp.PEXELS_DEFAULT_BASE + "/search")


@pytest.mark.asyncio
async def test_a_non_http_base_is_refused_without_a_request():
    out, seen = await _run({hp.PEXELS_KEY_SETTING: "k", hp.PEXELS_BASE_SETTING: "file:///etc"})
    assert out["ok"] is False
    assert seen == []


@pytest.mark.asyncio
async def test_an_env_key_is_tested_with_a_real_search_not_trusted():
    # The worker falls back to PEXELS_API_KEY when the setting is empty, so
    # the probe does too. Its presence alone used to count as healthy.
    err = urllib.error.HTTPError(_BASE, 401, "Unauthorized", {}, None)
    out, seen = await _run({}, env_key="from-env", error=err)
    assert out["ok"] is False
    assert seen[0].get_header("Authorization") == "from-env"


@pytest.mark.asyncio
async def test_the_stored_key_wins_over_the_env_key():
    out, seen = await _run({hp.PEXELS_KEY_SETTING: "from-db"}, env_key="from-env")
    assert out["ok"] is True
    assert seen[0].get_header("Authorization") == "from-db"


def test_probe_and_provider_agree_on_the_key_setting_and_default_base():
    # Derived from the provider and the image service, so the probe cannot
    # drift onto a key or host the pipeline does not use.
    from poindexter.services import image_service
    from poindexter.services.image_providers import pexels

    assert hp.PEXELS_DEFAULT_BASE == pexels._PEXELS_API_BASE
    assert f'"{hp.PEXELS_KEY_SETTING}"' in inspect.getsource(pexels)
    assert f'"{hp.PEXELS_BASE_SETTING}"' in inspect.getsource(image_service)
