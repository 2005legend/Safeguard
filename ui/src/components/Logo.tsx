import React, { useId } from "react";

export interface LogoProps {
  size?: number;
  showWordmark?: boolean;
  monochrome?: boolean;
  className?: string;
}

export const Logo: React.FC<LogoProps> = ({
  size = 28,
  showWordmark = true,
  monochrome = false,
  className = "",
}) => {
  const gradId = useId();
  const innerGradId = useId();

  return (
    <span className={`adx-logo ${className}`.trim()}>
      <svg
        width={size}
        height={size}
        viewBox="0 0 40 40"
        fill="none"
        aria-hidden="true"
      >
        <defs>
          <linearGradient id={gradId} x1="6" y1="4" x2="34" y2="36" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor={monochrome ? "#ffffff" : "#c4b2ff"} />
            <stop offset="55%" stopColor={monochrome ? "#f3efff" : "#8b6bff"} />
            <stop offset="100%" stopColor={monochrome ? "#e4dcff" : "#5e3de0"} />
          </linearGradient>
          <linearGradient id={innerGradId} x1="14" y1="18" x2="26" y2="34" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor={monochrome ? "#ffffff" : "#b9a3ff"} />
            <stop offset="100%" stopColor={monochrome ? "#d6d0f2" : "#7c5cff"} />
          </linearGradient>
        </defs>
        <path
          d="M20 4L35 34H27.4L20 18.6L12.6 34H5L20 4Z"
          fill={`url(#${gradId})`}
        />
        <path
          d="M20 22.5L24.8 34H15.2L20 22.5Z"
          fill={`url(#${innerGradId})`}
          opacity="0.92"
        />
      </svg>
      {showWordmark && <span className="adx-logo-wordmark">ADAPTIX</span>}
    </span>
  );
};
