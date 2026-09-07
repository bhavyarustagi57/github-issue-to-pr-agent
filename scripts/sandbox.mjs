import { spawnSync } from "node:child_process";
import path from "node:path";

const root = process.cwd();
const environment = {
  ...process.env,
  UV_CACHE_DIR: path.join(root, ".cache", "uv"),
  UV_MANAGED_PYTHON: "1",
  UV_PYTHON_INSTALL_DIR: path.join(root, ".cache", "uv-python"),
  PYTHONPATH: [
    path.join(root, "services", "sandbox", "src"),
    path.join(root, "apps", "api"),
    process.env.PYTHONPATH,
  ]
    .filter(Boolean)
    .join(path.delimiter),
};

const requested = process.argv[2];
if (requested === "serve") {
  const result = spawnSync(
    "uv",
    [
      "run",
      "--directory",
      "apps/api",
      "python",
      "-m",
      "issue_pr_sandbox.control_service",
    ],
    { cwd: root, encoding: "utf8", env: environment, stdio: "inherit" },
  );
  if (result.error) {
    console.error(`Unable to start sandbox control service: ${result.error.message}`);
    process.exit(1);
  }
  process.exit(result.status ?? 1);
}
if (requested === "integration" && process.env.ALLOW_SANDBOX_INTEGRATION_TESTS !== "1") {
  console.error(
    "Set ALLOW_SANDBOX_INTEGRATION_TESTS=1 only for an explicitly configured disposable sandbox runtime.",
  );
  process.exit(2);
}

const marker = requested === "integration" ? "sandbox_integration" : "not sandbox_integration";
if (requested !== "test" && requested !== "integration") {
  console.error(`Unknown sandbox command: ${requested ?? "<missing>"}`);
  process.exit(2);
}

const result = spawnSync(
  "uv",
  [
    "run",
    "--directory",
    "apps/api",
    "pytest",
    "-c",
    "pyproject.toml",
    "../../services/sandbox/tests",
    "-m",
    marker,
  ],
  { cwd: root, encoding: "utf8", env: environment, stdio: "inherit" },
);
if (result.error) {
  console.error(`Unable to start sandbox verification: ${result.error.message}`);
  process.exit(1);
}
process.exit(result.status ?? 1);
