import { describe, expect, it } from "vitest";
import { translate, step } from "./i18n";
import type { Finding, Report } from "./report.gen";
import {
  bySeverity,
  bytes,
  displayName,
  fileUrl,
  folderTree,
  gradeOf,
  languageShares,
  tiles,
  tone,
} from "./summary";

function report(changes: Partial<Report> = {}): Report {
  return {
    schema_version: "1.9",
    tool: { name: "devlens", version: "0" },
    generated_at: "2026-12-22T00:00:00Z",
    source: { kind: "remote", location: "https://github.com/a/b", commit: "abc", branch: "main" },
    limits: { max_repo_bytes: 1, max_files: 1, timeout_seconds: 1, max_file_bytes: 1 },
    totals: { files: 3, bytes: 10, skipped: 0 },
    files: [],
    skipped: [],
    findings: [],
    ...changes,
  } as Report;
}

const finding = (severity: Finding["severity"], rule_id: string): Finding => ({
  rule_id,
  severity,
  message: "m",
  related: [],
});

describe("scores", () => {
  it("uses the grades of health.py", () => {
    expect([90, 89, 80, 65, 64, 50, 49].map(gradeOf)).toEqual(["A", "B", "B", "C", "D", "D", "E"]);
    expect([95, 70, 10, null].map(tone)).toEqual(["good", "fair", "poor", "none"]);
  });
});

describe("findings", () => {
  it("are sorted by severity and keep their index", () => {
    const sorted = bySeverity([
      finding("low", "b.x"),
      finding("critical", "a.x"),
      finding("low", "a.x"),
    ]);
    expect(sorted.map((f) => f.index)).toEqual([1, 2, 0]);
  });
});

describe("numbers", () => {
  it("show only what was measured", () => {
    expect(tiles(report()).map((t) => t.word)).toEqual(["files"]);
    const history = { status: "failed", commits: 0 } as Report["history"];
    expect(tiles(report({ history })).map((t) => t.word)).toEqual(["files"]);
  });

  it("show bytes in the language of the page", () => {
    const pt = (value: number, options?: Intl.NumberFormatOptions) =>
      value.toLocaleString("pt-BR", options);
    expect(bytes(1536, pt)).toBe("1,5 KB");
    expect(bytes(12, pt)).toBe("12 B");
  });
});

describe("languages", () => {
  const language = (name: string, code: number, type = "programming") => ({
    name,
    type,
    files: 1,
    lines: { code, comment: 0, blank: 0 },
  });
  const structure = (languages: ReturnType<typeof language>[]) =>
    ({ languages }) as unknown as Report["structure"];

  it("fold the smallest into one share", () => {
    const many = ["a", "b", "c", "d", "e", "f", "g"].map((name, i) => language(name, 70 - i * 10));
    const shares = languageShares(report({ structure: structure(many) }));
    expect(shares.map((s) => s.name)).toEqual(["a", "b", "c", "d", "e", ""]);
    expect(shares.at(-1)?.lines).toBe(30);
    expect(shares.reduce((sum, s) => sum + s.share, 0)).toBeCloseTo(1);
  });

  it("never fold a single language, and leave data and prose out", () => {
    const six = ["a", "b", "c", "d", "e", "f"].map((name) => language(name, 10));
    expect(languageShares(report({ structure: structure(six) }))).toHaveLength(6);
    const prose = [language("Markdown", 50, "prose")];
    expect(languageShares(report({ structure: structure(prose) }))).toEqual([]);
  });
});

describe("folders", () => {
  it("become a tree, largest first", () => {
    const folder = (path: string, code_lines: number) => ({ path, files: 1, bytes: 1, code_lines });
    const root = folderTree([folder(".", 9), folder("a", 1), folder("b", 8), folder("b/c", 8)]);
    expect(root?.children.map((c) => c.name)).toEqual(["b", "a"]);
    expect(root?.children[0]?.children[0]?.path).toBe("b/c");
    expect(folderTree([])).toBeNull();
  });
});

describe("places", () => {
  it("name and link the source", () => {
    const remote = report().source;
    expect(displayName(remote)).toBe("a/b");
    expect(displayName({ kind: "local", location: "C:\\work\\project\\" })).toBe("project");
    expect(fileUrl(remote, { path: "src/a b.py", line: 3 })).toBe(
      "https://github.com/a/b/blob/abc/src/a%20b.py#L3",
    );
    expect(fileUrl({ ...remote, location: "https://example.com/a/b" }, { path: "x" })).toBeNull();
  });
});

describe("words", () => {
  it("fill values and translate the steps", () => {
    expect(translate("pt", "grade", { grade: "B" })).toBe("Conceito B");
    expect(step("pt", "Cloning https://x")).toBe("Clonando https://x");
    expect(step("pt", "Something new")).toBe("Something new");
  });
});
