import { render, screen, fireEvent, waitFor, act } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MicrophoneButton } from "./MicrophoneButton";

describe("MicrophoneButton SpeechRecognition fallback", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    Object.defineProperty(globalThis, "MediaRecorder", {
      value: undefined,
      configurable: true,
    });
    Object.defineProperty(globalThis.navigator, "mediaDevices", {
      value: undefined,
      configurable: true,
    });
  });

  it("uses browser SpeechRecognition when MediaRecorder is unavailable", async () => {
    const recognition = {
      lang: "",
      continuous: false,
      interimResults: false,
      maxAlternatives: 1,
      start: vi.fn(),
      stop: vi.fn(),
      abort: vi.fn(),
      onresult: null as
        | ((event: { results: ArrayLike<ArrayLike<{ transcript: string; confidence: number }>> }) => void)
        | null,
      onerror: null as ((event: { error?: string }) => void) | null,
      onend: null as (() => void) | null,
    };
    const Ctor = vi.fn(() => recognition);
    (window as unknown as { SpeechRecognition: unknown }).SpeechRecognition = Ctor;

    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        transcription: { text: "send email", confidence: 0.9, language: "en-US" },
        response: "Preparing to send the email.",
      }),
    });
    vi.stubGlobal("fetch", fetchMock);
    const onResult = vi.fn();

    render(<MicrophoneButton onResult={onResult} />);
    fireEvent.click(screen.getByRole("button", { name: "Start Voice" }));

    expect(Ctor).toHaveBeenCalledTimes(1);
    expect(recognition.start).toHaveBeenCalledTimes(1);

    act(() => {
      recognition.onresult?.({
        results: [[{ transcript: "send email", confidence: 0.9 }]],
      });
    });

    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    const [url, options] = fetchMock.mock.calls[0];
    expect(url).toBe("/voice");
    const body = options.body as FormData;
    expect(body.get("transcript")).toBe("send email");
    expect(body.get("confidence")).toBe("0.9");

    await waitFor(() => expect(onResult).toHaveBeenCalledTimes(1));
    expect(onResult.mock.calls[0][0].response).toContain("Preparing");
  });
});
