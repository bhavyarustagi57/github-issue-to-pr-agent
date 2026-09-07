const DEFAULT_API_BASE_URL = "http://localhost:8000";

export function getApiBaseUrl(): string {
  const configured = process.env.NEXT_PUBLIC_API_BASE_URL?.trim();
  return (configured || DEFAULT_API_BASE_URL).replace(/\/$/, "");
}

export type DiagnosticFixture = { userId: string; repositoryId: string };

export function getDiagnosticFixture(): DiagnosticFixture | null {
  const userId = process.env.NEXT_PUBLIC_DIAGNOSTIC_USER_ID?.trim();
  const repositoryId = process.env.NEXT_PUBLIC_DIAGNOSTIC_REPOSITORY_ID?.trim();
  return userId && repositoryId ? { userId, repositoryId } : null;
}
