import React from "react";
import {
  BrowserRouter,
  Navigate,
  Route,
  Routes,
} from "react-router-dom";
import LegacySafeguardApp from "./App";
import { DashboardPage } from "./pages/DashboardPage";
import { ObservabilityDashboardPage } from "./pages/ObservabilityDashboardPage";
import AgentLogsPage from "./pages/AgentLogsPage";
import { DashboardShell } from "./components/DashboardShell";
import { LoginPage } from "./pages/LoginPage";
import { OnboardingProfilePage } from "./pages/OnboardingProfilePage";
import { OnboardingVoicePage } from "./pages/OnboardingVoicePage";
import { useAdaptixStore } from "./store/useAdaptixStore";

const RequireAuth: React.FC<{ children: React.ReactElement }> = ({
  children,
}) => {
  const user = useAdaptixStore((s) => s.user);
  if (!user) {
    return <Navigate to="/login" replace />;
  }
  return children;
};

export const AdaptixRoutes: React.FC = () => {
  return (
    <Routes>
      <Route path="/" element={<Navigate to="/login" replace />} />
      <Route path="/login" element={<LoginPage />} />
      <Route path="/onboarding/2" element={<OnboardingProfilePage />} />
      <Route path="/onboarding/3" element={<OnboardingVoicePage />} />
      <Route
        path="/app"
        element={
          <RequireAuth>
            <DashboardShell />
          </RequireAuth>
        }
      >
        <Route index element={<ObservabilityDashboardPage />} />
        <Route path="logs" element={<AgentLogsPage />} />
        <Route path="tasks" element={<ObservabilityDashboardPage />} />
        <Route path="memory" element={<ObservabilityDashboardPage />} />
        <Route path="approvals" element={<ObservabilityDashboardPage />} />
        <Route path="security" element={<ObservabilityDashboardPage />} />
        <Route path="integrations" element={<ObservabilityDashboardPage />} />
        <Route path="settings" element={<ObservabilityDashboardPage />} />
      </Route>
      {/* Legacy chat dashboard, now wrapped by the shell-free /console route */}
      <Route
        path="/console"
        element={
          <RequireAuth>
            <DashboardPage />
          </RequireAuth>
        }
      />
      <Route path="/safeguard" element={<LegacySafeguardApp />} />
      <Route path="*" element={<Navigate to="/login" replace />} />
    </Routes>
  );
};

export const AdaptixApp: React.FC = () => {
  return (
    <BrowserRouter>
      <AdaptixRoutes />
    </BrowserRouter>
  );
};

export default AdaptixApp;
