"""Telling authored files from generated and vendored ones (D-037).

Generated and vendored files stay in the inventory, but they do not count in the line totals,
the languages or the largest files: the numbers describe the code the team writes.
The rules follow GitHub Linguist's most common ones.
"""

from __future__ import annotations

import re
from pathlib import PurePosixPath

from devlens.report import FileOrigin

VENDOR_DIRS = frozenset(
    {"vendor", "vendors", "third_party", "third-party", "thirdparty", "Godeps", "bower_components"}
)
#: Build output and test coverage reports; ``.next`` and ``_next`` are what Next.js builds and
#: exports (D-134).
GENERATED_DIRS = frozenset({"dist", "coverage", "htmlcov", ".next", "_next"})
LOCKFILES = frozenset(
    {
        "package-lock.json",
        "npm-shrinkwrap.json",
        "yarn.lock",
        "pnpm-lock.yaml",
        "bun.lock",
        "bun.lockb",
        "uv.lock",
        "poetry.lock",
        "pdm.lock",
        "Pipfile.lock",
        "Gemfile.lock",
        "Cargo.lock",
        "composer.lock",
        "go.sum",
        "mix.lock",
        "pubspec.lock",
    }
)
GENERATED_SUFFIXES = (
    ".min.js",
    ".min.css",
    ".map",
    ".pb.go",
    "_pb2.py",
    "_pb2_grpc.py",
    ".g.dart",
    ".designer.cs",
)
#: Rails writes these from the migrations.
GENERATED_PATHS = frozenset({"db/schema.rb", "db/structure.sql"})

_MARKER = re.compile(
    r"@generated|do not edit|auto-?generated|automatically generated", re.IGNORECASE
)
_MARKER_LINES = 5


def origin_from_path(path: str) -> FileOrigin:
    parts = PurePosixPath(path).parts
    folders, name = parts[:-1], parts[-1]
    if any(folder in VENDOR_DIRS for folder in folders):
        return FileOrigin.VENDORED
    if (
        any(folder in GENERATED_DIRS for folder in folders)
        or name in LOCKFILES
        or name.lower().endswith(GENERATED_SUFFIXES)
        or path in GENERATED_PATHS
    ):
        return FileOrigin.GENERATED
    return FileOrigin.AUTHORED


def has_generated_marker(text: str) -> bool:
    """Whether the first lines say the file is generated (``// Code generated ... DO NOT EDIT``)."""
    head = "\n".join(text.splitlines()[:_MARKER_LINES])
    return _MARKER.search(head) is not None
