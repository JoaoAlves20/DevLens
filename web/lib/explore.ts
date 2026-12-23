// The findings explorer (Day 17, D-125): filters by severity, area, rule, folder and text, kept in
// the address of the page so a view can be shared. Pure functions, tested in explore.test.ts.
import type { Finding } from "./report.gen";
import { SEVERITIES, type Indexed, type Severity } from "./summary";

export const AREAS = ["architecture", "code", "dependencies", "duplication", "hygiene", "other"] as const;
export type Area = (typeof AREAS)[number];

/** src/devlens/health.py: ARCHITECTURE_RULES and CODE_RULES (explore.test.ts compares them). */
export const ARCHITECTURE_RULES = ["architecture.", "rails.eol-"];
export const CODE_RULES = ["code.", "structure.large-file", "history.", "rails.fat-", "rails.complex-"];

/** The area of the score a rule counts in; rules of no area (an invalid devlens.toml or manifest)
 * are "other". */
export function areaOf(ruleId: string): Area {
  const starts = (...prefixes: string[]) => prefixes.some((p) => ruleId.startsWith(p));
  if (starts(...ARCHITECTURE_RULES)) return "architecture";
  if (starts(...CODE_RULES)) return "code";
  if (starts("deps.")) return "dependencies";
  if (starts("duplication.")) return "duplication";
  if (starts("structure.missing-")) return "hygiene";
  return "other";
}

export interface Filters {
  /** Empty means every severity. */
  severities: Severity[];
  area: Area | null;
  rule: string | null;
  /** A folder: findings in it or below it. */
  folder: string | null;
  text: string;
}

export const NO_FILTERS: Filters = { severities: [], area: null, rule: null, folder: null, text: "" };

export function active(filters: Filters): boolean {
  return Boolean(filters.severities.length || filters.area || filters.rule || filters.folder || filters.text.trim());
}

/** The findings that pass every filter. ``words`` gives what the text is searched in: the message
 * in both languages and the title of the rule. */
export function filter(findings: Indexed[], filters: Filters, words: (item: Indexed) => string[]): Indexed[] {
  const terms = filters.text.toLowerCase().split(/\s+/).filter(Boolean);
  return findings.filter((item) => {
    const { finding } = item;
    if (filters.severities.length && !filters.severities.includes(finding.severity)) return false;
    if (filters.area && areaOf(finding.rule_id) !== filters.area) return false;
    if (filters.rule && finding.rule_id !== filters.rule) return false;
    if (filters.folder && !inFolder(finding, filters.folder)) return false;
    if (!terms.length) return true;
    const haystack = [finding.rule_id, finding.location?.path ?? "", ...words(item)].join("\n").toLowerCase();
    return terms.every((term) => haystack.includes(term));
  });
}

function inFolder(finding: Finding, folder: string): boolean {
  const paths = [finding.location?.path, ...(finding.related ?? []).map((l) => l.path)];
  return paths.some((path) => path !== undefined && (folder === "." || path.startsWith(`${folder}/`)));
}

/** How many findings of each severity, area and rule: the numbers next to each choice. */
export function counts(findings: Indexed[]): {
  severities: Map<Severity, number>;
  areas: Map<Area, number>;
  rules: Map<string, number>;
} {
  const severities = new Map<Severity, number>();
  const areas = new Map<Area, number>();
  const rules = new Map<string, number>();
  for (const { finding } of findings) {
    severities.set(finding.severity, (severities.get(finding.severity) ?? 0) + 1);
    const area = areaOf(finding.rule_id);
    areas.set(area, (areas.get(area) ?? 0) + 1);
    rules.set(finding.rule_id, (rules.get(finding.rule_id) ?? 0) + 1);
  }
  return { severities, areas, rules };
}

/** The folders with findings, one and two levels deep, for the folder filter. */
export function folders(findings: Indexed[]): string[] {
  const found = new Set<string>();
  for (const { finding } of findings) {
    const parts = (finding.location?.path ?? "").split("/").slice(0, -1);
    if (parts[0]) found.add(parts[0]);
    if (parts[1]) found.add(`${parts[0]}/${parts[1]}`);
  }
  return [...found].sort();
}

/** The filters written in the address: ``severity=high,medium&area=code&rule=…&folder=…&q=…``. */
export function readFilters(search: string): Filters {
  const params = new URLSearchParams(search);
  const severities = (params.get("severity") ?? "")
    .split(",")
    .filter((s): s is Severity => (SEVERITIES as readonly string[]).includes(s));
  const area = params.get("area");
  return {
    severities: SEVERITIES.filter((s) => severities.includes(s)),
    area: (AREAS as readonly string[]).includes(area ?? "") ? (area as Area) : null,
    rule: params.get("rule") || null,
    folder: params.get("folder") || null,
    text: params.get("q") ?? "",
  };
}

/** ``search`` with the filters in it; the other parameters (the analysis, the tab) stay. */
export function writeFilters(search: string, filters: Filters): string {
  const params = new URLSearchParams(search);
  const set = (name: string, value: string | null) => {
    if (value) params.set(name, value);
    else params.delete(name);
  };
  set("severity", SEVERITIES.filter((s) => filters.severities.includes(s)).join(","));
  set("area", filters.area);
  set("rule", filters.rule);
  set("folder", filters.folder);
  set("q", filters.text.trim() ? filters.text : null);
  const text = params.toString();
  return text ? `?${text}` : "";
}
