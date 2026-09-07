# Draft API and Event Contract

**Status:** Planned product contract with platform, GitHub preparation, complete Phase 4 analysis,
and the complete Phase 5 planning/reconstruction/event boundary implemented

**Base prefix:** `/api/v1`

**Formats:** JSON over HTTPS; Server-Sent Events for run projections

## 1. Contract principles

- Fast, bounded operations use request/response HTTP. Long-running analysis, planning, implementation, verification, repair, and PR finalization are acknowledged with `202 Accepted` and run asynchronously.
- PostgreSQL owns canonical state. API responses read canonical state; events are projections of committed changes.
- Every protected request is authenticated and authorized for the user, run, GitHub installation, and repository scope on the server.
- Client-provided resource IDs are opaque identifiers, never proof of authorization.
- Schemas are typed and versioned. Unknown fields are rejected for mutation requests unless a schema explicitly permits extensions.
- All timestamps are UTC RFC 3339 strings. Provider timestamps are normalized while original identifiers remain available where required.
- Raw provider errors, stack traces, secrets, hidden model chain-of-thought, and unrestricted command output never appear in responses or events.

## 2. General HTTP conventions

### 2.1 Headers

| Header | Direction | Requirement |
| --- | --- | --- |
| `X-Request-ID` | request/response | **Implemented.** An ASCII ID matching `[A-Za-z0-9][A-Za-z0-9._:-]{0,127}` is propagated; absent, oversized, non-ASCII, or unsafe input is replaced. The effective ID is returned on every response. |
| `Idempotency-Key` | request | Required for retriable resource creation and approval/PR mutation endpoints identified below. Scoped to authenticated actor plus operation. |
| `If-Match` | request | Carries the quoted current run version or artifact digest where optimistic concurrency is required. |
| `ETag` | response | Represents a canonical resource version/digest for safe conditional mutation/refetch. |
| `Last-Event-ID` | SSE reconnect | Last processed durable event ID; query cursor may be used only when browser/header constraints require it. |
| `Retry-After` | response | Included for applicable rate limits or temporary unavailability. |

Prompt 4.3 retains exact-origin CORS only when `WEB_ORIGIN` is set. It permits `GET`/`POST` and
the `Content-Type`, `Idempotency-Key`, `If-Match`, `Last-Event-ID`, and `X-Request-ID` request headers, exposes
`X-Request-ID`, and allows credentials so the browser can send the opaque `HttpOnly`
application-session cookie. A wildcard origin remains forbidden.

Prompt 9.1 additionally exposes `Retry-After`. All API responses set `Cache-Control: no-store`,
`X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `X-Frame-Options: DENY`,
`Content-Security-Policy: frame-ancestors 'none'; base-uri 'none'`, and a Permissions-Policy
disabling camera, microphone and geolocation. Web responses have the equivalent baseline with
`base-uri 'self'; object-src 'none'`. This is a compatible CSP baseline, not a strict script CSP.
HSTS and TLS termination are deployment responsibilities. Production browser/callback origins
must be HTTPS; HTTP configuration URLs cannot embed credentials or fragments.

### 2.1a Ingress bounds (Prompt 9.1)

The API buffers at most 65,536 body bytes before route/body parsing, including chunked requests.
Larger bodies return `413 PAYLOAD_TOO_LARGE`; malformed Content-Length returns
`400 INVALID_CONTENT_LENGTH`; malformed JSON or JSON nesting above 32 returns `422 VALIDATION_ERROR`.
Pydantic field/array/identifier limits continue to apply afterward. Internal sandbox requests retain
their separate source/proposal/workspace/command byte limits and do not use this browser limit.

Per-process fixed 60-second windows enforce: 20 OAuth requests per peer across GET/POST connect
and callback; 240 repository/run ingress requests per peer; 120 authenticated read requests and
30 authenticated POST requests per canonical user across all repository/run routes. Repeated
session checks within one HTTP request consume only one user allowance. Health/readiness are
excluded. Rejection is `429 RATE_LIMIT_EXCEEDED`, retryable with a positive `Retry-After` in seconds.
The limiter holds at most 10,000 live identity/category buckets and rejects new entries when full.
It trusts the ASGI peer, not request-supplied forwarding headers. A trusted ingress must own proxy
identity, slow-request/header/connection limits and a shared budget for multiple API processes.
Restart resets local counters; these defaults are abuse controls, not measured capacity claims.

Product SSE authenticates before run/cursor lookup, checks ownership before cursor errors, and
revalidates session plus live repository access before each replay batch (at most 200 events).
Revocation, expiry or authorization unavailability closes the stream before another batch.
Only explicitly enabled local/test synthetic streams retain the diagnostic exemption; production
cannot enable that mode. Authentication does not retroactively withdraw already delivered bytes.

### 2.2 Authentication and sessions

Prompt 3.1 implements a server-established opaque session in an `HttpOnly`, `SameSite=Lax`,
path-scoped cookie (`Secure` in production). PostgreSQL stores only its SHA-256 hash and expiry.
The GitHub callback validates authenticated-encrypted expiring state and S256 PKCE. No provider token is stored in
browser storage. Prompt 3.2's preparation POST requires an exact `Origin` equal to `WEB_ORIGIN`
plus the custom `Idempotency-Key` header; the login POST remains protected by its state/PKCE
transaction.

Health liveness may be public and minimal. Readiness exposes no dependency secrets or internal topology. Every other endpoint is protected unless explicitly documented.

### 2.3 Authorization

Authorization checks occur for every request and include:

- authenticated application user;
- ownership/access to the AgentRun;
- active user-to-GitHub-installation mapping;
- repository within the installation scope;
- decision permissions and artifact/run version;
- current authorization immediately before external GitHub writes.

An inaccessible resource generally returns the contract's safe `NOT_FOUND` or `FORBIDDEN` behavior without revealing private resource existence.

### 2.4 Pagination

Lists use opaque cursor pagination:

```json
{
  "items": [],
  "page": {
    "next_cursor": null,
    "has_more": false
  }
}
```

Clients may request a bounded `limit`; server configuration owns the maximum. Cursors are opaque, signed or server-resolved, filter-specific, and not authorization tokens.

### 2.5 Validation and conflicts

- Syntactic/schema errors return `422` with safe field details.
- Authentication failure returns `401`; authorization failure returns `403` or safe `404` according to resource policy.
- Expected-version, duplicate-key mismatch, invalid transition, stale approval/base, and conflicting in-progress operation return `409` or `412` with a stable code.
- Rate limiting returns `429` and `Retry-After` when known.
- Accepted asynchronous work returns `202` with the canonical run/operation resource and current version.

### 2.6 Idempotency

For endpoints marked idempotent, the server stores a hash of the key, authenticated actor/scope, request fingerprint, and canonical result reference. Replaying the same key and fingerprint returns the original status/result. Reusing the key with different content returns `409 IDEMPOTENCY_KEY_REUSED`. Keys are never forwarded as secrets to providers or repository processes.

## 3. Error envelope

```json
{
  "error": {
    "code": "RUN_STATE_CONFLICT",
    "message": "The run changed before this action completed.",
    "request_id": "req_opaque",
    "details": [
      {
        "field": "run_version",
        "reason": "stale"
      }
    ],
    "retryable": false
  }
}
```

Prompt 2.1 responses always include `details` as a safe list (empty when no field detail applies).
`message` is not a stable machine interface; `code` is. `retryable` describes safe
application-level retry, not permission to bypass idempotency or limits. Validation responses omit
rejected values, readiness responses omit connection details, and unhandled errors expose neither
exception text nor stack traces.

### 3.1 Stable error categories

| Category | Example stable codes | Typical status |
| --- | --- | ---: |
| Validation | `VALIDATION_ERROR` (implemented), `INVALID_CURSOR`, `INVALID_PATH` | 400/422 |
| Authentication | `AUTHENTICATION_REQUIRED`, `SESSION_EXPIRED`, `OAUTH_STATE_INVALID`, `GITHUB_AUTHORIZATION_REVOKED` (implemented) | 401 |
| Authorization | `FORBIDDEN`, `INSTALLATION_ACCESS_REVOKED` (implemented), `REPOSITORY_NOT_AUTHORIZED` | 403/404 |
| Not found | `NOT_FOUND`, `RUN_NOT_FOUND`, `ISSUE_NOT_FOUND` | 404 |
| Conflict/state | `RUN_STATE_CONFLICT`, `ILLEGAL_TRANSITION`, `ALREADY_TERMINAL`, `IDEMPOTENCY_KEY_REUSED` | 409/412 |
| Stale state | `BASE_SHA_STALE`, `APPROVAL_STALE`, `ARTIFACT_MISMATCH` | 409/412 |
| Rate limit | `RATE_LIMITED`, `GITHUB_RATE_LIMITED`, `PROVIDER_RATE_LIMITED` | 429/503 |
| Provider | `PROVIDER_TIMEOUT`, `PROVIDER_UNAVAILABLE`, `PROVIDER_OUTPUT_INVALID`, `PROVIDER_CONFIGURATION_ERROR` | 502/503/500 |
| GitHub | `GITHUB_TIMEOUT`, `GITHUB_UNAVAILABLE`, `GITHUB_RESPONSE_INVALID`, `GITHUB_PERMISSION_LOST`, `BRANCH_PROTECTED`, `GITHUB_WRITE_AMBIGUOUS` | 409/502/503/504 |
| Sandbox | `SANDBOX_UNAVAILABLE`, `SANDBOX_TIMEOUT`, `SANDBOX_POLICY_VIOLATION`, `SANDBOX_RESOURCE_LIMIT` | 409/502/503 |
| Cancellation | `CANCELLATION_REQUESTED`, `CANCELLATION_TOO_LATE` | 202/409 |
| Internal | `INTERNAL_ERROR` | 500 |
| Dependency | `DATABASE_UNAVAILABLE` (implemented readiness failure) | 503 |

Raw GitHub/OpenAI/sandbox messages are mapped to safe categories and retained only in protected, redacted diagnostics where authorized.

### Internal sandbox control contract (Prompt 6.2)

This is not browser-public. A server-only bearer token authenticates the trusted worker to the
separately deployed sandbox service. Requests bind session, run, repository, preparation, base
branch/SHA, and source digest. Fixed internal endpoints create/clean a session, apply the accepted
proposal, return typed discovery, and stream NDJSON command output/final outcomes. The service has
no CORS surface, cookie/session authentication, arbitrary argv endpoint, or shell-string contract.
Output events are real bounded stdout/stderr chunks; safe failures expose codes rather than engine
diagnostics. `POST /api/v1/runs/{run_id}/resume` remains the authenticated product entry point that
durably creates/redispatches work.

Prompt 6.3 adds bearer-authenticated `POST /internal/v1/sessions/{session_id}/workspace-read`
with the existing exact-identity headers and a bounded `{manifest, selected}` body (maximum 2 MiB).
It returns schema version, source-manifest digest and at most 12 selected UTF-8 files with current
blob identities (64 KiB content total). This is internal server-to-sandbox traffic, never browser
CORS or a public repository-read endpoint. See [VERIFICATION.md](VERIFICATION.md).

## 4. Resource summaries

Conceptual response resources include:

- `GitHubConnection`: connection/installation status without credentials.
- `RepositorySummary`: internal ID, safe owner/name metadata, visibility, default branch, access status.
- `IssueSummary` and `IssueDetail`: live selection view, clearly distinct from the frozen run snapshot.
- `IssuePreparation`: immutable pre-run issue/default-branch/base-SHA binding with internal IDs,
  normalized issue metadata, capture time, and version; no credential or raw idempotency key.
- `AgentRun`: ID, source snapshot summary, state, version, orchestration generation, current stage,
  latest orchestration checkpoint, cancellation, failure/action requirement, timestamps, and
  artifact/PR links.
- `RepositoryAnalysis`: captured SHA, detected profile, budgets, selected-context references.
- `Plan`: schema version, ordered steps, validated paths, risks, created-at.
- `Attempt`: implementation/repair attempt, changed-file summary, command/test results.
- `ReviewArtifact`: immutable ID/version/digest, base SHA, diff/summary, verification and repair evidence, staleness.
- `Decision`: approval/rejection/revision actor and artifact association.
- `PullRequestResult`: operation status, deterministic branch, commit SHA, PR number/URL, safe failure/reconciliation state.

## 5. Draft REST surface

Product routes remain draft unless explicitly labeled. Phase 2 implements one guarded backend SSE
route and one local/test-only infrastructure diagnostic trigger; Prompt 2.3 consumes them through
the typed browser client. Neither is a production run-creation surface.

### 5.1 Health

The foundation routes are intentionally outside the future `/api/v1` product surface. `/health`
preserves the Phase 1 contract and never checks PostgreSQL. `/ready` performs one bounded
PostgreSQL `SELECT 1` followed by Redis `PING`; it is ready only when both checks succeed. Prompt 2.1 deliberately selected
`/ready` instead of the previously planned `/health/ready` path.

| Method | Path | Behavior |
| --- | --- | --- |
| `GET` | `/health` | **Implemented.** HTTP 200 with exactly `{"status":"ok"}`; process liveness only and no external dependency check. |
| `GET` | `/ready` | **Implemented.** HTTP 200 with `{"status":"ready"}` after PostgreSQL and Redis succeed; safe `DATABASE_UNAVAILABLE` or `REDIS_UNAVAILABLE` HTTP 503 otherwise. |

### 5.2 Session and GitHub connection

| Method | Path | Behavior |
| --- | --- | --- |
| `GET` | `/session` | **Implemented.** Current authenticated user and GitHub connection/installation-count summary; credentials omitted. |
| `GET` | `/github/connect` | **Implemented browser flow.** Top-level navigation creates the short-lived authenticated-encrypted state + S256 PKCE transaction cookie and responds `303` to the GitHub authorization URL. |
| `POST` | `/github/connect` | **Implemented compatibility form.** Creates the same transaction and returns only the redirect target as JSON; the browser does not use this cross-origin fetch form. |
| `GET` | `/github/callback` | **Implemented.** Validates transaction cookie/state/code, maps provider user/installations, establishes an opaque server session, and redirects to the fixed web origin. |
| `GET` | `/github/installations` | Lists installations the user is currently authorized to use. |
| `POST` | `/github/installations/{installation_id}/refresh` | Bounded metadata refresh; no repository mutation. |
| `DELETE` | `/github/connection` | Disconnects the application session/mapping; does not falsely claim to uninstall the GitHub App. |

### 5.3 Repositories and issues

| Method | Path | Behavior |
| --- | --- | --- |
| `GET` | `/repositories` | **Implemented.** Signed-cursor, bounded authorized repositories. Every page revalidates live user-installation access and uses GitHub's user-plus-installation repository endpoint. |
| `GET` | `/repositories/{repository_id}` | Authorized repository details and support-profile assessment. |
| `GET` | `/repositories/{repository_id}/issues` | **Implemented.** Signed-cursor open-issue pages after live repository authorization; pull requests are excluded. |
| `GET` | `/repositories/{repository_id}/issues/{issue_number}` | **Implemented.** Live selectable issue detail after current authorization; pull requests return safe not-found. |
| `POST` | `/repositories/{repository_id}/issues/{issue_number}/preparations` | **Implemented.** Requires `Idempotency-Key` and exact trusted `Origin`. With no stored result it re-reads the authorized open issue and live default-branch commit before creating the immutable binding (`201`). Exact same-user replay validates the fingerprint/binding plus active canonical repository mapping and returns the stored result without repeating creation/provider work (`200`). |

### 5.4 Agent runs

| Method | Path | Idempotency | Behavior |
| --- | --- | --- | --- |
| `POST` | `/runs` | Required | **Implemented for Phase 4 analysis.** Requires exact trusted `Origin`; revalidates session/current repository access; binds an immutable preparation; atomically creates run, analysis, logical job, and queued events; enqueues after commit; returns `202`, or `200` for exact replay. |
| `GET` | `/runs` | N/A | Lists runs visible to the authenticated user with cursor pagination. |
| `GET` | `/runs/{run_id}` | N/A | **Implemented.** Owning-session/current-repository-authorized aggregate with immutable source binding, index/context, progress, run version/orchestration generation, latest checkpoint, and safe failure state. |
| `POST` | `/runs/{run_id}/cancel` | Required | **Implemented for pending/running analysis and planning.** Requires exact Origin, `If-Match`, and idempotency key; generation/version/lease invalidation prevents stale completion. |
| `POST` | `/runs/{run_id}/retry` | Bounded | **Implemented.** Requires exact Origin and `If-Match`; failed analysis may create the next logical attempt up to the server maximum. |
| `POST` | `/runs/{run_id}/resume` | Version guarded | **Implemented for Prompt 5.2 orchestration reconciliation.** Requires exact trusted Origin and `If-Match`, authenticated ownership, and current repository authorization. PostgreSQL determines whether pending work is redispatched or an expired lease is recovered; Redis is never treated as state. |
| `GET` | `/runs/{run_id}/execution-workspace` | N/A | **Implemented in Prompt 6.4.** Owning HttpOnly session plus current repository authorization; bounded durable execution/verification/repair history; `Cache-Control: no-store`. |
| `GET` | `/runs/{run_id}/analysis` | N/A | Planned split view; Phase 4 includes this data in canonical `GET /runs/{run_id}`. |
| `GET` | `/runs/{run_id}/context` | N/A | Planned split view; Phase 4 includes ranked/selected metadata in canonical `GET /runs/{run_id}`. |
| `GET` | `/runs/{run_id}/plan` | N/A | **Implemented.** Owning-session/current-repository-authorized accepted plan and unapplied proposal, canonical artifact binding/digest, safe delivery-scoped tool activity, and typed provider telemetry. Returns `PLAN_NOT_READY` when absent. |
| `GET` | `/runs/{run_id}/planning-workspace` | N/A | **Implemented.** Owning-session/current-repository-authorized canonical planning projection available before and after plan acceptance. Returns run state/version/current step, bounded planning checkpoints, optional accepted artifact, safe tool/model activity across attempts, and bounded durable events. |
| `GET` | `/runs/{run_id}/attempts` | N/A | Cursor-paginated patch/repair/verification attempt summaries. |
| `GET` | `/runs/{run_id}/execution-workspace` | N/A | **Implemented, Prompt 6.4.** Owning-session/current-repository-authorized, no-store reconstruction of bounded implementation/verification/repair attempts, ordered commands, redacted stdout/stderr, lineage and current full-suite handoff evidence. Read-only; no command input. |
| `GET` | `/runs/{run_id}/attempts/{attempt_id}` | N/A | One attempt with bounded tool/test evidence. |
| `GET` | `/runs/{run_id}/review-artifact` | N/A | Implemented in 7.1: current immutable artifact, diff, digest, evidence and decision eligibility; see section 5.5. |
| `GET` | `/runs/{run_id}/events` | N/A | **Implemented for product analysis.** Requires owning session and current live repository authorization, replays PostgreSQL after `Last-Event-ID`, then uses Redis only for wakeups. Synthetic runs remain local/test guarded. |

The implemented preparation POST accepts only the internal repository path ID and issue number; it
never accepts a client-supplied base SHA, installation, owner/name, or provider issue identity.
Implemented `POST /runs` references an authorized immutable preparation rather than treating a
moving browser selection or branch name as reproducible source identity.

Prompt 4.1 adds no public REST or event route. Its internal `RepositoryIndex` is a versioned,
bounded, deterministic artifact tied to the preparation's repository and exact base SHA. The
GitHub source adapter performs read-only exact commit, recursive tree, and blob requests and fails
or marks the result partial at explicit boundaries. Prompt 4.3 persists this exact artifact and
invokes it asynchronously through the run-bound analysis lifecycle. Prompt 4.2 implements the
internal issue relevance and selected-context artifact described below.

Prompt 4.2 also adds no public REST or event route. Its internal `ContextRetrievalArtifact` binds
canonical prepared issue identity to the exact `repository-index-v1` digest and base SHA. It exposes
bounded extracted signals, ranked candidates, typed score/confidence evidence, concise relevance
reasons, one-hop expansion provenance, selected context, file/byte/estimated-token accounting,
partial reasons, and a deterministic result digest. Prompt 4.3 persists both artifacts, exposes the
authenticated aggregate, and projects real analysis milestones. Separate `/analysis` and
`/context` resource views remain planned.

Prompt 5.2 adds generation-bound planning orchestration. Prompt 5.3 registers the production
planner and the plan resource. It binds provider input and accepted output to the persisted Phase 4
index/context digests and exact base SHA, validates real or explicit-new proposal paths, and commits
the artifact only after the existing stale-work guard. Success records `PLAN_READY` while the run
remains `PLANNING`; no implementation transition or repository mutation occurs. The resume endpoint
reconciles durable pending or expired-lease work and cannot restart a terminal run or active
unexpired lease. Since Prompt 6.2, authenticated resume of accepted `PLAN_READY` may schedule
fenced isolated implementation; Prompt 6.3 adds verification/repair continuation.

Prompt 5.4's planning-workspace resource is the canonical browser reconstruction surface. It is
available while planning is in progress, failed, or cancelled and therefore does not fabricate a
plan when no accepted artifact exists. Its activity and event lists are bounded; truncation is
explicit. Repository source, prompts, raw provider objects, replacement content in the tool feed,
credentials, and headers are not projected. At the Phase 5 boundary the accepted proposal remains
unapplied; current execution is tracked independently by the Phase 6 attempts, not by rewriting
the historical planning artifact.

Prompt 3.3's typed browser client consumes the implemented session, repository page, issue page,
issue detail, and preparation responses with `credentials: include`. It generates a bounded random
idempotency key per active repository/issue selection and sends it only in `Idempotency-Key`; the
preparation request has no body. The client validates that returned issue/preparation repository and
issue bindings match the current selection before projection, but authorization and source capture
remain server-side. Prompt 4.3 explicitly creates a run from that preparation and shows analysis
success only from the canonical persisted aggregate.

### 5.4.1 Execution workspace (implemented)

The read-only `execution-workspace` returns run identity/state/version/event sequence,
cancellation/failure and generation/delivery-ordered implementation, verification and repair
attempts. It includes lineage, timestamps, safe structured diagnosis/confidence/affected paths,
application/stop results, target/full-suite distinction and recorded fixed commands. Command
fields include argv/cwd, policy classification, normalized outcome, exit/duration, timeout,
runner truncation, raw byte counts and sanitized stdout/stderr excerpts. No environment, provider
objects, replacement bodies, private reasoning or shell input is exposed.

Bounds: newest 40 attempts, at most five commands each, earliest four output chunks per command,
65,536 aggregate output characters and 4,096 characters per sanitized stream. `history_truncated`
and `excerpt_truncated` disclose omissions independently of runner `output_truncated`. Empty or
partial output is not success. Full-suite success requires the complete required command set,
not targeted-only pass. Missing session is 401, non-owned run is 404; current repository access
is rechecked. Existing SSE only wakes canonical refetch; it does not provide a second history.
See [PHASE_6_AUDIT.md](PHASE_6_AUDIT.md) for reconciliation and redaction limitations.

### 5.5 Review decisions

Prompt 6.4 execution projection returns run ID/repository ID/state/version/event sequence,
cancellation/failure, up to 40 newest attempts ordered by generation/delivery, parent and initial
implementation IDs, repair count, timestamps, safe summary/confidence/affected files, application
outcome, target/stop/full-suite status and at most five commands per attempt. Commands expose
revalidated fixed argv/root cwd, policy class, INITIAL/INSTALL/TARGETED/FULL scope, recorded
status/result/exit/duration/timestamps, timeout/truncation, raw stream byte counts and safe excerpts.
At most four earliest chunks per command and 65,536 aggregate characters are considered;
backend stream excerpts cap at 4,096 characters. `excerpt_truncated`, `output_truncated` and
`history_truncated` distinguish display omission, runner limits and omitted attempts. Sensitive
lines and partial/continued streaming fragments are explicitly redacted. No environment, raw
exception, provider object/private reasoning or replacement body is returned. SSE is a refetch
signal, not terminal authority. Existing resume/cancel remain the only execution actions.
The generic attempts route remains planned. Prompt 7.1 implements the review/decision routes below.


| Method | Path | Idempotency | Behavior |
| --- | --- | --- | --- |
| `GET` | `/runs/{run_id}/review-artifact` | N/A | Implemented: canonical state/version/sequence, optional immutable artifact, frozen-at, decision history and decision eligibility. |
| `POST` | `/runs/{run_id}/decisions` | Required | Implemented: records `APPROVE` or `REJECT` for the exact `review_artifact_id` and `artifact_digest`, guarded by `If-Match` and exact Origin. |
| `GET` | `/runs/{run_id}/decisions` | N/A | Bounded immutable decision history; current decision eligibility is in the review-artifact response. |

An approval response means approval is durably recorded, not that GitHub has been mutated.
All implemented paths have the `/api/v1` prefix and require an owning session plus current live
repository authorization. Responses are `Cache-Control: no-store`. `APPROVE` stays in
`WAITING_APPROVAL`; `REJECT` transitions to `REJECTED`. Request revision remains planned and is
rejected by the strict request schema in 7.1. One final decision per artifact is supported.
Cancellation makes the preserved decision historical through canonical run state/generation;
no separate mutable approval-validity flag or invalidation endpoint exists.

`POST decisions` requires `Idempotency-Key` (8–255 characters) and positive integer `If-Match`.
The body permits only decision, artifact UUID and lowercase SHA-256 digest. Matching actor/key
and full request fingerprint return the original decision, including after cancellation; this
is audit replay, never write authorization. Changed reuse, second decisions, stale versions,
wrong artifact/digest, cancellation or generation mismatch fail with stable 409 codes. Missing
session is 401, non-owned run 404, invalid origin/revocation the existing 403 contract, malformed
body/headers 422, and missing authentication configuration 503.

Review contains exact UTF-8 before/after content, mode, unified diff, base/workspace/artifact
digests and existing verification/repair identities. It permits 30 changed files, three repairs,
five commands, 262,144 characters/4,096 lines per source body and 2 MiB combined source/diff bytes;
unsafe, oversized or unverifiable artifacts fail closed. No source bodies are sent in events.
The existing `run.state_changed` event projects decision reason and incremented version; an
approval has equal previous/current state. Dedicated planned `review.ready`/`approval.recorded`
families are not implemented. See [REVIEW.md](REVIEW.md) for exact bounds and reconstruction.

### 5.6 Pull-request finalization

**Implemented in Prompt 7.2; evidence and operational limits: [PUBLICATION.md](PUBLICATION.md).**

| Method | Path | Idempotency | Behavior |
| --- | --- | --- | --- |
| `POST` | `/runs/{run_id}/pull-request` | Required | Revalidates authorization, current artifact/approval, and base head; creates/reuses the durable write operation and enqueues PR work. Returns `202`. |
| `GET` | `/runs/{run_id}/pull-request` | N/A | Returns operation/reconciliation state and real PR URL when known. |

The POST never accepts replacement patch content. If the base is stale or approval mismatches, it returns a stable conflict and performs no GitHub write.

POST requires exact Origin, `If-Match`, bounded `Idempotency-Key` and only `approval_id` in the
strict body. It binds canonical owner/repository/artifact/generation and validates live write
permissions and default-branch/SHA before enqueue. An accepted stale-base check records the
operation and `PR_CREATING → BLOCKED_STALE_BASE` transactionally, returning 409 with no write.
Exact key replays return the same canonical operation; mismatched reuse returns 409. Queue failure
returns safe 503 with durable pending work retained for resume. GET and POST success are no-store.
The snapshot carries run ID/state/version/event sequence and optional operation with approval,
artifact digest, base/head, intent status, last confirmed step, commit SHA, observed stale head,
safe error and reconciliation time, PR ID/number/URL. Only durable validated PR identity produces
a link. Partial results remain available for failed/cancelled/stale runs, subject to authorization.
Existing state/outbox events signal refetch; no new event family or browser mutation primitive.

## 6. Cancellation semantics

Cancellation is a durable request, not a promise of instantaneous termination:

- Queued work can be marked cancelled before lease acquisition.
- Analysis/planning/implementation/verification/repair cooperate at safe checkpoints and terminate sandbox work with bounded cleanup.
- `WAITING_APPROVAL` cancels immediately and invalidates write eligibility.
- During `PR_CREATING`, cancellation is accepted only before an external atomic step starts. Once a branch/commit/PR call is in flight, the system completes reconciliation and reports whether cancellation was too late; it never deletes remote work automatically.
- A terminal run returns `409 ALREADY_TERMINAL` unless an identical idempotent cancellation result exists.

## 7. SSE event envelope

```text
id: evt_opaque
event: stage.completed
data: {"schema_version":1,"event_id":"evt_opaque","run_id":"run_opaque","sequence":42,"occurred_at":"2026-08-29T12:00:00Z","stage":"ANALYZING","payload":{"result":"succeeded"}}
```

Every event contains:

| Field | Meaning |
| --- | --- |
| `schema_version` | Version of the event envelope/payload contract. |
| `event_id` | Globally unique durable event identifier used by SSE reconnect. |
| `run_id` | Authorized run aggregate. |
| `sequence` | Monotonic sequence within the run. |
| `occurred_at` | Time the canonical transaction committed. |
| `stage` | Applicable AgentRun stage or `null`. |
| `payload` | Event-specific bounded safe projection. |

Events are projections; database state is canonical.

Prompt 2.2 physically implements `run.created` and `run.state_changed`; Prompt 4.3 adds strict
`analysis.queued|started|indexed|context_selected|completed|failed|cancelled` milestones; Prompt
5.2 adds strict `orchestration.queued|started|checkpointed|retry_scheduled|recovered|failed|cancelled`
milestones. Prompt 6.2 adds strict `implementation.executed`,
`execution.command_started|output|command_completed` payloads. Prompt 6.3 adds strict
`verification.passed`, `verification.failed`, and `repair.applied` using the existing orchestration
milestone schema; verification command sequences allow up to five (initial implementation remains
four). No new UI rendering is implemented. Redis
publishes only an opaque event-ID wakeup; the SSE handler reads/replays the authorized PostgreSQL
record, returns keepalives, closes subscriptions, and fails safely for missing runs/cursors.

Prompt 2.3 mirrors these two contracts in strict TypeScript validation. Its fetch-stream client
parses SSE `id`, `event`, and `data`, retains the last applied durable ID across recreated requests,
sends it as `Last-Event-ID`, bounds reconnect attempts, deduplicates by event ID, and orders by
sequence. Product analysis treats events only as refetch acceleration and reconstructs from the
implemented authenticated `GET /runs/{run_id}` aggregate.

### 7.1 Event family

| Event | Safe payload purpose | Durable/replay |
| --- | --- | --- |
| `run.created` | Source snapshot/base SHA captured summary | Yes |
| `run.state_changed` | Previous/current state, reason code, run version | Yes |
| `analysis.queued` / `analysis.started` | Real attempt/version and queued/scanning checkpoint | Yes |
| `analysis.indexed` | Exact index digest and truthful partial state | Yes |
| `analysis.context_selected` / `analysis.completed` | Context digest, weak/partial flags, readiness | Yes |
| `analysis.failed` / `analysis.cancelled` | Normalized safe terminal analysis outcome | Yes |
| `orchestration.queued` / `orchestration.started` | Generation, stage, attempt, job/checkpoint identity, and run version | Yes |
| `orchestration.checkpointed` | Completed or truthful unavailable-capability checkpoint and safe metadata | Yes |
| `orchestration.retry_scheduled` / `orchestration.recovered` | New bounded attempt or reclaimed expired lease identity | Yes |
| `orchestration.failed` / `orchestration.cancelled` | Safe bounded terminal stage outcome without raw exception/provider content | Yes |
| `stage.started` | Stage and attempt identity | Yes |
| `stage.progress` | Coarse real progress counters/message, never fake timers | Bounded/retained |
| `stage.completed` | Stage outcome and artifact links | Yes |
| `context.selected` | Selected-file count, budgets, context resource link | Yes |
| `plan.ready` | **Implemented:** completed planning checkpoint/generation/attempt and `PLAN_READY` detail | Yes |
| `implementation.executed` | **Implemented:** completed initial execution checkpoint that remains in `IMPLEMENTING` | Yes |
| `execution.command_started` / `execution.command_completed` | **Implemented:** command/attempt identity, kind, outcome, duration and bounded failure flags | Yes |
| `execution.output` | **Implemented:** ordered real bounded stdout/stderr chunk and byte count | Yes |
| `tool.started` | Planned event; Prompt 5.3 instead exposes durable safe tool activity from the plan resource | Bounded/retained |
| `tool.completed` | Planned event; current durable tool rows contain status/duration/digests/safe summary | Bounded/retained |
| `tool.failed` | Planned event; current rejected tool rows contain normalized safe codes | Yes |
| `verification.started` | Test-run ID, kind, attempt | Yes |
| `verification.output` | Bounded redacted output chunk with stream offset/truncation | Short retention |
| `verification.completed` | Exit/outcome/duration/resource link | Yes |
| `repair.started` | Repair attempt identity and prior failure reference | Yes |
| `repair.completed` | Patch attempt and verification-next action | Yes |
| `review.ready` | Immutable artifact ID/version/digest and resource link | Yes |
| `approval.required` | Current artifact identity and permitted decisions | Yes |
| `approval.recorded` | Decision, artifact ID, actor-safe identity | Yes |
| `github_write.started` | Durable operation ID and stage | Yes |
| `github_write.reconciled` | Branch/commit/PR outcome link | Yes |
| `run.cancellation_requested` | Request time and cooperative status | Yes |
| `run.cancelled` | Terminal cancellation and cleanup summary | Yes |
| `run.failed` | Terminal normalized failure and action requirement | Yes |
| `run.completed` | PR result and execution-summary links | Yes |

Hidden chain-of-thought, credentials, full provider prompts/responses, unrestricted repository content, and unbounded stdout/stderr are forbidden in events.

## 8. Ordering, duplicates, and reconnect

- Delivery is at least once. Clients deduplicate by `event_id` and ignore an already-applied sequence.
- Per-run `sequence` defines order. No global ordering is promised across runs.
- The event record is committed with the canonical state transition; transient Redis notification may arrive late, duplicate, or disappear.
- On connect/reconnect, the client first fetches `GET /runs/{id}` and relevant current artifacts, then subscribes using its last processed event ID/sequence.
- The server replays retained events after that cursor and switches to live delivery.
- If the cursor is unknown, expired, unauthorized, or a sequence gap remains, the server instructs/refuses replay with a resync signal; the client refetches canonical state.
- Reconnect never restarts work or treats missing events as permission for an action.

Preferred invariant:

```text
If frontend event state becomes uncertain,
refetch canonical run state.
```

## 9. Request and provider correlation

`request_id`, `run_id`, `step_id`, `job_id`, `tool_call_id`, `sandbox_execution_id`, `test_run_id`, provider request correlation, and GitHub write operation ID are propagated as safe structured fields. None is a credential. Public responses expose only identifiers useful to the authorized user.

## 10. Contract evolution

- Backward-compatible fields may be added under the versioned prefix and schema rules.
- Breaking HTTP changes require `/api/v2` or an explicitly versioned media/schema migration.
- Event payloads carry `schema_version`; consumers ignore unknown additive fields but reject unsupported breaking versions and refetch canonical state.
- Important changes require a new ADR and corresponding architecture, data, security, and test updates.

## 11. Prompt 9.3 operational reads

`GET /health` remains dependency-free process liveness. `GET /ready` requires PostgreSQL and Redis;
when sandbox execution is configured it also checks sandbox-control liveness. A successful response
adds bounded dependency latency and configuration-only capability states. Dependency failures use
safe 503 error codes and never expose connection details.

`GET /api/v1/runs/{run_id}/diagnostics` is an authenticated, owner- and live-repository-authorized,
no-store read. It returns bounded lifecycle/event/job/checkpoint/provider/execution/verification/
repair/review/approval/publication evidence derived from existing PostgreSQL rows. It exposes no
event payload, repository content, prompt/model content, command output, credential or free-form
failure summary. See [OBSERVABILITY.md](OBSERVABILITY.md).
