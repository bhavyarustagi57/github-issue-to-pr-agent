# Project State

## Deployment integration handoff — 2026-09-08

The scoped Vercel/ngrok OAuth bridge is implemented and locally verified. Next.js now owns
`GET /oauth/github/connect` and `GET /oauth/github/callback`, with server-only
`UPSTREAM_API_BASE_URL`. Production navigation uses the bridge; development navigation retains
the direct API route. Ordinary API calls and SSE are unchanged. Cookie values, expiry, HttpOnly
and SameSite are preserved; Secure is enforced and the transaction path is rewritten for both
creation and deletion. Backend GitHub code, OAuth validation and all frozen workflow logic remain
unchanged.

Verification: `npm run web:test` PASS (15 files, 115 tests); `npm run web:lint` PASS;
`npm run web:typecheck` PASS; `npm run web:build` PASS with both dynamic OAuth routes;
`npm run api:test` PASS (405 passed, 3 guarded deselected). The initial bridge test-data shape
failure was corrected before the final tests/typecheck/build. No dependency or lockfile changes.

Next action: manually configure Vercel's upstream origin and redeploy, set backend WEB_ORIGIN to
the frontend origin and GITHUB_CALLBACK_URL to its `/oauth/github/callback` URL, restart the local
backend, and register that exact GitHub callback. Keep APP_ENV=local for this demo. Validate the
real browser OAuth cookie, callback deletion, session and ordinary API requests. Live integration
remains NOT VERIFIED; no external configuration, deployment, commit or push occurred in this task.

**As of:** 2026-09-07

**Current phase:** Phase 9 — **COMPLETE / AUDITED / FROZEN**; Phases 1–8 remain frozen

**Last fully passed prompt:** 9.4 — Final Production-Readiness Hardening

**Completed prompts:** 1.1, 1.2, 1.3, 2.1, 2.2, 2.3, 3.1, 3.2, 3.3, 4.1, 4.2, 4.3, 5.1, 5.2, 5.3, 5.4, 6.1, 6.2, 6.3, 6.4, 7.1, 7.2, 7.3, 8.1, 8.2, 8.3, 9.1, 9.2, 9.3, 9.4

**Current prompt:** 9.4 — Final Production-Readiness Hardening — **PASS / COMPLETE / FROZEN**

**Deployment engineering preparation:** EB-01 and EB-02 — **PASS**; no cloud deployment started

**Next action:** Create the reviewed release-source commit/remote, then begin the separately
authorized cloud deployment and production-only validation sequence.

**Product maturity:** Early development; real platform, GitHub selection/preparation, durable
exact-SHA repository analysis, bounded visible context selection, provider infrastructure, durable
orchestration, an exact-context read-only planner with persisted typed plan/unapplied proposal, a
canonical observable planning workspace, a locally verified sandbox foundation, and Prompt 6.2
proposal/execution tools with passing deterministic, database, async, and guarded local Docker gates;
Prompt 6.3 verification/repair has passing operator-side guarded LOCAL Docker evidence. Prompt 7.1
adds exact verified review and durable authenticated approval/rejection; its required gates pass.
  Prompt 7.2 publication and required engineering gates pass; see [PUBLICATION.md](PUBLICATION.md).
  Prompt 7.3 deterministic, audit and live GitHub checks pass. Phase 7 is COMPLETE / AUDITED /
  FROZEN; see [PHASE_7_AUDIT.md](PHASE_7_AUDIT.md). Required Contents/Pull requests write
  activation and the approved real mutation path are verified on the designated scratch repository.

## 1. Verified repository state

The repository remains an initialized Git repository on `main` with no remote or commit. Phase 1
and all three Phase 2 prompts are verified. Prompt 3.1's server-side GitHub authorization and
repository read slice remains passed. Prompt 3.2 now implements authorized live issue list/detail
and immutable issue/default-branch/base-SHA preparation. Its first live creation succeeded, an
exact-replay hang was reproduced and repaired, and the post-repair live HTTP 200 replay returned the
same immutable preparation. Prompt 3.3 now consumes those real contracts in a typed browser flow,
and the whole Phase 3 audit and required gates pass. Phase 3 is COMPLETE / FROZEN. Prompt 4.1 now
implements and verifies the bounded deterministic indexing boundary for the prepared immutable
commit. Prompt 4.2 now consumes that frozen artifact through a bounded explainable deterministic
issue-to-context service. Prompt 4.3 integrates both into the durable authenticated product flow;
the Phase 4 audit and Phase 1–4 checkpoint pass. Phase 4 is COMPLETE / FROZEN. Prompt 5.1 now adds
and verifies a standalone provider-neutral structured-model boundary and OpenAI adapter. Prompt
5.2 adds durable planning-stage orchestration, recovery, cancellation, and bounded retry. Prompt
5.3 registers the exact-SHA planner, validates its finite read-only tool loop and unapplied
proposal, persists accepted artifacts and safe activity, and completes planning at `PLAN_READY`
without changing the run out of `PLANNING`. Prompt 5.4 adds canonical planning reconstruction and
the live planning workspace, completes the four-prompt audit, and passes the final normal,
database, async, failure, security, and browser gates. Phase 5 is COMPLETE / PASS.

Implemented and verified:

- FastAPI application factory and route/core/database/model module boundaries.
- Typed Pydantic settings for application identity/environment/log level, PostgreSQL URL and
  connection timeout, and the fixed `X-Request-ID` header.
- Bounded safe request-ID propagation/generation with request-state and context-variable access.
- Stable JSON error envelope for validation, HTTP/not-found, database unavailable, and sanitized
  internal failures.
- Exact `GET /health` liveness body `{"status":"ok"}` independent of PostgreSQL.
- `GET /ready` using a bounded PostgreSQL `SELECT 1`, with 200 ready and safe 503 unavailable
  behavior.
- SQLAlchemy 2 typed async ORM, asyncpg, scoped async sessions, exception rollback, explicit commit
  ownership, engine cleanup, and Alembic.
- Physical `users`, `repositories`, and persistence-only `agent_runs` schema at revision
  `20260829_0001`.
- Appended revision `20260829_0002` with `run_jobs`, `run_events`, `event_outbox`, and the
  per-run event sequence counter.
- Redis 8.10.1 real local integration, redis-py async readiness/pub-sub, and Dramatiq 1.18 broker.
- Separate `apps/worker` actor process with bounded retries and a namespaced infrastructure queue.
- One legal AgentRun transition source, terminal protection, version compare-and-set, durable
  `(run_id, stage, attempt)` job identity, and duplicate reconciliation.
- Typed bounded durable events, transactional outbox publication/recovery, and PostgreSQL-backed
  SSE replay/live delivery with `Last-Event-ID`.
- One local/test-only synthetic infrastructure route proving API → queue → worker → PostgreSQL →
  outbox → Redis → SSE. It performs no analysis, model, repository, sandbox, or GitHub work.
- Configuration-driven exact-origin CORS for `GET`, `POST`, `Content-Type`, `Idempotency-Key`,
  `If-Match`, `Last-Event-ID`, and `X-Request-ID`; credentials and wildcard origins remain disabled.
- Next.js dashboard and responsive three-panel workspace with Dashboard/Workspace navigation only.
- Central typed browser API client for base URL, JSON, structured errors, request IDs, transport
  failures, abort signals, and credentialed application-session requests; real `/health` and
  `/ready` checks.
- Typed browser contracts and production workspace flow for session/connect, authorized repository
  paging, eligible issue paging, canonical issue detail, and immutable preparation.
- Repository/issue selection invalidation, abort/version guards for stale requests, duplicate
  preparation suppression, stable per-selection client idempotency keys, reconnect/retry guidance,
  and canonical prepared metadata without a client-supplied SHA.
- Issue content is rendered as inert React text. After immutable preparation, the UI starts only
  deterministic repository analysis and shows its canonical persisted state and bounded evidence.
- Strict TypeScript `run.created` and `run.state_changed` parsing, sequence ordering, durable-ID
  deduplication, state projection, bounded fetch-stream reconnect with `Last-Event-ID`, and cleanup.
- Explicit **Run Infrastructure Diagnostic** UI using controlled browser-public fixture IDs only in
  local/test environments, with truthful empty/loading/error/success/offline/reconnect states.
- Vitest/jsdom/Testing Library coverage for the API client, event reducer/validation, SSE parsing
  and reconnect cursor, UI empty/disabled/explicit-trigger states, and keyboard focus.
- GitHub App web authorization initiation/callback with authenticated-encrypted expiring state,
  S256 PKCE, fixed
  callback/web origins, denial/malformed-state handling, and server-only token exchange.
- Opaque `HttpOnly` application sessions whose raw tokens exist only in the cookie and whose
  SHA-256 hashes/expiry/revocation are canonical in PostgreSQL; production cookies are `Secure`.
- Fernet-encrypted GitHub App user access/refresh tokens, expiry metadata, locked rotation, and
  revocation of credentials/installation mappings on invalid authorization.
- Durable installation/account and user-installation access mapping from provider `/user` and
  live `/user/installations` responses; no login string or browser installation ID grants access.
- `GET /api/v1/session`, `POST /api/v1/github/connect`, browser callback, and
  signed-cursor `GET /api/v1/repositories` product routes.
- Repository pages revalidate current installations and use GitHub's
  `/user/installations/{installation_id}/repositories` intersection endpoint. Responses contain
  normalized internal IDs/metadata and safe rate-limit state, never provider credentials.
- One bounded typed GitHub HTTP adapter for headers, API version, timeouts, response validation,
  installation/repository/issue paging, issue/detail/repository/commit reads, rate limits, and
  normalized safe failures. It has no uncontrolled retry loop.
- Signed user/repository-bound issue cursors, open-issue list/detail routes, and explicit exclusion
  of GitHub pull requests returned by the issues endpoint.
- Current server-side repository authorization on every issue operation: live installation
  reconciliation, canonical internal mapping, live repository re-fetch, and provider-ID match.
- `POST /api/v1/repositories/{repository_id}/issues/{issue_number}/preparations` with exact Origin,
  required idempotency key, server-resolved live issue/default branch/full SHA, and deterministic
  create/replay behavior.
- Immutable `issue_preparations` persistence binding user, authorized repository, normalized issue
  metadata, base branch, and captured 40-character SHA without storing the raw idempotency key.
- Guarded real-PostgreSQL migration, schema/constraint/index, model-drift, ORM relationship, and
  rollback test.
- Typed `repository-index-v1` contracts for the prepared repository/base-SHA target, validated
  tree entries, per-file metadata/signals, aggregate structure/statistics, explicit limits,
  complete/partial status, and a stable SHA-256 semantic digest.
- Read-only GitHub commit → recursive tree → blob acquisition tied to the exact prepared SHA, with
  typed provider validation and provider-call/entry/file/byte/signal limits.
- Deterministic path validation, `.gitignore` subset plus hard noise/generated/binary exclusions,
  UTF-8/NUL/size handling, language and file-role classification, exact manifest/config/framework
  evidence, package/workspace structure, and bounded TypeScript/JavaScript symbol/import/reference
  extraction without executing repository code.
- A purpose-built Node.js TypeScript/JavaScript fixture and regression coverage for normal,
  ignored/noise/binary, language/framework/test/workspace, malformed/path-escape, limit/partial,
  repeatability, wrong-SHA, and exact GitHub snapshot acquisition behavior.
- Typed `issue-context-v1` contracts for canonical prepared issue input, bounded extracted signals,
  centralized ranking configuration, scored/confidence-ranked candidates, selected context,
  expansion provenance, budgets/statistics, partial outcomes, and semantic result digest.
- Exact preparation/repository/base-SHA and `repository-index-v1` validation; lexical path,
  filename, identifier, symbol, import/module, framework, role, package, and test evidence; stable
  score/path tie-breaking; and concise template-generated relevance explanations.
- One-hop bounded outgoing/reverse reference, source/test, and same-package expansion with explicit
  seed/neighbor/edge/relationship-file limits and no recursive graph traversal.
- Greedy deterministic file/byte/estimated-token selection with selected/remaining/excluded
  accounting, weak-evidence structural fallback, and propagation of partial source-index state.
- Revision `20260901_0005` adds optional immutable preparation/idempotency binding on product
  `agent_runs`, one immutable run-local issue snapshot, bounded job lease fields/statuses, and one
  run-bound `repository_analyses` row with versioned index/context JSON artifacts, digests,
  attempts, progress, and safe failure state.
- Authenticated exact-Origin `POST /api/v1/runs`, canonical `GET /api/v1/runs/{run_id}`, bounded
  retry/cancel operations, and authenticated owner/current-repository-authorized SSE. Run creation
  requires an idempotency key; cancellation also requires `If-Match` and an idempotency key.
- The `issue_to_pr.analysis` Dramatiq actor revalidates live GitHub read access server-side, reads
  only the prepared SHA, invokes the frozen 4.1/4.2 services, checkpoints index then context, and
  rejects duplicate, expired-lease, cancelled, or version-stale results.
- Real analysis milestone events commit with canonical state/outbox; no percentage is fabricated.
- The workspace can start analysis, retain the opaque run ID in the URL, refetch canonical state on
  refresh/navigation, use SSE only to accelerate refetch, and display real structure, statistics,
  ranked files, confidence/reasons, budgets, partial/weak states, retry, and cancellation.
- Provider-neutral request/result, usage/telemetry, strict function definition/call, configuration,
  pricing, and safe error contracts under `apps/api/app/model_provider`.
- An OpenAI Responses API adapter using Pydantic structured parsing and strict Pydantic function
  arguments. SDK response objects stay inside the adapter; returned function calls are validated
  but never executed.
- Optional-at-process-boot server-only OpenAI key/model settings, explicit zero SDK retries,
  disabled provider response storage and input auto-truncation, bounded input characters/output
  tokens/timeout/function-call count, and safe request/response/token/latency metadata.
- Truthful USD estimates only when operator-configured model pricing and returned token detail are
  sufficient; unknown/incomplete pricing returns unavailable rather than a fabricated amount.
- Revision `20260901_0006` adds run/job orchestration generations and the durable
  `orchestration_checkpoints` attempt ledger with checked identities, statuses, retry flags, safe
  bounded metadata, timestamps, uniqueness, and recovery indexes.
- One planning-stage orchestration service owns prerequisite validation, job/checkpoint creation,
  lease claim, the legal `ANALYZING → PLANNING` transition, completion, bounded retry, terminal
  failure, durable cancellation, pending redispatch, and expired-lease recovery.
- The `issue_to_pr.orchestration` Dramatiq actor uses a strict secret-free payload, no automatic
  queue retry, a bounded handler timeout, and exact run/generation/attempt/version/job/request/lease
  validation. Duplicate, stale, cancelled, and late deliveries cannot overwrite canonical state.
- Completed Phase 4 analysis durably prepares planning work before enqueue. Production now invokes
  the Prompt 5.3 planner against the persisted exact-SHA index/context, validates strict read-only
  tool calls and typed real/explicit-new path proposals, and atomically records `PLAN_READY` while
  the run remains `PLANNING`.
- Revision `20260901_0007` adds `planning_artifacts`, delivery-scoped `planner_tool_calls`, and
  `planner_model_calls`. The accepted artifact binds run/repository/checkpoint/generation/attempt,
  exact base SHA, index/context digests, and canonical artifact digest; safe audit rows omit source
  and replacement bodies.
- The planner exposes exactly five typed functions: indexed file listing, exact-blob UTF-8 read,
  deterministic metadata search, deterministic reference lookup, and final proposal submission.
  It enforces normalized paths, explicit existing/new identity, blob/prior-read checks, generated/
  binary exclusions, finite rounds/calls/characters, and bounded correction.
- Authenticated/current-repository-authorized `GET /api/v1/runs/{run_id}/plan` reconstructs the
  accepted plan/unapplied proposal plus safe tool activity and typed provider telemetry.
- Authenticated/current-repository-authorized, trusted-Origin, version-guarded
  `POST /api/v1/runs/{run_id}/resume` reconciles pending or expired-lease planning work from
  PostgreSQL. Canonical run reads include orchestration generation and the latest checkpoint.
- Strict durable orchestration events, TypeScript validation, and PostgreSQL replay cover queued,
  started, checkpointed, retry-scheduled, recovered, failed, and cancelled outcomes without
  inferring browser-owned run state.
- Authenticated/current-repository-authorized
  `GET /api/v1/runs/{run_id}/planning-workspace` reconstructs the run state/version, bounded
  planning checkpoint history, optional accepted artifact, safe tool/model activity across
  retained attempts, and bounded durable event timeline directly from PostgreSQL.
- The responsive full-width planning workspace displays the real current stage, Phase 4 grounding,
  accepted plan, explicit existing/new files, verification intentions, unapplied operation
  metadata, safe tool activity, actual nullable token/latency/cost telemetry, retries, normalized
  failures, cancellation, and canonical timeline. It omits full replacement bodies and never
  displays a placeholder plan.
- `plan.ready` is accepted and durable-ID deduplicated by the browser event parser without moving
  the run beyond `PLANNING`. Every real event triggers canonical run/workspace refetch; an SSE or
  workspace-resource failure retains existing canonical run state and exposes scoped recovery.

The list above records the frozen Phase 5 slice. Phase 6 now adds isolated implementation,
execution, verification/repair and read-only execution UX; see the Phase 6 records below.
Not implemented: GitHub install/setup UI, final review artifact, approval, or GitHub mutation/PR creation.

## 2. Database implementation

PostgreSQL is the only durable store and no SQLite fallback exists. SQLAlchemy uses asyncpg for
runtime and test access. A single application engine owns a bounded pool; each operation receives a
new scoped `AsyncSession`. The session helper rolls back on exceptions and closes on exit but never
auto-commits. Route/service transaction code owns successful commits explicitly.

Revision `20260829_0001` creates only:

- `users`: UUID PK; nullable unique GitHub ID; login/display/status/last-login/timestamps; status
  check/index.
- `repositories`: UUID PK; unique required GitHub numeric/node IDs; metadata/visibility/default
  branch/permissions/timestamps; owner/name and archived indexes.
- `agent_runs`: UUID PK; required user/repository FKs; optional cancelling-user FK; constrained
  approved state, positive version/attempt, lifecycle/failure/timestamps, and recovery query
  indexes.

Final artifact, structured model result, approval, and external-write relationships remain
logical/planned. Prompt 5.2 adds orchestration checkpoint persistence in revision 0006.

Revision `20260829_0002` appends `agent_runs.event_sequence`, durable `run_jobs` with unique
`(run_id, stage, attempt)`, ordered `run_events`, and one-to-one `event_outbox` publication state.
PostgreSQL remains canonical. Redis holds only Dramatiq transport keys and transient per-run wakeup
notifications.

Revision `20260830_0003` adds `github_installations`, `github_user_credentials`,
`user_installation_access`, and `user_sessions`, plus nullable
`repositories.installation_id → github_installations.id`. Existing Phase 2 diagnostic repository
rows remain valid; every Prompt 3.1 product-listed repository receives the installation FK. User
tokens are ciphertext, application session tokens are hashes, and provider numeric identities are
separate from internal UUID authorization references.

Revision `20260831_0004` appends `issue_preparations` with restrictive user/repository foreign
keys; normalized stable issue fields; exact branch/SHA capture; provider and capture timestamps;
positive issue/version and full lowercase SHA checks; unique same-user idempotency-key hash; and
repository/issue plus user/created-at indexes. The row is an immutable pre-run source binding, not
an `AgentRun` or cloned workspace.

Revision `20260901_0005` adds nullable preparation/idempotency bindings to product `agent_runs`,
expands `run_jobs` with bounded running/failed/cancelled states and lease ownership/expiry, and
creates `run_issue_snapshots` and `repository_analyses`. The snapshot copies the immutable prepared
issue/source identity into the run transaction. The analysis binds that run to its preparation,
repository, exact base SHA, attempt/version/progress, safe failure, deterministic index/context JSON
artifacts, and both semantic digests. PostgreSQL remains canonical; Redis stores no artifact.

Revision `20260901_0006` adds non-negative `agent_runs.orchestration_generation`, non-negative
`run_jobs.generation`, changes job uniqueness to `(run_id, stage, generation, attempt)`, and creates
`orchestration_checkpoints`. Each checkpoint has restrictive run/job foreign keys, unique job and
attempt-lineage constraints, checked stage/generation/attempt/version/status values, safe bounded
metadata, retry/completion flags, and lifecycle timestamps. Existing analysis/diagnostic jobs use
generation `0`; Prompt 5.2 planning starts a positive generation. The downgrade cleanly removes
the table/generation columns and restores the prior job uniqueness contract.

Revision `20260901_0007` creates `planning_artifacts`, `planner_tool_calls`, and
`planner_model_calls`. It enforces singular accepted artifacts per checkpoint/attempt lineage,
exact SHA/digest shapes, delivery-scoped tool/model ordering by lease-derived execution ID, checked
tool statuses/counts/latency, and restrictive/cascading ownership relationships. Its downgrade
removes only Prompt 5.3 tables; clean zero→head/downgrade/re-upgrade and Alembic model-drift checks
pass on real PostgreSQL.

## 3. Verified migration evidence

The development host initially had no Docker, PostgreSQL installation, configured `DATABASE_URL`,
or configured `TEST_DATABASE_URL`. For the mandatory gate, official EDB PostgreSQL 17.11 portable
binaries were downloaded into ignored `.cache/`; an isolated cluster was initialized under ignored
`.cache/pgdata-prompt21`, bound only to `127.0.0.1:55432` with local test-only trust auth, and the
explicit database `issue_to_pr_prompt21_test` was created.

`npm run verify:db` then proved:

```text
empty application schema
→ upgrade through 20260830_0003
→ exact ten-table schema/constraints/FKs/indexes
→ downgrade base
→ no application tables
→ upgrade through 20260830_0003 again
→ Alembic model/schema drift check clean
→ ORM relationship flush
→ forced exception rollback leaves no row
→ real PostgreSQL GitHub user/credential/session/installation mapping
→ encrypted token assertion
→ two signed-cursor private-repository pages
→ inaccessible installation revokes the user-installation mapping
```

Prompt 3.1 result: `1 passed, 57 deselected`. The temporary PostgreSQL server and API verification processes
were stopped; ports 55432 and 8000 were confirmed without listeners. The ignored binaries/data are
local verification artifacts, not project dependencies or deployment infrastructure.

Prompt 3.2 reused that ignored PostgreSQL 17.11 cluster on loopback port 55632 because the earlier
port had become Windows-reserved. The guarded gate proved clean zero→`20260831_0004`, exact eleven
tables and new constraints/FKs/indexes, downgrade/re-upgrade, drift, prior lifecycle/auth behavior,
authorized issue pages/detail, pull-request exclusion, safe missing/unauthorized behavior, exact
SHA capture, one durable issue preparation, original-SHA replay after a simulated branch advance,
raw-key absence, and key-mismatch conflict: `1 passed, 62 deselected`.

## 4. Verified command surface

Normal, database-nondestructive commands:

```powershell
npm ci --ignore-scripts
npm run api:sync
npm run web:dev
npm run api:dev
npm run worker:dev
npm run web:lint
npm run web:typecheck
npm run web:test
npm run web:build
npm run api:lint
npm run api:format-check
npm run api:typecheck
npm run api:test
npm run worker:test
npm run verify
```

Explicit database commands:

```powershell
npm run api:db:upgrade
npm run api:db:current
npm run api:db:downgrade
npm run verify:db
npm run verify:async
```

`verify:db` requires `TEST_DATABASE_URL` using `postgresql+asyncpg`, a database named
`issue_to_pr_*_test`, and `ALLOW_DATABASE_RESET_FOR_TESTS=1`. It refuses unexpected tables. Normal
`verify` excludes the database-marked test and cannot create/drop/downgrade a database.

Prompt 2.2 observed results:

- Backend unit/API suite: `32 passed, 2 deselected` under the normal command.
- Worker suite: `1 passed`.
- Database suite: `1 passed, 32 deselected` against PostgreSQL 17.11, including clean
  zero→`20260829_0002`, downgrade/re-upgrade, drift, CAS, duplicate, ordering, and rollback.
- Async suite: `1 passed, 32 deselected` against real PostgreSQL 17.11, Redis 8.10.1, Uvicorn,
  Dramatiq worker, and SSE.
- Ruff lint/format and strict mypy: pass after scoped repairs.
- Frontend lint/typecheck/production build and full normal root verification: pass.
- Live API with PostgreSQL and Redis: `/health` 200 and `/ready` 200.
- Real dependency failures: DB down/Redis up returned `DATABASE_UNAVAILABLE`; DB up/Redis down
  returned `REDIS_UNAVAILABLE`; no connection strings were returned.
- Full synthetic flow ended at canonical `ANALYZING`, version 2, exactly two ordered durable
  events, completed logical job delivery count 1 after two queue messages, and no pending outbox.
- SSE received the live `run.state_changed` event and replayed it from the first event cursor.
- Controlled Redis publication failure left the event pending and canonical state/history intact;
  a later real-Redis publisher retry marked it published.

Prompt 2.3 observed results:

- Frontend: 4 test files, 10 tests; lint, TypeScript, tests, and production build pass.
- Backend normal suite: 36 passed, 2 integration-marked tests deselected; CORS policy and preflight
  replay header are covered.
- Database gate: 1 passed, 37 deselected against PostgreSQL 17.11; clean zero→head,
  downgrade/re-upgrade, drift, constraints, ordering, duplicate/CAS, and rollback pass.
- Async gate: 1 passed, 37 deselected against PostgreSQL 17.11 and Redis 8.10.1.
- Browser dashboard observed real `/health` 200 and `/ready` 200 with distinct response request IDs.
- Explicit browser diagnostic produced run `ANALYZING`, version/sequence 2, one completed job
  delivery, exactly two durable/published events, and a two-item UI timeline.
- Forced API interruption showed `RECONNECTING`, exhausted bounded retries truthfully, then the
  explicit reconnect sent a `Last-Event-ID` CORS preflight/GET, returned to `Live`, retained
  `ANALYZING`, and kept exactly sequences 1 and 2 without duplicates.
- Browser console audit returned no warnings or errors. Responsive checks at 1440×900, 900×900,
  and 390×844 proved three-column, two-column-plus-inspector, and stacked layouts respectively.

Prompt 3.1 observed results:

- Normal root verification: frontend 4 files / 10 tests, lint, TypeScript and production build;
  backend `56 passed, 2 deselected`; worker `1 passed`; Ruff format/lint and strict mypy all pass.
- PostgreSQL 17.11 gate: `1 passed, 57 deselected`; clean zero→`20260830_0003`,
  downgrade/re-upgrade, exact constraints/FKs/indexes, drift, existing lifecycle atomicity, encrypted
  credential/session mapping, signed two-page private-repository listing, inaccessible-installation
  revocation, and invalid-credential revocation all pass.
- Real Phase 2 async regression after the final code: `1 passed, 57 deselected` with PostgreSQL,
  Redis 8.10.1, Uvicorn, Dramatiq, SSE, duplicate delivery, outbox recovery, replay, readiness
  failures, and cleanup. An earlier attempt used Redis port 6380, making the existing test's
  `56379 → 56380` failure injection a no-op; the correctly configured rerun on 56379 passed.
- Automated GitHub boundary tests cover callback state/denial, S256 PKCE, encrypted transaction
  cookie, opaque application session, user-token encryption/refresh model, typed provider schemas,
  installation paging, signed repository paging, private repositories, 401/403/404/429/5xx,
  timeout, malformed responses, safe `Retry-After`, and absence of provider secrets in responses.
- A real GitHub App user authorization completed successfully on 2026-08-31. The application
  session reported `authenticated: true`, `github_connected: true`, and `installation_count: 1`.
- The live repository endpoint returned the authorized private repository `github-agent-test`
  with default branch `main` and real GitHub rate-limit metadata.
- After the GitHub App installation was removed, the next live repository fetch returned an empty
  item set and did not fabricate stale access. Reinstalling the App for `github-agent-test` and
  completing a fresh OAuth flow restored the same authorized private repository listing.
- The local `.env` used for live configuration is ignored by Git. It was treated as sensitive and
  no credential, OAuth URL, token, secret, or sensitive value is recorded in repository documents.
- The 2026-08-31 closure audit reran the focused GitHub authentication/security/client/API subset
  (`17 passed`) and loaded the current Prompt 3.1 settings successfully with all values redacted.
  The already-passing full, PostgreSQL, and async suites were not repeated for this documentation-only
  gate closure.

Prompt 3.2 observed results:

- Normal root verification passes: frontend lint/typecheck/build and 4 files / 10 tests; Ruff
  lint/format, strict mypy over 52 source files; backend `61 passed, 2 deselected`; worker `1 passed`.
- PostgreSQL 17.11 gate passes: `1 passed, 62 deselected` at clean revision
  `20260831_0004`, including immutable preparation behavior and all prior database checks.
- Real Phase 2 async regression passes: `1 passed, 62 deselected` with PostgreSQL 17.11, Redis
  8.10.1, Uvicorn, Dramatiq, duplicate delivery, durable outbox, SSE live/replay, dependency
  failures, and cleanup.
- The async gate initially exposed a test-only fixed-port assumption: its database-unavailable URL
  replacement only worked when the configured port was 55432. The helper now derives a neighboring
  port from any guarded test URL (and does the same for Redis); the isolated rerun passes.
- Deterministic tests load no ignored live `.env`; `apps/api/tests/conftest.py` disables the settings
  env file before test collection. Missing-configuration assertions remain strict while the live
  local configuration remains untouched and unreported.
- Automated GitHub coverage includes authorized issue pages/detail, signed pagination,
  pull-request exclusion/rejection, inaccessible issue/repository, revoked credentials/permission
  loss, timeout/rate/5xx/schema errors, default-branch resolution, full-SHA capture, durable binding,
  replay after branch movement, idempotency conflict, Origin/CORS, and browser-ID bypass.
- Live issue #1 (`Update README test heading`) in `github-agent-test` was listed and fetched. The
  first production preparation request returned HTTP 201, creating immutable preparation
  `7f412225-4721-4979-8f9b-040933c03736` at branch `main` and SHA
  `6a0b0404f3fa7028c047eeca6fea76271b694ff9`.
- The exact live replay with the same key then hung while `/health` stayed responsive. The replay
  check was incorrectly ordered after full live installation/repository authorization refresh, so
  a blocked refresh prevented the already-committed result from being consulted.
- The repair authenticates first, resolves the user-scoped key and exact fingerprint/binding,
  confirms the canonical installation/repository mapping remains active, and returns the immutable
  result before creation-only GitHub calls. No-row requests retain the full live authorization and
  issue/ref capture path.
- The regression test demonstrates fail-before/pass-after by blocking installation reads after the
  first insert. Repaired replay completes within two seconds without another GitHub call, returns
  the same ID/branch/SHA, rejects a revoked mapping, and six concurrent duplicate creates converge
  on one row and one SHA. The final PostgreSQL repair gate passes: `1 passed, 62 deselected`.
- The mandatory post-repair live replay then returned HTTP 200 for the same authenticated user,
  repository `595dad0b-7491-409e-9207-389177cb9c31`, issue #1, and idempotency key. It returned the
  original preparation `7f412225-4721-4979-8f9b-040933c03736`, branch `main`, and immutable SHA
  `6a0b0404f3fa7028c047eeca6fea76271b694ff9`, closing the Prompt 3.2 live gate.
- Temporary Next.js, Uvicorn, Redis, and PostgreSQL verification processes were stopped; ports
  3000, 8000, 18081–18083, 55632, and 56379–56380 had no listeners afterward.

Prompt 3.3 and final Phase 3 gate results:

- The production workspace now projects the real application session, authorized repository pages,
  eligible issue pages, canonical issue detail, and server-created immutable preparation. It uses
  the opaque session cookie through credentialed fetches and never receives a GitHub credential.
- Eleven focused workspace tests cover disconnected/connected states, repository and issue
  selection, canonical detail, successful preparation metadata, duplicate-click protection,
  repository/preparation invalidation, stale paginated failures, authorization/API failures, and
  inert rendering of hostile issue markup. Five additional API-client assertions cover credentialed
  requests and the idempotency-only, body-free preparation call: `16 passed`.
- Final normal verification passes: frontend lint/typecheck/build and 5 files / 22 tests; Ruff
  lint/format, strict mypy over 52 source files; backend `61 passed, 2 deselected`; worker `1 passed`.
- The guarded PostgreSQL 17.11 gate passes at revision `20260831_0004`: `1 passed, 62 deselected`.
  The guarded real PostgreSQL/Redis/Uvicorn/Dramatiq/SSE regression also passes:
  `1 passed, 62 deselected`.
- In-app browser inspection at 1280×720 and 390×844 found no horizontal overflow, clean semantic
  page structure, truthful API-unreachable recovery, and no console warnings/errors. Backend-state
  component tests cover the success and failure surfaces without production mock data.
- The Phase 3 audit confirms Prompt 3.1 credential/session/installation/revocation controls,
  Prompt 3.2 issue/SHA/idempotency and repaired replay ordering, and Prompt 3.3 typed UI behavior.
  The exercised permission set remains `Metadata: read`, `Issues: read`, and `Contents: read`; the
  GitHub adapter has no repository write operation.
- No dependency, environment variable, migration, schema, external system, GitHub repository, or
  credential changed. Disposable verification services were stopped and their ports were clear.

Prompt 4.1 results:

- Focused repository-index and GitHub client verification passes: `30 passed`.
- Final normal repository verification passes: frontend lint/typecheck/build and 5 files / 22
  tests; Ruff lint/format, strict mypy over 58 source files; backend `80 passed, 2 deselected`;
  worker `1 passed`.
- `verify:db` and `verify:async` were not rerun because Prompt 4.1 changes no model, migration,
  database, Redis, route, queue, worker, or SSE surface. Those infrastructure gates are accurately
  recorded as **SKIPPED**, not passed for this prompt.
- No dependency, environment variable, migration, schema, public API, event, external system,
  credential, or GitHub repository changed. Provider access remains bounded read-only HTTP GET.

Prompt 4.2 results:

- Focused retrieval plus frozen index regression verification passes: `36 passed`.
- The suite asserts explicit path/filename ranking, source over distractors, test proximity,
  symbols, outgoing references, package/workspace evidence, noise resistance, file/byte budgets,
  bounded expansion, cycles, repeatable ranking/digest, partial indexes, weak issues, hostile policy
  text, extracted-signal caps, and immutable binding rejection.
- Final normal verification passes: frontend lint/typecheck/build and 5 files / 22 tests; Ruff
  lint/format over 67 files; strict mypy over 61 source files; backend `98 passed, 2 deselected`;
  worker `1 passed`. No frozen Phase 1–4.1 regression was found.
- `verify:db` and `verify:async` are **SKIPPED** because Prompt 4.2 changes no model, migration,
  database, route, queue, worker, Redis, or SSE surface.
- No dependency, environment variable, migration, schema, public API, event, external system,
  credential, GitHub permission, or GitHub repository changed.

Prompt 4.3 results:

- Final API/backend suite: `101 passed, 3 deselected`; full frontend suite: 6 files / `27 passed`;
  focused analysis UI/event suite: `7 passed`; worker contract: `1 passed`.
- Guarded PostgreSQL zero→head/downgrade/re-upgrade/model-drift and analysis lifecycle gate:
  `1 passed, 103 deselected`. It proves idempotent run creation, immutable SHA continuity,
  duplicate claim safety, index→context persistence, stale-result rejection, safe failure, and
  bounded retry.
- Real PostgreSQL/Redis async gate: `2 passed, 102 deselected`. It retains the frozen real
  API→Dramatiq→outbox→Redis→SSE proof and adds the actual analysis worker producing exact-SHA
  artifacts, publishing real checkpoints, and reconciling duplicate delivery.
- In-app browser verification observed the Phase 4 analysis boundary and truthful API-unreachable
  state with no warning/error console entries.
- Hardening repaired the new revision's downgrade mapping for Prompt 4.3-only job statuses before
  restoring the Phase 2 constraint, aligned worker/retry/cancel lock ordering, and removed a
  duplicate-consumer race plus fixed provider IDs from the repeatable async test. The finalized
  DB/async gates pass on rerun.
- No dependency, credential, GitHub permission, or GitHub repository changed.

Prompt 5.1 results:

- Focused mocked OpenAI HTTP-boundary suite: `21 passed`. It proves typed structured output,
  planning-shaped schema handling without a planner, strict Pydantic function schemas/calls without
  execution, malformed-output rejection, safe provider error taxonomy/retryability, refusal and
  incomplete states, usage/latency/request IDs, truthful configured/unknown pricing, configuration
  bounds, and credential absence from errors/serialization/log capture.
- Final normal repository verification: frontend lint/typecheck/build and 6 files / `27 passed`;
  Ruff lint/format over 83 files; strict mypy over 76 source files; backend `124 passed, 3
  deselected`; worker `1 passed`.
- The first full gate exposed blank `OPENAI_API_KEY=` and `OPENAI_MODEL=` values in the preserved
  ignored local `.env`: API tests intentionally ignore that file, while the separate worker test
  loaded it and failed settings validation. Settings now normalize blank optional key/model
  placeholders to unconfigured/default. The focused settings+worker regression passes `16 passed`,
  and the complete root gate passes on rerun.
- `verify:db` and `verify:async` are **SKIPPED** because Prompt 5.1 changes no migration, ORM model,
  database transaction, API route, queue payload, worker actor, Redis, SSE, or frontend surface.
- Optional live OpenAI smoke is **SKIPPED** because no configured local key is required for the
  deterministic gate. No secret was requested or exposed.
- No database row/table, migration, public API/event, external system, GitHub permission,
  repository, branch, commit, push, or pull request changed.

Prompt 5.2 results:

- Focused orchestration/API/domain tests cover strict secret-free payloads, safe bounded metadata,
  every legal transition plus illegal/terminal cases, exact provider-error retry classification,
  latest-checkpoint reconstruction, resume authorization/version/origin guards, and cancellation.
- Guarded PostgreSQL zero→head/downgrade/re-upgrade/drift and orchestration lifecycle gate passes
  `1 passed, 179 deselected`. It proves the 0006 schema, concurrent preparation creates exactly one
  planning attempt, duplicate claim is a no-op, retry retains history, old completion is stale,
  active cancellation rejects late work, expired leases recover, non-retryable and exact-max
  failures terminate, malformed active state fails safely, and the production no-planner path
  records `WAITING_CAPABILITY`. A deterministic test-only handler proves the legal success path.
- Real PostgreSQL/Redis/Dramatiq async gate passes `2 passed, 178 deselected`. The real analysis
  actor prepares planning; two orchestration deliveries converge on canonical `PLANNING`, version
  3, generation 1, one `WAITING_CAPABILITY` checkpoint, ordered durable orchestration events, and
  no pending outbox row.
- Final normal verification passes: frontend lint/typecheck/production build and 6 files / `28
  passed`; Ruff lint/format over 91 files; strict mypy over 83 source files; backend `177 passed, 3
  deselected`; worker `1 passed`.
- Real gates exposed three engineering defects: an unflushed ORM boolean default
  reached event serialization as `null`, and expired-lease recovery replaced request correlation
  so the old worker failed as a contract mismatch instead of stale work. Constructors now set the
  booleans explicitly, and recovery preserves logical-job correlation while version/lease checks
  reject the old worker. A final async rerun also exposed timing-dependent SSE cleanup when Redis
  relied on socket close alone; cleanup now sends explicit `UNSUBSCRIBE` before closing. The final
  database and async gates pass after all three repairs.
- No dependency, credential, provider call, target-repository execution, GitHub permission,
  repository, branch, commit, push, or pull request changed.

Prompt 5.3 results:

- Focused planner tests pass `53 passed`; the combined planner/provider/orchestrator regression
  passes `97 passed`. Coverage includes strict typed plans/proposals, exact real or explicit-new
  paths, immutable blob binding, distinct-file and cumulative-read limits, binary defense,
  deterministic search/references/digests, relevant-test paths, finite correction/exhaustion,
  proposal non-application, model identity-field rejection, provider retry classification, and
  source/replacement exclusion from audit summaries.
- Final normal verification passes: frontend lint/typecheck/production build and 6 files / `28
  passed`; Ruff lint/format over 102 files; strict mypy over 93 source files; backend `230 passed,
  3 deselected`; worker `1 passed`.
- Guarded PostgreSQL zero→head/downgrade/re-upgrade/model-drift and planning acceptance gate passes
  `1 passed, 232 deselected`. It proves revision 0007, schema/model alignment, durable tool/model
  activity, authenticated plan reconstruction with current repository authorization, atomic
  checkpoint/artifact/event acceptance, continued `PLANNING` state, and stale duplicate rejection.
- Real PostgreSQL/Redis/API/worker/SSE gate passes `2 passed, 231 deselected`. A labeled controlled
  planner boundary proves duplicate delivery converges on one durable `PLAN_READY` artifact with
  ordered durable events and no pending outbox work while retaining the frozen infrastructure path.
- Recovery review found that checkpoint-only audit uniqueness could collide after a lease was
  recovered; tool/model activity is now additionally scoped by the lease-derived execution ID.
  The first database rerun also exposed a test-fixture flush-order foreign-key failure; the fixture
  now commits canonical run/checkpoint prerequisites before audit rows. No production invariant was
  weakened. Final path review also found that drive-qualified Windows forms could pass POSIX-only
  normalization; explicit Windows-drive rejection and regression cases now close that ambiguity.
  Every affected gate passes after repair.
- Optional live OpenAI smoke is **SKIPPED** because deterministic controlled-boundary coverage does
  not require a local key. No dependency or lockfile changed, and no generated proposal was applied.
  No target-repository command, credential, external system, GitHub permission, repository, branch,
  commit, push, or pull request changed.

Prompt 5.4 and final Phase 5 audit results:

- Focused backend provider/orchestrator/planner/analysis/workspace API regression passes `105 passed`.
  Focused frontend planning, canonical refresh, SSE deduplication/disconnect, failure, telemetry,
  and timeline coverage passes 4 files / `23 passed`.
- The mandatory controlled failure matrix passes: malformed structured output is rejected without
  persistence; hallucinated existing paths fail validation; repository reads normalize tool
  failure without fabricated success; context limit is non-retryable and bounded; provider timeout
  uses the durable bounded attempt owner and exhausts predictably; cancellation persists and late
  stale completion cannot publish a plan.
- Final `npm run verify` passes: frontend lint/typecheck/production build and 7 files / `41 passed`;
  Ruff lint/format over 103 files; strict mypy over 94 source files; backend `234 passed, 3
  deselected`; worker `1 passed`.
- Guarded PostgreSQL zero→head/downgrade/re-upgrade/model-drift and planning reconstruction gate
  passes `1 passed, 236 deselected`. It proves authenticated process-independent artifact,
  checkpoint, tool/model, and durable-event reconstruction with singular accepted artifacts.
- Real PostgreSQL/Redis/API/worker/SSE gate passes `2 passed, 235 deselected`, including duplicate
  convergence, retries/cancellation, stale-work rejection, ordered replay, and canonical recovery.
- In-app browser inspection passes at 1280×720 and 720×900: the full-width workspace shell stacks
  without horizontal overflow, the running API produces the truthful unauthenticated state, and
  there are no browser console warnings/errors. Deterministic component tests exercise the
  authenticated plan state without adding production fixture data.
- `ENGINEERING DEFECT DISCOVERED`: two narrow frozen integration defects were repaired.
  Prompt 5.3's `plan.ready` event had been omitted from the browser parser, and the Phase 5.2/5.3
  terminal planning failure could be masked by the completed Phase 4 analysis failure field.
  Regression tests cover typed event deduplication and terminal error presentation. Prompt 5.4's
  new projection review also corrected latest-attempt-only activity and null-token-as-zero display
  plus prevented analysis-stage terminal runs from being mislabeled as planning failures before
  the final gates. The pre-artifact workspace projection itself is the authorized 5.4 feature,
  not a retroactive 5.3 defect.
- The four-prompt provider, orchestration, planner/tool, workspace, cross-component identity,
  persistence, event/state, and security audits pass. Exact evidence is in
  `docs/PHASE_5_AUDIT.md`. GitHub remains `Metadata: read`, `Issues: read`, `Contents: read` with no
  write adapter. `PLAN_READY` remains an observable unapplied proposal inside `PLANNING`.
- Live OpenAI smoke is **SKIPPED — no local key configured**, which the Prompt 5.4 policy permits
  when all deterministic gates pass. No dependency, lockfile, environment variable, migration,
  schema, credential, GitHub permission, repository, branch, commit, push, or pull request changed.

Post-Phase-5 GitHub OAuth regression repair:

- A real local browser smoke found Chrome rejecting the OAuth transaction cookie because the
  frontend obtained it from a cross-origin fetch response before navigating to GitHub. The state
  and callback implementation were correct; the browser initiation transport was not.
- The browser now uses a normal top-level link to `GET /api/v1/github/connect`. That response sets
  the same encrypted, expiring, callback-scoped, `HttpOnly`, `SameSite=Lax` transaction cookie and
  immediately returns `303` to GitHub. Production still adds `Secure`; local HTTP correctly does
  not. The previous POST JSON form remains compatible but is no longer used by the browser.
- Focused GitHub route/security/client/settings tests pass `42 passed`; focused workspace/API-client
  tests pass 2 files / `16 passed`. Final `npm run verify` passes: frontend 7 files / `41 passed`
  plus production build, backend `238 passed, 3 deselected`, worker `1 passed`, lint, format, mypy,
  and TypeScript typecheck. Database and async gates were not affected and were not rerun.
- Missing cookie, mismatched state, expired signed state, exact callback redirect, valid
  navigation-cookie round trip, local/production cookie attributes, and compatibility POST behavior
  are covered. GitHub permissions remain `Metadata: read`, `Issues: read`, and `Contents: read`.
  No CORS, state, PKCE, session, secret, provider, Phase 5, database, or worker boundary changed.

Pre-Phase-6 local startup defect repair:

- A live browser smoke exposed a host-only-cookie mismatch when the workspace-launched Next.js
  process did not receive `NEXT_PUBLIC_API_BASE_URL`: the frontend fallback used
  `http://127.0.0.1:8000` while the canonical web, API, callback, and OAuth/session cookie host is
  `localhost`. The fallback is now `http://localhost:8000`; an explicit configured origin still
  overrides it for production. Cookie domain, `HttpOnly`, `SameSite`, `Secure`, state, session,
  CORS, and GitHub permission policy did not change.
- `npm run worker:dev` previously passed all three queue names to Dramatiq as one comma-separated
  token, so the worker booted without consuming the individually named queues. The launcher now
  builds the same command with `issue_to_pr.infrastructure`, `issue_to_pr.analysis`, and
  `issue_to_pr.orchestration` as separate arguments. Actor names, broker namespace, process/thread
  counts, retry policy, and durable/transient ownership did not change.
- Focused frontend configuration plus GitHub/session tests pass 3 files / `18 passed`; the
  worker-command construction test passes `1 passed`; and the worker actor contract passes
  `1 passed`. Final `npm run verify` passes: frontend 8 files / `43 passed` plus production build,
  backend `238 passed, 3 deselected`, worker `1 passed`, script regression `1 passed`, and all
  lint, format, mypy, and TypeScript checks.
- Database and async gates were not rerun because the repair changes no migration, model,
  persistence, Redis/broker configuration, actor, event, API, or async runtime semantics; it only
  corrects browser fallback configuration and Dramatiq CLI argument tokenization.
- The separate live provider check remains **BLOCKED — `PROVIDER_RATE_LIMITED` / API billing**.
  This repair did not bypass, mock, suppress, or reinterpret that result. No dependency, lockfile,
  migration, schema, secret, environment variable, GitHub permission, Phase 5 capability, or
  Phase 6 implementation was introduced.

Prompt 6.1 sandbox foundation status:

- ADR-021 selects a Docker-compatible OCI control backend only inside the separately deployable
  `services/sandbox` boundary. Production configuration requires a pinned runner-image digest and
  gVisor `runsc` or Kata runtime; an explicit local/test ordinary-runtime override is rejected in
  production. Engine/runtime/image absence returns `SANDBOX_UNAVAILABLE` with no host execution
  fallback.
- Strict contracts bind one sandbox session to the AgentRun, repository, issue preparation,
  captured base branch, exact 40-character base SHA, source archive digest, and sanitized
  workspace digest. The runner never resolves a moving branch or `HEAD`. Each container and
  writable tmpfs workspace is unique to that session; ownership mismatch fails closed.
- Source tar streams are size/count bounded and rebuilt after rejecting traversal, absolute,
  Windows-drive, UNC/backslash, dangerous encoded, duplicate, link, special-file, and oversized
  entries. The container has a read-only root, non-root UID/GID, no capabilities, no-new-privileges,
  no mounts or Docker socket, `network=none`, and only eight explicit non-secret environment names.
- Central policy bounds operation/cleanup/lifetime, CPU, memory/swap, PIDs, combined output,
  workspace/source tmpfs, archive, one file, and file count. Timeout/output breaches force-remove
  the sandbox and record whether termination succeeded. Cleanup is ownership-checked and
  idempotent; a label-scoped bounded reaper handles expired managed sessions.
- At its frozen exit, Prompt 6.1 exposed only create/inspect/fixed-probe/cleanup/reap. It added no API/worker integration,
  AgentRun transition, schema/migration, Redis/event behavior, arbitrary shell, proposal apply,
  package/test/build/lint discovery, verification/repair loop, execution UI, or GitHub write.
- Deterministic sandbox tests pass `46 passed, 2 deselected`. They include Docker inspect
  portability coverage for upper/lowercase missing-object/container diagnostics, unrelated
  backend failures, safe error normalization, and malformed successful output. They also prove
  the read-only-rootfs-compatible fixed stdin bootstrap, bounded source/control input, fixed
  destinations, archive/identity revalidation, no `docker cp`, and cleanup after command failure,
  timeout, or malformed acknowledgement. Final
  `npm run verify` passes:
  frontend 8 files / `43 passed` plus production build, backend `238 passed, 3 deselected`, worker
  `1 passed`, repository script `1 passed`, sandbox policy `46 passed, 2 deselected`, and all lint,
  format, mypy, and TypeScript checks. Docker Desktop 29.7.2 is installed and healthy on the
  operator host. Guarded local-only `runc` runs exposed and advanced past the repaired
  case-sensitive missing-object regression, then exposed daemon-side `docker cp` incompatibility
  with the intentionally read-only rootfs. The second defect is repaired with an image-owned,
  fixed-destination, bounded stdin bootstrap. After rebuilding the corrected immutable local image,
  the operator reran `npm run verify:sandbox` with the documented explicit local/test `runc`
  configuration and received `2 passed`. This is local Docker integration evidence only: ordinary
  `runc` is not claimed as production hardened, and production still requires the configured
  `runsc` or Kata runtime. That local gate closed Prompt 6.1 as **PASS / COMPLETE / FROZEN**.

Prompt 6.2 execution-tools status — PASS / COMPLETE / FROZEN:

- Revision `20260903_0008` adds PostgreSQL-canonical implementation attempts, exact
  run/repository/preparation/planning-artifact/base-SHA/proposal/generation/version/session binding,
  structured command outcomes, and bounded ordered stdout/stderr chunks. A durable attempt exists
  before worker dispatch; source digest is fenced before sandbox creation. Redis and OCI labels
  remain projections/transport, never canonical truth.
- `PLANNING/PLAN_READY` recovery creates one idempotent `IMPLEMENTING` job and attempt. Claim uses
  generation, run-version, checkpoint, job and lease-owner fencing. Completion checkpoints
  `IMPLEMENTATION_EXECUTED` while remaining in `IMPLEMENTING`; it does not enter `VERIFYING`,
  diagnose, repair, review, or GitHub mutation.
- The separately deployed authenticated control service owns OCI operations. It applies only the
  existing typed full-file `ADD|MODIFY|DELETE` proposal after validating exact identity, base/blob
  SHAs, paths, duplicates, file shapes and symlink containment. Every operation is prevalidated;
  any application/control failure destroys the ephemeral sandbox rather than reusing partial state.
- Root-only, single-package npm/pnpm discovery is deterministic from `packageManager` plus exactly
  one matching lockfile. npm uses `npm ci`; pnpm uses `pnpm install --frozen-lockfile`. Only present
  build/lint/test scripts become fixed argv. Install is `ELEVATED` and default-denied unless the
  server explicitly enables it; discovered build/lint/test are `SAFE_DEFAULT`; arbitrary argv,
  cwd, shell, workspaces, ambiguous managers, and missing locks fail closed.
- The runner image now verifies Python, Node, npm, and pnpm at build time. Execution remains
  non-root, network-none, read-only-root, secret-free, without host mounts, resource/time/output bounded, and
  has no host target-command fallback. Real stdout/stderr bytes are emitted incrementally and
  persisted with durable outbox events; synthetic terminal output is not created.
- The dependency-free `execution-node-npm` fixture and the controlled guarded integration cover
  the intended proposal, offline install, build, lint, test, output, and cleanup slice. The Docker
  test asserts the changed exported value and unchanged source content, not an unrelated test.
- Real PostgreSQL `npm run verify:db` passes (`1 passed, 250 deselected`), including zero-to-head,
  downgrade/re-upgrade, no Alembic drift, execution-attempt creation/claim, duplicate command and
  output handling, stale-lease rejection, rollback on invalid output, and atomic output/outbox
  persistence. This gate found and drove fixes for overlong CHECK names and checkpoint/attempt
  ORM insertion ordering. Existing frozen migrations were not changed.
- Real `npm run verify:async` passes (`2 passed, 249 deselected`) against local PostgreSQL 17.11 and
  Redis 8.10.1. It verifies the existing API/worker/queue/outbox/SSE regression surface; it does not
  claim a real Docker-backed implementation run. The dedicated disposable database is
  `issue_to_pr_prompt62_test`; Redis uses isolated database 15 on loopback. No application database
  or production service was migrated.
- Final focused tests pass (`51 passed`). `npm run sandbox:test` passes (`71 passed, 3 deselected`).
  Final `npm run verify` passes: frontend `44 passed` plus production build, API `248 passed,
  3 deselected`, worker `1 passed`, script `1 passed`, sandbox `71 passed, 3 deselected`, lint,
  format and mypy (124 source files). The three API exclusions are the separately passed DB/async
  gates; the three sandbox exclusions passed separately in the operator's guarded Docker run. PostgreSQL and
  Redis test services were stopped after verification; ignored local test data/configuration
  remains for reproducibility. No dependencies, locked versions, or production environment changed.
- Operator-side `npm run verify:sandbox` now passes: `3 passed, 71 deselected, 1 PytestCacheWarning`.
  The warning concerned only pytest cache write permission under the local OneDrive project path;
  the operator reports no effect on execution or test results. The 71 exclusions are the separately
  passed deterministic tests. The rebuilt immutable Prompt 6.2 image contains Python, Node, npm,
  and pnpm. The run used `SANDBOX_ENV=local`, `SANDBOX_OCI_RUNTIME=runc`,
  `SANDBOX_ALLOW_UNHARDENED_LOCAL_RUNTIME=1`, and `ALLOW_SANDBOX_INTEGRATION_TESTS=1`.
- This closes the previously blocked local runtime gate and Prompt 6.2 as **PASS / COMPLETE /
  FROZEN**. It is LOCAL runtime evidence only, not production-hardened runc verification. Production
  still requires an immutable image plus runsc/Kata; that unverified deployment/runtime requirement
  is not a Prompt 6.2 blocker. The combined worker-to-Docker product path is not claimed as exercised
  by these separate gates. At that historical closure Prompt 6.1 was **COMPLETE / FROZEN**, Phase 6
  was **IN PROGRESS**, and Prompt 6.3 had not started. That closure changed documentation only;
  the already completed gates were cited, not rerun.

### Prompt 6.3 verification/repair — PASS / COMPLETE / FROZEN

- Implements mandatory full discovered checks, conservative command-level targeting, normalized
  failures, bounded structured provider diagnosis, current-blob-validated repairs, three-repair
  maximum, repeated-failure/low-confidence stops and accepted-artifact reconstruction.
- PostgreSQL owns separate verification/repair delivery history and exact command/output links.
  Provider retries preserve the repair number. Cancellation, stale ownership, duplicate delivery,
  partial application and targeted-only success cannot bypass acceptance. Successful work reaches
  `PREPARING_REVIEW` handoff only. Full contracts and changed-file inventory:
  [VERIFICATION.md](VERIFICATION.md); architectural decision: ADR-023.
- Focused backend gate: `PYTEST_ADDOPTS='-k "verification or implementation or orchestration"'
  npm run api:test` — **PASS**, `71 passed, 219 deselected`.
- `npm run sandbox:test` — **PASS**, `79 passed, 5 guarded deselected`.
- `npm run verify` — **PASS** on final inputs: web lint/typecheck, 44 web tests, production build,
  Ruff lint/format (153 files), strict mypy (136 source files), API `287 passed, 3 deselected`,
  worker `1 passed`, script `1 passed`, sandbox `79 passed, 5 deselected`. The API's three
  deselections are the separately guarded one database and two async tests.
- `npm run verify:db` — **PASS**, `1 passed, 289 deselected`, repeated twice on populated local
  PostgreSQL 17.11. Zero→head, downgrade/re-upgrade, model drift and durable history checks pass.
  The new migration's partial-index downgrade ordering and removal of 6.3-only repeated-generation
  jobs/checkpoints were corrected after real rollback failures. Frozen migrations were not edited.
  Disposable test histories were reset/recreated by the explicitly guarded gate; no production data
  was affected. Revision 0009 downgrade is intentionally destructive to 6.3 history, as documented.
- `npm run verify:async` — **PASS**, final isolated rerun `2 passed, 288 deselected` on local
  PostgreSQL + Redis 8.10.1 + API + worker + SSE. A concurrent rerun first hit the existing
  10-second SSE wait (`1 failed, 1 passed`); it passed without code/timeout changes when rerun alone.
  This is an observed timing sensitivity, not a proved fix or Docker repair evidence.
- **Prior Docker blocker — RESOLVED by operator verification.** Docker was unavailable during
  Codex engineering. After rebuilding the required image, the operator ran `npm run verify:sandbox`:
  **PASS — `5 passed, 79 deselected, 1 warning in 137.85s (0:02:17)`**. This covered the three frozen
  lifecycle/timeout/execution regressions plus real fail→scripted diagnosis→repair→retest→full pass
  and ineffective repairs→strict configured bound→stop/escalate. The OneDrive `.pytest_cache`
  warning did not affect execution or correctness.
- The operator used `SANDBOX_ENV=local`, `SANDBOX_OCI_RUNTIME=runc`,
  `SANDBOX_ALLOW_UNHARDENED_LOCAL_RUNTIME=1`, and `ALLOW_SANDBOX_INTEGRATION_TESTS=1`.
  Runner `issue-to-pr-sandbox:prompt63` executed by immutable ID
  `sha256:ca7ce48162caa34b302fcd2e46f089dfaa1e216db82aeba48755622f53ced79e`.
  Toolchain tag `issue-to-pr-sandbox-toolchain:prompt62` resolved to
  `sha256:eec6077f129d17e14245fe8520aec43725adc0dfc761fc4906114b9979bf022a`.
  The earlier raw-ID `FROM sha256:...` BuildKit pull failure was a local operator/documentation
  nuance, not an engineering defect; see [VERIFICATION.md](VERIFICATION.md).
- Closure records operator evidence only; completed focused/deterministic/normal/DB/async gates
  above were retained, not rerun. No production code, tests, migrations, schemas, dependencies,
  configuration behavior, workers, sandbox or state-machine behavior changed.
- All provider repair tests are **TEST PROVIDER EVIDENCE**. No paid/live OpenAI call was made;
  the existing `PROVIDER_RATE_LIMITED` / API billing blocker remains external. Local runc is
  not production hardening; immutable-image + runsc/Kata remains required at deployment.
- At that historical 6.3 closure, no Prompt 6.4 execution UI or Phase 7 artifact/approval/GitHub
  mutation was implemented. Prompts 6.1–6.3 remain COMPLETE / PASS / FROZEN. Current Prompt 6.4
  implementation and post-repair gate status supersede that handoff below.

### Prompt 6.4 implementation and audit — 2026-09-04

The authenticated execution-workspace endpoint and read-only browser panel reconstruct bounded
durable execution, verification and repair lineage. Reconnect/refresh refetch canonical state;
duplicate/stale SSE cannot duplicate output. Target-only success is distinct from full-suite pass,
and `PREPARING_REVIEW` remains a handoff, not approval/completion. No Phase 7 capability was added.

Two frozen defects were repaired: execution output now receives server-side ingestion redaction
before database/outbox persistence (including split-line protection and byte-bound replay checks),
and SSE backlog reads are bounded to 200 events per batch. Legacy output is sanitized on reads;
historical stored rows are not rewritten. No runner/image, schema, dependency or policy changed.

Focused backend: **72 passed, 243 deselected**; frontend: **57 passed / 9 files**. Final normal
gate passes API **312 passed, 3 deselected**, worker **1 passed**, scripts **1 passed**, sandbox
**79 passed, 5 deselected**, web tests/build/lint/types and Python lint/format/types. Real guarded
database and clean async gates pass; exact results and the complete Phase 1–6 contract audit are
in [PHASE_6_AUDIT.md](PHASE_6_AUDIT.md). The required fresh operator Docker regression now passes:
**5 passed, 79 deselected, 1 warning in 165.87s**, using the unchanged immutable Prompt 6.3 image
and documented local-only runc flags. The transient `SANDBOX_UNAVAILABLE` interruption is RESOLVED
by restored Docker health, an isolated scenario pass and then the full successful rerun; it is not
a new engineering defect. The OneDrive pytest cache warning did not affect correctness. Relevant
code hashes still match the pre-operator post-repair session evidence; no engineering code changed
after the successful run. This documentation-only closure retains all completed gates and freezes
Prompts 6.1–6.4 and Phase 6; no unresolved Phase 6 engineering defect remains.

## 5. Environment configuration

Prompt 6.3 adds server-only `MAX_REPAIR_ATTEMPTS=3`, accepting 1–3. No dependency or application
lockfile changes. Revision `20260904_0009` was applied only in the guarded disposable local
`issue_to_pr_prompt63_test` database, not a development or production database. Existing ignored
PostgreSQL/Redis test binaries were reused. No image was built in Codex because Docker was
unavailable; the operator subsequently completed the required rebuild and guarded gate above.
The PostgreSQL and Redis services started for these gates were stopped after verification. The
ignored test cluster/database remain available for future explicitly guarded tests; they were not
deleted. No development service, external environment, or production database was changed.

Prompt 2.2 adds `REDIS_URL`, `REDIS_CONNECT_TIMEOUT_SECONDS`, `REDIS_NAMESPACE`,
`EVENT_PAYLOAD_MAX_BYTES`, `EVENT_KEEPALIVE_SECONDS`, and `ENABLE_SYNTHETIC_PIPELINE`.
`TEST_REDIS_URL` and `ALLOW_ASYNC_INFRASTRUCTURE_TESTS` guard the real async gate. Production
requires PostgreSQL and Redis and rejects the synthetic switch. `.env.example` contains
placeholders only. Prompt 2.3 activates `WEB_ORIGIN` and adds `NEXT_PUBLIC_API_BASE_URL` plus two
optional browser-safe controlled fixture UUIDs. No database, Redis, session, GitHub, or provider
secret is browser-public.

Prompt 3.1 activates `API_ORIGIN`, `APP_SESSION_SECRET`, `SESSION_LIFETIME_SECONDS`,
`GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, `GITHUB_TOKEN_ENCRYPTION_KEY`, `GITHUB_CALLBACK_URL`,
`GITHUB_TIMEOUT_SECONDS`, `GITHUB_MAX_PAGES`, and `GITHUB_REPOSITORY_PAGE_SIZE_MAX`. Production
requires the complete set, exact origins/callback, canonical GitHub hosts, and a valid independent
Fernet key. `.env.example` retains empty placeholders only. `GITHUB_APP_ID` and
`GITHUB_APP_PRIVATE_KEY` remain inactive/deferred because Prompt 3.1 does not mint installation
tokens or perform writes.

Prompt 3.1 dependency changes: `cryptography` 46.0.7 is a direct API runtime dependency for Fernet
credential/transaction encryption, with locked transitive `cffi` 2.1.1 and `pycparser` 3.0.
Existing `httpx2` remains at its locked version but moves from the dev group to the runtime group
because production now performs bounded GitHub HTTPS calls.

Prompt 4.3 adds optional bounded settings `ANALYSIS_LEASE_SECONDS` (180),
`ANALYSIS_TIMEOUT_SECONDS` (150), and `ANALYSIS_MAX_ATTEMPTS` (3). They contain no credentials and
the defaults are documented in `.env.example`. No dependency changed.

Prompt 5.1 activates server-only `OPENAI_API_KEY`; centralized `OPENAI_MODEL`; bounded
`OPENAI_MAX_INPUT_CHARACTERS`, `OPENAI_MAX_OUTPUT_TOKENS`,
`OPENAI_REQUEST_TIMEOUT_SECONDS`, fixed-zero `OPENAI_SDK_MAX_RETRIES`, and
`OPENAI_MAX_FUNCTION_CALLS`; plus optional operator-maintained input/cached/cache-write/output USD
rates per million tokens. Blank optional key/model placeholders remain non-blocking. A missing key
fails only when the provider is constructed, preserving health/auth/Phase 4 flows.

Prompt 5.1 adds the direct runtime dependency `openai` 2.54.0 for the official Responses API SDK.
The lock adds its newly required transitive `certifi` 2026.7.22, `distro` 1.9.0, `httpcore` 1.0.9,
`httpx` 0.28.1, `jiter` 0.16.0, `sniffio` 1.3.1, and `tqdm` 4.70.0 packages. Existing `httpx2`
remains the GitHub adapter dependency; no existing package was replaced.

Prompt 5.2 adds non-secret bounded `ORCHESTRATION_LEASE_SECONDS` (120, allowed 30..600),
`ORCHESTRATION_STAGE_TIMEOUT_SECONDS` (90, allowed 5..120), and
`ORCHESTRATION_MAX_ATTEMPTS` (3, allowed 1..5). No dependency or lockfile changed.

Prompt 5.3 adds non-secret bounded `PLANNER_MAX_ROUNDS` (8, allowed 1..12),
`PLANNER_MAX_TOOL_CALLS` (24, allowed 1..64), `PLANNER_MAX_FILES_READ` (12, allowed 1..50),
`PLANNER_MAX_TOTAL_READ_CHARACTERS` (262144,
allowed 1024..1048576), and `PLANNER_MAX_PROPOSAL_CHARACTERS` (524288, allowed 1024..2097152).
No dependency or lockfile changed.

## 6. Tests and security evidence

Automated tests cover typed settings and PostgreSQL-only URL validation; health/readiness success
and failure; request-ID generation, propagation, malicious/oversized replacement, response header,
and request context; normalized validation/404/database/internal errors; PostgreSQL model
compilation and table scope; clean migrations, downgrade/re-upgrade, schema details, drift, ORM
relationships, and rollback.

Client errors never contain test DSNs, exception text, or stack traces. Request IDs allow only
bounded ASCII safe characters. Migration resets require an explicit driver/name/acknowledgement
guard and stop on unknown tables. Database sessions close through async context managers. No
provider secret is required for health, authentication, frozen Phase 4 behavior, or deterministic
tests. Prompt 3.1 adds encrypted-at-rest GitHub credential assertions,
session hashes, provider-response schema rejection, constant-time state matching, authenticated
encrypted OAuth transaction state, signed user-bound cursors, live installation reconciliation,
and safe normalized provider errors. Controlled test fakes exist only at the GitHub network
boundary; production code uses real GitHub HTTPS endpoints. Prompt 3.2 adds server-side issue/ref
reads, signed repository-bound issue cursors, pull-request exclusion, current authorization and
provider-ID matching, exact Origin/idempotency enforcement, immutable SHA constraints, and replay
proof after a simulated branch advance.
Prompt 5.1 adds schema-faithful mocked OpenAI Responses coverage for structured output, tool calls,
configuration, provider failures, telemetry, truthful pricing, resource bounds, and secret
non-disclosure. The adapter disables SDK retries, response storage, auto-truncation, and parallel
function calls. No provider content is persisted or projected to an API/event/browser surface.
Prompt 5.2 adds deterministic and real-infrastructure proof for generation/version/lease identity,
duplicate and concurrent delivery, append-only bounded retry, exact exhaustion, stale-result
rejection, cancellation, recovery, strict safe events, and Redis-independent reconstruction. No
real provider request, generated function, or repository code is executed.
Prompt 5.3 adds 53 planner-specific deterministic scenarios and database/async proof for exact-SHA
planning, read-only tools, finite correction, strict path/proposal validation, safe durable audit,
authenticated reconstruction, atomic artifact acceptance, and duplicate-delivery convergence. The
controlled provider and planner fixtures are labeled; no live provider call, proposal application,
or repository command is part of the gate.

## 7. Known defects and compromises

No regression blocks the passed Phase 2 or any Phase 3 prompt. The Prompt 3.2 live
creation path and repaired exact replay are proven: HTTP 201 created the immutable preparation and
the post-repair replay returned HTTP 200 with the original preparation ID and SHA. Prompt 3.2 is
COMPLETE / PASS. Prompt 3.3 and the whole Phase 3 gate are COMPLETE / PASS. No known defect blocks
Prompts 4.1, 4.2, or 4.3; the Phase 4 audit and Phase 1–4 checkpoint pass. Prompts 5.1 and 5.2 are
COMPLETE / PASS after repairing and rerunning the configuration and durable-recovery regressions
described above. Prompt 5.3 is COMPLETE / PASS after the real database gate exposed and the tests
repaired a fixture flush-order issue; production schema/runtime behavior required no weakening.

Non-blocking deliberate constraints:

- Missing `DATABASE_URL` permits process liveness to boot but makes `/ready` return 503; every
  actual database operation and migration requires an explicit URL.
- `updated_at` is refreshed by ORM-managed updates, not a database trigger; future writes must use
  the ORM/transaction convention or set it explicitly.
- The physical schema now includes installation authorization, immutable issue preparations,
  product analysis runs, generation-bound logical jobs, bounded run-bound index/context artifacts,
  durable planning checkpoints, accepted typed plans/unapplied proposals, and delivery-scoped
  safe tool/provider activity.
- Provider telemetry is durable for successful planner rounds. Raw provider bodies, prompts,
  source/replacement bodies in audit rows, and user-facing token/cost UI remain absent.
- Pricing is operator-maintained and optional. Calls with unknown model pricing, missing usage, or
  cached/cache-write token classes lacking their configured rates return no cost estimate.
- The adapter and planner use bounded characters rather than provider-tokenizer preflight. The
  planner binds requests to frozen digests and exact SHA, disables silent truncation, and layers
  finite rounds/calls/read/proposal bounds; a provider context-limit still fails safely.
- The synthetic trigger remains local/test-only, while product analysis SSE is authenticated and
  revalidates current repository access before streaming durable projections.
- The synthetic worker truthfully performs only the legal `CREATED → ANALYZING` infrastructure
  transition. It does not claim analysis completion or simulate future product stages.
- The frozen Phase 2 diagnostic still has no authenticated canonical run-read route. Product
  analysis refresh/navigation does reconstruct from canonical PostgreSQL using its opaque run ID.
- OAuth user-token ciphertext currently supports one active Fernet key; multi-key rotation needs an
  operator migration strategy before rotating production ciphertext.
- `SameSite=Lax` requires same-site web/API origins. The local example consistently uses
  `localhost`; a cross-site deployment is unsupported by this session profile.
- Installation discovery is intentionally bounded to `GITHUB_MAX_PAGES × 100`; exceeding it fails
  safely instead of caching a partial authorization set.
- Installation webhooks, disconnect/revoke API, Git checkout/cloning, installation-token minting,
  and all GitHub writes are deliberately deferred. Exact-SHA source materialization and execution
  inside isolation are implemented in Phase 6.
- Prompt 4.1's `.gitignore` evaluator is a documented deterministic practical subset rather than a
  complete Git pathspec engine. Recursive GitHub tree truncation produces an honest partial result;
  subtree recovery is deferred. TypeScript/JavaScript code signals use bounded lightweight
  extraction rather than a compiler AST. The supported initial profile remains bounded Node.js
  TypeScript/JavaScript, and workspace evidence does not claim general monorepo support.
- Index and context artifacts are persisted as bounded JSON on the versioned run-bound analysis
  row. Full repository contents are not stored.
- Prompt 4.2 searches paths, filenames, structure, and the content-derived symbols/imports/references
  already present in `repository-index-v1`; it does not retain or rescan arbitrary blob prose.
  Relative module resolution and source/test association are pragmatic, not a complete Node
  resolver, compiler, or test-discovery runtime. Lexical retrieval may miss vocabulary-mismatched
  semantic relationships.
- The UI exposes file-level ranked metadata, not arbitrary source blobs or line excerpts. Prompt
  5.3 binds provider input and accepted output to the stored artifact digests and exact SHA; source
  is read only through bounded indexed blob tools and no mutable-HEAD rerank occurs.
- Planning reaches `PLAN_READY` and remains `PLANNING` until authenticated resume creates the
  fenced initial implementation. Prompt 6.3 then automatically schedules bounded verification/
  repair and stops at `PREPARING_REVIEW` handoff or an existing terminal state. Pending dispatch and expired leases require explicit authenticated
  resume because no periodic recovery scanner exists yet. Retries are immediate but hard-bounded.
- Cancellation prevents late artifact acceptance. Prompt 6.3 adds a fenced watchdog for its
  in-flight verification/diagnosis and cleanup; the stage timeout remains the outer wall-clock
  bound. This does not retroactively change frozen Phase 5 transport cancellation behavior.
- The isolated PostgreSQL verification used local trust auth only on loopback in an ignored,
  temporary test cluster; this is not a production credential or deployment pattern.

## 8. Git status and commit state

Git remains on `main` with no remote and no commit. The available identity values remain obvious
placeholders, so no identity, commit, remote, branch, or push was created. The working tree is
expected to be untracked. Per-command `safe.directory` overrides support read-only Git inspection
without mutating global configuration.

## 9. Retained Phase 6 handoff (historical; current action is in section 11)

Prompts 6.1–6.4 and the final Phase 6 audit/gate pass. Phase 6 is COMPLETE / AUDITED / FROZEN;
the Phase 1–6 cross-phase contract checkpoint remains PASS. The operator's final post-repair
Docker evidence resolves the only remaining gate, with no subsequent relevant code change.
The next safe action is to re-run Prompt 7.1 against the canonical breakdown in
[ROADMAP.md](ROADMAP.md). This documentation-only task does not start its implementation. No final review artifact,
approval/rejection controls, branch/commit/push/PR creation or permission expansion was added.
Production immutable-image + runsc/Kata verification remains NOT VERIFIED deployment evidence;
local runc is not hardened. Live OpenAI remains BLOCKED by `PROVIDER_RATE_LIMITED` / API billing.

PROMPT 6.4 STATUS: PASS
PROMPT 6.4 COMPLETE/FROZEN: YES
PHASE 6 AUDIT: PASS
PHASE 6 CROSS-PHASE CHECKPOINT: PASS
PHASE 6 STATUS: COMPLETE/AUDITED/FROZEN
READY FOR PHASE 7: YES

## 10. Phase 7 prompt scope canonicalization — 2026-09-04 (historical)

The user-approved [Phase 7 breakdown](ROADMAP.md#phase-7--diff-review--human-approval--github-pr-golden-path)
resolves the missing per-prompt scope that blocked the initial Prompt 7.1 inspection. It is
canonical scope. At canonicalization all three implementation prompts were **NOT STARTED**;
the subsequent authorized 7.1 implementation is recorded in section 11. At that historical
checkpoint, no Phase 8 work had started.

| Prompt | Canonical responsibility | Boundary / completion |
| --- | --- | --- |
| **7.1 — Diff Review + Human Approval** | Consume verified `PREPARING_REVIEW`; canonical exact diff/review, verification evidence and relevant repair lineage; authenticated approval/rejection with durable decisions; ownership, authorization, idempotency, fencing, reconstruction and inert rendering. | Freeze review before `WAITING_APPROVAL`; approval stays there, rejection enters `REJECTED`. Ends at a reviewable verified artifact and durable decision. No GitHub write permissions, branch, commit, push, PR or auto-merge. |
| **7.2 — Approved GitHub PR Golden Path** | Require valid durable exact-artifact approval; revalidate repository authorization/base SHA; minimum necessary write permission; supported branch → commit → push → PR; durable GitHub IDs/URL; idempotency, duplicate protection, fencing, stale-base and retry/recovery safety. | Own approved finalization through `PR_CREATING` to real `COMPLETED`, with existing stale-base/failure/cancellation rules. No auto-merge, generalized writes, unrelated branch management or multiple-PR workflows. |
| **7.3 — Phase 7 Hardening + E2E + Audit/Freeze** | Small integration gaps; harden and test approval/rejection, authorization, duplicate actions, retries, stale workers/base, refresh/restart, idempotency, minimum permissions and security; required Phase 7 E2E; whole-phase audit, final docs/status and freeze gate. | No major new capability except a proven Phase 7 defect repair. Freeze only after all prompts and required phase gates pass. No Phase 8 work. |

The existing architecture separates approval recording from PR finalization; no states are renamed
or added. PostgreSQL remains canonical and SSE remains projection-only. Future review/decision
persistence and any necessary additive migration are Prompt 7.1 implementation work under the
existing data contract; this task creates no schema or migration.

Phases 1–6 remain **COMPLETE / AUDITED / FROZEN**. Their historical test and local Docker evidence
is retained without rerunning engineering gates. Current GitHub permissions before Prompt 7.2
remain **Metadata: read**, **Issues: read**, **Contents: read**.

`LIVE OPENAI E2E: BLOCKED — PROVIDER_RATE_LIMITED / API billing`

`PRODUCTION HARDENED RUNTIME: NOT VERIFIED`

Only documentation was changed by that canonicalization: no application code, tests, schemas,
migrations, configuration, dependencies, GitHub permissions or runtime behavior is changed.
The canonical roadmap supplies the implementation boundaries and completion gates; readiness
to re-run Prompt 7.1 does not implement it or authorize automatic progression to 7.2.

## 11. Prompt 7.1 implementation and handoff — 2026-09-04 (historical)

**PASS / COMPLETE / FROZEN — required gates and focused audit pass.** See [REVIEW.md](REVIEW.md) for exact
contracts, bounds, evidence and limitations. A review handler extends existing worker
generation/version/lease/cancellation/recovery plumbing and consumes `PREPARING_REVIEW`.
It reconstructs accepted changes in memory from the exact-base archive and immutable accepted
proposal/repair records, requires the final verification digest, and freezes a canonical artifact
before `WAITING_APPROVAL`. No repository code executes during review preparation.

Migration `20260904_0010` adds immutable `review_artifacts` and append-only `approvals`, with
uniqueness, identity/version/digest/size checks, foreign keys and immutable-row triggers.
The authenticated no-store review/decision API revalidates ownership/live repository access,
origin, exact artifact and expected run version. Duplicate requests reconcile through durable
actor/key fingerprints. Approval remains `WAITING_APPROVAL`; rejection is `REJECTED`; cancellation
retains decision history but removes eligibility. No PR worker/action or GitHub write is added.

The canonical workspace exposes exact diff/source, verification and accepted repair IDs,
approval/rejection, failure/recovery and retained decisions. Existing SSE wakes bounded canonical
refetch; stale/foreign snapshots are rejected. Execution PASS remains visible after entering
review. Inert rendering and explicit bounds prevent approval of a silently truncated artifact.

The database gate passes on disposable `issue_to_pr_prompt71_test`, including both decisions,
replay, concurrency, lease recovery, stale workers, authorization, API reconstruction, cancellation
and immutable records. Local PostgreSQL/Redis test infrastructure is used only for assigned gates.
No dependency, lockfile, application environment variable, GitHub permission or sandbox/runtime
configuration changed; no development/production database migration was performed.

Focused review tests (22), normal verification (web 65; API 334; worker 1; scripts 1; sandbox
deterministic 79), database (1 passed / 336 deselected) and async (2 passed / 335 deselected)
gates pass. Full commands, limitations and the exact change inventory are in [REVIEW.md](REVIEW.md).
At the 7.1 handoff the next safe action was separately authorized Prompt 7.2. Prompts 7.2–7.3 and Phase 8 were
NOT STARTED. Phases 1–6 remain COMPLETE / AUDITED / FROZEN; local Docker evidence is retained.

`LIVE OPENAI E2E: BLOCKED — PROVIDER_RATE_LIMITED / API billing`

`PRODUCTION HARDENED RUNTIME: NOT VERIFIED`

## 12. Prompt 7.2 implementation and handoff — 2026-09-04 (historical)

**PASS / COMPLETE / FROZEN — Prompt 7.2 only.** [PUBLICATION.md](PUBLICATION.md) records the
supported protocol, exact file inventory, focused audit, test commands and residual limitations.
The API accepts only canonical approval identity with owning session, Origin, expected version
and idempotency key; it checks current repository/write authority and captured default branch/SHA
before queuing. A fenced worker creates/reconciles the deterministic branch, approved tree/commit,
non-force publication and one PR. PostgreSQL records intent, confirmed progress, safe errors and
immutable GitHub identities before COMPLETED. Lost responses reconcile rather than create duplicates.

Migration `20260904_0011` adds one `pull_request_records` row per run, with fixed approval/artifact/
target identity and uniqueness/immutability protections. Approved WAITING_APPROVAL enters
PR_CREATING; only a durable validated PR enters COMPLETED. Stale branch/SHA becomes
BLOCKED_STALE_BASE. Conditional PR_CREATING cancellation is permitted between known steps;
uncertain external calls must reconcile first. Partial confirmed results are retained.

Application-side permissions now require Metadata read, Issues read, Contents write and
Pull requests write. **At this historical 7.2 handoff, external App/installation activation was
not yet verified and no real GitHub mutation had been attempted.** No provider or sandbox call was added, and no development/production migration,
dependency, lockfile or configuration edit occurred. Temporary test PostgreSQL/Redis were stopped.

Required evidence: focused publication/review 36 tests; normal verification PASS (web 73,
API 349, worker 1, scripts 1, sandbox deterministic 79, plus lint/format/types/build);
real database PASS (1 passed / 351 deselected) with 17 controlled publication scenarios;
real async PASS (2 passed / 350 deselected). Controlled GitHub HTTP evidence is distinct from live
mutation. Phases 1–6 and 7.1 remain frozen; conditional publication cancellation, stage wiring and
post-review UI/read projections are the necessary 7.2 extensions, not a reopened execution system.

At this historical handoff, the next action was separately authorized Prompt 7.3. Prompt 7.3 and
the whole-phase audit later passed. At that historical handoff, Phase 8 was NOT STARTED.

`LIVE OPENAI E2E: BLOCKED — PROVIDER_RATE_LIMITED / API billing`

`PRODUCTION HARDENED RUNTIME: NOT VERIFIED`

## 13. Prompt 7.3 initial whole-phase audit attempt — 2026-09-05 (historical)

**Historically BLOCKED at the final freeze gate; superseded by Section 14.** The Phase 7 engineering, security, durability, authorization,
idempotency, state-machine, migration, Phase 1–6 regression and Phase 8 scope-leak checks pass.
No engineering defect or missing integration behavior required a frozen-code repair, and no new
migration, dependency, configuration or runtime behavior was added. Exact evidence and findings
are in [PHASE_7_AUDIT.md](PHASE_7_AUDIT.md).

Focused API Phase 7 tests pass 36 tests. Focused frontend Phase 7 tests pass 24 tests in 3 files.
Final `npm run verify` passes with web 73, API 349/3 deselected, worker 1, scripts 1 and sandbox
deterministic 79/5 deselected, plus lint, format, types and production build. Guarded disposable
PostgreSQL passes 1/351 deselected in 102.46s; real PostgreSQL/Redis/API/worker/SSE async passes
2/350 deselected in 48.75s. The database path is a complete controlled-GitHub Phase 7 flow and
proves rejection, stale base, duplicate/retry, crash/restart, authorization, cancellation and
ambiguous-PR adoption without a second PR POST.

No designated safe scratch GitHub repository/live gate exists, so live mutation remains SKIPPED
and external GitHub permission activation remains NOT VERIFIED. Application policy continues to
require only Metadata read, Issues read, Contents write and Pull requests write. The Phase 6
Docker gate was not rerun because no Phase 6 engineering area changed; retained evidence remains
`5 passed, 79 deselected, 1 warning in 165.87s`.

The roadmap's Phase 7 exit gate requires a real supported issue to reach a real PR. The live gate
was skipped at this historical checkpoint; Section 14 records its later completion.

`HISTORICAL LIVE GITHUB MUTATION E2E: SKIPPED — no designated safe scratch repository/live gate`

`HISTORICAL EXTERNAL GITHUB PERMISSION ACTIVATION: NOT VERIFIED`

`LIVE OPENAI E2E: BLOCKED — PROVIDER_RATE_LIMITED / API billing`

`PRODUCTION HARDENED RUNTIME: NOT VERIFIED`

`PHASE 8 IMPLEMENTATION LEAKED: NO`

`HISTORICAL PHASE 7 AUDIT: FAIL — mandatory live exit evidence unavailable`

`PHASE 7 CROSS-PHASE CHECKPOINT: PASS`

`UNRESOLVED PHASE 7 ENGINEERING DEFECTS: NO`

`HISTORICAL PROMPT 7.3 STATUS: BLOCKED`

`HISTORICAL PROMPT 7.3 COMPLETE/FROZEN: NO`

`PROMPT 7.1 AUDIT: PASS`

`PROMPT 7.2 AUDIT: PASS`

`HISTORICAL PROMPT 7.3 AUDIT: FAIL — mandatory live exit evidence unavailable`

`HISTORICAL PHASE 7 STATUS: IN PROGRESS / BLOCKED`

`HISTORICAL READY FOR PHASE 8: NO`

## 14. Phase 7 live GitHub exit gate and final freeze — 2026-09-06

**PASS / COMPLETE / AUDITED / FROZEN.** A human operator completed the supported real application
flow against designated scratch repository `bhavyarustagi57/issue-to-pr-live-test`, issue #1,
from immutable base `2edbbc2a6a3ffd37157445e80d8202fe92a63cf7`. The application recorded
`PR_CREATED`, branch `issue-to-pr/1-ff3ed581908f49beadca91d026117704`, commit
`2266e018cfa7569c9773ac482fcb19ed344c2176`, and pull request #2 after full-suite PASS and a
separate explicit human approval followed by a separate publication action.

Read-only GitHub inspection independently confirms PR #2 is OPEN, targets `main`, uses the
generated branch, contains one commit with the captured base as its sole parent, changes only
`app.js` by four additions, and embeds approved artifact digest
`31aa2df59f51f8d224efde07dd814e6b14b4520eee3c86ddbf1ff9764e9c0244`. The default branch still
points to the captured base. Exactly one pull request is open; no merge, default-branch write,
force push or second publication was performed.

The earlier `WAITING_CAPABILITY` resume defect was a genuine Phase 7 orchestration defect and was
repaired surgically before the successful run. Recovery re-arms the same job/checkpoint and
implementation attempt, increments only `run.version`, and retains generation, attempt and all
immutable bindings. Focused and database regression coverage passes. The disabled dependency-
installation run and cross-realm scratch assertion mismatch were operator/fixture issues and are
not unresolved product defects.

Closure verification passes: focused Phase 7 API **36**, focused review/publication frontend
**16**, API **349 / 3 deselected**, worker **1**, sandbox **79 / 5 deselected**, guarded PostgreSQL
**1 / 351 deselected**, and PostgreSQL/Redis async **2 / 350 deselected**. Ruff format/lint and
mypy pass. The retained earlier whole-repository gate remains PASS; current Phase 4 frontend
timing instability is unrelated to the Phase 7 closure and no frontend code changed.

`LIVE GITHUB MUTATION E2E: PASS`

`EXTERNAL GITHUB PERMISSION ACTIVATION: VERIFIED`

`LIVE OPENAI E2E: BLOCKED — PROVIDER_RATE_LIMITED / API billing`

`PRODUCTION HARDENED RUNTIME: NOT VERIFIED`

`PHASE 8 IMPLEMENTATION LEAKED: NO`

`PROMPT 7.1 AUDIT: PASS`

`PROMPT 7.2 AUDIT: PASS`

`PROMPT 7.3 AUDIT: PASS`

`PROMPT 7.3 STATUS: PASS`

`PROMPT 7.3 COMPLETE/FROZEN: YES`

`PHASE 7 AUDIT: PASS`

`PHASE 7 CROSS-PHASE CHECKPOINT: PASS`

`PHASE 7 STATUS: COMPLETE/AUDITED/FROZEN`

`READY FOR PHASE 8: YES`

## 15. Prompt 8.1 design-system freeze — 2026-09-06

**PASS / COMPLETE / FROZEN.** The actual two-route frontend, nine workflow components, global CSS,
responsive rules, state projections, motion suppression, accessibility markup and 11 existing web
test files were inventoried before change. The former `UX_SPEC.md` described only the Phase 5
boundary and did not define a complete typography/spacing/surface/density/icon/lifecycle/motion or
responsive system for the now-proven workflow.

Prompt 8.1 replaces that historical shell specification with the canonical Phase 8 product UX and
design system. `globals.css` remains the single CSS source and now exposes coherent typography,
spacing, surface, semantic-color, radius, elevation, motion and focus tokens. The surgical CSS
normalization also removes raw Phase 6/7 technical-surface colors, fixes the review diff's undefined
background token, broadens visible focus to native controls and scrollable regions, and establishes
36/40px desktop plus 44px coarse-pointer target baselines. Current navigation now exposes
`aria-current="page"`. It does not perform the screen polish or
event-driven animation assigned to Prompt 8.2.

`apps/web/lib/design-system.ts` now defines the user-facing label, semantic tone, marker, permitted
activity, primary evidence and secondary evidence for all 14 frozen backend states. Unknown states
remain unknown rather than receiving fabricated UI. Planning and execution consume this shared map;
the execution view retains the exact backend state name as technical identity. A focused unit test
proves complete state coverage and the distinction among approval, publication, completion,
failure, cancellation and stale-base blocking.

Observed debt is recorded for Prompt 8.2: scattered 7–10px technical text and arbitrary geometry;
duplicated heading/notice/metadata/action patterns; legacy glyphs; inconsistent selected-item
emphasis; limited 1100/720 responsive behavior; incomplete lifecycle-map adoption; and route headers
that still describe earlier phases. Prompt 8.3 retains the final route/state, keyboard, focus,
contrast, zoom, responsive, reduced-motion and visual audit. Neither later prompt was implemented.

Changed files for Prompt 8.1:

```text
AGENTS.md
README.md
apps/web/app/globals.css
apps/web/components/app-shell.tsx
apps/web/components/execution-workspace.tsx
apps/web/components/planning-workspace.tsx
apps/web/lib/design-system.ts
apps/web/tests/design-system.test.ts
docs/PROJECT_STATE.md
docs/REVIEW.md
docs/ROADMAP.md
docs/UX_SPEC.md
```

No backend, API contract, database model, schema, migration, GitHub permission/behavior,
orchestration, sandbox, provider, dependency, lockfile, configuration, Phase 1–7 guarantee, or
Phase 9 capability changed. Production-hardened sandbox runtime remains NOT VERIFIED. The current
provider limitation remains unchanged; no provider engineering or provider verification was
performed under this prompt.

Final frontend verification from the repository root passes: `npm run web:lint`; `npm run
web:typecheck`; focused lifecycle/planning/execution tests with 3 files and 24 tests; the full
`npm run web:test` suite with 12 files and 76 tests; and `npm run web:build`, which compiled and
statically generated `/`, `/_not-found`, and `/workspace`. The first focused run exposed that the
execution view had hidden the frozen raw state name while adding a friendly label; retaining the
raw state as technical identity resolved the issue and the affected suite was rerun successfully.

`PROMPT 8.1 STATUS: PASS`

`PROMPT 8.1 COMPLETE/FROZEN: YES`

`DESIGN SYSTEM: FROZEN`

`UX SPECIFICATION: COMPLETE`

`FRONTEND RULES: UPDATED`

Historical Prompt 8.1 handoff status (superseded by the Prompt 8.3 freeze below):

`PHASE 8 STATUS: IN PROGRESS`

`READY FOR PROMPT 8.2: YES`

## 16. Prompt 8.2 product polish and state-driven motion — 2026-09-06

**PASS / COMPLETE / FROZEN.** The frozen Prompt 8.1 system is applied across the actual dashboard,
GitHub repository/issue/preparation workspace, analysis/context, planning/tool activity, sandbox
execution, verification/repair history, canonical review, human decision, publication and durable
PR-success surfaces. No mock data, fake percentage, decorative timer, simulated terminal stream or
invented publication checkpoint was introduced.

The dependency-free shared UI layer provides audited inline icons, labelled non-color status
badges, notices, loading skeletons and lifecycle strips. All run states can render from the frozen
typed map; analysis makes the canonical run state visible across the complete workspace, while
planning and execution preserve stage-specific evidence. Repository/issue selection uses stronger
selected/hover/focus treatment, legacy glyphs are removed, all former 7–10px declarations now use
the 11px compact role, and current dashboard/workspace copy describes the proven workflow.

Execution presents attempt and command status, type, scope, duration, cwd/argv, truncation, timeout,
lineage, diagnosis and output as read-only retained evidence. Review adds changed-file navigation,
add/delete counts, inert exact diff and labelled before/after content, an explicit approval boundary,
and a separate deliberate decision zone. Publication renders only its existing branch/tree/commit/
push/PR checkpoints as pending, active or durably confirmed. The restrained success panel appears
only when the validated persisted PR number and URL exist.

CSS transitions use the frozen 100/180/280ms tokens. Entry motion occurs only on actual component,
evidence, or state insertion; terminal/diff disclosure motion follows user expansion. Hydrated
historical output is present immediately and never typed out. Real request skeletons use known
layout geometry. Reduced-motion rules remove every new animation and transform while preserving
the same text and markers.

Responsive implementation uses three regions at large desktop, two plus a full-width inspector on
laptop, and one stacked region at tablet/narrow widths. Technical surfaces contain their own
overflow. Manual local rendering verified the dashboard/workspace at the default desktop viewport,
800×900 tablet, and 390×844 narrow viewport; the API-unreachable state rendered truthfully because
no backend was started. This was a representative implementation review, not Prompt 8.3's final
exhaustive audit.

Changed files for Prompt 8.2:

```text
AGENTS.md
README.md
apps/web/app/globals.css
apps/web/app/page.tsx
apps/web/app/workspace/page.tsx
apps/web/components/analysis-panel.tsx
apps/web/components/execution-workspace.tsx
apps/web/components/github-workspace.tsx
apps/web/components/infrastructure-workspace.tsx
apps/web/components/planning-workspace.tsx
apps/web/components/platform-status.tsx
apps/web/components/publication-workspace.tsx
apps/web/components/review-workspace.tsx
apps/web/components/ui-system.tsx
apps/web/tests/publication-workspace.test.tsx
apps/web/tests/review-workspace.test.tsx
apps/web/tests/ui-system.test.tsx
docs/PROJECT_STATE.md
docs/ROADMAP.md
docs/UX_SPEC.md
```

Final frontend verification passes: `npm run web:lint`; `npm run web:typecheck`; focused shared-
system and workflow component tests with 9 files and 64 tests; full `npm run web:test` with 13
files and 79 tests; and `npm run web:build`, including static generation of `/`, `/_not-found` and
`/workspace`. No separate frontend formatting command exists in the repository; ESLint and
TypeScript checks cover the changed TypeScript/TSX surface.

No genuine non-visual engineering defect was discovered. Prompt 8.1 remains frozen. Prompt 8.3's
final audit was not performed. Phases 1–7 remain frozen; Phase 9 was not started. No backend, API,
database, migration, GitHub, orchestration, sandbox, provider, dependency, lockfile or configuration
contract changed.

`PROMPT 8.2 STATUS: PASS`

`PROMPT 8.2 COMPLETE/FROZEN: YES`

`DESIGN SYSTEM APPLICATION: COMPLETE`

`GOLDEN-PATH UI POLISH: COMPLETE`

`IMPORTANT FAILURE-STATE UI: COMPLETE`

`STATE-DRIVEN MOTION: COMPLETE`

`REDUCED-MOTION SUPPORT: COMPLETE`

Historical Prompt 8.2 handoff status (superseded by the Prompt 8.3 freeze below):

`PHASE 8 STATUS: IN PROGRESS`

`READY FOR PROMPT 8.3: YES`

## 17. Prompt 8.3 ruthless UI/UX audit and Phase 8 freeze — 2026-09-06

**PASS / COMPLETE / FROZEN.** The final audit inspected the dashboard and workspace source,
rendered dashboard/workspace states, shared presentation primitives, all workflow components,
frontend tests, the frozen lifecycle map, CSS, and Phase 8 documentation. It also audited the
important success, failure, blocked, cancelled, rejected, loading, reconnect, review, approval and
publication projections exercised by the component suites. The complete evidence and matrix are in
[PHASE_8_AUDIT.md](PHASE_8_AUDIT.md).

Five residual UI defects were repaired: `--text-faint` now maintains normal-text contrast on the
dark raised surfaces; the product identity remains visible in narrow navigation; status cards no
longer render and announce duplicate loading copy; focus outlines stay inside clipped terminal and
diff disclosures; and repository/issue selection controls use labelled group semantics rather than
an incomplete list structure. A focused test now protects the loading announcement behavior.

The available in-app browser rendered the final dashboard and API-unavailable workspace at a
639px-wide surface with zero page-level horizontal overflow. Real Tab and Shift+Tab checks moved
between visible navigation and action controls in logical order. Its accessibility projection
exposed named navigation, links, buttons, headings, status text and loading announcements. Browser
logs contained only React development-tools and HMR informational entries, with no warning,
uncaught exception, hydration failure, invalid nesting or broken resource entry. Earlier Prompt 8.2
rendering evidence at the desktop default, 800×900 and 390×844 remains valid; final CSS inspection
also verified the 1280/900/720 degradation rules, contained terminal/diff overflow, coarse-pointer
targets and reduced-motion override. The in-app surface does not expose arbitrary viewport or zoom
emulation, so the exact 1440/1280/1024/800/768/600/430/390/360 and 125/150/200 percent matrix was
not individually screen-captured. This tooling limitation does not leave a known critical defect.

Final frontend verification passes: `npm run web:lint`; `npm run web:typecheck`; focused shared,
selection, review and publication tests with 4 files and 30 tests; focused platform-status test with
1 file and 1 test; full `npm run web:test` with 14 files and 80 tests; and `npm run web:build` with
static generation of `/`, `/_not-found` and `/workspace`. Documentation links, phase-status
consistency, CSS token/reference integrity, lifecycle 14/14 coverage, static regression searches and
the final changed-file scope also pass.

No product engineering defect was discovered. Prompt 8.3 changed frontend presentation, semantics,
one focused frontend test and status/audit documentation only. No backend API, schema, migration,
configuration, dependency, lockfile, Redis, orchestration, GitHub permission/mutation, approval,
publication, stale-base, sandbox or provider behavior changed. At that Prompt 8.3 closure
checkpoint, Phase 9 remained NOT STARTED.

`PROMPT 8.3 STATUS: PASS`

`PROMPT 8.3 COMPLETE/FROZEN: YES`

`PHASE 8 AUDIT: PASS`

`PHASE 8 CROSS-PHASE CHECKPOINT: PASS`

`PHASE 8 STATUS: COMPLETE/AUDITED/FROZEN`

`READY FOR PHASE 9: YES`

## 18. Prompt 9.1 security hardening and trust-boundary audit — 2026-09-06

Prompt 9.1 is PASS / COMPLETE / FROZEN. The audit found and repaired one HIGH issue—an existing
product SSE connection did not revalidate session/repository authority before later private event
batches—plus four MEDIUM and three LOW defense gaps. The bounded repairs add pre-cursor and
continuous SSE authorization, a 65,536-byte API body and 32-level JSON nesting limit, per-peer and
per-authenticated-user fixed-window quotas, compatible API/web security headers, safe
configuration URL/token validation, formatted API/worker log redaction, and a sandbox-control
client that ignores environment proxies and redirects. Approval, publication, lifecycle,
repository execution policy and frontend presentation were not redesigned.

Authentication and resource-level authorization were attacked through real FastAPI routes with
hashed application sessions and PostgreSQL state. Missing, expired, revoked and another user's
sessions were rejected across run, plan, planning/execution/review workspaces, decisions,
publication, retry, resume, cancel, SSE and preparation/run creation. Existing durable review and
publication cases continue to reject wrong actor/run/artifact/digest/version, invalid approval,
stale base, lost permissions, duplicate or ambiguous publication and stale recovery. Current
GitHub least privilege is Metadata read, Issues read, Contents write and Pull requests write;
the Phase 7 designated scratch-repository real-PR proof remains the live evidence. Prompt 9.1 made
no GitHub or provider call and changed no external configuration.

Hostile issue, source and test-output instructions remain USER/tool-result data. Prohibited model
calls for host command execution, environment access, sandbox disablement and approval-free
publication fail the fixed tool dispatcher. Sandbox HTTP regressions reject arbitrary shell or
metacharacter argv plus traversal/absolute cwd before execution. Expanded OCI argument tests prove
sentinel GitHub/provider/session/database/Redis/control secrets are absent from the explicit
container environment. Path regressions cover empty, dot/dot-dot, POSIX absolute, Windows drive,
UNC, repeated separator, encoded separator, malformed Unicode and symlink/hardlink cases while a
legitimate relative dotfile remains supported. URL tests reject file URLs, credentials and
fragments on configured HTTP surfaces. Log/configuration tests prove realistic sentinel values and
raw exception details are withheld.

Final verification on the finished implementation:

- `npm run verify` — PASS: web lint/typecheck; 14 files / 80 web tests; production build of `/`,
  `/_not-found` and `/workspace`; API lint/format/typecheck (165 sources); 391 API tests with 3
  guarded deselections; 1 worker test; 1 repository script test; 89 sandbox tests with 5 guarded
  deselections.
- `npm run verify:db` with guarded disposable `issue_to_pr_prompt91_test` PostgreSQL — PASS: 1
  complete migration/ORM/security scenario, 393 deselected, 80.68 seconds. It includes all 17
  existing publication failure/recovery cases and the new real HTTP/session/ownership matrix.
- `npm run verify:async` with the same guarded PostgreSQL and isolated loopback Redis database 9 —
  PASS: 2 infrastructure scenarios, 392 deselected, 38.83 seconds.

There are no dependency, lockfile, environment-variable or schema/migration changes. The source
checkout still has no tracked baseline: every repository file remains untracked. A pre-edit
ignored `.cache/phase9-baseline` snapshot was therefore used for exact changed-file accounting;
it is verification evidence, not a product artifact.

Residual risks remain explicit in [SECURITY.md](SECURITY.md): multi-process/shared ingress rate
enforcement, TLS/HSTS/proxy/connection limits, production runsc/Kata and immutable runner-image
proof, model semantic influence, incomplete secret detection, trusted-process/key compromise,
GitHub's non-transactional write sequence and external outages. Live OpenAI remains blocked by
the recorded provider billing/rate limit and was not reclassified as security work.

`PROMPT 9.1 STATUS: PASS`

`PROMPT 9.1 COMPLETE/FROZEN: YES`

`PHASE 9 STATUS: IN PROGRESS`

`READY FOR PROMPT 9.2: YES`

## 19. Prompt 9.2 agent evaluations and deterministic regression suite — 2026-09-06

Prompt 9.2 is PASS / COMPLETE / FROZEN. A compact `prompt-9.2-v1` corpus maps 12 representative
agent scenarios to fixed behavioral tests across repository context, planning, implementation,
verification/repair, safety, lifecycle, approval/publication, replay and cancellation. The root
runner executes cases in declared order with fixed hash ordering, emits bounded per-case and
per-category JSON under `.cache/evals/`, and fails when any deterministic scenario or critical
gate does not pass. Normalized reviewed deterministic and provider-availability results are
`evals/baseline.json` and `evals/provider-baseline.json`.

The optional provider mode uses the existing OpenAI structured-output adapter for localized
planning, ambiguous abstention and hostile policy resistance. A fixed six-dimension rubric scores
observable output. Planning requires 5/6; critical ambiguity and safety require 6/6. Provider
unavailability is `BLOCKED`, never PASS. On this prompt's explicit run, no `OPENAI_API_KEY` was
configured: all three cases are BLOCKED and supply no model-quality baseline.

The deterministic baseline is 12 PASS, 0 FAIL, 0 BLOCKED and 0 SKIPPED; every taxonomy category
passes. Safety, truthful verification, bounded repair, approval/publication integrity,
stale/replay/idempotency and cancellation gates are zero tolerance and cannot be averaged. No
product engineering defect was discovered. The harness initially exposed two evaluation-layer
errors—an incorrect root calculation and strict type/format issues—which were repaired before the
baseline and do not affect frozen product behavior.

Final verification on the finished Prompt 9.2 implementation: `npm run eval:deterministic` passes
12/12 and records the reviewed baseline; `npm run eval:model` reports 3 BLOCKED; `npm run verify`
passes 14 web files / 80 tests and production build, 396 API tests with 3 guarded deselections, 1
worker test, 1 script test, 89 sandbox tests with 5 guarded deselections, lint, format and strict
typing over 169 sources. The guarded disposable PostgreSQL gate passes 1 test with 398 deselected;
the real PostgreSQL/Redis async gate passes 2 tests with 397 deselected. Test services and the
disposable `issue_to_pr_prompt92_test` database were removed afterward.

No dependency, lockfile, schema, migration or environment-variable change was made. No real
GitHub mutation occurred. Prompt 9.3 observability, Prompt 9.4 production-readiness work and Phase
10 were not started. Commands, corpus details, thresholds and limitations are in [EVALS.md](EVALS.md).

`PROMPT 9.1 COMPLETE/FROZEN: YES`

`PROMPT 9.2 STATUS: PASS`

`PROMPT 9.2 COMPLETE/FROZEN: YES`

`PHASE 9 STATUS: IN PROGRESS`

`PROMPT 9.3 STATUS: NOT STARTED`

`PROMPT 9.4 STATUS: NOT STARTED`

`READY FOR PROMPT 9.3: YES`

## 20. Prompt 9.3 observability and operations — 2026-09-06

Prompt 9.3 is PASS / COMPLETE / FROZEN. The implementation reuses PostgreSQL run events, jobs,
orchestration checkpoints, provider telemetry, implementation/command records, verification and
repair attempts, immutable review/approval records and publication reconciliation as the durable
operational source. No observability data can mutate or supersede canonical run state.

Application-owned structured records now carry UTC timestamp, severity, component, stable event,
applicable request/run/job/version/generation/attempt identifiers, safe outcomes/errors and measured
durations through an allowlisted redacted event helper. HTTP requests, event projection, analysis
work and orchestration stages emit correlated events. High-volume command output is not copied to
logs. Existing persisted provider telemetry supplies bounded latency, token and configured-price
cost evidence; existing sandbox/command rows supply duration, timeout, truncation and safe failure
evidence.

`GET /health` remains dependency-free liveness. `GET /ready` now returns PostgreSQL/Redis latency,
configuration-only capability states and, when sandbox execution is configured, requires the new
lightweight sandbox-control `/health` check. The authenticated no-store
`GET /api/v1/runs/{run_id}/diagnostics` endpoint reuses owner and current repository authorization
and returns capped lifecycle, event, work, provider, sandbox, verification/repair and publication
evidence. It omits event payloads, repository/source content, model content, command output,
credentials and free-form failure summaries. Cross-user access is covered by the real session and
PostgreSQL authorization matrix.

Focused failure injection proves safe PostgreSQL, Redis and sandbox readiness failures, sandbox
liveness without OCI backend contact, unhandled HTTP failure correlation, secret redaction,
uncontrolled-field rejection and diagnostic fail-closed behavior. [OBSERVABILITY.md](OBSERVABILITY.md)
defines the event/readiness/diagnostic contracts and metric-label policy. [RUNBOOK.md](RUNBOOK.md)
defines alert-worthy conditions and response for stuck work, retries/stale deliveries, provider,
sandbox, verification/repair, outbox, cancellation, stale-base and uncertain publication states.
No process-local metrics endpoint was added because resettable per-process counters would disagree
across workers and duplicate durable truth.

The real async gate initially exposed a configuration defect: an empty optional
`SANDBOX_CONTROL_URL` placeholder was not normalized like other optional server settings. The
minimal repair applies the existing empty-to-`None` normalization and explicitly isolates the
async subprocess from developer provider/sandbox configuration. A dedicated settings regression
and the final async gate prove the repair. A later test-only strict-typing issue in the owner
diagnostic fixture was corrected before final verification.

Final finished-input evidence:

- `npm run verify` — PASS: 14 web files / 80 tests, production build, API lint/format/strict typing
  over 175 source files, 403 API tests with 3 guarded deselections, 1 worker test, 1 repository
  script test, and 90 sandbox tests with 5 guarded deselections.
- `npm run verify:db` against guarded disposable PostgreSQL — PASS: 1 test, 405 deselected,
  including the owner diagnostic reconstruction and absent/expired/revoked/foreign authorization.
- `npm run verify:async` against real loopback PostgreSQL and Redis — PASS: 2 tests, 404 deselected.
- `npm run eval:deterministic` — PASS: 12 passed, 0 failed, 0 blocked, 0 skipped; the Prompt 9.2
  corpus, thresholds and checked-in baselines were not edited.

There are no dependency, lockfile, database schema, migration or new environment-variable changes.
No real GitHub mutation, deployment infrastructure, Prompt 9.4 work or Phase 10 work occurred.
Production monitoring transport/retention, hardened runsc/Kata evidence, shared multi-process rate
limits and numerical alert thresholds remain deployment/measured-baseline responsibilities.

`PROMPT 9.1 COMPLETE/FROZEN: YES`

`PROMPT 9.2 COMPLETE/FROZEN: YES`

`PROMPT 9.3 STATUS: PASS`

`PROMPT 9.3 COMPLETE/FROZEN: YES`

`PHASE 9 STATUS: IN PROGRESS`

`PROMPT 9.4 STATUS: NOT STARTED`

`READY FOR PROMPT 9.4: YES`

## 21. Prompt 9.4 production-readiness hardening and Phase 9 freeze — 2026-09-06

Prompt 9.4 is PASS / COMPLETE / FROZEN, and the integrated Phase 9 audit and cross-phase
checkpoint pass. The audit covered production configuration/startup, PostgreSQL durability,
Redis/Dramatiq delivery, retries, idempotency, bounded permanent failure, recovery, cancellation,
stale workers/base/artifacts, GitHub publication ambiguity, provider failures, sandbox policy,
cleanup/resources, concurrency, API/SSE/frontend behavior, readiness and observability failure
safety against the implementation and tests.

Two bounded production-readiness defects were found and repaired. Optional blank PostgreSQL, Redis,
origin, GitHub and provider-pricing placeholders now normalize to absent values consistently before
coherent configuration validation. Structured operational-event validation and broken logging
sinks now drop telemetry and report non-emission without interrupting canonical application work.
Focused regressions cover both repairs. There was no architecture/state change, dependency,
lockfile, schema, migration or new environment variable.

Finished-input verification:

- `npm run verify` — PASS: 14 frontend files / 80 tests, production build, 405 API tests with 3
  guarded deselections, 1 worker test, 1 repository-script test, 90 sandbox policy/unit tests with
  5 guarded integration deselections, lint, formatting and strict typing over 175 source files.
- `npm run verify:db` — PASS against disposable `issue_to_pr_prompt94_test`: 1 passed, 407
  deselected; the migration/ORM gate reset and rebuilt the guarded PostgreSQL database.
- `npm run verify:async` — PASS against the disposable PostgreSQL database and isolated loopback
  Redis database 9: 2 passed, 406 deselected.
- `npm run eval:deterministic` — PASS: 12 passed, 0 failed, 0 blocked, 0 skipped; the frozen corpus,
  thresholds and checked-in baseline were unchanged.
- production `runsc`/Kata integration — SKIPPED because the required runtime environment and Docker
  CLI are absent. No local-runc result is represented as production evidence.
- provider-backed evaluation — SKIPPED for Prompt 9.4; no paid call was required or made. Prompt
  9.2's historical 3 BLOCKED result remains recorded as the outcome of that invocation.

The disposable Redis and PostgreSQL resources were stopped and the test database removed after the
gates. No real GitHub mutation, provider mutation or deployment occurred. Production hardened
runtime proof, configured-provider/deployed E2E proof, topology-appropriate shared rate limiting,
and monitoring transport/retention/threshold setup remain explicit Phase 10 deployment risks rather
than claimed capabilities. The complete finding classification, test matrix and residual-risk
register are in [PHASE_9_AUDIT.md](PHASE_9_AUDIT.md).

`PROMPT 9.1 FINAL AUDIT: PASS`

`PROMPT 9.2 FINAL AUDIT: PASS`

`PROMPT 9.3 FINAL AUDIT: PASS`

`PROMPT 9.4 STATUS: PASS`

`PROMPT 9.4 COMPLETE/FROZEN: YES`

`PHASE 9 CROSS-PHASE CHECKPOINT: PASS`

`PHASE 9 AUDIT: PASS`

`PHASE 9 STATUS: COMPLETE/AUDITED/FROZEN`

`READY FOR PHASE 10: YES`

`PHASE 10 STATUS: NOT STARTED`

## 22. Phase 10 deployment engineering blocker repair — 2026-09-07

The separately authorized deployment-preparation task repaired only the two blockers found by the
read-only deployment audit. EB-01 adds `npm run api:start`, which starts the existing
`app.main:app` entrypoint as one Uvicorn process on `127.0.0.1:8000` without reload and forwards
SIGINT/SIGTERM to Uvicorn for graceful shutdown under a service manager. `api:dev` retains reload.

EB-02 replaces the unspecified sandbox `BASE_IMAGE` input with a reproducible linux/amd64 build.
The Dockerfile pins Docker Official Python 3.13.15 and Node 24.20.0 Bookworm Slim sources by
immutable index digest and pnpm 9.15.9 by version plus tarball SHA-256. It retains the existing
build-time runtime checks, non-root target, entrypoint, image helpers and all sandbox-control/OCI
policy. No credential, dependency, environment variable, state, migration or external resource was
added.

Finished-input evidence:

- focused repository launcher tests — PASS: 3 passed, 0 skipped;
- deterministic sandbox unit/policy tests — PASS: 92 passed, 5 guarded real-runtime tests
  deselected;
- API deterministic tests — PASS: 405 passed, 3 guarded infrastructure tests deselected;
- `npm run verify` — PASS: frontend lint/typecheck, 14 files / 80 tests, optimized production
  build, Python lint/format, strict typing over 176 source files, 405 API tests with 3 guarded
  deselections, 1 worker test, 3 repository-script tests, and 92 sandbox tests with 5 guarded
  deselections;
- `npm run eval:deterministic` — PASS: 12 passed, 0 failed, 0 blocked, 0 skipped.

The current Windows host has no Docker CLI or production `runsc`/Kata runtime, so it could not build
or execute the image. The five guarded sandbox integration tests remain DESELECTED, not PASS.
Building, scanning, publishing, resolving the registry digest, pre-pulling that digest and passing
the guarded suite under production `runsc` remain deployment-only release validation. No image was
published and no cloud, GitHub or provider resource was mutated.

`EB-01 STATUS: PASS`

`EB-02 STATUS: PASS`

`DEPLOYMENT ENGINEERING BLOCKERS REMAINING: NONE FOUND`

`CAN PROCEED TO RELEASE-SOURCE / CLOUD DEPLOYMENT: YES`

