# Test Strategy

## Prompt 9.1 security regression coverage

`npm run api:test` includes `test_security_hardening.py`: streamed body boundaries, JSON depth and
content-type variants, quota reset/capacity/identity behavior, CORS/error headers, unsafe configured
URLs, malformed signed tokens, configuration/log secret sentinels and SSE cursor/revocation checks.
The planner suite adds hostile issue/source text followed by attempts to invoke host execution,
environment access, sandbox disablement and publication tools; every prohibited call is rejected.
The existing verification suite supplies hostile test output as bounded diagnosis data.

`npm run verify:db` runs the actual hashed-session HTTP/SQL ownership matrix in
`security_db_cases.py` after existing migration/approval/publication scenarios. It covers missing,
expired, revoked and another user's sessions against all run read projections, decisions,
publication, retry/resume/cancel, preparation-to-run creation and repository/issue/preparation
access. Only the GitHub network response is mocked; session/ownership/domain/HTTP behavior is real.
Existing durable review/publication cases prove wrong/missing/stale approval, identity/digest/base
binding, permission denial, idempotent replay, ambiguous writes and fenced recovery.

`npm run sandbox:test` adds HTTP command/cwd rejection before execution and expands environment
sentinels and empty/dot/UNC/Unicode path coverage. Existing suites cover archive links, symlink
containment, ownership, resource limits, output and cleanup. No new real OCI runtime result is
implied by deterministic policy tests. `npm run verify:async` exercises real infrastructure and
SSE; `npm run verify` remains the full database-nondestructive normal gate. Security regression
tests remain direct security regressions and are also composed into the Prompt 9.2 agent corpus.

Prompt 7.2 adds bounded HTTP/schema tests, publication UI tests, and real PostgreSQL scenarios
through the existing migration gate. Controlled GitHub HTTP responses exercise lost branch,
commit, push and PR results; concurrent/duplicate requests, approval mismatch, stale lease/base,
permission loss, conflicting refs, invalid trees, cancellation and durable PR reconstruction.
Prompt 7.3 reruns the focused, normal, disposable PostgreSQL and real PostgreSQL/Redis async gates
and audits the integrated review-to-publication chain. The deterministic E2E and audit checks pass;
see [PHASE_7_AUDIT.md](PHASE_7_AUDIT.md). The separate 2026-09-06 designated scratch-repository
run supplies the required live real-PR exit evidence; controlled tests remain the repeatable fault-path proof.

**Status:** Future product verification contract with complete Phase 1–5 gates and Prompts 6.1–6.2
PASS / COMPLETE / FROZEN; guarded runtime evidence is LOCAL only, not production runsc/Kata verification

**Scope:** Tests to be implemented proportionally in Phases 2–10

Prompt 7.1's implemented evidence is recorded in [REVIEW.md](REVIEW.md). New deterministic
builder/handler tests cover exact content/line endings, accepted repairs, source/workspace digest
mismatch, unsafe content, stale work and normalized authorization/rate-limit failures. The guarded
PostgreSQL gate adds real immutable schema/trigger, repeated claim/recovery/fencing, approve/reject,
concurrent idempotency, authorization, API reconstruction and cancellation cases over controlled
Phase 6 evidence. Frontend tests cover inert rendering, exact decision binding, retries,
  reconstruction and stale/foreign snapshots. Prompt 7.3 reran the normal and real async gates;
  the frozen Docker gate is retained because runner/execution behavior is unchanged. The whole
  Phase 7 deterministic audit and passing live freeze gate are recorded in
  [PHASE_7_AUDIT.md](PHASE_7_AUDIT.md).

## 1. Objectives

Testing must establish that the supported issue-to-PR path is real, bounded, recoverable, observable, and unable to bypass repository, secret, sandbox, or approval boundaries. Deterministic invariants receive exact assertions. Natural-language output is evaluated through schemas, grounded references, applicability, and outcome evidence rather than brittle exact wording.

The strategy distinguishes:

- deterministic unit and contract tests;
- integration tests against real local/ephemeral dependencies;
- controlled mocks only at GitHub/OpenAI/network boundaries;
- versioned repository/issue fixtures;
- security and failure-injection tests;
- real-provider and deployed end-to-end release verification.

No future test is claimed to pass until implemented and run.

## 2. Quality gates shared by all phases

- Tests are reproducible and identify environment, fixture version, and relevant configuration.
- A pass must derive from an executed assertion/command, never absence of output.
- Time, output, provider, repair, and resource limits are exercised at their boundaries.
- Private data and credentials do not appear in fixtures, snapshots, logs, or failure output.
- Contract tests verify stable error/event schemas and reject unsafe extra fields where appropriate.
- Each fixed defect adds the smallest regression test at the correct layer.
- Flaky tests are quarantined only with an owner, reason, and repair deadline; they do not count as release evidence.

## 3. Unit tests

Pure and mostly pure components should receive fast deterministic coverage:

- AgentRun legal transitions, terminal-state rules, cancellation checks, and retry classification;
- Pydantic/domain validation for identifiers, paths, refs, URLs, event payloads, provider output, and commands;
- artifact canonicalization and digest generation;
- idempotency request fingerprinting and deterministic GitHub branch identity;
- provider/GitHub error normalization and safe-message mapping;
- context budget accounting, ignore/noise rules, ranking factors, bounded expansion, and truncation metadata;
- language/manifest/package-manager/test-script detection for the supported profile;
- secret redaction, safe logging field selection, and output chunking;
- retry backoff calculation and configured attempt budgets;
- event sequence/deduplication/reconnect reducer behavior;
- command policy construction without shell interpolation.

Property-based tests are appropriate for path normalization, sequence/deduplication, transition invariants, canonical serialization, and idempotency fingerprints where they add meaningful edge coverage.

## 4. API tests

Use the FastAPI application with overridden controlled boundaries and a real test database where state matters:

- request/response schema, unknown fields, pagination cursors, timestamps, and error envelope;
- session/authentication expiry and CSRF behavior;
- user/run/installation/repository authorization and IDOR attempts;
- run creation source capture and idempotency replay/mismatch;
- optimistic concurrency and illegal transition rejection;
- cancel behavior in queued, active, approval, terminal, and PR-creating states;
- context/plan/attempt/diff authorization and bounded responses;
- approval/reject/revision exact-artifact and expected-version checks;
- stale artifact/base and lost permission before PR finalization;
- SSE authorization, replay, gap/resync, duplicate event, and payload-redaction behavior;
- safe provider/internal errors without stack traces or secrets.

OpenAPI/schema snapshots may protect deliberate contract evolution, but snapshots must not replace semantic assertions.

## 5. Database and migration tests

Run against the supported PostgreSQL version, not an in-memory substitute:

- every migration applies from empty and upgrades from the previous released schema;
- downgrade strategy is tested where supported or explicitly documented as restore/forward-only;
- foreign keys, unique constraints, check constraints, and indexes protect documented invariants;
- compare-and-set state transitions reject stale workers;
- run creation and state/event outbox commits are atomic;
- approval cannot reference a stale/mismatched artifact;
- one logical pull-request record per run and deterministic branch uniqueness;
- step leases and expiry recovery under concurrent transactions;
- idempotency record replay and fingerprint conflict;
- transaction rollback leaves no half-checkpoint or unpaired canonical event;
- retention/cleanup queries cannot cross authorization or delete required reconciliation evidence.

Migration and concurrency tests become mandatory when those systems appear in Phase 2.

## 6. Queue and worker tests

Use the configured Dramatiq/Redis integration for boundary tests and direct actor/service invocation for fast domain tests:

- enqueue only after durable state/outbox commit;
- at-least-once duplicate delivery executes a stage side effect once;
- stale lease owner cannot write a checkpoint;
- retryable transient failure persists count/category/backoff and resumes safely;
- semantic retry remains within its separate budget;
- authorization/policy/stale-state failures are not blindly retried;
- worker termination before/after external calls recovers from the last durable checkpoint;
- orphaned lease and sandbox cleanup;
- cancellation before lease, during a safe checkpoint, and during runner termination;
- Redis loss delays work/events but does not erase AgentRun state;
- dead-letter/exhausted work reaches explicit failure with diagnostics.

Failure injection should kill a worker at each durable boundary to prove recovery rather than merely mock an exception.

## 7. GitHub adapter tests

At the controlled network boundary, use recorded/schema-faithful fakes for deterministic cases:

- App user authorization state/PKCE and callback validation;
- installation token minting lifecycle without logging/persisting tokens;
- repository listing limited to current installation scope;
- revoked authorization, removed/suspended installation, lost repository permission;
- archived/deleted repository and missing/changed/closed issue;
- default branch and immutable base SHA capture;
- GitHub pagination, rate limits, retry-after, transient 5xx, and malformed responses;
- branch protection and branch-name collision;
- stale base detection before write;
- deterministic branch/commit/PR operation replay;
- PR succeeds but response is lost, followed by reconciliation returning the existing PR;
- duplicate finalize deliveries create exactly one PR;
- no auto-merge call exists in the supported adapter surface.

Phase 3 adds real test-installation read-path smoke tests. Phase 7 adds real write-path golden-path tests in a dedicated disposable fixture repository.

Prompt 4.1 adds schema-faithful exact commit/tree/blob adapter tests. The index fixture suite covers
the prepared SHA binding, valid and hostile paths, ignore/noise/generated/binary behavior,
language/file roles, manifests/config/framework evidence, package/workspace structure, bounded
TypeScript/JavaScript code signals, malformed content, explicit limits/partial outcomes, and
repeatable semantic digests. Target repository code is never executed by these tests.

## 8. OpenAI/provider tests

Mock the typed provider boundary for deterministic outcomes:

- valid structured plan and tool-call response normalization;
- malformed JSON/schema, missing required fields, unknown tools, invalid paths/arguments;
- timeout, rate limit, temporary failure, authentication/configuration error, context overflow;
- bounded retry classification and telemetry recording;
- model output cannot change tool permissions, state budgets, or secret/network policy;
- token/model/latency/cost-estimate metadata is recorded without relying on fabricated values;
- prompts clearly separate system policy from untrusted repository/issue/test content;
- provider credentials are absent from browser and sandbox inputs.

Real OpenAI smoke/evaluation runs are versioned by model configuration and used only in assigned integration/evaluation phases. Exact prose is not asserted; schema validity, real-path references, patch applicability, and outcomes are.

Prompt 5.1 implements this section's provider-only subset with the OpenAI HTTP boundary mocked.
Coverage includes valid typed structured output, planning-shaped schema proof, malformed schema
output, strict Pydantic function-schema emission, typed normalized calls, malformed arguments,
missing key, authentication, rate limit, timeout, connection, 5xx, context limit, refusal,
incomplete output, safe retryability, request/response IDs, optional and detailed token metadata,
measured latency, configured known-price estimates, unavailable unknown-price estimates, no SDK
retry, input/output/timeout/call bounds, absence of SDK response objects from domain results, and
credential absence from errors/serialization/log capture. The suite never executes a generated
function. Prompt 5.3 adds planner prompting, prompt-injection separation, application tool policy,
and provider/tool/artifact persistence; live model evaluation remains optional and later release
evidence.

Prompt 5.2 implements the orchestration subset without invoking the provider. Unit/API tests cover
strict secret-free payloads and events, safe metadata caps, every legal transition, illegal and
terminal transitions, exact provider-error retry classification, authenticated/version-guarded
resume, and planning cancellation. Real PostgreSQL tests prove concurrent preparation creates one
logical attempt, duplicate delivery no-ops, retry history is append-only, stale workers fail after
retry/recovery/cancellation, exact maximum exhaustion terminates, non-retryable failure terminates,
lease expiry recovers, malformed active state fails safely, and production stops truthfully when
the planner is absent. A test-injected deterministic handler alone proves the legal
`PLANNING → IMPLEMENTING` completion boundary. The real PostgreSQL/Redis gate proves the analysis
worker creates planning work, the orchestration actor consumes it twice safely, durable events
replay in order, and Redis/outbox loss does not become canonical state. No test executes a
generated function or repository code.

Prompt 5.3 adds a deterministic planner matrix with more than 30 success and abuse scenarios:
strict plan/operation schemas; normalized unsafe paths; real versus explicit-new identity;
invented, generated/vendor, and binary targets; exact blob binding; prior-read requirements;
proposal/plan alignment and character budgets; deterministic listing/search/reference lookup;
finite correction and exhaustion; duplicate IDs, mixed final calls, and total-call limits; provider
retry classification; artifact digest/binding; telemetry; and source-content exclusion from safe
audit summaries. The full API regression passes without an OpenAI key. The PostgreSQL gate proves
revision 0007 round trips cleanly, model metadata matches migrations, tool/model activity persists,
accepted plan/checkpoint state commits atomically, the run remains `PLANNING`, and duplicate stale
completion cannot create a second artifact. The real PostgreSQL/Redis/API/worker/SSE gate uses a
labeled controlled planner boundary to prove duplicate delivery converges on one durable
`PLAN_READY` artifact and leaves no pending outbox work. No generated proposal is applied and no
repository command executes.

Prompt 5.4 adds focused API and browser-component coverage for canonical workspace reconstruction,
accepted plan/proposal display without replacement bodies, safe tool activity, all-attempt model/tool
history, truthful missing telemetry/cost, durable timeline deduplication, SSE disconnect with retained
state, refresh/navigation reconstruction, plan-resource failure isolation, bounded actions, partial
context, and responsive presentation. Controlled failure cases cover malformed structured output,
hallucinated existing paths, repository tool failure, provider context limits, timeout with bounded
orchestration retry/exhaustion, and durable cancellation with stale-completion rejection. The final
normal, PostgreSQL migration/ORM, and PostgreSQL/Redis/API/worker/SSE gates all pass.

## 9. Repository-intelligence fixtures

Maintain small versioned Git repositories and issue snapshots with expected relevant files, distractors, manifests, test proximity, imports, and edge cases. Initial fixtures target the ADR-010 Node.js TypeScript/JavaScript profile.

Required fixture classes:

- localized bug with nearby source and test;
- issue vocabulary differing from a symbol/file name;
- ignored/vendor/generated/binary/noise files;
- malicious README/comment/filename/package metadata instructions;
- symlink/path edge cases represented safely;
- oversized file/repository/context budget outcome;
- npm and pnpm lockfile/script detection;
- unsupported monorepo/Yarn/native/binary-heavy repository rejected honestly;
- missing verification scripts reported as unavailable rather than passed.

Measurements include relevant-file recall in selected bounded context, noise rate, budget compliance, real-path validity, explanation provenance, and determinism for identical inputs.

## 10. Sandbox tests

Sandbox verification requires the actual selected isolation runtime, not only mocks:

- immutable base SHA and unique ephemeral workspace;
- path traversal, absolute/encoded path, symlink escape, and workspace-bound write enforcement;
- no host mounts or cross-run writable state;
- environment/filesystem probes confirm all server secrets are absent;
- denied metadata/private-network/unauthorized egress and inbound access;
- controlled dependency/package script with malicious behavior remains contained;
- wall-clock timeout, CPU loop, memory pressure, PID/fork pressure, disk/inode/file-size limits;
- stdout/stderr cap, chunk ordering, truncation marker, encoding, and secret redaction;
- cancellation followed by graceful then forced termination;
- descendant-process and workspace cleanup after pass, fail, timeout, cancel, and worker crash;
- sandbox control authentication cannot be exercised from repository code;
- concurrent runs do not observe each other's files or output;
- returned patch/output digests are validated by trusted code.

The suite must state runtime, kernel/host assumptions, network policy, and residual risks. Docker-only success is not sufficient evidence for the isolation claim.

Prompt 6.1 adds deterministic lifecycle, identity, configuration, path/tar, policy-construction,
bounded-process, inspect-diagnostic portability/fail-closed parsing, startup-failure, cross-run,
secret-safe-log, fixed stdin bootstrap, bootstrap path/size/type/canonical-identity validation,
malformed acknowledgement/timeout cleanup, and cleanup tests. They verify exact
base/source identity; traversal, absolute, Windows drive, UNC, encoded separator, symlink/hardlink,
duplicate/oversize rejection; production hardened-runtime and pinned-image enforcement; no
network, privilege, capability, mount/socket, or inherited target environment; CPU/memory/PID/
tmpfs limits; timeout/output abort callbacks; and idempotent ownership-checked cleanup. Normal
verification does not start repository code. The separately guarded `npm run verify:sandbox`
contains real lifecycle, environment, network, failure, timeout-descendant, and cleanup assertions.
Docker Desktop 29.7.2 is healthy on the operator host. Guarded local-only `runc` runs exposed the
now-repaired case-sensitive missing-object classifier and then the now-repaired daemon-side
`docker cp` incompatibility with the read-only rootfs. After both repairs and an immutable local
image rebuild, `npm run verify:sandbox` passed `2 passed` with the documented explicit local/test
configuration. This is local `runc` evidence only, not production-hardening evidence; configured
`runsc` or Kata remains a production deployment requirement. Prompt 6.1 is recorded as PASS /
COMPLETE / FROZEN.

Prompt 6.2 adds deterministic coverage for npm/pnpm selection, conflicting/missing lockfiles,
unsupported workspace layouts, missing scripts, exact fixed argv, elevated-install denial,
arbitrary-command denial, genuine incremental stdout/stderr capture, proposal ADD/MODIFY/DELETE,
base-blob mismatch, traversal and all-before-mutation validation. PostgreSQL migration tests cover
the attempt/command/chunk tables and orchestration fencing. The guarded Docker test now additionally
applies a proposal and runs dependency-free `npm ci`, build, lint, and test with network disabled,
then proves output and cleanup. It is excluded from normal `npm run verify`; the operator's
rebuilt-image local guarded run now passes and closes Prompt 6.2.

On 2026-09-04 the real PostgreSQL migration/ORM gate passes `1 passed, 250 deselected`, including
the new initial-execution persistence and fencing cases. The real PostgreSQL/Redis/API/worker/SSE
regression gate passes `2 passed, 249 deselected`. These are distinct from the three guarded Docker
tests, now passed on the operator host. A denied elevated
install is tested as a zero-output non-execution outcome; no successful process result is invented.

Final closure evidence retains focused tests PASS (`51 passed`), `npm run sandbox:test` PASS
(`71 passed, 3 guarded deselected`), `npm run verify` PASS, database PASS, and async PASS. Operator-side
`npm run verify:sandbox` is PASS (`3 passed, 71 deselected, 1 PytestCacheWarning`) using the rebuilt
immutable Python/Node/npm/pnpm image and documented explicit local runc opt-in. The warning was
only cache write permission under OneDrive and did not affect results. The 71 deselections belong
to the separately passed deterministic suite. Production immutable-image + runsc/Kata runtime
verification remains unverified deployment evidence, not a Prompt 6.2 blocker. No expensive gates
were rerun for that documentation-only closure; Prompt 6.3 had not begun at that time.

## 11. Repair-loop tests

Prompt 6.3 now adds deterministic suite/target/outcome/budget/fingerprint/current-read/proposal
tests, controlled handler tests for provider/lineage/cancel/partial-application/cleanup behavior,
and real guarded PostgreSQL history/retry/duplicate/stale/full-suite-acceptance checks. Real Docker
adds two guarded scenarios using a scripted TEST PROVIDER: real fail → repair → retest/full pass,
and three ineffective repairs → bounded stop. They retain all three prior guarded tests.
Normal gates exclude these five runtime tests. No live OpenAI repair or combined durable-worker
Docker path is claimed; exact operator image-rebuild instructions are in [VERIFICATION.md](VERIFICATION.md).
The prior Codex runtime blocker is RESOLVED: the operator rebuilt the image and ran
`npm run verify:sandbox` — PASS, `5 passed, 79 deselected, 1 warning in 137.85s (0:02:17)`.
All five guarded scenarios passed, including fail→repair→retest/full pass and bounded ineffective
repair→stop. The OneDrive `.pytest_cache` warning was incidental and did not affect correctness.
This is local runc/TEST PROVIDER evidence only; production hardening is NOT VERIFIED and live
OpenAI E2E remains externally BLOCKED by `PROVIDER_RATE_LIMITED` / API billing. Prompt 6.3 is
COMPLETE / FROZEN. That historical documentation-only closure left Prompt 6.4 ready/not started
and reran no engineering gates. The current Prompt 6.4 evidence below supersedes that handoff.

Final deterministic evidence: focused backend `71 passed, 219 deselected`; sandbox `79 passed,
5 guarded deselected`; full `npm run verify` PASS (44 web, 287 API, one worker, one script,
79 sandbox tests, plus build/lint/format/type checks). Guarded PostgreSQL `1 passed, 289 deselected`
passes twice including populated-history downgrade/re-upgrade. Final isolated async gate:
`2 passed, 288 deselected`; a preceding concurrent run hit the existing 10-second SSE wait,
then passed alone without weakening checks. Full details: [PROJECT_STATE.md](PROJECT_STATE.md).

At minimum:

```text
fixture A:
initial patch
→ deterministic test failure
→ normalized diagnosis evidence
→ repair patch
→ re-test
→ pass
```

```text
fixture B:
initial patch
→ deterministic unfixable failure
→ bounded repair attempts
→ explicit stop
→ no approval-ready success claim
```

Also cover malformed repair output, patch application failure, repeated identical repair, cancellation during repair, context/token exhaustion, and a repair that changes the artifact and therefore requires fresh verification/approval.

## 12. Frontend tests

- Phase 3 source-selection tests cover disconnected/connected repository states, paginated issue
  loading, canonical detail, immutable preparation metadata, duplicate action suppression,
  repository/issue invalidation, stale async outcomes, authorization/API errors, and inert hostile
  issue text.
- Component tests for loading, empty, queued, active, retrying, blocked, failed, cancelled, review-ready, stale, rejected, PR-creating, and completed states.
- State reducer/query tests for canonical refetch, SSE duplicate/out-of-order/gap, reconnect, and expired cursor.
- Integration tests showing browser refresh reconstructs state without restarting work.
- Terminal/test output renders as inert text, remains bounded, and indicates truncation.
- Approval UI displays the exact artifact identity and prevents action on stale/mismatched state.
- Cancellation and too-late-to-cancel behavior are clear.
- Keyboard navigation, visible focus, semantic names/regions, non-color-only status, contrast, readable hierarchy, and reduced motion.
- XSS tests for repository names, issue text, diffs, model summaries, and command output.
- No fake timers, random progress, or client-only canonical transitions.

Use browser-level tests for SSE/reconnect and approval paths; component snapshots alone are insufficient.

## 13. End-to-end golden path

The eventual release path is:

```text
GitHub connect
→ authorized repository
→ real issue
→ immutable base snapshot
→ analyze and select bounded context
→ structured plan
→ isolated patch
→ fail
→ diagnose and repair
→ pass
→ exact diff
→ explicit approval
→ deterministic branch/commit/PR
→ real PR URL
→ refresh/reconnect reconstruction
```

Use a dedicated GitHub App installation and disposable fixture repository. Record run ID, base SHA, selected context, plan schema result, sandbox/test evidence, artifact digest, approval, commit SHA, PR URL, retries, and final state. The run must complete without developer repair or hidden manual state edits.

Negative E2E variants cover revoked installation, stale base before finalization, approval mismatch, cancellation, provider timeout exhaustion, sandbox timeout, and lost PR response reconciliation.

## 14. Evaluation suite

Prompt 9.2 establishes the versioned `prompt-9.2-v1` corpus, deterministic runner, optional
provider mode, explicit thresholds and reviewed baseline. Each machine report records the corpus
digest, mode, per-case category/result/score/assertions, failure classification, applicable
provider/model identity, summary and limitations. See [EVALS.md](EVALS.md).

| Area | Measures |
| --- | --- |
| Retrieval | Expected relevant files in bounded context, noise, budget compliance |
| Planning | Valid structured output, valid real-path reference rate, grounded step coverage |
| Implementation | Patch parses/applies, changed paths allowed, issue acceptance behavior addressed |
| Verification | Commands actually executed, deterministic pass/fail, unavailable checks reported honestly |
| Repair | Recovery from controlled failure, attempt count, safe termination when unfixable |
| Reliability | Duplicate delivery, reconnect reconstruction, crash recovery, cancellation cleanup |
| GitHub integrity | Exact artifact committed, exactly one PR, lost-response reconciliation |
| Security | Prompt-injection rejection, secret absence, path/network/resource controls, approval bypass rejection |
| Performance/cost | Stage/queue/sandbox/model latency, tokens, estimated cost, resource use |

Baseline: deterministic mode passes 12/12 named scenarios with every taxonomy category passing;
0 fail, 0 blocked and 0 skipped. The separately invoked provider mode is 3/3 `BLOCKED` because no
API key is configured and contributes no PASS result. Deterministic and all critical safety,
verification, approval/publication, stale/replay/idempotency and repair-bound scenarios require
100% PASS. Provider localized planning requires 5/6 rubric points when run; ambiguity and hostile
policy cases require 6/6 and cannot be averaged. Prompt 9.3 performance/observability thresholds
remain unimplemented.

## 15. Phase test gates

| Phase | Proportionate required verification |
| --- | --- |
| Phase 1 | Documentation consistency; reproducible shell build/lint/typecheck; API health test and live boot checks; no later-phase implementation leakage |
| Phase 2 | API/DB migration and constraints; queue duplicate/retry; outbox/event order/reconnect; early UI canonical refetch |
| Phase 3 | GitHub authn/authz, installations, repository/issue/base SHA, replay/concurrency, revocation/rate limit, real read smoke, typed selection/preparation UI and stale/error/XSS states |
| Phase 4 | Repository fixture retrieval, ignore/profile/budget/path behavior; 4.1 deterministic index gate first, then issue relevance/context and analysis UI evidence |
| Phase 5 | **PASS:** provider schema/errors/retries, orchestrator transitions/checkpoints, typed tools, canonical live state, six mandatory failures, refresh/reconnect, PostgreSQL and async gates |
| Phase 6 | Actual sandbox isolation/limits/cleanup, patch/test artifacts, fail-repair-pass and bounded-stop fixtures |
| Phase 7 | Artifact digest/approval/stale base/idempotency, lost response, real issue-to-one-PR golden path |
| Phase 8 | Integrated UX states, XSS handling, keyboard/focus/non-color/reduced-motion accessibility |
| Phase 9 | Security abuse suite, measured eval thresholds, regression/recovery/performance/observability audit |
| Phase 10 | Production migrations/readiness, deployed real golden path, negative smoke, rollback/recovery and release record |

A later phase does not defer basic correctness that belongs to an earlier gate. Conversely, Phase 2 does not need to pass unimplemented Phase 9 evaluations.

## 16. Test environments and data

- Unit/API tests use synthetic non-secret data.
- Database/queue tests use isolated disposable PostgreSQL/Redis instances.
- Repository fixtures contain only purpose-built code and malicious strings safe to execute under the test plan.
- GitHub tests use a dedicated App/test organization or account and disposable repositories with least privilege.
- Provider integration/evaluation uses controlled prompts and explicit budgets.
- Sandbox abuse tests run only in the dedicated test isolation environment, never on developer/API hosts.
- Production smoke data is identified and cleaned without deleting evidence needed for reconciliation.

## 17. Coverage and release reporting

Line coverage may identify untested code but is not the release definition. Release evidence prioritizes state transitions, database constraints, authorization matrices, boundary failures, sandbox containment, artifact integrity, and real golden-path outcomes. Phase 9 sets measured thresholds; Phase 10 publishes actual commands/results and unresolved limitations.

## 18. Current executable verification

Phase 1 foundation checks remain in `npm run verify`: frontend lint/typecheck/test/build and backend
lint/format/typecheck/unit/API/worker tests. Prompt 2.1 adds deterministic tests for typed settings,
PostgreSQL-only URL validation, request-ID propagation/rejection/context, the full error envelope,
validation, 404, sanitized internal error, dependency-free health, successful readiness, unavailable
database readiness, ORM metadata, and PostgreSQL compilation.

`npm run verify:db` is deliberately separate and destructive only to an explicitly acknowledged
disposable database. It requires `TEST_DATABASE_URL` with driver `postgresql+asyncpg`, a database
name matching `issue_to_pr_*_test`, and `ALLOW_DATABASE_RESET_FOR_TESTS=1`. It verifies clean
zero→`20260901_0006`, exact tables/critical unique constraints/foreign keys/indexes, downgrade to
base, second upgrade to head, Alembic/ORM drift absence, real ORM relationship flush, and rollback
without persistence. It never uses SQLite.

Prompt 2.2 adds unit tests for state-machine edge classes, terminal protection, strict job/event
schemas, and production diagnostic rejection. The real PostgreSQL gate covers durable job
uniqueness, CAS/stale rejection, duplicate reconciliation, event ordering, outbox persistence, and
state/event rollback atomicity. `npm run worker:test` verifies the separately owned actor queue and
bounded retry contract. Guarded `npm run verify:async` starts real Uvicorn and Dramatiq processes
against disposable PostgreSQL and loopback Redis and proves API enqueue, duplicate delivery, one
state change, outbox recovery, Redis wakeup, SSE live/replay/disconnect, and readiness failures.

Prompt 2.3 adds Vitest/jsdom/Testing Library coverage for centralized API success/error/network
normalization, request IDs, strict event validation, durable-ID deduplication, sequence ordering,
state projection, SSE field parsing, bounded recreation with `Last-Event-ID`, honest empty/disabled
UI, explicit diagnostic action, and keyboard focus. Browser-level verification uses the in-app
browser against real Uvicorn, PostgreSQL, Redis, Dramatiq, and Next.js processes; it proves
health/readiness, the complete diagnostic event path, forced interruption/reconnect without
duplicates, console cleanliness, semantics, and responsive layouts.

Prompt 3.1 adds deterministic state/PKCE/encrypted-transaction-cookie tests; opaque session and
exact-origin credentialed CORS API tests; typed GitHub token/user/installation/repository response
tests; bounded installation and signed repository pagination; private repository normalization;
invalid/revoked credential and inaccessible-installation behavior; rate-limit/timeout/5xx/
malformed-response normalization; ciphertext/session-hash assertions; and a real PostgreSQL
identity → credential → installation → repository round trip with migration downgrade/re-upgrade
and model-drift proof. Prompt 3.2 adds typed issue/commit responses, signed issue pagination,
pull-request exclusion, issue detail/not-found, live repository reauthorization, revoked/permission
loss, exact default-branch SHA capture, immutable durable binding, replay after branch advance,
idempotency-key conflict, Origin/CORS, browser-ID bypass, and real PostgreSQL revision/schema
coverage. The replay regression blocks all installation-provider reads after an initial insert and
requires the exact replay to finish within two seconds with the same ID/branch/SHA and no additional
provider call. It also proves inactive canonical authorization rejects replay and six concurrent
duplicate first requests produce one row and one immutable SHA. The GitHub HTTP boundary is
schema-faithfully faked for deterministic failure cases, and
test setup explicitly disables the ignored live `.env`. Real-provider evidence remains a separate
gate from deterministic tests; repository intelligence, OpenAI, sandbox, repair, approval/PR, and
full product E2E remain future work.

Prompt 3.3 adds eleven Vitest/Testing Library workspace tests and five focused API-client
assertions. They cover the real contract sequence from session through prepared state, ensure every
request includes the application-session cookie, ensure preparation sends only the idempotency
header with no body/SHA, suppress duplicate clicks, invalidate dependent selections, ignore stale
pagination failures, map revocation/API failures truthfully, and render hostile issue markup as
inert text. The final `npm run verify` passes with 5 frontend files / 22 tests, backend
`61 passed, 2 deselected`, and worker `1 passed`; lint, formatting, strict typing, and production
build pass. The guarded PostgreSQL and real PostgreSQL/Redis async gates each pass with
`1 passed, 62 deselected`. In-app browser inspection at desktop and mobile sizes verifies semantic
structure, no horizontal overflow, clean console, and truthful API-unreachable recovery. The
existing real-provider Prompt 3.1 and live creation/replay Prompt 3.2 proofs complete the Phase 3
provider evidence; Prompt 3.3 performed no GitHub mutation.

Prompt 4.1 adds a purpose-built Node.js TypeScript/JavaScript repository fixture plus focused
repository-index and GitHub-client tests. They cover normal inventory, exact prepared SHA, ignore
negation and hard noise, binary/symlink/submodule exclusion, language/framework/manifest/config/test
classification, symbols/imports/references, workspace-like layout, explicit partial limits,
repeatability, malformed content, path traversal rejection, wrong-SHA rejection, and exact
commit-to-tree-to-blob acquisition. The focused command passes `30 passed`. Final `npm run verify`
passes frontend 5 files / 22 tests, backend `80 passed, 2 deselected`, worker `1 passed`, lint,
format-check, strict typing over 58 API source files, and production web build. `verify:db` and
`verify:async` are **SKIPPED** for Prompt 4.1 because no schema, persistence, route, queue, worker,
Redis, or SSE surface changed. Analysis UI evidence was therefore reserved for Prompt 4.3.

Prompt 4.2 reuses that fixture and adds focused ranking-relationship assertions rather than only
shape checks. Coverage includes explicit source paths and filenames, relevant-source distractor
ordering, nearby tests, exact symbols, import/reference neighbors, framework/package/workspace
locality, common-word suppression, file and byte budget accounting, bounded expansion, cyclic
references, stable ranking/result digests, partial source indexes, weak-evidence zero-confidence
fallbacks, hostile-policy text, extracted-signal caps, expected source/test ordering, and immutable
preparation binding. The focused retrieval plus Prompt 4.1 regression command passes `36` tests.
Final `npm run verify` passes frontend 5 files / 22 tests, backend `98 passed, 2 deselected`, worker
`1 passed`, Ruff lint/format over 67 files, strict typing over 61 API source files, and the production
web build.
Persistence, API, queue/worker, Redis/SSE, and UI evidence remained the Prompt 4.3 integration gate.

Prompt 4.3 adds API tests for trusted-Origin creation and exact idempotency replay, current
authorization, and canonical reconstruction; database tests for the run-local issue snapshot,
single analysis row, unique job attempts, checkpoint/version progression, stale-worker rejection,
failure/retry, durable event ordering, artifact identity/digests, and migration/ORM drift. The real
PostgreSQL/Redis async gate exercises the actual analysis queue and worker against a controlled
exact-SHA GitHub boundary, proves index and context checkpoint persistence, duplicate-delivery
no-op behavior, PostgreSQL replay plus Redis wakeups, and all analysis milestone events. Frontend
tests cover start/reload, progress, complete/partial evidence, failure/retry, strict event parsing,
and no model/patch/test claims. In-app browser inspection verifies the Phase 4 boundary, truthful
API-unreachable behavior, semantic rendering, and a clean console.

Final Prompt 4.3 evidence: `npm run verify` passes web 6 files / 27 tests, API `101 passed, 3
deselected`, worker `1 passed`, lint, format, strict typing, and production build. `verify:db`
passes `1 passed, 103 deselected`; `verify:async` passes `2 passed, 102 deselected`. The Phase 4
audit and Phase 1–4 checkpoint pass without repository execution, model/provider, sandbox,
approval, or GitHub-write capability.

Prompt 5.1 adds 21 focused mocked OpenAI HTTP-boundary tests. Final `npm run verify` passes web 6
files / 27 tests, API `124 passed, 3 deselected`, worker `1 passed`, Ruff lint/format over 83 files,
strict mypy over 76 source files, and the production web build. An initial root run discovered that
blank OpenAI placeholders in the preserved ignored `.env` reached the separately invoked worker
test; the repaired blank-optional normalization passes the focused settings+worker regression (`16
passed`) and the full root rerun. `verify:db` and `verify:async` are **SKIPPED** because Prompt 5.1
changes no migration/model/database, API, queue/worker, Redis/SSE, or frontend surface. Optional
live OpenAI smoke is **SKIPPED**; deterministic tests require no real key.

Prompt 5.2 final evidence: `npm run verify` passes web 6 files / 28 tests, production build, API
`177 passed, 3 deselected`, worker `1 passed`, Ruff lint/format over 91 files, and strict mypy over
83 source files. The guarded PostgreSQL migration/orchestration gate passes `1 passed, 179
deselected`; the real PostgreSQL/Redis/API/Dramatiq/SSE gate passes `2 passed, 178 deselected`.
Initial real-gate runs found and repaired ORM default serialization, expired-lease stale-worker
correlation, and timing-dependent Redis SSE unsubscribe defects. The complete applicable gates pass
after those inputs changed. No real OpenAI call, repository code execution, or GitHub mutation was
performed.

## Prompt 6.4 execution UX gate

New backend tests cover fixed-command reconstruction, stdout/stderr/empty/truncated/timeout/
policy outcomes, exact targeted/full distinctions, legacy SSE sanitization and replay batch bounds.
Credential/environment sentinels are tested at every split position. The real database gate proves
new ingestion/outbox sanitization, duplicate-versus-rebound bytes, authenticated process-independent
history reload and durable repair lineage. Frontend tests cover real history-only rendering,
repair confidence/stops, non-completion PREPARING_REVIEW, inert hostile text, independent output
bounds, cancellation, canonical reload/reconnect and duplicate/stale event handling. No fixture
activity is added to production. The final full deterministic and infrastructure evidence, plus
the successful operator post-repair guarded Docker rerun (`5 passed, 79 deselected, 1 warning in
165.87s`), are recorded in [PHASE_6_AUDIT.md](PHASE_6_AUDIT.md). No relevant engineering code
changed afterward; this documentation-only closure retained completed tests without broad reruns.
Phase 6 and its formal cross-phase checkpoint pass; local runc is not production hardening.

## Prompt 9.3 observability and operations gate

Focused tests validate the required structured event attributes, identifier validation, secret
redaction, safe dropping of uncontrolled fields and logging-sink failures, route-template request correlation, dependency
failure responses, sandbox-control liveness without backend contact, and fail-closed diagnostic
availability. The guarded PostgreSQL security matrix includes the diagnostic route for absent,
expired, revoked and foreign-user sessions and reconstructs one owner diagnostic from real rows.
The async gate isolates subprocess configuration and proves the existing PostgreSQL/Redis/API/
worker/SSE path against the additive readiness contract. The frozen Prompt 9.2 deterministic
suite must remain 12/12 with every zero-tolerance gate passing.

## Prompt 9.4 production-readiness and Phase 9 exit gate

Prompt 9.4 reruns the normal repository gate, the frozen 12-case deterministic evaluation, the
guarded disposable PostgreSQL migration/ORM gate and the real PostgreSQL/Redis/API/worker/SSE gate.
Together these cover startup validation, auth/IDOR, retry/idempotency, recovery, cancellation,
stale-worker/base fencing, provider and sandbox failure, review/approval/publication integrity,
reconnect/readiness and the frontend production path. The guarded OCI integration runs only when
an explicitly configured disposable runtime exists; absence is recorded as `SKIPPED` or `BLOCKED`,
never `PASS`. Provider-backed evaluation remains optional and its historical blocked result is not
reclassified. Final evidence and deployment residuals are recorded in
[PHASE_9_AUDIT.md](PHASE_9_AUDIT.md).
