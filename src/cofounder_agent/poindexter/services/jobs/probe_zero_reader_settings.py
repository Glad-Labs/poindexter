"""ProbeZeroReaderSettingsJob — surface app_settings keys nothing reads.

Third piece of the settings-lifecycle work (Glad-Labs/poindexter#756 item 3).
``SiteConfig.get`` stamps ``app_settings.last_read_at`` (via
``FlushSettingsReadTelemetryJob``) for every key the running system consults.
This probe runs the inverse query every 6h: keys whose ``last_read_at`` is
still NULL, that have existed longer than a grace window — orphan candidates
the operator can review and retire.

Only keys CI can't vouch for are reported. ``last_read_at`` misses raw SQL, the
brain and anything that never flushes, so on 2027-01-01 it was NULL on 1,183 old
keys of which the code named all but a few. The report then listed the 50 oldest
of them every time and gave 50, its own cap, as the count. Two filters fix that:

- A key a seed file defines is skipped. ``scripts/ci/settings_unread_seed_lint.py``
  fails the PR when nothing in the repository reads one.
- A key the installed package names is skipped
  (``services/settings_key_references.py``).

What is left was written to the database by hand, or by code that is gone.

It emits ONE advisory ``settings_zero_reader_keys`` finding (severity ``warn``)
with a stable ``dedup_key``, so the alert dispatcher collapses repeated fires.
ADVISORY, not authoritative: a shell script or a dashboard can read a key this
package never names, so check one before deleting it. The "Settings Lifecycle"
panel on the Integrations & Admin board still lists every key with no stamp.

Looking a key up by hand is not a read: the settings-admin surfaces stopped
recording on 2026-09-28. See ``docs/architecture/services/site_config.md``.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

import poindexter
from poindexter.plugins.job import JobResult
from poindexter.services.settings_key_references import package_sources, scan, seeded_keys
from poindexter.utils.exception_format import describe_exception
from poindexter.utils.findings import emit_finding

logger = logging.getLogger(__name__)

# app_settings keys (seeded in settings_defaults.py).
_ENABLED_KEY = "settings_zero_reader_probe_enabled"
_GRACE_DAYS_KEY = "settings_zero_reader_grace_days"
_MAX_REPORT_KEY = "settings_zero_reader_max_report"
_DEFAULT_GRACE_DAYS = 30
_DEFAULT_MAX_REPORT = 50

_FINDING_KIND = "settings_zero_reader_keys"

# Keys whose last_read_at stays NULL but only because the grace window hasn't
# elapsed are excluded; the orphan query joins on created_at so brand-new keys
# get a fair chance to be read before being flagged.
_ORPHAN_QUERY = """
    SELECT key, category, created_at
    FROM app_settings
    WHERE last_read_at IS NULL
      AND is_secret = false
      AND COALESCE(deprecated, false) = false
      AND created_at < NOW() - ($1 * INTERVAL '1 day')
    ORDER BY created_at ASC
"""


def _keys_nothing_names(keys: list[str]) -> set[str]:
    """Those of *keys* no seed file defines and no package source names.

    Parses the whole package, about 2 s of CPU, so the job runs it in a thread.
    """
    package = Path(poindexter.__file__).resolve().parent
    unseeded = set(keys) - seeded_keys(package)
    if not unseeded:
        return set()
    references = scan(package_sources(package))
    if references.files == 0:
        raise RuntimeError(f"no Python source under {package}")
    return {k for k in unseeded if not references.names(k)}


def _cfg_bool(site_config: Any, key: str, default: bool) -> bool:
    return site_config.get_bool(key, default) if site_config is not None else default


def _cfg_int(site_config: Any, key: str, default: int) -> int:
    return site_config.get_int(key, default) if site_config is not None else default


def _format_created(value: Any) -> str:
    try:
        return value.strftime("%Y-%m-%d")
    except AttributeError:
        return "unknown"


def _build_body(rows: list[dict[str, Any]], grace_days: int, limit: int) -> str:
    lines = [
        f"{len(rows)} app_settings key(s) older than {grace_days} day(s) have never been "
        "read, are in no seed file, and are not named anywhere in the installed code.",
        "",
        "**Advisory only.** A shell script or a dashboard can still read one. "
        "Check each before deleting it.",
        "",
    ]
    for r in rows[:limit]:
        lines.append(
            f"- `{r['key']}` (category: {r.get('category') or 'general'}, "
            f"created {_format_created(r.get('created_at'))})"
        )
    if len(rows) > limit:
        lines.append(f"- and {len(rows) - limit} more")
    return "\n".join(lines)


class ProbeZeroReaderSettingsJob:
    """Emit a finding listing app_settings keys nothing reads (orphan candidates)."""

    name = "probe_zero_reader_settings"
    description = (
        "Surface app_settings keys with NULL last_read_at past the grace window "
        "(orphan candidates, poindexter#756)"
    )
    schedule = "every 6 hours"
    idempotent = True

    async def run(self, pool: Any, config: dict[str, Any]) -> JobResult:
        if pool is None:
            return JobResult(ok=False, detail="no pool available", changes_made=0)

        site_config = config.get("_site_config")
        if not _cfg_bool(site_config, _ENABLED_KEY, True):
            return JobResult(ok=True, detail="probe disabled", changes_made=0)

        grace_days = _cfg_int(site_config, _GRACE_DAYS_KEY, _DEFAULT_GRACE_DAYS)
        limit = _cfg_int(site_config, _MAX_REPORT_KEY, _DEFAULT_MAX_REPORT)

        try:
            async with pool.acquire() as conn:
                unread = [dict(r) for r in await conn.fetch(_ORPHAN_QUERY, grace_days)]
        except Exception as e:  # noqa: BLE001 — a probe must never crash a cycle
            logger.warning("[probe_zero_reader_settings] query failed: %s", describe_exception(e))
            return JobResult(ok=False, detail=f"query failed: {describe_exception(e)}", changes_made=0)

        try:
            orphans = await asyncio.to_thread(_keys_nothing_names, [r["key"] for r in unread])
        except Exception as e:  # noqa: BLE001 — a probe must never crash a cycle
            logger.warning("[probe_zero_reader_settings] code scan failed: %s", describe_exception(e))
            return JobResult(
                ok=False, detail=f"code scan failed: {describe_exception(e)}", changes_made=0
            )
        rows = [r for r in unread if r["key"] in orphans]

        if not rows:
            return JobResult(
                ok=True,
                detail=f"{len(unread)} key(s) without a read stamp, all accounted for",
                changes_made=0,
            )

        keys = [r["key"] for r in rows]
        emit_finding(
            source="zero_reader_settings_probe",
            kind=_FINDING_KIND,
            title=f"{len(keys)} app_settings key(s) nothing reads",
            body=_build_body(rows, grace_days, limit),
            severity="warn",
            dedup_key=_FINDING_KIND,
            extra={"count": len(keys), "keys": keys[:limit]},
        )
        logger.info(
            "[probe_zero_reader_settings] emitted finding for %d zero-reader key(s)",
            len(keys),
        )
        return JobResult(
            ok=True,
            detail=f"emitted finding for {len(keys)} zero-reader key(s)",
            changes_made=0,
        )
