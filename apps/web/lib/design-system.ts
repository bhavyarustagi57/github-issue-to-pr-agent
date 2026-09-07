export const agentRunStates = [
  "CREATED",
  "ANALYZING",
  "PLANNING",
  "IMPLEMENTING",
  "VERIFYING",
  "REPAIRING",
  "PREPARING_REVIEW",
  "WAITING_APPROVAL",
  "PR_CREATING",
  "COMPLETED",
  "FAILED",
  "CANCELLED",
  "REJECTED",
  "BLOCKED_STALE_BASE",
] as const;

export type AgentRunState = (typeof agentRunStates)[number];
export type SemanticTone =
  | "neutral"
  | "active"
  | "informational"
  | "success"
  | "warning"
  | "error"
  | "blocked"
  | "cancelled"
  | "approval"
  | "approved";

export type LifecyclePresentation = {
  label: string;
  tone: SemanticTone;
  marker: "dot" | "ring" | "check" | "warning" | "stop" | "person" | "branch";
  activity: "none" | "event-driven";
  primary: string;
  secondary: string;
};

export const lifecyclePresentation: Record<AgentRunState, LifecyclePresentation> = {
  CREATED: {
    label: "Queued",
    tone: "neutral",
    marker: "ring",
    activity: "none",
    primary: "The run exists durably and is waiting to begin.",
    secondary: "Repository, issue, and immutable base binding.",
  },
  ANALYZING: {
    label: "Analyzing repository",
    tone: "active",
    marker: "dot",
    activity: "event-driven",
    primary: "Repository structure and bounded issue context are being derived.",
    secondary: "Current durable checkpoint, scope, and context budget.",
  },
  PLANNING: {
    label: "Planning implementation",
    tone: "active",
    marker: "dot",
    activity: "event-driven",
    primary: "A grounded implementation plan is being produced or is ready.",
    secondary: "Tool activity, attempt, model telemetry, and accepted proposal.",
  },
  IMPLEMENTING: {
    label: "Implementing in sandbox",
    tone: "active",
    marker: "dot",
    activity: "event-driven",
    primary: "Applying the accepted proposal and executing discovered commands inside isolation.",
    secondary: "Attempt identity, changed paths, and bounded command evidence.",
  },
  VERIFYING: {
    label: "Verifying implementation",
    tone: "active",
    marker: "dot",
    activity: "event-driven",
    primary: "Running required repository verification. Targeted checks alone cannot establish success.",
    secondary: "Command, result, duration, and bounded output evidence.",
  },
  REPAIRING: {
    label: "Repairing failed checks",
    tone: "warning",
    marker: "warning",
    activity: "event-driven",
    primary: "A bounded repair attempt is underway. The full relevant suite must pass afterward.",
    secondary: "Diagnosis, repair number, confidence, and remaining evidence.",
  },
  PREPARING_REVIEW: {
    label: "Preparing review",
    tone: "informational",
    marker: "ring",
    activity: "event-driven",
    primary: "Implementation and required verification succeeded. Review preparation is next; no approval or pull request exists.",
    secondary: "Verification association and accepted repair lineage.",
  },
  WAITING_APPROVAL: {
    label: "Human approval required",
    tone: "approval",
    marker: "person",
    activity: "none",
    primary: "The verified artifact is frozen. Inspect the canonical review and recorded human decision below.",
    secondary: "Diff, digest, verification evidence, and decision history.",
  },
  PR_CREATING: {
    label: "Creating approved pull request",
    tone: "active",
    marker: "branch",
    activity: "event-driven",
    primary: "The separately authorized publication workflow is reconciling GitHub writes.",
    secondary: "Last confirmed external step and durable GitHub identifiers.",
  },
  COMPLETED: {
    label: "Pull request created",
    tone: "success",
    marker: "check",
    activity: "none",
    primary: "GitHub pull-request identity is durably confirmed.",
    secondary: "PR URL, branch, commit, and execution summary.",
  },
  FAILED: {
    label: "Run failed",
    tone: "error",
    marker: "stop",
    activity: "none",
    primary: "The workflow stopped without establishing success.",
    secondary: "Safe failure code, retained evidence, and allowed recovery action.",
  },
  CANCELLED: {
    label: "Run cancelled",
    tone: "cancelled",
    marker: "stop",
    activity: "none",
    primary: "Cancellation is durable. In-flight work must terminate; late completion cannot override cancellation.",
    secondary: "Last confirmed checkpoint and retained evidence.",
  },
  REJECTED: {
    label: "Artifact rejected",
    tone: "error",
    marker: "stop",
    activity: "none",
    primary: "The human reviewer rejected this artifact. Verification evidence is retained; no GitHub write is authorized.",
    secondary: "Decision identity and retained review evidence; no write is authorized.",
  },
  BLOCKED_STALE_BASE: {
    label: "Blocked by stale base",
    tone: "blocked",
    marker: "warning",
    activity: "none",
    primary: "The repository base changed and the approved artifact is unsafe to publish.",
    secondary: "Captured and observed base identity; a new run is required.",
  },
};

export function isAgentRunState(value: string): value is AgentRunState {
  return (agentRunStates as readonly string[]).includes(value);
}

export function getLifecyclePresentation(value: string): LifecyclePresentation | null {
  return isAgentRunState(value) ? lifecyclePresentation[value] : null;
}
