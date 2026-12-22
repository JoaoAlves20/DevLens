// The model of the dependency graph: groups, visible nodes, blast radius and colours (Day 16).
// Pure functions, tested in graph.test.ts; components/Graph.tsx draws the result.
import type { Layer, Report } from "./report.gen";

/** Up to this many files every file is a node; above it, folders start closed (D-119). */
export const OPEN_LIMIT = 400;
/** src/devlens/diagram.py: MAX_NODES. */
export const MAX_GROUPS = 30;

const TEST_DIRS = new Set(["test", "tests", "spec", "specs", "__tests__", "testing"]);
const TEST_FILE =
  /(^test_.+\.py$)|(_test\.(py|go|exs?|rb)$)|(_spec\.rb$)|(\.(test|spec)\.[cm]?[jt]sx?$)|(Tests?\.(java|kt|cs|swift)$)/;

/** src/devlens/structure/hygiene.py: is_test_path. */
export function isTestPath(path: string): boolean {
  const parts = path.split("/");
  const name = parts.pop() ?? "";
  return parts.some((part) => TEST_DIRS.has(part)) || TEST_FILE.test(name);
}

/** The folder of ``path`` cut to ``depth`` levels; ``.`` for files at the root. */
export function folder(path: string, depth: number): string {
  return path.split("/").slice(0, -1).slice(0, depth).join("/") || ".";
}

/** src/devlens/diagram.py: auto_groups. Starts from the top-level folders and opens the one with
 * the most imports while there are at most MAX_GROUPS; test folders are never opened. */
export function autoGroups(paths: string[], degrees: Map<string, number>): Map<string, string> {
  const group = new Map(paths.map((path) => [path, folder(path, 1)]));
  const closed = new Set<string>();
  for (;;) {
    const sizes = new Map<string, number>();
    const imports = new Map<string, number>();
    for (const [path, name] of group) {
      sizes.set(name, (sizes.get(name) ?? 0) + 1);
      imports.set(name, (imports.get(name) ?? 0) + (degrees.get(path) ?? 0));
    }
    const order = [...sizes.keys()].sort(
      (a, b) =>
        (imports.get(b) ?? 0) - (imports.get(a) ?? 0) ||
        (sizes.get(b) ?? 0) - (sizes.get(a) ?? 0) ||
        (a < b ? -1 : a > b ? 1 : 0),
    );
    let opened = false;
    for (const name of order) {
      if (closed.has(name)) continue;
      const level = name === "." ? 0 : name.split("/").length;
      const inside = [...group].filter(([, g]) => g === name).map(([p]) => p);
      const children = new Map(inside.map((p) => [p, folder(p, level + 1)]));
      const distinct = new Set(children.values());
      if (inside.every(isTestPath) || (distinct.size === 1 && distinct.has(name))) {
        closed.add(name);
        continue;
      }
      if (sizes.size - 1 + distinct.size > MAX_GROUPS) {
        closed.add(name);
        continue;
      }
      for (const [p, g] of children) group.set(p, g);
      opened = true;
      break;
    }
    if (!opened) return group;
  }
}

/** src/devlens/config.py: matcher. ``*`` stays inside a folder, ``**`` crosses folders. */
export function layerMatcher(patterns: string[]): RegExp {
  const translate = (pattern: string) => {
    let out = "";
    for (let i = 0; i < pattern.length; ) {
      if (pattern.startsWith("**/", i)) {
        out += "(?:.*/)?";
        i += 3;
      } else if (pattern.startsWith("**", i)) {
        out += ".*";
        i += 2;
      } else if (pattern[i] === "*") {
        out += "[^/]*";
        i += 1;
      } else if (pattern[i] === "?") {
        out += "[^/]";
        i += 1;
      } else {
        out += (pattern[i] ?? "").replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
        i += 1;
      }
    }
    return `${out}(?:/.*)?$`;
  };
  const strip = (p: string) => p.replace(/^\/+|\/+$/g, "");
  return new RegExp(`^(?:${patterns.map((p) => `(?:${translate(strip(p))})`).join("|")})`);
}

export function layerOf(path: string, layers: Layer[]): number | null {
  const index = layers.findIndex((layer) => layerMatcher(layer.paths).test(path));
  return index < 0 ? null : index;
}

export interface FileNode {
  kind: "file";
  id: string;
  group: string;
  /** Top-level folder, for the colours. */
  top: string;
}

export interface GroupNode {
  kind: "group";
  id: string;
  group: string;
  top: string;
  files: number;
}

export type Node = FileNode | GroupNode;

export interface Link {
  source: string;
  target: string;
  /** Imports between the two: more than one when a side is a closed folder. */
  weight: number;
}

export interface Model {
  /** Every file of the graph and its group. */
  groups: Map<string, string>;
  /** The files that import each file. */
  importers: Map<string, string[]>;
  /** The files each file imports. */
  imports: Map<string, string[]>;
  /** Whether folders start closed. */
  large: boolean;
}

export function model(report: Report): Model {
  const nodes = report.graph?.nodes ?? [];
  const edges = report.graph?.edges ?? [];
  const degrees = new Map<string, number>();
  const importers = new Map<string, string[]>(nodes.map((n) => [n, []]));
  const imports = new Map<string, string[]>(nodes.map((n) => [n, []]));
  for (const edge of edges) {
    degrees.set(edge.source, (degrees.get(edge.source) ?? 0) + 1);
    degrees.set(edge.target, (degrees.get(edge.target) ?? 0) + 1);
    importers.get(edge.target)?.push(edge.source);
    imports.get(edge.source)?.push(edge.target);
  }
  return {
    groups: autoGroups(nodes, degrees),
    importers,
    imports,
    large: nodes.length > OPEN_LIMIT,
  };
}

/** The nodes and links to draw: every file of an open group, one node for each closed one. */
export function visible(m: Model, open: Set<string>): { nodes: Node[]; links: Link[] } {
  const idOf = new Map<string, string>();
  const nodes: Node[] = [];
  const counts = new Map<string, number>();
  for (const [, group] of m.groups) counts.set(group, (counts.get(group) ?? 0) + 1);
  const seen = new Set<string>();
  for (const [path, group] of m.groups) {
    const top = folder(path, 1);
    if (!m.large || open.has(group)) {
      idOf.set(path, path);
      nodes.push({ kind: "file", id: path, group, top });
    } else {
      const id = `group:${group}`;
      idOf.set(path, id);
      if (!seen.has(id)) {
        seen.add(id);
        nodes.push({ kind: "group", id, group, top: group === "." ? "." : group.split("/")[0] ?? ".", files: counts.get(group) ?? 0 });
      }
    }
  }
  const weights = new Map<string, Link>();
  for (const [source, targets] of m.imports) {
    for (const target of targets) {
      const a = idOf.get(source);
      const b = idOf.get(target);
      if (!a || !b || a === b) continue;
      const key = `${a}\n${b}`;
      const link = weights.get(key);
      if (link) link.weight += 1;
      else weights.set(key, { source: a, target: b, weight: 1 });
    }
  }
  return { nodes, links: [...weights.values()] };
}

/** Every file that depends on ``path``, directly or not, with its distance: what a change there
 * can reach (the blast radius of the report). */
export function blastRadius(m: Model, path: string): Map<string, number> {
  const distance = new Map<string, number>([[path, 0]]);
  let frontier = [path];
  for (let level = 1; frontier.length; level++) {
    const next: string[] = [];
    for (const file of frontier) {
      for (const importer of m.importers.get(file) ?? []) {
        if (!distance.has(importer)) {
          distance.set(importer, level);
          next.push(importer);
        }
      }
    }
    frontier = next;
  }
  return distance;
}

/** The top-level folders by number of files: the first ones get the categorical colours. */
export function topFolders(m: Model): string[] {
  const counts = new Map<string, number>();
  for (const path of m.groups.keys()) {
    const top = folder(path, 1);
    counts.set(top, (counts.get(top) ?? 0) + 1);
  }
  return [...counts].sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1)).map(([name]) => name);
}

/** Commits of each file in the period of the history; the steps of the churn colours. */
export function churn(report: Report): { commits: Map<string, number>; steps: number[] } {
  const commits = new Map((report.history?.files ?? []).map((f) => [f.path, f.commits]));
  const values = [...commits.values()].sort((a, b) => a - b);
  const at = (q: number) => values[Math.min(values.length - 1, Math.floor(q * values.length))] ?? 0;
  // Quantiles, so a few very busy files do not leave the rest in one colour.
  const steps = [...new Set([at(0.5), at(0.75), at(0.9), at(0.97)])].filter((v) => v > 0);
  return { commits, steps };
}

export function step(value: number, steps: number[]): number {
  return value <= 0 ? 0 : 1 + steps.filter((s) => value > s).length;
}
