"""Dependency analysis (Day 11): known vulnerabilities, outdated packages and licenses.

The exact versions come from the lockfiles, or from a version pinned in the manifest without
one (D-085, D-087). Every one of them, transitive included, is looked up in OSV.dev; the latest
version and the license only for the packages the repository declares itself (D-086, D-088).
What cannot be checked is listed, never guessed.
"""

from __future__ import annotations

import re
import threading
from collections import defaultdict
from collections.abc import Callable, Sequence
from concurrent.futures import Future, ThreadPoolExecutor

from devlens import cancel as cancelling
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

_Vulnerabilities = Future[tuple[dict[Key, list[Vulnerability]], Check]]
_Releases = Future[tuple[dict[tuple[Ecosystem, str], Release], Check]]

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


class DependencyChecks:
    """The dependency analysis, with its online part running while the caller does other work.

    The online checks start when this is created; :meth:`result` waits for them. The two
    services are asked at the same time.
    """

    def __init__(
        self,
        dependencies: Sequence[Dependency],
        locks: Sequence[Lockfile],
        *,
        offline: bool = False,
    ) -> None:
        self._start(*_collect(dependencies, locks), offline=offline)

    @classmethod
    def again(cls, analysis: DependencyAnalysis, *, offline: bool = False) -> DependencyChecks:
        """The same packages of an earlier analysis, checked again."""
        checks = cls.__new__(cls)
        keys = {(p.ecosystem, p.name, p.version): p for p in analysis.packages}
        checks._start(
            {key: package.locations for key, package in keys.items()},
            {key for key, package in keys.items() if package.direct},
            analysis.unchecked,
            offline=offline,
        )
        return checks

    def _start(
        self,
        places: dict[Key, list[Location]],
        direct: set[Key],
        unchecked: list[UncheckedDependency],
        *,
        offline: bool,
    ) -> None:
        self._places, self._direct, self._unchecked = places, direct, unchecked
        self._keys = sorted(self._places, key=lambda k: (k[0].value, k[1], k[2]))
        self._online: tuple[HttpClient, _Vulnerabilities, _Releases] | None = None
        # With nothing to ask there is nothing to connect to.
        self._idle = CheckStatus.OFFLINE if offline else CheckStatus.COMPLETE
        if self._keys and not offline:
            declared = sorted(
                {(k[0], k[1]) for k in self._direct}, key=lambda n: (n[0].value, n[1])
            )
            client = HttpClient()
            pool = ThreadPoolExecutor(2)
            self._online = (
                client,
                pool.submit(find_vulnerabilities, client, self._keys),
                pool.submit(latest_releases, client, declared),
            )
            pool.shutdown(wait=False)

    def cancel(self) -> None:
        """Stop asking: the analysis failed or was interrupted."""
        if self._online:
            self._online[0].cancel()

    def result(
        self,
        progress: Callable[[str], None] | None = None,
        cancel: threading.Event | None = None,
    ) -> tuple[DependencyAnalysis, list[Finding]]:
        vulnerabilities: dict[Key, list[Vulnerability]] = {}
        releases: dict[tuple[Ecosystem, str], Release] = {}
        checks = Check(status=self._idle), Check(status=self._idle)
        if self._online:
            _client, asked_osv, asked_registries = self._online
            if progress and not asked_osv.done():
                progress("Checking known vulnerabilities (OSV.dev)")
            vulnerabilities, osv_check = cancelling.result(asked_osv, cancel)
            if progress and not asked_registries.done():
                progress("Looking up latest versions and licenses")
            releases, registry_check = cancelling.result(asked_registries, cancel)
            checks = osv_check, registry_check

        packages = []
        for key in self._keys:
            ecosystem, name, version = key
            direct = key in self._direct
            release = releases.get((ecosystem, name)) if direct else None
            latest = release.version if release else None
            packages.append(
                Package(
                    name=name,
                    ecosystem=ecosystem,
                    version=version,
                    direct=direct,
                    locations=self._places[key],
                    vulnerabilities=vulnerabilities.get(key, []),
                    latest=latest,
                    license=release.license if release else None,
                    update=update_kind(ecosystem, version, latest) if latest else None,
                )
            )
        analysis = DependencyAnalysis(
            vulnerabilities=checks[0],
            registries=checks[1],
            packages=packages,
            unchecked=self._unchecked,
        )
        return analysis, [*_vulnerable(packages), *_outdated(packages)]


def analyze_dependencies(
    dependencies: Sequence[Dependency], locks: Sequence[Lockfile], *, offline: bool = False
) -> tuple[DependencyAnalysis, list[Finding]]:
    """:class:`DependencyChecks` when there is nothing to do in the meantime."""
    return DependencyChecks(dependencies, locks, offline=offline).result()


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


__all__ = ["DependencyChecks", "analyze_dependencies"]
