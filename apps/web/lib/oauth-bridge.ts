import "next/dist/compiled/server-only";

const transaction = "issue_to_pr_github_oauth";
const session = "issue_to_pr_session";
const backendPath = "/api/v1/github/callback";
const bridgePath = "/oauth/github/callback";

function failure(status: number): Response {
  return Response.json({ error: "GitHub authorization could not be completed." }, {
    status,
    headers: { "Cache-Control": "no-store", "Referrer-Policy": "no-referrer" },
  });
}

function upstreamOrigin(): string {
  const value = process.env.UPSTREAM_API_BASE_URL;
  if (!value || value !== value.trim()) throw new Error("Invalid configuration");
  const url = new URL(value);
  const loopback = ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname);
  if ((url.protocol !== "https:" && !(process.env.NODE_ENV === "development" &&
      url.protocol === "http:" && loopback)) || url.username || url.password ||
      url.search || url.hash || url.pathname !== "/") throw new Error("Invalid configuration");
  return url.origin;
}

function cookies(headers: Headers, connect: boolean): string[] {
  // Never split on commas: Expires contains a comma. Node's fetch exposes each header separately.
  if (typeof headers.getSetCookie !== "function") throw new Error("Unsupported runtime");
  const seen = new Set<string>();
  const result = headers.getSetCookie().map((cookie) => {
    const [pair, ...attributes] = cookie.split(";");
    const name = pair.slice(0, pair.indexOf("="));
    if (![transaction, session].includes(name) || (connect && name !== transaction) ||
        seen.has(name)) throw new Error("Unexpected cookie");
    seen.add(name);
    const fields = new Map<string, string>();
    for (const attribute of attributes) {
      const [key, ...value] = attribute.trim().split("=");
      const normalized = key.toLowerCase();
      if (fields.has(normalized)) throw new Error("Duplicate attribute");
      fields.set(normalized, value.join("="));
    }
    if (fields.has("domain") || fields.get("path") !== (name === transaction ? backendPath : "/")) {
      throw new Error("Unexpected cookie scope");
    }
    const deletion = name === transaction && !connect && fields.get("max-age") === "0";
    if (!deletion && (!fields.has("httponly") || fields.get("samesite")?.toLowerCase() !== "lax")) {
      throw new Error("Unsafe cookie");
    }
    const rewritten = attributes.filter((a) => a.trim().toLowerCase() !== "secure")
      .map((a) => name === transaction && /^\s*path=/i.test(a) ? ` Path=${bridgePath}` : a);
    return [pair, ...rewritten, " Secure"].join(";");
  });
  if (!seen.has(transaction) || (connect && result.length !== 1)) throw new Error("Missing cookie");
  return result;
}

export async function bridgeOAuth(request: Request, connect: boolean): Promise<Response> {
  let origin: string;
  try { origin = upstreamOrigin(); } catch { return failure(503); }
  const incoming = new URL(request.url);
  const headers = new Headers({ "ngrok-skip-browser-warning": "1" });
  if (!connect) {
    const matches = (request.headers.get("cookie") ?? "").split(";")
      .map((part) => part.trim()).filter((part) => part.startsWith(`${transaction}=`));
    if (matches.length !== 1 || !matches[0].slice(transaction.length + 1) ||
        /[\r\n]/.test(matches[0])) return failure(401);
    headers.set("Cookie", matches[0]);
  }
  try {
    const upstream = await fetch(`${origin}/api/v1/github/${connect ? "connect" : "callback"}${connect ? "" : incoming.search}`, {
      method: "GET", headers, redirect: "manual", cache: "no-store",
      signal: AbortSignal.timeout(30_000),
    });
    if (upstream.status >= 400 && upstream.status <= 599) return failure(upstream.status);
    if (upstream.status !== 303) return failure(502);
    const location = upstream.headers.get("Location");
    if (!location) return failure(502);
    const target = new URL(location);
    if (target.username || target.password || target.hash ||
        (connect ? target.origin !== "https://github.com" || target.pathname !== "/login/oauth/authorize"
          : target.origin !== incoming.origin)) return failure(502);
    const output = new Headers({ Location: location, "Cache-Control": "no-store", "Referrer-Policy": "no-referrer" });
    for (const cookie of cookies(upstream.headers, connect)) output.append("Set-Cookie", cookie);
    return new Response(null, { status: upstream.status, headers: output });
  } catch { return failure(502); }
}
