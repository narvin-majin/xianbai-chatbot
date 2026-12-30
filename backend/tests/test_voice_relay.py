"""Offline Phase 7 tests: WebSocket auth, bidirectional relay, barge-in, GoAway, concurrency, duration."""

import pytest
from google.genai import errors as genai_errors
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.config import get_settings
from app.database.db import get_connection
from app.database.repository import (
    create_attachment,
    create_conversation,
    upsert_context_summary,
)
from app.main import create_app
from app.voice.context_builder import build_live_system_instruction
from app.voice.relay import _build_live_config, _classify_live_error
from app.voice.session_manager import voice_session_manager


def _setup_authenticated_test_client() -> TestClient:
    app = create_app(bootstrap=True)
    client = TestClient(app)
    resp = client.post(
        "/api/auth/setup",
        json={"username": "narvin", "password": "strong-voice-password-123"},
    )
    assert resp.status_code == 201
    return client


def test_websocket_rejects_unauthenticated_before_upgrade() -> None:
    app = create_app(bootstrap=True)
    client = TestClient(app)
    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect("/ws/voice?conversation_id=unauth"):
            pass
    assert exc_info.value.code == 4401


def test_live_voice_bidirectional_relay_barge_in_go_away_and_duration() -> None:
    client = _setup_authenticated_test_client()
    create_conversation(conversation_id="conv-voice", title="Voice test")

    with client.websocket_connect("/ws/voice?conversation_id=conv-voice") as ws:
        ready = ws.receive_json()
        assert ready["type"] == "ready"
        assert ready["provider"] == "mock"
        assert ready["sample_rate_in"] == 16000
        assert ready["sample_rate_out"] == 24000

        # Send text turn -> expect input_transcript, output_transcript, 24 kHz PCM bytes, turn_complete
        ws.send_json({"type": "text", "text": "Hello voice assistant"})
        seen_types: list[str] = []
        seen_audio_bytes = 0
        for _ in range(10):
            msg = ws.receive()
            if msg.get("bytes"):
                seen_audio_bytes += len(msg["bytes"])
            elif msg.get("text"):
                import json

                payload = json.loads(msg["text"])
                seen_types.append(payload["type"])
                if payload["type"] == "turn_complete":
                    break
        assert "input_transcript" in seen_types
        assert "output_transcript" in seen_types
        assert "turn_complete" in seen_types
        assert seen_audio_bytes > 0

        # Test barge-in interrupt forwarding
        ws.send_json({"type": "interrupt"})
        interrupted = ws.receive_json()
        assert interrupted["type"] == "interrupted"

        # Test GoAway session expiration signal
        ws.send_json({"type": "text", "text": "__simulate_go_away__"})
        go_away = None
        for _ in range(5):
            candidate = ws.receive_json()
            if candidate["type"] == "go_away":
                go_away = candidate
                break
        assert go_away is not None
        assert go_away["time_left"] == "30s"

        # Clean session shutdown
        ws.send_json({"type": "end"})
        ended = ws.receive_json()
        assert ended["type"] == "session_ended"
        assert ended["duration_seconds"] >= 1

    # Verify transcripts persisted to SQLite messages and duration logged in api_usage
    with get_connection() as conn:
        roles = [
            r["role"]
            for r in conn.execute(
                "SELECT role FROM messages WHERE conversation_id = 'conv-voice' ORDER BY rowid ASC"
            ).fetchall()
        ]
        usage_row = conn.execute(
            "SELECT request_type, duration_seconds FROM api_usage WHERE conversation_id = 'conv-voice' AND request_type = 'live_voice'"
        ).fetchone()
    assert "user" in roles
    assert "assistant" in roles
    assert usage_row is not None
    assert usage_row["duration_seconds"] >= 1

    # Verify /api/usage exposes live voice duration label
    usage_resp = client.get("/api/usage", params={"conversation_id": "conv-voice"})
    assert usage_resp.status_code == 200
    assert usage_resp.json()["voice_duration_seconds"] >= 1
    assert usage_resp.json()["voice_duration_label"] != "0m · Not started"


def test_single_concurrent_voice_session_per_owner() -> None:
    client = _setup_authenticated_test_client()
    # Simulate an already-active voice session for owner id=1
    assert voice_session_manager.try_acquire(1) is True
    try:
        with client.websocket_connect("/ws/voice?conversation_id=conv-second") as ws:
            err = ws.receive_json()
            assert err["type"] == "error"
            assert err["code"] == "session_busy"
    finally:
        voice_session_manager.release(1)


def test_live_context_injects_summary_and_extracted_pdf_text_only() -> None:
    create_app(bootstrap=True)
    create_conversation(conversation_id="conv-ctx-voice", title="Context voice")
    upsert_context_summary(
        conversation_id="conv-ctx-voice",
        summary="Student is revising BCNF decomposition.",
        token_count=10,
    )
    create_attachment(
        attachment_id="att-voice-pdf",
        conversation_id="conv-ctx-voice",
        filename="Unit_2.pdf",
        storage_path="pending/Unit_2.pdf",
        content_type="application/pdf",
        size_bytes=2048,
        extracted_text="Boyce-Codd Normal Form removes remaining anomalies.",
    )

    instruction = build_live_system_instruction("conv-ctx-voice")
    assert "BCNF decomposition" in instruction
    assert "Unit_2.pdf" in instruction
    assert "Boyce-Codd Normal Form" in instruction

    cfg = _build_live_config(instruction)
    assert cfg.response_modalities is not None
    assert any(str(m).endswith("AUDIO") for m in cfg.response_modalities)
    assert cfg.context_window_compression is not None
    assert cfg.context_window_compression.sliding_window is not None
    assert cfg.input_audio_transcription is not None
    assert cfg.output_audio_transcription is not None


def test_live_relay_stays_active_across_multiple_turn_complete_cycles() -> None:
    import asyncio
    import json
    from collections.abc import AsyncIterator
    from types import SimpleNamespace

    from app.database.repository import get_conversation
    from app.voice.relay import _pump_session

    class PerTurnEndingSession:
        """Mimics google-genai Live session where receive() returns after each turn_complete."""

        def __init__(self) -> None:
            self._queue: asyncio.Queue[str | None] = asyncio.Queue()
            self.receive_calls = 0

        async def send_realtime_input(self, **_kwargs) -> None:
            pass

        async def send_client_content(self, *, turns=None, **_kwargs) -> None:
            if isinstance(turns, dict):
                parts = turns.get("parts") or []
                txt = " ".join(str(p.get("text") or "") for p in parts if isinstance(p, dict)).strip()
                if txt:
                    await self._queue.put(txt)

        async def receive(self) -> AsyncIterator[SimpleNamespace]:
            self.receive_calls += 1
            text = await self._queue.get()
            if text is None:
                return
            yield SimpleNamespace(
                go_away=None,
                server_content=SimpleNamespace(
                    input_transcription=SimpleNamespace(text=text),
                    output_transcription=None,
                    model_turn=None,
                    interrupted=False,
                    turn_complete=False,
                ),
            )
            # Yield turn_complete and RETURN (just like google-genai SDK does)
            yield SimpleNamespace(
                go_away=None,
                server_content=SimpleNamespace(
                    input_transcription=None,
                    output_transcription=SimpleNamespace(text=f"Reply to {text}"),
                    model_turn=None,
                    interrupted=False,
                    turn_complete=True,
                ),
            )

        async def close(self) -> None:
            await self._queue.put(None)

    class FakeWebSocket:
        def __init__(self) -> None:
            self._in: asyncio.Queue[dict] = asyncio.Queue()
            self.sent: list[dict] = []

        async def receive(self) -> dict:
            return await self._in.get()

        async def send_json(self, payload: dict) -> None:
            self.sent.append(payload)
            if payload.get("type") == "turn_complete":
                turns_done = sum(1 for item in self.sent if item.get("type") == "turn_complete")
                if turns_done == 1:
                    await self._in.put({"text": json.dumps({"type": "text", "text": "Second question"})})
                elif turns_done == 2:
                    await self._in.put({"text": json.dumps({"type": "text", "text": "Third question"})})
                elif turns_done == 3:
                    await self._in.put({"text": json.dumps({"type": "end"})})

        async def send_bytes(self, _data: bytes) -> None:
            pass

    async def _run() -> None:
        create_app(bootstrap=True)
        create_conversation(conversation_id="conv-multi-turn-voice", title="Voice chat")
        session = PerTurnEndingSession()
        ws = FakeWebSocket()
        await ws._in.put({"text": json.dumps({"type": "text", "text": "Explain normalization briefly"})})

        await _pump_session(
            websocket=ws,  # type: ignore[arg-type]
            live_session=session,
            conversation_id="conv-multi-turn-voice",
            model_name="gemini-3.8-live",
            is_mock=False,
        )

        turns_done = [item for item in ws.sent if item.get("type") == "turn_complete"]
        assert len(turns_done) == 3
        assert session.receive_calls >= 3

        conv = get_conversation("conv-multi-turn-voice")
        assert conv is not None
        assert conv["title"] == "Explain normalization briefly"
        assert [m["role"] for m in conv["messages"]] == [
            "user",
            "assistant",
            "user",
            "assistant",
            "user",
            "assistant",
        ]

    asyncio.run(_run())


def test_live_429_error_offers_fallback_without_switching_model() -> None:
    err_429 = genai_errors.ClientError(
        429,
        {"error": {"message": "RESOURCE_EXHAUSTED: Live quota reached"}},
    )
    payload = _classify_live_error(err_429)
    assert payload["type"] == "error"
    assert payload["code"] == "rate_limited"
    assert payload["status_code"] == 429
    assert payload["offer_fallback"] is True
    assert "simple voice fallback" in payload["message"].lower()
    assert get_settings().gemini_live_model == "gemini-4-live"


def test_websocket_rejects_foreign_origin_before_upgrade() -> None:
    client = _setup_authenticated_test_client()
    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect(
            "/ws/voice?conversation_id=foreign-origin",
            headers={"Origin": "https://evil.example.com"},
        ):
            pass
    assert exc_info.value.code == 4403

    # Scheme mismatch rejected (https Origin against plain http request)
    with pytest.raises(WebSocketDisconnect) as scheme_exc:
        with client.websocket_connect(
            "/ws/voice?conversation_id=scheme-mismatch",
            headers={"Origin": "https://testserver"},
        ):
            pass
    assert scheme_exc.value.code == 4403

    # Port mismatch rejected (custom port vs default 80)
    with pytest.raises(WebSocketDisconnect) as port_exc:
        with client.websocket_connect(
            "/ws/voice?conversation_id=port-mismatch",
            headers={"Origin": "http://testserver:9999"},
        ):
            pass
    assert port_exc.value.code == 4403

    # Exact forwarded HTTPS origin (with implicit/explicit :443) is accepted
    with client.websocket_connect(
        "/ws/voice?conversation_id=valid-forwarded-origin",
        headers={
            "Origin": "https://chat.ts.net:443",
            "X-Forwarded-Proto": "https",
            "X-Forwarded-Host": "chat.ts.net",
        },
    ) as ws:
        ready = ws.receive_json()
        assert ready["type"] == "ready"
        ws.send_json({"type": "end"})


def test_websocket_rejects_incognito_voice_session() -> None:
    from app.database.repository import get_conversation

    client = _setup_authenticated_test_client()
    for qs in (
        "/ws/voice?conversation_id=conv-incog&incognito=true",
        "/ws/voice?conversation_id=incognito-abc",
    ):
        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect(qs):
                pass
        assert exc_info.value.code == 4400

    assert get_conversation("conv-incog") is None
    assert get_conversation("incognito-abc") is None


def test_live_system_instruction_includes_identity_model_owner_and_prior_text_turns() -> None:
    from app.database.repository import add_message
    from app.voice.relay import _join_transcript_chunks

    create_app(bootstrap=True)
    create_conversation(conversation_id="conv-id-voice", title="Identity test")
    add_message(
        conversation_id="conv-id-voice",
        role="user",
        content="My favorite color is teal.",
        token_count=6,
    )
    add_message(
        conversation_id="conv-id-voice",
        role="assistant",
        content="Got it, I will remember teal.",
        model="gemini-3.5-flash-lite",
        token_count=7,
    )

    instruction = build_live_system_instruction(
        "conv-id-voice",
        model_name="gemini-3.8-live",
        owner_name="Narvin",
    )
    assert "chatbot made by Narvin using the Google Gemini API" in instruction
    assert "gemini-3.8-live" in instruction
    assert "currently speaking with Narvin" in instruction
    assert "My favorite color is teal." in instruction
    assert "Got it, I will remember teal." in instruction

    assert _join_transcript_chunks(["Tell me a joke.", "Wow."]) == "Tell me a joke. Wow."
    assert _join_transcript_chunks(["Hel", "lo", " world"]) == "Hello world"


def test_voice_relay_closes_on_logout_and_expiry() -> None:
    import asyncio
    from datetime import datetime, timedelta, timezone

    from app.database.repository import get_conversation
    from app.voice.mock_live import MockLiveSession
    from app.voice.relay import _pump_session

    # (a) Logout revokes active session registered in voice_session_manager
    client = _setup_authenticated_test_client()
    me = client.get("/api/auth/me")
    assert me.status_code == 200
    with get_connection() as conn:
        session_row = conn.execute("SELECT id FROM sessions LIMIT 1").fetchone()
    assert session_row is not None
    session_id = str(session_row["id"])

    revoke_event = asyncio.Event()
    closed_reasons: list[int] = []

    class FakeCloseSocket:
        async def close(self, code: int = 1000, reason: str = "") -> None:
            closed_reasons.append(code)

    assert voice_session_manager.try_acquire(
        1,
        session_id=session_id,
        revoke_event=revoke_event,
        websocket=FakeCloseSocket(),
    )
    try:
        logout_resp = client.post("/api/auth/logout")
        assert logout_resp.status_code == 200
        assert revoke_event.is_set() is True
        assert closed_reasons == [4401]
    finally:
        voice_session_manager.release(1, session_id=session_id)

    # (b) Expired session immediately stops relay and persists ZERO transcripts
    async def _run_expired() -> None:
        create_conversation(conversation_id="conv-expired-voice", title="Voice chat")
        sent_payloads: list[dict] = []

        class FakeWS:
            async def receive(self) -> dict:
                await asyncio.sleep(5)
                return {"type": "websocket.disconnect"}

            async def send_json(self, payload: dict) -> None:
                sent_payloads.append(payload)

            async def send_bytes(self, _data: bytes) -> None:
                pass

        live = MockLiveSession()
        expired_iso = (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat()
        await _pump_session(
            websocket=FakeWS(),  # type: ignore[arg-type]
            live_session=live,
            conversation_id="conv-expired-voice",
            model_name="gemini-3.8-live",
            is_mock=True,
            expires_at=expired_iso,
            check_interval_seconds=0.05,
        )
        await live.close()
        assert any(p.get("code") == "session_expired" for p in sent_payloads)
        conv = get_conversation("conv-expired-voice")
        assert conv is not None
        assert conv["messages"] == []

    asyncio.run(_run_expired())
