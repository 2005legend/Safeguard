import { authHeaders } from "../api/adaptixClient";
import React, { useState } from "react";

export type BackgroundOption =
  | "student"
  | "non_technical"
  | "developer"
  | "researcher"
  | "business";

export interface OnboardingSelectorProps {
  sessionId?: string;
  level?: "novice" | "balanced" | "expert";
  currentBackground?: string;
  onSaved?: (profile: {
    background: string;
    domain: string;
    level: string;
    preferred_language: string;
  }) => void;
  onSkip?: () => void;
}

const BACKGROUNDS: Array<{ value: BackgroundOption; label: string; hint: string }> = [
  { value: "student", label: "Student", hint: "Learning as I go" },
  { value: "non_technical", label: "Non-technical", hint: "Plain language please" },
  { value: "developer", label: "Developer", hint: "Technical detail is fine" },
  { value: "researcher", label: "Researcher", hint: "Precise and cited" },
  { value: "business", label: "Business", hint: "Outcomes and risk" },
];

const DOMAINS = [
  "general",
  "finance",
  "healthcare",
  "education",
  "engineering",
  "legal",
];

export const OnboardingSelector: React.FC<OnboardingSelectorProps> = ({
  sessionId = "default",
  level = "balanced",
  currentBackground = "unknown",
  onSaved,
  onSkip,
}) => {
  const [background, setBackground] = useState<BackgroundOption>("student");
  const [domain, setDomain] = useState("general");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await fetch("/persona", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: sessionId,
          level,
          background,
          domain,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || `Profile save failed (${res.status})`);
      }
      onSaved?.(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Profile save failed");
    } finally {
      setBusy(false);
    }
  };

  if (currentBackground && currentBackground !== "unknown") {
    return null;
  }

  return (
    <section className="onboarding-card" aria-label="Tell Safeguard about yourself">
      <div className="onboarding-header">
        <h3>Personalize your guardrails</h3>
        <p>
          Optional. Safeguard uses this to choose explanations and caution levels —
          it never weakens security decisions.
        </p>
      </div>
      <div className="onboarding-backgrounds">
        {BACKGROUNDS.map((item) => (
          <button
            key={item.value}
            type="button"
            className={`onboarding-option ${
              background === item.value ? "selected" : ""
            }`}
            aria-pressed={background === item.value}
            onClick={() => setBackground(item.value)}
          >
            <strong>{item.label}</strong>
            <span>{item.hint}</span>
          </button>
        ))}
      </div>
      <div className="onboarding-footer">
        <label className="onboarding-domain">
          Main domain
          <select value={domain} onChange={(e) => setDomain(e.target.value)}>
            {DOMAINS.map((item) => (
              <option key={item} value={item}>
                {item}
              </option>
            ))}
          </select>
        </label>
        <div className="onboarding-actions">
          {onSkip && (
            <button type="button" className="btn-ghost" onClick={onSkip} disabled={busy}>
              Skip
            </button>
          )}
          <button type="button" className="btn-primary" onClick={() => void save()} disabled={busy}>
            {busy ? "Saving…" : "Save profile"}
          </button>
        </div>
      </div>
      {error && (
        <p role="alert" className="onboarding-error">
          {error}
        </p>
      )}
    </section>
  );
};
