import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { sanitizeMultiline } from "../utils/sanitize";

export type VoiceHookState = "idle" | "listening" | "error";

export interface ASRTranscriptEvent {
  transcript: string;
  isFinal: boolean;
  error?: string;
}

/**
 * ASR Adapter interface so browser Web Speech API and backend ASR services
 * (e.g., Sarvam Saaras v4 for Tamil / code-mixed speech) can be swapped cleanly.
 */
export interface ASRAdapter {
  readonly id: string;
  readonly label: string;
  isSupported(): boolean;
  startListening(options?: { languageCode?: string }): Promise<void> | void;
  stopListening(): Promise<void> | void;
  onTranscript(callback: (event: ASRTranscriptEvent) => void): () => void;
}

interface SpeechRecognitionAlternativeLike {
  transcript: string;
}

interface SpeechRecognitionResultLike {
  isFinal: boolean;
  [index: number]: SpeechRecognitionAlternativeLike;
}

interface SpeechRecognitionEventLike {
  results: ArrayLike<SpeechRecognitionResultLike>;
}

interface SpeechRecognitionErrorEventLike {
  error: string;
}

interface SpeechRecognitionInstanceLike {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((ev: SpeechRecognitionEventLike) => void) | null;
  onerror: ((ev: SpeechRecognitionErrorEventLike) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

type SpeechRecognitionCtor = new () => SpeechRecognitionInstanceLike;

function getSpeechRecognitionCtor(): SpeechRecognitionCtor | null {
  if (typeof window === "undefined") return null;
  const win = window as unknown as {
    SpeechRecognition?: SpeechRecognitionCtor;
    webkitSpeechRecognition?: SpeechRecognitionCtor;
  };
  return win.SpeechRecognition || win.webkitSpeechRecognition || null;
}

/**
 * Default browser Web Speech API adapter.
 */
export class WebSpeechASRAdapter implements ASRAdapter {
  readonly id = "browser-web-speech";
  readonly label = "Browser Web Speech API";
  private recognition: SpeechRecognitionInstanceLike | null = null;
  private listeners = new Set<(event: ASRTranscriptEvent) => void>();

  isSupported(): boolean {
    return getSpeechRecognitionCtor() !== null;
  }

  onTranscript(callback: (event: ASRTranscriptEvent) => void): () => void {
    this.listeners.add(callback);
    return () => {
      this.listeners.delete(callback);
    };
  }

  private emit(event: ASRTranscriptEvent) {
    this.listeners.forEach((cb) => cb(event));
  }

  async startListening(options?: { languageCode?: string }): Promise<void> {
    const Ctor = getSpeechRecognitionCtor();
    if (!Ctor) {
      throw new Error(
        "Voice recognition isn't available in this browser. You can use text instead."
      );
    }

    if (typeof navigator !== "undefined" && navigator.mediaDevices?.getUserMedia) {
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        stream.getTracks().forEach((track) => track.stop());
      } catch (err) {
        const name = err instanceof Error ? err.name : "";
        if (name === "NotAllowedError" || name === "PermissionDeniedError") {
          throw new Error(
            "Microphone access was denied. Enable mic permission or use text instead.",
            { cause: err }
          );
        }
        throw new Error(
          "Could not access microphone. Please check your device or use text instead.",
          { cause: err }
        );
      }
    }

    const recognition = new Ctor();
    recognition.lang = options?.languageCode || "en-US";
    recognition.interimResults = true;
    recognition.continuous = false;

    recognition.onresult = (event) => {
      let combined = "";
      let isFinal = false;
      for (let i = 0; i < event.results.length; i += 1) {
        const result = event.results[i];
        combined += result[0]?.transcript ?? "";
        if (result.isFinal) {
          isFinal = true;
        }
      }
      this.emit({
        transcript: sanitizeMultiline(combined, 1000),
        isFinal,
      });
    };

    recognition.onerror = (event) => {
      const code = event.error;
      const message =
        code === "not-allowed" || code === "service-not-allowed"
          ? "Microphone access was denied. Enable mic permission or use text instead."
          : code === "no-speech"
            ? "No speech detected. Tap the orb and try speaking again."
            : "Voice input encountered an error. You can try again or use text.";
      this.emit({ transcript: "", isFinal: true, error: message });
    };

    recognition.onend = () => {
      this.recognition = null;
    };

    this.recognition = recognition;
    recognition.start();
  }

  stopListening(): void {
    if (this.recognition) {
      try {
        this.recognition.stop();
      } catch {
        // Ignore stop errors if recognition has already ended
      }
      this.recognition = null;
    }
  }
}

/**
 * Stub adapter for backend ASR services such as Sarvam Saaras v4 (e.g. Tamil / Tanglish).
 * Swap by setting VITE_ASR_PROVIDER=sarvam and VITE_ASR_ENDPOINT=/voice in your environment.
 * Never store API keys in frontend code; keys belong strictly on the backend service.
 */
export class SarvamSaarasV4StubAdapter implements ASRAdapter {
  readonly id = "sarvam-saaras-v4-stub";
  readonly label = "Sarvam Saaras v4 (Backend Stub)";
  private listeners = new Set<(event: ASRTranscriptEvent) => void>();
  private endpoint: string;

  constructor(endpoint = import.meta.env.VITE_ASR_ENDPOINT || "/voice") {
    this.endpoint = String(endpoint);
  }

  isSupported(): boolean {
    return typeof window !== "undefined";
  }

  onTranscript(callback: (event: ASRTranscriptEvent) => void): () => void {
    this.listeners.add(callback);
    return () => {
      this.listeners.delete(callback);
    };
  }

  async startListening(): Promise<void> {
    // Stub: In production, stream MediaRecorder audio chunks to this.endpoint
    // with { use_sarvam: true, language_code: "ta-IN" } authenticated on the backend.
    throw new Error(
      `Sarvam Saaras v4 backend adapter (${this.endpoint}) is stubbed. Switch VITE_ASR_PROVIDER=browser or wire backend audio streaming.`
    );
  }

  stopListening(): void {
    // No-op in stub
  }
}

export function createDefaultASRAdapter(): ASRAdapter {
  const provider = import.meta.env.VITE_ASR_PROVIDER;
  if (provider === "sarvam") {
    return new SarvamSaarasV4StubAdapter();
  }
  return new WebSpeechASRAdapter();
}

export interface UseVoiceOptions {
  languageCode?: string;
  adapter?: ASRAdapter;
  onFinalTranscript?: (transcript: string) => void;
}

export function useVoice(options: UseVoiceOptions = {}) {
  const { languageCode = "en-US", adapter, onFinalTranscript } = options;
  const activeAdapter = useMemo(
    () => adapter ?? createDefaultASRAdapter(),
    [adapter]
  );
  const onFinalRef = useRef(onFinalTranscript);

  useEffect(() => {
    onFinalRef.current = onFinalTranscript;
  }, [onFinalTranscript]);

  const [voiceState, setVoiceState] = useState<VoiceHookState>("idle");
  const [transcript, setTranscript] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const unsubscribe = activeAdapter.onTranscript((event) => {
      if (event.error) {
        setVoiceState("error");
        setError(event.error);
        return;
      }
      if (event.transcript) {
        setTranscript(event.transcript);
        if (event.isFinal) {
          setVoiceState("idle");
          onFinalRef.current?.(event.transcript);
        }
      }
    });

    return () => {
      unsubscribe();
      void activeAdapter.stopListening();
    };
  }, [activeAdapter]);

  const startListening = useCallback(async () => {
    setError(null);
    setTranscript("");
    setVoiceState("listening");
    try {
      await activeAdapter.startListening({ languageCode });
    } catch (err) {
      const msg =
        err instanceof Error
          ? err.message
          : "Microphone permission denied. Please use text instead.";
      setVoiceState("error");
      setError(msg);
    }
  }, [activeAdapter, languageCode]);

  const stopListening = useCallback(async () => {
    await activeAdapter.stopListening();
    setVoiceState((prev) => (prev === "listening" ? "idle" : prev));
  }, [activeAdapter]);

  const toggleListening = useCallback(async () => {
    if (voiceState === "listening") {
      await stopListening();
    } else {
      await startListening();
    }
  }, [voiceState, startListening, stopListening]);

  const clearError = useCallback(() => {
    setError(null);
    setVoiceState("idle");
  }, []);

  return {
    voiceState,
    isListening: voiceState === "listening",
    transcript,
    error,
    adapterName: activeAdapter.label,
    isSupported: activeAdapter.isSupported(),
    startListening,
    stopListening,
    toggleListening,
    clearError,
  };
}
