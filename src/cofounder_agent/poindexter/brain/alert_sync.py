"""
Grafana alert rule sync — DB-driven, no redeploy needed. (GH-28)

Reads ``alert_rules`` rows from Postgres, converts each row to Grafana's
alert-rule provisioning JSON payload, and POSTs/PUTs to the Grafana HTTP
API. Hashed drift detection keeps the loop idempotent — Grafana is only
touched when a rule actually changed, so the sync cost is a single
``SELECT`` in the steady state.

Standalone like the rest of ``brain/`` — stdlib + asyncpg only. No
FastAPI, no prometheus_client, no site_config. Config comes from
``app_settings`` via direct SQL:

* ``grafana_api_base_url`` — Grafana reachable URL
  (default ``http://poindexter-grafana:3000``)
* ``grafana_api_token`` — service-account token. Empty = sync disabled
  with a warning (auth is an operator setup step, not a crash).
* ``grafana_alert_sync_enabled`` — master switch (``"true"``/``"false"``)

Called from ``brain_daemon.run_cycle`` every N cycles (default every 3
cycles = 15 min). Cycle cadence is tunable via
``grafana_alert_sync_interval_cycles``.

Drift detection: we hash ``(promql_query, threshold, duration, severity,
labels_json, annotations_json)`` per rule and cache the hash in
``brain_knowledge`` under entity ``alert_sync``. Only rules whose hash
changed get PUT to the API. A rule we pushed that is now disabled or deleted
has a hash and no enabled row: it is deleted from Grafana, which would
otherwise keep evaluating it and paging.

Error handling: Grafana unreachable is logged at WARNING and skipped —
the brain daemon keeps running. Each rule's sync is independent, so one
bad rule doesn't poison the rest.
"""

from __future__ import annotations

import hashlib
import json
import logging
import urllib.error
import urllib.request
from typing import Any

import asyncpg

from poindexter.brain.secret_reader import read_app_setting

logger = logging.getLogger("brain.alert_sync")

# Folder under which Grafana groups these rules in the UI. Grafana
# generates folder UIDs per-install (operator's UI says "Glad Labs Alerts"
# but the UID is install-specific — sha-like hash, not the title), so a
# hardcoded constant fails on every fresh install. Pulled from
# app_settings.grafana_alert_folder_uid at sync time; default empty means
# "no folder configured — skip the sync with a loud log line", per
# feedback_no_silent_defaults.
#
# Operators set it once at install:
#   1. Create / locate the alerting folder in Grafana UI.
#   2. Copy the UID from the folder's URL (`/dashboards/f/<UID>/...`).
#   3. `poindexter settings set grafana_alert_folder_uid <UID>` (no --secret;
#      this isn't sensitive).
GRAFANA_FOLDER_UID_KEY = "grafana_alert_folder_uid"
GRAFANA_RULE_GROUP = "poindexter-db-alerts"

# Per-rule sync timeout. Grafana is local so responses are fast; 10s is
# generous. Kept small so a hung Grafana doesn't stall the brain cycle.
HTTP_TIMEOUT_SECONDS = 10

# Fail-loud cadence for the "empty token" skip path. Default cycle interval
# is 15 min, so 4 = ~1 h of silent skipping before we escalate. The
# threshold doubles after each fire to avoid spamming the operator while
# the token is genuinely unset. Reset to zero on the first successful
# sync (token present, regardless of Grafana HTTP outcome) so a temporary
# misconfig doesn't permanently mute the alarm.
_empty_token_skips: int = 0
_empty_token_alarm_at: int = 4
_EMPTY_TOKEN_ALARM_MAX: int = 96  # ~24h at 15-min cadence — longest gap between alarms


def _rule_uid(name: str) -> str:
    """Deterministic Grafana rule UID from the rule name.

    Grafana UIDs are alphanumeric + ``-``/``_``, max 40 chars. We hash
    the name so rule renames generate a new UID (and the old UID is
    orphaned in Grafana — operator can clean up manually). Most of the
    time rule names are stable so UIDs are stable too.
    """
    # Identifier derivation, not security: this maps a rule NAME to a stable
    # Grafana UID. usedforsecurity=False says so to the scanners (and to the
    # next reader) — retention_embeddings_collapse.py already annotates its
    # equivalent digest the same way.
    h = hashlib.sha1(name.encode("utf-8"), usedforsecurity=False).hexdigest()
    return f"pdx-{h[:20]}"


def _is_sql_query(query: str) -> bool:
    """Return True if query is SQL (SELECT …) rather than PromQL."""
    return query.strip().upper().startswith("SELECT")


def _hash_rule(row: dict[str, Any]) -> str:
    """Stable hash of the rule's sync-relevant fields.

    Any change to query/threshold/duration/severity/labels/annotations
    invalidates the hash and triggers a sync. Row metadata like
    ``created_at``/``id`` is deliberately excluded — those change without
    changing rule behaviour.
    """
    # Labels/annotations may already be dicts (asyncpg decodes jsonb) or
    # JSON strings (tests pass plain dicts through a MagicMock). Normalise
    # before hashing so the hash is invariant under representation.
    labels = row.get("labels_json") or {}
    annotations = row.get("annotations_json") or {}
    if isinstance(labels, str):
        labels = json.loads(labels)
    if isinstance(annotations, str):
        annotations = json.loads(annotations)

    # sort_keys=True → deterministic across dict insertion orders.
    # datasource_type is included so that fixes to routing logic (SQL vs
    # PromQL, or UID changes) invalidate stale hashes and force a re-sync
    # without needing a DB row edit.
    payload = json.dumps(
        {
            "name": row["name"],
            "promql_query": row["promql_query"],
            "threshold": float(row["threshold"]),
            "duration": row["duration"],
            "severity": row["severity"],
            "labels": labels,
            "annotations": annotations,
            "datasource_type": "sql" if _is_sql_query(row.get("promql_query", "")) else "promql",
        },
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def rule_to_grafana_payload(
    row: dict[str, Any], *, folder_uid: str,
) -> dict[str, Any]:
    """Convert a DB row to Grafana's /api/v1/provisioning/alert-rules
    POST body.

    Schema reference:
    https://grafana.com/docs/grafana/latest/developers/http_api/alerting_provisioning/

    Keys Grafana cares about:
    * ``uid`` — stable UID per rule (we derive from name)
    * ``title`` — display name
    * ``condition`` — letter ref to the query stage that holds the
      boolean outcome. ``C`` for SQL rules (A→reduce→threshold),
      ``B`` for PromQL rules (A→threshold).
    * ``data`` — list of query stages.
    * ``noDataState`` / ``execErrState`` — what Grafana does when the
      query returns no data or errors. We default to ``OK`` so a
      broken query doesn't page the team.
    * ``for`` — duration the rule must stay firing before it alerts.
    * ``labels`` / ``annotations`` — per-rule metadata.

    SQL vs PromQL routing: ``promql_query`` rows that start with SELECT
    are routed to the ``local-brain-db`` PostgreSQL datasource with a
    rawSql model + reduce stage. Everything else is treated as PromQL
    and routed to ``local-prometheus``.
    """
    labels = row.get("labels_json") or {}
    annotations = row.get("annotations_json") or {}
    if isinstance(labels, str):
        labels = json.loads(labels)
    if isinstance(annotations, str):
        annotations = json.loads(annotations)

    # Ensure severity is reflected as a label for Alertmanager routing.
    labels = {**labels, "severity": row["severity"]}

    query = row["promql_query"]
    threshold_params = [float(row["threshold"])]

    if _is_sql_query(query):
        # SQL → local-brain-db with a reduce stage between query and threshold
        # so Grafana can extract a scalar from the table result.
        data = [
            {
                "refId": "A",
                "relativeTimeRange": {"from": 600, "to": 0},
                "datasourceUid": "local-brain-db",
                "model": {
                    "refId": "A",
                    "rawSql": query,
                    "format": "table",
                    "editorMode": "code",
                },
            },
            {
                "refId": "B",
                "relativeTimeRange": {"from": 0, "to": 0},
                "datasourceUid": "__expr__",
                "model": {
                    "refId": "B",
                    "type": "reduce",
                    "expression": "A",
                    "reducer": "last",
                    "settings": {"mode": "dropNN"},
                },
            },
            {
                "refId": "C",
                "relativeTimeRange": {"from": 0, "to": 0},
                "datasourceUid": "__expr__",
                "model": {
                    "refId": "C",
                    "type": "threshold",
                    "expression": "B",
                    "conditions": [
                        {
                            "evaluator": {"type": "gt", "params": threshold_params},
                            "operator": {"type": "and"},
                            "query": {"params": ["B"]},
                            "reducer": {"type": "last", "params": []},
                            "type": "query",
                        }
                    ],
                },
            },
        ]
        condition = "C"
    else:
        # PromQL → local-prometheus, threshold directly on the vector value.
        data = [
            {
                "refId": "A",
                "relativeTimeRange": {"from": 600, "to": 0},
                "datasourceUid": "local-prometheus",
                "model": {
                    "refId": "A",
                    "expr": query,
                    "instant": True,
                },
            },
            {
                "refId": "B",
                "relativeTimeRange": {"from": 0, "to": 0},
                "datasourceUid": "__expr__",
                "model": {
                    "refId": "B",
                    "type": "threshold",
                    "expression": "A",
                    "conditions": [
                        {
                            "evaluator": {"type": "gt", "params": threshold_params},
                            "operator": {"type": "and"},
                            "query": {"params": ["A"]},
                            "reducer": {"type": "last", "params": []},
                            "type": "query",
                        }
                    ],
                },
            },
        ]
        condition = "B"

    return {
        "uid": _rule_uid(row["name"]),
        "title": row["name"],
        "folderUID": folder_uid,
        "ruleGroup": GRAFANA_RULE_GROUP,
        "condition": condition,
        "noDataState": "OK",
        "execErrState": "OK",
        "for": row["duration"],
        "labels": labels,
        "annotations": annotations,
        "data": data,
    }


async def _get_setting(pool, key: str, default: str = "") -> str:
    """Read a string value from app_settings, decrypting if ``is_secret=true``.

    Routes through ``brain.secret_reader.read_app_setting`` so the
    encrypted ``enc:v1:<base64>`` envelope used by
    ``services.plugins.secrets`` gets pgp_sym_decrypt'd transparently.
    The previous direct ``SELECT value`` returned the ciphertext for
    secret rows (notably ``grafana_api_token`` once it was promoted to
    is_secret=true), which then went into the Bearer header verbatim
    and failed every alert sync with "Invalid header value b'Bearer
    enc:v1:...'". One-liner fix; same bug class as the
    operator-overlay CLI token-decryption fix (2026-05-13).
    """
    try:
        return await read_app_setting(pool, key, default=default)
    except Exception as e:
        logger.warning(
            "alert_sync: app_settings read failed for %s (%s) — using default",
            key, e,
        )
        return default


async def _load_rule_hashes(pool) -> dict[str, str]:
    """Fetch the last-synced rule hashes from brain_knowledge.

    Each rule's hash is stored as its own row:
    entity='alert_sync', attribute='hash:<rule_name>', value=<sha256>.
    """
    hashes: dict[str, str] = {}
    try:
        rows = await pool.fetch(
            "SELECT attribute, value FROM brain_knowledge "
            "WHERE entity = 'alert_sync' AND attribute LIKE 'hash:%'"
        )
    except Exception as e:
        logger.debug("alert_sync: hash cache load failed (%s)", e)
        return hashes
    for r in rows:
        name = r["attribute"][len("hash:"):]
        hashes[name] = r["value"]
    return hashes


async def _record_rule_hash(pool, name: str, new_hash: str) -> None:
    """Persist a rule's hash so the next cycle can skip it if unchanged."""
    try:
        await pool.execute(
            """
            INSERT INTO brain_knowledge (entity, attribute, value, confidence, source)
            VALUES ('alert_sync', $1, $2, 1.0, 'brain_alert_sync')
            ON CONFLICT (entity, attribute) DO UPDATE SET
                value = EXCLUDED.value, updated_at = NOW()
            """,
            f"hash:{name}", new_hash,
        )
    except Exception as e:
        # silent-ok: this IS a read-back ledger (see _load_rule_hashes), but
        # the action it gates is an IDEMPOTENT Grafana rule PUT — losing a
        # hash costs one redundant API call next cycle and nothing else, and
        # the next successful write restores the cache. Contrast a ledger
        # gating a non-idempotent action (e.g. sending mail), where a lost
        # row causes a duplicate that reaches a real person.
        logger.debug("alert_sync: hash persist failed for %s (%s)", name, e)


def _http_request(
    method: str,
    url: str,
    token: str,
    body: dict[str, Any] | None = None,
) -> tuple[int, str]:
    """Issue a single HTTP request against Grafana. Returns (status, body).

    Raises ``urllib.error.URLError`` on network failure so the caller can
    distinguish ``Grafana down`` (skip) from ``4xx/5xx`` (log + move on).
    """
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        resp = urllib.request.urlopen(req, timeout=HTTP_TIMEOUT_SECONDS)
        return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        # 4xx/5xx from Grafana — still a reachable server, just rejected
        # our payload. Surface the status so the caller can decide.
        return e.code, (e.read() or b"").decode("utf-8", errors="replace")


async def _push_rule(
    base_url: str, token: str, payload: dict[str, Any]
) -> tuple[bool, str]:
    """PUT a single rule to Grafana, creating it if needed.

    Grafana's provisioning API treats PUT as idempotent upsert when the
    UID is supplied. On 404 (no such rule yet) we POST to create.

    Returns ``(ok, detail)`` where ok=True means 2xx.
    """
    uid = payload["uid"]
    put_url = f"{base_url}/api/v1/provisioning/alert-rules/{uid}"
    try:
        status, body = _http_request("PUT", put_url, token, payload)
    except urllib.error.URLError:
        # Grafana unreachable — bubble up so caller can stop the whole
        # cycle (no point trying the other rules if the server's down).
        raise
    if 200 <= status < 300:
        return True, f"updated (HTTP {status})"
    if status == 404:
        # Rule doesn't exist yet — POST to create.
        post_url = f"{base_url}/api/v1/provisioning/alert-rules"
        status, body = _http_request("POST", post_url, token, payload)
        if 200 <= status < 300:
            return True, f"created (HTTP {status})"
    return False, f"HTTP {status}: {body[:200]}"


async def _retract_rule(pool, base_url: str, token: str, name: str) -> tuple[bool, str]:
    """Delete one pushed rule from Grafana and forget its hash.

    Looks first: Grafana answers a delete it may not do with 403 even when the
    rule is not there, so with a read-only token a rule that was long gone
    failed on every sync.
    """
    url = f"{base_url}/api/v1/provisioning/alert-rules/{_rule_uid(name)}"
    status, body = _http_request("GET", url, token)
    if status != 404:
        status, body = _http_request("DELETE", url, token)
    if status in (401, 403):
        return False, (
            f"HTTP {status}: Grafana still runs this rule and grafana_api_token "
            "may not delete it (the service account needs the Editor role)"
        )
    if not (200 <= status < 300 or status == 404):
        return False, f"HTTP {status}: {body[:200]}"
    await pool.execute(
        "DELETE FROM brain_knowledge WHERE entity = 'alert_sync' AND attribute = $1",
        f"hash:{name}",
    )
    return True, f"removed (HTTP {status})"


async def sync_alert_rules(
    pool, *, base_url: str | None = None, force: bool = False,
) -> dict[str, Any]:
    """Read DB rules, compare to cached hashes, push changes to Grafana.

    ``base_url`` overrides ``grafana_api_base_url`` (the CLI runs on the host,
    where the container name does not resolve). ``force`` pushes unchanged
    rules too, for a Grafana that lost its own database.

    Top-level entrypoint called by ``brain_daemon.run_cycle``. Returns a
    summary dict the caller can log or emit to ``brain_decisions``.

    Never raises: a failing sync is logged + reflected in the summary
    but never takes down the brain daemon.
    """
    summary: dict[str, Any] = {
        "enabled": False,
        "rules_total": 0,
        "rules_synced": 0,
        "rules_unchanged": 0,
        "rules_removed": 0,
        "rules_failed": 0,
        "error": None,
    }

    enabled = (await _get_setting(pool, "grafana_alert_sync_enabled", "true")).lower()
    if enabled != "true":
        summary["error"] = "disabled via grafana_alert_sync_enabled"
        logger.debug("alert_sync: disabled via app_settings — skipping")
        return summary

    global _empty_token_skips, _empty_token_alarm_at  # noqa: PLW0603

    token = await _get_setting(pool, "grafana_api_token", "")
    if not token:
        _empty_token_skips += 1
        summary["error"] = "grafana_api_token not set"
        summary["empty_token_skip_count"] = _empty_token_skips
        logger.warning(
            "alert_sync: grafana_api_token is empty — set it via "
            "app_settings to enable Grafana push. Skipping this cycle "
            "(consecutive skips: %d).",
            _empty_token_skips,
        )
        if _empty_token_skips >= _empty_token_alarm_at:
            await _fire_empty_token_alarm(pool, _empty_token_skips)
            # Exponential back-off: the next alarm comes 4, 8, 16, ...
            # cycles later, never more than _EMPTY_TOKEN_ALARM_MAX cycles
            # (~24 h) apart. The cap bounds the GAP. It used to cap the
            # threshold itself, so from cycle 96 on every cycle met it and
            # the alarm fired every 15 min.
            _empty_token_alarm_at = min(
                _empty_token_alarm_at * 2,
                _empty_token_alarm_at + _EMPTY_TOKEN_ALARM_MAX,
            )
        return summary

    # Token present — reset the skip counter so a temporary misconfig
    # doesn't permanently mute the alarm. An empty token is a config
    # problem; an unreachable Grafana is a runtime problem with its
    # own alerting downstream.
    if _empty_token_skips:
        _empty_token_skips = 0
        _empty_token_alarm_at = 4

    base_url = (base_url or await _get_setting(
        pool, "grafana_api_base_url", "http://poindexter-grafana:3000"
    )).rstrip("/")

    folder_uid = (await _get_setting(pool, GRAFANA_FOLDER_UID_KEY, "")).strip()
    if not folder_uid:
        summary["error"] = (
            f"{GRAFANA_FOLDER_UID_KEY} not set — set it to the Grafana "
            "folder UID under which alert rules should appear "
            f"(`poindexter settings set {GRAFANA_FOLDER_UID_KEY} <uid>`)"
        )
        logger.warning(
            "alert_sync: %s is empty — alert push needs a folder UID. "
            "Skipping cycle.", GRAFANA_FOLDER_UID_KEY,
        )
        return summary

    summary["enabled"] = True

    try:
        rows = await pool.fetch(
            "SELECT name, promql_query, threshold, duration, severity, "
            "enabled, labels_json, annotations_json "
            "FROM alert_rules WHERE enabled = TRUE ORDER BY name"
        )
    except asyncpg.exceptions.UndefinedTableError:
        summary["error"] = "alert_rules table missing — run migrations"
        logger.warning(
            "alert_sync: alert_rules table not present — run migrations. Skipping."
        )
        return summary
    except Exception as e:
        summary["error"] = f"db read failed: {e}"
        logger.error("alert_sync: failed to read alert_rules: %s", e, exc_info=True)
        return summary

    summary["rules_total"] = len(rows)
    cached_hashes = await _load_rule_hashes(pool)

    for name in sorted(cached_hashes.keys() - {r["name"] for r in rows}):
        try:
            ok, detail = await _retract_rule(pool, base_url, token, name)
        except urllib.error.URLError as e:
            summary["error"] = f"grafana unreachable: {e.reason}"
            summary["rules_failed"] += 1
            logger.warning(
                "alert_sync: Grafana unreachable at %s (%s) — skipping this cycle",
                base_url, e.reason,
            )
            return summary
        except Exception as e:  # noqa: BLE001 — one rule must not stop the sync; retried next cycle
            ok, detail = False, f"{type(e).__name__}: {e}"
        summary["rules_removed" if ok else "rules_failed"] += 1
        logger.log(logging.INFO if ok else logging.WARNING, "alert_sync: %s — %s", name, detail)

    if not rows:
        logger.info("alert_sync: no enabled alert_rules — nothing to push")
        return summary


    for row in rows:
        # asyncpg Record → dict so _hash_rule / rule_to_grafana_payload
        # can use mapping access without isinstance branches.
        r = dict(row)
        name = r["name"]
        new_hash = _hash_rule(r)
        if not force and cached_hashes.get(name) == new_hash:
            summary["rules_unchanged"] += 1
            logger.debug("alert_sync: %s unchanged (hash %s)", name, new_hash[:8])
            continue

        payload = rule_to_grafana_payload(r, folder_uid=folder_uid)
        try:
            ok, detail = await _push_rule(base_url, token, payload)
        except urllib.error.URLError as e:
            # Grafana unreachable — stop pushing further rules this cycle.
            # The next cycle will retry. No crash.
            summary["error"] = f"grafana unreachable: {e.reason}"
            summary["rules_failed"] += 1
            logger.warning(
                "alert_sync: Grafana unreachable at %s (%s) — skipping remaining rules",
                base_url, e.reason,
            )
            return summary
        except Exception as e:  # pragma: no cover — defensive
            summary["rules_failed"] += 1
            logger.warning("alert_sync: rule %s failed unexpectedly: %s", name, e)
            continue

        if ok:
            summary["rules_synced"] += 1
            logger.info("alert_sync: pushed %s — %s", name, detail)
            await _record_rule_hash(pool, name, new_hash)
        else:
            summary["rules_failed"] += 1
            logger.warning("alert_sync: rule %s push failed: %s", name, detail)

    logger.info(
        "alert_sync: cycle complete — %d total, %d synced, %d unchanged, %d failed",
        summary["rules_total"], summary["rules_synced"],
        summary["rules_unchanged"], summary["rules_failed"],
    )
    return summary


async def _fire_empty_token_alarm(pool: Any, skip_count: int) -> None:
    """Tell the operator that the Grafana sync has been silently no-oping.

    This goes to Discord #ops (``brain_daemon.notify_discord_ops``), not
    Telegram. It is a config gap that needs attention, not an outage: rules
    already in Grafana keep evaluating, and only edits since the token went
    empty are unapplied. The blind branch-drift canary is routed to Discord
    the same way (#4051).

    Lazy-imports the sender to avoid the circular import a top-level dep
    would create (brain_daemon imports alert_sync inside
    ``_maybe_sync_grafana_alerts``). Failures are swallowed: a missing
    sender shouldn't crash the sync cycle.
    """
    minutes = skip_count * 15  # default cycle cadence = 15 min
    body = (
        "[brain.alert_sync] grafana_api_token has been empty for "
        f"{skip_count} cycle(s) (~{minutes} min). DB-driven alert rules "
        "are NOT being pushed to Grafana — any rule edits since the "
        "token went empty are unapplied. Fix: set app_settings."
        "grafana_api_token to a Grafana service-account token with "
        "alerting write scope."
    )
    try:
        from poindexter.brain.brain_daemon import (
            notify_discord_ops,  # type: ignore[import-not-found]
        )
    except ImportError:
        logger.warning(
            "alert_sync: cannot import brain_daemon.notify_discord_ops — "
            "empty-token alarm logged but not sent (skip_count=%d)",
            skip_count,
        )
        return
    try:
        await notify_discord_ops(body, pool=pool)
    except Exception as e:  # noqa: BLE001 — never let alarm crash the sync
        logger.warning("alert_sync: Grafana-sync alarm send failed: %s", e)
