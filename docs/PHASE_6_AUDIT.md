# Phase 6 audit and Prompt 6.4 execution workspace

**Date:** 2026-09-04

**Status:** PASS — COMPLETE / AUDITED / FROZEN. Engineering, deterministic/DB/async gates and
the operator's final post-repair guarded Docker regression pass. Prompts 6.1–6.4 are PASS / FROZEN.
At this Phase 6 freeze, Phase 7 was ready for separate authorization and had not begun. Phase 7's
later deterministic audit is clean, but its live exit gate is blocked; see
[PHASE_7_AUDIT.md](PHASE_7_AUDIT.md).

## Execution read model and UX

`GET /api/v1/runs/{run_id}/execution-workspace` requires the owning application session and
current live GitHub repository authorization. It returns `Cache-Control: no-store`. No mutation
method, command input, shell, stdin, arbitrary argv/cwd, Docker control or new table is added.
The query reuses implementation attempts, verification attempts, execution commands/output chunks,
and orchestration checkpoints. A short shared aggregate lock makes its bounded multi-table read
coherent with fenced writers; external authorization occurs before that lock.

The response carries run state/version/event sequence, cancellation/failure, up to 40 newest
attempts in generation/delivery order, exact attempt/parent/implementation IDs, repair number,
timestamps, safe diagnosis/confidence/affected paths, application result, target status, stop codes,
and at most five ordered commands per attempt. Commands expose only revalidated fixed argv and root
cwd, policy class, recorded timestamps/duration/exit, scope, canonical normalized outcome, timeout,
runner truncation, byte counts, and redacted stdout/stderr excerpts. Replacement bodies, provider
objects, prompts/private reasoning, environment dictionaries and credentials are excluded.

At most four earliest chunks per command are read, subject to a 65,536-character aggregate output
budget. Each stream is additionally capped at 4,096 characters by backend sanitization. Explicit
`excerpt_truncated` distinguishes the display limit from the runner's `output_truncated` limit;
raw byte counts remain unchanged. Attempt omission has `history_truncated`. This is an excerpt
view, not a full log export; no pagination or arbitrary file download is claimed.

The workspace reconstructs from this endpoint on URL reload and explicit refresh. Existing SSE
triggers coalesced canonical refetches, including reconnect; event content is never appended as
terminal truth. Sequence/run-ID checks ignore duplicate, stale and foreign events. Abort guards
reject obsolete requests, and snapshot reconciliation rejects older run versions/event sequences.
Stable attempt/command IDs prevent replay from duplicating evidence. A completion race is resolved
using the newer canonical execution response's run state/version, not the event's assertion.

The read-only panel shows initial execution, verification after N repairs, retained failed delivery
history, parent identity, concise diagnosis/confidence, affected files, accepted application,
targeted versus full checks and bounded-stop reasons. Policy, tooling/infrastructure, timeout,
truncation and code failure remain distinct. A pending command under a terminal run is explicitly
last-recorded evidence, not proof of a still-running process. Cancellation uses the existing
authenticated/version-guarded endpoint. `PREPARING_REVIEW` is a verified handoff only, never generic
completion, approval or PR creation. The accepted planning proposal is labeled historical once
execution begins; the existing resume endpoint is available to start isolated implementation.

React renders output as inert text in focusable bounded scrolling regions; no ANSI interpreter,
HTML injection or interactive terminal is used. Frontend output is independently limited to
65,536 characters, 40 attempts and five commands each. Empty streams, long lines and omissions
are visible; status is textual, not color-only. Existing responsive layout is preserved.

## Frozen defects and targeted repairs

1. **PHASE 6 FROZEN DEFECT DISCOVERED — output ingestion lacked redaction.** The execution sink
   decoded and persisted arbitrary repository stdout/stderr and copied it into the outbox. This
   violated the server-side secret-pattern ingestion contract even though the sandbox correctly
   receives no application secrets. New output is sanitized before both durable insert and event
   projection. Detected token/DSN/header/environment/long credential-like lines are withheld;
   terminal controls are stripped. Incomplete and continued streaming lines are conservatively
   withheld so a split marker/value cannot bypass chunk-local scanning. This may hide harmless
   fragments and assignments; the UI explicitly says so. No plaintext buffering is introduced.
   Deterministic content-bound chunk UUIDs retain changed-byte replay rejection even when two
   different secret strings have identical redacted output. UUIDs are internal, not output content.
   Verification excerpts and concise diagnosis summaries/evidence are sanitized before storage;
   historical output is sanitized again at REST/planning-timeline/SSE read boundaries.
2. **PHASE 6 FROZEN DEFECT DISCOVERED — unbounded SSE backlog read.** Execution can create thousands
   of output events, but replay previously selected the entire remaining backlog. Each query now
   reads at most 200 events, drains full batches in order, and checks disconnect between batches.
   PostgreSQL replay, authorization, durable IDs and Redis-wakeup semantics are unchanged.

No runner/image, command policy, resource/network setting, proposal application, state graph,
retry/repair bound, permission, schema/migration or dependency was changed. Redaction is
conservative detection, not proof that arbitrary encoded/unknown secrets can always be recognized.
Existing stored history is not rewritten; legacy read surfaces are protected. No production
data-cleanup or historical-secret-erasure claim is made. Pre-repair chunks have random IDs, not
the new content-bound identity: replaying an old active chunk under the new sink fails closed
rather than accepting unverifiable byte identity. Historical reads remain available; active
old-worker handoff must use existing fenced recovery/new delivery, not mixed-version replay.

## Whole-phase contract audit

| Area | Inspected evidence and conclusion |
| --- | --- |
| 6.1 isolation | PASS / FROZEN. `runner.py`, `docker_engine.py`, `settings.py`, archive/bootstrap/path contracts and deterministic abuse tests retain immutable source/session/run/repository/preparation/branch/SHA identity, no host fallback/mount/socket, network-none, non-root target execution, read-only root, no privileges/capabilities, bounded CPU/memory/PIDs/tmpfs/time/output and ownership-checked cleanup. Bootstrap's fixed root helper is not repository execution. Local runc opt-in is rejected in production. Post-repair local runtime revalidation passes below. |
| 6.2 execution | Exact-SHA source assembly and digest checks; image-owned all-before-mutation proposal validation; failure destroys ephemeral state; deterministic root npm/pnpm discovery; conflicting/missing/unsupported metadata fails closed; install is elevated/default-denied; arbitrary argv/cwd cannot pass typed policy. Commands/chunks/outbox are durable and bounded. Redaction repair above closes the discovered ingestion gap. |
| 6.3 verification/repair | Full original discovered suite required; command-level target only when identifiable; targeted-only acceptance rejected. Conservative normalization blocks policy/infrastructure/install/timeout/truncation rather than authorizing repair. Confidence 0.7, max three repairs, repeated-failure detection, bounded provider/current-source context, exact current blobs and immutable accepted repair lineage remain enforced. Fresh sessions replay only accepted repairs. `PREPARING_REVIEW` has no Phase 7 worker/action. |
| 6.4 projection | Authenticated bounded canonical query and read-only UI, history reconstruction, explicit omissions/outcomes/lineage, duplicate/stale suppression and reconnect refetch; no new state owner or shell. Tests include actual PostgreSQL reconstruction separately from controlled frontend/SSE cases. |

The durability audit inspects `DatabaseExecutionSink`, `VerificationSink`, `CompleteVerification`,
verification job preparation/retry, orchestration claim/complete/fail/recover/cancel, and worker
dispatch. PostgreSQL owns attempts, commands, chunks, versions, generations and checkpoints.
Writes require matching run/stage/generation/version/checkpoint/job/lease owner; duplicate active
delivery is a no-op, retries append delivery history, and failed partial repairs are not accepted.
Cancellation advances version/generation and marks attempts/checkpoints/jobs, preventing late
completion. Verification's 250 ms ownership watchdog and handler cleanup remain; initial execution
uses checkpoint/output fencing and the existing outer stage timeout. No new cleanup-speed claim.
Explicit authenticated resume remains the recovery trigger; there is no automatic recovery scanner.

### Formal Phase 1–6 cross-phase checkpoint

The contract chain remains platform/session → live authorized repository/issue → immutable
preparation/run snapshot → exact-SHA deterministic index/context → bound typed planning proposal →
separate isolated implementation → fixed discovered execution → full verification/bounded repair
→ `PREPARING_REVIEW`. The query cannot replace preparation/SHA, expand repository authorization,
alter planner/context digests, transition state or authorize a write. Existing session cookies,
OAuth navigation/state/expiry/PKCE, exact origins/CORS, provider secret boundary and read-only
GitHub permissions (`Metadata: read`, `Issues: read`, `Contents: read`) are unchanged.

Scope search and route/model/worker inspection find no branch/commit/push/PR creation, approval
mutation, final review artifact, PR URL or auto-merge implementation. Future schema/architecture
descriptions are not implemented capability. **Formal cross-phase contract checkpoint: PASS.**
This is inspected contract and layered test evidence, not a combined live-provider golden path;
the whole-phase final gate now passes with the supplied post-repair Docker regression below.
Prompts 6.2, 6.3 and 6.4 are also PASS / FROZEN. The completed security, durability, idempotency,
fencing, cancellation and scope audits remain PASS; no unresolved Phase 6 engineering defect remains.

## Verification evidence

- Focused backend execution-workspace/implementation/verification: **72 passed, 243 deselected**.
- Frontend full component/client/SSE regression: **57 passed**, 9 files.
- Final guarded PostgreSQL 17.11: **1 passed, 314 deselected in 23.27s**, including new output ingestion,
  content-bound replay, owning-session history reload, unauthorized owner/missing-session rejection,
  repair lineage, target/full evidence and no Phase 7 dispatch. Schema remains revision 0009.
- Clean final async regression: **2 passed, 313 deselected in 31.46s** on PostgreSQL + Redis
  8.10.1 + API + worker + SSE; no warning. No checks were weakened.
- Final `npm run verify`: **PASS**. Web **57 passed / 9 files**, production build, ESLint and
  TypeScript; Ruff lint/format (**157 files**), strict mypy (**140 source files**); API **312 passed,
  3 deselected**; worker **1 passed**; scripts **1 passed**; sandbox **79 passed, 5 deselected**.
  Earlier development runs caught import ordering, strict typing, render-local mutation lint and
  an incorrect test marker; all were corrected and the complete final normal gate rerun successfully.
- Final documentation checks: local Markdown targets resolve; new deliverables contain no
  conflict markers or abandoned TODO/FIXME placeholders. Hash-snapshot comparison confirms the
  scoped inventory below and unchanged runner/image, migrations, dependencies and lockfiles.

**REAL DOCKER GATE: PASS — operator-supplied post-repair evidence.** The complete
`npm run verify:sandbox` suite was rerun from scratch and passed **5 passed, 79 deselected,
1 warning in 165.87s (0:02:45)**. It used the unchanged immutable image
`sha256:ca7ce48162caa34b302fcd2e46f089dfaa1e216db82aeba48755622f53ced79e` with
`SANDBOX_ENV=local`, `SANDBOX_OCI_RUNTIME=runc`,
`SANDBOX_ALLOW_UNHARDENED_LOCAL_RUNTIME=1` and `ALLOW_SANDBOX_INTEGRATION_TESTS=1`.
This supersedes the missing post-repair result; the earlier 6.3 five-test pass remains historical.

**RESOLVED local runtime interruption:** An initial run had 4 passes and one
`bounded-unfixable` failure with `SANDBOX_UNAVAILABLE` when Docker runtime discovery returned
non-zero. `docker info --format '{{json .Runtimes}}'` then returned exit 0. The isolated failed
scenario passed (`1 passed, 1 warning in 102.02s`) before the authoritative complete rerun above.
This was a transient local Docker availability interruption, not an additional engineering defect;
no runtime correction was made. The remaining OneDrive-backed `PytestCacheWarning` concerned
cache-write permissions only and did not affect test correctness.

**Evidence continuity:** Git inspection confirms an untracked repository with no commits; no
commit-based diff proof is claimed. Current SHA-256 hashes match the pre-operator post-repair
session evidence for 44 relevant code/test files, covering execution, output ingestion, verification,
SSE, sandbox runtime/image, worker, orchestration, auth and execution UI. Together with session
history and file timestamps, this confirms no relevant engineering code changed after the final
successful operator run. This closure changes documentation only, with a before/after file-hash
check. Existing focused/normal/DB/async evidence is retained; no broad test rerun was needed.
These layered gates still do not establish a combined PostgreSQL-worker-Docker-live-provider
end-to-end proof or production hardening.

**LIVE OPENAI E2E:** BLOCKED — `PROVIDER_RATE_LIMITED` / API billing. Scripted tests remain TEST
PROVIDER evidence; no key, credit, paid call or billing bypass was requested.

**PRODUCTION HARDENED RUNTIME:** NOT VERIFIED. Production requires an immutable deployment image
and configured runsc/supported Kata. Local Docker/runc does not establish production hardening.

## Exact changed-file inventory

Compared against the pre-Prompt-6.4 content-hash snapshot (the repository has no commits and is
entirely untracked), these 32 files changed. Existing unrelated work was preserved.

- `README.md`
- `AGENTS.md`
- `docs/VERIFICATION.md`
- `docs/TEST_STRATEGY.md`
- `docs/SECURITY.md`
- `docs/SANDBOX.md`
- `docs/ROADMAP.md`
- `docs/PROJECT_STATE.md`
- `docs/PHASE_6_AUDIT.md` (new)
- `docs/DECISIONS.md`
- `docs/DATA_MODEL.md`
- `docs/ARCHITECTURE.md`
- `docs/API_CONTRACT.md`
- `docs/AGENT_RUNTIME.md`
- `apps/web/tests/execution-workspace.test.tsx` (new)
- `apps/web/tests/analysis-panel.test.tsx`
- `apps/worker/README.md`
- `apps/web/lib/execution-api.ts` (new)
- `apps/api/tests/test_execution_workspace.py` (new)
- `apps/api/tests/verification_db_cases.py`
- `apps/web/app/globals.css`
- `apps/web/components/planning-workspace.tsx`
- `apps/web/components/execution-workspace.tsx` (new)
- `apps/web/components/analysis-panel.tsx`
- `apps/api/app/main.py`
- `apps/api/app/verification/service.py`
- `apps/api/app/implementation/redaction.py` (new)
- `apps/api/app/implementation/query.py` (new)
- `apps/api/app/implementation/persistence.py`
- `apps/api/app/api/execution.py` (new)
- `apps/api/app/api/events.py`
- `apps/api/app/planner/query.py`

## Documentation-only final closure

The final operator-evidence closure changed only these status/evidence documents:
`AGENTS.md`, `README.md`, `docs/PROJECT_STATE.md`, `docs/ROADMAP.md`, `docs/PHASE_6_AUDIT.md`,
`docs/VERIFICATION.md`, `docs/SANDBOX.md`, `docs/AGENT_RUNTIME.md`, `docs/ARCHITECTURE.md`,
`docs/SECURITY.md`, `docs/TEST_STRATEGY.md` and append-only `docs/DECISIONS.md`.
The earlier 32-file list records engineering work, not changes made by this closure.
Document-link/status checks pass; all non-documentation file hashes are unchanged during closure.
No production code, sandbox code, tests, frontend/API/SSE behavior, schemas, migrations,
dependencies, configuration or runtime behavior changed. No engineering gate was rerun.

## Handoff

Phase 6 is COMPLETE / AUDITED / FROZEN. Await separate Phase 7 authorization; readiness is not
permission to implement it. No Git commit, remote,
branch, dependency, lockfile, environment variable, application schema or migration changed.
The new disposable `issue_to_pr_prompt64_test` database and existing loopback test infrastructure
are test-only, not development/production migration evidence. The PostgreSQL and Redis processes
started for these gates were stopped cleanly; ignored test data/logs remain available. No production
or development database was migrated. No full authenticated browser + Docker + live OpenAI smoke
test was performed; frontend, real database, and real async infrastructure were verified in layers.

PROMPT 6.4 STATUS: PASS
PROMPT 6.4 COMPLETE/FROZEN: YES
PHASE 6 AUDIT: PASS
PHASE 6 CROSS-PHASE CHECKPOINT: PASS
PHASE 6 STATUS: COMPLETE/AUDITED/FROZEN
READY FOR PHASE 7: YES
