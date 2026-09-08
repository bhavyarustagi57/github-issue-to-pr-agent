# Security Architecture and MVP Threat Model

## Vercel/ngrok demo OAuth transport adapter — 2026-09-08

The Next.js Node Route Handlers `/oauth/github/connect` and `/oauth/github/callback` bridge only
OAuth navigation around the observed external-rewrite Set-Cookie delivery defect. Server-only
`UPSTREAM_API_BASE_URL` selects an exact HTTPS upstream origin. Fetch uses GET, manual redirects,
no-store and a 30-second timeout. Connect accepts only GitHub's HTTPS authorization endpoint;
callback accepts only a redirect to the requesting frontend origin. The callback forwards the
original query and only the transaction cookie. Backend error status is retained with a generic
body; upstream bodies and exceptions are never echoed or logged.

Separate Set-Cookie values are retrieved through Node `Headers.getSetCookie()` and appended
individually, never comma-split. Only the known transaction/session cookies are accepted, with
host-only scope and expected paths. Transaction paths (including deletion) become
`/oauth/github/callback`; session remains `/`. Live auth cookies require HttpOnly and SameSite=Lax;
Secure is added. Values and expiry attributes remain unchanged. Missing configuration, unsupported
header APIs, missing transaction cookies and malformed upstream responses fail closed.

Backend state/PKCE validation, token encryption and opaque sessions are unchanged. The demo keeps
`APP_ENV=local`; the existing backend production callback-path validator is not loosened. Provider
access logs must omit callback query strings and auth headers. Real deployed cookie delivery must
still be checked after configuring the frontend callback in GitHub and the backend environment.

## Current Prompt 9.1 security audit — 2026-09-06

This section describes current implementation and supersedes the historical/planned descriptions
below where they differ. Prompt 9.1 is PASS / COMPLETE / FROZEN. Phases 1–8 stay frozen except
the evidenced minimal security repairs listed here. No eval, operations platform, broad readiness
sweep, new product capability or production deployment is included.

### Protected assets and actors

Assets are private repository/issue/source content, durable runs and verification evidence,
immutable approvals, GitHub write authority, provider budgets, session/credential material and
the API/worker/sandbox hosts. Actors include authenticated owners, another authenticated user,
anonymous callers, malicious repository/issue authors and dependencies, semantically influenced
models, external providers, and trusted operators. An authenticated browser still supplies
untrusted IDs and payloads; repository ownership never makes repository code trusted.

### Actual trust-boundary inventory

| Boundary / principal | Untrusted input and dangerous action | Implemented validation / failure / evidence |
| --- | --- | --- |
| Browser → Next.js → API / session user | IDs, JSON, cookies, Origin; private read, queue work, decision | Hashed active sessions, owner predicates, live repository access, Origin/version/idempotency guards; 401/403/404/409; `security_db_cases.py`, API suites |
| API/worker → PostgreSQL / configured DB role | Identifiers, durable artifacts; state/approval mutation | Typed ORM, scoped transactions, immutable approval/artifact triggers, CAS/version/lease checks; guarded DB suite |
| API/worker → Redis/Dramatiq / trusted service | Duplicate/stale jobs and transient signals | Bounded opaque schemas; no credentials/source in jobs; PostgreSQL owns state, fenced worker checks; worker/orchestration/async suites |
| API/worker → GitHub / GitHub App user token | Repository/ref/provider data; private reads and approved writes | Live user/install intersection, typed schemas, encoded path components, no redirects/environment proxies in GitHub client, bounded calls/pages; GitHub and publication suites |
| Worker → model provider / configured provider credential | Issue/source/tool/output text; model proposals | Fixed instructions separate from USER data; typed tools and output, bounded calls/context; no execution/publication capability; planner/provider/verification suites |
| Worker → sandbox control / server bearer token | Identity/archive/proposal/command envelopes | Constant-time bearer check, exact session/run/repo/base identities, bounded bodies; worker client disables environment proxy and redirects; control/implementation tests |
| Control → OCI / trusted operator runtime | Hostile source/archive/package scripts; repository execution | Fixed shell-free control argv, pinned image, production runsc/Kata guard, no host mounts/socket, non-root, dropped caps, no network, resource limits; sandbox tests |
| Repository/issue/source → intelligence/planner | Traversal, malicious prose, fake policy | Exact-SHA reads, path/type/budget filters, untrusted USER wrappers, finite strict tool dispatcher; context/planner tests |
| Test/build stdout/stderr → worker/model/UI | Credential text, ANSI, policy override, output flood | Byte/chunk bounds, conservative ingestion redaction and partial-line suppression, typed diagnosis, inert React text; execution/verification/frontend tests |
| Approved artifact → GitHub / owner plus fenced worker | Stale/tampered decision/base/artifact, duplicate request | Immutable digest/run/repository/verification/actor/version binding, live permission/base checks, deterministic refs and ambiguous-write reconciliation; review/publication DB cases |
| PostgreSQL events → browser / current owner | Cursor probing, expired/revoked open stream | Authenticate before run/cursor lookup; ownership before cursor errors; live authorization before every ≤200-event batch; close on failure; SSE security tests |

### Findings and minimal repairs

| ID / severity | Evidence before repair | Repair and regression |
| --- | --- | --- |
| S91-01 HIGH | An already connected product SSE stream never revalidated its session or repository access and could continue delivering private events after revocation | Recheck before each replay batch, close on any auth failure; `test_sse_revocation_stops_before_private_event_replay` |
| S91-02 MEDIUM | SSE queried cursor existence before owner checks; legacy diagnostic rows bypassed product authentication based only on nullable preparation | Authenticate first, owner before cursor, diagnostic exemption only under explicit non-production switch; unauthorized/cross-user malformed-cursor tests and real HTTP/DB matrix |
| S91-03 MEDIUM | No API inbound request quota, aggregate body limit or JSON nesting guard | Bounded process-local windows and streamed 64 KiB body/nesting limits; overflow, quota reset/capacity, alternate OAuth method and real-user tests |
| S91-04 MEDIUM | No API/web baseline headers; most private API responses lacked explicit cache prohibition | Compatible headers and API no-store, preserving Next.js rendering; CORS/error header tests and production build |
| S91-05 MEDIUM | Existing output redaction did not protect formatted API/worker log messages or exception tracebacks | Install consistent LogRecord message redaction; suppress raw tracebacks/stack data; session-labelled output also redacted; realistic formatted sentinel test |
| S91-06 LOW | HTTP configuration accepted URL userinfo/fragments and production browser/callback HTTP; validation exception strings could include invalid secret input | Reject those URLs, require production HTTPS, hide input values in configuration errors; unsafe URL matrix, invalid-secret sentinel and existing settings tests |
| S91-07 LOW | Non-ASCII signed cursor input could raise an unnormalized encoding/compare exception | Bound token length and require ASCII before verification; malformed-token tests |
| S91-08 LOW | Sandbox HTTP client inherited process proxy configuration | Explicit `trust_env=False`, `follow_redirects=False`; existing typed-client/implementation suite; transport settings inspected |

No tested approval bypass, cross-user mutation, application host execution, or server credential
propagation to a repository process was found. This is a bounded audit conclusion, not a universal
security guarantee. The absence of a new defect in authentication cryptography, durable approval,
publication reconciliation or execution policy is not a reason to redesign those systems.

### Authentication, authorization and GitHub least privilege

IMPLEMENTED CONTROL: OAuth uses encrypted purpose/expiry-bound state, S256 PKCE and fixed
callback/web targets. The random 48-byte session token is SHA-256 hashed in PostgreSQL; expiry,
revocation and active user status are checked. Cookies are HttpOnly, SameSite=Lax, host-only, with
Max-Age; the session path is `/`, transaction path is `/api/v1/github/callback`; production adds
Secure. State-changing product requests require the exact configured Origin. The OAuth POST is
the state/PKCE-protected compatibility entry point. No logout endpoint, webhook handler, App
private-key signing or installation-token minting is implemented; do not imply otherwise.

IMPLEMENTED CONTROL: Repository/issue access uses current user plus installation scope. Run,
plan, execution, review, decision and publication access also requires the canonical owner.
Preparation creation and replay bind the actor. Approval remains in WAITING_APPROVAL, rejection
enters REJECTED, and publication is a separate request with no client-supplied patch. Durable
tests include wrong actor/run/artifact/digest/version, missing/rejected approval, stale base,
permission denial, duplicate requests, recovery, ambiguous external responses and stale workers.

Current minimum GitHub repository permissions are **Metadata: read, Issues: read, Contents: write,
Pull requests: write**. Read paths consume repository/issue/commit/tree/blob APIs; publication
consumes Git database/ref and PR APIs. It reuses the encrypted GitHub App user token, not an
installation token. It also requires live repository push permission, an active installation and
a non-archived repository. No Administration, Workflows/Actions write, Members, Secrets or
Deployments permission is required. Workflow-file changes, force push, general writes and merge
are unsupported. Denial records a safe failure and cannot claim a successful PR.

The designated scratch-repository live permission activation and real-PR gate passed on
2026-09-06 in Phase 7. Prompt 9.1 did not change the GitHub App, credentials or remote repository.
Historical Phase 3/6 read-only permissions remain accurate historical evidence.

### Server secrets, model input and logging

IMPLEMENTED CONTROL: GitHub client secret, encrypted user access/refresh tokens and Fernet key,
application session secret, provider key, database/Redis credentials and sandbox bearer token
remain trusted-server material. Browser configuration contains only the public API origin and
optional controlled diagnostic UUIDs. API projections omit credentials, rejected validation values
and provider/engine errors. Source transfer carries archive bytes and opaque identities, never a
GitHub credential. Sentinel tests verify the OCI environment has only HOME/LANG/LC_ALL/PATH/TMPDIR
and sandbox run/session/base identity; no GitHub/provider/session/DB/Redis/control credential.
App private keys, installation tokens and webhook secrets are not current configured features.

IMPLEMENTED CONTROL: Fixed provider instructions and tool definitions are distinct from untrusted
USER issue/source/tool-result messages. The model can propose bounded changes but cannot add tools,
execute a host command, change sandbox policy or approve/publish. Tests deliberately return
prohibited calls after hostile source reads and observe rejection and bounded exhaustion. Hostile
verification output is sanitized evidence supplied to a typed diagnosis; deterministic repair
eligibility, path/protected-file checks and attempt limits remain authoritative.

IMPLEMENTED CONTROL: API/worker formatted log messages reuse `safe_text`, including headers,
token/DSN/assignment/session patterns; raw exception tracebacks and stack strings are suppressed.
Existing structured metadata remains allowlisted IDs/codes and must not be used for arbitrary
payloads. Sandbox lifecycle logs already use fixed messages and allowlisted identity/outcome
fields. General logs do not record issue/source/prompt/tool/output bodies. Execution text uses
the existing conservative ingestion redactor; partial/continued lines are withheld. Unknown or
encoded repository secrets cannot be universally detected. The log factory is installed in API
and worker entry points, not claimed as an infrastructure-wide redaction service.

### Exact HTTP, path, URL and command controls

IMPLEMENTED CONTROL: API body ≤65,536 bytes including chunked ingress; JSON nesting ≤32;
Pydantic still limits fields, arrays and identifiers. Stable 413/422/400 errors omit the payload.
Per-process 60-second quotas: OAuth GET/POST connect plus callback 20 per peer; repository/run
ingress 240 per peer; authenticated reads 120 and POSTs 30 per canonical user across routes.
Multiple internal checks charge once per HTTP request. Capacity is 10,000 active category/identity
buckets, with fail-closed rejection instead of active-entry eviction. 429 includes Retry-After.
Health/readiness are excluded. Quota defaults are not measured throughput claims.

IMPLEMENTED CONTROL: Exact configured credentialed CORS allows only GET/POST and required
headers; disallowed origins get no allow-origin response and preflight fails. API responses use
nosniff, no-referrer, DENY framing, frame-ancestors/base-uri CSP, disabled camera/mic/location and
no-store. Next.js adds equivalent compatible headers with self base-uri and no objects. No UI
redesign or strict script CSP is claimed. Configuration excludes credentials/fragments and
requires production HTTPS for browser and callback URLs.

IMPLEMENTED CONTROL: Source/archive/proposal/workspace path validators reject traversal,
absolute/Windows/UNC forms, empty/repeated separators, dangerous encodings where relevant and
symlinks/devices. Image helpers recheck ancestor/final containment before reads/writes. Legitimate
relative dotfiles are handled according to the existing ignore/protected-file policy. Actual
GitHub requests use the configured canonical production HTTPS host and encoded path components;
PR links must match exact GitHub owner/repository/number. There is no browser-supplied arbitrary
URL fetcher. Local/test GitHub endpoints and the private sandbox endpoint are trusted operator
configuration. Provider endpoint/proxy environment is also trusted operator configuration and
must not be derived from repository content.

IMPLEMENTED CONTROL: Only discovered root npm/pnpm install/build/lint/test argv is accepted.
The command cwd is `.`, install needs explicit elevated policy, and repository script bodies
execute only inside the isolated container. Model arguments cannot provide a host shell or
environment. Deterministic tests reject shell metacharacter argv, arbitrary shell, traversal and
absolute cwd before execution. OCI tests cover denied network, secret absence, symlinks, resource
bounds, cleanup and ownership. Production runtime proof is still a separate deployment obligation.

### Residual risks and deployment assumptions

- DEPLOYMENT ASSUMPTION: A trusted ingress supplies TLS/HSTS, request time/header/connection limits,
  correct proxy identity and shared rate enforcement across multiple API processes. Local quotas
  reset on restart and do not claim distributed abuse prevention. SSE start rate is limited;
  connection/concurrency ceilings must also be enforced at ingress.
- DEPLOYMENT ASSUMPTION: Dedicated sandbox infrastructure, immutable reviewed image and verified
  runsc/Kata are mandatory. Existing local runc evidence is not production isolation proof; Docker
  and kernel vulnerabilities, malicious dependencies and side channels remain risks.
- RESIDUAL RISK: Revocation can race already authorized requests or a ≤200-event replay batch;
  delivered bytes cannot be withdrawn. Revalidation increases GitHub API usage and closes streams
  on provider failure; reconnect must rebuild from canonical state.
- RESIDUAL RISK: Malicious prose can still influence model judgment and propose unwanted code.
  Deterministic capability boundaries, bounded verification and human review constrain the impact.
- RESIDUAL RISK: Redaction can miss unknown/encoded secrets and suppress useful benign diagnostics.
  Existing historical data is not retroactively erased. Structured logging must retain its fixed
  allowlist; external ingress/provider/daemon logs need their own redaction and access controls.
- RESIDUAL RISK: A compromised trusted API/worker or encryption key can decrypt user tokens.
  Session/device theft, operator misconfiguration and external provider outages remain possible.
  GitHub permissions grant broader API authority than the application exposes.
- RESIDUAL RISK: GitHub offers no multi-step transaction with atomic base comparison; concurrent
  upstream changes and uncertain remote completion retain the documented reconciliation limits.
- NOT VERIFIED: Production hardening and live OpenAI E2E. The recorded provider billing/rate-limit
  blocker is unchanged by this audit. No fresh live provider or GitHub mutation is claimed.

### Historical architecture and phase evidence

The remaining sections retain the earlier full-product requirements and phase history. Planned
installation tokens, egress exceptions, incident tooling and release verification below are not
claims that those capabilities are implemented. Current controls and risks are enumerated above.

Prompt 7.2's approved GitHub write boundary is implemented in [PUBLICATION.md](PUBLICATION.md).
It requires live user/installation repository authority, Contents write and Pull requests write,
exact durable approval, captured base and current worker lease before mutation. Operator activation
was verified by the later Phase 7 live gate. Workflow-file changes, arbitrary refs/content, force pushes, general GitHub writes
and auto-merge are unsupported. Uncertain external outcomes remain explicit; no second ambiguous
PR create is issued. Earlier planned control descriptions remain full-product requirements.
Prompt 7.3's whole-phase security, durability, authorization, idempotency and state-machine checks
pass with no engineering repair required; see [PHASE_7_AUDIT.md](PHASE_7_AUDIT.md). Live GitHub
permission activation and mutation passed in the later designated scratch-repository exit gate.

**Status:** Planned full-product controls with Phases 1–5 verified and Prompts 6.1–6.4 PASS /
COMPLETE / FROZEN, including the final audited post-repair LOCAL runc gate. This is not production-hardened
runtime evidence. Production immutable-image + runsc/Kata verification remains an unverified
deployment requirement, not a Prompt 6.2 blocker. Prompt 7.1 implements review and durable human
decisions; Prompt 7.2 adds the bounded approved-write controls above. The designated scratch-
repository live real-PR gate passed on 2026-09-06, so Phase 7 is COMPLETE / AUDITED / FROZEN.
Deployment hardening remains planned. See [REVIEW.md](REVIEW.md),
[PUBLICATION.md](PUBLICATION.md), and [PHASE_7_AUDIT.md](PHASE_7_AUDIT.md).

**Scope:** Supported 15-day MVP golden path

**Security posture:** Explicit boundaries and residual risk, not a claim of complete isolation

Prompt 7.1 now protects exact artifact freezing and durable authenticated decisions through the
existing worker fences, owning-run transactions, live repository authorization, exact-origin
CSRF checks, expected versions and durable idempotency. Artifacts/decisions are database-immutable.
Approval never queues a GitHub mutation. Cancellation preserves audit history but removes
eligibility; Prompt 7.2 now implements current-head stale-base validation. Review source/diff are bounded
inert text, never terminal output or executable markup. Known secrets/unsafe control content
fail closed; this is not universal secret detection. No new secret enters a sandbox and no
host execution fallback exists. Limits and residual risks: [REVIEW.md](REVIEW.md).

## 1. Security objectives

Prompt 6.3 adds no shell or permission expansion. Diagnosis has strict bounded source/failure
context; server-only `MAX_REPAIR_ATTEMPTS` accepts 1–3. Current-blob validation, immutable repair
lineage, run/version/generation/lease fencing and mandatory full checks gate acceptance. The fixed
workspace-read helper retains path/symlink containment and returns at most 12 files / 64 KiB.
Read-only rootfs, non-root identity, dropped capabilities, no-new-privileges, no privileged mode,
no Docker socket/host repository mounts, secret-free environment, denied network and existing
resource/output/time caps remain unchanged. No host execution fallback was added. Real Docker
repair evidence is now PASS on the operator's rebuilt local runc image (`5 passed, 79 deselected,
1 warning in 137.85s`), resolving the earlier Codex blocker. Production hardened runtime evidence
is NOT VERIFIED and still requires immutable-image + runsc/supported Kata. Live OpenAI E2E remains
BLOCKED by `PROVIDER_RATE_LIMITED` / API billing; it does not prevent Prompt 6.3 closure. See
[VERIFICATION.md](VERIFICATION.md) for exact semantics and residual risks.

1. Only authenticated and currently authorized users access private repository/run data.
2. Repository and issue content cannot grant privileges or redefine system policy.
3. Arbitrary repository execution cannot reach trusted application hosts or server secrets.
4. Agent, command, network, output, resource, retry, and repair behavior is bounded.
5. GitHub mutation occurs only for the exact approved artifact and converges on one PR.
6. Failures, abuse attempts, and boundary violations are observable without leaking secrets.

## 2. Non-negotiable assertions

- Repository content is untrusted.
- Arbitrary repository code executes only inside the isolated runner.
- Server secrets never enter arbitrary repository execution.
- PostgreSQL owns canonical durable state; Redis does not own canonical AgentRun state.
- Real-time events are safe projections, not authorization or canonical truth.
- Agent and repair loops are bounded.
- Final GitHub mutation requires explicit human approval bound to the exact final artifact.
- External GitHub writes are idempotent.
- No auto-merge.

## 3. Trust-boundary model

```mermaid
flowchart LR
    U[Authenticated browser user]

    subgraph APP[Trusted application boundary]
      WEB[Next.js web]
      API[FastAPI API]
      WORKER[Worker and orchestrator]
      DB[(PostgreSQL)]
      REDIS[(Redis queue and transient signals)]
    end

    subgraph EXT[External partially trusted providers]
      GH[GitHub API]
      OAI[OpenAI API]
    end

    subgraph RUN[Untrusted execution boundary]
      CTRL[Sandbox control interface]
      BOX[Ephemeral isolated runner]
      REPO[Repository code, scripts, dependencies, output]
    end

    U -->|HTTPS, untrusted input| WEB
    WEB -->|authenticated REST and SSE| API
    API -->|validated transactions| DB
    API -->|jobs / transient wakeups| REDIS
    REDIS -->|at-least-once jobs| WORKER
    WORKER -->|validated checkpoints| DB
    API -->|installation-scoped calls| GH
    WORKER -->|installation-scoped reads| GH
    WORKER -->|typed structured requests| OAI
    WORKER -->|opaque job spec, no server secrets| CTRL
    CTRL --> BOX
    BOX --> REPO
    BOX -->|bounded artifacts and status| CTRL
    CTRL -->|validated bounded result| WORKER
```

The browser becomes trusted only as an authenticated user interface; all browser input remains untrusted and every operation is authorized server-side. GitHub and OpenAI are external dependencies whose responses require validation. The runner and everything originating from a connected repository are untrusted even when the repository owner is the current user.

## 4. Boundary crossing rules

| From → to | Data crossing | Required validation/control |
| --- | --- | --- |
| Browser → API | IDs, issue selection, decisions, cancellation, cursors | Session, CSRF, schema validation, authorization, expected version, idempotency, bounded text |
| GitHub → API/worker | Repository/issue metadata, refs, blobs, errors | Installation scope, provider schema, size/encoding/path/ref validation, rate-limit handling |
| Repository → intelligence/model | Filenames, source excerpts, manifests, issue text | Treat as quoted data, ignore/noise policy, secret scanning/redaction, context limits, prompt separation |
| OpenAI → orchestrator | Structured plan/tool arguments | Strict schema, enum/path/URL/command policy, repository reality checks, budget and transition checks |
| Worker → runner | Base source reference, patch/tool plan, verification policy | Signed/authorized opaque execution request, no credentials, allowlisted operation types, limits |
| Runner → worker | Diff, status, exit codes, bounded output | Size caps, content encoding, path validation, redaction, artifact digest, never execute returned text |
| API/worker → GitHub | Read calls or approved write intent | Installation token, repository scope, artifact/approval/base checks, idempotency and reconciliation |
| PostgreSQL → SSE/browser | Canonical views and safe events | Per-run authorization, payload schema, redaction, event retention and sequence checks |

## 5. Secret boundaries

Absolute invariant:

```text
No server secret enters arbitrary repository execution.
```

```mermaid
flowchart TD
    SM[Deployment secret manager]
    API[API environment]
    WORKER[Worker environment]
    TOKEN[Short-lived GitHub installation token in memory]
    GH[GitHub]
    OAI[OpenAI]
    DB[(PostgreSQL)]
    REDIS[(Redis)]
    BOX[Isolated runner]
    BROWSER[Browser]

    SM --> API
    SM --> WORKER
    API -->|mint in memory| TOKEN
    WORKER -->|mint in memory| TOKEN
    TOKEN --> GH
    WORKER -->|API key over TLS| OAI
    API -->|DB credential| DB
    WORKER -->|DB credential| DB
    API -->|Redis credential| REDIS
    WORKER -->|Redis credential| REDIS
    API -->|secure session cookie only| BROWSER
    WORKER -->|secret-free job| BOX
```

### 5.1 Secret-flow table

| Secret | May exist/transit | Must never appear | Logging/redaction | Runner/browser rule |
| --- | --- | --- | --- | --- |
| GitHub App private key | Secret manager; trusted API/worker memory only while signing | DB plaintext, Redis payload, events, artifacts, model prompts, runner, browser | Never log; fingerprint/key ID only | Never exposed to either |
| GitHub App client secret / OAuth credentials | Secret manager and callback/auth service memory | URLs, client JS, runner, logs, provider prompts | Full redaction | Browser receives only state-bound redirect/session outcome |
| GitHub user access/refresh token | GitHub TLS call; encrypted PostgreSQL ciphertext; trusted API memory during bounded calls | Browser, query string, logs, Redis, events, runner, plaintext DB | Never log; retain only expiry/revocation metadata | Never exposed; refreshed/rotated server-side |
| Short-lived installation token | Trusted API/worker memory and TLS to GitHub | Durable DB, Redis, runner environment/files, events, browser | Never log; expiry/installation ID only | Never exposed; sandbox receives repository material through controlled transfer |
| OpenAI API key | Secret manager, trusted worker/provider adapter, TLS to OpenAI | API response, DB artifact, Redis job, runner, browser | Never log; provider/account alias only | Forbidden in browser and runner |
| PostgreSQL credentials | Secret manager and trusted API/worker runtime | repository workspace, events, browser, logs | DSN/password redaction | Forbidden in runner/browser |
| Redis credentials | Secret manager and trusted API/worker runtime | jobs as data, repository workspace, events, browser | Connection string redaction | Forbidden in runner/browser |
| Application/session signing/encryption keys | Secret manager and API/auth runtime | worker jobs unless required, runner, browser JavaScript, logs | Never log | Browser receives opaque secure cookie only; never runner |
| Session cookie/token | Browser cookie jar and API over HTTPS | logs, URLs, SSE payload, repository/model content | Header/cookie redaction | `HttpOnly`, `Secure`, `SameSite`; never runner |
| Deployment/infrastructure credentials | Deployment control plane and explicitly required trusted service | application artifacts, repository, runtime logs, runner | Never log | Never browser/runner |

Secrets are rotated/revoked through provider and deployment mechanisms. Short-lived tokens are minted as late as possible and discarded after the bounded call. Encryption at rest does not justify storing unnecessary tokens.

## 6. Authentication and authorization architecture

- GitHub user authorization establishes application identity; GitHub App installation controls repository access.
- State and PKCE are validated for browser authorization flows. Redirect URIs are fixed configuration.
- Sessions use secure server-side validation and CSRF protection for state-changing cookie-authenticated requests.
- User-to-installation authorization is checked on repository listing, run creation/read, events, decisions, cancellation, and again immediately before GitHub writes.
- Run ownership and installation scope both matter; knowing a run ID does not grant access.
- Revocation or installation removal blocks privileged work and invalidates cached authorization promptly.
- Approval requires authenticated user authorization, current artifact digest, expected run version, and current repository permission.

Prompt 3.1 implements the authentication/session foundation for the repository-list surface. State and S256 PKCE
are tied to an authenticated-encrypted expiring `HttpOnly` transaction cookie. Canonical GitHub identity comes only
from `/user`; installation mappings come only from the live user-installations API. Application
sessions are opaque, stored as SHA-256 hashes, expire, and use `HttpOnly`, `SameSite=Lax`,
production-`Secure` cookies. GitHub user/refresh tokens use an independent Fernet key at rest and
rotate atomically. Every repository page re-fetches live user-installation authority and calls the
GitHub endpoint that enforces the intersection of user access and App installation scope.

Prompt 3.2 applies that same live authority check to issue list/detail and every new preparation.
An internal repository UUID is joined through the authenticated user's active installation mapping
and then matched to the live provider repository numeric ID before issue or ref reads. Exact replay
is a read of the already-authorized immutable result: it remains scoped to the authenticated user,
constant-time compares the request fingerprint, verifies the repository/issue binding, and requires
the canonical installation/user/repository mapping to remain active, but does not repeat external
issue/ref calls. Issue numbers and all browser IDs remain selectors, never authorization. Pull
requests returned by GitHub's issues API are excluded/rejected. The preparation mutation accepts no
base SHA or provider authority identifier, requires exact `Origin == WEB_ORIGIN` plus a custom
bounded idempotency header, and stores only the key hash. It resolves the provider default-branch
commit server-side and inserts an immutable user/repository/issue/SHA record. `Metadata: read`,
`Issues: read`, and `Contents: read` are the complete repository permission set exercised; no
GitHub write permission or operation is present.

Prompt 3.3 preserves those server boundaries in the browser. All API requests use the opaque
`HttpOnly` session cookie; GitHub credentials, application secrets, and raw idempotency keys are not
rendered or logged. Repository and issue identifiers remain selectors. Canonical issue bodies are
rendered as React text without an HTML injection path, and response binding checks plus abort/version
guards prevent stale repository/issue/preparation projections. The browser supplies only a random
idempotency header for preparation and cannot supply the captured branch or SHA. Authorization,
replay, and immutable source identity remain server/database responsibilities.

Prompt 4.1 treats every tree path and blob as untrusted data. Repository-relative paths reject
absolute, backslash, NUL, empty-segment, trailing-slash, and traversal forms before indexing.
Hard noise/generated/binary rules cannot be negated by repository content; `.gitignore` adds
bounded repository-supplied exclusions. Blob SHA, declared size, base64 encoding, UTF-8/NUL state,
per-file bytes, total bytes, entry/file/provider-read counts, and extracted signals are validated
or capped. Indexing performs only GitHub GETs from the exact prepared commit, never executes target
code, never invokes package scripts, and emits metadata/signals rather than source contents or
credentials. Truncation and limits become explicit partial outcomes.

Prompt 4.2 treats canonical issue title/body/labels and every index signal as untrusted evidence.
Unicode-normalized lexical/path/identifier collections are capped and cannot modify the separate
frozen retrieval configuration. Output paths originate only from the validated exact-SHA index.
Scoring uses centralized server-owned weights, fixed stable tie-breaking, one-hop relationship
expansion, and hard candidate/relationship/file/byte/estimated-token bounds. Explanations are
bounded templates derived from typed evidence rather than issue instructions or hidden reasoning.
Weak, partial-index, expansion-limit, and budget outcomes are explicit. The service has no route,
credential input, provider/model call, execution primitive, database mutation, or GitHub operation.

Prompt 5.1 implements the trusted model-provider boundary but does not feed repository content to a
model from the product workflow. `OPENAI_API_KEY` is a server-only `SecretStr`, is never required by
browser/health/Phase 4 paths, and is read only to construct the trusted adapter. Domain contracts,
safe exceptions, telemetry, and tests contain no credential, authorization header, prompt body, raw
provider body, refusal text, or OpenAI response object. Structured output and generated function
arguments must pass strict Pydantic schemas; unknown/malformed calls are rejected and no call is
executed. Input characters, output tokens, timeout, and accepted function-call count are bounded;
automatic truncation, provider response storage, parallel calls, and SDK retries are disabled.
Prompt 5.2 adds secret-free generation/version-bound queue payloads, PostgreSQL checkpoints,
exclusive leases, stale-result rejection, one explicit retry owner with a hard attempt cap,
durable cancellation, and expired-lease recovery. Prompt 5.3 binds the production planner to exact
Phase 4 digests/base SHA and exposes only five strict read-only/proposal tools. Paths, existing/new
identity, blob SHA, prior reads, file/text/proposal budgets, function names/arguments, loop rounds,
and call IDs are validated. Repository content is sent only as explicitly marked untrusted bounded
evidence. No generated operation is applied or executed, and stale/cancelled work cannot accept an
artifact. Safe audit rows omit source and replacement bodies.

## 7. Sandbox security architecture

The sandbox is a hard trust boundary and the only location where repository code, dependency scripts, build scripts, linters, or tests may execute.

Prompt 6.2 makes that rule executable. The worker sends source/proposal/typed command metadata only
to an authenticated separately deployed controller; application/provider/GitHub/database/Redis
secrets never enter the container. The target is non-root with a read-only root, isolated writable
tmpfs, no mounts, no inherited environment and `network=none`. Proposal paths and base blobs are
validated before mutation. Discovery—not model text—constructs the only permitted argv. Install is
explicitly elevated and default-denied; build/lint/test require discovered scripts. stdout/stderr
is untrusted, bounded, safely decoded, persisted and projected without becoming authority.

Required properties:

- one ephemeral execution environment and workspace per run/attempt;
- checkout/materialization of the immutable captured base SHA;
- read-only base image/root where practical and one bounded writable workspace;
- normalized repository-relative path enforcement, symlink-aware containment, and no host mounts;
- non-root identity, minimal capabilities, seccomp/runtime isolation appropriate to the selected technology;
- CPU, memory, process/PID, wall-clock, disk/inode, file-size, and stdout/stderr limits;
- deny-by-default egress and ingress; dependency access only through an explicit later policy/proxy if measured as required;
- no application/provider/GitHub/database/Redis/session/deployment secrets;
- bounded control channel with opaque execution identity, not arbitrary host shell access;
- cooperative cancellation followed by forced termination and bounded cleanup;
- workspace destruction and orphan reconciliation after terminal state or lease expiry;
- artifact digesting, output encoding validation, and secret-pattern redaction before trusted ingestion.

Docker alone is not the security claim. Phase 6 must choose and verify a hardened runtime or microVM boundary on dedicated execution infrastructure. Standard serverless functions are not assumed to provide suitable isolation, process control, duration, filesystem, or cleanup behavior.

Prompt 6.1 implements ADR-021: a Docker-compatible OCI control backend on separately deployed
execution infrastructure with production-required gVisor `runsc` or Kata runtime and immutable
image digest. Creation uses `network=none`, read-only root, UID/GID 65532, all capabilities dropped,
`no-new-privileges`, no mounts/socket/privileged mode, and separate bounded tmpfs source/control/
work/home directories. CPU, memory/swap, PID, wall-clock, output, workspace, archive, per-file, and
file-count policy is centralized and bounded. The target receives eight explicit non-secret
environment names rather than inherited API/worker environment.

Exact run/repository/preparation/base-SHA/source-digest labels and an immutable root-owned identity
file fence ownership. Input tar is digest-checked, parsed, path-validated, and rebuilt; links and
special files are rejected, so symlinks cannot escape. Timeout/output breaches force-remove the
container and report whether termination succeeded. Cleanup is ownership-checked, idempotent, and
paired with bounded label-scoped orphan reaping. No arbitrary command interface exists yet.

Read-only-rootfs bootstrap uses fixed image-owned Python argv over bounded `docker exec` stdin.
Source and canonical identity are revalidated and written only to root-owned source/control tmpfs
paths, acknowledged by digest, and then consumed by the non-root materializer. No `docker cp`,
host path, configurable destination, shell, mount, socket, privilege, network, or inherited
environment is introduced.

Deterministic abuse tests pass. Docker Desktop is healthy on the operator host; guarded local-only
`runc` runs exposed the repaired inspect-diagnostic portability defect and then the repaired
read-only-rootfs `docker cp` incompatibility. After both repairs and an immutable image rebuild,
the guarded local suite passed `2 passed`, covering runtime isolation, network denial, secret
absence, resource enforcement, descendant kill, and cleanup. This is local `runc` evidence only;
production still requires configured `runsc` or Kata and a pinned production image. That
deployment requirement does not block Prompt 6.1, which is PASS / COMPLETE / FROZEN.
See [SANDBOX.md](SANDBOX.md).

Residual risk remains from runtime/kernel escape, side channels, malicious dependencies, provider compromise, and isolation misconfiguration. The MVP must document the selected runtime's limitations and must not process repositories whose risk exceeds the supported boundary.

## 8. Prompt-injection and agent-control policy

- System/developer policy and typed tool definitions are separated from repository/issue content.
- Repository text is clearly delimited and attributed as untrusted evidence.
- The model cannot grant itself tools, network, secrets, permissions, retries, context, or new states.
- Tool arguments are untrusted until schema, state, path, repository, and policy validation succeeds.
- Model output cannot directly invoke a shell; trusted orchestration maps an approved typed operation to the sandbox control API.
- Useful artifacts and concise rationale are persisted; hidden chain-of-thought is neither requested nor exposed.
- Malicious test output and repair prompts remain data and cannot override the attempt budget.

## 9. GitHub mutation integrity

The write gate validates, in order:

1. authenticated user and active installation/repository authorization;
2. current run state permits finalization;
3. approval is valid for the current immutable review artifact digest and run version;
4. artifact repository and captured base SHA match the run;
5. live base branch still points to the captured SHA;
6. deterministic write operation record exists or is created uniquely;
7. branch/commit/PR operations reconcile by deterministic head branch and run marker.

No patch content is accepted at the finalization endpoint. Any source/artifact mismatch blocks the write. If a GitHub response is lost, the system queries the deterministic branch/commit/PR identity before retrying. It never creates a random second branch/PR. Branch protection errors are surfaced; protections are not bypassed. No auto-merge.

## 10. Threat model

Controls below are planned, not implemented. Verification phases refer to the roadmap.

| ID | Asset | Threat / entry point | Impact | Planned control | Residual risk | Implementation | Verification |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T-01 | Private repositories | Unauthorized/IDOR run or repository ID | Source disclosure or mutation | Opaque IDs plus server-side ownership and installation authorization on every resource | Authorization bugs | Phases 2–3 | Phases 3 and 9 |
| T-02 | User account/approval | Session theft, CSRF, approval endpoint abuse | Unauthorized approval/write | Secure cookie, CSRF, reauthentication policy if required, expected version, artifact digest, audit | Compromised user device/session | Phases 2 and 7 | Phases 7–9 |
| T-03 | GitHub installation scope | Account/installation confusion or revoked access | Cross-repository access | Explicit user-installation mapping and immediate pre-write revalidation | Provider propagation delay | Phase 3 | Phases 3 and 9 |
| T-04 | Agent policy | README/issue/comment/package prompt injection | Tool or permission escalation | Treat content as data, typed tools, state/policy checks, no model authority | Model may still propose misleading work | Prompt 5.1 provider schema primitive; remaining controls Phases 5–6 | Phase 5 and 9 |
| T-05 | Command boundary | Model-generated shell fragments or malicious package scripts | Command injection, compromise | No trusted-shell interpolation; typed argv/policy; all repository commands in sandbox | Allowed package script remains hostile inside sandbox | Phase 6 | Phases 6 and 9 |
| T-06 | Workspace/host | `../`, absolute paths, encoded paths, symlinks | Write/read outside workspace | Normalize/resolve, containment check after symlink resolution, no host mounts | Runtime/filesystem bugs | Phases 4 and 6 | Phases 6 and 9 |
| T-07 | Server secrets | Secret exfiltration through environment, files, logs, or network | Provider/account compromise | No secrets in runner, minimal trusted env, redaction, deny network, no host filesystem | Sandbox escape could reach host | Phases 2–6 | Phase 9 |
| T-08 | Network/infrastructure | SSRF or arbitrary egress from URLs/dependencies | Internal probing or exfiltration | Validate schemes/hosts, deny metadata/private networks, egress proxy/allowlist if enabled | DNS rebinding/provider compromise | Phases 3 and 6 | Phase 9 |
| T-09 | API/worker host | Sandbox/runtime escape | Host or cross-run compromise | Dedicated runner host/pool, hardened runtime/microVM, non-root, capabilities/limits, cleanup | Kernel/runtime zero-day | Phase 6 | Phase 9 plus residual-risk disclosure |
| T-10 | Build integrity | Malicious dependency/install script | Compromise, exfiltration, nondeterminism | Lockfile-required profile, sandbox, network policy, time/resource limits, provenance | Registry package can remain malicious | Phase 6 | Phases 6 and 9 |
| T-11 | Approved artifact | Patch modified after approval | Unauthorized code committed | Immutable canonical digest, database constraints, re-hash before write | Canonicalization implementation defect | Phase 7 | Phases 7 and 9 |
| T-12 | Base correctness | Base branch moves after verification | Obsolete/conflicting commit | Immutable base capture, pre-write head check, block/reverify/reapprove | Upstream may change immediately after check | Phases 3 and 7 | Phases 7 and 9 |
| T-13 | GitHub repository | Duplicate branch/commit/PR from retry/lost response | Duplicate mutation/confusion | Unique operation record, deterministic branch/run marker, provider reconciliation | Manual external changes may collide | Phase 7 | Phases 7 and 9 |
| T-14 | Repository protections | Attempt to bypass branch protection/target branch | Policy violation | Installation permissions, fixed validated base, do not bypass protections, no auto-merge | App permissions may still be overbroad | Phases 3 and 7 | Phase 9 |
| T-15 | Web boundary | OAuth state/callback, CORS, headers, XSS from output | Session theft or code execution in UI | State/PKCE, strict origins, CSP/security headers, contextual output encoding, no unsafe HTML | Framework/dependency defects | Phases 2–3 and 8 | Phases 8–9 |
| T-16 | Provider/webhooks | Forged webhook or provider response | False state transition | Signature verification, delivery dedupe, schema validation; webhooks optional | Key compromise/replay window | Phase 3 if used | Phases 3 and 9 |
| T-17 | Capacity | Infinite process, fork bomb, giant repo/output | Denial of service/cost | Early profile limits, PID/CPU/memory/disk/time/output caps, concurrency quotas | Distributed low-rate abuse | Phases 4 and 6 | Phases 6 and 9 |
| T-18 | Model budget | Token explosion or retry storm | Cost/latency exhaustion | Context/output/call/repair budgets, retry classes, per-user/run rate limits, telemetry | Provider pricing/behavior changes | Prompts 5.1–5.2: provider bounds, zero SDK/actor retries, centralized orchestration maximum 1..5; actual call budgets remain Phase 5–6 | Phases 5 and 9 |
| T-19 | Logs/events | Credentials or private content in diagnostics | Data breach | Structured allowlisted fields, secret redaction, bounded excerpts, access control, retention | Imperfect secret detection | Phases 2–9 | Phase 9 |
| T-20 | Canonical state | Redis loss, duplicate jobs, stale workers | Lost/corrupt state or repeated side effects | PostgreSQL canonical state, generations/leases/version checks, transactional outbox, idempotency | Database/operator failure; recovery currently needs explicit resume | Prompts 2.2, 4.3, and 5.2; writes remain Phase 7 | Phases 2, 5, 7, 9 |
| T-21 | Cross-run isolation | Workspace/cache collision | Private code leakage or contamination | Unique execution identity/workspace, no shared writable cache by default, cleanup verification | Misconfiguration | Phase 6 | Phase 9 |
| T-22 | Cancellation | Work continues after cancel | Cost or unwanted mutation | Durable flag, generation/version invalidation, checkpoint/job cancellation, runner termination, no writes after gate | External call already in flight | Prompt 5.2 planning cancellation; runner/write controls Phases 6–7 | Phases 5, 6, 7, 9 |

## 11. Resource and abuse limits

Limits are architecture requirements, while numeric defaults require measurement:

- per-user and global active-run concurrency;
- repository file/byte/count and clone duration;
- individual file/context/model input/output size;
- provider calls and semantic repair attempts;
- sandbox CPU, memory, PID, storage/inode, wall-clock and output;
- SSE backlog/connection and event retention;
- API rate limits and GitHub/provider backoff;
- total run duration and terminal cleanup deadline.

Limit breaches produce typed outcomes and cleanup; they do not silently truncate correctness-critical input or report success.

## 12. Logging and observability security

- Structured logs use request/run/stage/attempt IDs and allowlisted metadata.
- Repository names, issue bodies, source, patches, prompts, responses, commands, and output are not general log fields.
- Authorization decisions, approval checks, sandbox policy violations, secret/network attempts, retries, stale-base detection, and GitHub reconciliation are auditable.
- Secret values and authorization headers/cookies are redacted at ingestion and export.
- Operators receive protected diagnostic detail; users receive safe actionable summaries.
- Metrics use labels with bounded cardinality and no private content.

## 13. Security verification map

Prompt 2.1 implements the first narrow controls in this plan: PostgreSQL credentials come only from
typed environment settings and are never returned to clients; request IDs accept only bounded safe
ASCII; validation and dependency failures use safe structured messages; unhandled exception text
and traces are suppressed; and the migration test refuses non-`postgresql+asyncpg` URLs, databases
outside the `issue_to_pr_*_test` name pattern, or destructive downgrade without
`ALLOW_DATABASE_RESET_FOR_TESTS=1`. The normal verification command never mutates a database.
Prompt 2.2 adds typed `REDIS_URL` configuration that is never returned or placed in jobs/events;
bounded secret-free queue schemas; capped Dramatiq retries; strict event schemas and byte limits;
durable logical-job replay/CAS; and outbox recovery that stores only a safe error code. Redis is
loopback-isolated with a non-zero database in the explicit async test and is never broadly flushed.
Redis wakeups contain only event IDs. Logs contain allowlisted run/job/version identifiers and no
payload or connection string.

Prompt 2.3 adds exact-origin, configuration-driven CORS. It allows only `GET`/`POST` and the
browser headers required for JSON, request correlation, and durable SSE replay; credentials and
wildcards remain disabled. The browser bundle contains only the API base URL and optional
controlled local/test fixture UUIDs. It contains no database/Redis/session/GitHub/provider secret.
The fetch-stream parser treats event data as inert validated JSON, rejects unknown/malformed
contracts, renders text through React rather than unsafe HTML, aborts on unmount/run change, and
bounds reconnect. The production diagnostic rejection and lack of unauthenticated product SSE are
preserved.

Prompt 3.1 changes that exact-origin CORS policy to allow credentials solely so the browser can
send the opaque application-session cookie; wildcard origins remain forbidden. It adds
authenticated-encrypted short-lived OAuth transactions, signed cursors, S256 PKCE, fixed callback/web origins, production
configuration guards, SHA-256-only session persistence, encrypted GitHub user/refresh tokens,
locked refresh-token rotation, live installation reconciliation, current user-plus-installation
repository reads, and normalized provider errors without response bodies or sensitive headers.
Controlled tests cover state tampering/expiry, authorization denial, invalid/revoked credentials,
lost installation access, private repository boundaries, paging, rate limits, timeouts, 5xx,
malformed responses, encrypted persistence, and request-ID-preserving safe responses. The real
GitHub authorization, private-repository read, installation removal, and reinstallation smoke
passed on 2026-08-31 without recording credentials.
The approved development command disables raw Uvicorn access logs because GitHub necessarily sends
the one-time code in the callback query; production ingress logging must redact that query too.

Prompt 3.2 tests add authorized issue list/detail, pull-request exclusion, exact server-side
default-branch SHA capture, Origin/idempotency enforcement, immutable persistence, revoked access,
and concurrency-safe replay. The repaired replay consults the user-scoped durable preparation and
active canonical mapping before any creation-only GitHub call; its production HTTP 200 replay
returned the original ID and SHA. Prompt 3.3 tests add disconnected/revoked/API failure states,
duplicate-action protection, dependent-state invalidation, stale page failure suppression, response
binding checks, and inert hostile issue text. The final Phase 3 audit found no GitHub repository
write method or permission and no browser-exposed secret.

Prompt 4.1 tests add hostile/traversal path rejection; ignored, generated, dependency, binary,
symlink, and submodule handling; exact prepared-SHA enforcement; malformed-content continuation;
provider tree/blob schema checks; explicit entry/file/byte/provider/signal limits; partial-result
truthfulness; and deterministic repeatability. The analyzer has no execution primitive, provider
write method, model boundary, database mutation, or public route.

Prompt 4.2 tests add binding mismatch rejection; bounded hostile issue signals; immutable
configuration under prompt-injection-style text; deterministic path/filename/symbol/import/
framework/role evidence; source/test and package proximity; one-hop/cycle bounds; file/byte budgets;
weak-evidence fallback without certainty; partial-index propagation; and duration-independent digest
repeatability. No repository prose is emitted as an explanation or interpreted as policy.

The synthetic trigger and its SSE route remain mounted only when `ENABLE_SYNTHETIC_PIPELINE=1` in
local/test; production settings reject that switch. Prompt 4.3 product run reads and SSE require
the owning application session plus current live GitHub repository authorization. PostgreSQL is
the replay authority; Redis carries only opaque wakeups. Create/retry/cancel state changes require
trusted Origin, creation/cancellation require idempotency keys, and retry/cancel require the
current run version. Worker jobs carry opaque IDs/versions only, use bounded leases, and reject
duplicate or stale completion. Exact-SHA indexing and context selection execute no repository code.

Prompt 5.2 keeps orchestration payloads bounded and secret-free, and binds each planning attempt to
the exact run, generation, attempt, version, job, request ID, and lease owner before any completion
can commit. PostgreSQL stores every retry/failure/cancellation/recovery checkpoint and event;
Redis loss cannot erase it. Duplicate deliveries no-op, unexpired leases cannot be stolen, expired
leases require authorized version-guarded resume, and late workers fail closed after retry,
recovery, or cancellation. Safe metadata excludes raw provider errors, prompt/response bodies,
repository source, connection strings, and credentials. Prompt 5.3 production planning uses only
the documented read-only/proposal tools; deterministic provider/handler fakes remain test-only.

Prompt 5.4 adds an authenticated owner/current-repository-authorized planning projection. It reads
only bounded PostgreSQL checkpoints, typed artifacts, safe audit summaries/telemetry, and validated
durable event payloads. The UI never renders raw prompts, provider objects, repository source from
tool calls, replacement bodies in activity, credentials, or headers. SSE disconnect is presented
as a transport condition while retained canonical state remains authoritative.

| Phase | Required security evidence |
| --- | --- |
| Phase 2 | Auth/session skeleton, authorization test pattern, secret configuration, DB/outbox/queue isolation, safe errors/logging |
| Phase 3 | GitHub App permissions, state/PKCE, installation mapping, revocation/rate-limit/provider-schema tests |
| Phase 4 | **PASS:** malicious filenames/content fixtures, ignore/noise/binary/budget/path validation, exact-SHA boundary, hostile issue/prompt-data separation, bounded explainable retrieval, authenticated run/event access, idempotent creation, lease/version stale-worker rejection, durable replay/reconstruction, cancellation, safe UI rendering, and no execution |
| Phase 5 | **COMPLETE / PASS:** typed provider validation, credential/error/resource bounds, strict payload/event schemas, PostgreSQL checkpoints, duplicate/stale/concurrent delivery, bounded retry/cancellation/recovery, exact-SHA/digest planner binding, strict read-only tools, hallucinated/unsafe path rejection, finite correction/exhaustion, durable safe activity/telemetry, atomic artifact acceptance, authenticated canonical workspace reconstruction, failure-safe UI, and Redis-backed async proof |
| Phase 6 | Sandbox path/symlink, secret absence, network misuse, timeout, process/output/resource, cleanup and malicious script tests |
| Phase 7 | Approval bypass/mismatch/staleness, artifact digest, base drift, authorization recheck, duplicate/lost-response PR tests |
| Phase 8 | XSS/output rendering, CSP/security headers, CSRF/user-action UX and accessibility validation |
| Phase 9 | End-to-end threat cases, dependency/runtime scan, penetration-style abuse suite, residual-risk audit |
| Phase 10 | Production configuration, secret rotation readiness, HTTPS/headers, deployed isolation and release smoke evidence |

## 14. Incident and failure direction

The MVP must be able to disable new runs or GitHub writes independently, revoke/rotate provider credentials, invalidate sessions, stop workers/runners, identify affected run IDs, preserve minimal audit evidence, and clean orphaned sandboxes. Prompt 9.3 documents diagnosis and safe response in [RUNBOOK.md](RUNBOOK.md); deployment-specific disable switches and credential rotation proof remain later operational work.

The Prompt 9.3 diagnostic endpoint reuses session, run ownership and current repository-access
authorization. It is bounded, no-store and omits source, event payloads, prompts, command output,
free-form failure summaries and credentials. Structured operational fields are allowlisted and
redacted. Cross-user reads retain the indistinguishable `RUN_NOT_FOUND` contract.

## 15. Known limitations and residual risks

- Local operator Docker evidence passes through the final post-ingestion-repair 6.4 gate:
  `5 passed, 79 deselected, 1 warning in 165.87s`, with no subsequent relevant code change.
  Production deployment suitability/runsc/Kata evidence remains NOT VERIFIED.
- No sandbox completely eliminates kernel/runtime escape or side-channel risk.
- Dependency installation may require constrained network access; the safe policy must be proven before enabling it.
- Secret scanning/redaction cannot guarantee detection of every secret embedded in repository content.
- LLMs can produce incorrect or persuasive output despite prompt-injection controls; verification and human review remain mandatory.
- GitHub cannot provide a multi-operation transaction for branch, push, and PR; reconciliation reduces but does not remove partial-state complexity.
- Exact numeric limits, retention periods, and security thresholds require later measurement.
- This threat model covers the narrow MVP, not enterprise multi-tenancy, compliance certification, or universal repositories.

## Prompt 6.4 execution-output audit

The audit found and repaired missing secret-pattern redaction in execution ingestion and an
unbounded SSE backlog query. New chunks and verification excerpts are sanitized before durable
storage/projection; legacy REST/timeline/SSE output is re-sanitized. Incomplete/continued lines are
withheld rather than leaking split credentials. Safe command argv is revalidated, the read model
requires owner plus current repository access, and the browser renders inert bounded text only.
Detected token/DSN/header/environment/credential-like text is suppressed; unknown/encoded secrets
cannot universally be detected. Existing rows were not destructively rewritten. No application
credential enters the sandbox, no CORS/cookie/permission change occurred, and no shell/approval/
GitHub write was added. The final Phase 6 security audit passes with no unresolved engineering
defect; the documented residual risks remain. Full audit and completed local runtime gate:
[PHASE_6_AUDIT.md](PHASE_6_AUDIT.md).
