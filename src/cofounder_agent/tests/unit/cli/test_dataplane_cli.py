"""Behavior + purity tests for the de-SQL'd data-plane CLI groups (#1522).

Each group (taps / retention / webhooks / qa-gates / publishers) now delegates
to ``services.declarative_config_service`` through the shared ``_dataplane``
helper. These tests pin that the commands still behave AND that no raw SQL /
asyncpg connection remains in the module source (the epic #1340 contract).
"""

from __future__ import annotations

import asyncio
import pathlib
from unittest.mock import AsyncMock, patch

import pytest
from click.testing import CliRunner


def _fake_run_service(factory):
    """Stand-in for ``_dataplane.run_service``: run the factory with a dummy
    pool (the service functions it calls are patched, so the pool is unused)."""
    return asyncio.run(factory(object()))


def _assert_no_raw_sql(module) -> None:
    # Match actual usage, not prose: a docstring may *mention* asyncpg/SQL.
    src = pathlib.Path(module.__file__).read_text(encoding="utf-8")
    forbidden = (
        "import asyncpg", "asyncpg.", "conn.fetch", "conn.execute", "_connect(",
        "SELECT ", "INSERT ", "UPDATE ", "DELETE ",
    )
    for token in forbidden:
        assert token not in src, f"{token!r} still present in {module.__name__}"


# --- taps ---------------------------------------------------------------


def test_taps_source_has_no_raw_sql():
    import poindexter.cli.taps as taps

    _assert_no_raw_sql(taps)


def test_taps_list_renders_rows():
    from poindexter.cli.taps import taps_group

    rows = [{
        "name": "rss", "handler_name": "h", "tap_type": "singer",
        "schedule": "@daily", "enabled": True, "last_run_at": None,
        "total_runs": 3, "total_records": 10, "last_error": None,
    }]
    with patch("poindexter.cli.taps.run_service", _fake_run_service), patch(
        "poindexter.services.declarative_config_service.list_rows",
        new=AsyncMock(return_value=rows),
    ):
        result = CliRunner().invoke(taps_group, ["list"])
    assert result.exit_code == 0
    assert "rss" in result.output


def test_taps_enable_missing_reports_and_exits():
    from poindexter.cli.taps import taps_group

    with patch("poindexter.cli.taps.run_service", _fake_run_service), patch(
        "poindexter.services.declarative_config_service.get_row",
        new=AsyncMock(return_value=None),
    ):
        result = CliRunner().invoke(taps_group, ["enable", "ghost"])
    assert result.exit_code == 1
    assert "no tap named" in result.output


def test_taps_create_delegates_and_prints_the_row():
    from poindexter.cli.taps import taps_group

    created = AsyncMock(return_value={"name": "t1", "enabled": True, "tap_type": "rss"})
    with patch("poindexter.cli.taps.run_service", _fake_run_service), patch(
        "poindexter.services.tap_admin.create_tap", created,
    ):
        result = CliRunner().invoke(taps_group, [
            "create", "t1", "--type", "rss", "--niche", "glad-labs",
            "--config", '{"feed_url": "https://e.x/feed"}', "--schedule", "every 6 hours",
        ])
    assert result.exit_code == 0, result.output
    assert "t1: created (enabled)" in result.output
    kw = created.await_args.kwargs
    assert (kw["name"], kw["tap_type"], kw["niche_slug"], kw["schedule"]) == ("t1", "rss", "glad-labs", "every 6 hours")
    assert kw["config"] == {"feed_url": "https://e.x/feed"} and kw["enabled"] is True


def test_taps_create_refusal_exits_with_the_reason():
    from poindexter.cli.taps import taps_group
    from poindexter.services.tap_admin import TapAdminError

    with patch("poindexter.cli.taps.run_service", _fake_run_service), patch(
        "poindexter.services.tap_admin.create_tap",
        AsyncMock(side_effect=TapAdminError("no topic source 'rsss'; registered: rss")),
    ):
        result = CliRunner().invoke(taps_group, ["create", "t1", "--type", "rsss", "--niche", "x"])
    assert result.exit_code == 1 and "no topic source 'rsss'" in result.output


def test_taps_create_rejects_bad_json_before_any_call():
    from poindexter.cli.taps import taps_group

    created = AsyncMock()
    with patch("poindexter.services.tap_admin.create_tap", created):
        result = CliRunner().invoke(taps_group, ["create", "t1", "--type", "rss", "--config", "{nope"])
    assert result.exit_code == 1 and "not valid JSON" in result.output
    created.assert_not_awaited()


def test_taps_delete_needs_yes_and_reports_a_miss():
    from poindexter.cli.taps import taps_group

    deleted = AsyncMock(return_value=False)
    with patch("poindexter.cli.taps.run_service", _fake_run_service), patch(
        "poindexter.services.tap_admin.delete_tap", deleted,
    ):
        refused = CliRunner().invoke(taps_group, ["delete", "t1"])
        missing = CliRunner().invoke(taps_group, ["delete", "ghost", "--yes"])
    assert refused.exit_code == 1 and "without --yes" in refused.output
    assert missing.exit_code == 1 and "no tap named 'ghost'" in missing.output
    deleted.assert_awaited_once()


def test_taps_run_loads_handlers_before_dispatch():
    """Regression: `poindexter taps run` used to call tap_runner.run_all
    without ever importing the handler modules, so the registry was always
    empty and every tap dispatch failed with HandlerRegistrationError."""
    from poindexter.cli.taps import taps_group

    calls: list[str] = []

    def _fake_load_all():
        calls.append("load_all")

    async def _fake_run_all(pool, site_config=None, only_names=None):
        calls.append("run_all")
        from poindexter.services.integrations.tap_runner import RunSummary
        return RunSummary(taps=[], total_records=0, total_failed=0)

    with (
        patch("poindexter.cli.taps.run_service", _fake_run_service),
        patch("poindexter.services.integrations.handlers.load_all", _fake_load_all),
        patch("poindexter.services.integrations.tap_runner.run_all", _fake_run_all),
    ):
        result = CliRunner().invoke(taps_group, ["run", "rss"])

    assert result.exit_code == 0
    assert calls == ["load_all", "run_all"]


def test_taps_run_passes_site_config_for_secret_resolution():
    """Regression (#857/#2502 follow-up): tap_singer_subprocess resolves
    config.secret_fields via site_config.get_secret(), raising ValueError
    when site_config is None. `poindexter taps run` used to call
    tap_runner.run_all with no site_config at all, so any tap with
    secret_fields set (gsc_main, ga4_main) failed every manual CLI run even
    though the scheduled job path (services/jobs/run_taps.py) worked fine."""
    from poindexter.cli.taps import taps_group
    from poindexter.services.site_config import SiteConfig

    captured: dict = {}

    async def _fake_run_all(pool, site_config=None, only_names=None):
        captured["site_config"] = site_config
        from poindexter.services.integrations.tap_runner import RunSummary
        return RunSummary(taps=[], total_records=0, total_failed=0)

    with (
        patch("poindexter.cli.taps.run_service", _fake_run_service),
        patch("poindexter.services.integrations.handlers.load_all", lambda: None),
        patch("poindexter.services.integrations.tap_runner.run_all", _fake_run_all),
    ):
        result = CliRunner().invoke(taps_group, ["run", "gsc_main"])

    assert result.exit_code == 0
    assert isinstance(captured["site_config"], SiteConfig)


def test_taps_enable_existing_upserts_enabled_true():
    from poindexter.cli.taps import taps_group

    captured: dict = {}

    async def _fake_upsert(pool, surface, payload):
        captured.update(payload)
        return payload

    existing = {"name": "rss", "enabled": False, "config": {}, "metadata": {}}
    with patch("poindexter.cli.taps.run_service", _fake_run_service), patch(
        "poindexter.services.declarative_config_service.get_row",
        new=AsyncMock(return_value=existing),
    ), patch("poindexter.services.declarative_config_service.upsert_row", new=_fake_upsert):
        result = CliRunner().invoke(taps_group, ["enable", "rss"])
    assert result.exit_code == 0
    assert captured["name"] == "rss"
    assert captured["enabled"] is True


# --- retention ----------------------------------------------------------


def test_retention_source_has_no_raw_sql():
    import poindexter.cli.retention as retention

    _assert_no_raw_sql(retention)


def test_retention_list_renders_rows():
    from poindexter.cli.retention import retention_group

    rows = [{
        "name": "prune-sessions", "handler_name": "delete", "table_name": "claude_sessions",
        "ttl_days": 30, "enabled": True, "last_run_at": None, "last_error": None,
        "total_runs": 5, "total_deleted": 100,
    }]
    with patch("poindexter.cli.retention.run_service", _fake_run_service), patch(
        "poindexter.services.declarative_config_service.list_rows",
        new=AsyncMock(return_value=rows),
    ):
        result = CliRunner().invoke(retention_group, ["list"])
    assert result.exit_code == 0
    assert "prune-sessions" in result.output


def test_retention_enable_missing_reports_and_exits():
    from poindexter.cli.retention import retention_group

    with patch("poindexter.cli.retention.run_service", _fake_run_service), patch(
        "poindexter.services.declarative_config_service.get_row",
        new=AsyncMock(return_value=None),
    ):
        result = CliRunner().invoke(retention_group, ["enable", "ghost"])
    assert result.exit_code == 1
    assert "no policy named" in result.output


def test_retention_run_loads_handlers_before_dispatch():
    """Regression: `poindexter retention run` used to call
    retention_runner.run_all without ever importing the handler modules,
    so the registry was always empty and every policy dispatch failed
    with HandlerRegistrationError (e.g. 'no handler registered under
    retention.embeddings_collapse. Known: []')."""
    from poindexter.cli.retention import retention_group

    calls: list[str] = []

    def _fake_load_all():
        calls.append("load_all")

    async def _fake_run_all(pool, *, site_config, only_names=None, dry_run=False):
        assert site_config is not None
        calls.append("run_all")
        from poindexter.services.integrations.retention_runner import PolicyResult, RunSummary
        return RunSummary(policies=[PolicyResult(name="x", ok=True, duration_ms=1)], total_deleted=0, total_summarized=0, total_failed=0)

    with (
        patch("poindexter.cli.retention.run_service", _fake_run_service),
        patch("poindexter.services.integrations.handlers.load_all", _fake_load_all),
        patch("poindexter.services.integrations.retention_runner.run_all", _fake_run_all),
        patch("poindexter.cli._bootstrap.cli_site_config", lambda _pool: AsyncMock()),
    ):
        result = CliRunner().invoke(retention_group, ["run", "embeddings.collapse.claude_sessions"])

    assert result.exit_code == 0
    assert calls == ["load_all", "run_all"]


def test_retention_config_show_prints_config_json():
    from poindexter.cli.retention import retention_group

    row = {"name": "p", "config": {"batch_size": 500, "source_table": "posts"}, "metadata": {}}
    with patch("poindexter.cli.retention.run_service", _fake_run_service), patch(
        "poindexter.services.declarative_config_service.get_row",
        new=AsyncMock(return_value=row),
    ):
        result = CliRunner().invoke(retention_group, ["config", "show", "p"])
    assert result.exit_code == 0
    import json
    parsed = json.loads(result.output)
    assert parsed == {"batch_size": 500, "source_table": "posts"}


def test_retention_config_show_missing_exits_1():
    from poindexter.cli.retention import retention_group

    with patch("poindexter.cli.retention.run_service", _fake_run_service), patch(
        "poindexter.services.declarative_config_service.get_row",
        new=AsyncMock(return_value=None),
    ):
        result = CliRunner().invoke(retention_group, ["config", "show", "ghost"])
    assert result.exit_code == 1
    assert "no policy named" in result.output


def test_retention_config_set_patches_config_keys():
    from poindexter.cli.retention import retention_group

    existing = {"name": "p", "config": {"source_table": "posts", "batch_size": 100}, "metadata": {}}
    captured: dict = {}

    async def _fake_upsert(pool, surface, payload):
        captured.update(payload)
        return {**payload}

    with patch("poindexter.cli.retention.run_service", _fake_run_service), patch(
        "poindexter.services.declarative_config_service.get_row",
        new=AsyncMock(return_value=existing),
    ), patch("poindexter.services.declarative_config_service.upsert_row", new=_fake_upsert):
        result = CliRunner().invoke(
            retention_group, ["config", "set", "p", "batch_size=500", "dry_run=true"]
        )
    assert result.exit_code == 0
    assert captured["config"]["batch_size"] == 500
    assert captured["config"]["dry_run"] is True
    assert captured["config"]["source_table"] == "posts"  # existing key preserved


def test_retention_config_set_coerces_types():
    from poindexter.cli.retention import _coerce

    assert _coerce("true") is True
    assert _coerce("false") is False
    assert _coerce("42") == 42
    assert isinstance(_coerce("42"), int)
    assert _coerce("3.14") == 3.14
    assert isinstance(_coerce("3.14"), float)
    assert _coerce("posts") == "posts"
    assert isinstance(_coerce("posts"), str)


def test_retention_config_set_missing_policy_exits_1():
    from poindexter.cli.retention import retention_group

    with patch("poindexter.cli.retention.run_service", _fake_run_service), patch(
        "poindexter.services.declarative_config_service.get_row",
        new=AsyncMock(return_value=None),
    ):
        result = CliRunner().invoke(
            retention_group, ["config", "set", "ghost", "batch_size=500"]
        )
    assert result.exit_code == 1
    assert "no policy named" in result.output


def test_retention_config_set_bad_pair_format_exits():
    from poindexter.cli.retention import retention_group

    existing = {"name": "p", "config": {}, "metadata": {}}
    with patch("poindexter.cli.retention.run_service", _fake_run_service), patch(
        "poindexter.services.declarative_config_service.get_row",
        new=AsyncMock(return_value=existing),
    ):
        result = CliRunner().invoke(
            retention_group, ["config", "set", "p", "not_a_key_value_pair"]
        )
    assert result.exit_code != 0


# --- webhooks -----------------------------------------------------------


def test_webhooks_source_has_no_raw_sql():
    import poindexter.cli.webhooks as webhooks

    _assert_no_raw_sql(webhooks)


def test_webhooks_list_renders_rows():
    from poindexter.cli.webhooks import webhooks_group

    rows = [{
        "name": "ls-hook", "direction": "inbound", "handler_name": "lemonsqueezy",
        "signing_algorithm": "hmac-sha256", "enabled": True, "secret_key_ref": "wh_ls",
        "last_success_at": None, "total_success": 9, "total_failure": 0, "last_error": None,
    }]
    with patch("poindexter.cli.webhooks.run_service", _fake_run_service), patch(
        "poindexter.services.declarative_config_service.list_rows",
        new=AsyncMock(return_value=rows),
    ):
        result = CliRunner().invoke(webhooks_group, ["list"])
    assert result.exit_code == 0
    assert "ls-hook" in result.output


def test_webhooks_set_secret_without_ref_errors():
    from poindexter.cli.webhooks import webhooks_group

    row = {"name": "ls-hook", "secret_key_ref": None}
    with patch("poindexter.cli.webhooks.run_service", _fake_run_service), patch(
        "poindexter.services.declarative_config_service.get_row",
        new=AsyncMock(return_value=row),
    ):
        result = CliRunner().invoke(
            webhooks_group, ["set-secret", "ls-hook", "--value", "s3cr3t"]
        )
    assert result.exit_code == 1
    assert "secret_key_ref" in result.output


# --- qa-gates -----------------------------------------------------------


def test_qa_gates_source_has_no_raw_sql():
    import poindexter.cli.qa_gates as qa_gates

    _assert_no_raw_sql(qa_gates)


def test_qa_gates_list_orders_by_execution_order():
    from poindexter.cli.qa_gates import qa_gates_group

    rows = [
        {"name": "b", "execution_order": 20, "reviewer": "critic",
         "required_to_pass": True, "enabled": True, "total_runs": 1,
         "total_rejections": 0, "last_error": None},
        {"name": "a", "execution_order": 10, "reviewer": "programmatic",
         "required_to_pass": True, "enabled": True, "total_runs": 1,
         "total_rejections": 0, "last_error": None},
    ]
    with patch("poindexter.cli.qa_gates.run_service", _fake_run_service), patch(
        "poindexter.services.declarative_config_service.list_rows",
        new=AsyncMock(return_value=rows),
    ):
        result = CliRunner().invoke(qa_gates_group, ["list"])
    assert result.exit_code == 0
    # execution_order 10 row must render before the 20 row
    assert result.output.index("programmatic") < result.output.index("critic")


def test_qa_gates_reorder_upserts_execution_order():
    from poindexter.cli.qa_gates import qa_gates_group

    captured: dict = {}

    async def _fake_upsert(pool, surface, payload):
        captured.update(payload)
        return payload

    existing = {"name": "qa.critic", "execution_order": 10, "config": {}, "metadata": {}}
    with patch("poindexter.cli.qa_gates.run_service", _fake_run_service), patch(
        "poindexter.services.declarative_config_service.get_row",
        new=AsyncMock(return_value=existing),
    ), patch("poindexter.services.declarative_config_service.upsert_row", new=_fake_upsert):
        result = CliRunner().invoke(qa_gates_group, ["reorder", "qa.critic", "5"])
    assert result.exit_code == 0
    assert captured["execution_order"] == 5


def test_qa_gates_require_upserts_required_to_pass_true():
    from poindexter.cli.qa_gates import qa_gates_group

    captured: dict = {}

    async def _fake_upsert(pool, surface, payload):
        captured.update(payload)
        return payload

    # An advisory rail with live telemetry counters — graduating it must
    # flip required_to_pass without disturbing enabled/counters.
    existing = {
        "name": "qa.vision", "required_to_pass": False, "enabled": True,
        "total_runs": 7, "total_rejections": 2, "config": {}, "metadata": {},
    }
    with patch("poindexter.cli.qa_gates.run_service", _fake_run_service), patch(
        "poindexter.services.declarative_config_service.get_row",
        new=AsyncMock(return_value=existing),
    ), patch("poindexter.services.declarative_config_service.upsert_row", new=_fake_upsert):
        result = CliRunner().invoke(qa_gates_group, ["require", "qa.vision"])
    assert result.exit_code == 0
    assert captured["required_to_pass"] is True
    # The rest of the row rides along untouched (enabled stays true).
    assert captured["enabled"] is True
    assert "required_to_pass" in result.output


def test_qa_gates_advisory_upserts_required_to_pass_false():
    from poindexter.cli.qa_gates import qa_gates_group

    captured: dict = {}

    async def _fake_upsert(pool, surface, payload):
        captured.update(payload)
        return payload

    existing = {
        "name": "qa.vision", "required_to_pass": True, "enabled": True,
        "config": {}, "metadata": {},
    }
    with patch("poindexter.cli.qa_gates.run_service", _fake_run_service), patch(
        "poindexter.services.declarative_config_service.get_row",
        new=AsyncMock(return_value=existing),
    ), patch("poindexter.services.declarative_config_service.upsert_row", new=_fake_upsert):
        result = CliRunner().invoke(qa_gates_group, ["advisory", "qa.vision"])
    assert result.exit_code == 0
    assert captured["required_to_pass"] is False
    assert "advisory" in result.output


def test_qa_gates_require_missing_reports_and_exits():
    from poindexter.cli.qa_gates import qa_gates_group

    with patch("poindexter.cli.qa_gates.run_service", _fake_run_service), patch(
        "poindexter.services.declarative_config_service.get_row",
        new=AsyncMock(return_value=None),
    ):
        result = CliRunner().invoke(qa_gates_group, ["require", "ghost"])
    assert result.exit_code == 1
    assert "no qa_gates row named" in result.output


# --- publishers ---------------------------------------------------------


def test_publishers_source_has_no_raw_sql():
    import poindexter.cli.publishers as publishers

    _assert_no_raw_sql(publishers)


def test_publishers_list_renders_rows():
    from poindexter.cli.publishers import publishers_group

    rows = [{
        "name": "bluesky_main", "platform": "bluesky", "handler_name": "bluesky",
        "enabled": True, "last_run_at": None, "total_runs": 4, "total_failures": 0,
        "last_error": None,
    }]
    with patch("poindexter.cli.publishers.run_service", _fake_run_service), patch(
        "poindexter.services.declarative_config_service.list_rows",
        new=AsyncMock(return_value=rows),
    ):
        result = CliRunner().invoke(publishers_group, ["list"])
    assert result.exit_code == 0
    assert "bluesky_main" in result.output


def test_publishers_set_secret_prefix_mismatch_errors():
    from poindexter.cli.publishers import publishers_group

    row = {"name": "bluesky_main", "credentials_ref": "bluesky_"}
    with patch("poindexter.cli.publishers.run_service", _fake_run_service), patch(
        "poindexter.services.declarative_config_service.get_row",
        new=AsyncMock(return_value=row),
    ):
        result = CliRunner().invoke(
            publishers_group,
            ["set-secret", "bluesky_main", "wrong_key", "--value", "x"],
        )
    assert result.exit_code == 1
    assert "prefix" in result.output


@pytest.mark.parametrize("args, summary_kwargs, says", [
    (["run", "ghost"], {"policies": [], "total_failed": 0}, "no enabled policy named 'ghost'"),
    (["run"], {"policies": [], "total_failed": 1}, "total_failed"),
])
def test_retention_run_that_did_not_work_exits_1(args, summary_kwargs, says):
    from poindexter.cli.retention import retention_group
    from poindexter.services.integrations.retention_runner import RunSummary

    summary = RunSummary(total_deleted=0, total_summarized=0, **summary_kwargs)
    with (
        patch("poindexter.cli.retention.run_service", _fake_run_service),
        patch("poindexter.cli._bootstrap.cli_site_config", lambda _pool: AsyncMock()),
        patch(
            "poindexter.services.integrations.retention_runner.run_all",
            AsyncMock(return_value=summary),
        ),
    ):
        result = CliRunner().invoke(retention_group, args)
    assert result.exit_code == 1
    assert says in result.output


def test_publishers_fire_says_it_is_retired():
    from poindexter.cli.publishers import publishers_group

    result = CliRunner().invoke(publishers_group, ["fire", "youtube_main"])
    assert result.exit_code == 1
    assert "media approve" in result.output
