# 0006. Safe repository ingestion

- **Status:** Accepted
- **Date:** 2026-12-15
- **Decided by:** João Alves

## Context

DevLens analyzes repositories it does not control: any public Git URL a user pastes,
and later the repositories behind the static demo and the GitHub Action. That code
must be treated as untrusted input. A naive `git clone` followed by a directory walk
can:

- run code from the repository (Git hooks, filters, submodule URLs, LFS smudge
  filters);
- send the user's Git credentials to a third-party host;
- exhaust disk, memory or time on a huge or adversarial repository (millions of
  files, multi-gigabyte blobs, deeply nested trees);
- read files outside the repository through symlinks (for example a link to
  `~/.ssh/id_rsa`) and copy their contents into a report.

## Decision

Ingestion follows a strict policy. All limits are configurable; the defaults below
apply when nothing is set.

### Fetching a remote repository

1. Only `https://` URLs are accepted (no `file://`, `ssh://`, `git://` or `ext::`
   transports).
2. The clone is **shallow** (`--depth 1`), single-branch, and goes to a fresh
   temporary directory that DevLens deletes afterwards.
3. **No hooks**: `core.hooksPath` points to an empty directory.
4. **No submodules**: `--no-recurse-submodules`; submodules are reported as such.
5. **No LFS**: `GIT_LFS_SKIP_SMUDGE=1` and no LFS filter process; LFS pointers are
   reported as such.
6. **No user credentials**: the user's global/system Git config is ignored
   (`GIT_CONFIG_GLOBAL` and `GIT_CONFIG_SYSTEM` set to an empty file),
   `GIT_TERMINAL_PROMPT=0`, and no credential helper.
7. A **timeout** of 5 minutes for the whole fetch.

Deeper history (needed for churn and ownership, [D-024](../../DECISIONS.md)) is an
explicit, separately limited fetch on top of the shallow clone. Since Day 12 (D-090) it
downloads the commits of the last year without file contents (`--filter=blob:none`), with
the same protections and at most 60 seconds. `log.showSignature` is forced off, because the
configuration of a local repository could name a program to check signatures.

### Reading files (remote clones and local paths alike)

| Limit | Default | When exceeded |
|---|---|---|
| Repository size on disk | 500 MB | Analysis stops with a clear error |
| Number of files | 50 000 | Analysis stops with a clear error |
| Size of a single file | 1 MB | File is listed in the structure but not parsed |

- **Symlinks** that resolve outside the repository root are never followed; they are
  listed as skipped. Symlinks inside the root are not followed either (to avoid
  double counting and loops).
- Binary files are detected and not parsed.
- `.git/` and common vendored / generated directories are excluded from parsing.

### Never execute

DevLens never runs, imports, builds or installs anything from the analyzed
repository: no package managers, no `setup.py`, no scripts. Manifests and lockfiles
are read as text and parsed as data.

### The repository's own configuration (added on Day 9, D-071, D-077)

A `devlens.toml` at the root of the analyzed repository is read as TOML data: at most
256 KB, never through a symlink, and an invalid file only produces a `config.invalid`
finding. Its `[limits]` can only **lower** the limits in effect, never raise them, so a
third-party repository cannot lift the protection above. The user's own file, given with
`--config`, and the command-line options are not restricted.

### What stays on disk (added on Day 13, D-104)

The clone is always deleted. The report of a remote repository stays in the user's cache folder
(at most 200 MB), to be reused for the same commit: paths, metrics, findings and author names,
never the content of the files. Before cloning, `git ls-remote` asks for the latest commit, with
the same protections as the clone.

## Alternatives considered

- **Basic policy** (shallow clone without hooks or submodules, no limits): less code,
  but a single huge or adversarial repository can hang the tool or fill the disk.
- **Decide later**: faster start, but it leaves a security debt in the core of the
  engine, which every later feature would build on.
- **Container sandbox (Docker)**: stronger isolation, but contradicts the
  no-Docker, one-command install of [ADR 0003](0003-local-first.md).

## Consequences

- Ingestion needs its own module, tests and fixtures (including hostile fixtures:
  escaping symlinks, oversized files, too many files).
- Every skipped item is visible in the report, so the analysis is honest about what
  it did not read.
- Users with legitimately large repositories can raise the limits explicitly.
