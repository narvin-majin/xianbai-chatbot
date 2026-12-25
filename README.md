# Personal AI Chatbot V1.0

A lightweight, secure, quota-aware personal AI chatbot built for daily use and college demonstrations — self-hosted on **Debian 13** behind **Tailscale Serve HTTPS** with **zero paid API or hosting charges**.

## Key Features

- **Minimal ChatGPT-style UI:** Responsive desktop and iPhone Safari layout with collapsible sidebar drawer and collapsible usage footer.
- **Manual model control:** Select `Gemini Flash-Lite` (default), `Gemini Flash`, or `Gemini Pro` manually — never auto-switches on `429` or errors.
- **Single-owner security:** Argon2id hashing, SHA-256 hashed SQLite sessions in `HttpOnly` + `SameSite=Lax` + `Secure` cookies, login rate limiting, non-root containers, CSP/security headers, and loopback-only binding behind Tailscale Serve.
- **Persistent SQLite WAL storage:** 9 tables (`owner`, `sessions`, `conversations`, `messages`, `attachments`, `context_summaries`, `api_usage`, `settings`, `artifacts`) with WAL-safe online backups and verified restore scripts.
- **Uploads & Markdown artifacts:** PDF (`pypdf` extraction), TXT, MD, CSV, PNG, JPEG, and WebP uploads (5 files / 10 MB limits, magic-byte checks), plus sandboxed `write_markdown` tool with auto-generated `.md` filenames, sanitized preview, and cascading file deletion.
- **Real quota & context budgeting:** Rolling 60s RPM/TPM, DST-aware `America/Los_Angeles` midnight RPD reset countdown, `Measured` vs `Estimated` badges, and non-destructive 70% / 80% / 90% auto-summarisation.
- **Gemini Live voice & fallback:** Authenticated `/ws/voice` relay, 16 kHz PCM `AudioWorklet` capture, 24 kHz barge-in playback queue, `GoAway` handling, `MockLiveSession`, and runtime-detected browser STT/TTS fallback.

## Architecture Overview

```text
Desktop / iPhone Safari
        │
Tailscale Serve (HTTPS)
        │
Nginx unprivileged (:8080)  ──►  FastAPI backend (:8000, non-root)
   ├─ /       Static Vite SPA       ├─ auth / quota / context
   ├─ /api/   REST + SSE            ├─ files / voice / providers
   └─ /ws/    Live voice WS         └─ SQLite (WAL) + volumes ──► Gemini API
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md), and [docs/USER_GUIDE.md](docs/USER_GUIDE.md).

## Quick Start    cd to the folder before running the scripts

```bash
cp .env.example .env
# Edit .env: set PROVIDER_MODE=mock (offline) or PROVIDER_MODE=gemini + GEMINI_API_KEY=...
docker compose build
docker compose up -d
```

Open `http://127.0.0.1:8080` locally, or expose privately via Tailscale Serve HTTPS:

```bash
sudo tailscale serve --bg http://127.0.0.1:8080
```

## Installing on a New Desktop

### Debian / Ubuntu

#### Docker (Recommended)

```bash
sudo ./scripts/install-debian.sh --docker
# Optional: include Tailscale for private HTTPS access
# sudo ./scripts/install-debian.sh --docker --with-tailscale

# Log out and back in (or run: newgrp docker) so your user can run Docker without sudo
cp .env.example .env
# Edit .env: add GEMINI_API_KEY (or keep PROVIDER_MODE=mock)
docker compose build && docker compose up -d
```

Open `http://127.0.0.1:8080`.

#### Non-Docker (Local)

```bash
sudo ./scripts/install-debian.sh --local
cp .env.example .env
# Edit .env: add GEMINI_API_KEY (or keep PROVIDER_MODE=mock)
./scripts/run-local.sh
```

Open `http://127.0.0.1:5173` (auto-creates `backend/.venv`, `frontend/node_modules`, and `./data/`).

### Windows

#### Docker (Recommended)

```powershell
winget install -e --id Git.Git
winget install -e --id Docker.DockerDesktop
```

Start **Docker Desktop**, then inside the cloned repository:

```powershell
copy .env.example .env
# Edit .env: add GEMINI_API_KEY (or keep PROVIDER_MODE=mock)
docker compose build && docker compose up -d
```

Open `http://127.0.0.1:8080`.

#### Non-Docker (Local — PowerShell)

```powershell
winget install -e --id Python.Python.3.12
winget install -e --id OpenJS.NodeJS.LTS
```

Restart PowerShell, then run the backend and frontend in two terminals:

**Terminal 1 — Backend (`uvicorn` on `:8000`):**

```powershell
$RepoRoot = (Get-Location).Path
copy .env.example .env
# Edit .env: add GEMINI_API_KEY (or keep PROVIDER_MODE=mock)

# Load .env variables into this shell
Get-Content .env | Where-Object { $_ -and -not $_.StartsWith("#") } | ForEach-Object {
    $k, $v = $_ -split "=", 2
    [System.Environment]::SetEnvironmentVariable($k.Trim(), $v.Trim(), "Process")
}

# Override Docker /app/data defaults with local paths
$env:DATA_DIR = "$RepoRoot\data"
$env:SQLITE_PATH = "$RepoRoot\data\db\chatbot.sqlite3"
$env:UPLOADS_DIR = "$RepoRoot\data\uploads"
$env:ARTIFACTS_DIR = "$RepoRoot\data\artifacts"
$env:SESSION_COOKIE_SECURE = "false"
New-Item -ItemType Directory -Force -Path "$env:DATA_DIR\db", $env:UPLOADS_DIR, $env:ARTIFACTS_DIR | Out-Null

python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
Set-Location backend
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
```

**Terminal 2 — Frontend (`vite` on `:5173`, proxies `/api`, `/ws`, `/health`):**

```powershell
Set-Location frontend
npm ci
npm run dev
```

Open `http://127.0.0.1:5173`.

> **WSL2 tip:** If you use WSL2 (Ubuntu/Debian), run `./scripts/run-local.sh` directly inside WSL2 instead of the two-terminal PowerShell commands.

### Moving Existing Chats (Optional)

1. **On the old machine:** Run `./scripts/backup.sh` to create a timestamped `.tar.gz` archive containing a WAL-safe SQLite snapshot, uploads, artifacts, and SHA-256 `manifest.txt`.
2. **Copy the archive** privately to the new desktop (e.g., `scp`, Tailscale Taildrop, or encrypted USB drive).
3. **On the new machine:** Run `./scripts/restore.sh <path-to-chatbot_TIMESTAMP.tar.gz>` (verifies checksums + integrity, clears old sessions so you sign in fresh, restores all chats/uploads/artifacts, and restarts the stack).

### Hard Reset (Clear All Chats & Files)

To wipe all conversations, uploaded files, generated `.md` artifacts, and the owner account while preserving `.env` and `backups/`:

```bash
# Docker mode (default — wipes named volumes via `docker compose down -v`)
./scripts/reset.sh

# Non-Docker local mode (deletes ./data/ db, uploads, and artifacts)
./scripts/reset.sh --local

# Wipe both Docker volumes and local ./data/
./scripts/reset.sh --all
```

The script asks you to type `RESET` to confirm (pass `--yes` to skip the prompt).

## Offline Test Suite

```bash
# Backend unit & integration tests (Pytest)
backend/.venv/bin/pytest -c backend/pyproject.toml backend/tests

# Frontend component tests & production build (Vitest + Vite)
cd frontend && npm test && npm run build

# End-to-end desktop + mobile viewport tests (Playwright, 100% offline mock)
cd frontend && npm run test:e2e

# Shell script syntax checks
bash -n scripts/backup.sh scripts/restore.sh
```

## College Demonstration Checklist

1. **Private Access & Auth:** Open the Tailscale HTTPS URL on both laptop and iPhone Safari. Show unauthenticated redirect to **Sign in**, then sign in with owner credentials.
2. **Streaming & Manual Model Control:** Switch manually between `Gemini Flash-Lite` and `Gemini Flash` (confirm model stays pinned and never auto-switches). Stream a response and demonstrate mid-stream **Stop** saving partial text.
3. **PDF Upload & Summary:** Upload a sample PDF (e.g., `Unit_1.pdf`), show the attachment pill preview (extracted text via `pypdf`), and ask for a structured summary.
4. **Markdown Export (`.md`):** Ask *"Create a md file with key DBMS normalization rules"* without specifying a filename. Open the inline `.md` artifact card preview (sanitized Markdown) and click **Download**.
5. **Quota & Context Dashboard:** Open **API usage** from the sidebar — point out live RPM/TPM/RPD counters, Pacific midnight reset countdown, `Measured` vs `Estimated` badges, and `₹0.00 · Free Tier (No billing linked)`.
6. **Persistence & Cascade Delete:** Reload the page (confirm history survives), then delete the demo chat and explain how associated SQLite rows, uploaded files, and generated `.md` artifacts are cleanly purged.
7. **Mobile iPhone Safari View:** Show the drawer sidebar toggle and collapsible usage footer bar on iPhone Safari.
8. **Voice Mode (if Live model enabled):** Start Live voice over HTTPS, demonstrate mute / push-to-talk / barge-in (or Simple Voice Fallback UI), and show voice duration recorded in **API usage**.
9. **Backup Readiness:** Briefly run `./scripts/backup.sh` to show the timestamped `.tar.gz` archive with online SQLite backup and SHA-256 `manifest.txt`.

See [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) for the complete phase-by-phase record and Section 10 Acceptance Checklist.
