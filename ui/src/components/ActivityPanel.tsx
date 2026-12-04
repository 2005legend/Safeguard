import React, { useState } from "react";

export interface ActivityEvent {
  id: string;
  timestamp: Date;
  type: "user_message" | "assistant_message" | "tool_execution" | "confirmation";
  content: string;
  metadata?: Record<string, unknown>;
}

export interface ActivityPanelProps {
  events: ActivityEvent[];
  maxEvents?: number;
}

export const ActivityPanel: React.FC<ActivityPanelProps> = ({
  events,
  maxEvents = 50,
}) => {
  const [isExpanded, setIsExpanded] = useState(true);
  const displayEvents = events.slice(-maxEvents).reverse();

  const getEventIcon = (type: ActivityEvent["type"]): string => {
    switch (type) {
      case "user_message":
        return "👤";
      case "assistant_message":
        return "🤖";
      case "tool_execution":
        return "🔧";
      case "confirmation":
        return "✅";
    }
  };

  const getEventColor = (type: ActivityEvent["type"]): string => {
    switch (type) {
      case "user_message":
        return "#2196F3";
      case "assistant_message":
        return "#4CAF50";
      case "tool_execution":
        return "#FF9800";
      case "confirmation":
        return "#9C27B0";
    }
  };

  const formatTimestamp = (date: Date): string => {
    const diffMs = Date.now() - date.getTime();
    const diffMins = Math.floor(diffMs / 60000);
    if (diffMins < 1) return "Just now";
    if (diffMins < 60) return `${diffMins}m ago`;
    const diffHours = Math.floor(diffMins / 60);
    if (diffHours < 24) return `${diffHours}h ago`;
    return date.toLocaleDateString();
  };

  return (
    <div className="activity-panel">
      <div
        role="button"
        tabIndex={0}
        onClick={() => setIsExpanded(!isExpanded)}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") setIsExpanded(!isExpanded);
        }}
        className="activity-header"
      >
        <div className="activity-title-row">
          <span>📊</span>
          <h3>Activity Log</h3>
          <span className="activity-count">{events.length} events</span>
        </div>
        <span>{isExpanded ? "▼" : "▶"}</span>
      </div>

      {isExpanded && (
        <div className="activity-list">
          {displayEvents.length === 0 ? (
            <div className="activity-empty">No activity yet</div>
          ) : (
            displayEvents.map((event) => (
              <div
                key={event.id}
                className="activity-item"
                style={{ borderLeft: `4px solid ${getEventColor(event.type)}` }}
              >
                <div className="activity-item-meta">
                  <span>{getEventIcon(event.type)}</span>
                  <span className="activity-type">
                    {event.type.replace("_", " ").toUpperCase()}
                  </span>
                  <span className="activity-time">
                    {formatTimestamp(event.timestamp)}
                  </span>
                </div>
                <div className="activity-content">{event.content}</div>
                {event.metadata && Object.keys(event.metadata).length > 0 && (
                  <details className="activity-details">
                    <summary>View metadata</summary>
                    <pre>{JSON.stringify(event.metadata, null, 2)}</pre>
                  </details>
                )}
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
};
