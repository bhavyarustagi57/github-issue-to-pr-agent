import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiClientError, apiRequest } from "../lib/api-client";
import { githubApi } from "../lib/github-api";

const originalFetch = globalThis.fetch;

afterEach(() => {
  globalThis.fetch = originalFetch;
});

describe("typed API client", () => {
  it("returns typed JSON and captures the response request ID", async () => {
    globalThis.fetch = vi.fn(async (_input, init) => {
      expect(init?.credentials).toBe("include");
      return new Response(JSON.stringify({ status: "ok" }), {
      status: 200,
      headers: { "Content-Type": "application/json", "X-Request-ID": "req_health" },
      });
    }) as unknown as typeof fetch;

    await expect(apiRequest<{ status: "ok" }>("/health")).resolves.toEqual({
      data: { status: "ok" }, requestId: "req_health",
    });
  });

  it("normalizes the backend error envelope without losing correlation", async () => {
    globalThis.fetch = vi.fn(async () => new Response(JSON.stringify({
      error: { code: "REDIS_UNAVAILABLE", message: "The service is unavailable.", request_id: "req_ready", details: [], retryable: true },
    }), { status: 503, headers: { "Content-Type": "application/json", "X-Request-ID": "req_ready" } })) as unknown as typeof fetch;

    const error = await apiRequest("/ready").catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(ApiClientError);
    expect(error).toMatchObject({ kind: "backend", options: { code: "REDIS_UNAVAILABLE", requestId: "req_ready", retryable: true, status: 503 } });
  });

  it("distinguishes transport failure from a structured backend error", async () => {
    globalThis.fetch = vi.fn(async () => { throw new TypeError("controlled network failure"); }) as unknown as typeof fetch;

    const error = await apiRequest("/health").catch((caught: unknown) => caught);
    expect(error).toMatchObject({ kind: "network", options: { code: "NETWORK_ERROR", requestId: null, retryable: true, status: null } });
    expect((error as Error).message).not.toContain("controlled network failure");
  });

  it("forwards abort signals and preserves abort semantics", async () => {
    const controller = new AbortController();
    globalThis.fetch = vi.fn(async (_input, init) => {
      expect(init?.signal).toBe(controller.signal);
      throw new DOMException("Aborted", "AbortError");
    }) as unknown as typeof fetch;

    await expect(apiRequest("/health", { signal: controller.signal })).rejects.toMatchObject({ name: "AbortError" });
  });

  it("sends the preparation idempotency key without a client-supplied body or SHA", async () => {
    globalThis.fetch = vi.fn(async (input, init) => {
      expect(String(input)).toContain("/api/v1/repositories/repository-id/issues/7/preparations");
      expect(init?.method).toBe("POST");
      expect(new Headers(init?.headers).get("Idempotency-Key")).toBe("stable-preparation-key");
      expect(init?.body).toBeUndefined();
      return new Response(JSON.stringify({ id: "preparation-id" }), {
        status: 201,
        headers: { "Content-Type": "application/json" },
      });
    }) as unknown as typeof fetch;

    await githubApi.prepare("repository-id", 7, "stable-preparation-key");
  });
});
