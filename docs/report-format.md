# Report format

`devlens analyze ... --format json` produces one JSON document: the **report contract**
([D-022](../DECISIONS.md)). The CLI, the web UI, the GitHub Action and the SARIF export
all read this same structure.

- Models: [`src/devlens/report.py`](../src/devlens/report.py)
- JSON Schema: [`schema/report.schema.json`](../schema/report.schema.json)
- Current `schema_version`: **1.0**

## Versioning

| Change | New version |
|---|---|
| Add an optional field | minor: `1.0` → `1.1` |
| Remove or rename a field, or change its meaning | major: `1.x` → `2.0` |

Consumers should check `schema_version` and accept any `1.x` version.

## Top-level fields

| Field | Description |
|---|---|
| `schema_version` | Version of this contract |
| `tool` | `{"name": "devlens", "version": "..."}` |
| `generated_at` | UTC time of the analysis (ISO 8601, seconds precision) |
| `source` | What was analyzed: `kind` (`remote` or `local`), `location` (URL or absolute path), `commit` and `branch` when it is a Git repository |
| `limits` | Ingestion limits in effect ([ADR 0006](adr/0006-safe-repository-ingestion.md)) |
| `totals` | Number of files, their total size in bytes, number of skipped items |
| `files` | Every regular file, sorted by path (see below) |
| `skipped` | Everything that was not read, sorted by path (see below) |
| `findings` | Problems and observations (empty until the analyzers arrive, from Day 3) |

Paths are always relative to the repository root and use `/`, on every operating system.
Apart from `generated_at`, the same input produces the same report.

## Files

```json
{ "path": "src/app.py", "size_bytes": 1832, "status": "ok" }
```

| `status` | Meaning |
|---|---|
| `ok` | Text file, available to the analyzers |
| `binary` | Contains NUL bytes; listed, never parsed |
| `too_large` | Larger than `limits.max_file_bytes`; listed, never parsed |
| `lfs_pointer` | Git LFS pointer; the real content was not downloaded |

## Skipped items

```json
{ "path": "node_modules", "reason": "excluded_directory" }
```

| `reason` | Meaning |
|---|---|
| `symlink` | Symbolic link (or Windows junction) pointing inside the repository; not followed |
| `symlink_outside_root` | Symbolic link pointing outside the repository; never followed |
| `submodule` | Git submodule; not cloned |
| `excluded_directory` | Dependency or cache folder (`node_modules`, `.venv`, `__pycache__`, ...) |
| `unreadable` | The file or folder could not be read |

The `.git` folder is always ignored and not listed.

## Findings

```json
{
  "rule_id": "structure.large-file",
  "severity": "medium",
  "message": "src/legacy.py has 4 812 lines",
  "location": { "path": "src/legacy.py", "line": 1, "end_line": 4812 }
}
```

- **`rule_id`** ([D-032](../DECISIONS.md)): `<area>.<rule>`, lower case, words separated by
  `-` (`architecture.cycle`, `deps.vulnerable`). Ids never change once released.
- **`severity`**: `info`, `low`, `medium`, `high` or `critical`. For SARIF, `info` and `low`
  map to `note`, `medium` to `warning`, `high` and `critical` to `error`.
- **`location`**: the evidence. `line` and `end_line` start at 1.
