# Prompt 7.2 — Approved GitHub PR Golden Path

**Status:** PASS / COMPLETE / FROZEN — Prompt 7.2 only; required engineering gates and focused audit pass.
**Date:** 2026-09-04. This is the historical Prompt 7.2 slice record. Prompt 7.3's final audit
found no Prompt 7.2 defect, and the 2026-09-06 live GitHub exit gate verified the supported
approved publication path; see [PHASE_7_AUDIT.md](PHASE_7_AUDIT.md).

## Supported workflow and authority

This implements the [canonical roadmap](ROADMAP.md) and PRD FR-PR-001–004 using the immutable
review and durable approval from [Prompt 7.1](REVIEW.md). PostgreSQL owns publication intent,
the run, approval, artifact and external identities; Redis/SSE remain projections/notifications.
The existing GitHub App user credential is used at the intersection of current user and App
installation access. No installation-token minting, new credentials or provider calls are added.

`POST /api/v1/runs/{run_id}/pull-request` accepts only `approval_id`, a required `If-Match` and
bounded `Idempotency-Key`. Exact Origin, authenticated owner and live repository access are
required. The server binds approval actor/run/artifact/digest/generation, the approval's original
version plus one, completed review checkpoint, final full verification and captured preparation.
Rejected, missing, mismatched, cancelled and stale approval cannot authorize publication.
Retries/recovery may change worker versions but never change the immutable approved version;
the operation retains that version and the separately fenced publication generation.

The request revalidates the current default branch and head and exact base-file identities before
queuing. It atomically creates one `pull_request_records` row, enters `PR_CREATING`, creates an
existing orchestration job/checkpoint and emits the existing durable state event/outbox.
No GitHub write runs in the HTTP handler. The response is a canonical snapshot with HTTP 202;
identical actor/key/request retries reconstruct the same operation, while changed reuse conflicts.
`GET` on the same path reconstructs operation/run version/sequence and confirmed PR URL, requires
owner/live read authorization and returns no-store. Queue dispatch failure leaves durable pending
work recoverable through the existing authenticated resume endpoint.

## Minimum permissions and external activation

Before 7.2: **Metadata: read; Issues: read; Contents: read.**

Application-side publication requires **Metadata: read; Issues: read; Contents: write;
Pull requests: write**, plus current user repository push authority and a non-archived repository.
Contents write permits Git objects and refs; Pull requests write permits the PR. These match
GitHub's [Git commit permission](https://docs.github.com/en/rest/git/commits#create-a-commit) and
[PR creation permission](https://docs.github.com/en/rest/pulls/pulls#create-a-pull-request).
No administration, workflows/Actions write, issue write or merge operation is requested.
Changes under `.github/workflows/` fail closed before any write rather than requesting workflows
permission. GitHub exposes permission bundles, so application policy additionally restricts their
use to this one approved workflow; it never auto-merges.

**External activation: NOT VERIFIED / operator action required.** No GitHub App setting or
installation grant was changed by this task. The App owner must configure Contents write and
Pull requests write, the installation owner must approve the updated grant, and user authorization
must be renewed if required. Existing read workflows remain available. Publication fails with
`GITHUB_WRITE_PERMISSION_REQUIRED` or a normalized authorization error when authority is absent.
Configured permission support is not evidence that a live installation has activated it.

## Deterministic publication and exact content

The head ref is `issue-to-pr/{canonical_issue_number}-{full_run_uuid_without_hyphens}`; no browser
or model supplies a destination ref. One repository/head and one run/operation are unique in
PostgreSQL. An already-existing branch before this run's first durable branch intent is a conflict,
even if it happens to point at the same base. A compatible branch found after an ambiguous
attempt is reconciled against the durable intent and exact expected base/commit.

The bounded worker sequence is:

1. Create/reconcile the canonical branch at the captured base.
2. Create the Git tree from the exact frozen UTF-8 after bodies and deletions. Verify old blob
   identities/modes and compare the resulting full leaf tree with the expected approved changes;
   unaffected blobs, submodules and modes must remain unchanged.
3. Create a commit with that tree and captured base as its only parent. Fixed metadata derives
   from run/digest and approval time; commit identity is re-read and checked before publishing.
4. Publish that commit to the canonical branch through a non-force Git ref update. Read and
   reconcile the current ref first; a foreign head fails closed. This Git Database API operation
   is the supported push equivalent; no local Git checkout, shell, force push or default-branch
   mutation is used.
5. Find or create one PR using canonical repository/head/base and the exact run/artifact marker.
   Persist PR ID, number, node ID, URL and commit SHA before `PR_CREATING → COMPLETED`.

PR text is bounded deterministic issue-number/run/artifact/verification context, not raw issue
instructions or model text. It references the issue without automatic closing keywords. Returned
head/base repository IDs, refs, commit and canonical github.com PR URL are validated. No PR
editing/commenting, branch deletion, general Git proxy, multiple-PR workflow or auto-merge exists.

## Durable checkpoints, retries and fencing

Each external step commits `*_ATTEMPTING` before the call, then commits the confirmed checkpoint
and identities afterward. `confirmed_step` retains the last confirmed external progress even when
the run later fails, is cancelled or blocks on stale base. Safe error codes and reconciliation
time are durable; raw responses, headers and tokens are not. Existing bounded stage attempts,
retry scheduling and lease recovery own retries; this adds no unbounded polling or alternate queue.

Before each write, the worker validates current run/state/version/generation, checkpoint, job,
execution owner, unexpired lease, cancellation and the durable approval. The bounded external
atomic step holds the existing job/checkpoint/run row locks against recovery/cancellation; it
does not hold a database transaction across the entire workflow. GitHub authorization and current
base are revalidated per step. GitHub and PostgreSQL cannot commit atomically: a lost response or
process crash leaves an explicit uncertain intent, which the next fenced worker reconciles.

Trees/commits use the same deterministic payload on retry. Refs are read and reused only at the
expected identity. PR lookup includes all PR states and rejects multiple/incompatible matches.
After ambiguous PR creation, an absent lookup result does **not** authorize a second POST; bounded
read-only retries end with `GITHUB_PR_OUTCOME_UNRESOLVED` if identity cannot be established.
This deliberately prefers no duplicate PR over guessing that a timeout means non-creation.
Confirmed PR success discovered after a lost response is recorded before considering subsequent
base drift; it is historical external success, not permission for another write.

## Stale base and cancellation

The API and worker compare the captured branch/SHA with live default-branch identity/head. A
changed SHA or default branch blocks the old run at `BLOCKED_STALE_BASE`, with observed head and
safe reason persisted. No new mutation follows detection, no automatic rebase occurs, and old
approval cannot be reused. A new run/review is required. GitHub has no transaction covering our
base read and remote mutation: concurrent external base changes after a check remain a race;
the next boundary rechecks and stops. Already-created objects are never deleted automatically.

The existing cancellation path now supports `PR_CREATING → CANCELLED` only between known external
steps. An in-flight or uncertain `*_ATTEMPTING` step rejects cancellation until reconciliation;
an already recorded PR is too late to cancel. Before work starts, cancellation invalidates the
generation and blocks the worker. Partial confirmed results remain visible after cancellation.
No earlier-phase cancellation semantics or state names are changed.

## UI, bounds and limitations

The publication panel displays durable approval, current run state, intent/confirmed checkpoint,
partial results, safe failure, stale base and the PR link only when persisted. Relevant existing
SSE/reconnect/refresh signals trigger canonical refetch; stale/foreign snapshots are ignored.
Client storage retains a request key only, never permission or success. Text renders inertly and
PR links independently reject non-GitHub/unsafe URLs. Review decision controls remain unchanged;
their copy now distinguishes approval from the separately authorized publication action.

Review bounds remain 30 files/2 MiB combined source and diff. Publication rejects truncated base
trees, bounds the existing 20,000-entry profile, caps new HTTP responses at 8 MiB and limits PR
lookup to fewer than 100 matching results. User-driven ref edits, closed/modified PRs and ambiguous
operations may require operator investigation; no broad recovery console or cleanup is added.
The approved manifest does not claim stronger whole-filesystem/mode attestation than Phase 6/7.1.

## Verification and current evidence

Focused publication/review regression passes 36 tests; the frontend suite passes 73 tests in
11 files. The real PostgreSQL gate passes 1 test / 351 deselected in 80.95s, including 17 controlled
publication scenarios plus the retained foundation checks. The real PostgreSQL/Redis/API/worker/
SSE async gate passes 2 tests / 350 deselected in 35.44s. Final `npm run verify` passes: web lint,
types, production build and 73 tests; API lint/format (180 files), mypy (161 sources), 349 tests
/ 3 deselected; worker 1 test; repository scripts 1 test; sandbox deterministic 79 / 5 deselected.
GitHub HTTP and authorization boundaries are explicitly controlled in deterministic tests. Whole
Phase 7 deterministic hardening and audit were subsequently completed by Prompt 7.3. The separate
2026-09-06 designated scratch-repository run verifies the real approved write path and permission
activation; exact live evidence is in [PHASE_7_AUDIT.md](PHASE_7_AUDIT.md).

`LIVE OPENAI E2E: BLOCKED — PROVIDER_RATE_LIMITED / API billing`

`PRODUCTION HARDENED RUNTIME: NOT VERIFIED`

The retained Phase 6 local Docker result is `5 passed, 79 deselected, 1 warning in 165.87s`.
No sandbox/runtime, verification/repair algorithm, output ingestion/redaction or SSE replay code
is changed. Only publication orchestration/cancellation and truthful post-review read/UI
projections extend the existing foundation. No dependency, lockfile or configuration change.

## Exact verification commands

From the repository root:

```powershell
& '.\apps\api\.venv\Scripts\python.exe' -m pytest apps/api/tests/test_publication.py apps/api/tests/test_review.py apps/api/tests/test_review_handler.py -q
npm run verify
$env:TEST_DATABASE_URL='postgresql+asyncpg://postgres@127.0.0.1:55632/issue_to_pr_prompt72_test'
$env:ALLOW_DATABASE_RESET_FOR_TESTS='1'
npm run verify:db
$env:TEST_REDIS_URL='redis://127.0.0.1:56379/7'
$env:ALLOW_ASYNC_INFRASTRUCTURE_TESTS='1'
npm run verify:async
```

These process-local test settings did not edit application configuration. Existing ignored
portable PostgreSQL/Redis were started on loopback and stopped after testing. Only the disposable
test database was created/migrated. No dependency installation or live Git/GitHub write occurred.

During development, checks exposed new migration statement grouping, test fixture ID collisions,
typing/import issues, and an accidental presentation-text encoding change; each was corrected.
The old 7.1 test that asserted the finalization route was absent was updated to assert that an
unvalidated 7.2 request is rejected. Required affected gates were rerun successfully; no failed
result is counted as PASS and no frozen-phase defect was claimed.

## Focused Prompt 7.2 audit

| Invariant | Evidence / result |
| --- | --- |
| Approval/target authority | Durable actor/run/artifact/digest/version/generation and verification checks; missing, rejected, foreign, mismatched and stale requests reject before writes. |
| Least privilege | Live App installation Contents/Pull requests write and user push checks; workflow-file writes forbidden; required external activation verified by the 2026-09-06 live gate. |
| Exact publication | Old blob/mode validation, exact after/deletion payload, full leaf-tree comparison and commit parent/tree/message verification; injected unapproved tree stops before push. |
| Deterministic identity | One run/record, unique repository/head and repository/PR; full run UUID branch; fixed commit metadata and persisted immutable IDs. |
| External recovery | Real DB plus controlled HTTP lost-response tests for branch/commit/push/PR; one PR POST on successful ambiguous recovery; unresolved creation uses bounded reads only. |
| Fencing/cancellation | Lease/version/generation checks before every mutation; expired worker/recovery, pre-write cancel, between-step cancel and uncertain-step refusal pass. |
| Stale base | Captured head/default branch compared before acceptance and each step; before-write and partial-write stale cases stop with durable evidence; no rebase. |
| Canonical UI/API | Durable GET and identical POST replay reconstruct PR; 8 publication component cases cover approval gate, stable keys, inert text, stale/foreign responses and safe URL. |
| Frozen foundation | No sandbox, execution/verification/repair algorithm, ingestion/redaction or SSE replay change. Necessary new publication stage/cancellation and read/UI extensions only. |
| Scope and truthful claims | No general writes, merge, 7.3, Phase 8 or whole-phase freeze; live GitHub/OpenAI/runtime limitations remain explicit. |

## Exact change inventory

26 existing files modified; 15 files added; no files removed. The repository has no tracked
commit baseline, so a pre-task SHA-256 inventory distinguishes this task from existing untracked
work. No existing user work was discarded. Engineering inputs were frozen after final verification.
Documentation consistency passes across 15 changed/new Markdown files and 98 local links, with
balanced fences, no conflict markers, and consistent current scope/state/permission declarations.
No engineering file changed after the final passing gate; no files were removed.

Modified:

```text
AGENTS.md
README.md
apps/api/app/domain/run_lifecycle.py
apps/api/app/implementation/query.py
apps/api/app/main.py
apps/api/app/models/__init__.py
apps/api/app/orchestration/state.py
apps/api/migrations/README.md
apps/api/tests/review_db_cases.py
apps/api/tests/test_database_migrations.py
apps/api/tests/test_models.py
apps/api/tests/test_review.py
apps/web/components/analysis-panel.tsx
apps/web/components/review-workspace.tsx
apps/worker/README.md
apps/worker/src/issue_pr_worker/actors.py
docs/API_CONTRACT.md
docs/ARCHITECTURE.md
docs/DATA_MODEL.md
docs/DECISIONS.md
docs/GITHUB_INTEGRATION.md
docs/PROJECT_STATE.md
docs/REVIEW.md
docs/ROADMAP.md
docs/SECURITY.md
docs/TEST_STRATEGY.md
```

Added:

```text
apps/api/app/api/publication.py
apps/api/app/github/publication.py
apps/api/app/models/pull_request.py
apps/api/app/publication/__init__.py
apps/api/app/publication/contracts.py
apps/api/app/publication/handler.py
apps/api/app/publication/service.py
apps/api/app/publication/state.py
apps/api/migrations/versions/20260904_0011_publication.py
apps/api/tests/publication_db_cases.py
apps/api/tests/test_publication.py
apps/web/components/publication-workspace.tsx
apps/web/lib/publication-api.ts
apps/web/tests/publication-workspace.test.tsx
docs/PUBLICATION.md
```
