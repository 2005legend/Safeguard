import { authHeaders } from "../api/adaptixClient";
import React, { useState } from "react";

export type FeedbackValue = "helpful" | "too_complex" | "too_basic" | "wrong";

export interface FeedbackChipsProps {
  sessionId?: string;
  turnId?: string;
  messageId?: string;
  endpoint?: string;
  onRecorded?: (result: {
    feedback: string;
    level: string;
    response_strategy: string;
  }) => void;
}

const CHIPS: Array<{ value: FeedbackValue; label: string; hint: string }> = [
  { value: "helpful", label: "👍 Helpful", hint: "Keep this style" },
  { value: "too_complex", label: "🧩 Too complex", hint: "Simplify next reply" },
  { value: "too_basic", label: "⚡ Too basic", hint: "Be more concise" },
  { value: "wrong", label: "❌ Wrong", hint: "Ask before acting" },
];

export const FeedbackChips: React.FC<FeedbackChipsProps> = ({
  sessionId = "default",
  turnId,
  messageId,
  endpoint = "/feedback",
  onRecorded,
}) => {
  const [selected, setSelected] = useState<FeedbackValue | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const send = async (value: FeedbackValue) => {
    setBusy(true);
    setError(null);
    try {
      const res = await fetch(endpoint, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...authHeaders(),
        },
        body: JSON.stringify({
          session_id: sessionId,
          feedback: value,
          turn_id: turnId,
          message_id: messageId,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || `Feedback failed (${res.status})`);
      }
      setSelected(value);
      onRecorded?.(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Feedback failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="feedback-chips" aria-label="Rate this response">
      <span className="feedback-label">Was this useful?</span>
      {CHIPS.map((chip) => (
        <button
          key={chip.value}
          type="button"
          title={chip.hint}
          className={`feedback-chip ${selected === chip.value ? "selected" : ""}`}
          disabled={busy}
          aria-pressed={selected === chip.value}
          onClick={() => void send(chip.value)}
        >
          {chip.label}
        </button>
      ))}
      {selected && (
        <span className="feedback-thanks" role="status">
          Thanks — persona updated
        </span>
      )}
      {error && (
        <span className="feedback-error" role="alert">
          {error}
        </span>
      )}
    </div>
  );
};
