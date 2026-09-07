# Operator runbook

This runbook covers the supported issue-to-PR path. Use safe codes and identifiers in tickets; do
not copy credentials, cookies, repository content, model content or full command output into logs.

## First response

1. Call `/health`. A failure means the API process or routing layer is unavailable.
2. Call `/ready`. Record the request ID and safe dependency error code. A 200 proves PostgreSQL and
   Redis reachability and, when configured, sandbox-control liveness at that moment.
3. With the affected user's authorized session, fetch the run and `/diagnostics`. Record `run_id`,
   state, version, generation, last event sequence, latest work item and safe error codes.
4. Correlate `request_id`, `run_id`, `job_id`, generation and attempt in structured logs. Treat the
   PostgreSQL diagnostic result as authoritative when logs or Redis delivery disagree.
5. Do not manually change run rows, retry counters, approvals or publication records.

## Alert-worthy conditions

Configure deployment alerts from structured events and readiness checks after measuring normal
traffic. Threshold numbers are intentionally deferred until a real baseline exists.

| Condition | Evidence | Initial action |
| --- | --- | --- |
| API unavailable | `/health` fails repeatedly | Check process/runtime and recent startup logs. |
| Required dependency unavailable | `/ready` returns a stable 503 code | Check only the named dependency and connection configuration. |
| Worker appears stuck | nonterminal run has old `updated_at`, RUNNING work and expired lease | Confirm worker health; use the existing authenticated recovery path if its preconditions hold. |
| Queue/retry accumulation | repeated `worker.stage.failed`, rising attempts/deliveries | Group by safe error code and stage; correct dependency/capability cause before recovery. |
| Stale delivery burst | repeated `worker.*.rejected` with `stale=true` | Check duplicate delivery, lease duration and worker clock health; canonical state is protected. |
| Provider degradation | provider timeout/rate-limit codes or latency shift | Check provider status/configuration; do not increase bounded retries blindly. |
| Sandbox degradation | readiness failure, timeout/policy/cleanup failure codes | Check control process and approved OCI runtime; never enable host fallback. |
| Verification/repair exhaustion | latest result FAIL/BLOCKED and repair count reaches bound | Inspect bounded execution evidence and leave the run terminal until a new authorized run. |
| Event projection backlog | `event.projection.failed` or outbox rows remain unpublished | Restore Redis, then run existing bounded outbox recovery; PostgreSQL events remain canonical. |
| Cancellation delay | cancellation requested while active work remains beyond its bound | Check worker and sandbox cleanup; do not force a state transition in the database. |
| Stale base | `BLOCKED_STALE_BASE` or publication error code | Start a new preparation/run from the new immutable base; old approval is not reusable. |
| Publication uncertainty | an `*_ATTEMPTING` step persists without confirmed successor | Reconcile GitHub using the existing idempotent operation before any retry. |
| Authorization anomaly | repeated 401/403/404 on diagnostics or writes | Investigate session/repository installation scope without exposing whether foreign runs exist. |

## Stuck run diagnosis

Compare `lifecycle.updated_at`, the newest event, and newest work item. A PENDING item without worker
delivery suggests queue transport; RUNNING with an unexpired lease suggests active work; RUNNING
with an expired lease is recoverable only through existing fenced recovery. `WAITING_CAPABILITY`
means required configuration is absent. A durable terminal state must not be reopened manually.

Redis loss may suppress live SSE wakeups while PostgreSQL remains correct. Restore Redis and refetch
canonical state. Missing or duplicate SSE messages never authorize work.

## Provider failure

Use aggregated latency/tokens plus the checkpoint error code. `PROVIDER_RATE_LIMITED`, timeout and
configuration errors have different remedies. Token values may be absent. Cost is meaningful only
when `cost_source` is `configured_environment`; otherwise treat it as unknown.

## Sandbox and verification failure

Use the sandbox session count, command timeout/truncation flags and safe failure codes. Fetch the
existing authorized execution workspace only when bounded redacted excerpts are necessary. Policy
denials are deterministic outcomes. Never rerun repository commands on the API/worker host.

For repair, compare repair count with `max_repair_attempts`, latest result and stop code. Do not
increase the bound during incident response.

## Publication uncertainty and stale base

Read `status`, `confirmed_step`, `last_error_code` and `last_reconciled_at`. An attempting status is
intent, not confirmation. Use the existing publication reconciliation path, which searches by the
deterministic approved identity. Never create a second branch, commit or PR manually to make the
run appear successful. `BLOCKED_STALE_BASE` requires a fresh run and approval.

## Evidence to preserve

Preserve safe timestamps, environment/release identity, request/run/job/checkpoint identifiers,
generation/version/attempt, normalized error codes, readiness outcomes and confirmed publication
identity. Avoid raw payloads and secrets. Escalate an engineering defect only with reproducible,
redacted evidence and a bounded failing test.

