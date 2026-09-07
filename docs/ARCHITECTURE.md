# System Architecture

**Status:** Planned full-product architecture; Phases 1–5 complete; Prompt 6.1 sandbox foundation
and Prompt 6.2 initial execution boundary PASS / COMPLETE / FROZEN with guarded LOCAL Docker
verification. Production immutable-image + runsc/Kata verification remains an unverified deployment
  requirement, not a Prompt 6.2 blocker. Prompts 6.1–6.4 and Phase 6 are COMPLETE / AUDITED / FROZEN;
the post-repair LOCAL Docker gate and Phase 1–6 contract checkpoint pass. Prompt 7.1 now implements
review and durable human decisions; its verification status is in [REVIEW.md](REVIEW.md).
Prompt 7.2 publication and its required engineering gates pass; see [PUBLICATION.md](PUBLICATION.md).
Prompt 7.3's deterministic engineering and audit checks pass, but the whole Phase 7 freeze is
blocked by missing mandatory live GitHub exit evidence. See [PHASE_7_AUDIT.md](PHASE_7_AUDIT.md).
Frozen Phase 6 evidence remains in
[PHASE_6_AUDIT.md](PHASE_6_AUDIT.md).

**Product:** GitHub Issue → PR Autonomous Coding Agent

**Architecture style:** Modular monorepo with independently deployed API, worker, web, and isolated runner boundaries

## 1. Architecture goals

- Implement the frozen issue-to-PR golden path as one real vertical workflow.
- Keep canonical run, artifact, approval, and external-write state durable and recoverable.
- Separate bounded synchronous APIs from long-running asynchronous agent work.
- Make progress observable without relying on perfect event delivery.
- Treat repository/model/provider content as untrusted and validate every boundary.
- Execute arbitrary repository code only in a dedicated isolated runner without server secrets.
- Bound context, provider calls, retries, repair, commands, output, resources, and cost.
- Bind human approval to the exact verified artifact and make GitHub writes idempotent.
- Remain credible for a 15-day MVP: modular components, not an imaginary enterprise platform.

## 2. Non-goals

This architecture does not target multi-region active-active service, Kubernetes, a service mesh, dozens of microservices, a large event bus, multi-agent swarms, collaborative IDE editing, universal languages/frameworks, deployment automation, billing, enterprise team/RBAC administration, a marketplace, automatic merge, arbitrary remote shell access, or vector infrastructure without retrieval evidence.

## 3. System context diagram

```mermaid
flowchart LR
    USER[Developer / maintainer]
    SYS[Issue-to-PR Agent System]
    GH[GitHub App and API]
    OAI[OpenAI API]
    RUN[Dedicated isolated runner infrastructure]
    OBS[Telemetry destination]

    USER -->|select, inspect, approve, cancel| SYS
    SYS -->|authorized repo/issue reads; approved writes| GH
    SYS -->|typed structured model requests| OAI
    SYS -->|secret-free bounded execution jobs| RUN
    SYS -->|redacted logs, metrics, traces| OBS
    SYS -->|canonical state and real progress| USER
```

GitHub and OpenAI are external, partially trusted providers. Connected repository content and all runner output are untrusted. The user controls final mutation but browser input still requires authentication, authorization, validation, and optimistic concurrency.

## 4. Component diagram

```mermaid
flowchart TB
    WEB[Next.js / React / TypeScript web]
    API[FastAPI API]
    DB[(PostgreSQL canonical state)]
    REDIS[(Redis broker and transient signals)]
    WORKER[Dramatiq worker]

    subgraph WM[Trusted worker modules]
      ORCH[Agent orchestrator]
      RI[Repository intelligence]
      PROVIDER[Typed OpenAI provider adapter]
      GHA[GitHub adapter]
      OUTBOX[Event outbox dispatcher]
    end

    subgraph SB[Separate untrusted execution boundary]
      CONTROL[Runner control service]
      BOX[Ephemeral sandbox per run / attempt]
    end

    OBS[Structured observability]

    WEB <-->|REST + SSE| API
    API <-->|transactions / reads| DB
    API -->|enqueue / wakeup| REDIS
    REDIS -->|at-least-once jobs| WORKER
    WORKER --> ORCH
    ORCH --> RI
    ORCH --> PROVIDER
    ORCH --> GHA
    ORCH --> CONTROL
    CONTROL --> BOX
    WORKER <-->|checkpoints / outbox| DB
    DB --> OUTBOX
    OUTBOX -->|transient publish| REDIS
    API --> OBS
    WORKER --> OBS
    CONTROL --> OBS
```

Repository intelligence, provider, orchestration, GitHub adapter, and observability are modules, not independent microservices. The runner is separate because it is a security and workload boundary.

## 5. Component responsibilities

| Component | Owns | Must not own/do |
| --- | --- | --- |
| Web | Authenticated product/workbench UI, canonical refetch, SSE projection, review/approval UX, local presentation state | Canonical AgentRun state, provider/GitHub credentials, repository execution, privileged authorization decisions |
| FastAPI API | Session/authn/authz, GitHub selection APIs, run creation/reads, cancellation and decisions, PR-finalize gate, SSE, validation, transaction boundaries | Long-running agent work, arbitrary repository execution, hidden client-only state transitions |
| PostgreSQL | Canonical users/installations/repositories, issue snapshots, runs/steps, analysis/context, attempts/tests, artifacts/approvals, write reconciliation, durable event/outbox records | Arbitrary source checkout or command execution |
| Redis | Dramatiq broker, transient event wakeups/pub-sub, short-lived locks/rate limits/caches when justified | Canonical run, approval, event replay, or PR-write state |
| Worker/Dramatiq | At-least-once job consumption, stage leases, orchestration, durable checkpointing, retries, cleanup/reconciliation | Treating memory/queue acknowledgement as completion; executing repository scripts on worker host |
| Agent orchestrator | **Through Prompt 5.2:** legal transition integration, generation/version/lease-bound checkpoints, bounded retry ownership, cancellation, recovery, strict events, and truthful unavailable-capability stop. **Planned:** actual provider/tool stage sequencing | Granting itself permissions, bypassing validation/approval, fabricating unavailable work, unbounded loops |
| Repository intelligence | **Through Phase 4:** exact-SHA deterministic inventory, supported-profile structure signals, ignore/noise and path/content validation, metadata/symbol/import/reference extraction, prepared-issue lexical/path/symbol/role ranking, one-hop reference/test/package expansion, explainable confidence, file/byte/estimated-token budgets, complete/partial outcomes and semantic digests, plus durable async run/UI integration | Executing repository code, blindly sending full repositories, vector DB by default |
| OpenAI provider layer | **Through Prompt 5.1:** provider-neutral typed request/results, OpenAI Responses adapter, Pydantic structured outputs, strict typed function schemas/calls, normalized errors/retryability, explicit zero SDK retries, bounded input/output/timeout/call policy, and model/token/latency/request-ID/truthful optional cost telemetry | Domain state transitions, orchestration retries, function execution, direct shell execution, browser/runner credentials, hard-coded provider response types |
| GitHub adapter | **Through Prompt 4.1:** GitHub App user flow, live repository/issue and exact-SHA reads, encrypted user-token rotation and safe failures. **Prompt 7.2:** deterministic approved writes/reconciliation using that user credential. Installation-token minting remains unimplemented and is unnecessary for this supported path. | Broad personal-token authority, writes without approval, auto-merge |
| Runner control + sandbox | **Prompt 6.1:** exact-identity secret-free source materialization, per-session writable workspace, hardened OCI policy, fixed probe, bounded lifecycle/cleanup. **Prompt 6.2:** authenticated control API, validated full-file proposal application, npm/pnpm discovery, exact argv install/build/lint/test, real bounded output | Application secrets, canonical state, direct GitHub/OpenAI/database/Redis access, host fallback, arbitrary shell control |
| Observability | Correlated redacted logs, metrics, traces, audit/security signals | Raw secrets, unrestricted repository content, hidden chain-of-thought, canonical business state |

Prompt 4.1 implements the deterministic first half of this boundary. It accepts the authorized
preparation identity plus exact repository/base SHA and GitHub tree/blob metadata, then emits a
versioned bounded inventory with structure evidence, lightweight code signals, stable semantic
digest, and explicit complete/partial outcomes. Prompt 4.2 implements the second pure
service boundary: it validates canonical prepared-issue/index identity, extracts bounded issue
signals, ranks indexed files with centralized weights and stable path tie-breaking, performs one-hop
bounded reference/test/package expansion, and selects within file/byte/estimated-token budgets. Its
typed `issue-context-v1` artifact carries explanations, confidence, budget/partial metadata, source
index provenance, and a duration-independent semantic digest. Prompt 4.3 preserves both frozen
contracts while adding authenticated idempotent run creation, an immutable run-local issue
snapshot, versioned JSON artifacts, leased worker execution, durable events, canonical reads, and
the analysis UI. The worker performs bounded GitHub reads only and never executes target code.

Prompt 5.1 adds `apps/api/app/model_provider` without connecting it to the AgentRun lifecycle. The
domain-facing protocol returns only provider-neutral Pydantic/dataclass contracts. The OpenAI
adapter uses Responses structured parsing, strict Pydantic function definitions, safe error
normalization, and typed usage/latency/correlation metadata. It never executes a returned function.
The API key is optional at process boot and required only when constructing this provider, so
Phase 1–4 liveness/authentication/analysis paths do not regress when model configuration is absent.
Provider response storage and input auto-truncation are disabled. SDK retries are explicitly zero.

Prompt 5.2 adds `apps/api/app/orchestration`, a planning queue/actor, migration-backed
`orchestration_checkpoints`, run/job generations, and strict durable events. One service owns
preparation, lease claim, legal transition, completion, retry, failure, cancellation, and expired
lease recovery. Prompt 5.3 registers `apps/api/app/planner`: production analysis completion creates
a planning attempt, transitions `ANALYZING → PLANNING`, runs a finite provider/read-only-tool loop,
and atomically accepts a typed plan/proposal as `PLAN_READY` without entering `IMPLEMENTING`.
Prompt 5.4 adds no parallel state store: an authorized bounded workspace query reconstructs the
run, planning checkpoint history, optional accepted artifact, safe tool/model audit, and durable
events from PostgreSQL. SSE remains a wakeup projection that triggers canonical refetch. See
[AGENT_RUNTIME.md](AGENT_RUNTIME.md), [PLANNER.md](PLANNER.md), and
[PHASE_5_AUDIT.md](PHASE_5_AUDIT.md).

Prompt 6.1 selects the ADR-021 hardened OCI control design inside `services/sandbox`. The trusted
API/worker runtime does not import the engine implementation. `SandboxRunner` accepts only strict
run/repository/preparation/base-SHA/source-digest identity and a bounded sanitized tar stream,
then delegates creation/inspection/fixed-probe/cleanup to a Docker-compatible engine configured
with a pinned image and production gVisor/Kata runtime. Container construction has no network,
mounts, socket, capabilities, privileged mode, or inherited target environment; it applies a
read-only root, non-root identity, bounded tmpfs workspaces, CPU/memory/PID/time/output limits, and
forced cleanup. Validated source and canonical identity are streamed over bounded stdin to a fixed
image-owned helper that writes only the root-owned source/control tmpfs mounts; daemon-side
`docker cp` and host mounts are not used. The backend fails closed. No AgentRun transition,
proposal application, command tool, schema, API route, queue, event, or UI is added. The
deterministic suite and guarded local Docker Desktop integration pass. The latter used the
explicit local/test-only `runc` exception and is not production-hardening evidence; production
still requires configured gVisor/Kata isolation. See [SANDBOX.md](SANDBOX.md).

Prompt 6.2 preserves that process boundary: the worker uses a typed authenticated HTTP client and
never invokes the OCI engine or a target command. Before dispatch PostgreSQL binds the initial
attempt to the run, repository, preparation, accepted planning artifact/proposal digest, base SHA,
generation/version/checkpoint, and sandbox session. The sandbox service revalidates the same
identity, applies the proposal, discovers exact commands, and streams real output. Completion
is checkpointed in `IMPLEMENTING`. Prompt 6.3 now atomically prepares verification work after
that checkpoint and owns `VERIFYING ↔ REPAIRING`, ending only at `PREPARING_REVIEW` handoff or
an existing terminal outcome. Every stage reconstructs the exact base plus accepted proposal/repair
chain in a fresh isolated workspace; PostgreSQL owns all lineage and command evidence. The
required real Docker repair gate now passes on the operator's rebuilt local image (`5 passed,
79 deselected, 1 warning in 137.85s`), resolving the earlier Codex blocker. Prompt 6.3 is COMPLETE /
FROZEN; this is local runc evidence only. See [VERIFICATION.md](VERIFICATION.md).

## 6. Trust boundaries

```mermaid
flowchart LR
    B[Browser: authenticated identity, untrusted input]
    T[Trusted API / worker / PostgreSQL / Redis]
    E[External providers: GitHub / OpenAI]
    C[Sandbox control boundary]
    U[Untrusted repository code / dependencies / output]

    B -->|session + validated requests| T
    T -->|least-privilege typed calls| E
    E -->|schema-validated responses| T
    T -->|opaque secret-free job| C
    C --> U
    U -->|bounded validated artifacts| C
    C -->|bounded result| T
```

Every crossing validates identity/authorization, schema, size, encoding, path/ref/URL policy, state/version, and budget as applicable. Repository code, comments, READMEs, issue text, filenames, manifests, package/build scripts, dependencies, model-generated arguments, and stdout/stderr are untrusted data and never policy.

Detailed threats and controls are in [SECURITY.md](SECURITY.md).

## 7. Secret boundaries

Server secrets exist only in the deployment secret manager, encrypted PostgreSQL credential fields
where explicitly required, and the minimum trusted API/worker process memory needed for a call.
Prompt 3.1 encrypts rotating GitHub user tokens under an independent Fernet key and hashes opaque
application sessions. Future GitHub App credentials mint short-lived installation tokens
server-side. OpenAI, PostgreSQL, Redis, application/session, and deployment credentials never enter
browser JavaScript, Redis job payloads as data, SSE events, model context, repository workspaces,
runner environments, or command output.

The runner receives an opaque execution identity, immutable source material/reference through the trusted control plane, patch/tool policy, and resource limits—never provider or infrastructure credentials. The browser receives an opaque secure session cookie, never provider keys. Logs redact headers, cookies, credentials, connection strings, and detected secrets.

See the secret-flow table and diagram in [SECURITY.md](SECURITY.md).

## 8. Canonical state ownership

PostgreSQL owns canonical durable state.

Redis does not own canonical AgentRun state.

Real-time events are projections.

State transitions, their checkpoint/artifact changes, and durable `run_events`/outbox entry commit in one PostgreSQL transaction. An outbox dispatcher publishes a transient Redis notification; connected SSE handlers then read authorized durable events. Lost Redis data or disconnected browsers may delay projection but cannot erase or authorize a run.

Recovery is:

```text
browser refresh / reconnect
→ fetch persisted AgentRun and current artifact state
→ reconstruct interface
→ resume SSE from last event ID / per-run sequence
→ refetch canonical state on any gap or uncertainty
```

Bounded plans, patches, diffs, and command excerpts initially live in PostgreSQL with size limits. Object storage is deferred until measurement demonstrates need.

## 9. Sync vs async boundary

Long-running agent work is asynchronous.

Prompt 2.1 makes the bounded database side concrete: FastAPI uses SQLAlchemy 2 async sessions over
the single asyncpg driver. One application-owned engine and pool create one scoped session per unit
of work. The session dependency rolls back on exceptions and always closes; successful commit
ownership stays explicit in future route/service transaction code. PostgreSQL connectivity is
bounded by the typed connection timeout. Alembic runs within `apps/api` and imports the same ORM
metadata; revision `20260829_0001` is the physical schema baseline.

Request-ID ASGI middleware validates or creates `X-Request-ID`, stores it in request state and a
context variable for safe logging, and attaches it to every response. Central handlers normalize
validation/HTTP/application errors; the middleware sanitizes otherwise unhandled exceptions.
`/health` is dependency-free liveness. `/ready` requires bounded PostgreSQL and Redis checks with
dependency-specific safe errors; Prompt 9.3 also checks sandbox-control liveness when that
capability is configured and reports measured dependency latency plus honest configuration-only
capability states. The owner-scoped `/runs/{run_id}/diagnostics` resource reconstructs bounded
operational evidence from existing PostgreSQL records. Structured logs and this read model remain
projections, never state-transition inputs. See [OBSERVABILITY.md](OBSERVABILITY.md).

Prompt 2.2 implements revision `20260829_0002`, a RedisBroker-backed Dramatiq queue, and a separate
`apps/worker` process. The worker consumes a secret-free typed payload identifying one durable
`(run_id, stage, attempt)` job. The one controlled diagnostic actor performs only the legal
`CREATED → ANALYZING` transition with expected-version compare-and-set; duplicate delivery
reconciles the completed job and cannot add a second transition event. Retries are capped at three
for transient failures, while deterministic schema/state failures are not blindly retried.

### Synchronous/bounded API path

- session, authentication, authorization, CSRF, validation;
- health/readiness;
- installation/repository/issue listing and bounded details;
- run creation transaction, issue/base snapshot capture, and job enqueue acknowledgement;
- canonical run/artifact reads and paginated lists;
- cancellation request and review decision recording;
- PR-finalize validation and durable operation enqueue;
- SSE connection/replay setup.

Provider/API calls used for repository/issue selection are bounded request work with timeouts and pagination. If a required source capture cannot meet the request budget, the API may create a pending operation only if the contract explicitly preserves atomic run creation; it must not partially create an unbound run.

Prompt 3.1 implements the repository authorization foundation of this bounded path. The callback maps identity from
GitHub `/user` and installations from `/user/installations`. Every repository page refreshes that
mapping and calls `/user/installations/{installation_id}/repositories`, using an expiring signed
cursor only for navigation. PostgreSQL-cached repository metadata is never used as proof of access.
Prompt 3.2 reuses that live mapping for issue list/detail, excludes pull requests from GitHub's
combined issue response, and resolves the default branch to an exact full commit SHA. A bounded
state-changing API inserts an immutable idempotent pre-run preparation record; it does not create a
run, clone source, or execute repository content.
Prompt 3.3 projects these bounded APIs through typed browser contracts with credentialed session
requests, canonical detail before preparation, stale-selection guards, and inert issue text. The
browser cannot supply the captured SHA. Prompt 4.3 creates the run only from that server-owned
preparation, copies it to an immutable run-local snapshot, and revalidates live repository access
for create/read/event/retry/cancel operations.

Prompt 4.3 returns the durable run before analysis and enqueues one opaque `(run_id, stage,
attempt, expected_version)` job after commit. The worker claims a bounded lease, reads the exact
captured commit through the GitHub adapter, persists `repository-index-v1`, then persists
`issue-context-v1`. Each checkpoint, version increment, event, and outbox wakeup intent commits
atomically. Duplicate or stale delivery cannot overwrite a newer checkpoint. Prompt 5.2 now
atomically prepares a planning job/checkpoint after a complete analysis and enqueues it after
commit. The planning worker may perform only the guarded `ANALYZING → PLANNING` transition and
currently records a truthful unavailable-capability checkpoint instead of a fake plan.

### Asynchronous worker path

- repository acquisition/preparation and indexing;
- context selection;
- model planning and implementation/repair calls;
- sandbox provisioning, dependency operations, patching, build/lint/test;
- diff/review-artifact preparation;
- expensive reconciliation and final GitHub branch/commit/push/PR sequence.

HTTP never stays open for the agent lifecycle. POST endpoints return the durable resource/operation with `202`; REST and SSE expose progress.

## 10. AgentRun state machine

**Phase 7 prompt allocation (canonicalized 2026-09-04; 7.1 implementation in [REVIEW.md](REVIEW.md)):**
[ROADMAP.md](ROADMAP.md) assigns review and durable authenticated approval/rejection to
**7.1 — Diff Review + Human Approval**. It freezes the verified artifact at
`PREPARING_REVIEW → WAITING_APPROVAL`; approval is a durable decision while the run remains
`WAITING_APPROVAL`, and rejection records the decision with `WAITING_APPROVAL → REJECTED`.
Existing applicable cancellation/failure rules remain. The diagram's revision path does not
expand Prompt 7.1 beyond the approved approval/rejection slice.

**7.2 — Approved GitHub PR Golden Path** owns approved finalization into `PR_CREATING` and
the real PR result into `COMPLETED`, preserving existing stale-base/failure/cancellation rules.
Authorization/base-SHA revalidation, minimum required write permission, deterministic approved
writes and reconciliation belong there. Before 7.2, permissions remain Metadata/Issues/Contents
read-only; 7.1 has no branch/commit/push/PR operation. **7.3 — Phase 7 Hardening + E2E +
Audit/Freeze** owns bounded integration hardening, required E2E and the whole-phase audit/freeze.
Prompt 7.2 implements approved publication; Prompt 7.3's deterministic integration, audit and
required live GitHub evidence pass, and Phase 7 is frozen. The 7.1
implementation uses these existing states, adding no lifecycle state or GitHub mutation. No
Phase 8 work has begun.

```mermaid
stateDiagram-v2
    [*] --> CREATED
    CREATED --> ANALYZING
    ANALYZING --> PLANNING
    PLANNING --> IMPLEMENTING
    IMPLEMENTING --> VERIFYING
    VERIFYING --> PREPARING_REVIEW: pass
    VERIFYING --> REPAIRING: fail and budget remains
    REPAIRING --> VERIFYING: repair applied
    PREPARING_REVIEW --> WAITING_APPROVAL
    WAITING_APPROVAL --> PLANNING: request revision
    WAITING_APPROVAL --> REJECTED: reject
    WAITING_APPROVAL --> PR_CREATING: approved + finalize
    PR_CREATING --> COMPLETED
    PR_CREATING --> BLOCKED_STALE_BASE: base changed
    PR_CREATING --> CANCELLED: between reconciled external steps only

    CREATED --> CANCELLED
    ANALYZING --> CANCELLED
    PLANNING --> CANCELLED
    IMPLEMENTING --> CANCELLED
    VERIFYING --> CANCELLED
    REPAIRING --> CANCELLED
    PREPARING_REVIEW --> CANCELLED
    WAITING_APPROVAL --> CANCELLED

    CREATED --> FAILED
    ANALYZING --> FAILED
    PLANNING --> FAILED
    IMPLEMENTING --> FAILED
    VERIFYING --> FAILED
    REPAIRING --> FAILED
    PREPARING_REVIEW --> FAILED
    PR_CREATING --> FAILED

    COMPLETED --> [*]
    FAILED --> [*]
    CANCELLED --> [*]
    REJECTED --> [*]
    BLOCKED_STALE_BASE --> [*]
```

`cancel_requested_at` is an orthogonal durable flag while active work cooperates. Illegal/stale transitions are rejected with expected-version compare-and-set.

The diagram and transition table describe the eventual full lifecycle. Prompt 5.2 performs
`ANALYZING → PLANNING` only after a complete persisted Phase 4 artifact binding and planning
checkpoint exist. Prompt 5.3 validates and persists the actual plan/proposal, then remains in
`PLANNING` with `current_step=PLAN_READY`; only a later authorized implementation prompt may enter
`IMPLEMENTING`.

| State | Meaning / owner | Legal predecessors → successors | Durable minimum | Cancel/failure/retry |
| --- | --- | --- | --- | --- |
| `CREATED` | API captured source and queued work | Start → `ANALYZING`, `CANCELLED`, `FAILED` | user/repo/issue snapshot/base SHA, version, idempotency, initial step/event | Immediate before lease; enqueue transient retry legal |
| `ANALYZING` | Worker acquires repo metadata and selects context | `CREATED` → `PLANNING`, `CANCELLED`, `FAILED` | lease, index/profile/budgets, selected context or typed failure | Cooperative; transient fetch retry; restart from checkpoint |
| `PLANNING` | Worker/provider produces validated plan | `ANALYZING` or revision from `WAITING_APPROVAL` → `IMPLEMENTING`, `CANCELLED`, `FAILED` | context version, provider attempt/telemetry, validated persisted plan | Cooperative; bounded provider/schema retry |
| `IMPLEMENTING` | Worker orchestrates patch in runner | `PLANNING` → `VERIFYING`, `CANCELLED`, `FAILED` | sandbox execution, patch attempt/digest, tool records | Terminate runner; bounded semantic retry only |
| `VERIFYING` | Runner executes selected checks | `IMPLEMENTING`/`REPAIRING` → `PREPARING_REVIEW`, `REPAIRING`, `CANCELLED`, `FAILED` | exact patch ID, test runs, output bounds, outcome | Terminate runner; transient infra retry distinct from failed test |
| `REPAIRING` | Worker/provider creates bounded repair | failed `VERIFYING` → `VERIFYING`, `CANCELLED`, `FAILED` | failure evidence, repair count/budget, child patch attempt | Cooperative; bounded semantic attempts, never unbounded |
| `PREPARING_REVIEW` | Worker freezes final review artifact | passed `VERIFYING` → `WAITING_APPROVAL`, `CANCELLED`, `FAILED` | exact diff, digest, tests, repairs, risk notes | Cooperative; deterministic generation may restart |
| `WAITING_APPROVAL` | API/user decision boundary | `PREPARING_REVIEW` → `PR_CREATING`, `PLANNING`, `REJECTED`, `CANCELLED` | current immutable artifact/version; decisions | Immediate cancel; no automatic retry/work |
| `PR_CREATING` | Worker/GitHub adapter reconciles approved writes | approved/finalized `WAITING_APPROVAL` → `COMPLETED`, `BLOCKED_STALE_BASE`, `FAILED` | approval/artifact, write record, branch/commit/PR checkpoints | Cancel only before external step; transient idempotent retry/reconcile |
| `COMPLETED` | Terminal real PR result | `PR_CREATING` → terminal | commit SHA, PR ID/URL, execution summary | No retry; reads only |
| `FAILED` | Terminal exhausted/unsafe/config failure | Any applicable active state → terminal | category, safe summary, last checkpoint, action requirement | No automatic resume; new run if appropriate |
| `CANCELLED` | Terminal cancellation and cleanup outcome | Cancellable active states → terminal | actor/time, last checkpoint, cleanup result | No resume |
| `REJECTED` | Terminal user rejection | `WAITING_APPROVAL` → terminal | decision/artifact identity | No write; new run/revision must be explicit |
| `BLOCKED_STALE_BASE` | Terminal old run cannot write to moved base | `PR_CREATING` pre-write check → terminal | old/new head, invalidated approval, no-write evidence | New run against new SHA; never silent rebase |

## 11. Durable checkpoints

Each checkpoint supports refresh, audit, crash recovery, duplicate delivery, and bounded retry:

1. Run created, issue snapshot/default branch/base SHA captured, idempotency result stored.
2. Stage step/lease acquired against expected run version.
3. Repository inventory/profile/budget outcome persisted.
4. Selected context items and digests persisted.
5. Planning attempt job/checkpoint persisted and finite read-only planner invoked.
6. Validated structured plan/proposal, tool activity, and provider telemetry persisted; `PLAN_READY`.
7. Sandbox execution and implementation patch attempt persisted.
8. Every verification command/result and bounded output metadata persisted.
9. Every normalized failure and repair attempt/patch lineage persisted.
10. Final review artifact/digest and verification association frozen.
11. Approval/rejection/revision decision persisted against exact artifact/version.
12. Unique GitHub write operation created before external mutation.
13. Branch, pushed commit, and PR result/reconciliation recorded as separate external checkpoints.
14. Terminal state, execution summary, and cleanup outcome persisted.

Events/outbox entries commit with each user-visible checkpoint. A queue acknowledgement alone is never a checkpoint.

## 12. Sequence diagram — run creation + analysis

```mermaid
sequenceDiagram
    actor User
    participant Web
    participant API
    participant GH as GitHub Adapter
    participant DB as PostgreSQL
    participant Q as Redis/Dramatiq
    participant W as Worker
    participant RI as Repo Intelligence

    User->>Web: Select repository and issue
    Web->>API: POST /api/v1/runs (Idempotency-Key)
    API->>DB: Load owning immutable Phase 3 preparation
    API->>GH: Revalidate current repository authorization
    GH-->>API: Authorized
    API->>DB: Tx: run-local snapshot + CREATED run + analysis/job + events/outbox
    DB-->>API: run ID/version
    API->>Q: Enqueue analysis after commit
    API-->>Web: 202 canonical run
    Q-->>W: At-least-once job
    W->>DB: Acquire stage lease/version; ANALYZING
    W->>GH: Materialize/read tree at captured SHA
    W->>RI: Index deterministic metadata; select bounded context
    RI-->>W: Versioned index/context or typed partial/failure
    W->>DB: Tx checkpoints: index, then context + ANALYSIS_READY + events/outbox
    Web->>API: GET run/state then SSE
    API-->>Web: Canonical state + projected events
```

## 13. Sequence diagram — planning + patch proposal

```mermaid
sequenceDiagram
    participant W as Worker/Orchestrator
    participant DB as PostgreSQL
    participant P as OpenAI Provider
    participant RC as Runner Control
    participant SB as Ephemeral Sandbox

    W->>DB: Load immutable snapshot/context and acquire PLANNING lease
    W->>P: Typed structured plan request with bounded untrusted context
    P-->>W: Structured result or normalized error
    W->>W: Validate schema, paths, policy, budgets
    W->>DB: Persist plan and transition IMPLEMENTING
    W->>RC: Secret-free execution request at base SHA
    RC->>SB: Provision isolated workspace
    W->>P: Typed implementation/tool request
    P-->>W: Validated patch/tool proposal
    W->>RC: Apply bounded patch in workspace
    RC->>SB: Validate path and apply
    SB-->>RC: Patch/diff/status
    RC-->>W: Bounded digest/result
    W->>DB: Persist patch attempt and transition VERIFYING
```

## 14. Sequence diagram — sandbox verification + repair

```mermaid
sequenceDiagram
    participant W as Worker/Orchestrator
    participant DB as PostgreSQL
    participant RC as Runner Control
    participant SB as Ephemeral Sandbox
    participant P as OpenAI Provider

    W->>RC: Run policy-selected test/lint/build commands
    RC->>SB: Execute with time/resource/network/output limits
    SB-->>RC: Exit status + bounded output
    RC-->>W: Validated verification result
    W->>DB: Persist test run/checkpoint
    alt verification passes
      W->>DB: Transition PREPARING_REVIEW
      W->>DB: Freeze exact artifact then WAITING_APPROVAL
    else verification fails and repair budget remains
      W->>DB: Persist normalized failure; transition REPAIRING
      W->>P: Typed repair request with bounded evidence
      P-->>W: Repair patch or normalized error
      W->>RC: Apply repair in same lineage / fresh controlled workspace
      RC-->>W: New patch attempt digest
      W->>DB: Persist repair attempt; transition VERIFYING
    else failure exhausted or unsafe
      W->>DB: Persist terminal FAILED outcome
      W->>RC: Terminate and clean workspace
    end
```

## 15. Sequence diagram — approval + PR creation

```mermaid
sequenceDiagram
    actor User
    participant Web
    participant API
    participant DB as PostgreSQL
    participant Q as Redis/Dramatiq
    participant W as Worker
    participant GH as GitHub Adapter

    Web->>API: GET immutable review artifact
    API-->>Web: Diff, digest, tests, repairs, base SHA
    User->>Web: Explicit approve
    Web->>API: POST decision (artifact ID/digest, If-Match, Idempotency-Key)
    API->>DB: Tx: validate current artifact/version/authz; record approval
    API-->>Web: Approval recorded; no GitHub mutation yet
    Web->>API: POST pull-request (Idempotency-Key)
    API->>GH: Read current authorization and base head
    alt base or permission mismatch
      API->>DB: Invalidate approval / BLOCKED_STALE_BASE or conflict
      API-->>Web: Safe stale/authorization error; no write
    else valid
      API->>DB: Tx: unique write record + PR_CREATING + outbox
      API->>Q: Enqueue finalize job
      API-->>Web: 202 operation
      Q-->>W: At-least-once job
      W->>DB: Reconcile current write checkpoint
      W->>GH: Create/reuse deterministic branch, commit approved artifact, push, create/reconcile PR
      GH-->>W: Commit/PR or ambiguous response
      W->>GH: Query deterministic identity when ambiguous
      W->>DB: Persist branch/commit/one PR; COMPLETED + event
      Web->>API: REST/SSE refresh
      API-->>Web: Real PR URL and execution summary
    end
```

## 16. Event architecture

The event delivery invariant is state transaction → durable event/outbox → transient publish/wakeup → authorized SSE replay/live stream. Delivery is at least once. Each event has an immutable ID and monotonic per-run sequence. Clients deduplicate, detect gaps, and refetch canonical state when uncertain. Redis pub/sub is optional acceleration, never replay/canonical storage.

Prompt 2.2 implements this invariant with separate `run_events` and one-to-one `event_outbox`
tables. The outbox publisher marks success only after Redis accepts an opaque event-ID wakeup;
failure increments bounded safe metadata and leaves the event pending. Publication may duplicate
after an ambiguous crash, which is safe because replay/deduplication uses durable event ID and
per-run sequence. The SSE handler subscribes before replay to close the replay/live race, queries
PostgreSQL after wakeups, supports `Last-Event-ID`, emits keepalives, and cleans up subscriptions.

Safe events cover run/state, stage, context, plan, tool, verification, repair, review, approval, cancellation, GitHub write, failure, and completion. Full envelope and family are in [API_CONTRACT.md](API_CONTRACT.md). No event contains credentials, hidden chain-of-thought, unrestricted provider data, or unbounded output.

## 17. Data-model relationship summary

`agent_runs` is the aggregate root bound to `users`, `repositories`, and one immutable `run_issue_snapshot`. It owns step checkpoints, one versioned repository analysis, selected context, tool calls, patch attempts, test runs, immutable review artifacts, append-only decisions, one logical PR operation, and ordered events/outbox.

The integrity chain is snapshot/base SHA → context → plan → patch lineage → tests → review artifact digest → approval → GitHub write/commit. Database constraints and transactions enforce the chain. See [DATA_MODEL.md](DATA_MODEL.md).

## 18. Retry strategy

There is no universal retry loop.

| Category | Examples | Owner | Behavior |
| --- | --- | --- | --- |
| Safe transient | Provider timeout/rate limit/temporary 5xx, GitHub 5xx/rate limit, runner-control temporary failure, queue redelivery | Orchestrator/adapter/worker as explicitly assigned | Prompt 5.2 centralizes planning retry at configured maximum 1..5 (default 3), persists every attempt, and leaves SDK/Dramatiq retries at zero. Retries are currently immediate; measured backoff/`Retry-After` scheduling remains planned. |
| Bounded semantic | Malformed structured output, invalid path references, patch application correction, test diagnose/repair | Orchestrator | Separate small configured budget per category; persist every attempt and evidence; no exponential infrastructure retry masquerading as repair |
| Never blindly retry | Authn/authz/revocation, stale base, approval/artifact mismatch, policy/security violation, unsupported profile, deterministic invalid transition/config credentials | API/orchestrator | Stop or require user/developer action; record safe typed outcome; no automatic retry |

Planning has exact configured lease, timeout, and attempt bounds. Counts and timing for later stages
remain subject to Phase 5/6 measurement. Retry ownership stays single-layered so nested adapters
do not multiply attempts invisibly.

## 19. Idempotency strategy

- **Run creation:** authenticated user + operation scope + `Idempotency-Key`; same fingerprint returns the same run, different fingerprint conflicts.
- **Worker delivery:** durable key `(run_id, stage, generation, attempt)` plus request identity,
  lease, expected run version, and checkpoint; duplicates no-op/reconcile.
- **State updates:** transaction plus compare-and-set version; event sequence/outbox commits atomically.
- **Approval:** user/scoped key plus exact artifact ID/digest and expected run version; append-only decision uniqueness.
- **PR operation:** one unique `pull_request_record` per run/approval artifact, deterministic head branch (derived from stable run identity), and request key.
- **Branch/commit/push/PR:** query/reuse branch, record pushed commit, find PR by repository/head/base and run marker; a lost response triggers reconciliation before retry.

The explicit invariant is one approved run → at most one logical PR created by the system.

## 20. Cancellation

- **Queued/CREATED:** immediate durable cancellation; worker sees terminal state and no-ops.
- **Analysis/planning:** cooperative at provider/file boundaries; current provider call may finish but result is discarded if cancellation/version wins.
- **Implementation/verification/repair:** request runner termination, grace period, forced kill, descendant/workspace cleanup, and durable outcome.
- **Preparing review/waiting approval:** immediate; no write eligibility remains.
- **PR creation:** allowed before the next external atomic step. Once a GitHub request is in flight, do not issue compensating deletion; finish reconciliation and report completed/failed or cancellation-too-late honestly.

Cancellation is a durable flag and event. Prompt 5.2 also advances generation/version and marks
active planning jobs/checkpoints cancelled so late results cannot commit. Every later stage must
check it before side effects and checkpoints. Cleanup is bounded and observable.

## 21. Worker crash recovery

Canonical state never depends on worker memory. A worker acquires a PostgreSQL stage lease with owner, expiry, heartbeat, and expected run version. On crash:

- another delivery waits for an active lease; authenticated `POST /runs/{id}/resume` can reclaim an
  expired planning lease or redispatch pending durable work;
- completed checkpoints make duplicate work a no-op;
- deterministic analysis/review preparation may restart from the last input checkpoint;
- provider calls may retry only if no completed validated output exists and budget permits;
- sandbox execution is not resumed from worker memory—runner state is queried by execution ID, then reconciled, terminated, or restarted as a new attempt;
- tests/repair/diff generation preserve each finished attempt and start a new numbered attempt if restart is safe;
- orphan cleanup scans expired executions and records cleanup outcome;
- stale workers cannot commit because compare-and-set version/lease ownership fails.

This is at-least-once recovery with durable idempotency, not exactly-once delivery. Prompt 5.2 has
no automatic expired-lease scanner; explicit resume is the current recovery trigger.

## 22. Provider failure behavior

| Condition | Category | Outcome |
| --- | --- | --- |
| Timeout, temporary 5xx/network | Retryable transient | Bounded adapter/worker retry with jitter; persist telemetry/failure; fail explicitly when exhausted |
| Rate limit | Retryable transient | Respect `Retry-After` and run budget; may surface delayed/actionable state |
| Malformed structured output | Bounded semantic | Schema rejection and limited re-prompt/repair; never execute malformed content |
| Context overflow | Semantic/config/actionable | Deterministic rebudget once if policy permits; otherwise explicit context-limit failure, not blind retry |
| Authentication/invalid key | Developer/configuration terminal | Stop provider work, alert operator safely; never ask user to expose a key |
| Unsupported/provider policy response | Terminal or user-action-required | Normalized safe category and retained last checkpoint |

Every error becomes a stable application category. Model choice is configuration; provider errors do not mutate state outside legal transitions.

## 23. GitHub failure behavior

| Condition | Outcome/recovery |
| --- | --- |
| Authorization revoked, installation removed/suspended, permission lost | Stop privileged work, mark actionable failure/conflict, invalidate write eligibility, require reconnection; no retry bypass |
| Repository archived/deleted or issue missing | Block new run or fail active source operation with captured authorized diagnostics |
| Issue changed/closed | Preserve immutable snapshot and surface divergence; never rewrite run instructions silently |
| Rate limit/transient 5xx/network | Bounded backoff respecting provider metadata; reads restart safely, writes reconcile before retry |
| Branch protection | Surface typed conflict; never bypass or auto-merge |
| Branch collision | Reconcile if deterministic branch belongs to this run; otherwise safe conflict |
| Stale base | Block write and invalidate approval; old run becomes `BLOCKED_STALE_BASE` |
| Duplicate PR/finalize delivery | Reuse unique write record and query deterministic head/base/run marker |
| PR succeeds but response is lost | Query GitHub for the deterministic head branch/PR marker and persist the existing PR; do not create another |

Installation tokens are short-lived, minted only in trusted server/worker memory, and never sent to the runner.

## 24. Stale base SHA

Each run and all attempts are permanently bound to the captured base SHA. Sandbox execution never silently moves to a newer commit. Before the PR operation is accepted and again before the first write where needed, the GitHub adapter reads the live base-branch head.

If it differs:

1. perform no branch/commit/PR write;
2. mark the artifact/approval stale and persist old/new head evidence;
3. transition the old run to `BLOCKED_STALE_BASE` with a user-visible explanation;
4. offer a controlled new run against the new SHA that repeats analysis, planning/patch applicability, verification, diff freeze, and approval;
5. never silently rebase or reuse the old approval.

This conservative MVP strategy prioritizes exact-artifact integrity over automatic rebase complexity.

## 25. Sandbox topology

```mermaid
flowchart LR
    W[Trusted worker]
    C[Authenticated runner control API]
    S[Scheduler / provisioner]
    E[Ephemeral hardened container or microVM]
    WS[Bounded workspace at base SHA]
    NP[Deny-by-default network policy]
    A[Bounded artifacts]

    W -->|opaque execution spec; no secrets| C
    C --> S
    S --> E
    E --> WS
    NP --> E
    E -->|exit, diff, output chunks, resource use| A
    A -->|validated digests/results| C
    C --> W
```

Required controls include non-root/minimal privileges, no host mounts, symlink-aware path containment, immutable base plus bounded writable layer, CPU/memory/PID/time/disk/inode/output caps, no ingress, deny-by-default egress, cancellation/kill, and cleanup. The exact hardened runtime or provider is selected in Phase 6 after a security/deployment spike. Docker alone and ordinary serverless functions are not treated as sufficient proof.

## 26. Observability

Structured telemetry correlates `request_id`, `run_id`, safe repository ID, run version, stage, step/job/tool ID, model request, sandbox execution, test/repair attempt, GitHub write operation, and final outcome.

Metrics include API/stage/queue/model/sandbox/test/GitHub latency, event lag, tokens, provider cost estimate when available, retry/failure categories, output truncation, resource-limit events, cancellation/cleanup, and final outcomes. Traces cross API → DB/outbox → queue → worker → provider/runner/GitHub using safe IDs. Audit events emphasize authorization, approval, artifact digest, stale base, policy denial, and write reconciliation.

No private source, prompt/response body, credential, unrestricted command/output, or high-cardinality repository name becomes a general metric/log field. Prompt 5.1 implements in-memory
per-result provider/model/latency/request/response/token/optional-cost telemetry only. Prompt 5.2
adds durable run/generation/stage/attempt/job/checkpoint correlation and safe retry/failure events.
Durable model telemetry, metrics/log export, and user-facing projection remain deferred.

## 27. Deployment topology

```mermaid
flowchart TB
    CDN[Frontend hosting / CDN]
    API[FastAPI service]
    WORKER[Persistent worker service]
    DB[(Managed PostgreSQL)]
    REDIS[(Managed Redis)]
    RUNNERS[Dedicated sandbox execution infrastructure]
    SM[Secret manager]
    TEL[Logs / metrics / traces]

    CDN --> API
    API --> DB
    API --> REDIS
    REDIS --> WORKER
    WORKER --> DB
    WORKER --> RUNNERS
    SM --> API
    SM --> WORKER
    API --> TEL
    WORKER --> TEL
    RUNNERS --> TEL
```

Frontend/API may use convenient managed hosting if it supports authenticated SSE and service requirements. Workers require persistent background execution. PostgreSQL and Redis should be managed where practical. The sandbox may require dedicated persistent hosts/pools or a specialized isolation provider because ordinary serverless execution may lack isolation, duration, process, filesystem, and cleanup controls. Vendor selection remains separate from these requirements.

## 28. Future scaling considerations

Only after measurement:

- add worker replicas; PostgreSQL leases/idempotency already support at-least-once concurrency;
- partition queues by workload or priority without changing canonical state;
- enforce sandbox pool concurrency and per-user quotas;
- cache immutable repository metadata/indexes by repository/base SHA/analyzer version with authorization-safe references;
- coordinate GitHub/provider rate limits through Redis plus durable outcomes;
- move large artifacts to encrypted object storage while retaining canonical metadata/digests in PostgreSQL;
- add event fan-out infrastructure if SSE load exceeds bounded API/outbox design;
- archive/partition high-volume event or attempt data based on measured retention needs.

No multi-region, Kubernetes, service mesh, or enterprise bus is part of the MVP.

## 29. Known limitations

- ADR-021 selects hardened OCI on dedicated infrastructure and configures conservative limits.
  Guarded local Docker runtime/network/resource/cleanup evidence passes; production deployment
  still requires verification with the configured `runsc` or Kata runtime and pinned image.
- The first target profile is intentionally limited to single-root Node.js TypeScript/JavaScript repositories using npm or pnpm and explicit scripts.
- Monorepos, Yarn, native toolchains, required external services, submodules, Git LFS-heavy and binary/vendor/generated-heavy repositories are unsupported initially.
- Exact repository/context/resource/retention/performance thresholds await measured baselines.
- SSE compatibility with final hosting/proxies requires Phase 2/10 testing.
- GitHub branch/commit/PR is not a provider transaction; durable reconciliation manages partial success.
- PostgreSQL artifact storage is bounded and may need object storage after measurement.
- Deterministic retrieval may miss semantic relationships; vector infrastructure remains evidence-gated.
- LLM correctness is not guaranteed; verification and human approval remain required.
- Issue preparation is deliberately pre-run state. Run creation and materialization of the final
  one-to-one run issue snapshot remain later work and must revalidate ownership/current access.

## 30. ADR links

Architecture choices and alternatives are recorded in [DECISIONS.md](DECISIONS.md):

- ADR-001 modular monorepo and sandbox service boundary
- ADR-002 Next.js/TypeScript frontend
- ADR-003 FastAPI/Pydantic API
- ADR-004 PostgreSQL canonical state and transactional outbox
- ADR-005 Redis/Dramatiq queue responsibilities
- ADR-006 SSE transport
- ADR-007 GitHub App integration
- ADR-008 OpenAI provider abstraction
- ADR-009 deterministic repository intelligence/no vector DB
- ADR-010 bounded Node.js TypeScript/JavaScript target profile
- ADR-011 dedicated isolated runner boundary
- ADR-012 exact-artifact approval and idempotent GitHub writes

Related contracts: [API_CONTRACT.md](API_CONTRACT.md), [DATA_MODEL.md](DATA_MODEL.md), [SECURITY.md](SECURITY.md), and [TEST_STRATEGY.md](TEST_STRATEGY.md).

## Prompt 6.4 execution projection

The authenticated `execution-workspace` resource reconstructs existing attempt/command/chunk
history with a short shared aggregate lock, fixed query/output caps and server-side redaction.
It introduces no persistence owner, schema, runner or state transition. The web view replaces
canonical snapshots on refresh/SSE wakeup and rejects older versions/sequences; it never appends
SSE output as truth. Historical planning labels now distinguish accepted proposal from execution.
Only the existing resume/cancel operations are exposed. See [PHASE_6_AUDIT.md](PHASE_6_AUDIT.md)
for bounds, security repairs, final gate and Phase 1–6 checkpoint. Prompt 7.1 extends only the
read projection's PASS eligibility to `WAITING_APPROVAL`/`REJECTED`; execution behavior is unchanged.

## Prompt 7.1 review boundary

The worker reuses captured-SHA source reads and accepted proposal/repair lineage to reconstruct
source bytes in memory and compare the existing verified workspace digest. No target execution
or host repository-file modification occurs. Existing stage leases and version/generation fences
own artifact acceptance; an additive migration makes artifact/decision rows immutable. REST
decisions lock the run and require authenticated ownership, live repository authorization,
exact artifact/digest, origin, expected version and durable actor/idempotency fingerprint.
PostgreSQL/outbox owns the result; SSE only signals canonical reconstruction. See
[REVIEW.md](REVIEW.md) and ADR-025 for bounds, unsupported revisions and read/write separation.

## Prompt 7.2 publication boundary

[PUBLICATION.md](PUBLICATION.md) and ADR-026 implement the previously planned approved GitHub
sequence with the existing user credential, one durable operation and fenced per-step intent/
confirmation. Live installation permission checks require Contents write and Pull requests write;
actual activation is an operator prerequisite, not a verified environment change. Approval remains
immutable; publication binds its original version/generation and never regenerates source.
PR creation uses the existing worker/outbox and conditional between-step cancellation; uncertain
remote outcomes reconcile before further mutation. Exact approved tree/parent/commit identity is
checked before non-force publication. Full verification evidence remains visible through
PR_CREATING, COMPLETED and BLOCKED_STALE_BASE without changing execution or verification behavior.
