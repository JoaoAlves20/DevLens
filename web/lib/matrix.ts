// The dependency matrix (Day 17, D-124): the folders of the graph in rows and columns, and in each
// cell the imports from the folder of the row to the folder of the column. Pure functions, tested
// in matrix.test.ts; components/Matrix.tsx draws the result.
import type { Model } from "./graph";
import type { Cycle, Report } from "./report.gen";

export interface Matrix {
  /** The folders of the graph (auto_groups), ``.`` first, then by path. */
  groups: string[];
  /** counts[row][column]: imports from files of ``row`` to files of ``column``. */
  counts: number[][];
  /** Imports that are part of an import cycle of the report (``architecture.cycle``), between
   * two folders or inside one. */
  tangled: boolean[][];
  /** Where the colour of a cell gets stronger, from the imports between different folders. */
  steps: number[];
}

/** The cycles of the report and its type-only imports, which cycles leave out (D-064). */
export function cyclesOf(report: Report): { cycles: Cycle[]; typeOnly: Set<string> } {
  const typeOnly = new Set(
    (report.graph?.edges ?? [])
      .filter((e) => e.imports.length > 0 && e.imports.every((i) => i.type_only))
      .map((e) => `${e.source}\n${e.target}`),
  );
  return { cycles: report.architecture?.cycles ?? [], typeOnly };
}

export function matrix(m: Model, cycles: Cycle[] = [], typeOnly: Set<string> = new Set()): Matrix {
  const groups = [...new Set(m.groups.values())].sort((a, b) =>
    a === "." ? -1 : b === "." ? 1 : a < b ? -1 : a > b ? 1 : 0,
  );
  const index = new Map(groups.map((g, i) => [g, i]));
  const counts = groups.map(() => groups.map(() => 0));
  for (const [source, targets] of m.imports) {
    const row = index.get(m.groups.get(source) ?? "");
    if (row === undefined) continue;
    for (const target of targets) {
      const column = index.get(m.groups.get(target) ?? "");
      if (column !== undefined) (counts[row] as number[])[column] = (counts[row]?.[column] ?? 0) + 1;
    }
  }
  // Folders are not a cycle because one imports another and back: a package often has files
  // above and below its subfolders. Only the imports of an actual cycle of files are marked.
  const cycle = new Map<string, number>();
  cycles.forEach((c, i) => c.files.forEach((file) => cycle.set(file, i)));
  const tangled = groups.map(() => groups.map(() => false));
  for (const [source, targets] of m.imports) {
    const row = index.get(m.groups.get(source) ?? "");
    const own = cycle.get(source);
    if (row === undefined || own === undefined) continue;
    for (const target of targets) {
      const column = index.get(m.groups.get(target) ?? "");
      if (column !== undefined && cycle.get(target) === own && !typeOnly.has(`${source}\n${target}`)) {
        (tangled[row] as boolean[])[column] = true;
      }
    }
  }
  const values = counts
    .flatMap((cells, row) => cells.filter((count, column) => row !== column && count > 0))
    .sort((a, b) => a - b);
  const at = (q: number) => values[Math.min(values.length - 1, Math.floor(q * values.length))] ?? 0;
  // Quantiles, as for the changes in the graph: a few heavy cells do not leave the rest pale.
  const steps = [...new Set([at(0.5), at(0.75), at(0.9)])].filter((v) => v > 0);
  return { groups, counts, tangled, steps };
}

/** 0 for no imports, then 1 to 4. */
export function strength(count: number, steps: number[]): number {
  return count <= 0 ? 0 : 1 + steps.filter((s) => count > s).length;
}

/** The imports behind one cell: which file imports which. */
export function pairs(m: Model, from: string, to: string): { source: string; target: string }[] {
  const found: { source: string; target: string }[] = [];
  for (const [source, targets] of m.imports) {
    if (m.groups.get(source) !== from) continue;
    for (const target of targets) {
      if (m.groups.get(target) === to) found.push({ source, target });
    }
  }
  return found.sort((a, b) => compare(a.source, b.source) || compare(a.target, b.target));
}

/** Whether the folder of the explorer ``folder`` is, holds or is inside the folder ``group``. */
export function covers(folder: string, group: string): boolean {
  return folder === "." || group === folder || group.startsWith(`${folder}/`) || (group !== "." && folder.startsWith(`${group}/`));
}

function compare(a: string, b: string): number {
  return a < b ? -1 : a > b ? 1 : 0;
}
