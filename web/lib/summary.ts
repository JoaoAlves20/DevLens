// What the dashboard shows, computed from the report. Pure functions, tested in summary.test.ts.
import type { Word } from "./i18n";
import type { DirectoryStats, Finding, Location, Report, Source } from "./report.gen";

export type Tone = "good" | "fair" | "poor" | "none";

/** src/devlens/health.py: GRADES. */
const GRADES: [number, string][] = [
  [90, "A"],
  [80, "B"],
  [65, "C"],
  [50, "D"],
  [0, "E"],
];

export function gradeOf(score: number): string {
  return GRADES.find(([lowest]) => score >= lowest)?.[1] ?? "E";
}

/** As in the HTML report: A and B are good, C and D fair, E poor. */
export function tone(score: number | null | undefined): Tone {
  if (score === null || score === undefined) return "none";
  const grade = gradeOf(score);
  return grade === "A" || grade === "B" ? "good" : grade === "E" ? "poor" : "fair";
}

export const SEVERITIES = ["critical", "high", "medium", "low", "info"] as const;
export type Severity = (typeof SEVERITIES)[number];

export interface Indexed {
  finding: Finding;
  /** Its place in report.findings, which the translations follow. */
  index: number;
}

/** Most severe first, then by rule and message, as in the other reports. */
export function bySeverity(findings: Finding[]): Indexed[] {
  return findings
    .map((finding, index) => ({ finding, index }))
    .sort(
      (a, b) =>
        SEVERITIES.indexOf(a.finding.severity) - SEVERITIES.indexOf(b.finding.severity) ||
        compare(a.finding.rule_id, b.finding.rule_id) ||
        compare(a.finding.message, b.finding.message),
    );
}

function compare(a: string, b: string): number {
  return a < b ? -1 : a > b ? 1 : 0;
}

export interface Tile {
  word: Word;
  value: number;
  percent?: boolean;
}

/** The main numbers, only those the analysis measured. */
export function tiles(report: Report): Tile[] {
  const found: Tile[] = [{ word: "files", value: report.totals.files }];
  if (report.structure) found.push({ word: "codeLines", value: report.structure.lines.code });
  const functions = report.files.reduce((sum, file) => sum + (file.functions?.length ?? 0), 0);
  if (functions) found.push({ word: "functions", value: functions });
  const packages = report.dependencies?.packages ?? [];
  if (packages.length) {
    found.push({ word: "packages", value: packages.length });
    const status = report.dependencies?.vulnerabilities.status;
    if (status === "complete" || status === "partial") {
      const vulnerable = packages.filter((p) => (p.vulnerabilities ?? []).length > 0).length;
      found.push({ word: "vulnerable", value: vulnerable });
    }
  }
  if (report.architecture?.files.length) {
    found.push({ word: "cycles", value: report.architecture.cycles.length });
  }
  if (report.duplication?.compared_lines) {
    found.push({ word: "repeated", value: report.duplication.ratio, percent: true });
  }
  if (report.history && report.history.status !== "failed") {
    found.push({ word: "commits", value: report.history.commits });
  }
  return found;
}

export interface Share {
  name: string;
  lines: number;
  share: number;
}

/** Program and markup languages by lines of code: the largest ones, then the rest together
 * under ``null``. */
export function languageShares(report: Report, shown = 5): (Share & { other?: true })[] {
  const languages = (report.structure?.languages ?? [])
    .filter((l) => (l.type === "programming" || l.type === "markup") && l.lines.code > 0)
    .sort((a, b) => b.lines.code - a.lines.code || compare(a.name, b.name));
  const total = languages.reduce((sum, l) => sum + l.lines.code, 0);
  if (!total) return [];
  const main = languages.length > shown + 1 ? languages.slice(0, shown) : languages;
  const rest = languages.slice(main.length).reduce((sum, l) => sum + l.lines.code, 0);
  const shares = main.map((l) => ({ name: l.name, lines: l.lines.code, share: l.lines.code / total }));
  return rest ? [...shares, { name: "", lines: rest, share: rest / total, other: true }] : shares;
}

export interface Folder extends DirectoryStats {
  name: string;
  children: Folder[];
}

/** The flat list of the report as a tree; the root is ``.``. */
export function folderTree(directories: DirectoryStats[]): Folder | null {
  const nodes = new Map<string, Folder>();
  for (const directory of directories) {
    const name = directory.path === "." ? "" : (directory.path.split("/").pop() ?? "");
    nodes.set(directory.path, { ...directory, name, children: [] });
  }
  const root = nodes.get(".");
  if (!root) return null;
  for (const [path, node] of nodes) {
    if (path === ".") continue;
    const cut = path.lastIndexOf("/");
    const parent = nodes.get(cut < 0 ? "." : path.slice(0, cut));
    parent?.children.push(node);
  }
  for (const node of nodes.values()) {
    node.children.sort((a, b) => b.code_lines - a.code_lines || compare(a.name, b.name));
  }
  return root;
}

/** ``owner/repo``, or the name of a local folder. */
export function displayName(source: Source): string {
  if (source.kind === "remote") {
    try {
      return new URL(source.location).pathname.replace(/^\/+|\/+$/g, "").replace(/\.git$/, "");
    } catch {
      return source.location;
    }
  }
  const parts = source.location.split(/[\\/]/).filter(Boolean);
  return parts.at(-1) ?? "repository";
}

const BLOB: Record<string, string> = { "github.com": "blob", "gitlab.com": "-/blob" };

export function webUrl(source: Source): string | null {
  if (source.kind !== "remote" || !source.location.startsWith("https://")) return null;
  return source.location.replace(/\/$/, "").replace(/\.git$/, "");
}

/** The file and line on GitHub or GitLab, at the analyzed commit. */
export function fileUrl(source: Source, location: Location): string | null {
  const base = webUrl(source);
  if (!base || !source.commit) return null;
  const blob = BLOB[new URL(base).hostname];
  if (!blob) return null;
  const path = location.path.split("/").map(encodeURIComponent).join("/");
  return `${base}/${blob}/${source.commit}/${path}${location.line ? `#L${location.line}` : ""}`;
}

export function place(location: Location): string {
  return location.line ? `${location.path}:${location.line}` : location.path;
}

export function bytes(size: number, n: (value: number, options?: Intl.NumberFormatOptions) => string) {
  const units = ["B", "KB", "MB", "GB"];
  let value = size;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${n(value, { maximumFractionDigits: unit ? 1 : 0 })} ${units[unit]}`;
}
