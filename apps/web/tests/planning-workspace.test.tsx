import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { PlanningWorkspace, buildTimeline, describeFailure } from "../components/planning-workspace";
import type { AnalysisRun, OrchestrationCheckpoint } from "../lib/analysis-api";
import type { PlanningWorkspace as PlanningWorkspaceData } from "../lib/planner-api";
import "./setup";

const runId = "10000000-0000-4000-8000-000000000001";
const repositoryId = "20000000-0000-4000-8000-000000000002";
const checkpointId = "30000000-0000-4000-8000-000000000003";
const executionId = "40000000-0000-4000-8000-000000000004";

function checkpoint(overrides: Partial<OrchestrationCheckpoint> = {}): OrchestrationCheckpoint {
  return {
    checkpoint_id: checkpointId,
    stage: "PLANNING",
    generation: 1,
    attempt: 1,
    run_version: 3,
    status: "COMPLETED",
    work_completed: true,
    retryable: false,
    error_code: null,
    metadata: { schema_version: 1, capability: "planner", detail_code: "PLAN_READY" },
    created_at: "2026-09-03T10:00:00Z",
    updated_at: "2026-09-03T10:00:03Z",
    started_at: "2026-09-03T10:00:01Z",
    completed_at: "2026-09-03T10:00:03Z",
    ...overrides,
  };
}

function run(overrides: Partial<AnalysisRun> = {}): AnalysisRun {
  return {
    run_id: runId,
    state: "PLANNING",
    run_version: 4,
    orchestration_generation: 1,
    orchestration_checkpoint: checkpoint(),
    current_step: "PLAN_READY",
    analysis_status: "READY",
    analysis_stage: "ANALYSIS_READY",
    analysis_version: 4,
    attempt: 1,
    max_attempts: 3,
    repository: { id: repositoryId, owner: "octocat", name: "agent", is_private: true },
    issue: { preparation_id: executionId, github_issue_id: 7, number: 7, title: "Fix widget", base_branch: "main", base_sha: "a".repeat(40) },
    index: {
      analyzer_version: "repository-index-v1", preparation_id: executionId, repository_id: repositoryId,
      base_sha: "a".repeat(40), status: "COMPLETE",
      structure: { languages: [{ language: "TypeScript", file_count: 3, bytes_indexed: 300 }], frameworks: [{ framework: "React", evidence_paths: ["package.json"] }], manifest_paths: ["package.json"], config_paths: ["tsconfig.json"], source_directories: ["src"], test_directories: ["tests"], package_roots: [""], workspace_like: false, workspace_evidence: [] },
      statistics: { tree_entries_discovered: 4, files_indexed: 3, bytes_indexed: 300, gitignored_files: 0, noise_files_excluded: 0, binary_files_skipped: 0, oversized_files_skipped: 0, unreadable_files_skipped: 0, provider_reads: 4, limit_reasons: [] },
      content_digest: "b".repeat(64),
    },
    context: {
      strategy_version: "issue-context-v1", preparation_id: executionId, repository_id: repositoryId,
      base_sha: "a".repeat(40), status: "COMPLETE", weak_evidence: false, partial_reasons: [],
      ranked_candidates: [{ path: "src/widget.ts", rank: 1, relevance_score: 500, confidence: "HIGH", confidence_score: .9, relevance_reason: "Defines the affected widget.", selected: true, expanded: false, estimated_bytes: 100, estimated_tokens: 25 }],
      budget: { max_files: 12, max_bytes: 524288, max_estimated_tokens: 131072, files_considered: 3, candidates_ranked: 3, files_selected: 1, files_excluded_by_budget: 0, selected_bytes: 100, selected_estimated_tokens: 25, truncated: false }, result_digest: "c".repeat(64),
    },
    failure_code: null, failure_summary: null, cancel_requested: false,
    created_at: "2026-09-03T10:00:00Z", updated_at: "2026-09-03T10:00:03Z", started_at: "2026-09-03T10:00:00Z", completed_at: "2026-09-03T10:00:03Z",
    ...overrides,
  };
}

function workspace(overrides: Partial<PlanningWorkspaceData> = {}): PlanningWorkspaceData {
  return {
    run_id: runId, repository_id: repositoryId, state: "PLANNING", run_version: 4,
    current_step: "PLAN_READY", cancel_requested: false, failure_code: null, failure_summary: null,
    checkpoints: [checkpoint()],
    artifact: {
      schema_version: 1, run_id: runId, repository_id: repositoryId, checkpoint_id: checkpointId,
      generation: 1, attempt: 1, base_sha: "a".repeat(40), repository_index_digest: "b".repeat(64), context_digest: "c".repeat(64), artifact_digest: "d".repeat(64),
      plan: { schema_version: 1, objective: "Repair the widget behavior.", steps: [{ order: 1, title: "Update widget", description: "Change the bounded source and test.", paths: [{ path: "src/widget.ts", kind: "EXISTING", reason: "Affected implementation" }, { path: "tests/widget.test.ts", kind: "NEW", reason: "Regression coverage" }], depends_on: [] }], verification: [{ command: "npm test", purpose: "Verify the widget" }], risks: ["Public behavior changes"], assumptions: ["Existing API remains stable"] },
      proposal: { schema_version: 1, summary: "Update widget and add its test.", operations: [{ operation: "MODIFY", path: "src/widget.ts", base_blob_sha: "e".repeat(40), justification: "Fix behavior" }, { operation: "ADD", path: "tests/widget.test.ts", base_blob_sha: null, justification: "Cover regression" }] },
    },
    artifact_created_at: "2026-09-03T10:00:03Z",
    tool_activity: [{ sequence: 1, execution_id: executionId, round_number: 1, call_id: "read", tool_name: "read_repository_file", status: "COMPLETED", error_code: null, latency_ms: 8, arguments_digest: "f".repeat(64), result_digest: "1".repeat(64), activity: { path: "src/widget.ts", returned_characters: 100 }, created_at: "2026-09-03T10:00:02Z" }],
    model_activity: [{ round_number: 1, execution_id: executionId, recorded_at: "2026-09-03T10:00:01Z", telemetry: { provider: "openai", model: "fixture-model", latency_ms: 20, request_id: null, response_id: null, usage: { input_tokens: 10, cached_input_tokens: 2, cache_write_tokens: 0, output_tokens: 5, reasoning_tokens: 1, total_tokens: 15 }, estimated_cost: null } }],
    timeline: [{ event_id: "evt_10000000000040008000000000000001", event_name: "plan.ready", sequence: 9, occurred_at: "2026-09-03T10:00:03Z", stage: "PLANNING", payload: { status: "COMPLETED", detail_code: "PLAN_READY" } }],
    history_truncated: false,
    ...overrides,
  };
}

const noop = () => undefined;

describe("Phase 5 planning workspace", () => {
  it("renders canonical context, plan, unapplied proposal, safe activity, telemetry, and timeline", () => {
    render(<PlanningWorkspace run={run()} workspace={workspace()} loading={false} problem={null} connection="connected" streamProblem={null} mutating={false} onRefresh={noop} onResume={noop} onCancel={noop} />);
    expect(screen.getByText("Plan ready")).toBeInTheDocument();
    expect(screen.getByText("Repair the widget behavior.")).toBeInTheDocument();
    expect(screen.getAllByText("tests/widget.test.ts")).toHaveLength(2);
    expect(screen.getAllByText("Read repository file")).toHaveLength(2);
    expect(screen.getAllByText(/fixture-model/).length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText(/Unavailable — pricing was not configured/)).toBeInTheDocument();
    expect(screen.getByText("plan ready")).toBeInTheDocument();
    expect("replacement_content" in workspace().artifact!.proposal.operations[0]).toBe(false);
    expect(screen.getByText(/Proposal only — no repository file was changed/)).toBeInTheDocument();
  });

  it.each([
    ["PROVIDER_STRUCTURED_OUTPUT_INVALID", "malformed structured output"],
    ["PLANNER_EXISTING_PATH_NOT_FOUND", "not present in the immutable repository index"],
    ["PLANNER_REPOSITORY_READ_FAILED", "repository read failed"],
    ["PROVIDER_CONTEXT_LIMIT", "exceeded the provider context limit"],
  ])("presents normalized terminal failure %s without a fake plan", (code, message) => {
    const failedRun = run({ state: "FAILED", current_step: "PLANNING_FAILED", failure_code: code, failure_summary: "safe summary", orchestration_checkpoint: checkpoint({ status: "FAILED", work_completed: false, error_code: code, metadata: { schema_version: 1, capability: "planner", detail_code: code } }) });
    render(<PlanningWorkspace run={failedRun} workspace={workspace({ state: "FAILED", current_step: "PLANNING_FAILED", failure_code: code, failure_summary: "safe summary", artifact: null, artifact_created_at: null, checkpoints: [failedRun.orchestration_checkpoint!] })} loading={false} problem={null} connection="connected" streamProblem={null} mutating={false} onRefresh={noop} onResume={noop} onCancel={noop} />);
    expect(screen.getByText(message, { exact: false })).toBeInTheDocument();
    expect(screen.getByText("No validated plan was accepted.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /retry/i })).not.toBeInTheDocument();
  });

  it("shows provider timeout as an observable canonical retry, not a frontend retry loop", () => {
    const retrying = checkpoint({ status: "RETRYABLE_FAILED", retryable: true, work_completed: false, attempt: 2, error_code: "PROVIDER_TIMEOUT", metadata: { schema_version: 1, capability: "planner", detail_code: "PROVIDER_TIMEOUT" } });
    render(<PlanningWorkspace run={run({ current_step: "PLANNING", orchestration_checkpoint: retrying })} workspace={workspace({ artifact: null, artifact_created_at: null, current_step: "PLANNING", checkpoints: [retrying] })} loading={false} problem={null} connection="reconnecting" streamProblem={null} mutating={false} onRefresh={noop} onResume={noop} onCancel={noop} />);
    expect(screen.getByText("Retrying planning")).toBeInTheDocument();
    expect(screen.getByText(/attempt 2/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /retry/i })).not.toBeInTheDocument();
  });

  it("shows durable cancellation and never exposes recovery controls", () => {
    const cancelled = checkpoint({ status: "CANCELLED", work_completed: false, error_code: "USER_CANCELLED", metadata: { schema_version: 1, capability: "planner", detail_code: "USER_CANCELLED" } });
    render(<PlanningWorkspace run={run({ state: "CANCELLED", current_step: "ORCHESTRATION_CANCELLED", cancel_requested: true, orchestration_checkpoint: cancelled })} workspace={workspace({ state: "CANCELLED", current_step: "ORCHESTRATION_CANCELLED", cancel_requested: true, artifact: null, artifact_created_at: null, checkpoints: [cancelled] })} loading={false} problem={null} connection="connected" streamProblem={null} mutating={false} onRefresh={noop} onResume={noop} onCancel={noop} />);
    expect(screen.getByText("Cancelled")).toBeInTheDocument();
    expect(screen.getByText(/late work cannot publish a plan/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /resume|cancel planning/i })).not.toBeInTheDocument();
  });

  it("builds a stable durable timeline without duplicate client-generated entries", () => {
    const value = workspace();
    const timeline = buildTimeline([value.timeline[0], value.timeline[0]], value.model_activity, value.tool_activity);
    expect(timeline.map((item) => item.id)).toEqual([
      `model:${executionId}:1`, `tool:${executionId}:1`,
      "evt_10000000000040008000000000000001",
    ]);
    expect(describeFailure("PROVIDER_CONTEXT_LIMIT", null)).toMatch(/context limit/);
  });

  it("labels unavailable token and pricing telemetry instead of fabricating zero values", () => {
    const value = workspace();
    const model = value.model_activity[0];
    render(<PlanningWorkspace run={run()} workspace={workspace({ model_activity: [{ ...model, telemetry: { ...model.telemetry, usage: { input_tokens: null, cached_input_tokens: null, cache_write_tokens: null, output_tokens: null, reasoning_tokens: null, total_tokens: null } } }] })} loading={false} problem={null} connection="connected" streamProblem={null} mutating={false} onRefresh={noop} onResume={noop} onCancel={noop} />);
    expect(screen.getAllByText("Unavailable")).toHaveLength(5);
    expect(screen.queryByText("0")).not.toBeInTheDocument();
    expect(screen.getByText(/Unavailable — pricing was not configured/)).toBeInTheDocument();
  });
});
