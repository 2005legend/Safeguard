import React from "react";

export interface GlassCardProps {
  children: React.ReactNode;
  className?: string;
  as?: "div" | "section" | "aside";
  ariaLabel?: string;
}

export const GlassCard: React.FC<GlassCardProps> = ({
  children,
  className = "",
  as = "div",
  ariaLabel,
}) => {
  const Tag = as;
  return (
    <Tag
      className={`adx-glass ${className}`.trim()}
      aria-label={ariaLabel}
    >
      {children}
    </Tag>
  );
};
