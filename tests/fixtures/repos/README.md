# Repository fixture ownership

This directory will contain purpose-built, non-secret Git repository fixtures for repository
intelligence, sandbox, repair-loop, and end-to-end verification in their assigned phases. Phase 1
does not include fabricated product data or simulated runs.

`execution-node-npm` is the Prompt 6.2 single-package, dependency-free npm fixture. Its committed
lockfile permits a real `npm ci` with sandbox networking disabled, and its build, lint, and test
scripts produce deterministic output without downloading dependencies.
