import { useEffect, useState } from "react";
import { Download, FileText, Image as ImageIcon, X } from "lucide-react";
import { fetchAttachmentPreview } from "../api/client";
import type { AttachmentRef } from "../types/chat";

interface AttachmentPreviewModalProps {
  attachment: AttachmentRef | null;
  onClose: () => void;
}

export function AttachmentPreviewModal({
  attachment,
  onClose,
}: AttachmentPreviewModalProps) {
  const [previewText, setPreviewText] = useState<string>("");
  const [truncated, setTruncated] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!attachment || attachment.is_image || attachment.content_type.startsWith("image/")) {
      return;
    }
    let active = true;
    setLoading(true);
    setError(null);
    setPreviewText("");
    fetchAttachmentPreview(attachment.id)
      .then((payload) => {
        if (!active) return;
        setPreviewText(payload.preview_text ?? "");
        setTruncated(Boolean(payload.truncated));
      })
      .catch((err) => {
        if (!active) return;
        setError((err as Error).message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [attachment]);

  if (!attachment) return null;

  const isImage = Boolean(attachment.is_image || attachment.content_type.startsWith("image/"));
  const downloadUrl = `/api/files/${encodeURIComponent(attachment.id)}/download`;
  const previewUrl =
    attachment.preview_url || `/api/files/${encodeURIComponent(attachment.id)}/preview`;

  return (
    <div
      className="modal-overlay"
      role="dialog"
      aria-modal="true"
      aria-label={`Preview ${attachment.filename}`}
      onClick={onClose}
    >
      <div className="modal-card modal-wide" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <div className="modal-title-group">
            {isImage ? <ImageIcon size={18} /> : <FileText size={18} />}
            <h2>{attachment.filename}</h2>
          </div>
          <div className="modal-header-actions">
            <a className="secondary-btn" href={downloadUrl} download={attachment.filename}>
              <Download size={15} />
              <span>Download</span>
            </a>
            <button
              type="button"
              className="icon-button"
              onClick={onClose}
              aria-label="Close attachment preview"
            >
              <X size={18} />
            </button>
          </div>
        </div>

        <div className="modal-body">
          {isImage ? (
            <div className="attachment-image-preview">
              <img src={previewUrl} alt={attachment.filename} />
            </div>
          ) : loading ? (
            <p className="attachment-preview-muted">Loading extracted text...</p>
          ) : error ? (
            <p className="attachment-preview-error">{error}</p>
          ) : previewText ? (
            <>
              <pre className="attachment-text-preview">{previewText}</pre>
              {truncated && (
                <p className="attachment-preview-muted">
                  Preview truncated for display. Full extracted text is retained on the server.
                </p>
              )}
            </>
          ) : (
            <p className="attachment-preview-muted">
              No readable text extracted from this file.
            </p>
          )}
        </div>
      </div>
    </div>
  );
}
