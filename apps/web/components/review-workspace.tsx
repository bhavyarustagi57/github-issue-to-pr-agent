"use client";

import { useRef, useState } from "react";
import { reviewApi, type ReviewView } from "../lib/review-api";
import { LifecycleStrip, LoadingSkeleton, Notice, StatusBadge } from "./ui-system";

function diffStats(diff: string) {
  const lines = diff.split("\n");
  return {
    additions: lines.filter(line => line.startsWith("+") && !line.startsWith("+++")).length,
    deletions: lines.filter(line => line.startsWith("-") && !line.startsWith("---")).length,
  };
}

export function ReviewWorkspace({ view, problem, onRefresh, onResume, onCancel, busy }: {
  view: ReviewView | null; problem: string | null; onRefresh: () => void;
  onResume: () => void; onCancel: () => void; busy: boolean;
}) {
  const [submitting, setSubmitting] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const inFlight = useRef(false);
  const artifact = view?.artifact;
  // Never silently approve a display-truncated artifact, even if the server response is malformed.
  const displaySafe = Boolean(artifact && artifact.files.length <= 30 && artifact.files.reduce(
    (n, f) => n + f.diff.length + (f.before?.length ?? 0) + (f.after?.length ?? 0), 0) <= 2097152);
  const decide = async (decision: "APPROVE" | "REJECT") => {
    if (!view?.decision_eligible || !artifact || !displaySafe || inFlight.current) return;
    inFlight.current = true;
    setSubmitting(true);
    setFailure(null);
    try {
      const name = `review-decision:${view.run_id}:${view.artifact_id}:${view.run_version}:${decision}`;
      const key = window.sessionStorage.getItem(name) ?? `review-${crypto.randomUUID()}`;
      window.sessionStorage.setItem(name, key);
      await reviewApi.decide(view, decision, key);
      onRefresh();
    } catch (error) {
      setFailure(error instanceof Error ? error.message : "Decision could not be recorded. Refresh and retry.");
      onRefresh();
    } finally {
      inFlight.current = false;
      setSubmitting(false);
    }
  };
  return <section className="planning-section review-workspace" aria-labelledby="review-title">
    <div className="planning-workspace-heading"><div><span>07</span><h3 id="review-title">Canonical diff review</h3></div><span>Exact artifact</span></div>
    {view ? <LifecycleStrip state={view.state} meta={view.frozen_at ? `Frozen ${view.frozen_at}` : "Review artifact pending"} /> : null}
    <Notice title="Approval boundary" tone="informational">Approval records a decision on this exact verified artifact. It does not publish changes; publication remains a separate action.</Notice>
    {problem || failure ? <Notice title="Review action unavailable" tone="error">{problem ?? failure}</Notice> : null}
    <div className="planning-actions"><button type="button" className="text-button" onClick={onRefresh}>Refresh review</button></div>
    {!artifact ? view ? <p role="status">No frozen review artifact is available yet.</p> : <LoadingSkeleton label="Loading canonical review" lines={5} /> : null}
    {view?.state === "PREPARING_REVIEW" && !artifact ? <button type="button" className="secondary-button" disabled={busy} onClick={onResume}>Prepare or recover review</button> : null}
    {artifact && !displaySafe ? <p role="alert">The review exceeds display limits. Approval is unavailable.</p> : null}
    {artifact && displaySafe ? <>
      <dl className="analysis-binding">
        <div><dt>Captured base SHA</dt><dd><code>{artifact.base_sha}</code></dd></div>
        <div><dt>Artifact digest</dt><dd><code>{artifact.artifact_digest}</code></dd></div>
        <div><dt>Verified workspace digest</dt><dd><code>{artifact.workspace_digest}</code></dd></div>
        <div><dt>Full verification</dt><dd>PASS · {artifact.command_ids.length} recorded commands · attempt {artifact.verification_attempt_id}</dd></div>
        <div><dt>Accepted repair lineage</dt><dd>{artifact.repair_ids.length ? artifact.repair_ids.join(" → ") : "No repairs required"}</dd></div>
      </dl>
      <p>Command results and repair details are retained in execution history below. Whitespace and missing final newlines are part of the reviewed content.</p>
      <nav aria-label="Changed files" className="review-file-nav">{artifact.files.map((file, index) => {
        const stats = diffStats(file.diff);
        return <a href={`#review-file-${index}`} key={file.path}><span>{file.path}</span><small>+{stats.additions} −{stats.deletions}</small></a>;
      })}</nav>
      {artifact.files.map((file, index) => {
        const stats = diffStats(file.diff);
        return <details className="diff-file evidence-enter" id={`review-file-${index}`} key={file.path} open>
        <summary><span>{file.path}</span><StatusBadge tone={file.after === null ? "error" : file.before === null ? "success" : "informational"}>{file.before === null ? "Added" : file.after === null ? "Deleted" : "Modified"} · +{stats.additions} −{stats.deletions} · {file.mode}</StatusBadge></summary>
        <pre tabIndex={0} aria-label={`Diff for ${file.path}`}>{file.diff || "Empty file added or deleted; inspect exact content."}</pre>
        <details><summary>Exact before and after content</summary>
          <p>Before {file.before === null ? "(absent)" : `(${file.before.length} characters)`}</p><pre aria-label={`Before content for ${file.path}`} tabIndex={0}>{file.before ?? "[Absent]"}</pre>
          <p>After {file.after === null ? "(absent)" : `(${file.after.length} characters)`}</p><pre aria-label={`After content for ${file.path}`} tabIndex={0}>{file.after ?? "[Absent]"}</pre>
        </details>
      </details>})}
      {view?.decision_eligible ? <div className="review-decision-zone">
        <div><strong>Human decision required</strong><p>Review the complete artifact above. Nothing has been published.</p></div>
        <div className="planning-actions">
        <button type="button" className="primary-button" disabled={busy || submitting || Boolean(problem)} onClick={() => void decide("APPROVE")}>Approve exact artifact</button>
        <button type="button" className="secondary-button" disabled={busy || submitting || Boolean(problem)} onClick={() => void decide("REJECT")}>Reject artifact</button>
        </div>
      </div> : null}
    </> : null}
    {view?.decisions.slice(0, 1).map(d => <Notice role="status" tone={d.decision === "APPROVE" ? "success" : "error"} title={d.decision === "APPROVE" ? "Approval recorded" : "Rejection recorded"} key={d.id}>{d.created_at} · actor {d.actor_user_id}. {view.state === "CANCELLED" ? "Run cancelled; this historical decision cannot authorize work." : "The decision alone does not publish changes."}</Notice>)}
    {view && ["PREPARING_REVIEW", "WAITING_APPROVAL"].includes(view.state) ? <button type="button" className="text-button danger-action" disabled={busy || submitting} onClick={onCancel}>Cancel review run</button> : null}
  </section>;
}
