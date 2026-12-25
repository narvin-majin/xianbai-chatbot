"""Owner preferences and configurable local quota limits persisted in SQLite."""

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.auth.dependencies import get_current_owner
from app.config import Settings, get_settings
from app.database.repository import list_settings, set_setting
from app.providers.base import ProviderAdapter
from app.providers.registry import get_provider
from app.quota.service import (
    SETTING_CONTEXT_LIMIT,
    SETTING_MODEL_LIMITS,
    SETTING_RPD_LIMIT,
    SETTING_RPM_LIMIT,
    SETTING_TPM_LIMIT,
    get_effective_limits,
)

router = APIRouter(prefix="/api", tags=["settings"])


class SettingsUpdateRequest(BaseModel):
    """Supported mutable owner preferences and local quota ceilings."""

    selected_model: str | None = Field(default=None, max_length=128)
    rpm_limit: int | None = Field(default=None, ge=0, le=100_000)
    tpm_limit: int | None = Field(default=None, ge=0, le=100_000_000)
    daily_request_limit: int | None = Field(default=None, ge=0, le=1_000_000)
    context_token_limit: int | None = Field(default=None, ge=0, le=10_000_000)
    model_limits: dict[str, dict[str, int | None]] | None = None


def _build_settings_response(settings: Settings) -> dict[str, Any]:
    stored = list_settings()
    limits = get_effective_limits(settings=settings)
    return {
        "selected_model": stored.get("selected_model", settings.default_model),
        "manual_selection_only": True,
        "provider_mode": settings.provider_mode,
        "rpm_limit": limits["global"]["rpm_limit"],
        "tpm_limit": limits["global"]["tpm_limit"],
        "daily_request_limit": limits["global"]["daily_request_limit"],
        "context_token_limit": limits["global"]["context_limit"],
        "model_limits": limits["model_limits"],
    }


@router.get("/settings")
async def read_settings(
    _owner: dict[str, Any] = Depends(get_current_owner),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Return persisted owner preferences and effective local quota ceilings."""
    return _build_settings_response(settings)


@router.patch("/settings")
async def update_settings(
    body: SettingsUpdateRequest,
    _owner: dict[str, Any] = Depends(get_current_owner),
    settings: Settings = Depends(get_settings),
    provider: ProviderAdapter = Depends(get_provider),
) -> dict[str, Any]:
    """Persist owner preferences and local quota ceilings (0 = unconfigured)."""
    fields_set = body.model_fields_set

    if "selected_model" in fields_set and body.selected_model is not None:
        try:
            provider.validate_model(body.selected_model)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc
        set_setting("selected_model", body.selected_model)

    if "rpm_limit" in fields_set:
        set_setting(SETTING_RPM_LIMIT, "" if body.rpm_limit in (None, 0) else str(body.rpm_limit))
    if "tpm_limit" in fields_set:
        set_setting(SETTING_TPM_LIMIT, "" if body.tpm_limit in (None, 0) else str(body.tpm_limit))
    if "daily_request_limit" in fields_set:
        set_setting(
            SETTING_RPD_LIMIT,
            "" if body.daily_request_limit in (None, 0) else str(body.daily_request_limit),
        )
    if "context_token_limit" in fields_set:
        set_setting(
            SETTING_CONTEXT_LIMIT,
            "" if body.context_token_limit in (None, 0) else str(body.context_token_limit),
        )
    if "model_limits" in fields_set and body.model_limits is not None:
        set_setting(SETTING_MODEL_LIMITS, json.dumps(body.model_limits))

    return _build_settings_response(settings)
