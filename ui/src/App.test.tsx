import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { App } from "./App";

type Call = [string, RequestInit | undefined];

const PERSONA = {
  session_id: "web-session-1",
  level: "balanced",
  background: "unknown",
  domain: "general",
  preferred_language: "en-US",
  response_strategy: "direct",
  feedback_counts: {},
};

const PREFLIGHT = {
  tool_name: "send_email",
  tier: 3,
  arguments: { recipient: "friend@example.com", body: "lunch" },
  reversibility: "irreversible_external",
  blast_radius: "external_recipient",
  execution_mode: "simulated",
  risk_label: "Irreversible external",
  risk_tone: "warning",
  risk_explanation: "Leaves your account. It cannot be unsent.",
  undo_hint: "An email cannot be unsent.",
  can_undo: false,
  human_summary: "Sends an email to friend@example.com.",
  provenance: {
    code: "verbatim_from_user",
    label: "Arguments taken from your request",
    tone: "safe",
    warning: null,
  },
};

const INTENT_DIFF = {
  said: "friend@example.com ku lunch email anuppu",
  english: "send email to friend@example.com about lunch",
  language_code: "ta-IN",
  asr_confidence: 0.9,
  confidence_label: "high",
  will_execute: {
    tool_name: "send_email",
    arguments: { recipient: "friend@example.com" },
  },
  numbers_in_speech: [],
  numbers_in_arguments: [],
  mismatch_warning: false,
  warning: null,
};

function installFetch(): Call[] {
  const calls: Call[] = [];

  const respond = (body: unknown, ok = true, status = 200) => ({
    ok,
    status,
    json: async () => body,
  });

  const mock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : String(input);
    calls.push([url, init]);
    const method = (init?.method || "GET").toUpperCase();

    if (url.startsWith("/persona") && method === "GET") return respond(PERSONA);
    if (url === "/persona" && method === "POST") {
      const body = JSON.parse(String(init?.body || "{}"));
      return respond({ ...PERSONA, ...body });
    }
    if (url.startsWith("/activity")) return respond({ session_id: "web-session-1", events: [] });
    if (url === "/chat") {
      const body = JSON.parse(String(init?.body || "{}"));
      const message = String(body.message || "");
      if (message.toLowerCase().includes("email")) {
        return respond({
          response: "Confirm sending this email?",
          requires_confirmation: true,
          confirmation_id: "conf-1",
          decision: "confirm",
          decision_type: "confirm",
          persona_level: "balanced",
          tool_calls: [
            { tool_name: "send_email", arguments: PREFLIGHT.arguments },
          ],
          preflight: PREFLIGHT,
          intent_diff: INTENT_DIFF,
        });
      }
      return respond({
        response: "1234 + 5678 = 6912",
        requires_confirmation: false,
        decision: "allow",
        persona_level: "balanced",
        tool_calls: [{ tool_name: "calculator", arguments: { expression: "1234 + 5678" } }],
      });
    }
    if (url === "/confirm") {
      return respond({ status: "success", executed: true, message: "Action executed." });
    }
    if (url === "/feedback") {
      return respond({
        status: "recorded",
        feedback: "helpful",
        response_strategy: "direct",
        level: "balanced",
      });
    }
    if (url.startsWith("/memory/entries")) {
      return respond({
        session_id: "web-session-1",
        total_keys: 1,
        conflicts: [],
        expiring_soon: [],
        entries: [
          {
            key: "city",
            value: "Chennai",
            source: "user_input_handler",
            confidence: 0.9,
            taint: "user_text",
            sensitive: false,
            conflict: false,
            expired: false,
            updated_at_iso: "2026-01-01T00:00:00+00:00",
          },
        ],
      });
    }
    return respond({ detail: `unmocked ${method} ${url}` }, false, 500);
  });

  vi.stubGlobal("fetch", mock);
  return calls;
}

describe("App integration", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("runs chat, pre-flight, approve, feedback and memory flows through the UI", async () => {
    installFetch();
    render(<App />);

    // Onboarding shows because the stored profile has no background yet.
    expect(
      await screen.findByLabelText(/tell safeguard about yourself/i)
    ).toBeInTheDocument();

    // Calculator turn renders the reply and offers feedback chips.
    fireEvent.click(screen.getByRole("button", { name: "Calculate 1234 + 5678" }));
    expect((await screen.findAllByText(/6912/)).length).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: /helpful/i })).toBeInTheDocument();

    // Privileged turn renders the pre-flight badge and intent diff card.
    fireEvent.click(screen.getByRole("button", { name: "Send Email (Tier 3)" }));
    expect(
      await screen.findByRole("region", { name: /action confirmation/i })
    ).toBeInTheDocument();
    expect(screen.getByText("Irreversible external")).toBeInTheDocument();
    expect(screen.getByText(/Blast: external_recipient/)).toBeInTheDocument();
    expect(screen.getByText(/Action to execute/i)).toBeInTheDocument();

    // Approving clears the card and reports the outcome.
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() =>
      expect(
        screen.queryByRole("region", { name: /action confirmation/i })
      ).not.toBeInTheDocument()
    );
    expect(screen.getAllByText(/Action executed/i).length).toBeGreaterThan(0);

    // Memory drawer opens and shows metadata from the API.
    fireEvent.click(screen.getByRole("button", { name: /memory/i }));
    expect(await screen.findByText("city")).toBeInTheDocument();
    expect(screen.getByText("Chennai")).toBeInTheDocument();
  });

  it("saves the onboarding background profile", async () => {
    const calls = installFetch();
    render(<App />);

    fireEvent.click(await screen.findByRole("button", { name: /developer/i }));
    fireEvent.click(screen.getByRole("button", { name: /save profile/i }));

    await waitFor(() =>
      expect(
        screen.queryByLabelText(/tell safeguard about yourself/i)
      ).not.toBeInTheDocument()
    );

    const saveCall = calls.find(
      ([url, init]) => url === "/persona" && init?.method === "POST"
    );
    expect(saveCall).toBeTruthy();
    expect(JSON.parse(String(saveCall?.[1]?.body))).toMatchObject({
      session_id: "web-session-1",
      background: "developer",
      domain: "general",
    });
  });
});
