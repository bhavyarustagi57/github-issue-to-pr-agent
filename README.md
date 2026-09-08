# GitHub Issue → PR Autonomous Coding Agent

Status: Early development

Current phase: Phase 9 — **COMPLETE / AUDITED / FROZEN**

Last fully passed prompt: 9.4 — **Final Production-Readiness Hardening**

Last verified: 2026-09-07

## Product

This repository is building a production-oriented delegated engineering workflow that will take one bounded GitHub issue through repository understanding, structured planning, isolated implementation, bounded verification and repair, exact diff review, explicit human approval, and idempotent pull-request creation.

The frozen product thesis and acceptance boundary live in [docs/PRD.md](docs/PRD.md). The current repository is intentionally much smaller than that future product.

## What exists now

The repository provides the verified and frozen Phase 1–7 golden path plus the complete, audited and
frozen Phase 8 product UI. The workflow has created a real controlled pull request. The
Prompt 9.1 security audit repaired continuously authorized SSE replay, bounded HTTP ingress and
rate use, compatible security headers, log redaction and configuration/transport validation. The
normal, guarded PostgreSQL and real async-infrastructure gates pass. See
[docs/SECURITY.md](docs/SECURITY.md). Prompt 9.2 adds a 12-case deterministic agent regression
gate, three optional structured provider cases, zero-tolerance safety thresholds and a checked-in
baseline; see [docs/EVALS.md](docs/EVALS.md). Prompt 9.3 adds bounded structured operational
events, dependency-aware readiness, an authorized canonical run diagnostic and the operator
[observability](docs/OBSERVABILITY.md) and [runbook](docs/RUNBOOK.md) contracts. Prompt 9.4 repaired
consistent optional-blank configuration handling and contained observability failures, then closed
the integrated Phase 9 audit. See [docs/PHASE_9_AUDIT.md](docs/PHASE_9_AUDIT.md). The separately
authorized Phase 10 deployment-preparation repair adds a production API launcher and a reproducible,
digest-pinned sandbox image build path. No cloud deployment or external mutation has started.
UI/UX audit evidence is recorded in [docs/PHASE_8_AUDIT.md](docs/PHASE_8_AUDIT.md):

- a dark-first Next.js dashboard and responsive three-panel engineering workspace with only
  Dashboard and Workspace navigation;
- one centralized typed browser API client, live `/health` and `/ready` checks, safe structured
  errors/request IDs, and truthful loading/unavailable/error states;
- a structured FastAPI/Pydantic application with `GET /health` liveness and PostgreSQL-backed
  `GET /ready` readiness;
- typed environment settings, validated `X-Request-ID` correlation, and a safe error envelope;
- async SQLAlchemy 2/asyncpg database access with explicitly owned transactions;
- Alembic head `20260904_0011` with durable logical jobs/events/outbox, GitHub authorization,
  immutable issue/run/review/decision records, and publication checkpoints/external identities;
- Redis-backed Dramatiq transport and a separate trusted worker process;
- one authoritative AgentRun state machine with compare-and-set version enforcement;
- PostgreSQL replay plus Redis-wakeup SSE at `GET /api/v1/runs/{run_id}/events` when the guarded
  local/test infrastructure diagnostic is enabled;
- a strict browser event store and fetch-stream SSE client with schema validation, durable-ID
  deduplication, sequence ordering, bounded reconnect, `Last-Event-ID`, and cleanup;
- an explicit local/test **Run Infrastructure Diagnostic** action that proves the real
  browser → API → queue → worker → PostgreSQL → outbox → Redis → SSE → browser path;
- exact-origin credentialed CORS for opaque server sessions, with no wildcard;
- server-side GitHub App user authorization with state and S256 PKCE, opaque hashed application
  sessions, encrypted expiring user/refresh-token persistence, live installation mapping, signed
  cursor pagination, and repository listing through GitHub's user-plus-installation intersection;
- authorized open-issue list/detail APIs with pull-request exclusion, live repository revalidation,
  and server-side default-branch commit resolution;
- an idempotent durable preparation API binding the authenticated user, repository, normalized real
  issue, default branch, and exact immutable SHA without cloning or creating an AgentRun;
- a production workspace using those real APIs for session/connect, authorized repository paging,
  eligible issue paging, canonical issue detail, and explicit immutable preparation, with typed
  contracts, stale-selection invalidation, duplicate-action protection, and truthful failure states;
- a typed, versioned repository-index artifact built only from the prepared immutable commit,
  with bounded GitHub commit/tree/blob reads, validated repository-relative paths, ignore/noise and
  binary/generated-file handling, language/framework/manifest/config/test/workspace structure
  evidence, and lightweight bounded TypeScript/JavaScript symbols/imports/references;
- deterministic complete/partial outcomes, explicit file/provider/byte/signal limits, stable
  semantic digests, and a purpose-built Node.js TypeScript/JavaScript repository fixture;
- a typed `issue-context-v1` backend service that binds canonical prepared issue data to the exact
  index, extracts bounded hostile-safe lexical/path/identifier/role signals, ranks files with
  explicit weights and confidence, performs one-hop reference/test/package expansion, applies
  file/byte/estimated-token budgets, and emits explainable selected context plus a stable digest;
- authenticated, exact-origin and idempotency-protected run creation from an immutable preparation,
  with a run-local issue snapshot and current live GitHub repository authorization;
- an at-least-once analysis worker that reads the exact captured commit, durably checkpoints the
  index before context selection, rejects stale/duplicate leases, and exposes bounded retry and
  cancellation without executing repository code;
- canonical run reconstruction plus authorized PostgreSQL-replay/Redis-wakeup analysis events;
- a refresh/reconnect-safe analysis UI showing immutable source identity, progress, repository
  structure, ranked context with scores/reasons/confidence, budgets, partial results, and safe
  failure/retry/cancel states;
- one provider-neutral typed model interface plus an OpenAI Responses API adapter for Pydantic
  structured outputs and strict, validated function-call generation without function execution;
- server-only OpenAI configuration, safe normalized provider errors, explicit zero SDK retries,
  bounded input/output/timeout/function-call settings, typed request/usage/latency/request-ID
  telemetry, and truthful optional operator-configured cost estimates;
- a PostgreSQL-canonical planning-stage orchestrator with generation/version/lease validation,
  attempt checkpoints, explicit bounded retry ownership, durable cancellation/recovery, strict
  events, and an authenticated `POST /api/v1/runs/{run_id}/resume` reconciliation route;
- a production planner bound to the immutable Phase 4 index/context and captured base SHA, with a
  finite strict model/tool loop, five read-only repository/proposal tools, validated real/new paths,
  durable provider/tool evidence, an authenticated `GET /api/v1/runs/{run_id}/plan`, and atomic
  `PLAN_READY` acceptance that remains truthfully in `PLANNING`;
- an authenticated `GET /api/v1/runs/{run_id}/planning-workspace` projection plus a responsive
  browser workspace that reconstructs the canonical plan, bounded planning attempts, safe tool
  activity, provider telemetry, Phase 4 grounding, and durable timeline; SSE only triggers refetch;
- unit/API tests plus an explicit real-PostgreSQL migration/constraint/rollback verifier;
- lint, format-check, typecheck, build, test, and root verification commands;
- npm and uv lockfiles;
- repository ownership boundaries for the worker, contracts, Prompt 6.1 sandbox foundation,
  Prompt 6.2 typed initial-execution boundary, and
  fixture repositories; and
- the frozen PRD, architecture, API/event contract, data model, threat model, test strategy, ADR log, roadmap, operating contract, and current-state record.

Prompt 6.2 now implements accepted-proposal application plus discovered install/build/lint/test
execution inside the isolated runner, with canonical attempts, output, and outbox events. Prompt
6.2 is PASS / COMPLETE / FROZEN: deterministic, normal, database, async, and guarded local Docker
gates pass, including the operator's rebuilt-image `3 passed` result. This is local runc evidence
only; production still requires an immutable image and unverified runsc/Kata deployment/runtime
verification. Prompt 6.3 bounded verification/repair is PASS / COMPLETE / FROZEN after the
operator's rebuilt-image local Docker gate (`5 passed, 79 deselected, 1 warning in 137.85s`).
Prompt 7.1 adds exact verified review and durable authenticated approval/rejection. Its current
verification status is in [docs/REVIEW.md](docs/REVIEW.md). Prompt 7.2 adds approved publication;
current gates and external activation limits are in [docs/PUBLICATION.md](docs/PUBLICATION.md).
Prompt 7.3's deterministic workflow and audit checks pass. The live exit gate also passes: the
approved application path created exactly one open PR in the designated scratch repository from
the frozen artifact while leaving `main` unchanged. Phase 7 is COMPLETE / AUDITED / FROZEN; see
[docs/PHASE_7_AUDIT.md](docs/PHASE_7_AUDIT.md). Production runsc/Kata hardening remains unverified.
The production-disabled synthetic infrastructure proof remains available only in local/test. No
fake production data or activity was added.

## Repository map

```text
apps/web/              Next.js dashboard/workspace, API/SSE state, and frontend tests
apps/api/              FastAPI, PostgreSQL models/migrations, and tests
apps/worker/           Dramatiq actor entry points and worker tests
packages/contracts/    executable-contract ownership placeholder
services/sandbox/      hardened OCI control, proposal, discovery, and command boundary
tests/fixtures/repos/  purpose-built repository fixtures for deterministic intelligence tests
evals/                  versioned agent regression corpus and reviewed baseline
scripts/               small local tooling and root verifier
docs/                  product and engineering authority
```

## Prerequisites

The verified host used Node.js 24.13.0, npm 11.6.2, uv 0.11.3, Git 2.54.0, and PostgreSQL 17.11
for the database gate. uv installs the pinned Python 3.13 runtime into the ignored workspace cache,
so a global Python installation is not required. PostgreSQL is required for migrations, readiness,
and `verify:db`; Redis is required for readiness, workers, live event wakeups, and `verify:async`.
SQLite is not supported.

## Install

Run from the repository root:

```powershell
npm ci --ignore-scripts
npm run api:sync
```

`package-lock.json` and `apps/api/uv.lock` are the reproducibility authorities. Copy
`.env.example` to an ignored `.env` or export the implemented variables. `DATABASE_URL` must use
the `postgresql+asyncpg` scheme for migrations and database-backed operation; no credential is
committed.

Prompt 3.1 production startup also requires exact web/API origins, an application session secret,
GitHub App client ID/secret/callback URL, and an independent Fernet token-encryption key. See
[`docs/GITHUB_INTEGRATION.md`](docs/GITHUB_INTEGRATION.md) for setup and secret boundaries.

Model calls additionally require the server-only `OPENAI_API_KEY` when the provider is actually
constructed. The key is not required for health, authentication, or the frozen Phase 1–4 flow.
Model, timeout, input/output, function-call, and optional pricing settings are documented in
[docs/MODEL_PROVIDER.md](docs/MODEL_PROVIDER.md).

Orchestration leases, attempt limits, checkpoints, retry/cancellation/recovery semantics, and the
current capability boundary are documented in [docs/AGENT_RUNTIME.md](docs/AGENT_RUNTIME.md).

Prompt 6.1 adds the separately deployable fail-closed sandbox control foundation. Production
requires a Docker-compatible engine on dedicated execution infrastructure, an immutable runner
image digest, and a configured gVisor `runsc` or Kata runtime. No host fallback exists. The current
operator host passed the guarded local Docker Desktop integration with an immutable local image
and explicit local/test-only `runc` opt-in (`2 passed`). This does not claim production hardening;
production still requires `runsc` or Kata. Prompt 6.1 is PASS / COMPLETE / FROZEN. See
[docs/SANDBOX.md](docs/SANDBOX.md).

Prompt 6.2 adds the authenticated worker-to-sandbox control contract. Configure both server-only
`SANDBOX_CONTROL_URL` and `SANDBOX_CONTROL_TOKEN`; dependency installation remains default-denied
unless `SANDBOX_ALLOW_DEPENDENCY_INSTALL=1`. The immutable image must provide Python, Node, npm,
and pnpm. These values never enter the browser or target container.

Prompt 6.3 adds server-only `MAX_REPAIR_ATTEMPTS` (default/hard maximum 3; accepted range 1–3).
Apply revision `20260904_0009` to an explicitly selected database. The operator completed the
required sandbox image rebuild and five-test gate. Exact local build identities, the BuildKit
local-tag nuance, test-provider labeling and limitations are in [docs/VERIFICATION.md](docs/VERIFICATION.md).

Apply the schema to an explicitly selected database:

```powershell
$env:DATABASE_URL='postgresql+asyncpg://app_user@127.0.0.1:5432/issue_to_pr'
npm run api:db:upgrade
npm run api:db:current
```

## Develop

In separate terminals:

```powershell
npm run web:dev
npm run api:dev
npm run worker:dev
```

For production, run the API as one Uvicorn process behind the private ingress proxy:

```powershell
npm run api:start
```

The production command preserves `app.main:app`, `127.0.0.1:8000`, disabled raw access logs, and
graceful Uvicorn signal handling without enabling reload.

- Web: `http://localhost:3000`
- API health: `http://localhost:8000/health`
- API readiness: `http://localhost:8000/ready`
- Worker queues: `issue_to_pr.infrastructure`, `issue_to_pr.analysis`, and
  `issue_to_pr.orchestration`

The frontend defaults to the canonical local API origin `http://localhost:8000`; set
`NEXT_PUBLIC_API_BASE_URL` only when the browser-reachable API uses another origin. Set
`WEB_ORIGIN` to the exact web origin. The diagnostic button is enabled only when both controlled
local/test fixture UUIDs are configured; these identifiers are browser-safe and are not
credentials. The backend still requires `ENABLE_SYNTHETIC_PIPELINE=1`, which production settings
rejects.

## Verify

### Vercel/ngrok OAuth bridge

Deployed web builds navigate through `/oauth/github/connect` and `/oauth/github/callback`.
Set server-only `UPSTREAM_API_BASE_URL` in Vercel to the HTTPS ngrok origin without a path.
Keep ordinary API/SSE routing through the existing API base/CDN rules. The bridge uses manual
upstream redirects and separate `Set-Cookie` headers, changes only the transaction cookie path,
and enforces Secure on browser auth cookies. It emits no-store responses and generic errors.

For the local-backend demo, keep `APP_ENV=local`. Set backend `WEB_ORIGIN` to the deployed frontend
origin and `GITHUB_CALLBACK_URL` to that origin plus `/oauth/github/callback`; register that exact
callback in the GitHub App manually. Restart the backend after changing configuration and redeploy
Vercel after configuring the bridge. `APP_ENV=production` currently requires the direct API callback
path and is not compatible with this demo bridge configuration without a separately reviewed change.
Local `npm run web:dev` keeps direct backend OAuth navigation and its existing callback settings.

Neither Next.js nor ingress request logs should record callback query strings or Cookie/Set-Cookie
headers. Verify this in the provider logging configuration. A real Vercel/ngrok/GitHub round trip is
required after deployment; unit tests do not prove CDN cookie delivery.

```powershell
npm run verify
npm run eval
```

The root gate runs:

- `npm run web:lint`
- `npm run web:typecheck`
- `npm run web:test`
- `npm run web:build`
- `npm run api:lint`
- `npm run api:format-check`
- `npm run api:typecheck`
- `npm run api:test`
- `npm run worker:test`
- `npm run scripts:test`
- `npm run sandbox:test`

`npm run eval` runs the separately versioned offline agent-behavior gate and writes machine JSON
under `.cache/evals/`. `npm run eval:model` is optional, explicitly provider-backed, and reports
unavailable execution as `BLOCKED` rather than pass. See [docs/EVALS.md](docs/EVALS.md).

Use `npm run api:format` for mechanical Python formatting. Use `npm run api:lock` only for an authorized API dependency change, then commit the updated uv lockfile.

The normal `verify` command never creates, drops, or downgrades a database. The explicit database
gate requires a disposable PostgreSQL database named `issue_to_pr_*_test` and an acknowledgement
that the test may downgrade its owned application tables:

```powershell
$env:TEST_DATABASE_URL='postgresql+asyncpg://postgres@127.0.0.1:5432/issue_to_pr_local_test'
$env:ALLOW_DATABASE_RESET_FOR_TESTS='1'
npm run verify:db
```

The complete asynchronous gate requires an explicitly approved disposable database and isolated
loopback Redis database:

```powershell
$env:TEST_DATABASE_URL='postgresql+asyncpg://postgres@127.0.0.1:5432/issue_to_pr_local_test'
$env:TEST_REDIS_URL='redis://127.0.0.1:6379/15'
$env:ALLOW_ASYNC_INFRASTRUCTURE_TESTS='1'
npm run verify:async
```

The real sandbox gate is separately guarded because it starts a disposable untrusted-execution
container. Configure the immutable image and hardened runtime described in `docs/SANDBOX.md`, then
explicitly acknowledge the test:

```powershell
$env:ALLOW_SANDBOX_INTEGRATION_TESTS='1'
npm run verify:sandbox
```

## Security boundary

Repository and issue content is untrusted. Prompt 6.2 initial repository execution occurs only in
separately deployed, hardened, secret-free isolation. No branch, commit, push, or pull request may
occur until an authenticated user explicitly approves the exact immutable final artifact, and the
product never auto-merges.

See [docs/SECURITY.md](docs/SECURITY.md) for the threat model and the controls implemented through
Prompt 6.1. Provider, durable orchestration, immutable-context planning, read-only tool/path policy,
atomic artifact controls, and the sandbox control foundation are implemented. Prompt 6.2's
deterministic proposal/discovery/execution and rebuilt-image local Docker gates pass. Prompts
6.1–6.4 and Phase 6 are COMPLETE / AUDITED / FROZEN. The required post-repair Docker gate passes
`5 passed, 79 deselected, 1 warning in 165.87s` with operator-side LOCAL runc evidence and no
subsequent relevant code change. Production hardened-runtime evidence is NOT VERIFIED;
immutable-image + runsc/supported Kata remains required. Live OpenAI E2E remains BLOCKED by
`PROVIDER_RATE_LIMITED` / API billing, not a Prompt 6.3 failure. Prompt 6.4 — Terminal / Execution UX +
Phase 6 Audit — is PASS; deterministic/DB/async and post-repair Docker gates pass. The authenticated read-only
execution workspace reconstructs durable command/repair history, bounded redacted output and
full-suite evidence. Prompt 7.1 now freezes verified review artifacts and records authenticated
approval/rejection; see [docs/REVIEW.md](docs/REVIEW.md). Phases 1–6 retain their frozen
[audit evidence](docs/PHASE_6_AUDIT.md). Prompt 7.2 supports approved GitHub publication; the
designated scratch-repository gate verifies the required external activation and live mutation. See
[docs/PLANNER.md](docs/PLANNER.md) for the exact
planner boundary and [docs/SANDBOX.md](docs/SANDBOX.md) for the runner boundary.

## Project authority

- [AGENTS.md](AGENTS.md) — repository operating contract
- [docs/PROJECT_STATE.md](docs/PROJECT_STATE.md) — verified current state and next safe action
- [docs/ROADMAP.md](docs/ROADMAP.md) — phase status and gates
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — planned system architecture
- [docs/GITHUB_INTEGRATION.md](docs/GITHUB_INTEGRATION.md) — implemented GitHub auth, preparation, and exact-SHA read boundary
- [docs/MODEL_PROVIDER.md](docs/MODEL_PROVIDER.md) — implemented Prompt 5.1 provider boundary, configuration, schemas, errors, telemetry, and limits
- [docs/AGENT_RUNTIME.md](docs/AGENT_RUNTIME.md) — implemented Prompt 5.2 durable state machine, checkpoints, retries, cancellation, and recovery
- [docs/SANDBOX.md](docs/SANDBOX.md) — Prompt 6.1 runner architecture, policy, and verification evidence
- [docs/DECISIONS.md](docs/DECISIONS.md) — append-only decisions
