import React from "react";

interface BackgroundSceneProps {
  children: React.ReactNode;
}

const STARS = [
  { top: "11%", left: "69%", small: true },
  { top: "16%", left: "87%", small: false },
  { top: "38%", left: "12%", small: true },
  { top: "49%", left: "34%", small: true },
  { top: "64%", left: "92%", small: false },
  { top: "79%", left: "22%", small: true },
];

export const BackgroundScene: React.FC<BackgroundSceneProps> = ({ children }) => {
  return (
    <div className="adx-scene">
      <div className="adx-scene-decor" aria-hidden="true">
        {STARS.map((star, idx) => (
          <span
            key={idx}
            className={`adx-star ${star.small ? "adx-star--sm" : ""}`}
            style={{ top: star.top, left: star.left }}
          />
        ))}
        <svg
          className="adx-scene-waves"
          viewBox="0 0 1440 240"
          preserveAspectRatio="none"
          fill="none"
        >
          <path
            d="M-60 155 C 220 75, 480 215, 780 140 C 1060 70, 1280 190, 1500 110"
            stroke="url(#adxWaveGrad1)"
            strokeWidth="1.5"
          />
          <path
            d="M-60 190 C 260 110, 560 230, 860 165 C 1140 105, 1320 215, 1500 145"
            stroke="url(#adxWaveGrad2)"
            strokeWidth="1.2"
          />
          <path
            d="M-60 220 C 310 150, 620 235, 940 185 C 1210 145, 1370 225, 1500 180"
            stroke="url(#adxWaveGrad1)"
            strokeWidth="1"
          />
          <defs>
            <linearGradient id="adxWaveGrad1" x1="0" y1="0" x2="1440" y2="0" gradientUnits="userSpaceOnUse">
              <stop offset="0%" stopColor="#7c5cff" stopOpacity="0.12" />
              <stop offset="50%" stopColor="#9b7bff" stopOpacity="0.55" />
              <stop offset="100%" stopColor="#c4b2ff" stopOpacity="0.2" />
            </linearGradient>
            <linearGradient id="adxWaveGrad2" x1="0" y1="0" x2="1440" y2="0" gradientUnits="userSpaceOnUse">
              <stop offset="0%" stopColor="#4a24b8" stopOpacity="0.15" />
              <stop offset="55%" stopColor="#8b6bff" stopOpacity="0.45" />
              <stop offset="100%" stopColor="#7c5cff" stopOpacity="0.12" />
            </linearGradient>
          </defs>
        </svg>
      </div>
      <div className="adx-content-layer">{children}</div>
    </div>
  );
};
