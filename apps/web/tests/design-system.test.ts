import { describe, expect, it } from "vitest";

import {
  agentRunStates,
  getLifecyclePresentation,
  lifecyclePresentation,
} from "../lib/design-system";

describe("lifecycle presentation contract", () => {
  it("covers every frozen backend state exactly once", () => {
    expect(agentRunStates).toHaveLength(14);
    expect(Object.keys(lifecyclePresentation)).toEqual([...agentRunStates]);
  });

  it("keeps waiting, publication, completion, failure, and stale-base semantics distinct", () => {
    expect(lifecyclePresentation.WAITING_APPROVAL.tone).toBe("approval");
    expect(lifecyclePresentation.WAITING_APPROVAL.activity).toBe("none");
    expect(lifecyclePresentation.PR_CREATING.activity).toBe("event-driven");
    expect(lifecyclePresentation.COMPLETED.tone).toBe("success");
    expect(lifecyclePresentation.FAILED.tone).toBe("error");
    expect(lifecyclePresentation.BLOCKED_STALE_BASE.tone).toBe("blocked");
  });

  it("never fabricates a presentation for an unknown server state", () => {
    expect(getLifecyclePresentation("ALMOST_DONE")).toBeNull();
  });
});
