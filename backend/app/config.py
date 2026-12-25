"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed runtime settings for the backend service."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = Field(default="AI Chat", alias="APP_NAME")
    app_version: str = Field(default="0.1.0", alias="APP_VERSION")
    environment: str = Field(default="development", alias="ENVIRONMENT")

    # Provider settings (`mock` or `gemini`)
    provider_mode: str = Field(default="mock", alias="PROVIDER_MODE")
    gemini_api_key: str = Field(default="", alias="GEMINI_API_KEY")
    default_model: str = Field(default="gemini-2.5-flash-lite", alias="DEFAULT_MODEL")
    gemini_live_model: str = Field(default="gemini-live-1", alias="GEMINI_LIVE_MODEL")

    # Configurable free-tier quota limits
    context_token_limit: int = Field(default=100_000, alias="CONTEXT_TOKEN_LIMIT")
    daily_request_limit: int = Field(default=100, alias="DAILY_REQUEST_LIMIT")
    rpm_limit: int = Field(default=15, alias="RPM_LIMIT")
    tpm_limit: int = Field(default=250_000, alias="TPM_LIMIT")
    quota_reset_timezone: str = Field(default="America/Los_Angeles", alias="QUOTA_RESET_TIMEZONE")

    # Context compression thresholds (percentages; enforced in Phase 6)
    context_warn_threshold: int = Field(default=70, alias="CONTEXT_WARN_THRESHOLD")
    context_summarize_threshold: int = Field(default=80, alias="CONTEXT_SUMMARIZE_THRESHOLD")
    context_hard_limit_threshold: int = Field(default=90, alias="CONTEXT_HARD_LIMIT_THRESHOLD")
    context_reserved_output_tokens: int = Field(default=2048, alias="CONTEXT_RESERVED_OUTPUT_TOKENS")
    context_recent_verbatim_messages: int = Field(
        default=6, alias="CONTEXT_RECENT_VERBATIM_MESSAGES"
    )
    context_tool_overhead_tokens: int = Field(default=220, alias="CONTEXT_TOOL_OVERHEAD_TOKENS")

    # Upload limits (enforced in Phase 5)
    max_upload_files: int = Field(default=5, alias="MAX_UPLOAD_FILES")
    max_upload_size_mb: int = Field(default=10, alias="MAX_UPLOAD_SIZE_MB")

    # Authentication & session settings (Phase 2: single-owner Argon2id)
    owner_username: str = Field(default="owner", alias="OWNER_USERNAME")
    owner_password: str = Field(default="", alias="OWNER_PASSWORD")
    session_cookie_name: str = Field(default="aichat_session", alias="SESSION_COOKIE_NAME")
    session_ttl_hours: int = Field(default=168, alias="SESSION_TTL_HOURS")
    session_cookie_secure: bool = Field(default=False, alias="SESSION_COOKIE_SECURE")
    login_rate_limit_max_attempts: int = Field(default=5, alias="LOGIN_RATE_LIMIT_MAX_ATTEMPTS")
    login_rate_limit_window_seconds: int = Field(
        default=300, alias="LOGIN_RATE_LIMIT_WINDOW_SECONDS"
    )
    seed_demo_conversations: bool = Field(
        default=False,
        validation_alias=AliasChoices("SEED_DEMO_DATA", "SEED_DEMO_CONVERSATIONS"),
    )

    # Persistent storage paths (excluded from Git)
    data_dir: Path = Field(default=Path("/app/data"), alias="DATA_DIR")
    sqlite_path: Path = Field(default=Path("/app/data/db/chatbot.sqlite3"), alias="SQLITE_PATH")
    uploads_dir: Path = Field(default=Path("/app/data/uploads"), alias="UPLOADS_DIR")
    artifacts_dir: Path = Field(default=Path("/app/data/artifacts"), alias="ARTIFACTS_DIR")

    # Billing indicator (no paid billing linked by design)
    billing_status: str = Field(default="Free Tier (No billing linked)", alias="BILLING_STATUS")
    currency_symbol: str = Field(default="₹", alias="CURRENCY_SYMBOL")

    # Allowed CORS origins (same-origin by default behind Nginx/Tailscale Serve)
    cors_origins: str = Field(
        default="http://localhost:5173,http://127.0.0.1:5173,http://localhost:8080,http://127.0.0.1:8080",
        alias="CORS_ORIGINS",
    )

    # Streaming pacing for mock provider (set to 0 in fast unit tests)
    mock_stream_delay_ms: int = Field(default=18, alias="MOCK_STREAM_DELAY_MS")

    @property
    def cors_origin_list(self) -> list[str]:
        """Parse comma-separated CORS origins."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
