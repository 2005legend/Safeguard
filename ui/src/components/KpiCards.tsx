import React from "react";
import {
  Activity,
  CheckCircle2,
  Clock,
  ShieldCheck,
  type LucideIcon,
} from "lucide-react";
import type { DashboardStats } from "../utils/dashboardStats";

interface KpiTile {
  label: string;
  value: string;
  hint: string;
  icon: LucideIcon;
  tone: "accent" | "ok" | "warn" | "neutral";
}

function buildKpiTiles(stats: DashboardStats): KpiTile[] {
  const score =
    stats.securityScore === null ? "—" : `${stats.securityScore}%`;
  const avg =
    stats.avgResponseSeconds === null
      ? "—"
      : stats.avgResponseSeconds < 1
        ? `${Math.round(stats.avgResponseSeconds * 1000)}ms`
        : `${stats.avgResponseSeconds}s`;

  return [
    {
      label: "Active Tasks",
      value: String(stats.pendingApprovals),
      hint:
        stats.pendingApprovals > 0
          ? "Waiting on your approval"
          : "No approvals pending",
      icon: Activity,
      tone: "accent",
    },
    {
      label: "Successful Executions",
      value: String(stats.successfulExecutions),
      hint: "Approved actions completed",
      icon: CheckCircle2,
      tone: "ok",
    },
    {
      label: "Security Score",
      value: score,
      hint:
        stats.securityScore === null
          ? "No events yet"
          : `${stats.blockedCount} blocked · ${stats.redactionCount} redactions`,
      icon: ShieldCheck,
      tone:
        stats.securityScore === null
          ? "neutral"
          : stats.securityScore >= 80
            ? "ok"
            : "warn",
    },
    {
      label: "Avg Response Time",
      value: avg,
      hint:
        stats.avgResponseSeconds === null
          ? "Waiting for first exchange"
          : "user → reply across origins",
      icon: Clock,
      tone: "neutral",
    },
  ];
}

export const KpiCards: React.FC<{ stats: DashboardStats }> = ({ stats }) => {
  const tiles = buildKpiTiles(stats);
  return (
    <div className="obs-kpi-row">
      {tiles.map((tile) => (
        <div key={tile.label} className={`obs-kpi-card obs-kpi-card--${tile.tone}`}>
          <div className="obs-kpi-top">
            <span className="obs-kpi-label">{tile.label}</span>
            <span className="obs-feature-icon obs-kpi-icon" aria-hidden="true">
              <tile.icon size={17} />
            </span>
          </div>
          <div
            className="obs-kpi-value"
            data-testid={`kpi-${tile.label.replace(/\s+/g, "-").toLowerCase()}`}
          >
            {tile.value}
          </div>
          <div className="obs-kpi-hint">{tile.hint}</div>
        </div>
      ))}
    </div>
  );
};
