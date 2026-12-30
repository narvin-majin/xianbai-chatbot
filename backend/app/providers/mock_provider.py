"""Offline MockProvider emitting realistic SSE Markdown and .md artifacts."""

import asyncio
import math
import re
import uuid
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from typing import Any

from app.providers.base import (
    ArtifactPayload,
    AttachmentRef,
    ChatMessageInput,
    ModelInfo,
    ProviderAdapter,
    StreamEvent,
    UsageMetadata,
)

MOCK_DBMS_ARTIFACT_ID = "mock-dbms-notes"
MOCK_DBMS_FILENAME = "DBMS_notes.md"
MOCK_DBMS_CONTENT = """# DBMS Revision Notes

## 1. Database Fundamentals
A **Database Management System (DBMS)** manages data storage, retrieval, security, and consistency.

- **Data independence:** Logical and physical separation between applications and storage.
- **ACID properties:** Atomicity, Consistency, Isolation, and Durability.
- **Concurrency control:** Locking, timestamps, and MVCC keep transactions conflict-free.

## 2. Relational Keys
| Key Type | Purpose |
| --- | --- |
| Primary Key | Uniquely identifies each row; cannot be `NULL` |
| Foreign Key | Enforces referential integrity across tables |
| Candidate Key | Minimal set of attributes identifying a row |

## 3. Normalization Checklist
1. **1NF:** Atomic cell values, no repeating groups.
2. **2NF:** Remove partial dependencies on composite keys.
3. **3NF:** Remove transitive dependencies.
4. **BCNF:** Every determinant is a candidate key.

## 4. Sample SQL Query
```sql
SELECT s.name, c.title
FROM students s
JOIN enrollments e ON e.student_id = s.id
JOIN courses c ON c.id = e.course_id
ORDER BY s.name;
```
"""


def _safe_filename(raw_stem: str) -> str:
    """Create a safe `.md` filename with no path traversal characters."""
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", raw_stem.strip()).strip("_")
    if not cleaned:
        cleaned = "generated_notes"
    return f"{cleaned[:48]}.md"


def _estimate_tokens(text: str) -> int:
    """Approximate token count (~4 chars/token) clearly labeled as estimated."""
    if not text:
        return 0
    return max(1, math.ceil(len(text) / 4))


class MockProvider(ProviderAdapter):
    """Deterministic offline provider for Phase 1 UI, SSE, and test workflows."""

    provider_name = "mock"

    def __init__(
        self,
        *,
        default_model: str = "gemini-3.1-flash-lite",
        context_limit: int = 100_000,
        stream_delay_ms: int = 18,
    ) -> None:
        self._default_model = default_model
        self._context_limit = context_limit
        self._stream_delay_ms = max(0, stream_delay_ms)
        self._models: list[ModelInfo] = [
            ModelInfo(
                id="gemini-3.1-flash-lite",
                label="Gemini 3.1 Flash-Lite",
                provider="mock",
                tier="mock",
                context_window=context_limit,
                supports_streaming=True,
                supports_vision=True,
                supports_live_voice=False,
                is_default=default_model == "gemini-3.1-flash-lite",
                category="chat",
                daily_limit=500,
                notes="Offline mock catalog entry.",
            ),
            ModelInfo(
                id="gemini-3.5-flash-lite",
                label="Gemini 3.5 Flash-Lite",
                provider="mock",
                tier="mock",
                context_window=context_limit,
                supports_streaming=True,
                supports_vision=True,
                supports_live_voice=False,
                is_default=default_model == "gemini-3.5-flash-lite",
                category="chat",
                daily_limit=500,
                notes="Offline mock catalog entry.",
            ),
            ModelInfo(
                id="gemma-4-31b-it",
                label="Gemma 4 31B",
                provider="mock",
                tier="mock",
                context_window=context_limit,
                supports_streaming=True,
                supports_vision=False,
                supports_live_voice=False,
                is_default=default_model == "gemma-4-31b-it",
                category="chat",
                daily_limit=14400,
                notes="Offline mock catalog entry.",
            ),
            ModelInfo(
                id="gemma-4-26b-a4b-it",
                label="Gemma 4 26B",
                provider="mock",
                tier="mock",
                context_window=context_limit,
                supports_streaming=True,
                supports_vision=False,
                supports_live_voice=False,
                is_default=default_model == "gemma-4-26b-a4b-it",
                category="chat",
                daily_limit=14400,
                notes="Offline mock catalog entry.",
            ),
            ModelInfo(
                id="gemini-4-hydrogen",
                label="Gemini 4 Hydrogen",
                provider="mock",
                tier="mock",
                context_window=context_limit,
                supports_streaming=True,
                supports_vision=True,
                supports_live_voice=False,
                is_default=default_model == "gemini-4-hydrogen",
                category="chat",
                daily_limit=20,
                notes="Offline mock catalog entry.",
            ),
            ModelInfo(
                id="gemini-helium",
                label="Gemini Helium",
                provider="mock",
                tier="mock",
                context_window=context_limit,
                supports_streaming=True,
                supports_vision=True,
                supports_live_voice=False,
                is_default=default_model == "gemini-helium",
                category="chat",
                daily_limit=20,
                notes="Offline mock catalog entry.",
            ),
            ModelInfo(
                id="gemini-3.8-flash",
                label="Gemini 3.8 Flash",
                provider="mock",
                tier="mock",
                context_window=context_limit,
                supports_streaming=True,
                supports_vision=True,
                supports_live_voice=False,
                is_default=default_model == "gemini-3.8-flash",
                category="chat",
                daily_limit=20,
                notes="Offline mock catalog entry.",
            ),
            ModelInfo(
                id="gemini-3.6-flash",
                label="Gemini 3.6 Flash",
                provider="mock",
                tier="mock",
                context_window=context_limit,
                supports_streaming=True,
                supports_vision=True,
                supports_live_voice=False,
                is_default=default_model == "gemini-3.6-flash",
                category="chat",
                daily_limit=20,
                notes="Offline mock catalog entry.",
            ),
            ModelInfo(
                id="gemini-3-flash-preview",
                label="Gemini 3 Flash",
                provider="mock",
                tier="mock",
                context_window=context_limit,
                supports_streaming=True,
                supports_vision=True,
                supports_live_voice=False,
                is_default=default_model == "gemini-3-flash-preview",
                category="chat",
                daily_limit=20,
                notes="Offline mock catalog entry.",
            ),
        ]
        self._artifacts: dict[str, ArtifactPayload] = {
            MOCK_DBMS_ARTIFACT_ID: ArtifactPayload(
                id=MOCK_DBMS_ARTIFACT_ID,
                filename=MOCK_DBMS_FILENAME,
                content=MOCK_DBMS_CONTENT,
                size_bytes=len(MOCK_DBMS_CONTENT.encode("utf-8")),
            )
        }

    def list_models(self) -> list[ModelInfo]:
        """Return available manually selectable models."""
        return list(self._models)

    def validate_model(self, model_id: str) -> ModelInfo:
        """Return matching ModelInfo or raise ValueError."""
        for model in self._models:
            if model.id == model_id:
                return model
        supported = ", ".join(m.id for m in self._models)
        raise ValueError(f"Unsupported model '{model_id}'. Supported models: {supported}")

    def get_artifact(self, artifact_id: str) -> ArtifactPayload | None:
        """Retrieve a generated mock Markdown artifact by safe ID."""
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", artifact_id):
            return None
        return self._artifacts.get(artifact_id)

    def count_tokens(self, text: str, *, model: str) -> int:
        """Return estimated token count for the given text."""
        self.validate_model(model)
        return _estimate_tokens(text)

    async def health_check(self) -> dict[str, Any]:
        """Return mock provider status."""
        return {
            "provider": self.provider_name,
            "status": "ok",
            "offline": True,
            "default_model": self._default_model,
            "model_count": len(self._models),
        }

    def _build_response_and_artifact(
        self,
        prompt: str,
        model_info: ModelInfo,
        attachments: list[AttachmentRef],
    ) -> tuple[str, ArtifactPayload | None]:
        lower = prompt.lower()
        attachment_note = ""
        if attachments:
            names = ", ".join(f"`{a.filename}`" for a in attachments)
            attachment_note = f"\n\n> Attached metadata noted (Phase 1 preview): {names}"

        if any(kw in lower for kw in ("dbms", "database", "sql", "normalization")):
            text = (
                "I've summarised the key database concepts from your notes.\n\n"
                "### Database fundamentals\n\n"
                "A DBMS manages data storage, retrieval, security and consistency.\n\n"
                "- **ACID transactions** keep updates atomic and durable.\n"
                "- **Normalization (1NF–BCNF)** reduces redundancy and anomalies.\n"
                "- **Keys & constraints** preserve referential integrity across tables."
                f"{attachment_note}"
            )
            artifact_id = f"mock-dbms-{uuid.uuid4().hex[:8]}"
            artifact = ArtifactPayload(
                id=artifact_id,
                filename=MOCK_DBMS_FILENAME,
                content=MOCK_DBMS_CONTENT,
                size_bytes=len(MOCK_DBMS_CONTENT.encode("utf-8")),
            )
            self._artifacts[artifact_id] = artifact
            return text, artifact

        if any(kw in lower for kw in ("markdown", ".md", "notes", "file", "summary", "summarise")):
            topic_match = re.search(r"about\s+([a-zA-Z0-9 ]{2,30})", prompt, re.IGNORECASE)
            stem = topic_match.group(1) if topic_match else "Study_notes"
            filename = _safe_filename(stem)
            artifact_id = f"mock-{re.sub(r'[^a-z0-9]+', '-', filename[:-3].lower()).strip('-') or 'notes'}"
            md_content = (
                f"# {stem.strip().title()}\n\n"
                f"Generated offline by **MockProvider** using **{model_info.label}**.\n\n"
                "## Prompt\n"
                f"{prompt.strip()}\n\n"
                "## Key Points\n"
                "- This is a simulated Phase 1 Markdown artifact.\n"
                "- Real Gemini generation and sandboxed `write_markdown` arrive in Phases 3 & 5.\n"
                "- Download and preview controls are active right now.\n"
            )
            artifact = ArtifactPayload(
                id=artifact_id,
                filename=filename,
                content=md_content,
                size_bytes=len(md_content.encode("utf-8")),
            )
            self._artifacts[artifact_id] = artifact
            text = (
                f"Here is an offline **MockProvider** response from **{model_info.label}**.\n\n"
                "### Generated summary\n\n"
                "I prepared a downloadable Markdown artifact you can preview safely inside the app "
                "or save locally."
                f"{attachment_note}"
            )
            return text, artifact

        text = (
            f"This is an offline streaming response from **MockProvider** "
            f"(selected model: **{model_info.label}** — never auto-switched).\n\n"
            "### Quick breakdown\n\n"
            f"- You asked: _{prompt.strip()[:160]}_\n"
            "- Streaming transport: **Server-Sent Events (SSE)** over same-origin routing\n"
            "- Real Gemini API calls, auth, and Live voice are scheduled for later phases.\n\n"
            "```python\n"
            "def status() -> dict[str, str]:\n"
            f"    return {{\"provider\": \"mock\", \"model\": \"{model_info.id}\"}}\n"
            "```"
            f"{attachment_note}"
        )
        return text, None

    async def stream_chat(
        self,
        *,
        messages: list[ChatMessageInput],
        model: str,
        conversation_id: str,
        attachments: list[AttachmentRef] | None = None,
        incognito: bool = False,
    ) -> AsyncIterator[StreamEvent]:
        model_info = self.validate_model(model)
        last_user = next(
            (m for m in reversed(messages) if m.role == "user"),
            ChatMessageInput(role="user", content="Hello"),
        )
        effective_attachments = [] if incognito else (attachments if attachments is not None else last_user.attachments)
        response_text, artifact = self._build_response_and_artifact(
            last_user.content,
            model_info,
            effective_attachments,
        )
        if incognito:
            # Zero persistence in Incognito: never emit or cache downloadable artifacts
            if artifact is not None:
                self._artifacts.pop(artifact.id, None)
            artifact = None

        yield StreamEvent(
            event="meta",
            data={
                "conversation_id": conversation_id,
                "model": model_info.id,
                "model_label": model_info.label,
                "provider": self.provider_name,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "estimated": True,
            },
        )

        # Split into small chunks preserving whitespace and Markdown structure
        chunks = re.findall(r"\S+\s*|\n+", response_text)
        for chunk in chunks:
            yield StreamEvent(event="token", data={"delta": chunk})
            if self._stream_delay_ms:
                await asyncio.sleep(self._stream_delay_ms / 1000)

        if artifact is not None:
            yield StreamEvent(
                event="artifact",
                data={
                    "id": artifact.id,
                    "filename": artifact.filename,
                    "mime_type": artifact.mime_type,
                    "size_bytes": artifact.size_bytes,
                    "content": artifact.content,
                    "download_url": f"/api/artifacts/{artifact.id}/download",
                },
            )

        input_tokens = sum(_estimate_tokens(m.content) for m in messages) + len(effective_attachments) * 120
        output_tokens = _estimate_tokens(response_text)
        # Baseline demo context mirrors the mockup (~24,500 tokens used)
        context_used = min(self._context_limit, 24_500 + input_tokens + output_tokens)
        usage = UsageMetadata(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=input_tokens + output_tokens,
            context_used=context_used,
            context_limit=self._context_limit,
            estimated=True,
            provider_model=model_info.id,
        )
        yield StreamEvent(event="usage", data=usage.model_dump())
        yield StreamEvent(
            event="done",
            data={
                "conversation_id": conversation_id,
                "model": model_info.id,
                "artifact_ids": [artifact.id] if artifact else [],
                "finish_reason": "stop",
            },
        )
