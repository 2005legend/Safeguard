import React from "react";
import { Smartphone, Monitor } from "lucide-react";
import type { ActivityStatus, InterfaceStatus } from "../api/observabilityClient";

const INTERFACE_ICON: Record<string, React.ReactNode> = {
  telegram: <Smartphone size={15} aria-hidden="true" />,
  web_dashboard: <Monitor size={15} aria-hidden="true" />,
};

const INTERFACE_LABEL: Record<string, string> = {
  telegram: "Telegram",
  web_dashboard: "Web Dashboard",
};

function describeInterface(face: InterfaceStatus): {
  state: string;
  live: boolean;
} {
  if (typeof face.connected === "boolean") {
    return face.connected
      ? { state: "Connected", live: true }
      : { state: "Disconnected", live: false };
  }
  return face.configured
    ? { state: "Configured", live: true }
    : { state: "Not configured", live: false };
}

export interface InterfacesPanelProps {
  status: ActivityStatus | null;
  unavailable?: boolean;
}

export const InterfacesPanel: React.FC<InterfacesPanelProps> = ({
  status,
  unavailable = false,
}) => {
  const interfaces: InterfaceStatus[] = status?.interfaces ?? [];
  const list = interfaces.length > 0 ? interfaces : unavailable ? [] : defaultInterfaces();

  return (
    <div className="obs-interfaces">
      {list.length === 0 && (
        <p className="obs-empty-state" role="status">
          /activity/status is not answering yet — Telegram and Web Dashboard
          states will show here once the backend wires it up.
        </p>
      )}
      {list.map((face) => {
        const { state, live } = describeInterface(face);
        return (
          <div key={face.name} className="obs-interface-row" data-testid={`interface-${face.name}`}>
            <span className="obs-interface-icon" aria-hidden="true">
              {INTERFACE_ICON[face.name] ?? <Monitor size={15} />}
            </span>
            <span className="obs-interface-name">
              {INTERFACE_LABEL[face.name] ?? face.name}
            </span>
            <span
              className={`obs-live-dot ${live ? "" : "obs-live-dot--off"}`}
              role="img"
              aria-label={live ? "live" : "offline"}
            />
            <span
              className={`obs-interface-state ${
                live ? "obs-interface-state--live" : "obs-interface-state--off"
              }`}
            >
              {state}
            </span>
          </div>
        );
      })}
    </div>
  );
};

/** Fallback shown when the status endpoint is reachable but lists nothing. */
function defaultInterfaces(): InterfaceStatus[] {
  return [
    { name: "telegram", configured: false },
    { name: "web_dashboard", connected: true },
  ];
}

export default InterfacesPanel;
