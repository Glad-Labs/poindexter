"""``poindexter validators`` -- manage the ``content_validator_rules`` table.

Each row is one content rule (``first_person_claims``, ``unlinked_citation``,
``code_block_density``, ...) that can be turned off or limited to some niches.
How serious a rule is, is fixed in code, and its limits are app_settings.

Commands::

    poindexter validators list                                 # all rows
    poindexter validators list --state enabled                 # filter
    poindexter validators show NAME                            # full row dump
    poindexter validators enable NAME
    poindexter validators disable NAME
    poindexter validators set-niches NAME a,b,c | --all        # scope or wide-open

Mutations are persisted directly to PostgreSQL. The runtime
(``services.validator_config``) caches rules for ``_CACHE_TTL_SECONDS``
(60s) so changes propagate within the next minute -- no app restart
required.
"""

from __future__ import annotations

import asyncio
import sys
from typing import Any

import click

from poindexter.cli._bootstrap import resolve_dsn as _dsn  # noqa: E402


def _run(coro):
    return asyncio.run(coro)


async def _connect():
    import asyncpg
    return await asyncpg.connect(_dsn())


@click.group(
    name="validators",
    help="Manage fine-grained content validator rules (content_validator_rules).",
)
def validators_group() -> None:
    """Root for ``poindexter validators ...`` commands."""


# ---------------------------------------------------------------------------
# list
# ---------------------------------------------------------------------------


@validators_group.command("list")
@click.option(
    "--state", default="",
    type=click.Choice(["", "enabled", "disabled"]),
    help="Filter by enabled state.",
)
def validators_list(state: str) -> None:
    """List every content rule, whether it is on, and for which niches."""
    async def _impl() -> list[dict[str, Any]]:
        conn = await _connect()
        try:
            where = ""
            args: list[Any] = []
            if state == "enabled":
                where = "WHERE enabled = TRUE"
            elif state == "disabled":
                where = "WHERE enabled = FALSE"
            rows = await conn.fetch(
                f"""
                SELECT name, enabled, applies_to_niches, description
                  FROM content_validator_rules
                  {where}
              ORDER BY name ASC
                """,
                *args,
            )
            return [dict(r) for r in rows]
        finally:
            await conn.close()

    try:
        rows = _run(_impl())
    except Exception as e:
        click.echo(f"Error: {e}", err=True)
        sys.exit(1)

    if not rows:
        click.echo("(no content_validator_rules rows match)")
        return

    click.echo(
        f"{'NAME':<26} {'STATE':<9} {'NICHES':<24}"
    )
    for r in rows:
        state_txt = "enabled" if r["enabled"] else "disabled"
        niches_raw = r["applies_to_niches"]
        if niches_raw is None:
            niches_txt = "(all)"
        elif not niches_raw:
            niches_txt = "(none)"
        else:
            niches_txt = ",".join(niches_raw)
        if len(niches_txt) > 23:
            niches_txt = niches_txt[:20] + "..."
        color = "green" if r["enabled"] else "yellow"
        click.secho(
            f"{r['name']:<26} {state_txt:<9} {niches_txt:<24}",
            fg=color,
        )


# ---------------------------------------------------------------------------
# show
# ---------------------------------------------------------------------------


@validators_group.command("show")
@click.argument("name")
def validators_show(name: str) -> None:
    """Show full details of a single validator rule."""
    async def _impl():
        conn = await _connect()
        try:
            row = await conn.fetchrow(
                """
                SELECT name, enabled, applies_to_niches,
                       description, created_at, updated_at
                  FROM content_validator_rules
                 WHERE name = $1
                """,
                name,
            )
            return dict(row) if row else None
        finally:
            await conn.close()

    try:
        row = _run(_impl())
    except Exception as e:
        click.echo(f"Error: {e}", err=True)
        sys.exit(1)

    if not row:
        click.echo(f"(no content_validator_rules row named {name!r})", err=True)
        sys.exit(1)

    for key in (
        "name", "enabled", "applies_to_niches",
        "description", "created_at", "updated_at",
    ):
        val = row.get(key)
        if key == "applies_to_niches":
            val = "(all)" if val is None else ",".join(val)
        click.echo(f"  {key:<20} {val}")


# ---------------------------------------------------------------------------
# enable / disable
# ---------------------------------------------------------------------------


@validators_group.command("enable")
@click.argument("name")
def validators_enable(name: str) -> None:
    """Mark a validator enabled -- runtime picks it up within ~60s (cache TTL)."""
    _set_enabled(name, True)


@validators_group.command("disable")
@click.argument("name")
def validators_disable(name: str) -> None:
    """Mark a validator disabled -- runtime stops firing it within ~60s."""
    _set_enabled(name, False)


def _set_enabled(name: str, enabled: bool) -> None:
    async def _impl():
        conn = await _connect()
        try:
            return await conn.execute(
                "UPDATE content_validator_rules SET enabled = $2, "
                "updated_at = NOW() WHERE name = $1",
                name, enabled,
            )
        finally:
            await conn.close()

    try:
        result = _run(_impl())
    except Exception as e:
        click.echo(f"Error: {e}", err=True)
        sys.exit(1)

    if result.endswith(" 0"):
        click.echo(f"(no content_validator_rules row named {name!r})", err=True)
        sys.exit(1)
    state = "enabled" if enabled else "disabled"
    click.secho(f"{name}: {state}", fg="green" if enabled else "yellow")


# ---------------------------------------------------------------------------
# set-severity / set-threshold (retired)
# ---------------------------------------------------------------------------

#: Where the numbers people reached for in ``set-threshold`` really live.
_LIMIT_SETTINGS = {
    "banned_transition_opener": ("banned_transition_opener_threshold",),
    "buzzword_density": ("buzzword_density_threshold",),
    "code_block_density": (
        "code_density_min_blocks_per_700w",
        "code_density_min_line_ratio_pct",
        "code_density_long_post_floor_words",
    ),
    "first_person_claims": (
        "qa_accuracy_first_person_penalty", "qa_accuracy_first_person_max_penalty",
    ),
    "meta_commentary": (
        "qa_accuracy_meta_commentary_penalty", "qa_accuracy_meta_commentary_max_penalty",
    ),
    "unlinked_citation": ("content_validator_warning_reject_threshold",),
}


@validators_group.command("set-severity", hidden=True)
@click.argument("name")
@click.argument("level", required=False)
def validators_set_severity(name: str, level: str | None) -> None:
    """Retired: a rule's severity is fixed in code, and the stored one was never read."""
    raise click.ClickException(
        "this never changed anything: how serious a rule is, is fixed in the code. "
        f"To stop it, run `poindexter validators disable {name}`."
    )


@validators_group.command("set-threshold", hidden=True)
@click.argument("name")
@click.argument("entries", nargs=-1)
def validators_set_threshold(name: str, entries: tuple[str, ...]) -> None:
    """Retired: a rule's limits are settings, and the stored ones were never read."""
    keys = _LIMIT_SETTINGS.get(name)
    where = (
        "Use `poindexter settings set` on " + ", ".join(keys) + "."
        if keys else f"{name!r} has no limit you can change."
    )
    raise click.ClickException(f"this never changed anything. {where}")


# ---------------------------------------------------------------------------
# set-niches
# ---------------------------------------------------------------------------


@validators_group.command("set-niches")
@click.argument("name")
@click.option(
    "--all", "wide_open",
    is_flag=True,
    help="Drop the niche scope (rule applies to every niche).",
)
@click.argument("niches", required=False, default="")
def validators_set_niches(name: str, wide_open: bool, niches: str) -> None:
    """Pin or clear a rule's niche scope.

    Pass a comma-separated list of niche slugs to scope the rule to
    those niches::

        poindexter validators set-niches first_person_claims dev_diary,gaming

    Or use ``--all`` to wipe the scope (rule applies to every niche)::

        poindexter validators set-niches first_person_claims --all
    """
    if wide_open and niches:
        click.echo(
            "Error: pass either --all or a niche list, not both.", err=True
        )
        sys.exit(1)
    if not wide_open and not niches:
        click.echo(
            "Error: pass either --all or a comma-separated list of niche slugs.",
            err=True,
        )
        sys.exit(1)

    if wide_open:
        new_niches: list[str] | None = None
    else:
        new_niches = [
            n.strip().lower() for n in niches.split(",") if n.strip()
        ]
        if not new_niches:
            click.echo("Error: niche list parsed to empty -- bad input?", err=True)
            sys.exit(1)

    async def _impl():
        conn = await _connect()
        try:
            known = await conn.fetch("SELECT slug FROM niches") if new_niches else []
            unknown = set(new_niches or ()) - {r["slug"].lower() for r in known}
            result = await conn.execute(
                "UPDATE content_validator_rules "
                "SET applies_to_niches = $2, updated_at = NOW() "
                "WHERE name = $1",
                name, new_niches,
            )
            return result, sorted(unknown)
        finally:
            await conn.close()

    try:
        result, unknown = _run(_impl())
    except Exception as e:
        click.echo(f"Error: {e}", err=True)
        sys.exit(1)

    if result.endswith(" 0"):
        click.echo(f"(no content_validator_rules row named {name!r})", err=True)
        sys.exit(1)
    if unknown:
        click.echo(
            f"Warning: no niche called {', '.join(unknown)}. "
            "The rule runs only for the niches you listed.", err=True,
        )
    if new_niches is None:
        click.secho(f"{name}: applies_to_niches = (all niches)", fg="cyan")
    else:
        click.secho(
            f"{name}: applies_to_niches = {','.join(new_niches)}",
            fg="cyan",
        )


__all__ = ["validators_group"]
