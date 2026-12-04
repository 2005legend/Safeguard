import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryInspector } from "./MemoryInspector";

describe("MemoryInspector", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renders metadata, conflicts, and expiry hints", async () => {
    const soon = Date.now() / 1000 + 3600;
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        session_id: "s1",
        total_keys: 2,
        conflicts: ["city"],
        expiring_soon: ["diet"],
        entries: [
          {
            key: "city",
            value: "Bengaluru",
            source: "user_correction",
            confidence: 0.9,
            taint: "user_text",
            sensitive: false,
            conflict: true,
            previous_value: "Chennai",
            updated_at_iso: "2026-01-01T00:00:00+00:00",
            expires_at: soon,
            expired: false,
          },
          {
            key: "diet",
            value: "veg",
            source: "user_message",
            confidence: 0.4,
            taint: "user_text",
            sensitive: true,
            conflict: false,
            expires_at: soon,
            expired: false,
          },
        ],
      }),
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<MemoryInspector sessionId="s1" />);

    await waitFor(() => expect(screen.getByText("city")).toBeInTheDocument());
    expect(screen.getByText("Bengaluru")).toBeInTheDocument();
    expect(screen.getByText(/conflicts with previous value/i)).toBeInTheDocument();
    expect(screen.getByText("Chennai")).toBeInTheDocument();
    expect(screen.getByText(/90% confident/i)).toBeInTheDocument();
    expect(screen.getByText(/40% confident/i)).toBeInTheDocument();
    expect(screen.getAllByText(/expires within 24 hours/i).length).toBeGreaterThan(0);
    expect(screen.getByText(/1 conflicting fact/i)).toBeInTheDocument();
  });

  it("deletes an entry through the forget button", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          entries: [
            {
              key: "temp",
              value: "x",
              source: "user_message",
              confidence: 1,
              taint: "user_text",
              sensitive: false,
              conflict: false,
              expired: false,
            },
          ],
          conflicts: [],
          expiring_soon: [],
        }),
      })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ removed: true }) });
    vi.stubGlobal("fetch", fetchMock);

    render(<MemoryInspector sessionId="s1" />);
    await waitFor(() => expect(screen.getByText("temp")).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: /forget/i }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
    const [url, options] = fetchMock.mock.calls[1];
    expect(url).toBe("/memory/temp?session_id=s1");
    expect(options.method).toBe("DELETE");
    await waitFor(() => expect(screen.queryByText("temp")).not.toBeInTheDocument());
  });
});
