import { afterEach, describe, expect, it } from "vitest";

import { getApiBaseUrl } from "../lib/public-config";

const originalApiBaseUrl = process.env.NEXT_PUBLIC_API_BASE_URL;

afterEach(() => {
  if (originalApiBaseUrl === undefined) {
    delete process.env.NEXT_PUBLIC_API_BASE_URL;
  } else {
    process.env.NEXT_PUBLIC_API_BASE_URL = originalApiBaseUrl;
  }
});

describe("public API configuration", () => {
  it("defaults local browser requests to the canonical localhost API host", () => {
    delete process.env.NEXT_PUBLIC_API_BASE_URL;

    expect(getApiBaseUrl()).toBe("http://localhost:8000");
    expect(getApiBaseUrl()).not.toContain("127.0.0.1:8000");
  });

  it("preserves an explicitly configured production API origin", () => {
    process.env.NEXT_PUBLIC_API_BASE_URL = "https://api.example.test/";

    expect(getApiBaseUrl()).toBe("https://api.example.test");
  });
});
