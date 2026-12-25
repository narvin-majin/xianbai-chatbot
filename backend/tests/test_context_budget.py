"""Offline Phase 6 tests: context budgeting, 70/80/90 thresholds, summaries, and oversized blocking."""

import json
from unittest.mock import AsyncMock

import pytest
from httpx import AsyncClient

from app.config import get_settings
from app.context.manager import calculate_context_budget, prepare_context_for_turn
from app.database.db import get_connection
from app.database.repository import (
    add_message,
    create_attachment,
    create_conversation,
    get_context_summary,
)
from app.providers.base import AttachmentRef, ChatMessageInput
from app.providers.mock_provider import MockProvider
from app.providers.registry import get_provider


def _parse_sse(raw: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for block in raw.strip().split("\n\n"):
        event_name = "message"
        data_line = ""
        for line in block.splitlines():
            if line.startswith("event:"):
                event_name = line.removeprefix("event:").strip()
            elif line.startswith("data:"):
                data_line = line.removeprefix("data:").strip()
        if data_line:
            events.append((event_name, json.loads(data_line)))
    return events


async def test_budget_includes_all_components_and_70_percent_warning(
    auth_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CONTEXT_RESERVED_OUTPUT_TOKENS", "200")
    monkeypatch.setenv("CONTEXT_TOOL_OVERHEAD_TOKENS", "100")
    get_settings.cache_clear()

    create_conversation(conversation_id="conv-70", title="Warn test")
    att = create_attachment(
        attachment_id="att-ctx-1",
        conversation_id="conv-70",
        filename="notes.txt",
        storage_path="pending/notes.txt",
        content_type="text/plain",
        size_bytes=400,
        extracted_text="x" * 400,  # ~100 tokens
    )

    provider = MockProvider(context_limit=1000)
    msgs = [ChatMessageInput(role="user", content="a" * 400)]  # ~100 tokens
    budget = calculate_context_budget(
        messages=msgs,
        attachments=[AttachmentRef(id=att["id"], filename="notes.txt", content_type="text/plain", size_bytes=400)],
        model="gemini-2.5-flash-lite",
        provider=provider,
        summary_text="Prior summary text",
        context_limit=1000,
        settings=get_settings(),
    )
    assert budget.system_tokens > 0
    assert budget.tool_tokens == 100
    assert budget.summary_tokens > 0
    assert budget.history_tokens == 100
    assert budget.attachment_tokens == 100
    assert budget.reserved_output_tokens == 200
    assert budget.total_tokens == (
        budget.system_tokens
        + budget.tool_tokens
        + budget.summary_tokens
        + budget.history_tokens
        + budget.attachment_tokens
        + budget.reserved_output_tokens
    )

    # Set context_limit so total sits cleanly between 70% and 79%
    target_limit = int(budget.total_tokens / 0.75)
    await auth_client.patch("/api/settings", json={"context_token_limit": target_limit})
    prep = await prepare_context_for_turn(
        conversation_id="conv-70",
        full_messages=msgs,
        attachments=[AttachmentRef(id=att["id"], filename="notes.txt", content_type="text/plain", size_bytes=400)],
        model="gemini-2.5-flash-lite",
        provider=provider,
        settings=get_settings(),
    )
    assert prep.blocked is False
    assert prep.summarized_this_turn is False
    assert prep.budget.level == "warn"
    assert prep.message is not None and "80%" in prep.message


async def test_80_percent_auto_summarises_preserves_sqlite_and_logs_quota(
    auth_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CONTEXT_RESERVED_OUTPUT_TOKENS", "100")
    monkeypatch.setenv("CONTEXT_TOOL_OVERHEAD_TOKENS", "50")
    monkeypatch.setenv("CONTEXT_RECENT_VERBATIM_MESSAGES", "2")
    get_settings.cache_clear()

    create_conversation(conversation_id="conv-80", title="Long chat", model="gemini-2.5-flash")
    # Seed 8 verbose turns (~150 tokens each = ~1200 history tokens)
    for i in range(8):
        add_message(
            conversation_id="conv-80",
            role="user" if i % 2 == 0 else "assistant",
            content=f"Turn {i}: " + ("important topic detail " * 25),
            token_count=150,
        )

    await auth_client.patch("/api/settings", json={"context_token_limit": 1600})

    # Stream one more turn; should trigger auto-summarisation at >=80%!
    resp = await auth_client.post(
        "/api/chat/stream",
        json={
            "conversation_id": "conv-80",
            "model": "gemini-2.5-flash",
            "messages": [{"role": "user", "content": "What should we review next?"}],
        },
    )
    assert resp.status_code == 200
    events = _parse_sse(resp.text)
    ctx_event = next(data for name, data in events if name == "context")
    assert ctx_event["summarized_this_turn"] is True
    assert ctx_event["summary_active"] is True

    # Persisted summary exists in context_summaries
    saved_summary = get_context_summary("conv-80")
    assert saved_summary is not None
    assert saved_summary["token_count"] > 0

    # Original SQLite messages are 100% preserved (8 seeded + 1 user + 1 assistant = 10!)
    with get_connection() as conn:
        msg_count = conn.execute(
            "SELECT COUNT(*) AS c FROM messages WHERE conversation_id = 'conv-80'"
        ).fetchone()["c"]
        summary_usage = conn.execute(
            "SELECT request_type, model, input_tokens, output_tokens FROM api_usage "
            "WHERE conversation_id = 'conv-80' AND request_type = 'context_summary'"
        ).fetchone()
    assert msg_count == 10
    assert summary_usage is not None
    assert summary_usage["model"] == "gemini-2.5-flash"
    assert summary_usage["input_tokens"] > 0
    assert summary_usage["output_tokens"] > 0

    # /api/usage reports active summary status
    usage = await auth_client.get(
        "/api/usage",
        params={"conversation_id": "conv-80", "model": "gemini-2.5-flash"},
    )
    assert usage.status_code == 200
    assert usage.json()["context_summary_active"] is True
    assert usage.json()["context_summary_tokens"] > 0


async def test_90_percent_critical_banner_and_oversized_request_blocked(
    auth_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CONTEXT_RESERVED_OUTPUT_TOKENS", "500")
    monkeypatch.setenv("CONTEXT_TOOL_OVERHEAD_TOKENS", "100")
    get_settings.cache_clear()

    provider = MockProvider()
    small_msgs = [ChatMessageInput(role="user", content="hello")]
    base = calculate_context_budget(
        messages=small_msgs,
        attachments=[],
        model="gemini-2.5-flash-lite",
        provider=provider,
        context_limit=10_000,
        settings=get_settings(),
    )

    # Set limit so single turn lands at ~93% (critical -> recommend new chat!)
    critical_limit = int(base.total_tokens / 0.93)
    await auth_client.patch("/api/settings", json={"context_token_limit": critical_limit})
    create_conversation(conversation_id="conv-90", title="Critical")
    prep = await prepare_context_for_turn(
        conversation_id="conv-90",
        full_messages=small_msgs,
        attachments=[],
        model="gemini-2.5-flash-lite",
        provider=provider,
        settings=get_settings(),
    )
    assert prep.blocked is False
    assert prep.budget.level == "critical"
    assert "new chat" in (prep.message or "").lower()

    # Now set a tiny limit so request exceeds 100% -> MUST block before calling provider!
    await auth_client.patch("/api/settings", json={"context_token_limit": 200})
    stream_resp = await auth_client.post(
        "/api/chat/stream",
        json={
            "conversation_id": "conv-blocked",
            "model": "gemini-2.5-flash-lite",
            "messages": [{"role": "user", "content": "word " * 100}],
        },
    )
    assert stream_resp.status_code == 200
    events = _parse_sse(stream_resp.text)
    err = next(data for name, data in events if name == "error")
    assert err["code"] == "context_too_large"
    assert not any(name == "done" for name, _ in events)


async def test_summarisation_failure_warns_without_discarding_context(
    auth_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CONTEXT_RESERVED_OUTPUT_TOKENS", "50")
    monkeypatch.setenv("CONTEXT_TOOL_OVERHEAD_TOKENS", "20")
    monkeypatch.setenv("CONTEXT_RECENT_VERBATIM_MESSAGES", "2")
    get_settings.cache_clear()

    create_conversation(conversation_id="conv-sum-fail", title="Summary fail")
    msgs = [
        ChatMessageInput(role="user" if i % 2 == 0 else "assistant", content="detail " * 80)
        for i in range(6)
    ]

    failing_provider = MockProvider()
    failing_provider.summarize_text = AsyncMock(side_effect=RuntimeError("HTTP 429 quota exceeded"))  # type: ignore[method-assign]

    await auth_client.patch("/api/settings", json={"context_token_limit": 1000})
    prep = await prepare_context_for_turn(
        conversation_id="conv-sum-fail",
        full_messages=msgs,
        attachments=[],
        model="gemini-2.5-flash-lite",
        provider=failing_provider,
        settings=get_settings(),
    )
    assert prep.summary_failed is True
    assert prep.warning is not None
    assert "429" in prep.warning
    assert "without discarding" in prep.warning.lower()
    # Full original context kept intact!
    assert len(prep.outgoing_messages) == len(msgs)
    assert get_context_summary("conv-sum-fail") is None
