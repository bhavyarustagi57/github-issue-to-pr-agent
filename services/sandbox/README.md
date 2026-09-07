# Sandbox runner control boundary

This directory owns the separately deployable Phase 6 untrusted-execution boundary. The
trusted API and worker must never import its OCI-engine implementation or execute target
repository commands as host subprocesses.

The backend provisions one hardened OCI container per opaque sandbox session from an immutable
image digest. Production requires an explicitly configured gVisor (`runsc`) or Kata runtime. It
uses a read-only root filesystem, no network, no mounts, no capabilities, a non-root target user,
separate bounded tmpfs source/work/control directories, and CPU, memory, PID, output, timeout, and
workspace limits. Repository material enters only as a validated, rebuilt tar stream; GitHub and
application credentials never enter the container. The controller sends source and canonical
identity over bounded stdin to a fixed image-owned bootstrap helper, which writes only to the
source/control tmpfs mounts; bootstrap does not use `docker cp`, a host mount, or a configurable
destination.

Prompt 6.1 exposes lifecycle and fixed probes. Prompt 6.2 adds an authenticated internal control
process for validated proposal application and deterministic npm/pnpm install/build/lint/test
execution. It still exposes no arbitrary shell or free-form argv.

On the dedicated runner host, configure the immutable image/runtime policy and a random
32-character-or-longer `SANDBOX_CONTROL_TOKEN`, then run `npm run sandbox:serve`. It binds only to
`127.0.0.1:8081`; production transport/ingress must remain private and TLS protected. The worker
uses the matching server-only `SANDBOX_CONTROL_URL` and token. Neither enters the browser or target
container.

## Reproducible production image

`Dockerfile` pins the Docker Official Python 3.13.15 and Node 24.20.0 Bookworm Slim images by
immutable index digest and pins the self-contained pnpm 9.15.9 tarball by SHA-256. Build the
linux/amd64 runner from the repository root without supplying a mutable base-image argument:

```text
docker build --platform linux/amd64 --file services/sandbox/Dockerfile --tag registry/name:<release-tag> services/sandbox
```

The build verifies Python, Node, npm, and pnpm before it creates the final non-root target. Scan the
local image, push that exact release tag to the approved registry, resolve the registry-generated
repository digest, and deploy only:

```text
SANDBOX_IMAGE=registry/name@sha256:<64-lowercase-hex-digest>
```

Never configure `SANDBOX_IMAGE` with the release tag. The sandbox host must pre-pull the digest and
production must still set `SANDBOX_ENV=production` with `SANDBOX_OCI_RUNTIME=runsc` or an approved
Kata runtime. Building or publishing the image grants no exception to those runtime checks.

See [`docs/SANDBOX.md`](../../docs/SANDBOX.md) for configuration, build, integration-test, and
security details.
