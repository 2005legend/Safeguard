import React from "react";
import { Lock, ShieldCheck, ShieldAlert, Snowflake } from "lucide-react";
import type { DashboardStats } from "../utils/dashboardStats";
import type { SecurityAudit } from "../api/observabilityClient";

export interface SecurityCardProps {
  audit: SecurityAudit | null;
  stats: DashboardStats;
  unavailable?: boolean;
}

export const SecurityCard: React.FC<SecurityCardProps> = ({
  audit,
  stats,
  unavailable = false,
}) => {
  const chainValid = typeof audit?.chain_valid === "boolean" ? audit.chain_valid : null;
  const chainState =
    chainValid === null
      ? "Unknown"
      : chainValid
        ? "Valid"
        : "Broken";

  return (
    <div className="obs-security">
      <div className="obs-security-row" data-testid="audit-chain-status">
        {chainValid === false ? (
          <ShieldAlert size={16} color="var(--adx-danger)" aria-hidden="true" />
        ) : (
          <ShieldCheck
            size={16}
            color={chainValid ? "var(--adx-online)" : "var(--adx-text-muted)"}
            aria-hidden="true"
          />
        )}
        <span className="obs-security-label">Audit chain</span>
        <span
          className={`obs-security-value ${
            chainValid === false ? "obs-security-value--bad" : ""
          }`}
        >
          {chainState}
        </span>
      </div>

      <div className="obs-security-row">
        <Lock size={16} aria-hidden="true" />
        <span className="obs-security-label">Egress redactions</span>
        <span className="obs-security-value">{stats.redactionCount}</span>
      </div>

      <div className="obs-security-row">
        <Snowflake size={16} aria-hidden="true" />
        <span className="obs-security-label">Canary / frozen</span>
        <span
          className={`obs-security-value ${
            stats.frozen ? "obs-security-value--bad" : ""
          }`}
        >
          {stats.frozen ? "Frozen" : "Nominal"}
        </span>
      </div>

      {unavailable && (
        <p className="obs-empty-state" role="status">
          /activity (audit chain) is not answering yet — chain status will show
          here once the backend wires it up.
        </p>
      )}
    </div>
  );
};

export default SecurityCard;
