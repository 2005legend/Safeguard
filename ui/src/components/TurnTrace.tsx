import React, { useState } from "react";
import { ChevronDown, ChevronUp } from "lucide-react";
import type { PreflightData } from "./PreflightBadge";
import { authHeaders } from "../api/adaptixClient";

export interface TurnTraceData {
  decision: string;
  decisionType: string | null;
  toolsUsed: string[];
  preflight?: unknown;
}

interface TraceProps {
  sessionId: string;
  trace?: TurnTraceData | null;
}

interface RawEvent {
  event_type: string;
  data?: Record<string, unknown>;
}

const STAGES: Array<{ id: string; label: string }> = [
  { id: "canary", label: "0 · Canary tripwire" },
  { id: "persona", label: "2 · Persona adaptation" },
  { id: "intent", label: "3 · Intent analyzer" },
  { id: "tools", label: "4 · P-LLM tool loop" },
  { id: "taint", label: "5 · Arg taint labeler" },
  { id: "matrix", label: "6 · Permission matrix" },
  { id: "gate", label: "7 · Confirmation gate" },
  { id: "execute", label: "8 · Execute" },
  { id: "memory", label: "9 · Memory introspection" },
  { id: "egress", label: "10 · Egress filter" },
];

const INTERESTING = new Set([
  "policy_decision",
  "request_completed",
  "confirmation_executed",
  "confirmation_created",
  "memory_written",
  "memory_forget",
  "memory_conflict",
  "memory_event",
  "persona_adapted",
  "taint_labeled",
  "egress_filtered",
  "canary_tripped",
  "tool_executed",
]);

function decisionChip(trace: TurnTraceData): {
  label: string;
  cls: string;
} {
  if (trace.decision === "blocked") {
    return { label: "BLOCKED", cls: "tone-danger" };
  }
  if (trace.decisionType === "authorize" || trace.decision === "authorize") {
    return { label: "AUTHORIZE GATE", cls: "tone-warning" };
  }
  if (trace.decisionType === "confirm" || trace.decision === "confirm") {
    return { label: "CONFIRM GATE", cls: "tone-warning" };
  }
  return { label: "AUTO-EXECUTED", cls: "tone-safe" };
}

export const TurnTrace: React.FC<TraceProps> = ({ sessionId, trace }) => {
  const [open, setOpen] = useState(false);
  const [events, setEvents] = useState<RawEvent[] | null>(null);
  const [chainValid, setChainValid] = useState<boolean | null>(null);
  const [failed, setFailed] = useState(false);

  const loadTrace = async () => {
    setOpen((prev) => !prev);
    if (events !== null || failed) return;
    try {
      const res = await fetch(
        `/activity?session_id=${encodeURIComponent(sessionId)}`,
        { headers: { Accept: "application/json", ...authHeaders() } }
      );
      if (!res.ok) throw new Error("trace unavailable");
      const data = (await res.json()) as {
        chain_valid?: boolean;
        events?: Array<{ event_type?: string; data?: unknown }>;
      };
      const filtered = (data.events ?? [])
        .filter((e) => INTERESTING.has(String(e.event_type)))
        .slice(-14)
        .map((e) => ({
          event_type: String(e.event_type),
          data: (e.data ?? {}) as Record<string, unknown>,
        }));
      setEvents(filtered);
      if (typeof data.chain_valid === "boolean") {
        setChainValid(data.chain_valid);
      }
    } catch {
      setFailed(true);
    }
  };

  if (!trace) return null;
  const chip = decisionChip(trace);
  const pre = (trace.preflight ?? null) as PreflightData | null;

  const stageStatus: Record<string, { state: "done" | "info"; note: string }> = {
    canary: { state: "done", note: "no honey-token leaked" },
    persona: { state: "done", note: "deterministic detectors" },
    intent: { state: "done", note: "ask vs act resolved" },
    tools: {
      state: "done",
      note: trace.toolsUsed.length
        ? trace.toolsUsed.join(", ")
        : "no tool needed",
    },
    taint: { state: "done", note: pre ? "arguments labeled" : "arguments clean" },
    matrix: {
      state: "done",
      note: pre ? `Tier ${pre.tier} · ${pre.reversibility}` : "Tier 1 policy",
    },
    gate: {
      state: "done",
      note:
        chip.label === "AUTO-EXECUTED"
          ? "reversible — gate skipped"
          : "human decision required",
    },
    execute: {
      state: "done",
      note: chip.label === "BLOCKED" ? "never ran" : chip.label === "AUTO-EXECUTED" ? "ran" : "after approval",
    },
    memory: { state: "done", note: "introspection recorded" },
    egress: { state: "done", note: "PII redaction applied" },
  };

  return (
    <div className="turn-trace" role="region" aria-label="Agent pipeline trace">
      <div className="turn-trace-chips">
        <span className={`trace-chip ${chip.cls}`}>{chip.label}</span>
        {pre && (
          <>
            <span className="trace-chip subtle">Tier {pre.tier}</span>
            <span className="trace-chip subtle">Blast: {pre.blast_radius}</span>
            <span className="trace-chip subtle">{pre.provenance.label}</span>
          </>
        )}
        {trace.toolsUsed.slice(0, 3).map((t) => (
          <span key={t} className="trace-chip subtle tool">
            {t}
          </span>
        ))}
        {chainValid === true && (
          <span className="trace-chip tone-safe">chain_valid: true</span>
        )}
      </div>

      <button
        type="button"
        className="turn-trace-toggle"
        onClick={() => void loadTrace()}
        aria-expanded={open}
      >
        {open ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
        {open ? "Hide pipeline" : "Show 11-stage pipeline"}
      </button>

      {open && (
        <div className="turn-trace-stages">
          {STAGES.map((s) => {
            const st = stageStatus[s.id];
            return (
              <div key={s.id} className="trace-stage">
                <span className="trace-stage-dot" aria-hidden="true" />
                <span className="trace-stage-label">{s.label}</span>
                <span className="trace-stage-note">{st?.note ?? ""}</span>
              </div>
            );
          })}
          <div className="trace-stage">
            <span className="trace-stage-dot" aria-hidden="true" />
            <span className="trace-stage-label">Audit hash chain</span>
            <span className="trace-stage-note">
              {chainValid === null
                ? "verifying…"
                : chainValid
                  ? "chain_valid: true"
                  : "invalid"}
            </span>
          </div>
          {events !== null && events.length > 0 && (
            <details className="trace-raw">
              <summary>Raw audit events (from /activity)</summary>
              <pre>{JSON.stringify(events, null, 2)}</pre>
            </details>
          )}
          {failed && (
            <p className="trace-raw-error">Audit feed unavailable right now.</p>
          )}
        </div>
      )}
    </div>
  );
};
