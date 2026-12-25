"""Handler: ``tap.youtube_search_terms`` — what people typed into YouTube search.

Earned 2026-12-24. The bulk traffic report names the search term in
``traffic_source_detail``, and the "Top YouTube search terms" panel read it
there. YouTube leaves that column blank for this channel: 2,004 search rows in
ten weeks, none with a term, so the panel had been empty since the day it was
added. The YouTube **Analytics** API does return terms, for the same token and
the same ``yt-analytics.readonly`` scope.

## Why one long window, not a row per day

YouTube withholds terms with few views, judged over the window you ask for.
Measured on this channel the same evening: 28 separate days gave 6 terms, one
28-day window gave 5, and one 12-week window filled all 25 slots. So each run
asks once for ``config.window_days`` (90) and stores the answer as that day's
**snapshot**. Snapshots overlap: read the newest one, never a sum of several
(``services/youtube_performance.py`` and the board both do).

Terms cover only part of the search views, for the same reason. The rest have
no name.

## Per-tap config (``external_taps.config``)

- ``window_days``: how far back each snapshot looks. Default 90.
- ``lag_days``: YouTube's numbers trail by about two days, so the window ends
  this many days ago. Default 2.
- ``max_terms``: terms per snapshot. Default 25, which is also YouTube's
  ceiling for this dimension.
- ``metrics_mapping``: the ``external_metrics_writer`` mapping, keyed
  ``search_terms``.
"""

from __future__ import annotations

import asyncio
import datetime as _dt
import logging
from typing import Any

from poindexter.services.integrations import registry
from poindexter.services.integrations.handlers.tap_youtube_reporting import (
    _RECONSENT,
    _as_dict,
    classify_google_error,
)
from poindexter.services.integrations.registry import register_handler

logger = logging.getLogger(__name__)

STREAM = "search_terms"
DEFAULT_WINDOW_DAYS = 90
DEFAULT_LAG_DAYS = 2
#: ``insightTrafficSourceDetail`` accepts no more than 25 results
#: (developers.google.com/youtube/analytics/channel_reports).
MAX_TERMS = 25


def _query_blocking(credentials: Any, start: str, end: str, max_terms: int) -> list[list[Any]]:
    from googleapiclient.discovery import build  # type: ignore[import-not-found]

    service = build("youtubeAnalytics", "v2", credentials=credentials, cache_discovery=False)
    response = service.reports().query(
        ids="channel==MINE",
        startDate=start,
        endDate=end,
        metrics="views,estimatedMinutesWatched",
        dimensions="insightTrafficSourceDetail",
        filters="insightTrafficSourceType==YT_SEARCH",
        sort="-views",
        maxResults=max_terms,
    ).execute()
    return list(response.get("rows") or [])


def _explain(exc: Exception) -> RuntimeError | None:
    kind = classify_google_error(exc)
    if kind == "scope":
        return RuntimeError(
            f"YouTube token lacks the analytics scope, which search terms need. "
            f"{_RECONSENT} Google said: {str(exc)[:500]}"
        )
    if kind == "api_disabled":
        return RuntimeError(
            "The YouTube Analytics API is not enabled for this OAuth client's Google Cloud "
            "project. Enable it under APIs & Services → Library → 'YouTube Analytics API' "
            f"(a separate switch from the Reporting API). Google said: {str(exc)[:500]}"
        )
    return None


@register_handler("tap", "youtube_search_terms")
async def youtube_search_terms(
    payload: Any,
    *,
    site_config: Any,
    row: dict[str, Any],
    pool: Any,
) -> dict[str, Any]:
    """Store one snapshot of the channel's top YouTube search terms."""
    if pool is None:
        raise RuntimeError("tap.youtube_search_terms: pool unavailable")
    config = _as_dict(row.get("config"))
    if not isinstance((config.get("metrics_mapping") or {}).get(STREAM), dict):
        raise ValueError(
            f"tap.youtube_search_terms: config.metrics_mapping has no entry for "
            f"{STREAM!r}, so nothing would be written"
        )
    window_days = max(1, int(config.get("window_days") or DEFAULT_WINDOW_DAYS))
    lag_days = max(0, int(config.get("lag_days", DEFAULT_LAG_DAYS)))
    max_terms = min(MAX_TERMS, max(1, int(config.get("max_terms") or MAX_TERMS)))

    from poindexter.services.publish_adapters.youtube import YouTubePublishAdapter

    adapter = YouTubePublishAdapter(site_config=site_config)
    ready, reason, secrets = await adapter._check_gating()
    if not ready:
        logger.info("[tap.youtube_search_terms] %s: skipped — %s", row.get("name"), reason)
        return {"records": 0, "reason": "youtube not set up on this install"}

    end = _dt.datetime.now(_dt.UTC).date() - _dt.timedelta(days=lag_days)
    start = end - _dt.timedelta(days=window_days - 1)
    try:
        rows = await asyncio.to_thread(
            _query_blocking, adapter._build_credentials(secrets),
            start.isoformat(), end.isoformat(), max_terms,
        )
    except Exception as exc:
        explained = _explain(exc)
        if explained is not None:
            raise explained from exc
        raise

    record_handler = row.get("record_handler") or "external_metrics_writer"
    written = 0
    for term, views, minutes in rows:
        record = {
            "date": end.isoformat(),
            "term": str(term),
            "window_days": window_days,
            "views": views,
            "watch_time_minutes": minutes,
        }
        result = await registry.dispatch(
            "tap", record_handler, {"stream": STREAM, "record": record},
            site_config=site_config, row=row, pool=pool,
        )
        if isinstance(result, dict):
            written += int(result.get("inserted", 0) or 0)
    logger.info(
        "[tap.youtube_search_terms] %s: %d term(s) over %s to %s",
        row.get("name"), len(rows), start, end,
    )
    return {"records": written, "terms": len(rows)}
