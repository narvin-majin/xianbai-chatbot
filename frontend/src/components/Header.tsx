import { EyeOff, PanelLeft } from "lucide-react";

interface HeaderProps {
  sidebarOpen: boolean;
  onToggleSidebar: () => void;
  incognito: boolean;
  onToggleIncognito: () => void;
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
                ? "Incognito active: messages are not saved to SQLite history (still counted in API usage)"
                : "Switch to Incognito chat (no history saved)"
            }
          >
            <EyeOff size={15} strokeWidth={1.8} />
            <span>Incognito</span>
          </button>
        </div>
      </div>
    </header>
  );
}
