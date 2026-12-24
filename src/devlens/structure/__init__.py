"""Structure analysis (Day 3): languages, lines of code, folders, largest files and hygiene."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from pathlib import Path

from devlens.report import (
    DirectoryStats,
    FileEntry,
    FileOrigin,
    FileStatus,
    Finding,
    LanguageStats,
    LanguageType,
    LargeFileThresholds,
    LineCounts,
    Location,
    RankedFile,
    Severity,
    Structure,
)
from devlens.structure import languages
from devlens.structure.hygiene import check_hygiene
from devlens.structure.lines import count_lines
from devlens.structure.origin import (
    has_generated_marker,
    in_next_export,
    next_exports,
    origin_from_path,
)

LARGEST_FILES = 10
#: Only code and markup are ranked and judged by size: a long JSON fixture or a long README
#: is not a module that needs splitting (D-039).
_RANKED_TYPES = frozenset({LanguageType.PROGRAMMING, LanguageType.MARKUP})
#: D-039: code lines from which a file gets ``structure.large-file`` (``devlens.toml`` can
#: change them, D-071).
LARGE_FILE_LOW = LargeFileThresholds().low
LARGE_FILE_MEDIUM = LargeFileThresholds().medium


def analyze_structure(
    root: Path, files: Sequence[FileEntry], thresholds: LargeFileThresholds | None = None
) -> tuple[list[FileEntry], Structure, list[Finding]]:
    """Enrich every file with language, origin and line counts, then summarize."""
    exports = next_exports(entry.path for entry in files)
    enriched = [_enrich(root, entry, exports) for entry in files]
    authored = [f for f in enriched if f.origin is FileOrigin.AUTHORED and f.lines is not None]

    by_language = _languages(authored)
    main = next((s.name for s in by_language if s.type is LanguageType.PROGRAMMING), None)
    code_files = [f for f in authored if languages.by_name(f.language or "").type in _RANKED_TYPES]
    ranked = sorted(code_files, key=lambda f: (-_code(f), f.path))[:LARGEST_FILES]
    hygiene, findings = check_hygiene(
        [f.path for f in enriched if f.origin is not FileOrigin.VENDORED]
    )

    structure = Structure(
        lines=_sum(f.lines for f in authored),
        main_language=main,
        languages=by_language,
        directories=_directories(enriched),
        largest_files=[
            RankedFile(path=f.path, language=f.language or "", code_lines=_code(f))
            for f in ranked
            if _code(f) > 0
        ],
        hygiene=hygiene,
    )
    return (
        enriched,
        structure,
        _large_files(code_files, thresholds or LargeFileThresholds()) + findings,
    )


def _enrich(root: Path, entry: FileEntry, exports: set[str]) -> FileEntry:
    origin = origin_from_path(entry.path)
    if origin is FileOrigin.AUTHORED and in_next_export(entry.path, exports):
        origin = FileOrigin.GENERATED
    if entry.status is not FileStatus.OK:
        language = languages.detect(entry.path)
        return entry.model_copy(update={"language": _name(language), "origin": origin})

    text: str | None = None
    language = languages.detect(entry.path)
    if language is None and languages.needs_first_line(entry.path):
        text = _read(root, entry.path)
        language = languages.detect(entry.path, text.split("\n", 1)[0] if text else None)
    if language is None:
        return entry.model_copy(update={"origin": origin})

    if text is None:
        text = _read(root, entry.path)
    if text is None:
        return entry.model_copy(update={"language": language.name, "origin": origin})
    if origin is FileOrigin.AUTHORED and has_generated_marker(text):
        origin = FileOrigin.GENERATED
    return entry.model_copy(
        update={
            "language": language.name,
            "origin": origin,
            "lines": count_lines(text, language),
        }
    )


def _read(root: Path, path: str) -> str:
    # The walker already checked that this is a regular, small, non-binary file (ADR 0006).
    data = (root / path).read_bytes()
    return data.decode("utf-8", errors="replace").removeprefix("﻿")


def _name(language: languages.Language | None) -> str | None:
    return language.name if language else None


def _code(entry: FileEntry) -> int:
    return entry.lines.code if entry.lines else 0


def _sum(counts: Iterable[LineCounts | None]) -> LineCounts:
    code = comment = blank = 0
    for c in counts:
        if c is not None:
            code, comment, blank = code + c.code, comment + c.comment, blank + c.blank
    return LineCounts(code=code, comment=comment, blank=blank)


def _languages(authored: Sequence[FileEntry]) -> list[LanguageStats]:
    groups: dict[str, list[FileEntry]] = defaultdict(list)
    for entry in authored:
        groups[entry.language or ""].append(entry)
    stats = [
        LanguageStats(
            name=name,
            type=languages.by_name(name).type,
            files=len(entries),
            lines=_sum(e.lines for e in entries),
        )
        for name, entries in groups.items()
    ]
    return sorted(stats, key=lambda s: (-s.lines.code, s.name))


def folders_of(path: str) -> list[str]:
    """The folders holding a file of the report, the closest first, ending with ``.``.

    Plain string work: ``PurePosixPath.parents`` is slow over hundreds of thousands of paths,
    and the report's paths are already normalized."""
    folders = []
    while "/" in path:
        path = path.rpartition("/")[0]
        folders.append(path)
    folders.append(".")
    return folders


def _directories(files: Sequence[FileEntry]) -> list[DirectoryStats]:
    totals: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    for entry in files:
        code = _code(entry) if entry.origin is FileOrigin.AUTHORED else 0
        for folder in folders_of(entry.path):
            total = totals[folder]
            total[0] += 1
            total[1] += entry.size_bytes
            total[2] += code
    return [
        DirectoryStats(path=path, files=n, bytes=size, code_lines=code)
        for path, (n, size, code) in sorted(totals.items())
    ]


def _large_files(authored: Sequence[FileEntry], thresholds: LargeFileThresholds) -> list[Finding]:
    findings = []
    for entry in authored:
        code = _code(entry)
        if code < thresholds.low:
            continue
        severity = Severity.MEDIUM if code >= thresholds.medium else Severity.LOW
        total = entry.lines.code + entry.lines.comment + entry.lines.blank if entry.lines else 0
        findings.append(
            Finding(
                rule_id="structure.large-file",
                severity=severity,
                message=f"{entry.path} has {code:,} lines of code.",
                location=Location(path=entry.path, line=1, end_line=max(total, 1)),
            )
        )
    return findings


__all__ = ["LARGE_FILE_LOW", "LARGE_FILE_MEDIUM", "analyze_structure", "folders_of"]
