# Phase 7 Hardening, End-to-End Audit, and Freeze Gate

**Status:** PASS — Phase 7 is COMPLETE / AUDITED / FROZEN; deterministic, durable and mandatory
live GitHub real-PR exit evidence passes

**Date:** 2026-09-06

## Scope and outcome

This is the Prompt 7.3 whole-phase audit and final freeze gate. It covers frozen Prompt 7.1 review and human
decisions, frozen Prompt 7.2 approved publication, their integration, Phase 1–6 regression
boundaries, and Phase 8 scope leakage. It adds no product capability and does not implement
Phase 8.

The final inspection found no unresolved Phase 7 engineering defect. A real supported issue reached
one real pull request through the application after exact-artifact review, explicit approval and a
separate publication action. Read-only GitHub inspection independently confirms the result. The
earlier `WAITING_CAPABILITY` resume defect was repaired surgically before the successful live run;
its regression gates pass and its fix preserves the same durable work identity. No Phase 8,
generalized GitHub write, auto-merge, schema, migration, dependency or runtime capability was added
by this closure refresh.

The supported flow is coherent and remains:

```text
verified implementation
→ PREPARING_REVIEW
→ immutable review artifact
→ WAITING_APPROVAL
→ durable APPROVE
→ PR_CREATING
→ deterministic branch/tree/commit/non-force push/one PR
→ COMPLETED
```

The durable alternatives remain `WAITING_APPROVAL → REJECTED`, publication stale-base detection
to `BLOCKED_STALE_BASE`, and conditional cancellation before or between reconciled external steps.

## Verification results

| Gate | Exact result | Classification |
| --- | --- | --- |
| Focused API Phase 7 | `& '.\apps\api\.venv\Scripts\python.exe' -m pytest apps/api/tests/test_review.py apps/api/tests/test_review_handler.py apps/api/tests/test_publication.py -q` — 36 passed | PASS |
| Focused frontend Phase 7 | `npm run web:test -- tests/review-workspace.test.tsx tests/publication-workspace.test.tsx` — 2 files, 16 tests passed | PASS |
| Normal repository gate | `npm run verify` — web lint/type/build and 73 tests; API Ruff lint/format for 180 files, mypy for 161 sources, 349 passed/3 deselected; worker 1; scripts 1; sandbox 79 passed/5 deselected | PASS |
| Disposable PostgreSQL | `npm run verify:db` with guarded `issue_to_pr_waitcap_test` — 1 passed, 351 deselected in 71.95s | PASS |
| PostgreSQL + Redis async | `npm run verify:async` with the same disposable database and loopback Redis database 7 — 2 passed, 350 deselected in 34.39s | PASS |
| Documentation consistency | 30 Markdown files, 127 local links, balanced fences, no broken links/conflict markers/abandoned placeholders/stale current Phase 7 status | PASS |
| Deterministic GitHub integration | Controlled GitHub HTTP plus real PostgreSQL workflow/failure injection | PASS |
| Live GitHub mutation | Application-created PR #2 in `bhavyarustagi57/issue-to-pr-live-test`; GitHub independently confirms one open PR, one commit, one changed file, expected base/head and no merge | PASS |

An initial filtered frontend command used repository-relative paths after npm entered the web
workspace and found no files. The corrected command above passed; the invocation error is not
counted as engineering evidence or a product failure.

The database gate is the strongest safe deterministic Phase 7 E2E available. It carries a
purpose-built run through planning and implementation evidence, full verification/repair history,
`PREPARING_REVIEW`, durable artifact freeze, `WAITING_APPROVAL`, an authenticated decision,
publication acceptance, worker claim, exact GitHub object construction and canonical recovery.
It then reconstructs the same result through newly instantiated services and authenticated API
reads. GitHub is controlled at the HTTP boundary; PostgreSQL, API state, worker orchestration,
migrations, constraints, transactions and reconstruction are real.

## E2E and fault-path evidence

| Path | Evidence | Result |
| --- | --- | --- |
| Golden path | Exact reviewed artifact, durable approval, live-authority fixture, captured base, deterministic branch, validated full tree and commit, non-force ref update, one PR, durable URL and `COMPLETED`; fresh service/API reads return the same truth | PASS |
| Rejection | `PREPARING_REVIEW → WAITING_APPROVAL → REJECTED`; duplicate decision replay is stable, changed decision conflicts, publication with rejection fails before writes, refresh returns rejection | PASS |
| Stale base | Default branch SHA and branch-name drift before acceptance and after partial external progress enter `BLOCKED_STALE_BASE`; no rebase and no PR | PASS |
| Duplicate/retry | Concurrent and repeated decision/publication requests, duplicate worker claims and deterministic object retries preserve one operation, branch, commit and PR | PASS |
| Crash/restart | Expired review/publication leases, lost branch/commit/push responses, confirmed intermediate checkpoints and fresh service reconstruction recover without duplicate PR creation | PASS |
| Ambiguous PR | Externally created PR with lost response is found and adopted; the POST count remains one. If lookup remains absent, retries perform reads only and stop with `GITHUB_PR_OUTCOME_UNRESOLVED` | PASS |
| Authorization | Missing session, foreign user, wrong approval, wrong run/artifact/version, revoked access, insufficient installation permission, repository mismatch and changed live repository identity fail closed | PASS |
| Cancellation | Pre-write cancellation makes the claim inert; between-step cancellation retains confirmed external state; uncertain calls and confirmed PR state refuse cancellation pending truthful reconciliation | PASS |
| Frontend/SSE | Canonical initial load/refetch, reconnect refetch, stale/duplicate/foreign event rejection, approval-to-publication transition, rejection/stale-base/failure rendering and safe PR links remain server-derived | PASS |

## Prompt audits

### Prompt 7.1

The review worker consumes only final full-suite PASS evidence and exact accepted repair lineage,
reconstructs from the captured source SHA, freezes one digest-validated artifact, and reaches
`WAITING_APPROVAL` under the existing lease/version/generation fence. Owner-only decision routes
require live repository authorization, Origin, exact artifact/digest, `If-Match`, and durable
idempotency. Approval stays in `WAITING_APPROVAL`; rejection is terminal `REJECTED`. PostgreSQL
owns artifact and decision truth; browser/SSE state cannot approve. React renders exact bounded
text without HTML interpretation. No Prompt 7.1 code contains a GitHub mutation path.

`PROMPT 7.1 AUDIT: PASS`

### Prompt 7.2

Publication requires the immutable APPROVE record and rechecks actor/run/repository/artifact,
verification, approved version, generation, cancellation, live installation permissions, user
push authority, default branch and base SHA. The server derives the head ref and exact tree from
the artifact, rejects workflow paths, verifies every final non-tree entry, creates a fixed-parent
commit, and updates only the deterministic branch with `force: false`. Durable intent precedes
each write. Ambiguous branch/tree/commit operations reuse content-addressed identities; ambiguous
PR creation reconciles by exact marker/head/base/commit and never issues a second POST after an
uncertain result. The validated PR IDs and canonical GitHub URL precede `COMPLETED`. There is no
merge, default-branch update, arbitrary ref/content input, generalized GitHub proxy, or multi-PR
workflow.

`PROMPT 7.2 AUDIT: PASS`

### Prompt 7.3

The final integration inspection and all required safe gates pass. Existing tests cover the
complete chain and fault cases, and the designated scratch-repository run supplies the roadmap's
mandatory real-PR evidence. Status and audit documentation are synchronized, limitations remain
truthful, and no Phase 8 capability was introduced.

`PROMPT 7.3 AUDIT: PASS`

## Whole-phase security and durability audit

- **Approval boundary — PASS:** only a current immutable durable APPROVE record bound to the owner,
  run, repository, artifact digest, verification lineage, version and generation can start or
  continue mutation. Client booleans, refs, files and commit contents are rejected by strict input.
- **Exact approved content — PASS:** the artifact digest is recomputed on parse; base blobs and
  modes are checked; final recursive tree leaves must equal the expected approved map; commit tree,
  parent and message are reread before push. No model or sandbox regeneration occurs after approval.
- **Authorization and permission — PASS:** current user/install/repository access is revalidated at
  acceptance and every external step. Application policy requires Metadata read, Issues read,
  Contents write and Pull requests write. Workflow writes and unrelated mutations are denied.
- **Fencing — PASS:** run version, orchestration generation, job/checkpoint identity, attempt,
  execution owner and unexpired lease are locked and checked before every mutation. Cancel/recovery
  invalidates older work.
- **Stale base — PASS:** captured branch/SHA is compared before queueing and around every write;
  drift persists observed evidence and stops further new writes without rebasing or merging.
- **Idempotency — PASS:** unique durable decision/publication identities, request fingerprints,
  deterministic external names, per-step intent/confirmation and conservative PR reconciliation
  prevent duplicate branch workflow and duplicate PR creation.
- **Durability — PASS:** reviews, decisions, publication intent/status, external IDs, URL and run
  state live in PostgreSQL. Redis is queue/wakeup transport; SSE is a committed-state projection;
  browser storage holds request keys only.
- **Rendering and secrets — PASS:** untrusted paths/diffs/provider metadata/errors render as inert
  bounded text. Normalized safe codes replace provider bodies. Credentials remain within the
  server-side GitHub adapter and are absent from durable review/publication payloads and PR body.
- **State machine — PASS:** only the existing Phase 7 edges are used. Terminal states reject later
  transitions; conditional publication cancellation preserves partial external truth.

Residual risks remain as documented in [SECURITY.md](SECURITY.md): GitHub offers no transaction
across Git objects, refs and PR creation; an in-flight timed-out remote request may finish later;
unknown or encoded repository secrets cannot be detected universally. Deterministic identity and
conservative reconciliation contain these risks without fabricating success.

## Resolved orchestration defect before live closure

An older live run exposed a genuine recovery defect after entering `WAITING_CAPABILITY` while the
sandbox capability was unavailable: authenticated resume returned successfully but did not re-arm
the completed durable job. The surgical repair in `apps/api/app/orchestration/state.py` re-arms the
same `RunJob`, `OrchestrationCheckpoint` and `ImplementationAttempt`, increments `run.version`
exactly once, clears completion/lease fields and emits the existing bounded recovery event. It does
not inspect sandbox configuration, increment generation/attempt, replace immutable bindings or
weaken stale-worker fencing. Database coverage proves duplicate resume, stale-result rejection,
successful reclaim and a safe return to `WAITING_CAPABILITY` if resolution still fails.

Post-repair evidence passes: orchestration **23**, implementation/workspace **33**, worker **1**,
API **349 / 3 deselected**, guarded PostgreSQL **1 / 351 deselected**, Ruff format/lint and mypy.
The final successful live run then exercised configured sandbox dependency installation and full
verification. The earlier disabled-install run and cross-realm scratch assertion mismatch were
operator/fixture issues, not unresolved product defects.

## Database and migrations

Migration `20260904_0010` remains the immutable `review_artifacts`/`approvals` revision and
`20260904_0011` remains the durable `pull_request_records` revision. Upgrade order is linear:
`0009 → 0010 → 0011`. The guarded real PostgreSQL gate proves zero-to-head, downgrade to base,
re-upgrade, Alembic/model consistency, foreign keys, digest/version/status checks, one artifact and
decision per review, one publication per run/head/external PR, immutable review/decision rows,
immutable publication target/confirmed identities, concurrent duplicate rejection, and durable
checkpoint recovery. Unique constraints provide the reconciliation indexes used by canonical
run, branch, actor/key and external-PR lookups.

No Prompt 7.3 migration exists. No development or production database was migrated.

## Initial Prompt 7.3 changed-file inventory — historical

The final inventory is documentation-only: 12 existing Markdown files were modified and one audit
document was added. No file was removed.

```text
AGENTS.md
README.md
docs/ARCHITECTURE.md
docs/PHASE_6_AUDIT.md
docs/PHASE_7_AUDIT.md (new)
docs/PROJECT_STATE.md
docs/PUBLICATION.md
docs/REVIEW.md
docs/ROADMAP.md
docs/SANDBOX.md
docs/SECURITY.md
docs/TEST_STRATEGY.md
docs/VERIFICATION.md
```

The final documentation consistency check covers 30 Markdown files and 127 local links. Links and
fences are valid; no conflict marker, abandoned placeholder, or stale current Phase 7 status remains.

## Frozen boundaries and external evidence

Phases 1–6 remain COMPLETE / AUDITED / FROZEN. Phase 7.3 changes no sandbox/runtime, repository
execution, verification/repair algorithm, output ingestion/redaction or event replay behavior, so
the expensive Phase 6 Docker gate was not rerun. Its retained authoritative local-runc result is
`5 passed, 79 deselected, 1 warning in 165.87s`.

The designated scratch repository is `bhavyarustagi57/issue-to-pr-live-test`. A human operator ran
issue #1 through the real application from immutable base
`2edbbc2a6a3ffd37157445e80d8202fe92a63cf7`; the application recorded publication checkpoint and
confirmed step `PR_CREATED`, branch `issue-to-pr/1-ff3ed581908f49beadca91d026117704`, commit
`2266e018cfa7569c9773ac482fcb19ed344c2176`, and pull request #2. The application showed full-suite
PASS, zero repairs, durable approval of artifact
`31aa2df59f51f8d224efde07dd814e6b14b4520eee3c86ddbf1ff9764e9c0244`, and a separate publication
action. Approval alone caused no write.

Read-only GitHub inspection confirms PR #2 is OPEN with title `Approved implementation for issue
#1`, base `main`, the generated head branch, one commit and one changed file. The commit has the
captured base as its sole parent and changes only `app.js` with the approved four-line validation.
The PR body identifies issue #1, the approved artifact digest and full-suite PASS. The repository
shows exactly one open PR, while `main` still points to the captured base. No merge, force push,
default-branch mutation, second branch, second divergent commit or PR #3 was performed.

The live result is consistent with the durable `pull_request_records` model: unique run, branch,
actor/idempotency-key and external-PR identities; immutable approved target and confirmed external
identifiers; `PR_CREATED` requires PR ID/number/URL and commit SHA. The live database is not mounted
in the currently available local PostgreSQL cluster, so this audit relies on the operator-captured
application record plus independent GitHub confirmation rather than claiming a new direct DB read.

This final live-gate closure refresh changes only these ten documentation files:

```text
AGENTS.md
README.md
docs/ARCHITECTURE.md
docs/PHASE_7_AUDIT.md
docs/PROJECT_STATE.md
docs/PUBLICATION.md
docs/REVIEW.md
docs/ROADMAP.md
docs/SECURITY.md
docs/TEST_STRATEGY.md
```

No application, test, schema, migration, dependency, lockfile, configuration or runtime file was
changed by the closure refresh. No GitHub mutation was performed during the audit. The final
documentation check covers 30 Markdown files and 127 local links with no broken links, unbalanced
fences, conflict markers or TODO/FIXME placeholders.

`DETERMINISTIC GITHUB INTEGRATION: PASS`

`LIVE GITHUB MUTATION E2E: PASS`

`EXTERNAL GITHUB PERMISSION ACTIVATION: VERIFIED`

`LIVE OPENAI E2E: BLOCKED — PROVIDER_RATE_LIMITED / API billing`

`PRODUCTION HARDENED RUNTIME: NOT VERIFIED`

## Cross-phase and scope-leak checkpoint

Normal, database and async gates preserve PostgreSQL canonical truth, transient Redis, projection-
only SSE, immutable source/base identity, sandbox isolation, no host fallback, bounded autonomy,
verification-before-review, repair bounds, output redaction, replay bounds, fencing and
cancellation. Source and route searches found no Phase 8 product capability. Phase 8 remains NOT
STARTED and requires separate authorization.

`PHASE 8 IMPLEMENTATION LEAKED: NO`

`PHASE 7 AUDIT: PASS`

`PHASE 7 CROSS-PHASE CHECKPOINT: PASS`

`UNRESOLVED PHASE 7 ENGINEERING DEFECTS: NO`

`PROMPT 7.3 STATUS: PASS`

`PROMPT 7.3 COMPLETE/FROZEN: YES`

`PROMPT 7.1 AUDIT: PASS`

`PROMPT 7.2 AUDIT: PASS`

`PROMPT 7.3 AUDIT: PASS`

`PHASE 7 STATUS: COMPLETE/AUDITED/FROZEN`

`READY FOR PHASE 8: YES`
