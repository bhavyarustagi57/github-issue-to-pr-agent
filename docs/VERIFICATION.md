# Verification and bounded self-repair — Prompt 6.3

**Status:** PASS / COMPLETE / FROZEN, including operator-verified guarded LOCAL Docker repair
integration. Prompts 6.1–6.4 and Phase 6 are PASS / COMPLETE / AUDITED / FROZEN.
This document records frozen 6.3 engineering. The authorized Prompt 6.4 adds read-only UX and
targeted ingestion/replay repairs; see [PHASE_6_AUDIT.md](PHASE_6_AUDIT.md). At this frozen Phase 6
slice, Phase 7 was not implemented; its later audit is in [PHASE_7_AUDIT.md](PHASE_7_AUDIT.md).

This slice implements the bounded verification/repair portions of the PRD `FR-VERIFY` and
`FR-REPAIR` requirements, under the existing isolation and durable-state architecture.

## Execution and verification policy

After the accepted initial `IMPLEMENTATION_EXECUTED` checkpoint, the worker atomically prepares
the next durable job. Claim activates `IMPLEMENTING → VERIFYING`. Failed repairable verification
advances `VERIFYING → REPAIRING`; an applied repair advances `REPAIRING → VERIFYING`. Only a
complete passing full suite may reach `PREPARING_REVIEW`, which is a handoff boundary, not a
review artifact or approval. Exhausted, non-repairable, invalid, or unsafe work uses existing
`FAILED` state and a persisted safe reason. No new run state was introduced.

Discovery remains the frozen single-package npm/pnpm profile. Initial verification records
`NOT_IDENTIFIABLE` for a target; it does not guess framework-specific CLI arguments from paths or
model text. After repair, the exact previously failing discovered check is rerun first as
`TARGETED`. This is command-level targeting, not individual-test selection. Its pass never replaces
the full suite. Every discovered build/lint/test must pass; missing checks are not invented.
No available checks blocks success. The discovered full-suite command identities/package manager
must match the accepted initial implementation discovery, preventing removal of checks during
repair. This is not semantic proof that a repository's scripts or assertions remain sufficient.

Each verification session runs the discovered install only with existing explicit server policy,
then an optional target, then all full checks: at most five commands. A failed target stops that
iteration early; otherwise all full checks run, even if one fails. Fresh sessions need installation
again. Network remains denied, so dependencies unavailable inside the image/offline environment
cannot be fetched by broadening policy.

Zero exit without failure/timeout/truncation means PASS. Nonzero build/lint/test normally means
FAIL. Install failures, absent exits, policy/transport/tool/dependency/network failures, timeout,
output truncation, and resource/signal exits are BLOCKED, never code-repair authorization. Stable
run stop codes distinguish the reason; cancellation is CANCELLED and stale deliveries are fenced.
Text classification is conservative and may block a code-related missing-module error; it does
not manufacture a pass or relax policy.

## Diagnosis and limits

Diagnosis uses the existing `ModelProvider.generate_structured` boundary and strict
`RepairDiagnosis`: schema version, short summary, repairability, confidence, bounded evidence,
nullable stop reason, and a validated full-file `CodeChangeProposal`. No hidden reasoning is
requested or exposed. Issue text, source, logs, and model output remain untrusted data.

- `MAX_REPAIR_ATTEMPTS=3` is server-only; configuration accepts 1–3, never more. Queue deliveries
  remain separately bounded to at most five and provider transport policy is unchanged. Provider
  failure/retry creates another delivery record with the same repair number, not another repair.
- Confidence below 0.7 stops with `LOW_REPAIR_CONFIDENCE`; a non-repairable diagnosis stops with
  `NON_REPAIRABLE_FAILURE`. Invalid proposals cannot apply. Repeated normalized failure stops
  with `REPEATED_FAILURE`; exhausted repair budget stops with `MAX_REPAIR_ATTEMPTS_REACHED`.
- Fingerprints hash command kind, exit/failure category and at most 8 KiB of normalized output,
  stripping ANSI/timing noise. This bounded heuristic cannot prove semantic progress.
- Failure context contains up to three failed-command excerpts of 4 KiB each, issue and plan
  excerpts of 4 KiB each, a prior summary of 2 KiB, and selected current-workspace files. Truncation
  is explicit. No environment/credential dictionary or whole-repository dump is sent to the model.
- Current reads select at most 12 original-proposal/planned paths (proposal paths first), at most
  16 KiB per UTF-8 file and 64 KiB total. Missing planned additions have explicit null identity.
  Every repair path must have been read and must match its current Git blob SHA. At most 12
  operations and 64 KiB replacement bytes are accepted. Larger/binary/unselected targets stop
  safely; there is no unrestricted repository-read or shell tool.

## Durable history and reconstruction

Migration `20260904_0009` adds `verification_attempts`: run/implementation/checkpoint/parent IDs,
generation and delivery attempt, stage, code-repair number, execution/session identities, status,
result, target status, before/after workspace digests, fingerprint/stop code, bounded discovery,
command evidence, diagnosis/proposal artifact, and provider telemetry. Accepted artifacts and
workspace/session bindings cannot be rebound. Prior failed deliveries remain recorded.
Execution commands/chunks attach to the exact verification attempt; initial implementation
uniqueness remains unchanged through partial indexes. `TARGETED` and `FULL` runs of the same
check have separate sequences. Durable PASS acceptance independently checks the full command set,
completed zero exits and non-truncated outcomes; a targeted-only or incomplete history is rejected.

Downgrade is destructive to 6.3 history: it removes verification-owned commands, attempts,
checkpoints/jobs and detaches their job links from retained event payloads before older generation
constraints are restored. Initial implementation records remain until their own revision is
downgraded. This is only an explicit operator/disposable-test operation, never a normal gate.

The sandbox remains ephemeral: each stage reconstructs the captured immutable source archive,
checks its digest against the accepted implementation, applies the original accepted proposal,
then replays only completed accepted repairs in order. Repair artifacts bind run, implementation,
repair ID/number, base SHA, prior artifact digest, current workspace digest and diagnosis/proposal.
Every replay checks before/after lineage. It never fetches a new HEAD or generates a new plan.

Workspace lineage hashes a fixed manifest of captured source files plus planned/proposed paths
(up to 20,030 entries, 8 MiB per file, 128 MiB total scan). Generated files and dependency trees not
in that manifest are transient, not durable source or a final diff. Verification that modifies
manifest source is rejected with `VERIFICATION_SOURCE_MUTATED`. The image-owned workspace-read
helper accepts bounded relative paths only and rejects symlinks/escapes. Partial repair application
cannot become accepted history: the owned sandbox is cleaned and a bounded retry reconstructs
only previously accepted lineage. Hard process loss still relies on existing orphan cleanup.

Every command, output append, diagnosis/persistence/application and final acceptance checks
existing run version, generation, lease owner, stage and cancellation. A 250 ms watchdog interrupts
in-flight verification/diagnosis on lost ownership. Cleanup runs in the handler's `finally` path.
Duplicate active delivery no-ops; ambiguous restarted work uses a fresh durable delivery/session,
preserving repair count and prior evidence. Authenticated resume remains the recovery trigger;
there is no new background recovery scanner.

Events reuse durable orchestration/command/output/state envelopes and add `verification.passed`,
`verification.failed`, and `repair.applied`. They contain bounded milestone identities/codes,
not hidden model reasoning. Outbox publication follows commit. TypeScript validation recognizes
these contracts, with read-only Prompt 6.4 rendering described in [PHASE_6_AUDIT.md](PHASE_6_AUDIT.md).

## Evidence and operator gate

Deterministic tests use explicitly controlled DB/GitHub/sandbox/provider boundaries. The guarded
PostgreSQL gate separately exercises real schema round trips, durable repair lineage, retries,
duplicate claims, stale appends and targeted-only rejection. The async gate proves the existing
PostgreSQL/Redis/API/worker/SSE regression path; it is not an end-to-end Docker repair run.

The real Docker suite retains three frozen tests and adds two scenarios using
`tests/fixtures/repos/repair-node-npm`: a real incorrect source value followed by a scripted
provider repair and real retest/full-suite success; and three deliberately ineffective changes
followed by exact-bound termination. A fixture assertion also checks immutable source is intact.
These scenarios use the production verification/diagnosis/proposal primitives with an in-memory
test evidence sink, not a live paid provider or combined PostgreSQL-to-Docker worker integration.

**Prior Docker blocker — RESOLVED:** Docker CLI was unavailable during Codex engineering.
The operator subsequently rebuilt the required image and ran `npm run verify:sandbox`:
**PASS — `5 passed, 79 deselected, 1 warning in 137.85s (0:02:17)`**. This is operator-side LOCAL
real-Docker/runc evidence, not a Codex-executed or production-hardening claim. The 79 deselections
are the separately passed deterministic suite. The sole `PytestCacheWarning` was inability to
write `.pytest_cache` under OneDrive; it did not affect execution or correctness.

All five guarded cases passed: lifecycle/identity/secrets/network/cleanup regression; timeout and
descendant cleanup; proposal application/discovery/dependency-free npm execution; real
fail → scripted diagnosis → repair → retest → full relevant suite → pass; and ineffective repairs
→ strict configured bound → stop/escalate. The provider remains a TEST PROVIDER, not live OpenAI.

Operator build/execution identities:

- Toolchain base tag: `issue-to-pr-sandbox-toolchain:prompt62`.
- Docker-resolved base digest: `sha256:eec6077f129d17e14245fe8520aec43725adc0dfc761fc4906114b9979bf022a`.
- Runner tag: `issue-to-pr-sandbox:prompt63`.
- Immutable runner image ID used: `sha256:ca7ce48162caa34b302fcd2e46f089dfaa1e216db82aeba48755622f53ced79e`.

**Local operator/build note:** An earlier `FROM sha256:<local-image-id>` attempt was interpreted
by BuildKit as a repository reference and attempted a `docker.io/library/sha256:...` pull, which
failed authorization. Supplying the existing operator-controlled toolchain tag as `BASE_IMAGE`
resolved to the expected digest above and built successfully. This is a local operator/documentation
nuance, not a Prompt 6.3 engineering defect. A raw local image ID remains valid for local
`SANDBOX_IMAGE` execution; it is not an interchangeable Dockerfile `FROM` reference.

**Required image rebuild — COMPLETED by the operator.** The image includes the fixed
`workspace_read.py` helper; older runner images are not equivalent. The following reproduces the
verified local build using the existing operator-controlled Python/Node/npm/pnpm toolchain tag.
Verify its resolved identity above; production deployment still requires an immutable image.

```powershell
docker build --build-arg BASE_IMAGE=issue-to-pr-sandbox-toolchain:prompt62 -t issue-to-pr-sandbox:prompt63 services/sandbox
$env:SANDBOX_IMAGE=(docker image inspect issue-to-pr-sandbox:prompt63 --format '{{.Id}}').Trim()
$env:SANDBOX_ENV='local'
$env:SANDBOX_OCI_RUNTIME='runc'
$env:SANDBOX_ALLOW_UNHARDENED_LOCAL_RUNTIME='1'
$env:ALLOW_SANDBOX_INTEGRATION_TESTS='1'
npm run verify:sandbox
```

The complete five-test guarded gate is PASS using `SANDBOX_ENV=local`, `SANDBOX_OCI_RUNTIME=runc`,
`SANDBOX_ALLOW_UNHARDENED_LOCAL_RUNTIME=1`, and `ALLOW_SANDBOX_INTEGRATION_TESTS=1` as shown above.
**Production hardened runtime evidence: NOT VERIFIED.** Local runc is not production hardening;
production still requires the documented immutable deployment image plus runsc or supported Kata.
Live OpenAI remains externally blocked by `PROVIDER_RATE_LIMITED` / API billing; all repair-provider
tests are **TEST PROVIDER EVIDENCE**, not live autonomous OpenAI repair. No credits/key are needed
for the scripted gate. LIVE OPENAI E2E remains BLOCKED — `PROVIDER_RATE_LIMITED` / API billing;
this external blocker does not prevent Prompt 6.3 closure. Already completed focused, deterministic,
normal, database and async gates are retained; no engineering suite or live provider call was rerun
for that documentation-only closure. Prompt 6.3 is COMPLETE / FROZEN. At that historical handoff,
Prompt 6.4 was ready/not started; its final closure below supersedes that status.

## Prompt 6.3 changed-file inventory

Paths below are relative to the repository root. Git has no committed baseline; this inventory
records this prompt's scoped edits rather than claiming all untracked repository files are new.

```text
.env.example
AGENTS.md
README.md
apps/api/app/core/config.py
apps/api/app/events/contracts.py
apps/api/app/implementation/persistence.py
apps/api/app/implementation/sandbox_client.py
apps/api/app/models/__init__.py
apps/api/app/models/execution.py
apps/api/app/models/verification.py
apps/api/app/orchestration/state.py
apps/api/app/verification/__init__.py
apps/api/app/verification/contracts.py
apps/api/app/verification/handler.py
apps/api/app/verification/persistence.py
apps/api/app/verification/service.py
apps/api/app/verification/state.py
apps/api/migrations/versions/20260904_0009_verification_history.py
apps/api/tests/test_database_migrations.py
apps/api/tests/test_models.py
apps/api/tests/test_verification.py
apps/api/tests/test_verification_handler.py
apps/api/tests/verification_db_cases.py
apps/web/lib/run-events.ts
apps/worker/README.md
apps/worker/src/issue_pr_worker/actors.py
scripts/sandbox.mjs
services/sandbox/Dockerfile
services/sandbox/image/workspace_read.py
services/sandbox/src/issue_pr_sandbox/control_service.py
services/sandbox/src/issue_pr_sandbox/docker_engine.py
services/sandbox/src/issue_pr_sandbox/runner.py
services/sandbox/tests/test_runner.py
services/sandbox/tests/test_workspace_read.py
services/sandbox/tests/test_repair_integration.py
tests/fixtures/repos/repair-node-npm/package.json
tests/fixtures/repos/repair-node-npm/package-lock.json
tests/fixtures/repos/repair-node-npm/src/value.js
tests/fixtures/repos/repair-node-npm/test/value.test.js
docs/AGENT_RUNTIME.md
docs/API_CONTRACT.md
docs/ARCHITECTURE.md
docs/DATA_MODEL.md
docs/DECISIONS.md
docs/PROJECT_STATE.md
docs/ROADMAP.md
docs/SANDBOX.md
docs/SECURITY.md
docs/TEST_STRATEGY.md
docs/VERIFICATION.md
```

No dependency installation, application lockfile change, Git commit/branch/remote mutation,
GitHub permission change, or live provider call was performed. The fixture lockfile is controlled
test data, not a new application dependency.

## Prompt 6.4 follow-on audit

The authorized execution UI now presents the persisted histories above, including full-suite and
targeted distinctions, repair lineage/confidence, application and stop outcomes. The audit repairs
output-ingestion redaction and bounded SSE replay only; no command/repair policy or runner image
changes. Verification failure excerpts and concise diagnosis fields are sanitized before storage.
The required post-repair guarded Docker regression now passes: operator `npm run verify:sandbox`
returned **5 passed, 79 deselected, 1 warning in 165.87s**, using immutable image
`sha256:ca7ce48162caa34b302fcd2e46f089dfaa1e216db82aeba48755622f53ced79e` and the documented
local-only runc flags. No relevant engineering code changed after that successful run. An earlier
transient Docker availability interruption is RESOLVED; the isolated bounded-unfixable rerun
passed before the final complete-suite pass. The OneDrive pytest cache warning is harmless to
correctness. Existing deterministic/DB/async evidence is retained without new engineering or
broad reruns. Production runsc/Kata remains NOT VERIFIED; live OpenAI remains BLOCKED by
`PROVIDER_RATE_LIMITED` / API billing. At this historical Phase 6 closure, Phase 7 had not started.
Exact Phase 6 status and evidence: [PHASE_6_AUDIT.md](PHASE_6_AUDIT.md). Current Phase 7 status:
[PHASE_7_AUDIT.md](PHASE_7_AUDIT.md).
