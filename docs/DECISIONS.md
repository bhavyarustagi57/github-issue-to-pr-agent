# Architecture Decision Records

**Status:** Append-only architecture decision log

**Established:** 2026-08-29

**Scope:** Planned 15-day MVP architecture plus accepted implementation decisions through Phase 4

## ADR policy

After this file is established, decisions are append-only. A later change adds a superseding ADR and links the prior decision; it does not silently rewrite history. Objective clerical corrections may preserve an ADR's meaning.

Each ADR uses:

```text
ADR-NNN — Title
Status:
Date:
Context:
Decision:
Alternatives:
Consequences:
Risks:
Revisit trigger:
```

## Index

| ADR | Decision | Status |
| --- | --- | --- |
| ADR-001 | Modular monorepo with one explicit sandbox service boundary | Accepted |
| ADR-002 | Next.js and TypeScript for the web application | Accepted |
| ADR-003 | Python, FastAPI, and Pydantic for the API | Accepted |
| ADR-004 | PostgreSQL is canonical state with a transactional event outbox | Accepted |
| ADR-005 | Redis and Dramatiq provide transient queue and coordination services | Accepted |
| ADR-006 | Server-Sent Events provide run progress | Accepted |
| ADR-007 | GitHub App installations authorize repository access | Accepted |
| ADR-008 | OpenAI is the default behind a typed provider boundary | Accepted |
| ADR-009 | Deterministic repository intelligence; no vector database initially | Accepted |
| ADR-010 | Initial target profile is bounded Node.js TypeScript/JavaScript repositories | Accepted |
| ADR-011 | Arbitrary code runs only in dedicated isolated runner infrastructure | Accepted |
| ADR-012 | Exact-artifact approval and idempotent GitHub writes | Accepted |
| ADR-013 | npm workspaces and uv provide reproducible repository tooling | Accepted |
| ADR-014 | SQLAlchemy async and Alembic own PostgreSQL persistence | Accepted |
| ADR-015 | Separate durable jobs/events/outbox from Redis transport | Accepted |
| ADR-016 | Opaque application sessions and encrypted rotating GitHub user credentials | Accepted |
| ADR-022 | Authenticated typed initial execution across the separate sandbox boundary | Accepted |
| ADR-023 | Bounded verification/repair with durable lineage and ephemeral reconstruction | Accepted; real Docker gate blocked in Codex |

## ADR-001 — Modular monorepo with one explicit sandbox service boundary

**Status:** Accepted

**Date:** 2026-08-29

**Context:** The MVP needs a web UI, API, worker, shared contracts, and an isolated execution boundary, but the 15-day schedule cannot support unrelated microservices.

**Decision:** Use one repository and a modular application architecture. Web, API, worker, repository intelligence, agent runtime, provider, GitHub adapter, and observability remain explicit modules/deployable processes where required. The sandbox runner is a separate security and deployment boundary. PostgreSQL and Redis are managed dependencies, not application microservices.

**Alternatives:** Independent repositories/services; a single process containing API and long-running work.

**Consequences:** Shared contracts and coordinated vertical slices remain practical. Process boundaries are limited to workload or security needs. Long-running jobs cannot execute inside the API process.

**Risks:** Module boundaries may erode. Separate sandbox deployment still adds operational work.

**Revisit trigger:** Demonstrated independent scaling, ownership, security, or deployment requirements that a module/process cannot satisfy.

## ADR-002 — Next.js and TypeScript for the web application

**Status:** Accepted

**Date:** 2026-08-29

**Context:** The UI requires authenticated application routes, a dense workbench, state recovery, SSE consumption, and a credible production deployment path.

**Decision:** Use Next.js with React and TypeScript. The web application is a client of the versioned FastAPI contract; it does not become canonical run state or a second business-logic backend. Browser writes use HTTP and progress uses SSE.

**Alternatives:** React with Vite; a server-rendered Python UI.

**Consequences:** Strong TypeScript ergonomics, routing, rendering options, and deployment support. Shared generated/declared API types can reduce drift.

**Risks:** Next.js server/client boundaries and caching could obscure state unless explicitly controlled.

**Revisit trigger:** Bootstrap evidence shows Next.js materially blocks SSE, authentication, or deployment requirements.

## ADR-003 — Python, FastAPI, and Pydantic for the API

**Status:** Accepted

**Date:** 2026-08-29

**Context:** The product requires a typed API, AI/provider integration, validation, background Python work, and portfolio evidence aligned with the PRD.

**Decision:** Implement the API in Python using FastAPI and Pydantic-based request, response, event, and provider schemas. Business transitions live in application services, not route handlers.

**Alternatives:** TypeScript API; Django; Flask.

**Consequences:** Clear OpenAPI generation and shared Python worker domain code. The API remains independently deployable from the worker.

**Risks:** Async/sync library mixing and duplicated frontend types require deliberate boundaries.

**Revisit trigger:** A verified library or deployment blocker makes FastAPI incompatible with a required invariant.

## ADR-004 — PostgreSQL is canonical state with a transactional event outbox

**Status:** Accepted

**Date:** 2026-08-29

**Context:** Runs, attempts, approval, recovery, and GitHub writes require transactions, constraints, auditability, and refresh-safe state.

**Decision:** PostgreSQL owns all canonical durable state. State transitions and their user-facing event records/outbox entries commit in one transaction. Bounded plans, patches, diffs, and command excerpts may live in PostgreSQL for the MVP; oversized output is truncated with metadata. Object storage is deferred until measured artifact size or retention requires it.

**Alternatives:** Redis as state; event sourcing as the only state model; object storage from day one.

**Consequences:** Strong invariants and recovery queries. Events can be replayed from durable per-run sequence. Database size must be protected by explicit artifact limits and retention.

**Risks:** Large artifacts can bloat PostgreSQL. Outbox dispatch requires cleanup and monitoring.

**Revisit trigger:** Measured artifact volume, retention, or event throughput exceeds the bounded PostgreSQL design.

## ADR-005 — Redis and Dramatiq provide transient queue and coordination services

**Status:** Accepted

**Date:** 2026-08-29

**Context:** Long-running work must leave HTTP request lifetimes. The MVP needs retries and worker processes without Celery's wider operational surface.

**Decision:** Use Redis as the Dramatiq broker for asynchronous job delivery. Redis may also provide transient pub/sub notifications, short-lived locks, rate limiting, and justified caches. Job correctness, stage leases, idempotency, event replay, and AgentRun state remain in PostgreSQL. Redis loss may delay work but must not erase canonical state.

**Alternatives:** Celery, RQ, ARQ, database polling only.

**Consequences:** A focused Python worker model with middleware/retry support. Consumers must assume at-least-once delivery and reconcile against PostgreSQL.

**Risks:** Dramatiq is less ubiquitous than Celery; Redis durability must not be mistaken for domain durability.

**Revisit trigger:** Phase 2 proof shows missing scheduling, recovery, observability, or deployment behavior that cannot be added simply.

## ADR-006 — Server-Sent Events provide run progress

**Status:** Accepted

**Date:** 2026-08-29

**Context:** Runtime communication is predominantly server-to-browser: stages, tools, tests, repairs, and terminal excerpts. User actions can use authenticated HTTP.

**Decision:** Use authenticated SSE per run. Each event carries an immutable event ID and per-run sequence. Reconnect sends `Last-Event-ID`; the server replays available durable events. Any sequence gap, expired retention, or uncertain client state triggers a canonical REST refetch before resuming. Redis pub/sub may wake stream handlers but is not replay storage.

**Alternatives:** WebSockets; polling only.

**Consequences:** Smaller protocol and simpler reconnection for a one-way stream. Cancellation and approval remain normal HTTP operations.

**Risks:** Hosting proxies may buffer or time out streams; browser connection limits and authentication behavior need production testing.

**Revisit trigger:** Verified bidirectional low-latency requirements or hosting constraints make SSE inadequate.

## ADR-007 — GitHub App installations authorize repository access

**Status:** Accepted

**Date:** 2026-08-29

**Context:** The product needs least-privilege private-repository access, repository-scoped installation, short-lived tokens, revocation, and post-approval writes.

**Decision:** Use a GitHub App as the repository authorization boundary. Users complete GitHub user authorization for application identity/account linking; repository operations use short-lived installation access tokens minted server-side for an installation and never personal tokens. Store installation/repository identifiers and encrypted credential references, not installation tokens. Map every run to a user authorized for the installation.

**Alternatives:** Broad OAuth personal access tokens; GitHub App without user identity association.

**Consequences:** Repository access is installation-scoped, revocable, and compatible with future verified webhooks. Read and write permissions can be minimized.

**Risks:** Installation/user mapping and organization approval flows are more complex than a personal OAuth token.

**Revisit trigger:** GitHub permission documentation or Phase 3 integration proves a required operation cannot use installation tokens safely.

## ADR-008 — OpenAI is the default behind a typed provider boundary

**Status:** Accepted

**Date:** 2026-08-29

**Context:** The MVP needs structured plans, typed tool use, normalized failures, bounded retries, and telemetry without coupling domain state to one response shape.

**Decision:** OpenAI is the default provider. Trusted worker/server infrastructure calls a narrow provider interface using typed request/output schemas, structured outputs, tool schemas, normalized errors, model/token/latency/cost telemetry, and configured retry budgets. The model name is deployment configuration, not an architectural constant. Browser and arbitrary repository processes cannot call the provider or receive its credentials.

**Alternatives:** Direct OpenAI calls throughout the application; a multi-provider feature surface in the MVP.

**Consequences:** Tests can mock one controlled boundary and later providers can be added without changing AgentRun semantics. The MVP implements only the OpenAI adapter.

**Risks:** An abstraction can become lowest-common-denominator or premature if overdesigned.

**Revisit trigger:** A second provider is required by measured reliability/cost needs or OpenAI cannot satisfy a frozen requirement.

## ADR-009 — Deterministic repository intelligence; no vector database initially

**Status:** Accepted

**Date:** 2026-08-29

**Context:** Context selection needs explainability, bounded cost, path validity, and rapid implementation. No retrieval baseline proves embeddings are necessary.

**Decision:** Build deterministic indexing and ranking from ignore rules, file metadata, language/framework detection, manifests, test proximity, lexical issue terms, imports, lightweight symbols, and bounded neighborhood expansion. Persist selected files and relevance factors. Embeddings/vector infrastructure is deferred unless measured retrieval quality proves it necessary.

**Alternatives:** Send the whole repository; add a vector database immediately.

**Consequences:** Retrieval is testable and explainable with controlled fixtures. Semantic matching may be weaker for vocabulary mismatch.

**Risks:** Lexical and structural heuristics may miss non-obvious files.

**Revisit trigger:** Phase 4/9 fixture measurements repeatedly miss required context despite tuned deterministic retrieval.

## ADR-010 — Initial target profile is bounded Node.js TypeScript/JavaScript repositories

**Status:** Accepted

**Date:** 2026-08-29

**Context:** Universal language and monorepo support would dilute the 15-day golden path. A support profile is required before command discovery and sandbox policy can be credible.

**Decision:** The first release supports small-to-medium, single-root, single-package Node.js repositories whose dominant source is TypeScript or JavaScript, with `package.json`, an npm or pnpm lockfile, and explicit repository scripts for applicable test/lint/build verification. Monorepos, Yarn, native toolchains, services required for integration tests, Git LFS-heavy repositories, submodules, and generated/vendor/binary-heavy repositories are unsupported unless later evidence expands the profile. Repository/file/context/output/resource limits are configurable; numeric defaults require Phase 4/6 measurement and Phase 9 thresholds.

**Alternatives:** Python plus Node support; universal best-effort support; one hard-coded fixture only.

**Consequences:** Detection, dependency, and verification policy can be concrete. Unsupported repositories fail early and honestly. Python target repositories are deferred, even though the product backend uses Python.

**Risks:** The profile is narrower than some users expect and npm package scripts remain hostile execution.

**Revisit trigger:** The Node golden path is stable and measurements justify another ecosystem without weakening gates.

## ADR-011 — Arbitrary code runs only in dedicated isolated runner infrastructure

**Status:** Accepted

**Date:** 2026-08-29

**Context:** Repository checkout, dependency scripts, builds, and tests are hostile execution. API/worker hosts contain high-value credentials and cannot be the execution environment.

**Decision:** Use a separately deployed runner control boundary that provisions one ephemeral workspace per run/attempt from the immutable base SHA. The execution runtime must provide a hardened container sandbox or microVM-level boundary, no server secrets, deny-by-default network, read-only base plus bounded writable workspace, CPU/memory/process/time/output/storage limits, cancellation, and cleanup. The specific runtime/provider is deferred to a Phase 6 security/deployment spike; ordinary shared-process execution and Docker alone are not accepted as the security claim.

**Alternatives:** Execute on worker host; ordinary Docker on the API host; serverless function execution.

**Consequences:** API/worker and sandbox can use deployment infrastructure appropriate to their different risk and duration. Runner invocation uses narrow opaque job inputs and returns bounded artifacts.

**Risks:** Isolation quality depends on the selected runtime, kernel boundary, network controls, and cleanup; residual escape and supply-chain risk remains.

**Revisit trigger:** Phase 6 threat testing or hosting constraints show the chosen runtime cannot enforce the required controls.

## ADR-012 — Exact-artifact approval and idempotent GitHub writes

**Status:** Accepted

**Date:** 2026-08-29

**Context:** The product promise requires human control and exactly one pull request despite retries, stale source, or lost responses.

**Decision:** Freeze a final artifact with a canonical digest over run ID, repository ID, base SHA, normalized patch/diff, and associated verification identity. Approval records that digest and expected run version. Before writes, recheck authorization and base-branch head; divergence blocks the write and invalidates approval. Use deterministic branch identity, database uniqueness, request idempotency keys, and GitHub reconciliation by head branch/run marker so an ambiguous retry returns the existing commit/PR. No content changes are permitted after approval and no auto-merge exists.

**Alternatives:** Approval by run only; random branches per retry; automatic rebase; automatic merge.

**Consequences:** Writes are auditable and retries converge. Stale bases require a controlled re-analysis/reverification/reapproval path.

**Risks:** Canonicalization errors could produce mismatched digests; partial GitHub writes require careful reconciliation.

**Revisit trigger:** Phase 7 integration proves a different GitHub transaction/reconciliation strategy is required while preserving exact-artifact approval.

## ADR-013 — npm workspaces and uv provide reproducible repository tooling

**Status:** Accepted

**Date:** 2026-08-29

**Context:** The Phase 1 modular monorepo needs a minimal, reproducible command surface for a Next.js web package and a Python FastAPI package. The repository must work on the verified Windows development host without depending on an ambient Python installation or introducing an elaborate task runner.

**Decision:** Use npm workspaces at the repository root for JavaScript/TypeScript dependencies and commit `package-lock.json`. Use uv for the API's Python 3.13 environment and commit `apps/api/uv.lock`. A small Node helper directs uv's managed Python and cache to ignored workspace paths and exposes root npm scripts; `npm run verify` is the single Phase 1 quality gate.

**Alternatives:** pnpm workspaces; Poetry; pip plus manually pinned requirements; a Makefile-only command surface; containers for all local development.

**Consequences:** Fresh installs are lockfile-driven, the two ecosystem boundaries remain explicit, and no global Python is required. Contributors need Node/npm and uv. Dependency updates must deliberately refresh the applicable lockfile.

**Risks:** Two package managers increase command-surface documentation, and local managed Python consumes ignored workspace storage. npm and uv behavior still depends on their installed tool versions.

**Revisit trigger:** Phase 2 bootstrap evidence shows either manager prevents deterministic CI/deployment, supported-host development, or safe dependency maintenance.

## ADR-014 — SQLAlchemy async and Alembic own PostgreSQL persistence

**Status:** Accepted

**Date:** 2026-08-29

**Context:** Prompt 2.1 must turn PostgreSQL's canonical-state decision into a typed, migration-backed
foundation without implementing the queue, AgentRun lifecycle, or future entities. The FastAPI
process benefits from non-blocking bounded database checks, one ORM model source, deterministic
schema history, and a real clean-database gate.

**Decision:** Use SQLAlchemy 2 typed declarative models and async sessions with asyncpg as the only
PostgreSQL driver. Use Alembic inside `apps/api` for append-only shared migrations. A scoped session
rolls back on exception and closes without auto-commit; application route/service transaction code
must explicitly commit. Normal verification excludes database mutation, while the explicit
`verify:db` gate requires an acknowledged disposable PostgreSQL database and exercises
upgrade/downgrade/schema drift.

**Alternatives:** Synchronous SQLAlchemy with psycopg; SQLModel; direct asyncpg queries and manual
DDL; Django ORM; SQLite-backed tests.

**Consequences:** API and future worker code can share typed mappings and transaction conventions;
readiness does not block the event loop; migrations and models are checked against real PostgreSQL.
The code must preserve async boundaries and contributors need a disposable PostgreSQL database for
the full DB gate.

**Risks:** Async SQLAlchemy adds lifecycle complexity; hand-authored migrations may drift; a single
local database test can miss production-provider behavior. The schema-drift check, explicit session
ownership, and later deployed migration tests mitigate these risks.

**Revisit trigger:** Measured async/pool behavior, deployment constraints, or worker integration
demonstrates that psycopg or a different migration approach materially improves correctness while
preserving one PostgreSQL source of truth.

## ADR-015 — Separate durable jobs/events/outbox from Redis transport

**Status:** Accepted

**Date:** 2026-08-29

**Context:** ADR-004 through ADR-006 freeze PostgreSQL canonical state, Redis/Dramatiq transport,
and SSE. Prompt 2.2 must make duplicate delivery and lost Redis notifications recoverable without
turning Redis or a browser connection into a second source of truth.

**Decision:** Persist one `run_jobs` row per `(run_id, stage, attempt)`, ordered `run_events`, and a
one-to-one `event_outbox`. A legal compare-and-set transition, event sequence increment, event,
outbox, and job completion commit atomically. The publisher sends only an opaque event-ID wakeup to
a namespaced Redis channel, then marks the outbox published. SSE subscribes before replay, reads
full events from PostgreSQL, and treats notification duplicates/loss as harmless. The sole Phase
2.2 synthetic trigger and SSE surface are local/test-only until product authentication exists.

**Alternatives:** Store replay history in Redis; publish full event payloads from the transaction;
use one combined event/outbox row; expose the diagnostic route in production.

**Consequences:** Redis loss delays wakeups/work but cannot erase run history. Ambiguous publisher
crashes may duplicate wakeups, so clients and handlers deduplicate by durable ID/sequence. The
extra tables and publisher reconciliation add modest transactional complexity.

**Risks:** A future publisher fleet needs bounded claiming/backoff to avoid excess duplicate
notifications; event retention must keep cursor behavior explicit; product SSE still requires
Phase 3 authorization.

**Revisit trigger:** Measured throughput requires publisher claiming/partitioning, or authenticated
product integration proves the guarded SSE topology must change while preserving PostgreSQL replay.

## ADR-016 — Opaque application sessions and encrypted rotating GitHub user credentials

**Status:** Accepted

**Date:** 2026-08-30

**Context:** ADR-007 requires GitHub user identity plus installation-scoped repository authority.
Prompt 3.1 must revalidate the current user's installation access and support expiring GitHub App
user tokens without sending provider credentials to the browser or persisting them in plaintext.

**Decision:** Use the GitHub App web application flow with authenticated-encrypted expiring state
and S256 PKCE.
Persist an opaque application session as a SHA-256 token hash. Persist GitHub user access and
optional refresh tokens only as Fernet ciphertext under an independent deployment key, with expiry
and revocation metadata. Rotate an expiring access/refresh pair under a locked credential row.
Before every repository page, refresh live user-installation mappings and call GitHub's
`/user/installations/{installation_id}/repositories` endpoint so the provider enforces both user
and installation scope. Signed pagination cursors bind navigation to the internal user but never
authorize access.

**Alternatives:** Store a broad OAuth/PAT in the browser; persist plaintext user tokens; use only
cached installation membership; discard the user token after callback and trust a durable mapping;
mint installation tokens and expose repositories without checking current user access.

**Consequences:** The browser holds only an opaque `HttpOnly` application session. Revocation,
membership loss, token expiry, and repository scope are checked on the read path. PostgreSQL and
the token-encryption key become required authentication dependencies. Existing Phase 2 diagnostic
repository rows retain a nullable installation FK, while product-listed repositories always have
one.

**Risks:** A compromised application process or encryption key can decrypt durable user tokens;
Fernet key rotation currently requires an operator migration strategy; live GitHub revalidation
adds latency and provider-rate usage; the provider may change token/endpoint behavior.

**Revisit trigger:** Deployment requires multi-key rotation, GitHub changes the user-token or
installation intersection contract, or measured latency/rate limits require a bounded
authorization cache that preserves prompt revocation semantics.

## ADR-017 — Persist bounded deterministic analysis artifacts with leased versioned jobs

**Status:** Accepted

**Date:** 2026-09-01

**Context:** Prompts 4.1 and 4.2 freeze deterministic exact-SHA index and issue-context contracts.
Prompt 4.3 must integrate them into the durable product workflow under at-least-once Dramatiq
delivery, preserve refresh/reconnect reconstruction, and prevent duplicate or stale workers from
overwriting canonical state. The artifacts are explicitly bounded and are currently consumed as a
whole rather than queried across runs by individual file.

**Decision:** Atomically create an idempotent product `agent_run`, immutable run-local issue
snapshot, one versioned `repository_analysis`, first logical job, and durable queued events from a
server-owned Phase 3 preparation. Store the complete bounded `repository-index-v1` and
`issue-context-v1` artifacts as validated JSONB with semantic digests. A worker claims a timed
lease against the expected analysis version, checkpoints index before context, and commits every
version change with its durable event/outbox record. Product reads and SSE require the owning
session plus current repository authorization; Redis remains wakeup/transport only. Analysis
readiness does not transition into Phase 5 planning.

**Alternatives:** Normalize every indexed/context item immediately; keep artifacts only in Redis
or worker memory; perform analysis synchronously in the HTTP request; let duplicate workers use
last-write-wins; transition directly to planning when context completes.

**Consequences:** Refresh and reconnect reconstruct exact bounded analysis from PostgreSQL, index
and context provenance stay atomic, duplicate delivery reconciles safely, and the frozen pure
engines remain independently testable. JSONB avoids premature query schema while requiring the
application to validate whole artifacts and enforce explicit size budgets.

**Risks:** Large supported repositories may eventually make JSON updates or retention expensive;
lease expiry requires careful stale-result rejection; live authorization checks add GitHub latency
and rate use; a crashed enqueue after commit relies on explicit retry/reconciliation rather than a
fully automated dispatcher.

**Revisit trigger:** Measured artifact size/query/retention needs justify normalized child tables
or object storage, worker throughput requires a dedicated job dispatcher/heartbeat strategy, or
Phase 5 needs a new checkpoint while preserving exact artifact digest binding.

## ADR-018 — Generation-bound durable orchestration with single-owner retries

**Status:** Accepted

**Date:** 2026-09-01

**Context:** Prompt 5.2 must advance a completed exact-SHA analysis into the canonical AgentRun
state machine under at-least-once delivery. It must survive Redis loss and worker restart, reject
duplicate/stale/late results, retain bounded retry history, cancel durably, and avoid pretending
that Prompt 5.3's planner or application tools exist.

**Decision:** Add a non-negative orchestration generation to each run and queue job, and persist
one `orchestration_checkpoints` row per `(run_id, stage, generation, attempt)`. A planning payload
contains only opaque IDs, generation, attempt, expected run version, and bounded correlation.
Completion requires the same run/job/checkpoint binding, current generation/version, and lease
owner. The orchestrator alone classifies failure and creates the next durable attempt up to the
configured maximum; both the OpenAI SDK and Dramatiq actor perform zero hidden retries. Recovery
reclaims only an expired lease or redispatches pending durable work through an authenticated,
authorized, version-guarded resume operation. Cancellation advances generation/version before
late work can commit. With no registered planner, production records
`WAITING_CAPABILITY`/`PLANNER_CAPABILITY_PENDING` and remains in `PLANNING`.

**Alternatives:** Treat Redis/Dramatiq state as the checkpoint; reuse one mutable checkpoint across
attempts; identify work only by stage/attempt; delegate retry to the SDK or queue; automatically
advance through fabricated planning/tool results; introduce a new orchestration service before a
measured process boundary requires it.

**Consequences:** PostgreSQL can reconstruct every attempt, duplicate delivery becomes a no-op,
retry/cancel/recovery invalidates older workers, and unavailable capabilities are visible rather
than simulated. The schema adds one table, two generation columns, and a changed run-job uniqueness
constraint. Queue dispatch remains an after-commit wakeup and can be repeated safely.

**Risks:** Lost post-commit dispatch or an expired lease currently requires explicit resume because
there is no periodic scanner; immediate bounded retries may create a short provider burst; clock
skew affects lease-expiry timing; the canonical aggregate exposes only the latest checkpoint even
though full history remains in PostgreSQL; Prompt 5.3 must bind any plan/provider artifact without
weakening the existing generation/version/lease guard.

**Revisit trigger:** Prompt 5.3 introduces plan/provider artifacts, measured provider behavior
requires persisted backoff/`Retry-After`, or operational evidence justifies an automatic durable
dispatcher/expired-lease scanner.

## ADR-019 — Exact-SHA read-only planning with atomic unapplied proposal acceptance

**Status:** Accepted

**Date:** 2026-09-01

**Context:** Prompt 5.3 must turn the canonical Phase 4 evidence into a useful real-path plan while
preserving ADR-018 stale-worker safety. Model output and repository content are untrusted; no
sandbox or implementation authority exists yet. Tool/provider activity must be reconstructable,
and crash recovery must not collide with evidence from an earlier delivery of the same attempt.

**Decision:** Register a production planner that uses the frozen provider-neutral function-call
boundary and exactly five strict read-only/proposal tools. Bind all reads and accepted output to
the persisted repository index, context digest, and captured base SHA. Existing paths must be
indexed; new paths must be explicit and policy-safe; modify/delete requires exact blob identity and
a successful current-execution read. Use a finite round/call/read/proposal budget. Persist
delivery-scoped tool audit and provider telemetry using the checkpoint plus lease-derived execution
ID. Represent the proposed change as typed full-file `ADD|MODIFY|DELETE` operations, but never
apply it. Insert the trusted identity-wrapped, canonical-digested artifact only inside the
ADR-018-guarded completion transaction. Mark `PLAN_READY` and remain in `PLANNING`.

**Alternatives:** Let the model name arbitrary filesystem tools; clone/apply changes on the worker;
accept paths absent from the index implicitly; store raw prompt/source/result bodies in audit rows;
persist a candidate before stale-work validation; advance to `IMPLEMENTING`; use a stateful
provider conversation or embeddings/vector infrastructure.

**Consequences:** Controlled issues can produce durable auditable plans grounded in exact
repository evidence without granting execution authority. Hallucinated or unsafe paths fail or may
be corrected only within hard bounds. Migration 0007 adds plan, tool, and model-call tables and an
authenticated plan resource. Full-file proposal JSON can be materially larger than a diff, but it
is bounded and deterministic for the current no-checkout stage.

**Risks:** GitHub blob reads and provider calls remain external and can consume most of the stage
timeout; cancellation rejects late acceptance but does not yet interrupt active transports;
lightweight reference metadata can miss compiler-resolved relationships; proposal bodies reside in
the accepted artifact JSON; optional operator pricing can be stale; deterministic tests do not
prove live-model planning quality.

**Revisit trigger:** Prompt 5.4 needs a different projection, Phase 6 introduces the isolated
checkout/apply boundary, measured artifact size requires normalized/object storage, live evaluation
shows tool-loop or context deficiencies, or active provider cancellation becomes operationally
necessary.

## ADR-020 — Bounded canonical planning-workspace projection

**Status:** Accepted

**Date:** 2026-09-03

**Context:** Prompt 5.4 must show planning in progress, retries, failures, cancellation, safe tool
and provider activity, and an accepted plan after refresh. The accepted-only plan resource cannot
represent pre-artifact activity, and SSE replay is a projection rather than aggregate truth. A
second browser-owned run store or client-manufactured tool timeline would violate the durable-state
contract.

**Decision:** Add one authenticated, run-owner and current-repository-authorized
`GET /runs/{run_id}/planning-workspace` read projection. Reconstruct it from the canonical run,
bounded planning checkpoint history, optional accepted artifact, latest bounded tool/model audit
across retained attempts, and bounded ordered durable run events. Mark history truncation
explicitly. Keep repository source, prompts, raw provider objects, credentials, headers, and full
replacement content out of the activity projection and UI. Continue using SSE only to trigger
canonical refetch; `plan.ready` remains a deduplicated event and does not transition the run out of
`PLANNING`.

**Alternatives:** Poll the accepted-only plan endpoint; synthesize progress in the browser; treat
SSE history as the run database; add a second websocket/event system; expose raw provider or tool
records; introduce new denormalized tables solely for the UI.

**Consequences:** Refresh and reconnect can truthfully rebuild the workspace before or after plan
acceptance, retries retain observable durable evidence, and transport failure cannot masquerade as
run failure. The projection uses bounded multi-table reads and intentionally shows safe summaries
rather than repository content or full proposed bodies. No migration or new state owner is added.

**Risks:** Very long histories are truncated to the newest bounded records and identified as such;
timeline merging depends on stable durable IDs/timestamps; authorization revalidation adds a live
GitHub read; a local browser without an authenticated GitHub session cannot interactively reach a
real plan even though deterministic component and integration gates cover that state.

**Revisit trigger:** Measured query cost requires a server-maintained read model, Phase 6 adds
execution artifacts that need a broader workspace projection, or retention/product research
changes the safe-summary and pagination requirements.

## ADR-021 — Hardened OCI sandbox behind a separate fail-closed control boundary

**Status:** Accepted; Prompt 6.1 local runtime gate passed

**Date:** 2026-09-03

**Context:** ADR-011 requires dedicated hardened or microVM-level isolation but intentionally
defers the specific runtime to Phase 6. Prompt 6.1 needs a reproducible local/deployment control
surface, exact prepared-SHA workspace identity, resource enforcement, cancellation/cleanup, and a
real integration gate. The trusted API/worker may not execute repository code or inherit its
secrets into the execution environment. At initial implementation time, the active Codex shell
had no Docker/OCI CLI, so production-strength runtime behavior could not yet be observed there.

**Decision:** Implement the control backend in `services/sandbox` against a Docker-compatible OCI
engine on dedicated execution infrastructure. Require a pinned image digest and an explicitly
configured gVisor `runsc` or Kata runtime in production; ordinary `runc` is permitted only behind
an explicit local/test flag that production rejects. Docker is the control API, not the complete
security claim—the dedicated host/runtime plus read-only root, non-root user, zero capabilities,
no-new-privileges, no mounts/socket, `network=none`, bounded tmpfs workspaces, CPU/memory/PID/time/
output limits, and forced cleanup form the boundary. Accept only a digest-verified, sanitized tar
stream from the trusted exact-SHA source acquisition path. Expose lifecycle and a fixed internal
probe through `SandboxRunner`; expose no arbitrary shell or engine arguments. Fail closed when the
engine, runtime, image, identity, or policy is unavailable or mismatched.

**Alternatives:** Run commands on the worker host; ordinary Docker on a trusted application host;
make Redis or container labels canonical; mount a host checkout or Docker socket; enable network
for package installation now; select Firecracker directly without an available control plane;
defer all sandbox code until infrastructure exists.

**Consequences:** The worker runtime does not import engine internals, no host fallback exists,
repository source and writable state are isolated per session, and production cannot silently use
the default OCI runtime. Deterministic policy/security tests run without starting repository code;
the separately guarded backend test requires explicit infrastructure and acknowledgement. No
database schema is added before a product implementation attempt exists.

**Risks:** gVisor/Kata availability and behavior vary by host; OCI/kernel/runtime vulnerabilities
and side channels remain; tmpfs capacity counts toward host/container memory; the Python-based
probe image needs supply-chain pinning; Docker CLI error classification depends on its stable
contract. Most importantly, real creation/network/limit/descendant-cleanup behavior remains
unverified until `verify:sandbox` runs on suitable hardened infrastructure.

**Revisit trigger:** The guarded integration test or Phase 9 abuse suite shows a boundary failure;
deployment cannot provide the selected hardened runtime; a microVM control plane becomes the
measured safer supported option; or Prompt 6.2 requires a narrow authenticated remote-control
transport between worker and the separately deployed runner service.

**Verification update (2026-09-03):** Docker Desktop 29.7.2 was subsequently proven healthy on the
operator host, and the guarded local-only `runc` suite reached `DockerCliEngine`. It exposed a
case-sensitive missing-object diagnostic classifier, which has been repaired with deterministic
coverage. A subsequent actual-host run exposed daemon-side `docker cp` incompatibility with the
required read-only rootfs; bootstrap now uses bounded stdin and a fixed image-owned helper without
weakening isolation. The current Codex shell still cannot resolve the Docker CLI, so the required
post-bootstrap-fix actual-host rerun remains pending and this ADR's production isolation claim
remains unverified.

**Closure verification update (2026-09-03):** The operator rebuilt the corrected immutable local
image and ran `npm run verify:sandbox` from the Docker Desktop host. It passed `2 passed` under the
explicit local/test-only `runc` exception. This closes Prompt 6.1 but does not establish a
production `runc` isolation claim; production continues to require a pinned image plus configured
`runsc` or Kata runtime.

## ADR-022 — Authenticated typed initial execution across the separate sandbox boundary

**Status:** Accepted; guarded Prompt 6.2 runtime verification pending

**Date:** 2026-09-03

**Context:** Prompt 6.2 must consume the accepted Prompt 5.3 proposal and run only discovered
install/build/lint/test commands without importing OCI control into the trusted worker, exposing a
shell, making a container authoritative, or adding Phase 6 repair behavior.

**Decision:** Persist an implementation attempt before queue dispatch and bind it to the run,
repository, preparation, accepted planning artifact/proposal digest, base SHA, generation/version,
checkpoint and sandbox session. The worker communicates with the separately deployed sandbox
controller over a server-only bearer-authenticated typed HTTP contract. Inside the owned container,
a fixed image helper prevalidates and applies the full-file proposal. Another fixed helper selects
only root single-package npm/pnpm commands from a matching declaration/lockfile. Execute exact argv
without a shell, require explicit elevated capability for install, retain network-none, stream real
bounded stdout/stderr, and persist command/chunk/outbox evidence behind the active lease fence.
Complete only an `IMPLEMENTING` checkpoint; do not enter `VERIFYING`.

**Alternatives:** Import Docker control into the worker; execute repository commands on the worker
host; accept model/free-form shell commands; infer commands from filenames or README text; permit
network by default; make container state or Redis canonical; combine initial execution with the
repair loop.

**Consequences:** Prompt 6.2 has a narrow auditable supported profile, durable retry/cancellation
identity, exact command evidence, and no host fallback. The immutable runner image must contain
Python, Node, npm, and pnpm. A dependency-free fixture proves the default network-none install path.

**Risks:** A bearer-authenticated controller requires private transport and token rotation at
deployment; package scripts remain hostile within the sandbox; network-none excludes ordinary
dependency downloads; output can contain hostile terminal text; gVisor/Kata behavior remains a
production deployment requirement; Prompt 6.2 cannot close until its rebuilt image passes the
guarded real integration.

**Revisit trigger:** Deployment needs mutually authenticated transport, the supported profile adds
package managers/workspaces, measured dependency strategy requires a controlled network/cache
design, or the guarded/Phase 9 abuse suites expose an execution-boundary defect.

**Closure verification update (2026-09-04):** The operator rebuilt the immutable Prompt 6.2 image
containing Python, Node, npm, and pnpm, then ran `npm run verify:sandbox` with `SANDBOX_ENV=local`,
`SANDBOX_OCI_RUNTIME=runc`, `SANDBOX_ALLOW_UNHARDENED_LOCAL_RUNTIME=1`, and
`ALLOW_SANDBOX_INTEGRATION_TESTS=1`. Result: `3 passed, 71 deselected, 1 PytestCacheWarning`.
The warning was only pytest cache write permission under the local OneDrive path and did not
affect execution or test results. This update resolves the pending local verification recorded
above without rewriting the ADR's history. Focused tests (`51 passed`), deterministic sandbox
tests (`71 passed, 3 guarded deselected`), normal verification, database, and async gates already
pass and were not rerun for this documentation-only closure. Prompt 6.2 is PASS / COMPLETE /
FROZEN; Prompt 6.1 remains COMPLETE / FROZEN; Phase 6 remains IN PROGRESS. Prompt 6.3 is ready but
has not begun and requires separate authorization. These are LOCAL runc results only; production
immutable-image + runsc/Kata verification remains an unverified deployment/runtime requirement,
not a Prompt 6.2 blocker. No production-hardened runc claim is made.

## ADR-023 — Bounded verification/repair with durable lineage and ephemeral reconstruction

**Status:** Accepted; Prompt 6.3 real guarded repair integration blocked in Codex.

**Date:** 2026-09-04

**Context:** Prompt 6.3 must verify and repair accepted implementations while preserving ADR-022's
ephemeral cleanup, typed commands, PostgreSQL authority and frozen initial execution boundary.
This extends ADR-022's prompt-specific `IMPLEMENTING` stop; it does not change that prompt's evidence.

**Decision:** Reconstruct each stage from exact captured source, original accepted proposal and
completed repair artifacts in fresh isolated sessions. Persist separate verification/diagnosis
deliveries and immutable parent/digest lineage. Permit only exact discovered check targeting;
require the complete original discovered build/lint/test command set before PASS. Use the existing
structured provider boundary, current-read/blob-validated proposals, confidence threshold 0.7,
maximum three repairs and repeated-failure termination, separately from bounded infrastructure/
provider retries. Only `PREPARING_REVIEW` handoff is implemented. See [VERIFICATION.md](VERIFICATION.md).

**Alternatives:** Retaining a mutable container as canonical history; restoring new repository
HEAD; model-generated shell/target arguments; whole-repository diagnosis dumps; or conflating
transport retries and repair counts were rejected because they break existing boundaries.

**Consequences:** Cleanup remains mandatory, source lineage is reconstructable and command/output
evidence belongs to exact durable attempts. Generated output/dependency trees remain ephemeral.
Manifest source mutations during tests and oversized/unselected repair targets stop safely.
The image-owned workspace reader requires an operator image rebuild, but no dependency additions.

**Risks:** Repeated installation/reconstruction costs, heuristic fingerprint/classification limits,
and coverage limits of the supported repository's own checks. Script/command identity is not proof
of assertion quality. Docker tests use a scripted provider and separate in-memory evidence sink;
PostgreSQL durability is proved separately. No live paid OpenAI or production-hardened runc claim.

**Revisit trigger:** Measured supported-fixture failures require broader bounded reads/target
selection; Phase 7 needs final immutable artifact generation; or production runsc/Kata deployment
reveals a concrete runtime constraint. Do not expand scope merely to clear a blocked gate.

**Closure verification update (2026-09-04):** The prior Codex Docker blocker recorded by ADR-023
and its index entry is resolved. The operator built `issue-to-pr-sandbox:prompt63`; immutable runner
ID `sha256:ca7ce48162caa34b302fcd2e46f089dfaa1e216db82aeba48755622f53ced79e` used toolchain tag
`issue-to-pr-sandbox-toolchain:prompt62`, resolved base digest
`sha256:eec6077f129d17e14245fe8520aec43725adc0dfc761fc4906114b9979bf022a`. Guarded LOCAL runc
`npm run verify:sandbox` passed `5 passed, 79 deselected, 1 warning in 137.85s (0:02:17)`, covering
all three frozen regressions plus repairable pass and bounded-unfixable stop. The OneDrive cache
warning did not affect correctness. The scripted provider is TEST PROVIDER evidence. An earlier
raw local image ID in Dockerfile `FROM` was treated as a pull reference; using the existing local
tag resolved correctly. That is an operator/documentation nuance, not an engineering defect.
Prompt 6.3 is PASS / COMPLETE / FROZEN. Production hardened runtime evidence is NOT VERIFIED and
still requires immutable-image + runsc/supported Kata. Live OpenAI E2E remains BLOCKED by
`PROVIDER_RATE_LIMITED` / API billing. Phase 6 remains IN PROGRESS; Prompt 6.4 — Terminal /
Execution UX + Phase 6 Audit — is READY / NOT STARTED and requires separate authorization.

## ADR-024 — Bounded execution observation and sanitized output ingestion

**Status:** Accepted; Prompt 6.4 final runtime gate pending.

**Date:** 2026-09-04

**Context:** Prompt 6.4 must make existing implementation/verification/repair evidence observable
without a browser-owned state store or shell. Audit found raw decoded output persisted/projected
without redaction, and SSE queried an entire execution-output backlog.

**Decision:** Add an owner/current-repository-authorized read-only execution workspace over existing
tables. Use bounded coherent aggregate reads, fixed-argv validation, safe structured diagnosis,
explicit output/attempt omissions and version/sequence-guarded snapshot replacement. SSE triggers
refetch only and replays in 200-event batches. Sanitize output before insert/outbox and diagnostic
excerpts before persistence; re-sanitize legacy projections. Withhold partial/continued streaming
lines to avoid cross-chunk credential leakage without plaintext buffering. Keep raw counts and
content-bound internal chunk identities for idempotent replay. Do not rewrite prior stored history.

**Alternatives:** Browser-only redaction, raw SSE terminal replay, a second denormalized store,
interactive shell, or unbounded log export were rejected. Buffering unfinished plaintext lines
would add state/recovery complexity; conservative explicit omission is chosen for this slice.

**Consequences:** Refresh reconstructs durable attempts and repair lineage; output may omit benign
assignments/fragments and is explicitly labeled. No schema, runner image, command authority or
state graph changes. A fresh guarded Docker regression is required after the execution-evidence
repair; older runtime evidence remains historical only for this gate.

**Risks:** Secret detection is imperfect for arbitrary encoded/unknown content. Legacy stored text
is not retroactively erased. Live authorization and bounded multi-table queries add read cost;
production runtime and live-provider evidence remain separate deployment/release obligations.

**Revisit trigger:** Measured diagnostic loss warrants a separately designed bounded streaming
redactor, query/retention cost warrants pagination, or later security tests discover a bypass.
Details and exact evidence: [PHASE_6_AUDIT.md](PHASE_6_AUDIT.md).

**ADR-024 closure verification update (2026-09-04):** The final runtime gate described above is
RESOLVED / PASS. The operator's full post-repair `npm run verify:sandbox` rerun passed
`5 passed, 79 deselected, 1 warning in 165.87s` with immutable image
`sha256:ca7ce48162caa34b302fcd2e46f089dfaa1e216db82aeba48755622f53ced79e`, `SANDBOX_ENV=local`,
`SANDBOX_OCI_RUNTIME=runc`, `SANDBOX_ALLOW_UNHARDENED_LOCAL_RUNTIME=1` and
`ALLOW_SANDBOX_INTEGRATION_TESTS=1`. The earlier transient `SANDBOX_UNAVAILABLE` was resolved
when Docker became healthy; the isolated failing scenario and then the full suite passed. It is
not another engineering defect. The OneDrive pytest cache warning did not affect correctness.
Recorded post-repair hashes and session history confirm no subsequent relevant engineering change;
closure changed documentation only. Prompts 6.1–6.4 and the whole-phase audit are PASS / FROZEN;
the Phase 1–6 contract checkpoint remains PASS. Phase 6 is COMPLETE / AUDITED / FROZEN, and Phase 7
is ready but NOT STARTED and requires separate authorization. Production runsc/Kata remains
NOT VERIFIED; live OpenAI E2E remains BLOCKED by `PROVIDER_RATE_LIMITED` / API billing. This
append-only update supersedes prior pending/handoff status, not the historical audit record.

## ADR-025 — Exact verified reconstruction and immutable human decisions

**Status:** Accepted for the user-authorized Prompt 7.1 scope.

**Date:** 2026-09-04

**Context:** Phase 6 persists immutable accepted proposals/repairs, exact-base archive identity,
command results and the final verified workspace digest, then destroys ephemeral execution
sessions. Prompt 7.1 must freeze review and human decisions without adding a GitHub write path
or rerunning repository commands. The canonical prompt split defers revisions and finalization.

**Decision:** Reconstruct accepted source changes deterministically in memory from exact-base
reads and the accepted lineage; require the same source/archive and verified manifest digests.
Use the existing generation/version/lease worker and outbox for freeze into `WAITING_APPROVAL`.
Persist one immutable version-1 artifact and one final `APPROVE|REJECT` decision per run/artifact
in PostgreSQL using migration 0010, foreign keys, constraints and update/delete rejection
triggers. Decisions lock the aggregate and bind actor, expected version, artifact/digest and
durable idempotency fingerprint. Approval stays in `WAITING_APPROVAL`; rejection is `REJECTED`.
Use the planned `/review-artifact` read route and `/decisions` routes. Existing run version/state
events signal canonical refetch, including equal-state approval version updates. No new event
family, queue, provider, sandbox operation or GitHub write permission is required.

**Alternatives:** Keeping a live mutable sandbox until approval would weaken immutable artifact
ownership and recovery. Regenerating patches with a model or rerunning tests during review would
create new work instead of consuming the verified handoff. Browser-only decisions and mutable
approval flags cannot satisfy durable exact-artifact approval. Implementing revision or PR
finalization now would cross the canonical prompt boundary.

**Consequences:** Review is reproducible and refresh-safe; duplicate worker/request delivery
reconciles against durable identity. Approval never starts PR work. Cancellation makes recorded
decisions historical through canonical run state/generation. Source/diff are exact bounded inert
text, with unsafe/oversized/detected-secret content failing closed rather than being silently
redacted before approval. Existing execution read projections extend to review states; no
execution policy or state graph is redesigned.

**Risks:** Source reads may fail or be rate-limited; existing bounded retries and explicit recovery
remain necessary. Secret detection is conservative and incomplete. The artifact covers accepted
changes and the frozen verification manifest, not arbitrary generated untracked outputs or a
stronger filesystem/mode attestation. Single-artifact/single-decision constraints deliberately
exclude revisions; immutable-row retention/deletion and future invalidation metadata need
explicit designs. Local tests do not establish live OpenAI or production hardened runtime success.

**Revisit trigger:** A separately authorized revision/invalidation/retention capability requires
an additive schema change, or measured reconstruction/support limits require revisiting the
bounded artifact profile. Prompt 7.2 must independently enforce live authorization/base-SHA
revalidation and approved-write eligibility. Detailed implementation/evidence: [REVIEW.md](REVIEW.md).

## ADR-026 — Approved GitHub publication with durable external-step reconciliation

**Status:** Accepted for user-authorized Prompt 7.2.

**Date:** 2026-09-04.

**Context:** Frozen review decisions are immutable and leave the run in WAITING_APPROVAL.
GitHub writes cannot participate in the PostgreSQL transaction, and PR creation has no
application-supplied idempotency key. Cancellation and lost responses must preserve external truth.

**Decision:** Reuse GitHub App user authorization, requiring Contents write and Pull requests
write only for approved publication. Operator activation remains separate and unverified. One
`pull_request_records` row owns immutable branch/approval/version identity, durable intent,
confirmed progress and external IDs. Existing jobs/leases own bounded retries and resume.
Each external step persists intent, then checks authorization/base/lease/approval while locking
the aggregate across the bounded atomic call. Create the branch at the captured base, build the
approved tree/commit with fixed metadata, publish through non-force ref update and reconcile one
PR. No local shell, sandbox operation or installation-token minting is added. Migration 0011
protects targets and confirmed IDs. Ambiguous PR creation uses bounded read-only reconciliation;
absence after a lost response never authorizes another create. Conditional PR_CREATING→CANCELLED
is allowed only between known steps; uncertain calls and recorded PR success reject cancellation.

**Alternatives:** Blind retries/random branches risk duplicates. A transaction around the whole
workflow loses durable intermediate intent. Local Git checkout/token transport adds unnecessary
execution and credential boundaries. Broader installation tokens are unnecessary for this path.

**Consequences:** Approval/base/repository decisions stay deterministic; API only enqueues and
SSE only signals canonical refetch. Unresolved outcomes or conflicting remote edits may require
operator investigation. Partial confirmed results survive; no general cleanup tooling is added.

**Risks:** GitHub cannot atomically compare the base with this entire sequence; a concurrent base
move after a check remains possible. Later boundaries stop without deleting remote objects.
Local row locks prevent newer ownership during a call, but a timed-out remote request can finish
later; deterministic identities/conservative reconciliation handle uncertainty. Bundled permissions
can authorize more than the application exposes. Workflow writes and unrelated operations remain
denied; live mutation and external activation have not been verified.

**Revisit trigger:** Proven publication defects or explicitly authorized retention/invalidation
work. Whole Phase 7 E2E/audit/freeze is 7.3. Evidence: [PUBLICATION.md](PUBLICATION.md).

## ADR-027 — Bounded HTTP ingress and continuously authorized event replay

**Status:** Accepted for user-authorized Prompt 9.1.

**Date:** 2026-09-06.

**Context:** Audit found no inbound API quota/body bound, SSE cursor reads preceding ownership,
and no access revalidation after stream connection. Compatible response headers and uniform log
message redaction were also absent. These violate the existing security/resource expectations.

**Decision:** Add a small ASGI body/JSON bound and bounded in-memory fixed-window quota map.
Charge OAuth/ingress by peer and protected operations by authenticated canonical user, once per
request across nested domain authorization. Reuse stable API errors and CORS; add safe API/web
headers without changing rendering. Revalidate SSE authority before replay batches and reject
product access to diagnostic rows. Redact formatted API/worker log messages using the existing
output redactor, suppress raw exception traces, and retain only allowlisted structured metadata.

**Alternatives:** Redis-backed quotas introduce an unnecessary availability dependency for this
single-process control; deployment-wide enforcement remains a required ingress assumption.
Browser-only limits, unbounded identity maps, token-string identities and connect-only SSE
authorization do not protect the audited boundaries. A strict script CSP requires a separate
deployment-compatible nonce/hash design; a non-breaking baseline is used here.

**Consequences:** No data migration, dependency, queue payload, lifecycle or GitHub approval change.
Local quotas reset on process restart; multi-process production requires a shared ingress budget.
More live authorization calls increase GitHub usage. Redaction may omit benign lines and cannot
detect every encoded/unknown secret. Detailed traces are intentionally withheld from logs.

**Risks:** Trusted proxy configuration, connection/time/header limits, TLS/HSTS and hardened OCI
runtime remain deployment obligations. Revocation can race an already authorized replay batch.

**Revisit trigger:** A measured multi-instance deployment, excessive GitHub revalidation cost,
or an evidenced bypass requires revisiting the specific control without weakening approval.
