# 15-Day MVP Roadmap

**Project:** GitHub Issue → PR Autonomous Coding Agent

**Roadmap status:** Authoritative 10-phase sequence

**Current phase:** Phase 9 — COMPLETE / AUDITED / FROZEN; Phases 1–8 remain frozen

**Current prompt:** 9.4 — Final Production-Readiness Hardening — PASS / COMPLETE / FROZEN

**Next action:** Phase 10 is ready but NOT STARTED and requires separate user authorization

**Total planned prompts:** 33

## Project objective

Deliver one real, deployed, observable, bounded, and human-approved workflow that turns a sufficiently scoped GitHub issue into a tested pull request. The system must understand a captured repository revision, choose bounded context, plan with structured outputs, modify and verify code only in isolation, perform bounded repair, expose the exact diff, require approval, and make idempotent GitHub writes.

The roadmap delivers this frozen golden path:

```text
Connect GitHub
→ Choose repository
→ Select issue
→ Create run
→ Analyze repository
→ Show selected context
→ Produce implementation plan
→ Apply patch inside sandbox
→ Run tests
→ Observe failure where applicable
→ Diagnose
→ Repair
→ Re-run tests
→ Pass
→ Generate final diff
→ Human review
→ Approve
→ Create branch
→ Commit
→ Create pull request
→ Show PR URL
→ Show execution summary
```

Its permanent safety and execution invariant is:

```text
Issue
→ repository understanding
→ bounded context
→ structured plan
→ isolated implementation
→ bounded verification
→ bounded repair
→ exact diff
→ explicit human approval
→ idempotent GitHub PR creation
```

Calendar targets are secondary to gates. If a phase gate fails, repair the phase before advancing.

Later prompts must adapt to repository reality. Do not blindly execute all 33 prompts from a frozen script if verified implementation reality requires a bounded correction. Product fundamentals, approval boundaries, and security boundaries must not be silently changed.

## Current status

| Phase | Status | Prompt status |
| --- | --- | --- |
| Phase 1 | **PASS** | 1.1 COMPLETE; 1.2 COMPLETE; 1.3 COMPLETE; final gate PASS |
| Phase 2 | **PASS** | 2.1 COMPLETE; 2.2 COMPLETE; 2.3 COMPLETE; final gate PASS |
| Phase 3 | **PASS / FROZEN** | 3.1 COMPLETE / PASS; 3.2 COMPLETE / PASS; 3.3 COMPLETE / PASS; final gate PASS |
| Phase 4 | **PASS / COMPLETE** | 4.1, 4.2, and 4.3 COMPLETE / PASS; final gate PASS |
| Phase 5 | **PASS / COMPLETE** | 5.1–5.4 COMPLETE / PASS; final gate PASS |
| Phase 6 | **COMPLETE / AUDITED / FROZEN** | 6.1–6.4 COMPLETE / PASS / FROZEN; final gate and cross-phase checkpoint PASS |
| Phase 7 | **COMPLETE / AUDITED / FROZEN** | 7.1–7.3 PASS / COMPLETE / FROZEN; deterministic, durable and live GitHub real-PR exit gates PASS |
| Phase 8 | **COMPLETE / AUDITED / FROZEN** | 8.1–8.3 PASS / COMPLETE / FROZEN; final gate and cross-phase checkpoint PASS |
| Phase 9 | **COMPLETE / AUDITED / FROZEN** | 9.1–9.4 PASS / COMPLETE / FROZEN; final gate and cross-phase checkpoint PASS |
| Phase 10 | **NOT STARTED** | All prompts NOT STARTED |

Prompts 1.1 and 1.2 freeze product requirements and architecture/contracts respectively. Prompt
1.3 finalized the operating contract, project-state protocol, reproducible command surface, and
minimal repository shell. All Phase 1 prompts and the final gate passed on 2026-08-29. Prompt 2.1
then established the verified FastAPI/PostgreSQL/ORM/migration foundation. Prompt 2.2 added the
verified Redis/Dramatiq worker, lifecycle/CAS, durable event/outbox, and backend SSE slice. Prompt
2.3 completed the real browser API/event projection, guarded diagnostic workspace, reconnect path,
and whole-phase audit. The Phase 2 gate passed on 2026-08-29. Prompt 3.1 now has a production
GitHub App user-auth/repository-read implementation, passing automated/PostgreSQL checks, and a
completed real-account private-repository/revocation/reinstallation smoke. Prompt 3.1 passed on
2026-08-31. Prompt 3.2's authorized issue reads and immutable pre-run
issue/default-branch/base-SHA preparation, including the repaired live idempotency replay, passed
on 2026-08-31. Prompt 3.3 completed the real typed repository/issue/detail/preparation browser
flow, stale-state and failure hardening, and whole-phase audit. The Phase 3 gate passed on
2026-09-01 without starting repository analysis or adding GitHub writes.
Prompt 4.1 then added the deterministic exact-prepared-SHA repository index, bounded read-only
commit/tree/blob acquisition, structure and lightweight code signals, explicit limits/partial
outcomes, and fixture-backed regression evidence. It passed on 2026-09-01 without adding run
creation, persistence, issue relevance/context selection, analysis UI, execution, or GitHub writes.
Prompt 4.2 then added deterministic prepared-issue signal extraction, explicit explainable ranking,
bounded one-hop relationship/test/package expansion, file/byte/estimated-token selection, partial
and weak-evidence outcomes, and repeatable context digests. It passed without adding persistence,
run orchestration, API/event/UI plumbing, provider/model work, execution, or GitHub writes.
Prompt 4.3 now integrates those frozen engines into authenticated, idempotent run creation and a
bounded Dramatiq analysis worker. PostgreSQL stores versioned exact-SHA index/context artifacts and
real progress/outbox events; the workspace reconstructs canonical analysis and shows repository
structure, ranked context, confidence, reasons, budgets, partial/weak outcomes, retry, and
cancellation. The Phase 4 audit and Phase 1–4 checkpoint pass without model, execution, or GitHub
write scope.

## Prompt distribution

| Phase | Prompts | IDs |
| --- | ---: | --- |
| Phase 1 | 3 | 1.1, 1.2, 1.3 |
| Phase 2 | 3 | 2.1, 2.2, 2.3 |
| Phase 3 | 3 | 3.1, 3.2, 3.3 |
| Phase 4 | 3 | 4.1, 4.2, 4.3 |
| Phase 5 | 4 | 5.1, 5.2, 5.3, 5.4 |
| Phase 6 | 4 | 6.1, 6.2, 6.3, 6.4 |
| Phase 7 | 3 | 7.1, 7.2, 7.3 |
| Phase 8 | 3 | 8.1, 8.2, 8.3 |
| Phase 9 | 4 | 9.1, 9.2, 9.3, 9.4 |
| Phase 10 | 3 | 10.1, 10.2, 10.3 |
| **Total** | **33** | **10 phases** |

Prompt IDs beyond Phase 1 reserve the planned work units; their detailed prompt titles may be refined at the applicable phase entry without changing phase purpose, count, dependencies, or gates.

## Phase 1 — Product Freeze, Documentation System & Repository Bootstrap

- **Target:** Day 1
- **Prompt count / IDs:** 3 — 1.1, 1.2, 1.3
- **Expected maturity:** UI ~5%; system ~10%
- **Objective:** Establish the authoritative product, architecture, security, contract, documentation, and repository-working rules before implementation grows.
- **Major work:**
  - **1.1 — Product discovery + PRD freeze:** audit repository reality; create the PRD, roadmap, and truthful README skeleton.
  - **1.2 — Architecture + contracts + threat model:** freeze system boundaries, contracts, data model direction, security model, test strategy, and decisions.
  - **1.3 — `AGENTS.md` + state protocol + repository bootstrap:** establish agent instructions, project-state protocol, environment example, approved commands, and minimal repository foundation.
- **High-level outputs:** `docs/PRD.md`, `docs/ROADMAP.md`, README skeleton; then architecture/contract/security documents; then `AGENTS.md`, project state, and minimal bootstrap.
- **Dependencies:** None; repository audit precedes product changes.
- **Exit gate:** All three prompts complete; documents agree on scope, architecture, contracts, threat boundaries, and state protocol; bootstrap commands work; no later-phase feature is claimed or prematurely implemented.
- **Current state:** **PASS** — 1.1, 1.2, and 1.3 COMPLETE; final Phase 1 gate PASS on 2026-08-29. Only the verified foundation shell exists.

## Phase 2 — Platform Foundation + Early Frontend Shell

- **Target:** Day 2
- **Prompt count / IDs:** 3 — 2.1, 2.2, 2.3
- **Expected maturity:** UI ~20%; system ~25%
- **Objective:** Create the smallest real backend/frontend vertical foundation for durable runs and observable background work.
- **Major work:** API foundation; PostgreSQL and migrations; Redis/worker; durable run foundations; event contract; early frontend shell; real backend/frontend integration.
- **High-level outputs:** Verified local platform, persistence and migration path, background-job path, state-driven event flow, and an early UI reading real backend state.
- **Dependencies:** Phase 1 gate passed; architecture, contracts, security boundaries, test strategy, and command surface frozen.
- **Exit gate:** A real integrated vertical slice persists and retrieves canonical state, processes a controlled background job, projects events to the frontend, handles refresh, and passes defined platform checks without fake progress.
- **Current state:** **PASS** — 2.1, 2.2, and 2.3 COMPLETE; final Phase 2 gate PASS on
  2026-08-29. PostgreSQL, Redis/Dramatiq, durable lifecycle/events/outbox, backend SSE, typed browser
  integration, cursor reconnect, and the controlled browser → worker → browser diagnostic are
  verified. Phase 3 subsequently passed without changing the frozen Phase 2 evidence.

## Phase 3 — GitHub Integration + Repository/Issue UX

- **Target:** Days 3–4
- **Prompt count / IDs:** 3 — 3.1, 3.2, 3.3
- **Expected maturity:** UI ~30%; system ~40%
- **Objective:** Connect the platform to real authorized GitHub repositories and issues while capturing immutable run source identity.
- **Major work:** Least-privilege GitHub connection; permission/revocation behavior; repository and issue APIs; repository/issue UX; default branch and base SHA capture.
- **High-level outputs:** Real connection flow, authorized repository browser, issue selection, durable source snapshot, and UI failure states.
- **Dependencies:** Phase 2 durable state/jobs/events; Phase 1 GitHub and security contracts.
- **Exit gate:** A user can connect real GitHub, see only authorized repositories, select a real issue, and create a durable immutable preparation with repository, issue snapshot, branch, and base SHA; revocation/rate-limit/failure cases are verified.
- **Current state:** **PASS / COMPLETE / FROZEN** — Prompts 3.1, 3.2, and 3.3 are COMPLETE / PASS.
  Real authorization/revocation, private repository and issue reads, HTTP 201 immutable preparation,
  repaired and live HTTP 200 replay, typed browser selection/detail/preparation, stale-state
  invalidation, and failure/reconnect states are verified. The final normal, PostgreSQL, and async
  gates pass. Phase 4 consumes only the immutable preparation contract and preserves all frozen
  Phase 3 authorization, selection, and preparation behavior.

## Phase 4 — Repository Intelligence + Analysis UX

- **Target:** Days 4–5
- **Prompt count / IDs:** 3 — 4.1, 4.2, 4.3
- **Expected maturity:** UI ~40%; system ~50%
- **Objective:** Understand the captured repository sufficiently to select bounded, visible context for the issue.
- **Major work:** Repository acquisition at base SHA; structure/manifests/test detection; ignore/noise rules; issue-to-context retrieval; budgets; path validation; visible analysis UI.
- **High-level outputs:** Persisted repository inventory and selected-context artifact with real paths, relevance explanations, and budget/unsupported-state diagnostics.
- **Dependencies:** Phase 3 source identity and access; Phase 2 jobs/events; Phase 1 sandbox and data boundaries.
- **Exit gate:** Controlled fixture issues select expected relevant source/test files within configured bounds, ignore noise, expose selection evidence, and handle invalid/oversized/unsupported content honestly.
- **Current state:** **PASS / COMPLETE** — Prompts 4.1, 4.2, and 4.3 are COMPLETE / PASS. The typed versioned
  deterministic inventory and exact-SHA read boundary, ignore/noise and path/content validation,
  supported-profile structure signals, bounded code metadata, complete/partial outcomes, and
  fixture/provider-boundary tests pass. The issue-to-context engine now ranks real indexed paths
  with explicit evidence/confidence, bounded one-hop expansion, deterministic budgets, partial
  outcomes, and stable result digests. Prompt 4.3 persists those artifacts against immutable
  preparations, runs them through bounded lease/version-safe worker jobs, projects durable events,
  and renders canonical refresh/reconnect-safe analysis. The Phase 4 audit and Phase 1–4 checkpoint
  pass; Prompts 5.1–5.2 subsequently add provider and durable orchestration infrastructure without
  changing this frozen analysis flow.

## Phase 5 — Agent Orchestration + OpenAI Reasoning + Live Execution UI

- **Target:** Days 6–7
- **Prompt count / IDs:** 4 — 5.1, 5.2, 5.3, 5.4
- **Expected maturity:** UI ~55%; system ~65%
- **Objective:** Turn bounded repository evidence into a validated plan and durable, observable agent workflow.
- **Major work:** Server-side OpenAI/provider layer; structured outputs; prompt-injection boundaries; agent lifecycle/state machine; planning; typed tool interfaces; live execution UI.
- **High-level outputs:** Persisted structured plans grounded in real paths, validated provider responses, bounded orchestration, tool/event artifacts, and truthful live state.
- **Dependencies:** Phase 4 context artifact; Phase 2 durable state and events; Phase 1.2 contracts/threat model.
- **Exit gate:** Controlled inputs produce validated plans tied to real repository paths; malformed/provider failure paths terminate or retry within bounds; repository content cannot grant permissions; UI reconstructs actual agent state.
- **Current state:** **COMPLETE / PASS** — Prompts 5.1–5.4 and the Phase 5 exit audit pass. Prompt 5.1 adds the provider-neutral
  typed model boundary, official OpenAI Responses adapter, strict Pydantic structured output and
  function-call primitives, safe normalized errors, server-only optional-at-boot configuration,
  explicit zero SDK retries, bounded input/output/timeout/call policy, typed usage/latency/request
  telemetry, and truthful configured-price estimates. Automated tests mock the OpenAI HTTP
  boundary and prove a planning-shaped schema without implementing the planner. Prompt 5.2 adds
  PostgreSQL-canonical planning jobs/checkpoints, generation/version/lease stale-worker guards,
  explicit retry ownership and bounds, durable cancellation/recovery, strict events, and a
  truthful unavailable-capability fallback. Prompt 5.3 registers the real planner over the exact
  Phase 4 artifacts, adds a finite five-tool read-only/proposal loop, validates real/explicit-new
  paths and blob identity, persists typed plan/proposal plus safe tool/provider evidence, exposes
  the authenticated plan resource, and atomically records `PLAN_READY` while remaining in
  `PLANNING`. Prompt 5.4 exposes that state through an authenticated PostgreSQL-backed workspace
  projection and responsive canonical UI, including bounded attempt history, safe tool/model
  activity, Phase 4 grounding, truthful telemetry, failure/cancellation, and durable timeline.
  Normal, database, async, mandatory failure-mode, security, and browser gates pass. No proposal
  is applied and no repository command runs. Phase 6 requires a separate explicit prompt.

## Phase 6 — Sandboxed Code Execution + Testing + Self-Repair + Terminal UX

- **Target:** Days 8–9
- **Prompt count / IDs:** 4 — 6.1, 6.2, 6.3, 6.4
- **Expected maturity:** UI ~65%; system ~80%
- **Objective:** Apply and verify planned changes only inside hardened, bounded execution infrastructure.
- **Major work:** Isolated runner; captured-SHA checkout; no-secret execution; validated file tools; code modification; build/lint/test execution; bounded output/resources/network; diagnosis and repair; terminal/test UX.
- **High-level outputs:** Patch/command/verification artifacts, sandbox controls, cancellation/cleanup, bounded repair history, and a real terminal projection.
- **Dependencies:** Phase 5 plan and orchestration; Phase 4 repository metadata; Phase 1.2 sandbox/security contract.
- **Exit gate:** Repository code never runs on the API host or receives application secrets; resource/time/output boundaries are verified; patch history is durable; at least one controlled `fail → diagnose → repair → pass` scenario succeeds; unfixable work terminates explicitly.
- **Current state:** **COMPLETE / AUDITED / FROZEN** — Prompt 6.1 is **PASS / COMPLETE / FROZEN** with the fail-closed `services/sandbox`
  runner abstraction, exact run/repository/preparation/base-SHA/source binding, sanitized source
  stream, isolated writable workspace, production-required gVisor/Kata OCI policy, minimal
  environment, deny network, resource/output/time bounds, ownership checks, fixed internal probe,
  idempotent cleanup, and orphan reaping. Deterministic sandbox tests and the normal repository
  gate passing. After both runtime defects were repaired and the immutable local image rebuilt,
  the guarded Docker Desktop integration passed `2 passed` using the explicit local/test `runc`
  exception. This is local evidence only; production still requires configured gVisor/Kata
  isolation. Prompt 6.2 is **PASS / COMPLETE / FROZEN**: the typed proposal/command boundary, deterministic
  npm/pnpm discovery, durable initial execution records/events, worker orchestration, and guarded
  real execution fixture are implemented. Focused tests (`51 passed`), deterministic sandbox tests
  (`71 passed, 3 guarded deselected`), normal verification, database and async gates pass. The
  operator's rebuilt-image guarded local runc integration passes `3 passed, 71 deselected` with one
  harmless pytest cache permission warning. This is not production hardened-runtime evidence:
  immutable-image + runsc/Kata verification remains a deployment requirement, not a Prompt 6.2
  blocker. Prompt 6.3 now implements verification and bounded repair, with durable history and
  deterministic provider coverage. Its prior Codex Docker blocker is resolved: the operator's
  rebuilt-image `npm run verify:sandbox` passes `5 passed, 79 deselected, 1 warning in 137.85s`.
  The warning is incidental; this is LOCAL runc/TEST PROVIDER evidence, not production hardening
  or live OpenAI. Prompt 6.3 is **PASS / COMPLETE / FROZEN**; see [VERIFICATION.md](VERIFICATION.md).
  Prompt 6.4 is **PASS / COMPLETE / FROZEN** with canonical read-only execution/verification/repair
  UX and the two repaired ingestion/replay defects. The final operator post-repair Docker gate
  passes **5 passed, 79 deselected, 1 warning in 165.87s**, with no subsequent relevant code change.
  Deterministic, DB, async, security, durability/cancellation, scope and Phase 1–6 contract audits
  remain PASS. This is local runc/TEST PROVIDER evidence only. See [PHASE_6_AUDIT.md](PHASE_6_AUDIT.md).

## Phase 7 — Diff Review + Human Approval + GitHub PR Golden Path

- **Target:** Day 10
- **Prompt count / IDs:** 3 — 7.1, 7.2, 7.3
- **Expected maturity:** UI ~75%; system ~90%
- **Objective:** Complete the real issue-to-PR path with exact-artifact approval and idempotent external writes.
- **Major work:** Canonical final diff; changed-file and verification summary; approval/reject/revision model; review UI; deterministic branch/commit/push/PR flow; stale-approval and retry reconciliation.
- **High-level outputs:** Review artifact, server-enforced approval, real PR URL, execution summary, and end-to-end golden-path tests.
- **Dependencies:** Phase 6 tested final workspace; Phase 3 GitHub integration; Phase 2 durable state; Phase 1 approval invariant.
- **Exit gate:** The exact tested diff is reviewable; no external write occurs without valid exact-artifact approval; committed content matches approval; retries create exactly one PR; a real supported issue reaches a real PR.

### Canonical prompt breakdown — approved 2026-09-04

This breakdown assigns the existing Phase 7 responsibilities to individual prompts. Its initial
canonicalization was documentation only and resolved the scope-discovery blocker. The separately
authorized Prompt 7.1 implementation is recorded in [REVIEW.md](REVIEW.md). Authorized Prompt 7.2
is PASS / COMPLETE / FROZEN in [PUBLICATION.md](PUBLICATION.md). Prompt 7.3's deterministic,
audit and live real-PR evidence is recorded in [PHASE_7_AUDIT.md](PHASE_7_AUDIT.md); the
whole-phase exit gate at line 266 passed on 2026-09-06.
Canonicalization itself passed no implementation gate. Phases 1–6 remain
**COMPLETE / AUDITED / FROZEN**, with their recorded evidence and limitations retained.

#### Prompt 7.1 — Diff Review + Human Approval

- **Status:** PASS / COMPLETE / FROZEN. Focused, normal, database and async gates pass; the
  focused prompt audit and exact evidence are in [REVIEW.md](REVIEW.md).
- **Scope:** Consume the verified Phase 6 handoff at `PREPARING_REVIEW`; provide canonical
  diff/review presentation tied to the immutable base SHA and exact final artifact; expose
  verification evidence and relevant accepted repair lineage. Implement authenticated human
  approval/rejection and persist durable decisions bound to the actor, repository, run, base SHA,
  artifact digest, verification association and decision time.
- **Required guarantees:** Preserve ownership, current repository authorization, idempotency,
  generation/version/lease fencing, cancellation, refresh/restart reconstruction and bounded,
  inert rendering. Reuse the existing durable run, attempt and verification lineage. PostgreSQL
  remains canonical; Redis and SSE remain projections/notifications, never decision authority.
- **State boundary:** Freeze the verified review artifact before `PREPARING_REVIEW →
  WAITING_APPROVAL`. Recording approval leaves the run in `WAITING_APPROVAL`; there is no new
  approved run state and no automatic finalization. Authenticated rejection records its decision
  with `WAITING_APPROVAL → REJECTED`. Preserve the existing applicable cancellation/failure
  transitions. The full architecture's revision path is not part of this prompt's
  approval/rejection scope; its presence does not authorize an additional revision workflow.
- **Hard boundary:** NO GitHub write permissions, branch creation, commit, push, PR creation or
  auto-merge. `WAITING_APPROVAL → PR_CREATING` belongs to Prompt 7.2.
- **Completion gate:** The verified implementation can be reviewed and a durable authenticated
  approval/rejection decision can be recorded, with focused verification of these guarantees.
  Required durable review/decision persistence belongs to this slice; determine any necessary
  additive migration from the existing models and approved data contract during implementation,
  with the real database gate if schema changes are needed. This document adds no schema.

#### Prompt 7.2 — Approved GitHub PR Golden Path

- **Status:** PASS / COMPLETE / FROZEN. Required engineering gates and focused audit pass. The
  2026-09-06 live scratch-repository run verified Contents/Pull requests write activation and the
  approved branch → commit → pull request path. Evidence: [PUBLICATION.md](PUBLICATION.md).
- **Scope:** Require valid durable human approval of the exact immutable artifact; revalidate
  repository authorization and base SHA; introduce only the minimum GitHub write permission
  required for the supported branch → commit → push → pull request path. Persist canonical
  GitHub identifiers and the real PR URL.
- **Required guarantees:** Preserve external-write idempotency, duplicate protection,
  generation/version/lease fencing, stale-base protection and retry/recovery safety. Reconcile
  ambiguous provider responses against durable operation identity before retrying; only the
  exact approved artifact may be written.
- **State boundary:** Own approved finalization from `WAITING_APPROVAL → PR_CREATING`, then
  `PR_CREATING → COMPLETED` only after the real PR result is durable. Preserve existing
  `BLOCKED_STALE_BASE`, failure and cancellation rules; no silent rebase or reuse of stale approval.
- **Hard boundary:** NO auto-merge, generalized GitHub write functionality, unrelated branch
  management or multiple-PR workflows.
- **Completion gate:** The supported approved path produces and reconstructs one canonical PR
  result with authorization, exact-artifact, stale-base and retry/idempotency evidence. The
  whole-phase end-to-end verification and freeze gate remain Prompt 7.3 responsibilities.

#### Prompt 7.3 — Phase 7 Hardening + E2E + Audit/Freeze

- **Status:** PASS / COMPLETE / FROZEN. The deterministic whole-workflow E2E, focused frontend/API,
  normal, disposable PostgreSQL and real PostgreSQL/Redis async gates pass. The 2026-09-06 live
  run against `bhavyarustagi57/issue-to-pr-live-test` produced exactly one open PR from the exact
  approved artifact without merging or mutating `main`; see [PHASE_7_AUDIT.md](PHASE_7_AUDIT.md).
- **Scope:** Finish only small remaining Phase 7 integration gaps; harden review/approval/PR
  behavior; test approval, rejection, authorization, duplicate actions, retries, stale workers,
  stale base, refresh/restart, idempotency, permission minimization and security boundaries.
  Run the required Phase 7 end-to-end verification; audit all three prompts; update final
  documentation/status; perform the Phase 7 freeze gate.
- **Hard boundary:** No major new product capability unless required to fix a proven Phase 7
  defect. No Phase 8 work is started by this prompt or this documentation task.
- **Completion gate:** All three prompts and the Phase 7 exit gate above pass with actual
  end-to-end evidence. Blocked/skipped checks never count as PASS. Only then may Phase 7 be
  marked COMPLETE / AUDITED / FROZEN; Prompt 7.1 alone cannot close the phase.

#### Unchanged constraints and current evidence

Current GitHub permissions before Prompt 7.2 remain **Metadata: read**, **Issues: read** and
**Contents: read**. This breakdown changes no permissions or runtime behavior. All future
permissions remain least-privilege and specific to the approved path; no auto-merge is allowed.

`LIVE OPENAI E2E: BLOCKED — PROVIDER_RATE_LIMITED / API billing`

`PRODUCTION HARDENED RUNTIME: NOT VERIFIED`

Local `runc` evidence does not establish production runsc/Kata hardening. These limitations are
unchanged by canonicalization; no paid-provider or hardened-runtime success is claimed. Required
future E2E gates must report their actual evidence and any remaining external blocker honestly.
See [PROJECT_STATE.md](PROJECT_STATE.md), [ARCHITECTURE.md](ARCHITECTURE.md) and the retained
[Phase 6 audit](PHASE_6_AUDIT.md).

After Phase 7, **stop speculative feature expansion**. Remaining work polishes and proves the existing supported path.

## Phase 8 — Premium Product UI, Motion System & UX Polish

- **Target:** Days 11–12
- **Prompt count / IDs:** 3 — 8.1, 8.2, 8.3
- **Expected maturity:** UI ~95%; system ~92%
- **Objective:** Make the proven workflow coherent, efficient, accessible, and credible as a premium developer tool.
- **Major work:** Unified design system; workbench information architecture; responsive states; purposeful motion; keyboard/focus/reduced-motion support; loading, empty, degraded, error, cancellation, review, and success states.
- **High-level outputs:** Polished integrated UI over real state, accessibility evidence, and no fake activity or landing-page-first diversion.
- **Dependencies:** Phase 7 complete golden path and real artifacts/events.
- **Exit gate:** Every golden-path and material failure state is usable and state-driven; keyboard/focus/non-color/reduced-motion checks pass; polish introduces no backend truth or approval regressions.
- **Prompt breakdown:**
  - **8.1 — Design-system freeze + UX specification:** inventory the actual frontend; freeze
    typography, spacing, surfaces, density, component/icon/state patterns, motion, responsive
    behavior and accessibility in `UX_SPEC.md`; establish only the minimum enforceable token and
    shared-presentation foundation. **PASS / COMPLETE / FROZEN on 2026-09-06.**
  - **8.2 — Full product polish + purposeful animations:** apply the frozen system across the real
    workflow, implement responsive region behavior and event-driven motion, and repair the
    documented screen/component accessibility debt. **PASS / COMPLETE / FROZEN on 2026-09-06.**
  - **8.3 — Ruthless UI/UX audit:** perform the final route/state, keyboard, focus, contrast, zoom,
    responsive, reduced-motion and visual-consistency audit and fix proven residual UI defects.
    **PASS / COMPLETE / FROZEN on 2026-09-06.**
- **Prompt 8.1 gate:** **PASS** — all major screens can be polished from one documented token,
  component, lifecycle-state, motion, responsive and accessibility system. No Phase 8.2/8.3 work,
  backend contract change, schema/migration, GitHub behavior, orchestration, sandbox, or Phase 9
  scope was introduced.
- **Prompt 8.2 gate:** **PASS** — the frozen system is applied across the real entry, selection,
  analysis, planning, execution, verification/repair, review, approval, publication and durable PR
  success surfaces. Golden-path and important failure states are state-driven; motion uses only
  canonical tokens and real insertion/disclosure/state changes; responsive/reduced-motion behavior
  and frontend gates pass.
- **Prompt 8.3 gate:** **PASS** — the rendered and source audits corrected metadata contrast,
  narrow-header identity, duplicate loading announcements, clipped disclosure focus and incomplete
  selection-group semantics. Keyboard, focus, non-color, reduced-motion, truthful-state, responsive,
  console/runtime, network-error and frontend regression checks pass within the documented tooling
  limits. See [PHASE_8_AUDIT.md](PHASE_8_AUDIT.md).
- **Phase 8 gate:** **PASS** — one coherent design system covers the supported workflow and material
  failure states without changing backend truth, approval, publication, GitHub, sandbox or provider
  behavior. Phase 8 is COMPLETE / AUDITED / FROZEN. At that closure checkpoint, Phase 9 remained
  NOT STARTED.

## Phase 9 — Security, Evaluation, Observability & Production Hardening

**Current status:** COMPLETE / AUDITED / FROZEN. Prompts 9.1–9.4 are PASS / COMPLETE / FROZEN.
Prompt 9.1 repaired continuously authorized SSE replay, bounded API ingress/rate use,
security headers, configuration URL/token validation, log redaction and sandbox-client transport;
it added focused, PostgreSQL-backed and sandbox policy regressions. Exact controls, findings,
commands and residual risks are in [SECURITY.md](SECURITY.md) and [TEST_STRATEGY.md](TEST_STRATEGY.md).
Prompt 9.2 adds the versioned 12-case deterministic agent regression corpus, three optional
provider-backed reasoning cases, machine-readable results, zero-tolerance safety gates and a
reviewed current baseline. See [EVALS.md](EVALS.md). Prompt 9.3 adds bounded structured event logs,
dependency-aware readiness including configured sandbox-control liveness, and an authorized run
diagnostic derived from existing PostgreSQL evidence. See [OBSERVABILITY.md](OBSERVABILITY.md) and
[RUNBOOK.md](RUNBOOK.md). Prompt 9.4 repaired optional blank configuration normalization and
observability failure containment, then passed the integrated production-readiness audit. Exact
findings, gates and deployment residuals are in [PHASE_9_AUDIT.md](PHASE_9_AUDIT.md). Phase 10 was
not started.

- **Target:** Days 13–14
- **Prompt count / IDs:** 4 — 9.1, 9.2, 9.3, 9.4
- **Expected maturity:** UI ~98%; system ~98%
- **Objective:** Test the product's claims and boundaries under controlled functional, failure, security, and operational scenarios.
- **Major work:** Security audit and abuse cases; fixture-based eval suite; measured release thresholds; structured telemetry; recovery/idempotency/cancellation validation; performance/resource baselines; production-readiness audit.
- **High-level outputs:** Evaluation report, security findings and fixes, observable dashboards/log evidence as appropriate, measured baselines/thresholds, and a residual-risk register.
- **Dependencies:** Stable Phase 7 workflow and Phase 8 UX; Phase 1.2 threat/test strategy.
- **Exit gate:** Release thresholds are evidence-based and met or explicitly block release; secrets/approval/isolation/idempotency tests pass; important failures are diagnosable; critical/high findings are resolved or the phase fails.

## Phase 10 — Deployment, Release Verification & Hiring Package

- **Target:** Day 15
- **Prompt count / IDs:** 3 — 10.1, 10.2, 10.3
- **Expected maturity:** UI 100%; system 100% for the documented MVP scope
- **Objective:** Deploy, verify, and document the supported product without overstating capability.
- **Major work:** Production deployment and configuration; migration/recovery checks; deployed golden-path and failure validation; final README; architecture and evaluation evidence; runbook/release record; hiring/interview package.
- **High-level outputs:** Deployed application, real issue-to-PR proof, release verification record, operating and security limitations, and final portfolio documentation.
- **Dependencies:** Phase 9 gate passed; production providers/accounts/infrastructure available.
- **Exit gate:** The deployed supported path completes without developer intervention; approval and idempotency remain enforced; refresh/reconnect and important failures work; docs match reality; no unresolved release-blocking issue remains.

## Progression rules

1. Execute only the explicitly authorized prompt; never advance automatically.
2. At prompt completion, record actual evidence and status without marking the containing phase complete early.
3. At phase completion, report `PHASE GATE: PASS` or `PHASE GATE: FAIL` with tests, integration behavior, UI/backend state, known issues, and contract/security evidence relevant to that phase.
4. A failed gate is repaired before the next phase. Calendar pressure does not waive a gate.
5. Major capabilities evolve as vertical slices: backend capability, frontend state/diagnostics, integration, and verification.
6. Protect the issue-to-PR golden path; reduce unsupported breadth before adding speculative capability.
7. Do not fabricate functionality, execution, telemetry, metrics, or verification. Mocks are limited to controlled test/network boundaries.
8. Product, approval, isolation, secret, and no-auto-merge boundaries require an explicit documented change review and may not be silently weakened.
9. Technologies are selected because verified requirements need them, not for novelty or résumé optics.
10. After Phase 7, new product features are out of scope unless required to repair a failed release gate.

## Gate evidence template

```text
PHASE GATE: PASS / FAIL

Evidence:
- tests executed
- integration behavior verified
- UI/backend state verified
- known issues
- contract/security state where relevant
```

The verified current status is:

```text
PROMPT 6.4 STATUS: PASS
PROMPT 6.4 COMPLETE/FROZEN: YES
PHASE 6 AUDIT: PASS
PHASE 6 CROSS-PHASE CHECKPOINT: PASS
PHASE 6 STATUS: COMPLETE/AUDITED/FROZEN
READY FOR PHASE 7: YES
```

Prompts 7.1–7.3 and Phase 7 are frozen. Deterministic engineering, durability, audit and the
required live real-PR exit gate pass; see [PHASE_7_AUDIT.md](PHASE_7_AUDIT.md). Prompts 8.1–8.3
and Phase 8 are PASS / COMPLETE / AUDITED / FROZEN; see
[PHASE_8_AUDIT.md](PHASE_8_AUDIT.md). Prompts 9.1–9.4 and Phase 9 are PASS / COMPLETE / AUDITED /
FROZEN; see [PHASE_9_AUDIT.md](PHASE_9_AUDIT.md). Phase 10 remains NOT STARTED and requires separate
user authorization.
Prompts 6.1–6.4 and Phase 6 are frozen. Production hardening remains NOT VERIFIED; live OpenAI E2E
remains externally BLOCKED by `PROVIDER_RATE_LIMITED` / API billing. Neither is a Phase 6
implementation failure or a blocker to this locally verified phase closure.
