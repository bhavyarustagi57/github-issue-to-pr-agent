import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ExecutionWorkspace } from "../components/execution-workspace";
import { reconcileExecution, type ExecutionWorkspace as History, type ExecutionAttempt, type ExecutionCommand } from "../lib/execution-api";
import "./setup";

const command = (values: Partial<ExecutionCommand> = {}): ExecutionCommand => ({
  id: "command-1", sequence: 1, kind: "TEST", argv: ["npm", "test"], cwd: ".",
  classification: "SAFE_DEFAULT", scope: "FULL", status: "COMPLETED", result: "PASS",
  started_at: "2026-09-04T10:00:00Z", completed_at: "2026-09-04T10:00:01Z", duration_ms: 1000,
  exit_code: 0, timed_out: false, output_truncated: false, failure_code: null,
  stdout_bytes: 5, stderr_bytes: 0, stdout: "okay\n", stderr: "", excerpt_truncated: false, ...values,
});
const attempt = (values: Partial<ExecutionAttempt> = {}): ExecutionAttempt => ({
  id: "attempt-1", implementation_attempt_id: "implementation-1", parent_id: null,
  generation: 3, delivery: 1, repair_number: 0, stage: "VERIFYING", status: "COMPLETED", result: "PASS",
  started_at: null, completed_at: null, stop_code: null, target_status: "NOT_IDENTIFIABLE",
  full_suite_passed: true, diagnosis_summary: null, confidence: null, repairable: null,
  affected_files: [], commands: [command()], ...values,
});
const history = (values: Partial<History> = {}): History => ({
  run_id: "run-1", repository_id: "repository-1", state: "PREPARING_REVIEW", run_version: 9,
  event_sequence: 20, cancel_requested: false, failure_code: null, attempts: [attempt()],
  history_truncated: false, full_suite_passed: true, ...values,
});
function show(data: History, onCancel = vi.fn()) {
  return render(<ExecutionWorkspace history={data} problem={null} state={data.state}
    onRefresh={vi.fn()} onCancel={onCancel} busy={false} />);
}

describe("Phase 6 execution evidence", () => {
  it("presents full success as a handoff, not completion, approval or a shell", () => {
    show(history());
    expect(screen.getByText("PREPARING_REVIEW")).toBeInTheDocument();
    expect(screen.getByText(/Review preparation is next; no approval/)).toBeInTheDocument();
    expect(screen.getByText("FULL · TEST")).toBeInTheDocument();
    expect(screen.getByText(/exit 0 · 1000 ms/)).toBeInTheDocument();
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /approve|create pull request|run command/i })).not.toBeInTheDocument();
  });
  it("renders real stdout and stderr as inert text and represents empty output", () => {
    const { container } = show(history({ attempts: [attempt({ commands: [command({ stdout: '<script>bad()</script>\n', stderr: "test failure\n", stderr_bytes: 13 })] })] }));
    expect(container.querySelector("script")).toBeNull();
    expect(screen.getByText('<script>bad()</script>')).toBeInTheDocument();
    expect(screen.getByText("test failure")).toBeInTheDocument();
  });
  it.each([
    ["SANDBOX_COMMAND_POLICY_DENIED", "Policy denied execution"],
    ["VERIFICATION_SANDBOX_UNAVAILABLE", "Sandbox infrastructure was unavailable"],
    ["MAX_REPAIR_ATTEMPTS_REACHED", "bounded repair budget was exhausted"],
    ["LOW_REPAIR_CONFIDENCE", "below the required threshold"],
    ["REPEATED_FAILURE", "normalized failure repeated"],
  ])("shows safe stop %s", (code, description) => {
    show(history({ state: "FAILED", full_suite_passed: false, failure_code: code }));
    expect(screen.getByText(new RegExp(description))).toBeInTheDocument();
  });
  it("shows timeout and truncation without making a zero exit look successful", () => {
    show(history({ state: "FAILED", full_suite_passed: false, attempts: [attempt({ result: "BLOCKED", full_suite_passed: false, commands: [command({ result: "BLOCKED", timed_out: true, output_truncated: true, stdout: "", stdout_bytes: 0 })] })] }));
    expect(screen.getByText("Timed out")).toBeInTheDocument();
    expect(screen.getByText(/Output truncated/)).toBeInTheDocument();
    expect(screen.getByText("No stdout recorded.")).toBeInTheDocument();
  });
  it("preserves repair lineage, confidence and targeted versus full results", () => {
    show(history({ attempts: [
      attempt({ id: "failed", result: "FAIL", full_suite_passed: false, commands: [] }),
      attempt({ id: "repair", parent_id: "failed", stage: "REPAIRING", repair_number: 1, confidence: .85, repairable: true, diagnosis_summary: "Correct the value", affected_files: ["src/value.js"], commands: [] }),
      attempt({ id: "verified", parent_id: "repair", repair_number: 1, commands: [command({ id: "target", scope: "TARGETED" }), command({ id: "full", sequence: 2 })] }),
    ] }));
    expect(screen.getByText("Repair attempt 1")).toBeInTheDocument();
    expect(screen.getByText(/Repair confidence: 85%/)).toBeInTheDocument();
    expect(screen.getByText("src/value.js")).toBeInTheDocument();
    expect(screen.getByText("TARGETED · TEST")).toBeInTheDocument();
    expect(screen.getByText("FULL · TEST")).toBeInTheDocument();
    expect(screen.getByText(/Applied; subsequent verification required/)).toBeInTheDocument();
  });
  it("bounds long output independently of the backend", () => {
    const data = history({ attempts: Array.from({ length: 40 }, (_, n) => attempt({ id: `attempt-${n}`, commands: [command({ id: `command-${n}`, stdout: "x".repeat(20000), stderr: "y".repeat(20000) })] })) });
    const { container } = show(data);
    const size = [...container.querySelectorAll("pre")].reduce((total, node) => total + (node.textContent?.length ?? 0), 0);
    expect(size).toBeLessThan(70000); // includes explicit omitted/empty markers
    expect(screen.getAllByText(/Output truncated/).length).toBeGreaterThan(0);
  });
  it("exposes cancellation through the existing action and never claims pending commands completed", async () => {
    const cancel = vi.fn();
    const data = history({ state: "REPAIRING", full_suite_passed: false });
    const view = show(data, cancel);
    await userEvent.click(screen.getByRole("button", { name: "Cancel run" }));
    expect(cancel).toHaveBeenCalledOnce();
    view.rerender(<ExecutionWorkspace history={history({ state: "CANCELLED" })} problem={null} state="CANCELLED" busy={false} onCancel={cancel} onRefresh={vi.fn()} />);
    expect(screen.getByText(/Cancellation is durable/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Cancel run" })).toBeNull();
  });
  it("replaces snapshots and rejects stale or cross-run completion races", () => {
    const current = history();
    expect(reconcileExecution(current, history({ run_version: 8 }), "run-1")).toBe(current);
    expect(reconcileExecution(current, history({ event_sequence: 19 }), "run-1")).toBe(current);
    expect(reconcileExecution(current, history({ run_id: "other" }), "run-1")).toBe(current);
    const replay = reconcileExecution(current, history(), "run-1");
    expect(replay?.attempts).toHaveLength(1);
    expect(replay?.attempts[0].commands).toHaveLength(1);
    expect(reconcileExecution(null, history(), "run-1")).toEqual(current);
  });
});
