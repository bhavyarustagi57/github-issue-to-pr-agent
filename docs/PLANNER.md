# Planner and Read-Only Repository Tools

**Implementation status:** Prompt 5.3 planner and Prompt 5.4 workspace integration — COMPLETE / PASS

**Planner boundary:** Produces a durable typed plan and unapplied code-change proposal. The planner
itself never modifies a checkout, executes a command, transitions state, or writes to GitHub.
Prompt 6.2 is the separate downstream consumer that may apply the accepted proposal in isolation.

## 1. Canonical inputs

The production `PlannerStageHandler` is registered for the Prompt 5.2 `planner` capability. It
loads the run, immutable issue snapshot, and completed Phase 4 repository index/context artifacts
from PostgreSQL. Before any provider call, it rejects disagreement among run/repository identity,
preparation, exact base SHA, index digest, context digest, and the context artifact's source-index
digest. It revalidates the run owner's current GitHub repository access, but never substitutes
mutable branch HEAD for the captured SHA.

The initial model request contains bounded issue data and Phase 4 metadata, including selected
real paths and canonical digests. Issue text, paths, source, and every tool result are explicitly
marked untrusted. They cannot change provider settings, tool availability, loop limits, path
policy, state authority, or permissions.

## 2. Finite model/tool loop

Each round uses the frozen provider-neutral Prompt 5.1 function-call interface. OpenAI Responses
remains configured with provider storage, automatic truncation, parallel tool calls, and SDK
retries disabled. The planner requires a typed call on every round and permits exactly these five
functions:

| Tool | Behavior |
| --- | --- |
| `list_repository_files` | Lists sorted, bounded file metadata from the immutable Phase 4 index |
| `read_repository_file` | Reads bounded UTF-8 content by indexed blob SHA from the captured base |
| `search_repository_code` | Searches deterministic path, filename, symbol, import, and reference metadata |
| `lookup_repository_references` | Returns deterministic incoming/outgoing local-file relationships |
| `submit_code_change_proposal` | Submits the final typed plan and unapplied proposal for validation |

The default bounds are eight model rounds, 24 total tool calls, 12 distinct files read, 262,144
cumulative returned source characters, and 524,288 proposal characters. The provider's
per-request input/output/call limits
and the orchestrator's 90-second stage timeout and three-attempt retry cap also remain active. A
duplicate call ID, mixed final/non-final response, call-budget overflow, or exhausted loop fails
with a stable safe code.

Semantic tool rejection is returned to the model as a safe code so it can correct an invented
path or other invalid proposal within the remaining finite rounds. Provider failures retain the
Prompt 5.1 retry classification; the Prompt 5.2 orchestrator remains the sole retry owner.

## 3. Path and read policy

All paths must be normalized repository-relative POSIX paths. Absolute or Windows drive-qualified
paths, backslashes, NUL, empty/dot/parent segments, duplicate separators, and trailing separators
are rejected.

- An `EXISTING` plan path must exactly match a file in the persisted Phase 4 index.
- A `NEW` plan path must be explicitly declared, absent from the index, and outside known
  generated/vendor/noise directories and binary extensions.
- A `MODIFY` or `DELETE` operation must carry the exact indexed base blob SHA and the file must have
  been read successfully during the current bounded planner execution.
- An `ADD` operation carries no base blob SHA and must target an explicit `NEW` path.
- Every proposal path must appear in the plan with the matching existing/new kind; duplicate
  operation paths and conflicting declarations are rejected.

Reads use the existing GitHub blob boundary and the indexed blob identity. Binary, non-UTF-8,
unknown, or over-budget reads fail closed. Search and reference tools consume only deterministic
Phase 4 metadata; no command, dependency, script, repository write, or arbitrary network tool is
available.

## 4. Structured artifacts

`ImplementationPlan` requires a concise objective, contiguous ordered steps, backward-only unique
dependencies, real or explicit-new typed paths with reasons, verification commands with stated
purposes, and bounded risks/assumptions.

`CodeChangeProposal` contains unique `ADD`, `MODIFY`, or `DELETE` operations. Add/modify operations
use full-file replacement text normalized to LF; delete has no replacement content. This is a
deterministic proposal representation, not an applied patch or final review diff.

The trusted service wraps accepted model output with run ID, repository ID, checkpoint ID,
generation, attempt, captured base SHA, index digest, and context digest. A SHA-256 digest over the
canonical JSON binding and typed plan/proposal becomes `artifact_digest`; the model does not
supply canonical identity or the digest.

## 5. Persistence and state

Migration `20260901_0007` adds:

- `planning_artifacts`: one accepted artifact per checkpoint and run/generation/attempt;
- `planner_tool_calls`: delivery-scoped ordered tool activity, safe summaries, argument/result
  digests, status/error, and latency; source and replacement bodies are not stored here; and
- `planner_model_calls`: delivery-scoped typed provider telemetry for every successful round.

Tool/model audit rows are scoped by the checkpoint and lease-derived execution ID, so an expired
lease can be recovered without colliding with earlier delivery evidence. The accepted artifact is
inserted only by the completion action after the Prompt 5.2 lease/generation/version/cancellation
guard passes, in the same transaction that completes the checkpoint. A late, stale, retried, or
cancelled worker cannot accept an artifact.

Successful planning increments the run version, marks the checkpoint `COMPLETED`, emits durable
`orchestration.checkpointed` and `plan.ready`, and sets `current_step=PLAN_READY`. The canonical run
state deliberately remains `PLANNING`; Prompt 5.3 does not claim implementation began.

Authenticated, run-owner and current-repository-authorized
`GET /api/v1/runs/{run_id}/plan` returns the accepted artifact plus safe tool activity and typed
provider telemetry. It returns `PLAN_NOT_READY` when no accepted artifact exists.

Prompt 5.4 also exposes `GET /api/v1/runs/{run_id}/planning-workspace`. Unlike the accepted-only
plan resource, it reconstructs planning in progress, retries, terminal failure, cancellation, or
`PLAN_READY` from bounded PostgreSQL checkpoint/event/audit history. It never substitutes an SSE
projection for state and never returns a placeholder artifact.

## 6. Verification and limitations

The deterministic test matrix covers more than 30 planner-specific success and abuse scenarios,
including strict schemas, unsafe and hallucinated paths, generated/binary targets, blob mismatch,
unread modification, proposal alignment and budgets, deterministic search/references, finite-loop
correction/exhaustion, duplicate/final-call misuse, provider retry classification, telemetry, and
source-content exclusion from audit summaries. Real PostgreSQL migration/ORM tests prove atomic
acceptance and stale duplicate rejection. The real PostgreSQL/Redis/API/worker/SSE gate proves a
planning checkpoint becomes one durable `PLAN_READY` artifact under duplicate delivery.

Known boundaries:

- deterministic tests use a controlled provider boundary; no local OpenAI key or live provider
  smoke is required;
- file reads still use the bounded GitHub HTTP source rather than a checkout;
- lightweight Phase 4 symbols/references are not a compiler-grade semantic graph;
- proposals are not applied and verification commands are descriptions only;
- the planning UI displays safe summaries and proposal operation metadata but deliberately omits
  full replacement content from the activity/review surface;
- no sandbox, command execution, repair loop, final diff, approval, branch, commit, push, PR, or
  merge capability is introduced.
