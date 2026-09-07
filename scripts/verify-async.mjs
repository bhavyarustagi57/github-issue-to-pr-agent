import { spawnSync } from "node:child_process";

const databaseUrl = process.env.TEST_DATABASE_URL;
const redisUrl = process.env.TEST_REDIS_URL;

if (process.env.ALLOW_ASYNC_INFRASTRUCTURE_TESTS !== "1") {
  console.error("ALLOW_ASYNC_INFRASTRUCTURE_TESTS=1 is required for verify:async.");
  process.exit(2);
}
if (!databaseUrl || !redisUrl) {
  console.error("TEST_DATABASE_URL and TEST_REDIS_URL are required for verify:async.");
  process.exit(2);
}

const databaseName = databaseUrl.split("/").at(-1)?.split("?")[0] ?? "";
if (!/^issue_to_pr_[a-z0-9_]*_test$/.test(databaseName)) {
  console.error("The async test database name must match issue_to_pr_*_test.");
  process.exit(2);
}

let parsedRedis;
try {
  parsedRedis = new URL(redisUrl);
} catch {
  console.error("TEST_REDIS_URL must be a valid redis:// or rediss:// URL.");
  process.exit(2);
}
const redisDatabase = Number(parsedRedis.pathname.slice(1));
if (
  !["redis:", "rediss:"].includes(parsedRedis.protocol) ||
  !["127.0.0.1", "localhost"].includes(parsedRedis.hostname) ||
  !Number.isInteger(redisDatabase) ||
  redisDatabase < 1
) {
  console.error("verify:async requires a loopback Redis URL using an isolated non-zero database.");
  process.exit(2);
}

const npmCli = process.env.npm_execpath;
if (!npmCli) {
  console.error("Run through `npm run verify:async` so npm can be located reliably.");
  process.exit(2);
}

const result = spawnSync(process.execPath, [npmCli, "run", "api:test-async"], {
  cwd: process.cwd(),
  env: {
    ...process.env,
    DATABASE_URL: databaseUrl,
    REDIS_URL: redisUrl,
    APP_ENV: "test",
    ENABLE_SYNTHETIC_PIPELINE: "1",
  },
  encoding: "utf8",
  stdio: "inherit",
});
process.exit(result.status ?? 1);
