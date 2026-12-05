import React, { useMemo } from "react";

/**
 * Terminal-style agent trace derived from the unified activity feed.
 * Shows how a turn flows: interface request → planner tools → security
 * gate decision → approval → execution, one line per observed event.
 */

export interface FeedEvent {
  ts: number;
  origin?: string;
  kind?: string;
  text?: string;
  requires_confirmation?: boolean;
  meta?: {
    decision?: string;
    decision_type?: string | null;
    confirmation_id?: string | null;
    tool_names?: string[];
  };
}

export interface LogLine {
  ts: number;
  time: string;
  origin: string;
  level: "info" | "gate" | "exec";
  line: string;
}

const ROUTE_BY_ORIGIN: Record<string, string> = {
  web: "/chat",
  voice: "/voice (browser mic transcript)",
  telegram: "/chat via VM1 Hermes bridge",
};

function hhmmss(ts: number): string {
  const d = new Date(ts * 1000);
  return d.toLocaleTimeString([], { hour12: false });
}

export function deriveLogLines(events: FeedEvent[]): LogLine[] {
  // Feed is newest-first; logs read oldest-first like a terminal.
  const ordered = [...events].sort((a, b) => a.ts - b.ts);
  const lines: LogLine[] = [];
  for (const ev of ordered) {
    const origin = (ev.origin || "web").toUpperCase();
    const base: LogLine = {
      ts: ev.ts,
      time: hhmmss(ev.ts),
      origin: ev.origin || "web",
      level: "info",
      line: "",
    };
    const text = (ev.text || "").replace(/\s+/g, " ").trim();
    const meta = ev.meta || {};
    const tools = (meta.tool_names || []).join(", ");

    switch (ev.kind) {
      case "user_message":
        base.level = "info";
        base.line = `${origin} request → ${
          ROUTE_BY_ORIGIN[ev.origin || "web"] || "/chat"
        } :: "${text}"`;
        break;
      case "assistant_reply": {
        const gate = ev.requires_confirmation
          ? `GATE=${(meta.decision_type || "confirm").toUpperCase()} (confirmation_id=${
              meta.confirmation_id || "?"
            })`
          : `GATE=${(meta.decision_type || meta.decision || "auto").toUpperCase()}`;
        base.level = ev.requires_confirmation ? "gate" : "info";
        base.line = `planner${tools ? ` [${tools}]` : ""} → ${gate} → reply: "${text}"`;
        break;
      }
      case "approval_request":
        base.level = "gate";
        base.line = `SECURITY GATE: privileged action${tools ? ` [${tools}]` : ""} needs confirmation (${
          meta.decision_type || "confirm"
        }) confirmation_id=${meta.confirmation_id || "?"}`;
        break;
      case "approval_result":
        base.level = "gate";
        base.line = `CONFIRM ${origin}: decision=${meta.decision || "approve"} confirmation_id=${
          meta.confirmation_id || "?"
        }`;
        break;
      case "action_executed":
        base.level = "exec";
        base.line = `EXEC ok${tools ? ` [${tools}]` : ""} :: "${text}"`;
        break;
      default:
        base.line = `${ev.kind || "event"} :: "${text}"`;
    }
    lines.push(base);
  }
  return lines.reverse(); // newest on top
}

export interface AgentLogsProps {
  events: FeedEvent[];
  unavailable?: boolean;
}

export const AgentLogs: React.FC<AgentLogsProps> = ({ events, unavailable }) => {
  const lines = useMemo(() => deriveLogLines(events), [events]);

  if (unavailable) {
    return (
      <div className="obs-logs-wrap">
        <div className="obs-logs-empty">
          Agent log stream unavailable — the backend feed endpoint is not
          reachable. Turns will appear here as soon as it is.
        </div>
      </div>
    );
  }

  return (
    <div className="obs-logs-wrap">
      <div className="obs-logs-head">
        <span className="obs-logs-dot" aria-hidden="true" />
        <span>live trace</span>
        <span className="obs-logs-count">{lines.length} events</span>
      </div>
      <div className="obs-logs-body" role="log" aria-label="Agent logs">
        {lines.length === 0 ? (
          <div className="obs-logs-empty">
            No agent activity yet for this session. Send a message on Telegram,
            the chat console, or the mic — the trace streams in live (5 s).
          </div>
        ) : (
          lines.map((l, i) => (
            <div key={`${l.ts}-${i}`} className="obs-log-line">
              <span className="obs-log-time">{l.time}</span>
              <span className={`obs-log-origin obs-log-origin--${l.origin}`}>{l.origin.toUpperCase()}</span>
              <span className={`obs-log-msg obs-log-msg--${l.level}`}>{l.line}</span>
            </div>
          ))
        )}
      </div>
    </div>
  );
};

export default AgentLogs;
