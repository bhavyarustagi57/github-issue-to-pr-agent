import { ApiClientError } from "./api-client";
import { getApiBaseUrl } from "./public-config";
import { parseRunEvent, type ConnectionState, type RunEvent } from "./run-events";

export type EventStreamHandlers = {
  onConnection: (state: ConnectionState, attempt: number) => void;
  onEvent: (event: RunEvent) => void;
  onRequestId?: (requestId: string | null) => void;
  onError: (message: string) => void;
};

type StreamOptions = EventStreamHandlers & {
  runId: string;
  lastEventId?: string | null;
  signal: AbortSignal;
  fetchImpl?: typeof fetch;
  reconnectDelaysMs?: readonly number[];
};

type SseMessage = { id: string | null; event: string; data: string };

export function parseSseMessage(block: string): SseMessage | null {
  let id: string | null = null;
  let event = "message";
  const data: string[] = [];
  for (const rawLine of block.split(/\r?\n/)) {
    if (!rawLine || rawLine.startsWith(":")) continue;
    const colon = rawLine.indexOf(":");
    const field = colon === -1 ? rawLine : rawLine.slice(0, colon);
    let value = colon === -1 ? "" : rawLine.slice(colon + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (field === "id") id = value;
    else if (field === "event") event = value;
    else if (field === "data") data.push(value);
  }
  return data.length ? { id, event, data: data.join("\n") } : null;
}

function wait(delayMs: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    const timeout = setTimeout(resolve, delayMs);
    signal.addEventListener("abort", () => {
      clearTimeout(timeout);
      reject(new DOMException("Aborted", "AbortError"));
    }, { once: true });
  });
}

async function responseError(response: Response): Promise<ApiClientError> {
  const requestId = response.headers.get("X-Request-ID");
  try {
    const body = await response.json() as { error?: Record<string, unknown> };
    if (body.error && typeof body.error.code === "string" && typeof body.error.message === "string") {
      return new ApiClientError("backend", body.error.message, {
        code: body.error.code,
        requestId: typeof body.error.request_id === "string" ? body.error.request_id : requestId,
        retryable: body.error.retryable === true,
        status: response.status,
      });
    }
  } catch { /* normalized below */ }
  return new ApiClientError("invalid-response", "The event stream request failed.", {
    code: "EVENT_STREAM_ERROR", requestId, retryable: response.status >= 500, status: response.status,
  });
}

export async function consumeRunEventStream(options: StreamOptions): Promise<void> {
  const fetchImpl = options.fetchImpl ?? fetch;
  const delays = options.reconnectDelaysMs ?? [400, 800, 1600, 3200, 5000];
  let cursor = options.lastEventId ?? null;
  let attempt = 0;

  while (!options.signal.aborted) {
    options.onConnection(attempt === 0 ? "connecting" : "reconnecting", attempt);
    try {
      const response = await fetchImpl(`${getApiBaseUrl()}/api/v1/runs/${options.runId}/events`, {
        method: "GET",
        headers: {
          Accept: "text/event-stream",
          ...(cursor ? { "Last-Event-ID": cursor } : {}),
        },
        cache: "no-store",
        credentials: "include",
        signal: options.signal,
      });
      options.onRequestId?.(response.headers.get("X-Request-ID"));
      if (!response.ok) throw await responseError(response);
      if (!response.body) throw new Error("The browser did not expose the event stream body.");
      options.onConnection("connected", attempt);

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      while (!options.signal.aborted) {
        const { done, value } = await reader.read();
        buffer += decoder.decode(value, { stream: !done });
        let boundary = buffer.search(/\r?\n\r?\n/);
        while (boundary >= 0) {
          const separator = buffer.slice(boundary).match(/^\r?\n\r?\n/)?.[0] ?? "\n\n";
          const message = parseSseMessage(buffer.slice(0, boundary));
          buffer = buffer.slice(boundary + separator.length);
          if (message) {
            const parsed = parseRunEvent(message.event, message.data, message.id);
            cursor = parsed.envelope.event_id;
            options.onEvent(parsed);
            attempt = 0;
          }
          boundary = buffer.search(/\r?\n\r?\n/);
        }
        if (done) break;
      }
      if (options.signal.aborted) return;
    } catch (error) {
      if (options.signal.aborted || (error instanceof DOMException && error.name === "AbortError")) return;
      const retryable = !(error instanceof ApiClientError) || error.options.retryable;
      options.onError(error instanceof Error ? error.message : "The event stream disconnected.");
      if (!retryable) {
        options.onConnection("failed", attempt);
        return;
      }
    }

    if (attempt >= delays.length) {
      options.onConnection(navigator.onLine ? "failed" : "offline", attempt);
      options.onError("The event stream could not reconnect within the retry limit.");
      return;
    }
    attempt += 1;
    options.onConnection(navigator.onLine ? "reconnecting" : "offline", attempt);
    try { await wait(delays[attempt - 1], options.signal); } catch { return; }
  }
}
