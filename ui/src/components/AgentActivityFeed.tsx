import React, { useMemo, useState } from "react";
import { Bot, Monitor, ShieldAlert, Smartphone, User } from "lucide-react";
import { confirmAgentAction } from "../api/adaptixClient";
import type { ActivityKind, ActivityOrigin, FeedEvent } from "../api/observabilityClient";

export type ApprovalOutcome = "approved" | "denied" | "failed";

export interface ApprovalCardProps {
  sessionId: string;
  confirmationId: string;
  toolName: string;
  onResolve: (outcome: ApprovalOutcome) => void;
}

/**
 * Inline Approve/Deny card rendered inside an approval_request bubble.
 * POSTs /confirm reusing confirmAgentAction's existing payload shape, then
 * signals the parent so the feed can refetch and show the approval_result.
 */
export const ApprovalCard: React.FC<ApprovalCardProps> = ({
  sessionId,
  confirmationId,
  toolName,
  onResolve,
}) => {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const decide = async (decision: "approve" | "reject") => {
    setBusy(true);
    setError(null);
    try {
      const res = await confirmAgentAction({ sessionId, confirmationId, decision });
      onResolve(decision === "approve" ? "approved" : "denied");
      if (!res.executed && res.status !== "success") {
        setError(res.message || "Decision recorded, but the result is unclear.");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Confirmation failed.");
      onResolve("failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="obs-approval-card" role="group" aria-label={`Approval required for ${toolName}`}>
      <div className="obs-approval-head">
        <ShieldAlert size={14} aria-hidden="true" />
        <span>
          Approval required · <strong>{toolName}</strong>
        </span>
      </div>
      <div className="obs-approval-actions">
        <button
          type="button"
          className="obs-confirm-btn"
          disabled={busy}
          onClick={() => void decide("approve")}
        >
          Approve
        </button>
        <button
          type="button"
          className="obs-deny-btn"
          disabled={busy}
          onClick={() => void decide("reject")}
        >
          Deny
        </button>
      </div>
      {error && (
        <p className="obs-feed-error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
};

const ORIGIN_META: Record<
  ActivityOrigin,
  { label: string; icon: React.ReactNode; side: "left" | "right" }
> = {
  telegram: {
    label: "Telegram",
    icon: <Smartphone size={13} aria-hidden="true" />,
    side: "left",
  },
  web: {
    label: "Web",
    icon: <Monitor size={13} aria-hidden="true" />,
    side: "left",
  },
  voice: {
    label: "Voice",
    icon: <User size={13} aria-hidden="true" />,
    side: "left",
  },
};

interface BubbleContent {
  text: string;
  isUser: boolean;
}

const KIND_META: Record<ActivityKind, { fallback: string; user: boolean }> = {
  user_message: { fallback: "User message", user: true },
  assistant_reply: { fallback: "Assistant reply", user: false },
  approval_request: { fallback: "Approval requested", user: false },
  approval_result: { fallback: "Approval recorded", user: false },
  action_executed: { fallback: "Action executed", user: false },
};

function describeEvent(ev: FeedEvent): BubbleContent {
  const meta = KIND_META[ev.kind] ?? { fallback: ev.kind, user: false };
  return {
    text: (ev.text || "").trim() || meta.fallback,
    isUser: meta.user,
  };
}

function toolNameOf(ev: FeedEvent): string {
  const names = ev.meta?.tool_names;
  if (Array.isArray(names) && names.length > 0) return String(names[0]);
  return "privileged_action";
}

function formatTs(ts: number): string {
  const date = new Date(ts * 1000);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

export interface AgentActivityFeedProps {
  sessionId: string;
  events: FeedEvent[];
  loading?: boolean;
  /** True when /activity/feed is not available yet (backend Phase 1). */
  unavailable?: boolean;
  onRefresh: () => Promise<void>;
}

export const AgentActivityFeed: React.FC<AgentActivityFeedProps> = ({
  sessionId,
  events,
  loading = false,
  unavailable = false,
  onRefresh,
}) => {
  const [resolved, setResolved] = useState<Set<string>>(new Set());

  const grouped = useMemo(() => {
    // Telegram-style: group consecutive same-origin events with a label chip.
    const groups: Array<{ origin: ActivityOrigin; items: FeedEvent[] }> = [];
    for (const ev of events) {
      const last = groups[groups.length - 1];
      if (last && last.origin === ev.origin) {
        last.items.push(ev);
      } else {
        groups.push({ origin: ev.origin, items: [ev] });
      }
    }
    return groups;
  }, [events]);

  const resolveId = (ev: FeedEvent): string =>
    String(ev.meta?.confirmation_id ?? `${ev.ts}-${ev.kind}`);

  return (
    <div className="obs-feed" aria-live="polite" aria-label="Unified agent activity feed">
      {unavailable && (
        <p className="obs-empty-state" role="status">
          /activity/feed is not answering yet — once the backend wires it up,
          unified agent activity from Telegram, voice and web will appear here.
        </p>
      )}
      {!unavailable && loading && events.length === 0 && (
        <p className="obs-empty-state" role="status">
          Loading agent activity…
        </p>
      )}
      {!unavailable && !loading && events.length === 0 && (
        <p className="obs-empty-state" role="status">
          No activity for this session yet.
        </p>
      )}

      {grouped.map((group, gi) => {
        const originMeta = ORIGIN_META[group.origin] ?? ORIGIN_META.web;
        return (
          <div className="obs-feed-group" key={`group-${gi}-${group.origin}`}>
            <div className="obs-feed-origin-chip" aria-hidden="true">
              {originMeta.icon}
              <span>{originMeta.label}</span>
            </div>
            {group.items.map((ev, ei) => {
              const { text, isUser } = describeEvent(ev);
              const bubbleClass = isUser
                ? "obs-bubble obs-bubble--user"
                : "obs-bubble obs-bubble--agent";
              return (
                <div className={bubbleClass} key={`${ev.ts}-${ev.kind}-${ei}`}>
                  <span className="obs-bubble-source" aria-hidden="true">
                    {isUser ? <User size={12} /> : <Bot size={12} />}
                  </span>
                  <div className="obs-bubble-body">
                    <p className="obs-bubble-text">{text}</p>
                    <span className="obs-bubble-ts">
                      {formatTs(ev.ts)} · {originMeta.label}
                      {ev.kind === "action_executed" && " · executed"}
                    </span>
                    {ev.kind === "approval_request" &&
                      ev.meta?.approval_card !== false &&
                      ev.meta?.confirmation_id &&
                      !resolved.has(resolveId(ev)) && (
                        <ApprovalCard
                          sessionId={sessionId}
                          confirmationId={String(ev.meta.confirmation_id)}
                          toolName={toolNameOf(ev)}
                          onResolve={() => {
                            setResolved((prev) => new Set(prev).add(resolveId(ev)));
                            void onRefresh();
                          }}
                        />
                      )}
                  </div>
                </div>
              );
            })}
          </div>
        );
      })}
    </div>
  );
};

export default AgentActivityFeed;
