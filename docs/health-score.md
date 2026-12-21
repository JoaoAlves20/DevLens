# Health score

`devlens analyze` ends with a score from 0 to 100 and a grade. This page is the whole formula:
with a JSON report at hand, anybody can redo the math
([`health.py`](../src/devlens/health.py) holds the same constants).

It is a summary to decide where to look first, and to compare a repository with itself over
time. It is not a verdict: two projects with the same score can need very different work, so
the five areas and the findings behind them are always shown next to it.

## The five areas

The score is the weighted mean of five areas, each from 0 to 100 (D-096, D-097).

| Area | Weight | What it looks at |
|---|---:|---|
| Architecture | 25% | Import cycles, god modules, layer violations, Rails out of support |
| Code | 25% | Complex functions, large files, hotspots, fat Rails classes and actions |
| Dependencies | 25% | Known vulnerabilities and packages at least one major version behind |
| Duplication | 15% | Share of the code that is repeated |
| Hygiene | 10% | README, license, tests, CI, lockfile, docs, changelog, contributing guide |

| Grade | A | B | C | D | E |
|---|---|---|---|---|---|
| Score | 90 – 100 | 80 – 89 | 65 – 79 | 50 – 64 | 0 – 49 |

### Architecture and code

Each finding costs points by severity: `info` 0, `low` 1, `medium` 3, `high` 8, `critical` 20.
The points are divided by the size of the project, in thousands of lines of `programming` and
`markup` code (at least 1), so a large project is not punished for being large:

```
architecture = 100 × e^(−points per thousand lines / 1.5)
code         = 100 × e^(−points per thousand lines / 2.5)
```

The curve never reaches 0: fixing something always helps. One point per thousand lines leaves
the architecture at 51 and the code at 67.

- Architecture counts `architecture.*` and `rails.eol-version`.
- Code counts `code.*`, `structure.large-file`, `history.hotspot`, `rails.fat-*` and
  `rails.complex-action`.

### Dependencies

It starts at 100 and loses, down to 0:
- for each package with known vulnerabilities, by its worst one: `critical` 20, `high` 10,
  `medium` 4, `low` 1; **half of that** when the package is transitive;
- 2 for each `deps.outdated` finding (one per lockfile or manifest).

The size of the project does not matter here: one critical vulnerability is as serious in a
small project as in a large one.

### Duplication

4 points for each percent of the code that is repeated: 5% leaves 80, 25% or more leaves 0.

### Hygiene

The share of the items the project has. The changelog, the docs and the contributing guide weigh
1; the others weigh 3. Items that do not apply, such as a lockfile without manifests, are left
out.

## What was not measured

"Not measured" is not "healthy". An area without data has no score: its weight goes to the
others and the report says that the score is **partial** and what is missing (D-098). It happens
to:
- **dependencies** with `--offline`, when OSV.dev does not answer, or when no exact version is
  known;
- **architecture, code and duplication** without files in Python, JavaScript / TypeScript or
  Ruby.

A partial score should not be compared with a complete one. When only the hygiene could be
measured there is no score at all: which files exist says nothing about the code.

Smaller gaps do not remove an area, but its `detail` mentions them: dependencies without a known
version, incomplete online checks, or the code without the Git history (`--history off`), and so
without hotspots.

## What changes the score

- **`devlens.toml`**: findings follow its thresholds and layers, so the score does too. Compare
  scores made with the same configuration.
- **Time**: new vulnerabilities and releases are published every day, and Rails versions reach
  their end of life. The other areas only change with the code.

## Checked on

The formula was chosen among three, on ten projects (December 2026):

| Project | Score | Architecture | Code | Dependencies | Duplication | Hygiene |
|---|---:|---:|---:|---:|---:|---:|
| memory-card | 92 (A) | 100 | 72 | 100 | 95 | 94 |
| devlens | 85 (B) | 100 | 42 | 100 | 98 | 94 |
| express | 84 (B) | 100 | 78 | 94 | 56 | 72 |
| requests | 82 (B) | 79 | 59 | 98 | 95 | 83 |
| fastapi | 71 (C) | 95 | 57 | 98 | 0 | 89 |
| axios | 62 (D) | 100 | 51 | 34 | 36 | 100 |
| flask | 60 (D) | 51 | 62 | 32 | 91 | 100 |
| devise | 59 (D) | 65 | 85 | 0 | 92 | 78 |
| vite | 57 (D) | 35 | 31 | 80 | 77 | 94 |
| lobsters | 57 (D) | 52 | 57 | 24 | 93 | 94 |

Examples, tests and playgrounds are part of the repository and count: the duplication of fastapi
is its documentation, with the same example for each Python version.
