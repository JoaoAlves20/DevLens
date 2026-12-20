"""``devlens.toml``: layers, thresholds and ingestion limits (D-071, D-077).

Where the file comes from:

- ``--config FILE`` (the user's own file) replaces everything else and may set any limit;
- otherwise the ``devlens.toml`` at the root of the analyzed repository, read as data (TOML,
  nothing executed). It is someone else's file when the repository is remote, so its limits
  can only *tighten* the ones in effect (D-077), and an invalid file becomes a
  ``config.invalid`` finding instead of stopping the analysis.

Options given on the command line always win (D-034).

Example::

    [limits]
    max_files = 20000
    max_file_size = "512KB"

    [thresholds]
    large_file = { low = 400, medium = 800 }
    complex_function = { medium = 15, high = 30 }

    [[layers]]
    name = "controllers"
    paths = ["app/controllers/**"]

    [[layers]]
    name = "models"
    paths = ["app/models/**"]
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from devlens.errors import DevLensError
from devlens.report import Layer, Limits, Thresholds

#: The name looked up at the root of the analyzed repository.
FILE_NAME = "devlens.toml"
#: A configuration is a few lines; anything larger is not read (ADR 0006).
MAX_BYTES = 256 * 1024

_SIZE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(B|KB|MB|GB)?\s*$", re.IGNORECASE)
_UNITS = {"B": 1, "KB": 1024, "MB": 1024**2, "GB": 1024**3}


class ConfigError(DevLensError):
    """The configuration file cannot be used."""


def parse_size(text: str | int) -> int:
    """``"500MB"`` -> bytes; units are binary (1 MB = 1024² bytes); a bare number is bytes."""
    if isinstance(text, int):
        value: float = text
    else:
        match = _SIZE.match(text)
        if not match:
            raise ValueError(f"{text!r} is not a size such as 500MB, 2GB or 750KB")
        value = float(match[1]) * _UNITS[(match[2] or "B").upper()]
    if value < 1:
        raise ValueError("a size must be at least 1 byte")
    return int(value)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class LimitsSection(_Strict):
    max_size: int | None = None
    max_files: Annotated[int, Field(ge=1)] | None = None
    max_file_size: int | None = None
    timeout: Annotated[int, Field(ge=1)] | None = None

    @field_validator("max_size", "max_file_size", mode="before")
    @classmethod
    def _size(cls, value: Any) -> Any:
        return None if value is None else parse_size(value)

    def as_limits(self) -> dict[str, int]:
        """The fields that are set, named as in :class:`~devlens.report.Limits`."""
        values = {
            "max_repo_bytes": self.max_size,
            "max_files": self.max_files,
            "max_file_bytes": self.max_file_size,
            "timeout_seconds": self.timeout,
        }
        return {key: value for key, value in values.items() if value is not None}


class ConfigFile(_Strict):
    limits: LimitsSection = LimitsSection()
    thresholds: Thresholds = Thresholds()
    layers: list[Layer] = Field(default_factory=list)

    @field_validator("layers")
    @classmethod
    def _unique_layers(cls, layers: list[Layer]) -> list[Layer]:
        names = [layer.name for layer in layers]
        duplicated = sorted({name for name in names if names.count(name) > 1})
        if duplicated:
            raise ValueError(f"layer names must be unique: {', '.join(duplicated)}")
        for layer in layers:
            for pattern in layer.paths:
                if pattern.startswith("/") or ".." in pattern.split("/"):
                    raise ValueError(f"{pattern!r} must be relative to the repository root")
        return layers


def load(path: Path, *, label: str | None = None) -> ConfigFile:
    """Read and validate one file; ``label`` names it in error messages."""
    name = label or str(path)
    try:
        if path.stat().st_size > MAX_BYTES:
            raise ConfigError(f"{name} is larger than {MAX_BYTES // 1024} KB")
        text = path.read_bytes().decode("utf-8", errors="replace").removeprefix("\ufeff")
    except OSError as error:
        raise ConfigError(f"{name} cannot be read: {error.strerror or error}") from None
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{name} is not valid TOML: {error}") from None
    try:
        return ConfigFile.model_validate(data)
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in e['loc']) or 'file'}: {e['msg']}"
            for e in error.errors()
        )
        raise ConfigError(f"{name} is not a valid DevLens configuration: {problems}") from None


def repository_file(root: Path) -> Path | None:
    """The ``devlens.toml`` at the root of ``root``, if it is a regular file (a symlink is never
    followed, ADR 0006)."""
    candidate = root / FILE_NAME
    return candidate if candidate.is_file() and not candidate.is_symlink() else None


@dataclass(frozen=True)
class LimitRequest:
    """The limits a caller asks for, and which of them it chose explicitly (D-034, D-077)."""

    values: Limits
    #: Field names of :class:`~devlens.report.Limits` set on purpose (command-line options):
    #: they win over any file.
    explicit: frozenset[str] = frozenset()

    def with_file(self, section: LimitsSection, *, trusted: bool) -> Limits:
        """Apply a file's ``[limits]``: any value when ``trusted`` (``--config``), only lower
        ones otherwise (the analyzed repository's own file)."""
        update: dict[str, int] = {}
        for key, value in section.as_limits().items():
            if key in self.explicit:
                continue
            current = getattr(self.values, key)
            update[key] = value if trusted else min(value, current)
        return self.values.model_copy(update=update)


# ------------------------------------------------------------------------------------ globs


def matcher(patterns: Sequence[str]) -> re.Pattern[str]:
    """One expression for a layer's patterns: ``*`` and ``?`` stay inside a folder, ``**``
    crosses folders (``**/`` may also match nothing)."""
    return _compiled(tuple(patterns))


@cache
def _compiled(patterns: tuple[str, ...]) -> re.Pattern[str]:
    return re.compile("|".join(f"(?:{_translate(p.strip('/'))})" for p in patterns))


def _translate(pattern: str) -> str:
    out = []
    i = 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    # A folder pattern (``app/models``) also covers what is inside it.
    return "".join(out) + "(?:/.*)?$"


__all__ = [
    "FILE_NAME",
    "ConfigError",
    "ConfigFile",
    "LimitRequest",
    "LimitsSection",
    "load",
    "matcher",
    "parse_size",
    "repository_file",
]
