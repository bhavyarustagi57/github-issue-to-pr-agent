# Observability and operational diagnostics

## Status and scope

Prompt 9.3 adds bounded operational evidence for the existing golden path. PostgreSQL remains the
canonical state store. Logs, readiness results and the diagnostic response are derived signals;
none can advance a run, authorize publication or repair canonical state.

No monitoring vendor, metrics server, tracing backend, deployment system or new product workflow
was introduced.

## Structured event contract

Application-owned operational records use `app.core.observability.emit_event`. Each record has:

- UTC `timestamp`, `severity`, stable dotted `event`, and bounded `component`;
- applicable correlation such as `request_id`, `run_id`, `repository_id`, `job_id`, `generation`,
  `attempt`, `run_version`, command/sandbox/publication identifiers and event sequence;
- bounded result, status, duration, retry/stale and safe error-code fields;
- provider latency, token counts and configured-price cost only when already reported durably.

Fields are allowlisted and scalar. Invalid event identities and unknown fields are dropped without
affecting the canonical workflow, and logging-sink exceptions are contained. Text passes through the Prompt 9.1
redactor; valid opaque identifiers use a restricted character grammar. Raw prompts, model output,
repository source, cookies, credentials, exception text and command output are forbidden. Python
logging records retain these as structured attributes so the runtime log collector can serialize
them without parsing prose. Existing handler formatting is an operational deployment choice.

Implemented event families are:

- `http.request.started|completed|failed` with request ID, route template, status and duration;
- `event.projection.completed|failed` for PostgreSQL-outbox to Redis wakeups;
- `worker.analysis.completed|failed|rejected`;
- `worker.stage.started|completed|failed|rejected|capability_unavailable`.

The durable `run_events` sequence remains the complete lifecycle projection. Output events are not
duplicated into application logs, preventing large or high-volume log payloads.

## Run diagnostics

`GET /api/v1/runs/{run_id}/diagnostics` performs the same session, owner and live repository-access
checks as other run resources. Cross-user access returns `RUN_NOT_FOUND`; revoked or absent sessions
fail through the existing authentication contract. Responses use `Cache-Control: no-store`.

The response is a coherent, read-only, bounded reconstruction from the run aggregate and existing
events, jobs, checkpoints, provider telemetry, implementation attempts, commands, verification
attempts, review, approval and publication records. It includes:

- current state/version/generation, timestamps and elapsed duration;
- the newest 50 event headers, without event payloads;
- the newest 30 jobs/checkpoints, delivery counts, retries, expired active leases and durations;
- at most 40 planning model records plus bounded repair telemetry totals;
- implementation/sandbox session and command counts, timeout/truncation/failure summaries;
- verification and repair counts against the configured repair bound;
- review, approval and publication step/reconciliation/PR identity.

Queries also cap implementation and verification attempts at 40 and commands at 100. Diagnostic
counts therefore describe the supported bounded workflow and never expose stdout, stderr, source,
diffs, prompts, provider bodies or free-form failure summaries. Cost is `null` unless every included
estimate came from configured environment pricing; token fields are `null` when unavailable.

## Health and readiness

`GET /health` is process liveness only and performs no dependency call.

`GET /ready` requires successful bounded PostgreSQL and Redis pings. When sandbox execution is
configured, it also requires the sandbox control plane's lightweight `/health` response. A failure
returns a safe 503 code identifying `DATABASE_UNAVAILABLE`, `REDIS_UNAVAILABLE`, or
`SANDBOX_CONTROL_UNAVAILABLE`. Success returns measured dependency latency and configuration-only
capability states for GitHub, the model provider and sandbox. `CONFIGURATION_ONLY` does not claim
remote GitHub/provider connectivity or repository-specific write permission; those are checked in
the relevant authenticated workflow.

The sandbox `/health` endpoint reports only control-process liveness and does not inspect the OCI
engine or execute repository code. Actual OCI behavior remains visible through canonical attempts,
commands and failure codes.

## Provider, sandbox and publication evidence

Provider calls already persist validated provider/model, latency, token usage, opaque request IDs
and optional configured-price estimates. Diagnostics aggregate those safe fields and omit content.
Normalized orchestration errors show rate limits, timeouts and provider failures.

Sandbox evidence already persists immutable session IDs, discovered command classes, command
start/completion timestamps, duration, exit status, timeout, output truncation, byte counts and safe
failure codes. The diagnostic response aggregates these; the existing authorized execution resource
provides bounded redacted output when deeper inspection is required.

Publication diagnostics expose only durable intent/status, the last confirmed external step,
normalized error, reconciliation time and confirmed PR identity. `*_ATTEMPTING` without a confirmed
next step is an uncertain external outcome requiring reconciliation. A URL appears only after the
existing validated durable PR record confirms it.

## Metrics decision

Prompt 9.3 adds no process-local metrics endpoint. In-memory counters would reset, disagree across
workers and risk becoming a second state model. The bounded diagnostic endpoint and structured logs
provide the required evidence. A later deployment may derive low-cardinality rates and latency
histograms from these events without changing application state.

Recommended derived signals are counts/rates by component, event, stage, result and safe error code,
plus duration histograms by stage. Never label metrics with user, repository, run, job, request,
provider request, branch or PR identifiers.

## Retention and access

Application logs should inherit the deployment's restricted operator access and finite retention.
The repository does not prescribe a vendor or duration. Canonical record retention remains governed
by the data/security contracts. Diagnostics are user-scoped product reads, not an unauthenticated
admin inventory and not a substitute for audit history.
