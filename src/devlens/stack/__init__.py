"""Stack analysis (Day 4): declared dependencies and the technologies they reveal."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Sequence
from fnmatch import translate
from functools import cache
from pathlib import Path

from devlens.report import (
    Dependency,
    DependencyScope,
    Ecosystem,
    FileEntry,
    FileOrigin,
    FileStatus,
    Finding,
    Location,
    Severity,
    Stack,
    Technology,
    TechnologyCategory,
)
from devlens.stack.catalog import CATALOG, Tech
from devlens.stack.manifests import ManifestError, parse_gemfile_lock, parser_for

MAX_EVIDENCE = 5
_CATEGORY_ORDER = list(TechnologyCategory)
#: When a package is declared more than once, the runtime declaration gives the version.
_SCOPE_ORDER = list(DependencyScope)


def analyze_stack(root: Path, files: Sequence[FileEntry]) -> tuple[Stack, list[Finding]]:
    """``files`` comes from the structure analysis; vendored files are never looked at."""
    own = [f for f in files if f.origin is not FileOrigin.VENDORED]
    dependencies: list[Dependency] = []
    findings: list[Finding] = []
    for entry in own:
        parser = parser_for(entry.path)
        if parser is None or entry.status is not FileStatus.OK:
            continue
        try:
            text = (root / entry.path).read_bytes().decode("utf-8", errors="replace")
            dependencies += parser(entry.path, text.removeprefix("﻿"))
        except (ManifestError, OSError) as error:
            findings.append(
                Finding(
                    rule_id="stack.invalid-manifest",
                    severity=Severity.LOW,
                    message=f"{entry.path} could not be read: {error}",
                    location=Location(path=entry.path),
                )
            )

    dependencies = _with_locked_versions(root, own, dependencies)
    dependencies.sort(key=lambda d: (d.manifest, d.name, _SCOPE_ORDER.index(d.scope)))
    paths = [f.path for f in own]
    # Every technology looks at every path: index them by file name once.
    by_name: dict[str, list[int]] = defaultdict(list)
    for index, path in enumerate(paths):
        by_name[path.rpartition("/")[2]].append(index)
    technologies = [t for tech in CATALOG if (t := _detect(tech, dependencies, paths, by_name))]
    technologies.sort(key=lambda t: (_CATEGORY_ORDER.index(t.category), t.name.lower()))
    return Stack(technologies=technologies, dependencies=dependencies), findings


def _with_locked_versions(
    root: Path, files: Sequence[FileEntry], dependencies: list[Dependency]
) -> list[Dependency]:
    """``locked`` from the ``Gemfile.lock`` in the folder of each Ruby manifest (D-072)."""
    locks: dict[str, dict[str, tuple[str, int]]] = {}
    for entry in files:
        if entry.path.rpartition("/")[2] == "Gemfile.lock" and entry.status is FileStatus.OK:
            text = (root / entry.path).read_bytes().decode("utf-8", errors="replace")
            locks[entry.path.rpartition("/")[0]] = parse_gemfile_lock(text)
    if not locks:
        return dependencies
    result = []
    for dependency in dependencies:
        locked = locks.get(dependency.manifest.rpartition("/")[0], {}).get(dependency.name)
        if dependency.ecosystem is Ecosystem.RUBYGEMS and locked:
            dependency = dependency.model_copy(update={"locked": locked[0]})
        result.append(dependency)
    return result


def _detect(
    tech: Tech,
    dependencies: Sequence[Dependency],
    paths: Sequence[str],
    by_name: dict[str, list[int]],
) -> Technology | None:
    wanted = set(tech.packages)
    declared = sorted(
        (d for d in dependencies if (d.ecosystem, d.name) in wanted),
        key=lambda d: (_SCOPE_ORDER.index(d.scope), d.manifest),
    )
    found = {index for name in tech.filenames for index in by_name.get(name, ())}
    pattern = _pattern(tech)
    if pattern is not None:
        found.update(index for index, path in enumerate(paths) if pattern.match(path))
    files = [paths[index] for index in sorted(found)]
    evidence = list(dict.fromkeys([d.manifest for d in declared] + files))
    if not evidence:
        return None
    version = next((d.version for d in declared if d.version), None)
    return Technology(
        name=tech.name, category=tech.category, version=version, evidence=evidence[:MAX_EVIDENCE]
    )


@cache
def _pattern(tech: Tech) -> re.Pattern[str] | None:
    """The ``fnmatch`` patterns of ``tech`` as one compiled expression (case-sensitive, as
    ``fnmatchcase``)."""
    if not tech.paths:
        return None
    return re.compile("|".join(f"(?:{translate(pattern)})" for pattern in tech.paths))


__all__ = ["analyze_stack"]
