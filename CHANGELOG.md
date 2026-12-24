# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the
project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [1.0.0] - 2026-12-24

### Added
- `devlens compare base.json head.json` (Day 18): the change in the health score and in each area,
  the findings the head adds and those it resolves, in the terminal, as Markdown (`-o`) or as JSON
  (`-f json`); `--fail-on SEVERITY` exits with 1 when a new finding is that severe (D-128, D-129).
- The GitHub Action (Day 18), `uses: JoaoAlves20/DevLens@<tag>`: on a pull request it analyzes the
  base and the head, keeps one comment up to date with the comparison, writes it to the job
  summary, sends the findings to code scanning and, with `fail-on`, fails the check
  (D-127 - D-133). See [action/README.md](action/README.md).
- The static demo (Day 19), https://joaoalves20.github.io/DevLens/: the dashboard of
  `devlens serve` with the reports of flask, express, lobsters, vite and DevLens itself, each at a
  fixed commit, published to GitHub Pages with each release (D-136 - D-139). See
  [docs/demo.md](docs/demo.md).

### Changed
- The build output of Next.js (`.next/`, `_next/`) is generated code, like `dist/` (D-134).
- A folder that holds a `_next` folder is a static export of Next.js, and every file in it is
  generated, also its pages and data files (`index.html`, `__next.*.txt`) (D-135).
- Faster and lighter on large repositories (Day 20), with the same reports: discourse/discourse
  went from 108 s and 3.0 GB of memory to 61 s and 1.1 GB, django/django from 18 s and 960 MB to
  11 s and 320 MB. The tokens of each file are kept in compact arrays, the duplication analysis
  keeps only the windows that repeat, and lines without a comment or string marker are counted
  at once.

### Fixed
- A very long chain in one expression (`a + b + ...`, `a.b.c...`, as in minified code) took
  quadratic time to parse: a file with 200,000 terms took six minutes, now under a second.
- `devlens analyze --help` showed an empty default for `--max-size`, `--max-files`, `--timeout`
  and `--max-file-size`.
- `devlens serve`: a page asked without its final slash (`/analysis?id=3`) kept its address
  parameters when it was redirected, so the analysis opened instead of "There is no such analysis".

## [0.4.0] - 2026-12-23

### Added
- `devlens serve` (Day 14): a local page, in English and Portuguese, to analyze repositories and
  folders, follow and cancel the analyses, and keep their reports in a SQLite file until they are
  deleted (D-109 - D-112). Only this computer can open it. See [docs/serve.md](docs/serve.md).
- The dashboard of `devlens serve` (Day 15), in the HUD style of D-028: the health score, the main
  numbers, the languages and the folders on the left; the areas and the most severe findings in the
  centre; the details of a finding, a folder or the analysis on the right (D-113 - D-117).
- The interactive dependency graph (Day 16), the first tab of the dashboard: files grouped by
  folder, coloured by folder, changes or layer, with zoom and a search. In projects above 400
  files each folder starts closed and opens with a click. Clicking a file lights its blast radius,
  every file that depends on it, and the inspector shows its imports, who changes it and its
  functions by complexity (D-118 - D-121).
- Three more tabs in the dashboard (Day 17): a treemap of the code, sized by lines and coloured by
  complexity, changes, findings or language, that zooms into a folder with a click; a matrix of the
  imports between the folders of the graph, with the imports of a cycle in red; and an explorer of
  every finding, filtered by severity, area, rule, folder and text, with the filters kept in the
  address of the page (D-122 - D-125).
- The HTML report is in English and Brazilian Portuguese: it opens in the language of the browser,
  and a button changes it (D-107, D-108). The other formats stay in English.

## [0.3.0] - 2026-12-21

### Added
- Cache by commit (Day 13): analyzing a remote repository again at the same commit, with the same
  options, skips the clone and the analysis; the online checks of the dependencies are always
  done again (D-104, D-105). `--no-cache` turns it off and `DEVLENS_CACHE_DIR` moves its folder.
- Health score (Day 13): a score from 0 to 100 and a grade from A to E, from five areas
  (architecture, code, dependencies, duplication and hygiene), in the terminal summary and in the
  new `health` section of the report (schema 1.9). What could not be measured is left out and
  said (D-096 - D-099). The formula is in [docs/health-score.md](docs/health-score.md).
- HTML report: one file with the score, tables and filterable findings, that opens without a
  network (D-100). Markdown report: a summary that fits a pull request comment (D-101). SARIF
  2.1.0: the findings for GitHub code scanning and editors (D-102).
- `devlens analyze -o` takes `.html`, `.md` and `.sarif` files besides `.json`, and can be
  repeated to write several formats of one analysis (D-103).
- Git history (Day 12): the new `history` section of the report (schema 1.8) with the commits,
  the last change and the main authors of every file in the last year, and the hotspots: files
  that change a lot and are complex (D-090 - D-095). Reports have author names, never e-mail
  addresses.
- Finding `history.hotspot`; its thresholds are in `devlens.toml` (`hotspot`).
- `devlens analyze --history DAYS|all|off`. **By default DevLens now also downloads the list of
  commits of the last year of a remote repository**, without the old contents of the files.
- Dependency analysis (Day 11): the new `dependencies` section of the report (schema 1.7) with
  every exact version in use, direct and transitive, its known vulnerabilities (OSV.dev) and,
  for direct packages, the latest version and the license (D-084 - D-089).
- `package-lock.json`, `yarn.lock`, `pnpm-lock.yaml`, `uv.lock` and `poetry.lock` are read, not
  only `Gemfile.lock`: `stack.dependencies[].locked` is filled for npm and Python too (D-085).
- Findings `deps.vulnerable`, `deps.outdated` and `deps.unread-lockfile`.
- `devlens analyze --offline`: no online check. **By default DevLens now sends the names and
  versions of the packages to OSV.dev, PyPI, npm and RubyGems**; packages the
  lockfile places in a private registry are not sent (pnpm and recent Yarn lockfiles usually do
  not say the registry: use `--offline` with private packages). Without a network the analysis goes on and says what was not checked.
- Duplicated code (Day 10): the new `duplication` section of the report (schema 1.6) with the
  share of repeated lines and every group of copies, in Python, JavaScript / TypeScript and
  Ruby. A copy with other names counts when the renaming is consistent; literals must be equal
  (D-078). Imports, comments, generated and vendored files and `.d.ts` files are left out
  (D-083).
- Findings `duplication.clone`, one per group, for copies of at least 75 tokens and 8 lines,
  test files included (D-079 – D-082); the thresholds are in `devlens.toml` (`duplication`).
- `findings[].related`: the other places a finding involves.
- The terminal summary shows the share of repeated code and the largest copies.

### Changed
- Faster analysis of remote repositories, with the same report: files are opened several at a
  time, and the online checks run while the code is analyzed. The size and file-count limits are
  now checked before any file is opened.

## [0.2.0] - 2026-12-20

Import graphs, functions, architecture metrics, layer and Rails rules, and diagrams.

### Added
- Code analysis (Day 5): a language plugin interface (D-046) and the Python plugin, built on
  tree-sitter (D-045).
- Python import graph: every import resolved to the files of the repository (absolute,
  relative, packages, `src/` layouts and monorepos); the others are classified as standard
  library, third-party (a declared dependency) or unresolved (D-047).
- Functions per file (D-024): qualified name, lines, code lines and cyclomatic complexity, the
  same numbers as Radon (D-048).
- Report schema 1.3: `files[].functions` and the new `graph` section (D-049).
- The terminal summary shows the modules, the import edges, the external imports, the most
  imported files and the most complex functions.
- Local Git repositories: files and folders ignored by `.gitignore` are skipped with the new
  reason `gitignored` (D-050).
- JavaScript and TypeScript (Day 6): one plugin for `.js` `.mjs` `.cjs` `.jsx` `.ts` `.mts`
  `.cts` `.tsx`; declaration files (`.d.ts`) are in the graph without functions (D-051).
- JS/TS import graph: `import`, `export ... from`, `require()`, `import()` and TypeScript's
  `import x = require()` with fixed text (D-052), resolved as TypeScript and Node do: relative
  paths and `index` files, `tsconfig.json` / `jsconfig.json` `paths` and `baseUrl` (with
  `extends` and `references`), the repository's own workspace packages and `package.json`
  `imports`; Node built-ins are standard library, declared npm packages third-party (D-053).
- JS/TS functions with the complexity of ESLint's `complexity` rule, callbacks measured on
  their own (D-054).
- Ruby and Rails (Day 7): `require` and `require_relative` resolved through the `lib/`, `test/`
  and `spec/` folders, and constants resolved as Zeitwerk loads them: the autoload roots of
  Rails applications, engines and gems (D-055), looked up through the enclosing modules as Ruby
  does (D-056). Core and standard library constants are standard library, those of a declared
  gem third-party (D-057).
- Ruby methods (`User#save`, `User.find`) with the complexity of RuboCop's
  `Metrics/CyclomaticComplexity` (D-058).
- Gem dependencies declared in `.gemspec` files (`add_dependency`,
  `add_development_dependency`) are read like those of the `Gemfile` (D-061).
- Architecture metrics (Day 8): the new `architecture` section of the report (schema 1.4) gives
  every file and folder its fan-in, fan-out and instability, every file its complexity (sum and
  maximum of its functions) and its blast radius: how many files depend on it, directly or
  not, and how far away the farthest one is (D-065, D-066).
- Circular dependencies: one `architecture.cycle` finding per group of files that import each
  other, with the shortest circle as evidence (D-063).
- Type-only imports (`if TYPE_CHECKING:`, `import type`, `export type`, imports of `.d.ts`
  files) are marked `type_only` in the graph and left out of the cycles (D-064).
- Findings `architecture.god-module`, for files that many files import and that import many
  (test files and barrels excluded) (D-067), and `code.complex-function`, for functions with a
  complexity above 20 (D-068).
- The terminal summary shows the cycles and the files with the widest blast radius.
- Configuration (Day 9): a `devlens.toml` at the root of the analyzed repository, or a file
  given with `--config`, sets the architecture layers, the thresholds of every rule and the
  ingestion limits; command-line options win (D-071). The repository's own file can only
  lower the limits (D-077); an invalid one is a `config.invalid` finding. Described in
  `docs/configuration.md`.
- Layer rules: layers listed top first, and an `architecture.layer-violation` finding for
  every import into a layer above (D-069). A Rails application without layers gets a minimal
  rule: models must not depend on controllers, helpers or views (D-070).
- Rails rules: `rails.eol-version` for Rails versions past their support (D-072),
  `rails.fat-controller` and `rails.fat-model` (D-073), and `rails.complex-action` for
  controller methods with too much logic (D-074).
- `devlens diagram`: the architecture as a Mermaid or Graphviz diagram of folders, with the
  imports between them, the cycles, the layers and their violations, from a repository or a
  saved JSON report (D-075, D-076).
- Dependencies of a `Gemfile` or `.gemspec` get their exact `locked` version from
  `Gemfile.lock` (D-072).
- Report schema 1.5: `configuration` and `dependencies[].locked`.
- The terminal summary shows the configuration and the layers in effect.

### Changed
- The terminal summary's "Most imported files" table is replaced by "Widest blast radius",
  which still shows how many files import each one.
- The README, in English and Portuguese, describes what DevLens does today, with a recorded
  run, the whole terminal summary and an excerpt of the JSON report; the PyPI page shows both
  languages (D-062).
- Generated files (bundles, `dist/`, code written by tools) stay in the import graph but list
  no functions, so they no longer fill the complexity ranking (D-060).
- Technology detection is about 20 times faster on large repositories (4.0 s → 0.2 s on
  Django), with the same result.

### Fixed
- `--format json` on stdout failed on Windows consoles when the report had characters outside
  the console's code page; the JSON is now always written as UTF-8.
- Analyzing a folder inside a Git repository (an app of a monorepo) now applies the
  repository's `.gitignore` rules and reports its commit (D-059); ignored build copies were
  parsed as code.

## [0.1.0] - 2026-12-17

First release on PyPI, as `devlens-analyzer` (D-041).

### Added
- Stack analysis (Day 4): every dependency declared in `pyproject.toml`, `requirements*.txt`,
  `Pipfile`, `package.json`, `Gemfile`, `go.mod`, `Cargo.toml` and `composer.json`, with its
  version range and scope (D-043); nothing is executed or installed.
- Technology detection from those dependencies and from configuration files: about 90
  frameworks, libraries, databases, test and quality tools, package managers, CI services,
  containers and infrastructure tools, each one with the files that prove it (D-042).
- `stack.invalid-manifest` finding for manifests that cannot be parsed.
- The terminal summary shows the dependencies and the technologies by category.
- Report schema 1.2 (only new optional fields).
- Structure analysis (Day 3): every file gets its `language`, `origin` and `lines` (code /
  comment / blank) from DevLens's own counter (D-036); the new `structure` section of the
  report has the totals, the main language, the languages, every folder with its totals
  (D-040), the ten largest files and the project hygiene checklist (D-038).
- Generated and vendored files are listed but left out of the numbers (D-037).
- Findings: `structure.large-file` (D-039) and `structure.missing-*` (D-038).
- The terminal summary shows the languages, the largest files, the folder tree, the hygiene
  checklist and the findings.
- Report schema 1.1 (only new optional fields; 1.0 consumers keep working).
- `devlens analyze <folder | https URL | owner/repo>`: safe ingestion following ADR 0006
  (shallow clone with the system `git`, no hooks / submodules / LFS / credentials, only
  `https`, size / file-count / time limits, symlinks never followed) (D-030, D-031).
- Report contract (D-022): Pydantic models with `schema_version` 1.0, severity levels and
  rule ids (D-032), and the JSON Schema in `schema/report.schema.json`.
- The report lists every file with its size and status (ok, binary, too large, LFS pointer)
  and everything that was skipped, with the reason (D-035).
- Output: terminal summary, `--format json` and `-o report.json` (D-033); limits configurable
  with `--max-size`, `--max-files`, `--timeout` and `--max-file-size` (D-034).
- `docs/report-format.md` describing the report.
- `ROADMAP.md` with the scope of every session; GitHub milestones per version and one
  issue per Day (D-021).
- ADR 0006: safe repository ingestion policy (D-023).
- Visual direction for the web UI: dark, graph-centric HUD style (D-028).
- Dependabot for GitHub Actions and uv dependencies (D-026).
- Release workflow publishing to PyPI with Trusted Publishing, and `docs/RELEASING.md`
  (D-026).
- `.gitattributes` normalizing line endings to LF.

### Changed
- The distribution is named `devlens-analyzer` on PyPI; the command and the import package
  stay `devlens` (D-041).
- CI also runs the tests on Windows and macOS (Python 3.12) (D-025); the macOS job is
  informational and never blocks a PR (D-029).
- GitHub Actions pinned by commit SHA and updated to their latest releases (D-026).
- Roadmap extended with blast radius, functions per file, churn / ownership / hotspots
  (moved up to v0.3.0), treemap and dependency matrix (D-024).
- Decisions D-021 – D-028 recorded in `DECISIONS.md`.

## [0.0.1] - 2026-11-22

### Added
- Project foundation: `devlens` Python package with a Typer CLI (`--version`, `info`).
- Tooling: uv, ruff, mypy (strict), pytest with an 80% coverage floor, pre-commit.
- CI on GitHub Actions: lint, types and tests on Python 3.11 – 3.14.
- Documentation: bilingual README, `AI_WORKFLOW.md`, `DECISIONS.md`, ADRs 0001 – 0005.
