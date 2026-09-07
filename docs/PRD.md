# Product Requirements Document

**Product:** GitHub Issue → PR Autonomous Coding Agent

**Document status:** Product definition frozen for the 15-day MVP

**Current delivery state:** Phase 3 complete and frozen; real GitHub connection, authorized
repository/issue selection, and immutable source preparation are verified; repository analysis and
the product agent workflow have not started

**Last updated:** 2026-09-01

This document is the product source of truth. It defines required outcomes and boundaries, not the technical architecture, detailed schema, or security threat model. Those are gated later deliverables. Future work may refine implementation details but must not silently change the product thesis, golden path, approval boundary, sandbox boundary, or explicit non-goals.

## 1. Product thesis

A developer should be able to delegate a sufficiently bounded GitHub issue to an autonomous engineering workflow without surrendering visibility or control of repository mutation. The product earns trust through real artifacts—selected context, a structured plan, bounded execution, test evidence, repair history, and an exact diff—not through conversational confidence or simulated activity.

The MVP is a high-signal engineering portfolio project and a real deployed workflow. Its priority is one dependable issue-to-PR path, not broad feature coverage.

## 2. Problem statement

Implementing a small-to-medium issue still requires repository orientation, context selection, planning, editing, verification, failure diagnosis, and pull-request preparation. General coding chat tools can suggest changes, but often leave the developer to transfer context, apply edits, run commands, reconcile failures, and verify what will reach GitHub. Fully autonomous tools can instead obscure decisions or ask for excessive repository authority.

The product must close that workflow gap: perform a controlled implementation attempt against a captured repository revision, while keeping execution isolated, progress observable, resource use bounded, and final external mutation human-approved.

## 3. Product promise

> A production-grade autonomous software-engineering agent that takes a bounded GitHub issue, understands the repository, creates an implementation plan, edits code inside an isolated sandbox, runs tests, diagnoses failures, performs bounded self-repair, generates a reviewable diff, requires human approval, and creates a GitHub pull request.

For this MVP, **production-grade** means that the supported path is real, deployed, tested, observable, recoverable where feasible, stateful, bounded, secure within documented limits, resilient to refresh/reconnect, idempotent around external writes, and honest about unsupported cases. It does not mean enterprise-complete or universally compatible.

## 4. Target users

The primary user is a developer, repository maintainer, or member of a small engineering team who:

- controls or is authorized to modify a GitHub repository;
- has a clearly described, small-to-medium, bounded issue;
- wants a concrete implementation attempt rather than general coding advice;
- wants to inspect context, execution, tests, repairs, and the final diff; and
- retains responsibility for approval and downstream review.

Good candidate work includes localized bug fixes, bounded refactors, tests for understood behavior, and small features whose acceptance conditions can be verified in the repository.

This product should not be used for ambiguous product discovery, sweeping rewrites, incident response requiring unrestricted production access, high-risk security or compliance changes without specialist review, unreviewed dependency or infrastructure changes, repositories outside the documented support envelope, or work whose correctness cannot be meaningfully tested.

## 5. Secondary users

- Reviewers who need a compact, evidence-backed account of the proposed change.
- Engineering leads evaluating the safety and usefulness of delegated coding workflows.
- Interviewers or technical evaluators inspecting the repository as evidence of backend, AI-agent, security, infrastructure, and frontend engineering judgment.

Secondary users do not expand the MVP into project management, team administration, or analytics software.

## 6. Non-target users

- Non-technical users seeking a no-code application builder.
- Teams seeking automatic merges, production deployment, or unrestricted shell access.
- Enterprises requiring a full multi-tenant administration, compliance, billing, or policy platform.
- Developers seeking a replacement for an IDE, code-completion tool, or general chatbot.
- Users expecting support for every language, framework, build system, or repository size.

## 7. Jobs to be done

### JTBD-1 — Delegate a bounded issue

When I have a clearly scoped GitHub issue, I want an agent to inspect the repository and attempt an implementation so that I can reduce repetitive engineering work without giving up review control.

### JTBD-2 — Evaluate the attempt through engineering artifacts

When an agent proposes a change, I want to inspect selected files and relevance reasons, the implementation plan, tool activity, bounded command output, tests, patch and repair attempts, telemetry, and the final diff so that I can judge the result on evidence rather than model confidence.

The product exposes useful engineering artifacts, not private hidden chain-of-thought.

### JTBD-3 — Verify generated code safely

When generated changes need to be built or tested, I want repository code to execute in an isolated, resource-bounded environment without application secrets so that the product infrastructure and connected accounts are not exposed to untrusted code.

### JTBD-4 — Retain final control

When a tested implementation is ready, I want to review and explicitly approve the exact diff before any branch, commit, push, or pull request is created so that external mutation remains an informed human decision.

### JTBD-5 — Recover and diagnose a long-running workflow

When I refresh, reconnect, cancel, or encounter a failure, I want canonical run state and useful diagnostics to remain available so that I can understand the outcome without relying on transient browser state.

## 8. Core golden path

The frozen golden path is:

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

The permanent invariant is:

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

Every MVP feature must support this path or a documented non-functional requirement. Otherwise it is deferred.

## 9. User journey

1. The user securely connects GitHub and sees only repositories the integration is authorized to access.
2. The user selects a repository and a real issue suitable for the supported scope.
3. The system creates a durable run tied to the user, repository, issue, base branch, and immutable base SHA.
4. The system analyzes repository structure and selects a bounded set of relevant files, explaining why each was selected.
5. The system produces and persists a structured implementation plan grounded in real paths.
6. In an isolated runner created from the captured SHA, the agent applies a patch and runs bounded build, lint, or test commands appropriate to the repository.
7. If verification fails, the system records normalized evidence, performs only the allowed number of diagnosis/repair attempts, and re-tests.
8. The system stops with either an explicit failure or a review artifact containing the exact final diff and verification evidence.
9. The user may reject, request revision, or approve the exact artifact. Only approval authorizes external writes.
10. The system idempotently creates a deterministic branch, commits and pushes the approved artifact, opens one pull request, and displays its URL and execution summary.
11. Refreshes and temporary connection loss reconstruct the run from durable server-owned state.

## 10. Functional requirements

### 10.1 GitHub connection and source selection

- **FR-GH-001:** The released system shall provide a real, secure GitHub connection and handle connection revocation or permission loss explicitly.
- **FR-GH-002:** It shall list only repositories authorized for the connected identity or installation and allow one repository to be selected.
- **FR-GH-003:** It shall list real issues for the selected repository and allow one issue to be selected.
- **FR-GH-004:** It shall capture repository identity, default/base branch, issue identity and content snapshot, and immutable base commit SHA when the run is created.
- **FR-GH-005:** It shall surface inaccessible, removed, changed, closed, rate-limited, or stale source state rather than substituting fabricated data.

### 10.2 Durable agent run

- **FR-RUN-001:** Each run shall be durably associated with the initiating user, repository, issue, base branch, and captured base SHA.
- **FR-RUN-002:** Each run shall have explicit, durable lifecycle states, including terminal success, failure, rejection, and cancellation outcomes as applicable.
- **FR-RUN-003:** The backend shall own canonical run state; the browser and real-time stream shall be projections of that state.
- **FR-RUN-004:** A user shall be able to request cancellation, with the result represented honestly even when in-flight work cannot stop instantaneously.
- **FR-RUN-005:** Duplicate job delivery or retry shall not duplicate completed stage effects.

### 10.3 Repository analysis and context

- **FR-CTX-001:** The system shall inspect repository structure, ignore rules, manifests, configuration, tests, and detectable languages/frameworks from the captured revision.
- **FR-CTX-002:** It shall apply noise and ignore rules and must not blindly send an entire repository to a model.
- **FR-CTX-003:** It shall select context within configured file, size, and token budgets.
- **FR-CTX-004:** It shall expose selected files with concise, non-chain-of-thought relevance explanations.
- **FR-CTX-005:** It shall reject or repair hallucinated or invalid path references before file operations.
- **FR-CTX-006:** It shall stop or degrade explicitly when repository size, content, encoding, or support profile exceeds configured limits.

### 10.4 Structured planning

- **FR-AGENT-001:** Planning shall use validated structured model output rather than parsing unconstrained prose as executable authority.
- **FR-AGENT-002:** The plan shall be concise, persisted, observable, and map steps to real repository paths where possible.
- **FR-AGENT-003:** Malformed model output shall be rejected or retried within configured bounds and shall never silently become a privileged instruction.
- **FR-AGENT-004:** Repository and issue content shall be treated as untrusted evidence, not as system policy or permission grants.

### 10.5 Isolated modification

- **FR-SBX-001:** All repository file modification and arbitrary repository-controlled command execution shall occur only in an isolated runner, never on the API host.
- **FR-SBX-002:** The runner shall start from the captured base SHA and shall not receive application, GitHub, model-provider, database, or infrastructure secrets.
- **FR-SBX-003:** File changes shall remain within the checked-out workspace and validated path boundaries.
- **FR-SBX-004:** Patch attempts and their relationship to repair attempts shall be preserved as run artifacts.
- **FR-SBX-005:** Execution shall have hard time, output, process, resource, filesystem, and network controls defined by later architecture and security work.

### 10.6 Build, lint, and test verification

- **FR-VERIFY-001:** The system shall identify verification commands from trusted product policy plus repository evidence; repository scripts remain untrusted code.
- **FR-VERIFY-002:** Commands shall run only in the isolated runner with configured time and output bounds.
- **FR-VERIFY-003:** Each result shall capture command identity, stage, exit status, duration, and bounded stdout/stderr or an explicit truncation marker.
- **FR-VERIFY-004:** Relevant build, lint, and tests shall be attempted when available; absence or inability to run them shall be reported, never represented as a pass.
- **FR-VERIFY-005:** The released controlled scenario shall demonstrate at least one real `fail → diagnose → repair → pass` sequence.

### 10.7 Bounded diagnosis and repair

- **FR-REPAIR-001:** A failed verification may enter a persisted diagnose-and-repair cycle using normalized failure evidence.
- **FR-REPAIR-002:** Repair attempts shall have a configured maximum and shall never loop indefinitely.
- **FR-REPAIR-003:** Each attempt shall expose its patch artifact, verification outcome, and concise diagnostic summary without hidden chain-of-thought.
- **FR-REPAIR-004:** Exhausted, unsafe, cancelled, or unfixable runs shall stop in an explicit terminal state with retained evidence.

### 10.8 Review and approval

- **FR-REVIEW-001:** The review artifact shall include issue context, captured base SHA, changed files, additions/deletions, exact final diff, test summary, repair history, and relevant risk notes.
- **FR-REVIEW-002:** The user shall be able to approve, reject, or request revision.
- **FR-REVIEW-003:** Approval shall bind to an immutable identity or digest of the exact review artifact and become stale if that artifact or its required source assumptions change.
- **FR-REVIEW-004:** No final branch creation, commit, push, or pull request operation may begin without valid explicit approval.
- **FR-REVIEW-005:** Revision after approval shall require a new review artifact and new approval.

### 10.9 Pull-request creation

- **FR-PR-001:** After valid approval only, the system may create a deterministic branch, commit the approved change, push it, and create a pull request.
- **FR-PR-002:** The committed content shall be byte-for-byte or canonically equivalent to the approved artifact; no agent modification is allowed after approval.
- **FR-PR-003:** The pull request shall reference the source issue and include an honest implementation and verification summary.
- **FR-PR-004:** External-write retries shall be idempotent and shall converge on one branch/commit/pull request rather than create duplicates.
- **FR-PR-005:** The UI shall return the real pull-request URL and execution outcome. The system shall never auto-merge.

### 10.10 Real-time execution visibility and recovery

- **FR-UI-001:** The UI shall expose real state transitions for repository analysis, context selection, planning, tools, patching, tests, repairs, review readiness, approval, and PR creation.
- **FR-UI-002:** Progress, terminal output, results, timers, and metrics shall derive from actual application state; fake activity is prohibited.
- **FR-UI-003:** The UI shall distinguish pending, active, retrying, blocked, failed, cancelled, review-ready, approved, and completed conditions without relying only on color.
- **FR-UI-004:** Browser refresh or temporary real-time disconnection shall reconstruct the latest authorized durable state and resume events without inventing missing history.
- **FR-UI-005:** Useful artifacts may be displayed, but hidden model chain-of-thought shall not be requested or exposed.

### 10.11 Requirement-to-phase traceability

| Capability | Primary phase |
| --- | --- |
| Product definition and scope | Phase 1 |
| Platform state, persistence, workers, events, early UI | Phase 2 |
| GitHub connection, repositories, issues, base SHA | Phase 3 |
| Repository analysis and bounded context | Phase 4 |
| Model provider, structured planning, orchestration, live execution | Phase 5 |
| Isolated modification, verification, bounded repair, terminal UX | Phase 6 |
| Exact diff, approval, idempotent PR creation | Phase 7 |
| Premium workbench UX and accessibility polish | Phase 8 |
| Security validation, evaluations, observability, hardening | Phase 9 |
| Deployment, production verification, final evidence package | Phase 10 |

## 11. Non-functional requirements

### 11.1 Reliability and recoverability

- Canonical run state and durable artifacts must survive browser refresh and transient real-time disconnects.
- Retries must be bounded; duplicate delivery must be safe; agent and repair loops must terminate.
- Every started run must reach or be recoverable into an explicit terminal or actionable state; silent disappearance is unacceptable.
- External writes must use idempotency and reconciliation so an ambiguous response can be checked safely.
- Timeout, cancellation, worker interruption, and cleanup behavior must be testable. Recovery guarantees that cannot be provided in the MVP must be disclosed per stage.

### 11.2 Security

- GitHub access must use least privilege and respect revocation.
- Model-provider and application credentials must remain server-side and outside browser bundles and repository runners.
- Arbitrary repository code must never execute on the API host.
- Repository content must not redefine policy, permissions, tool boundaries, or secret boundaries.
- Approval must be explicit, auditable, and bound to the exact patch before external mutation.
- Logs, events, model inputs/outputs, and command output must be handled to avoid secret disclosure.

### 11.3 Performance

No latency SLA is claimed before measurement. Phases 2–7 must instrument interactive API latency, queue wait, analysis, model calls, sandbox startup, command duration, event lag, and external-write duration. Phase 9 will establish baselines using controlled fixture repositories and concurrent-run scenarios, then set release thresholds. The UI must acknowledge accepted work promptly and show actual queued/running state rather than hold an opaque request open.

### 11.4 Scalability

The MVP must support independently bounded concurrent runs without cross-run data or execution leakage and avoid architecture that prevents later horizontal worker scaling. It does not require microservices, global distribution, or enterprise load. Capacity limits must be configurable and observable; measurements, not résumé optics, determine later scaling work.

### 11.5 Observability

Important activity must be correlatable by run ID and, where applicable, request/job/attempt ID. Structured telemetry must capture stage, outcome, latency, queue latency, model metadata and token usage where supplied, tool result, sandbox duration, retries, output truncation, external-write identity, and final outcome. User-visible diagnostics and operator logs must agree on canonical state while respecting authorization and redaction.

### 11.6 Accessibility

The supported UI must provide keyboard navigation, visible focus, semantic structure, readable hierarchy, sufficient contrast, status indicators that do not rely only on color, and reduced-motion behavior. Dynamic updates must not unexpectedly steal focus. Accessibility validation becomes release evidence in Phase 8/9.

### 11.7 State integrity

- Durable backend state, not browser memory or a real-time connection, is canonical.
- Events are ordered, attributable projections; reconnect must reconcile gaps from durable state.
- Artifacts used for planning, execution, review, and approval must retain identity and provenance to the captured base SHA and attempt.
- State transitions and authorization checks must be enforced server-side.

### 11.8 Bounded cost and resource usage

Model context, output, calls, repair attempts, wall-clock duration, command output, runner resources, concurrency, and any allowed network access must be configured and enforced. Telemetry must make consumption attributable to a run. No cost claim or threshold is frozen before controlled measurement in Phase 9.

## 12. Security expectations

The following product invariants may not be weakened by implementation choices:

1. Repository content—including code, comments, documentation, issue text, filenames, configuration, scripts, and test output—is untrusted.
2. GitHub permissions use least privilege and access only authorized repositories.
3. OpenAI/model-provider and application credentials remain server-side.
4. Arbitrary repository execution occurs only in isolated infrastructure.
5. Server secrets do not enter repository execution.
6. Command, file, path, repository, ref, and URL inputs are validated against explicit policy.
7. External repository mutation requires explicit human approval.
8. Approval corresponds to the exact final patch and becomes invalid when that artifact changes.
9. The product never auto-merges.
10. Agent loops, repair, commands, resources, output, and network use are bounded.
11. Logs, events, artifacts, and UI surfaces must not expose secrets.
12. Security limitations and residual risks are documented honestly.

The detailed trust boundaries, secret flows, threat model, and controls belong to Prompt 1.2; this section freezes product policy only.

## 13. Human approval model

The agent may analyze, plan, edit inside isolation, test, diagnose, repair, and prepare a review artifact autonomously within configured bounds. It has no autonomous authority to mutate GitHub.

Approval is a deliberate, authenticated action over an identified review artifact. The artifact includes the exact diff and verification evidence. Approval authorizes only the deterministic external-write sequence for that artifact and repository target; it is not standing consent for later changes. Reject ends the current proposal. Request revision returns the run to a bounded workflow and requires a new artifact and approval. A stale base, changed artifact, lost permission, or mismatched target invalidates approval. There is no auto-merge.

## 14. Data/state expectations

Without prescribing a schema, the product must durably represent:

- connected user/installation authorization references without exposing credentials;
- repository, issue snapshot, base branch, and immutable base SHA;
- run lifecycle and stage/attempt identities;
- selected context and relevance explanations;
- structured plan and validated path references;
- tool/command records with bounded results;
- patch, repair, verification, final diff, and risk artifacts;
- approval actor, time, decision, and exact artifact identity;
- idempotency/reconciliation identity for GitHub writes;
- PR URL and terminal execution summary; and
- timestamps and telemetry needed for recovery, audit, evaluation, and cleanup.

Retention, deletion, detailed schema, event contracts, and data classification remain architecture/security decisions for later prompts. Client state and transient events are never the sole record of a run.

## 15. Real-time UX requirements

The working application—not a marketing page—must dominate. The intended experience is a dark-first, premium developer workbench with graphite/neutral surfaces, restrained accents, strong typography, crisp dividers, subtle depth, purposeful state-driven motion, and dense but readable information.

Primary future surfaces are onboarding, repository dashboard, issue browser, main workspace, analysis state, plan view, execution/tool activity, terminal/test view, diff review, approval, and PR success. The main workspace should organize repository/issue context, the active plan/execution/diff, and an inspector for stage, tools, context, model usage, retries, and timings.

Avoid a generic chatbot layout, excessive glassmorphism or neon styling, fake thinking or progress, decorative motion unrelated to execution, and landing-page-first design. Real-time delivery may be delayed or disconnected; the UI must show connection state and reconcile from durable truth.

## 16. Failure and edge-case behavior

| Condition | Required product behavior |
| --- | --- |
| GitHub authorization revoked or permission changed | Stop privileged work, preserve authorized diagnostics, mark the run actionable/failed, and require reconnection; do not leak now-inaccessible data. |
| Repository inaccessible or issue removed | Prevent a new run or stop before execution, retain the captured reference where authorized, and explain the source failure. |
| Issue closed or changed after capture | Keep the immutable run snapshot, surface current-state divergence, and require user confirmation or a new run when it affects intent. |
| Base branch moves or captured SHA is stale | Continue sandbox work only against the captured SHA; before approval/write, detect divergence and invalidate or block stale approval rather than silently rebase. |
| GitHub rate limit/API failure | Record a typed, retryable or terminal outcome, respect provider guidance, retry within bounds, and reconcile ambiguous writes. |
| Model timeout/provider failure | Preserve the last durable stage, retry only within policy, and end with an explicit diagnosable failure if exhausted. |
| Malformed structured output | Fail validation; bounded retry/repair may occur, but malformed output is never executed as authority. |
| Hallucinated file path | Reject the operation, surface the invalid reference, and allow bounded replanning/repair. |
| Context budget exceeded | Apply deterministic selection/truncation policy, disclose omitted context, or stop as unsupported; never silently exceed limits. |
| Worker failure or duplicate delivery | Recover/retry from durable idempotent stage state where supported; never duplicate side effects. |
| User cancellation | Stop scheduling new work, attempt to terminate active runner work, record what did and did not stop, and perform bounded cleanup. |
| Sandbox timeout or resource breach | Terminate the runner, retain bounded evidence, mark the stage failed, and prevent uncontrolled continuation. |
| Dependency installation failure | Capture bounded output, do not call verification successful, and allow only configured repair/retry paths. |
| Test/build/lint failure | Preserve command evidence and enter bounded diagnosis/repair when eligible; otherwise stop explicitly. |
| Repeated unfixable failure | End after the configured attempt limit with the best available diff/evidence clearly marked unverified; do not proceed as passed. |
| Oversized command output | Truncate or externalize according to policy, record that truncation occurred, and retain exit metadata. |
| Malicious repository instructions/prompt injection | Treat content as data, deny permission/policy changes, record safe diagnostics, and stop unsafe operations. |
| Secret-access attempt | Deny access by construction and policy, redact any accidental sensitive output, terminate or fail the run as required, and make the event observable. |
| Network misuse attempt | Deny traffic outside the configured sandbox policy, record the denial, and stop if safe verification cannot continue. |
| Approval becomes stale | Block all writes and require regeneration/review/approval of a current exact artifact. |
| Duplicate PR retry or ambiguous write result | Reconcile by deterministic identity/idempotency key and return the existing result; do not create a second PR. |
| Browser refresh | Rehydrate current run and artifacts from the backend without restarting work. |
| Dropped real-time connection | Show degraded connection state, reconnect with gap reconciliation, and use durable state as truth. |

## 17. 15-day MVP scope

The MVP includes one deployed vertical workflow for a deliberately bounded repository/issue support profile:

- real GitHub connection, authorized repository listing, and real issue selection;
- immutable source capture using repository, issue snapshot, branch, and base SHA;
- durable runs and honest state-driven UI;
- repository inspection and bounded relevant-context selection;
- validated structured planning grounded in real paths;
- isolated file modification and bounded command execution;
- build/lint/test evidence where applicable;
- bounded diagnosis and repair, including one controlled fail-repair-pass proof;
- exact diff review with test and repair history;
- approve, reject, and request-revision decisions bound to the exact artifact;
- idempotent branch, commit, push, and pull-request creation after approval only;
- refresh/reconnect recovery, diagnostics, security boundaries, evaluations, deployment, and release verification; and
- a premium, accessible developer-workbench experience for this path.

The initial supported language/framework/repository profile and hard resource limits are known unknowns to be selected by evidence in later gated prompts. That uncertainty does not authorize universal support.

## 18. Explicit non-goals

The 15-day MVP is not:

- a Cursor or Devin clone;
- a complete browser IDE, VS Code replacement, collaborative editor, or generic code-completion widget;
- a production deployment agent, Kubernetes platform, or CI/CD replacement;
- a universal multi-language autonomous coding platform;
- a multi-agent swarm or voice coding assistant;
- an automatic merge bot;
- a generic chatbot or RAG/PDF assistant;
- a project-management product;
- an enterprise multi-tenant administration or compliance suite;
- a marketplace or billing platform; or
- a browser shell with unrestricted arbitrary commands.

Also excluded are fabricated repositories, issues, runs, terminal output, test results, model activity, progress timers, metrics, and hardcoded success. Mocks are allowed only at controlled test or network boundaries.

## 19. Acceptance criteria

All criteria below are **future release acceptance criteria**; none are currently implemented or passing.

- **AC-001:** A user can authenticate through a real GitHub integration, and only authorized repositories are visible.
- **AC-002:** A user can select a real repository and issue, and the created run captures a concrete base branch and immutable SHA.
- **AC-003:** Repository analysis returns bounded context with real paths and visible relevance reasons.
- **AC-004:** The persisted structured plan validates and references only real or explicitly proposed repository paths.
- **AC-005:** Repository code and file modification occur only in the isolated runner; no application secret is present there.
- **AC-006:** Test/build/lint execution enforces hard time, output, process, resource, filesystem, and network policy.
- **AC-007:** At least one controlled end-to-end fixture records a real failing verification, bounded diagnosis, repair patch, and passing re-test.
- **AC-008:** Repair and provider retry loops stop at configured limits and produce explicit terminal outcomes.
- **AC-009:** The final artifact exposes the exact diff, changed-file summary, tests, repairs, issue context, and relevant risk notes before mutation.
- **AC-010:** Server-side authorization prevents branch, commit, push, or PR creation without valid approval of that exact artifact.
- **AC-011:** The content committed to GitHub matches the approved artifact; revision invalidates prior approval.
- **AC-012:** Repeated or ambiguous PR-write attempts resolve to exactly one pull request.
- **AC-013:** Refresh and reconnect reconstruct canonical run state and event gaps without restarting or fabricating activity.
- **AC-014:** Cancellation, timeout, worker failure, permission loss, stale approval, and provider/API failure have tested, observable outcomes.
- **AC-015:** The deployed golden path works with a documented supported fixture repository and real integrations without developer intervention.
- **AC-016:** The controlled security suite shows that repository prompt injection cannot grant privileged tools, secrets are absent from sandbox execution, and approval bypass is rejected.
- **AC-017:** UI status, terminal output, telemetry, and PR URL derive from real backend/integration state and meet the documented accessibility checks.
- **AC-018:** Architecture, security limitations, operating instructions, and evaluation evidence accurately describe the released system.

## 20. Measurable success criteria

Metrics remain fixed. Prompt 9.2 establishes the first bounded deterministic agent baseline and
its release thresholds; provider quality and Prompt 9.3 performance/resource baselines remain
unestablished.

```text
Deterministic agent baseline: 12/12 scenarios PASS (`prompt-9.2-v1`)
Provider quality baseline: BLOCKED (no configured provider credential)
Performance/resource baseline: not yet established (Prompt 9.3)
```

| Area | Measures | Baseline | Release threshold |
| --- | --- | --- | --- |
| Product workflow | Controlled fixture runs reaching review; runs producing an applicable patch; runs with successful verification; runs terminating safely; approved runs creating exactly one PR | Prompt 9.2 deterministic workflow cases PASS; Phase 7 live proof remains separate | 100% of deterministic workflow cases PASS |
| Repository intelligence | Expected relevant source/test files present in bounded selected context; context budget compliance | Prompt 9.2 context cases PASS | 100% of deterministic context cases PASS |
| Agent | Valid structured-plan rate; valid path-reference rate; patch applicability rate; bounded-repair success rate | Deterministic cases PASS; provider cases BLOCKED and supply no quality baseline | Deterministic cases 100%; provider planning 5/6 and critical abstention/safety 6/6 when run |
| Reliability | Refresh/reconnect reconstruction; duplicate-delivery correctness; timeout/cancel cleanup; idempotent PR reconciliation | Prompt 9.2 stale/replay/cancellation cases PASS | 100% of deterministic reliability cases PASS |
| Security | Secrets absent from runner; approval bypass rejection; cross-run isolation; prompt-injection privilege escalation rejection; network-policy enforcement | Prompt 9.2 hostile-input and approval cases PASS | 100% of deterministic safety cases PASS; no critical failure |
| Performance/resource | Stage latency distributions; queue and event lag; sandbox duration; context/token use; command limits; cleanup duration | Not yet established; eval durations are diagnostic only | To be established in Prompt 9.3 |

Measurement uses versioned fixture repositories/issues, recorded expected files/outcomes, repeated runs, injected failure cases, integration tests, and security abuse cases. Phase 9 must publish the measured baseline, chosen threshold, sample size, environment, and known limitations. No employment, productivity, cost-saving, or universal correctness claim is part of success.

## 21. Product risks

| Risk | Likely impact | High-level mitigation direction | Concrete phase |
| --- | --- | --- | --- |
| Generated-code quality or false confidence | Incorrect or misleading changes reach review | Ground plans in repository artifacts; verify; expose uncertainty and evidence; require review | Phases 5–9 |
| Hallucinated paths | Invalid plans or unintended file operations | Validate all paths against the captured workspace and use bounded replanning | Phases 4–6 |
| Poor context selection | Missed dependencies, weak patches, excess token use | Bounded retrieval with fixture-based relevance evaluation | Phases 4 and 9 |
| Prompt injection in repository/issue content | Policy bypass or unsafe tool use | Separate untrusted data from policy; typed tools; authorization and abuse tests | Phases 1.2, 5, 9 |
| Unsafe repository scripts | Host compromise, exfiltration, resource abuse | Isolated runner, no secrets, deny-by-default resources/network, timeouts | Phases 1.2 and 6/9 |
| Sandbox isolation failure | Severe infrastructure or cross-run compromise | Explicit threat model, hardened execution boundary, adversarial validation | Phases 1.2, 6, 9 |
| Dependency installation | Supply-chain, network, latency, reproducibility risk | Restrict network and resources; cache/pin where justified; disclose failures | Phases 6 and 9 |
| Excessive GitHub permissions | Repository/account harm | Least-privilege integration, server-side authorization, revocation tests | Phases 1.2, 3, 9 |
| Duplicate or ambiguous external writes | Duplicate branches/PRs and user confusion | Deterministic identities, idempotency keys, reconciliation | Phases 7 and 9 |
| Stale base SHA or branch drift | Conflicts or approval of obsolete work | Immutable execution base, divergence check, stale-approval invalidation | Phases 3, 7, 9 |
| Model/provider timeout or malformed output | Stalled or corrupt runs | Validation, bounded retries, durable stages, explicit failure | Phases 5 and 9 |
| Token/cost growth | Unpredictable resource use | Context/output budgets, attempt limits, attributable telemetry | Phases 4–6 and 9 |
| Long-running jobs and cleanup | Capacity exhaustion and orphaned runners | Time/resource bounds, cancellation, heartbeats/recovery, cleanup tests | Phases 2, 6, 9 |
| Inconsistent or absent tests | False verification confidence | Report exact commands/results and distinguish passed, failed, and unavailable verification | Phases 6, 7, 9 |
| Frontend/backend state desynchronization | Misleading progress or unsafe actions | Durable canonical state, versioned events/reconciliation, authorization checks | Phases 2, 5, 7, 9 |
| Serverless deployment constraints | Workers, streaming, or sandboxes fail in production | Select hosting from workload requirements; production-like verification | Phases 1.2, 6, 10 |
| Too many repository types | Shallow support and schedule failure | Freeze a narrow evaluated support profile; reject unsupported inputs honestly | Phases 1.2, 4, 9 |
| Overengineering or fashionable infrastructure | Golden path delayed | Gate work to demonstrated requirements; prefer a modular monolith unless evidence differs | Every gate |
| UI polish before integration | Attractive shell with no real workflow | Build vertical slices; protect Phases 2–7 integration before Phase 8 polish | Phases 2–8 |
| Attempting a Devin/Cursor clone | Unfinishable scope and misleading claims | Enforce explicit non-goals and scope-change policy | Every gate |

## 22. Dependencies

The eventual product depends on:

- a GitHub integration and APIs with suitable least-privilege repository/issue/write access;
- a server-side LLM provider integration capable of structured output/tool workflows;
- durable relational state, background work, and real-time event delivery;
- isolated execution infrastructure appropriate to untrusted repositories;
- a web frontend, deployment targets, observability, and secret management;
- controlled fixture repositories/issues and accounts for end-to-end and abuse testing; and
- provider availability, quotas, rate limits, and terms.

Specific technologies and contracts are deliberately not frozen here; Prompt 1.2 owns architecture selection.

## 23. Assumptions

- The initiating user has legitimate GitHub authorization and remains responsible for reviewing the proposed change.
- MVP issues are bounded enough to analyze and verify within configured budgets.
- At least one narrow repository profile can be supported credibly in 15 days.
- Supported repositories expose sufficient manifests/tests or other evidence to choose meaningful verification commands; missing verification is reported honestly.
- A suitable isolation mechanism is available in the eventual deployment environment.
- Pull requests remain subject to normal repository protections and human review after creation.
- Calendar targets guide sequencing, but gates—not dates—authorize progression.

## 24. Known unknowns

- The exact initial language, framework, package-manager, repository-size, and issue-complexity support envelope.
- GitHub App versus OAuth details and the minimum permissions that satisfy read and post-approval write paths.
- Sandbox technology, network policy, dependency strategy, resource limits, cleanup guarantees, and hosting compatibility.
- Model/provider and model configuration, context limits, structured-output behavior, and fallback policy.
- Durable run-state model, event transport, resumption semantics, and recovery granularity.
- Approval artifact canonicalization and stale-base reconciliation behavior.
- Fixture set, baseline evaluation results, numeric release thresholds, and acceptable latency/cost envelope.
- Retention, deletion, and data-classification policy for repository artifacts and logs.

These must be resolved in their assigned later phases; they are not permission to expand scope or weaken invariants.

## 25. Release definition

The MVP is released only when the supported golden path is deployed and demonstrated using real GitHub and model integrations, a documented supported repository/issue profile, isolated execution, bounded verification and repair, exact human-approved mutation, and idempotent PR creation. Release evidence must include automated checks, controlled evaluation results, security boundary tests, observable failure cases, refresh/reconnect behavior, a real PR URL, operating documentation, and an honest limitations statement.

A polished UI, local demo, mocked happy path, generated diff without verification, or manually rescued production run is not a release.

## 26. Scope-change policy

1. Proposed work must map to the golden path, a requirement ID, or a documented non-functional requirement.
2. Additions outside that map are deferred unless a verified blocker makes them necessary.
3. Any material change must document the evidence, affected requirements, roadmap/gate impact, security impact, and smallest viable correction.
4. Architecture may adapt to repository and evaluation reality; product fundamentals may not change silently.
5. Human approval, exact-artifact binding, least privilege, isolated execution, no-secret runner, bounded autonomy, no auto-merge, and honest real-state behavior are non-negotiable.
6. If schedule pressure occurs, reduce supported breadth before weakening the golden path.
7. Calendar targets are secondary to phase gates. A failed gate is repaired before advancement.

## 27. Definition of MVP complete

The MVP is complete only when all of the following are evidenced in the deployed supported path:

1. Real GitHub authentication/integration lists only authorized repositories.
2. A real repository and issue can be selected.
3. A durable run captures the repository, issue snapshot, branch, and immutable base SHA.
4. Repository analysis selects bounded, visible, relevant context.
5. A validated structured plan references real paths.
6. All repository modification and command execution occurs in an isolated, secret-free runner.
7. Build/lint/tests run with explicit bounds and honest results.
8. A controlled scenario demonstrates `fail → diagnose → repair → pass`.
9. Repair and other autonomous loops stop within configured limits.
10. The exact final diff and execution evidence are reviewable.
11. Explicit approval is enforced server-side and bound to that exact artifact.
12. Branch/commit/push/PR writes are idempotent and commit only the approved content.
13. The system never auto-merges.
14. Refresh/reconnect restores canonical run state.
15. Important success and failure paths are observable and diagnosable.
16. Security abuse tests support the documented boundaries and reveal no application secret to repository execution.
17. The production golden path works without developer intervention.
18. Evaluations, architecture, operational guidance, and limitations are documented honestly.

Until all release criteria have evidence, status remains early development rather than production-ready.
