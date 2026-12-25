import { X } from "lucide-react";
import type { UsageSummary } from "../types/chat";

interface UsageModalProps {
  open: boolean;
  onClose: () => void;
  usage: UsageSummary;
}

function formatWithOptionalLimit(used: number, limit: number | null): string {
  if (limit === null || limit <= 0) {
    return `${used.toLocaleString("en-US")} / Unavailable / Unconfigured`;
  }
  return `${used.toLocaleString("en-US")} / ${limit.toLocaleString("en-US")}`;
}

export function UsageDashboardContent({ usage }: { usage: UsageSummary }) {
  return (
    <div className="usage-dashboard-content">
      <div className="usage-badge-row">
        <span
          className={`status-badge ${usage.measured_requests > 0 ? "measured" : ""}`}
          data-testid="measured-badge"
        >
          Measured: {usage.measured_requests}
        </span>
        <span
          className={`status-badge ${usage.estimated_requests > 0 || usage.context_estimated ? "estimated" : ""}`}
          data-testid="estimated-badge"
        >
          Estimated: {usage.estimated_requests}
        </span>
        <span className="status-badge secondary">{usage.billing_status}</span>
        {usage.context_summary_active && (
          <span className="status-badge summarized" data-testid="modal-summary-badge">
            Summary active · {(usage.context_summary_tokens ?? 0).toLocaleString("en-US")} tok
          </span>
        )}
      </div>

      <div className="usage-grid">
        <div className="usage-tile">
          <span className="usage-tile-label">
            Context usage ({usage.context_estimated ? "Estimated" : "Measured"})
          </span>
          <span className="usage-tile-val">
            {formatWithOptionalLimit(usage.context_used, usage.context_limit)}
          </span>
        </div>
        <div className="usage-tile">
          <span className="usage-tile-label">Daily requests (since midnight PT)</span>
          <span className="usage-tile-val">
            {formatWithOptionalLimit(usage.daily_requests, usage.daily_request_limit)}
          </span>
        </div>
        <div className="usage-tile">
          <span className="usage-tile-label">Input tokens (today / total)</span>
          <span className="usage-tile-val">
            {usage.daily_input_tokens.toLocaleString("en-US")} /{" "}
            {usage.input_tokens.toLocaleString("en-US")}
          </span>
        </div>
        <div className="usage-tile">
          <span className="usage-tile-label">Output tokens (today / total)</span>
          <span className="usage-tile-val">
            {usage.daily_output_tokens.toLocaleString("en-US")} /{" "}
            {usage.output_tokens.toLocaleString("en-US")}
          </span>
        </div>
        <div className="usage-tile">
          <span className="usage-tile-label">Requests / minute (rolling 60s)</span>
          <span className="usage-tile-val">
            {formatWithOptionalLimit(usage.rpm_used, usage.rpm_limit)}
          </span>
        </div>
        <div className="usage-tile">
          <span className="usage-tile-label">Tokens / minute (rolling 60s)</span>
          <span className="usage-tile-val">
            {formatWithOptionalLimit(usage.tpm_used, usage.tpm_limit)}
          </span>
        </div>
        <div className="usage-tile">
          <span className="usage-tile-label">
            Quota reset ({usage.quota_reset_timezone})
          </span>
          <span className="usage-tile-val">{usage.quota_reset_label}</span>
        </div>
        <div className="usage-tile">
          <span className="usage-tile-label">Voice session duration</span>
          <span className="usage-tile-val">{usage.voice_duration_label}</span>
        </div>
        <div className="usage-tile usage-tile-wide">
          <span className="usage-tile-label">API charges (billing config status)</span>
          <span className="usage-tile-val">{usage.api_charges_label}</span>
        </div>
      </div>

      {usage.per_model.length > 0 && (
        <div className="usage-section">
          <h3>Per-model breakdown</h3>
          <table className="usage-table">
            <thead>
              <tr>
                <th>Model</th>
                <th>Daily</th>
                <th>RPM</th>
                <th>In / Out</th>
              </tr>
            </thead>
            <tbody>
              {usage.per_model.map((row) => (
                <tr key={row.model}>
                  <td>{row.model}</td>
                  <td>
                    {row.daily_requests}
                    {row.daily_request_limit ? ` / ${row.daily_request_limit}` : ""}
                  </td>
                  <td>
                    {row.rpm_used}
                    {row.rpm_limit ? ` / ${row.rpm_limit}` : ""}
                  </td>
                  <td>
                    {row.input_tokens.toLocaleString("en-US")} /{" "}
                    {row.output_tokens.toLocaleString("en-US")}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {usage.recent_requests.length > 0 && (
        <div className="usage-section">
          <h3>Recent requests</h3>
          <ul className="usage-recent-list">
            {usage.recent_requests.slice(0, 5).map((entry) => (
              <li key={entry.id} className="usage-recent-item">
                <span className="usage-recent-model">{entry.model}</span>
                <span className="usage-recent-tokens">
                  {entry.input_tokens} in · {entry.output_tokens} out
                </span>
                <span
                  className={`usage-inline-badge ${entry.estimated ? "estimated" : "measured"}`}
                >
                  {entry.estimated ? "Est." : "Meas."}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}

      <p className="usage-note">
        {usage.note ??
          "Local tracking reflects only this app's requests, not other apps sharing the same Google Cloud project."}
      </p>
    </div>
  );
}

export function UsageModal({ open, onClose, usage }: UsageModalProps) {
  if (!open) return null;

  return (
    <div
      className="modal-overlay"
      role="dialog"
      aria-modal="true"
      aria-label="API usage dashboard"
      onClick={onClose}
    >
      <div className="modal-card modal-wide" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <h2>API usage</h2>
          <button
            type="button"
            className="icon-button"
            onClick={onClose}
            aria-label="Close usage dashboard"
          >
            <X size={18} />
          </button>
        </div>

        <div className="modal-body">
          <UsageDashboardContent usage={usage} />
        </div>
      </div>
    </div>
  );
}
