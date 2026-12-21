"""Dependency analysis (Day 11): known vulnerabilities, outdated packages and licenses.

The exact versions come from the lockfiles, or from a version pinned in the manifest without
one (D-085, D-087). Every one of them, transitive included, is looked up in OSV.dev; the latest
version and the license only for the packages the repository declares itself (D-086, D-088).
What cannot be checked is listed, never guessed.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Callable, Sequence

from devlens.dependencies.client import HttpClient
from devlens.dependencies.osv import Key, find_vulnerabilities
from devlens.dependencies.registries import Release, latest_releases
from devlens.dependencies.versions import exact_version, sort_key, update_kind
from devlens.report import (
    Check,
    CheckStatus,
    Dependency,
    DependencyAnalysis,
    DependencyScope,
    Ecosystem,
    Finding,
    Location,
    Package,
    Severity,
    UncheckedDependency,
    UncheckedReason,
    UpdateKind,
    Vulnerability,
)
from devlens.stack.lockfiles import Lockfile, Origin, find_locked

SUPPORTED = frozenset({Ecosystem.PYPI, Ecosystem.NPM, Ecosystem.RUBYGEMS})
#: Names listed in one message; the report has all of them.
MAX_LISTED = 5

#: What a registry accepts as a name: anything else came from a broken or hostile file and is
#: never put in a request.
_NAME = re.compile(r"^(?:@[A-Za-z0-9_~-][\w.~-]*/)?[A-Za-z0-9_-][\w.-]*$", re.ASCII)
_MAX_NAME = 214
_MAX_VERSION = 100
_REASONS = {
    Origin.OTHER: UncheckedReason.NOT_FROM_REGISTRY,
    Origin.PRIVATE: UncheckedReason.PRIVATE_REGISTRY,
}
#: ``workspace:*``, ``git+ssh://...``, ``github:user/repo``, ``user/repo``.
_NPM_LOCAL = re.compile(r"^(workspace|file|link|portal):")
_NPM_REMOTE = re.compile(r"^(?!npm:)[a-z+]+:|^[\w.-]+/[\w.-]+(#.*)?$", re.IGNORECASE)


def analyze_dependencies(
    dependencies: Sequence[Dependency],
    locks: Sequence[Lockfile],
    *,
    offline: bool = False,
    progress: Callable[[str], None] | None = None,
) -> tuple[DependencyAnalysis, list[Finding]]:
    say = progress or (lambda _message: None)
    places, direct, unchecked = _collect(dependencies, locks)
    keys = sorted(places, key=lambda k: (k[0].value, k[1], k[2]))
    declared = sorted({(k[0], k[1]) for k in direct}, key=lambda n: (n[0].value, n[1]))

    vulnerabilities: dict[Key, list[Vulnerability]] = {}
    releases: dict[tuple[Ecosystem, str], Release] = {}
    if offline:
        checks = Check(status=CheckStatus.OFFLINE), Check(status=CheckStatus.OFFLINE)
    elif not keys:  # nothing to ask, so nothing to connect to
        checks = Check(status=CheckStatus.COMPLETE), Check(status=CheckStatus.COMPLETE)
    else:
        client = HttpClient()
        say("Checking known vulnerabilities (OSV.dev)")
        vulnerabilities, osv_check = find_vulnerabilities(client, keys)
        say("Looking up latest versions and licenses")
        releases, registry_check = latest_releases(client, declared)
        checks = osv_check, registry_check

    packages = []
    for key in keys:
        ecosystem, name, version = key
        release = releases.get((ecosystem, name)) if key in direct else None
        latest = release.version if release else None
        packages.append(
            Package(
                name=name,
                ecosystem=ecosystem,
                version=version,
                direct=key in direct,
                locations=places[key],
                vulnerabilities=vulnerabilities.get(key, []),
                latest=latest,
                license=release.license if release else None,
                update=update_kind(ecosystem, version, latest) if latest else None,
            )
        )
    analysis = DependencyAnalysis(
        vulnerabilities=checks[0], registries=checks[1], packages=packages, unchecked=unchecked
    )
    return analysis, [*_vulnerable(packages), *_outdated(packages)]


def _collect(
    dependencies: Sequence[Dependency], locks: Sequence[Lockfile]
) -> tuple[dict[Key, list[Location]], set[Key], list[UncheckedDependency]]:
    """Every exact version with its places, the ones declared in a manifest, and the declared
    dependencies without one."""
    places: dict[Key, list[Location]] = defaultdict(list)
    for lock in sorted(locks, key=lambda item: item.path):
        for package in lock.packages:
            key = (lock.ecosystem, package.name, package.version)
            if package.origin is Origin.REGISTRY and _valid(key):
                place = Location(path=lock.path, line=package.line)
                if all(p.path != lock.path for p in places[key]):
                    places[key].append(place)

    direct: set[Key] = set()
    unchecked: dict[tuple[str, str, Ecosystem], UncheckedReason] = {}
    for dependency in dependencies:
        key_or_reason = _resolve(dependency, locks)
        if isinstance(key_or_reason, UncheckedReason):
            where = (dependency.manifest, dependency.name, dependency.ecosystem)
            unchecked.setdefault(where, key_or_reason)
        elif key_or_reason is not None:
            direct.add(key_or_reason)
            if key_or_reason not in places:
                places[key_or_reason] = [Location(path=dependency.manifest)]
            elif find_locked(dependency, locks) is None and all(
                p.path != dependency.manifest for p in places[key_or_reason]
            ):
                places[key_or_reason].append(Location(path=dependency.manifest))
    return (
        {key: found for key, found in places.items() if found},
        direct,
        [
            UncheckedDependency(name=name, ecosystem=ecosystem, manifest=manifest, reason=reason)
            for (manifest, name, ecosystem), reason in sorted(unchecked.items())
        ],
    )


def _resolve(dependency: Dependency, locks: Sequence[Lockfile]) -> Key | UncheckedReason | None:
    """The version in use, why it is unknown, or ``None`` for the repository's own packages."""
    if dependency.ecosystem not in SUPPORTED:
        return UncheckedReason.UNSUPPORTED_ECOSYSTEM
    if found := find_locked(dependency, locks):
        package = found[1]
        if package.origin is Origin.LOCAL:
            return None
        if package.origin is not Origin.REGISTRY:
            return _REASONS[package.origin]
        key = (dependency.ecosystem, package.name, package.version)
        return key if _valid(key) else UncheckedReason.NOT_FROM_REGISTRY
    if dependency.ecosystem is Ecosystem.NPM and dependency.version:
        if _NPM_LOCAL.match(dependency.version):
            return None
        if _NPM_REMOTE.match(dependency.version):
            return UncheckedReason.NOT_FROM_REGISTRY
    if version := exact_version(dependency):
        key = (dependency.ecosystem, dependency.name, version)
        return key if _valid(key) else UncheckedReason.NOT_FROM_REGISTRY
    if dependency.scope is DependencyScope.PEER:  # installed by whoever uses the package
        return None
    return UncheckedReason.NO_EXACT_VERSION


def _valid(key: Key) -> bool:
    ecosystem, name, version = key
    return (
        len(name) <= _MAX_NAME
        and _NAME.match(name) is not None
        and 0 < len(version) <= _MAX_VERSION
        and sort_key(ecosystem, version) is not None
    )


# -------------------------------------------------------------------------------- findings


def _vulnerable(packages: Sequence[Package]) -> list[Finding]:
    """One finding per package version, with the severity of its worst vulnerability (D-089)."""
    findings = []
    for package in packages:
        found = package.vulnerabilities
        if not found:
            continue
        names = [next((a for a in v.aliases if a.startswith("CVE-")), v.id) for v in found]
        count = (
            "a known vulnerability" if len(found) == 1 else f"{len(found)} known vulnerabilities"
        )
        kind = "" if package.direct else " (transitive)"
        findings.append(
            Finding(
                rule_id="deps.vulnerable",
                severity=found[0].severity,
                message=(
                    f"{package.name} {package.version}{kind} has {count}: {_listed(names)}; "
                    f"{_remedy(package)}"
                ),
                location=package.locations[0],
                related=package.locations[1:],
            )
        )
    return findings


def _remedy(package: Package) -> str:
    fixes = [v.fixed for v in package.vulnerabilities if v.fixed]
    if not fixes:
        return "no fixed version yet"
    best = max(fixes, key=lambda version: sort_key(package.ecosystem, version))
    if len(fixes) == len(package.vulnerabilities):
        return f"fixed in {best}"
    return f"{len(fixes)} fixed in {best}, the others have no fix yet"


def _outdated(packages: Sequence[Package]) -> list[Finding]:
    """One finding per file: direct dependencies at least one major version behind (D-088)."""
    behind: dict[str, list[Package]] = defaultdict(list)
    for package in packages:
        if package.update is UpdateKind.MAJOR:
            for place in package.locations:
                behind[place.path].append(package)
    findings = []
    for path, found in sorted(behind.items()):
        names = [f"{p.name} {p.version} (latest {p.latest})" for p in found]
        count = (
            "1 direct dependency is" if len(found) == 1 else f"{len(found)} direct dependencies are"
        )
        findings.append(
            Finding(
                rule_id="deps.outdated",
                severity=Severity.LOW,
                message=f"{path}: {count} at least one major version behind: {_listed(names)}",
                location=Location(path=path),
            )
        )
    return findings


def _listed(names: Sequence[str]) -> str:
    hidden = len(names) - MAX_LISTED
    return ", ".join(names[:MAX_LISTED]) + (f" and {hidden} more" if hidden > 0 else "")


__all__ = ["analyze_dependencies"]
