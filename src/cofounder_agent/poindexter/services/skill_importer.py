"""Skill importer service (poindexter#529).

Fetches, validates, writes, and catalogs SKILL.md files from URLs or local
paths.  No module-level singletons — all state is passed via function args
(DI everywhere, per project conventions).

Public API
----------
import_skill(source, *, pack, pool, site_config, force, http_client) -> dict
list_skills(*, pool) -> list[dict]
remove_skill(name, *, pool) -> dict
SkillImportError
"""

from __future__ import annotations

import hashlib
import logging
import re
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")

_DEFAULT_ALLOWED_LICENSES = [
    "MIT",
    "Apache-2.0",
    "BSD-2-Clause",
    "BSD-3-Clause",
    "ISC",
]

# <pkg>/skills, beside the shipped packs (poindexter#1133).
_SKILLS_DIR = Path(__file__).resolve().parents[1] / "skills"

# Packs that come with Poindexter. The pipeline's own prompts live in them and
# have no other copy, so nothing here may write to them or delete from them.
SHIPPED_PACKS = frozenset({"chat", "community", "content", "ops", "voice"})

# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------


class SkillImportError(Exception):
    """Raised for user-fixable import problems.

    Examples: bad license, malformed frontmatter, slug-unsafe name,
    collision without --force.
    """


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _skills_dir() -> Path:
    """Return the absolute path to the skills/ directory."""
    return _SKILLS_DIR


def _convert_github_blob_url(url: str) -> str:
    """Auto-convert GitHub blob URLs to raw.githubusercontent.com.

    ``https://github.com/user/repo/blob/main/path/to/SKILL.md``
    → ``https://raw.githubusercontent.com/user/repo/main/path/to/SKILL.md``
    """
    pattern = re.compile(
        r"^https://github\.com/([^/]+/[^/]+)/blob/(.+)$",
    )
    m = pattern.match(url)
    if m:
        return f"https://raw.githubusercontent.com/{m.group(1)}/{m.group(2)}"
    return url


def _parse_frontmatter(raw: str) -> tuple[dict, str]:
    """Parse YAML frontmatter from a SKILL.md string.

    Thin wrapper over :func:`services.skill_frontmatter.parse_frontmatter`
    (the parser shared with the runtime loader) that re-raises the neutral
    ``SkillFrontmatterError`` as the importer's user-facing
    ``SkillImportError``. Returns ``(meta_dict, body_string)``.
    """
    from poindexter.services.skill_frontmatter import (  # lazy: keeps yaml off cold paths
        SkillFrontmatterError,
        parse_frontmatter,
    )

    try:
        return parse_frontmatter(raw)
    except SkillFrontmatterError as exc:
        raise SkillImportError(str(exc)) from exc


def _validate_meta(meta: dict) -> None:
    """Validate required frontmatter fields.

    Raises ``SkillImportError`` with a human-readable message on the first
    validation failure encountered.
    """
    # Required scalar fields
    for field in ("name", "description", "license"):
        if not meta.get(field):
            raise SkillImportError(
                f"SKILL.md frontmatter is missing required field '{field}'."
            )

    name = meta["name"]
    if not _SLUG_RE.match(name):
        raise SkillImportError(
            f"SKILL.md name '{name}' is not slug-safe. "
            "Use only lowercase letters, digits, and hyphens "
            "(e.g. 'my-skill', not 'My Skill')."
        )

    # metadata.prompts
    metadata = meta.get("metadata")
    if not isinstance(metadata, dict):
        raise SkillImportError(
            "SKILL.md frontmatter must contain a 'metadata' mapping."
        )

    prompts = metadata.get("prompts")
    if not isinstance(prompts, list) or not prompts:
        raise SkillImportError(
            "SKILL.md frontmatter 'metadata.prompts' must be a non-empty list."
        )

    for i, prompt in enumerate(prompts):
        if not isinstance(prompt, dict) or not prompt.get("key"):
            raise SkillImportError(
                f"SKILL.md metadata.prompts[{i}] must be a mapping with a 'key' field."
            )


def _validate_body_sections(meta: dict, body: str) -> None:
    """Confirm every declared prompt key has a resolvable '## <key>' section.

    Runs the SAME extraction the runtime loader uses
    (:func:`services.skill_frontmatter.extract_section`), so a skill that
    imports clean is guaranteed to resolve every key it advertises. Without
    this the importer trusted frontmatter and the failure surfaced far away,
    at worker boot, as a skipped key.
    """
    from poindexter.services.skill_frontmatter import extract_section

    prompts = (meta.get("metadata") or {}).get("prompts") or []
    for prompt in prompts:
        key = prompt.get("key") if isinstance(prompt, dict) else None
        if not key:
            continue  # _validate_meta already guarantees a non-empty key
        if not extract_section(body, key):
            raise SkillImportError(
                f"SKILL.md declares prompt key '{key}' but the body has no "
                f"matching '## {key}' section with a fenced template. Add a "
                f"'## {key}' heading followed by a fenced code block."
            )


def _is_shipped(skill_file: Path) -> bool:
    return skill_file.relative_to(_skills_dir()).parts[0] in SHIPPED_PACKS


def _validate_pack(pack: str) -> None:
    if not _SLUG_RE.match(pack):
        raise SkillImportError(
            f"Pack '{pack}' is not slug-safe. Use lowercase letters, digits and hyphens."
        )
    if pack in SHIPPED_PACKS:
        raise SkillImportError(
            f"Pack '{pack}' comes with Poindexter and can't be imported into. "
            "Leave --pack out, or name your own."
        )


def _validate_keys_are_new(prompts: list) -> None:
    """Refuse a key a shipped pack defines: the last pack loaded wins, so the
    imported prompt would silently replace the pipeline's own."""
    from poindexter.services.skill_frontmatter import SkillFrontmatterError, parse_frontmatter

    shipped: set[str] = set()
    for skill_file in _skills_dir().glob("*/*/SKILL.md"):
        if not _is_shipped(skill_file):
            continue
        try:
            meta, _ = parse_frontmatter(skill_file.read_text(encoding="utf-8"))
        except SkillFrontmatterError:
            continue  # silent-ok: the prompt loader skips the same file, so it defines no key
        for prompt in (meta.get("metadata") or {}).get("prompts") or []:
            shipped.add(prompt.get("key"))
    taken = sorted({p["key"] for p in prompts} & shipped)
    if taken:
        raise SkillImportError(
            f"SKILL.md redefines prompt key(s) the pipeline uses: {', '.join(taken)}. "
            "Rename them."
        )


def _resolve_allowed_licenses(site_config: Any | None) -> list[str]:
    """Return the list of allowed SPDX identifiers.

    If ``site_config`` is ``None`` or the key is missing, falls back to the
    built-in default list.
    """
    if site_config is None:
        return _DEFAULT_ALLOWED_LICENSES

    raw = site_config.get("skill_importer_allowed_licenses", "")
    if not raw:
        return _DEFAULT_ALLOWED_LICENSES

    return [s.strip() for s in raw.split(",") if s.strip()]


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


async def import_skill(
    source: str,
    *,
    pack: str = "imported",
    pool: Any = None,
    site_config: Any = None,
    force: bool = False,
    http_client: Any = None,
) -> dict:
    """Fetch, validate, write, and catalog a SKILL.md.

    Parameters
    ----------
    source:
        URL (``https://``) or local file path.  GitHub blob URLs are
        auto-converted to raw.githubusercontent.com.
    pack:
        Skill pack subdirectory (default ``"imported"``).
    pool:
        asyncpg pool.  When provided the skill is upserted into
        ``skill_catalog``; omit for disk-only mode.
    site_config:
        ``SiteConfig`` instance used to read ``skill_importer_allowed_licenses``.
        Falls back to the built-in allow-list when ``None``.
    force:
        Overwrite an already-installed skill.  Without this flag a
        collision raises ``SkillImportError``.
    http_client:
        ``httpx.AsyncClient`` to use for URL fetches.  A temporary
        client is created (and closed) when ``None``.

    Returns
    -------
    dict with keys: ok, name, pack, path, license, prompt_count,
    installed, updated.

    Raises
    ------
    SkillImportError
        Validation failure, license rejection, or collision without ``force``.
    RuntimeError
        Network or IO failure.
    """
    _validate_pack(pack)

    # ------------------------------------------------------------------
    # Fetch raw content
    # ------------------------------------------------------------------
    if source.startswith("https://"):
        raw_bytes = await _fetch_url(source, http_client=http_client)
    else:
        raw_bytes = await _read_local(source)

    raw_str = raw_bytes.decode("utf-8", errors="replace")
    import_hash = hashlib.sha256(raw_bytes).hexdigest()

    # ------------------------------------------------------------------
    # Parse & validate
    # ------------------------------------------------------------------
    meta, body = _parse_frontmatter(raw_str)
    _validate_meta(meta)
    _validate_body_sections(meta, body)

    name: str = meta["name"]
    license_id: str = meta["license"]
    description: str = meta.get("description", "")
    prompts: list = meta["metadata"]["prompts"]
    prompt_count = len(prompts)
    _validate_keys_are_new(prompts)

    # License check
    allowed = _resolve_allowed_licenses(site_config)
    if license_id not in allowed:
        raise SkillImportError(
            f"License '{license_id}' is not in the allowed list "
            f"({', '.join(allowed)}). "
            "Add it via: poindexter settings set skill_importer_allowed_licenses "
            f"<current_list>,{license_id}"
        )

    # ------------------------------------------------------------------
    # Collision check
    # ------------------------------------------------------------------
    dest_dir = _skills_dir() / pack / name
    dest_file = dest_dir / "SKILL.md"

    # Capture presence BEFORE the write so install/update telemetry is
    # accurate — the write makes dest_file.exists() unconditionally true.
    already_installed = dest_file.exists()

    if already_installed and not force:
        raise SkillImportError(
            f"Skill '{name}' is already installed at {dest_file}. "
            "Use --force to overwrite."
        )

    # ------------------------------------------------------------------
    # Write to disk
    # ------------------------------------------------------------------
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_file.write_bytes(raw_bytes)
    logger.info("Skill '%s' written to %s", name, dest_file)

    # ------------------------------------------------------------------
    # DB catalog upsert
    # ------------------------------------------------------------------
    source_url: str | None = source if source.startswith("https://") else None

    if pool is not None:
        await _upsert_catalog(
            pool=pool,
            name=name,
            pack=pack,
            source_url=source_url,
            license_id=license_id,
            description=description,
            import_hash=import_hash,
            prompt_count=prompt_count,
        )

    return {
        "ok": True,
        "name": name,
        "pack": pack,
        "path": str(dest_file),
        "license": license_id,
        "prompt_count": prompt_count,
        "installed": not already_installed,
        "updated": already_installed,
    }


async def list_skills(*, pool: Any = None) -> list[dict]:
    """Return all skills from the DB catalog, or from a disk scan.

    When ``pool`` is ``None``, walks the ``skills/`` directory and parses
    frontmatter from each ``SKILL.md`` it finds.
    """
    if pool is not None:
        return await _list_from_db(pool)
    return _list_from_disk()


async def remove_skill(name: str, *, pool: Any = None) -> dict:
    """Delete a skill's file and catalog row.

    Returns ``{ok, name, path}``.  Raises ``SkillImportError`` when the
    skill is not installed.
    """
    # Find the skill on disk (search all packs)
    skill_file: Path | None = None
    parse_failures: list[str] = []
    for candidate in sorted(_skills_dir().rglob("SKILL.md")):
        # Parse name from frontmatter to match
        try:
            raw = candidate.read_bytes()
            meta, _ = _parse_frontmatter(raw.decode("utf-8", errors="replace"))
            if meta.get("name") == name:
                skill_file = candidate
                break
        except Exception:  # noqa: BLE001
            parse_failures.append(str(candidate))
            continue

    if parse_failures:
        # A skill living in one of these unparseable files would otherwise
        # silently report as "not installed" — one aggregate finding per
        # call (never per-file) explains why.
        from poindexter.utils.findings import emit_finding

        emit_finding(
            source="skill_importer",
            kind="skill_frontmatter_parse_failed",
            title=f"{len(parse_failures)} SKILL.md file(s) failed frontmatter parsing",
            body=(
                f"remove_skill({name!r}) scan hit unparseable frontmatter in: "
                f"{parse_failures}. If the target skill lives in one of "
                "these files, it may incorrectly report as not installed."
            ),
            dedup_key="skill_frontmatter_parse_failed",
        )

    if skill_file is None:
        raise SkillImportError(
            f"Skill '{name}' is not installed (no matching SKILL.md found)."
        )

    if _is_shipped(skill_file):
        raise SkillImportError(
            f"Skill '{name}' comes with Poindexter and the pipeline needs it. "
            "Only imported skills can be removed."
        )

    skill_dir = skill_file.parent
    skill_file.unlink()

    # Remove the parent directory if it's now empty
    try:
        skill_dir.rmdir()
    except OSError:
        pass  # not empty or already gone

    if pool is not None:
        async with pool.acquire() as conn:
            await conn.execute(
                "DELETE FROM skill_catalog WHERE name = $1",
                name,
            )

    logger.info("Skill '%s' removed from %s", name, skill_file)
    return {"ok": True, "name": name, "path": str(skill_file)}


# ---------------------------------------------------------------------------
# Private helpers — fetch
# ---------------------------------------------------------------------------


async def _fetch_url(url: str, *, http_client: Any = None) -> bytes:
    """Fetch raw bytes from a URL.

    Auto-converts GitHub blob URLs.  Creates a temporary ``httpx.AsyncClient``
    when ``http_client`` is ``None``.
    """
    import httpx  # lazy import

    url = _convert_github_blob_url(url)

    async def _get(client: httpx.AsyncClient) -> bytes:
        try:
            resp = await client.get(url, follow_redirects=True)
            resp.raise_for_status()
            return resp.content
        except httpx.HTTPStatusError as exc:
            raise RuntimeError(
                f"Failed to fetch SKILL.md from {url}: "
                f"HTTP {exc.response.status_code}"
            ) from exc
        except Exception as exc:
            raise RuntimeError(
                f"Network error fetching SKILL.md from {url}: {exc}"
            ) from exc

    if http_client is not None:
        return await _get(http_client)

    async with httpx.AsyncClient(timeout=30.0) as client:
        return await _get(client)


async def _read_local(path: str) -> bytes:
    """Read raw bytes from a local file path."""
    p = Path(path)
    if not p.exists():
        raise RuntimeError(f"Local SKILL.md not found: {path}")
    try:
        return p.read_bytes()
    except OSError as exc:
        raise RuntimeError(f"Could not read {path}: {exc}") from exc


# ---------------------------------------------------------------------------
# Private helpers — DB
# ---------------------------------------------------------------------------


async def _upsert_catalog(
    *,
    pool: Any,
    name: str,
    pack: str,
    source_url: str | None,
    license_id: str,
    description: str,
    import_hash: str,
    prompt_count: int,
) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO skill_catalog
                (name, pack, source_url, license, description,
                 import_hash, prompt_count, installed_at, updated_at)
            VALUES ($1, $2, $3, $4, $5, $6, $7, NOW(), NOW())
            ON CONFLICT (name) DO UPDATE
                SET pack         = EXCLUDED.pack,
                    source_url   = EXCLUDED.source_url,
                    license      = EXCLUDED.license,
                    description  = EXCLUDED.description,
                    import_hash  = EXCLUDED.import_hash,
                    prompt_count = EXCLUDED.prompt_count,
                    updated_at   = NOW()
            """,
            name,
            pack,
            source_url,
            license_id,
            description,
            import_hash,
            prompt_count,
        )


async def _list_from_db(pool: Any) -> list[dict]:
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT id::text, name, pack, source_url, license, description,
                   import_hash, prompt_count,
                   installed_at, updated_at
              FROM skill_catalog
             ORDER BY pack, name
            """
        )
    return [dict(r) for r in rows]


def _list_from_disk() -> list[dict]:
    """Walk skills/ and parse the frontmatter of each imported SKILL.md."""
    results = []
    for skill_file in sorted(_skills_dir().rglob("SKILL.md")):
        if _is_shipped(skill_file):
            continue
        try:
            raw = skill_file.read_bytes()
            meta, _ = _parse_frontmatter(raw.decode("utf-8", errors="replace"))
            pack = skill_file.parent.parent.name
            results.append(
                {
                    "name": meta.get("name", skill_file.parent.name),
                    "pack": pack,
                    "license": meta.get("license", ""),
                    "description": meta.get("description", ""),
                    "prompt_count": len(
                        (meta.get("metadata") or {}).get("prompts") or []
                    ),
                    "path": str(skill_file),
                    "source_url": None,
                    "import_hash": hashlib.sha256(raw).hexdigest(),
                }
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Could not parse %s: %s", skill_file, exc)
    return results
