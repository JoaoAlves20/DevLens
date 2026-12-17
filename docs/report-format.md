# Report format

`devlens analyze ... --format json` produces one JSON document: the **report contract**
([D-022](../DECISIONS.md)). The CLI, the web UI, the GitHub Action and the SARIF export
all read this same structure.

- Models: [`src/devlens/report.py`](../src/devlens/report.py)
- JSON Schema: [`schema/report.schema.json`](../schema/report.schema.json)
- Current `schema_version`: **1.2** (1.1 added `structure` and the `language`, `origin`
  and `lines` of each file; 1.2 added `stack`)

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
  "lines": { "code": 61, "comment": 8, "blank": 12 }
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

The `.git` folder is always ignored and not listed.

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
as declared.

| Manifest | `ecosystem` | Scopes |
|---|---|---|
| `pyproject.toml` (PEP 621, `[dependency-groups]`, Poetry) | `PyPI` | `runtime`, `optional` (extras), `dev` (groups) |
| `requirements*.txt`, `requirements/*.txt` | `PyPI` | `dev` when the file name says `dev`, `test`, `lint` or `doc`; `runtime` otherwise |
| `Pipfile` | `PyPI` | `runtime`, `dev` |
| `package.json` | `npm` | `runtime`, `dev`, `optional`, `peer` |
| `Gemfile` (plain `gem "name"` lines) | `RubyGems` | `dev` inside `:development` / `:test` groups, `runtime` otherwise |
| `go.mod` (direct requirements, not `// indirect`) | `Go` | `runtime` |
| `Cargo.toml` | `crates.io` | `runtime`, `dev` (dev and build dependencies) |
| `composer.json` (not `php` / `ext-*`) | `Packagist` | `runtime`, `dev` |

Python names are normalized (`Flask_SQLAlchemy` → `flask-sqlalchemy`). Ecosystem names match
OSV.dev. Manifests inside vendored folders are ignored.

## Findings

```json
{
  "rule_id": "structure.large-file",
  "severity": "medium",
  "message": "src/legacy.py has 4 812 lines",
  "location": { "path": "src/legacy.py", "line": 1, "end_line": 4812 }
}
```

- **`rule_id`** ([D-032](../DECISIONS.md)): `<area>.<rule>`, lower case, words separated by
  `-` (`architecture.cycle`, `deps.vulnerable`). Ids never change once released.
- **`severity`**: `info`, `low`, `medium`, `high` or `critical`. For SARIF, `info` and `low`
  map to `note`, `medium` to `warning`, `high` and `critical` to `error`.
- **`location`**: the evidence. `line` and `end_line` start at 1.

### Rules

| Rule id | Severity | When |
|---|---|---|
| `structure.large-file` | `low` from 500 code lines, `medium` from 1000 | An authored `programming` or `markup` file (D-039) |
| `structure.missing-readme`, `-license`, `-tests`, `-ci` | `low` | The hygiene item is missing (D-038) |
| `structure.missing-lockfile` | `low` | A package manifest has no lockfile; `location` is the manifest |
| `structure.missing-docs`, `-changelog`, `-contributing` | `info` | The hygiene item is missing |
| `stack.invalid-manifest` | `low` | A manifest is not valid JSON / TOML; `location` is the manifest |
