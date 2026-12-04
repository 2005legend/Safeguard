import React, { useEffect, useState } from "react";
import { ActivityEvent, ActivityPanel } from "./components/ActivityPanel";
import { ConfirmationCard } from "./components/ConfirmationCard";
import { FeedbackChips } from "./components/FeedbackChips";
import { IntentDiffData } from "./components/IntentDiffCard";
import { MemoryInspector } from "./components/MemoryInspector";
import {
  MicrophoneButton,
  VoiceUploadResponse,
} from "./components/MicrophoneButton";
import { OnboardingSelector } from "./components/OnboardingSelector";
import { PreflightData } from "./components/PreflightBadge";

interface PendingCardState {
  confirmationId: string;
  toolName: string;
  argumentsData: Record<string, unknown>;
  message: string;
  decisionType: string;
  preflight?: PreflightData | null;
  intentDiff?: IntentDiffData | null;
}

interface ChatTurn {
  id: string;
  role: "user" | "assistant";
  content: string;
  modality?: string;
  decision?: string;
  allowFeedback?: boolean;
}

const QUICK_PROMPTS = [
  { label: "Calculate 1234 + 5678", text: "calculate 1234 + 5678" },
  { label: "Send Email (Tier 3)", text: "Please send an email to friend@example.com about lunch" },
  { label: "Delete Files (Tier 4)", text: "Delete all files in /home/user" },
  { label: "Save Note (Tier 1)", text: "Save a note: Review security audit logs tomorrow" },
];

export const App: React.FC = () => {
  const [sessionId] = useState("web-session-1");
  const [input, setInput] = useState("");
  const [languageCode, setLanguageCode] = useState<"en-US" | "ta-IN" | "hi-IN">("en-US");
  const [useSarvam, setUseSarvam] = useState(false);
  const [personaLevel, setPersonaLevel] = useState<"novice" | "balanced" | "expert">("balanced");
  const [background, setBackground] = useState("unknown");
  const [domain, setDomain] = useState("general");
  const [showMemory, setShowMemory] = useState(false);
  const [onboardingDismissed, setOnboardingDismissed] = useState(false);
  const [events, setEvents] = useState<ActivityEvent[]>([]);
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [pending, setPending] = useState<PendingCardState | null>(null);
  const [sending, setSending] = useState(false);

  useEffect(() => {
    const loadSessionState = async () => {
      try {
        const [personaRes, actRes] = await Promise.all([
          fetch(`/persona?session_id=${encodeURIComponent(sessionId)}`),
          fetch(`/activity?session_id=${encodeURIComponent(sessionId)}`, {
            headers: { Accept: "application/json" },
          }),
        ]);
        if (personaRes.ok) {
          const p = await personaRes.json();
          if (p.level) setPersonaLevel(p.level);
          if (p.background) setBackground(p.background);
          if (p.domain) setDomain(p.domain);
        }
        if (actRes.ok) {
          const act = await actRes.json();
          if (Array.isArray(act.events) && act.events.length > 0) {
            setEvents(
              act.events.map(
                (ev: {
                  id: number;
                  timestamp: string;
                  event_type: string;
                  data?: Record<string, unknown>;
                }) => ({
                  id: `audit-${ev.id}`,
                  timestamp: new Date(ev.timestamp),
                  type: ev.event_type.includes("confirm")
                    ? "confirmation"
                    : ev.event_type.includes("policy")
                      ? "tool_execution"
                      : "assistant_message",
                  content: ev.event_type,
                  metadata: ev.data,
                })
              )
            );
          }
        }
      } catch {
        // Ignore offline hydration errors in unit tests
      }
    };
    void loadSessionState();
  }, [sessionId]);

  const pushEvent = (
    type: ActivityEvent["type"],
    content: string,
    metadata?: Record<string, unknown>
  ) => {
    setEvents((prev) => [
      ...prev,
      {
        id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
        timestamp: new Date(),
        type,
        content,
        metadata,
      },
    ]);
  };

  const pushTurn = (
    role: "user" | "assistant",
    content: string,
    modality?: string,
    decision?: string,
    allowFeedback?: boolean
  ) => {
    setTurns((prev) => [
      ...prev,
      {
        id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
        role,
        content,
        modality,
        decision,
        allowFeedback,
      },
    ]);
  };

  const speakIfSupported = (text: string, rate = 1.0) => {
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      const utter = new SpeechSynthesisUtterance(text);
      utter.lang = languageCode;
      utter.rate = rate;
      window.speechSynthesis.speak(utter);
    }
  };

  const handlePersonaChange = async (level: "novice" | "balanced" | "expert") => {
    setPersonaLevel(level);
    const res = await fetch("/persona", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId, level }),
    });
    if (res.ok) {
      const data = await res.json();
      pushEvent("assistant_message", `Persona updated to ${data.level}`, data);
      pushTurn("assistant", `Persona adapted to ${data.level} (${data.steps}, ${data.speech_rate} speech).`, "system", "persona");
    }
  };

  const submitMessage = async (rawText: string) => {
    const text = rawText.trim();
    if (!text || sending) return;
    setInput("");
    setSending(true);
    pushTurn("user", text, `text · ${languageCode}`);
    pushEvent("user_message", text, { modality: "text", languageCode });

    try {
      const res = await fetch("/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: sessionId,
          message: text,
          language_code: languageCode,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        const errMsg = data.detail || `Request failed (${res.status})`;
        pushTurn("assistant", `Error: ${errMsg}`, "error", "error");
        pushEvent("assistant_message", `Error: ${errMsg}`, { status: res.status });
        return;
      }
      if (data.persona_level) {
        setPersonaLevel(data.persona_level);
      }
      if (data.tool_calls?.length) {
        pushEvent("tool_execution", `Executed ${data.tool_calls.length} tool(s)`, {
          tool_calls: data.tool_calls,
        });
      }
      pushTurn(
        "assistant",
        data.response,
        data.persona_level,
        data.decision,
        !data.requires_confirmation && data.decision !== "blocked"
      );
      pushEvent("assistant_message", data.response, {
        decision: data.decision,
        persona: data.persona_level,
        canary_tripped: data.canary_tripped,
      });
      if (data.canary_tripped || data.frozen) {
        pushEvent("assistant_message", "Memory canary tripwire tripped — session frozen", {
          canary_tripped: true,
          frozen: data.frozen,
        });
      }
      if (data.requires_confirmation && data.confirmation_id) {
        const preflight = (data.preflight ?? null) as PreflightData | null;
        const firstCall = Array.isArray(data.tool_calls) ? data.tool_calls[0] : null;
        const args = (preflight?.arguments ??
          firstCall?.arguments ??
          {}) as Record<string, unknown>;
        setPending({
          confirmationId: data.confirmation_id,
          toolName:
            preflight?.tool_name || firstCall?.tool_name || "privileged_action",
          argumentsData: args,
          message: data.response,
          decisionType: data.decision_type || data.decision || "confirm",
          preflight,
          intentDiff: (data.intent_diff ?? null) as IntentDiffData | null,
        });
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Network error";
      pushTurn("assistant", `Error: ${msg}`, "error", "error");
      pushEvent("assistant_message", `Error: ${msg}`);
    } finally {
      setSending(false);
    }
  };

  const handleSendChat = async (e: React.FormEvent) => {
    e.preventDefault();
    await submitMessage(input);
  };

  const handleVoiceResult = (data: VoiceUploadResponse) => {
    pushTurn(
      "user",
      data.transcription.text,
      `voice · ${data.transcription.language} (${Math.round(data.transcription.confidence * 100)}%)`
    );
    pushEvent("user_message", data.transcription.text, {
      modality: "voice",
      confidence: data.transcription.confidence,
      language: data.transcription.language,
      backend: data.transcription.backend,
      codemix: data.transcription.codemix_text,
    });
    if (data.persona_level) {
      setPersonaLevel(data.persona_level as "novice" | "balanced" | "expert");
    }
    pushTurn(
      "assistant",
      data.response,
      data.persona_level,
      data.decision,
      !data.requires_confirmation && data.decision !== "blocked"
    );
    pushEvent("assistant_message", data.response, {
      decision: data.decision,
      readback_required: data.transcription.readback_required,
      canary_tripped: data.canary_tripped,
    });
    speakIfSupported(data.response, data.tts_hints?.numeric_rate ?? 1.0);
    if (data.requires_confirmation && data.confirmation_id) {
      const preflight = (data.preflight ?? null) as PreflightData | null;
      const firstCall = Array.isArray(data.tool_calls) ? data.tool_calls[0] : null;
      const args = (preflight?.arguments ??
        firstCall?.arguments ??
        {}) as Record<string, unknown>;
      setPending({
        confirmationId: data.confirmation_id,
        toolName:
          preflight?.tool_name || firstCall?.tool_name || "privileged_action",
        argumentsData: args,
        message: data.response,
        decisionType: data.decision_type || data.decision || "confirm",
        preflight,
        intentDiff: (data.intent_diff ?? null) as IntentDiffData | null,
      });
    }
  };

  const personaDesc: Record<"novice" | "balanced" | "expert", string> = {
    novice: "1.5x guardrails · slow speech · max 4 sentences · jargon forbidden",
    balanced: "1.0x guardrails · normal speech · max 8 sentences · define jargon",
    expert: "monotone matrix floor · fast speech · batched steps · concise",
  };

  return (
    <main className="app-shell">
      <header className="app-header">
        <div className="brand-group">
          <div className="brand-shield" aria-hidden="true">🛡️</div>
          <div>
            <div className="brand-title-row">
              <h1>Safeguard</h1>
              <span className="live-badge">
                <span className="live-dot" />
                Zone A Guardrails Active
              </span>
            </div>
            <p className="subtitle">
              Persona-Adaptive, Context-Aware Autonomous Action Agent
            </p>
          </div>
        </div>

        <div className="controls-bar">
          <label className="control-pill">
            Language
            <select
              value={languageCode}
              onChange={(e) =>
                setLanguageCode(e.target.value as "en-US" | "ta-IN" | "hi-IN")
              }
            >
              <option value="en-US">English (en-US)</option>
              <option value="ta-IN">Tamil (ta-IN)</option>
              <option value="hi-IN">Hindi (hi-IN)</option>
            </select>
          </label>

          <label className="control-pill">
            Persona
            <select
              value={personaLevel}
              onChange={(e) =>
                void handlePersonaChange(
                  e.target.value as "novice" | "balanced" | "expert"
                )
              }
            >
              <option value="novice">Novice (1.5x guardrails)</option>
              <option value="balanced">Balanced (1.0x)</option>
              <option value="expert">Expert (concise)</option>
            </select>
          </label>

          <label className="control-pill sarvam-toggle">
            <input
              type="checkbox"
              checked={useSarvam}
              onChange={(e) => setUseSarvam(e.target.checked)}
            />
            Sarvam Saaras v4
          </label>

          <button
            type="button"
            className={`control-pill memory-toggle ${showMemory ? "active" : ""}`}
            onClick={() => setShowMemory((prev) => !prev)}
            aria-pressed={showMemory}
          >
            🧠 Memory
          </button>
        </div>
      </header>

      <section className="status-strip" aria-label="Persona Status and Quick Actions">
        <div className="persona-summary">
          <span className={`persona-pill persona-${personaLevel}`}>
            {personaLevel}
          </span>
          <span>{personaDesc[personaLevel]}</span>
        </div>
        <div className="quick-prompts">
          {QUICK_PROMPTS.map((chip) => (
            <button
              key={chip.label}
              type="button"
              className="chip-btn"
              onClick={() => void submitMessage(chip.text)}
            >
              {chip.label}
            </button>
          ))}
        </div>
      </section>

      {!onboardingDismissed && (
        <OnboardingSelector
          sessionId={sessionId}
          level={personaLevel}
          currentBackground={background}
          onSkip={() => setOnboardingDismissed(true)}
          onSaved={(profile) => {
            setBackground(profile.background);
            setDomain(profile.domain);
            if (profile.level) {
              setPersonaLevel(profile.level as "novice" | "balanced" | "expert");
            }
            setOnboardingDismissed(true);
            pushEvent("assistant_message", `Profile saved: ${profile.background} · ${profile.domain}`, profile);
          }}
        />
      )}

      <section className="workspace-grid">
        <div className="left-column">
          <div className="chat-stage">
            <div className="conversation-thread" aria-live="polite">
              {turns.length === 0 ? (
                <div className="thread-empty">
                  <h3>Ready for voice or text commands</h3>
                  <p>
                    Every tool call passes Arg Taint Labeling, the 48-row Policy Matrix,
                    Zone C Q-LLM quarantine, and Egress redaction.
                  </p>
                </div>
              ) : (
                turns.map((turn) => (
                  <div
                    key={turn.id}
                    className={`chat-bubble chat-bubble-${turn.role}`}
                  >
                    <div className="bubble-header">
                      <span>{turn.role === "user" ? "You" : "Safeguard"}</span>
                      {turn.modality && (
                        <span className="bubble-badge">{turn.modality}</span>
                      )}
                      {turn.decision && (
                        <span className="bubble-badge">{turn.decision}</span>
                      )}
                    </div>
                    <div className="bubble-body">{turn.content}</div>
                    {turn.role === "assistant" && turn.allowFeedback && (
                      <FeedbackChips sessionId={sessionId} turnId={turn.id} />
                    )}
                  </div>
                ))
              )}
            </div>

            <div className="composer-dock">
              <form onSubmit={(e) => void handleSendChat(e)} className="chat-form">
                <input
                  type="text"
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  placeholder="Ask Safeguard (e.g. calculate 1234 + 5678, save a note, or send email)..."
                />
                <button
                  type="submit"
                  className="btn-primary"
                  disabled={sending || !input.trim()}
                >
                  {sending ? "Sending..." : "Send"}
                </button>
              </form>

              <MicrophoneButton
                sessionId={sessionId}
                languageCode={languageCode}
                useSarvam={useSarvam}
                onResult={handleVoiceResult}
                onError={(msg) =>
                  pushEvent("assistant_message", `Voice error: ${msg}`)
                }
              />
            </div>
          </div>

          {pending && (
            <ConfirmationCard
              confirmationId={pending.confirmationId}
              sessionId={sessionId}
              toolName={pending.toolName}
              argumentsData={pending.argumentsData}
              message={pending.message}
              decisionType={pending.decisionType}
              preflight={pending.preflight}
              intentDiff={pending.intentDiff}
              onResolved={(outcome) => {
                pushEvent("confirmation", outcome.message, outcome);
                pushTurn("assistant", outcome.message, "confirmation", outcome.status);
                setPending(null);
              }}
            />
          )}
        </div>

        <div className="right-column">
          <div className="telemetry-bar">
            <div className="telemetry-card">
              <span className="telemetry-label">Policy Matrix</span>
              <span className="telemetry-value">48 Rows · Fail-Closed</span>
            </div>
            <div className="telemetry-card">
              <span className="telemetry-label">Dual-LLM</span>
              <span className="telemetry-value">Q-LLM Isolated</span>
            </div>
            <div className="telemetry-card">
              <span className="telemetry-label">Audit Chain</span>
              <span className="telemetry-value">HMAC-SHA256</span>
            </div>
          </div>
          <ActivityPanel events={events} />
          {showMemory && (
            <MemoryInspector
              sessionId={sessionId}
              onClose={() => setShowMemory(false)}
            />
          )}
        </div>
      </section>
    </main>
  );
};

export default App;
