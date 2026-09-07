import { apiRequest } from "./api-client";
import type { AgentRunState } from "./run-events";

export type PublicationSnapshot = {
  run_id: string; state: AgentRunState; run_version: number; event_sequence: number;
  operation: null | {
    id: string; approval_id: string; review_artifact_id: string; artifact_digest: string;
    base_branch: string; base_sha: string; head_branch: string; status: string; confirmed_step: string;
    commit_sha: string | null; observed_base_sha: string | null;
    github_pr_id: number | null; pr_number: number | null; pr_url: string | null;
    last_error_code: string | null; last_reconciled_at: string | null;
  };
};
export const publicationApi = {
  get: (id: string, signal?: AbortSignal) => apiRequest<PublicationSnapshot>(`/api/v1/runs/${encodeURIComponent(id)}/pull-request`, { signal }),
  start: (id: string, approval: string, version: number, key: string) => apiRequest<PublicationSnapshot>(
    `/api/v1/runs/${encodeURIComponent(id)}/pull-request`, {
      method: "POST", headers: { "If-Match": String(version), "Idempotency-Key": key },
      body: JSON.stringify({ approval_id: approval }),
    }),
};
export function reconcilePublication(current: PublicationSnapshot | null, next: PublicationSnapshot, id: string) {
  if (next.run_id !== id || (current?.run_id === id && (next.run_version < current.run_version || next.event_sequence < current.event_sequence))) return current;
  return next;
}

export function safePullRequestUrl(value: string | null, number: number | null): string | null {
  if (!value || !number) return null;
  try {
    const url = new URL(value);
    return url.origin === "https://github.com" && !url.username && !url.password && !url.search && !url.hash && new RegExp(`^/[^/]+/[^/]+/pull/${number}$`).test(url.pathname) ? url.href : null;
  } catch { return null; }
}
