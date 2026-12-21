# Report format

`devlens analyze ... --format json` produces one JSON document: the **report contract**
([D-022](../DECISIONS.md)). The CLI, the web UI, the GitHub Action and the
[HTML, Markdown and SARIF reports](#other-formats) all read this same structure.

- Models: [`src/devlens/report.py`](../src/devlens/report.py)
- JSON Schema: [`schema/report.schema.json`](../schema/report.schema.json)
- Current `schema_version`: **1.9** (1.1 added `structure` and the `language`, `origin`
  and `lines` of each file; 1.2 added `stack`; 1.3 added `graph`, the `functions` of each
  file and the `gitignored` skip reason; 1.4 added `architecture` and the `type_only` flag of
  each import; 1.5 added `configuration` and the `locked` version of each dependency; 1.6 added
  `duplication` and the `related` places of each finding; 1.7 added `dependencies`;
  1.8 added `history`; 1.9 added `health`)

## Versioning

| Change | New version |
|---|---|
| Add an optional field | minor: `1.0` → `1.1` |
| Remove or rename a field, or change its meaning | major: `1.x` → `2.0` |

Consumers should check `schema_version` and accept any `1.x` version.

## Top-level fields

| Field | Description |
|---|---|
| `schema_version` | Version of this contract |
| `tool` | `{"name": "devlens", "version": "..."}` |
| `generated_at` | UTC time of the analysis (ISO 8601, seconds precision) |
| `source` | What was analyzed: `kind` (`remote` or `local`), `location` (URL or absolute path), `commit` and `branch` when it is a Git repository |
| `limits` | Ingestion limits in effect ([ADR 0006](adr/0006-safe-repository-ingestion.md)) |
| `totals` | Number of files, their total size in bytes, number of skipped items |
| `files` | Every regular file, sorted by path (see below) |
| `skipped` | Everything that was not read, sorted by path (see below) |
| `structure` | Languages, lines of code, folders, largest files and project hygiene (see below) |
| `stack` | Declared dependencies and detected technologies (see below) |
| `graph` | Who imports whom: files, edges and external imports (see below) |
| `architecture` | Coupling, instability, complexity and blast radius of every file and folder, and the cycles (see below) |
| `configuration` | The `devlens.toml` in effect: thresholds and layers (see below) |
| `duplication` | Repeated code: how much, and every group of copies (see below) |
| `dependencies` | Exact versions in use, known vulnerabilities, updates and licenses (see below) |
| `history` | Changes and authors of every file, and the hotspots, from the Git history (see below) |
| `health` | The health score and the five areas it comes from (see below) |
| `findings` | Problems and observations (see below) |

Paths are always relative to the repository root and use `/`, on every operating system.
Apart from `generated_at`, the same input produces the same report.

## Files

```json
{
  "path": "src/app.py",
  "size_bytes": 1832,
  "status": "ok",
  "language": "Python",
  "origin": "authored",
  "lines": { "code": 61, "comment": 8, "blank": 12 },
  "functions": [
    { "name": "Parser.parse", "line": 14, "end_line": 40, "code_lines": 22, "complexity": 6 }
  ]
}
```

- **`language`**: detected from the file name, the extension or the shebang
  ([languages.py](../src/devlens/structure/languages.py)); `null` when unknown.
- **`lines`**: present for `ok` files in a known language. A line is *blank* when it has only
  whitespace, *comment* when everything on it is inside a comment, *code* otherwise. For data
  and prose (JSON, Markdown...), *code* means a line with content (D-036).
- **`origin`** (D-037): `authored`, `generated` (lockfiles, `dist/`, `coverage/`, `*.min.js`,
  files whose first lines say `@generated` or `DO NOT EDIT`...) or `vendored` (`vendor/`,
  `third_party/`...). Only `authored` files count in `structure`.
- **`functions`** (D-024, D-049): present for the files a language plugin parsed (Python,
  JavaScript, TypeScript, Ruby), sorted by line; absent for `generated` files, which are
  still graph nodes (D-060). `name` is qualified by the enclosing classes and functions
  (`Parser.parse`, `main.helper`); `code_lines` counts like `lines.code`;
  `complexity` is the cyclomatic complexity. Nested functions are measured on their own.
  - Python, the same numbers as Radon (D-048): 1, plus one for each `if`, `elif`, ternary,
    `for`, `while`, `except`, `case`, `assert`, `and` / `or`, comprehension `for` / `if`, and
    `else` after a loop or a `try`.
  - JavaScript / TypeScript, the same numbers as ESLint's `complexity` rule (D-054): 1, plus
    one for each `if`, ternary, `for` / `for...in` / `for...of`, `while`, `do`, `catch`,
    `case`, `&&` / `||` / `??` (and `&&=` / `||=` / `??=`), `?.` and default value. Anonymous
    functions take the name of what they are assigned to (`const load = () => {}` is `load`),
    or `<anonymous>` (callbacks); `export default function () {}` is `default`. Declaration
    files (`.d.ts`) list no functions (D-051).
  - Ruby, the same numbers as RuboCop's `Metrics/CyclomaticComplexity` (D-058): 1, plus one
    for each `if` / `unless` / `elsif` (modifiers and ternary included), `while` / `until` /
    `for`, `rescue` (once, however many clauses), `when`, `in`, `&&` / `||` / `and` / `or`
    (and `&&=` / `||=`), `&.` (once per local variable until it is assigned again) and block
    of an iterating method (`each`, `map`, `select`...; not `_1` and `it` blocks). Default
    values of parameters do not count. Methods are named `User#save`, class methods
    `User.find`; a `define_method` is a method too, and counts in the method around it.

| `status` | Meaning |
|---|---|
| `ok` | Text file, available to the analyzers |
| `binary` | Contains NUL bytes; listed, never parsed |
| `too_large` | Larger than `limits.max_file_bytes`; listed, never parsed |
| `lfs_pointer` | Git LFS pointer; the real content was not downloaded |

## Skipped items

```json
{ "path": "node_modules", "reason": "excluded_directory" }
```

| `reason` | Meaning |
|---|---|
| `symlink` | Symbolic link (or Windows junction) pointing inside the repository; not followed |
| `symlink_outside_root` | Symbolic link pointing outside the repository; never followed |
| `submodule` | Git submodule; not cloned |
| `excluded_directory` | Dependency or cache folder (`node_modules`, `.venv`, `__pycache__`, ...) |
| `unreadable` | The file or folder could not be read |
| `gitignored` | Ignored by the repository's `.gitignore` rules (D-050); a folder is listed once |

The `.git` folder is always ignored and not listed. `gitignored` applies when the analyzed
folder is a Git repository, or a folder inside one that holds files it tracks (D-059): what
`git ls-files --others --ignored --exclude-standard` lists is skipped. Tracked files are always analyzed, and only the repository's own rules apply
(`.gitignore` files and `.git/info/exclude`), never the user's global Git configuration.

## Structure

```json
{
  "lines": { "code": 27650, "comment": 4991, "blank": 7933 },
  "main_language": "Python",
  "languages": [
    { "name": "Python", "type": "programming", "files": 91,
      "lines": { "code": 20192, "comment": 4937, "blank": 5583 } }
  ],
  "directories": [
    { "path": ".", "files": 179, "bytes": 1677721, "code_lines": 27650 },
    { "path": "src", "files": 18, "bytes": 301234, "code_lines": 6931 }
  ],
  "largest_files": [
    { "path": "src/click/core.py", "language": "Python", "code_lines": 2255 }
  ],
  "hygiene": [
    { "id": "tests", "status": "present", "evidence": ["tests"] },
    { "id": "lockfile", "status": "not_applicable", "evidence": [] }
  ]
}
```

| Field | Description |
|---|---|
| `lines` | Totals of the authored files in a known language |
| `main_language` | The `programming` language with the most code lines, or `null` |
| `languages` | One entry per language, most code lines first; `type` is `programming`, `markup`, `data` or `prose` |
| `directories` | Every folder that holds files, sorted by path; `"."` is the root. Each one has the totals of everything below it; `code_lines` counts authored files only (D-040) |
| `largest_files` | The ten authored `programming` or `markup` files with the most code lines (D-039) |
| `hygiene` | The checklist below (D-038) |

| Hygiene `id` | Present when the repository has |
|---|---|
| `readme` | A `README*` file at the root |
| `license` | A `LICENSE*`, `LICENCE*`, `COPYING*` or `UNLICENSE` file at the root |
| `tests` | A `test`, `tests`, `spec` or `__tests__` folder, or files such as `test_*.py`, `*_test.go`, `*_spec.rb`, `*.test.ts` |
| `ci` | GitHub Actions workflows, `.gitlab-ci.yml`, `.circleci/config.yml`, `Jenkinsfile`, `azure-pipelines.yml`... |
| `lockfile` | A lockfile for every package manifest (`package.json`, `pyproject.toml`, `Gemfile`, `Cargo.toml`, `go.mod`...), in its folder or above; `not_applicable` without manifests |
| `docs` | A `docs/` or `doc/` folder, `mkdocs.yml` or a Read the Docs configuration |
| `changelog` | A `CHANGELOG*`, `CHANGES*`, `HISTORY*` or `NEWS*` file at the root |
| `contributing` | A `CONTRIBUTING*` file at the root, in `.github/` or in `docs/` |

`status` is `present`, `missing` or `not_applicable`; `evidence` lists up to five paths.

## Stack

```json
{
  "technologies": [
    { "name": "Ruby on Rails", "category": "framework", "version": "8.1.4.1",
      "evidence": ["Gemfile", "config/application.rb"] },
    { "name": "GitHub Actions", "category": "ci", "version": null,
      "evidence": [".github/workflows/ci.yml"] }
  ],
  "dependencies": [
    { "name": "rails", "ecosystem": "RubyGems", "version": "8.1.4.1",
      "scope": "runtime", "manifest": "Gemfile" }
  ]
}
```

**Technologies** ([D-042](../DECISIONS.md)) come from the catalog in
[`catalog.py`](../src/devlens/stack/catalog.py): a technology is reported when one of its
packages is declared or one of its files exists. `version` is the range declared for it (a
runtime declaration wins), `evidence` lists up to five files. `category` is one of
`framework`, `library`, `database`, `testing`, `quality`, `build`, `package_manager`, `ci`,
`container` or `infrastructure`; the list is sorted by category, then name.

**Dependencies** ([D-043](../DECISIONS.md)) are every package declared in these manifests,
sorted by manifest, then name. Nothing is resolved or installed; `version` is written exactly
as declared. `locked` is the exact version from the lockfile of the manifest (D-072, D-085):
the one in its folder or, for the members of a workspace, above it; `null` without one.
What is known about these versions is in [`dependencies`](#dependencies).

| Manifest | `ecosystem` | Scopes |
|---|---|---|
| `pyproject.toml` (PEP 621, `[dependency-groups]`, Poetry) | `PyPI` | `runtime`, `optional` (extras), `dev` (groups) |
| `requirements*.txt`, `requirements/*.txt` | `PyPI` | `dev` when the file name says `dev`, `test`, `lint` or `doc`; `runtime` otherwise |
| `Pipfile` | `PyPI` | `runtime`, `dev` |
| `package.json` | `npm` | `runtime`, `dev`, `optional`, `peer` |
| `Gemfile` (plain `gem "name"` lines) | `RubyGems` | `dev` inside `:development` / `:test` groups, `runtime` otherwise |
| `*.gemspec` (plain `add_dependency "name"` lines, D-061) | `RubyGems` | `dev` for `add_development_dependency`, `runtime` otherwise |
| `go.mod` (direct requirements, not `// indirect`) | `Go` | `runtime` |
| `Cargo.toml` | `crates.io` | `runtime`, `dev` (dev and build dependencies) |
| `composer.json` (not `php` / `ext-*`) | `Packagist` | `runtime`, `dev` |

Python names are normalized (`Flask_SQLAlchemy` → `flask-sqlalchemy`). Ecosystem names match
OSV.dev. Manifests inside vendored folders are ignored.

## Graph

```json
{
  "nodes": ["src/app/__init__.py", "src/app/cli.py", "src/app/core.py"],
  "edges": [
    { "source": "src/app/cli.py", "target": "src/app/core.py",
      "imports": [ { "module": ".core", "line": 3 } ] }
  ],
  "external": [
    { "path": "src/app/cli.py", "line": 1, "module": "argparse", "kind": "stdlib", "package": null },
    { "path": "src/app/core.py", "line": 2, "module": "yaml", "kind": "third_party", "package": "PyYAML" }
  ]
}
```

| Field | Description |
|---|---|
| `nodes` | Every parsed file, sorted by path: `ok` files of a supported language that are not vendored |
| `edges` | `source` imports `target`, both files of the repository; `imports` lists the statements, as written, sorted by line. Sorted by source, then target |
| `edges[].imports[].type_only` | `true` when the statement is only needed by the type checker (D-064): Python imports under `if TYPE_CHECKING:`, TypeScript `import type` / `export type`, any import written in a `.d.ts` file. `import { type A } from` is not: with `verbatimModuleSyntax` it still loads the module |
| `external` | Imports that are not files of the repository, one per file and module, sorted by path and line |

Supported languages: **Python**, **JavaScript / TypeScript** and **Ruby**.

**How Python imports are resolved** (D-047). Each file belongs to a *root*: the folder above
its top-level package (the first parent folder without `__init__.py`). That covers the `src/`
layout, monorepos with several projects and folders of scripts. An absolute import is looked
up under every root, the one closest to the importing file first, then the repository root;
relative imports start from the importing file's package. `from pkg import name` points to
`pkg/name.py` when it is a submodule, to `pkg/__init__.py` otherwise; `.py` wins over `.pyi`.
An import of a folder without any file (a namespace package) is neither an edge nor external.

| `kind` | Meaning |
|---|---|
| `stdlib` | The Python standard library (any version from 3.0; local files shadow it only in the importing file's own root) |
| `third_party` | Provided by a declared PyPI dependency (`package`); known differences between import and distribution names are handled (`yaml` → `PyYAML`, `cv2` → `opencv-python`...) |
| `unresolved` | Not a file of the repository, not the standard library, not a declared dependency: an undeclared dependency, a typo, or a module created at run time |

**How JavaScript / TypeScript imports are resolved** (D-052, D-053). An import is `import ...
from`, `export ... from`, `import x = require()`, or a `require()` / `import()` whose argument
is fixed text (`require(name)` cannot be followed without running the code and is left out);
type-only imports count. Resolution follows TypeScript and Node, in this order:

1. Relative paths (`./`, `../`), tried as written, then with `.ts` `.tsx` `.d.ts` `.js` `.jsx`
   `.mts` `.cts` `.mjs` `.cjs`, then as a folder with an `index` file; `./x.js` written in
   TypeScript names `x.ts`. A bundler query (`./icon.svg?url`) is ignored.
2. `paths` and `baseUrl` of the closest `tsconfig.json` or `jsconfig.json` (comments allowed;
   `extends` followed; `references` used when the file sets no `paths` itself, as Vite does),
   then of the configurations above it.
3. `#name`: the `imports` field of the closest `package.json`.
4. The repository's own packages (any `package.json` with a `name`: monorepo workspaces),
   through `exports`, `module`, `main` or `types`; a path into the build output (`dist/`,
   `lib/`...) also tries the same file under `src/`.

An import of a file that exists but is not code (`./style.css`, `./data.json`) is neither an
edge nor external.

| `kind` | Meaning (JavaScript / TypeScript) |
|---|---|
| `stdlib` | A Node.js built-in module (`fs`, `node:test`) |
| `third_party` | A declared npm dependency (`package`: `react`, `@scope/name`) |
| `unresolved` | Anything else: an undeclared package, a missing file, a bundler virtual module (`virtual:x`), another runtime's module (`bun:test`) |

**How Ruby imports are resolved** (D-055 to D-057). `module` is what the code says: a
`require` or `require_relative` path, or a constant (`Admin::User`).

1. `require_relative "x"` (also written `require File.expand_path("../x", __FILE__)`) is a
   file next to the requiring one. `require "a/b"` is `a/b.rb` in a `lib/`, `test/` or
   `spec/` folder, the closest to the requiring file first.
2. A constant is a file of an *autoload root*, as Zeitwerk loads it: `app/*` and
   `app/*/concerns` of a Rails application or engine, `lib/` when `config.autoload_lib` (with
   its `ignore`) or `Zeitwerk::Loader.for_gem` says so, and literal `autoload_paths`. Under a
   root, `admin/user.rb` is `Admin::User`, whatever the inflections.
3. It is looked up as Ruby does: `User` written inside `module Admin` is `Admin::User` when that
   exists, then `User`. The longest part with a file wins (`User::MAX` is in `user.rb`); a
   folder without a file is a namespace, neither an edge nor external.
4. A constant defined in the repository outside the roots (a gem that uses `require`) points to
   the file defining it; a namespace reopened in many files, to the file named after it.

Constants inherited from a superclass or an included module are not followed, and
metaprogramming (`constantize`) cannot be: such references are `unresolved`, never guessed.

| `kind` | Meaning (Ruby) |
|---|---|
| `stdlib` | Ruby's core and standard library, default and bundled gems included (`json`, `JSON`, `StandardError`) |
| `third_party` | A gem of a `Gemfile` or `.gemspec` (`package`), by name: `rack-attack` is `rack/attack` and `Rack::Attack`, `factory_bot_rails` is `FactoryBot`; `rails` also provides `ActiveRecord`, `ActionController`, `Rack`... |
| `unresolved` | Anything else: a gem declared in no `Gemfile` or `.gemspec` (a dependency of a dependency), an inherited constant, a typo |

## Architecture

Metrics computed from `graph` (Day 8). Every edge counts, type-only ones included, except for
the cycles. Excerpt of `lobsters/lobsters`:

```json
{
  "files": [
    { "path": "app/models/story.rb", "fan_in": 56, "fan_out": 27, "instability": 0.325,
      "functions": 77, "complexity": 326, "max_complexity": 17, "dependents": 340, "depth": 5 }
  ],
  "folders": [
    { "path": "app/models", "files": 53, "fan_in": 195, "fan_out": 22, "instability": 0.101 }
  ],
  "cycles": [
    { "files": ["app/controllers/application_controller.rb", "app/controllers/avatars_controller.rb", "..."],
      "shortest": ["app/controllers/application_controller.rb", "app/helpers/application_helper.rb"] }
  ]
}
```

| Field | Description |
|---|---|
| `files` | One entry per graph node, sorted by path |
| `files[].fan_in` / `fan_out` | Files that import it (afferent coupling, Ca) / files it imports (efferent coupling, Ce) |
| `files[].instability` | `Ce / (Ca + Ce)`, rounded to three decimals: 0 is stable (only depended upon), 1 unstable (only depends on others); `null` for a file with no edge |
| `files[].functions`, `complexity`, `max_complexity` | Number of functions of the file (`files[].functions`), the sum and the maximum of their complexity; 0 for a file without functions |
| `files[].dependents` | **Blast radius** (D-066): every file that depends on it, directly or through other files. The list itself can be computed from `graph` |
| `files[].depth` | How many imports away the farthest of those files is: 1 when only direct dependents, 0 when none |
| `folders` | Every folder holding graph files, sorted by path (the root is `"."`), with `files` below it and the same `fan_in`, `fan_out` and `instability` counting only the files outside the folder (Robert C. Martin's package metrics) |
| `cycles` | Files that import each other in a circle (D-063): one entry per strongly connected component of the graph without its type-only edges, largest first. `files` lists them all, sorted; `shortest` is the shortest circle among them, each file importing the next and the last one the first |

## Configuration

What the analysis was configured with ([configuration guide](configuration.md), D-071):

```json
{
  "origin": "default",
  "path": null,
  "thresholds": { "large_file": { "low": 500, "medium": 1000 }, "...": "..." },
  "layers": [
    { "name": "presentation",
      "paths": ["**/app/controllers/**", "**/app/helpers/**", "**/app/views/**"] },
    { "name": "models", "paths": ["**/app/models/**"] }
  ],
  "layers_from": "rails"
}
```

| Field | Description |
|---|---|
| `origin` | `default` (no file), `repository` (the analyzed repository's `devlens.toml`) or `option` (a `--config` file) |
| `path` | The file: `devlens.toml` for `repository`, the path as given for `option`, `null` for `default` |
| `thresholds` | Every threshold in effect, the defaults included |
| `layers` | The layers, top first (D-069) |
| `layers_from` | `config` (from the file), `rails` (the minimal Rails rule, D-070) or `null` without layers |

## Duplication

Code repeated inside the repository (D-078 – D-083). Two pieces are copies when their tokens
match one by one, with names renamed consistently: `user` may become `pet`, but then everywhere
in the copy. Literals must be equal; comments and layout do not matter.

```json
{
  "compared_lines": 24939,
  "duplicated_lines": 431,
  "ratio": 0.0173,
  "clones": [
    {
      "lines": 23,
      "tokens": 79,
      "renamed": true,
      "locations": [
        { "path": "app/controllers/hidden_stories_controller.rb", "line": 28, "end_line": 50 },
        { "path": "app/controllers/saved_stories_controller.rb", "line": 28, "end_line": 50 }
      ]
    }
  ]
}
```

| Field | Description |
|---|---|
| `compared_lines` | Lines with code to compare: Python, JavaScript / TypeScript and Ruby, tests included. Imports, comments, generated and vendored files and declaration files (`.d.ts`) are left out (D-083). JavaScript is compared with TypeScript; other languages only with themselves |
| `duplicated_lines`, `ratio` | How many of them belong to a copy listed in `clones`, and the share they are |
| `clones` | One entry per piece of code, with **every** place it appears in (D-081), largest first |
| `clones[].lines`, `tokens` | Lines of the longest copy, and the tokens each copy has |
| `clones[].renamed` | `true` when some copy uses other names, `false` when all are identical |

A group is left out when at least half of the lines of each of its copies are already in larger
groups. Copies of the same group never overlap.

## Dependencies

The exact versions in use and what is known about them (D-084 – D-089).

```json
{
  "vulnerabilities": { "status": "complete", "problem": null },
  "registries": { "status": "complete", "problem": null },
  "packages": [
    {
      "name": "minimist",
      "ecosystem": "npm",
      "version": "1.2.0",
      "direct": false,
      "locations": [{ "path": "package-lock.json", "line": 214, "end_line": null }],
      "vulnerabilities": [
        {
          "id": "GHSA-xvch-5gv4-984h",
          "aliases": ["CVE-2021-44906"],
          "severity": "critical",
          "summary": "Prototype Pollution in minimist",
          "fixed": "1.2.6"
        }
      ],
      "latest": null,
      "license": null,
      "update": null
    }
  ],
  "unchecked": [
    { "name": "flask", "ecosystem": "PyPI", "manifest": "requirements.txt",
      "reason": "no_exact_version" }
  ]
}
```

| Field | Description |
|---|---|
| `vulnerabilities`, `registries` | Whether the online check was done: `complete`, `partial` (some answers are missing), `failed` or `offline` (`--offline`). **An empty `vulnerabilities` list only means "none known" when the status is `complete`** |
| `packages` | Every version pinned by a lockfile (`package-lock.json`, `npm-shrinkwrap.json`, `yarn.lock`, `pnpm-lock.yaml`, `uv.lock`, `poetry.lock`, `Gemfile.lock`) or, without one, by the manifest (`==1.2`) |
| `packages[].direct` | Declared in a manifest; `false` for a transitive package |
| `packages[].locations` | Every lockfile (or manifest) that has it |
| `packages[].vulnerabilities` | From [OSV.dev](https://osv.dev), most severe first; the same vulnerability in two databases is one entry. `fixed` is the first fixed version after the installed one. Details at `https://osv.dev/vulnerability/<id>` |
| `packages[].latest`, `license` | The latest release and its license, as PyPI, npm or RubyGems state them; direct packages only |
| `packages[].update` | How far `latest` is ahead: `major`, `minor`, `patch`, or `null` |
| `unchecked` | Declared dependencies that were not checked, with the `reason`: `no_exact_version` (a range and no lockfile), `not_from_registry` (Git, a URL or a file), `private_registry` (the lockfile names another registry: the package is not sent to any service) or `unsupported_ecosystem` (Go, Rust and PHP) |

The answers change as vulnerabilities and versions are published, so this is the one section
that may differ between two analyses of the same commit. Use `--offline` for identical reports.

## History

What the Git history of a period says about the files that exist today (D-090 – D-095). `null`
when the source is not a Git repository or with `--history off`.

```json
{
  "status": "complete",
  "problem": null,
  "since": "2025-12-21T15:34:11Z",
  "until": "2026-12-21T15:34:11Z",
  "commits": 757,
  "bot_commits": 7,
  "authors": 56,
  "files": [
    {
      "path": "app/models/story.rb",
      "commits": 79,
      "last_change": "2026-12-18T14:02:51Z",
      "authors": 2,
      "top_authors": [
        { "name": "Ana", "commits": 60, "share": 0.7595 },
        { "name": "Bia", "commits": 19, "share": 0.2405 }
      ]
    }
  ],
  "hotspots": [
    { "path": "app/models/story.rb", "commits": 79, "max_complexity": 17, "score": 1343 }
  ]
}
```

| Field | Description |
|---|---|
| `status`, `problem` | `complete`; `partial`: a local shallow clone without all the commits of the period; `failed`: the history could not be downloaded or read. `problem` says why |
| `since`, `until` | The period: by default the year before the analyzed commit, not before today. `since` is `null` with `--history all` |
| `commits`, `authors` | Commits of people, without merges, and how many people made them. Commits with the same name or the same e-mail address are one person |
| `bot_commits` | Commits of authors with `[bot]` in their name or address: they count nowhere else (D-095) |
| `files` | Every file that changed in the period, sorted by path. A file moved without changes keeps its history, and the move is not a change (D-091) |
| `files[].top_authors` | At most three, by commits; `share` is of the commits of the file. Names only, never e-mail addresses (D-093) |
| `hotspots` | Every file with functions that changed: `score` is `commits` × `max_complexity`, highest first (D-092) |

## Health

```json
{
  "score": 57,
  "grade": "D",
  "partial": false,
  "areas": [
    { "id": "architecture", "weight": 25, "score": 52,
      "detail": "9 findings worth 32 points in 32,849 lines of program and markup code" }
  ]
}
```

| Field | Description |
|---|---|
| `score` | From 0 to 100: the weighted mean of the areas that have a score, rounded; `null` when none but `hygiene` has one |
| `grade` | `A` from 90, `B` from 80, `C` from 65, `D` from 50, `E` below; `null` without a score |
| `partial` | `true` when some area has no score: do not compare it with a complete one |
| `areas[].id` | `architecture`, `code`, `dependencies`, `duplication` or `hygiene` |
| `areas[].weight` | Its share of the score when every area is measured, in percent |
| `areas[].score` | From 0 to 100; `null` when it could not be measured |
| `areas[].detail` | What the score comes from, or why there is none |

The formula of each area is in [health-score.md](health-score.md).

## Findings

```json
{
  "rule_id": "structure.large-file",
  "severity": "medium",
  "message": "src/legacy.py has 4 812 lines",
  "location": { "path": "src/legacy.py", "line": 1, "end_line": 4812 },
  "related": []
}
```

- **`rule_id`** ([D-032](../DECISIONS.md)): `<area>.<rule>`, lower case, words separated by
  `-` (`architecture.cycle`, `deps.vulnerable`). Ids never change once released.
- **`severity`**: `info`, `low`, `medium`, `high` or `critical`. For SARIF, `info` and `low`
  map to `note`, `medium` to `warning`, `high` and `critical` to `error`.
- **`location`**: the evidence. `line` and `end_line` start at 1.
- **`related`**: the other places involved, such as the other copies of a `duplication.clone`.

### Rules

| Rule id | Severity | When |
|---|---|---|
| `structure.large-file` | `low` from 500 code lines, `medium` from 1000 | An authored `programming` or `markup` file (D-039) |
| `structure.missing-readme`, `-license`, `-tests`, `-ci` | `low` | The hygiene item is missing (D-038) |
| `structure.missing-lockfile` | `low` | A package manifest has no lockfile; `location` is the manifest |
| `structure.missing-docs`, `-changelog`, `-contributing` | `info` | The hygiene item is missing |
| `stack.invalid-manifest` | `low` | A manifest is not valid JSON / TOML; `location` is the manifest |
| `architecture.cycle` | `medium`, `high` from 10 files | A cycle of `architecture.cycles` (D-063); `location` is the first import of its shortest circle |
| `architecture.god-module` | `medium` | A file imported by at least 10 files and importing at least 10 (D-067). Test files, and imports coming from them, do not count; nor do barrels (`__init__.py`, `index.*`) without functions of their own |
| `code.complex-function` | `medium` above 20, `high` above 40 | A function's cyclomatic complexity (D-068); `location` is the function |
| `architecture.layer-violation` | `medium` | A file imports a file of a layer above its own (D-069); `location` is the first import |
| `duplication.clone` | `low`, `medium` from 30 lines | A group of `duplication.clones`: at least 75 tokens and 8 lines (D-079, D-082), test files included (D-080); `location` is the first copy, `related` the others |
| `history.hotspot` | `low` from 10 commits with a complexity above 15, `medium` from 20 above 20 | A file that changes often and is complex (D-092); `location` is its most complex function |
| `deps.vulnerable` | The worst vulnerability's | A package version with known vulnerabilities, direct or transitive (D-089); `location` is its line in the lockfile, `related` the other lockfiles that have it. The severity is the advisory's, else its CVSS v3 score, else `medium` |
| `deps.outdated` | `low` | A lockfile (or manifest) with direct dependencies at least one major version behind (D-088) |
| `deps.unread-lockfile` | `low` | A lockfile is invalid or larger than `--max-file-size`: its packages were not checked (D-085) |
| `rails.eol-version` | `high` without security fixes, `low` with security fixes only | The Rails version of an application is past its support on the day of the analysis (D-072); `location` is the `rails` line of `Gemfile.lock`, or the manifest |
| `rails.fat-controller` | `low` above 200 code lines or 20 methods, `medium` above 400 or 40 | A class of `app/controllers`, not a concern (D-073) |
| `rails.fat-model` | `low` above 300 code lines or 30 methods, `medium` above 600 or 60 | A class of `app/models`, not a concern (D-073) |
| `rails.complex-action` | `low` | A method of `app/controllers` with a complexity above 10 and up to the `code.complex-function` threshold (D-074) |
| `config.invalid` | `low` | The analyzed repository's `devlens.toml` cannot be used; the defaults were used (D-071) |

Every threshold can be changed in `devlens.toml` ([configuration guide](configuration.md)).

## Other formats

All of them are made from the JSON report. `-o` picks the format by the extension, and can be
repeated: `devlens analyze . -o report.html -o report.sarif` analyzes once.

| Format | File | What it has |
|---|---|---|
| `html` | `.html`, `.htm` | One page with the score, the tables and every finding, with filters. Nothing is loaded from the internet, so it can be opened offline, attached or published as it is |
| `markdown` | `.md`, `.markdown` | A summary for a comment: score, areas, main numbers and the ten most severe findings |
| `sarif` | `.sarif` | [SARIF 2.1.0](https://docs.oasis-open.org/sarif/sarif/v2.1.0/sarif-v2.1.0.html): every finding, for GitHub code scanning and editors |

- The HTML report is in English and Brazilian Portuguese: it opens in the language of the
  browser, and the *EN / PT* button changes it. The other formats are in English.
- Reports of remote repositories on GitHub and GitLab link each file to the analyzed commit.
- HTML and Markdown show a local folder by its name; the JSON report has its full path.
- The HTML report names the main author of each hotspot, as the JSON report does. Use
  `--history off` for a report without people.
- In SARIF, the severity of DevLens is in `properties.severity`, the health score in the
  `properties` of the run, and findings about a missing file (`structure.missing-license`...)
  point to the README, because GitHub needs a place for every result.

To see the findings in the *Security* tab of a repository on GitHub:

```yaml
- run: devlens analyze . -o devlens.sarif
- uses: github/codeql-action/upload-sarif@v4   # needs the permission security-events: write
  with:
    sarif_file: devlens.sarif
    category: devlens
```
