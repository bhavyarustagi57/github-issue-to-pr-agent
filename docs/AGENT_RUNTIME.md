# Durable Agent Runtime

**Implementation status:** Prompts 5.2–5.4 — COMPLETE / PASS; Prompt 6.2 initial implementation
orchestration — PASS / COMPLETE / FROZEN, with passing deterministic, database, async, and guarded
LOCAL Docker gates. Production immutable-image + runsc/Kata verification remains an unverified
deployment requirement, not a Prompt 6.2 blocker. Phase 6 is COMPLETE / AUDITED / FROZEN; Prompt 6.3 verification/
repair is PASS / COMPLETE / FROZEN after the operator's rebuilt-image local runc gate (`5 passed,
79 deselected, 1 warning in 137.85s`). Prompt 6.4 read-only execution history/UI is implemented;
deterministic/DB/async gates and the final operator post-repair Docker gate pass (`5 passed,
79 deselected, 1 warning in 165.87s`), with no subsequent relevant engineering code change. See
[VERIFICATION.md](VERIFICATION.md) for local-only evidence and the external live OpenAI blocker.

**Current production boundary:** Durable planning plus a fenced initial `IMPLEMENTING` attempt that
can apply the accepted proposal and execute discovered install/build/lint/test only through the
sandbox control service. Prompt 6.3 adds bounded verification/repair and a `PREPARING_REVIEW`
handoff only. Read-only execution UI now reconstructs PostgreSQL history; no review artifact, approval or GitHub writes exist.

## 1. Purpose

The agent runtime turns the canonical Phase 4 analysis result into a restart-safe, bounded,
observable workflow. PostgreSQL owns every run state, logical job, attempt checkpoint, lease, retry
decision, cancellation, and event. Redis/Dramatiq carries only opaque at-least-once wakeups.

An analysis that reaches `ANALYSIS_READY` creates a durable planning attempt. Its worker legally
transitions the run from `ANALYZING` to `PLANNING`, invokes the Prompt 5.3 planner, and accepts a
validated plan/proposal only after the existing lease/generation/version/cancellation guard. The
completed run remains `PLANNING` with `current_step=PLAN_READY`. Prompt 6.2 authenticated resume
then creates a durable attempt; fenced worker claim advances to `IMPLEMENTING`.

## 2. Canonical state machine

All state changes use the single transition guard in `app.domain.runs`. The graph remains:

```text
CREATED → ANALYZING → PLANNING → IMPLEMENTING → VERIFYING
                                                ↕    └→ PREPARING_REVIEW → WAITING_APPROVAL
                                             REPAIRING                       ├→ PLANNING
                                                                            ├→ REJECTED
                                                                            └→ PR_CREATING
                                                                                 ├→ COMPLETED
                                                                                 └→ BLOCKED_STALE_BASE

Cancellable active states → CANCELLED
Applicable non-terminal states → FAILED
```

Prompt 6.2 additionally owns `PLANNING/PLAN_READY → IMPLEMENTING` and checkpoint-only initial
execution completion. Prompt 6.3 uses `IMPLEMENTING → VERIFYING`, `VERIFYING → REPAIRING`,
`REPAIRING → VERIFYING` and successful `VERIFYING → PREPARING_REVIEW`. Later graph edges remain
planned. Repair count is durable and separately bounded from delivery/provider retries.

## 3. Durable identities and checkpoints

Three identities prevent at-least-once delivery from becoming duplicated work:

- `agent_runs.orchestration_generation` identifies the current orchestration lineage. It advances
  when planning is prepared and again when cancellation invalidates active work.
- `run_jobs` identifies one queue-visible attempt by `(run_id, stage, generation, attempt)` and
  stores its expected run version, request correlation, delivery count, lease, status, and safe
  last-error code.
- `orchestration_checkpoints` stores one immutable attempt identity plus mutable execution status,
  expected run version, completion/retry flags, bounded safe metadata, and timestamps.

Checkpoint statuses are `PENDING`, `RUNNING`, `COMPLETED`, `RETRYABLE_FAILED`, `FAILED`,
`CANCELLED`, and `WAITING_CAPABILITY`. Prior retry attempts are retained; a retry creates a new job
and checkpoint rather than erasing the failed attempt.

Before committing work, the worker must still own the lease and match the run ID, stage,
generation, attempt, expected run version, job ID, request ID, and non-cancelled state. Any mismatch
is stale work and cannot update canonical state.

## 4. Planning-stage flow

```text
Phase 4 analysis READY/PARTIAL with complete bound artifacts
→ transaction creates planning job + checkpoint + orchestration.queued
→ enqueue opaque payload after commit
→ worker locks run/job/checkpoint and validates the full binding
→ acquire lease and perform legal ANALYZING → PLANNING transition
→ invoke the registered planner within the configured timeout
→ persist delivery-scoped tool/provider evidence
→ atomically persist accepted artifact + complete checkpoint + emit plan.ready
```

Prompt 5.3 registers the production planner. Its checkpoint-only completion keeps the canonical
state at `PLANNING` while recording `PLAN_READY`; only a later authorized implementation prompt may
request the legal transition to `IMPLEMENTING`. Prompt 6.2 now makes that bounded request after an
authenticated resume and canonical attempt creation. An explicit empty test registry can exercise
the frozen `WAITING_CAPABILITY` fallback without making it the production path.

## 5. Retry policy

Retry ownership is centralized in the orchestrator. Dramatiq automatic retries are disabled for
the orchestration actor, and the Prompt 5.1 OpenAI SDK remains configured for zero retries.

- `ORCHESTRATION_MAX_ATTEMPTS` defaults to `3` and is constrained to `1..5`.
- Prompt 5.1 provider failures retain their typed retryability: timeout, connection, rate-limit,
  and temporary provider failures may retry; authentication, configuration, context-limit,
  refusal, malformed output, and policy/state failures do not retry.
- A retryable failure durably marks the current checkpoint, creates the next numbered job and
  checkpoint, bumps the run version, and records `orchestration.retry_scheduled` before enqueue.
- A non-retryable failure or exact budget exhaustion transitions the run to `FAILED` with a safe
  stable code and `orchestration.failed` event.

Retries are currently immediate. Backoff and a scheduled dispatcher are deferred until measured
provider/runtime behavior justifies them; the hard attempt bound prevents an unbounded loop.

## 6. Duplicate delivery, crash recovery, and resume

Duplicate delivery of an active or completed logical job is a no-op. An unexpired lease cannot be
stolen. After lease expiry, recovery increments the run version, rebinds the existing attempt to
the new expected version, and records `orchestration.recovered`; the old worker then fails the
lease/version guard if it returns late.

`POST /api/v1/runs/{run_id}/resume` is an authenticated, current-repository-authorized,
trusted-Origin, `If-Match`-guarded reconciliation endpoint. It reads PostgreSQL and either
redispatches pending work or reclaims an expired lease. It never treats Redis as evidence of work
or completion. Completed `PLAN_READY` creates/redispatches the Prompt 6.2 implementation attempt;
completed `IMPLEMENTATION_EXECUTED`, `WAITING_CAPABILITY`, failed, cancelled, and other
non-resumable outcomes are not silently restarted.

There is not yet an automatic expired-lease scanner. A lost post-commit queue delivery requires an
explicit resume request; this is a documented Prompt 5.2 operational limitation, not lost state.

## 7. Cancellation

Cancellation is durable and idempotent. The authenticated API records the actor/time, invalidates
the current generation and run version, marks active planning jobs/checkpoints cancelled, performs
the legal transition to `CANCELLED`, and commits durable cancellation events. A worker finishing
after cancellation cannot pass the generation/version/lease checks and its result is discarded.

Prompt 5.3 may have an in-flight provider/GitHub read when cancellation commits. The bounded stage
timeout and late-result guard prevent acceptance, but active transport interruption is not yet
cooperative. Later stages must add provider/runner cancellation and bounded cleanup without
weakening durable invalidation.

## 8. Events and reconstruction

The implemented strict durable event family is:

```text
orchestration.queued
orchestration.started
orchestration.checkpointed
orchestration.retry_scheduled
orchestration.recovered
orchestration.failed
orchestration.cancelled
plan.ready
implementation.executed
execution.command_started
execution.output
execution.command_completed
```

Each event contains bounded identifiers, generation, attempt, checkpoint status, retryability,
safe error code, and safe metadata as applicable. Events and outbox rows commit with canonical
state. The browser validates these schemas but does not infer independent state from them; refresh
uses the authorized run aggregate and planning-workspace projection. The latter reconstructs
bounded planning history, tool/model activity across retained attempts, and the accepted artifact
directly from PostgreSQL. Duplicate `plan.ready` delivery is deduplicated and cannot advance the
run beyond `PLANNING`.

## 9. Configuration

| Variable | Default | Bound | Purpose |
| --- | ---: | ---: | --- |
| `ORCHESTRATION_LEASE_SECONDS` | 120 | 30..600 | Exclusive worker lease duration |
| `ORCHESTRATION_STAGE_TIMEOUT_SECONDS` | 90 | 5..120 | Handler wall-clock timeout |
| `ORCHESTRATION_MAX_ATTEMPTS` | 3 | 1..5 | Total attempts for retryable stage failure |
| `PLANNER_MAX_ROUNDS` | 8 | 1..12 | Model/tool rounds per attempt |
| `PLANNER_MAX_TOOL_CALLS` | 24 | 1..64 | Total tool calls per attempt |
| `PLANNER_MAX_FILES_READ` | 12 | 1..50 | Distinct files read per attempt |
| `PLANNER_MAX_TOTAL_READ_CHARACTERS` | 262144 | 1024..1048576 | Cumulative source returned to the model |
| `PLANNER_MAX_PROPOSAL_CHARACTERS` | 524288 | 1024..2097152 | Full-file proposal text bound |

These settings contain no credentials and are safe to place in worker configuration. Queue
payloads contain no database, Redis, GitHub, OpenAI, session, or application secret.

## 10. Failure taxonomy and limitations

Stable orchestration failures distinguish malformed payload/binding, missing prerequisites,
corrupt durable state, stale work, cancellation, timeout, unavailable capability, provider failure,
and retry exhaustion. Raw provider exceptions, repository content, credentials, connection
strings, and stack traces are never persisted in user-facing checkpoint/event metadata.

Prompt 5.3 persists the structured plan, safe tool audit, and provider telemetry and validates
real/explicit-new paths. Prompt 5.4 makes those records observable without changing orchestration
authority. Phase 5 does not apply the proposal, run repository code or commands, verify or repair
changes, or create a GitHub mutation. See [PLANNER.md](PLANNER.md).

## Prompt 6.4 observation boundary

Execution history now reconstructs from PostgreSQL through the authenticated read-only
`execution-workspace` resource. It includes implementation, verification and repair deliveries,
exact command scopes/results and safe bounded output. SSE only triggers canonical refetch;
`verification.passed`, `verification.failed` and `repair.applied` are the implemented 6.3 milestones.
The existing version-guarded resume starts isolated implementation after PLAN_READY, and cancel
covers active implementation/verification/repair. Prompt 7.1 subsequently registers a review
handler on the same orchestration machinery; no new orchestrator exists. See [REVIEW.md](REVIEW.md).
Output-ingestion and bounded-replay audit repairs and required evidence are recorded in
[PHASE_6_AUDIT.md](PHASE_6_AUDIT.md).
