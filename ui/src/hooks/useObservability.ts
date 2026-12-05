import { useCallback, useEffect, useRef, useState } from "react";
import {
  fetchActivityFeed,
  fetchActivityStatus,
  fetchSecurityAudit,
  type ActivityFeed,
  type ActivityStatus,
  type SecurityAudit,
} from "../api/observabilityClient";

export interface ObservabilitySnapshot {
  feed: ActivityFeed | null;
  status: ActivityStatus | null;
  audit: SecurityAudit | null;
  loading: boolean;
  /**
   * True when the backend returned nothing for the endpoint — either the
   * route does not exist yet (404 / Phase 1 backend not deployed) or the
   * network failed. The UI shows a "backend not wired yet" empty state.
   */
  unavailable: { feed: boolean; status: boolean; audit: boolean };
  /** Manual refetch (used after an Approve/Deny POST /confirm). */
  refresh: () => Promise<void>;
}

/**
 * Polls the observability endpoints on an interval. Every endpoint degrades
 * independently to null so a partial backend still feeds the panels that do
 * exist. Polling (not SSE) per the Phase 1 contract.
 */
export function useObservability(
  sessionId: string,
  pollMs: number = 5000
): ObservabilitySnapshot {
  const [feed, setFeed] = useState<ActivityFeed | null>(null);
  const [status, setStatus] = useState<ActivityStatus | null>(null);
  const [audit, setAudit] = useState<SecurityAudit | null>(null);
  const [loading, setLoading] = useState(true);
  const [unavailable, setUnavailable] = useState({
    feed: false,
    status: false,
    audit: false,
  });
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const refresh = useCallback(async () => {
    setLoading(true);
    const [nextFeed, nextStatus, nextAudit] = await Promise.all([
      fetchActivityFeed(sessionId),
      fetchActivityStatus(sessionId),
      fetchSecurityAudit(sessionId),
    ]);
    if (!mountedRef.current) return;
    setFeed(nextFeed);
    setStatus(nextStatus);
    setAudit(nextAudit);
    setUnavailable({
      feed: nextFeed === null,
      status: nextStatus === null,
      audit: nextAudit === null,
    });
    setLoading(false);
  }, [sessionId]);

  useEffect(() => {
    // Defer initial load out of the effect body (avoids a synchronous
    // cascading render), and reset stale data first so panels never mix two
    // sessions while the new one loads.
    const timer = window.setTimeout(() => {
      setFeed(null);
      setStatus(null);
      setAudit(null);
      void refresh();
    }, 0);
    const interval = window.setInterval(() => void refresh(), pollMs);
    return () => {
      window.clearTimeout(timer);
      window.clearInterval(interval);
    };
  }, [refresh, pollMs]);

  return { feed, status, audit, loading, unavailable, refresh };
}
