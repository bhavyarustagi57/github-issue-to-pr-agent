export type AgentRunState =
  | "CREATED"
  | "ANALYZING"
  | "PLANNING"
  | "IMPLEMENTING"
  | "VERIFYING"
  | "REPAIRING"
  | "PREPARING_REVIEW"
  | "WAITING_APPROVAL"
  | "PR_CREATING"
  | "COMPLETED"
  | "FAILED"
  | "CANCELLED"
  | "REJECTED"
  | "BLOCKED_STALE_BASE";

export type RunCreatedPayload = {
  kind: "synthetic_infrastructure" | "repository_analysis";
  state: "CREATED";
  version: number;
  preparation_id?: string | null;
  base_sha?: string | null;
};

export type RunStateChangedPayload = {
  previous_state: AgentRunState;
  current_state: AgentRunState;
  reason_code: string | null;
  version: number;
  logical_job_id: string;
  attempt: number;
};

export type AnalysisEventPayload = {
  milestone: "QUEUED" | "SCANNING" | "INDEX_READY" | "CONTEXT_READY" | "ANALYSIS_READY" | "FAILED" | "CANCELLED";
  status: "PENDING" | "RUNNING" | "READY" | "PARTIAL" | "FAILED" | "CANCELLED";
  analysis_version: number;
  attempt: number;
  index_digest: string | null;
  context_digest: string | null;
  partial: boolean;
  weak_evidence: boolean;
  error_code: string | null;
};

export type OrchestrationEventPayload = {
  stage: AgentRunState;
  status: "PENDING" | "RUNNING" | "COMPLETED" | "RETRYABLE_FAILED" | "FAILED" | "CANCELLED" | "WAITING_CAPABILITY";
  generation: number;
  attempt: number;
  run_version: number;
  work_completed: boolean;
  retryable: boolean;
  error_code: string | null;
  capability: string;
  detail_code: string | null;
};

export type ExecutionCommandEventPayload = {
  implementation_attempt_id: string;
  command_id: string;
  sequence: number;
  kind: "INSTALL" | "BUILD" | "LINT" | "TEST";
  status: "STARTED" | "COMPLETED";
  exit_code: number | null;
  duration_ms: number | null;
  timed_out: boolean;
  output_truncated: boolean;
  failure_code: string | null;
};

export type ExecutionOutputEventPayload = {
  implementation_attempt_id: string;
  command_id: string;
  command_sequence: number;
  chunk_sequence: number;
  stream: "stdout" | "stderr";
  content: string;
  byte_count: number;
};

type Envelope<TPayload> = {
  schema_version: 1;
  event_id: string;
  run_id: string;
  sequence: number;
  occurred_at: string;
  stage: AgentRunState | null;
  payload: TPayload;
};

export type RunEvent =
  | { name: "run.created"; envelope: Envelope<RunCreatedPayload> }
  | { name: "run.state_changed"; envelope: Envelope<RunStateChangedPayload> }
  | { name: AnalysisEventName; envelope: Envelope<AnalysisEventPayload> }
  | { name: OrchestrationEventName; envelope: Envelope<OrchestrationEventPayload> }
  | { name: ExecutionCommandEventName; envelope: Envelope<ExecutionCommandEventPayload> }
  | { name: "execution.output"; envelope: Envelope<ExecutionOutputEventPayload> };

export type AnalysisEventName =
  | "analysis.queued"
  | "analysis.started"
  | "analysis.indexed"
  | "analysis.context_selected"
  | "analysis.completed"
  | "analysis.failed"
  | "analysis.cancelled";

export type OrchestrationEventName =
  | "orchestration.queued"
  | "orchestration.started"
  | "orchestration.checkpointed"
  | "orchestration.retry_scheduled"
  | "orchestration.recovered"
  | "orchestration.failed"
  | "orchestration.cancelled"
  | "plan.ready"
  | "implementation.executed"
  | "verification.passed"
  | "verification.failed"
  | "repair.applied";

export type ExecutionCommandEventName =
  | "execution.command_started"
  | "execution.command_completed";

export type ConnectionState = "idle" | "connecting" | "connected" | "reconnecting" | "offline" | "failed";

export type RunStoreState = {
  runId: string | null;
  events: RunEvent[];
  highestSequence: number;
  lastEventId: string | null;
  latestEventType: RunEvent["name"] | null;
  projectedState: AgentRunState | null;
  connection: ConnectionState;
  reconnectAttempt: number;
  error: string | null;
  requestId: string | null;
};

export const initialRunStore: RunStoreState = {
  runId: null,
  events: [],
  highestSequence: 0,
  lastEventId: null,
  latestEventType: null,
  projectedState: null,
  connection: "idle",
  reconnectAttempt: 0,
  error: null,
  requestId: null,
};

export type RunStoreAction =
  | { type: "run_started"; runId: string; state: AgentRunState; requestId: string | null }
  | { type: "event_received"; event: RunEvent }
  | { type: "connection"; connection: ConnectionState; attempt?: number }
  | { type: "error"; message: string; connection?: ConnectionState }
  | { type: "reset" };

function project(events: RunEvent[], initial: AgentRunState | null): AgentRunState | null {
  return events.reduce<AgentRunState | null>((state, event) => {
    if (event.name === "run.created") return event.envelope.payload.state;
    if (event.name === "run.state_changed") return event.envelope.payload.current_state;
    return state;
  }, initial);
}

export function runStoreReducer(state: RunStoreState, action: RunStoreAction): RunStoreState {
  switch (action.type) {
    case "reset":
      return initialRunStore;
    case "run_started":
      return {
        ...initialRunStore,
        runId: action.runId,
        projectedState: action.state,
        requestId: action.requestId,
        connection: "connecting",
      };
    case "connection":
      return {
        ...state,
        connection: action.connection,
        reconnectAttempt: action.attempt ?? 0,
        error: action.connection === "connected" ? null : state.error,
      };
    case "error":
      return { ...state, error: action.message, connection: action.connection ?? state.connection };
    case "event_received": {
      if (state.runId && action.event.envelope.run_id !== state.runId) return state;
      if (state.events.some((event) => event.envelope.event_id === action.event.envelope.event_id)) return state;
      const events = [...state.events, action.event].sort((left, right) => left.envelope.sequence - right.envelope.sequence);
      const latest = events.at(-1) ?? null;
      return {
        ...state,
        events,
        highestSequence: latest?.envelope.sequence ?? 0,
        lastEventId: latest?.envelope.event_id ?? null,
        latestEventType: latest?.name ?? null,
        projectedState: project(events, state.projectedState),
        error: null,
      };
    }
  }
}

const states = new Set<AgentRunState>([
  "CREATED", "ANALYZING", "PLANNING", "IMPLEMENTING", "VERIFYING", "REPAIRING",
  "PREPARING_REVIEW", "WAITING_APPROVAL", "PR_CREATING", "COMPLETED", "FAILED",
  "CANCELLED", "REJECTED", "BLOCKED_STALE_BASE",
]);
const uuidPattern = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const eventIdPattern = /^evt_[0-9a-f]{32}$/;
const digestPattern = /^[0-9a-f]{64}$/;
const analysisNames = new Set<AnalysisEventName>([
  "analysis.queued", "analysis.started", "analysis.indexed", "analysis.context_selected",
  "analysis.completed", "analysis.failed", "analysis.cancelled",
]);
const orchestrationNames = new Set<OrchestrationEventName>([
  "orchestration.queued", "orchestration.started", "orchestration.checkpointed",
  "orchestration.retry_scheduled", "orchestration.recovered", "orchestration.failed",
  "orchestration.cancelled", "plan.ready", "implementation.executed",
  "verification.passed", "verification.failed", "repair.applied",
]);
const executionCommandNames = new Set<ExecutionCommandEventName>([
  "execution.command_started", "execution.command_completed",
]);
const safeCodePattern = /^[A-Z][A-Z0-9_]{1,99}$/;
const capabilityPattern = /^[a-z][a-z0-9_]{1,63}$/;

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value && typeof value === "object" && !Array.isArray(value));
}

function isState(value: unknown): value is AgentRunState {
  return typeof value === "string" && states.has(value as AgentRunState);
}

export function parseRunEvent(name: string, rawData: string, sseId: string | null): RunEvent {
  let value: unknown;
  try { value = JSON.parse(rawData); } catch { throw new Error("The event payload was not valid JSON."); }
  if (!isRecord(value)) throw new Error("The event envelope was invalid.");
  if (name !== "run.created" && name !== "run.state_changed" &&
    !analysisNames.has(name as AnalysisEventName) &&
    !orchestrationNames.has(name as OrchestrationEventName) &&
    !executionCommandNames.has(name as ExecutionCommandEventName) &&
    name !== "execution.output") throw new Error("The event type is unsupported.");
  const envelopeId = value.event_id;
  if (
    value.schema_version !== 1 || typeof envelopeId !== "string" || !eventIdPattern.test(envelopeId) ||
    (sseId !== null && sseId !== envelopeId) || typeof value.run_id !== "string" || !uuidPattern.test(value.run_id) ||
    typeof value.sequence !== "number" || !Number.isInteger(value.sequence) || value.sequence < 1 ||
    typeof value.occurred_at !== "string" || Number.isNaN(Date.parse(value.occurred_at)) ||
    !(value.stage === null || isState(value.stage)) || !isRecord(value.payload)
  ) throw new Error("The event envelope did not match the durable contract.");

  const common = value as unknown as Envelope<Record<string, unknown>>;
  if (name === "run.created") {
    if ((common.payload.kind !== "synthetic_infrastructure" && common.payload.kind !== "repository_analysis") || common.payload.state !== "CREATED" ||
      typeof common.payload.version !== "number" || common.payload.version < 1) {
      throw new Error("The run.created payload was invalid.");
    }
    return { name, envelope: common as Envelope<RunCreatedPayload> };
  }
  if (name === "run.state_changed") {
    if (!isState(common.payload.previous_state) || !isState(common.payload.current_state) ||
    !(common.payload.reason_code === null || typeof common.payload.reason_code === "string") ||
    typeof common.payload.version !== "number" || common.payload.version < 1 ||
    typeof common.payload.logical_job_id !== "string" || !uuidPattern.test(common.payload.logical_job_id) ||
    typeof common.payload.attempt !== "number" || common.payload.attempt < 1) {
      throw new Error("The run.state_changed payload was invalid.");
    }
    return { name, envelope: common as Envelope<RunStateChangedPayload> };
  }
  if (orchestrationNames.has(name as OrchestrationEventName)) {
    const statuses = new Set([
      "PENDING", "RUNNING", "COMPLETED", "RETRYABLE_FAILED", "FAILED", "CANCELLED",
      "WAITING_CAPABILITY",
    ]);
    if (!isState(common.payload.stage) || !statuses.has(String(common.payload.status)) ||
      typeof common.payload.generation !== "number" || !Number.isInteger(common.payload.generation) || common.payload.generation < 1 ||
      typeof common.payload.attempt !== "number" || !Number.isInteger(common.payload.attempt) || common.payload.attempt < 1 || common.payload.attempt > 5 ||
      typeof common.payload.run_version !== "number" || !Number.isInteger(common.payload.run_version) || common.payload.run_version < 1 ||
      typeof common.payload.work_completed !== "boolean" || typeof common.payload.retryable !== "boolean" ||
      !(common.payload.error_code === null || (typeof common.payload.error_code === "string" && safeCodePattern.test(common.payload.error_code))) ||
      typeof common.payload.capability !== "string" || !capabilityPattern.test(common.payload.capability) ||
      !(common.payload.detail_code === null || (typeof common.payload.detail_code === "string" && safeCodePattern.test(common.payload.detail_code)))) {
      throw new Error("The orchestration event payload was invalid.");
    }
    return { name: name as OrchestrationEventName, envelope: common as Envelope<OrchestrationEventPayload> };
  }
  if (executionCommandNames.has(name as ExecutionCommandEventName)) {
    const kinds = new Set(["INSTALL", "BUILD", "LINT", "TEST"]);
    const expectedStatus = name === "execution.command_started" ? "STARTED" : "COMPLETED";
    if (typeof common.payload.implementation_attempt_id !== "string" || !uuidPattern.test(common.payload.implementation_attempt_id) ||
      typeof common.payload.command_id !== "string" || !uuidPattern.test(common.payload.command_id) ||
      typeof common.payload.sequence !== "number" || !Number.isInteger(common.payload.sequence) || common.payload.sequence < 1 || common.payload.sequence > 5 ||
      !kinds.has(String(common.payload.kind)) || common.payload.status !== expectedStatus ||
      !(common.payload.exit_code === null || (typeof common.payload.exit_code === "number" && Number.isInteger(common.payload.exit_code))) ||
      !(common.payload.duration_ms === null || (typeof common.payload.duration_ms === "number" && common.payload.duration_ms >= 0)) ||
      typeof common.payload.timed_out !== "boolean" || typeof common.payload.output_truncated !== "boolean" ||
      !(common.payload.failure_code === null || (typeof common.payload.failure_code === "string" && safeCodePattern.test(common.payload.failure_code)))) {
      throw new Error("The execution command payload was invalid.");
    }
    return { name: name as ExecutionCommandEventName, envelope: common as Envelope<ExecutionCommandEventPayload> };
  }
  if (name === "execution.output") {
    if (typeof common.payload.implementation_attempt_id !== "string" || !uuidPattern.test(common.payload.implementation_attempt_id) ||
      typeof common.payload.command_id !== "string" || !uuidPattern.test(common.payload.command_id) ||
      typeof common.payload.command_sequence !== "number" || !Number.isInteger(common.payload.command_sequence) || common.payload.command_sequence < 1 || common.payload.command_sequence > 5 ||
      typeof common.payload.chunk_sequence !== "number" || !Number.isInteger(common.payload.chunk_sequence) || common.payload.chunk_sequence < 1 ||
      (common.payload.stream !== "stdout" && common.payload.stream !== "stderr") ||
      typeof common.payload.content !== "string" || common.payload.content.length < 1 || common.payload.content.length > 16384 ||
      typeof common.payload.byte_count !== "number" || !Number.isInteger(common.payload.byte_count) || common.payload.byte_count < 1 || common.payload.byte_count > 16384) {
      throw new Error("The execution output payload was invalid.");
    }
    return { name, envelope: common as Envelope<ExecutionOutputEventPayload> };
  }
  const milestones = new Set(["QUEUED", "SCANNING", "INDEX_READY", "CONTEXT_READY", "ANALYSIS_READY", "FAILED", "CANCELLED"]);
  const statuses = new Set(["PENDING", "RUNNING", "READY", "PARTIAL", "FAILED", "CANCELLED"]);
  if (!milestones.has(String(common.payload.milestone)) || !statuses.has(String(common.payload.status)) ||
    typeof common.payload.analysis_version !== "number" || common.payload.analysis_version < 1 ||
    typeof common.payload.attempt !== "number" || common.payload.attempt < 1 ||
    !(common.payload.index_digest === null || (typeof common.payload.index_digest === "string" && digestPattern.test(common.payload.index_digest))) ||
    !(common.payload.context_digest === null || (typeof common.payload.context_digest === "string" && digestPattern.test(common.payload.context_digest))) ||
    typeof common.payload.partial !== "boolean" || typeof common.payload.weak_evidence !== "boolean" ||
    !(common.payload.error_code === null || typeof common.payload.error_code === "string")) {
    throw new Error("The analysis event payload was invalid.");
  }
  return { name: name as AnalysisEventName, envelope: common as Envelope<AnalysisEventPayload> };
}
