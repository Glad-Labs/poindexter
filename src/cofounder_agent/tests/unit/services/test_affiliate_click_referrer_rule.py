"""The parts of the affiliate referrer rule that need no database.

The rule itself is one SQL statement, tested on real Postgres in
``tests/integration_db/test_affiliate_click_referrer_rule.py``. What is here is
how three settings become that statement's three arguments.
"""

from __future__ import annotations

import pytest

from poindexter.services.affiliate_click_referrer_rule import (
    BLOCKED_HOSTS_KEY,
    ENABLED_KEY,
    parse_blocked_hosts,
    read_referrer_rule_settings,
    redirect_prefix,
    site_origin,
)
from poindexter.services.settings_defaults import DEFAULTS


@pytest.mark.parametrize(
    "site_url,expected",
    [
        ("https://www.example.com", "https://www.example.com"),
        ("https://www.example.com/", "https://www.example.com"),
        # An install served under a path still has a bare origin to forge.
        ("http://localhost:8002/site/", "http://localhost:8002"),
        ("HTTPS://WWW.Example.COM", "https://www.example.com"),
        ("", ""),
        ("   ", ""),
        ("not a url", ""),
        ("/relative/only", ""),
    ],
)
def test_site_origin(site_url, expected):
    assert site_origin(site_url) == expected


@pytest.mark.parametrize(
    "site_url,redirect_base,expected",
    [
        ("https://www.example.com", "/go", "https://www.example.com/go/"),
        ("https://www.example.com/", "/go/", "https://www.example.com/go/"),
        ("http://localhost:8002/site", "/go", "http://localhost:8002/site/go/"),
        # The Worker on its own subdomain: every URL under it is a redirect.
        ("https://www.example.com", "https://go.example.com", "https://go.example.com/"),
        ("https://www.example.com", "https://go.example.com/", "https://go.example.com/"),
        # Nothing to build a prefix from: '' means "this shape is not checked",
        # never "every referrer starts with it".
        ("https://www.example.com", "", ""),
        ("", "/go", ""),
        ("https://www.example.com", "go", ""),
        ("https://www.example.com", "/", ""),
    ],
)
def test_redirect_prefix(site_url, redirect_base, expected):
    assert redirect_prefix(site_url, redirect_base) == expected


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("", []),
        (None, []),
        ("example.com", ["example.com"]),
        (" Example.COM , old.example.com ", ["example.com", "old.example.com"]),
        # A pasted URL names its host.
        ("https://example.com/referrals", ["example.com"]),
        # www is NOT stripped: the apex and www are different hosts here, and
        # the reason to list one is that it is not the other.
        ("www.example.com", ["www.example.com"]),
        ("example.com,example.com,,", ["example.com"]),
    ],
)
def test_parse_blocked_hosts(raw, expected):
    assert parse_blocked_hosts(raw) == expected


def test_defaults_are_on_with_no_host_named():
    assert DEFAULTS[ENABLED_KEY] == "true"
    # A host is named by an operator who has looked at its rows, never seeded.
    assert DEFAULTS[BLOCKED_HOSTS_KEY] == ""


def test_settings_fall_back_to_the_seeded_defaults():
    settings = read_referrer_rule_settings({}.get)

    assert settings.enabled is True
    assert settings.site_origin == ""
    assert settings.redirect_prefix == ""
    assert settings.blocked_hosts == []


def test_settings_are_read_from_the_install():
    values = {
        ENABLED_KEY: "false",
        "site_url": "https://www.example.com/",
        "affiliate_redirect_base_url": "/go",
        BLOCKED_HOSTS_KEY: "example.com",
    }

    settings = read_referrer_rule_settings(values.get)

    assert settings.enabled is False
    assert settings.site_origin == "https://www.example.com"
    assert settings.redirect_prefix == "https://www.example.com/go/"
    assert settings.blocked_hosts == ["example.com"]
