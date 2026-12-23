import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import {
  active,
  ARCHITECTURE_RULES,
  areaOf,
  CODE_RULES,
  counts,
  filter,
  folders,
  NO_FILTERS,
  readFilters,
  writeFilters,
  type Filters,
} from "./explore";
import type { Finding } from "./report.gen";
import { bySeverity } from "./summary";

const python = (file: string) => readFileSync(new URL(`../../src/devlens/${file}`, import.meta.url), "utf8");

function tuple(source: string, name: string): string[] {
  const found = new RegExp(`^${name} = \\(([^)]*)\\)`, "m").exec(source);
  return [...(found?.[1] ?? "").matchAll(/"([^"]+)"/g)].map((m) => m[1] as string);
}

const FINDINGS: Finding[] = [
  { rule_id: "code.complex-function", severity: "high", message: "Function parse has complexity 44", location: { path: "src/parse/a.py", line: 3 } },
  { rule_id: "architecture.cycle", severity: "medium", message: "Import cycle of 2 files", location: { path: "src/core/b.py" } },
  { rule_id: "duplication.clone", severity: "low", message: "12 lines repeated", location: { path: "lib/c.py" }, related: [{ path: "src/parse/d.py" }] },
  { rule_id: "structure.missing-license", severity: "medium", message: "No LICENSE file" },
  { rule_id: "deps.vulnerable", severity: "critical", message: "jinja2 2.10 has 3 known vulnerabilities", location: { path: "requirements.txt" } },
];
const ALL = bySeverity(FINDINGS);
const words = ({ finding }: { finding: Finding }) => [finding.message];
const only = (filters: Partial<Filters>) =>
  filter(ALL, { ...NO_FILTERS, ...filters }, words).map(({ finding }) => finding.rule_id);

describe("areas", () => {
  it("are the ones of the health score", () => {
    const health = python("health.py");
    expect(ARCHITECTURE_RULES).toEqual(tuple(health, "ARCHITECTURE_RULES"));
    expect(CODE_RULES).toEqual(tuple(health, "CODE_RULES"));
  });

  it("know every rule but the two about invalid files", () => {
    const rules = new Set([...python("rules.py").matchAll(/"([a-z]+\.[a-z-]+)"/g)].map((m) => m[1] as string));
    expect(rules.size).toBeGreaterThan(20);
    const other = [...rules].filter((rule) => areaOf(rule) === "other").sort();
    expect(other).toEqual(["config.invalid", "stack.invalid-manifest"]);
    expect(areaOf("rails.eol-version")).toBe("architecture");
    expect(areaOf("rails.fat-model")).toBe("code");
    expect(areaOf("structure.large-file")).toBe("code");
    expect(areaOf("structure.missing-readme")).toBe("hygiene");
  });
});

describe("filters", () => {
  it("keep everything when empty", () => {
    expect(only({})).toHaveLength(5);
    expect(active(NO_FILTERS)).toBe(false);
  });

  it("combine severity, area, rule, folder and text", () => {
    expect(only({ severities: ["critical", "high"] })).toEqual(["deps.vulnerable", "code.complex-function"]);
    expect(only({ area: "hygiene" })).toEqual(["structure.missing-license"]);
    expect(only({ rule: "architecture.cycle" })).toEqual(["architecture.cycle"]);
    expect(only({ folder: "src/parse" })).toEqual(["code.complex-function", "duplication.clone"]);
    expect(only({ folder: "src", severities: ["medium"] })).toEqual(["architecture.cycle"]);
    expect(only({ text: "JINJA known" })).toEqual(["deps.vulnerable"]);
    expect(only({ text: "src/core" })).toEqual(["architecture.cycle"]);
    expect(only({ text: "complex-function" })).toEqual(["code.complex-function"]);
    expect(only({ area: "code", severities: ["low"] })).toEqual([]);
  });

  it("count the choices and list the folders with findings", () => {
    const found = counts(ALL);
    expect(found.severities.get("medium")).toBe(2);
    expect(found.areas.get("dependencies")).toBe(1);
    expect(found.rules.get("duplication.clone")).toBe(1);
    expect(folders(ALL)).toEqual(["lib", "src", "src/core", "src/parse"]);
  });
});

describe("the address", () => {
  it("keeps the filters and the other parameters", () => {
    const filters: Filters = { severities: ["medium", "high"], area: "code", rule: null, folder: "src/a b", text: "parse" };
    const search = writeFilters("?id=4&view=findings", filters);
    expect(search).toBe("?id=4&view=findings&severity=high%2Cmedium&area=code&folder=src%2Fa+b&q=parse");
    expect(readFilters(search)).toEqual({ ...filters, severities: ["high", "medium"] });
    expect(writeFilters(search, NO_FILTERS)).toBe("?id=4&view=findings");
  });

  it("ignores what it does not know", () => {
    expect(readFilters("?severity=urgent,low&area=style")).toEqual({ ...NO_FILTERS, severities: ["low"] });
  });
});
