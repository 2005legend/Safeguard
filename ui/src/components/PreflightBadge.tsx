import React from "react";

export interface PreflightData {
  tool_name: string;
  tier: number;
  arguments?: Record<string, unknown>;
  reversibility: string;
  blast_radius: string;
  execution_mode: string;
  risk_label: string;
  risk_tone: "safe" | "warning" | "danger" | string;
  risk_explanation: string;
  undo_hint?: string;
  can_undo: boolean;
  human_summary: string;
  provenance: {
    code: string;
    label: string;
    tone: "safe" | "warning" | "danger" | string;
    warning?: string | null;
  };
}

export interface PreflightBadgeProps {
  preflight: PreflightData;
}

export const PreflightBadge: React.FC<PreflightBadgeProps> = ({ preflight }) => {
  const { provenance } = preflight;
  return (
    <div className={`preflight-badge tone-${preflight.risk_tone}`}>
      <div className="preflight-row">
        <span className="preflight-chip">{preflight.risk_label}</span>
        <span className="preflight-chip subtle">Tier {preflight.tier}</span>
        <span className="preflight-chip subtle">
          {preflight.execution_mode === "live" ? "Live" : "Simulated"}
        </span>
        <span className="preflight-chip subtle">Blast: {preflight.blast_radius}</span>
      </div>
      <p className="preflight-summary">{preflight.human_summary}</p>
      <p className="preflight-explanation">{preflight.risk_explanation}</p>
      {preflight.undo_hint && (
        <p className="preflight-undo">
          {preflight.can_undo ? "↩ Undo: " : "⚠ No undo: "}
          {preflight.undo_hint}
        </p>
      )}
      <div className={`provenance-pill tone-${provenance.tone}`}>
        <span className="provenance-dot" />
        {provenance.label}
      </div>
      {provenance.warning && (
        <p className="provenance-warning">{provenance.warning}</p>
      )}
    </div>
  );
};
