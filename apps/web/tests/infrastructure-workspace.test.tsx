import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { InfrastructureWorkspace } from "../components/infrastructure-workspace";
import "./setup";

vi.mock("../lib/api-client", async (importOriginal) => {
  const original = await importOriginal<typeof import("../lib/api-client")>();
  return {
    ...original,
    platformApi: {
      ...original.platformApi,
      createSyntheticRun: vi.fn(async () => ({
        data: { run_id: "10000000-0000-4000-8000-000000000001", job_id: "20000000-0000-4000-8000-000000000002", state: "CREATED", version: 1 },
        requestId: "req_browser",
      })),
    },
  };
});

vi.mock("../lib/sse-client", () => ({
  consumeRunEventStream: vi.fn(async (options: { onConnection: (state: string, attempt: number) => void }) => {
    options.onConnection("connected", 0);
  }),
}));

const originalUser = process.env.NEXT_PUBLIC_DIAGNOSTIC_USER_ID;
const originalRepository = process.env.NEXT_PUBLIC_DIAGNOSTIC_REPOSITORY_ID;

afterEach(() => {
  if (originalUser === undefined) delete process.env.NEXT_PUBLIC_DIAGNOSTIC_USER_ID;
  else process.env.NEXT_PUBLIC_DIAGNOSTIC_USER_ID = originalUser;
  if (originalRepository === undefined) delete process.env.NEXT_PUBLIC_DIAGNOSTIC_REPOSITORY_ID;
  else process.env.NEXT_PUBLIC_DIAGNOSTIC_REPOSITORY_ID = originalRepository;
});

describe("infrastructure workspace", () => {
  it("renders truthful empty and disabled states without fixture configuration", () => {
    delete process.env.NEXT_PUBLIC_DIAGNOSTIC_USER_ID;
    delete process.env.NEXT_PUBLIC_DIAGNOSTIC_REPOSITORY_ID;
    render(<InfrastructureWorkspace />);

    expect(screen.getByText("No infrastructure run started.")).toBeInTheDocument();
    expect(screen.getByText("No events received.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Run Infrastructure Diagnostic" })).toBeDisabled();
    expect(screen.getByText(/diagnostics are disabled/i)).toBeInTheDocument();
  });

  it("starts only after explicit user action and displays the real response identity", async () => {
    process.env.NEXT_PUBLIC_DIAGNOSTIC_USER_ID = "30000000-0000-4000-8000-000000000003";
    process.env.NEXT_PUBLIC_DIAGNOSTIC_REPOSITORY_ID = "40000000-0000-4000-8000-000000000004";
    render(<InfrastructureWorkspace />);

    const button = screen.getByRole("button", { name: "Run Infrastructure Diagnostic" });
    await userEvent.tab();
    expect(button).toHaveFocus();
    await userEvent.click(button);

    expect(await screen.findByText("10000000-0000-4000-8000-000000000001")).toBeInTheDocument();
    expect(screen.getByText("Infrastructure state: CREATED")).toBeInTheDocument();
    expect(screen.getByText("req_browser")).toBeInTheDocument();
  });
});
