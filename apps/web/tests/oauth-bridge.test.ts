// @vitest-environment node
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("next/dist/compiled/server-only", () => ({}));
import { GET as connect } from "../app/oauth/github/connect/route";
import { GET as callback } from "../app/oauth/github/callback/route";
import { githubApi } from "../lib/github-api";

const origin = "https://frontend.example";
const authorize = "https://github.com/login/oauth/authorize?state=private-state&client_id=app";
const oauth = "issue_to_pr_github_oauth=private-cookie; HttpOnly; Max-Age=600; Path=/api/v1/github/callback; SameSite=lax";
const deletion = 'issue_to_pr_github_oauth=""; expires=Thu, 01 Jan 1970 00:00:00 GMT; Max-Age=0; Path=/api/v1/github/callback; SameSite=lax';
const session = "issue_to_pr_session=private-session; HttpOnly; Max-Age=86400; Path=/; SameSite=lax";
const fetchMock = vi.fn<typeof fetch>();

function response(location: string | null, values: string[], status = 303) {
  const headers = new Headers();
  if (location !== null) headers.set("Location", location);
  for (const value of values) headers.append("Set-Cookie", value);
  return new Response(null, { status, headers });
}
function request(query = "?code=secret%2Bcode&state=private-state&extra=a&extra=b", cookie = "unrelated=hidden; issue_to_pr_github_oauth=private-cookie; issue_to_pr_session=old") {
  return new Request(`${origin}/oauth/github/callback${query}`, { headers: { Cookie: cookie } });
}

beforeEach(() => {
  vi.stubEnv("UPSTREAM_API_BASE_URL", "https://backend.ngrok-free.dev");
  vi.stubEnv("NODE_ENV", "production");
  vi.stubGlobal("fetch", fetchMock);
  fetchMock.mockReset();
});
afterEach(() => { vi.unstubAllGlobals(); vi.unstubAllEnvs(); });

describe("OAuth navigation bridge", () => {
  it("uses same-origin navigation in deployed builds and preserves direct development", () => {
    expect(githubApi.connectUrl()).toBe("/oauth/github/connect");
    vi.stubEnv("NODE_ENV", "development");
    vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "http://localhost:8000");
    expect(githubApi.connectUrl()).toBe("http://localhost:8000/api/v1/github/connect");
  });
  it("requests GET manually and emits the scoped secure transaction cookie", async () => {
    fetchMock.mockResolvedValue(response(authorize, [oauth]));
    const result = await connect(new Request(`${origin}/oauth/github/connect`));
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("https://backend.ngrok-free.dev/api/v1/github/connect");
    expect(init).toMatchObject({ method: "GET", redirect: "manual", cache: "no-store" });
    expect(new Headers(init?.headers).get("ngrok-skip-browser-warning")).toBe("1");
    expect(result.status).toBe(303);
    expect(result.headers.get("Location")).toBe(authorize);
    expect(result.headers.get("Cache-Control")).toBe("no-store");
    expect(result.headers.getSetCookie()).toEqual([oauth.replace("/api/v1/github/callback", "/oauth/github/callback") + "; Secure"]);
  });
  it("forwards the full query and only the transaction cookie, preserving separate cookie headers", async () => {
    fetchMock.mockResolvedValue(response(`${origin}/?github_status=connected`, [session, deletion]));
    const result = await callback(request());
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("https://backend.ngrok-free.dev/api/v1/github/callback?code=secret%2Bcode&state=private-state&extra=a&extra=b");
    expect(init).toMatchObject({ method: "GET", redirect: "manual" });
    expect(new Headers(init?.headers).get("Cookie")).toBe("issue_to_pr_github_oauth=private-cookie");
    expect(new Headers(init?.headers).get("ngrok-skip-browser-warning")).toBe("1");
    expect(result.headers.get("Location")).toBe(`${origin}/?github_status=connected`);
    expect(result.headers.getSetCookie()).toEqual([session + "; Secure", deletion.replace("/api/v1/github/callback", "/oauth/github/callback") + "; Secure"]);
  });
  it("preserves the denied redirect and deletes the bridge-scoped transaction", async () => {
    fetchMock.mockResolvedValue(response(`${origin}/?github_status=denied`, [deletion]));
    expect((await callback(request("?error=access_denied&state=s"))).status).toBe(303);
  });
  it.each([undefined, "", "  https://backend.example", "not-url", "https://u:p@backend.example", "https://backend.example/path", "https://backend.example?x=y", "http://backend.example"])("fails safely for invalid upstream %s", async (value) => {
    vi.stubEnv("UPSTREAM_API_BASE_URL", value);
    const result = await connect(new Request(origin));
    expect(result.status).toBe(503);
    expect(fetchMock).not.toHaveBeenCalled();
  });
  it.each([null, "broken", "https://evil.example/login/oauth/authorize", "https://github.com/other"])("rejects invalid connect location %s", async (location) => {
    fetchMock.mockResolvedValue(response(location, [oauth]));
    expect((await connect(new Request(origin))).status).toBe(502);
  });
  it.each([null, "broken", "https://evil.example/"])("rejects invalid callback location %s", async (location) => {
    fetchMock.mockResolvedValue(response(location, [session, deletion]));
    expect((await callback(request())).status).toBe(502);
  });
  it.each(["", "other=value", "issue_to_pr_github_oauth=", "issue_to_pr_github_oauth=a; issue_to_pr_github_oauth=b"])("rejects absent or ambiguous transaction cookies", async (cookie) => {
    expect((await callback(request("?state=s", cookie))).status).toBe(401);
    expect(fetchMock).not.toHaveBeenCalled();
  });
  it.each([400, 401, 403, 422, 429, 503])("preserves backend error status %s without echoing secrets", async (status) => {
    fetchMock.mockResolvedValue(new Response("private-cookie secret-code", { status }));
    const result = await callback(request());
    expect(result.status).toBe(status);
    expect(await result.text()).not.toMatch(/private-cookie|secret-code/);
  });
  it.each([[], [oauth.replace("; HttpOnly", "")], [oauth.replace("SameSite=lax", "SameSite=None")], [oauth + "; Domain=evil.example"]].map((values) => ({ values })))("rejects missing or unsafe cookies", async ({ values }) => {
    fetchMock.mockResolvedValue(response(authorize, values));
    expect((await connect(new Request(origin))).status).toBe(502);
  });
  it("fails closed when getSetCookie is unavailable", async () => {
    const upstream = response(authorize, [oauth]);
    Object.defineProperty(upstream.headers, "getSetCookie", { value: undefined });
    fetchMock.mockResolvedValue(upstream);
    expect((await connect(new Request(origin))).status).toBe(502);
  });
  it("sanitizes network errors and unexpected successful statuses", async () => {
    fetchMock.mockRejectedValueOnce(new Error("private-cookie secret-code"));
    expect(await (await callback(request())).text()).not.toMatch(/private-cookie|secret-code/);
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 200 }));
    expect((await callback(request())).status).toBe(502);
  });
});
