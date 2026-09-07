# Phase 5 Final Audit

**Status:** COMPLETE / PASS

**Verified:** 2026-09-03

## Scope boundary

Phase 5 ends at an observable, validated, exact-SHA-bound, unapplied code-change proposal. The
canonical run remains `PLANNING` with `current_step=PLAN_READY`. No repository checkout, patch
application, target command, sandbox, verification/repair loop, final diff, approval, GitHub write,
or merge capability exists.

## Prompt audits

- **Prompt 5.1 — PASS.** `ModelProvider` remains provider-neutral; OpenAI SDK objects and the
  server-only key remain in the adapter boundary; structured results/function arguments are typed
  and strict; zero hidden SDK retry, bounded requests, normalized errors, nullable real usage, and
  optional configured-price estimates remain verified. Secrets/raw provider bodies are absent from
  domain responses, persistence, events, and the browser.
- **Prompt 5.2 — PASS.** PostgreSQL remains canonical; one transition guard owns state changes;
  generation/version/job/request/lease identity protects completion; checkpoints and retry history
  are durable; duplicate/stale work no-ops or fails closed; retry is bounded; cancellation is
  durable; resume reconciles pending/expired work; Redis and SSE remain transient projections.
- **Prompt 5.3 — PASS.** Planning consumes the canonical Phase 4 preparation, exact base SHA, index
  digest, and context digest. Exactly five typed finite read-only/proposal tools enforce normalized
  paths, real versus explicit-new identity, blob/prior-read rules, and bounded content/calls.
  Structured plan/proposal acceptance remains atomic, singular, stale/cancel safe, and unapplied.
- **Prompt 5.4 — PASS.** The authenticated planning workspace reconstructs run/checkpoints,
  optional accepted artifact, all retained-attempt tool/model audit, and durable events from
  PostgreSQL. The responsive UI shows real context, plan/proposal metadata, safe activity,
  nullable telemetry/estimated cost, failure/retry/cancellation, and timeline. SSE only accelerates
  canonical refetch and transport failure retains state.

## Integrated identity and security

The same AgentRun/user/authorized repository/preparation/base SHA/index digest/context digest,
orchestration generation/attempt/checkpoint, and artifact identity flow across Phase 4 context,
provider input, orchestration, planner validation, persistence, REST reconstruction, and UI. No
layer substitutes mutable HEAD or client authority. Repository/issue/model output remains
untrusted; tool arguments and artifacts are validated; GitHub permissions remain `Metadata: read`,
`Issues: read`, and `Contents: read`; the adapters expose no write method.

## Failure and regression evidence

Focused tests cover malformed structured output, hallucinated existing paths, failed repository
reads, provider context limit, provider timeout with bounded attempts/exhaustion, and cancellation
with late-result rejection. Additional coverage proves duplicate event deduplication,
disconnect/reconnect retention, URL refresh reconstruction, projection unavailability isolation,
unknown telemetry/cost truthfulness, partial context, duplicate action suppression, stale worker
rejection, and bounded long-history behavior.

Final results:

- focused backend provider/orchestration/planner/analysis/workspace API: `105 passed`;
- focused frontend planning/event/reconnect: `23 passed`;
- `npm run verify`: web `41 passed` plus production build; API `234 passed, 3 deselected`; worker
  `1 passed`; all lint, format, Python typecheck, and TypeScript typecheck gates passed;
- `npm run verify:db`: `1 passed, 236 deselected` against guarded disposable PostgreSQL;
- `npm run verify:async`: `2 passed, 235 deselected` against real PostgreSQL, Redis, API, worker,
  and SSE;
- in-app browser: 1280×720 and 720×900 had no horizontal overflow or console warnings/errors; the
  running API produced the truthful unauthenticated GitHub state;
- live OpenAI smoke: `SKIPPED — no local key configured`, allowed by the prompt policy.

No dependency, lockfile, environment variable, migration, schema, credential, GitHub permission,
repository, branch, commit, push, or pull request changed in Prompt 5.4.
