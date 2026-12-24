"""A cancelled image build must keep its downloads (Dockerfiles, checked statically).

The deploy pass cancels an image build that runs past its time limit. Without a
BuildKit cache mount on the install step, everything downloaded goes with it and
the next pass starts from zero. No Dockerfile had one until 2026-12-24.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

REPO = next(
    p for p in Path(__file__).resolve().parents
    if (p / "scripts" / "linux" / "deploy-checkout-sync.sh").exists()
)
BACKEND = REPO / "src" / "cofounder_agent"
BRAIN = BACKEND / "poindexter" / "brain" / "Dockerfile"

# Dockerfiles that install Python packages without the mount. Adding it changes
# the install step, so it forces one full re-download on every host (12-15 GB
# for each GPU image). Take a file off this list when its install step changes
# for another reason and the re-download happens anyway.
WITHOUT_THE_MOUNT = {
    "scripts/Dockerfile.auto-embed",
    "scripts/Dockerfile.chatterbox",
    "scripts/Dockerfile.comfyui",
    "scripts/Dockerfile.gpu-exporter",
    "scripts/Dockerfile.image-gen",
    "scripts/Dockerfile.rife",
    "scripts/Dockerfile.stable-audio",
    "scripts/Dockerfile.voice-bot",
    "scripts/Dockerfile.wan",
}
_INSTALLS = re.compile(r"\b(?:pip|poetry|playwright)\b[^&|;]*?\binstall\b|resumable_downloads\.py playwright")
_MOUNT = re.compile(r"--mount=type=cache,id=([\w-]+),target=(\S+)")


def _dockerfiles() -> dict[str, Path]:
    found = [*REPO.glob("scripts/Dockerfile.*"), *BACKEND.glob("Dockerfile*"), BRAIN]
    return {str(p.relative_to(REPO)): p for p in found if p.is_file()}


def _runs(path: Path) -> list[str]:
    """Each RUN instruction as one line, comments dropped."""
    lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if not ln.lstrip().startswith("#")]
    joined = re.sub(r"\\\n\s*", " ", "\n".join(lines))
    return [ln for ln in joined.splitlines() if ln.startswith("RUN ")]


def _heavy_installs(path: Path) -> list[str]:
    """Install steps, minus the ones that only fetch the installer itself."""
    return [
        r for r in _runs(path)
        if _INSTALLS.search(r) and not re.fullmatch(r"RUN (pip install [^&]*--upgrade pip && )?pip install [^&]*'poetry==[\d.]+'", r)
    ]


def test_every_install_step_has_a_cache_mount():
    files = {name: _heavy_installs(p) for name, p in _dockerfiles().items()}
    files = {name: runs for name, runs in files.items() if runs}
    assert {"src/cofounder_agent/Dockerfile", "src/cofounder_agent/Dockerfile.worker"} <= set(files)
    bare = {name for name, runs in files.items() if any(not _MOUNT.search(r) for r in runs)}
    assert bare == WITHOUT_THE_MOUNT, (
        "an install step without `--mount=type=cache` loses its downloads when the deploy pass "
        "cancels the build (docs/operations/ci-deploy-chain.md, 'A rebuild that outlives a deploy pass')"
    )


def test_a_mounted_cache_is_used_and_not_emptied():
    mounted = [(name, run) for name, path in _dockerfiles().items() for run in _runs(path) if _MOUNT.search(run)]
    assert len(mounted) >= 5, mounted
    unused = [name for name, run in mounted if "id=poindexter-pip," in run and "--no-cache-dir" in run]
    assert not unused, "pip is told not to fill the mounted cache"
    emptied = [
        (name, target)
        for name, run in mounted
        for _, target in _MOUNT.findall(run)
        if re.search(rf"rm\s+-\w+\s[^&|;]*{re.escape(target)}", run)
    ]
    assert not emptied, "deletes the cache every image shares"


def test_one_id_is_one_directory():
    """The id is what makes images share a cache; the same id on another tool's
    directory would hand it files it does not understand."""
    targets: dict[str, set[str]] = {}
    for path in _dockerfiles().values():
        for run in _runs(path):
            for mount_id, target in _MOUNT.findall(run):
                targets.setdefault(mount_id, set()).add(target)
    assert {"poindexter-pypoetry", "poindexter-pip", "poindexter-playwright"} <= set(targets)
    assert all(len(t) == 1 for t in targets.values()), targets


@pytest.mark.parametrize("dockerfile", ["Dockerfile", "Dockerfile.worker"])
def test_the_big_downloads_go_through_the_resuming_downloader(dockerfile):
    runs = "\n".join(_runs(BACKEND / dockerfile))
    assert "resumable_downloads.py poetry install" in runs
    assert "resumable_downloads.py playwright" in runs
    assert not re.search(r"&& poetry install|-m playwright install", runs)
    source = re.search(r"--mount=type=bind,source=(\S+),target=/tmp/resumable_downloads.py", runs)
    assert source and (BACKEND / source.group(1)).is_file(), "the path is relative to the build context"


@pytest.mark.parametrize("broken", [None, "pip", "poetry", "py-spy"])
def test_a_failed_install_fails_the_brain_build(tmp_path, broken):
    """`a && b || true && c` turned a failed `poetry install` into a green build."""
    for tool in ("pip", "poetry", "py-spy", "python"):
        fake = tmp_path / tool
        fake.write_text(f"#!/bin/sh\nexit {1 if tool == broken else 0}\n", encoding="utf-8")
        fake.chmod(0o755)
    [run] = [r for r in _runs(BRAIN) if "poetry install" in r]
    command = re.sub(r"--mount=\S+\s+", "", run.removeprefix("RUN "))
    rc = subprocess.run(["/bin/sh", "-c", command], env={**os.environ, "PATH": str(tmp_path)},
                        capture_output=True, timeout=30).returncode
    assert (rc == 0) is (broken is None)
