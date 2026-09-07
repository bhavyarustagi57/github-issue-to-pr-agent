import { apiRequest } from "./api-client";
import type { AgentRunState } from "./run-events";

export type ReviewArtifact = {
  schema_version: 1; run_id: string; repository_id: string; preparation_id: string;
  planning_artifact_id: string; implementation_attempt_id: string; verification_attempt_id: string;
  base_sha: string; workspace_digest: string; artifact_digest: string;
  repair_ids: string[]; command_ids: string[];
  files: { path: string; before: string | null; after: string | null; mode: string; diff: string }[];
};
export type ReviewDecision = {
  id: string; actor_user_id: string; review_artifact_id: string; artifact_digest: string;
  decision: "APPROVE" | "REJECT"; expected_run_version: number; created_at: string;
};
export type ReviewView = {
  run_id: string; state: AgentRunState; run_version: number; event_sequence: number;
  artifact_id: string | null; artifact: ReviewArtifact | null; frozen_at: string | null;
  decisions: ReviewDecision[]; decision_eligible: boolean;
};
export const reviewApi = {
  get: (runId: string, signal?: AbortSignal) => apiRequest<ReviewView>(`/api/v1/runs/${encodeURIComponent(runId)}/review-artifact`, { signal }),
  decide: (view: ReviewView, decision: "APPROVE" | "REJECT", key: string) => apiRequest<ReviewDecision>(
    `/api/v1/runs/${encodeURIComponent(view.run_id)}/decisions`, {
      method: "POST", headers: { "If-Match": String(view.run_version), "Idempotency-Key": key },
      body: JSON.stringify({ review_artifact_id: view.artifact_id, artifact_digest: view.artifact?.artifact_digest, decision }),
    }),
};
export function reconcileReview(current: ReviewView | null, next: ReviewView, runId: string) {
  if (next.run_id !== runId || (next.artifact && next.artifact.run_id !== runId)) return current;
  if (current?.run_id === runId && (next.run_version < current.run_version || next.event_sequence < current.event_sequence)) return current;
  return next;
}
