# The two Docker Official Images are pinned by immutable multi-platform index digest. Production
# builds target linux/amd64, so each index deterministically resolves to its amd64 manifest.
FROM docker.io/library/node:24.20.0-bookworm-slim@sha256:ba849c60be29959425b8734d57b8b4b7d56f98edd9504c9af091d5281095a71e AS node_toolchain
FROM docker.io/library/python:3.13.15-slim-bookworm@sha256:ed86c82274b3c69b52fb5820f358f0bd7df0b603332063cb5c6e32bd220c3e6e

LABEL org.opencontainers.image.base.name="docker.io/library/python:3.13.15-slim-bookworm" \
      org.opencontainers.image.base.digest="sha256:ed86c82274b3c69b52fb5820f358f0bd7df0b603332063cb5c6e32bd220c3e6e" \
      io.issue-to-pr.node.source="docker.io/library/node:24.20.0-bookworm-slim@sha256:ba849c60be29959425b8734d57b8b4b7d56f98edd9504c9af091d5281095a71e" \
      io.issue-to-pr.pnpm.version="9.15.9"

COPY --from=node_toolchain /usr/local/bin/node /usr/local/bin/node
COPY --from=node_toolchain /usr/local/lib/node_modules/ /usr/local/lib/node_modules/
# Preserve the small Node runtime library set selected by the official Bookworm Slim image while
# keeping the Python image as the final base. Both stages share the same pinned Debian release.
COPY --from=node_toolchain /usr/lib/x86_64-linux-gnu/libatomic.so.1* /usr/lib/x86_64-linux-gnu/
COPY --from=node_toolchain /usr/lib/x86_64-linux-gnu/libstdc++.so.6* /usr/lib/x86_64-linux-gnu/
COPY --from=node_toolchain /lib/x86_64-linux-gnu/libgcc_s.so.1 /lib/x86_64-linux-gnu/libgcc_s.so.1

# pnpm's published package is self-contained. The remote artifact is fixed by version and digest;
# scripts are disabled while installing it into this operator-owned image.
ADD --checksum=sha256:cf86a7ad764406395d4286a6d09d730711720acc6d93e9dce9ac7ac4dc4a28a7 \
    https://registry.npmjs.org/pnpm/-/pnpm-9.15.9.tgz /tmp/pnpm.tgz

RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx \
    && npm install --global --ignore-scripts /tmp/pnpm.tgz \
    && rm -f /tmp/pnpm.tgz

RUN python --version && node --version && npm --version && pnpm --version \
    && groupadd --gid 65532 sandbox \
    && useradd --uid 65532 --gid 65532 --no-create-home --home-dir /workspace/home sandbox \
    && mkdir -p /opt/issue-to-pr /workspace/source /workspace/control /workspace/work /workspace/home \
    && chmod 0555 /workspace/source /workspace/control \
    && chown 65532:65532 /workspace/work /workspace/home \
    && chmod 0700 /workspace/work /workspace/home

COPY image/idle.py image/materialize.py image/probe.py image/discover.py image/apply_proposal.py image/workspace_read.py /opt/issue-to-pr/
COPY src/issue_pr_sandbox/image_bootstrap.py /opt/issue-to-pr/bootstrap.py

RUN chmod 0555 /opt/issue-to-pr/*.py

USER 65532:65532
WORKDIR /workspace/work
ENTRYPOINT ["python", "/opt/issue-to-pr/idle.py"]
