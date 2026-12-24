"""Flag ``/go`` clicks whose referrer is one a browser does not send.

The third bot rule on ``affiliate_link_clicks``, after the user agent
(``sync_affiliate_clicks._classify_bot``) and the run
(``services/affiliate_click_sweep.py``). Those two left 951 rows unflagged
between 2026-10-01 and 2026-12-23, and 308 of them named a "page" that cannot
have held a link:

* **The site's own origin with no path** (``https://www.gladlabs.io``), 243
  rows. A browser's origin-only referrer always ends in ``/``; the bare form
  is a header somebody typed. 220 of them were one link fetched about every
  six hours from a different country each time. ``referrer:no_path``.
* **A redirect URL** (``.../go/<code>``), 37 rows. The redirect answers 302 and
  never renders, so nothing was clicked on it. ``referrer:redirect_url``.
* **A host that only redirects**, 28 rows naming the apex, which answers every
  path with a 308 to ``www``. Whether a second host renders pages is a fact
  about one install, so this shape is a list the operator fills
  (``affiliate_click_bot_referrer_hosts``), empty by default.
  ``referrer:blocklist``.

Only the referrer's shape is read. A click with **no** referrer is never
flagged here: a link opened from an email or a feed reader arrives the same
way, and there is no shape to read. Another site's bare origin is left alone
too; only this site's own is measured evidence.

Unlike the run rule this one reads every unflagged row each time, not just
rows at or after the ingest's lower bound. The statement is one cheap pass,
and it is what makes a host the operator lists later apply to the rows that
made them list it (the page-views referrer rule,
``flag_bot_page_views._REFERRER_UPDATE``, does the same).

Flagging is monotonic. To reopen after removing a host::

    UPDATE affiliate_link_clicks SET is_bot = false, bot_reason = NULL
    WHERE bot_reason = 'referrer:blocklist';

Design: ``docs/architecture/affiliate-click-bot-flag.md``.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

REASON_NO_PATH = "referrer:no_path"
REASON_REDIRECT_URL = "referrer:redirect_url"
REASON_BLOCKLIST = "referrer:blocklist"

ENABLED_KEY = "affiliate_click_referrer_rule_enabled"
BLOCKED_HOSTS_KEY = "affiliate_click_bot_referrer_hosts"

# $1 the site's origin, lowercased ('' = not checked)
# $2 the prefix every redirect URL starts with ('' = not checked)
# $3 hosts that never render a page (empty = not checked)
# $4-$6 the reason recorded for each shape
#
# The '' guards are load-bearing: every referrer starts with the empty string.
# A NULL referrer makes all three tests NULL, so it is never matched.
# When a row has two shapes the reason is the one that holds on any install,
# ahead of the one an operator configured.
_REFERRER_UPDATE = """
UPDATE affiliate_link_clicks c
SET is_bot = true,
    bot_reason = CASE
        WHEN $1::text <> '' AND lower(c.referrer) = $1::text THEN $4::text
        WHEN $2::text <> '' AND starts_with(c.referrer, $2::text) THEN $5::text
        ELSE $6::text
    END
WHERE c.is_bot = false
  AND (
       ($1::text <> '' AND lower(c.referrer) = $1::text)
    OR ($2::text <> '' AND starts_with(c.referrer, $2::text))
    OR lower(split_part(split_part(c.referrer, '://', 2), '/', 1))
         = ANY($3::text[])
  )
"""


def _absolute(url: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme.lower() in ("http", "https") and bool(parts.netloc)


def site_origin(site_url: str | None) -> str:
    """``scheme://host[:port]`` of ``site_url``, lowercased; '' if it has none."""
    text = (site_url or "").strip()
    if not _absolute(text):
        return ""
    parts = urlsplit(text)
    return f"{parts.scheme}://{parts.netloc}".lower()


def redirect_prefix(site_url: str | None, redirect_base: str | None) -> str:
    """The prefix every redirect URL of this install starts with, or ''.

    ``/go`` under the site gives ``<site_url>/go/``, the same string the
    ``affiliate_link_clicks_human`` view excludes from ``from_site_page``. A
    redirect base on its own host gives that host plus ``/``. Anything else
    (unset, a bare ``/``, a relative word) gives '', which switches the shape
    off rather than matching everything.
    """
    base = (redirect_base or "").strip()
    if _absolute(base):
        return base.rstrip("/") + "/"
    site = (site_url or "").strip()
    path = base.rstrip("/")
    if not path.startswith("/") or not _absolute(site):
        return ""
    return site.rstrip("/") + path + "/"


def parse_blocked_hosts(raw: str | None) -> list[str]:
    """The comma-separated setting as bare lowercase hosts.

    A pasted URL is reduced to its host. ``www.`` is kept: the apex and
    ``www`` are different hosts, and the reason to list one is that it is not
    the other. (``beacon_bot_referrer_hosts`` strips it, because referrer spam
    forges a whole site.)
    """
    hosts: list[str] = []
    for item in (raw or "").split(","):
        host = item.strip().lower()
        if "://" in host:
            host = host.split("://", 1)[1]
        host = host.split("/", 1)[0]
        if host and host not in hosts:
            hosts.append(host)
    return hosts


@dataclass(frozen=True)
class ReferrerRuleSettings:
    enabled: bool
    site_origin: str
    redirect_prefix: str
    blocked_hosts: list[str] = field(default_factory=list)


def read_referrer_rule_settings(get: Callable[[str], Any]) -> ReferrerRuleSettings:
    """Read the rule's settings through ``get(key)``.

    The switch takes its seeded default when absent. ``site_url`` and
    ``affiliate_redirect_base_url`` are read as they are: an install without
    them has nothing to compare a referrer against, and the matching shapes
    are simply not checked.
    """
    from poindexter.services.settings_defaults import DEFAULTS

    def _text(key: str) -> str:
        raw = get(key)
        return "" if raw is None else str(raw).strip()

    site_url = _text("site_url")
    return ReferrerRuleSettings(
        enabled=(_text(ENABLED_KEY) or DEFAULTS[ENABLED_KEY]).lower() == "true",
        site_origin=site_origin(site_url),
        redirect_prefix=redirect_prefix(site_url, _text("affiliate_redirect_base_url")),
        blocked_hosts=parse_blocked_hosts(_text(BLOCKED_HOSTS_KEY)),
    )


def _rowcount(status: Any) -> int:
    """Parse asyncpg's ``UPDATE N`` command tag."""
    try:
        return int(str(status).split()[-1])
    except (ValueError, IndexError):
        return 0


async def flag_unbrowserlike_referrers(
    conn: Any,
    *,
    site_origin: str,
    redirect_prefix: str,
    blocked_hosts: list[str],
) -> int:
    """Flag every unflagged click with one of the three shapes; return how many.

    '' or an empty list leaves that shape unchecked. With all three empty the
    statement cannot match and is not sent.
    """
    if not site_origin and not redirect_prefix and not blocked_hosts:
        return 0
    status = await conn.execute(
        _REFERRER_UPDATE,
        site_origin,
        redirect_prefix,
        blocked_hosts,
        REASON_NO_PATH,
        REASON_REDIRECT_URL,
        REASON_BLOCKLIST,
    )
    return _rowcount(status)


__all__ = [
    "BLOCKED_HOSTS_KEY",
    "ENABLED_KEY",
    "REASON_BLOCKLIST",
    "REASON_NO_PATH",
    "REASON_REDIRECT_URL",
    "ReferrerRuleSettings",
    "flag_unbrowserlike_referrers",
    "parse_blocked_hosts",
    "read_referrer_rule_settings",
    "redirect_prefix",
    "site_origin",
]
