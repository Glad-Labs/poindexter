"""The backup image's ``pg_dump`` must be the major of every server it dumps.

Every backup tier writes ``pg_dump --format=custom`` archives, and the restore
in ``docs/operations/disaster-recovery.md`` reads them with the ``pg_restore``
inside the database's own container. ``pg_restore`` reads archives up to its
own version and no newer.

Measured 2026-12-21 against the live Postgres 16.16 server: a dump taken with
the 16 client lists cleanly (archive version 1.15); a dump of the same table
taken with the 17 client is refused with
``pg_restore: error: unsupported version (1.16) in file header``.

So a client one major ahead of the server still takes a backup every hour,
reports healthy, and produces files the documented restore cannot open. An
older client fails the other way and loudly: ``pg_dump`` refuses a newer
server.

That is not hypothetical. Dependabot's alpine 3.24 -> 3.25 bump (#4739) drops
``postgresql16-client``, and the one-line way to make that image build again
is to ask for ``postgresql17-client``.

Both sides are derived: the client from ``scripts/Dockerfile.backup``, the
servers from the hosts the compose files hand to the backup services.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

_REPO = Path(__file__).resolve().parents[5]
_DOCKERFILE = _REPO / "scripts" / "Dockerfile.backup"
# docker-compose.local.yml is the operator stack and is stripped from the
# public mirror; the consumer file exists everywhere.
_COMPOSE_FILES = ("docker-compose.local.yml", "docker-compose.consumer.yml")

_CLIENT_RE = re.compile(r"\bpostgresql(\d+)-client\b")
_SERVER_IMAGE_RE = re.compile(r"(?:^|/)(?:postgres:|pgvector:pg)(\d+)")


def _client_major() -> int:
    code = "\n".join(
        line
        for line in _DOCKERFILE.read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("#")
    )
    majors = set(_CLIENT_RE.findall(code))
    assert len(majors) == 1, (
        f"expected exactly one postgresqlNN-client package in {_DOCKERFILE.name}, "
        f"found {sorted(majors)}"
    )
    return int(majors.pop())


def _environment(service: dict) -> dict[str, str]:
    env = service.get("environment") or {}
    if isinstance(env, list):
        # "KEY=value" entries; a bare "KEY" passes the host's value through.
        return dict(item.split("=", 1) if "=" in item else (item, "") for item in env)
    return {key: "" if value is None else str(value) for key, value in env.items()}


def _is_backup_service(service: dict) -> bool:
    build = service.get("build")
    return isinstance(build, dict) and str(build.get("dockerfile", "")).endswith(
        "Dockerfile.backup"
    )


def _dumped_hosts(compose: dict) -> dict[str, set[str]]:
    """host -> the backup services that dump it."""
    hosts: dict[str, set[str]] = {}
    for name, service in compose["services"].items():
        if not _is_backup_service(service):
            continue
        env = _environment(service)
        if env.get("PG_HOST"):
            hosts.setdefault(env["PG_HOST"], set()).add(name)
        # label|host|port|user|database|PASSWORD_ENV, whitespace-separated.
        for entry in env.get("BACKUP_EXTRA_PG_TARGETS", "").split():
            fields = entry.split("|")
            if len(fields) >= 2 and fields[1]:
                hosts.setdefault(fields[1], set()).add(name)
    return hosts


def _present_compose_files() -> list[Path]:
    return [_REPO / name for name in _COMPOSE_FILES if (_REPO / name).exists()]


def test_scan_floor() -> None:
    """A run that examined no compose file, or found no dumped host, proves nothing."""
    files = _present_compose_files()
    assert files, f"none of {_COMPOSE_FILES} exists under {_REPO}"
    for path in files:
        compose = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert _dumped_hosts(compose), (
            f"{path.name}: no service built from Dockerfile.backup names a "
            "PG_HOST, so this test compared nothing"
        )


@pytest.mark.parametrize("compose_name", _COMPOSE_FILES)
def test_pg_dump_major_equals_every_dumped_server(compose_name: str) -> None:
    path = _REPO / compose_name
    if not path.exists():
        pytest.skip(f"{compose_name} is not in this tree")
    compose = yaml.safe_load(path.read_text(encoding="utf-8"))
    client = _client_major()

    problems: list[str] = []
    for host, dumped_by in sorted(_dumped_hosts(compose).items()):
        service = compose["services"].get(host)
        if service is None:
            problems.append(
                f"{host} (dumped by {sorted(dumped_by)}) is not a service in "
                f"{compose_name}, so its Postgres version cannot be read"
            )
            continue
        image = str(service.get("image", ""))
        match = _SERVER_IMAGE_RE.search(image)
        if match is None:
            problems.append(
                f"{host} runs image {image!r}; no Postgres major could be read "
                "from it. Teach _SERVER_IMAGE_RE the new image naming."
            )
            continue
        server = int(match.group(1))
        if server != client:
            problems.append(
                f"{host} runs Postgres {server} ({image}) but Dockerfile.backup "
                f"installs postgresql{client}-client"
            )

    assert not problems, (
        "The backup image's pg_dump must be the same major as every server it "
        "dumps. A newer pg_dump writes archives the server's own pg_restore "
        "refuses ('unsupported version in file header'); an older one refuses "
        "to dump. Move the server image and the client package in the same "
        "change, and check the alpine release in Dockerfile.backup still ships "
        "that client (3.25 dropped postgresql16-client).\n  "
        + "\n  ".join(problems)
    )
