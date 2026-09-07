import { readFile } from "node:fs/promises";

const source = await readFile("src/greeting.js", "utf8");
if (!source.includes("export function greeting")) process.exit(1);
console.log("lint passed");
