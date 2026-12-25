# Releasing

Releases are published by [`.github/workflows/release.yml`](../.github/workflows/release.yml)
when a tag `vX.Y.Z` is pushed ([D-026](../DECISIONS.md)). PyPI accepts the upload through
**Trusted Publishing**: GitHub proves the identity of the workflow, so no API token is
stored anywhere.

## One-time setup (owner)

1. **PyPI:** sign in at <https://pypi.org>, open *Your account → Publishing → Add a new
   pending publisher* and fill in:

   | Field | Value |
   |---|---|
   | PyPI project name | `devlens-analyzer` (D-041) |
   | Owner | `JoaoAlves20` |
   | Repository name | `DevLens` |
   | Workflow name | `release.yml` |
   | Environment name | `pypi` |

2. **GitHub:** in the repository, open *Settings → Environments → New environment*,
   name it `pypi` and, optionally, add yourself as a required reviewer so every
   publish waits for your approval.

`devlens` and `devlens-cli` were already taken on PyPI, so the distribution is
`devlens-analyzer`; the import package and the command stay `devlens` (D-041).

## Cutting a release

1. Bump `version` in `pyproject.toml` and run `uv lock`.
2. Move the `[Unreleased]` entries of `CHANGELOG.md` to the new version.
3. Regenerate the README previews, so they show the new version, and the PyPI page (its
   text is what PyPI shows for this release):

   ```bash
   uv run --with pillow python scripts/readme_assets.py
   uv run python scripts/pypi_readme.py
   ```

4. Merge that PR, then tag `main`:

   ```bash
   git switch main && git pull
   git tag v0.1.0
   git push origin v0.1.0
   ```

The workflow checks that the tag matches the package version, runs the tests, builds
the wheel and sdist, publishes them to PyPI, creates the GitHub release and starts the
[Demo workflow](../.github/workflows/demo.yml) on `main`, which publishes the
[static demo](demo.md).
