# Architecture Overview — Personal AI Chatbot V1.0

Personal AI Chatbot V1.0 is a self-hosted, single-owner, quota-aware AI assistant built for Debian 13 behind private **Tailscale Serve HTTPS** with zero paid API or hosting subscription charges.

## Final V1.0 Topology

```text
Desktop browser / iPhone Safari
              |
      Tailscale Serve (HTTPS)
              |  (X-Forwarded-Proto: https, X-Forwarded-For)
   Debian 13 / Docker Compose
              |
   frontend (nginx-unprivileged:8080, non-root UID 101)
     ├── /                       -> Production Vite static bundle (React 18 + TS)
     ├── /pcm-capture-worklet.js -> AudioWorklet (48 kHz -> 16 kHz PCM16)
     ├── /api/                   -> FastAPI backend (REST + unbuffered SSE)
     ├── /ws/                    -> FastAPI backend (WebSocket Live voice)
     └── /health                 -> FastAPI health check
              |
      backend (FastAPI, non-root UID 1000)
   ┌──────────────┬──────────────┬──────────────┐
   │ auth         │ quota        │ context      │
   │ Argon2id     │ SQLite RPM/  │ 70/80/90%    │
   │ HttpOnly     │ TPM/RPD (PT) │ rolling      │
   │ rate limit   │ pre-flight   │ summaries    │
   ├──────────────┼──────────────┼──────────────┤
   │ providers    │ files        │ voice        │
   │ Gemini /     │ pypdf +      │ Live WS      │
   │ MockAdapter  │ write_md     │ barge-in +   │
   │ manual only  │ sandbox      │ STT/TTS fb   │
   └──────────────┴──────────────┴──────────────┘
          |              |              |
       SQLite        Docker Volumes   Gemini API
      (WAL mode)   uploads / artifacts  (Free Tier)
```

## Core Subsystems

1. **Same-Origin Reverse Proxy (`frontend/nginx.conf`):**
   - Preserves Tailscale's `X-Forwarded-Proto` via `map` so `Secure` session cookies and `wss://` WebSocket upgrades work on Desktop and iPhone Safari.
   - Disables proxy buffering on `/api/` for real-time SSE token delivery.
   - Applies strict security headers (`nosniff`, `DENY`, `same-origin`, `Permissions-Policy`, and `Content-Security-Policy` permitting `AudioWorklet` and same-origin `wss:`).
2. **Authentication & Security (`backend/app/auth/`):**
   - Single-owner account enforced at SQL level (`CHECK (id = 1)`).
   - Argon2id password hashing, CSPRNG session tokens stored only as SHA-256 hashes, `HttpOnly` + `SameSite=Lax` + `Secure` cookies, sliding-window login rate limiter (`429`), and pre-upgrade WebSocket cookie authentication (`4401`).
3. **SQLite WAL Persistence (`backend/app/database/`):**
   - 9 parameterised tables: `owner`, `sessions`, `conversations`, `messages`, `attachments`, `context_summaries`, `api_usage`, `settings`, and `artifacts`.
   - `PRAGMA foreign_keys = ON` + WAL mode + strict chronological turn ordering (`ORDER BY rowid ASC`).
   - Online backups use `sqlite3.Connection.backup()` with `PRAGMA integrity_check` verification (`backend/app/database/backup.py`).
4. **Provider Abstraction (`backend/app/providers/`):**
   - `ProviderAdapter` contract implemented by both `GeminiProvider` (`google-genai` SDK) and `MockProvider` (`PROVIDER_MODE=mock|gemini`).
   - Strict manual model selection (Chat: `gemini-3.1-flash-lite`, `gemini-3.5-flash-lite`, `gemma-4-31b-it`, `gemma-4-26b-a4b-it`, `gemini-4-hydrogen`, `gemini-helium`, `gemini-3.8-flash`, `gemini-3.6-flash`, `gemini-3-flash-preview`; Live Voice: `gemini-4-live`, `gemini-3.8-live`, `gemini-3.8-live-extended-thinking`, `gemini-3.1-flash-live-preview`) — never auto-switches models on `429` or errors.
   - Controlled `write_markdown(content, filename?)` tool with optional auto-generated filename, forced-retry intent guard, and `FunctionResponse` round-trip.
5. **Quota & Context Budgeting (`backend/app/quota/`, `backend/app/context/`):**
   - Aggregates real SQLite `api_usage` and `messages` totals, rolling 60s RPM/TPM, DST-aware `America/Los_Angeles` midnight RPD reset countdown, live voice duration, and honest `null` (`Unconfigured`) limits.
   - Computes outgoing token budget (system + tools + summary + history + attachments + reserved output buffer); warns at **70%**, summarises older turns non-destructively at **80%** (logging `context_summary` to `api_usage`), warns/recommends new chat at **90%**, and hard-blocks >100%.
6. **Files & Voice (`backend/app/files/`, `backend/app/voice/`):**
   - Magic-byte, MIME, extension, count (5), and size (10 MB) validation; local `pypdf` extraction; sandboxed atomic `.md` generation (`O_EXCL`, `_2.md` auto-suffix); cascading disk + provider cleanup on chat delete.
   - `/ws/voice` bidirectional relay with single-owner concurrency lock (`4409`), `context_window_compression`, `GoAway` signaling, 16 kHz PCM capture worklet, 24 kHz barge-in playback queue, and runtime-detected browser STT/TTS fallback.
7. **Backup & Recovery (`scripts/backup.sh`, `scripts/restore.sh`):**
   - Timestamped `chmod 600` `.tar.gz` archives with SHA-256 `manifest.txt`, integrity verification, stale `-wal`/`-shm` cleanup, ownership restore (`1000:1000`), and `KEEP_BACKUPS=14` retention.
