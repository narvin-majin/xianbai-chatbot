"""Abstract ProviderAdapter contract for Gemini and future providers."""

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from typing import Any, Literal

from pydantic import BaseModel, Field


class ModelInfo(BaseModel):
    """Describes a manually selectable model."""

    id: str
    label: str
    provider: str
    tier: Literal["free-tier", "mock"] = "mock"
    context_window: int
    supports_streaming: bool = True
    supports_vision: bool = True
    supports_live_voice: bool = False
    is_default: bool = False
    notes: str | None = None
    category: Literal["chat", "live"] = "chat"
    daily_limit: int | None = None
    used_today: int = 0
    remaining_today: int | None = None
    exhausted: bool = False
    resets_at_pt: str | None = None


class AttachmentRef(BaseModel):
    """Lightweight attachment metadata attached to a chat message."""

    id: str
    filename: str
    content_type: str = "application/octet-stream"
    size_bytes: int = 0


class ChatMessageInput(BaseModel):
    """Normalized message passed to a provider adapter."""

    role: Literal["system", "user", "assistant"]
    content: str
    attachments: list[AttachmentRef] = Field(default_factory=list)


class ArtifactPayload(BaseModel):
    """Represents a downloadable Markdown artifact emitted by a provider."""

    id: str
    filename: str
    mime_type: Literal["text/markdown"] = "text/markdown"
    content: str
    size_bytes: int


class UsageMetadata(BaseModel):
    """Token usage metadata with explicit measured vs estimated tracking."""

    input_tokens: int
    output_tokens: int
    total_tokens: int
    context_used: int
    context_limit: int
    estimated: bool = True
    provider_model: str


class StreamEvent(BaseModel):
    """Typed event emitted over SSE during response streaming."""

    event: Literal["meta", "context", "token", "artifact", "usage", "error", "done"]
    data: dict[str, Any]


class ProviderAdapter(ABC):
    """Base interface implemented by all text-chat providers.

    Implementations MUST respect the explicitly requested `model` identifier
    and NEVER switch models automatically.
    """

    provider_name: str = "base"

    @abstractmethod
    def list_models(self) -> list[ModelInfo]:
        """Return models available for manual selection."""

    @abstractmethod
    def validate_model(self, model_id: str) -> ModelInfo:
        """Validate that `model_id` is supported; raise ValueError otherwise."""

    @abstractmethod
    async def stream_chat(
        self,
        *,
        messages: list[ChatMessageInput],
        model: str,
        conversation_id: str,
        attachments: list[AttachmentRef] | None = None,
        incognito: bool = False,
    ) -> AsyncIterator[StreamEvent]:
        """Stream structured SSE events for the given conversation and model."""
        raise NotImplementedError
        yield  # pragma: no cover

    @abstractmethod
    def count_tokens(self, text: str, *, model: str) -> int:
        """Return exact or estimated token count for text."""

    @abstractmethod
    async def health_check(self) -> dict[str, Any]:
        """Return provider health metadata without exposing secrets."""

    async def delete_provider_file(self, _provider_file_name: str) -> bool:
        """Best-effort deletion of a provider-side uploaded file (optional)."""
        return False

    async def summarize_text(
        self,
        *,
        text: str,
        model: str,
    ) -> tuple[str, int, int, bool]:
        """Summarize older conversation history using the selected model.

        Returns `(summary_text, input_tokens, output_tokens, estimated)`.
        """
        self.validate_model(model)
        condensed = " ".join(text.split())
        if len(condensed) > 600:
            condensed = condensed[:597] + "..."
        summary = f"Summary of earlier conversation: {condensed}"
        return (
            summary,
            self.count_tokens(text, model=model),
            self.count_tokens(summary, model=model),
            True,
        )
