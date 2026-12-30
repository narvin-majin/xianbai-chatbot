"""Bidirectional WebSocket relay between browser client and Gemini Live / MockLiveSession."""

import asyncio
import json
import math
import re
import time
from datetime import datetime, timezone
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect
from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.config import Settings
from app.database.repository import (
    add_message,
    get_conversation,
    is_session_active,
    record_api_usage_event,
    update_conversation,
)
from app.voice.context_builder import build_live_system_instruction
from app.voice.mock_live import MockLiveSession
from app.quota.model_quotas import (
    get_selected_live_model,
    mark_model_exhausted,
    record_model_request,
)


def _join_transcript_chunks(chunks: list[str]) -> str:
    """Join streaming transcription deltas with clean spacing around sentence boundaries."""
    raw = "".join(chunks).strip()
    if not raw:
        return ""
    spaced = re.sub(r"([.!?])([A-Za-z0-9\"'])", r"\1 \2", raw)
    return re.sub(r"[ \t]{2,}", " ", spaced).strip()


def _parse_iso_utc(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _classify_live_error(exc: Exception) -> dict[str, Any]:
    msg = str(exc).strip() or "Gemini Live session error."
    lower = msg.lower()
    code = getattr(exc, "code", None)

    if code == 429 or "resource_exhausted" in lower or "quota" in lower or "rate limit" in lower:
        return {
            "type": "error",
            "code": "rate_limited",
            "status_code": 429,
            "offer_fallback": True,
            "message": (
                "Gemini Live quota exhausted (HTTP 429). You can continue with Simple Voice "
                "Fallback or text chat — your selected text model was not changed."
            ),
        }

    if code in (401, 403) or "api_key_invalid" in lower or "permission_denied" in lower:
        return {
            "type": "error",
            "code": "invalid_api_key",
            "status_code": code or 401,
            "offer_fallback": True,
            "message": (
                "Gemini Live authentication failed. Verify GEMINI_API_KEY in .env "
                "or use Simple Voice Fallback."
            ),
        }

    return {
        "type": "error",
        "code": "live_unavailable",
        "status_code": code or 503,
        "offer_fallback": True,
        "message": f"Gemini Live session unavailable: {msg[:240]}",
    }


def _build_live_config(system_instruction: str) -> types.LiveConnectConfig:
    """Create LiveConnectConfig with context window compression and audio transcription."""
    return types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        system_instruction=system_instruction,
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
        context_window_compression=types.ContextWindowCompressionConfig(
            sliding_window=types.SlidingWindow()
        ),
    )


async def _send_json_safe(websocket: WebSocket, payload: dict[str, Any]) -> None:
    try:
        await websocket.send_json(payload)
    except Exception:
        pass


async def _send_bytes_safe(websocket: WebSocket, data: bytes) -> None:
    try:
        await websocket.send_bytes(data)
    except Exception:
        pass


async def _pump_session(
    *,
    websocket: WebSocket,
    live_session: Any,
    conversation_id: str,
    model_name: str,
    is_mock: bool,
    session_id: str | None = None,
    expires_at: str | None = None,
    revoke_event: asyncio.Event | None = None,
    check_interval_seconds: float = 1.0,
) -> tuple[int, int]:
    """Forward audio/control bidirectionally and persist completed voice transcripts."""
    input_chars = 0
    output_chars = 0
    user_transcript_buf: list[str] = []
    assistant_transcript_buf: list[str] = []
    session_invalidated = False
    expires_dt = _parse_iso_utc(expires_at)

    def _check_session_valid() -> str | None:
        if revoke_event is not None and revoke_event.is_set():
            return "session_revoked"
        if expires_dt is not None and datetime.now(timezone.utc) >= expires_dt:
            return "session_expired"
        if session_id is not None and not is_session_active(session_id):
            return "session_revoked"
        return None

    def _auto_title_if_default(user_text: str) -> None:
        clean = " ".join(user_text.split()).strip()
        if not clean:
            return
        conv = get_conversation(conversation_id)
        if conv is None:
            return
        current_title = str(conv.get("title") or "").strip().lower()
        if current_title in {"new chat", "voice chat", "voice conversation"}:
            title = clean[:48].rstrip()
            if len(clean) > 48:
                title = f"{title.rsplit(' ', 1)[0] or title}..."
            update_conversation(conversation_id, title=title)

    def _flush_user_transcript() -> None:
        nonlocal input_chars
        if session_invalidated:
            user_transcript_buf.clear()
            return
        text = _join_transcript_chunks(user_transcript_buf)
        user_transcript_buf.clear()
        if text:
            input_chars += len(text)
            add_message(
                conversation_id=conversation_id,
                role="user",
                content=text,
                token_count=max(1, math.ceil(len(text) / 4)),
            )
            _auto_title_if_default(text)

    def _flush_assistant_transcript() -> None:
        nonlocal output_chars
        if session_invalidated:
            assistant_transcript_buf.clear()
            return
        text = _join_transcript_chunks(assistant_transcript_buf)
        assistant_transcript_buf.clear()
        if text:
            output_chars += len(text)
            add_message(
                conversation_id=conversation_id,
                role="assistant",
                content=text,
                model=model_name,
                token_count=max(1, math.ceil(len(text) / 4)),
            )

    async def session_guard() -> None:
        nonlocal session_invalidated
        if session_id is None and expires_dt is None and revoke_event is None:
            await asyncio.Event().wait()
            return

        while True:
            reason = _check_session_valid()
            if reason is not None:
                session_invalidated = True
                user_transcript_buf.clear()
                assistant_transcript_buf.clear()
                await _send_json_safe(
                    websocket,
                    {
                        "type": "error",
                        "code": reason,
                        "status_code": 401,
                        "offer_fallback": False,
                        "message": (
                            "Your session expired. Sign in again to continue Live voice."
                            if reason == "session_expired"
                            else "Your session was signed out. Live voice closed."
                        ),
                    },
                )
                return

            if revoke_event is not None:
                try:
                    await asyncio.wait_for(revoke_event.wait(), timeout=check_interval_seconds)
                except asyncio.TimeoutError:
                    continue
            else:
                await asyncio.sleep(check_interval_seconds)

    async def client_to_live() -> None:
        while True:
            message = await websocket.receive()
            if message.get("type") == "websocket.disconnect":
                break

            if session_invalidated or _check_session_valid() is not None:
                break

            raw_bytes = message.get("bytes")
            if raw_bytes:
                await live_session.send_realtime_input(
                    audio=types.Blob(data=raw_bytes, mime_type="audio/pcm;rate=16000")
                )
                continue

            raw_text = message.get("text")
            if not raw_text:
                continue
            try:
                cmd = json.loads(raw_text)
            except ValueError:
                continue

            cmd_type = str(cmd.get("type") or "")
            if cmd_type == "end":
                break
            elif cmd_type == "interrupt":
                if is_mock and isinstance(live_session, MockLiveSession):
                    await live_session.trigger_interrupt()
                else:
                    await live_session.send_client_content(turn_complete=False)
                await _send_json_safe(websocket, {"type": "interrupted"})
            elif cmd_type == "text":
                text_val = str(cmd.get("text") or "").strip()
                if text_val:
                    await live_session.send_client_content(
                        turns={"role": "user", "parts": [{"text": text_val}]},
                        turn_complete=True,
                    )
            elif cmd_type == "audio_end":
                await live_session.send_client_content(turn_complete=True)

    async def live_to_client() -> None:
        # In google-genai, session.receive() returns after each turn_complete.
        # Loop continuously so multi-turn Live conversations stay open until
        # client disconnect, explicit stop, session close, or fatal error.
        while True:
            got_message = False
            async for server_msg in live_session.receive():
                if session_invalidated or _check_session_valid() is not None:
                    return
                got_message = True
                go_away = getattr(server_msg, "go_away", None)
                if go_away is not None:
                    time_left = str(getattr(go_away, "time_left", None) or "")
                    await _send_json_safe(
                        websocket,
                        {
                            "type": "go_away",
                            "time_left": time_left,
                            "message": (
                                f"Voice session expiring soon ({time_left or 'shortly'}). "
                                "Reconnect to continue without losing your conversation."
                            ),
                        },
                    )

                sc = getattr(server_msg, "server_content", None)
                if sc is None:
                    continue

                in_tx = getattr(sc, "input_transcription", None)
                if in_tx is not None and getattr(in_tx, "text", None):
                    delta = str(in_tx.text)
                    user_transcript_buf.append(delta)
                    await _send_json_safe(
                        websocket,
                        {"type": "input_transcript", "text": delta},
                    )

                out_tx = getattr(sc, "output_transcription", None)
                if out_tx is not None and getattr(out_tx, "text", None):
                    delta = str(out_tx.text)
                    assistant_transcript_buf.append(delta)
                    await _send_json_safe(
                        websocket,
                        {"type": "output_transcript", "text": delta},
                    )

                model_turn = getattr(sc, "model_turn", None)
                if model_turn is not None:
                    for part in getattr(model_turn, "parts", None) or []:
                        inline = getattr(part, "inline_data", None)
                        data = getattr(inline, "data", None) if inline is not None else None
                        if isinstance(data, (bytes, bytearray)):
                            await _send_bytes_safe(websocket, bytes(data))

                if getattr(sc, "interrupted", False):
                    _flush_assistant_transcript()
                    await _send_json_safe(websocket, {"type": "interrupted"})

                if getattr(sc, "turn_complete", False):
                    _flush_user_transcript()
                    _flush_assistant_transcript()
                    await _send_json_safe(websocket, {"type": "turn_complete"})

            if getattr(live_session, "_closed", False) or not got_message:
                break

    client_task = asyncio.create_task(client_to_live())
    live_task = asyncio.create_task(live_to_client())
    guard_task = asyncio.create_task(session_guard())
    try:
        done, pending = await asyncio.wait(
            {client_task, live_task, guard_task},
            return_when=asyncio.FIRST_COMPLETED,
        )
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        for task in done:
            exc = task.exception()
            if exc is not None and not isinstance(exc, (WebSocketDisconnect, asyncio.CancelledError)):
                raise exc
    finally:
        if session_invalidated or _check_session_valid() is not None:
            session_invalidated = True
            user_transcript_buf.clear()
            assistant_transcript_buf.clear()
        else:
            _flush_user_transcript()
            _flush_assistant_transcript()

    return (
        max(0, math.ceil(input_chars / 4)) if input_chars else 0,
        max(0, math.ceil(output_chars / 4)) if output_chars else 0,
    )


async def run_live_voice_relay(
    *,
    websocket: WebSocket,
    conversation_id: str,
    settings: Settings,
    mock_session_override: Any | None = None,
    session_id: str | None = None,
    expires_at: str | None = None,
    revoke_event: asyncio.Event | None = None,
) -> None:
    """Open Gemini Live (or MockLiveSession), relay bidirectionally, and record duration."""
    started_at = time.monotonic()
    mode = settings.provider_mode.strip().lower()
    live_model = get_selected_live_model(settings)
    system_instruction = build_live_system_instruction(
        conversation_id,
        model_name=live_model,
    )
    in_tokens = 0
    out_tokens = 0
    is_mock = mode == "mock" or mock_session_override is not None

    try:
        if mock_session_override is not None:
            record_model_request(live_model)
            await _send_json_safe(
                websocket,
                {
                    "type": "ready",
                    "provider": "mock",
                    "model": live_model,
                    "sample_rate_in": 16000,
                    "sample_rate_out": 24000,
                },
            )
            try:
                in_tokens, out_tokens = await _pump_session(
                    websocket=websocket,
                    live_session=mock_session_override,
                    conversation_id=conversation_id,
                    model_name=live_model,
                    is_mock=True,
                    session_id=session_id,
                    expires_at=expires_at,
                    revoke_event=revoke_event,
                )
            finally:
                await mock_session_override.close()
        elif is_mock:
            session = MockLiveSession(
                system_instruction=system_instruction,
                model=live_model,
            )
            record_model_request(live_model)
            await _send_json_safe(
                websocket,
                {
                    "type": "ready",
                    "provider": "mock",
                    "model": live_model,
                    "sample_rate_in": 16000,
                    "sample_rate_out": 24000,
                },
            )
            try:
                in_tokens, out_tokens = await _pump_session(
                    websocket=websocket,
                    live_session=session,
                    conversation_id=conversation_id,
                    model_name=live_model,
                    is_mock=True,
                    session_id=session_id,
                    expires_at=expires_at,
                    revoke_event=revoke_event,
                )
            finally:
                await session.close()
        else:
            if not settings.gemini_api_key.strip():
                await _send_json_safe(
                    websocket,
                    {
                        "type": "error",
                        "code": "missing_api_key",
                        "status_code": 503,
                        "offer_fallback": True,
                        "message": (
                            "GEMINI_API_KEY is not set. Add it to .env for Gemini Live voice, "
                            "or continue with Simple Voice Fallback."
                        ),
                    },
                )
                return

            client = genai.Client(api_key=settings.gemini_api_key.strip())
            config = _build_live_config(system_instruction)
            async with client.aio.live.connect(model=live_model, config=config) as session:
                record_model_request(live_model)
                await _send_json_safe(
                    websocket,
                    {
                        "type": "ready",
                        "provider": "gemini",
                        "model": live_model,
                        "sample_rate_in": 16000,
                        "sample_rate_out": 24000,
                    },
                )
                in_tokens, out_tokens = await _pump_session(
                    websocket=websocket,
                    live_session=session,
                    conversation_id=conversation_id,
                    model_name=live_model,
                    is_mock=False,
                    session_id=session_id,
                    expires_at=expires_at,
                    revoke_event=revoke_event,
                )
    except WebSocketDisconnect:
        pass
    except (genai_errors.APIError, Exception) as exc:
        err_payload = _classify_live_error(exc)
        if err_payload.get("status_code") == 429 or err_payload.get("code") == "rate_limited":
            err_payload["model_quota"] = mark_model_exhausted(live_model)
        await _send_json_safe(websocket, err_payload)
    finally:
        elapsed = max(1, int(round(time.monotonic() - started_at)))
        record_api_usage_event(
            conversation_id=conversation_id,
            model=live_model,
            input_tokens=in_tokens,
            output_tokens=out_tokens,
            request_type="live_voice",
            estimated=True,
            duration_seconds=elapsed,
        )
        await _send_json_safe(
            websocket,
            {
                "type": "session_ended",
                "duration_seconds": elapsed,
            },
        )
