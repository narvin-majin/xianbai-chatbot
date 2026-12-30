import type {
  AppSettings,
  ArtifactItem,
  AttachmentPreviewPayload,
  AttachmentRef,
  AuthStatus,
  ChatMessage,
  ContextNoticePayload,
  Conversation,
  ModelInfo,
  StreamErrorPayload,
  StreamHandlers,
  UsageSummary,
} from "../types/chat";

export class UnauthorizedError extends Error {
  constructor(message = "Authentication required.") {
    super(message);
    this.name = "UnauthorizedError";
  }
}

interface ModelsResponse {
  default_model: string;
  default_chat_model?: string;
  selected_live_model?: string;
  default_voice_model?: string;
  manual_selection_only: boolean;
  provider_mode: string;
  provider_configured?: boolean;
  provider_error?: string | null;
  models: ModelInfo[];
}

interface ConversationsResponse {
  source: string;
  conversations: Conversation[];
}

async function parseErrorDetail(res: Response, fallback: string): Promise<string> {
  try {
    const data = (await res.json()) as { detail?: string };
    if (data.detail) return data.detail;
  } catch {
    // ignore JSON parse failure
  }
  return fallback;
}

async function ensureOk(res: Response, fallback: string): Promise<Response> {
  if (res.status === 401) {
    throw new UnauthorizedError(await parseErrorDetail(res, "Authentication required."));
  }
  if (!res.ok) {
    throw new Error(await parseErrorDetail(res, `${fallback} (${res.status})`));
  }
  return res;
}

// ---------------------------------------------------------------------------
// Authentication
// ---------------------------------------------------------------------------

export async function fetchAuthStatus(): Promise<AuthStatus> {
  const res = await fetch("/api/auth/status", { credentials: "same-origin" });
  if (!res.ok) {
    throw new Error(`Failed to check auth status (${res.status})`);
  }
  return res.json();
}

export async function setupOwnerAccount(
  username: string,
  password: string
): Promise<AuthStatus> {
  const res = await fetch("/api/auth/setup", {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
  await ensureOk(res, "Owner setup failed");
  const data = (await res.json()) as { authenticated: boolean; owner: { username: string } };
  return {
    setup_required: false,
    authenticated: data.authenticated,
    owner: data.owner,
  };
}

export async function loginOwner(
  username: string,
  password: string
): Promise<AuthStatus> {
  const res = await fetch("/api/auth/login", {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
  if (!res.ok) {
    throw new Error(await parseErrorDetail(res, `Sign in failed (${res.status})`));
  }
  const data = (await res.json()) as { authenticated: boolean; owner: { username: string } };
  return {
    setup_required: false,
    authenticated: data.authenticated,
    owner: data.owner,
  };
}

export async function logoutOwner(): Promise<void> {
  await fetch("/api/auth/logout", {
    method: "POST",
    credentials: "same-origin",
  });
}

// ---------------------------------------------------------------------------
// App Data & Settings
// ---------------------------------------------------------------------------

export async function fetchModels(): Promise<ModelsResponse> {
  const res = await fetch("/api/models", { credentials: "same-origin" });
  await ensureOk(res, "Failed to load models");
  return res.json();
}

export async function fetchUsage(
  conversationId?: string | null,
  model?: string | null
): Promise<UsageSummary> {
  const params = new URLSearchParams();
  if (conversationId) params.set("conversation_id", conversationId);
  if (model) params.set("model", model);
  const query = params.toString();
  const res = await fetch(`/api/usage${query ? `?${query}` : ""}`, {
    credentials: "same-origin",
  });
  await ensureOk(res, "Failed to load usage");
  return res.json();
}

export async function fetchSettings(): Promise<AppSettings> {
  const res = await fetch("/api/settings", { credentials: "same-origin" });
  await ensureOk(res, "Failed to load settings");
  return res.json();
}

export async function updateSettings(patch: {
  selected_model?: string;
  default_chat_model?: string;
  selected_live_model?: string;
  default_voice_model?: string;
  rpm_limit?: number | null;
  tpm_limit?: number | null;
  daily_request_limit?: number | null;
  context_token_limit?: number | null;
  model_daily_limits?: Record<string, number | null>;
  model_daily_used_sync?: Record<string, number>;
}): Promise<AppSettings> {
  const res = await fetch("/api/settings", {
    method: "PATCH",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  });
  await ensureOk(res, "Failed to save settings");
  return res.json();
}

// ---------------------------------------------------------------------------
// Conversations CRUD (SQLite)
// ---------------------------------------------------------------------------

export async function fetchConversations(query?: string): Promise<Conversation[]> {
  const suffix = query && query.trim() ? `?q=${encodeURIComponent(query.trim())}` : "";
  const res = await fetch(`/api/conversations${suffix}`, { credentials: "same-origin" });
  await ensureOk(res, "Failed to load conversations");
  const data: ConversationsResponse = await res.json();
  return data.conversations;
}

export async function createConversation(payload: {
  title?: string;
  model?: string;
}): Promise<Conversation> {
  const res = await fetch("/api/conversations", {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  await ensureOk(res, "Failed to create conversation");
  return res.json();
}

export async function renameConversation(
  conversationId: string,
  title: string
): Promise<Conversation> {
  const res = await fetch(`/api/conversations/${encodeURIComponent(conversationId)}`, {
    method: "PATCH",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ title }),
  });
  await ensureOk(res, "Failed to rename conversation");
  return res.json();
}

export async function updateConversationModel(
  conversationId: string,
  model: string
): Promise<Conversation> {
  const res = await fetch(`/api/conversations/${encodeURIComponent(conversationId)}`, {
    method: "PATCH",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ model }),
  });
  await ensureOk(res, "Failed to update conversation model");
  return res.json();
}

export async function deleteConversation(conversationId: string): Promise<void> {
  const res = await fetch(`/api/conversations/${encodeURIComponent(conversationId)}`, {
    method: "DELETE",
    credentials: "same-origin",
  });
  await ensureOk(res, "Failed to delete conversation");
}

// ---------------------------------------------------------------------------
// File Uploads & Previews (Phase 5)
// ---------------------------------------------------------------------------

export async function uploadFiles(
  conversationId: string,
  files: File[]
): Promise<AttachmentRef[]> {
  const form = new FormData();
  form.append("conversation_id", conversationId);
  for (const file of files) {
    form.append("files", file);
  }
  const res = await fetch("/api/files/upload", {
    method: "POST",
    credentials: "same-origin",
    body: form,
  });
  await ensureOk(res, "Upload failed");
  const data = (await res.json()) as { attachments: AttachmentRef[] };
  return data.attachments;
}

export async function fetchAttachmentPreview(
  attachmentId: string
): Promise<AttachmentPreviewPayload> {
  const res = await fetch(`/api/files/${encodeURIComponent(attachmentId)}/preview`, {
    credentials: "same-origin",
  });
  await ensureOk(res, "Failed to load file preview");
  return res.json();
}

// ---------------------------------------------------------------------------
// SSE Streaming & Artifact Downloads
// ---------------------------------------------------------------------------

export async function streamChatCompletion(
  params: {
    conversationId: string;
    model: string;
    messages: ChatMessage[];
    attachments: AttachmentRef[];
    regenerate?: boolean;
    incognito?: boolean;
    signal?: AbortSignal;
  },
  handlers: StreamHandlers
): Promise<void> {
  const response = await fetch("/api/chat/stream", {
    method: "POST",
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
    },
    body: JSON.stringify({
      conversation_id: params.conversationId,
      model: params.model,
      regenerate: Boolean(params.regenerate),
      incognito: Boolean(params.incognito),
      messages: params.messages.map((m) => ({
        role: m.role,
        content: m.content,
        attachments: m.attachments ?? [],
      })),
      attachments: params.attachments,
    }),
    signal: params.signal,
  });

  if (response.status === 401) {
    throw new UnauthorizedError(
      await parseErrorDetail(response, "Session expired. Please sign in again.")
    );
  }

  if (!response.ok || !response.body) {
    throw new Error(await parseErrorDetail(response, `Request failed (${response.status})`));
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  const processBlock = (block: string) => {
    let eventName = "message";
    let dataLine = "";
    for (const line of block.split(/\r?\n/)) {
      if (line.startsWith("event:")) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLine += line.slice(5).trim();
      }
    }
    if (!dataLine) return;
    let parsed: Record<string, unknown>;
    try {
      parsed = JSON.parse(dataLine) as Record<string, unknown>;
    } catch {
      return;
    }

    switch (eventName) {
      case "meta":
        handlers.onMeta?.(parsed as Parameters<NonNullable<StreamHandlers["onMeta"]>>[0]);
        break;
      case "context":
        handlers.onContext?.(parsed as unknown as ContextNoticePayload);
        break;
      case "token":
        if (typeof parsed.delta === "string") {
          handlers.onToken?.(parsed.delta);
        }
        break;
      case "artifact":
        handlers.onArtifact?.(parsed as unknown as ArtifactItem);
        break;
      case "usage":
        handlers.onUsage?.(parsed as Parameters<NonNullable<StreamHandlers["onUsage"]>>[0]);
        break;
      case "error":
        handlers.onError?.({
          code: typeof parsed.code === "string" ? parsed.code : "provider_error",
          message:
            typeof parsed.message === "string"
              ? parsed.message
              : "Streaming error occurred.",
          status_code:
            typeof parsed.status_code === "number" ? parsed.status_code : undefined,
          retryable:
            typeof parsed.retryable === "boolean" ? parsed.retryable : undefined,
          detail: typeof parsed.detail === "string" ? parsed.detail : undefined,
          model_quota:
            parsed.model_quota && typeof parsed.model_quota === "object"
              ? (parsed.model_quota as StreamErrorPayload["model_quota"])
              : undefined,
        } satisfies StreamErrorPayload);
        break;
      case "done":
        handlers.onDone?.(
          parsed.model_quota && typeof parsed.model_quota === "object"
            ? { model_quota: parsed.model_quota as StreamErrorPayload["model_quota"] }
            : undefined
        );
        break;
      default:
        break;
    }
  };

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split(/\r?\n\r?\n/);
    buffer = parts.pop() ?? "";
    for (const part of parts) {
      if (part.trim()) {
        processBlock(part);
      }
    }
  }

  if (buffer.trim()) {
    processBlock(buffer);
  }
}

export function triggerArtifactDownload(artifact: ArtifactItem): void {
  const blob = new Blob([artifact.content], { type: "text/markdown;charset=utf-8" });
  const objectUrl = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = objectUrl;
  anchor.download = artifact.filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(objectUrl);
}
