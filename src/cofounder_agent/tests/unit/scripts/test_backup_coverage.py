"""Backup coverage: the databases and volumes that had no backup until 2026-12.

The 2026-10-31 drive loss took every Docker volume. The main database came
back from its dump. GlitchTip, Postiz, the Uptime Kuma monitors and the
Prefect database did not, because nothing backed them up: the dump tiers
covered one database and the volumes tier covered six telemetry volumes.

Three things are pinned here:

* ``run_extra_dumps`` (daily local tier) and ``run_extra_db_backups`` /
  ``run_volume_backups`` (offsite tier), driven the same way the sibling
  backup tests drive their scripts: source the real script, stub the
  network-touching commands.
* The compose file: every named volume is archived, dumped as a database, or
  listed below with the reason it is left out. A new volume fails this test
  until someone decides which.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

_REPO = Path(__file__).resolve().parents[5]
_RUN_SH = _REPO / "scripts" / "backup" / "run.sh"
_OFFSITE_SH = _REPO / "scripts" / "backup-offsite" / "run.sh"
_COMPOSE = _REPO / "docker-compose.local.yml"

_BASH = shutil.which("bash")

pytestmark = pytest.mark.skipif(
    _BASH is None, reason="bash not available on this host"
)

_STUBS = """
read_setting() {
    local key="$1" default="$2" var
    var="SETTING_${key}"
    if [[ -n "${!var:-}" ]]; then printf '%s' "${!var}"; else printf '%s' "${default}"; fi
}
emit_alert() { echo "ALERT severity=$1 summary=$2 description=$3"; }
emit_heartbeat() { echo "HEARTBEAT event=$1"; }
# Hosts listed in UP_HOSTS resolve; everything else is a service not running.
_host_resolves() { [[ " ${UP_HOSTS:-} " == *" $1 "* ]]; }
"""

_TARGETS = (
    "langfuse|postgres-local|5432|poindexter|langfuse|PGPASSWORD "
    "glitchtip|glitchtip-db|5432|glitchtip|glitchtip|GLITCHTIP_DB_PASSWORD "
    "postiz|postiz-db|5432|postiz|postiz|POSTIZ_DB_PASSWORD"
)


def _bash(script: str, tmp_path: Path, **env: str) -> subprocess.CompletedProcess:
    assert _BASH is not None
    full = {
        "PATH": str(Path(_BASH).parent),
        "BACKUP_DIR": (tmp_path / "backups").as_posix(),
        "PGPASSWORD": "main-pw",
    }
    full.update(env)
    return subprocess.run(
        [_BASH, "-c", script], capture_output=True, text=True, timeout=30, env=full,
    )


# --- daily local tier -------------------------------------------------------

_LOCAL = (
    'source "${RUN_SH}"\n'
    + _STUBS
    + """
pg_dump() {
    local out="" host="" db="" a
    for a in "$@"; do
        case "${a}" in --file=*) out="${a#--file=}" ;; esac
    done
    while [[ $# -gt 0 ]]; do
        case "$1" in -h) host="$2"; shift ;; -d) db="$2"; shift ;; esac
        shift
    done
    echo "PGDUMP host=${host} db=${db} pw=${PGPASSWORD}"
    if [[ "${db}" == "${FAIL_DB:-}" ]]; then return 1; fi
    printf 'DUMP' > "${out}"
}
rc=0
run_extra_dumps || rc=$?
echo "EXTRA_RC=${rc}"
"""
)


def _local(tmp_path: Path, **env: str) -> subprocess.CompletedProcess:
    return _bash(_LOCAL, tmp_path, RUN_SH=_RUN_SH.as_posix(), **env)


def test_no_targets_configured_is_a_quiet_no_op(tmp_path):
    result = _local(tmp_path)
    assert "EXTRA_RC=0" in result.stdout
    assert not (tmp_path / "backups" / "databases").exists()


def test_each_reachable_target_is_dumped_with_its_own_password(tmp_path):
    result = _local(
        tmp_path,
        BACKUP_EXTRA_PG_TARGETS=_TARGETS,
        UP_HOSTS="postgres-local glitchtip-db postiz-db",
        GLITCHTIP_DB_PASSWORD="gt-pw",
        POSTIZ_DB_PASSWORD="pz-pw",
    )
    assert "EXTRA_RC=0" in result.stdout, result.stdout
    assert "PGDUMP host=postgres-local db=langfuse pw=main-pw" in result.stdout
    assert "PGDUMP host=glitchtip-db db=glitchtip pw=gt-pw" in result.stdout
    assert "PGDUMP host=postiz-db db=postiz pw=pz-pw" in result.stdout
    out = tmp_path / "backups" / "databases"
    for label in ("langfuse", "glitchtip", "postiz"):
        assert len(list(out.glob(f"{label}_*.dump"))) == 1
    assert not list(out.glob(".*.tmp"))


def test_a_service_this_stack_does_not_run_is_skipped_not_failed(tmp_path):
    """postiz-db is profile-gated; its host not resolving is not an error."""
    result = _local(
        tmp_path,
        BACKUP_EXTRA_PG_TARGETS=_TARGETS,
        UP_HOSTS="postgres-local glitchtip-db",
        GLITCHTIP_DB_PASSWORD="gt-pw",
    )
    assert "EXTRA_RC=0" in result.stdout, result.stdout
    assert "SKIP postiz" in result.stdout
    assert not list((tmp_path / "backups" / "databases").glob("postiz_*"))


def test_a_running_server_with_no_password_fails(tmp_path):
    result = _local(
        tmp_path,
        BACKUP_EXTRA_PG_TARGETS=_TARGETS,
        UP_HOSTS="postgres-local glitchtip-db",
    )
    assert "EXTRA_RC=1" in result.stdout
    assert "FAIL glitchtip" in result.stdout
    assert "GLITCHTIP_DB_PASSWORD is empty" in result.stdout


def test_one_failed_dump_does_not_stop_the_others_and_leaves_no_partial(tmp_path):
    result = _local(
        tmp_path,
        BACKUP_EXTRA_PG_TARGETS=_TARGETS,
        UP_HOSTS="postgres-local glitchtip-db postiz-db",
        GLITCHTIP_DB_PASSWORD="gt-pw",
        POSTIZ_DB_PASSWORD="pz-pw",
        FAIL_DB="glitchtip",
    )
    assert "EXTRA_RC=1" in result.stdout
    out = tmp_path / "backups" / "databases"
    assert not list(out.glob("glitchtip_*"))
    assert not list(out.glob(".glitchtip_*"))
    assert list(out.glob("langfuse_*.dump"))
    assert list(out.glob("postiz_*.dump"))


def test_a_malformed_entry_fails(tmp_path):
    result = _local(
        tmp_path, BACKUP_EXTRA_PG_TARGETS="langfuse|postgres-local|5432",
        UP_HOSTS="postgres-local",
    )
    assert "EXTRA_RC=1" in result.stdout
    assert "expected label|host|port|user|database|PASSWORD_ENV" in result.stdout


def test_old_dumps_are_pruned_per_label(tmp_path):
    out = tmp_path / "backups" / "databases"
    out.mkdir(parents=True)
    for day in range(1, 6):
        (out / f"langfuse_2026010{day}T000000Z.dump").write_text("old")
    (out / "glitchtip_20260101T000000Z.dump").write_text("other label")
    result = _local(
        tmp_path,
        BACKUP_EXTRA_PG_TARGETS="langfuse|postgres-local|5432|poindexter|langfuse|PGPASSWORD",
        UP_HOSTS="postgres-local",
        SETTING_backup_daily_retention="3",
    )
    assert "EXTRA_RC=0" in result.stdout, result.stdout
    kept = sorted(p.name for p in out.glob("langfuse_*.dump"))
    assert len(kept) == 3
    assert "langfuse_20260101T000000Z.dump" not in kept
    assert (out / "glitchtip_20260101T000000Z.dump").exists()


# --- offsite tier -----------------------------------------------------------

_OFFSITE = (
    'source "${RUN_SH}"\n'
    + _STUBS
    + """
pg_dump() {
    echo "PGDUMP pw=${PGPASSWORD} $*" >&2
    printf 'FAKE_DUMP_BYTES'
    if [[ -n "${FAIL_DB:-}" && "$*" == *"-d ${FAIL_DB} "* ]]; then return 1; fi
}
restic() {
    local n; n=$(wc -c)
    echo "RESTIC stdin_bytes=${n} $*"
    return "${FAKE_RESTIC_RC:-0}"
}
rc=0
"${FUNC}" "s3:example.test/repo" ${FUNC_ARGS} || rc=$?
echo "FUNC_RC=${rc}"
"""
)


def _offsite(tmp_path: Path, func: str, args: str, **env: str):
    return _bash(
        _OFFSITE, tmp_path, RUN_SH=_OFFSITE_SH.as_posix(), FUNC=func, FUNC_ARGS=args,
        **env,
    )


def _all(result: subprocess.CompletedProcess) -> str:
    return result.stdout + result.stderr


def test_offsite_streams_each_extra_database_under_its_label(tmp_path):
    result = _offsite(
        tmp_path, "run_extra_db_backups", "daily poindexter",
        BACKUP_EXTRA_PG_TARGETS=_TARGETS,
        UP_HOSTS="postgres-local glitchtip-db postiz-db",
        GLITCHTIP_DB_PASSWORD="gt-pw", POSTIZ_DB_PASSWORD="pz-pw",
    )
    text = _all(result)
    assert "FUNC_RC=0" in text, text
    assert "PGDUMP pw=gt-pw -h glitchtip-db -p 5432 -U glitchtip -d glitchtip " in text
    assert "PGDUMP pw=main-pw -h postgres-local -p 5432 -U poindexter -d langfuse " in text
    for label in ("langfuse", "glitchtip", "postiz"):
        assert f"--stdin-filename {label}.dump" in text
    assert "ALERT" not in text


def test_offsite_skips_a_label_the_main_database_list_already_ships(tmp_path):
    """Both would write langfuse.dump and split one restic parent chain."""
    result = _offsite(
        tmp_path, "run_extra_db_backups", "daily poindexter",
        BACKUP_EXTRA_PG_TARGETS=_TARGETS,
        UP_HOSTS="postgres-local glitchtip-db",
        GLITCHTIP_DB_PASSWORD="gt-pw",
        SETTING_offsite_backup_databases="poindexter_brain,langfuse",
    )
    text = _all(result)
    assert "FUNC_RC=0" in text, text
    assert "--stdin-filename langfuse.dump" not in text
    assert "--stdin-filename glitchtip.dump" in text


def test_offsite_skips_a_service_that_is_not_running(tmp_path):
    result = _offsite(
        tmp_path, "run_extra_db_backups", "daily poindexter",
        BACKUP_EXTRA_PG_TARGETS=_TARGETS, UP_HOSTS="postgres-local",
    )
    text = _all(result)
    assert "FUNC_RC=0" in text, text
    assert "ALERT" not in text
    assert "--stdin-filename postiz.dump" not in text


def test_offsite_extra_database_failure_alerts_and_others_still_ship(tmp_path):
    result = _offsite(
        tmp_path, "run_extra_db_backups", "daily poindexter",
        BACKUP_EXTRA_PG_TARGETS=_TARGETS,
        UP_HOSTS="postgres-local glitchtip-db postiz-db",
        GLITCHTIP_DB_PASSWORD="gt-pw", POSTIZ_DB_PASSWORD="pz-pw",
        FAIL_DB="glitchtip",
    )
    text = _all(result)
    assert "FUNC_RC=1" in text
    assert "ALERT severity=critical" in text
    assert "--stdin-filename postiz.dump" in text


def test_offsite_alert_never_carries_a_password(tmp_path):
    result = _offsite(
        tmp_path, "run_extra_db_backups", "daily poindexter",
        BACKUP_EXTRA_PG_TARGETS=_TARGETS,
        UP_HOSTS="postgres-local glitchtip-db",
        GLITCHTIP_DB_PASSWORD="gt-secret-value",
        FAIL_DB="glitchtip",
    )
    alerts = [ln for ln in result.stdout.splitlines() if ln.startswith("ALERT")]
    assert alerts
    assert all("gt-secret-value" not in ln for ln in alerts)


def _make_archive(tmp_path: Path, label: str, stamp: str, payload: str) -> None:
    vols = tmp_path / "backups" / "volumes"
    vols.mkdir(parents=True, exist_ok=True)
    src = tmp_path / f"src-{label}-{stamp}"
    src.mkdir()
    (src / "data.txt").write_text(payload)
    subprocess.run(
        ["tar", "czf", str(vols / f"{label}_{stamp}.tar.gz"), "-C", str(src), "."],
        check=True,
    )


def test_no_volume_labels_configured_ships_nothing(tmp_path):
    _make_archive(tmp_path, "grafana", "20261219T000000Z", "x")
    result = _offsite(tmp_path, "run_volume_backups", "poindexter")
    text = _all(result)
    assert "FUNC_RC=0" in text
    assert "RESTIC" not in text


def test_newest_archive_of_each_label_is_shipped_uncompressed(tmp_path):
    _make_archive(tmp_path, "grafana", "20261218T000000Z", "old")
    _make_archive(tmp_path, "grafana", "20261219T000000Z", "new")
    _make_archive(tmp_path, "uptime-kuma", "20261219T000000Z", "kuma")
    _make_archive(tmp_path, "tempo", "20261219T000000Z", "not opted in")
    result = _offsite(
        tmp_path, "run_volume_backups", "poindexter",
        SETTING_offsite_backup_volume_labels="grafana, uptime-kuma",
    )
    text = _all(result)
    assert "FUNC_RC=0" in text, text
    assert "grafana_20261219T000000Z.tar.gz" in text
    assert "grafana_20261218T000000Z.tar.gz" not in text
    assert "--stdin-filename volume-grafana.tar" in text
    assert "--stdin-filename volume-uptime-kuma.tar" in text
    assert "volume-tempo" not in text
    assert "--tag volumes" in text
    assert "HEARTBEAT event=offsite_volumes_succeeded" in text
    # A tar stream is a multiple of 512 bytes; the gzip of one is not. This is
    # what proves restic is fed the uncompressed archive.
    sizes = [int(m) for m in re.findall(r"RESTIC stdin_bytes=(\d+)", text)]
    assert sizes and all(s > 0 and s % 512 == 0 for s in sizes)


def test_a_label_with_no_archive_alerts(tmp_path):
    _make_archive(tmp_path, "grafana", "20261219T000000Z", "x")
    result = _offsite(
        tmp_path, "run_volume_backups", "poindexter",
        SETTING_offsite_backup_volume_labels="grafana,alertmanager",
    )
    text = _all(result)
    assert "FUNC_RC=1" in text
    assert "ALERT severity=warning summary=Offsite backup found no archive for volume alertmanager" in text
    assert "--stdin-filename volume-grafana.tar" in text


def test_a_failed_volume_upload_alerts(tmp_path):
    _make_archive(tmp_path, "grafana", "20261219T000000Z", "x")
    result = _offsite(
        tmp_path, "run_volume_backups", "poindexter",
        SETTING_offsite_backup_volume_labels="grafana", FAKE_RESTIC_RC="3",
    )
    text = _all(result)
    assert "FUNC_RC=1" in text
    assert "Offsite backup of volume grafana failed (rc=3)" in text
    assert "offsite_volumes_succeeded" not in text


# --- the compose file -------------------------------------------------------

# Named volumes deliberately left out of every backup tier, each with why.
_NOT_BACKED_UP = {
    "postgres-local-data": "live data dir; pg_dump tiers cover its databases",
    "glitchtip-db-data": "live data dir; dumped as the glitchtip extra database",
    "postiz-db-data": "live data dir; dumped as the postiz extra database",
    "prefect-redis-data": "queue/cache state, rebuilt on start",
    "langfuse-redis-data": "queue/cache state, rebuilt on start",
    "glitchtip-redis-data": "queue/cache state, rebuilt on start",
    "postiz-redis-data": "queue/cache state, rebuilt on start",
    "langfuse-clickhouse-logs": "server logs",
    "prometheus-rules": "rendered from the database every 5 minutes",
    "alertmanager-config": "rendered from the database",
    "promtail-positions": "log-shipping cursor; a reset re-reads recent logs",
    "voice-agent-cache": "downloaded model cache",
    "ci-runner-1-cache": "CI package cache",
    "ci-runner-2-cache": "CI package cache",
}


def _compose() -> dict:
    return yaml.safe_load(_COMPOSE.read_text(encoding="utf-8"))


def _archived_volumes(compose: dict) -> set[str]:
    out = set()
    for mount in compose["services"]["backup-volumes"]["volumes"]:
        src, dst = mount.split(":")[0], mount.split(":")[1]
        if dst.startswith("/volumes/"):
            assert mount.endswith(":ro"), f"{mount} must be mounted read-only"
            out.add(src)
    return out


def _targets(compose: dict, service: str) -> list[list[str]]:
    raw = compose["services"][service]["environment"]["BACKUP_EXTRA_PG_TARGETS"]
    return [entry.split("|") for entry in raw.split()]


def test_every_named_volume_is_backed_up_or_excused():
    compose = _compose()
    named = set(compose["volumes"])
    archived = _archived_volumes(compose)
    assert len(named) >= 20, "compose volume list looks truncated"
    undecided = named - archived - set(_NOT_BACKED_UP)
    assert not undecided, (
        f"named volume(s) {sorted(undecided)} have no backup decision: mount "
        "them read-only in backup-volumes, or add them to _NOT_BACKED_UP with "
        "the reason"
    )
    assert not (archived & set(_NOT_BACKED_UP))
    assert not (set(_NOT_BACKED_UP) - named), "stale _NOT_BACKED_UP entry"


def test_every_postgres_server_in_the_stack_is_a_dump_target():
    compose = _compose()
    servers = {
        name for name, svc in compose["services"].items()
        if any(
            isinstance(m, str) and m.endswith(":/var/lib/postgresql/data")
            for m in svc.get("volumes") or []
        )
    }
    assert {"postgres-local", "glitchtip-db", "postiz-db"} <= servers
    hosts = {t[1] for t in _targets(compose, "backup-daily")} | {"postgres-local"}
    assert servers <= hosts, f"no dump target for {sorted(servers - hosts)}"


def test_both_tiers_read_the_same_well_formed_target_list():
    compose = _compose()
    daily = _targets(compose, "backup-daily")
    offsite = _targets(compose, "backup-offsite")
    assert daily == offsite
    labels = [t[0] for t in daily]
    assert len(labels) == len(set(labels))
    assert {"langfuse", "prefect", "glitchtip", "postiz"} <= set(labels)
    for service in ("backup-daily", "backup-offsite"):
        env = compose["services"][service]["environment"]
        for entry in _targets(compose, service):
            assert len(entry) == 6, entry
            assert entry[5] in env, f"{service} does not pass {entry[5]}"


# --- media mirror tier ------------------------------------------------------

_MEDIA = (
    'source "${RUN_SH}"\n'
    + _STUBS
    + """
rc=0
run_media_mirror || rc=$?
echo "MIRROR_RC=${rc}"
if [[ -n "${DO_PRUNE:-}" ]]; then prune_media_orphans; fi
"""
)


def _media(tmp_path: Path, extra_path: Path | None = None, **env: str):
    if extra_path is not None:
        env["PATH"] = f"{extra_path}:{Path(_BASH).parent}"
    return _bash(
        _MEDIA, tmp_path, RUN_SH=_RUN_SH.as_posix(),
        MEDIA_MOUNT_ROOT=(tmp_path / "media-src").as_posix(), **env,
    )


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)


def test_media_files_are_mirrored_with_their_content(tmp_path):
    src = tmp_path / "media-src" / "video"
    _write(src / "task1_short.mp4", "video bytes")
    _write(src / "task1_ambient.wav", "music bed")
    _write(src / "sub" / "thumb.jpg", "jpg")
    result = _media(tmp_path)
    assert "MIRROR_RC=0" in result.stdout, result.stdout + result.stderr
    dst = tmp_path / "backups" / "media" / "video"
    assert (dst / "task1_short.mp4").read_text() == "video bytes"
    assert (dst / "task1_ambient.wav").read_text() == "music bed"
    assert (dst / "sub" / "thumb.jpg").read_text() == "jpg"
    assert "OK video: 3 file(s)" in result.stdout


def test_a_second_run_adds_new_files_and_keeps_removed_ones(tmp_path):
    """Deleting a file from the source must not delete the mirror's copy on
    the next run. That is the whole point of having it."""
    src = tmp_path / "media-src" / "video"
    _write(src / "a.mp4", "a")
    assert "MIRROR_RC=0" in _media(tmp_path).stdout
    (src / "a.mp4").unlink()
    _write(src / "b.mp4", "b")
    result = _media(tmp_path, DO_PRUNE="1")
    assert "MIRROR_RC=0" in result.stdout, result.stdout
    dst = tmp_path / "backups" / "media" / "video"
    assert (dst / "a.mp4").exists()
    assert (dst / "b.mp4").exists()


def test_no_media_mounts_fails_loudly(tmp_path):
    (tmp_path / "media-src").mkdir()
    result = _media(tmp_path)
    assert "MIRROR_RC=1" in result.stdout
    assert "no mounts under" in result.stdout


def test_a_copy_that_drops_a_file_is_a_failure(tmp_path):
    """cp exits 0 but a source file did not arrive (the full-disk shape)."""
    src = tmp_path / "media-src" / "video"
    _write(src / "a.mp4", "a")
    fakebin = tmp_path / "fakebin"
    fakebin.mkdir()
    stub = fakebin / "cp"
    stub.write_text("#!/usr/bin/env bash\nexit 0\n")
    stub.chmod(0o755)
    result = _media(tmp_path, extra_path=fakebin)
    assert "MIRROR_RC=1" in result.stdout
    assert "FAIL video: 1 of 1 source file(s) are missing" in result.stdout


def test_a_truncated_copy_is_a_failure(tmp_path):
    src = tmp_path / "media-src" / "video"
    _write(src / "a.mp4", "full length content")
    fakebin = tmp_path / "fakebin"
    fakebin.mkdir()
    stub = fakebin / "cp"
    stub.write_text(
        '#!/usr/bin/env bash\ndst="${@: -1}"\nprintf x > "${dst}a.mp4"\nexit 0\n'
    )
    stub.chmod(0o755)
    result = _media(tmp_path, extra_path=fakebin)
    assert "MIRROR_RC=1" in result.stdout, result.stdout


def test_orphans_are_pruned_only_once_old_and_gone_from_the_source(tmp_path):
    import os
    import time

    src = tmp_path / "media-src" / "video"
    dst = tmp_path / "backups" / "media" / "video"
    _write(src / "live_old.mp4", "still in source")
    _write(dst / "gone_old.mp4", "deleted long ago")
    _write(dst / "gone_recent.mp4", "deleted yesterday")
    old = time.time() - 40 * 86400
    os.utime(src / "live_old.mp4", (old, old))
    os.utime(dst / "gone_old.mp4", (old, old))
    result = _media(tmp_path, DO_PRUNE="1", SETTING_backup_media_orphan_days="30")
    assert "MIRROR_RC=0" in result.stdout, result.stdout + result.stderr
    assert not (dst / "gone_old.mp4").exists()
    assert (dst / "gone_recent.mp4").exists()
    assert (dst / "live_old.mp4").exists()
    assert "pruned 1 file(s)" in result.stdout


def test_a_bad_orphan_setting_prunes_nothing(tmp_path):
    import os
    import time

    src = tmp_path / "media-src" / "video"
    dst = tmp_path / "backups" / "media" / "video"
    _write(src / "a.mp4", "a")
    _write(dst / "gone_old.mp4", "x")
    old = time.time() - 400 * 86400
    os.utime(dst / "gone_old.mp4", (old, old))
    result = _media(tmp_path, DO_PRUNE="1", SETTING_backup_media_orphan_days="soon")
    assert (dst / "gone_old.mp4").exists()
    assert "keeping every mirrored file" in result.stdout


def test_compose_mirrors_the_video_folder_read_only():
    compose = _compose()
    svc = compose["services"]["backup-media"]
    assert svc["environment"]["BACKUP_TIER"] == "media"
    sources = [m for m in svc["volumes"] if ":/media-src/" in m]
    assert any(".poindexter/video:/media-src/video:ro" in m for m in sources)
    assert all(m.endswith(":ro") for m in sources)
    worker_video = [
        m for m in compose["services"]["worker"]["volumes"]
        if isinstance(m, str) and m.endswith(":/home/appuser/.poindexter/video")
    ]
    assert worker_video, "worker no longer mounts the video folder at that path"
    assert worker_video[0].split(":")[0] == sources[0].split(":")[0]
