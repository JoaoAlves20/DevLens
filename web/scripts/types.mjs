// TypeScript types of the report, from its JSON Schema (schema/report.schema.json).
// Pydantic gives every field a title, which would become a type of its own: only the titles of
// the models are kept.
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { compile } from "json-schema-to-typescript";

const web = dirname(dirname(fileURLToPath(import.meta.url)));
const schema = JSON.parse(readFileSync(join(web, "..", "schema", "report.schema.json"), "utf8"));

function untitle(node, isModel) {
  if (Array.isArray(node)) return node.map((item) => untitle(item, false));
  if (node === null || typeof node !== "object") return node;
  const copy = {};
  for (const [key, value] of Object.entries(node)) {
    if (key === "title" && !isModel) continue;
    if (key === "$defs") {
      copy[key] = Object.fromEntries(Object.entries(value).map(([name, d]) => [name, untitle(d, true)]));
    } else {
      copy[key] = untitle(value, false);
    }
  }
  return copy;
}

const types = await compile(untitle(schema, true), "Report", {
  additionalProperties: false,
  bannerComment: "/* Generated from schema/report.schema.json by npm run types: do not edit. */",
  format: true,
  style: { printWidth: 100 },
});
writeFileSync(join(web, "lib", "report.gen.ts"), types);
