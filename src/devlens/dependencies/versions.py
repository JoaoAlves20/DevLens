"""Comparing versions the way each registry does (PEP 440, SemVer, ``Gem::Version``)."""

from __future__ import annotations

import re
from typing import Any

from packaging.version import InvalidVersion, Version

from devlens.report import Dependency, Ecosystem, UpdateKind

_SEMVER = re.compile(r"^v?(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:-([0-9A-Za-z.-]+))?(?:\+.*)?$")
_GEM = re.compile(r"^\d+(\.[0-9A-Za-z]+)*$")
_EXACT_NPM = re.compile(r"^=?\s*v?(\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?)$")
_EXACT_PYPI = re.compile(r"^(?:===?\s*)?(\d[0-9A-Za-z.!+-]*)$")
_EXACT_GEM = re.compile(r"^(?:=\s*)?(\d+(?:\.[0-9A-Za-z]+)*)$")


def sort_key(ecosystem: Ecosystem, version: str) -> Any:
    """A key to compare versions of one ecosystem; ``None`` when the version is not valid."""
    text = version.strip()
    if ecosystem is Ecosystem.PYPI:
        try:
            return Version(text)
        except InvalidVersion:
            return None
    if ecosystem is Ecosystem.RUBYGEMS:
        return _gem_key(text) if _GEM.match(text) else None
    match = _SEMVER.match(text)
    if not match:
        return None
    # A pre-release sorts before its release; numeric identifiers before the others.
    pre = tuple(
        (0, int(part), "") if part.isdigit() else (1, 0, part)
        for part in (match[4] or "").split(".")
        if part
    )
    return (int(match[1]), int(match[2] or 0), int(match[3] or 0), not pre, pre)


def _gem_key(text: str) -> tuple[tuple[int, int, str], ...]:
    """Segments as ``Gem::Version``: letters sort before numbers and before the end, and the
    zeros at the end of the numeric part do not count (``1.0`` is ``1``)."""
    segments = re.findall(r"\d+|[A-Za-z]+", text)
    split = next((i for i, s in enumerate(segments) if not s.isdigit()), len(segments))
    numbers, rest = segments[:split], segments[split:]
    while numbers and int(numbers[-1]) == 0:
        numbers.pop()
    key = [(1, int(s), "") if s.isdigit() else (0, 0, s) for s in (*numbers, *rest)]
    return (*key, (1, 0, ""))


def exact_version(dependency: Dependency) -> str | None:
    """The version of a dependency pinned in its manifest (``==1.2``), without a lockfile."""
    pattern = {
        Ecosystem.NPM: _EXACT_NPM,
        Ecosystem.PYPI: _EXACT_PYPI,
        Ecosystem.RUBYGEMS: _EXACT_GEM,
    }.get(dependency.ecosystem)
    match = pattern.match(dependency.version or "") if pattern else None
    if not match or sort_key(dependency.ecosystem, match[1]) is None:
        return None
    return match[1]


def update_kind(ecosystem: Ecosystem, installed: str, latest: str) -> UpdateKind | None:
    """How far ``latest`` is ahead; ``None`` when it is not, or cannot be compared."""
    old, new = sort_key(ecosystem, installed), sort_key(ecosystem, latest)
    if old is None or new is None or not old < new:
        return None
    before, after = _release(ecosystem, installed), _release(ecosystem, latest)
    if before[0] != after[0]:
        return UpdateKind.MAJOR
    return UpdateKind.MINOR if before[1] != after[1] else UpdateKind.PATCH


def _release(ecosystem: Ecosystem, version: str) -> tuple[int, int]:
    if ecosystem is Ecosystem.PYPI:
        parsed = Version(version)
        # A new epoch (``1!2.0``) is a new numbering: never the same major version.
        return parsed.epoch * 1_000_000 + parsed.major, parsed.minor
    numbers = [int(n) for n in re.findall(r"\d+", version)[:2]]
    return numbers[0], numbers[1] if len(numbers) > 1 else 0


__all__ = ["exact_version", "sort_key", "update_kind"]
