import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { apiHost, apiPort, buildApiArguments } from "./api-command.mjs";
import { buildWorkerArguments, workerQueues } from "./worker-command.mjs";

const packageJson = JSON.parse(
  readFileSync(new URL("../package.json", import.meta.url), "utf8"),
);

test("api:start uses one production Uvicorn process on the private ingress socket", () => {
  assert.equal(packageJson.scripts["api:start"], "node scripts/api.mjs start");
  const args = buildApiArguments();

  assert.deepEqual(args, [
    "run",
    "--directory",
    "apps/api",
    "uvicorn",
    "app.main:app",
    "--host",
    apiHost,
    "--port",
    apiPort,
    "--no-access-log",
  ]);
  assert.equal(args.includes("--reload"), false);
  assert.equal(args.includes("--workers"), false);
});

test("api:dev preserves reload while sharing the production socket contract", () => {
  assert.deepEqual(buildApiArguments({ reload: true }), [
    "run",
    "--directory",
    "apps/api",
    "uvicorn",
    "app.main:app",
    "--reload",
    "--host",
    apiHost,
    "--port",
    apiPort,
    "--no-access-log",
  ]);
});

test("worker-dev passes every Dramatiq queue as a separate CLI argument", () => {
  const args = buildWorkerArguments();
  const queuesFlag = args.indexOf("--queues");

  assert.notEqual(queuesFlag, -1);
  assert.deepEqual(args.slice(queuesFlag + 1), workerQueues);
  assert.equal(args.includes(workerQueues.join(",")), false);
  assert.deepEqual(args.slice(0, queuesFlag), [
    "run",
    "--directory",
    "apps/api",
    "dramatiq",
    "issue_pr_worker.actors",
    "--processes",
    "1",
    "--threads",
    "1",
  ]);
});
