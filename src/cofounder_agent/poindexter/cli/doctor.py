"""``poindexter doctor`` — unified health check-graph CLI (#527, v1).

Aggregates the per-probe health results the brain persists to
``brain_knowledge`` into a single operator surface: a 0-100 health score,
a systemic-vs-local flag, root-cause grouping (a DB-down root shows ONE
failure with its dependents suppressed under it), and a brain-freshness
meta-check so a dead brain shows up loudly instead of as a false-healthy
snapshot.

Diagnose-only by default (OpenClaw posture). ``--fix`` runs the existing
``REMEDIATIONS`` action for each ``fail`` check that has one, then re-reads
and re-reports.

The aggregation/scoring logic lives in
``services/doctor.py`` — this module is the thin CLI shell (DB pool,
human/JSON rendering, exit codes, ``--fix`` wiring).

Exit codes (scriptable):

* ``0`` healthy — no warn/fail;
* ``1`` degraded — at least one warn/fail, or a check with a stale result
  (but no root down, not systemic);
* ``2`` critical — a ROOT check failed, the report is systemic, the brain is
  stale, or the database can't be reached to read the results at all.
"""

from __future__ import annotations

import asyncio
import json
import sys

import click

from poindexter.cli._bootstrap import close_cli_pool, open_cli_pool
from poindexter.services.doctor import (
    ROOTS,
    DoctorReport,
    run_doctor,
)

from ._status_style import ACTIVE, FAILURE, HEALTH_STATUS, SUCCESS


def _run(coro):
    return asyncio.run(coro)


# ---------------------------------------------------------------------------
# DB pool — same bootstrap-first resolution every other DB-touching CLI uses
# (cf. ``poindexter migrate`` / ``poindexter tasks reject-batch``). The doctor
# reads ``brain_knowledge`` + ``audit_log`` + ``app_settings`` directly; there
# is no HTTP endpoint for it, so it talks to the DB like the migration CLI.
# ---------------------------------------------------------------------------


async def _make_pool():
    """Build an asyncpg pool against the bootstrap-resolved DSN."""


    return await open_cli_pool()


# ---------------------------------------------------------------------------
# --fix — reuse the brain's existing remediation, no re-implementation.
# ---------------------------------------------------------------------------


async def _apply_fixes(report: DoctorReport, pool) -> list[tuple[str, bool, str]]:
    """Run the brain remediation for each fixable ``fail`` check.

    Returns ``(check_name, ok, message)`` per attempted fix. Reuses the
    SAME pieces the brain's self-healing loop uses: ``REMEDIATIONS`` (the
    probe-name -> action map), ``docker_utils.restart_container`` (the one
    restart primitive, with its just-started guard and its timeout from
    ``app_settings``) and ``_call_agent_recovery`` (the host recovery agent,
    for Ollama), so ``--fix`` takes the action the brain would have taken,
    not a re-implementation that could drift.

    From the package move (2026-09-10) to 2026-12-22 this imported a flat
    ``health_probes`` module and a ``_restart_container`` helper, neither of
    which it could use any more, so ``--fix`` could do nothing and no check
    was ever marked fixable. It also had no branch for ``recover_via_agent``.

    Only ``fail`` checks with a ``remediation`` key are touched. ``warn`` /
    ``suppressed`` / ``stale`` are left alone (a suppressed symptom is fixed
    by fixing its root; warns aren't urgent enough to auto-restart).
    """
    try:
        from poindexter.brain.docker_utils import restart_container
        from poindexter.brain.health_probes import REMEDIATIONS, _call_agent_recovery
    except ImportError as e:
        return [("(import)", False, f"brain health_probes not importable: {e}")]

    results: list[tuple[str, bool, str]] = []
    for check in report.checks:
        if check.status != "fail" or check.remediation is None:
            continue
        action = REMEDIATIONS.get(check.remediation)
        if not action:
            results.append((check.name, False, "no REMEDIATIONS entry"))
            continue
        if action.get("type") == "restart_container":
            outcome = await restart_container(action["container"], pool=pool)
            results.append((check.name, outcome.ok, outcome.detail))
        elif action.get("type") == "restart_multiple":
            msgs = []
            any_ok = False
            for container in action.get("containers", []):
                outcome = await restart_container(container, pool=pool)
                any_ok = any_ok or outcome.ok
                msgs.append(outcome.detail)
            results.append((check.name, any_ok, "; ".join(msgs)))
        elif action.get("type") == "recover_via_agent":
            ok, msg = await _call_agent_recovery(pool, action["service"])
            results.append((check.name, ok, msg))
        else:
            results.append(
                (check.name, False, f"unsupported action type {action.get('type')!r}")
            )
    return results


# ---------------------------------------------------------------------------
# Rendering.
# ---------------------------------------------------------------------------

_STATUS_COLOR = HEALTH_STATUS

# Render groups in this order so the eye lands on the worst first.
_GROUP_ORDER = ("fail", "warn", "suppressed", "stale", "ok")


def _score_color(score: int) -> str:
    """Band the 0-100 score onto the shared status roles.

    Same colourblind constraint as ``_STATUS_COLOR`` — this is the first line
    of the report, so a green-vs-red score is exactly the signal that has to
    survive red-green deficiency.
    """
    if score >= 90:
        return SUCCESS
    if score >= 70:
        return ACTIVE
    return FAILURE


def _render_human(report: DoctorReport) -> None:
    click.secho(
        f"Health score: {report.score}/100",
        fg=_score_color(report.score),
        bold=True,
    )
    if report.brain_stale:
        click.secho(
            "  ⚠ brain looks DOWN — probe results are stale, this snapshot is "
            "not trustworthy",
            fg="magenta",
            bold=True,
        )
    if report.systemic:
        click.secho(
            "  ⚠ SYSTEMIC — multiple independent subsystems degraded at once "
            "(not a local blip)",
            fg="red",
            bold=True,
        )
    click.echo()

    by_group: dict[str, list] = {g: [] for g in _GROUP_ORDER}
    for check in report.checks:
        by_group.setdefault(check.status, []).append(check)

    for group in _GROUP_ORDER:
        checks = by_group.get(group) or []
        if not checks:
            continue
        click.secho(f"{group.upper()} ({len(checks)})", fg=_STATUS_COLOR.get(group, "white"), bold=True)
        for check in checks:
            line = f"  {check.name:<22} {check.detail[:80]}"
            if check.status == "suppressed" and check.root:
                line += f"  [root: {check.root}]"
            if check.remediation and check.status == "fail":
                line += "  [fixable]"
            click.secho(line, fg=_STATUS_COLOR.get(group, "white"))
        click.echo()


def _exit_code(report: DoctorReport) -> int:
    """Map a report to a scriptable exit code.

    ``2`` critical — a ROOT failed, OR the report is systemic, OR the brain
    is stale (a stale brain means we can't see the real state — treat as
    critical so a cron noticing exit 2 pages).
    ``1`` degraded — any warn/fail otherwise, or a check whose own result
    has gone stale (a probe that stopped reporting is not a pass).
    ``0`` healthy.
    """
    if report.brain_stale or report.systemic:
        return 2
    for check in report.checks:
        if check.status == "fail" and check.name in ROOTS:
            return 2
    for check in report.checks:
        if check.status in ("fail", "warn", "stale"):
            return 1
    return 0


# ---------------------------------------------------------------------------
# Command.
# ---------------------------------------------------------------------------


@click.command(
    name="doctor",
    help=(
        "Aggregate every health probe into one report: a 0-100 score, a "
        "systemic-vs-local flag, root-cause grouping, and a brain-freshness "
        "meta-check.\n\n"
        "Reads the results the brain already persists (does not re-run probes). "
        "Diagnose-only by default; pass --fix to run known remediations.\n\n"
        "Exit codes: 0 healthy, 1 degraded (any warn/fail/stale), 2 critical (a "
        "root failed, systemic, brain stale, or no database to read)."
    ),
)
@click.option("--json", "json_output", is_flag=True, help="Emit the full DoctorReport as JSON.")
@click.option(
    "--fix",
    is_flag=True,
    help=(
        "Run the existing brain REMEDIATIONS action for each fixable 'fail' "
        "check (e.g. restart a stuck container), then re-read and re-report."
    ),
)
def doctor_command(json_output: bool, fix: bool) -> None:
    import asyncpg

    async def _impl() -> DoctorReport:
        pool = await _make_pool()
        try:
            report = await run_doctor(pool)
            if fix:
                fixes = await _apply_fixes(report, pool)
                if not json_output:
                    if fixes:
                        click.secho("Remediations attempted:", fg="cyan", bold=True)
                        for name, ok, msg in fixes:
                            mark = "✓" if ok else "✗"
                            click.secho(f"  {mark} {name}: {msg}", fg="green" if ok else "red")
                    else:
                        click.echo("No fixable 'fail' checks (nothing to remediate).")
                    click.echo()
                # Re-read so the report reflects post-fix state.
                report = await run_doctor(pool)
            return report
        finally:
            await close_cli_pool(pool)

    try:
        report = _run(_impl())
    except (RuntimeError, OSError, asyncpg.PostgresError) as e:
        # No results to read means nothing was checked, and the database is
        # itself a root. Exit 1 would have told a script "degraded".
        click.echo(f"Error: can't read the health results: {type(e).__name__}: {e}", err=True)
        sys.exit(2)

    if json_output:
        click.echo(json.dumps(report.to_dict(), indent=2, default=str))
    else:
        _render_human(report)

    sys.exit(_exit_code(report))


# Exposed as a group alias so app.py can ``add_command(doctor_group, ...)``
# uniformly with the other surfaces. It's a single command, not a group, but
# the spec wires it via ``main.add_command(doctor_group, name="doctor")``.
doctor_group = doctor_command


__all__ = ["doctor_command", "doctor_group"]
