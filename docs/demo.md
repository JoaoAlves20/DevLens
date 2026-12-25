# The static demo

**https://joaoalves20.github.io/DevLens/**

The dashboard of `devlens serve` on GitHub Pages, with the reports of a few open-source
projects, so anyone can explore DevLens without installing it (Day 19, D-136 to D-139).

| Project | Language | Why |
|---|---|---|
| [pallets/flask](https://github.com/pallets/flask) | Python | A small, well-known library |
| [expressjs/express](https://github.com/expressjs/express) | JavaScript | A small Node.js framework |
| [lobsters/lobsters](https://github.com/lobsters/lobsters) | Ruby on Rails | A Rails application, with its layer rules |
| [vitejs/vite](https://github.com/vitejs/vite) | TypeScript | A large monorepo: the graph starts with its folders closed |
| [JoaoAlves20/DevLens](https://github.com/JoaoAlves20/DevLens) | Python and TypeScript | DevLens analyzing itself |

## How it works

- **The same interface (D-137).** `npm run build:demo` builds `web/` with `DEVLENS_DEMO=1`: the
  pages read files under `data/` instead of the API of `devlens serve`, the home lists the projects
  instead of the form, and nothing can be started, cancelled or deleted. `DEVLENS_BASE_PATH` is the
  folder where the site is published (`/DevLens` on GitHub Pages).
- **The same answers.** [`scripts/demo.py`](../scripts/demo.py) analyzes every repository and
  [`devlens.server.demo`](../src/devlens/server/demo.py) writes the answers of the API as files,
  with the same code as the server; a test compares them with the API.
- **Fixed commits (D-138).** [`demo/repositories.toml`](../demo/repositories.toml) lists each
  repository with the commit to analyze, so the demo changes only when that file changes. DevLens
  itself is analyzed at the commit being published (`commit = "current"`). The vulnerabilities
  are the ones known on the day of the publication.
- **Published with each release (D-139).** The [Demo workflow](../.github/workflows/demo.yml)
  runs on `main`: the Release workflow starts it after publishing a `vX.Y.Z` tag, and it can be
  started by hand (Actions → Demo → Run workflow). Not on the tag itself, because the
  `github-pages` environment only deploys from `main`. Nothing it builds is committed. CI checks on every pull request that the demo still builds.

## Changing the projects

Edit `demo/repositories.toml` (the full SHA of a commit of the default branch, so the Git
history can be read), then run the workflow by hand.

## Seeing it locally

```bash
cd web && npm ci
DEVLENS_BASE_PATH=/DevLens npm run build:demo
cd .. && uv run python scripts/demo.py web/out      # --offline skips the vulnerability checks
mkdir -p ../site && cp -r web/out ../site/DevLens
python -m http.server 8765 --directory ../site      # http://127.0.0.1:8765/DevLens/
```

On Git Bash for Windows, run the build from PowerShell (`$env:DEVLENS_BASE_PATH='/DevLens'`):
Git Bash turns `/DevLens` into a Windows path. `npm run build` afterwards makes the interface of
`devlens serve` again.

## One-time setup

GitHub Pages must publish from GitHub Actions: Settings → Pages → Source: **GitHub Actions**.
