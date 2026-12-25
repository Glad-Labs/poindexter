"""A compose-network address, as a process on the host has to dial it."""

import pytest

from poindexter.brain.docker_utils import hostside_service_url

INTERNAL = "http://glitchtip-web:8000"
HOST = "http://127.0.0.1:8080"


@pytest.fixture
def on_host(monkeypatch):
    monkeypatch.setattr("poindexter.brain.docker_utils.IN_DOCKER", False)


def test_the_host_and_port_change_and_the_key_stays(on_host):
    assert (
        hostside_service_url("http://abc123@glitchtip-web:8000/1", INTERNAL, HOST)
        == "http://abc123@127.0.0.1:8080/1"
    )


@pytest.mark.parametrize(
    "url", ["", "https://key@o1.ingest.sentry.io/2", "http://key@glitchtip-web:9000/1"]
)
def test_any_other_address_is_left_alone(on_host, url):
    assert hostside_service_url(url, INTERNAL, HOST) == url


@pytest.mark.parametrize(("internal", "host"), [("", HOST), (INTERNAL, ""), (INTERNAL, "nonsense")])
def test_an_unusable_mapping_changes_nothing(on_host, internal, host):
    url = "http://abc123@glitchtip-web:8000/1"
    assert hostside_service_url(url, internal, host) == url


def test_inside_a_container_nothing_changes(monkeypatch):
    monkeypatch.setattr("poindexter.brain.docker_utils.IN_DOCKER", True)
    url = "http://abc123@glitchtip-web:8000/1"
    assert hostside_service_url(url, INTERNAL, HOST) == url
