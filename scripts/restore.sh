#!/usr/bin/env bash
set -euo pipefail

# Personal AI Chatbot V1.0 — Safe restore script
# Restores SQLite DB, uploads, and artifacts from a backup archive created by backup.sh.
# Usage: ./scripts/restore.sh <path-to-chatbot_TIMESTAMP.tar.gz>

if [[ $# -lt 1 ]]; then
  echo "Usage: $0 <path-to-chatbot_TIMESTAMP.tar.gz>"
  exit 1
fi

ARCHIVE_PATH="$1"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
STAGE_DIR="$(mktemp -d)"

cleanup() {
  rm -rf "${STAGE_DIR}"
}
trap cleanup EXIT

if [[ ! -f "${ARCHIVE_PATH}" ]]; then
  echo "[restore] Error: Backup archive not found: ${ARCHIVE_PATH}"
  exit 1
fi

# Reject any path traversal or absolute paths inside the tarball before extracting
echo "[restore] Validating archive contents..."
if tar -tzf "${ARCHIVE_PATH}" | grep -Eq '(^/|\.\./)'; then
  echo "[restore] Error: Archive contains unsafe absolute or traversal paths."
  exit 1
fi

tar -xzf "${ARCHIVE_PATH}" -C "${STAGE_DIR}"

if [[ ! -f "${STAGE_DIR}/db/chatbot.sqlite3" ]]; then
  echo "[restore] Error: Archive is missing db/chatbot.sqlite3"
  exit 1
fi

if [[ -f "${STAGE_DIR}/manifest.txt" ]]; then
  echo "[restore] Verifying SHA-256 checksums..."
  (
    cd "${STAGE_DIR}"
    grep -v '^#' manifest.txt | sha256sum -c - >/dev/null
  )
fi

echo "[restore] Checking SQLite integrity before stopping services..."
python3 -c "
import sqlite3, sys
conn = sqlite3.connect('${STAGE_DIR}/db/chatbot.sqlite3')
row = conn.execute('PRAGMA integrity_check;').fetchone()
conn.close()
if not row or str(row[0]).lower() != 'ok':
    print('[restore] Error: SQLite integrity check failed:', row, file=sys.stderr)
    sys.exit(1)
"

if [[ "${FORCE:-0}" != "1" ]]; then
  read -r -p "[restore] This will replace live DB, uploads, and artifacts. Proceed? [y/N]: " CONFIRM
  if [[ "${CONFIRM}" != "y" && "${CONFIRM}" != "Y" ]]; then
    echo "[restore] Cancelled."
    exit 0
  fi
fi

cd "${REPO_ROOT}"

echo "[restore] Stopping backend container..."
docker compose stop backend

echo "[restore] Restoring data into Docker named volumes and fixing ownership (1000:1000)..."
# Mount the three named volumes using a transient root helper sharing the backend image name
PROJECT_NAME="$(docker compose config --format json | python3 -c 'import json,sys; print(json.load(sys.stdin).get("name","personal-ai-chatbot"))')"
DB_VOL="${PROJECT_NAME}_chatbot_db"
UPLOADS_VOL="${PROJECT_NAME}_chatbot_uploads"
ARTIFACTS_VOL="${PROJECT_NAME}_chatbot_artifacts"

docker run --rm \
  --user 0:0 \
  -v "${DB_VOL}:/restore/db" \
  -v "${UPLOADS_VOL}:/restore/uploads" \
  -v "${ARTIFACTS_VOL}:/restore/artifacts" \
  -v "${STAGE_DIR}:/src:ro" \
  python:3.12-slim \
  bash -euo pipefail -c '
    rm -rf /restore/db/* /restore/uploads/* /restore/artifacts/*
    cp -a /src/db/chatbot.sqlite3 /restore/db/chatbot.sqlite3
    python3 -c "import sqlite3; c = sqlite3.connect(\"/restore/db/chatbot.sqlite3\"); c.execute(\"DELETE FROM sessions;\"); c.commit(); c.close()"
    echo "[restore] Cleared active sessions (fresh owner sign-in required)."
    if [ -d /src/uploads ]; then cp -a /src/uploads/. /restore/uploads/; fi
    if [ -d /src/artifacts ]; then cp -a /src/artifacts/. /restore/artifacts/; fi
    chown -R 1000:1000 /restore/db /restore/uploads /restore/artifacts
    chmod 640 /restore/db/chatbot.sqlite3
  '

echo "[restore] Restarting stack..."
docker compose up -d backend frontend

echo "[restore] Restore complete. Verify health: curl -fsS http://127.0.0.1:${APP_PORT:-8080}/health"
