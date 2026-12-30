"""SQLite-backed conversation history CRUD endpoints with cascading file cleanup."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.auth.dependencies import get_current_owner
from app.config import Settings, get_settings
from app.database.repository import (
    create_conversation,
    delete_conversation_with_files,
    get_conversation,
    list_conversations,
    update_conversation,
)
from app.files.storage import safe_delete_stored_file
from app.providers.base import ProviderAdapter
from app.providers.registry import get_provider
from app.quota.model_quotas import get_default_chat_model

router = APIRouter(prefix="/api", tags=["conversations"])


class CreateConversationRequest(BaseModel):
    """Create a new chat thread."""

    title: str = Field(default="New chat", min_length=1, max_length=120)
    model: str | None = Field(default=None, max_length=128)


class UpdateConversationRequest(BaseModel):
    """Rename a chat thread or update its stored model."""

    title: str | None = Field(default=None, min_length=1, max_length=120)
    model: str | None = Field(default=None, max_length=128)


@router.get("/conversations")
async def get_conversations(
    q: str | None = Query(default=None, max_length=120),
    _owner: dict[str, Any] = Depends(get_current_owner),
) -> dict[str, Any]:
    """List conversations from SQLite with optional keyword search."""
    conversations = list_conversations(query=q, include_messages=True)
    return {
        "source": "sqlite",
        "conversations": conversations,
    }


@router.post("/conversations", status_code=status.HTTP_201_CREATED)
async def create_chat_conversation(
    body: CreateConversationRequest,
    _owner: dict[str, Any] = Depends(get_current_owner),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Create and persist a new conversation."""
    conversation = create_conversation(
        title=body.title,
        model=body.model or get_default_chat_model(settings),
    )
    return conversation


@router.get("/conversations/{conversation_id}")
async def get_chat_conversation(
    conversation_id: str,
    _owner: dict[str, Any] = Depends(get_current_owner),
) -> dict[str, Any]:
    """Return a single conversation and its full message transcript."""
    conversation = get_conversation(conversation_id)
    if conversation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        )
    return conversation


@router.patch("/conversations/{conversation_id}")
async def patch_chat_conversation(
    conversation_id: str,
    body: UpdateConversationRequest,
    _owner: dict[str, Any] = Depends(get_current_owner),
) -> dict[str, Any]:
    """Rename a conversation and/or update its model."""
    updated = update_conversation(
        conversation_id,
        title=body.title,
        model=body.model,
    )
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        )
    return updated


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_chat_conversation(
    conversation_id: str,
    _owner: dict[str, Any] = Depends(get_current_owner),
    settings: Settings = Depends(get_settings),
    provider: ProviderAdapter = Depends(get_provider),
) -> None:
    """Delete a conversation, local uploads/artifacts on disk, and provider-side files."""
    deleted, att_rows, art_rows = delete_conversation_with_files(conversation_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        )

    for att in att_rows:
        safe_delete_stored_file(settings.uploads_dir, str(att.get("storage_path") or ""))
        provider_name = att.get("provider_file_name")
        if provider_name:
            try:
                await provider.delete_provider_file(str(provider_name))
            except Exception:
                # Fail gracefully if already expired or unreachable
                pass

    for art in art_rows:
        safe_delete_stored_file(settings.artifacts_dir, str(art.get("storage_path") or ""))
