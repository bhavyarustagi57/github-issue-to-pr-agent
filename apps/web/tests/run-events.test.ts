import { describe, expect, it } from "vitest";

import { initialRunStore, parseRunEvent, runStoreReducer, type RunEvent } from "../lib/run-events";

const runId = "10000000-0000-4000-8000-000000000001";
const jobId = "20000000-0000-4000-8000-000000000002";

function created(sequence = 1): RunEvent {
  return {
    name: "run.created",
    envelope: {
      schema_version: 1,
      event_id: "evt_10000000000040008000000000000001",
      run_id: runId,
      sequence,
      occurred_at: "2026-08-29T10:00:00Z",
      stage: "CREATED",
      payload: { kind: "synthetic_infrastructure", state: "CREATED", version: 1 },
    },
  };
}

function changed(sequence = 2): RunEvent {
  return {
    name: "run.state_changed",
    envelope: {
      schema_version: 1,
      event_id: "evt_20000000000040008000000000000002",
      run_id: runId,
      sequence,
      occurred_at: "2026-08-29T10:00:01Z",
      stage: "ANALYZING",
      payload: { previous_state: "CREATED", current_state: "ANALYZING", reason_code: null, version: 2, logical_job_id: jobId, attempt: 1 },
    },
  };
}

describe("run event contract and store", () => {
  it("deduplicates by durable ID, orders by sequence, and projects state", () => {
    let state = runStoreReducer(initialRunStore, { type: "run_started", runId, state: "CREATED", requestId: "req_test" });
    state = runStoreReducer(state, { type: "event_received", event: changed() });
    state = runStoreReducer(state, { type: "event_received", event: created() });
    state = runStoreReducer(state, { type: "event_received", event: changed() });

    expect(state.events.map((event) => event.envelope.sequence)).toEqual([1, 2]);
    expect(state.events).toHaveLength(2);
    expect(state.projectedState).toBe("ANALYZING");
    expect(state.lastEventId).toBe(changed().envelope.event_id);
  });

  it("validates the SSE ID against the envelope and rejects malformed content", () => {
    const event = created();
    expect(parseRunEvent(event.name, JSON.stringify(event.envelope), event.envelope.event_id)).toEqual(event);
    expect(() => parseRunEvent(event.name, JSON.stringify(event.envelope), "evt_ffffffffffffffffffffffffffffffff")).toThrow(/durable contract/);
    expect(() => parseRunEvent("future.event", JSON.stringify(event.envelope), event.envelope.event_id)).toThrow(/unsupported/);
  });

  it("accepts bounded analysis milestones without projecting invented run state", () => {
    const event = {
      schema_version: 1,
      event_id: "evt_30000000000040008000000000000003",
      run_id: runId,
      sequence: 3,
      occurred_at: "2026-09-01T10:00:00Z",
      stage: "ANALYZING",
      payload: {
        milestone: "INDEX_READY",
        status: "RUNNING",
        analysis_version: 3,
        attempt: 1,
        index_digest: "a".repeat(64),
        context_digest: null,
        partial: false,
        weak_evidence: false,
        error_code: null,
      },
    };
    const parsed = parseRunEvent("analysis.indexed", JSON.stringify(event), event.event_id);
    expect(parsed.name).toBe("analysis.indexed");
    let state = runStoreReducer(initialRunStore, { type: "run_started", runId, state: "ANALYZING", requestId: null });
    state = runStoreReducer(state, { type: "event_received", event: parsed });
    expect(state.projectedState).toBe("ANALYZING");
  });

  it("accepts bounded orchestration checkpoints without treating events as canonical state", () => {
    const event = {
      schema_version: 1,
      event_id: "evt_40000000000040008000000000000004",
      run_id: runId,
      sequence: 4,
      occurred_at: "2026-09-01T10:00:02Z",
      stage: "PLANNING",
      payload: {
        stage: "PLANNING",
        status: "WAITING_CAPABILITY",
        generation: 1,
        attempt: 1,
        run_version: 3,
        work_completed: false,
        retryable: false,
        error_code: null,
        capability: "planner",
        detail_code: "CAPABILITY_NOT_IMPLEMENTED",
      },
    };
    const parsed = parseRunEvent("orchestration.checkpointed", JSON.stringify(event), event.event_id);
    expect(parsed.name).toBe("orchestration.checkpointed");
    let state = runStoreReducer(initialRunStore, { type: "run_started", runId, state: "PLANNING", requestId: null });
    state = runStoreReducer(state, { type: "event_received", event: parsed });
    expect(state.projectedState).toBe("PLANNING");
  });

  it("accepts and deduplicates the durable plan.ready projection", () => {
    const envelope = {
      schema_version: 1,
      event_id: "evt_50000000000040008000000000000005",
      run_id: runId,
      sequence: 5,
      occurred_at: "2026-09-03T10:00:03Z",
      stage: "PLANNING",
      payload: {
        stage: "PLANNING", status: "COMPLETED", generation: 1, attempt: 1,
        run_version: 4, work_completed: true, retryable: false, error_code: null,
        capability: "planner", detail_code: "PLAN_READY",
      },
    };
    const parsed = parseRunEvent("plan.ready", JSON.stringify(envelope), envelope.event_id);
    let state = runStoreReducer(initialRunStore, { type: "run_started", runId, state: "PLANNING", requestId: null });
    state = runStoreReducer(state, { type: "event_received", event: parsed });
    state = runStoreReducer(state, { type: "event_received", event: parsed });
    expect(state.events).toHaveLength(1);
    expect(state.latestEventType).toBe("plan.ready");
    expect(state.projectedState).toBe("PLANNING");
  });

  it("accepts bounded execution output without inventing terminal UI state", () => {
    const envelope = {
      schema_version: 1,
      event_id: "evt_60000000000040008000000000000006",
      run_id: runId,
      sequence: 6,
      occurred_at: "2026-09-03T10:00:04Z",
      stage: "IMPLEMENTING",
      payload: {
        implementation_attempt_id: "30000000-0000-4000-8000-000000000003",
        command_id: "40000000-0000-4000-8000-000000000004",
        command_sequence: 1,
        chunk_sequence: 1,
        stream: "stdout",
        content: "real output\n",
        byte_count: 12,
      },
    };
    const parsed = parseRunEvent("execution.output", JSON.stringify(envelope), envelope.event_id);
    expect(parsed.name).toBe("execution.output");
    let state = runStoreReducer(initialRunStore, { type: "run_started", runId, state: "IMPLEMENTING", requestId: null });
    state = runStoreReducer(state, { type: "event_received", event: parsed });
    expect(state.projectedState).toBe("IMPLEMENTING");
    expect(state.events).toHaveLength(1);
  });
});
