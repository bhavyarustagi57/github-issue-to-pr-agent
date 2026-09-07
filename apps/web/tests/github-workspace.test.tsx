import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { GitHubWorkspace } from "../components/github-workspace";
import { ApiClientError } from "../lib/api-client";
import type {
  IssueDetail,
  IssuePreparation,
  IssueSummary,
  RepositoryListResponse,
  RepositorySummary,
  SessionResponse,
} from "../lib/github-api";
import "./setup";

const githubApiMock = vi.hoisted(() => ({
  session: vi.fn(),
  connectUrl: vi.fn(),
  connect: vi.fn(),
  repositories: vi.fn(),
  issues: vi.fn(),
  issue: vi.fn(),
  prepare: vi.fn(),
}));

vi.mock("../lib/github-api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../lib/github-api")>()),
  githubApi: githubApiMock,
}));

const repositoryA: RepositorySummary = {
  id: "10000000-0000-4000-8000-000000000001",
  installation_id: "20000000-0000-4000-8000-000000000002",
  owner: "octocat",
  name: "github-agent-test",
  is_private: true,
  is_archived: false,
  default_branch: "main",
  permissions: { pull: true },
  last_synced_at: "2026-08-31T10:00:00Z",
};

const repositoryB: RepositorySummary = {
  ...repositoryA,
  id: "30000000-0000-4000-8000-000000000003",
  name: "another-repository",
  is_private: false,
  default_branch: "trunk",
};

const issueSummary: IssueSummary = {
  repository_id: repositoryA.id,
  github_issue_id: 7001,
  number: 1,
  title: "Update README test heading",
  state: "open",
  state_reason: null,
  author_login: "octocat",
  labels: ["documentation", "small"],
  is_locked: false,
  comments_count: 2,
  created_at: "2026-08-30T10:00:00Z",
  updated_at: "2026-08-31T10:00:00Z",
  closed_at: null,
};

const issueDetail: IssueDetail = {
  ...issueSummary,
  body: "Change the README heading and keep the example accurate.",
};

const fullSha = "6a0b0404f3fa7028c047eeca6fea76271b694ff9";
const preparation: IssuePreparation = {
  id: "7f412225-4721-4979-8f9b-040933c03736",
  repository_id: repositoryA.id,
  github_issue_id: issueSummary.github_issue_id,
  github_issue_node_id: "I_7001",
  issue_number: issueSummary.number,
  issue_title: issueSummary.title,
  issue_body: issueDetail.body,
  issue_state: "OPEN",
  issue_state_reason: null,
  issue_author_login: "octocat",
  issue_labels: issueSummary.labels,
  issue_created_at: issueSummary.created_at,
  issue_updated_at: issueSummary.updated_at,
  issue_closed_at: null,
  base_branch: "main",
  base_sha: fullSha,
  captured_at: "2026-08-31T11:00:00Z",
  version: 1,
  created_at: "2026-08-31T11:00:00Z",
};

const session: SessionResponse = {
  authenticated: true,
  user: {
    id: "40000000-0000-4000-8000-000000000004",
    github_user_id: 42,
    github_login: "octocat",
    display_name: "Octo Cat",
  },
  github_connected: true,
  installation_count: 1,
};

function result<T>(data: T) {
  return Promise.resolve({ data, requestId: "req_web" });
}

function repositoryPage(items: RepositorySummary[]): RepositoryListResponse {
  return {
    items,
    page: { next_cursor: null, has_more: false },
    rate_limit: { remaining: 4999, reset_at: "2026-08-31T12:00:00Z" },
  };
}

function issuePage(items: IssueSummary[]) {
  return {
    items,
    page: { next_cursor: null, has_more: false },
    rate_limit: { remaining: 4998, reset_at: "2026-08-31T12:00:00Z" },
  };
}

function apiError(code: string, status: number, kind: "backend" | "network" = "backend") {
  return new ApiClientError(kind, "Safe controlled failure.", {
    code,
    requestId: "req_failure",
    retryable: status >= 500,
    status: kind === "network" ? null : status,
  });
}

async function selectDefaultIssue() {
  await userEvent.click(await screen.findByRole("button", { name: /github-agent-test/i }));
  await userEvent.click(await screen.findByRole("button", { name: /#1.*update readme test heading/i }));
  await screen.findByRole("heading", { name: issueSummary.title });
}

beforeEach(() => {
  vi.clearAllMocks();
  githubApiMock.session.mockImplementation(() => result(session));
  githubApiMock.connectUrl.mockReturnValue("http://localhost:8000/api/v1/github/connect");
  githubApiMock.connect.mockImplementation(() => result({ authorization_url: "https://github.com/login/oauth/authorize?controlled=1" }));
  githubApiMock.repositories.mockImplementation(() => result(repositoryPage([repositoryA])));
  githubApiMock.issues.mockImplementation(() => result(issuePage([issueSummary])));
  githubApiMock.issue.mockImplementation(() => result(issueDetail));
  githubApiMock.prepare.mockImplementation(() => result(preparation));
});

describe("GitHub source preparation workspace", () => {
  it("shows a truthful disconnected state", async () => {
    githubApiMock.session.mockRejectedValue(apiError("AUTHENTICATION_REQUIRED", 401));
    render(<GitHubWorkspace />);

    const connect = await screen.findByRole("link", { name: "Connect GitHub" });
    expect(connect).toHaveAttribute("href", "http://localhost:8000/api/v1/github/connect");
    expect(githubApiMock.connect).not.toHaveBeenCalled();
    expect(screen.getByText("GitHub session required")).toBeInTheDocument();
    expect(screen.queryByText(repositoryA.name)).not.toBeInTheDocument();
  });

  it("renders connected authorized repositories with useful metadata", async () => {
    render(<GitHubWorkspace />);

    expect(await screen.findByText("@octocat")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /github-agent-test.*private/i })).toBeInTheDocument();
    expect(screen.getByText("octocat · default main")).toBeInTheDocument();
  });

  it("loads real eligible issues only after repository selection", async () => {
    render(<GitHubWorkspace />);
    expect(screen.queryByText(issueSummary.title)).not.toBeInTheDocument();

    await userEvent.click(await screen.findByRole("button", { name: /github-agent-test/i }));

    expect(await screen.findByRole("button", { name: /#1.*update readme test heading/i })).toBeInTheDocument();
    expect(githubApiMock.issues).toHaveBeenCalledWith(repositoryA.id, null, expect.any(AbortSignal));
  });

  it("uses the canonical issue-detail endpoint before enabling preparation", async () => {
    render(<GitHubWorkspace />);
    await selectDefaultIssue();

    expect(githubApiMock.issue).toHaveBeenCalledWith(repositoryA.id, 1, expect.any(AbortSignal));
    expect(screen.getByText(issueDetail.body!)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Prepare selected issue" })).toBeEnabled();
  });

  it("shows the canonical immutable preparation metadata and truthful boundary", async () => {
    render(<GitHubWorkspace />);
    await selectDefaultIssue();
    await userEvent.click(screen.getByRole("button", { name: "Prepare selected issue" }));

    const preparedHeading = await screen.findByText("Repository and issue prepared against an immutable base.");
    const preparedCard = preparedHeading.closest(".prepared-card");
    expect(preparedCard).not.toBeNull();
    const prepared = within(preparedCard as HTMLElement);
    expect(prepared.getByText("octocat/github-agent-test")).toBeInTheDocument();
    expect(prepared.getByText("#1 · Update README test heading")).toBeInTheDocument();
    expect(prepared.getByText("6a0b0404f3fa")).toHaveAttribute("title", fullSha);
    expect(prepared.getByText(preparation.id)).toBeInTheDocument();
    expect(prepared.getByText("Ready for repository analysis. Analysis has not started.")).toBeInTheDocument();
  });

  it("suppresses duplicate preparation clicks while reusing one client idempotency key", async () => {
    let resolvePreparation!: (value: { data: IssuePreparation; requestId: string }) => void;
    githubApiMock.prepare.mockImplementation(() => new Promise((resolve) => { resolvePreparation = resolve; }));
    render(<GitHubWorkspace />);
    await selectDefaultIssue();

    const button = screen.getByRole("button", { name: "Prepare selected issue" });
    await userEvent.dblClick(button);
    expect(githubApiMock.prepare).toHaveBeenCalledTimes(1);
    const key = githubApiMock.prepare.mock.calls[0][2] as string;
    expect(key).toMatch(/^issue-preparation-[0-9a-f-]+$/);

    resolvePreparation({ data: preparation, requestId: "req_prepared" });
    expect(await screen.findByRole("button", { name: "Issue prepared" })).toBeDisabled();
  });

  it("invalidates prepared state immediately when the repository changes", async () => {
    githubApiMock.repositories.mockImplementation(() => result(repositoryPage([repositoryA, repositoryB])));
    githubApiMock.issues.mockImplementation((repositoryId: string) => result(issuePage(repositoryId === repositoryA.id ? [issueSummary] : [])));
    render(<GitHubWorkspace />);
    await selectDefaultIssue();
    await userEvent.click(screen.getByRole("button", { name: "Prepare selected issue" }));
    await screen.findByText("Repository and issue prepared against an immutable base.");

    await userEvent.click(screen.getByRole("button", { name: /another-repository/i }));

    expect(screen.queryByText("Repository and issue prepared against an immutable base.")).not.toBeInTheDocument();
    expect(screen.queryByText(preparation.id)).not.toBeInTheDocument();
    expect(await screen.findByText("No eligible open issues")).toBeInTheDocument();
  });

  it("ignores a stale paginated issue failure after the repository changes", async () => {
    let rejectOldPage!: (error: unknown) => void;
    githubApiMock.repositories.mockImplementation(() => result(repositoryPage([repositoryA, repositoryB])));
    githubApiMock.issues.mockImplementation((repositoryId: string, cursor: string | null) => {
      if (repositoryId === repositoryA.id && cursor === "next-issues") {
        return new Promise((_, reject) => { rejectOldPage = reject; });
      }
      if (repositoryId === repositoryA.id) {
        return result({
          ...issuePage([issueSummary]),
          page: { next_cursor: "next-issues", has_more: true },
        });
      }
      return result(issuePage([]));
    });
    render(<GitHubWorkspace />);

    await userEvent.click(await screen.findByRole("button", { name: /github-agent-test/i }));
    await userEvent.click(await screen.findByRole("button", { name: "Load more issues" }));
    await userEvent.click(screen.getByRole("button", { name: /another-repository/i }));
    expect(await screen.findByText("No eligible open issues")).toBeInTheDocument();

    await act(async () => rejectOldPage(apiError("GITHUB_AUTHORIZATION_REVOKED", 401)));

    expect(screen.queryByText("GitHub access needs attention")).not.toBeInTheDocument();
    expect(screen.getByText("octocat · default trunk")).toBeInTheDocument();
  });

  it("clears stale repository data and guides reconnection after authorization failure", async () => {
    githubApiMock.issues.mockRejectedValue(apiError("GITHUB_AUTHORIZATION_REVOKED", 401));
    render(<GitHubWorkspace />);
    await userEvent.click(await screen.findByRole("button", { name: /github-agent-test/i }));

    expect(await screen.findByText("GitHub access needs attention")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Connect GitHub" })).toHaveAttribute(
      "href",
      "http://localhost:8000/api/v1/github/connect",
    );
    expect(screen.queryByText("octocat · default main")).not.toBeInTheDocument();
  });

  it("reports representative API failure without fabricating source state", async () => {
    githubApiMock.repositories.mockRejectedValue(apiError("NETWORK_ERROR", 0, "network"));
    render(<GitHubWorkspace />);

    expect(await screen.findByText("API unreachable")).toBeInTheDocument();
    expect(screen.getByText(/has not been reported as prepared/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Retry repository loading" })).toBeEnabled();
    expect(screen.queryByText(repositoryA.name)).not.toBeInTheDocument();
  });

  it("renders untrusted issue markup as inert text", async () => {
    const hostileBody = '<img src=x onerror="globalThis.compromised=true"> **not HTML**';
    githubApiMock.issue.mockImplementation(() => result({ ...issueDetail, body: hostileBody }));
    render(<GitHubWorkspace />);
    await selectDefaultIssue();

    expect(screen.getByText(hostileBody)).toBeInTheDocument();
    expect(document.querySelector("img")).toBeNull();
    await waitFor(() => expect(githubApiMock.prepare).not.toHaveBeenCalled());
  });
});
