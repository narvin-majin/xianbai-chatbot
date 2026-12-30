export type MessageRole = "user" | "assistant" | "system";

export interface ModelQuotaSnapshot {
  model_id: string;
  used_today: number;
  daily_limit: number | null;
  remaining_today: number | null;
  exhausted: boolean;
  resets_at_pt?: string | null;
}

export interface ModelInfo {
  id: string;
  label: string;
  provider: string;
  tier: "free-tier" | "mock";
  context_window: number;
  supports_streaming: boolean;
  supports_vision: boolean;
  supports_live_voice: boolean;
  is_default: boolean;
  notes?: string | null;
  category?: "chat" | "live";
  used_today?: number;
  daily_limit?: number | null;
  remaining_today?: number | null;
  exhausted?: boolean;
  resets_at_pt?: string | null;
}

export interface AttachmentRef {
  id: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  is_image?: boolean;
  extracted_chars?: number;
  preview_url?: string;
}

export interface AttachmentPreviewPayload {
  id: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  is_image: boolean;
  preview_text?: string;
  truncated?: boolean;
}

export interface ArtifactItem {
  id: string;
  filename: string;
  mime_type: "text/markdown";
  size_bytes: number;
  content: string;
  download_url: string;
}

export interface ChatMessage {
  id: string;
  role: MessageRole;
  content: string;
  timestamp: string;
  model?: string;
  attachments?: AttachmentRef[];
  artifacts?: ArtifactItem[];
  isStreaming?: boolean;
  isError?: boolean;
}

export type ConversationGroup = "Today" | "Yesterday" | "Earlier";

export interface Conversation {
  id: string;
  title: string;
  group: ConversationGroup;
  model: string;
  messages: ChatMessage[];
}

export interface PerModelUsage {
  model: string;
  daily_requests: number;
  rpm_used: number;
  tpm_used: number;
  input_tokens: number;
  output_tokens: number;
  measured_requests: number;
  estimated_requests: number;
  rpm_limit: number | null;
  tpm_limit: number | null;
  daily_request_limit: number | null;
}

export interface RecentUsageEntry {
  id: number;
  conversation_id: string | null;
  model: string;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  request_type: string;
  estimated: boolean;
  timestamp: string;
}

export interface UsageSummary {
  conversation_id?: string | null;
  model?: string | null;
  context_used: number;
  context_limit: number | null;
  context_estimated: boolean;
  context_summary_active?: boolean;
  context_summary_tokens?: number;
  context_usage_percent?: number;
  context_level?: "normal" | "warn" | "summarized" | "critical" | "blocked";
  input_tokens: number;
  output_tokens: number;
  daily_input_tokens: number;
  daily_output_tokens: number;
  daily_requests: number;
  daily_request_limit: number | null;
  rpm_used: number;
  rpm_limit: number | null;
  tpm_used: number;
  tpm_limit: number | null;
  per_model: PerModelUsage[];
  recent_requests: RecentUsageEntry[];
  quota_reset_label: string;
  quota_reset_timezone: string;
  seconds_until_reset: number;
  next_reset_utc?: string;
  voice_duration_seconds: number;
  voice_duration_label: string;
  api_charges_label: string;
  billing_status: string;
  measured_requests: number;
  estimated_requests: number;
  estimated: boolean;
  source: string;
  thresholds: {
    warn_percent: number;
    summarize_percent: number;
    hard_limit_percent: number;
  };
  note?: string;
}

export interface OwnerInfo {
  username: string;
}

export interface AuthStatus {
  setup_required: boolean;
  authenticated: boolean;
  owner: OwnerInfo | null;
}

export interface AppSettings {
  selected_model: string;
  default_chat_model?: string;
  selected_live_model?: string;
  default_voice_model?: string;
  manual_selection_only: boolean;
  provider_mode: string;
  rpm_limit: number | null;
  tpm_limit: number | null;
  daily_request_limit: number | null;
  context_token_limit: number | null;
  model_daily_limits?: Record<string, number | null>;
}

export interface StreamErrorPayload {
  code: string;
  message: string;
  status_code?: number;
  retryable?: boolean;
  detail?: string;
  model_quota?: ModelQuotaSnapshot;
}

export interface ContextNoticePayload {
  system_tokens: number;
  tool_tokens: number;
  summary_tokens: number;
  history_tokens: number;
  attachment_tokens: number;
  reserved_output_tokens: number;
  total_tokens: number;
  context_limit: number | null;
  usage_percent: number;
  level: "normal" | "warn" | "summarized" | "critical" | "blocked";
  summary_active: boolean;
  blocked: boolean;
  summarized_this_turn: boolean;
  summary_failed: boolean;
  warning: string | null;
  message: string | null;
}

export interface StreamHandlers {
  onMeta?: (data: {
    conversation_id: string;
    model: string;
    model_label: string;
    provider: string;
    estimated?: boolean;
  }) => void;
  onContext?: (data: ContextNoticePayload) => void;
  onToken?: (delta: string) => void;
  onArtifact?: (artifact: ArtifactItem) => void;
  onUsage?: (data: {
    input_tokens: number;
    output_tokens: number;
    total_tokens: number;
    context_used: number;
    context_limit: number;
    estimated: boolean;
    provider_model: string;
  }) => void;
  onError?: (error: StreamErrorPayload) => void;
  onDone?: (data?: { model_quota?: ModelQuotaSnapshot }) => void;
}
