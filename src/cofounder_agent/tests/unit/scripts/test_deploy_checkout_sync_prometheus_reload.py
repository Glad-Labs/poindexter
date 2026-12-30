"""``deploy-checkout-sync.sh`` step 7c reloads Prometheus when its files change.

Prometheus reads its config and rule files only at start or on ``POST /-/reload``.
The deploy moved the files and never asked, so the pass that retired the GlitchTip
worker on 2026-12-30 left the old alert loaded, counting down on a container that
no longer existed.

Same contract and rig as step 7b (``test_deploy_checkout_sync_grafana_reload.py``):
a change reloads once, anything else leaves Prometheus alone, and a failed reload
or a missing container never fails the pass.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.unit.scripts.test_deploy_checkout_sync_retry import (
    _advance_origin,
    _build_rig,
    _events,
    _record,
    _run_sync,
    _status,
)

_FAKE_DOCKER = """#!/usr/bin/env bash
echo "docker $*" >> "$EVENTS_FILE"
case "${1:-} ${2:-}" in
  "inspect -f") echo true; exit 0 ;;
  "exec poindexter-prometheus") exit "${FAKE_RELOAD_RC:-0}" ;;
  "container inspect")
    if [ -n "${FAKE_NO_PROMETHEUS:-}" ] && [ "${@: -1}" = "poindexter-prometheus" ]; then exit 1; fi
    if [[ "$*" == *"-f"* ]]; then
      c="${@: -1}"
      if [ -n "${STARTED_DIR:-}" ] && [ -f "$STARTED_DIR/$c" ]; then cat "$STARTED_DIR/$c"
      else echo "${FAKE_STARTED_AT:-2020-01-01T00:00:00.000000000Z}"; fi
    fi
    exit 0 ;;
esac
exit 0
"""


def _rig(tmp_path: Path) -> dict:
    rig = _build_rig(tmp_path)
    docker = rig["bin"] / "docker"
    docker.write_text(_FAKE_DOCKER, encoding="utf-8")
    docker.chmod(0o755)
    return rig


def _reloads(rig: dict) -> list[str]:
    return [e for e in _events(rig) if e.startswith("docker exec poindexter-prometheus ")]


@pytest.mark.parametrize(
    "path",
    [
        "infrastructure/prometheus/alerts/observability-sidecars.yml",
        "infrastructure/prometheus/config/prometheus.yml",
    ],
)
def test_a_changed_file_reloads_once(tmp_path, path):
    rig = _rig(tmp_path)
    new = _advance_origin(rig, {path: "groups: []\n"})
    proc = _run_sync(rig)
    assert proc.returncode == 0, proc.stderr
    reloads = _reloads(rig)
    assert len(reloads) == 1
    assert reloads[0].endswith("/-/reload")
    assert _record(rig, "deploy-last-restarted-sha") == new
    assert "prometheus" not in _status(rig)["detail"]


def test_other_changes_leave_prometheus_alone(tmp_path):
    rig = _rig(tmp_path)
    _advance_origin(rig)  # a services/ change only
    proc = _run_sync(rig)
    assert proc.returncode == 0, proc.stderr
    assert _reloads(rig) == []


def test_a_failed_reload_is_a_note_not_a_failed_pass(tmp_path):
    rig = _rig(tmp_path)
    new = _advance_origin(rig, {"infrastructure/prometheus/alerts/x.yml": "groups: []\n"})
    proc = _run_sync(rig, FAKE_RELOAD_RC="1")
    assert proc.returncode == 0, proc.stderr
    assert _record(rig, "deploy-last-restarted-sha") == new
    assert _status(rig)["result"] == "deployed"
    assert "prometheus reload failed" in _status(rig)["detail"]


def test_no_prometheus_container_is_still_a_clean_pass(tmp_path):
    rig = _rig(tmp_path)
    new = _advance_origin(rig, {"infrastructure/prometheus/alerts/x.yml": "groups: []\n"})
    proc = _run_sync(rig, FAKE_NO_PROMETHEUS="1")
    assert proc.returncode == 0, proc.stderr
    assert _reloads(rig) == []
    assert _record(rig, "deploy-last-restarted-sha") == new
