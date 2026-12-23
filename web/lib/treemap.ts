// The treemap of the code (Day 17, D-122, D-123): every file of program or markup code is a
// rectangle sized by its lines of code, nested by folder. Pure functions, tested in treemap.test.ts;
// components/Treemap.tsx draws the result.
import { hierarchy, treemap, treemapSquarify } from "d3-hierarchy";
import type { Report } from "./report.gen";
import { SEVERITIES, type Severity } from "./summary";

export type Paint = "complexity" | "churn" | "findings" | "language";

export interface Leaf {
  path: string;
  lines: number;
  language: string;
  /** Complexity of its most complex function; 0 without functions. */
  complexity: number;
  /** Commits in the period of the history. */
  commits: number;
  findings: number;
  /** Severity of its worst finding. */
  worst: Severity | null;
}

/** The files drawn: program and markup code, as in the language bar and the health score. */
export function leaves(report: Report): Leaf[] {
  const kinds = new Map((report.structure?.languages ?? []).map((l) => [l.name, l.type]));
  const commits = new Map((report.history?.files ?? []).map((f) => [f.path, f.commits]));
  const worst = new Map<string, Severity>();
  const count = new Map<string, number>();
  for (const finding of report.findings ?? []) {
    const path = finding.location?.path;
    if (!path) continue;
    count.set(path, (count.get(path) ?? 0) + 1);
    const known = worst.get(path);
    if (!known || SEVERITIES.indexOf(finding.severity) < SEVERITIES.indexOf(known)) worst.set(path, finding.severity);
  }
  const found: Leaf[] = [];
  for (const file of report.files) {
    const kind = file.language ? kinds.get(file.language) : undefined;
    if (!file.language || !file.lines?.code || (kind !== "programming" && kind !== "markup")) continue;
    found.push({
      path: file.path,
      lines: file.lines.code,
      language: file.language,
      complexity: Math.max(0, ...(file.functions ?? []).map((f) => f.complexity)),
      commits: commits.get(file.path) ?? 0,
      findings: count.get(file.path) ?? 0,
      worst: worst.get(file.path) ?? null,
    });
  }
  return found;
}

export interface Branch {
  /** What is written on it: a folder with a single folder inside is named by both (``src/main``). */
  name: string;
  path: string;
  children: Branch[];
  leaf?: Leaf;
}

/** The files under ``root`` (``.`` for all of them) as a tree of folders. */
export function nest(files: Leaf[], root: string): Branch {
  const prefix = root === "." ? "" : `${root}/`;
  const top: Branch = { name: root, path: root, children: [] };
  const folders = new Map<string, Branch>([[root, top]]);
  for (const file of files) {
    if (!file.path.startsWith(prefix)) continue;
    const parts = file.path.slice(prefix.length).split("/");
    let parent = top;
    let path = root;
    for (const part of parts.slice(0, -1)) {
      path = path === "." ? part : `${path}/${part}`;
      let next = folders.get(path);
      if (!next) {
        next = { name: part, path, children: [] };
        folders.set(path, next);
        parent.children.push(next);
      }
      parent = next;
    }
    parent.children.push({ name: parts[parts.length - 1] ?? file.path, path: file.path, children: [], leaf: file });
  }
  // A chain of folders with nothing else in them (src/main/java) is one box, not boxes in boxes.
  const squeeze = (branch: Branch): Branch => {
    branch.children = branch.children.map(squeeze);
    const only = branch.children[0];
    if (!branch.leaf && branch.children.length === 1 && only && !only.leaf) {
      return { ...only, name: `${branch.name}/${only.name}` };
    }
    return branch;
  };
  top.children = top.children.map(squeeze);
  return top;
}

/** Height of the band with the name of a folder. */
export const HEADER = 18;

export interface Box {
  path: string;
  name: string;
  leaf: Leaf | null;
  /** 1 for what is directly in the root. */
  depth: number;
  lines: number;
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

/** Squarified rectangles in a ``width`` × ``height`` area, largest first; nothing below a pixel. */
export function layout(tree: Branch, width: number, height: number): Box[] {
  const root = hierarchy(tree, (b) => (b.children.length ? b.children : null))
    .sum((b) => b.leaf?.lines ?? 0)
    .sort((a, b) => (b.value ?? 0) - (a.value ?? 0) || compare(a.data.path, b.data.path));
  const laid = treemap<Branch>()
    .tile(treemapSquarify)
    .size([width, height])
    .paddingOuter(3)
    .paddingTop((node) => (node.depth === 0 ? 3 : HEADER))
    .paddingInner(2)
    .round(true)(root);
  return laid
    .descendants()
    .filter((node) => node.depth > 0 && node.x1 - node.x0 >= 1 && node.y1 - node.y0 >= 1)
    .map((node) => ({
      path: node.data.path,
      name: node.data.name,
      leaf: node.data.leaf ?? null,
      depth: node.depth,
      lines: node.value ?? 0,
      x0: node.x0,
      y0: node.y0,
      x1: node.x1,
      y1: node.y1,
    }));
}

/** The folders from the project to ``path``: what the trail above the treemap shows. */
export function crumbs(path: string): string[] {
  if (path === ".") return ["."];
  const parts = path.split("/");
  return [".", ...parts.map((_, i) => parts.slice(0, i + 1).join("/"))];
}

/** Where the treemap of ``files`` shows ``path``: the deepest folder above it that holds code. */
export function rootFor(files: Leaf[], path: string): string {
  for (let folder = path; folder !== "."; ) {
    if (files.some((f) => f.path.startsWith(`${folder}/`))) return folder;
    const cut = folder.lastIndexOf("/");
    folder = cut < 0 ? "." : folder.slice(0, cut);
  }
  return ".";
}

/** Bands of complexity: up to 5, 10, the medium and the high limits of
 * ``code.complex-function`` (20 and 40 by default), and above. */
export function complexitySteps(report: Report): number[] {
  const given = report.configuration?.thresholds?.complex_function;
  return [5, 10, given?.medium ?? 20, given?.high ?? 40];
}

function compare(a: string, b: string): number {
  return a < b ? -1 : a > b ? 1 : 0;
}
