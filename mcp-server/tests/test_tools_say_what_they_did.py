"""Tools must answer a wrong or broad request with something the caller can act on."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

MCP_SERVER_DIR = Path(__file__).resolve().parent.parent
if str(MCP_SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(MCP_SERVER_DIR))

import server  # noqa: E402

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def _pool(monkeypatch):
    monkeypatch.setattr(server, "_get_pool", AsyncMock(return_value=object()))


# --- task ids ---------------------------------------------------------------


async def test_a_short_task_id_goes_to_the_route_which_refuses_an_ambiguous_one():
    refusal = {"error": "HTTP 409", "detail": "Ambiguous id prefix 'abcd1234' matches 2 tasks"}
    with patch.object(server, "_api", AsyncMock(return_value=refusal)) as api:
        out = await server.approve_and_publish_post("abcd1234")
    assert api.await_args[0][1] == "/api/tasks/abcd1234/approve"
    assert "Ambiguous id prefix" in out


# --- list_tasks -------------------------------------------------------------


async def test_unknown_task_status_names_the_real_ones():
    with (
        patch("poindexter.services.tasks_mcp.list_tasks", AsyncMock(return_value=[])),
        patch(
            "poindexter.services.tasks_mcp.statuses_in_use",
            AsyncMock(return_value=["approved", "awaiting_approval"]),
        ),
    ):
        out = await server.list_tasks(status="waiting")
    assert "'waiting'" in out and "awaiting_approval" in out


@pytest.mark.parametrize(("title", "shown"), [("The Title", "The Title"), ("", "the topic")])
async def test_tasks_show_the_title_once_there_is_one(title, shown):
    row = {
        "task_id": "a" * 36, "title": title, "topic": "the topic",
        "status": "approved", "quality_score": 90, "qa_flagged": False,
    }
    with patch("poindexter.services.tasks_mcp.list_tasks", AsyncMock(return_value=[row])):
        assert (await server.list_tasks()).endswith(f"| {shown}")


# --- list_settings ----------------------------------------------------------


@pytest.fixture
def settings(monkeypatch):
    rows = [
        SimpleNamespace(key="daily_limit", value="2", category="cost", description="Cap on spend"),
        SimpleNamespace(key="site_name", value="x" * 5000, category="identity", description=None),
        *(
            SimpleNamespace(key=f"job_{i}", value="1", category="plugins", description="")
            for i in range(150)
        ),
    ]
    monkeypatch.setattr(
        "poindexter.services.admin_db.AdminDatabase.get_all_settings", AsyncMock(return_value=rows)
    )


async def test_no_arguments_lists_categories_not_every_setting(settings):
    out = await server.list_settings()
    assert "152 settings" in out and "plugins: 150" in out
    assert "job_1" not in out


@pytest.mark.parametrize("search", ["LIMIT", "cap on"])
async def test_search_reads_keys_and_descriptions(settings, search):
    out = await server.list_settings(search=search)
    assert "daily_limit [cost] = 2" in out and "site_name" not in out


async def test_long_values_and_long_lists_are_cut_and_say_so(settings):
    assert "(5000 characters)" in await server.list_settings("identity")
    out = await server.list_settings("plugins")
    assert "Settings (150)" in out and "50 more" in out and len(out) < 10_000


async def test_unknown_category_lists_the_real_ones(settings):
    out = await server.list_settings("costs")
    assert "No category 'costs'" in out and "cost: 1" in out


# --- search_memory ----------------------------------------------------------


async def test_singular_source_names_still_work():
    with patch.object(server, "_api", AsyncMock(return_value={"hits": []})) as api:
        await server.search_memory("q", source_filter="post")
    assert "source_table=posts" in api.await_args[0][1]


async def test_unknown_source_is_refused_with_the_real_names():
    with patch.object(server, "_api", AsyncMock()) as api:
        out = await server.search_memory("q", source_filter="blog")
    api.assert_not_awaited()
    assert "claude_sessions" in out


# --- get_budget -------------------------------------------------------------


async def test_budget_shows_the_operators_limits():
    from poindexter.services.site_config import SiteConfig

    config = SiteConfig(initial_config={"monthly_spend_limit_usd": "15"})
    with (
        patch.object(server, "_get_site_config", AsyncMock(return_value=config)),
        patch(
            "poindexter.services.cost_aggregation_service.get_spend_totals",
            AsyncMock(return_value={"daily_api_usd": 0.5}),
        ),
    ):
        out = json.loads(await server.get_budget())
    assert out == {
        "daily_api_usd": 0.5, "daily_api_limit_usd": 2.0, "monthly_api_limit_usd": 15.0,
    }


# --- error detail -----------------------------------------------------------


async def test_write_failures_keep_the_reason():
    refusal = {"error": "HTTP 403", "message": "that setting is read-only"}
    allowed = AsyncMock(return_value=(True, False))
    with (
        patch.object(server, "_api", AsyncMock(return_value=refusal)),
        patch("poindexter.services.agent_permissions.check_write_permission", allowed),
    ):
        assert "read-only" in await server.set_setting("k", "v")
        assert "read-only" in await server.rebuild_static_export()


# --- settings freshness -----------------------------------------------------


class _Settings:
    """A SiteConfig whose first ``failures`` loads do not succeed."""

    failures = 0
    loads = 0
    reloads = 0

    def __init__(self, **_kwargs):
        self.is_loaded = False

    async def load(self, _pool):
        _Settings.loads += 1
        self.is_loaded = _Settings.loads > _Settings.failures

    async def reload(self, _pool):
        _Settings.reloads += 1


@pytest.fixture
def fake_settings(monkeypatch):
    _Settings.failures = _Settings.loads = _Settings.reloads = 0
    monkeypatch.setattr("poindexter.services.site_config.SiteConfig", _Settings)
    monkeypatch.setattr(server, "_site_config", None)
    clock = SimpleNamespace(now=1000.0)
    monkeypatch.setattr(server.time, "monotonic", lambda: clock.now)
    return clock


async def test_a_failed_load_is_tried_again(fake_settings):
    _Settings.failures = 1
    assert not (await server._get_site_config()).is_loaded
    assert (await server._get_site_config()).is_loaded


async def test_settings_are_read_again_after_a_minute(fake_settings):
    first = await server._get_site_config()
    fake_settings.now += 59
    assert await server._get_site_config() is first and _Settings.reloads == 0
    fake_settings.now += 2
    assert await server._get_site_config() is first and _Settings.reloads == 1
    await server._get_site_config()
    assert (_Settings.loads, _Settings.reloads) == (1, 1)
