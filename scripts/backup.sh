#!/usr/bin/env bash
set -euo pipefail

# Personal AI Chatbot V1.0 — Safe WAL-aware backup script
# Creates a timestamped .tar.gz containing:
#   - Consistent online SQLite backup (db/chatbot.sqlite3 via sqlite3.Connection.backup())
#   - Uploaded files (uploads/)
#   - Generated Markdown artifacts (artifacts/)
#   - manifest.txt with SHA-256 checksums

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
BACKUP_DIR="${BACKUP_DIR:-${REPO_ROOT}/backups}"
KEEP_BACKUPS="${KEEP_BACKUPS:-14}"
TIMESTAMP="$(date -u +%Y%m%d_%H%M%S)"
ARCHIVE_NAME="chatbot_${TIMESTAMP}.tar.gz"
ARCHIVE_PATH="${BACKUP_DIR}/${ARCHIVE_NAME}"
STAGE_DIR="$(mktemp -d)"

cleanup() {
  rm -rf "${STAGE_DIR}"
}
trap cleanup EXIT

mkdir -p "${BACKUP_DIR}" "${STAGE_DIR}/db" "${STAGE_DIR}/uploads" "${STAGE_DIR}/artifacts"

cd "${REPO_ROOT}"

# Prefer online backup inside the running backend container (WAL-safe)
if command -v docker >/dev/null 2>&1 && docker compose ps --status running backend >/dev/null 2>&1 && [[ -n "$(docker compose ps -q backend)" ]]; then
  echo "[backup] Creating online SQLite backup inside chatbot-backend..."
  docker compose exec -T backend python -c "
from pathlib import Path
from app.database.backup import backup_sqlite_database
backup_sqlite_database(Path('/app/data/db/chatbot.sqlite3'), Path('/tmp/chatbot_backup.sqlite3'))
"
  docker compose cp backend:/tmp/chatbot_backup.sqlite3 "${STAGE_DIR}/db/chatbot.sqlite3"
  docker compose exec -T backend rm -f /tmp/chatbot_backup.sqlite3

  echo "[backup] Copying uploads and artifacts..."
  docker compose cp backend:/app/data/uploads/. "${STAGE_DIR}/uploads/" 2>/dev/null || true
  docker compose cp backend:/app/data/artifacts/. "${STAGE_DIR}/artifacts/" 2>/dev/null || true
elif [[ -f "${REPO_ROOT}/data/db/chatbot.sqlite3" ]]; then
  echo "[backup] Backend container not running; backing up local ./data directory..."
  python3 -c "
import sqlite3
from pathlib import Path
src = sqlite3.connect('${REPO_ROOT}/data/db/chatbot.sqlite3')
dst = sqlite3.connect('${STAGE_DIR}/db/chatbot.sqlite3')
src.backup(dst)
dst.close()
src.close()
"
  [[ -d "${REPO_ROOT}/data/uploads" ]] && cp -a "${REPO_ROOT}/data/uploads/." "${STAGE_DIR}/uploads/"
  [[ -d "${REPO_ROOT}/data/artifacts" ]] && cp -a "${REPO_ROOT}/data/artifacts/." "${STAGE_DIR}/artifacts/"
else
  echo "[backup] Error: Neither running backend container nor local ./data/db/chatbot.sqlite3 found."
  exit 1
fi

# Generate SHA-256 manifest for restore verification
echo "[backup] Writing SHA-256 manifest..."
(
  cd "${STAGE_DIR}"
  {
    echo "# Personal AI Chatbot backup created at ${TIMESTAMP} UTC"
    find db uploads artifacts -type f | sort | xargs -r sha256sum
  } > manifest.txt
)

tar -czf "${ARCHIVE_PATH}" -C "${STAGE_DIR}" db uploads artifacts manifest.txt
chmod 600 "${ARCHIVE_PATH}"
echo "[backup] Created archive: ${ARCHIVE_PATH}"

# Prune older backups beyond KEEP_BACKUPS
if [[ "${KEEP_BACKUPS}" =~ ^[0-9]+$ ]] && [[ "${KEEP_BACKUPS}" -gt 0 ]]; then
  mapfile -t OLD_BACKUPS < <(ls -1t "${BACKUP_DIR}"/chatbot_*.tar.gz 2>/dev/null | tail -n +"$((KEEP_BACKUPS + 1))")
  for old in "${OLD_BACKUPS[@]}"; do
    rm -f "${old}"
    echo "[backup] Pruned old backup: ${old}"
  done
fi

echo "[backup] Backup complete."
