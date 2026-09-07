import { spawnSync } from "node:child_process";
import path from "node:path";

const root = process.cwd();
const mode = process.argv[2];
if (!new Set(["deterministic", "model"]).has(mode)) {
  console.error("Usage: node scripts/evals.mjs deterministic|model [runner arguments]");
  process.exit(2);
}

const environment = {
  ...process.env,
  PYTHONHASHSEED: "0",
  PYTHONPATH: [
    path.join(root, "apps", "api"),
    path.join(root, "apps", "worker", "src"),
    path.join(root, "services", "sandbox", "src"),
    process.env.PYTHONPATH,
  ].filter(Boolean).join(path.delimiter),
  UV_CACHE_DIR: path.join(root, ".cache", "uv"),
  UV_MANAGED_PYTHON: "1",
  UV_PYTHON_INSTALL_DIR: path.join(root, ".cache", "uv-python"),
};

const result = spawnSync(
  "uv",
  ["run", "--directory", "apps/api", "python", "-m", "app.evals.runner", mode, ...process.argv.slice(3)],
  { cwd: root, env: environment, encoding: "utf8", stdio: "inherit" },
);

if (result.error) {
  console.error(`Unable to start evaluation runner: ${result.error.message}`);
  process.exit(1);
}
process.exit(result.status ?? 1);

