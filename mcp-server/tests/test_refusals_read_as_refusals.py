"""A refused change must never be worded as one that happened."""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

MCP_SERVER_DIR = Path(__file__).resolve().parent.parent
if str(MCP_SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(MCP_SERVER_DIR))

import server  # noqa: E402

# The worker's exception handler sends the reason as ``message``.
NOT_FOUND = {"error": "HTTP 404", "error_code": "NOT_FOUND", "message": "Task t-1 not found"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("tool", "args", "expected"),
    [
        ("approve_post", {}, "Failed: HTTP 404 — Task t-1 not found"),
        ("approve_and_publish_post", {}, "Failed: HTTP 404 — Task t-1 not found"),
        ("publish_post", {}, "Failed: HTTP 404 — Task t-1 not found"),
        ("reject_post", {"reason": "weak"}, "Not rejected: HTTP 404 — Task t-1 not found"),
        ("unapprove_post", {}, "Not reverted: HTTP 404 — Task t-1 not found"),
        ("retitle_post", {"title": "x"}, "Error: HTTP 404 — Task t-1 not found"),
    ],
)
async def test_the_reason_is_given(tool, args, expected):
    with patch.object(server, "_api", AsyncMock(return_value=NOT_FOUND)):
        assert await getattr(server, tool)(task_id="t-1", **args) == expected


@pytest.mark.asyncio
async def test_a_rejection_that_happened_still_says_so():
    with patch.object(server, "_api", AsyncMock(return_value={"status": "rejected"})):
        assert await server.reject_post(task_id="t-1", reason="weak") == "Rejected: rejected — weak"
