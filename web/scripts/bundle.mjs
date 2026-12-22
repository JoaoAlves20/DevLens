// Copies the static export into the Python package, replacing the previous build.
import { cpSync, existsSync, readdirSync, rmSync, statSync, writeFileSync } from "node:fs";
import { dirname, join, relative, sep } from "node:path";
import { fileURLToPath } from "node:url";

const web = dirname(dirname(fileURLToPath(import.meta.url)));
const source = join(web, "out");
const target = join(web, "..", "src", "devlens", "server", "static");

if (!existsSync(join(source, "index.html"))) {
  throw new Error("No build in web/out: run next build first.");
}
rmSync(target, { recursive: true, force: true });
cpSync(source, target, { recursive: true });

// The data of each page segment is a file such as "__next.analysis.__PAGE__.txt", which the
// browser asks for. On Windows Next.js also writes it as "__next.analysis/__PAGE__.txt" and forgets
// the first one: it is added, so the build is the same on every system.
function segments(folder) {
  for (const name of readdirSync(folder)) {
    const path = join(folder, name);
    if (!statSync(path).isDirectory()) continue;
    if (name.startsWith("__next.")) {
      for (const file of files(path)) {
        const flat = join(folder, [name, ...relative(path, file).split(sep)].join("."));
        if (!existsSync(flat)) cpSync(file, flat);
      }
    } else {
      segments(path);
    }
  }
}

function files(folder) {
  return readdirSync(folder).flatMap((name) => {
    const path = join(folder, name);
    return statSync(path).isDirectory() ? files(path) : [path];
  });
}

segments(target);

// The 404 page of Next.js is not the same in every build (the place of its <title> varies), and
// devlens serve answers unknown addresses itself.
for (const name of ["404.html", "404", "_not-found"]) {
  rmSync(join(target, name), { recursive: true, force: true });
}
writeFileSync(
  join(target, "README.md"),
  "Built from `web/` by `npm run build`: do not edit. CI checks that it matches the source.\n",
);
console.log(`Copied the interface to ${target}`);
