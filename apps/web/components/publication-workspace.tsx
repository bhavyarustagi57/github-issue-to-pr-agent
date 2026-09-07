"use client";

import { useRef, useState } from "react";
import { publicationApi, safePullRequestUrl, type PublicationSnapshot } from "../lib/publication-api";
import type { ReviewView } from "../lib/review-api";
import { Icon, LifecycleStrip, Notice, StatusBadge } from "./ui-system";

const publicationSteps = [
  ["BRANCH_READY", "Branch ready"],
  ["TREE_READY", "Tree ready"],
  ["COMMIT_READY", "Commit created"],
  ["COMMIT_PUSHED", "Commit pushed"],
  ["PR_CREATED", "Pull request created"],
] as const;

function stepState(status: string, confirmed: string, step: typeof publicationSteps[number][0]) {
  const confirmedIndex = publicationSteps.findIndex(([value]) => value === confirmed);
  const stepIndex = publicationSteps.findIndex(([value]) => value === step);
  if (stepIndex <= confirmedIndex) return "confirmed";
  if (status === step || status === step.replace("_READY", "_ATTEMPTING") || (step === "COMMIT_PUSHED" && status === "PUSH_ATTEMPTING") || (step === "PR_CREATED" && status === "PR_ATTEMPTING")) return "active";
  return "pending";
}

export function PublicationWorkspace({ view, review, problem, onRefresh, onResume, onCancel, busy }: {
  view: PublicationSnapshot | null; review: ReviewView | null; problem: string | null;
  onRefresh: () => void; onResume: () => void; onCancel: () => void; busy: boolean;
}) {
  const [failure, setFailure] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const flight = useRef(false);
  const decision = review?.decisions.find(d => d.decision === "APPROVE");
  const operation = view?.operation;
  const link = safePullRequestUrl(operation?.pr_url ?? null, operation?.pr_number ?? null);
  const eligible = view && review && view.run_id === review.run_id && view.run_version === review.run_version && view.state === "WAITING_APPROVAL" && decision && !operation;
  const publish = async () => {
    if (!eligible || flight.current) return;
    flight.current = true;
    setSubmitting(true);
    setFailure(null);
    try {
      const name = `publication:${view.run_id}:${decision.id}:${view.run_version}`;
      const key = sessionStorage.getItem(name) ?? `publication-${crypto.randomUUID()}`;
      sessionStorage.setItem(name, key);
      await publicationApi.start(view.run_id, decision.id, view.run_version, key);
    } catch (error) {
      setFailure(error instanceof Error ? error.message : "Publication could not be requested.");
    } finally {
      flight.current = false;
      setSubmitting(false);
      onRefresh();
    }
  };
  const statusDetail = view?.state === "COMPLETED" && link ? "Pull request recorded" : view?.state === "PR_CREATING" ? "Publication in progress" : view?.state === "BLOCKED_STALE_BASE" ? "Base branch changed. Start a new run and review the new implementation." : view?.state === "FAILED" ? "Publication stopped. Any confirmed external results are retained below." : "Publication requires a durable approval and current GitHub write access.";
  return <section className="planning-section publication-workspace" aria-labelledby="publication-title">
    <div className="planning-workspace-heading"><div><span>08</span><h3 id="publication-title">Approved publication</h3></div><span>Separate safety gate</span></div>
    {view ? <LifecycleStrip state={view.state} meta={statusDetail} /> : null}
    {problem || failure ? <Notice title="Publication action unavailable" tone="error">{problem ?? failure}</Notice> : null}
    {eligible ? <Notice title="Approval confirmed; nothing published" tone="warning">Start the separate publication action only when the approved artifact should be written to GitHub.</Notice> : null}
    {operation ? <dl className="analysis-binding">
      <div><dt>Checkpoint</dt><dd>{operation.status}</dd></div>
      <div><dt>Last confirmed external step</dt><dd>{operation.confirmed_step}</dd></div>
      <div><dt>Branch</dt><dd>{operation.head_branch}</dd></div>
      <div><dt>Commit</dt><dd>{operation.commit_sha ?? "Not confirmed"}</dd></div>
      {operation.last_error_code ? <div><dt>Failure</dt><dd>{operation.last_error_code}</dd></div> : null}
      {operation.observed_base_sha ? <div><dt>Observed base</dt><dd>{operation.observed_base_sha}</dd></div> : null}
    </dl> : null}
    {operation ? <ol aria-label="Durable GitHub publication progress" className="publication-progress">{publicationSteps.map(([step, label]) => {
      const state = stepState(operation.status, operation.confirmed_step, step);
      return <li data-step-state={state} key={step}><Icon name={state === "confirmed" ? "check" : step === "PR_CREATED" ? "issue" : "branch"} size={20}/><div><strong>{label}</strong><small>{state === "confirmed" ? "Confirmed durably" : state === "active" ? "External step in progress" : "Not started"}</small></div></li>;
    })}</ol> : null}
    {link ? <div className="pr-success reveal-on-state"><Icon name="check" size={24}/><div><StatusBadge tone="success">Externally confirmed</StatusBadge><h3>Pull request #{operation?.pr_number} is ready for review.</h3><p>The approved artifact is recorded against branch <code>{operation?.head_branch}</code> and commit <code>{operation?.commit_sha}</code>.</p><a className="primary-button oauth-link" href={link} target="_blank" rel="noopener noreferrer">Open pull request #{operation?.pr_number}</a></div></div> : null}
    {eligible ? <div className="publication-actions"><button type="button" className="primary-button" disabled={busy || submitting || Boolean(problem)} onClick={() => void publish()}>Create approved pull request</button></div> : null}
    {view?.state === "PR_CREATING" ? <div className="publication-actions">
      <button type="button" className="secondary-button" disabled={busy} onClick={onResume}>Recover publication</button>
      <button type="button" className="text-button" disabled={busy || Boolean(operation?.status.endsWith("_ATTEMPTING")) || operation?.status === "PR_CREATED"} onClick={onCancel}>Cancel before next external step</button>
    </div> : null}
    <div className="planning-actions"><button type="button" className="text-button" onClick={onRefresh}>Refresh publication</button></div>
  </section>;
}
