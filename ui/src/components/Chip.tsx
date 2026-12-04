import React from "react";

export interface ChipProps {
  label: string;
  selected: boolean;
  onSelect: () => void;
  className?: string;
}

export const Chip: React.FC<ChipProps> = ({
  label,
  selected,
  onSelect,
  className = "",
}) => {
  return (
    <button
      type="button"
      className={`adx-chip ${selected ? "adx-chip--selected" : ""} ${className}`.trim()}
      aria-pressed={selected}
      onClick={onSelect}
    >
      <span className="adx-chip-dot" aria-hidden="true" />
      <span>{label}</span>
    </button>
  );
};
