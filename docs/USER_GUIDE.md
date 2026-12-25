# User Guide — Personal AI Chatbot V1.0

## 1. Sign In & Security
- On first launch, create the single owner account (username + password of at least 8 characters). Once created, public registration is permanently disabled.
- Repeated failed sign-in attempts trigger temporary rate limiting (`HTTP 429`).
- Open **Settings** (gear icon) and click **Sign out** when using a shared device.

## 2. Chat & Manual Model Selection
- **Manual model selector (top right):** Defaults to `Gemini Flash-Lite`. You can switch manually to `Gemini Flash` or `Gemini Pro` at any time. The app **never** switches models automatically on errors or quota exhaustion.
- **Streaming & Stop:** Responses stream over SSE in real time. Click the square **Stop** button mid-reply to abort cleanly — any partial text generated so far is saved to SQLite.
- **Sidebar actions:** Start a `New chat`, filter threads with `Search chats`, rename chats inline (pencil icon, `Enter` to save / `Escape` to cancel), and delete chats (which also removes associated uploaded files and generated `.md` artifacts from disk).
- **Message actions:** Copy Markdown text, click **Read aloud** (uses browser `speechSynthesis` when supported), or **Regenerate** the last reply.

## 3. File Uploads & Previews
- Approved formats: **PDF, TXT, MD, CSV, PNG, JPEG, WebP**.
- Configurable limits: **5 files per message**, **10 MB per file**.
- **PDF / TXT / MD / CSV:** Text is extracted locally on the server (using `pypdf` for PDFs) and reused across text chat and Live voice context.
- **PNG / JPEG / WebP:** Sent as multimodal image attachments with thumbnail previews in the composer. Click any attachment pill to preview its image or extracted text.
- **Free-tier privacy warning:** Data sent through the Gemini API free tier may be reviewed/used to improve Google's products. **Avoid uploading confidential, personal, or sensitive documents.**

## 4. Generating Markdown (`.md`) Artifacts
- Ask naturally, e.g., *"Create a md file with English quotes"* or *"Summarise my DBMS notes into DBMS_notes.md"*.
- If you omit a filename, the app automatically generates a clean `.md` name from the document heading or opening words (e.g., `english_quotes.md`).
- Click the artifact card to open a sanitized in-app preview, or click the download icon to save the `.md` file locally. Generated files are sandboxed strictly inside `/app/data/artifacts` and never overwrite existing files.

## 5. Quota Monitoring & Context Compression
- **Footer bar:** Displays active **Context usage** (`Measured` vs `Estimated` badge, plus `Summarised` pill when active), **Daily requests** (since midnight Pacific Time `America/Los_Angeles`), **Quota reset** countdown, and **API charges** (`₹0.00 · Free Tier (No billing linked)`).
- On **iPhone Safari**, tap the chevron beside the context counter to expand or collapse the metrics row.
- **API usage modal:** Shows rolling 60s RPM/TPM, daily & cumulative input/output tokens, per-model breakdown, voice session duration, and recent request logs. Limits left blank or `0` in **Settings** appear honestly as `Unavailable / Unconfigured`.
- **Automatic context compression:** Original history stays intact in SQLite while outgoing context is warned at **70%**, summarised at **80%**, flagged to start a new chat at **90%**, and hard-blocked if oversized (>100%).

## 6. Voice Mode & Fallback
- **Live Voice (waveform icon):** Opens an authenticated WebSocket (`/ws/voice`) with echo cancellation, noise suppression, auto gain control, barge-in interruption, Mute, Push-to-Talk (`PTT` + `Hold`), live transcript display, and `GoAway` reconnect prompt. Requires HTTPS (via Tailscale Serve) on iPhone Safari for microphone access.
- **Simple Voice Fallback:** If Gemini Live hits quota exhaustion (`HTTP 429`) or is unavailable, the app offers browser dictation (`SpeechRecognition`) and speech output (`speechSynthesis`) when supported by your browser — without changing your selected text model. Unsupported fallback features are hidden/disabled cleanly rather than faking support.

## 7. Offline Mock Mode
To test or demo without an API key or internet, set `PROVIDER_MODE=mock` in `.env` and restart Docker.
