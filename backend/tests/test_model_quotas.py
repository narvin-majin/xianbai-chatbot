"""Tests for per-model Pacific-Time daily RPD quotas, 429 exhaustion, and Gemma fallback."""

from datetime import datetime, timezone
from types import SimpleNamespace

from google.genai import errors as genai_errors
from httpx import AsyncClient

from app.database.db import init_database
from app.providers.base import ChatMessageInput
from app.providers.gemini_provider import GeminiProvider
from app.quota.model_quotas import (
    get_current_pt_date,
    get_model_quota_status,
    mark_model_exhausted,
    record_model_request,
    set_model_daily_used,
)


def test_pacific_time_rollover_resets_per_model_counter() -> None:
    init_database()
    # June 15, 2026 06:59:59 UTC is June 14, 2026 23:59:59 PDT
    before_midnight = datetime(2026, 6, 15, 6, 59, 59, tzinfo=timezone.utc)
    # One second later is June 15, 2026 00:00:00 PDT
    after_midnight = datetime(2026, 6, 15, 7, 0, 0, tzinfo=timezone.utc)

    assert get_current_pt_date(before_midnight) == "2026-06-14"
    assert get_current_pt_date(after_midnight) == "2026-06-15"

    record_model_request("gemini-3.5-flash-lite", now_utc=before_midnight)
    record_model_request("gemini-3.5-flash-lite", now_utc=before_midnight)
    mark_model_exhausted("gemini-3.5-flash-lite", now_utc=before_midnight)

    day_one = get_model_quota_status("gemini-3.5-flash-lite", now_utc=before_midnight)
    assert day_one["used_today"] == 2
    assert day_one["daily_limit"] == 500
    assert day_one["remaining_today"] == 498
    assert day_one["exhausted"] is True

    # After midnight PT, counter resets cleanly to 0 and exhaustion clears
    day_two = get_model_quota_status("gemini-3.5-flash-lite", now_utc=after_midnight)
    assert day_two["used_today"] == 0
    assert day_two["remaining_today"] == 500
    assert day_two["exhausted"] is False


async def test_models_endpoint_returns_live_quotas_and_settings_overrides(
    auth_client: AsyncClient,
) -> None:
    record_model_request("gemini-3.8-flash")
    record_model_request("gemini-3.8-flash")

    resp = await auth_client.get("/api/models")
    assert resp.status_code == 200
    payload = resp.json()
    assert "selected_live_model" in payload

    by_id = {m["id"]: m for m in payload["models"]}
    assert by_id["gemini-3.5-flash-lite"]["daily_limit"] == 500
    assert by_id["gemini-3.5-flash-lite"]["category"] == "chat"
    assert by_id["gemma-4-31b-it"]["daily_limit"] == 14400
    assert by_id["gemini-3.8-flash"]["used_today"] == 2
    assert by_id["gemini-3.8-flash"]["remaining_today"] == 18
    assert by_id["gemini-4-live"]["category"] == "live"
    assert by_id["gemini-4-live"]["daily_limit"] is None
    assert by_id["gemini-4-live"]["remaining_today"] is None
    assert by_id["gemini-3.8-live"]["daily_limit"] is None
    assert by_id["gemini-3.8-flash"]["resets_at_pt"]

    # Override limit (0 => Unlimited), sync used count, and switch Live model
    patch = await auth_client.patch(
        "/api/settings",
        json={
            "selected_live_model": "gemini-4-live",
            "model_daily_limits": {"gemini-3.8-flash": 0, "gemini-3.8-live": 40},
            "model_daily_used_sync": {"gemini-3.5-flash-lite": 17},
        },
    )
    assert patch.status_code == 200
    assert patch.json()["selected_live_model"] == "gemini-4-live"

    refreshed = {m["id"]: m for m in (await auth_client.get("/api/models")).json()["models"]}
    assert refreshed["gemini-3.8-flash"]["daily_limit"] is None
    assert refreshed["gemini-3.8-live"]["daily_limit"] == 40
    assert refreshed["gemini-3.5-flash-lite"]["used_today"] == 17
    assert refreshed["gemini-3.5-flash-lite"]["remaining_today"] == 483


def test_429_marks_exhausted_and_manual_sync_recovers() -> None:
    init_database()
    mark_model_exhausted("gemini-3.8-flash")
    status = get_model_quota_status("gemini-3.8-flash")
    assert status["exhausted"] is True

    recovered = set_model_daily_used("gemini-3.8-flash", 5)
    assert recovered["used_today"] == 5
    assert recovered["exhausted"] is False
    assert recovered["remaining_today"] == 15


async def test_gemma_falls_back_when_system_instruction_rejected() -> None:
    calls: list[dict] = []

    class _FakeGemmaModels:
        async def generate_content_stream(self, **kwargs):
            calls.append(kwargs)
            if len(calls) == 1:
                raise genai_errors.ClientError(
                    400,
                    {"error": {"message": "Developer instruction is not enabled for models/gemma-4-31b-it"}},
                )

            async def _gen():
                yield SimpleNamespace(text="I am a chatbot made by Narvin.", usage_metadata=None)

            return _gen()

    provider = GeminiProvider(
        api_key="fake-key",
        client=SimpleNamespace(aio=SimpleNamespace(models=_FakeGemmaModels())),
    )
    events = [
        e
        async for e in provider.stream_chat(
            messages=[ChatMessageInput(role="user", content="Who made you?")],
            model="gemma-4-31b-it",
            conversation_id="conv-gemma",
        )
    ]

    assert len(calls) == 2
    # Second call drops system_instruction and prepends identity to first user message
    assert getattr(calls[1]["config"], "system_instruction", None) is None
    first_text = calls[1]["contents"][0].parts[0].text
    assert "chatbot made by Narvin" in first_text
    assert "gemma-4-31b-it" in first_text
    assert any(e.event == "token" and "Narvin" in e.data["delta"] for e in events)
