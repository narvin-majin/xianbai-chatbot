"""Model catalog endpoints with live per-model daily quota tracking."""

from typing import Any

from fastapi import APIRouter, Depends

from app.auth.dependencies import get_current_owner
from app.config import Settings, get_settings
from app.providers.base import ModelInfo, ProviderAdapter
from app.providers.registry import get_provider
from app.quota.model_quotas import (
    build_live_model_dicts,
    enrich_model_dict,
    get_default_chat_model,
    get_model_daily_limit_overrides,
    get_selected_live_model,
)

router = APIRouter(prefix="/api", tags=["models"])


@router.get("/models")
async def list_models(
    _owner: dict[str, Any] = Depends(get_current_owner),
    settings: Settings = Depends(get_settings),
    provider: ProviderAdapter = Depends(get_provider),
) -> dict[str, object]:
    """Return supported chat & Live Voice models enriched with Pacific-Time RPD quota."""
    models: list[ModelInfo] = provider.list_models()
    provider_status = await provider.health_check()
    overrides = get_model_daily_limit_overrides()
    default_chat_model = get_default_chat_model(settings)
    selected_live_model = get_selected_live_model(settings)

    enriched_chat = [
        enrich_model_dict(
            {
                **model.model_dump(),
                "is_default": model.id == default_chat_model,
            },
            overrides=overrides,
        )
        for model in models
    ]
    enriched_live = build_live_model_dicts(
        provider_mode=settings.provider_mode,
        selected_live_model=selected_live_model,
        context_limit=settings.context_token_limit,
        overrides=overrides,
    )

    return {
        "default_model": default_chat_model,
        "default_chat_model": default_chat_model,
        "selected_live_model": selected_live_model,
        "default_voice_model": selected_live_model,
        "manual_selection_only": True,
        "provider_mode": settings.provider_mode,
        "provider_configured": provider_status.get("configured", True),
        "provider_error": provider_status.get("error"),
        "models": [*enriched_chat, *enriched_live],
    }
