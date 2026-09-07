"use client";

import { useCallback, useEffect, useReducer, useRef, useState } from "react";

import { ApiClientError, platformApi } from "../lib/api-client";
import { getDiagnosticFixture } from "../lib/public-config";
import { initialRunStore, runStoreReducer, type ConnectionState } from "../lib/run-events";
import { consumeRunEventStream } from "../lib/sse-client";
import { Icon } from "./ui-system";

type DiagnosticStatus = "idle" | "submitting" | "observing" | "success" | "error";

function connectionLabel(connection: ConnectionState, attempt: number): string {
  if (connection === "reconnecting") return `Reconnecting · attempt ${attempt}`;
  return { idle: "Not connected", connecting: "Connecting", connected: "Live", offline: "Offline", failed: "Disconnected" }[connection];
}

function displayError(error: unknown): string {
  if (error instanceof ApiClientError) {
    if (error.options.code === "NOT_FOUND") return "Infrastructure diagnostics are disabled in this environment.";
    if (error.options.code === "SYNTHETIC_FIXTURE_NOT_FOUND") return "The configured diagnostic fixture is unavailable.";
    return `${error.options.code}: ${error.message}`;
  }
  return error instanceof Error ? error.message : "The diagnostic did not complete.";
}

export function InfrastructureWorkspace() {
  const fixture = getDiagnosticFixture();
  const [store, dispatch] = useReducer(runStoreReducer, initialRunStore);
  const [status, setStatus] = useState<DiagnosticStatus>("idle");
  const postAbort = useRef<AbortController | null>(null);
  const streamAbort = useRef<AbortController | null>(null);

  const subscribe = useCallback((runId: string, cursor: string | null) => {
    streamAbort.current?.abort();
    const controller = new AbortController();
    streamAbort.current = controller;
    void consumeRunEventStream({
      runId,
      lastEventId: cursor,
      signal: controller.signal,
      onConnection: (connection, attempt) => dispatch({ type: "connection", connection, attempt }),
      onEvent: (event) => {
        dispatch({ type: "event_received", event });
        if (event.name === "run.state_changed" && event.envelope.payload.current_state === "ANALYZING") {
          setStatus("success");
        }
      },
      onError: (message) => dispatch({ type: "error", message }),
    });
  }, []);

  useEffect(() => () => {
    postAbort.current?.abort();
    streamAbort.current?.abort();
  }, []);

  const runDiagnostic = async () => {
    if (!fixture) return;
    postAbort.current?.abort();
    streamAbort.current?.abort();
    dispatch({ type: "reset" });
    setStatus("submitting");
    const controller = new AbortController();
    postAbort.current = controller;
    try {
      const { data, requestId } = await platformApi.createSyntheticRun(fixture.userId, fixture.repositoryId, controller.signal);
      dispatch({ type: "run_started", runId: data.run_id, state: data.state, requestId });
      setStatus("observing");
      subscribe(data.run_id, null);
    } catch (error) {
      if (error instanceof DOMException && error.name === "AbortError") return;
      dispatch({ type: "error", message: displayError(error), connection: "failed" });
      setStatus("error");
    }
  };

  const canReconnect = store.runId && (store.connection === "failed" || store.connection === "offline");
  const stateLabel = store.projectedState ? `Infrastructure state: ${store.projectedState}` : "No infrastructure run started.";

  return (
    <section className="workspace-grid" aria-label="Infrastructure engineering workspace">
      <aside className="workspace-panel context-panel" aria-labelledby="context-title">
        <div className="panel-heading"><span className="panel-index">01</span><h2 id="context-title">Source context</h2></div>
        <div className="empty-state">
          <span className="empty-glyph"><Icon name="code" size={24} /></span>
          <h3>Source selection is outside this diagnostic</h3>
          <p>Use the primary workspace above to prepare a GitHub issue. This frozen diagnostic performs no repository or AI work.</p>
        </div>
      </aside>

      <section className="workspace-panel execution-panel" aria-labelledby="execution-title">
        <div className="panel-heading">
          <div><span className="panel-index">02</span><h2 id="execution-title">Infrastructure diagnostic</h2></div>
          <span className="connection-badge" data-state={store.connection}>{connectionLabel(store.connection, store.reconnectAttempt)}</span>
        </div>

        <div className="diagnostic-action">
          <div>
            <h3>{stateLabel}</h3>
            <p>Exercises the real queue, worker, PostgreSQL outbox, Redis notification, and SSE path. It performs no repository or AI work.</p>
          </div>
          <button className="primary-button" disabled={!fixture || status === "submitting" || status === "observing"} onClick={runDiagnostic} type="button">
            {status === "submitting" ? "Requesting diagnostic…" : status === "observing" ? "Observing events…" : "Run Infrastructure Diagnostic"}
          </button>
        </div>

        {!fixture ? <div className="notice" role="status">Infrastructure diagnostics are disabled in this environment. Configure controlled local/test fixture identifiers to enable them.</div> : null}
        {store.error ? <div className="error-notice" role="alert"><strong>Diagnostic signal interrupted.</strong><span>{store.error}</span>{canReconnect ? <button className="text-button" type="button" onClick={() => subscribe(store.runId!, store.lastEventId)}>Reconnect stream</button> : null}</div> : null}
        {status === "success" ? <div className="success-notice" role="status">The real asynchronous infrastructure path was successfully observed.</div> : null}

        <div className="timeline-heading"><h3>Durable event timeline</h3><span>{store.events.length} events</span></div>
        {store.events.length === 0 ? (
          <div className="timeline-empty"><p>No events received.</p><span>Events will appear here only after an explicit diagnostic request.</span></div>
        ) : (
          <ol className="event-list" aria-label="Durable run events">
            {store.events.map((event) => (
              <li key={event.envelope.event_id}>
                <span className="sequence">{String(event.envelope.sequence).padStart(2, "0")}</span>
                <div><strong>{event.name}</strong><span>{event.envelope.stage ?? "No stage"} · {new Date(event.envelope.occurred_at).toLocaleTimeString()}</span><code>{event.envelope.event_id}</code></div>
              </li>
            ))}
          </ol>
        )}
      </section>

      <aside className="workspace-panel inspector-panel" aria-labelledby="inspector-title">
        <div className="panel-heading"><span className="panel-index">03</span><h2 id="inspector-title">Run inspector</h2></div>
        <dl className="inspector-list">
          <div><dt>Run ID</dt><dd>{store.runId ?? "—"}</dd></div>
          <div><dt>Projected state</dt><dd>{store.projectedState ?? "—"}</dd></div>
          <div><dt>Connection</dt><dd>{connectionLabel(store.connection, store.reconnectAttempt)}</dd></div>
          <div><dt>Highest sequence</dt><dd>{store.highestSequence || "—"}</dd></div>
          <div><dt>Last event ID</dt><dd>{store.lastEventId ?? "—"}</dd></div>
          <div><dt>Latest event type</dt><dd>{store.latestEventType ?? "—"}</dd></div>
          <div><dt>POST request ID</dt><dd>{store.requestId ?? "—"}</dd></div>
        </dl>
        <p className="inspector-note">The browser is a projection. Refresh clears this diagnostic view because Phase 2 has no authorized canonical run-read route; PostgreSQL retains the run and events.</p>
      </aside>
    </section>
  );
}
