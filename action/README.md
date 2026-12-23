# The DevLens GitHub Action

On each pull request it analyzes the base commit and the pull request, then comments with what
changed:

- the health score before and after;
- the score of each area;
- the findings the pull request adds, at most ten, the most severe first;
- how many findings it resolves.

It edits that one comment on every push. It also sends the findings to GitHub code scanning, and
it can fail the check when the pull request adds severe findings.

```yaml
# .github/workflows/devlens.yml
name: DevLens
on:
  pull_request:

permissions:
  contents: read
  pull-requests: write    # the comment
  security-events: write  # code scanning

jobs:
  devlens:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0  # the Git history: changes per file and hotspots
      - uses: JoaoAlves20/DevLens@main  # a release tag once one has the action (v1.0.0)
        with:
          fail-on: high   # optional
```

## Inputs

| Input | Default | What it does |
|---|---|---|
| `path` | `.` | The folder to analyze, relative to the workspace |
| `fail-on` | empty | Fails when the pull request adds a finding this severe or worse: `critical`, `high`, `medium`, `low` or `info`. Findings that were already there never fail. Empty: never fails |
| `comment` | `true` | Comments on the pull request and updates the comment on every push |
| `upload-sarif` | `true` | Sends the findings to code scanning. A private repository without GitHub Advanced Security gets a warning, and the job goes on |
| `offline` | `false` | Skips looking up vulnerabilities, latest versions and licenses online |
| `token` | `github.token` | The token used for the comment |

## Outputs

| Output | What it holds |
|---|---|
| `score` | The health score of the analyzed commit |
| `change` | The change from the base of the pull request; empty when the two analyses did not measure the same areas |
| `new-findings` | How many findings the pull request adds |
| `report` | The path of the JSON report |

## How it works

1. Installs DevLens from the action's own files, so the action and the tool are always the same
   version: `JoaoAlves20/DevLens@v1.0.0` will run DevLens 1.0.0.
2. Analyzes the commit that was checked out.
3. In a pull request, it also analyzes the base commit (`github.event.pull_request.base.sha`) in a
   Git worktree. It fetches that commit when the checkout is shallow.
4. Compares the two analyses with `devlens compare`. A finding counts as new when the base did not
   have it, matched by rule, file, severity and message. Line numbers and other numbers are left
   out, so code that only moved, or a function that grew a little, does not count as new.
5. Writes the result to the job summary and to the comment. Outside a pull request it writes the
   summary of the analysis instead.
6. Sends the SARIF to code scanning, in the `devlens` category.

The project analyzed is never sent anywhere. The vulnerability checks send only package names and
versions, as `devlens analyze` does.

A pull request from a fork gets a read-only token, so the action cannot comment there. The result
is still in the job summary.

## The same comparison without the action

```bash
devlens analyze . -o head.json
git worktree add ../base main && devlens analyze ../base -o base.json
devlens compare base.json head.json                 # in the terminal
devlens compare base.json head.json -o comment.md   # Markdown, as in the comment
devlens compare base.json head.json -f json         # for scripts
devlens compare base.json head.json --fail-on high  # exit code 1 for new high or critical findings
```
