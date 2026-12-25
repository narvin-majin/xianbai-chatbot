"""Shared pytest fixtures for backend Phase 2 tests."""

import os
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

os.environ["PROVIDER_MODE"] = "mock"
os.environ["MOCK_STREAM_DELAY_MS"] = "0"
os.environ["SESSION_COOKIE_SECURE"] = "false"
os.environ["LOGIN_RATE_LIMIT_MAX_ATTEMPTS"] = "5"
os.environ["LOGIN_RATE_LIMIT_WINDOW_SECONDS"] = "300"

from app.auth.rate_limiter import login_rate_limiter
from app.config import get_settings
from app.main import create_app
from app.providers.registry import get_provider
from app.voice.session_manager import voice_session_manager


@pytest.fixture(autouse=True)
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Isolate SQLite DB, settings cache, provider cache, and rate limiter per test."""
    db_file = tmp_path / "chatbot_test.sqlite3"
    monkeypatch.setenv("SQLITE_PATH", str(db_file))
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("UPLOADS_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("ARTIFACTS_DIR", str(tmp_path / "artifacts"))
    monkeypatch.setenv("SEED_DEMO_CONVERSATIONS", "true")
    monkeypatch.setenv("OWNER_PASSWORD", "")
    login_rate_limiter.reset()
    voice_session_manager.reset()
    get_settings.cache_clear()
    get_provider.cache_clear()
    yield
    login_rate_limiter.reset()
    voice_session_manager.reset()
    get_settings.cache_clear()
    get_provider.cache_clear()


@pytest.fixture
async def client() -> AsyncClient:
    """Provide an unauthenticated async HTTPX client wired to a fresh DB."""
    app = create_app(bootstrap=True)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as async_client:
        yield async_client


@pytest.fixture
async def auth_client(client: AsyncClient) -> AsyncClient:
    """Complete one-time owner setup and return an authenticated async client."""
    resp = await client.post(
        "/api/auth/setup",
        json={"username": "narvin", "password": "strong-test-password-123"},
    )
    assert resp.status_code == 201, resp.text
    return client
