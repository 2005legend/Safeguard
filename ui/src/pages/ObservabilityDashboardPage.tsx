import React, { useEffect, useMemo, useState } from "react";
import { useLocation } from "react-router-dom";
import { AlertTriangle, RefreshCw } from "lucide-react";
import AgentActivityFeed from "../components/AgentActivityFeed";
import { useObservabilityOutlet } from "../hooks/useObservabilityOutlet";
import InterfacesPanel from "../components/InterfacesPanel";
import { KpiCards } from "../components/KpiCards";
import PerformanceChart from "../components/PerformanceChart";
import SecurityCard from "../components/SecurityCard";
import { MemoryInspector } from "../components/MemoryInspector";
import { deriveDashboardStats, type DashboardStats } from "../utils/dashboardStats";
import {
  fetchMemoryEntries,
  type FeedEvent,
  type MemoryEntrySummary,
  type ActivityFeed,
  type ActivityStatus,
  type SecurityAudit,
} from "../api/observabilityClient";

const KIND_LABEL: Record<string, string> = {
  user_message: "User message",
  assistant_reply: "Assistant reply",
  approval_request: "Approval requested",
  approval_result: "Approval recorded",
  action_executed: "Action executed",
};

interface ApprovalsProps {
  sessionId: string;
  events: FeedEvent[];
  loading: boolean;
  unavailable: { feed: boolean; status: boolean; audit: boolean };
  refresh: () => Promise<void>;
  stats: DashboardStats;
}

interface ObsProps {
  sessionId: string;
  events: FeedEvent[];
  feed: ActivityFeed | null;
  status: ActivityStatus | null;
  audit: SecurityAudit | null;
  loading: boolean;
  unavailable: { feed: boolean; status: boolean; audit: boolean };
  refresh: () => Promise<void>;
}

const BackendNote: React.FC = () => (
  <p className="obs-backend-note">
    <AlertTriangle size={13} aria-hidden="true" />
    <span>
      Backend Phase 1 endpoints (<code>/activity/feed</code>,{" "}
      <code>/activity/status</code>) may not exist yet — panels degrade to
      empty states instead of failing.
    </span>
  </p>
);

const RefreshButton: React.FC<{ onClick: () => Promise<void>; busy: boolean }> = ({
  onClick,
  busy,
}) => (
  <button
    type="button"
    className="adx-mini-pill-btn"
    onClick={() => void onClick()}
    disabled={busy}
  >
    <RefreshCw size={13} className={busy ? "obs-spin" : undefined} aria-hidden="true" />
    <span>{busy ? "Syncing" : "Refresh"}</span>
  </button>
);

/** Memory quick-view slice: raw /memory/entries, newest first. */
const MemoryQuickView: React.FC<{ sessionId: string }> = ({ sessionId }) => {
  const [entries, setEntries] = useState<MemoryEntrySummary[] | null>(null);

  useEffect(() => {
    // Defer so state updates don't cascade from the effect body; cancel on
    // unmount / session change.
    let alive = true;
    const timer = window.setTimeout(() => {
      void fetchMemoryEntries(sessionId).then((data) => {
        if (alive) setEntries(data ? data.entries : []);
      });
    }, 0);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [sessionId]);

  if (entries === null) {
    return (
      <p className="obs-empty-state" role="status">
        Loading memory…
      </p>
    );
  }
  if (entries.length === 0) {
    return (
      <p className="obs-empty-state" role="status">
        /memory/entries returned nothing yet — recent facts for this session
        will appear here once the backend wires it up.
      </p>
    );
  }
  return (
    <ul className="obs-memory-list" aria-label="Recent memory entries">
      {entries
        .slice(-6)
        .reverse()
        .map((entry) => (
          <li key={entry.key} className="obs-memory-item">
            <span className="obs-memory-key">{entry.key}</span>
            <span className="obs-memory-value">
              {String(entry.value ?? "").slice(0, 60)}
            </span>
          </li>
        ))}
    </ul>
  );
};

const TasksSection: React.FC<ObsProps> = ({ events }) => {
  const taskEvents = events.filter(
    (ev) => ev.kind === "action_executed" || ev.kind === "approval_result"
  );
  return (
    <section className="adx-panel-card obs-panel">
      <div className="adx-panel-card-head">
        <h2>Tasks</h2>
      </div>
      {taskEvents.length === 0 ? (
        <p className="obs-empty-state" role="status">
          No executed tasks yet.
        </p>
      ) : (
        <ul className="obs-task-list">
          {[...taskEvents]
            .reverse()
            .slice(0, 15)
            .map((ev, i) => (
              <li key={`${ev.ts}-${i}`} className="obs-task-item">
                <span className="obs-task-kind">
                  {KIND_LABEL[ev.kind] ?? ev.kind}
                </span>
                <span className="obs-task-text">
                  {(ev.text || "").slice(0, 90)}
                </span>
                <span className="obs-task-ts">
                  {new Date(ev.ts * 1000).toLocaleString()}
                </span>
              </li>
            ))}
        </ul>
      )}
    </section>
  );
};

const ApprovalsSection: React.FC<ApprovalsProps> = ({
  sessionId,
  events,
  loading,
  unavailable,
  refresh,
  stats,
}) => (
  <section className="adx-panel-card obs-panel">
    <div className="adx-panel-card-head">
      <h2>
        Approvals{" "}
        {stats.pendingApprovals > 0 ? `(${stats.pendingApprovals} pending)` : ""}
      </h2>
    </div>
    <AgentActivityFeed
      sessionId={sessionId}
      events={events.filter(
        (ev) => ev.kind === "approval_request" || ev.kind === "approval_result"
      )}
      loading={loading}
      unavailable={unavailable.feed}
      onRefresh={refresh}
    />
  </section>
);

const MemorySection: React.FC<{ sessionId: string }> = ({ sessionId }) => (
  <section className="adx-panel-card obs-panel">
    <div className="adx-panel-card-head">
      <h2>Memory</h2>
    </div>
    <MemoryInspector sessionId={sessionId} />
  </section>
);

const SettingsSection: React.FC<{ sessionId: string }> = ({ sessionId }) => (
  <section className="adx-panel-card obs-panel">
    <div className="adx-panel-card-head">
      <h2>Settings</h2>
    </div>
    <dl className="obs-settings-list">
      <div>
        <dt>Backend session id</dt>
        <dd>
          <code>{sessionId}</code>
        </dd>
      </div>
      <div>
        <dt>Polling</dt>
        <dd>Every 5s · plain fetch (no SSE)</dd>
      </div>
      <div>
        <dt>Signup persona</dt>
        <dd>Synced at sign-in via /persona</dd>
      </div>
    </dl>
    <BackendNote />
  </section>
);

export const ObservabilityDashboardPage: React.FC = () => {
  const { sessionId, obs } = useObservabilityOutlet();
  const location = useLocation();
  const events = useMemo(() => obs.feed?.events ?? [], [obs.feed]);
  const stats = useMemo(
    () => deriveDashboardStats(events, obs.audit),
    [events, obs.audit]
  );

  const path = location.pathname;
  const sharedProps: ObsProps = {
    sessionId,
    events,
    feed: obs.feed,
    status: obs.status,
    audit: obs.audit,
    loading: obs.loading,
    unavailable: obs.unavailable,
    refresh: () => obs.refresh(),
  };

  if (path.endsWith("/tasks")) return <TasksSection {...sharedProps} />;
  if (path.endsWith("/approvals")) return <ApprovalsSection {...sharedProps} stats={stats} />;
  if (path.endsWith("/memory")) return <MemorySection sessionId={sessionId} />;
  if (path.endsWith("/security")) {
    return (
      <section className="adx-panel-card obs-panel">
        <div className="adx-panel-card-head">
          <h2>Security &amp; Safety</h2>
        </div>
        <SecurityCard audit={obs.audit} stats={stats} unavailable={obs.unavailable.audit} />
      </section>
    );
  }
  if (path.endsWith("/integrations")) {
    return (
      <section className="adx-panel-card obs-panel">
        <div className="adx-panel-card-head">
          <h2>Integrations</h2>
        </div>
        <InterfacesPanel status={obs.status} unavailable={obs.unavailable.status} />
      </section>
    );
  }
  if (path.endsWith("/settings")) return <SettingsSection sessionId={sessionId} />;

  // Dashboard (index) view: everything at a glance.
  return (
    <div className="obs-grid">
      <div className="obs-col-span-4">
        <KpiCards stats={stats} />
      </div>

      <section className="adx-panel-card obs-panel obs-col-span-2">
        <div className="adx-panel-card-head">
          <h2>Unified Agent Activity</h2>
          <RefreshButton onClick={() => obs.refresh()} busy={obs.loading} />
        </div>
        {obs.unavailable.feed && <BackendNote />}
        <AgentActivityFeed
          sessionId={sessionId}
          events={events}
          loading={obs.loading}
          unavailable={obs.unavailable.feed}
          onRefresh={() => obs.refresh()}
        />
      </section>

      <section className="adx-panel-card obs-panel">
        <div className="adx-panel-card-head">
          <h2>Interfaces</h2>
        </div>
        <InterfacesPanel status={obs.status} unavailable={obs.unavailable.status} />
      </section>

      <section className="adx-panel-card obs-panel">
        <div className="adx-panel-card-head">
          <h2>Security &amp; Safety</h2>
        </div>
        <SecurityCard audit={obs.audit} stats={stats} unavailable={obs.unavailable.audit} />
      </section>

      <section className="adx-panel-card obs-panel">
        <div className="adx-panel-card-head">
          <h2>Performance Overview</h2>
        </div>
        <PerformanceChart hourly={stats.hourly} />
      </section>

      <section className="adx-panel-card obs-panel">
        <div className="adx-panel-card-head">
          <h2>Memory Quick View</h2>
        </div>
        <MemoryQuickView sessionId={sessionId} />
      </section>
    </div>
  );
};

export default ObservabilityDashboardPage;
