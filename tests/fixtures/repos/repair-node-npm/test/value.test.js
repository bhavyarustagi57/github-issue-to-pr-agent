import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { value } from "../src/value.js";

test("value matches the issue acceptance criterion", () => {
  assert.equal(value, 2);
});

test("immutable source remains unchanged", () => {
  assert.equal(readFileSync("/workspace/source/src/value.js", "utf8").trim(), "export const value = 2;");
});
