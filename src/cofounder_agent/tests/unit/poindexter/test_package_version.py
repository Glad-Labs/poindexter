"""``poindexter.package_version()`` is what Sentry ``release`` tags carry.

It lives in ``poindexter/__init__.py`` on purpose: that file ships in every
image (the brain image copies only ``__init__.py`` + ``brain/``), and it must
never raise -- a version string is telemetry seasoning, not a boot dependency.
"""
from __future__ import annotations

import re
from pathlib import Path

import tomllib

import poindexter


def test_package_version_matches_the_backend_manifest():
    manifest = Path(poindexter.__file__).resolve().parents[1] / "pyproject.toml"
    expected = tomllib.loads(manifest.read_text(encoding="utf-8"))["project"]["version"]
    assert poindexter.package_version() == expected
    assert re.fullmatch(r"\d+\.\d+\.\d+.*", expected)


def test_package_version_never_raises(monkeypatch):
    # No manifest reachable and no installed distribution -> a sentinel, not an error.
    import importlib.metadata as md

    monkeypatch.setattr(poindexter, "__file__", "/nonexistent/poindexter/__init__.py")
    monkeypatch.setattr(md, "version", lambda _n: (_ for _ in ()).throw(md.PackageNotFoundError("poindexter")))
    assert poindexter.package_version() == "0.0.0+unknown"


# --------------------------------------------------------------------------
# What the worker reports as its own version
# --------------------------------------------------------------------------

def _manifest_version() -> str:
    manifest = Path(poindexter.__file__).resolve().parents[1] / "pyproject.toml"
    return tomllib.loads(manifest.read_text(encoding="utf-8"))["project"]["version"]


def test_config_app_version_is_the_manifest_version(monkeypatch):
    # /api/health, / and the OpenAPI document all report Config.app_version.
    # It read "0.0.0" from 2026-09-10 to 2026-12-22: the config module opened
    # a path one level too shallow after the package moved, and swallowed the
    # miss.
    from poindexter import config as config_module

    monkeypatch.delenv("APP_VERSION", raising=False)
    assert config_module._read_pyproject_version() == _manifest_version()
    assert config_module.get_config().app_version == _manifest_version()


def test_app_version_env_still_overrides(monkeypatch):
    from poindexter import config as config_module

    monkeypatch.setenv("APP_VERSION", "9.9.9-test")
    assert config_module.get_config().app_version == "9.9.9-test"


def test_config_does_not_read_the_manifest_itself():
    # One reader of the manifest. A second copy with its own path arithmetic
    # is how the worker came to report 0.0.0.
    import ast
    import inspect
    import textwrap

    from poindexter import config as config_module

    fn = ast.parse(textwrap.dedent(inspect.getsource(config_module._read_pyproject_version))).body[0]
    body = ast.unparse(ast.Module(body=fn.body[1:], type_ignores=[]))  # minus the docstring
    assert "package_version()" in body
    assert "pyproject" not in body and "open(" not in body
