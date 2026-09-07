import { spawn, spawnSync } from "node:child_process";
import path from "node:path";

import { buildApiArguments } from "./api-command.mjs";
import { buildWorkerArguments } from "./worker-command.mjs";

const root = process.cwd();
const environment = {
  ...process.env,
  UV_CACHE_DIR: path.join(root, ".cache", "uv"),
  UV_MANAGED_PYTHON: "1",
  UV_PYTHON_INSTALL_DIR: path.join(root, ".cache", "uv-python"),
  PYTHONPATH: [
    path.join(root, "apps", "api"),
    path.join(root, "apps", "worker", "src"),
    process.env.PYTHONPATH,
  ]
    .filter(Boolean)
    .join(path.delimiter),
};

const commands = {
  test: [
    "run", "--directory", "apps/api", "pytest", "-m",
    "not database and not async_infrastructure",
  ],
  "worker-test": ["run", "--directory", "apps/api", "pytest", "../worker/tests"],
  "test-async": ["run", "--directory", "apps/api", "pytest", "-m", "async_infrastructure"],
  "test-db": ["run", "--directory", "apps/api", "pytest", "-m", "database"],
  lint: [
    "run", "--directory", "apps/api", "ruff", "check",
    "app", "tests", "migrations", "../worker/src", "../worker/tests",
    "../../services/sandbox/src", "../../services/sandbox/tests", "../../services/sandbox/image",
  ],
  format: [
    "run", "--directory", "apps/api", "ruff", "format",
    "app", "tests", "migrations", "../worker/src", "../worker/tests",
    "../../services/sandbox/src", "../../services/sandbox/tests", "../../services/sandbox/image",
  ],
  "format-check": [
    "run", "--directory", "apps/api", "ruff", "format", "--check",
    "app", "tests", "migrations", "../worker/src", "../worker/tests",
    "../../services/sandbox/src", "../../services/sandbox/tests", "../../services/sandbox/image",
  ],
  typecheck: [
    "run", "--directory", "apps/api", "mypy",
    "app", "tests", "../worker/src", "../worker/tests", "../../services/sandbox/src",
    "../../services/sandbox/tests",
  ],
  "db-upgrade": ["run", "--directory", "apps/api", "alembic", "upgrade", "head"],
  "db-downgrade": ["run", "--directory", "apps/api", "alembic", "downgrade", "base"],
  "db-current": ["run", "--directory", "apps/api", "alembic", "current"],
};

function run(args) {
  const result = spawnSync("uv", args, {
    cwd: root,
    encoding: "utf8",
    env: environment,
    stdio: "inherit",
  });

  if (result.error) {
    console.error(`Unable to start uv: ${result.error.message}`);
    process.exit(1);
  }

  if (result.status !== 0) {
    process.exit(result.status ?? 1);
  }
}

function runApiServer({ reload }) {
  const child = spawn(
    "uv",
    buildApiArguments({ reload }),
    {
      cwd: root,
      env: environment,
      stdio: "inherit",
    },
  );

  return new Promise((resolve) => {
    const interrupt = () => child.kill("SIGINT");
    const terminate = () => child.kill("SIGTERM");
    process.once("SIGINT", interrupt);
    process.once("SIGTERM", terminate);
    child.once("exit", (code, signal) => {
      process.removeListener("SIGINT", interrupt);
      process.removeListener("SIGTERM", terminate);
      resolve(code ?? (signal ? 1 : 0));
    });
  });
}

function runWorker() {
  const child = spawn(
    "uv",
    buildWorkerArguments(),
    { cwd: root, env: environment, stdio: "inherit" },
  );
  return new Promise((resolve) => {
    const stop = () => child.kill("SIGINT");
    process.once("SIGINT", stop);
    process.once("SIGTERM", stop);
    child.once("exit", (code, signal) => {
      process.removeListener("SIGINT", stop);
      process.removeListener("SIGTERM", stop);
      resolve(code ?? (signal ? 1 : 0));
    });
  });
}

const requested = process.argv[2];

if (requested === "sync") {
  run(["python", "install", "3.13", "--no-registry"]);
  run(["sync", "--directory", "apps/api", "--frozen"]);
} else if (requested === "lock") {
  run(["lock", "--directory", "apps/api"]);
} else if (requested === "dev") {
  process.exitCode = await runApiServer({ reload: true });
} else if (requested === "start") {
  process.exitCode = await runApiServer({ reload: false });
} else if (requested === "worker-dev") {
  process.exitCode = await runWorker();
} else if (requested in commands) {
  run(commands[requested]);
} else {
  console.error(`Unknown API command: ${requested ?? "<missing>"}`);
  process.exit(2);
}
