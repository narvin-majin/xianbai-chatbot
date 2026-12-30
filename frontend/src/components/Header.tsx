import { PanelLeft } from "lucide-react";

interface HeaderProps {
  sidebarOpen: boolean;
  onToggleSidebar: () => void;
  incognito: boolean;
  onToggleIncognito: () => void;
}

function IncognitoIcon() {
  return (
    <svg
      width="16"
      height="16"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M5 11l1.7-5.6A1.5 1.5 0 0 1 8.1 4.4l2.9.8 1 .3 1-.3 2.9-.8a1.5 1.5 0 0 1 1.4 1L19 11" />
      <line x1="2.5" y1="11.5" x2="21.5" y2="11.5" />
      <circle cx="8" cy="16.5" r="3" />
      <circle cx="16" cy="16.5" r="3" />
      <line x1="11" y1="16.5" x2="13" y2="16.5" />
    </svg>
  );
}

export function Header({
  sidebarOpen,
  onToggleSidebar,
  incognito,
  onToggleIncognito,
}: HeaderProps) {
  return (
    <header className="app-header">
      <div className="app-header-inner">
        <div className="header-left">
          <button
            type="button"
            className="icon-button"
            onClick={onToggleSidebar}
            aria-label={sidebarOpen ? "Hide sidebar" : "Show sidebar"}
            aria-expanded={sidebarOpen}
            title={sidebarOpen ? "Hide sidebar" : "Show sidebar"}
          >
            <PanelLeft size={20} strokeWidth={1.75} />
          </button>
          <h1 className="app-title">AI Chat</h1>
        </div>

        <div className="header-right">
          <button
            type="button"
            className={`incognito-pill ${incognito ? "active" : ""}`}
            onClick={onToggleIncognito}
            aria-pressed={incognito}
            data-testid="incognito-toggle"
            title={
              incognito
                ? "Incognito active: messages are not saved to SQLite history"
                : "Switch to Incognito chat (no history saved)"
            }
          >
            <IncognitoIcon />
            <span>Incognito</span>
          </button>
        </div>
      </div>
    </header>
  );
}
