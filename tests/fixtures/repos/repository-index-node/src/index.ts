import { formatGreeting } from "./lib/greeting";
import React from "react";

export function greet(name: string): string {
  return formatGreeting(name);
}

export const viewLibrary = React;
