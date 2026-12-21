"""Reusing the analysis of a commit (D-104 - D-106).

The same commit, options and version of DevLens always give the same report, except for what is
published online about its dependencies. So the report of a remote repository is kept in the
user's cache folder, and the next analysis of the same commit skips the clone and the analyzers.

Only reports are stored, never files of the analyzed repository.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import sys
import zlib
from contextlib import suppress
from datetime import datetime
from functools import lru_cache
from importlib.metadata import PackageNotFoundError, version
from importlib.resources import files as package_files
from pathlib import Path

from pydantic import ValidationError

from devlens.report import Report

#: The least recently used reports are deleted above this size.
MAX_BYTES = 200 * 1024**2
_SUFFIX = ".report.gz"
#: The packages that decide how the code is read.
_PARSERS = (
    "tree-sitter",
    "tree-sitter-python",
    "tree-sitter-javascript",
    "tree-sitter-typescript",
    "tree-sitter-ruby",
)


def default_folder() -> Path:
    """``DEVLENS_CACHE_DIR``, or the cache folder of the operating system."""
    if chosen := os.environ.get("DEVLENS_CACHE_DIR"):
        return Path(chosen)
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA")
        return (Path(base) if base else Path.home() / "AppData" / "Local") / "devlens" / "cache"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "devlens"
    base = os.environ.get("XDG_CACHE_HOME")
    return (Path(base) if base else Path.home() / ".cache") / "devlens"


class ReportCache:
    """Saved reports. A cache that cannot be read or written is only slower, never an error."""

    def __init__(self, folder: Path | None = None, *, max_bytes: int = MAX_BYTES) -> None:
        self.folder = folder or default_folder()
        self._max_bytes = max_bytes
        #: When the report given back was analyzed; ``None`` when nothing was reused.
        self.reused: datetime | None = None

    def load(self, key: str) -> Report | None:
        path = self._path(key)
        try:
            report = Report.model_validate_json(gzip.decompress(path.read_bytes()))
        except (OSError, EOFError, zlib.error, ValidationError):
            return None
        with suppress(OSError):
            path.touch()  # the time of the last use, for :meth:`_prune`
        return report

    def store(self, key: str, report: Report) -> None:
        path = self._path(key)
        # Written apart and moved: another DevLens never reads half a file.
        partial = path.with_name(f"{path.name}.{os.getpid()}.tmp")
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            partial.write_bytes(gzip.compress(report.model_dump_json().encode(), 6))
            partial.replace(path)
            self._prune()
        except OSError:
            with suppress(OSError):
                partial.unlink(missing_ok=True)

    def _path(self, key: str) -> Path:
        return self.folder / f"{key}{_SUFFIX}"

    def _prune(self) -> None:
        saved = [(p.stat(), p) for p in self.folder.glob(f"*{_SUFFIX}")]
        total = sum(info.st_size for info, _ in saved)
        for info, path in sorted(saved, key=lambda item: item[0].st_mtime):
            if total <= self._max_bytes:
                return
            path.unlink(missing_ok=True)
            total -= info.st_size


def cache_key(url: str, commit: str, options: object) -> str:
    """Everything that can change the report; ``options`` needs a complete ``repr``."""
    parts = [_engine(), url, commit, repr(options)]
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


@lru_cache(maxsize=1)
def _engine() -> str:
    """This DevLens: its code, not only its version, which stays the same during development."""
    digest = hashlib.sha256(repr(sys.version_info[:2]).encode())
    for name in _PARSERS:
        with suppress(PackageNotFoundError):
            digest.update(f"{name} {version(name)}\n".encode())
    root = Path(str(package_files("devlens")))
    for path in sorted(root.rglob("*.py")):
        digest.update(path.relative_to(root).as_posix().encode() + b"\0" + path.read_bytes())
    return digest.hexdigest()
