import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi, beforeEach } from "vitest";
import { AgentActivityFeed, ApprovalCard } from "./AgentActivityFeed";
import { deriveDashboardStats } from "../utils/dashboardStats";
import type { FeedEvent } from "../api/observabilityClient";

const NOW = Math.floor(Date.now() / 1000); // within the 24h chart window

function approvalEvent(overrides: Partial<FeedEvent> = {}): FeedEvent {
  return {
    ts: NOW,
    session_id: "atlas-telegram",
    origin: "telegram",
    kind: "approval_request",
    text: "Send email to friend@example.com?",
    meta: {
      confirmation_id: "conf-7",
      approval_card: true,
      tool_names: ["send_email"],
    },
    ...overrides,
  };
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("AgentActivityFeed", () => {
  it("groups consecutive events by origin with label chips", () => {
    const events = [
      { ts: NOW, origin: "telegram" as const, kind: "user_message" as const, text: "hello" },
      { ts: NOW + 1, origin: "telegram" as const, kind: "assistant_reply" as const, text: "hi" },
      { ts: NOW + 2, origin: "voice" as const, kind: "user_message" as const, text: "again" },
    ];
    render(<AgentActivityFeed sessionId="atlas-telegram" events={events} onRefresh={vi.fn()} />);
    expect(screen.getAllByText("Telegram")).toHaveLength(1); // one group chip for both bubbles
    expect(screen.getAllByText("Voice").length).toBeGreaterThan(0);
    expect(screen.getByText("hello")).toBeInTheDocument();
    expect(screen.getByText("again")).toBeInTheDocument();
  });

  it("renders Approve/Deny card only for approval_request with a confirmation_id", () => {
    const events = [approvalEvent(), { ts: NOW + 1, origin: "web" as const, kind: "action_executed" as const, text: "done" }];
    render(<AgentActivityFeed sessionId="atlas-telegram" events={events} onRefresh={vi.fn()} />);
    expect(screen.getByRole("group", { name: /send_email/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Approve" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Deny" })).toBeInTheDocument();
  });

  it("POSTs /confirm on Approve", async () => {
    const fetchMock = vi.fn(async (input: unknown, init?: RequestInit) => {
      if (typeof input === "string" && input.startsWith("/confirm")) {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            status: "success",
            executed: true,
            result: null,
            message: "ok",
          }),
        };
      }
      throw new Error(`unexpected fetch ${String(input)} ${init?.method ?? "GET"}`);
    });
    vi.stubGlobal("fetch", fetchMock);
    const onResolve = vi.fn();

    render(
      <ApprovalCard
        sessionId="atlas-telegram"
        confirmationId="conf-7"
        toolName="send_email"
        onResolve={onResolve}
      />
    );
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/confirm",
        expect.objectContaining({ method: "POST" })
      );
      expect(onResolve).toHaveBeenCalledWith("approved");
    });
    const init = fetchMock.mock.calls[0][1] as RequestInit | undefined;
    const body = JSON.parse(String(init?.body));
    expect(body).toMatchObject({
      session_id: "atlas-telegram",
      confirmation_id: "conf-7",
      decision: "approve",
    });
  });
});

describe("AgentActivityFeed approvals refresh", () => {
  it("triggers feed refetch after Approve", async () => {
    const fetchMock = vi.fn(async () => ({
      ok: true,
      status: 200,
      json: async () => ({ status: "success", executed: true, result: null, message: "ok" }),
    }));
    vi.stubGlobal("fetch", fetchMock);
    const onRefresh = vi.fn().mockResolvedValue(undefined);

    render(
      <AgentFeedHarness onRefresh={onRefresh} />
    );
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(onRefresh).toHaveBeenCalled());
  });
});

function AgentFeedHarness({ onRefresh }: { onRefresh: () => Promise<void> }) {
  return (
    <AgentActivityFeed
      sessionId="atlas-telegram"
      events={[approvalEvent()]}
      onRefresh={onRefresh}
    />
  );
}

describe("deriveDashboardStats", () => {
  it("counts pending approvals, executions and hourly buckets", () => {
    const hourlyTs = (hoursAgo: number) => NOW - hoursAgo * 3600;
    const events: FeedEvent[] = [
      approvalEvent({ ts: hourlyTs(3) }),
      { ts: hourlyTs(3.1), origin: "telegram", kind: "approval_result", text: "approved", meta: { decision: "approve", confirmation_id: "conf-7" } },
      { ts: hourlyTs(1), origin: "web", kind: "action_executed", text: "ran", meta: { confirmation_id: "conf-7" } },
      { ts: hourlyTs(0), origin: "web", kind: "assistant_reply", text: "blocked", meta: { decision: "blocked" } },
    ];
    const stats = deriveDashboardStats(events, null);
    expect(stats.pendingApprovals).toBe(0);
    expect(stats.successfulExecutions).toBe(2);
    expect(stats.blockedCount).toBe(1);
    expect(stats.securityScore).toBe(75);
    expect(stats.hourly).toHaveLength(24);
    // all events fall somewhere inside the 24h window
    expect(stats.hourly.reduce((s, c) => s + c, 0)).toBe(4);
  });

  it("returns null score and pending approvals with no events", () => {
    const stats = deriveDashboardStats([], null);
    expect(stats.securityScore).toBeNull();
    expect(stats.pendingApprovals).toBe(0);
  });

  it("flips frozen when the audit chain saw a canary trip", () => {
    const stats = deriveDashboardStats(
      [approvalEvent()],
      { chain_valid: true, events: [{ event_type: "canary_tripped" }] }
    );
    expect(stats.frozen).toBe(true);
  });
});
