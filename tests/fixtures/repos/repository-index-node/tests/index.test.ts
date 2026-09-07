import { greet } from "../src/index";

export function fixtureAssertion(): boolean {
  return greet("fixture") === "Hello fixture";
}
