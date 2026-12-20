#!/usr/bin/env python3
# scan-floor-exempt: diff-scoped; takes an explicit file list
"""Lint the source tree for content that would leak to the public mirror.

**Single source of truth for leak-guard patterns + allowlist.** This
module owns the canonical ``_LEAK_PATTERNS`` and ``_LEAK_GUARD_ALLOW``
arrays. Both enforcement layers consume them:

- **Pre-merge (CI):** ``.github/workflows/public-mirror-safety.yml``
  runs this script on every PR + push to ``main``. Fail-loud blocks
  the PR so the fix lands with the offending change.
- **Sync-time:** ``scripts/sync-to-github.sh`` invokes this script
  against the post-filter temp branch right before force-pushing to
  ``Glad-Labs/poindexter``. Belt-and-suspenders for anything that
  bypassed CI (direct push to main, hand-edit on the mirror, etc.).

Pre-2026-05-27 the bash sync script duplicated the pattern + allowlist
arrays inline. The duplication caused 5+ consecutive sync failures when
a test-fixture file was allowlisted on the CI side but not on the
sync-script side. Consolidating into this module removed that drift
class entirely.

How it works
============

1. **Classify every tracked file** as either ``WOULD_SHIP`` (sync filter
   keeps it) or ``WOULD_STRIP`` (sync filter removes it). The classifier
   mirrors the path patterns in ``sync-to-github.sh``. When the script
   runs from the post-filter temp branch, ``git ls-files`` already
   returns the stripped tree — both layers converge on the same
   file set.

2. **Run LEAK_PATTERNS against WOULD_SHIP files only.** A pattern hit in
   a WOULD_STRIP file is fine (that file never ships) — only flag the
   ones the public will actually see.

3. **Strip operator mirror-tooling instead of allowlisting it.** The leak
   guard + the app-settings doc generator name the operator values they
   redact, so they'd self-report. Earlier these were ``_LEAK_GUARD_ALLOW``
   exemptions — but an allowlisted file still SHIPS, so the guard's own
   ``_LEAK_PATTERNS`` literals went public (Glad-Labs/poindexter#1287). They
   are now in ``_STRIP_FILES`` (a stripped file is skipped by ``would_ship``),
   so the self-exemption list is empty and nothing both ships and self-reports.

4. **Report + exit nonzero on any violation**, with file + line + the
   pattern that matched so the PR author can fix in place.

Adding a new pattern
====================

When a new private value surfaces (new operator-overlay module, new
personal default, etc.):

1. Strip the value from source (or add to ``WOULD_STRIP_PATHS`` if it's
   a whole-file leak).
2. Add the pattern to ``_LEAK_PATTERNS`` below — one place, both
   layers pick it up automatically.
3. Run this script locally to verify (``python3
   scripts/ci/check_public_mirror_safety.py``).

The lone exception: ``Glad-Labs/glad-labs-stack`` lives inline in
``sync-to-github.sh`` instead of here. It's a post-rewrite belt-and-
suspenders check, scoped to the sync-time pass after the cosmetic sed
rewrite. Keeping it here would false-positive on every release-please
CHANGELOG entry in the source tree (those legitimately reference the
internal repo, the sync filter rewrites them to ``poindexter`` before
push).
"""

from __future__ import annotations

import fnmatch
import io
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

# Windows shells default stdout to cp1252, which crashes on the U+2192 etc.
# characters our leak-pattern descriptions or matched lines may contain.
# Force UTF-8 so the lint runs cleanly both in CI (Linux, UTF-8 already)
# and on the operator's PowerShell host.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
else:  # pragma: no cover — Python < 3.7 doesn't have reconfigure
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")


# ---------------------------------------------------------------------------
# Classification — which files ship to public, which are stripped.
# Mirror the path patterns in ``scripts/sync-to-github.sh`` so this lint
# stays in sync with what the sync filter actually does.
# ---------------------------------------------------------------------------


# Directories whose entire contents are stripped from public. Use trailing
# ``/`` so we match the directory prefix only (a file at ``web/foo`` matches
# the ``web/public-site/`` prefix only if it's literally under that path).
_STRIP_DIR_PREFIXES = (
    "web/public-site/",
    "web/storefront/",
    "marketing/",
    "packages/",
    "docs/brand/",
    "docs/experiments/",
    "docs/superpowers/",
    "src/cofounder_agent/writing_samples/",
    "mcp-server-gladlabs/",
    "gladlabs-rig/",
    "src/cofounder_agent/poindexter/modules/finance/",
    "src/cofounder_agent/tests/unit/modules/finance/",
    ".gitea/",
    ".shared-context/",
    ".design-sync/",  # claude.ai/design sync inputs for the stripped @glad-labs/brand package
    ".github/workflows-disabled/",
    # Vendored Semgrep rulesets — a credential-pattern corpus that public
    # push protection rejects on sight. Stripped lock-step with the git-rm
    # lines in sync-to-github.sh.
    "infrastructure/semgrep/",
    ".githooks/",
)

# NOTE — the operator console (``src/cofounder_agent/console/``) is deliberately
# ABSENT from this tuple even though ``sync-to-github.sh`` git-rm's it (#2137), so
# it does NOT ship (verified 404 on the mirror; pinned by
# ``test_sync_script_strips_operator_console``). Leaving it out keeps
# ``would_ship()`` = True for it, so the leak guard still SCANS the console —
# defense-in-depth on the operator UI, the most operator-context-heavy tree. This
# is the SAFE asymmetry (ship=no + scan=yes). Do NOT "align the lists" by adding
# the console here: that flips ``would_ship()`` to False, drops it out of scan
# scope, and silently retires the net that catches an operator literal in the UI
# (e.g. a hardcoded Tailnet IP) before a strip regression could leak it. Pinned by
# ``test_console_is_scanned_despite_being_stripped``.


# Specific files stripped from public. Wildcard with ``*`` is OK
# (matched via ``fnmatch``).
_STRIP_FILES = (
    "release-please-config.poindexter.json",
    "docs/operations/documentation-audit-2026-04-29.md",
    "docs/operations/migrations-audit-2026-04-27.md",
    "docs/operations/overnight-2026-04-27-summary.md",
    "docs/operations/public-site-audit-2026-04-27.md",
    "docs/operations/silent-failures-audit-2026-04-27.md",
    "docs/operations/test-coverage-2026-04-27.md",
    "docs/architecture/database-and-embeddings-plan-2026-04-24.md",
    "docs/architecture/module-v1-phase-1-plan-2026-05-13.md",
    "docs/architecture/module-v1-phase-2-plan-2026-05-13.md",
    "docs/architecture/declarative-data-plane-rfc-2026-04-24.md",
    "docs/operations/finance-module-operator.md",
    "docs/operations/self-hosted-ci-runner.md",
    # Operator Claude-memory junction runbook: load-bearing operator paths in
    # the Claude-projects encoding (see the C--Users-* leak pattern below) +
    # operator per-turn cost figures + a Windows-host setup. Operator-overlay;
    # strip like the sibling runbooks. Not referenced in docs.json nav.
    "docs/operations/voice-host-brain.md",
    # Private operator overlay — the operator's custom local Ollama tags
    # (gemma-4-31B-it-qat / glm-4.7-5090 / gemma-4-E2B-Q2) plus personal settings
    # (voice persona, exact GPU). The PUBLIC apply hook
    # (settings_defaults.apply_operator_overrides) no-ops when this module is
    # absent, so OSS installs keep the public defaults. Strip lock-step with the
    # git-rm line in sync-to-github.sh.
    "src/cofounder_agent/poindexter/services/operator_overrides.py",
    # Operator-identity RAG scrub overlay + its literal-carrying test (2026-07-07).
    "src/cofounder_agent/poindexter/services/operator_leak_patterns.py",
    "src/cofounder_agent/tests/unit/services/test_operator_leak_patterns.py",
    # The semgrep job cannot run on the mirror: its vendored rules are
    # stripped above, and the lint fails loud rather than scanning with none.
    ".github/workflows/semgrep.yml",
    ".woodpecker.yml",
    "scripts/migrate-poindexter-rename.sh",
    "scripts/sync-to-github.sh",
    "scripts/push-everywhere.sh",
    "scripts/install-git-hooks.sh",
    "scripts/system-health-check.sh",
    "scripts/claude-sessions.ps1",
    "scripts/background-services.ps1",
    "scripts/run-claude-session.cmd",
    "scripts/kuma_bootstrap.py",
    "src/cofounder_agent/tests/unit/scripts/test_kuma_bootstrap_socketio.py",
    "scripts/settings_defaults_extract.json",
    "scripts/settings_secret_keys.json",
    "src/cofounder_agent/poindexter/services/taps/claude_code_sessions.py",
    "src/cofounder_agent/tests/unit/services/test_claude_code_sessions_tap.py",
    "CLAUDE.md",
    "src/cofounder_agent/.coverage",
    ".github/COMMIT_MESSAGE_*.txt",
    ".github/create-tech-debt-issues.sh",
    ".github/tech-debt-issues.json",
    ".github/workflows/ci.yml",
    ".github/workflows/sync-to-public-poindexter.yml",
    ".github/workflows/release-please.yml",
    ".github/workflows/public-mirror-safety.yml",
    ".github/workflows/runner-healthcheck.yml",
    "docker-compose.local.yml",
    "skills/poindexter/gladlabs-config.json",
    "skills/openclaw/gladlabs-config.json",
    # .env.example and the bare single-container docker-compose.yml are RETIRED
    # (deleted from the tree, not stripped): that compose file had no Prefect, so
    # the public quickstart never dispatched a task, and its `cp .env.example
    # .env` step contradicted the bootstrap.toml design. The public default stack
    # is docker-compose.consumer.yml, launched by scripts/start-stack.sh from
    # ~/.poindexter/bootstrap.toml. Do not re-add either file here: nothing
    # ships them any more.
    # bootstrap.sh references stripped files (.env.example, docker-compose.local.yml)
    # and the dead Woodpecker CI (WOODPECKER_SECRET=...). poindexter setup --auto
    # covers the fresh-install flow. Stripped 2026-05-27 per security audit.
    "scripts/bootstrap.sh",
    # === Operator mirror-sync / doc-gen tooling (Glad-Labs/poindexter#1287) ===
    # The leak guard + the app-settings doc generator carry operator-private
    # values INLINE (Tailnet IP, Tailscale Funnel host, bank-balance /
    # hardware-cost figures, the operator's GitHub handle + name) as the
    # blocklist of things they redact. They were SHIPPING to the public mirror
    # — the guard whose job is to block operator-PII leaks was itself the leak,
    # because its `_LEAK_GUARD_ALLOW` self-exemption masked it. Both scripts
    # only ever execute on glad-labs-stack (the guard in CI + at sync time; the
    # doc generator nightly), so they're dead code on the mirror. Strip them so
    # the self-exemption below is honest, and strip their unit tests too (they
    # load the now-stripped scripts and would break the mirror's unit-tests run).
    "scripts/ci/check_public_mirror_safety.py",
    "scripts/regen-app-settings-doc.py",
    "src/cofounder_agent/tests/unit/scripts/test_check_public_mirror_safety_frontend_exts.py",
    "src/cofounder_agent/tests/unit/scripts/test_check_public_mirror_safety_gitea.py",
    "src/cofounder_agent/tests/unit/scripts/test_check_public_mirror_safety_multiline.py",
    "src/cofounder_agent/tests/unit/scripts/test_check_public_mirror_safety_name_regex.py",
    "src/cofounder_agent/tests/unit/scripts/test_check_public_mirror_safety_sentry_dsn.py",
    "src/cofounder_agent/tests/unit/scripts/test_check_public_mirror_safety_distribution_target.py",
    "src/cofounder_agent/tests/unit/scripts/test_check_public_mirror_safety_strip_list.py",
    "src/cofounder_agent/tests/unit/scripts/test_regen_app_settings_doc.py",
    # Added 2026-08-25: shipped for 16 days after #3147 introduced it, turning
    # every mirror unit-tests run red — its module-level _load_script() asserts
    # the stripped doc generator exists. check_stripped_script_test_references()
    # now blocks this class at PR time.
    "src/cofounder_agent/tests/unit/scripts/test_regen_app_settings_doc_guard.py",
    "src/cofounder_agent/tests/unit/scripts/test_sync_script_leak_guard_delegation.py",
    # Added 2026-09-28: rebuilds the mirror by running sync-to-github.sh against a
    # local remote, then runs the mirror's lint steps on the result. It drives
    # a script the mirror does not carry, so it can only run here.
    "src/cofounder_agent/tests/unit/scripts/test_ci_lints_on_public_mirror_tree.py",
    # Dashboards are not feature-gated for Poindexter Pro — Pro is a wholly
    # separate, out-of-tree private repo (Glad-Labs/poindexter-pro) that ships
    # a refreshed COPY of a curated board set; see the dashboard-strip block
    # in scripts/sync-to-github.sh for the full rationale. No dashboard is
    # stripped any more: mission-control.json was the one exception (stripped
    # for privacy, not monetization) and its operator literals are gone — see
    # _SHIPS_TO_PUBLIC below.
)


# Files that are public-bound BUT legitimately contain leak-shaped strings
# because they DEFINE the redaction blocklist. A genuinely-shipping
# pattern-definition file would go here so the lint doesn't self-report on
# its own pattern list.
#
# As of Glad-Labs/poindexter#1287 this is EMPTY. It used to allowlist the
# leak guard, the doc generator, the sync filter, and three of their contract
# tests — but those files carry operator-private literals inline, and
# allowlist + ships = the leak the guard was supposed to prevent (its own
# `_LEAK_PATTERNS` values were public on the mirror). The fix is to STRIP that
# whole operator mirror-tooling cluster (see `_STRIP_FILES`) instead of
# exempting it from the scan: a stripped file is skipped via ``would_ship()``,
# so it needs no self-exemption. The audit's root-cause #1 — "the guard never
# scans itself" — is moot once nothing is self-exempted. Keep the empty tuple
# (not a removal) so a future genuinely-public pattern-definition file has an
# obvious home, and add it to `_STRIP_FILES` first if it would carry literals.
_LEAK_GUARD_ALLOW: tuple[str, ...] = ()


# ---------------------------------------------------------------------------
# Files that SHIP to the public mirror and are deliberately scanned.
#
# This tuple is a cross-reference anchor that makes the ship-vs-strip decision
# explicit and machine-checkable. ``check_strip_coherence()`` (called from
# ``main()``) verifies that none of these files accidentally appear in
# ``_STRIP_FILES`` — the exact divergence that caused issue #1288, where
# ``.env.example`` was in ``_STRIP_FILES`` (skipping scan) while
# ``sync-to-github.sh`` intentionally shipped it (poindexter#607).
#
# Add a file here when:
#   - It ships to the public mirror (NOT in ``_STRIP_FILES``).
#   - It is *notable* enough that someone might be tempted to strip it:
#     e.g. it used to be stripped, or it contains env-var-shaped content.
#
# Do NOT list every shipped file — only the ones where the ship decision
# has been deliberate and documented.
# ---------------------------------------------------------------------------
_SHIPS_TO_PUBLIC: tuple[str, ...] = (
    # The public default stack (the bare docker-compose.yml and its
    # .env.example were retired in its favour). It carries the stack's service
    # topology and ${VAR} sentinels, so it must keep being scanned.
    "docker-compose.consumer.yml",
    # Gitleaks false-positive baseline: contains matched strings + commit SHAs
    # already public via git history; ships so the public CI gate works.
    ".gitleaks-baseline.json",
    # Public Mintlify config (rewritten at sync time to drop gladlabs.io URLs).
    "docs.json",
    # Used to be stripped as a "premium Grafana dashboard" under a retired
    # $9/mo monetization model. Dashboards aren't feature-gated (Pro ships a
    # curated copy via the separate Glad-Labs/poindexter-pro repo instead) and
    # this file has no independent leak content — removed from _STRIP_FILES
    # 2026-07-13. Listed here so a future reader doesn't re-strip it on sight
    # of the word "premium" without reading the full rationale.
    "infrastructure/grafana/dashboards/cost-analytics.json",
    # Was in _STRIP_FILES until 2026-09-23, stripped for privacy: it embedded
    # the operator's Tailscale Funnel voice URL and hardcoded operator-host
    # links to Prefect/Langfuse/Pyroscope/pgAdmin/etc. The voice link was
    # removed (the feature has been parked off since 2026-08-19 and the link
    # 404'd), and every service link now carries the
    # __POINDEXTER_SERVICE_HOST__ placeholder that the Grafana entrypoint
    # renders per-install from app_settings.operator_service_host. Nothing
    # operator-specific remains, so the board ships and OSS gains the
    # top-level dashboard it never had. Listed here — not allowlisted — so it
    # is SCANNED: re-introducing a hostname must redden CI, which is exactly
    # what _LEAK_GUARD_ALLOW failed to do.
    "infrastructure/grafana/dashboards/mission-control.json",
)


def check_strip_coherence() -> list[str]:
    """Return names of files that appear in BOTH _SHIPS_TO_PUBLIC and _STRIP_FILES.

    A non-empty result means the ship/strip decision is contradictory: the file
    is declared as intentionally public but the scanner would also skip it.
    This is exactly the bug that caused issue #1288.
    """
    strip_set = set(_STRIP_FILES)
    return [f for f in _SHIPS_TO_PUBLIC if f in strip_set]


def _stripped_python_script_basenames() -> dict[str, str]:
    """Map basename → strip-list entry for stripped ``scripts/**/*.py`` files.

    Only ``.py`` scripts matter here: they're the only strip-list entries a
    test can load via ``spec_from_file_location`` at collection time, and the
    ``.py``-only scope is what keeps ``check_stripped_script_test_references``
    at zero false positives (shipping tests DO mention stripped ``.sh``/``.ps1``
    files in comments — e.g. sync-to-github.sh in test_misc_silent_failures.py).
    Globbed entries are skipped: none cover scripts today, and a glob has no
    single basename to match on.
    """
    out: dict[str, str] = {}
    for entry in _STRIP_FILES:
        if "*" in entry:
            continue
        if entry.startswith("scripts/") and entry.endswith(".py"):
            out[Path(entry).name] = entry
    return out


def check_stripped_script_test_references(repo_root: Path) -> list[tuple[str, str]]:
    """Return (shipping test file, stripped script) pairs that would break the mirror.

    A test that loads a ``scripts/*.py`` helper by path (the
    ``spec_from_file_location`` pattern) collection-errors on the public mirror
    when the script is stripped but the test still ships — the mirror's whole
    unit-tests run dies at collection, not just that file. This exact miss has
    turned the mirror red twice: the sentry-dsn leak-guard test (#2906) and
    test_regen_app_settings_doc_guard.py (#3147 — red for 16 days, invisible
    because the mirror's checks gate nothing).

    Matching on the stripped script's BASENAME anywhere in the test's content
    is deliberately blunt: the load pattern varies (path-join fragments,
    docstring references), and a shipping test has no business referencing an
    operator-only script even in prose. If a legitimate mention ever appears,
    the fix is to strip that test too or reword the mention.
    """
    basenames = _stripped_python_script_basenames()
    if not basenames:
        return []
    violations: list[tuple[str, str]] = []
    for rel in _list_tracked_files(repo_root):
        if not rel.startswith("src/cofounder_agent/tests/"):
            continue
        if not rel.endswith(".py"):
            continue
        if not would_ship(rel):
            continue
        try:
            text = (repo_root / rel).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for base, entry in basenames.items():
            if base in text:
                violations.append((rel, entry))
    return violations


# Line-level rewrites the sync filter applies to specific files (the
# docs.json URL rewrite + the CHANGELOG private-key redaction in
# ``sync-to-github.sh``). Lines containing any of these substrings are
# dropped/rewritten before the file ships, so the lint ignores matches on
# them too — they never reach public.
#
# Keys: the file the rewrite is applied to.
# Values: list of literal substrings; a matching line is treated as stripped.
#
# NOTE: as of Module v1 Phase 5 (2026-06-04) there are NO substrate
# line-patches for private modules — module/job/CLI discovery is presence-
# based, so a private module is stripped by deleting its directory alone (no
# registry.py / cli/app.py surgery). The former PRIVATE_MODULE_REGISTRY_PATTERNS
# / PRIVATE_MODULE_CLI_PATTERNS mirrors were removed here in lock-step with
# sync-to-github.sh.
_SUBSTRATE_LINE_STRIPS: dict[str, tuple[str, ...]] = {
    # docs.json: the sync filter rewrites the two operator-branded gladlabs.io
    # URLs to poindexter-neutral equivalents before pushing (see docs.json
    # rewrite block in sync-to-github.sh, 2026-05-27 audit). The CI lint runs
    # against the pre-rewrite source tree and would false-positive on those
    # lines if we don't tell it they'll be substituted at sync time.
    # The gladlabs.io leak-guard pattern uses a SQL VALUES shape, so it doesn't
    # currently flag docs.json's JSON href/website strings — this entry is here
    # as belt-and-suspenders documentation. Mirror sync-to-github.sh's rewrite.
    "docs.json": (
        '"href": "https://gladlabs.io/product"',
        '"website": "https://www.gladlabs.io"',
    ),
    # release-please's auto-generated CHANGELOG entries can pick up commit
    # messages that mention private app_settings keys, hardware values, or
    # Tailnet hostnames. The sync filter (sync-to-github.sh, the CHANGELOG
    # line-redact pass) drops these whole lines before pushing, so the
    # lint must skip them too — otherwise every release-please merge
    # wedges the mirror on a line that won't actually ship.
    # Keep in lock-step with the LINE_REDACT_RE in sync-to-github.sh.
    "CHANGELOG.md": (
        "mercury_",
        "nightrider",
        "taild4f626",
        "7877.14",
        "362.75",
        "mattg-stack",
    ),
}


def _line_would_be_stripped(rel_path: str, line: str) -> bool:
    """Return True if the sync filter drops this line from the public copy.

    Lets the lint skip lines that match the substrate-patch step in
    ``sync-to-github.sh``. Without this we'd false-positive on lines the
    public mirror never sees.
    """
    patches = _SUBSTRATE_LINE_STRIPS.get(rel_path)
    if not patches:
        return False
    return any(p in line for p in patches)


# ---------------------------------------------------------------------------
# Leak patterns — values / strings that must never appear in public files.
# Single source of truth: both the CI pre-merge check and the sync-time
# guard in ``sync-to-github.sh`` invoke this module's ``main()`` to scan
# this list.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LeakPattern:
    regex: re.Pattern[str]
    label: str
    why: str  # Short reason — surfaces in the error so the PR author knows
    multiline: bool = False
    """When True, the pattern is scanned against the WHOLE file body (one
    ``re.search`` call over the file text) instead of line-by-line. Use
    for shapes that legitimately span multiple lines — e.g. SQL ``VALUES``
    tuples in test fixtures where the keyword and the literal land on
    different lines. The scan reports the line containing the START of
    the match. Default False so existing patterns keep their line-by-line
    semantics. Closes cycle-4 audit #243."""


_LEAK_PATTERNS = (
    LeakPattern(
        # EVERY operator tailnet address, past and present — this is an
        # identity list, deliberately NOT the whole 100.64.0.0/10 CGNAT
        # range. Broadening it to the range was tried on 2026-08-07 and
        # reverted: tests/unit/services/test_url_scraper_ssrf.py uses CGNAT
        # literals as fixtures to prove the scraper BLOCKS that range, and
        # those are legitimate public code. With no line-level exemption
        # (by design — see "Strip operator mirror-tooling instead of
        # allowlisting it" in the module docstring), a range match can only
        # be resolved by weakening a security test. Don't re-broaden it.
        #
        # WHEN THE TAILNET RE-ADDRESSES: add the new IP to this alternation.
        # 100.81.93.12  — Windows `nightrider`, retired in the Pop!_OS migration
        # 100.111.15.72 — Pop!_OS `nightrider-1`, current
        # The hostname patterns below need no such upkeep; they match the
        # MagicDNS name, which survives re-addressing.
        re.compile(r"\b100\.(?:81\.93\.12|111\.15\.72)\b"),
        "operator Tailnet IP",
        "Replace with localhost or <your-tailnet-ip> placeholder.",
    ),
    LeakPattern(
        re.compile(r"taild4f626\.ts\.net"),
        "operator Tailscale Funnel hostname",
        "Replace with <your-funnel-host>.ts.net placeholder.",
    ),
    LeakPattern(
        re.compile(r"\bnightrider\b"),
        "Tailscale Funnel fragment / test-fixture host",
        "Use 'test-host' or a generic placeholder in fixtures.",
    ),
    LeakPattern(
        re.compile(r"7877\.14"),
        "operator hardware cost total",
        "Hardware cost is per-operator — use 0 in seeds.",
    ),
    LeakPattern(
        re.compile(r"362\.75"),
        "Mercury bank balance literal",
        "Never seed a real bank balance — the value belongs in app_settings only.",
    ),
    LeakPattern(
        re.compile(r"mercury_"),
        "operator-overlay (Mercury) key name family",
        "The FinanceModule is private — strip the key reference or "
        "add it to the doc generator's _PRIVATE_KEY_PATTERNS.",
    ),
    LeakPattern(
        # Sentry/GlitchTip DSN: scheme://<key>@host/<project>, where <key> is
        # either a UUID (GlitchTip) or a 32-hex string (Sentry classic). The
        # hex/UUID shape is what keeps ordinary userinfo URLs (postgres, redis)
        # from tripping this. Added 2026-07-17 after baseline.seeds.sql shipped
        # the operator's real GlitchTip DSN to the public mirror — the row is
        # is_secret=false, so the squash's secret filter never saw it.
        re.compile(
            r"https?://(?:[0-9a-fA-F]{32}"
            r"|[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})@"
        ),
        "Sentry/GlitchTip DSN",
        "A DSN is per-operator. Seed sentry_dsn as '' — the SDK stays off "
        "when it is unset. Never seed a real DSN, even one on an internal "
        "host: it points every fresh install's error reporting at you.",
    ),
    LeakPattern(
        # ``[\\/]+`` (one-or-more separators) so the SOURCE-escaped form
        # ``C:\\Users\\mattm`` is caught alongside the single-separator and
        # forward-slash forms. In Python source a Windows path is written with
        # escaped backslashes (a bare ``C:\Users`` would be an invalid \U
        # unicode escape), so the doubled form is the NATURAL one in .py files
        # — and the old single-separator class missed it, leaking the operator
        # home path via .py docstrings (tap_corsair_csv.py, voice_brain_host.py;
        # 2026-06-13).
        re.compile(r"C:[\\/]+Users[\\/]+mattm"),
        "operator Windows home path",
        "Generalize the path — resolve from __file__ or a setting.",
    ),
    LeakPattern(
        re.compile(r"/c/Users/mattm"),
        "operator bash-style home path",
        "Generalize the path — resolve from $HOME or a setting.",
    ),
    LeakPattern(
        # Claude Code namespaces project memory under ~/.claude/projects/,
        # encoding the cwd by flattening the drive-colon + path separators into
        # dashes: ``C:\Users\mattm`` -> ``C--Users-mattm``. That encoded form
        # matched NEITHER path pattern above, so refs like
        # ``~/.claude/projects/C--Users-mattm/memory/...`` leaked the operator
        # username to the public mirror (audit-flagged 2026-06-13: 18 refs were
        # live across shipping docs). Scoped to the operator username — like the
        # two patterns above — so generic ``C--Users-<you>`` placeholders in
        # docs don't false-positive. ``re.IGNORECASE`` because Docker bind
        # mounts can lowercase Windows dir names (the path was observed in four
        # casings across the tree).
        re.compile(r"C--Users-mattm", re.IGNORECASE),
        "operator Claude-projects path encoding",
        "Generalize the path — Claude Code encodes C:\\Users\\<user> as "
        "C--Users-<user>; use a placeholder like C--Users-<you>.",
    ),
    LeakPattern(
        # The Linux successor to the pattern above. The Pop!_OS migration
        # re-keyed every Claude project scope from the Windows encoding to the
        # POSIX checkout path: ``/home/mattm/glad-labs-website`` ->
        # ``-home-mattm-glad-labs-website``. The Windows-only pattern above
        # stopped covering the live naming the moment that landed, so new refs
        # could leak the operator username unchecked — the same
        # Windows-shaped-leftover class of bug that blinded the memory tap
        # (poindexter#988). Scoped to the operator username so generic
        # ``-home-<you>-<project>`` placeholders don't false-positive.
        re.compile(r"-home-mattm", re.IGNORECASE),
        "operator Claude-projects path encoding (Linux)",
        "Generalize the path — Claude Code encodes /home/<user>/<project> as "
        "-home-<user>-<project>; use a placeholder like -home-<you>-<project>.",
    ),
    LeakPattern(
        re.compile(r"mattg-stack"),
        "operator GitHub username",
        "Don't hardcode the operator's GitHub handle in OSS files.",
    ),
    # === Operator identity (feedback_no_operator_info_to_public_repo, 2026-05-23) ===
    LeakPattern(
        re.compile(r"matthew-gladding"),
        "operator LinkedIn URL fragment",
        "Don't seed a personal LinkedIn URL — leave the setting empty so "
        "the operator configures their own via `poindexter setup`.",
    ),
    LeakPattern(
        re.compile(r"[Mm]atthew (?:[A-Z]\.\s+)?[Gg]ladding"),
        "operator full name",
        "Don't hardcode the operator's full name in OSS files.",
    ),
    LeakPattern(
        re.compile(r"[Mm]att [Gg]ladding"),
        "operator informal name",
        "Don't hardcode the operator's name in OSS files.",
    ),
    LeakPattern(
        re.compile(r"[Mm]att''s (?:machine|production|host|specific)"),
        "operator-context phrasing in SQL seed comments",
        "Rewrite to generic 'the operator's <thing>' — no personal context "
        "in seeded descriptions.",
    ),
    LeakPattern(
        re.compile(r"phone Matt"),
        "operator-paging phrasing in comments",
        "Rewrite to 'operator-page' or 'operator-paging line'.",
    ),
    LeakPattern(
        # Citations to the decommissioned internal Gitea tracker. The
        # instance is gone (post-2026-04-30); these refs are dead links
        # that double as operator-history breadcrumbs the public mirror
        # shouldn't carry. Audit-flagged 2026-05-26 — 43 occurrences
        # slipped through because the existing '.gitea/' rule only
        # caught the directory, not citation form.
        re.compile(r"gitea#\d+"),
        "dead internal-tracker citation",
        "Rewrite to 'internal tracker' (preserves grammar) or remove "
        "the parenthetical entirely. Real GitHub issue refs use "
        "the '#NNN' or 'Glad-Labs/poindexter#NNN' form.",
    ),
    LeakPattern(
        # Operator PERSONAL email seeded as a default / sample value. The
        # gladlabs.io VALUES pattern below is SQL-scoped, so a JS or JSON object
        # literal (``value: '<firstname>@gladlabs.io'``) slips straight past it — that
        # exact shape shipped live in ``console/js/settings-data.js`` until the
        # 2026-06-29 PII audit (the guard didn't even open ``.js`` files; both
        # gaps are closed now). Scoped to the operator's first-name local-parts
        # so the role aliases that legitimately ship — ``support@`` / ``hello@``
        # / ``security@`` / ``conduct@`` / ``sales@`` in README.md, SUPPORT.md,
        # SECURITY.md, and the pyproject author fields — are NOT flagged.
        re.compile(r"\b(?:matt|mattg|matthew)@gladlabs\.io\b", re.IGNORECASE),
        "operator personal email",
        "Use a neutral placeholder (owner@example.com) — a fresh OSS fork must "
        "not inherit the operator's personal email. Role aliases (support@, "
        "security@, hello@) are fine; only first-name@gladlabs.io is flagged.",
    ),
    LeakPattern(
        # gladlabs.io as a DEFAULT seeded value. Catches a seed VALUES tuple
        # carrying a gladlabs.io string. Brand attribution mentions in
        # CLAUDE.md / README / public docs are OK (they don't match this
        # tuple shape) — only values inside an INSERT VALUES are flagged.
        # ``multiline=True`` + ``re.DOTALL`` so VALUES tuples that span
        # lines (pretty-printed SQL in test fixtures, baseline.seeds.sql
        # blocks) are caught too — closes cycle-4 audit #243 finding
        # where ``test_taps_db.py:224`` slipped through because ``VALUES``
        # and ``gladlabs.io`` landed on consecutive lines.
        re.compile(
            r"VALUES\s*\([^)]*?'[^']*?gladlabs\.io",
            re.DOTALL,
        ),
        "gladlabs.io as a seeded default value",
        "Replace with an empty string ('') in the seed. A fresh OSS "
        "install must NOT inherit Matt's site URL / email defaults — "
        "the operator sets these via `poindexter setup`.",
        multiline=True,
    ),
    LeakPattern(
        # The operator's own domain used as a distribution TARGET — i.e. as an
        # identifier the code writes and matches on, not as a URL it links to.
        # ``pipeline_distributions.target`` named the source operator's domain
        # at three write sites and five read sites until poindexter#1038; the
        # VALUES rule above never saw it, because a kwarg
        # (``target="<domain>"``) and a predicate (``target = '<domain>'``) are
        # neither of them a seed tuple. A fresh install was not broken by it —
        # the literal matched on both sides — which is exactly why it survived
        # so long: the failure is that every fork labels its own publishes with
        # someone else's brand.
        #
        # Scoped to a domain-SHAPED value so the legitimate targets keep
        # passing: ``target="youtube"`` and ``target = 'site'`` are names, not
        # hostnames, and only a hostname is operator identity. Deliberately not
        # gladlabs.io-specific — any domain in this position is the same bug.
        # Both directions: the write side sets it (``target="<domain>"``) and
        # the read side compares against it (``target <> '<domain>'`` was the
        # "not the site itself" filter in the yield query and two Grafana
        # panels). A membership test (``NOT IN (...)`` / ``<> ALL ($n)``) is
        # NOT flagged — that is how the widened readers keep accepting the
        # pre-cutover value.
        re.compile(
            r"""\btarget\s*(?:=|==|!=|<>)\s*(?P<q>['"])"""
            r"""[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?"""
            r"""(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}(?P=q)""",
        ),
        "operator domain used as a distribution target",
        "A target names a platform, or the own-site sentinel "
        "(services.pipeline_db.SITE_TARGET). Never a hostname — the read side "
        "is a SQL view that cannot consult app_settings.site_domain, so a "
        "hardcoded domain makes every install's own-site rows carry the source "
        "operator's brand.",
    ),
    LeakPattern(
        # Telegram chat_id seeded into a webhook_endpoints config JSONB (the
        # telegram_ops row). The 2026-05-27 audit's app_settings-form guard
        # (the ``'telegram_chat_id', '<digits>'`` pattern above) did NOT
        # catch this — the chat_id lived in a DIFFERENT column (a JSONB
        # ``config`` value, not an app_settings VALUE), so a literal
        # ``"chat_id": "<digits>"`` shipped live to the public mirror until
        # 2026-06-19. Scoped to a SQL ``VALUES`` tuple (like the gladlabs.io
        # rule) so synthetic test fixtures and prose can't false-positive;
        # ``multiline``+``DOTALL`` so a pretty-printed tuple is caught too.
        # The fix is to carry NO chat_id literal: resolve it from
        # app_settings.telegram_chat_id via the {telegram_chat_id} placeholder.
        re.compile(
            r'VALUES\s*\([^)]*?"chat_id"\s*:\s*"-?[0-9]{6,}"',
            re.DOTALL,
        ),
        "Telegram chat_id seeded into a webhook config (operator identity)",
        "Don't seed a chat_id literal — carry no operator identity in the "
        "row. Use the {telegram_chat_id} placeholder so the apprise handler "
        "resolves it from app_settings.telegram_chat_id at send time.",
        multiline=True,
    ),
    LeakPattern(
        # Defense-in-depth: a chat_id inlined straight into a ``tgram://``
        # apprise URL (``tgram://<bot-token>/<chat-id>/``) inside a seed
        # VALUES tuple. Catches a future row that bakes the chat_id into the
        # URL instead of using the {telegram_chat_id} placeholder. Same
        # VALUES scope so a unit-test fixture URL (a Python string, not a
        # SQL VALUES tuple) doesn't false-positive.
        re.compile(
            r"VALUES\s*\([^)]*?tgram://[^/'\"]+/-?[0-9]{6,}",
            re.DOTALL,
        ),
        "Telegram chat_id inlined into a seeded tgram:// URL",
        "Use the {telegram_chat_id} placeholder in the apprise_url so the "
        "chat_id resolves from app_settings at send time — never inline the "
        "operator's chat ID into a seeded URL.",
        multiline=True,
    ),
    # Note: ``Glad-Labs/glad-labs-stack`` is intentionally NOT a CI-time
    # leak pattern. The sync filter rewrites it to ``Glad-Labs/poindexter``
    # at push time across every text file (see the Python substitution
    # block in ``sync-to-github.sh``), so the public mirror never sees
    # the internal repo URL. The sync-time guard still flags it as a
    # belt-and-suspenders check; here we'd just trip on every
    # release-please CHANGELOG entry, which is noise.
)


# ---------------------------------------------------------------------------
# Classification helpers
# ---------------------------------------------------------------------------


def _list_tracked_files(repo_root: Path) -> list[str]:
    """Run ``git ls-files`` so we lint exactly what would be pushed.

    Untracked files (build artifacts, ``.venv/``, ``__pycache__``) don't
    matter — only files git knows about ship anywhere.
    """
    out = subprocess.check_output(
        ["git", "ls-files"], cwd=repo_root, text=True,
    )
    return [line for line in out.splitlines() if line.strip()]


def would_ship(rel_path: str) -> bool:
    """True if the sync filter ships this file to the public mirror.

    Mirrors ``sync-to-github.sh``'s strip list. A negative classification
    is conservative — when in doubt, treat as ``WOULD_SHIP`` so the leak
    guard examines it. (Better to false-positive on a stripped file than
    to false-negative on a leak.)
    """
    if rel_path in _LEAK_GUARD_ALLOW:
        return True  # Allowlisted self-referential files still ship; they
                     # just opt out of the LEAK_PATTERNS check below.
    for prefix in _STRIP_DIR_PREFIXES:
        if rel_path.startswith(prefix):
            return False
    for pattern in _STRIP_FILES:
        if "*" in pattern:
            if fnmatch.fnmatch(rel_path, pattern):
                return False
        elif rel_path == pattern:
            return False
    return True


# File extensions we actually scan for leak patterns. Binary types
# (images, fonts) can contain byte sequences that look like patterns by
# accident — and there's no operator-private content in a PNG anyway.
#
# Front-end extensions (.js/.jsx/.ts/.tsx/.mjs/.cjs/.css/.html/.vue/.svelte)
# were ADDED 2026-06-29: back then the operator console
# (``src/cofounder_agent/console/``) still SHIPPED, and ``settings-data.js``
# seeded the operator's personal email + site URL as mock data — live on the
# public mirror — because the guard never opened ``.js`` files. The console has
# since been stripped from the mirror (#2137 — see the git-rm in
# ``sync-to-github.sh`` and ``test_sync_script_strips_operator_console``), so
# today these extensions earn their keep two ways: (1) the two Cloudflare Workers
# (``infrastructure/cloudflare/*/src/index.ts``) genuinely ship, and (2) the
# console is kept IN scan scope as defense-in-depth — ``would_ship()`` returns
# True for it even though the sync strips it, so an operator literal added to the
# operator UI is caught here BEFORE any strip regression could leak it (the safe
# ship=no/scan=yes asymmetry — see the note on ``_STRIP_DIR_PREFIXES``).
# ``would_ship()`` still gates first, so the big STRIPPED front-end trees
# (web/public-site, web/storefront, packages/) are skipped regardless of
# extension. Vendored/minified bundles are skipped via ``_is_vendored_or_minified``.
_TEXT_EXTS = frozenset({
    ".py", ".md", ".json", ".yml", ".yaml", ".toml", ".sh",
    ".ps1", ".sql", ".txt", ".cfg", ".ini", ".env",
    # Front-end family (2026-06-29 audit — Cloudflare Workers ship; console
    # scanned as defense-in-depth though the sync strips it, #2137):
    ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs",
    ".css", ".html", ".vue", ".svelte",
    # Host and tooling text the predicate used to skip, so the rewrite left
    # an internal repo reference in place and the post-rewrite check froze
    # the mirror (a .service comment, 2026-09-28), and the leak patterns
    # never looked at them either (glad-labs-stack#4217): systemd units,
    # configs, templates, Windows scripts, VHS tapes, Mintlify pages.
    ".service", ".timer", ".conf", ".tpl", ".tmpl", ".cmd", ".bat",
    ".tape", ".mdx", ".example", ".desktop", ".theme",
})


def _is_text_file(rel_path: str) -> bool:
    """Restrict scanning to known text extensions + special cases.

    ``Dockerfile*``, bare dotfiles (``.gitignore``) and files with no
    extension at all (``LICENSE``, git hooks, extensionless scripts) ship as
    text but have no regular suffix; handle them explicitly. Reading a
    binary by mistake is harmless: the scan skips what won't decode, and the
    sync's rewrite is a byte-level replace.
    ``test_every_tracked_text_file_is_scanned`` derives the rest from
    ``git ls-files`` so an unlisted text extension fails CI by name.
    """
    name = Path(rel_path).name
    if name.startswith("Dockerfile"):
        return True
    if name.startswith(".") and "." not in name[1:]:
        return True
    if "." not in name:
        return True
    return Path(rel_path).suffix.lower() in _TEXT_EXTS


def _is_vendored_or_minified(rel_path: str) -> bool:
    """True for third-party / minified bundles the leak scan should skip.

    Adding the front-end extensions to ``_TEXT_EXTS`` (2026-06-29 audit) pulled
    vendored blobs like ``console/js/vendor/babel.min.js`` into scan scope.
    Minified third-party bundles carry no operator-authored content and are
    false-positive magnets — the bare word ``operator`` is all over minified
    Babel — so skip anything under a ``vendor/`` (or ``node_modules/``) segment
    or with a ``.min.<ext>`` / ``.bundle.<ext>`` filename. This is scan-only;
    the cosmetic rewrite in sync-to-github.sh still treats them as text (a no-op
    there, since they carry no internal-repo URL).
    """
    parts = Path(rel_path).parts
    if "vendor" in parts or "node_modules" in parts:
        return True
    name = Path(rel_path).name.lower()
    return ".min." in name or ".bundle." in name


# ---------------------------------------------------------------------------
# Scanning
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Hit:
    file: str
    line_no: int
    line_text: str
    pattern: LeakPattern


def scan(repo_root: Path) -> list[Hit]:
    hits: list[Hit] = []
    # Partition patterns once — every file uses the same split.
    line_patterns = tuple(p for p in _LEAK_PATTERNS if not p.multiline)
    multiline_patterns = tuple(p for p in _LEAK_PATTERNS if p.multiline)
    for rel in _list_tracked_files(repo_root):
        if not would_ship(rel):
            continue
        if rel in _LEAK_GUARD_ALLOW:
            continue
        if not _is_text_file(rel):
            continue
        if _is_vendored_or_minified(rel):
            continue
        full = repo_root / rel
        try:
            text = full.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            # Unreadable files (binary, encoding mismatch) don't carry
            # operator-private content in any case the lint cares about.
            continue
        # Pass 1 — line-by-line for line-scoped patterns (vast majority).
        for line_no, line in enumerate(text.splitlines(), start=1):
            if _line_would_be_stripped(rel, line):
                continue
            for pat in line_patterns:
                if pat.regex.search(line):
                    hits.append(Hit(rel, line_no, line.rstrip(), pat))
        # Pass 2 — whole-file scan for multi-line patterns. Re-uses
        # ``_line_would_be_stripped`` against the line containing the
        # start of the match so substrate-line-strip exemptions still
        # apply. Reports the line containing the FIRST character of the
        # match for operator-readable error output.
        for pat in multiline_patterns:
            for match in pat.regex.finditer(text):
                start = match.start()
                line_no = text.count("\n", 0, start) + 1
                # Recover the line for both stripping check + the
                # error report.
                line_start = text.rfind("\n", 0, start) + 1
                line_end = text.find("\n", start)
                if line_end == -1:
                    line_end = len(text)
                line_text = text[line_start:line_end]
                if _line_would_be_stripped(rel, line_text):
                    continue
                hits.append(Hit(rel, line_no, line_text.rstrip(), pat))
    return hits


def _format_hit(hit: Hit) -> str:
    snippet = hit.line_text
    if len(snippet) > 100:
        snippet = snippet[:97] + "..."
    return (
        f"  {hit.file}:{hit.line_no}\n"
        f"    pattern: {hit.pattern.label}\n"
        f"    line:    {snippet}\n"
        f"    fix:     {hit.pattern.why}"
    )


def main() -> int:
    repo_root = Path(
        subprocess.check_output(
            ["git", "rev-parse", "--show-toplevel"], text=True,
        ).strip()
    )
    # Coherence check: fail loud if a file is both declared as "ships to public"
    # and listed in _STRIP_FILES. That contradiction means the scanner silently
    # skips a file that actually reaches the public mirror — the root cause of
    # issue #1288 (.env.example was in _STRIP_FILES while sync-to-github.sh
    # shipped it, so it left the pipeline unscanned).
    conflicts = check_strip_coherence()
    if conflicts:
        print("[public-mirror-safety] FAIL — strip/ship coherence violation:")
        for f in conflicts:
            print(f"  {f!r} is in _SHIPS_TO_PUBLIC (ships to mirror) "
                  "AND in _STRIP_FILES (scanner skips it).")
        print()
        print("Fix: remove the file from _STRIP_FILES so scan() examines it, "
              "OR remove it from _SHIPS_TO_PUBLIC if it was stripped intentionally.")
        return 1
    stale_refs = check_stripped_script_test_references(repo_root)
    if stale_refs:
        print("[public-mirror-safety] FAIL — shipping test references a "
              "stripped script:")
        for test_file, script in sorted(stale_refs):
            print(f"  {test_file} references {script!r}, "
                  "which sync-to-github.sh strips from the public mirror.")
        print()
        print("On the mirror the script is absent, so a path-load at import time")
        print("collection-errors the mirror's ENTIRE unit-tests run (this turned")
        print("the mirror red twice: #2906, #3147). Either add the test to")
        print("_STRIP_FILES AND scripts/sync-to-github.sh (operator-only tooling")
        print("stays together), or make the test skip when the script is absent.")
        return 1
    hits = scan(repo_root)
    if not hits:
        print("[public-mirror-safety] OK — no operator-private patterns "
              "detected in public-bound files.")
        return 0
    # Group by file so the PR author sees one block per offender.
    by_file: dict[str, list[Hit]] = {}
    for h in hits:
        by_file.setdefault(h.file, []).append(h)
    print(f"[public-mirror-safety] FAIL — {len(hits)} leak(s) across "
          f"{len(by_file)} file(s):")
    print()
    for _file, file_hits in sorted(by_file.items()):
        for h in file_hits:
            print(_format_hit(h))
            print()
    print("These patterns would ship to the public Glad-Labs/poindexter "
          "mirror. Either:")
    print("  1. Fix the leak in the file (replace with placeholder), OR")
    print("  2. Add the file to _STRIP_DIR_PREFIXES / _STRIP_FILES if it's")
    print("     genuinely private (and mirror the change in "
          "scripts/sync-to-github.sh).")
    return 1


if __name__ == "__main__":
    sys.exit(main())
