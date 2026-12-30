"""
Settings Management API Routes

Provides endpoints for managing application settings.

Endpoints:
- GET    /api/settings              - List all settings
- GET    /api/settings/{setting_id} - Get specific setting details
- POST   /api/settings              - Create new setting
- PUT    /api/settings/{setting_id} - Update existing setting
"""

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Path, Query, status

from middleware.api_token_auth import verify_api_token
from poindexter.schemas.settings_schemas import (
    SettingCreate,
    SettingDataTypeEnum,
    SettingEnvironmentEnum,
    SettingListResponse,
    SettingResponse,
    SettingUpdate,
)
from poindexter.services.database_service import DatabaseService
from poindexter.services.logger_config import get_logger
from poindexter.services.settings_categories import CATEGORY_IDS
from poindexter.services.site_config import SiteConfig
from poindexter.utils.route_utils import get_database_dependency, get_site_config_dependency

logger = get_logger(__name__)

_SECRET_MASK = "********"


def _setting_attr(setting: Any, attr: str, default: Any = None) -> Any:
    """Safely get attribute from a setting (Pydantic model or dict).

    Timestamps read through here (`created_at` / `updated_at`) are passed to
    `SettingResponse` as-is, including `None`. Do NOT reintroduce an
    `or datetime.now(timezone.utc)` fallback: those fields are how an operator
    distinguishes a deliberate override from stale seed drift, and stamping the
    current time makes every row read as "just changed".

    That fallback used to fire on every single call, because the DB-layer model
    this receives was missing the `updated_at` field entirely and Pydantic
    dropped the real value (poindexter#954). The field is declared now, so a
    `None` here means the column really is NULL — report it as `null`.

    More generally: `default` is a fallback for a column that exists and is
    NULL, never a stand-in for a column that does not exist. When the attribute
    is absent from the model entirely, `default` doesn't fall back to anything —
    it manufactures the value on 100% of responses, and nothing distinguishes
    that from real data downstream. `created_by_id=_setting_attr(setting,
    "created_by_id", 1)` reported a hardcoded user ID 1 as the author of every
    setting for exactly this reason (poindexter#955). Before passing a non-None
    `default`, confirm the attribute is one `admin_db._APP_SETTINGS_COLUMNS`
    actually selects and the DB-layer model actually declares.
    """
    if isinstance(setting, dict):
        return setting.get(attr, default)
    return getattr(setting, attr, default)


def _lifecycle_metadata(setting: Any) -> dict[str, Any]:
    """The #756 lifecycle columns, as SettingResponse kwargs (poindexter#956).

    One helper rather than four kwargs repeated across the four construction
    sites — the fabricated-authorship bug (#955) survived as long as it did
    partly because the same wrong kwarg was copy-pasted into all four, so
    fixing three of them would have looked done.

    `owner` names the module that READS the key (`cost_guard`,
    `multi_model_qa`), not whoever set it — it is not the authorship field
    `created_by_id` pretended to be.

    Only `deprecated` takes a non-None default, and legitimately: it is
    `NOT NULL DEFAULT false` in the DDL, so `False` is the column's real value
    rather than an invention. The other three are nullable columns, sparsely
    populated, and report `null` when unset — see `_setting_attr`'s docstring
    for why that distinction is the whole ballgame.
    """
    return {
        "owner": _setting_attr(setting, "owner"),
        "value_type": _setting_attr(setting, "value_type"),
        "deprecated": bool(_setting_attr(setting, "deprecated", False)),
        "superseded_by": _setting_attr(setting, "superseded_by"),
    }


def _effective_environment(setting: Any) -> str:
    """Normalized environment for a setting row.

    `app_settings` carries no environment column, so rows default to the same
    PRODUCTION the response serializer renders — filter and output must agree.
    """
    raw = _setting_attr(setting, "environment", SettingEnvironmentEnum.PRODUCTION)
    return str(getattr(raw, "value", raw) or "").strip().lower()


def _apply_list_filters(
    settings: list[Any],
    *,
    search: str | None,
    environment: SettingEnvironmentEnum | None,
    tags: str | None,
) -> list[Any]:
    """Apply the list_settings query filters in-process.

    `get_all_settings` filters only by category at the SQL layer (its 60s TTL
    cache is keyed per category — keying it per search string would fragment
    it); search/environment/tags narrow the cached list here, BEFORE
    pagination, so `total` is the filtered count. Until 2026-07 these params
    were declared but never applied, so needle-in-haystack console lookups
    (?search=voice_agent_public_join_url&limit=10) got page 1 of the full
    alphabetical list and missed the key entirely.

    Semantics:
    - search: case-insensitive substring over key and description.
    - environment: exact match on the row's effective environment; the "all"
      value matches every row from either side (filter or row).
    - tags: comma-separated, case-insensitive; a row must carry every
      requested tag.
    """
    needle = (search or "").strip().lower()
    if needle:
        settings = [
            s
            for s in settings
            if needle in str(_setting_attr(s, "key", "") or "").lower()
            or needle in str(_setting_attr(s, "description", "") or "").lower()
        ]

    if environment is not None and environment != SettingEnvironmentEnum.ALL:
        wanted = {environment.value, SettingEnvironmentEnum.ALL.value}
        settings = [s for s in settings if _effective_environment(s) in wanted]

    requested_tags = {t.strip().lower() for t in (tags or "").split(",") if t.strip()}
    if requested_tags:
        settings = [
            s
            for s in settings
            if requested_tags
            <= {str(t).strip().lower() for t in (_setting_attr(s, "tags", []) or [])}
        ]

    return settings


# Create router
router = APIRouter(
    prefix="/api/settings",
    tags=["settings"],
    # Operator surface — auth enforced on every route (poindexter#752 item 2).
    dependencies=[Depends(verify_api_token)],
)


# ============================================================================
# API Endpoints
# ============================================================================


@router.get(
    "",
    response_model=SettingListResponse,
    status_code=status.HTTP_200_OK,
    summary="List all settings",
    responses={
        200: {"description": "List of settings filtered by user role"},
        401: {"description": "Unauthorized - invalid or missing token"},
        403: {"description": "Forbidden - insufficient permissions"},
    },
)
async def list_settings(
    # Accept raw strings — categories are the canonical taxonomy in
    # services.settings_categories (pipeline, quality, models, content,
    # identity, etc.). Filtering is free-form so a caller can also probe
    # legacy/pre-reconcile values; create-time validation against
    # CATEGORY_IDS is what enforces the taxonomy on writes.
    category: str | None = Query(None, description="Filter by category"),
    environment: SettingEnvironmentEnum | None = Query(
        None, description="Filter by environment"
    ),
    tags: str | None = Query(None, description="Comma-separated tag filter"),
    search: str | None = Query(None, description="Search in key and description"),
    page: int = Query(
        1,
        ge=1,
        deprecated=True,
        description="Page number (1-indexed) — legacy alias, superseded by offset/limit (#635).",
    ),
    per_page: int = Query(
        20,
        ge=1,
        le=100,
        deprecated=True,
        description="Items per page — legacy alias, superseded by offset/limit (#635).",
    ),
    offset: int | None = Query(
        None, ge=0, description="Result offset — canonical across the API; overrides page/per_page (#635)."
    ),
    limit: int | None = Query(
        None, ge=1, le=100, description="Max results — canonical across the API; overrides page/per_page (#635)."
    ),
    token: str = Depends(verify_api_token),
    db_service: DatabaseService = Depends(get_database_dependency),
):
    """List settings with optional category/search/environment/tags filtering and pagination."""
    try:
        # Get all active settings from database (optionally filtered by category)
        all_settings = await db_service.get_all_settings(
            category=category if category else None
        )

        # Narrow by search/environment/tags before pagination so `total`
        # reflects the filtered count and small-limit lookups can't miss.
        all_settings = _apply_list_filters(
            all_settings, search=search, environment=environment, tags=tags
        )

        # Apply pagination. offset/limit are the canonical API params (#635);
        # when supplied they take precedence over the legacy page/per_page.
        total = len(all_settings)
        if offset is not None or limit is not None:
            eff_limit = limit if limit is not None else per_page
            eff_offset = offset if offset is not None else 0
        else:
            eff_limit = per_page
            eff_offset = (page - 1) * per_page

        # Slice for pagination
        paginated_items = all_settings[eff_offset : eff_offset + eff_limit]

        # Convert to SettingResponse objects. Secret values (and encrypted
        # ciphertext) are masked — they must never round-trip through the
        # read API (#642).
        items = []
        for idx, setting in enumerate(paginated_items):
            raw_value = _setting_attr(setting, "value", "") or ""
            is_secret = bool(_setting_attr(setting, "is_secret", False)) or str(
                raw_value
            ).startswith("enc:")
            value = _SECRET_MASK if is_secret else raw_value
            value_preview = _SECRET_MASK if is_secret else raw_value[:50]
            items.append(
                SettingResponse(
                    id=_setting_attr(setting, "id") or idx,
                    key=_setting_attr(setting, "key", ""),
                    value=value,
                    data_type=_setting_attr(setting, "data_type", SettingDataTypeEnum.STRING),
                    category=_setting_attr(setting, "category", "general"),
                    environment=_setting_attr(
                        setting, "environment", SettingEnvironmentEnum.PRODUCTION
                    ),
                    description=_setting_attr(setting, "description", ""),
                    is_encrypted=_setting_attr(setting, "is_encrypted", False),
                    is_read_only=_setting_attr(setting, "is_read_only", False),
                    tags=_setting_attr(setting, "tags", []),
                    created_at=_setting_attr(setting, "created_at"),
                    updated_at=_setting_attr(setting, "updated_at"),
                    value_preview=value_preview,
                    **_lifecycle_metadata(setting),
                )
            )

        return SettingListResponse(items=items, total=total, limit=eff_limit, offset=eff_offset)
    except Exception as exc:
        logger.error("[list_settings] Failed to retrieve settings", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to retrieve settings") from exc


@router.get(
    "/{setting_id}",
    response_model=SettingResponse,
    status_code=status.HTTP_200_OK,
    summary="Get specific setting",
    responses={
        200: {"description": "Setting details"},
        401: {"description": "Unauthorized - invalid or missing token"},
        403: {"description": "Forbidden - insufficient permissions"},
        404: {"description": "Setting not found"},
    },
)
async def get_setting(
    setting_id: str = Path(..., description="Setting ID or key name"),
    token: str = Depends(verify_api_token),
    db_service: DatabaseService = Depends(get_database_dependency),
):
    """Get details of a specific setting by ID or key name."""
    try:
        # Try to get setting from database by key
        setting = await db_service.get_setting(setting_id)

        if not setting:
            raise HTTPException(status_code=404, detail=f"Setting '{setting_id}' not found")

        # Convert database result to SettingResponse
        return SettingResponse(
            id=_setting_attr(setting, "id") or 1,
            key=_setting_attr(setting, "key", setting_id),
            value=_setting_attr(setting, "value", ""),
            data_type=_setting_attr(setting, "data_type", SettingDataTypeEnum.STRING),
            category=_setting_attr(setting, "category", "general"),
            environment=_setting_attr(setting, "environment", SettingEnvironmentEnum.PRODUCTION),
            description=_setting_attr(setting, "description", ""),
            is_encrypted=_setting_attr(setting, "is_encrypted", False),
            is_read_only=_setting_attr(setting, "is_read_only", False),
            tags=_setting_attr(setting, "tags", []),
            created_at=_setting_attr(setting, "created_at"),
            updated_at=_setting_attr(setting, "updated_at"),
            value_preview=(_setting_attr(setting, "value", "") or "")[:50],
            **_lifecycle_metadata(setting),
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("[get_setting] Failed to retrieve setting", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to retrieve setting") from exc


@router.post(
    "",
    response_model=SettingResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create new setting",
    responses={
        201: {"description": "Setting created successfully"},
        400: {"description": "Invalid request body"},
        401: {"description": "Unauthorized - invalid or missing token"},
        403: {"description": "Forbidden - admin only"},
        409: {"description": "Setting key already exists"},
    },
)
async def create_setting(
    setting_data: SettingCreate,
    token: str = Depends(verify_api_token),
    db_service: DatabaseService = Depends(get_database_dependency),
):
    """Create a new setting. Key must be unique."""
    try:
        # Validate key is provided
        if not setting_data.key:
            raise HTTPException(status_code=400, detail="Setting key is required")

        # Reject a non-canonical category up front. When category is omitted,
        # admin_db.set_setting defers to resolve_category(key) so the row still
        # lands in the right bucket — only an explicit off-taxonomy value is a
        # client error worth a 400.
        if setting_data.category and setting_data.category not in CATEGORY_IDS:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Unknown category '{setting_data.category}'. "
                    f"Valid categories: {', '.join(sorted(CATEGORY_IDS))}"
                ),
            )

        # Check if setting already exists
        existing = await db_service.setting_exists(setting_data.key)
        if existing:
            raise HTTPException(
                status_code=409, detail=f"Setting key '{setting_data.key}' already exists"
            )

        # Create setting in database. category may be None here — admin_db
        # resolves it deterministically from the key via resolve_category().
        success = await db_service.set_setting(
            key=setting_data.key,
            value=setting_data.value or "default",
            category=setting_data.category,
            display_name=setting_data.key,
            description=setting_data.description or f"Setting: {setting_data.key}",
        )

        if not success:
            raise HTTPException(status_code=500, detail="Failed to create setting")

        # Fetch created setting
        created_setting = await db_service.get_setting(setting_data.key)

        return SettingResponse(
            id=_setting_attr(created_setting, "id") or 1,
            key=_setting_attr(created_setting, "key", setting_data.key),
            value=_setting_attr(created_setting, "value", ""),
            data_type=setting_data.data_type or SettingDataTypeEnum.STRING,
            # Echo the category the DB actually stored — admin_db resolved it
            # from the key when the request omitted one.
            category=_setting_attr(created_setting, "category", "general"),
            environment=setting_data.environment or SettingEnvironmentEnum.PRODUCTION,
            description=_setting_attr(created_setting, "description", ""),
            is_encrypted=False,
            is_read_only=False,
            tags=setting_data.tags or [],
            created_at=_setting_attr(created_setting, "created_at"),
            updated_at=_setting_attr(created_setting, "updated_at"),
            value_preview=(_setting_attr(created_setting, "value", "") or "")[:50],
            **_lifecycle_metadata(created_setting),
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("[settings_routes] Failed to create setting", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to create setting") from exc


@router.put(
    "/{setting_id}",
    response_model=SettingResponse,
    status_code=status.HTTP_200_OK,
    summary="Update existing setting",
    responses={
        200: {"description": "Setting updated successfully"},
        400: {"description": "Invalid request body"},
        401: {"description": "Unauthorized - invalid or missing token"},
        403: {"description": "Forbidden - insufficient permissions or read-only setting"},
        404: {"description": "Setting not found"},
    },
)
async def update_setting(
    setting_id: str = Path(..., description="Setting key name"),
    update_data: SettingUpdate = Body(...),
    token: str = Depends(verify_api_token),
    db_service: DatabaseService = Depends(get_database_dependency),
):
    """
    Update an existing setting (admin/editor).

    **Path Parameters:**
    - `setting_id`: Key name of the setting to update
    """
    try:
        # Check if setting exists
        existing = await db_service.get_setting(setting_id)
        if not existing:
            raise HTTPException(status_code=404, detail=f"Setting '{setting_id}' not found")

        # None means "not in the request" and keeps the stored value; "" is the
        # unset sentinel and is written. `existing` can't supply a kept value:
        # it holds the mask for a secret, and writing that back destroyed the
        # secret when only its description was edited.
        if (
            update_data.value == _SECRET_MASK
            and _setting_attr(existing, "value", "") == _SECRET_MASK
        ):
            raise HTTPException(
                status_code=400,
                detail=f"'{_SECRET_MASK}' is how a secret is displayed, not a value for it",
            )
        new_description = (
            update_data.description
            if update_data.description is not None
            else _setting_attr(existing, "description", "")
        )
        existing_category = _setting_attr(existing, "category")
        existing_category_str = (
            existing_category.value if hasattr(existing_category, "value") else existing_category
        )
        existing_display_name = _setting_attr(existing, "display_name") or _setting_attr(
            existing, "key", setting_id
        )

        success = await db_service.set_setting(
            key=setting_id,
            value=update_data.value,
            category=existing_category_str,
            display_name=existing_display_name,
            description=new_description,
        )

        if not success:
            raise HTTPException(status_code=500, detail="Failed to update setting")

        # Fetch updated setting
        updated = await db_service.get_setting(setting_id)

        return SettingResponse(
            id=_setting_attr(updated, "id") or 1,
            key=_setting_attr(updated, "key", setting_id),
            value=_setting_attr(updated, "value", ""),
            data_type=_setting_attr(updated, "data_type", SettingDataTypeEnum.STRING),
            category=_setting_attr(updated, "category", "general"),
            environment=_setting_attr(updated, "environment", SettingEnvironmentEnum.PRODUCTION),
            description=_setting_attr(updated, "description", ""),
            is_encrypted=_setting_attr(updated, "is_encrypted", False),
            is_read_only=_setting_attr(updated, "is_read_only", False),
            tags=_setting_attr(updated, "tags", []),
            created_at=_setting_attr(updated, "created_at"),
            updated_at=_setting_attr(updated, "updated_at"),
            value_preview=(_setting_attr(updated, "value", "") or "")[:50],
            **_lifecycle_metadata(updated),
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("[settings_routes] Failed to update setting", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to update setting") from exc


@router.post(
    "/{setting_id}/activate",
    status_code=status.HTTP_200_OK,
    summary="Toggle is_active on a setting (soft delete / re-enable)",
    responses={
        200: {"description": "Activation state updated"},
        401: {"description": "Unauthorized"},
        403: {"description": "Forbidden"},
        404: {"description": "Setting not found"},
    },
)
async def toggle_setting_active(
    setting_id: str = Path(..., description="Setting key name"),
    active: bool = Body(..., embed=True, description="New is_active value"),
    token: str = Depends(verify_api_token),
    db_service: DatabaseService = Depends(get_database_dependency),
):
    """Enable or disable a setting without rewriting its value.

    Added for Gitea #192 / Matt 2026-04-12 soft-delete + fallback testing
    work. Flips the `is_active` flag via `admin_db.set_setting_active`,
    which also invalidates the worker's 60s settings cache so the next
    `get_setting` call reflects the change immediately.

    Body:
        {"active": true}  → re-enable
        {"active": false} → soft-delete
    """
    if db_service.admin is None:
        raise HTTPException(status_code=503, detail="Admin database not available")
    try:
        updated = await db_service.admin.set_setting_active(setting_id, active)
        if not updated:
            raise HTTPException(
                status_code=404, detail=f"Setting '{setting_id}' not found"
            )
        return {
            "key": setting_id,
            "is_active": active,
            "message": f"Setting {'enabled' if active else 'disabled'}",
        }
    except HTTPException:
        raise
    except Exception as exc:
        logger.error(
            "[settings_routes] Failed to toggle setting_id=%s active=%s",
            setting_id, active, exc_info=True,
        )
        raise HTTPException(
            status_code=500, detail="Failed to toggle setting"
        ) from exc


@router.post(
    "/reload",
    summary="Force-reload the in-memory site_config cache from the DB",
    responses={
        200: {"description": "Reload succeeded; returns the new row count."},
        500: {"description": "Reload failed — see logs for the underlying error."},
    },
)
async def reload_site_config(
    token: str = Depends(verify_api_token),  # noqa: ARG001 — token auth decorator
    db_service: DatabaseService = Depends(get_database_dependency),
    site_config: SiteConfig = Depends(get_site_config_dependency),
):
    """Refresh the in-memory site_config snapshot from `app_settings`.

    Fixes the class of bugs filed as internal tracker: any UPDATE to `app_settings`
    (via this route's own PUT endpoints, a SQL client, or the OpenClaw admin
    UI) is invisible to the running worker until either a container restart
    or this endpoint fires. The 60s periodic reload job (services/jobs/
    reload_site_config.py) covers the background case; this endpoint exists
    so interactive UIs can call it immediately after Save for a sub-second
    turnaround.
    """
    try:
        count = await site_config.reload(db_service.pool)
        logger.info("[settings_routes] site_config reloaded: %d keys", count)
        return {
            "reloaded": True,
            "keys_loaded": count,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    except Exception as exc:
        logger.exception("[settings_routes] site_config reload failed")
        raise HTTPException(
            status_code=500, detail="site_config reload failed"
        ) from exc
