"""Provider adapter factory/registry."""

from functools import lru_cache

from app.config import get_settings
from app.providers.base import ProviderAdapter
from app.providers.gemini_provider import GeminiProvider
from app.providers.mock_provider import MockProvider


@lru_cache
def get_provider() -> ProviderAdapter:
    """Return the configured ProviderAdapter instance (`mock` or `gemini`)."""
    settings = get_settings()
    mode = settings.provider_mode.strip().lower()
    if mode == "mock":
        return MockProvider(
            default_model=settings.default_model,
            context_limit=settings.context_token_limit,
            stream_delay_ms=settings.mock_stream_delay_ms,
        )
    if mode == "gemini":
        return GeminiProvider(
            api_key=settings.gemini_api_key,
            default_model=settings.default_model,
            context_limit=settings.context_token_limit,
        )
    raise RuntimeError(
        f"Unsupported PROVIDER_MODE='{settings.provider_mode}'. Use 'mock' or 'gemini'."
    )
