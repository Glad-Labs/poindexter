#!/usr/bin/env python3
"""Fail when a seeded ``app_settings`` key is named nowhere in the code.

Why
===

Such a key gets a row, a description and an edit box in the console, and
changing it does nothing. On 2027-01-01 there were 17. The comments beside some
of them already said so ("now inert", "Setting this to 'false' has no effect").

``settings_phantom_read_lint.py`` is the other direction: code that reads a key
no seed defines.

What counts as naming a key is in ``poindexter/services/settings_key_references.py``.
Anything that ships and can read a setting is scanned: the backend, the MCP
servers, shell scripts, compose files, dashboards and the site. Tests, docs,
migrations and the files that only declare keys are not.

Fixing a failure
================

Read the setting, or remove it from every seed source and delete the row in a
migration that names what does its job now. If it has to stay, add it to
``ALLOWLIST`` with the reason. An entry whose key is read again, or is no longer
seeded, fails too.

On the public mirror the private files are missing, so a key only they read
would look unread. There this lint reports and passes.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib_public_mirror import on_public_mirror  # noqa: E402
from lib_scan_floor import require_dir, require_scanned  # noqa: E402

LINT = "settings_unread_seed_lint"
REPO = Path(__file__).resolve().parents[2]
PACKAGE = REPO / "src" / "cofounder_agent" / "poindexter"

ALLOWLIST = {
    "console_chat_brain": "chooses the chat's deep mode, which is planned (poindexter#952)",
    "discord_ops_channel_id": "the operator's own note of the channel; the webhook does the posting",
    "privacy_email": "identity the operator fills in; the site's legal pages carry their own copy",
    "telegram_alerts_enabled": "a control nothing enforces yet, kept until it is wired or retired",
    "writing_styles": "part of the published Pack interface (plugins/pack.py), which nothing loads yet",
}

# Everything outside the package that can read a setting.
ROOTS = ("src/cofounder_agent", "mcp-server", "mcp-server-gladlabs", "mcp-server-voice",
         "scripts", "infrastructure", "web")
SUFFIXES = {".py", ".sh", ".ps1", ".sql", ".json", ".yml", ".yaml", ".tmpl", ".toml", ".service",
            ".js", ".jsx", ".mjs", ".ts", ".tsx", ".html", ".alloy", ".conf"}
SKIP_DIRS = {"node_modules", ".next", "__pycache__", ".venv", "dist", "build", "coverage", "tests",
             "test", "__tests__", "fixtures", "migrations", "ci", "docs", "writing_samples"}
# Lists of keys that read none of them: lockfiles, the console's sample data.
SKIP_NAMES = {"package-lock.json", "package.json", "seed_app_settings.json", "settings-data.js"}


def _load_references():
    path = PACKAGE / "services" / "settings_key_references.py"
    spec = importlib.util.spec_from_file_location("settings_key_references", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sources(repo: Path, references) -> list[Path]:
    declarations = {PACKAGE / f for f in references.DECLARATION_FILES}
    found = sorted(repo.glob("docker-compose*.yml"))
    for root in ROOTS:
        stack = [repo / root]
        while stack:
            directory = stack.pop()
            if not directory.is_dir():
                continue
            for entry in sorted(directory.iterdir()):
                if entry.is_dir():
                    if entry.name not in SKIP_DIRS and not entry.is_symlink():
                        stack.append(entry)
                elif (
                    entry.suffix in SUFFIXES
                    and entry.name not in SKIP_NAMES
                    and entry not in declarations
                ):
                    found.append(entry)
    return found


def problems(seeded: set[str], named, allowlist: dict[str, str]) -> tuple[list[str], list[str]]:
    """``(unread keys, stale allowlist entries)``."""
    unread = sorted(k for k in seeded if k not in allowlist and not named(k))
    stale = sorted(k for k in allowlist if k not in seeded or named(k))
    return unread, stale


def main() -> int:
    require_dir(PACKAGE, lint=LINT)
    references = _load_references()
    seeded = references.seeded_keys(PACKAGE)
    require_scanned(len(seeded), lint=LINT, what="seeded keys", roots=(PACKAGE,))
    refs = references.scan(sources(REPO, references))
    require_scanned(refs.files, lint=LINT, roots=tuple(REPO / r for r in ROOTS))
    unread, stale = problems(seeded, refs.names, ALLOWLIST)

    for key in unread:
        print(f"  {key}: seeded, but no code names it")
    for key in stale:
        why = "is not seeded any more" if key not in seeded else "is named in the code now"
        print(f"  {key}: in ALLOWLIST, but {why}; remove the entry")
    if (unread or stale) and on_public_mirror():
        print(f"{LINT}: reported only. This is the public mirror, which lacks some readers.")
        return 0
    if unread or stale:
        print(f"{LINT}: FAIL. How to fix it is in this script's docstring.")
        return 1
    print(f"{LINT}: OK ({len(seeded)} seeded keys against {refs.files} files)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
