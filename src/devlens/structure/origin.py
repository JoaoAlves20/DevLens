"""Telling authored files from generated and vendored ones (D-037).

Generated and vendored files stay in the inventory, but they do not count in the line totals,
the languages or the largest files: the numbers describe the code the team writes.
The rules follow GitHub Linguist's most common ones.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import PurePosixPath

from devlens.report import FileOrigin

VENDOR_DIRS = frozenset(
    {"vendor", "vendors", "third_party", "third-party", "thirdparty", "Godeps", "bower_components"}
)
#: Build output and test coverage reports; ``.next`` and ``_next`` are what Next.js builds and
#: exports (D-134).
GENERATED_DIRS = frozenset({"dist", "coverage", "htmlcov", ".next", "_next"})
#: The folder of a static export of Next.js; the whole folder that holds it is generated (D-135).
NEXT_EXPORT = "_next"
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


def next_exports(paths: Iterable[str]) -> set[str]:
    """The folders that hold a ``_next`` folder: a static export of Next.js, whose pages and
    data files (``index.html``, ``__next.*.txt``) sit next to it (D-135). ``""`` is the root."""
    exports: set[str] = set()
    for path in paths:
        parts = PurePosixPath(path).parts[:-1]
        if NEXT_EXPORT in parts:
            exports.add("/".join(parts[: parts.index(NEXT_EXPORT)]))
    return exports


def in_next_export(path: str, exports: set[str]) -> bool:
    folders = PurePosixPath(path).parts[:-1]
    return any("/".join(folders[:depth]) in exports for depth in range(len(folders) + 1))


def has_generated_marker(text: str) -> bool:
    """Whether the first lines say the file is generated (``// Code generated ... DO NOT EDIT``)."""
    head = "\n".join(text.splitlines()[:_MARKER_LINES])
    return _MARKER.search(head) is not None
