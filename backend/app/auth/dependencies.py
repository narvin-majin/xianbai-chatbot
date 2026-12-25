"""FastAPI HTTP and WebSocket authentication dependencies."""

from typing import Any

from fastapi import HTTPException, Request, WebSocket, status

from app.auth.security import hash_session_token
from app.config import get_settings
from app.database.repository import get_active_session_owner


def resolve_session_owner_from_token(raw_token: str | None) -> dict[str, Any] | None:
    """Resolve an active owner record from a raw session cookie token."""
    if not raw_token:
        return None
    token_hash = hash_session_token(raw_token)
    return get_active_session_owner(token_hash)


async def get_current_owner(request: Request) -> dict[str, Any]:
    """Require a valid HttpOnly owner session cookie for HTTP endpoints."""
    settings = get_settings()
    raw_token = request.cookies.get(settings.session_cookie_name)
    owner = resolve_session_owner_from_token(raw_token)
    if owner is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )
    return owner


async def authenticate_websocket(websocket: WebSocket) -> dict[str, Any] | None:
    """Validate owner session cookie for WebSocket connections (used in Phase 7)."""
    settings = get_settings()
    raw_token = websocket.cookies.get(settings.session_cookie_name)
    return resolve_session_owner_from_token(raw_token)
