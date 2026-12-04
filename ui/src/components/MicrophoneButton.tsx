import React, { useEffect, useRef, useState } from "react";

export enum RecordingState {
  IDLE = "IDLE",
  REQUESTING_PERMISSION = "REQUESTING_PERMISSION",
  RECORDING = "RECORDING",
  UPLOADING = "UPLOADING",
  ERROR = "ERROR",
}

export interface VoiceUploadResponse {
  transcription: {
    text: string;
    confidence: number;
    language: string;
    codemix_text?: string | null;
    english_translation?: string | null;
    readback_required?: boolean;
    readback_prompt?: string | null;
    backend?: string;
  };
  response: string;
  requires_confirmation?: boolean;
  confirmation_id?: string | null;
  action_id?: string | null;
  decision?: string;
  persona_level?: string;
  tts_hints?: {
    language_code: string;
    numeric_rate: number;
    speech_rate: string;
  } | null;
}

export interface MicrophoneButtonProps {
  sessionId?: string;
  languageCode?: "en-US" | "ta-IN" | "hi-IN";
  useSarvam?: boolean;
  onResult?: (data: VoiceUploadResponse) => void;
  onError?: (message: string) => void;
  endpoint?: string;
}

export const MicrophoneButton: React.FC<MicrophoneButtonProps> = ({
  sessionId = "default",
  languageCode = "en-US",
  useSarvam = false,
  onResult,
  onError,
  endpoint = "/voice",
}) => {
  const [state, setState] = useState<RecordingState>(RecordingState.IDLE);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [supported, setSupported] = useState<boolean>(true);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const streamRef = useRef<MediaStream | null>(null);
  const timerRef = useRef<number | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    const hasMedia =
      typeof navigator !== "undefined" &&
      !!navigator.mediaDevices?.getUserMedia &&
      typeof MediaRecorder !== "undefined";
    setSupported(hasMedia);
    return () => {
      if (timerRef.current) {
        window.clearTimeout(timerRef.current);
      }
      streamRef.current?.getTracks().forEach((t) => t.stop());
    };
  }, []);

  const showError = (msg: string) => {
    setState(RecordingState.ERROR);
    setErrorMessage(msg);
    onError?.(msg);
    if (timerRef.current) {
      window.clearTimeout(timerRef.current);
    }
    timerRef.current = window.setTimeout(() => {
      setState(RecordingState.IDLE);
      setErrorMessage(null);
    }, 3000);
  };

  const uploadBlob = async (blob: Blob, filename = "recording.webm") => {
    setState(RecordingState.UPLOADING);
    try {
      const formData = new FormData();
      formData.append("file", blob, filename);
      formData.append("session_id", sessionId);
      formData.append("language_code", languageCode);
      formData.append("audio_format", filename.split(".").pop() || "webm");
      formData.append("use_sarvam", String(useSarvam));

      const res = await fetch(endpoint, {
        method: "POST",
        body: formData,
      });

      if (!res.ok) {
        const errBody = await res.json().catch(() => ({}));
        throw new Error(errBody.detail || `Voice upload failed (${res.status})`);
      }

      const data = (await res.json()) as VoiceUploadResponse;
      setState(RecordingState.IDLE);
      onResult?.(data);
    } catch (err) {
      showError(
        err instanceof Error ? err.message : "Failed to upload voice recording."
      );
    }
  };

  const startRecording = async () => {
    if (!supported) {
      showError("Voice recording is not supported in this browser. Use text input.");
      return;
    }

    setErrorMessage(null);
    setState(RecordingState.REQUESTING_PERMISSION);

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      streamRef.current = stream;
      chunksRef.current = [];

      const mimeType =
        typeof MediaRecorder.isTypeSupported === "function" &&
        MediaRecorder.isTypeSupported("audio/webm;codecs=opus")
          ? "audio/webm;codecs=opus"
          : "audio/webm";

      const recorder = new MediaRecorder(stream, { mimeType });
      mediaRecorderRef.current = recorder;

      recorder.ondataavailable = (event: BlobEvent) => {
        if (event.data && event.data.size > 0) {
          chunksRef.current.push(event.data);
        }
      };

      recorder.onstop = () => {
        stream.getTracks().forEach((track) => track.stop());
        const audioBlob = new Blob(chunksRef.current, { type: mimeType });
        void uploadBlob(audioBlob);
      };

      recorder.start();
      setState(RecordingState.RECORDING);
    } catch (err) {
      const name = err instanceof Error ? err.name : "";
      if (name === "NotAllowedError" || name === "PermissionDeniedError") {
        showError("Microphone permission denied. Please allow microphone access.");
      } else if (name === "NotFoundError") {
        showError("No microphone device found.");
      } else if (name === "NotSupportedError") {
        showError("Audio recording format not supported on this device.");
      } else {
        showError(
          err instanceof Error ? err.message : "Could not access microphone."
        );
      }
    }
  };

  const stopRecording = () => {
    if (mediaRecorderRef.current && mediaRecorderRef.current.state === "recording") {
      mediaRecorderRef.current.stop();
    }
  };

  const handleClick = () => {
    if (state === RecordingState.RECORDING) {
      stopRecording();
    } else if (state === RecordingState.IDLE) {
      void startRecording();
    }
  };

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    e.target.value = "";
    void uploadBlob(file, file.name);
  };

  const labelByState: Record<RecordingState, string> = {
    [RecordingState.IDLE]: "Start Voice",
    [RecordingState.REQUESTING_PERMISSION]: "Allow Mic...",
    [RecordingState.RECORDING]: "Stop Recording",
    [RecordingState.UPLOADING]: "Processing...",
    [RecordingState.ERROR]: "Voice Error",
  };

  const iconByState: Record<RecordingState, string> = {
    [RecordingState.IDLE]: "🎙️",
    [RecordingState.REQUESTING_PERMISSION]: "🔐",
    [RecordingState.RECORDING]: "⏹️",
    [RecordingState.UPLOADING]: "⏳",
    [RecordingState.ERROR]: "⚠️",
  };

  return (
    <div className="mic-wrapper" data-state={state}>
      <button
        type="button"
        onClick={handleClick}
        disabled={
          !supported ||
          state === RecordingState.REQUESTING_PERMISSION ||
          state === RecordingState.UPLOADING
        }
        aria-label={labelByState[state]}
        className={`mic-btn mic-${state.toLowerCase()}`}
      >
        <span aria-hidden="true">{iconByState[state]}</span>
        <span>{labelByState[state]}</span>
      </button>
      <input
        ref={fileInputRef}
        type="file"
        accept="audio/*,.wav,.mp3,.m4a,.webm,.ogg,.flac"
        style={{ display: "none" }}
        onChange={handleFileChange}
      />
      <button
        type="button"
        onClick={() => fileInputRef.current?.click()}
        disabled={state === RecordingState.UPLOADING || state === RecordingState.RECORDING}
        className="mic-btn"
      >
        <span aria-hidden="true">📁</span>
        <span>Upload Audio</span>
      </button>
      <span className="mic-hint">
        {useSarvam ? "TalkTrans Sarvam Saaras v4" : `Local WebM (${languageCode})`}
      </span>
      {!supported && (
        <p role="alert" className="mic-fallback">
          Browser MediaRecorder unavailable. Use text input instead.
        </p>
      )}
      {errorMessage && (
        <p role="alert" className="mic-error">
          {errorMessage}
        </p>
      )}
    </div>
  );
};
