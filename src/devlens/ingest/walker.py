"""Listing the files of a repository without trusting it (ADR 0006).

- Symlinks (and Windows junctions) are never followed; each one is reported as skipped.
- ``.git`` is ignored; submodules and common dependency / cache folders are reported as skipped.
- Paths in ``ignored`` (the repository's ``.gitignore`` rules, D-050) are reported as skipped.
- Only the first bytes of each file are read, to tell text, binary and LFS pointers apart.
- The repository is rejected as soon as it exceeds the file-count or size limit, before any file
  is opened.
- Files are opened several at a time: the first read of a fresh clone waits for the disk and, on
  Windows, for the antivirus, one file after another otherwise.
"""

from __future__ import annotations

import os
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from devlens.errors import DevLensError
from devlens.report import FileEntry, FileStatus, Limits, SkippedItem, SkipReason

#: Folders that hold dependencies or caches, never the project's own code.
EXCLUDED_DIRS = frozenset(
    {
        "node_modules",
        "bower_components",
        ".venv",
        "venv",
        "__pycache__",
        ".tox",
        ".nox",
        ".mypy_cache",
        ".ruff_cache",
        ".pytest_cache",
        ".gradle",
        ".next",
        ".nuxt",
        ".svelte-kit",
        ".terraform",
    }
)

#: Files opened at the same time; more did not help (16 took as long as 8).
_READERS = 8
_SNIFF_BYTES = 8192
_LFS_HEADER = b"version https://git-lfs.github.com/spec/v1"
_LFS_MAX_SIZE = 1024
_SUBMODULE_PATH = re.compile(r"^\s*path\s*=\s*(.+?)\s*$", re.MULTILINE)


class LimitExceededError(DevLensError):
    """The repository has more files or bytes than the configured limits allow."""


@dataclass
class Inventory:
    files: list[FileEntry] = field(default_factory=list)
    skipped: list[SkippedItem] = field(default_factory=list)
    total_bytes: int = 0


@dataclass
class _Found:
    """Regular files listed so far, not opened yet, as (path on disk, path in the report, size)."""

    files: list[tuple[Path, str, int]] = field(default_factory=list)
    total_bytes: int = 0


def walk(root: Path, limits: Limits, ignored: frozenset[str] = frozenset()) -> Inventory:
    root = root.resolve()
    submodules = _submodule_paths(root)
    inventory = Inventory()
    found = _Found()
    pending = [root]
    while pending:
        directory = pending.pop()
        try:
            entries = sorted(os.scandir(directory), key=lambda e: e.name)
        except OSError:
            inventory.skipped.append(
                SkippedItem(path=_rel(root, directory), reason=SkipReason.UNREADABLE)
            )
            continue
        for entry in entries:
            _visit(
                root,
                Path(entry.path),
                entry,
                (submodules, ignored),
                limits,
                inventory,
                found,
                pending,
            )

    _open_files(found, limits, inventory)
    inventory.files.sort(key=lambda f: f.path)
    inventory.skipped.sort(key=lambda s: s.path)
    return inventory


def _visit(
    root: Path,
    path: Path,
    entry: os.DirEntry[str],
    special: tuple[frozenset[str], frozenset[str]],
    limits: Limits,
    inventory: Inventory,
    found: _Found,
    pending: list[Path],
) -> None:
    rel = _rel(root, path)
    if entry.is_symlink() or _is_junction(entry):
        reason = (
            SkipReason.SYMLINK if _points_inside(root, path) else SkipReason.SYMLINK_OUTSIDE_ROOT
        )
        inventory.skipped.append(SkippedItem(path=rel, reason=reason))
        return
    if entry.name == ".git":
        return
    submodules, ignored = special
    if entry.is_dir(follow_symlinks=False):
        if rel in submodules:
            inventory.skipped.append(SkippedItem(path=rel, reason=SkipReason.SUBMODULE))
        elif entry.name in EXCLUDED_DIRS:
            inventory.skipped.append(SkippedItem(path=rel, reason=SkipReason.EXCLUDED_DIRECTORY))
        elif rel in ignored:
            inventory.skipped.append(SkippedItem(path=rel, reason=SkipReason.GITIGNORED))
        else:
            pending.append(path)
        return
    if not entry.is_file(follow_symlinks=False):
        return
    if rel in ignored:
        inventory.skipped.append(SkippedItem(path=rel, reason=SkipReason.GITIGNORED))
        return

    try:
        size = entry.stat(follow_symlinks=False).st_size
    except OSError:
        inventory.skipped.append(SkippedItem(path=rel, reason=SkipReason.UNREADABLE))
        return

    found.files.append((path, rel, size))
    found.total_bytes += size
    if len(found.files) > limits.max_files:
        raise LimitExceededError(
            f"The repository has more than {limits.max_files:,} files. "
            "Raise the limit with --max-files if this is expected."
        )
    if found.total_bytes > limits.max_repo_bytes:
        raise LimitExceededError(
            f"The repository is larger than {limits.max_repo_bytes / 1024**2:,.0f} MB. "
            "Raise the limit with --max-size if this is expected."
        )


def _open_files(found: _Found, limits: Limits, inventory: Inventory) -> None:
    def status_of(item: tuple[Path, str, int]) -> FileStatus | None:
        path, _rel_path, size = item
        try:
            return _classify(path, size, limits)
        except OSError:
            return None

    with ThreadPoolExecutor(_READERS) as pool:
        statuses = list(pool.map(status_of, found.files))
    for (_path, rel, size), status in zip(found.files, statuses, strict=True):
        if status is None:
            inventory.skipped.append(SkippedItem(path=rel, reason=SkipReason.UNREADABLE))
        else:
            inventory.files.append(FileEntry(path=rel, size_bytes=size, status=status))
            inventory.total_bytes += size


def _classify(path: Path, size: int, limits: Limits) -> FileStatus:
    if size > limits.max_file_bytes:
        return FileStatus.TOO_LARGE
    with path.open("rb") as handle:
        head = handle.read(_SNIFF_BYTES)
    if size <= _LFS_MAX_SIZE and head.startswith(_LFS_HEADER):
        return FileStatus.LFS_POINTER
    if b"\x00" in head:
        return FileStatus.BINARY
    return FileStatus.OK


def _submodule_paths(root: Path) -> frozenset[str]:
    gitmodules = root / ".gitmodules"
    if gitmodules.is_symlink() or not gitmodules.is_file():
        return frozenset()
    try:
        text = gitmodules.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return frozenset()
    return frozenset(m.strip().strip("/").replace("\\", "/") for m in _SUBMODULE_PATH.findall(text))


def _points_inside(root: Path, link: Path) -> bool:
    try:
        target = Path(os.path.realpath(link))
    except (OSError, RuntimeError):
        return False
    return target == root or root in target.parents


def _is_junction(entry: os.DirEntry[str]) -> bool:
    is_junction = getattr(entry, "is_junction", None)
    return bool(is_junction()) if callable(is_junction) else False


def _rel(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix() or "."
