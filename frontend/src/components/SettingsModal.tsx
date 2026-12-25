import { type FormEvent, useEffect, useState } from "react";
import { BarChart3, LogOut, Monitor, Moon, ShieldAlert, SlidersHorizontal, Sun, X } from "lucide-react";
import type { AppSettings, ModelInfo, UsageSummary } from "../types/chat";
import type { ThemePreference } from "../theme";
import { UsageDashboardContent } from "./UsageModal";

export type SettingsTab = "general" | "appearance" | "usage";

interface SettingsModalProps {
  open: boolean;
  initialTab?: SettingsTab;
  onClose: () => void;
  selectedModel: ModelInfo | undefined;
  providerMode: string;
  ownerUsername: string | null;
  quotaSettings: AppSettings | null;
  usage: UsageSummary;
  theme: ThemePreference;
  onChangeTheme: (theme: ThemePreference) => void;
  onSaveQuotaLimits: (limits: {
    rpm_limit: number | null;
    tpm_limit: number | null;
    daily_request_limit: number | null;
    context_token_limit: number | null;
  }) => Promise<void>;
  onLogout: () => void;
}

function toInputValue(val: number | null | undefined): string {
  return val !== null && val !== undefined && val > 0 ? String(val) : "";
}

function parseOptionalLimit(raw: string): number | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  const num = Number(trimmed);
  if (!Number.isFinite(num) || num <= 0) return null;
  return Math.floor(num);
}

const THEME_OPTIONS: Array<{ value: ThemePreference; label: string; description: string; icon: typeof Sun }> = [
  { value: "light", label: "Light", description: "Bright, clean daytime contrast", icon: Sun },
  { value: "dark", label: "Dark", description: "Easy on the eyes in low light", icon: Moon },
  { value: "system", label: "System", description: "Match your device preference", icon: Monitor },
];

export function SettingsModal({
  open,
  initialTab = "general",
  onClose,
  selectedModel,
  providerMode,
  ownerUsername,
  quotaSettings,
  usage,
  theme,
  onChangeTheme,
  onSaveQuotaLimits,
  onLogout,
}: SettingsModalProps) {
  const [activeTab, setActiveTab] = useState<SettingsTab>(initialTab);
  const [rpmInput, setRpmInput] = useState("");
  const [tpmInput, setTpmInput] = useState("");
  const [rpdInput, setRpdInput] = useState("");
  const [contextInput, setContextInput] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (open) {
      setActiveTab(initialTab);
      setRpmInput(toInputValue(quotaSettings?.rpm_limit));
      setTpmInput(toInputValue(quotaSettings?.tpm_limit));
      setRpdInput(toInputValue(quotaSettings?.daily_request_limit));
      setContextInput(toInputValue(quotaSettings?.context_token_limit));
    }
  }, [open, initialTab, quotaSettings]);

  if (!open) return null;

  const handleSave = async (event: FormEvent) => {
    event.preventDefault();
    setSaving(true);
    try {
      await onSaveQuotaLimits({
        rpm_limit: parseOptionalLimit(rpmInput),
        tpm_limit: parseOptionalLimit(tpmInput),
        daily_request_limit: parseOptionalLimit(rpdInput),
        context_token_limit: parseOptionalLimit(contextInput),
      });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div
      className="modal-overlay"
      role="dialog"
      aria-modal="true"
      aria-label="Settings"
      onClick={onClose}
    >
      <div
        className={`modal-card ${activeTab === "usage" ? "modal-wide" : "modal-settings"}`}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="modal-header">
          <h2>Settings</h2>
          <button
            type="button"
            className="icon-button"
            onClick={onClose}
            aria-label="Close settings"
          >
            <X size={18} />
          </button>
        </div>

        <div className="settings-tabs" role="tablist" aria-label="Settings sections">
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "general"}
            className={`settings-tab-btn ${activeTab === "general" ? "active" : ""}`}
            onClick={() => setActiveTab("general")}
          >
            <SlidersHorizontal size={15} />
            <span>General</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "appearance"}
            className={`settings-tab-btn ${activeTab === "appearance" ? "active" : ""}`}
            onClick={() => setActiveTab("appearance")}
          >
            <Moon size={15} />
            <span>Appearance</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "usage"}
            className={`settings-tab-btn ${activeTab === "usage" ? "active" : ""}`}
            onClick={() => setActiveTab("usage")}
          >
            <BarChart3 size={15} />
            <span>API Usage</span>
          </button>
        </div>

        <div className="modal-body settings-body">
          {activeTab === "general" && (
            <>
              {ownerUsername && (
                <div className="settings-row">
                  <span className="settings-label">Signed in as</span>
                  <span className="settings-value">{ownerUsername}</span>
                </div>
              )}
              <div className="settings-row">
                <span className="settings-label">Active provider</span>
                <span className="settings-value">
                  {providerMode === "gemini"
                    ? "Google Gemini API"
                    : providerMode === "mock"
                      ? "MockProvider (Offline)"
                      : providerMode}
                </span>
              </div>
              <div className="settings-row">
                <span className="settings-label">Selected model</span>
                <span className="settings-value">
                  {selectedModel?.label ?? "Gemini Flash-Lite"} (manual only)
                </span>
              </div>
              <div className="settings-row">
                <span className="settings-label">Auto model switching</span>
                <span className="settings-value">Disabled by policy</span>
              </div>

              <form className="quota-settings-form" onSubmit={handleSave}>
                <div className="quota-settings-title">
                  Local quota ceilings (blank or 0 = Unconfigured)
                </div>
                <div className="quota-settings-grid">
                  <label className="quota-field">
                    <span>RPM limit</span>
                    <input
                      type="number"
                      min={0}
                      value={rpmInput}
                      onChange={(e) => setRpmInput(e.target.value)}
                      placeholder="Unconfigured"
                    />
                  </label>
                  <label className="quota-field">
                    <span>TPM limit</span>
                    <input
                      type="number"
                      min={0}
                      value={tpmInput}
                      onChange={(e) => setTpmInput(e.target.value)}
                      placeholder="Unconfigured"
                    />
                  </label>
                  <label className="quota-field">
                    <span>Daily requests (RPD)</span>
                    <input
                      type="number"
                      min={0}
                      value={rpdInput}
                      onChange={(e) => setRpdInput(e.target.value)}
                      placeholder="Unconfigured"
                    />
                  </label>
                  <label className="quota-field">
                    <span>Context limit</span>
                    <input
                      type="number"
                      min={0}
                      value={contextInput}
                      onChange={(e) => setContextInput(e.target.value)}
                      placeholder="Unconfigured"
                    />
                  </label>
                </div>
                <div className="quota-save-row">
                  <button type="submit" className="secondary-btn" disabled={saving}>
                    {saving ? "Saving..." : "Save limits"}
                  </button>
                </div>
              </form>

              <div className="privacy-notice">
                <ShieldAlert size={17} />
                <p>
                  <strong>Free-tier data privacy notice:</strong> Avoid uploading
                  confidential or sensitive documents until provider data terms have
                  been reviewed.
                </p>
              </div>

              <div className="settings-actions">
                <button
                  type="button"
                  className="secondary-btn logout-btn"
                  onClick={onLogout}
                >
                  <LogOut size={15} />
                  <span>Sign out</span>
                </button>
              </div>
            </>
          )}

          {activeTab === "appearance" && (
            <div className="appearance-section">
              <div className="appearance-heading">
                <h3>Theme</h3>
                <p>Choose how AI Chat looks on this device. Saved locally.</p>
              </div>
              <div className="theme-options-grid" role="radiogroup" aria-label="Theme">
                {THEME_OPTIONS.map((opt) => {
                  const Icon = opt.icon;
                  const active = theme === opt.value;
                  return (
                    <button
                      key={opt.value}
                      type="button"
                      role="radio"
                      aria-checked={active}
                      className={`theme-option-card ${active ? "active" : ""}`}
                      onClick={() => onChangeTheme(opt.value)}
                      data-testid={`theme-option-${opt.value}`}
                    >
                      <Icon size={20} strokeWidth={1.8} />
                      <span className="theme-option-label">{opt.label}</span>
                      <span className="theme-option-desc">{opt.description}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {activeTab === "usage" && <UsageDashboardContent usage={usage} />}
        </div>
      </div>
    </div>
  );
}
