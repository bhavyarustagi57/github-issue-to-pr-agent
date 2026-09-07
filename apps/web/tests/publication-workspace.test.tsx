import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { PublicationWorkspace } from "../components/publication-workspace";
import { publicationApi, reconcilePublication, safePullRequestUrl, type PublicationSnapshot } from "../lib/publication-api";
import type { ReviewView } from "../lib/review-api";
import "./setup";

vi.mock("../lib/publication-api", async original => ({ ...await original<typeof import("../lib/publication-api")>(), publicationApi: { start: vi.fn() } }));
const view: PublicationSnapshot = { run_id: "run-1", state: "WAITING_APPROVAL", run_version: 4, event_sequence: 6, operation: null };
const review: ReviewView = { ...view, artifact_id: "artifact", artifact: null, frozen_at: null, decision_eligible: false,
  decisions: [{ id: "approval", actor_user_id: "owner", review_artifact_id: "artifact", artifact_digest: "a".repeat(64), decision: "APPROVE", expected_run_version: 3, created_at: "2026-09-04T10:00:00Z" }] };
const operation = { id: "op", approval_id: "approval", review_artifact_id: "artifact", artifact_digest: "a".repeat(64), base_branch: "main", base_sha: "b".repeat(40), head_branch: "issue-to-pr/3-run", status: "PR_CREATED", confirmed_step: "PR_CREATED", commit_sha: "c".repeat(40), observed_base_sha: null, github_pr_id: 100, pr_number: 17, pr_url: "https://github.com/owner/repo/pull/17", last_error_code: null, last_reconciled_at: null };
const show = (data: PublicationSnapshot = view, evidence: ReviewView = review, refresh = vi.fn()) => render(<PublicationWorkspace view={data} review={evidence} problem={null} busy={false} onRefresh={refresh} onResume={vi.fn()} onCancel={vi.fn()} />);
beforeEach(() => { vi.clearAllMocks(); sessionStorage.clear(); });
describe("approved publication", () => {
  it("submits only canonical approval/version, reuses ambiguous retry key and refetches", async () => {
    vi.mocked(publicationApi.start).mockRejectedValue(new Error("Ambiguous response"));
    const refresh = vi.fn();
    show(view, review, refresh);
    const button = screen.getByRole("button", { name: "Create approved pull request" });
    await userEvent.click(button);
    await userEvent.click(button);
    const calls = vi.mocked(publicationApi.start).mock.calls;
    expect(calls[0].slice(0, 3)).toEqual(["run-1", "approval", 4]);
    expect(calls[0][3]).toBe(calls[1][3]);
    expect(refresh).toHaveBeenCalledTimes(2);
    expect(screen.queryByText("Pull request recorded")).toBeNull();
  });
  it.each(["REJECT", "missing", "foreign", "stale"])("blocks %s review state", state => {
    show(view, { ...review, decisions: state === "missing" ? [] : [{ ...review.decisions[0], decision: state === "REJECT" ? "REJECT" : "APPROVE" }], run_id: state === "foreign" ? "foreign" : view.run_id, run_version: state === "stale" ? 3 : 4 });
    expect(screen.queryByRole("button", { name: "Create approved pull request" })).toBeNull();
  });
  it("reconstructs only durable success and keeps untrusted checkpoint text inert", () => {
    const { container } = show({ ...view, state: "COMPLETED", operation: { ...operation, head_branch: "<script>bad()</script>" } });
    expect(screen.getByRole("link", { name: "Open pull request #17" })).toHaveAttribute("href", operation.pr_url);
    expect(container.querySelector("script")).toBeNull();
    expect(screen.getByText("Pull request recorded")).toBeInTheDocument();
    expect(screen.getByRole("list", { name: "Durable GitHub publication progress" })).toBeInTheDocument();
    expect(screen.getAllByText("Confirmed durably")).toHaveLength(5);
    expect(screen.getByText(/Pull request #17 is ready for review/)).toBeInTheDocument();
  });
  it("shows stale-base and uncertain publication without inventing completion", () => {
    show({ ...view, state: "BLOCKED_STALE_BASE", operation: { ...operation, pr_url: null, pr_number: null, status: "BLOCKED_STALE_BASE" } });
    expect(screen.getByRole("status")).toHaveTextContent("Base branch changed");
    expect(screen.queryByRole("link")).toBeNull();
  });
  it("rejects stale/foreign snapshots and unsafe PR links", () => {
    expect(reconcilePublication(view, { ...view, run_version: 3 }, view.run_id)).toBe(view);
    expect(reconcilePublication(view, { ...view, event_sequence: 5 }, view.run_id)).toBe(view);
    expect(reconcilePublication(view, { ...view, run_id: "foreign" }, view.run_id)).toBe(view);
    expect(safePullRequestUrl("javascript:alert(1)", 17)).toBeNull();
    expect(safePullRequestUrl("https://github.com.evil.test/o/r/pull/17", 17)).toBeNull();
  });
});
