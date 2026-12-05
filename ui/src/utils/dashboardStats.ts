import type { FeedEvent, SecurityAudit } from "../api/observabilityClient";

export interface DashboardStats {
  /** Approval requests still awaiting a decision (the "queue"). */
  pendingApprovals: number;
  /** action_executed + approved approval_result events. */
  successfulExecutions: number;
  /** 100 minus the share of blocked / redacted events; null with no data. */
  securityScore: number | null;
  /** Events the policy engine blocked. */
  blockedCount: number;
  /** egress_filtered audit events. */
  redactionCount: number;
  /** Any canary tripwire / frozen state visible in feed meta or audit. */
  frozen: boolean;
  /** Average time between a user_message and its assistant_reply, seconds. */
  avgResponseSeconds: number | null;
  /** Events per hour, index 0 = 23h ago … index 23 = current hour. */
  hourly: number[];
}

export function deriveDashboardStats(
  events: FeedEvent[],
  audit?: SecurityAudit | null
): DashboardStats {
  const sorted = [...events]
    .filter(
      (ev) =>
        Boolean(ev.ts) && typeof ev.ts === "number" && !Number.isNaN(ev.ts)
    )
    .sort((a, b) => a.ts - b.ts);

  // --- pending approvals and successful executions ------------------------
  let pendingApprovals = 0;
  let successfulExecutions = 0;
  let blockedCount = 0;

  for (let i = 0; i < sorted.length; i += 1) {
    const ev = sorted[i];
    if (ev.kind === "approval_request") {
      const resolvedSoon = sorted
        .slice(i + 1)
        .some(
          (later) =>
            (later.kind === "approval_result" || later.kind === "action_executed") &&
            later.meta?.confirmation_id &&
            later.meta?.confirmation_id === ev.meta?.confirmation_id
        );
      if (!resolvedSoon) pendingApprovals += 1;
    }
    if (
      ev.kind === "action_executed" ||
      (ev.kind === "approval_result" &&
        String(ev.meta?.decision ?? "").toLowerCase() === "approve")
    ) {
      successfulExecutions += 1;
    }
    const decision = String(ev.meta?.decision ?? "").toLowerCase();
    if (decision === "blocked" || decision === "deny" || decision === "reject") {
      blockedCount += 1;
    }
  }

  // --- egress redactions + frozen state from the audit chain --------------
  const auditEvents = audit?.events ?? [];
  const redactionCount = auditEvents.filter(
    (a) => String(a.event_type ?? "") === "egress_filtered"
  ).length;
  const lastEvent = sorted[sorted.length - 1];
  const frozen =
    Boolean(lastEvent?.meta?.frozen) ||
    auditEvents.some((a) => String(a.event_type ?? "") === "canary_tripped") ||
    // canary/frozen state may also ride along in feed meta
    sorted.some((ev) => Boolean(ev.meta?.canary) || Boolean(ev.meta?.frozen));

  // --- security score ------------------------------------------------------
  const total = sorted.length;
  const penalized = blockedCount + redactionCount;
  const securityScore =
    total === 0
      ? null
      : Math.max(
          0,
          Math.round(100 * (1 - Math.min(1, penalized / Math.max(total, penalized))))
        );

  // --- average response time (user_message -> next assistant_reply) -------
  const gaps: number[] = [];
  for (let i = 0; i < sorted.length; i += 1) {
    if (sorted[i].kind !== "user_message") continue;
    const reply = sorted
      .slice(i + 1)
      .find((later) => later.kind === "assistant_reply");
    if (reply && reply.ts > sorted[i].ts) {
      gaps.push(reply.ts - sorted[i].ts);
    }
  }
  const avgResponseSeconds =
    gaps.length === 0
      ? null
      : Math.round((gaps.reduce((sum, g) => sum + g, 0) / gaps.length) * 10) / 10;

  // --- events per hour over the last 24h ----------------------------------
  const nowSec =
    sorted.length > 0
      ? Math.max(Date.now() / 1000, sorted[sorted.length - 1].ts)
      : Date.now() / 1000;
  const currentHour = Math.floor(nowSec / 3600);
  const hourly = new Array<number>(24).fill(0);
  for (const ev of sorted) {
    const hour = Math.floor((ev.ts || 0) / 3600);
    const age = currentHour - hour;
    if (age >= 0 && age < 24) {
      hourly[23 - age] += 1;
    }
  }

  return {
    pendingApprovals,
    successfulExecutions,
    securityScore,
    blockedCount,
    redactionCount,
    frozen,
    avgResponseSeconds,
    hourly,
  };
}
