import { describe, expect, it } from "vitest";
import {
  autoGroups,
  blastRadius,
  churn,
  folder,
  isTestPath,
  layerMatcher,
  layerOf,
  MAX_GROUPS,
  model,
  OPEN_LIMIT,
  step,
  topFolders,
  visible,
} from "./graph";
import type { Layer, Report } from "./report.gen";

function report(edges: [string, string][], extra: string[] = []): Report {
  const nodes = [...new Set([...edges.flat(), ...extra])].sort();
  return {
    graph: {
      nodes,
      edges: edges.map(([source, target]) => ({ source, target, imports: [] })),
      external: [],
    },
  } as unknown as Report;
}

describe("paths", () => {
  it("are cut to folders and recognized as tests as in Python", () => {
    expect(folder("a/b/c.py", 1)).toBe("a");
    expect(folder("c.py", 1)).toBe(".");
    expect(["tests/a.py", "src/test_a.py", "a.spec.ts", "x_spec.rb", "src/a.py"].map(isTestPath)).toEqual([
      true,
      true,
      true,
      true,
      false,
    ]);
  });
});

describe("groups", () => {
  it("open the folder with the most imports while they fit", () => {
    const paths = ["src/a/x.py", "src/b/y.py", "tests/c/z.py", "main.py"];
    const degrees = new Map([["src/a/x.py", 3], ["src/b/y.py", 1]]);
    const groups = autoGroups(paths, degrees);
    expect(groups.get("src/a/x.py")).toBe("src/a");
    expect(groups.get("tests/c/z.py")).toBe("tests");
    expect(groups.get("main.py")).toBe(".");
  });

  it("never pass the limit", () => {
    const paths = Array.from({ length: 50 }, (_, i) => `src/m${i}/f.py`);
    const groups = autoGroups(paths, new Map());
    expect(new Set(groups.values()).size).toBeLessThanOrEqual(MAX_GROUPS);
  });
});

describe("layers", () => {
  it("match like config.matcher", () => {
    expect(layerMatcher(["app/models"]).test("app/models/user.rb")).toBe(true);
    expect(layerMatcher(["app/*.rb"]).test("app/x/user.rb")).toBe(false);
    expect(layerMatcher(["**/views"]).test("a/b/views/x.html")).toBe(true);
    expect(layerMatcher(["**/views"]).test("views/x.html")).toBe(true);
    const layers: Layer[] = [
      { name: "web", paths: ["app/controllers"] },
      { name: "data", paths: ["app/models/"] },
    ];
    expect(layerOf("app/models/a.rb", layers)).toBe(1);
    expect(layerOf("lib/a.rb", layers)).toBeNull();
  });
});

describe("the graph", () => {
  const edges: [string, string][] = [
    ["a/x.py", "b/y.py"],
    ["a/z.py", "b/y.py"],
    ["b/y.py", "c/w.py"],
  ];

  it("shows every file of a small project", () => {
    const m = model(report(edges));
    expect(m.large).toBe(false);
    const { nodes, links } = visible(m, new Set());
    expect(nodes.map((n) => n.kind)).toEqual(["file", "file", "file", "file"]);
    expect(links).toHaveLength(3);
  });

  it("closes the folders of a large one, adding up the imports", () => {
    const extra = Array.from({ length: OPEN_LIMIT }, (_, i) => `d/f${i}.py`);
    const m = model(report(edges, extra));
    expect(m.large).toBe(true);
    const closed = visible(m, new Set());
    expect(closed.nodes.every((n) => n.kind === "group")).toBe(true);
    expect(closed.links).toContainEqual({ source: "group:a", target: "group:b", weight: 2 });
    const opened = visible(m, new Set(["a"]));
    expect(opened.links).toContainEqual({ source: "a/x.py", target: "group:b", weight: 1 });
    expect(topFolders(m)[0]).toBe("d");
  });

  it("reaches every file that depends on one, with its distance", () => {
    const m = model(report([...edges, ["c/w.py", "a/x.py"]]));
    expect(Object.fromEntries(blastRadius(m, "c/w.py"))).toEqual({
      "c/w.py": 0,
      "b/y.py": 1,
      "a/x.py": 2,
      "a/z.py": 2,
    });
    expect(blastRadius(m, "a/z.py").size).toBe(1);
  });
});

describe("churn", () => {
  it("has steps from the quantiles", () => {
    const files = Array.from({ length: 100 }, (_, i) => ({ path: `f${i}`, commits: i + 1 }));
    const { commits, steps } = churn({ history: { files } } as unknown as Report);
    expect(commits.get("f0")).toBe(1);
    expect(steps).toEqual([51, 76, 91, 98]);
    expect([0, 1, 60, 99, 100].map((v) => step(v, steps))).toEqual([0, 1, 2, 5, 5]);
  });
});
