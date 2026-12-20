"""scripts/kuma_bootstrap.py must run in a container with no socket.io client.

The worker image does not ship ``python-socketio``. The script imported it at
module level, so the one time it was needed (rebuilding the Uptime Kuma
monitors after the 2026-10-31 drive loss) it died on ``ModuleNotFoundError``
before doing anything. It now fetches a pinned copy for the run.

The script is private to the operator tree, so every test skips where the
file is absent.
"""
from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parents[5] / "scripts" / "kuma_bootstrap.py"


def _load():
    if not _SCRIPT.is_file():
        pytest.skip("scripts/kuma_bootstrap.py is not in this tree")
    spec = importlib.util.spec_from_file_location("kuma_bootstrap_under_test", _SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_script_imports_without_socketio(monkeypatch):
    """Importing the module must not need the package at all."""
    monkeypatch.setitem(sys.modules, "socketio", None)  # import socketio -> ImportError
    module = _load()
    assert module.socketio is None
    assert len(module.DEFAULT_MONITORS) >= 10


def test_an_installed_socketio_is_used_without_calling_pip(monkeypatch):
    module = _load()
    fake = types.ModuleType("socketio")
    monkeypatch.setitem(sys.modules, "socketio", fake)

    def _no_pip(*args, **kwargs):
        raise AssertionError("pip must not run when socketio is importable")

    monkeypatch.setattr(module.subprocess, "run", _no_pip)
    assert module._load_socketio() is fake


def test_a_missing_socketio_is_fetched_pinned_into_a_temp_dir(monkeypatch, tmp_path):
    module = _load()
    monkeypatch.delitem(sys.modules, "socketio", raising=False)
    monkeypatch.setattr(sys, "path", [p for p in sys.path if "site-packages" not in p])
    target = tmp_path / "deps"
    monkeypatch.setattr(module.tempfile, "mkdtemp", lambda **_kw: str(target))
    registered = []
    monkeypatch.setattr(module.atexit, "register", lambda fn, *a, **_kw: registered.append((fn, a)))
    calls = []

    def _fake_pip(argv, **kwargs):
        calls.append(argv)
        target.mkdir()
        (target / "socketio.py").write_text("MARKER = 'fetched'\n")
        return types.SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr(module.subprocess, "run", _fake_pip)
    loaded = module._load_socketio()
    assert loaded.MARKER == "fetched"
    assert len(calls) == 1
    argv = calls[0]
    assert argv[:3] == [sys.executable, "-m", "pip"]
    assert argv[argv.index("--target") + 1] == str(target)
    assert argv[-1] == module.SOCKETIO_REQUIREMENT
    assert "==" in module.SOCKETIO_REQUIREMENT, "the run-time install must be pinned"
    # The temporary copy is removed when the process exits.
    assert registered and registered[0][0] is module.shutil.rmtree
    assert registered[0][1] == (str(target),)


def test_a_failed_fetch_stops_with_the_reason(monkeypatch, tmp_path):
    module = _load()
    monkeypatch.delitem(sys.modules, "socketio", raising=False)
    monkeypatch.setattr(sys, "path", [p for p in sys.path if "site-packages" not in p])
    monkeypatch.setattr(module.tempfile, "mkdtemp", lambda **_kw: str(tmp_path / "deps"))
    monkeypatch.setattr(module.atexit, "register", lambda *_a, **_kw: None)
    monkeypatch.setattr(
        module.subprocess, "run",
        lambda _argv, **_kw: types.SimpleNamespace(returncode=1, stderr="no route to pypi"),
    )
    with pytest.raises(SystemExit) as exc:
        module._load_socketio()
    assert "no route to pypi" in str(exc.value)
    assert module.SOCKETIO_REQUIREMENT in str(exc.value)
