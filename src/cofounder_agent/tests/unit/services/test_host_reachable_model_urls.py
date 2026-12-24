"""Code run on the host reaches the model server by its loopback address.

``app_settings`` stores Ollama's address as ``host.docker.internal`` because
containers are its everyday readers. A Linux host cannot resolve that name, so
``poindexter memory search`` died with "Name or service not known", and so did
every other host command that calls a model.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from poindexter.brain import docker_utils
from poindexter.memory.client import MemoryClient
from poindexter.services import rag_engine
from poindexter.services.llm_providers.litellm_provider import LiteLLMProvider
from poindexter.services.llm_providers.openai_compat import OpenAICompatProvider
from poindexter.services.ollama_client import OllamaClient

STORED = "http://host.docker.internal:11434"


@pytest.fixture(params=[(False, "http://127.0.0.1"), (True, "http://host.docker.internal")],
                ids=["host", "container"])
def host(request, monkeypatch):
    in_docker, base = request.param
    monkeypatch.setattr(docker_utils, "IN_DOCKER", in_docker)
    return base


def test_litellm_default_and_pinned_endpoints(host):
    provider = LiteLLMProvider()
    provider._configure_from({
        "api_base": STORED,
        "model_api_base_overrides": json.dumps(
            {"ollama/judge": "http://host.docker.internal:11435"}),
    })
    assert provider._api_base_for("ollama/writer") == f"{host}:11434"
    assert provider._api_base_for("ollama/judge") == f"{host}:11435"


def test_an_unset_endpoint_stays_unset(host):
    assert LiteLLMProvider()._api_base_for("anthropic/claude") is None


def test_ollama_client(host):
    assert OllamaClient(base_url=STORED + "/").base_url == f"{host}:11434"


def test_openai_compat(host):
    assert OpenAICompatProvider()._resolve_config({})["base_url"] == f"{host}:11434/v1"


async def test_memory_client_address_from_settings(host):
    class _Pool:
        def acquire(self):
            return self

        async def __aenter__(self):
            return SimpleNamespace(fetchrow=self._row)

        async def __aexit__(self, *_):
            return None

        async def _row(self, *_a):
            return {"value": STORED}

    client = MemoryClient(dsn="postgresql://unused")
    client._pool = _Pool()
    assert await client._resolve_ollama_url_from_settings() == f"{host}:11434"


def test_query_embedder(host, monkeypatch):
    pytest.importorskip("llama_index.embeddings.ollama")
    monkeypatch.setattr(rag_engine, "_EMBED_MODEL_CACHE", {})
    assert rag_engine._get_embed_model("m", STORED).base_url == f"{host}:11434"


def test_a_remote_server_is_left_alone(host):
    assert OllamaClient(base_url="http://gpu-box:11434").base_url == "http://gpu-box:11434"
