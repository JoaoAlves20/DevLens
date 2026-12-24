"""Ruby on Rails rules (Day 9, ADR 0005).

- ``rails.eol-version`` (D-072): the Rails version of each application, taken from its
  ``Gemfile.lock`` (or a pinned version in the ``Gemfile`` when there is no lock), compared with
  the maintenance calendar of rubyonrails.org on the day of the analysis.
- ``rails.fat-controller`` / ``rails.fat-model`` (D-073): classes in ``app/controllers`` and
  ``app/models`` above a number of code lines or of methods. Concerns are mixins, not the
  classes themselves, and are left out.
- ``rails.complex-action`` (D-074): a controller method more complex than a controller should
  be; one complex enough for ``code.complex-function`` is reported only there.
- :data:`RAILS_LAYERS` (D-070): the layers used when ``devlens.toml`` declares none, in a Rails
  application: models must not depend on controllers, helpers or views.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from devlens.report import (
    ComplexActionThresholds,
    ComplexFunctionThresholds,
    Ecosystem,
    FatClassThresholds,
    FileEntry,
    FileOrigin,
    Finding,
    Layer,
    Location,
    Severity,
    Stack,
    Thresholds,
)
from devlens.stack.manifests import parse_gemfile_lock

#: The gems that make a project a Rails application or engine.
RAILS_GEMS = frozenset({"rails", "railties"})

#: D-070: used when ``devlens.toml`` declares no layers. Only what is wrong in any Rails
#: application: a model that depends on controllers, helpers or views. Models calling jobs and
#: mailers is idiomatic Rails and stays allowed.
RAILS_LAYERS = (
    Layer(
        name="presentation",
        paths=["**/app/controllers/**", "**/app/helpers/**", "**/app/views/**"],
    ),
    Layer(name="models", paths=["**/app/models/**"]),
)


@dataclass(frozen=True)
class Support:
    bug_fixes_until: date
    security_until: date


#: rubyonrails.org/maintenance, checked on 2026-12-24; update it with each DevLens release.
#: Bug fixes for one year and security fixes for two years after the first release of a minor
#: version, with the dates the Rails team actually announced.
SUPPORT: dict[tuple[int, int], Support] = {
    (4, 2): Support(date(2016, 6, 30), date(2017, 4, 27)),
    (5, 0): Support(date(2018, 4, 9), date(2018, 4, 9)),
    (5, 1): Support(date(2018, 4, 9), date(2019, 8, 25)),
    (5, 2): Support(date(2021, 12, 15), date(2022, 6, 1)),
    (6, 0): Support(date(2021, 12, 15), date(2023, 6, 1)),
    (6, 1): Support(date(2021, 12, 15), date(2024, 10, 1)),
    (7, 0): Support(date(2023, 10, 15), date(2025, 4, 1)),
    (7, 1): Support(date(2024, 10, 1), date(2025, 10, 1)),
    (7, 2): Support(date(2025, 8, 9), date(2026, 8, 9)),
    (8, 0): Support(date(2027, 1, 31), date(2027, 1, 31)),
    (8, 1): Support(date(2027, 7, 1), date(2027, 10, 10)),
}
_OLDEST = min(SUPPORT)

_CONTROLLER = re.compile(r"(^|/)app/controllers/.+\.rb$")
_MODEL = re.compile(r"(^|/)app/models/.+\.rb$")
_CONCERN = re.compile(r"(^|/)concerns/")
#: ``8.1.4.1`` or a pinned requirement (``~> 7.1.3``, ``= 7.0.8``); ``>= 6`` says nothing.
_PINNED = re.compile(r"^\s*(?:~>|=)?\s*(\d+)\.(\d+)")


def is_rails(stack: Stack | None) -> bool:
    return stack is not None and any(
        d.ecosystem is Ecosystem.RUBYGEMS and d.name in RAILS_GEMS for d in stack.dependencies
    )


def support_changed(since: date, today: date) -> bool:
    """Whether some Rails version lost support between two analyses."""
    dates = {d for s in SUPPORT.values() for d in (s.bug_fixes_until, s.security_until)}
    return today < since or any(since <= d < today for d in dates)


def analyze_rails(
    root: Path,
    files: Sequence[FileEntry],
    stack: Stack | None,
    thresholds: Thresholds | None = None,
    today: date | None = None,
) -> list[Finding]:
    if not is_rails(stack):
        return []
    assert stack is not None
    limits = thresholds or Thresholds()
    authored = [f for f in files if f.origin is FileOrigin.AUTHORED and f.functions is not None]
    return [
        *_eol_findings(root, files, stack, today or date.today()),
        *_fat(authored, _CONTROLLER, "controller", limits.fat_controller),
        *_fat(authored, _MODEL, "model", limits.fat_model),
        *_complex_actions(authored, limits.complex_action, limits.complex_function),
    ]


# -------------------------------------------------------------------------------- versions


def _eol_findings(
    root: Path, files: Sequence[FileEntry], stack: Stack, today: date
) -> list[Finding]:
    paths = {f.path for f in files}
    findings = []
    seen: set[str] = set()
    for dependency in stack.dependencies:
        if dependency.ecosystem is not Ecosystem.RUBYGEMS or dependency.name not in RAILS_GEMS:
            continue
        folder = dependency.manifest.rpartition("/")[0]
        lock = f"{folder}/Gemfile.lock" if folder else "Gemfile.lock"
        # One finding per application: its lockfile, or its manifest without one.
        key = lock if dependency.locked else dependency.manifest
        if key in seen:
            continue
        version, location = _version(root, dependency.locked, dependency.version, lock, paths)
        if version is None:
            continue
        seen.add(key)
        location = location or Location(path=dependency.manifest)
        if finding := _support_finding(version, location, today):
            findings.append(finding)
    return findings


def _version(
    root: Path, locked: str | None, declared: str | None, lock: str, paths: set[str]
) -> tuple[str | None, Location | None]:
    if locked:
        line = None
        if lock in paths:
            text = (root / lock).read_bytes().decode("utf-8", errors="replace")
            gems = parse_gemfile_lock(text)
            found = gems.get("rails") or gems.get("railties")
            line = found[1] if found else None
        return locked, Location(path=lock, line=line)
    if declared and _PINNED.match(declared):
        return declared, None
    return None, None


def _support_finding(version: str, location: Location, today: date) -> Finding | None:
    match = _PINNED.match(version)
    if match is None:
        return None
    cycle = (int(match[1]), int(match[2]))
    label = f"{cycle[0]}.{cycle[1]}"
    support = SUPPORT.get(cycle)
    if support is None:
        if cycle > _OLDEST:
            return None  # newer than the table: still supported
        return Finding(
            rule_id="rails.eol-version",
            severity=Severity.HIGH,
            message=f"Rails {label} ({version.strip()}) no longer gets security fixes",
            location=location,
        )
    if today > support.security_until:
        return Finding(
            rule_id="rails.eol-version",
            severity=Severity.HIGH,
            message=(
                f"Rails {label} ({version.strip()}) no longer gets security fixes "
                f"(since {support.security_until.isoformat()})"
            ),
            location=location,
        )
    if today > support.bug_fixes_until:
        return Finding(
            rule_id="rails.eol-version",
            severity=Severity.LOW,
            message=(
                f"Rails {label} ({version.strip()}) only gets security fixes, until "
                f"{support.security_until.isoformat()}"
            ),
            location=location,
        )
    return None


# --------------------------------------------------------------------------- fat classes


def _fat(
    files: Sequence[FileEntry], kind: re.Pattern[str], name: str, limits: FatClassThresholds
) -> list[Finding]:
    findings = []
    for entry in files:
        if not kind.search(entry.path) or _CONCERN.search(entry.path):
            continue
        lines = entry.lines.code if entry.lines else 0
        methods = len(entry.functions or [])
        if lines > limits.medium.lines or methods > limits.medium.methods:
            severity = Severity.MEDIUM
        elif lines > limits.low.lines or methods > limits.low.methods:
            severity = Severity.LOW
        else:
            continue
        findings.append(
            Finding(
                rule_id=f"rails.fat-{name}",
                severity=severity,
                message=f"{entry.path} has {lines:,} lines of code and {methods} methods",
                location=Location(path=entry.path),
            )
        )
    return findings


def _complex_actions(
    files: Sequence[FileEntry],
    limits: ComplexActionThresholds,
    general: ComplexFunctionThresholds,
) -> list[Finding]:
    return [
        Finding(
            rule_id="rails.complex-action",
            severity=Severity.LOW,
            message=(
                f"{function.name} has a cyclomatic complexity of {function.complexity}: "
                "move the logic to a model or a service"
            ),
            location=Location(path=entry.path, line=function.line, end_line=function.end_line),
        )
        for entry in files
        if _CONTROLLER.search(entry.path)
        for function in entry.functions or []
        if limits.low < function.complexity <= general.medium
    ]


__all__ = ["RAILS_LAYERS", "SUPPORT", "analyze_rails", "is_rails", "support_changed"]
