import { Download, FileText } from "lucide-react";
import type { ArtifactItem } from "../types/chat";
import { triggerArtifactDownload } from "../api/client";

interface ArtifactCardProps {
  artifact: ArtifactItem;
  onPreview: (artifact: ArtifactItem) => void;
}

export function ArtifactCard({ artifact, onPreview }: ArtifactCardProps) {
  return (
    <div className="artifact-card" data-testid="artifact-card">
      <button
        type="button"
        className="artifact-card-main"
        onClick={() => onPreview(artifact)}
        title={`Preview ${artifact.filename}`}
      >
        <div className="artifact-icon-wrap" aria-hidden="true">
          <FileText size={20} strokeWidth={1.75} />
        </div>
        <div className="artifact-meta">
          <div className="artifact-filename">{artifact.filename}</div>
          <div className="artifact-subtitle">Markdown document</div>
        </div>
      </button>

      <button
        type="button"
        className="artifact-download-btn"
        onClick={(e) => {
          e.stopPropagation();
          triggerArtifactDownload(artifact);
        }}
        aria-label={`Download ${artifact.filename}`}
        title={`Download ${artifact.filename}`}
      >
        <Download size={18} strokeWidth={1.75} />
      </button>
    </div>
  );
}
