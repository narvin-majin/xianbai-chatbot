"""Tests for mocked SSE streaming endpoint, SQLite persistence, and artifact safety."""

import json

from httpx import AsyncClient


def _parse_sse(raw: str) -> list[tuple[str, dict]]:
    """Parse SSE text stream into (event_name, json_data) tuples."""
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


async def test_stream_chat_emits_markdown_and_dbms_artifact(auth_client: AsyncClient) -> None:
    request_body = {
        "conversation_id": "conv-dbms-revision",
        "model": "gemini-3.5-flash-lite",
        "messages": [
            {
                "role": "user",
                "content": "Summarise my DBMS notes and create a Markdown file.",
            }
        ],
        "attachments": [
            {
                "id": "att-1",
                "filename": "Unit_1.pdf",
                "content_type": "application/pdf",
                "size_bytes": 1024,
            }
        ],
    }

    async with auth_client.stream("POST", "/api/chat/stream", json=request_body) as response:
        assert response.status_code == 200
        assert "text/event-stream" in response.headers["content-type"]
        assert response.headers.get("x-accel-buffering") == "no"
        raw = (await response.aread()).decode("utf-8")

    events = _parse_sse(raw)
    event_names = [name for name, _ in events]
    assert event_names[0] == "meta"
    assert "token" in event_names
    assert "artifact" in event_names
    assert "usage" in event_names
    assert event_names[-1] == "done"

    meta = next(data for name, data in events if name == "meta")
    assert meta["model"] == "gemini-3.5-flash-lite"
    assert meta["provider"] == "mock"
    assert meta["estimated"] is True

    combined_text = "".join(data["delta"] for name, data in events if name == "token")
    assert "Database fundamentals" in combined_text
    assert "Unit_1.pdf" in combined_text

    artifact = next(data for name, data in events if name == "artifact")
    assert artifact["filename"] == "DBMS_notes.md"
    assert artifact["mime_type"] == "text/markdown"
    assert artifact["download_url"].startswith("/api/artifacts/")

    usage = next(data for name, data in events if name == "usage")
    assert usage["estimated"] is True
    assert usage["provider_model"] == "gemini-3.5-flash-lite"
    assert usage["output_tokens"] > 0

    dl_response = await auth_client.get(artifact["download_url"])
    assert dl_response.status_code == 200
    assert "text/markdown" in dl_response.headers["content-type"]
    assert "DBMS_notes.md" in dl_response.headers["content-disposition"]
    assert dl_response.headers["x-content-type-options"] == "nosniff"
    assert "# DBMS Revision Notes" in dl_response.text


async def test_stream_chat_preserves_manual_model_selection(auth_client: AsyncClient) -> None:
    request_body = {
        "conversation_id": "conv-manual",
        "model": "gemini-4-hydrogen",
        "messages": [{"role": "user", "content": "Explain ACID briefly."}],
    }
    response = await auth_client.post("/api/chat/stream", json=request_body)
    assert response.status_code == 200
    events = _parse_sse(response.text)
    meta = next(data for name, data in events if name == "meta")
    done = next(data for name, data in events if name == "done")
    assert meta["model"] == "gemini-4-hydrogen"
    assert done["model"] == "gemini-4-hydrogen"


async def test_stream_chat_rejects_unsupported_model(auth_client: AsyncClient) -> None:
    request_body = {
        "conversation_id": "conv-bad",
        "model": "unknown-paid-model",
        "messages": [{"role": "user", "content": "Hello"}],
    }
    response = await auth_client.post("/api/chat/stream", json=request_body)
    assert response.status_code == 400
    assert "Unsupported model" in response.json()["detail"]


async def test_artifact_download_blocks_path_traversal(auth_client: AsyncClient) -> None:
    response = await auth_client.get("/api/artifacts/..%2Fetc%2Fpasswd/download")
    assert response.status_code in (400, 404)

    bad_id = await auth_client.get("/api/artifacts/bad!id/download")
    assert bad_id.status_code == 400

    missing = await auth_client.get("/api/artifacts/nonexistent-artifact/download")
    assert missing.status_code == 404


async def test_stream_chat_incognito_skips_sqlite_history_but_logs_usage(
    auth_client: AsyncClient,
) -> None:
    from app.database.db import get_connection
    from app.database.repository import get_conversation

    incognito_id = "conv-secret-incognito"
    response = await auth_client.post(
        "/api/chat/stream",
        json={
            "conversation_id": incognito_id,
            "model": "gemini-3.5-flash-lite",
            "incognito": True,
            "messages": [{"role": "user", "content": "Private question about exams."}],
        },
    )
    assert response.status_code == 200
    events = _parse_sse(response.text)
    assert any(name == "token" for name, _ in events)
    assert events[-1][0] == "done"

    # Must NOT persist conversation or messages
    assert get_conversation(incognito_id) is None

    # Must STILL record honest anonymous api_usage row (conversation_id IS NULL)
    with get_connection() as conn:
        usage_row = conn.execute(
            "SELECT conversation_id, model, request_type, output_tokens FROM api_usage WHERE conversation_id IS NULL ORDER BY id DESC LIMIT 1"
        ).fetchone()
    assert usage_row is not None
    assert usage_row["model"] == "gemini-3.5-flash-lite"
    assert usage_row["request_type"] == "chat"
    assert int(usage_row["output_tokens"]) > 0
