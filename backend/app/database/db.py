"""SQLite connection management and idempotent schema initialization."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from app.config import get_settings

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS owner (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    token_hash TEXT NOT NULL UNIQUE,
    owner_id INTEGER NOT NULL REFERENCES owner(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    user_agent TEXT
);

CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    model TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('system', 'user', 'assistant')),
    content TEXT NOT NULL,
    model TEXT,
    token_count INTEGER NOT NULL DEFAULT 0,
    timestamp TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS attachments (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    message_id TEXT REFERENCES messages(id) ON DELETE SET NULL,
    filename TEXT NOT NULL,
    storage_path TEXT NOT NULL,
    content_type TEXT NOT NULL,
    size_bytes INTEGER NOT NULL DEFAULT 0,
    extracted_text TEXT,
    provider_file_uri TEXT,
    provider_file_name TEXT,
    provider_expires_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS context_summaries (
    conversation_id TEXT PRIMARY KEY REFERENCES conversations(id) ON DELETE CASCADE,
    summary TEXT NOT NULL,
    token_count INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS api_usage (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT REFERENCES conversations(id) ON DELETE SET NULL,
    model TEXT NOT NULL,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    request_type TEXT NOT NULL DEFAULT 'chat',
    estimated INTEGER NOT NULL DEFAULT 1,
    duration_seconds INTEGER NOT NULL DEFAULT 0,
    timestamp TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS artifacts (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    message_id TEXT REFERENCES messages(id) ON DELETE SET NULL,
    filename TEXT NOT NULL,
    storage_path TEXT NOT NULL,
    mime_type TEXT NOT NULL DEFAULT 'text/markdown',
    content TEXT NOT NULL DEFAULT '',
    size_bytes INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS model_daily_usage (
    pt_date TEXT NOT NULL,
    model_id TEXT NOT NULL,
    requests_used INTEGER NOT NULL DEFAULT 0,
    exhausted_by_api INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (pt_date, model_id)
);

CREATE INDEX IF NOT EXISTS idx_messages_conversation_time
    ON messages (conversation_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_sessions_token_hash
    ON sessions (token_hash);
CREATE INDEX IF NOT EXISTS idx_sessions_expires_at
    ON sessions (expires_at);
CREATE INDEX IF NOT EXISTS idx_attachments_conversation
    ON attachments (conversation_id);
CREATE INDEX IF NOT EXISTS idx_artifacts_conversation
    ON artifacts (conversation_id);
CREATE INDEX IF NOT EXISTS idx_api_usage_timestamp
    ON api_usage (timestamp);
"""


def _open_connection(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=10.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    return conn


@contextmanager
def get_connection(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Yield a parameterised SQLite connection with foreign keys enforced."""
    resolved = db_path if db_path is not None else get_settings().sqlite_path
    conn = _open_connection(resolved)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _migrate_schema(conn: sqlite3.Connection) -> None:
    """Apply additive column migrations safely for existing SQLite databases."""
    cols = {
        str(row["name"])
        for row in conn.execute("PRAGMA table_info(attachments)").fetchall()
    }
    additions = [
        ("extracted_text", "TEXT"),
        ("provider_file_uri", "TEXT"),
        ("provider_file_name", "TEXT"),
        ("provider_expires_at", "TEXT"),
    ]
    for col_name, col_type in additions:
        if col_name not in cols:
            conn.execute(f"ALTER TABLE attachments ADD COLUMN {col_name} {col_type}")

    usage_cols = {
        str(row["name"])
        for row in conn.execute("PRAGMA table_info(api_usage)").fetchall()
    }
    if "duration_seconds" not in usage_cols:
        conn.execute(
            "ALTER TABLE api_usage ADD COLUMN duration_seconds INTEGER NOT NULL DEFAULT 0"
        )


def init_database(db_path: Path | None = None) -> Path:
    """Ensure SQLite database file, WAL mode, and all 9 tables exist."""
    resolved = db_path if db_path is not None else get_settings().sqlite_path
    with get_connection(resolved) as conn:
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.executescript(SCHEMA_SQL)
        _migrate_schema(conn)
    return resolved
