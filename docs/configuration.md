# Configuration: `devlens.toml`

DevLens works without any configuration. A `devlens.toml` lets a project declare its
architecture layers and change when findings are reported, and lets the user change the
ingestion limits.

## Where it is read from

1. **`--config FILE`**: your own file. It replaces any `devlens.toml` of the analyzed
   repository and can set any value.
2. Otherwise, the **`devlens.toml` at the root of the analyzed repository**, so a project
   can keep its rules next to its code. It is read as TOML data: at most 256 KB, never
   through a symlink. When it is invalid, the analysis goes on with the defaults and reports
   a `config.invalid` finding.
3. **Command-line options** (`--max-size`, `--max-files`, `--timeout`, `--max-file-size`)
   win over any file.

The configuration in effect is in the report, under `configuration`
([report format](report-format.md#configuration)).

## Example

```toml
[limits]
max_files = 20000
max_file_size = "512KB"

[thresholds]
large_file = { low = 400, medium = 800 }
complex_function = { medium = 15, high = 30 }

[thresholds.fat_model]
low = { lines = 250, methods = 25 }
medium = { lines = 500, methods = 50 }

[[layers]]
name = "controllers"
paths = ["app/controllers/**"]

[[layers]]
name = "services"
paths = ["app/services/**"]

[[layers]]
name = "models"
paths = ["app/models/**", "lib/domain/**"]
```

Unknown keys are errors, so a typo never goes unnoticed.

## `[limits]`

The ingestion limits of [ADR 0006](adr/0006-safe-repository-ingestion.md).

| Key | Default | Meaning |
|---|---|---|
| `max_size` | `"500MB"` | Largest repository accepted |
| `max_files` | `50000` | Most files accepted |
| `max_file_size` | `"1MB"` | Larger files are listed but not parsed |
| `timeout` | `300` | Seconds allowed for cloning |

Sizes are a number of bytes or a text with `B`, `KB`, `MB` or `GB` (binary units).

**The analyzed repository's own file can only lower these limits** (D-077). A third-party
repository must not be able to lift the protection against huge repositories. Its clone
also happens before its file can be read, so in a remote repository only `max_files` and
`max_file_size` can be tightened. A `--config` file can set any value.

## `[thresholds]`

When each rule reports a finding. Every key is optional; what is not set keeps its default.

| Key | Default | Rule |
|---|---|---|
| `large_file` | `{ low = 500, medium = 1000 }` | `structure.large-file` **from** this many code lines (D-039) |
| `god_module` | `{ fan_in = 10, fan_out = 10 }` | `architecture.god-module` from this fan-in **and** fan-out (D-067) |
| `complex_function` | `{ medium = 20, high = 40 }` | `code.complex-function` **above** these complexities (D-068) |
| `complex_action` | `{ low = 10 }` | `rails.complex-action` above this complexity (D-074) |
| `duplication` | `{ min_tokens = 75, min_lines = 8, medium = 30 }` | `duplication.clone` for copies of at least `min_tokens` tokens (20 or more) **and** `min_lines` lines (D-079); `medium` **from** this many lines, `low` below (D-082) |
| `hotspot` | `low = { commits = 10, complexity = 15 }`, `medium = { commits = 20, complexity = 20 }` | `history.hotspot` **from** this many commits in the period with a function **above** this complexity (D-092) |
| `fat_controller` | `low = { lines = 200, methods = 20 }`, `medium = { lines = 400, methods = 40 }` | `rails.fat-controller` above either value (D-073) |
| `fat_model` | `low = { lines = 300, methods = 30 }`, `medium = { lines = 600, methods = 60 }` | `rails.fat-model` above either value (D-073) |

## `[[layers]]`

The architecture as layers, **listed top first** (D-069). A file may import the layers
below its own; importing a layer above it is an `architecture.layer-violation`.

- `name`: unique.
- `paths`: glob patterns relative to the repository root. `*` and `?` stay inside a folder,
  `**` crosses folders, and `**/` may match nothing (`**/app/models/**` also matches
  `app/models/user.rb`). A folder (`app/models`) covers everything inside it.
- A file matched by two layers belongs to the first one; a file in no layer has no rule.
- Type-only imports count: they are still a dependency of the design.

**Without layers in the file, a Rails application** (with a `rails` or `railties` gem) gets
a minimal rule (D-070): `presentation` (controllers, helpers and views) above `models`. So
a model must not depend on a controller, a helper or a view, while models calling jobs and
mailers stay allowed. Declaring `[[layers]]` replaces this rule.
