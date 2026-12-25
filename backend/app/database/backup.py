"""WAL-safe SQLite online backup and integrity-verified restore helpers."""

import sqlite3
from pathlib import Path


def verify_sqlite_integrity(db_path: Path) -> bool:
    """Return True if SQLite reports `ok` for `PRAGMA integrity_check`."""
    if not db_path.is_file():
        return False
    conn = sqlite3.connect(str(db_path), timeout=10.0)
    try:
        row = conn.execute("PRAGMA integrity_check;").fetchone()
        return bool(row and str(row[0]).lower() == "ok")
    finally:
        conn.close()


def backup_sqlite_database(source_path: Path, dest_path: Path) -> Path:
    """Create a consistent online snapshot using sqlite3.Connection.backup() (WAL-safe)."""
    if not source_path.is_file():
        raise FileNotFoundError(f"Source SQLite database not found: {source_path}")

    dest_path.parent.mkdir(parents=True, exist_ok=True)
    if dest_path.exists():
        dest_path.unlink()

    src_conn = sqlite3.connect(str(source_path), timeout=15.0)
    dst_conn = sqlite3.connect(str(dest_path), timeout=15.0)
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()

    if not verify_sqlite_integrity(dest_path):
        raise RuntimeError(f"Backup integrity check failed: {dest_path}")
    return dest_path


def restore_sqlite_database(backup_path: Path, target_path: Path) -> Path:
    """Verify backup integrity, remove stale WAL/SHM sidecars, and restore atomically."""
    if not verify_sqlite_integrity(backup_path):
        raise RuntimeError(f"Refusing to restore corrupt SQLite backup: {backup_path}")

    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target_path.with_suffix(target_path.suffix + ".restore_tmp")
    if tmp_path.exists():
        tmp_path.unlink()

    src_conn = sqlite3.connect(str(backup_path), timeout=15.0)
    dst_conn = sqlite3.connect(str(tmp_path), timeout=15.0)
    try:
        src_conn.backup(dst_conn)
        # Clear restored sessions so pre-restore or revoked tokens can never be revived
        has_sessions = dst_conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'sessions'"
        ).fetchone()
        if has_sessions is not None:
            dst_conn.execute("DELETE FROM sessions;")
            dst_conn.commit()
    finally:
        dst_conn.close()
        src_conn.close()

    for suffix in ("-wal", "-shm"):
        sidecar = Path(f"{target_path}{suffix}")
        if sidecar.exists():
            sidecar.unlink()

    tmp_path.replace(target_path)
    if not verify_sqlite_integrity(target_path):
        raise RuntimeError(f"Restored database failed integrity check: {target_path}")
    return target_path
