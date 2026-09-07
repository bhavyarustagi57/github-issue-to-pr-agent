# Prompt 7.1 — Diff Review + Human Approval

**Status:** PASS / COMPLETE / FROZEN — Prompt 7.1 only; required gates and focused audit pass.
**Date:** 2026-09-04. This is the historical Prompt 7.1 slice record. The final Phase 7 audit found
no Prompt 7.1 defect and the 2026-09-06 live GitHub exit gate passed; see
[PHASE_7_AUDIT.md](PHASE_7_AUDIT.md).

**Historical slice boundary:** This records the frozen 7.1 gate. Subsequently authorized 7.2
publication is tracked in [PUBLICATION.md](PUBLICATION.md); 7.1's decision logic and immutable
records remain unchanged. Statements below about unavailable writes describe 7.1's endpoint.

## Scope and identity

This slice implements the canonical [roadmap](ROADMAP.md) review/decision boundary, including
PRD FR-RUN ownership/durability and FR-REVIEW requirements. It consumes Phase 6's verified
`PREPARING_REVIEW` handoff. It adds no GitHub writes, permissions, branch creation, commit,
push, pull request, auto-merge, revision workflow, shell, model call or repository execution.
GitHub permissions remain Metadata: read, Issues: read and Contents: read.

The review worker reads the existing final verification, complete original command suite,
implementation attempt, planning artifact and accepted repair lineage. It reuses exact captured
base-SHA GitHub acquisition and requires the original source archive SHA-256. Reconstruction is
pure in-memory byte processing: no target file is written or executed on the trusted host.
Each operation must match its preceding Git blob SHA; repair parent digests and pre-repair
workspace digests must match. The reconstructed manifest digest must equal the final passed
verification's unchanged before/after workspace digest. Failed, partial, targeted-only or
changed-suite verification cannot become a review artifact.

The immutable artifact binds run, repository, preparation, planning/implementation/final
verification IDs, captured base SHA, workspace digest, accepted repair IDs and command IDs.
Sorted changed files contain exact before/after UTF-8 content, file mode and deterministic
unified diff, including missing-final-newline markers. Its digest hashes the versioned canonical
JSON with sorted keys, compact separators and ASCII escaping, excluding the digest field itself.
Exact source bodies disambiguate empty files and line endings. Digest validation repeats on
acceptance and reads. Source read failures use safe normalized codes; transient source failures
use the existing bounded retry policy. Authorization is checked before source acquisition and
again before returning the artifact for fenced acceptance.

## Durable lifecycle and human decisions

After `VERIFICATION_PASSED`, the existing worker queues a review checkpoint transactionally.
Old handoffs and failed dispatch can use the existing authenticated resume action. Review uses
the same jobs, generation/version, lease, retry, recovery and cancellation machinery, with no
new queue or orchestrator. Only fenced completion freezes one artifact and transitions
`PREPARING_REVIEW → WAITING_APPROVAL`. Late/replayed workers cannot overwrite newer state.

An authenticated `APPROVE` or `REJECT` requires current live repository access, run ownership,
the exact artifact ID/digest, `If-Match` run version and an idempotency key. A transaction locks
the run, checks the completed review checkpoint and matching generation, inserts the decision,
increments the run version and appends a durable event/outbox entry. Approval stays in
`WAITING_APPROVAL` with `REVIEW_APPROVED`; rejection enters `REJECTED` with `REVIEW_REJECTED`.
No approval action queues PR work. There is no `APPROVED` run state.

Idempotency is scoped by actor/key hash, with a fingerprint including run, expected version,
artifact and decision. An identical retry returns the original decision; mismatched reuse or a
second decision conflicts. One final decision per artifact is supported in 7.1; changing one's
decision or requesting revision is not an implemented action. Cancellation retains historical
decisions but removes eligibility through canonical run state/generation. Historical replay is
an audit result, never permission to write. Current-head stale-base revalidation and approved
write eligibility belong to 7.2; this slice never rebases or changes the captured base.

Migration `20260904_0010` adds `review_artifacts` and `approvals`. Foreign keys preserve existing
run/checkpoint/verification/user associations; uniqueness protects one artifact per run, one
decision per artifact and actor/idempotency identity. Checks bound versions, digests, decision
values and stored JSON size. PostgreSQL triggers reject updates/deletes to both record types.
Future revisions/invalidation extensions require a separately authorized additive schema change;
there is no mutable approval flag or parallel canonical run store. The guarded migration gate
checks zero→head, downgrade/re-upgrade, ORM drift, durable reconstruction and immutability.

## API and UI

- `GET /api/v1/runs/{run_id}/review-artifact`: bounded canonical run version/sequence, optional frozen
  artifact and decision history; `decision_eligible` means a decision may be submitted, not
  permission for a GitHub write. Before freeze, returns no artifact rather than fabricated data.
- `GET /api/v1/runs/{run_id}/decisions`: bounded authenticated decision audit projection.
- `POST /api/v1/runs/{run_id}/decisions`: strict `APPROVE|REJECT`, exact artifact/digest,
  origin/CSRF validation, `If-Match`, `Idempotency-Key`; returns the durable decision or identical
  replay. All success responses use `Cache-Control: no-store`.

Missing sessions return 401, foreign runs 404, revoked access the existing normalized error,
malformed input 422, stale/conflicting decisions 409. Missing configured authentication is 503.
No browser-supplied repository ID, replacement content, command, argv, cwd or execution input
is accepted. No pull-request finalization endpoint is added.

Review readiness uses the existing orchestration and `run.state_changed` projections. Decisions
also emit `run.state_changed` with the new version and a decision reason code; approval's previous
and current state are both `WAITING_APPROVAL`. Dedicated planned review/approval event families
remain unimplemented. PostgreSQL/outbox commits precede transient publication, so Redis failure
does not lose a decision; existing bounded SSE replay remains unchanged.

The workspace refetches canonical review after SSE/reconnect, explicit refresh and decision
responses. It ignores aborted, older-version/sequence and foreign-run snapshots, replacing rather
than appending data. Session storage holds request keys only. Success labels require a canonical
decision response from the read endpoint, not a local click. Diff and source bodies render as
inert React text with keyboard-focusable scrolling; no HTML/ANSI interpreter is introduced.
The UI independently refuses approval of an oversized display. Execution history retains the
verification PASS projection in `WAITING_APPROVAL` and `REJECTED` and exposes the referenced
commands and accepted repair details. No historical execution output is rewritten.

## Bounds and residual limitations

- Source acquisition retains Phase 6's 20,000-file / 128 MiB archive and 8 MiB/file bounds.
  Existing outer stage timeout bounds acquisition; no new network exception or paid call exists.
- Review allows at most 30 changed files, three accepted repairs, five verification commands,
  262,144 characters and 4,096 lines per before/after file, and 2 MiB combined source/diff bytes.
  Oversized, empty-change, non-UTF-8, unsafe-control/ambiguous-path and detected-secret artifacts
  fail closed instead of becoming truncated or redacted approvable artifacts.
- Source secret detection covers known credential/private-key/connection-string patterns, not
  arbitrary encoded/unknown secrets. Authorized source is sensitive data. Exact source rendering
  must not use the terminal redactor, which intentionally suppresses ordinary assignments.
- The artifact covers accepted proposal/repair changes and the existing verified manifest;
  generated untracked outputs are not committed. Repair paths outside that manifest and
  executable delete/re-add mode changes are unsupported and fail closed. This introduces no
  stronger whole-filesystem/mode-integrity claim than the frozen Phase 6 evidence provides.
- One artifact/version and one final human decision per run are implemented. Retention/deletion
  requires an explicit operator design compatible with immutable audit records; no automatic
  deletion or revision capability is claimed.

`LIVE OPENAI E2E: BLOCKED — PROVIDER_RATE_LIMITED / API billing`

`PRODUCTION HARDENED RUNTIME: NOT VERIFIED`

The retained Phase 6 Docker evidence is local runc/TEST PROVIDER evidence. This slice changes no
runner/image, command execution, verification/repair algorithm, output ingestion or SSE replay.
Worker stage wiring and read projections extend the existing foundation; they do not reopen it.

## Verification evidence

- Focused builder/handler suite: `& '.\apps\api\.venv\Scripts\python.exe' -m pytest
  apps/api/tests/test_review.py apps/api/tests/test_review_handler.py -q` PASS, 22 tests (exit 0);
  controlled GitHub and
  persistence boundaries, real deterministic reconstruction, no paid provider or repository command.
- PostgreSQL gate: `npm run verify:db` PASS, 1 passed / 336 deselected in 31.79s, including
  controlled final-artifact acceptance, repeated delivery, lease recovery, stale worker fencing,
  concurrent idempotent decisions, both decisions, API reconstruction, missing/foreign/revoked
  access, stale versions/artifact mismatches, immutable row triggers and cancellation history.
  The disposable database is `issue_to_pr_prompt71_test`; no development/production migration.
- Frontend suite: 65 tests passed in 10 files at the last focused run, including inert review,
  approve/reject binding, stable retry keys, refresh reconstruction, oversized refusal and stale/
  foreign snapshots. Browser component evidence is distinct from a live-provider E2E run.
- Final `npm run verify`: PASS. Web 65 passed / 10 files; ESLint, TypeScript and production build
  pass. API 334 passed / 3 deselected; Ruff lint/format (169 files), strict mypy (151 sources),
  worker 1 passed, scripts 1 passed, sandbox deterministic 79 passed / 5 guarded deselected.
- Final `npm run verify:async`: PASS, 2 passed / 335 deselected in 16.82s after endpoint-name
  alignment. Whole Phase 7 E2E and freeze remain 7.3 work.

## Focused 7.1 audit

| Boundary | Evidence / result |
| --- | --- |
| Exact authorized scope | Review preparation and durable APPROVE/REJECT only. No revision, finalization, Phase 7 whole-phase audit/freeze or Phase 8 work. |
| Canonical durability | PostgreSQL artifacts/decisions/run version plus transactionally committed event/outbox; Redis/SSE are projection-only. Real DB reconstruction and concurrent identical requests pass. |
| Authorization | Owning session and live repository access on read/decision, origin check on POST, expected version and artifact/digest/generation checks; missing/foreign/revoked cases pass. |
| State integrity | Existing PREPARING_REVIEW → WAITING_APPROVAL and WAITING_APPROVAL → REJECTED only; approval remains WAITING_APPROVAL. Lease recovery and stale completion rejection pass. |
| Immutable artifact | Deterministic exact-base/repair reconstruction matches verified manifest; digest revalidation and DB update/delete triggers protect content and decisions. |
| Base/approval boundary | Captured base never changes; no live-head finalization or GitHub write path is introduced. Approval cannot queue external work. |
| Security/isolation | No target execution, host fallback, new sandbox input, server-secret flow or arbitrary shell. Source/diff are bounded inert text; output redaction and bounded SSE replay remain frozen. |
| Frozen regressions | Runner/image, execution policy, verification/repair algorithms, provider and GitHub adapter unchanged. Only worker stage wiring and read/UI projections extend to review. Normal/DB/async gates pass. |
| Claims | No paid-provider success, production hardening, real PR or whole Phase 7 completion claimed. Known external limitations remain unchanged. |

Initial development checks found formatting/import classification and typing issues; these were
corrected and the normal gate rerun. Final contract inspection aligned the endpoint with the
existing `/review-artifact` contract, followed by full normal/DB/async and focused rechecks. No failed engineering
check is counted as PASS. No expensive frozen Docker or blocked live-provider rerun was needed.

The repository remains entirely untracked with no commit-based diff baseline. A before/after
SHA-256 file inventory records the exact change set below; no unrelated work was discarded.

## Exact Prompt 7.1 change inventory

25 existing files changed; 16 files added; no files removed. The initial canonicalization edits
were already present in the baseline. Engineering hashes are unchanged since the final gates.
Dependency manifests/locks, configuration, GitHub adapters, sandbox code and older migrations
match the pre-implementation inventory.

Changed files:

```text
AGENTS.md
README.md
apps/api/app/implementation/query.py
apps/api/app/main.py
apps/api/app/models/__init__.py
apps/api/app/orchestration/state.py
apps/api/migrations/README.md
apps/api/tests/test_database_migrations.py
apps/api/tests/test_models.py
apps/web/app/globals.css
apps/web/components/analysis-panel.tsx
apps/web/components/execution-workspace.tsx
apps/web/components/planning-workspace.tsx
apps/worker/README.md
apps/worker/src/issue_pr_worker/actors.py
docs/AGENT_RUNTIME.md
docs/API_CONTRACT.md
docs/ARCHITECTURE.md
docs/DATA_MODEL.md
docs/DECISIONS.md
docs/GITHUB_INTEGRATION.md
docs/PROJECT_STATE.md
docs/ROADMAP.md
docs/SECURITY.md
docs/TEST_STRATEGY.md
```

Added files:

```text
apps/api/app/api/review.py
apps/api/app/models/review.py
apps/api/app/review/__init__.py
apps/api/app/review/build.py
apps/api/app/review/contracts.py
apps/api/app/review/handler.py
apps/api/app/review/service.py
apps/api/app/review/state.py
apps/api/migrations/versions/20260904_0010_review_decisions.py
apps/api/tests/review_db_cases.py
apps/api/tests/test_review.py
apps/api/tests/test_review_handler.py
apps/web/components/review-workspace.tsx
apps/web/lib/review-api.ts
apps/web/tests/review-workspace.test.tsx
docs/REVIEW.md
```

## Gate invocation and closure

The focused and normal commands above run from the repository root. The real infrastructure
commands used these process-local test settings (no `.env` or application configuration edit):

```powershell
$env:TEST_DATABASE_URL='postgresql+asyncpg://postgres@127.0.0.1:55632/issue_to_pr_prompt71_test'
$env:ALLOW_DATABASE_RESET_FOR_TESTS='1'
npm run verify:db
$env:TEST_REDIS_URL='redis://127.0.0.1:56379/7'
$env:ALLOW_ASYNC_INFRASTRUCTURE_TESTS='1'
npm run verify:async
```

The existing ignored portable PostgreSQL and Redis binaries were started on loopback for these
gates; both temporary processes were stopped after verification. Only the disposable test
database was migrated. No dependency installation, remote Git
operation, live GitHub mutation, provider call or development/production migration was performed.

Prompt 7.1 passes its focused and later whole-phase audit and is COMPLETE / FROZEN; see
[PHASE_7_AUDIT.md](PHASE_7_AUDIT.md).
Documentation consistency passes: 15 changed/new Markdown documents, 83 local link targets,
balanced fences, no conflict markers or duplicated route names; current status, API, schema,
permission and phase-boundary declarations agree. Historical Phase 6 audit records are retained.
At this historical handoff, the next action was separately authorized Prompt 7.2. Prompt 7.2 later
passed; Prompt 7.3 and the whole Phase 7 freeze gate later passed. At this historical handoff,
Phase 8 had not started; Prompt 8.1 has since passed and frozen the design-system specification.
No unresolved Prompt 7.1 engineering defect remains.
