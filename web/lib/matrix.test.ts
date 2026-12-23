import { describe, expect, it } from "vitest";
import type { Model } from "./graph";
import { covers, matrix, pairs, strength } from "./matrix";

/** A model with the given groups and imports. */
function model(groups: Record<string, string>, imports: [string, string][]): Model {
  const m: Model = {
    groups: new Map(Object.entries(groups)),
    importers: new Map(Object.keys(groups).map((p) => [p, []])),
    imports: new Map(Object.keys(groups).map((p) => [p, []])),
    large: false,
  };
  for (const [source, target] of imports) {
    m.imports.get(source)?.push(target);
    m.importers.get(target)?.push(source);
  }
  return m;
}

const GROUPS = {
  "main.py": ".",
  "api/a.py": "api",
  "api/b.py": "api",
  "core/c.py": "core",
  "core/d.py": "core",
  "db/e.py": "db",
  "web/f.py": "web",
};

describe("the matrix", () => {
  it("counts the imports from the folder of the row to the folder of the column", () => {
    const m = matrix(
      model(GROUPS, [
        ["main.py", "api/a.py"],
        ["api/a.py", "core/c.py"],
        ["api/b.py", "core/c.py"],
        ["api/a.py", "api/b.py"],
        ["core/c.py", "db/e.py"],
      ]),
    );
    expect(m.groups).toEqual([".", "api", "core", "db", "web"]);
    expect(m.counts).toEqual([
      [0, 1, 0, 0, 0],
      [0, 1, 2, 0, 0],
      [0, 0, 0, 1, 0],
      [0, 0, 0, 0, 0],
      [0, 0, 0, 0, 0],
    ]);
    expect(m.tangled.flat().some(Boolean)).toBe(false);
  });

  it("marks only the imports of an import cycle of files, not folders that import each other", () => {
    const m = model(GROUPS, [
      // api and core import each other, but no file reaches itself: no cycle.
      ["api/a.py", "core/c.py"],
      ["core/d.py", "api/b.py"],
      // A cycle of three files in three folders, one import of it only for types.
      ["core/c.py", "db/e.py"],
      ["db/e.py", "web/f.py"],
      ["web/f.py", "core/c.py"],
      // A cycle inside one folder.
      ["api/a.py", "api/b.py"],
      ["api/b.py", "api/a.py"],
    ]);
    const cycles = [
      { files: ["core/c.py", "db/e.py", "web/f.py"], shortest: [] },
      { files: ["api/a.py", "api/b.py"], shortest: [] },
    ];
    const found = matrix(m, cycles, new Set(["web/f.py\ncore/c.py"]));
    const at = (from: string, to: string) => found.tangled[found.groups.indexOf(from)]?.[found.groups.indexOf(to)];
    expect(at("api", "core")).toBe(false);
    expect(at("core", "api")).toBe(false);
    expect(at("core", "db")).toBe(true);
    expect(at("db", "web")).toBe(true);
    expect(at("web", "core")).toBe(false);
    expect(at("api", "api")).toBe(true);
    expect(matrix(m).tangled.flat().some(Boolean)).toBe(false);
  });

  it("makes the colour stronger by quantiles", () => {
    expect(strength(0, [2, 5])).toBe(0);
    expect(strength(1, [2, 5])).toBe(1);
    expect(strength(3, [2, 5])).toBe(2);
    expect(strength(9, [2, 5])).toBe(3);
  });

  it("lists the imports behind a cell", () => {
    const m = model(GROUPS, [
      ["api/b.py", "core/c.py"],
      ["api/a.py", "core/d.py"],
      ["api/a.py", "core/c.py"],
      ["core/c.py", "api/a.py"],
    ]);
    expect(pairs(m, "api", "core")).toEqual([
      { source: "api/a.py", target: "core/c.py" },
      { source: "api/a.py", target: "core/d.py" },
      { source: "api/b.py", target: "core/c.py" },
    ]);
  });

  it("knows which folders of the explorer a folder of the graph belongs to", () => {
    expect(covers(".", "api")).toBe(true);
    expect(covers("src", "src/api")).toBe(true);
    expect(covers("src/api/v1", "src/api")).toBe(true);
    expect(covers("src/ap", "src/api")).toBe(false);
  });
});
