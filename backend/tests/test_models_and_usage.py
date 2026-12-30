"""Tests for /api/models, real SQLite /api/usage, and /api/conversations."""

from httpx import AsyncClient


async def test_models_endpoint_manual_selection(auth_client: AsyncClient) -> None:
    response = await auth_client.get("/api/models")
    assert response.status_code == 200
    payload = response.json()
    assert payload["default_model"] == "gemini-3.1-flash-lite"
    assert payload["default_chat_model"] == "gemini-3.1-flash-lite"
    assert payload["default_voice_model"] == "gemini-4-live"
    assert payload["manual_selection_only"] is True

    chat_ids = [m["id"] for m in payload["models"] if m.get("category") != "live"]
    live_ids = [m["id"] for m in payload["models"] if m.get("category") == "live"]
    assert chat_ids == [
        "gemini-3.1-flash-lite",
        "gemini-3.5-flash-lite",
        "gemma-4-31b-it",
        "gemma-4-26b-a4b-it",
        "gemini-4-hydrogen",
        "gemini-helium",
        "gemini-3.8-flash",
        "gemini-3.6-flash",
        "gemini-3-flash-preview",
    ]
    assert live_ids == [
        "gemini-4-live",
        "gemini-3.8-live",
        "gemini-3.8-live-extended-thinking",
        "gemini-3.1-flash-live-preview",
    ]
    all_ids = [*chat_ids, *live_ids]
    assert "gemini-2.5-flash" not in all_ids
    assert "gemini-2.5-flash-lite" not in all_ids
    assert "gemini-2.5-pro" not in all_ids
    assert "gemini-live-1" not in all_ids
    assert "gemini-live-duplex-1" not in all_ids

    default_entry = next(m for m in payload["models"] if m["id"] == payload["default_model"])
    assert default_entry["label"] == "Gemini 3.1 Flash-Lite"
    assert default_entry["is_default"] is True
    assert default_entry["supports_live_voice"] is False


async def test_usage_endpoint_reads_real_sqlite_data(auth_client: AsyncClient) -> None:
    response = await auth_client.get(
        "/api/usage",
        params={"conversation_id": "conv-dbms-revision", "model": "gemini-3.5-flash-lite"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["source"] == "sqlite"
    assert payload["daily_requests"] == 0
    assert payload["daily_request_limit"] == 100
    assert payload["rpm_used"] == 0
    assert payload["context_used"] > 0
    assert payload["context_estimated"] is True
    assert payload["quota_reset_timezone"] == "America/Los_Angeles"
    assert payload["seconds_until_reset"] > 0
    assert payload["voice_duration_label"] == "0m · Not started"
    assert "Free Tier" in payload["api_charges_label"]
    assert payload["estimated"] is True


async def test_gemini_provider_returns_only_curated_shortlist_without_discovery() -> None:
    from unittest.mock import patch

    from app.providers.gemini_provider import GeminiProvider

    provider = GeminiProvider(api_key="test-key", default_model="gemini-3.1-flash-lite")
    with patch("app.providers.gemini_provider.genai.Client") as mock_client_cls:
        models = provider.list_models()
        mock_client_cls.assert_not_called()

    assert [m.id for m in models] == [
        "gemini-3.1-flash-lite",
        "gemini-3.5-flash-lite",
        "gemma-4-31b-it",
        "gemma-4-26b-a4b-it",
        "gemini-4-hydrogen",
        "gemini-helium",
        "gemini-3.8-flash",
        "gemini-3.6-flash",
        "gemini-3-flash-preview",
    ]


async def test_conversations_seed_endpoint(auth_client: AsyncClient) -> None:
    response = await auth_client.get("/api/conversations")
    assert response.status_code == 200
    payload = response.json()
    assert payload["source"] == "sqlite"
    titles = [c["title"] for c in payload["conversations"]]
    assert "Python automation" in titles
    assert "DBMS revision" in titles
    assert "Docker learning" in titles
    assert "AI research" in titles
