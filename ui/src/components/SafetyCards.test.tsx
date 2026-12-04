import { render, screen } from "@testing-library/react";
import { describe, it, expect } from "vitest";
import { IntentDiffCard } from "./IntentDiffCard";
import { PreflightBadge } from "./PreflightBadge";

const preflight = {
  tool_name: "send_email",
  tier: 3,
  arguments: { recipient: "friend@example.com" },
  reversibility: "irreversible_external",
  blast_radius: "external_recipient",
  execution_mode: "simulated",
  risk_label: "Irreversible external",
  risk_tone: "warning" as const,
  risk_explanation: "Leaves your account. It cannot be unsent.",
  undo_hint: "An email cannot be unsent.",
  can_undo: false,
  human_summary: "Sends an email to friend@example.com.",
  provenance: {
    code: "inferred_from_user",
    label: "Arguments inferred from your request",
    tone: "warning" as const,
    warning: "Some arguments were inferred. Check them before approving.",
  },
};

describe("PreflightBadge", () => {
  it("renders risk, blast radius, undo, and provenance", () => {
    render(<PreflightBadge preflight={preflight} />);
    expect(screen.getByText("Irreversible external")).toBeInTheDocument();
    expect(screen.getByText("Tier 3")).toBeInTheDocument();
    expect(screen.getByText(/Blast: external_recipient/)).toBeInTheDocument();
    expect(screen.getByText(/No undo/)).toBeInTheDocument();
    expect(screen.getByText(/Arguments inferred/)).toBeInTheDocument();
    expect(screen.getByText(/Check them before approving/)).toBeInTheDocument();
  });
});

describe("IntentDiffCard", () => {
  it("shows the spoken source, English meaning, tool args, and mismatch warning", () => {
    render(
      <IntentDiffCard
        diff={{
          said: "bob ku five thousand anuppu",
          english: "send five thousand to bob",
          language_code: "ta-IN",
          asr_confidence: 0.9,
          confidence_label: "high",
          will_execute: {
            tool_name: "transfer_payment",
            arguments: { amount: 50000, recipient: "bob" },
          },
          numbers_in_speech: [],
          numbers_in_arguments: ["50000"],
          mismatch_warning: true,
          warning:
            "The action uses a number that was not in what you said (50000).",
        }}
      />
    );

    expect(screen.getByText(/bob ku five thousand anuppu/)).toBeInTheDocument();
    expect(screen.getByText(/send five thousand to bob/)).toBeInTheDocument();
    expect(screen.getByText("transfer_payment")).toBeInTheDocument();
    expect(screen.getAllByText(/50000/).length).toBeGreaterThan(0);
    expect(screen.getByRole("alert")).toHaveTextContent(/not in what you said/i);
    expect(screen.getByText(/ASR high/)).toBeInTheDocument();
  });
});
