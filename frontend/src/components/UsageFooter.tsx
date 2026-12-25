import { useState } from "react";
import { ChevronDown, ChevronUp } from "lucide-react";
import type { UsageSummary } from "../types/chat";

interface UsageFooterProps {
  usage: UsageSummary;
  onOpenUsageDetails: () => void;
}

function formatLimit(limit: number | null, used: number): string {
  if (limit === null || limit <= 0) {
    return `${used.toLocaleString("en-US")} / Unconfigured`;
  }
  return `${used.toLocaleString("en-US")} / ${limit.toLocaleString("en-US")}`;
}

export function UsageFooter({ usage, onOpenUsageDetails }: UsageFooterProps) {
  const [expanded, setExpanded] = useState(() =>
    typeof window !== "undefined" ? window.innerWidth >= 768 : true
  );

  const hasContextLimit = usage.context_limit !== null && usage.context_limit > 0;
  const percent = hasContextLimit
    ? Math.min(100, Math.round((usage.context_used / usage.context_limit!) * 1000) / 10)
    : 0;

  let barLevel = "normal";
  if (hasContextLimit) {
    if (percent >= usage.thresholds.hard_limit_percent) barLevel = "critical";
    else if (percent >= usage.thresholds.summarize_percent) barLevel = "high";
    else if (percent >= usage.thresholds.warn_percent) barLevel = "warn";
  }

  const toggleButton = (
    <button
      type="button"
      className="usage-collapse-toggle"
      onClick={() => setExpanded((prev) => !prev)}
      aria-expanded={expanded}
      aria-label={expanded ? "Collapse usage details" : "Expand usage details"}
      title={expanded ? "Collapse usage details" : "Expand usage details"}
    >
      {expanded ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
    </button>
  );

  return (
    <footer className="usage-footer" aria-label="Usage and quota status">
      <div className="usage-progress-section">
        <div className="usage-progress-labels">
          <div className="usage-left-meta">
            <button
              type="button"
              className="usage-context-trigger"
              onClick={onOpenUsageDetails}
              title="View full usage dashboard"
            >
              Context usage
            </button>
            <span
              className={`usage-inline-badge ${usage.context_estimated ? "estimated" : "measured"}`}
              data-testid="context-estimation-badge"
            >
              {usage.context_estimated ? "Estimated" : "Measured"}
            </span>
            {usage.context_summary_active && (
              <span
                className="usage-inline-badge summarized"
                data-testid="context-summary-pill"
                title={`Rolling summary active (${usage.context_summary_tokens ?? 0} tokens)`}
              >
                Summarised
              </span>
            )}
          </div>
          <div className="usage-right-meta">
            <span className="usage-fraction" data-testid="context-usage-value">
              {formatLimit(usage.context_limit, usage.context_used)}
            </span>
            {!expanded && toggleButton}
          </div>
        </div>

        <div
          className="usage-bar-track"
          role="progressbar"
          aria-label="Context usage"
          aria-valuenow={usage.context_used}
          aria-valuemin={0}
          aria-valuemax={hasContextLimit ? usage.context_limit! : undefined}
        >
          <div
            className={`usage-bar-fill ${barLevel}`}
            style={{ width: `${percent}%` }}
          />
        </div>
      </div>

      {expanded && (
        <div className="usage-bottom-bar">
          <div className="usage-stats-row expanded" data-testid="usage-stats-row">
            <div className="usage-stat">
              <span className="usage-stat-label">Daily requests</span>
              <span className="usage-stat-value" data-testid="daily-requests-value">
                {usage.daily_request_limit !== null && usage.daily_request_limit > 0
                  ? `${usage.daily_requests} / ${usage.daily_request_limit}`
                  : `${usage.daily_requests} / Unconfigured`}
              </span>
            </div>

            <div className="usage-stat">
              <span className="usage-stat-label">Quota reset</span>
              <span className="usage-stat-value" data-testid="quota-reset-value">
                {usage.quota_reset_label}
              </span>
            </div>

            <div className="usage-stat">
              <span className="usage-stat-label">API charges</span>
              <span className="usage-stat-value" data-testid="api-charges-value">
                {usage.api_charges_label}
              </span>
            </div>
          </div>
          {toggleButton}
        </div>
      )}
    </footer>
  );
}
