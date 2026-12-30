import type { AttachmentRef, Conversation, ModelInfo, UsageSummary } from "../types/chat";

export const DEFAULT_MODEL_ID = "gemini-3.1-flash-lite";

export const INITIAL_MODELS: ModelInfo[] = [
  {
    id: "gemini-3.1-flash-lite",
    label: "Gemini 3.1 Flash-Lite",
    provider: "mock",
    tier: "mock",
    context_window: 100_000,
    supports_streaming: true,
    supports_vision: true,
    supports_live_voice: false,
    is_default: true,
    category: "chat",
  },
  {
    id: "gemini-3.5-flash-lite",
    label: "Gemini 3.5 Flash-Lite",
    provider: "mock",
    tier: "mock",
    context_window: 100_000,
    supports_streaming: true,
    supports_vision: true,
    supports_live_voice: false,
    is_default: false,
    category: "chat",
  },
  {
    id: "gemma-4-31b-it",
    label: "Gemma 4 31B",
    provider: "mock",
    tier: "mock",
    context_window: 100_000,
    supports_streaming: true,
    supports_vision: false,
    supports_live_voice: false,
    is_default: false,
    category: "chat",
  },
  {
    id: "gemma-4-26b-a4b-it",
    label: "Gemma 4 26B",
    provider: "mock",
    tier: "mock",
    context_window: 100_000,
    supports_streaming: true,
    supports_vision: false,
    supports_live_voice: false,
    is_default: false,
    category: "chat",
  },
  {
    id: "gemini-4-hydrogen",
    label: "Gemini 4 Hydrogen",
    provider: "mock",
    tier: "mock",
    context_window: 100_000,
    supports_streaming: true,
    supports_vision: true,
    supports_live_voice: false,
    is_default: false,
    category: "chat",
  },
  {
    id: "gemini-helium",
    label: "Gemini Helium",
    provider: "mock",
    tier: "mock",
    context_window: 100_000,
    supports_streaming: true,
    supports_vision: true,
    supports_live_voice: false,
    is_default: false,
    category: "chat",
  },
  {
    id: "gemini-3.8-flash",
    label: "Gemini 3.8 Flash",
    provider: "mock",
    tier: "mock",
    context_window: 100_000,
    supports_streaming: true,
    supports_vision: true,
    supports_live_voice: false,
    is_default: false,
    category: "chat",
  },
  {
    id: "gemini-3.6-flash",
    label: "Gemini 3.6 Flash",
    provider: "mock",
    tier: "mock",
    context_window: 100_000,
    supports_streaming: true,
    supports_vision: true,
    supports_live_voice: false,
    is_default: false,
    category: "chat",
  },
  {
    id: "gemini-3-flash-preview",
    label: "Gemini 3 Flash",
    provider: "mock",
    tier: "mock",
    context_window: 100_000,
    supports_streaming: true,
    supports_vision: true,
    supports_live_voice: false,
    is_default: false,
    category: "chat",
  },
  {
    id: "gemini-4-live",
    label: "Gemini 4 Live",
    provider: "mock",
    tier: "mock",
    context_window: 100_000,
    supports_streaming: true,
    supports_vision: false,
    supports_live_voice: true,
    is_default: true,
    category: "live",
  },
  {
    id: "gemini-3.8-live",
    label: "Gemini 3.8 Live",
    provider: "mock",
    tier: "mock",
    context_window: 100_000,
    supports_streaming: true,
    supports_vision: false,
    supports_live_voice: true,
    is_default: false,
    category: "live",
  },
  {
    id: "gemini-3.8-live-extended-thinking",
    label: "Gemini 3.8 Live Thinking",
    provider: "mock",
    tier: "mock",
    context_window: 100_000,
    supports_streaming: true,
    supports_vision: false,
    supports_live_voice: true,
    is_default: false,
    category: "live",
  },
  {
    id: "gemini-3.1-flash-live-preview",
    label: "Gemini 3 Flash Live",
    provider: "mock",
    tier: "mock",
    context_window: 100_000,
    supports_streaming: true,
    supports_vision: false,
    supports_live_voice: true,
    is_default: false,
    category: "live",
  },
];

export const DBMS_NOTES_MARKDOWN = `# DBMS Revision Notes

## 1. Database Fundamentals
A **Database Management System (DBMS)** manages data storage, retrieval, security, and consistency.

- **Data independence:** Logical and physical separation between applications and storage.
- **ACID properties:** Atomicity, Consistency, Isolation, and Durability.
- **Concurrency control:** Locking, timestamps, and MVCC keep transactions conflict-free.

## 2. Relational Keys
| Key Type | Purpose |
| --- | --- |
| Primary Key | Uniquely identifies each row; cannot be \`NULL\` |
| Foreign Key | Enforces referential integrity across tables |
| Candidate Key | Minimal set of attributes identifying a row |

## 3. Normalization Checklist
1. **1NF:** Atomic cell values, no repeating groups.
2. **2NF:** Remove partial dependencies on composite keys.
3. **3NF:** Remove transitive dependencies.
4. **BCNF:** Every determinant is a candidate key.
`;

export const INITIAL_ATTACHMENTS: AttachmentRef[] = [];

export const INITIAL_CONVERSATIONS: Conversation[] = [
  {
    id: "conv-python-automation",
    title: "Python automation",
    group: "Today",
    model: DEFAULT_MODEL_ID,
    messages: [
      {
        id: "msg-py-1",
        role: "user",
        content: "Give me a clean pattern to automate daily CSV backups in Python.",
        timestamp: "2026-12-23T09:15:00Z",
      },
      {
        id: "msg-py-2",
        role: "assistant",
        content:
          "Use `pathlib` and `shutil` with timestamped filenames:\n\n```python\nfrom datetime import datetime\nfrom pathlib import Path\nimport shutil\n\ndef backup_csv(src: Path, dst_dir: Path) -> Path:\n    dst_dir.mkdir(parents=True, exist_ok=True)\n    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')\n    target = dst_dir / f'{src.stem}_{stamp}{src.suffix}'\n    shutil.copy2(src, target)\n    return target\n```",
        timestamp: "2026-12-23T09:15:10Z",
        model: DEFAULT_MODEL_ID,
      },
    ],
  },
  {
    id: "conv-dbms-revision",
    title: "DBMS revision",
    group: "Today",
    model: DEFAULT_MODEL_ID,
    messages: [
      {
        id: "msg-dbms-1",
        role: "user",
        content: "Summarise my DBMS notes and create a Markdown file.",
        timestamp: "2026-12-23T11:30:00Z",
      },
      {
        id: "msg-dbms-2",
        role: "assistant",
        content:
          "I've summarised the key database concepts from your notes.\n\n### Database fundamentals\n\nA DBMS manages data storage, retrieval, security and consistency.",
        timestamp: "2026-12-23T11:30:05Z",
        model: DEFAULT_MODEL_ID,
        artifacts: [
          {
            id: "mock-dbms-notes",
            filename: "DBMS_notes.md",
            mime_type: "text/markdown",
            size_bytes: DBMS_NOTES_MARKDOWN.length,
            content: DBMS_NOTES_MARKDOWN,
            download_url: "/api/artifacts/mock-dbms-notes/download",
          },
        ],
      },
    ],
  },
  {
    id: "conv-docker-learning",
    title: "Docker learning",
    group: "Yesterday",
    model: DEFAULT_MODEL_ID,
    messages: [
      {
        id: "msg-dk-1",
        role: "user",
        content: "Why should containers run as a non-root user?",
        timestamp: "2026-12-22T17:20:00Z",
      },
      {
        id: "msg-dk-2",
        role: "assistant",
        content:
          "Running as a non-root user reduces blast radius if a container process is compromised:\n\n- Prevents modifying system binaries or packages inside the image.\n- Limits host-level risk when volumes are bind-mounted.\n- Supports stricter read-only root filesystems.",
        timestamp: "2026-12-22T17:20:07Z",
        model: DEFAULT_MODEL_ID,
      },
    ],
  },
  {
    id: "conv-ai-research",
    title: "AI research",
    group: "Yesterday",
    model: "gemini-3.8-flash",
    messages: [
      {
        id: "msg-ai-1",
        role: "user",
        content: "Explain why context window compression matters for free-tier APIs.",
        timestamp: "2026-12-22T20:10:00Z",
      },
      {
        id: "msg-ai-2",
        role: "assistant",
        content:
          "Free-tier models enforce strict token-per-minute (TPM) and context limits. Summarising older turns keeps active prompts compact while preserving the full transcript in SQLite.",
        timestamp: "2026-12-22T20:10:08Z",
        model: "gemini-3.8-flash",
      },
    ],
  },
];

export const INITIAL_USAGE: UsageSummary = {
  conversation_id: "conv-dbms-revision",
  model: DEFAULT_MODEL_ID,
  context_used: 24_500,
  context_limit: 100_000,
  context_estimated: true,
  input_tokens: 18_200,
  output_tokens: 6_300,
  daily_input_tokens: 18_200,
  daily_output_tokens: 6_300,
  daily_requests: 12,
  daily_request_limit: 100,
  rpm_used: 1,
  rpm_limit: 15,
  tpm_used: 3_420,
  tpm_limit: 250_000,
  per_model: [],
  recent_requests: [],
  quota_reset_label: "08h 42m",
  quota_reset_timezone: "America/Los_Angeles",
  seconds_until_reset: 31_320,
  voice_duration_seconds: 0,
  voice_duration_label: "0m · Not started",
  api_charges_label: "₹0.00 · Free Tier (No billing linked)",
  billing_status: "Free Tier (No billing linked)",
  measured_requests: 0,
  estimated_requests: 0,
  estimated: true,
  source: "offline_preview",
  thresholds: {
    warn_percent: 70,
    summarize_percent: 80,
    hard_limit_percent: 90,
  },
  note: "Local tracking only reflects requests made through this app (not other apps sharing the same Google Cloud project).",
};
