"""``deploy-checkout-sync.sh`` step 7d restarts a container whose mounted file changed.

A single-file bind mount holds the file the container started with. Git writes a
change as a new file and compose sees the same path, so a merged edit to Tempo's,
Loki's or Promtail's config never reached the running service.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from tests.unit.scripts.test_deploy_checkout_sync_retry import (
    _advance_origin,
    _build_rig,
    _events,
    _record,
    _run_sync,
    _status,
)

_TEMPO = "infrastructure/tempo/tempo-config.yml"

_FAKE_DOCKER = """#!/usr/bin/env bash
echo "docker $*" >> "$EVENTS_FILE"
case "${1:-} ${2:-}" in
  "inspect -f") echo true; exit 0 ;;
  "restart poindexter-tempo") exit "${FAKE_TEMPO_RC:-0}" ;;
  "container inspect")
    c="${@: -1}"
    if [[ "$*" == *State.Running* ]]; then
      if [ "$c" = "${FAKE_STOPPED:-}" ]; then echo false; else echo true; fi
    elif [[ "$*" == *"-f"* ]]; then
      if [ "$c" = "poindexter-tempo" ] && [ -n "${FAKE_TEMPO_FRESH:-}" ]; then echo 2099-01-01T00:00:00Z
      else echo 2020-01-01T00:00:00.000000000Z; fi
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


def _restarted(rig: dict) -> list[str]:
    app = {"poindexter-worker", "poindexter-pipeline-bot"}
    return [
        e.split()[-1] for e in _events(rig)
        if e.startswith("docker restart ") and e.split()[-1] not in app
    ]


def _repo_file(name: str) -> str:
    for parent in Path(__file__).resolve().parents:
        if (parent / name).is_file():
            return (parent / name).read_text(encoding="utf-8")
    pytest.skip(f"{name} is not in this checkout")


def test_the_map_names_every_single_file_mount():
    """A new service that mounts one file of the clone has to be listed too."""
    mounted = set()
    for service in yaml.safe_load(_repo_file("docker-compose.local.yml"))["services"].values():
        for volume in service.get("volumes") or []:
            match = re.match(r"\$\{POINDEXTER_DEPLOY_ROOT:-\.\}/([^:]+):", str(volume))
            if match and (Path(match[1]).suffix or match[1].endswith("pgpass")):
                mounted.add((service["container_name"], match[1]))
    # .git is a directory with a suffix-like name.
    mounted = {(c, f) for c, f in mounted if not f.endswith(".git")}

    script = _repo_file("scripts/linux/deploy-checkout-sync.sh")
    block = re.search(r"^FILE_MOUNT_MAP=\(\n(.*?)^\)", script, re.S | re.M)
    assert block
    listed = set(re.findall(r'"([^"=]+)=([^"]+)"', block[1]))
    assert mounted, "found no single-file mounts, so this checks nothing"
    assert listed == mounted


def test_a_changed_file_restarts_only_its_own_container(tmp_path):
    rig = _rig(tmp_path)
    new = _advance_origin(rig, {_TEMPO: "server: {}\n"})
    proc = _run_sync(rig)
    assert proc.returncode == 0, proc.stderr
    assert _restarted(rig) == ["poindexter-tempo"]
    assert _record(rig, "deploy-last-restarted-sha") == new


def test_two_files_of_one_container_restart_it_once(tmp_path):
    rig = _rig(tmp_path)
    _advance_origin(rig, {
        "infrastructure/pgadmin/servers.json": "{}\n", "infrastructure/pgadmin/pgpass": "x\n",
    })
    _run_sync(rig)
    assert _restarted(rig) == ["poindexter-pgadmin"]


@pytest.mark.parametrize("env", [
    {"FAKE_STOPPED": "poindexter-tempo"},  # never start what someone stopped
    {"FAKE_TEMPO_FRESH": "1"},  # compose-apply just recreated it
])
def test_left_alone(tmp_path, env):
    rig = _rig(tmp_path)
    _advance_origin(rig, {_TEMPO: "server: {}\n"})
    proc = _run_sync(rig, **env)
    assert proc.returncode == 0, proc.stderr
    assert _restarted(rig) == []


def test_other_changes_restart_none_of_them(tmp_path):
    rig = _rig(tmp_path)
    _advance_origin(rig)
    _run_sync(rig)
    assert _restarted(rig) == []


def test_a_failed_restart_is_a_note_not_a_failed_pass(tmp_path):
    rig = _rig(tmp_path)
    new = _advance_origin(rig, {_TEMPO: "server: {}\n"})
    proc = _run_sync(rig, FAKE_TEMPO_RC="1")
    assert proc.returncode == 0, proc.stderr
    assert _record(rig, "deploy-last-restarted-sha") == new
    assert "restart of poindexter-tempo failed" in _status(rig)["detail"]
