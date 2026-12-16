# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the
project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- `ROADMAP.md` with the scope of every session; GitHub milestones per version and one
  issue per Day (D-021).
- ADR 0006: safe repository ingestion policy (D-023).
- Visual direction for the web UI: dark, graph-centric HUD style (D-028).
- Dependabot for GitHub Actions and uv dependencies (D-026).
- Release workflow publishing to PyPI with Trusted Publishing, and `docs/RELEASING.md`
  (D-026).
- `.gitattributes` normalizing line endings to LF.

### Changed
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
