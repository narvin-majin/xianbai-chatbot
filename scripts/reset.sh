#!/usr/bin/env bash
set -euo pipefail

# Personal AI Chatbot V1.0 — Hard Reset script
# Permanently deletes all chats, uploaded files, generated .md artifacts, and the owner account.
# Preserves .env and backups/.

MODE="docker"
ASSUME_YES=0

print_usage() {
  cat <<'EOF'
Usage: ./scripts/reset.sh [--docker | --local | --all] [--yes]

Permanently wipe all chats, uploads, generated Markdown artifacts, and the owner account.
Your .env file and backups/ directory are NEVER modified or deleted.

Options:
  --docker    Remove Docker named volumes via `docker compose down -v` (default)
  --local     Delete local non-Docker ./data/ directory (db, uploads, artifacts)
  --all       Wipe both Docker named volumes and local ./data/
  --yes       Skip interactive confirmation prompt
  -h, --help  Show this help message and exit
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --docker)
      MODE="docker"
      shift
      ;;
    --local)
      MODE="local"
      shift
      ;;
    --all)
      MODE="all"
      shift
      ;;
    --yes)
      ASSUME_YES=1
      shift
      ;;
    -h|--help)
      print_usage
      exit 0
      ;;
    *)
      echo "[reset] Error: Unknown option '$1'" >&2
      print_usage >&2
      exit 1
      ;;
  esac
done

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
DATA_DIR="${REPO_ROOT}/data"

echo "WARNING: This will PERMANENTLY DELETE:"
echo "  - All conversations and messages"
echo "  - All uploaded files and generated .md artifacts"
echo "  - The owner account and all active sessions"
echo "  (Mode: ${MODE})"
echo ""
echo "Preserved: .env and backups/"
echo ""

if [[ "${ASSUME_YES}" -ne 1 ]]; then
  read -r -p "Type RESET to confirm and proceed: " CONFIRM
  if [[ "${CONFIRM}" != "RESET" ]]; then
    echo "[reset] Cancelled. Nothing was deleted."
    exit 0
  fi
fi

if [[ "${MODE}" == "docker" || "${MODE}" == "all" ]]; then
  echo "[reset] Stopping Docker stack and removing named volumes..."
  (
    cd "${REPO_ROOT}"
    docker compose down -v
  )
fi

if [[ "${MODE}" == "local" || "${MODE}" == "all" ]]; then
  if [[ -d "${DATA_DIR}" ]]; then
    echo "[reset] Deleting local data directory: ${DATA_DIR}..."
    rm -rf "${DATA_DIR}/db" "${DATA_DIR}/uploads" "${DATA_DIR}/artifacts"
    # Remove the top-level data dir only if empty (avoid touching unexpected user files)
    rmdir "${DATA_DIR}" 2>/dev/null || true
  else
    echo "[reset] Local data directory does not exist (${DATA_DIR}); nothing to remove."
  fi
fi

echo ""
echo "[reset] Hard reset complete. Your .env and backups/ were preserved."
if [[ "${MODE}" == "docker" || "${MODE}" == "all" ]]; then
  echo "  Start fresh (Docker):     docker compose up -d"
fi
if [[ "${MODE}" == "local" || "${MODE}" == "all" ]]; then
  echo "  Start fresh (Non-Docker): ./scripts/run-local.sh"
fi
