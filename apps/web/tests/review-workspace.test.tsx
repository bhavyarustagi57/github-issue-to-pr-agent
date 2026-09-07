import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ReviewWorkspace } from "../components/review-workspace";
import { reconcileReview, reviewApi, type ReviewView } from "../lib/review-api";
import "./setup";

vi.mock("../lib/review-api", async importOriginal => {
  const original = await importOriginal<typeof import("../lib/review-api")>();
  return { ...original, reviewApi: { ...original.reviewApi, decide: vi.fn() } };
});
const view = (overrides: Partial<ReviewView> = {}): ReviewView => ({
  run_id: "run-1", state: "WAITING_APPROVAL", run_version: 10, event_sequence: 22,
  artifact_id: "artifact-1", frozen_at: "2026-09-04T10:00:00Z", decisions: [], decision_eligible: true,
  artifact: { schema_version: 1, run_id: "run-1", repository_id: "repo-1", preparation_id: "prep-1",
    planning_artifact_id: "plan-1", implementation_attempt_id: "impl-1", verification_attempt_id: "verify-1",
    base_sha: "a".repeat(40), artifact_digest: "b".repeat(64), workspace_digest: "c".repeat(64),
    repair_ids: ["repair-1"], command_ids: ["command-1"],
    files: [{ path: "src/test.ts", before: "old\n", after: "<script>bad()</script>\n", mode: "100644", diff: "+<script>bad()</script>\n" }],
  }, ...overrides,
});
const show = (data: ReviewView | null = view(), refresh = vi.fn()) => render(<ReviewWorkspace view={data} problem={null} busy={false} onRefresh={refresh} onResume={vi.fn()} onCancel={vi.fn()} />);

beforeEach(() => { vi.clearAllMocks(); window.sessionStorage.clear(); });
describe("canonical human review", () => {
  it("renders exact inert diff, verification and repair association", () => {
    const { container } = show();
    expect(container.querySelector("script")).toBeNull();
    expect(screen.getByLabelText("Diff for src/test.ts")).toHaveTextContent("+<script>bad()</script>");
    expect(screen.getByText(/PASS · 1 recorded commands/)).toBeInTheDocument();
    expect(screen.getByText("repair-1")).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Changed files" })).toHaveTextContent("src/test.ts");
    expect(screen.getByText("Human decision required")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /pull request|push|commit/i })).toBeNull();
  });
  it.each(["APPROVE", "REJECT"] as const)("submits exact %s binding then requests canonical reconstruction", async decision => {
    const refresh = vi.fn();
    vi.mocked(reviewApi.decide).mockResolvedValue({ data: { id: "decision-1", actor_user_id: "user-1", review_artifact_id: "artifact-1", artifact_digest: "b".repeat(64), decision, expected_run_version: 10, created_at: "2026-09-04T10:00:00Z" }, requestId: null });
    show(view(), refresh);
    await userEvent.click(screen.getByRole("button", { name: decision === "APPROVE" ? "Approve exact artifact" : "Reject artifact" }));
    expect(reviewApi.decide).toHaveBeenCalledWith(view(), decision, expect.stringMatching(/^review-/));
    expect(refresh).toHaveBeenCalledOnce();
    // No success is inferred from a local click or the response; the server snapshot owns it.
    expect(screen.queryByText(/Approval recorded|Rejection recorded/)).toBeNull();
  });
  it("reuses the request key on ambiguous retries and does not invent approval", async () => {
    vi.mocked(reviewApi.decide).mockRejectedValue(new Error("Network unavailable"));
    show();
    const button = screen.getByRole("button", { name: "Approve exact artifact" });
    await userEvent.click(button);
    await screen.findByRole("alert");
    await userEvent.click(button);
    expect(vi.mocked(reviewApi.decide).mock.calls[0][2]).toBe(vi.mocked(reviewApi.decide).mock.calls[1][2]);
    expect(screen.queryByText(/Approval recorded/)).toBeNull();
  });
  it("reconstructs a persisted approval and disables new decisions", () => {
    const data = view({ run_version: 11, decision_eligible: false, decisions: [{ id: "d", actor_user_id: "u", review_artifact_id: "artifact-1", artifact_digest: "b".repeat(64), decision: "APPROVE", expected_run_version: 10, created_at: "2026-09-04T10:00:00Z" }] });
    const rendered = show(data);
    expect(screen.getByText(/Approval recorded/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve exact artifact" })).toBeNull();
    rendered.unmount(); show(data);
    expect(screen.getByText(/Approval recorded/)).toBeInTheDocument();
  });
  it("blocks oversized reviews without silently truncating what can be approved", () => {
    const data = view();
    data.artifact!.files[0].diff = "x".repeat(2097153);
    show(data);
    expect(screen.getByRole("alert")).toHaveTextContent("exceeds display limits");
    expect(screen.queryByRole("button", { name: "Approve exact artifact" })).toBeNull();
  });
  it("retains empty/loading state and keyboard access", async () => {
    show(view({ artifact: null, artifact_id: null, state: "PREPARING_REVIEW", decision_eligible: false }));
    expect(screen.getByText(/No frozen review artifact/)).toBeInTheDocument();
    await userEvent.tab();
    await waitFor(() => expect(screen.getByRole("button", { name: "Refresh review" })).toHaveFocus());
  });
  it("rejects stale and foreign snapshots and replaces duplicate replay", () => {
    const current = view();
    expect(reconcileReview(current, view({ run_version: 9 }), "run-1")).toBe(current);
    expect(reconcileReview(current, view({ event_sequence: 21 }), "run-1")).toBe(current);
    expect(reconcileReview(current, view({ run_id: "foreign" }), "run-1")).toBe(current);
    expect(reconcileReview(current, view(), "run-1")?.artifact?.files).toHaveLength(1);
    expect(reconcileReview(null, view(), "run-1")).toEqual(current);
  });
});
