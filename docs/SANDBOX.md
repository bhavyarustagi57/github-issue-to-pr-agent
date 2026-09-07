# Sandbox Runner and Initial Execution Boundary

**Status:** Prompts 6.1–6.4 PASS / COMPLETE / FROZEN with guarded LOCAL Docker integration

**Phase:** Phase 6 — COMPLETE / AUDITED / FROZEN

## Boundary and backend

`services/sandbox` is the separately deployable control boundary for all target-repository
execution. The API and trusted worker call its authenticated internal HTTP contract; they do not
execute repository commands or import its OCI engine. `SandboxRunner` and `DockerCliEngine` expose
owned lifecycle, fixed probes, validated proposal application, deterministic discovery, exact
discovered-command execution, cleanup, and bounded orphan reaping. There is no arbitrary command
or agent-facing shell method.

The selected backend is a Docker-compatible OCI engine on dedicated execution infrastructure.
Production additionally requires an explicitly configured hardened runtime (`runsc` or a supported
Kata runtime) and an immutable `name@sha256:<digest>` runner image. Local/test may use an immutable
`sha256:<image-id>` for a locally built image. Ordinary `runc`/Docker alone is
not the production isolation claim. A local/test-only ordinary-runtime override is rejected in
production and exists solely to aid explicitly labelled development integration.

If the engine, configured runtime, or pinned image is missing, creation returns normalized
`SANDBOX_UNAVAILABLE`; there is no host-process fallback.

## Exact source and workspace identity

Every `SandboxIdentity` contains one UUID each for sandbox session, AgentRun, repository, and issue
preparation, plus the captured base branch, exact 40-character lowercase base SHA, and SHA-256 of
the source archive. The runner verifies the archive digest before contacting the backend. It never
resolves `HEAD`, the current default branch, or any moving GitHub ref.

Repository material crosses the control boundary as an uncompressed tar stream assembled by
trusted code from the exact prepared snapshot. Before the stream reaches the engine, it is parsed,
bounded, and rebuilt with normalized metadata. Only regular files and directories are accepted;
links, devices, duplicate paths, traversal, absolute paths, Windows drives, UNC/backslash forms,
dangerous encoded separators, oversized files, and oversized archives are rejected.

The controller streams that rebuilt archive and a separate canonical identity document through
bounded stdin to fixed `docker exec --interactive` invocations of the immutable image-owned
`/opt/issue-to-pr/bootstrap.py`. The trusted bootstrap runs as container UID/GID `0:0` only to
populate root-owned `/workspace/source` and `/workspace/control` tmpfs mounts; all capabilities
remain dropped and `no-new-privileges` remains active. It accepts only `source` or `identity`, no
destination path, shell, or repository-controlled argv. It revalidates archive paths/types/limits
and canonical identity, writes only the fixed roots, makes them read-only, and returns a bounded
kind/digest acknowledgement that the controller verifies. Target repository materialization and
all probes continue as non-root UID/GID `65532:65532`.

The immutable source tree, root-owned control identity, writable work tree, and home directory use
separate tmpfs mounts. No host checkout, application source directory, secret file, Docker socket,
or persistent cache is mounted, and daemon-side `docker cp` is not used. One deterministic
container name and label set binds the session to its run/repository/preparation/SHA/source/
workspace digests. A different run cannot reuse it.

## Isolation and minimal environment

The OCI create policy applies:

- configured hardened runtime and immutable image digest, with pulling disabled;
- `network=none`, no published ports, and no host networking;
- read-only root filesystem;
- non-root target UID/GID `65532:65532`;
- all Linux capabilities dropped and `no-new-privileges` enabled;
- no privileged mode, bind mounts, volumes, Docker socket, or server source mount;
- isolated bounded tmpfs source/control/work/home directories;
- explicit environment only: `HOME`, `LANG`, `LC_ALL`, `PATH`, `TMPDIR`, and opaque
  sandbox/run/base-SHA identity.

The sandbox never receives OpenAI/GitHub credentials, database or Redis URLs, session/encryption
keys, cookies, or the inherited API/worker environment. The fixed probe reports environment names,
not values.

## Central resource policy

Defaults are server-side and untrusted repository input cannot raise them:

| Boundary | Default | Enforced by |
| --- | ---: | --- |
| Fixed probe wall clock | 30 seconds | Bounded controller plus forced container removal |
| Cleanup | 10 seconds | Controller and OCI stop/remove timeout |
| Session lifetime | 900 seconds | Managed creation label plus bounded orphan reaper |
| CPU | 1 CPU | OCI quota |
| Memory and swap | 512 MiB | OCI memory/swap limits |
| Processes | 64 | OCI PID limit |
| Combined stdout/stderr | 1 MiB | Incremental bounded capture; breach removes container |
| Writable workspace | 256 MiB | Dedicated tmpfs size |
| Source archive | 128 MiB | Pre-engine validation plus dedicated tmpfs |
| One source file | 8 MiB | Pre-engine validation |
| Source files | 20,000 | Pre-engine validation |
| Network | Disabled | OCI `network=none` |

Configuration is bounded by stricter hard maxima in `SandboxPolicy`. Timeout and output breach call
forced OCI removal before returning. The structured result separately records timeout,
truncation, termination success, exit code, and normalized failure. Cleanup is ownership-checked
and idempotent. Expired managed containers can be enumerated only by the product label and removed
within the configured lifetime policy.

## Failure and observability contract

Safe failures distinguish unavailable backend, startup, timeout, resource limit, invalid
workspace, execution, cleanup, ownership, and configuration errors. Returned messages contain no
engine stderr or secret. Structured lifecycle logs include only run/session IDs, the fixed
`sandbox_foundation` stage, action, and safe outcome; source, output, environment, credentials, and
container-engine diagnostics are not logged.

OCI instances remain transient execution resources. Prompt 6.2 adds PostgreSQL-canonical
`implementation_attempts`, `execution_commands`, and `execution_output_chunks` before sandbox
dispatch. They bind the run, repository, preparation, plan, base SHA, proposal digest, generation,
version, lease and sandbox session. OCI labels and Redis never become canonical AgentRun truth.

## Prompt 6.2 proposal and command policy

The existing Prompt 5.3 full-file proposal is converted to an identity-bound envelope and streamed
to fixed `/opt/issue-to-pr/apply_proposal.py` inside the owned container. The helper prevalidates
all `ADD`, `MODIFY`, and `DELETE` operations before mutation: normalized relative paths, unique
targets, exact base blob SHA for existing files, operation shape, size, regular-file type, and
ancestor/final symlink containment. A failure removes the ephemeral sandbox; a partial workspace
cannot become a valid continuation.

Discovery supports only a root single-package Node JavaScript/TypeScript project and only npm or
pnpm. `packageManager` and committed lockfiles must agree; multiple/conflicting lockfiles,
workspaces, malformed metadata, or a missing lockfile fail closed. Fixed commands are:

- npm install: `npm ci`; pnpm install: `pnpm install --frozen-lockfile`;
- `npm|pnpm run build` and `npm|pnpm run lint` only when those scripts exist;
- `npm test` or `pnpm run test` only when the test script exists.

The script body remains untrusted data and never becomes trusted shell input. Commands carry typed
kind, exact argv, root cwd, and `SAFE_DEFAULT` or `ELEVATED` classification. Install is elevated
and requires `SANDBOX_ALLOW_DEPENDENCY_INSTALL=1`; arbitrary argv/cwd is blocked. The engine uses
`docker exec` argv with `shell=False` as non-root UID/GID 65532. stdout/stderr callbacks represent
bytes read from the real process, are globally sequenced and capped, and feed bounded PostgreSQL
records/outbox events.

Capture emits at most 4,096 globally ordered chunks of at most 1 KiB raw bytes per command, with
the configured combined-byte bound (1 MiB default, 4 MiB hard maximum). Both byte and row bounds
apply before durable append; output events are published only after the PostgreSQL transaction
commits. Redis loss leaves replayable event/outbox rows. Install denial produces an explicit
`SANDBOX_COMMAND_POLICY_DENIED` zero-output outcome with no exit code; it is not retried as a
transport failure. Nonzero installs and scripts have separate normalized outcome codes. Request
bodies and the control-service output queue are bounded as well.

The image must contain and build-time verify Python, Node, npm, and pnpm. Operators control the
immutable image; repository content cannot change the image or policy. Network remains `none`, so
the guarded fixture intentionally has no dependencies and proves the install path without registry
access. Production still requires runsc/Kata; the local runc exception remains local/test only.

## Reproducible image build, publication, and verification

The production Dockerfile has no operator-supplied base-image input. Its final base is Docker
Official Image `python:3.13.15-slim-bookworm` pinned to index digest
`sha256:ed86c82274b3c69b52fb5820f358f0bd7df0b603332063cb5c6e32bd220c3e6e`. Node 24.20.0 and npm are
copied from the separately pinned Docker Official Node image at
`sha256:ba849c60be29959425b8734d57b8b4b7d56f98edd9504c9af091d5281095a71e`. The self-contained pnpm
9.15.9 tarball is version-pinned and verified against SHA-256
`cf86a7ad764406395d4286a6d09d730711720acc6d93e9dce9ac7ac4dc4a28a7` before installation with
package scripts disabled.

Build one linux/amd64 image from the repository root:

```text
docker build --platform linux/amd64 --file services/sandbox/Dockerfile --tag registry/name:<release-tag> services/sandbox
```

Record the four version checks emitted by the build, scan the local image, push that exact release
tag to the approved registry, and resolve the registry-generated repository digest. Production
configuration must use the immutable result, never the tag:

```text
SANDBOX_IMAGE=registry/name@sha256:<64-lowercase-hex-digest>
```

The image contains no application dependency installation, credentials, or inherited build
secrets. Publication does not change the runtime trust boundary: pre-pull the exact digest onto the
dedicated host, set `SANDBOX_ENV=production`, and use configured `runsc` or an approved Kata
runtime. The engine continues to use `--pull never` for sandbox creation.

For a local build, replace only the image tag in the build command with an operator-controlled
local tag. Resolve it to its immutable `sha256:<image-id>`, configure an installed runtime, then set
the documented `SANDBOX_*` variables without placing credentials in commands and run:

```powershell
npm run sandbox:test
$env:ALLOW_SANDBOX_INTEGRATION_TESTS='1'
npm run verify:sandbox
```

For an explicitly acknowledged **local-only** runc gate after rebuilding the image, use:

```powershell
docker build --platform linux/amd64 --file services/sandbox/Dockerfile --tag issue-to-pr-sandbox:local services/sandbox
$env:SANDBOX_IMAGE=(docker image inspect issue-to-pr-sandbox:local --format '{{.Id}}').Trim()
$env:SANDBOX_ENV='local'
$env:SANDBOX_OCI_RUNTIME='runc'
$env:SANDBOX_ALLOW_UNHARDENED_LOCAL_RUNTIME='1'
$env:ALLOW_SANDBOX_INTEGRATION_TESTS='1'
npm run verify:sandbox
```

This gate now contains five tests; the two Prompt 6.1 tests remain and the third covers initial
proposal/Node execution. Prompt 6.3 adds real repairable and bounded-unfixable scenarios with a
scripted test provider. The operator completed the required rebuild for `workspace_read.py` and
all five tests passed; pre-6.3 runner images do not satisfy this contract. The direct guarded test
authorizes its dependency-free install. Product worker execution defaults to install-denied and requires
`SANDBOX_ALLOW_DEPENDENCY_INSTALL=1`. Do not interpret local runc results as production runtime
verification. No runtime or package manager is dynamically downloaded from repository requests.

Normal `npm run verify` runs deterministic unit/policy/security tests but intentionally does not
start untrusted workloads. `verify:sandbox` is separately guarded and exercises real lifecycle,
exact identity, writable isolation, environment-secret absence, network denial, normalized
failure, timeout descendant termination, proposal application, npm discovery/install/build/lint/
test output, and repeated cleanup.

On 2026-09-03 Docker Desktop 29.7.2 was proven healthy on the operator host. Guarded local-only
`runc` runs first exposed the repaired lowercase missing-object classifier and then advanced to a
second real portability failure: daemon-side `docker cp` could not populate tmpfs paths while the
container rootfs remained read-only. Bootstrap now uses the fixed bounded stdin helper described
above without weakening `--read-only`. Deterministic verification passes `46 passed, 2 deselected`.
After rebuilding the corrected immutable local image, the operator reran the guarded suite with
`SANDBOX_ENV=local`, explicit `runc` opt-in, and the required acknowledgement; it passed `2 passed`.
This is local integration evidence only. Ordinary `runc` is not a production hardening claim;
production deployment still requires a pinned image plus configured `runsc` or Kata runtime.
That deployment requirement is not a Prompt 6.1 blocker. Prompt 6.1 is COMPLETE / FROZEN.

## Prompt 6.2 closure evidence

The operator reports `npm run verify:sandbox` passed with `3 passed, 71 deselected,
1 PytestCacheWarning` against the rebuilt immutable Python + Node + npm + pnpm image. The warning
was a local OneDrive pytest cache write permission warning only and did not affect execution or
test results. Configuration was `SANDBOX_ENV=local`, `SANDBOX_OCI_RUNTIME=runc`,
`SANDBOX_ALLOW_UNHARDENED_LOCAL_RUNTIME=1`, and `ALLOW_SANDBOX_INTEGRATION_TESTS=1`.

Already completed gates are retained: focused tests PASS (`51 passed`), deterministic sandbox
PASS (`71 passed, 3 guarded deselected`), `npm run verify` PASS, database PASS, and async PASS.
The operator run completes the previously blocked local gate; Prompt 6.2 is COMPLETE / FROZEN.
These are LOCAL runtime results only. Production immutable-image + runsc/Kata verification is
still required and unverified, but is not a Prompt 6.2 blocker. At that historical closure Phase 6
was IN PROGRESS and Prompt 6.3 was not started; that documentation-only closure reran no broad gates.
The subsequent Prompt 6.3 closure below resolves its prior Codex Docker blocker.

## Prompt 6.3 closure evidence

Operator-side `npm run verify:sandbox` is **PASS — `5 passed, 79 deselected, 1 warning in
137.85s (0:02:17)`** after rebuilding `issue-to-pr-sandbox:prompt63`. The immutable runner ID was
`sha256:ca7ce48162caa34b302fcd2e46f089dfaa1e216db82aeba48755622f53ced79e`. The existing local
base tag `issue-to-pr-sandbox-toolchain:prompt62` resolved to
`sha256:eec6077f129d17e14245fe8520aec43725adc0dfc761fc4906114b9979bf022a`.

The gate covered the three frozen lifecycle/timeout/execution regressions plus real repairable
fail→diagnose→repair→retest→full pass and ineffective-repair→strict-bound→stop scenarios. The
single OneDrive `.pytest_cache` write-permission warning was incidental and did not affect results.
The four local opt-in variables are shown above. Local real-Docker/runc evidence is PASS;
production hardened runtime evidence is NOT VERIFIED and still requires immutable-image +
runsc/supported Kata. Live OpenAI E2E remains BLOCKED by `PROVIDER_RATE_LIMITED` / API billing;
these scenarios use a TEST PROVIDER.

An earlier raw local image ID supplied as `FROM sha256:<local-image-id>` was interpreted by
BuildKit as a repository pull reference and failed authorization. The existing local toolchain
tag worked as `BASE_IMAGE` and resolved to the expected digest. This is an operator/documentation
nuance, not an engineering defect; see [VERIFICATION.md](VERIFICATION.md) for full evidence.
Prompt 6.3 is COMPLETE / FROZEN. That documentation-only closure left Prompt 6.4 ready/not started;
the current authorized implementation and required post-repair gate supersede that handoff below.

## Scope boundary

Prompt 6.2's frozen initial proposal and command policy remain intact. Prompt 6.3 adds bounded
verification, structured diagnosis, accepted-repair reconstruction and fixed current-source reads.
Prompt 6.4 now adds a read-only execution-history view and server-side output ingestion/replay
repairs; it changes no runner/image file or isolation policy. Its required post-repair guarded
Docker regression now passes **5 passed, 79 deselected, 1 warning in 165.87s**. The operator used
immutable image `sha256:ca7ce48162caa34b302fcd2e46f089dfaa1e216db82aeba48755622f53ced79e`
and the documented explicit local runc exception. No relevant code changed after that run.
The earlier transient `SANDBOX_UNAVAILABLE` is RESOLVED, not another engineering defect; the
OneDrive pytest cache warning did not affect correctness. Production runsc/Kata remains NOT VERIFIED.
See [PHASE_6_AUDIT.md](PHASE_6_AUDIT.md). No generic shell, free-form
command, final review artifact, GitHub write or permission expansion existed in this frozen Phase 6
slice. Phase 7's later deterministic checks pass without changing the sandbox, while its live
GitHub exit gate remains blocked; see [PHASE_7_AUDIT.md](PHASE_7_AUDIT.md).
