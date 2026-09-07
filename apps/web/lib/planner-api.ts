import { apiRequest } from "./api-client";
import type { OrchestrationCheckpoint } from "./analysis-api";
import type { AgentRunState } from "./run-events";

export type PlanPath = { path: string; kind: "EXISTING" | "NEW"; reason: string };
export type PlanStep = {
  order: number;
  title: string;
  description: string;
  paths: PlanPath[];
  depends_on: number[];
};
export type ImplementationPlan = {
  schema_version: 1;
  objective: string;
  steps: PlanStep[];
  verification: { command: string; purpose: string }[];
  risks: string[];
  assumptions: string[];
};
export type PatchOperation = {
  operation: "ADD" | "MODIFY" | "DELETE";
  path: string;
  base_blob_sha: string | null;
  justification: string;
};
export type PlanningArtifact = {
  schema_version: 1;
  run_id: string;
  repository_id: string;
  checkpoint_id: string;
  generation: number;
  attempt: number;
  base_sha: string;
  repository_index_digest: string;
  context_digest: string;
  plan: ImplementationPlan;
  proposal: { schema_version: 1; summary: string; operations: PatchOperation[] };
  artifact_digest: string;
};
export type PlannerToolActivity = {
  sequence: number;
  execution_id: string;
  round_number: number;
  call_id: string;
  tool_name: string;
  status: "COMPLETED" | "REJECTED" | "FAILED";
  error_code: string | null;
  latency_ms: number;
  arguments_digest: string;
  result_digest: string | null;
  activity: Record<string, unknown>;
  created_at: string;
};
export type ProviderTelemetry = {
  provider: "openai";
  model: string;
  latency_ms: number;
  request_id: string | null;
  response_id: string | null;
  usage: {
    input_tokens: number | null;
    cached_input_tokens: number | null;
    cache_write_tokens: number | null;
    output_tokens: number | null;
    reasoning_tokens: number | null;
    total_tokens: number | null;
  };
  estimated_cost: { amount_usd: string; pricing_source: "configured_environment" } | null;
};
export type PlannerModelActivity = {
  round_number: number;
  execution_id: string;
  telemetry: ProviderTelemetry;
  recorded_at: string;
};
export type PlanningTimelineEvent = {
  event_id: string;
  event_name: string;
  sequence: number;
  occurred_at: string;
  stage: AgentRunState | null;
  payload: Record<string, unknown>;
};
export type PlanningWorkspace = {
  run_id: string;
  repository_id: string;
  state: AgentRunState;
  run_version: number;
  current_step: string | null;
  cancel_requested: boolean;
  failure_code: string | null;
  failure_summary: string | null;
  checkpoints: OrchestrationCheckpoint[];
  artifact: PlanningArtifact | null;
  artifact_created_at: string | null;
  tool_activity: PlannerToolActivity[];
  model_activity: PlannerModelActivity[];
  timeline: PlanningTimelineEvent[];
  history_truncated: boolean;
};

export const plannerApi = {
  workspace: (runId: string, signal?: AbortSignal) =>
    apiRequest<PlanningWorkspace>(`/api/v1/runs/${runId}/planning-workspace`, { signal }),
};
