import React, { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  ArrowRight,
  Brain,
  CheckCircle2,
  Circle,
  Code2,
  Compass,
  HelpCircle,
  Lightbulb,
  LogOut,
  Menu,
  MessageSquare,
  Mic,
  Paperclip,
  PanelRight,
  Plus,
  Search,
  SendHorizonal,
  Settings,
  Sparkles,
  Trash2,
  User,
  X,
} from "lucide-react";
import {
  sendAgentMessage,
  sendVoiceTranscript,
  syncPersonaProfile,
  type AgentChatResponse,
} from "../api/adaptixClient";
import { ConfirmationCard } from "../components/ConfirmationCard";
import { FeedbackChips } from "../components/FeedbackChips";
import type { IntentDiffData } from "../components/IntentDiffCard";
import { Logo } from "../components/Logo";
import { MemoryInspector } from "../components/MemoryInspector";
import type { PreflightData } from "../components/PreflightBadge";
import { TurnTrace } from "../components/TurnTrace";
import { VoiceOrb } from "../components/VoiceOrb";
import { Waveform } from "../components/Waveform";
import { useVoice } from "../hooks/useVoice";
import { useAdaptixStore } from "../store/useAdaptixStore";
import {
  extractProfileTags,
  getFirstName,
  getInitials,
  sanitizeLiveInput,
  sanitizeMultiline,
  sanitizeSingleLine,
} from "../utils/sanitize";

const SUGGESTION_CHIPS = [
  {
    label: "Plan my next project",
    icon: <Sparkles size={15} aria-hidden="true" />,
  },
  {
    label: "Explain a concept",
    icon: <Lightbulb size={15} aria-hidden="true" />,
  },
  {
    label: "Find resources",
    icon: <Compass size={15} aria-hidden="true" />,
  },
  {
    label: "Help with coding",
    icon: <Code2 size={15} aria-hidden="true" />,
  },
];

type TtsHints = {
  language_code?: string;
  numeric_rate?: number;
};

/** Speak a line with the browser voice. TTS is an enhancement, never a blocker. */
function speakText(text: string, hints?: TtsHints | null): void {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
  const clean = text.trim();
  if (!clean) return;
  try {
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(clean);
    utterance.lang = hints?.language_code || "en-US";
    utterance.rate =
      typeof hints?.numeric_rate === "number" ? hints.numeric_rate : 1;
    window.speechSynthesis.speak(utterance);
  } catch {
    // Ignore unsupported voices; the text reply is still on screen.
  }
}

/** Confirmation dicts read badly aloud, so speak the human summary instead. */
function speakReply(response: AgentChatResponse): void {
  const hints = (
    response as AgentChatResponse & { ttsHints?: TtsHints | null }
  ).ttsHints;
  const text =
    response.requiresConfirmation && response.preflight?.human_summary
      ? `${response.preflight.human_summary} Please approve or reject on screen.`
      : response.reply;
  speakText(text, hints);
}

export const DashboardPage: React.FC = () => {
  const navigate = useNavigate();
  const user = useAdaptixStore((s) => s.user);
  const onboarding = useAdaptixStore((s) => s.onboarding);
  const chats = useAdaptixStore((s) => s.chats);
  const activeChatId = useAdaptixStore((s) => s.activeChatId);
  const agentActivitySteps = useAdaptixStore((s) => s.agentActivitySteps);
  const activityLog = useAdaptixStore((s) => s.activityLog);
  const isSending = useAdaptixStore((s) => s.isSending);

  const createNewChat = useAdaptixStore((s) => s.createNewChat);
  const selectChat = useAdaptixStore((s) => s.selectChat);
  const appendMessage = useAdaptixStore((s) => s.appendMessage);
  const clearActiveChat = useAdaptixStore((s) => s.clearActiveChat);
  const setIsSending = useAdaptixStore((s) => s.setIsSending);
  const setAgentActivitySteps = useAdaptixStore((s) => s.setAgentActivitySteps);
  const pushActivityLog = useAdaptixStore((s) => s.pushActivityLog);
  const setVoiceStatus = useAdaptixStore((s) => s.setVoiceStatus);
  const logout = useAdaptixStore((s) => s.logout);

  const [input, setInput] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [showAllChats, setShowAllChats] = useState(false);
  const [attachedFile, setAttachedFile] = useState<string | undefined>(undefined);
  const [voiceModeOpen, setVoiceModeOpen] = useState(false);
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [rightDrawerOpen, setRightDrawerOpen] = useState(false);
  const [modalView, setModalView] = useState<
    "activity" | "settings" | "help" | null
  >(null);
  const [chatError, setChatError] = useState<string | null>(null);
  const [pendingAction, setPendingAction] = useState<{
    confirmationId: string;
    toolName: string;
    argumentsData: Record<string, unknown>;
    message: string;
    decisionType: string;
    preflight?: PreflightData | null;
    intentDiff?: IntentDiffData | null;
  } | null>(null);
  const [memoryOpen, setMemoryOpen] = useState(false);
  const [safetyNotice, setSafetyNotice] = useState<string | null>(null);

  const inputRef = useRef<HTMLInputElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const lastVoiceTurnRef = useRef(false);

  const activeChat = useMemo(
    () => chats.find((c) => c.id === activeChatId) ?? chats[0],
    [chats, activeChatId]
  );

  // Backend session ids are namespaced per account so two users sharing the
  // same local chat ids (e.g. "chat-project-planning") never observe each
  // other's backend memory, persona or activity. Local chat ids stay UI-only.
  const backendSessionId = useMemo(() => {
    // Demo shared-brain mode: when VITE_SHARED_SESSION_ID is set, chat, mic
    // and persona all ride one backend session (e.g. "atlas-telegram") so the
    // web console mirrors the Telegram/VM pipeline in one unified feed.
    const shared = ((import.meta.env.VITE_SHARED_SESSION_ID as string | undefined) || "").trim();
    // Tests run with node env where import.meta.env merges from .env; the
    // shared override must not hijack the per-chat session contracts there.
    if (shared && import.meta.env.MODE !== "test") return shared;
    const scope = user?.email || "guest";
    const chatScope = activeChat?.id || "adaptix-web";
    return `${scope}::${chatScope}`;
  }, [user?.email, activeChat?.id]);

  const filteredChats = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    const list = q
      ? chats.filter((c) => c.title.toLowerCase().includes(q))
      : chats;
    return showAllChats ? list : list.slice(0, 4);
  }, [chats, searchQuery, showAllChats]);

  const profileTags = useMemo(
    () =>
      extractProfileTags(
        onboarding.professionalBackground,
        onboarding.others
      ),
    [onboarding.professionalBackground, onboarding.others]
  );

  const handleDispatchMessage = async (
    rawText: string,
    modality: "text" | "voice"
  ) => {
    const cleanText = sanitizeMultiline(rawText, 4000);
    if (!cleanText || isSending || !activeChat) return;

    const currentAttachment = attachedFile;
    setInput("");
    setAttachedFile(undefined);
    setChatError(null);
    setIsSending(true);
    setVoiceModeOpen(false);
    lastVoiceTurnRef.current = modality === "voice";

    appendMessage(activeChat.id, {
      role: "user",
      content: cleanText,
      modality,
      attachmentName: currentAttachment,
    });
    pushActivityLog("User request", `${modality.toUpperCase()}: ${cleanText}`);

    setAgentActivitySteps([
      { id: "understand", label: "Understanding your request", status: "active" },
      { id: "tools", label: "Accessing tools", status: "pending" },
      { id: "prepare", label: "Preparing response", status: "pending" },
    ]);

    try {
      window.setTimeout(() => {
        setAgentActivitySteps([
          { id: "understand", label: "Understanding your request", status: "done" },
          { id: "tools", label: "Accessing tools", status: "active" },
          { id: "prepare", label: "Preparing response", status: "pending" },
        ]);
      }, 180);

      const persona = {
        ageGroup: onboarding.ageGroup,
        education: onboarding.education,
        professionalBackground: onboarding.professionalBackground,
        others: onboarding.others,
      };

      let response: AgentChatResponse;
      if (modality === "voice") {
        // Voice goes through /voice so voice taint, readback, and the
        // bilingual intent diff are applied by the backend.
        response = await sendVoiceTranscript({
          sessionId: backendSessionId,
          transcript: cleanText,
          confidence: 0.85,
          languageCode: "en-US",
          sourceVerified: true,
        });
      } else {
        response = await sendAgentMessage({
          sessionId: backendSessionId,
          message: cleanText,
          modality,
          attachmentName: currentAttachment,
          languageCode: "en-US",
          persona,
        });
      }

      setAgentActivitySteps([
        { id: "understand", label: "Understanding your request", status: "done" },
        { id: "tools", label: "Accessing tools", status: "done" },
        { id: "prepare", label: "Preparing response", status: "done" },
      ]);

      appendMessage(activeChat.id, {
        role: "agent",
        content: response.reply,
        modality: "text",
        trace: {
          decision: response.decision,
          decisionType: response.decisionType,
          toolsUsed: response.toolsUsed,
          preflight: response.preflight ?? null,
        },
      });

      if (modality === "voice") {
        speakReply(response);
      }

      if (response.canaryTripped || response.frozen) {
        setSafetyNotice(
          "Memory canary tripwire tripped — this session is frozen and tool execution is blocked."
        );
        pushActivityLog(
          "Canary tripwire",
          "Outbound canary leak blocked; session frozen."
        );
      }

      if (response.requiresConfirmation && response.confirmationId) {
        const preflight = response.preflight;
        const firstCall = response.toolCalls[0];
        setPendingAction({
          confirmationId: response.confirmationId,
          toolName:
            preflight?.tool_name || firstCall?.tool_name || "privileged_action",
          argumentsData: (preflight?.arguments ??
            firstCall?.arguments ??
            {}) as Record<string, unknown>,
          message: response.reply,
          decisionType: response.decisionType || response.decision || "confirm",
          preflight,
          intentDiff: response.intentDiff,
        });
      }

      pushActivityLog(
        `Agent response (${response.source})`,
        response.adaptedSummary
      );
    } catch (err) {
      const msg =
        err instanceof Error ? err.message : "Failed to get response.";
      setChatError(msg);
      pushActivityLog("Request error", msg);
    } finally {
      setIsSending(false);
    }
  };

  const voice = useVoice({
    languageCode: "en-US",
    onFinalTranscript: (spoken) => {
      // Demo UX: speaking always dispatches. In Voice Mode the orb dispatches
      // on its own; with the composer mic, finish-of-speech auto-sends so the
      // answer lands in the same interface without a second click.
      void handleDispatchMessage(spoken, "voice");
    },
  });

  useEffect(() => {
    setVoiceStatus(voice.voiceState, voice.error, voice.transcript);
  }, [voice.voiceState, voice.error, voice.transcript, setVoiceStatus]);

  // Mirror the ADAPTIX onboarding profile into the backend persona engine so
  // replies are styled for the real session, not just the local store.
  useEffect(() => {
    void syncPersonaProfile({
      sessionId: backendSessionId,
      background: onboarding.professionalBackground,
      domain: onboarding.education,
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [backendSessionId]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setMobileSidebarOpen(false);
        setRightDrawerOpen(false);
        setModalView(null);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const displayName = user?.name || "User";
  const firstName = getFirstName(displayName);
  const initials = getInitials(displayName);

  const profileSubtitle =
    onboarding.education && onboarding.ageGroup
      ? `${onboarding.education} • ${onboarding.ageGroup}`
      : onboarding.education || onboarding.ageGroup || "Profile pending";

  const handleSuggestionClick = (label: string) => {
    setVoiceModeOpen(false);
    setInput(label);
    inputRef.current?.focus();
  };

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    e.target.value = "";
    setAttachedFile(sanitizeSingleLine(file.name, 120));
  };

  const handleFormSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    void handleDispatchMessage(input, "text");
  };

  return (
    <div className="adx-scene">
      <div className="adx-dash-wrap">
        <div
          className={`adx-drawer-backdrop ${
            mobileSidebarOpen || rightDrawerOpen
              ? "adx-drawer-backdrop--visible"
              : ""
          }`}
          onClick={() => {
            setMobileSidebarOpen(false);
            setRightDrawerOpen(false);
          }}
          aria-hidden="true"
        />

        <div className="adx-dash-shell">
          {/* LEFT SIDEBAR */}
          <aside
            className={`adx-sidebar ${mobileSidebarOpen ? "adx-sidebar--open" : ""}`}
            aria-label="Conversations and navigation"
          >
            <div className="adx-sidebar-head">
              <Logo size={26} />
              <button
                type="button"
                className="adx-drawer-toggle adx-drawer-toggle--left"
                aria-label="Close sidebar"
                onClick={() => setMobileSidebarOpen(false)}
              >
                <X size={18} />
              </button>
            </div>

            <button
              type="button"
              className="adx-btn-primary"
              onClick={() => {
                createNewChat();
                setVoiceModeOpen(false);
                setMobileSidebarOpen(false);
              }}
            >
              <Plus size={17} aria-hidden="true" />
              <span>New Chat</span>
            </button>

            <div className="adx-search-box">
              <Search size={15} className="adx-search-icon" aria-hidden="true" />
              <label htmlFor="chat-search" className="adx-sr-only">
                Search conversations
              </label>
              <input
                id="chat-search"
                type="search"
                placeholder="Search conversations..."
                value={searchQuery}
                onChange={(e) =>
                  setSearchQuery(sanitizeLiveInput(e.target.value, 60))
                }
              />
            </div>

            <div>
              <div className="adx-sidebar-section-label">Recent Chats</div>
              <div className="adx-chat-list" role="list">
                {filteredChats.map((chat) => {
                  const isActive = chat.id === activeChat?.id;
                  return (
                    <button
                      key={chat.id}
                      type="button"
                      role="listitem"
                      className={`adx-chat-item ${isActive ? "adx-chat-item--active" : ""}`}
                      aria-current={isActive ? "page" : undefined}
                      onClick={() => {
                        selectChat(chat.id);
                        setVoiceModeOpen(false);
                        setMobileSidebarOpen(false);
                      }}
                    >
                      <MessageSquare size={15} aria-hidden="true" />
                      <span className="adx-chat-item-title">{chat.title}</span>
                    </button>
                  );
                })}
              </div>
              <button
                type="button"
                className="adx-inline-link"
                onClick={() => setShowAllChats((v) => !v)}
              >
                <span>{showAllChats ? "Show less" : "See all"}</span>
                <ArrowRight size={14} aria-hidden="true" />
              </button>
            </div>

            <nav className="adx-sidebar-nav" aria-label="Account menu">
              <button
                type="button"
                className="adx-chat-item"
                onClick={() => navigate("/onboarding/2")}
              >
                <User size={16} aria-hidden="true" />
                <span>Profile</span>
              </button>
              <button
                type="button"
                className="adx-chat-item"
                onClick={() => setModalView("settings")}
              >
                <Settings size={16} aria-hidden="true" />
                <span>Settings</span>
              </button>
              <button
                type="button"
                className="adx-chat-item"
                onClick={() => setModalView("help")}
              >
                <HelpCircle size={16} aria-hidden="true" />
                <span>Help &amp; Support</span>
              </button>

              <div className="adx-user-card">
                <div className="adx-avatar-initials" aria-hidden="true">
                  {initials}
                </div>
                <div style={{ minWidth: 0, flex: 1 }}>
                  <div
                    style={{
                      fontSize: "13.5px",
                      fontWeight: 600,
                      overflow: "hidden",
                      textOverflow: "ellipsis",
                      whiteSpace: "nowrap",
                    }}
                  >
                    {displayName}
                  </div>
                  <div className="adx-online-meta">
                    <span className="adx-online-dot" aria-hidden="true" />
                    <span>Online</span>
                  </div>
                </div>
                <button
                  type="button"
                  className="adx-icon-btn"
                  aria-label="Sign out"
                  title="Sign out"
                  onClick={() => {
                    logout();
                    navigate("/login");
                  }}
                >
                  <LogOut size={16} aria-hidden="true" />
                </button>
              </div>
            </nav>
          </aside>

          {/* CENTER STAGE */}
          <main className="adx-center-stage">
            <header className="adx-center-topbar">
              <div className="adx-mobile-controls">
                <button
                  type="button"
                  className="adx-drawer-toggle adx-drawer-toggle--left"
                  aria-label="Open navigation menu"
                  onClick={() => setMobileSidebarOpen(true)}
                >
                  <Menu size={18} />
                </button>
                <button
                  type="button"
                  className="adx-drawer-toggle adx-drawer-toggle--right"
                  aria-label="Open profile and activity panel"
                  onClick={() => setRightDrawerOpen(true)}
                >
                  <PanelRight size={17} />
                  <span>Context</span>
                </button>
              </div>

              <div className="adx-agent-pill" role="status">
                <span className="adx-online-dot" aria-hidden="true" />
                <span>Agent Online</span>
              </div>
            </header>

            <div className="adx-center-scroll">
              {voiceModeOpen ? (
                <section
                  className="adx-voice-stage"
                  aria-label="Voice mode"
                  style={{ margin: "auto 0" }}
                >
                  <VoiceOrb
                    isListening={voice.isListening}
                    onClick={() => void voice.toggleListening()}
                    ariaLabel={
                      voice.isListening
                        ? "Stop voice mode listening"
                        : "Start voice mode listening"
                    }
                  />
                  <Waveform isListening={voice.isListening} />
                  <div aria-live="polite">
                    {voice.voiceState === "error" ? (
                      <p className="adx-error-text" role="alert">
                        {voice.error}
                      </p>
                    ) : (
                      <p className="adx-voice-status-title">
                        {voice.isListening ? "Listening..." : "Tap to speak"}
                      </p>
                    )}
                    <p className="adx-voice-status-sub">
                      Speak naturally to ADAPTIX, or type below at any time.
                    </p>
                  </div>
                  {voice.transcript && (
                    <div className="adx-voice-transcript-box">
                      &ldquo;{voice.transcript}&rdquo;
                    </div>
                  )}
                  <button
                    type="button"
                    className="adx-btn-secondary"
                    onClick={() => setVoiceModeOpen(false)}
                  >
                    Return to Chat View
                  </button>
                </section>
              ) : activeChat && activeChat.messages.length > 0 ? (
                <div className="adx-thread" aria-live="polite">
                  {activeChat.messages.map((msg) => (
                    <div
                      key={msg.id}
                      className={`adx-bubble ${
                        msg.role === "user"
                          ? "adx-bubble--user"
                          : "adx-bubble--agent"
                      }`}
                    >
                      <div className="adx-bubble-meta">
                        <span>{msg.role === "user" ? firstName : "ADAPTIX"}</span>
                        {msg.modality === "voice" && <span>· Voice</span>}
                        {msg.attachmentName && (
                          <span>· 📎 {msg.attachmentName}</span>
                        )}
                      </div>
                      <div>{msg.content}</div>
                      {msg.role === "agent" && (
                        <>
                          <TurnTrace
                            sessionId={backendSessionId}
                            trace={msg.trace}
                          />
                          <FeedbackChips
                            sessionId={backendSessionId}
                            turnId={msg.id}
                          />
                        </>
                      )}
                    </div>
                  ))}

                  {isSending && (
                    <div
                      className="adx-typing"
                      aria-label="ADAPTIX is preparing a response"
                    >
                      <span className="adx-typing-dot" />
                      <span className="adx-typing-dot" />
                      <span className="adx-typing-dot" />
                    </div>
                  )}
                </div>
              ) : (
                <section className="adx-hero-empty" aria-label="Welcome">
                  <Logo size={64} showWordmark={false} />
                  <h1 className="adx-hero-heading">Hello {firstName}!</h1>
                  <p className="adx-hero-subheading">
                    How can I help you today?
                  </p>
                  <div className="adx-suggestion-grid">
                    {SUGGESTION_CHIPS.map((chip) => (
                      <button
                        key={chip.label}
                        type="button"
                        className="adx-suggestion-chip"
                        onClick={() => handleSuggestionClick(chip.label)}
                      >
                        <span className="adx-suggestion-chip-icon">
                          {chip.icon}
                        </span>
                        <span>{chip.label}</span>
                      </button>
                    ))}
                  </div>
                </section>
              )}
            </div>

            {safetyNotice && (
              <div className="adx-info-banner adx-safety-banner" role="alert">
                {safetyNotice}
              </div>
            )}

            {pendingAction && (
              <div className="adx-confirmation-wrap">
                <ConfirmationCard
                  confirmationId={pendingAction.confirmationId}
                  sessionId={backendSessionId}
                  toolName={pendingAction.toolName}
                  argumentsData={pendingAction.argumentsData}
                  message={pendingAction.message}
                  decisionType={pendingAction.decisionType}
                  preflight={pendingAction.preflight}
                  intentDiff={pendingAction.intentDiff}
                  onResolved={(outcome) => {
                    pushActivityLog("Confirmation", outcome.message);
                    if (lastVoiceTurnRef.current) {
                      speakText(outcome.message);
                    }
                    appendMessage(activeChat?.id || "adaptix-web", {
                      role: "agent",
                      content: outcome.message,
                      modality: "text",
                    });
                    setPendingAction(null);
                  }}
                  onDismissed={() => setPendingAction(null)}
                />
              </div>
            )}

            <div className="adx-composer-area">
              {attachedFile && (
                <div
                  className="adx-info-banner"
                  style={{
                    display: "inline-flex",
                    alignItems: "center",
                    gap: "8px",
                    padding: "6px 12px",
                  }}
                >
                  <span>Attached: {attachedFile}</span>
                  <button
                    type="button"
                    className="adx-icon-btn"
                    style={{ minWidth: "32px", minHeight: "32px" }}
                    aria-label="Remove attached file"
                    onClick={() => setAttachedFile(undefined)}
                  >
                    <X size={14} />
                  </button>
                </div>
              )}

              {(chatError || (voice.voiceState === "error" && !voiceModeOpen)) && (
                <p className="adx-error-text" role="alert" aria-live="polite">
                  {chatError || voice.error}
                </p>
              )}

              <form className="adx-composer-pill" onSubmit={handleFormSubmit}>
                <input
                  ref={fileInputRef}
                  type="file"
                  className="adx-sr-only"
                  aria-label="Choose file to attach"
                  onChange={handleFileChange}
                />
                <button
                  type="button"
                  className="adx-icon-btn"
                  aria-label="Attach file"
                  onClick={() => fileInputRef.current?.click()}
                >
                  <Paperclip size={18} aria-hidden="true" />
                </button>

                <label htmlFor="chat-message-input" className="adx-sr-only">
                  Type your message
                </label>
                <input
                  id="chat-message-input"
                  ref={inputRef}
                  type="text"
                  className="adx-composer-input"
                  placeholder="Type your message..."
                  value={input}
                  onChange={(e) =>
                    setInput(sanitizeLiveInput(e.target.value, 4000))
                  }
                />

                <button
                  type="button"
                  className={`adx-mic-prominent ${
                    voice.isListening ? "adx-mic-prominent--listening" : ""
                  }`}
                  aria-pressed={voice.isListening}
                  aria-label={
                    voice.isListening
                      ? "Stop voice dictation"
                      : "Start voice dictation"
                  }
                  onClick={() => void voice.toggleListening()}
                >
                  <Mic size={19} aria-hidden="true" />
                </button>

                <button
                  type="submit"
                  className="adx-send-btn"
                  aria-label="Send message"
                  disabled={!input.trim() || isSending}
                >
                  <SendHorizonal size={18} aria-hidden="true" />
                </button>
              </form>

              <div className="adx-composer-actions">
                <button
                  type="button"
                  className="adx-action-link adx-action-link--voice"
                  aria-pressed={voiceModeOpen}
                  onClick={() => {
                    setVoiceModeOpen((v) => !v);
                    if (!voiceModeOpen && !voice.isListening) {
                      void voice.startListening();
                    }
                  }}
                >
                  <Mic size={15} aria-hidden="true" />
                  <span>Voice Mode</span>
                </button>
                <button
                  type="button"
                  className="adx-action-link"
                  onClick={() => fileInputRef.current?.click()}
                >
                  <Paperclip size={15} aria-hidden="true" />
                  <span>Attach File</span>
                </button>
                <button
                  type="button"
                  className="adx-action-link"
                  onClick={() => {
                    clearActiveChat();
                    setChatError(null);
                  }}
                >
                  <Trash2 size={15} aria-hidden="true" />
                  <span>Clear Chat</span>
                </button>
              </div>
            </div>
          </main>

          {/* RIGHT PANEL */}
          <aside
            className={`adx-right-panel ${rightDrawerOpen ? "adx-right-panel--open" : ""}`}
            aria-label="Profile, activity, and memory"
          >
            <div className="adx-panel-card">
              <div className="adx-panel-card-head">
                <h2>Your Profile</h2>
                <button
                  type="button"
                  className="adx-mini-pill-btn"
                  onClick={() => navigate("/onboarding/2")}
                >
                  Edit
                </button>
              </div>

              <div style={{ display: "flex", alignItems: "center", gap: "12px" }}>
                <div
                  className="adx-avatar-initials adx-avatar-initials--lg"
                  aria-hidden="true"
                >
                  {initials}
                </div>
                <div style={{ minWidth: 0 }}>
                  <div style={{ fontSize: "15px", fontWeight: 600 }}>
                    {displayName}
                  </div>
                  <div
                    style={{
                      fontSize: "12.5px",
                      color: "var(--adx-text-muted)",
                      marginTop: "2px",
                    }}
                  >
                    {profileSubtitle}
                  </div>
                </div>
              </div>

              <div className="adx-tag-row">
                {profileTags.map((tag) => (
                  <span key={tag} className="adx-tag-pill">
                    {tag}
                  </span>
                ))}
              </div>
            </div>

            <div className="adx-panel-card">
              <div className="adx-panel-card-head">
                <h2>Memory</h2>
                <button
                  type="button"
                  className="adx-mini-pill-btn"
                  aria-pressed={memoryOpen}
                  onClick={() => setMemoryOpen((v) => !v)}
                >
                  {memoryOpen ? "Hide" : "Inspect"}
                </button>
              </div>
              {memoryOpen ? (
                <MemoryInspector
                  sessionId={backendSessionId}
                  onClose={() => setMemoryOpen(false)}
                />
              ) : (
                <p
                  style={{
                    margin: 0,
                    fontSize: "12.5px",
                    lineHeight: 1.5,
                    color: "var(--adx-text-muted)",
                  }}
                >
                  See what Safeguard remembers, how confident it is, and forget
                  any fact.
                </p>
              )}
            </div>

            <div className="adx-panel-card">
              <div className="adx-panel-card-head">
                <h2>Agent Activity</h2>
                <button
                  type="button"
                  className="adx-inline-link"
                  style={{ minHeight: "34px", padding: "2px 4px", fontSize: "12.5px" }}
                  onClick={() => setModalView("activity")}
                >
                  <span>View All</span>
                  <ArrowRight size={13} aria-hidden="true" />
                </button>
              </div>

              <div className="adx-activity-steps">
                {agentActivitySteps.map((step) => (
                  <div
                    key={step.id}
                    className={`adx-activity-step ${
                      step.status === "done"
                        ? "adx-activity-step--done"
                        : step.status === "active"
                          ? "adx-activity-step--active"
                          : ""
                    }`}
                  >
                    {step.status === "done" ? (
                      <CheckCircle2
                        size={18}
                        color="#22c55e"
                        aria-hidden="true"
                      />
                    ) : step.status === "active" ? (
                      <CheckCircle2
                        size={18}
                        color="#9b7bff"
                        aria-hidden="true"
                      />
                    ) : (
                      <Circle
                        size={18}
                        color="rgba(167, 139, 250, 0.45)"
                        aria-hidden="true"
                      />
                    )}
                    <span>{step.label}</span>
                  </div>
                ))}
              </div>
            </div>

            <div className="adx-panel-card">
              <div style={{ display: "flex", alignItems: "flex-start", gap: "12px" }}>
                <span
                  className="adx-feature-icon"
                  style={{ width: "36px", height: "36px" }}
                  aria-hidden="true"
                >
                  <Brain size={18} />
                </span>
                <div>
                  <h2 style={{ margin: "0 0 6px", fontSize: "14.5px", fontWeight: 600 }}>
                    Memory &amp; Context
                  </h2>
                  <p
                    style={{
                      margin: 0,
                      fontSize: "13px",
                      lineHeight: 1.5,
                      color: "var(--adx-text-secondary)",
                    }}
                  >
                    Your preferences are saved for a more personalized
                    experience.
                  </p>
                </div>
              </div>
            </div>
          </aside>
        </div>
      </div>

      {modalView && (
        <div
          className="adx-modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-label={
            modalView === "activity"
              ? "Agent Activity Log"
              : modalView === "settings"
                ? "Settings"
                : "Help and Support"
          }
        >
          <div className="adx-glass adx-modal-card">
            <div className="adx-panel-card-head">
              <h2>
                {modalView === "activity"
                  ? "Agent Activity Log"
                  : modalView === "settings"
                    ? "Settings"
                    : "Help & Support"}
              </h2>
              <button
                type="button"
                className="adx-icon-btn"
                aria-label="Close modal"
                onClick={() => setModalView(null)}
              >
                <X size={18} />
              </button>
            </div>

            {modalView === "activity" && (
              <div
                style={{
                  display: "flex",
                  flexDirection: "column",
                  gap: "10px",
                  maxHeight: "320px",
                  overflowY: "auto",
                }}
              >
                {activityLog.map((item) => (
                  <div
                    key={item.id}
                    style={{
                      padding: "10px 12px",
                      borderRadius: "10px",
                      background: "rgba(30, 24, 70, 0.55)",
                      border: "1px solid rgba(167, 139, 250, 0.22)",
                    }}
                  >
                    <div style={{ fontSize: "13px", fontWeight: 600 }}>
                      {item.label}
                    </div>
                    <div
                      style={{
                        fontSize: "12.5px",
                        color: "var(--adx-text-secondary)",
                        marginTop: "3px",
                      }}
                    >
                      {item.detail}
                    </div>
                  </div>
                ))}
              </div>
            )}

            {modalView === "settings" && (
              <div style={{ display: "flex", flexDirection: "column", gap: "12px" }}>
                <p style={{ margin: 0, fontSize: "13.5px", color: "var(--adx-text-secondary)" }}>
                  Active ASR Adapter: <strong>{voice.adapterName}</strong>
                </p>
                <p style={{ margin: 0, fontSize: "13.5px", color: "var(--adx-text-secondary)" }}>
                  Signed in as <strong>{user?.email}</strong>
                </p>
                <button
                  type="button"
                  className="adx-btn-secondary"
                  onClick={() => {
                    setModalView(null);
                    navigate("/onboarding/2");
                  }}
                >
                  Update Onboarding Profile
                </button>
              </div>
            )}

            {modalView === "help" && (
              <p style={{ margin: 0, fontSize: "13.5px", lineHeight: 1.55, color: "var(--adx-text-secondary)" }}>
                Use <strong>Voice Mode</strong> or the mic icon to speak naturally,
                or type in the message bar. You can update your background and
                language preferences anytime from <strong>Your Profile → Edit</strong>.
              </p>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
