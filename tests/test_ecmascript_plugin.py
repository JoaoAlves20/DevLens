from __future__ import annotations

import json
from pathlib import Path
from textwrap import dedent

import pytest

from devlens.code import analyze_code
from devlens.code.ecmascript import EcmaScriptPlugin, EcmaScriptResolver
from devlens.code.plugin import RawImport, Repository, Resolution
from devlens.report import (
    Dependency,
    DependencyScope,
    Ecosystem,
    FileEntry,
    FileStatus,
    ImportKind,
)

PLUGIN = EcmaScriptPlugin()


def parse(source: str, path: str = "x.ts") -> tuple[list[RawImport], dict[str, tuple[int, int]]]:
    parsed = PLUGIN.parse(path, dedent(source).encode())
    return parsed.imports, {f.name: (f.line, f.complexity) for f in parsed.functions}


def modules(source: str, path: str = "x.ts") -> list[tuple[int, str]]:
    return [(i.line, i.module) for i in parse(source, path)[0]]


# ------------------------------------------------------------------------------------- imports


@pytest.mark.parametrize("path", ["x.js", "x.ts", "x.tsx"])
def test_every_import_form_with_fixed_text(path: str) -> None:
    source = """\
        import a, { b as c } from './a';
        import './side-effect';
        export * from "./x";
        export { y } from './y';
        const r = require('./r');
        const d = await import(`./d`);
        require(name);
        import(`./${name}`);
        other('./not-an-import');
        """
    assert modules(source, path) == [
        (1, "./a"),
        (2, "./side-effect"),
        (3, "./x"),
        (4, "./y"),
        (5, "./r"),
        (6, "./d"),
    ]


def test_typescript_only_forms() -> None:
    assert modules(
        """\
        import type { T } from './types';
        import z = require('./z');
        export type { U } from './u';
        """
    ) == [(1, "./types"), (2, "./z"), (3, "./u")]


def test_type_only_imports() -> None:
    imports, _ = parse(
        """\
        import type { T } from './types';
        export type { U } from './u';
        import type Z = require('./z');
        import { type A, B } from './mixed';
        import { type C } from './inline';
        import V from './value';
        const r = require('./r');
        """
    )

    assert {i.module: i.type_only for i in imports} == {
        "./types": True,
        "./u": True,
        "./z": True,
        "./mixed": False,
        # verbatimModuleSyntax keeps this import at run time.
        "./inline": False,
        "./value": False,
        "./r": False,
    }


def test_imports_of_declaration_files_are_type_only() -> None:
    imports, _ = parse("import { A } from './a';\nconst b = require('./b');\n", "x.d.ts")

    assert [(i.module, i.type_only) for i in imports] == [("./a", True), ("./b", True)]


def test_jsx_in_javascript_and_tsx() -> None:
    source = "import A from './A';\nexport const B = () => <A x={1} />;\n"
    for path in ("x.jsx", "x.js", "x.tsx"):
        imports, functions = parse(source, path)
        assert [i.module for i in imports] == ["./A"]
        assert functions == {"B": (2, 1)}


# ----------------------------------------------------------------------------------- functions


def test_function_names() -> None:
    _, functions = parse(
        """\
        function declared() {}
        const arrow = () => {};
        const expression = function () {};
        const named = function inner() {};
        export default function () {}
        module.exports.handler = function () {};
        const obj = { pair: () => 1, method() {} };
        class Shape {
          constructor() {}
          area() { [1].map((x) => x); }
          field = () => 1;
          static create() {}
        }
        const Anonymous = class { run() {} };
        abstract class Base { abstract go(): void; done() {} }
        """
    )
    assert set(functions) == {
        "declared",
        "arrow",
        "expression",
        "inner",
        "default",
        "handler",
        "pair",
        "method",
        "Shape.constructor",
        "Shape.area",
        "Shape.area.<anonymous>",
        "Shape.field",
        "Shape.create",
        "Anonymous.run",
        "Base.done",
    }


def test_names_through_parentheses_and_patterns() -> None:
    source = (
        "const wrapped = (function () {});\nconst { a } = function () {};\nconst l = [() => 1];\n"
    )
    parsed = PLUGIN.parse("x.js", source.encode())
    assert [(f.name, f.line) for f in parsed.functions] == [
        ("wrapped", 1),
        ("<anonymous>", 2),
        ("<anonymous>", 3),
    ]


def test_declaration_files_list_no_functions() -> None:
    parsed = PLUGIN.parse(
        "types.d.ts", b"import { A } from './a';\nexport declare function f(): void;\n"
    )
    assert [i.module for i in parsed.imports] == ["./a"]
    assert parsed.functions == []


def test_size_of_a_function() -> None:
    parsed = PLUGIN.parse("x.js", b"function f() {\n  // comment\n\n  return 1;\n}\n")
    (function,) = parsed.functions
    assert (function.line, function.end_line, function.code_lines) == (1, 5, 3)


# The expected values were checked against ESLint 9's ``complexity`` rule (D-054).
@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("function f(p = 1, {q = 2} = {}, [r = 3] = []) { return p; }", 6),
        ("function f(a) { return a?.b?.(1)?.[2]; }", 4),
        ("function f(x, y, z) { return (x && y || z) ?? 1; }", 4),
        ("function f(v) { v ??= 1; v ||= 2; v &&= 3; v += 4; return v; }", 4),
        ("function f(l) { for (const i of l) {} for (const k in l) {} for (;;) { break; } "
         "while (0) {} do {} while (0); }", 6),
        ("function f(v) { switch (v) { case 1: break; case 2: default: } }", 3),
        ("function f() { try {} catch (e) {} finally {} }", 2),
        ("function f(a) { return a ? 1 : 2; }", 2),
        ("function f(a) { if (a) {} else if (!a) {} else {} }", 3),
        ("function f() { return [1].map((x) => (x ? 1 : 2)); }", 1),
        ("function f(m = (i) => i || 1) { return m; }", 2),
    ],
)  # fmt: skip
@pytest.mark.parametrize("path", ["x.js", "x.ts"])
def test_complexity_as_eslint(source: str, expected: int, path: str) -> None:
    _, functions = parse(source, path)
    assert functions["f"][1] == expected


def test_complexity_of_typescript_parameters() -> None:
    _, functions = parse(
        "function f(p: number = 1, q?: string, ...rest: number[]): number { return p; }"
    )
    assert functions["f"] == (1, 2)


def test_callbacks_count_apart() -> None:
    _, functions = parse("const outer = () => { [1].map((x) => (x ? 1 : 2)); };")
    assert functions == {"outer": (1, 1), "outer.<anonymous>": (1, 2)}


def test_decisions_outside_functions_count_for_nobody() -> None:
    _, functions = parse("if (a) {}\nclass K { x = a ? 1 : 2; m() {} }\n")
    assert functions == {"K.m": (2, 1)}


def test_broken_source_still_parses() -> None:
    imports, functions = parse("import a from './a';\nfunction ok() { if (x) {} }\nconst = ;\n")
    assert [i.module for i in imports] == ["./a"]
    assert functions["ok"] == (2, 2)


# ---------------------------------------------------------------------------------- resolution


def npm(*names: str) -> list[Dependency]:
    return [
        Dependency(
            name=n, ecosystem=Ecosystem.NPM, scope=DependencyScope.RUNTIME, manifest="package.json"
        )
        for n in names
    ]


def build(tmp_path: Path, files: dict[str, str]) -> tuple[EcmaScriptResolver, list[str]]:
    for path, content in files.items():
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    code = [p for p in files if p.endswith((".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts"))]
    repository = Repository(root=tmp_path, paths=frozenset(files), readable=frozenset(files))
    return EcmaScriptResolver(code, npm("react", "@scope/lib", "left-pad"), repository), code


def resolve(resolver: EcmaScriptResolver, importer: str, module: str) -> Resolution:
    return resolver.resolve(importer, RawImport(module=module, names=(), line=1))


def targets(resolver: EcmaScriptResolver, importer: str, module: str) -> tuple[str, ...]:
    return resolve(resolver, importer, module).targets


def test_relative_paths(tmp_path: Path) -> None:
    resolver, _ = build(
        tmp_path,
        {
            "src/app.ts": "",
            "src/util.ts": "",
            "src/comp.tsx": "",
            "src/lib/index.ts": "",
            "src/legacy.js": "",
            "src/esm.mts": "",
            "src/types.d.ts": "",
            "src/style.css": "",
            "src/data.json": "",
            "index.js": "",
        },
    )
    assert targets(resolver, "src/app.ts", "./util") == ("src/util.ts",)
    assert targets(resolver, "src/app.ts", "./comp") == ("src/comp.tsx",)
    assert targets(resolver, "src/app.ts", "./util.js") == ("src/util.ts",)
    assert targets(resolver, "src/app.ts", "./esm.mjs") == ("src/esm.mts",)
    assert targets(resolver, "src/app.ts", "./legacy.js") == ("src/legacy.js",)
    assert targets(resolver, "src/app.ts", "./lib") == ("src/lib/index.ts",)
    assert targets(resolver, "src/app.ts", "./types") == ("src/types.d.ts",)
    assert targets(resolver, "src/app.ts", "./util?raw") == ("src/util.ts",)
    assert targets(resolver, "src/app.ts", "..") == ("index.js",)
    assert targets(resolver, "src/lib/index.ts", "..") == ()
    # Files that are not code: neither an edge nor external.
    assert resolve(resolver, "src/app.ts", "./style.css") == Resolution()
    assert resolve(resolver, "src/app.ts", "./style.css?inline") == Resolution()
    assert resolve(resolver, "src/app.ts", "./data") == Resolution()
    unresolved = Resolution(kind=ImportKind.UNRESOLVED)
    assert resolve(resolver, "src/app.ts", "./missing") == unresolved
    assert resolve(resolver, "src/app.ts", "../../outside") == unresolved
    assert resolve(resolver, "src/app.ts", "/absolute") == unresolved
    assert resolve(resolver, "src/app.ts", "https://esm.sh/x") == unresolved


def test_external_packages(tmp_path: Path) -> None:
    resolver, _ = build(tmp_path, {"a.js": ""})
    assert resolve(resolver, "a.js", "fs") == Resolution(kind=ImportKind.STDLIB)
    assert resolve(resolver, "a.js", "node:fs/promises") == Resolution(kind=ImportKind.STDLIB)
    assert resolve(resolver, "a.js", "node:test") == Resolution(kind=ImportKind.STDLIB)
    assert resolve(resolver, "a.js", "path/posix") == Resolution(kind=ImportKind.STDLIB)
    third = ImportKind.THIRD_PARTY
    assert resolve(resolver, "a.js", "react") == Resolution(kind=third, package="react")
    assert resolve(resolver, "a.js", "react/jsx-runtime") == Resolution(kind=third, package="react")
    assert resolve(resolver, "a.js", "@scope/lib/sub") == Resolution(
        kind=third, package="@scope/lib"
    )
    assert resolve(resolver, "a.js", "npm:left-pad") == Resolution(kind=third, package="left-pad")
    assert resolve(resolver, "a.js", "undeclared") == Resolution(kind=ImportKind.UNRESOLVED)
    assert resolve(resolver, "a.js", "@scope/other") == Resolution(kind=ImportKind.UNRESOLVED)


def test_tsconfig_paths_and_base_url(tmp_path: Path) -> None:
    resolver, _ = build(
        tmp_path,
        {
            "tsconfig.base.json": dedent(
                """\
                {
                  // comments and trailing commas are allowed
                  "compilerOptions": {
                    "baseUrl": "./src", /* paths below are relative to it */
                    "paths": {"@/*": ["./*"], "@app/*": ["./app/*", "./fallback/*"],},
                  },
                }
                """
            ),
            "tsconfig.json": '{"extends": "./tsconfig.base", "include": ["src"]}',
            "src/app/page.tsx": "",
            "src/fallback/only.ts": "",
            "src/lib/db.ts": "",
            "src/components/Button.tsx": "",
        },
    )
    page = "src/app/page.tsx"
    assert targets(resolver, page, "@/lib/db") == ("src/lib/db.ts",)
    assert targets(resolver, page, "@app/page") == ("src/app/page.tsx",)
    assert targets(resolver, page, "@app/only") == ("src/fallback/only.ts",)
    # baseUrl alone.
    assert targets(resolver, page, "components/Button") == ("src/components/Button.tsx",)
    assert resolve(resolver, page, "@/missing").kind is ImportKind.UNRESOLVED


def test_tsconfig_references_and_closest_configuration(tmp_path: Path) -> None:
    resolver, _ = build(
        tmp_path,
        {
            # Vite: the root file only references the one with paths.
            "web/tsconfig.json": '{"files": [], "references": [{"path": "./tsconfig.app.json"}]}',
            "web/tsconfig.app.json": '{"compilerOptions": {"paths": {"~/*": ["./src/*"]}}}',
            "web/src/main.ts": "",
            "web/src/ui.ts": "",
            # A test folder with its own configuration, covered by an alias of the one above.
            "tsconfig.json": '{"compilerOptions": {"paths": {"~utils": ["./test-utils.ts"]}}}',
            "test-utils.ts": "",
            "fixture/tsconfig.json": "{not valid json",
            "fixture/__tests__/a.spec.ts": "",
        },
    )
    assert targets(resolver, "web/src/main.ts", "~/ui") == ("web/src/ui.ts",)
    assert targets(resolver, "fixture/__tests__/a.spec.ts", "~utils") == ("test-utils.ts",)


def test_workspace_packages(tmp_path: Path) -> None:
    resolver, _ = build(
        tmp_path,
        {
            "package.json": json.dumps({"name": "root", "workspaces": ["packages/*"]}),
            "packages/ui/package.json": json.dumps(
                {
                    "name": "@acme/ui",
                    "exports": {
                        ".": {"types": "./dist/index.d.ts", "import": "./dist/index.js"},
                        "./button": "./dist/button.js",
                        "./icons/*": "./src/icons/*.tsx",
                    },
                }
            ),
            "packages/ui/src/index.ts": "",
            "packages/ui/src/button.tsx": "",
            "packages/ui/src/icons/star.tsx": "",
            "packages/utils/package.json": json.dumps({"name": "utils", "main": "lib/main.js"}),
            "packages/utils/src/main.ts": "",
            "packages/utils/src/extra.ts": "",
            "packages/plain/package.json": json.dumps({"name": "plain"}),
            "packages/list/package.json": json.dumps(
                {"name": "list", "exports": [{"worker": "./w.js"}, "./dist/main.js"]}
            ),
            "packages/list/src/main.ts": "",
            "packages/plain/index.js": "",
            "packages/empty/package.json": json.dumps({"name": "empty"}),
            "packages/broken/package.json": "{",
            "apps/web/main.ts": "",
        },
    )
    web = "apps/web/main.ts"
    assert targets(resolver, web, "@acme/ui") == ("packages/ui/src/index.ts",)
    assert targets(resolver, web, "@acme/ui/button") == ("packages/ui/src/button.tsx",)
    assert targets(resolver, web, "@acme/ui/icons/star") == ("packages/ui/src/icons/star.tsx",)
    assert targets(resolver, web, "utils") == ("packages/utils/src/main.ts",)
    assert targets(resolver, web, "utils/extra") == ("packages/utils/src/extra.ts",)
    assert targets(resolver, web, "plain") == ("packages/plain/index.js",)
    assert targets(resolver, web, "list") == ("packages/list/src/main.ts",)
    assert resolve(resolver, web, "empty").kind is ImportKind.UNRESOLVED


def test_subpath_imports(tmp_path: Path) -> None:
    resolver, _ = build(
        tmp_path,
        {
            "pkg/package.json": json.dumps(
                {
                    "name": "pkg",
                    "imports": {
                        "#types/*": "./types/*.d.ts",
                        "#internal": {"node": "./src/internal.js", "default": "./x.js"},
                    },
                }
            ),
            "pkg/types/hmr.d.ts": "",
            "pkg/src/internal.ts": "",
            "pkg/src/deep/use.ts": "",
            "other.ts": "",
        },
    )
    use = "pkg/src/deep/use.ts"
    assert targets(resolver, use, "#types/hmr") == ("pkg/types/hmr.d.ts",)
    assert targets(resolver, use, "#internal") == ("pkg/src/internal.ts",)
    assert resolve(resolver, use, "#missing").kind is ImportKind.UNRESOLVED
    assert resolve(resolver, "other.ts", "#types/hmr").kind is ImportKind.UNRESOLVED


def test_analyze_code_links_javascript_and_typescript(tmp_path: Path) -> None:
    sources = {
        "src/main.tsx": "import React from 'react';\nimport { sum } from './math';\n"
        "import legacy from './legacy.js';\nimport './main.css';\n",
        "src/math.ts": "export function sum(a: number, b: number) { return a + b; }\n",
        "src/legacy.js": "const fs = require('node:fs');\nmodule.exports = () => fs;\n",
        "src/main.css": "body {}\n",
    }
    languages = {".tsx": "TypeScript", ".ts": "TypeScript", ".js": "JavaScript", ".css": "CSS"}
    files = []
    for path, content in sources.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(content, encoding="utf-8")
        language = languages[Path(path).suffix]
        files.append(
            FileEntry(path=path, size_bytes=len(content), status=FileStatus.OK, language=language)
        )

    entries, graph, _tokens = analyze_code(tmp_path, files, npm("react"))

    assert graph.nodes == ["src/legacy.js", "src/main.tsx", "src/math.ts"]
    assert [(e.source, e.target) for e in graph.edges] == [
        ("src/main.tsx", "src/legacy.js"),
        ("src/main.tsx", "src/math.ts"),
    ]
    assert [(e.path, e.module, e.kind, e.package) for e in graph.external] == [
        ("src/legacy.js", "node:fs", ImportKind.STDLIB, None),
        ("src/main.tsx", "react", ImportKind.THIRD_PARTY, "react"),
    ]
    functions = {e.path: [f.name for f in e.functions] for e in entries if e.functions}
    assert functions == {"src/math.ts": ["sum"], "src/legacy.js": ["exports"]}


def test_a_chain_deeper_than_tree_sitter_counts_is_still_read() -> None:
    # 70,000 nested binary expressions: past 65,535 levels, tree-sitter queries took minutes.
    terms = 70_000
    source = "function f() { return " + " + ".join(f"'{i}'" for i in range(terms)) + " || x; }\n"

    parsed = PLUGIN.parse("x.js", source.encode())

    assert parsed.tokens is not None
    assert len(parsed.tokens) > 2 * terms
    assert [f.name for f in parsed.functions] == ["f"]
    assert parsed.functions[0].complexity == 2  # The ``||`` at the top of the chain.
