import { apiRequest } from "./api-client";
import type { AgentRunState } from "./run-events";

export type ExecutionCommand = {
  id: string; sequence: number; kind: string; argv: string[]; cwd: ".";
  classification: string; scope: "INITIAL" | "INSTALL" | "TARGETED" | "FULL";
  status: string; result: string; started_at: string | null; completed_at: string | null;
  duration_ms: number | null; exit_code: number | null; timed_out: boolean;
  output_truncated: boolean; failure_code: string | null;
  stdout_bytes: number; stderr_bytes: number; stdout: string; stderr: string;
  excerpt_truncated: boolean;
};
export type ExecutionAttempt = {
  id: string; implementation_attempt_id: string; parent_id: string | null;
  generation: number; delivery: number; repair_number: number; stage: string;
  status: string; result: string | null; started_at: string | null; completed_at: string | null;
  stop_code: string | null; target_status: string | null; full_suite_passed: boolean;
  diagnosis_summary: string | null; confidence: number | null; repairable: boolean | null;
  affected_files: string[]; commands: ExecutionCommand[];
};
export type ExecutionWorkspace = {
  run_id: string; repository_id: string; state: AgentRunState; run_version: number;
  event_sequence: number; cancel_requested: boolean; failure_code: string | null;
  attempts: ExecutionAttempt[]; history_truncated: boolean; full_suite_passed: boolean;
};
export const executionApi = {
  workspace: (runId: string, signal?: AbortSignal) =>
    apiRequest<ExecutionWorkspace>(`/api/v1/runs/${encodeURIComponent(runId)}/execution-workspace`, { signal }),
};

export function reconcileExecution(current: ExecutionWorkspace | null, next: ExecutionWorkspace, runId: string) {
  if (next.run_id !== runId) return current;
  if (current?.run_id === runId && (next.run_version < current.run_version ||
      next.event_sequence < current.event_sequence)) return current;
  return next; // Replace canonical snapshots; never append replayed SSE output.
}
