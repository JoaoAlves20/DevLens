// The static demo for GitHub Pages (D-137): the same interface, reading files instead of the API.
// It stays in web/out; scripts/demo.py then writes the data of the analyses into web/out/data.
import { spawnSync } from "node:child_process";
import { createRequire } from "node:module";

const next = createRequire(import.meta.url).resolve("next/dist/bin/next");
const result = spawnSync(process.execPath, [next, "build"], {
  stdio: "inherit",
  env: { ...process.env, DEVLENS_DEMO: "1" },
});
process.exit(result.status ?? 1);
