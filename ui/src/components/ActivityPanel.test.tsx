import { render, screen, fireEvent } from "@testing-library/react";
import { describe, it, expect } from "vitest";
import { ActivityPanel } from "./ActivityPanel";

describe("ActivityPanel", () => {
  it("renders empty state and expands event metadata", () => {
    const { rerender } = render(<ActivityPanel events={[]} />);
    expect(screen.getByText("No activity yet")).toBeInTheDocument();

    rerender(
      <ActivityPanel
        events={[
          {
            id: "1",
            timestamp: new Date(),
            type: "tool_execution",
            content: "Executed calculator",
            metadata: { result: 96 },
          },
        ]}
      />
    );

    expect(screen.getByText("1 events")).toBeInTheDocument();
    expect(screen.getByText("Executed calculator")).toBeInTheDocument();
    fireEvent.click(screen.getByText("View metadata"));
    expect(screen.getByText(/"result": 96/)).toBeInTheDocument();
  });
});
