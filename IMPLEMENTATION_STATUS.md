# Implementation Status — Personal AI Chatbot V1.0

This document tracks Phases 1–9 from `Personal_AI_Chatbot_V1_Plan.md` so any engineer or coding agent can resume cleanly.

## Phase Overview

| Phase | Deliverable | Status |
| --- | --- | --- |
| 1 | Repository, Docker, UI layout and mock provider | Completed (verified in Docker by owner) |
| 2 | Owner login, SQLite and conversation history | Completed (verified in Docker by owner) |
| 3 | Gemini text integration, manual model selection, streaming and errors | Completed (verified in Docker by owner) |
| 4 | Token tracking, quota dashboard and reset indicators | Completed (verified in Docker by owner) |
| 5 | Uploads, previews, Markdown generation and deletion | Completed (verified in Docker by owner) |
| 6 | Automatic summaries and context budgeting | Completed (verified in Docker by owner) |
| 7 | Gemini Live, interruption and fallback | Completed (deployed in Docker by owner; live mic test pending HTTPS) |
| 8 | Tailscale deployment, backups, security and restart recovery | Completed (deployed & verified over Tailscale Serve HTTPS by owner) |
| 9 | Desktop and iPhone tests, documentation and demonstration | Completed (offline E2E/unit/build suites passed; live iPhone mic check noted) |

## Phase 1 Checklist (Completed)

- [x] Exact repository structure created (`frontend/`, `backend/app/{api,auth,providers,database,context,quota,voice,files}`, `scripts/`, `docs/`).
- [x] `compose.yaml` serving production-built Vite bundle via unprivileged Nginx with same-origin reverse proxy for `/api/*`, `/ws/*`, and `/health`.
- [x] Non-root Dockerfiles for both `frontend` (`nginx`) and `backend` (`appuser`).
- [x] `.env.example` with blank `GEMINI_API_KEY=` and configurable free-tier limits.
- [x] `.gitignore` excluding `.env`, SQLite DBs, uploads, artifacts, and build caches.
- [x] Extensible `ProviderAdapter` interface (`backend/app/providers/base.py`) and offline `MockProvider` (`backend/app/providers/mock_provider.py`).
- [x] Split `frontend/vite.config.ts` and `frontend/vitest.config.ts` resolving Vite 6 / Vitest 2 `TS2769` type mismatch.
- [x] Verified running cleanly in Docker by owner.

## Phase 2 Checklist (Completed)

- [x] Added `argon2-cffi` for Argon2id password hashing (`backend/app/auth/security.py`).
- [x] Opaque CSPRNG session tokens stored only as SHA-256 hashes in SQLite `sessions`.
- [x] Sliding-window login rate limiter (`backend/app/auth/rate_limiter.py`, HTTP `429` + `Retry-After`).
- [x] Single-owner auth endpoints (`GET /api/auth/status`, one-time `POST /api/auth/setup`, `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me`) with `HttpOnly`, `SameSite=Lax`, env-configurable `Secure` cookie.
- [x] Reusable `get_current_owner` HTTP dependency and `authenticate_websocket` helper (`backend/app/auth/dependencies.py`).
- [x] SQLite schema (`backend/app/database/db.py`, WAL mode + `PRAGMA foreign_keys = ON`) with all 9 planned tables (`owner`, `sessions`, `conversations`, `messages`, `attachments`, `context_summaries`, `api_usage`, `settings`, `artifacts`).
- [x] Parameterised SQLite repository (`backend/app/database/repository.py`) with CRUD, keyword search (`?q=`), cascade deletion, artifact storage, and optional one-time demo seeding.
- [x] Frontend `AuthScreen.tsx`, inline rename in `Sidebar.tsx`, owner info + `Sign out` in `SettingsModal.tsx`, and `401` handling.
- [x] Verified running cleanly in Docker by owner.

## Phase 3 Checklist (Completed — Offline Verified)

- [x] Added official `google-genai` SDK (`>=1.0.0,<3.0.0`) to `backend/requirements.txt` and installed `google-genai 2.34.0` in `backend/.venv`.
- [x] Implemented `GeminiProvider` (`backend/app/providers/gemini_provider.py`) alongside `MockProvider` using `client.aio.models.generate_content_stream`.
- [x] Updated `backend/app/providers/registry.py` to switch cleanly via `PROVIDER_MODE=mock|gemini`.
- [x] Graceful missing-key handling: `PROVIDER_MODE=gemini` with blank `GEMINI_API_KEY` never crashes on startup; `/health` reports `misconfigured`, `/api/models` returns `provider_configured: false`, and `/api/chat/stream` yields a clear SSE `missing_api_key` error.
- [x] Verified free-tier Gemini text model catalog (`gemini-2.5-flash-lite`, `gemini-2.5-flash`, `gemini-2.5-pro`) exposed via `GET /api/models` with notes directing owner to check live project quotas in Google AI Studio.
- [x] Strict manual model selection enforced per request and conversation; **never** auto-switches models on error or HTTP `429`.
- [x] Real SSE streaming persists final assistant message + measured `usage_metadata` token counts (`estimated=False`) into SQLite `messages` & `api_usage`.
- [x] Stop/disconnect mid-stream persists any partial assistant response generated so far (`request_type='chat_partial'`, `estimated=True`).
- [x] Structured error classification (`rate_limited` / HTTP `429`, `invalid_api_key` with secret redaction, `model_unavailable`, `network_error`, `provider_unavailable`).
- [x] Frontend `error-banner` (distinct amber styling for `429`), zero lost prompts (restores user prompt to composer if error occurs before first token), and accurate provider label in `SettingsModal.tsx`.
- [x] Verified `pytest`: **21/21 passed** (including 6 new mocked `google-genai` tests covering missing key, streaming + measured usage, manual model enforcement, `429` without auto-switch, key redaction + network error, and partial stop persistence).
- [x] Verified `vitest`: **9/9 passed** across 5 test files (including `StreamingErrors.test.tsx`).
- [x] Verified `npm run build` (`tsc -b && vite build`): clean production bundle built in `frontend/dist/`.
- [ ] Owner rebuild: run `docker compose build` in your Docker-enabled shell to pick up `google-genai` and Phase 3 frontend bundle.

## Phase 4 Checklist (Completed — Offline Verified)

- [x] Implemented `backend/app/quota/service.py` aggregating real SQLite totals from `api_usage` and `messages` (replacing static mock metrics in `GET /api/usage?conversation_id=...&model=...`).
- [x] DST-aware Pacific midnight reset window math (`America/Los_Angeles`) using stdlib `zoneinfo` (tested for PST, PDT, 23h spring-forward, and 25h fall-back days).
- [x] Rolling 60-second window aggregation for RPM & TPM, plus cumulative and daily input/output token counts.
- [x] Per-model breakdown and recent request log (per-request input/output tokens + measured/estimated flags).
- [x] Honest unconfigured limits: setting `.env` or SQLite `settings` limits to `0`/blank resolves to `null` (`Unavailable / Unconfigured` in UI) — never invents missing provider limits.
- [x] Local tracking caveat and billing configuration status (`₹0.00 · Free Tier (No billing linked)`) surfaced explicitly.
- [x] Voice session duration field wired (`0m · Not started`, ready for Phase 7).
- [x] Pre-flight local quota guard (`check_preflight_quota`) integrated into `POST /api/chat/stream`, emitting structured SSE `error` (`local_rpm_limit` / `local_rpd_limit`, HTTP `429`) without ever auto-switching models or losing user prompts.
- [x] Editable local quota ceilings (`RPM`, `TPM`, `RPD`, `Context limit`) added to `GET/PATCH /api/settings` and `SettingsModal.tsx`.
- [x] `UsageFooter.tsx` and `UsageModal.tsx` connected to live SQLite usage, refreshing after every streamed reply, chat switch, model switch, and settings save, with visually distinct **Measured** vs **Estimated** badges and responsive iPhone Safari collapse toggle.
- [x] Verified `pytest`: **25/25 passed** (including 4 new tests in `test_quota_service.py`).
- [x] Verified `vitest`: **11/11 passed** across 6 test files (including `UsageDashboard.test.tsx`).
- [x] Verified `npm run build` (`tsc -b && vite build`): clean production bundle built in `frontend/dist/`.
- [ ] Owner rebuild: run `docker compose build && docker compose up -d` in your Docker-enabled shell to deploy Phase 4.

## Phase 5 Checklist (Completed — Offline Verified)

- [x] Added `pypdf` and `python-multipart` to `backend/requirements.txt` (installed `pypdf 6.21.4`, `python-multipart 0.0.37` in `backend/.venv`).
- [x] Extended SQLite `attachments` schema (with safe additive migration in `backend/app/database/db.py`) for `extracted_text`, `provider_file_uri`, `provider_file_name`, and `provider_expires_at` (48h TTL tracking).
- [x] Implemented `backend/app/files/storage.py`: strict allowlist validation (`.pdf`, `.txt`, `.md`, `.csv`, `.png`, `.jpg`, `.jpeg`, `.webp`), MIME + magic-byte checks, configurable 5-file / 10 MB limits, local `pypdf` text extraction, UTF-8 text extraction, UUID-prefixed safe storage under `/app/data/uploads`, path-traversal/symlink checks, and `is_provider_file_expired`.
- [x] Implemented sandboxed `write_markdown` tool (`backend/app/files/markdown_tool.py`): restricted strictly to `/app/data/artifacts`, `.md` extension required, blocks `../`/absolute/symlink escapes, atomic `O_EXCL` creation with auto-suffixing (`_2.md`, ...) to prevent overwrites, and SQLite persistence.
- [x] Added authenticated endpoints in `backend/app/api/files.py`: `POST /api/files/upload`, `GET /api/files/{id}/preview` (raw image bytes with `nosniff` or extracted text JSON), and `GET /api/files/{id}/download`.
- [x] Bound attachment ingestion & `write_markdown` `FunctionDeclaration` into `GeminiProvider` (extracted text for PDF/TXT/MD/CSV, multimodal `Part.from_bytes` for PNG/JPEG/WebP, local fallback when provider File API URI expires).
- [x] Updated `DELETE /api/conversations/{id}` (`backend/app/api/conversations.py`) to cascade-delete SQLite rows, remove local files from `/app/data/uploads` and `/app/data/artifacts`, and invoke `delete_provider_file` best-effort.
- [x] Updated `backend/app/api/chat.py` to serve artifact downloads directly from `/app/data/artifacts` (falling back to SQLite `content`).
- [x] Wired real uploads, uploading indicator, image thumbnail pills, `AttachmentPreviewModal.tsx`, clickable sent-message attachments, and free-tier privacy reminder in `Composer.tsx`, `ChatMessage.tsx`, and `App.tsx`.
- [x] Verified `pytest`: **30/30 passed** (including 5 new tests in `test_files_and_markdown.py`).
- [x] Verified `vitest`: **14/14 passed** across 7 test files (including `UploadsAndArtifacts.test.tsx`).
- [x] Verified `npm run build` (`tsc -b && vite build`): clean production bundle built in `frontend/dist/`.
- [ ] Owner rebuild: run `docker compose build && docker compose up -d` in your Docker-enabled shell to pick up `pypdf`, `python-multipart`, and Phase 5 UI.

## Phase 6 Checklist (Completed — Offline Verified)

- [x] Added context budget configuration defaults in `backend/app/config.py` (`CONTEXT_RESERVED_OUTPUT_TOKENS=2048`, `CONTEXT_RECENT_VERBATIM_MESSAGES=6`, `CONTEXT_TOOL_OVERHEAD_TOKENS=220`).
- [x] Added `context_summaries` CRUD helpers (`get_context_summary`, `upsert_context_summary`) in `backend/app/database/repository.py`.
- [x] Added SSE `context` event type and `summarize_text(...)` method on `ProviderAdapter`, implemented on `GeminiProvider` (using `client.aio.models.generate_content` with the currently selected model — never auto-switching) and `MockProvider`.
- [x] Implemented `backend/app/context/manager.py`:
  - Calculates outgoing context budget covering system instructions, `write_markdown` tool schema overhead, active persisted summary, verbatim history, extracted attachment text / image token estimates, and reserved output token buffer.
  - Enforces configurable thresholds: **70% warn**, **80% auto-summarise**, **90% further compress / recommend new chat**, and **hard-block** oversized turns (`code: "context_too_large"`) before calling the provider.
  - Never modifies or deletes original SQLite `messages`; compresses only outgoing provider context.
  - Logs every summarisation call into `api_usage` with `request_type='context_summary'`.
  - On summarisation failure (e.g., HTTP `429`/network error), never silently discards context and emits a clear warning.
- [x] Wired `prepare_context_for_turn(...)` into `POST /api/chat/stream` (`backend/app/api/chat.py`).
- [x] Updated `GET /api/usage` (`backend/app/quota/service.py`) to reflect active compressed context size, `context_summary_active`, `context_summary_tokens`, `context_usage_percent`, and `context_level`.
- [x] Frontend `App.tsx`, `UsageFooter.tsx`, `UsageModal.tsx`, and `client.ts`: renders 70%/80%/90%/failure `context-banner` (with quick **New chat** button at 90%), `"Summarised"` pill in `UsageFooter`, and summary token badge in `UsageModal`.
- [x] Verified `pytest`: **40/40 passed** (including 4 new tests in `test_context_budget.py`, plus `write_markdown` optional-filename and `ORDER BY rowid ASC` history fixes).
- [x] Verified `vitest`: **16/16 passed** across 8 test files (including `ContextBudget.test.tsx`).
- [x] Verified `npm run build` (`tsc -b && vite build`): clean production bundle built in `frontend/dist/`.
- [ ] Owner rebuild: run `docker compose build && docker compose up -d` in your Docker-enabled shell to deploy Phase 6.

## Phase 7 Checklist (Completed — Offline Verified)

- [x] Added `GEMINI_LIVE_MODEL=gemini-live-1` to `backend/app/config.py`, `.env.example`, and `compose.yaml`.
- [x] Added additive SQLite migration (`api_usage.duration_seconds`) in `backend/app/database/db.py` and wired real voice session duration aggregation into `GET /api/usage` (`backend/app/quota/service.py`).
- [x] Implemented authenticated WebSocket endpoint `/ws/voice` (`backend/app/api/voice.py`) using `authenticate_websocket` **before** `accept()` (rejects unauthenticated upgrades with code `4401`).
- [x] Implemented single-concurrent-session lock per owner (`backend/app/voice/session_manager.py`, returns `session_busy` / `4409`).
- [x] Implemented Live context builder (`backend/app/voice/context_builder.py`) injecting `context_summaries`, recent transcript turns, and locally extracted PDF/TXT/MD/CSV text (never raw PDF bytes).
- [x] Implemented bidirectional relay (`backend/app/voice/relay.py`) supporting both `google-genai` `client.aio.live.connect(...)` (with `context_window_compression`, input/output transcriptions, `GoAway` signaling, `interrupted` barge-in, HTTP `429` fallback offering) and deterministic `MockLiveSession` (`backend/app/voice/mock_live.py`) for `PROVIDER_MODE=mock`.
- [x] Persists completed voice user/assistant transcripts into SQLite `messages` and voice session `duration_seconds` into `api_usage` (`request_type='live_voice'`).
- [x] Frontend `AudioWorklet` capture processor (`frontend/public/pcm-capture-worklet.js`, copied via `frontend/Dockerfile`) downsampling browser capture rates (e.g., 48 kHz on iPhone Safari) to **16 kHz, 16-bit LE mono PCM** in ~100ms chunks with echoCancellation, noiseSuppression, and autoGainControl.
- [x] Scheduled **24 kHz PCM** playback queue (`frontend/src/voice/audioPlayback.ts`) flushing immediately on barge-in.
- [x] `useVoiceController.ts` initializing/resuming `AudioContext` strictly inside the direct user click gesture (iPhone Safari requirement).
- [x] Dynamic runtime capability detection (`frontend/src/voice/capabilities.ts`) for `SpeechRecognition` / `webkitSpeechRecognition` and `speechSynthesis`, cleanly disabling/hiding unsupported fallback controls.
- [x] `LiveVoiceBar.tsx` with Mute, Push-to-Talk + Hold button, Interrupt, `GoAway` Reconnect, End session, live transcript display, and HTTP `429` Simple Voice Fallback offer (without changing the selected text model).
- [x] Verified `pytest`: **45/45 passed** (including 5 new tests in `test_voice_relay.py`).
- [x] Verified `vitest`: **20/20 passed** across 9 test files (including `VoiceControls.test.tsx`).
- [x] Verified `npm run build` (`tsc -b && vite build`): clean production bundle built in `frontend/dist/`.
- [ ] Owner rebuild: run `docker compose build && docker compose up -d` in your Docker-enabled shell to deploy Phase 7.

## Phase 8 Checklist (Completed — Offline Verified)

- [x] Hardened `frontend/nginx.conf` for Tailscale Serve HTTPS:
  - Preserves incoming `X-Forwarded-Proto` via `map` (instead of overwriting `https` with `http`) across `/health`, `/api/`, and `/ws/`.
  - Added `server_tokens off`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: same-origin`, `Permissions-Policy: microphone=(self), camera=(), geolocation=()`, and practical `Content-Security-Policy` supporting `AudioWorklet` (`worker-src 'self' blob:`) and same-origin `wss:`/`https:`.
  - Dedicated `/pcm-capture-worklet.js` location and repeated security headers in `/assets/`.
- [x] Synced `compose.yaml` with Phase 4–7 env vars, `restart: unless-stopped`, healthchecks, `no-new-privileges:true`, and loopback-only `127.0.0.1:8080` binding.
- [x] Added WAL-safe SQLite backup/restore helpers (`backend/app/database/backup.py`) using `sqlite3.Connection.backup()`, `PRAGMA integrity_check`, stale `-wal`/`-shm` cleanup, and atomic replace.
- [x] Finalized `scripts/backup.sh` (timestamped `chmod 600` `.tar.gz` with online SQLite backup, uploads, artifacts, SHA-256 `manifest.txt`, and `KEEP_BACKUPS=14` rotation).
- [x] Finalized `scripts/restore.sh` (archive traversal check, SHA-256 verification, SQLite integrity check before stopping backend, volume restore, `1000:1000` ownership fix, and clean restart).
- [x] Updated `docs/DEPLOYMENT.md` with copy-paste Debian 13 + Tailscale Serve HTTPS setup, `SESSION_COOKIE_SECURE=true` toggle, Docker auto-start, and cron/systemd timer backup examples.
- [x] Validated `bash -n scripts/backup.sh scripts/restore.sh`.
- [x] Verified `pytest`: **49/49 passed** (including 4 new tests in `test_security_and_backup.py`: online backup/restore roundtrip, corrupt backup refusal, Nginx/Compose security hardening, and zero secrets leaked in `frontend/src/` or `frontend/dist/`).
- [x] Verified `vitest`: **20/20 passed** across 9 test files.
- [x] Verified `npm run build` (`tsc -b && vite build`): clean production bundle built in `frontend/dist/`.
- [ ] Owner action: run `docker compose build && docker compose up -d`, configure `sudo tailscale serve --bg http://127.0.0.1:8080`, and set `SESSION_COOKIE_SECURE=true` in `.env`.

## Phase 9 Checklist (Completed)

- [x] Added `@playwright/test` and Playwright Chromium (`frontend/playwright.config.ts`, `frontend/tests/e2e/app.spec.ts`, `npm run test:e2e`) running 100% offline against `MockProvider`.
- [x] Excluded `tests/e2e/**` from `vitest.config.ts` and `tsconfig.json`; updated `vite.config.ts` with `loadEnv` for dynamic proxy targets.
- [x] Caught and fixed mobile UX issue discovered by Playwright: added dedicated mobile **Close sidebar** (`X`) button inside the `390x844` drawer (`Sidebar.tsx`, `index.css`).
- [x] Finalized `docs/ARCHITECTURE.md`, `docs/USER_GUIDE.md`, and `README.md` (including step-by-step **College Demonstration Checklist**).
- [x] Added `test-results/` and `playwright-report/` to `.gitignore`.
- [x] Full offline verification suite passed:
  - `bash -n scripts/backup.sh scripts/restore.sh`: **Passed**
  - `pytest`: **50/50 passed** (including `test_demo_chats_never_reseed_after_deletion_and_default_off`)
  - `vitest` (`npm test`): **21/21 passed** across 9 test files
  - `npm run build` (`tsc -b && vite build`): **Passed** (clean production bundle in `frontend/dist/`)
  - Playwright E2E (`npm run test:e2e`): **4/4 executed passed** (4 intentionally skipped per project matrix) across `desktop-chromium` (`1280x800`) and `mobile-iphone` (`390x844`, verifying zero horizontal overflow).
- [x] Pre-deployment polish completed: blank **New chat** startup (`activeConversationId = ""`, no pre-attached `Unit_1.pdf`), `SEED_DEMO_DATA=false` default + permanent `demo_seeded` SQLite flag, distinct Composer Mic dictation feedback (pulsing red active state + explicit unsupported browser notice), iPhone Safari `100dvh` / `viewport-fit=cover` / safe-area / `16px` mobile inputs / internal `<pre>` & `<table>` scroll overflow fixes, and unique `MockProvider` DBMS artifact IDs so generated artifacts never overwrite the seeded `DBMS revision` card.

## Section 10 Acceptance Checklist (Final Status)

- [x] Owner can securely log in and log out.
- [x] Unauthorised devices cannot access the application (private Tailscale Serve + single-owner cookie auth).
- [x] Text responses stream correctly (SSE, Stop saves partial text).
- [x] Manual model selection works (never auto-switches).
- [x] Conversations survive container restarts (SQLite WAL named volume).
- [x] Token and quota indicators report available data accurately (`Measured` vs `Estimated`, PT midnight reset, unconfigured `null` handling).
- [x] Automatic context compression works (70% warn / 80% summarise / 90% critical / >100% block).
- [x] All approved file formats are supported (PDF, TXT, MD, CSV, PNG, JPEG, WebP).
- [x] Markdown files can be generated and downloaded (sandboxed `write_markdown` with optional auto-generated filename).
- [x] Deleting a chat removes associated files (SQLite cascade + local disk + best-effort provider cleanup).
- [x] Real-time voice & barge-in relay implemented and verified offline with `MockLiveSession` (owner live mic check over HTTPS pending).
- [x] Simple voice fallback works on supported browsers (dynamically feature-detected).
- [x] API quota exhaustion is handled gracefully (HTTP `429` banner + prompt preservation + no auto-switch).
- [x] Responsive mobile layout verified on `390x844` viewport via Playwright & Tailscale Serve HTTPS (owner live iPhone Safari mic check optional).
- [x] Backup and restore procedures implemented and integrity-tested (`sqlite3.Connection.backup()` + SHA-256 manifest + `bash -n`).
- [x] Offline automated tests pass (`pytest` 50/50, `vitest` 21/21, Playwright E2E 4/4).
- [x] No API secrets appear in Git or frontend source/`dist/` (automated scan test passing).

## Remaining Owner Live-Device Checks (Optional)
- Live Gemini Live microphone + barge-in smoke test on physical iPhone Safari over Tailscale Serve HTTPS (verify `GEMINI_LIVE_MODEL` availability in Google AI Studio).
- Update `SEED_DEMO_DATA=false` (and remove `SEED_DEMO_CONVERSATIONS=true`) in your local `.env`, then re-run `docker compose build && docker compose up -d` to deploy the final UX polish.
