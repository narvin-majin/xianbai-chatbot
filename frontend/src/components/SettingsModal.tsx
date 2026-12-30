import { useEffect, useState } from "react";
import { LogOut, Monitor, Moon, ShieldAlert, SlidersHorizontal, Sun, X } from "lucide-react";
import type { ModelInfo } from "../types/chat";
import type { ThemePreference } from "../theme";

export type SettingsTab = "general" | "appearance";

interface SettingsModalProps {
  open: boolean;
  initialTab?: SettingsTab;
  onClose: () => void;
  models?: ModelInfo[];
  defaultChatModelId?: string;
  onSelectDefaultChatModel?: (modelId: string) => Promise<void> | void;
  defaultVoiceModelId?: string;
  onSelectDefaultVoiceModel?: (modelId: string) => Promise<void> | void;
  providerMode: string;
  ownerUsername: string | null;
  theme: ThemePreference;
  onChangeTheme: (theme: ThemePreference) => void;
  onLogout: () => void;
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
  models = [],
  defaultChatModelId = "",
  onSelectDefaultChatModel,
  defaultVoiceModelId = "gemini-4-live",
  onSelectDefaultVoiceModel,
  providerMode,
  ownerUsername,
  theme,
  onChangeTheme,
  onLogout,
}: SettingsModalProps) {
  const [activeTab, setActiveTab] = useState<SettingsTab>(initialTab);

  useEffect(() => {
    if (open) {
      setActiveTab(initialTab);
    }
  }, [open, initialTab]);

  if (!open) return null;

  const chatModels = models.filter((m) => m.category !== "live");
  const liveModels = models.filter((m) => m.category === "live");

  return (
    <div
      className="modal-overlay"
      role="dialog"
      aria-modal="true"
      aria-label="Settings"
      onClick={onClose}
    >
      <div className="modal-card modal-settings" onClick={(e) => e.stopPropagation()}>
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

              {(chatModels.length > 0 || liveModels.length > 0) && (
                <div className="quota-settings-form model-prefs-section">
                  <div className="quota-settings-title">Model Preferences</div>

                  {chatModels.length > 0 && onSelectDefaultChatModel && (
                    <label className="quota-field live-model-picker-field">
                      <span>Default Chat Model</span>
                      <select
                        value={defaultChatModelId}
                        onChange={(e) => void onSelectDefaultChatModel(e.target.value)}
                        aria-label="Default Chat Model"
                        data-testid="default-chat-model-select"
                      >
                        {chatModels.map((cm) => (
                          <option key={cm.id} value={cm.id}>
                            {cm.label}
                          </option>
                        ))}
                      </select>
                    </label>
                  )}

                  {liveModels.length > 0 && onSelectDefaultVoiceModel && (
                    <label className="quota-field live-model-picker-field">
                      <span>Default Voice Model</span>
                      <select
                        value={defaultVoiceModelId}
                        onChange={(e) => void onSelectDefaultVoiceModel(e.target.value)}
                        aria-label="Default Voice Model"
                        data-testid="live-model-select"
                      >
                        {liveModels.map((lm) => (
                          <option key={lm.id} value={lm.id}>
                            {lm.label}
                          </option>
                        ))}
                      </select>
                    </label>
                  )}
                </div>
              )}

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
        </div>
      </div>
    </div>
  );
}
