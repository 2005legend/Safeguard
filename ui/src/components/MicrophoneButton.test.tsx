import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MicrophoneButton } from "./MicrophoneButton";

describe("MicrophoneButton", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("handles permission denial cleanly with ERROR state", async () => {
    const err = new Error("Permission denied");
    err.name = "NotAllowedError";
    Object.defineProperty(globalThis.navigator, "mediaDevices", {
      value: { getUserMedia: vi.fn().mockRejectedValue(err) },
      configurable: true,
    });
    (globalThis as unknown as { MediaRecorder: unknown }).MediaRecorder = vi.fn();

    render(<MicrophoneButton />);
    fireEvent.click(screen.getByRole("button", { name: "Start Voice" }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/permission denied/i);
    });
  });

  it("records audio and posts FormData to /voice", async () => {
    const stopTrack = vi.fn();
    const fakeStream = { getTracks: () => [{ stop: stopTrack }] };
    Object.defineProperty(globalThis.navigator, "mediaDevices", {
      value: { getUserMedia: vi.fn().mockResolvedValue(fakeStream) },
      configurable: true,
    });

    let recorderInstance: {
      state: string;
      start: () => void;
      stop: () => void;
      ondataavailable?: (ev: { data: Blob }) => void;
      onstop?: () => void;
    } | null = null;

    class MockMediaRecorder {
      state = "inactive";
      ondataavailable?: (ev: { data: Blob }) => void;
      onstop?: () => void;
      static isTypeSupported = () => true;
      constructor() {
        recorderInstance = this;
      }
      start() {
        this.state = "recording";
      }
      stop() {
        this.state = "inactive";
        this.ondataavailable?.({ data: new Blob(["audio"], { type: "audio/webm" }) });
        this.onstop?.();
      }
    }
    (globalThis as unknown as { MediaRecorder: unknown }).MediaRecorder =
      MockMediaRecorder;

    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        transcription: { text: "hello", confidence: 0.9, language: "en-US" },
        response: "Hi!",
      }),
    });
    vi.stubGlobal("fetch", fetchMock);

    const onResult = vi.fn();
    render(<MicrophoneButton languageCode="ta-IN" useSarvam onResult={onResult} />);

    fireEvent.click(screen.getByRole("button", { name: "Start Voice" }));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Stop Recording" })).toBeInTheDocument()
    );

    fireEvent.click(screen.getByRole("button", { name: "Stop Recording" }));
    expect(recorderInstance).not.toBeNull();

    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    const [url, options] = fetchMock.mock.calls[0];
    expect(url).toBe("/voice");
    expect(options.method).toBe("POST");
    expect(options.body).toBeInstanceOf(FormData);
    await waitFor(() => expect(onResult).toHaveBeenCalledTimes(1));
  });
});
