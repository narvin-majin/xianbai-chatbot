# Personal AI Chatbot --- V1.0 Project Plan

**Status:** Scope finalised\
**Project name:** To be decided\
**Developer:** Antigravity\
**Project owner:** Narvin

## 1. Objective and approved scope

Build a lightweight, secure, quota-aware personal chatbot for daily use and college demonstrations, without paid API or hosting subscription charges.

  -----------------------------------------------------------------------------------------------------------
  Area                                Decision
  ----------------------------------- -----------------------------------------------------------------------
  UI                                  Minimal ChatGPT-style, responsive desktop and iPhone Safari

  Provider                            Gemini initially, extensible provider interface

  Model selection                     Manual only

  Text                                Streaming chat

  Voice                               Gemini Live with barge-in; speech-to-text and text-to-speech fallback

  Uploads                             PDF, TXT, MD, CSV and images

  Generation                          Markdown (.md) only

  History                             Persistent SQLite

  Context                             Automatic summarisation

  Usage                               Token counts, context, quotas and reset indicators

  Authentication                      Single-owner account

  Retention                           Files retained until associated chat is deleted

  Hosting                             Self-hosted Debian 13

  Remote access                       Private Tailscale Serve HTTPS

  Runtime                             Docker Compose

  Budget                              No paid API or hosting subscription charges
  -----------------------------------------------------------------------------------------------------------

## 2. User interface

Provide a responsive chat interface with a conversation sidebar, new chat, search, model selector, settings, message transcript, Markdown and code rendering, attachment previews, downloadable Markdown artifacts, microphone and live voice controls, and a usage dashboard. Support renaming and deleting chats, copying responses, regeneration and stopping generation. Show the selected model at all times. Never switch models automatically.

The dashboard must display context usage and capacity, input/output tokens, daily requests, reset countdown, minute-level usage and voice session duration where available. Distinguish measured data from estimates. Do not invent missing provider limits.

## 3. Architecture

``` text
Desktop browser / iPhone Safari
            |
    Tailscale Serve (HTTPS)
            |
    Debian 13 / Docker Compose
            |
       React frontend
            |
       FastAPI backend
  Authentication | Quota manager
  Context manager | Voice relay
  File manager | Provider adapter
       |          |          |
    SQLite    File storage  Gemini API
```

Use persistent storage outside the containers' temporary filesystems. The host must remain powered on and connected for remote access. No public internet exposure.

## 4. Technology stack

  Technology                   Purpose
  ---------------------------- -----------------------
  React, TypeScript, Vite      Frontend
  Python, FastAPI              Backend
  Google GenAI SDK             Gemini integration
  SQLite                       Persistence
  WebSocket                    Live voice
  Server-Sent Events           Text streaming
  AudioWorklet                 Microphone processing
  pypdf                        PDF extraction
  Docker Compose               Deployment
  Tailscale Serve              Private HTTPS
  Pytest, Vitest, Playwright   Testing

## 5. Functional requirements

### 5.1 Text and model selection

Stream responses, persist conversations, render Markdown and code safely, and support manual selection of supported free-tier Gemini models. Handle provider errors and quota exhaustion clearly.

### 5.2 Token and quota monitoring

  ----------------------------------------------------------------------------------------------------
  Metric                              Tracking method
  ----------------------------------- ----------------------------------------------------------------
  Context usage                       Token counting and provider metadata

  Input/output tokens                 API usage metadata

  Requests per minute                 Local request records

  Tokens per minute                   Local usage records

  Requests per day                    Persistent usage records

  Daily reset                         Provider-defined schedule

  Voice duration                      Local session timer

  API charges                         Billing configuration status, not fabricated billing telemetry
  ----------------------------------------------------------------------------------------------------

Verify current model limits and reset schedules against official documentation. Make limits configurable. Local usage may not represent all project-wide usage. Label unknown values unavailable. Handle HTTP 429 with appropriate backoff and clear warnings.

### 5.3 Automatic context compression

Proposed thresholds: warn at 70%, summarise older messages at 80%, compress further or request a new chat at 90%, and prevent oversized requests. Keep the original conversation in SQLite. Compress only the context sent to the model. Include system instructions, tools, attachments and reserved output capacity in the context budget. Account for summarisation requests in quota usage. Notify the owner when compression occurs. If summarisation fails, warn rather than silently discard context.

### 5.4 File handling

-   PDF: extract text locally or use supported Gemini document input. Raw PDFs must not be sent to unsupported Live endpoints.
-   TXT and MD: read text; render Markdown safely.
-   CSV: read structured data.
-   PNG, JPEG, WebP: use supported multimodal input.
-   Proposed configurable upload limits: five files per message, 10 MB per file.
-   Retain uploads and generated artifacts until their associated conversation is deleted.
-   On chat deletion, remove associated local files and provider-side files where supported. Handle provider file expiration separately.

### 5.5 Markdown generation

Implement a controlled `write_markdown` tool accepting a filename and Markdown content. Restrict writes to the application artifact directory. Prevent path traversal, arbitrary filesystem access and system file overwrites. Provide preview and download controls.

### 5.6 Voice mode

Support Gemini Live, barge-in, transcript display, mute, push-to-talk, echo cancellation, noise suppression and automatic gain control. Verify model-specific audio requirements; expected input is 16 kHz PCM and output is 24 kHz PCM where applicable. Handle resampling, session limits, context window compression and GoAway/reconnection events as supported. On quota exhaustion, warn and offer simple voice or text fallback without automatically changing the selected text model. Test browser speech recognition and synthesis availability on iPhone Safari. Do not claim unsupported fallback capabilities.

## 6. Database design

  Table               Purpose
  ------------------- --------------------------------------------------------
  conversations       ID, title, creation time, model
  messages            Conversation ID, role, content, token count, timestamp
  attachments         Conversation ID, filename, storage path, type, size
  context_summaries   Conversation ID, summary, token count
  owner               Authentication information
  sessions            Login sessions
  api_usage           Token and request tracking
  settings            Preferences
  artifacts           Generated Markdown files

Use persistent storage and parameterised SQL queries. Preserve data across container restarts.

## 7. Security and privacy

  ----------------------------------------------------------------------------------------------------
  Risk                                Protection
  ----------------------------------- ----------------------------------------------------------------
  Unauthorised access                 Private Tailscale network and owner authentication

  Password theft                      Argon2id hashing, secure session cookies and login rate limits

  API key exposure                    Backend-only environment variables; exclude secrets from Git

  Excessive usage                     Server-side rate limiting

  Malicious uploads                   MIME, size and file validation

  Path traversal                      Restricted storage paths

  SQL injection                       Parameterised queries

  Unsafe Markdown                     Sanitised rendering

  Container compromise                Non-root containers and minimal permissions

  Data loss                           Database and file backups

  Unexpected billing                  Standalone Gemini project without linked billing
  ----------------------------------------------------------------------------------------------------

Authenticate HTTP and WebSocket access. No public registration or guest accounts. Bind the service privately and use Tailscale access controls for authorised devices. Restrict the API key to the relevant API where supported. Display a free-tier data privacy warning; avoid confidential uploads until provider terms have been reviewed.

## 8. Proposed repository structure

``` text
personal-ai-chatbot/
├── frontend/
│   ├── src/
│   ├── tests/
│   └── Dockerfile
├── backend/
│   ├── app/
│   │   ├── api/
│   │   ├── auth/
│   │   ├── providers/
│   │   ├── database/
│   │   ├── context/
│   │   ├── quota/
│   │   ├── voice/
│   │   └── files/
│   ├── tests/
│   └── Dockerfile
├── scripts/
│   ├── backup.sh
│   └── restore.sh
├── docs/
│   ├── ARCHITECTURE.md
│   ├── DEPLOYMENT.md
│   └── USER_GUIDE.md
├── compose.yaml
├── .env.example
├── .gitignore
├── README.md
└── IMPLEMENTATION_STATUS.md
```

Exclude persistent runtime data and secrets from Git.

## 9. Implementation roadmap

  -----------------------------------------------------------------------------------------------------------------------
  Phase                   Deliverable                                                             Status
  ----------------------- ----------------------------------------------------------------------- -----------------------
  1                       Repository, Docker, UI layout and mock provider                         Pending

  2                       Owner login, SQLite and conversation history                            Pending

  3                       Gemini text integration, manual model selection, streaming and errors   Pending

  4                       Token tracking, quota dashboard and reset indicators                    Pending

  5                       Uploads, previews, Markdown generation and deletion                     Pending

  6                       Automatic summaries and context budgeting                               Pending

  7                       Gemini Live, interruption and fallback                                  Pending

  8                       Tailscale deployment, backups, security and restart recovery            Pending

  9                       Desktop and iPhone tests, documentation and demonstration               Pending
  -----------------------------------------------------------------------------------------------------------------------

Complete and test each phase before proceeding. Maintain `IMPLEMENTATION_STATUS.md` so another coding agent can resume work. Provide offline automated tests using mocked provider responses. Configure automatic startup and crash recovery. Leave API key provisioning, Tailscale authorisation, microphone permission and live smoke tests to the owner.

## 10. Acceptance checklist

-   [ ] Owner can securely log in and log out.
-   [ ] Unauthorised devices cannot access the application.
-   [ ] Text responses stream correctly.
-   [ ] Manual model selection works.
-   [ ] Conversations survive container restarts.
-   [ ] Token and quota indicators report available data accurately.
-   [ ] Automatic context compression works.
-   [ ] All approved file formats are supported.
-   [ ] Markdown files can be generated and downloaded.
-   [ ] Deleting a chat removes associated files.
-   [ ] Real-time voice and barge-in work.
-   [ ] Simple voice fallback works on supported browsers.
-   [ ] API quota exhaustion is handled gracefully.
-   [ ] Chatbot works remotely on iPhone Safari.
-   [ ] Backup and restore procedures pass.
-   [ ] Offline automated tests pass.
-   [ ] No API secrets appear in Git or frontend code.

## 11. Explicit exclusions

Multiple-user access, public registration, image generation, Office document generation, autonomous agents, terminal execution, web browsing, RAG, vector databases, permanent AI memory, automatic model switching, paid API usage, public internet exposure and native mobile applications. Redis and Kubernetes are not required.

## 12. Estimated effort and limitations

Basic functional chatbot: 1--3 days. Complete tested V1: 7--14 days. These are rough estimates, not guarantees. Agent quotas, Gemini Live integration and iPhone browser compatibility are the largest uncertainties. Gemini performs inference remotely, so the existing Debian hardware should be sufficient for the application server, subject to testing.

## 13. Final review

The scope is finalised. Argon2id, upload limits, SSE, database structure, context thresholds and testing frameworks are proposed engineering defaults rather than individually approved requirements. Antigravity may adjust them with justification. Verify current Gemini model availability, quotas, reset schedules, privacy terms and audio specifications before implementation. Do not add features outside the approved scope.
