"""Fixtures for the services tests."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _services_run_in_a_container(monkeypatch):
    """Services run in containers; the tests say so instead of asking the machine.

    ``hostside_url`` rewrites ``host.docker.internal`` when the process is not in
    a container, so without this an assertion on a model URL would pass on a
    containerised CI runner and fail on a laptop. A test about the host side
    sets ``IN_DOCKER`` to False itself.
    """
    from poindexter.brain import docker_utils

    monkeypatch.setattr(docker_utils, "IN_DOCKER", True)
