#!/usr/bin/env python3
"""Tests for the two coolant-temperature lookups against OpenLinkHub.

    python3 gladlabs-rig/test_coolant_lookup.py

Stdlib only, no network, no OpenLinkHub, no OpenRGB: urlopen is stubbed with
canned /api/devices/<serial> bodies, and sync.py's openrgb import is stubbed.

Both lookups find the XD pump ("Pump/Res") by TYPE on either LINK hub. They
used to read hub D88E channel 13. The 2026-12 rebuild re-cabled the chain, the
pump came back as hub 6FF3 channel 3, and OpenLinkHub crash-looped on the
native probe curve that pointed at the missing channel. The cases below pin
the properties that matter for a fan curve:

- the pump is found wherever it sits (any hub, any channel);
- the fan bridge fails HOT (46) when it cannot find a sane reading, so the
  fans ramp up rather than idle under load; the RGB sync returns None, which
  holds the last colour.
"""
import contextlib
import io
import json
import os
import runpy
import sys
import types
import unittest
import urllib.error
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "openlinkhub", "olh-coolant-temp")
SYNC = os.path.join(HERE, "openrgb", "sync.py")

HUB1 = "6FF347875FD0BA5D818DC599838DD666"
HUB2 = "D88EC280CF680350A725FEFCE85D887D"


def fan(ch, temp=24.0):
    return {"channelId": ch, "name": "iCUE LINK QX RGB", "description": "Fan",
            "IsTemperatureProbe": True, "temperature": temp}


def pump(ch, temp):
    return {"channelId": ch, "name": "iCUE LINK XD6 ELITE", "description": "Pump/Res",
            "IsTemperatureProbe": True, "temperature": temp}


def body(*devs):
    return {"device": {"devices": {str(d["channelId"]): d for d in devs}}}


class FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def fake_urlopen(hubs, calls):
    """hubs: serial -> body dict, or an Exception instance to raise."""
    def _open(url, timeout=None):
        serial = url.rsplit("/", 1)[-1]
        calls.append(serial)
        reply = hubs.get(serial, urllib.error.URLError("no such hub"))
        if isinstance(reply, Exception):
            raise reply
        return FakeResp(json.dumps(reply).encode())
    return _open


def run_script(hubs):
    """Run olh-coolant-temp end to end; return (stdout, hubs queried)."""
    calls, out = [], io.StringIO()
    with mock.patch("urllib.request.urlopen", fake_urlopen(hubs, calls)), \
            contextlib.redirect_stdout(out):
        try:
            runpy.run_path(SCRIPT, run_name="__main__")
        except SystemExit as e:
            assert e.code in (0, None), e.code
    return out.getvalue().strip(), calls


def load_sync():
    stub = types.ModuleType("openrgb")
    stub.OpenRGBClient = object
    utils = types.ModuleType("openrgb.utils")
    utils.RGBColor = lambda *a: a
    with mock.patch.dict(sys.modules, {"openrgb": stub, "openrgb.utils": utils}):
        return runpy.run_path(SYNC, run_name="sync")


class FanBridge(unittest.TestCase):
    def test_pump_on_hub1_channel3_post_rebuild_layout(self):
        out, calls = run_script({HUB1: body(fan(1), pump(3, 23.3), fan(4)),
                                 HUB2: body(fan(1), fan(10))})
        self.assertEqual(out, "23.3")
        self.assertEqual(calls, [HUB1], "pump on the first hub needs one request")

    def test_pump_on_hub2_channel13_pre_fire_layout(self):
        out, calls = run_script({HUB1: body(fan(1), fan(13)),
                                 HUB2: body(fan(1), pump(13, 28.7))})
        self.assertEqual(out, "28.7")
        self.assertEqual(calls, [HUB1, HUB2])

    def test_unreachable_first_hub_falls_through(self):
        out, _ = run_script({HUB1: urllib.error.URLError("refused"),
                             HUB2: body(pump(7, 31.0))})
        self.assertEqual(out, "31.0")

    def test_no_pump_anywhere_fails_hot(self):
        out, _ = run_script({HUB1: body(fan(1)), HUB2: body(fan(2))})
        self.assertEqual(out, "46")

    def test_api_down_fails_hot(self):
        out, _ = run_script({})
        self.assertEqual(out, "46")

    def test_absurd_readings_fail_hot(self):
        for bad in (0, 0.0, 120.0, None):
            with self.subTest(temp=bad):
                out, _ = run_script({HUB1: body(pump(3, bad))})
                self.assertEqual(out, "46")

    def test_malformed_body_fails_hot(self):
        out, _ = run_script({HUB1: {"device": {}}, HUB2: {"nope": 1}})
        self.assertEqual(out, "46")


class RgbSync(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sync = load_sync()

    def coolant(self, hubs):
        calls = []
        with mock.patch("urllib.request.urlopen", fake_urlopen(hubs, calls)):
            return self.sync["coolant_temp"]()

    def test_finds_pump_on_either_hub(self):
        self.assertEqual(self.coolant({HUB1: body(pump(3, 23.3))}), 23.3)
        self.assertEqual(self.coolant({HUB1: body(fan(1)), HUB2: body(pump(13, 28.7))}), 28.7)

    def test_missing_pump_returns_none_to_hold_last_colour(self):
        self.assertIsNone(self.coolant({HUB1: body(fan(1)), HUB2: body(fan(2))}))
        self.assertIsNone(self.coolant({}))


if __name__ == "__main__":
    unittest.main(verbosity=2)
