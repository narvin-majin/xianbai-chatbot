"""Authenticated WebSocket endpoint for Gemini Live bidirectional voice."""

import asyncio
from urllib.parse import urlsplit

from fastapi import APIRouter, WebSocket

from app.auth.dependencies import authenticate_websocket
from app.config import get_settings
from app.database.repository import create_conversation, get_conversation
from app.quota.model_quotas import get_default_chat_model
from app.voice.relay import run_live_voice_relay
from app.voice.session_manager import voice_session_manager

router = APIRouter(tags=["voice"])


def _default_port_for_scheme(scheme: str) -> int | None:
    if scheme == "https":
        return 443
    if scheme == "http":
        return 80
    return None


def _normalize_host(raw_host: str, *, scheme: str) -> tuple[str, int | None]:
    """Extract lowercase hostname and effective port (defaulting 80/443 by scheme)."""
    cleaned = raw_host.split(",")[0].strip().lower()
    if not cleaned:
        return "", None
    parsed = urlsplit(f"//{cleaned}")
    hostname = (parsed.hostname or "").lower()
    port = parsed.port if parsed.port is not None else _default_port_for_scheme(scheme)
    return hostname, port


def is_same_origin_websocket(websocket: WebSocket) -> bool:
    """Require an exact (scheme, host, port) match when WebSocket Origin is present."""
    origin = (websocket.headers.get("origin") or "").strip()
    if not origin:
        # Non-browser clients / local test harnesses omit Origin
        return True

    parsed_origin = urlsplit(origin)
    origin_scheme = parsed_origin.scheme.lower()
    if origin_scheme not in {"http", "https"} or not parsed_origin.hostname:
        return False
    origin_host = parsed_origin.hostname.lower()
    origin_port = (
        parsed_origin.port
        if parsed_origin.port is not None
        else _default_port_for_scheme(origin_scheme)
    )

    # Determine expected request scheme from X-Forwarded-Proto (or WS scheme fallback)
    forwarded_proto = (websocket.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    if forwarded_proto in {"http", "https"}:
        expected_scheme = forwarded_proto
    elif websocket.url.scheme == "wss":
        expected_scheme = "https"
    else:
        expected_scheme = "http"

    request_host_header = (
        websocket.headers.get("x-forwarded-host")
        or websocket.headers.get("host")
        or ""
    )
    expected_host, expected_port = _normalize_host(request_host_header, scheme=expected_scheme)
    if not expected_host:
        return False

    return (origin_scheme, origin_host, origin_port) == (
        expected_scheme,
        expected_host,
        expected_port,
    )


def _is_incognito_request(websocket: WebSocket) -> bool:
    raw_flag = (websocket.query_params.get("incognito") or "").strip().lower()
    if raw_flag in {"1", "true", "yes"}:
        return True
    conv_id = (websocket.query_params.get("conversation_id") or "").strip().lower()
    return conv_id.startswith("incognito")


@router.websocket("/ws/voice")
async def voice_websocket(websocket: WebSocket) -> None:
    """Validate Origin, Incognito policy, & auth BEFORE upgrading; enforce 1 session/owner."""
    if not is_same_origin_websocket(websocket):
        await websocket.close(code=4403, reason="Forbidden origin")
        return

    owner = await authenticate_websocket(websocket)
    if owner is None:
        # Reject before accept() so unauthenticated clients can never upgrade
        await websocket.close(code=4401, reason="Authentication required")
        return

    if _is_incognito_request(websocket):
        await websocket.close(code=4400, reason="Live voice is disabled in Incognito mode")
        return

    owner_id = int(owner["id"])
    session_id = str(owner.get("session_id") or "")
    expires_at = str(owner.get("expires_at") or "")
    revoke_event = asyncio.Event()

    if not voice_session_manager.try_acquire(
        owner_id,
        session_id=session_id or None,
        revoke_event=revoke_event,
        websocket=websocket,
    ):
        await websocket.accept()
        await websocket.send_json(
            {
                "type": "error",
                "code": "session_busy",
                "status_code": 409,
                "offer_fallback": False,
                "message": "Another Live voice session is already active. Close it before starting a new one.",
            }
        )
        await websocket.close(code=4409, reason="Voice session already active")
        return

    settings = get_settings()
    conversation_id = (websocket.query_params.get("conversation_id") or "").strip() or "voice-session"
    if get_conversation(conversation_id) is None:
        create_conversation(
            conversation_id=conversation_id,
            title="Voice chat",
            model=get_default_chat_model(settings),
        )

    await websocket.accept()
    try:
        await run_live_voice_relay(
            websocket=websocket,
            conversation_id=conversation_id,
            settings=settings,
            session_id=session_id or None,
            expires_at=expires_at or None,
            revoke_event=revoke_event,
        )
    finally:
        voice_session_manager.release(owner_id, session_id=session_id or None)
        try:
            await websocket.close()
        except Exception:
            pass
