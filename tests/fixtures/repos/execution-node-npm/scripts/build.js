import { mkdir, writeFile } from "node:fs/promises";

await mkdir("dist", { recursive: true });
await writeFile("dist/build.txt", "built\n", "utf8");
console.log("build passed");
