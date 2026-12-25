"""Model catalog endpoints (manual selection only)."""

from typing import Any

from fastapi import APIRouter, Depends

from app.auth.dependencies import get_current_owner
from app.config import Settings, get_settings
from app.providers.base import ModelInfo, ProviderAdapter
from app.providers.registry import get_provider

router = APIRouter(prefix="/api", tags=["models"])


@router.get("/models")
async def list_models(
    _owner: dict[str, Any] = Depends(get_current_owner),
    settings: Settings = Depends(get_settings),
    provider: ProviderAdapter = Depends(get_provider),
) -> dict[str, object]:
    """Return supported models for manual selection."""
    models: list[ModelInfo] = provider.list_models()
    provider_status = await provider.health_check()
    return {
        "default_model": settings.default_model,
        "manual_selection_only": True,
        "provider_mode": settings.provider_mode,
        "provider_configured": provider_status.get("configured", True),
        "provider_error": provider_status.get("error"),
        "models": [model.model_dump() for model in models],
    }
