export const apiHost = "127.0.0.1";
export const apiPort = "8000";

export function buildApiArguments({ reload = false } = {}) {
  const args = [
    "run",
    "--directory",
    "apps/api",
    "uvicorn",
    "app.main:app",
  ];
  if (reload) {
    args.push("--reload");
  }
  args.push("--host", apiHost, "--port", apiPort, "--no-access-log");
  return args;
}
