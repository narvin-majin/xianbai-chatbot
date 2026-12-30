import { type ChangeEvent, type KeyboardEvent, useEffect, useRef, useState } from "react";
import {
  ArrowUp,
  AudioLines,
  ChevronDown,
  FileText,
  Loader2,
  Mic,
  Paperclip,
  Square,
  X,
} from "lucide-react";
import type { AttachmentRef, ModelInfo } from "../types/chat";
import { getShortPillModelLabel } from "../utils/quotaFormat";

const ALLOWED_EXTENSIONS = ".pdf,.txt,.md,.csv,.png,.jpg,.jpeg,.webp";
const ALLOWED_EXT_SET = new Set([".pdf", ".txt", ".md", ".csv", ".png", ".jpg", ".jpeg", ".webp"]);
const MAX_FILES = 5;
const MAX_SIZE_BYTES = 10 * 1024 * 1024;

interface ComposerProps {
  value: string;
  onChange: (value: string) => void;
  attachments: AttachmentRef[];
  onAddAttachments: (files: AttachmentRef[]) => void;
  onUploadFiles?: (files: File[]) => Promise<void>;
  onPreviewAttachment?: (attachment: AttachmentRef) => void;
  onRemoveAttachment: (id: string) => void;
  isUploading?: boolean;
  onSend: () => void;
  onStop: () => void;
  isStreaming: boolean;
  incognito?: boolean;
  models?: ModelInfo[];
  selectedModelId?: string;
  onSelectModel?: (modelId: string) => void;
  onVoicePlaceholder: (kind: "mic" | "live") => void;
  onStartLiveVoice?: () => void;
  onMicClick?: () => void;
  isDictating?: boolean;
  micSupported?: boolean;
  isLiveVoiceActive?: boolean;
  onValidationNotice: (message: string) => void;
}

export function Composer({
  value,
  onChange,
  attachments,
  onAddAttachments,
  onUploadFiles,
  onPreviewAttachment,
  onRemoveAttachment,
  isUploading = false,
  onSend,
  onStop,
  isStreaming,
  incognito = false,
  models = [],
  selectedModelId = "",
  onSelectModel,
  onVoicePlaceholder,
  onStartLiveVoice,
  onMicClick,
  isDictating = false,
  micSupported = true,
  isLiveVoiceActive = false,
  onValidationNotice,
}: ComposerProps) {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const dropdownRef = useRef<HTMLDivElement>(null);
  const [menuOpen, setMenuOpen] = useState(false);

  const chatModels = models.filter((m) => m.category !== "live");
  const selectedModel =
    chatModels.find((m) => m.id === selectedModelId) ?? chatModels[0] ?? null;

  useEffect(() => {
    const handleOutsideClick = (event: MouseEvent) => {
      if (dropdownRef.current && !dropdownRef.current.contains(event.target as Node)) {
        setMenuOpen(false);
      }
    };
    const handleEscape = (event: KeyboardEvent | globalThis.KeyboardEvent) => {
      if (event.key === "Escape") setMenuOpen(false);
    };
    document.addEventListener("mousedown", handleOutsideClick);
    document.addEventListener("keydown", handleEscape);
    return () => {
      document.removeEventListener("mousedown", handleOutsideClick);
      document.removeEventListener("keydown", handleEscape);
    };
  }, []);

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      if (!isStreaming && !isUploading && value.trim()) {
        onSend();
      }
    }
  };

  const handleFileChange = async (event: ChangeEvent<HTMLInputElement>) => {
    const selected = Array.from(event.target.files ?? []);
    event.target.value = "";
    if (!selected.length) return;
    if (incognito) {
      onValidationNotice("File uploads are disabled in Incognito mode.");
      return;
    }

    const remaining = MAX_FILES - attachments.length;
    if (remaining <= 0) {
      onValidationNotice(`Maximum ${MAX_FILES} attachments per message.`);
      return;
    }

    const validFiles: File[] = [];
    for (const file of selected.slice(0, remaining)) {
      const dotIdx = file.name.lastIndexOf(".");
      const ext = dotIdx >= 0 ? file.name.slice(dotIdx).toLowerCase() : "";
      if (!ALLOWED_EXT_SET.has(ext)) {
        onValidationNotice(
          `${file.name} is not supported. Allowed: PDF, TXT, MD, CSV, PNG, JPEG, WebP.`
        );
        continue;
      }
      if (file.size > MAX_SIZE_BYTES) {
        onValidationNotice(`${file.name} exceeds the 10 MB per-file limit.`);
        continue;
      }
      validFiles.push(file);
    }

    if (selected.length > remaining) {
      onValidationNotice(
        `Only the first ${remaining} file(s) were selected (max ${MAX_FILES} per message).`
      );
    }

    if (!validFiles.length) return;

    if (onUploadFiles) {
      await onUploadFiles(validFiles);
    } else {
      onAddAttachments(
        validFiles.map((file) => ({
          id: `att-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
          filename: file.name,
          content_type: file.type || "application/octet-stream",
          size_bytes: file.size,
          is_image: file.type.startsWith("image/"),
        }))
      );
    }
  };

  const canSend = value.trim().length > 0 && !isUploading;

  return (
    <div className="composer-container">
      <div className="composer-card">
        {(attachments.length > 0 || isUploading) && (
          <div className="composer-attachments" aria-label="Attached files">
            {attachments.map((att) => {
              const isImage = Boolean(att.is_image || att.content_type.startsWith("image/"));
              return (
                <span key={att.id} className="attachment-pill">
                  <button
                    type="button"
                    className="attachment-preview-trigger"
                    onClick={() => onPreviewAttachment?.(att)}
                    title={`Preview ${att.filename}`}
                  >
                    {isImage && att.preview_url ? (
                      <img
                        src={att.preview_url}
                        alt=""
                        className="attachment-thumb"
                      />
                    ) : (
                      <FileText size={14} strokeWidth={1.75} />
                    )}
                    <span className="attachment-name">{att.filename}</span>
                  </button>
                  <button
                    type="button"
                    className="attachment-remove-btn"
                    onClick={() => onRemoveAttachment(att.id)}
                    aria-label={`Remove ${att.filename}`}
                    title={`Remove ${att.filename}`}
                  >
                    <X size={13} strokeWidth={2} />
                  </button>
                </span>
              );
            })}
            {isUploading && (
              <span className="attachment-pill uploading" role="status">
                <Loader2 size={13} className="spin" />
                <span>Uploading...</span>
              </span>
            )}
          </div>
        )}

        <textarea
          className="composer-input"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="Ask anything..."
          rows={1}
          aria-label="Message input"
        />

        <div className="composer-toolbar">
          <div className="composer-tools-left">
            <input
              ref={fileInputRef}
              type="file"
              accept={ALLOWED_EXTENSIONS}
              multiple
              hidden
              data-testid="file-upload-input"
              onChange={(e) => void handleFileChange(e)}
            />
            <button
              type="button"
              className="composer-icon-btn"
              onClick={() => fileInputRef.current?.click()}
              disabled={isUploading || incognito}
              aria-label={incognito ? "File uploads disabled in Incognito mode" : "Attach file"}
              title={
                incognito
                  ? "File uploads are disabled in Incognito mode"
                  : "Attach file (PDF, TXT, MD, CSV, images · max 5 files, 10 MB each)"
              }
            >
              <Paperclip size={18} strokeWidth={1.75} />
            </button>
          </div>

          <div className="composer-tools-right">
            {chatModels.length > 0 && onSelectModel && (
              <div className="model-selector composer-model-selector" ref={dropdownRef}>
                {(() => {
                  const selLabel = selectedModel?.label ?? "Gemini Flash-Lite";
                  return (
                    <button
                      type="button"
                      className="model-selector-trigger composer-model-trigger"
                      onClick={() => setMenuOpen((prev) => !prev)}
                      aria-haspopup="listbox"
                      aria-expanded={menuOpen}
                      aria-label="Select model"
                      data-testid="model-selector-trigger"
                      title={selLabel}
                    >
                      <span className="model-selector-label">
                        <span className="model-label-full">{selLabel}</span>
                        <span className="model-label-short" aria-hidden="true">
                          {getShortPillModelLabel(selLabel)}
                        </span>
                      </span>
                      <ChevronDown size={14} strokeWidth={1.75} className="chevron" />
                    </button>
                  );
                })()}

                {menuOpen && (
                  <div
                    className="model-dropdown composer-model-dropdown"
                    role="listbox"
                    aria-label="Available models (manual selection only)"
                    data-testid="model-dropdown"
                  >
                    <div className="model-dropdown-hint">Chat models</div>
                    {chatModels.map((model) => {
                      const isSelected = model.id === selectedModelId;
                      return (
                        <button
                          key={model.id}
                          type="button"
                          role="option"
                          aria-selected={isSelected}
                          className={`model-option ${isSelected ? "selected" : ""}`}
                          title={model.label}
                          onClick={() => {
                            onSelectModel(model.id);
                            setMenuOpen(false);
                          }}
                        >
                          <span className="model-option-name">{model.label}</span>
                          <span className="model-option-meta">
                            {model.tier === "mock" ? "Mock catalog" : "Free tier"}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            )}

            <button
              type="button"
              className={`composer-icon-btn ${isDictating ? "active-voice pulsing" : ""} ${!micSupported ? "unsupported-voice" : ""}`}
              onClick={() => {
                if (onMicClick) {
                  onMicClick();
                } else if (!micSupported) {
                  onValidationNotice(
                    "Dictation is not supported in this browser; use Live Voice or type instead."
                  );
                } else {
                  onVoicePlaceholder("mic");
                }
              }}
              aria-disabled={!micSupported || undefined}
              aria-pressed={isDictating || undefined}
              aria-label={
                !micSupported
                  ? "Dictation unavailable in this browser"
                  : isDictating
                    ? "Stop voice dictation"
                    : "Dictate into message box"
              }
              title={
                !micSupported
                  ? "Dictation is not supported in this browser; use Live Voice or type instead."
                  : isDictating
                    ? "Listening — click to stop dictation"
                    : "Dictate into message box (SpeechRecognition)"
              }
            >
              <Mic size={18} strokeWidth={1.75} />
            </button>

            <button
              type="button"
              className={`composer-icon-btn ${isLiveVoiceActive ? "active-voice pulsing" : ""}`}
              disabled={incognito}
              onClick={() => {
                if (incognito) {
                  onValidationNotice("Live Voice is disabled in Incognito mode.");
                  return;
                }
                if (onStartLiveVoice) onStartLiveVoice();
                else onVoicePlaceholder("live");
              }}
              aria-label={
                incognito
                  ? "Live Voice is disabled in Incognito mode"
                  : isLiveVoiceActive
                    ? "End Gemini Live voice session"
                    : "Start Gemini Live voice session"
              }
              title={
                incognito
                  ? "Live Voice is disabled in Incognito mode"
                  : "Start Gemini Live voice session (real-time two-way audio with barge-in)"
              }
            >
              <AudioLines size={19} strokeWidth={1.75} />
            </button>

            {isStreaming ? (
              <button
                type="button"
                className="send-btn stop"
                onClick={onStop}
                aria-label="Stop generating"
                title="Stop"
              >
                <Square size={12} fill="currentColor" />
              </button>
            ) : (
              <button
                type="button"
                className="send-btn"
                onClick={onSend}
                disabled={!canSend}
                aria-label="Send message"
                title="Send"
              >
                <ArrowUp size={17} strokeWidth={2.2} />
              </button>
            )}
          </div>
        </div>
      </div>
      <div className="composer-privacy-hint">
        Free tier: avoid uploading confidential or sensitive documents.
      </div>
    </div>
  );
}
