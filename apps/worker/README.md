# Trusted worker

This package owns Dramatiq actor entry points. It includes the bounded Prompt 2.2 diagnostic actor,
the Prompt 4.3 read-only repository-analysis actor, and Prompt 5.2's durable orchestration actor.
Analysis reads the prepared GitHub commit, persists deterministic index/context artifacts, and
never executes repository code. Orchestration consumes generation/version/attempt-bound jobs,
uses no hidden Dramatiq retries, and now includes the accepted planner, fenced initial execution,
and Prompt 6.3 verification/repair handlers. Repository commands run only through the separate
sandbox control service. Successful verification stops at `PREPARING_REVIEW` handoff; it does not
produce a review artifact or GitHub write by itself. Prompt 7.1 now follows this handoff with a
review checkpoint on the same orchestration actor, freezes the verified artifact, and stops at
`WAITING_APPROVAL`. It performs only bounded exact-base reads and in-memory reconstruction.
No GitHub write handler is registered. Prompt 6.3 is COMPLETE / FROZEN after operator-side
guarded LOCAL Docker verification; production hardened-runtime evidence remains NOT VERIFIED.
See [verification policy](../../docs/VERIFICATION.md) for bounds and exact evidence.

Run from the repository root with `npm run worker:dev` after configuring PostgreSQL and Redis.

Prompt 6.4 adds no worker queue or handler. The browser now observes existing durable execution
history through an authenticated read-only projection. The shared execution sink sanitizes output
before storage/outbox, and verification sanitizes diagnostic excerpts. Frozen-defect repairs and
required post-repair gates are recorded in [Phase 6 audit](../../docs/PHASE_6_AUDIT.md).

Prompt 7.2 registers publication on the existing orchestration queue. It consumes durable
approval after authenticated finalization and records bounded external-step intent, confirmation
and reconciliation under generation/version/lease fencing. It uses the GitHub App user credential;
no sandbox, model call, new queue or token-minting service is added. Required external activation
and recovery limits: [publication](../../docs/PUBLICATION.md).
