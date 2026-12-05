import { useOutletContext } from "react-router-dom";
import type { ObservabilitySnapshot } from "./useObservability";

/** Default backend session shown in the top-bar session picker. */
export const DEFAULT_SESSION_ID = "atlas-telegram";

export const SESSION_SUGGESTIONS = [
  "atlas-telegram",
  "atlas-web",
  "atlas-voice",
  "adaptix-web",
];

/** Context DashboardShell passes through the <Outlet/> to its pages. */
export interface ObservabilityOutlet {
  sessionId: string;
  obs: ObservabilitySnapshot;
}

export function useObservabilityOutlet(): ObservabilityOutlet {
  return useOutletContext<ObservabilityOutlet>();
}
