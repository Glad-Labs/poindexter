"""The affiliate-click sweep flags a crawler's run of links and nothing else.

Real Postgres, because every rule under test is SQL: the windowed
``COUNT(DISTINCT code)`` grouped by user agent + country, the window-scoped
UPDATE, the ``affiliate_link_clicks_human`` view and the per-link roll-up.

Each test owns its rows (a unique user agent and unique codes) inside the
``test_txn`` transaction, which rolls back at teardown. The tier shares one
database, so nothing here deletes or counts a whole table: assertions read
this test's rows only, and a returned row count is measured against a first
sweep that has already flagged whatever other tests left behind.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from poindexter.services.affiliate_click_sweep import (
    SWEEP_REASON,
    rollup_affiliate_clicks,
    sweep_affiliate_click_bots,
)
from poindexter.services.jobs.sync_affiliate_clicks import SyncAffiliateClicksJob

pytestmark = [
    pytest.mark.integration_db,
    pytest.mark.asyncio(loop_scope="session"),
]

# A fixed instant: the sweep is a function of the rows, never of now().
T0 = datetime(2026, 11, 2, 12, 0, 0, tzinfo=timezone.utc)
WINDOW_HOURS = 24
MAX_CODES = 3


class _Rows:
    """One test's rows: a user agent and code prefix no other test shares."""

    def __init__(self, conn: Any) -> None:
        self.conn = conn
        self.tag = uuid.uuid4().hex[:10]
        self.ua = f"Mozilla/5.0 (sweep-test {self.tag}) Chrome/154.0.0.0"

    def code(self, n: int) -> str:
        return f"t{self.tag}-{n}"

    async def click(
        self,
        n: int,
        at: datetime,
        *,
        ua: str | None = None,
        country: str | None = "US",
        referrer: str | None = None,
        is_bot: bool = False,
        bot_reason: str | None = None,
    ) -> int:
        return await self.conn.fetchval(
            "INSERT INTO affiliate_link_clicks "
            "(code, referrer, country, user_agent, created_at, is_bot, bot_reason) "
            "VALUES ($1, $2, $3, $4, $5, $6, $7) RETURNING id",
            self.code(n), referrer, country, ua or self.ua, at, is_bot, bot_reason,
        )

    async def link(self, n: int, clicks: int = 0) -> None:
        await self.conn.execute(
            "INSERT INTO affiliate_links (code, url, clicks) VALUES ($1, $2, $3)",
            self.code(n), f"https://example.com/{self.code(n)}", clicks,
        )

    async def flags(self, ua: str | None = None) -> list[tuple[bool, str | None]]:
        rows = await self.conn.fetch(
            "SELECT is_bot, bot_reason FROM affiliate_link_clicks "
            "WHERE user_agent = $1 ORDER BY created_at, id",
            ua or self.ua,
        )
        return [(r["is_bot"], r["bot_reason"]) for r in rows]

    async def link_clicks(self, n: int) -> int:
        return await self.conn.fetchval(
            "SELECT clicks FROM affiliate_links WHERE code = $1", self.code(n)
        )


async def _sweep(conn: Any, **overrides: Any) -> int:
    kwargs: dict[str, Any] = {
        "window_hours": WINDOW_HOURS,
        "max_distinct_codes": MAX_CODES,
        "since": None,
    }
    kwargs.update(overrides)
    return await sweep_affiliate_click_bots(conn, **kwargs)


# --- the sweep ---------------------------------------------------------------


async def test_a_run_of_links_from_one_agent_is_flagged(test_txn) -> None:
    """Four different links in a few minutes: every row of the run is a bot."""
    await _sweep(test_txn)  # flag whatever other tests left, so the count is ours
    r = _Rows(test_txn)
    for n in range(4):
        await r.click(n, T0 + timedelta(seconds=10 * n))

    flagged = await _sweep(test_txn)

    assert flagged == 4
    assert await r.flags() == [(True, SWEEP_REASON)] * 4
    assert SWEEP_REASON == "sweep:ua_distinct_codes"


async def test_a_single_click_is_not_flagged(test_txn) -> None:
    r = _Rows(test_txn)
    await r.click(0, T0)

    await _sweep(test_txn)

    assert await r.flags() == [(False, None)]


async def test_the_cap_itself_is_allowed(test_txn) -> None:
    """Three links is every link one post can carry; the cap flags MORE than it."""
    r = _Rows(test_txn)
    for n in range(MAX_CODES):
        await r.click(n, T0 + timedelta(minutes=n))

    await _sweep(test_txn)

    assert await r.flags() == [(False, None)] * MAX_CODES


async def test_repeat_clicks_on_one_link_are_not_a_sweep(test_txn) -> None:
    """Distinct links are counted, not clicks: six clicks on two links stay."""
    r = _Rows(test_txn)
    for i in range(6):
        await r.click(i % 2, T0 + timedelta(minutes=i))

    await _sweep(test_txn)

    assert await r.flags() == [(False, None)] * 6


async def test_the_same_agent_in_another_country_is_someone_else(test_txn) -> None:
    """A bare user-agent string is shared by unrelated readers: two links from
    the US and two from Japan are two readers, not one four-link crawler."""
    r = _Rows(test_txn)
    await r.click(0, T0, country="US")
    await r.click(1, T0 + timedelta(minutes=1), country="US")
    await r.click(2, T0 + timedelta(minutes=2), country="JP")
    await r.click(3, T0 + timedelta(minutes=3), country="JP")

    await _sweep(test_txn)

    assert await r.flags() == [(False, None)] * 4


async def test_a_run_does_not_reach_other_agents_or_countries(test_txn) -> None:
    """Inside the crawler's own window: another agent in the same country, and
    the same agent string in another country, are other people."""
    r = _Rows(test_txn)
    person = f"Mozilla/5.0 (person {r.tag}) Firefox/156.0"
    await r.click(5, T0 - timedelta(hours=1), ua=person)
    await r.click(6, T0 - timedelta(minutes=30), country="JP")
    for n in range(4):
        await r.click(n, T0 + timedelta(seconds=n))
    await r.click(7, T0 + timedelta(seconds=2), ua=person)

    await _sweep(test_txn)

    assert await r.flags(person) == [(False, None)] * 2
    assert await r.flags() == [(False, None)] + [(True, SWEEP_REASON)] * 4


async def test_a_missing_country_groups_with_itself(test_txn) -> None:
    """NULL country must still group (IS NOT DISTINCT FROM), or a crawler that
    hides its country is never counted."""
    r = _Rows(test_txn)
    for n in range(4):
        await r.click(n, T0 + timedelta(seconds=n), country=None)

    await _sweep(test_txn)

    assert await r.flags() == [(True, SWEEP_REASON)] * 4


async def test_links_spread_wider_than_the_window_are_not_a_sweep(test_txn) -> None:
    """Four links, each more than a third of a day apart: no 24 h holds four."""
    r = _Rows(test_txn)
    for n in range(4):
        await r.click(n, T0 + timedelta(hours=9 * n))

    await _sweep(test_txn)

    assert await r.flags() == [(False, None)] * 4


async def test_only_the_rows_inside_the_window_are_flagged(test_txn) -> None:
    """The same agent's click two days earlier is left alone: the agent string
    alone is not an identity, so only the run itself is flagged."""
    r = _Rows(test_txn)
    await r.click(9, T0 - timedelta(days=2))
    for n in range(4):
        await r.click(n, T0 + timedelta(seconds=n))
    await r.click(8, T0 + timedelta(days=2))

    await _sweep(test_txn)

    assert await r.flags() == (
        [(False, None)] + [(True, SWEEP_REASON)] * 4 + [(False, None)]
    )


async def test_a_click_that_follows_a_flagged_run_is_flagged_too(test_txn) -> None:
    """A crawler that comes back inside the window for one more link is still
    the crawler. Rows already flagged keep counting toward the run: counting
    unflagged rows only would let it restart from zero after every flag."""
    r = _Rows(test_txn)
    for n in range(4):
        await r.click(n, T0 + timedelta(seconds=n))
    await _sweep(test_txn)
    late = T0 + timedelta(hours=5)
    await r.click(7, late)

    flagged = await _sweep(test_txn, since=late)

    assert flagged >= 1
    assert await r.flags() == [(True, SWEEP_REASON)] * 5


async def test_an_existing_flag_keeps_its_reason(test_txn) -> None:
    """The sweep only ever sets is_bot on unflagged rows; a row the user-agent
    rule already labelled keeps that label."""
    r = _Rows(test_txn)
    await r.click(0, T0, is_bot=True, bot_reason="ua:pattern")
    for n in range(1, 5):
        await r.click(n, T0 + timedelta(seconds=n))

    await _sweep(test_txn)

    assert await r.flags() == [(True, "ua:pattern")] + [(True, SWEEP_REASON)] * 4


async def test_since_limits_which_runs_are_looked_at(test_txn) -> None:
    """After an ingest only windows ending at or after the new rows are
    re-read; ``since=None`` is the all-history backfill."""
    r = _Rows(test_txn)
    for n in range(4):
        await r.click(n, T0 + timedelta(seconds=n))

    await _sweep(test_txn, since=T0 + timedelta(days=1))
    assert await r.flags() == [(False, None)] * 4

    await _sweep(test_txn, since=None)
    assert await r.flags() == [(True, SWEEP_REASON)] * 4


async def test_the_fourth_link_flags_the_three_already_stored(test_txn) -> None:
    """Three links arrive and are read as a person. The fourth arrives in a
    later batch: the window ending at it holds all four."""
    r = _Rows(test_txn)
    for n in range(3):
        await r.click(n, T0 + timedelta(minutes=n))
    await _sweep(test_txn)
    assert await r.flags() == [(False, None)] * 3

    fourth = T0 + timedelta(hours=2)
    await r.click(3, fourth)
    await _sweep(test_txn, since=fourth)

    assert await r.flags() == [(True, SWEEP_REASON)] * 4


# --- the roll-up -------------------------------------------------------------


async def test_rollup_counts_unflagged_clicks_only(test_txn) -> None:
    r = _Rows(test_txn)
    person = f"Mozilla/5.0 (person {r.tag}) Firefox/156.0"
    for n in range(4):
        await r.link(n, clicks=50)
        await r.click(n, T0 + timedelta(seconds=n))  # the crawler's run
    await r.click(0, T0 + timedelta(hours=1), ua=person)  # one reader, link 0

    await _sweep(test_txn)
    await rollup_affiliate_clicks(test_txn)

    assert await r.link_clicks(0) == 1  # the reader
    # Links only the crawler touched have no unflagged row at all: zero, not
    # the stale 50.
    assert [await r.link_clicks(n) for n in (1, 2, 3)] == [0, 0, 0]


# --- the view ----------------------------------------------------------------


async def _set_setting(conn: Any, key: str, value: str) -> None:
    await conn.execute(
        "INSERT INTO app_settings (key, value, category, description) "
        "VALUES ($1, $2, 'testing', 'affiliate click sweep test') "
        "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
        key, value,
    )


@pytest.mark.parametrize("site_url", ["https://sweep-test.example", "https://sweep-test.example/"])
async def test_view_marks_clicks_sent_from_a_page_of_the_site(test_txn, site_url) -> None:
    await _set_setting(test_txn, "site_url", site_url)
    await _set_setting(test_txn, "affiliate_redirect_base_url", "/go")
    r = _Rows(test_txn)
    cases: list[tuple[str | None, bool]] = [
        ("https://sweep-test.example/referrals", True),
        ("https://sweep-test.example/posts/some-post-1a2b3c4d", True),
        ("https://sweep-test.example/", True),  # the home page
        # A browser never sends a bare origin without the trailing slash.
        ("https://sweep-test.example", False),
        # A host that merely starts with the site's host.
        ("https://sweep-test.example.evil.test/referrals", False),
        # A redirect is not a page: a /go URL as referrer is a crawler
        # following its own chain.
        ("https://sweep-test.example/go/some-code", False),
        ("https://elsewhere.example/a-page", False),
        (None, False),
    ]
    ids = [
        await r.click(i, T0 + timedelta(days=i), referrer=ref)
        for i, (ref, _) in enumerate(cases)
    ]

    rows = await test_txn.fetch(
        "SELECT id, from_site_page FROM affiliate_link_clicks_human "
        "WHERE id = ANY($1::bigint[])",
        ids,
    )
    got = {row["id"]: row["from_site_page"] for row in rows}

    assert [got[i] for i in ids] == [want for _, want in cases]


@pytest.mark.parametrize("redirect_base", [None, "", "https://go.sweep-test.example"])
async def test_view_needs_no_redirect_path_to_recognise_a_site_page(
    test_txn, redirect_base
) -> None:
    """The /go exclusion applies only when the redirect base is a path under
    the site. Unset, empty or on another host, it must exclude nothing."""
    await _set_setting(test_txn, "site_url", "https://sweep-test.example")
    if redirect_base is None:
        await test_txn.execute(
            "DELETE FROM app_settings WHERE key = 'affiliate_redirect_base_url'"
        )
    else:
        await _set_setting(test_txn, "affiliate_redirect_base_url", redirect_base)
    r = _Rows(test_txn)
    click = await r.click(0, T0, referrer="https://sweep-test.example/referrals")

    assert await test_txn.fetchval(
        "SELECT from_site_page FROM affiliate_link_clicks_human WHERE id = $1", click
    ) is True


async def test_view_leaves_flagged_rows_out(test_txn) -> None:
    await _set_setting(test_txn, "site_url", "https://sweep-test.example")
    r = _Rows(test_txn)
    ids = [
        await r.click(n, T0 + timedelta(seconds=n),
                      referrer="https://sweep-test.example/referrals")
        for n in range(4)
    ]

    await _sweep(test_txn)

    assert await test_txn.fetchval(
        "SELECT COUNT(*) FROM affiliate_link_clicks_human WHERE id = ANY($1::bigint[])",
        ids,
    ) == 0


async def test_view_says_false_not_null_when_the_site_url_is_unset(test_txn) -> None:
    """An install with no site_url cannot tell an on-site referrer from any
    other: every row reads false, never NULL (a NULL would drop out of both
    sides of a panel that splits on the column)."""
    await test_txn.execute("DELETE FROM app_settings WHERE key = 'site_url'")
    r = _Rows(test_txn)
    with_ref = await r.click(0, T0, referrer="https://sweep-test.example/referrals")
    without = await r.click(1, T0 + timedelta(days=1), referrer=None)

    rows = await test_txn.fetch(
        "SELECT from_site_page FROM affiliate_link_clicks_human "
        "WHERE id = ANY($1::bigint[])",
        [with_ref, without],
    )

    assert [row["from_site_page"] for row in rows] == [False, False]


# --- the job -----------------------------------------------------------------


class _TxnPool:
    """Hands the job the test's own connection, so everything it writes rolls
    back with the test. The job's ``conn.transaction()`` becomes a savepoint."""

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
        "affiliate_click_sweep_enabled": "true",
        "affiliate_click_sweep_window_hours": str(WINDOW_HOURS),
        "affiliate_click_sweep_max_distinct_codes": str(MAX_CODES),
    }
    values.update(settings)
    return {"_site_config": _SiteConfig(values)}


def _serve(monkeypatch: pytest.MonkeyPatch, rows: list[dict[str, str]]) -> None:
    """Stand in for the Cloudflare SQL API: every POST answers with ``rows``."""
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


def _ae_row(code: str, ua: str, at: datetime, country: str = "US") -> dict[str, str]:
    return {
        "code": code,
        "referrer": "",
        "country": country,
        "user_agent": ua,
        "created_at": at.strftime("%Y-%m-%d %H:%M:%S"),
    }


async def _rewind_watermark(conn: Any) -> None:
    await _set_setting(
        conn, "affiliate_clicks_last_sync", (T0 - timedelta(days=1)).isoformat()
    )


async def test_job_flags_a_run_as_it_arrives_and_rolls_up_without_it(
    test_txn, monkeypatch
) -> None:
    await _sweep(test_txn)
    r = _Rows(test_txn)
    person = f"Mozilla/5.0 (person {r.tag}) Firefox/156.0"
    for n in range(4):
        await r.link(n, clicks=50)
    batch = [_ae_row(r.code(n), r.ua, T0 + timedelta(seconds=n)) for n in range(4)]
    batch.append(_ae_row(r.code(0), person, T0 + timedelta(minutes=5)))
    _serve(monkeypatch, batch)
    await _rewind_watermark(test_txn)

    result = await SyncAffiliateClicksJob().run(_TxnPool(test_txn), _job_config())

    assert result.ok is True, result.detail
    assert await r.flags() == [(True, SWEEP_REASON)] * 4
    assert await r.flags(person) == [(False, None)]
    assert [await r.link_clicks(n) for n in range(4)] == [1, 0, 0, 0]
    assert result.metrics["rows_inserted"] == 5
    assert result.metrics["rows_sweep_flagged"] == 4
    # The headline split counts a swept row as a bot, not as a human.
    assert result.metrics["rows_human"] == 1
    assert result.metrics["rows_bot"] == 4


async def test_job_rolls_up_again_when_the_sweep_flags_stored_rows(
    test_txn, monkeypatch
) -> None:
    """Nothing new is inserted, but the sweep flags rows an earlier pass let
    through (here: the cap was lowered). The per-link totals must follow."""
    r = _Rows(test_txn)
    for n in range(4):
        await r.link(n)
    batch = [_ae_row(r.code(n), r.ua, T0 + timedelta(seconds=n)) for n in range(4)]
    _serve(monkeypatch, batch)

    await _rewind_watermark(test_txn)
    loose = _job_config(affiliate_click_sweep_max_distinct_codes="10")
    first = await SyncAffiliateClicksJob().run(_TxnPool(test_txn), loose)
    assert first.ok is True, first.detail
    assert await r.flags() == [(False, None)] * 4
    assert [await r.link_clicks(n) for n in range(4)] == [1, 1, 1, 1]

    await _rewind_watermark(test_txn)
    second = await SyncAffiliateClicksJob().run(_TxnPool(test_txn), _job_config())

    assert second.ok is True, second.detail
    assert second.metrics["rows_inserted"] == 0
    assert await r.flags() == [(True, SWEEP_REASON)] * 4
    assert [await r.link_clicks(n) for n in range(4)] == [0, 0, 0, 0]


async def test_job_leaves_rows_alone_when_the_sweep_is_switched_off(
    test_txn, monkeypatch
) -> None:
    r = _Rows(test_txn)
    batch = [_ae_row(r.code(n), r.ua, T0 + timedelta(seconds=n)) for n in range(4)]
    _serve(monkeypatch, batch)
    await _rewind_watermark(test_txn)

    result = await SyncAffiliateClicksJob().run(
        _TxnPool(test_txn), _job_config(affiliate_click_sweep_enabled="false")
    )

    assert result.ok is True, result.detail
    assert await r.flags() == [(False, None)] * 4
    assert result.metrics["rows_sweep_flagged"] == 0


@pytest.mark.parametrize(
    "key,value",
    [
        ("affiliate_click_sweep_max_distinct_codes", "lots"),
        # A cap of 0 would flag every click ever stored.
        ("affiliate_click_sweep_max_distinct_codes", "0"),
        ("affiliate_click_sweep_window_hours", "-1"),
    ],
)
async def test_job_fails_loud_on_an_unusable_setting(
    test_txn, monkeypatch, key, value
) -> None:
    """A cap that is not a usable number must stop the run, not fall back to a
    default nobody chose. Nothing is stored, so the next run retries the rows."""
    r = _Rows(test_txn)
    batch = [_ae_row(r.code(n), r.ua, T0 + timedelta(seconds=n)) for n in range(4)]
    _serve(monkeypatch, batch)
    await _rewind_watermark(test_txn)
    before = await test_txn.fetchval(
        "SELECT value FROM app_settings WHERE key = 'affiliate_clicks_last_sync'"
    )

    result = await SyncAffiliateClicksJob().run(
        _TxnPool(test_txn), _job_config(**{key: value})
    )

    assert result.ok is False
    assert key in result.detail
    assert await r.flags() == []
    assert await test_txn.fetchval(
        "SELECT value FROM app_settings WHERE key = 'affiliate_clicks_last_sync'"
    ) == before


async def test_job_uses_the_seeded_defaults_when_no_setting_is_stored(
    test_txn, monkeypatch
) -> None:
    """A fresh install has no rows for the sweep yet: the seeded defaults
    (on, 24 h, more than 3 links) apply, read from settings_defaults."""
    from poindexter.services.settings_defaults import DEFAULTS

    assert DEFAULTS["affiliate_click_sweep_enabled"] == "true"
    cap = int(DEFAULTS["affiliate_click_sweep_max_distinct_codes"])
    # One post carries at most this many links; the cap is that number.
    assert cap == int(DEFAULTS["affiliate_max_links_per_post"])
    r = _Rows(test_txn)
    person = f"Mozilla/5.0 (person {r.tag}) Firefox/156.0"
    batch = [_ae_row(r.code(n), r.ua, T0 + timedelta(seconds=n)) for n in range(cap + 1)]
    batch += [
        _ae_row(r.code(n), person, T0 + timedelta(minutes=1 + n)) for n in range(cap)
    ]
    _serve(monkeypatch, batch)
    await _rewind_watermark(test_txn)
    config = {
        "_site_config": _SiteConfig(
            {
                "cloudflare_account_id": "acct-test",
                "cloudflare_analytics_api_token": "token-test",
            }
        )
    }

    result = await SyncAffiliateClicksJob().run(_TxnPool(test_txn), config)

    assert result.ok is True, result.detail
    assert await r.flags() == [(True, SWEEP_REASON)] * (cap + 1)
    assert await r.flags(person) == [(False, None)] * cap


# --- the one-off backfill ----------------------------------------------------


def _migration() -> Any:
    from poindexter.services.module_paths import import_module_path

    return import_module_path(
        "poindexter.services.migrations."
        "20261223_063702_flag_affiliate_click_sweeps_and_add_from_site_page_to_the_human_view"
    )


async def test_migration_flags_stored_runs_and_rolls_up(test_txn) -> None:
    """The rows this migration exists for: stored before the run rule did."""
    for key in (
        "affiliate_click_sweep_enabled",
        "affiliate_click_sweep_window_hours",
        "affiliate_click_sweep_max_distinct_codes",
    ):
        await test_txn.execute("DELETE FROM app_settings WHERE key = $1", key)
    r = _Rows(test_txn)
    person = f"Mozilla/5.0 (person {r.tag}) Firefox/156.0"
    for n in range(4):
        await r.link(n, clicks=1)
        await r.click(n, T0 - timedelta(days=60) + timedelta(seconds=n))
    await r.click(0, T0 - timedelta(days=30), ua=person)

    await _migration().up(_TxnPool(test_txn))

    assert await r.flags() == [(True, SWEEP_REASON)] * 4
    assert await r.flags(person) == [(False, None)]
    assert [await r.link_clicks(n) for n in range(4)] == [1, 0, 0, 0]


async def test_migration_flags_nothing_when_the_sweep_is_switched_off(test_txn) -> None:
    await _set_setting(test_txn, "affiliate_click_sweep_enabled", "false")
    r = _Rows(test_txn)
    for n in range(4):
        await r.click(n, T0 + timedelta(seconds=n))

    await _migration().up(_TxnPool(test_txn))

    assert await r.flags() == [(False, None)] * 4


async def _view_columns(conn: Any) -> list[str]:
    rows = await conn.fetch(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_name = 'affiliate_link_clicks_human' ORDER BY ordinal_position"
    )
    return [row["column_name"] for row in rows]


async def test_migration_down_restores_the_old_view_and_up_brings_it_back(test_txn) -> None:
    old = ["id", "code", "post_slug", "referrer", "country", "user_agent", "created_at"]
    assert await _view_columns(test_txn) == [*old, "from_site_page"]

    await _migration().down(_TxnPool(test_txn))
    assert await _view_columns(test_txn) == old

    await _migration().up(_TxnPool(test_txn))
    assert await _view_columns(test_txn) == [*old, "from_site_page"]


# --- the panels --------------------------------------------------------------
# grafana_panels_lint only EXPLAINs a panel's SQL. These run the five affiliate
# panels against rows whose right answer is known.

# A day no other test writes to, so the panels' per-day totals are this test's.
PANEL_DAY = datetime(2031, 3, 5, 12, 0, 0, tzinfo=timezone.utc)
_PANEL_WINDOW = "created_at >= '2031-03-05' AND created_at < '2031-03-06'"


def _panel_sql(panel_id: int) -> str:
    for parent in Path(__file__).resolve().parents:
        board = parent / "infrastructure" / "grafana" / "dashboards" / "cost-analytics.json"
        if board.is_file():
            break
    else:
        pytest.skip("cost-analytics.json is not in this tree")
    panels = json.loads(board.read_text(encoding="utf-8"))["panels"]
    (panel,) = [p for p in panels if p.get("id") == panel_id]
    sql = panel["targets"][0]["rawSql"]
    assert "$__timeFilter(created_at)" in sql
    return sql.replace("$__timeFilter(created_at)", _PANEL_WINDOW)


async def _panel_rows(conn: Any) -> _Rows:
    """A crawler's four-link run, and three unflagged clicks: one from the
    referrals page, one with no referrer, one with a referrer no browser sends."""
    await _set_setting(conn, "site_url", "https://sweep-test.example")
    await _set_setting(conn, "affiliate_redirect_base_url", "/go")
    r = _Rows(conn)
    for n in range(4):
        await r.click(n, PANEL_DAY + timedelta(seconds=n))
    for i, referrer in enumerate(
        ["https://sweep-test.example/referrals", None, "https://sweep-test.example"]
    ):
        await r.click(
            0 if i < 2 else 1,
            PANEL_DAY + timedelta(hours=1 + i),
            ua=f"Mozilla/5.0 (reader {i} {r.tag}) Firefox/156.0",
            referrer=referrer,
        )
    await _sweep(conn)
    return r


async def test_panel_clicks_per_day_shows_both_counts(test_txn) -> None:
    sql = _panel_sql(202)
    assert await test_txn.fetch(sql) == []
    await _panel_rows(test_txn)

    (row,) = await test_txn.fetch(sql)

    assert row["not flagged as a bot"] == 3
    assert row["sent from a page of the site"] == 1


async def test_panel_clicks_by_link_shows_both_counts(test_txn) -> None:
    r = await _panel_rows(test_txn)

    rows = await test_txn.fetch(_panel_sql(203))

    mine = {
        row["code"]: (row["not_flagged"], row["from_site_page"])
        for row in rows
        if row["code"].startswith(f"t{r.tag}-")
    }
    # Links 2 and 3 were touched by the crawler only: no row at all.
    assert mine == {r.code(0): (2, 1), r.code(1): (1, 0)}
    assert rows[0]["code"] == r.code(0)  # sorted by the site-page count


async def test_panel_clicks_by_referrer_keeps_a_malformed_referrer_as_sent(test_txn) -> None:
    await _panel_rows(test_txn)

    rows = await test_txn.fetch(_panel_sql(204))

    assert {(row["referrer"], row["kind"], row["clicks"]) for row in rows} == {
        ("/referrals", "site page", 1),
        ("(no referrer)", "none", 1),
        ("https://sweep-test.example", "not a site page", 1),
    }


async def test_panel_stored_clicks_by_rule_counts_every_row(test_txn) -> None:
    await _panel_rows(test_txn)

    rows = await test_txn.fetch(_panel_sql(235))

    assert {row["rule"]: row["clicks"] for row in rows} == {
        SWEEP_REASON: 4,
        "(not flagged)": 3,
    }


async def test_panel_referrals_sets_views_beside_clicks(test_txn) -> None:
    """Only /referrals on both sides: a post's view and a click from a post
    are other pages, and a flagged row on either side is not a reader."""
    sql = _panel_sql(236)
    assert await test_txn.fetch(sql) == []
    r = await _panel_rows(test_txn)  # one unflagged click from /referrals
    site = "https://sweep-test.example"
    for i, referrer in enumerate([f"{site}/referrals/", f"{site}/referrals?utm_source=x",
                                  f"{site}/posts/a-post", f"{site}/referrals-old"]):
        await r.click(0, PANEL_DAY + timedelta(hours=5 + i), referrer=referrer,
                      ua=f"Mozilla/5.0 (panel {i} {r.tag}) Firefox/156.0")
    await r.click(0, PANEL_DAY + timedelta(hours=10), referrer=f"{site}/referrals",
                  ua=f"crawler {r.tag}", is_bot=True, bot_reason="ua:pattern")
    for path, slug, is_bot in [
        ("/referrals", None, False), ("/referrals/", None, False),
        ("/referrals", None, True), ("/posts/a-post", "a-post", False),
    ]:
        await test_txn.execute(
            "INSERT INTO page_views (path, slug, user_agent, created_at, is_bot) "
            "VALUES ($1, $2, $3, $4, $5)",
            path, slug, r.ua, PANEL_DAY + timedelta(hours=1), is_bot,
        )

    rows = await test_txn.fetch(sql)

    assert {row["metric"]: row["value"] for row in rows} == {
        "views of /referrals": 2,
        "clicks from /referrals": 3,
    }


async def test_panel_referrals_bars_start_at_zero() -> None:
    """Left to itself Grafana fits the axis to the data, and with one or two
    clicks a day it started at 0.9: two clicks drew eleven times taller than one."""
    for parent in Path(__file__).resolve().parents:
        board = parent / "infrastructure" / "grafana" / "dashboards" / "cost-analytics.json"
        if board.is_file():
            break
    else:
        pytest.skip("cost-analytics.json is not in this tree")
    panels = json.loads(board.read_text(encoding="utf-8"))["panels"]
    (panel,) = [p for p in panels if p.get("id") == 236]

    assert panel["fieldConfig"]["defaults"]["min"] == 0
