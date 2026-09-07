"use client";

import { useEffect, useRef, useState } from "react";

import { ApiClientError } from "../lib/api-client";
import { AnalysisPanel } from "./analysis-panel";
import { Icon, LoadingSkeleton, Notice, StatusBadge } from "./ui-system";
import {
  githubApi,
  type IssueDetail,
  type IssuePreparation,
  type IssueSummary,
  type RepositorySummary,
  type SessionResponse,
} from "../lib/github-api";

type LoadState = "idle" | "loading" | "ready" | "empty" | "error";
type SessionState = "loading" | "connected" | "disconnected" | "error";

type Problem = {
  title: string;
  message: string;
  reconnect: boolean;
};

const reconnectCodes = new Set([
  "AUTHENTICATION_REQUIRED",
  "SESSION_EXPIRED",
  "GITHUB_AUTHORIZATION_REVOKED",
  "INSTALLATION_ACCESS_REVOKED",
  "GITHUB_PERMISSION_LOST",
]);

function describeProblem(error: unknown): Problem {
  if (!(error instanceof ApiClientError)) {
    return {
      title: "Unexpected failure",
      message: "The request did not complete. Try again without changing your selection.",
      reconnect: false,
    };
  }

  const code = error.options.code;
  if (reconnectCodes.has(code)) {
    return {
      title: code === "AUTHENTICATION_REQUIRED" || code === "SESSION_EXPIRED"
        ? "GitHub session required"
        : "GitHub access needs attention",
      message: "Connect GitHub again before selecting repository data.",
      reconnect: true,
    };
  }
  if (code === "REPOSITORY_NOT_AUTHORIZED") {
    return {
      title: "Repository access changed",
      message: "This repository is no longer authorized. Refresh the authorized repository list.",
      reconnect: false,
    };
  }
  if (code === "ISSUE_NOT_FOUND" || code === "ISSUE_NOT_OPEN") {
    return {
      title: "Issue is no longer eligible",
      message: "Refresh the issue list and choose an available open issue.",
      reconnect: false,
    };
  }
  if (code === "GITHUB_RATE_LIMITED") {
    return {
      title: "GitHub rate limit reached",
      message: "GitHub cannot serve this request yet. Wait for the provider limit to reset, then retry.",
      reconnect: false,
    };
  }
  if (code === "IDEMPOTENCY_KEY_REUSED") {
    return {
      title: "Preparation conflict",
      message: "The preparation key is bound to another request. Change the selection before trying again.",
      reconnect: false,
    };
  }
  if (error.kind === "network") {
    return {
      title: "API unreachable",
      message: "The API could not be reached. Your current selection has not been reported as prepared.",
      reconnect: false,
    };
  }
  return {
    title: error.options.status && error.options.status >= 500 ? "Service unavailable" : "Request failed",
    message: error.message,
    reconnect: false,
  };
}

function isAbort(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}

function newIdempotencyKey(): string {
  if (typeof crypto.randomUUID === "function") {
    return `issue-preparation-${crypto.randomUUID()}`;
  }
  const bytes = crypto.getRandomValues(new Uint8Array(24));
  return `issue-preparation-${Array.from(bytes, (value) => value.toString(16).padStart(2, "0")).join("")}`;
}

function ProblemNotice({
  problem,
  reconnectHref,
  actionLabel,
  onAction,
}: {
  problem: Problem;
  reconnectHref?: string;
  actionLabel?: string;
  onAction?: () => void;
}) {
  return (
    <Notice title={problem.title} tone="error">
      <span>{problem.message}</span>
      {problem.reconnect && reconnectHref ? (
        <a className="text-button oauth-link" href={reconnectHref}>Reconnect GitHub</a>
      ) : onAction && actionLabel ? (
        <button className="text-button" type="button" onClick={onAction}>{actionLabel}</button>
      ) : null}
    </Notice>
  );
}

export function GitHubWorkspace() {
  const [reloadToken, setReloadToken] = useState(0);
  const [sessionState, setSessionState] = useState<SessionState>("loading");
  const [session, setSession] = useState<SessionResponse | null>(null);
  const [sessionProblem, setSessionProblem] = useState<Problem | null>(null);

  const [repositories, setRepositories] = useState<RepositorySummary[]>([]);
  const [repositoryState, setRepositoryState] = useState<LoadState>("idle");
  const [repositoryProblem, setRepositoryProblem] = useState<Problem | null>(null);
  const [repositoryCursor, setRepositoryCursor] = useState<string | null>(null);
  const [repositoryHasMore, setRepositoryHasMore] = useState(false);
  const [repositoryLoadingMore, setRepositoryLoadingMore] = useState(false);
  const [selectedRepository, setSelectedRepository] = useState<RepositorySummary | null>(null);

  const [issues, setIssues] = useState<IssueSummary[]>([]);
  const [issueState, setIssueState] = useState<LoadState>("idle");
  const [issueProblem, setIssueProblem] = useState<Problem | null>(null);
  const [issueCursor, setIssueCursor] = useState<string | null>(null);
  const [issueHasMore, setIssueHasMore] = useState(false);
  const [issueLoadingMore, setIssueLoadingMore] = useState(false);
  const [selectedIssue, setSelectedIssue] = useState<IssueSummary | null>(null);
  const [detail, setDetail] = useState<IssueDetail | null>(null);
  const [detailState, setDetailState] = useState<LoadState>("idle");
  const [detailProblem, setDetailProblem] = useState<Problem | null>(null);

  const [preparation, setPreparation] = useState<IssuePreparation | null>(null);
  const [preparationState, setPreparationState] = useState<LoadState>("idle");
  const [preparationProblem, setPreparationProblem] = useState<Problem | null>(null);

  const repositoryPageRequest = useRef<AbortController | null>(null);
  const issueRequest = useRef<AbortController | null>(null);
  const issuePageRequest = useRef<AbortController | null>(null);
  const detailRequest = useRef<AbortController | null>(null);
  const preparationRequest = useRef<AbortController | null>(null);
  const preparationInFlight = useRef(false);
  const repositoryListVersion = useRef(0);
  const repositoryVersion = useRef(0);
  const issueVersion = useRef(0);
  const idempotencyKeys = useRef(new Map<string, string>());

  const clearIssueSelection = () => {
    issueRequest.current?.abort();
    issuePageRequest.current?.abort();
    issuePageRequest.current = null;
    detailRequest.current?.abort();
    preparationRequest.current?.abort();
    preparationInFlight.current = false;
    repositoryVersion.current += 1;
    issueVersion.current += 1;
    setIssues([]);
    setIssueState("idle");
    setIssueProblem(null);
    setIssueCursor(null);
    setIssueHasMore(false);
    setIssueLoadingMore(false);
    setSelectedIssue(null);
    setDetail(null);
    setDetailState("idle");
    setDetailProblem(null);
    setPreparation(null);
    setPreparationState("idle");
    setPreparationProblem(null);
  };

  const disconnectFor = (problem: Problem) => {
    repositoryPageRequest.current?.abort();
    repositoryPageRequest.current = null;
    repositoryListVersion.current += 1;
    clearIssueSelection();
    setSelectedRepository(null);
    setRepositories([]);
    setRepositoryState("idle");
    setSession(null);
    setSessionProblem(problem);
    setSessionState("disconnected");
  };

  const refreshWorkspace = () => {
    repositoryPageRequest.current?.abort();
    repositoryPageRequest.current = null;
    repositoryListVersion.current += 1;
    setSessionState("loading");
    setSessionProblem(null);
    setSession(null);
    setSelectedRepository(null);
    clearIssueSelection();
    setRepositories([]);
    setRepositoryState("idle");
    setRepositoryProblem(null);
    setRepositoryCursor(null);
    setRepositoryHasMore(false);
    setRepositoryLoadingMore(false);
    setReloadToken((value) => value + 1);
  };

  useEffect(() => {
    const controller = new AbortController();

    void (async () => {
      let authenticated = false;
      try {
        const sessionResult = await githubApi.session(controller.signal);
        if (!sessionResult.data.github_connected) {
          disconnectFor({
            title: "GitHub is not connected",
            message: "Connect GitHub to view repositories authorized for your account.",
            reconnect: true,
          });
          return;
        }
        setSession(sessionResult.data);
        setSessionState("connected");
        authenticated = true;
        setRepositoryState("loading");
        const repositoryResult = await githubApi.repositories(null, controller.signal);
        setRepositories(repositoryResult.data.items);
        setRepositoryCursor(repositoryResult.data.page.next_cursor);
        setRepositoryHasMore(repositoryResult.data.page.has_more);
        setRepositoryState(repositoryResult.data.items.length === 0 ? "empty" : "ready");
      } catch (error) {
        if (isAbort(error)) return;
        const problem = describeProblem(error);
        if (problem.reconnect) {
          disconnectFor(problem);
        } else if (authenticated) {
          setRepositoryProblem(problem);
          setRepositoryState("error");
        } else {
          setSessionProblem(problem);
          setSessionState("error");
        }
      }
    })();

    return () => controller.abort();
    // reloadToken is the explicit canonical refresh trigger.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [reloadToken]);

  useEffect(() => () => {
    repositoryPageRequest.current?.abort();
    issueRequest.current?.abort();
    issuePageRequest.current?.abort();
    detailRequest.current?.abort();
    preparationRequest.current?.abort();
  }, []);

  const loadMoreRepositories = async () => {
    if (!repositoryCursor || repositoryLoadingMore || repositoryPageRequest.current) return;
    const version = repositoryListVersion.current;
    const controller = new AbortController();
    repositoryPageRequest.current = controller;
    setRepositoryLoadingMore(true);
    setRepositoryProblem(null);
    try {
      const result = await githubApi.repositories(repositoryCursor, controller.signal);
      if (repositoryListVersion.current !== version) return;
      setRepositories((current) => {
        const known = new Set(current.map((repository) => repository.id));
        return [...current, ...result.data.items.filter((repository) => !known.has(repository.id))];
      });
      setRepositoryCursor(result.data.page.next_cursor);
      setRepositoryHasMore(result.data.page.has_more);
    } catch (error) {
      if (isAbort(error) || repositoryListVersion.current !== version) return;
      const problem = describeProblem(error);
      if (problem.reconnect) disconnectFor(problem);
      else setRepositoryProblem(problem);
    } finally {
      if (repositoryPageRequest.current === controller) {
        repositoryPageRequest.current = null;
        setRepositoryLoadingMore(false);
      }
    }
  };

  const selectRepository = async (repository: RepositorySummary, force = false) => {
    if (selectedRepository?.id === repository.id && !force) return;
    clearIssueSelection();
    const version = repositoryVersion.current;
    setSelectedRepository(repository);
    setIssueState("loading");
    const controller = new AbortController();
    issueRequest.current = controller;
    try {
      const result = await githubApi.issues(repository.id, null, controller.signal);
      if (repositoryVersion.current !== version) return;
      setIssues(result.data.items);
      setIssueCursor(result.data.page.next_cursor);
      setIssueHasMore(result.data.page.has_more);
      setIssueState(result.data.items.length === 0 ? "empty" : "ready");
    } catch (error) {
      if (isAbort(error) || repositoryVersion.current !== version) return;
      const problem = describeProblem(error);
      if (problem.reconnect) disconnectFor(problem);
      else {
        setIssueProblem(problem);
        setIssueState("error");
      }
    }
  };

  const loadMoreIssues = async () => {
    if (!selectedRepository || !issueCursor || issueLoadingMore || issuePageRequest.current) return;
    const repositoryId = selectedRepository.id;
    const version = repositoryVersion.current;
    const controller = new AbortController();
    issuePageRequest.current = controller;
    setIssueLoadingMore(true);
    setIssueProblem(null);
    try {
      const result = await githubApi.issues(repositoryId, issueCursor, controller.signal);
      if (repositoryVersion.current !== version || selectedRepository.id !== repositoryId) return;
      setIssues((current) => {
        const known = new Set(current.map((issue) => issue.github_issue_id));
        return [...current, ...result.data.items.filter((issue) => !known.has(issue.github_issue_id))];
      });
      setIssueCursor(result.data.page.next_cursor);
      setIssueHasMore(result.data.page.has_more);
    } catch (error) {
      if (isAbort(error) || repositoryVersion.current !== version) return;
      const problem = describeProblem(error);
      if (problem.reconnect) disconnectFor(problem);
      else setIssueProblem(problem);
    } finally {
      if (issuePageRequest.current === controller) {
        issuePageRequest.current = null;
        setIssueLoadingMore(false);
      }
    }
  };

  const selectIssue = async (issue: IssueSummary, force = false) => {
    if ((selectedIssue?.github_issue_id === issue.github_issue_id && !force) || !selectedRepository) return;
    detailRequest.current?.abort();
    preparationRequest.current?.abort();
    issueVersion.current += 1;
    const version = issueVersion.current;
    const repositoryId = selectedRepository.id;
    setSelectedIssue(issue);
    setDetail(null);
    setDetailProblem(null);
    setDetailState("loading");
    setPreparation(null);
    setPreparationProblem(null);
    setPreparationState("idle");
    const controller = new AbortController();
    detailRequest.current = controller;
    try {
      const result = await githubApi.issue(repositoryId, issue.number, controller.signal);
      if (issueVersion.current !== version) return;
      if (result.data.repository_id !== repositoryId || result.data.number !== issue.number) {
        throw new Error("The issue detail did not match the current selection.");
      }
      setDetail(result.data);
      setDetailState("ready");
    } catch (error) {
      if (isAbort(error) || issueVersion.current !== version) return;
      const problem = describeProblem(error);
      if (problem.reconnect) disconnectFor(problem);
      else {
        setDetailProblem(problem);
        setDetailState("error");
      }
    }
  };

  const prepareIssue = async () => {
    if (!selectedRepository || !selectedIssue || !detail || preparationInFlight.current || preparation) return;
    const selectionKey = `${selectedRepository.id}:${selectedIssue.number}`;
    let idempotencyKey = idempotencyKeys.current.get(selectionKey);
    if (!idempotencyKey) {
      idempotencyKey = newIdempotencyKey();
      idempotencyKeys.current.set(selectionKey, idempotencyKey);
    }
    const version = issueVersion.current;
    const repositoryId = selectedRepository.id;
    const issueNumber = selectedIssue.number;
    setPreparationProblem(null);
    setPreparationState("loading");
    preparationInFlight.current = true;
    const controller = new AbortController();
    preparationRequest.current = controller;
    try {
      const result = await githubApi.prepare(repositoryId, issueNumber, idempotencyKey, controller.signal);
      if (issueVersion.current !== version) return;
      if (result.data.repository_id !== repositoryId || result.data.issue_number !== issueNumber) {
        throw new Error("The preparation did not match the current selection.");
      }
      setPreparation(result.data);
      setPreparationState("ready");
    } catch (error) {
      if (isAbort(error) || issueVersion.current !== version) return;
      const problem = describeProblem(error);
      if (problem.reconnect) disconnectFor(problem);
      else {
        setPreparationProblem(problem);
        setPreparationState("error");
      }
    } finally {
      if (preparationRequest.current === controller) preparationInFlight.current = false;
    }
  };

  return (
    <>
    <section className="workspace-grid github-workspace" aria-label="GitHub repository and issue preparation workspace">
      <aside className="workspace-panel context-panel" aria-labelledby="repositories-title">
        <div className="panel-heading"><span className="panel-index">01</span><h2 id="repositories-title">Authorized repositories</h2></div>

        {sessionState === "loading" ? <LoadingSkeleton label="Checking GitHub session" lines={3} /> : null}
        {sessionState === "disconnected" || sessionState === "error" ? (
          <div className="connection-empty">
            <span className="empty-glyph"><Icon name="branch" size={24} /></span>
            <h3>{sessionProblem?.title ?? "GitHub is not connected"}</h3>
            <p>{sessionProblem?.message ?? "Connect GitHub to view repositories authorized for your account."}</p>
            {sessionProblem?.reconnect ? (
              <a className="primary-button oauth-link" href={githubApi.connectUrl()}>Connect GitHub</a>
            ) : (
              <button className="primary-button" type="button" onClick={refreshWorkspace}>Retry session check</button>
            )}
          </div>
        ) : null}

        {sessionState === "connected" && session ? (
          <div className="session-summary" role="status">
            <StatusBadge tone="success">Connected</StatusBadge>
            <strong>@{session.user.github_login}</strong>
            <small>{session.installation_count} active installation{session.installation_count === 1 ? "" : "s"}</small>
          </div>
        ) : null}
        {repositoryState === "loading" ? <LoadingSkeleton label="Loading authorized repositories" lines={4} /> : null}
        {repositoryState === "empty" ? (
          <div className="compact-empty" role="status"><strong>No authorized repositories</strong><span>Install or reconfigure the GitHub App, then refresh this list.</span></div>
        ) : null}
        {repositoryProblem ? <ProblemNotice problem={repositoryProblem} reconnectHref={githubApi.connectUrl()} actionLabel="Retry repository loading" onAction={refreshWorkspace} /> : null}
        {repositories.length > 0 ? (
          <div className="selection-list" role="group" aria-label="Authorized repositories">
            {repositories.map((repository) => (
              <button
                aria-pressed={selectedRepository?.id === repository.id}
                className="selection-card repository-card"
                data-selected={selectedRepository?.id === repository.id}
                key={repository.id}
                onClick={() => void selectRepository(repository)}
                type="button"
              >
                <span className="selection-title"><strong>{repository.name}</strong><span>{repository.is_private ? "Private" : "Public"}</span></span>
                <span className="selection-meta">{repository.owner} · default {repository.default_branch}</span>
              </button>
            ))}
          </div>
        ) : null}
        {repositoryHasMore ? <button className="secondary-button full-button" disabled={repositoryLoadingMore} type="button" onClick={() => void loadMoreRepositories()}>{repositoryLoadingMore ? "Loading…" : "Load more repositories"}</button> : null}
        {sessionState === "connected" ? <button className="text-button refresh-button" type="button" onClick={refreshWorkspace}>Refresh authorized repositories</button> : null}
      </aside>

      <section className="workspace-panel execution-panel" aria-labelledby="issues-title">
        <div className="panel-heading"><span className="panel-index">02</span><h2 id="issues-title">Eligible open issues</h2></div>
        {!selectedRepository ? <div className="empty-state compact"><span className="empty-glyph"><Icon name="folder" size={24} /></span><h3>Select a repository</h3><p>Its current eligible open issues will load from GitHub.</p></div> : null}
        {issueState === "loading" ? <LoadingSkeleton label={`Loading open issues for ${selectedRepository?.name ?? "repository"}`} lines={5} /> : null}
        {issueState === "empty" ? <div className="compact-empty" role="status"><strong>No eligible open issues</strong><span>This repository currently has no selectable open issues.</span></div> : null}
        {issueProblem && selectedRepository ? <ProblemNotice problem={issueProblem} reconnectHref={githubApi.connectUrl()} actionLabel="Retry issue loading" onAction={() => void selectRepository(selectedRepository, true)} /> : null}
        {issues.length > 0 ? (
          <div className="selection-list issue-list" role="group" aria-label="Eligible open issues">
            {issues.map((issue) => (
              <button
                aria-pressed={selectedIssue?.github_issue_id === issue.github_issue_id}
                className="selection-card issue-card"
                data-selected={selectedIssue?.github_issue_id === issue.github_issue_id}
                key={issue.github_issue_id}
                onClick={() => void selectIssue(issue)}
                type="button"
              >
                <span className="issue-number">#{issue.number}</span>
                <span className="issue-card-content"><strong>{issue.title}</strong><span>{issue.state} · {issue.author_login ? `@${issue.author_login}` : "author unavailable"}</span>{issue.labels.length > 0 ? <small>{issue.labels.slice(0, 3).join(" · ")}</small> : null}</span>
              </button>
            ))}
          </div>
        ) : null}
        {issueHasMore ? <button className="secondary-button full-button" disabled={issueLoadingMore} type="button" onClick={() => void loadMoreIssues()}>{issueLoadingMore ? "Loading…" : "Load more issues"}</button> : null}

        {detailState === "loading" ? <div className="issue-detail"><LoadingSkeleton label="Loading canonical issue detail" lines={4} /></div> : null}
        {detailProblem && selectedIssue ? <ProblemNotice problem={detailProblem} reconnectHref={githubApi.connectUrl()} actionLabel="Retry issue detail" onAction={() => void selectIssue(selectedIssue, true)} /> : null}
        {detail ? (
          <article className="issue-detail" aria-labelledby="issue-detail-title">
            <div className="detail-kicker">Canonical issue detail · #{detail.number}</div>
            <h3 id="issue-detail-title">{detail.title}</h3>
            <div className="detail-meta">Open · {detail.author_login ? `@${detail.author_login}` : "author unavailable"} · {detail.comments_count} comments</div>
            {detail.labels.length > 0 ? <div className="label-list" aria-label="Issue labels">{detail.labels.map((label) => <span key={label}>{label}</span>)}</div> : null}
            <div className="issue-body">{detail.body || "No issue description was provided."}</div>
          </article>
        ) : null}
      </section>

      <aside className="workspace-panel inspector-panel" aria-labelledby="preparation-title">
        <div className="panel-heading"><span className="panel-index">03</span><h2 id="preparation-title">Immutable preparation</h2></div>
        {!selectedIssue ? <div className="compact-empty"><strong>No issue selected</strong><span>Select an issue and review its canonical details before preparation.</span></div> : null}
        {selectedIssue && !detail ? <div className="preparation-summary"><span>Selected issue</span><strong>#{selectedIssue.number} · {selectedIssue.title}</strong><small>Preparation unlocks after canonical detail loads.</small></div> : null}
        {detail && selectedRepository ? (
          <div className="preparation-summary">
            <span>Ready to prepare</span>
            <strong>{selectedRepository.owner}/{selectedRepository.name}</strong>
            <small>Issue #{detail.number} · {detail.title}</small>
            <p>The server will re-read the issue and resolve the live default branch to an exact commit. The browser does not supply a SHA.</p>
            <button className="primary-button full-button" disabled={preparationState === "loading" || Boolean(preparation)} type="button" onClick={() => void prepareIssue()}>
              {preparationState === "loading" ? "Preparing immutable base…" : preparation ? "Issue prepared" : "Prepare selected issue"}
            </button>
          </div>
        ) : null}
        {preparationProblem ? <ProblemNotice problem={preparationProblem} reconnectHref={githubApi.connectUrl()} /> : null}
        {preparation ? (
          <div className="prepared-card" role="status">
            <StatusBadge tone="success">Immutable source captured</StatusBadge>
            <h3>Repository and issue prepared against an immutable base.</h3>
            <dl>
              <div><dt>Repository</dt><dd>{selectedRepository?.owner}/{selectedRepository?.name}</dd></div>
              <div><dt>Issue</dt><dd>#{preparation.issue_number} · {preparation.issue_title}</dd></div>
              <div><dt>Base branch</dt><dd>{preparation.base_branch}</dd></div>
              <div><dt>Base SHA</dt><dd><code title={preparation.base_sha}>{preparation.base_sha.slice(0, 12)}</code></dd></div>
              <div><dt>Preparation ID</dt><dd><code>{preparation.id}</code></dd></div>
            </dl>
            <p>Ready for repository analysis. Analysis has not started.</p>
          </div>
        ) : null}
      </aside>
    </section>
    <AnalysisPanel preparationId={preparation?.id ?? null} />
    </>
  );
}
