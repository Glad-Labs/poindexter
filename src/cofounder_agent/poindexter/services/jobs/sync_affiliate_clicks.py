"""SyncAffiliateClicksJob — pull affiliate-click rows from CF Analytics Engine.

Mirrors ``SyncCloudflareAnalyticsJob`` (``services/jobs/sync_cloudflare_analytics.py``):
the affiliate-redirect Worker (``infrastructure/cloudflare/affiliate-redirect/``)
writes one AE data point per ``/go/<code>`` click to the ``affiliate_clicks``
dataset; this job pulls them via the CF SQL HTTP API every 5 min into
``affiliate_link_clicks``, flags crawler runs among them, then rolls per-code
counts up into ``affiliate_links.clicks``. High-water mark lives in
``app_settings``.

Three bot rules, all recorded in ``is_bot`` / ``bot_reason``:

- per row at insert, from the user agent (``_classify_bot``: ``ua:pattern``,
  ``ua:missing``);
- per row after the insert, from the referrer's shape
  (``services/affiliate_click_referrer_rule.py``: ``referrer:no_path``,
  ``referrer:redirect_url``, ``referrer:blocklist``): a referrer no browser
  sends. A click with no referrer at all is never flagged by it;
- per run after the insert, in the same transaction
  (``services/affiliate_click_sweep.py``: ``sweep:ua_distinct_codes``): one
  (user agent, country) following more than
  ``affiliate_click_sweep_max_distinct_codes`` different links inside
  ``affiliate_click_sweep_window_hours``. A crawler with a browser's user
  agent passes the first rule on every row; only the run gives it away.

Config (the JSON row ``plugin.job.sync_affiliate_clicks``):
- ``enabled`` (default ``true``), ``config.schedule`` (default every 5 minutes)
- ``config.batch_size`` (default 5000), ``config.lookback_hours`` (default 24)
- ``config.ingestion_lag_seconds`` (default 300) — how far behind wall-clock
  the high-water mark may advance. CF Analytics Engine makes a data point
  queryable some time AFTER ``writeDataPoint`` returns, so a poll that
  advances the cursor to ``now()`` buries every click still in flight —
  permanently, and without erroring (stack#3523; the sibling page-views
  ingest lost 40 real August views to exactly this). The rule lives in
  ``services/watermark_cursor.py`` and is SHARED with that ingest, so a
  re-tune can never reach only half the surface. The re-pull overlap it
  creates is free here because inserts dedup on ``(code, clicked_at, ua)``
  and ``_rollup_clicks`` recomputes ``affiliate_links.clicks`` from
  ``affiliate_link_clicks`` rather than incrementing it — keep both.

Settings (``app_settings``, reused from the page-views ingest):
- ``cloudflare_account_id`` — non-secret account ID that owns the dataset.
- ``cloudflare_analytics_api_token`` — secret, ``Account → Account Analytics → Read``.
- ``affiliate_clicks_last_sync`` — non-secret high-water mark (ISO-8601 UTC),
  upserted by this job (not seeded — the first run uses the lookback window).
- ``affiliate_click_bot_ua_pattern`` — the per-row user-agent rule.
- ``affiliate_click_sweep_enabled`` / ``_window_hours`` /
  ``_max_distinct_codes`` — the run rule. An unusable value fails the run
  before anything is fetched.
- ``affiliate_click_referrer_rule_enabled`` /
  ``affiliate_click_bot_referrer_hosts`` — the referrer rule, which also reads
  ``site_url`` and ``affiliate_redirect_base_url``.

Unlike the always-on page-views ingest, the affiliate feature is opt-in
(``affiliate_injection_enabled`` defaults ``false``), so a missing CF token on a
fresh install is benign — there are no ``/go`` links, hence no clicks — and the
job skips quietly rather than failing loud / emitting a finding.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from poindexter.plugins.job import JobResult
from poindexter.services.affiliate_click_referrer_rule import (
    flag_unbrowserlike_referrers,
    read_referrer_rule_settings,
)
from poindexter.services.affiliate_click_sweep import (
    read_sweep_settings,
    rollup_affiliate_clicks,
    sweep_affiliate_click_bots,
)
from poindexter.services.watermark_cursor import (
    DEFAULT_INGESTION_LAG_SECONDS,
    is_future_cursor,
    next_high_water,
)
from poindexter.utils.exception_format import describe_exception
from poindexter.utils.findings import emit_finding

logger = logging.getLogger(__name__)

_SQL_API_URL = "https://api.cloudflare.com/client/v4/accounts/{account_id}/analytics_engine/sql"

# AE SQL — maps the Worker's blob layout to affiliate_link_clicks columns.
# ORDER BY must reference the SELECT alias (created_at), not the raw `timestamp`
# column — CF AE rejects the latter (see poindexter#555 in the sibling job).
_QUERY_TEMPLATE = (
    "SELECT "
    "blob1 AS code, "
    "blob2 AS referrer, "
    "blob3 AS country, "
    "blob4 AS user_agent, "
    "timestamp AS created_at "
    "FROM affiliate_clicks "
    "WHERE timestamp > toDateTime('{since}', 'UTC') "
    "ORDER BY created_at ASC "
    "LIMIT {limit} "
    "FORMAT JSON"
)
_WATERMARK_KEY = "affiliate_clicks_last_sync"
_SLUG_RE = re.compile(r"/posts/([^/?#]+)")

# Fallback bot pattern, used only when app_settings has no override. Kept in
# sync with the backfill in migration 20260728_024610.
_DEFAULT_BOT_UA_PATTERN = (
    r"(bot|crawler|spider|slurp|bingpreview|facebookexternalhit|headless|"
    r"python-requests|python-urllib|curl|wget|scrapy|monitor|uptime|"
    r"preview|fetch|axios|okhttp|go-http-client|java/|libwww)"
)


def _classify_bot(user_agent: str | None, pattern: str) -> tuple[bool, str | None]:
    """Classify a click as bot or human from its user agent.

    Crawlers hitting /go/<code> self-identify (LinkupBot, AhrefsBot,
    SemrushBot, curl, ...) and made up 52% of rows before this was added
    (poindexter#930). A missing user agent on an HTTP redirect is not a
    browser either, and is labelled separately so the two causes stay
    distinguishable in bot_reason.

    The tokens are deliberately broad substrings: mislabelling a human as a
    bot undercounts clicks, while letting a crawler through inflates them,
    and inflation is the failure this exists to stop. Same bias the
    page_views bot sweep documents.

    Returns ``(is_bot, reason)``; reason is None for human traffic.
    """
    if not user_agent:
        return True, "ua:missing"
    try:
        if re.search(pattern, user_agent, re.IGNORECASE):
            return True, "ua:pattern"
    except re.error:
        # A bad operator-supplied regex must not silently pass bots through
        # as human, nor break ingest -- fall back to the vetted default.
        logger.warning(
            "[SYNC_AFFILIATE] invalid affiliate_click_bot_ua_pattern %r — "
            "falling back to the built-in pattern",
            pattern,
        )
        if re.search(_DEFAULT_BOT_UA_PATTERN, user_agent, re.IGNORECASE):
            return True, "ua:pattern"
    return False, None


def _parse_iso(value: str) -> datetime:
    """Parse ISO-8601 timestamp, tolerating a trailing Z."""
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    return datetime.fromisoformat(value)


def _row_to_click(raw: dict[str, Any]) -> dict[str, Any] | None:
    """Map one AE row to an affiliate_link_clicks insert dict, or None to skip.

    ``post_slug`` is derived from the referrer's ``/posts/<slug>`` path so the
    click can be attributed to the source post without the Worker knowing slugs.
    A row with no code is dropped (nothing to attribute the click to).
    """
    code = (raw.get("code") or "").strip()
    if not code:
        return None
    referrer = (raw.get("referrer") or "")[:1000]
    m = _SLUG_RE.search(referrer)
    return {
        "code": code[:64],
        "post_slug": (m.group(1) if m else None),
        "referrer": referrer or None,
        "country": (raw.get("country") or "")[:8] or None,
        "user_agent": (raw.get("user_agent") or "")[:500] or None,
        "created_at_raw": raw.get("created_at") or "",
    }


def _emit_bad_timestamp_finding(skipped: int) -> None:
    """Emit ONE aggregate finding when a batch skipped affiliate-click rows with
    unparseable timestamps. No-op when nothing was skipped."""
    if not skipped:
        return
    emit_finding(
        source="sync_affiliate_clicks",
        kind="affiliate_click_parse_skipped",
        title=f"{skipped} affiliate-click row(s) skipped — unparseable timestamp",
        body=(
            f"sync_affiliate_clicks skipped {skipped} row(s) this batch because "
            "created_at did not match the expected format. A systematic skip means "
            "the click-beacon timestamp format drifted and click counts are "
            "under-reporting — check the CF AE SQL response shape."
        ),
        severity="info",
        dedup_key="affiliate_click_parse_skipped",
        extra={"skipped": skipped},
    )


class SyncAffiliateClicksJob:
    name = "sync_affiliate_clicks"
    description = (
        "Pull affiliate /go clicks from Cloudflare Analytics Engine via the "
        "SQL HTTP API into affiliate_link_clicks, then roll up per-code totals."
    )
    schedule = "every 5 minutes"
    idempotent = True

    async def run(self, pool: Any, config: dict[str, Any]) -> JobResult:
        # DI seam (glad-labs-stack#330)
        sc = config.get("_site_config")
        if sc is None:
            return JobResult(
                ok=True, detail="no _site_config in job config — skipping", changes_made=0
            )

        account_id = (sc.get("cloudflare_account_id", "") or "").strip()
        if not account_id:
            return JobResult(
                ok=True, detail="cloudflare_account_id unset — skipping", changes_made=0
            )

        try:
            api_token = (await sc.get_secret("cloudflare_analytics_api_token", "")).strip()
        except Exception as e:
            logger.warning("[SYNC_AFFILIATE] get_secret failed: %s", describe_exception(e))
            return JobResult(ok=False, detail=f"get_secret failed: {describe_exception(e)}", changes_made=0)
        if not api_token:
            # Opt-in feature: a missing token on a fresh install is benign (no
            # /go links exist → no clicks). Skip quietly — do NOT fail loud or
            # emit a finding the way the always-on page-views ingest does.
            return JobResult(
                ok=True,
                detail="cloudflare_analytics_api_token unset — skipping",
                changes_made=0,
            )

        batch_size = int(config.get("batch_size", 5000))
        lookback_hours = int(config.get("lookback_hours", 24))
        # Bounds the AE ingestion-delay race — see the module docstring.
        lag_margin_seconds = int(
            config.get("ingestion_lag_seconds", DEFAULT_INGESTION_LAG_SECONDS)
        )

        # Read before anything is fetched: a cap that is not a number stops
        # the run here, with nothing stored and the cursor where it was, so
        # the next run retries the same rows under a fixed setting.
        try:
            sweep = read_sweep_settings(sc.get)
        except ValueError as e:
            cause = describe_exception(e)
            logger.warning("[SYNC_AFFILIATE] sweep settings unusable: %s", cause)
            return JobResult(
                ok=False, detail=f"sweep settings unusable: {cause}", changes_made=0
            )

        referrer_rule = read_referrer_rule_settings(sc.get)

        try:
            import httpx
        except ImportError:
            return JobResult(ok=False, detail="httpx not available", changes_made=0)

        # ------------------------------------------------------------------
        # Read the high-water mark.
        # ------------------------------------------------------------------
        try:
            async with pool.acquire() as conn:
                row = await conn.fetchrow(
                    "SELECT value FROM app_settings WHERE key = $1", _WATERMARK_KEY
                )
        except Exception as e:
            logger.warning("[SYNC_AFFILIATE] watermark read failed: %s", describe_exception(e))
            return JobResult(ok=False, detail=f"watermark read failed: {describe_exception(e)}", changes_made=0)

        last = (row["value"] if row and row["value"] else "").strip()
        since: datetime | None = None
        if last:
            try:
                since = _parse_iso(last)
            except Exception:
                logger.warning(
                    "[SYNC_AFFILIATE] bad %s value (%r) — using lookback window",
                    _WATERMARK_KEY,
                    last,
                )
            else:
                # A cursor ahead of wall-clock is corrupt (usually a typo on
                # the recovery runbook). The rule is monotonic, so it can never
                # walk back on its own — left alone it wedges the ingest
                # silently forever. Treat it like an unparseable value.
                if is_future_cursor(since, datetime.now(timezone.utc)):
                    logger.warning(
                        "[SYNC_AFFILIATE] %s is in the future (%r) — using "
                        "lookback window",
                        _WATERMARK_KEY,
                        last,
                    )
                    since = None
        if since is None:
            since = datetime.now(timezone.utc) - timedelta(hours=lookback_hours)
        since_utc = since.astimezone(timezone.utc)
        since_str = since_utc.strftime("%Y-%m-%d %H:%M:%S")

        url = _SQL_API_URL.format(account_id=account_id)
        sql = _QUERY_TEMPLATE.format(since=since_str, limit=batch_size)

        # ------------------------------------------------------------------
        # Query CF AE.
        # ------------------------------------------------------------------
        # Same transient-network posture as sync_cloudflare_analytics
        # (stack#3161): connect retries absorb resolver blips; a request that
        # still fails couldn't-connect is deferred (ok=True — declined, not
        # broken) with the SHARED network_unreachable finding, so the one
        # resolver fault that used to page both CF jobs pages once.
        from poindexter.services.net_transient import (
            is_transient_network_error,
            transient_retry_transport,
        )

        transient_retries = int(config.get("transient_retries", 3))
        try:
            async with httpx.AsyncClient(
                timeout=30.0,
                transport=transient_retry_transport(transient_retries),
            ) as client:
                resp = await client.post(
                    url,
                    headers={
                        "Authorization": f"Bearer {api_token}",
                        "Content-Type": "text/plain",
                    },
                    content=sql,
                )
        except Exception as e:
            if is_transient_network_error(e):
                logger.warning(
                    "[SYNC_AFFILIATE] transient network failure after %d "
                    "connect retries — deferring to next cycle: %s",
                    transient_retries, describe_exception(e),
                )
                emit_finding(
                    source="sync_affiliate_clicks",
                    kind="network_unreachable",
                    severity="warning",
                    title="Cloudflare API unreachable (transient network fault)",
                    body=(
                        f"Connect still failing after {transient_retries} "
                        f"retries: {describe_exception(e)}. Deferred to the next cycle — the "
                        "click high-water mark is untouched, so no data is "
                        "skipped."
                    ),
                    dedup_key="network_unreachable:cloudflare",
                )
                return JobResult(
                    ok=True,
                    detail=f"deferred: transient network failure ({describe_exception(e)})",
                    changes_made=0,
                )
            logger.warning("[SYNC_AFFILIATE] CF SQL API request failed: %s", describe_exception(e))
            return JobResult(ok=False, detail=f"cf api request failed: {describe_exception(e)}", changes_made=0)

        if resp.status_code != 200:
            logger.warning(
                "[SYNC_AFFILIATE] CF SQL API returned %s: %s",
                resp.status_code,
                resp.text[:500],
            )
            return JobResult(
                ok=False, detail=f"cf api returned {resp.status_code}", changes_made=0
            )

        try:
            payload = resp.json()
        except Exception as e:
            logger.warning("[SYNC_AFFILIATE] CF SQL API JSON decode failed: %s", describe_exception(e))
            return JobResult(ok=False, detail=f"cf api json failed: {describe_exception(e)}", changes_made=0)

        rows = payload.get("data") or []
        if not rows:
            # Advance the watermark so a quiet period doesn't force an
            # ever-growing rescan window each cycle — but NEVER past the
            # ingestion horizon. Jumping to a bare `now()` here is what made
            # this the permanent-loss path on the sibling ingest: clicks are
            # sparse, so almost every poll is empty (stack#3523).
            new_high_water = next_high_water(
                since=since_utc,
                observed_max=None,
                now=datetime.now(timezone.utc),
                lag_margin_seconds=lag_margin_seconds,
            )
            if new_high_water > since_utc:
                await self._update_high_water_mark(
                    pool, new_high_water.isoformat()
                )
            return JobResult(ok=True, detail="no new rows", changes_made=0)

        # ------------------------------------------------------------------
        # Insert (dedup) + rollup + advance watermark to the newest ts SEEN.
        # ------------------------------------------------------------------
        try:
            inserted_ids: list[int] = []
            bot_rows = 0
            sweep_flagged = 0
            referrer_flagged = 0
            human_rows = 0
            skipped_bad_ts = 0
            # Newest timestamp this batch SAW — not merely inserted. A row
            # skipped as a replay has been processed just as surely as one we
            # wrote, so it must move the cursor; tracking inserts only would
            # pin the cursor on a fully-deduped batch, and with the ingestion
            # horizon in play a pinned cursor becomes a SKIP past rows the
            # LIMIT never reached. That is the backfill shape exactly.
            max_seen_ts: datetime | None = None
            # Operator-tunable so a new crawler can be excluded without a
            # release; falls back to the vetted built-in when unset.
            bot_pattern = (
                sc.get("affiliate_click_bot_ua_pattern", _DEFAULT_BOT_UA_PATTERN)
                or _DEFAULT_BOT_UA_PATTERN
            )
            async with pool.acquire() as conn:
                async with conn.transaction():
                    for raw in rows:
                        c = _row_to_click(raw)
                        if c is None:
                            continue
                        try:
                            ts = datetime.strptime(
                                c["created_at_raw"], "%Y-%m-%d %H:%M:%S"
                            ).replace(tzinfo=timezone.utc)
                        except Exception:
                            try:
                                ts = _parse_iso(c["created_at_raw"])
                            except Exception:
                                skipped_bad_ts += 1
                                logger.debug(
                                    "[SYNC_AFFILIATE] skipping row with bad timestamp %r",
                                    c["created_at_raw"],
                                )
                                continue
                        if max_seen_ts is None or ts > max_seen_ts:
                            max_seen_ts = ts

                        # Dedup at the row level — CF AE can replay a row across
                        # batches. (code, created_at, user_agent) is enough to
                        # identify a replay without a schema change.
                        dup = await conn.fetchval(
                            "SELECT 1 FROM affiliate_link_clicks "
                            "WHERE code = $1 AND created_at = $2 "
                            "AND user_agent IS NOT DISTINCT FROM $3 LIMIT 1",
                            c["code"],
                            ts,
                            c["user_agent"],
                        )
                        if dup:
                            continue

                        is_bot, bot_reason = _classify_bot(
                            c["user_agent"], bot_pattern
                        )
                        new_id = await conn.fetchval(
                            "INSERT INTO affiliate_link_clicks "
                            "(code, post_slug, referrer, country, user_agent, "
                            "created_at, is_bot, bot_reason) "
                            "VALUES ($1, $2, $3, $4, $5, $6, $7, $8) "
                            "RETURNING id",
                            c["code"],
                            c["post_slug"],
                            c["referrer"],
                            c["country"],
                            c["user_agent"],
                            ts,
                            is_bot,
                            bot_reason,
                        )
                        inserted_ids.append(new_id)
                        if is_bot:
                            bot_rows += 1

                    # The referrer rule first, so a row both rules would flag
                    # records the row-level evidence. It reads every unflagged
                    # row, not just this batch: a host the operator has just
                    # listed applies to the rows that made them list it.
                    if referrer_rule.enabled:
                        referrer_flagged = await flag_unbrowserlike_referrers(
                            conn,
                            site_origin=referrer_rule.site_origin,
                            redirect_prefix=referrer_rule.redirect_prefix,
                            blocked_hosts=referrer_rule.blocked_hosts,
                        )

                    # The run rule, in the SAME transaction as the insert: if
                    # it fails, the rows roll back with it and the cursor
                    # stays put, so the next run fetches and judges them
                    # again. Run it apart from the insert and a failure would
                    # leave these rows counted as people with nothing to ever
                    # re-read them. It runs on every non-empty batch, not only
                    # when something was inserted: a batch that was all
                    # replays can still complete a run after a cap change.
                    # ``since_utc`` is the batch's own lower bound, so every
                    # window that a row of this batch can end is read.
                    if sweep.enabled:
                        sweep_flagged = await sweep_affiliate_click_bots(
                            conn,
                            window_hours=sweep.window_hours,
                            max_distinct_codes=sweep.max_distinct_codes,
                            since=since_utc,
                        )
                    inserted = len(inserted_ids)
                    human_rows = inserted - bot_rows
                    if (sweep_flagged or referrer_flagged) and inserted_ids:
                        # Either rule may have flagged rows of this batch, rows
                        # stored earlier, or both; ask rather than infer.
                        human_rows = await conn.fetchval(
                            "SELECT COUNT(*) FROM affiliate_link_clicks "
                            "WHERE id = ANY($1::bigint[]) AND is_bot = false",
                            inserted_ids,
                        )

            # Roll per-code counts into affiliate_links.clicks (deterministic;
            # safe to re-run — it recomputes from affiliate_link_clicks). SQL
            # against the shared tables, never a modules.* import — the kernel
            # job talks to the DB (spinal cord), not module Python (#666).
            # Also when only a rule changed something: it takes rows OUT of
            # totals an earlier run already counted.
            if inserted or sweep_flagged or referrer_flagged:
                await self._rollup_clicks(pool)
            # Cap at the ingestion horizon too: AE visibility is not strictly
            # ordered, so a click written just before `max_ts` can surface
            # AFTER it, and an uncapped jump would step over it. `max_seen_ts` is
            # None only when NOTHING in the batch had a usable timestamp, in
            # which case the batch was unreadable anyway (`skipped_bad_ts`
            # raises a finding for exactly that).
            new_high_water = next_high_water(
                since=since_utc,
                observed_max=max_seen_ts,
                now=datetime.now(timezone.utc),
                lag_margin_seconds=lag_margin_seconds,
            )
            if new_high_water > since_utc:
                await self._update_high_water_mark(
                    pool, new_high_water.isoformat()
                )

            _emit_bad_timestamp_finding(skipped_bad_ts)

            return JobResult(
                ok=True,
                detail=(
                    f"synced {inserted} affiliate clicks "
                    f"({human_rows} human, {inserted - human_rows} bot; "
                    f"sweep flagged {sweep_flagged}, "
                    f"referrer rule flagged {referrer_flagged})"
                ),
                changes_made=inserted or sweep_flagged or referrer_flagged,
                metrics={
                    "rows_fetched": len(rows),
                    "rows_inserted": inserted,
                    # Of the rows inserted this run, after all three bot rules.
                    "rows_bot": inserted - human_rows,
                    "rows_human": human_rows,
                    # Rows the run rule flagged, stored earlier or just now.
                    "rows_sweep_flagged": sweep_flagged,
                    # Rows the referrer rule flagged, stored earlier or just now.
                    "rows_referrer_flagged": referrer_flagged,
                },
            )
        except Exception as e:
            logger.exception("[SYNC_AFFILIATE] insert pass failed: %s", describe_exception(e))
            return JobResult(ok=False, detail=describe_exception(e), changes_made=0)

    async def _rollup_clicks(self, pool: Any) -> None:
        """Recompute affiliate_links.clicks from affiliate_link_clicks.

        SQL against the shared tables (spinal cord) — the kernel job must not
        import the content module (kernel_purity_lint / poindexter#666). Best
        effort: a rollup hiccup must not fail an ingest that already inserted.
        """
        try:
            async with pool.acquire() as conn:
                # Unflagged rows only (poindexter#930): crawlers were 52% of
                # clicks, which roughly doubled every per-link total the
                # operator saw. The statements live beside the sweep so the
                # all-history backfill rolls up with the same ones.
                await rollup_affiliate_clicks(conn)
        except Exception as e:  # noqa: BLE001 — rollup is best-effort
            logger.warning("[SYNC_AFFILIATE] click rollup failed: %s", describe_exception(e))

    async def _update_high_water_mark(self, pool: Any, value: str) -> None:
        """Persist the new high-water mark. Wrapped so a write hiccup doesn't
        escape the job — a stale watermark just re-pulls a few seconds of data,
        which the insert-time dedup absorbs."""
        try:
            async with pool.acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO app_settings
                        (key, value, category, description, is_active, is_secret)
                    VALUES (
                        $1, $2, 'cloudflare',
                        'High-water mark (ISO-8601 UTC) for the '
                        'sync_affiliate_clicks job — advanced after each batch.',
                        true, false
                    )
                    ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value
                    """,
                    _WATERMARK_KEY,
                    value,
                )
        except Exception as e:
            logger.warning(
                "[SYNC_AFFILIATE] failed to update high-water mark (%s): %s", value, describe_exception(e)
            )


__all__ = ["SyncAffiliateClicksJob", "_row_to_click"]
