"""Real SQLite-backed usage and quota summary endpoints."""

from typing import Any

from fastapi import APIRouter, Depends, Query

from app.auth.dependencies import get_current_owner
from app.config import Settings, get_settings
from app.quota.service import get_usage_summary as compute_usage_summary

router = APIRouter(prefix="/api", tags=["usage"])


@router.get("/usage")
async def get_usage_summary(
    conversation_id: str | None = Query(default=None, max_length=128),
    model: str | None = Query(default=None, max_length=128),
    _owner: dict[str, Any] = Depends(get_current_owner),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Return live quota metrics aggregated from SQLite `api_usage` and `messages`."""
    return compute_usage_summary(
        conversation_id=conversation_id,
        model=model,
        settings=settings,
    )
