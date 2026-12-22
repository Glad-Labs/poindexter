"""Every image a compose file builds is built by ``docker-build.yml`` too.

``docker-build.yml`` triggers on any Dockerfile but builds a fixed list. A pull
request that changes a Dockerfile off that list therefore collects green
"build" checks for other images while its own file is never built.

Dependabot's alpine 3.24 -> 3.25 bump of ``scripts/Dockerfile.backup`` (#4739)
was green that way on 2026-12-21. A local build failed at ``apk add
postgresql16-client``, which alpine 3.25 does not ship. Merged, it would have
broken the backup image at the next deploy pass.

The expectation is derived, not listed: the Dockerfiles come from the compose
files' ``build:`` blocks and the built set from the workflow's own ``docker
build -f`` commands. The one exemption is derived as well. An image whose final
stage is ``pytorch/pytorch`` is a multi-GB CUDA build a hosted runner cannot
hold (the workflow header says why), and those are held by hand instead: see
the ``pytorch/pytorch`` ignore in ``.github/dependabot.yml``.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

import yaml

_REPO = Path(__file__).resolve().parents[5]
_WORKFLOW = _REPO / ".github" / "workflows" / "docker-build.yml"
# docker-compose.local.yml is stripped from the public mirror.
_COMPOSE_FILES = ("docker-compose.local.yml", "docker-compose.consumer.yml")

# The path may hold a ``${{ matrix.x }}`` expression, which contains spaces.
_BUILD_FILE_RE = re.compile(
    r"\bdocker\s+build\b[^\n]*?\s-f\s+((?:\$\{\{[^}]*\}\}|\S)+)"
)
_MATRIX_RE = re.compile(r"\$\{\{\s*matrix\.(\w+)\s*\}\}")
_FROM_RE = re.compile(r"^\s*FROM\s+(\S+)", re.IGNORECASE | re.MULTILINE)

_HEAVY_BASE_PREFIX = "pytorch/pytorch"


def _compose_dockerfiles() -> dict[str, set[str]]:
    """repo-relative Dockerfile -> the compose services that build it."""
    found: dict[str, set[str]] = {}
    for name in _COMPOSE_FILES:
        path = _REPO / name
        if not path.exists():
            continue
        compose = yaml.safe_load(path.read_text(encoding="utf-8"))
        for service_name, service in compose["services"].items():
            build = service.get("build")
            if not build:
                continue
            if isinstance(build, str):
                context, dockerfile = build, "Dockerfile"
            else:
                context = build.get("context", ".")
                dockerfile = build.get("dockerfile", "Dockerfile")
            rel = os.path.normpath(os.path.join(context, dockerfile))
            found.setdefault(rel, set()).add(f"{name}:{service_name}")
    return found


def _workflow_built_dockerfiles() -> set[str]:
    workflow = yaml.safe_load(_WORKFLOW.read_text(encoding="utf-8"))
    built: set[str] = set()
    for job in workflow["jobs"].values():
        matrix = (job.get("strategy") or {}).get("matrix") or {}
        for step in job.get("steps", []):
            run = step.get("run")
            if not isinstance(run, str):
                continue
            # Fold shell line continuations so a multi-line command is one line.
            for target in _BUILD_FILE_RE.findall(run.replace("\\\n", " ")):
                keys = _MATRIX_RE.findall(target)
                if not keys:
                    built.add(os.path.normpath(target))
                    continue
                assert len(keys) == 1, f"unsupported multi-key matrix path: {target}"
                values = matrix.get(keys[0])
                assert isinstance(values, list) and values, (
                    f"{target} uses matrix.{keys[0]} but the job declares no such list"
                )
                for value in values:
                    built.add(os.path.normpath(_MATRIX_RE.sub(str(value), target)))
    return built


def _final_base_image(dockerfile: str) -> str:
    bases = _FROM_RE.findall((_REPO / dockerfile).read_text(encoding="utf-8"))
    assert bases, f"{dockerfile} has no FROM line"
    return bases[-1]


def test_scan_floor() -> None:
    """Both sides must be non-empty, and every path they name must exist."""
    compose = _compose_dockerfiles()
    built = _workflow_built_dockerfiles()
    assert compose, f"no build: block found in any of {_COMPOSE_FILES}"
    assert built, f"no 'docker build -f' command found in {_WORKFLOW.name}"
    missing = sorted(path for path in built if not (_REPO / path).exists())
    assert not missing, f"{_WORKFLOW.name} builds Dockerfiles that do not exist: {missing}"


def test_every_compose_built_image_is_built_in_ci() -> None:
    built = _workflow_built_dockerfiles()
    unbuilt = []
    for dockerfile, services in sorted(_compose_dockerfiles().items()):
        if dockerfile in built:
            continue
        base = _final_base_image(dockerfile)
        if base.startswith(_HEAVY_BASE_PREFIX):
            continue
        unbuilt.append(f"{dockerfile} (FROM {base}; built by {sorted(services)})")

    assert not unbuilt, (
        "These Dockerfiles are built by a compose service but not by "
        f"{_WORKFLOW.name}, so a change to one (a Dependabot base-image bump, "
        "for example) passes CI without ever being built. Add it to the "
        "workflow with a smoke step:\n  " + "\n  ".join(unbuilt)
    )


def test_the_backup_image_is_built() -> None:
    """The case that earned this file, pinned by name."""
    assert "scripts/Dockerfile.backup" in _workflow_built_dockerfiles()
