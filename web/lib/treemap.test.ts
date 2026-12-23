import { describe, expect, it } from "vitest";
import type { Report } from "./report.gen";
import { complexitySteps, crumbs, HEADER, layout, leaves, nest, rootFor, type Leaf } from "./treemap";

function leaf(path: string, lines: number): Leaf {
  return { path, lines, language: "Python", complexity: 0, commits: 0, findings: 0, worst: null };
}

describe("the files of the treemap", () => {
  const report = {
    files: [
      { path: "src/a.py", size_bytes: 1, status: "analyzed", language: "Python", lines: { code: 40, comment: 0, blank: 0 },
        functions: [{ name: "f", line: 1, end_line: 9, code_lines: 8, complexity: 7 }, { name: "g", line: 10, end_line: 30, code_lines: 20, complexity: 23 }] },
      { path: "docs/index.md", size_bytes: 1, status: "analyzed", language: "Markdown", lines: { code: 10, comment: 0, blank: 0 } },
      { path: "package-lock.json", size_bytes: 1, status: "analyzed", language: "JSON", lines: { code: 9000, comment: 0, blank: 0 } },
      { path: "src/empty.py", size_bytes: 1, status: "analyzed", language: "Python", lines: { code: 0, comment: 3, blank: 0 } },
    ],
    structure: {
      languages: [
        { name: "Python", type: "programming" },
        { name: "Markdown", type: "prose" },
        { name: "JSON", type: "data" },
      ],
    },
    history: { files: [{ path: "src/a.py", commits: 12 }] },
    findings: [
      { rule_id: "code.complex-function", severity: "medium", message: "", location: { path: "src/a.py" } },
      { rule_id: "history.hotspot", severity: "low", message: "", location: { path: "src/a.py" } },
      { rule_id: "structure.missing-license", severity: "high", message: "" },
    ],
  } as unknown as Report;

  it("are program and markup code with its numbers", () => {
    expect(leaves(report)).toEqual([
      { path: "src/a.py", lines: 40, language: "Python", complexity: 23, commits: 12, findings: 2, worst: "medium" },
    ]);
  });

  it("use the limits of code.complex-function for the colours", () => {
    expect(complexitySteps(report)).toEqual([5, 10, 20, 40]);
    const strict = { ...report, configuration: { thresholds: { complex_function: { medium: 15, high: 30 } } } } as Report;
    expect(complexitySteps(strict)).toEqual([5, 10, 15, 30]);
  });
});

describe("nesting", () => {
  const files = [
    leaf("src/main/java/App.java", 300),
    leaf("src/main/java/util/Strings.java", 100),
    leaf("README.md", 20),
    leaf("lib/x.py", 50),
  ];

  it("puts the files in their folders and joins chains of single folders", () => {
    const tree = nest(files, ".");
    expect(tree.children.map((c) => [c.name, c.path])).toEqual([
      ["src/main/java", "src/main/java"],
      ["README.md", "README.md"],
      ["lib", "lib"],
    ]);
    const java = tree.children[0];
    expect(java?.children.map((c) => c.path)).toEqual(["src/main/java/App.java", "src/main/java/util"]);
  });

  it("starts from a folder", () => {
    const tree = nest(files, "src/main/java");
    expect(tree.children.map((c) => c.path)).toEqual(["src/main/java/App.java", "src/main/java/util"]);
    expect(nest(files, "nowhere").children).toEqual([]);
  });

  it("finds the folder of a file and the trail to it", () => {
    expect(rootFor(files, "src/main/java/util")).toBe("src/main/java/util");
    expect(rootFor(files, "src/main/java/util/Strings.java")).toBe("src/main/java/util");
    expect(rootFor(files, "README.md")).toBe(".");
    expect(crumbs("a/b/c")).toEqual([".", "a", "a/b", "a/b/c"]);
    expect(crumbs(".")).toEqual(["."]);
  });
});

describe("the layout", () => {
  it("gives each file an area in proportion to its lines, inside its folder", () => {
    const boxes = layout(nest([leaf("a/x.py", 300), leaf("a/y.py", 100), leaf("b.py", 400)], "."), 800, 400);
    const at = (path: string) => boxes.find((b) => b.path === path);
    const area = (path: string) => {
      const b = at(path);
      return b ? (b.x1 - b.x0) * (b.y1 - b.y0) : 0;
    };
    expect(boxes.map((b) => b.path).sort()).toEqual(["a", "a/x.py", "a/y.py", "b.py"]);
    expect(at("a")?.leaf).toBeNull();
    expect(at("a")?.lines).toBe(400);
    expect(at("b.py")?.depth).toBe(1);
    expect(at("a/x.py")?.depth).toBe(2);
    // The folder has its band for the name, and the files are inside it.
    const folder = at("a");
    const file = at("a/x.py");
    expect(file && folder && file.y0 >= folder.y0 + HEADER).toBe(true);
    expect(area("a/x.py") / area("a/y.py")).toBeCloseTo(3, 0);
    for (const b of boxes) {
      expect(b.x0).toBeGreaterThanOrEqual(0);
      expect(b.y1).toBeLessThanOrEqual(400);
    }
  });

  it("is the same every time", () => {
    const files = Array.from({ length: 60 }, (_, i) => leaf(`d${i % 7}/f${i}.py`, 10 + ((i * 37) % 90)));
    expect(layout(nest(files, "."), 640, 480)).toEqual(layout(nest([...files].reverse(), "."), 640, 480));
  });
});
