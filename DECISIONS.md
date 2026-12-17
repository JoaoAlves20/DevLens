# Decision Log

Every product and architecture decision in DevLens is made by the project owner
(**João Alves**). The AI pair (Claude) presents the options, the trade-offs and a
recommendation; the owner decides. See [AI_WORKFLOW.md](AI_WORKFLOW.md).

Larger decisions get a full Architecture Decision Record in [`docs/adr/`](docs/adr/).

| ID | Date | Decision | Chosen | Alternatives considered | ADR |
|----|------|----------|--------|-------------------------|-----|
| D-001 | 2026-11-22 | Technology stack | Python engine + FastAPI API + Next.js web | All-TypeScript; other stacks | [0002](docs/adr/0002-technology-stack.md) |
| D-002 | 2026-11-22 | Languages analyzed in v1 | Python, JavaScript/TypeScript, Ruby on Rails (others later via plugins) | Python + JS/TS only | [0005](docs/adr/0005-supported-languages.md) |
| D-003 | 2026-11-22 | Depth of Rails support | Full: `require` + Zeitwerk constant inference + Rails-specific rules | Generic Ruby only | [0005](docs/adr/0005-supported-languages.md) |
| D-004 | 2026-11-22 | v1.0 deliverables | CLI + local web UI + GitHub Action | CLI only; CLI + web | [0002](docs/adr/0002-technology-stack.md) |
| D-005 | 2026-11-22 | AI/LLM in the report | **None for now**; may be revisited later | Optional LLM summary; mandatory LLM | [0004](docs/adr/0004-no-llm-in-v1.md) |
| D-006 | 2026-11-22 | Repository sources | Public repositories + local paths | Private repos via GitHub OAuth | [0003](docs/adr/0003-local-first.md) |
| D-007 | 2026-11-22 | Project language | Code in English, README bilingual (EN / PT-BR) | English only; Portuguese only | — |
| D-008 | 2026-11-22 | Hosting | Local only + static demo on GitHub Pages | Free-tier backend deploy; paid hosting | [0003](docs/adr/0003-local-first.md) |
| D-009 | 2026-11-22 | Local web runtime | `devlens serve`: SQLite + in-process background jobs + bundled front-end | Docker Compose with Postgres + Redis + worker | [0003](docs/adr/0003-local-first.md) |
| D-010 | 2026-11-22 | Git workflow | One branch + PR per feature | Direct commits to `main` | — |
| D-011 | 2026-11-22 | AI transparency | Public `AI_WORKFLOW.md` | Not disclosed | — |
| D-012 | 2026-11-22 | License | MIT | — | — |
| D-013 | 2026-11-22 | Package / command name | `devlens` (fallback `devlens-cli` on PyPI if taken, command stays `devlens`) | `devlens-cli`, `dlens` | — |
| D-014 | 2026-11-22 | Minimum Python version | 3.11+ (CI tests 3.11 – 3.14) | 3.12+, 3.13+ | [0002](docs/adr/0002-technology-stack.md) |
| D-015 | 2026-11-22 | Commit / branch convention | Conventional Commits; branches `feat/…`, `fix/…`, `docs/…` | Scoped conventional commits; free-form | — |
| D-016 | 2026-11-22 | Commit author identity | Configured per repository with the owner's chosen e-mail | Global config by the owner | — |
| D-017 | 2026-11-22 | Who pushes and opens PRs | The AI commits, pushes and opens PRs (via GitHub CLI) | Owner pushes and opens PRs | — |
| D-018 | 2026-11-22 | Merge policy | The AI merges **only after explicit owner approval** and green CI | Auto-merge on green CI; owner merges on GitHub | — |
| D-019 | 2026-11-22 | Repository layout | Single installable Python package (`src/devlens`) holding engine, CLI and API; `web/` and `action/` as adapters | Separate `engine/` and `api/` top-level packages | [0002](docs/adr/0002-technology-stack.md) |
| D-020 | 2026-11-22 | Merge style | Squash merge: one commit per PR on `main` | Merge commit; rebase merge | — |
| D-021 | 2026-12-15 | Roadmap tracking | [`ROADMAP.md`](ROADMAP.md) with the scope of every Day + one GitHub milestone per version + one issue per Day | `ROADMAP.md` only; GitHub issues/milestones only | — |
| D-022 | 2026-12-15 | Report contract | Defined up front (Day 2) as Pydantic models with a `schema_version` and an exported, tested JSON Schema | Plain dataclasses; let the format evolve until v0.3.0 | — |
| D-023 | 2026-12-15 | Repository ingestion safety | Strict policy: shallow clone, no hooks / submodules / LFS / user credentials, size, file-count and time limits, out-of-tree symlinks ignored, nothing from the repository is executed | Basic (no limits); decide later | [0006](docs/adr/0006-safe-repository-ingestion.md) |
| D-024 | 2026-12-15 | Extra analyses in scope | Blast radius and functions per file (v0.2.0); git churn, ownership and hotspots moved up to v0.3.0; treemap and dependency matrix views (v0.4.0) | Keep the original roadmap | — |
| D-025 | 2026-12-15 | CI operating systems | Linux on Python 3.11 – 3.14, plus Windows and macOS on Python 3.12 | Full 3 × 4 matrix; Linux only | — |
| D-026 | 2026-12-15 | CI and dependency maintenance | Dependabot (Actions + uv), Actions pinned by commit SHA, PyPI release workflow with Trusted Publishing | Manual updates; tag-pinned Actions; manual releases | — |
| D-027 | 2026-12-15 | Delivery of D-021 – D-028 | A dedicated "Day 1.5" foundation PR before Day 2; report models and ingestion code land on Day 2 | Everything inside Day 2; one PR per decision | — |
| D-028 | 2026-12-15 | Web UI visual direction | Dark "HUD" style: graph-centric three-panel layout, neon accents on a near-black background, monospaced type (see [docs/design/visual-direction.md](docs/design/visual-direction.md)) | Light dashboard; generic admin template | — |
| D-029 | 2026-12-16 | macOS job in CI | Informational: `continue-on-error`, not required for merging (its runners can stay queued for a long time) | Required, like Linux and Windows; drop macOS | — |
| D-030 | 2026-12-16 | How remote repositories are cloned | The system `git`, called with the hardened environment of ADR 0006 | dulwich (pure Python); GitPython | [0006](docs/adr/0006-safe-repository-ingestion.md) |
| D-031 | 2026-12-16 | Accepted sources | Any `https://` Git URL, a local folder, and the GitHub shorthand `owner/repo`; an existing folder wins over the shorthand | HTTPS + local only; GitHub + local only | — |
| D-032 | 2026-12-16 | Severity and rule ids | Five levels (`info`, `low`, `medium`, `high`, `critical`); rule ids grouped by area (`structure.large-file`, `architecture.cycle`) | SARIF's three levels; numeric codes (`DL101`) | — |
| D-033 | 2026-12-16 | `devlens analyze` output | Terminal summary by default; `--format json` prints the report to stdout, `-o file.json` writes it; progress and errors go to stderr | Always write a file; JSON by default | — |
| D-034 | 2026-12-16 | Configuring the ingestion limits | CLI options now (`--max-size`, `--max-files`, `--timeout`, `--max-file-size`); `devlens.toml` will accept them from Day 9, with the CLI taking precedence | `devlens.toml` now; fixed limits until Day 9 | — |
| D-035 | 2026-12-16 | Content of the Day 2 report | Metadata + inventory of every file (size, status) + everything skipped with its reason | Metadata only | — |
| D-036 | 2026-12-17 | Counting lines of code | Own counter with an explicit table of ~55 languages (file names, extensions, shebangs, line / block comments, multi-line strings); comment markers inside single-line strings are a known limitation | pygount (Pygments); external tokei / scc binaries | — |
| D-037 | 2026-12-17 | Generated and vendored files | Listed in the inventory with `origin` `generated` or `vendored`, left out of the line totals, the languages and the largest files (`vendor/`, `third_party/`, `dist/`, `coverage/`, lockfiles, `*.min.js`, `@generated` / `DO NOT EDIT` headers) | Count everything; leave them out of the report | — |
| D-038 | 2026-12-17 | Project hygiene | Checklist in the report (README, license, tests, CI, lockfile, docs, changelog, contributing guide: present / missing / not applicable, with evidence) + a `structure.missing-*` finding for each missing item (`low`; `info` for docs, changelog and contributing guide) | Checklist only; findings only | — |
| D-039 | 2026-12-17 | `structure.large-file` | `low` from 500 code lines, `medium` from 1000; only `programming` and `markup` files are ranked and judged (a long JSON fixture or README is not a module to split); configurable in `devlens.toml` from Day 9 | 1000 / 2000; no finding until Day 8 | — |
| D-040 | 2026-12-17 | Directory tree in the report | Flat list of every folder with the totals of everything below it (files, bytes, code lines), sorted by path; the terminal draws two levels, largest first. *Proposed in the Day 3 PR and approved by the owner there* | Nested tree in the JSON | — |
| D-041 | 2026-12-17 | Name on PyPI | `devlens-analyzer`: `devlens` and the D-013 fallback `devlens-cli` were already taken by other projects; the command and the import package stay `devlens` | `devlens-scan`; `pydevlens`; publish only on GitHub for now | — |
| D-042 | 2026-12-17 | Technology detection | From declared dependencies and configuration files (Dockerfile, compose, `*.config.*`, CI workflows...), with a catalog of known technologies; each one lists the files that prove it; nothing is executed | Manifests only; manifests + imports (imports arrive with tree-sitter on Day 5) | — |
| D-043 | 2026-12-17 | Declared dependencies | The report lists every declared dependency (name, ecosystem, version range as written, scope, manifest), reused by Day 11; `// indirect` Go requirements are left out; manifests in vendored folders are ignored | Technologies only, dependencies on Day 11 | — |
| D-044 | 2026-12-17 | Releasing v0.1.0 | The Day 4 PR bumps the version and closes the changelog; after the merge the owner does the one-time PyPI / GitHub setup of `docs/RELEASING.md` and the AI pushes the `v0.1.0` tag | A separate release PR | — |
| D-045 | 2026-12-17 | tree-sitter grammars | One official grammar package per language (`tree-sitter-python` now; JavaScript, TypeScript and Ruby on their Days) | `tree-sitter-language-pack` (one 3.5 MB package with 100+ grammars, maintained by a third party) | [0005](docs/adr/0005-supported-languages.md) |
| D-046 | 2026-12-17 | Language plugin interface | An internal `Protocol` (`LanguagePlugin`: `parse` returns imports and functions, `resolver` turns imports into files) with a registry in code ([plugin.py](src/devlens/code/plugin.py)) | Third-party plugins through pip entry points (a public API too early; can be opened later) | [0005](docs/adr/0005-supported-languages.md) |
| D-047 | 2026-12-17 | Resolving Python imports | Roots detected per file (the folder above its top-level package) plus the repository root, closest root first; covers `src/`, monorepos and flat layouts. Imports that are not files are classified `stdlib`, `third_party` (a declared PyPI dependency) or `unresolved`, never guessed; a local module shadows the standard library only in the importing file's own root | Only the repository root and `src/` | — |
| D-048 | 2026-12-17 | Function complexity | Cyclomatic (McCabe), counted as Radon does: 1 + `if` / `elif` / ternary / loops (+1 for their `else`) / `except` (+1 for `try ... else`) / each `and` / `or` / comprehension `for` and `if` / `case` / `assert`; nested functions are measured on their own | Cognitive complexity (SonarSource) | — |
| D-049 | 2026-12-17 | Functions and graph in the report | Functions inside each `files[]` entry; a new `graph` section with `nodes`, `edges` (source, target, the import statements) and `external` (classified imports); networkx only inside the engine. Schema 1.3 | A separate `code` section with flat lists | — |
| D-050 | 2026-12-17 | `.gitignore` in local folders | When the folder is a Git repository, what `git ls-files --others --ignored --exclude-standard` lists is skipped with reason `gitignored` (tracked files are always analyzed; only the repository's own rules apply, not the user's global ones); without Git, nothing changes | A separate issue later | [0006](docs/adr/0006-safe-repository-ingestion.md) |
