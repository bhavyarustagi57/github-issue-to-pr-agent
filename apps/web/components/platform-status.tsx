"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { ApiClientError, platformApi } from "../lib/api-client";
import { LoadingSkeleton, StatusBadge } from "./ui-system";

type CheckState = {
  status: "loading" | "healthy" | "unavailable" | "error";
  detail: string;
  requestId: string | null;
};

const loading: CheckState = { status: "loading", detail: "Checking the live API…", requestId: null };

function errorState(error: unknown): CheckState {
  if (error instanceof ApiClientError) {
    return {
      status: error.kind === "network" ? "unavailable" : "error",
      detail: error.message,
      requestId: error.options.requestId,
    };
  }
  return { status: "error", detail: "The check did not complete.", requestId: null };
}

function StatusCard({ title, state }: { title: string; state: CheckState }) {
  const tone = state.status === "healthy" ? "success" : state.status === "loading" ? "neutral" : "error";
  const label = { loading: "Checking", healthy: "Operational", unavailable: "Backend unreachable", error: "Check failed" }[state.status];

  return (
    <article className="panel status-card" aria-busy={state.status === "loading"}>
      <div className="card-heading"><h2>{title}</h2><StatusBadge tone={tone}>Live check</StatusBadge></div>
      {state.status === "loading" ? <LoadingSkeleton label={`${title}: ${state.detail}`} lines={2} /> : <>
        <div className="status-line" role="status" aria-live="polite">
          <span className="status-dot" data-tone={tone} aria-hidden="true" />
          <span className="status-label">{label}</span>
        </div>
        <p className="muted">{state.detail}</p>
        {state.requestId ? <p className="fine-print request-id">Request {state.requestId}</p> : null}
      </>}
    </article>
  );
}

export function PlatformStatus() {
  const [health, setHealth] = useState<CheckState>(loading);
  const [readiness, setReadiness] = useState<CheckState>(loading);
  const activeCheck = useRef<AbortController | null>(null);

  const refresh = useCallback(() => {
    activeCheck.current?.abort();
    const controller = new AbortController();
    activeCheck.current = controller;
    void platformApi.health(controller.signal).then(
      ({ requestId }) => setHealth({ status: "healthy", detail: "FastAPI process is responding.", requestId }),
      (error) => { if (!(error instanceof DOMException && error.name === "AbortError")) setHealth(errorState(error)); },
    );
    void platformApi.readiness(controller.signal).then(
      ({ requestId }) => setReadiness({ status: "healthy", detail: "PostgreSQL and Redis checks passed.", requestId }),
      (error) => { if (!(error instanceof DOMException && error.name === "AbortError")) setReadiness(errorState(error)); },
    );
    return controller;
  }, []);

  useEffect(() => {
    const controller = refresh();
    return () => {
      controller.abort();
      activeCheck.current = null;
    };
  }, [refresh]);

  const handleRefresh = () => {
    setHealth(loading);
    setReadiness(loading);
    refresh();
  };

  return (
    <section aria-labelledby="platform-status-title">
      <div className="card-heading">
        <h2 id="platform-status-title">Platform status</h2>
        <button className="text-button" type="button" onClick={handleRefresh}>Run checks again</button>
      </div>
      <div className="status-grid">
        <StatusCard title="API health" state={health} />
        <StatusCard title="Infrastructure readiness" state={readiness} />
      </div>
    </section>
  );
}
