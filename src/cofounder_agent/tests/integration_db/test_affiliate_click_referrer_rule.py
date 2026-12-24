"""The affiliate referrer rule flags a referrer no browser sends, and no other.

Real Postgres: the rule is one UPDATE. Each test owns its rows (unique codes
and user agents) inside ``test_txn``; assertions read this test's rows only,
and a returned count is taken after a first pass has flagged whatever other
tests left behind.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from poindexter.services.affiliate_click_referrer_rule import (
    REASON_BLOCKLIST,
    REASON_NO_PATH,
    REASON_REDIRECT_URL,
    flag_unbrowserlike_referrers,
)
from poindexter.services.jobs.sync_affiliate_clicks import SyncAffiliateClicksJob

pytestmark = [
    pytest.mark.integration_db,
    pytest.mark.asyncio(loop_scope="session"),
]

T0 = datetime(2026, 11, 9, 12, 0, 0, tzinfo=timezone.utc)
SITE = "https://rule-test.example"
ORIGIN = SITE
GO = f"{SITE}/go/"
APEX = "apex.rule-test.example"


class _Rows:
    def __init__(self, conn: Any) -> None:
        self.conn = conn
        self.tag = uuid.uuid4().hex[:10]
        self._n = 0

    def code(self, n: int) -> str:
        return f"r{self.tag}-{n}"

    async def click(
        self,
        referrer: str | None,
        *,
        code: int = 0,
        is_bot: bool = False,
        bot_reason: str | None = None,
    ) -> int:
        """One click per user agent and per day, so the run rule (several
        links from one agent inside a day) can never be what flags it."""
        self._n += 1
        return await self.conn.fetchval(
            "INSERT INTO affiliate_link_clicks "
            "(code, referrer, country, user_agent, created_at, is_bot, bot_reason) "
            "VALUES ($1, $2, 'US', $3, $4, $5, $6) RETURNING id",
            self.code(code),
            referrer,
            f"Mozilla/5.0 (rule-test {self.tag} {self._n}) Chrome/154.0.0.0",
            T0 + timedelta(days=self._n),
            is_bot,
            bot_reason,
        )

    async def flag(self, click_id: int) -> tuple[bool, str | None]:
        row = await self.conn.fetchrow(
            "SELECT is_bot, bot_reason FROM affiliate_link_clicks WHERE id = $1",
            click_id,
        )
        return row["is_bot"], row["bot_reason"]


async def _rule(conn: Any, **overrides: Any) -> int:
    kwargs: dict[str, Any] = {
        "site_origin": ORIGIN,
        "redirect_prefix": GO,
        "blocked_hosts": [APEX],
    }
    kwargs.update(overrides)
    return await flag_unbrowserlike_referrers(conn, **kwargs)


HUMAN = (False, None)


# --- the three shapes --------------------------------------------------------


async def test_the_sites_own_origin_without_a_path_is_not_a_browser(test_txn) -> None:
    """An origin-only referrer always ends in '/'. The bare origin is a header
    somebody typed."""
    await _rule(test_txn)
    r = _Rows(test_txn)
    bare = await r.click(ORIGIN)
    shouting = await r.click("HTTPS://Rule-Test.Example")
    home = await r.click(f"{SITE}/")
    page = await r.click(f"{SITE}/referrals")

    flagged = await _rule(test_txn)

    assert flagged == 2
    assert await r.flag(bare) == (True, REASON_NO_PATH)
    assert await r.flag(shouting) == (True, REASON_NO_PATH)
    assert await r.flag(home) == HUMAN
    assert await r.flag(page) == HUMAN
    assert REASON_NO_PATH == "referrer:no_path"


async def test_another_sites_bare_origin_is_left_alone(test_txn) -> None:
    """Only this site's own origin is measured evidence. What another site's
    app or client puts in the header is not ours to judge."""
    r = _Rows(test_txn)
    other = await r.click("https://elsewhere.example")
    lookalike = await r.click(f"{ORIGIN}.evil.test")

    await _rule(test_txn)

    assert await r.flag(other) == HUMAN
    assert await r.flag(lookalike) == HUMAN


async def test_a_redirect_url_as_referrer_is_not_a_page(test_txn) -> None:
    """/go/<code> answers 302 and never renders, so no link was clicked on it."""
    r = _Rows(test_txn)
    self_ref = await r.click(f"{GO}some-code")
    # A page whose path merely starts with the same letters is a page.
    page = await r.click(f"{SITE}/gopher-holes")
    bare_go = await r.click(f"{SITE}/go")

    await _rule(test_txn)

    assert await r.flag(self_ref) == (True, REASON_REDIRECT_URL)
    assert await r.flag(page) == HUMAN
    assert await r.flag(bare_go) == HUMAN
    assert REASON_REDIRECT_URL == "referrer:redirect_url"


async def test_a_listed_host_is_flagged_and_only_that_host(test_txn) -> None:
    """The operator lists a host that only redirects (here the apex). Its
    sibling with a prefix is a different host and stays."""
    r = _Rows(test_txn)
    apex_page = await r.click(f"https://{APEX}/referrals")
    apex_home = await r.click(f"https://{APEX}/")
    apex_shout = await r.click(f"https://{APEX.upper()}/referrals")
    sibling = await r.click(f"https://www.{APEX}/referrals")
    suffix = await r.click(f"https://not{APEX}/referrals")

    await _rule(test_txn)

    assert await r.flag(apex_page) == (True, REASON_BLOCKLIST)
    assert await r.flag(apex_home) == (True, REASON_BLOCKLIST)
    assert await r.flag(apex_shout) == (True, REASON_BLOCKLIST)
    assert await r.flag(sibling) == HUMAN
    assert await r.flag(suffix) == HUMAN
    assert REASON_BLOCKLIST == "referrer:blocklist"


# --- what it must leave ------------------------------------------------------


async def test_a_click_with_no_referrer_is_never_flagged(test_txn) -> None:
    """A link opened from an email arrives with no referrer. The rule reads
    the referrer's shape, and there is no shape to read."""
    r = _Rows(test_txn)
    none = await r.click(None)
    search = await r.click("https://www.google.com/")

    await _rule(test_txn)

    assert await r.flag(none) == HUMAN
    assert await r.flag(search) == HUMAN


async def test_an_unset_argument_switches_its_shape_off(test_txn) -> None:
    """'' and [] mean "not checked". An install with no site_url must not have
    every referrer match an empty prefix."""
    r = _Rows(test_txn)
    ids = [
        await r.click(ORIGIN),
        await r.click(f"{GO}some-code"),
        await r.click(f"https://{APEX}/referrals"),
        await r.click(f"{SITE}/referrals"),
        await r.click(""),
    ]

    await _rule(test_txn, site_origin="", redirect_prefix="", blocked_hosts=[])

    assert [await r.flag(i) for i in ids] == [HUMAN] * 5


async def test_each_shape_is_checked_on_its_own(test_txn) -> None:
    r = _Rows(test_txn)
    bare = await r.click(ORIGIN)
    self_ref = await r.click(f"{GO}some-code")
    apex = await r.click(f"https://{APEX}/referrals")

    await _rule(test_txn, redirect_prefix="", blocked_hosts=[])
    assert [await r.flag(i) for i in (bare, self_ref, apex)] == [
        (True, REASON_NO_PATH), HUMAN, HUMAN,
    ]

    # An empty origin is "not checked", not "matches an empty referrer".
    empty = await r.click("")
    await _rule(test_txn, site_origin="", blocked_hosts=[])
    assert await r.flag(self_ref) == (True, REASON_REDIRECT_URL)
    assert await r.flag(apex) == HUMAN
    assert await r.flag(empty) == HUMAN

    await _rule(test_txn, site_origin="", redirect_prefix="")
    assert await r.flag(apex) == (True, REASON_BLOCKLIST)


async def test_an_existing_flag_keeps_its_reason(test_txn) -> None:
    r = _Rows(test_txn)
    crawler = await r.click(ORIGIN, is_bot=True, bot_reason="ua:pattern")

    await _rule(test_txn)

    assert await r.flag(crawler) == (True, "ua:pattern")


async def test_a_redirect_url_on_a_listed_host_reports_the_redirect(test_txn) -> None:
    """Two shapes at once: the reason names the one that holds on any install
    over the one an operator configured."""
    r = _Rows(test_txn)
    both = await r.click(f"https://{APEX}/go/some-code")

    await _rule(test_txn, redirect_prefix=f"https://{APEX}/go/")

    assert await r.flag(both) == (True, REASON_REDIRECT_URL)


# --- the job -----------------------------------------------------------------


class _TxnPool:
    """Hands the job the test's own connection; its transaction is a savepoint."""

    def __init__(self, conn: Any) -> None:
        self._conn = conn

    def acquire(self) -> _TxnPool:
        return self

    async def __aenter__(self) -> Any:
        return self._conn

    async def __aexit__(self, *exc: Any) -> bool:
        return False


class _SiteConfig:
    def __init__(self, values: dict[str, str]) -> None:
        self._values = values

    def get(self, key: str, default: Any = None) -> Any:
        return self._values.get(key, default)

    async def get_secret(self, key: str, default: str = "") -> str:
        return self._values.get(key, default)


def _job_config(**settings: str) -> dict[str, Any]:
    values = {
        "cloudflare_account_id": "acct-test",
        "cloudflare_analytics_api_token": "token-test",
        "site_url": SITE,
        "affiliate_redirect_base_url": "/go",
        "affiliate_click_referrer_rule_enabled": "true",
        "affiliate_click_bot_referrer_hosts": APEX,
    }
    values.update(settings)
    return {"_site_config": _SiteConfig(values)}


def _serve(monkeypatch: pytest.MonkeyPatch, rows: list[dict[str, str]]) -> None:
    import httpx

    class _Response:
        status_code = 200
        text = ""

        def json(self) -> dict[str, Any]:
            return {"data": rows}

    class _Client:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> _Client:
            return self

        async def __aexit__(self, *exc: Any) -> bool:
            return False

        async def post(self, *args: Any, **kwargs: Any) -> _Response:
            return _Response()

    monkeypatch.setattr(httpx, "AsyncClient", _Client)


def _ae_row(code: str, tag: str, n: int, referrer: str) -> dict[str, str]:
    return {
        "code": code,
        "referrer": referrer,
        "country": "US",
        "user_agent": f"Mozilla/5.0 (rule-job {tag} {n}) Chrome/154.0.0.0",
        "created_at": (T0 + timedelta(minutes=n)).strftime("%Y-%m-%d %H:%M:%S"),
    }


async def _rewind_watermark(conn: Any) -> None:
    await conn.execute(
        "INSERT INTO app_settings (key, value, category, description) "
        "VALUES ('affiliate_clicks_last_sync', $1, 'testing', 'referrer rule test') "
        "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
        (T0 - timedelta(days=1)).isoformat(),
    )


async def _link(conn: Any, code: str, clicks: int = 0) -> None:
    await conn.execute(
        "INSERT INTO affiliate_links (code, url, clicks) VALUES ($1, $2, $3)",
        code, f"https://example.com/{code}", clicks,
    )


async def _link_clicks(conn: Any, code: str) -> int:
    return await conn.fetchval("SELECT clicks FROM affiliate_links WHERE code = $1", code)


async def _reasons(conn: Any, code: str) -> list[str | None]:
    rows = await conn.fetch(
        "SELECT bot_reason FROM affiliate_link_clicks WHERE code = $1 "
        "ORDER BY created_at, id",
        code,
    )
    return [row["bot_reason"] for row in rows]


async def test_job_flags_each_shape_as_it_arrives_and_rolls_up_without_them(
    test_txn, monkeypatch
) -> None:
    await _rule(test_txn)
    r = _Rows(test_txn)
    code = r.code(0)
    await _link(test_txn, code, clicks=50)
    batch = [
        _ae_row(code, r.tag, 0, ORIGIN),
        _ae_row(code, r.tag, 1, f"{GO}other-code"),
        _ae_row(code, r.tag, 2, f"https://{APEX}/referrals"),
        _ae_row(code, r.tag, 3, f"{SITE}/referrals"),
        _ae_row(code, r.tag, 4, ""),
    ]
    _serve(monkeypatch, batch)
    await _rewind_watermark(test_txn)

    result = await SyncAffiliateClicksJob().run(_TxnPool(test_txn), _job_config())

    assert result.ok is True, result.detail
    assert await _reasons(test_txn, code) == [
        REASON_NO_PATH, REASON_REDIRECT_URL, REASON_BLOCKLIST, None, None,
    ]
    assert await _link_clicks(test_txn, code) == 2
    assert result.metrics["rows_inserted"] == 5
    assert result.metrics["rows_referrer_flagged"] == 3
    assert result.metrics["rows_human"] == 2
    assert result.metrics["rows_bot"] == 3


async def test_job_applies_a_newly_listed_host_to_rows_already_stored(
    test_txn, monkeypatch
) -> None:
    """The operator names a host after looking at its rows. Those rows are
    history, older than anything the next ingest fetches: the rule reads every
    unflagged row, so the next batch that stores anything flags them and the
    per-link total drops."""
    r = _Rows(test_txn)
    old_code, new_code = r.code(0), r.code(1)
    await _link(test_txn, old_code)
    await _link(test_txn, new_code)
    stored = await test_txn.fetchval(
        "INSERT INTO affiliate_link_clicks "
        "(code, referrer, country, user_agent, created_at) "
        "VALUES ($1, $2, 'US', $3, $4) RETURNING id",
        old_code, f"https://{APEX}/referrals",
        f"Mozilla/5.0 (stored {r.tag}) Chrome/154.0.0.0", T0 - timedelta(days=90),
    )
    _serve(monkeypatch, [_ae_row(new_code, r.tag, 0, f"{SITE}/referrals")])

    await _rewind_watermark(test_txn)
    before = await SyncAffiliateClicksJob().run(
        _TxnPool(test_txn), _job_config(affiliate_click_bot_referrer_hosts="")
    )
    assert before.ok is True, before.detail
    assert await r.flag(stored) == HUMAN
    assert await _link_clicks(test_txn, old_code) == 1

    await _rewind_watermark(test_txn)
    after = await SyncAffiliateClicksJob().run(_TxnPool(test_txn), _job_config())

    assert after.ok is True, after.detail
    assert after.metrics["rows_inserted"] == 0
    assert await r.flag(stored) == (True, REASON_BLOCKLIST)
    assert await _link_clicks(test_txn, old_code) == 0
    assert await _link_clicks(test_txn, new_code) == 1


async def test_job_leaves_referrers_alone_when_the_rule_is_switched_off(
    test_txn, monkeypatch
) -> None:
    r = _Rows(test_txn)
    code = r.code(0)
    _serve(monkeypatch, [_ae_row(code, r.tag, 0, ORIGIN)])
    await _rewind_watermark(test_txn)

    result = await SyncAffiliateClicksJob().run(
        _TxnPool(test_txn), _job_config(affiliate_click_referrer_rule_enabled="false")
    )

    assert result.ok is True, result.detail
    assert await _reasons(test_txn, code) == [None]
    assert result.metrics["rows_referrer_flagged"] == 0


async def test_job_names_the_referrer_not_the_run_when_both_hold(
    test_txn, monkeypatch
) -> None:
    """One agent follows four links, each with the bare origin as referrer.
    Both rules hold. The row-level one is the harder evidence and is recorded;
    the run still counts those rows, so a fifth click with a clean referrer
    from the same agent is flagged as part of the run."""
    r = _Rows(test_txn)
    ua = f"Mozilla/5.0 (pair {r.tag}) Chrome/154.0.0.0"

    def row(n: int, referrer: str) -> dict[str, str]:
        made = _ae_row(r.code(n), r.tag, n, referrer)
        made["user_agent"] = ua
        return made

    _serve(monkeypatch, [row(n, ORIGIN) for n in range(4)] + [row(4, f"{SITE}/referrals")])
    await _rewind_watermark(test_txn)

    result = await SyncAffiliateClicksJob().run(_TxnPool(test_txn), _job_config())

    assert result.ok is True, result.detail
    rows = await test_txn.fetch(
        "SELECT bot_reason FROM affiliate_link_clicks WHERE user_agent = $1 "
        "ORDER BY created_at, id",
        ua,
    )
    assert [row["bot_reason"] for row in rows] == [REASON_NO_PATH] * 4 + [
        "sweep:ua_distinct_codes"
    ]
