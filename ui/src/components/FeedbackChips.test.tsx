import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { FeedbackChips } from "./FeedbackChips";

describe("FeedbackChips", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("posts the selected feedback chip and reports the adaptation", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        feedback: "too_complex",
        level: "novice",
        response_strategy: "step_by_step",
      }),
    });
    vi.stubGlobal("fetch", fetchMock);
    const onRecorded = vi.fn();

    render(
      <FeedbackChips sessionId="s1" turnId="turn-1" onRecorded={onRecorded} />
    );

    fireEvent.click(screen.getByRole("button", { name: /too complex/i }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    const [url, options] = fetchMock.mock.calls[0];
    expect(url).toBe("/feedback");
    expect(options.method).toBe("POST");
    expect(JSON.parse(options.body)).toMatchObject({
      session_id: "s1",
      feedback: "too_complex",
      turn_id: "turn-1",
    });

    await waitFor(() => expect(onRecorded).toHaveBeenCalledTimes(1));
    expect(onRecorded.mock.calls[0][0].response_strategy).toBe("step_by_step");
    expect(screen.getByRole("status")).toHaveTextContent(/persona updated/i);
  });

  it("shows an error when the feedback request fails", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: false,
      status: 500,
      json: async () => ({ detail: "boom" }),
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<FeedbackChips sessionId="s1" />);
    fireEvent.click(screen.getByRole("button", { name: /helpful/i }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/boom/);
    });
  });
});
