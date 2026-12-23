"""Migration 20261223_063702: flag affiliate click sweeps and add from_site_page to the human view

Two changes to how ``affiliate_link_clicks`` is read. Nothing is deleted and
no column is added to the table.

**1. Backfill the run rule over history.** ``sync_affiliate_clicks`` labelled a
click as a bot from its user agent alone, so a crawler that presents a
browser's user agent was stored as a person. Measured on prod 2026-12-23: of
the 3,054 rows the user-agent rule had passed, 1,374 belong to a run in which
one (user agent, country) followed more than three different ``/go`` links
inside 24 hours, and all 19 links were "clicked" every day against about 10
human page views a day. From this release the job applies the run rule after
every ingest (``services/affiliate_click_sweep.py``); this migration applies
the same statement once to the rows already stored, then re-rolls
``affiliate_links.clicks``.

The sweep is imported, not copied: its verdict depends only on the rows, so
the live rule and the backfill must be one statement or history is judged by a
different rule than new clicks. Thresholds come from ``app_settings`` when the
operator has set them and from ``settings_defaults.DEFAULTS`` otherwise (the
seeder runs after migrations, so on the first boot of this release the rows
are not there yet).

**2. ``affiliate_link_clicks_human.from_site_page``.** The view gains one
boolean: the click's referrer is a page of this site, i.e. it starts with
``site_url`` plus ``/`` and is not itself a redirect URL under
``affiliate_redirect_base_url``. It classifies the referrer's SHAPE and flags
nothing. It exists because the rows the two bot rules leave are still mostly
not readers, and the panel needs a narrower count to show beside the total:

- 459 of the 951 left since 2026-10-01 carry no referrer at all;
- 243 carry ``https://www.gladlabs.io`` with no trailing slash, which no
  browser sends (an origin-only referrer always ends in ``/``): 220 of them
  are one link fetched at about 01:05, 07:05, 13:05 and 19:05 UTC from a
  different country each time;
- 37 name another ``/go`` URL as the page they came from;
- 28 name the apex host, which answers every path with a 308 to ``www`` and
  so never renders a page that could hold a link;
- 1 came from a search engine.

``from_site_page`` is the remaining 183. It is an upper bound, not a count of
readers: 171 of those name ``/referrals`` from 125 user agents in 54
countries, and the page-view beacon does not cover that page, so there is no
view count to hold them against.
"""

from __future__ import annotations

import logging

from poindexter.services.affiliate_click_sweep import (
    SETTING_KEYS,
    read_sweep_settings,
    rollup_affiliate_clicks,
    sweep_affiliate_click_bots,
)

logger = logging.getLogger(__name__)

# The column is appended, so CREATE OR REPLACE VIEW keeps the seven existing
# ones in place for every reader that names them.
#
# ``s`` reads the two settings once. ``base`` is site_url without a trailing
# slash; a missing or empty site_url gives '', no referrer starts with a bare
# '/', and every row reads false. The IS NOT NULL test is what keeps that
# false rather than NULL, which would drop a row out of both halves of a
# panel that splits on the column. ``go`` is used only when it is a path: an
# absolute redirect base is not under the site, so it has nothing to exclude.
_VIEW_SQL = """
CREATE OR REPLACE VIEW affiliate_link_clicks_human AS
SELECT c.id, c.code, c.post_slug, c.referrer, c.country, c.user_agent,
       c.created_at,
       (
         c.referrer IS NOT NULL
         AND starts_with(c.referrer, s.base || '/')
         AND NOT (
           s.go LIKE '/%'
           AND starts_with(c.referrer, s.base || rtrim(s.go, '/') || '/')
         )
       ) AS from_site_page
FROM affiliate_link_clicks c
CROSS JOIN (
    SELECT
      rtrim(COALESCE(
        (SELECT value FROM app_settings WHERE key = 'site_url'), ''
      ), '/') AS base,
      COALESCE(
        (SELECT value FROM app_settings
         WHERE key = 'affiliate_redirect_base_url'), ''
      ) AS go
) s
WHERE c.is_bot = FALSE
"""

# down() cannot use CREATE OR REPLACE: Postgres refuses to drop a column that
# way, so the view is dropped and recreated in its 20260728_024610 shape.
_OLD_VIEW_SQL = """
CREATE VIEW affiliate_link_clicks_human AS
SELECT id, code, post_slug, referrer, country, user_agent, created_at
FROM affiliate_link_clicks WHERE is_bot = FALSE
"""


async def up(pool) -> None:
    """Replace the view, flag stored runs, re-roll the per-link totals."""
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute(_VIEW_SQL)

            rows = await conn.fetch(
                "SELECT key, value FROM app_settings WHERE key = ANY($1::text[])",
                list(SETTING_KEYS),
            )
            settings = read_sweep_settings({r["key"]: r["value"] for r in rows}.get)
            if not settings.enabled:
                logger.info(
                    "Migration 20261223_063702: affiliate_click_sweep_enabled "
                    "is off; view replaced, no rows flagged"
                )
                return

            flagged = await sweep_affiliate_click_bots(
                conn,
                window_hours=settings.window_hours,
                max_distinct_codes=settings.max_distinct_codes,
                since=None,
            )
            await rollup_affiliate_clicks(conn)
    logger.info(
        "Migration 20261223_063702: flagged %d stored affiliate click(s) as "
        "part of a run (window %dh, more than %d links)",
        flagged, settings.window_hours, settings.max_distinct_codes,
    )


async def down(pool) -> None:
    """Restore the seven-column view. The flags stay.

    Un-flagging is a choice about data, not about schema: the rows keep
    ``bot_reason = 'sweep:ua_distinct_codes'``, and the statement that clears
    them is in ``docs/architecture/affiliate-click-bot-flag.md``.
    """
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute("DROP VIEW IF EXISTS affiliate_link_clicks_human")
            await conn.execute(_OLD_VIEW_SQL)
    logger.info("Migration 20261223_063702: reverted the view")
