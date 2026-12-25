#!/usr/bin/env bash
set -euo pipefail

# Personal AI Chatbot V1.0 — Single-command non-Docker local runner
# Works from any working directory: ./scripts/run-local.sh

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
BACKEND_DIR="${REPO_ROOT}/backend"
FRONTEND_DIR="${REPO_ROOT}/frontend"
ENV_FILE="${REPO_ROOT}/.env"

if [[ ! -f "${ENV_FILE}" ]]; then
  cp "${REPO_ROOT}/.env.example" "${ENV_FILE}"
  echo "[run-local] Created ${ENV_FILE} from .env.example."
  echo "[run-local] Tip: edit .env to add GEMINI_API_KEY (or keep PROVIDER_MODE=mock for offline use)."
fi

# Preserve any caller-supplied SESSION_COOKIE_SECURE before sourcing .env
CALLER_COOKIE_SECURE="${SESSION_COOKIE_SECURE:-}"

set -a
# shellcheck disable=SC1090
source "${ENV_FILE}"
set +a

# Override Docker /app/data defaults with local writable paths inside repo root
export DATA_DIR="${REPO_ROOT}/data"
export SQLITE_PATH="${REPO_ROOT}/data/db/chatbot.sqlite3"
export UPLOADS_DIR="${REPO_ROOT}/data/uploads"
export ARTIFACTS_DIR="${REPO_ROOT}/data/artifacts"

# Default to insecure cookie for local HTTP unless explicitly overridden by caller
if [[ -n "${CALLER_COOKIE_SECURE}" ]]; then
  export SESSION_COOKIE_SECURE="${CALLER_COOKIE_SECURE}"
else
  export SESSION_COOKIE_SECURE="false"
fi

mkdir -p "${DATA_DIR}" "$(dirname "${SQLITE_PATH}")" "${UPLOADS_DIR}" "${ARTIFACTS_DIR}"

# First-run Python backend setup
VENV_DIR="${BACKEND_DIR}/.venv"
if [[ ! -d "${VENV_DIR}" ]]; then
  echo "[run-local] Creating Python virtualenv at backend/.venv..."
  python3 -m venv "${VENV_DIR}"
  "${VENV_DIR}/bin/pip" install --upgrade pip
  "${VENV_DIR}/bin/pip" install -r "${BACKEND_DIR}/requirements.txt"
fi

# First-run Node frontend setup
if [[ ! -d "${FRONTEND_DIR}/node_modules" ]]; then
  echo "[run-local] Installing frontend dependencies via npm ci..."
  (cd "${FRONTEND_DIR}" && npm ci)
fi

BACKEND_PID=""
FRONTEND_PID=""
CLEANING_UP=0

kill_tree() {
  local pid="$1"
  if [[ -z "${pid}" ]] || ! kill -0 "${pid}" 2>/dev/null; then
    return 0
  fi
  pkill -TERM -P "${pid}" 2>/dev/null || true
  kill -TERM "${pid}" 2>/dev/null || true
  wait "${pid}" 2>/dev/null || true
}

cleanup() {
  if [[ "${CLEANING_UP}" -eq 1 ]]; then
    return 0
  fi
  CLEANING_UP=1
  echo ""
  echo "[run-local] Shutting down backend and frontend..."
  kill_tree "${FRONTEND_PID}"
  kill_tree "${BACKEND_PID}"
  echo "[run-local] Stopped cleanly."
}
trap cleanup INT TERM EXIT

echo "[run-local] Starting FastAPI backend on http://127.0.0.1:8000 (data: ${DATA_DIR})..."
(
  cd "${BACKEND_DIR}"
  exec "${VENV_DIR}/bin/uvicorn" app.main:app --host 127.0.0.1 --port 8000
) &
BACKEND_PID=$!

echo "[run-local] Starting Vite frontend on http://127.0.0.1:5173 (proxies /api, /ws, /health)..."
(
  cd "${FRONTEND_DIR}"
  exec npm run dev
) &
FRONTEND_PID=$!

echo "[run-local] Ready at http://127.0.0.1:5173 — press Ctrl+C to stop."

# Exit cleanly if either child process terminates unexpectedly
wait -n "${BACKEND_PID}" "${FRONTEND_PID}"
