# Logical Data Model

**Status:** Logical architecture contract; physical persistence includes Prompt 6.2 execution and
Prompt 6.3 verification/repair history. Prompt 6.3 is PASS / COMPLETE / FROZEN with operator-side
guarded LOCAL Docker evidence. Prompt 7.1 adds physical review/decision persistence at
`20260904_0010`; verification status and claim limits are in [REVIEW.md](REVIEW.md).
Prompt 7.2 adds `pull_request_records` at `20260904_0011`; details in [PUBLICATION.md](PUBLICATION.md).

**Canonical store:** PostgreSQL

**Scope:** 15-day MVP golden path

## 1. Goals

The model preserves reproducibility, durable AgentRun progress, exact-artifact approval, auditability, crash recovery, idempotent GitHub writes, and refresh/reconnect behavior. It is deliberately relational and bounded. Redis, browser state, worker memory, and SSE connections never own the only copy of canonical state.

## 2. Relationship overview

```mermaid
erDiagram
    USER ||--o{ GITHUB_INSTALLATION : may_access
    GITHUB_INSTALLATION ||--o{ REPOSITORY : grants
    USER ||--o{ ISSUE_PREPARATION : captures
    REPOSITORY ||--o{ ISSUE_PREPARATION : binds
    USER ||--o{ AGENT_RUN : initiates
    REPOSITORY ||--o{ AGENT_RUN : targets
    AGENT_RUN ||--|| RUN_ISSUE_SNAPSHOT : captures
    AGENT_RUN ||--o{ ORCHESTRATION_CHECKPOINT : checkpoints
    AGENT_RUN ||--o| REPOSITORY_INDEX : analyzes
    AGENT_RUN ||--o{ SELECTED_CONTEXT_ITEM : selects
    AGENT_RUN ||--o{ TOOL_CALL : invokes
    AGENT_RUN ||--o{ PATCH_ATTEMPT : proposes
    PATCH_ATTEMPT ||--o{ TEST_RUN : verifies
    AGENT_RUN ||--o{ REVIEW_ARTIFACT : freezes
    REVIEW_ARTIFACT ||--o{ APPROVAL : receives
    AGENT_RUN ||--o| PULL_REQUEST_RECORD : creates
    AGENT_RUN ||--o{ RUN_EVENT : projects
```

The diagram shows ownership, not every join table or foreign key. Phase 2 implements
`USER → AGENT_RUN ← REPOSITORY` plus jobs/events/outbox. Prompt 3.1 implements user credentials,
sessions, `USER → GITHUB_INSTALLATION → REPOSITORY`, and the user-installation authorization join.
Prompt 3.2 appends `USER → ISSUE_PREPARATION ← REPOSITORY` as an immutable pre-run source binding.
Run-local issue snapshots, repository-analysis artifacts, and orchestration checkpoints are now
physical. Model results, patch, approval, and external-write relationships remain planned.

## 3. Common conventions

- Internal primary identifiers are opaque UUIDs. External GitHub numeric IDs are stored separately and never used alone for authorization.
- Timestamps are UTC and stored with timezone semantics.
- Mutable aggregate rows include a monotonically increasing `version` for compare-and-set state transitions.
- Bounded JSON is permitted for typed provider/tool/artifact metadata when relational querying is not required. Schemas remain versioned and validated.
- User-visible repository identifiers are safe internal IDs; logs avoid private repository names where a stable hash or internal ID suffices.
- Deletion/retention is policy-driven. Security/audit records are not retained forever by default, but deletion must preserve external-write reconciliation while the GitHub artifact exists.

## 4. Entities

### Prompt 2.1 physical conventions

- ORM: SQLAlchemy 2 typed declarative models; PostgreSQL driver: asyncpg; migrations: Alembic.
- Migration baseline: `20260829_0001`; current head `20260901_0006` appends Prompt 5.2
  generation-bound orchestration checkpoints after the Phase 4 analysis revision.
- Primary keys: application-generated PostgreSQL `uuid` values with no database extension
  dependency.
- Timestamps: PostgreSQL `timestamp with time zone`; `created_at`/`updated_at` receive `now()` on
  insert, and ORM updates refresh `updated_at`.
- Foreign keys: `agent_runs.user_id → users.id`, `agent_runs.repository_id → repositories.id`, and
  nullable `agent_runs.cancel_requested_by_user_id → users.id`, all `ON DELETE RESTRICT`.
- The run-local issue snapshot references its product run one-to-one. Final artifacts and their
  approval/write relationships remain absent until their assigned phases.

### 4.1 `users`

**Purpose:** Application identity that owns runs and performs approval decisions.

**Important fields:** `id`, GitHub user ID, login/display metadata snapshot, status, created/updated/last-login timestamps.

**Relationships and ownership:** Owns `agent_runs`; mapped to installations through an authorization relation when multiple users may access one installation.

**Constraints/indexes:** Unique GitHub user ID; index on status. Login is display data, not identity.

**Sensitivity/retention:** Personal data. Retain only fields needed for account, authorization, audit, and deletion obligations. No OAuth token is stored in plaintext.

**Physical Prompt 2.1 table:** `users(id uuid PK, github_user_id bigint nullable UNIQUE,
github_login varchar(255), display_name varchar(255), status varchar(32), last_login_at timestamptz,
created_at timestamptz, updated_at timestamptz)`. `status` is checked to `ACTIVE|DISABLED` and
indexed. Nullable GitHub fields permit persistence groundwork without fake identity or local auth.

### 4.2 `github_installations`

**Purpose:** Represents a GitHub App installation and its current authorization state.

**Important fields:** `id`, GitHub installation ID, account ID/type, status, permissions snapshot, repository-selection mode, suspended/revoked timestamps, encrypted credential reference if needed, last-synced timestamp.

**Relationships and ownership:** Authorized users may access an installation; repositories belong to an installation scope.

**Constraints/indexes:** Unique GitHub installation ID; index on account ID and status.

**Lifecycle:** Active, suspended, revoked/removed. Installation access tokens are short-lived and must not be persisted as durable credentials.

**Sensitivity:** Permission and account metadata; encryption and log minimization apply.

**Physical Prompt 3.1 table:** `github_installations(id uuid PK, github_installation_id bigint
UNIQUE, account_id/login/type, status, repository_selection, permissions jsonb,
suspended_at/revoked_at/last_synced_at, timestamps)`. Checks constrain status and repository
selection; `(account_id, status)` supports authorization refresh. Installation access tokens are
not stored.

### 4.3 `user_installation_access`

**Purpose:** Server-enforced mapping between an authenticated user and an installation they may act through.

**Important fields:** `user_id`, `installation_id`, authorization source, granted/revoked timestamps, last-verified timestamp.

**Constraints/indexes:** Unique active pair; foreign keys to user and installation.

**Lifecycle:** Revalidated for protected operations; revocation blocks new privileged work.

**Physical Prompt 3.1 table:** Composite PK `(user_id, installation_id)` with cascading FKs,
authorization source, constrained `ACTIVE|REVOKED` status, grant/revoke timestamps, and
last-verified time. Live GitHub installation discovery revokes pairs no longer returned.

### 4.3a `github_user_credentials` and `user_sessions`

**Purpose:** Preserve the minimum server-side state needed to refresh current GitHub user
authorization and authenticate the browser without exposing provider credentials.

**Physical Prompt 3.1 tables:** `github_user_credentials` has a one-to-one cascading user FK,
Fernet ciphertext for the access token and optional refresh token, expiry times, revocation, and
timestamps. `user_sessions` has an opaque UUID identity, user FK, unique SHA-256 session-token hash,
expiry/last-seen/revocation, and bounded active/session indexes. No raw application session token or
plaintext GitHub token is stored.

### 4.4 `repositories`

**Purpose:** Cached identity and authorization metadata for a GitHub repository.

**Important fields:** `id`, installation ID, GitHub repository ID and node ID, owner/name snapshots, private/archived flags, default branch, permissions snapshot, last-synced timestamp.

**Constraints/indexes:** Unique GitHub repository ID; unique installation/repository pair; indexes on installation and active/archived status.

**Lifecycle:** Metadata may change; run reproducibility never depends on this row alone.

**Sensitivity:** Private names and metadata are sensitive and authorization-scoped.

**Physical Prompt 2.1 table:** `repositories(id uuid PK, github_repository_id bigint UNIQUE,
github_node_id varchar(255) UNIQUE, owner/name varchar(255), is_private/is_archived boolean,
default_branch varchar(255), permissions jsonb, last_synced_at/created_at/updated_at timestamptz)`.
Indexes cover `(owner, name)` and `is_archived`. Prompt 3.1 adds nullable
`installation_id → github_installations.id` plus an `(installation_id, is_archived)` index.
Nullability preserves existing Phase 2 diagnostic rows; every repository produced by the Prompt
3.1 product API has a current installation association. Provider repository ID remains globally
unique for this single GitHub App.

### 4.4a `issue_preparations`

**Purpose:** Immutable pre-run record that securely binds one authenticated user's selected real
GitHub issue to one authorized repository and the exact default-branch head commit captured at
preparation time.

**Important fields:** `id`, user/repository IDs, GitHub issue numeric/node identity and number,
bounded normalized title/body/state/reason/author/labels/provider timestamps, `base_branch`, full
lowercase `base_sha`, `captured_at`, version, idempotency-key hash, request fingerprint, and
timestamps.

**Constraints/indexes:** Restrictive user/repository foreign keys; positive issue number/version;
state constrained to `OPEN|CLOSED`; base SHA constrained to 40 lowercase hexadecimal characters;
unique `(user_id, idempotency_key_hash)`; indexes on `(repository_id, issue_number)` and
`(user_id, created_at)`.

**Immutability/idempotency:** Rows are inserted and never updated. Same-user replay of one raw key
and request fingerprint returns the original row, preserving its original issue snapshot and SHA
even if the branch later advances. Reuse for another repository/issue conflicts. Only the key hash
is stored.

**Boundary:** This is not an `AgentRun`, checkout, or repository workspace. It is the minimum
durable reproducible input that later run creation may consume into the one-to-one run snapshot.
Repository acquisition, indexing, execution, and GitHub writes remain absent.

### 4.5 `run_issue_snapshots`

**Implementation status:** Implemented by revision `20260901_0005` and inserted atomically with
each product analysis run.

**Purpose:** Immutable run-bound copy of the selected issue and source coordinates.

**Important fields:** `id`, run/preparation/repository IDs, GitHub issue ID/node ID/number, title,
body, labels, issue updated-at value, captured-at, base branch, immutable base SHA, and created-at.

**Relationships:** Exactly one snapshot belongs to one `agent_run` and repository.

**Constraints/indexes:** Unique `run_id`; restrictive preparation/repository FKs; positive issue
number; base SHA must be a validated full lowercase commit identifier.

**Immutability:** Never updated after run creation. A changed live issue creates a new run or an explicit new snapshot in a new revision flow, never a silent rewrite.

**Sensitivity/retention:** May contain private source text or secrets pasted by users; authorized access, redaction, and bounded retention apply.

### 4.6 `agent_runs`

**Purpose:** Aggregate root and canonical lifecycle of one issue-to-PR attempt.

**Important fields:** `id`, user ID, repository ID, preparation ID, state, state reason code,
version, non-negative orchestration generation, current step/attempt, cancel-requested-at/by,
created/started/completed timestamps, failure category and safe summary, idempotency-key hash,
request fingerprint, and timestamps. The snapshot references the run one-to-one.

**Constraints/indexes:** Foreign keys are non-null; one snapshot per run; state constrained to the approved enum; indexes on user/created-at, repository/created-at, state/updated-at, and cancellation/lease recovery queries.

**Lifecycle:** State changes only through the legal state machine under transactional compare-and-set. Terminal states are immutable except for permitted cleanup metadata.

**Sensitivity:** Authorization checks use owning user plus current installation access; never trust an ID alone.

**Physical Prompt 2.1 table:** `agent_runs` contains the UUID PK and three foreign keys described
above; constrained approved `state`; positive `version`; optional state reason, current step and
positive attempt; cancellation, started, completed, failure, and timestamp fields. It defaults in
ORM code to `CREATED` and version `1`. Indexes cover `(user_id, created_at)`, `(repository_id,
created_at)`, `(state, updated_at)`, and non-null cancellation requests. This is persistence only:
Prompt 2.2 adds non-negative `event_sequence` and implements legal-transition/terminal enforcement
plus transactional version compare-and-set in one authoritative domain service. Prompt 4.3 adds
the nullable preparation binding, hashed idempotency/fingerprint fields, preparation-created index,
and partial unique `(user_id, idempotency_key_hash)` constraint. Nullability preserves controlled
Phase 2 diagnostic rows; product analysis runs always have the preparation and snapshot.
Prompt 5.2 adds non-negative `orchestration_generation`, which binds every orchestration job and
checkpoint to one current lineage and advances when work is prepared or invalidated.

### 4.6a `run_jobs` (Prompt 2.2 physical infrastructure)

**Purpose:** Durable identity and reconciliation metadata for at-least-once worker delivery.

**Physical fields:** UUID `id`, run FK, stage, non-negative generation, positive attempt, positive
expected version, bounded request ID, `PENDING|RUNNING|COMPLETED|FAILED|CANCELLED` status, delivery
count, lease owner/expiry, safe last-error code, completion and common timestamps. Prompt 5.2 makes
unique `(run_id, stage, generation, attempt)` the logical job identity. Redis message IDs are
transport details and never replace this row.

**Current scope:** Prompt 2.2 retains its production-disabled synthetic job. Prompt 4.3 uses the
same table for bounded analysis attempts; lease/version compare-and-set prevents concurrent or
stale delivery from overwriting canonical artifacts. Revision `20260901_0006` adds generation for
planning-stage lineage while preserving generation `0` for prior jobs.

### 4.7 `orchestration_checkpoints` (Prompt 5.2 physical entity)

**Purpose:** Durable stage checkpoints, work ownership, retry history, and worker-crash recovery.

**Important fields:** UUID `id`, run/job IDs, stage, non-negative generation, positive attempt,
positive expected run version, status, work-completed/retryable flags, safe error code, bounded safe
metadata JSON, and queued/started/completed/common timestamps.

**Constraints/indexes:** Unique `job_id` and `(run_id, stage, generation, attempt)`; checked stage,
generation, attempt, run version, and status; indexes on run/generation/attempt and status/update.
The associated `run_jobs` row owns the lease. A checkpoint may complete only when the job ID,
request ID, generation, attempt, expected run version, lease owner, and current run all still match.

**Lifecycle:** `PENDING → RUNNING → COMPLETED|RETRYABLE_FAILED|FAILED|CANCELLED|WAITING_CAPABILITY`.
Append retry attempts; do not overwrite prior failures. Lease expiry permits reconciliation/restart,
not concurrent execution. Prompt 5.3 production planning completes the checkpoint with
`detail_code=PLAN_READY` while the run state remains `PLANNING`; `WAITING_CAPABILITY` remains a
truthful fallback for an explicitly absent test/future capability.

Prompt 5.4 adds no table or migration. `GET /runs/{run_id}/planning-workspace` is a bounded read
projection over the owning `agent_runs`, planning `orchestration_checkpoints`, optional accepted
`planning_artifacts` row, delivery-scoped `planner_tool_calls`/`planner_model_calls`, and ordered
`run_events`. PostgreSQL remains the only reconstruction authority; the response explicitly marks
bounded-history truncation.

Prompt 6.1 added no table or migration. Prompt 6.2 revision `20260903_0008` adds three canonical
entities while keeping the OCI container itself transient. Container labels and Redis never become
the authoritative record of success, ownership, output, or run state.

### 4.7d `implementation_attempts` (Prompt 6.2 physical entity)

**Purpose:** One immutable initial-implementation attempt per orchestration generation/attempt,
created before worker dispatch and fenced to the accepted plan and sandbox session.

**Important fields:** run/repository/preparation/planning-artifact/checkpoint IDs, unique sandbox
session ID, generation, attempt, claimed run version, exact base SHA, proposal and eventual source
digests, `PENDING|RUNNING|APPLIED|COMPLETED|FAILED|CANCELLED`, bounded discovery JSON, safe error,
and timestamps. Retry appends another attempt; it does not overwrite evidence.

### 4.7e `execution_commands` and `execution_output_chunks` (Prompt 6.2 physical entities)

**Purpose:** Exact discovered argv/outcomes and bounded real stdout/stderr evidence for the initial
implementation attempt.

Each attempt has at most one ordered `INSTALL`, `BUILD`, `LINT`, and `TEST` command with package
manager, root cwd, policy classification, status, exit code, duration, byte counts, timeout,
truncation and normalized failure. Chunks are unique by command/sequence, identify stdout or
stderr, and are capped at 1 KiB of raw output each, 4,096 chunks and 4 MiB raw output per command
(the default runner limit is the stricter 1 MiB). UTF-8 replacement decoding can expand stored text;
the event payload has its own byte limit. Duplicate identical chunks are no-ops; rebinding or
out-of-order chunks fail closed. All rows cascade with their attempt/run; events use the existing
transactional outbox and carry no credentials.

**Storage boundary:** Safe metadata is capped and schema-controlled. It stores no prompt/response
body, repository source, provider secret, connection string, or hidden reasoning.

### 4.7a `planning_artifacts` (Prompt 5.3 physical entity)

**Purpose:** One accepted typed implementation plan and unapplied code-change proposal bound to the
exact canonical planning attempt.

**Important fields:** UUID ID, run/checkpoint/repository FKs, positive generation/attempt, exact base
SHA, repository-index/context digests, canonical artifact digest, versioned typed artifact JSON,
and common timestamps.

**Constraints/indexes:** Unique checkpoint and `(run_id, generation, attempt)`; SHA/digest and
positive-number checks; restrictive checkpoint/repository FKs and cascading run retention; index
on run/created time. Acceptance occurs inside checkpoint completion after the full stale-work guard.

### 4.7b `planner_tool_calls` (Prompt 5.3 physical entity)

**Purpose:** Durable audit of read-only planner activity without duplicating source/proposal bodies.

**Important fields:** run/checkpoint IDs, lease-derived execution ID, ordered sequence and model
round, safe call ID/tool name, `COMPLETED|REJECTED|FAILED`, safe error, latency, argument/result
digests, bounded safe activity JSON, and timestamps.

**Constraints/indexes:** Unique `(checkpoint_id, execution_id, sequence)`, positive round/sequence,
non-negative latency, checked status, and run/sequence index. Execution scoping preserves evidence
across lease recovery without collision.

### 4.7c `planner_model_calls` (Prompt 5.3 physical entity)

**Purpose:** Typed provider telemetry for each successful model round; no prompt, raw response,
refusal text, hidden reasoning, credential, or source body.

**Important fields:** run/checkpoint IDs, execution ID, positive round, Prompt 5.1 telemetry JSON,
recorded time, and common timestamps. Unique `(checkpoint_id, execution_id, round_number)` and a
run/round index provide deterministic delivery-local ordering.

### 4.8 `repository_analyses` (Prompt 4.3 physical entity)

**Implementation status:** Implemented by revision `20260901_0005`. Prompt 4.3 stores the frozen
`repository-index-v1` and `issue-context-v1` artifacts together on one versioned run-bound row.

**Purpose:** Bounded deterministic inventory and analysis summary for the captured base SHA.

**Important fields:** `id`, unique run ID, preparation/repository IDs, exact base SHA,
`PENDING|RUNNING|READY|PARTIAL|FAILED|CANCELLED`, current stage, version/attempt, bounded index and
context JSON, both semantic digests, safe failure code/summary, and timestamps.

**Storage:** Bounded JSON preserves the complete typed artifacts atomically. It includes searchable
file metadata and lightweight signals, not blindly copied repository contents.

**Constraints/indexes:** Unique analysis per run; restrictive preparation/repository FKs; full SHA,
positive attempt/version and status checks; repository/created and status/updated indexes. Service
validation requires artifact preparation/repository/SHA and index-digest continuity.

**Lifecycle/retention:** Each checkpoint increments the row version; completed artifacts are not
overwritten. A bounded failed retry appends a new logical job attempt and may reuse the exact
persisted index. Repository data follows private-source retention policy.

### 4.9 `selected_context_items` (logical artifact; normalized table deferred)

**Purpose:** Records exactly what repository evidence was selected for planning and why. Prompt
4.3 implements this as the typed `selected_context` array inside `repository_analyses.context_artifact`;
a normalized table is deferred until query/retention measurements justify it.

**Important fields:** `id`, run ID, repository index ID, path, blob SHA/content digest, item kind, line/byte range, relevance factors and safe explanation, ranking score components, token/byte estimate, selection order.

**Constraints/indexes:** Unique `(run_id, repository_index_id, path, range)`; validated normalized repository-relative path; indexes on run/order and digest.

**Immutability:** Context for a planning attempt is frozen. Bounded excerpts may be retained; secrets detected by policy are excluded/redacted rather than copied to events.

### 4.10 `tool_calls`

**Purpose:** Auditable typed tool invocations by the orchestrator.

**Important fields:** `id`, run ID, step ID, attempt number, tool name/schema version, validated argument digest and bounded safe representation, status, sandbox execution ID when applicable, start/end, result digest/excerpt, output-truncated flag, failure category.

**Constraints/indexes:** Unique orchestrator call ID; index on run/step/order and status. Raw unvalidated model arguments are never executed.

**Sensitivity:** Arguments/results may contain source data; authorization, output caps, secret detection, and redaction apply. Hidden chain-of-thought is not stored.

### 4.11 `patch_attempts`

Prompt 6.3 physically represents repair lineage with `verification_attempts` rather than a second
duplicated patch store. Revision `20260904_0009` adds run/implementation/checkpoint/parent identity,
generation/delivery and repair number (hard maximum 3), execution/session identity, status/result,
before/after digest, fingerprint/stop reason, bounded discovery/result/repair artifact/telemetry JSON.
Unique checkpoint and `(run_id, generation, attempt)` constraints prevent duplicate history.
Completed repair artifacts are immutable application-enforced lineage; provider retries append
another delivery retaining the same repair number. See [VERIFICATION.md](VERIFICATION.md).

**Purpose:** Preserves each implementation or repair patch and its provenance.

**Important fields:** `id`, run ID, step ID, attempt number, parent attempt ID, kind (`implementation` or `repair`), base SHA, normalized patch/diff, patch digest, changed-file summary, applicability status, created-at.

**Constraints/indexes:** Unique `(run_id, attempt_number)`; digest index; base SHA equals snapshot base SHA; paths stay in the workspace.

**Immutability:** Append-only. A repair creates a child attempt. Failed patch applications remain auditable.

**Retention:** Patch content is sensitive repository data and follows bounded retention/deletion policy.

### 4.12 `test_runs`

Prompt 6.3 physically uses `execution_commands.verification_attempt_id` and `verification_scope`
(`INITIAL`, `INSTALL`, `TARGETED`, `FULL`) with existing bounded `execution_output_chunks`.
Partial unique indexes preserve the frozen initial implementation command/kind uniqueness;
verification has unique `(verification_attempt_id, sequence)` and at most five commands per
delivery. Before PASS, durable acceptance requires every full-suite command's complete zero-exit,
non-truncated/non-timeout result. Downgrade removes only verification-owned command history
before restoring the initial four-command schema. It also removes this capability's jobs/checkpoints
because older schemas cannot represent repeated verification generations; event payloads remain
but their deleted logical-job FK is detached. Downgrade remains explicit guarded test/operator work.

**Purpose:** Records build, lint, test, or controlled verification command outcomes.

**Important fields:** `id`, run ID, patch attempt ID, tool call ID, verification kind, command policy ID/digest, attempt number, status, exit code, started/finished/duration, bounded stdout/stderr excerpts or artifact digests, truncation, timeout/resource flags, environment profile version.

**Constraints/indexes:** Unique execution ID; indexes on run/patch attempt and status. A pass is valid only for an actually executed command with a zero/specified successful outcome.

**Immutability:** Results are append-only and associated with the exact patch attempt tested.

### 4.13 `review_artifacts`

**Implemented in Prompt 7.1:** One version-1 artifact per run (revision workflow not implemented),
with FK links to run, review checkpoint and final verification attempt, generation, canonical
digest, frozen timestamp and bounded JSON. JSON carries exact immutable run/repository/
preparation/planning/implementation/verification/base identity, source/diff/mode and associated
command/accepted repair IDs. Unique run and digest constraints prevent duplicate freeze;
PostgreSQL triggers reject record updates/deletes. JSON storage has a 16 MiB serialized ceiling;
the typed payload applies the tighter 2 MiB combined source/diff bound. The broader logical
version/staleness fields below remain future requirements, not implemented columns.

**Purpose:** Freezes the exact human-review unit that may be approved and committed.

**Important fields:** `id`, run ID, artifact version, base SHA, final patch attempt ID, normalized final diff, changed-file summary, verification summary/associated test-run IDs, repair history summary, risk notes, canonical digest, frozen-at, stale-at/reason.

**Constraints/indexes:** Unique `(run_id, artifact_version)` and canonical digest; only one current non-stale artifact per run; digest components and canonicalization schema version are recorded.

**Immutability:** Frozen content cannot change. Any revision creates a new artifact and invalidates earlier approval eligibility.

### 4.14 `approvals`

**Implemented in Prompt 7.1:** FK links to run, review artifact and actor; `APPROVE|REJECT`, exact
artifact digest, expected run version, generation, actor/key hash, full request fingerprint and
UTC creation time. Uniqueness enforces one final decision per artifact and one actor/key result.
Database triggers reject updates/deletes. The owning run lock, immutable artifact and completed
checkpoint checks enforce repository/base/verification provenance and current eligibility.
Cancellation/generation and terminal state remove eligibility without rewriting history.
Revision and explicit invalidation metadata below remain planned. Replay returns historical
decisions and never independently grants write authority. See [REVIEW.md](REVIEW.md).

**Purpose:** Audits approve, reject, and request-revision decisions.

**Important fields:** `id`, run ID, review artifact ID, actor user ID, decision, artifact digest, expected run version, safe revision note when applicable, idempotency key hash, created-at, invalidated-at/reason.

**Constraints/indexes:** Unique `(actor_user_id, idempotency_key_hash)`; an active approval requires matching current artifact digest, repository, base SHA, run version, and authorization. At most one valid approval authorizes a run's current artifact.

**Immutability:** Decisions are append-only. Invalidation adds metadata; it never rewrites the original decision.

### 4.15 `pull_request_records`

**Implemented in Prompt 7.2:** One record per run; unique repository/head, repository/PR ID and
actor/idempotency-key hash. Immutable FKs bind run, owner, repository, approval and review;
artifact digest, captured base/head, approved run version and publication generation are fixed.
`status` tracks durable pending/attempting/confirmed steps or stale-base blocking; `confirmed_step`
retains partial success independently. Tree/commit SHA and PR ID/number/node ID/URL become immutable
once recorded. Observed base, safe last error and reconciliation time preserve recovery evidence.
PostgreSQL checks, restrictive FKs and an identity-protection update/delete trigger enforce these
bounds. Attempt/lease/retry history reuses existing jobs/checkpoints; no duplicate attempt store
or raw provider metadata is persisted. Planned generic fields below are conceptual, not additional
implemented columns. Migration zero→head, downgrade/re-upgrade and ORM drift use a disposable DB.

**Purpose:** Durable state and reconciliation identity for the post-approval GitHub mutation sequence.

**Important fields:** `id`, run ID, approval ID, review artifact ID/digest, repository ID, base branch/SHA, deterministic head branch, write idempotency key hash, operation status, commit SHA, GitHub PR ID/number/node ID/URL, attempt count, last provider response metadata, last reconciled-at, created/updated timestamps.

**Constraints/indexes:** One logical PR record per run; unique repository/head branch; unique repository/GitHub PR ID when known; unique idempotency key scope. Foreign keys enforce the approval/artifact association.

**Lifecycle:** `PENDING → BRANCH_READY → COMMIT_PUSHED → PR_CREATED`, with recoverable failure/reconciliation metadata. Lost responses trigger lookup, not a new random branch or PR.

### 4.16 `run_events` and `event_outbox`

**Purpose:** Durable, safe, ordered event projections and transactional publication handoff.

**Important fields:** Event ID, run ID, per-run sequence, schema version, event name, stage, safe JSON payload, occurred-at; outbox publication status/attempt/next-attempt timestamps.

**Constraints/indexes:** Unique `(run_id, sequence)` and event ID; outbox index on unpublished availability. Sequence is allocated in the same transaction as the canonical change.

**Canonical relationship:** Events describe committed state but do not replace `agent_runs` or artifact rows. Redis notifications are disposable; durable replay reads `run_events` within retention.

**Sensitivity/retention:** Payloads contain no secrets, hidden chain-of-thought, or unrestricted command output. Event retention may be shorter than core run records; an expired gap requires canonical refetch.

**Physical Prompt 2.2 tables:** `run_events` stores UUID event IDs, run/job FKs, positive unique
per-run sequence, schema version, allowlisted event name/stage, validated bounded JSONB, and
occurred-at. `event_outbox` is a one-to-one event FK with availability, publication time, bounded
attempt count, and safe error code; its partial pending index supports recovery. State version and
event sequence increment, event insert, job completion, and outbox insert share one transaction.

### 4.17 `idempotency_records`

**Purpose:** Replays safe API results and protects retriable creates/mutations.

**Important fields:** scope, authenticated actor ID, key hash, request fingerprint, status, resource/result reference, response code/digest, expiry, created/updated timestamps.

**Constraints/indexes:** Unique `(scope, actor_id, key_hash)`; reusing a key with a different request fingerprint returns conflict.

**Lifecycle:** Retention covers the maximum client/provider retry and reconciliation window. External-write records are retained with the PR record rather than expiring early.

## 5. Issue snapshot model

The live GitHub issue is mutable external state. It is used during selection and may be re-read for user-visible divergence, but it is not the run's reproducible instruction record.

Prompt 3.2 first freezes that information in `issue_preparations` before a run exists. At future run
creation, the API transaction will validate the preparation's ownership/current repository access
and materialize its immutable coordinates into `run_issue_snapshots`. All analysis, planning,
sandbox checkout, and artifact provenance then use the run snapshot. If the live issue changes
materially, the UI shows divergence and the user creates a new preparation/run or explicitly
starts a revision flow; existing history is never rewritten.

## 6. Patch, verification, approval, and commit integrity

The integrity chain is:

```text
run issue snapshot + base SHA
→ selected context version
→ plan/step provenance
→ patch attempt digest
→ test runs tied to patch attempt
→ frozen review artifact digest
→ approval tied to artifact digest and run version
→ pull-request record tied to approval and artifact
→ Git commit reconciled to the approved content
```

The review artifact digest uses versioned canonical serialization. It covers the run/repository identity, base SHA, normalized patch/diff, final patch-attempt digest, and verification association. No invisible modification is permitted between approval and GitHub write. Before writing, the system verifies artifact digest, approval validity, authorization, and current base-branch head. A mismatch blocks the write and records a stale/conflict outcome.

## 7. Data invariants

1. One AgentRun belongs to exactly one user, repository, and immutable issue snapshot.
2. One run captures exactly one immutable base branch and base SHA for an attempt lineage.
3. The run's repository must be within an installation the user is currently authorized to access for privileged operations.
4. Run state changes only through legal transitions using the expected row version.
5. Completed checkpoints and attempts are append-only and auditable.
6. Selected context, patch attempts, and verification results identify their source version and attempt.
7. A passing verification is never inferred from missing or skipped execution.
8. A review artifact is immutable and identifies the exact tested patch lineage.
9. Approval references one exact current review artifact digest and authenticated actor.
10. Changed/stale artifacts, stale base, permission loss, or target mismatch invalidate write eligibility.
11. PR creation requires a valid approval and one pull-request record for the run.
12. Database uniqueness and reconciliation prevent one approved run from producing multiple accidental PRs.
13. Redis cannot be the only copy of durable run, event, approval, or external-write state.
14. Browser state and SSE delivery never authorize state transitions or GitHub mutation.
15. Terminal states cannot resume ordinary work without an explicit new run or contract-defined revision transition.
16. Orchestration completion requires matching generation, run version, attempt, request identity,
    and lease ownership; stale or cancelled workers cannot commit.
17. Retry attempts are append-only and never exceed the configured hard maximum.

## 8. Transaction boundaries

- Run creation writes the run, issue snapshot, initial step, idempotency record, and `run.created` outbox event atomically.
- State transition writes the expected run version, checkpoint/result, and event/outbox entry atomically.
- Orchestration preparation, claim/transition, retry scheduling, recovery, failure, and cancellation
  each commit their job/checkpoint/run changes with the associated event/outbox entry.
- Approval writes the decision only after locking/checking the current artifact and expected run version.
- PR finalization creates or reuses the unique pull-request record before enqueueing external work.
- GitHub reconciliation updates the write record and run state in a transaction; provider calls occur outside the database transaction and are protected by durable operation state.

## 9. Retention and deletion direction

Exact periods require security, product, and measured storage evidence. The architecture supports separate policies for account/installation metadata, private source excerpts, patches/diffs, bounded command output, events, model telemetry, and external-write reconciliation. User deletion and installation revocation must stop access promptly while preserving only the minimum legally/operationally required audit and idempotency data. Phase 9 validates redaction and cleanup; no indefinite-retention claim is made.

## 10. Deferred schema decisions

- Exact PostgreSQL types, enum/check implementation, partitioning, and ORM.
- Whether bounded repository-analysis JSON should be normalized after later query/retention measurements.
- Artifact move to object storage if Phase 6/9 measurements exceed PostgreSQL bounds.
- Numeric retention periods and per-artifact size thresholds.
- Encryption-at-rest mechanism beyond managed-database and application-secret requirements.

These implementation choices may not weaken the invariants above.

## Prompt 6.4 read-model and output repair

No table or migration is added; head remains `20260904_0009`. The execution workspace queries
existing implementation/verification attempts, commands, chunks and checkpoint timestamps.
Canonical writes remain fenced; a bounded shared aggregate read lock prevents mixed snapshots.
New chunk content is sanitized before insert/outbox, retaining raw byte counts and sequence.
Chunk UUIDs now bind command/sequence/stream/raw bytes to preserve replay mismatch detection after
redaction; they are not exposed in the read model. Old rows are not rewritten and old output is
redacted at read boundaries. This changes stored diagnostic text, not patch source/digests.
Projection/retention limits and repair evidence: [PHASE_6_AUDIT.md](PHASE_6_AUDIT.md).
