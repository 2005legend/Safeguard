import React from "react";
import AgentLogs, { type FeedEvent } from "../components/AgentLogs";
import { useObservabilityOutlet } from "../hooks/useObservabilityOutlet";

/**
 * Agent Logs — terminal-style live trace of the session: interface requests
 * (telegram / voice / web), planner tool selections, security-gate decisions,
 * approvals and executions. Derived client-side from the polled activity feed.
 */
const AgentLogsPage: React.FC = () => {
  const { sessionId, obs } = useObservabilityOutlet();
  const { feed, unavailable, refresh, loading } = obs;

  return (
    <div className="obs-page">
      <div className="obs-page-head">
        <div>
          <h2 className="obs-page-title">Agent Logs</h2>
          <p className="obs-page-sub">
            Live trace for session <code>{sessionId}</code> — how messages
            arrive from each VM/interface, what the planner picks, and every
            security-gate decision. Refreshes every 5 s.
          </p>
        </div>
        <button
          type="button"
          className="adx-mini-pill-btn"
          onClick={() => void refresh()}
          disabled={loading}
        >
          {loading ? "Refreshing…" : "Refresh now"}
        </button>
      </div>
      <AgentLogs
        events={(feed?.events ?? []) as FeedEvent[]}
        unavailable={unavailable.feed}
      />
    </div>
  );
};

export default AgentLogsPage;
