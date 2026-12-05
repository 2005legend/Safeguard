import React, { useCallback, useEffect, useState } from "react";
import { authHeaders } from "../api/adaptixClient";

export interface MemoryEntryMeta {
  key: string;
  value?: unknown;
  source: string;
  confidence: number;
  taint: string;
  sensitive: boolean;
  conflict: boolean;
  previous_value?: unknown;
  updated_at?: number | null;
  updated_at_iso?: string | null;
  expires_at?: number | null;
  expires_at_iso?: string | null;
  expired: boolean;
}

export interface MemoryInspectorProps {
  sessionId?: string;
  endpoint?: string;
  onClose?: () => void;
}

function confidenceTone(confidence: number): string {
  if (confidence >= 0.85) return "high";
  if (confidence >= 0.6) return "medium";
  return "low";
}

function relativeExpiry(expiresAt?: number | null): string {
  if (!expiresAt) return "No expiry";
  const deltaSeconds = expiresAt - Date.now() / 1000;
  if (deltaSeconds <= 0) return "Expired";
  if (deltaSeconds < 3600) return `${Math.ceil(deltaSeconds / 60)} min left`;
  if (deltaSeconds < 86400) return `${Math.ceil(deltaSeconds / 3600)} h left`;
  return `${Math.ceil(deltaSeconds / 86400)} d left`;
}

export const MemoryInspector: React.FC<MemoryInspectorProps> = ({
  sessionId = "default",
  endpoint = "/memory/entries",
  onClose,
}) => {
  const [entries, setEntries] = useState<MemoryEntryMeta[]>([]);
  const [conflicts, setConflicts] = useState<string[]>([]);
  const [expiringSoon, setExpiringSoon] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(
        `${endpoint}?session_id=${encodeURIComponent(sessionId)}`,
        { headers: { Accept: "application/json", ...authHeaders() } }
      );
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || `Memory load failed (${res.status})`);
      }
      setEntries(Array.isArray(data.entries) ? data.entries : []);
      setConflicts(Array.isArray(data.conflicts) ? data.conflicts : []);
      setExpiringSoon(Array.isArray(data.expiring_soon) ? data.expiring_soon : []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Memory load failed");
    } finally {
      setLoading(false);
    }
  }, [endpoint, sessionId]);

  useEffect(() => {
    // Defer the initial fetch so state updates happen outside the effect body
    // (avoids a synchronous cascading render) and cancel it on unmount.
    const timer = window.setTimeout(() => {
      void load();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  const forget = async (key: string) => {
    try {
      const res = await fetch(
        `/memory/${encodeURIComponent(key)}?session_id=${encodeURIComponent(sessionId)}`,
        { method: "DELETE" }
      );
      if (!res.ok && res.status !== 404) {
        throw new Error(`Delete failed (${res.status})`);
      }
      setEntries((prev) => prev.filter((entry) => entry.key !== key));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed");
    }
  };

  return (
    <aside className="memory-inspector" aria-label="Memory Inspector">
      <div className="memory-header">
        <div>
          <h3>Memory Inspector</h3>
          <p className="memory-subtitle">
            Encrypted facts Safeguard can use in this session
          </p>
        </div>
        <div className="memory-header-actions">
          <button type="button" className="memory-refresh" onClick={() => void load()}>
            Refresh
          </button>
          {onClose && (
            <button
              type="button"
              className="memory-close"
              aria-label="Close memory inspector"
              onClick={onClose}
            >
              ✕
            </button>
          )}
        </div>
      </div>

      {loading && <p className="memory-empty">Loading encrypted memory…</p>}
      {error && (
        <p role="alert" className="memory-error">
          {error}
        </p>
      )}
      {!loading && !error && entries.length === 0 && (
        <p className="memory-empty">No saved facts yet. Tell Safeguard something to remember.</p>
      )}

      <ul className="memory-list">
        {entries.map((entry) => (
          <li key={entry.key} className={`memory-card ${entry.conflict ? "conflict" : ""}`}>
            <div className="memory-card-top">
              <span className="memory-key">{entry.key}</span>
              <span className={`memory-confidence ${confidenceTone(entry.confidence)}`}>
                {Math.round(entry.confidence * 100)}% confident
              </span>
            </div>
            <div className="memory-value">{String(entry.value)}</div>
            <div className="memory-meta">
              <span>source: {entry.source}</span>
              <span>{relativeExpiry(entry.expires_at)}</span>
              <span className={entry.sensitive ? "memory-sensitive" : ""}>
                {entry.taint}
              </span>
            </div>
            {entry.conflict && (
              <div className="memory-conflict-note">
                ⚠ Conflicts with previous value{" "}
                <code>{String(entry.previous_value)}</code>
              </div>
            )}
            {expiringSoon.includes(entry.key) && (
              <div className="memory-expiry-note">⏳ Expires within 24 hours</div>
            )}
            <button
              type="button"
              className="memory-forget"
              onClick={() => void forget(entry.key)}
            >
              Forget
            </button>
          </li>
        ))}
      </ul>

      {conflicts.length > 0 && (
        <p className="memory-summary">
          {conflicts.length} conflicting fact(s): {conflicts.join(", ")}
        </p>
      )}
    </aside>
  );
};
