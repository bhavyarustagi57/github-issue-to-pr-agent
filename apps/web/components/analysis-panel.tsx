"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { ApiClientError } from "../lib/api-client";
import { analysisApi, type AnalysisRun } from "../lib/analysis-api";
import { plannerApi, type PlanningWorkspace as PlanningWorkspaceData } from "../lib/planner-api";
import type { ConnectionState } from "../lib/run-events";
import { consumeRunEventStream } from "../lib/sse-client";
import { PlanningWorkspace } from "./planning-workspace";
import { ExecutionWorkspace } from "./execution-workspace";
import { ReviewWorkspace } from "./review-workspace";
import { PublicationWorkspace } from "./publication-workspace";
import { LifecycleStrip, Notice, StatusBadge } from "./ui-system";
import { publicationApi, reconcilePublication, type PublicationSnapshot } from "../lib/publication-api";
import { reviewApi, reconcileReview, type ReviewView } from "../lib/review-api";
import { executionApi, reconcileExecution, type ExecutionWorkspace as ExecutionHistory } from "../lib/execution-api";

const uuidPattern = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

function analysisKey(preparationId: string): string {
  const storageKey = `analysis-idempotency:${preparationId}`;
  const existing = window.sessionStorage.getItem(storageKey);
  if (existing) return existing;
  const value = `repository-analysis-${crypto.randomUUID()}`;
  window.sessionStorage.setItem(storageKey, value);
  return value;
}

function rememberRun(runId: string): void {
  const url = new URL(window.location.href);
  url.searchParams.set("run", runId);
  window.history.replaceState(window.history.state, "", url);
}

function errorMessage(error: unknown): string {
  if (error instanceof ApiClientError) {
    if (["SESSION_EXPIRED", "GITHUB_AUTHORIZATION_REVOKED", "REPOSITORY_NOT_AUTHORIZED"].includes(error.options.code)) {
      return "GitHub access changed. Reconnect or restore repository authorization before continuing.";
    }
    return error.message;
  }
  return error instanceof Error ? error.message : "Repository analysis could not be loaded.";
}

export function AnalysisPanel({ preparationId }: { preparationId: string | null }) {
  const [run, setRun] = useState<AnalysisRun | null>(null);
  const [loading, setLoading] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [connection, setConnection] = useState<ConnectionState>("idle");
  const [streamProblem, setStreamProblem] = useState<string | null>(null);
  const [planning, setPlanning] = useState<PlanningWorkspaceData | null>(null);
  const [planningProblem, setPlanningProblem] = useState<string | null>(null);
  const [execution, setExecution] = useState<ExecutionHistory | null>(null);
  const [executionProblem, setExecutionProblem] = useState<string | null>(null);
  const [review, setReview] = useState<ReviewView | null>(null);
  const [reviewProblem, setReviewProblem] = useState<string | null>(null);
  const [publication, setPublication] = useState<PublicationSnapshot | null>(null);
  const [publicationProblem, setPublicationProblem] = useState<string | null>(null);
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);

  const load = useCallback(async (runId: string, showLoading = false) => {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    if (showLoading) setLoading(true);
    try {
      const result = await analysisApi.get(runId, controller.signal);
      if (controller.signal.aborted || result.data.run_id !== runId) return;
      setRun(current => current?.run_id === runId && current.run_version > result.data.run_version ? current : result.data);
      setProblem(null);
      let publicationRelevant = ["PR_CREATING", "COMPLETED", "BLOCKED_STALE_BASE"].includes(result.data.state);
      try {
        const workspaceResult = await plannerApi.workspace(runId, controller.signal);
        if (controller.signal.aborted || workspaceResult.data.run_id !== runId) return;
        setPlanning(workspaceResult.data);
        setPlanningProblem(null);
      } catch (error) {
        if (!(error instanceof DOMException && error.name === "AbortError")) {
          setPlanningProblem(errorMessage(error));
        }
      }
      if (controller.signal.aborted) return;
      try {
        const history = await executionApi.workspace(runId, controller.signal);
        if (controller.signal.aborted) return;
        setExecution(current => reconcileExecution(current, history.data, runId));
        setRun(current => current?.run_id === runId && history.data.run_id === runId && history.data.run_version >= current.run_version
          ? { ...current, state: history.data.state, run_version: history.data.run_version, cancel_requested: history.data.cancel_requested, failure_code: history.data.failure_code }
          : current);
        setExecutionProblem(null);
      } catch (error) {
        if (!controller.signal.aborted) setExecutionProblem(errorMessage(error));
      }
      if (controller.signal.aborted) return;
      try {
        const response = await reviewApi.get(runId, controller.signal);
        if (controller.signal.aborted) return;
        setReview(current => reconcileReview(current, response.data, runId));
        publicationRelevant ||= response.data.decisions.some(d => d.decision === "APPROVE");
        setRun(current => current?.run_id === runId && response.data.run_id === runId && response.data.run_version >= current.run_version
          ? { ...current, state: response.data.state, run_version: response.data.run_version } : current);
        setReviewProblem(null);
      } catch (error) {
        if (!controller.signal.aborted) setReviewProblem(errorMessage(error));
      }
      if (controller.signal.aborted) return;
      if (!publicationRelevant) return;
      try {
        const response = await publicationApi.get(runId, controller.signal);
        if (controller.signal.aborted) return;
        setPublication(current => reconcilePublication(current, response.data, runId));
        setRun(current => current?.run_id === runId && response.data.run_id === runId && response.data.run_version >= current.run_version
          ? { ...current, state: response.data.state, run_version: response.data.run_version } : current);
        setPublicationProblem(null);
      } catch (error) {
        if (!controller.signal.aborted) setPublicationProblem(errorMessage(error));
      }
    } catch (error) {
      if (!(error instanceof DOMException && error.name === "AbortError")) setProblem(errorMessage(error));
    } finally {
      if (request.current === controller) {
        request.current = null;
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    const candidate = new URL(window.location.href).searchParams.get("run");
    if (!candidate || !uuidPattern.test(candidate)) return;
    const pendingLoad = window.setTimeout(() => void load(candidate, true), 0);
    return () => {
      window.clearTimeout(pendingLoad);
      request.current?.abort();
    };
  }, [load]);

  const activeRunId = run?.run_id ?? null;
  useEffect(() => {
    if (!activeRunId) return;
    const controller = new AbortController();
    let latestSequence = 0;
    let dirty = false;
    let refreshing = false;
    const refresh = async () => {
      if (refreshing) { dirty = true; return; }
      refreshing = true;
      do {
        dirty = false;
        await load(activeRunId);
      } while (dirty && !controller.signal.aborted);
      refreshing = false;
    };
    void consumeRunEventStream({
      runId: activeRunId,
      signal: controller.signal,
      onConnection: (state) => {
        setConnection(state);
        if (state === "connected") { setStreamProblem(null); void refresh(); }
      },
      onEvent: (event) => {
        if (event.envelope.run_id !== activeRunId || event.envelope.sequence <= latestSequence) return;
        latestSequence = event.envelope.sequence;
        void refresh();
      },
      onError: (message) => setStreamProblem(message),
    });
    return () => controller.abort();
  }, [activeRunId, load]);

  const create = async () => {
    if (!preparationId || loading) return;
    setLoading(true);
    setProblem(null);
    try {
      const result = await analysisApi.create(preparationId, analysisKey(preparationId));
      setRun(result.data);
      setPlanning(null);
      setExecution(null);
      setReview(null);
      setReviewProblem(null);
      setPublication(null);
      setPublicationProblem(null);
      setExecutionProblem(null);
      setPlanningProblem(null);
      rememberRun(result.data.run_id);
      await load(result.data.run_id);
    } catch (error) {
      setProblem(errorMessage(error));
    } finally {
      setLoading(false);
    }
  };

  const mutate = async (kind: "retry" | "resume" | "cancel") => {
    if (!run || loading) return;
    setLoading(true);
    setProblem(null);
    try {
      const result = kind === "retry"
        ? await analysisApi.retry(run.run_id, run.run_version)
        : kind === "resume"
          ? await analysisApi.resume(run.run_id, run.run_version)
          : await analysisApi.cancel(
            run.run_id,
            run.run_version,
            `cancel-run-${run.run_id}`,
          );
      setRun(result.data);
      await load(run.run_id);
    } catch (error) {
      setProblem(errorMessage(error));
    } finally {
      setLoading(false);
    }
  };

  const activeMatchesPreparation = !run || !preparationId || run.issue.preparation_id === preparationId;
  const index = run?.index;
  const context = run?.context;

  return (
    <section className="analysis-panel" aria-labelledby="analysis-title">
      <div className="analysis-heading">
        <div><span>04</span><h3 id="analysis-title">Repository analysis</h3></div>
        {run ? <small data-state={connection}>{connection}</small> : null}
      </div>
      {problem ? <Notice title="Analysis unavailable" tone="error">{problem}</Notice> : null}
      {!run && !preparationId ? <p className="analysis-empty">Prepare an issue to begin deterministic repository analysis.</p> : null}
      {preparationId && (!run || !activeMatchesPreparation) ? (
        <button className="primary-button full-button" disabled={loading} type="button" onClick={() => void create()}>
          {loading ? "Starting analysis…" : "Analyze prepared repository"}
        </button>
      ) : null}
      {run ? (
        <div className="analysis-results" aria-live="polite">
          <LifecycleStrip state={run.state} meta={`Run version ${run.run_version} · generation ${run.orchestration_generation}`} />
          <div className="analysis-state">
            <StatusBadge tone={run.analysis_status === "FAILED" ? "error" : run.analysis_status === "READY" ? "success" : run.analysis_status === "PARTIAL" ? "warning" : "active"}>{run.analysis_status}</StatusBadge>
            <strong>{run.analysis_stage.replaceAll("_", " ")}</strong>
            <small>Attempt {run.attempt}/{run.max_attempts} · canonical version {run.analysis_version}</small>
          </div>
          <dl className="analysis-binding">
            <div><dt>Repository</dt><dd>{run.repository.owner}/{run.repository.name}</dd></div>
            <div><dt>Issue</dt><dd>#{run.issue.number} · {run.issue.title}</dd></div>
            <div><dt>Immutable base</dt><dd><code title={run.issue.base_sha}>{run.issue.base_branch}@{run.issue.base_sha.slice(0, 12)}</code></dd></div>
          </dl>
          {run.analysis_status === "FAILED" ? (
            <div className="analysis-failure"><strong>{run.failure_code ?? "ANALYSIS_FAILED"}</strong><p>{run.failure_summary}</p><button className="secondary-button" disabled={loading || run.attempt >= run.max_attempts} onClick={() => void mutate("retry")} type="button">Retry analysis</button></div>
          ) : null}
          {run.analysis_status === "PENDING" || run.analysis_status === "RUNNING" ? (
            <button className="text-button" disabled={loading} onClick={() => void mutate("cancel")} type="button">Cancel analysis</button>
          ) : null}
          {index ? (
            <>
              <div className="analysis-section-title"><strong>Repository map</strong><span>{index.status}</span></div>
              <div className="metric-grid">
                <div><strong>{index.statistics.files_indexed}</strong><span>indexed files</span></div>
                <div><strong>{index.statistics.tree_entries_discovered}</strong><span>tree entries</span></div>
                <div><strong>{index.statistics.gitignored_files + index.statistics.noise_files_excluded}</strong><span>ignored/noise</span></div>
                <div><strong>{index.statistics.provider_reads}</strong><span>provider reads</span></div>
              </div>
              <div className="analysis-tags" aria-label="Detected languages">{index.structure.languages.map((item) => <span key={item.language}>{item.language} · {item.file_count}</span>)}</div>
              {index.structure.frameworks.length ? <p className="analysis-facts"><strong>Frameworks</strong> {index.structure.frameworks.map((item) => item.framework).join(" · ")}</p> : null}
              <p className="analysis-facts"><strong>Structure</strong> {index.structure.manifest_paths.length} manifests · {index.structure.config_paths.length} configs · {index.structure.test_directories.length} test directories</p>
              {index.statistics.limit_reasons.length ? <p className="partial-note">Partial index: {index.statistics.limit_reasons.join(" · ")}</p> : null}
            </>
          ) : null}
          {context ? (
            <>
              <div className="analysis-section-title"><strong>Relevant context</strong><span>{context.status}</span></div>
              {context.weak_evidence ? <p className="partial-note">Issue evidence was weak; bounded structural fallbacks are shown.</p> : null}
              <ol className="relevant-files">
                {context.ranked_candidates.slice(0, 12).map((item) => (
                  <li key={item.path} data-selected={item.selected}>
                    <div><code>{item.path}</code><span>#{item.rank} · score {item.relevance_score} · {item.confidence} confidence</span></div>
                    <p>{item.relevance_reason}</p>
                  </li>
                ))}
              </ol>
              <p className="budget-summary">Selected {context.budget.files_selected}/{context.budget.max_files} files · {context.budget.selected_bytes.toLocaleString()} bytes · ~{context.budget.selected_estimated_tokens.toLocaleString()} tokens{context.budget.truncated ? " · budget truncated" : ""}</p>
            </>
          ) : null}
          {(run.analysis_status === "READY" || run.analysis_status === "PARTIAL") ? (
            <PlanningWorkspace
              run={run}
              workspace={planning}
              loading={loading}
              problem={planningProblem}
              connection={connection}
              streamProblem={streamProblem}
              mutating={loading}
              onRefresh={() => void load(run.run_id, true)}
              onResume={() => void mutate("resume")}
              onCancel={() => void mutate("cancel")}
            />
          ) : null}
          {(run.analysis_status === "READY" || run.analysis_status === "PARTIAL") ? (
            <ExecutionWorkspace history={execution?.run_id === run.run_id ? execution : null}
              problem={executionProblem} state={run.state} busy={loading}
              onRefresh={() => void load(run.run_id, true)} onCancel={() => void mutate("cancel")} />
          ) : null}
          {(["PREPARING_REVIEW", "WAITING_APPROVAL", "REJECTED"].includes(run.state) || (review?.run_id === run.run_id && review.artifact)) ? (
            <ReviewWorkspace key={run.run_id} view={review?.run_id === run.run_id ? review : null} problem={reviewProblem}
              busy={loading} onRefresh={() => void load(run.run_id, true)}
              onResume={() => void mutate("resume")} onCancel={() => void mutate("cancel")} />
          ) : null}
          {(review?.run_id === run.run_id && review.decisions.some(d => d.decision === "APPROVE")) || ["PR_CREATING", "COMPLETED", "BLOCKED_STALE_BASE"].includes(run.state) ? (
            <PublicationWorkspace key={`publication-${run.run_id}`} view={publication?.run_id === run.run_id ? publication : null}
              review={review?.run_id === run.run_id ? review : null} problem={publicationProblem} busy={loading}
              onRefresh={() => void load(run.run_id, true)} onResume={() => void mutate("resume")} onCancel={() => void mutate("cancel")} />
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
