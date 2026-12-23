"""Flag crawler sweeps in ``affiliate_link_clicks`` and roll up what is left.

``sync_affiliate_clicks`` labels a click as a bot from its user agent alone, so
a crawler that presents a browser's user agent is stored as a person. Measured
on 2026-12-23: of 1,960 rows the user-agent rule had passed since 2026-10-01,
1,009 belonged to a run in which one (user agent, country) followed four or
more different ``/go`` links inside a day, 399 of them in hours where it
followed all 19. Every link was "clicked" every day, against about 10 human
page views a day.

One click cannot show that. A run can: a post carries at most
``affiliate_max_links_per_post`` links, so a reader has little reason to follow
more than that many different links in a day, while a crawler that renders the
referrals page follows every one. This is the click-side twin of the
page-views path sweep (``services/jobs/flag_bot_page_views.py``,
``sweep:ua_distinct_paths``).

Three choices differ from that sweep, each on purpose:

* **Grouped by user agent AND country.** A bare user-agent string is shared by
  unrelated readers (the current Chrome on Windows is most of them), and
  readers are the scarce thing here. Country is the only other signal the
  redirect Worker records.
* **Windows end at a click, not at ``now()``.** A row is flagged when some
  window of ``window_hours`` ending at one of its group's clicks holds more
  than ``max_distinct_codes`` different codes. That makes the sweep a function
  of the rows alone: an ingest that catches up after an outage, or the
  all-history backfill (``since=None``), reaches the same verdicts the
  five-minute job would have.
* **Flagged rows keep counting.** The page-views sweep counts unflagged rows
  only, so a crawler restarts from zero after each flag. Here every row of the
  group in the window counts, whatever its flag, and a crawler that comes back
  for one more link inside the window is still the crawler.

Flagging is monotonic: the sweep sets ``is_bot`` on unflagged rows and never
clears one. To reopen after raising the cap::

    UPDATE affiliate_link_clicks SET is_bot = false, bot_reason = NULL
    WHERE bot_reason = 'sweep:ua_distinct_codes';

then run the sweep again. Design: ``docs/architecture/affiliate-click-bot-flag.md``.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

SWEEP_REASON = "sweep:ua_distinct_codes"

ENABLED_KEY = "affiliate_click_sweep_enabled"
WINDOW_HOURS_KEY = "affiliate_click_sweep_window_hours"
MAX_DISTINCT_CODES_KEY = "affiliate_click_sweep_max_distinct_codes"
SETTING_KEYS = (ENABLED_KEY, WINDOW_HOURS_KEY, MAX_DISTINCT_CODES_KEY)

# $1 since (timestamptz, NULL = all history), $2 window hours, $3 the cap,
# $4 the reason to record.
#
# ``runs`` finds every click (at or after $1) that ends a window holding more
# than the cap; the UPDATE flags the unflagged rows of that group inside that
# window. The count deliberately has no ``is_bot`` filter (see the module
# docstring), and both sides compare with IS NOT DISTINCT FROM so a group
# whose country is NULL still groups with itself.
_SWEEP_UPDATE = """
WITH runs AS (
    SELECT DISTINCT e.user_agent, e.country, e.created_at AS run_end
    FROM affiliate_link_clicks e
    WHERE ($1::timestamptz IS NULL OR e.created_at >= $1)
      AND (
        SELECT COUNT(DISTINCT w.code)
        FROM affiliate_link_clicks w
        WHERE w.user_agent IS NOT DISTINCT FROM e.user_agent
          AND w.country IS NOT DISTINCT FROM e.country
          AND w.created_at > e.created_at - make_interval(hours => $2)
          AND w.created_at <= e.created_at
      ) > $3
)
UPDATE affiliate_link_clicks c
SET is_bot = true, bot_reason = $4
FROM runs r
WHERE c.is_bot = false
  AND c.user_agent IS NOT DISTINCT FROM r.user_agent
  AND c.country IS NOT DISTINCT FROM r.country
  AND c.created_at > r.run_end - make_interval(hours => $2)
  AND c.created_at <= r.run_end
"""

# Recompute, never increment: the ingest re-pulls an overlap every cycle and
# the sweep flags rows after they were first counted.
_ROLLUP_COUNTED = """
UPDATE affiliate_links a SET clicks = c.n, updated_at = now()
FROM (
    SELECT code, COUNT(*) AS n FROM affiliate_link_clicks_human GROUP BY code
) c
WHERE a.code = c.code AND a.clicks <> c.n
"""

# A link whose only clicks are flagged has no row in the view at all, so the
# statement above can never reach it; without this it keeps a stale total.
_ROLLUP_ZERO = """
UPDATE affiliate_links a SET clicks = 0, updated_at = now()
WHERE a.clicks <> 0
  AND NOT EXISTS (
    SELECT 1 FROM affiliate_link_clicks_human h WHERE h.code = a.code
  )
"""


@dataclass(frozen=True)
class SweepSettings:
    enabled: bool
    window_hours: int
    max_distinct_codes: int


def read_sweep_settings(get: Callable[[str], Any]) -> SweepSettings:
    """Read the three sweep settings through ``get(key)``.

    A key that is absent or blank takes its seeded default from
    ``settings_defaults.DEFAULTS``, so no number is written here. A value that
    is present but unusable raises ``ValueError`` naming the key: a cap nobody
    chose must not be applied quietly, and a cap of 0 would flag every click.
    """
    from poindexter.services.settings_defaults import DEFAULTS

    def _value(key: str) -> str:
        raw = get(key)
        text = "" if raw is None else str(raw).strip()
        return text or DEFAULTS[key]

    def _positive_int(key: str) -> int:
        text = _value(key)
        try:
            number = int(text)
        except ValueError:
            raise ValueError(f"{key}={text!r} is not a whole number") from None
        if number < 1:
            raise ValueError(f"{key}={text!r} must be at least 1")
        return number

    return SweepSettings(
        enabled=_value(ENABLED_KEY).lower() == "true",
        window_hours=_positive_int(WINDOW_HOURS_KEY),
        max_distinct_codes=_positive_int(MAX_DISTINCT_CODES_KEY),
    )


def _rowcount(status: Any) -> int:
    """Parse asyncpg's ``UPDATE N`` command tag."""
    try:
        return int(str(status).split()[-1])
    except (ValueError, IndexError):
        return 0


async def sweep_affiliate_click_bots(
    conn: Any,
    *,
    window_hours: int,
    max_distinct_codes: int,
    since: datetime | None,
) -> int:
    """Flag every unflagged click that is part of a run; return how many.

    ``since`` bounds which windows are read: only those ending at a click at
    or after it. After an ingest that is the ingest's own lower bound, because
    a stored row can only join a run when a newer click of its group arrives.
    ``None`` reads all history.

    Both numbers must be at least 1: a cap of 0 would flag every click.
    """
    if window_hours < 1 or max_distinct_codes < 1:
        raise ValueError(
            "affiliate click sweep needs window_hours >= 1 and "
            f"max_distinct_codes >= 1, got {window_hours} and {max_distinct_codes}"
        )
    status = await conn.execute(
        _SWEEP_UPDATE, since, window_hours, max_distinct_codes, SWEEP_REASON
    )
    return _rowcount(status)


async def rollup_affiliate_clicks(conn: Any) -> None:
    """Set ``affiliate_links.clicks`` to each link's unflagged click count."""
    await conn.execute(_ROLLUP_COUNTED)
    await conn.execute(_ROLLUP_ZERO)


__all__ = [
    "ENABLED_KEY",
    "MAX_DISTINCT_CODES_KEY",
    "SETTING_KEYS",
    "SWEEP_REASON",
    "WINDOW_HOURS_KEY",
    "SweepSettings",
    "read_sweep_settings",
    "rollup_affiliate_clicks",
    "sweep_affiliate_click_bots",
]
