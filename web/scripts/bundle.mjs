// Copies the static export into the Python package, replacing the previous build.
import { cpSync, existsSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const web = dirname(dirname(fileURLToPath(import.meta.url)));
const source = join(web, "out");
const target = join(web, "..", "src", "devlens", "server", "static");

if (!existsSync(join(source, "index.html"))) {
  throw new Error("No build in web/out: run next build first.");
}
rmSync(target, { recursive: true, force: true });
cpSync(source, target, { recursive: true });
writeFileSync(
  join(target, "README.md"),
  "Built from `web/` by `npm run build`: do not edit. CI checks that it matches the source.\n",
);
console.log(`Copied the interface to ${target}`);
