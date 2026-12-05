/**
 * Observability API client for the ADAPTIX dashboard.
 *
 * Phase 1 note: /activity/feed, /activity/status and /activity may not exist
 * yet while the backend is being built in parallel. Every fetch here resolves
 * to `null` on any failure (404, network error, malformed JSON) so the UI can
 * render empty states instead of crashing.
 *
 * Reuses the same API_BASE_URL convention as adaptixClient.ts: same-origin by
 * default, override with VITE_API_BASE_URL for a split deployment.
 */

import { sanitizeSingleLine } from "../utils/sanitize";
import { authHeaders } from "./adaptixClient";

const API_BASE_URL =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/+$/, "") ||
  "";

export type ActivityOrigin = "web" | "voice" | "telegram";

export type ActivityKind =
  | "user_message"
  | "assistant_reply"
  | "approval_request"
  | "approval_result"
  | "action_executed";

export interface FeedEventMeta {
  decision?: string | null;
  decision_type?: string | null;
  confirmation_id?: string | null;
  action_id?: string | null;
  tool_names?: string[] | null;
  approval_card?: boolean;
  [key: string]: unknown;
}

export interface FeedEvent {
  ts: number;
  session_id?: string;
  origin: ActivityOrigin;
  kind: ActivityKind;
  text?: string;
  meta?: FeedEventMeta | null;
}

export interface ActivityFeed {
  session_id: string;
  events: FeedEvent[];
  count: number;
}

export interface InterfaceStatus {
  name: string;
  configured?: boolean;
  connected?: boolean;
}

export interface ActivityStatus {
  interfaces: InterfaceStatus[];
  session_active: boolean;
  last_event_ts: number | null;
  session_id: string;
}

export interface AuditEvent {
  id?: number;
  event_type?: string;
  timestamp?: string;
  data?: Record<string, unknown>;
}

/** GET /activity (audit chain + raw events). chain_valid drives the security card. */
export interface SecurityAudit {
  session_id?: string;
  chain_valid?: boolean;
  events?: AuditEvent[];
}

async function getJson<T>(path: string): Promise<T | null> {
  try {
    const res = await fetch(`${API_BASE_URL}${path}`, {
      headers: { Accept: "application/json", ...authHeaders() },
    });
    if (!res.ok) return null;
    return (await res.json()) as T;
  } catch {
    return null;
  }
}

function cleanSessionId(sessionId: string): string {
  return sanitizeSingleLine(sessionId, 160) || "atlas-telegram";
}

/** GET /activity/feed — unified agent activity across web/voice/telegram. */
export async function fetchActivityFeed(sessionId: string): Promise<ActivityFeed | null> {
  return getJson<ActivityFeed>(
    `/activity/feed?session_id=${encodeURIComponent(cleanSessionId(sessionId))}`
  );
}

/** GET /activity/status — configured interfaces and session liveness. */
export async function fetchActivityStatus(sessionId: string): Promise<ActivityStatus | null> {
  return getJson<ActivityStatus>(
    `/activity/status?session_id=${encodeURIComponent(cleanSessionId(sessionId))}`
  );
}

/** GET /activity — audit chain status + raw preflight/execution events. */
export async function fetchSecurityAudit(sessionId: string): Promise<SecurityAudit | null> {
  return getJson<SecurityAudit>(
    `/activity?session_id=${encodeURIComponent(cleanSessionId(sessionId))}`
  );
}

/** Memory entry shape mirrors the existing MemoryInspector contract. */
export interface MemoryEntrySummary {
  key: string;
  value?: unknown;
  confidence?: number;
  sensitive?: boolean;
  updated_at?: number | null;
  updated_at_iso?: string | null;
  expires_at?: number | null;
  expired?: boolean;
}

/** GET /memory/entries — raw entries for the dashboard memory quick-view. */
export async function fetchMemoryEntries(
  sessionId: string
): Promise<{ entries: MemoryEntrySummary[] } | null> {
  const data = await getJson<{
    entries?: MemoryEntrySummary[];
  }>(`/memory/entries?session_id=${encodeURIComponent(cleanSessionId(sessionId))}`);
  if (!data) return null;
  return { entries: Array.isArray(data.entries) ? data.entries : [] };
}
