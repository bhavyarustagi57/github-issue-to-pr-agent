# GitHub Integration

**Status:** Phase 3 COMPLETE / PASS / FROZEN; Prompt 4.1 exact-SHA read extension passed

**Prompt 7.2:** Approved publication is implemented; current gates and boundaries are in
[PUBLICATION.md](PUBLICATION.md). Application-side publication requires Contents: write and
Pull requests: write; Metadata and Issues remain read. External App/installation activation and
the designated scratch-repository real-PR gate passed on 2026-09-06; see PHASE_7_AUDIT.md.
Prompt 9.1 made no external configuration or GitHub mutation. The permissions/history below describe the
frozen read slices; their authorization and encrypted user-credential mechanisms are reused.

**Post-Phase-5 regression repair:** 2026-09-03 — the browser now starts OAuth through top-level
`GET /api/v1/github/connect`; state, PKCE, cookie, callback, and session security are unchanged.

**Implemented scope:** GitHub user authorization, application session, installation/account
mapping, authorized repository listing, issue reads, immutable issue preparation, the typed
browser selection/preparation vertical slice, and bounded read-only exact commit/tree/blob access

## Authentication and authorization model

The product uses one GitHub App for two distinct purposes:

- GitHub App **user authorization** establishes the canonical application user and supplies a
  user access token whose authority is the intersection of the GitHub App permissions and the
  current user permissions.
- GitHub App **installations** define which accounts and repositories the App may access. Prompt
  3.1 lists repositories through the GitHub endpoint scoped to both the current user access token
  and one installation. It does not infer access from a cached repository ID.

The App permissions exercised through Phase 4 and retained through Prompt 7.1 are repository `Metadata: read`, `Issues: read`,
and `Contents: read`. `Issues: read` authorizes issue list/detail calls. `Contents: read` authorizes
resolving the exact prepared commit and reading its tree/blob snapshot for deterministic indexing.
Those read slices requested or exercised no branch, commit, pull-request or contents write.
Prompt 7.2's explicit approved workflow and minimum write requirements are documented above.
After changing an existing GitHub App's permissions, its installation owner must approve the new
read permissions (reinstalling when GitHub requires it) and complete a fresh user authorization if
the prior grant no longer covers them.

## Callback flow

1. The browser performs a top-level navigation to `GET /api/v1/github/connect`.
2. The API generates random state and PKCE verifier values, sets them only inside an
   authenticated-encrypted, purpose-bound, expiring, `HttpOnly`, `SameSite=Lax` transaction
   cookie scoped to the callback, and immediately redirects to GitHub with the client ID, exact
   redirect URI, state, and S256 PKCE challenge. The cookie is therefore accepted on a navigation
   response rather than a cross-origin fetch response. The existing POST JSON form remains a
   compatibility API but is not used by the browser OAuth flow.
3. GitHub redirects to the fixed `GITHUB_CALLBACK_URL`.
4. `GET /api/v1/github/callback` requires the transaction cookie, decrypts and authenticates it,
   validates its lifetime/purpose and constant-time state match, and rejects
   missing/malformed/denied flows.
5. The API sends the authorization code, PKCE verifier, client ID, and client secret to GitHub in
   the token request body. Provider credentials are never placed in the URL.
6. The API reads `/user` and every bounded page of `/user/installations`. Provider numeric IDs,
   not login strings or browser-submitted installation IDs, drive the database upserts.
7. One PostgreSQL transaction upserts the canonical user, encrypted user credential, installations,
   user-installation access, and a hashed opaque application session.
8. The callback sets only an opaque application session in an `HttpOnly`, `SameSite=Lax` cookie and
   redirects to the fixed `WEB_ORIGIN`. Production cookies are also `Secure`.

Denied authorization redirects with `github_status=denied` only after state validation. Invalid or
expired state returns `OAUTH_STATE_INVALID` and creates no identity, mapping, or session.

## Durable mapping and token boundaries

Revision `20260830_0003` adds:

- `github_installations`: provider installation/account, permission snapshot, selection mode, and
  active/suspended/revoked state;
- `user_installation_access`: current server-enforced user-to-installation relation;
- `github_user_credentials`: Fernet-encrypted access/refresh tokens plus expiry/revocation times;
- `user_sessions`: SHA-256 hash of the opaque session token, expiry, last-seen, and revocation;
- nullable `repositories.installation_id`: existing Phase 2 diagnostic rows remain migration-safe,
  while every repository returned by the Prompt 3.1 product API has an installation association.

Revision `20260831_0004` appends immutable `issue_preparations`. Each row binds the authenticated
user and internal authorized repository to normalized issue identity/content, provider timestamps,
the live default-branch name, and the exact 40-character lowercase commit SHA captured at that
moment. It stores only a SHA-256 idempotency-key hash and request fingerprint, never the raw key.
User and repository foreign keys are restrictive; database checks constrain issue number/state,
version, and SHA shape. A repeated key with the same logical request returns the original row;
reuse for another repository or issue fails with `IDEMPOTENCY_KEY_REUSED`.

Raw session tokens are not stored. GitHub user tokens are encrypted with the independent
`GITHUB_TOKEN_ENCRYPTION_KEY`; the application/session signing secret is not reused for token
encryption. Expiring GitHub user tokens are refreshed under a locked credential row, and GitHub's
rotated access/refresh pair replaces the prior ciphertext atomically. Invalid or expired
credentials are marked revoked and active installation mappings are revoked.

The browser never receives a GitHub access token, refresh token, client secret, encryption key, or
installation token. These values are also excluded from query parameters, responses, SSE, Redis,
and repository execution.

## Authorized repository listing

`GET /api/v1/repositories?limit=30&cursor=...` requires a valid application session. For every
request the service:

1. resolves the session hash to an active canonical user;
2. refreshes the encrypted GitHub user token when required;
3. calls GitHub's live user-installation endpoint and updates/revokes mappings;
4. validates any signed cursor against the authenticated internal user and the current active
   installation set;
5. calls `/user/installations/{installation_id}/repositories`, which returns only repositories at
   the current user/App-installation permission intersection;
6. validates and normalizes the provider response, then upserts authorized metadata in PostgreSQL;
7. returns internal repository/installation UUIDs, owner/name, privacy/archive state, default
   branch, current permissions, last-sync time, a signed next cursor, and safe rate-limit metadata.

The page limit is 1–100 by default and may be lowered by configuration. Installation discovery is
bounded to `GITHUB_MAX_PAGES`, 100 installations per provider page. Repository cursors are signed,
expire after 15 minutes, bind to the authenticated user, and remain navigation state rather than
authorization. A cursor or repository identifier never proves access.

## Issue reads and immutable preparation

The Prompt 3.2 routes are:

- `GET /api/v1/repositories/{repository_id}/issues?limit=30&cursor=...` for bounded open-issue
  pages;
- `GET /api/v1/repositories/{repository_id}/issues/{issue_number}` for one live selectable issue;
- `POST /api/v1/repositories/{repository_id}/issues/{issue_number}/preparations` for the durable
  issue/default-branch/SHA binding.

Before every operation, the service authenticates the opaque application session, refreshes the
server-side user credential when required, reconciles live installations, joins the internal
repository through the active user-installation mapping, re-fetches the named repository, and
requires the provider repository ID to match the canonical stored ID. Browser-supplied UUIDs,
issue numbers, owner/name strings, installation IDs, or provider IDs never establish authority.

Issue list cursors are signed, expire after 15 minutes, and bind the authenticated user,
repository, and provider page. GitHub's issues endpoint also returns pull requests, so entries with
a provider `pull_request` marker are excluded from list results and rejected by the detail and
preparation paths. Only open issues may be prepared.

Preparation re-reads the selected issue and the repository default branch, resolves that ref to a
typed full commit SHA, and writes one immutable pre-run record. The request body cannot supply a
SHA or provider authority identifier. The state-changing route requires a bounded
`Idempotency-Key` and an exact `Origin` equal to `WEB_ORIGIN`; credentialed CORS permits that custom
header only for the configured origin. Preparation neither creates an `AgentRun` nor clones or
executes repository content. A later bounded run-creation prompt may consume the captured record.

An exact idempotency replay is resolved before the creation path's GitHub refresh work. The API
first authenticates the application session, scopes the key lookup to that internal user, compares
the stored request fingerprint plus repository/issue binding, and requires the repository's
canonical installation and user-access mapping to remain active. It then returns the immutable
stored result with HTTP 200. It performs no issue/ref read and cannot create or mutate a row.
Different request content still returns `IDEMPOTENCY_KEY_REUSED`; a missing/revoked canonical
mapping still returns `REPOSITORY_NOT_AUTHORIZED`. Requests with no stored result continue through
the full live GitHub authorization, issue, and default-branch commit path. Concurrent first
requests remain serialized by the unique `(user_id, idempotency_key_hash)` constraint and conflict
reconciliation.

## Browser repository and issue flow

Prompt 3.3 consumes only the implemented APIs above. Every request includes the opaque application
session cookie through the centralized client; the browser never receives a GitHub token or treats
an internal ID as authorization. Typed response contracts cover session, repository and issue
pages, canonical issue detail, rate-limit metadata, and immutable preparation.

The workspace loads canonical issue detail after list selection and displays the body as inert React
text, never raw provider HTML. Preparation generates a cryptographically random client idempotency
key for the selected repository/issue and sends it only as `Idempotency-Key`; it sends no request
body and cannot supply a branch, SHA, installation, or provider authority identifier. An immediate
in-flight guard suppresses duplicate clicks, while the database-backed API remains authoritative.
Ambiguous retry within the selection reuses the same client key.

Changing repository or issue clears every dependent detail and preparation projection. Abort
controllers plus selection-version checks prevent late success or failure from an older page,
detail, or preparation request from becoming current UI state. Authentication, authorization,
installation, permission, repository, issue, conflict, rate-limit, network, and server failures are
shown as failures; credential/revocation classes clear stale source data and guide reconnection.
Success displays the canonical repository, issue, base branch, abbreviated returned SHA, and
preparation ID. Prompt 4.3 can then create an authenticated analysis run from only that preparation
ID. The API revalidates current repository access, the worker reads only the captured SHA, and the
browser never supplies or changes source coordinates.

## Provider failures

The GitHub client centralizes versioned headers, bearer authentication, a bounded request timeout,
typed response validation, paging, rate metadata, and safe errors. It does not contain an automatic
retry loop. Stable application outcomes include:

| Condition | Application outcome |
| --- | --- |
| Missing/expired app session | `AUTHENTICATION_REQUIRED` / `SESSION_EXPIRED` (401) |
| Invalid/revoked GitHub credential | `GITHUB_AUTHORIZATION_REVOKED` (401); mapping revoked |
| Lost/suspended installation | `INSTALLATION_ACCESS_REVOKED` (403); mapping revoked |
| Invalid/expired signed cursor | `INVALID_CURSOR` (400) |
| Unknown/inaccessible repository | `REPOSITORY_NOT_AUTHORIZED` (404) |
| Unknown/inaccessible issue or pull request | `ISSUE_NOT_FOUND` (404) |
| Closed issue preparation | `ISSUE_NOT_OPEN` (409) |
| Missing default-branch ref | `BASE_REF_NOT_FOUND` (409) |
| Required repository read permission lost | `GITHUB_PERMISSION_LOST` (403) |
| Idempotency key reused for another request | `IDEMPOTENCY_KEY_REUSED` (409) |
| GitHub rate limit | `GITHUB_RATE_LIMITED` (429), safe `Retry-After` when supplied |
| Network timeout | `GITHUB_TIMEOUT` (504), retryable |
| GitHub 5xx/network failure | `GITHUB_UNAVAILABLE` (503), retryable |
| Malformed/unexpected response | `GITHUB_RESPONSE_INVALID` (502) |

Raw response bodies, authorization headers, tokens, provider errors, and stack traces are not
returned. Request IDs remain present through the existing error envelope.

GitHub necessarily delivers the one-time authorization code in the callback query. The approved
`npm run api:dev` command disables Uvicorn raw access logs so that code is not written to local
logs. Production ingress/API access logging must likewise drop or redact the callback query string;
structured application logs never record request URLs or query values.

## Required configuration

All values below are server-only except `WEB_ORIGIN`, which names the allowed browser origin.

| Variable | Requirement |
| --- | --- |
| `DATABASE_URL` | `postgresql+asyncpg` canonical store |
| `WEB_ORIGIN` | Exact browser origin and fixed callback redirect destination |
| `API_ORIGIN` | Exact public API origin; recorded for deployment consistency |
| `APP_SESSION_SECRET` | Independent random signing secret, at least 32 characters |
| `SESSION_LIFETIME_SECONDS` | Opaque application-session lifetime; default 86400 |
| `GITHUB_CLIENT_ID` | GitHub App client ID |
| `GITHUB_CLIENT_SECRET` | GitHub App client secret |
| `GITHUB_TOKEN_ENCRYPTION_KEY` | URL-safe base64 Fernet key, independent of session secret |
| `GITHUB_CALLBACK_URL` | Exact registered callback, normally `/api/v1/github/callback` |
| `GITHUB_TIMEOUT_SECONDS` | Per-request timeout; default 10, maximum 30 |
| `GITHUB_MAX_PAGES` | Bound for full installation discovery; default 10 |
| `GITHUB_REPOSITORY_PAGE_SIZE_MAX` | API/provider page maximum; default 100 |

Production settings reject incomplete GitHub/session configuration and non-canonical GitHub hosts.
Web and API deployment origins must be same-site so `SameSite=Lax` protects the session while
allowing credentialed browser API calls; the local example consistently uses `localhost` on both
ports.
`GITHUB_APP_ID` and `GITHUB_APP_PRIVATE_KEY` remain inactive placeholders for later short-lived
installation-token operations; Phase 3 does not need or load them.

## Verification and intentionally deferred work

Automated tests use schema-faithful controlled fakes only at the GitHub network boundary. They
verify state/PKCE, callback/session cookies, real identity-key mapping behavior, encrypted token
storage, live installation intersection, private repository normalization, signed pagination,
revocation, rate limit, timeout, provider 5xx/401/403/404, malformed response, migration
upgrade/downgrade/re-upgrade, and secret absence from responses.

The real-provider smoke completed on 2026-08-31:

- GitHub App OAuth authorization completed successfully.
- `GET /api/v1/session` reported an authenticated, GitHub-connected user with one installation.
- `GET /api/v1/repositories` returned the authorized private repository `github-agent-test`, its
  `main` default branch, and real GitHub rate-limit metadata.
- After the App installation was removed, a new repository fetch returned no items; the service
  did not present cached repository metadata as current authorization.
- After reinstalling the App for `github-agent-test` and completing a fresh OAuth flow, the private
  repository was authorized and returned again.

Together with the automated pagination, invalid/revoked-credential, provider-failure, migration,
and regression coverage, this evidence closes the Prompt 3.1 gate. Local provider configuration
remains ignored and server-only; no credential, OAuth URL, token, secret, or sensitive value is
recorded here.

Prompt 3.2 automated verification covers typed issue/commit schemas, issue pagination, pull-request
exclusion, detail/missing paths, current authorization checks, revocation and permission loss,
provider rate/timeout/failure normalization, immutable SHA capture, database constraints,
idempotent replay after a simulated branch advance, key misuse, and browser-ID bypass attempts.
The ignored live `.env` is disabled for deterministic tests rather than weakening missing-setting
assertions.

The first live Prompt 3.2 preparation on 2026-08-31 returned HTTP 201 for real issue #1 in
`github-agent-test` (internal repository ID `595dad0b-7491-409e-9207-389177cb9c31`), creating
preparation `7f412225-4721-4979-8f9b-040933c03736` for issue #1 and binding `main` to commit
`6a0b0404f3fa7028c047eeca6fea76271b694ff9`. Its exact replay exposed a defect: the service entered
the full live installation/repository authorization refresh before consulting the durable key, so
a blocked refresh prevented the existing result from being returned. After the scoped repair and
passing concurrent regression checks, the mandatory live replay with the same authenticated user,
repository, issue, and idempotency key returned HTTP 200 with the exact same preparation ID,
repository ID, issue binding, branch, and immutable SHA. This closes the Prompt 3.2 real-provider
gate without recording any cookie, token, OAuth URL, credential, or secret.

Prompt 3.3 adds eleven focused workspace tests for connection and repository states, canonical
issue selection/detail, preparation metadata, duplicate-click behavior, dependent-state
invalidation, stale pagination failure suppression, authorization/API failures, and inert hostile
issue text. Five focused API-client assertions cover credentialed requests and ensure preparation
sends the idempotency header without a body or SHA. The final root suite passes with 22 frontend
tests, 61 backend tests plus two integration deselections, and one worker test. The guarded real
PostgreSQL and real PostgreSQL/Redis async gates each pass (`1 passed, 62 deselected`). In-app
browser checks cover semantic structure, clean console, API failure recovery, and desktop/mobile
overflow. These deterministic UI checks build on the completed live Prompt 3.1 and 3.2 provider
proof; no additional provider mutation was performed.

Prompt 4.1 extends the typed GitHub HTTP boundary with read-only exact commit, recursive tree, and
blob responses. The repository source starts from the server-authorized preparation, verifies that
the resolved commit equals its 40-character base SHA, follows the commit's tree SHA, validates
entry/blob identity and size/encoding, and counts every provider read against an explicit limit.
Recursive tree truncation and local indexing limits produce an honest partial artifact rather than
inventing completeness. Focused repository-index/client tests pass (`30 passed`), and the normal
root gate passes with backend `80 passed, 2 deselected`. No live provider call was required because
the established permission is unchanged and the new deterministic provider boundary is covered by
schema-faithful fakes. No credential or source content is persisted by the index artifact.

Prompt 4.2 performs no GitHub request and receives no credential. It consumes only canonical
prepared issue identity and the exact-SHA index artifact already produced behind the existing
authorization boundary; retrieval cannot expand GitHub authority or mutate provider state.

Intentionally deferred: install/setup UI, installation webhooks, disconnect/revoke endpoint, run
creation, index/context persistence and invocation, analysis UI, installation-token minting, every
GitHub write, and all model/agent/sandbox/approval behavior.
