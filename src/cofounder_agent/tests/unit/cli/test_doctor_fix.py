"""``poindexter doctor --fix`` reaches the brain's real self-heal pieces.

From the package move (2026-09-10) to 2026-12-22 ``--fix`` imported a flat
``health_probes`` module and a ``_restart_container`` helper. Neither existed,
the import error was returned as a result row nobody saw, and no test drove
the function.
"""

from __future__ import annotations

from dataclasses import dataclass
from unittest.mock import patch

import pytest

from poindexter.brain import docker_utils
from poindexter.brain.health_probes import REMEDIATIONS
from poindexter.cli import doctor as cli_doctor
from poindexter.services.doctor import CheckResult, DoctorReport
from tests.unit._nonempty import nonempty


def _check(name, status, *, remediation=None):
    return CheckResult(
        name=name, status=status, detail="d", age_seconds=5.0, remediation=remediation,
    )


def _report(*checks):
    return DoctorReport(
        score=50, systemic=False, brain_stale=False, checks=list(checks), generated_at="now",
    )


@dataclass
class _Outcome:
    ok: bool
    detail: str


def _restarts(ok=True):
    calls = []

    async def fake(container, *, pool=None, force=False):
        calls.append((container, pool, force))
        return _Outcome(ok, f"{container} restarted" if ok else f"{container} not restarted")

    return fake, calls


@pytest.mark.asyncio
async def test_a_failing_fixable_check_restarts_what_the_brain_would():
    name = next(n for n, a in REMEDIATIONS.items() if a["type"] == "restart_container")
    fake, calls = _restarts()
    pool = object()
    with patch.object(docker_utils, "restart_container", fake):
        out = await cli_doctor._apply_fixes(_report(_check(name, "fail", remediation=name)), pool)
    container = REMEDIATIONS[name]["container"]
    assert out == [(name, True, f"{container} restarted")]
    # The brain's own primitive, with the pool (its timeout is a setting) and
    # without force: the just-started guard still applies.
    assert calls == [(container, pool, False)]


@pytest.mark.asyncio
async def test_a_restart_that_did_not_happen_is_reported_as_not_ok():
    name = next(n for n, a in REMEDIATIONS.items() if a["type"] == "restart_container")
    fake, _ = _restarts(ok=False)
    with patch.object(docker_utils, "restart_container", fake):
        out = await cli_doctor._apply_fixes(_report(_check(name, "fail", remediation=name)), None)
    assert out[0][1] is False


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["ok", "warn", "suppressed", "stale"])
async def test_only_failing_checks_are_touched(status):
    name = next(iter(REMEDIATIONS))
    fake, calls = _restarts()
    with patch.object(docker_utils, "restart_container", fake):
        out = await cli_doctor._apply_fixes(_report(_check(name, status, remediation=name)), None)
    assert out == [] and calls == []


@pytest.mark.asyncio
async def test_a_failing_check_with_no_self_heal_is_left_alone():
    fake, calls = _restarts()
    with patch.object(docker_utils, "restart_container", fake):
        out = await cli_doctor._apply_fixes(_report(_check("traffic_anomaly", "fail")), None)
    assert out == [] and calls == []


@pytest.mark.asyncio
async def test_an_ollama_failure_goes_to_the_host_recovery_agent():
    from poindexter.brain import health_probes as hp

    name = next(n for n, a in REMEDIATIONS.items() if a["type"] == "recover_via_agent")
    asked = []

    async def agent(pool, service, **_):
        asked.append((pool, service))
        return True, "HTTP 200 — restarted ollama-primary.service"

    pool = object()
    with patch.object(hp, "_call_agent_recovery", agent):
        out = await cli_doctor._apply_fixes(_report(_check(name, "fail", remediation=name)), pool)
    assert asked == [(pool, REMEDIATIONS[name]["service"])]
    assert out == [(name, True, "HTTP 200 — restarted ollama-primary.service")]


@pytest.mark.asyncio
async def test_every_self_heal_the_brain_declares_is_a_type_fix_can_run():
    # Derived from the brain's map: a new action type there must be handled
    # here, or `--fix` reports "unsupported action type" for it.
    from poindexter.brain import health_probes as hp

    async def agent(pool, service, **_):
        return True, "ok"

    fake, _ = _restarts()
    with patch.object(docker_utils, "restart_container", fake), \
         patch.object(hp, "_call_agent_recovery", agent):
        for name in nonempty(REMEDIATIONS, "health_probes.REMEDIATIONS"):
            out = await cli_doctor._apply_fixes(
                _report(_check(name, "fail", remediation=name)), None,
            )
            assert out and "unsupported action type" not in out[0][2], (name, out)


def test_a_stale_check_makes_the_exit_code_degraded():
    assert cli_doctor._exit_code(_report(_check("db_ping", "ok"))) == 0
    assert cli_doctor._exit_code(
        _report(_check("db_ping", "ok"), _check("scheduled_tasks", "stale"))
    ) == 1


def test_the_recovery_agent_address_is_usable_from_the_host(monkeypatch):
    # Stored as host.docker.internal because the brain container reads it;
    # that name does not resolve on the host, where --fix runs.
    monkeypatch.setattr(docker_utils, "IN_DOCKER", False)
    assert docker_utils.hostside_url("http://host.docker.internal:9841/recover") == (
        "http://127.0.0.1:9841/recover"
    )
    assert docker_utils.hostside_url("http://ollama.example:11434") == "http://ollama.example:11434"
    monkeypatch.setattr(docker_utils, "IN_DOCKER", True)
    assert docker_utils.hostside_url("http://host.docker.internal:9841/recover") == (
        "http://host.docker.internal:9841/recover"
    )


def test_no_database_is_critical_not_degraded():
    """An unreachable database exited 1, which scripts read as "degraded"."""
    from unittest.mock import AsyncMock, patch

    from click.testing import CliRunner

    from poindexter.cli import doctor

    with patch.object(doctor, "open_cli_pool", AsyncMock(side_effect=ConnectionRefusedError("no"))):
        result = CliRunner().invoke(doctor.doctor_command, [])
    assert result.exit_code == 2
    assert "can't read the health results" in result.output
