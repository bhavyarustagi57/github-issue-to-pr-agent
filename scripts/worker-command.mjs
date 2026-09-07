export const workerQueues = Object.freeze([
  "issue_to_pr.infrastructure",
  "issue_to_pr.analysis",
  "issue_to_pr.orchestration",
]);

export function buildWorkerArguments() {
  return [
    "run",
    "--directory",
    "apps/api",
    "dramatiq",
    "issue_pr_worker.actors",
    "--processes",
    "1",
    "--threads",
    "1",
    "--queues",
    ...workerQueues,
  ];
}
