"""Parameterised SQLite repository functions for owner, sessions, and chats."""

import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from app.database.db import get_connection


def utc_now_iso() -> str:
    """Return current UTC time formatted in ISO-8601."""
    return datetime.now(timezone.utc).isoformat()


def _parse_iso(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _date_group(iso_timestamp: str, *, now: datetime | None = None) -> str:
    ref = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).date()
    item_date = _parse_iso(iso_timestamp).date()
    delta = (ref - item_date).days
    if delta <= 0:
        return "Today"
    if delta == 1:
        return "Yesterday"
    return "Earlier"


# ---------------------------------------------------------------------------
# Owner & Sessions
# ---------------------------------------------------------------------------


def get_owner(db_path: Path | None = None) -> dict[str, Any] | None:
    """Return the single owner record if initialized."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT id, username, password_hash, created_at, updated_at FROM owner WHERE id = 1"
        ).fetchone()
    return dict(row) if row else None


def create_owner(
    *,
    username: str,
    password_hash: str,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Create the single owner row (fails with IntegrityError if already present)."""
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO owner (id, username, password_hash, created_at, updated_at)
            VALUES (1, ?, ?, ?, ?)
            """,
            (username, password_hash, now, now),
        )
        row = conn.execute(
            "SELECT id, username, created_at, updated_at FROM owner WHERE id = 1"
        ).fetchone()
    assert row is not None
    return dict(row)


def update_owner_password_hash(password_hash: str, db_path: Path | None = None) -> None:
    """Persist a rehashed Argon2id password digest."""
    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE owner SET password_hash = ?, updated_at = ? WHERE id = 1",
            (password_hash, utc_now_iso()),
        )


def create_session(
    *,
    token_hash: str,
    owner_id: int = 1,
    ttl_hours: int = 168,
    user_agent: str | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Persist a new authenticated session record (stores only token hash)."""
    now_dt = datetime.now(timezone.utc)
    expires_dt = now_dt + timedelta(hours=ttl_hours)
    session_id = f"sess-{uuid.uuid4().hex}"
    now_iso = now_dt.isoformat()
    expires_iso = expires_dt.isoformat()
    ua = (user_agent or "")[:255] or None

    with get_connection(db_path) as conn:
        conn.execute(
            "DELETE FROM sessions WHERE expires_at <= ?",
            (now_iso,),
        )
        conn.execute(
            """
            INSERT INTO sessions (id, token_hash, owner_id, created_at, expires_at, last_seen_at, user_agent)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (session_id, token_hash, owner_id, now_iso, expires_iso, now_iso, ua),
        )
    return {
        "id": session_id,
        "owner_id": owner_id,
        "created_at": now_iso,
        "expires_at": expires_iso,
    }


def get_active_session_owner(
    token_hash: str,
    db_path: Path | None = None,
) -> dict[str, Any] | None:
    """Lookup an unexpired session by SHA-256 token hash and touch last_seen_at."""
    now_iso = utc_now_iso()
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT s.id AS session_id, s.expires_at, o.id AS owner_id, o.username
            FROM sessions s
            JOIN owner o ON o.id = s.owner_id
            WHERE s.token_hash = ? AND s.expires_at > ?
            """,
            (token_hash, now_iso),
        ).fetchone()
        if row is None:
            return None
        conn.execute(
            "UPDATE sessions SET last_seen_at = ? WHERE id = ?",
            (now_iso, row["session_id"]),
        )
    return {
        "id": row["owner_id"],
        "username": row["username"],
        "session_id": row["session_id"],
        "expires_at": row["expires_at"],
    }


def delete_session_by_token_hash(token_hash: str, db_path: Path | None = None) -> None:
    """Invalidate a session on logout."""
    with get_connection(db_path) as conn:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))


def is_session_active(session_id: str, db_path: Path | None = None) -> bool:
    """Return True if the session row still exists and has not expired."""
    if not session_id:
        return False
    now_iso = utc_now_iso()
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT 1 FROM sessions WHERE id = ? AND expires_at > ?",
            (session_id, now_iso),
        ).fetchone()
    return row is not None


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------


def get_setting(key: str, db_path: Path | None = None) -> str | None:
    """Read a persisted setting value by key."""
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return str(row["value"]) if row else None


def set_setting(key: str, value: str, db_path: Path | None = None) -> None:
    """Upsert a persisted setting value."""
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO settings (key, value, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (key, value, utc_now_iso()),
        )


def list_settings(db_path: Path | None = None) -> dict[str, str]:
    """Return all persisted key/value settings."""
    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
    return {str(row["key"]): str(row["value"]) for row in rows}


# ---------------------------------------------------------------------------
# Conversations, Messages, Attachments & Artifacts
# ---------------------------------------------------------------------------


def _serialize_conversation(
    conn: sqlite3.Connection,
    row: sqlite3.Row,
    *,
    include_messages: bool = True,
) -> dict[str, Any]:
    conv_id = str(row["id"])
    updated_at = str(row["updated_at"])
    payload: dict[str, Any] = {
        "id": conv_id,
        "title": str(row["title"]),
        "model": str(row["model"]),
        "created_at": str(row["created_at"]),
        "updated_at": updated_at,
        "group": _date_group(updated_at),
        "messages": [],
    }
    if not include_messages:
        return payload

    msg_rows = conn.execute(
        """
        SELECT id, role, content, model, token_count, timestamp
        FROM messages
        WHERE conversation_id = ?
        ORDER BY rowid ASC
        """,
        (conv_id,),
    ).fetchall()

    art_rows = conn.execute(
        """
        SELECT id, message_id, filename, mime_type, content, size_bytes
        FROM artifacts
        WHERE conversation_id = ?
        ORDER BY created_at ASC, rowid ASC
        """,
        (conv_id,),
    ).fetchall()

    att_rows = conn.execute(
        """
        SELECT id, message_id, filename, content_type, size_bytes,
               LENGTH(COALESCE(extracted_text, '')) AS extracted_chars
        FROM attachments
        WHERE conversation_id = ?
        ORDER BY created_at ASC, rowid ASC
        """,
        (conv_id,),
    ).fetchall()

    arts_by_msg: dict[str | None, list[dict[str, Any]]] = {}
    for art in art_rows:
        arts_by_msg.setdefault(art["message_id"], []).append(
            {
                "id": str(art["id"]),
                "filename": str(art["filename"]),
                "mime_type": str(art["mime_type"]),
                "size_bytes": int(art["size_bytes"]),
                "content": str(art["content"]),
                "download_url": f"/api/artifacts/{art['id']}/download",
            }
        )

    atts_by_msg: dict[str | None, list[dict[str, Any]]] = {}
    for att in att_rows:
        content_type = str(att["content_type"])
        att_id = str(att["id"])
        atts_by_msg.setdefault(att["message_id"], []).append(
            {
                "id": att_id,
                "filename": str(att["filename"]),
                "content_type": content_type,
                "size_bytes": int(att["size_bytes"]),
                "is_image": content_type.startswith("image/"),
                "extracted_chars": int(att["extracted_chars"] or 0),
                "preview_url": f"/api/files/{att_id}/preview",
            }
        )

    messages: list[dict[str, Any]] = []
    for msg in msg_rows:
        msg_id = str(msg["id"])
        item: dict[str, Any] = {
            "id": msg_id,
            "role": str(msg["role"]),
            "content": str(msg["content"]),
            "token_count": int(msg["token_count"]),
            "timestamp": str(msg["timestamp"]),
        }
        if msg["model"]:
            item["model"] = str(msg["model"])
        if msg_id in atts_by_msg:
            item["attachments"] = atts_by_msg[msg_id]
        if msg_id in arts_by_msg:
            item["artifacts"] = arts_by_msg[msg_id]
        messages.append(item)

    payload["messages"] = messages
    return payload


def list_conversations(
    *,
    query: str | None = None,
    include_messages: bool = True,
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    """List conversations ordered by most recently updated, with optional search."""
    with get_connection(db_path) as conn:
        if query and query.strip():
            pattern = f"%{query.strip()}%"
            rows = conn.execute(
                """
                SELECT DISTINCT c.id, c.title, c.model, c.created_at, c.updated_at
                FROM conversations c
                LEFT JOIN messages m ON m.conversation_id = c.id
                WHERE c.title LIKE ? OR m.content LIKE ?
                ORDER BY c.updated_at DESC, c.rowid DESC
                """,
                (pattern, pattern),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, title, model, created_at, updated_at
                FROM conversations
                ORDER BY updated_at DESC, rowid DESC
                """
            ).fetchall()
        return [
            _serialize_conversation(conn, row, include_messages=include_messages)
            for row in rows
        ]


def get_conversation(
    conversation_id: str,
    db_path: Path | None = None,
) -> dict[str, Any] | None:
    """Fetch a single conversation with all messages, attachments, and artifacts."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT id, title, model, created_at, updated_at FROM conversations WHERE id = ?",
            (conversation_id,),
        ).fetchone()
        if row is None:
            return None
        return _serialize_conversation(conn, row, include_messages=True)


def create_conversation(
    *,
    title: str = "New chat",
    model: str = "gemini-3.1-flash-lite",
    conversation_id: str | None = None,
    created_at: str | None = None,
    updated_at: str | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Create a new conversation row in SQLite."""
    conv_id = conversation_id or f"conv-{uuid.uuid4().hex[:12]}"
    created = created_at or utc_now_iso()
    updated = updated_at or created
    clean_title = title.strip()[:120] or "New chat"

    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO conversations (id, title, model, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (conv_id, clean_title, model, created, updated),
        )
        row = conn.execute(
            "SELECT id, title, model, created_at, updated_at FROM conversations WHERE id = ?",
            (conv_id,),
        ).fetchone()
        assert row is not None
        return _serialize_conversation(conn, row, include_messages=True)


def update_conversation(
    conversation_id: str,
    *,
    title: str | None = None,
    model: str | None = None,
    db_path: Path | None = None,
) -> dict[str, Any] | None:
    """Rename a conversation and/or update its recorded model."""
    with get_connection(db_path) as conn:
        existing = conn.execute(
            "SELECT id, title, model FROM conversations WHERE id = ?",
            (conversation_id,),
        ).fetchone()
        if existing is None:
            return None

        new_title = title.strip()[:120] if title is not None and title.strip() else str(existing["title"])
        new_model = model.strip()[:128] if model is not None and model.strip() else str(existing["model"])
        now = utc_now_iso()

        conn.execute(
            "UPDATE conversations SET title = ?, model = ?, updated_at = ? WHERE id = ?",
            (new_title, new_model, now, conversation_id),
        )
        row = conn.execute(
            "SELECT id, title, model, created_at, updated_at FROM conversations WHERE id = ?",
            (conversation_id,),
        ).fetchone()
        assert row is not None
        return _serialize_conversation(conn, row, include_messages=True)


def delete_conversation_with_files(
    conversation_id: str,
    db_path: Path | None = None,
) -> tuple[bool, list[dict[str, Any]], list[dict[str, Any]]]:
    """Delete a conversation row and return associated attachment/artifact records for cleanup."""
    with get_connection(db_path) as conn:
        att_rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT id, storage_path, provider_file_name, provider_file_uri
                FROM attachments
                WHERE conversation_id = ?
                """,
                (conversation_id,),
            ).fetchall()
        ]
        art_rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT id, storage_path, filename
                FROM artifacts
                WHERE conversation_id = ?
                """,
                (conversation_id,),
            ).fetchall()
        ]
        cursor = conn.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))
        return cursor.rowcount > 0, att_rows, art_rows


def delete_conversation(
    conversation_id: str,
    db_path: Path | None = None,
) -> bool:
    """Delete a conversation and cascade-delete dependent DB rows."""
    deleted, _atts, _arts = delete_conversation_with_files(conversation_id, db_path=db_path)
    return deleted


def create_attachment(
    *,
    attachment_id: str,
    conversation_id: str,
    filename: str,
    storage_path: str,
    content_type: str,
    size_bytes: int,
    extracted_text: str | None = None,
    provider_file_uri: str | None = None,
    provider_file_name: str | None = None,
    provider_expires_at: str | None = None,
    message_id: str | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Insert an uploaded attachment record into SQLite."""
    ts = utc_now_iso()
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO attachments (
                id, conversation_id, message_id, filename, storage_path,
                content_type, size_bytes, extracted_text,
                provider_file_uri, provider_file_name, provider_expires_at, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                attachment_id,
                conversation_id,
                message_id,
                filename,
                storage_path,
                content_type,
                size_bytes,
                extracted_text,
                provider_file_uri,
                provider_file_name,
                provider_expires_at,
                ts,
            ),
        )
    return {
        "id": attachment_id,
        "conversation_id": conversation_id,
        "message_id": message_id,
        "filename": filename,
        "storage_path": storage_path,
        "content_type": content_type,
        "size_bytes": size_bytes,
        "is_image": content_type.startswith("image/"),
        "extracted_chars": len(extracted_text) if extracted_text else 0,
        "preview_url": f"/api/files/{attachment_id}/preview",
        "provider_file_uri": provider_file_uri,
        "provider_file_name": provider_file_name,
        "provider_expires_at": provider_expires_at,
        "created_at": ts,
    }


def get_attachment(attachment_id: str, db_path: Path | None = None) -> dict[str, Any] | None:
    """Fetch a single attachment record including extracted text and provider metadata."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT id, conversation_id, message_id, filename, storage_path,
                   content_type, size_bytes, extracted_text,
                   provider_file_uri, provider_file_name, provider_expires_at, created_at
            FROM attachments
            WHERE id = ?
            """,
            (attachment_id,),
        ).fetchone()
    return dict(row) if row else None


def get_attachments_by_ids(
    attachment_ids: list[str],
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Fetch multiple attachments by ID using parameterised placeholders."""
    clean_ids = [aid for aid in attachment_ids if aid]
    if not clean_ids:
        return []
    placeholders = ",".join("?" for _ in clean_ids)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT id, conversation_id, message_id, filename, storage_path,
                   content_type, size_bytes, extracted_text,
                   provider_file_uri, provider_file_name, provider_expires_at, created_at
            FROM attachments
            WHERE id IN ({placeholders})
            """,
            tuple(clean_ids),
        ).fetchall()
    return [dict(r) for r in rows]


def link_attachments_to_message(
    attachment_ids: list[str],
    message_id: str,
    conversation_id: str,
    db_path: Path | None = None,
) -> None:
    """Associate uploaded attachment records with a persisted user message."""
    clean_ids = [aid for aid in attachment_ids if aid]
    if not clean_ids:
        return
    placeholders = ",".join("?" for _ in clean_ids)
    with get_connection(db_path) as conn:
        conn.execute(
            f"""
            UPDATE attachments
            SET message_id = ?
            WHERE conversation_id = ? AND id IN ({placeholders})
            """,
            (message_id, conversation_id, *clean_ids),
        )


def update_attachment_provider_file(
    *,
    attachment_id: str,
    provider_file_uri: str | None,
    provider_file_name: str | None,
    provider_expires_at: str | None,
    db_path: Path | None = None,
) -> None:
    """Update cached Gemini File API URI and 48h expiration timestamp."""
    with get_connection(db_path) as conn:
        conn.execute(
            """
            UPDATE attachments
            SET provider_file_uri = ?, provider_file_name = ?, provider_expires_at = ?
            WHERE id = ?
            """,
            (provider_file_uri, provider_file_name, provider_expires_at, attachment_id),
        )


def add_message(
    *,
    conversation_id: str,
    role: str,
    content: str,
    model: str | None = None,
    token_count: int = 0,
    message_id: str | None = None,
    timestamp: str | None = None,
    attachments: list[dict[str, Any]] | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Persist a chat message and optional attachment metadata."""
    msg_id = message_id or f"msg-{uuid.uuid4().hex[:12]}"
    ts = timestamp or utc_now_iso()

    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO messages (id, conversation_id, role, content, model, token_count, timestamp)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (msg_id, conversation_id, role, content, model, token_count, ts),
        )
        if attachments:
            for att in attachments:
                att_id = str(att.get("id") or f"att-{uuid.uuid4().hex[:12]}")
                existing_att = conn.execute(
                    "SELECT id, conversation_id FROM attachments WHERE id = ?",
                    (att_id,),
                ).fetchone()
                if existing_att is not None:
                    # Link pre-uploaded attachment to this user message cleanly
                    if str(existing_att["conversation_id"]) == conversation_id:
                        conn.execute(
                            "UPDATE attachments SET message_id = ? WHERE id = ?",
                            (msg_id, att_id),
                        )
                        continue
                    att_id = f"att-{uuid.uuid4().hex[:12]}"
                filename = str(att.get("filename") or "attachment")[:255]
                conn.execute(
                    """
                    INSERT INTO attachments (id, conversation_id, message_id, filename, storage_path, content_type, size_bytes, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        att_id,
                        conversation_id,
                        msg_id,
                        filename,
                        str(att.get("storage_path") or f"pending/{filename}"),
                        str(att.get("content_type") or "application/octet-stream"),
                        int(att.get("size_bytes") or 0),
                        ts,
                    ),
                )
        conn.execute(
            "UPDATE conversations SET updated_at = ? WHERE id = ?",
            (ts, conversation_id),
        )

    return {
        "id": msg_id,
        "conversation_id": conversation_id,
        "role": role,
        "content": content,
        "model": model,
        "token_count": token_count,
        "timestamp": ts,
    }


def delete_trailing_assistant_messages(
    conversation_id: str,
    db_path: Path | None = None,
) -> int:
    """Remove assistant replies after the latest user turn (for regeneration)."""
    with get_connection(db_path) as conn:
        last_user = conn.execute(
            """
            SELECT rowid FROM messages
            WHERE conversation_id = ? AND role = 'user'
            ORDER BY rowid DESC
            LIMIT 1
            """,
            (conversation_id,),
        ).fetchone()
        if last_user is None:
            return 0
        cursor = conn.execute(
            """
            DELETE FROM messages
            WHERE conversation_id = ? AND rowid > ?
            """,
            (conversation_id, last_user["rowid"]),
        )
        return cursor.rowcount


def save_artifact(
    *,
    artifact_id: str,
    conversation_id: str,
    message_id: str | None,
    filename: str,
    content: str,
    mime_type: str = "text/markdown",
    storage_path: str | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Persist a generated Markdown artifact record in SQLite."""
    size_bytes = len(content.encode("utf-8"))
    ts = utc_now_iso()
    path_value = storage_path or f"artifacts/{artifact_id}/{filename}"

    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO artifacts (id, conversation_id, message_id, filename, storage_path, mime_type, content, size_bytes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                content = excluded.content,
                size_bytes = excluded.size_bytes,
                message_id = excluded.message_id
            """,
            (
                artifact_id,
                conversation_id,
                message_id,
                filename,
                path_value,
                mime_type,
                content,
                size_bytes,
                ts,
            ),
        )
    return {
        "id": artifact_id,
        "conversation_id": conversation_id,
        "message_id": message_id,
        "filename": filename,
        "mime_type": mime_type,
        "size_bytes": size_bytes,
        "content": content,
        "download_url": f"/api/artifacts/{artifact_id}/download",
    }


def get_artifact(artifact_id: str, db_path: Path | None = None) -> dict[str, Any] | None:
    """Retrieve a persisted Markdown artifact by ID."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT id, conversation_id, message_id, filename, storage_path, mime_type, content, size_bytes, created_at
            FROM artifacts
            WHERE id = ?
            """,
            (artifact_id,),
        ).fetchone()
    return dict(row) if row else None


# ---------------------------------------------------------------------------
# Context Summaries (Phase 6)
# ---------------------------------------------------------------------------


def get_context_summary(
    conversation_id: str,
    db_path: Path | None = None,
) -> dict[str, Any] | None:
    """Return persisted rolling summary for a conversation, if any."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT conversation_id, summary, token_count, updated_at
            FROM context_summaries
            WHERE conversation_id = ?
            """,
            (conversation_id,),
        ).fetchone()
    return dict(row) if row else None


def upsert_context_summary(
    *,
    conversation_id: str,
    summary: str,
    token_count: int,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Insert or update the rolling context summary for a conversation."""
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO context_summaries (conversation_id, summary, token_count, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(conversation_id) DO UPDATE SET
                summary = excluded.summary,
                token_count = excluded.token_count,
                updated_at = excluded.updated_at
            """,
            (conversation_id, summary, token_count, now),
        )
    return {
        "conversation_id": conversation_id,
        "summary": summary,
        "token_count": token_count,
        "updated_at": now,
    }


def record_api_usage_event(
    *,
    conversation_id: str | None,
    model: str,
    input_tokens: int,
    output_tokens: int,
    request_type: str = "chat",
    estimated: bool = True,
    duration_seconds: int = 0,
    db_path: Path | None = None,
) -> None:
    """Append a usage row (tokens and/or live voice session duration)."""
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO api_usage (
                conversation_id, model, input_tokens, output_tokens,
                request_type, estimated, duration_seconds, timestamp
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                conversation_id,
                model,
                input_tokens,
                output_tokens,
                request_type,
                1 if estimated else 0,
                max(0, int(duration_seconds)),
                utc_now_iso(),
            ),
        )


def seed_demo_conversations_if_empty(db_path: Path | None = None) -> bool:
    """Seed the 4 mockup conversations once when brand new and never after deletion."""
    from app.providers.mock_provider import (
        MOCK_DBMS_ARTIFACT_ID,
        MOCK_DBMS_CONTENT,
        MOCK_DBMS_FILENAME,
    )

    if get_setting("demo_seeded", db_path=db_path) == "true":
        return False

    with get_connection(db_path) as conn:
        count_row = conn.execute("SELECT COUNT(*) AS cnt FROM conversations").fetchone()
        if count_row and int(count_row["cnt"]) > 0:
            return False

    now = datetime.now(timezone.utc)
    today_early = (now - timedelta(hours=2)).isoformat()
    today_later = (now - timedelta(minutes=30)).isoformat()
    yesterday_early = (now - timedelta(days=1, hours=4)).isoformat()
    yesterday_later = (now - timedelta(days=1, hours=1)).isoformat()

    create_conversation(
        conversation_id="conv-python-automation",
        title="Python automation",
        model="gemini-3.1-flash-lite",
        created_at=today_early,
        updated_at=today_early,
        db_path=db_path,
    )
    add_message(
        conversation_id="conv-python-automation",
        message_id="msg-py-1",
        role="user",
        content="Give me a clean pattern to automate daily CSV backups in Python.",
        timestamp=today_early,
        db_path=db_path,
    )
    add_message(
        conversation_id="conv-python-automation",
        message_id="msg-py-2",
        role="assistant",
        content=(
            "Use `pathlib` and `shutil` with timestamped filenames:\n\n"
            "```python\n"
            "from datetime import datetime\n"
            "from pathlib import Path\n"
            "import shutil\n\n"
            "def backup_csv(src: Path, dst_dir: Path) -> Path:\n"
            "    dst_dir.mkdir(parents=True, exist_ok=True)\n"
            "    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')\n"
            "    target = dst_dir / f'{src.stem}_{stamp}{src.suffix}'\n"
            "    shutil.copy2(src, target)\n"
            "    return target\n"
            "```"
        ),
        model="gemini-3.1-flash-lite",
        timestamp=today_early,
        db_path=db_path,
    )

    create_conversation(
        conversation_id="conv-dbms-revision",
        title="DBMS revision",
        model="gemini-3.1-flash-lite",
        created_at=today_later,
        updated_at=today_later,
        db_path=db_path,
    )
    add_message(
        conversation_id="conv-dbms-revision",
        message_id="msg-dbms-1",
        role="user",
        content="Summarise my DBMS notes and create a Markdown file.",
        timestamp=today_later,
        attachments=[
            {
                "id": "att-unit-1",
                "filename": "Unit_1.pdf",
                "content_type": "application/pdf",
                "size_bytes": 428_512,
            }
        ],
        db_path=db_path,
    )
    add_message(
        conversation_id="conv-dbms-revision",
        message_id="msg-dbms-2",
        role="assistant",
        content=(
            "I've summarised the key database concepts from your notes.\n\n"
            "### Database fundamentals\n\n"
            "A DBMS manages data storage, retrieval, security and consistency."
        ),
        model="gemini-3.1-flash-lite",
        timestamp=today_later,
        db_path=db_path,
    )
    save_artifact(
        artifact_id=MOCK_DBMS_ARTIFACT_ID,
        conversation_id="conv-dbms-revision",
        message_id="msg-dbms-2",
        filename=MOCK_DBMS_FILENAME,
        content=MOCK_DBMS_CONTENT,
        db_path=db_path,
    )

    create_conversation(
        conversation_id="conv-docker-learning",
        title="Docker learning",
        model="gemini-3.1-flash-lite",
        created_at=yesterday_early,
        updated_at=yesterday_early,
        db_path=db_path,
    )
    add_message(
        conversation_id="conv-docker-learning",
        message_id="msg-dk-1",
        role="user",
        content="Why should containers run as a non-root user?",
        timestamp=yesterday_early,
        db_path=db_path,
    )
    add_message(
        conversation_id="conv-docker-learning",
        message_id="msg-dk-2",
        role="assistant",
        content=(
            "Running as a non-root user reduces blast radius if a container process is compromised:\n\n"
            "- Prevents modifying system binaries or packages inside the image.\n"
            "- Limits host-level risk when volumes are bind-mounted.\n"
            "- Supports stricter read-only root filesystems."
        ),
        model="gemini-3.1-flash-lite",
        timestamp=yesterday_early,
        db_path=db_path,
    )

    create_conversation(
        conversation_id="conv-ai-research",
        title="AI research",
        model="gemini-3.8-flash",
        created_at=yesterday_later,
        updated_at=yesterday_later,
        db_path=db_path,
    )
    add_message(
        conversation_id="conv-ai-research",
        message_id="msg-ai-1",
        role="user",
        content="Explain why context window compression matters for free-tier APIs.",
        timestamp=yesterday_later,
        db_path=db_path,
    )
    add_message(
        conversation_id="conv-ai-research",
        message_id="msg-ai-2",
        role="assistant",
        content=(
            "Free-tier models enforce strict token-per-minute (TPM) and context limits. "
            "Summarising older turns keeps active prompts compact while preserving the full transcript in SQLite."
        ),
        model="gemini-3.8-flash",
        timestamp=yesterday_later,
        db_path=db_path,
    )

    set_setting("demo_seeded", "true", db_path=db_path)
    return True
