import { authHeaders } from "../api/adaptixClient";
import React, { useState } from "react";
import { IntentDiffCard, IntentDiffData } from "./IntentDiffCard";
import { PreflightBadge, PreflightData } from "./PreflightBadge";

export interface ConfirmationCardProps {
  confirmationId: string;
  sessionId?: string;
  toolName: string;
  argumentsData: Record<string, unknown>;
  message: string;
  decisionType?: "confirm" | "authorize" | string;
  endpoint?: string;
  preflight?: PreflightData | null;
  intentDiff?: IntentDiffData | null;
  onResolved?: (outcome: {
    status: string;
    executed: boolean;
    message: string;
    result?: unknown;
  }) => void;
  onDismissed?: () => void;
}

export const ConfirmationCard: React.FC<ConfirmationCardProps> = ({
  confirmationId,
  sessionId = "default",
  toolName,
  argumentsData,
  message,
  decisionType = "confirm",
  endpoint = "/confirm",
  preflight,
  intentDiff,
  onResolved,
  onDismissed,
}) => {
  const [processing, setProcessing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [authPhrase, setAuthPhrase] = useState("");

  const submitDecision = async (decision: "approve" | "reject") => {
    setProcessing(true);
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
          confirmation_id: confirmationId,
          action_id: confirmationId,
          decision,
          auth_phrase: authPhrase || undefined,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || "Confirmation request failed");
      }
      onResolved?.(data);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to process confirmation"
      );
    } finally {
      setProcessing(false);
    }
  };

  return (
    <div className="confirmation-card" role="region" aria-label="Action Confirmation">
      <div className="confirmation-header">
        <span className="confirmation-badge">
          {decisionType.toUpperCase()} REQUIRED
        </span>
        <strong>{toolName}</strong>
        <button
          type="button"
          className="adx-icon-btn"
          onClick={() => onDismissed?.()}
          aria-label="Dismiss"
          title="Dismiss"
        >
          ✕
        </button>
      </div>
      <p className="confirmation-message">{message}</p>
      {preflight && <PreflightBadge preflight={preflight} />}
      {intentDiff && <IntentDiffCard diff={intentDiff} />}
      <pre className="confirmation-args">
        {JSON.stringify(argumentsData, null, 2)}
      </pre>
      {decisionType === "authorize" && (
        <input
          type="text"
          value={authPhrase}
          onChange={(e) => setAuthPhrase(e.target.value)}
          placeholder="Enter authorization phrase or PIN (e.g. confirm)"
          className="auth-phrase-input"
          disabled={processing}
        />
      )}
      {error && (
        <p role="alert" className="confirmation-error">
          {error}
        </p>
      )}
      <div className="confirmation-actions">
        <button
          type="button"
          disabled={processing}
          onClick={() => void submitDecision("approve")}
          className="btn-approve"
        >
          {processing ? "Processing..." : "Approve"}
        </button>
        <button
          type="button"
          disabled={processing}
          onClick={() => void submitDecision("reject")}
          className="btn-reject"
        >
          Reject
        </button>
      </div>
    </div>
  );
};
