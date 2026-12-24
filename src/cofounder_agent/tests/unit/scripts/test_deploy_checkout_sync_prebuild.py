"""The deploy clone only moves onto a tree the worker image can already run.

``prefect-worker`` bind-mounts the clone's ``src/cofounder_agent`` at ``/app``
and starts every flow run as a fresh process, so a run loads whatever the clone
holds at that moment on whatever packages its image has. The driver used to
reset the clone and only then build the image. A commit that adds a package
could therefore break any content run started in between: for as long as the build
took, and until some later pass when the build was cut off or failed.

Now the pass builds the incoming commit's worker image from an export of that
commit, and moves the clone once the image exists. Run against the real script
with the retry tests' rig; the fake ``docker build`` records the clone's HEAD
and the lockfile it was handed.
"""

from __future__ import annotations

import re
import shutil

import pytest

from tests.unit.scripts import test_deploy_checkout_sync_busy_guard as busy
from tests.unit.scripts import test_deploy_checkout_sync_recreate_scope as scope
from tests.unit.scripts import test_deploy_checkout_sync_retry as retry
from tests.unit.scripts import test_deploy_rebuild_map_coverage as coverage
from tests.unit.scripts import test_deploy_sync_launcher as launcher

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None or shutil.which("git") is None, reason="needs bash + git",
)

_CTX = "src/cofounder_agent"
_LOCK = {f"{_CTX}/poetry.lock": "lock-v2\n"}

# PREBUILD_EXIT fails the pre-build, PREBUILD_SLEEP makes it outlast its limit.
_FAKE_BUILD = r"""
if [ "${1:-}" = build ]; then
  ctx="${@: -1}"
  echo "docker $*" >> "$EVENTS_FILE"
  echo "prebuild clone=$(git -C "$POINDEXTER_DEPLOY_ROOT" rev-parse HEAD) lock=$(cat "$ctx/poetry.lock") lockmode=$(stat -c %a "$ctx/poetry.lock") ctx=$ctx" >> "$EVENTS_FILE"
  sleep "${PREBUILD_SLEEP:-0}"; exit "${PREBUILD_EXIT:-0}"
fi
"""


def _with_build(rig: dict) -> dict:
    f = rig["bin"] / "docker"
    first, rest = f.read_text(encoding="utf-8").split("\n", 1)
    f.write_text(f"{first}\n{_FAKE_BUILD}{rest}", encoding="utf-8")
    return rig


@pytest.fixture
def rig(tmp_path):
    return _with_build(retry._build_rig(tmp_path))


def _prebuilds(rig: dict) -> list[dict[str, str]]:
    return [dict(p.split("=", 1) for p in e.split()[1:]) for e in retry._events(rig) if e.startswith("prebuild ")]


def _head(rig: dict) -> str:
    return retry._git(rig["clone"], "rev-parse", "HEAD")


class TestTheImageComesFirst:
    def test_it_is_built_from_the_incoming_commit_while_the_clone_is_still_on_the_old_one(self, rig):
        new = retry._advance_origin(rig, _LOCK)
        proc = retry._run_sync(rig)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        [built] = _prebuilds(rig)
        assert built["clone"] == rig["base_sha"]
        assert built["lock"] == "lock-v2"
        assert _head(rig) == new and retry._status(rig)["result"] == "deployed"

    def test_the_export_is_removed_and_no_deployed_tag_is_touched(self, rig):
        retry._advance_origin(rig, _LOCK)
        retry._run_sync(rig)
        [built] = _prebuilds(rig)
        assert not coverage.Path(built["ctx"]).exists()
        [cmd] = [e for e in retry._events(rig) if e.startswith("docker build ")]
        tag = cmd.split(" -t ")[1].split()[0]
        assert "glad-labs" not in tag, "the running image keeps its tag, or a rollback has nothing to go back to"
        assert f"docker rmi {tag}" in retry._events(rig)

    @pytest.mark.parametrize("paths", [None, {"scripts/Dockerfile.rife": "FROM x\n"}])
    def test_a_commit_that_leaves_the_worker_image_alone_is_not_held_for_it(self, rig, paths):
        new = retry._advance_origin(rig, paths)
        retry._run_sync(rig, PREBUILD_EXIT="1")
        assert _prebuilds(rig) == [] and _head(rig) == new


class TestTheCloneWaitsForTheImage:
    @pytest.mark.parametrize(("env", "reason"), [
        ({"PREBUILD_SLEEP": "30", "SYNC_BUILD_TIMEOUT_SEC": "1"}, "image build out of time, 1 pass(es) in a row"),
        ({"PREBUILD_EXIT": "1"}, "image-rebuild"),
    ])
    def test_a_build_that_does_not_finish_changes_nothing_that_runs(self, rig, env, reason):
        new = retry._advance_origin(rig, _LOCK)
        proc = retry._run_sync(rig, **env)
        assert _head(rig) == rig["base_sha"], "a flow run started now must still find code its image can run"
        assert retry._restarts(rig) == []
        assert not any(e.startswith("start-stack up") for e in retry._events(rig))
        status = retry._status(rig)
        assert status["result"] == "error" and reason in status["detail"], "three in a row reach the operator"
        assert "'deploy_sync_run'" in rig["events"].read_text(encoding="utf-8")
        # Exit 0: the launcher reads a non-zero exit short of origin as a broken
        # driver and runs the last-known-good one, which may move the clone.
        assert proc.returncode == 0

        assert retry._run_sync(rig).returncode == 0
        assert _head(rig) == new and retry._status(rig)["result"] == "deployed"
        assert retry._record(rig, "deploy-build-timeouts") is None

    def test_passes_that_run_out_of_time_are_counted(self, rig):
        retry._advance_origin(rig, _LOCK)
        for n in (1, 2, 3):
            retry._run_sync(rig, PREBUILD_SLEEP="30", SYNC_BUILD_TIMEOUT_SEC="1")
            assert f"{n} pass(es) in a row" in retry._status(rig)["detail"]

    def test_the_launcher_does_not_answer_it_with_an_older_driver(self, tmp_path):
        rig = _with_build(launcher._rig(tmp_path))
        launcher._set_lkg(rig, launcher._older_driver())
        before = launcher._clone_head(rig)
        launcher._advance_origin(rig, _LOCK)
        proc = launcher._launch(rig, PREBUILD_EXIT="1")
        assert len(launcher._driver_runs(proc)) == 1, "no fallback run"
        assert launcher._clone_head(rig) == before
        assert launcher._status(rig)["result"] == "error"

    def test_an_operator_can_move_the_clone_anyway(self, rig):
        new = retry._advance_origin(rig, _LOCK)
        script = retry._repo_root() / "scripts" / "linux" / "deploy-checkout-sync.sh"
        wrapper = rig["bin"] / "run-sync"
        wrapper.write_text(f'#!/bin/bash\nexec /bin/bash "{script}" --no-flow-check --no-prebuild\n', encoding="utf-8")
        wrapper.chmod(0o755)
        retry.subprocess.run([str(wrapper)], timeout=120, check=True, capture_output=True, env={
            "PATH": f"{rig['bin']}:/usr/bin:/bin", "HOME": str(rig["home"]), "STARTED_DIR": str(rig["started"]),
            "POINDEXTER_DEPLOY_ROOT": str(rig["clone"]), "EVENTS_FILE": str(rig["events"])})
        assert _prebuilds(rig) == [] and _head(rig) == new


class TestTheRestOfThePassHasTimeAndAGap:
    def test_a_build_that_used_most_of_the_time_leaves_the_deploy_to_the_next_pass(self, rig):
        """Moving the clone with the time gone is how code would get ahead again."""
        new = retry._advance_origin(rig, _LOCK)
        retry._run_sync(rig, PREBUILD_SLEEP="4", SYNC_BUILD_TIMEOUT_SEC="6")
        assert _head(rig) == rig["base_sha"]
        assert retry._status(rig)["result"] == "deferred-image-ready"
        retry._run_sync(rig, SYNC_BUILD_TIMEOUT_SEC="6")
        assert _head(rig) == new

    def test_a_run_that_started_during_the_build_is_waited_for(self, tmp_path):
        rig = _with_build(busy._rig(tmp_path))
        docker = rig["bin"] / "docker"
        flag = tmp_path / "busy-now"
        docker.write_text(docker.read_text(encoding="utf-8")
                          .replace("\n  sleep", f'\n  touch "{flag}"\n  sleep')
                          .replace("${FAKE_BUSY_COUNT:-0}", f'$([ -e "{flag}" ] && echo 1 || echo 0)'), encoding="utf-8")
        retry._advance_origin(rig, _LOCK)
        busy._run(rig)
        assert len(_prebuilds(rig)) == 1 and _head(rig) == rig["base_sha"]
        assert retry._status(rig)["result"] == "deferred-active-flow"


class TestTheContainersFollowAtOnce:
    def test_they_move_to_the_new_image_before_the_other_images_are_built(self, tmp_path):
        """The clone has moved, so the old image is now behind it. A slow brain
        build used to stretch that by its whole length."""
        rig = scope._build_rig(tmp_path)
        scope._containers(rig, dict.fromkeys(("worker", "prefect-worker", "pipeline-bot", "brain-daemon"), "running"))
        scope._advance_origin(rig, scope._WORKER_LOCK, scope._BRAIN_SRC)
        proc = scope._run_sync(rig)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        steps = [e for e in scope._events(rig) if e.startswith(("start-stack build ", "start-stack up "))]
        mounted = {"worker", "prefect-worker", "pipeline-bot"}
        assert steps[0].startswith("start-stack build ") and scope._names(steps[0]) == mounted
        assert steps[1].startswith("start-stack up ") and scope._names(steps[1]) == mounted
        assert "--no-deps" in steps[1] and "--force-recreate" not in steps[1]
        assert "brain-daemon" in scope._names(steps[2])

    def test_a_parked_one_is_not_started(self, tmp_path):
        rig = scope._build_rig(tmp_path)
        scope._containers(rig, {"worker": "running", "pipeline-bot": "exited"})
        scope._advance_origin(rig, scope._WORKER_LOCK)
        scope._run_sync(rig)
        assert (rig["state"] / "pipeline-bot").read_text(encoding="utf-8") == "exited"


class TestThePreBuildIsReused:
    """The build after the reset is only quick if docker sees the same inputs.
    Its cache key includes the file MODE: an export at 664 against the clone's
    644 re-ran the whole install (measured 2026-12-24)."""

    def test_an_unchanged_input_keeps_the_mode_it_has_in_the_clone(self, rig):
        retry._advance_origin(rig, _LOCK)
        retry._run_sync(rig)
        retry._advance_origin(rig, {f"{_CTX}/pyproject.toml": "[project]\n"})
        (rig["clone"] / _CTX / "poetry.lock").chmod(0o640)
        retry._clear_events(rig)
        retry._run_sync(rig)
        assert [b["lockmode"] for b in _prebuilds(rig)] == ["640"]

    def test_every_input_of_the_slow_layers_is_covered(self):
        src = coverage.SYNC.read_text(encoding="utf-8")
        listed = set(re.search(r"^WORKER_LAYER_FILES=\(([^)]*)\)", src, re.M)[1].split())
        dockerfile = (coverage.REPO / _CTX / "Dockerfile.worker").read_text(encoding="utf-8")
        copied = {p for line in re.findall(r"^COPY (.+)$", dockerfile, re.M) for p in line.split()[:-1]} - {"."}
        bound = set(re.findall(r"type=bind,source=([^,\s]+)", dockerfile))
        assert copied and bound
        assert listed == copied | bound

    def test_it_watches_the_same_files_as_the_rebuild_map(self):
        """And covers every service that runs the clone's code over that image."""
        src = coverage.SYNC.read_text(encoding="utf-8")
        inputs = re.search(r"^WORKER_IMAGE_INPUTS='([^']+)'", src, re.M)[1]
        named = set(re.search(r'^WORKER_IMAGE_SERVICES="([^"]+)"', src, re.M)[1].split())
        in_map = set(coverage._rebuild_map()[inputs].split())
        assert named | {"demo-recorder"} == in_map, "demo-recorder is a one-shot, never a running service"
        for svc in named:
            assert coverage._built_services()[svc] == (_CTX, "Dockerfile.worker")
            assert not re.search(r"^\s+args:", coverage._service_stanzas()[svc], re.M), "the pre-build passes none"
