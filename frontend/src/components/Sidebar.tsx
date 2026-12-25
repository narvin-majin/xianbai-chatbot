import { type KeyboardEvent, useState } from "react";
import { Check, Pencil, Search, Settings, SquarePen, Trash2, X } from "lucide-react";
import type { Conversation, ConversationGroup } from "../types/chat";

interface SidebarProps {
  open: boolean;
  onCloseMobile: () => void;
  conversations: Conversation[];
  activeConversationId: string;
  onSelectConversation: (id: string) => void;
  onNewChat: () => void;
  onRenameConversation: (id: string, title: string) => void;
  onDeleteConversation: (id: string) => void;
  ownerUsername: string | null;
  onOpenSettings: () => void;
}

const GROUP_ORDER: ConversationGroup[] = ["Today", "Yesterday", "Earlier"];

function getInitial(name: string | null): string {
  const clean = (name || "O").trim();
  return clean ? clean[0].toUpperCase() : "O";
}

export function Sidebar({
  open,
  onCloseMobile,
  conversations,
  activeConversationId,
  onSelectConversation,
  onNewChat,
  onRenameConversation,
  onDeleteConversation,
  ownerUsername,
  onOpenSettings,
}: SidebarProps) {
  const [searchOpen, setSearchOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editingTitle, setEditingTitle] = useState("");

  const displayName = ownerUsername?.trim() || "Owner";
  const initial = getInitial(displayName);

  // When collapsed on desktop, render a slim icon rail (hidden on mobile <= 768px via CSS)
  if (!open) {
    return (
      <nav className="sidebar-rail" aria-label="Collapsed sidebar shortcuts">
        <div className="sidebar-rail-top">
          <button
            type="button"
            className="sidebar-rail-btn"
            onClick={onNewChat}
            aria-label="New chat"
            title="New chat"
          >
            <SquarePen size={19} strokeWidth={1.75} />
          </button>
        </div>
        <button
          type="button"
          className="sidebar-rail-avatar-btn"
          onClick={onOpenSettings}
          aria-label="Open settings"
          title={`${displayName} · Settings`}
        >
          <span className="owner-avatar-circle">{initial}</span>
        </button>
      </nav>
    );
  }

  const normalized = query.trim().toLowerCase();
  const filtered = normalized
    ? conversations.filter(
        (conv) =>
          conv.title.toLowerCase().includes(normalized) ||
          conv.messages.some((m) => m.content.toLowerCase().includes(normalized))
      )
    : conversations;

  const grouped = GROUP_ORDER.map((group) => ({
    group,
    items: filtered.filter((c) => c.group === group),
  })).filter((entry) => entry.items.length > 0);

  const startRename = (conv: Conversation) => {
    setEditingId(conv.id);
    setEditingTitle(conv.title);
  };

  const commitRename = () => {
    if (editingId && editingTitle.trim()) {
      onRenameConversation(editingId, editingTitle.trim());
    }
    setEditingId(null);
    setEditingTitle("");
  };

  const cancelRename = () => {
    setEditingId(null);
    setEditingTitle("");
  };

  const handleRenameKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "Enter") {
      event.preventDefault();
      commitRename();
    } else if (event.key === "Escape") {
      event.preventDefault();
      cancelRename();
    }
  };

  return (
    <>
      <div
        className="sidebar-backdrop"
        onClick={onCloseMobile}
        aria-hidden="true"
      />
      <aside className="sidebar" aria-label="Chat history">
        <div className="sidebar-top-actions">
          <div className="sidebar-mobile-header">
            <span className="sidebar-mobile-title">Chats</span>
            <button
              type="button"
              className="icon-button sidebar-mobile-close"
              onClick={onCloseMobile}
              aria-label="Close sidebar"
            >
              <X size={18} />
            </button>
          </div>
          <button
            type="button"
            className="sidebar-action-btn"
            onClick={() => {
              onNewChat();
              onCloseMobile();
            }}
          >
            <SquarePen size={17} strokeWidth={1.75} />
            <span>New chat</span>
          </button>

          {!searchOpen ? (
            <button
              type="button"
              className="sidebar-action-btn"
              onClick={() => setSearchOpen(true)}
            >
              <Search size={17} strokeWidth={1.75} />
              <span>Search chats</span>
            </button>
          ) : (
            <div className="sidebar-search-box">
              <Search size={15} strokeWidth={1.75} className="search-icon" />
              <input
                type="search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search chats..."
                aria-label="Search chats"
                autoFocus
              />
              <button
                type="button"
                className="search-clear-btn"
                onClick={() => {
                  setQuery("");
                  setSearchOpen(false);
                }}
                aria-label="Close search"
              >
                <X size={14} />
              </button>
            </div>
          )}
        </div>

        <nav className="sidebar-history" aria-label="Conversations">
          {grouped.length === 0 ? (
            <p className="sidebar-empty">No matching chats</p>
          ) : (
            grouped.map(({ group, items }) => (
              <div key={group} className="history-group">
                <div className="history-group-label">{group}</div>
                {items.map((conv) => {
                  const isActive = conv.id === activeConversationId;
                  const isEditing = editingId === conv.id;

                  if (isEditing) {
                    return (
                      <div key={conv.id} className="history-rename-row">
                        <input
                          type="text"
                          value={editingTitle}
                          onChange={(e) => setEditingTitle(e.target.value)}
                          onKeyDown={handleRenameKeyDown}
                          aria-label={`Rename ${conv.title}`}
                          autoFocus
                        />
                        <button
                          type="button"
                          className="history-row-icon-btn"
                          onClick={commitRename}
                          aria-label="Save chat title"
                          title="Save"
                        >
                          <Check size={13} />
                        </button>
                        <button
                          type="button"
                          className="history-row-icon-btn"
                          onClick={cancelRename}
                          aria-label="Cancel rename"
                          title="Cancel"
                        >
                          <X size={13} />
                        </button>
                      </div>
                    );
                  }

                  return (
                    <div
                      key={conv.id}
                      className={`history-item-row ${isActive ? "active" : ""}`}
                    >
                      <button
                        type="button"
                        className="history-item-btn"
                        aria-current={isActive ? "page" : undefined}
                        onClick={() => {
                          onSelectConversation(conv.id);
                          onCloseMobile();
                        }}
                      >
                        <span className="history-item-title">{conv.title}</span>
                      </button>
                      <div className="history-item-actions">
                        <button
                          type="button"
                          className="history-row-icon-btn"
                          onClick={(e) => {
                            e.stopPropagation();
                            startRename(conv);
                          }}
                          aria-label={`Rename ${conv.title}`}
                          title="Rename chat"
                        >
                          <Pencil size={12} />
                        </button>
                        <button
                          type="button"
                          className="history-row-icon-btn danger"
                          onClick={(e) => {
                            e.stopPropagation();
                            onDeleteConversation(conv.id);
                          }}
                          aria-label={`Delete ${conv.title}`}
                          title="Delete chat"
                        >
                          <Trash2 size={12} />
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            ))
          )}
        </nav>

        <div className="sidebar-footer">
          <button
            type="button"
            className="sidebar-profile-btn"
            onClick={() => {
              onOpenSettings();
              onCloseMobile();
            }}
            aria-label="Open settings"
            title="Open settings & API usage"
          >
            <span className="owner-avatar-circle">{initial}</span>
            <span className="owner-username-label">{displayName}</span>
            <Settings size={16} strokeWidth={1.75} className="sidebar-settings-gear" />
          </button>
        </div>
      </aside>
    </>
  );
}
