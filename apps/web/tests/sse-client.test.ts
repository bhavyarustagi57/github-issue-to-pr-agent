import { describe, expect, it, vi } from "vitest";

import { consumeRunEventStream, parseSseMessage } from "../lib/sse-client";

const runId = "10000000-0000-4000-8000-000000000001";
const firstId = "evt_10000000000040008000000000000001";
const secondId = "evt_20000000000040008000000000000002";

function block(id: string, name: string, sequence: number, payload: object, stage: string): string {
  return `id: ${id}\nevent: ${name}\ndata: ${JSON.stringify({ schema_version: 1, event_id: id, run_id: runId, sequence, occurred_at: "2026-08-29T10:00:00Z", stage, payload })}\n\n`;
}

describe("SSE client", () => {
  it("parses id, event and multiline data while ignoring keepalives", () => {
    expect(parseSseMessage(": keepalive")).toBeNull();
    expect(parseSseMessage("id: evt_1\nevent: run.created\ndata: {\"a\":\ndata: 1}"))
      .toEqual({ id: "evt_1", event: "run.created", data: "{\"a\":\n1}" });
  });

  it("reconnects with the last durable event ID and receives replay", async () => {
    const requests: RequestInit[] = [];
    const controller = new AbortController();
    const created = block(firstId, "run.created", 1, { kind: "synthetic_infrastructure", state: "CREATED", version: 1 }, "CREATED");
    const changed = block(secondId, "run.state_changed", 2, { previous_state: "CREATED", current_state: "ANALYZING", reason_code: null, version: 2, logical_job_id: "20000000-0000-4000-8000-000000000002", attempt: 1 }, "ANALYZING");
    const fetchImpl = vi.fn(async (_url: string | URL | Request, init?: RequestInit) => {
      requests.push(init ?? {});
      return new Response(requests.length === 1 ? created : changed, { status: 200, headers: { "Content-Type": "text/event-stream" } });
    }) as unknown as typeof fetch;
    const received: string[] = [];

    await consumeRunEventStream({
      runId,
      signal: controller.signal,
      fetchImpl,
      reconnectDelaysMs: [0],
      onConnection: () => undefined,
      onError: () => undefined,
      onEvent: (event) => {
        received.push(event.envelope.event_id);
        if (received.length === 2) controller.abort();
      },
    });

    expect(received).toEqual([firstId, secondId]);
    expect(new Headers(requests[1].headers).get("Last-Event-ID")).toBe(firstId);
  });
});
