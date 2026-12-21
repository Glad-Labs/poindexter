"""Click CLI tests for ``poindexter posts seo-titles``.

It lists live posts whose SEO <title> is over 60 chars with the replacement
``snippet_repair.plan_seo_title_backfill`` picks, and writes only on --apply,
each change through PATCH /api/posts/{id}. The plan and the HTTP helper are
patched so no test touches a database or the worker.
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, patch

from click.testing import CliRunner

from poindexter.cli.posts import posts_group
from poindexter.modules.content.snippet_repair import SeoTitleFix

_LONG = "Solidigm Will Spend $45 Billion on a US Flash Memory Plant, and the Timing Is the Story"
_FIXES = [
    SeoTitleFix("a" * 36, "solidigm", "published", _LONG,
                "Solidigm Plans $45 Billion US Flash Memory Plant", "generated"),
    SeoTitleFix("b" * 36, "no-gen", "published", _LONG, _LONG, "title"),
]


def _invoke(args, *, patch_side_effect=None):
    plan = AsyncMock(return_value=list(_FIXES))
    patch_ = AsyncMock(return_value={"success": True}, side_effect=patch_side_effect)
    with patch("poindexter.cli.posts._plan_seo_title_backfill", new=plan), \
         patch("poindexter.cli.posts._patch_post", new=patch_):
        result = CliRunner().invoke(posts_group, ["seo-titles", *args])
    return result, patch_


def test_lists_without_writing():
    result, patch_ = _invoke([])
    assert result.exit_code == 0, result.output
    patch_.assert_not_awaited()
    assert "Solidigm Plans $45 Billion US Flash Memory Plant" in result.output
    assert "2 post(s) over 60 chars; 1 with a replacement." in result.output
    assert "--apply" in result.output


def test_json_lists_every_post():
    result, patch_ = _invoke(["--json"])
    assert result.exit_code == 0, result.output
    rows = json.loads(result.output)
    assert [(r["slug"], r["changes"]) for r in rows] == [("solidigm", True), ("no-gen", False)]
    patch_.assert_not_awaited()


def test_apply_patches_only_posts_with_a_replacement():
    result, patch_ = _invoke(["--apply"])
    assert result.exit_code == 0, result.output
    patch_.assert_awaited_once_with("a" * 36, {"seo_title": "Solidigm Plans $45 Billion US Flash Memory Plant"})


def test_apply_reports_a_failed_update():
    result, _ = _invoke(["--apply"], patch_side_effect=RuntimeError("HTTP 500"))
    assert result.exit_code == 1
    assert "1 of 1 update(s) failed" in result.output
