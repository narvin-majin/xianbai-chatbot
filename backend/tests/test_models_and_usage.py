"""Tests for /api/models, real SQLite /api/usage, and /api/conversations."""

from httpx import AsyncClient


async def test_models_endpoint_manual_selection(auth_client: AsyncClient) -> None:
    response = await auth_client.get("/api/models")
    assert response.status_code == 200
    payload = response.json()
    assert payload["default_model"] == "gemini-2.5-flash-lite"
    assert payload["manual_selection_only"] is True
    ids = [m["id"] for m in payload["models"]]
    assert "gemini-2.5-flash-lite" in ids
    assert "gemini-2.5-flash" in ids
    assert "gemini-2.5-pro" in ids
    default_entry = next(m for m in payload["models"] if m["id"] == payload["default_model"])
    assert default_entry["label"] == "Gemini Flash-Lite"
    assert default_entry["is_default"] is True


async def test_usage_endpoint_reads_real_sqlite_data(auth_client: AsyncClient) -> None:
    response = await auth_client.get(
        "/api/usage",
        params={"conversation_id": "conv-dbms-revision", "model": "gemini-2.5-flash-lite"},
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
