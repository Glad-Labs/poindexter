"""``load_all`` must import every handler module in the package.

A handler registers itself through its decorator, so a module that nothing
imports does not exist as far as dispatch is concerned. ``publishing_postiz_video``
shipped that way: its own tests import it directly and passed, while a
``publishing_adapters`` row naming ``postiz_video`` would have failed with
"unknown handler".
"""

from __future__ import annotations

import re
from pathlib import Path

from poindexter.services.integrations import handlers, registry

_DECORATOR = re.compile(r'^@register_handler\(\s*"([a-z_]+)",\s*"([a-z0-9_]+)"', re.MULTILINE)


def _declared() -> set[str]:
    package_dir = Path(handlers.__file__).parent
    return {
        f"{surface}.{name}"
        for path in package_dir.glob("*.py")
        for surface, name in _DECORATOR.findall(path.read_text(encoding="utf-8"))
    }


def test_load_all_registers_every_declared_handler() -> None:
    declared = _declared()
    assert len(declared) >= 16, f"the scan found too few handlers: {sorted(declared)}"

    handlers.load_all()

    assert declared - set(registry._REGISTRY) == set()
