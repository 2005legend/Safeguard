import React, { useMemo, useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import {
  BookLock,
  GitBranch,
  LayoutDashboard,
  ListChecks,
  LogOut,
  Menu,
  MemoryStick,
  MessageSquare,
  ScrollText,
  Settings,
  ShieldCheck,
  X,
} from "lucide-react";
import { useObservability } from "../hooks/useObservability";
import {
  SESSION_SUGGESTIONS,
  DEFAULT_SESSION_ID,
  type ObservabilityOutlet,
} from "../hooks/useObservabilityOutlet";
import { deriveDashboardStats } from "../utils/dashboardStats";
import { Logo } from "./Logo";
import { useAdaptixStore } from "../store/useAdaptixStore";
import { getInitials } from "../utils/sanitize";

export interface NavItem {
  to: string;
  label: string;
  icon: React.ReactNode;
  badge?: number;
}

export const DashboardShell: React.FC = () => {
  const navigate = useNavigate();
  const user = useAdaptixStore((s) => s.user);
  const logout = useAdaptixStore((s) => s.logout);
  const [sessionId, setSessionId] = useState(DEFAULT_SESSION_ID);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  const obs = useObservability(sessionId);
  const pendingApprovals = useMemo(
    () => deriveDashboardStats(obs.feed?.events ?? [], obs.audit).pendingApprovals,
    [obs.feed, obs.audit]
  );

  const nav: NavItem[] = [
    {
      to: "/app",
      label: "Dashboard",
      icon: <LayoutDashboard size={16} aria-hidden="true" />,
    },
    {
      to: "/app/logs",
      label: "Agent Logs",
      icon: <ScrollText size={16} aria-hidden="true" />,
    },
    {
      to: "/app/tasks",
      label: "Tasks",
      icon: <ListChecks size={16} aria-hidden="true" />,
    },
    {
      to: "/app/memory",
      label: "Memory",
      icon: <MemoryStick size={16} aria-hidden="true" />,
    },
    {
      to: "/app/approvals",
      label: "Approvals",
      icon: <ShieldCheck size={16} aria-hidden="true" />,
      badge: pendingApprovals,
    },
    {
      to: "/app/security",
      label: "Security",
      icon: <BookLock size={16} aria-hidden="true" />,
    },
    {
      to: "/app/integrations",
      label: "Integrations",
      icon: <GitBranch size={16} aria-hidden="true" />,
    },
    {
      to: "/app/settings",
      label: "Settings",
      icon: <Settings size={16} aria-hidden="true" />,
    },
  ];

  const displayName = user?.name || "User";
  const initials = getInitials(displayName);

  return (
    <div className="adx-scene">
      <div className="obs-shell">
        {/* LEFT SIDEBAR */}
        <aside
          className={`adx-sidebar obs-sidebar ${
            mobileNavOpen ? "adx-sidebar--open" : ""
          }`}
          aria-label="ADAPTIX dashboard navigation"
        >
          <div className="adx-sidebar-head">
            <Logo size={24} />
            <button
              type="button"
              className="adx-drawer-toggle adx-drawer-toggle--left"
              aria-label="Close sidebar"
              onClick={() => setMobileNavOpen(false)}
            >
              <X size={18} />
            </button>
          </div>

          <span className="obs-sidebar-title">Control Center</span>
          <nav className="obs-sidebar-nav" aria-label="Sections">
            {nav.map((item) => {
              const badge = item.badge;
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.to === "/app"}
                  className={({ isActive }) =>
                    `obs-nav-item ${isActive ? "obs-nav-item--active" : ""}`
                  }
                  onClick={() => setMobileNavOpen(false)}
                >
                  {item.icon}
                  <span>{item.label}</span>
                  {typeof badge === "number" && badge > 0 && (
                    <span className="obs-nav-badge" aria-label={`${badge} pending approvals`}>
                      {badge}
                    </span>
                  )}
                </NavLink>
              );
            })}
            <NavLink
              to="/console"
              className={({ isActive }) =>
                `obs-nav-item ${isActive ? "obs-nav-item--active" : ""}`
              }
              onClick={() => setMobileNavOpen(false)}
            >
              <MessageSquare size={16} aria-hidden="true" />
              <span>Chat Console</span>
            </NavLink>
          </nav>

          <div className="adx-user-card obs-user-card">
            <div className="adx-avatar-initials" aria-hidden="true">
              {initials}
            </div>
            <div style={{ minWidth: 0, flex: 1 }}>
              <div
                style={{
                  fontSize: "13.5px",
                  fontWeight: 600,
                  overflow: "hidden",
                  textOverflow: "ellipsis",
                  whiteSpace: "nowrap",
                }}
              >
                {displayName}
              </div>
              <div className="adx-online-meta">
                <span className="adx-online-dot" aria-hidden="true" />
                <span>Online</span>
              </div>
            </div>
            <button
              type="button"
              className="adx-icon-btn"
              aria-label="Sign out"
              title="Sign out"
              onClick={() => {
                logout();
                navigate("/login");
              }}
            >
              <LogOut size={16} aria-hidden="true" />
            </button>
          </div>
        </aside>

        {/* MAIN COLUMN */}
        <div className="obs-main">
          <header className="obs-topbar">
            <button
              type="button"
              className="adx-drawer-toggle adx-drawer-toggle--left obs-menu-btn"
              aria-label="Open navigation"
              onClick={() => setMobileNavOpen(true)}
            >
              <Menu size={18} />
            </button>

            <div className="adx-agent-pill" role="status">
              <span
                className={`adx-online-dot ${obs.status?.session_active === false ? "obs-online-dot--off" : ""}`}
                aria-hidden="true"
              />
              <span>
                {obs.status?.session_active === false ? "Session Idle" : "Session Active"}
              </span>
            </div>

            <div className="obs-session-picker">
              <label htmlFor="obs-session-id" className="adx-sr-only">
                Backend session id
              </label>
              <input
                id="obs-session-id"
                className="obs-session-input"
                type="text"
                list="obs-session-suggestions"
                value={sessionId}
                onChange={(e) => setSessionId(e.target.value.trim() || DEFAULT_SESSION_ID)}
                aria-label="Backend session id"
              />
              <datalist id="obs-session-suggestions">
                {SESSION_SUGGESTIONS.map((s) => (
                  <option key={s} value={s} />
                ))}
              </datalist>
            </div>
          </header>

          <div className="obs-main-scroll">
            <Outlet context={{ sessionId, obs } satisfies ObservabilityOutlet} />
          </div>
        </div>

        <div
          className={`adx-drawer-backdrop ${
            mobileNavOpen ? "adx-drawer-backdrop--visible" : ""
          }`}
          onClick={() => setMobileNavOpen(false)}
          aria-hidden="true"
        />
      </div>
    </div>
  );
};

export default DashboardShell;
