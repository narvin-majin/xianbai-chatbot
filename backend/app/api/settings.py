"""Owner preferences and configurable local quota limits persisted in SQLite."""

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.auth.dependencies import get_current_owner
from app.config import Settings, get_settings
from app.database.repository import set_setting
from app.providers.base import ProviderAdapter
from app.providers.registry import get_provider
from app.quota.model_quotas import (
    SETTING_DEFAULT_CHAT_MODEL,
    SETTING_SELECTED_LIVE_MODEL,
    get_default_chat_model,
    get_model_daily_limit_overrides,
    get_selected_live_model,
    list_live_model_ids,
    save_model_daily_limit_overrides,
    set_model_daily_used,
)
from app.quota.service import (
    SETTING_CONTEXT_LIMIT,
    SETTING_MODEL_LIMITS,
    SETTING_RPD_LIMIT,
    SETTING_RPM_LIMIT,
    SETTING_TPM_LIMIT,
    get_effective_limits,
)

router = APIRouter(prefix="/api", tags=["settings"])

SETTING_DEFAULT_VOICE_MODEL = "default_voice_model"


class SettingsUpdateRequest(BaseModel):
    """Supported mutable owner preferences and local quota ceilings."""

    selected_model: str | None = Field(default=None, max_length=128)
    default_chat_model: str | None = Field(default=None, max_length=128)
    selected_live_model: str | None = Field(default=None, max_length=128)
    default_voice_model: str | None = Field(default=None, max_length=128)
    rpm_limit: int | None = Field(default=None, ge=0, le=100_000)
    tpm_limit: int | None = Field(default=None, ge=0, le=100_000_000)
    daily_request_limit: int | None = Field(default=None, ge=0, le=1_000_000)
    context_token_limit: int | None = Field(default=None, ge=0, le=10_000_000)
    model_limits: dict[str, dict[str, int | None]] | None = None
    model_daily_limits: dict[str, int | None] | None = None
    model_daily_used_sync: dict[str, int] | None = None


def _build_settings_response(settings: Settings) -> dict[str, Any]:
    limits = get_effective_limits(settings=settings)
    default_chat = get_default_chat_model(settings)
    default_voice = get_selected_live_model(settings)
    return {
        "selected_model": default_chat,
        "default_chat_model": default_chat,
        "selected_live_model": default_voice,
        "default_voice_model": default_voice,
        "manual_selection_only": True,
        "provider_mode": settings.provider_mode,
        "rpm_limit": limits["global"]["rpm_limit"],
        "tpm_limit": limits["global"]["tpm_limit"],
        "daily_request_limit": limits["global"]["daily_request_limit"],
        "context_token_limit": limits["global"]["context_limit"],
        "model_limits": limits["model_limits"],
        "model_daily_limits": get_model_daily_limit_overrides(),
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

    requested_chat_model: str | None = None
    if "default_chat_model" in fields_set and body.default_chat_model is not None:
        requested_chat_model = body.default_chat_model
    elif "selected_model" in fields_set and body.selected_model is not None:
        requested_chat_model = body.selected_model

    if requested_chat_model is not None:
        try:
            provider.validate_model(requested_chat_model)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc
        set_setting(SETTING_DEFAULT_CHAT_MODEL, requested_chat_model)
        set_setting("selected_model", requested_chat_model)

    requested_voice_model: str | None = None
    if "default_voice_model" in fields_set and body.default_voice_model is not None:
        requested_voice_model = body.default_voice_model
    elif "selected_live_model" in fields_set and body.selected_live_model is not None:
        requested_voice_model = body.selected_live_model

    if requested_voice_model is not None:
        live_ids = list_live_model_ids()
        if requested_voice_model not in live_ids:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Unsupported Live Voice model '{requested_voice_model}'. "
                    f"Supported: {', '.join(sorted(live_ids))}"
                ),
            )
        set_setting(SETTING_DEFAULT_VOICE_MODEL, requested_voice_model)
        set_setting(SETTING_SELECTED_LIVE_MODEL, requested_voice_model)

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
    if "model_daily_limits" in fields_set and body.model_daily_limits is not None:
        save_model_daily_limit_overrides(body.model_daily_limits)
    if "model_daily_used_sync" in fields_set and body.model_daily_used_sync is not None:
        for model_id, used_val in body.model_daily_used_sync.items():
            if used_val is not None:
                set_model_daily_used(model_id, max(0, int(used_val)))

    return _build_settings_response(settings)
