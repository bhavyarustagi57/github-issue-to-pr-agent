"use client";

import type { AnalysisRun } from "../lib/analysis-api";
import type {
  PlannerModelActivity,
  PlannerToolActivity,
  PlanningTimelineEvent,
  PlanningWorkspace as PlanningWorkspaceData,
} from "../lib/planner-api";
import type { ConnectionState } from "../lib/run-events";
import { getLifecyclePresentation } from "../lib/design-system";

const failureDescriptions: Record<string, string> = {
  PROVIDER_TIMEOUT: "The model provider timed out within the bounded request window.",
  PROVIDER_RATE_LIMITED: "The model provider rate limit interrupted this attempt.",
  PROVIDER_STRUCTURED_OUTPUT_INVALID: "The provider returned malformed structured output; no plan was accepted.",
  PROVIDER_TOOL_ARGUMENTS_INVALID: "A model-generated tool call failed strict argument validation.",
  PROVIDER_CONTEXT_LIMIT: "The bounded planning input exceeded the provider context limit.",
  PLANNER_EXISTING_PATH_NOT_FOUND: "The proposed existing path was not present in the immutable repository index.",
  PLANNER_REPOSITORY_READ_FAILED: "A bounded repository read failed; no successful content was fabricated.",
  PLANNER_TOOL_LOOP_EXHAUSTED: "The finite planner loop ended without an acceptable proposal.",
  USER_CANCELLED: "The user cancelled this run. Late work cannot publish a plan.",
};

const toolLabels: Record<string, string> = {
  list_repository_files: "Listed repository files",
  read_repository_file: "Read repository file",
  search_repository_code: "Searched repository metadata",
  lookup_repository_references: "Looked up references",
  submit_code_change_proposal: "Submitted code-change proposal",
};

function number(value: unknown): string | null {
  return typeof value === "number" && Number.isFinite(value) ? value.toLocaleString() : null;
}

export function describeFailure(code: string | null, summary: string | null): string {
  if (code && failureDescriptions[code]) return failureDescriptions[code];
  return summary || "Planning stopped safely. Canonical state contains no accepted plan.";
}

export function summarizeTool(activity: PlannerToolActivity): string {
  const value = activity.activity;
  if (typeof value.path === "string") return value.path;
  if (Array.isArray(value.paths)) {
    const paths = value.paths.filter((item): item is string => typeof item === "string");
    if (paths.length) return paths.join(" · ");
  }
  const resultCount = number(value.result_count);
  if (resultCount !== null) return `${resultCount} bounded result${resultCount === "1" ? "" : "s"}`;
  const operationCount = number(value.operation_count);
  if (operationCount !== null) return `${operationCount} proposed operation${operationCount === "1" ? "" : "s"}`;
  return "Safe bounded activity recorded";
}

export type TimelineItem = {
  id: string;
  occurredAt: string;
  label: string;
  detail: string;
  tone: "normal" | "success" | "warning" | "error";
};

function eventItem(event: PlanningTimelineEvent): TimelineItem {
  const status = typeof event.payload.status === "string" ? event.payload.status : null;
  const code = typeof event.payload.error_code === "string"
    ? event.payload.error_code
    : typeof event.payload.detail_code === "string" ? event.payload.detail_code : null;
  const tone = event.event_name === "plan.ready" || status === "COMPLETED" || status === "READY"
    ? "success"
    : status === "FAILED" || status === "CANCELLED" ? "error"
      : status === "RETRYABLE_FAILED" ? "warning" : "normal";
  return {
    id: event.event_id,
    occurredAt: event.occurred_at,
    label: event.event_name.replaceAll(".", " "),
    detail: [status, code].filter(Boolean).join(" · ") || (event.stage ?? "run"),
    tone,
  };
}

export function buildTimeline(
  events: PlanningTimelineEvent[],
  models: PlannerModelActivity[],
  tools: PlannerToolActivity[],
): TimelineItem[] {
  const ordered = [
    ...events.map(eventItem),
    ...models.map((item) => ({
      id: `model:${item.execution_id}:${item.round_number}`,
      occurredAt: item.recorded_at,
      label: `Model round ${item.round_number}`,
      detail: `${item.telemetry.model} · ${item.telemetry.latency_ms.toLocaleString()} ms`,
      tone: "normal" as const,
    })),
    ...tools.map((item) => ({
      id: `tool:${item.execution_id}:${item.sequence}`,
      occurredAt: item.created_at,
      label: toolLabels[item.tool_name] ?? item.tool_name.replaceAll("_", " "),
      detail: item.error_code ?? summarizeTool(item),
      tone: item.status === "COMPLETED" ? "normal" as const : "warning" as const,
    })),
  ].sort((left, right) => left.occurredAt.localeCompare(right.occurredAt) || left.id.localeCompare(right.id));
  const seen = new Set<string>();
  return ordered.filter((item) => {
    if (seen.has(item.id)) return false;
    seen.add(item.id);
    return true;
  });
}

function StageIndicator({ run, workspace }: { run: AnalysisRun; workspace: PlanningWorkspaceData | null }) {
  const checkpoint = workspace?.checkpoints.at(-1) ?? run.orchestration_checkpoint;
  const artifact = workspace?.artifact;
  let label = run.current_step?.replaceAll("_", " ") ?? run.state;
  let detail = "Canonical server state";
  let tone = "normal";
  if (["IMPLEMENTING", "VERIFYING", "REPAIRING", "PREPARING_REVIEW", "WAITING_APPROVAL", "REJECTED"].includes(run.state)) {
    const presentation = getLifecyclePresentation(run.state);
    label = presentation?.label ?? run.state;
    detail = presentation?.primary ?? "Canonical execution state";
    tone = presentation?.tone ?? "normal";
  } else if (run.state === "CANCELLED") {
    label = "Cancelled";
    detail = "Cancellation is durable; late work cannot publish a plan.";
    tone = "error";
  } else if (run.state === "FAILED") {
    label = artifact ? "Run failed" : "Planning failed";
    detail = artifact ? "Execution stopped safely. Inspect retained execution evidence." : describeFailure(workspace?.failure_code ?? run.failure_code, workspace?.failure_summary ?? run.failure_summary);
    tone = "error";
  } else if (artifact) {
    label = "Plan ready";
    detail = "Validated proposal ready for review; it has not been applied.";
    tone = "success";
  } else if (checkpoint?.status === "RETRYABLE_FAILED") {
    label = "Retrying planning";
    detail = describeFailure(checkpoint.error_code, null);
    tone = "warning";
  } else if (checkpoint?.status === "RUNNING") {
    label = "Planning in progress";
    detail = `Planner attempt ${checkpoint.attempt} is active.`;
  } else if (run.state === "ANALYZING") {
    label = "Analyzing repository";
    detail = "Planning begins only after canonical context is ready.";
  }
  return <div className="planning-stage" data-tone={tone} role="status"><span>Current stage</span><strong>{label}</strong><p>{detail}</p>{checkpoint ? <small>Generation {checkpoint.generation} · attempt {checkpoint.attempt} · version {workspace?.run_version ?? run.run_version}</small> : null}</div>;
}

function TokenSummary({ models }: { models: PlannerModelActivity[] }) {
  const aggregate = (select: (item: PlannerModelActivity) => number | null): number | null => {
    const values = models.map(select);
    return values.length > 0 && values.every((value): value is number => value !== null)
      ? values.reduce((sum, value) => sum + value, 0)
      : null;
  };
  const tokens = {
    input: aggregate((item) => item.telemetry.usage.input_tokens),
    output: aggregate((item) => item.telemetry.usage.output_tokens),
    cached: aggregate((item) => item.telemetry.usage.cached_input_tokens),
    reasoning: aggregate((item) => item.telemetry.usage.reasoning_tokens),
    total: aggregate((item) => item.telemetry.usage.total_tokens),
    latency: models.reduce((sum, item) => sum + item.telemetry.latency_ms, 0),
  };
  const displayTokens = (value: number | null) => value === null ? "Unavailable" : value.toLocaleString();
  const costs = models.map((item) => item.telemetry.estimated_cost?.amount_usd ?? null);
  const estimatedCost = costs.length > 0 && costs.every((item): item is string => item !== null)
    ? costs.reduce((sum, item) => sum + Number(item), 0)
    : null;
  const modelNames = [...new Set(models.map((item) => item.telemetry.model))];
  return (
    <section className="planning-section" aria-labelledby="telemetry-title">
      <div className="planning-section-heading"><h4 id="telemetry-title">Model telemetry</h4><span>{models.length} round{models.length === 1 ? "" : "s"}</span></div>
      {models.length === 0 ? <p className="planning-empty">No completed provider telemetry is available yet.</p> : (
        <>
          <p className="planning-models">{modelNames.join(" · ")}</p>
          <dl className="telemetry-grid">
            <div><dt>Input</dt><dd>{displayTokens(tokens.input)}</dd></div>
            <div><dt>Output</dt><dd>{displayTokens(tokens.output)}</dd></div>
            <div><dt>Total</dt><dd>{displayTokens(tokens.total)}</dd></div>
            <div><dt>Cached</dt><dd>{displayTokens(tokens.cached)}</dd></div>
            <div><dt>Reasoning</dt><dd>{displayTokens(tokens.reasoning)}</dd></div>
            <div><dt>Latency</dt><dd>{tokens.latency.toLocaleString()} ms</dd></div>
          </dl>
          <p className="estimated-cost"><strong>Estimated cost</strong> {estimatedCost === null ? "Unavailable — pricing was not configured for every call." : `$${estimatedCost.toFixed(6)} USD`}</p>
        </>
      )}
    </section>
  );
}

export function PlanningWorkspace({
  run,
  workspace,
  loading,
  problem,
  connection,
  streamProblem,
  mutating,
  onRefresh,
  onResume,
  onCancel,
}: {
  run: AnalysisRun;
  workspace: PlanningWorkspaceData | null;
  loading: boolean;
  problem: string | null;
  connection: ConnectionState;
  streamProblem: string | null;
  mutating: boolean;
  onRefresh: () => void;
  onResume: () => void;
  onCancel: () => void;
}) {
  const artifact = workspace?.artifact;
  const checkpoint = workspace?.checkpoints.at(-1) ?? run.orchestration_checkpoint;
  const timeline = buildTimeline(workspace?.timeline ?? [], workspace?.model_activity ?? [], workspace?.tool_activity ?? []);
  const canCancel = run.state === "PLANNING" && !artifact;
  const canResume = run.state === "PLANNING" && (checkpoint?.status === "WAITING_CAPABILITY" || run.current_step === "PLAN_READY");
  return (
    <section className="planning-workspace" aria-labelledby="planning-workspace-title">
      <div className="planning-workspace-heading"><div><span>05</span><h3 id="planning-workspace-title">Agent planning workspace</h3></div><small data-state={connection}>{connection}</small></div>
      <StageIndicator run={run} workspace={workspace} />
      {streamProblem ? <div className="stream-notice" role="status"><strong>Live updates interrupted</strong><span>Canonical state is retained. {streamProblem}</span><button className="text-button" type="button" onClick={onRefresh}>Refresh canonical state</button></div> : null}
      {problem ? <div className="error-notice" role="alert"><strong>Planning workspace unavailable</strong><span>{problem}</span><button className="text-button" type="button" onClick={onRefresh}>Retry canonical load</button></div> : null}
      {loading && !workspace ? <div className="loading-state" role="status" aria-busy="true">Loading durable planning records…</div> : null}
      <div className="planning-actions">
        {canResume ? <button className="secondary-button" disabled={mutating} type="button" onClick={onResume}>{run.current_step === "PLAN_READY" ? "Start isolated implementation" : "Resume durable planning"}</button> : null}
        {canCancel ? <button className="text-button danger-action" disabled={mutating} type="button" onClick={onCancel}>Cancel planning</button> : null}
      </div>

      <section className="planning-section" aria-labelledby="context-summary-title">
        <div className="planning-section-heading"><h4 id="context-summary-title">Grounding context</h4><span>{run.context?.status ?? "PENDING"}</span></div>
        {run.context ? <><p className="context-stack">{run.index?.structure.languages.map((item) => item.language).join(" · ") || "Stack unavailable"}{run.index?.structure.frameworks.length ? ` · ${run.index.structure.frameworks.map((item) => item.framework).join(" · ")}` : ""}</p><ul className="context-file-summary">{run.context.ranked_candidates.filter((item) => item.selected).map((item) => <li key={item.path}><code>{item.path}</code><span>{item.confidence} · {item.relevance_reason}</span></li>)}</ul><p className="budget-summary">{run.context.budget.files_selected}/{run.context.budget.max_files} files · ~{run.context.budget.selected_estimated_tokens.toLocaleString()} tokens{run.context.budget.truncated ? " · truncated by budget" : ""}</p>{run.context.partial_reasons.length ? <p className="partial-note">Partial context: {run.context.partial_reasons.join(" · ")}</p> : null}</> : <p className="planning-empty">Canonical context is not ready. No plan is shown.</p>}
      </section>

      <section className="planning-section plan-panel" aria-labelledby="plan-title">
        <div className="planning-section-heading"><h4 id="plan-title">Implementation plan</h4><span>{artifact ? "READY" : run.state === "FAILED" ? "FAILED" : run.state === "CANCELLED" ? "CANCELLED" : "IN PROGRESS"}</span></div>
        {!artifact ? <p className="planning-empty">{run.state === "FAILED" || run.state === "CANCELLED" ? "No validated plan was accepted." : "Waiting for a validated persisted plan. No placeholder plan is displayed."}</p> : <><p className="plan-objective">{artifact.plan.objective}</p><ol className="plan-steps">{artifact.plan.steps.map((step) => <li key={step.order}><div><span>{String(step.order).padStart(2, "0")}</span><strong>{step.title}</strong></div><p>{step.description}</p><ul>{step.paths.map((path) => <li key={`${path.kind}:${path.path}`}><code>{path.path}</code><span data-kind={path.kind}>{path.kind}</span><small>{path.reason}</small></li>)}</ul>{step.depends_on.length ? <small>Depends on step {step.depends_on.join(", ")}</small> : null}</li>)}</ol><div className="verification-intentions"><strong>Verification intentions</strong>{artifact.plan.verification.map((item) => <div key={`${item.command}:${item.purpose}`}><code>{item.command}</code><span>{item.purpose}</span></div>)}</div>{artifact.plan.risks.length ? <p><strong>Risks</strong> {artifact.plan.risks.join(" · ")}</p> : null}{artifact.plan.assumptions.length ? <p><strong>Assumptions</strong> {artifact.plan.assumptions.join(" · ")}</p> : null}</>}
      </section>

      <section className="planning-section" aria-labelledby="proposal-title">
        <div className="planning-section-heading"><h4 id="proposal-title">Accepted planning proposal</h4><span>{artifact?.proposal.operations.length ?? 0} changes</span></div>
        {!artifact ? <p className="planning-empty">No accepted proposal is available.</p> : <><p>{artifact.proposal.summary}</p><ul className="proposal-list">{artifact.proposal.operations.map((operation) => <li key={operation.path}><span data-operation={operation.operation}>{operation.operation}</span><code>{operation.path}</code><p>{operation.justification}</p></li>)}</ul><p className="unapplied-note">{run.state === "PLANNING" ? "Proposal only — no repository file was changed and no command was run." : "Original planning artifact. Actual application, verification and repair outcomes appear in execution history."}</p></>}
      </section>

      <section className="planning-section" aria-labelledby="tool-activity-title">
        <div className="planning-section-heading"><h4 id="tool-activity-title">Tool activity</h4><span>{workspace?.tool_activity.length ?? 0} records</span></div>
        {!workspace?.tool_activity.length ? <p className="planning-empty">No durable tool activity is available yet.</p> : <ol className="tool-feed">{workspace.tool_activity.map((item) => <li className="evidence-enter" key={`${item.execution_id}:${item.sequence}`} data-status={item.status}><div><span>#{item.sequence}</span><strong>{toolLabels[item.tool_name] ?? item.tool_name}</strong><small>{item.latency_ms.toLocaleString()} ms</small></div><p>{item.error_code ?? summarizeTool(item)}</p><code>round {item.round_number} · {item.status}</code></li>)}</ol>}
      </section>

      <TokenSummary models={workspace?.model_activity ?? []} />

      <section className="planning-section" aria-labelledby="run-timeline-title">
        <div className="planning-section-heading"><h4 id="run-timeline-title">Durable run timeline</h4><span>{timeline.length} entries</span></div>
        {timeline.length === 0 ? <p className="planning-empty">No durable timeline entries are available yet.</p> : <ol className="planning-timeline">{timeline.map((item) => <li className="evidence-enter" key={item.id} data-tone={item.tone}><time dateTime={item.occurredAt}>{new Date(item.occurredAt).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}</time><div><strong>{item.label}</strong><span>{item.detail}</span></div></li>)}</ol>}
        {workspace?.history_truncated ? <p className="partial-note">Older durable history is outside this bounded workspace projection.</p> : null}
      </section>
    </section>
  );
}
