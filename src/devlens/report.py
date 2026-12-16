"""The report contract (D-022).

Every adapter (CLI, web UI, GitHub Action, SARIF export) consumes these models, so they are
versioned with :data:`SCHEMA_VERSION` and exported as a JSON Schema in ``schema/``.

Rules for changing this module:

- Adding an optional field is a *minor* schema change (``1.0`` -> ``1.1``).
- Removing or renaming a field, or changing its meaning, is a *major* change (``1.x`` -> ``2.0``).
- After any change, regenerate the schema: ``uv run python -m devlens.schema``.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = "1.0"

#: Rule ids are grouped by area (D-032): ``structure.large-file``, ``architecture.cycle``.
RULE_ID_PATTERN = r"^[a-z]+(\.[a-z0-9]+(-[a-z0-9]+)*)+$"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Severity(StrEnum):
    """How urgent a finding is (D-032). Maps to SARIF levels and to the UI badges."""

    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class Location(_Model):
    """A place in the analyzed repository. Paths are relative and always use ``/``."""

    path: str
    line: Annotated[int, Field(ge=1)] | None = None
    end_line: Annotated[int, Field(ge=1)] | None = None


class Finding(_Model):
    """One problem or observation, always pointing at evidence."""

    rule_id: Annotated[str, Field(pattern=RULE_ID_PATTERN)]
    severity: Severity
    message: str
    location: Location | None = None


class ToolInfo(_Model):
    name: Literal["devlens"] = "devlens"
    version: str


class Source(_Model):
    """What was analyzed."""

    kind: Literal["remote", "local"]
    #: The HTTPS URL that was cloned, or the absolute local path.
    location: str
    #: Full commit SHA, when the source is a Git repository.
    commit: str | None = None
    branch: str | None = None


class Limits(_Model):
    """Ingestion limits in effect for this analysis (ADR 0006, D-034)."""

    max_repo_bytes: Annotated[int, Field(ge=1)]
    max_files: Annotated[int, Field(ge=1)]
    timeout_seconds: Annotated[int, Field(ge=1)]
    max_file_bytes: Annotated[int, Field(ge=1)]


class FileStatus(StrEnum):
    """Whether a file can be parsed by the analyzers."""

    OK = "ok"
    #: Contains NUL bytes: listed, never parsed.
    BINARY = "binary"
    #: Larger than ``max_file_bytes``: listed, never parsed.
    TOO_LARGE = "too_large"
    #: A Git LFS pointer whose content was not downloaded.
    LFS_POINTER = "lfs_pointer"


class FileEntry(_Model):
    path: str
    size_bytes: Annotated[int, Field(ge=0)]
    status: FileStatus


class SkipReason(StrEnum):
    """Why something in the repository was not read at all (ADR 0006)."""

    SYMLINK = "symlink"
    SYMLINK_OUTSIDE_ROOT = "symlink_outside_root"
    SUBMODULE = "submodule"
    EXCLUDED_DIRECTORY = "excluded_directory"
    UNREADABLE = "unreadable"


class SkippedItem(_Model):
    path: str
    reason: SkipReason


class Totals(_Model):
    files: Annotated[int, Field(ge=0)]
    bytes: Annotated[int, Field(ge=0)]
    skipped: Annotated[int, Field(ge=0)]


class Report(_Model):
    """The full result of ``devlens analyze``."""

    schema_version: Literal["1.0"] = "1.0"
    tool: ToolInfo
    generated_at: datetime
    source: Source
    limits: Limits
    totals: Totals
    #: Every regular file, sorted by path.
    files: list[FileEntry]
    #: Everything that was not read, sorted by path (D-035).
    skipped: list[SkippedItem]
    findings: list[Finding] = Field(default_factory=list)
