"""Regression tests for real chat & Live Voice model switching and defaults."""

import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest
from httpx import AsyncClient

from app.config import Settings
from app.database.repository import create_conversation, get_conversation
from app.providers.gemini_provider import GeminiProvider
from app.voice.relay import run_live_voice_relay


class _FakeGeminiStreamClient:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.aio = SimpleNamespace(models=self)

    async def generate_content_stream(self, *, model: str, contents: Any, config: Any):
        self.calls.append({"model": model, "contents": contents, "config": config})

        async def _gen():
            yield SimpleNamespace(
                candidates=[
                    SimpleNamespace(
                        content=SimpleNamespace(
                            parts=[SimpleNamespace(text=f"Reply from {model}", function_call=None)]
                        )
                    )
                ],
                usage_metadata=SimpleNamespace(prompt_token_count=10, candidates_token_count=5),
            )

        return _gen()


@pytest.mark.asyncio
async def test_switching_chat_model_calls_gemini_and_updates_conversation(
    auth_client: AsyncClient,
) -> None:
    fake_client = _FakeGeminiStreamClient()
    fake_provider = GeminiProvider(api_key="test-key", default_model="gemini-3.5-flash-lite")
    fake_provider._client = fake_client

    conv = create_conversation(title="Switch test", model="gemini-3.5-flash-lite")
    conv_id = conv["id"]

    from app.providers.registry import get_provider

    test_app = auth_client._transport.app  # type: ignore[attr-defined]
    test_app.dependency_overrides[get_provider] = lambda: fake_provider
    try:
        res = await auth_client.post(
            "/api/chat/stream",
            json={
                "conversation_id": conv_id,
                "model": "gemma-4-31b-it",
                "messages": [{"role": "user", "content": "Who are you?"}],
            },
        )
        assert res.status_code == 200
        body_text = res.text
    finally:
        test_app.dependency_overrides.pop(get_provider, None)

    assert len(fake_client.calls) == 1, f"Unexpected SSE response: {body_text}"
    assert fake_client.calls[0]["model"] == "gemma-4-31b-it"
    assert "gemma-4-31b-it" in str(fake_client.calls[0]["config"].system_instruction)

    updated = get_conversation(conv_id)
    assert updated is not None
    assert updated["model"] == "gemma-4-31b-it"


@pytest.mark.asyncio
async def test_default_chat_model_applies_to_new_conversations(
    auth_client: AsyncClient,
) -> None:
    patch_res = await auth_client.patch(
        "/api/settings",
        json={"default_chat_model": "gemini-4-hydrogen"},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["default_chat_model"] == "gemini-4-hydrogen"

    created_res = await auth_client.post(
        "/api/conversations",
        json={"title": "Fresh chat"},
    )
    assert created_res.status_code == 201
    assert created_res.json()["model"] == "gemini-4-hydrogen"

    models_res = await auth_client.get("/api/models")
    assert models_res.status_code == 200
    assert models_res.json()["default_chat_model"] == "gemini-4-hydrogen"


@pytest.mark.asyncio
async def test_default_voice_model_connects_live_voice_to_selected_model(
    auth_client: AsyncClient,
) -> None:
    patch_res = await auth_client.patch(
        "/api/settings",
        json={"default_voice_model": "gemini-3.8-live"},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["default_voice_model"] == "gemini-3.8-live"

    captured: dict[str, Any] = {}
    sent_json: list[dict[str, Any]] = []

    class _FakeLiveSession:
        _closed = True

        async def receive(self):
            if False:
                yield None

    class _FakeWebSocket:
        async def send_json(self, payload: dict[str, Any]) -> None:
            sent_json.append(payload)

        async def send_bytes(self, data: bytes) -> None:
            pass

        async def receive(self) -> dict[str, Any]:
            await asyncio.sleep(0.01)
            return {"type": "websocket.disconnect"}

    @asynccontextmanager
    async def _fake_connect(*, model: str, config: Any):
        captured["model"] = model
        captured["config"] = config
        yield _FakeLiveSession()

    class _FakeClient:
        def __init__(self, api_key: str) -> None:
            self.aio = SimpleNamespace(live=SimpleNamespace(connect=_fake_connect))

    conv = create_conversation(title="Voice test", model="gemini-3.1-flash-lite")
    settings = Settings(
        provider_mode="gemini",
        gemini_api_key="test-key",
        gemini_live_model="gemini-4-live",
    )

    with patch("app.voice.relay.genai.Client", _FakeClient):
        await run_live_voice_relay(
            websocket=_FakeWebSocket(),  # type: ignore[arg-type]
            conversation_id=conv["id"],
            settings=settings,
        )

    assert captured["model"] == "gemini-3.8-live"
    assert "gemini-3.8-live" in str(captured["config"].system_instruction)
    ready_msgs = [m for m in sent_json if m.get("type") == "ready"]
    assert ready_msgs and ready_msgs[0]["model"] == "gemini-3.8-live"


@pytest.mark.asyncio
async def test_legacy_removed_settings_auto_migrate_to_current_defaults(
    auth_client: AsyncClient,
) -> None:
    from app.database.repository import get_setting, set_setting

    set_setting("default_chat_model", "gemini-2.5-flash-lite")
    set_setting("selected_model", "gemini-2.5-pro")
    set_setting("default_voice_model", "gemini-live-1")
    set_setting("selected_live_model", "gemini-live-duplex-1")

    res = await auth_client.get("/api/settings")
    assert res.status_code == 200
    payload = res.json()
    assert payload["default_chat_model"] == "gemini-3.1-flash-lite"
    assert payload["default_voice_model"] == "gemini-4-live"
    assert get_setting("default_chat_model") == "gemini-3.1-flash-lite"
    assert get_setting("default_voice_model") == "gemini-4-live"
