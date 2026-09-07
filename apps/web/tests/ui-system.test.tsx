import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { LifecycleStrip, LoadingSkeleton, Notice, StatusBadge } from "../components/ui-system";
import "./setup";

describe("shared Phase 8 presentation primitives", () => {
  it("pairs canonical state identity with a user-facing label and non-color marker", () => {
    const { container } = render(<LifecycleStrip state="WAITING_APPROVAL" />);
    expect(screen.getByRole("status")).toHaveTextContent("WAITING_APPROVAL");
    expect(screen.getByRole("status")).toHaveTextContent("Human approval required");
    expect(container.querySelector('[data-tone="approval"] .ui-icon')).toBeInTheDocument();
  });

  it("does not invent semantics for an unknown server state", () => {
    render(<LifecycleStrip state="FUTURE_STATE" />);
    expect(screen.getByRole("status")).toHaveTextContent("FUTURE_STATE");
    expect(screen.queryByText(/completed|success/i)).toBeNull();
  });

  it("exposes loading and failure semantics without relying on animation or color", () => {
    render(<><LoadingSkeleton label="Loading repository evidence" /><Notice title="Request failed" tone="error">Retry safely.</Notice><StatusBadge tone="warning">Partial</StatusBadge></>);
    expect(screen.getByRole("status")).toHaveTextContent("Loading repository evidence");
    expect(screen.getByRole("alert")).toHaveTextContent("Request failed");
    expect(screen.getByText("Partial")).toBeInTheDocument();
  });
});
