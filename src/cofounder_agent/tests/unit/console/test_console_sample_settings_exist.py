"""The console's sample settings are settings the system still has.

``settings-data.js`` is a hand-kept copy that nothing compared with the seeds,
and by 2026-12-31 it listed 21 retired keys out of 57. The console is stripped
from the public mirror, so this skips where the file is absent.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

import poindexter
from poindexter.services.settings_defaults import DEFAULTS

_PACKAGE = Path(poindexter.__file__).resolve().parent
_SAMPLE = _PACKAGE.parent / "console" / "js" / "settings-data.js"
_BASELINE = _PACKAGE / "services" / "migrations" / "0000_baseline.seeds.sql"


def test_every_sample_setting_is_seeded():
    if not _SAMPLE.is_file():
        pytest.skip("console/ is not in this checkout (public mirror)")
    sample = re.findall(r"\bkey: '([^']+)'", _SAMPLE.read_text(encoding="utf-8"))
    assert len(sample) > 20, "the scan stopped finding keys"
    seeded = set(DEFAULTS) | set(
        re.findall(
            r"INSERT INTO app_settings .*? VALUES \('([^']+)',",
            _BASELINE.read_text(encoding="utf-8"),
        )
    )
    assert sorted(set(sample) - seeded) == []
