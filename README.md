# DevLens

[![CI](https://github.com/JoaoAlves20/DevLens/actions/workflows/ci.yml/badge.svg)](https://github.com/JoaoAlves20/DevLens/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/devlens-analyzer)](https://pypi.org/project/devlens-analyzer/)
![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13%20%7C%203.14-blue)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

**English** · [Português](README.pt-BR.md)

> Static engineering analysis for code repositories.

DevLens takes a Git repository (a public URL or a local folder) and produces a technical
report about it: how it is structured, what it is built with, how its files depend on each
other, where they form cycles, which files a change would ripple through, which functions are
the most complex, and what to look at first.

**It is not a chatbot that reads code.** Everything comes from deterministic analysis
(parsing, dependency graphs and metrics), points to the exact file and line, and the same
input always gives the same report (only the online checks of the dependencies follow what is
published; `--offline` skips them). Nothing from the analyzed repository is ever executed.

![devlens analyze lobsters/lobsters](docs/images/demo.gif)

**Try it without installing anything:** the [live demo](https://joaoalves20.github.io/DevLens/) is the dashboard of
`devlens serve` with the reports of flask, express, lobsters, vite and DevLens itself
([how it is made](docs/demo.md)).

## What it does today

| Area | What DevLens reports |
|---|---|
| **Structure** | Files and lines of code (code, comment, blank) per language, the folder tree with its size, the largest files, and whether files are authored, generated or vendored |
| **Project hygiene** | README, license, tests, CI, lockfile, docs, changelog and contributing guide, each with the files that prove it |
| **Stack** | Dependencies declared in `pyproject.toml`, `requirements*.txt`, `Pipfile`, `package.json`, `Gemfile`, `*.gemspec`, `go.mod`, `Cargo.toml` and `composer.json`; frameworks, databases, test and quality tools, package managers, CI and containers, with the evidence for each |
| **Import graph** | Which file imports which, for **Python**, **JavaScript / TypeScript** and **Ruby / Rails**, plus every external import classified as standard library, third-party (a declared dependency) or unresolved |
| **Functions** | Every function and method per file, with its lines, lines of code and cyclomatic complexity |
| **Architecture** | Circular dependencies with their shortest circle, fan-in / fan-out and instability of every file and folder, and the **blast radius** of every file: how many files depend on it, directly or not, and how far away |
| **Layers** | Your architecture as layers in a [`devlens.toml`](docs/configuration.md) (controllers → services → models) and every import that goes up a layer; Rails applications get a minimal rule out of the box (models must not depend on controllers, helpers or views) |
| **Rails** | Rails versions past their support (from `Gemfile.lock`), fat controllers and models, controller actions with too much logic |
| **Diagrams** | `devlens diagram`: the architecture as Mermaid or Graphviz, folders and the imports between them, with cycles, layers and violations highlighted |
| **Duplication** | Copied code in Python, JavaScript / TypeScript and Ruby, also when the identifiers were renamed: how much of the code is repeated, and every group of copies with all its locations |
| **Dependencies** | The exact versions in `package-lock.json`, `yarn.lock`, `pnpm-lock.yaml`, `uv.lock`, `poetry.lock` and `Gemfile.lock`: known vulnerabilities ([OSV.dev](https://osv.dev)) of direct and transitive packages with the version that fixes them, how far behind the direct ones are, and their licenses. What cannot be checked is listed |
| **Git history** | How often each file changed in the last year, who changed it, and the **hotspots**: files that change a lot and are complex, where a refactoring pays off most. Names only, never e-mail addresses |
| **Health score** | A score from 0 to 100 and a grade, from five areas (architecture, code, dependencies, duplication, hygiene), with a [public formula](docs/health-score.md). What could not be measured is said, never counted as healthy |
| **Reports** | A web page in a single file, in English and Portuguese, a Markdown summary for pull requests, SARIF for GitHub code scanning and editors, and JSON |
| **Findings** | Vulnerable and outdated packages, hotspots, cycles, layer violations, god modules, overly complex functions, duplicated code, Rails problems, large files, missing hygiene items and lockfiles, manifests that cannot be read, each with a severity and a location. Every threshold can be changed in `devlens.toml` |

The terminal shows a summary; `-o report.html` writes a page with everything and
`-o report.json` the full data, described in
[docs/report-format.md](docs/report-format.md) and validated by a
[JSON Schema](schema/report.schema.json).

### Numbers you can check

The complexity of each function is the same number the reference tool of its language gives,
verified on real projects:

| Language | Same as | Checked on |
|---|---|---|
| Python | [Radon](https://radon.readthedocs.io/) | DevLens itself: 240 of 240 functions |
| JavaScript / TypeScript | ESLint's `complexity` rule | express, axios, zod, vite: 28 403 of 28 403 functions |
| Ruby | RuboCop's `Metrics/CyclomaticComplexity` | mastodon, lobsters, devise, sidekiq: 12 027 of 12 027 methods |

Imports are resolved the way each language does it:
- **Python:** packages, `src/` layouts and monorepos.
- **JavaScript / TypeScript:** relative paths, `tsconfig.json` / `jsconfig.json` `paths`, workspaces and `package.json` `imports`.
- **Ruby:** `require`, `require_relative` and Rails / Zeitwerk constants, looked up through the enclosing modules as Ruby does.

What cannot be known without running the code is marked `unresolved`, never guessed.

Large repositories fit on a laptop (Intel i5-12450H): django/django, 7 109 files and 550 000
lines of code, takes 11 s and 320 MB of memory; discourse/discourse, 29 420 files and 2.9 million
lines, takes about a minute and 1.1 GB.

## Install

DevLens needs Python 3.11 or later; analyzing a remote repository also needs `git`.

```bash
pipx install devlens-analyzer     # or: uv tool install devlens-analyzer
devlens --version
```

The package is called `devlens-analyzer` on PyPI because `devlens` was already taken
([D-041](DECISIONS.md)); the command is `devlens`.

## Usage

```bash
devlens analyze owner/repo                      # a GitHub repository: summary in the terminal
devlens analyze https://gitlab.com/group/repo   # any public https:// Git URL
devlens analyze ./my-project                    # a local folder
devlens analyze ./my-project -o report.html     # a page to open in the browser
devlens analyze . -o report.json -o report.md   # several formats from one analysis
devlens analyze owner/repo --format json | jq . # JSON on stdout (progress goes to stderr)
devlens analyze ./my-project --offline          # no online check of the dependencies
devlens analyze owner/repo --history 90         # only the last 90 days of Git history
devlens analyze ./my-project -c rules.toml      # your own configuration instead of the repo's
devlens diagram owner/repo                      # the architecture as a Mermaid diagram
devlens diagram report.json -f dot -o arch.dot  # Graphviz, from a saved report
devlens compare base.json head.json             # what changed between two saved reports
devlens compare base.json head.json --fail-on high # exit code 1 for a new high or critical finding
devlens info                                    # what this version analyzes
```

| Option | Default | Meaning |
|---|---|---|
| `-f`, `--format` | `text` | `text`: summary in the terminal; `json`: the full report; `html`: a page; `markdown`: a short summary; `sarif`: the findings |
| `-o`, `--output` | | Write the report to a `.json`, `.html`, `.md` or `.sarif` file; can be repeated |
| `--max-size` | `500MB` | Largest repository accepted |
| `--max-files` | `50000` | Most files accepted |
| `--max-file-size` | `1MB` | Larger files are listed but not parsed |
| `--timeout` | `300` | Seconds allowed for cloning |
| `--offline` | | Do not look up vulnerabilities, latest versions and licenses online |
| `--history` | `365` | Git history to read, in days before the analyzed commit; `all` or `off` |
| `--no-cache` | | Analyze a remote repository again even if this commit was analyzed before |
| `-c`, `--config` | | A `devlens.toml` to use instead of the repository's own ([configuration](docs/configuration.md)) |

`devlens diagram` takes the same options, plus `--format mermaid|dot`, `--depth N` (folder
levels; by default the folders with the most imports are opened while the diagram fits 30
nodes) and `-o file`.

**In the browser:** `devlens serve` opens a local dashboard to analyze repositories and folders and
keep their reports, showing how the score of each project changed. Its interactive dependency graph
lights the blast radius of a file: every file a change there can reach. A treemap shows where the
large and complex files are, a matrix counts the imports between folders, and every finding can be
filtered by severity, area, rule, folder and text. Only this computer can open it
([details](docs/serve.md)).

![The dependency graph of pallets/flask in devlens serve, with the blast radius of signals.py lit](docs/images/dashboard.png)

**In pull requests:** the GitHub Action analyzes the base and the pull request and keeps one
comment up to date with the change in health score, the findings the pull request adds and those
it resolves. It sends the findings to code scanning, and with `fail-on: high` it fails the check
when the pull request adds a high or critical finding ([details](action/README.md)). Outside
GitHub, `devlens compare base.json head.json` does the same comparison.

**The same commit is analyzed once.** The report of a remote repository is kept in your cache
folder (`%LOCALAPPDATA%\devlens\cache`, `~/Library/Caches/devlens` or `~/.cache/devlens`; change it
with `DEVLENS_CACHE_DIR`): vite takes 5 s the first time and 1.5 s the next. The vulnerabilities and
latest versions are always checked again.

**Safe by design** ([ADR 0006](docs/adr/0006-safe-repository-ingestion.md)):
- Remote repositories are cloned shallowly into a temporary folder that is deleted afterwards.
- For the history, only the commits and the names of the files they changed are downloaded, not the old contents.
- The clone runs without hooks, submodules, LFS or your Git credentials.
- Files are read as data and never executed.
- In a local Git repository, files ignored by `.gitignore` are skipped.
- Everything runs on your machine: there is no hosted service.
- The dependency checks send package names and versions, and nothing else, to OSV.dev, PyPI, npm and RubyGems. Packages the lockfile places in a private registry are not sent; `pnpm-lock.yaml`, recent `yarn.lock` files and manifests usually do not say the registry, so with private packages there use `--offline`, which sends nothing.

## What the results look like

The HTML report of `lobsters/lobsters`:

![HTML report of lobsters/lobsters](docs/images/report.png)

<details>
<summary>The whole terminal summary of <code>devlens analyze lobsters/lobsters</code></summary>

![DevLens summary of lobsters/lobsters](docs/images/summary.png)

</details>

An excerpt of the JSON report of the same repository:

```json
{
  "files": [
    {
      "path": "app/controllers/about_controller.rb",
      "language": "Ruby",
      "origin": "authored",
      "lines": { "code": 34, "comment": 0, "blank": 4 },
      "functions": [
        {
          "name": "AboutController#four_oh_four",
          "line": 5,
          "end_line": 9,
          "code_lines": 5,
          "complexity": 1
        }
      ]
    }
  ],
  "graph": {
    "edges": [
      {
        "source": "Rakefile",
        "target": "config/application.rb",
        "imports": [
          { "module": "config/application", "line": 4, "type_only": false },
          { "module": "Lobsters::Application", "line": 6, "type_only": false }
        ]
      }
    ],
    "external": [
      {
        "path": ".active_record_doctor.rb",
        "line": 1,
        "module": "ActiveRecordDoctor",
        "kind": "third_party",
        "package": "active_record_doctor"
      }
    ]
  },
  "architecture": {
    "files": [
      {
        "path": "app/models/application_record.rb",
        "fan_in": 41,
        "fan_out": 0,
        "instability": 0.0,
        "functions": 0,
        "complexity": 0,
        "max_complexity": 0,
        "dependents": 354,
        "depth": 4
      }
    ]
  }
}
```

The architecture of DevLens itself, drawn by `devlens diagram JoaoAlves20/DevLens` (GitHub
renders Mermaid; red arrows close a cycle, dashed orange ones break a layer rule):

```mermaid
flowchart TB
  n0["scripts<br/><small>2 files</small>"]
  n1["src/devlens<br/><small>9 files</small>"]
  n2["src/devlens/architecture<br/><small>1 file</small>"]
  n3["src/devlens/code<br/><small>8 files</small>"]
  n4["src/devlens/dependencies<br/><small>5 files</small>"]
  n5["src/devlens/duplication<br/><small>1 file</small>"]
  n6["src/devlens/ingest<br/><small>4 files</small>"]
  n7["src/devlens/rails<br/><small>1 file</small>"]
  n8["src/devlens/stack<br/><small>4 files</small>"]
  n9["src/devlens/structure<br/><small>5 files</small>"]
  n10["tests<br/><small>26 files</small>"]
  n0 -->|2| n1
  n1 -->|2| n2
  n1 -->|1| n3
  n1 -->|1| n4
  n1 -->|1| n5
  n1 -->|3| n6
  n1 -->|1| n7
  n1 -->|2| n8
  n1 -->|2| n9
  n2 -->|2| n1
  n2 -->|1| n3
  n2 -->|1| n9
  n3 -->|6| n1
  n3 -->|5| n9
  n4 -->|5| n1
  n4 -->|1| n8
  n5 -->|1| n1
  n5 -->|1| n3
  n6 -->|4| n1
  n7 -->|1| n1
  n7 -->|1| n8
  n8 -->|4| n1
  n9 -->|5| n1
  n10 -->|33| n1
  n10 -->|1| n2
  n10 -->|13| n3
  n10 -->|6| n4
  n10 -->|1| n5
  n10 -->|3| n6
  n10 -->|1| n7
  n10 -->|5| n8
  n10 -->|6| n9
```

## Development

Requires [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/JoaoAlves20/DevLens.git
cd DevLens
uv sync                       # create the virtualenv and install dependencies
uv run pre-commit install     # run lint and type checks before every commit

uv run devlens --version
uv run pytest                 # tests + coverage
uv run ruff check .           # lint
uv run mypy                   # strict type checking
uv run python -m devlens.schema         # regenerate schema/report.schema.json after model changes
uv run python scripts/pypi_readme.py    # regenerate the PyPI page after editing a README
uv run --with pillow python scripts/readme_assets.py   # regenerate the previews above
```

The interface of `devlens serve` is in [web/](web/README.md) (Node 24); the same interface makes
the [static demo](docs/demo.md).

## How this project is built

DevLens is built by **João Alves acting as owner and AI orchestrator**, with Claude as
the implementer. Every product and architecture decision is made by the owner and
recorded:

- [AI_WORKFLOW.md](AI_WORKFLOW.md): roles, rules and the session loop
- [DECISIONS.md](DECISIONS.md): log of every decision
- [docs/adr/](docs/adr/): architecture decision records
- [ROADMAP.md](ROADMAP.md): scope of every session
- [CHANGELOG.md](CHANGELOG.md): what changed in each version

## Roadmap

The scope of every session is in [ROADMAP.md](ROADMAP.md), with one issue per Day and
one [milestone](https://github.com/JoaoAlves20/DevLens/milestones) per version.

| Phase | Milestone | Content |
|---|---|---|
| 1. Engine and CLI | v0.1.0 ✅ | Safe ingestion, report contract, structure and technology detection |
| | v0.2.0 ✅ | Import graphs (Python, JS/TS, Ruby/Zeitwerk), functions per file, architecture metrics, blast radius, layer and Rails rules, diagrams |
| | v0.3.0 ✅ | Duplication, dependencies and vulnerabilities, churn / ownership / hotspots, health score, reports, cache by commit |
| 2. Local web UI | v0.4.0 ✅ | `devlens serve`, HUD dashboard, interactive graph, treemap, matrix, findings explorer |
| 3. Launch | v1.0.0 ✅ | GitHub Action, [static demo](https://joaoalves20.github.io/DevLens/), hardening |
| 4. New analyses | v1.1.0 | Dead files, unused exports, test coverage, health over time |
| 5. Version 2 | v2.0.0 | Report schema 2.0, public plugin API, health score v2; Go, Rust, Java, Kotlin, C# and PHP |
| 6. Integrations | v2.1.0 | pre-commit hook, GitLab CI, VS Code extension |

## License

[MIT](LICENSE)
