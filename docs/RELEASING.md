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
   | PyPI project name | `devlens` (or `devlens-cli` if taken, see D-013) |
   | Owner | `JoaoAlves20` |
   | Repository name | `DevLens` |
   | Workflow name | `release.yml` |
   | Environment name | `pypi` |

2. **GitHub:** in the repository, open *Settings → Environments → New environment*,
   name it `pypi` and, optionally, add yourself as a required reviewer so every
   publish waits for your approval.

If the project name on PyPI differs from `devlens`, update `name` in `pyproject.toml`
and the environment URL in `release.yml` in the same PR.

## Cutting a release

1. Bump `version` in `pyproject.toml` and run `uv lock`.
2. Move the `[Unreleased]` entries of `CHANGELOG.md` to the new version.
3. Merge that PR, then tag `main`:

   ```bash
   git switch main && git pull
   git tag v0.1.0
   git push origin v0.1.0
   ```

The workflow checks that the tag matches the package version, runs the tests, builds
the wheel and sdist, publishes them to PyPI and creates the GitHub release.
