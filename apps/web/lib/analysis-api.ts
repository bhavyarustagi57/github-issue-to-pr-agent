import { apiRequest, type ApiResult } from "./api-client";

export type AnalysisStatus = "PENDING" | "RUNNING" | "READY" | "PARTIAL" | "FAILED" | "CANCELLED";
export type OrchestrationCheckpointStatus =
  | "PENDING" | "RUNNING" | "COMPLETED" | "RETRYABLE_FAILED"
  | "FAILED" | "CANCELLED" | "WAITING_CAPABILITY";

export type OrchestrationCheckpoint = {
  checkpoint_id: string;
  stage: string;
  generation: number;
  attempt: number;
  run_version: number;
  status: OrchestrationCheckpointStatus;
  work_completed: boolean;
  retryable: boolean;
  error_code: string | null;
  metadata: { schema_version: 1; capability: string; detail_code: string | null };
  created_at: string;
  updated_at: string;
  started_at: string | null;
  completed_at: string | null;
};

export type LanguageSummary = { language: string; file_count: number; bytes_indexed: number };
export type FrameworkEvidence = { framework: string; evidence_paths: string[] };
export type IndexArtifact = {
  analyzer_version: "repository-index-v1";
  preparation_id: string;
  repository_id: string;
  base_sha: string;
  status: "COMPLETE" | "PARTIAL";
  structure: {
    languages: LanguageSummary[];
    frameworks: FrameworkEvidence[];
    manifest_paths: string[];
    config_paths: string[];
    source_directories: string[];
    test_directories: string[];
    package_roots: string[];
    workspace_like: boolean;
    workspace_evidence: string[];
  };
  statistics: {
    tree_entries_discovered: number;
    files_indexed: number;
    bytes_indexed: number;
    gitignored_files: number;
    noise_files_excluded: number;
    binary_files_skipped: number;
    oversized_files_skipped: number;
    unreadable_files_skipped: number;
    provider_reads: number;
    limit_reasons: string[];
  };
  content_digest: string;
};

export type RankedContextCandidate = {
  path: string;
  rank: number;
  relevance_score: number;
  confidence: "NONE" | "LOW" | "MEDIUM" | "HIGH";
  confidence_score: number;
  relevance_reason: string;
  selected: boolean;
  expanded: boolean;
  estimated_bytes: number;
  estimated_tokens: number;
};

export type ContextArtifact = {
  strategy_version: "issue-context-v1";
  preparation_id: string;
  repository_id: string;
  base_sha: string;
  status: "COMPLETE" | "PARTIAL";
  weak_evidence: boolean;
  partial_reasons: string[];
  ranked_candidates: RankedContextCandidate[];
  budget: {
    max_files: number;
    max_bytes: number;
    max_estimated_tokens: number;
    files_considered: number;
    candidates_ranked: number;
    files_selected: number;
    files_excluded_by_budget: number;
    selected_bytes: number;
    selected_estimated_tokens: number;
    truncated: boolean;
  };
  result_digest: string;
};

export type AnalysisRun = {
  run_id: string;
  state: string;
  run_version: number;
  orchestration_generation: number;
  orchestration_checkpoint: OrchestrationCheckpoint | null;
  current_step: string | null;
  analysis_status: AnalysisStatus;
  analysis_stage: string;
  analysis_version: number;
  attempt: number;
  max_attempts: number;
  repository: { id: string; owner: string; name: string; is_private: boolean };
  issue: {
    preparation_id: string;
    github_issue_id: number;
    number: number;
    title: string;
    base_branch: string;
    base_sha: string;
  };
  index: IndexArtifact | null;
  context: ContextArtifact | null;
  failure_code: string | null;
  failure_summary: string | null;
  cancel_requested: boolean;
  created_at: string;
  updated_at: string;
  started_at: string | null;
  completed_at: string | null;
};

export const analysisApi = {
  create: (preparationId: string, idempotencyKey: string, signal?: AbortSignal): Promise<ApiResult<AnalysisRun>> =>
    apiRequest<AnalysisRun>("/api/v1/runs", {
      method: "POST",
      headers: { "Idempotency-Key": idempotencyKey },
      body: JSON.stringify({ preparation_id: preparationId }),
      signal,
    }),
  get: (runId: string, signal?: AbortSignal) =>
    apiRequest<AnalysisRun>(`/api/v1/runs/${runId}`, { signal }),
  retry: (runId: string, runVersion: number, signal?: AbortSignal) =>
    apiRequest<AnalysisRun>(`/api/v1/runs/${runId}/retry`, {
      method: "POST", headers: { "If-Match": String(runVersion) }, signal,
    }),
  resume: (runId: string, runVersion: number, signal?: AbortSignal) =>
    apiRequest<AnalysisRun>(`/api/v1/runs/${runId}/resume`, {
      method: "POST", headers: { "If-Match": String(runVersion) }, signal,
    }),
  cancel: (runId: string, runVersion: number, idempotencyKey: string, signal?: AbortSignal) =>
    apiRequest<AnalysisRun>(`/api/v1/runs/${runId}/cancel`, {
      method: "POST",
      headers: { "If-Match": String(runVersion), "Idempotency-Key": idempotencyKey },
      signal,
    }),
};
