import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { PlatformStatus } from "../components/platform-status";
import { platformApi } from "../lib/api-client";
import "./setup";

vi.mock("../lib/api-client", async (importOriginal) => {
  const original = await importOriginal<typeof import("../lib/api-client")>();
  return {
    ...original,
    platformApi: {
      ...original.platformApi,
      health: vi.fn(),
      readiness: vi.fn(),
    },
  };
});

beforeEach(() => {
  vi.mocked(platformApi.health).mockImplementation(() => new Promise(() => undefined));
  vi.mocked(platformApi.readiness).mockImplementation(() => new Promise(() => undefined));
});

describe("platform status", () => {
  it("announces each pending check once without rendering duplicate loading copy", () => {
    render(<PlatformStatus />);

    expect(screen.getByText("API health: Checking the live API…")).toBeInTheDocument();
    expect(screen.getByText("Infrastructure readiness: Checking the live API…")).toBeInTheDocument();
    expect(screen.queryByText("Checking")).toBeNull();
    expect(screen.queryAllByText("Checking the live API…")).toHaveLength(0);
  });
});
