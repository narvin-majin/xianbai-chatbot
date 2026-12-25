"""Tests for /health and /api/health endpoints."""

from httpx import AsyncClient


async def test_health_endpoint(client: AsyncClient) -> None:
    response = await client.get("/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["provider_mode"] == "mock"
    assert payload["default_model"] == "gemini-2.5-flash-lite"
    assert payload["provider"]["offline"] is True
    assert payload["provider"]["status"] == "ok"


async def test_api_health_endpoint_same_origin(client: AsyncClient) -> None:
    response = await client.get("/api/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["app"] == "AI Chat"
