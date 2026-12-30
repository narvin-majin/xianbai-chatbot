"""Offline unit tests for GeminiProvider (mocking google-genai SDK)."""

import asyncio
import json
from types import SimpleNamespace

import pytest
from google.genai import errors as genai_errors
from httpx import ASGITransport, AsyncClient

from app.config import get_settings
from app.database.db import get_connection
from app.main import create_app
from app.providers.base import ChatMessageInput
from app.providers.gemini_provider import GeminiProvider
from app.providers.registry import get_provider


def _parse_sse(raw: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for block in raw.strip().split("\n\n"):
        event_name = "message"
        data_line = ""
        for line in block.splitlines():
            if line.startswith("event:"):
                event_name = line.removeprefix("event:").strip()
            elif line.startswith("data:"):
                data_line = line.removeprefix("data:").strip()
        if data_line:
            events.append((event_name, json.loads(data_line)))
    return events


class _FakeAsyncModels:
    def __init__(self, *, chunks=None, exc: Exception | None = None, cancel_after: int | None = None):
        self.chunks = chunks or []
        self.exc = exc
        self.cancel_after = cancel_after
        self.calls: list[dict] = []

    async def generate_content_stream(self, **kwargs):
        self.calls.append(kwargs)
        if self.exc is not None:
            raise self.exc

        async def _gen():
            for idx, chunk in enumerate(self.chunks):
                yield chunk
                if self.cancel_after is not None and idx + 1 >= self.cancel_after:
                    raise asyncio.CancelledError()

        return _gen()


class _FakeGenAIClient:
    def __init__(self, models: _FakeAsyncModels):
        self.aio = SimpleNamespace(models=models)


async def test_missing_api_key_fails_gracefully_without_crashing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PROVIDER_MODE", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    get_settings.cache_clear()
    get_provider.cache_clear()

    app = create_app(bootstrap=True)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        health = await client.get("/health")
        assert health.status_code == 200
        assert health.json()["provider_mode"] == "gemini"
        assert health.json()["provider"]["status"] == "misconfigured"
        assert health.json()["provider"]["configured"] is False

        await client.post(
            "/api/auth/setup",
            json={"username": "narvin", "password": "strong-password-123"},
        )
        models_resp = await client.get("/api/models")
        assert models_resp.status_code == 200
        assert models_resp.json()["provider_configured"] is False

        stream_resp = await client.post(
            "/api/chat/stream",
            json={
                "conversation_id": "conv-missing-key",
                "model": "gemini-3.5-flash-lite",
                "messages": [{"role": "user", "content": "Hello Gemini"}],
            },
        )
        assert stream_resp.status_code == 200
        events = _parse_sse(stream_resp.text)
        assert len(events) == 1
        assert events[0][0] == "error"
        assert events[0][1]["code"] == "missing_api_key"

        # User prompt persisted cleanly; no empty assistant message stored
        conv = await client.get("/api/conversations/conv-missing-key")
        assert len(conv.json()["messages"]) == 1
        assert conv.json()["messages"][0]["role"] == "user"


async def test_gemini_streaming_measured_usage_and_manual_model_enforcement(
    auth_client: AsyncClient,
) -> None:
    chunks = [
        SimpleNamespace(text="Hello ", usage_metadata=None),
        SimpleNamespace(
            text="from Gemini!",
            usage_metadata=SimpleNamespace(
                prompt_token_count=14,
                candidates_token_count=6,
                total_token_count=20,
            ),
        ),
    ]
    fake_models = _FakeAsyncModels(chunks=chunks)
    fake_provider = GeminiProvider(
        api_key="test-fake-key",
        default_model="gemini-3.5-flash-lite",
        client=_FakeGenAIClient(fake_models),
    )

    app = auth_client._transport.app  # type: ignore[attr-defined]
    app.dependency_overrides[get_provider] = lambda: fake_provider
    try:
        resp = await auth_client.post(
            "/api/chat/stream",
            json={
                "conversation_id": "conv-gemini-ok",
                "model": "gemini-3.8-flash",
                "messages": [{"role": "user", "content": "Say hello"}],
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 200
    assert len(fake_models.calls) == 1
    assert fake_models.calls[0]["model"] == "gemini-3.8-flash"

    events = _parse_sse(resp.text)
    names = [name for name, _ in events]
    assert names == ["meta", "token", "token", "usage", "done"]

    usage = next(data for name, data in events if name == "usage")
    assert usage["estimated"] is False
    assert usage["input_tokens"] == 14
    assert usage["output_tokens"] == 6
    assert usage["total_tokens"] == 20
    assert usage["provider_model"] == "gemini-3.8-flash"

    # Assistant message & exact api_usage row persisted in SQLite
    with get_connection() as conn:
        msg = conn.execute(
            "SELECT content, model, token_count FROM messages WHERE conversation_id = ? AND role = 'assistant'",
            ("conv-gemini-ok",),
        ).fetchone()
        usage_row = conn.execute(
            "SELECT model, input_tokens, output_tokens, request_type, estimated FROM api_usage WHERE conversation_id = ?",
            ("conv-gemini-ok",),
        ).fetchone()
    assert msg["content"] == "Hello from Gemini!"
    assert msg["model"] == "gemini-3.8-flash"
    assert msg["token_count"] == 6
    assert usage_row["model"] == "gemini-3.8-flash"
    assert usage_row["input_tokens"] == 14
    assert usage_row["output_tokens"] == 6
    assert usage_row["request_type"] == "chat"
    assert usage_row["estimated"] == 0


async def test_gemini_429_rate_limit_does_not_auto_switch_models(
    auth_client: AsyncClient,
) -> None:
    err_429 = genai_errors.ClientError(
        429,
        {"error": {"message": "RESOURCE_EXHAUSTED: Quota exceeded for gemini-4-hydrogen"}},
    )
    fake_models = _FakeAsyncModels(exc=err_429)
    fake_provider = GeminiProvider(
        api_key="test-fake-key",
        default_model="gemini-3.5-flash-lite",
        client=_FakeGenAIClient(fake_models),
    )

    app = auth_client._transport.app  # type: ignore[attr-defined]
    app.dependency_overrides[get_provider] = lambda: fake_provider
    try:
        resp = await auth_client.post(
            "/api/chat/stream",
            json={
                "conversation_id": "conv-429",
                "model": "gemini-4-hydrogen",
                "messages": [{"role": "user", "content": "Deep analysis please"}],
            },
        )
    finally:
        app.dependency_overrides.clear()

    # Must attempt ONLY the requested model once — NEVER auto-switch!
    assert len(fake_models.calls) == 1
    assert fake_models.calls[0]["model"] == "gemini-4-hydrogen"

    events = _parse_sse(resp.text)
    err_event = next(data for name, data in events if name == "error")
    assert err_event["code"] == "rate_limited"
    assert err_event["status_code"] == 429
    assert err_event["retryable"] is True
    assert "not changed automatically" in err_event["message"].lower()

    # User prompt preserved; no bogus assistant reply saved
    conv = await auth_client.get("/api/conversations/conv-429")
    assert len(conv.json()["messages"]) == 1
    assert conv.json()["messages"][0]["content"] == "Deep analysis please"


async def test_gemini_invalid_key_redacts_secret_and_network_error() -> None:
    secret = "AIzaSyFakeSecretKeyValue1234567890"
    auth_err = genai_errors.ClientError(
        401,
        {"error": {"message": f"API_KEY_INVALID for key {secret}"}},
    )
    provider = GeminiProvider(
        api_key=secret,
        client=_FakeGenAIClient(_FakeAsyncModels(exc=auth_err)),
    )
    events = [
        e
        async for e in provider.stream_chat(
            messages=[ChatMessageInput(role="user", content="Hi")],
            model="gemini-3.5-flash-lite",
            conversation_id="conv-key",
        )
    ]
    err = next(e.data for e in events if e.event == "error")
    assert err["code"] == "invalid_api_key"
    assert secret not in json.dumps(err)

    net_provider = GeminiProvider(
        api_key="ok-key",
        client=_FakeGenAIClient(_FakeAsyncModels(exc=ConnectionError("DNS failure"))),
    )
    net_events = [
        e
        async for e in net_provider.stream_chat(
            messages=[ChatMessageInput(role="user", content="Hi")],
            model="gemini-3.5-flash-lite",
            conversation_id="conv-net",
        )
    ]
    net_err = next(e.data for e in net_events if e.event == "error")
    assert net_err["code"] == "network_error"
    assert net_err["retryable"] is True


async def test_stop_cancellation_persists_partial_response(
    auth_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from starlette.requests import Request as StarletteRequest

    chunks = [
        SimpleNamespace(text="First partial chunk. ", usage_metadata=None),
        SimpleNamespace(text="Second chunk should stop.", usage_metadata=None),
    ]
    fake_models = _FakeAsyncModels(chunks=chunks)
    fake_provider = GeminiProvider(
        api_key="test-fake-key",
        client=_FakeGenAIClient(fake_models),
    )

    checks = 0

    async def _mock_is_disconnected(self) -> bool:
        nonlocal checks
        checks += 1
        # Allow meta + first token chunk through, then simulate user clicking Stop
        return checks >= 3

    monkeypatch.setattr(StarletteRequest, "is_disconnected", _mock_is_disconnected)

    app = auth_client._transport.app  # type: ignore[attr-defined]
    app.dependency_overrides[get_provider] = lambda: fake_provider
    try:
        resp = await auth_client.post(
            "/api/chat/stream",
            json={
                "conversation_id": "conv-partial",
                "model": "gemini-3.5-flash-lite",
                "messages": [{"role": "user", "content": "Write a long essay"}],
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 200
    with get_connection() as conn:
        msg = conn.execute(
            "SELECT content, role FROM messages WHERE conversation_id = ? AND role = 'assistant'",
            ("conv-partial",),
        ).fetchone()
        usage_row = conn.execute(
            "SELECT request_type, estimated FROM api_usage WHERE conversation_id = ?",
            ("conv-partial",),
        ).fetchone()
    assert msg is not None
    assert msg["content"] == "First partial chunk. "
    assert usage_row["request_type"] == "chat_partial"
    assert usage_row["estimated"] == 1


def test_invalid_provider_mode_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROVIDER_MODE", "unsupported_vendor")
    get_settings.cache_clear()
    get_provider.cache_clear()
    with pytest.raises(RuntimeError, match="Unsupported PROVIDER_MODE"):
        get_provider()


async def test_stream_chat_loads_full_sqlite_history_for_summarise_chat(
    auth_client: AsyncClient,
) -> None:
    from app.database.repository import add_message, create_conversation

    create_conversation(conversation_id="conv-mem", title="Memory chat", model="gemini-3.5-flash-lite")
    add_message(
        conversation_id="conv-mem",
        role="user",
        content="What is ACID in DBMS?",
        timestamp="2026-12-25T10:00:00+00:00",
    )
    add_message(
        conversation_id="conv-mem",
        role="assistant",
        content="ACID stands for Atomicity, Consistency, Isolation, Durability.",
        model="gemini-3.5-flash-lite",
        timestamp="2026-12-25T10:00:05+00:00",
    )

    fake_models = _FakeAsyncModels(
        chunks=[SimpleNamespace(text="We discussed ACID properties in DBMS.", usage_metadata=None)]
    )
    fake_provider = GeminiProvider(
        api_key="test-fake-key",
        client=_FakeGenAIClient(fake_models),
    )

    app = auth_client._transport.app  # type: ignore[attr-defined]
    app.dependency_overrides[get_provider] = lambda: fake_provider
    try:
        # Client sends ONLY the latest message — backend MUST load full SQLite history!
        resp = await auth_client.post(
            "/api/chat/stream",
            json={
                "conversation_id": "conv-mem",
                "model": "gemini-3.5-flash-lite",
                "messages": [{"role": "user", "content": "summarise this chat"}],
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 200
    assert len(fake_models.calls) == 1
    sent_contents = fake_models.calls[0]["contents"]
    assert [(c.role, c.parts[0].text) for c in sent_contents] == [
        ("user", "What is ACID in DBMS?"),
        ("model", "ACID stands for Atomicity, Consistency, Isolation, Durability."),
        ("user", "summarise this chat"),
    ]
    sys_instruction = str(fake_models.calls[0]["config"].system_instruction)
    assert "full conversation history" in sys_instruction
    assert "summarize 'this chat'" in sys_instruction


async def test_gemini_dynamic_identity_and_incognito_omits_owner_name(
    auth_client: AsyncClient,
) -> None:
    fake_models = _FakeAsyncModels(
        chunks=[SimpleNamespace(text="I am a chatbot made by Narvin.", usage_metadata=None)]
    )
    fake_provider = GeminiProvider(
        api_key="test-fake-key",
        client=_FakeGenAIClient(fake_models),
    )

    # Personal non-incognito call with gemini-3.8-flash includes dynamic model + owner name
    _ = [
        e
        async for e in fake_provider.stream_chat(
            messages=[ChatMessageInput(role="user", content="Who made you?")],
            model="gemini-3.8-flash",
            conversation_id="conv-id-text",
            incognito=False,
        )
    ]
    personal_sys = str(fake_models.calls[-1]["config"].system_instruction)
    assert "chatbot made by Narvin using the Google Gemini API" in personal_sys
    assert "gemini-3.8-flash" in personal_sys
    assert "currently speaking with narvin" in personal_sys

    # Incognito call with gemini-4-hydrogen updates model name and omits personal owner name
    _ = [
        e
        async for e in fake_provider.stream_chat(
            messages=[ChatMessageInput(role="user", content="Who made you?")],
            model="gemini-4-hydrogen",
            conversation_id="conv-id-incog",
            incognito=True,
        )
    ]
    incog_sys = str(fake_models.calls[-1]["config"].system_instruction)
    assert "gemini-4-hydrogen" in incog_sys
    assert "currently speaking with" not in incog_sys
