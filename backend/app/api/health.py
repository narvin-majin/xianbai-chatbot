"""Health check endpoints."""

from fastapi import APIRouter, Depends

from app.config import Settings, get_settings
from app.providers.base import ProviderAdapter
from app.providers.registry import get_provider

router = APIRouter(tags=["health"])


@router.get("/health")
@router.get("/api/health")
async def health_check(
    settings: Settings = Depends(get_settings),
    provider: ProviderAdapter = Depends(get_provider),
) -> dict:
    """Return service and active provider health metadata."""
    provider_status = await provider.health_check()
    return {
        "status": "ok",
        "app": settings.app_name,
        "version": settings.app_version,
        "provider_mode": settings.provider_mode,
        "default_model": settings.default_model,
        "provider": provider_status,
    }
