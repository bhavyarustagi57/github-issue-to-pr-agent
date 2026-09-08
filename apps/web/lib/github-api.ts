import { apiRequest, type ApiResult } from "./api-client";
import { getApiBaseUrl } from "./public-config";

export type PageMetadata = {
  next_cursor: string | null;
  has_more: boolean;
};

export type RateLimitMetadata = {
  remaining: number | null;
  reset_at: string | null;
};

export type SessionUser = {
  id: string;
  github_user_id: number;
  github_login: string;
  display_name: string | null;
};

export type SessionResponse = {
  authenticated: true;
  user: SessionUser;
  github_connected: boolean;
  installation_count: number;
};

export type RepositorySummary = {
  id: string;
  installation_id: string;
  owner: string;
  name: string;
  is_private: boolean;
  is_archived: boolean;
  default_branch: string;
  permissions: Record<string, boolean>;
  last_synced_at: string;
};

export type RepositoryListResponse = {
  items: RepositorySummary[];
  page: PageMetadata;
  rate_limit: RateLimitMetadata;
};

export type IssueSummary = {
  repository_id: string;
  github_issue_id: number;
  number: number;
  title: string;
  state: "open" | "closed";
  state_reason: string | null;
  author_login: string | null;
  labels: string[];
  is_locked: boolean;
  comments_count: number;
  created_at: string;
  updated_at: string;
  closed_at: string | null;
};

export type IssueDetail = IssueSummary & {
  body: string | null;
};

export type IssueListResponse = {
  items: IssueSummary[];
  page: PageMetadata;
  rate_limit: RateLimitMetadata;
};

export type IssuePreparation = {
  id: string;
  repository_id: string;
  github_issue_id: number;
  github_issue_node_id: string;
  issue_number: number;
  issue_title: string;
  issue_body: string | null;
  issue_state: "OPEN" | "CLOSED";
  issue_state_reason: string | null;
  issue_author_login: string | null;
  issue_labels: string[];
  issue_created_at: string;
  issue_updated_at: string;
  issue_closed_at: string | null;
  base_branch: string;
  base_sha: string;
  captured_at: string;
  version: number;
  created_at: string;
};

export type ConnectResponse = { authorization_url: string };

function pagePath(path: string, cursor?: string | null): string {
  const query = new URLSearchParams({ limit: "30" });
  if (cursor) query.set("cursor", cursor);
  return `${path}?${query.toString()}`;
}

export const githubApi = {
  connectUrl: () => process.env.NODE_ENV === "development"
    ? `${getApiBaseUrl()}/api/v1/github/connect`
    : "/oauth/github/connect",

  session: (signal?: AbortSignal) =>
    apiRequest<SessionResponse>("/api/v1/session", { signal }),

  connect: (signal?: AbortSignal) =>
    apiRequest<ConnectResponse>("/api/v1/github/connect", { method: "POST", signal }),

  repositories: (cursor?: string | null, signal?: AbortSignal) =>
    apiRequest<RepositoryListResponse>(pagePath("/api/v1/repositories", cursor), { signal }),

  issues: (repositoryId: string, cursor?: string | null, signal?: AbortSignal) =>
    apiRequest<IssueListResponse>(
      pagePath(`/api/v1/repositories/${repositoryId}/issues`, cursor),
      { signal },
    ),

  issue: (repositoryId: string, issueNumber: number, signal?: AbortSignal) =>
    apiRequest<IssueDetail>(
      `/api/v1/repositories/${repositoryId}/issues/${issueNumber}`,
      { signal },
    ),

  prepare: (
    repositoryId: string,
    issueNumber: number,
    idempotencyKey: string,
    signal?: AbortSignal,
  ): Promise<ApiResult<IssuePreparation>> =>
    apiRequest<IssuePreparation>(
      `/api/v1/repositories/${repositoryId}/issues/${issueNumber}/preparations`,
      {
        method: "POST",
        headers: { "Idempotency-Key": idempotencyKey },
        signal,
      },
    ),
};
