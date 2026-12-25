import { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import rehypeSanitize from "rehype-sanitize";
import { Bot, Check, Copy, FileText, RefreshCw, Volume2 } from "lucide-react";
import type { ArtifactItem, AttachmentRef, ChatMessage as ChatMessageType } from "../types/chat";
import { ArtifactCard } from "./ArtifactCard";

interface ChatMessageProps {
  message: ChatMessageType;
  onPreviewArtifact: (artifact: ArtifactItem) => void;
  onPreviewAttachment?: (attachment: AttachmentRef) => void;
  onRegenerate?: () => void;
  onSpeakPlaceholder?: () => void;
  disableActions?: boolean;
}

export function ChatMessage({
  message,
  onPreviewArtifact,
  onPreviewAttachment,
  onRegenerate,
  onSpeakPlaceholder,
  disableActions = false,
}: ChatMessageProps) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(message.content);
    } catch {
      // Clipboard API may be unavailable in non-HTTPS test environments
    }
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1500);
  };

  if (message.role === "user") {
    return (
      <div className="message-row user-row">
        <div className="user-bubble-wrap">
          {message.attachments && message.attachments.length > 0 && (
            <div className="message-attachments">
              {message.attachments.map((att) => {
                const isImage = Boolean(att.is_image || att.content_type.startsWith("image/"));
                return (
                  <button
                    key={att.id}
                    type="button"
                    className="attachment-pill readonly clickable"
                    onClick={() => onPreviewAttachment?.(att)}
                    title={`Preview ${att.filename}`}
                  >
                    {isImage && att.preview_url ? (
                      <img src={att.preview_url} alt="" className="attachment-thumb" />
                    ) : (
                      <FileText size={13} />
                    )}
                    <span>{att.filename}</span>
                  </button>
                );
              })}
            </div>
          )}
          <div className="user-bubble">{message.content}</div>
        </div>
      </div>
    );
  }

  return (
    <div className="message-row assistant-row">
      <div className="assistant-avatar" aria-hidden="true">
        <Bot size={18} strokeWidth={1.75} />
      </div>

      <div className="assistant-content">
        <div className={`markdown-body ${message.isError ? "error-text" : ""}`}>
          <ReactMarkdown
            remarkPlugins={[remarkGfm]}
            rehypePlugins={[rehypeSanitize]}
          >
            {message.content || (message.isStreaming ? "…" : "")}
          </ReactMarkdown>
          {message.isStreaming && <span className="stream-cursor" aria-hidden="true" />}
        </div>

        {message.artifacts && message.artifacts.length > 0 && (
          <div className="artifact-list">
            {message.artifacts.map((artifact) => (
              <ArtifactCard
                key={artifact.id}
                artifact={artifact}
                onPreview={onPreviewArtifact}
              />
            ))}
          </div>
        )}

        {!message.isStreaming && (
          <div className="message-actions" aria-label="Message actions">
            <button
              type="button"
              className="msg-action-btn"
              onClick={handleCopy}
              aria-label="Copy response"
              title={copied ? "Copied" : "Copy"}
            >
              {copied ? <Check size={15} /> : <Copy size={15} />}
            </button>
            <button
              type="button"
              className="msg-action-btn"
              onClick={onSpeakPlaceholder}
              aria-label="Read aloud"
              title="Read aloud"
            >
              <Volume2 size={15} />
            </button>
            {onRegenerate && (
              <button
                type="button"
                className="msg-action-btn"
                onClick={onRegenerate}
                disabled={disableActions}
                aria-label="Regenerate response"
                title="Regenerate"
              >
                <RefreshCw size={15} />
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
