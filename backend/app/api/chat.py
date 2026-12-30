"""Chat SSE streaming and SQLite-backed artifact download endpoints."""

import asyncio
import json
import re
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field

from app.auth.dependencies import get_current_owner
from app.config import Settings, get_settings
from app.database.repository import (
    add_message,
    create_conversation,
    delete_trailing_assistant_messages,
    get_artifact as get_db_artifact,
    get_conversation,
    record_api_usage_event,
    save_artifact,
    update_conversation,
)
from app.context.manager import prepare_context_for_turn
from app.files.storage import FileValidationError, read_stored_file_bytes
from app.providers.base import AttachmentRef, ChatMessageInput, ProviderAdapter, StreamEvent
from app.providers.mock_provider import MockProvider
from app.providers.registry import get_provider
from app.quota.model_quotas import get_default_chat_model, mark_model_exhausted, record_model_request
from app.quota.service import check_preflight_quota

router = APIRouter(prefix="/api", tags=["chat"])

_SAFE_ARTIFACT_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class ChatStreamRequest(BaseModel):
    """Request body for SSE chat streaming."""

    conversation_id: str = Field(default="default", min_length=1, max_length=128)
    model: str | None = Field(default=None, max_length=128)
    messages: list[ChatMessageInput] = Field(min_length=1, max_length=200)
    attachments: list[AttachmentRef] = Field(default_factory=list, max_length=5)
    regenerate: bool = False
    incognito: bool = False


def _format_sse(event: StreamEvent) -> str:
    """Serialize a typed StreamEvent into SSE wire format."""
    payload = json.dumps(event.data, ensure_ascii=False)
    return f"event: {event.event}\ndata: {payload}\n\n"


@router.post("/chat/stream")
async def stream_chat(
    body: ChatStreamRequest,
    request: Request,
    _owner: dict[str, Any] = Depends(get_current_owner),
    settings: Settings = Depends(get_settings),
    provider: ProviderAdapter = Depends(get_provider),
) -> StreamingResponse:
    """Stream chat responses over SSE and persist messages/artifacts in SQLite.

    Strictly honors the manually selected `model` without ever auto-switching.
    """
    selected_model = body.model or get_default_chat_model(settings)
    try:
        provider.validate_model(selected_model)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    # Local app-level pre-flight quota guard (never auto-switches models)
    quota_check = check_preflight_quota(model=selected_model, settings=settings)
    if not quota_check.allowed:
        async def quota_error_stream() -> AsyncIterator[str]:
            yield _format_sse(
                StreamEvent(
                    event="error",
                    data={
                        "code": quota_check.code or "rate_limited",
                        "status_code": 429,
                        "retryable": True,
                        "retry_after_seconds": quota_check.retry_after_seconds,
                        "message": quota_check.message or "Local quota ceiling reached.",
                    },
                )
            )

        return StreamingResponse(
            quota_error_stream(),
            media_type="text/event-stream; charset=utf-8",
            headers={
                "Cache-Control": "no-cache, no-transform",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    # Incognito mode skips all SQLite conversation/message/artifact/summary persistence
    # while still enforcing pre-flight quotas and recording anonymous api_usage rows.
    context_prep = None
    outgoing_messages: list[ChatMessageInput]
    if body.incognito:
        if body.attachments:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Attachments are disabled in Incognito mode.",
            )
        outgoing_messages = [
            ChatMessageInput(role=m.role, content=m.content, attachments=[])
            for m in body.messages
        ]
    else:
        # Ensure conversation exists in SQLite
        conversation = get_conversation(body.conversation_id)
        last_user_input = next(
            (m for m in reversed(body.messages) if m.role == "user"),
            None,
        )
        if conversation is None:
            title = (last_user_input.content.strip()[:40] if last_user_input else "New chat") or "New chat"
            conversation = create_conversation(
                conversation_id=body.conversation_id,
                title=title,
                model=selected_model,
            )
        elif not conversation["messages"] and last_user_input:
            update_conversation(
                body.conversation_id,
                title=last_user_input.content.strip()[:40] or "New chat",
                model=selected_model,
            )
        elif conversation.get("model") != selected_model:
            update_conversation(
                body.conversation_id,
                model=selected_model,
            )

        # Persist incoming user turn (or rewind assistant reply on regenerate)
        if body.regenerate:
            delete_trailing_assistant_messages(body.conversation_id)
        elif last_user_input is not None:
            user_tokens = provider.count_tokens(last_user_input.content, model=selected_model)
            add_message(
                conversation_id=body.conversation_id,
                role="user",
                content=last_user_input.content,
                token_count=user_tokens,
                attachments=[att.model_dump() for att in body.attachments],
            )

        # Load authoritative chronological conversation history from SQLite so multi-turn
        # memory (e.g., "summarise this chat") never relies solely on client payload.
        refreshed = get_conversation(body.conversation_id)
        provider_messages: list[ChatMessageInput]
        if refreshed and refreshed.get("messages"):
            provider_messages = [
                ChatMessageInput(
                    role=m["role"],
                    content=m["content"],
                    attachments=[
                        AttachmentRef(
                            id=att["id"],
                            filename=att["filename"],
                            content_type=att.get("content_type", "application/octet-stream"),
                            size_bytes=int(att.get("size_bytes", 0)),
                        )
                        for att in (m.get("attachments") or [])
                    ],
                )
                for m in refreshed["messages"]
            ]
        else:
            provider_messages = body.messages

        # Budget outgoing context & auto-summarise older turns without modifying SQLite messages
        context_prep = await prepare_context_for_turn(
            conversation_id=body.conversation_id,
            full_messages=provider_messages,
            attachments=body.attachments,
            model=selected_model,
            provider=provider,
            settings=settings,
        )
        if context_prep.blocked:
            async def context_error_stream() -> AsyncIterator[str]:
                yield _format_sse(
                    StreamEvent(
                        event="context",
                        data=context_prep.to_sse_data(),
                    )
                )
                yield _format_sse(
                    StreamEvent(
                        event="error",
                        data={
                            "code": "context_too_large",
                            "status_code": 400,
                            "retryable": False,
                            "message": context_prep.message
                            or "Context limit exceeded. Start a new chat or remove large attachments.",
                        },
                    )
                )

            return StreamingResponse(
                context_error_stream(),
                media_type="text/event-stream; charset=utf-8",
                headers={
                    "Cache-Control": "no-cache, no-transform",
                    "Connection": "keep-alive",
                    "X-Accel-Buffering": "no",
                },
            )
        outgoing_messages = context_prep.outgoing_messages

    async def event_generator() -> AsyncIterator[str]:
        assistant_chunks: list[str] = []
        emitted_artifacts: list[dict[str, Any]] = []
        usage_snapshot: dict[str, Any] | None = None
        completed_cleanly = False
        had_error = False

        # Emit context budget notification (70% warn / 80% summarized / 90% critical / summary error)
        if context_prep and (
            context_prep.message or context_prep.warning or context_prep.budget.summary_active
        ):
            yield _format_sse(
                StreamEvent(
                    event="context",
                    data=context_prep.to_sse_data(),
                )
            )

        model_quota_recorded = False
        try:
            async for event in provider.stream_chat(
                messages=outgoing_messages,
                model=selected_model,
                conversation_id=body.conversation_id,
                attachments=[] if body.incognito else body.attachments,
                incognito=body.incognito,
            ):
                if await request.is_disconnected():
                    break

                if event.event == "token" and isinstance(event.data.get("delta"), str):
                    assistant_chunks.append(event.data["delta"])
                elif event.event == "artifact":
                    emitted_artifacts.append(dict(event.data))
                elif event.event == "usage":
                    usage_snapshot = dict(event.data)
                elif event.event == "error":
                    had_error = True
                    err_code = str(event.data.get("code") or "")
                    err_status = event.data.get("status_code")
                    err_detail = str(event.data.get("detail") or event.data.get("message") or "").lower()
                    if (
                        err_status == 429
                        or err_code in {"rate_limited", "quota_exceeded"}
                        or "resource_exhausted" in err_detail
                    ):
                        quota_info = mark_model_exhausted(selected_model)
                        event = StreamEvent(
                            event="error",
                            data={**event.data, "model_quota": quota_info},
                        )
                elif event.event == "done":
                    completed_cleanly = True
                    if not model_quota_recorded:
                        quota_info = record_model_request(selected_model)
                        model_quota_recorded = True
                        event = StreamEvent(
                            event="done",
                            data={**event.data, "model_quota": quota_info},
                        )

                yield _format_sse(event)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # pragma: no cover - safety net
            had_error = True
            error_event = StreamEvent(
                event="error",
                data={"code": "provider_error", "message": str(exc)},
            )
            yield _format_sse(error_event)
        finally:
            full_text = "".join(assistant_chunks)
            if full_text:
                is_partial = not completed_cleanly
                out_tokens = (
                    int(usage_snapshot.get("output_tokens", 0))
                    if usage_snapshot
                    else provider.count_tokens(full_text, model=selected_model)
                )
                in_tokens = (
                    int(usage_snapshot.get("input_tokens", 0))
                    if usage_snapshot
                    else sum(
                        provider.count_tokens(m.content, model=selected_model)
                        for m in body.messages
                    )
                )
                if not body.incognito:
                    saved_msg = add_message(
                        conversation_id=body.conversation_id,
                        role="assistant",
                        content=full_text,
                        model=selected_model,
                        token_count=out_tokens,
                    )
                    for art in emitted_artifacts:
                        art_id = str(art.get("id") or "")
                        if _SAFE_ARTIFACT_ID.fullmatch(art_id):
                            save_artifact(
                                artifact_id=art_id,
                                conversation_id=body.conversation_id,
                                message_id=saved_msg["id"],
                                filename=str(art.get("filename") or "notes.md"),
                                content=str(art.get("content") or ""),
                                mime_type=str(art.get("mime_type") or "text/markdown"),
                                storage_path=str(art.get("storage_path")) if art.get("storage_path") else None,
                            )
                record_api_usage_event(
                    conversation_id=None if body.incognito else body.conversation_id,
                    model=selected_model,
                    input_tokens=in_tokens,
                    output_tokens=out_tokens,
                    request_type="chat_partial" if is_partial else "chat",
                    estimated=bool(usage_snapshot.get("estimated", True)) if usage_snapshot else True,
                )
                if not model_quota_recorded:
                    record_model_request(selected_model)
                    model_quota_recorded = True
            elif had_error:
                # Preserve user prompt cleanly without persisting an empty assistant turn
                pass

    headers = {
        "Cache-Control": "no-cache, no-transform",
        "Connection": "keep-alive",
        "X-Accel-Buffering": "no",
    }
    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream; charset=utf-8",
        headers=headers,
    )


@router.get("/artifacts/{artifact_id}/download")
async def download_artifact(
    artifact_id: str,
    _owner: dict[str, Any] = Depends(get_current_owner),
    settings: Settings = Depends(get_settings),
    provider: ProviderAdapter = Depends(get_provider),
) -> Response:
    """Download a persisted Markdown artifact with strict ID validation."""
    if not _SAFE_ARTIFACT_ID.fullmatch(artifact_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid artifact identifier.",
        )

    db_artifact = get_db_artifact(artifact_id)
    if db_artifact is not None:
        safe_filename = str(db_artifact["filename"]).replace('"', "").replace("\n", "").replace("\r", "")
        content_bytes: bytes | None = None
        storage_path = str(db_artifact.get("storage_path") or "")
        if storage_path and not storage_path.startswith("artifacts/"):
            try:
                content_bytes = read_stored_file_bytes(settings.artifacts_dir, storage_path)
            except (OSError, FileValidationError):
                content_bytes = None
        if content_bytes is None:
            content_bytes = str(db_artifact["content"]).encode("utf-8")

        return Response(
            content=content_bytes,
            media_type="text/markdown; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="{safe_filename}"',
                "X-Content-Type-Options": "nosniff",
            },
        )

    if isinstance(provider, MockProvider):
        artifact = provider.get_artifact(artifact_id)
        if artifact is not None:
            safe_filename = artifact.filename.replace('"', "").replace("\n", "").replace("\r", "")
            return Response(
                content=artifact.content.encode("utf-8"),
                media_type="text/markdown; charset=utf-8",
                headers={
                    "Content-Disposition": f'attachment; filename="{safe_filename}"',
                    "X-Content-Type-Options": "nosniff",
                },
            )

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Artifact not found.",
    )
