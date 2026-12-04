import React from "react";

export interface WaveformProps {
  isListening: boolean;
}

const BAR_HEIGHTS = [10, 18, 12, 26, 36, 22, 34, 24, 14, 20, 10];

export const Waveform: React.FC<WaveformProps> = ({ isListening }) => {
  return (
    <div
      className={`adx-waveform ${isListening ? "adx-waveform--listening" : ""}`}
      aria-hidden="true"
    >
      {BAR_HEIGHTS.map((height, idx) => (
        <span
          key={idx}
          className="adx-wave-bar"
          style={{
            height: `${height}px`,
            animationDelay: `${(idx * 0.11).toFixed(2)}s`,
          }}
        />
      ))}
    </div>
  );
};
