import { getApiBaseUrl } from "./public-config";

export type ApiErrorDetail = { field: string; reason: string };
export type ApiErrorKind = "backend" | "network" | "invalid-response";

export class ApiClientError extends Error {
  constructor(
    readonly kind: ApiErrorKind,
    message: string,
    readonly options: {
      code: string;
      requestId: string | null;
      retryable: boolean;
      status: number | null;
      details?: ApiErrorDetail[];
    },
  ) {
    super(message);
    this.name = "ApiClientError";
  }
}

export type ApiResult<T> = { data: T; requestId: string | null };

type ErrorEnvelope = {
  error: {
    code: string;
    message: string;
    request_id: string;
    details: ApiErrorDetail[];
    retryable: boolean;
  };
};

function isErrorEnvelope(value: unknown): value is ErrorEnvelope {
  if (!value || typeof value !== "object" || !("error" in value)) return false;
  const error = (value as { error?: unknown }).error;
  return Boolean(
    error && typeof error === "object" &&
      typeof (error as Record<string, unknown>).code === "string" &&
      typeof (error as Record<string, unknown>).message === "string" &&
      typeof (error as Record<string, unknown>).request_id === "string" &&
      Array.isArray((error as Record<string, unknown>).details) &&
      typeof (error as Record<string, unknown>).retryable === "boolean",
  );
}

export async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<ApiResult<T>> {
  let response: Response;
  try {
    response = await fetch(`${getApiBaseUrl()}${path}`, {
      ...init,
      credentials: "include",
      headers: {
        Accept: "application/json",
        ...(init.body ? { "Content-Type": "application/json" } : {}),
        ...init.headers,
      },
      cache: "no-store",
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiClientError("network", "The API could not be reached.", {
      code: "NETWORK_ERROR", requestId: null, retryable: true, status: null,
    });
  }

  const requestId = response.headers.get("X-Request-ID");
  let body: unknown;
  try {
    body = await response.json();
  } catch {
    throw new ApiClientError("invalid-response", "The API returned an invalid response.", {
      code: "INVALID_RESPONSE", requestId, retryable: response.status >= 500, status: response.status,
    });
  }

  if (!response.ok) {
    if (isErrorEnvelope(body)) {
      throw new ApiClientError("backend", body.error.message, {
        code: body.error.code,
        requestId: body.error.request_id || requestId,
        retryable: body.error.retryable,
        status: response.status,
        details: body.error.details,
      });
    }
    throw new ApiClientError("invalid-response", "The API rejected the request.", {
      code: "UNEXPECTED_ERROR_SHAPE", requestId, retryable: response.status >= 500, status: response.status,
    });
  }

  return { data: body as T, requestId };
}

export type HealthResponse = { status: "ok" };
export type ReadinessResponse = { status: "ready" };
export type SyntheticRunResponse = {
  run_id: string;
  job_id: string;
  state: "CREATED";
  version: number;
};

export const platformApi = {
  health: (signal?: AbortSignal) => apiRequest<HealthResponse>("/health", { signal }),
  readiness: (signal?: AbortSignal) => apiRequest<ReadinessResponse>("/ready", { signal }),
  createSyntheticRun: (userId: string, repositoryId: string, signal?: AbortSignal) =>
    apiRequest<SyntheticRunResponse>("/api/v1/_infrastructure/synthetic-runs", {
      method: "POST",
      body: JSON.stringify({ user_id: userId, repository_id: repositoryId }),
      signal,
    }),
};
