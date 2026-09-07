"use client";

import type { ExecutionWorkspace as History } from "../lib/execution-api";
import { LifecycleStrip, Notice, StatusBadge } from "./ui-system";

const reasons: Record<string, string> = {
  LOW_REPAIR_CONFIDENCE: "Repair confidence is below the required threshold.",
  REPEATED_FAILURE: "The normalized failure repeated; further repair stopped.",
  MAX_REPAIR_ATTEMPTS_REACHED: "The bounded repair budget was exhausted.",
  NON_REPAIRABLE_FAILURE: "Diagnosis did not authorize a code repair.",
  SANDBOX_COMMAND_POLICY_DENIED: "Policy denied execution. No process success is implied.",
  VERIFICATION_NON_REPAIRABLE: "Tooling, dependency, policy, timeout or infrastructure failure; not code-repair authorization.",
  VERIFICATION_SANDBOX_UNAVAILABLE: "Sandbox infrastructure was unavailable.",
  SANDBOX_CONTROL_UNAVAILABLE: "Sandbox control was unavailable.",
  VERIFICATION_COMMANDS_UNAVAILABLE: "No supported verification commands are available; not a pass.",
};
export function ExecutionWorkspace({ history, problem, state, onRefresh, onCancel, busy }: {
  history: History | null; problem: string | null; state: string;
  onRefresh: () => void; onCancel: () => void; busy: boolean;
}) {
  const active = ["IMPLEMENTING", "VERIFYING", "REPAIRING"].includes(state);
  const output = boundedOutput(history);
  return <section className="execution-workspace" aria-labelledby="execution-title">
    <div className="planning-workspace-heading"><div><span>06</span><h3 id="execution-title">Execution & verification</h3></div><span>Read-only evidence</span></div>
    <LifecycleStrip state={state} />
    {problem ? <Notice title="Execution history unavailable" tone="error">{problem}</Notice> : null}
    <div className="planning-actions"><button className="text-button" onClick={onRefresh} type="button" disabled={busy}>Refresh execution history</button>{active ? <button className="text-button danger-action" type="button" disabled={busy} onClick={onCancel}>Cancel run</button> : null}</div>
    {!history ? <p role="status">Loading durable execution history…</p> : <>
      <p>Full relevant suite: <strong>{history.full_suite_passed ? "PASS" : "Not established for the current handoff"}</strong></p>
      {history.failure_code ? <p className="partial-note">{history.failure_code} — {reasons[history.failure_code] ?? "Run stopped safely. Inspect retained attempt evidence."}</p> : null}
      <p className="execution-output-policy">Output is untrusted, backend-redacted text. Sensitive lines and incomplete streaming fragments are withheld. Excerpts are bounded and may be partial.</p>
      {!history.attempts.length ? <p>No execution attempts have been recorded.</p> : null}
      <ol className="execution-attempts">{history.attempts.slice(-40).map(attempt => <li className="evidence-enter" data-result={attempt.result ?? attempt.status} id={`attempt-${attempt.id}`} key={attempt.id}>
        <header><h4>{attempt.stage === "REPAIRING" ? `Repair attempt ${attempt.repair_number}` : attempt.stage === "VERIFYING" ? `Verification after ${attempt.repair_number} repairs` : "Initial implementation"}</h4><StatusBadge tone={attempt.result === "PASS" ? "success" : attempt.result === "FAIL" ? "error" : attempt.status === "RUNNING" ? "active" : "neutral"}>{attempt.status}{attempt.result ? ` · ${attempt.result}` : ""}</StatusBadge></header>
        <p>Generation {attempt.generation} · delivery {attempt.delivery} · <code>{attempt.id}</code></p>
        {attempt.parent_id ? <p>Parent attempt: <code>{attempt.parent_id}</code></p> : null}
        {attempt.started_at ? <p>Started <time dateTime={attempt.started_at}>{attempt.started_at}</time>{attempt.completed_at ? <> · finished <time dateTime={attempt.completed_at}>{attempt.completed_at}</time></> : null}</p> : null}
        {attempt.diagnosis_summary ? <p>{attempt.diagnosis_summary.slice(0, 2048)}</p> : null}
        {attempt.confidence !== null ? <p>Repair confidence: {Math.round(attempt.confidence * 100)}% · {attempt.repairable ? "Repair proposed" : "Not repairable"}</p> : null}
        {attempt.affected_files.length ? <ul aria-label="Repair affected files">{attempt.affected_files.slice(0, 12).map(path => <li key={path}><code>{path.slice(0, 1024)}</code></li>)}</ul> : null}
        {attempt.stage === "REPAIRING" ? <p>Application: {attempt.status === "COMPLETED" && attempt.result === "PASS" ? "Applied; subsequent verification required" : "Not accepted as applied"}</p> : null}
        {attempt.stop_code ? <p className="partial-note">{attempt.stop_code} — {reasons[attempt.stop_code] ?? "Attempt stopped; no further success is inferred."}</p> : null}
        {attempt.stage === "VERIFYING" ? <p>Targeted verification: {attempt.target_status} · Full relevant suite: {attempt.full_suite_passed ? "PASS" : "Not passed"}</p> : null}
        <ol className="execution-commands">{attempt.commands.slice(0, 5).map(command => {
          const { stdout, stderr } = output.get(command.id) ?? { stdout: "", stderr: "" };
          const clipped = stdout.length < command.stdout.length || stderr.length < command.stderr.length;
          return <li className="command-evidence evidence-enter" data-result={command.result} data-status={command.status} key={command.id}>
            <header><strong>{command.scope} · {command.kind}</strong><StatusBadge tone={command.result === "PASS" ? "success" : command.result === "FAIL" ? "error" : command.status === "RUNNING" ? "active" : "warning"}>{command.result}</StatusBadge></header>
            <code>{command.argv.join(" ")} · cwd {command.cwd}</code>
            <p>{command.classification} · exit {command.exit_code ?? "unavailable"} · {command.duration_ms === null ? "duration unavailable" : `${command.duration_ms} ms`}</p>
            {command.started_at ? <p><time dateTime={command.started_at}>{command.started_at}</time>{command.completed_at ? <> → <time dateTime={command.completed_at}>{command.completed_at}</time></> : null}</p> : null}
            {command.failure_code ? <p>{command.failure_code} — {reasons[command.failure_code] ?? (command.result === "FAIL" ? "Code failure; bounded diagnosis may assess repair eligibility." : "Execution did not establish success.")}</p> : null}
            {command.timed_out ? <p className="partial-note">Timed out</p> : null}
            {command.output_truncated || command.excerpt_truncated || clipped ? <p className="partial-note">Output truncated — this is not complete output.{command.output_truncated ? " Runner output limit reached." : " Bounded display excerpt."}</p> : null}
            <details className="terminal-block"><summary>Output · stdout {command.stdout_bytes} bytes · stderr {command.stderr_bytes} bytes</summary>
              <h5>stdout</h5><pre tabIndex={0} aria-label={`stdout command ${command.id}`}>{stdout || (command.stdout_bytes ? "No stdout in this bounded excerpt." : "No stdout recorded.")}</pre>
              <h5>stderr</h5><pre tabIndex={0} aria-label={`stderr command ${command.id}`}>{stderr || (command.stderr_bytes ? "No stderr in this bounded excerpt." : "No stderr recorded.")}</pre>
            </details>
            {command.status === "RUNNING" && !active ? <p>Last recorded command status; the run is {state}. This is not evidence of a still-running process.</p> : null}
          </li>;
        })}</ol>
      </li>)}</ol>
      {history.history_truncated || history.attempts.length > 40 ? <p className="partial-note">Older history is outside this bounded projection.</p> : null}
    </>}
  </section>;
}

function boundedOutput(history: History | null) {
  let remaining = 65536;
  const result = new Map<string, { stdout: string; stderr: string }>();
  for (const attempt of history?.attempts.slice(-40) ?? []) {
    for (const command of attempt.commands.slice(0, 5)) {
      const stdout = command.stdout.slice(0, Math.min(8192, remaining)); remaining -= stdout.length;
      const stderr = command.stderr.slice(0, Math.min(8192, remaining)); remaining -= stderr.length;
      result.set(command.id, { stdout, stderr });
    }
  }
  return result;
}
