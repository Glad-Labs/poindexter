"""``poindexter integrations`` — operator-side setup for external integrations.

Right now this hosts the YouTube OAuth consent flow + smoke test —
the path Matt runs once after creating a new Google Cloud OAuth
client to seed
``app_settings.plugin.publish_adapter.youtube.{client_id,client_secret,refresh_token}``.
Adapter logic lives in :mod:`services.publish_adapters.youtube`; this
module is the operator UX around it.

Sister commands (planned, not yet wired): ``poindexter integrations
linkedin setup`` for the LinkedIn adapter (Glad-Labs/poindexter#40
sibling — same shape, different OAuth provider).

**Cost note (per `feedback_no_paid_apis`):** the YouTube Data API
v3 is FREE — quota is enforced in units, NOT dollars. Setting up
YouTube publishing does NOT open a paid-API door; see the adapter
docstring for the full quota breakdown.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from typing import Any

import click


def _run(coro: Any) -> Any:
    return asyncio.run(coro)


async def _connect() -> Any:
    """Open a fresh asyncpg connection using the shared DSN resolver."""
    import asyncpg

    from ._bootstrap import resolve_dsn

    return await asyncpg.connect(resolve_dsn())


# ---------------------------------------------------------------------------
# group structure
# ---------------------------------------------------------------------------


@click.group(
    name="integrations",
    help=(
        "Operator-side setup for external integrations (YouTube, "
        "LinkedIn, etc.). Each sub-group owns one provider's OAuth "
        "consent flow + smoke test."
    ),
)
def integrations_group() -> None:
    pass


@integrations_group.group(
    name="youtube",
    help=(
        "YouTube Data API v3 — OAuth consent setup + upload smoke "
        "test. Pre-requisite: create a Desktop OAuth client in Google "
        "Cloud Console (any project with YouTube Data API v3 enabled), "
        "download the client_secret_*.json file, then run "
        "`poindexter integrations youtube setup --client-secret-file "
        "<path>`."
    ),
)
def youtube_group() -> None:
    pass


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


_CLIENT_SECRETS_FORMAT_HELP = (
    "The client_secret JSON file must contain an 'installed' or 'web' "
    "section with client_id + client_secret. This is what Google's "
    "Cloud Console download button produces — don't reformat it."
)


def _load_client_config(
    *,
    client_id: str | None,
    client_secret_file: str | None,
    client_secret: str | None,
    stored: dict[str, str] | None = None,
) -> tuple[str, str]:
    """Resolve the OAuth client_id + client_secret from CLI inputs.

    Accepts either:
    - ``--client-secret-file path/to/client_secret_*.json`` (the file
      Google's Cloud Console gives you when you create an OAuth
      client), OR
    - ``--client-id ID --client-secret SECRET`` (raw values).

    ...or, when neither is supplied, the ``stored`` pair already in
    app_settings from a previous setup. That fallback is what makes
    RE-consent (``--with-update``, after the upload-only grant turned out to
    be insert-only) a single command instead of a hunt for the original
    client-secret JSON — the OAuth *client* is unchanged, only the scopes
    being requested differ. It also keeps a long-lived secret off the shell
    command line and out of shell history.

    Fails loudly with a clear message if nothing resolves or the
    file shape doesn't match Google's published schema.
    """
    if client_secret_file:
        if not os.path.exists(client_secret_file):
            raise click.ClickException(
                f"--client-secret-file not found: {client_secret_file!r}"
            )
        try:
            with open(client_secret_file, encoding="utf-8") as f:
                data = json.load(f)
        except Exception as exc:
            raise click.ClickException(
                f"--client-secret-file is not valid JSON: {exc}. "
                + _CLIENT_SECRETS_FORMAT_HELP
            ) from exc
        # Google ships the credentials nested under "installed" (Desktop
        # app) or "web" (Web app). Desktop is the recommended type for
        # InstalledAppFlow.run_local_server, but accept both for
        # operator flexibility.
        for top_key in ("installed", "web"):
            block = data.get(top_key) if isinstance(data, dict) else None
            if isinstance(block, dict):
                cid = str(block.get("client_id") or "").strip()
                csecret = str(block.get("client_secret") or "").strip()
                if cid and csecret:
                    return cid, csecret
        raise click.ClickException(
            "--client-secret-file missing client_id / client_secret. "
            + _CLIENT_SECRETS_FORMAT_HELP
        )

    if client_id and client_secret:
        return client_id.strip(), client_secret.strip()

    stored_id = str((stored or {}).get("client_id") or "").strip()
    stored_secret = str((stored or {}).get("client_secret") or "").strip()
    if stored_id and stored_secret:
        click.echo(
            "Reusing the OAuth client already stored in app_settings "
            "(pass --client-secret-file to use a different one)."
        )
        return stored_id, stored_secret

    raise click.ClickException(
        "Provide --client-secret-file <path> (recommended) OR "
        "--client-id + --client-secret. "
        "Create a Desktop OAuth client in Google Cloud Console → "
        "APIs & Services → Credentials, then download the JSON. "
        "(No client_id/client_secret is stored in app_settings yet either, "
        "so there is nothing to reuse.)"
    )


def _build_client_config_dict(client_id: str, client_secret: str) -> dict[str, Any]:
    """Shape the in-memory dict that ``InstalledAppFlow.from_client_config``
    expects.

    Built fresh per setup invocation (we never persist the file to
    disk — only the resulting refresh_token gets stored, and only in
    the encrypted secrets table).
    """
    return {
        "installed": {
            "client_id": client_id,
            "client_secret": client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": ["http://localhost"],
        },
    }


def _run_consent_flow(client_id: str, client_secret: str, *, scopes: list[str]) -> Any:
    """Open the operator's browser, capture the OAuth redirect, return
    ``google.oauth2.credentials.Credentials``.

    Lazy-imports the Google libs so the CLI module is importable when
    the ``youtube`` extra hasn't been installed (`poetry install
    --extras youtube` is the gate).

    Per `feedback_oauth_scope_hygiene`: requests ``youtube.upload`` alone by
    default — the absolute minimum. We deliberately do NOT add
    ``youtube.readonly`` just to support a channel read-back:
    ``channels.list(mine=True)`` 403s under an upload-only token, so the
    setup flow treats that read-back as best-effort and proves the
    grant end-to-end via an actual upload (`youtube test`) instead.

    ``scopes`` comes from :func:`_scopes_to_request`: the upload minimum, the
    opt-in extras (``--with-update`` adds ``youtube.force-ssl``, which
    ``videos.update`` needs; ``--with-analytics`` adds
    ``yt-analytics.readonly`` for the reach tap), and whatever the stored token
    already holds. Opt-in rather than default so an operator who only ever
    uploads keeps the narrower grant.
    """
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow  # type: ignore[import-not-found]
    except ImportError as exc:
        raise click.ClickException(
            f"google-auth-oauthlib not installed ({exc}). Run: "
            "`poetry install --extras youtube` in src/cofounder_agent."
        ) from exc

    flow = InstalledAppFlow.from_client_config(
        _build_client_config_dict(client_id, client_secret),
        scopes=list(scopes),
    )
    # port=0 lets the OS pick a free port; google-auth-oauthlib hosts
    # a one-shot HTTP server there to catch the redirect with the
    # authorization code.
    credentials = flow.run_local_server(port=0)
    return credentials


def _scope_purposes() -> dict[str, str]:
    """Every scope setup can request, with the feature it unlocks."""
    from poindexter.services.publish_adapters.youtube import (
        _ANALYTICS_SCOPE,
        _SCOPES,
        _UPDATE_SCOPE,
    )

    purposes = dict.fromkeys(_SCOPES, "upload videos and set their thumbnails (required)")
    purposes[_UPDATE_SCOPE] = "edit published videos (`youtube sync-metadata`) — --with-update"
    purposes[_ANALYTICS_SCOPE] = (
        "read reach reports: thumbnail impressions + CTR (`youtube_reach` tap) "
        "— --with-analytics"
    )
    return purposes


def _granted_scopes(client_id: str, client_secret: str, refresh_token: str) -> list[str] | None:
    """The scopes a refresh token actually holds, or ``None`` when unreadable.

    Scopes live in the TOKEN, not in code, and Google names them in the answer
    to a refresh (verified against the live token 2026-08-31). ``None`` covers
    a missing, revoked or foreign token (a different OAuth client), and no
    network.
    """
    if not (client_id and client_secret and refresh_token):
        return None
    import httpx

    from poindexter.services.publish_adapters.youtube import _TOKEN_URI

    try:
        resp = httpx.post(
            _TOKEN_URI,
            data={
                "grant_type": "refresh_token",
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
            },
            timeout=20.0,
        )
    except httpx.HTTPError:
        return None
    if resp.status_code != 200:
        return None
    try:
        scope = str(resp.json().get("scope") or "")
    except ValueError:
        return None
    return sorted({s for s in scope.split() if s})


def _scopes_to_request(
    *,
    with_update: bool,
    with_analytics: bool,
    granted: list[str] | None,
    reset: bool,
) -> list[str]:
    """Upload minimum + opt-in extras + (unless ``reset``) what is held today.

    Consent REPLACES the stored refresh token, so a re-consent that named only
    the new scope would silently drop the old ones: `setup --with-analytics`
    after a `--with-update` grant would break `sync-metadata`. Carrying the
    live grant forward makes every re-consent additive; ``--reset-scopes``
    narrows on purpose.
    """
    from poindexter.services.publish_adapters.youtube import (
        _ANALYTICS_SCOPE,
        _SCOPES,
        _UPDATE_SCOPE,
    )

    wanted = list(_SCOPES)
    if with_update:
        wanted.append(_UPDATE_SCOPE)
    if with_analytics:
        wanted.append(_ANALYTICS_SCOPE)
    if granted and not reset:
        wanted.extend(s for s in granted if s not in wanted)
    return list(dict.fromkeys(wanted))


def _verify_channel(credentials: Any) -> dict[str, str]:
    """Call ``youtube.channels.list(mine=True)`` to confirm the consent
    actually granted us a usable token + the operator's account has a
    YouTube channel.

    Returns ``{"channel_id": ..., "channel_title": ...}`` on success.
    Raises ``click.ClickException`` on any failure — we'd rather bail
    loudly than write half-credentials per
    `feedback_no_silent_defaults`.
    """
    try:
        from googleapiclient.discovery import build  # type: ignore[import-not-found]
    except ImportError as exc:
        raise click.ClickException(
            f"google-api-python-client not installed ({exc}). Run: "
            "`poetry install --extras youtube` in src/cofounder_agent."
        ) from exc

    try:
        youtube = build(
            "youtube", "v3",
            credentials=credentials,
            cache_discovery=False,
        )
        response = youtube.channels().list(
            part="id,snippet", mine=True,
        ).execute()
    except Exception as exc:
        raise click.ClickException(
            f"channels.list(mine=True) failed: {type(exc).__name__}: "
            f"{exc}. Possible causes: token didn't get the "
            "youtube.upload scope, your Google account has no YouTube "
            "channel, or the YouTube Data API v3 isn't enabled on "
            "the GCP project. Fix and re-run setup."
        ) from exc

    items = response.get("items") or []
    if not items:
        raise click.ClickException(
            "channels.list returned no channels for the authorized "
            "account. The Google account you consented with does not "
            "own a YouTube channel — go create one at "
            "https://youtube.com first, then re-run setup."
        )
    item = items[0]
    snippet = item.get("snippet") or {}
    return {
        "channel_id": str(item.get("id") or ""),
        "channel_title": str(snippet.get("title") or "<no title>"),
    }


async def _write_secrets(
    *,
    client_id: str,
    client_secret: str,
    refresh_token: str,
) -> None:
    """Encrypt and write the 3 OAuth secrets to app_settings via the
    canonical secret-write path (``plugins.secrets.set_secret``).

    Same write path the existing
    ``poindexter publishers set-secret`` command uses — keeps every
    is_secret=true row encrypted under the same pgcrypto key.

    Fails loud (raises) if anything goes wrong — partial writes would
    leave the adapter in a half-configured state per
    `feedback_no_silent_defaults`.
    """
    from poindexter.plugins.secrets import ensure_pgcrypto, set_secret

    from ._bootstrap import ensure_secret_key

    # The encryption key comes from POINDEXTER_SECRET_KEY in env or
    # bootstrap.toml. Bare `poindexter <cmd>` invocations don't have
    # it pre-loaded the way the worker process does.
    ensure_secret_key()

    conn = await _connect()
    try:
        await ensure_pgcrypto(conn)
        # Write all three or none — wrap in a transaction so a mid-
        # write failure doesn't leave a half-configured adapter.
        async with conn.transaction():
            await set_secret(
                conn,
                "plugin.publish_adapter.youtube.client_id",
                client_id,
                description=(
                    "YouTube Data API v3 OAuth client_id. Configured "
                    "via `poindexter integrations youtube setup`. "
                    "Free API — see services/publish_adapters/youtube.py."
                ),
            )
            await set_secret(
                conn,
                "plugin.publish_adapter.youtube.client_secret",
                client_secret,
                description=(
                    "YouTube Data API v3 OAuth client_secret. Configured "
                    "via `poindexter integrations youtube setup`."
                ),
            )
            await set_secret(
                conn,
                "plugin.publish_adapter.youtube.refresh_token",
                refresh_token,
                description=(
                    "YouTube Data API v3 OAuth refresh_token (long-lived). "
                    "Configured via `poindexter integrations youtube setup`. "
                    "Re-run setup to rotate."
                ),
            )
    finally:
        await conn.close()


async def _read_secrets() -> dict[str, str]:
    """Read the 3 YouTube OAuth secrets from app_settings, returning
    them as a plaintext dict.

    Used by the smoke-test path; the adapter's normal flow goes
    through SiteConfig.get_secret instead.
    """
    from poindexter.plugins.secrets import get_secret

    from ._bootstrap import ensure_secret_key

    ensure_secret_key()
    conn = await _connect()
    try:
        return {
            "client_id": await get_secret(
                conn, "plugin.publish_adapter.youtube.client_id"
            ) or "",
            "client_secret": await get_secret(
                conn, "plugin.publish_adapter.youtube.client_secret"
            ) or "",
            "refresh_token": await get_secret(
                conn, "plugin.publish_adapter.youtube.refresh_token"
            ) or "",
        }
    finally:
        await conn.close()


async def _set_enabled(value: bool) -> None:
    """Flip ``plugin.publish_adapter.youtube.enabled`` in app_settings."""
    conn = await _connect()
    try:
        await conn.execute(
            """
            INSERT INTO app_settings (key, value, category, description, is_secret)
            VALUES ($1, $2, 'publishing', $3, FALSE)
            ON CONFLICT (key) DO UPDATE
                SET value = EXCLUDED.value,
                    updated_at = NOW()
            """,
            "plugin.publish_adapter.youtube.enabled",
            "true" if value else "false",
            "YouTube publish adapter kill switch (true/false).",
        )
    finally:
        await conn.close()


# ---------------------------------------------------------------------------
# `poindexter integrations youtube setup`
# ---------------------------------------------------------------------------


@youtube_group.command("setup")
@click.option(
    "--client-secret-file",
    "client_secret_file",
    default=None,
    help=(
        "Path to the client_secret_*.json file downloaded from Google "
        "Cloud Console (APIs & Services → Credentials → your OAuth "
        "client → Download JSON). Recommended over passing raw values."
    ),
)
@click.option(
    "--client-id",
    default=None,
    help="OAuth client_id (use instead of --client-secret-file).",
)
@click.option(
    "--client-secret",
    default=None,
    help="OAuth client_secret (use instead of --client-secret-file).",
)
@click.option(
    "--with-update", "with_update", is_flag=True,
    help=(
        "Also request the youtube.force-ssl scope, which videos.update "
        "requires. Needed for `youtube sync-metadata`; an upload-only token "
        "is INSERT-ONLY and cannot edit a published video. Re-running setup "
        "replaces the stored refresh_token; the scopes it holds are kept "
        "unless --reset-scopes."
    ),
)
@click.option(
    "--with-analytics", "with_analytics", is_flag=True,
    help=(
        "Also request yt-analytics.readonly, which the `youtube_reach` tap "
        "needs to read thumbnail impressions and click-through from the "
        "YouTube Reporting API. Read-only."
    ),
)
@click.option(
    "--reset-scopes", "reset_scopes", is_flag=True,
    help=(
        "Request ONLY the upload scope plus the flags given, dropping anything "
        "the stored token holds today. Without it, re-consent keeps the "
        "current grant and adds to it."
    ),
)
@click.option(
    "--yes", "assume_yes", is_flag=True,
    help=(
        "Skip the interactive 'flip enabled=true now?' prompt. "
        "Defaults to NO regardless — operator must explicitly opt in."
    ),
)
def youtube_setup(
    client_secret_file: str | None,
    client_id: str | None,
    client_secret: str | None,
    with_update: bool,
    with_analytics: bool,
    reset_scopes: bool,
    assume_yes: bool,
) -> None:
    """Run the YouTube OAuth consent flow + write secrets.

    What this does end-to-end:

    \b
    1. Load OAuth client_id + client_secret (from --client-secret-file
       OR --client-id/--client-secret).
    2. Open the operator's browser; capture the OAuth redirect; exchange
       the authorization code for an access_token + refresh_token.
    3. Verify the credentials by calling channels.list(mine=True).
       Print the channel_id + title that was granted access. Bail
       loudly on any failure — no half-credentials get written.
    4. Encrypt + write the 3 secrets to app_settings under
       ``plugin.publish_adapter.youtube.{client_id,client_secret,refresh_token}``.
    5. Optionally (with explicit consent) flip
       ``plugin.publish_adapter.youtube.enabled=true``. Default: NO.
       Operator should run the smoke test first via
       ``poindexter integrations youtube test --media-path ...``.

    Pre-requisites: a Desktop OAuth client in Google Cloud Console
    with the YouTube Data API v3 enabled on the project.
    """
    # Step 1 — resolve client credentials from inputs, falling back to the
    # pair already in app_settings. Best-effort: a fresh install has no DB
    # secrets yet, and that must surface as the "provide --client-*" message
    # below rather than as a connection error from this lookup.
    stored: dict[str, str] = {}
    if not (client_secret_file or (client_id and client_secret)):
        # Only touch the DB when the CLI did not supply a client — an operator
        # who named one gets no benefit from the lookup, and doing it anyway
        # made a pure input-validation path depend on Postgres being up.
        try:
            stored = _run(_read_secrets())
        except Exception as exc:  # noqa: BLE001
            # Visible, not swallowed: on a re-consent this is the difference
            # between "reused your stored client" and the confusing
            # "provide --client-id" below.
            click.echo(
                f"  (could not read stored OAuth client: {type(exc).__name__}: {exc})",
                err=True,
            )
    cid, csecret = _load_client_config(
        client_id=client_id,
        client_secret_file=client_secret_file,
        client_secret=client_secret,
        stored=stored,
    )

    # What the stored token holds today, so a re-consent adds to it instead of
    # replacing it. Only when setup is REUSING the stored client (the
    # re-consent case, e.g. `setup --with-analytics`): a client named on the
    # command line may be a different one, whose predecessor's grant says
    # nothing, and that path must still not touch Postgres.
    granted: list[str] | None = None
    if not reset_scopes and stored.get("client_id") == cid:
        try:
            granted = _granted_scopes(cid, csecret, stored.get("refresh_token", ""))
        except Exception as exc:  # noqa: BLE001 — carrying scopes forward is best-effort
            click.echo(
                f"  (could not read the current grant: {type(exc).__name__}: {exc})",
                err=True,
            )
    scopes = _scopes_to_request(
        with_update=with_update, with_analytics=with_analytics,
        granted=granted, reset=reset_scopes,
    )

    click.echo("Opening browser for YouTube OAuth consent...")
    purposes = _scope_purposes()
    click.echo("  Scopes requested:")
    for scope in scopes:
        kept = " (already granted, kept)" if granted and scope in granted else ""
        click.echo(f"    {scope}{kept}")
        click.echo(f"      {purposes.get(scope, 'held by the current token')}")
    from poindexter.services.publish_adapters.youtube import _UPDATE_SCOPE

    if _UPDATE_SCOPE not in scopes:
        click.echo(
            "  NOTE: upload-only is INSERT-ONLY — `youtube sync-metadata` "
            "will refuse until you re-run with --with-update."
        )

    # Step 2 — run the consent flow.
    try:
        credentials = _run_consent_flow(cid, csecret, scopes=scopes)
    except click.ClickException:
        raise
    except Exception as exc:
        raise click.ClickException(
            f"OAuth consent flow failed: {type(exc).__name__}: {exc}. "
            "Common causes: operator closed the browser, redirect "
            "blocked by a firewall, or wrong account type (the OAuth "
            "client must be Desktop app, not Web app, for "
            "run_local_server)."
        ) from exc

    refresh_token = getattr(credentials, "refresh_token", None)
    if not refresh_token:
        raise click.ClickException(
            "Consent flow returned no refresh_token. This usually "
            "means the OAuth client has been used before with the same "
            "Google account — Google only issues refresh_tokens on "
            "first consent unless you force re-consent. Revoke the "
            "app under https://myaccount.google.com/permissions then "
            "re-run setup."
        )

    # Step 3 — best-effort channel confirmation.
    #
    # NOTE: ``channels.list(mine=True)`` requires a READ scope
    # (youtube.readonly / youtube), which ``youtube.upload`` does NOT
    # grant — an upload-only token gets 403 "insufficient scopes" here.
    # That's expected and NOT a failure: a successful consent +
    # refresh-token exchange already proves the upload scope was
    # granted. So this confirmation is best-effort — if it 403s on
    # scope, we log it and proceed to write the secrets. The real
    # end-to-end proof is `poindexter integrations youtube test`,
    # which does an actual upload (the only thing youtube.upload
    # actually authorizes).
    click.echo("Confirming channel access (best-effort)...")
    try:
        channel = _verify_channel(credentials)
        click.secho(
            f"  Granted access to channel: {channel['channel_title']} "
            f"(id={channel['channel_id']})",
            fg="green",
        )
    except Exception as exc:  # noqa: BLE001 — best-effort confirmation
        click.secho(
            "  Channel read-back skipped: channels.list needs a read "
            f"scope that youtube.upload doesn't grant ({type(exc).__name__}). "
            "This is expected for an upload-only token — the consent + "
            "token exchange succeeded, so the upload scope IS granted. "
            "Verify end-to-end with `poindexter integrations youtube test`.",
            fg="yellow",
        )

    # Step 4 — encrypted write.
    click.echo("Writing encrypted secrets to app_settings...")
    try:
        _run(_write_secrets(
            client_id=cid,
            client_secret=csecret,
            refresh_token=str(refresh_token),
        ))
    except Exception as exc:
        raise click.ClickException(
            f"Failed to write secrets to app_settings: "
            f"{type(exc).__name__}: {exc}. The DB write was rolled "
            "back — re-run setup once the DB issue is fixed."
        ) from exc
    click.secho("  Secrets written (encrypted via pgcrypto).", fg="green")

    # Step 5 — explicit opt-in for enabling.
    if assume_yes:
        flip = False  # --yes means skip the prompt, NOT auto-enable.
        click.echo(
            "  --yes supplied; enabled flag left at its current value. "
            "Flip it manually via "
            "`poindexter settings set plugin.publish_adapter.youtube.enabled true` "
            "after running the smoke test."
        )
    else:
        flip = click.confirm(
            "Enable plugin.publish_adapter.youtube.enabled now? "
            "(Default: no — run the smoke test first.)",
            default=False,
        )
    if flip:
        _run(_set_enabled(True))
        click.secho(
            "  plugin.publish_adapter.youtube.enabled = true",
            fg="yellow",
        )

    click.echo("")
    click.secho("YouTube OAuth setup complete.", fg="green", bold=True)
    click.echo("")
    click.echo("Next step — smoke test the upload path with a tiny clip:")
    click.echo(
        "  poindexter integrations youtube test "
        "--media-path /path/to/video.mp4"
    )
    click.echo("")
    click.echo("To go live (after the smoke test passes):")
    click.echo(
        "  poindexter settings set "
        "plugin.publish_adapter.youtube.enabled true"
    )


# ---------------------------------------------------------------------------
# `poindexter integrations youtube scopes`
# ---------------------------------------------------------------------------


@youtube_group.command("scopes")
def youtube_scopes() -> None:
    """Show which scopes the stored YouTube token actually holds.

    Scopes live in the token, so this asks Google (one refresh exchange)
    rather than reading code. Each known scope is listed with the feature it
    unlocks; `setup --with-update` / `--with-analytics` add the missing ones.
    """
    try:
        secrets = _run(_read_secrets())
    except Exception as exc:
        raise click.ClickException(
            f"Could not read the stored YouTube secrets: {type(exc).__name__}: {exc}"
        ) from exc
    granted = _granted_scopes(
        secrets.get("client_id", ""), secrets.get("client_secret", ""),
        secrets.get("refresh_token", ""),
    )
    if granted is None:
        raise click.ClickException(
            "Could not read the grant: no stored token, or Google refused the "
            "refresh (revoked or expired). Run `poindexter integrations youtube setup`."
        )
    for scope, purpose in _scope_purposes().items():
        mark = "yes" if scope in granted else "NO "
        click.echo(f"  [{mark}] {scope}")
        click.echo(f"        {purpose}")
    for scope in granted:
        if scope not in _scope_purposes():
            click.echo(f"  [yes] {scope}  (not requested by Poindexter)")


# ---------------------------------------------------------------------------
# `poindexter integrations youtube test`
# ---------------------------------------------------------------------------


@youtube_group.command("test")
@click.option(
    "--media-path",
    required=True,
    type=click.Path(exists=True, dir_okay=False),
    help="Path to a video file (.mp4) to upload.",
)
@click.option(
    "--title",
    default="Poindexter smoke test",
    help="Title to set on the test upload.",
)
@click.option(
    "--description",
    default=(
        "Smoke test from `poindexter integrations youtube test`. "
        "Safe to delete. See services/publish_adapters/youtube.py."
    ),
    help="Description for the test upload.",
)
@click.option(
    "--public", "go_public", is_flag=True,
    help=(
        "Upload as public. Default privacy is `unlisted` so the test "
        "doesn't actually surface on the channel."
    ),
)
def youtube_test(
    media_path: str,
    title: str,
    description: str,
    go_public: bool,
) -> None:
    """Upload one file directly via the YouTubePublishAdapter.

    Bypasses the adapter's ``enabled`` gate (via the ``_force``
    escape hatch) so the operator can verify the OAuth wiring before
    flipping ``plugin.publish_adapter.youtube.enabled=true``. Still
    requires all three OAuth secrets to be present — those should
    have been written by `poindexter integrations youtube setup`.

    Default privacy is ``unlisted`` for safety; pass ``--public`` to
    override.
    """
    privacy = "public" if go_public else "unlisted"

    try:
        secrets = _run(_read_secrets())
    except Exception as exc:
        raise click.ClickException(
            f"Could not read YouTube secrets from app_settings: "
            f"{type(exc).__name__}: {exc}. Run "
            "`poindexter integrations youtube setup` first."
        ) from exc

    missing = [k for k, v in secrets.items() if not v]
    if missing:
        raise click.ClickException(
            f"Missing YouTube secrets: {missing}. Run "
            "`poindexter integrations youtube setup` to seed them."
        )

    # Build a minimal SiteConfig stub that returns enabled=true (the
    # _force kwarg below short-circuits that anyway, but keeping the
    # dict honest avoids surprising fallbacks for other keys).
    class _StubSiteConfig:
        """Smoke-test stub. Returns the 3 OAuth secrets + the enabled
        flag; everything else falls through to defaults."""

        def __init__(self, secrets: dict[str, str]) -> None:
            self._secrets = {
                f"plugin.publish_adapter.youtube.{k}": v
                for k, v in secrets.items()
            }

        def get(self, key: str, default: Any = None) -> Any:
            if key == "plugin.publish_adapter.youtube.enabled":
                return True
            return default

        async def get_secret(self, key: str, default: str = "") -> str:
            return self._secrets.get(key, default)

    from poindexter.services.publish_adapters.youtube import YouTubePublishAdapter

    adapter = YouTubePublishAdapter(site_config=_StubSiteConfig(secrets))

    click.echo(
        f"Uploading {os.path.basename(media_path)} "
        f"({os.path.getsize(media_path)} bytes) as privacy={privacy}..."
    )

    async def _go():
        return await adapter.publish(
            media_path=media_path,
            title=title,
            description=description,
            privacy=privacy,
            _force=True,
        )

    try:
        result = _run(_go())
    except Exception as exc:
        raise click.ClickException(
            f"Adapter.publish() raised: {type(exc).__name__}: {exc}"
        ) from exc

    if not getattr(result, "success", False):
        err = getattr(result, "error", "<no error>")
        click.secho(f"FAILED: {err}", fg="red", err=True)
        sys.exit(1)

    external_id = getattr(result, "external_id", None)
    public_url = getattr(result, "public_url", None)
    click.secho("UPLOAD SUCCEEDED", fg="green", bold=True)
    click.echo(f"  external_id: {external_id}")
    click.echo(f"  url:         {public_url}")
    click.echo(f"  status:      {getattr(result, 'status', '')}")
    click.echo("")
    click.echo(
        "If the smoke test looks good, flip the adapter live:"
    )
    click.echo(
        "  poindexter settings set "
        "plugin.publish_adapter.youtube.enabled true"
    )


@youtube_group.command("thumbnails")
@click.option(
    "--post", "selector", default=None,
    help=(
        "One post id, slug, task id or YouTube video id. Also reaches a video still "
        "awaiting approval. Default: every published long video."
    ),
)
@click.option("--limit", default=None, type=int, help="Cap how many videos are processed.")
@click.option(
    "--recompose", is_flag=True,
    help="Dry run only: replace stored thumbnails with freshly composed ones.",
)
@click.option(
    "--hook", "hook_text", default=None,
    help=(
        "Write the thumbnail text yourself for the one video named by --post, instead "
        "of the model's. Dry run only: it is composed and stored for review, then "
        "uploaded by --apply (or, for a video not on YouTube yet, by approving it)."
    ),
)
@click.option(
    "--apply", "do_apply", is_flag=True,
    help=(
        "Upload each video's STORED thumbnail to YouTube. Without it, thumbnails "
        "are composed and stored locally for review and nothing is sent — this "
        "writes to a public channel, so the default is a dry run."
    ),
)
@click.option(
    "--shorts", is_flag=True,
    help=(
        "Work on Shorts and their vertical thumbnails instead of long videos. The "
        "words are the long thumbnail's unless --hook sets them. YouTube accepts "
        "custom Shorts thumbnails only from Partner Program channels."
    ),
)
def youtube_thumbnails(
    selector: str | None, limit: int | None, recompose: bool, hook_text: str | None,
    do_apply: bool, shorts: bool,
) -> None:
    """Compose, re-roll or hand-write long videos' (or Shorts') custom thumbnails.

    \b
    1. Dry run (default): compose + store a thumbnail for each published long
       video that has none, and print where to look at it. --recompose
       re-rolls stored ones; --post X --hook "TEXT" sets one video's text.
    2. --apply: upload exactly those stored files (never recomposed, so what
       ships is what was reviewed).

    A video still awaiting approval can be re-rolled or given text with
    --post; approving it uploads the stored thumbnail with the video.

    Runs in the worker container, which has the renderer and its fonts:
    `docker exec poindexter-worker python -m poindexter.cli integrations youtube thumbnails`.
    A 403 means the channel has not unlocked custom thumbnails (YouTube Studio →
    Settings → Channel → Feature eligibility → phone verification).
    """
    from poindexter.cli._dataplane import run_service
    from poindexter.services.youtube_thumbnail_backfill import backfill_youtube_thumbnails

    async def _go(pool):
        from poindexter.services.di_wiring import build_and_wire_subprocess_with_container
        from poindexter.services.settings_read_telemetry import flush_read_telemetry

        sc, _container = await build_and_wire_subprocess_with_container(pool)
        try:
            return await backfill_youtube_thumbnails(
                pool, sc, selector=selector, apply=do_apply, recompose=recompose, limit=limit,
                hook=hook_text, shorts=shorts,
            )
        finally:
            # This SiteConfig keeps its reads on the instance, which is gone
            # once _go returns, so stamp them now (read telemetry, #756).
            # Reports a failed stamp rather than raising, so it can't mask
            # the backfill's own exception.
            await flush_read_telemetry(pool, sc)

    try:
        outcomes = run_service(_go)
    except Exception as exc:
        click.echo(f"Error: {exc}", err=True)
        raise SystemExit(1) from exc
    kind = "Shorts" if shorts else "long videos"
    if not outcomes:
        click.echo(f"No {kind} matched." if selector else f"No published {kind} matched.")
        return
    mode = "APPLIED" if do_apply else "DRY RUN — composed and stored locally, nothing sent"
    click.echo(f"YouTube thumbnails — {mode}\n")
    for o in outcomes:
        click.echo(f"{(o.video_id or '(pending)'):<14}{o.action}  {o.title[:60]}")
        if o.hook or o.background:
            click.echo(f"{'':<14}hook {o.hook!r} on {o.background or '?'} background")
        if o.path:
            click.echo(f"{'':<14}{o.path}")
        if o.error:
            click.secho(f"{'':<14}{o.error}", fg="red")
    failed = [o for o in outcomes if o.failed]
    if not do_apply and not failed and any(o.video_id for o in outcomes):
        click.echo("\nReview the files above, then re-run with --apply to upload them.")
    if failed:
        raise SystemExit(1)


@youtube_group.command("captions")
@click.option(
    "--post", "selector", default=None,
    help="One post id, task id or YouTube video id. Default: every video on YouTube without a caption track.",
)
@click.option("--limit", default=None, type=int, help="Cap how many videos are processed.")
@click.option(
    "--apply", "do_apply", is_flag=True,
    help=(
        "Upload each video's STORED caption file to YouTube. Without it, the videos "
        "are transcribed and the SRT stored next to each for review; nothing is sent."
    ),
)
def youtube_captions(selector: str | None, limit: int | None, do_apply: bool) -> None:
    """Add caption tracks to videos already on YouTube.

    \b
    1. Dry run (default): transcribe each uncaptioned video's own audio with
       the render's caption engine and store <video>.srt beside it.
    2. --apply: upload exactly those stored files (captions.insert). A track
       with the same language and name already on a video is left alone.

    New uploads get their captions automatically (youtube_captions_enabled).
    Needs the youtube.force-ssl scope (`setup --with-update`). Runs in the
    worker container, which has ffmpeg and reaches the caption engine:
    `docker exec poindexter-worker python -m poindexter.cli integrations youtube captions`.
    """
    from poindexter.cli._dataplane import run_service
    from poindexter.services.youtube_captions import backfill_captions

    async def _go(pool):
        from poindexter.services.di_wiring import build_and_wire_subprocess_with_container
        from poindexter.services.settings_read_telemetry import flush_read_telemetry

        sc, _container = await build_and_wire_subprocess_with_container(pool)
        try:
            return await backfill_captions(pool, sc, selector=selector, apply=do_apply, limit=limit)
        finally:
            await flush_read_telemetry(pool, sc)

    try:
        outcomes = run_service(_go)
    except Exception as exc:
        click.echo(f"Error: {exc}", err=True)
        raise SystemExit(1) from exc
    if not outcomes:
        click.echo("No video matched." if selector else "No videos on YouTube yet.")
        return
    mode = "APPLIED" if do_apply else "DRY RUN — transcribed and stored locally, nothing sent"
    click.echo(f"YouTube captions — {mode}\n")
    for o in outcomes:
        line = f"{o.video_id:<14}{o.medium:<6}{o.action}  {o.title[:55]}"
        if o.failed:
            click.secho(line, fg="red")
        else:
            click.echo(line)
        if o.srt_path:
            click.echo(f"{'':<20}{o.cues} cues · {o.srt_path}")
    failed = [o for o in outcomes if o.failed]
    if not do_apply and any(o.srt_path for o in outcomes):
        from poindexter.services.publish_adapters.youtube import DAILY_QUOTA_UNITS
        from poindexter.services.youtube_captions import CAPTION_QUOTA_UNITS

        ready = sum(1 for o in outcomes if o.srt_path and not o.failed)
        click.echo(
            f"\n--apply would spend about {ready * CAPTION_QUOTA_UNITS:,} of the "
            f"{DAILY_QUOTA_UNITS:,} daily YouTube API units ({ready} x {CAPTION_QUOTA_UNITS}); "
            "an upload needs 1,600, so leave room for the day's videos."
        )
        click.echo("Review the files above, then re-run with --apply to upload them.")
    if failed:
        raise SystemExit(1)


@youtube_group.command("playlists")
@click.option(
    "--post", "selector", default=None,
    help="One post id, task id or YouTube video id. Default: every video on YouTube.",
)
@click.option("--limit", default=None, type=int, help="Cap how many videos are processed.")
@click.option(
    "--apply", "do_apply", is_flag=True,
    help=(
        "Add each video to its matched playlists on YouTube, creating any playlist "
        "that does not exist yet. Without it, the matches are printed and nothing is sent."
    ),
)
@click.option(
    "--shelves", is_flag=True,
    help=(
        "Instead: show each playlist as a shelf on the channel home page (dry run "
        "lists what would be added; --apply adds them)."
    ),
)
def youtube_playlists(selector: str | None, limit: int | None, do_apply: bool, shelves: bool) -> None:
    """Put videos already on YouTube into their topic playlists.

    \b
    The playlists and their keywords are the youtube_playlists setting; a
    video joins those whose keywords appear in its title or SEO keywords
    (at most youtube_playlist_max_per_video). New uploads join automatically.
    1. Dry run (default): print each video's matches.
    2. --apply: add them, oldest video first. A video already in a playlist
       is never added twice.

    Needs the youtube.force-ssl scope (`setup --with-update`). Runs in the
    worker container: `docker exec poindexter-worker python -m poindexter.cli
    integrations youtube playlists`.
    """
    from poindexter.cli._dataplane import run_service
    from poindexter.services.youtube_playlists import backfill_playlists, sync_shelves

    if shelves:
        async def _shelves(pool):
            from poindexter.services.di_wiring import build_and_wire_subprocess_with_container
            from poindexter.services.settings_read_telemetry import flush_read_telemetry

            sc, _container = await build_and_wire_subprocess_with_container(pool)
            try:
                return await sync_shelves(sc, apply=do_apply)
            finally:
                await flush_read_telemetry(pool, sc)

        try:
            ok, detail, outcome = run_service(_shelves)
        except Exception as exc:
            click.echo(f"Error: {exc}", err=True)
            raise SystemExit(1) from exc
        click.echo(f"Channel page shelves — {'APPLIED' if do_apply else 'DRY RUN — nothing sent'}\n")
        if not ok:
            click.secho(detail, fg="red")
            raise SystemExit(1)
        for title, status in outcome.items():
            click.echo(f"  {status:<16}{title}")
        if not outcome:
            click.echo(f"  {detail}")
        if not do_apply and "would add" in outcome.values():
            click.echo("\nRe-run with --apply to add them.")
        return

    async def _go(pool):
        from poindexter.services.di_wiring import build_and_wire_subprocess_with_container
        from poindexter.services.settings_read_telemetry import flush_read_telemetry

        sc, _container = await build_and_wire_subprocess_with_container(pool)
        try:
            return await backfill_playlists(pool, sc, selector=selector, apply=do_apply, limit=limit)
        finally:
            await flush_read_telemetry(pool, sc)

    try:
        outcomes = run_service(_go)
    except Exception as exc:
        click.echo(f"Error: {exc}", err=True)
        raise SystemExit(1) from exc
    if not outcomes:
        click.echo("No video matched." if selector else "No videos on YouTube yet.")
        return
    mode = "APPLIED" if do_apply else "DRY RUN — nothing sent"
    click.echo(f"YouTube playlists — {mode}\n")
    for o in outcomes:
        line = f"{o.video_id:<14}{o.medium:<6}{o.title[:60]}"
        click.secho(line, fg="red") if o.failed else click.echo(line)
        click.echo(f"{'':<20}{' + '.join(o.playlists) or '—'}  ({o.action})")
    unmatched = [o for o in outcomes if not o.playlists]
    if unmatched:
        click.echo(f"\n{len(unmatched)} video(s) matched no playlist; add keywords to youtube_playlists to place them.")
    if not do_apply and any(o.playlists for o in outcomes):
        from poindexter.services.publish_adapters.youtube import DAILY_QUOTA_UNITS
        from poindexter.services.youtube_playlists import estimate_quota_units

        click.echo(
            f"--apply would spend about {estimate_quota_units(outcomes):,} of the "
            f"{DAILY_QUOTA_UNITS:,} daily YouTube API units (+50 per playlist created)."
        )
        click.echo("Review the matches above, then re-run with --apply.")
    if any(o.failed for o in outcomes):
        raise SystemExit(1)


@youtube_group.command("chapters")
@click.option("--post", "selector", default=None, help="One post id or YouTube video id. Default: every long video on YouTube.")
@click.option("--limit", default=None, type=int, help="Cap how many videos are processed.")
@click.option("--regenerate", is_flag=True, help="Replace stored chapters with freshly written ones.")
def youtube_chapters(selector: str | None, limit: int | None, regenerate: bool) -> None:
    """Write and store chapters for long videos already on YouTube.

    \b
    A LOCAL write: nothing is sent. The director model splits each video's
    transcript (its caption SRT) into "M:SS Title" chapters, checked in code
    and stored on the video's row. Then:
      sync-metadata --apply   puts them into the descriptions on YouTube.
    New long uploads get chapters automatically (youtube_chapters_enabled).

    Runs in the worker container, which reaches the model:
    `docker exec poindexter-worker python -m poindexter.cli integrations youtube chapters`.
    """
    from poindexter.cli._dataplane import run_service
    from poindexter.services.youtube_chapters import backfill_chapters

    async def _go(pool):
        from poindexter.services.di_wiring import build_and_wire_subprocess_with_container
        from poindexter.services.settings_read_telemetry import flush_read_telemetry

        sc, _container = await build_and_wire_subprocess_with_container(pool)
        try:
            return await backfill_chapters(pool, sc, selector=selector, regenerate=regenerate, limit=limit)
        finally:
            await flush_read_telemetry(pool, sc)

    try:
        outcomes = run_service(_go)
    except Exception as exc:
        click.echo(f"Error: {exc}", err=True)
        raise SystemExit(1) from exc
    if not outcomes:
        click.echo("No long video matched." if selector else "No long videos on YouTube yet.")
        return
    click.echo("YouTube chapters — stored locally, nothing sent\n")
    for o in outcomes:
        line = f"{o.video_id:<14}{o.action}  {o.title[:55]}"
        click.secho(line, fg="red") if o.failed else click.echo(line)
        for chapter in (o.chapters or "").splitlines():
            click.echo(f"{'':<16}{chapter}")
    if any(o.chapters for o in outcomes):
        click.echo("\nReview the chapters above, then push them with: poindexter integrations youtube sync-metadata --apply")
    if any(o.failed for o in outcomes):
        raise SystemExit(1)


@youtube_group.command("short-package")
@click.option(
    "--post", "selector", default=None,
    help=(
        "One post id, slug, task id or YouTube video id. Also reaches a Short still "
        "awaiting approval. Default: every published Short."
    ),
)
@click.option("--limit", default=None, type=int, help="Cap how many Shorts are processed.")
@click.option("--recompose", is_flag=True, help="Replace stored packages with freshly written ones.")
@click.option("--title", "title_text", default=None, help="Set the one Short's title yourself (no model, no checks).")
@click.option(
    "--description", "description_text", default=None,
    help="Set the one Short's description opening yourself (no model, no checks).",
)
def youtube_short_package(
    selector: str | None, limit: int | None, recompose: bool,
    title_text: str | None, description_text: str | None,
) -> None:
    """Write and store Shorts' own YouTube title and description opening.

    \b
    A LOCAL write: nothing is sent. For each published Short with no package
    the director model writes a title and description lead, code checks them,
    and they are stored on the Short's row for review. Then:
      sync-metadata --apply   pushes them to the Shorts on YouTube;
      approving a pending Short uploads it with them.
    --recompose re-rolls stored packages; --post X --title "TEXT" sets one by hand.

    Runs in the worker container, which reaches the model:
    `docker exec poindexter-worker python -m poindexter.cli integrations youtube short-package`.
    """
    from poindexter.cli._dataplane import run_service
    from poindexter.services.short_package import backfill_short_packages

    async def _go(pool):
        from poindexter.services.di_wiring import build_and_wire_subprocess_with_container
        from poindexter.services.settings_read_telemetry import flush_read_telemetry

        sc, _container = await build_and_wire_subprocess_with_container(pool)
        try:
            return await backfill_short_packages(
                pool, sc, selector=selector, recompose=recompose, limit=limit,
                title=title_text, description=description_text,
            )
        finally:
            # Same as the thumbnails command: this SiteConfig's reads are gone
            # once _go returns, so stamp them now (read telemetry, #756).
            await flush_read_telemetry(pool, sc)

    try:
        outcomes = run_service(_go)
    except Exception as exc:
        click.echo(f"Error: {exc}", err=True)
        raise SystemExit(1) from exc
    if not outcomes:
        click.echo("No Shorts matched." if selector else "No published Shorts matched.")
        return
    click.echo("Short packages — stored locally, nothing sent\n")
    for o in outcomes:
        click.echo(f"{(o.video_id or '(pending)'):<14}{o.action}  ({o.post_title[:50]})")
        p = o.package
        if p is not None:
            click.echo(f"{'':<14}title  {p.title!r}" + (f"  [{p.title_note}]" if p.title_note else ""))
            click.echo(
                f"{'':<14}lead   {p.description!r}"
                + (f"  [{p.description_note}]" if p.description_note else "")
            )
        if o.error:
            click.secho(f"{'':<14}{o.error}", fg="red")
    if any(o.video_id and o.package and o.package.title for o in outcomes):
        click.echo(
            "\nReview the lines above, then push them with: "
            "poindexter integrations youtube sync-metadata --apply"
        )
    if any(o.failed for o in outcomes):
        raise SystemExit(1)


@youtube_group.command("news-short")
@click.option(
    "--queue", is_flag=True,
    help="Queue the story as a news_short task (renders, then waits for review). Default: show the pick only.",
)
@click.option(
    "--draft", "draft_script", is_flag=True,
    help="Read the story's page and write its script, without queueing or rendering.",
)
@click.option("--url", default=None, help="Use this story instead of picking one from the pool.")
@click.option("--title", "story_title", default=None, help="The story's headline (with --url).")
@click.option(
    "--format", "show_format", default="",
    help="Make this Short in a show format ('number'): cards built by code from a checked form. "
         "Default: the news_shorts_format setting.",
)
def youtube_news_short(
    queue: bool, draft_script: bool, url: str | None, story_title: str | None, show_format: str,
) -> None:
    """Pick, draft or queue a news Short: a Short from one news story, no blog post.

    \b
    With no flags, shows the story the scheduled job would pick (fresh,
    unused, judged in scope), and nothing is written. --draft also reads the
    story's page and writes the checked script. --queue makes the task; the
    Short renders, then waits in the media review queue. --url/--title name a
    story yourself. Works while news_shorts_enabled is off.

    Runs in the worker container, which reaches the model:
    `docker exec poindexter-worker python -m poindexter.cli integrations youtube news-short --draft`.
    """
    from poindexter.cli._dataplane import run_service
    from poindexter.services import news_shorts

    if (url is None) != (story_title is None):
        click.echo("Error: --url and --title go together.", err=True)
        raise SystemExit(2)

    async def _go(pool):
        from poindexter.services.di_wiring import build_and_wire_subprocess_with_container
        from poindexter.services.settings_read_telemetry import flush_read_telemetry

        sc, _container = await build_and_wire_subprocess_with_container(pool)
        # The hook pick and the script may be pinned to a cloud model
        # (news_shorts_script_model). The pipeline's flow run loads the cloud
        # keys from app_settings before it dispatches; this command is its own
        # process, so it loads them too, or --draft fails auth on every call.
        from poindexter.services.llm_providers.litellm_provider import configure_cloud_api_keys

        await configure_cloud_api_keys(sc)
        try:
            if url is not None:
                story = news_shorts.NewsStory(pool_id="", source="manual", title=story_title or "", url=url)
                picked = news_shorts.PickResult(story=story, considered=1, in_scope=1)
            else:
                picked = await news_shorts.pick_story(pool, sc)
            if picked.story is not None and show_format.strip():
                picked.story.format = show_format.strip().lower()
            drafted = (
                await news_shorts.draft(pool, sc, picked.story)
                if draft_script and picked.story is not None else None
            )
            task_id = (
                await news_shorts.enqueue_news_short(
                    pool, picked.story, niche=news_shorts.niche_slug(sc),
                )
                if queue and picked.story is not None else None
            )
            return picked, drafted, task_id
        finally:
            await flush_read_telemetry(pool, sc)

    try:
        picked, drafted, task_id = run_service(_go)
    except Exception as exc:
        click.echo(f"Error: {exc}", err=True)
        raise SystemExit(1) from exc
    click.echo(f"Stories considered: {picked.considered}, judged in scope: {picked.in_scope}")
    for err in picked.errors:
        click.secho(f"  scope check: {err}", fg="yellow")
    if picked.story is None:
        click.echo(f"No story: {picked.note}")
        raise SystemExit(1)
    story = picked.story
    click.echo(f"\nStory   {story.title}\n        {story.url}  ({story.source}, score {story.score:.2f})")
    if drafted is not None:
        if drafted.error:
            click.secho(f"\nResearch failed: {drafted.error}", fg="red")
        else:
            related = drafted.related_post
            click.echo(f"Page    {drafted.source_chars} readable characters")
            click.echo(
                f"Link    /posts/{related['slug']} ({related.get('similarity', '?')})"
                if related else "Link    (no related post above news_shorts_related_post_min_similarity)"
            )
            if drafted.script:
                click.echo(
                    f"\nScript  ({len(drafted.script.split())} words"
                    + (f", {drafted.note}" if drafted.note else "") + ")"
                )
                click.echo(drafted.script)
                if drafted.format_note:
                    click.secho(f"\nNot in the show format: {drafted.format_note}", fg="yellow")
                for shot in (drafted.shot_list or {}).get("shots", []):
                    card = (shot.get("card") or {}).get("kind") or ""
                    layers = ", ".join(
                        str(o.get("main") or o.get("text") or "") for o in shot.get("overlays") or []
                    )
                    click.echo(
                        f"  {shot['idx'] + 1}. {shot['source']}{' ' + card if card else ''}"
                        f" ({shot['duration_s']:.1f}s){'  [' + layers + ']' if layers else ''}"
                    )
                    click.echo(f"     {shot.get('line') or ''}")
            else:
                click.secho(f"\nNo usable script: {drafted.note}", fg="red")
    if task_id:
        click.echo(f"\nQueued news_short task {task_id}. It renders, then waits in the media review queue.")
    if drafted is not None and (drafted.error or not drafted.script):
        raise SystemExit(1)


@youtube_group.command("performance")
@click.option("--days", default=28, show_default=True, type=int, help="Window, ending today.")
@click.option("--limit", default=25, show_default=True, type=int, help="Videos to list, most viewed first.")
def youtube_performance(days: int, limit: int) -> None:
    """How each video is doing: views, watch time, retention, reach, sources.

    \b
    Read-only, from the YouTube taps in external_metrics:
      youtube_activity  views, watch minutes, likes, subscribers;
      youtube_traffic   where the views came from;
      youtube_reach     thumbnail impressions and click-through rate;
      youtube_search_terms  what people searched for, over its own 90 days.
    Retention is the average share of a video watched (watch time / views /
    length); a video the pipeline did not render has no length, so none.
    YouTube's reports trail by about two days.
    """
    from poindexter.cli._dataplane import run_service
    from poindexter.services.youtube_performance import channel_performance

    try:
        perf = run_service(lambda pool: channel_performance(pool, days=days))
    except Exception as exc:
        click.echo(f"Error: {exc}", err=True)
        raise SystemExit(1) from exc

    click.echo(f"YouTube, {perf.start} to {perf.end}\n")
    if not perf.videos:
        click.echo("No YouTube rows in this window. The reporting taps may not have run yet.")
        return
    if not perf.has_activity:
        click.echo(
            "No views recorded yet: the youtube_activity tap has not landed a report "
            "(YouTube writes the first within 48 hours of the job). Reach only below.\n"
        )

    def pct(value: float | None) -> str:
        return f"{value * 100:.0f}%" if value is not None else "—"

    click.echo(f"{'video':<12} {'type':<5} {'views':>6} {'avg s':>6} {'kept':>5} {'subs':>5} {'impr':>6} {'ctr':>5}  title")
    for v in perf.videos[:limit]:
        avg = v.average_view_seconds
        click.echo(
            f"{v.video_id:<12} {v.medium[:5]:<5} {v.views:>6.0f} "
            f"{(f'{avg:.0f}' if avg is not None else '—'):>6} {pct(v.retention):>5} "
            f"{v.net_subscribers:>+5.0f} {v.impressions:>6.0f} {pct(v.click_through_rate):>5}  {v.title[:50]}"
        )
    by_medium: dict[str, list] = {}
    for v in perf.videos:
        by_medium.setdefault(v.medium, []).append(v)
    click.echo("")
    for medium, vids in sorted(by_medium.items()) if perf.has_activity else []:
        views = sum(v.views for v in vids)
        click.echo(f"{medium}: {len(vids)} videos, {views:.0f} views ({views / len(vids):.1f} per video)")
    if perf.sources:
        total = sum(perf.sources.values()) or 1
        click.echo("\nWhere the views came from:")
        for name, views in perf.sources.items():
            click.echo(f"  {name:<30} {views:>6.0f}  {views / total * 100:>3.0f}%")
    if perf.search_terms:
        covers = f" ({perf.search_terms_days} days to {perf.search_terms_end})" if perf.search_terms_end else ""
        click.echo(f"\nTop YouTube search terms{covers}:")
        for term, views in perf.search_terms:
            click.echo(f"  {views:>4.0f}  {term}")


@youtube_group.command("sync-metadata")
@click.option(
    "--post", "selector", default=None,
    help=(
        "Limit to one post id, YouTube video id or task id (a news Short has no "
        "post). Default: every published upload."
    ),
)
@click.option(
    "--limit", default=None, type=int, help="Cap how many videos are processed.",
)
@click.option(
    "--apply", "do_apply", is_flag=True,
    help=(
        "Actually push to YouTube. WITHOUT this the command only prints what "
        "it would send — this writes to a public channel, so the default is a "
        "dry run."
    ),
)
def youtube_sync_metadata(selector: str | None, limit: int | None, do_apply: bool) -> None:
    """Recompose title/description/tags for videos already on the channel.

    The upload path composes metadata once and never revisits it, so a change
    to the composition rules leaves already-published videos on the old rules.
    This re-runs the CURRENT builders over the post rows (a news Short's own
    asset row, since it has no post) and pushes the result.

    Requires the youtube.force-ssl scope — an upload-only token is INSERT-ONLY.
    Re-consent once with `poindexter integrations youtube setup --with-update`.
    """
    from poindexter.cli._bootstrap import cli_site_config
    from poindexter.cli._dataplane import run_service
    from poindexter.services.youtube_metadata_sync import (
        find_unrecorded_uploads,
        sync_youtube_metadata,
    )

    async def _go(pool):
        sc = cli_site_config(pool)
        await sc.load(pool)
        # A platform opts the run into repairing a Short whose stored hook has
        # a CONTENT defect (one local call, written back to the task). Only on
        # --apply: a dry run reports the defects without spending the call.
        repair_hook = None
        if do_apply:
            from functools import partial

            from poindexter.modules.content.api import repair_short_hook
            from poindexter.services.di_wiring import build_platform_for_subprocess

            platform = build_platform_for_subprocess(pool, sc)
            if platform is None:
                click.echo(
                    "Note: no LLM platform available — a Short with a defective "
                    "hook keeps it and its title is shortened instead.", err=True,
                )
            else:
                repair_hook = partial(repair_short_hook, platform=platform)
        return (
            await sync_youtube_metadata(
                pool, sc, selector=selector, apply=do_apply, limit=limit,
                repair_hook=repair_hook,
            ),
            # Completeness cross-check against the other record of what landed
            # on the channel. Reported even on a narrowed run: the whole failure
            # mode is a sync that quietly covers a subset.
            await find_unrecorded_uploads(pool),
        )

    try:
        outcomes, unrecorded = run_service(_go)
    except Exception as exc:
        click.echo(f"Error: {exc}", err=True)
        raise SystemExit(1) from exc

    if unrecorded:
        click.echo(
            f"WARNING: {len(unrecorded)} YouTube upload(s) are recorded in "
            "media_assets but have no pipeline_distributions row, so this "
            "command cannot reach them:",
            err=True,
        )
        for u in unrecorded:
            click.echo(
                f"  {u['video_id']}  ({u['medium']}, task {u['task_id']})", err=True,
            )
        click.echo("", err=True)

    if not outcomes:
        click.echo("No published YouTube uploads matched.")
        return

    mode = "APPLIED" if do_apply else "DRY RUN — nothing sent"
    click.echo(f"YouTube metadata sync — {mode}\n")
    click.echo(f"{'video':<14}{'desc':>7}{'tags':>6}  title")
    click.echo("-" * 72)
    # A video YouTube says is gone is NOT a failure of this run: the row was
    # demoted to status='deleted' and will not be offered again. Counting it
    # with the retryable errors would exit non-zero on a run that fixed itself.
    vanished = [o for o in outcomes if o.reconciled_deleted]
    failures = [o for o in outcomes if o.error and not o.reconciled_deleted]
    for o in outcomes:
        if o.reconciled_deleted:
            mark = "  — gone from channel, marked deleted"
        elif o.hook_repaired:
            mark = "  ♻ hook repaired + saved"
        elif o.hook_defects and not do_apply:
            # A dry run names what --apply would fix, without paying for it.
            mark = f"  ⚠ hook {','.join(o.hook_defects)} — --apply would repair"
        elif o.hook_defects:
            mark = f"  ⚠ hook {','.join(o.hook_defects)} — NOT repaired"
        elif o.applied or not do_apply:
            mark = ""
        else:
            mark = "  ✗"
        click.echo(
            f"{o.video_id:<14}{o.description_chars:>7}{o.tag_count:>6}  "
            f"{o.title[:38]}{mark}"
        )
    click.echo("-" * 72)
    click.echo(f"{len(outcomes)} video(s); {len(failures)} failed")
    repaired = [o for o in outcomes if o.hook_repaired]
    defective = [o for o in outcomes if o.hook_defects and not o.hook_repaired]
    if repaired:
        click.echo(
            f"{len(repaired)} Short hook(s) regenerated and written back to the "
            "task — the next sync will not pay for them again."
        )
    if defective:
        click.echo(
            f"{len(defective)} Short(s) still carry a hook defect a shorten "
            "cannot fix; their titles are cut at the budget."
            + ("  Re-run with --apply to repair them." if not do_apply else "")
        )
    if vanished:
        click.echo(
            f"{len(vanished)} no longer on the channel — demoted to "
            "status='deleted'; they will not be retried."
        )

    if failures:
        # Print the first error in full — a scope refusal is the expected
        # first failure and its remediation is the whole point of the message.
        first = failures[0]
        click.echo(f"\nFirst error ({first.video_id}):\n  {first.error}", err=True)
        raise SystemExit(1)
    if not do_apply:
        from poindexter.services.publish_adapters.youtube import DAILY_QUOTA_UNITS, QUOTA_UNITS

        per_video = QUOTA_UNITS["videos.list"] + QUOTA_UNITS["videos.update"]
        click.echo(
            f"\n--apply would spend about {len(outcomes) * per_video:,} of the "
            f"{DAILY_QUOTA_UNITS:,} daily YouTube API units ({len(outcomes)} x {per_video})."
        )
        click.echo("Re-run with --apply to push these to YouTube.")
