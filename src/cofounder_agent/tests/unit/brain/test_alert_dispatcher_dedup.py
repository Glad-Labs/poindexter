"""Unit tests for #420 — alert coalescing + AI summary + severity routing.

Covers the contract from Glad-Labs/poindexter#420:

1. **Synthetic warning burst** — 20 identical warnings in the suppression
   window dispatch ONCE on Discord, ZERO Telegrams.
2. **Synthetic critical burst** — 20 identical criticals in the
   suppression window dispatch ONCE (Telegram + Discord), the rest
   suppressed.
3. **Threshold escalation** — clock-mocked: 5 fires, then time advances
   past the threshold, the next fire dispatches an LLM-summary message
   (mocked out at the worker /api/triage call).
4. **Force-Telegram override** — a warning whose alertname is in the
   ``alert_force_telegram_event_types`` CSV reaches Telegram even though
   severity is below the bar.
5. **Mixed severity, same fingerprint base** — a warning + a critical
   with the same alertname/message do NOT collide because severity is
   part of the fingerprint, so escalating severity re-pages.

All DB I/O is mocked. The pool exposes ``fetch`` / ``fetchrow`` /
``fetchval`` / ``execute`` as AsyncMocks; we maintain an in-memory
``alert_dedup_state`` view inside each test so the dispatcher's reads
and writes round-trip realistically.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest

from poindexter.brain import alert_dispatcher as ad

# ---------------------------------------------------------------------------
# Fixtures + helpers
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _llm_selector_abstains(monkeypatch):
    """The firefighter is on by default, so a burst's second row is the
    repeat where the alert turns persistent and the LLM long-tail gets its
    look (glad-labs-stack#4022). These tests are about dedup and summaries,
    so the selector abstains here: no network, and the paging they assert is
    exactly what an abstain leaves in place."""
    async def _abstain(*, alert, catalog):
        return None

    monkeypatch.setattr(ad, "_make_select_fn", lambda pool: _abstain)


def _make_row(
    *,
    row_id: int,
    alertname: str = "OpenclawDown",
    severity: str = "warning",
    category: str = "infrastructure",
    summary: str = "Service openclaw is down -- no container mapping",
    description: str = "",
    status: str = "firing",
    force_channel: str = "",
    fingerprint: str = "",
) -> dict:
    """Match the asyncpg row shape ``alert_events`` returns.

    ``fingerprint`` mirrors the ``alert_events.fingerprint`` column the
    findings router / Alertmanager stamp on each row. Empty by default so
    existing tests exercise the recompute-from-message path unchanged.
    """
    labels = {
        "alertname": alertname,
        "severity": severity,
        "category": category,
    }
    if force_channel:
        labels["force_channel"] = force_channel
    annotations = {"summary": summary}
    if description:
        annotations["description"] = description
    return {
        "id": row_id,
        "alertname": alertname,
        "status": status,
        "severity": severity,
        "category": category,
        "labels": json.dumps(labels),
        "annotations": json.dumps(annotations),
        "fingerprint": fingerprint,
    }


class _StatePool:
    """Mock pool that maintains a tiny in-memory alert_dedup_state.

    The dispatcher's dedup logic reads + writes this state across many
    rows in a single test, so a stub that just returns a fixed value
    isn't enough -- we need the second fire of the same fingerprint to
    actually see the row inserted by the first fire.

    Also tracks ``app_settings`` reads (returns the per-test override
    dict if provided, otherwise None so the defaults kick in) and
    swallows any other SELECT (returns ``None`` from fetchval, ``[]``
    from fetch). All values mirror what asyncpg would return.

    ``rows_to_serve`` is the queue ``poll_and_dispatch`` consumes via
    ``fetch(_POLL_SQL, batch_size)``. Each call returns the next chunk
    if any, else an empty list (so a second poll inside the same test
    sees no work).
    """

    def __init__(
        self,
        *,
        rows_to_serve: list[list[dict]] | None = None,
        app_settings: dict[str, str] | None = None,
    ):
        self._rows_queue = list(rows_to_serve or [])
        self._app_settings = dict(app_settings or {})
        self.dedup_state: dict[str, dict] = {}
        self.executes: list[tuple] = []
        self.fetch = AsyncMock(side_effect=self._fetch)
        self.fetchrow = AsyncMock(side_effect=self._fetchrow)
        self.fetchval = AsyncMock(side_effect=self._fetchval)
        self.execute = AsyncMock(side_effect=self._execute)

    async def _fetch(self, sql: str, *args):
        if "FROM alert_events" in sql:
            if self._rows_queue:
                return self._rows_queue.pop(0)
            return []
        if "FROM audit_log" in sql:
            return []
        return []

    async def _fetchrow(self, sql: str, *args):
        if "FROM alert_dedup_state" in sql:
            fingerprint = args[0]
            return self.dedup_state.get(fingerprint)
        if "FROM app_settings" in sql:
            # _read_app_setting_str now routes through
            # brain.secret_reader.read_app_setting, which does
            # `SELECT value, is_secret FROM app_settings WHERE key = $1`.
            # Mirror the same dict shape so the helper can decide
            # plain vs encrypted (test fixtures are always plain).
            key = args[0]
            val = self._app_settings.get(key)
            if val is None:
                return None
            return {"value": val, "is_secret": False}
        return None

    async def _fetchval(self, sql: str, *args):
        if "FROM app_settings" in sql:
            key = args[0]
            return self._app_settings.get(key)
        return None

    async def _execute(self, sql: str, *args):
        self.executes.append((sql, args))
        if "INSERT INTO alert_dedup_state" in sql:
            (fingerprint, now, severity, source, sample_message) = args
            # ON CONFLICT DO NOTHING semantics.
            if fingerprint not in self.dedup_state:
                self.dedup_state[fingerprint] = {
                    "fingerprint": fingerprint,
                    "first_seen_at": now,
                    "last_seen_at": now,
                    "repeat_count": 1,
                    "summary_dispatched_at": None,
                    "severity": severity,
                    "source": source,
                    "sample_message": sample_message,
                }
            return "INSERT 0 1"
        if "UPDATE alert_dedup_state" in sql:
            # Different UPDATE shapes:
            # - bump (set last_seen + count++) -- 2 args
            # - latch (set summary_dispatched_at) -- 2 args
            # - reset (whole row, 5 args)
            # We branch on the SQL substring AND on arg count so two-space /
            # one-space whitespace differences in the UPDATE statement don't
            # silently misroute.
            if "summary_dispatched_at" in sql and len(args) == 2:
                fp, now = args
                if fp in self.dedup_state:
                    self.dedup_state[fp]["summary_dispatched_at"] = now
                    self.dedup_state[fp]["last_seen_at"] = now
            elif len(args) == 5:
                # Full reset (window expired) -- shape (fp, now, severity,
                # source, sample_message).
                fp, now, severity, source, sample_message = args
                self.dedup_state[fp] = {
                    "fingerprint": fp,
                    "first_seen_at": now,
                    "last_seen_at": now,
                    "repeat_count": 1,
                    "summary_dispatched_at": None,
                    "severity": severity,
                    "source": source,
                    "sample_message": sample_message,
                }
            else:
                # repeat-count bump.
                fp, now = args
                if fp in self.dedup_state:
                    self.dedup_state[fp]["repeat_count"] += 1
                    self.dedup_state[fp]["last_seen_at"] = now
            return "UPDATE 1"
        return "OK"


def _alert_event_updates(executes: list[tuple]) -> list[tuple]:
    """Return only the UPDATE alert_events rows the dispatcher wrote."""
    return [(sql, args) for sql, args in executes if "UPDATE alert_events" in sql]


def _classify_routed_calls(notify_calls):
    """Split routed_notify dispatches by ``critical=`` kwarg.

    Each call's ``critical`` kwarg drives the severity routing matrix
    on the test-injected (production-bypass) path:
    ``critical=True`` -> Telegram + Discord, ``critical=False`` ->
    Discord only. Returns ``(telegram_count, discord_only_count)``.
    """
    telegram = 0
    discord_only = 0
    for c in notify_calls:
        if c.kwargs.get("critical") is True:
            telegram += 1
        else:
            discord_only += 1
    return telegram, discord_only


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
class TestCoalesceWarningBurst:
    """Synthetic 20-warning burst in 5 min -> only 1 Discord, 0 Telegram."""

    async def test_twenty_identical_warnings_dispatch_once_on_discord(self):
        rows_per_cycle = [[_make_row(row_id=i, severity="warning")]
                          for i in range(20)]
        pool = _StatePool(rows_to_serve=rows_per_cycle)
        notify = AsyncMock(return_value=None)

        for _ in range(20):
            await ad.poll_and_dispatch(pool, notify_fn=notify)

        # Exactly one dispatch, with critical=False (warning -> Discord
        # only on the test-injected path).
        assert notify.await_count == 1
        telegrams, discord_only = _classify_routed_calls(notify.await_args_list)
        assert telegrams == 0, "warnings must NOT page Telegram"
        assert discord_only == 1, "exactly one Discord dispatch expected"

        # 19 of the 20 rows were marked suppressed; one was marked sent.
        alert_updates = _alert_event_updates(pool.executes)
        assert len(alert_updates) == 20
        sent_count = sum(
            1 for sql, _args in alert_updates
            if "dispatch_result = 'sent'" in sql
        )
        suppressed_count = sum(
            1 for sql, args in alert_updates
            if "dispatch_result = $2" in sql
            and isinstance(args[1], str)
            and args[1].startswith("suppressed")
        )
        assert sent_count == 1
        assert suppressed_count == 19


@pytest.mark.unit
@pytest.mark.asyncio
class TestCoalesceCriticalBurst:
    """20 critical alerts -> only 1 Telegram + 1 Discord dispatch."""

    async def test_twenty_identical_criticals_dispatch_once_to_both(self):
        rows_per_cycle = [[_make_row(row_id=i, severity="critical")]
                          for i in range(20)]
        pool = _StatePool(rows_to_serve=rows_per_cycle)
        notify = AsyncMock(return_value=None)

        for _ in range(20):
            await ad.poll_and_dispatch(pool, notify_fn=notify)

        # Exactly one dispatch -- on the test-injected path that's a
        # single notify_fn call with critical=True (which on production
        # would be Telegram + Discord both).
        assert notify.await_count == 1
        telegrams, discord_only = _classify_routed_calls(notify.await_args_list)
        assert telegrams == 1, "critical must page Telegram"
        assert discord_only == 0

        # 19 marked suppressed, 1 marked sent.
        alert_updates = _alert_event_updates(pool.executes)
        sent = sum(1 for sql, _ in alert_updates
                   if "dispatch_result = 'sent'" in sql)
        suppressed = sum(
            1 for sql, args in alert_updates
            if "dispatch_result = $2" in sql
            and isinstance(args[1], str)
            and args[1].startswith("suppressed")
        )
        assert sent == 1
        assert suppressed == 19


@pytest.mark.unit
@pytest.mark.asyncio
class TestThresholdEscalation:
    """Threshold-escalation -- clock-mocked.

    5 fires at t=0, then time advances 31 min, the next fire triggers
    the AI-summary dispatch (the LLM call is mocked at the worker
    /api/triage POST level).
    """

    async def test_threshold_triggers_summary_with_llm_payload(
        self, monkeypatch,
    ):
        # Pool gets N cycles' worth of rows -- 5 inside the suppression
        # window keeping last_seen_at fresh, then a final fire after
        # 31 minutes total but still within the rolling 30-min suppress
        # window from the prior fire (so we don't reset the burst, we
        # escalate to summary).
        rows_per_cycle = [[_make_row(row_id=i, severity="warning")]
                          for i in range(7)]
        pool = _StatePool(
            rows_to_serve=rows_per_cycle,
            app_settings={
                # api_base_url is required for the summary path to even
                # try the worker. Use a literal URL since the urllib
                # call is patched out below.
                "api_base_url": "http://worker:8002",
            },
        )

        # ----- clock control ----------------------------------------------
        # Fires every 5 minutes for 31 minutes. Each fire is well inside
        # the 30-min suppression window from the prior one (so we never
        # reset the burst), and by the 7th fire we've crossed the
        # threshold-from-first-seen so the AI summary kicks in.
        base = datetime(2026, 5, 6, 17, 0, 0, tzinfo=timezone.utc)
        clock = [base + timedelta(minutes=5 * i) for i in range(7)]
        # Last fire pushes total burst duration past 30 minutes.
        clock[-1] = base + timedelta(minutes=31)

        clock_iter = iter(clock * 5)  # generous cushion for repeat reads

        def _fake_now():
            return next(clock_iter)

        monkeypatch.setattr(ad, "_default_now", _fake_now)

        # ----- LLM stub ----------------------------------------------------
        # Patch the synchronous urllib helper the brain uses to POST to
        # /api/triage. Returns a fake 200 with a diagnosis paragraph in
        # the firefighter response shape so _request_summary_diagnosis
        # picks it up.
        # Record EVERY triage POST. Both the fire-1 background _triage_one
        # task and the inline 7th-fire summary call _post_triage_sync, and
        # they can interleave on the event loop — so we assert against the
        # full list rather than a single "last call" dict (which a clobber
        # by the regular-triage task made flaky).
        captured_payloads: list[dict] = []

        def _fake_post(url, payload, token, timeout):
            captured_payloads.append(json.loads(payload.decode("utf-8")))
            return 200, json.dumps({
                "diagnosis": "Likely cause: docker socket unreachable.",
                "model": "ops_triage",
                "tokens": 42,
                "ms": 5,
            }).encode("utf-8")

        monkeypatch.setattr(ad, "_post_triage_sync", _fake_post)
        # OAuth mint is irrelevant to the contract under test -- skip it.
        async def _fake_token(_pool, _base_url):
            return "test-jwt"
        monkeypatch.setattr(ad, "_mint_oauth_token", _fake_token)

        notify = AsyncMock(return_value=None)
        for _ in range(7):
            await ad.poll_and_dispatch(pool, notify_fn=notify)

        # First fire dispatched + 5 suppressed + 7th fire promoted to
        # AI summary = 2 notify calls.
        assert notify.await_count == 2

        # The second notify call (the summary) carries the burst
        # context as its first argument.
        summary_message = notify.await_args_list[1].args[0]
        assert "[SUMMARY" in summary_message
        assert "Likely cause: docker socket unreachable." in summary_message

        # Exactly one POST is the summary request (summary_request=True),
        # carrying the burst metadata so the prompt can produce the
        # requested context-rich paragraph.
        summary_payloads = [
            p for p in captured_payloads if p.get("summary_request") is True
        ]
        assert len(summary_payloads) == 1, (
            f"expected one summary_request POST, got {len(summary_payloads)} "
            f"of {len(captured_payloads)} total"
        )
        annotations = summary_payloads[0]["annotations"]
        assert annotations["repeat_count"] >= 5
        assert annotations["duration_minutes"] >= 30

        # And summary_dispatched_at was latched on the dedup-state row.
        # Find the only fingerprint in the state -- it's the warning's.
        assert len(pool.dedup_state) == 1
        only_state = next(iter(pool.dedup_state.values()))
        assert only_state["summary_dispatched_at"] is not None

        # The alert_events row for the summary fire (row_id=6, the 7th
        # fire) carries a distinguishing dispatch_result -- not the bare
        # 'sent' a plain dispatch uses -- so an operator diffing
        # timestamps against the suppress window can tell a summary
        # escalation from an un-suppressed repeat without reconstructing
        # the dedup math by hand.
        alert_updates = _alert_event_updates(pool.executes)
        summary_update = next(u for u in alert_updates if u[1][0] == 6)
        assert len(summary_update[1]) >= 2, (
            f"summary dispatch must write a distinguishing dispatch_result, "
            f"got {summary_update!r}"
        )
        assert summary_update[1][1].startswith("sent: summary"), summary_update


@pytest.mark.unit
@pytest.mark.asyncio
class TestForceTelegramOverride:
    """Warning-severity alert with event_type in the override CSV ->
    forced Telegram."""

    async def test_force_telegram_routes_warning_to_both_channels(self):
        rows_per_cycle = [
            [_make_row(
                row_id=1,
                severity="warning",
                alertname="cost_guard_tripped",
                category="cost",
            )],
        ]
        pool = _StatePool(
            rows_to_serve=rows_per_cycle,
            app_settings={
                "alert_force_telegram_event_types":
                    "cost_guard_tripped,worker_crashed_unrecoverable",
            },
        )
        notify = AsyncMock(return_value=None)
        await ad.poll_and_dispatch(pool, notify_fn=notify)

        # The override flips the routing decision so the test-injected
        # notify_fn was called with critical=True even though the
        # severity is warning. On production that maps to Telegram +
        # Discord both.
        assert notify.await_count == 1
        assert notify.await_args.kwargs.get("critical") is True


@pytest.mark.unit
@pytest.mark.asyncio
class TestForceChannelRouting:
    """Per-row ``labels.force_channel`` (set by findings_alert_router from
    the per-kind ``findings.<kind>.delivery`` policy) flows through
    poll_and_dispatch -> _dispatch_one -> _routed_notify -> _channels_for."""

    async def test_force_channel_telegram_pages_warning(self):
        """A warn finding pinned to telegram dispatches with critical=True
        (Telegram + Discord) even though severity alone is Discord-only."""
        rows = [[_make_row(
            row_id=1, severity="warning",
            alertname="anomaly_detector:anomaly", category="finding",
            force_channel="telegram",
        )]]
        pool = _StatePool(rows_to_serve=rows)
        notify = AsyncMock(return_value=None)
        await ad.poll_and_dispatch(pool, notify_fn=notify)

        assert notify.await_count == 1
        assert notify.await_args.kwargs.get("critical") is True

    async def test_force_channel_discord_keeps_warning_discord_only(self):
        rows = [[_make_row(
            row_id=2, severity="warning",
            alertname="linkcheck:broken_link", category="finding",
            force_channel="discord",
        )]]
        pool = _StatePool(rows_to_serve=rows)
        notify = AsyncMock(return_value=None)
        await ad.poll_and_dispatch(pool, notify_fn=notify)

        assert notify.await_count == 1
        assert notify.await_args.kwargs.get("critical") is False


@pytest.mark.unit
@pytest.mark.asyncio
class TestMixedSeverityNoCollision:
    """Warning + critical with same alertname/message produce DIFFERENT
    fingerprints because severity is part of the key.

    Escalating severity should re-page; collapsing them under the same
    fingerprint would silently swallow a real escalation.
    """

    async def test_warning_then_critical_same_message_both_dispatch(self):
        rows = [
            [_make_row(row_id=1, severity="warning",
                       alertname="ServiceX", summary="ServiceX is unhealthy")],
            [_make_row(row_id=2, severity="critical",
                       alertname="ServiceX", summary="ServiceX is unhealthy")],
        ]
        pool = _StatePool(rows_to_serve=rows)
        notify = AsyncMock(return_value=None)

        await ad.poll_and_dispatch(pool, notify_fn=notify)
        await ad.poll_and_dispatch(pool, notify_fn=notify)

        # BOTH fires dispatched -- two distinct fingerprints in the
        # dedup-state, two distinct notify calls.
        assert notify.await_count == 2
        assert len(pool.dedup_state) == 2

        telegrams, discord_only = _classify_routed_calls(notify.await_args_list)
        # warning -> discord only (1), critical -> both (1, counted as
        # telegram in the classifier).
        assert telegrams == 1
        assert discord_only == 1


@pytest.mark.unit
class TestNormalizeMessage:
    """The fingerprint stays stable when only numbers / timestamps differ."""

    def test_strips_iso_timestamp(self):
        a = "Service down at 2026-05-06T22:15:00Z"
        b = "Service down at 2026-05-06T22:20:00Z"
        assert ad._normalize_message(a) == ad._normalize_message(b)

    def test_strips_clock_time(self):
        a = "alert raised 17:23"
        b = "alert raised 19:55"
        assert ad._normalize_message(a) == ad._normalize_message(b)

    def test_strips_run_of_numbers(self):
        a = "GPU temp 89.5C threshold 85"
        b = "GPU temp 91.2C threshold 85"
        assert ad._normalize_message(a) == ad._normalize_message(b)

    def test_distinct_text_stays_distinct(self):
        # The structural identity of the alert (alertname, prose) must
        # survive normalization -- only the per-fire numeric noise
        # collapses.
        a = ad._normalize_message("Service postgres down")
        b = ad._normalize_message("Service openclaw down")
        assert a != b


@pytest.mark.unit
class TestChannelsFor:
    """Severity matrix -> (telegram, discord) booleans."""

    def test_critical_to_both(self):
        tg, dc = ad._channels_for(
            "critical", alertname="X", category="y", force_telegram_set=frozenset(),
        )
        assert tg is True
        assert dc is True

    def test_error_to_both(self):
        tg, dc = ad._channels_for(
            "error", alertname="X", category="y", force_telegram_set=frozenset(),
        )
        assert tg is True
        assert dc is True

    def test_warning_discord_only(self):
        tg, dc = ad._channels_for(
            "warning", alertname="X", category="y", force_telegram_set=frozenset(),
        )
        assert tg is False
        assert dc is True

    def test_info_discord_only(self):
        tg, dc = ad._channels_for(
            "info", alertname="X", category="y", force_telegram_set=frozenset(),
        )
        assert tg is False
        assert dc is True

    def test_unknown_severity_discord_only(self):
        tg, dc = ad._channels_for(
            "moderate", alertname="X", category="y", force_telegram_set=frozenset(),
        )
        assert tg is False
        assert dc is True

    def test_force_telegram_alertname_match(self):
        tg, dc = ad._channels_for(
            "warning",
            alertname="cost_guard_tripped",
            category="cost",
            force_telegram_set=frozenset({"cost_guard_tripped"}),
        )
        assert tg is True
        assert dc is True

    def test_force_telegram_category_match(self):
        tg, dc = ad._channels_for(
            "info",
            alertname="something",
            category="business_critical",
            force_telegram_set=frozenset({"business_critical"}),
        )
        assert tg is True

    # ---- per-row force_channel (findings.<kind>.delivery, #461) ----------
    # The findings router stamps labels.force_channel from the per-kind
    # delivery policy; _channels_for honors it so a warn-level finding can
    # be pinned to Telegram (or kept Discord-only) regardless of severity.

    def test_force_channel_telegram_pages_warning(self):
        """delivery=telegram forces Telegram on for a warn finding that the
        severity matrix would otherwise keep Discord-only."""
        tg, dc = ad._channels_for(
            "warning", alertname="anomaly_detector:anomaly", category="finding",
            force_telegram_set=frozenset(), force_channel="telegram",
        )
        assert tg is True
        assert dc is True  # Discord is always the log channel

    def test_force_channel_discord_keeps_warning_discord_only(self):
        """delivery=discord on a warn finding stays Discord-only (the default,
        made explicit)."""
        tg, dc = ad._channels_for(
            "warning", alertname="linkcheck:broken_link", category="finding",
            force_telegram_set=frozenset(), force_channel="discord",
        )
        assert tg is False
        assert dc is True

    def test_force_channel_discord_does_not_suppress_critical(self):
        """Safety floor: a critical finding still pages Telegram even when
        the per-kind policy says discord — consistent with the system-wide
        critical=Telegram invariant (feedback_telegram_vs_discord)."""
        tg, dc = ad._channels_for(
            "critical", alertname="x:y", category="finding",
            force_telegram_set=frozenset(), force_channel="discord",
        )
        assert tg is True
        assert dc is True

    def test_force_channel_empty_is_noop(self):
        """No force_channel -> unchanged severity-matrix behavior."""
        tg, dc = ad._channels_for(
            "warning", alertname="x", category="y",
            force_telegram_set=frozenset(), force_channel="",
        )
        assert tg is False
        assert dc is True

    def test_force_channel_telegram_case_insensitive(self):
        tg, _ = ad._channels_for(
            "warning", alertname="x", category="y",
            force_telegram_set=frozenset(), force_channel="Telegram",
        )
        assert tg is True


@pytest.mark.unit
@pytest.mark.asyncio
class TestDegradedSummary:
    """When the worker /api/triage call fails, the summary still fires
    with a deterministic degraded body (no silent fallback)."""

    async def test_llm_failure_falls_back_to_degraded_summary(
        self, monkeypatch,
    ):
        # Fires every 10 minutes for 50 minutes -- last_seen_at stays
        # fresh on each fire so the burst is never reset, and by fire
        # #6 we're past the 30-min summarize threshold from first_seen.
        rows_per_cycle = [[_make_row(row_id=i, severity="warning")]
                          for i in range(6)]
        pool = _StatePool(
            rows_to_serve=rows_per_cycle,
            app_settings={"api_base_url": "http://worker:8002"},
        )

        base = datetime(2026, 5, 6, 17, 0, 0, tzinfo=timezone.utc)
        clock = [base + timedelta(minutes=10 * i) for i in range(6)]
        # Push the last one to 50 min total so duration_minutes > 30.
        clock[-1] = base + timedelta(minutes=50)
        clock_iter = iter(clock * 5)

        def _fake_now():
            return next(clock_iter)

        monkeypatch.setattr(ad, "_default_now", _fake_now)

        # OAuth mint succeeds, but the worker is down (network error
        # on every retry).
        async def _fake_token(_pool, _base_url):
            return "test-jwt"
        monkeypatch.setattr(ad, "_mint_oauth_token", _fake_token)

        def _broken_post(*_a, **_kw):
            raise ConnectionError("worker unreachable")
        monkeypatch.setattr(ad, "_post_triage_sync", _broken_post)

        # Speed up the retry sleeps so the test isn't bound by backoff.
        async def _fast_sleep(_seconds):
            return None
        monkeypatch.setattr(ad.asyncio, "sleep", _fast_sleep)

        notify = AsyncMock(return_value=None)
        for _ in range(6):
            await ad.poll_and_dispatch(pool, notify_fn=notify)

        # 2 dispatches: the first fire + the threshold-escalated summary.
        assert notify.await_count == 2
        summary_text = notify.await_args_list[1].args[0]
        # Degraded message body matches the spec verbatim.
        assert "LLM summary unavailable" in summary_text
        # Repeat count + duration must still be present so the operator
        # can tell something is up.
        assert "fired" in summary_text or "times" in summary_text


# ---------------------------------------------------------------------------
# Regression test for finding #499: dedup window vs Grafana repeat_interval.
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
class TestSuppressWindowVsGrafanaRepeatInterval:
    """Pins the contract that closes finding #499.

    Grafana's default ``repeat_interval`` is 1h. For an ongoing FIRING
    alert, a webhook arrives every ~60 minutes. Before the
    2026-05-20 baseline bump, ``alert_repeat_suppress_window_minutes``
    defaulted to ``30`` — so each Grafana cycle landed at
    ``age_since_last_seen=60min`` > ``window=30min`` and tripped the
    reset branch. The operator got re-paged on every cycle even though
    the upstream alert never resolved.

    Bumping the window to ``120`` (issue #499 path 3) makes the gap
    fall back inside the window so the suppress branch trips on
    subsequent fires instead of the reset branch.
    """

    async def test_60min_interval_with_120min_window_suppresses(self):
        """Two fires 60min apart with a 120-min window: first dispatches,
        second is suppressed (repeat_count=2, not a reset back to 1)."""
        pool = _StatePool(
            app_settings={"alert_repeat_suppress_window_minutes": "120"}
        )
        base = datetime(2026, 5, 20, 0, 44, 0, tzinfo=timezone.utc)
        config = {
            "suppress_window_minutes": 120,
            "summarize_threshold_minutes": 30,
        }

        # First fire at base.
        decision1 = await ad._evaluate_dedup_decision(
            pool,
            message="quality drop",
            severity="warning",
            alertname="Content Quality Drop",
            category="content",
            config=config,
            now_fn=lambda: base,
        )
        assert decision1["action"] == "dispatch"
        assert decision1["repeat_count"] == 1

        # Second fire 60min later (Grafana's default repeat_interval).
        decision2 = await ad._evaluate_dedup_decision(
            pool,
            message="quality drop",
            severity="warning",
            alertname="Content Quality Drop",
            category="content",
            config=config,
            now_fn=lambda: base + timedelta(minutes=60),
        )
        # MUST be suppress, not dispatch — that's the whole bug.
        assert decision2["action"] != "dispatch", (
            "With 120-min window and 60-min gap, the second fire MUST "
            "stay inside the suppression window. Got action="
            f"{decision2['action']}. Either the window default regressed "
            "below Grafana's repeat_interval (finding #499) or the "
            "reset-branch heuristic changed."
        )
        assert decision2["repeat_count"] == 2

    async def test_60min_interval_with_30min_window_resets_the_bug_case(self):
        """Pin the OLD (broken) behavior so a future tuner sees what
        the regression looks like. With a 30-min window and 60-min
        interval, the reset branch trips on the second fire — exactly
        the pattern from finding #499."""
        pool = _StatePool(
            app_settings={"alert_repeat_suppress_window_minutes": "30"}
        )
        base = datetime(2026, 5, 20, 0, 44, 0, tzinfo=timezone.utc)
        config = {
            "suppress_window_minutes": 30,
            "summarize_threshold_minutes": 30,
        }

        await ad._evaluate_dedup_decision(
            pool, message="x", severity="warning", alertname="X",
            category="c", config=config, now_fn=lambda: base,
        )
        decision2 = await ad._evaluate_dedup_decision(
            pool, message="x", severity="warning", alertname="X",
            category="c", config=config,
            now_fn=lambda: base + timedelta(minutes=60),
        )
        # The bug: second fire treated as fresh dispatch because the
        # 60-min Grafana interval > 30-min window. repeat_count=1 (NOT 2).
        # This test exists ONLY to document why we bumped the default
        # to 120 — if the underlying heuristic ever gets fixed (path 2
        # from #499: track upstream RESOLVED), this assertion will flip
        # and the test should be deleted alongside.
        assert decision2["action"] == "dispatch"
        assert decision2["repeat_count"] == 1


# ---------------------------------------------------------------------------
# Regression tests for the 2026-07-04 alert-spam root causes.
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
class TestStoredFingerprintDedup:
    """A row carrying a stable ``alert_events.fingerprint`` must dedup even
    when the rendered message body varies per fire.

    The findings router derives a stable fingerprint from the finding's
    ``dedup_key`` (e.g. ``topic-sanity-ingest:glad-labs:devto``) and writes
    it to ``alert_events.fingerprint``. Before the fix the dispatcher ignored
    that column and recomputed its own fingerprint from the rendered message
    (summary + description) — and ``topic_sanity_rejected`` embeds the
    dropped article titles in the description, so every fire hashed to a
    fresh fingerprint and NONE deduped. That was the Discord flood.
    """

    async def test_varying_body_same_stored_fingerprint_dispatches_once(self):
        stable_fp = (
            "finding:tap_builtin_topic_source:"
            "topic-sanity-ingest:glad-labs:devto"
        )
        # Ten fires, identical stable fingerprint, DIFFERENT description each
        # time (the real-world pattern: a different junk headline per run).
        # The titles vary by PROSE, not digits — digit runs would be collapsed
        # by _normalize_message, masking the bug this test exists to catch.
        titles = [
            "The Future Of AI Is",
            "Reading Anthropic When AI Builds Itself",
            "Why Rust Ate My Weekend",
            "The Case Against Microservices",
            "Postgres Is All You Need",
            "How We Cut Our Cloud Bill",
            "A Love Letter To The Terminal",
            "Stop Writing Dead Code",
            "The Quiet Death Of The Homepage",
            "What Nobody Tells You About Kafka",
        ]
        rows_per_cycle = [
            [_make_row(
                row_id=i,
                severity="warning",
                alertname="tap_builtin_topic_source:topic_sanity_rejected",
                category="finding",
                summary="Dropped 2 contentless topic(s) at tap ingest (glad-labs/devto)",
                description=f"- truncated_title: '{titles[i]}'",
                fingerprint=stable_fp,
            )]
            for i in range(10)
        ]
        pool = _StatePool(rows_to_serve=rows_per_cycle)
        notify = AsyncMock(return_value=None)

        for _ in range(10):
            await ad.poll_and_dispatch(pool, notify_fn=notify)

        # Honoring the stored fingerprint collapses all ten into ONE page,
        # with a single dedup-state entry — not ten distinct message-derived
        # fingerprints each dispatching.
        assert notify.await_count == 1, (
            "varying message bodies under one stable stored fingerprint must "
            f"dedup to a single dispatch; got {notify.await_count}"
        )
        assert len(pool.dedup_state) == 1

    async def test_empty_stored_fingerprint_still_recomputes_from_message(self):
        """Rows with NO stored fingerprint (Grafana webhooks pre-dating the
        column, legacy inserts) keep the recompute-from-message behavior, so
        two genuinely different alerts stay distinct."""
        rows = [
            [_make_row(row_id=1, severity="warning", alertname="A",
                       summary="alpha")],
            [_make_row(row_id=2, severity="warning", alertname="B",
                       summary="bravo")],
        ]
        pool = _StatePool(rows_to_serve=rows)
        notify = AsyncMock(return_value=None)
        await ad.poll_and_dispatch(pool, notify_fn=notify)
        await ad.poll_and_dispatch(pool, notify_fn=notify)
        # Distinct messages, no stored fingerprint => two dispatches.
        assert notify.await_count == 2
        assert len(pool.dedup_state) == 2


@pytest.mark.unit
@pytest.mark.asyncio
class TestTriageSkippedForSuppressedRows:
    """Suppressed (deduped) repeats must NOT be re-triaged.

    Before the fix ``poll_and_dispatch`` scheduled the firefighter triage
    for EVERY polled row regardless of dispatch outcome. A suppressed repeat
    was handed an empty ``notify_result``, so ``send_followup``'s degraded
    (no-parent-id) branch fired the AI diagnosis to Telegram as a standalone
    message — i.e. the dedup that correctly kept the repeat OFF Discord
    routed its diagnosis ONTO Telegram. That was the ``topic_batch_stuck``
    "stuck 37h/38h/39h" Telegram flood.
    """

    async def test_suppressed_repeats_are_not_triaged(self, monkeypatch):
        # Five identical warnings: the first dispatches, the next four are
        # suppressed by dedup. (Errored rows are still triaged — that's the
        # #347 contract, pinned by test_alert_dispatcher_triage.py; here every
        # non-first row is a clean suppress, so only row 0 should triage.)
        rows_per_cycle = [[_make_row(row_id=i, severity="warning")]
                          for i in range(5)]
        pool = _StatePool(
            rows_to_serve=rows_per_cycle,
            app_settings={
                "ops_triage_enabled": "true",
                "api_base_url": "http://worker:8002",
            },
        )

        triaged_rows: list[int] = []

        async def _spy_triage(_pool, row, _notify_result, **_kw):
            triaged_rows.append(row["id"])

        monkeypatch.setattr(ad, "_triage_one_guarded", _spy_triage)

        notify = AsyncMock(return_value=None)
        for _ in range(5):
            await ad.poll_and_dispatch(pool, notify_fn=notify)
            await asyncio.sleep(0)  # let the scheduled triage task run
        # Flush any still-pending triage tasks.
        for _ in range(3):
            await asyncio.sleep(0)

        # Only the first fire was actually dispatched; the four suppressed
        # repeats must not be triaged (no duplicate diagnosis to Telegram).
        assert triaged_rows == [0], (
            "triage must run only for genuinely dispatched rows, not "
            f"suppressed repeats; got {triaged_rows}"
        )


@pytest.mark.unit
@pytest.mark.asyncio
class TestResolvedRowsNeverSummarize:
    """A resolved row ends a burst; it must not escalate to the AI summary.

    Alertmanager's resolved notification shares the firing row's dedup key
    (same fingerprint, same severity label). Past the summary threshold it used
    to page "[SUMMARY] ... Repeating alert -- fired N times" with nothing saying
    the alert had resolved: 50 such pages in 90 days on prod, 8 critical.
    """

    _CONFIG = {"suppress_window_minutes": 120, "summarize_threshold_minutes": 30}

    async def _decide(self, pool, *, status, at):
        return await ad._evaluate_dedup_decision(
            pool, message="ignored", severity="warning", alertname="PyroscopeDown",
            category="infrastructure", config=self._CONFIG, now_fn=lambda: at,
            stored_fingerprint="a9b4c69fd247b1e8", status=status,
        )

    async def test_a_resolved_row_past_the_threshold_is_suppressed(self):
        pool = _StatePool()
        base = datetime(2026, 9, 25, 10, 0, tzinfo=timezone.utc)
        first = await self._decide(pool, status="firing", at=base)
        assert first["action"] == "dispatch"
        resolved = await self._decide(pool, status="resolved", at=base + timedelta(minutes=45))
        assert resolved["action"] == "suppress"
        state = pool.dedup_state["a9b4c69fd247b1e8|warning"]
        assert state["summary_dispatched_at"] is None  # still owed to a real repeat

    async def test_the_next_firing_row_still_gets_the_summary(self):
        pool = _StatePool()
        base = datetime(2026, 9, 25, 10, 0, tzinfo=timezone.utc)
        await self._decide(pool, status="firing", at=base)
        await self._decide(pool, status="resolved", at=base + timedelta(minutes=45))
        again = await self._decide(pool, status="firing", at=base + timedelta(minutes=50))
        assert again["action"] == "summary"
        assert again["repeat_count"] == 3


@pytest.mark.unit
@pytest.mark.asyncio
class TestSummaryDiagnosisHonoursTheTriageSwitch:
    """With ``ops_triage_enabled=false`` the worker 503s every /api/triage
    call, so the summary path must not make one (161 wasted round-trips in 29
    days on prod before this) and falls back to its degraded text."""

    async def test_no_post_when_triage_is_off(self, monkeypatch):
        posts = []
        monkeypatch.setattr(ad, "_post_triage_sync", lambda *a: posts.append(a) or (200, b"{}"))
        pool = _StatePool(app_settings={"ops_triage_enabled": "false",
                                        "api_base_url": "http://worker:8002"})
        diagnosis = await ad._request_summary_diagnosis(
            pool, row=_make_row(row_id=1), base_message="m", repeat_count=4,
            duration_min=35, correlated=[], config={},
        )
        assert diagnosis == ""
        assert posts == []


# ---------------------------------------------------------------------------
# glad-labs-stack#4024 — a run that a resolved notification started.
# ---------------------------------------------------------------------------

from tests.unit.brain._remediation_fakes import FirefighterWorld  # noqa: E402

_AM_FP = "a9b4c69fd247b1e8"
_AM_LABELS = {"job": "pyroscope", "alertname": "PyroscopeDown",
              "severity": "warning", "category": "infrastructure"}


class _DedupWorld:
    """The real dispatcher over FirefighterWorld with prod's dedup settings and
    the firefighter off, so what is measured is dedup alone."""

    def __init__(self):
        self.world = FirefighterWorld(app_settings={
            "alert_repeat_suppress_window_minutes": "120",
            "alert_repeat_summarize_threshold_minutes": "30",
            "ops_triage_enabled": "false",
            "ops_firefighter_enabled": "false",
        })
        self.notify = AsyncMock(return_value={"ok": True})

    def notification(self, status):
        """What the Alertmanager webhook writes: firing and resolved rows share
        the fingerprint AND the severity label, so they share a dedup key."""
        return self.world.fire(alertname="PyroscopeDown", fingerprint=_AM_FP,
                               severity="warning", status=status, labels=_AM_LABELS)

    async def cycle(self, *, after_minutes=0.0):
        self.world.advance(minutes=after_minutes)
        await ad.poll_and_dispatch(self.world, notify_fn=self.notify)

    def pages(self):
        return [c.args[0].split("\n", 1)[0] for c in self.notify.await_args_list]


@pytest.mark.unit
@pytest.mark.asyncio
class TestRunStartedByAResolvedRow:
    """Alertmanager re-sends a still-firing alert only every 4 h, so its
    resolved notification can land after the 120-min window closed on the last
    firing one. It then STARTS a dedup run (and pages "[RESOLVED ...]"). The
    next firing notification used to be a suppressed repeat of that run: the
    operator was told the alert resolved, and heard nothing when it came back
    (35 times on prod in the 90 days to 2026-09-25)."""

    async def test_the_alert_coming_back_pages_after_a_resolved_row_started_the_run(self):
        w = _DedupWorld()
        w.notification("firing")
        await w.cycle()
        w.notification("resolved")
        await w.cycle(after_minutes=150)          # the window closed on the firing row
        back = w.notification("firing")
        await w.cycle(after_minutes=20)
        assert back["dispatch_result"] == "sent"
        assert [p.split(" — ")[0] for p in w.pages()] == [
            "[FIRING · warning] PyroscopeDown",
            "[RESOLVED · warning] PyroscopeDown",
            "[FIRING · warning] PyroscopeDown",
        ]

    async def test_after_that_the_run_dedups_and_summarizes_as_usual(self):
        w = _DedupWorld()
        w.notification("firing")
        await w.cycle()
        w.notification("resolved")
        await w.cycle(after_minutes=150)
        w.notification("firing")
        await w.cycle(after_minutes=20)           # the run restarts here
        repeat = w.notification("firing")
        await w.cycle(after_minutes=5)
        assert repeat["dispatch_result"].startswith("suppressed:")
        burst = w.notification("firing")
        await w.cycle(after_minutes=30)           # 35 min into the restarted run
        assert burst["dispatch_result"].startswith("sent: summary")

    async def test_a_flapping_alert_still_pages_once(self):
        """A run that began with a firing row is unchanged: its re-fires after
        a resolved row stay suppressed (the anti-flap dedup)."""
        w = _DedupWorld()
        w.notification("firing")
        await w.cycle()
        for _ in range(3):                       # 24 min: under the summary threshold
            w.notification("resolved")
            await w.cycle(after_minutes=4)
            refire = w.notification("firing")
            await w.cycle(after_minutes=4)
            assert refire["dispatch_result"].startswith("suppressed:")
        assert len(w.pages()) == 1

    async def test_a_probe_recovery_run_does_not_reset_the_firing_run(self):
        """A probe that writes its recovery at another severity (the container
        health watch: firing warning, resolved info) keeps two runs. The info
        run has no firing rows, but it never sees one either."""
        w = _DedupWorld()

        def row(status, severity):
            return w.world.fire(alertname="container_unhealthy",
                                fingerprint="container_health_watch:poindexter-speaches",
                                severity=severity, status=status)

        row("firing", "warning")
        await w.cycle()
        row("resolved", "info")
        await w.cycle(after_minutes=10)
        again = row("firing", "warning")
        await w.cycle(after_minutes=10)
        assert again["dispatch_result"].startswith("suppressed:")

    async def test_an_unreadable_run_status_leaves_plain_dedup(self, caplog):
        w = _DedupWorld()
        real_fetchval = w.world.fetchval

        async def fetchval(sql, *args):
            if sql == ad._RUN_HAS_FIRED_SQL:
                raise RuntimeError("alert_events unavailable")
            return await real_fetchval(sql, *args)

        w.world.fetchval = fetchval
        w.notification("firing")
        await w.cycle()
        w.notification("resolved")
        await w.cycle(after_minutes=150)
        back = w.notification("firing")
        import logging
        with caplog.at_level(logging.WARNING, logger="brain.alert_dispatcher"):
            await w.cycle(after_minutes=20)
        assert back["dispatch_result"].startswith("suppressed:")
        assert any("run-status lookup failed" in r.getMessage() for r in caplog.records)

    async def test_no_producer_fingerprint_means_no_lookup(self):
        pool = AsyncMock()
        fired = await ad._run_has_fired(
            pool, fingerprint="hash", alertname="X", stored_fingerprint="",
            severity="warning", run_started_at=datetime.now(timezone.utc),
        )
        assert fired is True
        pool.fetchval.assert_not_called()


@pytest.mark.unit
@pytest.mark.asyncio
@pytest.mark.parametrize("telegram_failed, recorded", [
    (False, None),  # the plain 'sent' statement
    (True, "sent: Discord only; Telegram did not accept the page"),
])
async def test_a_page_that_missed_the_phone_is_not_recorded_as_plain_sent(telegram_failed, recorded):
    pool = _StatePool(rows_to_serve=[[_make_row(row_id=1, severity="critical")]])
    notify = AsyncMock(return_value={
        "ok": True, "telegram_message_id": None if telegram_failed else 7,
        "discord_message_id": "9", "telegram_failed": telegram_failed,
    })
    await ad.poll_and_dispatch(pool, notify_fn=notify)
    (sql, args), = _alert_event_updates(pool.executes)
    if recorded is None:
        assert "dispatch_result = 'sent'" in sql
    else:
        assert args[1] == recorded
