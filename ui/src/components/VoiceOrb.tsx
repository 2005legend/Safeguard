import React from "react";
import { Mic } from "lucide-react";

export interface VoiceOrbProps {
  isListening: boolean;
  onClick: () => void;
  disabled?: boolean;
  ariaLabel?: string;
}

export const VoiceOrb: React.FC<VoiceOrbProps> = ({
  isListening,
  onClick,
  disabled = false,
  ariaLabel,
}) => {
  return (
    <div
      className={`adx-voice-orb-outer ${isListening ? "adx-voice-orb-outer--listening" : ""}`}
    >
      <span className="adx-voice-glow" aria-hidden="true" />
      <span className="adx-voice-ring adx-voice-ring--1" aria-hidden="true" />
      <span className="adx-voice-ring adx-voice-ring--2" aria-hidden="true" />
      <span className="adx-voice-ring adx-voice-ring--3" aria-hidden="true" />
      <button
        type="button"
        className={`adx-voice-orb-btn ${isListening ? "adx-voice-orb-btn--listening" : ""}`}
        onClick={onClick}
        disabled={disabled}
        aria-pressed={isListening}
        aria-label={
          ariaLabel ?? (isListening ? "Stop listening" : "Tap to speak")
        }
      >
        <Mic size={46} strokeWidth={1.85} aria-hidden="true" />
      </button>
    </div>
  );
};
