"""An image build that outlives the deploy pass costs one step, and is reported.

2026-12-23 23:10-00:25: five passes in a row were killed by the launcher's 900 s
limit during the image build. A killed pass deploys nothing, not even the images
that are done, and writes neither status nor heartbeat, so the brain paged
"Deploy path frozen" about a timer that was firing all along.

The rigs are the retry and recreate-scope tests' own (the real script, a
throwaway origin + clone, recorder fakes on PATH), with a ``build`` that hangs
while it is asked for a service in ``SLOW_BUILD``.
"""

from __future__ import annotations

import shutil

import pytest

from tests.unit.scripts import test_deploy_checkout_sync_recreate_scope as scope
from tests.unit.scripts import test_deploy_checkout_sync_retry as retry

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None or shutil.which("git") is None, reason="needs bash + git",
)

_SLOW_BUILD = r"""
if [ "${1:-}" = build ]; then
  for s in ${SLOW_BUILD:-}; do [[ " $* " == *" $s "* ]] && sleep 60; done
fi
[ "${1:-}" = up ] && [ -n "${SLOW_UP:-}" ] && sleep 60
"""
_LOCK = {"src/cofounder_agent/poetry.lock": "lock-v2\n"}
# A lock change also builds the worker image ahead of the reset (step 3b), and a
# build that used over half its limit ends the pass there. bash counts whole
# seconds, so with a limit of 1 an instant stub build that crosses a second is
# "over half" and the slow step under test is never reached.
_LIMIT = "3"


@pytest.fixture(autouse=True)
def slow_build(monkeypatch):
    for mod in (scope, retry):
        head, rest = mod._FAKE_START_STACK.split('/dev/null}"\n', 1)
        monkeypatch.setattr(mod, "_FAKE_START_STACK", f'{head}/dev/null}}"\n{_SLOW_BUILD}{rest}')


def _builds(rig) -> list[set[str]]:
    return [scope._names(e) for e in scope._events(rig) if e.startswith("start-stack build ")]


class TestTheRestOfThePassStillRuns:
    def test_a_build_cut_off_is_a_failed_step_with_a_status(self, tmp_path):
        rig = retry._build_rig(tmp_path)
        retry._advance_origin(rig, _LOCK)
        proc = retry._run_sync(rig, SLOW_BUILD="worker", SYNC_BUILD_TIMEOUT_SEC=_LIMIT)
        assert proc.returncode == 1
        status = retry._status(rig)
        assert status["result"] == "error"
        assert "image build out of time, 1 pass(es) in a row" in status["detail"]
        assert any(e.startswith("start-stack up -d --no-build") for e in retry._events(rig)), "images that are done go live"
        heartbeat = rig["events"].read_text(encoding="utf-8").partition("'deploy_sync_run'")[2]
        assert "out of time" in heartbeat, "the brain reads the heartbeat, not the status file"
        assert retry._record(rig, "deploy-last-restarted-sha") == rig["base_sha"], "marker withheld"

    def test_the_worker_is_not_restarted_onto_code_its_image_cannot_run(self, tmp_path):
        rig = retry._build_rig(tmp_path)
        new = retry._advance_origin(rig, _LOCK)
        retry._run_sync(rig, SLOW_BUILD="worker", SYNC_BUILD_TIMEOUT_SEC=_LIMIT)
        assert retry._restarts(rig) == []
        assert "poindexter-worker" in retry._status(rig)["detail"]
        assert retry._record(rig, "deploy-last-bounced-sha") is None, "the restart is still owed"
        proc = retry._run_sync(rig)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert retry._record(rig, "deploy-last-bounced-sha") == new

    def test_a_container_whose_image_was_not_being_built_is_restarted(self, tmp_path):
        rig = retry._build_rig(tmp_path)
        retry._advance_origin(rig)  # a .py under poindexter/: only auto-embed is rebuilt
        retry._run_sync(rig, SLOW_BUILD="auto-embed", SYNC_BUILD_TIMEOUT_SEC="1")
        assert len(retry._restarts(rig)) == 2


class TestParkedServicesDoNotHoldUpLiveOnes:
    def test_live_services_are_built_first_and_on_their_own(self, tmp_path):
        rig = scope._build_rig(tmp_path)
        scope._parked_voice_and_live_brain(rig)
        assert scope._run_sync(rig).returncode == 0
        first, second = _builds(rig)
        assert "brain-daemon" in first and not any(s.startswith("voice-") for s in first)
        assert second == {"voice-agent-livekit", "voice-agent-claude-code"}

    def test_a_slow_parked_image_leaves_the_live_ones_deployed_and_gated(self, tmp_path):
        rig = scope._build_rig(tmp_path)
        scope._parked_voice_and_live_brain(rig)
        proc = scope._run_sync(rig, SLOW_BUILD="voice-agent-livekit", SYNC_BUILD_TIMEOUT_SEC="1")
        assert proc.returncode == 1, "the voice image is still owed"
        [gated] = scope._gate_services(rig, "verify")
        assert "brain-daemon" in gated and "voice-agent-livekit" not in gated

    def test_no_second_build_once_the_time_is_gone(self, tmp_path):
        rig = scope._build_rig(tmp_path)
        scope._parked_voice_and_live_brain(rig)
        scope._run_sync(rig, SLOW_BUILD="brain-daemon", SYNC_BUILD_TIMEOUT_SEC="1")
        assert len(_builds(rig)) == 1
        assert scope._gate_services(rig, "verify") == [], "a rollback would bar this sha from the rebuild it needs"


class TestConsecutiveTimeouts:
    def test_they_are_counted_and_a_finished_build_resets_the_count(self, tmp_path):
        rig = retry._build_rig(tmp_path)
        retry._advance_origin(rig, _LOCK)
        for n in (1, 2, 3):
            retry._run_sync(rig, SLOW_BUILD="worker", SYNC_BUILD_TIMEOUT_SEC=_LIMIT)
            assert f"{n} pass(es) in a row" in retry._status(rig)["detail"]
        retry._run_sync(rig)
        assert retry._status(rig)["result"] == "deployed"
        assert retry._record(rig, "deploy-build-timeouts") is None


class TestTheLimit:
    @pytest.mark.parametrize(("env", "limit"), [
        ({"DEPLOY_SYNC_DRIVER": "merged"}, range(560, 601)),  # 900 - 300, less what the pass used
        ({"DEPLOY_SYNC_DRIVER": "merged", "SYNC_DRIVER_TIMEOUT_SEC": "2000"}, range(1660, 1701)),
        ({"DEPLOY_SYNC_DRIVER": "merged", "SYNC_DRIVER_TIMEOUT_SEC": "100"}, range(60, 61)),
        ({}, range(0, 1)),  # run by hand: nothing kills the pass, so nothing limits the build
        ({"DEPLOY_SYNC_DRIVER": "merged", "SYNC_BUILD_TIMEOUT_SEC": "7"}, range(7, 8)),
    ])
    def test_it_leaves_the_pass_time_to_finish(self, tmp_path, env, limit):
        rig = retry._build_rig(tmp_path)
        recorder = rig["bin"] / "timeout"
        recorder.write_text(
            '#!/usr/bin/env bash\n[[ "$*" == *" build "* ]] && echo "build-limit $2" >> "$EVENTS_FILE"\n'
            'exec /usr/bin/timeout "$@"\n', encoding="utf-8")
        recorder.chmod(0o755)
        retry._advance_origin(rig, _LOCK)
        retry._run_sync(rig, **env)
        # The build ahead of the reset (step 3b), then the ones after it.
        seen = [int(e.split()[1]) for e in retry._events(rig) if e.startswith("build-limit ")]
        assert len(seen) >= 2
        assert set(seen) <= set(limit)


def test_a_pass_killed_from_outside_still_reports(tmp_path):
    """What the launcher does to a pass that is still too slow."""
    rig = retry._build_rig(tmp_path)
    wrapper = rig["bin"] / "bash"
    # Only the outermost bash (the driver) gets the launcher's treatment.
    wrapper.write_text(
        '#!/bin/bash\nif [ -z "${INNER:-}" ]; then export INNER=1; '
        'exec /usr/bin/timeout --kill-after=30 4 /bin/bash "$@"; fi\nexec /bin/bash "$@"\n', encoding="utf-8")
    wrapper.chmod(0o755)
    new = retry._advance_origin(rig)
    retry._run_sync(rig, SLOW_UP="1")
    status = retry._status(rig)
    assert status["result"] == "error" and status["head"] == new
    assert "terminated" in status["detail"]
