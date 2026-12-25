import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import rehypeSanitize from "rehype-sanitize";
import { Download, FileText, X } from "lucide-react";
import type { ArtifactItem } from "../types/chat";
import { triggerArtifactDownload } from "../api/client";

interface ArtifactPreviewModalProps {
  artifact: ArtifactItem | null;
  onClose: () => void;
}

export function ArtifactPreviewModal({
  artifact,
  onClose,
}: ArtifactPreviewModalProps) {
  if (!artifact) return null;

  return (
    <div
      className="modal-overlay"
      role="dialog"
      aria-modal="true"
      aria-label={`Preview ${artifact.filename}`}
      onClick={onClose}
    >
      <div className="modal-card modal-wide" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <div className="modal-title-group">
            <FileText size={18} />
            <h2>{artifact.filename}</h2>
          </div>
          <div className="modal-header-actions">
            <button
              type="button"
              className="secondary-btn"
              onClick={() => triggerArtifactDownload(artifact)}
            >
              <Download size={15} />
              <span>Download</span>
            </button>
            <button
              type="button"
              className="icon-button"
              onClick={onClose}
              aria-label="Close preview"
            >
              <X size={18} />
            </button>
          </div>
        </div>

        <div className="modal-body markdown-body">
          <ReactMarkdown
            remarkPlugins={[remarkGfm]}
            rehypePlugins={[rehypeSanitize]}
          >
            {artifact.content}
          </ReactMarkdown>
        </div>
      </div>
    </div>
  );
}
