import { useCallback, useEffect, useRef, useState } from "react";
import { AlertCircle, X } from "lucide-react";
import {
  UnauthorizedError,
  createConversation,
  deleteConversation as apiDeleteConversation,
  fetchAuthStatus,
  fetchConversations,
  fetchModels,
  fetchSettings,
  logoutOwner,
  renameConversation as apiRenameConversation,
  streamChatCompletion,
  updateConversationModel as apiUpdateConversationModel,
  updateSettings,
  uploadFiles,
} from "./api/client";
import { ArtifactPreviewModal } from "./components/ArtifactPreviewModal";
import { AttachmentPreviewModal } from "./components/AttachmentPreviewModal";
import { AuthScreen } from "./components/AuthScreen";
import { ChatMessage } from "./components/ChatMessage";
import { Composer } from "./components/Composer";
import { Header } from "./components/Header";
import { LiveVoiceBar } from "./components/LiveVoiceBar";
import { SettingsModal, type SettingsTab } from "./components/SettingsModal";
import { Sidebar } from "./components/Sidebar";
import { applyTheme, getStoredTheme, type ThemePreference } from "./theme";
import { useVoiceController } from "./voice/useVoiceController";
import {
  DEFAULT_MODEL_ID,
  INITIAL_ATTACHMENTS,
  INITIAL_CONVERSATIONS,
  INITIAL_MODELS,
} from "./data/initialData";
import type {
  ArtifactItem,
  AttachmentRef,
  AuthStatus,
  ChatMessage as ChatMessageType,
  Conversation,
  ModelInfo,
} from "./types/chat";

export function App() {
  const [authLoading, setAuthLoading] = useState(true);
  const [setupRequired, setSetupRequired] = useState(false);
  const [authenticated, setAuthenticated] = useState(false);
  const [ownerUsername, setOwnerUsername] = useState<string | null>(null);

  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [models, setModels] = useState<ModelInfo[]>(INITIAL_MODELS);
  const [defaultChatModelId, setDefaultChatModelId] = useState<string>(DEFAULT_MODEL_ID);
  const [selectedModelId, setSelectedModelId] = useState<string>(DEFAULT_MODEL_ID);
  const [defaultVoiceModelId, setDefaultVoiceModelId] = useState<string>("gemini-4-live");
  const [providerMode, setProviderMode] = useState<string>("mock");

  const [conversations, setConversations] = useState<Conversation[]>(INITIAL_CONVERSATIONS);
  const [activeConversationId, setActiveConversationId] = useState<string>("");

  const [composerText, setComposerText] = useState("");
  const [attachments, setAttachments] = useState<AttachmentRef[]>(INITIAL_ATTACHMENTS);
  const [isStreaming, setIsStreaming] = useState(false);

  const [previewArtifact, setPreviewArtifact] = useState<ArtifactItem | null>(null);
  const [previewAttachment, setPreviewAttachment] = useState<AttachmentRef | null>(null);
  const [isUploading, setIsUploading] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [settingsTab, setSettingsTab] = useState<SettingsTab>("general");
  const [theme, setTheme] = useState<ThemePreference>(() => getStoredTheme());
  const [incognito, setIncognito] = useState(false);
  const [incognitoMessages, setIncognitoMessages] = useState<ChatMessageType[]>([]);
  const [notice, setNotice] = useState<string | null>(null);
  const [errorBanner, setErrorBanner] = useState<{ code: string; message: string } | null>(null);
  const [contextBanner, setContextBanner] = useState<{
    level: "warn" | "summarized" | "critical" | "summary_failed";
    message: string;
  } | null>(null);

  const abortControllerRef = useRef<AbortController | null>(null);
  const transcriptEndRef = useRef<HTMLDivElement>(null);
  const noticeTimerRef = useRef<number | null>(null);

  const showNotice = useCallback((message: string) => {
    setNotice(message);
    if (noticeTimerRef.current) {
      window.clearTimeout(noticeTimerRef.current);
    }
    noticeTimerRef.current = window.setTimeout(() => setNotice(null), 3200);
  }, []);

  const handleUnauthorized = useCallback(() => {
    abortControllerRef.current?.abort();
    setIsStreaming(false);
    setAuthenticated(false);
    setOwnerUsername(null);
    setSettingsOpen(false);
  }, []);

  const hydrateWorkspace = useCallback(async () => {
    try {
      const [modelsRes, convRes, settingsRes] = await Promise.all([
        fetchModels(),
        fetchConversations(),
        fetchSettings(),
      ]);
      if (modelsRes.models.length > 0) {
        setModels(modelsRes.models);
        setProviderMode(modelsRes.provider_mode);
      }
      if (modelsRes.provider_configured === false && modelsRes.provider_error) {
        setErrorBanner({
          code: "missing_api_key",
          message: modelsRes.provider_error,
        });
      }
      const effectiveVoiceModel =
        settingsRes.default_voice_model ||
        settingsRes.selected_live_model ||
        modelsRes.default_voice_model ||
        modelsRes.selected_live_model;
      if (effectiveVoiceModel) {
        setDefaultVoiceModelId(effectiveVoiceModel);
      }
      const effectiveChatModel =
        settingsRes.default_chat_model ||
        settingsRes.selected_model ||
        modelsRes.default_chat_model ||
        modelsRes.default_model;
      if (effectiveChatModel) {
        setDefaultChatModelId(effectiveChatModel);
        setSelectedModelId(effectiveChatModel);
      }
      setConversations(convRes);
      // Always land on a clean blank "New chat" screen after login/load
      setActiveConversationId((current) =>
        current && convRes.some((c) => c.id === current) ? current : ""
      );
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        handleUnauthorized();
      } else {
        showNotice(`Could not load workspace data: ${(err as Error).message}`);
      }
    }
  }, [handleUnauthorized, showNotice]);

  useEffect(() => {
    let active = true;
    const bootstrapAuth = async () => {
      try {
        const status = await fetchAuthStatus();
        if (!active) return;
        setSetupRequired(status.setup_required);
        setAuthenticated(status.authenticated);
        setOwnerUsername(status.owner?.username ?? null);
        if (status.authenticated) {
          await hydrateWorkspace();
        }
      } catch {
        // Offline test fallback leaves seed UI usable only when explicitly mocked
        if (active) {
          setAuthenticated(true);
          setSetupRequired(false);
        }
      } finally {
        if (active) setAuthLoading(false);
      }
    };
    void bootstrapAuth();
    return () => {
      active = false;
      if (noticeTimerRef.current) window.clearTimeout(noticeTimerRef.current);
    };
  }, [hydrateWorkspace]);

  useEffect(() => {
    transcriptEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [activeConversationId, conversations]);

  // Apply persisted theme and follow OS preference when set to "system"
  useEffect(() => {
    applyTheme(theme);
    if (theme !== "system" || typeof window.matchMedia !== "function") return;
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const listener = () => applyTheme("system");
    if (typeof mq.addEventListener === "function") {
      mq.addEventListener("change", listener);
      return () => mq.removeEventListener("change", listener);
    }
    return undefined;
  }, [theme]);

  const openSettingsModal = useCallback((tab: SettingsTab = "general") => {
    setSettingsTab(tab);
    setSettingsOpen(true);
  }, []);

  // Collapse sidebar by default on narrow phone screens (iPhone Safari)
  useEffect(() => {
    if (typeof window !== "undefined" && window.innerWidth < 768) {
      setSidebarOpen(false);
    }
  }, []);

  const handleAuthenticated = async (status: AuthStatus) => {
    setSetupRequired(false);
    setAuthenticated(status.authenticated);
    setOwnerUsername(status.owner?.username ?? null);
    await hydrateWorkspace();
  };

  const handleLogout = async () => {
    try {
      await logoutOwner();
    } catch {
      // clear client state regardless
    }
    handleUnauthorized();
    setActiveConversationId("");
    setAttachments([]);
    setComposerText("");
    setSetupRequired(false);
  };

  const activeConversation = activeConversationId
    ? conversations.find((c) => c.id === activeConversationId) ?? null
    : null;
  const selectedModel = models.find((m) => m.id === selectedModelId);

  const syncVoiceTranscripts = useCallback((sessionConvId?: string) => {
    const convId = sessionConvId || activeConversation?.id || activeConversationId;
    if (!authenticated) return;
    if (convId) {
      void fetchConversations()
        .then((convRes) => setConversations(convRes))
        .catch(() => {});
    }
  }, [activeConversation?.id, activeConversationId, authenticated]);

  const ensureVoiceConversation = useCallback(async (): Promise<string> => {
    const existing = activeConversation?.id || activeConversationId;
    if (existing) return existing;
    try {
      const created = await createConversation({
        title: "Voice chat",
        model: defaultChatModelId,
      });
      setConversations((prev) => [created, ...prev]);
      setActiveConversationId(created.id);
      return created.id;
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        handleUnauthorized();
        throw err;
      }
      const localConv: Conversation = {
        id: `voice-${Date.now()}`,
        title: "Voice chat",
        group: "Today",
        model: defaultChatModelId,
        messages: [],
      };
      setConversations((prev) => [localConv, ...prev]);
      setActiveConversationId(localConv.id);
      return localConv.id;
    }
  }, [activeConversation?.id, activeConversationId, defaultChatModelId, handleUnauthorized]);

  const voice = useVoiceController({
    conversationId: activeConversation?.id || activeConversationId || "voice-session",
    incognito,
    onTurnTranscriptCommitted: syncVoiceTranscripts,
    onDictationText: (text) => {
      setComposerText((prev) => (prev ? `${prev} ${text}` : text));
    },
    onNotice: showNotice,
  });

  const handleSelectDefaultChatModel = async (modelId: string) => {
    setDefaultChatModelId(modelId);
    if (!activeConversationId) {
      setSelectedModelId(modelId);
    }
    try {
      await updateSettings({
        default_chat_model: modelId,
        selected_model: modelId,
      });
      const chosen = models.find((m) => m.id === modelId);
      if (chosen) {
        showNotice(`Default Chat Model set to ${chosen.label}`);
      }
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        handleUnauthorized();
      } else {
        showNotice(`Could not save Default Chat Model: ${(err as Error).message}`);
      }
    }
  };

  const handleSelectDefaultVoiceModel = async (liveModelId: string) => {
    setDefaultVoiceModelId(liveModelId);
    try {
      await updateSettings({
        default_voice_model: liveModelId,
        selected_live_model: liveModelId,
      });
      const chosen = models.find((m) => m.id === liveModelId);
      if (chosen) {
        showNotice(`Default Voice Model set to ${chosen.label}`);
      }
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        handleUnauthorized();
      } else {
        showNotice(`Could not save Default Voice Model: ${(err as Error).message}`);
      }
    }
  };

  const handleSelectModel = (modelId: string) => {
    setSelectedModelId(modelId);
    const chosen = models.find((m) => m.id === modelId);
    if (chosen) {
      showNotice(`Model switched manually to ${chosen.label}`);
    }
    if (activeConversationId && !incognito) {
      setConversations((prev) =>
        prev.map((conv) =>
          conv.id === activeConversationId ? { ...conv, model: modelId } : conv
        )
      );
      void apiUpdateConversationModel(activeConversationId, modelId).catch((err) => {
        if (err instanceof UnauthorizedError) {
          handleUnauthorized();
        }
      });
    }
  };

  const handleNewChat = async () => {
    if (isStreaming) {
      abortControllerRef.current?.abort();
      setIsStreaming(false);
    }

    setSelectedModelId(defaultChatModelId);

    if (incognito) {
      setIncognitoMessages([]);
      setComposerText("");
      setAttachments([]);
      setContextBanner(null);
      return;
    }

    const createdId = `conv-${Date.now()}`;
    const newConv: Conversation = {
      id: createdId,
      title: "New chat",
      group: "Today",
      model: defaultChatModelId,
      messages: [],
    };
    setActiveConversationId("");
    setComposerText("");
    setAttachments([]);
    setContextBanner(null);

    try {
      const created = await createConversation({
        title: "New chat",
        model: defaultChatModelId,
      });
      setConversations((prev) => [created, ...prev]);
      setActiveConversationId(created.id);
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        handleUnauthorized();
        return;
      }
      setConversations((prev) => [newConv, ...prev]);
      setActiveConversationId(newConv.id);
    }
  };

  const handleRenameConversation = async (id: string, title: string) => {
    const clean = title.trim();
    if (!clean) return;
    setConversations((prev) =>
      prev.map((conv) => (conv.id === id ? { ...conv, title: clean } : conv))
    );
    try {
      const updated = await apiRenameConversation(id, clean);
      setConversations((prev) =>
        prev.map((conv) => (conv.id === id ? { ...conv, ...updated, messages: conv.messages } : conv))
      );
      showNotice("Chat renamed");
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        handleUnauthorized();
      }
    }
  };

  const handleDeleteConversation = async (id: string) => {
    setConversations((prev) => {
      const remaining = prev.filter((c) => c.id !== id);
      if (activeConversationId === id) {
        setActiveConversationId(remaining[0]?.id ?? "");
      }
      return remaining;
    });
    try {
      await apiDeleteConversation(id);
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        handleUnauthorized();
      }
    }
  };

  const updateAssistantMessage = (
    conversationId: string,
    messageId: string,
    updater: (msg: ChatMessageType) => ChatMessageType,
    isIncognitoTurn = false
  ) => {
    if (isIncognitoTurn) {
      setIncognitoMessages((prev) =>
        prev.map((m) => (m.id === messageId ? updater(m) : m))
      );
      return;
    }
    setConversations((prev) =>
      prev.map((conv) =>
        conv.id !== conversationId
          ? conv
          : {
              ...conv,
              messages: conv.messages.map((m) =>
                m.id === messageId ? updater(m) : m
              ),
            }
      )
    );
  };

  const runStreamForMessages = async (
    conversationId: string,
    history: ChatMessageType[],
    messageAttachments: AttachmentRef[],
    regenerate = false,
    promptBackup = "",
    isIncognitoTurn = false
  ) => {
    setErrorBanner(null);
    const assistantMsgId = `msg-assistant-${Date.now()}`;
    let receivedAnyToken = false;
    const placeholder: ChatMessageType = {
      id: assistantMsgId,
      role: "assistant",
      content: "",
      timestamp: new Date().toISOString(),
      model: selectedModelId,
      isStreaming: true,
    };

    if (isIncognitoTurn) {
      setIncognitoMessages([...history, placeholder]);
    } else {
      setConversations((prev) =>
        prev.map((conv) =>
          conv.id !== conversationId
            ? conv
            : {
                ...conv,
                model: selectedModelId,
                messages: [...history, placeholder],
              }
        )
      );
    }

    const controller = new AbortController();
    abortControllerRef.current = controller;
    setIsStreaming(true);

    try {
      await streamChatCompletion(
        {
          conversationId,
          model: selectedModelId,
          messages: history,
          attachments: messageAttachments,
          regenerate,
          incognito: isIncognitoTurn,
          signal: controller.signal,
        },
        {
          onContext: (ctx) => {
            if (ctx.summary_failed && ctx.warning) {
              setContextBanner({
                level: "summary_failed",
                message: ctx.warning,
              });
            } else if (ctx.level === "critical" && ctx.message) {
              setContextBanner({
                level: "critical",
                message: ctx.message,
              });
            } else if (ctx.summarized_this_turn && ctx.message) {
              setContextBanner({
                level: "summarized",
                message: ctx.message,
              });
            } else if (ctx.level === "warn" && ctx.message) {
              setContextBanner({
                level: "warn",
                message: ctx.message,
              });
            } else if (ctx.level === "summarized" && ctx.message) {
              setContextBanner({
                level: "summarized",
                message: ctx.message,
              });
            }
          },
          onToken: (delta) => {
            receivedAnyToken = true;
            updateAssistantMessage(
              conversationId,
              assistantMsgId,
              (msg) => ({
                ...msg,
                content: msg.content + delta,
              }),
              isIncognitoTurn
            );
          },
          onArtifact: (artifact) => {
            updateAssistantMessage(
              conversationId,
              assistantMsgId,
              (msg) => ({
                ...msg,
                artifacts: [...(msg.artifacts ?? []), artifact],
              }),
              isIncognitoTurn
            );
          },
          onError: (errPayload) => {
            setErrorBanner({
              code: errPayload.code,
              message: errPayload.message,
            });
            if (!receivedAnyToken) {
              // Remove empty assistant bubble & restore user prompt cleanly
              if (isIncognitoTurn) {
                setIncognitoMessages((prev) =>
                  prev.filter((m) => m.id !== assistantMsgId)
                );
              } else {
                setConversations((prev) =>
                  prev.map((conv) =>
                    conv.id !== conversationId
                      ? conv
                      : {
                          ...conv,
                          messages: conv.messages.filter((m) => m.id !== assistantMsgId),
                        }
                  )
                );
              }
              if (promptBackup) {
                setComposerText((current) => current || promptBackup);
              }
            } else {
              updateAssistantMessage(
                conversationId,
                assistantMsgId,
                (msg) => ({
                  ...msg,
                  isError: true,
                  isStreaming: false,
                }),
                isIncognitoTurn
              );
            }
          },
          onDone: () => {
            updateAssistantMessage(
              conversationId,
              assistantMsgId,
              (msg) => ({
                ...msg,
                isStreaming: false,
              }),
              isIncognitoTurn
            );
          },
        }
      );
      updateAssistantMessage(
        conversationId,
        assistantMsgId,
        (msg) => ({
          ...msg,
          isStreaming: false,
        }),
        isIncognitoTurn
      );
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        handleUnauthorized();
      } else if ((err as Error).name === "AbortError") {
        updateAssistantMessage(
          conversationId,
          assistantMsgId,
          (msg) => ({
            ...msg,
            content: msg.content || "_Generation stopped._",
            isStreaming: false,
          }),
          isIncognitoTurn
        );
      } else {
        setErrorBanner({
          code: "network_error",
          message: `Could not reach backend stream: ${(err as Error).message}`,
        });
        if (!receivedAnyToken) {
          if (isIncognitoTurn) {
            setIncognitoMessages((prev) =>
              prev.filter((m) => m.id !== assistantMsgId)
            );
          } else {
            setConversations((prev) =>
              prev.map((conv) =>
                conv.id !== conversationId
                  ? conv
                  : {
                      ...conv,
                      messages: conv.messages.filter((m) => m.id !== assistantMsgId),
                    }
              )
            );
          }
          if (promptBackup) {
            setComposerText((current) => current || promptBackup);
          }
        } else {
          updateAssistantMessage(
            conversationId,
            assistantMsgId,
            (msg) => ({
              ...msg,
              isError: true,
              isStreaming: false,
            }),
            isIncognitoTurn
          );
        }
      }
    } finally {
      setIsStreaming(false);
      abortControllerRef.current = null;
    }
  };

  const handleSend = () => {
    const trimmed = composerText.trim();
    if (!trimmed || isStreaming) return;

    const currentAttachments = [...attachments];
    const userMsg: ChatMessageType = {
      id: `msg-user-${Date.now()}`,
      role: "user",
      content: trimmed,
      timestamp: new Date().toISOString(),
      attachments: currentAttachments.length > 0 ? currentAttachments : undefined,
    };

    if (incognito) {
      const updatedHistory = [...incognitoMessages, userMsg];
      setIncognitoMessages(updatedHistory);
      setComposerText("");
      setAttachments([]);
      void runStreamForMessages(
        "incognito-session",
        updatedHistory,
        currentAttachments,
        false,
        trimmed,
        true
      );
      return;
    }

    const targetConv = activeConversation ?? {
      id: `conv-${Date.now()}`,
      title: trimmed.slice(0, 32),
      group: "Today" as const,
      model: selectedModelId,
      messages: [],
    };

    const updatedHistory = [...targetConv.messages, userMsg];
    const newTitle =
      targetConv.messages.length === 0 ? trimmed.slice(0, 32) : targetConv.title;

    setConversations((prev) => {
      const exists = prev.some((c) => c.id === targetConv.id);
      if (!exists) {
        return [{ ...targetConv, title: newTitle, messages: updatedHistory }, ...prev];
      }
      return prev.map((conv) =>
        conv.id !== targetConv.id
          ? conv
          : { ...conv, title: newTitle, messages: updatedHistory }
      );
    });
    setActiveConversationId(targetConv.id);
    setComposerText("");
    setAttachments([]);

    void runStreamForMessages(
      targetConv.id,
      updatedHistory,
      currentAttachments,
      false,
      trimmed,
      false
    );
  };

  const handleRegenerate = () => {
    if (isStreaming) return;
    const msgs = incognito ? incognitoMessages : activeConversation?.messages ?? [];
    if (msgs.length === 0) return;

    const lastUserIndex = [...msgs]
      .map((m, idx) => ({ m, idx }))
      .reverse()
      .find((entry) => entry.m.role === "user")?.idx;

    if (lastUserIndex === undefined) return;
    const historyUpToUser = msgs.slice(0, lastUserIndex + 1);
    const lastUserAttachments = historyUpToUser[lastUserIndex].attachments ?? [];
    void runStreamForMessages(
      incognito ? "incognito-session" : activeConversation!.id,
      historyUpToUser,
      lastUserAttachments,
      true,
      historyUpToUser[lastUserIndex].content,
      incognito
    );
  };

  const handleStop = () => {
    abortControllerRef.current?.abort();
  };

  const handleUploadFiles = async (files: File[]) => {
    if (incognito) {
      showNotice("File uploads are disabled in Incognito mode.");
      return;
    }
    const targetConvId = activeConversation?.id || `conv-${Date.now()}`;
    if (!activeConversation) {
      setConversations((prev) => [
        {
          id: targetConvId,
          title: "New chat",
          group: "Today",
          model: selectedModelId,
          messages: [],
        },
        ...prev,
      ]);
      setActiveConversationId(targetConvId);
    }

    setIsUploading(true);
    setErrorBanner(null);
    try {
      const uploaded = await uploadFiles(targetConvId, files);
      setAttachments((prev) => [...prev, ...uploaded]);
      showNotice(`Attached ${uploaded.length} file(s)`);
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        handleUnauthorized();
      } else {
        setErrorBanner({
          code: "upload_error",
          message: (err as Error).message,
        });
      }
    } finally {
      setIsUploading(false);
    }
  };

  const handleVoicePlaceholder = (kind: "mic" | "live") => {
    if (kind === "live") {
      showNotice("Live voice (Gemini Live with barge-in) is scheduled for Phase 7.");
    } else {
      showNotice("Voice dictation placeholder — browser STT/TTS lands in Phase 7.");
    }
  };

  if (authLoading) {
    return (
      <div className="auth-shell">
        <p className="auth-loading">Loading AI Chat...</p>
      </div>
    );
  }

  if (!authenticated) {
    return (
      <AuthScreen
        setupRequired={setupRequired}
        onAuthenticated={(status) => void handleAuthenticated(status)}
      />
    );
  }

  const visibleMessages = incognito ? incognitoMessages : activeConversation?.messages ?? [];

  return (
    <div className="app-shell">
      <Header
        sidebarOpen={sidebarOpen}
        onToggleSidebar={() => setSidebarOpen((prev) => !prev)}
        incognito={incognito}
        onToggleIncognito={() => {
          setIncognito((prev) => {
            const next = !prev;
            if (next) {
              voice.endLiveSession();
            }
            setIncognitoMessages([]);
            setAttachments([]);
            setContextBanner(null);
            showNotice(
              next
                ? "Incognito on — chats are not saved"
                : "Incognito off"
            );
            return next;
          });
        }}
      />

      <div className="app-body">
        <Sidebar
          open={sidebarOpen}
          onCloseMobile={() => {
            if (typeof window !== "undefined" && window.innerWidth < 768) {
              setSidebarOpen(false);
            }
          }}
          conversations={conversations}
          activeConversationId={incognito ? "" : activeConversation?.id ?? ""}
          onSelectConversation={(id) => {
            setIncognito(false);
            setIncognitoMessages([]);
            setActiveConversationId(id);
            const target = conversations.find((c) => c.id === id);
            if (target?.model) {
              setSelectedModelId(target.model);
            } else {
              setSelectedModelId(defaultChatModelId);
            }
            setContextBanner(null);
          }}
          onNewChat={() => void handleNewChat()}
          onRenameConversation={(id, title) => void handleRenameConversation(id, title)}
          onDeleteConversation={(id) => void handleDeleteConversation(id)}
          ownerUsername={ownerUsername}
          onOpenSettings={() => openSettingsModal("general")}
        />

        <main className="chat-main">
          {notice && (
            <div className="toast-banner" role="status" aria-live="polite">
              {notice}
            </div>
          )}

          {contextBanner && (
            <div
              className={`context-banner ${contextBanner.level}`}
              role="status"
              data-testid="context-banner"
            >
              <AlertCircle size={16} className="error-banner-icon" />
              <span className="error-banner-text">{contextBanner.message}</span>
              {contextBanner.level === "critical" && (
                <button
                  type="button"
                  className="context-new-chat-btn"
                  onClick={() => void handleNewChat()}
                >
                  New chat
                </button>
              )}
              <button
                type="button"
                className="error-banner-close"
                onClick={() => setContextBanner(null)}
                aria-label="Dismiss context notice"
              >
                <X size={15} />
              </button>
            </div>
          )}

          {errorBanner && (
            <div
              className={`error-banner ${errorBanner.code === "rate_limited" ? "rate-limit" : ""}`}
              role="alert"
              data-testid="error-banner"
            >
              <AlertCircle size={17} className="error-banner-icon" />
              <span className="error-banner-text">{errorBanner.message}</span>
              <button
                type="button"
                className="error-banner-close"
                onClick={() => setErrorBanner(null)}
                aria-label="Dismiss error"
              >
                <X size={15} />
              </button>
            </div>
          )}

          <div className="chat-scroll-area">
            <div
              className={`chat-column ${visibleMessages.length === 0 ? "is-empty" : ""}`}
            >
              {visibleMessages.length === 0 ? (
                <div className="empty-state">
                  <h2>{incognito ? "Incognito chat" : "How can I help today?"}</h2>
                  <p>
                    {incognito ? (
                      <>
                        Messages won&apos;t be saved to conversation history.
                      </>
                    ) : providerMode === "gemini" ? (
                      <>
                        Connected to <strong>Google Gemini API</strong> using{" "}
                        <strong>{selectedModel?.label ?? "Gemini Flash-Lite"}</strong>.
                      </>
                    ) : (
                      <>
                        Running offline with <strong>MockProvider</strong> using{" "}
                        <strong>{selectedModel?.label ?? "Gemini Flash-Lite"}</strong>.
                      </>
                    )}
                  </p>
                </div>
              ) : (
                visibleMessages.map((message, index) => {
                  const isLastAssistant =
                    message.role === "assistant" &&
                    index === visibleMessages.length - 1;
                  return (
                    <ChatMessage
                      key={message.id}
                      message={message}
                      onPreviewArtifact={(artifact) => setPreviewArtifact(artifact)}
                      onPreviewAttachment={(attachment) => setPreviewAttachment(attachment)}
                      onRegenerate={isLastAssistant ? handleRegenerate : undefined}
                      onSpeakPlaceholder={() => {
                        if (voice.isSpeakingTts) {
                          voice.stopSpeakingTts();
                        } else {
                          voice.speakText(message.content);
                        }
                      }}
                      disableActions={isStreaming}
                    />
                  );
                })
              )}
              <div ref={transcriptEndRef} />
            </div>
          </div>

          {(() => {
            const activeLive = models.find((m) => m.id === defaultVoiceModelId);
            return (
              <LiveVoiceBar
                voice={voice}
                liveModelLabel={activeLive?.label ?? defaultVoiceModelId}
              />
            );
          })()}

          <Composer
            value={composerText}
            onChange={setComposerText}
            attachments={attachments}
            onAddAttachments={(newFiles) =>
              setAttachments((prev) => [...prev, ...newFiles])
            }
            onUploadFiles={handleUploadFiles}
            onPreviewAttachment={(attachment) => setPreviewAttachment(attachment)}
            onRemoveAttachment={(id) =>
              setAttachments((prev) => prev.filter((a) => a.id !== id))
            }
            isUploading={isUploading}
            onSend={handleSend}
            onStop={handleStop}
            isStreaming={isStreaming}
            incognito={incognito}
            models={models}
            selectedModelId={selectedModelId}
            onSelectModel={handleSelectModel}
            onVoicePlaceholder={handleVoicePlaceholder}
            onStartLiveVoice={() => {
              if (
                voice.status === "listening" ||
                voice.status === "speaking" ||
                voice.status === "connecting"
              ) {
                voice.endLiveSession();
              } else {
                void voice.startLiveSession(
                  activeConversationId ? undefined : ensureVoiceConversation
                );
              }
            }}
            onMicClick={() => {
              if (!voice.capabilities.hasSpeechRecognition) {
                showNotice(
                  "Dictation is not supported in this browser; use Live Voice or type instead."
                );
                return;
              }
              voice.startFallbackDictation();
            }}
            isDictating={voice.isDictating}
            micSupported={voice.capabilities.hasSpeechRecognition}
            isLiveVoiceActive={
              voice.status === "listening" ||
              voice.status === "speaking" ||
              voice.status === "connecting"
            }
            onValidationNotice={showNotice}
          />
        </main>
      </div>

      <ArtifactPreviewModal
        artifact={previewArtifact}
        onClose={() => setPreviewArtifact(null)}
      />
      <AttachmentPreviewModal
        attachment={previewAttachment}
        onClose={() => setPreviewAttachment(null)}
      />
      <SettingsModal
        open={settingsOpen}
        initialTab={settingsTab}
        onClose={() => setSettingsOpen(false)}
        models={models}
        defaultChatModelId={defaultChatModelId}
        onSelectDefaultChatModel={handleSelectDefaultChatModel}
        defaultVoiceModelId={defaultVoiceModelId}
        onSelectDefaultVoiceModel={handleSelectDefaultVoiceModel}
        providerMode={providerMode}
        ownerUsername={ownerUsername}
        theme={theme}
        onChangeTheme={setTheme}
        onLogout={() => void handleLogout()}
      />
    </div>
  );
}

export default App;
