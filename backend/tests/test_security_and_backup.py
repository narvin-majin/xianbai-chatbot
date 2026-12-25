"""Offline Phase 8 tests: WAL-safe SQLite backup/restore, security headers, and secret hygiene."""

import re
import sqlite3
from pathlib import Path

import pytest
import yaml

from app.database.backup import (
    backup_sqlite_database,
    restore_sqlite_database,
    verify_sqlite_integrity,
)
from app.database.db import get_connection, init_database
from app.database.repository import add_message, create_conversation

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_sqlite_online_backup_and_restore_roundtrip(tmp_path: Path) -> None:
    live_db = tmp_path / "live" / "chatbot.sqlite3"
    backup_file = tmp_path / "backups" / "snapshot.sqlite3"

    init_database(live_db)
    create_conversation(conversation_id="conv-bak", title="Backup check", db_path=live_db)
    add_message(
        conversation_id="conv-bak",
        role="user",
        content="Ensure WAL snapshot preserves this message.",
        db_path=live_db,
    )
    # Seed an owner + active session to confirm restore clears sessions (SEC-03)
    from app.database.repository import create_owner, create_session

    create_owner(username="owner", password_hash="dummy-hash", db_path=live_db)
    create_session(token_hash="pre-restore-hash", owner_id=1, db_path=live_db)

    # Create online backup while DB is in WAL mode
    created = backup_sqlite_database(live_db, backup_file)
    assert created.is_file()
    assert verify_sqlite_integrity(created) is True

    # Mutate live DB after snapshot
    add_message(
        conversation_id="conv-bak",
        role="assistant",
        content="Post-backup message that should vanish after restore.",
        db_path=live_db,
    )

    # Plant stale sidecar file to ensure restore cleans it up
    stale_wal = Path(f"{live_db}-wal")
    stale_wal.write_bytes(b"stale-wal-bytes")

    restore_sqlite_database(backup_file, live_db)
    assert not stale_wal.exists()
    assert verify_sqlite_integrity(live_db) is True

    with get_connection(live_db) as conn:
        rows = conn.execute(
            "SELECT content FROM messages WHERE conversation_id = 'conv-bak' ORDER BY rowid ASC"
        ).fetchall()
        session_count = conn.execute("SELECT COUNT(*) AS cnt FROM sessions").fetchone()["cnt"]
    assert [r["content"] for r in rows] == ["Ensure WAL snapshot preserves this message."]
    assert int(session_count) == 0


def test_restore_refuses_corrupt_backup_without_damaging_live_db(tmp_path: Path) -> None:
    live_db = tmp_path / "live.sqlite3"
    init_database(live_db)
    create_conversation(conversation_id="conv-safe", title="Keep safe", db_path=live_db)

    corrupt = tmp_path / "corrupt.sqlite3"
    corrupt.write_bytes(b"this is definitely not a sqlite database")

    with pytest.raises((RuntimeError, sqlite3.DatabaseError)):
        restore_sqlite_database(corrupt, live_db)

    assert verify_sqlite_integrity(live_db) is True


def test_nginx_and_compose_security_hardening() -> None:
    nginx_conf = (REPO_ROOT / "frontend" / "nginx.conf").read_text(encoding="utf-8")
    assert "map $http_x_forwarded_proto $proxy_x_forwarded_proto" in nginx_conf
    assert "proxy_set_header X-Forwarded-Proto $proxy_x_forwarded_proto;" in nginx_conf
    assert "proxy_set_header X-Forwarded-Host $http_host;" in nginx_conf
    assert 'X-Content-Type-Options "nosniff"' in nginx_conf
    assert 'X-Frame-Options "DENY"' in nginx_conf
    assert 'Referrer-Policy "same-origin"' in nginx_conf
    assert "Content-Security-Policy" in nginx_conf
    assert "worker-src 'self' blob:" in nginx_conf
    assert "wss:" in nginx_conf
    assert "server_tokens off;" in nginx_conf

    compose = yaml.safe_load((REPO_ROOT / "compose.yaml").read_text(encoding="utf-8"))
    for name in ("backend", "frontend"):
        svc = compose["services"][name]
        assert svc["restart"] == "unless-stopped"
        assert "healthcheck" in svc
        assert "no-new-privileges:true" in svc.get("security_opt", [])

    frontend_ports = compose["services"]["frontend"]["ports"]
    assert all(str(p).startswith("127.0.0.1:") for p in frontend_ports)

    restore_text = (REPO_ROOT / "scripts" / "restore.sh").read_text(encoding="utf-8")
    assert "DELETE FROM sessions;" in restore_text

    dockerfile_text = (REPO_ROOT / "frontend" / "Dockerfile").read_text(encoding="utf-8")
    assert "package-lock.json" in dockerfile_text
    assert "npm ci --no-audit --no-fund" in dockerfile_text


def test_no_secrets_leaked_in_frontend_source_or_dist() -> None:
    secret_patterns = [
        re.compile(r"AIza[0-9A-Za-z_-]{20,}"),
        re.compile(r"GEMINI_API_KEY\s*=\s*['\"]?AIza"),
        re.compile(r"-----BEGIN (?:RSA |EC )?PRIVATE KEY-----"),
    ]
    scan_dirs = [REPO_ROOT / "frontend" / "src", REPO_ROOT / "frontend" / "dist"]
    checked = 0
    for scan_dir in scan_dirs:
        if not scan_dir.exists():
            continue
        for file_path in scan_dir.rglob("*"):
            if not file_path.is_file() or file_path.suffix.lower() not in {
                ".ts",
                ".tsx",
                ".js",
                ".css",
                ".html",
                ".json",
            }:
                continue
            text = file_path.read_text(encoding="utf-8", errors="ignore")
            checked += 1
            for pattern in secret_patterns:
                assert not pattern.search(text), f"Potential secret found in {file_path}"
    assert checked > 0
