import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AnalysisPanel } from "../components/analysis-panel";
import { analysisApi, type AnalysisRun } from "../lib/analysis-api";
import { plannerApi, type PlanningWorkspace } from "../lib/planner-api";
import { executionApi } from "../lib/execution-api";
import { consumeRunEventStream } from "../lib/sse-client";
import type { RunEvent } from "../lib/run-events";
import "./setup";

vi.mock("../lib/analysis-api", async () => {
  const actual = await vi.importActual<typeof import("../lib/analysis-api")>("../lib/analysis-api");
  return { ...actual, analysisApi: { create: vi.fn(), get: vi.fn(), retry: vi.fn(), cancel: vi.fn() } };
});
vi.mock("../lib/sse-client", () => ({ consumeRunEventStream: vi.fn(() => new Promise(() => undefined)) }));
vi.mock("../lib/execution-api", async () => {
  const actual = await vi.importActual<typeof import("../lib/execution-api")>("../lib/execution-api");
  return { ...actual, executionApi: { workspace: vi.fn() } };
});
vi.mock("../lib/planner-api", async () => {
  const actual = await vi.importActual<typeof import("../lib/planner-api")>("../lib/planner-api");
  return { ...actual, plannerApi: { workspace: vi.fn() } };
});

const api = vi.mocked(analysisApi);
const consume = vi.mocked(consumeRunEventStream);
const planningApi = vi.mocked(plannerApi);
const runId = "10000000-0000-4000-8000-000000000001";
const preparationId = "20000000-0000-4000-8000-000000000002";

function analysis(overrides: Partial<AnalysisRun> = {}): AnalysisRun {
  return {
    run_id: runId,
    state: "ANALYZING",
    run_version: 2,
    orchestration_generation: 0,
    orchestration_checkpoint: null,
    current_step: "ANALYSIS_READY",
    analysis_status: "READY",
    analysis_stage: "ANALYSIS_READY",
    analysis_version: 4,
    attempt: 1,
    max_attempts: 3,
    repository: { id: "30000000-0000-4000-8000-000000000003", owner: "octocat", name: "github-agent-test", is_private: true },
    issue: { preparation_id: preparationId, github_issue_id: 7001, number: 1, title: "Update widgetIdentifier", base_branch: "main", base_sha: "a".repeat(40) },
    index: {
      analyzer_version: "repository-index-v1",
      preparation_id: preparationId,
      repository_id: "30000000-0000-4000-8000-000000000003",
      base_sha: "a".repeat(40),
      status: "COMPLETE",
      structure: {
        languages: [{ language: "TypeScript", file_count: 2, bytes_indexed: 120 }],
        frameworks: [{ framework: "React", evidence_paths: ["package.json"] }],
        manifest_paths: ["package.json"], config_paths: ["tsconfig.json"], source_directories: ["src"],
        test_directories: ["src"], package_roots: [""], workspace_like: false, workspace_evidence: [],
      },
      statistics: {
        tree_entries_discovered: 4, files_indexed: 2, bytes_indexed: 120, gitignored_files: 1,
        noise_files_excluded: 1, binary_files_skipped: 0, oversized_files_skipped: 0,
        unreadable_files_skipped: 0, provider_reads: 6, limit_reasons: [],
      },
      content_digest: "b".repeat(64),
    },
    context: {
      strategy_version: "issue-context-v1",
      preparation_id: preparationId,
      repository_id: "30000000-0000-4000-8000-000000000003",
      base_sha: "a".repeat(40),
      status: "COMPLETE",
      weak_evidence: false,
      partial_reasons: [],
      ranked_candidates: [
        { path: "src/widget.ts", rank: 1, relevance_score: 500, confidence: "MEDIUM", confidence_score: .714, relevance_reason: "This file defines an identifier named by the issue.", selected: true, expanded: false, estimated_bytes: 60, estimated_tokens: 15 },
        { path: "src/widget.test.ts", rank: 2, relevance_score: 240, confidence: "LOW", confidence_score: .343, relevance_reason: "It is a nearby source/test counterpart.", selected: true, expanded: true, estimated_bytes: 60, estimated_tokens: 15 },
      ],
      budget: { max_files: 12, max_bytes: 524288, max_estimated_tokens: 131072, files_considered: 2, candidates_ranked: 2, files_selected: 2, files_excluded_by_budget: 0, selected_bytes: 120, selected_estimated_tokens: 30, truncated: false },
      result_digest: "c".repeat(64),
    },
    failure_code: null,
    failure_summary: null,
    cancel_requested: false,
    created_at: "2026-09-01T10:00:00Z",
    updated_at: "2026-09-01T10:00:01Z",
    started_at: "2026-09-01T10:00:00Z",
    completed_at: "2026-09-01T10:00:01Z",
    ...overrides,
  };
}

function planningWorkspace(): PlanningWorkspace {
  return {
    run_id: runId,
    repository_id: "30000000-0000-4000-8000-000000000003",
    state: "PLANNING",
    run_version: 3,
    current_step: "PLANNING",
    cancel_requested: false,
    failure_code: null,
    failure_summary: null,
    checkpoints: [],
    artifact: null,
    artifact_created_at: null,
    tool_activity: [],
    model_activity: [],
    timeline: [],
    history_truncated: false,
  };
}

describe("Phase 4 repository analysis UI", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.history.replaceState({}, "", "/workspace");
    window.sessionStorage.clear();
    Object.defineProperty(globalThis.crypto, "randomUUID", { configurable: true, value: () => "40000000-0000-4000-8000-000000000004" });
    api.get.mockResolvedValue({ data: analysis(), requestId: null });
    planningApi.workspace.mockResolvedValue({ data: planningWorkspace(), requestId: null });
    vi.mocked(executionApi.workspace).mockResolvedValue({ data: {
      run_id: runId, repository_id: "30000000-0000-4000-8000-000000000003", state: "ANALYZING",
      run_version: 1, event_sequence: 0, cancel_requested: false, failure_code: null,
      attempts: [], full_suite_passed: false, history_truncated: false,
    }, requestId: null });
  });
  afterEach(() => window.history.replaceState({}, "", "/workspace"));

  it("starts from the immutable preparation and renders backend-derived index and context", async () => {
    api.create.mockResolvedValue({ data: analysis(), requestId: "req-analysis" });
    render(<AnalysisPanel preparationId={preparationId} />);
    await userEvent.click(screen.getByRole("button", { name: "Analyze prepared repository" }));

    expect(await screen.findByText("octocat/github-agent-test")).toBeInTheDocument();
    expect(screen.getByText("TypeScript · 2")).toBeInTheDocument();
    expect(screen.getAllByText("src/widget.ts").length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("src/widget.test.ts").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/Selected 2\/12 files/)).toBeInTheDocument();
    expect(api.create).toHaveBeenCalledWith(preparationId, expect.stringContaining("repository-analysis-"));
    expect(new URL(window.location.href).searchParams.get("run")).toBe(runId);
  });

  it("reconstructs canonical analysis on refresh and subscribes only as an accelerator", async () => {
    window.history.replaceState({}, "", `/workspace?run=${runId}`);
    render(<AnalysisPanel preparationId={null} />);

    expect(await screen.findByText("ANALYSIS READY")).toBeInTheDocument();
    expect(api.get).toHaveBeenCalledWith(runId, expect.any(AbortSignal));
    await waitFor(() => expect(consume).toHaveBeenCalledWith(expect.objectContaining({ runId })));
  });

  it("retains canonical state when SSE disconnects and reloads the workspace on demand", async () => {
    window.history.replaceState({}, "", `/workspace?run=${runId}`);
    render(<AnalysisPanel preparationId={null} />);
    expect(await screen.findByText("ANALYSIS READY")).toBeInTheDocument();
    await waitFor(() => expect(consume).toHaveBeenCalled());
    const handlers = consume.mock.calls.at(-1)![0];
    handlers.onError("Controlled stream disconnect.");
    expect(await screen.findByText("Live updates interrupted")).toBeInTheDocument();
    expect(screen.getByText("ANALYSIS READY")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Refresh canonical state" }));
    await waitFor(() => expect(api.get.mock.calls.length).toBeGreaterThanOrEqual(2));
  });

  it("reloads execution after live events and reconnect, ignoring duplicate and stale projections", async () => {
    window.history.replaceState({}, "", `/workspace?run=${runId}`);
    render(<AnalysisPanel preparationId={null} />);
    await screen.findByText("No execution attempts have been recorded.");
    const handlers = consume.mock.calls.at(-1)![0];
    const event: RunEvent = { name: "execution.output", envelope: {
      schema_version: 1, event_id: "evt_10000000000040008000000000000001", run_id: runId,
      sequence: 10, occurred_at: "2026-09-04T10:00:00Z", stage: "VERIFYING", payload: {
        implementation_attempt_id: preparationId, command_id: preparationId, command_sequence: 1,
        chunk_sequence: 1, stream: "stdout", content: "Must not become canonical UI output", byte_count: 5,
      },
    } };
    const previous = vi.mocked(executionApi.workspace).mock.calls.length;
    await act(async () => { handlers.onEvent(event); });
    await waitFor(() => expect(executionApi.workspace).toHaveBeenCalledTimes(previous + 1));
    await act(async () => {
      handlers.onEvent(event);
      handlers.onEvent({ ...event, envelope: { ...event.envelope, sequence: 9 } });
    });
    expect(executionApi.workspace).toHaveBeenCalledTimes(previous + 1);
    expect(screen.queryByText("Must not become canonical UI output")).toBeNull();
    await act(async () => { handlers.onConnection("connected", 1); });
    await waitFor(() => expect(executionApi.workspace).toHaveBeenCalledTimes(previous + 2));
  });

  it("keeps canonical run context visible when the planning projection is unavailable", async () => {
    planningApi.workspace.mockRejectedValue(new Error("Controlled plan endpoint failure."));
    window.history.replaceState({}, "", `/workspace?run=${runId}`);
    render(<AnalysisPanel preparationId={null} />);
    expect(await screen.findByText("Planning workspace unavailable")).toBeInTheDocument();
    expect(screen.getByText("ANALYSIS READY")).toBeInTheDocument();
    expect(screen.getByText("Controlled plan endpoint failure.")).toBeInTheDocument();
  });

  it("shows truthful partial and weak-evidence outcomes", async () => {
    const partial = analysis({
        analysis_status: "PARTIAL",
        index: { ...analysis().index!, status: "PARTIAL", statistics: { ...analysis().index!.statistics, limit_reasons: ["PROVIDER_TREE_TRUNCATED"] } },
        context: { ...analysis().context!, status: "PARTIAL", weak_evidence: true, partial_reasons: ["WEAK_ISSUE_EVIDENCE"] },
      });
    api.create.mockResolvedValue({ data: partial, requestId: null });
    api.get.mockResolvedValue({ data: partial, requestId: null });
    render(<AnalysisPanel preparationId={preparationId} />);
    await userEvent.click(screen.getByRole("button", { name: "Analyze prepared repository" }));

    expect(await screen.findByText(/Partial index: PROVIDER_TREE_TRUNCATED/)).toBeInTheDocument();
    expect(screen.getByText(/Issue evidence was weak/)).toBeInTheDocument();
  });

  it("exposes bounded recovery for a failed canonical attempt", async () => {
    const failed = analysis({ analysis_status: "FAILED", analysis_stage: "FAILED", failure_code: "GITHUB_AUTHORIZATION_REVOKED", failure_summary: "Repository analysis failed safely and can be retried.", index: null, context: null, completed_at: "2026-09-01T10:00:01Z" });
    api.create.mockResolvedValue({ data: failed, requestId: null });
    const retried = analysis({ analysis_status: "PENDING", analysis_stage: "QUEUED", attempt: 2, index: null, context: null });
    api.retry.mockResolvedValue({ data: retried, requestId: null });
    api.get.mockResolvedValueOnce({ data: failed, requestId: null }).mockResolvedValue({ data: retried, requestId: null });
    render(<AnalysisPanel preparationId={preparationId} />);
    await userEvent.click(screen.getByRole("button", { name: "Analyze prepared repository" }));
    await userEvent.click(await screen.findByRole("button", { name: "Retry analysis" }));

    expect(api.retry).toHaveBeenCalledWith(runId, 2);
    expect(await screen.findByText("Attempt 2/3 · canonical version 4")).toBeInTheDocument();
  });

  it("does not mislabel a repository-analysis failure as a planning failure", async () => {
    const failed = analysis({ state: "FAILED", analysis_status: "FAILED", analysis_stage: "FAILED", failure_code: "REPOSITORY_READ_FAILED", failure_summary: "Repository analysis failed safely.", index: null, context: null, completed_at: "2026-09-01T10:00:01Z" });
    api.create.mockResolvedValue({ data: failed, requestId: null });
    api.get.mockResolvedValue({ data: failed, requestId: null });
    render(<AnalysisPanel preparationId={preparationId} />);
    await userEvent.click(screen.getByRole("button", { name: "Analyze prepared repository" }));

    expect(await screen.findByText("REPOSITORY_READ_FAILED")).toBeInTheDocument();
    expect(screen.queryByText("Agent planning workspace")).not.toBeInTheDocument();
    expect(screen.queryByText("Planning failed")).not.toBeInTheDocument();
  });
});
