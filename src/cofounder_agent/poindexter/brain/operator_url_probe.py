"""Operator URL probe — flag operator-facing URLs/IPs that have drifted or gone dark.

Closes GitHub Glad-Labs/poindexter#214.

The brain daemon already monitors *services* (FastAPI, Ollama, Postgres). What it
historically did NOT monitor is the *surfaces* operators actually click on —
Grafana dashboard links pointing at internal Tailscale IPs, app_setting URLs that
got renamed but never updated in the dashboards, public storefront URLs that
404'd because of a routing change. This probe walks every operator-facing surface
the system knows about and pings them. Anything that doesn't respond gets a
``notify_operator()`` call with the surface name + recommended fix.

Surfaces inspected each cycle:

1. **Dashboard links** — every `infrastructure/grafana/dashboards/*.json`. We pull
   URLs from dashboard-level ``links``, panel-level ``links`` AND
   ``fieldConfig.defaults.links`` (data-link templates).
2. **system_devices.tailscale_ip** — compared against the live ``tailscale
   status --json`` output. Drift between DB and Tailscale is the exact bug class
   that triggered #214.
3. **app_settings keys ending in ``_url``** — ``site_url``, ``storefront_url``,
   ``oauth_issuer_url`` and friends. These are what the Grafana templates
   substitute in. A key whose ``app_settings.owner`` names another probe
   (``probe_*`` -- the worker's seeder copies it from the settings registry) is
   that probe's TARGET, not a surface an operator clicks — ``wan_ip_probe_url`` is the egress-IP echo
   the WAN probe fetches, ``cloudflare_beacon_url`` the POST-only beacon the
   beacon probe pings — so it is skipped here and gets its own probe's verdict.
   Earned 2026-09-12: ipify answers HEAD with 520 and GET with 200, so this
   probe paged "operator surface unreachable" ~95 times a day for ten days
   while the WAN probe, which GETs it, was fine.
4. **Internal compose URLs** — ``prefect_api_url``, ``grafana_url``, ``loki_url``
   and similar app_settings keys (matched by a curated list, not just suffix,
   because some don't end in ``_url``).

Concurrency cap: ~10 in-flight HTTP probes via an ``asyncio.Semaphore`` — short
connect/read timeouts so a single dead URL can't stall the cycle. We never run
more than once per surface per cycle, and we cap operator notifications at 1 per
surface per cycle to avoid blasting Telegram when (e.g.) the whole observability
stack is down at the same time.

Tailnet names (MagicDNS, ``*.ts.net``) are resolved through the tailnet's own
resolver (``operator_url_probe_tailnet_resolver``, Tailscale's 100.100.100.100)
rather than the container's public DNS, which answers them with the Funnel
ingress. A MagicDNS link is therefore probed at the address the operator's
phone reaches, and never has to be muted to stop false pages (the mute on
``preview_base_url`` hid a dead link for months; see
``docs/architecture/preview-links.md``).

Standalone module: depends on stdlib, ``httpx`` and (for tailnet names only)
``dnspython``, all brain-image deps. The brain image ships only
``poindexter/brain/``; ``scripts/ci/brain_import_isolation_lint.py`` keeps
worker imports out of here.
``tailscale`` CLI is optional; if it's missing we skip drift detection without
failing the probe.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import subprocess
import time
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

try:  # pragma: no cover — only fails when the dep is uninstalled
    import httpx
except ImportError:  # pragma: no cover
    httpx = None  # type: ignore[assignment]

# Module-level import so monkey-patching `brain.docker_utils.IN_DOCKER`
# in tests reaches the function. Importing inside the function would
# re-resolve through the import system each call, but pytest patches
# the package-qualified module — having the reference here pinned to
# the same module makes the test deterministic across local + CI.
from poindexter.brain.compose_drift_probe import _read_game_mode_parked
from poindexter.brain.docker_utils import (
    IN_DOCKER as _IN_DOCKER,  # noqa: F401 -- re-exported so tests can patch it here
)
from poindexter.brain.docker_utils import (
    localize_url as _localize_url_impl,
)
from poindexter.brain.operator_notifier import notify_operator


def _localize(url: str) -> str:
    """Adapter so tests can monkey-patch this module's `_localize`
    without caring which import path the probe used internally."""
    return _localize_url_impl(url)


logger = logging.getLogger("brain.operator_url_probe")


def _is_probe_owned(owner: object) -> bool:
    """True when ``app_settings.owner`` says another probe owns the key.

    ``owner`` is the column the worker's seeder keeps in step with the settings
    registry (``settings_defaults.METADATA``); the brain reads it from the DB and
    never imports the registry -- the brain image ships only ``poindexter/brain/``,
    so a registry import here is a silent no-op in production (stack #3673's
    first cut proved it). Such a URL is that probe's target (the WAN egress-IP
    echo, the page-views beacon), not an operator surface; probing it here
    duplicates the owner's check with a request shape the target may not accept.
    """
    return str(owner or "").startswith("probe_")

# ---------------------------------------------------------------------------
# Tunables
# ---------------------------------------------------------------------------

# Per-request timeouts — kept short so one dead URL doesn't stall the probe.
# Connect 3s + read 5s is well above the median for any service we monitor.
HTTP_CONNECT_TIMEOUT_S = 3.0
HTTP_READ_TIMEOUT_S = 5.0

# Cap concurrent in-flight probes so we don't hammer the network when many
# dashboards reference the same backend.
DEFAULT_CONCURRENCY = 10

# Curated list of internal-compose URL keys. These don't all end in ``_url`` —
# some are bare hostnames or include explicit ports. The probe checks both
# this set AND any app_setting key matching ``*_url`` so new keys get probed
# automatically. Order doesn't matter; duplicates are deduped on lookup.
INTERNAL_COMPOSE_URL_KEYS: tuple[str, ...] = (
    "prefect_api_url",
    "grafana_url",
    "loki_url",
    "tempo_url",
    "prometheus_url",
    "ollama_base_url",
    "ollama_url",
    "internal_api_base_url",
    "api_base_url",
    "openclaw_gateway_url",
    "image_gen_server_url",
)

# A surface pages when it STOPS answering, not when it never has. On a fresh
# install the brain starts first (the worker waits for it to be healthy), so
# its first run probed a stack still booting, and every optional service
# with a seeded URL (ComfyUI, RIFE, Postiz, GlitchTip, Loki...) was probed
# whether or not it was installed: 19 pages on a clean quick-start run
# (2026-10-12). Each surface's last good answer is kept in brain_knowledge;
# one that has never answered is logged and listed, not paged, unless
# ``operator_url_probe_page_never_reachable`` is on. If that state can't be
# read, every failure pages, as before.
SEEN_SOURCE = "operator_url_probe"
SEEN_ATTRIBUTE = "last_ok_at"
SEEN_ENTITY_PREFIX = "probe.operator_url."
# A surface that keeps answering re-stamps at most this often.
SEEN_REFRESH_SECONDS = 3600.0


async def _load_seen(pool) -> dict[str, float] | None:
    """``{surface: last_ok epoch}``, or None when the state can't be read."""
    try:
        rows = await pool.fetch(
            "SELECT entity, value FROM brain_knowledge WHERE source = $1 AND attribute = $2",
            SEEN_SOURCE, SEEN_ATTRIBUTE,
        )
    except Exception as exc:
        logger.warning("[OPERATOR_URL_PROBE] seen-state read failed; paging every failure: %s", exc)
        return None
    seen: dict[str, float] = {}
    for row in rows:
        try:
            entity = str(row["entity"] or "")
            if entity.startswith(SEEN_ENTITY_PREFIX):
                seen[entity[len(SEEN_ENTITY_PREFIX):]] = datetime.fromisoformat(str(row["value"])).timestamp()
        except (KeyError, TypeError, ValueError):
            continue  # an unreadable row counts as never seen
    return seen


async def _record_seen(pool, surfaces: list[str], seen: dict[str, float] | None) -> None:
    """Stamp surfaces that answered; skip ones stamped within the refresh window."""
    now = time.time()
    due = [s for s in surfaces if seen is None or now - seen.get(s, 0.0) >= SEEN_REFRESH_SECONDS]
    if not due:
        return
    stamp = datetime.now(UTC).isoformat()
    try:
        await pool.executemany(
            """
            INSERT INTO brain_knowledge (entity, attribute, value, source)
            VALUES ($1, $2, $3, $4)
            ON CONFLICT (entity, attribute)
            DO UPDATE SET value = EXCLUDED.value, source = EXCLUDED.source, updated_at = NOW()
            """,
            [(SEEN_ENTITY_PREFIX + s, SEEN_ATTRIBUTE, stamp, SEEN_SOURCE) for s in due],
        )
    except Exception as exc:
        logger.warning("[OPERATOR_URL_PROBE] seen-state write failed (retried next run): %s", exc)


# A surface that worked pages after this many failed runs in a row, not on the
# first: a deploy restarts the worker for about a minute, and a 15-minute probe
# that landed in that minute paged api_base_url / api_url / preview_base_url 23
# times in the 14 days to 2026-10-19. Two runs is a surface down for more than
# one probe interval. The count lives beside last_ok_at so a brain restart
# (deploys restart the brain too) doesn't reset it.
STREAK_ATTRIBUTE = "consecutive_failures"
ALERT_AFTER_KEY = "operator_url_probe_alert_after_failures"
DEFAULT_ALERT_AFTER = 2


async def _load_streaks(pool) -> dict[str, int] | None:
    """``{surface: consecutive failed runs}``, or None when unreadable."""
    try:
        rows = await pool.fetch(
            "SELECT entity, value FROM brain_knowledge WHERE source = $1 AND attribute = $2",
            SEEN_SOURCE, STREAK_ATTRIBUTE,
        )
    except Exception as exc:
        logger.warning("[OPERATOR_URL_PROBE] failure counts unreadable; paging on first failure: %s", exc)
        return None
    streaks: dict[str, int] = {}
    for row in rows:
        try:
            entity = str(row["entity"] or "")
            if entity.startswith(SEEN_ENTITY_PREFIX):
                streaks[entity[len(SEEN_ENTITY_PREFIX):]] = int(row["value"])
        except (KeyError, TypeError, ValueError):
            continue
    return streaks


async def _save_streaks(pool, changed: dict[str, int]) -> None:
    if not changed:
        return
    try:
        await pool.executemany(
            """
            INSERT INTO brain_knowledge (entity, attribute, value, source)
            VALUES ($1, $2, $3, $4)
            ON CONFLICT (entity, attribute)
            DO UPDATE SET value = EXCLUDED.value, source = EXCLUDED.source, updated_at = NOW()
            """,
            [(SEEN_ENTITY_PREFIX + s, STREAK_ATTRIBUTE, str(n), SEEN_SOURCE) for s, n in changed.items()],
        )
    except Exception as exc:
        logger.warning("[OPERATOR_URL_PROBE] failure-count write failed (retried next run): %s", exc)


async def _alert_after(pool) -> int:
    try:
        raw = await pool.fetchval("SELECT value FROM app_settings WHERE key = $1", ALERT_AFTER_KEY)
    except Exception as exc:
        logger.warning("[OPERATOR_URL_PROBE] %s unreadable (%s); using %d",
                       ALERT_AFTER_KEY, exc, DEFAULT_ALERT_AFTER)
        return DEFAULT_ALERT_AFTER
    try:
        return max(1, int(raw)) if raw not in (None, "") else DEFAULT_ALERT_AFTER
    except (TypeError, ValueError):
        return DEFAULT_ALERT_AFTER


async def _page_never_reachable(pool) -> bool:
    try:
        raw = await pool.fetchval(
            "SELECT value FROM app_settings WHERE key = $1",
            "operator_url_probe_page_never_reachable",
        )
    except Exception as exc:
        logger.warning(
            "[OPERATOR_URL_PROBE] operator_url_probe_page_never_reachable unreadable (%s); "
            "not paging never-reachable surfaces", exc,
        )
        return False
    return str(raw or "").strip().lower() in ("1", "true", "yes", "on")


# Suffix that triggers automatic probing for any app_settings key. Matches
# the convention used throughout the codebase (site_url, storefront_url,
# oauth_issuer_url, ...).
URL_KEY_SUFFIX = "_url"

# The deploy clone's mount inside the brain container (both compose files).
_DEPLOY_MOUNT = Path("/host-deploy")

# The token dashboards ship with where a link needs the operator's host; the
# Grafana entrypoint fills it in. Same token as
# ``health_probes.DASHBOARD_HOST_PLACEHOLDER`` (a test holds them together).
_DASHBOARD_HOST_PLACEHOLDER = "__POINDEXTER_SERVICE_HOST__"


def _find_dashboards_dir() -> Path | None:
    """``infrastructure/grafana/dashboards``, or None when this process has none.

    Walks up from this file (a host checkout), then tries the deploy clone. The
    brain image holds only ``/app/poindexter/brain``, so in the container only
    the clone has the boards. Until 2026-12-24 the clone was not tried: every
    production run checked 0 dashboard links and logged one warning.
    """
    for parent in (*Path(__file__).resolve().parents, _DEPLOY_MOUNT):
        candidate = parent / "infrastructure" / "grafana" / "dashboards"
        if candidate.is_dir():
            return candidate
    return None


# Probe schedule: every 15 minutes per #214's "every ~15 min" guidance.
PROBE_INTERVAL_SECONDS = 15 * 60

# Identifying UA so probes show up clearly in any reverse-proxy logs and
# don't get tarpitted by Cloudflare's bot fight mode.
_USER_AGENT = "Poindexter-OperatorURLProbe/1.0 (+https://www.gladlabs.io)"

# Module-level state — track last run + per-surface notify-once accounting.
_last_run_ts: float = 0.0


# ---------------------------------------------------------------------------
# Dashboard link extraction
# ---------------------------------------------------------------------------


def _walk_panel_links(panel: dict[str, Any]) -> Iterable[tuple[str, str]]:
    """Yield (title, url) pairs from a single panel's link configuration.

    Grafana stores links in TWO places per panel:

    * ``panel["links"]`` — top-of-panel quick-jump links
    * ``panel["fieldConfig"]["defaults"]["links"]`` — per-data-point drill-down
      links (used in stat panels, heatmaps, etc.)

    We extract from both. Templating placeholders (``${var}``) are left as-is
    — the probe will skip them rather than try to substitute, so a templated
    URL won't generate a false positive.
    """
    title = panel.get("title") or "(untitled panel)"
    for link in panel.get("links") or []:
        url = (link or {}).get("url")
        if url:
            yield (f"{title} :: {link.get('title') or 'link'}", url)
    field_config = panel.get("fieldConfig") or {}
    defaults = field_config.get("defaults") or {}
    for link in defaults.get("links") or []:
        url = (link or {}).get("url")
        if url:
            yield (f"{title} :: data-link {link.get('title') or ''}".rstrip(), url)
    # Recurse into nested rows (Grafana puts panels inside row.panels)
    for nested in panel.get("panels") or []:
        if isinstance(nested, dict):
            yield from _walk_panel_links(nested)


def extract_dashboard_links(dashboards_dir: Path) -> list[dict[str, str]]:
    """Walk every dashboard JSON file and return [{dashboard, surface, url}, ...].

    A "surface" is the operator-readable identifier of where the URL appears,
    e.g. ``"Mission Control :: Prefect UI"``. Skips templated URLs (containing
    ``${``) so we don't probe ``http://${ip}:4200`` and report it as broken,
    and links within Grafana (``/d/<uid>``, ``/explore``): Grafana answers those
    with its sign-in page whether or not the board exists, so a unit test checks
    them against the repo's boards instead.

    The host placeholder becomes ``localhost``, then the address this process
    reaches the host on: the check is whether the service behind the link
    answers. ``health_probes.probe_grafana_dashboard_links`` checks that Grafana
    serves the boards with the placeholder filled in.
    """
    if not dashboards_dir.exists():
        logger.warning(
            "[OPERATOR_URL_PROBE] Dashboards dir not found: %s", dashboards_dir
        )
        return []

    found: list[dict[str, str]] = []
    for path in sorted(dashboards_dir.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning(
                "[OPERATOR_URL_PROBE] Could not parse %s: %s", path.name, exc
            )
            continue

        dashboard_title = data.get("title") or path.stem

        # Dashboard-level links
        for link in data.get("links") or []:
            url = (link or {}).get("url")
            if not url:
                continue
            found.append({
                "dashboard": dashboard_title,
                "surface": f"{dashboard_title} :: {link.get('title') or 'link'}",
                "url": url,
            })

        # Panel-level links + field-config data links
        for panel in data.get("panels") or []:
            if not isinstance(panel, dict):
                continue
            for surface_suffix, url in _walk_panel_links(panel):
                found.append({
                    "dashboard": dashboard_title,
                    "surface": f"{dashboard_title} :: {surface_suffix}",
                    "url": url,
                })

    # Drop templated URLs — we can't resolve ${var} without dashboard context,
    # and probing the literal would generate noisy false positives.
    deduped: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for item in found:
        if "${" in item["url"] or "$__" in item["url"] or item["url"].startswith("/"):
            continue
        item["url"] = _localize(item["url"].replace(_DASHBOARD_HOST_PLACEHOLDER, "localhost"))
        key = (item["surface"], item["url"])
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    return deduped


# ---------------------------------------------------------------------------
# Tailscale drift detection
# ---------------------------------------------------------------------------


def _run_tailscale_status() -> dict[str, str] | None:
    """Run ``tailscale status --json`` and return ``{hostname: tailscale_ip}``.

    Returns ``None`` if the CLI isn't available or the command fails — drift
    detection is best-effort. We never crash the probe on a missing tailscale
    install.
    """
    try:
        kwargs: dict[str, Any] = {"capture_output": True, "text": True, "timeout": 10}
        if os.name == "nt":
            kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
        result = subprocess.run(["tailscale", "status", "--json"], **kwargs)
    except FileNotFoundError:
        logger.info("[OPERATOR_URL_PROBE] tailscale CLI not on PATH — skipping drift detection")
        return None
    except subprocess.TimeoutExpired:
        logger.warning("[OPERATOR_URL_PROBE] tailscale status timed out")
        return None
    except Exception as exc:
        logger.warning("[OPERATOR_URL_PROBE] tailscale status failed: %s", exc)
        return None

    if result.returncode != 0:
        logger.warning(
            "[OPERATOR_URL_PROBE] tailscale status returned %d: %s",
            result.returncode, (result.stderr or "")[:200],
        )
        return None

    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        logger.warning("[OPERATOR_URL_PROBE] tailscale status JSON parse failed: %s", exc)
        return None

    name_to_ip: dict[str, str] = {}

    # The local node lives at data["Self"], peers at data["Peer"][nodekey].
    # Both expose ``HostName`` (short) and ``DNSName`` (FQDN) plus a
    # ``TailscaleIPs`` list whose first entry is the v4 address.
    def _add(node: dict[str, Any]) -> None:
        ips = node.get("TailscaleIPs") or []
        if not ips:
            return
        v4 = next((ip for ip in ips if ":" not in ip), ips[0])
        for label_key in ("HostName", "DNSName"):
            label = node.get(label_key)
            if label:
                # Strip the trailing dot Tailscale appends to MagicDNS names.
                name_to_ip.setdefault(label.split(".")[0].lower(), v4)

    self_node = data.get("Self")
    if isinstance(self_node, dict):
        _add(self_node)
    for peer in (data.get("Peer") or {}).values():
        if isinstance(peer, dict):
            _add(peer)
    return name_to_ip


async def detect_tailscale_drift(pool) -> list[dict[str, str]]:
    """Return list of system_devices rows whose tailscale_ip drifted.

    Each row: ``{"surface", "name", "db_ip", "live_ip", "fix"}``. Empty list
    when there's no drift, when tailscale isn't installed, or when the
    system_devices table doesn't exist (fresh install).
    """
    live = await asyncio.to_thread(_run_tailscale_status)
    if live is None:
        return []

    try:
        rows = await pool.fetch("SELECT name, tailscale_ip FROM system_devices")
    except Exception as exc:
        # Table may not exist on a fresh install — log + bail.
        if "does not exist" in str(exc):
            logger.info("[OPERATOR_URL_PROBE] system_devices table missing — skipping drift")
            return []
        logger.warning("[OPERATOR_URL_PROBE] system_devices read failed: %s", exc)
        return []

    drift: list[dict[str, str]] = []
    for row in rows:
        name = (row["name"] or "").lower()
        db_ip = row["tailscale_ip"]
        live_ip = live.get(name)
        if live_ip and db_ip and live_ip != db_ip:
            drift.append({
                "surface": f"system_devices.{name}",
                "name": name,
                "db_ip": db_ip,
                "live_ip": live_ip,
                "fix": (
                    f"UPDATE system_devices SET tailscale_ip = '{live_ip}', "  # nosec B608 - never executed as SQL; advisory text only, rendered into an operator notification by _format_drift_detail
                    f"updated_at = NOW() WHERE name = '{name}';"
                ),
            })
    return drift


# ---------------------------------------------------------------------------
# app_settings URL collection
# ---------------------------------------------------------------------------


async def collect_app_setting_urls(
    pool, *, override_keys: frozenset[str] = frozenset()
) -> list[dict[str, str]]:
    """Return ``[{surface, key, url}, ...]`` for every probable URL in app_settings.

    "Probable URL" = the key ends in ``_url`` OR it's in
    ``INTERNAL_COMPOSE_URL_KEYS``, AND the value is an http/https URL.

    Skips:
      * Empty strings + values without ``://`` (misconfigured rows).
      * Non-HTTP schemes — postgresql://, redis://, ws://, amqp://, etc.
        These are valid URIs but HEAD/GET can't probe them and they'd
        fail every cycle.
      * Keys named in ``operator_url_probe_skip_keys`` (comma-separated
        app_setting). Operator-controlled mute list for surfaces like
        social profiles that are bot-protected and return 403.
      * Keys another probe owns per ``app_settings.owner`` (``probe_*``) —
        probe targets, not operator surfaces; see ``_is_probe_owned``. Read
        from the DB on purpose: the brain image has no settings registry. An explicit operator override for such a key
        (``override_keys``, from ``operator_url_probe_target_overrides``)
        wins: the key stays a target so the override keeps applying, also to
        a dashboard link that shadows the same URL.

    Localhost / 127.0.0.1 URLs are rewritten via ``localize_url()`` so
    URLs that work from the host become reachable from inside the brain
    container too.
    """
    try:
        rows = await pool.fetch(
            "SELECT key, value, owner FROM app_settings"
            " WHERE value IS NOT NULL AND value <> ''"
        )
    except Exception as exc:
        logger.warning("[OPERATOR_URL_PROBE] app_settings read failed: %s", exc)
        return []

    # Operator skip-list. Comma-separated, whitespace-tolerant. Empty
    # default keeps the probe behavior fully discoverable — operator
    # explicitly opts in to muting individual keys.
    try:
        skip_raw = await pool.fetchval(
            "SELECT value FROM app_settings WHERE key = $1",
            "operator_url_probe_skip_keys",
        )
    except Exception:
        skip_raw = None
    skip_keys: set[str] = {
        s.strip() for s in (skip_raw or "").split(",") if s.strip()
    }

    explicit = set(INTERNAL_COMPOSE_URL_KEYS)
    out: list[dict[str, str]] = []
    seen_urls: set[tuple[str, str]] = set()
    for row in rows:
        key = row["key"]
        if key in skip_keys:
            continue
        if _is_probe_owned(row.get("owner")) and key not in override_keys:
            continue
            continue
        if not (key.endswith(URL_KEY_SUFFIX) or key in explicit):
            continue
        value = (row["value"] or "").strip()
        # Has to look like a URL to be probable; bare hostnames aren't
        # something HEAD/GET can hit reliably.
        if "://" not in value:
            continue
        # Only http/https are HEAD/GET-probable. Database, message-broker,
        # and websocket URIs are valid but unreachable via this probe.
        scheme = value.split("://", 1)[0].lower()
        if scheme not in ("http", "https"):
            continue
        # Translate host-side URLs (localhost, 127.0.0.1) into the
        # container-reachable host.docker.internal equivalent. No-op when
        # the brain runs on the host (IN_DOCKER not set).
        value = _localize(value)
        dedup_key = (key, value)
        if dedup_key in seen_urls:
            continue
        seen_urls.add(dedup_key)
        out.append({
            "surface": f"app_settings.{key}",
            "key": key,
            "url": value,
        })
    return out


# ---------------------------------------------------------------------------
# Tailnet (MagicDNS) names
# ---------------------------------------------------------------------------

# The operator's own links (``preview_base_url``, a MagicDNS
# ``operator_service_host``) use tailnet names that only the tailnet's resolver
# answers. This container resolves with public DNS (compose pins 1.1.1.1 /
# 8.8.8.8), where a ``*.ts.net`` name lands on the Tailscale Funnel ingress and
# a port like :8002 is unreachable, so such a link failed every probe. Muting
# it in ``operator_url_probe_skip_keys`` was the only way to stop the pages,
# and a mute is blind: the one on ``preview_base_url`` hid a dead link for
# about ten weeks (found 2026-09-28). A host that
# matches a tailnet suffix is resolved through the tailnet's resolver instead,
# and probed at the address the operator's phone reaches. Both knobs are
# app_settings; these are the fallbacks when the rows are absent.
DEFAULT_TAILNET_RESOLVER = "100.100.100.100"
DEFAULT_TAILNET_SUFFIXES: tuple[str, ...] = (".ts.net",)
TAILNET_DNS_TIMEOUT_S = 3.0


@dataclass(frozen=True)
class TailnetDNS:
    """Which hosts resolve through the tailnet, and the resolver that answers them."""

    resolver: str
    suffixes: tuple[str, ...]

    def covers(self, host: str | None) -> bool:
        name = (host or "").strip().lower().rstrip(".")
        return bool(self.resolver and name) and any(
            name.endswith(suffix) for suffix in self.suffixes
        )


class TailnetResolveError(RuntimeError):
    """A tailnet name did not resolve; ``str()`` names the host and resolver."""


def _parse_suffixes(raw: str | None) -> tuple[str, ...]:
    """CSV of DNS suffixes, each normalized to lower case with a leading dot."""
    out: list[str] = []
    for part in (raw or "").split(","):
        part = part.strip().lower().rstrip(".")
        if not part:
            continue
        out.append(part if part.startswith(".") else f".{part}")
    return tuple(out)


async def _load_tailnet_dns(pool) -> TailnetDNS:
    """Read ``operator_url_probe_tailnet_resolver`` / ``_tailnet_suffixes``.

    Missing rows use the defaults above. An EMPTY resolver turns tailnet
    resolution off, so every host resolves publicly again. A DB error also
    uses the defaults and logs a WARNING; the probe still runs.
    """
    values: dict[str, str | None] = {}
    for key in ("operator_url_probe_tailnet_resolver", "operator_url_probe_tailnet_suffixes"):
        try:
            values[key] = await pool.fetchval(
                "SELECT value FROM app_settings WHERE key = $1", key,
            )
        except Exception as exc:
            logger.warning(
                "[OPERATOR_URL_PROBE] %s read failed (%s); using the default", key, exc,
            )
            values[key] = None
    resolver_raw = values["operator_url_probe_tailnet_resolver"]
    resolver = (
        DEFAULT_TAILNET_RESOLVER if resolver_raw is None else str(resolver_raw).strip()
    )
    suffixes_raw = values["operator_url_probe_tailnet_suffixes"]
    suffixes = (
        DEFAULT_TAILNET_SUFFIXES if suffixes_raw is None else _parse_suffixes(str(suffixes_raw))
    )
    return TailnetDNS(resolver=resolver, suffixes=suffixes)


async def _resolve_tailnet_host(host: str, resolver: str) -> str:
    """IPv4 address of ``host`` according to the tailnet resolver ``resolver``.

    Raises :class:`TailnetResolveError` naming the host, the resolver and the
    cause. ``dnspython`` is imported here so a brain image built without it
    fails this one check loudly instead of the whole probe at import.
    """
    try:
        import dns.asyncresolver
    except ImportError as exc:
        raise TailnetResolveError(
            f"cannot resolve {host} through the tailnet: dnspython is not "
            "installed in the brain image"
        ) from exc
    resolver_obj = dns.asyncresolver.Resolver(configure=False)
    resolver_obj.nameservers = [resolver]
    resolver_obj.lifetime = TAILNET_DNS_TIMEOUT_S
    try:
        answer = await resolver_obj.resolve(host, "A")
    except Exception as exc:
        raise TailnetResolveError(
            f"tailnet DNS ({resolver}) did not resolve {host}: "
            f"{type(exc).__name__}: {str(exc)[:160]}"
        ) from exc
    records = list(answer)
    if not records:
        raise TailnetResolveError(f"tailnet DNS ({resolver}) returned no A record for {host}")
    return records[0].to_text()


async def _route_via_tailnet(
    url: str, tailnet: TailnetDNS | None,
) -> tuple[str, dict[str, str], dict[str, Any] | None, str]:
    """Where to send the request for ``url``.

    Returns ``(request_url, extra_headers, extensions, via)``. For a host the
    tailnet covers, the request goes to the resolved tailnet address with the
    original ``Host`` header (and TLS SNI, for https) so the server sees the
    name the operator uses. ``via`` then names the route for the result detail.
    Anything else goes out unchanged, with ``via == ""``. Raises
    :class:`TailnetResolveError` when a covered name does not resolve.
    """
    parts = urlsplit(url)
    host = parts.hostname
    if tailnet is None or not host or not tailnet.covers(host):
        return url, {}, None, ""
    ip = await _resolve_tailnet_host(host, tailnet.resolver)
    host_header = host if parts.port is None else f"{host}:{parts.port}"
    netloc = ip if parts.port is None else f"{ip}:{parts.port}"
    request_url = urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))
    extensions = {"sni_hostname": host} if parts.scheme == "https" else None
    return request_url, {"Host": host_header}, extensions, f"{host} -> {ip} via tailnet DNS {tailnet.resolver}"


# ---------------------------------------------------------------------------
# HTTP probing
# ---------------------------------------------------------------------------


def _parse_alive_codes(spec: str) -> list[range]:
    """Parse an alive_codes spec into a list of ranges.

    Accepts:
      - ``"200-399"`` — inclusive single range
      - ``"200-399,418"`` — comma-separated mix of ranges + singletons
      - ``"200,201,204"`` — comma-separated singletons only

    Returns a list of Python ``range`` objects (each ``stop`` is
    exclusive in the standard way). Default when parse fails: the
    standard 200–399 range, so a malformed override never makes
    ALL URLs look alive.
    """
    out: list[range] = []
    for part in (spec or "").split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            try:
                lo, hi = part.split("-", 1)
                out.append(range(int(lo), int(hi) + 1))
            except (ValueError, TypeError):
                continue
        else:
            try:
                v = int(part)
                out.append(range(v, v + 1))
            except (ValueError, TypeError):
                continue
    return out or [range(200, 400)]


# Status codes that prove the host answered and a handler is deployed but
# refused THIS request shape, rather than being down or missing. Treated as
# "alive" by default (no override) so POST-only beacons (405 to HEAD/GET),
# auth-gated surfaces (401/403), and not-implemented methods (501) don't page
# every cycle. 404/410/5xx and connection errors (status 0) stay "down" —
# those are the renamed/missing/broken signals the probe exists to catch
# (GH#214). Operators can still override per-URL via ``alive_codes``, which
# fully replaces this default set for that surface.
ALIVE_BUT_GATED_CODES: frozenset[int] = frozenset({401, 403, 405, 501})


def _is_alive_per_override(
    status_code: int, override: dict[str, Any] | None,
) -> bool:
    """Apply per-URL alive_codes override if present.

    Default behavior (override is None or missing alive_codes): alive if
    the status is 2xx/3xx **or** one of the "alive but gated" codes in
    :data:`ALIVE_BUT_GATED_CODES` (401/403/405/501) — those prove the host
    answered and a handler is deployed, it just refused THIS request shape
    (POST-only beacon, auth-gated surface). 404/410/5xx and connection
    errors (status 0) stay dead — the renamed/missing/broken signals the
    probe exists to catch (GH#214).

    An explicit ``alive_codes`` override fully replaces the default set, so
    an operator can narrow it (e.g. ``'200-204'`` to make 405 a failure) or
    widen it (e.g. ``'200-499'`` for an outbound-only API).
    """
    if not override or "alive_codes" not in override:
        return (200 <= status_code < 400) or status_code in ALIVE_BUT_GATED_CODES
    for r in _parse_alive_codes(override["alive_codes"]):
        if status_code in r:
            return True
    return False


async def _probe_one_url(
    client: httpx.AsyncClient,
    semaphore: asyncio.Semaphore,
    surface: str,
    url: str,
    override: dict[str, Any] | None = None,
    *,
    tailnet: TailnetDNS | None = None,
) -> dict[str, Any]:
    """HEAD an URL; if HEAD isn't supported, retry with GET. Always returns a
    dict, never raises — surface name is preserved for downstream notify.

    ``override`` is a per-URL probe-config dict from
    ``operator_url_probe_target_overrides``. When supplied it can:
      - ``probe_url`` — redirect the actual HTTP request to a dedicated health
        endpoint (e.g. ``/health``) when the setting value is a POST-only path
        or a base URL with no handler. The original ``url`` is preserved in the
        result for alert messages so the operator sees which setting is broken,
        not just which health endpoint was probed.
      - ``alive_codes`` — widen the alive range (e.g. include 4xx for
        outbound-only APIs).
      - ``method`` — override the HTTP verb.

    ``tailnet`` routes a request whose host is a tailnet (MagicDNS) name to
    the address the tailnet resolver gives it; see :func:`_route_via_tailnet`.
    Such a request does not follow redirects: a redirect's target would be
    resolved publicly again, and a 3xx already proves the host answered.
    """
    method = (override or {}).get("method", "HEAD").upper()
    # Use probe_url when the setting value points at a non-probeable path
    # (POST-only, base path with no handler) but a separate health endpoint
    # exists. Result keeps url=url (the original setting) for alert messages.
    # Localize the override's probe_url too — the collected ``url`` was already
    # run through _localize() in collect_app_setting_urls, but an override
    # probe_url bypasses that, so a localhost health endpoint would be
    # unreachable from inside the brain container. _localize is idempotent
    # and a no-op for non-localhost hosts (host.docker.internal, service
    # names), so existing overrides are unaffected.
    override_probe_url = (override or {}).get("probe_url")
    probe_url = _localize(override_probe_url) if override_probe_url else url
    via = ""
    async with semaphore:
        try:
            request_url, extra_headers, extensions, via = await _route_via_tailnet(
                probe_url, tailnet,
            )
            follow = not via
            range_headers = {"Range": "bytes=0-64", **extra_headers}
            if method == "GET":
                resp = await client.get(
                    request_url, follow_redirects=follow,
                    headers=range_headers, extensions=extensions,
                )
            elif method == "OPTIONS":
                resp = await client.options(
                    request_url, follow_redirects=follow,
                    headers=extra_headers, extensions=extensions,
                )
            else:
                resp = await client.head(
                    request_url, follow_redirects=follow,
                    headers=extra_headers, extensions=extensions,
                )
                # Some servers return 405 for HEAD even when GET works. Retry
                # once with a small range request to avoid pulling a full body.
                # Skipped when 405/501 already count as alive — which is now
                # the default (see ALIVE_BUT_GATED_CODES) and can also be set
                # explicitly via an override's alive_codes.
                if resp.status_code in (405, 501):
                    if not _is_alive_per_override(resp.status_code, override):
                        resp = await client.get(
                            request_url, headers=range_headers, extensions=extensions,
                        )
            detail = f"HTTP {resp.status_code}"
            if via:
                detail += f" ({via})"
            return {
                "surface": surface,
                "url": url,
                "ok": _is_alive_per_override(resp.status_code, override),
                "status": resp.status_code,
                "detail": detail,
                "override_applied": bool(override),
                "override_reason": (override or {}).get("reason", ""),
            }
        except TailnetResolveError as exc:
            return {
                "surface": surface,
                "url": url,
                "ok": False,
                "status": 0,
                "detail": str(exc),
                "override_applied": False,
                "override_reason": "",
            }
        except Exception as exc:
            detail = f"{type(exc).__name__}: {str(exc)[:160]}"
            if via:
                detail += f" ({via})"
            return {
                "surface": surface,
                "url": url,
                "ok": False,
                "status": 0,
                "detail": detail,
                "override_applied": False,
                "override_reason": "",
            }


async def _load_target_overrides(pool) -> dict[str, dict[str, Any]]:
    """Read ``app_settings.operator_url_probe_target_overrides``.

    Returns a dict mapping app_setting key → override config dict.
    Missing setting / unparseable JSON / DB error all return ``{}``
    so the probe degrades to its default (strict 200–399 = alive)
    rather than crashing. The override file existing-but-broken is
    itself a state worth seeing in logs; we WARN on JSON parse errors
    so the operator notices.
    """
    try:
        raw = await pool.fetchval(
            "SELECT value FROM app_settings WHERE key = $1",
            "operator_url_probe_target_overrides",
        )
    except Exception as exc:
        logger.warning(
            "[OPERATOR_URL_PROBE] target-overrides read failed: %s", exc,
        )
        return {}
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        logger.warning(
            "[OPERATOR_URL_PROBE] target-overrides JSON parse failed (%s) — "
            "ignoring overrides this cycle. Fix the JSON in app_settings.",
            exc,
        )
        return {}
    if not isinstance(parsed, dict):
        logger.warning(
            "[OPERATOR_URL_PROBE] target-overrides isn't a JSON object "
            "(got %s) — ignoring.", type(parsed).__name__,
        )
        return {}
    return parsed


async def probe_urls(
    targets: list[dict[str, str]],
    *,
    concurrency: int = DEFAULT_CONCURRENCY,
    overrides: dict[str, dict[str, Any]] | None = None,
    tailnet: TailnetDNS | None = None,
) -> list[dict[str, Any]]:
    """Probe ``targets`` (list of {surface, url, key?, ...}) and return per-URL results.

    Returns one dict per input target. Failures are reported, not raised — the
    caller decides whether to escalate. ``httpx`` is required; if it's missing
    every target is reported as ``ok=False`` so the operator notices the dep
    is broken instead of silently passing.

    ``overrides`` (loaded by ``_load_target_overrides``) maps app_setting
    keys to per-URL probe behavior — see the migration docstring at
    ``20260510_152609_url_probe_per_target_overrides.py`` for the schema.
    Targets carrying a ``key`` field (i.e. those collected from
    ``app_settings``) get override lookup; dashboard-extracted targets
    keep the strict default.

    ``tailnet`` (loaded by ``_load_tailnet_dns``) sends a target whose host is
    a tailnet name to the address the tailnet resolver gives it, instead of
    wherever public DNS points (the Funnel ingress, for ``*.ts.net``).
    """
    if not targets:
        return []

    if httpx is None:  # pragma: no cover — only when dep is uninstalled
        logger.error(
            "[OPERATOR_URL_PROBE] httpx is not installed — cannot probe URLs"
        )
        return [
            {
                "surface": t["surface"],
                "url": t["url"],
                "ok": False,
                "status": 0,
                "detail": "httpx dependency missing",
            }
            for t in targets
        ]

    overrides = overrides or {}
    timeout = httpx.Timeout(HTTP_READ_TIMEOUT_S, connect=HTTP_CONNECT_TIMEOUT_S)
    headers = {"User-Agent": _USER_AGENT}
    semaphore = asyncio.Semaphore(concurrency)

    async with httpx.AsyncClient(
        timeout=timeout,
        headers=headers,
        # follow_redirects=True is set per-request so we still surface
        # redirects when a HEAD bounces; the per-request settings win.
    ) as client:
        coros = [
            _probe_one_url(
                client, semaphore, t["surface"], t["url"],
                override=overrides.get(t.get("key", "")),
                tailnet=tailnet,
            )
            for t in targets
        ]
        # return_exceptions guards against a misbehaving probe taking down the
        # whole gather — _probe_one_url is already exception-safe but defence
        # in depth keeps the cycle running.
        results = await asyncio.gather(*coros, return_exceptions=True)

    out: list[dict[str, Any]] = []
    for r, t in zip(results, targets, strict=True):
        if isinstance(r, Exception):
            out.append({
                "surface": t["surface"],
                "url": t["url"],
                "ok": False,
                "status": 0,
                "detail": f"unexpected: {type(r).__name__}: {str(r)[:120]}",
            })
        else:
            out.append(r)
    return out


# ---------------------------------------------------------------------------
# Top-level probe entry point
# ---------------------------------------------------------------------------


def _format_url_failure_detail(failure: dict[str, Any]) -> str:
    return (
        f"URL: {failure['url']}\n"
        f"Status: {failure['detail']}\n"
        f"Recommended fix: update the surface to point at a reachable URL, "
        f"or remove the link if the service was retired."
    )


def _format_drift_detail(drift: dict[str, str]) -> str:
    return (
        f"Device: {drift['name']}\n"
        f"DB tailscale_ip: {drift['db_ip']}\n"
        f"Live tailscale_ip: {drift['live_ip']}\n"
        f"Recommended fix:\n  {drift['fix']}"
    )


def _merge_targets(
    dashboard_targets: list[dict[str, str]],
    appsetting_targets: list[dict[str, str]],
) -> list[dict[str, str]]:
    """Merge dashboard + app_settings probe targets, deduped by URL.

    Dashboard targets are listed first so their richer surface label
    (``"Mission Control :: Beacon"``) wins as the operator anchor over a
    bare ``"app_settings.<key>"``. But dashboard targets carry no ``key``,
    and the per-URL override lookup in :func:`probe_urls` is keyed on
    ``key`` — so if the SAME url is also an app_settings surface with an
    override (e.g. the POST-only page-views beacon, whose 405 is widened
    to alive via ``operator_url_probe_target_overrides``), the override
    would be silently bypassed and the surface would page every cycle.

    Fix: when a later app_settings target collides on URL with a kept
    keyless target, propagate its ``key`` onto the kept target. The
    surface anchor is preserved; only the override-routing key rides
    along. Source lists are not mutated.
    """
    merged: list[dict[str, str]] = []
    by_url: dict[str, int] = {}
    for t in dashboard_targets + appsetting_targets:
        url = t["url"]
        if url in by_url:
            kept = merged[by_url[url]]
            if not kept.get("key") and t.get("key"):
                kept["key"] = t["key"]
            continue
        by_url[url] = len(merged)
        merged.append(dict(t))
    return merged


def _is_parked(url: str, parked: set[str]) -> bool:
    """Whether ``url`` points at a service game mode stopped on purpose."""
    host = (urlsplit(url).hostname or "").removeprefix("poindexter-")
    return host in parked


async def run_operator_url_probe(
    pool,
    *,
    dashboards_dir: Path | None = None,
    notify_fn=None,
    concurrency: int = DEFAULT_CONCURRENCY,
) -> dict[str, Any]:
    """Single execution of the probe. Returns a summary dict.

    The brain daemon's periodic-cycle scheduler is the canonical caller (see
    ``_maybe_run_operator_url_probe``). Tests can call this directly.

    ``notify_fn`` defaults to :func:`brain.operator_notifier.notify_operator`
    but accepts an injected stub for tests. We cap notifications at 1 per
    surface per cycle so a fully-down stack doesn't blast Telegram.
    """
    dashboards_dir = dashboards_dir or _find_dashboards_dir()
    notify_fn = notify_fn or notify_operator

    # ---- 1) Collect all URL targets from the four sources -----------------
    if dashboards_dir is None:
        logger.info("[OPERATOR_URL_PROBE] No dashboard files here; checking settings URLs only")
        dashboard_targets = []
    else:
        dashboard_targets = extract_dashboard_links(dashboards_dir)
    overrides = await _load_target_overrides(pool)
    appsetting_targets = await collect_app_setting_urls(
        pool, override_keys=frozenset(overrides)
    )

    # Merge URL lists — dashboard-first so the richer surface label wins as
    # the operator anchor, but propagate the app_settings key onto a
    # shadowed dashboard target so its per-URL override still applies. (The
    # same backend URL can appear in many panels AND as an app_settings
    # key; see _merge_targets for the beacon false-positive root cause.)
    all_targets = _merge_targets(dashboard_targets, appsetting_targets)

    # Services the operator parked for a game are down on purpose. Dropped before
    # the probe, so the outage doesn't count toward a surface's failed-run
    # streak and page once the game is over.
    parked = await _read_game_mode_parked(pool)
    skipped = [t["surface"] for t in all_targets if _is_parked(t["url"], parked)]
    if skipped:
        all_targets = [t for t in all_targets if not _is_parked(t["url"], parked)]
        logger.info(
            "[OPERATOR_URL_PROBE] game mode: not checking %s", ", ".join(skipped),
        )

    # ---- 1b) Load per-URL probe overrides --------------------------------
    # See migration 20260510_152609 — operator-visible per-URL config that
    # widens alive_codes for outbound-only APIs (Google sitemap ping,
    # IndexNow, R2 public bucket etc.) where 4xx means "host alive,
    # request shape wrong" rather than "service down".

    logger.info(
        "[OPERATOR_URL_PROBE] Probing %d URL(s) (%d dashboard, %d app_settings, "
        "%d with overrides)",
        len(all_targets), len(dashboard_targets), len(appsetting_targets),
        sum(1 for t in all_targets if t.get("key") in overrides),
    )

    # ---- 2) HTTP probe everything in parallel -----------------------------
    # Tailnet names (a MagicDNS preview_base_url, say) resolve through the
    # tailnet's resolver, the way the operator's phone resolves them.
    tailnet = await _load_tailnet_dns(pool)
    url_results = await probe_urls(
        all_targets, concurrency=concurrency, overrides=overrides,
        tailnet=tailnet,
    )

    # ---- 3) Tailscale drift detection -------------------------------------
    drift = await detect_tailscale_drift(pool)

    # ---- 4) Notify per-surface — cap at 1 per surface per cycle ----------
    notified: set[str] = set()
    failures = [r for r in url_results if not r["ok"]]
    seen = await _load_seen(pool)
    await _record_seen(pool, [r["surface"] for r in url_results if r["ok"]], seen)
    never_reachable: list[dict[str, Any]] = []
    if seen is not None and not await _page_never_reachable(pool):
        never_reachable = [f for f in failures if f["surface"] not in seen]
        failures = [f for f in failures if f["surface"] in seen]
    for item in never_reachable:
        logger.info(
            "[OPERATOR_URL_PROBE] %s has never answered (%s); not paging until it has worked once",
            item["surface"], item["url"],
        )
    # Failed-run streaks for surfaces that have worked; a first failure waits.
    streaks = await _load_streaks(pool)
    first_failures: list[dict[str, Any]] = []
    if streaks is not None:
        alert_after = await _alert_after(pool)
        failing = {f["surface"] for f in failures}
        changed: dict[str, int] = {}
        for surface in failing:
            changed[surface] = streaks.get(surface, 0) + 1
        for r in url_results:
            if r["ok"] and streaks.get(r["surface"], 0):
                changed[r["surface"]] = 0
        await _save_streaks(pool, changed)
        first_failures = [f for f in failures if changed[f["surface"]] < alert_after]
        failures = [f for f in failures if changed[f["surface"]] >= alert_after]
        for item in first_failures:
            logger.info(
                "[OPERATOR_URL_PROBE] %s failed (%d of %d runs before paging): %s",
                item["surface"], changed[item["surface"]], alert_after, item["url"],
            )
    for failure in failures:
        if failure["surface"] in notified:
            continue
        notified.add(failure["surface"])
        try:
            notify_fn(
                title=f"Operator surface unreachable: {failure['surface']}",
                detail=_format_url_failure_detail(failure),
                source="brain.operator_url_probe",
                severity="warning",
                # Per-surface key so a chronically-down or flapping surface
                # pages once per cooldown window, not once per probe run
                # (121 pages/week in the 2026-07-01 audit).
                dedup_key=f"operator_url:{failure['surface']}",
            )
        except Exception as exc:  # notify must never crash the cycle
            logger.warning(
                "[OPERATOR_URL_PROBE] notify_fn failed for %s: %s",
                failure["surface"], exc,
            )

    for d in drift:
        if d["surface"] in notified:
            continue
        notified.add(d["surface"])
        try:
            notify_fn(
                title=f"Tailscale IP drift: {d['name']}",
                detail=_format_drift_detail(d),
                source="brain.operator_url_probe",
                severity="warning",
                dedup_key=f"tailscale_drift:{d['surface']}",
            )
        except Exception as exc:
            logger.warning(
                "[OPERATOR_URL_PROBE] notify_fn failed for %s: %s",
                d["surface"], exc,
            )

    summary = {
        "total_urls_probed": len(url_results),
        "url_failures": len(failures),
        "tailscale_drift_count": len(drift),
        "notifications_sent": len(notified),
        # Keep the failing surfaces in the summary for callers who want to
        # log them or persist into brain_knowledge.
        "failing_surfaces": [
            {"surface": f["surface"], "url": f["url"], "detail": f["detail"]}
            for f in failures
        ],
        # Failed this run but not yet enough runs in a row to page.
        "first_failures": [
            {"surface": f["surface"], "url": f["url"]} for f in first_failures
        ],
        # Failing, but never seen answering: not installed, or still booting.
        "never_reachable": [
            {"surface": f["surface"], "url": f["url"]} for f in never_reachable
        ],
        "drifted_devices": drift,
        "game_mode_skipped": skipped,
    }
    logger.info(
        "[OPERATOR_URL_PROBE] Cycle complete: %d/%d URLs failing, %d drifted device(s), %d notifications",
        summary["url_failures"], summary["total_urls_probed"],
        summary["tailscale_drift_count"], summary["notifications_sent"],
    )

    # Success-path audit_log row — per ``feedback_grafana_everything`` a
    # probe that runs cleanly must be distinguishable from one that
    # never fired. Failures already get notify_operator above; this row
    # is the "I ran" signal operators can confirm in Grafana even when
    # no failures triggered an alert. Best-effort: an audit-write
    # failure must NOT break the probe itself.
    try:
        await pool.execute(
            "INSERT INTO audit_log (event_type, source, details, severity) "
            "VALUES ($1, $2, $3::jsonb, $4)",
            "probe_completed",
            "brain.operator_url_probe",
            json.dumps({
                "total_urls_probed": summary["total_urls_probed"],
                # 0 means the dashboard half checked nothing.
                "dashboard_links": len(dashboard_targets),
                "url_failures": summary["url_failures"],
                "tailscale_drift_count": summary["tailscale_drift_count"],
                "notifications_sent": summary["notifications_sent"],
                "never_reachable": len(never_reachable),
                "game_mode_skipped": len(skipped),
            }),
            "info",
        )
    except Exception as exc:
        logger.warning(
            "[OPERATOR_URL_PROBE] audit_log write failed (non-critical): %s",
            exc,
        )

    return summary


async def maybe_run_operator_url_probe(pool, *, notify_fn=None) -> dict[str, Any] | None:
    """Run the probe iff its 15-minute interval has elapsed.

    Designed to be called from the brain daemon's main cycle (which runs
    every 5 minutes). The interval gate keeps the probe at #214's "every
    ~15 min" cadence without spinning up a separate scheduler.

    Returns the summary dict on a real run, ``None`` when the gate skips.
    """
    global _last_run_ts
    import time as _time
    now = _time.time()
    if (now - _last_run_ts) < PROBE_INTERVAL_SECONDS:
        return None
    _last_run_ts = now
    try:
        return await run_operator_url_probe(pool, notify_fn=notify_fn)
    except Exception as exc:
        # Defence in depth — the brain cycle's _step wrapper will catch this
        # too, but logging here gives the failure context (the probe name)
        # without the operator having to grep brain_decisions.
        logger.warning(
            "[OPERATOR_URL_PROBE] probe crashed: %s", exc, exc_info=True
        )
        return {"error": f"{type(exc).__name__}: {exc}"}
