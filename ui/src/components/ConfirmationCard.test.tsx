import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, it, expect, vi } from "vitest";
import { ConfirmationCard } from "./ConfirmationCard";

describe("ConfirmationCard", () => {
  it("submits approve decision to /confirm", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        status: "success",
        executed: true,
        message: "Action completed",
      }),
    });
    vi.stubGlobal("fetch", fetchMock);
    const onResolved = vi.fn();

    render(
      <ConfirmationCard
        confirmationId="act-123"
        sessionId="sess-1"
        toolName="delete_files"
        argumentsData={{ path: "/tmp/a" }}
        message="Confirm deletion"
        onResolved={onResolved}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: "Approve" }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    const [url, options] = fetchMock.mock.calls[0];
    expect(url).toBe("/confirm");
    expect(JSON.parse(options.body)).toMatchObject({
      session_id: "sess-1",
      confirmation_id: "act-123",
      decision: "approve",
    });
    await waitFor(() => expect(onResolved).toHaveBeenCalled());
  });
});
