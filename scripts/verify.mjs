import { spawnSync } from "node:child_process";

const npmCli = process.env.npm_execpath;

if (!npmCli) {
  console.error("Run this verifier through `npm run verify` so npm can be located reliably.");
  process.exit(2);
}

const steps = [
  ["web lint", process.execPath, [npmCli, "run", "web:lint"]],
  ["web typecheck", process.execPath, [npmCli, "run", "web:typecheck"]],
  ["web tests", process.execPath, [npmCli, "run", "web:test"]],
  ["web build", process.execPath, [npmCli, "run", "web:build"]],
  ["API lint", process.execPath, [npmCli, "run", "api:lint"]],
  ["API format check", process.execPath, [npmCli, "run", "api:format-check"]],
  ["API typecheck", process.execPath, [npmCli, "run", "api:typecheck"]],
  ["API tests", process.execPath, [npmCli, "run", "api:test"]],
  ["worker tests", process.execPath, [npmCli, "run", "worker:test"]],
  ["repository script tests", process.execPath, [npmCli, "run", "scripts:test"]],
  ["sandbox unit and policy tests", process.execPath, [npmCli, "run", "sandbox:test"]],
];

for (const [label, command, args] of steps) {
  console.log(`\n==> ${label}`);
  const result = spawnSync(command, args, {
    cwd: process.cwd(),
    encoding: "utf8",
    stdio: "inherit",
  });

  if (result.error) {
    console.error(`Unable to start ${label}: ${result.error.message}`);
    process.exit(1);
  }

  if (result.status !== 0) {
    process.exit(result.status ?? 1);
  }
}

console.log("\nAll normal repository verification checks passed.");
